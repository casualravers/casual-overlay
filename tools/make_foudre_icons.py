#!/usr/bin/env python3
"""Fabrique les icones de la liste « Style » de la foudre (issue #399) : `asset/foudre_styles/<valeur>.png`, une vignette du VRAI rendu de chaque style, avec
le Renderer de l'appli (contexte OpenGL autonome), apres quelques secondes de kicks reguliers.

    python tools/make_foudre_icons.py [--planche sortie.png]

`--planche` ecrit en plus une planche agrandie de tous les styles, nommes, pour juger a l'oeil. Fond : couleur des panneaux (theme.PANEL). Le rendu de l'appli
n'est pas rigoureusement deterministe (bruit du fond) : relancer rend des vignettes tres proches, pas identiques au pixel."""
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
from core import foudre_styles as fs   # noqa: E402

RENDER = (384, 216)                    # rendu 8 x la vignette, reduit en douceur
FRAMES = 150                           # 5 s a 30 images par seconde, un kick toutes les 0,5 s
DT = 1.0 / 30.0


def _rgb(color: str) -> bytes:
    color = color.lstrip("#")
    return bytes(int(color[i:i + 2], 16) for i in (0, 2, 4))


def subject() -> np.ndarray:
    """Sujet de reference : une plaque pleine (la foudre part de son contour ou de son centre)."""
    logo = np.zeros((128, 256, 4), np.uint8)
    logo[20:108, 20:236] = (255, 255, 255, 255)
    return logo


def render_style(ctx, fbo, value: str) -> Image.Image:
    p = dict(gl.DEFAULT_PARAMS, strobe_kind="foudre", foudre_style=value, logo_x=0.5, logo_y=0.5, logo_scale=0.22, logo_opacity=1.0, logo_glow=0.0, logo_pulse=0.0,
             logo_jitter=0.0, bg_mode="live", fx_on=[0] * 5, holo_on=0.0, auto_master=0.0, strobe_auto=0.0, trans_time=0.0)
    r = gl.Renderer(ctx, RENDER, None)
    r.video_tex.write(_rgb(T.PANEL) * (RENDER[0] * RENDER[1]))
    r.set_logo(subject(), "x")
    t, beats, last = 0.0, 0, -9.0
    for i in range(FRAMES):
        t += DT
        kick = i % 15 == 0
        if kick:
            beats, last = beats + 1, t
        state = {"bass": 0.8 if kick else 0.3, "mid": 0.2, "high": 0.1, "rms": 0.3, "beat": 1.0 if kick else 0.0, "since_beat": t - last, "beats": beats}
        r.draw(fbo, RENDER, state, p, t)
    w, h = RENDER
    raw = np.frombuffer(fbo.read(components=3), dtype=np.uint8).reshape(h, w, 3)[::-1]
    return Image.fromarray(np.ascontiguousarray(raw), "RGB")


def main(argv: list[str]) -> int:
    sheet_path = Path(argv[argv.index("--planche") + 1]) if "--planche" in argv else None
    ctx = gl.moderngl.create_standalone_context()
    fbo = ctx.framebuffer(color_attachments=[ctx.texture(RENDER, 4)])
    out = ROOT / fs.ICON_DIR
    out.mkdir(parents=True, exist_ok=True)
    big = []
    for value, label, _i, _d in fs.STYLES:
        img = render_style(ctx, fbo, value)
        img.resize(fs.ICON_SIZE, Image.LANCZOS).save(out / f"{value}.png")
        big.append((label, img))
        print(f"{value}.png")
    if sheet_path is not None:
        cols, (w, h) = 3, RENDER
        rows = (len(big) + cols - 1) // cols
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