"""Routage audio par effet (#198) : chaque chose qui reagit au son peut avoir SA source audio et son dosage.

Python pur (stdlib seulement). Spec : docs/plans/2026-11-25-routage-audio-198.md ; fiche : docs/fonctions/audio.md.

Une LIGNE = un effet ou une reaction (ondulation du fond, pulsation du logo, teinte spectrale...). Deux reglages par ligne routable
(table unique, portee `look`) : `rt_<id>` (source : `herite` = comme la couche, ou une valeur de `audio_layers.SOURCES`) et `rg_<id>`
(dosage 0..2). Par defaut (`herite`, 1.0) la ligne lit le vecteur de sa couche tel qu'avant : ZERO perte, image identique. Une ligne peut avoir un autre
defaut (`Route.default`) : les lignes du halo sont a « Rien » (#259, aucune reaction tant qu'on n'a pas choisi).
Un troisieme reglage, `rn_<id>`, AJOUTE le Noise (#405) a la ligne, en plus de sa source : `none` (defaut) ou `a`.
Les lignes `info` (strobe, foudre, noise) decident deja seules : lecture seule, aucun reglage.
"""
from __future__ import annotations

import math
import random
from collections import namedtuple

from core import audio_layers as al
from core.labels import label as ui_name

INHERIT = "herite"
ROUTE_SOURCES = (INHERIT, *al.SOURCES)
ZONES = ("fond", "logo", "global")
DOSE_MIN, DOSE_MAX = 0.0, 2.0

NOISES = ("none", "a", "b")     # ajout de Noise d'une ligne (#405) : aucun, source A ou source B (#518, core/noise_drive.py) ; jamais "" : un menu Tk remplace une valeur vide par le texte de l'entree
NONE = "rien"            # source « Rien » : aucune reaction (defaut des lignes du halo, #259)

# kind : fx (vecteur shader), vec (vecteur de couche), info (lecture seule) ; default : source par defaut de la ligne (herite, sauf le halo : Rien)
Route = namedtuple("Route", "id zone layer label kind default", defaults=(INHERIT,))

ROUTES: tuple[Route, ...] = (
    Route("bg_wobble", "fond", "bg", ui_name("fx.wobble"), "fx"),
    Route("bg_ripple", "fond", "bg", ui_name("fx.ripple"), "fx"),        # comme la couche = au 1er temps de la mesure ; une source (kick...) = a chacune de ses attaques
    Route("bg_glitch", "fond", "bg", "Glitch", "fx"),
    Route("bg_chroma", "fond", "bg", ui_name("fx.chroma"), "fx"),
    Route("bg_flash", "fond", "bg", "Flash du motif", "vec"),
    Route("bg_scroll", "fond", "bg", "Defilement et damier", "vec"),
    Route("bg_sparkle", "fond", "bg", "Scintillement du motif", "vec"),
    Route("bg_zoom", "fond", "bg", "Zoom", "vec"),                          # reactions du fond genere (#499) : chacune a son curseur (meme nom que la ligne) et sa source
    Route("bg_contrast", "fond", "bg", "Contrast", "vec", "snare"),
    Route("bg_edge", "fond", "bg", "Edge light", "vec", "hats"),
    Route("lg_wobble", "logo", "logo", ui_name("fx.wobble"), "fx"),
    Route("lg_ripple", "logo", "logo", ui_name("fx.ripple"), "fx"),
    Route("lg_glitch", "logo", "logo", "Glitch", "fx"),
    Route("lg_chroma", "logo", "logo", ui_name("fx.chroma"), "fx"),
    Route("lg_pulse", "logo", "logo", ui_name("fx.pulse"), "vec"),
    Route("lg_jitter", "logo", "logo", "Tremblement", "vec"),
    Route("lg_glow", "logo", "logo", "Contour lumineux", "vec"),
    Route("lg_holo", "logo", "logo", ui_name("fx.holo_halo"), "vec"),
    Route("lg_holo_intensity", "logo", "logo", "Halo : intensite", "vec", NONE),    # un reglage du halo = sa ligne (#247), « Rien » par defaut (#259)
    Route("lg_holo_reach", "logo", "logo", "Halo : portee", "vec", NONE),
    Route("lg_holo_warp", "logo", "logo", "Halo : deformation", "vec", NONE),
    Route("lg_holo_dust", "logo", "logo", "Halo : poussiere", "vec", NONE),
    Route("lg_holo_speed", "logo", "logo", "Halo : vitesse", "vec", NONE),
    Route("lg_holo_wobble", "logo", "logo", "Halo : irregularite des anneaux", "vec", NONE),       # (#256)
    Route("lg_melt", "logo", "logo", ui_name("fx.acid_melt"), "vec"),
    Route("lg_cells", "logo", "logo", ui_name("fx.cells"), "vec"),
    Route("breath", "global", None, "Respiration (pulsation)", "vec"),      # sans couche : lisent le son entier (state), pas une couche
    Route("hue", "global", None, "Spectral hue", "vec"),
    Route("strobe", "global", None, "Strobe", "info"),
    Route("foudre", "global", None, ui_name("fx.lightning"), "info"),
    Route("noise", "global", None, "Noise A", "info"),
    Route("noise_b", "global", None, "Noise B", "info"),
)
BY_ID = {r.id: r for r in ROUTES}

