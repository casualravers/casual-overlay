"""Onglet « Extra FX » : les onze effets complementaires (#429 chroma, #430 ripple, #431 glitch, #432 wobble ; table et machines dans `core/xfx.py`).

Tout l'onglet est derive de la table `xfx.EFFECTS` : une case par effet (coupee par defaut), puis ses reglages (curseurs ou choix). Les reglages d'un effet coupe sont
grises (un cadre par effet, voir `Gates` dans `gl_gui`). Les noms sont en anglais, les infobulles en francais (#269).
"""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

from core import xfx

CHOICE_TEXT = {"invert": "Invert", "poster": "Poster", "center": "Center", "logo": "Logo", "kick": "Kick", "high": "Highs", "random": "Random",
               "freeze": "Freeze", "echo": "Echo"}


def install(c):
    """Construit l'onglet dans `c.tab` ; rend `blocks` : identifiant d'effet -> (variable de la case, cadre de ses reglages) pour griser un effet coupe."""
    from gl_gui import Zone                                  # import tardif : gl_gui importe ce module
    params, Tooltip, bind_param = c.params, c.Tooltip, c.bind_param
    tab, zone = c.tab, c.zone
    blocks: dict = {}
    c.param_slider(zone, "Audio reaction", xfx.REACT_KEY, 0.0, 1.0, 0.05, xfx.REACT_TIP)
    for family in xfx.FAMILIES:
        c.add_section_title(zone, xfx.FAMILY_TITLE[family])
        for effect in xfx.by_family(family):
            var = tk.IntVar(value=int(float(params[effect.on_key]) >= 0.5))
            bind_param(effect.on_key, var, float)
            check = tk.Checkbutton(tab, text=effect.title, variable=var)
            check.grid(row=zone.next_row(), column=0, columnspan=3, sticky="w", padx=c.ROW_PADX, pady=c.ROW_PADY)
            Tooltip(check, effect.tip)
            box = tk.Frame(tab)
            box.grid(row=zone.next_row(), column=0, columnspan=3, sticky="we")
            bz = Zone(box)
            for k in effect.knobs:
                if k.kind == "choice":
                    c.param_radio(bz, k.label, k.key, tuple((CHOICE_TEXT.get(v, v.capitalize()), v) for v in k.choices), k.tip)
                else:
                    c.param_slider(bz, k.label, k.key, float(k.lo), float(k.hi), float(k.step), k.tip)
            blocks[effect.ident] = (var, box)
    return SimpleNamespace(blocks=blocks)
