"""Palette « labyrinthe » du fond genere : logique pure de la reaction-diffusion (modele Gray-Scott, motif de Turing).

Python pur (stdlib seulement). La simulation elle-meme tourne sur le GPU (`engine/reaction.py`, `gl_shaders/rd_step.frag`) ;
ici : parametres du modele selon la forme voulue, taille de la grille, germes et nombre de pas par image.
"""
from __future__ import annotations

import functools
import math
import random
from typing import NamedTuple

# (F, K) : taches qui se repoussent et se divisent jusqu'a remplir l'ecran (valeur classique ; mesure en RG32F : 238 taches, aucun contact,
# motif toujours actif apres 12000 pas). En RG16F elle semblait ne jamais se diviser : c'etait un artefact d'arrondi (voir engine/reaction.py).
SPOTS = (0.0367, 0.0649)
MAZE = (0.0290, 0.0570)         # (F, K) : taches soudees en lignes sinueuses (labyrinthe)
BASE_GRID = (384, 216)          # grille AFFICHEE a l'echelle 1 (independante de la fenetre) ; la grille simulee est plus petite, voir `Plan`
STEPS_PER_S = 600.0             # temps simule par seconde a vitesse 1 (en pas de duree 1)
MAX_STEPS = 110                 # plafond par image (au-dela, l'exces est jete : pas de retard qui s'accumule) : x16 avec des basses a fond
SCALE_MIN, SCALE_MAX = 0.3, 2.0     # taille du motif (grille de 1280 x 720 a 0,3 : lignes tres fines)
# Cellules x pas au plus par image, le frein des grilles fines : ~8 ms sur la puce integree du poste de dev (0,66 ns par cellule et par pas en 32 bits, 0,3 en
# 16 bits). Depuis #407 la grille simulee est assez petite pour que x16 tienne dedans a toutes les tailles ; seule la densite variable plafonne.
MAX_CELL_STEPS = 12_500_000
PASS_CELLS = 12_000             # cout fixe d'une passe, en cellules (mesure : une petite grille coute plus cher par cellule)
# Demi-precision (#225) : l'etat en RG16F (W = 1 - U, voir engine/reaction.py) rend un pas ~2 fois moins cher aux grilles fines (mesure, Radeon
# integree : 0,67 -> 0,36 ms a 1280 x 720, 0,30 -> 0,15 ms a 768 x 432) ; HALF_STEP_COST = cout relatif d'un pas pour la securite GPU.
MAX_CELL_STEPS_HALF = 20_000_000
HALF_STEP_COST = 0.55
RESIZE_MIN_S = 0.4              # echelle automatisee : au plus un changement de taille de la grille par ce delai
SEED_COUNT = 40                 # germes de l'etat initial
SEED_RADIUS = 3.0               # rayon d'un germe, en cellules
KICK_SEEDS = 3                  # germes semes par kick
# Apparitions (#187) : bg_rd_spawn = part des kicks qui sement ; bg_rd_bud = un germe ne prend que s'il touche de la matiere (rd_step.frag)
BUD_SEEDS = 4                   # candidats par kick contre le motif (une partie tombe dans le vide et est jetee)
BUD_LEVEL = 0.1                 # V au-dessus duquel une lecture autour du germe compte comme matiere (la matiere visible est au-dessus de 0,2)
DEAD_LEVEL = 0.002              # moyenne de V sous laquelle le motif est considere eteint
WATCH_S = 2.0                   # periode du garde-fou anti-extinction
RESEED_DELAY_S = 0.4            # symetrie ou branches changees : le motif repart des germes apres ce delai sans nouveau changement