# Les effets du shader routables : id -> (couche, indice dans audio_layers.EFFECTS = indice du vecteur u_au_*[i])
FX_LINES = {r.id: (r.layer, al.EFFECTS.index(r.id[3:])) for r in ROUTES if r.kind == "fx"}

# Composante(s) du vecteur (0 basses, 1 aigus, 2 kick) que LIT chaque ligne (shader post.frag et engine/render.py). La teinte n'y est pas :
# elle lit le rapport aigus / graves. L'onde de choc ne lit aucun niveau (amplitude fixe) : seulement l'instant de la derniere attaque
# (4e composante), qu'une source continue (mediums, aigus...) ne donne pas ; rien a completer (`()`). Voir `_fit`.
READS = {"bg_wobble": (0,), "bg_ripple": (), "lg_ripple": (), "bg_glitch": (2,), "bg_chroma": (2,), "bg_flash": (2,), "bg_scroll": (0,), "bg_sparkle": (1,), "bg_zoom": (2,), "bg_contrast": (2,), "bg_edge": (2,),
         "lg_wobble": (0,), "lg_glitch": (2,), "lg_chroma": (2,), "lg_pulse": (2,), "lg_jitter": (1,), "lg_glow": (0,),
         "lg_holo": (0,), "lg_melt": (0,), "lg_cells": (0,), "breath": (0,),
         **{f"lg_holo_{n}": (0,) for n in ("intensity", "reach", "warp", "dust", "speed", "wobble")}}
_PROBE = {"bass": 1.0, "mid": 1.0, "high": 1.0, "beat": 1.0, "since_beat": 0.0, "hit": 1.0, "since_hit": 0.0, "hat": 1.0, "since_hat": 0.0, "snare": 1.0, "since_snare": 0.0,
          "bands": [1.0] * 8, "band_rise": [1e6] * 8, "pulse_since": {g: 0.0 for g in (*al.PULSE_GRIDS, *al.END_GRIDS)}}
_PROVIDES: dict[str, frozenset] = {}


def provides(source: str) -> frozenset:
    """Composantes qu'une source remplit (sondee une fois avec un son ou tout sonne : reste juste si audio_layers change)."""
    got = _PROVIDES.get(source)
    if got is None:
        vec = al.layer_levels(_PROBE, source)
        got = _PROVIDES[source] = frozenset(c for c in range(3) if vec[c] > 0.0)
    return got


LEVEL_LINES = ("bg_zoom", "bg_contrast", "bg_edge")      # lignes pour qui « Bass » choisi a la main = le NIVEAU des basses (son vecteur porte aussi le kick, qui a sa propre source)


