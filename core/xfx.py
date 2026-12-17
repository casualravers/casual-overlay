"""Effets complementaires (#429 chroma, #430 ripple, #431 glitch, #432 wobble) : la table des onze effets et leurs machines a etats (Python pur, stdlib seulement).

Les onze effets s'appliquent a TOUTE l'image composee (fond et logo ensemble) : leurs deformations modifient les coordonnees lues par le shader, leurs effets de couleur
passent apres la composition. Ils sont independants (on en active autant qu'on veut), tous COUPES par defaut, et sans effet quand leur interrupteur est coupe
(l'image est alors identique a celle d'avant). Une seule table (`EFFECTS`) fait foi : la table des reglages (`params_schema`), les automations, l'onglet « Extra FX » de la GUI,
les tests et la documentation en sont derives.

Les machines a etats (`Spring`, `Stutter`, `Rings`, `FlashEnv`, `Engine`) sont pures : le temps et le hasard (graine fixe) sont injectes, le moteur de rendu ne fait que les alimenter
et copier leur sortie dans les uniforms du shader (`post.frag`, bloc `xfx`).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field


# ------------------------------------------------------------------------------- table des effets
@dataclass(frozen=True)
class Knob:
    key: str
    label: str                       # nom affiche (anglais technique, #269)
    default: object
    lo: float | None
    hi: float | None
    step: float
    tip: str                         # infobulle (francais)
    kind: str = "float"              # float | int | choice
    choices: tuple | None = None
    why: str = ""                    # raison de ne pas l'automatiser (entier, duree, liste) ; vide = automatisable (curseur continu)

    @property
    def auto(self) -> bool:
        return self.kind == "float" and not self.why


@dataclass(frozen=True)
class Effect:
    ident: str
    title: str                       # nom affiche
    family: str                      # chroma | ripple | glitch | wobble
    tip: str                         # infobulle du bloc (francais)
    knobs: tuple

    @property
    def on_key(self) -> str:
        return f"{self.ident}_on"


FAMILIES = ("chroma", "ripple", "glitch", "wobble")
FAMILY_TITLE = {"chroma": "Chroma", "ripple": "Ripple", "glitch": "Glitch", "wobble": "Wobble"}
REACT_KEY = "xfx_react"
REACT_TIP = ("Reaction au son des effets complementaires : 0 = l'intensite reglee seule (les kicks restent leurs declencheurs), 1 = l'intensite suit les basses. "
             "Sans musique, une reaction a 1 ne laisse presque rien bouger.")


def _k(key, label, default, lo, hi, step, tip, *, kind="float", choices=None, why=""):
    return Knob(key, label, default, lo, hi, step, tip, kind, tuple(choices) if choices else None, why)


_WHY_INT = "entier (nombre de bandes, de gouttes, de paliers ou d'images) : une courbe continue n'a pas de sens"
_WHY_DUR = "duree ou cadence : une courbe dessus la ferait sauter en plein cycle"

EFFECTS: tuple[Effect, ...] = (
    Effect("rchroma", "Radial chroma", "chroma", "Aberration chromatique en prisme : les canaux rouge, vert et bleu s'ecartent du centre vers les bords, comme une lentille.", (
        _k("rchroma_amt", "Intensity", 0.8, 0.0, 2.0, 0.05, "Ecart des canaux aux bords de l'image."),
        _k("rchroma_curve", "Curve", 0.5, 0.0, 1.0, 0.05, "0 = l'ecart croit regulierement avec la distance au centre ; 1 = il croit au carre (surtout dans les coins)."),
    )),
    Effect("rgbtrail", "RGB trail", "chroma", "Fantome colore : le rouge et le bleu trainent derriere l'image, comme un echo colore. Garde l'image precedente (cout GPU faible).", (
        _k("rgbtrail_amt", "Amount", 0.7, 0.0, 1.0, 0.05, "Part de la traine melangee a l'image."),
        _k("rgbtrail_delay", "Delay", 4.0, 1.0, 8.0, 0.5, "Retard de la traine, en images (1 = a peine, 8 = longue traine)."),
    )),
    Effect("kinv", "Kick invert / poster", "chroma", "Sur chaque kick, l'image s'inverse ou se reduit a quelques teintes le temps d'un coup, retombee amortie. Passe par le limiteur du strobe.", (
        _k("kinv_mode", "Mode", "invert", None, None, 0.0, "Inversion des couleurs, ou posterisation (palette reduite a quelques niveaux).", kind="choice", choices=("invert", "poster")),
        _k("kinv_levels", "Levels", 4, 2, 8, 1, "Posterisation : nombre de niveaux par canal.", kind="int", why=_WHY_INT),
        _k("kinv_amt", "Amount", 1.0, 0.0, 1.0, 0.05, "Force de l'effet au plus fort du coup."),
        _k("kinv_dur", "Duration", 0.25, 0.05, 1.0, 0.05, "Duree de la retombee, en secondes (jamais plus de 3 coups par seconde : limiteur du strobe).", why=_WHY_DUR),
    )),
    Effect("shock", "Shockwave", "ripple", "Un anneau part du centre (ou du logo) a chaque kick et deforme l'image en s'elargissant, puis s'estompe. Plusieurs anneaux peuvent coexister.", (
        _k("shock_amt", "Force", 1.0, 0.0, 2.0, 0.05, "Force de la deformation de l'anneau."),
        _k("shock_speed", "Speed", 1.0, 0.3, 2.0, 0.05, "Vitesse d'expansion de l'anneau."),
        _k("shock_width", "Width", 1.0, 0.2, 2.0, 0.05, "Epaisseur de l'anneau."),
        _k("shock_origin", "Origin", "center", None, None, 0.0, "Point de depart des anneaux : le centre de l'image ou le logo.", kind="choice", choices=("center", "logo")),
    )),
    Effect("drops", "Drops", "ripple", "Gouttes a des endroits aleatoires : chacune lance des cercles qui s'estompent. Plusieurs gouttes en meme temps (plafonne).", (
        _k("drops_amt", "Force", 1.0, 0.0, 2.0, 0.05, "Force de la deformation des cercles."),
        _k("drops_count", "Max drops", 4, 1, 8, 1, "Nombre maximal de gouttes en meme temps.", kind="int", why=_WHY_INT),
        _k("drops_life", "Life", 1.5, 0.3, 4.0, 0.1, "Duree de vie d'une goutte, en secondes.", why=_WHY_DUR),
        _k("drops_when", "Trigger", "kick", None, None, 0.0, "Declenchement : sur les kicks, sur les frappes aigues, ou au hasard (environ 2 gouttes par seconde).", kind="choice", choices=("kick", "high", "random")),
    )),
    Effect("slice", "Slice shift", "glitch", "Des tranches horizontales decalent l'image d'un cote ou de l'autre ; le decalage change a chaque pas de temps.", (
        _k("slice_amt", "Amount", 1.0, 0.0, 2.0, 0.05, "Amplitude du decalage des tranches."),
        _k("slice_count", "Slices", 16, 4, 40, 1, "Nombre de tranches sur la hauteur de l'image.", kind="int", why=_WHY_INT),
        _k("slice_every", "Every", 1.0, 0.25, 4.0, 0.25, "Les tranches changent tous les N temps (0,25 = chaque double croche... 4 = chaque mesure).", why=_WHY_DUR),
    )),
    Effect("vhs", "VHS", "glitch", "Lignes de balayage, bruit de bande et tremblement de tracking, comme une vieille cassette. Les trois reglages sont independants (a 0, aucun).", (
        _k("vhs_lines", "Scanlines", 0.5, 0.0, 1.0, 0.05, "Lignes sombres horizontales."),
        _k("vhs_noise", "Noise", 0.4, 0.0, 1.0, 0.05, "Bruit de bande (neige)."),
        _k("vhs_jitter", "Tracking", 0.3, 0.0, 1.0, 0.05, "Tremblement horizontal par bandes."),
    )),
    Effect("stutter", "Stutter", "glitch", "Saccades : sur certains temps, l'image se fige quelques images. Garde l'image precedente.", (
        _k("stutter_prob", "Chance", 0.5, 0.0, 1.0, 0.05, "Probabilite de saccade a chaque temps."),
        _k("stutter_len", "Frames", 3, 1, 8, 1, "Duree de la saccade, en images.", kind="int", why=_WHY_INT),
        _k("stutter_mode", "Mode", "freeze", None, None, 0.0, "Gel : l'image reste figee ; Echo : elle alterne entre l'image figee et l'image vivante.", kind="choice", choices=("freeze", "echo")),
    )),
    Effect("jelly", "Jelly", "wobble", "Gelatine : l'image se deforme de facon elastique sur chaque kick, avec un ressort amorti (depassement puis retour).", (
        _k("jelly_amt", "Amount", 1.0, 0.0, 2.0, 0.05, "Force de la deformation."),
        _k("jelly_stiff", "Stiffness", 0.5, 0.2, 1.0, 0.05, "Raideur du ressort : plus haut = oscille plus vite."),
        _k("jelly_damp", "Damping", 0.4, 0.1, 1.0, 0.05, "Amortissement : bas = beaucoup de rebonds, 1 = retour sans rebond."),
    )),
    Effect("twist", "Twist", "wobble", "Torsion : l'image tourne d'autant plus qu'on s'approche du centre, en tourbillon ; les basses accentuent la torsion.", (
        _k("twist_angle", "Angle", 90.0, 0.0, 360.0, 5.0, "Rotation maximale au centre, en degres."),
        _k("twist_radius", "Radius", 0.6, 0.1, 1.5, 0.05, "Rayon du tourbillon, en hauteurs d'ecran."),
        _k("twist_speed", "Spin", 0.3, -2.0, 2.0, 0.05, "Rotation continue des trois lobes du tourbillon, en tours par seconde (negatif = sens inverse) : l'image ne s'enroule jamais."),
    )),
    Effect("shear", "Shear wave", "wobble", "Vague de cisaillement : les lignes se decalent horizontalement en vague, comme un drapeau.", (
        _k("shear_amt", "Amplitude", 0.5, 0.0, 1.0, 0.05, "Amplitude du decalage horizontal."),
        _k("shear_waves", "Waves", 3.0, 0.5, 10.0, 0.5, "Nombre d'ondulations sur la hauteur."),
        _k("shear_speed", "Speed", 1.0, 0.0, 3.0, 0.05, "Vitesse de defilement de la vague."),
    )),
)

BY_ID = {e.ident: e for e in EFFECTS}
ON_KEYS = tuple(e.on_key for e in EFFECTS)
ALL_KEYS = tuple(k for e in EFFECTS for k in (e.on_key, *(kn.key for kn in e.knobs))) + (REACT_KEY,)


def by_family(family: str) -> tuple:
    return tuple(e for e in EFFECTS if e.family == family)


def schema_rows() -> list:
    """Lignes de la table des reglages : (cle, defaut, bas, haut, enum, doc). Chaque effet : son interrupteur (coupe), puis ses reglages ; `xfx_react` a la fin."""
    rows = []
    for e in EFFECTS:
        rows.append((e.on_key, 0.0, 0.0, 1.0, None, f"Effet complementaire {e.title} : interrupteur (coupe par defaut). {e.tip}"))
        for k in e.knobs:
            rows.append((k.key, k.default, k.lo, k.hi, k.choices, f"{e.title} : {k.tip}"))
    rows.append((REACT_KEY, 1.0, 0.0, 1.0, None, REACT_TIP))
    return rows


def _primes(start: int):
    n = start
    while True:
        if all(n % d for d in range(2, int(n ** 0.5) + 1)):
            yield n
        n += 1


def automation_specs() -> dict:
    """Courbes des curseurs continus : (libelle, bas, haut, forme, periode, active) ; toutes COUPEES par defaut, periodes premieres au-dela de celles de la table."""
    specs, primes = {}, _primes(613)
    for e in EFFECTS:
        for k in e.knobs:
            if k.auto:
                specs[k.key] = (f"{e.title}: {k.label.lower()}", float(k.lo), float(k.hi), "sinus", next(primes), False)
    specs[REACT_KEY] = ("Extra FX: audio reaction", 0.0, 1.0, "sinus", next(primes), False)
    return specs


def default_ranges() -> dict:
    """Plage des courbes par defaut (le milieu de la plage du curseur) : meme principe que les autres reglages de la table des automations."""
    out = {}
    for key, spec in automation_specs().items():
        lo, hi = spec[1], spec[2]
        out[key] = (round(lo + 0.25 * (hi - lo), 4), round(lo + 0.75 * (hi - lo), 4))
    return out


def non_automatable() -> dict:
    """Reglages bornes SANS courbe, avec la raison (garde-fou `check_automation_couverture`)."""
    out = {on: "interrupteur ou case a cocher (0 / 1) : une courbe ne ferait que battre" for on in ON_KEYS}
    for e in EFFECTS:
        for k in e.knobs:
            if k.kind == "int" or (k.kind == "float" and k.why):
                out[k.key] = k.why
    return out


def active(p: dict) -> list:
    """Effets dont l'interrupteur est allume."""
    return [e for e in EFFECTS if float(p.get(e.on_key, 0.0)) >= 0.5]


