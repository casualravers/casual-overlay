"""Espace de controle global du Mode VJ : panneau a onglets (masters, strobe, audio, composition, auto, memoires, historique, affichage, rec), historique des scenes, montee / drop, garde-fous (panique, tap tempo, aide, console, auto-sauvegarde).

Extrait de `gl_gui.build_window` : le code a ete coupe tel quel (memes noms, meme indentation). Les noms dont il a besoin
arrivent par le contexte `c` (`install(c)`), ceux que le reste de la fenetre utilise sont rendus par `install`.
"""
from __future__ import annotations
from core.labels import label as ui_name


# couleurs du voyant du budget GPU (#318) : vert / orange / rouge (le rouge est celui des alertes du statut, `gui_audio.ALERT_FG`)
GPU_COLORS = {"ok": "#4cd964", "warn": "#ff9f1c", "over": "#ff5a4d"}
GPU_TIP = ("Budget GPU (temps moyen par image / temps disponible), en direct. Vert : large marge (moins de 70 % du budget). Orange : on approche de la "
           "limite (de 70 % a 90 %). Rouge : budget depasse et images manquees (meme alerte que le message « GPU trop charge »). Une carte dediee ralentit quand elle a du temps : elle peut afficher un temps eleve sans etre saturee. Gris : pas de mesure "
           "(projection arretee ou enregistrement en cours). La meme couleur se retrouve dans une barre du HUD (touche H).")
from core import bestof as core_bo
from core import explain
from core import foudre_styles
from core import bgscale, gpu_level as core_gpu
from core import highlights as core_hl
from core import macros
from core import recording as core_rec
from core import scenes
from core import sessionlog
from core import symetrie
from core.controls import MASTER_AUTOMATION_KEYS, PANIC_CUT_AUTOMATIONS, lightning_on, lightning_via_strobe, strobe_flash_on
from pathlib import Path
from tkinter import colorchooser, ttk
import audio2wave_gl as gl
import json
import os
import shutil
import icons
import faderscale
import skin
import threading
import time
import tkinter as tk
import tkinter.font as tkfont


class FitLabel(tk.Label):
    """Etiquette dont le texte s'adapte a la largeur QUE LUI DONNE la grille (#467) : elle ne demande qu'une largeur minime (jamais de depassement, la fenetre ne grandit pas
    selon le texte) et raccourcit avec des points de suspension ce qui ne tient pas ; `full_text()` rend le texte entier. Meme interface que tk.Label (`configure(text=...)`)."""

    def __init__(self, parent, **kw) -> None:
        self._full = str(kw.pop("text", ""))
        kw["width"] = 1
        super().__init__(parent, text=self._full, **kw)
        self._font = tkfont.Font(font=self.cget("font"))
        self.bind("<Configure>", lambda _e: self._fit())

    def full_text(self) -> str:
        return self._full

    def configure(self, cnf=None, **kw):
        opts = dict(cnf) if isinstance(cnf, dict) else {}
        opts.update(kw)
        if "text" in opts:
            self._full = str(opts.pop("text"))
            self._fit()
        return tk.Label.configure(self, **opts) if opts else None

    config = configure

    def _fit(self) -> None:
        room = self.winfo_width() - 2 * (int(str(self.cget("bd"))) + int(str(self.cget("padx"))) + int(str(self.cget("highlightthickness"))))
        text = self._full
        if room > 8 and self._font.measure(text) > room:
            lo, hi = 0, len(text)
            while lo < hi:                          # le plus long debut qui tient avec les points de suspension
                mid = (lo + hi + 1) // 2
                if self._font.measure(text[:mid].rstrip() + "\u2026") <= room:
                    lo = mid
                else:
                    hi = mid - 1
            text = text[:lo].rstrip() + "\u2026"
        if str(tk.Label.cget(self, "text")) != text:
            tk.Label.configure(self, text=text)


ICON_ROOT = Path(__file__).resolve().parent.parent      # racine du depot ou du dossier portable (asset/ y est copie)
FOUDRE_MENU_PX = 150                                     # largeur fixe de la liste « Style » de la foudre avec vignettes (pixels)
FOUDRE_MENU_CHARS = 12                                   # sans vignettes (caracteres)


def _foudre_icon(w, value: str):
    """Vignette d'un style de la foudre (PhotoImage gardee par la racine Tk), ou None si le fichier manque ou est illisible."""
    try:
        from PIL import Image
        return skin.photo(w, Image.open(ICON_ROOT / foudre_styles.ICON_DIR / f"{value}.png").convert("RGB"))
    except Exception:          # noqa: BLE001 : dossier absent, Pillow absent, fichier abime -> texte seul
        return None