def _fit(rid: str, source: str, vec: tuple) -> tuple:
    """Une source choisie pour une ligne doit faire reagir CETTE ligne : si elle ne remplit pas la composante que la ligne lit (aberration sur les
    mediums : pas d'enveloppe de kick ; ondulation sur le kick : pas de basses), cette composante recoit le niveau de la source (sa plus forte
    composante). Une source qui la remplit deja n'est pas touchee (`tout` = comme avant)."""
    reads = READS.get(rid)
    if not reads:
        return vec
    have = provides(source)
    missing = [c for c in reads if c not in have]
    if not missing:
        return vec
    drive = max(vec[0], vec[1], vec[2])
    out = list(vec)
    for c in missing:
        out[c] = drive
    return tuple(out)

# Familles du menu de source (une ligne de separation entre deux familles)
SOURCE_FAMILIES = (
    ("Setting", (INHERIT, "auto", "rien")),
    ("Levels", ("tout", "basses", "mediums", "aigus")),
    ("Bands", tuple(al.BAND_SOURCES)),
    ("Rhythm", ("kick", "frappes", "hats", "snare", "elan")),
    ("Structure", (*al.PULSE_GRIDS, *al.END_GRIDS)),
)


def source_key(rid: str) -> str:
    return "rt_" + rid


def dose_key(rid: str) -> str:
    return "rg_" + rid


def noise_key(rid: str) -> str:
    return "rn_" + rid


def routable() -> tuple[Route, ...]:
    """Les lignes qui ont des reglages (toutes sauf `info`)."""
    return tuple(r for r in ROUTES if r.kind != "info")


def route_specs() -> list[tuple]:
    """(cle, defaut, lo, hi, choices, doc) des reglages de routage, pour la table unique (core/params_schema.py)."""
    out = []
    for r in routable():
        where = {"fond": "du fond", "logo": "du logo", "global": ""}[r.zone]
        out.append((source_key(r.id), r.default, None, None, ROUTE_SOURCES,
                    f"Routage : source audio de « {r.label} » {where} (herite = comme la couche"
                    + (", rien = aucune reaction : le defaut de cette ligne)." if r.default == NONE else ").")))
        out.append((dose_key(r.id), 1.0, DOSE_MIN, DOSE_MAX, None, f"Routage : dosage de « {r.label} » {where} (1 = tel quel)."))
        out.append((noise_key(r.id), NOISES[0], None, None, NOISES, f"Routage : Noise ajoute a « {r.label} » {where}, en plus de sa source (none = aucun, a ou b = la source de Noise, #405, #518)."))
    return out


def route_of(params: dict, rid: str) -> tuple[str, float]:
    """(source, dosage) d'une ligne : source absente ou inconnue -> le defaut de la ligne (herite, « Rien » pour le halo), dosage borne 0..2 (invalide -> 1)."""
    default = BY_ID[rid].default
    src = params.get(source_key(rid), default)
    if src not in ROUTE_SOURCES:
        src = default
    dose = params.get(dose_key(rid), 1.0)
    if isinstance(dose, bool) or not isinstance(dose, (int, float)) or not math.isfinite(dose):
        dose = 1.0                      # NaN (fichier edite a la main) : jamais d'uniform NaN
    return src, min(max(float(dose), DOSE_MIN), DOSE_MAX)


def is_default(params: dict, rid: str | None = None) -> bool:
    """Vrai si la ligne `rid` (ou toutes les lignes si None) est par defaut : sa source par defaut (herite, « Rien » pour le halo), dosage 1."""
    if rid is not None:
        return route_of(params, rid) == (BY_ID[rid].default, 1.0)
    return all(is_default(params, r.id) for r in routable())


