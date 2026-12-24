#!/usr/bin/env python3
"""Fabrique les vignettes de la liste « Type » du Noise (#480) : `asset/noise_types/<type>.png`, quatre secondes de la houle de chaque type, tirees du VRAI
generateur (`core.noise_drive.NoiseDrive`), en trait blanc sur le fond des panneaux.

    python tools/make_noise_icons.py

Deterministe : relancer rend les memes images. Sur la premiere minute, on garde la fenetre de 4 s ou la houle bouge le plus : c'est l'allure du type qui compte."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gui"))

from PIL import Image, ImageDraw       # noqa: E402

import theme as T                      # noqa: E402
from core import noise_drive as nd     # noqa: E402

FPS, SECONDS, MINUTE, SCALE = 60, 4, 60, 8


def curve(kind: str) -> list[float]:
    """Les 4 secondes de houle (0..1) les plus parlantes de la premiere minute."""
    drive, cfg = nd.NoiseDrive("a"), nd.DEFAULT._replace(type=kind)
    values = []
    for _ in range(FPS * MINUTE):
        drive.step(1.0 / FPS, cfg)
        values.append(drive.swell())
    size = FPS * SECONDS
    windows = [values[i:i + size] for i in range(0, len(values) - size + 1, FPS)]
    return max(windows, key=lambda v: sum(abs(b - a) for a, b in zip(v, v[1:])))


def icon(kind: str) -> Image.Image:
    w, h = nd.ICON_SIZE[0] * SCALE, nd.ICON_SIZE[1] * SCALE
    img = Image.new("RGB", (w, h), T.PANEL)
    pad = 4 * SCALE
    v = curve(kind)
    pts = [(i * w / (len(v) - 1), h - pad - y * (h - 2 * pad)) for i, y in enumerate(v)]
    ImageDraw.Draw(img).line(pts, fill="#ffffff", width=int(1.6 * SCALE), joint="curve")
    return img.resize(nd.ICON_SIZE, Image.LANCZOS)


def main() -> int:
    out = ROOT / nd.ICON_DIR
    out.mkdir(parents=True, exist_ok=True)
    for kind in nd.TYPES:
        icon(kind).save(out / f"{kind}.png")
        print(f"{kind}.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())