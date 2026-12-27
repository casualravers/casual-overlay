"""Automations de reglages : courbes bouclees, moteur (une valeur = fonction pure du temps), liaison fond / logo des effets.

Stdlib seulement. Le moteur tourne dans le fil de rendu ; la GUI n'en est que l'editeur.
"""
from __future__ import annotations

import math
import random

from core import noise_drive, xfx
from core.automod import Envelope, apply_mod, clean_mod, clean_trigger, envelope_value
from core.barclock import cycle_phase, gate_since, gate_value
from core.controls import MASTER_AUTOMATION_KEYS, effective_tempo
from core.labels import label as ui_name


def coral(key: str) -> str:
    """Nom d'une courbe du Coral : `Coral: <nom du reglage en minuscules>` (noms de core/labels.py)."""
    return f"{ui_name('bg.coral')}: {ui_name(key).lower()}"

MIN_PERIOD_S = 0.3              # periode de courbe la plus courte (curseur « Vitesse » de l'editeur)
CYCLE_FALLBACK_MAX_S = 400.0    # plage du curseur Cycle sans duree par defaut connue (reglages d'audio2wave) : l'ancienne, 0,3 a 400 s


def cycle_range(default: float | None, saved: float | None = None) -> tuple[float, float]:
    """Plage (basse, haute) en secondes du curseur Cycle d'une automation (#476), echelle logarithmique : sa duree par defaut tombe a mi-course
    (milieu geometrique : haute = defaut^2 / basse). Une duree enregistree plus longue que la plage l'elargit (elle reste representable) ; sans duree
    par defaut exploitable, l'ancienne plage."""
    lo = MIN_PERIOD_S
    hi = float(default) ** 2 / lo if default is not None and float(default) > lo else CYCLE_FALLBACK_MAX_S
    if saved is not None and float(saved) > hi:
        hi = float(saved)
    return lo, hi


def cycle_to_pos(period: float, lo: float, hi: float) -> float:
    """Position 0..1000 du curseur Cycle pour une duree : 0 = la plus lente (haute), 1000 = la plus rapide (basse)."""
    p = min(max(float(period), lo), hi)
    return 1000.0 * math.log(hi / p) / math.log(hi / lo)


def pos_to_cycle(pos: float, lo: float, hi: float) -> float:
    """Duree en secondes d'une position 0..1000 du curseur Cycle (l'inverse de `cycle_to_pos`)."""
    return hi * (lo / hi) ** (min(max(float(pos), 0.0), 1000.0) / 1000.0)

# --- Automations de reglages ------------------------------------------------------------
# Meme principe que "Variation automatique" d'audio2wave (voir son CLAUDE.md): chaque reglage
# automatise suit sa PROPRE courbe (AUTOMATION_POINTS points de controle boucles, interpoles
# lineairement) a sa PROPRE vitesse, et la valeur est une fonction pure du temps. Le moteur
# tourne ici, dans le fil de rendu (precision a l'image, et ca marche aussi sans --gui) ;
# la GUI reprend l'editeur de courbes d'audio2wave et ne fait que lire/ecrire
# params["_automation"].
AUTOMATION_POINTS = 12       # meme valeur que AUTOMATE_CURVE_POINTS d'audio2wave (compatibilite des editeurs)