# --- Auto map (#387) : une source tiree au hasard (pondere) pour chaque ligne ------------------------------------------------------------------------
AUTOMAP_SOURCES = tuple(s for _family, sources in SOURCE_FAMILIES[1:] for s in sources)        # niveaux, bandes, rythme, grilles (ni herite, ni auto, ni rien)
AUTOMAP_BASE_WEIGHT = 0.3        # poids d'une source qui n'est pas dans le profil de la ligne : possible, rare
AUTOMAP_MIN_SOURCES = 3          # au moins 3 sources differentes dans une carte (pas tout sur la meme)
AUTOMAP_UNDO_MAX = 10            # tirages gardes pour Undo (cote GUI)
AUTOMAP_ATTEMPTS = 8             # tirages successifs essayes avant de corriger a la main une carte trop uniforme
# Poids par profil de lecture de la ligne (`READS` : 0 basses, 1 aigus, 2 kick ; aucun = l'instant de l'attaque ; global = teinte). A ajuster a l'oeil sur de la vraie musique.
AUTOMAP_WEIGHTS = {
    "basses": {"basses": 5, "tout": 3, "sub": 3, "corps": 2, "kick": 1, "mediums": 1, "elan": 1},
    "aigus": {"aigus": 5, "frappes": 3, "hats": 3, "presence": 2, "air": 2, "mediums": 1, "tout": 1},
    "kick": {"kick": 5, "frappes": 2, "hats": 2, "snare": 2, "elan": 2, "basses": 1, "tout": 1},
    "instant": {"kick": 4, "frappes": 3, "hats": 1, "snare": 3, "pouls": 2, "mesure": 2, "fin8": 1},
    "global": {"tout": 4, "basses": 2, "mediums": 2, "aigus": 2},
}


def automap_lines() -> tuple[Route, ...]:
    """Les lignes que l'Auto map tire : routables, hors halo (defaut « Rien », #259)."""
    return tuple(r for r in routable() if r.default != NONE)


def automap_profile(rid: str) -> str:
    """Le profil de poids d'une ligne, d'apres ce qu'elle lit (`READS`)."""
    reads = READS.get(rid)
    if reads is None:
        return "global"
    if not reads:
        return "instant"
    return {0: "basses", 1: "aigus", 2: "kick"}[reads[0]]


def _weights(rid: str) -> list[float]:
    table = AUTOMAP_WEIGHTS[automap_profile(rid)]
    return [float(table.get(s, AUTOMAP_BASE_WEIGHT)) for s in AUTOMAP_SOURCES]


def _draw(seed: int, lines) -> dict[str, str]:
    rng = random.Random(seed)
    return {source_key(r.id): rng.choices(AUTOMAP_SOURCES, weights=_weights(r.id))[0] for r in lines}


def _diversify(table: dict[str, str], lines) -> dict[str, str]:
    """Corrige une carte qui a moins de AUTOMAP_MIN_SOURCES sources : quelques lignes (les plus repetees d'abord) prennent la source la plus naturelle de leur profil
    qui manque encore. Ne change que le minimum de lignes."""
    out = dict(table)
    for r in lines:
        if len(set(out.values())) >= AUTOMAP_MIN_SOURCES:
            break
        key = source_key(r.id)
        if list(out.values()).count(out[key]) < 2:
            continue                                   # seule sur sa source : on ne la defait pas
        used = set(out.values())
        table_w = AUTOMAP_WEIGHTS[automap_profile(r.id)]
        free = [s for s in sorted(table_w, key=table_w.get, reverse=True) if s not in used]
        if free:
            out[key] = free[0]
    return out


def automap(seed: int) -> dict[str, str]:
    """Une source tirable pour chaque ligne de `automap_lines()` : `{rt_<id>: source}`. Tirage pondere par profil de ligne ; meme graine = meme carte ; au moins
    AUTOMAP_MIN_SOURCES sources differentes (nouveau tirage de la graine suivante, jusqu'a AUTOMAP_ATTEMPTS fois, puis correction minimale)."""
    lines = automap_lines()
    seed = int(seed)
    table = {}
    for attempt in range(AUTOMAP_ATTEMPTS):
        table = _draw(seed if attempt == 0 else seed * 1000003 + attempt, lines)
        if len(set(table.values())) >= AUTOMAP_MIN_SOURCES:
            return table
    return _diversify(table, lines)


HALO_LINES = ("intensity", "reach", "warp", "dust", "speed", "wobble")


