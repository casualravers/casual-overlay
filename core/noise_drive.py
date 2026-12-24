"""Les deux sources de Noise (#518) : un hasard qui joue le role d'une musique imaginaire, ajoute au son des lignes de Routage qui le recoivent (#405).

Stdlib seulement. Chaque source (`NoiseDrive("a")`, `NoiseDrive("b")`) avance une fois par image et donne une HOULE (`swell()`, 0..1, comme les basses) et des
COUPS (`beat()` = enveloppe 1 -> 0, `since` = secondes depuis le dernier, comme le kick). Ses reglages sont lus par `config(params, source)`. La phase compte des
VALEURS (une valeur au hasard par unite) ; elle est integree image par image : changer Speed ou Sync ne la fait jamais sauter. La source A aux reglages par defaut
donne exactement les nombres du Noise unique d'avant.
"""
from __future__ import annotations

import math
from collections import namedtuple

SOURCES = ("a", "b")
TYPES = ("smooth", "steps", "bursts", "drift", "pulses", "chaos")          # le premier sert de repli
TYPE_LABELS = {t: t.capitalize() for t in TYPES}
TYPE_TIPS = {"smooth": "houle douce, un coup de temps en temps", "steps": "valeurs en marches, tenues jusqu'a la suivante, comme un echantillonneur-bloqueur",
             "bursts": "rafales de coups serres, puis du calme", "drift": "derive tres lente, presque sans coups",
             "pulses": "impulsions irregulieres, qui montent d'un coup et retombent", "chaos": "nerveux, bouge sans arret"}
ICON_SIZE = (48, 27)               # vignette d'un type (tools/make_noise_icons.py)
ICON_DIR = "asset/noise_types"     # relatif a la racine du depot / du dossier portable
SYNC_BEATS = {"free": 0.0, "2": 2.0, "1": 1.0, "1/2": 0.5, "1/4": 0.25}       # temps entre deux valeurs ; free = Speed
SYNCS = tuple(SYNC_BEATS)
SYNC_LABELS = {"free": "Free", "2": "2 beats", "1": "1 beat", "1/2": "1/2 beat", "1/4": "1/4 beat"}
SPEED_MIN, SPEED_MAX, SEED_MAX = 0.2, 12.0, 999
NOISE_SPEED, NOISE_SMOOTH, NOISE_AMOUNT, NOISE_HITS = 3.0, 0.8, 0.6, 0.5       # reglages par defaut (Speed : valeurs par seconde)

REFRACTORY = {"smooth": 0.45, "steps": 0.25, "bursts": 0.09, "drift": 1.5, "pulses": 0.15, "chaos": 0.15}      # delai minimum entre deux coups, en secondes
SEED_B = 10007                     # decalage de la graine de B : plus grand que SEED_MAX, A et B ne tirent jamais les memes valeurs
SEED_2, SEED_3 = 50021, 90001      # tirages annexes d'une meme source (deuxieme octave, existence d'un coup)
BURST_LEN, BURST_ON = 4, 0.45      # rafales : une fenetre de 4 valeurs sur deux environ, deux coups par valeur
PULSE_ON, PULSE_SPREAD = 0.6, 0.6  # impulsions : part des valeurs qui en ont une, et son retard au hasard (0 en synchro : pile sur le temps)
CATCH_UP = 0.5                     # recalage sur les temps : au plus la moitie de la vitesse en plus ou en moins, donc jamais en arriere
MAX_BEATS_S = 6.0                  # au-dela, la grille a saute : ce deplacement-la n'est pas du tempo

Config = namedtuple("Config", "type speed smooth hits seed beats amount")


def amount_key(source: str) -> str:
    """Cle de l'Amount : celle de A garde son nom d'avant."""
    return "noise_amount" if source == "a" else f"noise_{source}_amount"


def key(source: str, name: str) -> str:
    return amount_key(source) if name == "amount" else f"noise_{source}_{name}"


def param_specs() -> list[tuple]:
    """(cle, defaut, lo, hi, choices, doc) des reglages des deux sources, pour la table unique (core/params_schema.py)."""
    out = []
    for s in SOURCES:
        n = f"Noise {s.upper()}"
        out += [(amount_key(s), NOISE_AMOUNT, 0.0, 1.0, None, f"{n} : force du hasard (0 = aucun effet)."),
                (key(s, "type"), TYPES[0], None, None, TYPES, f"{n} : allure du hasard (smooth = celle d'avant)."),
                (key(s, "speed"), NOISE_SPEED, SPEED_MIN, SPEED_MAX, None, f"{n} : valeurs tirees par seconde (sans effet quand la source est synchronisee)."),
                (key(s, "smooth"), NOISE_SMOOTH, 0.0, 1.0, None, f"{n} : passage d'une valeur a la suivante (0 = par a-coups, 1 = doux)."),
                (key(s, "hits"), NOISE_HITS, 0.0, 1.0, None, f"{n} : frequence des coups (0 = aucun)."),
                (key(s, "seed"), 0, 0, SEED_MAX, None, f"{n} : graine du hasard."),
                (key(s, "sync"), SYNCS[0], None, None, SYNCS, f"{n} : temps entre deux valeurs, sur le BPM detecte (free = Speed).")]
    return out