def needs_prev(p: dict) -> bool:
    """Vrai si un effet actif relit l'image precedente (traine RGB, saccades) : le moteur garde alors son ping-pong de textures."""
    return float(p.get("rgbtrail_on", 0.0)) >= 0.5 or float(p.get("stutter_on", 0.0)) >= 0.5


# ------------------------------------------------------------------------------- machines a etats
class Spring:
    """Ressort amorti (Jelly) : `kick` donne une impulsion, `step` avance le temps. `value` est le deplacement (depassement puis retour a 0)."""

    SUBSTEPS_HZ = 240.0

    def __init__(self) -> None:
        self.x, self.v = 0.0, 0.0

    def kick(self, impulse: float = 1.0) -> None:
        self.v += impulse * 6.0

    def step(self, dt: float, stiff: float, damp: float) -> float:
        dt = min(max(float(dt), 0.0), 0.1)
        freq = 1.5 + 4.0 * min(max(stiff, 0.0), 1.0)                 # 2,3 a 5,5 Hz pour un curseur de 0,2 a 1
        k = (2.0 * math.pi * freq) ** 2
        c = 2.0 * min(max(damp, 0.0), 1.0) * math.sqrt(k)            # damp 1 = amortissement critique (aucun rebond)
        n = max(1, int(dt * self.SUBSTEPS_HZ + 0.999))
        h = dt / n
        for _ in range(n):
            self.v += (-k * self.x - c * self.v) * h
            self.x += self.v * h
        self.x = min(max(self.x, -0.6), 0.6)
        return self.x


