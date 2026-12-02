"""Symetries vivantes de la composition (#267, lot 3) : Python pur (aucun GL, aucune fenetre).

- `SymAuto` : l'interrupteur « auto ». Il choisit le type de symetrie selon la phase du morceau, change a la mesure (ou tout de suite sur un drop),
  et pilote un fondu entre l'ancien et le nouveau type (melange des coordonnees cote shader). Au plus un changement toutes les `bars` mesures.
- `kick_segments` : nombre de segments du kaleidoscope qui double sur le kick et revient avec l'enveloppe.
- `GlitchAxis` : axe du « miroir glitch », qui saute a chaque frappe (changement net, jamais continu).
Les valeurs de symetrie sont celles de `comp_sym` (core/params_schema.py).
"""
from __future__ import annotations

import collections
import random

from core.controls import BarTimer

SYM_GLITCH = 16                                   # valeur de comp_sym : miroir glitch
KALEIDOS = (4, 6, 7, 8)                           # types qui utilisent le nombre de segments (kaleidoscope, rosace, deux centres, spirale)

# Types choisis par phase du morceau : calme = miroir simple, groove = quadrants (et pavages), montee = rosace, pic = kaleidoscope serre.
POOLS = {
    "silence": (1, 2, 5),
    "ambient": (1, 2, 5),
    "break": (1, 2, 5),
    "groove": (3, 9, 12, 13),
    "build": (6, 8, 7),
    "peak": (4, 7, 8, SYM_GLITCH),
}
DEFAULT_PHASE = "groove"
SEG_BY_PHASE = {"build": 8, "peak": 12}           # segments des kaleidoscopes pendant l'auto : la rosace s'ouvre en montee, se resserre au pic
SEG_MAX = 24

SymFrame = collections.namedtuple("SymFrame", "a b mix seg_a seg_b")      # types courant / suivant, avancement du fondu (0..1), segments de chacun


def pool_for(phase) -> tuple:
    """Types de symetrie permis pour cette phase (phase inconnue ou absente : ceux du groove)."""
    return POOLS.get(phase, POOLS[DEFAULT_PHASE])


def kick_segments(base: int, pulse: float) -> int:
    """Segments pendant un kick : `base` au repos, le double a pleine enveloppe (`pulse` = 1), plafonne a 24."""
    base = max(int(base), 2)
    p = min(max(float(pulse), 0.0), 1.0)
    return min(SEG_MAX, int(round(base * (1.0 + p))))


def _smooth(k: float) -> float:
    k = min(max(k, 0.0), 1.0)
    return k * k * (3.0 - 2.0 * k)


class SymAuto:
    """Cerveau de la symetrie automatique. `update` est appele a chaque image avec l'horloge, le compteur de kicks (`beats`), la phase du morceau
    (nom) et le compteur de drops ; il rend un `SymFrame`. Pur : horloge et compteurs sont des arguments."""

    def __init__(self, seed=None) -> None:
        self.rng = random.Random(seed)
        self.reset()

    def reset(self) -> None:
        """Repart de zero (l'auto vient d'etre coupee puis rallumee)."""
        self.cur = None
        self.nxt = None
        self.t_fade = 0.0
        self.timer = None
        self._bars = None
        self._drops = None

    def _arm(self, beats: int, now: float, bars: int) -> None:
        self.timer = BarTimer(bars).arm(beats, now)
        self._bars = bars

    def _pick(self, phase) -> int:
        choices = [s for s in pool_for(phase) if s != self.cur] or list(pool_for(phase))
        return self.rng.choice(choices)

    @staticmethod
    def _seg(sym: int, phase, base_seg: int) -> int:
        return SEG_BY_PHASE.get(phase, base_seg) if sym in KALEIDOS else base_seg

    def update(self, now: float, beats: int, phase, drops: int, bars: int = 4, fade: float = 1.5, base_sym: int = 0, base_seg: int = 6) -> SymFrame:
        bars = max(int(bars), 1)
        if self.cur is None:                          # premier appel : on garde la symetrie reglee a la main, sinon on en tire une dans la phase
            self.cur = int(base_sym) if int(base_sym) > 0 else self.rng.choice(pool_for(phase))
            self._drops = drops
            self._arm(beats, now, bars)
        mix = 0.0
        if self.nxt is not None:                      # fondu en cours
            k = (now - self.t_fade) / max(float(fade), 0.05)
            if k >= 1.0:
                self.cur, self.nxt = self.nxt, None
                self._arm(beats, now, bars)
            else:
                mix = _smooth(k)
        if self.nxt is None:
            if self._bars != bars:
                self._arm(beats, now, bars)
            dropped = drops != self._drops
            if self.timer.due(beats, now) or dropped:
                self.nxt = self._pick(phase)
                self.t_fade = now
        self._drops = drops
        other = self.nxt if self.nxt is not None else self.cur
        return SymFrame(self.cur, other, mix, self._seg(self.cur, phase, base_seg), self._seg(other, phase, base_seg))


class GlitchAxis:
    """Axe du miroir glitch : au repos (0,5 ; cote gauche), puis un nouvel axe (0,2..0,8) et un cote tires au hasard a chaque nouvelle frappe."""

    def __init__(self, seed=None) -> None:
        self.rng = random.Random(seed)
        self.hits = None
        self.axis, self.side = 0.5, 1.0

    def update(self, hits: int) -> tuple:
        hits = int(hits)
        if self.hits is None:                         # premier appel : le compteur deja la ne declenche rien
            self.hits = hits
        elif hits != self.hits:
            self.hits = hits
            self.axis = self.rng.uniform(0.2, 0.8)
            self.side = self.rng.choice((-1.0, 1.0))
        return self.axis, self.side
