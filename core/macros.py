"""Macros d'ambiance (#86) : six curseurs qui deplacent plusieurs reglages a la fois, PAR-DESSUS la scene.

`Macros.step(params, now)` rend les reglages de l'image a dessiner : une copie modifiee, ou `params` LUI-MEME quand les six sont au repos (image identique
par construction). `params` n'est jamais change, sauf `macro_tempo` (etat du moment, lu par `controls.effective_tempo` : automations comprises). La boucle de
rendu l'appelle apres la scene, les automations et les phases du morceau, donc avant le limiteur de strobe et la securite GPU, qui gardent le dernier mot.

Deux macros agissent dans l'image finale (`post.frag`), pas sur des reglages : Warmth (balance chaud / froid) et Darkness (seules les zones claires restent).
Tightness agit aussi sur les niveaux du son (`tighten`), appele par le rendu.
"""
from __future__ import annotations

import math

from core import params_schema

# cle : (nom affiche, place de repos)
MACROS = {"macro_energy": ("Energy", 0.5), "macro_chaos": ("Chaos", 0.0), "macro_warmth": ("Warmth", 0.5),
          "macro_symmetry": ("Symmetry", 0.0), "macro_tightness": ("Tightness", 0.5), "macro_darkness": ("Darkness", 0.0)}
KEYS = tuple(MACROS)
REST = {key: rest for key, (_name, rest) in MACROS.items()}
EPS = 1e-4

# Energy : part ajoutee (a 100 %) ou retiree (a 0 %) ; le tempo passe par `macro_tempo`
ENERGY = {"fx_master": 0.8, "react_master": 0.6}
ENERGY_TEMPO = 0.6
# Symmetry sur une scene sans symetrie : (position, type `comp_sym`, segments) ; entre deux paliers, un court fondu
SYM_STEPS = ((0.0, 0, 6), (0.12, 1, 6), (0.35, 3, 6), (0.58, 4, 6), (0.82, 4, 12))
SYM_FADE = 0.10
SYM_SEG_MORE = 12                     # sur une scene qui a deja une symetrie : segments ajoutes a 100 %
# Tightness
TIGHT_REACT = 0.5
LEVELS = ("bass", "mid", "high", "rms", "beat", "beat_bg", "beat_logo", "hit", "snare", "hat")       # niveaux et retombees des attaques : plus serre = plus bref
# Chaos : cle -> amplitude a 100 % (dans l'unite du reglage) ; chaque valeur voyage autour de celle de la scene
CHAOS = {"hue_master": 180.0, "comp_rot": 40.0, "comp_warp": 0.45, "comp_trail": 0.35, "bg_hue": 0.5, "bg_angle": 120.0, "logo_glow": 0.8, "bg_react": 0.8, "noise_amount": 0.4, "noise_b_amount": 0.4}
CHAOS_WRAP = {"hue_master": 360.0, "bg_hue": 1.0, "bg_angle": 360.0}      # valeurs qui bouclent : jamais bloquees au bord
CHAOS_LISTS = {"fx_int": 0.9, "fxl_int": 0.7}
CHAOS_FX = (0, 2, 3)                  # effets que le chaos peut allumer (ondulation, aberration, glitch) : peu couteux, et le logo reste lisible
CHAOS_FX_FROM = 0.35
CHAOS_SLOW_S, CHAOS_FAST_S = 12.0, 0.8       # duree d'un deplacement, de 0 a 100 %


def _hash01(i: int, seed: int) -> float:
    h = (int(i) * 374761393 + (seed + 1) * 668265263) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0xFFFFFF)


def wander(x: float, seed: int) -> float:
    """Promenade douce dans [-1, 1] : une valeur au hasard par unite de `x`, toujours la meme pour la meme graine."""
    i = math.floor(x)
    f = x - i
    a, b = _hash01(i, seed) * 2.0 - 1.0, _hash01(i + 1, seed) * 2.0 - 1.0
    return a + (b - a) * f * f * (3.0 - 2.0 * f)


def _clamp(key: str, value: float) -> float:
    p = params_schema.BY_KEY[key]
    return min(max(float(value), float(p.lo)), float(p.hi))


def value_of(params: dict, key: str) -> float:
    try:
        v = float(params.get(key, REST[key]))
    except (TypeError, ValueError):
        return REST[key]
    return min(max(v, 0.0), 1.0) if v == v else REST[key]


def at_rest(params: dict) -> bool:
    return all(abs(value_of(params, k) - REST[k]) < EPS for k in KEYS)


def signed(params: dict, key: str) -> float:
    """-1..1 pour une macro au repos a 50 % (Energy, Warmth, Tightness)."""
    v = 2.0 * value_of(params, key) - 1.0
    return v if abs(v) >= 2.0 * EPS else 0.0


