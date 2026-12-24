"""Routage audio par effet (#198) : pastille de source a cote de chaque effet et onglet « Routage » (tableau de toutes les lignes + mini-spectre).

Une seule donnee : les reglages `rt_<id>` (source), `rg_<id>` (dosage) et `rn_<id>` (Noise ajoute, #405) de la table unique (core/routing.py). La pastille et le tableau
partagent les MEMES variables Tk (une par cle, enregistrees par `bind_param` dans `synced`) : modifier l'un met l'autre a jour, et
appliquer une scene ou un preset (qui ecrit `synced`) met les deux a jour. Largeurs fixes : rien ne bouge quand un texte change.
Fiche : docs/fonctions/gui.md (section Routage).
"""
from __future__ import annotations

import math
import random
import tkinter as tk
import types

import theme as T
from core import routing as rt
from core.labels import label as ui_name

DOSES = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)          # dosages proposes dans le menu de la pastille (le tableau a un curseur)
LEVEL_W, LEVEL_H = 54, 8                                      # temoin de niveau d'une ligne
SPEC_W, SPEC_H = 300, 40                                      # mini-spectre
REFRESH_MS = 250
INFO_TEXT = {"strobe": "decide seul (phases, grille) : onglet Live",
             "foudre": "decide seule (phases, grille) : onglet Live"}
NOISE_LABELS = (("none", "+ No noise"), ("a", "+ Noise A"), ("b", "+ Noise B"))      # bas du menu de source (#405, #518)


NOISE_ROWS = {"noise": "a", "noise_b": "b"}                     # lignes d'information -> source de Noise


def _get(var: tk.Variable, default):
    try:
        return var.get()
    except (tk.TclError, ValueError):
        return default


