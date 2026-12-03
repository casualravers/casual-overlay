"""Mode discret des verifications (#304) : les fenetres de test ne passent pas devant ce que fait l'utilisateur et ne lui prennent pas le focus.

Actif seulement quand `CASUAL_DISCRET=1` (pose par `tools/check_gl.py`, jamais par le vrai programme). Une fenetre discrete garde sa taille, sa
position et son contenu (les tests de mise en page la mesurent) mais elle est transparente (opacite 0), rend aussitot le premier plan si elle le prend, n'apparait pas dans la
barre des taches et laisse passer la souris. Windows seulement : ailleurs rien ne change."""

from __future__ import annotations

import os
import sys

ENV = "CASUAL_DISCRET"

GWL_EXSTYLE = -20
# Pas de WS_EX_LAYERED ici : c'est l'opacite 0 (Tk `-alpha`, glfw `set_window_opacity`) qui rend la fenetre « en couches » avec ses attributs ; poser
# le style a la main, sans attributs, empeche la fenetre de se dessiner (un curseur Tk n'appelle plus sa commande : mesure, #304).
WS_EX_TRANSPARENT = 0x00000020       # la souris traverse la fenetre
WS_EX_TOOLWINDOW = 0x00000080        # pas de bouton dans la barre des taches
# Pas de WS_EX_NOACTIVATE non plus : la fenetre n'obtiendrait plus le vrai focus clavier, dont les tests qui simulent une touche (Echap sur la fenetre de
# courbe) ont besoin ; c'est la garde du premier plan qui rend le focus a l'utilisateur.
QUIET_STYLES = WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW

IDLE_PRIORITY_CLASS = 0x00000040     # « Faible » du gestionnaire des taches


def enabled() -> bool:
    return sys.platform == "win32" and os.environ.get(ENV) == "1"


def quiet_styles(style: int) -> int:
    """Style etendu d'une fenetre une fois rendue discrete (fonction pure : les bits de `QUIET_STYLES` en plus, le reste intact)."""
    return int(style) | QUIET_STYLES


def quiet_hwnd(hwnd: int | None) -> None:
    """Rend la fenetre `hwnd` discrete (style etendu). Sans effet hors Windows ou sans identifiant."""
    if sys.platform != "win32" or not hwnd:
        return
    import ctypes
    user32 = ctypes.windll.user32
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, quiet_styles(user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF))


def guard_action(own: bool, fg: int, last_foreign: int, alive: bool) -> tuple[str, int]:
    """Decision de la garde du premier plan, a chaque sondage (fonction pure). `own` : la fenetre au premier plan est a ce processus ; `fg` : son
    identifiant ; `last_foreign` : la derniere fenetre au premier plan qui n'etait pas a nous (0 si inconnue) ; `alive` : `last_foreign` existe encore.
    Rend (action, nouvelle valeur de last_foreign) : « rendre » = redonner le premier plan a `last_foreign`, « noter » = c'est la fenetre de
    l'utilisateur, on s'en souvient, « rien »."""
    if not own:
        return ("noter", fg) if fg else ("rien", last_foreign)
    if last_foreign and alive:
        return "rendre", last_foreign
    return "rien", last_foreign


def start_focus_guard(period: float = 0.005) -> None:
    """Garde du premier plan : Tk remet ses propres styles quand il affiche une fenetre, ce qui la laisse s'activer un instant (le style « jamais
    activee » ne suffit pas). Un fil sonde le premier plan ; si une fenetre de ce processus le prend, il le rend aussitot a la fenetre de
    l'utilisateur. Dure autant que le processus (fil demon)."""
    if sys.platform != "win32":
        return
    import ctypes
    import threading
    import time
    user32 = ctypes.windll.user32
    own_pid = os.getpid()

    def loop() -> None:
        last = 0
        pid = ctypes.c_ulong(0)
        while True:
            fg = user32.GetForegroundWindow()
            user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
            action, last = guard_action(pid.value == own_pid, fg, last, bool(last) and bool(user32.IsWindow(last)))
            if action == "rendre":
                user32.SetForegroundWindow(last)
            time.sleep(period)

    threading.Thread(target=loop, name="garde-premier-plan", daemon=True).start()


def low_priority() -> bool:
    """Passe le processus en priorite faible (les processus lances ensuite en heritent). Vrai si c'est fait."""
    if sys.platform != "win32":
        return False
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    return bool(kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), IDLE_PRIORITY_CLASS))
