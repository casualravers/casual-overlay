"""Regle les poids de `engine/drums.py` (kick, snare, hat) sur des sons dont on connait les attaques (#96, #495).

    python tools/regler_detecteurs.py --dossier D:\\banc --valider    # note chaque extrait avec un reglage qui ne l'a PAS vu
    python tools/regler_detecteurs.py --dossier D:\\banc --ecrire     # regle sur tout et ecrit engine/drum_weights.py

Sources : morceaux synthetiques varies (verite exacte), silences, souffles et nappes (rien a trouver), et les extraits annotes d'un dossier hors du
depot (`bench_audio.py`), chacun en cable et en telephone. **Le chiffre qui compte est celui de `--valider`** : mesurer un reglage sur ce qui a servi a
le regler flatte toujours. Deux etages, numpy seul.
"""
from __future__ import annotations

import argparse
import os
import pickle
import pprint
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # un processus par tache : pas de fils de calcul en plus

import numpy as np                      # noqa: E402

import bench_audio as ba                # noqa: E402
import bench_kick as bk                 # noqa: E402
from engine import drums as dr          # noqa: E402
from engine.spectral import SpectralBank      # noqa: E402

RATE = 48000
WEIGHT = {"corrige": 1.0, "automatique": 0.25, "synth": 0.30}
# snare : les marques reelles notent aussi le claquement de certains kicks ; elles pesent peu face aux sons dont on est sur
TRUST = {"kick": 1.0, "snare": 0.2, "hat": 1.0}
LABEL = {"kick": (0.032, 0.05), "snare": (0.032, 0.05), "hat": (0.015, 0.02)}      # sommet du candidat autour de l'attaque vraie
THRESHOLDS = (-1.4, -1.0, -0.6, -0.2, 0.2, 0.6)
HIDDEN, EPOCHS, L2 = 12, 350, 0.003
SPEED = {"vite": 1.07, "lent": 0.93}            # un extrait annote sert aussi a d'autres vitesses : plus de tempos et de hauteurs pour le meme travail
H = 128 / RATE


