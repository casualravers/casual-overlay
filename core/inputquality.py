"""D'ou vient le son : cable, micro dans une salle, ou haut-parleur de telephone (#496). Python pur (stdlib), temps injecte.

Trois mesures sur les 12 dernieres secondes, en dB, a partir de la puissance de trois registres (graves 35-160 Hz, corps 160-450 Hz, air 6-16 kHz) :
  * `bass`  : graves rapportes au corps, dans les moments forts. Un haut-parleur de telephone ne rend rien sous ~300 Hz : ils passent sous le corps ;
  * `floor` : etendue de l'air entre les moments forts et les creux. Un cable descend tres bas, un micro garde son souffle ;
  * `level` : niveau dans les moments forts.
Une CASSURE sans basses sur un cable n'est pas un telephone : son souffle reste tres bas, ou ses graves ont disparu tout a fait (un telephone garde un reste
de graves et le bruit du micro). Une qualite n'est adoptee qu'apres `HOLD_S`, et `phone` (0..1) glisse en `FADE_S` : jamais d'a-coup.
"""
from __future__ import annotations

import math
from collections import deque

QUALITIES = ("line", "room", "phone")
WINDOW_S = 12.0
STEP_S = 0.1
MIN_S = 4.0                # avant : pas d'avis
HOLD_S = 5.0
FADE_S = 2.0
SILENCE_DB = -85.0         # sous ce niveau : silence, l'avis d'avant est garde
BASS_PHONE_DB = 1.0        # graves - corps : au-dessus, il y a de vraies basses
BASS_GONE_DB = -33.0       # en dessous : plus de graves du tout, c'est la musique (cassure), pas un haut-parleur
FLOOR_PHONE_DB = 27.0      # etendue de l'air au plus au telephone
FLOOR_LINE_DB = 40.0       # ... au moins sur un cable
LEVEL_PHONE_DB = -33.0


def _db(p: float) -> float:
    return 10.0 * math.log10(max(p, 1e-14))


def _pct(v: list, q: float) -> float:
    s = sorted(v)
    return s[min(int(q * (len(s) - 1) + 0.5), len(s) - 1)]


class InputQuality:
    def __init__(self) -> None:
        self.quality: str | None = None         # None : pas encore d'avis
        self.phone = 0.0
        self.measures: dict = {}
        self._rows: deque = deque()             # (instant, graves max, corps max, air max, air min, total max) par pas de STEP_S
        self._cur: list | None = None
        self._t0 = 0.0
        self._t: float | None = None
        self._want: tuple[str, float] | None = None

    def update(self, now: float, low: float, body: float, air: float, total: float) -> None:
        """Puissances moyennes d'un bloc de son."""
        dt = 0.0 if self._t is None else min(max(now - self._t, 0.0), 0.5)
        self._t = now
        target = 1.0 if self.quality == "phone" else 0.0
        self.phone += min(max(target - self.phone, -dt / FADE_S), dt / FADE_S)
        if self._cur is None:
            self._cur, self._t0 = [low, body, air, air, total], now
            return
        c = self._cur
        c[0], c[1], c[2], c[3], c[4] = max(c[0], low), max(c[1], body), max(c[2], air), min(c[3], air), max(c[4], total)
        if now - self._t0 < STEP_S:
            return
        self._cur = None
        if _db(c[4]) > SILENCE_DB:              # un silence ne dit rien de l'entree
            self._rows.append((now, *c))
        while self._rows and now - self._rows[0][0] > WINDOW_S:
            self._rows.popleft()
        if len(self._rows) * STEP_S >= MIN_S:
            self._judge(now)

    def _judge(self, now: float) -> None:
        col = list(zip(*self._rows))
        bass = _db(_pct(col[1], 0.9)) - _db(_pct(col[2], 0.9))
        floor = _db(_pct(col[3], 0.95)) - _db(_pct(col[4], 0.05))
        level = _db(_pct(col[5], 0.9))
        self.measures = {"bass": round(bass, 1), "floor": round(floor, 1), "level": round(level, 1)}
        if BASS_GONE_DB < bass < BASS_PHONE_DB and floor < FLOOR_PHONE_DB and level < LEVEL_PHONE_DB:
            want = "phone"
        elif bass < BASS_PHONE_DB and self.quality is not None:
            want = self.quality if self.quality != "phone" or floor < FLOOR_LINE_DB else "line"       # passage sans basses : on garde l'avis d'avant
        else:
            want = "line" if floor >= FLOOR_LINE_DB else "room"
        if want == self.quality:
            self._want = None
        elif self._want is None or self._want[0] != want:
            self._want = (want, now)
        if self._want is not None and (self.quality is None or now - self._want[1] >= HOLD_S):
            self.quality, self._want = want, None

    def snapshot(self) -> dict:
        return {"quality": self.quality, "phone": round(self.phone, 3), **self.measures}