def migrate_halo_reactions(values: dict) -> dict:
    """Convertit en place les anciennes reactions par reglage du halo (`holo_react_<nom>`, #247, retirees en #259) : une reaction > 0 devient la source de la
    ligne `lg_holo_<nom>` (celle deja choisie, sinon « Comme la couche », l'ancien defaut) avec le dosage `reaction x ancien dosage` (borne 0..2) ; une
    reaction nulle, negative ou invalide est simplement retiree. Sans ancienne cle, rien ne bouge (idempotent). Rend `values`."""
    for n in HALO_LINES:
        old = values.pop(f"holo_react_{n}", None)
        if old is None or isinstance(old, bool) or not isinstance(old, (int, float)) or not math.isfinite(old) or old <= 0.0:
            continue
        rid = f"lg_holo_{n}"
        src = values.get(source_key(rid))
        if src not in ROUTE_SOURCES:
            src = INHERIT
        dose = values.get(dose_key(rid), 1.0)
        if isinstance(dose, bool) or not isinstance(dose, (int, float)) or not math.isfinite(dose):
            dose = 1.0
        values[source_key(rid)] = src
        values[dose_key(rid)] = min(max(float(dose) * float(old), DOSE_MIN), DOSE_MAX)
    return values


def migrate_bg_reactions(values: dict) -> dict:
    """Copie de `values` ou une scene d'avant les curseurs Zoom et Contrast (#499) garde son image. Le zoom suivait la ligne « Flash du motif » : il en reprend la source, le
    dosage et le Noise. Le contraste suivait la snare, au dosage du flash, et seulement si le fond ecoutait tout, auto, la snare ou les frappes : sinon sa ligne vaut « Rien ».
    Une cle neuve deja presente prime (rejouable)."""
    out = dict(values)
    for key_of in (source_key, dose_key, noise_key):
        if key_of("bg_flash") in values:
            old = values[key_of("bg_flash")]
            out.setdefault(key_of("bg_zoom"), "kick" if key_of is source_key and old == "basses" else old)      # le flash sur « Bass » suivait le kick (LEVEL_LINES)
    if dose_key("bg_flash") in values:
        out.setdefault(dose_key("bg_contrast"), values[dose_key("bg_flash")])
    if values.get(source_key("bg_flash")) == NONE or values.get("src_bg", "auto") not in ("auto", "tout", "snare", "frappes"):
        out.setdefault(source_key("bg_contrast"), NONE)
    return out


def routed_ids(params: dict) -> list[str]:
    """Les lignes modifiees, dans l'ordre de la table."""
    return [r.id for r in routable() if not is_default(params, r.id)]


# --- Aides de l'interface (onglet Routage, pastilles) ------------------------------------------------------------------------------------------
SHORT_LABELS = {INHERIT: "Like layer", "tout": "All", "basses": "Bass", "mediums": "Mids", "aigus": "Highs", "kick": "Kick",
                "frappes": "Hits", "hats": "Hats", "snare": "Snare", "rien": "None", "auto": "Auto", "sub": "Sub", "corps": "Body",
                "presence": "Presence", "air": "Air", "elan": "Rise", "pouls": "Pulse", "croches": "8ths", "doubles": "16ths",
                "mesure": "Bar", "phrase8": "Phrase 8", "phrase16": "Phrase 16", "phrase32": "Phrase 32", "fin8": "End 8", "fin16": "End 16",
                "fin32": "End 32"}
LAYER_NAMES = {"bg": "background", "logo": "logo"}
# Plages (Hz) que le mini-spectre surligne ; un evenement (kick, frappes, grilles...) n'a pas de plage. Bandes de engine/audio.py (BANDS, BANDS8).
RANGES_HZ = {"tout": (20.0, 12000.0), "basses": (20.0, 150.0), "mediums": (150.0, 2000.0), "aigus": (2000.0, 10000.0),
             "sub": (20.0, 60.0), "corps": (150.0, 1000.0), "presence": (1000.0, 5000.0), "air": (5000.0, 12000.0)}
SPECTRUM_HZ = (20.0, 20000.0)


def source_label(src: str) -> str:
    """Libelle court (pastille, tableau) ; source inconnue = comme la couche."""
    return SHORT_LABELS.get(src, SHORT_LABELS[INHERIT])


def menu_label(src: str) -> str:
    """Libelle long (entree du menu) : celui des menus de couche, sinon le court."""
    return al.LABELS.get(src, source_label(src))


