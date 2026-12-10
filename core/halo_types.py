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
)
VALUES = tuple(t[0] for t in TYPES)
DEFAULT = "contour"
ICON_SIZE = (48, 27)                # vignette de la liste deroulante (16:9)
ICON_DIR = "asset/halo_types"       # relatif a la racine du depot / du dossier portable
LEGACY_VALUE = "oval"
AB_DEFAULT = 0.5                    # valeur par defaut des reglages A et B (0 a 1)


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