def automation_specs() -> dict:
    """Courbes de plus (l'Amount de A est dans la table d'origine), toutes coupees ; periodes premieres au-dela de celles d'Extra FX."""
    names = [("a", "speed"), ("a", "smooth"), ("a", "hits"), ("b", "speed"), ("b", "smooth"), ("b", "amount"), ("b", "hits")]
    lo_hi = {"speed": (SPEED_MIN, SPEED_MAX)}
    return {key(s, n): (f"Noise {s.upper()}: {n}", *lo_hi.get(n, (0.0, 1.0)), "sinus", period, False)
            for (s, n), period in zip(names, (1009, 1013, 1019, 1021, 1031, 1033, 1039))}


def default_ranges() -> dict:
    mid = {"speed": (1.0, 6.0), "smooth": (0.3, 1.0), "amount": (0.35, 0.85), "hits": (0.25, 0.75)}
    return {k: mid[k.rsplit("_", 1)[1]] for k in automation_specs()}


def _number(params: dict, name: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(params.get(name, default))
    except (TypeError, ValueError):
        return default
    return min(max(v, lo), hi) if v == v else default


def config(params: dict, source: str) -> Config:
    """Reglages d'une source, toujours valides : type inconnu = smooth, synchro inconnue = Free."""
    kind = params.get(key(source, "type"))
    return Config(kind if kind in TYPES else TYPES[0], _number(params, key(source, "speed"), NOISE_SPEED, SPEED_MIN, SPEED_MAX),
                  _number(params, key(source, "smooth"), NOISE_SMOOTH, 0.0, 1.0), _number(params, key(source, "hits"), NOISE_HITS, 0.0, 1.0),
                  int(_number(params, key(source, "seed"), 0, 0, SEED_MAX)), SYNC_BEATS.get(str(params.get(key(source, "sync"))), 0.0),
                  _number(params, amount_key(source), NOISE_AMOUNT, 0.0, 1.0))


DEFAULT = Config(TYPES[0], NOISE_SPEED, NOISE_SMOOTH, NOISE_HITS, 0, 0.0, NOISE_AMOUNT)


def _hash01(i: int, seed: int) -> float:
    """Hachage entier -> [0, 1) (deterministe, sans etat)."""
    h = (int(i) * 374761393 + (seed + 1) * 668265263) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return (h & 0xFFFFFF) / float(0xFFFFFF)


def noise_value(x: float, seed: int, smooth: float) -> float:
    """Noise 1D de valeur dans [-1, 1] au point `x` (en valeurs de reseau) : `smooth` = 1 interpole en douceur entre deux
    valeurs au hasard, 0 garde la valeur du reseau jusqu'au suivant (par a-coups)."""
    i = math.floor(x)
    f = x - i
    a = _hash01(i, seed) * 2.0 - 1.0
    b = _hash01(i + 1, seed) * 2.0 - 1.0
    s = f * f * (3.0 - 2.0 * f)
    return a + (b - a) * s * min(max(float(smooth), 0.0), 1.0)


def hit_levels(hits: float) -> tuple[float, float]:
    """(seuil d'un coup, seuil de rearmement) sur la valeur du noise : 0,5 = ceux d'avant (0,30 et -0,10) ; plus haut = un seuil plus bas et moins d'hysterese."""
    k = hits - 0.5
    return (0.30 - 1.2 * k, -0.10 - 1.2 * k) if k < 0.0 else (0.30 - 0.5 * k, -0.10 + 0.2 * k)


class NoiseDrive:
    """Une source. `n` : sa valeur, [-1, 1]. Un coup part quand elle remonte franchement (hysterese + delai minimum : jamais une rafale a chaque image), ou,
    pour les rafales et les impulsions, a l'instant tire au hasard."""

    REFRACTORY = REFRACTORY["smooth"]

    def __init__(self, source: str = "a") -> None:
        self.offset = SEED_B if source == "b" else 0
        self.phase = 11.0
        self.n = noise_value(self.phase, self.offset, NOISE_SMOOTH)
        self.since = 9.0
        self.armed = True
        self.level: float | None = None          # houle des rafales et des impulsions ; None : la houle se lit sur `n`
        self._kind = TYPES[0]
        self._event: int | None = None           # dernier instant de coup possible deja vu
        self._pulse = (0.0, 9.0)                 # force de la derniere impulsion, secondes depuis
        self._bar: float | None = None
        self._rate = 2.0                         # tempo vu en dernier, en temps par seconde

    def step(self, dt: float, cfg: Config = DEFAULT, bar: float | None = None, raw_dt: float | None = None) -> None:
        """Avance de `dt` secondes (deja multipliees par le master Tempo). `bar` : position musicale en temps, None sans BPM fiable ; `raw_dt` : les secondes
        reelles, les seules qui comptent en synchro (le tempo de la musique ne suit pas le master)."""
        dt = max(dt, 0.0)
        if cfg.beats > 0.0 and bar is not None:
            dt = dt if raw_dt is None else max(raw_dt, 0.0)
            self._follow(dt, cfg.beats, bar)
        else:
            self._bar = None
            self.phase += dt * cfg.speed
        self.since += dt
        if cfg.type != self._kind:
            self._kind, self._event, self.level = cfg.type, None, None
        seed = cfg.seed + self.offset
        if cfg.type == "bursts":
            self._bursts(dt, cfg, seed)
        elif cfg.type == "pulses":
            self._pulses(dt, cfg, seed)
        else:
            self.n = self._value(cfg, seed)
            on, off = hit_levels(cfg.hits)
            if self.n < off:
                self.armed = True
            if self.armed and self.n > on:
                self._hit(cfg)

    def _follow(self, dt: float, beats: float, bar: float) -> None:
        """Synchro : la phase avance au tempo et rattrape en douceur l'ecart avec les temps. La grille peut se recaler, sauter ou reculer : ce deplacement-la n'est
        pas suivi, seul l'ecart qui en resulte est rattrape."""
        last, self._bar = self._bar, bar
        if last is not None and dt > 0.0 and 0.0 < bar - last <= MAX_BEATS_S * dt:
            self._rate = (bar - last) / dt
        move = self._rate * dt / beats
        err = (bar / beats - (self.phase + move) + 0.5) % 1.0 - 0.5
        self.phase += move + min(max(err, -CATCH_UP * move), CATCH_UP * move)

    def _value(self, cfg: Config, seed: int) -> float:
        x = self.phase
        if cfg.type == "steps":                                        # palier tenu ; Smooth = duree du passage au suivant
            i, glide = math.floor(x), 0.45 * cfg.smooth
            a, b = _hash01(i - 1, seed) * 2.0 - 1.0, _hash01(i, seed) * 2.0 - 1.0
            f = 1.0 if x - i >= glide else (x - i) / glide
            return a + (b - a) * f * f * (3.0 - 2.0 * f)
        if cfg.type == "drift":
            return 0.85 * noise_value(x / 8.0, seed, 1.0) + 0.15 * noise_value(x / 2.0, seed + SEED_2, cfg.smooth)
        if cfg.type == "chaos":
            return min(max(0.75 * noise_value(x * 2.0, seed, cfg.smooth) + 0.6 * noise_value(x * 4.0, seed + SEED_2, cfg.smooth), -1.0), 1.0)
        return noise_value(x, seed, cfg.smooth)

    def _hit(self, cfg: Config) -> None:
        if cfg.hits > 0.0 and self.since > REFRACTORY[cfg.type]:
            self.since, self.armed = 0.0, False

    def _reach(self, event: int) -> bool:
        """Vrai la premiere fois que l'instant `event` est passe (jamais pour celui en cours quand la source change de type)."""
        first = self._event is None
        new = not first and event > self._event
        if first or new:
            self._event = event
        return new

    def _set_level(self, target: float, dt: float, tau: float) -> None:
        level = 0.0 if self.level is None else self.level
        self.level = level + (target - level) * (1.0 - math.exp(-dt / tau))
        self.n = self.level * 2.0 - 1.0

    def _bursts(self, dt: float, cfg: Config, seed: int) -> None:
        k = math.floor(self.phase * 2.0)
        active = _hash01(math.floor(self.phase / BURST_LEN), seed) < BURST_ON
        if self._reach(k) and active and _hash01(k, seed + SEED_3) < math.sqrt(cfg.hits):
            self._hit(cfg)
        self._set_level(0.55 + 0.45 * _hash01(k, seed + SEED_2) if active else 0.0, dt, 0.03 + 0.25 * cfg.smooth)

    def _pulses(self, dt: float, cfg: Config, seed: int) -> None:
        i = math.floor(self.phase)
        late = 0.0 if cfg.beats > 0.0 and self._bar is not None else PULSE_SPREAD * _hash01(i, seed + SEED_2)
        event = i if self.phase - i >= late else i - 1
        force, age = self._pulse
        if self._reach(event) and _hash01(event, seed) < PULSE_ON:
            force, age = 0.6 + 0.4 * _hash01(event, seed + 2 * SEED_2), 0.0
            if _hash01(event, seed + SEED_3) < math.sqrt(cfg.hits):
                self._hit(cfg)
        self._pulse = (force, age + dt)
        self._set_level(force * math.exp(-age / (0.06 + 0.5 * cfg.smooth)), dt, 0.03)

    def swell(self) -> float:
        if self.level is not None:
            return min(max(self.level, 0.0), 1.0)
        x = min(max((self.n * 0.5 + 0.5 - 0.35) / 0.6, 0.0), 1.0)
        return x * x * (3.0 - 2.0 * x)

    def beat(self) -> float:
        return math.exp(-self.since / 0.2)
