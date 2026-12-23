"""Fenetre « courbe » des automations de casual-overlay : plus grande, graduee, plus simple a dessiner.

Une seule fenetre (`CurveWindow`) pour TOUTES les courbes du programme :
  * celles de l'overlay et du fond (gestionnaire `CurveManager`, derive de `AutomationManager` d'audio2wave : il ajoute la marque de
    version aux courbes capturees et lit la valeur actuelle dans `params`) ;
  * celles des panneaux Live / Ridge / Sphere (gestionnaires crees par audio2wave : crochet de classe
    `AutomationManager.default_open_editor`) et Snap (son editeur a lui : crochet `audio2wave_snap.CURVE_EDITOR_HOOK`), posees par `install`.
La fenetre ne travaille que sur l'etat d'une courbe, le meme dict partout : `label`, `lo`, `hi`, `enabled` (BooleanVar), `points`
(liste 0..1), `period` (DoubleVar, secondes), `start` (time.monotonic du debut du cycle), `editor`. Le bas de la courbe = 0 % du curseur
(`lo`), le haut = 100 % (`hi`). Elle ne pose jamais `state["canvas"]` : l'ancien trace d'audio2wave n'y dessine donc jamais ; elle se
redessine seule quand les points changent ailleurs (preset charge, tirage).

Trois GESTES (#349) pour l'overlay et le fond (les panneaux d'audio2wave n'ont que le premier : leur moteur ne sait rien d'autre) :
Free loop (secondes), Bars loop (N mesures cale sur le « 1 »), Phrase hit (creneau de fin de phrase). Le geste n'est jamais stocke : il se
deduit de l'entree (`core.automation.gesture_of`). Chaque geste n'affiche que SES reglages, dans des cadres de hauteur fixe (la fenetre ne
change pas de taille d'un geste a l'autre).
"""
from __future__ import annotations

import time
import tkinter as tk

import faderscale
import skin
import theme as T
from core.automation import AUTOMATION_SPECS, CURVE_VERSION, GATE_LASTS, GATE_PHRASES, GESTURES, POINTS_MAX, POINTS_MIN, clean_gate, gesture_of, merge_fields, resample_points
from core.automation import cycle_range, cycle_to_pos, pos_to_cycle
from core import curvelib
from core.automod import Envelope, apply_mod, clean_mod, clean_trigger, envelope_value, loop_value
from core.barclock import gate_value
from core.labels import label as ui_name

BARS_CHOICES = (("1/4", 0.25), ("1/2", 0.5), ("1", 1.0), ("2", 2.0), ("4", 4.0), ("8", 8.0), ("16", 16.0), ("32", 32.0))   # longueurs de tour proposees (#266)
GATE_LAST_TEXT = dict(zip(GATE_LASTS, ("last beat", "last 2 beats", "last bar", "last 2 bars", "last 4 bars")))
GESTURE_TEXT = {
    "sec": "Une courbe qui tourne en N secondes, sans lien avec la musique. Pour une derive lente.",
    "bars": "Un tour = N mesures, cale sur le « 1 » de la grille et qui suit le BPM. Pour une pulsation ou une montee.",
    "gate": "Coup de fin de phrase : glisse les deux lignes, croise-les pour inverser.",
    "evt": "L'enveloppe joue une fois par evenement (kick, drop...), puis garde son dernier point.",
}
TRIGGER_CHOICES = (("kick", "curve.kick"), ("drop", "curve.drop"), ("build", "curve.build_up"), ("snare", "curve.snare"))
MOD_SOURCE_CHOICES = (("off", "curve.off"), ("basses", "curve.bass"), ("mediums", "curve.mids"), ("aigus", "curve.highs"), ("kick", "curve.kick"),
                      ("frappes", "curve.hits"), ("hats", "curve.hats"), ("snare", "curve.snare"), ("tout", "curve.all"))
MOD_MODE_CHOICES = (("mul", "curve.multiply"), ("add", "curve.add"))
MOD_NOTE = "Phrase hit n'est pas module : un creneau reste net. La modulation choisie est gardee pour les autres gestes."
LENGTH_CHOICES = (0.25, 0.5, 1.0, 2.0, 4.0)       # durees de l'enveloppe On event (secondes) ; core.automod accepte toute duree de 0,1 a 8 s
GRID_CHOICES = (("beat", "1 per beat"), ("half", "2 per beat"), ("free", "Free"))   # aimantation des points a la grille des temps (Bars loop)
POINT_CHOICES = (12, 24, 48)
STAIRS_CHOICES = ((3, False), (4, False), (6, False), (8, False), (4, True))        # (marches, descendant) : menu « Stairs » de la rangee SHAPE (#383)
PULSES_CHOICES = ((2, 0.5), (4, 0.5), (8, 0.5), (4, 0.25), (4, 0.75), (8, 0.25))      # (creneaux par tour, rapport cyclique) : menu « Pulses »
HANDLE_MAX = 48                                  # au-dela, seule la poignee survolee est dessinee
GATE_NOTE = "Phrase hit : glisse la ligne basse (pendant la phrase) et la ligne haute (sur sa fin). Croise-les pour inverser le coup. Double-clic sur une ligne = retour a 0 ou 100 %."
GATE_READOUT = "Glisse les lignes bas et haut ; croise-les pour inverser le coup."
GATE_SNAPS = (0.0, 0.5, 1.0)          # aimantation des lignes de niveau (Maj la desactive)
GATE_SNAP_DIST = 0.025                # ... a +-2,5 % de la plage
GATE_GRAB_PX = 10                     # zone de prise d'une ligne, en pixels
CANVAS_W, CANVAS_H = 560, 200
KICKER_W = 11                  # largeur (caracteres) de la colonne des libelles : « AUDIO MOD » (9 lettres, police des libelles) tient en entier
PAD_L, PAD_R, PAD_T, PAD_B = 84, 16, 14, 14      # marges du trace dans le canevas (graduations a gauche)
HANDLE_R = 5                                     # rayon d'une poignee (6 au survol / pendant le glisser)
LIVE_MS = 100                                    # rafraichissement : valeur actuelle, points changes ailleurs
GRID_STEPS = (0, 25, 50, 75, 100)
SPEED_LEN = 320
IDLE_TEXT = "Clique ou glisse dans le cadre pour dessiner la courbe."
AUDIO_READER = None                              # callable() -> {"levels": ..., "events": ...} | None : niveaux et evenements du moteur, poses par gl_gui (panneaux d'audio2wave)
CLIPBOARD: dict | None = None                    # presse-papier de courbe (Copy / Paste) : en memoire seulement, partage par toutes les fenetres


def _mix(a: str, b: str, t: float) -> str:
    """Couleur entre `a` (t = 0) et `b` (t = 1)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def value_text(value: float, lo: float, hi: float) -> str:
    """Valeur d'un reglage, avec le nombre de decimales qui convient a sa plage (virgule francaise)."""
    span = abs(hi - lo)
    digits = 3 if span <= 0.1 else 2 if span <= 10 else 0
    return f"{value:.{digits}f}".replace(".", ",")


def grid_marks(gesture: str, bars: float, phrase: int, period: float) -> list[tuple[float, bool, str]]:
    """Reperes verticaux du trace : (fraction 0..1 de la largeur, repere fort, etiquette). Bars loop : un par temps, fort a chaque mesure ;
    Phrase hit : un par mesure de la phrase ; Free loop : quatre reperes etiquetes en secondes. Le dernier repere (la fin du tour) n'est pas etiquete."""
    if gesture == "bars":
        beats = max(1, round(float(bars) * 4))
        return [(i / beats, i % 4 == 0, f"bar {i // 4 + 1}" if i % 4 == 0 and i < beats else "") for i in range(beats + 1)]
    if gesture == "gate":
        return [(i / phrase, i in (0, phrase), f"bar {i + 1}" if i < phrase else "") for i in range(phrase + 1)]
    return [(i / 4, i in (0, 4), f"{period * i / 4:g} s" if i < 4 else "") for i in range(5)]


def entry_of_state(state: dict) -> dict | None:
    """La courbe d'un etat sous la forme d'une entree de bibliotheque (points, periode et, pour l'overlay / le fond, unite, tour, creneau ; jamais enabled ni offset)."""
    raw: dict = {"points": list(state["points"]), "period": float(state["period"].get())}
    if state.get("mod"):
        raw["mod"] = dict(state["mod"])
    if state.get("trigger"):
        raw["trigger"] = dict(state["trigger"])
    if "unit" in state:
        raw["unit"], raw["bars"] = state["unit"].get(), float(state["bars"].get())
        if state.get("gate"):
            raw["gate"] = dict(state["gate"])
    return curvelib.clean_entry(raw)