def pill_text(src: str, dose: float, layer: str | None, noise: str = "none") -> str:
    """« Bass 80 % », « Like background », « Kick + A » (Noise A ajoute, #405) ; le dosage n'est ecrit que s'il n'est pas de 100 %."""
    if src == INHERIT:
        name = f"Like {LAYER_NAMES[layer]}" if layer in LAYER_NAMES else "All sound"      # ligne globale : le son entier, comme avant
    else:
        name = source_label(src)
    pct = int(round(float(dose) * 100))
    text = name if pct == 100 else f"{name} {pct} %"
    return text + (f" + {noise.upper()}" if noise in NOISES[1:] else "")


PILL_CHARS = max(len(pill_text(s, 1.55, layer, "a")) for s in ROUTE_SOURCES for layer in (*LAYER_NAMES, None))     # largeur fixe (en caracteres)


def auto_hint(phase, layer: str, since_hit=None) -> str:
    """Ce qu'Auto donne pour une couche : « Auto : groove -> Basses »."""
    bg, logo = al.auto_sources(phase, since_hit)
    return f"Auto : {phase if phase in al.AUTO_TABLE else 'phase inconnue'} -> {source_label(bg if layer == 'bg' else logo)}"


def source_range_hz(src: str) -> tuple[float, float] | None:
    return RANGES_HZ.get(src)


def _on(params: dict, key: str, i: int) -> bool:
    try:
        return float(params[key][i]) > 0.0
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def _pos(params: dict, *keys: str) -> bool:
    try:
        return all(float(params.get(k, 0.0)) > 0.0 for k in keys)
    except (TypeError, ValueError):
        return False


FX_ON_INDEX = {"wobble": 0, "ripple": 1, "chroma": 2, "glitch": 3}      # ordre des interrupteurs fx_on / fxl_on (different de EFFECTS)
VEC_GATES = {"bg_flash": ("bg_react",), "bg_scroll": ("bg_react",), "bg_sparkle": ("bg_react",), "bg_zoom": ("bg_react", "bg_zoom"),
             "bg_contrast": ("bg_react", "bg_contrast"), "bg_edge": ("bg_react", "bg_edge"), "lg_jitter": ("logo_jitter",),
             "lg_glow": ("logo_glow",), "lg_holo": ("holo_on", "holo_react"), "lg_melt": ("melt_on", "melt_react"),
             "lg_cells": ("cell_on", "cell_react"), "breath": ("breath_pulse",), "hue": ("hue_spectrum",),
             **{f"lg_holo_{n}": ("holo_on", f"holo_{n}") for n in ("intensity", "reach", "warp", "dust", "speed", "wobble")}}     # grisee si son reglage vaut 0 (#259)


def bg_reaction_applies(params: dict, rid: str) -> bool:
    """Le fond genere choisi a-t-il cette reaction (#499) ? Edge light : Coral seulement. Scintillement : les points du Noise field. Zoom et Contrast : tous, sauf la mire
    « Fixed checker » (copie exacte du banc de test)."""
    palette = params.get("bg_palette")
    if rid == "bg_edge":
        return palette == "labyrinthe"
    if rid == "bg_sparkle":
        return palette == "stochastique"
    if rid in ("bg_zoom", "bg_contrast"):
        return not (palette == "test" or (palette == "damier" and params.get("bg_checker_style") == "fixed"))
    return True


def line_enabled(params: dict, rid: str) -> bool:
    """La ligne agit-elle en ce moment ? (grisee sinon) : effet coupe, reaction audio a 0, effet du logo qui suit le fond (lies)."""
    r = BY_ID[rid]
    if r.kind == "info":
        return True
    linked = float(params.get("fx_link", 1.0)) >= 0.5
    if rid in FX_LINES:
        effect = al.EFFECTS[FX_LINES[rid][1]]
        if r.layer == "bg":
            return _on(params, "fx_on", FX_ON_INDEX[effect])
        return not linked and _on(params, "fxl_on", FX_ON_INDEX[effect])
    if rid == "lg_pulse":
        return _on(params, "fx_on", 4) and _pos(params, "logo_pulse")
    if rid in ("lg_jitter", "lg_glow"):
        return _on(params, "fx_on", 4) and _pos(params, *VEC_GATES[rid])
    if r.zone == "fond":                                    # flash, defilement, scintillement : seulement avec le motif genere (pas la video)
        return params.get("bg_mode") == "pattern" and _pos(params, *VEC_GATES[rid]) and bg_reaction_applies(params, rid)
    return _pos(params, *VEC_GATES[rid])


