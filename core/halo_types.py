"""Halo holographique : les types de halo (issue #353).

Python pur (stdlib seulement). Ordre = ordre de la liste deroulante ; `index` = numero du type dans gl_shaders/post.frag (`u_holo_type`).
Icones : asset/halo_types/<valeur>.png (tools/make_halo_icons.py). Noms affiches en anglais technique (#269) ; descriptions en francais.

Tous les types sauf `oval` partent du meme champ (distance au contour du sujet, holo.frag) et ne different que par la facon de le transformer en
lumiere dans post.frag ; `oval` garde son propre champ (holo_legacy.frag, le halo d'avant #240). Les formules qui se calculent sans carte graphique
(valeur reelle des reglages A / B, onde du Sonar, tubes du Neon, rais des Rays, copies d'Echo, decalage du Prism) sont ici ; post.frag les reproduit
(meme regle que core/holo.py).
"""
from __future__ import annotations

import math

# (valeur enregistree, nom affiche, numero dans le shader, description, nom du reglage A, nom du reglage B ; "" = pas de reglage)
TYPES: tuple[tuple[str, str, int, str, str, str], ...] = (
    ("contour", "Contour", 0, "anneaux irises qui suivent le contour du sujet (le halo actuel)", "", ""),
    ("oval", "Oval", 1, "anneaux ovales centres (le halo d'avant les retouches de #240)", "", ""),
    ("sonar", "Sonar", 2, "une onde (ou quelques-unes) qui part du contour et s'eteint en s'eloignant", "Waves", "Width"),
    ("neon", "Neon", 3, "tubes fins a distance croissante du contour : coeur blanc et lueur coloree", "Tubes", "Gap"),
    ("rays", "Rays", 4, "rayons de lumiere qui partent du sujet", "Rays", "Length"),
    ("echo", "Echo", 5, "copies decalees et attenuees du sujet, qui tournent autour de lui", "Copies", "Spacing"),
    ("prism", "Prism", 6, "silhouette separee en rouge, vert et bleu : franges colorees le long du contour", "Split", "Spin"),
    # #363 : les types de la maquette. Tous lisent le meme champ (v = 1 contre le sujet, 0 a la portee) ; rendus a l'ecran, pas de passe de rendu a part
    # (Sparks et Arcs sont dessines dans le shader a partir du champ : cellules de particules, filaments angulaires).
    ("sparks", "Sparks", 7, "etincelles qui s'echappent du contour et s'eloignent en s'eteignant", "Density", "Speed"),
    ("arcs", "Arcs", 8, "arcs electriques : filaments irreguliers qui jaillissent du sujet et changent de place", "Arcs", "Jitter"),
    ("aurora", "Aurora", 9, "rideaux de lumiere ondulants autour du sujet", "Bands", "Sway"),
    ("halftone", "Halftone", 10, "trame de points dont la taille suit la proximite du contour", "Dots", "Contrast"),
    ("holo_grid", "Holo grid", 11, "grille lumineuse qui epouse le contour, avec un balayage", "Cells", "Line"),
    ("corona", "Corona", 12, "couronne solaire : flammes qui jaillissent du contour", "Flares", "Length"),
    ("smoke", "Smoke", 13, "fumee qui derive au-dessus du contour", "Puffs", "Rise"),
    ("glitch", "Glitch", 14, "bandes horizontales decalees et separees en cyan / magenta", "Slices", "Shift"),
)
VALUES = tuple(t[0] for t in TYPES)
DEFAULT = "contour"
ICON_SIZE = (48, 27)                # vignette de la liste deroulante (16:9)
ICON_DIR = "asset/halo_types"       # relatif a la racine du depot / du dossier portable
LEGACY_VALUE = "oval"
AB_DEFAULT = 0.5                    # valeur par defaut des reglages A et B (0 a 1)

# ---- styles de texture (#364) : un axe a part du type. (valeur, nom affiche, description, saturation de base)
STYLES: tuple[tuple[str, str, str, float], ...] = (
    ("holo", "Holo", "rendu irise et holographique (le halo actuel, inchange)", 0.0),
    ("cartoon", "Cartoon", "aplats colores a bords nets, contour sombre", 0.9),
    ("pastel", "Pastel", "aplats doux et clairs, peu satures", 0.4),
)
STYLE_VALUES = tuple(s[0] for s in STYLES)
STYLE_DEFAULT = "holo"
STYLE_LEVELS = (2.0, 8.0)           # nombre de paliers (holo_levels)
STYLE_OUTLINE_MAX = 0.35            # lumiere retiree au bord des paliers a holo_outline = 1 (assombrit le fond, jamais de noir plein)


def _row(value) -> tuple:
    for t in TYPES:
        if t[0] == value:
            return t
    return TYPES[0]


def index(value) -> int:
    """Numero du type dans le shader ; valeur inconnue = Contour."""
    return _row(value)[2]


def label(value) -> str:
    return _row(value)[1]


def describe(value) -> str:
    return _row(value)[3]


def names_ab(value) -> tuple[str, str]:
    """Noms affiches des reglages A et B de ce type (« » : le type n'en a pas)."""
    row = _row(value)
    return row[4], row[5]


