"""Onglets d'effets : effets du fond et de la couche logo, halo holographique, fonte acide, cellules, noise.

Extrait de `gl_gui.build_window` : le code a ete coupe tel quel (memes noms, meme indentation). Les noms dont il a besoin
arrivent par le contexte `c` (`install(c)`), ceux que le reste de la fenetre utilise sont rendus par `install`.
"""
from __future__ import annotations

import audio2wave_gl as gl
import tkinter as tk
from pathlib import Path

from core import audio_layers, cell_styles, halo_types, melt_styles
from core import routing as rt
from core.labels import label as ui_name


ICON_ROOT = Path(__file__).resolve().parent.parent      # racine du depot ou du dossier portable (asset/ y est copie)
HALO_MENU_PX = 168                                       # largeur fixe de la liste « Type » avec vignettes (pixels)
HALO_MENU_CHARS = 12                                     # sans vignettes (caracteres)
MELT_STYLE_CHARS = 8                                      # liste « Style » de la fonte : « Glitch » (largeur fixe, rien ne se decale)
CELL_STYLE_CHARS = 15                                     # liste « Style » des cellules : « Stained glass » (largeur fixe, rien ne se decale)
HALO_STYLE_CHARS = 12                                    # liste « Style » (largeur fixe : changer de style ne decale rien)


def _halo_icon(w, value: str):
    """Vignette d'un type de halo (PhotoImage gardee par la racine Tk), ou None si le fichier manque ou est illisible."""
    try:
        import skin
        from PIL import Image
        return skin.photo(w, Image.open(ICON_ROOT / halo_types.ICON_DIR / f"{value}.png").convert("RGB"))
    except Exception:          # noqa: BLE001 : dossier absent, Pillow absent, fichier abime -> texte seul
        return None


