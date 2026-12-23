"""Modulation audio et evenements des automations (#349) : la courbe donne la forme, le son l'anime.

Python pur (stdlib + `core.audio_layers`). Trois briques, toutes testables sans fenetre ni son :
  * la MODULATION d'une valeur de courbe par le niveau d'une source audio (`mod_level`, `apply_mod`) ;
  * les EVENEMENTS (kick, caisse claire, drop, montee) vus comme des compteurs monotones (`EventCounters`) : un fil qui lit de temps en temps (les
    panneaux d'audio2wave, 20 fois par seconde) ne rate jamais un evenement d'une seule image ;
  * l'ENVELOPPE du geste « On event » (`Envelope`, `envelope_value`) : la courbe joue UNE fois a chaque evenement, puis la valeur reste au dernier point.
Le moteur (`core.automation.AutomationEngine.step`) et les panneaux (`gui_curve.panel_value`) utilisent les memes fonctions : un seul calcul.
"""
from __future__ import annotations

import math

from core.audio_layers import NO_KICK, layer_levels

MOD_SOURCES = ("tout", "basses", "mediums", "aigus", "kick", "frappes", "hats", "snare")     # sources audio modulantes (celles de core.audio_layers)
MOD_MODES = ("mul", "add")                                                            # multiplier (la courbe est le plafond) ou ajouter
EVENT_SOURCES = ("kick", "drop", "build", "snare")                                    # evenements qui declenchent le geste « On event »
TRIGGER_LENGTHS = (0.25, 0.5, 1.0, 2.0, 4.0)                                          # durees proposees (secondes) ; toute duree de 0,1 a 8 s est acceptee
LENGTH_MIN, LENGTH_MAX = 0.1, 8.0
_LEVEL_INDEX = {"basses": 0, "mediums": 0, "aigus": 0, "kick": 2, "frappes": 2, "hats": 2, "snare": 2}   # quelle valeur de `layer_levels` porte le niveau de la source


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _unit(value: float) -> float:
    return min(max(float(value), 0.0), 1.0)


def clean_mod(entry) -> dict | None:
    """Champ `mod` d'une automation : `{"src", "mode", "depth"}` valides (profondeur bornee a 0..1, une profondeur nulle est gardee), sinon None."""
    if not isinstance(entry, dict):
        return None
    depth = _num(entry.get("depth"))
    if entry.get("src") not in MOD_SOURCES or entry.get("mode") not in MOD_MODES or depth is None:
        return None
    return {"src": entry["src"], "mode": entry["mode"], "depth": _unit(depth)}


def clean_trigger(entry) -> dict | None:
    """Champ `trigger` d'une automation : `{"src", "length", "retrigger"}` ; la duree va de 0,1 a 8 s ; sinon None."""
    if not isinstance(entry, dict):
        return None
    length = _num(entry.get("length"))
    if entry.get("src") not in EVENT_SOURCES or length is None or not LENGTH_MIN <= length <= LENGTH_MAX:
        return None
    return {"src": entry["src"], "length": length, "retrigger": bool(entry.get("retrigger", False))}


def mod_level(state: dict, source: str) -> float:
    """Niveau 0..1 de la source audio `source` dans l'etat de l'analyse : une bande pour basses / mediums / aigus, l'attaque pour kick / frappes /
    caisse claire, le plus fort des trois pour « tout ». Etat vide ou source inconnue : 0."""
    if source not in MOD_SOURCES:
        return 0.0
    full = {"bass": 0.0, "mid": 0.0, "high": 0.0, "beat": 0.0, "since_beat": NO_KICK}
    full.update(state)
    levels = layer_levels(full, source)
    if source == "tout":
        return _unit(max(levels[0], levels[1], levels[2]))
    return _unit(levels[_LEVEL_INDEX[source]])


