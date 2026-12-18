"""Drop plus impactant (issue #89) : a chaque drop, un STYLE tire au hasard (jamais deux fois le meme de suite, les six defilent) et ses courbes.

Python pur (stdlib), horloge injectee : `DropFx.trigger(now)` choisit le style, `DropFx.values(now)` rend ce que le rendu applique a cet instant
(`DropValues`). Socle commun a tous les styles : une RAFALE d'effets (~1,5 s : les quatre effets par couche forces et pousses, une onde de choc
depuis le centre, l'aberration et le glitch au kick du drop) ; puis une signature propre au style :

  onde       onde de choc geante + aberration forte
  fracture   l'image se casse en tranches decalees, couleurs separees
  negatif    passage en negatif, puis retour en tournant de teinte
  implosion  l'image est aspiree vers le centre puis relachee d'un coup (flash a la relache)
  mosaique   l'image se pixelise en gros blocs (de 1 a 64 px) qui tiennent avec une separation RGB, puis se resserrent d'un coup (#303)
  blackout   coupure totale au noir (~50 ms de descente, ~150 ms de maintien) puis explosion de lumiere COLOREE qui retombe en ~1,2 s (#303)

Le flash blanc est dose par style (jamais plein ecran en mode Lightning ; le Blackout n'en a aucun). Tout revient EXACTEMENT au neutre apres `DURATION`.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

STYLES = ("onde", "fracture", "negatif", "implosion", "mosaique", "blackout")
MOSAIC_MAX_PX = 64.0         # taille maximale d'un bloc de la mosaique (pixels a 1080 de haut ; le rendu la met a l'echelle)
DURATION = 2.0               # secondes : au-dela, plus rien (valeurs neutres)
BURST_S = 1.5                # duree de la rafale d'effets
FADE_FROM = 0.7              # part de DURATION a partir de laquelle tout s'eteint en douceur (garantit le neutre exact a DURATION)
BASE_FORCE = (0.3, 0.3, 0.5, 0.3)      # rafale commune : ondulation, onde de choc, aberration, glitch (ordre de u_fx_bg / u_fx_logo)


@dataclass(frozen=True)
class DropValues:
    boost: float = 0.0                                  # 0..1 : les effets actifs sont pousses (multiplicateur 1 + 1,5 x boost)
    kick: float = 0.0                                   # enveloppe du « kick » du drop (onde de choc, aberration, glitch)
    since: float = 99.0                                 # secondes depuis le drop (rayon de l'onde de choc)
    force: tuple = (0.0, 0.0, 0.0, 0.0)                 # intensite minimale de chaque effet (meme coupe)
    flash: float = 0.0                                  # flash blanc 0..1
    slices: float = 0.0                                 # 0..1 : tranches decalees (fracture)
    invert: float = 0.0                                 # 0..1 : negatif
    hue: float = 0.0                                    # rotation de teinte ajoutee (radians)
    implode: float = 0.0                                # > 0 : aspiration vers le centre ; < 0 : expulsion
    seed: float = 0.0                                   # tirage des tranches (change a chaque drop)
    mosaic: float = 0.0                                 # taille d'un bloc de la mosaique en pixels (a 1080 de haut) ; 0 = pas de mosaique
    dark: float = 0.0                                   # 0..1 : assombrissement du blackout (1 = noir total)
    tint: float = 0.0                                   # 0..1 : explosion de lumiere coloree apres le blackout
    tint_hue: float = 0.0                               # teinte (radians) de cette explosion, changeante d'un drop a l'autre


NEUTRAL = DropValues()


def _smooth(e0: float, e1: float, x: float) -> float:
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


class DropFx:
    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.style: str | None = None
        self.t0: float | None = None
        self.seed = 0.0
        self._bag: list[str] = []
        self.count = 0

    def _next_style(self) -> str:
        if not self._bag:
            bag = list(STYLES)
            self.rng.shuffle(bag)
            if self.style is not None and bag[0] == self.style:          # jamais deux fois le meme de suite, meme d'un sac a l'autre
                bag[0], bag[-1] = bag[-1], bag[0]
            self._bag = bag
        return self._bag.pop(0)

    def trigger(self, now: float, style: str | None = None) -> str:
        """Lance un drop a l'instant `now` (un drop pendant un autre repart de zero). `style` force un style (tests) ; rend le style joue."""
        self.style = style if style in STYLES else self._next_style()
        self.t0 = now
        self.seed = self.rng.random() * 100.0
        self.count += 1
        return self.style

    def clear(self) -> None:
        """Coupe net le drop en cours (PANIQUE) : valeurs neutres jusqu'au prochain `trigger`."""
        self.t0 = None

    def values(self, now: float, amount: float = 1.0, foudre: bool = False) -> DropValues:
        """Ce que le rendu applique a l'instant `now`. `amount` dose tout (0 = rien) ; `foudre` : pas de flash blanc."""
        if self.t0 is None or amount <= 0.0:
            return NEUTRAL
        t = now - self.t0
        if t < 0.0 or t >= DURATION:
            return NEUTRAL
        a = float(amount)
        fade = 1.0 - _smooth(FADE_FROM * DURATION, DURATION, t)
        burst = (1.0 - t / BURST_S) ** 2 if t < BURST_S else 0.0
        kick = math.exp(-t / 0.35)
        force = [f * burst for f in BASE_FORCE]
        flash = slices = invert = hue = implode = mosaic = dark = tint = 0.0
        st = self.style
        if st == "onde":
            force[1] += 2.5 * burst
            force[2] += 1.2 * burst
            flash = 0.55 * math.exp(-t / 0.15)
        elif st == "fracture":
            slices = math.exp(-t / 0.5)
            force[3] += 1.5 * burst
            force[2] += 1.5 * burst
            flash = 0.2 * math.exp(-t / 0.08)
        elif st == "negatif":
            invert = 1.0 - _smooth(0.16, 0.22, t)                        # coup sec : pas de fondu par le gris
            hue = math.pi * (1.0 - _smooth(0.0, 0.9, t))                 # retour en tournant de teinte, sans s'attarder
        elif st == "implosion":
            if t < 0.3:
                implode = 0.8 * (t / 0.3) ** 2
            else:
                implode = 0.8 * math.exp(-(t - 0.3) / 0.12) * math.cos((t - 0.3) * 25.0)
                flash = 0.6 * math.exp(-(t - 0.3) / 0.12)
        elif st == "mosaique":
            grow, collapse = _smooth(0.0, 0.14, t), _smooth(0.50, 0.56, t)
            held = grow * (1.0 - collapse)                               # 0 -> 1 en 140 ms, tient, retombe d'un coup vers 0,55 s
            mosaic = MOSAIC_MAX_PX * held
            mosaic = mosaic if mosaic > 1.0 else 0.0                     # un bloc d'un pixel = pas de mosaique
            force[2] += 2.0 * held                                       # separation RGB (chroma) pendant que les blocs tiennent
            if t >= 0.5:
                flash = 0.35 * math.exp(-(t - 0.5) / 0.1)                # flash dose a la reconstitution
        elif st == "blackout":
            dark = _smooth(0.0, 0.05, t) * (1.0 - _smooth(0.20, 0.23, t))      # noir total en ~50 ms, maintenu jusqu'a ~0,2 s, retour en ~30 ms
            if t >= 0.2:
                tint = 0.9 * _smooth(0.20, 0.23, t) * math.exp(-(t - 0.2) / 0.32)       # l'explosion de couleur retombe en ~1,2 s
                force[1] += 2.2 * math.exp(-(t - 0.2) / 0.5)             # onde de choc en plus de la rafale commune
                force[2] += 1.0 * math.exp(-(t - 0.2) / 0.4)
        if foudre:
            flash = 0.0
            invert *= 0.35                                                 # pas de blanc plein ecran en mode Foudre (fond sombre -> clair)
        k = a * fade
        return DropValues(boost=min(burst * k, 1.5), kick=kick * k, since=t, force=tuple(f * k for f in force), flash=min(flash * k, 1.0),
                          slices=min(slices * k, 1.0), invert=min(invert * k, 1.0),
                          hue=hue * k, implode=max(-0.85, min(implode * k, 0.85)), seed=self.seed,    # au-dela, l'aspiration replie l'image
                          mosaic=mosaic * k if mosaic * k > 1.0 else 0.0, dark=min(dark * k, 1.0), tint=min(tint * k, 1.0),
                          tint_hue=(self.seed / 100.0 * 2.0 * math.pi) % (2.0 * math.pi))