# cle de params -> (libelle, min, max, courbe, periode en s, active par defaut). Min/max = plage
# de la courbe = TOUTE la plage du curseur de la GUI : le bas de l'editeur = 0 % du curseur, le haut = 100 %.
# Periodes volontairement premieres entre elles (pas de multiple commun) pour que
# l'ensemble ne se repete jamais a l'identique. Actives par defaut: ce qui donne de la vie sans
# rien deplacer (teinte, angle, carreaux, intensites d'effets); position, taille et opacite du
# logo sont proposees mais coupees (une marque ne doit pas se promener sans qu'on l'ait voulu).
AUTOMATION_SPECS: dict[str, tuple] = {
    "bg_hue":           (ui_name("fx.hue"), 0.0, 1.0, "sinus", 79, True),
    "bg_angle":         ("Gradient angle", 0.0, 360.0, "sinus", 53, True),
    "bg_speed":         ("Speed", 0.0, 4.0, "sinus", 37, True),
    "bg_tile":          ("Tile size", 20.0, 300.0, "sinus", 29, True),
    "bg_checker":       ("Checker contrast", 0.0, 1.0, "sinus", 23, True),
    "bg_flip":          ("Checker rate", 0.0, 8.0, "triangle", 47, True),
    # Palette labyrinthe : ni taille par defaut (recopie de l'etat), ni symetrie (brutal).
    "bg_rd_shape":      (coral("coral.shape"), 0.0, 1.0, "sinus", 73, True),
    "bg_rd_offset":     (coral("coral.layer_offset"), 0.0, 0.05, "sinus", 89, True),
    "bg_rd_mix":        (coral("coral.variety"), 0.0, 1.0, "triangle", 97, True),
    "bg_rd_layers":     (coral("coral.layer_thickness"), 0.0, 1.0, "sinus", 101, True),
    "bg_rd_free":       (coral("coral.freedom"), 0.0, 1.0, "sinus", 103, True),
    "bg_rd_void":       (coral("coral.void"), 0.0, 1.0, "sinus", 107, True),
    # Masque d'expansion (#178) : coupes par defaut (un masque qui bouge tout seul change l'image : a activer expres)
    "bg_rd_mask_size":  (coral("coral.mask_size"), 0.1, 0.9, "sinus", 131, False),
    "bg_rd_mask_angle": (coral("coral.mask_angle"), 0.0, 360.0, "sinus", 137, False),
    "bg_rd_mask_soft":  (coral("coral.mask_softness"), 0.0, 1.0, "sinus", 139, False),
    "bg_rd_mask_drift": (coral("coral.mask_drift"), 0.0, 2.0, "sinus", 149, False),
    # Densite variable (#160) : coupees par defaut
    "bg_rd_dens_amount": (coral("coral.density_amount"), 0.0, 1.0, "sinus", 151, False),
    "bg_rd_dens_reach": (coral("coral.density_reach"), 0.1, 1.0, "sinus", 157, False),
    # Redessin continu (#532) : coupes par defaut
    "bg_rd_redraw_rate": (coral("coral.redraw_rate"), 0.25, 2.0, "sinus", 163, False),
    "bg_rd_redraw_angle": (coral("coral.redraw_angle"), 0.0, 360.0, "sinus", 167, False),
    "bg_rd_scale":      (coral("coral.pattern_size"), 0.3, 2.0, "sinus", 127, False),     # coupee par defaut : chaque changement de taille floute un peu le motif
    # Palette stochastique (#338) : tous les curseurs numeriques, COUPES par defaut (rien ne bouge tout seul ; le front ne tourne pas sans qu'on l'ait voulu)
    "bg_sto_size":      (ui_name("auto.nf_size"), 3.0, 60.0, "sinus", 163, False),
    "bg_sto_regular":   (ui_name("auto.nf_regular"), 0.0, 1.0, "sinus", 167, False),
    "bg_sto_vary":      (ui_name("auto.nf_vary"), 0.0, 1.0, "sinus", 173, False),
    "bg_sto_density":   (ui_name("auto.nf_density"), 0.0, 1.0, "sinus", 179, False),
    "bg_sto_soft":      (ui_name("auto.nf_soft"), 0.0, 1.0, "sinus", 181, False),
    "bg_sto_rainbow":   (ui_name("auto.nf_rainbow"), 0.0, 1.0, "sinus", 191, False),
    "bg_sto_border":    (ui_name("auto.nf_border"), 0.0, 12.0, "sinus", 193, False),
    "bg_sto_tex_scale": (ui_name("auto.nf_tex_scale"), 0.3, 3.0, "sinus", 197, False),
    "bg_sto_tex_contrast": (ui_name("auto.nf_tex_contrast"), 0.0, 1.0, "sinus", 199, False),
    "bg_sto_front_angle": (ui_name("auto.nf_front_angle"), 0.0, 360.0, "sinus", 211, False),
    "bg_sto_front_curve": (ui_name("auto.nf_front_curve"), 0.0, 1.0, "sinus", 223, False),
    "bg_sto_front_rough": (ui_name("auto.nf_front_rough"), 0.0, 1.0, "sinus", 227, False),
    "bg_sto_erase_angle": (ui_name("auto.nf_erase_angle"), 0.0, 360.0, "sinus", 631, False),         # vague d'effacement (#456)
    "bg_sto_erase_curve": (ui_name("auto.nf_erase_curve"), 0.0, 1.0, "sinus", 641, False),
    "bg_sto_erase_rough": (ui_name("auto.nf_erase_rough"), 0.0, 1.0, "sinus", 643, False),
    "bg_sto_erase_speed": (ui_name("auto.nf_erase_speed"), 0.3, 3.0, "sinus", 647, False),
    "bg_sto_erase_width": (ui_name("auto.nf_erase_width"), 0.02, 0.5, "sinus", 653, False),
    "logo_x":           ("Position X", 0.0, 1.0, "sinus", 43, False),
    "logo_y":           ("Position Y", 0.0, 1.0, "sinus", 31, False),
    "logo_scale":       ("Size (image)", 0.05, 0.95, "sinus", 13, False),
    "text_scale":       ("Text size", 0.03, 0.6, "sinus", 13, False),
    "logo_opacity":     ("Opacity", 0.0, 1.0, "sinus", 19, False),
    "logo_pulse":       (ui_name("fx.pulse"), 0.0, 0.5, "sinus", 21, True),
    "logo_glow":        ("Glow", 0.0, 3.0, "sinus", 11, True),
    "logo_glow_radius": ("Glow radius", 0.0, 3.0, "sinus", 17, True),
    # Halo holographique (#247) : coupes par defaut (un look existant ne bouge pas tout seul)
    "holo_intensity":   ("Halo: intensity", 0.0, 3.0, "sinus", 109, False),
    "holo_reach":       ("Halo: reach", 0.3, 3.0, "sinus", 113, False),
    "holo_warp":        ("Halo: warp", 0.0, 3.0, "sinus", 131, False),
    "holo_dust":        ("Halo: dust", 0.0, 3.0, "sinus", 137, False),
    "holo_speed":       ("Halo: speed", 0.0, 0.5, "sinus", 139, False),
    "holo_wobble":      ("Halo: irregularity", 0.0, 3.0, "sinus", 149, False),            # (#256, plage 0..3 depuis #263)
    "holo_wobble_speed": ("Halo: irregularity speed", 0.0, 2.0, "sinus", 151, False),
    "fx_int0":          ("Wobble intensity", 0.0, 2.0, "sinus", 19, True),
    "fx_int1":          ("Ripple intensity", 0.0, 2.0, "sinus", 41, True),
    "fx_int2":          ("Chroma intensity", 0.0, 2.0, "sinus", 7, True),
    "fx_int3":          ("Glitch intensity", 0.0, 2.0, "aleatoire", 61, True),
    "fx_int4":          ("Logo intensity", 0.0, 2.0, "sinus", 59, True),
    # Effets de la couche logo (utiles seulement quand fx_link = 0). Periodes differentes de celles
    # du fond: les deux couches ne respirent pas en phase.
    "fxl_int0":         ("Logo: wobble intensity", 0.0, 2.0, "sinus", 67, True),
    "fxl_int1":         ("Logo: ripple intensity", 0.0, 2.0, "sinus", 31, True),
    "fxl_int2":         ("Logo: chroma intensity", 0.0, 2.0, "sinus", 71, True),
    "fxl_int3":         ("Logo: glitch intensity", 0.0, 2.0, "aleatoire", 83, True),
    # Tous les curseurs continus de rendu et de mix restants (#377) : COUPES par defaut (rien ne bouge tout seul), plage = toute la plage du curseur. Les masters : en bas de la table (#378).
    "noise_amount": ("Noise A: amount", 0.0, 1.0, "sinus", 229, False),
    "hue_cycle": (ui_name("fx.hue_cycle"), -90.0, 90.0, "sinus", 233, False),
    "hue_spectrum": (ui_name("fx.audio_hue"), 0.0, 1.0, "sinus", 239, False),
    "hue_beat_step": ("Hue beat: step", 0.0, 360.0, "sinus", 241, False),
    "hue_beat_a": (ui_name("fx.hue_a"), 0.0, 360.0, "sinus", 251, False),
    "hue_beat_b": (ui_name("fx.hue_b"), 0.0, 360.0, "sinus", 257, False),
    "breath_overlay": (ui_name("fx.breath_overlay"), 0.0, 1.0, "sinus", 263, False),
    "breath_bg": (ui_name("fx.breath_bg"), 0.0, 1.0, "sinus", 269, False),
    "breath_pulse": ("Breath: pulse", 0.0, 1.0, "sinus", 271, False),
    "comp_amount": ("Composition: amount", 0.0, 1.0, "sinus", 277, False),
    "comp_tile": ("Composition: tile size", 0.0, 1.0, "sinus", 293, False),
    "comp_rot": ("Composition: rotation", -90.0, 90.0, "sinus", 307, False),
    "comp_pix": ("Composition: pixelate", 0.0, 1.0, "sinus", 311, False),
    "comp_trail": ("Composition: trails", 0.0, 0.97, "sinus", 313, False),
    "comp_warp": ("Composition: warp", 0.0, 1.0, "sinus", 317, False),
    "foudre_amount": ("Lightning: intensity", 0.0, 1.5, "sinus", 331, False),
    "foudre_reach": ("Lightning: reach", 0.4, 1.5, "sinus", 337, False),
    "foudre_psy": ("Lightning: psychedelic", 0.0, 1.0, "sinus", 599, False),
    "foudre_breath": ("Lightning: breath", 0.0, 2.0, "sinus", 601, False),
    "foudre_spill": ("Lightning: spill", 0.0, 1.0, "sinus", 607, False),
    "drop_amount": ("Drop: intensity", 0.0, 1.5, "sinus", 347, False),
    "text_border": ("Text: border", 0.0, 8.0, "sinus", 349, False),
    "text_ola_fade": ("Letter wave: letter fade", 0.1, 1.5, "sinus", 353, False),
    "text_fill_stagger": ("Letter fill: start gap", 0.0, 8.0, "sinus", 359, False),
    "text_fill_scale": ("Letter fill: fineness", 0.5, 2.0, "sinus", 367, False),
    "text_fill_contrast": ("Letter fill: contrast", 0.0, 1.0, "sinus", 373, False),
    "text_front_edge": ("Letter fill: front line", 0.0, 30.0, "sinus", 379, False),
    "text_front_glint": ("Letter fill: glint", 0.0, 1.0, "sinus", 383, False),
    "text_fill_edge": ("Letter fill: edge", 1.0, 8.0, "sinus", 389, False),
    "logo_jitter": ("Logo: jitter", 0.0, 0.03, "sinus", 397, False),
    "holo_react": ("Holo halo: audio reaction", 0.0, 2.0, "sinus", 401, False),
    "holo_a": ("Holo halo: option A", 0.0, 1.0, "sinus", 409, False),
    "holo_b": ("Holo halo: option B", 0.0, 1.0, "sinus", 419, False),
    "holo_levels": ("Holo halo: levels", 2.0, 8.0, "sinus", 421, False),
    "holo_edge": ("Holo halo: edge", 0.0, 1.0, "sinus", 431, False),
    "holo_outline": ("Holo halo: outline", 0.0, 1.0, "sinus", 433, False),
    "holo_sat": ("Holo halo: saturation", 0.0, 2.0, "sinus", 439, False),
    "holo_spread": ("Holo halo: spread", 0.0, 1.0, "sinus", 443, False),
    "holo_fill": ("Holo halo: opacity", 0.0, 1.0, "sinus", 449, False),
    "holo_hue": ("Holo halo: hue", 0.0, 1.0, "sinus", 457, False),
    "melt_depth": ("Acid melt: depth", 0.0, 1.0, "sinus", 461, False),
    "melt_scale": ("Acid melt: grain", 0.3, 4.0, "sinus", 463, False),
    "melt_edge": ("Acid melt: edge", 0.0, 2.0, "sinus", 467, False),
    "melt_react": ("Acid melt: audio reaction", 0.0, 2.0, "sinus", 479, False),
    "cell_amount": ("Cells: amount", 0.0, 1.0, "sinus", 487, False),
    "cell_scale": ("Cells: size", 0.3, 3.0, "sinus", 491, False),
    "cell_fusion": ("Cells: radius", 0.2, 1.2, "sinus", 499, False),
    "cell_speed": ("Cells: speed", 0.0, 2.0, "sinus", 503, False),
    "cell_flat": ("Cells: flatness", 0.0, 1.0, "sinus", 509, False),
    "cell_react": ("Cells: audio reaction", 0.0, 2.0, "sinus", 521, False),
    "bg_react": ("Background: audio reaction", 0.0, 2.0, "sinus", 523, False),
    "bg_zoom": ("Background: zoom", 0.0, 2.0, "sinus", 1049, False),
    "bg_contrast": ("Background: contrast", 0.0, 2.0, "sinus", 1051, False),
    "bg_edge": ("Coral: edge light", 0.0, 2.0, "sinus", 1061, False),
    "bg_rd_speed": (coral("coral.pattern_speed"), 0.25, 16.0, "sinus", 541, False),
    "bg_rd_smooth": (coral("coral.smoothness"), 0.0, 1.0, "sinus", 557, False),
    "bg_rd_spawn": (coral("coral.spawns"), 0.0, 1.0, "sinus", 563, False),
    # Les cinq masters (#378) : COUPES par defaut, plage = toute la plage du curseur. Ils se reglent dans la fenetre « Master automations » (bouton « Auto... » de l'onglet Masters).
    "react_master": ("Master: Reac", 0.0, 2.0, "sinus", 569, False),
    "overlay_master": ("Master: Overlay", 0.0, 1.0, "sinus", 571, False),
    "bg_master": ("Master: Background", 0.0, 1.0, "sinus", 577, False),
    "hue_master": ("Master: Hue", 0.0, 360.0, "sinus", 587, False),
    "fx_master": ("Master: Effects", 0.0, 2.0, "sinus", 593, False),
    "macro_energy": ("Macro: Energy", 0.0, 1.0, "sinus", 599, False),
    "macro_chaos": ("Macro: Chaos", 0.0, 1.0, "sinus", 601, False),
    "macro_warmth": ("Macro: Warmth", 0.0, 1.0, "sinus", 607, False),
    "macro_symmetry": ("Macro: Symmetry", 0.0, 1.0, "sinus", 613, False),
    "macro_tightness": ("Macro: Tightness", 0.0, 1.0, "sinus", 617, False),
    "macro_darkness": ("Macro: Darkness", 0.0, 1.0, "sinus", 619, False),
}

