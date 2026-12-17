"""Curseur « fader metal » (#403) : un `Canvas` qui remplace `tk.Scale` avec la meme interface.

Une ligne = une plaque en relief (filet clair en haut, sombre en bas), une rainure creusee, un capuchon a quatre bandes de gris avec un trait central a la
couleur de la zone (`skin.accent_for`), un repere de la valeur par defaut, et a droite un afficheur a verre fume (cadre metal, valeur en chasse fixe, voyant
d'automation). Tout est rectangle, ligne, ovale ou texte : ni image, ni degrade, ni trait oblique. Les maths (pas, bornes, position, texte) sont dans
`core/faderscale.py`. Spec : docs/plans/2026-12-16-curseurs-fader-403-design.md ; fiche : docs/fonctions/gui.md (section Curseurs).

Interface de `tk.Scale` reprise (le sous-ensemble utilise par le programme et par audio2wave) : `from_`, `to`, `resolution`, `orient` (horizontal seul),
`variable`, `length`, `showvalue`, `command`, `state`, `get()`, `set()`, `configure` / `cget` ; les options de style (`width`, `sliderlength`, `bg`, `fg`,
`troughcolor`, `bd`...) sont acceptees et ignorees : le style est celui du fader. Nouveautes : `default` (repere et double-clic) et `bind_auto(var, toggle)`
(voyant d'automation). `winfo_class()` rend « Scale » (les verifications et le grisage par classe continuent de marcher).
"""
from __future__ import annotations

import contextlib
import tkinter as tk

import skin
import theme as T
from core import faderscale as fs

FADER_H = T.FADER_H
GAP, READOUT_W = T.FADER_GAP, T.FADER_READOUT_W
CAP_W, CAP_H = T.FADER_CAP_W, T.FADER_CAP_H
MARGIN = 8                       # entre le bord de la plaque et la rainure
LED_R = 3
DOUBLE_MS = 250                  # #409 : delai avant d'ouvrir l'editeur au clic sur l'afficheur (un double-clic l'annule)
REPEAT_DELAY_MS, REPEAT_MS = 300, 100      # clic dans la rainure maintenu : repetition comme tk.Scale
HOVER_LIGHTEN = 0.10
IGNORED = ("width", "sliderlength", "bd", "borderwidth", "bg", "background", "fg", "foreground", "troughcolor", "highlightthickness", "highlightbackground",
           "highlightcolor", "activebackground", "sliderrelief", "relief", "label", "tickinterval", "bigincrement", "digits", "repeatdelay", "repeatinterval", "font")
OWN = ("from_", "to", "resolution", "orient", "variable", "length", "showvalue", "command", "state", "default", "readout", "stretch")