def install(c):
    """Installe ce bloc dans la fenetre construite par `gl_gui.build_window` ; `c` donne les noms de la fenetre dont il depend."""
    from gl_gui import BANNER_FG, SCENE_COLOR, SHORTCUTS_HELP          # import tardif : gl_gui importe ce module
    Tooltip = c.Tooltip
    automation = c.automation                # bouton de courbe des curseurs automatisables (#377) ; `auto_vars` : ce que le moteur ecrit, suivi par les curseurs
    auto_vars = c.auto_vars
    # Curseurs de l'onglet VJ qui ont une courbe (#377). Les onglets sont construits a la demande : les courbes sont donc enregistrees des le demarrage, dans des
    # cadres invisibles, pour qu'une scene chargee avant l'ouverture de l'onglet garde ses courbes ; l'onglet n'ajoute que la case et le bouton qui les pilotent.
    VJ_AUTO_KEYS = ("breath_bg", "breath_overlay", "breath_pulse", "comp_amount", "comp_pix", "comp_rot", "comp_tile", "comp_trail", "comp_warp", "drop_amount", "foudre_amount", "foudre_breath", "foudre_psy", "foudre_reach", "foudre_spill", "hue_beat_a", "hue_beat_b", "hue_beat_step", "hue_cycle", "hue_spectrum", *MASTER_AUTOMATION_KEYS)
    hidden_holders = tk.Frame(c.root)
    for _key in VJ_AUTO_KEYS:
        _label, _lo, _hi = gl.AUTOMATION_SPECS[_key][:3]
        automation.register(tk.Frame(hidden_holders), _key, _label, _lo, _hi)
    a2w = c.a2w
    after = c.after
    ui_every = c.ui_every
    ui_remove = c.ui_remove
    apply_scene_dict = c.apply_scene_dict
    history_ui = c.history_ui
    master_book = c.master_book
    params = c.params
    projection = c.projection
    refresh_scene_bar = c.refresh_scene_bar
    rhythm_source = c.rhythm_source
    root = c.root
    s = c.s
    scene_book = c.scene_book
    scene_locked = c.scene_locked
    scene_msg = c.scene_msg
    scene_top = c.scene_top
    scene_ui = c.scene_ui
    sync_widgets = c.sync_widgets
    tab_aff = c.tab_aff
    tab_sync = c.tab_sync
    toggle_scene_lock = c.toggle_scene_lock
    update_lock_button = c.update_lock_button
    update_vj_button = c.update_vj_button
    vj = c.vj
    vj_advance = c.vj_advance
    vj_remaining_text = c.vj_remaining_text
    vj_toggle = c.vj_toggle
    vj_ui = c.vj_ui

    build_ui: dict = {"t0": None}
    # Symetries de la composition (#267), groupees pour la liste deroulante : (titre du groupe, ((libelle, valeur de comp_sym), ...)).
    SYM_GROUPS = (("", (("Aucune", 0),)),
                  (ui_name("fx.mirrors"), ((ui_name("fx.mirror_l"), 1), (ui_name("fx.mirror_t"), 2), ("Quadrants", 3), ("Papillon", 5), (ui_name("fx.mirror_glitch"), 16))),
                  ("Kaleidoscopes", (("Kaleidoscope", 4), ("Rosace (centre reglable)", 6), ("Deux centres", 7), ("Spirale", 8))),
                  ("Pavages", (("Nid d'abeille", 9), ("Nuage de clones", 10))),
                  ("Papier peint", (("pm (bandes)", 11), ("pmm (rectangles)", 12), ("p4m (carres)", 13), ("p3m1 (triangles)", 14), ("p6m (hexagones)", 15))))
    SYM_MODES = tuple(item for _title, items in SYM_GROUPS for item in items)

    def strobe_text() -> str:
        return "Strobe" + (" auto \u25cf" if float(params.get("strobe_auto", 0.0)) >= 0.5 else "")

    def build_text() -> str:
        if build_ui["t0"] is None:
            return ui_name("vj.build_up")
        return f"Build-up {round(float(params['build']) * 100)}%"

    def detected_bpm() -> float | None:
        r = rhythm_source()
        value = getattr(r, "bpm", None)
        return float(value) if value else None

    def bpm_text() -> str:
        """BPM detecte (kicks) s'il est fiable, sinon celui du tap tempo."""
        det = detected_bpm()
        r = rhythm_source()
        grid = getattr(r, "grid", None)
        one = explain.one_text(getattr(grid, "origin", None) if grid is not None and grid.active else None)      # d'ou vient le 1 de la grille (#164)
        one = ("  " + one) if one else ""
        if det:
            return f"{det:.0f} BPM auto" + one
        return (f"{tap_state['bpm']:.0f} BPM (tap)" if tap_state["bpm"] else "\u2014 BPM") + one

    def knob_text(key: str, value: float, dec: int, unit: str) -> str:
        """Valeur affichee a droite d'un curseur de master."""
        if key == "comp_pix":                                          # taille du bloc en pixels ecran (#277) : 2 x 4^curseur, de 2 a 8 px
            return "aucun" if value <= 0 else f"{2.0 * 4.0 ** (value / 100.0):.1f} px"
        return f"{value:.{dec}f}{unit}"

    class FollowKnob:
        """Pour `auto_vars` (#377) : recoit la valeur du reglage calculee par le moteur et met a jour le curseur de l'onglet (a l'echelle affichee) et son texte, sans
        rien ecrire dans `params` (le moteur l'a deja fait)."""
        def __init__(self, key, var, text, factor, dec, unit):
            self.key, self.var, self.text, self.factor, self.dec, self.unit = key, var, text, factor, dec, unit

        def set(self, value) -> None:
            self.var.set(round(float(value) * self.factor, self.dec))
            self.text.set(knob_text(self.key, float(self.var.get()), self.dec, self.unit))

    def block_view(raw: str) -> str:
        """Le texte d'un voyant, un element par ligne (un « | » = une ligne) ; « - » si rien a dire (#250)."""
        items = explain.lines_of("x : " + (raw or ""))[1]
        return "\n".join(items) if items else "-"

    def sources_line() -> str:
        info = s.status.get("phase_info") or {}
        bg, logo, bg_auto, logo_auto = s.status.get("sources", ("tout", "tout", False, False))
        on = float(params.get("auto_phase", 1.0)) >= 0.5
        return explain.sources_text(bg, logo, bg_auto, logo_auto, info.get("name") if (on and info) else None) + "\n" + explain.fx_line(s.status.get("fx_now"))

    def phase_fx_line() -> str:
        info = s.status.get("phase_info") or {}
        on = float(params.get("auto_phase", 1.0)) >= 0.5
        return explain.phase_effects_text(info.get("mult") if info else None, on)

    def phase_why_line() -> str:
        info = s.status.get("phase_info") or {}
        return explain.phase_measures_text(info if (info and float(params.get("auto_phase", 1.0)) >= 0.5) else None)

    def strobe_line() -> str:
        if lightning_via_strobe(params):                          # Lightning seul : la raison est celle de l'arbre ; avec le Strobe allume, c'est celle de son dernier eclair
            return explain.foudre_info_text(s.status.get("foudre"))
        info = s.status.get("strobe_info")
        armed = float(params.get("strobe_auto", 0.0)) >= 0.5
        return explain.strobe_info_text(info[0] if info else None, time.monotonic() - info[1] if info else None, armed)

    def sync_kind(opened: str | None = None) -> None:
        """Strobe et Lightning sont deux interrupteurs independants (#472) : les reglages d'un effet eteint sont grises (jamais retires : la mise en page ne bouge pas).
        `opened` : l'interrupteur qu'on vient d'allumer (« strobe_enabled » / « lightning_enabled ») ouvre sa section (#454)."""
        foudre, strobe = lightning_on(params), strobe_flash_on(params)
        sec = vj_ui.get("folds", {}).get(ui_name("fx.lightning") if opened == "lightning_enabled" else "Strobe") if opened else None
        if sec is not None and not sec["open"]:                  # #454 : allumer un effet ouvre sa section
            try:
                sec["head"].invoke()
            except tk.TclError:
                pass
        for key, on in (("foudre_widgets", foudre), ("strobe_widgets", strobe)):
            for w in vj_ui.get(key, []):
                try:
                    w.configure(state="normal" if on else "disabled")
                except tk.TclError:
                    pass

    def update_master_panel() -> None:
        """Libelles des boutons du panneau de controle (les touches S / K peuvent les avoir changes) et voyant du mode silence."""
        sb = vj_ui.get("strobe")
        if sb is not None:
            try:
                if sb.cget("text") != strobe_text():
                    sb.configure(text=strobe_text())
            except tk.TclError:
                vj_ui.pop("strobe", None)
        update_lock_button()
        for key in ("text_ola_on", "text_fill_on", "strobe_enabled", "lightning_enabled"):               # coche a l'autre endroit (onglet Logo) ou coupee par la panique
            var = vj_ui.get("vars", {}).get(key)
            if var is not None:
                try:
                    want = int(round(float(params[key])))
                    if var.get() != want:
                        var.set(want)
                except (tk.TclError, KeyError, ValueError):
                    pass
        refresh_folds = vj_ui.get("fold_refresh")                  # (#328) le point ambre des sections repliees de l'onglet Look
        if refresh_folds is not None:
            refresh_folds()
        bpm = vj_ui.get("bpm")
        if bpm is not None:
            try:
                bpm.configure(text=bpm_text())
            except tk.TclError:
                vj_ui.pop("bpm", None)
        try:
            text = "casual-overlay GL - " + status_text()          # l'etat du spectacle lisible jusque dans la barre des taches
            if root.title() != text:
                root.title(text)
        except tk.TclError:
            pass
        for key, make in (("sources", sources_line), ("phase_fx", phase_fx_line), ("phase_why", phase_why_line), ("strobe_info", strobe_line)):
            lbl = vj_ui.get(key)
            if lbl is not None:
                try:
                    text = make()
                    if lbl.cget("text") != text:
                        lbl.configure(text=text)
                except tk.TclError:
                    vj_ui.pop(key, None)
        ph = vj_ui.get("phase")
        if ph is not None:
            try:
                info = s.status.get("phase_info") or {}
                ph.configure(text=("phase : " + info["label"]) if info and float(params.get("auto_phase", 1.0)) >= 0.5 else "phase : -")
            except tk.TclError:
                vj_ui.pop("phase", None)
        rec_refresh()

    rec_cache: dict = {}
    vj_ui["rec_cache"] = rec_cache

    def rec_refresh() -> None:
        """Onglet « Rec » : texte et etat du bouton (grise sans projection ni ffmpeg, rouge « Arreter » pendant l'enregistrement) et voyant (hauteur fixe)."""
        btn, label, bar_btn = vj_ui.get("rec_btn"), vj_ui.get("rec_label"), vj_ui.get("rec_bar_btn")
        if btn is None and bar_btn is None:
            return
        try:
            ctl = getattr(s, "recording", None)
            recording = ctl is not None and ctl.active
            if "ffmpeg" not in rec_cache:
                rec_cache["ffmpeg"] = shutil.which("ffmpeg") is not None          # le dossier portable met ffmpeg\ sur le PATH des le lancement
            src = getattr(s.audio, "src", None)
            audio_name = s.audio.name if src is not None and hasattr(src, "tap") else None            # l'entree synthetique n'a pas de point d'ecoute
            text, enabled = explain.rec_panel(recording, s.status.get("rec"), projection is None or projection.running(), rec_cache["ffmpeg"], s.status.get("rec_done"),
                                              core_rec.format_label(params.get("rec_format", core_rec.DEFAULT_FORMAT)), core_rec.clean_fps(params.get("rec_fps", 30)), audio_name)
            state = "normal" if enabled else "disabled"
            if bar_btn is not None:                                                  # bouton de la barre (a la place de PANIQUE) : toujours present
                secs = int(float((s.status.get("rec") or {}).get("seconds", 0.0)))
                want_bar = f"\u25a0 {secs // 60:02d}:{secs % 60:02d}" if recording else "\u25cf REC"
                try:
                    if bar_btn.cget("text") != want_bar:
                        bar_btn.configure(text=want_bar)
                    if str(bar_btn.cget("state")) != state:
                        bar_btn.configure(state=state)
                except tk.TclError:
                    vj_ui.pop("rec_bar_btn", None)
            if btn is not None and label is not None:
                want = "■ Arreter" if recording else "● Enregistrer"
                if btn.cget("text") != want:
                    btn.configure(text=want, bg="#c0392b" if recording else a2w.GUI_BG)
                if str(btn.cget("state")) != state:
                    btn.configure(state=state)
                if label.cget("text") != text:
                    label.configure(text=text)
        except tk.TclError:
            vj_ui.pop("rec_btn", None)
            vj_ui.pop("rec_label", None)
        lb, cl_label = vj_ui.get("clips_list"), vj_ui.get("clips_label")                 # extraits automatiques du dernier enregistrement (issue #148)
        if lb is not None and cl_label is not None:
            try:
                info = s.status.get("rec_clips") or {}
                sig = (info.get("state"), info.get("message"), tuple((c["number"], c["path"]) for c in info.get("clips", [])))
                if rec_cache.get("clips_sig") != sig:                                   # rien a refaire (et le choix de la liste est garde) tant que rien ne change
                    rec_cache["clips_sig"] = sig
                    lb.delete(0, "end")
                    for c in info.get("clips", []):
                        lb.insert("end", f"{c['number']}   {core_hl.mmss(c['start'])} - {core_hl.mmss(c['end'])}   {c['kind']}")
                    cl_label.configure(text=info.get("message", ""))
            except tk.TclError:
                vj_ui.pop("clips_list", None)
                vj_ui.pop("clips_label", None)
        bo_label = vj_ui.get("bestof_label")                                              # best of de la soiree (issue #106)
        if bo_label is not None:
            try:
                now = time.monotonic()
                if now - rec_cache.get("bo_t", -99.0) > 3.0:                              # compter les fichiers du dossier : pas a chaque passage
                    rec_cache["bo_t"] = now
                    from engine import bestof as eb
                    rec_cache["bo_n"] = len(eb.list_media(vj_ui["bestof_dir"]()))
                info = s.status.get("bestof") or {}
                text = "Best of : montage en cours..." if vj_ui.get("bestof_busy") else (info.get("message") or f"Best of : {rec_cache.get('bo_n', 0)} media(s) gardes ce soir")
                if bo_label.cget("text") != text:
                    bo_label.configure(text=text)
            except tk.TclError:
                vj_ui.pop("bestof_label", None)
    vj_ui["rec_refresh"] = rec_refresh

    def sync_master_panel() -> None:
        """Curseurs et boutons radio relus depuis `params` (apres le rappel d'une memoire de masters)."""
        for key, var, factor, dec, text, unit in vj_ui.get("knobs", []):
            try:
                var.set(round(float(params[key]) * factor, dec))
                text.set(knob_text(key, float(var.get()), dec, unit))          # (var.set ne rappelle pas la commande du curseur : la valeur affichee se met a jour ici)
            except (tk.TclError, KeyError, ValueError):
                pass
        for key, var in vj_ui.get("vars", {}).items():
            try:
                var.set(params[key] if isinstance(params[key], str) else int(round(float(params[key]))))
            except (tk.TclError, KeyError, ValueError):
                pass
        cvar = vj_ui.get("foudre_color")
        if cvar is not None:
            try:
                cvar.set(str(params["foudre_color"]))
            except (tk.TclError, KeyError):
                pass
        sync_kind()
        update_master_panel()

    # ---- historique des scenes jouees et retour a la precedente
    def record_history(scene: dict, media, index, a2w, bgv) -> None:
        if history_ui["replay"]:
            return
        hist = s.__dict__.setdefault("scene_history", [])
        hist.append({"name": scene.get("name", "?"), "scene": json.loads(json.dumps(scene)), "media": media, "index": index,
                     "a2w": a2w, "bgv": bgv})
        del hist[:-50]
        refresh_history()

    def refresh_history() -> None:
        box = history_ui.get("list")
        if box is None:
            return
        try:
            box.delete(0, "end")
            for i, entry in enumerate(reversed(getattr(s, "scene_history", [])[-12:])):
                box.insert("end", ("\u25b6 " if i == 0 else "   ") + entry["name"])
        except tk.TclError:
            history_ui["list"] = None

    def replay_entry(entry: dict, flash: bool = True) -> None:
        paused = vj["running"]
        vj["running"] = False                              # comme un choix a la main : le VJ se met en pause
        if flash and float(params.get("trans_time", 0.0)) <= 0.001:
            s.commands.put("flash")                        # sans transition : l'ancien flash (avec une transition, `apply_scene_dict` s'en charge)
        history_ui["replay"] = True
        try:
            apply_scene_dict(entry["scene"], entry["media"], entry["index"], entry["a2w"], entry["bgv"])
        finally:
            history_ui["replay"] = False
        if paused:
            scene_msg.set(scene_msg.get() + "  (VJ en pause)")
        update_vj_button()

    def back_scene() -> None:
        """Bouton Retour / Retour arriere dans la fenetre de rendu : rejoue la scene d'avant (media, videos et fond propres a l'entree compris)."""
        if scene_locked():
            return
        hist = getattr(s, "scene_history", [])
        if len(hist) < 2:
            scene_msg.set("Pas de scene precedente")
            return
        hist.pop()                                         # la scene courante
        replay_entry(hist[-1])
        refresh_history()

    def history_pick(_evt=None) -> None:
        box = history_ui.get("list")
        if box is None or scene_locked():
            return
        sel = box.curselection()
        hist = getattr(s, "scene_history", [])[-12:]
        if sel and sel[0] < len(hist):
            entry = hist[::-1][sel[0]]
            replay_entry(entry)
            record_history(entry["scene"], entry["media"], entry["index"], entry["a2w"], entry["bgv"])

    # ---- montee / drop
    def build_tick() -> None:
        if build_ui["t0"] is None:
            return
        total = max(float(params.get("build_time", 16.0)), 1.0)
        params["build"] = min((time.monotonic() - build_ui["t0"]) / total, 1.0)
        btn = vj_ui.get("build")
        if btn is not None:
            try:
                btn.configure(text=build_text())
            except tk.TclError:
                vj_ui.pop("build", None)
        after(50, build_tick)

    def start_build(auto: bool = False) -> None:
        if build_ui["t0"] is not None:                    # deuxieme appui = drop
            do_drop()
            return
        build_ui["t0"] = time.monotonic()
        params["build"] = 0.0
        params["build_auto"] = 1.0 if auto else 0.0       # montee des detecteurs : ses eclairs suivent la case Strobe auto (#184)
        rhythm_ui["manual_build"] = not auto              # montee lancee a la main : seul le bouton Drop la relache
        rhythm_ui["auto_build"] = False                   # une montee lancee a la main n'est jamais annulee par les detecteurs (les appels automatiques le reposent apres)
        scene_msg.set(f"Montee sur {float(params.get('build_time', 16.0)):.0f} s : reactivite, strobe et teinte montent puis restent au maximum jusqu'au drop (bouton Drop)")
        build_tick()

    def fire_drop() -> None:
        """L'impact du Drop (issue #89) : un style tire au hasard par le rendu (core/drop.py : onde, coup, fracture, negatif, blackout) + une
        rafale d'effets ~1,5 s ; le flash blanc est dose par le style (jamais en mode Foudre, ou la grande decharge part a la place)."""
        params["drop_fx"] = int(params.get("drop_fx", 0)) + 1
        params["foudre_drop"] = int(params.get("foudre_drop", 0)) + 1              # mode Foudre : grande decharge a pleine profondeur
        rhythm_ui["t_drop"] = time.monotonic()                                     # un detecteur qui voit ensuite le meme drop ne le relance pas

    def do_drop() -> None:
        """Le Drop : relache la montee s'il y en a une, et lance TOUJOURS l'impact complet (meme sans montee en cours)."""
        rhythm_ui["manual_build"] = False
        build_ui["t0"] = None
        params["build"] = 0.0
        rhythm_ui["auto_build"] = False
        fire_drop()
        btn = vj_ui.get("build")
        if btn is not None:
            try:
                btn.configure(text=build_text())
            except tk.TclError:
                vj_ui.pop("build", None)
        scene_msg.set("DROP")

    def master_box() -> tk.Frame:
        """L'espace de controle global est construit une seule fois (parent persistant : la barre) puis replace a droite de chaque
        nouvelle liste ; le reconstruire a chaque rafraichissement du panneau gelait la fenetre pendant plus d'une seconde."""
        box = vj_ui.get("master_box")
        try:
            if box is not None and box.winfo_exists():
                return box
        except tk.TclError:
            pass
        box = vj_ui["master_box"] = build_master_panel(scene_top)
        skin.apply(box)
        return box

    def build_master_panel(parent) -> tk.Frame:
        """Espace de controle global (a droite de la liste du panneau etendu), en onglets : masters, live (strobe, verrou, montee), audio
        (sensibilite du kick, mode silence), composition (symetries, pixelisation, trainee, deformation), auto (cycle de teinte,
        respiration), memoires de masters et historique des scenes. Reglages de salle, relus a chaque image par le rendu : jamais captures
        par les scenes ni les presets."""
        box = tk.Frame(parent, bg=a2w.GUI_PANEL_BG)
        nb = ttk.Notebook(box)
        nb.pack(fill="both", expand=True, padx=2, pady=(2, 0))
        skin.tab_bar(nb)            # les onglets occupent toute la largeur (#280)
        knobs: list = []
        master_names: dict = {}                 # (#378) cle du master -> (libelle de son curseur, nom de base) : un point devant le nom quand sa courbe tourne
        vars_: dict = {}
        vj_ui["knobs"], vj_ui["vars"], vj_ui["master_names"] = knobs, vars_, master_names

        pending: dict = {}                                  # onglet -> fonction qui le remplit (a la premiere selection : le panneau est cher a habiller)

        def new_tab(name: str, fill, scroll: bool = True) -> None:
            """Un onglet ; son contenu est dans une zone defilante (ascenseur seulement si la liste du panneau, reglee par la poignee, laisse moins de
            hauteur que le contenu). `scroll=False` : la fonction recoit le cadre de l'onglet lui-meme (Affichage pose sa propre zone defilante)."""
            f = tk.Frame(nb, bg=a2w.GUI_PANEL_BG)
            nb.add(f, text=name)
            target = f
            if scroll:
                outer, target = skin.scroll_area(f, a2w.GUI_PANEL_BG)
                outer.pack(fill="both", expand=True)
            target.columnconfigure(1, weight=1)
            target.columnconfigure(4, weight=1)
            pending[str(f)] = (fill, target)

        def build_current(_evt=None) -> None:
            try:
                f = nb.nametowidget(nb.select())
            except (tk.TclError, KeyError):
                return
            entry = pending.pop(str(f), None)
            if entry is not None:
                fill, target = entry
                fill(target)
                skin.apply(f)
            setattr(s, "master_tab", nb.index("current"))

        def slider(f, i, key, label, lo, hi, step, factor, unit, default, tip, dec=0, var_key=None) -> tuple:
            row, col = i if isinstance(i, tuple) else (i % 3, 3 * (i // 3))
            var = tk.DoubleVar(value=round(float(params.get(key, default / factor)) * factor, dec))
            shown = tk.StringVar(value=knob_text(key, float(var.get()), dec, unit))

            def moved(v, k=key, fac=factor, u=unit, text=shown, d=dec) -> None:
                params[k] = float(v) / fac
                text.set(knob_text(k, float(v), d, u))

            name = tk.Label(f, text=label, width=12, anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG)      # 12 colonnes : « Background », « Breath overlay » (#347)
            name.grid(row=row, column=col, sticky="w", padx=(6, 2))
            # #453 : meme fader complet que le reste de l'appli : valeur dans l'afficheur (unite et decimales d'avant), plaque etiree, repere de la valeur d'origine
            scale = faderscale.FaderScale(f, from_=lo, to=hi, resolution=step, variable=var, length=96, default=default, stretch=True, command=moved,
                                          readout=lambda: shown.get())
            shown.trace_add("write", lambda *_a: scale.refresh() if scale.winfo_exists() else None)      # FollowKnob et `moved` ecrivent `shown` : l'afficheur suit
            scale.grid(row=row, column=col + 1, columnspan=2, sticky="ew", padx=(0, 6))
            if key in gl.AUTOMATION_SPECS:          # la courbe du reglage (#377), masters compris (#469) : le voyant du fader remplace le point devant le nom (#378)
                st = automation.state[key]

                def flip(st=st) -> None:                  # double-clic sur l'afficheur : bascule dans les deux sens (#417) ; une automation qui demarre repart de zero
                    st["enabled"].set(not st["enabled"].get())
                    if st["enabled"].get():
                        st["start"] = time.monotonic()

                scale.bind_auto(st["enabled"], flip, edit=lambda k=key: automation.open_editor(k))      # voyant + clic = editeur, comme dans les parties LIVE / OVERLAY (#403, #409)
                Tooltip(scale, tip + " Clic sur la valeur : editeur de courbe (le reglage varie tout seul en suivant sa courbe) ; double-clic : coupe ou relance l'automation."
                        + (" La panique (X) la coupe." if key in MASTER_AUTOMATION_KEYS else ""))
                auto_vars[key] = FollowKnob(key, var, shown, factor, dec, unit)
            if key in MASTER_AUTOMATION_KEYS:        # (#378) le curseur suit la courbe du master ; son voyant d'automation est celui du fader (#469)
                master_names[key] = (name, label)
                vj_ui.setdefault("master_scales", {})[key] = scale
            name.bind("<Double-Button-1>", lambda e, v=var, d=default: v.set(d))
            Tooltip(name, tip + " Double-clic sur le nom : valeur d'origine.")
            if key not in gl.AUTOMATION_SPECS:
                Tooltip(scale, tip)
            knobs.append((key, var, factor, dec, shown, unit))
            return name, scale

        def toggle(f, key, text, tip, **grid) -> tk.Checkbutton:
            """Case a cocher liee a un reglage 0 / 1 (relue par `sync_master_panel` : la panique la decoche)."""
            var = tk.IntVar(value=int(round(float(params.get(key, 0.0)))))
            vars_[key] = var
            cb = tk.Checkbutton(f, text=text, variable=var, bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, selectcolor=a2w.GUI_BG, bd=0,
                                activebackground=a2w.GUI_PANEL_BG, activeforeground=a2w.GUI_FG,
                                command=lambda: params.__setitem__(key, float(var.get())))
            cb.grid(**grid)
            Tooltip(cb, tip)
            return cb

        def button(f, text, command=None, **grid) -> tk.Button:
            b = tk.Button(f, text=text, command=command, relief="flat", bd=0, padx=8, pady=2, cursor="hand2", bg=a2w.GUI_BG,
                          fg=a2w.GUI_FG, activebackground=SCENE_COLOR, activeforeground=BANNER_FG, font=("Segoe UI", 9, "bold"))
            b.grid(**grid)
            return b

        def radios(f, key, choices, row, col=0, span=6, tip="", on_change=None) -> tk.Frame:
            holder = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            holder.grid(row=row, column=col, columnspan=span, sticky="w", padx=6, pady=(2, 0))
            cur = params.get(key, 0)
            var = tk.StringVar(value=cur) if isinstance(cur, str) else tk.IntVar(value=int(round(float(cur))))
            vars_[key] = var
            for text, value in choices:
                rb = tk.Radiobutton(holder, text=text, variable=var, value=value, bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG,
                                    selectcolor=a2w.GUI_BG, activebackground=a2w.GUI_PANEL_BG,
                                    command=lambda k=key, v=var: (params.__setitem__(k, v.get() if isinstance(v.get(), str) else float(v.get())),
                                                                  on_change() if on_change else None))
                rb.pack(side="left", padx=2)
                if tip:
                    Tooltip(rb, tip)
            return holder

        def sym_menu(f, row: int) -> None:
            """Liste deroulante groupee des symetries (#267) : le libelle du bouton suit `comp_sym` (aussi quand la panique ou une memoire le change)."""
            var = tk.IntVar(value=int(round(float(params.get("comp_sym", 0.0)))))
            vars_["comp_sym"] = var
            names = {value: text for text, value in SYM_MODES}
            holder = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            holder.grid(row=row, column=0, columnspan=6, sticky="we", padx=6, pady=(2, 8))      # #471 : de l'air sous la liste (6 px de plus avant les curseurs)
            tk.Label(holder, text=ui_name("fx.symmetry"), bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, width=9, anchor="w").pack(side="left")
            shown = tk.StringVar(value=names.get(var.get(), "Aucune"))
            mb = tk.Menubutton(holder, textvariable=shown, indicatoron=True, relief="flat", bd=0, padx=8, pady=2, cursor="hand2", bg=a2w.GUI_BG,
                               fg=a2w.GUI_FG, activebackground=a2w.GUI_BG, activeforeground=a2w.GUI_FG, width=24, anchor="w")
            mb.pack(side="left", padx=4)
            menu = tk.Menu(mb, tearoff=0)
            mb["menu"] = menu

            def chosen() -> None:
                params["comp_sym"] = float(var.get())

            for title, items in SYM_GROUPS:
                if title:
                    skin.section_title(menu, title)
                for text, value in items:
                    menu.add_radiobutton(label=text, variable=var, value=value, command=chosen)
            var.trace_add("write", lambda *_a: shown.set(names.get(int(var.get() or 0), "Aucune")))
            Tooltip(mb, "Symetrie appliquee a toute l'image (fond et logo, sauf si « Logo hors symetrie » est coche) : miroirs, papillon, kaleidoscopes "
                        "(rosace a centre reglable, deux centres, spirale), nid d'abeille, nuage de clones. Toutes se replient en miroir : pas de couture.")

        def sym_types_window() -> None:
            """Fenetre « Types permis » de la symetrie auto (#325) : une case par type, ecrit `comp_auto_types` (cocher / decocher prend effet tout de suite)."""
            old = vj_ui.get("sym_types")
            try:
                if old is not None and old.winfo_exists():
                    old.lift()
                    return
            except tk.TclError:
                pass
            win = vj_ui["sym_types"] = tk.Toplevel(root)
            win.title("Symetrie auto : types permis")
            win.configure(bg=a2w.GUI_PANEL_BG)
            tk.Label(win, text="Types que la symetrie auto a le droit d'utiliser (tous les types, a toutes les phases).\nUn type decoche n'est jamais choisi ; rien de coche = les types d'origine.",
                     justify="left", anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG).pack(padx=14, pady=(12, 6), anchor="w")
            allowed = set(symetrie.parse_types(params.get("comp_auto_types", "")))
            boxes: dict = {}

            def write() -> None:
                params["comp_auto_types"] = symetrie.types_text([v for v, var in boxes.items() if var.get()])

            def preset(values) -> None:
                for v, var in boxes.items():
                    var.set(1 if v in values else 0)
                write()

            for title, items in SYM_GROUPS:
                if not title:
                    continue
                box = tk.LabelFrame(win, text=title, bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, bd=1)
                box.pack(fill="x", padx=14, pady=3)
                for text, value in items:
                    var = tk.IntVar(value=1 if value in allowed else 0)
                    boxes[value] = var
                    tk.Checkbutton(box, text=text, variable=var, command=write, bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, selectcolor=a2w.GUI_BG,
                                   activebackground=a2w.GUI_PANEL_BG, activeforeground=a2w.GUI_FG).pack(side="left", padx=4)
            bar = tk.Frame(win, bg=a2w.GUI_PANEL_BG)
            bar.pack(fill="x", padx=14, pady=(8, 12))
            tk.Button(bar, text="Types d'origine", command=lambda: preset(symetrie.DEFAULT_TYPES), padx=10).pack(side="left")
            tk.Button(bar, text="Tout cocher", command=lambda: preset(symetrie.SYM_TYPES), padx=10).pack(side="left", padx=6)
            tk.Button(bar, text="Fermer", command=win.destroy, padx=14).pack(side="right")
            win.bind("<Escape>", lambda e: win.destroy())
            win.transient(root)

        vj_ui["sym_types_window"] = sym_types_window

        MASTER_BAR_W = 120                          # largeur du voyant de valeur (px)
        MASTER_AUTO_ROWS = (("react_master", "Reac"), ("overlay_master", "Overlay"), ("bg_master", ui_name("ui.background")),
                            ("hue_master", ui_name("fx.hue")), ("fx_master", "Effets"),
                            *((key, name) for key, (name, _rest) in macros.MACROS.items()))

        def master_auto_window() -> None:
            """Fenetre « Master automations » (#378) : une ligne par master (case ~, bouton de courbe, valeur en direct). L'onglet Masters ne change pas, il garde son
            seul bouton « Auto... » ; une seule fenetre a la fois (la rappeler la remet devant), Echap la ferme."""
            old = vj_ui.get("master_auto")
            try:
                if old is not None and old.winfo_exists():
                    old.lift()
                    return
            except tk.TclError:
                pass
            win = vj_ui["master_auto"] = tk.Toplevel(root)
            win.title("Master automations")
            win.configure(bg=a2w.GUI_PANEL_BG)
            tk.Label(win, text="Chaque master peut suivre sa propre courbe. Elles restent quand une scene change, se rappellent avec les memoires de masters,\n"
                               "et la panique (X) les coupe. Le tempo se pose par tap ou en auto.", justify="left", anchor="w", bg=a2w.GUI_PANEL_BG,
                     fg=a2w.GUI_MUTED_FG).pack(padx=14, pady=(12, 6), anchor="w")
            grid = tk.Frame(win, bg=a2w.GUI_PANEL_BG)
            grid.pack(padx=14, pady=(0, 6), anchor="w")
            live: dict = {}
            for r, (key, name) in enumerate(MASTER_AUTO_ROWS):
                st = automation.state[key]
                lo, hi = gl.AUTOMATION_SPECS[key][1:3]
                tk.Label(grid, text=name, width=12, anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG).grid(row=r, column=0, sticky="w", padx=(0, 6), pady=2)

                def toggled(st=st) -> None:
                    if st["enabled"].get():
                        st["start"] = time.monotonic()

                check = tk.Checkbutton(grid, text="~", variable=st["enabled"], command=toggled)
                check.grid(row=r, column=1)
                Tooltip(check, "Fait varier ce master tout seul en suivant sa propre courbe. La panique (X) coupe cette case.")
                edit = tk.Button(grid, text=automation.curve_label, padx=3, pady=0, command=lambda k=key: automation.open_editor(k))
                edit.grid(row=r, column=2, padx=(4, 10))
                Tooltip(edit, "Ouvre l'editeur de courbe de ce master : forme libre ou preset, vitesse en secondes ou en mesures.")
                bar = tk.Canvas(grid, width=MASTER_BAR_W, height=10, bg=a2w.GUI_BG, highlightthickness=0)
                bar.grid(row=r, column=3, padx=(0, 6))
                shown = tk.StringVar(value="")
                tk.Label(grid, textvariable=shown, width=8, anchor="e", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG).grid(row=r, column=4)
                live[key] = (bar, shown, lo, hi)

            def tick() -> None:
                try:
                    if not win.winfo_exists():
                        return
                except tk.TclError:
                    return
                for key, (bar, shown, lo, hi) in live.items():
                    value = float(params.get(key, lo))
                    frac = min(max((value - lo) / (hi - lo), 0.0), 1.0)
                    bar.delete("all")
                    bar.create_rectangle(0, 0, int(MASTER_BAR_W * frac), 10, fill=SCENE_COLOR, width=0)
                    shown.set(f"{value:.0f}\u00b0" if key == "hue_master" else f"{value * 100:.0f} %")
                win.after(150, tick)

            tick()
            bar_row = tk.Frame(win, bg=a2w.GUI_PANEL_BG)
            bar_row.pack(fill="x", padx=14, pady=(4, 12))
            tk.Button(bar_row, text="Fermer", command=win.destroy, padx=14).pack(side="right")
            win.bind("<Escape>", lambda e: win.destroy())
            win.transient(root)

        vj_ui["master_auto_window"] = master_auto_window

        # ---- Masters
        def fill_0(f) -> None:
            for i, args in enumerate((
                    ("react_master", "Reac", 0, 200, 5, 100.0, "%", 100, "Master de l'audioreactivite : multiplie tout ce qui vient du son (basses, mediums, aigus, kick) "
                                                                        "pour tous les effets. 0 % = le visuel ne reagit plus a l'audio, 100 % = normal, 200 % = double."),
                    ("overlay_master", "Overlay", 0, 100, 5, 100.0, "%", 100, "Presence de l'overlay (logo, texte, contour, halo) : 100 % = normal, 0 % = invisible, "
                                                                              "les effets du fond continuent."),
                    ("bg_master", ui_name("ui.background"), 0, 100, 5, 100.0, "%", 100, "Luminosite du fond (video, spectre ou motif) : 100 % = normal, 0 % = fond noir, "
                                                                      "il ne reste que le logo."),
                    ("hue_master", ui_name("fx.hue"), 0, 360, 5, 1.0, "\u00b0", 0, "Teinte globale : fait tourner les couleurs de toute l'image (fond et logo). "
                                                                          "0 = couleurs d'origine, 180 = couleurs opposees."),
                    ("fx_master", "Effets", 0, 200, 5, 100.0, "%", 100, "Master des effets : multiplie l'intensite de TOUS les effets (deformations, "
                                                                        "halo, fonte, cellules, noise). 0 % = plus aucun effet, 100 % = normal."))):
                slider(f, i, *args)
            tap = button(f, "Tap tempo", do_tap, row=3, column=0, columnspan=2, sticky="w", padx=6, pady=(3, 0))
            Tooltip(tap, "Tape le rythme (au moins deux appuis, touche point dans la fenetre de rendu) : le master du tempo suit le BPM "
                         "(120 BPM = 100 %). Une pause de 2 s recommence.")
            one = button(f, "Temps 1", do_one, row=3, column=2, sticky="w", padx=2, pady=(3, 0))
            vj_ui["one"] = one
            Tooltip(one, "Appuie sur le premier temps de la mesure (touche virgule dans la fenetre de rendu) : le strobe auto tombe alors sur les 1 "
                         "et le VJ « en rythme » change de scene exactement sur un 1. La grille se recale seule sur les kicks et s'efface quand ils "
                         "disparaissent. Avec « Temps 1 auto », le 1 se pose aussi tout seul (reprise des kicks, drop) ; ton appui reste prioritaire.")
            bpm = vj_ui["bpm"] = FitLabel(f, text="\u2014 BPM", anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG)   # #467 : prend la largeur de sa cellule (deux colonnes), raccourcit son texte au lieu de depasser ; la largeur ne depend plus du texte
            bpm.grid(row=3, column=3, columnspan=2, sticky="we", padx=6, pady=(3, 0))
            Tooltip(bpm, "BPM : « 120 BPM auto » (detecte sur les kicks) ou « 120 BPM (tap) », suivi d'ou vient le 1 de la grille. Le texte est raccourci quand la place manque.")
            auto_btn = button(f, "Auto...", master_auto_window, row=3, column=5, sticky="e", padx=6, pady=(3, 0))
            auto_btn.configure(width=7)                          # largeur fixe : rien ne bouge (#378)
            vj_ui["master_auto_btn"] = auto_btn
            Tooltip(auto_btn, "Ouvre la fenetre des automations des masters : une courbe par master (Reac, Overlay, Background, Hue, Effets), "
                              "sauvegardee avec la salle et les memoires de masters. Le tempo se pose par tap ou en auto.")
            toggle(f, "bpm_auto", "Tempo auto", "Le master du tempo suit le BPM detecte a partir des kicks (120 BPM = 100 %). "
                                                 "Il faut des kicks reguliers : sans BPM fiable, le tempo ne bouge pas.",
                   row=4, column=0, columnspan=3, sticky="w", padx=6, pady=(3, 0))
            toggle(f, "one_auto", "Temps 1 auto", "Sans appui sur « Temps 1 », le 1 de la phrase se pose seul : sur le premier kick d'une reprise "
                                                  "(apres un vide) et sur le kick qui revient au drop. Il sert au strobe auto, au VJ en rythme, a l'onde de choc "
                                                  "sur le 1 et aux fins de cycles 8 / 16 / 32. Une grille posee a la main n'est jamais deplacee.",
                   row=4, column=3, columnspan=2, sticky="w", padx=6, pady=(3, 0))
            toggle(f, "gpu_cap", "Securite GPU", "Quand le VJ enchaine une scene, ses effets couteux (cellules, halo, fonte) sont coupes si, ajoutes a la charge mesuree "
                                                  "du GPU, ils ne tiendraient plus dans le budget d'une image. Une scene choisie a la main n'est jamais touchee.",
                   row=5, column=0, columnspan=3, sticky="w", padx=6, pady=(3, 0))

            toggle(f, "text_ola_on", "Letter wave", "Texte de l'overlay : les lettres s'eteignent puis se rallument de gauche a droite, en boucle. "
                                                          "Meme reglage que la case de l'onglet Logo (source Texte seulement). La panique (X) la coupe.",
                   row=6, column=0, columnspan=3, sticky="w", padx=6, pady=(3, 0))
            toggle(f, "text_fill_on", "Letter fill", "Texte de l'overlay : l'interieur des lettres est colonise par un motif organique "
                                                                  "(reaction-diffusion, luminosite seulement). Meme reglage que la case de l'onglet Logo "
                                                                  "(source Texte seulement). La panique (X) le coupe.",
                   row=6, column=3, columnspan=2, sticky="w", padx=6, pady=(3, 0))

            # macros d'ambiance (#86) : sous les masters, les reperes du haut ne bougent pas
            title = tk.Label(f, text="MACROS", anchor="w", bg=a2w.GUI_PANEL_BG, fg=SCENE_COLOR, font=("Segoe UI", 9, "bold"))
            title.grid(row=7, column=0, columnspan=6, sticky="w", padx=6, pady=(10, 2))
            Tooltip(title, "Six ambiances qui deplacent plusieurs reglages a la fois, par-dessus la scene : a leur place de repos, l'image est exactement celle de la "
                           "scene. Elles restent quand la scene change ; la panique (X) les remet au repos.")
            tips = {"macro_energy": "Energie : a gauche calme et lent, au milieu la scene telle quelle, a droite effets, reactivite et vitesse pousses.",
                    "macro_chaos": "Chaos : les couleurs, les effets, la rotation... se promenent au hasard autour de la scene, de plus en plus loin et de plus en plus vite.",
                    "macro_warmth": "Chaleur des couleurs : a gauche froid, au milieu celles de la scene, a droite chaud.",
                    "macro_symmetry": "Symetrie : miroir, quatre quadrants, puis kaleidoscope de plus en plus fin. Une scene deja symetrique se resserre.",
                    "macro_tightness": "Fidelite au son : a gauche un mouvement lisse et libre, a droite seules les attaques ressortent, nettes.",
                    "macro_darkness": "Obscurite : l'image s'eteint sauf ses zones claires, qui ressortent un peu plus sur les kicks."}
            for i, (key, (name, rest)) in enumerate(macros.MACROS.items()):
                slider(f, (8 + i % 3, 3 * (i // 3)), key, name, 0, 100, 1, 100.0, "%", rest * 100, tips[key])

            lock = button(f, ui_name("ui.lock"), toggle_scene_lock, row=5, column=3, columnspan=2, sticky="w", padx=6, pady=(3, 0))
            vj_ui["lock"] = lock
            update_lock_button()
            Tooltip(lock, "Verrou de scene : gele la scene courante. Le VJ se met en pause et ni les touches de scene, F1..F9, la fleche "
                          "droite ni les tirages ne la changent ; les masters restent actifs. Touche K dans la fenetre de rendu.")

        new_tab("Masters", fill_0)

        # ---- Live : strobe, verrou, montee / drop
        def fill_1(f) -> None:
            """Trois sections repliables (#454), regroupees par fonction : Build and Drop, Strobe, Lightning. La section du mode actif est ouverte ; Lightning est grisee
            (jamais retiree : rien ne se decale) quand le mode est Strobe."""
            params["strobe_mode"] = "manual"              # plus de choix de mode : le bouton fait un eclair, « Strobe auto » decide seul
            lightning_title = ui_name("fx.lightning")

            def fill_build(b) -> None:
                rowb = tk.Frame(b, bg=a2w.GUI_PANEL_BG)
                rowb.grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 6))              # #472 : de l'air sous le bouton Build-up
                bb = button(rowb, build_text(), start_build, row=0, column=0, sticky="w", padx=6, pady=(3, 0))
                vj_ui["build"] = bb
                Tooltip(bb, "Montee : en quelques secondes, la reactivite, le strobe (de 0,5 a 16 Hz, lent au depart) et la teinte (jusqu'a +120 degres) montent progressivement. "
                            "Un deuxieme appui (ou Drop) relache d'un coup : impact du Drop et retour aux reglages normaux.")
            
                drop = button(rowb, "Drop", do_drop, row=0, column=1, sticky="w", padx=6, pady=(3, 0))
                Tooltip(drop, "Drop : un impact qui change a chaque fois (onde de choc geante, coup de zoom, fracture, negatif ou blackout + explosion de couleur, jamais deux fois "
                              "le meme de suite) + une rafale d'effets d'environ 1,5 s. Marche aussi sans montee en cours ; relache la montee s'il y en a une. "
                              "Mode Foudre : pas de flash blanc, grande decharge a la place.")
            
                slider(b, (1, 0), "build_time", "Duree", 2, 60, 1, 1.0, " s", 16, "Duree de la montee, en secondes : reactivite, strobe (de 0,5 a 16 Hz, lent au depart) et teinte montent sur cette duree, puis restent au maximum jusqu'au drop (bouton Drop, 2e appui sur Montee, ou drop detecte en mode Montee / drop auto).")
            
                slider(b, (2, 0), "drop_amount", "Drop", 0, 150, 5, 100.0, "%", 100,
                       "Force de l'impact du Drop (0 % = aucun effet, 100 % = normal, jusqu'a 150 %). Double-clic sur le nom : retour a 100 %.")
            

            def fill_strobe(b) -> None:
                # deux interrupteurs independants, cote a cote (#472) : Strobe (eclairs blancs) et Lightning (arbre de lumiere fractal sur les kicks)
                rowk = tk.Frame(b, bg=a2w.GUI_PANEL_BG)
                rowk.grid(row=0, column=0, columnspan=6, sticky="w", padx=6, pady=(2, 0))
                for col_, (key_, label_, tip_) in enumerate((
                        ("strobe_enabled", "Strobe", "Strobe : des eclairs blancs (le bouton, Strobe auto, la Montee et le Drop). Independant de Lightning : allume les deux, l'un, l'autre ou aucun."),
                        ("lightning_enabled", ui_name("fx.lightning"), "Lightning : un arbre de lumiere fractal qui part du centre sur chaque kick, s'amplifie d'un kick a l'autre et s'eteint sans kick. "
                                                                  "Seul, il suit aussi le bouton, Strobe auto, la Montee et le Drop ; avec le Strobe allume, ceux-ci ne pilotent que le flash du Strobe "
                                                                  "et Lightning continue de tourner seul, sur les kicks."))):
                    cb_ = toggle(rowk, key_, label_, tip_, row=0, column=col_, sticky="w", padx=(0, 14))
                    cb_.configure(command=lambda k=key_: (params.__setitem__(k, float(vars_[k].get())), sync_kind(k if vars_[k].get() else None)))

                rowa = tk.Frame(b, bg=a2w.GUI_PANEL_BG)
                rowa.grid(row=1, column=0, columnspan=6, sticky="w", pady=(0, 6))              # #472 : de l'air sous la ligne Strobe auto
                sb = button(rowa, strobe_text(), row=0, column=0, sticky="w", padx=6, pady=(3, 0))
                vj_ui["strobe"] = sb
                sb.bind("<ButtonPress-1>", lambda e: (gl.strobe_press(params), sb.configure(text=strobe_text())), add="+")
                sb.bind("<ButtonRelease-1>", lambda e: (gl.strobe_release(params), sb.configure(text=strobe_text())), add="+")
                Tooltip(sb, "Strobe : eclair blanc court a la demande, tant que c'est maintenu. Touche S dans la fenetre de rendu.")
            
                toggle(rowa, "strobe_auto", "Strobe auto", "Le strobe decide seul quand eclairer, sans aucun reglage : jamais en silence, en ambiance ni en cassure ; "
                                                        "un accent discret de temps en temps en groove (sur le « 1 » si la grille est connue, sinon sur une frappe des "
                                                        "aigus) ; une cadence qui accelere pendant une montee ; un gros eclair au drop ; un eclair a chaque kick au pic. "
                                                        "La montee et le drop partent aussi tout seuls (montee quand l'energie monte ou que les basses disparaissent, gros eclair au drop). "
                                                        "Le limiteur de securite (10 eclairs par seconde, rafales de 8 s) reste applique.",
                       row=0, column=1, sticky="w", padx=6, pady=(3, 0))
            
                dark = slider(b, (2, 0), "strobe_dark", ui_name("fx.dark"), 5, 100, 5, 15.0, "%", 100,
                              "Les eclairs ne blanchissent que les parties SOMBRES de l'image : seuil de luminosite (100 % = toute l'image, plus bas = seulement ce qui est plus "
                              "sombre que ce seuil, les parties claires ne bougent pas). S'applique a tous les eclairs : le bouton, ceux de la montee et le strobe auto "
                              "(dont l'accent discret de groove est deja limite a 50 %). Defaut 15 %. Double-clic sur le nom : retour a 15 %. Sans objet en mode Foudre.")
            
                # #488 : taille FIXE (60 colonnes, 2 lignes) : la largeur demandee par le texte du voyant (qui change a chaque eclair) elargissait les colonnes de la section et le curseur Dark, etire, la suivait
                sinfo = tk.Label(b, text="strobe auto : -", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG, anchor="nw", justify="left", wraplength=420, width=60, height=2)
            
                sinfo.grid(row=3, column=0, columnspan=6, sticky="w", padx=6, pady=(6, 0))
                vj_ui["strobe_info"] = sinfo
                Tooltip(sinfo, "Strobe auto : la raison de son dernier eclair (accent de groove, kick au pic, drop, montee...). Mode Foudre : profondeur et charge de l'arbre.")
            
                vj_ui["strobe_widgets"] = [*dark]

            def fill_lightning(b) -> None:
                reach = slider(b, (2, 0), "foudre_reach", "Portee", 40, 150, 5, 100.0, "%", 100,
                               "Foudre : jusqu'ou vont les branches (100 % = jusqu'au bord de l'image).")
                amount = slider(b, (3, 0), "foudre_amount", "Intensite", 0, 150, 5, 100.0, "%", 70,
                                "Foudre : intensite de la lumiere (le plafond reste sous le blanc plein ecran).")
                crow = tk.Frame(b, bg=a2w.GUI_PANEL_BG)
                crow.grid(row=1, column=0, columnspan=6, sticky="w", padx=6, pady=(3, 0))
                cname = tk.Label(crow, text="Couleur", width=9, anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG)
                cname.pack(side="left")
                cvar = tk.StringVar(value=str(params.get("foudre_color", "#3a7bff")))
                vj_ui["foudre_color"] = cvar
                def pick_color() -> None:
                    chosen = colorchooser.askcolor(color=params["foudre_color"], title="Couleur de la foudre")
                    if chosen and chosen[1]:
                        cvar.set(chosen[1])

                swatch = skin.ColorChip(crow, cvar.get(), pick_color)         # pastille ronde (#422) : un clic ouvre le selecteur
                swatch.pack(side="left")
                Tooltip(swatch, "Couleur du halo de la foudre (le coeur est toujours blanc).")
                centry = tk.Entry(crow, textvariable=cvar, width=8, font=("Segoe UI", 9))
                centry.pack(side="left", padx=(6, 0))

                def color_written(*_a) -> None:
                    text = cvar.get().strip().lstrip("#")
                    if len(text) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in text):             # seule une valeur complete est poussee
                        params["foudre_color"] = "#" + text.lower()
                        swatch.configure(bg=params["foudre_color"])

                cvar.trace_add("write", color_written)
                # ---- Style de la foudre (#399) : liste avec une vignette par style (comme la liste « Champ » du stochastique), puis psychedelique, respiration, lumiere sur le fond
                srow = tk.Frame(b, bg=a2w.GUI_PANEL_BG)
                srow.grid(row=0, column=0, columnspan=6, sticky="w", padx=6, pady=(6, 0))
                sname = tk.Label(srow, text="Style", width=9, anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG)
                sname.pack(side="left")
                svar = tk.StringVar(value=str(params.get("foudre_style", foudre_styles.DEFAULT)))
                vars_["foudre_style"] = svar
                icons_ = {v: _foudre_icon(srow, v) for v in foudre_styles.VALUES}
                with_icons = all(icons_.values())
                smb = tk.Menubutton(srow, relief="flat", borderwidth=0, highlightthickness=0, anchor="w", compound="left", padx=6, pady=2, indicatoron=0, cursor="hand2",
                                    bg=a2w.GUI_BG, fg=a2w.GUI_FG, activebackground=a2w.GUI_BG, activeforeground=a2w.GUI_FG,
                                    width=FOUDRE_MENU_PX if with_icons else FOUDRE_MENU_CHARS)
                smb._noskin = True                                  # dessinee ici (le skin en ferait un champ de liste sans image)
                smenu = tk.Menu(smb, tearoff=0)
                for value, lab, _i, _d in foudre_styles.STYLES:
                    extra = {"image": icons_[value], "compound": "left"} if with_icons else {}
                    smenu.add_radiobutton(label=f"  {lab}", value=value, variable=svar, **extra)
                smb.configure(menu=smenu)

                def style_shown(*_a) -> None:
                    value = svar.get()
                    params["foudre_style"] = value if value in foudre_styles.VALUES else foudre_styles.DEFAULT
                    smb.configure(text=f"  {foudre_styles.label(value)}  \u25be", image=(icons_.get(value) or "") if with_icons else "")
                svar.trace_add("write", style_shown)
                style_shown()
                smb.pack(side="left", padx=4)
                smb._tip_text = "Style de la foudre : " + " ; ".join(f"{lab} = {desc}" for _v, lab, _i, desc in foudre_styles.STYLES) + "."
                Tooltip(smb, smb._tip_text)
                vj_ui["foudre_style_menu"] = smb                    # sonde des tests
                psy = slider(b, (4, 0), "foudre_psy", "Psychedelic", 0, 100, 5, 100.0, "%", 80,
                             "Foudre : 0 % = la couleur unique, 100 % = teinte qui court le long des branches (sans effet sur Classic).")
                breath = slider(b, (5, 0), "foudre_breath", "Breath", 0, 200, 5, 100.0, "%", 100,
                                "Foudre : respiration avec la musique. Les basses gonflent l'epaisseur, la lueur et la taille ; un pouls par temps et un grand souffle par phrase ; 0 % = aucune (sans effet sur Classic).")
                spill = slider(b, (6, 0), "foudre_spill", "Spill", 0, 100, 5, 100.0, "%", 60,
                               "Foudre : part de la lumiere et de la deformation qui agit sur le fond (sans effet sur Classic).")
            
                vj_ui["foudre_widgets"] = [*reach, *amount, cname, swatch, centry, smb, *psy, *breath, *spill]

            fold(f, 0, "Build and Drop", fill_build, active=lambda: changed("build_time", "drop_amount"), opened=True, top=True)
            fold(f, 2, "Strobe", fill_strobe, active=lambda: changed("strobe_enabled", "lightning_enabled", "strobe_auto", "strobe_dark"), opened=strobe_flash_on(params) or not lightning_on(params), top=True)
            fold(f, 4, lightning_title, fill_lightning,
                 active=lambda: changed("foudre_reach", "foudre_amount", "foudre_color", "foudre_style", "foudre_psy", "foudre_breath", "foudre_spill"),
                 opened=lightning_on(params), top=True)
            sync_kind()

        new_tab("Live", fill_1)

        # ---- Son : detecteur (kick, phases), ce que le son pilote en trois blocs lisibles (#250), entree audio et synchro (cadre persistant `tab_sync`, pose ici)

        def fill_2(f) -> None:
            # #326 : UNE seule zone defilante pour tout l'onglet, celle de l'entree audio / synchro (`tab_sync`, enfant de la barre, posee ici). Une zone
            # imbriquee dans celle de l'onglet debordait : un widget n'est coupe que par son parent Tk, pas par le canvas dans lequel `pack(in_=)` le place.
            # Le haut de l'onglet est donc construit DANS `tab_sync`, au-dessus des lignes de l'entree audio (decalees d'une rangee).
            for w_ in tab_sync.grid_slaves():
                w_.grid_configure(row=int(w_.grid_info()["row"]) + 1)
            top = tk.Frame(tab_sync, bg=a2w.GUI_PANEL_BG)
            top.grid(row=0, column=0, columnspan=6, sticky="we")
            top.columnconfigure(1, weight=1)
            top.columnconfigure(4, weight=1)
            slider(top, 0, "sensitivity", "Kick", 0.25, 4.0, 0.05, 1.0, "", 1.0,
                   "Sensibilite du detecteur de kick (comme les fleches haut / bas dans la fenetre de rendu) : plus haut = detecte des kicks plus faibles.", dec=2)
            led = vj_ui["led"] = tk.Label(top, text=" \u25cf kick ", bg=a2w.GUI_BG, fg=a2w.GUI_MUTED_FG, font=("Segoe UI", 9, "bold"))
            led.grid(row=1, column=2, sticky="w", padx=6)
            Tooltip(led, "Voyant : s'allume a chaque kick detecte.")
            sil = tk.IntVar(value=int(float(params["auto_phase"]) >= 0.5))
            cb = tk.Checkbutton(top, text=ui_name("ui.auto_phases"), variable=sil, bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, selectcolor=a2w.GUI_BG,
                                activebackground=a2w.GUI_PANEL_BG, command=lambda: params.__setitem__("auto_phase", float(sil.get())))
            cb.grid(row=1, column=0, columnspan=2, sticky="w", padx=6)
            vars_["auto_phase"] = sil
            Tooltip(cb, "Le visuel suit les phases du morceau tout seul, sans reglage : le silence et les passages calmes ralentissent tres doucement les "
                        "animations (le visuel ne s'eteint jamais), la montee et le pic donnent plus de reactivite et d'effets, la cassure ralentit. "
                        "Les phases sont reconnues a l'energie, aux kicks et a la repartition des frequences ; les seuils s'adaptent au morceau et au micro. "
                        "C'est aussi elles qui lancent la Montee (phase montee) et le Drop (passage au pic) automatiques : flash et retour au normal.")
            phase = tk.Label(top, text="phase : -", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, anchor="w", font=("Segoe UI", 13, "bold"))
            phase.grid(row=1, column=3, columnspan=3, sticky="w", padx=6)
            vj_ui["phase"] = phase
            calm_name, _calm_scale = slider(top, (0, 3), "calm_react", "Reactivite IDLE", 0.25, 4.0, 0.05, 1.0, "", 1.0,
                                            "Reactivite du mode IDLE (le calme) : vitesse a laquelle le visuel passe en ambiance ou en silence quand la musique baisse ou "
                                            "s'arrete. Plus haut = plus vite, avec des seuils plus hauts : a monter avec un micro (bruit de salle), a laisser a 1 ou "
                                            "baisser avec une carte son. Sans rapport avec la sensibilite du kick.", dec=2)
            calm_name.configure(width=15)                       # libelle plus long que les 9 colonnes des autres curseurs ; sur la rangee du Kick : l onglet n a pas de hauteur de reste

            def block(row: int, key: str, title: str, tip: str) -> None:
                """Un bloc d'information : titre en gras, puis un element par ligne, couleur et taille normales (pas le gris attenue)."""
                box_ = tk.Frame(top, bg=a2w.GUI_PANEL_BG)
                box_.grid(row=row, column=0, columnspan=6, sticky="we", padx=6, pady=(6, 0))
                head = tk.Label(box_, text=title, bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, anchor="w", font=("Segoe UI", 10, "bold"))
                head.pack(side="top", anchor="w")
                body = tk.Label(box_, text="-", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, anchor="w", justify="left", wraplength=420, font=("Segoe UI", 10))
                body.pack(side="top", anchor="w", padx=(10, 0))
                vj_ui[key] = body
                vj_ui[key + "_title"] = head
                Tooltip(box_, tip)
                Tooltip(head, tip)
                Tooltip(body, tip)

            block(2, "sources", "Sources", "Partie du son qui pilote le fond et le logo (menus « reagit a » de l'onglet Effets). Sur Auto, elle change avec la phase : "
                                           "groove = fond sur les basses et logo sur les aigus, montee = mediums et frappes, cassure = seul le logo reagit, pic = tout sur le kick. "
                                           "Les dernieres lignes disent ce qui fait bouger chaque effet (ondulation, choc, glitch, aberration) : en auto chaque effet a sa propre source, et ceux qui n'ont rien a dire restent au repos.")
            block(3, "phase_fx", "Effets des phases", "Ce que la phase du morceau change a tes reglages en ce moment (multiplicateurs lisses) : vitesse des animations, reactivite au son, "
                                                       "intensite des effets, luminosite du fond et derive de teinte. x1,00 = rien ne change.")
            block(4, "phase_why", "Mesures", "Ce que le detecteur de phases mesure, pour comprendre (ou regler) sa decision : kicks par seconde (>= 1,2 = groove), "
                                             "energie par rapport a la moyenne des passages a kicks (x1,2 ou plus = pic), et gain des mediums + aigus sur 8 s et 20 s "
                                             "(montee quand ca grimpe vite, x1,5 en 8 s ou x1,8 en 20 s).")
            outer = getattr(tab_sync, "_scroll_outer", tab_sync)           # entree audio + synchro : construits avec la fenetre, poses ici
            skin.apply(top)                                                   # `top` n'est plus sous `f` : build_current ne l'habille pas
            outer.pack(in_=f, side="top", fill="both", expand=True)
            outer.lift()

        new_tab(ui_name("tab.sound"), fill_2, scroll=False)  # #326 : la zone defilante de l'onglet est celle de `tab_sync` (haut + entree audio + synchro), comme Affichage
        # ---- Composition : symetries et deformations
        def sub_frame(f, row: int) -> tk.Frame:
            """Un bloc d une page a deux sections : meme grille de colonnes que l onglet."""
            sub = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            sub.grid(row=row, column=0, columnspan=6, sticky="we")
            sub.columnconfigure(1, weight=1)
            sub.columnconfigure(4, weight=1)
            return sub

        # ---- Sections repliables de l'onglet Look (#328) : deux blocs (Shape, Color) et quatre sections rangees en bas, fermees par defaut
        folds: dict = vj_ui.setdefault("folds", {})            # titre -> {"open", "head" (bouton), "body" (cadre), "active" (fonction)}
        FOLD_ACCENT = "#f2b84b"

        def changed(*keys) -> bool:
            """Vrai si l'un de ces reglages n'est plus a sa valeur d'origine (point ambre d'un bloc ou d'une section repliee)."""
            return any(params.get(k) != gl.DEFAULT_PARAMS[k] for k in keys)

        def fold_text(title: str) -> str:
            st = folds[title]
            dot = " \u25cf" if (not st["open"]) and st["active"]() else ""
            return ("\u25be " if st["open"] else "\u25b8 ") + title + dot

        def fold_refresh() -> None:
            for title, st in folds.items():
                try:
                    want = fold_text(title)
                    if st["head"].cget("text") != want:
                        st["head"].configure(text=want, fg=FOLD_ACCENT if "\u25cf" in want else a2w.GUI_FG)
                except tk.TclError:
                    pass

        vj_ui["fold_refresh"] = fold_refresh

        def fold(f, row: int, title: str, build, active=None, opened: bool = False, top: bool = False) -> tk.Frame:
            """Rangee-titre repliable (#328) : un bouton plat « v / > Titre » sur toute la largeur, puis le corps (cadre de meme grille que l'onglet).
            Replie = `grid_remove` : les widgets existent toujours (variables, suivi des automations, etat grise). Un point ambre sur le titre dit
            qu'un reglage de la section n'est plus a son defaut (`active`). Etat garde pour la session ; une section se range EN BAS de son bloc."""
            old = folds.get(title)
            was = bool(old["open"]) if old else opened
            head = tk.Button(f, anchor="w", relief="flat", bd=0, padx=8, pady=3 if top else 1, cursor="hand2", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG,
                             activebackground=a2w.GUI_BG, activeforeground=a2w.GUI_FG, font=("Segoe UI", 10, "bold") if top else ("Segoe UI", 9))
            head.grid(row=row, column=0, columnspan=6, sticky="we", padx=2, pady=(6 if top else 3, 0))
            body = sub_frame(f, row + 1)
            build(body)
            st = folds[title] = {"open": was, "head": head, "body": body, "active": active or (lambda: False)}

            def toggle_fold() -> None:
                st["open"] = not st["open"]
                if st["open"]:
                    body.grid()
                else:
                    body.grid_remove()
                fold_refresh()

            head.configure(command=toggle_fold)
            if not was:
                body.grid_remove()
            fold_refresh()
            return body


        def fill_shape_rare(b) -> None:

            slider(b, (0, 0), "comp_rot", "Rotation", -90, 90, 1, 1.0, "\u00b0/s", 0, "Rotation de la symetrie, en degres par seconde.")
            slider(b, (0, 3), "comp_pix", ui_name("fx.pixelate"), 0, 100, 1, 100.0, "%", 0, "Pixelisation de toute l'image : 0 = aucune, puis des blocs de 2 px (debut du curseur) a 8 px (fin), en echelle logarithmique. Meme taille a l'ecran quelle que soit la resolution.")
            slider(b, (1, 0), "comp_amount", "Intensite", 0, 100, 1, 100.0, "%", 100,
                   "Intensite de la symetrie : 0 = image naturelle, 100 = symetrie pleine. Entre les deux, le fond dessine la forme sans qu'on sente la coupe.")
            slider(b, (1, 3), "comp_tile", "Taille", 0, 100, 1, 100.0, "%", 30,
                   "Nid d'abeille : taille des cellules. Nuage de clones : nombre de copies (petit = beaucoup, grand = peu).")

        def fill_shape_auto(b) -> None:

            slider(b, (0, 0), "comp_auto_bars", "Mesures", 1, 16, 1, 1.0, "", 4, "Symetrie auto : nombre de mesures (4 temps) entre deux changements. Un drop change tout de suite.")
            slider(b, (0, 3), "comp_fade", "Fondu", 0.2, 4.0, 0.1, 1.0, " s", 1.5, "Symetrie auto : duree du fondu entre deux types, en secondes.", dec=1)
            radios(b, "comp_auto_when", (("Mesure", "bar"), ("Drop seul", "drop"), ("Jamais", "never")), row=1, col=0, span=4,
                   tip="Symetrie auto : moment du changement. Mesure = toutes les N mesures et sur un drop (comme avant) ; Drop seul = uniquement sur un drop ; "
                       "Jamais = la symetrie de depart reste (l'auto ne change plus).")
            sym_types_btn = button(b, "Types", sym_types_window, row=2, column=0, columnspan=2, sticky="w", padx=6, pady=(3, 0))      # #471 : sur sa ligne, a gauche comme les autres boutons de l'onglet, sans « ... »
            Tooltip(sym_types_btn, "Choisir les types de symetrie que l'auto a le droit d'utiliser (exclure un type qui ne plait pas, ou en ajouter un hors des phases d'origine).")

        def fill_shape(b) -> None:

            sym_menu(b, row=0)
            slider(b, (1, 0), "comp_seg", "Segments", 2, 24, 1, 1.0, "", 6, "Nombre de segments du kaleidoscope, de la rosace, des deux centres et de la spirale.")
            slider(b, (1, 3), "comp_trail", ui_name("fx.trails"), 0, 97, 1, 100.0, "%", 0, "Trainee : l'image precedente s'estompe lentement (feedback). 0 = aucune.")
            slider(b, (2, 0), "comp_warp", ui_name("fx.warp"), 0, 100, 1, 100.0, "%", 0, "Deformation globale : ondes lentes sur tout le cadre.")
            toggle(b, "comp_logo_free", "Logo hors symetrie", "Le fond se plie, le logo reste intact (la pixelisation, la deformation et le drop le touchent toujours). "
                                                              "La panique (X) la decoche.", row=2, column=3, columnspan=3, sticky="w", padx=6, pady=(3, 0))
            toggle(b, "comp_auto", "Symmetry auto", "Le type de symetrie change tout seul, a la mesure ou sur un drop, choisi selon la phase du morceau "
                                                    "(calme = miroirs, groove = quadrants et pavages, montee = rosace qui s'ouvre, pic = kaleidoscope serre), "
                                                    "avec un fondu. La symetrie choisie plus haut sert de depart. La panique (X) la coupe.",
                   row=3, column=0, columnspan=3, sticky="w", padx=6, pady=(3, 0))
            fold(b, 4, "Shape settings", fill_shape_rare, active=lambda: changed("comp_rot", "comp_pix", "comp_amount", "comp_tile"))
            fold(b, 6, "Auto symmetry settings", fill_shape_auto, active=lambda: float(params.get("comp_auto", 0.0)) >= 0.5)

        # ---- Auto : cycle de teinte, respiration
        def fill_color_breath(b) -> None:

            slider(b, (0, 0), "breath_period", "Periode", 2, 30, 1, 1.0, " s", 8, "Periode de la respiration, en secondes.")
            slider(b, (0, 3), "breath_beats", "Temps", 0, 64, 1, 1.0, "", 0,
                   "Periode de la respiration lente (« Periode » ci-dessus) en TEMPS de la pulsation : un cycle dure ce nombre de temps de la musique (16 = quatre mesures), quel que soit le BPM. 0 = la periode en secondes ci-dessus. "
                   "Demande une pulsation calee ou libre.")

        def fill_color_beat(b) -> None:

            # Teinte au rythme (#302) : la teinte de toute l'image saute d'un coup sur la grille du temps
            toggle(b, "hue_beat_on", ui_name("fx.beat_hue"), "La teinte de toute l'image (fond et logo) change d'un coup a chaque top de la grille du temps (« Temps 1 » : "
                                                         "pose a la main ou automatique). Sans grille, la teinte reste ou elle est. La panique (X) la coupe.",
                   row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(6, 0))
            radios(b, "hue_beat_every", (("Temps", "beat"), ("1/2 mesure", "half"), ("Mesure", "bar")), row=0, col=2, span=4,
                   tip="Rythme du changement : a chaque temps, tous les 2 temps (1/2 mesure : temps 1 et 3) ou tous les 4 temps (mesure : temps 1).")
            step_w = slider(b, (2, 0), "hue_beat_step", "Pas", 0, 360, 5, 1.0, "°", 60, "Mode pas fixe : degres de teinte ajoutes a chaque top.")
            a_w = slider(b, (2, 3), "hue_beat_a", ui_name("fx.hue_a"), 0, 360, 5, 1.0, "°", 0, "Mode aller-retour : premiere teinte (degres).")
            b_w = slider(b, (3, 3), "hue_beat_b", ui_name("fx.hue_b"), 0, 360, 5, 1.0, "°", 180, "Mode aller-retour : seconde teinte (degres).")
            def grey_beat_sliders() -> None:
                pingpong = str(params.get("hue_beat_mode", "step")) == "pingpong"
                for widgets, used in ((step_w, not pingpong), (a_w, pingpong), (b_w, pingpong)):
                    widgets[1].configure(state="normal" if used else "disabled")
            radios(b, "hue_beat_mode", (("Pas fixe", "step"), ("Back and forth", "pingpong")), row=1, col=0, span=6, on_change=grey_beat_sliders,
                   tip="Mode du changement : un pas fixe de plus a chaque top, ou deux teintes (A et B) qui s'alternent.")
            grey_beat_sliders()

        def fill_color(b) -> None:

            slider(b, (0, 0), "hue_cycle", ui_name("fx.hue_cycle"), -90, 90, 1, 1.0, "\u00b0/s", 0, "La teinte tourne toute seule, en degres par seconde (0 = fixe, negatif = sens inverse).")
            slider(b, (0, 3), "hue_spectrum", ui_name("fx.audio_hue"), 0, 100, 1, 100.0, "%", 0, "La teinte suit la musique : les graves gardent les couleurs chaudes d'origine, les aigus les tirent vers le froid (0 = aucun effet).")
            slider(b, (1, 0), "breath_overlay", ui_name("fx.breath_overlay"), 0, 100, 1, 100.0, "%", 0, "Respiration de l'overlay : sa presence oscille doucement (0 = aucune).")
            slider(b, (1, 3), "breath_bg", ui_name("fx.breath_bg"), 0, 100, 1, 100.0, "%", 0, "Respiration du fond, en opposition de phase avec l'overlay (0 = aucune).")
            slider(b, (2, 0), "breath_pulse", ui_name("fx.pulse"), 0, 100, 1, 100.0, "%", 0,
                   "Respiration sur la pulsation : la presence de l'overlay, la luminosite du fond et sa derive suivent le temps (creux entre deux temps, sommet sur le temps) et le corps des basses. "
                   "Courbe douce, pas un clignotement. Demande une pulsation calee (voyant de l'onglet Affichage) ; sinon elle suit seulement les basses. 0 = aucune.")
            slider(b, (2, 3), "trans_time", "Transition", 0, 3, 0.1, 1.0, " s", 0.8, "Duree de la transition quand la scene change (VJ, touche, tirage) : l'ancienne image se fond dans la nouvelle. "
                                                                          "0 = pas de transition (flash blanc quand c'est le VJ, rien a la main).", dec=1)
            radios(b, "trans_kind", (("Crossfade", "fade"), ("Zoom", "zoom")), row=3, col=0, span=6,
                   tip="Style de la transition : fondu enchaine, ou zoom (l'ancienne image fonce vers l'ecran en separant ses couleurs).")
            fold(b, 4, "Breathing timing", fill_color_breath, active=lambda: float(params.get("breath_beats", 0)) > 0)
            fold(b, 6, "Hue on beat", fill_color_beat, active=lambda: float(params.get("hue_beat_on", 0.0)) >= 0.5)

        def fill_look(f) -> None:
            fold(f, 0, "Shape", fill_shape, active=lambda: changed(*("comp_sym", "comp_seg", "comp_trail", "comp_warp", "comp_logo_free", "comp_auto", "comp_rot", "comp_pix", "comp_amount", "comp_tile")), opened=True, top=True)
            fold(f, 2, "Color", fill_color, active=lambda: changed(*("hue_cycle", "hue_spectrum", "breath_overlay", "breath_bg", "breath_pulse", "trans_time", "trans_kind", "breath_period", "breath_beats", "hue_beat_on")), opened=True, top=True)

        new_tab("Look", fill_look)

        # ---- Memoires de masters
        def fill_5(f) -> None:
            f = sub_frame(f, 0)
            armed = {"on": False}
            slot_btns: list = []

            def slot_label(i: int) -> str:
                slot = master_book.get(i)
                return f"{i + 1}  {slot['name'] if len(slot['name']) <= 12 else slot['name'][:11] + '.'}" if slot else f"{i + 1}  \u2014"

            def save_slot(i: int) -> None:
                slot = master_book.get(i)
                name = scene_ui["ask_name"]("Memoire de masters", "Nom de la memoire :", slot["name"] if slot else f"Memoire {i + 1}")
                if name is None:
                    return
                master_book.save(i, name, params)
                slot_btns[i].configure(text=slot_label(i))
                scene_msg.set(f"Masters enregistres dans la memoire {i + 1}")

            def slot_click(i: int) -> None:
                if armed["on"]:
                    armed["on"] = False
                    arm.configure(text="Sauver")
                    save_slot(i)
                    return
                slot = master_book.get(i)
                if slot is None:
                    scene_msg.set(f"Memoire {i + 1} vide : clique Sauver puis une memoire (ou clic droit)")
                    return
                params.update(slot["values"])
                if slot.get("automation"):                  # (#378) les courbes des cinq masters reviennent avec la memoire
                    params["_automation"] = {**params.get("_automation", {}), **slot["automation"]}
                    automation.apply(slot["automation"])
                for key in ("build",):
                    params[key] = 0.0
                sync_master_panel()
                scene_msg.set(f"Memoire {i + 1} '{slot['name']}' rappelee")

            for i in range(scenes.MASTER_SLOTS):
                b = button(f, slot_label(i), lambda k=i: slot_click(k), row=i // 2, column=0 if i % 2 == 0 else 3, columnspan=3,
                           sticky="ew", padx=6, pady=(3, 0))
                b.bind("<Button-3>", lambda e, k=i: save_slot(k), add="+")
                slot_btns.append(b)
                Tooltip(b, "Rappelle cette combinaison de masters (reglages de salle). Clic droit : enregistre les masters actuels ici.")

            def arm_toggle() -> None:
                armed["on"] = not armed["on"]
                arm.configure(text="Sauver : choisis" if armed["on"] else "Sauver")

            arm = button(f, "Sauver", arm_toggle, row=(scenes.MASTER_SLOTS + 1) // 2, column=0, columnspan=3, sticky="w", padx=6, pady=(3, 0))
            Tooltip(arm, "Clique ici puis sur une memoire pour y enregistrer les masters actuels (teinte, fond, overlay, composition, strobe...).")


        # ---- Historique des scenes
        def fill_6(f) -> None:
            f = sub_frame(f, 1)
            button(f, "\u25c0 Retour", back_scene, row=0, column=0, sticky="w", padx=6, pady=(3, 0))
            lb = tk.Listbox(f, height=4, activestyle="none", exportselection=False, bg=a2w.GUI_BG, fg=a2w.GUI_FG, bd=0, highlightthickness=0,
                            selectbackground=SCENE_COLOR, selectforeground=BANNER_FG)
            lb.grid(row=0, column=1, rowspan=3, columnspan=4, sticky="nsew", padx=(8, 6), pady=3)
            lb.bind("<Double-Button-1>", history_pick)
            history_ui["list"] = lb
            refresh_history()
            Tooltip(lb, "Les dernieres scenes jouees (la plus recente en haut). Double-clic : la rejouer. Retour arriere dans la fenetre de rendu = scene precedente.")

        new_tab(ui_name("tab.recall"), lambda f: (fill_5(f), fill_6(f)))

        # ---- Affichage et analyse (contenu construit une fois avec la fenetre, pose ici)
        def fill_7(f) -> None:
            outer = getattr(tab_aff, "_scroll_outer", tab_aff)           # la zone defilante qui contient l'onglet (enfant de la barre, posee ici)
            outer.pack(in_=f, side="top", fill="both", expand=True)
            outer.lift()

        new_tab(ui_name("tab.display"), fill_7, scroll=False)

        # ---- Enregistrement video + audio : bouton, format, cadence, encodeur, delai audio, dossier, voyant (issue #140). Onglet a part : l'onglet Affichage est deja le
        # plus haut, et c'est lui qui donne sa hauteur au panneau etendu.
        def fill_8(f) -> None:
            from tkinter import filedialog
            rec_btn = button(f, "● Enregistrer", None, row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(3, 0))
            rec_btn.configure(width=14, command=lambda: s.commands.put("rec"))          # le fil GL bascule (touche E dans la fenetre de rendu : meme commande)
            vj_ui["rec_btn"] = rec_btn
            Tooltip(rec_btn, "Enregistre ce que la projection affiche, avec le son de l'entree audio choisie (onglet Affichage), dans un MP4 pret a poster ou a monter. "
                             "Touche E dans la fenetre de rendu. La fenetre de projection montre l'image enregistree : changer sa taille ne change pas le fichier.")
            radios(f, "rec_format", (("Vertical", "vertical"), ("Vertical HD", "vertical_hd"), ("Horizontal", "horizontal"), ("Carre", "carre")), row=0, col=2, span=4,
                   tip="Format de l'image : vertical 1080x1920 (TikTok, Reels ; le format de chaque lancement, fond rogne au centre), vertical HD 720x1280 (plus leger : pour les looks lourds comme les cellules, qui ne tiennent pas "
                       "30 images/s en 1080x1920 sur un GPU integre), horizontal 1920x1080, carre 1080x1080. Pris au demarrage de l'enregistrement.")
            radios(f, "rec_fps", (("30 i/s", 30), ("60 i/s", 60)), row=1, col=0, span=3,
                   tip="Images par seconde. 60 ne tient pas en 1080x1920 sur un GPU integre (l'alerte « images dupliquees » le dira) : reserve-le au vertical HD.")
            radios(f, "rec_encoder", (("x264", "libx264"), ("Materiel", "materiel")), row=1, col=3, span=3,
                   tip="x264 : qualite previsible, le processeur fait le travail (par defaut). Materiel : nvenc, amf ou qsv s'ils fonctionnent sur ce PC, sinon x264.")
            slider(f, (2, 0), "rec_delay_ms", "Delai audio", 0, 300, 5, 1.0, " ms", 40,
                   "Retard du son par rapport a l'image dans le fichier : le visuel reagit apres le son (capture, analyse, rendu), donc le son est retarde pour que "
                   "l'effet tombe dessus. 40 ms par defaut ; a regler en regardant un enregistrement. Le reglage Avance (onglet Affichage) est retranche automatiquement.")
            dir_row = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            dir_row.grid(row=3, column=0, columnspan=6, sticky="we", padx=6, pady=(3, 0))
            tk.Label(dir_row, text="Dossier", width=9, anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG).pack(side="left")
            dir_var = tk.StringVar(value=str(params.get("rec_dir", core_rec.DEFAULT_DIR)))
            dir_var.trace_add("write", lambda *_a: params.__setitem__("rec_dir", dir_var.get().strip()))
            dir_entry = tk.Entry(dir_row, textvariable=dir_var, width=32)
            dir_entry.pack(side="left", fill="x", expand=True)
            vj_ui["rec_dir_var"] = dir_var

            def ask_dir() -> str:
                return filedialog.askdirectory(parent=root, initialdir=core_rec.resolve_dir(dir_var.get()), title="Dossier des enregistrements")
            vj_ui["rec_ask_dir"] = ask_dir

            def pick_dir() -> None:
                chosen = vj_ui["rec_ask_dir"]()                                   # remplacable par les tests : jamais de fenetre bloquante
                if chosen:
                    dir_var.set(chosen)
            dir_btn = tk.Button(dir_row, text="Parcourir...", command=pick_dir)
            dir_btn.pack(side="left", padx=(6, 0))
            Tooltip(dir_entry, "Dossier des fichiers MP4 (~ = ton dossier d'utilisateur). Cree s'il n'existe pas. Un nom de fichier unique est donne a chaque enregistrement (date et heure).")
            # Voyant de HAUTEUR FIXE (4 lignes) : le texte change (pret, REC en cours, avertissements, dernier fichier) et ne doit rien decaler.
            rec_label = tk.Label(f, text="", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG, anchor="nw", justify="left", wraplength=430, width=60, height=4)
            rec_label.grid(row=4, column=0, columnspan=6, sticky="w", padx=6, pady=(4, 0))
            vj_ui["rec_label"] = rec_label
            Tooltip(rec_label, "Pendant l'enregistrement : duree, taille (estimee), crete du son en dBFS (SATURE = le son a touche la pleine echelle : l'enregistrement est brut, "
                               "baisse le niveau a la source), images dupliquees (le rendu n'a pas suivi : machine ou interface trop chargees), coupures du son (blocs perdus par la carte son) et encodeur. Les avertissements s'affichent dessous.")
            # Extraits automatiques (issue #148) : case, voyant d'une ligne, liste de hauteur fixe (3 lignes) ; la liste ne decale rien en se remplissant.
            toggle(f, "rec_clips", "Extraits automatiques",
                   "Apres l'arret d'un enregistrement de plus de 60 s, propose 3 a 5 extraits de 15 a 30 s calés sur les moments forts du son (un drop avec sa montee, ou un pic), "
                   "prets a poster : fichiers -extrait-N.mp4, une vignette et un texte a cote de l'enregistrement. Ajoute un calcul (quelques secondes par extrait) : coupe par defaut.",
                   row=5, column=0, columnspan=6, sticky="w", padx=6, pady=(3, 0))
            clips_label = tk.Label(f, text="", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG, anchor="w", width=60)
            clips_label.grid(row=6, column=0, columnspan=6, sticky="w", padx=6)
            vj_ui["clips_label"] = clips_label
            clips_list = tk.Listbox(f, height=3, width=44, activestyle="none", exportselection=False, bg=a2w.GUI_BG, fg=a2w.GUI_FG, bd=0, highlightthickness=0,
                                    selectbackground=SCENE_COLOR, selectforeground=BANNER_FG)
            clips_list.grid(row=7, column=0, columnspan=4, sticky="we", padx=(6, 3), pady=(2, 0))
            vj_ui["clips_list"] = clips_list
            Tooltip(clips_list, "Les extraits du dernier enregistrement : numero (1 = le meilleur), minutage dans l'enregistrement, type (drop = un drop avec sa montee, pic = un passage fort).")

            def _open_folder(folder: str) -> None:
                try:
                    os.startfile(folder)                                                 # Windows ; ailleurs : sans effet
                except (AttributeError, OSError):
                    pass
            vj_ui["rec_open"] = _open_folder

            def open_clips_dir() -> None:
                clips = (s.status.get("rec_clips") or {}).get("clips") or []
                folder = os.path.dirname(clips[0]["path"]) if clips else core_rec.resolve_dir(str(params.get("rec_dir", core_rec.DEFAULT_DIR)))
                vj_ui["rec_open"](folder)                                                # remplacable par les tests : jamais d'explorateur ouvert pendant les verifications

            def discard_clip() -> None:
                info = s.status.get("rec_clips") or {}
                sel = clips_list.curselection()
                if not sel or sel[0] >= len(info.get("clips", [])):
                    return
                clips = list(info["clips"])
                core_hl.discard_clip(clips.pop(sel[0]))
                s.status["rec_clips"] = {**info, "clips": clips, "message": f"{len(clips)} extrait(s) pret(s)" if clips else "Extraits : tous jetes."}
                rec_refresh()
            side = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            side.grid(row=7, column=4, columnspan=2, sticky="nw", padx=3, pady=(2, 0))
            open_btn = button(side, "Ouvrir le dossier", open_clips_dir, row=0, column=0, sticky="we")
            open_btn.configure(width=16)
            Tooltip(open_btn, "Ouvre le dossier des extraits (celui de l'enregistrement).")
            drop_btn = button(side, "Jeter", discard_clip, row=1, column=0, sticky="we", pady=(3, 0))
            drop_btn.configure(width=16)
            Tooltip(drop_btn, "Supprime les fichiers de l'extrait choisi dans la liste (video et vignette).")

            # Best of de la soiree (issue #106) : les medias recus du site sont gardes pendant la soiree (~/.audio2wave/medias/<soiree>) ; ce bouton les monte
            # en une video verticale sur la musique choisie, dans le dossier des enregistrements. Hauteur fixe : un voyant d'une ligne, rien ne bouge.
            from engine import bestof as eb
            bo_settings = core_bo.load_settings()
            vj_ui["bestof_dir"] = eb.media_dir
            vj_ui["bestof_build"] = eb.build
            bo_row = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            bo_row.grid(row=8, column=0, columnspan=6, sticky="we", padx=6, pady=(8, 0))

            def music_text() -> str:
                name = os.path.basename(bo_settings["music"]) or "aucune"
                return "musique : " + (name if len(name) <= 18 else name[:15] + "...")

            def ask_music() -> str:
                return filedialog.askopenfilename(parent=root, title="Musique du best of", filetypes=[("Audio", "*.mp3 *.wav *.m4a *.flac *.ogg *.aac"), ("Tous les fichiers", "*.*")])
            vj_ui["bestof_ask_music"] = ask_music

            def pick_music() -> None:
                chosen = vj_ui["bestof_ask_music"]()                                  # remplacable par les tests : jamais de fenetre bloquante
                if chosen:
                    bo_settings["music"] = chosen
                    core_bo.save_settings(bo_settings)
                    music_label.configure(text=music_text())

            def run_bestof() -> None:
                if vj_ui.get("bestof_busy"):
                    return
                ffmpeg = vj_ui.get("bestof_ffmpeg") or shutil.which("ffmpeg")
                if not ffmpeg:
                    s.status["bestof"] = {"state": "erreur", "message": "Best of : ffmpeg introuvable."}
                    rec_refresh()
                    return
                folder, music, target_s = vj_ui["bestof_dir"](), bo_settings["music"], bo_settings["target_s"]
                out_dir = core_rec.resolve_dir(str(params.get("rec_dir", core_rec.DEFAULT_DIR)))
                vj_ui["bestof_busy"] = True
                s.status["bestof"] = {}

                def work() -> None:
                    try:
                        s.status["bestof"] = vj_ui["bestof_build"](folder, music, out_dir, ffmpeg, target_s=target_s)
                    except Exception as exc:                                          # jamais de fil mort sans message
                        s.status["bestof"] = {"state": "erreur", "message": f"Best of impossible : {exc}"}
                    finally:
                        vj_ui["bestof_busy"] = False
                threading.Thread(target=work, name="bestof", daemon=True).start()
                rec_refresh()
            bo_btn = button(bo_row, "Monter le best of", run_bestof, row=0, column=0)
            bo_btn.configure(width=18)
            Tooltip(bo_btn, "Monte une video verticale 9:16 avec les medias recus du site ce soir : chaque photo plein cadre (fond flou), les doodles et emojis poses par-dessus, "
                            "sur la musique choisie et la duree cible. Le fichier best-of-<date>.mp4 est ecrit dans le dossier des enregistrements. "
                            "Les medias sont gardes tant que « Recuperer les medias » est coche.")
            music_btn = button(bo_row, "Musique...", pick_music, row=0, column=1, padx=(6, 0))
            Tooltip(music_btn, "Choisis la musique du best of (un fichier libre de droits : mp3, wav, m4a...). Plus longue que la video, elle est coupee avec un fondu ; plus courte, elle est rejouee en boucle.")
            music_label = tk.Label(bo_row, text=music_text(), bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG, anchor="w", width=24)
            music_label.grid(row=0, column=2, sticky="w", padx=(8, 0))
            target_var = tk.StringVar(value=str(bo_settings["target_s"]))
            vj_ui["bestof_target_var"] = target_var

            def target_changed(*_a) -> None:
                bo_settings["target_s"] = core_bo.clamp_target(target_var.get())     # valeur illisible = 60 s ; le champ garde ce que l'utilisateur tape
                core_bo.save_settings(bo_settings)
            target_var.trace_add("write", target_changed)
            tk.Label(bo_row, text="Duree cible (s) :", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG).grid(row=0, column=3, padx=(10, 2))
            target_spin = tk.Spinbox(bo_row, from_=core_bo.TARGET_MIN, to=core_bo.TARGET_MAX, increment=core_bo.TARGET_STEP, width=4, textvariable=target_var)
            target_spin.grid(row=0, column=4)
            Tooltip(target_spin, "Duree visee de la video, de 30 s a 3 min. Chaque diapo (une photo avec ses doodles et emojis) dure cette duree divisee par leur nombre, entre 1,5 et 8 s. "
                                 "Trop de medias : on en garde une partie, repartie regulierement ; trop peu : la video est plus courte.")
            bo_label = tk.Label(f, text="", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_MUTED_FG, anchor="w", width=60)
            bo_label.grid(row=9, column=0, columnspan=6, sticky="w", padx=6)
            vj_ui["bestof_label"] = bo_label

            # Sortie Spout (#316) : l'image de la projection partagee avec MadMapper & co (meme PC), a une taille fixe independante de la fenetre. Ligne de largeur
            # fixe (libelles fixes) : rien ne bouge. Grisee, avec la raison dans l'infobulle, sans SpoutGL ou hors Windows.
            from core import spout as core_spout
            from engine.spout import SpoutSender
            spout_ok = SpoutSender.available()
            spout_row = tk.Frame(f, bg=a2w.GUI_PANEL_BG)
            spout_row.grid(row=10, column=0, columnspan=6, sticky="we", padx=0, pady=(8, 0))
            spout_tip = ("Partage l'image de la projection avec un autre logiciel de ce PC (MadMapper...) par Spout : source « " + core_spout.SENDER_NAME + " », sans latence "
                         "ni capture d'ecran. La taille est fixe, independante de la fenetre (qui peut etre reduite ou cachee). Pendant un enregistrement, l'image envoyee prend le "
                         "format de l'enregistrement : evite d'enregistrer pendant un mapping. Sauve avec les reglages, jamais dans un preset ni une scene.")
            if not spout_ok:
                spout_tip += " INDISPONIBLE : module SpoutGL absent (pip install SpoutGL) ou systeme non Windows."
            spout_cb = toggle(spout_row, "spout_on", "Sortie Spout", spout_tip, row=0, column=0, sticky="w", padx=6)
            spout_sizes = radios(spout_row, "spout_size", tuple((core_spout.label(k), k) for k in core_spout.SIZES), row=0, col=1, span=3, tip=spout_tip)
            if not spout_ok:
                spout_cb.configure(state="disabled")
                for rb in spout_sizes.winfo_children():
                    rb.configure(state="disabled")
            vj_ui["spout_check"], vj_ui["spout_sizes"] = spout_cb, spout_sizes
            rec_refresh()

        new_tab("Rec", fill_8)

        # onglet garde d'une reconstruction a l'autre
        try:
            nb.select(int(getattr(s, "master_tab", 0)))
        except (tk.TclError, ValueError):
            pass
        build_current()
        nb.bind("<<NotebookTabChanged>>", build_current, add="+")      # add : ne pas remplacer la liaison de la barre d'onglets (#289)
        vj_ui["tabs"] = (nb, build_current, pending)

        def led_tick() -> None:
            led = vj_ui.get("led")
            try:
                if led is not None:
                    led.configure(fg=SCENE_COLOR if float(s.audio.analyzer.latest().get("beat", 0.0)) > 0.4 else a2w.GUI_MUTED_FG)
            except tk.TclError:
                vj_ui.pop("led", None)
            except Exception:
                pass
            if not box.winfo_exists():
                ui_remove("led")

        ui_every("led", 60, led_tick)
        return box

    # ---- garde-fous d'exploitation : panique, tap tempo, aide, console, auto-sauvegarde
    TAP_REF_BPM = 120.0                                    # tempo 100 % = 120 BPM
    tap_state: dict = {"times": [], "bpm": None}

    def do_panic(from_gl: bool = False) -> None:
        """PANIQUE : coupe effets, strobe, montee, composition, teinte, mode silence ; masters remis a 100 % ; le VJ se met en pause et le
        verrou saute (la main est rendue). Les medias, le fond et le logo ne sont pas touches."""
        changed = gl.panic(params)
        for key in PANIC_CUT_AUTOMATIONS:                  # (#378, #398) le ~ de l'editeur l'emporte sur params (recopie toutes les 200 ms) : on le coupe aussi (masters et cases)
            try:
                automation.state[key]["enabled"].set(False)
            except (tk.TclError, KeyError):
                pass
        build_ui["t0"] = None
        vj["running"] = False
        s.lock_resume = False
        was_locked = bool(getattr(s, "scene_lock", False))
        s.scene_lock = False
        if not from_gl:                                    # depuis la touche X, le fil GL l'a deja journalise et a fait son flash
            sessionlog.event("PANIQUE : " + (", ".join(changed) if changed else "rien a couper"))
            s.commands.put("flash")
        try:
            sync_widgets()
        except Exception as exc:
            sessionlog.error("Panique : widgets non resynchronises", exc)
        sync_master_panel()
        update_vj_button()
        update_lock_button()
        if was_locked:
            refresh_scene_bar()
        scene_msg.set("PANIQUE : effets, strobe et montee coupes, VJ en pause" + (", verrou retire" if was_locked else ""))

    def do_one() -> None:
        """« Temps 1 » (bouton, touche virgule) : le temps qui vient de tomber est le premier de la mesure. Ancre la grille du temps : le
        strobe auto tombe sur les 1, et le VJ « en rythme » change de scene pile sur un 1. Il faut un tempo (detecte ou tape) ; la grille
        s'efface quand les kicks disparaissent. Un second appui reancre."""
        rhythm = rhythm_source()
        if rhythm is None:
            scene_msg.set("Temps 1 : analyse audio indisponible")
            return
        bpm = detected_bpm() or tap_state["bpm"] or 120.0 * float(params.get("tempo", 1.0))
        try:
            last = s.audio.analyzer.t_beat
        except Exception:
            last = None
        rhythm.grid.set_one(time.monotonic(), bpm, last)
        scene_msg.set(f"Temps 1 : grille calee sur {bpm:.0f} BPM (strobe auto et VJ en rythme sur le 1)")

    def do_tap() -> None:
        """Tap tempo (bouton ou touche point) : BPM moyen des derniers appuis -> master du tempo (120 BPM = 100 %) ; en strobe a cadence
        fixe, la cadence suit (BPM / 60 eclairs par seconde, dans les limites du strobe)."""
        times = tap_state["times"]
        times.append(time.monotonic())
        del times[:-12]
        bpm = gl.tap_bpm(times)
        if bpm is None:
            scene_msg.set("Tap tempo : un deuxieme appui donne le BPM")
            return
        bpm = min(max(bpm, 30.0), 300.0)
        tap_state["bpm"] = bpm
        params["tempo"] = min(max(bpm / TAP_REF_BPM, 0.0), 2.0)
        sync_master_panel()
        scene_msg.set(f"Tap tempo : {bpm:.0f} BPM")

    def status_text() -> str:
        """Une ligne lisible de l'etat du spectacle : scene, VJ (lecture, pause, verrou), BPM, projection."""
        scene = getattr(s, "active_scene", None) or "aucune scene"
        if getattr(s, "scene_lock", False):
            vj_txt = "LOCKED"
        elif vj["running"]:
            vj_txt = f"VJ en marche (suivante : {vj_remaining_text()})"
        else:
            vj_txt = "VJ en pause"
        parts = [scene, vj_txt]
        if detected_bpm() or tap_state["bpm"]:
            parts.append(bpm_text())
        if projection is not None and not projection.running():
            parts.append("projection fermee")
        return "  |  ".join(parts)

    def help_window() -> None:
        """Fenetre d'aide des raccourcis (touche ? ou /, menu « reglages VJ »)."""
        old = vj_ui.get("help")
        try:
            if old is not None and old.winfo_exists():
                old.lift()
                return
        except tk.TclError:
            pass
        win = vj_ui["help"] = tk.Toplevel(root)
        win.title("Raccourcis")
        win.configure(bg=a2w.GUI_PANEL_BG)
        tk.Label(win, text=SHORTCUTS_HELP, justify="left", anchor="nw", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG,
                 font=("Consolas", 10)).pack(padx=14, pady=(12, 6))
        tk.Button(win, text="Fermer", command=win.destroy, padx=14).pack(pady=(0, 12))
        win.bind("<Escape>", lambda e: win.destroy())
        win.transient(root)

    scene_ui["help"] = help_window

    def key_help(evt) -> None:
        if evt.widget.winfo_class() not in ("Entry", "Text", "TEntry", "Spinbox"):    # taper un ? dans un champ n'ouvre rien
            scene_ui["help"]()

    root.bind_all("<question>", key_help)

    def console_window() -> None:
        """Console VJ : une vue epuree avec les grosses commandes (retour, lecture, suivante, strobe, montee, drop, verrou, PANIQUE)
        et l'etat du spectacle, a garder sous la main pendant que le panneau etendu reste ferme."""
        old = vj_ui.get("console")
        try:
            if old is not None and old.winfo_exists():
                old.lift()
                return
        except tk.TclError:
            pass
        win = vj_ui["console"] = tk.Toplevel(root)
        win.title("Console VJ")
        win.configure(bg=a2w.GUI_PANEL_BG)
        big = ("Segoe UI", 14, "bold")
        widgets_: dict = {}

        def btn(text, command, row, col, span=1, bg=None, fg=None, key=None, icon=None):
            b = tk.Button(win, text=text, command=command, font=big, relief="flat", bd=0, padx=10, pady=14, cursor="hand2",
                          bg=bg or a2w.GUI_BG, fg=fg or a2w.GUI_FG, activebackground=SCENE_COLOR, activeforeground=BANNER_FG)
            if icon:                                  # icone a gauche du libelle (la console se lit de loin, dans le noir)
                b._console_icon = skin.photo(b, icons.image(icon, 26, fg or a2w.GUI_FG))
                b.configure(image=b._console_icon, compound="left", padx=14)
            b.grid(row=row, column=col, columnspan=span, sticky="nsew", padx=4, pady=4)
            if key:
                widgets_[key] = b
            return b

        for c in range(3):
            win.columnconfigure(c, weight=1, uniform="c")
        btn("\u25c0 Retour", back_scene, 0, 0, key="back")
        btn("\u25b6 VJ", vj_toggle, 0, 1, key="play")
        btn("Suivante \u25b6\u25b6", vj_advance, 0, 2, key="next")
        sb = btn(strobe_text(), None, 1, 0, key="strobe", icon="bolt")
        sb.bind("<ButtonPress-1>", lambda e: (gl.strobe_press(params), sb.configure(text=strobe_text())), add="+")
        sb.bind("<ButtonRelease-1>", lambda e: (gl.strobe_release(params), sb.configure(text=strobe_text())), add="+")
        btn(build_text(), start_build, 1, 1, key="build", icon="up")
        btn("Drop", do_drop, 1, 2, key="drop", icon="down")
        btn(ui_name("ui.lock"), toggle_scene_lock, 2, 0, key="lock", icon="lock")
        btn("Tap tempo", do_tap, 2, 1, key="tap", icon="tap")
        btn("?", help_window, 2, 2, key="help")
        btn(ui_name("ui.panic_caps"), do_panic, 3, 0, span=3, bg="#d92b2b", fg="#ffffff", key="panic", icon="alert")
        status = tk.Label(win, text="", anchor="w", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG, font=("Segoe UI", 11), wraplength=520, justify="left")
        status.grid(row=4, column=0, columnspan=3, sticky="ew", padx=8, pady=(6, 0))
        meter = tk.Canvas(win, height=26, bg=a2w.GUI_PANEL_BG, highlightthickness=0)
        meter.grid(row=5, column=0, columnspan=3, sticky="ew", padx=8, pady=(4, 8))
        widgets_["status"], widgets_["meter"] = status, meter
        vj_ui["console_widgets"] = widgets_

        def closed() -> None:
            vj_ui.pop("console", None)
            vj_ui.pop("console_widgets", None)
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", closed)
        win.attributes("-topmost", True)
        console_tick()

    def console_tick() -> None:
        w = vj_ui.get("console_widgets")
        if not w:
            return
        try:
            w["status"].configure(text=status_text())
            on = bool(vj["running"])
            w["play"].configure(text="\u25a0 VJ" if on else "\u25b6 VJ", bg=SCENE_COLOR if on else a2w.GUI_BG, fg=BANNER_FG if on else a2w.GUI_FG)
            locked = bool(getattr(s, "scene_lock", False))
            w["lock"].configure(text="Lock \u25cf" if locked else ui_name("ui.lock"), bg=SCENE_COLOR if locked else a2w.GUI_BG,
                                fg=BANNER_FG if locked else a2w.GUI_FG)
            w["build"].configure(text=build_text())
            w["strobe"].configure(text=strobe_text())
            state = s.audio.analyzer.latest()
            canvas_ = w["meter"]
            canvas_.delete("all")
            width = max(canvas_.winfo_width(), 100)
            for i, (key, color) in enumerate((("bass", "#3b82f6"), ("mid", "#22c55e"), ("high", "#f59e0b"))):
                level = min(max(float(state.get(key, 0.0)), 0.0), 1.0)
                x0 = 4 + i * (width // 4)
                canvas_.create_rectangle(x0, 4, x0 + (width // 4 - 8) * level + 1, 22, fill=color, width=0)
            if float(state.get("beat", 0.0)) > 0.4:
                canvas_.create_oval(width - 26, 4, width - 8, 22, fill=SCENE_COLOR, width=0)
        except tk.TclError:
            vj_ui.pop("console_widgets", None)
            return
        except Exception:
            pass
        after(150, console_tick)

    scene_ui["console"] = console_window

    def autosave_tick() -> None:
        """Instantane de l'etat courant toutes les minutes : un plantage ne fait pas tout perdre (voir `recover_autosave`)."""
        try:
            gl.write_autosave(params, {"scene": getattr(s, "active_scene", None), "set": scene_book.active_set_name()})
        except Exception as exc:
            sessionlog.error("Auto-sauvegarde impossible", exc)
        after(int(gl.AUTOSAVE_EVERY_S * 1000), autosave_tick)

    after(int(gl.AUTOSAVE_EVERY_S * 1000), autosave_tick)

    # ---- rythme detecte : tempo automatique, montee / drop automatiques, changement de scene au drop
    rhythm_ui: dict = {"drops": None, "builds": None, "auto_build": False}

    def auto_on() -> bool:
        """Montee / drop automatiques : plus de case a part. Ils partent des qu'une fonction intelligente les utilise : « Phases auto » (la phase
        montee / le passage au pic les declenchent) ou « Strobe auto » (ses eclairs de montee et de drop). `drop_auto` reste lu pour les anciens fichiers."""
        return any(float(params.get(k, 0.0)) >= 0.5 for k in ("auto_phase", "strobe_auto", "drop_auto"))

    def handle_drop(why: str = "drop (retour des basses)") -> None:
        """Un drop vient d'etre detecte (retour des basses apres une cassure, ou passage de la montee au pic)."""
        auto = auto_on()
        if build_ui["t0"] is not None and rhythm_ui.get("manual_build"):
            return                                           # montee lancee a la main : les detecteurs ne la relachent pas
        recent = time.monotonic() - rhythm_ui.get("t_drop", -99.0) < 4.0       # deux detecteurs (ou le bouton puis un detecteur) voient le meme drop : un seul impact
        if auto and build_ui["t0"] is not None:
            params["strobe_why"] = why
            do_drop()                                        # relache la montee : impact du Drop
            rhythm_ui["t_drop"] = time.monotonic()
        elif auto and not recent:
            params["strobe_why"] = why
            fire_drop()                                      # meme impact que le bouton Drop
            rhythm_ui["t_drop"] = time.monotonic()
        rhythm_ui["auto_build"] = False
        if vj["running"] and scene_book.vj().get("on_drop"):
            vj_advance()                                     # le changement de scene a son propre flash

    def rhythm_step() -> None:
        """Un pas (100 ms) : lit le rythme detecte par l'analyse et agit selon les reglages. N'agit que sur les EVENEMENTS survenus depuis
        le dernier pas (compteurs de drops et de montees), jamais sur ceux d'avant l'ouverture de la fenetre."""
        r = rhythm_source()
        if r is None:
            return
        if rhythm_ui["drops"] is None:
            rhythm_ui["drops"], rhythm_ui["builds"] = int(r.drops), int(r.builds)
        bpm = detected_bpm()
        if bpm and float(params.get("bpm_auto", 0.0)) >= 0.5:
            tempo = min(max(bpm / TAP_REF_BPM, 0.0), 2.0)
            if abs(tempo - float(params.get("tempo", 1.0))) > 0.01:
                params["tempo"] = tempo
                sync_master_panel()
        if int(r.builds) != rhythm_ui["builds"]:
            rhythm_ui["builds"] = int(r.builds)
            if auto_on() and build_ui["t0"] is None:
                start_build(auto=True)
                rhythm_ui["auto_build"] = True
                rhythm_ui["auto_src"] = "rhythm"
                scene_msg.set("Cassure detectee : montee automatique")
        phase_step()
        if int(r.drops) != rhythm_ui["drops"]:
            rhythm_ui["drops"] = int(r.drops)
            handle_drop()
        elif rhythm_ui["auto_build"] and rhythm_ui.get("auto_src", "rhythm") == "rhythm":
            if build_ui["t0"] is None:
                rhythm_ui["auto_build"] = False
            elif r.state == "idle":                          # la cassure s'est terminee sans drop : la montee automatique est annulee
                build_ui["t0"] = None
                params["build"] = 0.0
                rhythm_ui["auto_build"] = False
                btn = vj_ui.get("build")
                if btn is not None:
                    try:
                        btn.configure(text=build_text())
                    except tk.TclError:
                        vj_ui.pop("build", None)

    BPM_HOLD_S = 4.0                                         # le BPM reste affiche ce temps apres l'avoir perdu (pas de clignotement)

    def phase_step() -> None:
        """Montee et drop par les PHASES du morceau (en plus des evenements du detecteur de rythme) : quand la phase « montee » est reconnue
        (energie qui monte sans kick), la montee demarre ; le passage au « pic » apres une montee ou une cassure est le drop ; une montee qui
        retombe (ambiance, groove) est annulee. Seulement si la montee / le drop automatiques sont actifs (voir `auto_on`)."""
        info = s.status.get("phase_info") or {}
        name = info.get("name") if (info and float(params.get("auto_phase", 1.0)) >= 0.5) else None
        prev, rhythm_ui["phase"] = rhythm_ui.get("phase"), name
        drops = int(info.get("drops", 0)) if info else 0
        seen, rhythm_ui["pdrops"] = rhythm_ui.get("pdrops"), drops
        if seen is not None and drops != seen and name is not None and auto_on():
            handle_drop("drop (retour du kick)")             # le kick revient apres un vide : le drop part sur CE kick, sans attendre que la phase change
        if name == prev or not auto_on():
            return
        if name == "build" and build_ui["t0"] is None:
            start_build(auto=True)
            rhythm_ui["auto_build"] = True
            rhythm_ui["auto_src"] = "phase"
            scene_msg.set("Montee detectee (l'energie monte) : montee automatique")
        elif name == "peak" and prev in ("build", "break") and (build_ui["t0"] is not None or rhythm_ui["auto_build"]):
            handle_drop("drop (passage au pic)")
        elif name not in ("build", "break", "peak") and rhythm_ui["auto_build"] and rhythm_ui.get("auto_src") == "phase":
            build_ui["t0"] = None                            # la montee detectee a retombe sans drop : annulee
            params["build"] = 0.0
            rhythm_ui["auto_build"] = False
            btn = vj_ui.get("build")
            if btn is not None:
                try:
                    btn.configure(text=build_text())
                except tk.TclError:
                    vj_ui.pop("build", None)

    def kick_tick() -> None:
        """Voyant de la barre : s'allume a chaque kick detecte, avec le BPM detecte (et la cassure / montee reperee)."""
        lbl = vj_ui.get("kick")
        try:
            if lbl is not None and lbl.winfo_exists():
                latest = s.audio.analyzer.latest()
                on = float(latest.get("beat", 0.0)) > 0.4
                r = rhythm_source()
                det = detected_bpm()
                now_ = time.monotonic()
                if det:
                    rhythm_ui["bpm_seen"] = (det, now_)
                elif rhythm_ui.get("bpm_seen") and now_ - rhythm_ui["bpm_seen"][1] < BPM_HOLD_S:
                    det = rhythm_ui["bpm_seen"][0]                 # la detection decroche un instant (kick manque) : la valeur reste affichee
                text = "\u25cf " + (f"{det:.0f} BPM" if det else "-- BPM")
                state = getattr(r, "state", "idle")
                if state != "idle":
                    text += " \u25bc" if state == "break" else " \u25b2"          # cassure / montee en un symbole (#327 : la barre manque de place)
                if lbl.cget("text") != text:
                    lbl.configure(text=text)
                color = SCENE_COLOR if on else (a2w.GUI_FG if det else a2w.GUI_MUTED_FG)       # BPM fiable = texte clair, sinon grise
                if str(lbl.cget("fg")) != color:
                    lbl.configure(fg=color)
        except tk.TclError:
            vj_ui.pop("kick", None)
        except Exception:
            pass

    ui_every("kick", 50, kick_tick, first_ms=300)

    def gpu_tick() -> None:
        """Voyant du budget GPU (#318) : `GPU 9 / 17 ms` en vert / orange / rouge (niveau publie par la boucle GL), gris sans mesure."""
        lbl = vj_ui.get("gpu")
        try:
            if lbl is not None and lbl.winfo_exists():
                st = s.status
                level = st.get("gpu_level")
                text = core_gpu.label(float(st.get("gpu_ms", 0.0)), float(st.get("gpu_budget_ms", 0.0))) if level else "GPU --"
                color = GPU_COLORS.get(level, a2w.GUI_MUTED_FG)
                if lbl.cget("text") != text:
                    lbl.configure(text=text)
                if str(lbl.cget("fg")) != color:
                    lbl.configure(fg=color)
                tip = vj_ui.get("gpu_tip")                  # resolution du fond reduite (#523) : dite dans l'infobulle, la largeur du voyant ne change pas
                if tip is not None:
                    scale = float(st.get("bg_scale", 1.0)) if level else 1.0
                    tip.text = (f"Fond calcule a {bgscale.percent(scale)} % (Background resolution, onglet Display) ; le logo reste net. " if scale < 1.0 else "") + GPU_TIP
        except tk.TclError:
            vj_ui.pop("gpu", None)
        except Exception:
            pass

    vj_ui["gpu_tick"] = gpu_tick
    ui_every("gpu", 250, gpu_tick, first_ms=500)

    def rhythm_tick() -> None:
        try:
            rhythm_step()
        except Exception:
            import traceback
            traceback.print_exc()

    ui_every("rhythm", 100, rhythm_tick, first_ms=500)

    import types
    def voyants() -> dict:
        """Les textes des voyants de l'espace de controle (pour la telecommande telephone : lecture seule)."""
        return {"phase": phase_why_line(), "strobe": strobe_line(), "sources": sources_line()}

    return types.SimpleNamespace(voyants=voyants, sync_master_panel=sync_master_panel, detected_bpm=detected_bpm, rhythm_step=rhythm_step, autosave_tick=autosave_tick, back_scene=back_scene, console_window=console_window, do_drop=do_drop, do_panic=do_panic, do_tap=do_tap, do_one=do_one, help_window=help_window, master_box=master_box, record_history=record_history, start_build=start_build, status_text=status_text, update_master_panel=update_master_panel)