def has_ab(value) -> bool:
    return bool(_row(value)[4])


def style_index(value) -> int:
    """Numero du style dans le shader (0 = holo) ; valeur inconnue = holo."""
    for i, s in enumerate(STYLES):
        if s[0] == value:
            return i
    return 0


def style_label(value) -> str:
    return STYLES[style_index(value)][1]


def style_describe(value) -> str:
    return STYLES[style_index(value)][2]


def style_base_sat(value) -> float:
    """Saturation de base du style (multipliee par le curseur holo_sat) ; 0 pour holo (le style n'est pas applique)."""
    return STYLES[style_index(value)][3]


def style_applies(halo_type) -> bool:
    """Vrai si le style de texture s'applique a ce type : tous sauf Oval, le halo d'origine gele (#291)."""
    return halo_type != LEGACY_VALUE


def style_steps(levels) -> int:
    """Nombre entier de paliers (memes arrondis que le shader : floor(x + 0.5), 2 a 8) ; NaN = 4."""
    try:
        x = float(levels)
    except (TypeError, ValueError):
        return 4
    if x != x:
        return 4
    return int(min(max(math.floor(x + 0.5), STYLE_LEVELS[0]), STYLE_LEVELS[1]))


def style_level(strength, levels, edge) -> float:
    """Miroir du shader (`halo_texture`) : niveau aplati 0..1 d'une lumiere de force `strength` (>= 0). `edge` 0 = degrade doux, 1 = marche franche.
    La force est d'abord ramenee dans [0, 1) par 1 - exp(-1,4 x) ; chaque palier est plat, le bord entre deux paliers a une largeur 0,5 x (1 - edge) + 0,01."""
    n = style_steps(levels)
    e = min(max(float(edge), 0.0), 1.0) if float(edge) == float(edge) else 0.8
    x = (1.0 - math.exp(-1.4 * max(float(strength), 0.0))) * n
    k = math.floor(x)
    f = x - k
    w = 0.5 * (1.0 - e) + 0.01
    s = min(max((f - (0.5 - w)) / (2.0 * w), 0.0), 1.0)
    s = s * s * (3.0 - 2.0 * s)
    return (k + s) / n


def uses_field(value) -> bool:
    """Vrai si le type lit le champ du jump flooding (holo.frag) ; faux pour Oval (holo_legacy.frag)."""
    return _row(value)[0] != LEGACY_VALUE


def migrate_legacy(saved: dict) -> dict:
    """Conversion d'une scene ou d'un fichier d'avant #353 : `holo_legacy` (case « Halo d'origine », #291) devient `holo_type`.
    1 -> oval, 0 -> contour ; ne touche pas un `holo_type` deja present. Rend `saved` (modifie en place) sans la cle `holo_legacy`."""
    if "holo_legacy" in saved:
        old = saved.pop("holo_legacy")
        if "holo_type" not in saved:
            try:
                on = float(old) >= 0.5
            except (TypeError, ValueError):
                on = False
            saved["holo_type"] = LEGACY_VALUE if on else DEFAULT
    return saved


def _unit(x) -> float:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return AB_DEFAULT
    if x != x:
        return AB_DEFAULT
    return min(max(x, 0.0), 1.0)


# ---- reglages A / B -> valeurs reelles (miroir GLSL : memes formules dans post.frag)
def sonar_waves(a) -> int:
    return 1 + int(math.floor(_unit(a) * 2.0 + 0.5))       # 1 a 3 ondes (arrondi comme GLSL : floor(x + 0.5))


def sonar_width(b) -> float:
    return 0.02 + 0.08 * _unit(b)                          # largeur de l'onde, en unites de v


SONAR_SPEED = 0.35                                         # tours de l'onde par unite de phase du halo


def sonar_front(phase: float, k: int, n: int) -> float:
    """Position (en v, 1 = contre le sujet, 0 = a la portee) de la k-ieme onde sur n : elle part du contour et s'eloigne."""
    age = (phase * SONAR_SPEED + k / max(n, 1)) % 1.0
    return 1.0 - age


def sonar_light(v: float, phase: float, a, b) -> float:
    n, w = sonar_waves(a), sonar_width(b)
    total = 0.0
    for k in range(n):
        f = sonar_front(phase, k, n)
        age = 1.0 - f
        total += math.exp(-(((v - f) / w) ** 2)) * (1.0 - age) ** 1.5
    return total


def neon_tubes(a) -> int:
    return 1 + int(math.floor(_unit(a) * 4.0 + 0.5))       # 1 a 5 tubes


def neon_gap(b) -> float:
    return 0.06 + 0.18 * _unit(b)                          # ecart entre deux tubes, en unites de v


NEON_CORE = 0.012                                          # demi-largeur du coeur (en v)
NEON_GLOW = 0.05                                           # demi-largeur de la lueur (en v)


def neon_levels(a, b) -> list[float]:
    """Niveaux de v des tubes (le premier au plus pres du sujet) ; un tube au-dela de la portee (v <= 0,02) disparait."""
    gap = neon_gap(b)
    return [lv for lv in (1.0 - gap * (i + 1) for i in range(neon_tubes(a))) if lv > 0.02]


