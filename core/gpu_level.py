"""Budget GPU visible en live (#318) : niveau vert / orange / rouge de la charge, pour le voyant de la barre des scenes et la barre du HUD.

Python pur (stdlib seulement). Le rouge n'est pas calcule ici : c'est l'alerte de `PerfGuard` (engine/render.py, 2 s au-dessus de 90 % du budget avec des images manquees, #530),
passee en `over` ; le voyant ne devient donc jamais rouge avant le message « GPU trop charge ». L'orange (`WARN_AT`) previent en amont, avec une hysterese
a la descente (`WARN_OFF`) pour que la couleur ne clignote pas autour du seuil.
"""
from __future__ import annotations

OK, WARN, OVER = "ok", "warn", "over"
INDEX = {OK: 0, WARN: 1, OVER: 2}          # indice envoye au shader du HUD (u_gpu_level)
WARN_AT = 0.70                             # part du budget a partir de laquelle on passe a l'orange
WARN_OFF = 0.65                            # part du budget sous laquelle l'orange (ou le rouge) retombe au vert


def ratio(avg_ms: float, budget_ms: float) -> float:
    """Temps GPU moyen / budget d'une image (0.0 sans budget)."""
    if budget_ms <= 0:
        return 0.0
    return float(avg_ms) / float(budget_ms)


def level(avg_ms: float, budget_ms: float, over: bool, prev: str | None = None) -> str | None:
    """`OK` / `WARN` / `OVER`, ou None sans mesure (temps ou budget nul). `over` : l'alerte de PerfGuard est levee. `prev` : niveau precedent (hysterese)."""
    if avg_ms <= 0 or budget_ms <= 0:
        return None
    if over:
        return OVER
    r = ratio(avg_ms, budget_ms)
    if r >= WARN_AT or (prev in (WARN, OVER) and r >= WARN_OFF):
        return WARN
    return OK


def label(avg_ms: float, budget_ms: float) -> str:
    """Texte du voyant : `GPU 9 / 17 ms` (entiers), `GPU --` sans mesure."""
    if avg_ms <= 0 or budget_ms <= 0:
        return "GPU --"
    return f"GPU {avg_ms:.0f} / {budget_ms:.0f} ms"
