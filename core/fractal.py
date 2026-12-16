"""Foudre, style Mandala (issue #399) : un arbre fractal recursif qui respire, replique en symetrie par le moteur.

Python pur (stdlib seulement). `Mandala` a la meme interface que `core.foudre.Lightning` pour le moteur (`configure`, `clear`, `drop`, `update`, `segments`,
`pulses`, `empty`) : les memes rubans et le meme shader de sommets servent aux deux. `segments()` ne rend que UN secteur (le tronc et ses branches, vers le haut) ;
`FOLD` et `MIRROR` disent au moteur combien de fois le tourner (et le refleter) autour du centre : la symetrie se fait avec numpy dans le rendu, pas ici.

Repere : centre de l'image = (0, 0), hauteur de l'image = 1 (y vers le haut), largeur = `aspect`. Une branche = deux demi-segments (elle plie) ; les angles des fourches
ondulent avec le temps (l'arbre respire) ; la profondeur visible suit l'energie (`reveal`) : au calme il ne reste que le tronc et les premieres branches.
"""
from __future__ import annotations

import math

FOLD = 6                    # nombre de secteurs de la symetrie
MIRROR = True               # chaque secteur est aussi reflechi : 12 copies au total
MAX_DEPTH = 6               # profondeur maximale (2^7 - 1 = 127 branches, 254 demi-segments par secteur)
ROOT_LEN = 0.16             # longueur du tronc, en hauteurs d'image (x portee)
LEN_RATIO = 0.74            # chaque generation est plus courte
W_TRUNK = 0.0065            # largeur du tronc (comme core.foudre.W_TRUNK)
W_FINE = 0.0012             # largeur d'une brindille
MIN_PUSH_S = 0.25           # delai minimal entre deux poussees de kick
PULSE_SPEED = 0.30          # vitesse de l'onde, en distance de chemin par seconde
MAX_PULSES = 8
DROP_ENERGY = 1.5
RISE = 1.2                  # vitesse de deploiement de l'arbre (part de la profondeur par seconde)
FALL = 0.35                 # vitesse de retrait
MAX_DT = 0.1
SWAY = 0.15                 # amplitude de l'ondulation des angles (radians)
MAX_SEGMENTS_SECTOR = 2 * sum(3 ** k for k in range(MAX_DEPTH + 1))     # pire cas : chaque branche donne 3 enfants (le moteur tronque a MAX_RIBBONS)