# Zones de formes et symetries de colonisation (docs/plans/2026-11-01-labyrinthe-evolution-design.md).
# (F, K) : grosses plages pleines percees de trous (une seule masse connexe, ~50 % de l'image). Trouve par balayage (tools/rd_sweep.py,
# RG32F, 6000 pas) : couverture 0,49, motif toujours actif, chemin lignes -> taches vivant ; voisins sains de tous cotes (0,048 ; 0,060,
# plus proche des 65 % vises, n'est qu'a 0,001 en K de l'envahissement total : ecarte). La bande de transition est etroite : au-dessus de
# F 0,04, K 0,058 ou moins remplit tout l'ecran.
BLOB = (0.0440, 0.0600)
SYM_MODES = ("none", "mirror_lr", "mirror_tb", "quad", "rot")
ZONE_CELLS = (5, 3)             # reseau periodique du bruit des zones, en cellules sur la grille (~un tiers de la hauteur)
ZONE_SPEED = 0.08               # cycles de derive des zones par seconde a bg_rd_drift = 1
FREE_NOISE = 1e-3               # bruit asymetrique ajoute a V a chaque pas, x Liberte (seulement avec une symetrie)
FREE_ZONE = 0.35                # part du bruit non replie dans la carte des zones, x Liberte
FREE_JITTER = 0.04              # decalage max d'une copie de germe (fraction de la hauteur), x Liberte
LAYER_SPREAD = 0.05             # ecart des seuils des couches a bg_rd_layers = 1 (V plafonne vers 0,35 : 0,30 garde la couche du dessus visible)
MAX_PENDING_SEEDS = 32          # file des germes en attente (orbites), les plus anciens jetes au-dela
# Zones vides et zones denses (bg_rd_void) : un bruit a grande echelle, independant de celui des formes, qui derive. Ou il depasse un
# seuil, (F, K) glisse vers VOID_FK (au-dela de la limite d'existence du motif : la matiere s'eteint, progressivement sur le bord) ;
# ou il est bas, la forme est tiree vers les grosses taches (DENSE_PULL).
VOID_FK = (0.037, 0.071)
VOID_CELLS = (3, 2)             # reseau periodique du bruit des vides, en cellules sur la grille (zones plus grandes que celles des formes)
VOID_THR_OFF = 0.92             # seuil du bruit a Vide = 0 : au-dessus de presque tout le bruit (mesure : 0 % de vide)
VOID_THR_FULL = 0.6             # seuil a Vide = 1 : un peu plus de la moitie de l'image vide (mesure sur 12 cycles de derive : 0,53)
VOID_EDGE = 0.1                 # demi-largeur de la transition (bords progressifs : le motif s'amincit avant de disparaitre)
DENSE_THR = 0.5                 # sous ce niveau de bruit, zone dense, x Vide (mesure : ~13 % de l'image strictement dense)
DENSE_PULL = 0.9                # part de la forme tiree vers les taches dans une zone dense, a Vide = 1
VOID_SPEED = 0.7                # vitesse de derive des vides par rapport a celle des formes
# Masque d'expansion (#178) : une carte 0..1 (1 = la matiere vit, 0 = eteinte, bord progressif) qui limite ou le motif a le droit d'exister.
# Meme mecanisme que le Vide (rd_zone.frag : (F, K) glisse vers VOID_FK la ou la carte est basse), formules repliquees en GLSL.
MASK_SHAPES = ("none", "circles", "bands", "gradient", "noise")
MASK_SPEED = 0.05               # cycles de derive des zones par seconde a bg_rd_mask_drift = 1 (une zone qui bouge plus vite que le motif ne se remplit pas)
MASK_EDGE_MIN, MASK_EDGE_SOFT = 0.01, 0.4    # demi-largeur du bord (unites de maille ; unites de valeur pour le degrade) : mini, x douceur
MASK_NOISE_EDGE_MIN, MASK_NOISE_EDGE_SOFT = 0.01, 0.15
MASK_SALT = 11.0                # decalage des indices de cellule du bruit du masque (hache(0, 0) = 0 : un reseau de 1 cellule serait plat)
MASK_NOISE_CENTER = 0.6         # seuil du bruit a taille 0,5 (calibre sur 40 positions de derive a 3 zones : environ la moitie de l'image)
MASK_NOISE_SPREAD = 0.5       # seuil du bruit = 0,5 + (taille - 0,5) x ceci (la part vivante suit a peu pres `taille`)
# Densite variable (#160) : le laplacien (U et V) est multiplie par un facteur ds <= 1 par cellule (la carte (F, K) de rd_zone.frag gagne ce canal) ;
# la longueur d'onde du motif varie en racine de ds (mesure : 16,1 cellules a ds 1, 11,3 a 0,5, 7,7 a 0,25). ds > 1 n'est pas stable (Du = 1, dt = 1).
DENS_MODES = ("none", "magnet", "zones")
DENS_MIN_DS = 0.25              # diffusion au plus dense (intensite 1) : ~2 fois plus fin
DENS_SPEED = 0.03               # cycles de derive des foyers / zones par seconde a bg_rd_dens_drift = 1 (le motif met des centaines de pas a se reorganiser)
DENS_R0, DENS_R1 = 0.15, 0.7    # rayon d'un foyer (hauteur de l'image = 1) = DENS_R0 + DENS_R1 x portee
DENS_THR = (0.35, 0.8)          # zones : densite = smoothstep(ces seuils, bruit)

# Redessin continu (#532, bg_rd_redraw). Wave : une bande traverse l'image, y eteint le motif, et des germes poses juste derriere en font pousser un neuf.
# Living : un autre couple (F, K), ou le motif ne se stabilise jamais. Tout est compte en temps SIMULE : le redessin suit la vitesse du motif.
REDRAW_MODES = ("none", "wave", "living")
WAVE_FK = (0.037, 0.100)        # (F, K) dans la bande : la matiere y meurt bien plus vite que dans un Vide (la bande passe en ~200 unites de temps)
WAVE_TIME = 2400.0              # temps simule d'un passage a Redraw rate = 1 (4 s a x1)
WAVE_WIDTH = 0.18               # largeur de la bande (hauteur de l'image = 1 ; 10 % de la largeur en 16:9)
WAVE_TRAIL = 0.16               # largeur semee derriere la bande : un germe est tenu ~180 unites de temps (a 60, une partie mourait)
WAVE_EDGE = 0.02                # bord progressif
WAVE_WOBBLE, WAVE_FREQ = 0.03, 7.0      # ondulation du front : amplitude (hauteur = 1) et pulsation
WAVE_KICK = 1.5                 # un kick a fond (reaction 1) multiplie l'allure de la bande par 1 + ceci, le temps de son enveloppe
LIVING = ((0.0180, 0.0550), (0.0180, 0.0510))   # (F, K) a la forme 0 (points qui se divisent) et 1 (vers et anneaux) ; mesure : jamais fige
LIVING_GAIN = 1.25              # affichage : V y plafonne plus bas, une partie des anneaux passait sous le seuil des couleurs (0,25)
LIVING_TIME = 1500.0            # temps simule de la bascule vers Living, ou du retour
SOW_SHARE = 0.6                 # part des mailles semees par la bande : placees au hasard et clairsemees, on ne voit pas de rangees et les lignes ont la place de s'etirer
LIVING_KICK_SEEDS = 9           # germes de plus par kick en Living, a la reaction 1
SOW_RADIUS = 3.0                # rayon d'un germe du semis, en cellules affichees
SOW_CELLS = 17.0                # maille du semis, en cellules affichees : a peu pres l'ecart naturel des taches (plus serre, les germes s'affament et meurent)


