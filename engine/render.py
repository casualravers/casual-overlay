"""Rendu : bruit, texte et logo, `Renderer` (passes GL) et garde-fou de charge GPU.

Extrait tel quel de `audio2wave_gl` (qui re-exporte ces noms).
"""
from __future__ import annotations

import math
import os
import random
import time
from pathlib import Path

from core import cell_styles
from core import params_schema
from core import melt_styles
from core import xfx as xfx_core
from core import sessionlog
from core import symetrie
from core import doodles
from core import qrcode
from core.audio_layers import (EFFECTS, HIT_SOURCES, DownbeatGate, EffectBank, GlitchTrigger, LayerFilter, SourceMixer, accent_vectors, auto_fx, auto_sources, has_kick, kick_push, layer_levels,
                               phrase_boost, ripple_on_downbeat, NO_KICK, RIPPLE_FX, SILENT)
from core.pulse import cycle_seconds, swell as pulse_swell
from core import strobe_auto as core_strobe
from core.strobe_auto import StrobeBrain
from core.automation import FX_EFFECTS
from core import foudre_styles as fstyles
from core.foudre import MAX_PULSES, MAX_SEGMENTS, W_TRUNK, Lightning, contour_roots, phase_ceiling
from core.foudre_breath import NEUTRAL as BREATH_NEUTRAL
from core.fractal import Mandala
from core.foudre_breath import Breather
from core import macros
from core.controls import STROBE_COOLDOWN_S, STROBE_FLASH_S, StrobeLimiter, _unit, build_flash_s, build_strobe_hz, effective_tempo, lightning_on, lightning_via_strobe, spectral_hue, strobe_flash_on
from core.params import DEFAULT_PARAMS, FX_NAMES
from core import reaction
from core.recording import cover_uv as fit_cover, fit_rect
from core.drop import NEUTRAL as DROP_NEUTRAL, DropFx
from core.brain import FxEdge
from core import textfx
from core import stotex
from core import halo_types
from core import holo as core_holo
from core import bgscale, gpu_level as core_gpu
from core import noise_drive
from core.noise_drive import NOISE_SMOOTH, NOISE_SPEED, NoiseDrive, _hash01, noise_value      # noqa: F401 (re-exportes par la facade)
from core import routing
from core import sto_fields
from core.hue_beat import HueBeat
from core.textfx import FillClock, OlaClock, clean_fill, clean_ola, fill_times, tile_batch
from engine.textfill import TextPattern
from core import explain as core_explain
from engine.deps import PIL_Image, PIL_ImageDraw, PIL_ImageFont, moderngl, np
from core import shader_variants
from engine.programs import make_program
from engine.variants import LiveProgram
from core import plant as core_plant
from engine.plant import PlantAtlas
from engine.reaction import PlantArgs, ReactionDiffusion
from engine.video import LogoVideo

SHADER_DIR = Path(__file__).resolve().parent.parent / "gl_shaders"
MELT_FADE = 0.1            # fonte acide : le liseré, l'acide et les bandes arrivent en fondu sur les premiers 10 % de la dissolution (#388)
BRAIN_HEALTH_S = 1.0       # visualizer du cerveau (#192) : jauges de sante publiees au plus une fois par seconde
BRAIN_BANDS_S = 0.1        # niveaux par couche (jauge sources du cerveau) : au plus 10 fois par seconde


def brain_cause(source: str | None) -> str | None:
    """Instrument qui declenche un effet, d'apres le nom de sa source (`core.audio_layers`) : kick / basses -> kick, snare / caisse ->
    snare, aigus / frappes / hats -> hihat, sinon None."""
    src = str(source or "")
    if "kick" in src or "basses" in src:
        return "kick"
    if "snare" in src or "caisse" in src:
        return "snare"
    if "aigus" in src or "frappes" in src or "hats" in src:
        return "hihat"
    return None


def drop_audio(vecs, dv) -> list:
    """Audio vu par les quatre effets d'une couche pendant un Drop : ondulation sur la rafale, onde de choc qui part de l'instant du drop,
    glitch et aberration sur le « kick » du drop (chaque vecteur : basses, aigus, kick, secondes depuis le kick)."""
    out = [list(map(float, v)) for v in vecs]
    out[0][0] = max(out[0][0], 0.8 * dv.boost)
    out[1][2], out[1][3] = max(out[1][2], dv.kick), min(out[1][3], dv.since)
    out[2][2] = max(out[2][2], dv.kick)
    out[3][2] = max(out[3][2], dv.kick)
    return out


def layer_effects(params: dict) -> tuple[list[float], list[float]]:
    """Intensites effectives (interrupteur x intensite x intensite globale) des quatre effets de
    deformation : (fond, logo). Lie, le logo reprend celles du fond."""
    master = float(params["master"])
    bg = [float(params["fx_on"][i]) * float(params["fx_int"][i]) * master for i in range(FX_EFFECTS)]
    if float(params["fx_link"]) >= 0.5:
        return bg, list(bg)
    return bg, [float(params["fxl_on"][i]) * float(params["fxl_int"][i]) * master for i in range(FX_EFFECTS)]


# --- Rendu ------------------------------------------------------------------------

class ShaderError(Exception):
    pass


def load_logo(path: Path):
    """PNG -> tableau uint8 RGBA premultiplie (premiere ligne = haut), <= 2048 px."""
    return _premultiplied(PIL_Image.open(path).convert("RGBA"))


# Polices proposees dans la GUI (nom affiche -> fichier Windows). Seules celles presentes sur le
# poste sont listees; un chemin vers un .ttf/.otf quelconque est aussi accepte.
TEXT_FONTS = {
    "Bahnschrift": "bahnschrift.ttf", "Arial Black": "ariblk.ttf", "Impact": "impact.ttf",
    "Segoe UI Black": "seguibl.ttf", "Segoe UI Bold": "segoeuib.ttf", "Arial Bold": "arialbd.ttf",
    "Verdana Bold": "verdanab.ttf", "Trebuchet MS Bold": "trebucbd.ttf", "Tahoma Bold": "tahomabd.ttf",
    "Georgia Bold": "georgiab.ttf", "Times New Roman Bold": "timesbd.ttf", "Comic Sans MS Bold": "comicbd.ttf",
    "Consolas Bold": "consolab.ttf", "Courier New Bold": "courbd.ttf",
}
AUTO_FONT_ORDER = ("Bahnschrift", "Arial Black", "Impact", "Segoe UI Black", "Arial Bold")


def font_dirs() -> list[Path]:
    dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    return dirs


def available_fonts() -> dict[str, Path]:
    """Polices de TEXT_FONTS effectivement installees: nom -> chemin."""
    found = {}
    for name, filename in TEXT_FONTS.items():
        for directory in font_dirs():
            if (directory / filename).is_file():
                found[name] = directory / filename
                break
    return found


def load_font(font: str, size: int):
    """Police PIL pour un nom de TEXT_FONTS, un chemin de fichier, ou "auto"; repli sur la police
    integree de Pillow si rien n'est trouve (jamais d'exception: un texte doit toujours s'afficher)."""
    installed = available_fonts()
    candidates: list[Path] = []
    if font and font != "auto":
        if font in installed:
            candidates.append(installed[font])
        elif Path(font).is_file():
            candidates.append(Path(font))
    if not candidates:
        candidates += [installed[name] for name in AUTO_FONT_ORDER if name in installed]
    for path in candidates:
        try:
            return PIL_ImageFont.truetype(str(path), size)
        except OSError:
            continue
    try:
        return PIL_ImageFont.load_default(size)
    except TypeError:          # Pillow < 10.1: pas de taille pour la police integree
        return PIL_ImageFont.load_default()


def render_text(text: str, font: str = "auto", color: str = "#ffffff", align: str = "center",
                size: int = 256):
    """Texte (plusieurs lignes possibles) -> tableau uint8 RGBA premultiplie, comme load_logo().
    None si le texte est vide. Une marge transparente de 0,18 x la taille entoure le texte, pour
    que le contour lumineux ne soit pas coupe par le bord du rectangle."""
    if not text or not text.strip():
        return None
    fnt = load_font(font, size)
    spacing = int(size * 0.15)
    align = align if align in ("left", "center", "right") else "center"
    draw = PIL_ImageDraw.Draw(PIL_Image.new("L", (8, 8)))
    box = draw.multiline_textbbox((0, 0), text, font=fnt, align=align, spacing=spacing)
    # Pillow renvoie des flottants pour un texte sur plusieurs lignes (et des entiers pour une ligne).
    left, top, right, bottom = math.floor(box[0]), math.floor(box[1]), math.ceil(box[2]), math.ceil(box[3])
    pad = int(size * 0.18)
    img = PIL_Image.new("RGBA", (max(right - left, 1) + 2 * pad, max(bottom - top, 1) + 2 * pad), (0, 0, 0, 0))
    r, g, b = (int(round(c * 255)) for c in hex_to_rgb(color, "#ffffff"))
    PIL_ImageDraw.Draw(img).multiline_text((pad - left, pad - top), text, font=fnt, fill=(r, g, b, 255),
                                           align=align, spacing=spacing)
    return _premultiplied(img)


def _runs(flags) -> list[tuple[int, int]]:
    """Plages [debut, fin[ des suites de valeurs vraies d'un tableau booleen 1D."""
    f = np.concatenate(([False], np.asarray(flags, dtype=bool), [False]))
    d = np.diff(f.astype(np.int8))
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


def _letters(alpha):
    """Lettres d'un texte (tableau booleen de l'alpha) : liste de dictionnaires `{"rects": [(r0, r1, c0, c1), ...], "cx": centre, "start": (x, y)}`.
    Bandes de lignes (rangees non vides), puis groupes de colonnes contigues dans chaque bande = une « lettre » ; un accent ou le point d'un i ou
    d'un j (bande basse, separee de sa lettre par une rangee vide) est rattache a la lettre dont les colonnes le recouvrent le plus, sinon c'est
    une « lettre » a part. `cx` = centre horizontal du groupe principal, `start` = point de depart de la colonisation : le milieu du bas de la
    lettre (x, y en pixels de la texture). Limite : des lettres qui se touchent (police script) forment un seul groupe."""
    bands = _runs(alpha.any(axis=1))
    if not bands:
        return []
    hmax = max(r1 - r0 for r0, r1 in bands)
    big = [b for b in bands if (b[1] - b[0]) >= 0.4 * hmax]
    marks = [b for b in bands if (b[1] - b[0]) < 0.4 * hmax]
    letters = []
    for r0, r1 in big:
        for c0, c1 in _runs(alpha[r0:r1].any(axis=0)):
            letters.append({"rects": [(r0, r1, c0, c1)], "cx": (c0 + c1) / 2.0, "start": ((c0 + c1 - 1) / 2.0, float(r1 - 1)), "row": r0})
    for r0, r1 in marks:
        mid = (r0 + r1) / 2.0
        near = min(big, key=lambda b: min(abs(mid - b[0]), abs(mid - b[1])))                # la bande de lettres la plus proche
        cand = [L for L in letters if L["row"] == near[0] and len(L["rects"]) >= 1]
        for c0, c1 in _runs(alpha[r0:r1].any(axis=0)):
            best, best_ov = None, 0
            for L in cand:
                m0, m1, g0, g1 = L["rects"][0]
                ov = min(c1, g1) - max(c0, g0)
                if ov > best_ov:
                    best, best_ov = L, ov
            if best is not None:
                best["rects"].append((r0, r1, c0, c1))
            else:
                letters.append({"rects": [(r0, r1, c0, c1)], "cx": (c0 + c1) / 2.0, "start": ((c0 + c1 - 1) / 2.0, float(r1 - 1)), "row": r0})
    return letters


_MAP_PAD = 2        # marge (pixels) autour de chaque lettre dans les cartes de rang / portee : les pixels de contour d'alpha < 8 y lisent la valeur de leur lettre


def text_rank_map(rgba):
    """Carte du rang des lettres (vague de lettres et vague de colonisation, #199) : tableau uint8 (h, w), 0 a 255 = rang 0 (lettre la plus a
    gauche) a 1 (la plus a droite) de la lettre a laquelle appartient chaque pixel, meme taille que la texture du texte. Rang = centre de la
    lettre (voir `_letters`), normalise sur tout le texte : toutes les lignes balaient ensemble. Les espaces n'ont pas de pixels."""
    alpha = np.asarray(rgba)[:, :, 3] > 8
    out = np.zeros(alpha.shape, np.uint8)
    letters = _letters(alpha)
    if not letters:
        return out
    centers = [L["cx"] for L in letters]
    lo, hi = min(centers), max(centers)
    ranks = [int(round((0.0 if hi <= lo else (L["cx"] - lo) / (hi - lo)) * 255.0)) for L in letters]
    for pad in (_MAP_PAD, 0):                          # d'abord la marge (pixels de contour trop pales pour etre comptes), puis les lettres par-dessus
        for L, rank in zip(letters, ranks):
            for r0, r1, c0, c1 in L["rects"]:
                out[max(r0 - pad, 0):r1 + pad, max(c0 - pad, 0):c1 + pad] = rank
    return out


def text_rank_span(rgba) -> tuple:
    """Positions horizontales (0 a 1 dans la texture du texte) des centres de la premiere et de la derniere lettre : le rang 0 et le rang 1 de la
    vague. Le halo (holo.frag) en tire le rang de la lettre la plus proche d'une graine a partir de sa position a l'ecran."""
    a = np.asarray(rgba)
    letters = _letters(a[:, :, 3] > 8)
    if not letters:
        return 0.0, 1.0
    w = float(a.shape[1])
    centers = [L["cx"] for L in letters]
    return min(centers) / w, max(centers) / w


def text_reach_px(rgba) -> float:
    """Portee typique du front (pixels de la texture du texte) : la plus grande distance d'une lettre a son point de depart, mediane sur les
    lettres (la vitesse du front en pixels par seconde = cette portee / duree du front : le bord du front a une epaisseur en pixels). 1 sans lettre."""
    alpha = np.asarray(rgba)[:, :, 3] > 8
    reach = []
    for L in _letters(alpha):
        sx, sy = L["start"]
        best = 0.0
        for r0, r1, c0, c1 in L["rects"]:
            a = alpha[r0:r1, c0:c1]
            if a.any():
                yy, xx = np.mgrid[r0:r1, c0:c1]
                best = max(best, float(np.hypot(xx - sx, yy - sy)[a].max()))
        reach.append(best)
    return max(float(np.median(reach)), 1.0) if reach else 1.0


def text_reach_map(rgba):
    """Carte de la portee du front de colonisation (#199) : tableau uint8 (h, w), 0 au point de depart de chaque lettre (le milieu du bas de la
    lettre : un SEUL point de depart par lettre) a 255 au pixel de la lettre le plus eloigne (distance a vol d'oiseau, accents compris), meme
    taille que la texture du texte. Le front de colonisation est un cercle qui grandit depuis ce point : un pixel est atteint quand le
    front arrive a sa portee."""
    alpha = np.asarray(rgba)[:, :, 3] > 8
    out = np.zeros(alpha.shape, np.uint8)
    letters = _letters(alpha)
    for pad in (_MAP_PAD, 0):                          # marge d'abord, lettres par-dessus (comme text_rank_map)
        for L in letters:
            sx, sy = L["start"]
            dmax = 1.0
            for r0, r1, c0, c1 in L["rects"]:
                yy, xx = np.mgrid[r0:r1, c0:c1]
                a = alpha[r0:r1, c0:c1]
                if a.any():
                    dmax = max(dmax, float(np.hypot(xx - sx, yy - sy)[a].max()))
            for r0, r1, c0, c1 in L["rects"]:
                p0, q0 = max(r0 - pad, 0), max(c0 - pad, 0)
                yy, xx = np.mgrid[p0:r1 + pad, q0:c1 + pad]
                out[p0:r1 + pad, q0:c1 + pad] = np.rint(np.clip(np.hypot(xx - sx, yy - sy) / dmax, 0.0, 1.0) * 255.0).astype(np.uint8)[:out.shape[0] - p0, :out.shape[1] - q0]
    return out

def _premultiplied(img):
    """Image PIL RGBA -> uint8 RGBA a alpha premultiplie, reduite a 2048 px maximum."""
    if max(img.size) > 2048:
        ratio = 2048 / max(img.size)
        img = img.resize((max(1, round(img.width * ratio)), max(1, round(img.height * ratio))),
                         PIL_Image.LANCZOS)
    arr = np.asarray(img, dtype=np.float32)
    arr[:, :, :3] *= arr[:, :, 3:4] / 255.0
    return np.rint(arr).astype(np.uint8)


def logo_layout(width: int, height: int, aspect: float, scale: float, pos: tuple[float, float],
                pulse: float = 0.0, jitter: tuple[float, float] = (0.0, 0.0), fit: str = "box"):
    """(cx, cy, demi-largeur, demi-hauteur) en uv (origine haut gauche). pulse (0.12 = +12 %) et
    jitter ne le font jamais sortir du cadre.
    fit="box" (images): le logo tient dans un carre de cote scale*hauteur, ratio conserve.
    fit="height" (texte): le bloc a pour hauteur scale*hauteur, sa largeur suit le ratio (un
    carre de cote scale*hauteur ecraserait une ligne de texte); reduit s'il depasse le cadre."""
    if fit == "height":
        h_px = max(min(scale * height, 0.95 * height), 2.0)
        w_px = h_px * aspect
        if w_px > 0.95 * width:
            w_px, h_px = 0.95 * width, 0.95 * width / aspect
    else:
        box = max(min(scale * height, 0.95 * min(width, height)), 2.0)
        w_px, h_px = (box, box / aspect) if aspect >= 1.0 else (box * aspect, box)
        if w_px > 0.95 * width:
            w_px, h_px = 0.95 * width, 0.95 * width / aspect
    hw0, hh0 = w_px / width / 2.0, h_px / height / 2.0
    cx = min(max(pos[0] + jitter[0], hw0), 1.0 - hw0)
    cy = min(max(pos[1] + jitter[1], hh0), 1.0 - hh0)
    limit = max(1.0, min(cx / hw0, (1.0 - cx) / hw0, cy / hh0, (1.0 - cy) / hh0))
    s = min(1.0 + pulse, limit) if pulse > 0 else 1.0
    hw, hh = hw0 * s, hh0 * s
    cx = min(max(cx, hw), 1.0 - hw)
    cy = min(max(cy, hh), 1.0 - hh)
    return cx, cy, hw, hh


