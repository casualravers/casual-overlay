"""Fenetre glfw : choix du moniteur, plein ecran, curseur.

Extrait tel quel de `audio2wave_gl` (qui re-exporte ces noms). Les dependances facultatives viennent de `engine.deps`.
"""
from __future__ import annotations

import ctypes
import sys

from engine import discret
from engine.deps import glfw


# --- Fenetre glfw ------------------------------------------------------------------

def _addr(monitor) -> int:
    return ctypes.cast(monitor, ctypes.c_void_p).value or 0


def _adapter(monitor) -> str:
    """Nom du peripherique Windows d'un moniteur glfw (`\\\\.\\DISPLAY2`), "" si l'information manque."""
    try:
        name = glfw.get_win32_adapter(monitor)
        return name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name or "")
    except Exception:
        return ""


def _set_icon(handle) -> bool:
    """L'icone de l'appli sur la fenetre de rendu (#465) : le PNG de `asset/` a quatre tailles. Aucun echec si Pillow ou le fichier manquent."""
    try:
        from core import appicon
        from engine.deps import PIL_Image
        path = appicon.icon_path(appicon.PNG_NAME)
        if path is None or PIL_Image is None:
            return False
        with PIL_Image.open(path) as im:
            base = im.convert("RGBA")
        images = [base.resize((n, n), PIL_Image.LANCZOS) for n in appicon.GLFW_SIZES]
        glfw.set_window_icon(handle, len(images), images)
        return True
    except Exception:
        return False


def toplevel_hwnd(widget_id: int) -> int | None:
    """Fenetre de premier niveau (HWND) qui porte le widget Tk `widget_id` (`winfo_id()`), None hors Windows."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        return user32.GetAncestor(ctypes.c_void_p(widget_id), 2) or None          # GA_ROOT
    except Exception:
        return None


def window_monitor_name(hwnd) -> str | None:
    """Nom du peripherique (`\\\\.\\DISPLAY2`) du moniteur qui porte la fenetre `hwnd`, ou None (hors Windows, fenetre inconnue). Passe par
    Windows lui-meme : les coordonnees d'une fenetre Tk ne sont pas celles de glfw des qu'un ecran a une mise a l'echelle differente de 100 %
    (processus non DPI-aware), la comparaison de rectangles se trompait alors d'ecran."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        from ctypes import wintypes

        class MonitorInfoEx(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD), ("szDevice", ctypes.c_wchar * 32)]

        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        hmon = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)                      # MONITOR_DEFAULTTONEAREST
        info = MonitorInfoEx()
        info.cbSize = ctypes.sizeof(MonitorInfoEx)
        if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return info.szDevice or None
    except Exception:
        pass
    return None


def window_rect(hwnd) -> tuple[int, int, int, int] | None:
    """Rectangle (gauche, haut, droite, bas) d'une fenetre Windows, vu par Windows (journal de diagnostic) ; None hors Windows."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        from ctypes import wintypes
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
        return (r.left, r.top, r.right, r.bottom)
    except Exception:
        return None


def is_zoomed(hwnd) -> bool:
    """La fenetre Windows est-elle maximisee ?"""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        return bool(ctypes.windll.user32.IsZoomed(ctypes.c_void_p(hwnd)))
    except Exception:
        return False


def fullscreen_misplaced(where: str | None, gui_name: str | None, monitor_index) -> bool:
    """Le plein ecran est-il tombe, selon WINDOWS, sur le moniteur des reglages alors qu'on ne l'a pas demande (`--monitor`) ? Verifie apres coup :
    quel que soit le calcul qui a choisi le moniteur, ce que Windows affiche fait foi."""
    return monitor_index is None and bool(where) and bool(gui_name) and where == gui_name


def monitor_contains(monitor, point) -> bool:
    """Le moniteur porte-t-il `point` ? `point` = (x, y) du bureau, ou le nom de peripherique d'un moniteur (`window_monitor_name`)."""
    if point is None:
        return False
    if isinstance(point, str):
        return bool(point) and _adapter(monitor) == point
    mx, my = glfw.get_monitor_pos(monitor)
    mode = glfw.get_video_mode(monitor)
    return mx <= point[0] < mx + mode.size.width and my <= point[1] < my + mode.size.height


def pick_monitor(index: int | None, avoid=None):
    """Moniteur cible : --monitor N (index glfw), sinon un moniteur qui n'est PAS celui de la fenetre de reglages (`avoid` =
    un point de cette fenetre), sinon le premier NON principal (l'ordre des moniteurs n'est pas fiable), sinon le principal."""
    monitors = glfw.get_monitors()
    if index is not None:
        if not 0 <= index < len(monitors):
            print(f"--monitor {index} invalide ({len(monitors)} moniteur(s) detecte(s)).", file=sys.stderr)
            sys.exit(2)
        return monitors[index]
    if avoid is not None:
        for m in monitors:
            if not monitor_contains(m, avoid):
                return m
    primary = _addr(glfw.get_primary_monitor())
    for m in monitors:
        if _addr(m) != primary:
            return m
    return monitors[0]


