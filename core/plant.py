"""Plantage d'un motif deja forme dans les zones qui s'ouvrent (labyrinthe, issue #321) : logique pure (aucun GL, aucune fenetre).

Quand le masque d'expansion (#178) ou le Vide rendent une zone vivante, la matiere ne repousse que par diffusion, a une vitesse de front fixe en
cellules par pas : un motif fin colonise donc lentement. Avec `bg_rd_instant` > 0, les cellules qui passent de eteintes a vivantes prennent
l'etat d'un motif mur precalcule (un atlas de 5 tuiles periodiques, une par forme, voir `engine/plant.py`), lu aux coordonnees de la cellule.
Ici : les formes de l'atlas, la cle de son cache, la detection du franchissement, le decalage de lecture et les tranches de preparation.
Spec : docs/plans/2026-12-09-rd-plantage-321.md.
"""
from __future__ import annotations

import math

from core import reaction

STOPS = (0.0, 0.5, 1.0, 1.5, 2.0)    # formes de l'atlas (axe 0..2 de `reaction.shape_feed_kill` : points, lignes, taches)
TILE = 512                            # cote d'une tuile, en cellules (periodique)
PLANT_STEPS = 2000                    # pas de Gray-Scott pour murir une tuile : mesure (512 x 512, 5 formes) : la couverture de V > 0,2 ne bouge plus apres ~1500 pas (points : ~2000)
STEPS_PER_FRAME = 12                  # pas de preparation par image (la moitie si le GPU est charge) : ~1 ms a 512 x 512 ici, ~3 ms sur un GPU faible ; l'atlas entier en ~14 s
SEED_BLOCK = 24                       # un germe par bloc de N x N cellules
SEED_RADIUS = 2                       # rayon d'un germe, en cellules
SEED = 11                             # graine fixe : l'atlas est le meme a chaque calcul (il est mis en cache)
VERSION = 1                           # a incrementer quand le calcul de l'atlas change (invalide le cache)
PLANT_THR = 0.5                       # part de vide au-dessous de laquelle une cellule est vivante
DRIFT = (1.5, 1.1)                    # derive du decalage de lecture de la tuile, en cellules par seconde (axe x, axe y)
PLANT_COST_MS = 0.3                   # cout estime de la passe de plantage par image (securite GPU) ; mesure : voir docs/fonctions/fond.md


def stop_index(shape: float) -> int:
    """Indice de la tuile de l'atlas la plus proche de la forme `shape` (0..2, bornee ; NaN : labyrinthe)."""
    try:
        s = float(shape)
    except (TypeError, ValueError):
        s = 1.0
    if not math.isfinite(s):
        s = 1.0
    s = min(max(s, 0.0), 2.0)
    return min(max(int(round(s / 0.5)), 0), len(STOPS) - 1)


def stop_fk(i: int) -> tuple[float, float]:
    """(F, K) de la forme `i` de l'atlas (indice borne)."""
    return reaction.shape_feed_kill(STOPS[min(max(int(i), 0), len(STOPS) - 1)])


def plant_key() -> str:
    """Cle du cache de l'atlas : decrit tout ce qui change son contenu (une autre cle = le cache est ignore et l'atlas recalcule)."""
    fks = "-".join(f"{f:.4f}_{k:.4f}" for f, k in (stop_fk(i) for i in range(len(STOPS))))
    return f"v{VERSION}-{TILE}-{PLANT_STEPS}-{SEED_BLOCK}-{SEED_RADIUS}-{SEED}-{fks}"


def crossed(prev_gone: float, gone: float, thr: float = PLANT_THR) -> bool:
    """Vrai quand la cellule passe de eteinte (`prev_gone >= thr`) a vivante (`gone < thr`) : la seule qu'on plante. Une cellule qui reste vivante
    ou qui s'eteint n'est jamais touchee."""
    return float(prev_gone) >= thr and float(gone) < thr


def plant_offset(t: float) -> tuple[int, int]:
    """Decalage de lecture de la tuile a l'instant `t` (cellules) : il derive lentement (au plus 1 cellule par image a 20 i/s), donc des cellules
    plantees a des instants proches se suivent sans couture, et la meme cellule replantee plus tard montre un autre motif."""
    return int(math.floor(float(t) * DRIFT[0])), int(math.floor(float(t) * DRIFT[1]))


def total_steps() -> int:
    """Pas de calcul de tout l'atlas."""
    return len(STOPS) * PLANT_STEPS


def plant_batch(done: int, total: int, slow: bool) -> int:
    """Pas de preparation a faire a cette image (0 une fois fini). `slow` (GPU charge) : moitie moins, un au moins."""
    left = int(total) - int(done)
    if left <= 0:
        return 0
    return min(left, max(STEPS_PER_FRAME // 2, 1) if slow else STEPS_PER_FRAME)
