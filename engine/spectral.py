"""Analyse multi-resolution (#494) : une fenetre par registre, au pas de ~2,7 ms (128 echantillons a 48 kHz).

Une seule fenetre de 43 ms (l'ancienne analyse) etale un charley sur 43 ms : deux doubles-croches se confondent. Ici les aigus se lisent sur 5 ms, les
mediums sur 11 ms, les graves sur 21 a 43 ms (il en faut plus pour les separer). Les fenetres FINISSENT au pas : aucun son futur, aucun retard ajoute.

`SpectralBank.push(neufs)` recoit les echantillons neufs, quelle que soit la taille du bloc, et rend les pas termines.
"""
from __future__ import annotations

from engine.deps import np

HOP_S = 128 / 48000.0
# registre : (fenetre a 48 kHz, bas, haut en Hz, sous-bandes)
REGISTERS = {"low2": (2048, 30.0, 160.0, 4), "low": (1024, 35.0, 160.0, 3), "body": (1024, 160.0, 450.0, 3), "mid": (512, 400.0, 2500.0, 6),
             "pres": (256, 2500.0, 6000.0, 5), "air": (256, 6000.0, 16000.0, 6)}
WINDOWS = (2048, 1024, 512, 256)


class SpectralBank:
    """`bands` : bandes d'enveloppe demandees, {nom: [(fenetre, bas, haut), ...]} ; l'energie d'une bande a cheval sur deux fenetres est la moyenne
    de leurs puissances, ponderee par la largeur en Hz."""

    def __init__(self, rate: int, bands: dict | None = None):
        self.rate = rate
        k = rate / 48000.0
        self.hop = max(int(round(128 * k)), 16)
        self.size = {w: max(int(round(w * k / 4.0)) * 4, 32) for w in WINDOWS}         # memes DUREES a 44,1 kHz ou 16 kHz
        self.keep = max(self.size.values())
        self.tail = np.zeros(self.keep, dtype=np.float32)
        self.left = 0                               # echantillons recus depuis le dernier pas
        self.names = list(bands or {})
        self._win, self._mats, self._cols = {}, {}, {}
        for w, n in self.size.items():
            win = np.hanning(n).astype(np.float32)
            self._win[w] = (win * (2.0 / float(win.sum()))).astype(np.float32)          # un sinus d'amplitude A donne un bin ~A
            freqs = np.fft.rfftfreq(n, 1.0 / rate)
            cols, mats = [], []
            for name, (rw, lo, hi, nb) in REGISTERS.items():
                if rw == w:
                    edges = np.geomspace(lo, hi, nb + 1)
                    for j in range(nb):
                        cols.append(("reg", name, j, 1.0))
                        mats.append(self._mean(freqs, edges[j], edges[j + 1], nearest=True))
            for name, parts in (bands or {}).items():
                total = sum(hi - lo for _w, lo, hi in parts)
                for bw, lo, hi in parts:
                    if bw == w:
                        cols.append(("band", name, 0, (hi - lo) / total))
                        mats.append(self._mean(freqs, lo, hi))
            self._cols[w] = cols
            self._mats[w] = np.stack(mats, 1).astype(np.float32) if mats else None

    def _mean(self, freqs, lo: float, hi: float, nearest: bool = False):
        """Colonne de moyenne de puissance sur [lo, hi[ ; nulle au-dessus de ce que l'entree peut porter (micro a 16 kHz)."""
        sel = (freqs >= lo) & (freqs < min(hi, self.rate / 2.0))
        if not sel.any() and lo < self.rate / 2.0:
            sel = np.arange(len(freqs)) == int(np.argmin(np.abs(freqs - 0.5 * (lo + min(hi, self.rate / 2.0)))))
        return sel / max(int(sel.sum()), 1)

    def push(self, x) -> tuple[int, dict, dict, list]:
        """Rend (nombre de pas, {registre: amplitudes (pas, sous-bandes)}, {bande: amplitudes (pas,)}, [age de chaque pas en s avant la fin du bloc])."""
        x = np.asarray(x, dtype=np.float32)
        buf = np.concatenate((self.tail, x))
        first = self.keep - self.left + self.hop                # fin (indice dans buf) du premier pas termine par ce bloc
        ends = np.arange(first, len(buf) + 1, self.hop)
        m = len(ends)
        self.left = (self.left + len(x)) - m * self.hop
        self.tail = buf[len(buf) - self.keep:]
        regs = {n: np.zeros((m, r[3]), dtype=np.float32) for n, r in REGISTERS.items()}
        power = {n: np.zeros(m, dtype=np.float32) for n in self.names}
        if m:
            for w, n in self.size.items():
                if self._mats[w] is None:
                    continue
                pad = int(max(n - ends[0], 0))
                src = np.concatenate((np.zeros(pad, dtype=np.float32), buf)) if pad else buf
                frames = np.stack([src[e + pad - n:e + pad] for e in ends])
                spec = np.fft.rfft(frames * self._win[w], axis=1)
                e = (spec.real ** 2 + spec.imag ** 2) @ self._mats[w]
                for c, (kind, name, j, share) in enumerate(self._cols[w]):
                    if kind == "reg":
                        regs[name][:, j] = e[:, c]
                    else:
                        power[name] += share * e[:, c]
            regs = {n: np.sqrt(v) for n, v in regs.items()}
            power = {n: np.sqrt(v) for n, v in power.items()}
        return m, regs, power, [(len(buf) - int(e)) / self.rate for e in ends]