# Anciennes plages des courbes (avant la version 2, quand une courbe ne couvrait qu'une partie du curseur). Elles servent a deux choses :
#  * les courbes PAR DEFAUT restent dans ces plages (zones ou le motif reste vivant : rien ne change pour qui ne touche a rien) ;
#  * une courbe sauvee avant la version 2 (presets, scenes, sets, reglages) est convertie a la lecture, a l'identique (memes valeurs).
DEFAULT_RANGES: dict[str, tuple[float, float]] = {
    "bg_hue": (0.0, 0.5), "bg_angle": (20.0, 160.0), "bg_speed": (0.4, 1.8), "bg_tile": (50.0, 150.0), "bg_checker": (0.06, 0.32),
    "bg_flip": (0.5, 3.5), "bg_rd_shape": (0.3, 0.9), "bg_rd_offset": (0.004, 0.030), "bg_rd_mix": (0.2, 0.9), "bg_rd_layers": (0.1, 0.8),
    "bg_rd_free": (0.2, 0.8), "bg_rd_void": (0.15, 0.6), "bg_rd_scale": (0.6, 1.6),
    "bg_rd_mask_size": (0.3, 0.7), "bg_rd_mask_angle": (0.0, 360.0), "bg_rd_mask_soft": (0.1, 0.8), "bg_rd_mask_drift": (0.1, 1.2), "bg_rd_dens_amount": (0.3, 0.9), "bg_rd_dens_reach": (0.2, 0.8),
    "bg_rd_redraw_rate": (0.5, 1.5), "bg_rd_redraw_angle": (0.0, 360.0),
    "bg_sto_size": (6.0, 20.0), "bg_sto_regular": (0.3, 1.0), "bg_sto_vary": (0.0, 0.8), "bg_sto_density": (0.3, 0.7), "bg_sto_soft": (0.0, 0.8), "bg_sto_rainbow": (0.0, 1.0),
    "bg_sto_border": (0.0, 6.0), "bg_sto_tex_scale": (0.6, 2.0), "bg_sto_tex_contrast": (0.3, 0.9), "bg_sto_front_angle": (0.0, 360.0),
    "bg_sto_front_curve": (0.2, 0.9), "bg_sto_front_rough": (0.2, 0.9), "bg_sto_erase_angle": (0.0, 360.0), "bg_sto_erase_curve": (0.2, 0.9),
    "bg_sto_erase_rough": (0.2, 0.9), "bg_sto_erase_speed": (0.6, 2.5), "bg_sto_erase_width": (0.05, 0.4), "logo_x": (0.35, 0.65), "logo_y": (0.42, 0.58),
    "logo_scale": (0.30, 0.42), "text_scale": (0.12, 0.20), "logo_opacity": (0.6, 1.0), "logo_pulse": (0.05, 0.30), "logo_glow": (0.4, 1.5),
    "logo_glow_radius": (0.6, 1.6), "fx_int0": (0.4, 1.2), "fx_int1": (0.4, 1.3), "fx_int2": (0.3, 1.2), "fx_int3": (0.15, 1.0),
    "holo_intensity": (0.5, 1.8), "holo_reach": (0.8, 1.8), "holo_warp": (0.4, 1.6), "holo_dust": (0.4, 1.6), "holo_speed": (0.05, 0.4),
    "holo_wobble": (0.1, 0.7), "holo_wobble_speed": (0.3, 1.5),
    "fx_int4": (0.6, 1.2), "fxl_int0": (0.4, 1.2), "fxl_int1": (0.4, 1.3), "fxl_int2": (0.3, 1.2), "fxl_int3": (0.15, 1.0),
    "noise_amount": (0.35, 0.85), "hue_cycle": (-45.0, 45.0), "hue_spectrum": (0.0, 0.5), "hue_beat_step": (0.0, 180.0),
    "hue_beat_a": (0.0, 180.0), "hue_beat_b": (90.0, 270.0), "breath_overlay": (0.0, 0.5), "breath_bg": (0.0, 0.5),
    "breath_pulse": (0.0, 0.5), "comp_amount": (0.5, 1.0),
    "comp_tile": (0.05, 0.55), "comp_rot": (-45.0, 45.0), "comp_pix": (0.0, 0.5), "comp_trail": (0.0, 0.485),
    "comp_warp": (0.0, 0.5), "foudre_amount": (0.325, 1.075), "foudre_reach": (0.725, 1.275), "foudre_psy": (0.2, 0.9), "foudre_breath": (0.5, 1.5), "foudre_spill": (0.2, 0.9), "drop_amount": (0.625, 1.375),
    "text_border": (0.0, 4.0), "text_ola_fade": (0.65, 1.35), "text_fill_stagger": (1.0, 5.0), "text_fill_scale": (0.625, 1.375),
    "text_fill_contrast": (0.5, 1.0), "text_front_edge": (0.0, 15.0), "text_front_glint": (0.25, 0.75), "text_fill_edge": (1.25, 4.75),
    "logo_jitter": (0.0, 0.015), "holo_react": (0.0, 1.0), "holo_a": (0.25, 0.75), "holo_b": (0.25, 0.75),
    "holo_levels": (2.5, 5.5), "holo_edge": (0.5, 1.0), "holo_outline": (0.25, 0.75), "holo_sat": (0.5, 1.5),
    "holo_spread": (0.5, 1.0), "holo_fill": (0.0, 0.5), "holo_hue": (0.0, 0.5), "melt_depth": (0.5, 1.0),
    "melt_scale": (0.3, 2.15), "melt_edge": (0.5, 1.5), "melt_react": (0.0, 1.0), "cell_amount": (0.4, 0.9),
    "cell_scale": (0.325, 1.675), "cell_fusion": (0.7, 1.2), "cell_speed": (0.0, 1.0), "cell_flat": (0.5, 1.0),
    "cell_react": (0.0, 1.0), "bg_react": (0.5, 1.5), "bg_zoom": (0.5, 1.5), "bg_contrast": (0.5, 1.5), "bg_edge": (0.0, 1.0), "bg_rd_speed": (0.25, 4.125), 
    "bg_rd_smooth": (0.25, 0.75), "bg_rd_spawn": (0.5, 1.0), 
    "react_master": (0.5, 1.5), "overlay_master": (0.5, 1.0), "bg_master": (0.5, 1.0), "hue_master": (0.0, 180.0), "fx_master": (0.5, 1.5),
    "macro_energy": (0.3, 0.8), "macro_chaos": (0.0, 0.5), "macro_warmth": (0.2, 0.8), "macro_symmetry": (0.0, 0.7), "macro_tightness": (0.4, 0.9), "macro_darkness": (0.0, 0.6),
}
# Reglages numeriques bornes qui n'ont PAS d'automation, avec la raison (#377). Un test (`check_automation_couverture`) impose que chaque reglage numerique borne soit
# ici ou dans AUTOMATION_SPECS : un nouveau reglage ne peut pas etre oublie. Les masters : #378 (cinq sur six, dans une fenetre a part).
NON_AUTOMATABLE: dict[str, str] = {}
for _key in ("bg_rd_drift", "bg_rd_dens_drift"):
    NON_AUTOMATABLE[_key] = "derive du motif ou de la densite : c'est deja un mouvement continu (decision du labyrinthe, #160 / #178)"
