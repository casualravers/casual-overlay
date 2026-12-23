"""Banc audio de reference (#493) : kick, snare et hat, en trois versions (cable, micro, telephone), plus la nettete des enveloppes.

Rejoue de l'audio dans le VRAI `FeatureExtractor`, bloc par bloc comme le fil d'analyse, a vitesse simulee, et compare ce qu'il entend a une verite
terrain. `bench_kick.py` reste le banc historique du kick (non-regression de la suite) ; celui-ci juge les trois instruments sur de la vraie musique.

    python tools/bench_audio.py                                          # corpus synthetique (verite connue)
    python tools/bench_audio.py --dossier D:\\banc --json depart.json     # extraits reels + leur .drums.json a cote
    python tools/bench_audio.py --dossier D:\\banc --comparer depart.json # ecart avec une mesure d'avant
    python tools/bench_audio.py extraire set.wav --a 120 --duree 30 --dossier D:\\banc
    python tools/bench_audio.py annoter D:\\banc\\*.wav                    # pre-marque (calcul hors ligne), a corriger avec annoter_drums.py

Verite : `<audio>.drums.json` = {"kick": [s...], "snare": [...], "hat": [...], "source": "automatique" | "corrige"}. Une reference « automatique »
n'est PAS une preuve : le rapport la compte a part. Les audios et leurs marques restent hors du depot (droits).
Facultatif (#504) : "voice" et "fx" = zones [[debut, fin]...]. Cle absente = pas annote (jamais « pas de voix ») ; elles servent a compter les hats
entendus a tort pendant la voix ou un FX.

Datation : une detection est datee a la FIN du bloc qui l'a vue (comme en direct) : l'erreur contient le retard d'analyse. Les 2 premieres secondes ne
comptent pas (apprentissage du detecteur).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np                      # noqa: E402

import bench_kick as bk                 # noqa: E402
from engine.audio import FeatureExtractor      # noqa: E402

INSTRUMENTS = ("kick", "snare", "hat")
ZONES = ("voice", "fx")                 # marques en zones [debut, fin], pas en attaques (#504)
VERSIONS = ("cable", "micro", "telephone")
SKIP_S = 2.0                            # debut du morceau non juge
# Fenetre d'appariement [vrai - avant, vrai + apres] : plus etroite que la moitie d'une double-croche a 180 BPM (42 ms) pour les hats, sinon une
# detection en retard serait comptee pour le hat suivant.
WINDOWS = {"kick": (0.03, 0.09), "snare": (0.03, 0.09), "hat": (0.015, 0.045)}
RATE = 48000


# --- metriques ------------------------------------------------------------------------------------------------------

def score(got, truth, instrument: str, duration_s: float, skip: float = SKIP_S) -> dict:
    """Rappel, precision, F1, erreur de datation et faux par minute d'un instrument. `errors_ms` : toutes les erreurs (pour les totaux)."""
    early, late = WINDOWS[instrument]
    tr = [t for t in truth if t >= skip]
    # une detection a cheval sur la limite appartient a une attaque non jugee : ni juste ni fausse
    dropped = [t for t in truth if t < skip]
    g = [t for t in got if t >= skip and not any(t - late <= d <= t + early for d in dropped)]
    m = bk.match(g, tr, early, late)
    return _rates(m["tp"], m["fp"], m["fn"], [e * 1000.0 for e in m["errors"]], max(duration_s - skip, 0.0))


def _rates(tp: int, fp: int, fn: int, errors_ms: list, duration_s: float) -> dict:
    prec = tp / (tp + fp) if tp + fp else 1.0
    rec = tp / (tp + fn) if tp + fn else 1.0
    errs = sorted(errors_ms)
    return {"tp": tp, "fp": fp, "fn": fn, "duree_s": round(duration_s, 2), "rappel": round(rec, 4), "precision": round(prec, 4),
            "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
            "erreur_mediane_ms": round(statistics.median(errs), 1) if errs else None,
            "erreur_p95_ms": round(errs[min(len(errs) - 1, int(0.95 * len(errs)))], 1) if errs else None,
            "faux_par_minute": round(fp * 60.0 / duration_s, 1) if duration_s > 0 else 0.0,
            "errors_ms": [round(e, 2) for e in errs]}


