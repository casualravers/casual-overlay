"""Jetons de design de la fenetre de reglages : une seule source pour les couleurs, rayons, espacements et polices.

Direction : sombre sobre, surfaces en niveaux de gris bleutes, UN accent par partie (LIVE turquoise, OVERLAY violet, SCENES ambre).
Le fond (`BG`) et le panneau (`PANEL`) sont ceux d'audio2wave (`common.GUI_*`) pour que ses panneaux, que l'on ne modifie pas, se
fondent avec les notres. Stdlib seulement.
"""
from __future__ import annotations

# Surfaces, du plus sombre au plus clair
BG = "#1b1e27"          # fenetre (= audio2wave GUI_BG)
PANEL = "#242835"       # panneau / champ (= audio2wave GUI_PANEL_BG)
CARD = "#2c3142"        # bouton neutre, carte
HOVER = "#363c50"       # survol d'un element neutre
LINE = "#343a4d"        # filets et bordures discrets
TROUGH = "#12151c"      # piste des curseurs
SEPARATOR = "#454c62"   # frontiere LIVE | OVERLAY (#424) : neutre, elle n'appartient a aucune des deux parties (ni turquoise, ni violet)

# Texte
FG = "#e7e9ee"
MUTED = "#8993a8"
FAINT = "#5d667b"       # desactive

# Accents, un par partie, et le texte lisible dessus
LIVE = "#3b82f6"
OVERLAY = "#b392ff"
PART_BG = OVERLAY          # repere des reglages qui agissent sur le FOND (#343)
PART_LOGO = "#f2b84b"      # repere des reglages qui agissent sur le LOGO : ambre, a distinguer du violet d'un coup d'oeil (#343)
SCENE = "#ffcf6b"
BAR_LINE = "#ff3b5c"        # trait de debut de mesure dans l'editeur de courbe (Bars loop, comme la grille de rekordbox) ; distinct du rouge du bouton Panique (#478)
ON_ACCENT = "#0b1018"

# Formes
RADIUS = 7              # rayon des boutons et champs (px)
CHECK_RADIUS = 4
PAD_X, PAD_Y = 12, 4    # marges internes d'un bouton (px)

# Typographie (Segoe UI partout : installee sur tout Windows)
FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_SMALL = ("Segoe UI", 9)
FONT_KICKER = ("Segoe UI", 8, "bold")      # petits titres de section
FONT_TITLE = ("Segoe UI", 11, "bold")      # titres des deux grandes parties

# Curseurs « fader metal » (#403, gui/faderscale.py) : la matiere (plaque, rainure, capuchon, verre fume) ; la couleur de zone vient de `skin.accent_for`
FADER_PLATE, FADER_HI, FADER_LO = "#3b3f4a", "#5a6070", "#1b1e26"           # plaque : fond, filet clair (haut), filet sombre (bas)
FADER_SLOT, FADER_SLOT_LO = "#05070a", "#4a4f5c"                            # rainure creusee : fond, filet clair du bas
FADER_CAP = ("#6a7080", "#4d5260", "#3a3e49", "#2c2f38")                    # capuchon : 4 bandes, du clair (haut) au fonce (bas)
FADER_CAP_EDGE = "#0e1014"
FADER_GLASS, FADER_GLASS_HI, FADER_GLASS_LO = "#161a25", "#0b0d13", "#2a3144"   # afficheur : verre fume (pas de noir pur), filets haut / bas
FADER_LED_OFF = "#1a1f2b"
FADER_TINT_SLOT = 0.70                     # #409 : part de l'accent de zone melangee a la rainure, du debut jusqu'au capuchon (la moitie quand le curseur est grise)
FADER_FONT = ("Consolas", 10)               # chiffres de l'afficheur (chasse fixe)
FADER_H, FADER_CAP_W, FADER_CAP_H = 24, 16, 20      # hauteur de la plaque, taille du capuchon (px)
FADER_GAP, FADER_READOUT_W = 6, 66                  # espace plaque / afficheur, largeur du cadre de l'afficheur (px)


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def mix(a: str, b: str, t: float) -> str:
    """Melange de deux couleurs : t = 0 -> a, t = 1 -> b."""
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex([x + (y - x) * t for x, y in zip(ra, rb)])


def lighten(color: str, t: float = 0.14) -> str:
    return mix(color, "#ffffff", t)


def darken(color: str, t: float = 0.14) -> str:
    return mix(color, "#000000", t)


CHIP_BORDER = darken(MUTED, 0.25)       # bordure des pastilles de couleur (#452, #475) : environ 25 % plus foncee que le gris neutre, encore visible sur le fond du panneau
