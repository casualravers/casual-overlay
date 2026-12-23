"""Etude #502 : un petit reseau causal (kick, snare, hat, voix, FX) entend-il mieux que `engine.drums` ? Outil d'etude, jamais importe par le programme.

    <python avec torch> tools/etude_reseau.py generer  --travail D:\\etude --morceaux 3000     # morceaux fabriques, reduits a leur spectre
    <python avec torch> tools/etude_reseau.py entrainer --travail D:\\etude --epoques 30        # poids + seuils (choisis sur la synthese)
    <python avec torch> tools/etude_reseau.py juger    --travail D:\\etude --dossier D:\\banc   # extraits reels, jamais vus
    <python avec torch> tools/etude_reseau.py exporter --travail D:\\etude                       # engine/drumnet.npz, lu par engine/drumnet.py

Environnement separe (`python -m venv`, puis torch CPU et numpy) : rien de tout cela n'entre dans requirements-gl.txt. Entree du reseau :
les 27 sous-bandes de `engine.spectral` (un pas toutes les 2,7 ms), rapportees au plus fort niveau recent. Aucun son futur, normalisation comprise.
Les extraits reels ne servent ni a l'entrainement ni au choix d'un seuil. Resultats et verdict : docs/plans/2026-12-23-etude-reseau-502.md.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np                      # noqa: E402

import bench_audio as ba                # noqa: E402
import bench_kick as bk                 # noqa: E402
from engine.spectral import REGISTERS, SpectralBank      # noqa: E402

RATE = 48000
H = 128 / RATE
SECONDS = 12.0
EVENTS = ("kick", "snare", "hat")
OUTPUTS = (*EVENTS, "voice", "fx")
BANDS = sum(r[3] for r in REGISTERS.values())
LOOK = {"kick": 5, "snare": 5, "hat": 3}            # pas entre l'attaque et la reponse demandee (13 et 8 ms)
REFRACTORY_S = {"kick": 0.13, "snare": 0.12, "hat": 0.045}
CHANNELS, DILATIONS = 48, (1, 2, 4, 8, 16, 32, 64, 128, 256)      # 2,7 s de passe


# --- morceaux fabriques ---------------------------------------------------------------------------------------------

def _filter(x, lo: float, hi: float, order: int = 4):
    """Passe-bande sans finesse (module seul) : 24 dB / octave."""
    f = np.fft.rfftfreq(len(x), 1.0 / RATE) + 1e-3
    g = 1.0 / np.sqrt((1 + (lo / f) ** (2 * order)) * (1 + (f / hi) ** (2 * order)))
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))


def _saw(f, n: int, rg):
    ph = np.cumsum(np.broadcast_to(f, n)) / RATE + rg.random()
    return 2.0 * (ph % 1.0) - 1.0


def kick_sound(rg, hard: bool):
    n = int(rg.uniform(0.15, 0.42 if hard else 0.32) * RATE)
    k = np.arange(n) / RATE
    glide = rg.uniform(42, 62) + rg.uniform(60, 330) * np.exp(-k / rg.uniform(0.008, 0.045)) + (rg.uniform(0, 120) * np.exp(-k / 0.12) if hard else 0.0)
    body = np.exp(-k / rg.uniform(0.06, 0.28 if hard else 0.16)) * (1 - np.exp(-k / 0.0015)) * np.sin(2 * np.pi * np.cumsum(glide) / RATE)
    if hard:
        for _ in range(int(rg.integers(1, 3))):
            body = np.tanh(rg.uniform(2, 14) * (body + rg.uniform(-0.15, 0.15)))
            body = _filter(body, 30, rg.uniform(1500, 9000), 2)
    elif rg.random() < 0.5:
        body = np.tanh(rg.uniform(1, 4) * body)
    click = rg.standard_normal(n) * np.exp(-k / rg.uniform(0.001, 0.006))
    out = body / (np.abs(body).max() + 1e-9) + rg.uniform(0, 0.35) * click
    return out * np.minimum((n - np.arange(n)) / 480.0, 1.0)


def snare_sound(rg):
    n = int(rg.uniform(0.1, 0.35) * RATE)
    k = np.arange(n) / RATE
    noise = _filter(rg.standard_normal(n), rg.uniform(300, 1800), rg.uniform(5000, 14000), 2)
    noise /= np.abs(noise).max()
    dec = rg.uniform(0.025, 0.11)
    env = np.exp(-k / dec)
    if rg.random() < 0.45:                              # clap : trois ou quatre rafales serrees
        gap = rg.uniform(0.007, 0.013)
        env = sum(np.where(k >= j * gap, np.exp(-(k - j * gap) / (0.006 if j < 3 else dec)), 0.0) for j in range(4)) / 1.5
        tone = 0.0
    else:
        tone = rg.uniform(0.1, 0.9) * np.sin(2 * np.pi * np.cumsum(rg.uniform(150, 260) * (1 + rg.uniform(0, 0.8) * np.exp(-k / 0.01))) / RATE) * np.exp(-k / rg.uniform(0.03, 0.09))
    return np.tanh(rg.uniform(0.8, 3.0) * (noise * env + tone))


def hat_sound(rg, opened: bool):
    dec = rg.uniform(0.06, 0.2) if opened else rg.uniform(0.006, 0.035)
    n = int(min(6 * dec, 0.4) * RATE)
    k = np.arange(n) / RATE
    x = rg.standard_normal(n)
    if rg.random() < 0.5:                               # metal : carres desaccordes
        f0 = rg.uniform(300, 700)
        x = 0.3 * x + sum(np.sign(np.sin(2 * np.pi * f0 * r * k + rg.random() * 6)) for r in (2.0, 3.0, 4.16, 5.43, 6.79, 8.21)) / 3.0
    # un hat sur deux descend dans les mediums (909 ouvert, shaker, hat sature) : c'est lui que l'on prend pour une snare
    x = _filter(x, rg.uniform(4500, 9000) if rg.random() < 0.5 else rg.uniform(1200, 4500), rg.uniform(9000, 20000), int(rg.integers(1, 4)))
    if rg.random() < 0.4:
        x = np.tanh(rg.uniform(1, 4) * x / (np.abs(x).max() + 1e-9))
    return x / (np.abs(x).max() + 1e-9) * np.exp(-k / dec) * np.minimum(k / 0.0004, 1.0)


def voice_sound(rg, seconds: float):
    """Source glottique et formants qui bougent, syllabes, consonnes soufflees : la forme d'une voix, pas son realisme."""
    n = int(seconds * RATE)
    k = np.arange(n) / RATE
    f0 = rg.choice([rg.uniform(85, 160), rg.uniform(170, 320)])
    walk = np.interp(k, np.arange(0, seconds + 0.3, 0.25), np.cumsum(rg.normal(0, 0.09, int((seconds + 0.3) / 0.25) + 1))[:len(np.arange(0, seconds + 0.3, 0.25))])
    pitch = f0 * 2 ** (np.clip(walk, -0.7, 0.7) + 0.012 * np.sin(2 * np.pi * rg.uniform(4.5, 6.5) * k))
    src = _saw(pitch, n, rg) + 0.12 * rg.standard_normal(n)
    out, t = np.zeros(n), 0.0
    while t < seconds - 0.1:
        d = rg.uniform(0.09, 0.45)
        a, b = int(t * RATE), min(int((t + d) * RATE), n)
        m = b - a
        if m < 960:
            break
        env = np.minimum(np.arange(m) / (0.02 * RATE), 1) * np.minimum((m - np.arange(m)) / (0.04 * RATE), 1)
        seg = sum(g * _filter(src[a:b], c * 0.86, c * 1.16, 1) for g, c in ((1.0, rg.uniform(280, 850)), (0.7, rg.uniform(850, 2300)), (0.35, rg.uniform(2300, 3400))))
        out[a:b] += rg.uniform(0.5, 1) * env * seg
        if rg.random() < 0.5:                           # s, ch, t
            c = int(rg.uniform(0.03, 0.12) * RATE)
            s = _filter(rg.standard_normal(c), rg.uniform(2500, 5500), 12000, 2) * np.sin(np.pi * np.arange(c) / c)
            at = max(a - c // 2, 0)
            out[at:at + c] += rg.uniform(0.1, 0.9) * s[:max(0, min(c, n - at))]
        if rg.random() < 0.35:                          # occlusive (t, k, p) : une attaque seche, le pire piege pour les hats
            c = int(rg.uniform(0.006, 0.03) * RATE)
            s = _filter(rg.standard_normal(4 * c), rg.uniform(800, 4000), rg.uniform(6000, 14000), 1)[:c] * np.exp(-np.arange(c) / (c / 3))
            out[a:a + c] += rg.uniform(0.2, 0.9) * s[:max(0, min(c, n - a))] / (np.abs(s).max() + 1e-9)
        t += d + (rg.uniform(0.0, 0.08) if rg.random() < 0.75 else rg.uniform(0.1, 0.35))
    return out / (np.abs(out).max() + 1e-9)


def fx_sound(rg):
    """(son, genre) : montee, souffle, zap, sirene, organique."""
    kind = str(rg.choice(["riser", "sweep", "zap", "sirene", "organique"]))
    d = {"riser": rg.uniform(2, 6), "sweep": rg.uniform(0.6, 2.5), "zap": rg.uniform(0.15, 0.6), "sirene": rg.uniform(1.5, 4), "organique": rg.uniform(1.5, 5)}[kind]
    n = int(d * RATE)
    u = np.arange(n) / n
    if kind in ("riser", "sweep"):
        path = u if kind == "riser" else (np.sin(np.pi * u) if rg.random() < 0.5 else 1 - u)
        noise, out = rg.standard_normal(n), np.zeros(n)
        size, hop = 4096, 2048
        win = np.hanning(size)
        f = np.fft.rfftfreq(size, 1 / RATE)
        for a in range(0, n - size, hop):               # passe-bande dont le centre se deplace
            c = 250 * 2 ** (rg.uniform(4.6, 5.4) * path[a + hop])
            out[a:a + size] += np.fft.irfft(np.fft.rfft(noise[a:a + size] * win) * np.exp(-(np.log2((f + 1) / c) / 0.6) ** 2), size)
        if kind == "riser" and rg.random() < 0.6:
            out = out / (np.abs(out).max() + 1e-9) + 0.5 * _filter(_saw(200 * 2 ** (3 * u), n, rg), 100, 6000, 2)
        out = out * (0.15 + 0.85 * (u ** 1.5 if kind == "riser" else np.sin(np.pi * u)))
    elif kind == "zap":
        out = np.sin(2 * np.pi * np.cumsum(rg.uniform(80, 500) + rg.uniform(1500, 7000) * np.exp(-u * rg.uniform(4, 14))) / RATE) * np.exp(-3 * u)
    elif kind == "sirene":
        lfo = np.sin(2 * np.pi * rg.uniform(0.4, 5) * u * d)
        out = _filter(_saw(rg.uniform(400, 1200) * 2 ** (rg.uniform(0.3, 1) * (np.sign(lfo) if rg.random() < 0.3 else lfo)), n, rg), 200, 7000, 2) * np.minimum(np.minimum(u, 1 - u) * 12, 1)
    else:                                               # souffles, craquements, gouttes, cris d'oiseaux
        slow = np.interp(np.arange(n), np.linspace(0, n, int(d * 6) + 2), rg.random(int(d * 6) + 2)) ** 2
        out = _filter(rg.standard_normal(n), rg.uniform(150, 900), rg.uniform(1500, 7000), 1) * slow
        out = out / (np.abs(out).max() + 1e-9)
        for _ in range(int(rg.integers(3, 26))):
            m = int(rg.uniform(0.01, 0.12) * RATE)
            g = np.sin(2 * np.pi * np.cumsum(np.linspace(rg.uniform(500, 5000), rg.uniform(500, 5000), m)) / RATE) * np.hanning(m)
            a = int(rg.integers(0, max(n - m, 1)))
            out[a:a + m] += rg.uniform(0.2, 0.9) * g[:n - a]
        out *= np.minimum(np.minimum(u, 1 - u) * 10, 1)
    return out / (np.abs(out).max() + 1e-9), kind


KICKS = [(0, 4, 8, 12)] * 6 + [(0, 4, 8, 12, 14), (0, 3, 6, 8, 12), (0, 6, 10), (0, 10), (0, 7, 8), (0, 8), (0, 4, 7, 8, 12, 15), ()]
SNARES = [(), (), (), (), (), (), (), (4, 12), (4, 12), (4, 12), (12,), (4, 12, 15), (4, 11, 12), (8,), (2, 6, 10, 14), (7, 12)]
HATS = [(), (2, 6, 10, 14), (2, 6, 10, 14), tuple(range(16)), tuple(range(16)), tuple(range(0, 16, 2)), (2, 3, 6, 7, 10, 11, 14, 15), (0, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15), tuple(range(1, 16, 2))]


def morceau(seed: int, seconds: float = SECONDS):
    """(signal cable, verite) : morceau au hasard. Les percussions NON marquees (toms, blips), l'acid et les nappes sont la pour tromper."""
    rg = np.random.default_rng(50000 + seed)
    hard = rg.random() < 0.55
    bpm = rg.uniform(140, 200) if hard else rg.uniform(96, 182)
    step, n = 60.0 / bpm / 4.0, int(seconds * RATE)
    drums, music, extra = np.zeros(n), np.zeros(n), np.zeros(n)
    truth: dict = {i: [] for i in OUTPUTS}
    kk = [kick_sound(rg, hard)] * 3 + [kick_sound(rg, hard)]
    sn, hc, ho = [snare_sound(rg) for _ in range(2)], [hat_sound(rg, False) for _ in range(3)], hat_sound(rg, True)
    level = {"kick": 1.0, "snare": 10 ** rg.uniform(-1.0, 0.0), "hat": 10 ** rg.uniform(-1.5, -0.2)}
    perc = [(np.sin(2 * np.pi * np.cumsum(rg.uniform(90, 1500) * (1 + 0.6 * np.exp(-np.arange(7200) / 500))) / RATE) * np.exp(-np.arange(7200) / rg.uniform(400, 2500))) for _ in range(2)]
    pats = [(KICKS[rg.integers(len(KICKS))], SNARES[rg.integers(len(SNARES))], HATS[rg.integers(len(HATS))], tuple(np.flatnonzero(rg.random(16) < 0.2)), tuple(np.flatnonzero(rg.random(16) < 0.12))) for _ in range(2)]
    if rg.random() < 0.5:
        pats[1] = pats[0]
    accents, swing, shift = rg.uniform(0.3, 1.0, 16), rg.uniform(0, 0.12) if rg.random() < 0.3 else 0.0, rg.uniform(0, step * 4)
    hole = (rg.uniform(3, 8), rg.uniform(1.5, 5)) if rg.random() < 0.4 else (99.0, 0.0)
    keep = set(rg.choice(["snare", "hat", "rien"], 1).tolist())
    duck = np.ones(n)
    for i in range(int((seconds - 0.3 - shift) / step)):
        q, t = i % 16, shift + (i + (swing if i % 2 else 0.0)) * step
        kp, sp, hp, op, pp = pats[(i // 64) % 2]
        out = hole[0] < t < hole[0] + hole[1]
        if q in kp and not out:
            ba._put(drums, kk[rg.integers(4)] * rg.uniform(0.85, 1), t, RATE)
            truth["kick"].append(t)
            a = int(t * RATE)
            duck[a:a + 9600] = np.minimum(duck[a:a + 9600], np.linspace(0.25, 1, 9600)[:len(duck[a:a + 9600])])
        roll = bool(sp) and rg.random() < 0.02
        if (q in sp or roll) and (not out or "snare" in keep):
            for j in range(2 if roll else 1):
                ba._put(drums, level["snare"] * rg.uniform(0.6, 1) * sn[int(rg.random() < 0.15)], t + j * step / 2, RATE)
                truth["snare"].append(t + j * step / 2)
        if (q in hp or q in op) and (not out or "hat" in keep):
            s = ho if q in op else hc[rg.integers(3) if rg.random() < 0.3 else 0]
            ba._put(drums, level["hat"] * accents[q] * rg.uniform(0.85, 1) * s, t, RATE)
            if accents[q] * level["hat"] > 0.02:
                truth["hat"].append(t)
        if q in pp:
            ba._put(drums, rg.uniform(0.05, 0.4) * perc[rg.integers(2)], t, RATE)
    tt = np.arange(n) / RATE
    if rg.random() < 0.7:                               # basse : contretemps, doubles-croches ou tenue
        f = rg.uniform(40, 70)
        kind = rg.integers(3)
        note = np.arange(int(step * rg.uniform(0.8, 2) * RATE)) / RATE
        ph = np.minimum(note / 0.004, 1) * np.exp(-note / rg.uniform(0.05, 0.2)) * np.tanh(rg.uniform(1, 5) * np.sin(2 * np.pi * f * note))
        if kind == 2:
            music += rg.uniform(0.1, 0.35) * np.tanh(rg.uniform(1, 4) * np.sin(2 * np.pi * f * tt))
        else:
            for i in range(int(seconds / step)):
                if (i % 4 == 2) if kind == 0 else (i % 4 != 0):
                    ba._put(music, rg.uniform(0.25, 0.5) * ph, shift + i * step, RATE)
    if rg.random() < 0.45:                              # acid / lead en notes breves
        root = rg.uniform(90, 400)
        scale = [0, 3, 5, 7, 10, 12]
        hi = rg.uniform(700, 5000)
        lead = np.zeros(n)
        for i in range(int(seconds / step)):
            if rg.random() < 0.6:
                m = int(step * rg.uniform(0.5, 1.4) * RATE)
                s = _saw(root * 2 ** (scale[rg.integers(6)] / 12), m, rg) * np.minimum(np.arange(m) / 100, 1) * np.exp(-np.arange(m) / (0.7 * m))
                ba._put(lead, s, shift + i * step, RATE)
        music += rg.uniform(0.05, 0.3) * np.tanh(2 * _filter(lead, 80, hi, 2))
    if rg.random() < 0.4:                               # nappe
        f = rg.uniform(110, 330)
        music += rg.uniform(0.02, 0.12) * _filter(sum(_saw(f * r, n, rg) for r in (1, 1.005, 1.2, 1.5)), 100, rg.uniform(800, 5000), 2)
    if rg.random() < 0.6:                               # voix
        a = 0.0
        while a < seconds - 1.5:
            a += rg.uniform(0, 4)
            d = min(rg.uniform(1, 5), seconds - a - 0.1)
            if d < 0.8:
                break
            v = voice_sound(rg, d)
            ba._put(extra, 10 ** rg.uniform(-1.1, -0.2) * v, a, RATE)
            truth["voice"].append((a, a + d))
            a += d
    if rg.random() < 0.5:                               # FX
        for _ in range(int(rg.integers(1, 4))):
            s, _kind = fx_sound(rg)
            a = rg.uniform(0, max(seconds - len(s) / RATE, 0.1))
            ba._put(extra, 10 ** rg.uniform(-1.1, -0.2) * s, a, RATE)
            truth["fx"].append((a, min(a + len(s) / RATE, seconds)))
    if rg.random() < 0.5:
        music *= duck
    mix = drums * 10 ** rg.uniform(-0.4, 0.0) + music + extra + 10 ** rg.uniform(-4, -2.6) * rg.standard_normal(n)
    if rg.random() < 0.3:                               # reverberation courte
        k = np.arange(int(0.6 * RATE)) / RATE
        ir = rg.standard_normal(len(k)) * np.exp(-k / rg.uniform(0.05, 0.2))
        size = n + len(ir)
        wet = np.fft.irfft(np.fft.rfft(mix, size) * np.fft.rfft(ir, size), size)[:n]
        mix = mix + rg.uniform(0.05, 0.25) * wet / (np.abs(wet).max() + 1e-9)
    mix = np.tanh(mix * 10 ** rg.uniform(-0.2, 0.7))     # limiteur du master
    truth["voice"], truth["fx"] = ba.merge_zones(truth["voice"]), ba.merge_zones(truth["fx"])
    return (mix * 10 ** rg.uniform(-1.3, 0.0)).astype(np.float32), {k: sorted(v) for k, v in truth.items()}


def degrade(x, version: str, rg):
    """Les versions du banc, avec une piece et un haut-parleur differents a chaque morceau (sinon le reseau apprendrait CETTE piece)."""
    if version == "telephone":
        x = bk._phone(x, RATE, float(rg.uniform(200, 550)), float(rg.uniform(-38, -20)), float(10 ** rg.uniform(-4, -2.7)), int(rg.integers(1 << 30)))
        return ba.degrade(x, RATE, "micro", int(rg.integers(1 << 30))) if rg.random() < 0.5 else x
    return ba.degrade(x, RATE, version, int(rg.integers(1 << 30)))


# --- entree du reseau -----------------------------------------------------------------------------------------------

def features(x) -> np.ndarray:
    """(pas, 27) : log des sous-bandes, rapportees au plus fort niveau des 15 dernieres secondes (causal ; plancher : le souffle seul reste petit)."""
    _m, regs, _p, _a = SpectralBank(RATE).push(x)
    e = np.concatenate([regs[n] for n in REGISTERS], axis=1)
    tot = np.sqrt((e * e).sum(axis=1))
    decay, top, lv = 0.5 ** (H / 15.0), 3e-4, np.empty(len(tot))
    for i, v in enumerate(tot.tolist()):
        top = max(v, top * decay, 3e-4)
        lv[i] = top
    return np.log1p(1000.0 * e / lv[:, None]).astype(np.float32) / 3.0 - 0.7


def make_one(seed: int):
    rg = np.random.default_rng(seed)
    x, truth = morceau(seed)
    return features(degrade(x, ("cable", "cable", "micro", "telephone", "telephone")[seed % 5], rg)).astype(np.float16), truth


def targets(truth: dict, n: int):
    """(cible, poids) par pas et par sortie. Une attaque se repond `LOOK` pas plus tard ; les pas voisins ne comptent pas."""
    y, w = np.zeros((n, 5), np.float32), np.ones((n, 5), np.float32)
    for c, inst in enumerate(EVENTS):
        for t in truth[inst]:
            i = int(round(t / H)) + LOOK[inst]
            w[max(i - 5, 0):i + 7, c] = 0.0
        for t in truth[inst]:
            i = int(round(t / H)) + LOOK[inst]
            y[i:i + 3, c], w[i:i + 3, c] = 1.0, 4.0
    for c, z in ((3, "voice"), (4, "fx")):
        for a, b in truth[z]:
            y[int(a / H):int(b / H), c] = 1.0
            for e in (a, b):                            # bord d'une zone : flou, meme a l'oreille
                w[max(int((e - 0.1) / H), 0):int((e + 0.25) / H), c] = 0.0
    return y, w


# --- modele (torch charge seulement ici) ----------------------------------------------------------------------------

def build():
    import torch
    from torch import nn

    class Causal(nn.Module):
        def __init__(self, a, b, k, d):
            super().__init__()
            self.pad, self.conv = (k - 1) * d, nn.Conv1d(a, b, k, dilation=d)

        def forward(self, x):
            return self.conv(nn.functional.pad(x, (self.pad, 0)))

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.first = Causal(BANDS, CHANNELS, 5, 1)
            self.blocks = nn.ModuleList([Causal(CHANNELS, 2 * CHANNELS, 3, d) for d in DILATIONS])
            self.mix = nn.ModuleList([nn.Conv1d(CHANNELS, CHANNELS, 1) for _ in DILATIONS])
            self.last = nn.Conv1d(CHANNELS, 5, 1)

        def forward(self, x):
            h = torch.relu(self.first(x))
            for b, m in zip(self.blocks, self.mix):
                u, v = b(h).chunk(2, dim=1)
                h = h + m(torch.tanh(u) * torch.sigmoid(v))
            return self.last(torch.relu(h))
    return Net()


def picks(p, inst: str, thr: float) -> list[float]:
    """Instants de decision (causal) : premier pas au-dessus du seuil, puis une periode refractaire et un retour sous le seuil."""
    out, last, armed, gap = [], -10 ** 9, True, REFRACTORY_S[inst] / H
    for i in np.flatnonzero((p > thr) | (np.r_[False, p[:-1] > thr])).tolist():
        if p[i] <= thr:
            armed = True
        elif armed and i - last > gap:
            out.append((i + 1) * H)
            last, armed = i, False
    return out


def smooth(p, tau: float = 0.12):
    """Voix et FX : lissage exponentiel causal."""
    k, v, out = 1 - math.exp(-H / tau), 0.0, np.empty(len(p))
    for i, q in enumerate(p.tolist()):
        v += (q - v) * k
        out[i] = v
    return out


def zone_rates(on, zones, skip: float = 2.0) -> tuple:
    """(secondes de zone reconnues, secondes de zone, secondes prises a tort, secondes hors zone)."""
    m = np.zeros(len(on), bool)
    for a, b in zones:
        m[int(a / H):int(b / H)] = True
    on, m = on[int(skip / H):], m[int(skip / H):]
    return float((on & m).sum() * H), float(m.sum() * H), float((on & ~m).sum() * H), float((~m).sum() * H)


def generer(a) -> None:
    t = time.time()
    with ProcessPoolExecutor(a.processus) as pool:
        got = list(pool.map(make_one, range(a.depuis, a.depuis + a.morceaux), chunksize=8))
    n = min(len(f) for f, _t in got)
    np.save(a.travail / "entree.npy", np.stack([f[:n] for f, _t in got]))
    (a.travail / "verite.json").write_text(json.dumps([t_ for _f, t_ in got]), encoding="utf-8")
    print(f"{len(got)} morceaux de {n} pas en {time.time() - t:.0f} s")


def entrainer(a) -> None:
    import torch
    torch.manual_seed(0)
    torch.set_num_threads(a.processus)
    X = np.load(a.travail / "entree.npy", mmap_mode="r")
    truth = json.loads((a.travail / "verite.json").read_text(encoding="utf-8"))
    n, held = X.shape[1], max(len(X) // 12, 8)
    Y, W = (np.stack(v) for v in zip(*(targets(t, n) for t in truth)))
    net = build()
    if a.reprendre:
        net.load_state_dict(torch.load(a.reprendre))
    print(f"{sum(p.numel() for p in net.parameters())} parametres, {len(X) - held} morceaux, {held} de cote")
    opt = torch.optim.AdamW(net.parameters(), 3e-3, weight_decay=1e-2)
    batch, crop, order = 32, 2048, np.random.default_rng(0)
    steps = a.epoques * (len(X) - held) // batch
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3 if a.reprendre else 4e-3, total_steps=steps)
    share, t0, run = torch.tensor([1.0, 1.0, 1.0, 0.5, 0.5]), time.time(), 0.0
    for k in range(steps):
        pick, at = order.integers(held, len(X), batch), order.integers(0, n - crop, batch)
        x = np.stack([X[i, s:s + crop] for i, s in zip(pick, at)]).astype(np.float32)
        x = x + order.normal(0, 0.12, (batch, 1, BANDS)).astype(np.float32) + order.normal(0, 0.03, x.shape).astype(np.float32)      # autre egalisation, bruit
        y, w = (torch.from_numpy(np.stack([Z[i, s:s + crop] for i, s in zip(pick, at)])) for Z in (Y, W))
        z = net(torch.from_numpy(x).transpose(1, 2)).transpose(1, 2)
        w[:, :200] = 0
        loss = (torch.nn.functional.binary_cross_entropy_with_logits(z, y, reduction="none") * w * share).mean()
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        sched.step()
        run = 0.98 * run + 0.02 * loss.item() if k else loss.item()
        if k % 200 == 199:
            print(f"pas {k + 1}/{steps} perte {run:.4f} ({time.time() - t0:.0f} s)", flush=True)
    torch.save(net.state_dict(), a.travail / "reseau.pt")
    # seuils : choisis sur les morceaux fabriques mis de cote, jamais sur les extraits reels
    net.eval()
    with torch.no_grad():
        P = torch.sigmoid(net(torch.from_numpy(X[:held].astype(np.float32)).transpose(1, 2))).numpy()
    seuils = {}
    for c, inst in enumerate(OUTPUTS):
        best = (-1.0, 0.5)
        for thr in np.arange(0.1, 0.95, 0.05):
            if inst in EVENTS:
                cnt = np.zeros(3)
                for i in range(held):
                    m = ba.score(picks(P[i, c], inst, thr), truth[i][inst], inst, n * H)
                    cnt += (m["tp"], m["fp"], m["fn"])
                f1 = 2 * cnt[0] / max(2 * cnt[0] + cnt[1] + cnt[2], 1)
            else:
                r = np.sum([zone_rates(smooth(P[i, c]) > thr, truth[i][inst]) for i in range(held)], axis=0)
                f1 = r[0] / max(r[1], 1e-9) - r[2] / max(r[3], 1e-9)
            best = max(best, (float(f1), float(thr)))
        seuils[inst] = best[1]
        print(f"synthese de cote, {inst:6s}: {'F1' if inst in EVENTS else 'vu - faux'} {best[0]:.3f} au seuil {best[1]:.2f}")
    (a.travail / "seuils.json").write_text(json.dumps(seuils), encoding="utf-8")


def bootstrap(per: list, value, rounds: int = 2000) -> tuple[float, float]:
    """Intervalle a 90 % en retirant les extraits au sort (un extrait = une unite : ses attaques se ressemblent)."""
    rg = np.random.default_rng(0)
    v = [value(np.sum([per[i] for i in rg.integers(0, len(per), len(per))], axis=0)) for _ in range(rounds)]
    return float(np.percentile(v, 5)), float(np.percentile(v, 95))


def juger(a) -> None:
    import torch
    net = build()
    net.load_state_dict(torch.load(a.travail / "reseau.pt"))
    net.eval()
    seuils = json.loads((a.travail / "seuils.json").read_text(encoding="utf-8"))
    files = [p for p in sorted(Path(a.dossier).glob("*.drums.json")) if ba.read_truth(p)["source"] == "corrige"]
    f1 = lambda c: 2 * c[0] / max(2 * c[0] + c[1] + c[2], 1e-9)          # noqa: E731
    out: dict = {}
    for version in ba.VERSIONS:
        per: dict = {i: [] for i in OUTPUTS}
        late: dict = {i: [] for i in EVENTS}
        for tp in files:
            truth = ba.read_truth(tp)
            x, _r = bk.read_audio(tp.with_name(tp.name[:-len(".drums.json")] + ".wav"))
            f = features(ba.degrade(x, RATE, version))
            with torch.no_grad():
                p = torch.sigmoid(net(torch.from_numpy(f).T[None]))[0].numpy()
            for c, inst in enumerate(EVENTS):
                m = ba.score(picks(p[c], inst, seuils[inst]), truth[inst], inst, len(x) / RATE)
                per[inst].append((m["tp"], m["fp"], m["fn"]))
                late[inst] += m["errors_ms"]
            for c, z in ((3, "voice"), (4, "fx")):
                per[z].append(zone_rates(smooth(p[c]) > seuils[z], truth[z] or []))
        for inst in EVENTS:
            tot, (lo, hi) = np.sum(per[inst], axis=0), bootstrap(per[inst], f1)
            out[f"{version} {inst}"] = [round(f1(c), 3) for c in per[inst]]
            print(f"{version:9s} {inst:6s} F1 {f1(tot):.3f} [{lo:.2f} ; {hi:.2f}] rappel {tot[0] / max(tot[0] + tot[2], 1):.2f} precision {tot[0] / max(tot[0] + tot[1], 1):.2f} "
                  f"retard median {np.median(late[inst]) if late[inst] else 0:.0f} ms | par extrait {out[f'{version} {inst}']}")
        for z in ("voice", "fx"):
            t = np.sum(per[z], axis=0)
            print(f"{version:9s} {z:6s} reconnu {t[0] / max(t[1], 1e-9):.0%} de {t[1]:.0f} s, a tort {t[2] / max(t[3], 1e-9):.0%} de {t[3]:.0f} s")


def exporter(a) -> None:
    import torch
    out = ROOT / "engine" / "drumnet.npz"
    np.savez_compressed(out, **{k: v.numpy().astype(np.float16) for k, v in torch.load(a.travail / "reseau.pt").items()})
    print(f"{out.name} : {out.stat().st_size / 1024:.0f} Ko. Revoir NET_SNARE (seuils.json) et NET_HAT dans engine/drums.py")


def main() -> None:
    ap = argparse.ArgumentParser(description="Etude du reseau de neurones (#502)")
    ap.add_argument("commande", choices=("generer", "entrainer", "juger", "exporter"))
    ap.add_argument("--travail", type=Path, required=True)
    ap.add_argument("--dossier")
    ap.add_argument("--morceaux", type=int, default=3000)
    ap.add_argument("--depuis", type=int, default=0)
    ap.add_argument("--epoques", type=int, default=30)
    ap.add_argument("--reprendre", help="entrainer : poids de depart")
    ap.add_argument("--processus", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    a = ap.parse_args()
    a.travail.mkdir(parents=True, exist_ok=True)
    {"generer": generer, "entrainer": entrainer, "juger": juger, "exporter": exporter}[a.commande](a)


if __name__ == "__main__":
    main()