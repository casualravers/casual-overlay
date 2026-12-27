"""Regles de securite du Mode VJ : ne pas enchainer une scene que le GPU ne tiendrait pas.

Python pur (stdlib seulement). Le garde-fou `PerfGuard` (engine/render.py) previent quand le GPU ne tient plus l'image mais ne fait rien ;
ici, quand le VJ s'apprete a poser la scene suivante, on estime son cout a partir des effets qu'elle allume et, si l'image risque de
ne plus tenir dans le budget, on coupe les effets les plus chers de cette scene (le reste de la scene est intact) avant de la poser.
"""
from __future__ import annotations

# Cout approximatif de chaque effet couteux, en ms par image a 1080p sur le poste de reference (voir CLAUDE.md, « Mesures » : cellules
# +6,7 ms, halo +3,3 ms, fonte ~1,5 ms), du plus cher au moins cher : c'est l'ordre dans lequel on les coupe.
EFFECT_COST_MS = (("cell_on", "cellules", 6.7), ("holo_on", "halo", 3.3), ("melt_on", "fonte", 1.5), ("text_fill_on", "remplissage du texte", 0.5))
# Remplissage des lettres (#199) : tuile precalculee rejouee par une vague, quelques lectures de texture par pixel du texte ; mesure a 1080p +0,2 ms (0,5 par prudence). La preparation de la tuile (une fois, ~4 s) n'est pas comptee.
# Surcout du fond genere en palette stochastique, en ms a 1080p. Depuis #229 la forme du champ est precalculee une fois par image (quart de la
# scene) : tous les champs coutent pareil, la boucle des 9 points voisins domine. Mesure a 1280 x 720 (meme session, par rapport au duo) :
# +1,5 a +2,2 ms selon le champ (taches : +2,9 avant #229), x 2,25 pour 1080p -> 4,5. Le fond n'est jamais coupe : il compte seulement dans l'estimation.
# Surcout du halo selon son type (#353), en ms a 1080p, en plus de EFFECT_COST_MS["holo_on"] (qui est celui de Contour). Mesure sur AMD Radeon Graphics (integre), rendu
# 1920 x 1080, 60 images, meilleur de 3 : sans halo 3,19 ms ; Contour +3,70, Oval +3,80, Sonar +3,85 (comme Contour), Neon +4,80, Rays +4,28 (12 lectures de la couche
# logo), Echo +5,83 (jusqu'a 8 lectures), Prism +4,45 (6 lectures). Ecarts arrondis a 0,1 ms au-dessus de Contour ; precision de la mesure : environ 0,3 ms.
# #363 : memes conditions (1080p, 60 images, meilleur de 3, bruit d'environ 0,4 ms retire) : Sparks +0,6, Arcs +2,9 (boucle sur les filaments), Aurora +1,2, Halftone +0,5, Holo grid +0,5,
# Corona +0,8, Smoke +1,1, Glitch +0,9 ; Arcs est le plus cher des quinze types.
# #371 : formes propres, remesure (1080p, meilleur de 3) : Rays +0,5, Sparks +1,6 (boucle de particules, limitee aux deux cotes de la boite), Arcs +2,1, Aurora +1,0, Halftone +0,6, Holo grid +0,4, Corona +0,7, Smoke +0,5, Glitch +0,4.
HALO_TYPE_EXTRA_MS = {"neon": 1.1, "rays": 0.5, "echo": 2.1, "prism": 0.8, "sparks": 1.6, "arcs": 2.2, "aurora": 1.0, "halftone": 0.6, "holo_grid": 0.4, "corona": 0.7, "smoke": 0.5, "glitch": 0.4}
# Style de texture du halo (#364) : surcout de Cartoon / Pastel, le meme pour tous les types sauf Oval (mesure 1080p, cinq types : +0,3 a +0,7 ms, au-dessus du bruit de ~0,4 ms).
HALO_STYLE_EXTRA_MS = 0.4
# Effets complementaires (#429 a #432, core/xfx.py), en ms a 1080p. Mesure sur AMD Radeon Graphics (integre), 1920 x 1080, 90 images avec un kick toutes les 8 images, meilleur de 3, le
# rendu sans effet mesure juste avant ET juste apres chacun (la derive du GPU, ~0,5 ms, est ainsi retiree) : chaque effet seul +0,4 a +1,0 ms, les onze ensemble +2,6 ms (ils partagent la
# meme passe : le cout fixe d'un effet actif est partage). Valeurs arrondies vers le haut par prudence.
XFX_COST_MS = {"rchroma_on": 0.8, "rgbtrail_on": 0.8, "kinv_on": 0.6, "shock_on": 0.9, "drops_on": 1.1, "slice_on": 0.6, "vhs_on": 0.8, "stutter_on": 0.7, "jelly_on": 0.6, "twist_on": 1.1, "shear_on": 0.7}
# Style de la foudre (#399, remesure #413), en ms a 1080p, quand le strobe est en mode Foudre. Depuis #413 la texture de la foudre est en pleine resolution (avant : demi-resolution) :
# tous les styles coutent plus cher, Classic aussi. Mesure sur AMD Radeon Graphics (integre), 1920 x 1080, 60 images avec un kick toutes les 10 images, meilleur de 3 (bruit d'environ 1,5 ms
# d'une serie a l'autre) : sans foudre 5,4 ms ; Classic +4,3 ; Bloom +6,4 ; Mandala +6,9 a +8,5 ; Veins +7,6 (deux couches de traits fins) ; Wrap +7,5 a +8,3. L'ancien Classic (+3,1) servait de
# base non comptee : les valeurs sont les surcouts au-dessus de lui, arrondis vers le haut par prudence.
FOUDRE_STYLE_EXTRA_MS = {"classic": 1.2, "bloom": 3.5, "mandala": 4.6, "veins": 4.5, "wrap": 5.2}
BG_STO_COST_MS = {v: 4.5 for v in ("noise", "organic", "cells", "network", "veins", "marble", "waves", "gradient")}
# Bordure de groupe des points (bg_sto_border > 0) : 12 echantillons autour de chaque pixel proche d'un bord. Mesure a 1080p (AMD, par rapport a
# sans bordure) : +1,4 ms a 2 px, +2,8 ms a 4 px, +5,2 ms a 12 px -> 1,0 + 0,35 ms par pixel d'epaisseur.
BG_STO_BORDER_BASE_MS, BG_STO_BORDER_PER_PX_MS = 1.0, 0.35
# Palette labyrinthe (reaction-diffusion) : mesure +0,6 ms a 1280 x 720 (simulation a grille fixe, quasi independante de la taille,
# + trois lectures par pixel) ; 1,0 ms a 1080p par prudence.
BG_RD_COST_MS = 1.0
# Zones de formes et zones vides du labyrinthe (bg_rd_mix ou bg_rd_void > 0) : une passe de carte (F, K) par image a la taille de la grille, independante du rendu.
# Mesure sur Intel UHD 605 (GPU faible), 10 pas par image : +0,3 ms (zones), +1,6 ms (rotation a 8 branches) ; 1,5 ms par prudence.
BG_RD_ZONE_COST_MS = 1.5
REF_PIXELS = 1920 * 1080
HIGH = 0.90                                    # part du budget d'une image qu'on accepte de remplir (comme PerfGuard.HIGH)
BG_KEYS = ("bg_mode", "bg_palette", "bg_sto_field", "bg_sto_border", "bg_rd_mix", "bg_rd_void", "bg_rd_mask", "bg_rd_dens", "bg_rd_redraw")


