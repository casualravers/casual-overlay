"""Bibliotheque de formes de courbe d'automation (#349) : formes d'origine + formes de l'utilisateur.

Python pur (stdlib). Une forme = nom + points 0..1 + reglages du geste (`unit`, `bars`, `period`, `gate`), SANS `enabled` ni `offset` : elle se colle sur
n'importe quel reglage, quelle que soit sa plage, sans l'allumer ni le couper. Fichier `~/.audio2wave/curve_library.json` (absent ou abime =
bibliotheque vide, jamais une exception : un callback Tk qui leve rendrait le bouton muet). Les tests remplacent `LIBRARY_PATH` dans CE module.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from core.automation import POINTS_MAX, POINTS_MIN, clean_gate, curve_points
from core.automod import clean_mod, clean_trigger

LIBRARY_PATH = Path.home() / ".audio2wave" / "curve_library.json"
NAME_MAX = 40


def stairs_points(n: int, steps: int = 4, descending: bool = False) -> list[float]:
    """Escalier (#383) : `n` points qui montent (ou descendent) par `steps` paliers egaux, de 0 a 1 (le dernier palier est a 1).
    Le trace relie les points en ligne droite : une marche est donc raide sur UN intervalle de points, pas verticale. `steps` est ramene a 2..n."""
    n = max(int(n), 2)
    k = min(max(int(steps), 2), n)
    levels = [min(i * k // n, k - 1) / (k - 1) for i in range(n)]
    return [1.0 - v for v in levels] if descending else levels


def pulses_points(n: int, pulses: int = 4, duty: float = 0.5) -> list[float]:
    """Creneaux (#383) : `n` points qui alternent bas (0) / haut (1) par blocs nets, `pulses` creneaux par tour (au plus la moitie des points),
    le haut occupant la part `duty` (0..1) de chaque creneau. Chaque creneau garde toujours un point haut ET un point bas (jamais une ligne plate)."""
    n = max(int(n), 2)
    p = min(max(int(pulses), 1), max(n // 2, 1))
    duty = min(max(float(duty), 0.0), 1.0)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(i * p // n, []).append(i)
    out = [0.0] * n
    for idxs in groups.values():
        m = len(idxs)
        high = min(max(round(duty * m), 1), m - 1) if m >= 2 else 1
        for rank, i in enumerate(idxs):
            out[i] = 1.0 if rank < high else 0.0
    return out


PULSE_FRONT_MAX = 0.01      # un front de creneau (un intervalle entre deux points voisins) dure au plus 1 % du tour


def pulse_point_count(pulses: int, current: int) -> int:
    """Nombre de points qui donne de VRAIS creneaux (#479) : le moteur relie des points regulierement espaces en ligne droite, un front dure donc un
    intervalle ; pour qu'il soit net (<= 1 % du tour) il faut au moins 100 points, et 4 par creneau. Jamais moins que le nombre actuel, jamais plus
    de `POINTS_MAX`. Les points restent tous deplacables un a un."""
    need = max(math.ceil(1.0 / PULSE_FRONT_MAX), 4 * max(int(pulses), 1))
    return min(max(int(current), need), POINTS_MAX)


def normalize_name(name) -> str:
    """Nom rogne, espaces fusionnes, 40 caracteres au plus ; "" s'il est vide."""
    return " ".join(str(name or "").split())[:NAME_MAX].strip()


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def clean_entry(entry) -> dict | None:
    """Entree de bibliotheque valide, ou None : 2..128 points bornes a 0..1 ; `unit`, `bars` (0,25 a 32), `period` (> 0), `gate`, `mod` (modulation audio) et `trigger` (On event) seulement s'ils sont valides."""
    if not isinstance(entry, dict):
        return None
    points = entry.get("points")
    if not isinstance(points, list) or not POINTS_MIN <= len(points) <= POINTS_MAX or not all(_num(p) is not None for p in points):
        return None
    out: dict = {"points": [min(max(float(p), 0.0), 1.0) for p in points]}
    if entry.get("unit") in ("s", "bars"):
        out["unit"] = entry["unit"]
    bars = _num(entry.get("bars"))
    if bars is not None and 0.25 <= bars <= 32.0:
        out["bars"] = bars
    period = _num(entry.get("period"))
    if period is not None and period > 0:
        out["period"] = period
    gate = clean_gate(entry.get("gate"))
    if gate is not None:
        out["gate"] = gate
    mod = clean_mod(entry.get("mod"))
    if mod is not None:
        out["mod"] = mod
    trigger = clean_trigger(entry.get("trigger"))
    if trigger is not None and "gate" not in out:                # un creneau et un declencheur ensemble : le creneau gagne (comme a la fusion des automations)
        out["trigger"] = trigger
    return out


def factory() -> dict[str, dict]:
    """Formes d'origine (non supprimables), construites a la demande."""
    sine = curve_points("sinus")
    return {
        "Rise 8 bars": {"points": curve_points("dents"), "unit": "bars", "bars": 8.0},
        "Hit end of 8": {"points": curve_points("carre"), "unit": "bars", "bars": 8.0, "gate": {"phrase": 8, "last": 2.0}},
        "Pulse per beat": {"points": curve_points("triangle"), "unit": "bars", "bars": 0.25},
        "Slow drift": {"points": sine, "unit": "s", "period": 60.0},
        "Kick flash": {"points": [1.0, 0.8, 0.55, 0.35, 0.2, 0.1, 0.04, 0.0], "unit": "s", "trigger": {"src": "kick", "length": 0.5, "retrigger": False}},
    }


def load() -> dict[str, dict]:
    """Formes de l'utilisateur ; {} si le fichier est absent ou abime (les entrees invalides sont ecartees une a une)."""
    try:
        data = json.loads(Path(LIBRARY_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, dict] = {}
    for name, entry in data.items():
        clean, key = clean_entry(entry), normalize_name(name)
        if clean is not None and key:
            out[key] = clean
    return out


def _write(shapes: dict[str, dict]) -> bool:
    path = Path(LIBRARY_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(shapes, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def save(name, entry) -> str | None:
    """Enregistre une forme ; rend le nom enregistre, ou None (nom vide, nom d'une forme d'origine, entree invalide, disque en echec)."""
    key, clean = normalize_name(name), clean_entry(entry)
    if not key or clean is None or key in factory():
        return None
    shapes = load()
    shapes[key] = clean
    return key if _write(shapes) else None


def delete(name) -> bool:
    """Supprime une forme de l'utilisateur ; False si elle n'existe pas (une forme d'origine ne se supprime jamais)."""
    key = normalize_name(name)
    shapes = load()
    if key not in shapes:
        return False
    del shapes[key]
    return _write(shapes)


def all_shapes() -> dict[str, dict]:
    """Formes d'origine d'abord, puis celles de l'utilisateur (une forme de l'utilisateur ne masque jamais une forme d'origine)."""
    out = factory()
    for name, entry in load().items():
        out.setdefault(name, entry)
    return out