def symmetry_at(s: float) -> tuple[int, int, float, int, int]:
    """(type courant, type suivant, fondu 0..1, segments, segments suivants) pour une scene sans symetrie : des paliers, reunis par de courts fondus."""
    s = min(max(s, 0.0), 1.0)
    for (_a, sym_a, seg_a), (at, sym_b, seg_b) in zip(SYM_STEPS, SYM_STEPS[1:]):
        if s < at:
            k = min(max((s - (at - SYM_FADE)) / SYM_FADE, 0.0), 1.0)
            return sym_a, sym_b, k * k * (3.0 - 2.0 * k), seg_a, seg_b
    _at, sym, seg = SYM_STEPS[-1]
    return sym, sym, 0.0, seg, seg


def tighten(state: dict, amount: float) -> dict:
    """Niveaux du son vus par le rendu : plus serres (`amount` > 0), un son tenu recule et seules les attaques ressortent ; plus laches (< 0), les creux
    se remplissent. Le silence (0) et le maximum (1) ne bougent pas."""
    if not amount:
        return state
    power = 1.0 + 1.5 * amount if amount > 0 else 1.0 / (1.0 - 0.6 * amount)
    curve = lambda v: float(v) ** power if 0.0 < float(v) < 1.0 else float(v)          # noqa: E731
    out = {**state, **{k: curve(state[k]) for k in LEVELS if k in state}}
    if "bands" in state:
        out["bands"] = [curve(v) for v in state["bands"]]
    return out


class Macros:
    def __init__(self, seed: int = 0) -> None:
        self.seed = seed
        self.x = 0.0                  # avancement de la promenade du chaos : elle accelere sans sauter
        self.last: float | None = None

    def step(self, params: dict, now: float) -> dict:
        dt = 0.0 if self.last is None else min(max(now - self.last, 0.0), 0.25)
        self.last = now
        energy = signed(params, "macro_energy")
        params["macro_tempo"] = 1.0 + ENERGY_TEMPO * energy
        if at_rest(params):
            return params
        base = params_schema.BY_KEY
        out = dict(params)
        get = lambda k: float(out.get(k, base[k].default))          # noqa: E731
        for key, part in ENERGY.items():
            out[key] = _clamp(key, get(key) * (1.0 + part * energy))
        tight = signed(params, "macro_tightness")
        for key in ("smooth_bg", "smooth_logo"):
            out[key] = _clamp(key, get(key) * (1.0 - tight) if tight > 0 else get(key) + (1.0 - get(key)) * -tight)
        out["react_master"] = _clamp("react_master", get("react_master") * (1.0 + TIGHT_REACT * max(tight, 0.0)))
        self._symmetry(out, get, value_of(params, "macro_symmetry"))
        chaos = value_of(params, "macro_chaos")
        if chaos >= EPS:
            self.x += dt / (CHAOS_SLOW_S * (CHAOS_FAST_S / CHAOS_SLOW_S) ** chaos)
            self._chaos(out, get, chaos)
        return out

    @staticmethod
    def _symmetry(out: dict, get, s: float) -> None:
        if s < EPS:
            return
        if get("comp_sym") >= 0.5 or get("comp_auto") >= 0.5:         # la scene a deja sa symetrie : elle se resserre et devient pleine
            out["comp_amount"] = _clamp("comp_amount", get("comp_amount") + (1.0 - get("comp_amount")) * s)
            out["comp_seg"] = int(_clamp("comp_seg", get("comp_seg") + round(SYM_SEG_MORE * s)))
        else:
            out["macro_sym"], out["comp_amount"], out["comp_logo_free"] = symmetry_at(s), 1.0, 1.0      # le fond se plie, le logo reste lisible

    def _chaos(self, out: dict, get, c: float) -> None:
        for n, (key, reach) in enumerate(CHAOS.items()):
            v = get(key) + reach * c * wander(self.x + 7.3 * n, self.seed + n)
            out[key] = _clamp(key, v % CHAOS_WRAP[key]) if key in CHAOS_WRAP else _clamp(key, v)
        for m, (key, reach) in enumerate(CHAOS_LISTS.items()):
            values = out.get(key, params_schema.BY_KEY[key].default)
            out[key] = [_clamp(key, float(v) * (1.0 + reach * c * wander(self.x + 3.1 * i, self.seed + 40 + 10 * m + i))) for i, v in enumerate(values)]
        if c > CHAOS_FX_FROM:                                           # effets eteints dans la scene : ils passent par moments
            on, force = list(out.get("fx_on", [0] * 5)), list(out["fx_int"])
            for i in CHAOS_FX:
                w = wander(0.7 * self.x + 11.0 * i, self.seed + 70 + i)
                if not on[i] and w > 0.0:
                    on[i], force[i] = 1, _clamp("fx_int", 1.2 * w * (c - CHAOS_FX_FROM) / (1.0 - CHAOS_FX_FROM))
            out["fx_on"], out["fx_int"] = on, force