for _key in ("fx_on", "fx_link", "fxl_on", "scene_auto_folder", "auto_phase", "one_auto", "cycle_accent", "comp_auto", "comp_seg_kick", "comp_logo_free", "build_auto", "strobe_on", "strobe_auto", "sync_lead_auto", "remote_on", "doodle_on", "bpm_auto", "drop_auto", "holo_on", "melt_on", "cell_on", "bg_rd_instant", "auto_master", "hue_beat_on", "sched_on", "qr_on", "spout_on", "rec_clips", "brain_on", "brain_detached", "brain_topmost", "brain_causes", "gpu_cap", "bg_sto_erase", "bg_sto_tile_stagger",):
    NON_AUTOMATABLE[_key] = "interrupteur ou case a cocher (0 / 1) : une courbe ne ferait que battre"
for _key in ("fx_int", "fxl_int",):
    NON_AUTOMATABLE[_key] = "liste d'un reglage par effet : chaque effet a deja sa courbe (fx_int0..4, fxl_int0..3)"
for _key in ("comp_sym", "comp_seg", "comp_auto_bars", "strobe_div", "strobe_hits", "text_bars", "text_idx", "melt_beats", "breath_beats", "bg_rd_dens_count", "bg_rd_branches", "bg_rd_mask_count", "bg_sto_tile", "drop_fx", "foudre_drop", "drop_clear", "foudre_clear",):
    NON_AUTOMATABLE[_key] = "entier (type, nombre de pas, de segments ou de foyers) : une courbe continue n'a pas de sens"
