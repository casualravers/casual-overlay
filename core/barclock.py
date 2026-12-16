"""Horloge musicale des automations en mesures (#266) : une position en TEMPS, continue, calee sur la grille « Temps 1 » quand elle existe.

Stdlib seulement. `BarClock` est mise a jour une fois par image par le fil de rendu ; les automations en mesures n'en lisent que `b`
(`cycle_phase` donne la position dans un tour de N mesures, `gate_value` la valeur d'un creneau de fin de phrase).
"""
from __future__ import annotations

BEATS_PER_BAR = 4                  # comme core.rhythm.BeatGrid.BEATS_PER_BAR
PHRASE_BEATS = 32                  # la grille deplace son ancre de phrases entieres de 32 temps (BeatGrid.nudge) : l'ecart se mesure modulo 32
MIN_CYCLE_S = 0.3                  # un tour ne dure jamais moins de 0,3 s (plancher des automations, core.automation.MIN_PERIOD_S)
DEFAULT_BPM = 120.0                # tant qu'aucun BPM n'a jamais ete connu
SLEW_BEATS_S = 0.5                 # rattrapage doux : au plus 0,5 temps par seconde en plus ou en moins
SNAP_BEATS = 1.0                   # au-dela d'un temps d'ecart, la grille a ete re-ancree (drop, appui, reprise) : on cale franc
MAX_STEP_S = 2.0                   # un blocage du rendu plus long ne compte pas en entier
GATE_EDGE_BEATS = 1.0 / 16.0       # largeur du front d'un creneau (contre le clic), en temps


class BarClock:
    """`b` : position musicale en temps. `mode` : « grille » (calee sur le « 1 »), « bpm » (au rythme du BPM, sans ancre) ou « perdu » (aucun BPM :
    elle continue au dernier connu, 120 sans, et ne se fige jamais). `bpm` : tempo utilise."""

    def __init__(self) -> None:
        self.b = 0.0
        self.bpm = DEFAULT_BPM
        self.mode = "perdu"
        self._last: float | None = None

    def update(self, now: float, bpm: float | None, grid_pos: float | None) -> float:
        """Avance l'horloge a l'instant `now` (secondes). `bpm` : BPM detecte (None sans) ; `grid_pos` : position de la grille en temps depuis son « 1 » (None sans grille)."""
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), MAX_STEP_S)
        first = self._last is None
        self._last = now
        if bpm:
            self.bpm = min(max(float(bpm), 30.0), 300.0)
        self.b += dt * self.bpm / 60.0
        if grid_pos is not None:
            if first:
                self.b = float(grid_pos)
            else:
                err = (float(grid_pos) - self.b + PHRASE_BEATS / 2.0) % PHRASE_BEATS - PHRASE_BEATS / 2.0
                if abs(err) <= SNAP_BEATS:
                    step = SLEW_BEATS_S * dt
                    self.b += min(max(err, -step), step)
                else:
                    self.b += err
            self.mode = "grille"
        else:
            self.mode = "bpm" if bpm else "perdu"
        return self.b


def cycle_phase(b: float, bars: float, offset: float = 0.0, bpm: float | None = None) -> float:
    """Position (0..1) dans un tour de `bars` mesures a la position musicale `b` (temps), decalee de `offset` temps. Avec `bpm`, un tour ne descend pas sous
    MIN_CYCLE_S (1/4 de mesure a 300 BPM compterait 0,375)."""
    n = float(bars)
    if bpm:
        n = max(n, MIN_CYCLE_S * float(bpm) / 60.0 / BEATS_PER_BAR)
    return ((b - offset) / (BEATS_PER_BAR * n)) % 1.0


def gate_since(b: float, phrase: float, last: float, offset: float = 0.0, bpm: float = DEFAULT_BPM) -> float:
    """Secondes depuis le front montant du creneau (#337) : le debut de la partie haute, `last` mesures avant la fin de la phrase de `phrase` mesures.
    Sert a l'onde de choc programmee sur un creneau : elle part UNE fois, a ce front, au lieu de suivre chaque temps du son."""
    cycle = BEATS_PER_BAR * float(phrase)
    start = BEATS_PER_BAR * (float(phrase) - float(last))
    beats = ((float(b) - float(offset)) - start) % cycle
    return beats * 60.0 / max(float(bpm), 1.0)


def gate_value(phase: float, phrase: float, last: float, low: float = 0.0, high: float = 1.0) -> float:
    """Creneau de fin de phrase : `low` pendant la phrase de `phrase` mesures, `high` sur ses `last` dernieres mesures (0,25 = le dernier temps) ; par defaut 0 et 1.
    `high` sous `low` = creneau inverse (#396). Front net : rampe de GATE_EDGE_BEATS seulement. Les niveaux sont bornes a 0..1."""
    start = (phrase - last) / phrase
    width = GATE_EDGE_BEATS / (BEATS_PER_BAR * phrase)
    ramp = min(max((phase - start) / width, 0.0), 1.0)
    low, high = min(max(float(low), 0.0), 1.0), min(max(float(high), 0.0), 1.0)
    return low * (1.0 - ramp) + high * ramp                    # exact aux deux extremites (low a 0, high a 1)