def _unit(x, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return lo
    if x != x:
        return lo
    return min(max(x, lo), hi)


def _hash(seed: int, n: int) -> float:
    """Pseudo-hasard deterministe 0..1 pour la branche `n` : l'arbre est le meme d'une execution a l'autre."""
    x = math.sin(seed * 12.9898 + n * 78.233) * 43758.5453
    return x - math.floor(x)


class Mandala:
    def __init__(self, seed: int = 3) -> None:
        self.seed0 = int(seed)
        self.aspect, self.reach = 16 / 9, 1.0
        self.fold, self.mirror = FOLD, MIRROR
        self.reset()

    def reset(self) -> None:
        self.now = 0.0
        self.reveal = 0.0                       # 0..1 : part de la profondeur visible
        self.active = False                     # vrai apres un kick, tant que l'arbre n'est pas retombe
        self.energy = 0.0
        self.pulse_list: list[list[float]] = []
        self.pushes = 0
        self.since_push = 1e9
        self.max_dist = 0.0

    @property
    def empty(self) -> bool:
        return not self.active and self.reveal < 0.02

    def configure(self, aspect: float, reach: float) -> None:
        self.aspect, self.reach = _unit(aspect, 0.1, 20.0), _unit(reach, 0.05, 3.0)

    def clear(self) -> None:
        self.reset()

    def _wave(self, energy: float) -> None:
        self.pulse_list.append([0.0, energy])
        del self.pulse_list[:-MAX_PULSES]

    def _push(self, energy: float) -> None:
        self.pushes += 1
        self.since_push = 0.0
        self.active = True
        self.reveal = max(self.reveal, 0.35 + 0.4 * energy)
        self._wave(0.4 + 0.6 * energy)

    def drop(self) -> None:
        """Grande decharge : l'arbre se deploie d'un coup a pleine profondeur, onde d'energie 1,5."""
        self.pushes += 1
        self.since_push = 0.0
        self.active = True
        self.reveal = 1.0
        self._wave(DROP_ENERGY)

    def update(self, dt: float, kicks: int = 0, ceiling: float = 1.0, hold: bool = False, speed: float = 1.0, high: float = 0.0) -> None:
        dt = min(dt, MAX_DT) if dt == dt and dt > 0.0 else 0.0
        speed = _unit(speed, 0.0, 4.0)
        self.energy = 1.0 if hold else _unit(ceiling)
        self.now += dt * (0.4 + 0.6 * speed)
        self.since_push += dt
        if self.energy > 0.0 and (kicks > 0 or (hold and self.since_push >= 0.5)) and self.since_push >= MIN_PUSH_S:
            self._push(self.energy)
        target = self.energy if self.active else 0.0
        rate = RISE if target > self.reveal else FALL
        self.reveal += (target - self.reveal) * min(rate * dt, 1.0) if target > self.reveal else -min(FALL * dt, max(self.reveal - target, 0.0))
        if self.energy <= 0.0:
            self.reveal = max(self.reveal - FALL * 2.0 * dt, 0.0)
        if self.reveal < 0.02 and self.energy <= 0.0:
            self.active = False
        step = PULSE_SPEED * speed * dt
        self.pulse_list = [[r + step, e] for r, e in self.pulse_list if r < self.max_dist + 0.4]

    def pulses(self) -> list[tuple[float, float]]:
        return [(r, e) for r, e in self.pulse_list]

    def segments(self) -> list[tuple[float, float, float, float, float, float, float]]:
        """Les segments d'UN secteur : (x0, y0, x1, y1, largeur, vigueur 0..1, distance de chemin depuis la racine)."""
        if self.empty:
            return []
        out: list[tuple[float, float, float, float, float, float, float]] = []
        depth_vis = self.reveal * (MAX_DEPTH + 1)
        root_len = ROOT_LEN * self.reach
        maxd = 0.0
        stack = [(0.0, 0.0, math.pi / 2, root_len, 0, 0, 0.0)]          # x, y, angle, longueur, profondeur, numero de branche, distance en amont
        while stack:
            x, y, ang, ln, depth, n, dist = stack.pop()
            vig = _unit(depth_vis - depth)
            if vig <= 0.01:
                continue
            h = _hash(self.seed0, n)
            bend = (h - 0.5) * 0.5
            sway = SWAY * math.sin(self.now * 0.9 + n * 1.7)
            a1 = ang + bend + sway
            mx, my = x + math.cos(a1) * ln * 0.5, y + math.sin(a1) * ln * 0.5
            a2 = ang - 0.5 * bend + sway * 0.6
            ex, ey = mx + math.cos(a2) * ln * 0.5, my + math.sin(a2) * ln * 0.5
            w = W_TRUNK + (W_FINE - W_TRUNK) * (depth / MAX_DEPTH)
            out.append((x, y, mx, my, w, vig, dist))
            out.append((mx, my, ex, ey, w, vig, dist + ln * 0.5))
            dist_end = dist + ln
            maxd = max(maxd, dist_end)
            if depth < MAX_DEPTH:
                kids = 3 if _hash(self.seed0 + 7, n) > 0.78 else 2
                spread = 0.5 + 0.25 * _hash(self.seed0 + 3, n) + 0.5 * SWAY * math.sin(self.now * 0.7 + n * 0.9)
                for k in range(kids):
                    da = (k - (kids - 1) / 2.0) * spread
                    stack.append((ex, ey, a2 + da, ln * LEN_RATIO, depth + 1, n * 3 + k + 1, dist_end))
        self.max_dist = maxd
        return out

    def stats(self) -> dict:
        return {"segments": len(self.segments()) * self.fold * (2 if self.mirror else 1), "tips": 0, "joins": 0, "forks": 0, "pushes": self.pushes,
                "max_dist": self.max_dist, "pulses": len(self.pulse_list), "energy": self.energy}