def resolve_fullscreen(requested: bool | None) -> bool:
    """Fenetre par defaut, TOUJOURS : un plein ecran borderless pouvait recouvrir le poste de travail et la GUI (souris
    bloquee). Il faut le demander (--fullscreen, case « Plein ecran », touche F)."""
    return bool(requested)

def windowed_rect(mx: int, my: int, mw: int, mh: int, size: tuple[int, int], shared: bool) -> tuple[int, int, int, int]:
    """(x, y, largeur, hauteur) de la fenetre de projection sur un moniteur : centree, ou dans le coin bas droit si le moniteur
    est aussi celui des reglages (ils restent atteignables). Toujours contenue dans le moniteur."""
    w, h = min(size[0], max(mw - 40, 320)), min(size[1], max(mh - 80, 240))
    if shared:
        x, y = mx + mw - w - 20, my + mh - h - 60
    else:
        x, y = mx + (mw - w) // 2, my + (mh - h) // 2
    return max(x, mx), max(y, my), w, h


def fullscreen_blocked(on_gui_monitor: bool | None, is_primary: bool, monitor_index, requested) -> bool:
    """Un plein ecran demande par la case / un preset est refuse sur l'ecran des reglages (il les recouvrirait) ; position de la
    GUI inconnue (`on_gui_monitor` None) : sur l'ecran principal. `--monitor` ou `--fullscreen` explicites l'emportent."""
    if monitor_index is not None or requested is True:
        return False
    return is_primary if on_gui_monitor is None else on_gui_monitor


def hide_cursor(fullscreen: bool, on_primary: bool) -> bool:
    """Le curseur n'est masque qu'en plein ecran sur un moniteur NON principal (projecteur).
    Sur le moniteur principal, le masquer ferait perdre la souris a l'utilisateur."""
    return fullscreen and not on_primary


class Window:
    def __init__(self, monitor, windowed_size: tuple[int, int], fullscreen: bool, shared: bool = False):
        self.monitor = monitor
        self.shared = shared                  # le moniteur est aussi celui des reglages : la fenetre va dans le coin bas droit
        self.is_primary = _addr(monitor) == _addr(glfw.get_primary_monitor())
        self.mx, self.my = glfw.get_monitor_pos(monitor)
        mode = glfw.get_video_mode(monitor)
        self.mw, self.mh = mode.size.width, mode.size.height
        self.windowed_size = windowed_size
        self.fullscreen = fullscreen
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.AUTO_ICONIFY, False)
        glfw.window_hint(glfw.VISIBLE, False)
        quiet = discret.enabled()                 # verifications (#304) : fenetre transparente, sans focus
        if quiet:
            glfw.window_hint(glfw.FOCUSED, False)
            glfw.window_hint(glfw.FOCUS_ON_SHOW, False)
        glfw.window_hint(glfw.DECORATED, not fullscreen)
        w, h = (self.mw, self.mh) if fullscreen else windowed_size
        self.handle = glfw.create_window(w, h, "casual-overlay GL", None, None)
        if not self.handle:
            print("Impossible de creer la fenetre OpenGL 3.3 (pilote graphique ?).", file=sys.stderr)
            sys.exit(1)
        _set_icon(self.handle)
        self._place()
        glfw.make_context_current(self.handle)
        glfw.swap_interval(1)
        if quiet:
            discret.quiet_hwnd(self.hwnd())
            glfw.set_window_opacity(self.handle, 0.0)
        glfw.show_window(self.handle)

    def hwnd(self) -> int | None:
        """HWND de la fenetre glfw (Windows)."""
        try:
            return glfw.get_win32_window(self.handle) or None
        except Exception:
            return None

    def retarget(self, monitor, avoid=None) -> None:
        """Vise un autre moniteur (le projecteur branche apres le lancement, par exemple)."""
        self.monitor = monitor
        self.shared = monitor_contains(monitor, avoid)
        self.is_primary = _addr(monitor) == _addr(glfw.get_primary_monitor())
        self.mx, self.my = glfw.get_monitor_pos(monitor)
        mode = glfw.get_video_mode(monitor)
        self.mw, self.mh = mode.size.width, mode.size.height

    def _place(self) -> None:
        if self.fullscreen:
            glfw.set_window_attrib(self.handle, glfw.DECORATED, False)
            glfw.set_window_pos(self.handle, self.mx, self.my)
            glfw.set_window_size(self.handle, self.mw, self.mh)
            hidden = hide_cursor(True, self.is_primary)
            glfw.set_input_mode(self.handle, glfw.CURSOR, glfw.CURSOR_HIDDEN if hidden else glfw.CURSOR_NORMAL)
        else:
            w, h = self.windowed_size
            glfw.set_window_attrib(self.handle, glfw.DECORATED, True)
            x, y, w, h = windowed_rect(self.mx, self.my, self.mw, self.mh, (w, h), self.shared)
            glfw.set_window_size(self.handle, w, h)
            glfw.set_window_pos(self.handle, x, y)
            glfw.set_input_mode(self.handle, glfw.CURSOR, glfw.CURSOR_NORMAL)

    def toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen
        self._place()

    def framebuffer_size(self) -> tuple[int, int]:
        w, h = glfw.get_framebuffer_size(self.handle)
        return max(w, 1), max(h, 1)
