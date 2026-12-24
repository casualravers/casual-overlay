"""Onglet « Noise » : les deux sources de hasard, Noise A et Noise B (#518, core/noise_drive.py).

Une section repliable par source : liste du type, liste de synchro, curseurs, et l'indicateur houle / coup de ce qu'elle envoie. Ce que chaque source fait bouger
se choisit dans le Routage (#405). Largeurs fixes : changer de type ou de synchro ne decale rien.
"""
from __future__ import annotations

import tkinter as tk
import types

import theme as T
from core import noise_drive as nd

TYPE_CHARS = max(len(t) for t in nd.TYPES) + 6              # listes de largeur fixe (caracteres)
SYNC_CHARS = max(len(t) for t in nd.SYNC_LABELS.values()) + 6
METER_X, METER_W = 52, 200
SLIDERS = (("Speed", "speed", nd.SPEED_MIN, nd.SPEED_MAX, 0.1, "Valeurs tirees au hasard par seconde : bas = lent, haut = agite. Grise quand la source est synchronisee."),
           ("Smooth", "smooth", 0.0, 1.0, 0.05, "Passage d'une valeur a la suivante : 0 = par a-coups, 1 = tout en douceur."),
           ("Amount", "amount", 0.0, 1.0, 0.05, "Force de cette source sur les lignes du Routage qui la recoivent (meme sans son). 0 = aucun effet."),
           ("Hits", "hits", 0.0, 1.0, 0.05, "Frequence des coups (l'equivalent d'un kick) : 0 = aucun, 1 = le plus possible."),
           ("Seed", "seed", 0, nd.SEED_MAX, 1, "Graine du hasard : la meme graine rejoue le meme mouvement. A et B sont differents meme avec la meme graine."))


def _menu(parent, var: tk.StringVar, values, labels: dict, width: int) -> tk.Menubutton:
    """Liste de largeur fixe : le texte suit la variable (un preset ou une scene qui l'ecrit aussi)."""
    mb = tk.Menubutton(parent, relief="flat", borderwidth=0, highlightthickness=0, anchor="w", padx=6, pady=2, indicatoron=0, cursor="hand2",
                       bg=T.PANEL, fg=T.FG, activebackground=T.CARD, activeforeground=T.FG, disabledforeground=T.FAINT, width=width)
    mb._noskin = True
    menu = tk.Menu(mb, tearoff=0)
    for value in values:
        menu.add_radiobutton(label=f"  {labels[value]}", value=value, variable=var)
    mb.configure(menu=menu)

    def show(*_a) -> None:
        mb.configure(text=f"  {labels.get(var.get(), labels[values[0]])}  \u25be")
    var.trace_add("write", show)
    show()
    return mb


def install(c):
    """Construit l'onglet dans `c.tab` ; rend `sources` : source -> (menus, variables, widgets de la ligne Speed, section) et `update(levels)` pour les indicateurs."""
    from gl_gui import Zone                                  # import tardif : gl_gui importe ce module
    import gui_gates
    a2w, params, tab, zone = c.a2w, c.params, c.tab, c.zone
    hint = tk.Label(tab, text="Une musique imaginaire, au hasard. Pour choisir ce qu'elle fait bouger : bouton de source d'une ligne (onglet Routing ou a cote d'un reglage), "
                              "puis « + Noise A » ou « + Noise B » en bas du menu.",
                    fg=a2w.GUI_MUTED_FG, font=a2w.GUI_FONT_SMALL, anchor="w", justify="left", wraplength=380)
    hint.grid(row=zone.next_row(), column=0, columnspan=3, sticky="w", padx=c.ROW_PADX, pady=c.ROW_PADY)
    tab.columnconfigure(1, weight=1)
    out: dict = {}
    for source in nd.SOURCES:
        out[source] = _section(c, a2w, params, tab, zone, source, Zone, gui_gates)

    def update(levels) -> None:
        """Indicateurs : `levels` = {source: (houle, coup)} publie par le rendu (`s.status["noise"]`)."""
        for source, sec in out.items():
            for item, level in zip(sec.bars, (levels or {}).get(source, (0.0, 0.0))):
                x0, y0, _x1, y1 = sec.meter.coords(item)
                sec.meter.coords(item, x0, y0, x0 + METER_W * min(max(float(level), 0.0), 1.0), y1)

    return types.SimpleNamespace(sources=out, update=update, hint=hint)