def feed_kill(shape: float) -> tuple[float, float]:
    """(F, K) du modele : 0 = taches, 1 = labyrinthe, interpolation lineaire (forme bornee a 0..1)."""
    s = min(max(float(shape), 0.0), 1.0)
    return (SPOTS[0] + (MAZE[0] - SPOTS[0]) * s, SPOTS[1] + (MAZE[1] - SPOTS[1]) * s) if 0.0 < s < 1.0 else (SPOTS if s == 0.0 else MAZE)


GAIN_SHAPE = 0.6


class Plan(NamedTuple):
    """Comment la simulation est calculee (#407). Diviser la diffusion par `reduce`^2 donne le meme motif avec `reduce` fois moins de cellules dans
    chaque sens, et rend stable un pas de temps plus grand : `dt` x `ds` <= 1 (rupture mesuree a 1,1). `gain` : une grille grossiere diffuse un peu moins bien,
    le motif sortait plus fin (points 11 %, lignes et taches 4 %) ; correction calee par balayage. Points : 1,24 rend l'ecart exact mais les etire (allongement
    1,15, contre 1,08 sur la grille entiere) ; 1,12 les garde ronds mais 7 % trop serres ; 1,18 : ronds, 3 % de points en plus."""
    reduce: float               # cellules affichees par cellule simulee
    dt: float                   # duree maximale d'un pas
    gain: tuple[float, float] = (1.0, 1.0)     # correction de la diffusion : points (forme 0), lignes et au-dela (forme >= GAIN_SHAPE)

    def ds(self, shape: float) -> float:
        """Facteur de diffusion a la forme `shape` (0..2)."""
        k = min(max(float(shape) / GAIN_SHAPE, 0.0), 1.0)
        return (self.gain[0] + (self.gain[1] - self.gain[0]) * k) / (self.reduce * self.reduce)


FULL = Plan(1.0, 1.0)           # calcul d'avant #407 : grille affichee = grille simulee (reference des tests)
PLAN = Plan(2.0, 3.0, (1.18, 1.08))           # 4 fois moins de cellules, 3 fois moins de pas : lignes de ~7,6 cellules au lieu de 16
PLAN_DENS = Plan(2.0 ** 0.5, 1.8, (1.08, 1.03))     # densite variable (#160) : elle divise deja la diffusion par 4 au plus dense, il faut garder au moins ~5 cellules par ligne


def plan(dens: bool) -> Plan:
    """Le calcul a employer ; `dens` : une densite variable est choisie."""
    return PLAN_DENS if dens else PLAN


class Mask(NamedTuple):
    """Masque d'expansion (forme none = aucune limite) pour un pas de simulation ; `t` = temps de derive integre (cycles)."""
    shape: str = "none"         # MASK_SHAPES
    count: float = 3.0          # nombre de zones (cellules / bandes / periodes / finesse du bruit)
    size: float = 0.5           # part de l'image ou la matiere vit
    angle: float = 0.0          # rotation de la disposition (degres)
    soft: float = 0.4           # douceur des bords 0..1
    invert: bool = False        # la matiere vit hors de la forme
    t: float = 0.0              # derive integree


class Dens(NamedTuple):
    """Densite variable (#160) : mode none = lignes a l'espacement regle partout ; `t` = temps de derive integre (cycles)."""
    mode: str = "none"          # DENS_MODES
    amount: float = 0.7         # intensite 0..1 (1 = diffusion ramenee a DENS_MIN_DS au plus dense)
    reach: float = 0.4          # portee des foyers / taille des zones, 0,1 .. 1
    count: float = 1.0          # nombre de foyers (aimant), 1 .. 4
    t: float = 0.0              # derive integree


class Redraw(NamedTuple):
    """Redessin continu (#532) pour une image ; les valeurs par defaut ne demandent rien."""
    wave: bool = False          # une bande traverse l'image
    pos: float = 0.0            # avancee du passage, 0..1 (hors de l'image aux deux bouts)
    turn: int = 0               # numero du passage : change les germes et l'ondulation
    stretch: float = 0.0        # avancee pendant cette image : la bande et le semis s'allongent d'autant, rien n'est saute a grande vitesse
    pace: float = 1.0           # allure (1 = un passage en WAVE_TIME) : le semis s'allonge d'autant, chaque germe est tenu aussi longtemps
    angle: float = 0.0          # sens de la bande (degres, 0 = vers la droite)
    living: float = 0.0         # part du regime Living, 0..1 (glisse pendant une bascule)
    sow: tuple[float, float] = (0.0, 0.0)      # semis de la bascule : germes dont le tirage tombe dans cet intervalle

    @property
    def on(self) -> bool:
        return self.wave or self.living > 0.0

    @property
    def sows(self) -> bool:
        """Des germes sont poses pendant cette image (en plus de ceux des kicks)."""
        return self.wave or self.sow[1] > self.sow[0]


class Zone(NamedTuple):
    """Reglages des zones et de la symetrie pour un pas de simulation (mix 0 et sym none = comportement d'origine)."""
    mix: float = 0.0            # variete des zones (ecart de forme autour de la forme de base)
    t: float = 0.0              # temps de derive integre (cycles)
    sym: str = "none"           # symetrie de colonisation (SYM_MODES)
    branches: int = 4           # branches de la rotation
    free: float = 0.0           # liberte de la symetrie
    aspect: float = 16 / 9      # largeur / hauteur de la grille (rotations rondes a l'ecran)
    void: float = 0.0           # zones vides (et denses) : 0 = tout est rempli comme avant
    mask: Mask = Mask()         # masque d'expansion (#178) : aucun par defaut
    dens: Dens = Dens()         # densite variable (#160) : aucune par defaut
    redraw: Redraw = Redraw()   # redessin continu (#532) : aucun par defaut