class Stutter:
    """Saccades : a chaque nouveau temps, avec la probabilite reglee, l'image se fige `length` images. Mode echo : une image sur deux reste figee."""

    def __init__(self, seed: int = 20321) -> None:
        self.rng = random.Random(seed)
        self.left = 0
        self.count = 0
        self.beat = None

    def update(self, on: bool, prob: float, length: int, beat, mode: str = "freeze") -> bool:
        """Rend True si l'image doit rester figee a cette image (`beat` : numero du temps courant, ou None sans grille)."""
        if not on:
            self.left, self.beat = 0, None
            return False
        if beat is not None and beat != self.beat:
            if self.beat is not None and self.rng.random() < min(max(prob, 0.0), 1.0):
                self.left, self.count = max(1, int(length)), 0
            self.beat = beat
        if self.left <= 0:
            return False
        self.left -= 1
        self.count += 1
        return True if mode != "echo" else (self.count % 2 == 1)


@dataclass
class Ring:
    x: float
    y: float
    age: float = 0.0
    strength: float = 1.0


class Rings:
    """Anneaux (Shockwave) ou gouttes (Drops) : une file de longueur plafonnee ; un nouvel anneau ne coupe pas le precedent, le plus ancien part si la file est pleine."""

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.items: list[Ring] = []

    def spawn(self, x: float, y: float, strength: float = 1.0, cap: int | None = None) -> None:
        self.items.append(Ring(float(x), float(y), 0.0, float(strength)))
        limit = max(1, min(self.cap, cap if cap is not None else self.cap))
        while len(self.items) > limit:
            self.items.pop(0)

    def step(self, dt: float, life: float) -> None:
        life = max(life, 1e-3)
        for r in self.items:
            r.age += max(dt, 0.0)
        self.items = [r for r in self.items if r.age < life]

    def clear(self) -> None:
        self.items.clear()