def piece(seed: int, seconds: float = 16.0):
    """Morceau au hasard : tempo, motifs, sons et mixage tires au sort. Verite des trois instruments."""
    rg = np.random.default_rng(1000 + seed)
    bpm = float(rg.uniform(96, 182))
    step = 60.0 / bpm / 4.0
    out = np.zeros(int(seconds * RATE))
    truth: dict = {"kick": [], "snare": [], "hat": []}
    k = np.arange(int(rg.uniform(0.18, 0.4) * RATE)) / RATE
    body = np.exp(-k / rg.uniform(0.07, 0.2)) * (1 - np.exp(-k / 0.002)) * np.sin(2 * np.pi * np.cumsum(rg.uniform(42, 58) + rg.uniform(60, 220) * np.exp(-k / rg.uniform(0.015, 0.04))) / RATE)
    drive = float(rg.choice([0.0, 2.5, 6.0]))
    kick = 0.7 * (np.tanh(drive * body) / np.tanh(drive) if drive else body)
    kick[:200] += rg.uniform(0.0, 0.25) * rg.standard_normal(200) * np.exp(-np.arange(200) / 48.0)
    q = np.arange(int(0.2 * RATE)) / RATE

    def snare():
        n = rg.standard_normal(len(q))
        s = 0.3 * n * np.exp(-q / dec_s) + body_s * np.sin(2 * np.pi * freq_s * q) * np.exp(-q / 0.05)
        return s if not clap else 0.35 * np.diff(n, prepend=0) * (np.exp(-q / dec_s) + (q > 0.012) * np.exp(-(q - 0.012) / dec_s)) * 0.6

    def hat(v):
        n = np.diff(rg.standard_normal(len(q)), prepend=0)
        return v * gain_h * n * np.exp(-q / dec_h)
    dec_s, body_s, freq_s, clap = rg.uniform(0.025, 0.07), rg.uniform(0.0, 0.35), rg.uniform(160, 240), rg.random() < 0.35
    dec_h, gain_h = rg.uniform(0.006, 0.03), rg.uniform(0.05, 0.16)
    kicks = [(0, 4, 8, 12), (0, 4, 8, 12), (0, 4, 8, 12), (0, 6, 10), (0, 10), (0, 7), (0, 4, 8, 12, 14), ()][int(rg.integers(8))]
    snares = [(), (4, 12), (4, 12), (8,), (4, 12, 15)][int(rg.integers(5))]
    hats = [(), tuple(range(16)), tuple(range(0, 16, 2)), (2, 6, 10, 14), (2, 3, 6, 7, 10, 11, 14, 15)][int(rg.integers(5))]
    if seed >= 40:                                                      # rock, dnb, half-time : la snare tombe SEULE, elle ne doit pas passer pour un kick
        kicks = [(0, 8), (0, 10), (0, 7), (0, 6, 10), (0, 8, 10)][int(rg.integers(5))]
        snares = [(4, 12), (4, 12), (8,)][int(rg.integers(3))]
        clap, body_s, freq_s = clap and seed % 2 == 0, rg.uniform(0.1, 0.4), rg.uniform(160, 240)
    accents = rg.uniform(0.35, 1.0, 16)
    hole = (rg.uniform(5, 9), rg.uniform(10, 13)) if rg.random() < 0.4 else (99.0, 99.0)         # cassure : plus de kick ni de snare
    note = np.arange(int(step * rg.uniform(1.2, 2.5) * RATE)) / RATE
    bass = 0.35 * np.minimum(note / 0.01, 1.0) * np.exp(-note / 0.12) * np.sin(2 * np.pi * rg.uniform(45, 80) * note)
    basses = [(), (2, 6, 10, 14), (2, 3, 6, 7, 10, 11, 14, 15)][int(rg.integers(3))]
    for i in range(int((seconds - 0.4) / step)):
        t, p = i * step, i % 16
        silent = hole[0] < t < hole[1]
        if p in kicks and not silent:
            ba._put(out, kick, t, RATE)
            truth["kick"].append(t)
        if p in snares and not silent:
            ba._put(out, snare(), t, RATE)
            truth["snare"].append(t)
        if p in hats:
            ba._put(out, hat(accents[p]), t, RATE)
            truth["hat"].append(t)
        if p in basses:
            ba._put(out, bass, t, RATE)
    tt = np.arange(len(out)) / RATE
    if rg.random() < 0.4:
        out += rg.uniform(0.05, 0.25) * np.sin(2 * np.pi * rg.uniform(42, 60) * tt)
    if rg.random() < 0.5:                                              # voix / lead : harmoniques qui bougent, syllabes, consonnes
        f0 = 220 * 2 ** (np.cumsum(rg.standard_normal(len(out) // 4800 + 2)) * 0.15 % 1.0)
        f = np.interp(tt, np.arange(len(f0)) * 0.1, f0)
        ph = 2 * np.pi * np.cumsum(f) / RATE
        env = np.clip(np.sin(2 * np.pi * rg.uniform(2, 5) * tt), 0, 1) ** 0.5
        out += 0.08 * env * sum(np.sin(h * ph) / h for h in range(1, 9))
        for t in np.arange(1.0, seconds - 0.5, rg.uniform(0.25, 0.7)):  # sifflante : montee LENTE, ce n'est pas un hat
            n = np.arange(int(0.11 * RATE)) / RATE
            ba._put(out, 0.06 * np.diff(rg.standard_normal(len(n)), prepend=0) * np.sin(np.pi * n / 0.11) ** 2, float(t), RATE)
    out += 10 ** rg.uniform(-4, -2.4) * rg.standard_normal(len(out))
    return (out * 10 ** rg.uniform(-1.0, 0.0)).astype(np.float32), truth


def corpus(folder=None) -> list:
    """[(nom, source, signal ou chemin, verite partielle)]."""
    none: dict = {"kick": [], "snare": [], "hat": []}
    items = [(f"synth {i}", "synth", ("piece", i), None) for i in range(76)]
    items += [(n, "synth", s, t) for n, (s, _r, t) in ba.synthetic_corpus(14.0).items()]
    items += [("kick " + n, "synth", s, {"kick": t}) for n, (s, _r, t) in bk.synthetic_corpus(RATE, 20.0).items()]
    rg = np.random.default_rng(9)
    tt = np.arange(RATE * 20) / RATE
    for i, sig in enumerate((0.05 * rg.standard_normal(len(tt)), 0.3 * rg.standard_normal(len(tt)), 0.003 * rg.standard_normal(len(tt)), 0.0003 * rg.standard_normal(len(tt)),
                             0.0001 * rg.standard_normal(len(tt)), 0.3 * np.sin(2 * np.pi * 60 * tt), 0.2 * np.sin(2 * np.pi * 220 * tt) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.3 * tt)) + 0.003 * rg.standard_normal(len(tt)))):
        items.append((f"rien {i}", "synth", sig.astype(np.float32), none))
    for amp, noise in ((0.5, 0.002), (0.016, 0.00002)):                 # salves arrondies de 100 ms (corpus de check_features)
        ph = tt % 0.5
        env = np.where(ph < 0.1, np.sin(np.pi * ph / 0.1), 0.0)
        items.append((f"salves {amp}", "synth", (amp * env * np.sin(2 * np.pi * 60 * tt) + noise * rg.standard_normal(len(tt))).astype(np.float32), {"kick": [k * 0.5 + 0.015 for k in range(40)], "hat": [], "snare": []}))
    if folder:
        for tp in sorted(Path(folder).glob("*.drums.json")):
            truth = ba.read_truth(tp)
            stem = tp.name[:-len(".drums.json")]
            items.append((stem, truth["source"], str(tp.with_name(stem + ".wav")), {i: truth[i] for i in ba.INSTRUMENTS}))
    return items


def run_one(job: tuple) -> dict:
    """Candidats et indices d'un morceau (tache d'un processus)."""
    name, source, sig, truth, version, names = job
    if isinstance(sig, tuple):
        sig, truth = piece(sig[1])
    elif isinstance(sig, str):
        sig, rate = bk.read_audio(Path(sig))
        if rate != RATE:
            raise ValueError(f"{name} : extrait a {rate} Hz, attendu {RATE}")
    if version in SPEED:
        k = SPEED[version]
        n = int(len(sig) / k)
        sig = np.interp(np.arange(n) * k, np.arange(len(sig)), sig).astype(np.float32)
        truth = {i: None if v is None else [t / k for t in v] for i, v in truth.items()}
    x = ba.degrade(sig, RATE, "cable" if version in SPEED else version)
    bank = SpectralBank(RATE)
    det = dr.DrumDetector(bank.hop / RATE, {i: {} for i in names})
    det.collect = {}
    for a in range(0, len(x), 4096):
        m, regs, _p, _ages = bank.push(x[a:a + 4096])
        if m:
            det.push(regs)
    cand = {i: {"pas": np.array([c[0] for c in v]), "periode": [c[1] for c in v], "x": np.array([c[2] for c in v]), "neuf": [c[3] for c in v]} for i, v in det.collect.items()}
    for i, c in cand.items():
        if truth.get(i) is not None:
            c["y"] = labels(i, c["pas"], truth[i])
    return {"nom": name, "source": source, "version": version, "duree": len(x) / RATE, "verite": truth, "cand": cand}


def labels(inst: str, steps, truth):
    t, tr = (np.asarray(steps) + 1) * H, np.asarray(truth, float)
    if not len(tr):
        return np.zeros(len(t))
    before, after = LABEL[inst]
    d = t[:, None] - tr[None, :]
    return ((d > -before) & (d < after)).any(axis=1).astype(float)


def fit(x, y, w, seed: int = 0) -> dict:
    """Reglage par descente de gradient (Adam) d'un score a 12 combinaisons ; `L2` retient les poids : peu d'extraits reels, il ne faut pas les apprendre par coeur."""
    rg = np.random.default_rng(seed)
    mu, sd = x.mean(axis=0), x.std(axis=0) + 1e-3
    z = ((x - mu) / sd).astype(np.float32)
    n, f = z.shape
    w = (w / w.sum()).astype(np.float32)
    p = [rg.normal(0, 0.3, (HIDDEN, f)).astype(np.float32), np.zeros(HIDDEN, np.float32), rg.normal(0, 0.3, HIDDEN).astype(np.float32), np.float32(-1.0)]
    m1, m2 = [np.zeros_like(q) for q in p], [np.zeros_like(q) for q in p]
    y = y.astype(np.float32)
    for k in range(1, EPOCHS + 1):
        h = np.tanh(z @ p[0].T + p[1])
        out = 1.0 / (1.0 + np.exp(-np.clip(h @ p[2] + p[3], -30, 30)))
        e = w * (out - y)
        dh = (e[:, None] * p[2]) * (1.0 - h * h)
        g = [dh.T @ z + L2 * p[0], dh.sum(axis=0), h.T @ e + L2 * p[2], e.sum()]
        lr = 0.03 if k < 0.7 * EPOCHS else 0.008
        for j in range(4):
            m1[j] = 0.9 * m1[j] + 0.1 * g[j]
            m2[j] = 0.999 * m2[j] + 0.001 * g[j] ** 2
            p[j] = p[j] - lr * (m1[j] / (1 - 0.9 ** k)) / (np.sqrt(m2[j] / (1 - 0.999 ** k)) + 1e-8)
    r = lambda v: np.round(np.asarray(v, float), 4).tolist()          # noqa: E731
    return {"mu": r(mu), "sd": r(sd), "a": r(p[0]), "b": r(p[1]), "c": r(p[2]), "d": round(float(p[3]), 4)}


def scores(net: dict, x):
    n = {k: np.asarray(v) for k, v in net.items()}
    return np.tanh((x - n["mu"]) / n["sd"] @ n["a"].T + n["b"]) @ n["c"] + n["d"]


def second(row: dict, inst: str, net: dict):
    """Indices du second etage, rejoues candidat par candidat avec les fonctions du vrai detecteur."""
    c = row["cand"][inst]
    s1 = 1.0 / (1.0 + np.exp(-np.clip(scores(net, c["x"]), -30, 30)))
    imp, known, out = np.zeros(int(c["pas"][-1]) + 16, np.float32), None, []
    for at, per, x, new, s in zip(c["pas"].tolist(), c["periode"], c["x"].tolist(), c["neuf"], s1.tolist()):
        out.append(dr.second_stage(x, new, s, imp, at, per, known))
        imp[at] = s
        known = dr.learn(known, new, s)
    return np.array(out)


def fires(inst: str, steps, z, thr: float) -> list[float]:
    out, last = [], -10 ** 9
    for s, v in zip(steps.tolist(), z.tolist()):
        if v > thr and s * H >= dr.WARMUP_S and (s - last) * H > dr.REFRACTORY_S[inst]:
            out.append((s + 1 + dr.DELAY[inst]) * H)
            last = s
    return out


def f1_of(counts) -> float:
    tp, fp, fn = counts
    return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0


def add(acc: dict, key, m: dict) -> None:
    c = acc.setdefault(key, [0, 0, 0])
    c[0], c[1], c[2] = c[0] + m["tp"], c[1] + m["fp"], c[2] + m["fn"]


def train(job: tuple) -> tuple:
    """Regle un instrument sans l'extrait `skip` ; rend (instrument, extrait, modele, notes de l'extrait ecarte, totaux synthetiques)."""
    inst, skip, path = job
    rows = [r for r in pickle.loads(Path(path).read_bytes()) if r["verite"].get(inst) is not None and inst in r["cand"]]
    keep = [r for r in rows if r["nom"] != skip]
    y = np.concatenate([r["cand"][inst]["y"] for r in keep])
    w = np.concatenate([np.full(len(r["cand"][inst]["y"]), WEIGHT[r["source"]] * (1.0 if r["source"] == "synth" else TRUST[inst])) for r in keep])
    one = fit(np.concatenate([r["cand"][inst]["x"] for r in keep]), y, w)
    two_x = {id(r): second(r, inst, one) for r in rows}
    two = fit(np.concatenate([two_x[id(r)] for r in keep]), y, w)
    z = {id(r): scores(two, two_x[id(r)]) for r in rows}
    best = (-1.0, 0.0)
    for thr in THRESHOLDS:
        acc: dict = {"reel": [0, 0, 0], "synth": [0, 0, 0]}
        for r in keep:
            add(acc, "synth" if r["source"] == "synth" else "reel", ba.score(fires(inst, r["cand"][inst]["pas"], z[id(r)], thr), r["verite"][inst], inst, r["duree"]))
        best = max(best, (f1_of(acc["synth"]) + (f1_of(acc["reel"]) if sum(acc["reel"]) else 0.0), thr))
    model = {"un": one, "deux": two, "seuil": best[1]}
    held, synth = [], {}
    for r in rows:
        m = ba.score(fires(inst, r["cand"][inst]["pas"], z[id(r)], best[1]), r["verite"][inst], inst, r["duree"])
        if r["nom"] == skip:
            held.append((r["version"], r["source"], m))
        elif r["source"] == "synth":
            add(synth, (r["nom"].split()[0], r["version"]), m)
    return inst, skip, model, held, synth


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Regle les detecteurs de kick, snare et hat")
    ap.add_argument("--dossier")
    ap.add_argument("--instruments", default="kick,snare,hat")
    ap.add_argument("--valider", action="store_true")
    ap.add_argument("--ecrire", action="store_true")
    a = ap.parse_args(argv)
    names = tuple(a.instruments.split(","))
    items = corpus(a.dossier)
    with ProcessPoolExecutor(8) as pool, tempfile.TemporaryDirectory() as td:
        rows = list(pool.map(run_one, [(n, s, x, t, v, names) for n, s, x, t in items for v in (("cable", "telephone") if s == "synth" else ("cable", "telephone", "micro", *SPEED))], chunksize=2))
        path = Path(td) / "candidats.pkl"
        path.write_bytes(pickle.dumps(rows))
        real = [n for n, s, _x, _t in items if s != "synth"] if a.valider else []
        done = list(pool.map(train, [(i, k, str(path)) for k in [None, *real] for i in names]))
    tot: dict = {}
    for inst, skip, _m, held, _s in done:
        for version, source, m in held:
            add(tot, (inst, version, source), m)
            print(f"  {inst:5s} {version:9s} {skip[-28:]:28s} F1 {m['f1']:.2f} rappel {m['rappel']:.2f} precision {m['precision']:.2f} retard {m['erreur_mediane_ms']} ms")
    for key, c in sorted(tot.items()):
        print(f"NON VUS {' '.join(key):28s} F1 {f1_of(c):.3f}")
    model = {}
    for inst, skip, m, _h, synth in done:
        if skip is None:
            model[inst] = m
            print(f"synthetique {inst:5s} (vus au reglage) seuil {m['seuil']} : " + ", ".join(f"{' '.join(k)} {f1_of(c):.2f}" for k, c in sorted(synth.items()) if k[0] in ("synth", "kick", "124", "150", "174", "180")))
    if a.ecrire:
        out = ROOT / "engine" / "drum_weights.py"
        old: dict = {}
        if out.exists():
            space: dict = {}
            exec(out.read_text(encoding="utf-8"), space)          # noqa: S102 (notre propre fichier : on garde les instruments non regles)
            old = {k: v for k, v in space["WEIGHTS"].items() if "un" in v}
        old.update(model)
        body = pprint.pformat(old, width=160, compact=True, sort_dicts=False)
        out.write_text(f'"""Poids de `engine.drums`, ecrits par `tools/regler_detecteurs.py --ecrire`. Ne pas modifier a la main."""\nWEIGHTS = {body}\n', encoding="utf-8")
        print("ecrit", out.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
