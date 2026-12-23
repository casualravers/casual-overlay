"""Dependances facultatives : importees une fois, `None` si absentes (`MISSING` liste les paquets a installer)."""
from __future__ import annotations

import os
import sys

MISSING: list[str] = []
SOUND_ONLY = os.environ.get("CASUAL_SANS_IMAGE") == "1"       # processus d'analyse du son (engine.analysis_process) : ni fenetre, ni GL, ni images


def _optional_import(module: str, package: str):
    if SOUND_ONLY and module not in ("numpy", "sounddevice"):
        return None
    try:
        return __import__(module, fromlist=["_"])
    except Exception:  # ImportError, ou OSError si PortAudio manque pour sounddevice
        MISSING.append(package)
        return None


np = _optional_import("numpy", "numpy")
glfw = _optional_import("glfw", "glfw")
moderngl = _optional_import("moderngl", "moderngl")
sd = _optional_import("sounddevice", "sounddevice")
PIL_Image = _optional_import("PIL.Image", "Pillow")
PIL_ImageDraw = _optional_import("PIL.ImageDraw", "Pillow")
PIL_ImageFont = _optional_import("PIL.ImageFont", "Pillow")
PIL_ImageOps = _optional_import("PIL.ImageOps", "Pillow")


def _spout():
    """SpoutGL (sortie Spout, #316) : Windows seulement et FACULTATIF : absent, il n'est jamais dans `MISSING` (le programme demarre sans)."""
    if sys.platform != "win32" or SOUND_ONLY:
        return None
    try:
        import SpoutGL
        return SpoutGL
    except Exception:
        return None


SpoutGL = _spout()