MIN_HALF_TEXELS, MIN_COVER = 1.5, 0.9   # trait minimal de la foudre (#413) : demi-largeur en texels de la texture (pleine resolution) et intensite plancher des brindilles
MAX_RIBBONS = 8192       # rubans de la foudre au plus (le graphe en a MAX_SEGMENTS ; le Mandala replique son arbre 12 fois)
HOLO_DOWNSCALE = 4      # le champ du halo holographique est calcule a 1/4 de la resolution de l'ecran
STO_FIELD_DOWNSCALE = 4  # le champ du stochastique aussi (#229) : il est lisse a l'echelle des points


class Renderer:
    """Deux passes : scene (video + logo) dans un FBO, puis post-traitement vers `target`."""

    def __init__(self, ctx, video_size: tuple[int, int], logo_rgba=None, logo_path: str = "",
                 shader_dir: Path = SHADER_DIR):
        self.ctx = ctx
        self.shader_dir = shader_dir
        self.video_size = video_size
        self.hud = False
        self.bg_scale = 1.0                            # resolution du fond genere (#523, core.bgscale), posee par la projection
        self.gpu_level: str | None = None              # budget GPU visible (#318) : "ok" / "warn" / "over" (core.gpu_level), None sans mesure ; barre du HUD
        self.gpu_ratio = 0.0                           # temps GPU moyen / budget d'une image
        self.rng = np.random.default_rng(3)
        # Phases d'animation du motif de fond, integrees image par image (un changement de
        # vitesse ne fait ainsi jamais sauter le motif, contrairement a speed * temps).
        self._last_t: float | None = None
        self._bg_scroll = 0.0
        self._bg_flip_t = 0.0
        self._sto_flick = 0.0                      # palette stochastique : phase integree du scintillement (aigus)
        self._sto_sweep = stotex.SweepClock()      # stochastique, pavage interieur (#220) : calendrier de la vague
        self._sto_phase = 0.0                      # stochastique, onde interieure : phase integree des lignes (mediums)
        self._sto_dummy = None                     # texture 1 x 1 liee a l'unite 5 quand le pavage est coupe
        self.rd: ReactionDiffusion | None = None   # palette labyrinthe : simulation creee au premier besoin
        self._rd_gap = 0.0                         # ouverture de l'ecart des couches du labyrinthe (core.reaction.gap_open)
        self._rd_zone_t = 0.0                      # temps de derive des zones de formes (integre, tempo compris)
        self._rd_mask_t = 0.0                      # temps de derive du masque d'expansion (#178, integre de la meme facon ; publie dans s.status["rd_mask_t"])
        self._rd_dens_t = 0.0                      # temps de derive de la densite variable (#160, integre de la meme facon)
        self.rd_note = ""                          # message de la palette labyrinthe pour l'interface (s.status["rd"])
        self.plant_atlas: PlantAtlas | None = None  # atlas du plantage (#321), cree quand bg_rd_instant passe au-dessus de 0
        self.plant_progress: float | None = None   # avancement 0..1 de sa preparation (None : rien a dire ; publie dans s.status["rd_plant"])
        self._rd_redraw = reaction.RedrawClock()   # redessin continu (#532) : bande et bascule vers Living, en temps simule
        self._rd_beats: int | None = None          # compteur de kicks deja semes
        self._rd_pending: list = []                # germes des kicks en attente d'un pas (motif fige : tempo ou vitesse a 0)
        self._rd_active = False                    # palette active a l'image precedente
        self._rd_sig: tuple = ()                   # (symetrie, branches) du motif en place : la symetrie ne vit que dans les germes
        self._rd_want: tuple | None = None         # (signature voulue, instant) tant qu'elle n'est pas restee stable RESEED_DELAY_S
        self._bg_clock = 0.0
        self.noises = {n: NoiseDrive(n) for n in noise_drive.SOURCES}      # Noise A et B (#518)
        self.noise = self.noises["a"]
        self._strobe_last, self._strobe_beats, self._strobe_seen = -10.0, 0, 0     # strobe : dernier eclair, kicks vus, appuis vus
        self._strobe_kicks = 0                                                      # strobe leger : kicks comptes depuis l'armement
        self.strobe_limiter = StrobeLimiter()
        self.xfx = xfx_core.Engine()                  # effets complementaires (#429 a #432) : ressort, saccades, anneaux, eclair du kick
        self._xfx_hits = 0
        self.strobe_brain = StrobeBrain()                                           # strobe auto : decide seul quand eclairer
        self._strobe_hits, self._strobe_auto_now, self._strobe_auto_dark = 0, False, 1.0
        self._strobe_len = STROBE_FLASH_S                                           # duree du dernier eclair (plus courte pour ceux de la montee a cadence elevee)
        self.strobe_fired = 0                                                       # eclairs acceptes (compteur : la mesure de latence le lit)
        self._build_t0: float | None = None                                         # debut de la montee en cours (cadence de la montee auto)
        self.auto_counts: dict[str, int] = {}                                       # eclairs du strobe auto acceptes par famille (journal par minute)
        self.auto_builds = 0                                                        # montees automatiques commencees (journal par minute)
        self._minute_t0: float | None = None
        self._breath_t = self._hue_phase = self._comp_t = self._comp_rot = 0.0        # phases integrees (respiration, teinte, composition)
        self._hue_beat = HueBeat()                                      # teinte au rythme (#302) : saut de teinte a chaque top de la grille
        self.sym_auto = symetrie.SymAuto()                          # symetrie auto (#267, lot 3) : type choisi par phase, a la mesure ou au drop, avec fondu
        self.sym_glitch = symetrie.GlitchAxis()                     # axe du miroir glitch : saute a chaque frappe
        self._sym_beats = None                                      # compteur de kicks deja vu (segments sur les kicks)
        self._seg_pulse = 0.0                                       # enveloppe du kick pour les segments (1 sur le kick, retombe en ~0,35 s)
        self.sym_now = symetrie.SymFrame(0, 0, 0.0, 6, 6)           # dernier etat de la symetrie envoye au shader (lu par les tests et l'interface)
        self._bp_swell = 0.5                                                          # respiration sur la pulsation : valeur du dernier rendu (0..1)
        self._src_mix = (SourceMixer(), SourceMixer())                                 # fondu entre sources quand « auto » en change
        self.sources_now = ("tout", "tout", False, False)                              # (fond, logo, fond en auto, logo en auto) : affiche dans l'interface
        self.strobe_info: tuple[str, float] | None = None                            # (raison, instant) du dernier eclair : affiche dans l'interface
        self.brain = None                                                             # journal du visualizer du cerveau (core.brain.BrainLog, #192) ; None = rien n'est publie
        self.perf = None                                                              # PerfGuard de la boucle (jauge GPU du cerveau), pose par la projection
        self._brain_fx = {name: FxEdge() for name in EFFECTS + ("logo",)}            # un front montant par effet : un evenement par impulsion, pas par image
        self._brain_bands_at: float | None = None                                     # derniere publication des niveaux par couche (BRAIN_BANDS_S)
        self._brain_health_at: float | None = None                                   # derniere publication de la sante (au plus une par BRAIN_HEALTH_S)
        self._brain_frames = 0                                                        # images dessinees depuis
        self.cycle_boost = 1.0                                                        # renfort de fin de cycle de l'image en cours (#164)
        self.ripple_gate: dict = {}                                                 # #337 : secondes depuis le front du creneau de l'onde de choc (pose par la boucle de rendu)
        self._downbeat = DownbeatGate()                                           # onde de choc sur le 1er temps de la mesure (ligne bg_ripple a « comme la couche »)
        self._glitch = {"bg": GlitchTrigger(), "logo": GlitchTrigger()}                # glitch a chaque attaque (#498)
        self._fx_bank = EffectBank()                                                   # reactivite par effet (mode auto) : un vecteur audio par effet et par couche
        self._fx_filters = {layer: [LayerFilter() for _ in EFFECTS] for layer in ("bg", "logo")}
        self._fx_t = None
        self.fx_now = {"bg": None, "logo": None}                                       # effets actifs par couche (voyant) ; None = la couche n'est pas en auto par effet
        self._routes = routing.RouteBank()                                             # routage audio par effet (#198) : un vecteur par ligne modifiee
        self.levels_now: dict[str, float] = {}                                        # niveau de CHAQUE ligne de routage (#376), y compris celles qui heritent de la couche : barres de l'onglet Routage
        self.routes_now: dict[str, tuple[str, float]] = {}                             # ligne modifiee -> (source resolue, niveau) : voyants de l'onglet Routage
        self._layer_filters = (LayerFilter(), LayerFilter())                         # retard et lissage de la reaction au son : fond, logo
        self._hue_spec = 0.0                                                          # teinte tiree du spectre, lissee
        self._prev_ok = False
        self.fb_tex: list = []                  # trainee : deux images finales hors ecran (on lit l'une, on ecrit l'autre, puis on echange)
        self.fb_fbo: list = []
        self._fb_i = 0
        self._trans_pending = ""                  # transition de scene demandee (style), prise a la prochaine image
        self._trans_t0 = -10.0                    # debut de la transition en cours (time.monotonic)
        self._trans_len = 1.0
        self._trans_kind = 0.0
        self.trans_tex = self.trans_fbo = None    # image finale d'avant le changement de scene, figee
        self.flash_t = -10.0              # instant (time.monotonic) du dernier flash de transition du VJ
        self.drop = DropFx()              # effet du Drop (issue #89) : style tire au hasard + rafale d'effets, lance par le compteur drop_fx
        self._dropfx_seen: int | None = None
        self._dropclear_seen: int | None = None
        self.drop_clock = time.monotonic  # horloge du Drop (remplacee par les tests)
        self.noise_out = {n: (0.0, 0.0) for n in noise_drive.SOURCES}      # (houle, coup) x force de chaque source, pour les indicateurs de la GUI
        self._melt_t = 0.0          # cycles de fonte ecoules (partie entiere = cycles complets)
        self._melt_clock = 0.0      # secondes (derive du bruit)
        self._cell_t = 0.0          # temps integre de la derive des cellules

        self.video_tex = ctx.texture(video_size, 3, data=bytes(video_size[0] * video_size[1] * 3))
        self.video_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.video_tex.repeat_x = self.video_tex.repeat_y = False
        self.mode_tex = None               # texture d'un mode Snap / Ridge dessine en GL (engine.native_modes) : remplace le flux video
        self.video_cover = False           # vrai pendant un enregistrement : le fond (flux, video, mode) est rogne au centre a un cadre d'un autre rapport, jamais ecrase

        self.logo_tex = None
        self.logo_aspect = 1.0
        self.has_logo = False
        self.logo_kind = "image"
        self.logo_path = ""
        self.logo_video: LogoVideo | None = None
        self.text_rank_tex = None          # carte du rang des lettres du texte (vague de lettres, #199) ; 1 x 1 vide hors source Texte
        self._ola = OlaClock()             # horloge de la vague de lettres (temps = le `t` de draw)
        self._ola_vec = (0.0, 0.0, 1.0, 0.1)    # uniform u_ola de l'image (le halo le relit)
        self._text_span = (0.0, 1.0)       # positions du rang 0 et du rang 1 dans la texture du texte (le halo estime le rang d'une graine)
        self.ola_relight = False           # vrai a l'image ou les lettres commencent a se rallumer (remet le remplissage a zero)
        self.text_tile: TextPattern | None = None   # tuile de motif du remplissage des lettres (#199) : creee a la demande (cache disque), gardee ensuite
        self._fill_clock = FillClock()
        self._fill_t0: float | None = None   # instant de la derniere remise a zero : la vague de colonisation repart de la
        self._fill_seed = 0                # +1 a chaque remise a zero : change le decalage de lecture de la tuile (un motif different a chaque cycle)
        self._scene_units: dict = {}       # unite -> texture que lit la passe de scene, posees d'un coup par `_bind_scene_units` (#330)
        self._fill_dummy = None            # texture 1 x 1 liee a l'unite 3 quand le remplissage est coupe
        self.text_epoch = 0                # +1 a chaque nouveau texte (set_logo, source Texte) : la vague repart
        self._holo_t = 0.0                 # phase d'animation du halo holographique, integree image par image
        self._holo_wt = 0.0                # temps des irregularites des anneaux du halo (#256), integre avec holo_wobble_speed
        # Dernier chemin DEMANDE (charge ou non): evite de retenter un fichier invalide a chaque image.
        self.logo_requested = logo_path
        self.set_logo(logo_rgba, logo_path)

        self.wall = doodles.Wall()                 # doodles du site visibles (par-dessus tout, apres le post-traitement)
        self.doodle_tex: dict = {}                 # identifiant -> texture
        self._doodle_id = 0
        self.screen_size = (1, 1)                  # taille du dernier rendu (pour le rapport d'aspect des doodles)
        self._doodle_rng = random.Random()
        self._qr = ("", None, 0)                   # QR de la projection : (adresse, texture, cote en modules marge comprise)
        self._qr_prog = self._qr_vao = None
        self._blit_prog = self._blit_vao = None
        self.vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4").tobytes())
        self.scene_prog = self.post_prog = self.scene_vao = self.post_vao = None
        self.compiler = None                       # engine.variants.Compiler, pose par la projection : None = toujours les programmes complets
        self.scene_tex = self.scene_fbo = self.layer_tex = self.layer_fbo = self.holo_tex = self.holo_fbo = None
        self.pre_tex = self.pre_fbo = None         # logo seul, une fois (#380) : le contour lumineux le relit au lieu de le recalculer 25 fois par pixel
        self.pre_pass_enabled = True               # faux : le chemin d'avant (les tests comparent les deux images)
        self.pre_pass_used = False
        self.holo_jfa_tex: list = []               # halo (#240) : deux textures de ping-pong du jump flooding (RG, position de la graine la plus proche)
        self.holo_jfa_fbo: list = []
        self.holo_jfa_prog = self.holo_jfa_vao = None
        self.holo_legacy_prog = self.holo_legacy_vao = None     # halo d'origine (#291) : l'ancien champ par mipmaps, avant le jump flooding
        self.breather = Breather()                  # respiration de la foudre avec la musique (#399, core/foudre_breath.py)
        self.bar_pos = None                         # position musicale en temps (BarClock.b), posee par la boucle de rendu ; None sans
        self.breath = BREATH_NEUTRAL
        self.mandala = Mandala()                   # style Mandala de la foudre (#399, core/fractal.py)
        self.bolt = Lightning(1)                   # mode Foudre du strobe (core/foudre.py) : arbre de lumiere declenche par les kicks
        self._new_kicks, self._fired_seen = 0, 0   # kicks vus a cette image, eclairs du strobe deja traduits en decharges
        self._drop_seen = self._clear_seen = None  # compteurs foudre_drop / foudre_clear deja vus (None : pas encore lus)
        self.foudre_tex = self.foudre_fbo = self.foudre_prog = self.foudre_vao = None
        self.foudre_veins_prog = self.foudre_veins_vao = None
        self.foudre_center = (0.0, 0.0)            # centre du logo dans le repere de la foudre (Veins)
        self.foudre_vbo = ctx.buffer(reserve=MAX_RIBBONS * 6 * 9 * 4)        # 6 sommets par segment, 9 flottants par sommet (Mandala : 12 copies de l'arbre, plus de segments que le graphe)
        self.reload_shaders()

    def set_logo(self, logo_rgba, path: str = "", kind: str = "image") -> None:
        """Remplace la texture du logo (None = aucun). `kind` = "image" ou "text" (mise en page
        differente, voir logo_layout). A appeler depuis le fil GL."""
        self.release_logo_video()
        self.logo_kind = kind
        old = self.logo_tex
        if logo_rgba is not None:
            h, w = logo_rgba.shape[:2]
            tex = self.ctx.texture((w, h), 4, data=logo_rgba.tobytes())
            tex.build_mipmaps()
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            tex.anisotropy = 8.0
            self.logo_aspect = w / h
        else:
            tex = self.ctx.texture((1, 1), 4, data=bytes(4))
            self.logo_aspect = 1.0
        tex.repeat_x = tex.repeat_y = False
        self.logo_tex = tex
        self.has_logo = logo_rgba is not None
        self.logo_path = path if logo_rgba is not None else ""
        if old is not None:
            old.release()
        is_text = logo_rgba is not None and kind == "text"
        self._set_text_rank(text_rank_map(logo_rgba) if is_text else None, text_reach_map(logo_rgba) if is_text else None)
        self._text_reach_px = text_reach_px(logo_rgba) if is_text else 1.0
        self._text_span = text_rank_span(logo_rgba) if is_text else (0.0, 1.0)
        if is_text:
            self.text_epoch += 1

    def _update_text_fill(self, sp, t: float, p: dict, text_src: bool) -> None:
        """Remplissage des lettres (#199) : tuile de motif (cache disque, sinon calculee par petites tranches), remises a zero (FillClock),
        uniformes de `scene.frag` qui rejoue la tuile en vague. Hors source Texte, case decochee ou tuile pas encore prete : unite 3 sur une
        texture vide et `u_fill_k.x` = 0 (texte comme avant)."""
        on = text_src and float(p["text_fill_on"]) >= 0.5
        if self._fill_dummy is None:
            self._fill_dummy = self.ctx.texture((1, 1), 2, dtype="f4", data=bytes(8))
        self._set(sp, "u_fill", 3)

        def idle() -> None:
            self._set(sp, "u_fill_k", (0.0, 0.0, 0.0, 0.0))
            self._scene_units[3] = self._fill_dummy
        if not on:
            self._fill_clock, self._fill_t0 = FillClock(), None              # recocher repart d'une vague neuve
            idle()
            return
        tile = self.text_tile
        if tile is None:
            tile = self.text_tile = TextPattern(self.ctx, self.vbo, self.shader_dir)
            tile.load_cache()
        if not tile.ready and not tile.failed:                               # preparation de la tuile : quelques pas par image, une seule fois
            tile.advance(tile_batch(tile.done, bool(self.perf is not None and self.perf.active)))
        if not tile.ready:
            idle()
            return
        due = self._fill_clock.update(t, self.text_epoch, float(p["text_ola_on"]) >= 0.5, self.ola_relight, float(p["text_fill_every"]))
        if due or self._fill_t0 is None:
            self._fill_seed += 1
            self._fill_t0 = t
        dur, stagger = clean_fill(p["text_fill_dur"], p["text_fill_stagger"])
        front, growth = fill_times(dur)
        w, h = self.logo_tex.size
        cells = min(max(float(p["text_fill_scale"]), 0.1), 4.0) * textfx.CELLS_PER_TEXEL / float(tile.size)      # cellules de la tuile par texel -> uv de la tuile
        rng = random.Random(self._fill_seed * 7919 + 13)                     # decalage de lecture : un motif different a chaque remise a zero
        self._set(sp, "u_fill_k", (1.0, min(max(float(p["text_fill_contrast"]), 0.0), 1.0), 1.0 if float(p["text_fill_clear"]) >= 0.5 else 0.0,
                                   min(max(float(p["text_fill_edge"]), 1.0), 8.0)))
        self._set(sp, "u_fill_t", (max(t - self._fill_t0, 0.0), stagger, front, growth))
        self._set(sp, "u_fill_geom", (w * cells, h * cells, rng.random(), rng.random()))
        self._set(sp, "u_fill_px", (float(w), float(h)))
        speed = getattr(self, "_text_reach_px", 1.0) / max(front, 0.05)       # vitesse du front, en pixels de la texture du texte par seconde
        self._set(sp, "u_front", (min(max(float(p["text_front_edge"]), 0.0), 30.0), min(max(float(p["text_front_glint"]), 0.0), 1.0), speed, 0.0))
        self._scene_units[3] = tile.texture

    def _sto_texture(self, sp, p: dict, t: float, dt: float, react: float, au, state: dict, since_down: float, aspect: float = 16 / 9) -> None:
        """Texture de la zone de la tache du stochastique (#220) : onde (lignes d'oscilloscope, `core.stotex.wave_params`) ou pavage de reaction-diffusion
        (la tuile du remplissage du texte, partagee ; vague et epoques de `core.stotex.SweepClock`). Unite 5 : la tuile, sinon une texture vide. Palette
        autre, texture « none » ou tuile pas encore prete : `u_sto_tex.x` = 0 (aplat comme avant)."""
        self._set(sp, "u_sto_tile", 5)
        if self._sto_dummy is None:
            self._sto_dummy = self.ctx.texture((1, 1), 2, dtype="f4", data=bytes(8))
        mode = {"wave": 1.0, "tiling": 2.0}.get(p["bg_sto_tex"], 0.0) if p["bg_palette"] == "stochastique" else 0.0
        scale = min(max(float(p["bg_sto_tex_scale"]), 0.3), 3.0)
        tile = None
        if mode == 2.0:
            tile = self.text_tile
            if tile is None:
                tile = self.text_tile = TextPattern(self.ctx, self.vbo, self.shader_dir)
                tile.load_cache()
            if not tile.ready and not tile.failed:                          # preparation de la tuile : quelques pas par image, une seule fois
                tile.advance(tile_batch(tile.done, bool(self.perf is not None and self.perf.active)))
            if not tile.ready:
                tile, mode = None, 0.0
        if mode != 2.0 and self._sto_sweep.t_start is not None:
            self._sto_sweep = stotex.SweepClock()                            # la vague repart de zero au prochain retour sur le pavage
        if mode == 1.0:
            amp, freq, speed, width = stotex.wave_params(au[0], float(state.get("mid", 0.0)), au[1], au[2], react)
            self._sto_phase = (self._sto_phase + dt * speed) % 6283.185307
            self._set(sp, "u_sto_wave", (amp, freq, self._sto_phase, width))
        prev = 0.0
        if mode == 2.0:
            sync = float(p["bg_sto_tex_sync"]) >= 0.5
            every = min(max(float(p["bg_sto_tex_every"]), stotex.EVERY_MIN), stotex.EVERY_MAX)
            age, epoch = self._sto_sweep.update(t, since_down, every, sync, int(p["bg_sto_tex_bars"]))
            front, growth = stotex.front_times(self._sto_sweep.interval if sync else every)
            cur, old = stotex.epoch_offset(epoch), stotex.epoch_offset(epoch - 1)
            prev = 1.0 if epoch > 0 else 0.0
            self._set(sp, "u_sto_sweep", (age, front, growth, 0.5 / scale / float(tile.size)))
            self._set(sp, "u_sto_off", (cur[0], cur[1], old[0], old[1]))
            f1, f2, fdir = stotex.front_uniforms(str(p["bg_sto_front"]), str(p["bg_sto_front_origin"]), float(p["bg_sto_front_angle"]),
                                                  float(p["bg_sto_front_curve"]), float(p["bg_sto_front_rough"]), epoch, aspect)      # front de la vague (#249)
            self._set(sp, "u_sto_front", f1)
            self._set(sp, "u_sto_front2", f2)
            self._set(sp, "u_sto_dir", fdir)
            erase = float(p["bg_sto_erase"]) >= 0.5                                   # vague d'effacement (#456) : son propre front
            self._set(sp, "u_sto_erase", (1.0 if erase else 0.0, min(max(float(p["bg_sto_erase_speed"]), 0.3), 3.0), min(max(float(p["bg_sto_erase_width"]), 0.02), 0.5), 0.0))
            if erase:
                e1, e2, edir = stotex.front_uniforms(str(p["bg_sto_erase_front"]), str(p["bg_sto_erase_origin"]), float(p["bg_sto_erase_angle"]),
                                                      float(p["bg_sto_erase_curve"]), float(p["bg_sto_erase_rough"]), epoch, aspect)
                self._set(sp, "u_sto_efront", e1)
                self._set(sp, "u_sto_efront2", e2)
                self._set(sp, "u_sto_edir", edir)
            self._scene_units[5] = tile.texture
        else:
            self._scene_units[5] = self._sto_dummy
        self._set(sp, "u_sto_tex", (mode, scale, min(max(float(p["bg_sto_tex_contrast"]), 0.0), 1.0), prev))

    def _bind_scene_units(self) -> None:
        """Pose toutes les textures que lit `scene.frag`, juste avant sa premiere passe (#330) : 0 video, 1 logo, 2 ordre des lettres, 3 motif des lettres, 5 tuile
        du stochastique, 6 labyrinthe, 7 champ du stochastique (la 8, le logo pre-rendu, est posee plus loin). Les passes annexes du fond (simulation, zones,
        plantage, champ) peuvent donc lier n'importe quelle unite avant : une texture de la scene ne se lie jamais ailleurs qu'ici."""
        for unit, tex in {**self._scene_units, 0: self.mode_tex or self.video_tex, 1: self.logo_tex, 2: self.text_rank_tex, 7: self.sto_field_tex}.items():
            tex.use(unit)

    def _set_text_rank(self, rank, reach=None) -> None:
        """Texture de la carte du rang (R) et de la portee du front de colonisation (G) des lettres (RG8, sans filtrage : un bord de lettre ne melange pas deux
        valeurs) ; None = une texture vide 1 x 1 (hors source Texte, l'uniforme garde toujours une texture valide)."""
        old = self.text_rank_tex
        if rank is None:
            tex = self.ctx.texture((1, 1), 2, data=bytes(2))
        else:
            h, w = rank.shape
            data = np.stack([rank, reach if reach is not None else np.zeros_like(rank)], axis=2)
            tex = self.ctx.texture((w, h), 2, data=np.ascontiguousarray(data).tobytes())
        tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        tex.repeat_x = tex.repeat_y = False
        self.text_rank_tex = tex
        if old is not None:
            old.release()
    def set_logo_video(self, video: LogoVideo, path: str = "") -> None:
        """Logo anime: la texture (rgba, alpha droit) est reecrite par `video.reader` a chaque
        nouvelle image (voir draw). Le Renderer possede `video` et l'arrete quand il est remplace."""
        self.set_logo(None, "")                 # libere l'ancien logo / l'ancienne video
        old = self.logo_tex
        w, h = video.size
        tex = self.ctx.texture((w, h), 4, data=bytes(w * h * 4))
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        self.logo_tex = tex
        self.logo_aspect = w / h
        self.logo_kind = "video"
        self.logo_video = video
        self.has_logo = True
        self.logo_path = path
        old.release()

    def release_logo_video(self) -> None:
        if self.logo_video is not None:
            self.logo_video.stop()
            self.logo_video = None

    def _read(self, name: str) -> str:
        return (self.shader_dir / name).read_text(encoding="utf-8")

    def reload_shaders(self) -> None:
        """Recompile les GLSL depuis le disque. En cas d'erreur, l'ancien programme reste
        actif et ShaderError porte le message du compilateur."""
        try:
            vert = self._read("quad.vert")
            scene_src, post_src = self._read("scene.frag"), self._read("post.frag")
            scene = make_program(self.ctx, vert, scene_src)
            post = make_program(self.ctx, vert, post_src)
            holo = make_program(self.ctx, vert, self._read("holo.frag"))
            holo_jfa = make_program(self.ctx, vert, self._read("holo_jfa.frag"))
            holo_legacy = make_program(self.ctx, vert, self._read("holo_legacy.frag"))
            foudre = make_program(self.ctx, self._read("foudre.vert"), self._read("foudre.frag"))
            foudre_veins = make_program(self.ctx, vert, self._read("foudre_veins.frag"))
            sto_field = make_program(self.ctx, vert, self._read("sto_field.frag"))
        except Exception as exc:
            raise ShaderError(str(exc)) from exc
        old = (self.scene_prog, self.post_prog)
        # (#522) les deux gros shaders : programme complet + variantes sans les effets coupes, meme image (engine/variants.py)
        self.scene_prog = self.scene_vao = LiveProgram(self.ctx, self.vbo, scene, vert, scene_src, shader_variants.scene_key)
        self.post_prog = self.post_vao = LiveProgram(self.ctx, self.vbo, post, vert, post_src, shader_variants.post_key)
        for live in old:
            if live is not None:
                live.release_variants()
        self.set_compiler(self.compiler)
        self.holo_prog, self.foudre_prog = holo, foudre
        self.sto_field_prog = sto_field                 # champ du stochastique (#229), une passe par image
        self.sto_field_vao = self.ctx.vertex_array(sto_field, [(self.vbo, "2f", "in_pos")])
        self.foudre_veins_prog = foudre_veins                    # foudre, style Veins (#399) : veines procedurales plein ecran
        self.foudre_veins_vao = self.ctx.vertex_array(foudre_veins, [(self.vbo, "2f", "in_pos")])
        self.foudre_vao = self.ctx.vertex_array(foudre, [(self.foudre_vbo, "2f 2f 1f 1f 1f 1f 1f", "in_ctr", "in_off", "in_across", "in_vig", "in_dist", "in_fine", "in_cov")])
        self.holo_vao = self.ctx.vertex_array(holo, [(self.vbo, "2f", "in_pos")])
        self.holo_jfa_prog = holo_jfa                   # halo (#240) : distance au contour du sujet par jump flooding, a basse resolution
        self.holo_jfa_vao = self.ctx.vertex_array(holo_jfa, [(self.vbo, "2f", "in_pos")])
        self.holo_legacy_prog = holo_legacy             # halo d'origine (#291, case « Halo d'origine ») : holo.frag du commit 4ad3246, tel quel
        self.holo_legacy_vao = self.ctx.vertex_array(holo_legacy, [(self.vbo, "2f", "in_pos")])

    def set_compiler(self, compiler) -> None:
        """Active les variantes allegees des shaders (#522) ; None = programmes complets seulement."""
        self.compiler = compiler
        self.scene_prog.compiler = self.post_prog.compiler = compiler

    def _ensure_scene(self, size: tuple[int, int]) -> None:
        if self.layer_tex is not None and self.layer_tex.size == size:
            return
        for old in (self.layer_tex, self.pre_tex, self.holo_tex, self.foudre_tex, self.trans_tex, getattr(self, "sto_field_tex", None), *self.fb_tex, *self.holo_jfa_tex):
            if old is not None:
                old.release()
        self._prev_ok = False
        # layer_* = couche LOGO (rgba premultiplie, transparente) ; la couche FOND a sa propre taille (`_ensure_background`)
        self.layer_tex = self.ctx.texture(size, 4)
        self.layer_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.layer_tex.repeat_x = self.layer_tex.repeat_y = False
        self.layer_fbo = self.ctx.framebuffer(color_attachments=[self.layer_tex])
        self.pre_tex = self.ctx.texture(size, 4)
        self.pre_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.pre_tex.repeat_x = self.pre_tex.repeat_y = False
        self.pre_fbo = self.ctx.framebuffer(color_attachments=[self.pre_tex])
        # Champ du halo holographique: basse resolution (1/HOLO_DOWNSCALE), flottants demi-precision.
        self.holo_tex = self.ctx.texture((max(size[0] // HOLO_DOWNSCALE, 1), max(size[1] // HOLO_DOWNSCALE, 1)), 4,
                                         dtype="f2")
        self.holo_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.holo_tex.repeat_x = self.holo_tex.repeat_y = False
        self.holo_fbo = self.ctx.framebuffer(color_attachments=[self.holo_tex])
        # Jump flooding du halo (#240) : deux textures RG de la meme taille (position de la graine la plus proche), lues sans filtrage.
        self.holo_jfa_tex = [self.ctx.texture(self.holo_tex.size, 2, dtype="f2") for _ in range(2)]
        for tex in self.holo_jfa_tex:
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            tex.repeat_x = tex.repeat_y = False
        self.holo_jfa_fbo = [self.ctx.framebuffer(color_attachments=[tex]) for tex in self.holo_jfa_tex]
        # Champ du stochastique (#229) : forme du champ au quart de la scene, une passe par image (lu au centre de chaque point, lissage bilineaire).
        self.sto_field_tex = self.ctx.texture((max(size[0] // STO_FIELD_DOWNSCALE, 16), max(size[1] // STO_FIELD_DOWNSCALE, 9)), 1, dtype="f2")
        self.sto_field_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.sto_field_tex.repeat_x = self.sto_field_tex.repeat_y = False
        self.sto_field_fbo = self.ctx.framebuffer(color_attachments=[self.sto_field_tex])
        # Foudre : rubans (melange MAX) en pleine resolution (#413), flottants demi-precision, mipmaps reconstruites a chaque image ou elle est visible (halo).
        self.foudre_tex = self.ctx.texture((max(size[0], 1), max(size[1], 1)), 4, dtype="f2")   # pleine resolution (#413) : un texel = un pixel, le trait reste net
        self.foudre_tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.foudre_tex.repeat_x = self.foudre_tex.repeat_y = False
        self.foudre_fbo = self.ctx.framebuffer(color_attachments=[self.foudre_tex])
        self.fb_tex =[self.ctx.texture(size, 4) for _ in range(2)]
        for tex in self.fb_tex:
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = False
        self.fb_fbo = [self.ctx.framebuffer(color_attachments=[tex]) for tex in self.fb_tex]
        self.trans_tex = self.ctx.texture(size, 4)
        self.trans_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.trans_tex.repeat_x = self.trans_tex.repeat_y = False
        self.trans_fbo = self.ctx.framebuffer(color_attachments=[self.trans_tex])
        self._trans_t0 = -10.0

    def _ensure_background(self, size: tuple[int, int]) -> None:
        """scene_* = couche FOND (opaque), plus petite que l'image quand la resolution du fond est reduite (#523) ; le post-traitement l'agrandit (bilineaire)."""
        if self.scene_tex is not None and self.scene_tex.size == size:
            return
        if self.scene_tex is not None:
            self.scene_fbo.release()
            self.scene_tex.release()
        self.scene_tex = self.ctx.texture(size, 4)
        self.scene_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.scene_tex.repeat_x = self.scene_tex.repeat_y = False
        self.scene_fbo = self.ctx.framebuffer(color_attachments=[self.scene_tex])

    def start_transition(self, kind: str = "fade") -> None:
        """Changement de scene : la prochaine image fige l'image finale d'avant et la fond dans la nouvelle (ignore si `trans_time` = 0)."""
        self._trans_pending = kind

    def _drop_values(self, p: dict):
        """Effet du Drop a cet instant : un increment du compteur `drop_fx` lance un drop (style tire au hasard), puis ses courbes."""
        c = int(p.get("drop_clear", 0))
        if c != self._dropclear_seen:
            if self._dropclear_seen is not None:
                self.drop.clear()                      # PANIQUE : le drop en cours est coupe net
            self._dropclear_seen = c
        n = int(p.get("drop_fx", 0))
        if self._dropfx_seen is None:
            self._dropfx_seen = n                      # au lancement : le compteur deja la ne declenche rien
        if n != self._dropfx_seen:
            self._dropfx_seen = n
            self.drop.trigger(self.drop_clock())
        return self.drop.values(self.drop_clock(), float(p.get("drop_amount", 1.0)), foudre=lightning_via_strobe(p))

    @staticmethod
    def _drop_audio(vecs, dv) -> list:
        return drop_audio(vecs, dv)

    def _symmetry_frame(self, p: dict, state: dict, raw_dt: float):
        """Symetrie de la composition pour cette image (#267, lot 3) : type courant / suivant et fondu (symetrie auto), segments (doubles sur le kick),
        axe du miroir glitch (saute sur les frappes). Sans auto ni kick, c'est exactement le reglage `comp_sym` / `comp_seg`."""
        beats = int(state.get("beats", 0))
        if self._sym_beats is None:
            self._sym_beats = beats
        new_kicks, self._sym_beats = max(beats - self._sym_beats, 0), beats
        if new_kicks > 0:
            self._seg_pulse = 1.0
        else:
            self._seg_pulse *= math.exp(-max(float(raw_dt), 0.0) / 0.35)
        self.sym_glitch.update(int(state.get("hits", 0)))
        base_sym = int(round(float(p["comp_sym"])))
        base_seg = max(2, min(24, int(round(float(p["comp_seg"])))))
        if float(p["comp_auto"]) >= 0.5:
            phase = (state.get("phase") or {}).get("name")
            f = self.sym_auto.update(self._comp_t, beats, phase, int(p.get("drop_fx", 0)), bars=int(p["comp_auto_bars"]), fade=float(p["comp_fade"]),
                                     base_sym=base_sym, base_seg=base_seg, allowed=symetrie.parse_types(p["comp_auto_types"]), when=str(p["comp_auto_when"]))
        else:
            self.sym_auto.reset()
            f = symetrie.SymFrame(base_sym, base_sym, 0.0, base_seg, base_seg)
            if p.get("macro_sym"):                                       # macro Symmetry (#86) sur une scene sans symetrie
                f = symetrie.SymFrame(*p["macro_sym"])
        if float(p["comp_seg_kick"]) >= 0.5:
            f = f._replace(seg_a=symetrie.kick_segments(f.seg_a, self._seg_pulse), seg_b=symetrie.kick_segments(f.seg_b, self._seg_pulse))
        return f

    def _strobe(self, p: dict, state: dict) -> float:
        """Eclair blanc court du strobe : 1 -> 0 en 70 ms. Declenche a chaque appui, puis (arme / maintenu) en cadence fixe ou
        a chaque kick selon `strobe_mode`. Hors ecran noir : il blanchit l'image comme le flash du VJ, sans bandes de glitch."""
        now = time.monotonic()
        beats = int(state.get("beats", 0))
        new_kicks, self._strobe_beats = max(beats - self._strobe_beats, 0), beats
        self._new_kicks = new_kicks                                   # lu par la foudre (mode Foudre : les kicks la declenchent directement)
        kicked = new_kicks > 0
        hits = int(p["strobe_hits"])
        fire = hits != self._strobe_seen
        self._strobe_seen = hits
        if float(p["strobe_on"]) >= 0.5:
            if p["strobe_mode"] == "kick":
                fire = fire or kicked
            elif p["strobe_mode"] == "light":                             # leger : un kick sur N (le compteur repart a zero a chaque armement)
                div = max(int(p.get("strobe_div", 4)), 1)
                idx = state.get("beat_index")
                if idx is not None:                                       # grille du temps donnee (« 1 ») : l'eclair tombe sur le 1er temps du groupe
                    if kicked and int(idx) % div == 0:
                        fire = True
                else:
                    self._strobe_kicks += new_kicks
                    if self._strobe_kicks >= div:
                        self._strobe_kicks = 0
                        fire = True
        else:
            self._strobe_kicks = 0
        manual_fire = fire
        # Strobe auto : le cerveau decide (phase du morceau, kicks, frappes aigues, grille du temps), voir core/strobe_auto.py.
        hit_total = int(state.get("hits", 0))
        new_hits, self._strobe_hits = max(hit_total - self._strobe_hits, 0), hit_total
        ph = state.get("phase") or {}
        auto_fire, auto_dark = self.strobe_brain.update(now, ph.get("name"), ph.get("since"), new_kicks, new_hits, state.get("beat_index"),
                                                        busy=_unit(p.get("build", 0.0)) > 0.0)
        auto_on = float(p.get("strobe_auto", 0.0)) >= 0.5
        if auto_on:
            fire = fire or auto_fire
        build = _unit(p.get("build", 0.0))
        build_auto = float(p.get("build_auto", 0.0)) >= 0.5          # montee lancee par les detecteurs (phases, cassure), pas par le bouton
        if build > 0.0 and self._build_t0 is None:
            self._build_t0 = now
            if build_auto:
                self.auto_builds += 1
        elif build <= 0.0:
            self._build_t0 = None
        timed = True
        build_fire = False
        build_hz = None
        if build > 0.0 and not fire:
            if build_auto:
                # montee automatique (#184, #185) : ses eclairs sont ceux du STROBE AUTO, donc rien s'il est coupe ; rien pendant 4 s (une fausse
                # montee ne clignote pas), puis de 0,5 a 4 eclairs par seconde. Ses autres effets (reactivite, teinte) restent ceux des phases.
                build_hz = core_strobe.auto_build_hz(now - self._build_t0) if auto_on else None
            else:
                build_hz = build_strobe_hz(build)                     # montee lancee a la main : eclairs de 0,5 a 16 Hz, le premier tout de suite
            if build_hz is not None:
                fire = now - self._strobe_last >= 1.0 / build_hz
                timed = not fire                                      # eclairs de la seule montee : jamais coupes par la duree max (drop ou bouton)
                build_fire = fire
        if fire and self.strobe_limiter.allow(now, float(p["strobe_max_hz"]), float(p["strobe_max_s"]), timed):
            self._strobe_last = now
            # un eclair de la montee raccourcit quand la cadence monte : sinon, a 10 eclairs par seconde, l'image restait presque blanche
            self._strobe_len = build_flash_s(min(build_hz, float(p["strobe_max_hz"]))) if build_fire else STROBE_FLASH_S
            self.strobe_fired += 1
            self._strobe_auto_now = bool(auto_fire and not manual_fire and auto_on)
            self._strobe_auto_dark = auto_dark
            kind = self.strobe_brain.kind if self._strobe_auto_now else ("montee" if (build_fire and build_auto) else "")
            if kind:
                self.auto_counts[kind] = self.auto_counts.get(kind, 0) + 1
            self.strobe_info = (self.strobe_brain.reason if self._strobe_auto_now else ("montee (eclairs de plus en plus rapides)" if (build > 0.0 and not manual_fire) else (str(p.get("strobe_why") or "") or "manuel")), now)
            if self.brain is not None:                                # visualizer du cerveau (#192) : l'eclair, sa raison et sa cause
                try:
                    on_kick = self._strobe_auto_now and kicked and self.strobe_brain.kind in ("pic", "groove")
                    self.brain.publish("foudre" if lightning_via_strobe(p) else "strobe", 1.0, reason=self.strobe_info[0],
                                       cause="kick" if on_kick else None, wall=now)
                except Exception:                                     # le cerveau est un affichage : jamais d'arret du rendu pour lui
                    pass
        elif fire and self.strobe_limiter.blocked(now) and self.strobe_limiter.trips != getattr(self, "_trips_logged", 0):
            self._trips_logged = self.strobe_limiter.trips
            sessionlog.event(f"Strobe limite : rafale de plus de {float(p['strobe_max_s']):.0f} s, pause de {STROBE_COOLDOWN_S:.0f} s")
        if self._minute_t0 is None:
            self._minute_t0 = now
        elif now - self._minute_t0 >= 60.0:                           # une ligne par minute : de quoi regler les seuils sur de vraies soirees
            text = core_strobe.minute_text(self.auto_counts, self.auto_builds)
            if text:
                sessionlog.event(text)
            self.auto_counts, self.auto_builds, self._minute_t0 = {}, 0, now
        if not strobe_flash_on(p):                                    # Strobe eteint (Lightning seul : les eclairs acceptes deviennent des decharges, lues par `draw` ; ou rien) : jamais de blanc
            return 0.0
        return max(0.0, 1.0 - (now - self._strobe_last) / self._strobe_len)

    def _brain_publish(self, p: dict, state: dict, fx_bg, fx_logo, au_bg_fx, au_logo_fx, logo_on: float, logo_au: tuple,
                       src_bg: str, src_logo: str, bands: tuple = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))) -> None:
        """Visualizer du cerveau (#192) : un evenement par front montant d'effet (fond et logo confondus), et la sante au plus une fois par
        BRAIN_HEALTH_S. Seulement des valeurs deja calculees pour l'image : rien n'est ecrit dans le rendu. Une panne du journal n'arrete
        jamais le rendu."""
        try:
            brain = self.brain
            now = time.monotonic()
            fx_now = self.fx_now or {}
            for i, name in enumerate(EFFECTS):
                best, layer = 0.0, None
                k = FX_NAMES.index(name)                                # vecteurs audio dans l'ordre d'EFFECTS, interrupteurs dans celui de fx_on
                for lay, on, vecs in (("bg", fx_bg, au_bg_fx), ("logo", fx_logo, au_logo_fx)):
                    if float(on[k]) <= 0.0:
                        continue                                        # effet coupe sur cette couche : il ne reagit a rien
                    v = max(float(x) for x in tuple(vecs[i])[:3])       # (basses, aigus, kick) ; la 4e composante est une duree
                    if v > best:
                        best, layer = v, lay
                if self._brain_fx[name].step(now, best) and layer is not None:
                    active = fx_now.get(layer)
                    entry = [a for a in active if a[0] == name] if active is not None else None
                    source = entry[0][1] if entry else (src_bg if layer == "bg" else src_logo)
                    routed = self._routes.info(("bg_" if layer == "bg" else "lg_") + name)      # routage (#198) : la source de la ligne fait foi
                    if routed is not None and not entry:
                        source = routed[0]
                    reason = core_explain.fx_text("fond" if layer == "bg" else "logo", entry) if entry else ""
                    if not reason:
                        reason = f"{'fond' if layer == 'bg' else 'logo'} : {core_explain.FX_NAMES.get(name, name)} <- {source}"
                    brain.publish(name, min(best, 1.0), reason=reason, cause=brain_cause(source), wall=now)
            lv = max(float(x) for x in logo_au) if float(logo_on) > 0.0 and self.has_logo else 0.0
            if self._brain_fx["logo"].step(now, lv):
                brain.publish("logo", min(lv, 1.0), reason=f"logo : reaction <- {src_logo}", cause=brain_cause(src_logo), wall=now)
            self._brain_frames += 1
            if self._brain_bands_at is None or now - self._brain_bands_at >= BRAIN_BANDS_S:
                # ce que chaque couche voit (basses, aigus, kick), deja calcule pour l'image
                brain.set_status(bands={lay: tuple(min(1.0, max(0.0, float(x))) for x in tuple(vec)[:3])
                                        for lay, vec in zip(("bg", "logo"), bands)})
                self._brain_bands_at = now
            if self._brain_health_at is None or now - self._brain_health_at >= BRAIN_HEALTH_S:
                span = 0.0 if self._brain_health_at is None else now - self._brain_health_at
                perf = self.perf
                gauges = {
                    "fps": self._brain_frames / span if span > 0.0 else 0.0,
                    "gpu": None if perf is None else {"ms": float(perf.avg), "budget_ms": float(perf.budget_ms), "over": bool(perf.active)},
                    "latency_ms": float(state.get("audio_age_ms", 0.0) or 0.0),
                    "rec": bool(self.video_cover),
                    "sources": {"bg": src_bg, "logo": src_logo},
                    "auto": {"fx_master": float(p.get("fx_master", 1.0)), "phases": float(p.get("auto_phase", 0.0)) >= 0.5,
                             "strobe": float(p.get("strobe_auto", 0.0)) >= 0.5, "foudre": lightning_on(p), "tempo": float(p.get("bpm_auto", 0.0)) >= 0.5,
                             "vj": bool(brain.status().get("vj", False))},
                }
                brain.set_status(gauges=gauges)
                self._brain_health_at, self._brain_frames = now, 0
        except Exception:                                               # le cerveau est un affichage : jamais d'arret du rendu pour lui
            pass

    def _dark_threshold(self, p: dict) -> float:
        """Seuil de luminosite du strobe : il ne blanchit que les parties plus sombres que ce seuil (1 = toute l'image). Le reglage « Sombre » de
        l'onglet Live s'applique a TOUS les eclairs (bouton, montee, strobe auto) ; un eclair du strobe auto peut etre plus restrictif (accent discret
        de groove : 50 %), jamais moins que le reglage."""
        user = min(max(float(p.get("strobe_dark", 0.15)), 0.05), 1.0)
        return min(user, self._strobe_auto_dark) if self._strobe_auto_now else user

    def _draw_veins(self, p: dict, size: tuple[int, int], bass: float, high: float, src) -> bool:
        """Foudre, style Veins (#399) : un shader plein ecran ecrit les veines (traits fins, #413) dans la meme texture que les rubans, puis ses mipmaps."""
        if src.empty:
            return False
        prog = self.foudre_veins_prog
        self._set(prog, "u_aspect", size[0] / max(size[1], 1))
        self._set(prog, "u_time", float(src.now))
        self._set(prog, "u_reveal", float(src.reveal) * float(self.breath.bright) ** 0.5)
        self._set(prog, "u_bass", float(bass))
        self._set(prog, "u_high", float(high))
        self._set(prog, "u_psy", float(p["foudre_psy"]))
        self._set(prog, "u_color", hex_to_rgb(str(p["foudre_color"])))
        self._set(prog, "u_center", tuple(float(v) for v in self.foudre_center))
        if "u_pulse" in prog:
            waves = (src.pulses() + [(0.0, 0.0)] * MAX_PULSES)[:MAX_PULSES]
            prog["u_pulse"].write(np.array(waves, dtype="f4").tobytes())
        self.foudre_fbo.viewport = (0, 0) + tuple(self.foudre_tex.size)
        self.foudre_fbo.use()
        self.foudre_fbo.clear(0.0, 0.0, 0.0, 0.0)
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = moderngl.ONE, moderngl.ONE
        self.foudre_veins_vao.render(moderngl.TRIANGLE_STRIP)
        self.ctx.disable(moderngl.BLEND)
        self.foudre_tex.build_mipmaps()
        return True

    @staticmethod
    def _fold_sectors(arr, fold: int, mirror: bool):
        """Symetrie du Mandala : `arr` (n, 7) = (x0, y0, x1, y1, largeur, vigueur, distance) d'un secteur ; rend les `fold` rotations (et leurs miroirs) empilees."""
        copies = []
        for k in range(max(int(fold), 1)):
            th = k * 2.0 * math.pi / max(int(fold), 1)
            c, s = math.cos(th), math.sin(th)
            for flip in ((1.0, -1.0) if mirror else (1.0,)):
                out = arr.copy()
                for i in (0, 2):
                    x, y = arr[:, i] * flip, arr[:, i + 1]
                    out[:, i], out[:, i + 1] = x * c - y * s, x * s + y * c
                copies.append(out)
        return np.concatenate(copies, axis=0)

    def _draw_bolt(self, p: dict, size: tuple[int, int], bass: float, high: float, t: float, src=None) -> bool:
        """Foudre : ecrit le reseau (segments de `bolt.segments()`) en rubans (melange MAX) dans la texture pleine resolution, puis ses mipmaps (halo).
        L'intensite (vigueur, ondes, basses, aigus) est calculee par le shader de sommets : ici seulement la geometrie et ses attributs.
        Rend faux s'il n'y a rien a composer. Le framebuffer de sortie est a rebinder par l'appelant."""
        src = src if src is not None else self.bolt
        if str(p["foudre_style"]) == "veins":
            return self._draw_veins(p, size, bass, high, src)
        segs = src.segments()
        if not segs:
            return False
        arr = np.asarray(segs, dtype="f4")
        if src is self.mandala:                                    # Mandala : un secteur de l'arbre, replique `fold` fois (tourne) avec son miroir
            arr = self._fold_sectors(arr, src.fold, src.mirror)
        arr = arr[:MAX_RIBBONS]
        n = len(arr)
        a, b = arr[:, 0:2], arr[:, 2:4]
        d = b - a
        tan = d / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
        nrm = np.stack([-tan[:, 1], tan[:, 0]], axis=1)
        style = str(p["foudre_style"])
        wk = fstyles.width_k(style) * self.breath.width if not fstyles.is_classic(style) else 1.0       # epaisseur du style x respiration (Classic : 1, inchange)
        half = np.maximum(arr[:, 4:5] * 0.5 * wk, MIN_HALF_TEXELS / max(self.foudre_tex.size[1], 1))        # au moins 1,5 texel de demi-largeur (#413 : pleine resolution, 3 px de trait au minimum)
        cov = np.clip(arr[:, 4:5] * 0.5 / half, MIN_COVER, 1.0)                                  # couverture : un ruban elargi garde de l'intensite (plancher : les brindilles restent visibles)
        fine = 1.0 - np.minimum(1.0, arr[:, 4:5] / W_TRUNK)
        ctr = np.stack([a, a, b, a, b, b], axis=1)                                          # (n, 6, 2) : deux triangles par segment, bouts prolonges d'une demi-largeur
        off = np.stack([(nrm - tan) * half, (-nrm - tan) * half, (nrm + tan) * half, (-nrm - tan) * half, (-nrm + tan) * half, (nrm + tan) * half], axis=1)
        across = np.broadcast_to(np.array([1, -1, 1, -1, -1, 1], dtype="f4")[None, :, None], (n, 6, 1))
        attrs = [np.broadcast_to(v[:, None, :], (n, 6, 1)) for v in (arr[:, 5:6], arr[:, 6:7], fine, cov)]      # vigueur, distance de chemin, finesse, couverture
        verts = np.concatenate([ctr, off, across] + attrs, axis=2).astype("f4")           # 9 flottants par sommet
        self.foudre_vbo.write(verts.tobytes())
        prog = self.foudre_prog
        self._set(prog, "u_aspect", size[0] / max(size[1], 1))
        self._set(prog, "u_color", hex_to_rgb(str(p["foudre_color"])))
        self._set(prog, "u_time", float(t))
        self._set(prog, "u_bass", float(bass))
        self._set(prog, "u_high", float(high))
        classic = fstyles.is_classic(style)
        self._set(prog, "u_psy", 0.0 if classic else float(p["foudre_psy"]))
        self._set(prog, "u_bright", float(self.breath.bright) * fstyles.bright_k(style))
        self._set(prog, "u_scale", float(self.breath.scale))
        if "u_pulse" in prog:
            waves = (src.pulses() + [(0.0, 0.0)] * MAX_PULSES)[:MAX_PULSES]
            prog["u_pulse"].write(np.array(waves, dtype="f4").tobytes())
        self.foudre_fbo.viewport = (0, 0) + tuple(self.foudre_tex.size)
        self.foudre_fbo.use()
        self.foudre_fbo.clear(0.0, 0.0, 0.0, 0.0)
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_equation = moderngl.MAX       # #413 : max et non somme : les bouts de rubans se recouvrent aux jonctions, la somme y faisait des perles
        self.foudre_vao.render(moderngl.TRIANGLES, vertices=n * 6)
        self.ctx.blend_equation = moderngl.FUNC_ADD
        self.ctx.disable(moderngl.BLEND)
        self.foudre_tex.build_mipmaps()
        return True

    # ---- Doodles du site : par-dessus tout, apres la trainee et le post-traitement (ni symetrie, ni teinte, ni PANIQUE n'y touchent)
    def add_doodle(self, rgba, now: float) -> None:
        """Pose un doodle (tableau uint8 RGBA premultiplie, premiere ligne = haut) a un endroit tire au hasard, entierement dans le cadre.
        A appeler depuis le fil GL. Au-dela de MAX_VISIBLE medias le plus ancien part."""
        h, w = rgba.shape[:2]
        tex = self.ctx.texture((w, h), 4, data=rgba.tobytes())
        tex.build_mipmaps()
        tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        self._doodle_id += 1
        ident = self._doodle_id
        self.doodle_tex[ident] = tex
        sw, sh = self.screen_size
        share = float((rgba[..., 3] < 250).mean())          # part transparente : texte / dessin detoure (taille moderee) ou photo (grande)
        rect = doodles.place(self._doodle_rng, w / h, sw / max(sh, 1), doodles.height_for(share), avoid=[it["rect"] for it in self.wall.items[-(doodles.MAX_VISIBLE - 1):]])
        for gone in self.wall.add(ident, rect, now):
            self._release_doodle(gone)

    def _release_doodle(self, ident) -> None:
        tex = self.doodle_tex.pop(ident, None)
        if tex is not None:
            tex.release()

    def _draw_doodles(self, target, size: tuple[int, int], now: float, presence: float = 1.0) -> bool:
        """Pose les doodles visibles sur la couche du logo (`target`) en relancant la passe LOGO de `scene.frag` pour chacun : texture et
        rectangle du doodle a la place de ceux du logo, donc fonte acide, cellules, contour lumineux et opacite du logo s'y appliquent
        comme au logo. Rend True si au moins un est dessine."""
        self.screen_size = size
        if not self.wall.items:                     # liste vide : aucun cout
            return False
        for gone in self.wall.step(now):
            self._release_doodle(gone)
        visible = self.wall.posed(now)
        if not visible:
            return False
        sp = self.scene_prog
        target.viewport = (0, 0, size[0], size[1])
        target.use()
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA        # couche premultipliee
        self._set(sp, "u_pass", 1.0)
        self._set(sp, "u_logo_on", 1.0)
        self._set(sp, "u_logo_straight", 0.0)
        try:
            for ident, rect, a, gone in visible:
                x, y, w, h = (float(v) for v in rect)
                self.doodle_tex[ident].use(1)
                # apparition / disparition : dissolution en blocs dans le shader (voir core.doodles.dissolve) ; le media ne bouge pas
                self._set(sp, "u_logo_rect", (x + w / 2, y + h / 2, w / 2, h / 2))
                self._set(sp, "u_dissolve", float(gone))
                self._set(sp, "u_logo_opacity", float(a) * presence)
                self.scene_vao.render(moderngl.TRIANGLE_STRIP)
        finally:
            self._set(sp, "u_dissolve", 0.0)                            # le logo, lui, reste entier
            self.ctx.disable(moderngl.BLEND)
        return True

    # ---- QR code permanent dans un coin : dessine en tout dernier, droit, sans aucun effet (il doit rester lisible par un telephone)
    _QR_VERT = ("#version 330\nin vec2 in_pos; out vec2 uv;\n"
                "void main() { uv = vec2(in_pos.x * 0.5 + 0.5, 0.5 - in_pos.y * 0.5); gl_Position = vec4(in_pos, 0.0, 1.0); }\n")
    _QR_FRAG = ("#version 330\nuniform sampler2D u_tex; in vec2 uv; out vec4 o;\n"
                "void main() { o = vec4(vec3(texture(u_tex, uv).r), 1.0); }\n")

    def _qr_texture(self, url: str):
        """Texture du QR de `url` (en cache tant que l'adresse ne change pas) ; None si l'adresse est vide ou trop longue."""
        if url == self._qr[0]:
            return self._qr[1], self._qr[2]
        old = self._qr[1]
        if old is not None:
            old.release()
        tex, side = None, 0
        if url:
            try:
                data, side = qrcode.to_gray(qrcode.encode(url))
                tex = self.ctx.texture((side, side), 1, data=data)
                tex.filter = (moderngl.NEAREST, moderngl.NEAREST)      # modules nets, jamais flous
                tex.repeat_x = tex.repeat_y = False
            except ValueError:
                tex, side = None, 0
        self._qr = (url, tex, side)
        return tex, side

    def _rd_dens(self, p: dict) -> "reaction.Dens":
        """Densite variable (#160) selon les reglages et le temps de derive integre."""
        return reaction.Dens(mode=str(p["bg_rd_dens"]), amount=float(p["bg_rd_dens_amount"]), reach=float(p["bg_rd_dens_reach"]),
                             count=float(p["bg_rd_dens_count"]), t=self._rd_dens_t)

    def _plant_args(self, p: dict, t: float) -> "PlantArgs | None":
        """Plantage d'un motif forme (#321) : prepare l'atlas par petites tranches (cache disque sinon) quand `bg_rd_instant` est au-dessus de 0 ;
        rend les arguments du plantage une fois l'atlas pret, None sinon (reglage 0, atlas pas pret ou impossible : la simulation reste celle d'avant,
        et l'atlas n'est meme pas cree a 0)."""
        instant = float(p.get("bg_rd_instant", 0.0) or 0.0)
        if instant <= 0.0:
            self.plant_progress = None
            return None
        at = self.plant_atlas
        if at is None:
            at = self.plant_atlas = PlantAtlas(self.ctx, self.vbo, self.shader_dir)
            at.load_cache()
        if not at.ready and not at.failed:
            at.advance(core_plant.plant_batch(at.stop * core_plant.PLANT_STEPS + at.steps, core_plant.total_steps(),
                                              bool(self.perf is not None and self.perf.active)))
        if at.ready:
            self.plant_progress = None
            return PlantArgs(at.texture, min(instant, 1.0), core_plant.plant_offset(t))
        self.plant_progress = None if at.failed else at.progress
        return None

    def _rd_mask(self, p: dict) -> "reaction.Mask":
        """Masque d'expansion (#178) selon les reglages et le temps de derive integre."""
        return reaction.Mask(shape=str(p["bg_rd_mask"]), count=float(p["bg_rd_mask_count"]), size=float(p["bg_rd_mask_size"]),
                             angle=float(p["bg_rd_mask_angle"]), soft=float(p["bg_rd_mask_soft"]), invert=float(p["bg_rd_mask_invert"]) >= 0.5,
                             t=self._rd_mask_t)

    def _labyrinth(self, sp, p: dict, dt: float, t: float, react: float, bg_au, state: dict, kicks_on: bool, size: tuple[int, int] | None = None,
                   real_dt: float | None = None) -> None:
        """Palette labyrinthe : fait avancer la simulation (seulement si elle est affichee) et pose ses uniforms (texture unite 6).
        `dt` deja multiplie par le master du tempo (`real_dt` : temps reel de l'image, pour le lissage de l'affichage) ; basses = forme et vitesse, kicks = germes, enveloppe du kick = ecart des couches.
        `size` = cadre du rendu : pendant un enregistrement (`video_cover`) la grille 16:9 est lue ROGNEE au centre pour un cadre d'un autre rapport (vertical, carre)."""
        active = p["bg_mode"] == "pattern" and p["bg_palette"] == "labyrinthe"
        beats = int(state.get("beats", 0))
        if active:
            if self.rd is None:
                self.rd = ReactionDiffusion(self.ctx, self.vbo, self.shader_dir)
                self.rd.half = str(p["bg_rd_sym"]) == "none"      # demi-precision sans symetrie (#225) ; la Liberte demande 32 bits
            self.rd.ensure(float(p["bg_rd_scale"]), t, reaction.plan(str(p["bg_rd_dens"]) != "none"))      # grille simulee reduite (#407)
            gw, gh = self.rd.size
            sym, branches, free = str(p["bg_rd_sym"]), int(p["bg_rd_branches"]), float(p["bg_rd_free"])
            want_half = sym == "none"
            zone = reaction.Zone(mix=float(p["bg_rd_mix"]), t=self._rd_zone_t, sym=sym, branches=branches, free=free, aspect=gw / gh,
                                 void=float(p["bg_rd_void"]), mask=self._rd_mask(p), dens=self._rd_dens(p))
            sig =(sym, branches if sym == "rot" else 0)
            redraw = str(p["bg_rd_redraw"])
            if not self._rd_active:                    # activation : repart d'un etat seme propre (germes en orbite si symetrie)
                self.rd.reset(self.rd.seed, zone, half=want_half)
                self._rd_redraw.reset(redraw)
                self._rd_beats, self._rd_pending = beats, []
                self._rd_sig, self._rd_want = sig, None
            elif sig != self._rd_sig:                  # un motif deja installe ne prend pas la symetrie : il repart des germes
                if self._rd_want is None or self._rd_want[0] != sig:      # (apres un delai : un curseur en mouvement ne relance pas a chaque cran)
                    self._rd_want = (sig, t)
                elif t - self._rd_want[1] >= reaction.RESEED_DELAY_S:
                    self.rd.reset(self.rd.seed, zone, half=want_half)
                    self._rd_redraw.reset(redraw)
                    self._rd_beats, self._rd_pending = beats, []
                    self._rd_sig, self._rd_want = sig, None
            else:
                self._rd_want = None
            bass = react * float(bg_au[0])
            bud = float(p["bg_rd_bud"]) >= 0.5
            if kicks_on and self._rd_beats is not None:
                new = []
                for k in range(self._rd_beats + 1, beats + 1):        # apparitions (#187) : seule une part des kicks seme ; contre le motif, plus de candidats
                    if reaction.kick_spawns(k, p["bg_rd_spawn"]):
                        new += reaction.colonize(reaction.kick_seeds(k, reaction.kick_candidates(bud) + reaction.redraw_seeds(redraw, react)), sym, branches, free, gw / gh, salt=k)
                # sans symetrie : au plus 4 germes en attente comme avant (comportement d'origine) ; avec : file bornee des orbites
                self._rd_pending = reaction.queue_seeds(self._rd_pending, new)[-(4 if sym == "none" and redraw != "living" else reaction.MAX_PENDING_SEEDS):]
            self._rd_beats = beats
            n, step_dt = reaction.substeps(dt, float(p.get("bg_rd_speed", 1.0)), bass, (gw, gh), self.rd.plan, half=self.rd.dtype == "f2")      # vitesse du motif (#319, #407) : la meme a toutes les tailles
            if n > 0:                                  # tempo 0 ou vitesse 0 = motif fige : les germes et les zones attendent
                self._rd_zone_t += dt * reaction.ZONE_SPEED * float(p["bg_rd_drift"])
                self._rd_mask_t += dt * reaction.MASK_SPEED * float(p["bg_rd_mask_drift"])
                self._rd_dens_t += dt * reaction.DENS_SPEED * float(p["bg_rd_dens_drift"])
                zone = zone._replace(t=self._rd_zone_t, mask=self._rd_mask(p), dens=self._rd_dens(p),
                                     redraw=self._rd_redraw.advance(n * step_dt, redraw, float(p["bg_rd_redraw_rate"]), react * float(bg_au[2]) if kicks_on else 0.0)
                                     ._replace(angle=float(p["bg_rd_redraw_angle"])))
                self._rd_pending = self.rd.step(n, min(max(float(p["bg_rd_shape"]) + 0.4 * bass, 0.0), 1.0), self._rd_pending, zone, bud, self._plant_args(p, t), dt=step_dt)
            else:
                self._plant_args(p, t)                 # l'atlas se prepare meme quand le motif est fige (tempo 0), pour etre pret au redemarrage
            self.rd.watch(t, zone)
            self.rd_note = "" if self.rd.dtype == "f4" or sym == "none" else "Liberte sans effet : etat de la simulation en 16 bits"
            smooth = float(p.get("bg_rd_smooth", 0.0))
            if smooth > 0.0:                           # fluidite (issue #189) : l'affichage rattrape l'etat en temps reel (motif fige compris)
                self.rd.smooth(reaction.display_alpha(dt if real_dt is None else real_dt, smooth) if self._rd_active else 1.0)
            self._scene_units[6] = self.rd.shown(smooth > 0.0, self._rd_redraw.living)
            w, h = self.rd.full
            self._set(sp, "u_rd_crop", fit_cover((w, h), size) if self.video_cover and size else (0.0, 0.0, 1.0, 1.0))
            self._rd_gap = reaction.gap_open(self._rd_gap, float(bg_au[2]), dt)       # zone morte + fermeture douce : plus de vibration constante
            self._set(sp, "u_rd", (float(p["bg_rd_offset"]) * (1.0 + 1.5 * react * self._rd_gap), 0.5 / h,
                                  float(p["bg_rd_layers"]) * reaction.LAYER_SPREAD, 0.0))
            for key, name in (("bg_rd_color1", "u_rd_c1"), ("bg_rd_color2", "u_rd_c2"), ("bg_rd_color3", "u_rd_c3"), ("bg_rd_ground", "u_rd_ground")):
                self._set(sp, name, hex_to_rgb(p[key], DEFAULT_PARAMS[key]))
        else:
            self._scene_units[6] = self.video_tex      # une unite jamais vide, meme hors de cette palette
        self._set(sp, "u_rd_tex", 6)
        self._rd_active = active

    def _draw_qr(self, target, size: tuple[int, int], p: dict) -> None:
        if float(p.get("qr_on", 0.0)) < 0.5:
            return
        tex, modules = self._qr_texture(str(p.get("qr_url", "")).strip())
        if tex is None:
            return
        width, height = size
        ppm = max(1, round(float(p["qr_size"]) * height / modules))            # pixels par module : entier, les bords restent nets
        side = ppm * modules
        if side > min(width, height):
            return
        gap = max(4, round(0.02 * height))
        corner = str(p.get("qr_corner", "bas droite"))
        x = gap if "gauche" in corner else width - side - gap
        y = gap if corner.startswith("bas") else height - side - gap          # origine GL en bas a gauche
        if self._qr_prog is None:
            self._qr_prog = make_program(self.ctx, self._QR_VERT, self._QR_FRAG)
            self._qr_vao = self.ctx.vertex_array(self._qr_prog, [(self.vbo, "2f", "in_pos")])
        target.use()
        target.viewport = (x, y, side, side)
        tex.use(0)
        self._qr_prog["u_tex"].value = 0
        self.ctx.disable(moderngl.BLEND)
        self._qr_vao.render(moderngl.TRIANGLE_STRIP)
        target.viewport = (0, 0, width, height)

    _BLIT_VERT = ("#version 330\nin vec2 in_pos; out vec2 uv;\n"
                  "void main() { uv = in_pos * 0.5 + 0.5; gl_Position = vec4(in_pos, 0.0, 1.0); }\n")
    _BLIT_FRAG = ("#version 330\nuniform sampler2D u_tex; in vec2 uv; out vec4 o;\n"
                  "void main() { o = vec4(texture(u_tex, uv).rgb, 1.0); }\n")

    def blit_fit(self, target, tex, src_size: tuple[int, int], dst_size: tuple[int, int]) -> None:
        """Copie `tex` (orientation OpenGL, `src_size`) dans `target` (`dst_size`) en gardant son rapport, bandes noires de chaque cote (l'enregistrement
        s'affiche ainsi dans la fenetre, quelle que soit sa forme). Fenetre reduite a rien : rien."""
        x, y, w, h = fit_rect(src_size, dst_size)
        if w <= 0 or h <= 0:
            return
        if self._blit_prog is None:
            self._blit_prog = make_program(self.ctx, self._BLIT_VERT, self._BLIT_FRAG)
            self._blit_vao = self.ctx.vertex_array(self._blit_prog, [(self.vbo, "2f", "in_pos")])
        target.use()
        target.viewport = (0, 0, dst_size[0], dst_size[1])
        target.clear(0.0, 0.0, 0.0, 1.0)
        target.viewport = (x, y, w, h)
        tex.use(0)
        self._blit_prog["u_tex"].value = 0
        self.ctx.disable(moderngl.BLEND)
        self._blit_vao.render(moderngl.TRIANGLE_STRIP)
        target.viewport = (0, 0, dst_size[0], dst_size[1])

    @staticmethod
    def _set(prog, name: str, value) -> None:
        if name in prog:   # un uniform inutilise est elimine par le compilateur
            prog[name].value = value

    def _xfx_frame(self, pp, p: dict, state: dict, dt: float, rect, bass) -> None:
        """Effets complementaires (#429 a #432) : fait avancer leurs machines a etats puis copie leur sortie dans les uniforms de post.frag. Rien d'actif : un seul uniform a 0."""
        now = time.monotonic()
        hits_total = int(state.get("hits", 0))
        new_hits, self._xfx_hits = max(hits_total - self._xfx_hits, 0), hits_total
        pos = self.bar_pos
        beat = int(math.floor(pos)) if pos is not None else None
        max_hz, max_s = float(p["strobe_max_hz"]), float(p["strobe_max_s"])
        f = self.xfx.update(p, dt, now, kicks=int(self._new_kicks), hits=new_hits, bass=float(bass), beat=beat,
                            logo_xy=(float(rect[0]), float(1.0 - rect[1])) if self.has_logo else (0.5, 0.5),
                            allow_flash=lambda t_: self.strobe_limiter.allow(t_, max_hz, max_s))
        self._set(pp, "u_x_on", f.on)
        if f.on < 0.5:
            return
        self._set(pp, "u_x_rc", (*f.rchroma, 0.0, 0.0))
        self._set(pp, "u_x_trail", (*f.trail, 0.0, 0.0))
        self._set(pp, "u_x_kinv", f.kinv)
        self._set(pp, "u_x_shock_w", (f.shock_w, 0.0, 0.0, 0.0))
        self._set(pp, "u_x_n", (*f.n, 0.0, 0.0))
        self._set(pp, "u_x_slice", (*f.slice, 0.0))
        self._set(pp, "u_x_vhs", (*f.vhs, 0.0))
        self._set(pp, "u_x_hold", (*f.hold, 0.0, 0.0))
        self._set(pp, "u_x_jelly", (*f.jelly, 0.0, 0.0))
        self._set(pp, "u_x_twist", (*f.twist, 0.0))
        self._set(pp, "u_x_shear", (*f.shear, 0.0))
        for name, rows in (("u_x_shock", f.shock), ("u_x_drop", f.drops)):
            if name in pp:
                pp[name].write(np.array([[float(x) for x in row] for row in rows], dtype="f4").tobytes())

    def draw(self, target, size: tuple[int, int], state: dict, params: dict, t: float) -> None:
        width, height = size
        if self.compiler is not None:
            self.compiler.collect()
        p = {**DEFAULT_PARAMS, **params}       # un dict partiel (tests) reste valide
        fm = _unit(float(p["fx_master"]) * float(p["phase_fx"]), 0.0, 2.0)   # master des effets : x l'intensite de tous les effets (copie : `params` n'est pas touche)
        if fm != 1.0:
            for key in ("master", "melt_depth", "cell_amount", "noise_amount", "noise_b_amount", "holo_intensity", "holo_warp", "holo_dust"):
                p[key] = float(p[key]) * fm
        fx_on, fx_int, master = p["fx_on"], p["fx_int"], p["master"]
        state = macros.tighten(state, macros.signed(p, "macro_tightness"))
        # Masters du Mode VJ : reactivite = tout ce qui vient de l'audio est multiplie (0 = le visuel ne reagit plus au son) ;
        # tempo = les animations (halo, fonte, cellules, fond, noise) avancent plus ou moins vite.
        build = _unit(p["build"])                                      # montee en cours : plus de reactivite, strobe, teinte qui derive
        react_m = _unit(float(p["react_master"]) * float(p["phase_react"]) * (1.0 + build), 0.0, 3.0)
        tempo = effective_tempo(p)                                      # master x phase du morceau (tres lent en ambiance)
        if react_m != 1.0:
            state = {**state, **{k: float(state[k]) * react_m for k in ("bass", "mid", "high", "rms", "beat", "hit", "snare", "hat", "beat_bg", "beat_logo") if k in state}}
            if "bands" in state:                                       # les bandes fines (lot 5) suivent aussi le master de reactivite
                state["bands"] = [float(v) * react_m for v in state["bands"]]
                state["band_rise"] = [float(v) * react_m for v in state.get("band_rise", ())]
            state["react_m"] = react_m                                 # ... et les sources de pulsation (elles n'ont pas d'enveloppe dans `state`)
        bass, high, beat = state["bass"], state["high"], state["beat"]
        # Sources audio par couche : le fond et le logo peuvent reagir a des parties differentes du son (lie : le logo suit la source du fond).
        linked = float(p["fx_link"]) >= 0.5
        # Source « auto » : le tableau phase x couche (core/audio_layers.AUTO_TABLE), sans phase connue (ou phases auto coupees) : comme « tout ».
        phase_name = (state.get("phase") or {}).get("name") if float(p["auto_phase"]) >= 0.5 else None
        table_bg, table_logo = auto_sources(phase_name, state.get("since_hit"))
        bg_auto = p["src_bg"] == "auto"
        if linked:       # lies, le logo suit le fond ; si le fond est en auto, le logo prend sa propre colonne du tableau
            logo_auto = bg_auto
            src_bg = table_bg if bg_auto else p["src_bg"]
            src_logo = table_logo if bg_auto else src_bg
        else:
            logo_auto = p["src_logo"] == "auto"
            src_bg = table_bg if bg_auto else p["src_bg"]
            src_logo = table_logo if logo_auto else p["src_logo"]
        self.sources_now = (src_bg, src_logo, bg_auto, logo_auto)
        # Chaque couche a aussi son kick (sensibilite propre), son retard et son lissage ; liees, le logo reprend ceux du fond.
        lk = "bg" if linked else "logo"
        bg_au = self._layer_filters[0].step(t, self._src_mix[0].levels(t, state, src_bg, "bg", bg_auto), p["lag_bg"], p["smooth_bg"])
        lg_au = self._layer_filters[1].step(t, self._src_mix[1].levels(t, state, src_logo, lk, logo_auto), p["lag_" + lk], p["smooth_" + lk])
        lg_bass, lg_high, lg_beat = lg_au[0], lg_au[1], lg_au[2]
        # Reactivite par effet (mode auto avec phase connue) : un vecteur audio par effet et par couche, chacun avec sa source et son dosage ;
        # sinon les quatre effets lisent le vecteur de la couche (comportement d'avant, image identique). Le logo lie prend sa propre colonne si le fond est en auto.
        fx_tab = auto_fx(phase_name, state.get("since_hit"), state.get("since_snare"))
        bg_fx = bg_auto and fx_tab is not None
        logo_fx = (bg_auto if linked else logo_auto) and fx_tab is not None
        fdt = 0.0 if self._fx_t is None else min(max(t - self._fx_t, 0.0), 0.1)
        self._fx_t = t
        self.fx_now = {"bg": None, "logo": None}
        au_bg_fx, au_logo_fx = [bg_au] * 4, [lg_au] * 4
        if bg_fx:
            raw = self._fx_bank.levels(t, fdt, state, "bg", fx_tab["bg"], "bg", True)
            au_bg_fx = [self._fx_filters["bg"][i].step(t, raw[i], p["lag_bg"], p["smooth_bg"]) for i in range(4)]
            self.fx_now["bg"] = self._fx_bank.active("bg")
        if logo_fx:
            raw = self._fx_bank.levels(t, fdt, state, "logo", fx_tab["logo"], lk, True)
            au_logo_fx = [self._fx_filters["logo"][i].step(t, raw[i], p["lag_" + lk], p["smooth_" + lk]) for i in range(4)]
            self.fx_now["logo"] = self._fx_bank.active("logo")
        since_down = self._downbeat.update(t, state)                                   # appele a chaque image : le compte des kicks reste juste
        # l'onde de choc ne part que sur le « 1 » de la mesure ; pour une autre cadence (chaque kick...), sa ligne de routage (bg_ripple / lg_ripple)
        au_bg_fx, au_logo_fx = ripple_on_downbeat(au_bg_fx, since_down), ripple_on_downbeat(au_logo_fx, since_down)
        # Renforts de fin de cycle (#164) : groove et pic en mode auto par effet, glitch et aberration plus forts sur les derniers temps d'un 8 / 16 / 32
        self.cycle_boost = phrase_boost(state.get("phrase_pos"), float(p.get("cycle_accent", 1.0))) if phase_name in ("groove", "peak") else 1.0
        if self.cycle_boost != 1.0:
            if bg_fx:
                au_bg_fx = accent_vectors(au_bg_fx, self.cycle_boost)
            if logo_fx:
                au_logo_fx = accent_vectors(au_logo_fx, self.cycle_boost)
        # Routage audio par effet (#198) : une ligne modifiee remplace le vecteur de SON effet, APRES le « 1 » de mesure et les renforts (elle est
        # explicite). Lignes par defaut : rien ne change (image identique a avant).
        # Lies (fx_link = 1), les effets du logo suivent la ligne du fond (comme la source, le retard et le lissage de la couche).
        # Le voyant (routes_now) ne montre que les lignes reglees par l'utilisateur (pas celles du logo lie, qui suivent le fond) ; une ligne qui
        # n'est plus calculee perd sa memoire (prune : pas d'onde fantome quand on la reroute) ; fx_now dit la source routee, pas celle du tableau.
        self.routes_now = {}
        self.levels_now = {}
        active: list[str] = []
        if not routing.is_default(p):
            au_bg_fx, au_logo_fx = list(au_bg_fx), list(au_logo_fx)
            for rid, (layer, i) in routing.FX_LINES.items():
                like = routing.fx_route_id(rid, linked)
                if routing.is_default(p, like):
                    continue
                active.append(rid)
                if layer == "bg":
                    au_bg_fx[i] = self._routes.vector(t, state, p, rid, au_bg_fx[i], table_bg, p["lag_bg"], p["smooth_bg"], "bg")
                else:
                    au_logo_fx[i] = self._routes.vector(t, state, p, rid, au_logo_fx[i], table_logo, p["lag_" + lk], p["smooth_" + lk], lk, like)
                info = self._routes.info(rid)
                if info is None:
                    continue
                if like == rid:
                    self.routes_now[rid] = info
                if self.fx_now.get(layer) is not None:
                    effect = EFFECTS[i]
                    self.fx_now[layer] = [a for a in self.fx_now[layer] if a[0] != effect] + [(effect, info[0], routing.route_of(p, like)[1])]
        # Onde de choc programmee sur un creneau de fin de phrase (#337) : elle part UNE fois, au front du creneau, au lieu de suivre le son
        # (chaque temps, chaque kick) pendant toute la partie haute. Lies, le logo suit l'automation du fond.
        rg = self.ripple_gate
        if rg:
            if rg.get("fx_int1") is not None:
                au_bg_fx = list(au_bg_fx)
                au_bg_fx[RIPPLE_FX] = (0.0, 0.0, 1.0, float(rg["fx_int1"]))
            logo_since = rg.get("fx_int1" if linked else "fxl_int1")
            if logo_since is not None:
                au_logo_fx = list(au_logo_fx)
                au_logo_fx[RIPPLE_FX] = (0.0, 0.0, 1.0, float(logo_since))
        noisy = {r.id: routing.noise_of(p, r.id) for r in routing.routable() if routing.noise_on(p, r.id)}      # lignes qui recoivent le Noise (#405) -> sa source
        for rid, (layer, i) in routing.FX_LINES.items():                   # barres de niveau (#376) : une ligne qui herite de la couche (ou du fond, logo lie) montre le niveau qu'elle lit
            vec = (au_bg_fx if layer == "bg" else au_logo_fx)[i]
            self.levels_now[rid] = routing.level_of(vec)
        any_route = bool(active) or not routing.is_default(p)
        base_all = (float(bass), float(high), float(beat), float(state.get("since_beat", NO_KICK)))      # lignes globales : le son entier

        def line(rid: str, base: tuple) -> tuple:
            """Vecteur d'une ligne hors shader (motif, reactions du logo, globales), Noise ajoute si elle le recoit (#405)."""
            if rid not in noisy:
                return sound_line(rid, base)
            silent = routing.is_default(p, rid) and routing.BY_ID[rid].default == routing.NONE   # halo : sa ligne par defaut est « Rien », pas le son de la couche
            v = routing.add_noise(rid, SILENT if silent else sound_line(rid, base), *nz[noisy[rid]])
            self.levels_now[rid] = routing.level_of(v)
            return v

        def sound_line(rid: str, base: tuple) -> tuple:
            """Le son d'une ligne hors shader : `base` tel quel si elle est par defaut (image d'avant)."""
            if not any_route or routing.is_default(p, rid):
                if routing.BY_ID[rid].default != routing.NONE:
                    self.levels_now[rid] = routing.level_of(base)             # ligne par defaut : elle lit le vecteur de sa couche, on montre son niveau (#376)
                return base
            if rid == "bg_contrast" and routing.route_of(p, rid)[0] == "snare":        # source de depart, dosage change : la meme lecture directe, dosee
                v = (0.0, 0.0, base[2] * routing.route_of(p, rid)[1], NO_KICK)
                self.levels_now[rid] = routing.level_of(v)
                return v
            layer = routing.BY_ID[rid].layer
            if layer == "logo":
                v = self._routes.vector(t, state, p, rid, base, table_logo, p["lag_" + lk], p["smooth_" + lk], lk)
            elif layer == "bg":
                v = self._routes.vector(t, state, p, rid, base, table_bg, p["lag_bg"], p["smooth_bg"], "bg")
            else:
                v = self._routes.vector(t, state, p, rid, base, table_bg, 0.0, 0.0, "bg")
            active.append(rid)
            info = self._routes.info(rid)
            if info is not None:
                self.routes_now[rid] = info
                self.levels_now[rid] = info[1]
            return v
        dt = 0.0 if self._last_t is None else min(max(t - self._last_t, 0.0), 0.1)
        self._last_t = t
        raw_dt = dt
        dt *= tempo
        # Noise : houle et coups au hasard (x force) qui s'ajoutent au son des lignes choisies (avant la premiere lecture d'une ligne).
        nz, nz_vec = {}, {}                                               # (houle, coup) de chaque source ; et ce que lit le shader : + secondes depuis le coup, force
        for name, drive in self.noises.items():
            cfg = noise_drive.config(p, name)
            drive.step(dt, cfg, bar=self.bar_pos, raw_dt=raw_dt)
            nz[name] = (drive.swell() * cfg.amount, drive.beat() * cfg.amount)
            nz_vec[name] = (*nz[name], float(drive.since), cfg.amount)
        self.noise_out = nz
        nz_fx = routing.noise_lines(p, linked)
        for rid, (layer, _i) in routing.FX_LINES.items():                  # leurs barres de niveau montrent aussi le Noise
            slot = routing.NOISE_FX_ORDER.index(rid[3:])
            if nz_fx[layer][slot]:
                self.levels_now[rid] = max(self.levels_now[rid], nz[routing.NOISES[int(nz_fx[layer][slot])]][0 if slot == 0 else 1])
        # Respiration (overlay et fond en opposition de phase), cycle de teinte, phases de la composition : integres image par image.
        pul0 = state.get("pulse") or {}
        pul_ok, pul_period = pul0.get("state") in ("cale", "libre"), float(pul0.get("period_ms", 0.0)) / 1000.0
        self._breath_t += dt / max(cycle_seconds(float(p["breath_period"]), float(p["breath_beats"]), pul_period, pul_ok), 1.0)
        wave = 0.5 + 0.5 * math.sin(2.0 * math.pi * self._breath_t)
        breath = 0.5 * _unit(p["phase_breath"])                         # respiration de la phase (ambiance / cassure), en plus de celle des reglages
        ov = _unit(p["overlay_master"]) * _unit(p["phase_overlay"]) * _unit(p.get("text_fade", 1.0)) * (1.0 - max(_unit(p["breath_overlay"]), breath) * wave)      # presence de l'overlay (0 = efface)
        bg_level = _unit(p["bg_master"]) * _unit(p["phase_bg"]) * (1.0 - max(_unit(p["breath_bg"]), breath) * (1.0 - wave))
        # Respiration sur la pulsation (lot 5) : creux entre les temps, sommet sur le temps ENTENDU ; sans pulsation calee, l'enveloppe des basses.
        bp = _unit(p["breath_pulse"])
        self._bp_swell = 0.5
        if bp > 0.0:
            br_bass = line("breath", base_all)[0]                       # routage (#198) : par defaut les basses du son entier, comme avant
            pul = state.get("pulse") or {}
            if pul.get("state") in ("cale", "libre") and pul.get("phase_now") is not None:
                sw = pulse_swell(pul["phase_now"], float(pul.get("period_ms", 500.0)) / 1000.0, float(state.get("lead_s", 0.0)))
            else:
                sw = min(max(float(br_bass), 0.0), 1.0)
            self._bp_swell = sw
            ov *= 1.0 - bp * 0.5 * (1.0 - sw)                           # l'overlay respire : jusqu'a -50 % entre deux temps
            bg_level *= 1.0 - bp * 0.3 * (1.0 - min(max(float(br_bass), 0.0), 1.0))       # le fond suit le corps des basses
        self._hue_phase = (self._hue_phase + dt * (float(p["hue_cycle"]) + float(p["phase_hue"]))) % 360.0
        spec = _unit(p["hue_spectrum"])
        if spec > 0.0:                                                  # graves = chaud, aigus = froid, suivi lisse (0,5 s) pour ne pas clignoter
            hv = line("hue", base_all)                                  # routage (#198) : par defaut le son entier
            # la teinte vient du RAPPORT aigus / graves (insensible a un facteur commun) : le dosage de la ligne agit donc sur son amplitude
            self._hue_spec += (spectral_hue(hv[0], hv[1]) * routing.route_of(p, "hue")[1] - self._hue_spec) * (1.0 - math.exp(-raw_dt / 0.5))
        hue_beat = self._hue_beat.update(p, state.get("grid_beat"))    # saut net sur la grille du temps ; sans grille il reste ou il est
        hue_deg = (float(p["hue_master"]) + self._hue_phase + build * 120.0 + spec * self._hue_spec + hue_beat) % 360.0
        self._comp_t += dt
        self._comp_rot += dt * math.radians(float(p["comp_rot"]))
        self.sym_now = self._symmetry_frame(p, state, raw_dt)
        eff = [float(fx_on[i]) * float(fx_int[i]) * master for i in range(5)]
        # routage (#198) : pulsation, tremblement et contour ont chacun leur ligne (par defaut le vecteur du logo, comme avant)
        v_jit = line("lg_jitter", lg_au)
        lg_pul, lg_jit, lg_glo = line("lg_pulse", lg_au)[2], v_jit[1], line("lg_glow", lg_au)[0]
        if src_logo in HIT_SOURCES and routing.is_default(p, "lg_jitter"):
            lg_jit = max(lg_jit, v_jit[2])                 # logo sur les hats, les snares ou les frappes : il tremble a chacune (#498)
        beat_l, high_l, bass_l = lg_pul, lg_jit, lg_glo

        self._ensure_scene(size)
        bg_scale = self.bg_scale if p["bg_mode"] == "pattern" else 1.0       # fond genere seulement (#523)
        bg_size = bgscale.scaled(size, bg_scale)
        self._ensure_background(bg_size)

        # Passe 1 : video + logo (pulse, jitter, contour lumineux). L'interrupteur/intensite
        # "logo" (effet 5) module les trois reactions a l'audio; position, taille et
        # opacite restent celles des reglages meme effet coupe.
        logo_fx = eff[4]
        pulse = p["logo_pulse"] * beat_l * logo_fx
        jit = p["logo_jitter"] * high_l * logo_fx
        jitter = (float(self.rng.uniform(-1, 1)) * jit, float(self.rng.uniform(-1, 1)) * jit)
        is_text = self.logo_kind == "text"
        rect = logo_layout(width, height, self.logo_aspect, p["text_scale"] if is_text else p["logo_scale"],
                           (p["logo_x"], p["logo_y"]), pulse, jitter, "height" if is_text else "box")
        sp = self.scene_prog
        self._set(sp, "u_video", 0)
        self._set(sp, "u_logo", 1)
        self._set(sp, "u_res", (float(width), float(height)))        # toujours l'image finale : les tailles du fond restent en pixels d'ecran
        self._set(sp, "u_bg_px", float(1.0 / bg_scale))
        src_tex = self.mode_tex or self.video_tex
        self._set(sp, "u_video_crop", fit_cover(src_tex.size, (width, height)) if self.video_cover else (0.0, 0.0, 1.0, 1.0))
        self._set(sp, "u_logo_rect", rect)
        self._set(sp, "u_logo_on", 1.0 if self.has_logo else 0.0)
        self._set(sp, "u_logo_straight", 1.0 if self.logo_video is not None else 0.0)
        if self.logo_video is not None:
            self.logo_video.reader.upload_to(self.logo_tex)
        self._set(sp, "u_logo_opacity", min(max(float(p["logo_opacity"]), 0.0), 1.0) * ov)
        self._set(sp, "u_bass", float(bass_l))
        glow_now = min(float(p["logo_glow"]) * logo_fx, 3.0) * ov
        self._set(sp, "u_glow", glow_now)
        self._set(sp, "u_glow_radius", float(p["logo_glow_radius"]))
        self._set(sp, "u_glow_color", hex_to_rgb(p["logo_glow_color"]))
        bg_fl = line("bg_flash", bg_au)                                 # routage (#198) : flash du motif (composante kick), par defaut le fond
        self._set(sp, "u_beat", float(bg_fl[2]))
        # Vague de lettres (#199) : seulement avec la source Texte ; l'horloge tourne avec le temps `t` de l'image
        text_src = self.logo_kind == "text" and self.has_logo
        ola_dur, ola_every, ola_fade = clean_ola(p["text_ola_dur"], p["text_ola_every"], p["text_ola_fade"])
        tau, self.ola_relight = self._ola.update(t, text_src and float(p["text_ola_on"]) >= 0.5, ola_dur, ola_every)
        self._ola_vec = (0.0, 0.0, ola_dur, ola_fade) if tau is None else (1.0, float(tau), ola_dur, ola_fade)
        self._set(sp, "u_ola", self._ola_vec)
        self._set(sp, "u_text_rank", 2)
        self._update_text_fill(sp, t, p, text_src)
        tw, th = self.logo_tex.size
        self._set(sp, "u_text_border", (min(max(float(p["text_border"]), 0.0), 8.0) if text_src else 0.0, float(tw), float(th)))     # fine bordure noire du texte (#199)

        # Fond: video ffmpeg ou motif genere. Les phases avancent meme quand le motif est cache,
        # pour qu'un retour au motif ne reparte pas d'un etat fige.
        # Halo holographique: phase integree (changer la vitesse ne fait pas sauter les reflets). Sans
        # holo_react (defaut), ni l'intensite ni la vitesse ne dependent de l'audio.
        for hkey in core_holo.REACT_KEYS:                  # reaction audio de chaque reglage du halo (#247) ; `p` est une copie : `params` n'est pas touche
            hrid = f"lg_holo_{hkey[5:]}"
            if hrid in noisy or not routing.is_default(p, hrid):            # ligne par defaut = « Rien » (#259) : aucun calcul, image d'avant ; sinon son niveau, dosage compris
                p[hkey] = core_holo.react_value(hkey, p[hkey], float(line(hrid, lg_au)[0]))
        h_react = max(float(p["holo_react"]), 0.0)
        self._holo_t += dt * float(p["holo_speed"]) * (1.0 + h_react * float(line("lg_holo", lg_au)[0]) * 3.0)
        self._holo_wt += dt * max(float(p["holo_wobble_speed"]), 0.0) * core_holo.WOBBLE_TIME
        holo_on = float(p["holo_on"]) >= 0.5 and self.has_logo
        # Fonte acide: phase integree (changer la periode ne fait pas sauter l'animation). Triangle 0 -> 1 -> 0 avec
        # un palier intact et un palier dissous, adouci: le logo reste lisible un moment, puis fond, puis se reforme.
        m_react = max(float(p["melt_react"]), 0.0)
        self._melt_t += dt / max(cycle_seconds(float(p["melt_period"]), float(p["melt_beats"]), pul_period, pul_ok), 1.0) * (1.0 + m_react * float(line("lg_melt", lg_au)[0]) * 3.0)
        self._melt_clock += dt
        tri = 1.0 - abs(2.0 * (self._melt_t % 1.0) - 1.0)
        s_ = min(max((tri - 0.15) / 0.7, 0.0), 1.0)
        melt = s_ * s_ * (3.0 - 2.0 * s_) * min(max(float(p["melt_depth"]), 0.0), 1.0)
        if float(p["melt_on"]) < 0.5:
            melt = 0.0
        ramp = min(MELT_FADE, 0.5 * min(max(float(p["melt_depth"]), 0.0), 1.0))          # largeur du fondu (jamais plus de la moitie de la profondeur reglee)
        x_ = 1.0 if ramp <= 0.0 else min(max(melt / ramp, 0.0), 1.0)
        self._set(sp, "u_melt_fade", x_ * x_ * (3.0 - 2.0 * x_))                          # la fonte arrive et part en douceur : plus de marche au seuil (#388)
        self._set(sp, "u_melt", melt)
        self._set(sp, "u_melt_scale", max(float(p["melt_scale"]), 0.1))
        self._set(sp, "u_melt_edge", max(float(p["melt_edge"]), 0.0))
        self._set(sp, "u_melt_color", hex_to_rgb(p["melt_color"], DEFAULT_PARAMS["melt_color"]))
        self._set(sp, "u_melt_t", self._melt_clock)
        self._set(sp, "u_melt_style", float(melt_styles.index(p["melt_style"])))
        # Cellules du logo: derive integree (changer la vitesse ne fait pas sauter les gouttes).
        c_react = max(float(p["cell_react"]), 0.0)
        cell_au = line("lg_cells", lg_au)
        self._cell_t += dt * float(p["cell_speed"]) * (1.0 + c_react * float(cell_au[0]) * 3.0)
        cell_on = float(p["cell_on"]) >= 0.5
        self._set(sp, "u_cell", min(max(float(p["cell_amount"]), 0.0), 1.0) if cell_on else 0.0)
        self._set(sp, "u_cell_scale", max(float(p["cell_scale"]), 0.1))
        self._set(sp, "u_cell_fusion", max(float(p["cell_fusion"]), 0.05) * (1.0 + c_react * float(cell_au[2]) * 0.6))
        self._set(sp, "u_cell_flat", min(max(float(p["cell_flat"]), 0.0), 1.0))
        self._set(sp, "u_cell_ink", hex_to_rgb(p["cell_ink"], DEFAULT_PARAMS["cell_ink"]))
        self._set(sp, "u_cell_t", self._cell_t)
        self._set(sp, "u_cell_style", float(cell_styles.index(p["cell_style"])))
        react = max(float(p["bg_react"]), 0.0)
        # routage (#198) : defilement et damier (composante basses, compte des kicks), scintillement (composante aigus) ; par defaut le fond
        bg_sc, bg_sp = line("bg_scroll", bg_au), line("bg_sparkle", bg_au)
        scroll_info = self._routes.info("bg_scroll") if "bg_scroll" in active else None
        scroll_src, scroll_dose = routing.route_of(p, "bg_scroll")
        kicks_on = (react > 0 and react_m > 0 and scroll_dose > 0.0                 # dosage 0 : le damier ne bascule plus aux kicks
                    and has_kick(scroll_info[0] if scroll_info and scroll_src != routing.INHERIT else src_bg))
        self._bg_scroll += dt * float(p["bg_speed"]) * (1.0 + react * float(bg_sc[0]) * 1.5) * (1.0 + _unit(p["breath_pulse"]) * 0.8 * (self._bp_swell - 0.5))      # derive du fond : respire avec la pulsation
        self._bg_flip_t += dt * float(p["bg_flip"])
        self._sto_flick += dt * react * float(bg_sp[1]) * 6.0     # aigus : renouvellements de rang par seconde et par point
        flips = self._bg_flip_t + (float(state.get("beats", 0)) if kicks_on else 0.0)
        self._set(sp, "u_bg_mode", 1.0 if p["bg_mode"] == "pattern" else 0.0)
        self._bg_clock += dt                       # horloge reelle: la palette "test" tourne a 30 images/s fixes
        self._set(sp, "u_bg_palette", {"duo": 1.0, "test": 2.0, "stochastique": 3.0, "labyrinthe": 4.0}.get(params_schema.bg_variant(p), 0.0))      # damier : son style choisit 0 / 1 / 2 (#460)
        self._set(sp, "u_sto", (float(p["bg_sto_size"]), float(p["bg_sto_regular"]), float(p["bg_sto_vary"]), float(p["bg_sto_density"])))
        self._set(sp, "u_sto2", ({"waves": 1.0, "gradient": 2.0}.get(p["bg_sto_field"], 0.0), float(p["bg_sto_invert"]),
                                 float(p["bg_sto_rainbow"]), self._sto_flick))
        self._set(sp, "u_sto_soft", float(p["bg_sto_soft"]))
        self._set(sp, "u_sto_tiles", (float(min(max(round(float(p["bg_sto_tile"])), stotex.TILES_MIN), stotex.TILES_MAX)), 1.0 if float(p["bg_sto_tile_stagger"]) >= 0.5 else 0.0))      # pavage (#455)
        self._set(sp, "u_sto_levels", {"2": 2.0, "3": 3.0}.get(p["bg_sto_levels"], 0.0))
        self._sto_texture(sp, p, t, dt, react, bg_au, state, since_down, width / max(float(height), 1.0))
        self._set(sp, "u_sto_border", (*hex_to_rgb(p["bg_sto_border_color"], DEFAULT_PARAMS["bg_sto_border_color"]), float(p["bg_sto_border"])))
        self._set(sp, "u_sto_au", (react * float(bg_sc[0]), react * float(bg_fl[2]),
                                   float(state.get("beats", 0)) if kicks_on else 0.0, 0.0))
        lab_au = (bg_sc[0], bg_sp[1], bg_fl[2], bg_fl[3])                # labyrinthe : derive = defilement, pulsation = flash (par defaut = bg_au)
        self._labyrinth(sp, p, dt, t, react, lab_au, state, kicks_on, (width, height), raw_dt)
        # Reactions du fond genere (#499) : force du curseur x source de la ligne ; `bg_react` les dose toutes. Contrast et Edge light ont leur propre source de depart, lue
        # directement (ni retard ni lissage) ; la snare de Contrast se tait quand la phase met le fond au repos, comme avant.
        snare = 0.0 if bg_auto and src_bg == "rien" else float(state.get("snare", 0.0))
        self._set(sp, "u_bg_hit", (react * max(float(p["bg_zoom"]), 0.0) * float(line("bg_zoom", bg_au)[2]), react * max(float(p["bg_contrast"]), 0.0) * float(line("bg_contrast", (0.0, 0.0, snare, NO_KICK))[2]),
                                   react * max(float(p["bg_edge"]), 0.0) * float(line("bg_edge", (0.0, 0.0, float(state.get("hat", 0.0)), NO_KICK))[2])))
        self._routes.prune(active)                                      # toutes les lignes de l'image sont calculees : oublier les autres
        self._set(sp, "u_bg_frame", float(int(self._bg_clock * 30.0)))
        self._set(sp, "u_bg_c1", hex_to_rgb(p["bg_color1"], DEFAULT_PARAMS["bg_color1"]))
        self._set(sp, "u_bg_c2", hex_to_rgb(p["bg_color2"], DEFAULT_PARAMS["bg_color2"]))
        self._set(sp, "u_bg_phase", (self._bg_scroll, flips))
        self._set(sp, "u_bg_tile", float(p["bg_tile"]))
        self._set(sp, "u_bg_checker", float(p["bg_checker"]))
        self._set(sp, "u_bg_react", react)
        self._set(sp, "u_bg_hue", float(p["bg_hue"]))
        self._set(sp, "u_bg_angle", float(p["bg_angle"]))
        if p["bg_mode"] == "pattern" and p["bg_palette"] == "stochastique":
            # Champ du stochastique (#229) : sa forme (taches, cellules, marbre...) une fois par image, au quart de la scene
            fp = self.sto_field_prog
            for name, value in (("u_res", (float(width), float(height))), ("u_phase", float(self._bg_scroll)),
                                ("u_angle", float(p["bg_angle"])), ("u_kick", float(state.get("beats", 0)) if kicks_on else 0.0),
                                ("u_field", sto_fields.index(p["bg_sto_field"]))):
                self._set(fp, name, value)
            self.sto_field_fbo.viewport = (0, 0, *self.sto_field_tex.size)
            self.sto_field_fbo.use()
            self.sto_field_vao.render(moderngl.TRIANGLE_STRIP)
        self._set(sp, "u_sto_ftex", 7)
        self._bind_scene_units()
        # Passe 1a: couche fond. 1b: couche logo seule (videe si pas de logo: le post-traitement
        # ne la lit alors pas, mais elle reste coherente).
        self._set(sp, "u_pass", 0.0)
        self.scene_fbo.viewport = (0, 0, *bg_size)
        self.scene_fbo.use()
        self.scene_vao.render(moderngl.TRIANGLE_STRIP)
        # (#380) Le contour lumineux relit le logo 24 fois par pixel : avec un logo cher a calculer (cellules, fonte, remplissage, vague de lettres) c'etait
        # 25 fois le meme calcul (+25 ms a 1080p dans Strange Candys). Dans ce cas le logo est rendu UNE fois dans `pre_tex`, et le contour ne fait que des
        # lectures de texture. Sans contour ou avec un logo simple : rien ne change (meme image, meme cout).
        heavy_logo = any(float(p[k]) >= 0.5 for k in ("cell_on", "melt_on", "text_fill_on", "text_ola_on"))
        pre = self.pre_pass_enabled and self.has_logo and glow_now > 0.001 and heavy_logo
        self.pre_pass_used = pre                       # sonde des tests
        if pre:
            self._set(sp, "u_use_pre", 0.0)
            self._set(sp, "u_pass", 2.0)
            self.pre_fbo.viewport = (0, 0, width, height)
            self.pre_fbo.use()
            self.scene_vao.render(moderngl.TRIANGLE_STRIP)
            self.pre_tex.use(8)
            self._set(sp, "u_logo_pre", 8)
            self._set(sp, "u_use_pre", 1.0)
        self.layer_fbo.viewport = (0, 0, width, height)
        self.layer_fbo.use()
        if self.has_logo:
            self._set(sp, "u_pass", 1.0)
            self.scene_vao.render(moderngl.TRIANGLE_STRIP)
            self._set(sp, "u_use_pre", 0.0)
        else:
            self.layer_fbo.clear(0.0, 0.0, 0.0, 0.0)
        # Les doodles du site passent par la MEME passe que le logo (fonte, cellules, contour, opacite), posee sur sa couche : ils
        # subissent ensuite ses effets par couche, le halo holographique, la trainee et la composition.
        self._set(sp, "u_fill_k", (0.0, 0.0, 0.0, 0.0))
        self._set(sp, "u_text_border", (0.0, 1.0, 1.0))
        self._set(sp, "u_ola", (0.0, 0.0, 1.0, 0.1))            # la vague ne touche que le texte : pas les doodles, qui reutilisent logo_at
        doodles_on = self._draw_doodles(self.layer_fbo, size, time.monotonic(), ov)
        (self.mode_tex or self.video_tex).use(0)
        self.logo_tex.use(1)
        self._set(sp, "u_logo_rect", rect)
        self._set(sp, "u_logo_on", 1.0 if self.has_logo else 0.0)
        self._set(sp, "u_logo_straight", 1.0 if self.logo_video is not None else 0.0)
        holo_on = float(p["holo_on"]) >= 0.5 and (self.has_logo or doodles_on)
        if holo_on:
            # Le halo holographique lit l'alpha de cette couche, flou a de nombreuses echelles (mipmaps
            # a la taille de l'ecran: la portee ne depend ni du PNG ni de la marge de sa texture); le
            # champ est calcule a basse resolution (holo.frag) puis lu par le post-traitement.
            self.layer_tex.build_mipmaps()
            self.layer_tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            # (#240) La distance au contour du sujet vient d'un jump flooding : graines (couche non vide) puis passes de pas decroissant
            # (core.holo.jfa_steps), a la resolution du champ ; holo.frag en tire v (anneaux = copies du contour, arrondis loin du sujet).
            hw, hh = self.holo_tex.size
            if p["holo_type"] == halo_types.LEGACY_VALUE:
                # Halo d'origine (#291) : l'ancien champ (mipmaps du logo, pas de jump flooding), memes uniforms qu'avant #240.
                lp = self.holo_legacy_prog
                self._set(lp, "u_logo", 0)
                self._set(lp, "u_res", (float(width), float(height)))
                self._set(lp, "u_holo_reach", max(float(p["holo_reach"]), 0.05))
                self._set(lp, "u_holo_lod0", math.log2(max(height, 1) / 720.0))
                self._set(lp, "u_holo_center", (float(rect[0]), float(1.0 - rect[1])))
                self.layer_tex.use(0)
                self.holo_fbo.viewport = (0, 0, hw, hh)
                self.holo_fbo.use()
                self.holo_legacy_vao.render(moderngl.TRIANGLE_STRIP)
                legacy_done = True
            else:
                legacy_done = False
            if not legacy_done:               # halo actuel : jump flooding (#240) puis champ holo.frag
                hp, jp = self.holo_prog, self.holo_jfa_prog
                aspect = width / max(height, 1)
                dmax = core_holo.halo_range(float(p["holo_reach"]), 2.0 * float(rect[2]) * aspect, 2.0 * float(rect[3]))     # taille du logo en hauteurs d'ecran
                self._set(jp, "u_logo", 0)
                self._set(jp, "u_state", 1)
                self._set(jp, "u_texel", (1.0 / hw, 1.0 / hh))
                self._set(jp, "u_aspect", aspect)
                self._set(jp, "u_seed_alpha", core_holo.SEED_ALPHA)
                self.layer_tex.use(0)
                for fbo in self.holo_jfa_fbo:
                    fbo.viewport = (0, 0, hw, hh)
                self.holo_jfa_fbo[0].use()
                self._set(jp, "u_init", 1)
                self.holo_jfa_vao.render(moderngl.TRIANGLE_STRIP)
                cur = 0
                self._set(jp, "u_init", 0)
                for step in core_holo.jfa_steps(hw, hh):
                    self.holo_jfa_tex[cur].use(1)
                    cur = 1 - cur
                    self.holo_jfa_fbo[cur].use()
                    self._set(jp, "u_step", float(step))
                    self.holo_jfa_vao.render(moderngl.TRIANGLE_STRIP)
                self._set(hp, "u_logo", 0)
                self._set(hp, "u_state", 1)
                self._set(hp, "u_res", (float(width), float(height)))
                self._set(hp, "u_holo_shape", (dmax, core_holo.CIRC_K * min(2.0 * float(rect[2]) * aspect, 2.0 * float(rect[3])) / 2.0, 1.0 if self.has_logo else 0.0, 0.0))
                self._set(hp, "u_holo_lod0", math.log2(max(height, 1) / 720.0))
                self._set(hp, "u_ola", self._ola_vec)                       # le halo suit le fondu des lettres de la vague (holo.frag)
                self._set(hp, "u_ola_x", (float(rect[0]), 2.0 * float(rect[2]), self._text_span[0], self._text_span[1]))
                wobble = float(p["holo_wobble"])
                self._set(hp, "u_holo_wobble", (min(wobble, core_holo.WOBBLE_MAX) if math.isfinite(wobble) and wobble > 0.0 else 0.0, self._holo_wt))      # irregularites (#256) ; pas de modulo : un saut serait visible, et float32 tient des heures (2500 apres 1 h a la vitesse 2)
                self._set(hp, "u_holo_center", (float(rect[0]), float(1.0 - rect[1])))
                self.holo_jfa_tex[cur].use(1)
                self.holo_fbo.viewport = (0, 0, hw, hh)
                self.holo_fbo.use()
                self.holo_vao.render(moderngl.TRIANGLE_STRIP)
        if not holo_on:
            # Sans mipmaps construites, le filtre a mipmaps rendrait la texture incomplete (noire).
            self.layer_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)

        # Foudre (mode du strobe) : les rubans de l'arbre dans une texture pleine resolution (#413), composee par post.frag.
        # Le strobe tourne dans les deux modes (limiteur, cerveau du strobe auto) ; en mode Foudre il ne rend pas d'eclair blanc : ses
        # eclairs acceptes, les kicks, le bouton maintenu, la montee, le Drop et la panique pilotent la machine de la foudre.
        strobe_v = self._strobe(p, state)
        bolt_on = False
        drops, clears = int(p["foudre_drop"]), int(p["foudre_clear"])
        if self._drop_seen is None:
            self._drop_seen, self._clear_seen = drops, clears
        if clears != self._clear_seen:                # la panique vide la foudre dans les deux modes (sinon l'arbre reapparaitrait au retour en mode Foudre)
            self.bolt.clear()
            self.mandala.clear()
        if lightning_on(p):
            # Lightning seul (ancien mode Foudre) : les eclairs acceptes du strobe, le bouton maintenu et le Drop le pilotent aussi ; avec le Strobe allume (#472) ils ne
            # pilotent que son flash, et Lightning ne suit que les kicks
            via = lightning_via_strobe(p)
            fired = self.strobe_fired - self._fired_seen if via else 0
            kicks = 0 if float(p["react_master"]) <= 0.001 else self._new_kicks + fired
            if via and drops != self._drop_seen:
                self.bolt.drop()
                self.mandala.drop()
            hold = via and float(p["strobe_on"]) >= 0.5 and p["strobe_mode"] == "manual"
            style = str(p["foudre_style"])
            self.bolt.configure(width / max(height, 1), float(p["foudre_reach"]))
            self.foudre_center = ((rect[0] - 0.5) * width / max(height, 1), 0.5 - rect[1]) if self.has_logo else (0.0, 0.0)
            self.bolt.roots = contour_roots(rect[0], rect[1], rect[2], rect[3], width / max(height, 1)) if style == "wrap" and self.has_logo else None      # Wrap : les racines partent du contour du logo
            ceil_ = phase_ceiling(phase_name, build)
            if style in ("mandala", "veins"):                        # Mandala (son arbre) et Veins (sa machine d'energie) : le graphe s'eteint seul
                self.mandala.configure(width / max(height, 1), float(p["foudre_reach"]))
                self.mandala.update(raw_dt, kicks, ceil_, hold, tempo, high)
                self.bolt.update(raw_dt, ceiling=0.0)
            else:
                self.bolt.update(raw_dt, kicks, ceil_, hold, tempo * fstyles.growth_k(style), high)
                self.mandala.update(raw_dt, ceiling=0.0)
            # Respiration (#399) : les nouveaux styles seulement ; Classic reste neutre (image pour image comme avant)
            self.breath = BREATH_NEUTRAL if fstyles.is_classic(style) else self.breather.update(raw_dt, bass, self.bar_pos, state.get("since_beat"), float(p["foudre_breath"]))
            bolt_on = self._draw_bolt(p, size, bass, high, t, self.mandala if style in ("mandala", "veins") else self.bolt)
        else:
            self.bolt.update(raw_dt, ceiling=0.0)     # hors mode Foudre : le reseau en cours s'eteint seul
            self.mandala.update(raw_dt, ceiling=0.0)
        self._fired_seen, self._drop_seen, self._clear_seen = self.strobe_fired, drops, clears

        # Passe 2 : post-traitement de chaque couche avec ses effets, logo par-dessus, vers la cible.
        fx_bg, fx_logo = layer_effects(p)
        dv = self._drop_values(p)
        if dv is not DROP_NEUTRAL:
            # Drop (issue #89) : la rafale force et pousse les quatre effets des deux couches, et leur fait voir un « kick » a l'instant du drop.
            mult = 1.0 + 1.5 * dv.boost
            fx_bg = [max(v, f) * mult for v, f in zip(fx_bg, dv.force)]
            fx_logo = [max(v, f) * mult for v, f in zip(fx_logo, dv.force)]
            au_bg_fx, au_logo_fx = self._drop_audio(au_bg_fx, dv), self._drop_audio(au_logo_fx, dv)
        if self.brain is not None:                                     # visualizer du cerveau (#192) : lit les valeurs deja calculees, ne change rien a l'image
            self._brain_publish(p, state, fx_bg, fx_logo, au_bg_fx, au_logo_fx, logo_fx, (beat_l, high_l, bass_l), src_bg, src_logo,
                                (bg_au, lg_au))
        # Decorreles, les ondes du logo partent de son centre (origine GL = bas gauche) et son glitch
        # tire d'autres bandes; lies, tout est identique au fond (comme un seul post-traitement).
        center = (0.5, 0.5) if linked else (rect[0], 1.0 - rect[1])
        pp = self.post_prog
        self._set(pp, "u_scene", 0)
        self._set(pp, "u_logo", 1)
        self._set(pp, "u_logo_on", 1.0 if self.has_logo else 0.0)
        self._set(pp, "u_layer_on", 1.0 if (self.has_logo or doodles_on) else 0.0)
        self._set(pp, "u_fx_bg", tuple(fx_bg))
        self._set(pp, "u_fx_logo", tuple(fx_logo))
        self._set(pp, "u_center_logo", (float(center[0]), float(center[1])))
        self._set(pp, "u_salt_logo", 0.0 if linked else 13.0)
        self._set(pp, "u_res", (float(width), float(height)))
        self._set(pp, "u_time", float(t))
        for name in ("bass", "mid", "high", "rms"):
            self._set(pp, f"u_{name}", float(state[name]))
        self._set(pp, "u_beat", float(beat))
        fin = {}
        for layer, vecs in (("bg", au_bg_fx), ("logo", au_logo_fx)):          # dernier moment (#498) : coup de l'ondulation, glitch a l'attaque
            fin[layer] = [kick_push(vecs[0]), vecs[1], self._glitch[layer].step(t, vecs[2]), vecs[3]]
        if tuple(au_bg_fx[2]) == tuple(au_logo_fx[2]):
            fin["logo"][2] = fin["bg"][2]                                      # meme son : memes bandes sur les deux couches
        for uname, vecs in (("u_au_bg", fin["bg"]), ("u_au_logo", fin["logo"])):        # un vecteur par effet : ondulation, onde de choc, glitch, aberration
            if uname in pp:
                pp[uname].write(np.array([[float(x) for x in v] for v in vecs], dtype="f4").tobytes())
        flash = max(0.0, 1.0 - (time.monotonic() - self.flash_t) / 0.55)
        self._set(pp, "u_flash", max(flash * flash, dv.flash))
        self._xfx_frame(pp, p, state, raw_dt, rect, bass)
        self._set(pp, "u_drop_uv", (float(dv.zoom), float(dv.shake[0]), float(dv.shake[1]), 0.0))
        self._set(pp, "u_drop_fx", (float(dv.slices), float(dv.invert), float(dv.seed), 0.0))
        self._set(pp, "u_drop_light", (float(dv.dark), float(dv.tint), float(dv.tint_hue), 0.0))
        self._set(pp, "u_strobe", strobe_v)
        self._set(pp, "u_strobe_dark", self._dark_threshold(p))
        self._set(pp, "u_foudre", _unit(p["foudre_amount"], 0.0, 1.5) if bolt_on else 0.0)
        self._set(pp, "u_foudre_tex", 7)
        self._set(pp, "u_foudre_new", 0.0 if fstyles.is_classic(str(p["foudre_style"])) else 1.0)      # styles de #399 : composes derriere le logo, avec lumiere et deformation du fond
        self._set(pp, "u_foudre_glow", float(self.breath.glow) * fstyles.glow_k(str(p["foudre_style"])))
        self._set(pp, "u_foudre_spill", float(p["foudre_spill"]))
        self._set(pp, "u_foudre_color", hex_to_rgb(str(p["foudre_color"])))
        self._set(pp, "u_hue", math.radians(hue_deg) + float(dv.hue))
        self._set(pp, "u_warmth", macros.signed(p, "macro_warmth"))
        self._set(pp, "u_dark", macros.value_of(p, "macro_darkness"))
        self._set(pp, "u_dark_beat", _unit(beat))
        self._set(pp, "u_bg_level", bg_level)
        # Composition : symetrie / kaleidoscope, pixelisation, deformation globale (UV) et trainee (image precedente)
        sf = self.sym_now                                            # type courant / suivant, fondu et segments (symetrie auto, segments sur les kicks)
        self._set(pp, "u_csym", float(sf.a))
        self._set(pp, "u_csym2", float(sf.b))
        self._set(pp, "u_cmix", float(sf.mix))
        self._set(pp, "u_cseg", float(max(2, min(24, int(sf.seg_a)))))
        self._set(pp, "u_cseg2", float(max(2, min(24, int(sf.seg_b)))))
        gx, gs = self.sym_glitch.axis, self.sym_glitch.side
        self._set(pp, "u_cgx", float(gx))
        self._set(pp, "u_cgs", float(gs))
        self._set(pp, "u_camount", _unit(p["comp_amount"]))
        self._set(pp, "u_clogo", 1.0 if float(p["comp_logo_free"]) >= 0.5 else 0.0)
        self._set(pp, "u_ccx", _unit(p["comp_cx"]))
        self._set(pp, "u_ccy", _unit(p["comp_cy"]))
        self._set(pp, "u_ctile", _unit(p["comp_tile"]))
        self._set(pp, "u_crot", self._comp_rot)
        self._set(pp, "u_cpix", _unit(p["comp_pix"]))
        self._set(pp, "u_cwarp", _unit(p["comp_warp"]))
        self._set(pp, "u_ctime", self._comp_t)
        trail = _unit(p["comp_trail"], 0.0, 0.97)
        self._set(pp, "u_trail", trail)
        self._set(pp, "u_prev", 3)
        self._set(pp, "u_nz_a", nz_vec["a"])
        self._set(pp, "u_nz_b", nz_vec["b"])
        self._set(pp, "u_nz_bg", nz_fx["bg"])                                 # source de Noise de chaque effet de la couche (#405) : 0 aucune, 1 A, 2 B
        self._set(pp, "u_nz_logo", nz_fx["logo"])
        self._set(pp, "u_since_beat", float(state["since_beat"]))
        self._set(pp, "u_holo", (1.0 + h_react * float(lg_beat) * 1.5) * ov if holo_on else 0.0)
        self._set(pp, "u_holo_light", float(p["holo_intensity"]) * ov)
        self._set(pp, "u_holo_type", float(halo_types.index(p["holo_type"])))              # type de halo (#353) et ses deux reglages
        self._set(pp, "u_holo_a", float(p["holo_a"]))
        self._set(pp, "u_holo_b", float(p["holo_b"]))
        self._set(pp, "u_holo_style", float(halo_types.style_index(p["holo_style"])) if halo_types.style_applies(p["holo_type"]) else 0.0)         # style de texture (#364) : holo = rien de change ; Oval n'en a pas
        self._set(pp, "u_holo_levels", float(halo_types.style_steps(p["holo_levels"])))
        self._set(pp, "u_holo_edge", float(p["holo_edge"]))
        self._set(pp, "u_holo_outline", float(p["holo_outline"]) * halo_types.STYLE_OUTLINE_MAX)
        self._set(pp, "u_holo_sat", halo_types.style_base_sat(p["holo_style"]) * float(p["holo_sat"]))
        self._set(pp, "u_holo_spread", float(p["holo_spread"]))
        self._set(pp, "u_holo_hue", float(p["holo_hue"]))
        self._set(pp, "u_holo_fill", float(p["holo_fill"]) if (halo_types.style_applies(p["holo_type"]) and p["holo_style"] != halo_types.STYLE_DEFAULT) else 0.0)         # aplat opaque (#368) : seulement hors Holo
        self._set(pp, "u_holo_reach", max(float(p["holo_reach"]), 0.05))
        self._set(pp, "u_holo_warp", float(p["holo_warp"]))
        self._set(pp, "u_holo_dust", float(p["holo_dust"]))
        self._set(pp, "u_holo_phase", self._holo_t)
        self._set(pp, "u_holo_tex", 2)
        self._set(pp, "u_holo_center", (float(rect[0]), float(1.0 - rect[1])))    # toujours le centre du logo
        asp_p = width / max(height, 1)
        self._set(pp, "u_holo_box", (float(rect[2]) * asp_p, float(rect[3])))      # demi-boite du sujet en hauteurs d'ecran : formes propres des types (#371)
        self._set(pp, "u_holo_range", core_holo.halo_range(float(p["holo_reach"]), 2.0 * float(rect[2]) * asp_p, 2.0 * float(rect[3])))
        self._set(pp, "u_hud", 1.0 if self.hud else 0.0)
        self._set(pp, "u_gpu_ratio", float(self.gpu_ratio))
        self._set(pp, "u_gpu_level", -1.0 if self.gpu_level is None else float(core_gpu.INDEX.get(self.gpu_level, -1)))
        self._set(pp, "u_fx_state", tuple(float(v) for v in fx_on))
        self.scene_tex.use(0)
        self.layer_tex.use(1)
        self.holo_tex.use(2)
        if bolt_on:
            self.foudre_tex.use(7)
        dest = target
        tlen = max(float(p["trans_time"]), 0.0)
        tracking = tlen > 0.001                                      # transition active : l'image finale passe par une texture (on garde la precedente)
        had_prev = self._prev_ok
        if trail > 0.001 or tracking or xfx_core.needs_prev(p):
            # Trainee : on ecrit l'image dans l'une de deux textures hors ecran (l'ecran est multi-echantillonne : on ne peut pas le lire
            # en texture), on lit l'autre (l'image d'avant), puis on recopie l'image finale sur la cible et on echange.
            read_i = 1 - self._fb_i
            if not self._prev_ok:
                self.fb_fbo[read_i].clear(0.0, 0.0, 0.0, 1.0)            # la trainee repart d'une image noire
                self._prev_ok = True
            if self._trans_pending:
                if tracking and had_prev:
                    self.ctx.copy_framebuffer(self.trans_fbo, self.fb_fbo[read_i])          # l'image finale d'avant, figee
                    self._trans_t0, self._trans_len = time.monotonic(), tlen
                    self._trans_kind = 1.0 if self._trans_pending == "zoom" else 0.0
                self._trans_pending = ""
            self.fb_tex[read_i].use(3)
            dest = self.fb_fbo[self._fb_i]
        else:
            self._prev_ok = False
            self._trans_pending = ""
            self.fb_tex[0].use(3)
        prog_ = (time.monotonic() - self._trans_t0) / max(self._trans_len, 0.05)
        self._set(pp, "u_trans", prog_ if (tracking and 0.0 <= prog_ < 1.0) else -1.0)
        self._set(pp, "u_trans_kind", self._trans_kind)
        self._set(pp, "u_trans_tex", 5)
        self.trans_tex.use(5)
        dest.viewport = (0, 0, width, height)
        dest.use()
        self.post_vao.render(moderngl.TRIANGLE_STRIP)
        if dest is not target:
            self.ctx.copy_framebuffer(target, dest)
            self._fb_i = 1 - self._fb_i
        self._draw_qr(target, size, p)


def hex_to_rgb(text: str, fallback: str = DEFAULT_PARAMS["logo_glow_color"]) -> tuple[float, float, float]:
    """'#rrggbb' -> (r, g, b) en 0..1 ; valeur invalide -> couleur de repli."""
    for candidate in (text, fallback):
        c = candidate.strip().lstrip("#")
        if len(c) == 6:
            try:
                return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
            except ValueError:
                pass
    return (0.37, 0.83, 0.78)


class PerfGuard:
    """Garde-fou de charge : previent quand le GPU ne tient plus l'image. Le budget est une image a 60 Hz au plus (un
    projecteur a 59 Hz ne demande pas plus, un ecran a 144 Hz ne rend pas le budget impossible). Moyenne lissee des temps
    GPU mesures ; alerte apres `HOLD_S` secondes au-dessus de `HIGH` x budget ET en retard (`late`, core/gpu_load.py : des images
    sont vraiment manquees a cause du GPU, #530), levee sous `LOW` x budget ou des que la cadence est retrouvee (hysterese :
    pas de message qui clignote). `update()` renvoie le texte a afficher, ou None quand tout va bien. Pure (testable)."""

    HIGH, LOW, HOLD_S, ALPHA = 0.90, 0.80, 2.0, 0.2
    # (cle de reglage, libelle, touche), du plus cher au moins cher (mesure : cellules > halo > fonte)
    COSTLY = (("cell_on", "cellules (V)"), ("holo_on", "halo (C)"), ("melt_on", "fonte (M)"), ("text_fill_on", "remplissage du texte"))

    def __init__(self, refresh_hz: float) -> None:
        self.budget_ms = 1000.0 / max(min(float(refresh_hz or 60.0), 60.0), 20.0)
        self.avg = 0.0
        self.over_since: float | None = None
        self.active = False

    def calm(self) -> None:
        """Le fond vient de changer de resolution (#523) : on laisse `HOLD_S` a la nouvelle charge avant de juger."""
        self.over_since, self.active = None, False

    def update(self, gpu_ms: float, now: float, params: dict, late: bool = True) -> str | None:
        self.avg = gpu_ms if self.avg == 0.0 else self.avg + self.ALPHA * (gpu_ms - self.avg)
        if late and self.avg > self.HIGH * self.budget_ms:
            if self.over_since is None:
                self.over_since = now
            if now - self.over_since >= self.HOLD_S:
                self.active = True
        else:
            self.over_since = None
            if not late or self.avg < self.LOW * self.budget_ms:
                self.active = False
        if not self.active:
            return None
        on = [label for key, label in self.COSTLY if float(params.get(key, 0.0)) >= 0.5]
        advice = ("coupe " + " ou ".join(on)) if on else "baisse la taille du rendu (--render-size)"
        return f"GPU trop charge: {self.avg:.0f} ms par image pour {self.budget_ms:.0f} ms disponibles - {advice}"