class Routing:
    """Variables partagees, pastilles et onglet. `c` : params, synced, bind_param, Tooltip, s (session : `s.status`), ui_every."""

    def __init__(self, c) -> None:
        self.c = c
        self.pills: dict[str, list[tk.Menubutton]] = {}
        self.rows: dict[str, dict] = {}
        self.hover: str | None = None
        self.spectrum: tk.Canvas | None = None
        self._traced: set[str] = set()
        self._undo: list[dict[str, str]] = []                  # cartes d'avant chaque Auto map (#387), la plus recente en dernier
        self.seed_var: tk.StringVar | None = None
        self._seed_typed = False                              # (#391) le champ Seed a ete modifie PAR L'UTILISATEUR depuis le dernier tirage (sinon la graine affichee est celle de l'appli)
        self._seed_writing = False                            # l'appli ecrit elle-meme dans le champ : ce n'est pas une saisie
        self.automap_msg: tk.Label | None = None

    # --- donnee -------------------------------------------------------------------------------------------------------------------
    def vars(self, rid: str) -> tuple[tk.StringVar, tk.DoubleVar]:
        """(source, dosage) de la ligne : crees et lies une seule fois, puis partages par tous les widgets."""
        c, out = self.c, []
        for key, make, conv, default in ((rt.source_key(rid), tk.StringVar, str, rt.BY_ID[rid].default), (rt.dose_key(rid), tk.DoubleVar, float, 1.0)):
            var = c.synced.get(key)
            if var is None:
                var = make(value=c.params.get(key, default))
                c.bind_param(key, var, conv)
            out.append(var)
        return out[0], out[1]

    def noise_var(self, rid: str) -> tk.StringVar:
        """Le Noise ajoute a la ligne (#405), partage par tous ses widgets."""
        key = rt.noise_key(rid)
        var = self.c.synced.get(key)
        if var is None:
            var = tk.StringVar(value=self.c.params.get(key, "none"))
            self.c.bind_param(key, var, str)
        return var

    def route(self, rid: str) -> tuple[str, float]:
        src, dose = self.vars(rid)
        return rt.route_of({rt.source_key(rid): _get(src, rt.BY_ID[rid].default), rt.dose_key(rid): _get(dose, 1.0)}, rid)

    def reset(self, rids) -> None:
        for rid in rids:
            src, dose = self.vars(rid)
            src.set(rt.BY_ID[rid].default)             # le defaut de la ligne : « Comme la couche », ou « Rien » pour le halo (#259)
            dose.set(1.0)
            self.noise_var(rid).set("none")

    # --- Auto map (#387) ----------------------------------------------------------------------------------------------------------
    def _map_now(self) -> dict[str, str]:
        """Les sources des lignes que l'Auto map tire, telles qu'elles sont maintenant."""
        return {rt.source_key(r.id): str(_get(self.vars(r.id)[0], r.default)) for r in rt.automap_lines()}

    def _write_map(self, table: dict[str, str]) -> None:
        for key, source in table.items():
            self.vars(key[len("rt_"):])[0].set(source)

    def _say(self, text: str) -> None:
        if self.automap_msg is not None:
            try:
                self.automap_msg.configure(text=text)
            except tk.TclError:
                self.automap_msg = None
        self._paint_undo()

    def _paint_undo(self) -> None:
        button = getattr(self, "undo_button", None)
        if button is not None:
            try:
                button.configure(state="normal" if self._undo else "disabled")
            except tk.TclError:
                self.undo_button = None

    def _seed_edited(self, *_args) -> None:
        """Toute ecriture dans le champ Seed qui ne vient pas de l'appli est une saisie (frappe, collage, `set` d'un test) : cette graine-la sera rejouee."""
        if not self._seed_writing:
            self._seed_typed = True

    def automap(self) -> None:
        """Tire une source pour chaque ligne (core/routing.py, pondere) : la graine du champ Seed si l'utilisateur l'a TAPEE (lisible), sinon une graine neuve (affichee).
        Une graine affichee par l'appli n'est jamais rejouee au clic suivant (#391) : chaque clic donne une nouvelle carte ; pour reproduire une carte, on retape sa graine."""
        raw = str(_get(self.seed_var, "")).strip() if self.seed_var is not None else ""
        seed = int(raw) if self._seed_typed and raw.isdigit() else random.randint(1, 99999)
        self._undo.append(self._map_now())
        del self._undo[:-rt.AUTOMAP_UNDO_MAX]
        table = rt.automap(seed)
        self._write_map(table)
        if self.seed_var is not None:
            self._seed_writing = True
            try:
                self.seed_var.set(str(seed))
            finally:
                self._seed_writing = False
        self._seed_typed = False
        self._say(f"{len(table)} lines drawn")

    def undo(self) -> None:
        """Revient a la carte d'avant le dernier Auto map."""
        if not self._undo:
            return
        self._write_map(self._undo.pop())
        self._say("Undone")

    # --- pastille -----------------------------------------------------------------------------------------------------------------
    def fill_menu(self, menu: tk.Menu, rid: str, with_dose: bool = True) -> None:
        src, dose = self.vars(rid)
        for n, (_family, sources) in enumerate(rt.SOURCE_FAMILIES):
            if n:
                menu.add_separator()
            for value in sources:
                menu.add_radiobutton(label=rt.menu_label(value), value=value, variable=src)
        if with_dose:
            menu.add_separator()
            sub = tk.Menu(menu, tearoff=0)
            for d in DOSES:
                sub.add_radiobutton(label=f"{int(round(d * 100))} %", value=d, variable=dose)
            menu.add_cascade(label="Dose", menu=sub)
        menu.add_separator()
        for value, text in NOISE_LABELS:                # le Noise s'ajoute a la source choisie au-dessus, il ne la remplace pas
            menu.add_radiobutton(label=text, value=value, variable=self.noise_var(rid))

    def pill(self, parent: tk.Misc, rid: str, with_dose: bool = True) -> tk.Menubutton:
        """Pastille de source : grise « Comme le fond » par defaut, a l'accent « Basses 80 % » quand la ligne est reglee ; clic = menu."""
        mb = tk.Menubutton(parent, width=rt.PILL_CHARS, anchor="w", relief="flat", borderwidth=0, highlightthickness=0,
                           font=T.FONT_SMALL, cursor="hand2", padx=6, pady=1, indicatoron=0)
        mb._noskin = True                               # dessinee ici (le skin en ferait un champ de liste)
        menu = tk.Menu(mb, tearoff=0)
        self.fill_menu(menu, rid, with_dose)
        mb.configure(menu=menu)
        self.pills.setdefault(rid, []).append(mb)
        if rid not in self._traced:                     # une trace par ligne (toutes ses pastilles se repeignent ensemble)
            self._traced.add(rid)
            for var in (*self.vars(rid), self.noise_var(rid)):
                var.trace_add("write", lambda *_a, r=rid: self.paint(r))
        tip = getattr(self.c, "Tooltip", None)
        if tip is not None:
            layer = rt.BY_ID[rid].layer
            if layer is None:
                text = (f"Source audio de « {rt.BY_ID[rid].label} ». « Tout le son » = comme avant (le son entier). "
                        "Meme reglage que l'onglet Routage.")
            else:
                text = (f"Source audio de « {rt.BY_ID[rid].label} » ({'fond' if layer == 'bg' else 'logo'}). « Comme la couche » = la source "
                        "de la couche (menu « reagit a »). Meme reglage que l'onglet Routage.")
            if rid in rt.FX_LINES and layer == "logo":
                text += " Logo lie au fond (« Memes effets que le fond ») : ces effets suivent la ligne du fond."
            if rid == "hue":
                text += " La teinte vient du rapport aigus / graves de la source ; le dosage regle l'ampleur de la rotation."
            text += " « + Noise A » ou « + Noise B », en bas du menu, ajoute un hasard de l'onglet Noise a la source choisie (avec None : le hasard seul)."
            tip(mb, text)
        mb.bind("<Enter>", lambda _e, r=rid: self.set_hover(r), add="+")
        self.paint(rid)
        return mb

    def pill_after(self, zone, rid: str, column: int = 3, padx: int = 6, pady: int = 2) -> tk.Menubutton:
        """Pastille sur la ligne que `param_slider` vient de poser dans `zone` : AVANT le curseur (#466), dans un emplacement de largeur fixe que tous les
        curseurs de la zone reservent (avec ou sans pastille) ; elle est donc alignee a gauche, et les curseurs restent alignes entre eux.
        Sans cadre de curseur sur la ligne (ne devrait pas arriver), l'ancien placement : colonne `column`, a droite."""
        mb = self.pill(zone.parent, rid)
        row = zone.row - 1
        holder = next((h for h in zone.holders if h.winfo_exists() and int(h.grid_info().get("row", -1)) == row), None)
        if holder is None:
            mb.grid(row=row, column=column, sticky="w", padx=padx, pady=pady)
            return mb
        zone.reserve_slot(mb.winfo_reqwidth() + 6, max(mb.winfo_reqheight() + 2, holder.scale.winfo_reqheight()))
        if getattr(holder, "slot", None) is None:                         # la zone avait deja un emplacement d'une autre taille (page) : on le cree pour ce curseur
            zone._make_slot(holder)
        mb.pack(in_=holder.slot, side="left", padx=(0, 6))
        zone.equalize()
        return mb

    def paint(self, rid: str) -> None:
        src, dose = self.route(rid)
        noise = str(_get(self.noise_var(rid), "none"))
        default = (src, dose) == (rt.BY_ID[rid].default, 1.0) and noise not in rt.NOISES[1:]
        enabled = rt.line_enabled(self.c.params, rid)
        text = rt.pill_text(src, dose, rt.BY_ID[rid].layer, noise)
        follows = rt.follows_bg(self.c.params, rid)
        if follows:
            text = "Follows background"                       # logo lie : ses effets suivent la ligne du fond (sa propre ligne est ignoree)
        state = "disabled" if follows else "normal"
        if default:
            bg, fg = T.CARD, (T.MUTED if enabled else T.FAINT)
        else:
            bg, fg = (T.OVERLAY, T.ON_ACCENT) if enabled else (T.LINE, T.MUTED)
        for mb in list(self.pills.get(rid, [])):
            try:
                if mb.cget("text") != text or mb.cget("bg") != bg or mb.cget("fg") != fg or str(mb.cget("state")) != state:
                    mb.configure(text=text, bg=bg, fg=fg, activebackground=bg, activeforeground=fg, state=state, disabledforeground=fg)
            except tk.TclError:
                self.pills[rid].remove(mb)
        row = self.rows.get(rid)
        if row is not None:
            try:
                row["label"].configure(fg=T.FG if enabled else T.FAINT)
                for w in row.get("scales", ()):
                    if str(w.cget("state")) != state:
                        w.configure(state=state)
            except tk.TclError:
                pass
        if self.hover == rid:
            self.draw_spectrum()

    # --- onglet ---------------------------------------------------------------------------------------------------------------------
    def build_tab(self, tab: tk.Frame, zone, add_separator, compact_scale, row_padx: int = 6, row_pady: int = 2) -> None:
        intro = tk.Label(tab, text="Chaque ligne choisit la partie du son qui la pilote. « Comme la couche » = comme avant. « + Noise A / B » (bas du menu) y ajoute du hasard.",
                         fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left", wraplength=SPEC_W + 120)
        intro.grid(row=zone.next_row(), column=0, columnspan=5, sticky="w", padx=row_padx)
        self.spectrum = tk.Canvas(tab, width=SPEC_W, height=SPEC_H, bg=T.PANEL, highlightthickness=0)
        self.spectrum.grid(row=zone.next_row(), column=0, columnspan=5, sticky="w", padx=row_padx, pady=(4, 6))
        self.draw_spectrum()
        bar = tk.Frame(tab)                                    # Auto map : largeurs fixes, rien ne bouge quand le voyant change
        bar.grid(row=zone.next_row(), column=0, columnspan=5, sticky="w", padx=row_padx, pady=(0, 6))
        self.automap_button = tk.Button(bar, text=ui_name("route.automap"), command=self.automap, font=T.FONT_SMALL)
        self.automap_button.pack(side="left", padx=(0, 4))
        self.undo_button = tk.Button(bar, text=ui_name("route.undo"), command=self.undo, font=T.FONT_SMALL, state="disabled")
        self.undo_button.pack(side="left", padx=(0, 10))
        tk.Label(bar, text=ui_name("route.seed"), fg=T.MUTED, font=T.FONT_SMALL).pack(side="left", padx=(0, 4))
        self.seed_var = tk.StringVar(value="")
        self.seed_var.trace_add("write", self._seed_edited)
        tk.Entry(bar, textvariable=self.seed_var, width=7).pack(side="left", padx=(0, 10))
        self.automap_msg = tk.Label(bar, text="", fg=T.MUTED, font=T.FONT_SMALL, width=16, anchor="w")
        self.automap_msg.pack(side="left")
        tip = getattr(self.c, "Tooltip", None)
        if tip is not None:
            tip(self.automap_button, "Tire au hasard (pondere) une source pour chaque ligne : chaque clic donne une carte differente. Le halo et les dosages ne changent pas.")
            tip(self.undo_button, "Revient a la carte d'avant le dernier Auto map (dix tirages en arriere).")
        for zname, title in (("fond", ui_name("ui.background")), ("logo", "Logo"), ("global", "Global")):
            add_separator(zone, title)
            for r in rt.ROUTES:
                if r.zone == zname:
                    self._row(tab, zone, r, compact_scale, row_padx, row_pady)
            ids = [r.id for r in rt.ROUTES if r.zone == zname and r.kind != "info"]
            btn = tk.Button(tab, text="Reset all", command=lambda ids=ids: self.reset(ids), font=T.FONT_SMALL)
            btn.grid(row=zone.next_row(), column=1, sticky="w", padx=row_padx, pady=(row_pady, 6))
        self.c.ui_every("routage", REFRESH_MS, self.refresh)

    def _row(self, tab, zone, r, compact_scale, padx, pady) -> None:
        row = zone.next_row()
        label = tk.Label(tab, text=r.label, anchor="w")
        label.grid(row=row, column=0, sticky="w", padx=padx, pady=pady)
        cells = {"label": label}
        if r.id in NOISE_ROWS:                                    # ce que le Noise envoie aux lignes qui le recoivent : houle et coups, en direct
            box = tk.Frame(tab)
            box.grid(row=row, column=1, columnspan=4, sticky="w", padx=padx, pady=pady)
            for name in ("swell", "hit"):
                tk.Label(box, text=name, fg=T.MUTED, font=T.FONT_SMALL, anchor="w").pack(side="left", padx=(0, 4))
                cv = tk.Canvas(box, width=LEVEL_W, height=LEVEL_H, bg=T.TROUGH, highlightthickness=0)
                cv.pack(side="left", padx=(0, 10))
                cells[name] = (cv, cv.create_rectangle(0, 0, 0, LEVEL_H, fill=T.OVERLAY, width=0))
            self.rows[r.id] = cells
            return
        if r.kind == "info":
            tk.Label(tab, text=INFO_TEXT.get(r.id, ""), fg=T.MUTED, font=T.FONT_SMALL, anchor="w").grid(
                row=row, column=1, columnspan=4, sticky="w", padx=padx, pady=pady)
            self.rows[r.id] = cells
            return
        cells["pill"] = self.pill(tab, r.id, with_dose=False)
        cells["pill"].grid(row=row, column=1, sticky="w", padx=padx, pady=pady)
        level = tk.Canvas(tab, width=LEVEL_W, height=LEVEL_H, bg=T.TROUGH, highlightthickness=0)
        level.grid(row=row, column=2, sticky="w", padx=padx, pady=pady)
        cells["bar"] = level.create_rectangle(0, 0, 0, LEVEL_H, fill=T.OVERLAY, width=0)
        cells["level"] = level
        _src, dose = self.vars(r.id)
        scale = compact_scale(tab, rt.DOSE_MIN, rt.DOSE_MAX, 0.05, dose, 90)
        scale.grid(row=row, column=3, sticky="w", padx=padx, pady=pady)
        cells["scales"] = [w for w in (scale, *scale.winfo_children()) if w.winfo_class() == "Scale"]
        reset = tk.Button(tab, text="↺", width=2, command=lambda rid=r.id: self.reset([rid]), font=T.FONT_SMALL)
        reset.grid(row=row, column=4, sticky="w", padx=padx, pady=pady)
        for w in (label, level, scale, reset):
            w.bind("<Enter>", lambda _e, rid=r.id: self.set_hover(rid), add="+")
        self.rows[r.id] = cells
        self.paint(r.id)

    def set_hover(self, rid: str) -> None:
        if self.hover != rid:
            self.hover = rid
            self.draw_spectrum()

    @staticmethod
    def _x(hz: float) -> float:
        lo, hi = rt.SPECTRUM_HZ
        return SPEC_W * (math.log10(hz) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))

    def draw_spectrum(self) -> None:
        """Le spectre 20 Hz - 20 kHz ; la ligne survolee y surligne sa plage, ou dit que sa source est un evenement (kick, grille...)."""
        cv = self.spectrum
        if cv is None:
            return
        try:
            cv.delete("all")
        except tk.TclError:
            self.spectrum = None
            return
        base = SPEC_H - 12
        for hz, text in ((20, "20"), (200, "200"), (2000, "2k"), (20000, "20k")):
            x = min(max(self._x(hz), 8), SPEC_W - 10)
            cv.create_line(x, base, x, base + 3, fill=T.LINE)
            cv.create_text(x, SPEC_H - 4, text=text, fill=T.FAINT, font=T.FONT_SMALL)
        cv.create_line(0, base, SPEC_W, base, fill=T.LINE)
        rid = self.hover
        if rid is None or rt.BY_ID[rid].kind == "info":
            cv.create_text(SPEC_W / 2, base / 2, text="survole une ligne pour voir ce qu'elle ecoute", fill=T.FAINT, font=T.FONT_SMALL)
            return
        src, _dose = self.route(rid)
        shown = src
        layer = rt.BY_ID[rid].layer
        on_bg = layer != "logo" or float(self.c.params.get("fx_link", 1.0)) >= 0.5      # lie, tout le logo ecoute la source du fond (comme le rendu)
        status = getattr(getattr(self.c, "s", None), "status", None) or {}
        resolved = (status.get("routes_now") or {}).get(rid)
        if src == "auto" and resolved is not None:
            shown = resolved[0]                         # la source qu'Auto a choisie pour cette ligne, publiee par le rendu
        else:
            if src == rt.INHERIT:
                shown = "tout" if layer is None else self.c.params.get("src_bg" if on_bg else "src_logo", "tout")
            if shown == "auto":                         # la source qu'Auto a choisie pour la couche, publiee par le rendu (s.status["sources"])
                sources = status.get("sources")
                shown = sources[0 if on_bg else 1] if sources else "tout"
        rng = rt.source_range_hz(shown)
        name = f"{rt.BY_ID[rid].label} <- {rt.source_label(src)}" + (f" ({rt.source_label(shown)})" if src == rt.INHERIT else "")
        if rng is not None:
            x0, x1 = self._x(rng[0]), self._x(rng[1])
            cv.create_rectangle(x0, 4, x1, base, fill=T.OVERLAY, outline="", stipple="gray50")
            cv.create_text(SPEC_W / 2, 9, text=name, fill=T.FG, font=T.FONT_SMALL)
        else:
            cv.create_text(SPEC_W / 2, base / 2, text=name + " : evenement, pas une bande", fill=T.FG, font=T.FONT_SMALL)

    def refresh(self) -> None:
        """Temoins de niveau (source resolue publiee par le rendu) et grisage des lignes (effet coupe, reaction a 0)."""
        status = getattr(getattr(self.c, "s", None), "status", None) or {}
        now = status.get("routes_now") or {}
        levels = status.get("levels_now") or {}                  # niveau de toutes les lignes, y compris celles qui heritent de la couche (#376)
        for rid, cells in self.rows.items():
            bar = cells.get("bar")
            if bar is not None:
                level = float(now[rid][1]) if rid in now else float(levels.get(rid, 0.0))
                try:
                    cells["level"].coords(bar, 0, 0, LEVEL_W * min(max(level, 0.0), 1.0), LEVEL_H)
                except tk.TclError:
                    continue
        noise = status.get("noise") or {}
        for rid, source in NOISE_ROWS.items():
            for name, level in zip(("swell", "hit"), noise.get(source, (0.0, 0.0))):
                cv, bar = (self.rows.get(rid) or {}).get(name, (None, None))
                if cv is not None:
                    try:
                        cv.coords(bar, 0, 0, LEVEL_W * min(max(float(level), 0.0), 1.0), LEVEL_H)
                    except tk.TclError:
                        break
        for rid in list(self.pills):
            self.paint(rid)


def install(c) -> Routing:
    return Routing(c)


def stub_context(params: dict, status: dict | None = None):
    """Contexte minimal (tests) : variables liees a `params` comme `gl_gui.bind_param`."""
    synced: dict = {}

    def bind_param(key, var, conv=float):
        synced[key] = var

        def on_write(*_a):
            try:
                params[key] = conv(var.get())
            except (ValueError, tk.TclError):
                pass
        var.trace_add("write", on_write)

    return types.SimpleNamespace(params=params, synced=synced, bind_param=bind_param, Tooltip=None,
                                 s=types.SimpleNamespace(status=status if status is not None else {}), ui_every=lambda *a, **k: None)