class FaderScale(tk.Canvas):
    def __init__(self, master=None, **kw) -> None:
        own = {"from_": 0.0, "to": 100.0, "resolution": 1.0, "orient": "horizontal", "variable": None, "length": 120, "showvalue": True,
               "command": None, "state": "normal", "default": None, "readout": None, "stretch": False}
        for key in OWN:
            if key in kw:
                own[key] = kw.pop(key)
        self._ignored = {k: kw.pop(k) for k in list(kw) if k in IGNORED}
        try:
            self._bg = str(master.cget("bg"))
        except (AttributeError, tk.TclError):
            self._bg = T.PANEL
        length = max(int(own["length"]), 2 * MARGIN + CAP_W + 4)
        self._readout = own["readout"]                            # None : la valeur du curseur ; callable : son texte ; False : pas d'afficheur (etiquette a part)
        self._has_readout = own["readout"] is not False
        super().__init__(master, width=length + (GAP + READOUT_W if self._has_readout else 0), height=FADER_H, highlightthickness=0, bd=0, bg=self._bg, takefocus=1, **kw)
        self._noskin = True                                       # dessine ici : `skin.apply` n'y touche pas
        self._lo, self._hi, self._step = float(own["from_"]), float(own["to"]), float(own["resolution"])
        self._length, self._show, self._orient = length, own["showvalue"], own["orient"]
        self._min_len, self._stretch = length, bool(own["stretch"])     # #409 : `length` est le minimum ; avec `stretch` la plaque prend la place allouee (jusqu'a MAX_LEN)
        self._cmd, self._state, self._default = own["command"], str(own["state"]), own["default"]
        self._value = self._lo
        self._never_set = True
        self._hover = self._drag = self._focused = False
        self._grab = 0.0
        self._var: tk.Variable | None = None
        self._var_trace: str | None = None
        self._auto_var: tk.Variable | None = None
        self._auto_trace: str | None = None
        self._auto_toggle = None
        self._auto_edit = None
        self._pending: str | None = None          # ouverture de l'editeur en attente (annulee par un double-clic)
        self._trough: tuple[int, float] | None = None     # clic dans la rainure maintenu : (sens, abscisse visee)
        self._trough_after: str | None = None
        self._ids: dict = {}
        self._build()
        if own["variable"] is not None:
            self._bind_var(own["variable"])
        self._bind_events()
        self._paint_all()

    # --- geometrie ---------------------------------------------------------------------------------------------------------------
    def _range(self) -> tuple[int, int]:
        return CAP_W // 2, self._length - CAP_W // 2          # la course entiere, comme tk.Scale (la rainure commence et finit sous le centre du capuchon)

    def x_of(self, frac: float) -> float:
        """Abscisse du centre du capuchon pour une position 0..1 (non bornee : les tests glissent hors de la plaque)."""
        x0, x1 = self._range()
        return x0 + frac * (x1 - x0)

    def _frac_at(self, x: float) -> float:
        x0, x1 = self._range()
        return (x - self._grab - x0) / max(x1 - x0, 1)

    def led_xy(self) -> tuple[int, int] | None:
        if self._auto_var is None or not self._has_readout:
            return None
        return self._length + GAP + READOUT_W - 2 - 6 - LED_R, FADER_H // 2

    # --- items (crees une fois) ---------------------------------------------------------------------------------------------------
    def _build(self) -> None:
        L, H, W = self._length, FADER_H, self._length + GAP + READOUT_W
        ids = self._ids
        self.create_rectangle(0, 0, L, H, fill=T.FADER_PLATE, outline="")
        self.create_line(0, 0, L, 0, fill=T.FADER_HI)
        self.create_line(0, H - 1, L, H - 1, fill=T.FADER_LO)
        y0 = H // 2 - 2
        self.create_rectangle(MARGIN, y0, L - MARGIN, y0 + 5, fill=T.FADER_SLOT, outline="")
        self.create_line(MARGIN, y0, L - MARGIN, y0, fill="#000000")
        self.create_line(MARGIN, y0 + 4, L - MARGIN, y0 + 4, fill=T.FADER_SLOT_LO)
        ids["tint"] = self.create_rectangle(0, 0, 0, 0, fill=T.FADER_SLOT, outline="")          # #409 : la rainure teintee, du debut au capuchon
        ids["tick"] = self.create_rectangle(0, 0, 0, 0, fill=T.FADER_LED_OFF, outline="")
        ids["bands"] = [self.create_rectangle(0, 0, 0, 0, fill=c, outline="") for c in T.FADER_CAP]
        ids["edge"] = self.create_rectangle(0, 0, 0, 0, outline=T.FADER_CAP_EDGE)
        ids["line"] = self.create_rectangle(0, 0, 0, 0, outline="")
        if not self._has_readout:
            return
        bx0, bx1 = L + GAP, W
        self.create_rectangle(bx0, 0, bx1, H, fill=T.FADER_PLATE, outline="")
        self.create_line(bx0, H - 1, bx0, 0, bx1 - 1, 0, fill=T.FADER_HI)
        self.create_line(bx0, H - 1, bx1 - 1, H - 1, bx1 - 1, 0, fill=T.FADER_LO)
        gx0, gx1, gy0, gy1 = bx0 + 2, bx1 - 2, 2, H - 2
        self.create_rectangle(gx0, gy0, gx1, gy1, fill=T.FADER_GLASS, outline="")
        self.create_line(gx0, gy1 - 1, gx0, gy0, gx1 - 1, gy0, fill=T.FADER_GLASS_HI)
        self.create_line(gx0, gy1 - 1, gx1 - 1, gy1 - 1, gx1 - 1, gy0, fill=T.FADER_GLASS_LO)
        ids["text"] = self.create_text(gx1 - 8 - 2 * LED_R - 4, H // 2, anchor="e", font=T.FADER_FONT, text="")
        lx, ly = W - 2 - 6 - LED_R, H // 2
        ids["led"] = self.create_oval(lx - LED_R, ly - LED_R, lx + LED_R, ly + LED_R, fill=T.FADER_LED_OFF, outline="", state="hidden")

    def _accent(self) -> str:
        try:
            return skin.accent_for(self)
        except tk.TclError:
            return T.LIVE

    def _enabled(self) -> bool:
        return self._state != "disabled"

    def default_lit(self) -> bool:
        return (self._default is not None and self._enabled()
                and abs(fs.frac_of(self._value, self._lo, self._hi) - fs.frac_of(self._default, self._lo, self._hi)) <= 0.02)

    def led_on(self) -> bool:
        if self._auto_var is None:
            return False
        try:
            return bool(self._auto_var.get())
        except (tk.TclError, ValueError):
            return False

    def readout_text(self) -> str:
        if callable(self._readout):
            try:
                return str(self._readout())
            except (tk.TclError, ValueError, TypeError):
                return ""
        return fs.format_value(self._value, self._step, fs.digits_for(self._lo, self._hi))

    def refresh(self) -> None:
        """Repeint (le texte vient d'ailleurs que de la valeur du curseur : variable de reglage, courbe de reponse...)."""
        self._paint_all()

    def _paint_value(self) -> None:
        """Ce qui bouge avec la valeur : capuchon, trait central, repere du defaut, texte."""
        try:
            ids, H = self._ids, FADER_H
            dis, accent = not self._enabled(), self._accent()
            col = T.FAINT if dis else accent
            cx = round(self.x_of(fs.frac_of(self._value, self._lo, self._hi)))
            top, band = (H - CAP_H) // 2, CAP_H // 4
            for i, item in enumerate(ids["bands"]):
                self.coords(item, cx - CAP_W // 2, top + i * band, cx + CAP_W // 2, top + (i + 1) * band)
            self.coords(ids["edge"], cx - CAP_W // 2, top, cx + CAP_W // 2, top + CAP_H - 1)
            self.coords(ids["line"], cx - 1, top + 2, cx + 1, top + CAP_H - 3)
            y0 = H // 2 - 2
            self.coords(ids["tint"], MARGIN, y0 + 1, max(cx, MARGIN), y0 + 4)
            self.itemconfigure(ids["tint"], fill=fs.blend(T.FAINT if dis else accent, T.FADER_SLOT, T.FADER_TINT_SLOT / (2 if dis else 1)))
            self.itemconfigure(ids["line"], fill=T.FG if self._drag and not dis else col)
            if "text" in ids:
                self.itemconfigure(ids["text"], text=self.readout_text(), fill=T.FAINT if dis else T.FG)         # #423 : valeur blanche (grise si le curseur est desactive)
            if self._default is None:
                self.itemconfigure(ids["tick"], state="hidden")
            else:
                dx = round(self.x_of(fs.frac_of(self._default, self._lo, self._hi)))
                self.coords(ids["tick"], dx - 1, y0 - 6, dx + 1, y0 - 1)
                self.itemconfigure(ids["tick"], state="normal", fill=col if self.default_lit() else T.FADER_LED_OFF)
        except tk.TclError:
            pass

    def _paint_all(self) -> None:
        """Tout ce qui depend de l'etat : couleurs du capuchon (survol, grise), voyant (le focus ne se dessine plus, #409)."""
        try:
            ids = self._ids
            dis, accent = not self._enabled(), self._accent()
            for item, color in zip(ids["bands"], T.FADER_CAP):
                self.itemconfigure(item, fill=T.lighten(color, HOVER_LIGHTEN) if (self._hover and not dis) else color)
            if "led" not in ids or self._auto_var is None:
                if "led" in ids:
                    self.itemconfigure(ids["led"], state="hidden")
            else:
                self.itemconfigure(ids["led"], state="normal", fill=(T.FAINT if dis else accent) if self.led_on() else T.FADER_LED_OFF)
            self._paint_value()
        except tk.TclError:
            pass

    # --- valeur ----------------------------------------------------------------------------------------------------------------------
    def _text_of(self, value: float) -> str:
        return f"{value:.{fs.decimals_of(self._step)}f}"

    def _apply(self, value, call: bool = True, write: bool = True) -> None:
        v = fs.snap(value, self._lo, self._hi, self._step)
        if v == self._value and not self._never_set:
            return
        self._never_set = False
        self._value = v
        if write and self._var is not None:
            try:
                self._var.set(int(v) if fs.decimals_of(self._step) == 0 else v)
            except tk.TclError:
                pass
        self._paint_value()
        if call and self._cmd is not None:
            self._cmd(self._text_of(v))

    def get(self):
        return int(round(self._value)) if fs.decimals_of(self._step) == 0 else float(self._value)

    def set(self, value) -> None:
        self._apply(value, call=self.winfo_ismapped())      # comme tk.Scale : la commande part quand le curseur est affiche

    def _bind_var(self, var: tk.Variable) -> None:
        self._unbind_var()
        self._var = var
        self._var_trace = var.trace_add("write", self._on_var)
        self._on_var()

    def _unbind_var(self) -> None:
        if getattr(self, "_var", None) is not None and self._var_trace is not None:
            try:
                self._var.trace_remove("write", self._var_trace)
            except (tk.TclError, ValueError):
                pass
        self._var, self._var_trace = None, None

    def _on_var(self, *_a) -> None:
        if not self.winfo_exists():
            return
        try:
            raw = self._var.get()
        except (tk.TclError, ValueError):
            raw = self._lo
        self._apply(raw, call=False, write=False)      # la variable est deja a jour : on ne la reecrit pas (pas de va-et-vient)

    def bind_auto(self, var: tk.Variable, toggle, edit=None) -> None:
        """Voyant d'automation : reflete `var` (allume = automation active). Sur tout le rectangle de la valeur (#409) : un clic appelle `edit()` (ouvre l'editeur de courbe)
        apres DOUBLE_MS, un double-clic appelle `toggle()` (qui bascule la meme variable) : il coupe l'automation active et reactive celle qui est coupee (#417)."""
        self._unbind_auto()
        self._auto_var, self._auto_toggle, self._auto_edit = var, toggle, edit
        self._auto_trace = var.trace_add("write", lambda *_a: self._paint_all() if self.winfo_exists() else None)
        self._paint_all()

    def _unbind_auto(self) -> None:
        if getattr(self, "_auto_var", None) is not None and self._auto_trace is not None:
            try:
                self._auto_var.trace_remove("write", self._auto_trace)
            except (tk.TclError, ValueError):
                pass
        self._cancel_pending()
        self._auto_var, self._auto_trace, self._auto_toggle, self._auto_edit = None, None, None, None

    # --- souris et clavier -----------------------------------------------------------------------------------------------------------
    def _bind_events(self) -> None:
        self.bind("<ButtonPress-1>", self.on_press)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<ButtonRelease-1>", self.on_release)
        self.bind("<Double-Button-1>", self.on_double)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind(seq, self.on_wheel)
        self.bind("<Key>", self.on_key)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: (self._set_hover(False), self._set_cursor(False)))
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Map>", lambda _e: self._paint_all())
        self.bind("<Motion>", self._on_motion)
        if self._stretch:
            self.bind("<Configure>", self._on_configure)

    def _set_hover(self, on: bool) -> None:
        if self._hover != on:
            self._hover = on
            self._paint_all()

    def _set_focus(self, on: bool) -> None:
        if self._focused != on:
            self._focused = on
            self._paint_all()

    def drawn_width(self) -> int:
        """Largeur de ce qui est dessine : plaque (+ afficheur). Un fader etire (`stretch`) est plus large que cela (plafond MAX_LEN) : la zone vide a droite n'est pas a lui (#416)."""
        return self._length + (GAP + READOUT_W if self._has_readout else 0)

    def in_readout(self, x: float) -> bool:
        """Dans le rectangle de l'afficheur (cadre compris), a droite de la plaque (#409), pas au-dela (zone vide du widget etire, #416)."""
        return self._has_readout and self._length + GAP <= x <= self.drawn_width()

    def _clickable(self, x: float) -> bool:
        return self._enabled() and self.in_readout(x) and (self._auto_edit is not None or self._auto_toggle is not None)

    def _set_cursor(self, hand: bool) -> None:
        try:
            if (super().cget("cursor") == "hand2") != hand:
                super().configure(cursor="hand2" if hand else "")
        except tk.TclError:
            pass

    def _on_motion(self, event) -> None:
        self._set_cursor(self._clickable(event.x))

    def _cancel_pending(self) -> None:
        if getattr(self, "_pending", None) is not None:
            try:
                self.after_cancel(self._pending)
            except (tk.TclError, ValueError):
                pass
            self._pending = None

    def _open_edit(self) -> None:
        self._pending = None
        if self._auto_edit is not None and self.winfo_exists():
            self._auto_edit()

    def _stop_trough(self) -> None:
        if getattr(self, "_trough_after", None) is not None:
            try:
                self.after_cancel(self._trough_after)
            except (tk.TclError, ValueError):
                pass
        self._trough, self._trough_after = None, None

    def _trough_step(self, first: bool = False) -> None:
        """Clic dans la rainure, hors du capuchon : un pas vers le clic, repete tant que le bouton est tenu, jusqu'a l'atteindre (comme tk.Scale)."""
        self._trough_after = None
        if self._trough is None or not self._enabled():
            return
        direction, target = self._trough
        cx = self.x_of(fs.frac_of(self._value, self._lo, self._hi))
        if (direction > 0 and cx >= target) or (direction < 0 and cx <= target):
            self._trough = None
            return
        self._apply(fs.nudge(self._value, self._lo, self._hi, self._step, direction))
        self._trough_after = self.after(REPEAT_DELAY_MS if first else REPEAT_MS, self._trough_step)

    def on_press(self, event) -> None:
        if not self._enabled():
            return
        try:
            self.focus_set()
        except tk.TclError:
            pass
        if self.in_readout(event.x):
            if self._clickable(event.x):
                self._cancel_pending()
                if self._auto_edit is not None:
                    self._pending = self.after(DOUBLE_MS, self._open_edit)
            return
        if event.x > self._length:
            return                                             # l'espace entre la plaque et l'afficheur n'est pas une zone de saisie
        cx = self.x_of(fs.frac_of(self._value, self._lo, self._hi))
        if abs(event.x - cx) <= CAP_W / 2:                     # sur le capuchon : on le tient la ou on l'a pris
            self._grab = event.x - cx
            self._drag = True
            self._apply(fs.value_at(self._frac_at(event.x), self._lo, self._hi, self._step))
            self._paint_value()
            return
        self._stop_trough()                                    # dans la rainure : un pas vers le clic (le curseur ne saute plus, #409 : comme avant #403)
        self._trough = (1 if event.x > cx else -1, float(event.x))
        self._trough_step(first=True)

    def on_drag(self, event) -> None:
        if self._drag and self._enabled():
            self._apply(fs.value_at(self._frac_at(event.x), self._lo, self._hi, self._step))

    def on_release(self, _event=None) -> None:
        self._stop_trough()
        if self._drag:
            self._drag = False
            self._grab = 0.0
            self._paint_value()

    def on_double(self, event) -> None:
        if not self._enabled():
            return
        if self.in_readout(event.x):
            self._cancel_pending()                              # le premier clic allait ouvrir l'editeur : le double-clic coupe l'automation a la place
            if self._auto_toggle is not None:
                self._auto_toggle()                             # bascule dans les deux sens (#417) : coupe l'automation active, reactive celle qui est coupee (sa courbe est gardee)
            return
        if self._default is None or event.x > self._length:
            return
        self._stop_trough()
        self._apply(self._default)

    # --- etirement (#409) -------------------------------------------------------------------------------------------------------------
    def _on_configure(self, event) -> None:
        if event.widget is not self:
            return
        avail = event.width - (GAP + READOUT_W if self._has_readout else 0)
        new = fs.stretch_length(avail, self._min_len)
        if abs(new - self._length) >= 2 or (new != self._length and new == self._min_len):
            self._length = new
            self._rebuild()

    def _rebuild(self) -> None:
        """Redessine tout pour la longueur courante. La largeur DEMANDEE ne bouge pas : un curseur qui s'allonge ne fait grandir ni sa colonne ni la fenetre."""
        try:
            self.delete("all")
            self._ids = {}
            self._build()
            self._paint_all()
        except tk.TclError:
            pass

    def on_wheel(self, event) -> str | None:
        x = getattr(event, "x", None)
        if x is not None and x > self.drawn_width():
            return None                                          # zone vide a droite (#416) : pas de "break", la molette va au panneau qui defile
        if self._enabled():
            num = getattr(event, "num", 0)
            direction = 1 if num == 4 else -1 if num == 5 else (1 if getattr(event, "delta", 0) > 0 else -1)
            self._apply(fs.nudge(self._value, self._lo, self._hi, self._step, direction, big=bool(getattr(event, "state", 0) & 1)))
        return "break"

    def on_key(self, event) -> str | None:
        if not self._enabled():
            return None
        key, big = getattr(event, "keysym", ""), bool(getattr(event, "state", 0) & 1)
        if key in ("Right", "Up"):
            self._apply(fs.nudge(self._value, self._lo, self._hi, self._step, 1, big=big))
        elif key in ("Left", "Down"):
            self._apply(fs.nudge(self._value, self._lo, self._hi, self._step, -1, big=big))
        elif key == "Prior":
            self._apply(fs.nudge(self._value, self._lo, self._hi, self._step, 1, big=True))
        elif key == "Next":
            self._apply(fs.nudge(self._value, self._lo, self._hi, self._step, -1, big=True))
        elif key == "Home":
            self._apply(self._lo)
        elif key == "End":
            self._apply(self._hi)
        else:
            return None
        return "break"

    # --- interface de tk.Scale ---------------------------------------------------------------------------------------------------------
    def winfo_class(self) -> str:
        return "Scale"

    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        if not kw:
            return super().configure()
        rest = {}
        for key, val in kw.items():
            if key == "from_":
                self._lo = float(val)
            elif key == "to":
                self._hi = float(val)
            elif key == "resolution":
                self._step = float(val)
            elif key == "length":
                self._length = self._min_len = max(int(val), 2 * MARGIN + CAP_W + 4)
                super().configure(width=self._length + (GAP + READOUT_W if self._has_readout else 0))
                self._rebuild()
            elif key == "variable":
                self._bind_var(val) if val is not None else self._unbind_var()
            elif key == "command":
                self._cmd = val
            elif key == "state":
                self._state = str(val)
            elif key == "showvalue":
                self._show = val
            elif key == "orient":
                self._orient = val
            elif key == "default":
                self._default = val
            elif key in IGNORED:
                self._ignored[key] = val
            else:
                rest[key] = val
        if rest:
            super().configure(**rest)
        self._value = fs.snap(self._value, self._lo, self._hi, self._step)
        self._paint_all()

    config = configure

    def _cmd_name(self) -> str:
        # comme tk.Scale : cget("command") rend un nom de commande Tcl (le code et les tests l'appellent par `tk.call`)
        if self._cmd is None:
            return ""
        if getattr(self, "_tcl_name", None) is None:
            self._tcl_name = self.register(lambda v: self._cmd(v) if self._cmd is not None else None)
        return self._tcl_name

    def cget(self, key: str):
        mine = {"from_": self._lo, "to": self._hi, "resolution": self._step, "length": self._length, "showvalue": self._show, "command": self._cmd_name(),
                "state": self._state, "orient": self._orient, "default": self._default, "variable": str(self._var) if self._var is not None else ""}
        if key in mine:
            return mine[key]
        if key in IGNORED:
            return self._ignored.get(key, "")
        return super().cget(key)

    __getitem__ = cget

    def destroy(self) -> None:
        self._unbind_var()
        self._unbind_auto()
        super().destroy()


def panel_scale(master=None, cnf=None, **kw):
    """Remplace `tk.Scale` pour les panneaux d'audio2wave (Live, Ridge, Snap, Sphere), qui creent leurs curseurs eux-memes (#403).
    Valeur affichee (`showvalue`, defaut de tk.Scale) : l'afficheur du fader, et la longueur est reduite de sa largeur pour que la ligne garde sa largeur d'avant ;
    sinon pas d'afficheur. Un echec a la construction retombe sur le curseur Tk d'origine : un panneau ne perd jamais un curseur."""
    options = dict(cnf or {}, **kw)
    show = options.get("showvalue", True)
    try:
        length = int(options.get("length", 100))
        if show:
            options["length"] = max(60, length - GAP - READOUT_W)
        options["showvalue"] = bool(show)
        if not show:
            options["readout"] = False
        return FaderScale(master, **options)
    except Exception:                                         # option inconnue, etc. : le curseur Tk d'origine
        return _NATIVE_SCALE(master, **dict(cnf or {}, **kw))


_NATIVE_SCALE = tk.Scale


def bind_panel_row(row, check, edit_btn, enabled_var, edit) -> None:
    """Crochet `common.AUTOMATION_ROW_HOOK` (#409) : la rangee « ~ » / « ∿ » d'un curseur de panneau (Live, Ridge, Sphere, Snap) disparait, l'afficheur du curseur
    la remplace comme dans l'overlay (clic = editeur de courbe, double-clic = automation coupee, voyant = etat). La rangee reste creee : c'est le modele (case et variable)."""
    holder = row.master
    scale = next((w for w in holder.winfo_children() if isinstance(w, FaderScale) and w._has_readout), None)
    if scale is None:
        return                                            # curseur sans afficheur (ou retombe sur tk.Scale) : la rangee reste visible
    scale.bind_auto(enabled_var, check.invoke, edit=edit)
    row.pack_forget()


@contextlib.contextmanager
def faders_for_panels():
    """Le temps de construire un panneau d'audio2wave, `tkinter.Scale` rend un fader (voir `panel_scale`) et la rangee d'automation de chaque curseur est remplacee par son
    afficheur (`bind_panel_row`) ; tout est remis a la sortie."""
    try:
        import common as a2w_common
    except ImportError:                                   # dossier d'audio2wave absent du chemin (tests purs de la GUI)
        a2w_common = None
    before = tk.Scale
    hook_before = getattr(a2w_common, "AUTOMATION_ROW_HOOK", None)
    tk.Scale = panel_scale
    if a2w_common is not None:
        a2w_common.AUTOMATION_ROW_HOOK = bind_panel_row
    try:
        yield
    finally:
        tk.Scale = before
        if a2w_common is not None:
            a2w_common.AUTOMATION_ROW_HOOK = hook_before
