"""Styles des cellules du logo (#380) : un axe a part du reglage `cell_*`. Python pur.

Le style change le DESSIN de chaque cellule (bulle, vitrail, noyau, case d'abeille) ; les curseurs `cell_*` gardent leur sens dans tous.
Bulles est le defaut : le rendu d'avant, les scenes existantes ne changent pas.
"""
from __future__ import annotations

# (valeur sauvee, cle du nom affiche dans core/labels.py, description)
STYLES: tuple[tuple[str, str, str], ...] = (
    ("bubbles", "cell.style.bubbles", "disques avec reflet et contour (le rendu d'origine)"),
    ("glass", "cell.style.glass", "cellules polygonales separees par un plomb sombre qui s'epaissit"),
    ("nuclei", "cell.style.nuclei", "cellules vivantes : membrane, corps, gros noyau qui bat"),
    ("hive", "cell.style.hive", "cases hexagonales en aplat qui se retrecissent, la forme du logo reste entiere"),
)
VALUES = tuple(s[0] for s in STYLES)
DEFAULT = "bubbles"


def index(value) -> int:
    """Numero du style dans le shader (0 = bulles) ; valeur inconnue = bulles."""
    for i, s in enumerate(STYLES):
        if s[0] == value:
            return i
    return 0


def describe(value) -> str:
    return STYLES[index(value)][2]