def _scale(render_size: tuple[int, int] | None) -> float:
    if render_size and render_size[0] > 0 and render_size[1] > 0:
        return (render_size[0] * render_size[1]) / REF_PIXELS
    return 1.0


def effects_cost(values: dict, render_size: tuple[int, int] | None = None) -> float:
    """Cout estime (ms par image) des effets couteux allumes dans `values` (reglages 0 / 1), a la taille de rendu donnee."""
    total = sum(ms for key, _label, ms in EFFECT_COST_MS if float(values.get(key, 0.0) or 0.0) >= 0.5)
    if float(values.get("holo_on", 0.0) or 0.0) >= 0.5:
        total += HALO_TYPE_EXTRA_MS.get(values.get("holo_type"), 0.0)
        if values.get("holo_style", "holo") != "holo" and values.get("holo_type") != "oval":
            total += HALO_STYLE_EXTRA_MS
    if float(values.get("lightning_enabled", 0.0) or 0.0) >= 0.5:               # Lightning allume, seul ou avec le Strobe (#472)
        total += FOUDRE_STYLE_EXTRA_MS.get(values.get("foudre_style"), 0.0)
    total += min(sum(ms for key, ms in XFX_COST_MS.items() if float(values.get(key, 0.0) or 0.0) >= 0.5), 2.6)      # effets complementaires : jamais plus que les onze ensemble
    return total * _scale(render_size)