def shape_feed_kill(s: float) -> tuple[float, float]:
    """(F, K) sur l'axe interne 0..2 : 0 = points, 1 = lignes, 2 = taches (lineaire par morceaux, borne). Sur 0..1 : exactement feed_kill."""
    s = min(max(float(s), 0.0), 2.0)
    if s <= 1.0:
        return feed_kill(s)
    if s == 2.0:
        return BLOB
    t = s - 1.0
    return (MAZE[0] + (BLOB[0] - MAZE[0]) * t, MAZE[1] + (BLOB[1] - MAZE[1]) * t)


def living_feed_kill(shape: float) -> tuple[float, float]:
    """(F, K) du regime Living selon Shape (0..1 ; au-dela, comme 1)."""
    s = min(max(float(shape), 0.0), 1.0)
    (f0, k0), (f1, k1) = LIVING
    return f0 + (f1 - f0) * s, (k0 + (k1 - k0) * s if s < 1.0 else k1)


class RedrawClock:
    """Avancee du redessin (#532), en temps simule. Rien ne saute quand on change de mode : le regime Living glisse, la bande entre par le bord."""

    def __init__(self):
        self.reset("none")

    def reset(self, mode: str) -> None:
        """Le motif repart des germes (activation du fond) : Living est la d'emblee, la bande attend au bord."""
        self.living = 1.0 if mode == "living" else 0.0
        self.pos, self.turn = 0.0, 0

    def advance(self, time: float, mode: str, rate: float, kick: float) -> Redraw:
        """Avance de `time` unites de temps simule. `kick` = enveloppe du kick x reaction du fond : elle presse la bande un instant."""
        time, before = max(float(time), 0.0), self.living
        self.living = min(before + time / LIVING_TIME, 1.0) if mode == "living" else max(before - time / LIVING_TIME, 0.0)
        sow = (before, self.living) if self.living > before else (0.0, 0.0)
        if mode != "wave":
            self.pos, self.turn = 0.0, 0
            return Redraw(living=self.living, sow=sow)
        old = self.pos
        if old >= 1.0:                                   # le bout du passage a ete montre : le suivant part du bord
            old, self.turn = 0.0, self.turn + 1
        pace = max(float(rate), 0.0) * (1.0 + WAVE_KICK * max(float(kick), 0.0))
        self.pos = min(old + time / WAVE_TIME * pace, 1.0)
        if self.pos > 1.0 - 1e-9:
            self.pos = 1.0
        return Redraw(wave=True, pos=self.pos, turn=self.turn, stretch=self.pos - old, pace=pace, living=self.living)


def redraw_seeds(mode: str, react: float) -> int:
    """Germes de plus par kick : seulement en Living, selon la reaction du fond."""
    return round(LIVING_KICK_SEEDS * min(max(float(react), 0.0), 2.0)) if mode == "living" else 0


@functools.lru_cache(maxsize=64)
def _wave_span(sym: str, branches: int, aspect: float, angle: float) -> tuple[float, float]:
    """Etendue de l'image repliee le long du sens de la bande (repere isotrope centre) : la bande ne perd pas de temps hors du domaine."""
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    d = [(x - 0.5) * aspect * ca + (y - 0.5) * sa
         for x, y in (_fold(i / 32, j / 18, sym, branches, aspect) for i in range(33) for j in range(19))]
    return min(d) - 0.02, max(d) + 0.02


def wave_uniforms(redraw: Redraw, sym: str, branches: int, aspect: float) -> tuple[float, float, float]:
    """(position du front, longueur effacee, longueur semee) le long du sens de la bande, pour cette image."""
    lo, hi = _wave_span(sym, branches, round(aspect, 3), round(float(redraw.angle), 1))
    around = 2.0 * (WAVE_WOBBLE + WAVE_EDGE)
    trail = WAVE_TRAIL * max(redraw.pace, 0.5)
    path = hi - lo + around + WAVE_WIDTH + WAVE_TRAIL
    grow = 1.1 * redraw.stretch * path / max(1.0 - 1.1 * redraw.stretch, 0.1)
    return lo - 0.5 * around + redraw.pos * (path + grow), WAVE_WIDTH + grow, trail + grow


def wave_value(redraw: Redraw, x: float, y: float, aspect: float, sym: str = "none", branches: int = 4) -> tuple[float, float]:
    """(part effacee 0..1, 1 si seme) au point (x, y), y vers le haut. Replique de rd_zone.frag."""
    if not redraw.wave:
        return 0.0, 0.0
    front, end, trail = wave_uniforms(redraw, sym, branches, aspect)
    x, y = _fold(x, y, sym, branches, aspect)
    a = math.radians(redraw.angle)
    px, py = (x - 0.5) * aspect, y - 0.5
    d, side = px * math.cos(a) + py * math.sin(a), -px * math.sin(a) + py * math.cos(a)
    behind = front + WAVE_WOBBLE * math.sin(side * WAVE_FREQ + 1.7 * (redraw.turn % 64)) - d

    def smooth(v: float) -> float:
        v = min(max(v, 0.0), 1.0)
        return v * v * (3.0 - 2.0 * v)
    return smooth(behind / WAVE_EDGE) * (1.0 - smooth((behind - end) / WAVE_EDGE)), 1.0 if end <= behind <= end + trail else 0.0