def apply_mod(v: float, level: float, mode: str, depth: float) -> float:
    """Valeur de courbe `v` (0..1) modulee par le niveau `level` de la source. `mul` : `v x (1 - depth + depth x level)` ; `add` : `v + depth x level`.
    Profondeur 0 ou mode inconnu = la courbe seule ; tout est borne a 0..1."""
    v, level, depth = _unit(v), _unit(level), _unit(depth)
    if mode == "mul":
        return _unit(v * (1.0 - depth + depth * level))
    if mode == "add":
        return _unit(v + depth * level)
    return v


class EventCounters:
    """Compteurs monotones des evenements audio, lus a chaque image : kick et caisse claire (`since_beat` / `since_snare` BAISSE : l'attaque vient d'arriver),
    drop (le compteur `drop_fx` des reglages augmente), montee (`build` passe de 0 a plus de 0). La premiere image n'en compte aucun ; un compteur
    qui recule (reprise, nouvelle session) se resynchronise sans rien compter."""

    def __init__(self) -> None:
        self.counts = {"kick": 0, "snare": 0, "drop": 0, "build": 0}
        self._since: dict[str, float | None] = {"kick": None, "snare": None}
        self._drop: float | None = None
        self._build: float | None = None

    def update(self, state: dict, params: dict) -> dict[str, int]:
        for name, key in (("kick", "since_beat"), ("snare", "since_snare")):
            value = _num(state.get(key))
            if value is None:
                continue
            before = self._since[name]
            if before is not None and value < before - 1e-9:
                self.counts[name] += 1
            self._since[name] = value
        drop = _num(params.get("drop_fx"))
        if drop is not None:
            if self._drop is not None and drop > self._drop:
                self.counts["drop"] += 1
            self._drop = drop
        build = _num(params.get("build"))
        if build is not None:
            if self._build is not None and build > 0.0 and self._build <= 0.0:
                self.counts["build"] += 1
            self._build = build
        return dict(self.counts)


def audio_inputs(state: dict, params: dict, counters: EventCounters) -> tuple[dict, dict]:
    """(niveaux par source, compteurs d'evenements) de l'image courante : ce que la boucle de rendu donne au moteur et publie pour les panneaux."""
    levels = {src: mod_level(state, src) for src in MOD_SOURCES}
    return levels, counters.update(state, params)


class Envelope:
    """Une enveloppe « On event » : `update` rend la fraction 0..1 de l'enveloppe en cours, ou None au repos. Un compteur d'evenement qui augmente la
    lance ; en cours, un nouvel evenement est ignore (sauf `retrigger`, qui la relance) ; un compteur qui recule se resynchronise sans la lancer."""

    def __init__(self) -> None:
        self._count: int | None = None
        self._t0: float | None = None

    def update(self, count: int, now: float, length: float, retrigger: bool) -> float | None:
        length = max(float(length), 0.05)
        if self._count is None:
            self._count = count
        elif count > self._count:
            if self._t0 is None or retrigger or now - self._t0 >= length:
                self._t0 = now
            self._count = count
        elif count < self._count:
            self._count = count
        if self._t0 is None:
            return None
        fraction = (now - self._t0) / length
        if fraction >= 1.0:
            self._t0 = None
            return None
        return max(fraction, 0.0)


def envelope_value(points, fraction: float) -> float:
    """Valeur d'une enveloppe OUVERTE a la fraction 0..1 de sa duree : interpolation lineaire sur `n - 1` intervalles (le dernier point ne rejoint pas le premier)."""
    n = len(points)
    if n == 0:
        return 0.0
    if n == 1:
        return _unit(points[0])
    pos = _unit(fraction) * (n - 1)
    i0 = min(int(pos), n - 2)
    frac = pos - i0
    return _unit(points[i0] + (points[i0 + 1] - points[i0]) * frac)


def loop_value(points, phase: float) -> float:
    """Valeur d'une courbe BOUCLEE a la phase `phase` (le dernier point rejoint le premier) : l'interpolation de `AutomationEngine`, partagee avec les panneaux."""
    n = len(points)
    pos = (phase % 1.0) * n
    i0 = int(pos) % n
    frac = pos - int(pos)
    return points[i0] + (points[(i0 + 1) % n] - points[i0]) * frac