def follows_bg(params: dict, rid: str) -> bool:
    """Vrai si la ligne est ignoree parce que le logo est lie (ses effets du shader suivent la ligne du fond)."""
    return fx_route_id(rid, float(params.get("fx_link", 1.0)) >= 0.5) != rid


def fx_route_id(rid: str, linked: bool) -> str:
    """La ligne dont un effet shader prend les reglages : lies (fx_link = 1), les effets du logo suivent ceux du fond (comme la source,
    la sensibilite, le retard et le lissage de la couche)."""
    return "bg_" + rid[3:] if linked and rid.startswith("lg_") and rid in FX_LINES else rid


NOISE_FX_ORDER = ("wobble", "ripple", "chroma", "glitch")      # ordre des effets du Noise dans le shader (uniforms `u_nz_bg` / `u_nz_logo`) : different de EFFECTS


def is_muted(params: dict, rid: str) -> bool:
    """Vrai si la ligne est COUPEE : source « Rien » ou dosage 0 (#440). Jamais pour « comme la couche » ni « auto » (elles laissent passer du signal)."""
    src, dose = route_of(params, rid)
    return src == NONE or dose <= 0.0


def noise_of(params: dict, rid: str) -> str:
    """La source de Noise que la ligne recoit (#405) : « a », « b » ou « none » (aucune, valeur inconnue, ou dosage a 0). Source « Rien » + Noise = le Noise seul. Le
    dosage regle le son, pas le Noise (sa force est l'Amount de la source), mais a 0 % l'effet est coupe, Noise compris (#440)."""
    noise = params.get(noise_key(rid))
    return noise if noise in NOISES[1:] and route_of(params, rid)[1] > 0.0 else NOISES[0]


def noise_on(params: dict, rid: str) -> bool:
    return noise_of(params, rid) != NOISES[0]


def noise_lines(params: dict, linked: bool) -> dict:
    """Pour chaque couche, un nombre par effet du shader dans l'ordre de `NOISE_FX_ORDER` : 0 sans Noise, 1 pour A, 2 pour B. Lies, le logo suit la ligne du fond."""
    return {layer: tuple(float(NOISES.index(noise_of(params, fx_route_id(prefix + fx, linked)))) for fx in NOISE_FX_ORDER) for layer, prefix in (("bg", "bg_"), ("logo", "lg_"))}


def add_noise(rid: str, vec: tuple, swell: float, hit: float) -> tuple:
    """Le vecteur d'une ligne hors shader avec le Noise ajoute (le plus fort des deux) sur ce qu'elle lit (`READS`) : le coup pour le kick, la houle pour les basses et les
    aigus. La teinte lit un rapport aigus / graves : la houle y joue les aigus."""
    out = list(vec)
    for c in READS.get(rid, (1,)):
        out[c] = max(out[c], hit if c == 2 else swell)
    return tuple(out)


LOGO_REACTION = ("lg_pulse", "lg_jitter", "lg_glow")          # l'ancienne case « logo » du Noise


def noise_table(flags, noise: str = NOISES[1]) -> dict[str, str]:
    """Les ajouts `rn_<id>` qui font la meme chose que les cinq anciennes cases (ondulation, onde, aberration, glitch : fond et logo ; reaction du logo), avec la source `noise`."""
    lines = [(prefix + fx, flags[i]) for i, fx in enumerate(NOISE_FX_ORDER) for prefix in ("bg_", "lg_")] + [(rid, flags[4]) for rid in LOGO_REACTION]
    return {noise_key(rid): noise if flag else NOISES[0] for rid, flag in lines}