def redraw_uniforms(redraw: Redraw, sym: str, branches: int, aspect: float, rows: int) -> list[tuple[str, object]]:
    """Uniforms de rd_zone.frag pour le redessin ; `rows` = hauteur de la grille affichee, en cellules."""
    a = math.radians(redraw.angle)
    front, end, trail = wave_uniforms(redraw, sym, branches, aspect) if redraw.wave else (0.0, 0.0, 0.0)
    return [("u_wave", int(redraw.wave)), ("u_wave_dir", (math.cos(a), math.sin(a))), ("u_wave_front", front), ("u_wave_len", (end, trail)),
            ("u_wave_edge", WAVE_EDGE), ("u_wave_wobble", (WAVE_WOBBLE, WAVE_FREQ, 1.7 * (redraw.turn % 64))), ("u_wave_fk", WAVE_FK),
            ("u_living", float(redraw.living)), ("u_living_fk", list(LIVING)), ("u_sow", tuple(redraw.sow)), ("u_sow_grid", rows / SOW_CELLS),
            ("u_sow_radius", SOW_RADIUS / SOW_CELLS), ("u_sow_share", SOW_SHARE), ("u_sow_salt", float(redraw.turn % 64)), ("u_sow_jitter", FREE_JITTER)]


def void_threshold(void: float) -> float:
    """Seuil du bruit des vides : decroit de VOID_THR_OFF (aucun vide) a VOID_THR_FULL ; `void` borne a 0..1."""
    v = min(max(float(void), 0.0), 1.0)
    return VOID_THR_OFF + (VOID_THR_FULL - VOID_THR_OFF) * v


def _zhash(cx: float, cy: float) -> float:
    """Replique de zhash (rd_zone.frag) : hachage sans sin d'une cellule."""
    p = [(v * 0.1031) % 1.0 for v in (cx, cy, cx)]
    d = p[0] * (p[1] + 33.33) + p[1] * (p[2] + 33.33) + p[2] * (p[0] + 33.33)
    p = [v + d for v in p]
    return ((p[0] + p[1]) * p[2]) % 1.0


def _pnoise(qx: float, qy: float, cx: float, cy: float, salt: float = 0.0) -> float:
    """Replique de pnoise : bruit de valeur periodique (indices modulo la maille)."""
    ix, iy = math.floor(qx), math.floor(qy)
    fx, fy = qx - ix, qy - iy
    fx, fy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
    x0, x1, y0, y1 = ix % cx + salt, (ix + 1) % cx + salt, iy % cy + salt, (iy + 1) % cy + salt   # salt : la cellule (0, 0) ne hache plus a 0
    a = _zhash(x0, y0) + (_zhash(x1, y0) - _zhash(x0, y0)) * fx
    b = _zhash(x0, y1) + (_zhash(x1, y1) - _zhash(x0, y1)) * fx
    return a + (b - a) * fy


def _fold(x: float, y: float, sym: str, branches: int, aspect: float) -> tuple[float, float]:
    """Replique de fold (rd_zone.frag) : coordonnees repliees par la symetrie de colonisation."""
    if sym in ("mirror_lr", "quad"):
        x = 0.5 - abs(x - 0.5)
    if sym in ("mirror_tb", "quad"):
        y = 0.5 - abs(y - 0.5)
    if sym == "rot":
        dx, dy = (x - 0.5) * aspect, y - 0.5
        sector = 2.0 * math.pi / max(int(branches), 2)
        a = math.atan2(dy, dx) % sector
        a = min(a, sector - a)
        r = math.hypot(dx, dy)
        x, y = 0.5 + r * math.cos(a) / aspect, 0.5 + r * math.sin(a)
    return x, y


def mask_cells(count: float) -> tuple[int, int]:
    """Reseau periodique du bruit du masque : 3 zones = VOID_CELLS (3 x 2), 1 -> (2, 2) (un reseau d'une cellule serait plat), 8 -> (8, 5)."""
    c = min(max(float(count), 1.0), 8.0)
    return max(2, round(c)), max(2, round(c * 2.0 / 3.0))


def dens_points(count: float, t: float) -> list[tuple[float, float]]:
    """Foyers de l'aimant (0..1, origine de l'image comme v_uv) : `count` borne a 1..4, positions deterministes qui derivent sur le tore a `t` cycles."""
    n = min(max(int(round(float(count))), 1), 4)
    out = []
    for i in range(n):
        k = float(i + 1)
        vx = (0.4 + 0.6 * _zhash(k, 5.3)) * (1.0 if _zhash(k, 2.9) > 0.5 else -1.0)
        vy = (0.4 + 0.6 * _zhash(k, 1.9)) * (1.0 if _zhash(k, 8.3) > 0.5 else -1.0)
        out.append(((_zhash(k, 3.7) + t * vx) % 1.0, (_zhash(k, 9.1) + t * vy * 0.7) % 1.0))
    return out


def dens_dist(x: float, y: float, px: float, py: float, aspect: float) -> float:
    """Distance (x, y) -> (px, py) sur le tore (la grille boucle), en unites isotropes (hauteur = 1)."""
    dx, dy = (x - px + 0.5) % 1.0 - 0.5, (y - py + 0.5) % 1.0 - 0.5
    return math.hypot(dx * aspect, dy)


def dens_radius(reach: float) -> float:
    return DENS_R0 + DENS_R1 * min(max(float(reach), 0.1), 1.0)


def dens_value(dens: Dens, x: float, y: float, aspect: float, sym: str = "none", branches: int = 4) -> float:
    """Densite 0..1 au point (x, y) (1 = le plus serre). `none` = 0. Replique de rd_zone.frag."""
    if dens.mode not in DENS_MODES[1:]:
        return 0.0
    x, y = _fold(x, y, sym, branches, aspect)
    if dens.mode == "magnet":
        r = dens_radius(dens.reach)
        best = 0.0
        for px, py in dens_points(dens.count, dens.t):
            u = min(max(dens_dist(x, y, px, py, aspect) / r, 0.0), 1.0)
            best = max(best, 1.0 - u * u * (3.0 - 2.0 * u))
        return best
    cx, cy = mask_cells(8.0 - 6.0 * min(max(float(dens.reach), 0.1), 1.0))
    qx, qy = x * cx + dens.t + 5.7, y * cy - 0.6 * dens.t + 2.3
    n = 0.7 * _pnoise(qx, qy, cx, cy, MASK_SALT) + 0.3 * _pnoise(qx * 2.0 + 1.7, qy * 2.0 + 1.7, cx * 2.0, cy * 2.0, MASK_SALT)
    u = min(max((n - DENS_THR[0]) / (DENS_THR[1] - DENS_THR[0]), 0.0), 1.0)
    return u * u * (3.0 - 2.0 * u)