class FlashEnv:
    """Enveloppe d'un eclair (Kick invert / poster) : 1 au declenchement, descend a 0 en `dur` secondes. Un nouveau coup n'est accepte que si le limiteur du strobe l'autorise."""

    def __init__(self) -> None:
        self.t = None
        self.dur = 0.25

    def trigger(self, now: float, dur: float) -> None:
        self.t, self.dur = now, max(float(dur), 0.02)

    def value(self, now: float) -> float:
        if self.t is None:
            return 0.0
        k = 1.0 - (now - self.t) / self.dur
        if k <= 0.0:
            self.t = None
            return 0.0
        return k * k


@dataclass
class Frame:
    """Ce que le shader lit (une valeur par uniform) : tout est a zero tant qu'aucun effet n'est actif."""
    on: float = 0.0
    rchroma: tuple = (0.0, 0.0)                            # intensite, courbe
    trail: tuple = (0.0, 0.0)                              # quantite, persistance
    kinv: tuple = (0.0, 0.0, 4.0, 1.0)                     # enveloppe, mode (0 inverse, 1 posterise), niveaux, dosage
    shock: list = field(default_factory=lambda: [(0.0, 0.0, 0.0, 0.0)] * 4)       # x, y, rayon (hauteurs d'ecran), force
    shock_w: float = 1.0
    n: tuple = (0.0, 0.0)                                  # anneaux de shockwave et gouttes actifs (le shader ne boucle que sur ceux-la)
    drops: list = field(default_factory=lambda: [(0.0, 0.0, 0.0, 0.0)] * 8)       # x, y, age 0..1, force
    slice: tuple = (0.0, 16.0, 0.0)                        # amplitude, nombre, graine
    vhs: tuple = (0.0, 0.0, 0.0)                           # lignes, bruit, tremblement
    hold: tuple = (0.0, 0.0)                               # gel (1) ; reserve
    jelly: tuple = (0.0, 0.0)                              # deplacement du ressort x force, temps
    twist: tuple = (0.0, 0.5, 0.0)                         # angle (rad), rayon, phase de rotation (rad)
    shear: tuple = (0.0, 3.0, 0.0)                         # amplitude, ondulations, phase