def neon_light(v: float, a, b) -> float:
    total = 0.0
    for lv in neon_levels(a, b):
        d = v - lv
        total += math.exp(-((d / NEON_CORE) ** 2)) + 0.5 * math.exp(-((d / NEON_GLOW) ** 2))
    return total


def rays_count(a) -> int:
    return 6 + int(math.floor(_unit(a) * 42.0 + 0.5))      # 6 a 48 rais


def rays_length(b) -> float:
    return 0.35 + 0.65 * _unit(b)                          # part de la portee couverte par les rais


def rays_mask(angle: float, count: int, phase: float) -> float:
    """Rais autour du sujet : 0..1, `count` rais sur le tour, qui tournent doucement avec la phase."""
    return (0.5 + 0.5 * math.sin(count * angle + phase * 0.6)) ** 3


def echo_copies(a) -> int:
    return 2 + int(math.floor(_unit(a) * 6.0 + 0.5))       # 2 a 8 copies


def echo_spacing(b) -> float:
    return 0.015 + 0.075 * _unit(b)                        # decalage de la premiere copie, en hauteurs d'ecran


def echo_offset(k: int, phase: float, b) -> tuple[float, float]:
    """Decalage (x, y) en hauteurs d'ecran de la k-ieme copie (k = 1..n) : sur un cercle qui tourne avec la phase."""
    theta = phase * 0.7 + k * 0.45
    r = echo_spacing(b) * k
    return r * math.cos(theta), r * math.sin(theta)


def echo_fade(k: int, n: int) -> float:
    return (1.0 - k / (n + 1.0)) ** 1.5


# ---- types de #363 : reglages A / B -> valeurs reelles (miroirs GLSL, memes arrondis floor(x + 0.5))
def sparks_density(a) -> float:
    return 0.04 + 0.26 * _unit(a)                          # part des cellules qui portent une etincelle


def sparks_speed(b) -> float:
    return 0.25 + 1.25 * _unit(b)                          # tours de vie par unite de phase


def arcs_count(a) -> int:
    return 1 + int(math.floor(_unit(a) * 5.0 + 0.5))       # 1 a 6 arcs


def arcs_jitter(b) -> float:
    return 0.02 + 0.16 * _unit(b)                          # amplitude angulaire des zigzags (radians)


def aurora_bands(a) -> int:
    return 2 + int(math.floor(_unit(a) * 4.0 + 0.5))       # 2 a 6 rideaux


def aurora_sway(b) -> float:
    return 0.3 + 1.7 * _unit(b)                            # vitesse et amplitude d'ondulation


def halftone_cell(a) -> float:
    return 5.0 + 11.0 * _unit(a)                           # taille d'une maille, en pixels a 720 p


def halftone_contrast(b) -> float:
    return 0.6 + 1.4 * _unit(b)                            # pente de la taille des points


def grid_cell(a) -> float:
    return 8.0 + 24.0 * _unit(a)                           # taille d'une maille, en pixels a 720 p


def grid_line(b) -> float:
    return 0.06 + 0.2 * _unit(b)                           # epaisseur du trait (part de la maille)


def corona_flares(a) -> int:
    return 5 + int(math.floor(_unit(a) * 19.0 + 0.5))      # 5 a 24 flammes


def corona_length(b) -> float:
    return 0.3 + 0.7 * _unit(b)                            # part de la portee atteinte par les flammes les plus longues


def smoke_puffs(a) -> float:
    return 2.0 + 8.0 * _unit(a)                            # taille des volutes (frequence du bruit)


def smoke_rise(b) -> float:
    return 0.1 + 0.9 * _unit(b)                            # vitesse de montee


def glitch_slices(a) -> int:
    return 6 + int(math.floor(_unit(a) * 26.0 + 0.5))      # 6 a 32 bandes sur la hauteur


def glitch_shift(b) -> float:
    return 0.01 + 0.09 * _unit(b)                          # decalage maximal des bandes, en hauteurs d'ecran


def range_mask(v: float) -> float:
    """Masque de portee commun aux nouveaux types : 0 hors de la portee (v = 0), 1 des v = 0,1 (smoothstep(0, 0,1, v) du shader)."""
    x = min(max(v / 0.1, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


PRISM_TAPS = 6                                             # bandes du spectre (rouge a violet), de la plus proche a la plus eloignee du contour


def prism_split(a) -> float:
    return 0.006 + 0.04 * _unit(a)                         # largeur totale du spectre, en hauteurs d'ecran


def prism_spin(b) -> float:
    return (_unit(b) - 0.5) * 2.0 * math.pi                # rotation de la direction de dispersion (milieu de course = 0 = vers l'exterieur)


def prism_band_offset(j: int, a) -> float:
    """Decalage (hauteurs d'ecran, vers le sujet) de la lecture de la bande j (0 a PRISM_TAPS - 1) : la bande j couvre la distance au contour de j / PRISM_TAPS a (j + 1) / PRISM_TAPS du spectre."""
    return prism_split(a) * (j + 1) / PRISM_TAPS