def diffusion_scale(dens: Dens, x: float, y: float, aspect: float, sym: str = "none", branches: int = 4) -> float:
    """Facteur de diffusion ds (DENS_MIN_DS .. 1) de la cellule ; exactement 1 sans mode ou a intensite 0."""
    amount = min(max(float(dens.amount), 0.0), 1.0)
    if dens.mode not in DENS_MODES[1:] or amount <= 0.0:
        return 1.0
    return 1.0 - (1.0 - DENS_MIN_DS) * amount * dens_value(dens, x, y, aspect, sym, branches)


def dens_uniforms(dens: Dens) -> list[tuple[str, object]]:
    """Uniforms de rd_zone.frag pour la densite (foyers calcules ici : le shader ne refait que les distances)."""
    mode = DENS_MODES.index(dens.mode) if dens.mode in DENS_MODES else 0
    amount = min(max(float(dens.amount), 0.0), 1.0)
    pts = dens_points(dens.count, dens.t)
    cells = mask_cells(8.0 - 6.0 * min(max(float(dens.reach), 0.1), 1.0))
    return [("u_dens", mode), ("u_dens_amount", (1.0 - DENS_MIN_DS) * amount), ("u_dens_r", dens_radius(dens.reach)), ("u_dens_n", len(pts)),
            ("u_dens_pts", pts + [(-10.0, -10.0)] * (4 - len(pts))), ("u_dens_cells", tuple(float(c) for c in cells)), ("u_dens_t", float(dens.t)),
            ("u_dens_salt", MASK_SALT)]


def mask_uniforms(mask: Mask) -> list[tuple[str, object]]:
    """Uniforms de rd_zone.frag pour le masque (la meme preparation que mask_value : le shader ne refait que la geometrie)."""
    shape = MASK_SHAPES.index(mask.shape) if mask.shape in MASK_SHAPES else 0
    count = min(max(float(mask.count), 1.0), 8.0)
    size = min(max(float(mask.size), 0.0), 1.0)
    soft = min(max(float(mask.soft), 0.0), 1.0)
    a = math.radians(mask.angle)
    noise = mask.shape == "noise"
    edge = (MASK_NOISE_EDGE_MIN + MASK_NOISE_EDGE_SOFT * soft) if noise else (MASK_EDGE_MIN + MASK_EDGE_SOFT * soft)
    return [("u_mask", shape), ("u_mask_count", count), ("u_mask_size", size), ("u_mask_rot", (math.cos(a), math.sin(a))), ("u_mask_edge", edge),
            ("u_mask_r", min(math.sqrt(size / math.pi), 0.5)), ("u_mask_thr", MASK_NOISE_CENTER + (size - 0.5) * MASK_NOISE_SPREAD),
            ("u_mask_cells", tuple(float(c) for c in mask_cells(count))), ("u_mask_invert", int(bool(mask.invert))), ("u_mask_t", float(mask.t)),
            ("u_mask_salt", MASK_SALT)]


def mask_value(mask: Mask, x: float, y: float, aspect: float, sym: str = "none", branches: int = 4) -> float:
    """Masque d'expansion au point (x, y) de l'image (0..1, y vers le haut comme `v_uv` du shader) : 1 = la matiere vit, 0 = eteinte,
    bord progressif. `none` = 1. Replique de rd_zone.frag (qui en tire la part eteinte, 1 - ceci)."""
    if mask.shape not in MASK_SHAPES[1:]:
        return 1.0
    x, y = _fold(x, y, sym, branches, aspect)
    px, py = (x - 0.5) * aspect, y - 0.5                     # repere isotrope centre (hauteur = 1)
    a = math.radians(mask.angle)
    ca, sa = math.cos(a), math.sin(a)
    rx, ry = px * ca + py * sa, -px * sa + py * ca
    count = min(max(float(mask.count), 1.0), 8.0)
    size = min(max(float(mask.size), 0.0), 1.0)
    soft = min(max(float(mask.soft), 0.0), 1.0)
    if mask.shape == "noise":
        cx, cy = mask_cells(count)
        ux, uy = rx / aspect + 0.5, ry + 0.5                # retour en coordonnees de l'image (cellules du Vide a 3 zones)
        qx, qy = ux * cx + mask.t + 3.1, uy * cy - 0.6 * mask.t + 1.3
        n = 0.7 * _pnoise(qx, qy, cx, cy, MASK_SALT) + 0.3 * _pnoise(qx * 2.0 + 1.7, qy * 2.0 + 1.7, cx * 2.0, cy * 2.0, MASK_SALT)
        f = (MASK_NOISE_CENTER + (size - 0.5) * MASK_NOISE_SPREAD) - n
        e = MASK_NOISE_EDGE_MIN + MASK_NOISE_EDGE_SOFT * soft
    else:
        qx, qy = rx * count + mask.t, ry * count + 0.6 * mask.t   # unites de maille ; bandes de periode 1 (t = 1 boucle), cercles a t = 5
        fx, fy = qx - math.floor(qx), qy - math.floor(qy)
        e = MASK_EDGE_MIN + MASK_EDGE_SOFT * soft
        if mask.shape == "circles":
            r = min(math.sqrt(size / math.pi), 0.5)
            f = r - math.hypot(fx - 0.5, fy - 0.5)
        elif mask.shape == "bands":
            f = size * 0.5 - abs(fx - 0.5)
        else:                                                # gradient : rampe triangulaire
            f = size - abs(fx * 2.0 - 1.0)
    t = min(max((f + e) / (2.0 * e), 0.0), 1.0)
    m = t * t * (3.0 - 2.0 * t)
    return 1.0 - m if mask.invert else m


