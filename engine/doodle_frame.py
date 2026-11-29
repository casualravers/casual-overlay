"""Cadre des photos du public (#276) : dessine, AUTOUR de la photo, une bordure noire fine ou un cadre de tableau en bois sombre a filet or.

Le cadre est ajoute a l'image au decodage (`engine.doodle_feed.decode`), donc il est dans la meme texture que la photo : il passe dans la passe du logo
avec tous ses effets (ondulation, glitch, couleurs, symetrie...). Les images sont GENEREES ici (Pillow), a la taille exacte de la photo : rien n'est etire,
aucun fichier d'image a livrer. Les marges viennent de `core.doodles.frame_margin` (pur, teste).
"""
from __future__ import annotations

from core import doodles as dd
from engine.deps import PIL_Image, PIL_ImageDraw

# bois sombre (du bord vers la photo : moulure exterieure en six filets, bande a billes, levre interieure a filet or)
WOOD = ("#1b0f08", "#3a2113", "#5a331c", "#7a4a2c", "#3a2113", "#1b0f08")
BAND = "#5a331c"
GOLD = "#c9972b"
FILET = "#d9a933"
LIP = ("#3a2113", FILET, "#1b0f08")


def add_frame(img, style: str):
    """Photo (image Pillow RGBA) -> nouvelle image Pillow RGBA plus grande : la photo au centre, intacte, le cadre autour. `style` inconnu ou "none" : la meme image."""
    w, h = img.size
    m = dd.frame_margin(w, h, style)
    if m <= 0:
        return img
    big_w, big_h = w + 2 * m, h + 2 * m
    if style == "noir":
        canvas = PIL_Image.new("RGBA", (big_w, big_h), (0, 0, 0, 255))
    else:
        canvas = _wood(big_w, big_h, m)
    canvas.alpha_composite(img, (m, m))
    return canvas


def _wood(big_w: int, big_h: int, m: int):
    """Cadre en bois sombre de marge `m` : moulure a six filets, bande a billes et rosettes dorees, levre a filet or (proportions de la maquette validee)."""
    canvas = PIL_Image.new("RGBA", (big_w, big_h), WOOD[0])
    draw = PIL_ImageDraw.Draw(canvas)
    b = m / 1.03                                   # unite : le cadre entier fait 1,03 b (0,5 moulure + 0,28 bande + 0,25 levre)
    sw = b * 0.5 / 6                                # largeur d'un filet de la moulure
    band_w = b * 0.28
    o = 0.0

    def fill(color, inset: float) -> None:        # rectangles pleins emboites : le plus interieur peint tout l'interieur, la photo le recouvre
        i = int(round(inset))
        draw.rectangle([i, i, big_w - 1 - i, big_h - 1 - i], fill=color)

    for color in WOOD:
        fill(color, o)
        o += sw
    fill(BAND, o)
    mid = o + band_w / 2                            # axe de la bande : billes et rosettes y sont centrees
    o += band_w
    for color in LIP:
        fill(color, o)
        o += sw

    def disc(cx: float, cy: float, r: float, color) -> None:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)

    bead, step, clear = max(b * 0.10, 1.0), b * 0.42, b * 0.9
    for axis_len, fixed_a, fixed_b, horizontal in ((big_w, mid, big_h - mid, True), (big_h, mid, big_w - mid, False)):
        n = max(int((axis_len - 2 * clear) / step), 1)
        for k in range(n + 1):
            pos = clear + (axis_len - 2 * clear) * k / n
            for fixed in (fixed_a, fixed_b):
                disc(pos, fixed, bead, GOLD) if horizontal else disc(fixed, pos, bead, GOLD)
    for cx, cy in ((mid, mid), (big_w - mid, mid), (mid, big_h - mid), (big_w - mid, big_h - mid)):    # rosettes des coins
        disc(cx, cy, b * 0.36, GOLD)
        disc(cx, cy, b * 0.27, WOOD[1])
        disc(cx, cy, b * 0.14, GOLD)
    for cx, cy in ((big_w / 2, mid), (big_w / 2, big_h - mid), (mid, big_h / 2), (big_w - mid, big_h / 2)):  # milieu de chaque cote
        disc(cx, cy, b * 0.22, GOLD)
        disc(cx, cy, b * 0.09, WOOD[1])
    return canvas