def merge_zones(zones) -> list[tuple[float, float]]:
    """Zones triees, sans chevauchement ; une zone vide ou a l'envers disparait."""
    out: list[tuple[float, float]] = []
    for a, b in sorted((float(a), float(b)) for a, b in zones):
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def false_hats(got, truth, zones, duration_s: float, skip: float = SKIP_S) -> dict:
    """Hats entendus dans `zones` alors qu'aucun n'y est marque : une voix prise pour des hats (#504)."""
    early, late = WINDOWS["hat"]
    zs = merge_zones((max(a, skip), min(b, duration_s)) for a, b in zones)
    bad = [d for d in got if any(a <= d < b for a, b in zs) and not any(t - early <= d <= t + late for t in truth)]
    return _zone_rate(len(bad), sum(b - a for a, b in zs))


def _zone_rate(faux: int, seconds: float) -> dict:
    return {"faux_hats": faux, "secondes": round(seconds, 2), "faux_par_minute": round(faux * 60.0 / seconds, 1) if seconds > 0 else 0.0}


def zone_totals(rows: list[dict]) -> dict:
    """{version: {zone: faux hats}}. Seulement les verites sures : sans hats verifies, un faux hat ne veut rien dire."""
    acc: dict = {}
    for r in rows:
        if r["verite"] != "automatique":
            for z, m in r.get("zones", {}).items():
                c = acc.setdefault(r["version"], {}).setdefault(z, [0, 0.0])
                c[0] += m["faux_hats"]
                c[1] += m["secondes"]
    return {v: {z: _zone_rate(*c) for z, c in per.items()} for v, per in acc.items()}


def totals(rows: list[dict]) -> dict:
    """{version: {instrument: metriques}} sur l'ensemble des attaques (un morceau dense compte plus qu'un morceau vide)."""
    out: dict = {}
    for r in rows:
        for inst, m in r["instruments"].items():
            acc = out.setdefault(r["version"], {}).setdefault(inst, [0, 0, 0, [], 0.0])
            acc[0] += m["tp"]
            acc[1] += m["fp"]
            acc[2] += m["fn"]
            acc[3] += m["errors_ms"]
            acc[4] += m["duree_s"]
    res = {v: {i: _rates(*a) for i, a in per.items()} for v, per in out.items()}
    for per in res.values():
        for m in per.values():
            m.pop("errors_ms")
    return res


def _ramp(T, env, events, level: float) -> float | None:
    """Temps moyen (ms) pour que l'enveloppe parcoure `level` de sa montee apres chaque attaque (isolee). Le depart est la derniere valeur d'AVANT
    l'attaque : partir de la premiere valeur d'apres ecartait les attaques deja vues par ce bloc, donc les plus rapides (#494)."""
    out = []
    for t in events:
        m = (T >= t - 1e-6) & (T < t + 0.2)
        y = env[m]
        before = env[T < t - 1e-6]
        y0 = float(before[-1]) if len(before) else 0.0
        if len(y) and y.max() - y0 > 0.02:
            out.append(T[m][int(np.argmax(y >= y0 + level * (y.max() - y0)))] - t)
    return round(1000.0 * float(np.mean(out)), 1) if out else None


def _fall(T, env, events, level: float = 0.3, span: float = 0.45) -> float | None:
    """Temps moyen (ms) du pic a `level` x le pic ; plafonne a `span` si l'enveloppe ne redescend pas."""
    out = []
    for t in events:
        m = (T >= t) & (T < t + span)
        y, tt = env[m], T[m]
        if not len(y) or y.max() < 0.02:
            continue
        i = int(y.argmax())
        low = np.nonzero(y[i:] < level * y[i])[0]
        out.append(tt[i + int(low[0])] - tt[i] if len(low) else span)
    return round(1000.0 * float(np.mean(out)), 1) if out else None


def contrast(T, env, events) -> float | None:
    """Creux entre deux attaques consecutives : 1 = l'enveloppe retombe a zero, 0 = elle reste plate (on ne distingue plus les coups)."""
    out = []
    for a, b in zip(events, events[1:]):
        y = env[(T >= a) & (T < b)]
        if len(y) and y.max() > 1e-3:
            out.append((y.max() - y.min()) / y.max())
    return round(float(np.mean(out)), 3) if out else None


# --- rejeu ----------------------------------------------------------------------------------------------------------

