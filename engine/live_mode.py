"""Fond Live dessine en GL depuis l'analyse commune (#501, #510) : plus de ffmpeg ni de seconde ouverture du micro.

Le spectre (`--style analyzer`, barres ou courbe) garde le dessin de `showfreqs` : memes echelles de frequence et d'amplitude, meme gain, memes
nombres de barres et d'espaces (mesures sur le vrai filtre, voir docs/fonctions/fond.md). Ce qui change est le mouvement :

- une ATTAQUE n'attend pas le milieu de la fenetre : un deuxieme spectre, dont la fenetre ne redescend qu'en `FALL_S` du cote du present, est ajoute la ou
  il depasse nettement ce que les sons deja la expliquent. Un son stable garde donc exactement le trace fin de la fenetre de Hann ;
- `averaging` (Smoothing) ne regle plus que la RETOMBEE ; la montee est immediate ;
- une image par image d'ecran, au lieu de 30 par seconde.

L'onde (`--style radio`) garde le dessin de `showwaves` en `cline` : le dernier 1/30 s, un trait vertical centre par echantillon, empiles par colonne.

`LiveTracker` (numpy) se teste sans fenetre ; `LiveGL` dessine ; `LiveSource` a la meme interface que `NativeModeSource`. L'analyse se fait dans le fil GL
(une FFT par image). `CASUAL_LIVE_FFMPEG=1` revient au producteur ffmpeg.
"""
from __future__ import annotations

import math
import threading

import moderngl

from engine.deps import np
from engine.native_modes import SHADER_DIR, NativeModeSource, bar_scale
from engine.programs import make_program

STYLES = ("analyzer", "radio")      # styles d'audio2wave_live dessines ici (tous)
FALL_S = 0.006              # retombee de la fenetre d'analyse du cote du present
FAST_WIN = 512              # fenetre du spectre des attaques (la courbe, elle, est analysee sur 2048)
FAST_OVER = 1.4             # il ne compte que la ou il depasse d'autant ce que les sons stables y laissent fuir
AVERAGING_FPS = 30.0        # `averaging` est un nombre d'images a 30 images/s : duree de retombee
MAX_COLS = 2048
PEAK_HOLD_S = 0.4           # look Neon (#511) : le trait de crete reste en haut, puis retombe
NEON_REACH = 7              # barres voisines au plus que la lueur regarde (6 dans le shader, plus la barre d'a cote d'un pixel)
PEAK_FALL_S = 0.6           # ... de toute la hauteur en ce temps
WAVE_ROWS = 16              # onde : traits empiles par colonne (les amplitudes de ses echantillons, triees)


