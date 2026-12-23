"""Correction a l'oreille des marques kick / snare / hat, et des zones de voix et de FX, du banc audio (#493, #504).

    python tools/annoter_drums.py D:\\banc            # tous les extraits du dossier
    python tools/annoter_drums.py D:\\banc\\x.wav      # un seul

La forme d'onde, puis une bande par instrument, avec derriere les marques l'energie de SA bande de frequences (graves, mediums, aigus).
  clic dans une bande vide : ajoute une marque (calee sur l'attaque la plus proche ; Alt = pile sous la souris)
  glisser une marque : la deplace      clic droit : la supprime      glisser dans le vide : selection, puis Suppr
Bandes Voice et FX : des ZONES. Glisser peint une zone (deux zones qui se touchent n'en font qu'une), glisser un bord l'ajuste, clic : choisir puis Suppr,
clic droit : supprimer. FX = riser, souffle, zap, sirene, son organique ; rien a preciser.
  Espace : lecture / pause    clic sur la forme d'onde : aller la    molette : zoom    Maj + molette, PgUp / PgDn : defiler
  Fleches gauche / droite : deplacer toute la selection de 5 ms (Maj : 1 ms, Ctrl : 20 ms)    Ctrl+A : tout choisir dans la derniere bande cliquee
  Ctrl+Z : annuler            Ctrl+S : enregistrer
« Save as checked » enregistre avec `source: corrige` : la reference devient une preuve pour `bench_audio.py`. « Save draft » garde le travail sans le dire fini.
"""
from __future__ import annotations

import bisect
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "gui", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np                      # noqa: E402

import bench_audio as ba                # noqa: E402
import bench_kick as bk                 # noqa: E402
import theme as T                       # noqa: E402

BANDS = {"kick": (30.0, 150.0), "snare": (1000.0, 5000.0), "hat": (6000.0, 20000.0), "voice": (300.0, 3400.0), "fx": (500.0, 16000.0)}
COLORS = {"kick": T.LIVE, "snare": T.PART_LOGO, "hat": T.OVERLAY, "voice": "#4fc98a", "fx": "#f07ab0"}
CLICK_HZ = {"kick": 700.0, "snare": 1400.0, "hat": 2800.0}      # le clic de controle : un ton par instrument
LANES = ba.INSTRUMENTS + ba.ZONES
WAVE_H, LANE_H = 96, 78
HEIGHT = WAVE_H + LANE_H * len(LANES)
NUDGE_S = 0.005                         # pas des fleches ; Maj : 1 ms, Ctrl : 20 ms
ZONE_MIN_S = 0.05                       # plus court : un geste rate, pas une zone
GRAB_PX = 6                             # distance de prise d'une marque
MIN_VIEW_S = 0.4
AUDIO_EXT = (".wav", ".mp3", ".flac", ".aiff", ".m4a", ".ogg")


