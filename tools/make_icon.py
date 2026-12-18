"""Fabrique l'icone du lanceur (#465) : `asset/casual-overlay-icone.png` -> `asset/casual-overlay.ico` (16, 24, 32, 48, 64, 128 et 256 px).

    python tools/make_icon.py                    # regenere asset/casual-overlay.ico
    python tools/make_icon.py image.png sortie.ico

L'image source est une capture de test : la waveform d'un kick, blanche, legerement glitchee, avec une separation RGB tres forte (proposition « barres »).
Pillow seulement (deja une dependance du depot). Le raccourci du Bureau est cree par `tools/creer_raccourci.ps1`.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SIZES = (16, 24, 32, 48, 64, 128, 256)
SOURCE = HERE / "asset" / "casual-overlay-icone.png"
TARGET = HERE / "asset" / "casual-overlay.ico"


def build_ico(source: Path = SOURCE, target: Path = TARGET) -> tuple[int, ...]:
    """Ecrit `target` (.ico) depuis `source` (image carree ou non : recadree au centre) avec toutes les tailles de `SIZES` ; rend les tailles ecrites."""
    from PIL import Image
    im = Image.open(source).convert("RGBA")
    side = min(im.size)
    left, top = (im.width - side) // 2, (im.height - side) // 2
    im = im.crop((left, top, left + side, top + side)).resize((max(SIZES), max(SIZES)), Image.LANCZOS)
    target.parent.mkdir(parents=True, exist_ok=True)
    im.save(target, format="ICO", sizes=[(s, s) for s in SIZES])
    with Image.open(target) as back:
        return tuple(sorted(s[0] for s in back.info.get("sizes", ())))


def main(argv: list[str]) -> int:
    source = Path(argv[1]) if len(argv) > 1 else SOURCE
    target = Path(argv[2]) if len(argv) > 2 else TARGET
    if not source.is_file():
        print(f"image introuvable : {source}")
        return 2
    sizes = build_ico(source, target)
    print(f"{target} : tailles {', '.join(str(s) for s in sizes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