def apply_entry(state: dict, entry: dict, hooks: bool = False) -> bool:
    """Pose une entree de bibliotheque sur un etat : la forme ET le geste, sans toucher a `enabled` ni a `offset`. Un etat de panneau d'audio2wave (sans unite)
    ne recoit que les points (re-echantillonnes a sa longueur) et la periode : ni mesures ni creneau, son moteur ne les joue pas ; un declencheur (On event) et
    une modulation audio seulement si le crochet `value_hook` est pose (`hooks`). Une modulation absente de l'entree laisse celle en place."""
    entry = curvelib.clean_entry(entry)
    if entry is None:
        return False
    if "unit" not in state and (entry.get("gate") or entry.get("unit") == "bars" or (entry.get("trigger") and not hooks)):
        return False                                             # un panneau ne joue ni mesures ni creneau : rien n'est colle plutot qu'une courbe qui ne fait pas ce qu'elle montre
    if "unit" in state:
        state["points"] = list(entry["points"])
        gate = entry.get("gate")
        state["gate"] = dict(gate) if gate else None
        state["unit"].set("bars" if gate or entry.get("unit") == "bars" else "s")
        if gate:
            state["bars"].set(float(gate["phrase"]))
        elif "bars" in entry:
            state["bars"].set(entry["bars"])
    else:
        state["points"] = resample_points(entry["points"], len(state["points"]))
    if "unit" in state or hooks:
        state["trigger"] = dict(entry["trigger"]) if entry.get("trigger") else None
        if entry.get("mod"):
            state["mod"] = dict(entry["mod"])
    if "period" in entry:
        state["period"].set(entry["period"])
    return True


def invert_points(points) -> list[float]:
    """La courbe a l'envers (haut <-> bas)."""
    return [1.0 - float(p) for p in points]


def stretch_points(points) -> list[float]:
    """La courbe etiree de 0 a 100 % (sa forme est gardee) ; une courbe plate ne bouge pas."""
    lo, hi = min(points), max(points)
    if hi - lo < 1e-6:
        return [float(p) for p in points]
    return [(float(p) - lo) / (hi - lo) for p in points]


def curve_fraction(state: dict, now: float, min_period: float) -> float | None:
    """Ou en est la courbe (0..1) a l'instant `now`, comme la fait avancer audio2wave ; None si elle est coupee."""
    if not state["enabled"].get() or not state["points"]:
        return None
    period = max(min_period, float(state["period"].get()))
    n = len(state["points"])
    pos = (((now - state["start"]) / period) % 1.0) * n
    i0, frac = int(pos) % n, pos - int(pos)
    a, b = state["points"][i0], state["points"][(i0 + 1) % n]
    return a + (b - a) * frac