def migrate_noise_fx(values: dict, base: dict) -> dict:
    """Copie de `values` ou les cinq cases `noise_fx` (retirees en #405) deviennent des ajouts par ligne, a image identique. `base` : les reglages sous `values` (la
    source en place compte). Une ligne coupee ne recevait pas le Noise des quatre effets (#440) : elle reste sans. La reaction du logo, elle, le recevait quand meme :
    une ligne a 0 % devient « Rien » a 100 % + Noise. Un `rn_<id>` deja present prime ; une liste illisible est ignoree."""
    if "noise_fx" not in values:
        return values
    out = dict(values)
    flags = out.pop("noise_fx")
    if not isinstance(flags, (list, tuple)) or len(flags) != 5 or not all(isinstance(v, (int, float)) for v in flags):
        return out
    seen = {**base, **out}
    for key, noise in noise_table([v >= 1 for v in flags]).items():
        rid = key[3:]
        if key in out:
            continue
        if noise != NOISES[0] and is_muted(seen, rid):
            if rid not in LOGO_REACTION:
                noise = NOISES[0]
            elif route_of(seen, rid)[1] <= 0.0:
                out[source_key(rid)], out[dose_key(rid)] = NONE, 1.0
        out[key] = noise
    return out

def _scaled(vec: tuple, dose: float) -> tuple:
    if dose <= 0.0:
        return al.SILENT
    return (vec[0] * dose, vec[1] * dose, vec[2] * dose, vec[3])


def level_of(vec) -> float:
    """Niveau (0..1) d'un vecteur audio (bass, high, beat, since) : la plus forte de ses trois composantes (voyants de l'onglet Routage)."""
    try:
        return min(max(float(max(vec[0], vec[1], vec[2])), 0.0), 1.0)
    except (TypeError, ValueError, IndexError):
        return 0.0


class RouteBank:
    """Vecteur audio (bass, high, beat, since) de chaque ligne, image par image.

    Ligne par defaut : le vecteur de sa couche tel quel (meme objet : aucun calcul, image identique). `herite` + dosage : le vecteur de la couche
    (deja retarde / lisse) x dosage. Source explicite : un `SourceMixer` et un `LayerFilter` propres a la ligne (memes retard et lissage que la
    couche), puis le dosage ; `auto` prend `auto_source` (la source du tableau des phases pour la couche) avec un fondu quand elle change."""

    def __init__(self) -> None:
        self._mix: dict[str, al.SourceMixer] = {}
        self._filt: dict[str, al.LayerFilter] = {}
        self._info: dict[str, tuple[str, float]] = {}

    def vector(self, now: float, state: dict, params: dict, rid: str, base: tuple, auto_source: str,
               lag: float, smooth: float, kick_layer: str | None = None, like: str | None = None) -> tuple:
        """`like` : lire la source et le dosage d'une autre ligne (logo lie : ses effets suivent la ligne du fond) ; l'etat reste celui de `rid`."""
        src, dose = route_of(params, like or rid)
        if src == INHERIT:
            self._mix.pop(rid, None)
            self._filt.pop(rid, None)
            if dose == 1.0:
                self._info.pop(rid, None)
                return base
            out = _scaled(base, dose)
            self._info[rid] = (INHERIT, max(out[0], out[1], out[2]))
            return out
        resolved = auto_source if src == "auto" else src
        layer = kick_layer or BY_ID[rid].layer or "bg"
        mixer = self._mix.setdefault(rid, al.SourceMixer())
        filt = self._filt.setdefault(rid, al.LayerFilter())
        raw = mixer.levels(now, state, resolved, layer, src == "auto")
        fitted = _fit(rid, resolved, filt.step(now, raw, lag, smooth))
        if rid in LEVEL_LINES and src == "basses":
            fitted = (fitted[0], fitted[1], fitted[0], fitted[3])
        out = _scaled(fitted, dose)
        self._info[rid] = (resolved, max(out[0], out[1], out[2]))
        return out

    def prune(self, active) -> None:
        """Oublie la memoire (fondu, retard, lissage, voyant) des lignes qui ne sont plus calculees : appele a chaque image avec les lignes
        calculees. Sans cela, une ligne remise par defaut puis reroutee rejouerait son vieil historique (onde de choc fantome)."""
        for store in (self._mix, self._filt, self._info):
            for rid in [k for k in store if k not in active]:
                del store[rid]

    def info(self, rid: str) -> tuple[str, float] | None:
        """(source resolue, niveau courant) d'une ligne modifiee, None pour une ligne par defaut (voyant de l'onglet Routage)."""
        return self._info.get(rid)
