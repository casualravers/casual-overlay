#!/usr/bin/env python3
"""Fabrique les icones de la liste Â« Type Â» du halo holographique (issue #353) : `asset/halo_types/<valeur>.png`, une vignette du VRAI halo de
chaque type, rendue avec le shader de l'appli (Renderer, contexte OpenGL autonome), sur un sujet de reference.

    python tools/make_halo_icons.py [--planche sortie.png]

Deterministe (pas de temps fixes) : relancer rend les memes images. `--planche` ecrit en plus une planche agrandie de tous les types, nommes, pour
juger a l'oeil. Fond : couleur des panneaux (theme.PANEL)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gui"))

import numpy as np                     # noqa: E402
from PIL import Image, ImageDraw       # noqa: E402

import audio2wave_gl as gl             # noqa: E402
import theme as T                      # noqa: E402
from core import halo_types as ht      # noqa: E402

RENDER = (384, 216)                    # rendu 8 x la vignette, reduit en douceur
QUIET = {"bass": 0.0, "mid": 0.0, "high": 0.0, "rms": 0.0, "beat": 0.0, "since_beat": 9.0, "beats": 0}
SUBJECT_SCALE = 0.46                  # le sujet occupe une bonne part du cadre : le halo REMPLIT la vignette (comme les textures de la liste Champ, #361)
CROP = 0.74                            # on ne garde que le centre du rendu (fraction de la largeur et de la hauteur) : plus de grand fond vide
FRAMES = 24                            # images avant la capture (la phase des ondes avance, tous les types sont a un instant representatif)
DT = 0.05
ICON_AB = {"sparks": (1.0, 0.5), "arcs": (1.0, 0.8), "glitch": (0.3, 1.0)}                 # reglages A / B propres a la vignette (jamais ceux de l'appli) : Sparks plus dense, pour qu'on le lise en 48 x 27


def _rgb(color: str) -> bytes:
    color = color.lstrip("#")
    return bytes(int(color[i:i + 2], 16) for i in (0, 2, 4))


def subject() -> np.ndarray:
    """Sujet de reference : une plaque pleine avec un trou (la forme se lit, le halo la suit)."""
    logo = np.zeros((128, 256, 4), np.uint8)
    logo[20:108, 20:236] = (255, 255, 255, 255)
    logo[50:80, 60:120] = (0, 0, 0, 0)
    return logo


def render_type(ctx, fbo, value: str) -> Image.Image:
    p = dict(gl.DEFAULT_PARAMS, logo_x=0.5, logo_y=0.5, logo_scale=SUBJECT_SCALE, logo_opacity=1.0, logo_glow=0.0, logo_pulse=0.0, logo_jitter=0.0,
             bg_mode="live", fx_on=[0] * 5, holo_on=1.0, holo_type=value, holo_a=ICON_AB.get(value, (0.5, 0.5))[0], holo_b=ICON_AB.get(value, (0.5, 0.5))[1], holo_intensity=1.2, holo_reach=1.0, holo_dust=0.0, holo_warp=0.0,
             holo_wobble=0.0, auto_master=0.0)
    r = gl.Renderer(ctx, RENDER, None)
    r.video_tex.write(_rgb(T.PANEL) * (RENDER[0] * RENDER[1]))
    r.set_logo(subject(), "x")
    for i in range(FRAMES):
        r.draw(fbo, RENDER, QUIET, p, DT * (i + 1))
    w, h = RENDER
    raw = np.frombuffer(fbo.read(components=3), dtype=np.uint8).reshape(h, w, 3)[::-1]
    img = Image.fromarray(np.ascontiguousarray(raw), "RGB")
    cw, ch = int(w * CROP), int(h * CROP)
    left, top = (w - cw) // 2, (h - ch) // 2
    return img.crop((left, top, left + cw, top + ch))


def main(argv: list[str]) -> int:
    sheet_path = Path(argv[argv.index("--planche") + 1]) if "--planche" in argv else None
    ctx = gl.moderngl.create_standalone_context()
    fbo = ctx.framebuffer(color_attachments=[ctx.texture(RENDER, 4)])
    out = ROOT / ht.ICON_DIR
    out.mkdir(parents=True, exist_ok=True)
    big = []
    for value, label, _i, _d, _a, _b in ht.TYPES:
        img = render_type(ctx, fbo, value)
        img.resize(ht.ICON_SIZE, Image.LANCZOS).save(out / f"{value}.png")
        big.append((label, img))
        print(f"{value}.png")
    if sheet_path is not None:
        cols, (w, h) = 4, big[0][1].size
        rows = -(-len(big) // cols)
        sheet = Image.new("RGB", (cols * w, rows * (h + 18)), T.BG)
        draw = ImageDraw.Draw(sheet)
        for k, (label, img) in enumerate(big):
            x, y = (k % cols) * w, (k // cols) * (h + 18)
            sheet.paste(img, (x, y + 18))
            draw.text((x + 6, y + 3), label, fill=T.FG)
        sheet.save(sheet_path)
        print(sheet_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
