"""Styles de la fonte du logo (#381) : un axe a part du reglage `melt_*`. Python pur.

Acide est le defaut : le rendu d'avant (trous ronges par un acide), les scenes existantes ne changent pas.
"""
from __future__ import annotations

# (valeur sauvee, cle du nom affiche dans core/labels.py, description)
STYLES: tuple[tuple[str, str, str], ...] = (
    ("acid", "melt.style.acid", "trous ronges par un acide, lisere qui brille (le rendu d'origine)"),
    ("wax", "melt.style.wax", "cire qui coule : les lettres fondent en gouttes qui s'allongent vers le bas"),
    ("glitch", "melt.style.glitch", "bandes qui glissent et se separent en rouge / bleu, comme un ecran qui fond"),
    ("ash", "melt.style.ash", "cendre : le logo se consume du bas vers le haut en braises carrees"),
)
VALUES = tuple(s[0] for s in STYLES)
DEFAULT = "acid"


def index(value) -> int:
    """Numero du style dans le shader (0 = acide) ; valeur inconnue = acide."""
    for i, s in enumerate(STYLES):
        if s[0] == value:
            return i
    return 0


def describe(value) -> str:
    return STYLES[index(value)][2]