def install(c):
    """Installe ce bloc dans la fenetre construite par `gl_gui.build_window` ; `c` donne les noms de la fenetre dont il depend."""
    from gl_gui import Zone, _safe          # import tardif : gl_gui importe ce module
    ROW_PADX = c.ROW_PADX
    ROW_PADY = c.ROW_PADY
    SECTION_GAP = c.SECTION_GAP
    Tooltip = c.Tooltip
    a2w = c.a2w
    add_auto = c.add_auto
    add_separator = c.add_separator
    import theme as T      # couleurs de repere fond / logo (#343)
    add_slider = c.add_slider
    bind_param = c.bind_param
    color_row = c.color_row
    compact_scale = c.compact_scale
    param_slider = c.param_slider
    params = c.params
    tab_aura = c.tab_aura
    tab_cell = c.tab_cell
    tab_fx = c.tab_fx
    tab_melt = c.tab_melt
    tab_noise = c.tab_noise
    zone_aura = c.zone_aura
    zone_cell = c.zone_cell
    zone_fx = c.zone_fx
    zone_melt = c.zone_melt
    zone_noise = c.zone_noise

    src_tip = ("Partie du son qui pilote cette couche. Tout = comme avant. Basses : wobble et kicks. Mediums : wobble et glitch sur les mediums. "
               "Aigus : wobble et glitch sur les aigus, sans kick. Kick : seulement ce qui part des kicks (onde de choc, aberration, pulsation). "
               "Frappes : seulement les attaques des aigus (charleys, claps), un rythme secondaire. "
               "Rien : la couche ne reagit plus a la musique (le noise et les automations continuent). "
               "Auto : la source suit la phase du morceau (groove : fond sur les basses, logo sur les aigus ; montee : mediums et frappes ; cassure : seul le logo "
               "reagit ; pic : tout sur le kick) ; l'onglet Son du panneau etendu dit ce qui est choisi. Lies, le fond en Auto donne aussi son tableau au logo.")

    def source_menu(parent, row, label, key):
        tk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
        var = tk.StringVar(value=params[key])
        c.bind_param(key, var, str)
        menu = tk.OptionMenu(parent, var, *audio_layers.SOURCES)
        inner = menu["menu"]                       # une ligne de separation entre les familles : sources par attaque, bandes fines, pulsation
        done = 0
        for group in audio_layers.SOURCE_GROUPS[:-1]:
            done += len(group)
            try:
                inner.insert_separator(done)
            except tk.TclError:
                break
            done += 1                              # le separateur compte comme une entree du menu
        menu.grid(row=row, column=1, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
        Tooltip(menu, src_tip)
        return var

    def layer_sliders(parent, zone, layer, extra=None):
        """Reglages avances d'une couche, replies par defaut : sensibilite de son kick, retard et lissage de sa reaction au son."""
        var = tk.IntVar(value=0)
        toggle = tk.Checkbutton(parent, text="Reglages avances (kick, retard, lissage)", variable=var)
        toggle.grid(row=zone.next_row(), column=0, columnspan=3, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
        Tooltip(toggle, "Sensibilite du kick propre a cette couche, retard et lissage de sa reaction au son.")
        box = tk.Frame(parent)
        box.grid(row=zone.next_row(), column=0, columnspan=4, sticky="new")      # #441 : la boite remplit la largeur (curseurs et colonne de routage alignes sur ceux de l'onglet)
        box.columnconfigure(1, weight=1)
        bz = Zone(box)
        param_slider(bz, "Kick sensitivity", "sens_" + layer, 0.25, 4.0, 0.05,
                     "Multiplie la sensibilite du kick pour cette couche seulement : plus haut = elle reagit aux kicks plus faibles. 1 = le kick commun.")
        param_slider(bz, "Retard", "lag_" + layer, 0.0, 0.5, 0.01,
                     "La couche reagit au son avec ce retard (secondes) : un effet d'echo entre le fond et le logo. 0 = en direct.")
        param_slider(bz, "Lissage", "smooth_" + layer, 0.0, 1.0, 0.02,
                     "Reaction plus douce : attaque et relachement ralentis (jusqu'a 120 ms et 800 ms). 0 = sec.")
        if extra is not None:
            extra(bz)

        def show(*_a):
            if var.get():
                box.grid()
            else:
                box.grid_remove()

        var.trace_add("write", show)
        show()

    add_separator(zone_fx, "Effets sur le fond", T.PART_BG)
    source_menu(tab_fx, zone_fx.next_row(), "Background reacts to", "src_bg")
    layer_sliders(tab_fx, zone_fx, "bg", lambda bz: param_slider(
        bz, "Sensibilite frappes", "hit_sensitivity", 0.25, 4.0, 0.05,
        "Sensibilite des frappes des aigus (charleys, claps), utilisees par la source Frappes. Plus haut = plus de frappes detectees."))
    fx_on_vars: list[tk.IntVar] = []
    fx_int_vars: list[tk.DoubleVar] = []
    fx_labels = ("Wobble", ui_name("fx.ripple"), ui_name("fx.chroma"), "Glitch", "Logo (pulse/contour)")
    routing = getattr(c, "routing", None)                 # routage audio par effet (#198) : pastille de source a cote de chaque effet
    ROUTE_OF_FX = ("wobble", "ripple", "chroma", "glitch")   # ordre des interrupteurs fx_on (different de audio_layers.EFFECTS)

    def route_pill(zone, prefix, i):
        """Pastille de la ligne que la zone vient de poser, AVANT son curseur (#466)."""
        rid = f"{prefix}_{ROUTE_OF_FX[i]}" if i < len(ROUTE_OF_FX) else None
        if routing is not None and rid in rt.FX_LINES:
            routing.pill_after(zone, rid)
    fx_tips = ("Ondulation de l'image, amplitude = basses.",
               "Onde de choc depuis le centre : sur le 1er temps de chaque mesure (le « 1 » se cale sur la grille Temps 1, onglet Masters, touche "
               "virgule). Pour une autre cadence (chaque kick, frappes...) : sa pastille de source, a droite.",
               "Canaux R/V/B decales depuis le centre au kick.",
               "Bandes horizontales decalees sur les gros kicks / aigus.",
               "Interrupteur des reactions du logo (pulsation, tremblement, contour).")
    for i, name in enumerate(fx_labels):
        r = zone_fx.next_row()
        on_var = tk.IntVar(value=int(params["fx_on"][i]))
        fx_on_vars.append(on_var)
        on_var.trace_add("write", lambda *_a, i=i, v=on_var: params["fx_on"].__setitem__(i, int(v.get())))
        cb = tk.Checkbutton(tab_fx, text=name, variable=on_var)
        cb.grid(row=r, column=0, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
        Tooltip(cb, fx_tips[i])
        int_var = tk.DoubleVar(value=params["fx_int"][i])
        fx_int_vars.append(int_var)
        int_var.trace_add("write", lambda *_a, i=i, v=int_var: params["fx_int"].__setitem__(i, _safe(v, 1.0)))
        fx_holder = compact_scale(tab_fx, 0, 2, 0.05, int_var, 110)
        fx_holder.grid(row=r, column=1, sticky="ew", padx=ROW_PADX, pady=ROW_PADY)       # #441 : le curseur remplit sa colonne
        add_auto(zone_fx, r, f"fx_int{i}", int_var, fx_holder.scale)
        zone_fx.register_holder(fx_holder)
        route_pill(zone_fx, "bg", i)

    accent_var = tk.DoubleVar(value=params.get("cycle_accent", 1.0))       # renforts de fin de cycle (#164)
    bind_param("cycle_accent", accent_var)
    add_slider(zone_fx, "Renfort fins de cycle", 0.0, 1.0, 0.05, accent_var, length=110,
               tooltip="En groove et au pic (effets auto) : glitch et aberration plus forts sur le dernier temps d'un cycle de 8, les 2 derniers d'un 16 "
                       "et les 4 derniers d'un 32 (le 32 finit le plus fort). Compte depuis le 1 de la grille (Temps 1, manuel ou auto). 0 = aucun renfort.")
    master_var = tk.DoubleVar(value=params["master"])
    bind_param("master", master_var)
    add_slider(zone_fx, "Intensite globale", 0.0, 2.0, 0.1, master_var, length=110)
    sens_var = tk.DoubleVar(value=params["sensitivity"])
    bind_param("sensitivity", sens_var)
    add_slider(zone_fx, "Sensibilite kick", 0.25, 4.0, 0.05, sens_var, length=110,
               tooltip="Plus haut = kicks detectes plus facilement (aussi touches haut/bas dans la fenetre GL).")

    # ---- colonne A : EFFETS DE LA COUCHE LOGO (le fond garde les reglages ci-dessus)
    tk.Frame(tab_fx, bg=T.PART_LOGO, height=2).grid(row=zone_fx.next_row(), column=0, columnspan=4, sticky="ew", padx=ROW_PADX, pady=(10, 0))   # trait ambre : le logo commence ici (#343)
    add_separator(zone_fx, "Effets sur le logo", T.PART_LOGO)
    link_var = tk.IntVar(value=int(float(params["fx_link"]) >= 0.5))
    link_check = tk.Checkbutton(tab_fx, text="Same effects as background", variable=link_var)
    link_check.grid(row=zone_fx.next_row(), column=0, columnspan=2, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    Tooltip(link_check, "Coche: le logo subit exactement les memes deformations que le fond. Decoche: le logo a "
                        "ses propres effets (ci-dessous), ses ondes partent de son centre et son glitch tire "
                        "d'autres bandes. Touche L; Maj+1 a 4 dans la fenetre GL agissent sur le logo.")
    logo_fx_box = tk.Frame(tab_fx)
    logo_fx_box.grid(row=zone_fx.next_row(), column=0, columnspan=4, sticky="new")        # #441 : meme largeur et memes colonnes que la partie fond
    logo_fx_box.columnconfigure(1, weight=1)
    lz = Zone(logo_fx_box)
    source_menu(logo_fx_box, lz.next_row(), "Logo reacts to", "src_logo")
    layer_sliders(logo_fx_box, lz, "logo")
    fxl_on_vars: list[tk.IntVar] = []
    fxl_int_vars: list[tk.DoubleVar] = []
    for i, name in enumerate(fx_labels[:gl.FX_EFFECTS]):
        r = lz.next_row()
        on_var = tk.IntVar(value=int(params["fxl_on"][i]))
        fxl_on_vars.append(on_var)
        on_var.trace_add("write", lambda *_a, i=i, v=on_var: params["fxl_on"].__setitem__(i, int(v.get())))
        cb = tk.Checkbutton(logo_fx_box, text=name, variable=on_var)
        cb.grid(row=r, column=0, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
        Tooltip(cb, fx_tips[i] + " (couche logo)")
        int_var = tk.DoubleVar(value=params["fxl_int"][i])
        fxl_int_vars.append(int_var)
        int_var.trace_add("write", lambda *_a, i=i, v=int_var: params["fxl_int"].__setitem__(i, _safe(v, 1.0)))
        fxl_holder = compact_scale(logo_fx_box, 0, 2, 0.05, int_var, 110)
        fxl_holder.grid(row=r, column=1, sticky="ew", padx=ROW_PADX, pady=ROW_PADY)
        add_auto(lz, r, f"fxl_int{i}", int_var, fxl_holder.scale)
        lz.register_holder(fxl_holder)
        route_pill(lz, "lg", i)
    # « Logo (pulse/contour) » (5e effet) n'a pas de pendant cote fond : fx_on[4] / fx_int[4] ne pilotent que le logo. Meme case et meme curseur
    # ici (variables partagees avec la liste du dessus, pas de nouvel etat) : sans elles, decocher toute cette section laissait le logo
    # pulser, trembler et briller au son sans que rien n'indique ou le couper (#197).
    r = lz.next_row()
    cb = tk.Checkbutton(logo_fx_box, text=fx_labels[4], variable=fx_on_vars[4])
    cb.grid(row=r, column=0, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    Tooltip(cb, fx_tips[4] + " Meme case que dans la liste du dessus (cette reaction ne concerne que le logo).")
    pulse_holder = compact_scale(logo_fx_box, 0, 2, 0.05, fx_int_vars[4], 110)
    pulse_holder.grid(row=r, column=1, sticky="ew", padx=ROW_PADX, pady=ROW_PADY)
    lz.register_holder(pulse_holder)                        # #466 : meme emplacement avant le curseur que les lignes qui ont une pastille

    def on_link(*_a) -> None:
        linked = bool(link_var.get())
        if linked != (float(params["fx_link"]) >= 0.5):
            gl.set_fx_link(params, linked)        # delier copie les reglages du fond (rien ne saute)
        if linked:
            logo_fx_box.grid_remove()
        else:
            logo_fx_box.grid()

    link_var.trace_add("write", on_link)
    on_link()

    # ---- colonne A : HALO HOLOGRAPHIQUE autour du logo (non audioreactif par defaut)
    add_separator(zone_aura, "Holo halo (logo)")
    holo_var = tk.IntVar(value=int(float(params["holo_on"]) >= 0.5))
    bind_param("holo_on", holo_var, float)
    holo_row = tk.Frame(tab_aura)
    holo_row.grid(row=zone_aura.next_row(), column=0, columnspan=3, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    holo_check = tk.Checkbutton(holo_row, text=ui_name("fx.holo_halo"), variable=holo_var)
    holo_check.pack(side="left")
    holo_box = tk.Frame(tab_aura)            # les reglages tiennent dans l'onglet: plus besoin de les replier
    holo_box.grid(row=zone_aura.next_row(), column=0, columnspan=4, sticky="new")        # #441 : les curseurs du halo remplissent la largeur
    holo_box.columnconfigure(1, weight=1)
    tab_aura.columnconfigure(1, weight=1)
    cz = Zone(holo_box)
    # ---- Type de halo (#353) : liste avec une vignette par type (comme la liste « Champ » du stochastique), puis les deux reglages propres au type
    add_label = c.add_label
    type_var = tk.StringVar(value=params["holo_type"])
    bind_param("holo_type", type_var, str)
    r_type = cz.next_row()
    add_label(cz, "Type", r_type, "Type de halo : " + " ; ".join(f"{lab} = {desc}" for _v, lab, _i, desc, _a, _b in halo_types.TYPES) + ".")
    icons = {value: _halo_icon(holo_box, value) for value in halo_types.VALUES}
    with_icons = all(icons.values())
    type_menu = tk.Menubutton(holo_box, relief="flat", borderwidth=0, highlightthickness=0, anchor="w", compound="left", padx=6, pady=2,
                              indicatoron=0, cursor="hand2", bg=T.PANEL, fg=T.FG, activebackground=T.CARD, activeforeground=T.FG,
                              width=HALO_MENU_PX if with_icons else HALO_MENU_CHARS)
    type_menu._noskin = True                           # dessinee ici (le skin en ferait un champ de liste sans image)
    menu = tk.Menu(type_menu, tearoff=0)
    for value, lab, _i, _d, _a, _b in halo_types.TYPES:
        extra = {"image": icons[value], "compound": "left"} if with_icons else {}
        menu.add_radiobutton(label=f"  {lab}", value=value, variable=type_var, **extra)
    type_menu.configure(menu=menu)
    type_menu.grid(row=r_type, column=cz.ctrl_col, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    holo_ab_widgets: list = []
    holo_ab_labels: list = []
    for key, which, tip in (("holo_a", 0, "Premier reglage propre au type (sonar : nombre d'ondes ; neon : tubes ; rays : rais ; echo : copies ; prism : ecart des couleurs ; sparks : densite ; arcs : nombre d'arcs ; aurora : rideaux ; halftone : points ; holo_grid : mailles ; corona : flammes ; smoke : volutes ; glitch : bandes). Grise pour Contour et Oval."),
                            ("holo_b", 1, "Second reglage propre au type (sonar : largeur ; neon : ecart ; rays : longueur ; echo : espacement ; prism : rotation ; sparks : vitesse ; arcs : agitation ; aurora : ondulation ; halftone : contraste ; holo_grid : epaisseur du trait ; corona : longueur des flammes ; smoke : montee ; glitch : decalage). Grise pour Contour et Oval.")):
        r_ab = cz.next_row()
        ab_label = add_label(cz, "Option", r_ab, tip)
        ab_var = tk.DoubleVar(value=params[key])
        bind_param(key, ab_var)
        ab_holder = compact_scale(cz.parent, 0.0, 1.0, 0.01, ab_var, 120)
        ab_holder.grid(row=r_ab, column=cz.ctrl_col, sticky="ew", padx=ROW_PADX, pady=ROW_PADY)
        cz.register_holder(ab_holder)                          # #466
        Tooltip(ab_holder, tip)
        add_auto(cz, r_ab, key, ab_var, ab_holder.scale)                  # courbe d'automation du reglage (#377)
        holo_ab_labels.append((ab_label, which))
        holo_ab_widgets += [ab_label, ab_holder]

    # ---- Style de texture (#364) : un axe a part du type (Holo = le rendu actuel), puis les six curseurs de texture (grises en Holo et pour Oval, voir gl_gui)
    style_var = tk.StringVar(value=params["holo_style"])
    bind_param("holo_style", style_var, str)
    r_style = cz.next_row()
    style_tip = ("Style de texture du halo : " + " ; ".join(f"{lab} = {desc}" for _v, lab, desc, _s in halo_types.STYLES)
                 + ". S'applique a tous les types sauf Oval (le halo d'origine, gele). Holo = rien ne change.")
    style_label = add_label(cz, "Style", r_style, style_tip)
    style_menu = tk.Menubutton(cz.parent, relief="flat", borderwidth=0, highlightthickness=0, anchor="w", padx=6, pady=2, indicatoron=0, cursor="hand2",
                               bg=T.PANEL, fg=T.FG, activebackground=T.CARD, activeforeground=T.FG, width=HALO_STYLE_CHARS)
    style_menu._noskin = True
    smenu = tk.Menu(style_menu, tearoff=0)
    for value, lab, _d, _s in halo_types.STYLES:
        smenu.add_radiobutton(label=f"  {lab}", value=value, variable=style_var)
    style_menu.configure(menu=smenu)
    style_menu.grid(row=r_style, column=cz.ctrl_col, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    Tooltip(style_menu, style_tip)
    style_var.trace_add("write", lambda *_a: style_menu.configure(text=f"  {halo_types.style_label(style_var.get())}  ▾"))
    style_menu.configure(text=f"  {halo_types.style_label(style_var.get())}  ▾")
    for lab, key, lo, hi, st, tip in (
            ("Levels", "holo_levels", 2.0, 8.0, 1.0, "Nombre de paliers de luminosite : peu de paliers = des aplats larges, beaucoup = des bandes fines."),
            ("Edge", "holo_edge", 0.0, 1.0, 0.01, "Nettete du bord entre deux paliers : 0 = degrade doux, 1 = marche franche."),
            ("Outline", "holo_outline", 0.0, 1.0, 0.01, "Contour sombre au bord des paliers (il assombrit le fond, jamais de noir plein). 0 = aucun."),
            ("Saturation", "holo_sat", 0.0, 2.0, 0.05, "Saturation des aplats, en multiple de celle du style (1 = celle du style, 0 = gris)."),
            ("Opacity", "holo_fill", 0.0, 1.0, 0.01, "Opacite des aplats : 0 = de la lumiere ajoutee au fond (defaut) ; 1 = l'aplat remplace le fond, qui ne se voit plus a travers (utile sur un fond clair ou charge)."),
            ("Spread", "holo_spread", 0.0, 1.0, 0.01, "Variete des teintes : 0 = une seule couleur (la teinte de base), 1 = tout le cercle des teintes."),
            ("Hue", "holo_hue", 0.0, 1.0, 0.01, "Teinte de base des aplats (un tour du cercle des teintes). Decale toutes les couleurs.")):
        param_slider(cz, lab, key, lo, hi, st, tip)

    def show_halo_type(*_a) -> None:
        value = type_var.get()
        type_menu.configure(text=f"  {halo_types.label(value)}  ▾", image=(icons.get(value) or "") if with_icons else "")
        names = halo_types.names_ab(value)
        for lab_widget, which in holo_ab_labels:
            lab_widget.configure(text=names[which] or f"Option {'AB'[which]}")
    type_var.trace_add("write", show_halo_type)
    show_halo_type()
    cz.parent.halo_type_menu = type_menu              # sonde des tests
    Tooltip(holo_check, "Lumiere holographique a grande portee autour du logo (image, texte ou video): elle "
                        "deforme le FOND (lentille, ondes qui se propagent), l'irise, et y traine de la "
                        "poussiere d'etoiles. Le logo reste intact. Anime par le temps seulement (reaction a "
                        "l'audio = 0 par defaut). Touche C.")
    # Chaque reglage du halo a sa pastille de source a droite (#259) : la source audio qui le fait reagir (« Rien » par defaut = aucune reaction),
    # son menu « Dosage » regle la quantite. Meme chose que les effets et le contour lumineux.
    def halo_pill(name: str) -> None:
        if routing is not None:
            routing.pill_after(cz, f"lg_holo_{name}", padx=ROW_PADX, pady=ROW_PADY)

    # Les curseurs du halo etaient trop sensibles (#260 : l'usage tenait dans les 20 % les plus faibles de la course) : reponse en PUISSANCE 2 (valeur = bas +
    # (haut - bas) x position^2, core/response.py) : le debut de course est plus fin, la plage et les valeurs sauvees ne changent pas. La vitesse a une plage 0..0,5.
    HALO_CURVE = 2.0
    param_slider(cz, "Intensite", "holo_intensity", 0.0, 3.0, 0.05, "Force de la lumiere irisee.", curve=HALO_CURVE)
    halo_pill("intensity")
    param_slider(cz, "Portee", "holo_reach", 0.3, 3.0, 0.05, "Etendue du halo autour du logo.", curve=HALO_CURVE)
    halo_pill("reach")
    param_slider(cz, "Deformation", "holo_warp", 0.0, 3.0, 0.05, "Deformation du fond (lentille et ondes). 0 = aucune.", curve=HALO_CURVE)
    halo_pill("warp")
    param_slider(cz, "Poussiere", "holo_dust", 0.0, 3.0, 0.05, "Quantite de poussiere d'etoiles. 0 = aucune.", curve=HALO_CURVE)
    halo_pill("dust")
    param_slider(cz, "Vitesse", "holo_speed", 0.0, 0.5, 0.01, "Vitesse des ondes et de la derive des etoiles.")
    halo_pill("speed")
    param_slider(cz, "Irregularity", "holo_wobble", 0.0, 3.0, 0.01,
                 "Irregularite des anneaux : chaque anneau se deforme et le motif circule vers l'exterieur, comme un drapeau au vent. 0 = anneaux parfaits ; "
                 "jusqu'a 1 : irregularites discretes ; de 1 a 3 : formes fluides, puis marbrees et psychedeliques.", curve=HALO_CURVE)
    halo_pill("wobble")
    param_slider(cz, "Irregularity speed", "holo_wobble_speed", 0.0, 2.0, 0.05,
                 "Vitesse a laquelle les irregularites des anneaux ondulent. 0 = figees.")
    param_slider(cz, "Reaction audio", "holo_react", 0.0, 2.0, 0.05,
                 "0 = aucune (defaut). Sinon: intensite qui monte au kick, animation acceleree par les basses.")
    if routing is not None:
        routing.pill_after(cz, "lg_holo", padx=ROW_PADX, pady=ROW_PADY)

    # ---- FONTE ACIDE du logo (onglet a cote de l'aura) : dissolution sur place puis reformation, en boucle
    add_separator(zone_melt, "Acid melt (logo)")
    melt_var = tk.IntVar(value=int(float(params["melt_on"]) >= 0.5))
    bind_param("melt_on", melt_var, float)
    melt_row = tk.Frame(tab_melt)
    melt_row.grid(row=zone_melt.next_row(), column=0, columnspan=3, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    melt_check = tk.Checkbutton(melt_row, text=ui_name("fx.acid_melt"), variable=melt_var)
    melt_check.pack(side="left")
    Tooltip(melt_check, "Le logo (image, texte ou video) se dissout sur place, ronge par un acide : des trous "
                        "grandissent, leur lisiere brille, puis il se reforme, en boucle. Coupee par defaut, "
                        "anime par le temps seulement (reaction a l'audio = 0). Touche M.")
    melt_style_var = tk.StringVar(value=params["melt_style"])
    bind_param("melt_style", melt_style_var, str)
    r_mstyle = zone_melt.next_row()
    mstyle_tip = ("Style de la fonte : " + " ; ".join(f"{ui_name(key)} = {desc}" for _v, key, desc in melt_styles.STYLES)
                  + ". Pendant la fonte, Wax, Glitch et Ash remplacent le remplissage, la vague de lettres et les cellules (ils reviennent entre deux cycles). "
                  "La couleur de l'acide ne concerne que Acid.")
    add_label(zone_melt, "Style", r_mstyle, mstyle_tip)
    mstyle_menu = tk.Menubutton(zone_melt.parent, relief="flat", borderwidth=0, highlightthickness=0, anchor="w", padx=6, pady=2, indicatoron=0, cursor="hand2",
                                bg=T.PANEL, fg=T.FG, activebackground=T.CARD, activeforeground=T.FG, width=MELT_STYLE_CHARS)
    mstyle_menu._noskin = True
    mmenu = tk.Menu(mstyle_menu, tearoff=0)
    for value, key, _d in melt_styles.STYLES:
        mmenu.add_radiobutton(label=f"  {ui_name(key)}", value=value, variable=melt_style_var)
    mstyle_menu.configure(menu=mmenu)
    mstyle_menu.grid(row=r_mstyle, column=zone_melt.ctrl_col, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    Tooltip(mstyle_menu, mstyle_tip)

    def show_melt_style(*_a) -> None:
        names = dict((v, k) for v, k, _d in melt_styles.STYLES)
        mstyle_menu.configure(text=f"  {ui_name(names.get(melt_style_var.get(), 'melt.style.acid'))}  \u25be")
    melt_style_var.trace_add("write", show_melt_style)
    show_melt_style()
    melt_style_menu = mstyle_menu                      # sonde des tests
    param_slider(zone_melt, "Profondeur", "melt_depth", 0.0, 1.0, 0.02,
                 "Degre maximal de dissolution. 1 = le logo disparait entierement au plus fort du cycle.")
    param_slider(zone_melt, "Duree du cycle", "melt_period", 4.0, 60.0, 1.0,
                 "Secondes pour un cycle complet : intact, fond, dissous, se reforme.")
    param_slider(zone_melt, "Cycle in beats", "melt_beats", 0.0, 64.0, 1.0,
                 "Fonte sur la pulsation : le cycle dure ce nombre de TEMPS de la musique (16 = quatre mesures), quel que soit le BPM. 0 = la duree en secondes ci-dessus. "
                 "Demande une pulsation calee ou libre (voyant de l'onglet Affichage) ; sans elle, la duree en secondes s'applique.")
    param_slider(zone_melt, "Grain", "melt_scale", 0.3, 4.0, 0.05,
                 "Finesse des trous : petit = grosses plaques, grand = fines piqures.")
    param_slider(zone_melt, "Acid edge", "melt_edge", 0.0, 2.0, 0.05,
                 "Largeur et intensite de la lisiere acide autour des trous.")
    melt_color_var = color_row(zone_melt, "Acid color", "melt_color")
    param_slider(zone_melt, "Reaction audio", "melt_react", 0.0, 2.0, 0.05,
                 "0 = aucune (defaut). Sinon: le cycle s'accelere avec les basses.")
    if routing is not None:
        routing.pill_after(zone_melt, "lg_melt", padx=ROW_PADX, pady=ROW_PADY)

    # ---- CELLULES du logo (Voronoi + metaballes, cell shading)
    add_separator(zone_cell, "Organic cells (logo)")
    cell_var = tk.IntVar(value=int(float(params["cell_on"]) >= 0.5))
    bind_param("cell_on", cell_var, float)
    cell_row = tk.Frame(tab_cell)
    cell_row.grid(row=zone_cell.next_row(), column=0, columnspan=3, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    cell_check = tk.Checkbutton(cell_row, text=ui_name("fx.cells"), variable=cell_var)
    cell_check.pack(side="left")
    Tooltip(cell_check, "Le logo (image, texte ou video) se DECOMPOSE en cellules organiques (Voronoi) : "
                        "il garde sa forme mais est fait de bulles qui glissent, se retrecissent et "
                        "s'ecartent, rendues en aplats avec contour et reflet (cell shading). Coupee par defaut, anime par le temps "
                        "seulement (reaction a l'audio = 0). Touche V.")
    cell_style_var = tk.StringVar(value=params["cell_style"])
    bind_param("cell_style", cell_style_var, str)
    r_cstyle = zone_cell.next_row()
    cstyle_tip = ("Style des cellules : " + " ; ".join(f"{ui_name(key)} = {desc}" for _v, key, desc in cell_styles.STYLES)
                  + ". Les curseurs ci-dessous gardent leur sens dans chaque style.")
    add_label(zone_cell, "Style", r_cstyle, cstyle_tip)
    cstyle_menu = tk.Menubutton(zone_cell.parent, relief="flat", borderwidth=0, highlightthickness=0, anchor="w", padx=6, pady=2, indicatoron=0, cursor="hand2",
                                bg=T.PANEL, fg=T.FG, activebackground=T.CARD, activeforeground=T.FG, width=CELL_STYLE_CHARS)
    cstyle_menu._noskin = True
    cmenu = tk.Menu(cstyle_menu, tearoff=0)
    for value, key, _d in cell_styles.STYLES:
        cmenu.add_radiobutton(label=f"  {ui_name(key)}", value=value, variable=cell_style_var)
    cstyle_menu.configure(menu=cmenu)
    cstyle_menu.grid(row=r_cstyle, column=zone_cell.ctrl_col, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
    Tooltip(cstyle_menu, cstyle_tip)

    def show_cell_style(*_a) -> None:
        names = dict((v, k) for v, k, _d in cell_styles.STYLES)
        cstyle_menu.configure(text=f"  {ui_name(names.get(cell_style_var.get(), 'cell.style.bubbles'))}  \u25be")
    cell_style_var.trace_add("write", show_cell_style)
    show_cell_style()
    cell_style_menu = cstyle_menu                      # sonde des tests
    param_slider(zone_cell, "Decomposition", "cell_amount", 0.0, 1.0, 0.02,
                 "0 = logo intact, 1 = entierement decompose en cellules separees.")
    param_slider(zone_cell, "Rayon des cellules", "cell_fusion", 0.2, 1.2, 0.02,
                 "Petit = bulles isolees, grand = les cellules se touchent et se chevauchent.")
    param_slider(zone_cell, "Cell size", "cell_scale", 0.3, 3.0, 0.05,
                 "Grand = beaucoup de petites cellules, petit = quelques grosses.")
    param_slider(zone_cell, "Vitesse", "cell_speed", 0.0, 2.0, 0.02, "Vitesse de derive des cellules.")
    param_slider(zone_cell, "Aplat", "cell_flat", 0.0, 1.0, 0.02,
                 "0 = couleurs d'origine du logo, 1 = chaque cellule en aplat de la couleur de son centre.")
    cell_ink_var = color_row(zone_cell, "Couleur du contour", "cell_ink")
    param_slider(zone_cell, "Reaction audio", "cell_react", 0.0, 2.0, 0.05,
                 "0 = aucune (defaut). Sinon: derive acceleree par les basses, cellules gonflees au kick.")
    if routing is not None:
        routing.pill_after(zone_cell, "lg_cells", padx=ROW_PADX, pady=ROW_PADY)

    # ---- NOISE : un seul hasard, prereglé ; on choisit sa force et sur quoi il agit
    add_separator(zone_noise, "Noise (hasard)")
    param_slider(zone_noise, "Intensite", "noise_amount", 0.0, 1.0, 0.05,
                 "Force du hasard. 0 = aucun effet. Il ajoute des ondulations et des coups au hasard, comme une musique "
                 "imaginaire, aux effets coches ci-dessous (meme sans son).")
    add_separator(zone_noise, "Noise acts on")
    noise_fx_vars: list[tk.IntVar] = []
    noise_tips = ("Le fond et le logo ondulent au hasard.", "Des ondes de choc partent au hasard, comme sur un kick.",
                  "Des decalages de couleurs au hasard.", "Des bandes decalees (glitch) au hasard.",
                  "Le logo pulse, tremble et s'illumine au hasard.")
    for i, name in enumerate(fx_labels):
        var = tk.IntVar(value=int(params["noise_fx"][i]))
        var.trace_add("write", lambda *_a, i=i, v=var: params["noise_fx"].__setitem__(i, int(v.get())))
        noise_fx_vars.append(var)
        cb = tk.Checkbutton(tab_noise, text=name, variable=var)
        cb.grid(row=zone_noise.next_row(), column=0, columnspan=2, sticky="w", padx=ROW_PADX, pady=ROW_PADY)
        Tooltip(cb, noise_tips[i] + " Seuls les effets allumes dans l'onglet Effets bougent.")
    noise_meter = tk.Canvas(tab_noise, width=260, height=32, bg=a2w.GUI_PANEL_BG, highlightthickness=0)
    noise_meter.grid(row=zone_noise.next_row(), column=0, columnspan=2, sticky="w", padx=ROW_PADX, pady=(SECTION_GAP, 2))
    noise_bars = {}
    for i, (name, color) in enumerate((("houle", "#b392ff"), ("coup", "#ffe633"))):
        y0 = 4 + i * 13
        noise_meter.create_text(4, y0 + 5, text=name, anchor="w", fill=a2w.GUI_MUTED_FG, font=a2w.GUI_FONT_SMALL)
        noise_bars[name] = noise_meter.create_rectangle(52, y0, 52, y0 + 10, fill=color, width=0)

    import types
    return types.SimpleNamespace(cell_row=cell_row, cell_var=cell_var, cell_style_var=cell_style_var, cell_style_menu=cell_style_menu, melt_style_var=melt_style_var, melt_style_menu=melt_style_menu, fx_int_vars=fx_int_vars, fx_on_vars=fx_on_vars, fxl_int_vars=fxl_int_vars, fxl_on_vars=fxl_on_vars, holo_box=holo_box, holo_var=holo_var, type_var=type_var, holo_ab_widgets=holo_ab_widgets, style_var=style_var, style_widgets=[style_label, style_menu], link_var=link_var, logo_fx_box=logo_fx_box, master_var=master_var, melt_row=melt_row, melt_var=melt_var, noise_bars=noise_bars, noise_fx_vars=noise_fx_vars, noise_meter=noise_meter, sens_var=sens_var)