def replay(signal, rate: int = RATE, sensitivity: float = 1.0, hop: int = bk.HOP) -> dict:
    """Rejoue `signal` comme le fil d'analyse. Rend les instants par instrument et les enveloppes (`T`, `env_kick`, `env_snare`, `env_hat`, `env_high`)."""
    ex = FeatureExtractor(rate, sensitivity=sensitivity)
    x = np.asarray(signal, dtype=np.float32)
    n = len(x) // hop
    buf = np.zeros(ex.win_size, dtype=np.float32)
    T = (np.arange(n) + 1) * hop / rate
    got: dict = {"kick": [], "snare": [], "hat": []}
    bass, high, air = np.zeros(n), np.zeros(n), np.zeros(n)
    for i in range(n):
        buf = np.concatenate((buf[hop:], x[i * hop:(i + 1) * hop]))
        t = float(T[i])
        levels, beat = ex.process(buf, hop / rate, t)
        if beat:
            got["kick"].append(t)
        if levels["edge_snare"]:
            got["snare"].append(t)
        if levels.get("edge_hat", levels["edge_hit"]):          # l'ancienne analyse n'a que les frappes
            got["hat"].append(t)
        bass[i], high[i], air[i] = levels["bass"], levels["high"], levels["bands"][-1]
    return {**got, "T": T, "env_kick": bass, "env_snare": high, "env_hat": air, "env_high": high}


# --- degradations ---------------------------------------------------------------------------------------------------

def degrade(x, rate: int, version: str, seed: int = 1):
    """`cable` : tel quel. `micro` : petite salle (reverberation de 0,35 s, 8 dB sous le direct) et souffle. `telephone` : haut-parleur de telephone
    (rien sous 300 Hz, -30 dB) et souffle du micro. Le son direct n'est jamais decale : la verite reste la meme."""
    x = np.asarray(x, dtype=np.float32)
    if version == "cable":
        return x
    if version == "telephone":
        return bk._phone(x, rate, 300.0, -30.0, 0.0008, seed)
    if version != "micro":
        raise ValueError(f"version inconnue : {version}")
    rg = np.random.default_rng(seed)
    k = np.arange(int(0.35 * rate)) / rate
    ir = rg.standard_normal(len(k)) * np.exp(-6.9 * k / 0.35)
    ir[:int(0.004 * rate)] = 0.0                                    # premieres reflexions apres ~1,4 m de trajet en plus
    ir *= 10 ** (-8.0 / 20.0) / float(np.sqrt(np.sum(ir * ir)))
    ir[0] = 1.0
    size = len(x) + len(ir)
    wet = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:len(x)]
    return (0.3 * wet + 0.001 * rg.standard_normal(len(x))).astype(np.float32)


# --- corpus synthetique (verite connue) -----------------------------------------------------------------------------

def _hat(rg, rate: int, vel: float = 1.0):
    k = np.arange(int(0.05 * rate)) / rate
    return vel * 0.12 * np.diff(rg.standard_normal(len(k)), prepend=0) * np.exp(-k / 0.012)


def _snare(rg, rate: int):
    k = np.arange(int(0.15 * rate)) / rate
    return 0.3 * rg.standard_normal(len(k)) * np.exp(-k / 0.04) + 0.3 * np.sin(2 * np.pi * 190 * k) * np.exp(-k / 0.05)


def _put(out, sig, at: float, rate: int) -> None:
    i = int(at * rate)
    m = min(len(sig), len(out) - i)
    if m > 0:
        out[i:i + m] += sig[:m]


ACCENTS = (1.0, 0.35, 0.7, 0.35)         # force des quatre doubles-croches d'un temps


def song(bpm: float, seconds: float, snare: bool = False, saturated: bool = False, kick: bool = True, bass: bool = True, accents=ACCENTS,
         rate: int = RATE, seed: int = 3):
    """Morceau synthetique : kick sur chaque temps, hats en doubles-croches accentues, snare POSEE SUR le kick des temps 2 et 4 (house, tekno), basse sur
    les contretemps ; `saturated` : kick sature a longue queue et basse continue (hardcore)."""
    rg = np.random.default_rng(seed)
    out = np.zeros(int(seconds * rate))
    step = 60.0 / bpm / 4.0
    truth: dict = {"kick": [], "snare": [], "hat": []}
    kk = bk._kick(rate, saturated)
    bt = np.arange(int(step * 1.6 * rate)) / rate
    note = 0.35 * np.minimum(bt / 0.01, 1.0) * np.exp(-bt / 0.1) * np.sin(2 * np.pi * 55 * bt)
    for i in range(int((seconds - 0.4) / step)):
        t, q = i * step, i % 16
        if kick and q % 4 == 0:
            _put(out, kk, t, rate)
            truth["kick"].append(t)
        if snare and q in (4, 12):
            _put(out, _snare(rg, rate), t, rate)
            truth["snare"].append(t)
        _put(out, _hat(rg, rate, accents[q % 4]), t, rate)
        truth["hat"].append(t)
        if bass and not saturated and q % 4 == 2:
            _put(out, note, t, rate)
    if saturated:
        out += 0.25 * np.sin(2 * np.pi * 50 * np.arange(len(out)) / rate)
    out += 0.002 * rg.standard_normal(len(out))
    return out.astype(np.float32), truth