for _key in ("breath_period", "melt_period", "comp_fade", "build_time", "trans_time", "text_ola_dur", "text_ola_every", "text_fill_dur", "text_fill_every", "bg_sto_tex_every",):
    NON_AUTOMATABLE[_key] = "duree ou cadence : une courbe dessus la ferait sauter en plein cycle"
NON_AUTOMATABLE["master"] = "intensite globale du clavier (+ / -) : une courbe se battrait avec les touches (hors perimetre de #378)"
NON_AUTOMATABLE["tempo"] = "tempo : une courbe dessus changerait la vitesse de toutes les courbes, y compris la sienne, et se battrait avec Tempo auto et le tap tempo (#378)"
for _key in ("comp_cx", "comp_cy"):
    NON_AUTOMATABLE[_key] = "centre de la rosace : plus de curseur dans l'interface (#328), le moteur le lit toujours (0,5 par defaut)"
NON_AUTOMATABLE["panic_n"] = "compteur d'evenement de la panique : etat du moment, pas un reglage"
for _key in ("strobe_enabled", "lightning_enabled"):
    NON_AUTOMATABLE[_key] = "interrupteur de salle du Strobe ou de Lightning (#472) : une courbe les allumerait et les couperait seule, en pleine soiree"
for _key in ("sens_bg", "sens_logo", "lag_bg", "lag_logo", "smooth_bg", "smooth_logo", "sensitivity", "calm_react", "hit_sensitivity", "sync_lead_ms", "sync_lead_est",):
    NON_AUTOMATABLE[_key] = "calibration audio, latence et synchro : un decalage en direct deregle le son"
for _key in ("strobe_dark", "strobe_max_hz", "strobe_max_s",):
    NON_AUTOMATABLE[_key] = "securite du strobe : le limiteur reste maitre"
for _key in ("phase_tempo", "phase_react", "phase_fx", "phase_overlay", "phase_bg", "phase_hue", "phase_breath", "macro_tempo",):
    NON_AUTOMATABLE[_key] = "phases du morceau : deja pilotees par la phase detectee"
for _key in ("build", "text_fade",):
    NON_AUTOMATABLE[_key] = "etat du moment, ecrit par un bouton ou par le moteur"
for _key in ("master_w", "library_w", "live_extra_w", "rec_fps", "rec_delay_ms", "qr_size",):
    NON_AUTOMATABLE[_key] = "reglage de fenetre, de materiel ou d'enregistrement"