class Marks:
    """Marques d'un extrait : listes triees par instrument, avec annulation. Sans fenetre ni son (testable)."""

    UNDO_MAX = 200

    def __init__(self, data: dict | None = None) -> None:
        data = data or {}
        self.t = {i: sorted(float(v) for v in data.get(i, [])) for i in ba.INSTRUMENTS}
        self.t.update({z: ba.merge_zones(data.get(z) or []) for z in ba.ZONES})
        self.known = {z for z in ba.ZONES if data.get(z) is not None}       # bandes deja annotees : « rien ici » y est une reponse
        self.source = str(data.get("source", "automatique"))
        self.dirty = False
        self._undo: list[dict] = []

    def snapshot(self) -> None:
        """A appeler avant une modification : un glisser entier est UNE seule annulation."""
        self._undo.append({i: list(v) for i, v in self.t.items()})
        del self._undo[:-self.UNDO_MAX]

    def undo(self) -> bool:
        if not self._undo:
            return False
        self.t = self._undo.pop()
        self.dirty = True
        return True

    def add(self, inst: str, t: float) -> float:
        t = max(float(t), 0.0)
        if t not in self.t[inst]:
            bisect.insort(self.t[inst], t)
            self.dirty = True
        return t

    def remove(self, inst: str, times) -> int:
        gone = set(times)
        before = len(self.t[inst])
        self.t[inst] = [v for v in self.t[inst] if v not in gone]
        n = before - len(self.t[inst])
        self.dirty = self.dirty or n > 0
        return n

    def move(self, inst: str, old: float, new: float) -> float:
        self.remove(inst, [old])
        return self.add(inst, new)

    def shift(self, lane: str, items, dt: float, end: float) -> set:
        """Decale `items` (marques ou zones) de `dt` sans sortir de [0, end] : le groupe garde ses ecarts. Rend les marques deplacees."""
        zone, items = lane in ba.ZONES, set(items)
        if not items:
            return items
        lo, hi = min(q[0] if zone else q for q in items), max(q[1] if zone else q for q in items)
        dt = min(max(dt, -lo), end - hi)
        new = {(a + dt, b + dt) for a, b in items} if zone else {t + dt for t in items}
        self.t[lane] = sorted({q for q in self.t[lane] if q not in items} | new)
        self.dirty = self.dirty or dt != 0.0
        return new

    def paint(self, zone: str, a: float, b: float) -> None:
        self.t[zone] = ba.merge_zones([*self.t[zone], (min(a, b), max(a, b))])
        self.dirty = True

    def zone_at(self, zone: str, t: float) -> tuple | None:
        return next((q for q in self.t[zone] if q[0] <= t <= q[1]), None)

    def edge_at(self, zone: str, t: float, tol: float) -> tuple | None:
        """(zone, bord fixe) si `t` est sur un bord : c'est l'autre bord qui suivra la souris."""
        near = [(abs(q[k] - t), q, q[1 - k]) for q in self.t[zone] for k in (0, 1) if abs(q[k] - t) <= tol]
        return min(near)[1:] if near else None

    def export(self, checked: bool) -> dict:
        """Ce qui s'ecrit : une bande de zones vide n'est ecrite que si l'extrait est declare verifie, ou si elle etait deja annotee."""
        return {i: v for i, v in self.t.items() if i in ba.INSTRUMENTS or v or checked or i in self.known}

    def nearest(self, inst: str, t: float, tol: float) -> float | None:
        v = self.t[inst]
        k = bisect.bisect_left(v, t)
        near = [q for q in v[max(k - 1, 0):k + 1] if abs(q - t) <= tol]
        return min(near, key=lambda q: abs(q - t)) if near else None


def band_signal(x, rate: int, lo: float, hi: float):
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / rate)
    spec[(f < lo) | (f >= hi)] = 0.0
    return np.fft.irfft(spec, len(x)).astype(np.float32)


def mix_clicks(x, rate: int, marks: dict, enabled) -> np.ndarray:
    """Le son avec un clic court par marque des instruments de `enabled`. Le son baisse un peu pour que les clics s'entendent."""
    top = float(np.abs(x).max()) if len(x) else 0.0
    out = x * (0.55 / top) if top > 1e-6 else x.copy()
    k = np.arange(int(0.012 * rate)) / rate
    for inst in enabled:
        click = (0.35 * np.sin(2 * np.pi * CLICK_HZ[inst] * k) * np.exp(-k / 0.003)).astype(np.float32)
        for t in marks[inst]:
            i = int(t * rate)
            m = min(len(click), len(out) - i)
            if m > 0:
                out[i:i + m] += click[:m]
    return out.astype(np.float32)