def orbit_size(sym: str, branches: int) -> int:
    """Nombre de copies d'un germe pour une symetrie (branches de la rotation bornees a 2..8)."""
    if sym == "rot":
        return min(max(int(branches), 2), 8)
    return {"mirror_lr": 2, "mirror_tb": 2, "quad": 4}.get(sym, 1)


def base_seed_count(sym: str, branches: int) -> int:
    """Germes de base de l'etat initial : ~SEED_COUNT au total une fois repetes en orbite."""
    return max(1, round(SEED_COUNT / orbit_size(sym, branches)))


def _orbit(x: float, y: float, sym: str, branches: int, aspect: float) -> list[tuple[float, float]]:
    if sym == "mirror_lr":
        return [(x, y), (1.0 - x, y)]
    if sym == "mirror_tb":
        return [(x, y), (x, 1.0 - y)]
    if sym == "quad":
        return [(x, y), (1.0 - x, y), (x, 1.0 - y), (1.0 - x, 1.0 - y)]
    if sym == "rot":
        n = orbit_size(sym, branches)
        dx, dy = (x - 0.5) * aspect, y - 0.5                 # coordonnees isotropes : rotation bien ronde a l'ecran
        out = []
        for i in range(n):
            a = 2.0 * math.pi * i / n
            ca, sa = math.cos(a), math.sin(a)
            out.append((0.5 + (dx * ca - dy * sa) / aspect, 0.5 + dx * sa + dy * ca))
        return out
    return [(x, y)]


def colonize(points, sym: str, branches: int, free: float, aspect: float, salt: int) -> list[tuple[float, float, float]]:
    """Germes (x, y, rayon) : chaque point repete en orbite selon la symetrie ; la Liberte decale position et rayon de chaque copie
    (deterministe pour `salt`). Sans symetrie, les points sont rendus tels quels avec le rayon par defaut (Liberte sans effet)."""
    if sym not in SYM_MODES[1:]:
        return [(x, y, SEED_RADIUS) for x, y in points]
    free = min(max(float(free), 0.0), 1.0)
    rng = random.Random(salt)
    out = []
    for x, y in points:
        for ox, oy in _orbit(x, y, sym, branches, aspect):
            jx, jy, jr = (rng.uniform(-1.0, 1.0) for _ in range(3))
            if free > 0.0:
                ox += FREE_JITTER * free * jx / aspect
                oy += FREE_JITTER * free * jy
            out.append((ox % 1.0, oy % 1.0, SEED_RADIUS * (1.0 + 0.3 * free * jr)))
    return out


def queue_seeds(pending: list, new: list) -> list:
    """File des germes en attente (orbites : plus de 4 par kick) : ajout a la fin, au plus MAX_PENDING_SEEDS, les plus recents gardes."""
    return (list(pending) + list(new))[-MAX_PENDING_SEEDS:]


def grid_size(scale: float) -> tuple[int, int]:
    """Taille de la grille pour une echelle (0,3..2) : plus grande echelle = grille plus petite = motif plus gros a l'ecran."""
    s = min(max(float(scale), SCALE_MIN), SCALE_MAX)
    return round(BASE_GRID[0] / s), round(BASE_GRID[1] / s)


def sim_size(scale: float, plan_: Plan = FULL) -> tuple[int, int]:
    """Taille de la grille SIMULEE : la grille affichee (`grid_size`) divisee par la reduction du calcul."""
    w, h = grid_size(scale)
    return max(round(w / plan_.reduce), 1), max(round(h / plan_.reduce), 1)


