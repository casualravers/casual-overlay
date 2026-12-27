"""Demarrage du moteur : micro, producteur, session, projection et arret propre.

Extrait tel quel de `audio2wave_gl` (qui re-exporte ces noms).
"""
from __future__ import annotations

import sys
from core import gpu_card, sessionlog
from core.automation import merge_automation
from core.autosave import clear_autosave, recover_autosave
from core.params import load_params
from engine.analysis_process import make_controller
from engine.audio import find_input_device
from engine.bestof import save_media
from engine import live_link
from engine.doodle_feed import DoodleFeed
from engine.projection import Projection, gl_main
from engine.session import NoDeviceManager, Session
from engine.video import FrameReader, ProducerManager, SyntheticVideoStream
from pathlib import Path


def run_app(args, live, live_args, render_size: tuple[int, int], gui_loader=None) -> None:
    """gui_loader rend le module de la GUI (l'application l'injecte : le moteur n'importe jamais la GUI)."""
    sessionlog.setup()
    sessionlog.install_hooks()
    sessionlog.install_crash_dump()
    sessionlog.event(f"Lancement (gui={bool(args.gui)}, synthetic={bool(args.synthetic)})")
    sessionlog.event(gpu_card.launch_line(gpu_card.load(), gpu_card.on_battery(), gpu_card.launcher_used()))
    params = load_params()
    params, recovery_msg = recover_autosave(params)
    crash = sessionlog.previous_crash()
    if crash:
        sessionlog.event("Plantage natif au lancement precedent (piles des fils) :\n" + crash[:4000])
    if args.sensitivity is not None:
        params["sensitivity"] = args.sensitivity
    params["_automation"] = merge_automation(params.get("_automation"))
    if args.automation is not None:
        params["auto_master"] = 1.0 if args.automation else 0.0
    if args.bg_video is not None:
        if not Path(args.bg_video).is_file():
            print(f"Video introuvable: {args.bg_video}", file=sys.stderr)
            sys.exit(2)
        params["bg_video"] = str(Path(args.bg_video).resolve())
        params["bg_mode"] = "video"
    if args.background is not None:
        params["bg_mode"] = args.background
    if args.text is not None:
        params["logo_source"] = "text"
        params["text_content"] = args.text.replace("\\n", "\n")
    if args.logo_video is not None:
        if not Path(args.logo_video).is_file():
            print(f"Video introuvable: {args.logo_video}", file=sys.stderr)
            sys.exit(2)
        params["logo_source"] = "video"
        params["logo_video"] = str(Path(args.logo_video).resolve())
    if args.logo_key is not None:
        params["logo_key"] = "" if args.logo_key.lower() == "none" else args.logo_key
    if args.logo is not None:
        params["logo_source"] = "image"
        if args.logo.lower() == "none":
            params["logo_path"] = ""
        elif not Path(args.logo).is_file():
            print(f"Logo introuvable: {args.logo} (--logo none pour s'en passer)", file=sys.stderr)
            sys.exit(2)
        else:
            params["logo_path"] = str(Path(args.logo).resolve())
    if args.logo_scale is not None:
        params["logo_scale"] = args.logo_scale
    if args.logo_pos is not None:
        params["logo_x"], params["logo_y"] = parse_pair(args.logo_pos, "--logo-pos", ",")
    win_size = tuple(int(v) for v in parse_pair(args.size or "1280x720", "--size", "x"))

    device = None if args.synthetic else find_input_device(args.audio_device, args.device)
    audio = make_controller(params["sensitivity"], args.synthetic, device)      # dans un processus a part (#497), sinon dans le programme
    print(f"Analyse audio: {audio.name} ({audio.rate} Hz)"
          + ("" if args.synthetic else f", latence capture ~{audio.src.latency_ms:.0f} ms") + ".")

    frame_size = render_size[0] * render_size[1] * 3
    manager = None
    live_src = live_link.create(live, live_args, render_size, audio)           # fond Live en GL : aucun ffmpeg de capture tant qu'il dessine (#501)
    if args.synthetic:
        reader = FrameReader(SyntheticVideoStream(render_size[0], render_size[1], args.fps), frame_size)
    elif live_src is not None and live_src.supports():
        manager = NoDeviceManager(live, live_args, frame_size)
        manager.suspend()
        manager.status["live"] = live_link.STATUS
        reader = manager.reader
    elif live_args.device:
        manager = ProducerManager(live, live_args, frame_size, {})
        reader = manager.reader
    else:
        # --gui sans -d: pas de producteur tant qu'aucune entree n'est choisie dans la fenetre.
        manager = NoDeviceManager(live, live_args, frame_size)
        reader = manager.reader

    s = Session(args, params, live, live_args, render_size, win_size, audio, manager, reader)
    s.live_src = live_src
    audio.on_message = lambda msg: (s.status.__setitem__("msg", msg), print(msg, file=sys.stderr))      # repli de la capture a 512 : dit dans le statut
    if recovery_msg:
        s.status["msg"] = recovery_msg
        print(recovery_msg, file=sys.stderr)
    feed = DoodleFeed(s, saver=save_media)                                # doodles du site : le fil dort tant que la case est decochee
    clean = False
    try:
        feed.start()
        audio.start()
        if manager is not None:
            manager.start()
        else:
            reader.start()
        if args.gui:
            gl_gui = gui_loader()
            gl_gui.require_audio2wave_api(live)          # depot audio2wave trop ancien : message clair, avant de lancer le rendu
            s.projection = Projection(s)                 # la GUI seule s'ouvre ; la projection part du bouton (ou de --projeter)
            if args.projeter:
                print(s.projection.start())
            gl_gui.run_gui(s, live, boot=getattr(args, "boot", None))
        else:
            gl_main(s)
        clean = True
    finally:
        sessionlog.event("Arret propre" if clean else "Arret anormal (l'auto-sauvegarde est gardee)")
        if clean:
            clear_autosave()
        s.stop_event.set()
        feed.stop()
        if s.projection is not None:
            s.projection.stop(wait=5.0)
        if s.pysrc is not None:
            s.pysrc.stop()
        audio.stop()
        if manager is not None:
            manager.stop()
        else:
            reader.stop()


def parse_pair(text: str, what: str, sep: str) -> tuple[float, float]:
    try:
        a, b = (float(x) for x in text.lower().split(sep, 1))
        return a, b
    except ValueError:
        print(f"{what} invalide: {text}", file=sys.stderr)
        sys.exit(2)

