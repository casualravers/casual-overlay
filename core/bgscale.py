"""Resolution du fond genere (#523) : crans et decision automatique.

Python pur (stdlib seulement). Le fond genere peut etre calcule plus petit puis agrandi ; le logo, le texte et le QR code restent a la taille de l'image.
Auto descend d'un cran quand `PerfGuard` (engine/render.py) signale une surcharge durable, et ne remonte qu'au changement de scene : l'image ne « pompe »
jamais pendant une scene.
"""
from __future__ import annotations

STEPS = (1.0, 5.0 / 6.0, 2.0 / 3.0)                                  # 1920 x 1080 -> 1600 x 900 -> 1280 x 720
MANUAL = {"100": STEPS[0], "83": STEPS[1], "67": STEPS[2]}           # choix a la main ; toute autre valeur = Auto


def scaled(size: tuple[int, int], scale: float) -> tuple[int, int]:
    """Taille de la texture du fond pour une image de taille `size`."""
    return max(round(size[0] * scale), 1), max(round(size[1] * scale), 1)


def percent(scale: float) -> int:
    return round(100.0 * scale)


def pays(values: dict) -> bool:
    """Reduire ce fond soulage-t-il le GPU ? Mesure a 1080p : Noise field -13 a -26 % a 83 %, Coral -1 % (son cout est la simulation), Checker negligeable."""
    return values.get("bg_mode") == "pattern" and values.get("bg_palette") == "stochastique"


def lowest(choice: str, current: float, frozen: bool = False) -> float:
    """Plus petite echelle que la scene suivante pourra prendre (securite GPU du VJ : le fond baisse avant qu'un effet soit coupe)."""
    if choice in MANUAL:
        return MANUAL[choice]
    return current if frozen else STEPS[-1]


class BackgroundScale:
    """Echelle courante du fond. `update` rend la raison d'un changement ("choix", "scene", "baisse") ou None."""

    def __init__(self) -> None:
        self.scale = 1.0
        self._choice = "auto"
        self._scene: object = None

    @property
    def percent(self) -> int:
        return percent(self.scale)

    def _to(self, scale: float, why: str) -> str | None:
        changed = scale != self.scale
        self.scale = scale
        return why if changed else None

    def update(self, choice: str, scene: object, over: bool = False, frozen: bool = False) -> str | None:
        """`scene` : identite de la scene posee ; `over` : surcharge durable ; `frozen` : enregistrement ou sortie Spout, Auto ne bouge plus."""
        if choice in MANUAL:
            self._choice, self._scene = choice, scene
            return self._to(MANUAL[choice], "choix")
        if frozen:
            return None                                              # une scene changee pendant le gel est vue a sa fin
        if self._choice != "auto":
            self._choice, self._scene = "auto", scene
            return self._to(1.0, "choix")
        if scene != self._scene:
            self._scene = scene
            return self._to(1.0, "scene")
        if over:
            return self._to(next((s for s in STEPS if s < self.scale), self.scale), "baisse")
        return None