def _section(c, a2w, params, tab, zone, source: str, Zone, gui_gates):
    title = f"Noise {source.upper()}"
    head = tk.Button(tab, anchor="w", relief="flat", bd=0, padx=8, pady=3, cursor="hand2", bg=a2w.GUI_PANEL_BG, fg=a2w.GUI_FG,
                     activebackground=a2w.GUI_BG, activeforeground=a2w.GUI_FG, font=("Segoe UI", 10, "bold"))
    head._noskin = True
    head.grid(row=zone.next_row(), column=0, columnspan=3, sticky="we", padx=2, pady=(6, 0))
    box = tk.Frame(tab)
    box.grid(row=zone.next_row(), column=0, columnspan=3, sticky="we")
    box.columnconfigure(1, weight=1)
    bz = Zone(box)
    sec = types.SimpleNamespace(head=head, box=box, open=True)

    def paint() -> None:
        head.configure(text=("\u25be " if sec.open else "\u25b8 ") + title)

    def toggle() -> None:
        sec.open = not sec.open
        if sec.open:
            box.grid()
        else:
            box.grid_remove()
        paint()

    head.configure(command=toggle)
    sec.toggle = toggle
    paint()

    def choice(label: str, name: str, values, labels: dict, width: int, tip: str):
        r = bz.next_row()
        c.add_label(bz, label, r, tip)
        var = tk.StringVar(value=str(params[nd.key(source, name)]))
        c.bind_param(nd.key(source, name), var, str)
        menu = _menu(box, var, values, labels, width)
        menu.grid(row=r, column=bz.ctrl_col, sticky="w", padx=c.ROW_PADX, pady=c.ROW_PADY)
        c.Tooltip(menu, tip)
        return var, menu

    sec.type_var, sec.type_menu = choice("Type", "type", nd.TYPES, {t: t for t in nd.TYPES}, TYPE_CHARS,
                                         "Allure du hasard : " + " ; ".join(f"{t} = {nd.TYPE_TIPS[t]}" for t in nd.TYPES) + ".")
    sec.sync_var, sec.sync_menu = choice("Sync", "sync", nd.SYNCS, nd.SYNC_LABELS, SYNC_CHARS,
                                         "Free : la source avance a sa vitesse (Speed). Sinon elle change de valeur sur les temps de la musique ; sans BPM detecte, elle "
                                         "revient d'elle-meme a sa vitesse, puis se recale quand le BPM revient.")
    for label, name, lo, hi, step, tip in SLIDERS:
        c.param_slider(bz, label, nd.key(source, name), lo, hi, step, tip)
    sec.speed_row = list(gui_gates.row_of_label(box, "Speed", panels=False))
    meter = sec.meter = tk.Canvas(box, width=METER_X + METER_W + 8, height=32, bg=a2w.GUI_PANEL_BG, highlightthickness=0)
    meter.grid(row=bz.next_row(), column=0, columnspan=3, sticky="w", padx=c.ROW_PADX, pady=(c.SECTION_GAP, 2))
    c.Tooltip(meter, "Ce que cette source envoie en ce moment aux lignes branchees : la houle (en continu) et les coups.")
    sec.bars = []
    for i, (name, color) in enumerate((("swell", "#b392ff"), ("hit", "#ffe633"))):
        y0 = 4 + i * 13
        meter.create_text(4, y0 + 5, text=name, anchor="w", fill=a2w.GUI_MUTED_FG, font=a2w.GUI_FONT_SMALL)
        sec.bars.append(meter.create_rectangle(METER_X, y0, METER_X, y0 + 10, fill=color, width=0))
    return sec