def background_cost(values: dict, render_size: tuple[int, int] | None = None, bg_scale: float = 1.0) -> float:
    """Surcout estime (ms par image) du fond de `values` : seuls les fonds generes stochastique et labyrinthe en ont un notable.
    `bg_scale` : resolution du fond (#523), le cout du stochastique suit son carre."""
    if values.get("bg_mode") != "pattern":
        return 0.0
    if values.get("bg_palette") == "labyrinthe":
        zoned = (float(values.get("bg_rd_mix", 0.0) or 0.0) > 0.0 or float(values.get("bg_rd_void", 0.0) or 0.0) > 0.0
                 or values.get("bg_rd_mask", "none") != "none"              # le masque d'expansion (#178) et la densite variable (#160) passent par la meme carte
                 or values.get("bg_rd_dens", "none") != "none"
                 or values.get("bg_rd_redraw", "none") != "none")           # redessin continu (#532) : la meme carte
        zones = BG_RD_ZONE_COST_MS if zoned else 0.0
        from core import reaction                      # une grille fine coute plus : 0,4 de fixe (lectures du rendu) + 0,6 x la charge de la simulation
        speed = float(values.get("bg_rd_speed", 1.0) or 1.0)      # vitesse du motif (#319, seul reglage depuis #339) : les pas suivent la vitesse
        load = reaction.step_load(float(values.get("bg_rd_scale", 1.0) or 1.0), reaction.plan(values.get("bg_rd_dens", "none") != "none"), half=values.get("bg_rd_sym", "none") == "none", speed=speed)      # sans symetrie : etat en demi-precision (#225)
        from core import plant                         # colonisation instantanee (#321) : une passe de plus par image a la taille de la grille (independante du rendu)
        planting = plant.PLANT_COST_MS if float(values.get("bg_rd_instant", 0.0) or 0.0) > 0.0 else 0.0
        return BG_RD_COST_MS * _scale(render_size) * (0.4 + 0.6 * load) + zones + planting      # `bg_scale` sans effet : la simulation a sa propre taille (mesure : -1 %)
    if values.get("bg_palette") != "stochastique":
        return 0.0
    border = max(0.0, min(float(values.get("bg_sto_border", 0.0) or 0.0), 12.0))
    extra = BG_STO_BORDER_BASE_MS + BG_STO_BORDER_PER_PX_MS * border if border > 0.0 else 0.0
    return (BG_STO_COST_MS.get(values.get("bg_sto_field", "noise"), BG_STO_COST_MS["noise"]) + extra) * _scale(render_size) * bg_scale * bg_scale


def cap_values(values: dict, current: dict, gpu_ms: float, budget_ms: float, render_size: tuple[int, int] | None = None,
               bg_scale: float = 1.0, next_bg_scale: float = 1.0) -> tuple[dict, list[str]]:
    """Allege `values` (reglages que la scene suivante va poser) si, ajoutes a la charge du moment, ils depasseraient le budget.

    `current` = reglages du moment, `gpu_ms` = cout reel de la scene en cours (`gpu_load.cost`, #530 ; 0 = pas de mesure : rien n'est change),
    `budget_ms` = temps disponible par image. Rend (valeurs eventuellement allegees, libelles des effets coupes). Pure : `values` n'est
    pas modifie. Un effet (ou un fond stochastique) deja present dans le look du moment n'est pas compte deux fois (la mesure l'inclut).
    `bg_scale` : resolution du fond pendant la mesure ; `next_bg_scale` : la plus basse que la scene pourra prendre (#523 : le fond baisse avant qu'un effet soit coupe)."""
    if gpu_ms <= 0 or budget_ms <= 0:
        return values, []
    nxt = {k: values.get(k, current.get(k, 0.0)) for k, _l, _m in EFFECT_COST_MS}
    nxt.update({k: values.get(k, current.get(k)) for k in BG_KEYS})
    predicted = (gpu_ms - effects_cost(current, render_size) - background_cost(current, render_size, bg_scale)
                 + effects_cost(nxt, render_size) + background_cost(nxt, render_size, next_bg_scale))
    out = dict(values)
    dropped: list[str] = []
    for key, label, _ms in EFFECT_COST_MS:
        if predicted <= HIGH * budget_ms:
            break
        if float(out.get(key, current.get(key, 0.0)) or 0.0) >= 0.5:
            predicted -= effects_cost({key: 1.0}, render_size)
            out[key] = 0.0
            dropped.append(label)
    return (out, dropped) if dropped else (values, [])