class Player:
    """Lecture d'un tampon mono, a vitesse 1 ou 0,5, avec boucle facultative. Le tampon se remplace en route (marque ajoutee pendant l'ecoute)."""

    def __init__(self) -> None:
        self.buf = np.zeros(0, np.float32)
        self.rate = ba.RATE
        self.pos = 0.0
        self.speed = 1.0
        self.loop: tuple[float, float] | None = None        # en secondes
        self.playing = False
        self.latency = 0.0
        self._stream = None

    def fill(self, n: int):
        """Les `n` prochains echantillons (rappel de la carte son)."""
        out = np.zeros(n, np.float32)
        buf, i = self.buf, 0
        a, b = (int(self.loop[0] * self.rate), int(self.loop[1] * self.rate)) if self.loop else (0, len(buf))
        b = min(b, len(buf))
        while i < n and self.playing:
            if self.pos >= b - 1:
                if not self.loop or b - a < 2:
                    self.playing = False
                    break
                self.pos = float(a)
            m = min(n - i, max(int((b - 1 - self.pos) / self.speed), 1))
            idx = np.clip(self.pos + np.arange(m) * self.speed, 0, len(buf) - 1)
            lo = idx.astype(int)
            hi = np.minimum(lo + 1, len(buf) - 1)
            fr = (idx - lo).astype(np.float32)
            out[i:i + m] = buf[lo] * (1.0 - fr) + buf[hi] * fr
            self.pos += m * self.speed
            i += m
        return out

    def play(self) -> None:
        import sounddevice as sd
        self.close()

        def callback(outdata, frames, _time, _status):
            outdata[:] = self.fill(frames)[:, None]
        self.playing = True
        self._stream = sd.OutputStream(samplerate=self.rate, channels=2, dtype="float32", callback=callback)
        self._stream.start()
        self.latency = float(self._stream.latency)

    def time(self) -> float:
        """Instant ENTENDU (la carte son est en retard sur ce qu'on lui a donne)."""
        return max(self.pos / self.rate - (self.latency * self.speed if self.playing else 0.0), 0.0)

    def close(self) -> None:
        self.playing = False
        if self._stream is not None:
            stream, self._stream = self._stream, None
            stream.stop()
            stream.close()