def max_steps(cells: int, half: bool = False) -> int:
    """Pas par image au plus pour une grille simulee de `cells` cellules (au moins 1, au plus MAX_STEPS) ; `half` : etat en demi-precision."""
    return max(1, min(MAX_STEPS, (MAX_CELL_STEPS_HALF if half else MAX_CELL_STEPS) // max(int(cells), 1)))


def substeps(dt: float, speed: float, energy: float, size: tuple[int, int], plan_: Plan, half: bool = False) -> tuple[int, float]:
    """(nombre de pas, duree de chacun) pour cette image. `dt` = duree de l'image, deja multipliee par le master du tempo. La duree s'ajuste : le temps simule
    est exactement celui demande, sans reste d'une image a l'autre (la vitesse ne saccade pas), sauf au-dela du plafond ou l'exces est jete."""
    want = max(float(dt), 0.0) * STEPS_PER_S * max(float(speed), 0.0) * (1.0 + max(float(energy), 0.0))
    if want <= 1e-9:
        return 0, 0.0
    n = math.ceil(want / plan_.dt - 1e-9)
    top = max_steps(size[0] * size[1], half)
    return (top, plan_.dt) if n > top else (n, want / n)


def speed_cap(scale: float, plan_: Plan = PLAN, half: bool = False) -> float:
    """Vitesse maximale obtenue a 60 images/s (au-dela, `substeps` jette l'exces) : plus de 16 partout, sauf avec la densite variable aux tailles fines (#407)."""
    w, h = sim_size(scale, plan_)
    return max_steps(w * h, half) * plan_.dt * 60.0 / STEPS_PER_S


def step_load(scale: float, plan_: Plan = PLAN, half: bool = False, speed: float = 1.0) -> float:
    """Charge GPU de la simulation a 60 images/s, rapportee a celle d'avant #407 a l'echelle 1 (10 pas en 32 bits sur 384 x 216) : suit la grille simulee, la
    vitesse et le format, plafonnee comme la simulation."""
    size = sim_size(scale, plan_)
    n, _dt = substeps(1.0 / 60.0, speed, 0.0, size, plan_, half)
    return n * (size[0] * size[1] + PASS_CELLS) * (HALF_STEP_COST if half else 1.0) / (10.0 * (BASE_GRID[0] * BASE_GRID[1] + PASS_CELLS))


def initial_seeds(seed: int, count: int = SEED_COUNT) -> list[tuple[float, float]]:
    """Positions normalisees (0..1) des germes de l'etat initial, deterministes pour une graine."""
    rng = random.Random(seed)
    return [(rng.random(), rng.random()) for _ in range(count)]


def kick_seeds(kick_index: int, count: int = KICK_SEEDS) -> list[tuple[float, float]]:
    """Positions normalisees (0..1) des germes semes par le kick numero `kick_index` (deterministes)."""
    rng = random.Random(kick_index * 7919 + 17)
    return [(rng.random(), rng.random()) for _ in range(count)]


def kick_spawns(kick_index: int, rate: float) -> bool:
    """Le kick numero `kick_index` seme-t-il ? `rate` = part des kicks (bornee 0..1, invalide = 1) ; tirage deterministe par kick : a 100 %
    tous les kicks sement (comme avant), a 0 % aucun."""
    try:
        rate = float(rate)
    except (TypeError, ValueError):
        rate = 1.0
    if not math.isfinite(rate) or rate >= 1.0:
        return True
    if rate <= 0.0:
        return False
    return random.Random(kick_index * 104729 + 3).random() < rate


def kick_candidates(bud: bool) -> int:
    """Germes tires par kick : plus de candidats quand ils ne prennent que contre le motif."""
    return BUD_SEEDS if bud else KICK_SEEDS


# Fluidite (issue #189) : l'image affichee n'est pas l'etat brut de la simulation mais une copie qui le rattrape en douceur (lissage
# exponentiel, une passe a la taille de la grille). Une soudure ou une rupture, qui fait franchir le seuil a un pont en une image, devient un
# gonflement / amincissement continu. La simulation elle-meme n'est pas touchee (formes, vitesse, couches identiques).
SMOOTH_TAU_MAX = 0.25           # constante de temps de l'affichage a bg_rd_smooth = 1, en secondes
GAP_FLOOR = 0.25                # l'enveloppe du kick sous ce seuil n'ouvre pas l'ecart des couches (son de fond : plus de vibration constante)
GAP_RELEASE = 0.12              # l'ecart se referme avec cette constante de temps (s)
GAP_ATTACK = 0.05               # il s'ouvre avec celle-ci (s) : un kick ouvre l'ecart en ~0,1 s, pas en une image (#312 : l'ecart sautait et gresillait)


def gap_open(prev: float, env: float, dt: float) -> float:
    """Ouverture (0..1) de l'ecart des couches a partir de l'enveloppe du kick `env` : zone morte sous `GAP_FLOOR`, attaque et fermeture
    douces (`prev` = valeur de l'image d'avant). Sans zone morte l'ecart suivait le moindre fremissement de l'enveloppe ; sans attaque
    lissee, chaque kick (vrai ou faux) decalait les trois couches d'un coup."""
    if dt <= 0.0:
        return prev
    x = min(max((float(env) - GAP_FLOOR) / (1.0 - GAP_FLOOR), 0.0), 1.0)
    target = x * x * (3.0 - 2.0 * x)
    if target > prev:
        return prev + (target - prev) * (1.0 - math.exp(-float(dt) / GAP_ATTACK))
    return max(target, prev * math.exp(-float(dt) / GAP_RELEASE))
SEED_REACH = 2.0                # germe doux : profil gaussien coupe a deux rayons
# Hauteur du germe doux : la simulation fait grandir la tache elle-meme (naissance continue) au lieu d'un disque plein pose d'un coup.
# Mesure (check_rd_fluide, kicks toutes les 20 images) : plus gros saut local 80 cellules avec l'ancien disque de V = 1, 52 a 0,4 sans
# lissage, 6 a 10 a 0,4 avec la fluidite 0,5 ; a 0,3 la tache nait encore mais plus lentement (V 0,29 apres 300 pas).
SEED_PEAK = 0.4


def display_alpha(dt: float, smooth: float) -> float:
    """Part de l'ecart a l'etat que l'affichage rattrape pendant `dt` secondes (temps REEL de l'image, pas multiplie par le tempo : un motif
    fige doit quand meme etre rejoint). `smooth` 0..1 : 0 = l'affichage suit l'etat sans retard (rendu d'avant), 1 = tau de 0,25 s."""
    try:
        s = min(max(float(smooth), 0.0), 1.0)
    except (TypeError, ValueError):
        s = 0.0
    if not s == s or s <= 0.0:                              # nan = invalide
        return 1.0
    if dt <= 0.0:
        return 0.0
    return 1.0 - math.exp(-float(dt) / (SMOOTH_TAU_MAX * s))


def seed_value(r: float, radius: float) -> float:
    """V pose par un germe a `r` cellules de son centre (profil gaussien : SEED_PEAK au centre, moitie au rayon, 0 au-dela de SEED_REACH
    rayons). Avec le lissage de l'affichage, la tache nait au centre et grandit au lieu d'apparaitre d'un coup. Meme formule que `rd_step.frag`."""
    if radius <= 0.0 or r > SEED_REACH * radius:
        return 0.0
    return SEED_PEAK * math.exp(-math.log(2.0) * (r / radius) ** 2)