for _key in ("rg_bg_wobble", "rg_bg_ripple", "rg_bg_glitch", "rg_bg_chroma", "rg_bg_flash", "rg_bg_scroll", "rg_bg_sparkle", "rg_bg_zoom", "rg_bg_contrast", "rg_bg_edge", "rg_lg_wobble", "rg_lg_ripple", "rg_lg_glitch", "rg_lg_chroma", "rg_lg_pulse", "rg_lg_jitter", "rg_lg_glow", "rg_lg_holo", "rg_lg_holo_intensity", "rg_lg_holo_reach", "rg_lg_holo_warp", "rg_lg_holo_dust", "rg_lg_holo_speed", "rg_lg_holo_wobble", "rg_lg_melt", "rg_lg_cells", "rg_breath", "rg_hue",):
    NON_AUTOMATABLE[_key] = "dosage de routage : il se regle dans la table de routage, hors perimetre des automations"
del _key
# Cases a cocher de rendu automatisables (#398) : une courbe les allume (>= 50 %) et les eteint, le moteur n'ecrit jamais que 0.0 ou 1.0. Hors effets (leur
# case a deja un curseur d'intensite), hors halo / fonte / cellules (leur curseur de profondeur les coupe), hors securite et materiel.
SWITCH_KEYS = ("text_ola_on", "text_fill_on", "text_fill_clear", "bg_sto_invert", "bg_sto_tex_sync", "bg_rd_bud", "bg_rd_mask_invert")
SWITCH_LABELS = {"text_ola_on": "Letter wave", "text_fill_on": "Letter fill", "text_fill_clear": "Transparent letters", "bg_sto_invert": "Invert (noise field)",
                 "bg_sto_tex_sync": "Sync wave to bar", "bg_rd_bud": "Only against pattern", "bg_rd_mask_invert": "Invert mask"}
for _key, _period in zip(SWITCH_KEYS, (9, 13, 11, 17, 15, 19, 21)):       # secondes : un cycle de quelques secondes (en mesures, la fenetre courbe prend le relais) ; pas de periode premiere ici, une case n'est qu'un 0 / 1
    AUTOMATION_SPECS[_key] = (SWITCH_LABELS[_key], 0.0, 1.0, "carre", _period, False)      # creneau par defaut, coupee
    DEFAULT_RANGES[_key] = (0.0, 1.0)
del _key, _period
# Effets complementaires (#429 a #432) : un curseur continu = une courbe (coupee par defaut) ; interrupteurs, entiers et durees = exclus avec leur raison (core/xfx.py)
AUTOMATION_SPECS.update(xfx.automation_specs())
DEFAULT_RANGES.update(xfx.default_ranges())
NON_AUTOMATABLE.update(xfx.non_automatable())
AUTOMATION_SPECS.update(noise_drive.automation_specs())                  # Noise A et B (#518)
DEFAULT_RANGES.update(noise_drive.default_ranges())
NON_AUTOMATABLE.update({noise_drive.key(_s, "seed"): "graine du hasard : une courbe changerait tout le tirage a chaque pas" for _s in noise_drive.SOURCES})
CURVE_VERSION = 2            # marque « v » de chaque entree : 2 = points sur toute la plage du curseur ; absente = ancienne plage (a convertir)


def rescale_points(points, src: tuple[float, float], dst: tuple[float, float]) -> list[float]:
    """Points 0..1 exprimes sur la plage `src` -> les memes valeurs exprimees sur `dst` (bornes a 0..1)."""
    (a, b), (c, d) = src, dst
    span = (d - c) or 1.0
    return [min(max((a + (b - a) * float(p) - c) / span, 0.0), 1.0) for p in points]


def legacy_to_full(key: str, points) -> list[float]:
    """Points d'une courbe d'avant la version 2 (plage `DEFAULT_RANGES`) -> points sur toute la plage du curseur."""
    spec = AUTOMATION_SPECS[key]
    return rescale_points(points, DEFAULT_RANGES.get(key, (spec[1], spec[2])), (spec[1], spec[2]))

FX_EFFECTS = 4               # wobble, ripple, chroma, glitch: les effets qui se deforment par couche


def curve_points(name: str, n: int = AUTOMATION_POINTS, seed: int = 7) -> list[float]:
    """Courbe de depart (valeurs 0..1, bouclee): memes formes que les presets d'audio2wave."""
    if name == "triangle":
        return [2 * (i / n) if i / n <= 0.5 else 2 * (1 - i / n) for i in range(n)]
    if name == "carre":
        return [1.0 if i / n < 0.5 else 0.0 for i in range(n)]
    if name == "dents":
        return [i / n for i in range(n)]
    if name == "aleatoire":
        rng = random.Random(seed)
        return [rng.random() for _ in range(n)]
    return [0.5 + 0.5 * math.sin(2 * math.pi * i / n) for i in range(n)]


POINTS_MIN, POINTS_MAX = 2, 128      # nombre de points d'une courbe (#349) : 12 par defaut, jusqu'a 128 pour suivre la grille des temps
GESTURES = ("sec", "bars", "gate", "evt")   # gestes de la fenetre courbe : Free loop (secondes), Bars loop (mesures), Phrase hit (creneau de fin de phrase), On event (enveloppe jouee a chaque evenement)


def resample_points(points, n: int) -> list[float]:
    """Courbe bouclee re-echantillonnee sur `n` points (borne a POINTS_MIN..POINTS_MAX) : la valeur a la phase i / n est interpolee entre les deux
    points voisins du cycle (le dernier rejoint le premier). Passer de 12 a 24 points puis revenir a 12 rend la courbe d'origine."""
    n = min(max(int(n), POINTS_MIN), POINTS_MAX)
    src = [float(p) for p in points]
    m = len(src)
    if n == m:
        return src
    out = []
    for i in range(n):
        pos = i * m / n
        i0 = int(pos) % m
        frac = pos - int(pos)
        out.append(min(max(src[i0] + (src[(i0 + 1) % m] - src[i0]) * frac, 0.0), 1.0))
    return out


def gesture_of(entry: dict) -> str:
    """Geste d'une entree d'automation, deduit de ses champs (jamais stocke) : un creneau = "gate", sinon l'unite en mesures = "bars", sinon "sec"."""
    if entry.get("gate"):
        return "gate"
    if entry.get("trigger"):
        return "evt"
    return "bars" if entry.get("unit") == "bars" else "sec"


