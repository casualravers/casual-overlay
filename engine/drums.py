"""Kick, snare et hat reconnus par un score pondere (#96, #495), sur les pas de `engine.spectral`.

Pour chaque instrument, un maximum local de la hausse du spectre est un CANDIDAT. Il recoit un score en deux etages (12 combinaisons d'indices par etage, poids dans
`engine.drum_weights`, regles par `tools/regler_detecteurs.py`) :
  1. le son : hausse, niveau et part de chaque registre, compares au passe recent du morceau (rien d'absolu : un telephone ou un cable se jugent pareil) ;
  2. le motif et le portrait : ce meme score aux memes places des 8 temps precedents, et l'ecart au kick habituel de CE morceau. La periodicite pousse ou retient un score, elle ne declenche JAMAIS seule :
     sans candidat, pas de kick (une cassure n'en invente pas).

La snare est lue par le petit reseau de `engine.drumnet` (#502) et le hat additionne les deux avis (score + reseau) ; le kick reste au score, meilleur en cable.

Causal : la decision tombe `DELAY` pas (2,7 ms chacun) apres le sommet du candidat, le temps de voir le son s'installer.
"""
from __future__ import annotations

import math

from engine import drumnet
from engine.deps import np

BANDS = ("low2", "low", "body", "mid", "pres", "air")
LAG = {"low2": 12, "low": 6, "body": 6, "mid": 4, "pres": 3, "air": 2}          # pas entre les deux spectres compares : une demi-fenetre
INSTRUMENTS = ("kick", "snare", "hat")
SOURCE = {"kick": {"low": 1.0, "body": 1.0}, "snare": {"mid": 1.0, "pres": 1.0}, "hat": {"air": 1.0, "pres": 0.3}}      # hausse dont on suit les sommets
GAP = {"kick": 12, "snare": 12, "hat": 7}                                       # un candidat domine ce nombre de pas avant lui
DELAY = {"kick": 2, "snare": 2, "hat": 1}
NET_WAIT = 2                           # hat : pas d'attente au plus pour l'avis du reseau ; un seul raterait une frappe sur deux, selon sa place dans le pas
HAT_SURE = 1.5                         # hat : au-dessus de ce score, la frappe est evidente et part sans attendre
NET_HAT = (0.5, 0.25)                  # hat : poids du logit du reseau, seuil de la somme (regles par validation croisee sur les extraits, #502)
NET_SNARE = 0.65                       # snare : seuil du reseau, choisi sur des morceaux fabriques
REFRACTORY_S = {"kick": 0.13, "snare": 0.12, "hat": 0.045}
CAND_MIN = 0.03
EARLY_MIN = 0.6                        # raccourci du kick : score moyen des memes places des temps passes
WARMUP_S = 0.5
SENS_SLOPE = 1.6                       # sensibilite : decale le score de SENS_SLOPE x ln(sensibilite)
CAP, KEEP = 8192, 3400                 # historique : ~9 s gardees (8 temps de 0,64 s, et 8 s d'autocorrelation)
STAT_EVERY, PERIOD_EVERY = 24, 96      # pas entre deux mises a jour des niveaux de reference, de la periode
CLEAR_BEAT = 0.12                      # nettete minimale d'une periode publiee (voir `beat_bpm`)
P_LO, P_MID, P_HI = 0.32, 0.50, 0.64   # periode du temps : 120 a 187 BPM, plus lent (94) seulement si c'est nettement plus net


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1.0 - 1e-4)
    return math.log(p / (1.0 - p))


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-min(max(z, -30.0), 30.0)))


