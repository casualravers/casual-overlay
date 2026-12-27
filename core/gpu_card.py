"""Carte graphique demandee au lancement (#528) : le choix, son fichier, et la decision selon l'alimentation du PC.

Python pur (stdlib seulement). La carte est fixee au demarrage du programme : start.bat lance ce fichier (`python -I -S core\\gpu_card.py`), qui repond par son
code de sortie (`DEDICATED_CODE` = carte dediee, 0 = comme d'habitude) ; start.bat passe alors par `lanceur\\casual-gpu.exe`. Le choix a son propre fichier,
ecrit au clic : `gl_params.json` n'est ecrit que si on appuie sur Sauver. Tout echec (hors Windows, fichier absent ou abime) rend le choix Auto.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CHOICES = ("auto", "dedicated", "integrated")
LABELS = {"auto": "Auto", "dedicated": "Dedicated", "integrated": "Integrated"}
PATH = Path.home() / ".audio2wave" / "gpu_card.json"
LAUNCHER = "casual-gpu.exe"
DEDICATED_CODE = 10                        # ni 0, ni 1 (erreur Python) : seule cette reponse mene au lanceur
NAME_MAX = 40


def load(path: Path | None = None) -> str:
    try:
        choice = json.loads((path or PATH).read_text(encoding="utf-8"))["choice"]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return "auto"
    return choice if choice in CHOICES else "auto"


def save(choice: str, path: Path | None = None) -> bool:
    if choice not in CHOICES:
        return False
    target = path or PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"choice": choice}), encoding="utf-8")
    except OSError:
        return False
    return True


def _power_status() -> tuple[int, int] | None:
    """(ACLineStatus, BatteryFlag) de Windows : 0 = sur batterie, 1 = secteur, 255 = inconnu ; drapeau 128 = pas de batterie."""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    status = Status()
    return (status.ac, status.flag) if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) else None


def on_battery(reader=_power_status) -> bool | None:
    """Le PC tourne-t-il sur sa batterie ? None = inconnu. `reader` est injectable (tests)."""
    try:
        status = reader()
    except Exception:
        return None
    if status is None:
        return None
    ac, flag = status
    if ac == 1 or (flag != 255 and flag & 128):
        return False
    return True if ac == 0 else None


def wants_dedicated(choice: str, battery: bool | None) -> bool:
    """Auto : dediee sauf sur batterie ; un PC sans batterie, ou dont l'etat est inconnu, compte comme branche."""
    if choice == "integrated":
        return False
    return choice == "dedicated" or battery is not True


def launcher_used(reader=None) -> bool:
    """Ce processus a-t-il ete demarre par le lanceur ? (`sys.executable` ne le dit pas : il reste le python.exe remplace)."""
    try:
        if reader is None:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            ctypes.windll.kernel32.GetModuleFileNameW(None, buf, 1024)
            name = buf.value
        else:
            name = reader()
        return Path(name).name.lower() == LAUNCHER
    except Exception:
        return False


def launch_line(choice: str, battery: bool | None, launcher: bool) -> str:
    """Ligne du journal au demarrage."""
    power = {True: "sur batterie", False: "sur secteur", None: "alimentation inconnue"}[battery]
    return f"Carte graphique : choix {LABELS.get(choice, choice)}, {power}, demarre par " + (f"le lanceur ({LAUNCHER})" if launcher else "python.exe")


def short_name(renderer: str | None) -> str:
    """Nom de carte a afficher : sans le suffixe technique de NVIDIA (`/PCIe/SSE2`), longueur bornee."""
    name = str(renderer or "").split("/PCIe")[0].strip()
    return name[:NAME_MAX] or "--"


if __name__ == "__main__":
    sys.exit(DEDICATED_CODE if wants_dedicated(load(Path(sys.argv[1]) if len(sys.argv) > 1 else None), on_battery()) else 0)
