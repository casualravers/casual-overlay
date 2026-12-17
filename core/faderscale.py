"""Maths des curseurs « fader » (#403) : bornes, pas, position, affichage de la valeur, molette et clavier.

Python pur (stdlib seulement). Meme semantique que `tk.Scale` : la valeur est bornee, arrondie a la resolution en comptant depuis la borne basse, et la
resolution fixe aussi le nombre de decimales affichees. Le widget (`gui/faderscale.py`) ne fait que dessiner et lire la souris : tout ce qui se calcule est ici,
testable sans Tk. Spec : docs/plans/2026-12-16-curseurs-fader-403-design.md ; fiche : docs/fonctions/gui.md.
"""
from __future__ import annotations

import math

BIG_STEPS = 10                 # Maj + molette, PageUp / PageDown : dix pas d'un coup
MIN_LEN, MAX_LEN = 120, 260    # longueur de la plaque : minimale (celle d'avant) et plafond quand la colonne a de la place (#409)


def _finite(value, fallback: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return fallback
    return v if math.isfinite(v) else fallback


def decimals_of(step: float) -> int:
    """Nombre de decimales affichees pour une resolution : 1 -> 0, 0,1 -> 1, 0,25 -> 2, 0,001 -> 3."""
    text = f"{abs(_finite(step, 1.0)):.6f}".rstrip("0")
    return len(text.split(".")[1]) if "." in text else 0


def snap(value, lo: float, hi: float, step: float) -> float:
    """Valeur bornee a [lo, hi] et arrondie au pas, en comptant depuis `lo` (comme `tk.Scale`). NaN = `lo` ; l'infini est borne ; bornes egales = cette borne."""
    lo, hi = float(lo), float(hi)
    if hi <= lo:
        return lo
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = math.nan
    if math.isnan(v):
        v = lo
    elif math.isinf(v):
        v = hi if v > 0 else lo
    v = min(max(v, lo), hi)
    step = _finite(step, 0.0)
    if step > 0:
        v = lo + math.floor((v - lo) / step + 0.5) * step          # arrondi au plus proche, la moitie vers le haut (comme tk.Scale)
        v = min(max(v, lo), hi)
        v = round(v, decimals_of(step) + 2)             # pas de bruit de flottant : 0,3 et non 0,30000000000000004
    return v


def frac_of(value, lo: float, hi: float) -> float:
    """Position 0..1 d'une valeur entre `lo` et `hi` (bornee ; bornes egales ou valeur illisible = 0)."""
    lo, hi = float(lo), float(hi)
    v = _finite(value, math.nan)
    if hi <= lo or math.isnan(v):
        return 0.0
    return min(max((v - lo) / (hi - lo), 0.0), 1.0)


def value_at(frac: float, lo: float, hi: float, step: float) -> float:
    """Valeur d'une position 0..1, arrondie au pas et bornee."""
    f = min(max(_finite(frac, 0.0), 0.0), 1.0)
    return snap(float(lo) + f * (float(hi) - float(lo)), lo, hi, step)


def digits_for(lo: float, hi: float) -> int:
    """Chiffres d'un entier de la plage (0..100 -> 3, 0..10 -> 2, -40..40 -> 2, 0..3 -> 1) : la largeur a laquelle l'afficheur remplit de zeros."""
    top = max(abs(_finite(lo, 0.0)), abs(_finite(hi, 0.0)))
    return max(len(str(int(round(top)))), 1)


def format_value(value, step: float, digits: int = 3) -> str:
    """Texte de l'afficheur : entier rempli de zeros sur `digits` chiffres (« 062 »), negatif tel quel (« -40 »), sinon les decimales du pas (« 0.35 », « 32.00 »). NaN / infini = zero."""
    v = _finite(value, 0.0)
    dec = decimals_of(step)
    if dec == 0:
        return f"{int(round(v)):0{max(int(digits), 1)}d}" if v >= 0 else f"{int(round(v))}"
    return f"{v:.{dec}f}"


def nudge(value, lo: float, hi: float, step: float, direction: int, big: bool = False) -> float:
    """Valeur apres un cran de molette ou une fleche (`direction` +1 / -1) : un pas, ou BIG_STEPS pas ; bornee."""
    step = _finite(step, 0.0)
    amount = (step if step > 0 else (float(hi) - float(lo)) / 100.0) * (BIG_STEPS if big else 1)
    return snap(_finite(value, float(lo)) + (1 if direction > 0 else -1) * amount, lo, hi, step)


def stretch_length(avail, lo: int = MIN_LEN, hi: int = MAX_LEN) -> int:
    """Longueur de la plaque (px) pour une place allouee `avail` : cette place, bornee a [lo, hi] ; illisible, NaN ou negative = `lo` ; entier rendu (#409)."""
    v = _finite(avail, float(lo))
    return int(min(max(v, float(lo)), float(hi)))


def _rgb(color) -> tuple[int, int, int] | None:
    """(r, g, b) d'une couleur `#rrggbb` ou `#rgb` ; None si illisible."""
    text = str(color).strip().lower()
    if len(text) == 4 and text.startswith("#"):
        text = "#" + "".join(ch * 2 for ch in text[1:])
    if len(text) != 7 or not text.startswith("#"):
        return None
    try:
        return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)
    except ValueError:
        return None


def blend(accent, base, ratio: float) -> str:
    """Teinte d'une couleur sur un fond (pas d'alpha dans un Canvas) : `base` + (`accent` - `base`) x `ratio`, ratio borne a 0..1 (NaN = 0), en `#rrggbb`.
    Une couleur illisible vaut noir pour le fond, et le fond pour l'accent (la teinte disparait au lieu de planter)."""
    b = _rgb(base) or (0, 0, 0)
    a = _rgb(accent) or b
    r = min(max(_finite(ratio, 0.0), 0.0), 1.0)
    return "#%02x%02x%02x" % tuple(int(math.floor(b[i] + (a[i] - b[i]) * r + 0.5)) for i in range(3))