AUTO_STATUS_KEYS = ("auto_clock", "auto_phase", "auto_audio")      # publications du moteur lues par les fenetres de courbe (`Session.status`)


def clear_status(status: dict) -> None:
    """Retire les publications d'automation d'une session : a l'arret de la projection, les fenetres de courbe n'affichent plus un curseur fige."""
    for key in AUTO_STATUS_KEYS:
        status.pop(key, None)


_DEFAULTS: dict = {}         # courbes par defaut, calculees une fois (#264 : elles etaient refaites a chaque scene, preset ou memoire valides)


def default_automation() -> dict:
    """Etat initial {cle: {"enabled", "points", "period", "v"}}: celui de AUTOMATION_SPECS ; la forme de depart tient dans
    l'ancienne plage (`DEFAULT_RANGES`), exprimee sur toute la plage du curseur. Copie privee a chaque appel."""
    if len(_DEFAULTS) != len(AUTOMATION_SPECS):
        _DEFAULTS.update({key: {"enabled": bool(spec[5]), "points": legacy_to_full(key, curve_points(spec[3], seed=i)), "period": float(spec[4]),
                                "v": CURVE_VERSION}
                          for i, (key, spec) in enumerate(AUTOMATION_SPECS.items())})
    return {key: dict(entry, points=entry["points"][:]) for key, entry in _DEFAULTS.items()}


def merge_automation(saved) -> dict:
    """Etat sauve valide, complete par les valeurs par defaut (cle absente ou entree invalide). Une courbe sans la marque
    `v` = `CURVE_VERSION` (sauvee avant la version 2) est convertie de son ancienne plage a toute la plage du curseur :
    elle donne exactement les memes valeurs. Toute entree rendue porte la marque (jamais deux conversions)."""
    merged = default_automation()
    if isinstance(saved, dict):
        for key, entry in saved.items():
            if key not in merged or not isinstance(entry, dict):
                continue
            points = entry.get("points")
            if isinstance(points, list) and POINTS_MIN <= len(points) <= POINTS_MAX \
                    and all(isinstance(v, (int, float)) for v in points):
                clean = [min(max(float(v), 0.0), 1.0) for v in points]
                merged[key]["points"] = clean if entry.get("v") == CURVE_VERSION else legacy_to_full(key, clean)
            if isinstance(entry.get("period"), (int, float)) and entry["period"] > 0:
                merged[key]["period"] = float(entry["period"])
            if "enabled" in entry:
                merged[key]["enabled"] = bool(entry["enabled"])
            merge_fields(merged[key], entry)
    return merged


RIPPLE_KEYS = ("fx_int1", "fxl_int1")       # intensites de l'onde de choc (fond, logo) : un creneau dessus la declenche au front (#337)
GATE_PHRASES = (2, 4, 8, 16)               # creneau de fin de phrase (#266) : longueur de la phrase en mesures (2 mesures : #428)
GATE_LASTS = (0.25, 0.5, 1.0, 2.0, 4.0)     # ... et partie haute : le dernier temps (0,25 mesure), les 2 derniers temps (0,5 mesure, #428) ou les 1 / 2 / 4 dernieres mesures


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def clean_gate(raw) -> dict | None:
    """Creneau de fin de phrase valide, ou None : `phrase` (2 / 4 / 8 / 16 mesures), `last` (partie haute, < phrase) et, facultatifs, `low` / `high` (niveaux 0..1, #396). Un niveau
    invalide ou egal a son defaut (low 0, high 1) est omis : une ancienne entree est relue et reecrite a l'identique."""
    if not isinstance(raw, dict):
        return None
    phrase, last = _num(raw.get("phrase")), _num(raw.get("last"))
    if phrase not in GATE_PHRASES or last not in GATE_LASTS or last >= phrase:
        return None
    out = {"phrase": int(phrase), "last": last}
    for name, default in (("low", 0.0), ("high", 1.0)):
        level = _num(raw.get(name))
        if level is not None:
            level = min(max(level, 0.0), 1.0)
            if level != default:
                out[name] = level
    return out


def _merge_bars(out: dict, entry: dict) -> None:
    """Champs facultatifs du mode « mesures » (#266) : `unit` ("s" par defaut, "bars"), `bars` (0,25 a 32), `offset` (temps, 0 a < 4), `gate`
    ({"phrase", "last"}). Un champ absent ou invalide est ignore : l'entree reste en secondes, comme avant."""
    if entry.get("unit") in ("s", "bars"):
        out["unit"] = entry["unit"]
    bars = _num(entry.get("bars"))
    if bars is not None and 0.25 <= bars <= 32.0:
        out["bars"] = bars
    offset = _num(entry.get("offset"))
    if offset is not None and 0.0 <= offset < 4.0:
        out["offset"] = offset
    gate = clean_gate(entry.get("gate"))
    if gate is not None:
        out["gate"] = gate
        out["unit"] = "bars"                              # un creneau n'existe qu'en mesures : le moteur ne le joue pas autrement (JSON ecrit a la main sans `unit`)


def merge_fields(out: dict, entry: dict) -> None:
    """Champs facultatifs d'une entree (hors points / periode / enabled) : mesures et creneau (#266), modulation audio `mod` et declencheur `trigger` (#349).
    Invalide ou absent = ignore. Un creneau et un declencheur ensemble : le creneau gagne (un declencheur n'existe pas en mesures)."""
    _merge_bars(out, entry)
    mod = clean_mod(entry.get("mod"))
    if mod is not None:
        out["mod"] = mod
    trigger = clean_trigger(entry.get("trigger"))
    if trigger is not None and "gate" not in out:
        out["trigger"] = trigger


def _list_key(key: str):
    """'fx_int2' -> ('fx_int', 2), 'fxl_int0' -> ('fxl_int', 0), sinon None (reglage scalaire)."""
    for prefix in ("fx_int", "fxl_int"):
        if key.startswith(prefix) and key[len(prefix):].isdigit():
            return prefix, int(key[len(prefix):])
    return None


def get_param(params: dict, key: str):
    lk = _list_key(key)
    return params[lk[0]][lk[1]] if lk else params[key]


