"""Teinte au rythme (#302) : la teinte de toute l'image (fond et logo) saute d'un coup a chaque « top » de la grille du temps.

Python pur (stdlib seulement) : le numero de temps vient de la grille Temps 1 (`state["beat_index"]`, None sans grille), les reglages sont un dict.

  * `beat_index_of` : numero de top (chaque temps, 1/2 mesure = tous les 2 temps, mesure = tous les 4 temps) ;
  * `offset` : decalage de teinte en degres pour ce top : « step » = n x pas (modulo 360), « pingpong » = deux teintes a et b qui s'alternent ;
  * `HueBeat` : garde le dernier decalage (sans tempo la teinte ne saute pas) et le remet a 0 quand l'interrupteur est coupe.
"""
from __future__ import annotations

EVERY = {"beat": 1, "half": 2, "bar": 4}        # rythme -> nombre de temps entre deux tops
MODES = ("step", "pingpong")


def beat_index_of(beat: int | None, every: str) -> int | None:
    """Numero de top du temps `beat` (None sans grille) : division par le bas, donc coherent aussi avant le « 1 »."""
    if beat is None:
        return None
    return int(beat) // EVERY.get(every, 1)


def offset(index: int | None, mode: str, step: float, a: float, b: float) -> float | None:
    """Decalage de teinte (degres, 0..360) du top `index` ; None sans numero de top."""
    if index is None:
        return None
    if mode == "pingpong":
        return (float(a) if int(index) % 2 == 0 else float(b)) % 360.0
    return (int(index) * float(step)) % 360.0


class HueBeat:
    """Etat de la teinte au rythme : le dernier decalage calcule."""

    def __init__(self) -> None:
        self.value = 0.0

    def update(self, params: dict, beat: int | None) -> float:
        """Decalage a ajouter a la teinte. Interrupteur coupe : 0 (retour net). Sans grille : le dernier decalage reste."""
        if float(params.get("hue_beat_on", 0.0)) < 0.5:
            self.value = 0.0
            return 0.0
        v = offset(beat_index_of(beat, str(params.get("hue_beat_every", "beat"))), str(params.get("hue_beat_mode", "step")),
                   float(params.get("hue_beat_step", 60.0)), float(params.get("hue_beat_a", 0.0)), float(params.get("hue_beat_b", 180.0)))
        if v is not None:
            self.value = v
        return self.value
