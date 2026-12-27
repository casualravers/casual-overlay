"""Charge reelle du GPU (#530) : la cadence est-elle manquee A CAUSE du GPU, et que coute vraiment la scene en cours ?

Python pur (stdlib seulement). Le temps GPU seul trompe sur une carte dediee : quand elle a du temps, elle baisse sa frequence et le meme travail dure plus
longtemps (mesure sur une RX 5500M a 60 images/s : 3,5 a 18 ms pour un travail de ~3,6 ms). Deux corrections, les memes sur toutes les cartes :
- une surcharge demande AUSSI des images manquees (`late`), et que le GPU occupe une bonne part de l'image : une fenetre cachee, que Windows bride a 4 images/s,
  manque sa cadence sans que le GPU y soit pour rien ;
- le cout de la scene (`cost`) est pris parmi les mesures les plus rapides des dernieres secondes, celles faites a pleine frequence.
"""
from __future__ import annotations

from collections import deque

WINDOW_S = 1.0                             # duree sur laquelle la cadence est comptee
MISSED, HELD = 0.90, 0.95                  # part de la cible sous laquelle la cadence est manquee, au-dessus de laquelle elle est retrouvee
BUSY = 0.40                                # part de l'image occupee par le GPU a partir de laquelle il peut etre en cause (le vsync divise la cadence par deux : 17 ms sur 33)
COST_S, COST_MIN = 3.0, 8                  # duree des mesures gardees pour le cout, et nombre minimum


def target_fps(refresh_hz: float | None, cap_fps: float) -> float:
    """Images par seconde attendues : l'ecran, la limite d'images (0 = aucune), et jamais plus de 60 (comme le budget de `PerfGuard`)."""
    return min([60.0] + [float(v) for v in (refresh_hz, cap_fps) if v and v > 0])


class GpuLoad:
    """`frame(t)` a chaque image affichee, `sample(ms)` a chaque temps GPU mesure, `scene(id)` a chaque passage."""

    def __init__(self, target: float) -> None:
        self.target = float(target)
        self._times: deque[float] = deque()
        self._costs: deque[tuple[float, float]] = deque()
        self._scene: object = None
        self._late = False

    def frame(self, t: float) -> None:
        self._times.append(t)
        while len(self._times) > 4 and self._times[0] < t - WINDOW_S:
            self._times.popleft()

    def fps(self) -> float:
        """Images par seconde de la derniere seconde, sans son plus long intervalle (une pointe isolee n'est pas une cadence) ; 0 = pas assez d'images."""
        times = list(self._times)
        if len(times) < 4:
            return 0.0
        gaps = [b - a for a, b in zip(times, times[1:])]
        rest = sum(gaps) - max(gaps)
        return (len(gaps) - 1) / rest if rest > 0 else 0.0

    def late(self, gpu_ms: float) -> bool:
        """La cadence est-elle manquee a cause du GPU ? `gpu_ms` : temps GPU moyen."""
        fps = self.fps()
        if fps <= 0:
            self._late = False
        else:
            missed = fps < (HELD if self._late else MISSED) * self.target
            self._late = missed and gpu_ms * fps >= BUSY * 1000.0
        return self._late

    def scene(self, ident: object) -> None:
        """La scene posee ; une autre scene vide les mesures de cout."""
        if ident != self._scene:
            self._scene = ident
            self._costs.clear()

    def sample(self, gpu_ms: float) -> None:
        t = self._times[-1] if self._times else 0.0
        self._costs.append((t, float(gpu_ms)))
        while self._costs[0][0] < t - COST_S:
            self._costs.popleft()

    def cost(self, avg_ms: float) -> float:
        """Cout reel de la scene en cours (ms) : la moyenne `avg_ms` quand le GPU est vraiment en retard ou sans assez de mesures, sinon le premier decile."""
        if self._late or len(self._costs) < COST_MIN:
            return float(avg_ms)
        return sorted(ms for _t, ms in self._costs)[len(self._costs) // 10]
