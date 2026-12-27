"""Projection (fenetre de rendu a la demande, reprise automatique), chargement du logo et boucle de rendu.

Extrait tel quel de `audio2wave_gl` (qui re-exporte ces noms).
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
from core import bgscale, gpu_level as core_gpu, gpu_load as core_load, gpulog, params as core_params, params_schema, sessionlog
from core.automation import AutomationEngine, clear_status, set_fx_link
from core.automod import EventCounters, audio_inputs
from core.barclock import BarClock
from core import phase as core_phase
from core.latency import LeadEstimator, effective_lead_ms
from core.textcycle import TextCycle, text_at, texts_of
from core import macros
from core.controls import panic, strobe_press, strobe_release
from core.params import FX_NAMES, load_params, save_params
from engine import live_link
from engine.preview import PREVIEW_WIDTH, write_preview
from engine.recorder import RecordingControl
from engine.render import PerfGuard, Renderer, ShaderError, load_logo, render_text
from engine.deps import PIL_Image, glfw, moderngl
from engine.session import Session
from engine.spout import SpoutControl
from engine.variants import Compiler
from engine.video import HEX_DIGITS, BgVideoManager, LogoVideo
from engine.window import (Window, fullscreen_blocked, fullscreen_misplaced, is_zoomed, monitor_contains, pick_monitor, resolve_fullscreen, window_monitor_name,
                           window_rect)
from pathlib import Path


class Projection:
    """Fenetre de rendu (fil GL) ouverte et fermee a la demande, pour la GUI : `start()` / `stop()` autant de fois qu'on veut,
    la GUI, l'audio et le producteur ne sont pas touches. Par defaut elle s'ouvre EN FENETRE (sur un autre ecran que
    les reglages s'il y en a un) ; le plein ecran se demande (--fullscreen, case, touche F).
    `target` s'injecte pour les tests."""

    def __init__(self, s: Session, target=None):
        self.s = s
        self._target = target
        self.thread: threading.Thread | None = None

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> str:
        """Ouvre la projection. Rend le message a afficher."""
        s = self.s
        if self.running():
            return "La projection est deja ouverte"
        a = s.args
        try:
            s.gui_point = s.gui_point_fn() if s.gui_point_fn else None      # appele depuis le fil de la GUI
        except Exception:
            s.gui_point = None
        a.fullscreen = resolve_fullscreen(getattr(a, "fullscreen_request", None))
        s.proj_stop.clear()
        while True:                                     # commandes envoyees pendant que la projection etait fermee : perimees
            try:
                s.commands.get_nowait()
            except queue.Empty:
                break
        while True:                                     # doodles arrives projection fermee : perimes aussi (seuls les nouveaux s'affichent)
            try:
                s.doodle_queue.get_nowait()
            except queue.Empty:
                break
        self.thread = threading.Thread(target=self._run, name="gl", daemon=True)
        self.thread.start()
        if a.fullscreen:
            return "Projection ouverte en plein ecran"
        return "Projection ouverte en fenetre (F ou la case Plein ecran pour le plein ecran)"

    MAX_RESTARTS = 3                                      # reprises automatiques tolerees...
    RESTART_WINDOW_S = 120.0                              # ...sur cette fenetre (au-dela : on s'arrete, il y a un vrai probleme)
    RESTART_DELAY_S = 1.0

    def _run(self) -> None:
        """Fil de la projection. Si la fenetre meurt sur une erreur (pas une fermeture voulue : Echap, bouton, arret de la GUI), elle
        est relancee toute seule avec les reglages et la scene du moment (ils vivent dans `s.params`, pas dans la fenetre)."""
        starts: list[float] = []
        while True:
            try:
                sessionlog.event("Projection : fenetre ouverte")
                (self._target or gl_main)(self.s)
                sessionlog.event("Projection : fenetre fermee")
                return
            except SystemExit as exc:                    # gl_main quitte par sys.exit : la GUI continue
                self.s.status["msg"] = "Projection impossible (voir la console)" if exc.code else self.s.status.get("msg", "")
                sessionlog.event(f"Projection : arret (code {exc.code})")
                return
            except Exception as exc:
                sessionlog.error("Projection : la fenetre GL est morte", exc)
                print(f"Projection arretee: {exc}", file=sys.stderr)
                now = time.monotonic()
                starts = [t for t in starts if now - t < self.RESTART_WINDOW_S] + [now]
                if self.s.proj_stop.is_set() or self.s.stop_event.is_set() or len(starts) > self.MAX_RESTARTS:
                    self.s.status["msg"] = f"Projection arretee: {exc}" + (
                        " (trop de reprises : bouton Demarrer pour reessayer)" if len(starts) > self.MAX_RESTARTS else "")
                    return
                self.s.status["msg"] = f"Projection relancee apres une erreur ({exc})"
                sessionlog.event(f"Projection : reprise automatique {len(starts)}/{self.MAX_RESTARTS}")
                time.sleep(self.RESTART_DELAY_S)
                if self.s.proj_stop.is_set() or self.s.stop_event.is_set():
                    return

    def stop(self, wait: float = 0.0) -> None:
        """Ferme la projection (attend au plus `wait` secondes)."""
        self.s.proj_stop.set()
        if wait and self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(wait)


def logo_signature(params: dict) -> tuple:
    """Ce qui determine la texture du logo: si ca change, il faut la regenerer. Les autres
    reglages (position, taille, opacite, effets...) sont relus a chaque image, sans regeneration."""
    if params.get("logo_source") == "text":
        return ("text", text_at(params.get("text_content", ""), params.get("logo_texts", ""), params.get("text_idx", 0)), params.get("text_font", "auto"),
                params.get("text_color", "#ffffff"), params.get("text_align", "center"))
    if params.get("logo_source") == "video":
        key = str(params.get("logo_key", "")).strip().lstrip("#").lower()
        key = key if len(key) == 6 and all(c in HEX_DIGITS for c in key) else ""
        return ("video", params.get("logo_video", ""), key)
    return ("image", params.get("logo_path", ""))


def apply_logo_request(s: Session, renderer: Renderer) -> None:
    """(Re)genere la texture du logo si ce qui la determine a change (fil GL): image PNG, texte
    tape a la main rendu par Pillow, ou video animee (ffmpeg en boucle)."""
    if renderer.logo_video is not None:
        err = renderer.logo_video.error()
        if err:                                   # ffmpeg mort sans image (codec absent, fichier corrompu)
            s.status["logo"] = f"Video illisible: {err}"
            print(s.status["logo"], file=sys.stderr)
            renderer.set_logo(None, "")
    signature = logo_signature(s.params)
    if signature == renderer.logo_requested:
        return
    renderer.logo_requested = signature
    if signature[0] == "video":
        want = signature[1]
        if not want:
            renderer.set_logo(None, "")
            s.status["logo"] = "Aucune video"
            return
        if not Path(want).is_file():
            s.status["logo"] = f"Video introuvable: {want}"
            print(s.status["logo"], file=sys.stderr)
            return
        try:
            video = LogoVideo(want, signature[2])
        except Exception as exc:
            s.status["logo"] = f"Video illisible ({Path(want).name}): {exc}"
            print(s.status["logo"], file=sys.stderr)
            return
        renderer.set_logo_video(video, want)
        s.status["logo"] = f"Video: {Path(want).name}"
        return
    if signature[0] == "text":
        try:
            rgba = render_text(signature[1], signature[2], signature[3], signature[4])
        except Exception as exc:
            s.status["logo"] = f"Texte illisible: {exc}"
            print(s.status["logo"], file=sys.stderr)
            return
        renderer.set_logo(rgba, "", "text")
        first = signature[1].strip().splitlines()[0] if signature[1].strip() else ""
        s.status["logo"] = f"Texte: {first[:24]}" if rgba is not None else "Texte vide"
        return
    want = signature[1]
    if not want or want.lower() == "none":
        renderer.set_logo(None, "")
        s.status["logo"] = "Aucun logo"
        return
    path = Path(want)
    if not path.is_file():
        s.status["logo"] = f"Logo introuvable: {want}"
        print(s.status["logo"], file=sys.stderr)
        return
    try:
        renderer.set_logo(load_logo(path), want, "image")
        s.status["logo"] = f"Logo: {path.name}"
    except Exception as exc:
        s.status["logo"] = f"Logo illisible ({path.name}): {exc}"
        print(s.status["logo"], file=sys.stderr)


_GL_SLOT = threading.Lock()          # une seule fenetre de projection a la fois, quel que soit le chemin qui l'ouvre


def gl_main(s: Session) -> None:
    """Un seul `_gl_main` en marche : un second appel (demarrage pendant la fermeture du premier, double declenchement)
    attend la fin de l'ancien au plus 3 s, puis renonce plutot que d'ouvrir une deuxieme fenetre par-dessus la GUI."""
    if not _GL_SLOT.acquire(timeout=3.0):
        s.status["msg"] = "La projection est deja ouverte"
        return
    try:
        _gl_main(s)
    finally:
        _GL_SLOT.release()


def _gl_main(s: Session) -> None:
    """Fenetre GL + boucle de rendu. Tous les appels glfw partent de CE fil (init, creation,
    evenements, destruction): avec --gui il tourne a cote de tkinter, qui garde le fil principal."""
    args = s.args
    window = None
    try:
        if not glfw.init():
            print("Initialisation de glfw impossible.", file=sys.stderr)
            sys.exit(1)
        avoid = window_monitor_name(getattr(s, "gui_hwnd", None)) or getattr(s, "gui_point", None)
        monitor = pick_monitor(args.monitor, avoid)
        window = Window(monitor, s.win_size, args.fullscreen, shared=monitor_contains(monitor, avoid))
        sessionlog.event(f"Projection : moniteur en ({window.mx},{window.my}) {window.mw}x{window.mh} ; reglages sur {avoid} ; "
                         f"{len(glfw.get_monitors())} moniteur(s) : {[tuple(glfw.get_monitor_pos(m)) for m in glfw.get_monitors()]}")
        ctx = moderngl.create_context()
        sessionlog.event(gpulog.gpu_line(str(ctx.info.get("GL_RENDERER", "?")), str(ctx.info.get("GL_VENDOR", ""))))
        s.status["gpu_name"] = str(ctx.info.get("GL_RENDERER", ""))              # affichee par l'onglet Display (#528) ; gardee apres la fermeture
        mode = glfw.get_video_mode(monitor)
        wx, wy = glfw.get_window_pos(window.handle)
        ww, wh = glfw.get_window_size(window.handle)
        print(f"OpenGL: {ctx.info['GL_RENDERER']} | moniteur en ({window.mx},{window.my}) "
              f"{window.mw}x{window.mh} @ {mode.refresh_rate} Hz | fenetre en ({wx},{wy}) {ww}x{wh} | "
              f"rendu ffmpeg {s.render_size[0]}x{s.render_size[1]}")
        renderer = Renderer(ctx, s.render_size, None, "")
        renderer.logo_requested = None          # force le chargement du logo demande a la 1re image
        renderer.hud = args.hud
        renderer.brain = getattr(s, "brain", None)          # visualizer du cerveau (#192) : eclairs, effets et sante publies par le rendu
        s.renderer, s.window = renderer, window
        if not os.environ.get("CASUAL_NO_VARIANTS"):        # (#522) shaders sans les effets coupes, compiles a cote ; en cas de refus : programmes complets
            try:
                renderer.set_compiler(Compiler())
            except Exception as exc:
                sessionlog.event(f"Projection : shaders complets ({exc})")
        loop(s, window, ctx, renderer)
    finally:
        if s.recording is not None:
            try:
                s.recording.close()                      # enregistrement en cours : arret propre et assemblage du MP4 (le contexte GL existe encore)
            except Exception as exc:
                sessionlog.event(f"Enregistrement : erreur a la fermeture : {exc}")
            s.recording = None
        if s.spout is not None:
            try:
                s.spout.close()                          # libere l'expediteur et la cible hors ecran (le contexte GL existe encore)
            except Exception as exc:
                sessionlog.event(f"Sortie Spout : erreur a la fermeture : {exc}")
            s.spout = None
        s.status.pop("bg_scale", None)
        s.status.pop("gpu_level", None)                  # budget GPU visible (#318) : plus de projection, le voyant redevient gris
        clear_status(s.status)                           # curseur de lecture des courbes (#349) : plus de projection, plus de phase
        if s.renderer is not None:
            s.renderer.gpu_level = None
        if getattr(s, "bgvideo", None) is not None:
            s.bgvideo.stop()
        for src in (s.pysrc, s.live_src):
            if getattr(src, "native", False):
                src.release_gl()                      # les ressources GL d'un mode se liberent dans le fil GL
        if s.renderer is not None:
            if s.renderer.compiler is not None:
                s.renderer.compiler.close()
            s.renderer.release_logo_video()
        s.renderer = None
        if window is not None:
            glfw.destroy_window(window.handle)
        glfw.terminate()
        if getattr(args, "gui", False):
            s.status["msg"] = "Projection fermee"          # la GUI reste ouverte (bouton pour la rouvrir)
            s.status["fps"] = 0.0
        else:
            s.finished_event.set()


def loop(s: Session, window: Window, ctx, renderer: Renderer) -> None:
    args, params, reader = s.args, s.params, s.reader
    analyzer = s.audio.analyzer
    handle = window.handle
    quit_flag = {"v": False}
    automation = AutomationEngine()
    bar_clock = BarClock()                      # horloge musicale des automations en mesures (#266) : grille « Temps 1 » > BPM > dernier BPM
    macro_layer = macros.Macros(int(time.time()))      # macros d'ambiance (#86) : une promenade de chaos differente a chaque projection
    counters = EventCounters()                  # evenements audio des automations (#349) : kick, caisse claire, drop, montee (compteurs monotones)

    def status_line() -> str:
        on = "".join(str(int(v)) for v in params["fx_on"])
        return (f"intensite {params['master']:.1f} | sensibilite kick {params['sensitivity']:.2f} | "
                f"effets {on} ({'/'.join(FX_NAMES)})"
                + ("" if params["fx_link"] >= 0.5 else
                   f" | logo {''.join(str(int(v)) for v in params['fxl_on'])} (separes du fond)"))

    def gui_pt():
        """Ou est la fenetre de reglages : son moniteur relu maintenant (elle a pu etre deplacee depuis l'ouverture), sinon la valeur du lancement."""
        name = window_monitor_name(getattr(s, "gui_hwnd", None))
        return name or getattr(s, "gui_point", None)

    fs_watch = {"t0": None, "logged": False, "fixes": 0}

    def watch_fullscreen(now: float) -> None:
        """Apres une ouverture en plein ecran, pendant 3 s : relit ce que WINDOWS dit (moniteur de la fenetre de rendu et de celle des reglages) ; si le
        plein ecran a atterri sur l'ecran des reglages alors qu'un autre existe, il est renvoye sur l'autre. Une trace est ecrite dans le journal."""
        t0 = fs_watch["t0"]
        if t0 is None:
            return
        if not window.fullscreen or now - t0 > 3.0:
            fs_watch["t0"] = None
            return
        if now - t0 < 0.3:
            return
        gl_hwnd, gui_hwnd = window.hwnd(), getattr(s, "gui_hwnd", None)
        where, gui = window_monitor_name(gl_hwnd), window_monitor_name(gui_hwnd)
        if not fs_watch["logged"]:
            fs_watch["logged"] = True
            sessionlog.event(f"Plein ecran verifie : fenetre de rendu {window_rect(gl_hwnd)} sur {where} ; reglages {window_rect(gui_hwnd)} sur {gui} "
                             f"(maximisee : {is_zoomed(gui_hwnd)})")
        if fullscreen_misplaced(where, gui, args.monitor) and fs_watch["fixes"] < 3:
            others = [m for m in glfw.get_monitors() if not monitor_contains(m, gui)]
            if others:
                fs_watch["fixes"] += 1
                window.retarget(others[0], gui)
                window._place()
                fs_watch["t0"], fs_watch["logged"] = now, False
                sessionlog.event(f"Plein ecran corrige : il etait sur l'ecran des reglages ({gui}), renvoye sur le moniteur en ({window.mx},{window.my})")

    recording = s.recording = RecordingControl(s, ctx, renderer)        # enregistrement video + audio (touche E, bouton de la GUI)
    spout = s.spout = SpoutControl(s, ctx, renderer)                    # sortie Spout (#316) : l'image de la projection partagee avec MadMapper

    def act(name: str) -> None:
        """Actions communes aux touches et aux commandes de la GUI (executees dans ce fil)."""
        if name == "quit":
            quit_flag["v"] = True
        elif name == "rec":
            recording.toggle(params)
        elif name == "rec_start":
            recording.start(params)
        elif name == "rec_stop":
            recording.stop()
        elif name == "fullscreen":
            if not window.fullscreen:
                window.retarget(pick_monitor(args.monitor, gui_pt()), gui_pt())     # un projecteur branche depuis le lancement est pris en compte
            window.toggle_fullscreen()
            fs_watch.update(t0=time.monotonic() if window.fullscreen else None, logged=False, fixes=0)
            sessionlog.event(f"Plein ecran (touche / bascule) : {'ouvert' if window.fullscreen else 'ferme'} sur le moniteur en ({window.mx},{window.my}) {window.mw}x{window.mh} ; reglages sur {gui_pt()}")
        elif name.startswith("fullscreen="):      # etat explicite (case « Plein ecran » de la GUI, preset qui la coche)
            want = name.endswith("1")
            if want and not window.fullscreen:
                window.retarget(pick_monitor(args.monitor, gui_pt()), gui_pt())
                # seul l'ecran des reglages est interdit (un plein ecran le recouvrirait) ; point inconnu : l'ecran principal
                on_gui = monitor_contains(window.monitor, gui_pt()) if gui_pt() is not None else None
                if fullscreen_blocked(on_gui, window.is_primary, args.monitor, getattr(args, "fullscreen_request", None)):
                    s.status["msg"] = "Plein ecran refuse sur l'ecran des reglages : projette sur un autre ecran (ou --fullscreen)"
                    print(s.status["msg"], file=sys.stderr)
                    sessionlog.event(f"Plein ecran refuse : moniteur vise en ({window.mx},{window.my}) {window.mw}x{window.mh} = celui des reglages ({gui_pt()})")
                    return
            if window.fullscreen != want:
                window.toggle_fullscreen()
                fs_watch.update(t0=time.monotonic() if window.fullscreen else None, logged=False, fixes=0)
                sessionlog.event(f"Plein ecran {'ouvert' if window.fullscreen else 'ferme'} sur le moniteur en ({window.mx},{window.my}) {window.mw}x{window.mh} ; reglages sur {gui_pt()} ; "
                                 f"{len(glfw.get_monitors())} moniteur(s) : {[tuple(glfw.get_monitor_pos(m)) for m in glfw.get_monitors()]}")
        elif name == "hud":
            renderer.hud = not renderer.hud
        elif name == "bg":
            modes = ["live", "pattern"] + (["video"] if params.get("bg_video") else [])     # video seulement si un fichier est choisi
            params["bg_mode"] = modes[(modes.index(params["bg_mode"]) + 1) % len(modes)] if params["bg_mode"] in modes else "live"
            print(f"fond: {params['bg_mode']}")
        elif name == "auto":
            params["auto_master"] = 0.0 if params["auto_master"] >= 0.5 else 1.0
            print(f"automations: {'actives' if params['auto_master'] >= 0.5 else 'figees'}")
        elif name == "reload":
            try:
                renderer.reload_shaders()
                # ne pas ecraser ce que la GUI vient de regler (ni l'etat des automations qu'elle edite)
                keep = {*params_schema.RELOAD_KEEP_KEYS, "_automation"}
                params.update({k: v for k, v in load_params().items() if k not in keep})
                print("Shaders et reglages recharges.")
                s.status["msg"] = "Shaders recharges"
            except ShaderError as exc:
                print(f"Erreur de shader (ancien programme conserve):\n{exc}", file=sys.stderr)
                s.status["msg"] = "Erreur de shader (voir la console), ancien programme conserve"
        elif name == "save":
            save_params(params)
            print(f"Reglages sauves dans {core_params.PARAMS_PATH}")
            s.status["msg"] = f"Reglages sauves ({core_params.PARAMS_PATH.name})"
        elif name == "holo":
            params["holo_on"] = 0.0 if float(params["holo_on"]) >= 0.5 else 1.0
            print(f"halo holographique: {'on' if params['holo_on'] >= 0.5 else 'off'}")
        elif name == "melt":
            params["melt_on"] = 0.0 if float(params["melt_on"]) >= 0.5 else 1.0
            print(f"fonte acide du logo: {'on' if params['melt_on'] >= 0.5 else 'off'}")
        elif name == "cell":
            params["cell_on"] = 0.0 if float(params["cell_on"]) >= 0.5 else 1.0
            print(f"cellules du logo: {'on' if params['cell_on'] >= 0.5 else 'off'}")
        elif name == "flash":
            renderer.flash_t = time.monotonic()           # transition du VJ (demandee par la GUI)
        elif name == "scene_change":
            renderer.start_transition(str(params.get("trans_kind", "fade")))      # fondu / zoom depuis l'image d'avant (si trans_time > 0)
        elif name == "panic":
            changed = panic(params)                        # tout de suite, dans ce fil : pas d'attente de la GUI
            sessionlog.event("PANIQUE : " + (", ".join(changed) if changed else "rien a couper"))
            s.status["msg"] = "PANIQUE : effets, strobe et montee coupes"
            renderer.flash_t = time.monotonic()
            if args.gui:
                s.scene_requests.put("panic")              # la GUI met le VJ en pause et remet les curseurs a jour
        elif name in ("vj", "vjnext", "lock", "back", "tap", "one", "help"):
            if args.gui:
                s.scene_requests.put(name)                # Espace / fleche droite : la GUI pilote le VJ
            else:
                print("VJ: disponible avec --gui seulement", file=sys.stderr)
        elif name.startswith("scene") and name[5:].isdigit():
            if args.gui:
                s.scene_requests.put(int(name[5:]))       # la GUI (fil principal) applique la scene
            else:
                print("Scenes: disponibles avec --gui seulement", file=sys.stderr)
        elif name == "link":
            set_fx_link(params, float(params["fx_link"]) < 0.5)
            print(f"effets fond/logo: {'lies' if params['fx_link'] >= 0.5 else 'separes'}")
        elif name.startswith("fxl") and name[3:].isdigit():
            if float(params["fx_link"]) >= 0.5:      # toucher a la couche du logo la delie (reglages copies)
                set_fx_link(params, False)
            i = int(name[3:])
            params["fxl_on"][i] = 0 if params["fxl_on"][i] else 1
            print(f"effet {FX_NAMES[i]} (logo): {'on' if params['fxl_on'][i] else 'off'}")
        elif name.startswith("fx") and name[2:].isdigit():
            i = int(name[2:])
            params["fx_on"][i] = 0 if params["fx_on"][i] else 1
            print(f"effet {FX_NAMES[i]}: {'on' if params['fx_on'][i] else 'off'}")
        elif name == "master+":
            params["master"] = min(params["master"] + 0.1, 2.0)
            print(status_line())
        elif name == "master-":
            params["master"] = max(params["master"] - 0.1, 0.0)
            print(status_line())
        elif name == "sens+":
            params["sensitivity"] = min(params["sensitivity"] * 1.15, 4.0)
            print(status_line())
        elif name == "sens-":
            params["sensitivity"] = max(params["sensitivity"] / 1.15, 0.25)
            print(status_line())

    key_actions = {glfw.KEY_ESCAPE: "quit", glfw.KEY_F: "fullscreen", glfw.KEY_H: "hud", glfw.KEY_B: "bg", glfw.KEY_T: "auto",
                   glfw.KEY_R: "reload", glfw.KEY_P: "save",
                   glfw.KEY_EQUAL: "master+", glfw.KEY_KP_ADD: "master+", glfw.KEY_PAGE_UP: "master+",
                   glfw.KEY_MINUS: "master-", glfw.KEY_KP_SUBTRACT: "master-", glfw.KEY_PAGE_DOWN: "master-",
                   glfw.KEY_UP: "sens+", glfw.KEY_DOWN: "sens-"}
    for i, k in enumerate((glfw.KEY_1, glfw.KEY_2, glfw.KEY_3, glfw.KEY_4, glfw.KEY_5)):
        key_actions[k] = f"fx{i}"
    for i, k in enumerate((glfw.KEY_KP_1, glfw.KEY_KP_2, glfw.KEY_KP_3, glfw.KEY_KP_4, glfw.KEY_KP_5)):
        key_actions[k] = f"fx{i}"
    repeatable = {"master+", "master-", "sens+", "sens-"}

    key_actions[glfw.KEY_L] = "link"
    key_actions[glfw.KEY_C] = "holo"
    key_actions[glfw.KEY_M] = "melt"
    key_actions[glfw.KEY_V] = "cell"
    key_actions[glfw.KEY_BACKSPACE] = "back"     # scene precedente (la GUI la gere : voir poll_scene_requests)
    key_actions[glfw.KEY_K] = "lock"             # verrou de scene (la GUI le gere : voir poll_scene_requests)
    key_actions[glfw.KEY_S] = "strobe"          # strobe : maintenu (manuel) ou arme / desarme (kick, cadence)
    key_actions[glfw.KEY_SPACE] = "vj"           # VJ : lecture / pause
    key_actions[glfw.KEY_X] = "panic"            # PANIQUE : coupe effets, strobe, montee... et rend une image propre
    key_actions[glfw.KEY_PERIOD] = "tap"         # tap tempo (la GUI le gere)
    key_actions[glfw.KEY_COMMA] = "one"          # « Temps 1 » : ancre la grille du temps (la GUI le gere)
    key_actions[glfw.KEY_SLASH] = "help"         # aide des raccourcis (la GUI l'affiche)
    key_actions[glfw.KEY_E] = "rec"              # enregistrement video + audio : demarre / arrete
    key_actions[glfw.KEY_RIGHT] = "vjnext"       # VJ : scene suivante
    for n in range(9):
        key_actions[getattr(glfw, f"KEY_F{n + 1}")] = f"scene{n}"       # F1..F9 : scenes

    def on_key(win, key, scancode, action, mods):
        name = key_actions.get(key)
        if name and mods & glfw.MOD_SHIFT and name in ("fx0", "fx1", "fx2", "fx3"):
            name = "fxl" + name[2:]              # Maj + 1..4: meme effet sur la couche du logo
        if name == "strobe":
            if action == glfw.PRESS:
                strobe_press(params)
            elif action == glfw.RELEASE:
                strobe_release(params)
        elif name and (action == glfw.PRESS or (action == glfw.REPEAT and name in repeatable)):
            act(name)

    glfw.set_key_callback(handle, on_key)
    print("Echap quitte | F plein ecran | H barres debug | B fond live/motif | T automations | 1-5 effets (Maj+1-4: "
          "logo) | L lier fond/logo | C halo holographique | +/- intensite | haut/bas sensibilite kick | R recharge shaders | P sauve reglages | F1-F9 scenes | Espace VJ | -> scene suivante | X PANIQUE | . tap tempo | E enregistrer | / aide (avec --gui)")
    print(status_line())

    last_native = None
    native_warned = False
    bgvideo = s.bgvideo = BgVideoManager(s.render_size, s.status)     # fond "video" : decodage lance / arrete selon les reglages
    query = ctx.query(time=True)      # une image sur 8 (toutes avec --stats) : le garde-fou de charge et les mesures
    guard = PerfGuard(glfw.get_video_mode(window.monitor).refresh_rate or 60)
    renderer.perf = guard                  # jauge GPU du cerveau (#192), lue par le rendu
    gpu_log = gpulog.GpuLog(guard.budget_ms)
    bg_scaler = bgscale.BackgroundScale()  # resolution du fond genere (#523)

    def scale_background(over: bool = False) -> bool:
        """Resolution du fond pour les images suivantes ; True si elle vient de changer (note au journal, et le garde-fou recommence ses 2 s)."""
        generated = params.get("bg_mode") == "pattern"
        frozen = recording.active or float(params.get("spout_on", 0.0)) >= 0.5          # pas de changement de finesse dans une video ni chez MadMapper
        why = bg_scaler.update(str(params.get("bg_resolution", "auto")), s.scene_seq, over=over and bgscale.pays(params), frozen=frozen)
        renderer.bg_scale = bg_scaler.scale
        s.status["bg_scale"] = bg_scaler.scale if generated else 1.0
        if why is None:
            return False
        reason = {"baisse": f"GPU a {guard.avg:.0f} ms pour {guard.budget_ms:.0f} ms", "scene": "nouvelle scene", "choix": "reglage"}[why]
        sessionlog.event(f"Resolution du fond : {bg_scaler.percent} % ({reason})")
        guard.calm()
        return True
    frame_i = 0
    perf_warned = False
    gpu_lvl: str | None = None             # niveau du budget GPU (#318), garde d'une mesure a l'autre pour l'hysterese
    t0 = time.monotonic()
    last_title = t0
    frames = 0
    win_frames = 0
    up_ms = gpu_ms = 0.0
    up_n = gpu_n = 0
    last_stats = t0
    warned = False
    last_restarts = 0
    last_beats = 0
    text_cycle = TextCycle()
    lead_est = LeadEstimator()             # Avance automatique : son mesure + detection + image + affichage suppose (core.latency)
    frame_dt = None                        # periode d'image mesuree (lissee), pour l'estimation
    prev_t_lead = 0.0
    refresh = glfw.get_video_mode(window.monitor).refresh_rate or 60
    cap = refresh * 1.02 if args.fps_cap is None else args.fps_cap
    period = 1.0 / cap if cap > 0 else 0.0
    gpu_load = core_load.GpuLoad(core_load.target_fps(refresh, cap))       # images vraiment manquees, cout reel de la scene (#530)
    deadline = time.monotonic()
    last_read = 0
    max_gap = 0.0
    prev_frame_t = t0
    shot_done = False
    if args.screenshot and args.max_seconds is None:
        args.max_seconds = 3.0

    while (not glfw.window_should_close(handle) and not quit_flag["v"] and not s.stop_event.is_set()
           and not s.proj_stop.is_set()):
        glfw.poll_events()
        while True:
            try:
                act(s.commands.get_nowait())
            except queue.Empty:
                break
        now = time.monotonic()
        watch_fullscreen(now)
        max_gap = max(max_gap, now - prev_frame_t)
        prev_frame_t = now
        if args.max_seconds is not None and now - t0 >= args.max_seconds:
            break

        if params.get("logo_source") == "text":                 # textes en rotation : indice et fondu relus par le rendu
            rhythm = getattr(analyzer, "rhythm", None)
            params["text_idx"], params["text_fade"] = text_cycle.update(
                now, analyzer.beats, len(texts_of(params.get("text_content", ""), params.get("logo_texts", ""))), params.get("text_bars", 4),
                params.get("tempo", 1.0), getattr(rhythm, "bpm", None))
        else:
            params["text_fade"] = 1.0
        apply_logo_request(s, renderer)
        while True:                             # doodles du site decodes par le fil de recuperation : poses ici (fil GL)
            try:
                item = s.doodle_queue.get_nowait()
            except queue.Empty:
                break
            renderer.add_doodle(item["rgba"], now)
        grid_of = getattr(analyzer, "grid_position", None)
        bar_clock.update(now, getattr(getattr(analyzer, "rhythm", None), "bpm", None), grid_of(time.monotonic()) if grid_of is not None else None)
        renderer.bar_pos = bar_clock.b if bar_clock.mode != "perdu" else None          # respiration de la foudre (#399) : seulement avec une grille ou un BPM connus
        s.status["auto_clock"] = (bar_clock.mode, round(bar_clock.bpm, 1))          # lu par le voyant de la fenetre courbe
        state = analyzer.latest()                                       # lue UNE fois par image : les automations et le rendu voient la meme analyse
        levels, events = audio_inputs(state, params, counters)         # modulation audio et declencheurs « On event » des automations (#349)
        automation.step(params, now, clock=bar_clock, levels=levels, events=events)
        s.status["auto_audio"] = {"levels": levels, "events": events}      # lu par les panneaux d'audio2wave (fil Tk) : dicts remplaces a chaque image, jamais mutes
        s.status["auto_phase"] = dict(automation.phase)                 # curseur de lecture de la fenetre courbe (#349)
        renderer.ripple_gate = automation.gate_since                    # onde de choc programmee sur un creneau : un seul depart, au front (#337)
        analyzer.extractor.sensitivity = params["sensitivity"]
        analyzer.extractor.hit_sens = float(params.get("hit_sensitivity", 1.0))                 # frappes aigues
        analyzer.phase.calm_react = float(params.get("calm_react", 1.0))                        # reactivite du calme : silence / ambiance (#255)
        from engine.audio import capture_latency_ms
        fallback_ = capture_latency_ms(getattr(s.audio, "src", None))       # sans horodatage du pilote : la latence annoncee par l'entree
        if 0.0 < now - prev_t_lead < 0.5:
            frame_dt = (now - prev_t_lead) if frame_dt is None else frame_dt + 0.05 * ((now - prev_t_lead) - frame_dt)
        prev_t_lead = now
        hz_ = 1.0 / frame_dt if frame_dt else refresh
        if lead_est.update(now, analyzer.audio_age_floor_ms, hz_, guard.avg, fallback_, getattr(analyzer, "detect_ms", None)) is not None:
            params["sync_lead_est"] = lead_est.value
            s.status["lead_parts"] = dict(lead_est.parts)
        analyzer.lead_s = effective_lead_ms(params) / 1000.0                                   # avance des effets sur kick (lot 4) : auto ou manuelle
        analyzer.rhythm.auto_one = float(params.get("one_auto", 1.0)) >= 0.5                  # Temps 1 auto (#164)
        analyzer.extractor.layer_sens = {"bg": float(params.get("sens_bg", 1.0)), "logo": float(params.get("sens_logo", 1.0))}      # kick par couche

        u0 = time.perf_counter()
        reader = s.reader                       # change quand on bascule Live / Snap / Ridge
        bg_reader = bgvideo.reader_for(params)
        if bg_reader is not None:               # fond "video" pret : son flux remplace celui d'audio2wave
            reader = bg_reader
        native = live_link.active_source(s)      # Live / Snap / Ridge / Sphere dessines en GL : leur texture remplace le flux
        if native is not last_native:
            if last_native is not None:
                last_native.release_gl()
            last_native = native
        mode_tex = None
        if native is not None and bg_reader is None:
            try:
                mode_tex = native.render(ctx, now)
            except Exception as exc:            # un mode ne doit jamais faire tomber la fenetre : on garde le fond d'avant
                if not native_warned:
                    print(f"Mode {native.name} (GL) : {exc}", file=sys.stderr)
                    s.status["msg"] = f"Mode {native.name} : {exc}"
                    native_warned = True
        renderer.mode_tex = mode_tex
        if reader.upload_to(renderer.video_tex):
            up_ms += (time.perf_counter() - u0) * 1000.0
            up_n += 1
        producer = s.manager.producer if s.manager and s.mode == "live" and native is None else None
        if s.manager and s.manager.restarts != last_restarts:
            last_restarts, warned = s.manager.restarts, False
        if producer is not None and not warned and producer.poll() is not None:
            print(f"Le producteur ffmpeg s'est arrete (code {producer.returncode}): "
                  "derniere image conservee.", file=sys.stderr)
            s.status["live"] = f"ffmpeg arrete (code {producer.returncode}): derniere image conservee"
            warned = True

        s.status["phase"] = core_phase.apply_to_params(params, state.get("phase"))          # multiplicateurs de la phase du morceau (lus par le rendu)
        s.status["phase_info"] = state.get("phase")
        shown = macro_layer.step(params, now)                                             # macros par-dessus la scene : une copie, `params` garde les reglages de la scene
        s.status["audio_age_ms"] = state.get("audio_age_ms", 0.0)                         # retard de capture + attente de l'analyse (voir engine.audio)
        size = window.framebuffer_size()
        sample = args.stats or frame_i % 8 == 0
        frame_i += 1
        target, draw_size = recording.frame_target(ctx.screen, size)       # enregistrement : cible hors ecran du format (UN seul draw par image), sinon la fenetre
        target, draw_size = spout.frame_target(params, target, draw_size, recording.active)       # sortie Spout : sa cible a taille fixe, sauf pendant un enregistrement (il garde la cible)
        scale_background()
        if sample:
            with query:
                renderer.draw(target, draw_size, state, shown, now - t0)
        else:
            renderer.draw(target, draw_size, state, shown, now - t0)
        rec_src = recording.source()                                          # lu AVANT after_draw : il peut arreter l'enregistrement (et liberer sa texture)
        recording.after_draw(now, ctx.screen, size)                           # ecrit l'image (doublons si retard) et la copie dans la fenetre
        spout.after_draw(ctx.screen, size, rec_src if recording.active or rec_src is None else False)       # envoie l'image (celle de l'enregistrement s'il y en a un) et la copie dans la fenetre
        s.status["sources"] = renderer.sources_now                                    # voyants de l'interface : sources par couche, dernier eclair
        s.status["fx_now"] = renderer.fx_now                                          # effets actifs par couche (reactivite par effet, mode auto)
        s.status["levels_now"] = dict(renderer.levels_now)                            # niveau de chaque ligne de routage, heritees comprises (#376)
        s.status["routes_now"] = dict(renderer.routes_now)                            # routage audio par effet (#198) : ligne -> (source, niveau)
        s.status["strobe_info"] = renderer.strobe_info
        s.status["rd"] = renderer.rd_note                                              # palette labyrinthe : liberte sans effet en 16 bits
        s.status["rd_mask_t"] = renderer._rd_mask_t                                    # derive du masque d'expansion (#178) : la vignette de la GUI la suit
        s.status["rd_plant"] = renderer.plant_progress                                 # plantage (#321) : avancement 0..1 de la preparation de l'atlas, None sinon
        s.status["foudre"] = renderer.bolt.stats()                      # voyant du mode Foudre : segments, pointes, pouls
        if args.screenshot and not shot_done and now - t0 >= args.max_seconds - 0.2:
            # Lecture AVANT swap_buffers: apres, le tampon arriere est indefini.
            data = ctx.screen.read(viewport=(0, 0, size[0], size[1]), components=3)
            img = PIL_Image.frombytes("RGB", size, data).transpose(PIL_Image.FLIP_TOP_BOTTOM)
            Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
            img.save(args.screenshot)
            print(f"Capture: {args.screenshot}")
            shot_done = True
        while True:                             # apercus de scenes demandes par la GUI : lecture du tampon ici (fil GL), avant l'echange
            try:
                dest = s.preview_requests.get_nowait()
            except queue.Empty:
                break
            width = PREVIEW_WIDTH
            if isinstance(dest, tuple):                 # (chemin, largeur) : l'apercu de la telecommande est plus grand que celui des scenes
                dest, width = dest
            write_preview(ctx.screen.read(viewport=(0, 0, size[0], size[1]), components=3), size, dest, width)
        s.status["noise"] = renderer.noise_out
        glfw.swap_buffers(handle)
        if period:
            # Le vsync n'est pas garanti en borderless plein ecran (mesure: 108 fps sur un
            # moniteur 59 Hz): limiteur logiciel, inoperant quand le vsync tient deja le rythme.
            deadline += period
            delay = deadline - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elif delay < -period:
                deadline = time.monotonic()
        frames += 1
        win_frames += 1
        gpu_load.frame(time.monotonic())
        if sample:
            elapsed = query.elapsed / 1e6
            gpu_ms += elapsed
            gpu_n += 1
            gpu_load.scene(s.scene_seq)
            gpu_load.sample(elapsed)
            warning = guard.update(elapsed, time.monotonic(), params, gpu_load.late(guard.avg or elapsed))
            if guard.active and scale_background(over=True):
                warning = None                  # le fond baisse d'un cran (#523) avant de demander quoi que ce soit
            line = gpu_log.note(elapsed, getattr(s, "active_scene", None), time.monotonic(), recording.active)
            if line:
                sessionlog.event(line)                 # quel temps GPU, sur quelle scene : de quoi comprendre une alerte « GPU trop charge »
            if recording.active:
                warning = None                  # l'avertissement compare au budget de l'AFFICHAGE (60 Hz) ; l'enregistrement a le sien (images dupliquees)
            s.status["gpu_ms"], s.status["gpu_budget_ms"] = guard.avg, guard.budget_ms       # lus par le voyant
            s.status["gpu_cost_ms"] = gpu_load.cost(guard.avg)                               # lu par la securite GPU du VJ (core.safety)
            # budget GPU visible (#318) : vert / orange / rouge pour le voyant de la barre et la barre du HUD ; rien pendant un enregistrement (autre budget)
            gpu_lvl = None if recording.active else core_gpu.level(guard.avg, guard.budget_ms, guard.active, gpu_lvl)
            renderer.gpu_level, renderer.gpu_ratio = gpu_lvl, core_gpu.ratio(guard.avg, guard.budget_ms)
            if gpu_lvl is None:
                s.status.pop("gpu_level", None)
            else:
                s.status["gpu_level"] = gpu_lvl
            if warning:
                s.status["perf"] = warning
                if not perf_warned:
                    print(warning, file=sys.stderr)
                    perf_warned = True
            else:
                s.status.pop("perf", None)
                perf_warned = False

        now = time.monotonic()
        if now - last_title >= 0.5:
            fps = win_frames / (now - last_title)
            s.status["fps"] = fps
            age = float(s.status.get("audio_age_ms", 0.0) or 0.0)
            glfw.set_window_title(handle, f"casual-overlay GL - {fps:.0f} fps - int {params['master']:.1f}"
                                          f" - sens {params['sensitivity']:.2f}" + (f" - son {age:.0f} ms" if age > 0.0 else ""))
            last_title = now
            win_frames = 0
        if args.stats and now - last_stats >= 5.0:
            span = now - last_stats
            print(f"[stats] {frames / span:.1f} fps | video {(reader.frames_read - last_read) / span:.1f} frames/s "
                  f"| upload {up_ms / max(up_n, 1):.2f} ms ({up_n / span:.1f}/s) "
                  f"| gpu {gpu_ms / max(gpu_n, 1):.2f} ms | pire intervalle {max_gap * 1000:.0f} ms "
                  f"| kicks {analyzer.beats - last_beats} | son {analyzer.audio_age_ms:.0f} ms (stable {analyzer.audio_age_floor_ms:.0f})", flush=True)
            max_gap = 0.0
            last_stats, frames, up_ms, up_n, gpu_ms, gpu_n = now, 0, 0.0, 0, 0.0, 0
            last_beats = analyzer.beats
            last_read = reader.frames_read