def synthetic_corpus(seconds: float = 20.0, bpms=(124, 150, 174, 180)) -> dict:
    """nom -> (signal, frequence, verite)."""
    corpus = {}
    for bpm in bpms:
        corpus[f"{bpm} BPM : kick, basse, hats"] = song(bpm, seconds)
        corpus[f"{bpm} BPM : + snare sur le kick"] = song(bpm, seconds, snare=True)
        corpus[f"{bpm} BPM : kick sature, basse continue"] = song(bpm, seconds, snare=True, saturated=True)
    return {n: (s, RATE, t) for n, (s, t) in corpus.items()}


def bench_envelopes(sensitivity: float = 1.0) -> dict:
    """Nettete des enveloppes sur des sons isoles (toutes les 507 ms), et contraste entre deux doubles-croches de meme force."""
    rg = np.random.default_rng(5)
    makers = {"kick": lambda: bk._kick(RATE), "snare": lambda: _snare(rg, RATE), "hat": lambda: _hat(rg, RATE)}
    out: dict = {"reponse": {}, "contraste": {}}
    for inst, make in makers.items():
        x = np.zeros(8 * RATE)
        events = [0.013 + i * 0.507 for i in range(1, 15)]
        for t in events:
            _put(x, make(), t, RATE)
        r = replay((x + 0.001 * rg.standard_normal(len(x))).astype(np.float32), RATE, sensitivity)
        ev, env = [t for t in events if t >= SKIP_S], r["env_" + inst]
        out["reponse"][inst] = {"montee_50_ms": _ramp(r["T"], env, ev, 0.5), "montee_90_ms": _ramp(r["T"], env, ev, 0.9), "retombee_30_ms": _fall(r["T"], env, ev)}
    for bpm in (124, 150, 174):
        x, truth = song(bpm, 8.0, kick=False, bass=False, accents=(1.0, 1.0, 1.0, 1.0))
        r = replay(x, RATE, sensitivity)
        ev = [t for t in truth["hat"] if t >= SKIP_S]
        out["contraste"][str(bpm)] = {"hat": contrast(r["T"], r["env_hat"], ev), "aigus": contrast(r["T"], r["env_high"], ev)}
    return out


# --- fichiers -------------------------------------------------------------------------------------------------------

def truth_path(audio) -> Path:
    return Path(audio).with_suffix(".drums.json")


def read_truth(path) -> dict:
    """Verite relue : trois listes triees, les zones (`None` = pas annote) et `source` (« automatique » si absente : on ne presume jamais qu'une
    verite a ete corrigee)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {i: sorted(float(t) for t in data.get(i, [])) for i in INSTRUMENTS}
    out.update({z: merge_zones(data[z]) if data.get(z) is not None else None for z in ZONES})
    out["source"] = str(data.get("source", "automatique"))
    return out


def write_truth(path, marks: dict, source: str) -> Path:
    """Ecriture par un fichier voisin puis remplacement : une coupure ne laisse jamais une verite a moitie ecrite."""
    path = Path(path)
    data = {"source": source, **{i: [round(float(t), 4) for t in sorted(marks.get(i, []))] for i in INSTRUMENTS}}
    data.update({z: [[round(a, 4), round(b, 4)] for a, b in merge_zones(marks[z])] for z in ZONES if marks.get(z) is not None})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return path


def extract(audio, start: float, seconds: float, folder) -> Path:
    """Copie un extrait en WAV 16 bits 48 kHz (ffmpeg : tout format, sans charger un set entier en memoire)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{Path(audio).stem}_{int(start):05d}s.wav"
    if out.exists():
        raise FileExistsError(f"{out} existe deja : supprime-le pour le refaire (ses marques seraient perdues de vue)")
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(audio), "-t", str(seconds), "-vn", "-ar", str(RATE), "-c:a", "pcm_s16le", str(out)]
    proc = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"extrait impossible ({Path(audio).name}) : {proc.stderr.decode(errors='replace')[-200:]}")
    return out


# --- pre-marquage hors ligne ----------------------------------------------------------------------------------------
# Regarde le morceau ENTIER (periode globale, voisinage avant ET apres chaque attaque) : rien de commun avec le detecteur juge, qui ne connait que le passe.

A_HOP = 240                              # 5 ms


