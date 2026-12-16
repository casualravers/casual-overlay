"""Foudre : les styles (issue #399).

Python pur (stdlib seulement). Ordre = ordre de la liste deroulante ; `index` = numero du style dans les shaders (`u_foudre_style`).
Icones : asset/foudre_styles/<valeur>.png (tools/make_foudre_icons.py). Noms affiches en anglais technique (#269) ; descriptions en francais.

Classic est le reseau d'origine, rendu comme avant (aucune des nouveautes ne s'y applique : image pour image identique). Les quatre autres
(Bloom, Mandala, Veins, Wrap) partagent la couleur psychedelique, la respiration avec la musique et l'integration au fond (post.frag).
"""
from __future__ import annotations

# (valeur enregistree, nom affiche, numero dans les shaders, description)
STYLES: tuple[tuple[str, str, int, str], ...] = (
    ("classic", "Classic", 0, "le reseau d'origine, inchange"),
    ("bloom", "Bloom", 1, "le reseau, grand, epais et colore, dont la lumiere agit sur le fond"),
    ("mandala", "Mandala", 2, "arbre fractal en symetrie six fois avec miroir, qui ondule"),
    ("veins", "Veins", 3, "veines procedurales plein ecran, deformees et irisees"),
    ("wrap", "Wrap", 4, "racines fractales qui partent du contour du logo et l'enveloppent"),
)
VALUES = tuple(s[0] for s in STYLES)
DEFAULT = "bloom"
CLASSIC = "classic"
ICON_SIZE = (48, 27)                # vignette de la liste deroulante (16:9)
ICON_DIR = "asset/foudre_styles"    # relatif a la racine du depot / du dossier portable

# Styles dont le dessin vient du graphe `core.foudre.Lightning` (rubans) ; Mandala a son arbre (core/fractal.py), Veins son shader plein ecran.
GRAPH_STYLES = ("classic", "bloom", "wrap")

# Multiplicateurs propres a chaque style : epaisseur des rubans, vitesse de croissance du graphe (en plus du tempo).
WIDTH_K = {"classic": 1.0, "bloom": 2.0, "wrap": 1.8, "mandala": 1.2, "veins": 1.0}
BRIGHT_K = {"classic": 1.0, "bloom": 1.0, "wrap": 0.9, "mandala": 0.5, "veins": 1.0}      # luminosite des traits (les 12 copies du Mandala s'ajoutent)
GLOW_K = {"classic": 1.0, "bloom": 1.0, "wrap": 0.9, "mandala": 0.4, "veins": 1.0}        # lueur autour des traits
GROWTH_K = {"classic": 1.0, "bloom": 3.0, "wrap": 2.4, "mandala": 1.0, "veins": 1.0}


def _row(value) -> tuple:
    for s in STYLES:
        if s[0] == value:
            return s
    return STYLES[1]


def index(value) -> int:
    """Numero du style dans le shader ; valeur inconnue = Bloom (le defaut)."""
    return _row(value)[2]


def label(value) -> str:
    return _row(value)[1]


def describe(value) -> str:
    return _row(value)[3]


def is_classic(value) -> bool:
    return value == CLASSIC


def is_graph(value) -> bool:
    return value in GRAPH_STYLES


def width_k(value) -> float:
    return WIDTH_K.get(value, WIDTH_K["bloom"])


def bright_k(value) -> float:
    return BRIGHT_K.get(value, 1.0)


def glow_k(value) -> float:
    return GLOW_K.get(value, 1.0)


def growth_k(value) -> float:
    return GROWTH_K.get(value, GROWTH_K["bloom"])