def set_param(params: dict, key: str, value: float) -> None:
    lk = _list_key(key)
    if lk:
        params[lk[0]][lk[1]] = value
    else:
        params[key] = value


def set_fx_link(params: dict, linked: bool) -> None:
    """Lie ou delie les effets du logo et du fond. En deliant, les reglages du logo partent de ceux du
    fond (rien ne saute a l'ecran)."""
    if not linked and float(params["fx_link"]) >= 0.5:
        for i in range(FX_EFFECTS):
            params["fxl_on"][i] = params["fx_on"][i]
            params["fxl_int"][i] = params["fx_int"][i]
    params["fx_link"] = 1.0 if linked else 0.0


def _write(params: dict, key: str, spec: tuple, fraction: float) -> None:
    """Ecrit la valeur de la courbe (`fraction` 0..1 de la plage). Une case a cocher (`SWITCH_KEYS`, #398) ne prend que 0.0 ou 1.0 : coche des 50 %."""
    if key in SWITCH_KEYS:
        set_param(params, key, 1.0 if fraction >= 0.5 else 0.0)
    else:
        set_param(params, key, spec[1] + (spec[2] - spec[1]) * fraction)


class AutomationEngine:
    """Applique les automations a `params` (fil de rendu, une fois par image). Une automation
    repart du debut de sa courbe chaque fois qu'elle est (re)activee ; `auto_master` = 0 fige
    toutes les valeurs la ou elles sont (sans toucher aux interrupteurs individuels)."""

    def __init__(self):
        self._start: dict[str, float] = {}
        self._last: float | None = None
        self._clock = 0.0                  # temps des courbes : avance au rythme du tempo (params["tempo"])
        self.gate_since: dict[str, float] = {}      # #337 : secondes depuis le front du creneau, par automation de l'onde de choc a creneau (fx_int1, fxl_int1)
        self.phase: dict[str, float] = {}           # #349 : ou en est chaque automation allumee dans son tour (0..1) ; en creneau, dans sa phrase : curseur de lecture de la fenetre courbe
        self._env: dict[str, Envelope] = {}         # #349 : l'enveloppe en cours de chaque automation « On event »

    def step(self, params: dict, now: float, clock=None, levels=None, events=None) -> None:
        """`clock` (facultatif, voir core/barclock.py : `b` position musicale en temps, `bpm`) : les automations en mesures (`unit == "bars"`) n'en dependent
        que de lui ; sans horloge (tests, anciens appels) elles restent en secondes. Le chemin en secondes n'est pas modifie.
        `levels` (`{source: niveau 0..1}`) : la modulation audio `mod` des automations ; `events` (`{evenement: compteur}`) : les declencheurs `trigger` du geste
        « On event ». Sans eux (tests, anciens appels) : ni modulation, ni declenchement (une enveloppe reste au repos, sur son dernier point)."""
        self.gate_since = {}
        self.phase = {}
        gap = 0.0 if self._last is None else max(now - self._last, 0.0)
        self._last = now
        real_now = now                      # les enveloppes « On event » durent des secondes REELLES, quel que soit le tempo
        self._clock += gap * effective_tempo(params)
        now = self._clock
        data = params.get("_automation")
        if not isinstance(data, dict):
            return
        if float(params.get("auto_master", 1.0)) < 0.5:
            self._start.clear()            # a la reprise, chaque courbe repart de son debut
            self._env.clear()
            return
        for key, entry in data.items():
            spec = AUTOMATION_SPECS.get(key)
            if spec is None or not entry.get("enabled"):
                self._start.pop(key, None)
                self._env.pop(key, None)
                continue
            points = entry["points"]
            n = len(points)
            start = self._start.setdefault(key, now)
            trigger = None if entry.get("gate") else clean_trigger(entry.get("trigger"))
            if trigger is None:
                self._env.pop(key, None)                    # hors On event, l'enveloppe oublie ses compteurs : au retour, les kicks manques ne partent pas d'un coup
            if trigger is not None:                         # On event : l'enveloppe dessinee joue UNE fois a chaque evenement, puis la valeur reste au dernier point
                env = self._env.setdefault(key, Envelope())
                frac = None if events is None else env.update(int(events.get(trigger["src"], 0)), real_now, trigger["length"], trigger["retrigger"])
                if frac is not None:
                    self.phase[key] = frac
                v = envelope_value(points, frac) if frac is not None else float(points[-1])
                _write(params, key, spec, self._modulate(v, entry, levels))
                continue
            if clock is not None and entry.get("unit") == "bars":
                gate = entry.get("gate")
                bars = float(gate["phrase"]) if gate else float(entry.get("bars", 4.0))
                phase = cycle_phase(clock.b, bars, float(entry.get("offset", 0.0)), getattr(clock, "bpm", None))
                self.phase[key] = phase
                if gate:
                    _write(params, key, spec, gate_value(phase, bars, float(gate["last"]), float(gate.get("low", 0.0)), float(gate.get("high", 1.0))))
                    if key in RIPPLE_KEYS:                # onde de choc programmee (#337) : elle part au front du creneau, une seule fois
                        self.gate_since[key] = gate_since(clock.b, bars, float(gate["last"]), float(entry.get("offset", 0.0)), getattr(clock, "bpm", None) or 120.0)
                    continue
                pos = phase * n
            else:
                pos = ((now - start) / max(MIN_PERIOD_S, float(entry["period"])) % 1.0) * n
                self.phase[key] = pos / n
            i0 = int(pos) % n
            frac = pos - int(pos)
            v = points[i0] + (points[(i0 + 1) % n] - points[i0]) * frac
            _write(params, key, spec, self._modulate(v, entry, levels))

    @staticmethod
    def _modulate(v: float, entry: dict, levels) -> float:
        """Modulation audio `mod` de l'entree (#349) : la courbe donne la forme, le niveau de la source l'anime. Sans `levels`, sans `mod`, ou en creneau (un
        creneau reste net) : `v` tel quel, bit pour bit."""
        mod = None if levels is None or entry.get("gate") else clean_mod(entry.get("mod"))
        if mod is None:
            return v
        return apply_mod(v, float(levels.get(mod["src"], 0.0)), mod["mode"], mod["depth"])