def _band_db(x, rate: int, win: int, bands) -> tuple[list, list]:
    """Par bande : (hausse centree du log-spectre, energie). Trames centrees sur l'instant (non causal)."""
    pad = np.concatenate((np.zeros(win // 2, np.float32), x, np.zeros(win, np.float32)))
    frames = np.lib.stride_tricks.sliding_window_view(pad, win)[::A_HOP][:len(x) // A_HOP]
    w = np.hanning(win).astype(np.float32)
    f = np.fft.rfftfreq(win, 1.0 / rate)
    sels = [(f >= lo) & (f < hi) for lo, hi in bands]
    parts: list = [[] for _ in bands]
    for a in range(0, len(frames), 2000):                           # par paquets : 30 s a la fois tiendraient en memoire, un set non
        mag = np.abs(np.fft.rfft(frames[a:a + 2000] * w, axis=1)) * 2.0 / float(w.sum())
        for p, sel in zip(parts, sels):
            p.append(mag[:, sel])
    flux, energy = [], []
    for p in parts:
        m = np.concatenate(p)
        logm = np.log1p(1000.0 * m)
        d = np.zeros(len(m))
        d[1:-1] = np.maximum(logm[2:] - logm[:-2], 0.0).mean(axis=1)
        flux.append(d)
        energy.append(np.sqrt((m * m).mean(axis=1)))
    return flux, energy


def _norm(v):
    top = float(np.percentile(v, 99)) if len(v) else 0.0
    return v / top if top > 1e-9 else np.zeros_like(v)


def _peaks(v, gap: int, floor: float, local: float = 1.5, span: int = 100) -> list[int]:
    """Maxima locaux (seuls a `gap` trames a la ronde) au-dessus de `floor` et de `local` x la moyenne des `span` trames de part et d'autre."""
    c = np.concatenate(([0.0], np.cumsum(v)))
    n = len(v)
    out: list[int] = []
    for i in range(1, n - 1):
        if v[i] < floor or v[i] < v[i - 1] or v[i] <= v[i + 1]:
            continue
        a, b = max(i - span, 0), min(i + span + 1, n)
        if v[i] < local * (c[b] - c[a]) / (b - a) or v[i] < v[max(i - gap, 0):i + gap + 1].max():
            continue
        if not out or i - out[-1] >= gap:
            out.append(i)
    return out


def _attack(x, rate: int, t: float, before: float = 0.025, after: float = 0.020) -> float:
    """Recale une attaque sur la plus forte montee du signal autour de `t` (enveloppe de 2 ms) : la marque tombe au debut du son."""
    step = max(int(0.001 * rate), 1)
    a = max(int((t - before) * rate), 0)
    seg = np.abs(x[a:int((t + after) * rate)])
    n = len(seg) // step
    if n < 6:
        return t
    e = np.sqrt((seg[:n * step].reshape(n, step) ** 2).mean(axis=1))
    rise = np.array([e[i:i + 3].mean() - e[max(i - 3, 0):i].mean() if i else 0.0 for i in range(n - 2)])
    return (a + int(rise.argmax()) * step) / rate


def _period(v, lo: float = 0.32, mid: float = 0.50, hi: float = 0.64) -> float:
    """Periode du temps (s) par autocorrelation sur tout l'extrait : 120 a 187 BPM, ou plus lent (jusqu'a 94) si c'est nettement plus net. Sans cette
    preference, un set a 150 BPM se calait parfois sur un temps et demi (0,6 s) et la moitie des marques tombait a cote."""
    d = A_HOP / RATE
    y = v - v.mean()
    ac = np.fft.irfft(np.abs(np.fft.rfft(y, 2 * len(y))) ** 2)[:len(y)]
    a, m, b = int(lo / d), int(mid / d) + 1, min(int(hi / d) + 1, len(y))
    if b <= m:
        return 0.5
    fast, slow = a + int(ac[a:m].argmax()), m + int(ac[m:b].argmax())
    return (slow if ac[slow] > 1.25 * ac[fast] else fast) * d


def auto_marks(x, rate: int) -> dict:
    """Pre-marques {kick, snare, hat} d'un extrait : point de depart a corriger a l'oreille."""
    x = np.asarray(x, dtype=np.float32)
    if rate != RATE:
        n = int(len(x) * RATE / rate)
        x, rate = np.interp(np.arange(n) * rate / RATE, np.arange(len(x)), x).astype(np.float32), RATE
    if len(x) < RATE or float(np.abs(x).max()) < 1e-4:
        return {i: [] for i in INSTRUMENTS}
    d = A_HOP / RATE
    (low, body), (low_e, _e) = _band_db(x, rate, 1024, ((35.0, 130.0), (130.0, 450.0)))
    (_f1, high), (mid_e, _e2) = _band_db(x, rate, 512, ((1200.0, 5000.0), (7000.0, 16000.0)))
    # kick : graves ET corps montent ensemble (une basse seule n'a pas le corps, une snare n'a pas les graves), sur la periode du morceau
    k = _norm(np.sqrt(_norm(low) * _norm(body)))
    per = _period(k)
    fine = np.linspace(per * 0.985, per * 1.015, 121)
    tt = np.arange(len(k)) * d
    best = (-1.0, per, 0.0)
    for p in fine:
        ph = ((tt % p) / p * 40).astype(int) % 40
        prof = np.bincount(ph, k, 40) / np.maximum(np.bincount(ph, minlength=40), 1)
        if prof.max() > best[0]:
            best = (float(prof.max()), float(p), (int(prof.argmax()) + 0.5) / 40 * float(p))
    _v, per, phase = best
    on = []
    for j in range(int(len(x) / rate / per) + 1):
        c = int((phase + j * per) / d)
        a, b = max(c - 9, 0), min(c + 10, len(k))
        if b > a:
            i = a + int(k[a:b].argmax())
            on.append((i, float(k[i])))
    ref = float(np.median([v for _i, v in on])) if on else 1.0
    weight = {i: float(low_e[i:i + 12].max()) for i, _v in on}       # graves dans les 60 ms qui suivent : une cassure n'en a pas
    heavy = float(np.percentile(list(weight.values()), 75)) if weight else 0.0
    kicks = [i for i, v in on if v > 0.35 * ref and weight[i] > 0.2 * heavy]
    strong = float(np.percentile([v for _i, v in on], 75)) if on else 1.0
    for i in _peaks(k, 16, 1.1 * strong):                            # hors du temps (roulement, break) : seulement ce qui est plus franc que les kicks du temps
        if all(abs(i - q) > 18 for q in kicks):
            kicks.append(i)
    # snare / clap : le souffle des mediums TIENT 10 a 50 ms apres l'attaque (un hat est deja retombe, le claquement d'un kick aussi)
    hold = np.convolve(np.concatenate((mid_e, np.zeros(10))), np.ones(8) / 8.0)[9:9 + len(mid_e)]
    s = _norm(np.maximum(hold - np.concatenate((np.zeros(4), mid_e))[:len(mid_e)], 0.0))
    hats = _peaks(_norm(high), 8, 0.10, 1.3)
    snares = _peaks(s, 24, 0.5, 2.0)
    if hats:                                                         # morceau SANS snare : le plus fort des hats ne doit pas en devenir une
        usual = float(np.percentile([s[max(i - 2, 0):i + 3].max() for i in hats], 80))
        snares = [i for i in snares if s[i] > 2.0 * usual]
    spec = np.fft.rfft(x)
    spec[np.fft.rfftfreq(len(x), 1.0 / rate) < 6000.0] = 0.0
    treble = np.fft.irfft(spec, len(x)).astype(np.float32)           # un hat se recale sur les aigus seuls : le kick ou la basse d'a cote montent plus fort
    out = {}
    for name, idx in (("kick", kicks), ("snare", snares), ("hat", hats)):
        ts = sorted(_attack(treble if name == "hat" else x, rate, i * d) for i in idx)
        out[name] = [round(t, 4) for q, t in enumerate(ts) if q == 0 or t - ts[q - 1] > 0.03]
    return out


def annotate(audio) -> Path:
    """Ecrit la verite « automatique » d'un audio. Refuse d'ecraser une verite corrigee a la main."""
    out = truth_path(audio)
    old = read_truth(out) if out.exists() else None
    if old and (old["source"] != "automatique" or any(old[z] is not None for z in ZONES)):     # des zones ne viennent que d'une main humaine
        raise FileExistsError(f"{out.name} a ete corrige a la main : je ne l'ecrase pas")
    x, rate = bk.read_audio(Path(audio))
    return write_truth(out, auto_marks(x, rate), "automatique")


# --- banc -----------------------------------------------------------------------------------------------------------

def bench_one(job: tuple) -> dict:
    """Un morceau dans une version (tache d'un processus). `job` = (nom, signal ou chemin, frequence, verite, source, version, sensibilite)."""
    name, sig, rate, truth, source, version, sens = job
    if isinstance(sig, (str, Path)):
        sig, rate = bk.read_audio(Path(sig))
    r = replay(degrade(sig, rate, version), rate, sens)
    dur = len(sig) / rate
    return {"nom": name, "version": version, "verite": source, "instruments": {i: score(r[i], truth[i], i, dur) for i in INSTRUMENTS},
            "zones": {z: false_hats(r["hat"], truth["hat"], truth[z], dur) for z in ZONES if truth.get(z) is not None}}


def jobs_synthetic(seconds: float, versions, sens: float) -> list:
    return [(n, s, r, t, "connue", v, sens) for n, (s, r, t) in synthetic_corpus(seconds).items() for v in versions]


def jobs_folder(folder, versions, sens: float) -> list:
    out = []
    for tp in sorted(Path(folder).glob("*.drums.json")):
        stem = tp.name[:-len(".drums.json")]
        audio = next((p for p in sorted(tp.parent.glob(glob.escape(stem) + ".*")) if p.suffix.lower() in (".wav", ".mp3", ".flac", ".aiff", ".m4a", ".ogg")), None)
        if audio is None:
            print(f"{tp.name} : audio introuvable, ignore", file=sys.stderr)
            continue
        truth = read_truth(tp)
        out += [(stem, str(audio), 0, truth, truth["source"], v, sens) for v in versions]
    return out


def run(jobs: list, workers: int | None = None) -> list[dict]:
    workers = max(1, min(4, (os.cpu_count() or 2) // 2)) if workers is None else workers
    if workers <= 1 or len(jobs) < 2:
        return [bench_one(j) for j in jobs]
    with ProcessPoolExecutor(min(workers, len(jobs))) as pool:
        return list(pool.map(bench_one, jobs))


def _line(name: str, m: dict) -> str:
    def ms(v):
        return f"{v:.0f} ms" if v is not None else "-"
    vrais, vus = m["tp"] + m["fn"], m["tp"] + m["fp"]               # rien a trouver ou rien trouve : « - », pas un « 1.00 » trompeur
    rec, prec, f1 = (f"{v:.2f}" if ok else "-" for v, ok in ((m["rappel"], vrais), (m["precision"], vus), (m["f1"], vrais)))
    return (f"  {name[:46]:46s} {vrais:6d} {rec:>7s} {prec:>7s} {f1:>6s} {ms(m['erreur_mediane_ms']):>8s} "
            f"{ms(m['erreur_p95_ms']):>8s} {m['faux_par_minute']:9.1f}")


def groups(rows: list[dict]) -> list[tuple[str, list]]:
    """Separe les verites sures des verites automatiques : jamais dans le meme total."""
    sure = [r for r in rows if r["verite"] != "automatique"]
    auto = [r for r in rows if r["verite"] == "automatique"]
    return [(t, g) for t, g in (("TOTAUX", sure), ("TOTAUX SUR MARQUES AUTOMATIQUES (non corrigees : une tendance, PAS une preuve)", auto)) if g]


def report(rows: list[dict], env: dict | None = None, detail: bool = True) -> str:
    head = f"  {'':46s} {'vrais':>6s} {'rappel':>7s} {'prec.':>7s} {'F1':>6s} {'err med':>8s} {'err p95':>8s} {'faux/min':>9s}"
    lines = []
    if detail:
        for inst in INSTRUMENTS:
            lines += [f"{inst.upper()} par morceau", head]
            lines += [_line(f"{r['version']:9s} {r['nom']}", r["instruments"][inst]) for r in rows] + [""]
    for title, g in groups(rows):
        lines += [title, head]
        lines += [_line(f"{v:9s} {i}", m) for v, per in totals(g).items() for i, m in per.items()] + [""]
    zt = zone_totals(rows)
    if zt:
        lines.append("HATS ENTENDUS A TORT pendant la voix et les FX (verites corrigees)")
        lines += [f"  {v:9s} {z:5s} : {m['faux_hats']} en {m['secondes']:.0f} s, soit {m['faux_par_minute']:.0f} par minute"
                  for v, per in zt.items() for z, m in per.items()] + [""]
    if env:
        lines.append("ENVELOPPES (sons isoles) : montee a 50 % / 90 % du pic, retombee a 30 %")
        lines += [f"  {i:6s} {m['montee_50_ms']} / {m['montee_90_ms']} ms, {m['retombee_30_ms']} ms" for i, m in env["reponse"].items()]
        lines.append("CONTRASTE entre deux doubles-croches (1 = retombe a zero, 0 = plat)")
        lines += [f"  {b} BPM : source hat {m['hat']}, aigus {m['aigus']}" for b, m in env["contraste"].items()]
    return "\n".join(lines)


def export(rows: list[dict], env: dict | None, sens: float) -> dict:
    slim = [{**r, "instruments": {i: {k: v for k, v in m.items() if k != "errors_ms"} for i, m in r["instruments"].items()}} for r in rows]
    sure = [r for r in rows if r["verite"] != "automatique"]
    auto = [r for r in rows if r["verite"] == "automatique"]
    return {"sensibilite": sens, "totaux": totals(sure), "totaux_automatiques": totals(auto), "zones": zone_totals(rows), "enveloppes": env, "morceaux": slim}


def compare(old: dict, new: dict) -> str:
    """Ecart de F1 et de retard entre deux mesures exportees (`--json`)."""
    lines = ["COMPARAISON (avant -> maintenant)"]
    for key, title in (("totaux", ""), ("totaux_automatiques", " (marques automatiques)")):
        for v, per in new.get(key, {}).items():
            for i, m in per.items():
                o = old.get(key, {}).get(v, {}).get(i)
                if o:
                    lines.append(f"  {v:9s} {i:5s}{title} : F1 {o['f1']:.2f} -> {m['f1']:.2f} ({m['f1'] - o['f1']:+.2f}), "
                                 f"retard median {o['erreur_mediane_ms']} -> {m['erreur_mediane_ms']} ms")
    for v, per in new.get("zones", {}).items():
        for z, m in per.items():
            o = old.get("zones", {}).get(v, {}).get(z)
            if o:
                lines.append(f"  {v:9s} faux hats pendant {z} : {o['faux_par_minute']:.0f} -> {m['faux_par_minute']:.0f} par minute")
    if len(lines) == 1:
        lines.append("  rien de comparable (ni les memes versions, ni les memes sources de verite)")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Banc audio de reference : kick, snare, hat")
    ap.add_argument("commande", nargs="?", choices=("mesurer", "extraire", "annoter"), default="mesurer")
    ap.add_argument("fichiers", nargs="*")
    ap.add_argument("--dossier", help="dossier des extraits (hors du depot)")
    ap.add_argument("--a", type=float, default=0.0, help="extraire : debut de l'extrait, en secondes")
    ap.add_argument("--duree", type=float, help="extraire : duree de l'extrait (defaut 30) ; sinon duree du corpus synthetique (defaut 20)")
    ap.add_argument("--versions", default=",".join(VERSIONS), help="cable,micro,telephone")
    ap.add_argument("--sensibilite", type=float, default=1.0)
    ap.add_argument("--json", help="ecrit la mesure dans ce fichier")
    ap.add_argument("--comparer", help="mesure d'avant (fichier ecrit par --json)")
    ap.add_argument("--resume", action="store_true", help="seulement les totaux")
    a = ap.parse_args(argv)
    if a.commande in ("extraire", "annoter") and not a.fichiers:
        ap.error(f"{a.commande} : donne au moins un fichier audio")
    try:
        if a.commande == "extraire":
            if not a.dossier:
                ap.error("extraire : --dossier est obligatoire")
            for f in a.fichiers:
                print("ecrit", extract(f, a.a, a.duree or 30.0, a.dossier))
            return 0
        if a.commande == "annoter":
            files = [p for f in a.fichiers for p in (sorted(glob.glob(f)) or [f])]
            for f in files:
                out = annotate(f)
                t = read_truth(out)
                print(f"ecrit {out.name} : {len(t['kick'])} kicks, {len(t['snare'])} snares, {len(t['hat'])} hats (a corriger : python tools/annoter_drums.py)")
            return 0
    except (OSError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    versions = [v.strip() for v in a.versions.split(",") if v.strip()]
    bad = [v for v in versions if v not in VERSIONS]
    if bad or not versions:
        ap.error(f"version inconnue : {', '.join(bad) or '(vide)'} (choix : {', '.join(VERSIONS)})")
    jobs = jobs_folder(a.dossier, versions, a.sensibilite) if a.dossier else jobs_synthetic(a.duree or 20.0, versions, a.sensibilite)
    if not jobs:
        print("aucun extrait avec un .drums.json a cote")
        return 1
    rows = run(jobs)
    env = None if a.dossier else bench_envelopes(a.sensibilite)
    print(report(rows, env, not a.resume))
    data = export(rows, env, a.sensibilite)
    if a.comparer:
        print("\n" + compare(json.loads(Path(a.comparer).read_text(encoding="utf-8")), data))
    if a.json:
        Path(a.json).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
