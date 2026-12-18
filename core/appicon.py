"""Icone de l'appli et identifiant d'application Windows (#465).

Python pur (stdlib seulement, aucune fenetre) : le chemin de l'icone et l'identifiant se testent partout, l'appel Windows est injectable.
L'identifiant (`SetCurrentProcessExplicitAppUserModelID`) range les fenetres de l'appli sous leur propre icone dans la barre des taches, au lieu de
celle de Python. Tout echec (hors Windows, fichier absent, API refusee) rend simplement `False` / `None` : l'appli demarre comme avant.
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_ID = "casualravers.casual-overlay"
ICON_NAME = "casual-overlay.ico"                     # fenetres Tk (barre de titre et barre des taches)
PNG_NAME = "casual-overlay-icone.png"                # fenetre de rendu glfw (icones RGBA a plusieurs tailles)
GLFW_SIZES = (16, 32, 48, 64)


def asset_dir() -> Path:
    """Dossier `asset/` de l'appli (a cote de `core/`, dans le depot comme dans le dossier portable)."""
    return Path(__file__).resolve().parent.parent / "asset"


def icon_path(name: str = ICON_NAME, base: Path | str | None = None) -> Path | None:
    """Chemin d'un fichier d'icone de `asset/` (ou de `base`), None s'il n'existe pas."""
    path = (Path(base) if base is not None else asset_dir()) / name
    return path if path.is_file() else None


def set_app_id(app_id: str = APP_ID, platform: str | None = None, setter=None) -> bool:
    """Pose l'identifiant d'application du processus (Windows seulement, a appeler AVANT toute fenetre). Rend True si l'appel a reussi.

    `platform` et `setter` sont injectables (tests) : `setter(app_id)` rend un HRESULT (0 = succes)."""
    if not (platform or sys.platform).startswith("win"):
        return False
    try:
        if setter is None:
            import ctypes
            setter = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        result = setter(app_id)
    except Exception:
        return False
    return result in (0, None)