def split_hann(n: int, fall: int):
    """Fenetre de Hann coupee en deux : montee lente, retombee en `fall` echantillons a la fin. Memes sommes (w et w^2) qu'une Hann ordinaire."""
    fall = max(2, min(fall, n // 2))
    rise = n - fall
    up = 0.5 - 0.5 * np.cos(np.pi * (np.arange(rise) + 0.5) / rise)
    down = 0.5 + 0.5 * np.cos(np.pi * (np.arange(fall) + 0.5) / fall)
    return np.concatenate([up, down]).astype(np.float32)


def freq_scale(kind: str, bins: int, cols: int):
    """Colonnes [debut, fin[ (flottants) de chaque frequence, comme `showfreqs` : `lin` ; `log` = graves etales ; `rlog` = aigus etales."""
    f = np.arange(bins + 1, dtype=np.float64)
    if kind == "log":
        x = cols - np.power(float(cols), (bins - f - 1.0) / (bins - 1.0))
    elif kind == "rlog":
        x = np.power(float(cols), f / (bins - 1.0))
    else:
        x = f * cols / bins
    return x[:-1], x[1:]


def amp_scale(a, kind: str):
    """Hauteur 0..1 d'une amplitude, comme l'`ascale` de `showfreqs`."""
    a = np.clip(a, 0.0, 1.0)
    if kind == "log":
        return 1.0 - np.log(np.maximum(a, 1e-6)) / math.log(1e-6)
    if kind == "sqrt":
        return np.sqrt(a)
    if kind == "cbrt":
        return np.cbrt(a)
    return a


def column_map(kind: str, bins: int, cols: int):
    """(premiere, derniere + 1) frequence qui touche chaque colonne : la barre d'une colonne est la plus haute d'entre elles."""
    start, end = freq_scale(kind, bins, cols)
    left = np.floor(start)
    right = np.maximum.accumulate(left + np.maximum(end - start, 1.0))       # au moins une colonne par frequence
    c = np.arange(cols)
    last = np.maximum(np.searchsorted(left, c, side="right"), 1)
    first = np.minimum(np.searchsorted(right, c, side="right"), last - 1)
    return first.astype(np.int64), last.astype(np.int64)


class LiveTracker:
    """Du tampon audio aux hauteurs de colonnes (0..1). `update(ring, rate, dt, args)` puis lire `heights`."""

    def __init__(self, module, width: int) -> None:
        self.module, self.width = module, width
        self.heights = np.zeros(1, dtype=np.float32)
        self.peaks = np.zeros(1, dtype=np.float32)                   # look Neon : trait de crete de chaque barre
        self._held = np.zeros(1, dtype=np.float32)                   # ... et depuis combien de temps il est tenu
        self.wave = np.zeros((WAVE_ROWS, 1), dtype=np.float32)      # onde : demi-hauteurs 0..1, une rangee par trait
        self._cache: dict = {}

    def _once(self, key, make):
        if key not in self._cache:
            if len(self._cache) > 24:
                self._cache.clear()
            self._cache[key] = make()
        return self._cache[key]

    def columns(self, args) -> int:
        return max(1, min(MAX_COLS, int(self.module.resolve_bars(args, self.width))))

    def _spectrum(self, ring, rate: float, band: float, win: int, gain: float, fall_s: float | None = None):
        """Amplitudes des `win / 2 + 1` frequences, a l'echelle de `showfreqs` (|X| / somme des w^2)."""
        n = max(16, int(round(win * rate / band)))
        w = self._once(("win", n, fall_s), lambda: split_hann(n, n // 2 if fall_s is None else int(fall_s * rate)))
        mag = np.abs(np.fft.rfft(ring.latest(n) * w)) * (gain / float(np.sum(w * w)))
        bins = win // 2 + 1
        return mag[:bins] if len(mag) >= bins else np.pad(mag, (0, bins - len(mag)))

    def _leak(self, rate: float, band: float, win: int):
        """Table (frequence, frequence) : ce qu'un son stable laisse fuir chez ses voisines avec la fenetre des attaques."""
        n = max(16, int(round(win * rate / band)))
        w = split_hann(n, int(FALL_S * rate))
        resp = np.abs(np.fft.rfft(w, 8 * n))                       # huit points par frequence : l'enveloppe des lobes, pas leurs creux
        bins = win // 2 + 1
        env = np.array([resp[max(0, 8 * d - 8):8 * d + 9].max() for d in range(bins)]) / resp[0]
        env = np.maximum.accumulate(env[::-1])[::-1]
        return env[np.abs(np.arange(bins)[:, None] - np.arange(bins)[None, :])].astype(np.float32)

    def spectrum_heights(self, ring, rate: float, args, cols: int):
        band = float(args.max_freq * 2 if args.max_freq > 0 else 44100)
        win = int(self.module.live_win_size(args, int(band)))
        gain = 10.0 ** (self.module.resolve_gain(args) / 20.0)
        mag = self._spectrum(ring, rate, band, win, gain)
        fast_win = min(win, FAST_WIN)
        step = win // fast_win
        fast = self._spectrum(ring, rate, band, fast_win, gain, FALL_S)
        pad = np.pad(mag, (step // 2, step - 1 - step // 2 + (-len(mag)) % step), mode="edge")
        steady = pad[:len(fast) * step].reshape(len(fast), step).max(axis=1)
        leak = (self._once(("leak", rate, band, fast_win), lambda: self._leak(rate, band, fast_win)) * steady).max(axis=1)
        fast = np.where(fast > FAST_OVER * leak, fast, 0.0)
        if fast.any():
            mag = np.maximum(mag, np.interp(np.arange(len(mag)) / step, np.arange(len(fast)), fast))
        first, last = self._once(("map", args.freq_scale, len(mag), cols), lambda: column_map(args.freq_scale, len(mag), cols))
        idx = np.empty(2 * cols, dtype=np.int64)
        idx[0::2], idx[1::2] = first, last
        peak = np.maximum.reduceat(np.append(mag, 0.0), idx)[0::2]
        return amp_scale(peak, args.amp_scale)

    def update_wave(self, ring, rate: float, args, cols: int) -> None:
        """Le dernier 1/30 s. Les colonnes sont calees sur le numero ABSOLU des echantillons : d'une image a l'autre l'onde glisse d'un nombre entier de
        colonnes, chacune gardant sa forme (sinon elle tremble)."""
        step = rate / (AVERAGING_FPS * cols)
        for _ in range(3):                             # le tampon peut avancer entre les deux lectures
            total = int(ring.total)
            x = ring.latest(int(math.ceil((cols + 2) * step)) + 2)
            if ring.total == total:
                break
        edges = np.floor((np.floor(total / step) - cols + np.arange(cols + 1)) * step).astype(np.int64) - (total - len(x))
        start, count = edges[:-1], np.maximum(np.diff(edges), 1)
        widest = int(count.max())
        idx = np.clip(start[None, :] + np.arange(widest)[:, None], 0, len(x) - 1)
        mag = np.sort(np.where(np.arange(widest)[:, None] < count[None, :], np.abs(x[idx]), -1.0), axis=0)      # -1 : hors de la colonne, rangees du haut
        rows = widest - count + ((np.arange(WAVE_ROWS)[:, None] + 0.5) * count / WAVE_ROWS).astype(np.int64)
        gain = 10.0 ** (self.module.resolve_gain(args) / 20.0)
        self.wave = bar_scale(np.take_along_axis(mag, rows, axis=0) * gain, args.amp_scale).astype(np.float32)

    def update(self, ring, rate: float, dt: float, args) -> None:
        cols = self.columns(args)
        if args.style == "radio":
            self.update_wave(ring, rate, args, cols)
            return
        if len(self.heights) != cols:                 # nombre de barres change : l'ancienne forme est etiree, pas de retour a zero
            old = self.heights
            self.heights = np.interp((np.arange(cols) + 0.5) / cols, (np.arange(len(old)) + 0.5) / len(old), old).astype(np.float32)
            self.peaks, self._held = self.heights.copy(), np.zeros(cols, dtype=np.float32)
        want = self.spectrum_heights(ring, rate, args, cols)
        tau = max(0.0, float(args.averaging) - 1.0) / AVERAGING_FPS
        keep = math.exp(-min(max(dt, 1e-4), 0.25) / tau) if tau > 0 else 0.0
        self.heights = np.maximum(want, want + (self.heights - want) * keep).astype(np.float32)
        held = self._held + dt
        fall = np.clip(held - PEAK_HOLD_S, 0.0, dt) / PEAK_FALL_S
        peaks = self.peaks - fall
        self._held = np.where(self.heights >= peaks, 0.0, held).astype(np.float32)
        self.peaks = np.maximum(self.heights, peaks).astype(np.float32)


def read_color(spec: str):
    """Une couleur ffmpeg (`0xRRGGBB`, `#rrggbb`, nom) en 0..1 ; None si elle est inconnue (nom a moitie tape). Jamais de sous-processus : fil GL."""
    text = str(spec).strip().split("@")[0]
    if text.lower().startswith("0x"):
        text = "#" + text[2:]
    try:
        from PIL import ImageColor
        return tuple(v / 255.0 for v in ImageColor.getrgb(text)[:3])
    except (ValueError, ImportError):
        return None


def key_alpha(color) -> float:
    """Ce que le `colorkey` d'audio2wave (noir, 0.03:0.15) laisse d'une couleur posee sur un fond qui n'est pas noir."""
    d = math.sqrt(sum(c * c for c in color) / 3.0)
    return min(1.0, max(0.0, (d - 0.03) / 0.15))


def neon_rows(heights, peaks):
    """Donnees du look Neon : hauteurs, cretes, puis la plus haute et la plus basse barre a `NEON_REACH` colonnes a la ronde. Loin de toute barre le
    shader n'a alors rien a calculer (la lueur coutait 1,5 ms de trop en 1080p avec 344 barres)."""
    near = np.lib.stride_tricks.sliding_window_view(np.pad(heights, NEON_REACH, mode="edge"), 2 * NEON_REACH + 1)
    return np.stack([heights, peaks, near.max(axis=1), near.min(axis=1)])


class LiveGL:
    """Ressources GL d'un contexte. `draw(tracker, args)` rend `out_tex` (RGB8, premiere rangee = haut)."""

    def __init__(self, ctx, size: tuple[int, int], module) -> None:
        self.ctx, self.size, self.module = ctx, size, module
        self.prog = make_program(ctx, (SHADER_DIR / "quad.vert").read_text(encoding="utf-8"), (SHADER_DIR / "mode_live.frag").read_text(encoding="utf-8"))
        self.vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4").tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "2f", "in_pos")])
        self.out_tex = ctx.texture(size, 3)
        self.out_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.out_fbo = ctx.framebuffer(color_attachments=[self.out_tex])
        self.data_tex = None
        self._spec = None
        self._ink, self._bg = (0.5, 0.5, 0.5), (0.0, 0.0, 0.0)

    def _colors(self, args):
        spec = (str(args.colors), str(args.bg_color), bool(args.stereo), args.style == "radio")
        if spec != self._spec:
            self._spec = spec
            parts = [read_color(c) for c in spec[0].split("|") if c.strip()]
            bg = read_color(spec[1])
            if parts and None not in parts:
                ink = parts[0]
                if spec[2]:                            # stereo, la ou les canaux se recouvrent : showfreqs les additionne, showwaves en fait la moyenne
                    ink = tuple(min(1.0, (a + b) * (0.5 if spec[3] else 1.0)) for a, b in zip(ink, parts[1] if len(parts) > 1 else ink))
                self._ink = ink
            if bg is not None:
                self._bg = bg
        return self._ink, self._bg

    def _set(self, **values) -> None:
        for name, value in values.items():
            if name in self.prog:
                self.prog[name].value = value

    def upload(self, data) -> None:
        rows, cols = data.shape
        if self.data_tex is None or self.data_tex.size != (cols, rows):
            if self.data_tex is not None:
                self.data_tex.release()
            self.data_tex = self.ctx.texture((cols, rows), 1, dtype="f4")
            self.data_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.data_tex.write(np.ascontiguousarray(data, dtype="f4").tobytes())

    def draw(self, tracker: LiveTracker, args):
        ink, bg = self._colors(args)
        wave = args.style == "radio"
        neon = getattr(args, "look", "classic") == "neon" and not wave
        data = tracker.wave if wave else neon_rows(tracker.heights, tracker.peaks) if neon else tracker.heights.reshape(1, -1)
        self.upload(data)
        cols = data.shape[1]
        cell = self.size[0] / cols
        gap = min(max(float(args.bar_gap), 0.0), self.module.MAX_BAR_GAP)
        self._set(u_size=(float(self.size[0]), float(self.size[1])), u_cols=cols, u_line=2 if wave else int(args.shape == "line"), u_data=0,
                  u_gap=min(max(1.0, cell * gap), cell * self.module.MAX_BAR_GAP) if gap > 0 else 0.0, u_half=max(1.0, self.size[1] / 720.0), u_neon=int(neon), u_px=self.size[1] / 720.0,
                  u_ink=ink, u_bg=bg, u_alpha=key_alpha(ink) if any(bg) else 1.0)
        self.data_tex.use(0)
        self.out_fbo.use()
        self.ctx.viewport = (0, 0, *self.size)
        self.ctx.disable(moderngl.BLEND | moderngl.DEPTH_TEST)
        self.vao.render(moderngl.TRIANGLE_STRIP)
        return self.out_tex

    def release(self) -> None:
        for obj in (self.data_tex, self.vao, self.vbo, self.out_fbo, self.out_tex):
            try:
                if obj is not None:
                    obj.release()
            except Exception:
                pass


class LiveSource(NativeModeSource):
    """Le fond Live de la session. `args` est l'objet `session.live_args` lui-meme (la fenetre de reglages le modifie en place, il est relu a chaque image)."""

    def __init__(self, module, args, size: tuple[int, int], audio, status: dict | None = None) -> None:
        stereo = getattr(args, "stereo", False)
        super().__init__("live", module, args, size, audio, status)
        args.stereo = stereo                          # la classe mere le coupe pour Snap et Ridge ; ici il garde la luminosite du trace
        self.tracker = LiveTracker(module, size[0])
        self._last = None
        self._device, self._following = args.device, False

    def supports(self, args=None) -> bool:
        return getattr(args or self.args, "style", "") in STYLES

    def render(self, ctx, now: float):
        if self._gl is None or self._gl_ctx is not ctx:
            if self._gl is not None:
                self._gl.release()
            self._gl, self._gl_ctx = LiveGL(ctx, self.size, self.module), ctx
        dt = 1.0 / 60.0 if self._last is None else now - self._last
        self._last = now
        if self.args.device != self._device and not self._following:      # l'entree choisie dans le panneau : l'analyse suit (hors fil GL)
            self._device, self._following = self.args.device, True

            def follow(name=self._device) -> None:
                try:
                    self._follow_device(name)
                finally:
                    self._following = False
            threading.Thread(target=follow, name="live-entree", daemon=True).start()
        self.tracker.update(self.audio.ring, float(self.audio.rate), dt, self.args)
        return self._gl.draw(self.tracker, self.args)
