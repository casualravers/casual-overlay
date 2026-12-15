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
SYM_TYPES = tuple(range(1, 16)) + (SYM_GLITCH,)    # tous les types que l'auto peut utiliser (comp_sym 1 a 16 ; 0 = aucune)
DEFAULT_TYPES = tuple(sorted({s for pool in POOLS.values() for s in pool}))     # types permis par defaut : ceux des POOLS d'origine (comportement d'avant #325)
WHEN_VALUES = ("bar", "drop", "never")            # moment du changement : a la mesure (et sur un drop), sur un drop seulement, jamais
SEG_BY_PHASE = {"build": 8, "peak": 12}           # segments des kaleidoscopes pendant l'auto : la rosace s'ouvre en montee, se resserre au pic
SEG_MAX = 24

SymFrame = collections.namedtuple("SymFrame", "a b mix seg_a seg_b")      # types courant / suivant, avancement du fondu (0..1), segments de chacun


def parse_types(text) -> tuple:
    """Types permis lus d'un texte (« 1,2,5,... », reglage `comp_auto_types`) : entiers de 1 a 16, sans doublon, tries ; le reste est ignore.
    Texte vide ou illisible : ()."""
    out = set()
    for part in str(text if text is not None else "").replace(";", ",").split(","):
        try:
            n = int(float(part.strip()))
        except ValueError:
            continue
        if n in SYM_TYPES:
            out.add(n)
    return tuple(sorted(out))


def types_text(types) -> str:
    """Texte du reglage `comp_auto_types` pour ces types (inverse de `parse_types`)."""
    return ",".join(str(n) for n in parse_types(",".join(str(n) for n in types)))


def pool_for(phase, allowed=None) -> tuple:
    """Types de symetrie permis pour cette phase (phase inconnue ou absente : ceux du groove). `allowed` (tuple de types, `parse_types`) filtre :
    on garde ceux de la phase qui sont coches, plus les types coches que AUCUNE phase n'utilise d'origine (ils valent pour toutes) ; si rien ne reste,
    tous les types coches ; `allowed` vide ou absent : les types d'origine de la phase (comportement d'avant #325)."""
    base = POOLS.get(phase, POOLS[DEFAULT_PHASE])
    allowed = tuple(allowed) if allowed else ()
    if not allowed:
        return base
    extras = tuple(s for s in allowed if s not in DEFAULT_TYPES)
    return tuple(s for s in base if s in allowed) + extras or allowed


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

    def _pick(self, phase, allowed=None) -> int:
        pool = pool_for(phase, allowed)
        choices = [s for s in pool if s != self.cur] or list(pool)
        return self.rng.choice(choices)

    @staticmethod
    def _seg(sym: int, phase, base_seg: int) -> int:
        return SEG_BY_PHASE.get(phase, base_seg) if sym in KALEIDOS else base_seg

    def update(self, now: float, beats: int, phase, drops: int, bars: int = 4, fade: float = 1.5, base_sym: int = 0, base_seg: int = 6,
               allowed=None, when: str = "bar") -> SymFrame:
        """`allowed` : types permis (`parse_types`), None / vide = ceux d'origine. `when` : `bar` (a la mesure et sur un drop, comme avant), `drop` (sur un drop
        seulement), `never` (jamais : la symetrie de depart reste)."""
        bars = max(int(bars), 1)
        if self.cur is None:                          # premier appel : on garde la symetrie reglee a la main, sinon on en tire une dans la phase
            self.cur = int(base_sym) if int(base_sym) > 0 else self.rng.choice(pool_for(phase, allowed))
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
            go = False if when == "never" else dropped if when == "drop" else (self.timer.due(beats, now) or dropped)
            if go:
                self.nxt = self._pick(phase, allowed)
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