class CurveWindow:
    """La fenetre d'edition d'UNE courbe. `value_reader(attr)` (facultatif) : valeur actuelle du reglage ; sans lui, elle est calculee
    depuis la courbe (horloge d'audio2wave)."""

    def __init__(self, root, state: dict, attr: str, live, accent: str, tooltip_cls, value_reader=None) -> None:
        self.root, self.state, self.attr, self.live = root, state, attr, live
        self.accent, self.Tooltip, self.value_reader = accent, tooltip_cls, value_reader
        self.has_unit = "unit" in state          # courbe de l'overlay / du fond : tous les gestes ; un panneau d'audio2wave : Free loop (et On event si le crochet est pose)
        self.has_hook = getattr(getattr(live, "AutomationManager", None), "value_hook", None) is not None      # le panneau sait jouer On event et la modulation audio
        self.can_events = self.has_unit or self.has_hook
        if self.can_events:
            state.setdefault("trigger", None)
            state.setdefault("mod", None)
        self.gestures = tuple(g for g in GESTURES if g == "sec" or (g in ("bars", "gate") and self.has_unit) or (g == "evt" and self.can_events))
        self.memo = {"phrase": 8, "last": 2.0, "low": 0.0, "high": 1.0}   # derniere phrase / partie haute / niveaux choisis : revenir a Phrase hit les retrouve
        self._gate_drag: str | None = None        # ligne de niveau saisie ("low" / "high") pendant un glisser
        self.gate_hot: str | None = None          # ligne de niveau sous la souris
        self.memo_trigger = {"src": "kick", "length": 0.5, "retrigger": False}      # dernier declencheur : revenir a On event le retrouve
        self.memo_mod = {"src": "basses", "mode": "mul", "depth": 0.5}              # derniere modulation choisie (reprise quand on active une source)
        self._lock = False                       # vrai pendant sync_ui : les curseurs ne rappellent pas leur commande
        self.trigger_buttons: dict[str, tk.Radiobutton] = {}
        self.length_buttons: dict[float, tk.Radiobutton] = {}
        self.mod_src_buttons: dict[str, tk.Radiobutton] = {}
        self.mod_mode_buttons: dict[str, tk.Radiobutton] = {}
        self.mod_frames: dict[str, tk.Frame] = {}
        self.hot: int | None = None            # point sous la souris
        self.last: tuple[int, float] | None = None   # dernier point peint pendant un glisser
        self.live_y: float | None = None
        self.phase: float | None = None        # ou en est la courbe dans son tour (curseur de lecture), None si on ne le sait pas
        self.drawn: tuple | None = None        # points du dernier dessin (detecte un changement fait ailleurs)
        self.after_id = None
        self.gesture_buttons: dict[str, tk.Radiobutton] = {}
        self.fields: dict[str, tk.Frame] = {}
        self.tools: dict[str, tk.Frame] = {}
        self.loop_buttons: dict[float, tk.Radiobutton] = {}
        self.phrase_buttons: dict[int, tk.Radiobutton] = {}
        self.hit_buttons: dict[float, tk.Radiobutton] = {}
        self.clock_labels: list[tk.Label] = []
        self.grid_buttons: dict[str, tk.Radiobutton] = {}
        self.points_buttons: dict[int, tk.Radiobutton] = {}
        self._grid_cache: tuple[list[float], tuple[float, ...]] | None = None   # (courbe d'origine, courbe obtenue) de la derniere grille appliquee
        self.grid_mode = "free"                  # aimantation des points aux temps (Bars loop) : "beat", "half" ou "free" (le nombre de points choisi)
        self._build()

    # ---- geometrie du trace
    @staticmethod
    def x_of(i: int, n: int, loop: bool = True) -> float:
        """Position d'un point : a la phase i / n pour une courbe bouclee (le dernier rejoint le premier), de bord a bord pour l'enveloppe ouverte de On event."""
        return PAD_L + i * (CANVAS_W - PAD_L - PAD_R) / max(n if loop else n - 1, 1)

    @staticmethod
    def y_of(v: float) -> float:
        return PAD_T + (1.0 - v) * (CANVAS_H - PAD_T - PAD_B)

    @staticmethod
    def v_at(y: float) -> float:
        return min(max(1.0 - (y - PAD_T) / (CANVAS_H - PAD_T - PAD_B), 0.0), 1.0)

    @staticmethod
    def index_at(x: float, n: int, loop: bool = True) -> int:
        return max(0, min(n - 1, round((x - PAD_L) * (n if loop else n - 1) / (CANVAS_W - PAD_L - PAD_R))))

    def _loop(self) -> bool:
        return self.gesture() != "evt"

    # ---- geste
    def gesture(self) -> str:
        """Geste de la courbe, deduit de son etat (jamais stocke)."""
        if not self.has_unit:
            return "evt" if self.can_events and self.state.get("trigger") else "sec"
        return gesture_of({"unit": self.state["unit"].get(), "gate": self.state.get("gate"), "trigger": self.state.get("trigger")})

    def set_gesture(self, name: str) -> None:
        """Passe la courbe au geste `name` : ecrit les champs du nouveau geste et retire ceux de l'ancien. `points` et `offset` ne sont jamais touches."""
        state = self.state
        if name not in self.gestures:
            return
        before = self.gesture()
        if before == "evt" and state.get("trigger"):
            self.memo_trigger = dict(state["trigger"])              # le declencheur de On event survit a un passage par un autre geste
        if self.can_events:
            state["trigger"] = dict(self.memo_trigger) if name == "evt" else None
        if not self.has_unit:
            self.sync_ui()
            return
        if before == "bars":
            self.memo["bars"] = float(state["bars"].get())          # le tour de Bars loop survit a un passage par Phrase hit
        if name == "gate":
            phrase, last = int(self.memo["phrase"]), float(self.memo["last"])
            state["gate"] = self._gate_dict(phrase, last)
            state["unit"].set("bars")
            state["bars"].set(float(phrase))
        elif name == "bars":
            state["gate"] = None
            state["unit"].set("bars")
            if before == "gate" and "bars" in self.memo:
                state["bars"].set(float(self.memo["bars"]))
            self._apply_grid()
        else:                                                       # Free loop et On event : en secondes, sans creneau
            state["gate"] = None
            state["unit"].set("s")
        self.sync_ui()

    def set_trigger(self, src: str | None = None, length: float | None = None, retrigger: bool | None = None) -> None:
        """Declencheur du geste On event : evenement (kick, drop, montee, caisse claire), duree de l'enveloppe, relance en cours de lecture."""
        trigger = dict(self.memo_trigger)
        if src is not None:
            trigger["src"] = src
        if length is not None:
            trigger["length"] = float(length)
        if retrigger is not None:
            trigger["retrigger"] = bool(retrigger)
        clean = clean_trigger(trigger)
        if clean is None:
            return
        self.memo_trigger = clean
        if self.gesture() == "evt":
            self.state["trigger"] = dict(clean)
        self.sync_ui()

    def set_mod(self, src: str | None = None, mode: str | None = None, depth: float | None = None) -> None:
        """Modulation audio : `src = "off"` la coupe ; choisir une source l'active avec le mode et la profondeur deja choisis ; regler le mode ou la profondeur
        sans source active n'active rien (ils sont retenus pour la prochaine source)."""
        if not self.can_events:
            return
        mod = dict(self.state.get("mod") or self.memo_mod)
        if src == "off":
            self.state["mod"] = None
            self.sync_ui()
            return
        if src is not None:
            mod["src"] = src
        if mode is not None:
            mod["mode"] = mode
        if depth is not None:
            mod["depth"] = float(depth)
        clean = clean_mod(mod)
        if clean is None:
            return
        self.memo_mod = clean
        if self.state.get("mod") is not None or src is not None:
            self.state["mod"] = dict(clean)
        self.sync_ui()

    def set_loop(self, bars: float) -> None:
        """Tour de la courbe en mesures (Bars loop), de 1/4 a 32."""
        self.state["bars"].set(min(max(float(bars), 0.25), 32.0))
        self._apply_grid()
        self.sync_ui()

    def _apply_shape(self, key: str, choice, make) -> None:
        """Pose une forme des menus Stairs / Pulses. Pulses (#479) : de vrais creneaux demandent assez de points pour que le front soit net (au moins 100,
        voir `curvelib.pulse_point_count`) : le nombre de points monte si besoin (jamais ailleurs que dans l'editeur de casual-overlay : un panneau
        d'audio2wave garde ses 12 points) ; les points restent deplacables un a un."""
        n = len(self.state["points"])
        if key == "pulses" and self.has_unit:
            target = curvelib.pulse_point_count(choice[0], n)
            if target != n:
                self.grid_mode = "free"
                self._resample(target)
                n = target
        self.set_points(make(n, choice))
        self.sync_ui()

    def set_point_count(self, n: int) -> None:
        """Nombre de points de la courbe (2..128) : la courbe est re-echantillonnee, sa forme est gardee. Repasse la grille en Free."""
        self.grid_mode = "free"
        self._resample(n)
        self.sync_ui()

    def set_grid(self, mode: str) -> None:
        """Aimantation des points aux temps (Bars loop) : `beat` = un point par temps, `half` = deux, `free` = le nombre de points choisi."""
        if mode not in dict(GRID_CHOICES):
            return
        self.grid_mode = mode
        self._apply_grid()
        self.sync_ui()

    def _resample(self, n: int) -> None:
        n = min(max(int(n), POINTS_MIN), POINTS_MAX)
        if n != len(self.state["points"]):
            self.state["points"] = resample_points(self.state["points"], n)
            self.hot = None

    def _apply_grid(self) -> None:
        """Mode beat / half en Bars loop : le nombre de points suit le tour (1 ou 2 par temps, 128 au plus). Les points sont re-echantillonnes depuis la courbe
        d'ORIGINE (`_grid_cache`), pas depuis le resultat precedent : un tour court puis un tour long ne detruit pas le dessin. Une courbe retouchee entre-temps
        (dessin, scene chargee, collage) devient la nouvelle origine."""
        if self.grid_mode == "free" or not self.has_unit or self.gesture() != "bars":
            return
        n = min(max(round(float(self.state["bars"].get()) * (8 if self.grid_mode == "half" else 4)), POINTS_MIN), POINTS_MAX)
        points = self.state["points"]
        cache = self._grid_cache
        source = cache[0] if cache is not None and tuple(points) == cache[1] else list(points)
        out = resample_points(source, n)
        self.state["points"] = out
        self._grid_cache = (source, tuple(out))
        self.hot = None

    def set_phrase(self, phrase: int) -> None:
        """Longueur de la phrase (Phrase hit) : 2, 4, 8 ou 16 mesures ; une partie haute devenue trop longue est ramenee a la plus grande valide."""
        phrase = int(phrase)
        if phrase not in GATE_PHRASES:
            return
        last = float(self.memo["last"])
        if last >= phrase:
            last = max(v for v in GATE_LASTS if v < phrase)
        self.memo.update(phrase=phrase, last=last)
        if self.gesture() == "gate":
            self.state["gate"] = self._gate_dict(phrase, last)
            self.state["bars"].set(float(phrase))
        self.sync_ui()

    def set_hit(self, last: float) -> None:
        """Partie haute du creneau : 1 ou 2 temps, 1 / 2 / 4 mesures ; une valeur >= la phrase est ramenee a la plus grande valide."""
        phrase = int(self.memo["phrase"])
        valid = [v for v in GATE_LASTS if v < phrase]
        last = float(last)
        if last not in valid:
            last = max([v for v in valid if v <= last], default=valid[0])
        self.memo["last"] = last
        if self.gesture() == "gate":
            self.state["gate"] = self._gate_dict(phrase, last)
        self.sync_ui()

    def _gate_dict(self, phrase: int, last: float) -> dict:
        """Le creneau complet (phrase, partie haute et niveaux memorises) : un niveau a 0 / 100 % n'est pas ecrit (comme avant, #396)."""
        return clean_gate({"phrase": phrase, "last": last, "low": self.memo["low"], "high": self.memo["high"]})

    def set_level(self, which: str, value: float) -> None:
        """Niveau bas ou haut du creneau (fraction 0..1) : memorise, ecrit dans le creneau, trace refait. `high` sous `low` = creneau inverse."""
        self.memo[which] = round(min(max(float(value), 0.0), 1.0), 3)
        if self.gesture() == "gate":
            self.state["gate"] = self._gate_dict(int(self.memo["phrase"]), float(self.memo["last"]))
        self.redraw()

    # ---- construction
    def _build(self) -> None:
        state, live, bg = self.state, self.live, T.PANEL
        t_start = time.perf_counter()
        self.win = win = tk.Toplevel(self.root)
        win.withdraw()                      # #427 : la fenetre se construit CACHEE (widgets, habillage, hauteurs figees) et ne s'affiche que finie : plus de fenetre vide ni de widgets qui arrivent un par un
        win.title(f"Courbe : {state['label']}")
        win.resizable(False, False)
        win.configure(bg=bg)
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        head = tk.Frame(body, bg=bg)
        head.pack(fill="x")
        tk.Label(head, text=state["label"], bg=bg, fg=T.FG, font=T.FONT_TITLE).pack(side="left")
        lo, hi = state["lo"], state["hi"]
        tk.Label(head, text=f"   de {value_text(lo, lo, hi)} (0 %) a {value_text(hi, lo, hi)} (100 %)", bg=bg, fg=T.MUTED,
                 font=T.FONT_SMALL).pack(side="left", pady=(3, 0))
        self.active = tk.Checkbutton(head, text=ui_name("curve.active"), variable=state["enabled"], command=self._on_toggle, bg=bg, fg=T.FG,
                                     activebackground=bg, selectcolor=T.TROUGH)
        self.active.pack(side="right")
        self.Tooltip(self.active, "Allume / coupe cette automation (meme case que « ~ » a cote du curseur).")
        self.now_label = tk.Label(head, text=f"{ui_name('curve.now')} -", bg=bg, fg=T.FG, width=14, anchor="e")      # largeur fixe : rien ne bouge quand la valeur change
        self.now_label.pack(side="right", padx=(0, 12))
        self.Tooltip(self.now_label, "Valeur que prend le reglage en ce moment (courbe comprise).")

        self.buttons: dict[str, tk.Button] = {}
        self.gesture_var = tk.StringVar(value=self.gesture())
        self.gesture_text = tk.Label(body, text="", bg=bg, fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left", wraplength=CANVAS_W)
        if len(self.gestures) > 1:
            row = self._row(body, ui_name("curve.gesture").upper(), (12, 0))
            for g, key in (("sec", "curve.g_sec"), ("bars", "curve.g_bars"), ("gate", "curve.g_gate"), ("evt", "curve.g_evt")):
                if g in self.gestures:
                    self.gesture_buttons[g] = self._choice(row, ui_name(key), self.gesture_var, g, lambda g=g: self.set_gesture(g))
            self.gesture_text.pack(fill="x", pady=(6, 0))

        self.canvas = cv = tk.Canvas(body, width=CANVAS_W, height=CANVAS_H, bg=T.TROUGH, highlightthickness=1,
                                     highlightbackground=T.LINE, cursor="crosshair")
        cv.pack(pady=(12, 6))
        cv.bind("<Button-1>", self.on_press)
        cv.bind("<Double-Button-1>", self.on_double)
        cv.bind("<B1-Motion>", self.on_drag)
        cv.bind("<ButtonRelease-1>", self.on_release)
        cv.bind("<Motion>", self.on_motion)
        cv.bind("<Leave>", self.on_leave)
        self.readout = tk.Label(body, text=IDLE_TEXT, bg=bg, fg=T.MUTED, font=T.FONT_SMALL, anchor="w")
        self.readout.pack(fill="x")

        # tout ce qui change d'un geste a l'autre est dans un bloc a hauteur fixe (celle du geste le plus haut) : le vide d'un geste court reste en bas (#359).
        # Les outils de dessin (SHAPE, TOOLS, POINTS) sont en tete du bloc, juste sous le trace : ils ne bougent pas d'un geste a l'autre (sauf Phrase hit, ou ils sont remplaces par une note)
        lower = tk.Frame(body, bg=bg)
        lower.pack(fill="x")
        self.lower = lower
        # outils de dessin (formes, inverser...) ou, en Phrase hit, une note : meme principe de cadre a hauteur fixe
        tstack = tk.Frame(lower, bg=bg)
        tstack.pack(fill="x")
        tstack.columnconfigure(0, weight=1)
        for name in ("draw", "gate"):
            f = tk.Frame(tstack, bg=bg)
            f.grid(row=0, column=0, sticky="nsew")
            self.tools[name] = f
        self._build_tools(self.tools["draw"])
        tk.Label(self.tools["gate"], text=GATE_NOTE, bg=bg, fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left", wraplength=CANVAS_W
                 ).pack(fill="x", pady=(12, 0))
        self.tool_stack = tstack

        # champs propres a chaque geste : un seul visible a la fois, dans un cadre de hauteur fixe (la fenetre ne change pas de taille)
        stack = tk.Frame(lower, bg=bg)
        stack.pack(fill="x")
        stack.columnconfigure(0, weight=1)
        for g in self.gestures:
            f = tk.Frame(stack, bg=bg)
            f.grid(row=0, column=0, sticky="nsew")
            self.fields[g] = f
        self._build_sec(self.fields["sec"])
        if self.has_unit:
            self._build_bars(self.fields["bars"])
            self._build_gate(self.fields["gate"])
        if "evt" in self.fields:
            self._build_evt(self.fields["evt"])
        self.field_stack = stack

        if self.can_events:
            mstack = tk.Frame(lower, bg=bg)
            mstack.pack(fill="x")
            mstack.columnconfigure(0, weight=1)
            for name in ("mod", "note"):
                f = tk.Frame(mstack, bg=bg)
                f.grid(row=0, column=0, sticky="nsew")
                self.mod_frames[name] = f
            self._build_mod(self.mod_frames["mod"])
            tk.Label(self.mod_frames["note"], text=MOD_NOTE, bg=bg, fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left", wraplength=CANVAS_W
                     ).pack(fill="x", pady=(10, 0))
            self.mod_stack = mstack
        self._build_library(lower)

        foot = tk.Frame(body, bg=bg)
        foot.pack(fill="x", pady=(16, 0))
        self._button(foot, ui_name("curve.close"), self.close, side="right", padx=14, icon="close")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _e: self.close())
        state["editor"] = win
        state["_window"] = self
        skin.zone(win, self.accent)
        skin.apply(win)
        cv.configure(bg=T.TROUGH)
        self._freeze_stacks()
        self.sync_ui()
        self._tick()
        win.update_idletasks()               # mise en page complete avant l'affichage : le premier rendu visible est le bon
        self.shown_early = bool(win.winfo_viewable())      # doit rester False (verifie par un test) : la fenetre n'a pas ete montree avant d'etre prete
        win.deiconify()
        self.build_ms = (time.perf_counter() - t_start) * 1000.0
        win.lift()
        win.attributes("-topmost", True)
        win.after(300, lambda: win.attributes("-topmost", False) if win.winfo_exists() else None)
        win.focus_force()

    def _freeze_stacks(self) -> None:
        """Fige la hauteur du bloc qui change d'un geste a l'autre (champs, outils, Audio mod, bibliotheque) a celle du geste le plus haut : passer d'un geste a
        l'autre ne change pas la taille de la fenetre, et le vide d'un geste court reste en bas du bloc, pas entre deux rangees (#359)."""
        self.win.update_idletasks()
        height = 0
        for g in self.gestures:
            self._show_frames(g)
            self.win.update_idletasks()
            height = max(height, self.lower.winfo_reqheight())
        self.lower.configure(height=height)
        self.lower.pack_propagate(False)

    def _show_frames(self, g: str) -> None:
        """Montre, pour le geste `g`, son cadre de champs, ses outils et le bloc Audio mod (ou sa note)."""
        show = g if g in self.fields else "sec"
        for name, f in self.fields.items():
            f.grid() if name == show else f.grid_remove()
        for name, f in self.tools.items():
            f.grid() if name == ("gate" if g == "gate" else "draw") else f.grid_remove()
        if self.can_events:
            for name, f in self.mod_frames.items():
                f.grid() if name == ("note" if g == "gate" else "mod") else f.grid_remove()

    def _row(self, parent, kicker: str, pady) -> tk.Frame:
        row = tk.Frame(parent, bg=T.PANEL)
        row.pack(fill="x", pady=pady)
        tk.Label(row, text=kicker, bg=T.PANEL, fg=T.MUTED, font=T.FONT_KICKER, width=KICKER_W, anchor="w").pack(side="left")
        return row

    def _button(self, parent, text: str, command, side: str = "left", padx: int = 8, icon: str | None = None) -> tk.Button:
        """Bouton de la fenetre. Avec `icon` (#486) l'image remplace le libelle : le widget garde son texte (cle de `self.buttons`, tests) et le libelle devient l'info-bulle."""
        b = tk.Button(parent, text=text, command=command, padx=padx)
        if icon:
            b._skin_icon, b._skin_icon_only = icon, True
        b.pack(side=side, padx=(0, 4) if side == "left" else 0)
        self.buttons[text] = b
        return b

    def _choice(self, parent, text: str, variable, value, command, padx: int = 8) -> tk.Radiobutton:
        """Bouton a choix exclusif (le choix courant est colore) : geste, tour, phrase, partie haute."""
        rb = tk.Radiobutton(parent, text=text, variable=variable, value=value, command=command, indicatoron=False, padx=padx, pady=2,
                            bg=T.PANEL, fg=T.FG, activebackground=T.PANEL, selectcolor=_mix(T.TROUGH, self.accent, 0.5), bd=1)
        rb.pack(side="left", padx=(0, 4))
        return rb

    def _build_sec(self, frame) -> None:
        """Free loop : la duree d'un cycle (curseur logarithmique d'audio2wave)."""
        live, state, bg = self.live, self.state, T.PANEL
        speed = self._row(frame, ui_name("curve.cycle").upper(), (12, 0))
        cycle_tip = ("Vers la droite = plus rapide (cycle court), vers la gauche = plus lent (cycle long). "
                     "Le chiffre est la duree d'un cycle complet a tempo 100 % ; le master Tempo et le tempo des phases (Phases auto) "
                     "l'etirent ou le compriment comme le reste de l'animation (tempo 50 % : un cycle de 8 s dure 16 s).")
        self.Tooltip(speed.winfo_children()[0], cycle_tip)
        spec = AUTOMATION_SPECS.get(self.attr) if self.has_unit else None             # les panneaux d'audio2wave gardent leur curseur (et sa plage)
        self.cycle_span = cycle_range(spec[4], float(state["period"].get())) if spec else None     # (basse, haute) en s ; None = la loi d'audio2wave
        self.speed_pos = tk.DoubleVar(value=self._period_pos(state["period"].get()))
        self._syncing = False
        self.speed_pos.trace_add("write", self._pos_changed)
        faderscale.FaderScale(speed, from_=0, to=1000, resolution=0.1, variable=self.speed_pos, length=SPEED_LEN, readout=False,
                              default=500.0 if self.cycle_span else None).pack(side="left")      # le chiffre est l'etiquette a droite (duree du cycle)
        self.speed_value = tk.Label(speed, text=live.period_text(state["period"].get()), bg=bg, fg=T.FG, width=12, anchor="w")
        self.speed_value.pack(side="left", padx=(10, 0))
        self.Tooltip(self.speed_value, cycle_tip)
        self.trace_id = state["period"].trace_add("write", self._period_changed)

    def _build_bars(self, frame) -> None:
        """Bars loop : le tour en mesures, et le voyant de l'horloge musicale."""
        bg = T.PANEL
        row = self._row(frame, ui_name("curve.loop").upper(), (12, 0))
        self.loop_var = tk.DoubleVar(value=float(self.state["bars"].get()))
        for label, value in BARS_CHOICES:
            self.loop_buttons[value] = self._choice(row, label, self.loop_var, value, lambda v=value: self.set_loop(v), padx=5)
        self.loop_text = tk.Label(row, text="", bg=bg, fg=T.MUTED, font=T.FONT_SMALL)
        self.loop_text.pack(side="left", padx=(6, 0))
        grid = self._row(frame, ui_name("curve.grid").upper(), (8, 0))
        self.grid_var = tk.StringVar(value=self.grid_mode)
        for mode, text in GRID_CHOICES:
            self.grid_buttons[mode] = self._choice(grid, text, self.grid_var, mode, lambda m=mode: self.set_grid(m))
        self.Tooltip(self.grid_buttons["beat"], "Place un point sur chaque temps du tour : la courbe se dessine alignee sur la grille. "
                                                "Free garde le nombre de points choisi plus bas (rangee Points).")
        self.Tooltip(self.loop_buttons[1.0], "Nombre de mesures d'un tour de courbe (de 1/4 a 32), 4 temps par mesure. "
                                             "La courbe est calee sur le « 1 » de la grille Temps 1 quand elle existe et suit le BPM quand il change.")
        self._clock_label(frame)

    def _build_gate(self, frame) -> None:
        """Phrase hit : la phrase (4 / 8 / 16 mesures) et sa partie haute (1 temps, 1 / 2 / 4 mesures)."""
        phrase = self._row(frame, ui_name("curve.phrase").upper(), (12, 0))
        self.phrase_var = tk.IntVar(value=int(self.memo["phrase"]))
        for p in GATE_PHRASES:
            self.phrase_buttons[p] = self._choice(phrase, f"{p} bars", self.phrase_var, p, lambda v=p: self.set_phrase(v))
        hit = self._row(frame, ui_name("curve.hit_on").upper(), (8, 0))
        self.hit_var = tk.DoubleVar(value=float(self.memo["last"]))
        for last, text in GATE_LAST_TEXT.items():
            self.hit_buttons[last] = self._choice(hit, text, self.hit_var, last, lambda v=last: self.set_hit(v))
        self.Tooltip(self.phrase_buttons[GATE_PHRASES[0]], "Longueur de la phrase musicale. Le coup tombe a la fin de chaque phrase, cale sur le « 1 ».")
        self._clock_label(frame)

    def _build_evt(self, frame) -> None:
        """On event : l'evenement qui declenche l'enveloppe, sa duree, et la relance en cours de lecture."""
        bg = T.PANEL
        row = self._row(frame, ui_name("curve.trigger").upper(), (12, 0))
        self.trigger_var = tk.StringVar(value=self.memo_trigger["src"])
        for src, key in TRIGGER_CHOICES:
            self.trigger_buttons[src] = self._choice(row, ui_name(key), self.trigger_var, src, lambda s=src: self.set_trigger(src=s))
        length = self._row(frame, ui_name("curve.length").upper(), (8, 0))
        self.length_var = tk.DoubleVar(value=self.memo_trigger["length"])
        for value in LENGTH_CHOICES:
            self.length_buttons[value] = self._choice(length, f"{value:g} s", self.length_var, value, lambda v=value: self.set_trigger(length=v), padx=6)
        self.retrigger_var = tk.IntVar(value=int(self.memo_trigger["retrigger"]))
        retrigger = tk.Checkbutton(length, text=ui_name("curve.retrigger"), variable=self.retrigger_var, command=lambda: self.set_trigger(retrigger=bool(self.retrigger_var.get())),
                                   bg=bg, fg=T.FG, activebackground=bg, selectcolor=T.TROUGH)
        retrigger.pack(side="left", padx=(8, 0))
        self.Tooltip(self.trigger_buttons["kick"], "L'enveloppe dessinee joue une fois quand l'evenement arrive. Entre deux evenements la valeur reste sur le dernier point : "
                                                   "dessine une enveloppe qui redescend (flash, impact).")
        self.Tooltip(retrigger, "Coche : un nouvel evenement relance l'enveloppe meme si elle joue encore. Decoche : il est ignore tant qu'elle joue.")

    def _build_mod(self, frame) -> None:
        """Audio mod : la courbe donne la forme, le niveau d'une source audio l'anime (Multiply : la courbe est le plafond ; Add : le son s'ajoute)."""
        bg = T.PANEL
        row = self._row(frame, ui_name("curve.mod").upper(), (12, 0))
        self.mod_src_var = tk.StringVar(value="off")
        row2 = self._row(frame, "", (2, 0))                    # huit choix sur une rangee debordaient de la fenetre (#357) : quatre et quatre
        for i, (src, key) in enumerate(MOD_SOURCE_CHOICES):
            self.mod_src_buttons[src] = self._choice(row if i < 4 else row2, ui_name(key), self.mod_src_var, src, lambda s=src: self.set_mod(src=s), padx=6)
        self.Tooltip(self.mod_src_buttons["basses"], "Le niveau de la source audio anime la courbe en direct. Off : aucune modulation.")
        mode = self._row(frame, ui_name("curve.mode").upper(), (8, 0))
        self.mod_mode_var = tk.StringVar(value=self.memo_mod["mode"])
        for key_mode, key in MOD_MODE_CHOICES:
            self.mod_mode_buttons[key_mode] = self._choice(mode, ui_name(key), self.mod_mode_var, key_mode, lambda m=key_mode: self.set_mod(mode=m))
        self.Tooltip(self.mod_mode_buttons["mul"], "Multiply : la courbe est le plafond, le son la fait descendre (valeur = courbe x niveau). Add : le son s'ajoute a la courbe.")
        tk.Label(mode, text=ui_name("curve.depth"), bg=bg, fg=T.MUTED, font=T.FONT_SMALL).pack(side="left", padx=(10, 4))
        self.mod_depth_var = tk.DoubleVar(value=self.memo_mod["depth"] * 100.0)
        self.mod_depth = faderscale.FaderScale(mode, from_=0, to=100, resolution=1, variable=self.mod_depth_var, length=150, readout=False,
                                               command=lambda _v: None if self._lock else self.set_mod(depth=float(self.mod_depth_var.get()) / 100.0))
        self.mod_depth.pack(side="left")
        self.mod_depth_text = tk.Label(mode, text="", bg=bg, fg=T.FG, width=5, anchor="w")
        self.mod_depth_text.pack(side="left", padx=(6, 0))
        self.Tooltip(self.mod_depth, "Part du son dans la valeur : 0 % = la courbe seule, 100 % = pleine modulation.")

    def _clock_label(self, frame) -> None:
        label = tk.Label(frame, text="", bg=T.PANEL, fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left")
        label.pack(fill="x", pady=(10, 0))
        self.clock_labels.append(label)

    def _build_library(self, body) -> None:
        row = self._row(body, ui_name("curve.library").upper(), (8, 0))
        self.Tooltip(self._button(row, ui_name("curve.copy"), self.copy, icon="copy"), "Copie la courbe et son geste : a coller sur un autre reglage.")
        self.Tooltip(self._button(row, ui_name("curve.paste"), self.paste, icon="paste"),
                     "Colle la courbe copiee (forme et geste). N'allume ni ne coupe l'automation.")
        mb = tk.Menubutton(row, text=ui_name("curve.library") + " \u25be", relief="raised", padx=8)      # la fleche dit que c'est une liste
        mb.pack(side="left", padx=(0, 4))
        self.library_menu = tk.Menu(mb, tearoff=0, postcommand=self.rebuild_library_menu)
        mb["menu"] = self.library_menu
        self.Tooltip(mb, "Formes toutes faites et formes enregistrees. Choisir une forme la pose sur cette courbe, avec son geste.")

    def _build_tools(self, frame) -> None:
        state, live = self.state, self.live
        n = len(state["points"])
        shapes = self._row(frame, ui_name("curve.shape").upper(), (12, 0))
        for text, fn, icon in ((ui_name("curve.sine"), live.automate_curve_sinus, "curve_sine"), (ui_name("curve.triangle"), live.automate_curve_triangle, "curve_triangle"),
                               (ui_name("curve.square"), live.automate_curve_carre, "curve_square"), (ui_name("curve.saw"), live.automate_curve_dents_de_scie, "curve_saw"),
                               (ui_name("curve.random"), live.automate_curve_aleatoire, "dice")):
            self._button(shapes, text, lambda fn=fn: self.set_points(fn(len(self.state["points"]))), icon=icon)
        # Stairs et Pulses (#383) : deux menus dans la meme rangee (aucune rangee de plus, la fenetre ne grandit pas) ; choisir une entree pose la forme sur le nombre de points actuel.
        self.shape_menus = {}
        for key, choices, make, text_of, tip in (
                ("stairs", STAIRS_CHOICES, lambda n, c: curvelib.stairs_points(n, c[0], c[1]), lambda c: f"{c[0]} steps" + (", down" if c[1] else ""),
                 "Escalier : la courbe monte (ou descend) par paliers egaux. Choisis le nombre de marches."),
                ("pulses", PULSES_CHOICES, lambda n, c: curvelib.pulses_points(n, c[0], c[1]), lambda c: f"{c[0]} pulses, {round(c[1] * 100)}%",
                 "Creneaux : la courbe alterne entre bas et haut par blocs nets. Choisis le nombre de creneaux par tour et la part du haut.")):
            mb = tk.Menubutton(shapes, text=ui_name("curve." + key) + " \u25be", relief="raised", padx=8)
            mb.pack(side="left", padx=(0, 4))
            menu = tk.Menu(mb, tearoff=0)
            for choice in choices:
                menu.add_command(label=text_of(choice), command=lambda c=choice, mk=make, k=key: self._apply_shape(k, c, mk))
            mb["menu"] = menu
            self.Tooltip(mb, tip)
            self.shape_menus[key] = mb
        tools = self._row(frame, ui_name("curve.tools").upper(), (8, 0))
        self.Tooltip(self._button(tools, ui_name("curve.invert"), lambda: self.set_points(invert_points(state["points"])), icon="updown"),
                     "Retourne la courbe : le haut devient le bas.")
        self.Tooltip(self._button(tools, ui_name("curve.fill"), lambda: self.set_points(stretch_points(state["points"])), icon="fill"),
                     "Etire la courbe pour qu'elle aille du minimum (0 %) au maximum (100 %) du curseur, en gardant sa forme.")
        if self.has_unit:                                         # les panneaux d'audio2wave gardent 12 points : leur moteur ne lit pas d'autre longueur
            row = self._row(frame, ui_name("curve.points").upper(), (8, 0))
            self.points_var = tk.IntVar(value=len(state["points"]))
            for n in POINT_CHOICES:
                self.points_buttons[n] = self._choice(row, str(n), self.points_var, n, lambda v=n: self.set_point_count(v), padx=6)
            self.Tooltip(self.points_buttons[12], "Nombre de points de la courbe. Plus de points = un dessin plus fin ; la forme deja dessinee est gardee.")

    # ---- copier / coller / bibliotheque (les methodes sans dialogue sont celles que testent les verifications)
    def _apply_entry(self, entry: dict) -> bool:
        entry = dict(entry)
        if "period" in entry:                                            # la periode reste dans la plage du curseur
            lo_, hi_ = self.cycle_span or (float(getattr(self.live, "AUTOMATE_PERIOD_MIN_S", 0.3)), float(getattr(self.live, "AUTOMATE_PERIOD_MAX_S", 400.0)))
            entry["period"] = min(max(float(entry["period"]), lo_), hi_)
        if not apply_entry(self.state, entry, hooks=self.has_hook):
            return False
        self.grid_mode = "free"
        self.hot = None
        self.sync_ui()
        return True

    def copy(self) -> None:
        global CLIPBOARD
        CLIPBOARD = entry_of_state(self.state)

    def paste(self) -> bool:
        return CLIPBOARD is not None and self._apply_entry(CLIPBOARD)

    def library_names(self) -> list[str]:
        return list(curvelib.all_shapes())

    def library_apply(self, name: str) -> bool:
        entry = curvelib.all_shapes().get(name)
        return entry is not None and self._apply_entry(entry)

    def library_save(self, name: str) -> str | None:
        return curvelib.save(name, entry_of_state(self.state))

    def library_delete(self, name: str) -> bool:
        return curvelib.delete(name)

    def rebuild_library_menu(self) -> None:
        """Formes d'origine, formes de l'utilisateur, puis Save current... et Delete (liste de l'utilisateur, avec confirmation)."""
        menu = self.library_menu
        menu.delete(0, "end")
        factory = curvelib.factory()
        for name in factory:
            menu.add_command(label=name, command=lambda n=name: self.library_apply(n))
        mine = [n for n in curvelib.all_shapes() if n not in factory]
        if mine:
            menu.add_separator()
            for name in mine:
                menu.add_command(label=name, command=lambda n=name: self.library_apply(n))
        menu.add_separator()
        menu.add_command(label=ui_name("curve.save_current"), command=self._ask_save)
        if mine:
            sub = tk.Menu(menu, tearoff=0)
            for name in mine:
                sub.add_command(label=name, command=lambda n=name: self._confirm_delete(n))
            menu.add_cascade(label=ui_name("curve.delete"), menu=sub)

    def _ask_save(self) -> None:
        """Petite fenetre de nom : Entree enregistre, Echap annule."""
        dlg = tk.Toplevel(self.win)
        dlg.title(ui_name("curve.save_current"))
        dlg.transient(self.win)
        dlg.resizable(False, False)
        dlg.configure(bg=T.PANEL)
        box = tk.Frame(dlg, bg=T.PANEL)
        box.pack(padx=14, pady=12)
        tk.Label(box, text="Nom de la forme", bg=T.PANEL, fg=T.FG).pack(anchor="w")
        var = tk.StringVar()
        entry = tk.Entry(box, textvariable=var, width=30)
        entry.pack(pady=(4, 2))
        note = tk.Label(box, text="", bg=T.PANEL, fg=T.MUTED, font=T.FONT_SMALL, anchor="w")
        note.pack(fill="x")

        def save(_e=None) -> None:
            if self.library_save(var.get()) is None:
                note.configure(text="Nom vide, deja pris par une forme d'origine, ou fichier illisible.")
            else:
                dlg.destroy()
        buttons = tk.Frame(box, bg=T.PANEL)
        buttons.pack(fill="x", pady=(8, 0))
        tk.Button(buttons, text=ui_name("curve.save_current").rstrip("."), command=save, padx=10).pack(side="right")
        tk.Button(buttons, text=ui_name("curve.close"), command=dlg.destroy, padx=10).pack(side="right", padx=(0, 6))
        entry.bind("<Return>", save)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        skin.apply(dlg)
        entry.focus_set()

    def _confirm_delete(self, name: str) -> None:
        self.live.confirm_dialog(self.win, ui_name("curve.delete"), f"Supprimer la forme « {name} » ? Cette action est definitive.",
                                 lambda: self.library_delete(name))

    # ---- mise a jour de l'interface depuis l'etat (apres un changement de geste, ou une scene chargee ailleurs)
    def sync_ui(self) -> None:
        """Reprend l'etat : cadre du geste, boutons de tour / phrase / partie haute, phrase d'aide, trace. Appelee aussi quand une scene change la courbe."""
        try:
            g = self.gesture()
            self.last = None                                    # un glisser en cours ne survit pas a un changement de l'etat
            self.hot = None
            gate = self.state.get("gate") if self.has_unit else None
            if gate:
                self.memo.update(phrase=int(gate["phrase"]), last=float(gate["last"]), low=float(gate.get("low", 0.0)), high=float(gate.get("high", 1.0)))
            self._lock = True
            self._show_frames(g)
            if self.can_events:
                trigger = clean_trigger(self.state.get("trigger"))        # un preset abime ne fait pas lever la fenetre : une entree malformee vaut « rien »
                if trigger:
                    self.memo_trigger = dict(trigger)
                self.trigger_var.set(self.memo_trigger["src"]) if "evt" in self.fields else None
                if "evt" in self.fields:
                    self.length_var.set(float(self.memo_trigger["length"]))
                    self.retrigger_var.set(int(bool(self.memo_trigger["retrigger"])))
                mod = clean_mod(self.state.get("mod"))
                if mod:
                    self.memo_mod = dict(mod)
                self.mod_src_var.set(mod["src"] if mod else "off")
                self.mod_mode_var.set(self.memo_mod["mode"])
                self.mod_depth_var.set(round(float(self.memo_mod["depth"]) * 100.0))
                self.mod_depth_text.configure(text=f"{round(float(self.memo_mod['depth']) * 100.0):d} %")
            if len(self.gestures) > 1:
                self.gesture_var.set(g)
                self.gesture_text.configure(text=GESTURE_TEXT[g])
            if self.has_unit:
                bars = float(self.state["bars"].get())
                self.loop_var.set(bars)
                self.loop_text.configure(text="" if bars in self.loop_buttons else f"= {bars:g} bars")
                self.phrase_var.set(int(self.memo["phrase"]))
                self.hit_var.set(float(self.memo["last"]))
                self.grid_var.set(self.grid_mode)
                n_points = len(self.state["points"])
                self.points_var.set(n_points if n_points in self.points_buttons else 0)
            self._lock = False
            self._set_readout(None)
            self.redraw()
        except tk.TclError:                                     # fenetre detruite sans passer par close() : rien a rafraichir
            self._lock = False
            self.state["_window"] = None

    # ---- vitesse (curseur logarithmique d'audio2wave, garde en phase avec state["period"] dans les deux sens)
    def _clock_text(self) -> str:
        reader = self.state.get("clock_reader")
        info = reader() if reader is not None else None
        if not info:
            return "Projection fermee : la courbe attend la musique."
        mode, bpm = info[0], info[1]
        if mode == "grille":
            return "Calee sur le « 1 » de la grille (Temps 1)."
        if mode == "bpm":
            return f"Suit le BPM ({bpm:g}), sans grille : la duree est juste, le sommet n'est pas cale sur le temps."
        return f"Tempo perdu : la courbe continue a {bpm:g} BPM, sans s'arreter."

    def _period_pos(self, period: float) -> float:
        """Position du curseur Cycle pour une duree : la plage recentree de l'automation (#476), ou la loi d'audio2wave."""
        return cycle_to_pos(period, *self.cycle_span) if self.cycle_span else self.live.period_to_pos(period)

    def _pos_period(self, pos: float) -> float:
        return pos_to_cycle(pos, *self.cycle_span) if self.cycle_span else self.live.pos_to_period(pos)

    def _pos_changed(self, *_a) -> None:
        if not self._syncing:
            self._syncing = True
            try:
                self.state["period"].set(self._pos_period(self.speed_pos.get()))
            finally:
                self._syncing = False

    def _period_changed(self, *_a) -> None:
        if not self._syncing:
            self._syncing = True
            try:
                self.speed_pos.set(self._period_pos(self.state["period"].get()))
            finally:
                self._syncing = False
        try:
            self.speed_value.configure(text=self.live.period_text(self.state["period"].get()))
        except tk.TclError:
            pass

    def _on_toggle(self) -> None:
        if self.state["enabled"].get():
            self.state["start"] = time.monotonic()      # comme la case « ~ » : la courbe repart de son debut

    # ---- dessin
    def redraw(self) -> None:
        state, cv = self.state, self.canvas
        try:
            cv.delete("all")
        except tk.TclError:
            return
        lo, hi = state["lo"], state["hi"]
        left, right, bottom = PAD_L, CANVAS_W - PAD_R, self.y_of(0.0)
        gate = self.gesture() == "gate"
        for pct in GRID_STEPS:                                  # graduations : pourcentage du curseur et vraie valeur
            y = self.y_of(pct / 100.0)
            edge = pct in (0, 100)
            cv.create_line(left, y, right, y, fill=_mix(T.LINE, T.MUTED, 0.35) if edge else T.LINE, dash=() if edge else (2, 4))
            cv.create_text(left - 10, y, anchor="e", fill=T.MUTED, font=T.FONT_SMALL,
                           text=f"{pct:>3d} %  {value_text(lo + (hi - lo) * pct / 100.0, lo, hi)}")
        if gate:
            self._redraw_gate(cv, left, right, bottom)
            self._draw_playhead(cv, left, right, bottom)
            self.drawn = tuple(state["points"])
            return
        points = list(state["points"])
        n = len(points)
        trigger = clean_trigger(state.get("trigger")) if self.can_events else None
        self._draw_marks(cv, grid_marks(self.gesture(), float(state["bars"].get()) if self.has_unit else 0.0, 8,
                                        float(trigger["length"]) if (trigger and self.gesture() == "evt") else float(state["period"].get())),
                         left, right, bottom, strong_color=T.BAR_LINE if self.gesture() == "bars" else None)
        loop = self._loop()
        coords = []
        for i, v in enumerate(points):
            coords += [self.x_of(i, n, loop), self.y_of(v)]
        if n >= 2:
            closed = coords + [right, self.y_of(points[0])] if loop else list(coords)       # bouclee : le dernier point rejoint le premier en fin de tour ; On event : enveloppe ouverte
            cv.create_polygon(left, bottom, *closed, right, bottom, fill=_mix(T.TROUGH, self.accent, 0.18), outline="")
            cv.create_line(*closed, fill=self.accent, width=2)
        if self.live_y is not None:                              # ou en est le reglage maintenant
            cv.create_line(left, self.live_y, right, self.live_y, fill=T.FG, dash=(6, 4))
            cv.create_text(right - 4, self.live_y - 8, anchor="e", fill=T.FG, font=T.FONT_SMALL, text="valeur actuelle")
        for i in range(n):
            if n > HANDLE_MAX and i != self.hot:                  # 128 points : seule la poignee survolee est dessinee
                continue
            x, y = coords[2 * i], coords[2 * i + 1]
            r = HANDLE_R + (1 if i == self.hot else 0)
            cv.create_oval(x - r, y - r, x + r, y + r, fill=T.FG if i == self.hot else self.accent, outline=T.TROUGH, width=2)
        self._draw_playhead(cv, left, right, bottom)
        self.drawn = tuple(points)

    def _draw_playhead(self, cv, left: float, right: float, bottom: float) -> None:
        if self.phase is not None:
            x = left + min(max(self.phase, 0.0), 1.0) * (right - left)
            cv.create_line(x, self.y_of(1.0), x, bottom, fill=T.FG, width=1, tags="playhead")

    def _draw_marks(self, cv, marks, left: float, right: float, bottom: float, strong_color: str | None = None) -> None:
        """Traits verticaux de la grille (fort : un temps de mesure ou une borne) et leur etiquette en bas du trace. `strong_color` : couleur
        des reperes forts (Bars loop : debuts de mesure en rouge, #478) ; les temps restent des traits fins neutres."""
        top, width = self.y_of(1.0), right - left
        for frac, strong, text in marks:
            x = left + frac * width
            if strong and strong_color:
                cv.create_line(x, top, x, bottom, fill=strong_color, width=2, tags="bar_line")
            else:
                cv.create_line(x, top, x, bottom, fill=T.LINE if strong else _mix(T.TROUGH, T.LINE, 0.5))
            if text:
                cv.create_text(x + 4, bottom - 8, anchor="w", fill=T.MUTED, font=T.FONT_SMALL, text=text)

    def _redraw_gate(self, cv, left: float, right: float, bottom: float) -> None:
        """Phrase hit : une barre par mesure de la phrase, la zone haute coloree, le creneau calcule (la courbe dessinee n'est pas montree)."""
        gate = self.state["gate"]
        phrase, last = int(gate["phrase"]), float(gate["last"])
        top = self.y_of(1.0)
        width = right - left
        x_hit = left + (1.0 - last / phrase) * width
        cv.create_rectangle(x_hit, top, right, bottom, fill=_mix(T.TROUGH, self.accent, 0.18), outline="")
        self._draw_marks(cv, grid_marks("gate", 0.0, phrase, 0.0), left, right, bottom)
        samples = 64
        coords = []
        low, high = float(self.memo["low"]), float(self.memo["high"])
        for i in range(samples + 1):
            phase = min(i / samples, 0.999999)
            value = gate_value(phase, phrase, last, low, high)
            x = left + i / samples * width
            coords += [x, self.y_of(value)]
        cv.create_line(*coords, fill=self.accent, width=2)
        for which, level, x_handle in (("low", low, (left + x_hit) / 2), ("high", high, (x_hit + right) / 2)):     # une poignee par ligne de niveau (#396)
            on = which == (self._gate_drag or self.gate_hot)
            r = 7 if on else 5
            y = self.y_of(level)
            cv.create_oval(x_handle - r, y - r, x_handle + r, y + r, fill=T.FG if on else self.accent, outline=T.TROUGH, width=2)
        cv.create_text(right - 6, top + 10, anchor="e", fill=T.FG, font=T.FONT_SMALL, text=f"high : {GATE_LAST_TEXT[last]}")

    def _set_readout(self, i: int | None) -> None:
        state = self.state
        if self.gesture() == "gate":
            which = self._gate_drag or self.gate_hot
            if which is None:
                text = GATE_READOUT
            else:
                v = float(self.memo[which])
                value = value_text(state["lo"] + (state["hi"] - state["lo"]) * v, state["lo"], state["hi"])
                text = f"{'Low' if which == 'low' else 'High'} :  {round(v * 100):d} %   ({value})"
        elif i is None:
            text = IDLE_TEXT
        else:
            v = state["points"][i]
            value = value_text(state["lo"] + (state["hi"] - state["lo"]) * v, state["lo"], state["hi"])
            text = f"Point {i + 1} / {len(state['points'])} :  {round(v * 100):d} %   ({value})"
        try:
            self.readout.configure(text=text)
        except tk.TclError:
            pass

    # ---- souris
    def gate_geometry(self) -> tuple[float, float, float]:
        """(gauche, droite, x du front) du trace en Phrase hit : le segment bas va de gauche au front, le segment haut du front a droite."""
        gate = self.state["gate"]
        left, right = PAD_L, CANVAS_W - PAD_R
        return left, right, left + (1.0 - float(gate["last"]) / int(gate["phrase"])) * (right - left)

    def _gate_hit(self, event) -> str | None:
        """La ligne de niveau sous la souris : le segment bas a gauche du front, le haut a droite (zone de prise de GATE_GRAB_PX)."""
        if self.gesture() != "gate" or not self.state.get("gate"):
            return None
        _left, _right, x_hit = self.gate_geometry()
        which = "low" if event.x < x_hit else "high"
        return which if abs(event.y - self.y_of(float(self.memo[which]))) <= GATE_GRAB_PX else None

    @staticmethod
    def _snap(value: float, shift: bool) -> float:
        if shift:
            return value
        for target in GATE_SNAPS:
            if abs(value - target) <= GATE_SNAP_DIST:
                return target
        return value

    def on_press(self, event) -> None:
        if self.gesture() == "gate":
            self._gate_drag = self._gate_hit(event)
            if self._gate_drag is not None:
                self.on_drag(event)
            return
        self.on_drag(event)

    def on_double(self, event) -> None:
        """Double-clic sur une ligne de niveau : retour a sa valeur d'origine (bas 0 %, haut 100 %)."""
        which = self._gate_hit(event)
        if which is not None:
            self.set_level(which, 0.0 if which == "low" else 1.0)
            self._set_readout(None)

    def on_drag(self, event) -> None:
        if self.gesture() == "gate":                               # Phrase hit : on deplace une ligne de niveau, rien a dessiner
            which = self._gate_drag
            if which is not None:
                self.set_level(which, self._snap(self.v_at(event.y), bool(getattr(event, "state", 0) & 0x1)))
                self._set_readout(None)
            return
        points = self.state["points"]
        n = len(points)
        if self.last is not None and self.last[0] >= n:             # la courbe a change de longueur pendant le glisser (scene chargee)
            self.last = None
        i, v = self.index_at(event.x, n, self._loop()), self.v_at(event.y)
        if self.last is not None and self.last[0] != i:           # glisser rapide : les points sautes sont peints en ligne droite
            (i0, v0), step = self.last, (1 if i > self.last[0] else -1)
            for j in range(i0 + step, i, step):
                points[j] = v0 + (v - v0) * (j - i0) / (i - i0)
        points[i] = v
        self.last, self.hot = (i, v), i
        self.redraw()
        self._set_readout(i)

    def on_release(self, _event=None) -> None:
        self.last = None
        self._gate_drag = None

    def on_motion(self, event) -> None:
        if self.gesture() == "gate":
            hot = self._gate_hit(event) if self._gate_drag is None else self._gate_drag
            if hot != self.gate_hot:
                self.gate_hot = hot
                try:
                    self.canvas.configure(cursor="sb_v_double_arrow" if hot else "crosshair")
                except tk.TclError:
                    pass
                self.redraw()
                self._set_readout(None)
            return
        points = self.state["points"]
        i = self.index_at(event.x, len(points), self._loop())
        if abs(event.y - self.y_of(points[i])) > 18 and self.last is None:
            i = None
        if i != self.hot:
            self.hot = i
            self.redraw()
            self._set_readout(i)

    def on_leave(self, _event=None) -> None:
        if self.gate_hot is not None and self._gate_drag is None:
            self.gate_hot = None
            try:
                self.canvas.configure(cursor="crosshair")
            except tk.TclError:
                pass
            self.redraw()
            self._set_readout(None)
        if self.hot is not None and self.last is None:
            self.hot = None
            self.redraw()
            self._set_readout(None)

    def set_points(self, points) -> None:
        self.state["points"] = [min(max(float(p), 0.0), 1.0) for p in points]
        self.redraw()

    # ---- rafraichissement : valeur actuelle, points changes ailleurs
    def _tick(self) -> None:
        if not self.win.winfo_exists():
            return
        state = self.state
        frac = None
        if self.can_events:
            # un preset / une scene du panneau peut changer le declencheur et la modulation sans passer par la fenetre : les champs suivent
            signature = (self.gesture(), tuple(sorted((state.get("trigger") or {}).items())), tuple(sorted((state.get("mod") or {}).items())))
            if signature != getattr(self, "_signature", signature):
                self.sync_ui()
            self._signature = signature
        if self.has_unit:
            text = self._clock_text()
            for label in self.clock_labels:
                try:
                    label.configure(text=text)
                except tk.TclError:
                    pass
        if state["enabled"].get():
            try:
                if self.value_reader is None and (state.get("trigger") or state.get("mod")):
                    frac = None                       # la valeur d'un panneau modulee / declenchee ne se deduit pas de la courbe : on n'affiche pas une valeur fausse
                elif self.value_reader is not None:
                    lo, hi = state["lo"], state["hi"]
                    frac = min(max((float(self.value_reader(self.attr)) - lo) / ((hi - lo) or 1.0), 0.0), 1.0)
                else:
                    frac = curve_fraction(state, time.monotonic(), getattr(self.live, "AUTOMATE_PERIOD_MIN_S", 0.3))
            except Exception:
                frac = None
        y = None if frac is None else self.y_of(frac)
        phase = None
        reader = state.get("phase_reader")
        if frac is not None and reader is not None:
            try:
                value = (reader() or {}).get(self.attr)
                phase = None if value is None else float(value)
            except Exception:
                phase = None
        try:
            lo, hi = state["lo"], state["hi"]
            self.now_label.configure(text=f"{ui_name('curve.now')} " + ("-" if frac is None else value_text(lo + (hi - lo) * frac, lo, hi)))
        except tk.TclError:
            pass
        moved = (phase is None) != (self.phase is None) or (phase is not None and abs(phase - self.phase) > 0.002)
        if y != self.live_y or moved or tuple(state["points"]) != self.drawn:
            self.live_y = y
            self.phase = phase
            self.redraw()
        self.after_id = self.win.after(LIVE_MS, self._tick)

    def close(self) -> None:
        state = self.state
        try:
            state["period"].trace_remove("write", self.trace_id)
        except tk.TclError:
            pass
        if self.after_id is not None:
            try:
                self.win.after_cancel(self.after_id)
            except tk.TclError:
                pass
        state["editor"] = None
        state["_window"] = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass


def open_window(root, state: dict, attr: str, live, accent: str, tooltip_cls, value_reader=None) -> CurveWindow | None:
    """Ouvre la fenetre de la courbe `state`, ou ramene au premier plan celle qui est deja ouverte."""
    existing = state.get("editor")
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.deiconify()
                existing.lift()
                existing.focus_force()
                return state.get("_window")
        except tk.TclError:
            pass
    return CurveWindow(root, state, attr, live, accent, tooltip_cls, value_reader)


ENV_GAP_S = 2.0          # au-dela, sans appel du crochet (courbe eteinte), l'enveloppe d'un panneau est recreee


def panel_value(manager, attr: str, state: dict, now: float) -> float | None:
    """Crochet `AutomationManager.value_hook` des panneaux d'audio2wave (Live / Ridge / Sphere / Snap) : la valeur (fraction 0..1) d'une courbe qui a un declencheur
    (On event : enveloppe jouee une fois par evenement, dernier point au repos) et / ou une modulation audio ; `None` (valeur d'origine) quand elle n'a ni l'un ni l'autre,
    et en cas d'erreur. Sans lecteur audio (moteur arrete), la courbe n'est pas modulee et l'enveloppe ne part pas."""
    mod, trigger = state.get("mod"), state.get("trigger")
    if not trigger:
        state.pop("_env", None)                 # hors On event, l'enveloppe oublie ses compteurs (au retour, les kicks manques ne partent pas d'un coup)
    if not mod and not trigger:
        return None
    try:
        audio = AUDIO_READER() if AUDIO_READER is not None else None
        levels = (audio or {}).get("levels") or {}
        events = (audio or {}).get("events") or {}
        points = state["points"]
        if trigger:
            env = state.get("_env")
            if env is None or now - state.get("_env_t", now) > ENV_GAP_S:
                env = state["_env"] = Envelope()   # courbe eteinte un moment (le crochet n'est plus appele) : on repart des compteurs d'aujourd'hui
            state["_env_t"] = now
            frac = env.update(int(events.get(trigger["src"], 0)), now, float(trigger["length"]), bool(trigger["retrigger"]))
            value = points[-1] if frac is None else envelope_value(points, frac)
        else:
            period = max(0.1, float(state["period"].get()))
            value = loop_value(points, ((now - state["start"]) / period) % 1.0)
        if mod and audio is not None:
            value = apply_mod(value, float(levels.get(mod["src"], 0.0)), mod["mode"], float(mod["depth"]))
        return value
    except Exception:
        return None


def install(live, snap=None) -> None:
    """La fenetre de casual-overlay pour les courbes des panneaux d'audio2wave : Live / Ridge / Sphere (crochet de classe du gestionnaire,
    accent du gestionnaire) et Snap (son propre editeur, accent bleu des parties LIVE), plus le crochet de valeur (`panel_value` : On event et Audio mod). Idempotent."""
    if hasattr(live.AutomationManager, "value_hook"):
        live.AutomationManager.value_hook = panel_value
    live.AutomationManager.default_open_editor = staticmethod(
        lambda manager, attr: open_window(manager.root, manager.state[attr], attr, live, manager.accent, manager.Tooltip))
    if snap is not None and hasattr(snap, "CURVE_EDITOR_HOOK"):
        snap.CURVE_EDITOR_HOOK = lambda root, state, attr: open_window(root, state, attr, live, T.LIVE, live.Tooltip)


def curve_manager_class(live):
    """Classe de gestionnaire d'automation de l'overlay et du fond de casual-overlay, derivee de `live.AutomationManager`."""
    base = live.AutomationManager

    class CurveManager(base):
        value_reader = None          # callable(cle) -> valeur actuelle du reglage (params, ecrite par le moteur), pose par gl_gui
        clock_reader = None          # callable() -> (mode, bpm) de l'horloge musicale du moteur (voyant du mode mesures, #266), pose par gl_gui
        phase_reader = None          # callable() -> {cle: phase 0..1} de chaque automation allumee (curseur de lecture, #349), pose par gl_gui

        def register(self, holder, attr: str, label: str, lo: float, hi: float) -> None:
            super().register(holder, attr, label, lo, hi)
            st = self.state[attr]
            st["unit"], st["bars"], st["offset"], st["gate"] = tk.StringVar(value="s"), tk.DoubleVar(value=4.0), tk.DoubleVar(value=0.0), None
            st["mod"], st["trigger"] = None, None                       # modulation audio et declencheur On event (#349)
            st["clock_reader"] = lambda: self.clock_reader() if self.clock_reader is not None else None
            st["phase_reader"] = lambda: self.phase_reader() if self.phase_reader is not None else None

        def capture(self) -> dict:
            out = super().capture()
            for attr, entry in out.items():
                entry["v"] = CURVE_VERSION          # points sur toute la plage du curseur (jamais reconvertis a la lecture)
                st = self.state[attr]
                entry["unit"], entry["bars"], entry["offset"] = st["unit"].get(), float(st["bars"].get()), float(st["offset"].get())
                if st["gate"]:
                    entry["gate"] = dict(st["gate"])
                if st.get("mod"):
                    entry["mod"] = dict(st["mod"])
                if st.get("trigger"):
                    entry["trigger"] = dict(st["trigger"])
            return out

        def apply(self, data: dict) -> None:
            clean_points: dict[str, list[float]] = {}
            for attr, entry in data.items():                  # la base ignore une courbe dont la longueur differe de celle en place : on pose d'abord la bonne
                st = self.state.get(attr)
                points = entry.get("points") if isinstance(entry, dict) else None
                if st is not None and isinstance(points, list) and POINTS_MIN <= len(points) <= POINTS_MAX \
                        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in points):
                    clean_points[attr] = st["points"] = [min(max(float(v), 0.0), 1.0) for v in points]
            super().apply(data)
            for attr, clean in clean_points.items():          # la base recopie les points sans les borner : on remet les points bornes
                self.state[attr]["points"] = list(clean)
            for attr, entry in data.items():
                st = self.state.get(attr)
                if st is None or not isinstance(entry, dict):
                    continue
                clean: dict = {}
                merge_fields(clean, entry)             # une entree sans ces champs (ancienne scene, preset) = secondes, comme avant
                st["unit"].set(clean.get("unit", "s"))
                st["bars"].set(clean.get("bars", 4.0))
                st["offset"].set(clean.get("offset", 0.0))
                st["gate"] = clean.get("gate")
                st["mod"] = clean.get("mod")
                st["trigger"] = clean.get("trigger")
                window = st.get("_window")
                if window is not None:                                  # rien ne fuit d'une scene a l'autre : les memos de la fenetre repartent des defauts
                    window.memo_trigger = {"src": "kick", "length": 0.5, "retrigger": False}
                    window.memo_mod = {"src": "basses", "mode": "mul", "depth": 0.5}
                if window is not None:
                    window.grid_mode, window._grid_cache = "free", None      # des points charges ne suivent plus la grille des temps
                    window.sync_ui()

        def redraw(self, attr: str) -> None:
            window = self.state[attr].get("_window")
            if window is not None:
                window.redraw()

        def open_editor(self, attr: str) -> CurveWindow | None:
            return open_window(self.root, self.state[attr], attr, live, self.accent, self.Tooltip, self.value_reader)

    return CurveManager
