"""Qui dessine le fond Live : la source GL (`engine.live_mode`, #501) ou le producteur ffmpeg. Sans dependance GL : importable partout."""
from __future__ import annotations

import os

from engine.deps import moderngl, np

STATUS = "Dessine en OpenGL depuis l'analyse commune"


def create(module, args, size, audio, status=None):
    """La source GL du fond Live, ou None (sans numpy / moderngl, sans audio2wave en `--synthetic`, ou `CASUAL_LIVE_FFMPEG=1`) : ffmpeg garde alors tout le mode Live."""
    if args is None or np is None or moderngl is None or os.environ.get("CASUAL_LIVE_FFMPEG"):
        return None
    from engine.live_mode import LiveSource
    return LiveSource(module, args, size, audio, status)


def covers(s) -> bool:
    """Le fond Live de cette session est dessine en GL avec ses reglages du moment (donc sans ffmpeg)."""
    src = getattr(s, "live_src", None)
    return s.mode == "live" and src is not None and src.supports()


def active_source(s):
    """La source GL qui dessine le fond (mode Snap / Ridge / Sphere, ou Live), None si le fond vient d'un flux."""
    if getattr(s.pysrc, "native", False):
        return s.pysrc
    return s.live_src if covers(s) else None