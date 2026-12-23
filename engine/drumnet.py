"""Petit reseau causal kick / snare / hat / voix / FX (#502), execute en numpy seul : aucune dependance de plus. Poids : `engine/drumnet.npz`, entraines par
`tools/etude_reseau.py` sur des morceaux fabriques.

Entree : les 27 sous-bandes de `engine.spectral`, un pas toutes les 2,7 ms, rapportees au plus fort niveau recent. Neuf couches a trous (`DILATIONS`) lisent
2,7 s de passe et aucun futur ; chaque couche garde ses dernieres entrees, un bloc de son ne calcule donc que ses pas neufs.
"""
from __future__ import annotations

from pathlib import Path

from engine.deps import np
from engine.spectral import HOP_S, REGISTERS

OUTPUTS = ("kick", "snare", "hat", "voice", "fx")
DILATIONS = (1, 2, 4, 8, 16, 32, 64, 128, 256)
LOOK = {"kick": 5, "snare": 5, "hat": 3}            # pas entre l'attaque et la reponse apprise (13 et 8 ms)
LEVEL_FLOOR = 3e-4                                  # plancher du niveau de reference : le souffle seul reste petit
LEVEL_HALF_S = 15.0
FIRST = 5                                           # largeur de la premiere couche, en pas
WEIGHTS = Path(__file__).with_name("drumnet.npz")


class Normalizer:
    """Amplitudes -> entree du reseau : logarithme, rapporte au plus fort niveau des 15 dernieres secondes."""

    def __init__(self) -> None:
        self.top = LEVEL_FLOOR

    def push(self, regs: dict):
        e = np.concatenate([regs[n] for n in REGISTERS], axis=1)
        tot, decay, lv = np.sqrt((e * e).sum(axis=1)), 0.5 ** (HOP_S / LEVEL_HALF_S), np.empty(len(e), np.float32)
        for i, v in enumerate(tot.tolist()):
            self.top = max(v, self.top * decay, LEVEL_FLOOR)
            lv[i] = self.top
        return np.log1p(1000.0 * e / lv[:, None]).astype(np.float32) / 3.0 - 0.7


class DrumNet:
    """`push(entree (m, 27))` rend les probabilites (m, 5). L'etat est la queue de chaque couche."""

    def __init__(self, weights=None) -> None:
        w = weights if weights is not None else dict(np.load(WEIGHTS))
        flat = lambda k: np.concatenate([w[k + ".conv.weight"][:, :, j] for j in range(w[k + ".conv.weight"].shape[2])], axis=1).T.astype(np.float32)      # noqa: E731
        self.first, self.first_b = flat("first"), w["first.conv.bias"].astype(np.float32)
        self.blocks = [(d, flat(f"blocks.{i}"), w[f"blocks.{i}.conv.bias"].astype(np.float32), w[f"mix.{i}.weight"][:, :, 0].T.astype(np.float32), w[f"mix.{i}.bias"].astype(np.float32))
                       for i, d in enumerate(DILATIONS)]
        self.last, self.last_b = w["last.weight"][:, :, 0].T.astype(np.float32), w["last.bias"].astype(np.float32)
        ch = self.last.shape[0]
        self.tail = np.zeros((FIRST - 1, self.first.shape[0] // FIRST), np.float32)
        self.tails = [np.zeros((2 * d, ch), np.float32) for d in DILATIONS]

    def push(self, x):
        m = len(x)
        if not m:
            return np.zeros((0, len(OUTPUTS)), np.float32)
        buf = np.concatenate((self.tail, x))
        self.tail = buf[m:]
        h = np.maximum(np.concatenate([buf[j:j + m] for j in range(FIRST)], axis=1) @ self.first + self.first_b, 0.0)
        for i, (d, k, b, mix, mix_b) in enumerate(self.blocks):
            buf = np.concatenate((self.tails[i], h))
            self.tails[i] = buf[m:]
            g = np.concatenate((buf[:m], buf[d:d + m], buf[2 * d:]), axis=1) @ k + b
            c = g.shape[1] // 2
            h = h + (np.tanh(g[:, :c]) / (1.0 + np.exp(-g[:, c:]))) @ mix + mix_b
        return 1.0 / (1.0 + np.exp(-(np.maximum(h, 0.0) @ self.last + self.last_b)))