class DrumDetector:
    def __init__(self, step_s: float, weights: dict | None = None, net: bool = True):
        """`net=False` (ou des `weights` donnes : l'outil de reglage) : les scores seuls, comme avant #502, pour comparer au banc."""
        self.net = drumnet.DrumNet() if net and weights is None else None
        self.norm = drumnet.Normalizer()
        self.P = np.zeros((CAP, len(drumnet.OUTPUTS)), np.float32)      # avis du reseau par pas
        self.wait: list = []                           # hats en attente de l'avis du reseau : (pas absolu, score, force)
        self.armed = True                              # snare du reseau : il faut repasser sous le seuil entre deux
        if weights is None:
            from engine.drum_weights import WEIGHTS as weights
        self.h = step_s
        self.models = {i: {k: ({n: np.asarray(q) for n, q in v.items()} if isinstance(v, dict) else v) for k, v in m.items()} for i, m in weights.items()}
        self.known: dict = {i: None for i in INSTRUMENTS}               # portrait de l'instrument dans ce morceau (voir `learn`)
        self.names = tuple(i for i in INSTRUMENTS if i in self.models)
        self.collect: dict | None = None               # reglage des poids : instrument -> [(pas absolu, periode, indices, energie nouvelle)]
        self.E = {b: None for b in BANDS}              # amplitudes par sous-bande
        self.N = {b: np.zeros(CAP, np.float32) for b in BANDS}         # hausse du log-spectre
        self.R = {b: np.zeros(CAP, np.float32) for b in BANDS}         # amplitude du registre
        self.M = {b: np.zeros(CAP, np.float32) for b in BANDS}         # son plus haut niveau recent (oubli de 15 s)
        self.tot = np.zeros(CAP, np.float32)
        self.src = {i: np.zeros(CAP, np.float32) for i in INSTRUMENTS}
        self.sm = np.zeros(CAP, np.float32)            # hausse des graves lissee : la periodicite se lit dessus
        self.mx = np.zeros(CAP, np.float32)
        self.comb = np.zeros(CAP, np.float32)
        self.imp = {i: np.zeros(CAP, np.float32) for i in INSTRUMENTS}      # scores du premier etage, a leur place
        self.n = 0                                     # pas dans les tableaux
        self.base = 0                                  # pas absolu du premier
        self.top = {b: 0.02 for b in BANDS}
        self.ct, self.cm = 1e-3, 0.0
        self.period = 0.0                              # en pas (0 = inconnue)
        self.tempo = (0.0, 0.0)                        # periode du tempo publie, et sa nettete : autocorrelation a un temps et a quatre, 0 (bruit) a 1
        self.gain = 1000.0
        self.level = 0.0                               # plus haut niveau recent, tous registres
        self.last = {}
        self.sort = True                               # ecarte les snares seules des kicks ; False = pour comparer au banc

    # --- historique ---------------------------------------------------------------------------------------------
    def _shift(self) -> None:
        cut = self.n - KEEP
        for group in (self.N, self.R, self.M, self.src, self.imp):
            for a in group.values():
                a[:KEEP] = a[cut:self.n].copy()
                a[KEEP:] = 0.0
        for a in (*self.E.values(), self.P):
            a[:KEEP] = a[cut:self.n].copy()
        for a in (self.tot, self.sm, self.mx, self.comb):
            a[:KEEP] = a[cut:self.n].copy()
            a[KEEP:] = 0.0
        self.base += cut
        self.n = KEEP

    def push(self, regs: dict, sensitivity: dict | None = None) -> list[tuple[str, int, float]]:
        """`regs` : amplitudes de `SpectralBank.push`. Rend [(instrument, pas ecoules depuis l'attaque a la fin de ce paquet, force 0..1)].
        `sensitivity` : {instrument: sensibilite}, plus des VARIANTES facultatives « kick:bg » (kick d'une couche, a sa propre sensibilite), rendues sous
        leur nom."""
        m = len(regs["low"])
        out: list[tuple[str, int, float]] = []
        i = 0
        while i < m:                                   # les mises a jour tombent toujours aux memes pas : le resultat ne depend pas du bloc
            j = min(m, i + STAT_EVERY - (self.base + self.n) % STAT_EVERY)
            if self.n + (j - i) > CAP:
                self._shift()
            out += [(inst, age + m - j, f) for inst, age, f in self._steps({b: regs[b][i:j] for b in BANDS}, j - i, sensitivity or {})]
            i = j
        return out

    def _steps(self, regs: dict, k: int, sens: dict) -> list:
        a, b = self.n, self.n + k
        at = self.base + a
        if at % STAT_EVERY == 0 and a > 0:
            self._stats(at)
        for name in BANDS:
            e = regs[name]
            if self.E[name] is None:
                self.E[name] = np.zeros((CAP, e.shape[1]), np.float32)
            hist = self.E[name]
            hist[a:b] = e
            r = np.sqrt((e * e).mean(axis=1))
            self.R[name][a:b] = r
            lag = LAG[name]
            lo = max(a, lag)
            if b > lo:
                d = np.log1p(self.gain * hist[lo:b]) - np.log1p(self.gain * hist[lo - lag:b - lag])
                self.N[name][lo:b] = np.maximum(d, 0.0).mean(axis=1)
            top, decay = (float(self.M[name][a - 1]) if a else 0.0), 0.5 ** (self.h / 15.0)
            for q, v in enumerate(r.tolist()):
                top = max(v, top * decay)
                self.M[name][a + q] = top
        if self.net is not None:
            self.P[a:b] = self.net.push(self.norm.push(regs))
        self.tot[a:b] = sum(self.R[n][a:b] for n in BANDS)
        for v in self.tot[a:b].tolist():
            self.level = max(v, self.level * 0.5 ** (self.h / 15.0))
        for inst, mix in SOURCE.items():
            self.src[inst][a:b] = sum(g * self.N[n][a:b] for n, g in mix.items())
        low, first = self.src["kick"][max(a - 4, 0):b].tolist(), max(a - 4, 0)
        self.sm[a:b] = [sum(low[max(t - 4 - first, 0):t + 1 - first]) / 5.0 for t in range(a, b)]
        sm, first = self.sm[max(a - 8, 0):b].tolist(), max(a - 8, 0)
        self.mx[a:b] = [max(sm[max(t - 8 - first, 0):t + 1 - first]) for t in range(a, b)]
        if self.period > 0.0:
            q = np.arange(a, b)[:, None] - np.arange(1, 9) * self.period
            idx = q.astype(int) + 4
            ok = idx > 8
            vals = np.where(ok, self.mx[np.clip(idx, 0, CAP - 1)], 0.0)
            self.comb[a:b] = vals.sum(axis=1) / np.maximum(ok.sum(axis=1), 1)
        self.n = b
        out = []
        for inst in self.names:
            if self.net is not None and inst == "snare":
                out += self._net_snares(a, b, sens)
                continue
            for t in range(a, b):
                c = t - DELAY[inst]
                if c > 12:
                    out += [(key, b - 1 - c, f) for key, f in self._candidate(inst, c, t, sens)]
                if inst == "hat" and self.wait:
                    out += self._net_hat(t, b)
        return out

    def _stats(self, at: int) -> None:
        n = self.n
        w = max(0, n - int(4.0 / self.h))
        for name in BANDS:
            v = self.N[name][w:n]
            self.top[name] = float(np.partition(v, int(0.95 * (len(v) - 1)))[int(0.95 * (len(v) - 1))]) + 0.02
        c = np.sort(self.comb[w:n])
        self.ct, self.cm = float(c[int(0.95 * (len(c) - 1))]) + 1e-3, float(c[len(c) // 2])
        # gain des logarithmes : une musique 30 dB plus faible garde les memes hausses (borne : le souffle seul n'est pas amplifie a l'infini)
        self.gain = 1000.0 * min(max(0.3 / max(self.level, 1e-6), 1.0), 60.0)
        if at % PERIOD_EVERY == 0 and n * self.h > 2.5:
            self._period()

    def _period(self) -> None:
        """Periode du motif des kicks (hausses des graves) ; celle du TEMPO ajoute a parts egales les kicks lus par le reseau : le BPM tient mieux, surtout
        au telephone (#496). Separees : la seconde, donnee au motif, faisait passer une snare de rock pour un kick."""
        first = max(0, self.n - int(8.0 / self.h))
        y = self.sm[first:self.n]
        self.period, clarity = self._beat(y)
        self.tempo = self.period, clarity
        if self.net is not None:
            p = np.convolve(self.P[first:self.n, 0], np.full(5, 0.2, np.float32))[:len(y)]
            self.tempo = self._beat(y / (float(y.std()) + 1e-6) + p / (float(p.std()) + 1e-2))

    def _beat(self, y) -> tuple[float, float]:
        """(periode en pas, nettete) des 8 dernieres secondes : autocorrelation, affinee sur quatre temps."""
        y = y - y.mean()
        m = len(y)
        size = 1 << (2 * m - 1).bit_length()
        spec = np.fft.rfft(y, size)
        ac = np.fft.irfft(spec.real ** 2 + spec.imag ** 2, size)[:m] / np.arange(m, 0, -1)
        lo, mid, hi = int(P_LO / self.h), int(P_MID / self.h), int(P_HI / self.h)
        c = np.arange(lo, hi)
        s = ac[lo:hi] + 0.5 * ac[np.minimum(2 * c, m - 1)] + 0.33 * ac[np.minimum(4 * c, m - 1)]
        fast, slow = int(s[:mid - lo].argmax()), int(s[mid - lo:].argmax()) + mid - lo
        p = lo + (slow if s[slow] > 1.25 * s[fast] else fast)
        r = np.arange(4 * p - 6, 4 * p + 7)
        r = r[r < m]
        return (float(r[int(ac[r].argmax())]) / 4.0 if len(r) else float(p),
                float(min(ac[p], ac[r].max())) / float(ac[0]) if len(r) and ac[0] > 1e-9 else 0.0)

    def beat_bpm(self) -> float | None:
        """Tempo lu sur la batterie, None quand rien de net ne se repete (voix, nappe, souffle, silence)."""
        period, clarity = self.tempo
        return 60.0 / (period * self.h) if period > 0.0 and clarity >= CLEAR_BEAT else None

    # --- candidats ----------------------------------------------------------------------------------------------
    def _features(self, c: int, t: int) -> tuple[list, list]:
        """(indices du premier etage, energie NOUVELLE par registre en log10)."""
        x, new = [], []
        top_tot = max(self.tot[c:t + 1].tolist()) + 1e-6
        eps = 2e-4 * self.level + 1e-7                 # plancher relatif : le niveau de l'entree ne change pas les indices
        for name in BANDS:
            r = self.R[name]
            e, before = max(r[c:t + 1].tolist()), float(r[c - 10])
            x += [min(max(self.N[name][c:t + 1].tolist()) / self.top[name], 2.5),
                  min(max(math.log10((e + eps) / (before + eps)), -1.0), 2.0),
                  min(max(math.log10((e + eps) / (float(self.M[name][c]) + eps)), -2.0), 0.3),
                  min(max(math.log10((e + eps) / (top_tot + eps)), -3.0), 0.0)]
            new.append(math.log10(max(e - before, 0.0) + eps))
        x.append(min(max((float(self.comb[c]) - self.cm) / (self.ct - self.cm + 1e-3), -0.5), 1.5))
        return x, new

    def _candidate(self, inst: str, c: int, t: int, sens: dict) -> list[tuple[str, float]]:
        o = self.src[inst]
        v = float(o[c])
        if v <= CAND_MIN or v < 0.12 * self.top_src(inst) or v < max(o[max(c - GAP[inst], 0):t + 1].tolist()):
            return []
        x, new = self._features(c, t)
        at = self.base + c
        if self.collect is not None:
            self.collect.setdefault(inst, []).append((at, self.period, x, new))
        model = self.models[inst]
        if not model:
            return []
        s1 = _sigmoid(score(model["un"], x))
        y = second_stage(x, new, s1, self.imp[inst], c, self.period, self.known[inst])
        self.imp[inst][c] = s1
        before = self.known[inst]
        self.known[inst] = learn(before, new, s1)
        if at * self.h < WARMUP_S:
            return []
        z = score(model["deux"], y) - model["seuil"]
        if inst == "kick" and self.sort and lone_snare(new, before):
            self.imp[inst][c] = 0.0                    # elle ne doit pas non plus dessiner le motif des kicks
            return []
        if self.net is not None and inst == "hat":
            z += model["seuil"] + SENS_SLOPE * math.log(max(float(sens.get("hat", 1.0)), 0.05))
            if z <= HAT_SURE:
                self.wait.append((at, z, self._force(inst, c, t)))
                return []
            return self._hat(at, self._force(inst, c, t))
        out = []
        for key in (inst, *(k for k in sens if k.startswith(inst + ":"))):
            zs = z + SENS_SLOPE * math.log(max(float(sens.get(key, 1.0)), 0.05))
            if zs > 0.0 and (at - self.last.get(key, -10 ** 9)) * self.h > REFRACTORY_S[inst]:
                self.last[key] = at
                out.append((key, self._force(inst, c, t)))
        return out

    def _net_hat(self, t: int, b: int) -> list:
        """Score du candidat + avis du reseau autour de lui : chacun rattrape les hats que l'autre manque."""
        at, z, force = self.wait[0]
        c = at - self.base
        z += NET_HAT[0] * _logit(float(self.P[c:t + 1, drumnet.OUTPUTS.index("hat")].max())) - NET_HAT[1]
        if z > 0.0 or t - c >= DELAY["hat"] + NET_WAIT:
            self.wait.pop(0)
        return [(key, b - 1 - c, f) for key, f in self._hat(at, force)] if z > 0.0 else []

    def _hat(self, at: int, force: float) -> list:
        if (at - self.last.get("hat", -10 ** 9)) * self.h <= REFRACTORY_S["hat"]:
            return []
        self.last["hat"] = at
        return [("hat", force)]

    def _net_snares(self, a: int, b: int, sens: dict) -> list:
        """Snares et claps lus par le reseau, y compris poses sur un kick. L'attaque est `LOOK` pas avant la reponse."""
        lim = _sigmoid(_logit(NET_SNARE) - SENS_SLOPE * math.log(max(float(sens.get("snare", 1.0)), 0.05)))
        out, look = [], drumnet.LOOK["snare"]
        for t, p in enumerate(self.P[a:b, drumnet.OUTPUTS.index("snare")].tolist(), a):
            if p <= lim:
                self.armed = True
            elif self.armed and t - look > 12:
                at = self.base + t
                if at * self.h < WARMUP_S or (at - self.last.get("snare", -10 ** 9)) * self.h <= REFRACTORY_S["snare"]:
                    continue
                self.last["snare"], self.armed = at, False
                out.append(("snare", b - 1 - t + look, self._force("snare", t - look, t)))
        return out

    def early(self, sens: dict) -> list[str]:
        """Raccourci du kick : une attaque franche des graves (detecteur temporel, ~5 ms) vient de tomber. Si le morceau place ses kicks ICI, elle part tout
        de suite, sans attendre que le spectre la voie en entier (~15 ms de plus). Hors de la place attendue, rien : le score complet tranchera."""
        c = self.n - 1
        if self.period <= 0.0 or not self.models.get("kick"):
            return []
        imp = self.imp["kick"]
        got = [max(imp[max(q - 5, 0):q + 7].tolist()) for q in (int(round(c - k * self.period)) for k in range(1, 9)) if q > 6]
        if len(got) < 4 or sum(got) / len(got) < EARLY_MIN:
            return []
        at, out = self.base + c, []
        for key in ("kick", *(k for k in sens if k.startswith("kick:"))):
            if float(sens.get(key, 1.0)) >= 0.7 and (at - self.last.get(key, -10 ** 9)) * self.h > REFRACTORY_S["kick"]:
                self.last[key] = at
                out.append(key)
        return out

    def _force(self, inst: str, c: int, t: int) -> float:
        """0,4..1 : amplitude de l'attaque dans son registre, rapportee a la plus forte recente (une ghost note donne un petit effet)."""
        name = {"kick": "low", "snare": "mid", "hat": "air"}[inst]
        r = self.R[name]
        rise = max(r[c:t + 1].tolist()) - float(r[c - 10])
        return 0.4 + 0.6 * min(max(rise / (float(self.M[name][c]) + 1e-9), 0.0), 1.0) ** 0.7

    def top_src(self, inst: str) -> float:
        return sum(g * self.top[n] for n, g in SOURCE[inst].items())


# --- les deux etages (partages avec l'outil de reglage) -----------------------------------------------------------------

def score(net: dict, x) -> float:
    """Logit d'un petit score non lineaire : 12 combinaisons d'indices (tanh), puis leur somme ponderee."""
    z = (np.asarray(x) - net["mu"]) / net["sd"]
    return float(np.tanh(net["a"] @ z + net["b"]) @ net["c"]) + float(net["d"])


def learn(known, new: list, s1: float):
    """Portrait de l'instrument dans CE morceau : (energie nouvelle moyenne par registre, meilleur score recent). Il ne s'apprend que sur les attaques les
    plus SURES du morceau : sur un rock, une snare seule ressemble a moitie a un kick et brouillait le portrait."""
    if s1 < 0.4:
        return known
    if known is None:
        return list(new), s1
    mean, best = known
    best = max(s1, best * 0.985)
    if s1 < 0.8 * best:
        return mean, best
    k = 0.15 * s1
    return [a + (b - a) * k for a, b in zip(mean, new)], best


def lone_snare(new: list, known) -> bool:
    """Nettement moins de graves ET plus de mediums que le kick habituel du morceau (ordre `BANDS`, decades) : une snare seule."""
    if known is None:
        return False
    d = [a - b for a, b in zip(new, known[0])]
    return d[1] < -0.45 and d[3] > 0.5 and d[4] > 0.4


def second_stage(x: list, new: list, s1: float, imp, c: int, period: float, known) -> list:
    """Indices du second etage : score du son, meme place des temps passes (1 a 8 temps, un sur deux, a mi-chemin, aux quarts), ecart au portrait."""
    y = [math.log(s1 + 1e-3)]
    if period > 0.0:
        def mean(ks) -> float:
            got = [max(imp[max(q - 4, 0):q + 5].tolist()) for q in (int(round(c - k * period)) for k in ks) if q > 6]
            return sum(got) / len(got) if got else 0.0
        beats = mean((1, 2, 3, 4, 5, 6, 7, 8))
        y += [beats, mean((2, 4, 6, 8)), mean((0.5, 1.5, 2.5, 3.5)), mean((0.25, 0.75, 1.25, 1.75)), beats * s1]
    else:
        y += [0.0] * 5
    if known is None:
        y += [0.0] * (len(new) + 1)
    else:
        y += [min(max(a - b, -1.5), 1.5) for a, b in zip(new, known[0])] + [min(s1 / known[1], 1.2) - 1.0]
    return y + x