SHOCK_MAX, DROPS_MAX = 4, 8
SHOCK_LIFE = 1.6                                           # secondes avant qu'un anneau disparaisse (a la vitesse 1 il atteint ~1,4 hauteur d'ecran)
RANDOM_DROPS_PER_S = 2.0
FLASH_MIN_GAP_S = 1.0 / 3.0                                # jamais plus de 3 coups par seconde, quel que soit le reglage (photosensibilite)


class Engine:
    """Machines a etats des effets, regroupees : `update(...)` rend la `Frame` de l'image. Le hasard a une graine fixe (reproductible)."""

    def __init__(self, seed: int = 4242) -> None:
        self.rng = random.Random(seed)
        self.spring = Spring()
        self.stutter = Stutter(seed + 1)
        self.shock = Rings(SHOCK_MAX)
        self.drops = Rings(DROPS_MAX)
        self.flash = FlashEnv()
        self.flash_last = -1e9
        self.slice_beat = None
        self.slice_seed = 0.0
        self.twist_t = 0.0
        self.shear_t = 0.0
        self.jelly_t = 0.0
        self.drop_acc = 0.0
        self.last_now = None

    def reset(self) -> None:
        self.__init__()

    def update(self, p: dict, dt: float, now: float, *, kicks: int = 0, hits: int = 0, bass: float = 0.0, beat=None, logo_xy=(0.5, 0.5),
               allow_flash=None) -> Frame:
        """`kicks` / `hits` : nouveaux kicks et frappes aigues depuis la derniere image ; `bass` 0..1 ; `beat` : numero du temps courant (None sans grille) ;
        `logo_xy` : centre du logo (uv, origine bas gauche) ; `allow_flash(now)` : le limiteur du strobe (None = toujours)."""
        dt = min(max(float(dt), 0.0), 0.1)
        f = Frame()
        on = {e.ident for e in active(p)}
        if not on:
            for m in (self.shock, self.drops):
                m.clear()
            self.stutter.update(False, 0.0, 1, None)
            return f
        f.on = 1.0
        react = min(max(float(p.get(REACT_KEY, 1.0)), 0.0), 1.0)
        bass = min(max(float(bass), 0.0), 1.0)
        drive = (1.0 - react) + react * bass                    # 1 sans reaction, les basses avec
        kicked = kicks > 0                                       # les declencheurs (kicks, frappes) restent actifs meme sans reaction : elle ne regle que l'intensite

        if "rchroma" in on:
            f.rchroma = (float(p["rchroma_amt"]) * (0.35 + 0.65 * drive), float(p["rchroma_curve"]))
        if "rgbtrail" in on:
            delay = max(float(p["rgbtrail_delay"]), 1.0)
            f.trail = (float(p["rgbtrail_amt"]), 1.0 - 1.0 / delay)
        if "kinv" in on:
            if kicked and (allow_flash is None or allow_flash(now)) and now - self.flash_last >= max(FLASH_MIN_GAP_S, float(p["kinv_dur"])):
                self.flash.trigger(now, float(p["kinv_dur"]))
                self.flash_last = now
            env = self.flash.value(now)
            f.kinv = (env, 1.0 if p["kinv_mode"] == "poster" else 0.0, float(p["kinv_levels"]), float(p["kinv_amt"]))
        n_shock = n_drops = 0
        if "shock" in on:
            if kicked:
                x, y = logo_xy if p["shock_origin"] == "logo" else (0.5, 0.5)
                self.shock.spawn(x, y, 1.0)
            self.shock.step(dt, SHOCK_LIFE)
            speed = float(p["shock_speed"])
            amt = float(p["shock_amt"])
            f.shock = [(r.x, r.y, r.age * 0.9 * speed, amt * max(1.0 - r.age / SHOCK_LIFE, 0.0)) for r in self.shock.items][:SHOCK_MAX]
            n_shock = len(f.shock)
            f.shock += [(0.0, 0.0, 0.0, 0.0)] * (SHOCK_MAX - len(f.shock))
            f.shock_w = float(p["shock_width"])
        else:
            self.shock.clear()
        if "drops" in on:
            life = float(p["drops_life"])
            cap = int(p["drops_count"])
            when = p["drops_when"]
            fire = (when == "kick" and kicked) or (when == "high" and hits > 0)
            if when == "random":
                self.drop_acc += dt * RANDOM_DROPS_PER_S
                if self.drop_acc >= 1.0:
                    self.drop_acc -= 1.0
                    fire = True
            if fire:
                self.drops.spawn(0.1 + 0.8 * self.rng.random(), 0.1 + 0.8 * self.rng.random(), 1.0, cap)
            self.drops.step(dt, life)
            while len(self.drops.items) > cap:
                self.drops.items.pop(0)
            amt = float(p["drops_amt"])
            f.drops = [(r.x, r.y, min(r.age / max(life, 1e-3), 1.0), amt) for r in self.drops.items][:DROPS_MAX]
            n_drops = len(f.drops)
            f.drops += [(0.0, 0.0, 0.0, 0.0)] * (DROPS_MAX - len(f.drops))
        else:
            self.drops.clear()
        f.n = (float(n_shock), float(n_drops))
        if "slice" in on:
            step = int(math.floor(float(beat) / max(float(p["slice_every"]), 0.25))) if beat is not None else int(now / max(0.5 * float(p["slice_every"]), 0.1))
            if step != self.slice_beat:
                self.slice_beat = step
                self.slice_seed = float(self.rng.randrange(1, 1000))
            f.slice = (float(p["slice_amt"]) * drive, float(int(p["slice_count"])), self.slice_seed)
        if "vhs" in on:
            f.vhs = (float(p["vhs_lines"]), float(p["vhs_noise"]), float(p["vhs_jitter"]))
        hold = self.stutter.update("stutter" in on, float(p.get("stutter_prob", 0.0)), int(p.get("stutter_len", 3)),
                                   beat if beat is not None else int(now * 2.0), str(p.get("stutter_mode", "freeze")))
        f.hold = (1.0 if hold else 0.0, 0.0)
        if "jelly" in on:
            if kicked:
                self.spring.kick(1.0)
            self.jelly_t = (self.jelly_t + dt * 4.0) % (2.0 * math.pi)
            f.jelly = (self.spring.step(dt, float(p["jelly_stiff"]), float(p["jelly_damp"])) * float(p["jelly_amt"]) * 0.35, self.jelly_t)
        if "twist" in on:
            self.twist_t = (self.twist_t + dt * float(p["twist_speed"])) % 1.0
            f.twist = (math.radians(float(p["twist_angle"])) * (0.5 + 0.5 * drive), float(p["twist_radius"]), 2.0 * math.pi * self.twist_t)
        if "shear" in on:
            self.shear_t = (self.shear_t + dt * float(p["shear_speed"])) % 1.0
            f.shear = (float(p["shear_amt"]) * (0.4 + 0.6 * drive), float(p["shear_waves"]), 2.0 * math.pi * self.shear_t)
        return f
