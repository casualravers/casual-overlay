"""Pads d'effets de la telecommande (#180) : bascules, cible fond / logo, et lancement « sur le 1 » (quantize).

Python pur (stdlib seulement) : les reglages sont un dict, la grille du temps (`core.rhythm.BeatGrid`) est passee en parametre (`active`, `anchor`, `period`,
`BEATS_PER_BAR`) et le temps est injecte. Le pont GUI (`gui/gui_remote.py`) execute ; rien d'autre ici.

  * `set_fx` bascule un effet (wobble, ripple, chroma, glitch : interrupteurs `fx_on` du fond / `fxl_on` du logo ; halo : `holo_on` ; lightning : `strobe_enabled` / `lightning_enabled`) ;
  * `fx_states` rend l'etat reel publie au telephone (le voyant d'un pad suit l'ecran, jamais une supposition) ;
  * `next_one` donne l'instant du prochain « 1 » de la grille ; `Pending` garde les demandes armees pour ce 1 (effets et drop), avec annulation.
"""
from __future__ import annotations

import math

from core import automation, routing

FX_KEYS = ("wobble", "ripple", "chroma", "glitch", "halo", "lightning")
LAYER_FX = ("wobble", "ripple", "chroma", "glitch")          # ceux qui ont un interrupteur par couche
TARGETS = ("bg", "logo", "both")
AT_VALUES = ("now", "next_one")
DROP_KEY = "drop"                                            # cle de la demande armee du drop (a cote des effets)


def _flip(params: dict, key: str, index: int, on: bool) -> None:
    params[key][index] = 1 if on else 0


def set_fx(params: dict, fx: str, on: bool, target: str = "bg") -> None:
    """Met l'effet `fx` sur `on`. Halo et lightning ignorent la cible. Cible logo : le logo prend ses propres effets (delie du fond, en partant de l'etat du fond)."""
    if fx == "halo":
        params["holo_on"] = 1.0 if on else 0.0
        return
    if fx == "lightning":
        params["strobe_enabled"], params["lightning_enabled"] = (0.0, 1.0) if on else (1.0, 0.0)      # comme avant : Lightning seul, ou retour au Strobe seul (#472)
        return
    idx = routing.FX_ON_INDEX[fx]
    if target in ("bg", "both"):
        _flip(params, "fx_on", idx, on)
    if target == "logo":
        automation.set_fx_link(params, False)
        _flip(params, "fxl_on", idx, on)
    elif target == "both" and float(params.get("fx_link", 1.0)) < 0.5:
        _flip(params, "fxl_on", idx, on)


def fx_states(params: dict) -> dict:
    """Etat reel : `bg` / `logo` (effet -> allume ; le logo suit le fond tant qu'ils sont lies), `halo`, `lightning`."""
    linked = float(params.get("fx_link", 1.0)) >= 0.5
    src = "fx_on" if linked else "fxl_on"
    bg = {fx: bool(params["fx_on"][routing.FX_ON_INDEX[fx]]) for fx in LAYER_FX}
    logo = {fx: bool(params[src][routing.FX_ON_INDEX[fx]]) for fx in LAYER_FX}
    return {"bg": bg, "logo": logo, "halo": float(params.get("holo_on", 1.0)) >= 0.5, "lightning": float(params.get("lightning_enabled", 0.0)) >= 0.5}


def next_one(grid, now: float, after: float | None = None) -> float | None:
    """Instant du prochain « 1 » (debut de mesure) strictement apres `after` (par defaut `now`) ; None sans grille calee."""
    if grid is None or not getattr(grid, "active", False):
        return None
    bar = float(grid.period) * float(grid.BEATS_PER_BAR)
    if not bar > 0.0:
        return None
    t = float(now if after is None else after)
    k = math.floor((t - float(grid.anchor)) / bar + 1e-9) + 1
    return float(grid.anchor) + k * bar


def bar_position(grid, now: float, bars: int = 8) -> tuple | None:
    """(mesure 1..bars, temps 1..4) du moment `now`, ou None sans grille : le compteur « BAR n / 8 » de la telecommande."""
    if grid is None or not getattr(grid, "active", False):
        return None
    beats = float(grid.BEATS_PER_BAR)
    pos = (float(now) - float(grid.anchor)) / float(grid.period)
    beat = int(math.floor(pos))
    return (int(beat // beats) % bars + 1, int(beat % beats) + 1)


class Pending:
    """Demandes armees pour le prochain « 1 » : `arm` rend l'instant prevu (ou None : pas de grille, a executer tout de suite) ;
    `due(now, grid)` rend les demandes dont le 1 est arrive (elles sortent de la file) ; `cancel` les retire. Une demande par cle : en armer une deuxieme
    la remplace (le dernier appui gagne)."""

    def __init__(self) -> None:
        self.items: dict = {}

    def arm(self, key: str, cmd: dict, now: float, grid) -> float | None:
        due = next_one(grid, now)
        if due is None:
            self.items.pop(key, None)
            return None
        self.items[key] = (due, dict(cmd), float(now))
        return due

    def cancel(self, key: str) -> bool:
        return self.items.pop(key, None) is not None

    def clear(self) -> None:
        self.items.clear()

    def keys(self) -> list:
        return sorted(self.items)

    def next_due(self) -> float | None:
        return min((v[0] for v in self.items.values()), default=None)

    def due(self, now: float, grid) -> list:
        """Les commandes dont le 1 est arrive. La grille se recale en continu : l'instant est recalcule depuis l'armement ; sans grille (perdue), tout part."""
        out = []
        for key in list(self.items):
            _planned, cmd, armed_at = self.items[key]
            fresh = next_one(grid, armed_at)
            if fresh is None or now >= fresh - 1e-3:
                del self.items[key]
                out.append((key, cmd))
        return out
