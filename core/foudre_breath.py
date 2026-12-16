"""Foudre : la respiration avec la musique (issue #399).

Python pur (stdlib seulement). Les basses (enveloppe lissee : attaque rapide, relachement lent, donc un SOUFFLE et pas un tic) gonflent en continu
l'epaisseur, la lueur, la luminosite et l'echelle du visuel ; un pouls retombe apres chaque temps ; un grand souffle suit la phrase (4 mesures) ;
sans musique le visuel se retracte. Les formules sont reproduites a l'identique cote GPU (vertex et post-traitement lisent les quatre multiplicateurs,
ils ne recalculent rien).

Entrees : `dt` (s), `bass` (0..1), `bar_pos` (position musicale en temps, `core.barclock.BarClock.b`, ou None), `since_beat` (s depuis le dernier kick),
`amount` (reglage `foudre_breath`, 0 = aucune respiration, 1 = normale, 2 = marquee).
"""
from __future__ import annotations

import math
from typing import NamedTuple

ATTACK_S = 0.05                 # constante de temps de la montee de l'enveloppe (rapide)
RELEASE_S = 0.40                # constante de temps de la descente (lente : le souffle s'etire)
PULSE_DECAY_S = 0.22            # le pouls d'un temps retombe en un cinquieme de seconde environ
PHRASE_BEATS = 16.0             # un grand souffle = 4 mesures de 4 temps
SILENCE = 0.04                  # enveloppe sous laquelle le visuel est considere au repos


class Breath(NamedTuple):
    width: float                # multiplicateur de l'epaisseur des traits
    glow: float                 # multiplicateur de la lueur
    bright: float               # multiplicateur de la luminosite
    scale: float                # echelle du visuel autour du centre (1 = taille nominale)


NEUTRAL = Breath(1.0, 1.0, 1.0, 1.0)


def _unit(x, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return lo
    if x != x:
        return lo
    return min(max(x, lo), hi)


def follow(env: float, target: float, dt: float) -> float:
    """Enveloppe a attaque rapide et relachement lent : monte vers `target` en ATTACK_S, descend en RELEASE_S (constantes de temps)."""
    dt = _unit(dt, 0.0, 1.0)
    target = _unit(target)
    tau = ATTACK_S if target > env else RELEASE_S
    k = 1.0 - math.exp(-dt / tau) if tau > 0 else 1.0
    return env + (target - env) * k


def beat_pulse(bar_pos, since_beat) -> float:
    """Pouls du temps : 1 sur le temps, retombe ensuite. Avec une position musicale (grille / BPM) il suit la FRACTION de temps ; sinon les secondes depuis le dernier kick."""
    if bar_pos is not None:
        try:
            frac = float(bar_pos) % 1.0
        except (TypeError, ValueError):
            frac = 0.0
        return (1.0 - frac) ** 3
    s = _unit(since_beat, 0.0, 99.0) if since_beat is not None else 99.0
    return math.exp(-s / PULSE_DECAY_S)


def phrase_swell(bar_pos) -> float:
    """Grand souffle de la phrase : 0 au debut, 1 au milieu, 0 a la fin (4 mesures) ; 0,5 sans position musicale (ni creux ni pic)."""
    if bar_pos is None:
        return 0.5
    try:
        phase = (float(bar_pos) / PHRASE_BEATS) % 1.0
    except (TypeError, ValueError):
        return 0.5
    return 0.5 - 0.5 * math.cos(2.0 * math.pi * phase)


def values(env: float, pulse: float, swell: float, amount: float) -> Breath:
    """Multiplicateurs de la respiration. `amount` = 0 : neutre (1, 1, 1, 1). Sans son (env = pulse = 0) et au creux du souffle, le visuel se retracte et s'assombrit."""
    k = _unit(amount, 0.0, 2.0)
    if k <= 0.0:
        return NEUTRAL
    env, pulse, swell = _unit(env), _unit(pulse), _unit(swell)
    width = 1.0 + k * (0.45 * env + 0.10 * pulse)
    glow = 1.0 + k * (0.60 * env + 0.25 * pulse + 0.25 * swell)
    bright = max(1.0 + k * (0.50 * env + 0.25 * pulse + 0.20 * swell - 0.35), 0.2)
    scale = min(max(1.0 + k * (0.25 * env + 0.10 * swell - 0.10), 0.7), 1.6)
    return Breath(width, glow, bright, scale)


class Breather:
    """Etat de la respiration (une instance par rendu) : suit les basses image par image."""

    def __init__(self) -> None:
        self.env = 0.0

    def update(self, dt: float, bass: float, bar_pos, since_beat, amount: float) -> Breath:
        self.env = follow(self.env, bass, dt)
        return values(self.env, beat_pulse(bar_pos, since_beat), phrase_swell(bar_pos), amount)

    @property
    def quiet(self) -> bool:
        return self.env < SILENCE
