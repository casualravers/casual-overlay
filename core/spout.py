"""Sortie Spout (#316) : l'image de la projection est partagee avec d'autres logiciels du meme PC (MadMapper...), a une taille fixe a part.

Python pur (stdlib seulement) : la table des tailles et le nom de l'expediteur. L'envoi lui-meme est dans `engine/spout.py`."""
from __future__ import annotations

SENDER_NAME = "casual-overlay"                  # nom de l'expediteur vu dans MadMapper

# Tailles proposees : toujours en 16:9 (la grille du fond l'est : pas de rognage `video_cover`).
SIZES: dict[str, tuple[int, int]] = {"hd": (1280, 720), "fullhd": (1920, 1080), "qhd": (2560, 1440)}
DEFAULT_SIZE = "fullhd"


def size_of(key) -> tuple[int, int]:
    """Taille (largeur, hauteur) de la cle `key` ; une cle inconnue donne celle du defaut."""
    return SIZES.get(str(key), SIZES[DEFAULT_SIZE])


def label(key) -> str:
    """Libelle `LARGEURxHAUTEUR` de la taille `key` (cle inconnue : celle du defaut)."""
    w, h = size_of(key)
    return f"{w}x{h}"