class App:
    def __init__(self, root: tk.Tk, files: list[Path]) -> None:
        self.root, self.files, self.index = root, files, -1
        self.player = Player()
        self.marks = Marks()
        self.x = np.zeros(1, np.float32)
        self.rate = ba.RATE
        self.bands: dict = {}
        self.view = [0.0, 1.0]
        self.sel: tuple[str, set] | None = None
        self.drag: dict | None = None
        self.last_lane = ba.INSTRUMENTS[0]      # bande visee par Ctrl+A
        self._nudged: tuple | None = None       # selection laissee par la derniere fleche : tant que c'est elle, une seule annulation
        root.title("Drum marks")
        root.configure(bg=T.BG)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        bar = tk.Frame(root, bg=T.BG)
        bar.pack(fill="x", padx=10, pady=(10, 6))
        self.buttons: dict[str, tk.Button] = {}

        def button(key: str, text: str, command, width: int):
            b = tk.Button(bar, text=text, command=command, width=width, bg=T.CARD, fg=T.FG, activebackground=T.HOVER, activeforeground=T.FG,
                          relief="flat", bd=0, font=T.FONT, takefocus=0)       # largeur fixe : un texte qui change ne deplace rien
            b.pack(side="left", padx=(0, 6))
            self.buttons[key] = b
        button("prev", "<", lambda: self.step(-1), 3)
        button("next", ">", lambda: self.step(1), 3)
        button("play", "Play", self.toggle_play, 7)
        button("speed", "Speed x1", self.toggle_speed, 10)
        button("loop", "Loop view: off", self.toggle_loop, 13)
        self.click_on = {}
        for inst in ba.INSTRUMENTS:
            var = tk.BooleanVar(root, value=True)
            self.click_on[inst] = var
            tk.Checkbutton(bar, text=f"{inst} click", variable=var, command=self.refresh_audio, bg=T.BG, fg=COLORS[inst], selectcolor=T.PANEL,
                           activebackground=T.BG, activeforeground=COLORS[inst], font=T.FONT, takefocus=0, bd=0, highlightthickness=0).pack(side="left", padx=2)
        button("undo", "Undo", self.undo, 6)
        button("draft", "Save draft", self.save, 10)
        button("checked", "Save as checked", lambda: self.save(True), 15)
        self.info = tk.Label(root, bg=T.BG, fg=T.MUTED, font=T.FONT, anchor="w")
        self.info.pack(fill="x", padx=10)
        self.canvas = tk.Canvas(root, width=1200, height=HEIGHT, bg=T.TROUGH, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=6)
        self.over = tk.Canvas(root, height=12, bg=T.TROUGH, highlightthickness=0, bd=0)      # l'extrait entier : la partie claire est la vue, clic ou glisser pour y aller
        self.over.pack(fill="x", padx=10)
        self.over.bind("<Configure>", lambda _e: self.redraw())        # sa vraie largeur n'est connue qu'une fois affichee
        for ev in ("<Button-1>", "<B1-Motion>"):
            self.over.bind(ev, lambda e: self.center(e.x / max(self.over.winfo_width(), 1) * self.duration))
        self.message = tk.Label(root, bg=T.BG, fg=T.MUTED, font=T.FONT_SMALL, anchor="w",
                                text="Clic : ajouter   Glisser : deplacer   Clic droit : supprimer   Glisser dans le vide puis Suppr : supprimer plusieurs   "
                                     "Espace : lecture   Molette : zoom   Voice / FX : glisser = zone   Fleches : decaler la selection")
        self.message.pack(fill="x", padx=10, pady=(4, 10))
        c = self.canvas
        c.bind("<Configure>", lambda _e: self.redraw())
        c.bind("<Button-1>", lambda e: self.press(e.x, e.y, bool(e.state & 0x20000)))
        c.bind("<B1-Motion>", lambda e: self.motion(e.x))
        c.bind("<ButtonRelease-1>", lambda e: self.release(e.x))
        c.bind("<Button-3>", lambda e: self.erase(e.x, e.y))
        c.bind("<MouseWheel>", lambda e: self.wheel(e.x, 1 if e.delta > 0 else -1, bool(e.state & 0x1)))
        root.bind("<space>", lambda _e: self.toggle_play())
        root.bind("<Delete>", lambda _e: self.delete_selection())
        for key, way in (("Left", -1), ("Right", 1)):
            for mod, k in (("", 1.0), ("Shift-", 0.2), ("Control-", 4.0)):
                root.bind(f"<{mod}{key}>", lambda _e, d=way * k * NUDGE_S: self.nudge(d))
        root.bind("<Control-a>", lambda _e: self.select_all())
        root.bind("<Control-z>", lambda _e: self.undo())
        root.bind("<Control-s>", lambda _e: self.save())
        root.bind("<Prior>", lambda _e: self.pan(-0.8))
        root.bind("<Next>", lambda _e: self.pan(0.8))
        self._tick_id = None
        self.load(0)
        self.tick()

    # --- fichiers -----------------------------------------------------------------------------------------------
    def load(self, index: int) -> None:
        self.player.close()
        self.index = index
        path = self.files[index]
        self.x, self.rate = bk.read_audio(path)
        self.duration = len(self.x) / self.rate
        self.bands = {i: band_signal(self.x, self.rate, *BANDS[i]) for i in LANES}
        tp = ba.truth_path(path)
        self.marks = Marks(ba.read_truth(tp) if tp.exists() else ba.auto_marks(self.x, self.rate))
        self.sel = self.drag = None
        self.view = [0.0, min(6.0, self.duration)]
        self.player.rate, self.player.pos = self.rate, 0.0
        self.refresh_audio()
        self._sync_loop()
        self.redraw()

    def step(self, d: int) -> None:
        k = self.index + d
        if 0 <= k < len(self.files) and self.confirm_leave():
            self.load(k)

    def save(self, checked: bool = False) -> bool:
        source = "corrige" if checked else self.marks.source           # un brouillon ne declasse pas une reference deja corrigee
        try:
            ba.write_truth(ba.truth_path(self.files[self.index]), self.marks.export(checked), source)
        except OSError as exc:
            messagebox.showerror("Drum marks", f"Enregistrement impossible : {exc}", parent=self.root)
            return False
        self.marks.source, self.marks.dirty = source, False
        self.marks.known = {z for z in ba.ZONES if checked or z in self.marks.known or self.marks.t[z]}
        self.redraw()
        return True

    def confirm_leave(self) -> bool:
        if not self.marks.dirty:
            return True
        ans = messagebox.askyesnocancel("Drum marks", "Enregistrer les corrections de cet extrait ?", parent=self.root)
        return False if ans is None else (self.save() if ans else True)

    def quit(self) -> None:
        if self.confirm_leave():
            self.player.close()
            if self._tick_id is not None:
                self.root.after_cancel(self._tick_id)
            self.root.destroy()

    # --- son ----------------------------------------------------------------------------------------------------
    def refresh_audio(self) -> None:
        self.player.buf = mix_clicks(self.x, self.rate, self.marks.t, [i for i, v in self.click_on.items() if v.get()])

    def toggle_play(self) -> None:
        if self.player.playing:
            at = self.player.time()
            self.player.close()
            self.player.pos = at * self.rate
        else:
            if self.player.pos >= len(self.x) - 2:
                self.player.pos = self.view[0] * self.rate
            try:
                self.player.play()
            except Exception as exc:
                self.player.close()
                messagebox.showerror("Drum marks", f"Lecture impossible : {exc}", parent=self.root)
        self.buttons["play"].config(text="Pause" if self.player.playing else "Play")

    def toggle_speed(self) -> None:
        self.player.speed = 0.5 if self.player.speed == 1.0 else 1.0
        self.buttons["speed"].config(text="Speed x0.5" if self.player.speed == 0.5 else "Speed x1")

    def toggle_loop(self) -> None:
        on = self.player.loop is None
        self.player.loop = (0.0, 1.0) if on else None
        self.buttons["loop"].config(text="Loop view: on" if on else "Loop view: off")
        self._sync_loop()
        if on:
            self.player.pos = self.view[0] * self.rate

    def _sync_loop(self) -> None:
        if self.player.loop is not None:
            self.player.loop = (self.view[0], self.view[1])

    def tick(self) -> None:
        t = self.player.time()
        if self.player.playing and self.player.loop is None and not self.view[0] <= t <= self.view[1]:
            self.set_view(t, t + self.view[1] - self.view[0])          # la vue suit la lecture, page par page
        self.canvas.delete("head")
        if self.view[0] <= t <= self.view[1]:
            px = self.to_px(t)
            self.canvas.create_line(px, 0, px, HEIGHT, fill=T.FG, tags="head")
        self.buttons["play"].config(text="Pause" if self.player.playing else "Play")
        self._tick_id = self.root.after(33, self.tick)

    # --- vue ----------------------------------------------------------------------------------------------------
    @property
    def width(self) -> int:
        w = self.canvas.winfo_width()
        return w if w > 1 else int(self.canvas["width"])

    def to_px(self, t: float) -> float:
        return (t - self.view[0]) / (self.view[1] - self.view[0]) * self.width

    def to_t(self, px: float) -> float:
        return self.view[0] + px / self.width * (self.view[1] - self.view[0])

    def set_view(self, a: float, b: float) -> None:
        span = min(max(b - a, MIN_VIEW_S), self.duration)
        a = min(max(a, 0.0), self.duration - span)
        self.view = [a, a + span]
        self._sync_loop()
        self.redraw()

    def pan(self, pages: float) -> None:
        span = self.view[1] - self.view[0]
        self.set_view(self.view[0] + pages * span, self.view[1] + pages * span)

    def wheel(self, px: float, direction: int, shift: bool) -> None:
        if shift:
            self.pan(-0.2 * direction)
            return
        t, k = self.to_t(px), 0.8 if direction > 0 else 1.25
        a = t - (t - self.view[0]) * k
        self.set_view(a, a + (self.view[1] - self.view[0]) * k)        # l'instant sous la souris ne bouge pas

    def center(self, t: float) -> None:
        half = (self.view[1] - self.view[0]) / 2
        self.set_view(t - half, t + half)

    # --- marques ------------------------------------------------------------------------------------------------
    @staticmethod
    def lane(y: float) -> str | None:
        k = int((y - WAVE_H) // LANE_H)
        return LANES[k] if y >= WAVE_H and k < len(LANES) else None

    def grab_s(self) -> float:
        return GRAB_PX / self.width * (self.view[1] - self.view[0])

    def snap(self, inst: str, t: float) -> float:
        """Cale sur l'attaque la plus proche (+-15 ms) ; un hat se cale sur les aigus seuls (le kick d'a cote monte plus fort)."""
        return ba._attack(self.bands[inst] if inst == "hat" else self.x, self.rate, t, 0.015, 0.018)

    def press(self, px: float, y: float, exact: bool = False) -> None:
        inst, t = self.lane(y), min(max(self.to_t(px), 0.0), self.duration)
        if inst is None:
            self.player.pos = t * self.rate
            return
        self.last_lane = inst
        zone = inst in ba.ZONES
        self.drag = {"inst": inst, "px": px, "mark": None if zone else self.marks.nearest(inst, t, self.grab_s()), "moved": False, "exact": exact, "end": px,
                     "edge": self.marks.edge_at(inst, t, self.grab_s()) if zone else None}
        self.sel = None
        self.redraw()

    def motion(self, px: float) -> None:
        d = self.drag
        if d is None or (not d["moved"] and abs(px - d["px"]) < 4):
            return
        if d["mark"] is not None:
            if not d["moved"]:
                self.marks.snapshot()
            d["mark"] = self.marks.move(d["inst"], d["mark"], min(max(self.to_t(px), 0.0), self.duration))
        if d["edge"] is not None:
            old, fixed = d["edge"]
            t = min(max(self.to_t(px), 0.0), self.duration)
            if abs(t - fixed) >= ZONE_MIN_S:
                if not d["moved"]:
                    self.marks.snapshot()
                self.marks.remove(d["inst"], [old])
                new = (min(t, fixed), max(t, fixed))
                bisect.insort(self.marks.t[d["inst"]], new)            # la fusion avec une voisine attend la fin du geste
                self.marks.dirty = True
                d["edge"], d["moved"] = (new, fixed), True
            self.redraw()
            return
        d["moved"], d["end"] = True, px
        self.redraw()

    def release(self, px: float) -> None:
        d, self.drag = self.drag, None
        if d is None:
            return
        inst = d["inst"]
        if inst in ba.ZONES:
            a, b = sorted(min(max(self.to_t(q), 0.0), self.duration) for q in (d["px"], px))
            if d["edge"] is not None and d["moved"]:
                self.marks.t[inst] = ba.merge_zones(self.marks.t[inst])
            elif d["moved"] and b - a >= ZONE_MIN_S:
                self.marks.snapshot()
                self.marks.paint(inst, a, b)
            elif not d["moved"]:
                hit = self.marks.zone_at(inst, a)
                self.sel = (inst, {hit}) if hit else None
            self.redraw()
            return
        if d["mark"] is None and d["moved"]:                            # glisser dans le vide : selection
            a, b = sorted((self.to_t(d["px"]), self.to_t(px)))
            self.sel = (inst, {t for t in self.marks.t[inst] if a <= t <= b})
        elif d["mark"] is None:
            t = min(max(self.to_t(px), 0.0), self.duration)
            t = t if d["exact"] else self.snap(inst, t)
            if self.marks.nearest(inst, t, 0.004) is None:              # deja marquee la : le recalage retombe sur la meme attaque
                self.marks.snapshot()
                self.marks.add(inst, t)
        else:
            self.sel = (inst, {d["mark"]})
        self.refresh_audio()
        self.redraw()

    def erase(self, px: float, y: float) -> None:
        inst = self.lane(y)
        if inst in ba.ZONES:
            t = self.marks.zone_at(inst, self.to_t(px))
        else:
            t = self.marks.nearest(inst, self.to_t(px), self.grab_s()) if inst else None
        if t is not None:
            self.marks.snapshot()
            self.marks.remove(inst, [t])
            self.sel = None
            self.refresh_audio()
            self.redraw()

    def delete_selection(self) -> None:
        if self.sel and self.sel[1]:
            self.marks.snapshot()
            self.marks.remove(*self.sel)
            self.sel = None
            self.refresh_audio()
            self.redraw()

    def select_all(self) -> None:
        self.sel = (self.last_lane, set(self.marks.t[self.last_lane]))
        self.redraw()

    def nudge(self, dt: float) -> None:
        """Decale la selection. Une suite de fleches sur la meme selection est UNE seule annulation."""
        if not self.sel or not self.sel[1] or self.drag is not None:
            return
        if self._nudged is None or self._nudged is not self.sel:
            self.marks.snapshot()
        self.sel = self._nudged = (self.sel[0], self.marks.shift(*self.sel, dt, self.duration))
        self.refresh_audio()
        self.redraw()

    def undo(self) -> None:
        if self.marks.undo():
            self.sel = None
            self.refresh_audio()
            self.redraw()

    # --- dessin -------------------------------------------------------------------------------------------------
    def _wave(self, sig, y0: float, h: float, color: str) -> None:
        a, b = int(self.view[0] * self.rate), int(self.view[1] * self.rate)
        seg, w = np.abs(sig[a:b]), self.width
        if len(seg) < w or w < 2:
            return
        top = float(np.abs(sig).max()) or 1.0
        v = np.maximum.reduceat(seg, np.linspace(0, len(seg), w, endpoint=False).astype(int)) / top * (h / 2 - 3)
        mid, px = y0 + h / 2, np.arange(w)
        pts = np.concatenate((np.stack((px, mid - v), 1), np.stack((px, mid + v), 1)[::-1]))
        self.canvas.create_polygon(*pts.ravel().tolist(), fill=color, outline="")

    def _draw_zones(self, zone: str, y: float) -> None:
        c, chosen = self.canvas, self.sel[1] if self.sel and self.sel[0] == zone else ()
        shown = [(q, self.to_px(q[0]), self.to_px(q[1])) for q in self.marks.t[zone] if q[1] >= self.view[0] and q[0] <= self.view[1]]
        for _q, a, b in shown:
            c.create_rectangle(a, y + 4, b, y + LANE_H - 4, fill=T.mix(COLORS[zone], T.TROUGH, 0.82), outline="", tags=("zone", zone))
        self._wave(self.bands[zone], y, LANE_H, T.mix(COLORS[zone], T.TROUGH, 0.6))
        for q, a, b in shown:
            c.create_rectangle(a, y + 4, b, y + LANE_H - 4, outline=T.FG if q in chosen else COLORS[zone], width=2)
        state = len(self.marks.t[zone]) or ("none" if zone in self.marks.known else "to mark")
        c.create_text(8, y + 6, anchor="nw", text=f"{zone.upper()}  {state}", fill=T.FG, font=T.FONT_KICKER)

    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        self._wave(self.x, 0, WAVE_H, T.FAINT)
        for k, inst in enumerate(LANES):
            y = WAVE_H + k * LANE_H
            c.create_line(0, y, self.width, y, fill=T.SEPARATOR)
            if inst in ba.ZONES:
                self._draw_zones(inst, y)
                continue
            self._wave(self.bands[inst], y, LANE_H, T.mix(COLORS[inst], T.TROUGH, 0.72))
            chosen = self.sel[1] if self.sel and self.sel[0] == inst else ()
            v = self.marks.t[inst]
            for t in v[bisect.bisect_left(v, self.view[0]):bisect.bisect_right(v, self.view[1])]:
                px = self.to_px(t)
                c.create_line(px, y + 4, px, y + LANE_H - 4, fill=T.FG if t in chosen else COLORS[inst], width=2, tags=("mark", inst))
            c.create_text(8, y + 6, anchor="nw", text=f"{inst.upper()}  {len(v)}", fill=T.FG, font=T.FONT_KICKER)
        d = self.drag
        if d and d["mark"] is None and d["edge"] is None and d["moved"]:
            y = WAVE_H + LANES.index(d["inst"]) * LANE_H
            c.create_rectangle(d["px"], y + 1, d["end"], y + LANE_H - 1, outline=T.FG, dash=(3, 3))
        self.over.delete("all")
        k = max(self.over.winfo_width(), 1) / self.duration
        self.over.create_rectangle(self.view[0] * k, 2, max(self.view[1] * k, self.view[0] * k + 6), 10, fill=T.MUTED, outline="")
        state = "checked" if self.marks.source != "automatique" else "automatic, to check"
        self.info.config(text=f"{self.index + 1} / {len(self.files)}   {self.files[self.index].name}   [{state}]{'   *' if self.marks.dirty else ''}")


def find_files(paths) -> list[Path]:
    out: list[Path] = []
    for p in map(Path, paths):
        out += sorted(q for q in p.iterdir() if q.suffix.lower() in AUDIO_EXT) if p.is_dir() else [p] if p.exists() else []
    return out


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    files = find_files(args)
    if not files:
        print("Donne un dossier d'extraits ou un fichier audio : python tools/annoter_drums.py <dossier>", file=sys.stderr)
        return 1
    root = tk.Tk()
    App(root, files)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
