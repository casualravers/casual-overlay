"""Analyse audio : extraction des bandes et du kick, tampon circulaire, entrees micro et audio synthetique.

Extrait tel quel de `audio2wave_gl` (qui re-exporte ces noms). Les dependances facultatives viennent de `engine.deps`.
"""
from __future__ import annotations

import math
import os
import sys
import threading
import time
from collections import deque

from core.audio_layers import END_GRIDS, PHRASE_BEATS, PULSE_GRIDS, cycle_end, decay_s
from core.inputquality import InputQuality
from core.latency import detect_ms
from core.onset import FastAttack, KickClassifier, OnsetDetector, WideRise
from core.phase import PhaseTracker
from core.pulse import LeadGate, PulseClock
from core.rhythm import Rhythm
from engine.audio_capture import capture_age        # noqa: F401 (la capture du son de l'enregistrement, dans un processus a part, date ses blocs de la meme facon)
from engine.deps import np, sd
from engine.drums import DrumDetector
from engine.spectral import SpectralBank


# --- Analyse audio -----------------------------------------------------------------

# Taille du bloc de capture = pas d'analyse (le fil d'analyse traite chaque bloc recu). 256 a 48 kHz = 5,3 ms (issue #110, fin du lot 3) ;
# `CASUAL_AUDIO_BLOCK=512` (secours : carte son qui crepite) ; repli automatique a 512 si la carte deborde (voir `OverflowCounter`).
# 512 par defaut : a 256, une carte son en WASAPI (poste de dev, 14/11/2026) perdait des blocs sans lever `input_overflow` (enregistrement : 1221 trous,
# 54 s de silence sur 124 s ; 2 trous la veille a 512). `CASUAL_AUDIO_BLOCK=256` garde l'essai a 256, avec le repli a 512 (pertes vues par `block_gap`).
CAPTURE_BLOCK = 512
# Tampon de la carte son (secondes, passe a `sd.InputStream(latency=...)`). « low » donnait 22 ms en WASAPI sur une Focusrite et perdait ~3 % du son
# SANS drapeau ni zeros, meme sans charge (3,88 s recues sur 4) : enregistrement qui crepite. 30 ms (annonce 41 ms) : rien de perdu, meme avec le GIL
# tenu 150 ms toutes les 0,6 s (tools : mesure du 14/11/2026). Le tampon n'ajoute pas de retard a la livraison des blocs (un bloc part des qu'il est plein).
# Mais SOUS CHARGE (x264 1080x1920 en arriere-plan + 3 fils Python qui tiennent le GIL, mesure du 18/11/2026 sur la Focusrite : les callbacks arrivent jusqu'a 63 ms
# en retard) : « low » 22 ms = 2,3 s perdues sur 15, 30 ms = 0,2 s, 60 ms et plus = rien. Les enregistrements du 18/11 crepitaient surtout dans les 10 premieres
# secondes (le demarrage du REC charge la machine : ffmpeg, cible 1080x1920) et le crepitement suivait les images dupliquees. 100 ms : marge de plus d'un callback en retard.
CAPTURE_LATENCY_S = 0.1
# Latence annoncee pour l'avance automatique (repli sans horodatage du pilote) : plafonnee a celle d'un tampon court (« low » = 22 ms). Le tampon de securite ne
# retarde pas la livraison (le pilote partage reveille l'appli a chaque periode de ~10 ms) : sans plafond, l'avance estimee gonflerait de ~70 ms (non verifie au projecteur).
ANNOUNCED_LATENCY_CAP_MS = 25.0
OVERFLOW_MAX = 5                  # debordements toleres ...
OVERFLOW_WINDOW_S = 60.0          # ... sur cette fenetre ; au-dela, la session rouvre l'entree avec des blocs de 512 (une fois)


def capture_block() -> int:
    """Taille de bloc a utiliser : `CASUAL_AUDIO_BLOCK` s'il vaut 256 ou 512, sinon `CAPTURE_BLOCK`."""
    val = os.environ.get("CASUAL_AUDIO_BLOCK", "").strip()
    return int(val) if val in ("256", "512") else CAPTURE_BLOCK


def block_gap(prev_end, t_end: float, frames: int, rate: int) -> bool:
    """Bloc perdu sans drapeau du pilote : l'horodatage du bloc saute de plus de deux blocs depuis le precedent (une gigue d'un bloc est normale)."""
    return prev_end is not None and (t_end - prev_end) > 2.5 * frames / rate


class OverflowCounter:
    """Debordements de la capture (blocs perdus par la carte son) dates : `burst` dit s'il y en a eu plus de OVERFLOW_MAX en OVERFLOW_WINDOW_S."""

    def __init__(self) -> None:
        self.times: deque = deque()
        self.total = 0

    def note(self, now: float) -> None:
        self.times.append(now)
        self.total += 1

    def burst(self, now: float) -> bool:
        while self.times and now - self.times[0] > OVERFLOW_WINDOW_S:
            self.times.popleft()
        return len(self.times) > OVERFLOW_MAX


BANDS = {"bass": (20.0, 150.0), "mid": (150.0, 2000.0), "high": (2000.0, 10000.0)}
# Seuils absolus (amplitude de bin FFT, 1.0 = sinus pleine echelle) sous lesquels une
# bande est consideree comme silence : sans ca l'auto-gain ampliferait le bruit du micro.
BAND_GATE = {"bass": 0.0005, "mid": 0.0005, "high": 0.0005, "rms": 0.003}
PEAK_HALF_LIFE_S = 8.0       # decroissance du maximum glissant de l'auto-gain
ATTACK_TAU_S = 0.02          # lissage: attaque rapide
RELEASE_TAU_S = 0.25         # lissage: relachement lent
KICK_MIN = 0.0002            # energie basses minimale pour declarer un kick (0,002 avant : un telephone ou un micro eloigne n'atteignait jamais ce niveau)
FLUX_BAND = (40.0, 6000.0)   # bande du flux d'attaques (tempo sans kick, voir core.tempo)
KICK_WIDE = (20.0, 400.0)    # bande large du critere de montee rapide (voir core.onset.WideRise)
ATTACK_BAND = (40.0, 8000.0)  # bande sur laquelle on decrit une attaque pour distinguer kick et caisse claire (core.onset.KickClassifier)
ATTACK_HOLD_S = 0.02          # une attaque est classee ~30 ms apres sa detection, quand le spectre l'a vue en entier (seulement quand deux familles de sons existent)
ATTACK_LOOKBACK_S = 0.042     # le spectre d'avant l'attaque : le plus recent qui a au moins cet age (4 pas de 512, 8 pas de 256 : ~43 ms)
SPEC_KEEP_S = 0.1             # historique des spectres garde (en temps : independant de la taille du bloc)
# Regles par balayage sur signaux synthetiques (voir CLAUDE.md): a sensibilite 1.0, zero
# faux positif sur bruit blanc constant, kicks francs detectes meme a -30 dB de micro.
KICK_RATIO_EXTRA = 1.2       # seuil: energie basses > base * (1 + extra / sensibilite)
KICK_K = 2.0                 # ... ET ecart a la base > k / sensibilite ecarts-types
KICK_REFRACTORY_S = 0.15
KICK_WARMUP_S = 0.5
KICK_SETTLE_S = 1.5          # le temps que l'ecart-type se stabilise, le seuil est plus strict (evite les faux departs sur bruit)
KICK_K_SETTLE = 3.5
BASELINE_RISE_TAU_S = 0.8    # ligne de base glissante (symetrique: une base qui redescend
BASELINE_FALL_TAU_S = 0.8    # plus vite qu'elle ne monte donne des faux positifs sur bruit)
DEV_TAU_S = 1.0              # fenetre de l'ecart-type de l'energie basses
BEAT_IDLE_S = 10.0           # valeur de since_beat tant qu'aucun kick n'est vu
GRID_BEAT_EARLY = 0.05       # part de temps dont le numero de temps continu (grid_beat) devance le « 1 » de la grille : pas de scintillement pile sur le temps
HIT_MIN = 0.0003             # energie minimale de la bande aigue pour declarer une frappe (charleys, claps)
HIT_REFRACTORY_S = 0.09
PHONE_HAT_LOSS = 0.30        # part de sensibilite retiree aux hats et snares au telephone (#496)
# Lot 5 : 8 enveloppes continues, de la sub-basse a l'air (nom, bas, haut en Hz, attaque, relachement en s) : le visuel suit le corps du son, pas
# seulement l'impact. Les graves ont un relachement long (une basse tenue), les aigus un relachement court (un charley ne traine pas).
BANDS8 = (("sub", 20.0, 60.0, 0.012, 0.30), ("grave", 60.0, 150.0, 0.012, 0.25), ("corps", 150.0, 400.0, 0.010, 0.20), ("bas-med", 400.0, 1000.0, 0.010, 0.18),
          ("med", 1000.0, 2500.0, 0.008, 0.15), ("presence", 2500.0, 5000.0, 0.006, 0.12), ("brillance", 5000.0, 8000.0, 0.005, 0.10), ("air", 8000.0, 12000.0, 0.004, 0.08))
# Analyse multi-resolution (#494) : bande -> fenetres et frequences (engine.spectral), attaque, relachement en s. Le relachement se regle par registre :
# court partout, une basse tenue scintillerait ; long partout, deux doubles-croches se confondraient (100 ms entre deux a 150 BPM).
FAST_BANDS = {"bass": (((1024, 20.0, 150.0),), 0.006, 0.18), "mid": (((2048, 150.0, 400.0), (512, 400.0, 2000.0)), 0.004, 0.12),
              "high": (((256, 2000.0, 10000.0),), 0.0015, 0.040),
              "sub": (((2048, 20.0, 60.0),), 0.010, 0.25), "grave": (((1024, 60.0, 150.0),), 0.006, 0.18), "corps": (((1024, 150.0, 400.0),), 0.005, 0.14),
              "bas-med": (((512, 400.0, 1000.0),), 0.003, 0.11), "med": (((512, 1000.0, 2500.0),), 0.003, 0.08), "presence": (((256, 2500.0, 5000.0),), 0.0015, 0.045),
              "brillance": (((256, 5000.0, 8000.0),), 0.0015, 0.040), "air": (((256, 8000.0, 12000.0),), 0.0015, 0.035)}
HOLD_KEYS = ("bass", "mid", "high")       # enveloppes breves : `latest()` rend leur maximum depuis la derniere image lue (et celui des bandes)
READER_FORGET_S = 5.0                     # un lecteur de `latest()` qui ne lit plus est oublie
BANDS8_GATE = 0.0005              # sous cette amplitude de bin : silence (comme BAND_GATE)
EARLY_AGE_S = 0.010               # retard typique du detecteur temporel (core.onset.FastAttack) sur le debut du kick
PHONE_GATE = 0.7                  # part du seuil de silence retiree quand l'entree est un telephone (#496)
RISE_FLOOR = 0.1                  # ondulation d'une basse tenue dans une fenetre courte : ce n'est pas une montee
RISE_MAX = 10.0                   # derivee publiee (unites d'enveloppe par seconde), plafonnee
PULSE_USABLE = 0.30               # confiance minimale de l'horloge pour que les grilles de pulsation emettent des evenements
EDGES = ("hit", "bg", "logo", "snare", "hat")     # attaques suivies : frappes aigues, kick de la couche fond, kick de la couche logo, caisse claire (#164), hats seuls (#495)
BRAIN_STATUS_S = 0.05             # visualizer du cerveau (#192) : statut du rythme publie au plus tous les 50 ms
STAMP_KEEP = 2048                 # blocs dont l'horodatage de capture est garde (~11 s a 48 kHz en blocs de 256, ~22 s en blocs de 512)
AGE_FLOOR_S = 3.0                 # fenetre du plancher du retard de capture (le retard stable, sans la gigue du fil d'analyse)
AGE_SMOOTH_TAU_S = 0.5            # lissage du retard de capture publie


def _coef(dt: float, tau: float) -> float:
    return 1.0 - math.exp(-dt / tau)


def _unit01(v) -> float:
    """Force d'une frappe publiee au cerveau : bornee a 0..1."""
    return min(max(float(v), 0.0), 1.0)


class FeatureExtractor:
    """Fonctions pures d'analyse : fenetre de samples -> niveaux de bandes + kick.

    Aucun acces au temps reel ni aux fils : `process()` recoit `dt` (duree couverte par
    les nouveaux samples) et `now` (horloge, secondes), ce qui permet de le tester sur
    des signaux synthetiques (voir check_gl.py).
    """

    def __init__(self, rate: int, win_size: int = 2048, sensitivity: float = 1.0):
        self.rate = rate
        self.win_size = win_size
        self.sensitivity = sensitivity
        self.window = np.hanning(win_size).astype(np.float32)
        self.scale = 2.0 / float(self.window.sum())   # un sinus d'amplitude A donne un bin ~A
        freqs = np.fft.rfftfreq(win_size, 1.0 / rate)
        self.slices: dict[str, slice] = {}
        for name, (lo, hi) in BANDS.items():
            idx = np.nonzero((freqs >= lo) & (freqs < min(hi, rate / 2.0)))[0]
            self.slices[name] = slice(int(idx[0]), int(idx[-1]) + 1)
        idx = np.nonzero((freqs >= KICK_WIDE[0]) & (freqs < KICK_WIDE[1]))[0]
        self.wide_slice = slice(int(idx[0]), int(idx[-1]) + 1)
        self.b8_slices = []
        for _name, lo, hi, _a, _r in BANDS8:                                  # bandes fines : au moins un bin, meme tres etroite
            ids = np.nonzero((freqs >= lo) & (freqs < min(hi, rate / 2.0)))[0]
            self.b8_slices.append(slice(int(ids[0]), int(ids[-1]) + 1) if len(ids) else slice(0, 0))
        self.b8_peak = [0.0] * len(BANDS8)
        self.b8_smooth = [0.0] * len(BANDS8)
        self.wide_rise = WideRise()
        fidx = np.nonzero((freqs >= FLUX_BAND[0]) & (freqs < FLUX_BAND[1]))[0]
        self.flux_slice = slice(int(fidx[0]), int(fidx[-1]) + 1)
        self._prev_logmag = None
        self._wide = 0.0
        # `CASUAL_AUDIO_ANCIEN=1` : l'analyse d'avant #494 (une fenetre de 43 ms pour tout), seulement pour comparer au banc
        self.legacy = os.environ.get("CASUAL_AUDIO_ANCIEN", "").strip() == "1"
        self.bank = SpectralBank(rate, {n: b[0] for n, b in FAST_BANDS.items()})
        self.drums = DrumDetector(self.bank.hop / rate)      # kick, snare, hat (#96, #495)
        self.quality = InputQuality()                        # cable, salle ou telephone (#496)
        self.attack_age = {}                                 # instrument -> secondes entre l'attaque et la decision, a la derniere detection (#500)
        self._fast_peak = {n: 0.0 for n in FAST_BANDS}
        self._fast_env = {n: 0.0 for n in FAST_BANDS}
        # un bruit etale pese plus dans une fenetre courte (moins de bins) : le seuil de silence suit
        self._fast_gate = {n: BANDS8_GATE * math.sqrt(2048.0 / min(p[0] for p in b[0])) for n, b in FAST_BANDS.items()}
        self.peak = {k: 0.0 for k in (*BANDS, "rms")}
        self.smooth = {k: 0.0 for k in (*BANDS, "rms")}
        self.baseline: float | None = None
        self.dev2 = 0.0
        self.prev_bass = 0.0
        self.last_beat = -1e9
        self.elapsed = 0.0
        # Rythme secondaire et kicks par couche (sensibilites propres) : reglees par la boucle de rendu a chaque image.
        self.hit_sens = 1.0
        self.layer_sens = {"bg": 1.0, "logo": 1.0}
        self.fast_attack = True                      # detecteur d'attaque rapide (temporel) en plus de la FFT ; False = comportement d'avant (banc, comparaisons)
        self.fast = FastAttack()
        self.classify = True                         # distingue kick et caisse claire (KickClassifier) ; False = comportement d'avant (banc)
        self.kick_class = KickClassifier()
        self._snare = False                          # l'attaque tranchee a ce pas est une caisse claire (voir `_classify`)
        self._pending: tuple[float, object, bool] | None = None      # attaque en attente de classement : (instant, spectre d'avant, deja signalee)
        self._mag_hist: deque = deque()             # (instant, spectre de la bande d'attaque) des SPEC_KEEP_S dernieres secondes
        self.ref_age: float | None = None           # age du spectre de reference de la derniere attaque classee (tests)
        top = int(np.searchsorted(freqs, ATTACK_BAND[1]))
        self._att = slice(int(np.searchsorted(freqs, ATTACK_BAND[0])), top)
        fa = freqs[self._att]
        self._att_low = (fa < 150.0).astype(np.float32)
        self.beat_path = ""
        self._fast_group = max(1, int(round(rate / 1000.0)))       # blocs de ~1 ms : le signal des basses est ramene a ~1 kHz avant le detecteur rapide
        self._fast_carry = np.zeros(0, dtype=np.float32)
        self.det_hit = OnsetDetector(HIT_MIN, HIT_REFRACTORY_S)
        self.det_layer = {name: OnsetDetector(KICK_MIN, KICK_REFRACTORY_S) for name in self.layer_sens}

    def process(self, samples, dt: float, now: float) -> tuple[dict, bool]:
        """Retourne (niveaux normalises lisses, kick_detecte)."""
        self._clock = now
        samples = np.asarray(samples, dtype=np.float32)
        mag = np.abs(np.fft.rfft(samples * self.window)) * self.scale
        raw = {name: float(math.sqrt(float(np.mean(mag[sl] ** 2)))) for name, sl in self.slices.items()}
        self._wide = float(math.sqrt(float(np.mean(mag[self.wide_slice] ** 2))))
        logmag = np.log1p(mag[self.flux_slice] * 1000.0)
        flux = 0.0 if self._prev_logmag is None else float(np.maximum(logmag - self._prev_logmag, 0.0).sum())       # hausse du spectre depuis la trame precedente
        self._prev_logmag = logmag
        tail = samples[-512:]
        raw["rms"] = float(math.sqrt(float(np.mean(tail * tail))))

        levels = {}
        for name, e in raw.items():
            gate = BAND_GATE[name]
            self.peak[name] = max(e, self.peak[name] * 0.5 ** (dt / PEAK_HALF_LIFE_S))
            top = max(self.peak[name], gate * 6.0)
            n = min(max((e - gate) / (top - gate), 0.0), 1.0)
            tau = ATTACK_TAU_S if n > self.smooth[name] else RELEASE_TAU_S
            self.smooth[name] += (n - self.smooth[name]) * _coef(dt, tau)
            levels[name] = self.smooth[name]

        fast = self._fast_attack(samples, dt, now)
        if not self.legacy:
            new = min(int(round(dt * self.rate)), len(samples))
            self._steps = self.bank.push(samples[len(samples) - new:])
            self._listen_quality(now)
            self._fast_levels(levels, self._steps, dt)
            self._fill_bass(levels)
        bands, rises = [], []
        if not self.legacy:
            return levels, self._decide(levels, raw, flux, fast, dt)
        for i, (sl, (_n, _lo, _hi, att, rel)) in enumerate(zip(self.b8_slices, BANDS8)):
            e = float(math.sqrt(float(np.mean(mag[sl] ** 2)))) if sl.stop > sl.start else 0.0
            self.b8_peak[i] = max(e, self.b8_peak[i] * 0.5 ** (dt / PEAK_HALF_LIFE_S))
            top = max(self.b8_peak[i], BANDS8_GATE * 6.0)
            n = min(max((e - BANDS8_GATE) / (top - BANDS8_GATE), 0.0), 1.0)
            prev = self.b8_smooth[i]
            self.b8_smooth[i] += (n - prev) * _coef(dt, att if n > prev else rel)
            bands.append(self.b8_smooth[i])
            rises.append(min(max((self.b8_smooth[i] - prev) / dt, 0.0), RISE_MAX) if dt > 0 else 0.0)
        levels["bands"], levels["band_rise"] = bands, rises            # enveloppes continues par bande et leur montee (voir core.audio_layers.BAND_SOURCES)
        beat = self._detect_kick(raw["bass"], dt, now, fast)
        spec = mag[self._att].copy()
        self._snare = False
        if self.classify:
            beat = self._classify(beat, spec, now)
        levels["edge_snare"] = self._snare                    # attaque rangee dans la famille « caisse claire » (source « snare », #164)
        self._mag_hist.append((now, spec))
        while self._mag_hist and now - self._mag_hist[0][0] > SPEC_KEEP_S:
            self._mag_hist.popleft()
        levels["edge_hit"] = self.det_hit.update(raw["high"], dt, now, max(self.sensitivity, 0.05) * self.hit_sens)
        for name, det in self.det_layer.items():          # kick de la couche : le kick commun a sensibilite 1, sinon son detecteur
            mult = self.layer_sens[name]
            own = det.update(raw["bass"], dt, now, max(self.sensitivity, 0.05) * mult, self._wide)
            levels["edge_" + name] = beat if abs(mult - 1.0) < 1e-6 else own
        self._publish_raw(levels, raw, flux)
        return levels, beat

    def _decide(self, levels: dict, raw: dict, flux: float, fast: bool, dt: float) -> bool:
        """Attaques du bloc (engine.drums) : kick, snare et hat sont INDEPENDANTS, une meme attaque peut etre un kick et une snare. `frappes` reste
        « toutes les attaques aigues » (hats et snares) ; `force` module l'effet (une ghost note donne un petit effet)."""
        self.elapsed += dt
        found = self._drum_events(fast)
        beat = "kick" in found
        if beat:
            self.last_beat = self._clock                      # periode refractaire du detecteur temporel
        for name, mult in self.layer_sens.items():            # une couche a sa propre sensibilite : sa variante du kick
            levels["edge_" + name] = beat if abs(mult - 1.0) < 1e-6 else "kick:" + name in found
        hat, snare = found.get("hat", 0.0), found.get("snare", 0.0)
        levels["edge_hat"], levels["edge_snare"], levels["edge_hit"] = hat > 0.0, snare > 0.0, max(hat, snare) > 0.0
        levels["force"] = {"hat": hat, "snare": snare, "hit": max(hat, snare)}
        self._publish_raw(levels, raw, flux)
        levels["beat_bpm"] = self.drums.beat_bpm()            # tempo de la batterie : core.rhythm le prefere au tempo du son entier
        return beat

    @staticmethod
    def _publish_raw(levels: dict, raw: dict, flux: float) -> None:
        levels["flux"] = flux                                  # flux d'attaques : le tempo se lit sur sa periodicite (core.tempo), sans dependre des kicks
        levels["raw_bass"] = raw["bass"]
        levels["raw_mid"], levels["raw_high"], levels["raw_rms"] = raw["mid"], raw["high"], raw["rms"]       # bruts (hors auto-gain) pour les phases du morceau

    def _listen_quality(self, now: float) -> None:
        m, regs, _power, _ages = self._steps
        if m:
            low, body, air = (float((regs[n] ** 2).mean()) for n in ("low", "body", "air"))
            self.quality.update(now, low, body, air, low + body + air + float((regs["mid"] ** 2).mean()) + float((regs["pres"] ** 2).mean()))

    def _fill_bass(self, levels: dict) -> None:
        """Au telephone il n'y a pas de graves : les sources basses et sub liraient du souffle (ou rien). Elles prennent, en fondu, la bande la plus
        grave qui existe : le corps (150-400 Hz)."""
        w = self.quality.phone
        if w <= 0.0:
            return
        k = [b[0] for b in BANDS8].index("corps")

        def mix(bass: float, body: float) -> float:
            return bass + (body - bass) * w
        for d, bands in ((levels, levels["bands"]), (levels["peaks"], levels["peaks"]["bands"])):
            d["bass"] = mix(d["bass"], bands[k])
            bands[0], bands[1] = mix(bands[0], bands[k]), mix(bands[1], bands[k])

    def _drum_events(self, fast: bool) -> dict:
        """{instrument (ou variante « kick:bg »): force 0..1} entendus dans ce bloc ; `attack_age` = retard de la decision sur l'attaque."""
        m, regs, _power, ages = self._steps
        if not m:
            return {}
        self.drums.sort = self.classify
        s = max(self.sensitivity, 0.05)
        weak = 1.0 - PHONE_HAT_LOSS * self.quality.phone      # au telephone les hats faibles sont noyes : mieux vaut en manquer que clignoter sur du souffle
        sens = {"kick": s, "snare": s * weak, "hat": s * self.hit_sens * weak}
        sens.update({"kick:" + n: s * mult for n, mult in self.layer_sens.items() if abs(mult - 1.0) >= 1e-6})
        out: dict = {}
        for inst, steps, force in self.drums.push(regs, sens):
            out[inst] = max(force, out.get(inst, 0.0))
            self.attack_age[inst] = steps * self.drums.h + ages[-1]
        if fast and "kick" not in out:
            for key in self.drums.early(sens):
                out[key] = 0.8                            # attendu et franc ; l'attaque a commence il y a quelques ms
                self.attack_age[key] = EARLY_AGE_S
        return out

    def _fast_levels(self, levels: dict, steps: tuple, dt: float) -> None:
        """Enveloppes par registre, avancees pas par pas (2,7 ms) : remplace bass / mid / high, `bands` et `band_rise`. `peaks` = leur maximum dans ce
        bloc : une attaque breve tombee entre deux lectures n'est jamais perdue (voir `AudioAnalyzer.latest`)."""
        m, _regs, power, _ages = steps
        h = self.bank.hop / self.rate
        decay = 0.5 ** (h / PEAK_HALF_LIFE_S)
        quiet = 1.0 - PHONE_GATE * self.quality.phone         # un telephone joue 30 dB plus bas : le seuil de silence descend avec lui
        top_env, rise = {}, {}
        for name, (_parts, att, rel) in FAST_BANDS.items():
            gate, peak, env = self._fast_gate[name] * quiet, self._fast_peak[name], self._fast_env[name]
            up, down, start, best = _coef(h, att), _coef(h, rel), env, 0.0
            for e in power[name].tolist():
                peak = max(e, peak * decay)
                n = min(max((e - gate) / (max(peak, gate * 6.0) - gate), 0.0), 1.0)
                env += (n - env) * (up if n > env else down)
                best = max(best, env)
            self._fast_peak[name], self._fast_env[name] = peak, env
            top_env[name], rise[name] = max(best, env), min(max((env - start) / dt - RISE_FLOOR, 0.0), RISE_MAX) if dt > 0 else 0.0
        for name in HOLD_KEYS:
            levels[name] = self._fast_env[name]
        names = [b[0] for b in BANDS8]
        levels["bands"] = [self._fast_env[n] for n in names]
        levels["band_rise"] = [rise[n] for n in names]
        levels["peaks"] = {**{n: top_env[n] for n in HOLD_KEYS}, "bands": [top_env[n] for n in names]}

    def _classify(self, candidate: bool, spec, now: float) -> bool:
        """Attaque detectee -> kick ou pas. Tant que le morceau n'a pas deux familles de sons nettes, la detection part tout de suite (comme avant) et
        sert seulement a apprendre ; sinon elle est retenue `ATTACK_HOLD_S`, decrite par le spectre qui vient d'apparaitre, et ne part que si c'est un kick."""
        fire = False
        ref = self._spec_before(now) if candidate and self._pending is None else None
        if ref is not None:
            now_fire = not self.kick_class.armed
            self.ref_age = now - ref[0]
            self._pending = (now, ref[1], now_fire)
            fire = now_fire
        elif self._pending is not None and now - self._pending[0] >= ATTACK_HOLD_S:
            t0, pre, already = self._pending
            self._pending = None
            attack = np.maximum(spec - pre, 0.0)
            total = float(attack.sum())
            if total > 1e-9:
                low = math.log10(float((attack * self._att_low).sum()) + 1e-6)
                kick = self.kick_class.is_kick(low)
                self._snare = self.kick_class.armed and not kick and not already      # deux familles nettes et celle sans graves : une caisse claire
                self.kick_class.observe(low)
                if not already:
                    fire = kick
            elif not already:
                fire = True
        elif candidate:
            fire = not self.kick_class.armed
        return fire

    def _spec_before(self, now: float):
        """(instant, spectre) le plus recent qui a au moins ATTACK_LOOKBACK_S ; None si l'historique est encore trop court (debut)."""
        for t, spec in reversed(self._mag_hist):
            if now - t >= ATTACK_LOOKBACK_S - 1e-9:
                return (t, spec)
        return None

    def _fast_attack(self, samples, dt: float, now: float) -> bool:
        """Attaque rapide : les echantillons NEUFS (ceux du dernier pas, dt secondes) ramenes a ~1 kHz puis passes au detecteur temporel."""
        if not self.fast_attack:
            return False
        n = min(int(round(dt * self.rate)), len(samples))
        if n <= 0:
            return False
        x = np.concatenate((self._fast_carry, samples[len(samples) - n:]))
        g = self._fast_group
        m = len(x) // g
        self._fast_carry = x[m * g:]
        if m == 0:
            return False
        blocks = x[:m * g].reshape(m, g)
        chunk = blocks.mean(axis=1).tolist()
        broad = (blocks * blocks).mean(axis=1).tolist()
        return self.fast.update(chunk, broad, g / self.rate, now, self.sensitivity, self.last_beat, self.elapsed + dt > KICK_WARMUP_S, KICK_REFRACTORY_S)

    def _detect_kick(self, b: float, dt: float, now: float, fast: bool = False) -> bool:
        """Kick = energie basses nettement au-dessus d'une ligne de base glissante :
        b - base > k * ecart-type ET b > base * ratio (seuil adaptatif, donc insensible
        au niveau du micro), avec periode refractaire. `sensitivity` > 1 abaisse les seuils.
        """
        self.elapsed += dt
        s = max(self.sensitivity, 0.05)
        ratio = 1.0 + KICK_RATIO_EXTRA / s
        k = (KICK_K if self.elapsed > KICK_SETTLE_S else KICK_K_SETTLE) / s
        if self.baseline is None:
            self.baseline = b
        base = self.baseline
        dev = b - base
        std = math.sqrt(self.dev2)

        beat = (self.elapsed > KICK_WARMUP_S
                and now - self.last_beat > KICK_REFRACTORY_S
                and b > KICK_MIN
                and b > self.prev_bass
                and b > base * ratio
                and dev > k * std)
        rise = self.wide_rise.check(self._wide, dt, now, s, self.last_beat, self.elapsed > KICK_WARMUP_S, KICK_REFRACTORY_S)
        self.beat_path = "fft" if beat else ""             # quel critere a declenche (diagnostic du banc)
        if rise and not beat:                             # montee rapide sur la bande large : telephone sans basses, kick sature a longue queue
            beat = True
            self.beat_path = "large"
        if fast and not beat:                             # attaque rapide (temporelle) : le meme kick, quelques ms apres son debut au lieu de ~30
            beat = True
            self.beat_path = "rapide"
        if beat:
            self.last_beat = now

        # Statistiques mises a jour hors des kicks: l'ecart-type decrit le "bruit" ambiant.
        if now - self.last_beat > 0.3:
            self.dev2 += (dev * dev - self.dev2) * _coef(dt, DEV_TAU_S)
        tau = BASELINE_RISE_TAU_S if b > base else BASELINE_FALL_TAU_S
        self.baseline = base + (b - base) * _coef(dt, tau)
        self.prev_bass = b
        return beat


class RingBuffer:
    """Tampon circulaire mono float32, ecriture par le callback audio, lecture par l'analyse."""

    def __init__(self, size: int = 1 << 16):
        self.size = size
        self.buf = np.zeros(size, dtype=np.float32)
        self.pos = 0
        self.total = 0
        self.lock = threading.Lock()
        self.event = threading.Event()
        self.stamps: deque = deque(maxlen=STAMP_KEEP)       # (echantillons ecrits en tout, instant monotonic du dernier echantillon du bloc)

    def write(self, x, t_end: float | None = None) -> None:
        """`t_end` : instant (time.monotonic) auquel le DERNIER echantillon du bloc a ete capture (le callback audio le deduit de
        l'horodatage du pilote) ; sans lui, l'instant de l'ecriture."""
        x = np.asarray(x, dtype=np.float32)
        n = len(x)
        if t_end is None:
            t_end = time.monotonic()
        if n >= self.size:
            x = x[-self.size:]
            n = self.size
        with self.lock:
            end = self.pos + n
            if end <= self.size:
                self.buf[self.pos:end] = x
            else:
                k = self.size - self.pos
                self.buf[self.pos:] = x[:k]
                self.buf[:n - k] = x[k:]
            self.pos = end % self.size
            self.total += n
            self.stamps.append((self.total, t_end))
        self.event.set()

    def time_at(self, index: int, rate: float) -> float | None:
        """Instant (time.monotonic) de capture de l'echantillon numero `index` (compte depuis le debut : `index` = `total` donne la fin du
        dernier bloc ecrit). None tant qu'aucun bloc n'est ecrit."""
        with self.lock:
            if not self.stamps:
                return None
            total, t_end = self.stamps[-1]
            if index >= total:                         # cas courant (fin du dernier bloc) : sans copier ni parcourir l'historique
                return t_end + (index - total) / rate
            found = None
            for total, t_end in reversed(self.stamps):
                if total < index:
                    break
                found = (total, t_end)
        total, t_end = found if found is not None else (total, t_end)
        return t_end - (total - index) / rate

    def latest(self, n: int):
        out = np.zeros(n, dtype=np.float32)
        with self.lock:
            valid = min(n, self.total, self.size)
            if valid:
                idx = (self.pos - valid + np.arange(valid)) % self.size
                out[n - valid:] = self.buf[idx]
        return out


def synth_audio_block(start: int, n: int, rate: int, bpm: float = 120.0, rng=None):
    """Kick 60 Hz a `bpm` + tic aigu a contretemps + leger bruit de fond."""
    rng = rng or np.random.default_rng(0)
    t = (start + np.arange(n)) / rate
    period = 60.0 / bpm
    ph = t % period
    kick = 0.6 * np.sin(2 * np.pi * 60.0 * ph) * np.exp(-ph / 0.07)
    hp = ph - period / 2
    hat = np.where(hp > 0, rng.standard_normal(n) * 0.12 * np.exp(-np.clip(hp, 0, None) / 0.02), 0.0)
    return (kick + hat + rng.standard_normal(n) * 0.002).astype(np.float32)


class SyntheticAudio:
    """Source audio de test : ecrit des blocs synthetiques dans le ring, au rythme reel."""

    def __init__(self, ring: RingBuffer, rate: int = 48000, block: int = 512, bpm: float = 120.0):
        self.ring, self.rate, self.block, self.bpm = ring, rate, block, bpm
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        rng = np.random.default_rng(1)
        idx = 0
        t_next = time.monotonic()
        while not self._stop.is_set():
            self.ring.write(synth_audio_block(idx, self.block, self.rate, self.bpm, rng))
            idx += self.block
            t_next += self.block / self.rate
            delay = t_next - time.monotonic()
            if delay > 0:
                time.sleep(delay)


def find_input_device(query: str | None, dshow_name: str | None = None):
    """Index sounddevice d'une entree, ou None pour le defaut. Correspondance par
    sous-chaine (insensible a la casse) ; WASAPI prefere. Un numero est pris tel quel."""
    devices = sd.query_devices()
    hostapis = sd.query_hostapis()
    inputs = [(i, d) for i, d in enumerate(devices) if d["max_input_channels"] > 0]

    def rank(item):
        return 0 if "WASAPI" in hostapis[item[1]["hostapi"]]["name"] else 1

    def match(name: str):
        q = name.lower()
        found = sorted((c for c in inputs if q in c[1]["name"].lower()), key=rank)
        return found[0][0] if found else None

    if query:
        if query.isdigit():
            return int(query)
        idx = match(query)
        if idx is None:
            print(f"Aucune entree sounddevice ne contient '{query}'. Disponibles:", file=sys.stderr)
            print_audio_devices(file=sys.stderr)
            sys.exit(2)
        return idx
    if dshow_name:
        idx = match(dshow_name)
        if idx is not None:
            return idx
        print(f"Note: '{dshow_name}' introuvable cote sounddevice, entree par defaut "
              "utilisee (voir --audio-device).", file=sys.stderr)
    for api in hostapis:
        if "WASAPI" in api["name"] and api["default_input_device"] >= 0:
            return api["default_input_device"]
    return None


# Entrees DirectShow qui ne sont pas un micro (boucle de sortie, cables virtuels...) : jamais choisies d'office.
NOT_A_MIC = ("stereo mix", "mixage", "loopback", "what u hear", "virtual", "cable", "voicemeeter", "vb-audio", "obs",
             "nvidia broadcast", "steam streaming")
MIC_WORDS = ("microphone", "micro", "mic", "array", "headset", "casque")


def pick_default_device(dshow_names: list[str], system_default: str | None = None) -> str | None:
    """Entree DirectShow a utiliser quand l'utilisateur n'en a pas choisi : le micro du PC. Ordre : celle qui correspond
    a l'entree par defaut de Windows (noms tronques a 31 caracteres cote DirectShow), puis un nom de micro evident, puis
    la premiere qui n'est pas une boucle ou un cable virtuel, puis la premiere. Pure (testable sans materiel)."""
    if not dshow_names:
        return None
    real = [n for n in dshow_names if not any(w in n.lower() for w in NOT_A_MIC)] or list(dshow_names)
    if system_default:
        sysname = system_default.lower().strip()
        for n in real:
            low = n.lower().strip()
            if low == sysname or sysname.startswith(low) or low.startswith(sysname):
                return n
    for n in real:
        if any(w in n.lower() for w in MIC_WORDS):
            return n
    return real[0]


def system_default_input_name() -> str | None:
    """Nom de l'entree audio par defaut de Windows (sounddevice), ou None."""
    try:
        index = sd.default.device[0]
        if index is None or index < 0:
            index = sd.query_hostapis(sd.default.hostapi)["default_input_device"]
        return str(sd.query_devices(index)["name"]) if index is not None and index >= 0 else None
    except Exception:
        return None


def print_audio_devices(file=sys.stdout) -> None:
    hostapis = sd.query_hostapis()
    print("Entrees sounddevice (utilise --audio-device <sous-chaine ou numero>):", file=file)
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            api = hostapis[d["hostapi"]]["name"]
            print(f"  {i:3d}  [{api}] {d['name']}  ({d['default_samplerate']:.0f} Hz)", file=file)


class SoundDeviceInput:
    """Capture sounddevice en callback (mono, blocs courts) vers un RingBuffer ; chaque bloc est date a sa capture."""

    def __init__(self, device, ring: RingBuffer, blocksize: int | None = None):
        blocksize = blocksize or capture_block()
        self.blocksize = blocksize
        self.overflows = OverflowCounter()
        info = sd.query_devices(device, "input")
        self.rate = int(info["default_samplerate"])
        self.name = info["name"]
        self.channels = max(1, min(2, int(info["max_input_channels"])))
        try:
            self.capture_device = int(info["index"])      # numero sounddevice : l'enregistrement l'ouvre aussi, dans un processus a part (engine.audio_capture)
        except (KeyError, TypeError, ValueError):
            self.capture_device = None                    # entree sans numero connu : l'enregistrement ecoute dans le programme
        self.ring = ring
        self.tap = None                  # point d'ecoute de l'enregistrement : tap(bloc stereo float32 copie, instant de fin, perte signalee) ; None = aucun cout
        self.tap_errors = 0
        self._prev_end = None            # fin du bloc precedent (horloge des blocs) : un saut = bloc perdu, meme sans drapeau du pilote
        self.stream = sd.InputStream(
            device=device, channels=self.channels, samplerate=self.rate, blocksize=blocksize,
            dtype="float32", latency=CAPTURE_LATENCY_S, callback=self._callback)
        self.capture_latency_s = CAPTURE_LATENCY_S

    def _callback(self, indata, frames, time_info, status):
        now = time.monotonic()
        lost = bool(status) and bool(getattr(status, "input_overflow", False))             # blocs perdus signales par le pilote (pas les autres alertes, au demarrage du flux)
        if status:
            self.dropped = getattr(self, "dropped", 0) + 1
            if lost:
                self.overflows.note(now)
        t_end = now - capture_age(time_info, frames, self.rate)
        oc = getattr(self, "overflows", None)
        if oc is not None and block_gap(getattr(self, "_prev_end", None), t_end, frames, self.rate) and not getattr(status, "input_overflow", False):
            self.dropped = getattr(self, "dropped", 0) + 1
            oc.note(now)
        self._prev_end = t_end
        self.ring.write(indata[:, 0] if self.channels == 1 else indata.mean(axis=1), t_end)
        tap = self.tap
        if tap is not None:              # enregistrement en cours : le bloc stereo est copie (le pilote reutilise son tampon) ; une erreur ici ne touche jamais l'analyse
            try:
                tap(indata.copy() if self.channels == 2 else np.repeat(indata, 2, axis=1), t_end, lost)
            except Exception:
                self.tap_errors += 1

    def start(self):
        self.stream.start()

    def stop(self):
        self.stream.stop()
        self.stream.close()

    def overflow_burst(self, now: float) -> bool:
        return self.overflows.burst(now)

    @property
    def latency_ms(self) -> float:
        return min(float(self.stream.latency) * 1000.0, ANNOUNCED_LATENCY_CAP_MS)


def capture_latency_ms(src) -> float:
    """Latence annoncee par l'entree (`SoundDeviceInput.latency_ms`, une PROPRIETE), 0 si inconnue. La boucle de rendu l'appelait comme une
    fonction : TypeError avale, l'avance automatique prenait toujours 0 faute d'horodatage du pilote."""
    try:
        val = getattr(src, "latency_ms", None) if src is not None else None
        val = val() if callable(val) else val
        return float(val) if val is not None else 0.0
    except Exception:
        return 0.0


class AudioAnalyzer:
    """Fil d'analyse : ring -> FeatureExtractor -> dernier etat lu par le fil GL."""

    def __init__(self, ring: RingBuffer, extractor: FeatureExtractor):
        self.ring = ring
        self.extractor = extractor
        self.lock = threading.Lock()
        self.levels = {"bass": 0.0, "mid": 0.0, "high": 0.0, "rms": 0.0, "raw_bass": 0.0}
        self._holds: dict[int, list] = {}       # fil lecteur -> [maxima depuis sa derniere lecture, instant de cette lecture]
        self.t_beat: float | None = None
        self.t_edge: dict[str, float | None] = {name: None for name in EDGES}
        self.force: dict[str, float] = {}       # force 0..1 de la derniere attaque (hats, snares, frappes)
        self.hits = 0                           # frappes aigues comptees (le strobe auto compte les nouvelles)
        self.beats = 0
        self.rhythm = Rhythm()                  # BPM et drop, nourris ici (kick par kick) : independants de la projection
        self.phase = PhaseTracker()             # phases du morceau (silence, ambiance, groove, montee, cassure, pic), nourries ici elles aussi
        self.pulse = PulseClock()               # horloge de pulsation calee sur les kicks reels (lot 4 : declenchement en avance)
        self.gate = LeadGate()
        self._kick_ages: deque = deque(maxlen=16)
        self.detect_ms: float | None = None     # retard de detection mesure sur les derniers kicks (Avance automatique, #500)
        self._pulse_last_k: dict = {}           # nom de grille -> dernier indice d'evenement vu (voir `_pulse_events`)
        self._pulse_wall: dict = {}             # nom de grille -> instant (monotonic) du dernier evenement
        self._pulse_usable = False
        self.pulse_events: dict = {}            # nom de grille -> nombre d'evenements emis (tests, diagnostic)
        self.grid_beat: int | None = None       # numero de temps continu depuis le « 1 » de la grille (None sans grille) : la teinte au rythme (#302)
        self.phrase_pos: int | None = None      # temps de la phrase de 32 (depuis le « 1 » de la grille) du dernier temps de la pulsation, None sans grille
        self._grid_info: tuple | None = None    # (position de la grille en temps, instant mural, periode du temps) a la derniere analyse : `grid_position` (#266)
        self._seen_drops = 0                    # drops de PhaseTracker deja transmis au Temps 1 auto
        self.lead_s = 0.0                      # Â« Avance Â» en secondes (reglage sync_lead_ms, ecrit par la boucle de rendu) ; 0 = on reagit a la detection
        self.pulse_info: dict = {"state": "absente", "confidence": 0.0, "phase": None, "period_ms": 0.0, "delta_ms": 0.0, "lead_ms": 0.0,
                                 "predicting": False, "predicted": 0, "reactive": 0}
        self._last_total = 0
        self._ages: deque = deque()             # (instant du traitement, retard de capture) sur AGE_FLOOR_S : leur plus petit = le retard stable
        self.audio_age_ms = 0.0                 # age du dernier echantillon analyse quand l'analyse en parle (capture + attente du fil), lisse
        self.audio_age_floor_ms = 0.0           # idem sans la gigue d'ordonnancement : le retard de capture Â« de croisiere Â»
        self.brain = None                       # journal du visualizer du cerveau (core.brain.BrainLog, #192), pose par la session ; None = rien n'est publie
        self._brain_phase: str | None = None    # derniere phase publiee
        self._brain_status_at = -1e9            # dernier statut publie (au plus un tous les BRAIN_STATUS_S)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.ring.event.set()

    def _audio_time(self, total: int, rate: float, now: float, dt: float) -> float:
        """Instant Â« sans gigue Â» de la fin de la fenetre analysee : instant de capture + le plus petit retard vu depuis AGE_FLOOR_S.
        Date les kicks du rythme (BPM, grille) a leur place dans le son, pas a l'heure ou le fil d'analyse a fini de les traiter.
        Sans horodatage de capture : `now`, comme avant."""
        t_end = self.ring.time_at(total, rate)
        if t_end is None:
            return now
        age = max(now - t_end, 0.0)
        ages = self._ages
        ages.append((now, age))
        while ages and now - ages[0][0] > AGE_FLOOR_S:
            ages.popleft()
        floor = min(a for _t, a in ages)
        self.audio_age_floor_ms = floor * 1000.0
        self.audio_age_ms += (age * 1000.0 - self.audio_age_ms) * _coef(dt, AGE_SMOOTH_TAU_S)
        return t_end + floor

    def _run(self):
        while not self._stop.is_set():
            if not self.ring.event.wait(0.1):
                continue
            rate = self.extractor.rate    # relu: l'entree audio peut changer en cours de route
            self.ring.event.clear()
            total = self.ring.total
            self._analyze(total, rate, time.monotonic())

    def _analyze(self, total: int, rate: float, now: float) -> None:
        """Un pas d'analyse : la fenetre qui finit a l'echantillon `total` du tampon, traitee a l'instant `now` (time.monotonic du fil ;
        injecte par les tests)."""
        new = total - self._last_total
        if new <= 0:
            return
        self._last_total = total
        dt = min(new / rate, 0.1)
        window = self.ring.latest(self.extractor.win_size)
        levels, beat = self.extractor.process(window, dt, now)
        edges = {name: bool(levels.pop("edge_" + name, False)) for name in EDGES}
        if beat and "kick" in getattr(self.extractor, "attack_age", ()):
            self._kick_ages.append(self.extractor.attack_age["kick"])
            self.detect_ms = detect_ms(self._kick_ages)
        fire = beat                                                  # l'effet Â« sur kick Â» part : a la detection, ou en avance (voir core/pulse.py)
        try:
            t_audio = self._audio_time(total, rate, now, dt)         # BPM, grille et phases : kicks dates dans le son, sans la gigue du fil
            self.rhythm.update(t_audio, levels, beat)
            grid = self.rhythm.grid
            # numero de temps continu de la grille (teinte au rythme, #302) : change au passage du temps, avec ou sans kick ; l'avance le fait partir en avance
            self.grid_beat = int(math.floor(grid.pos(t_audio + self.lead_s) + GRID_BEAT_EARLY)) if grid.active else None
            self._grid_info = (grid.pos(t_audio + self.lead_s), time.monotonic(), grid.period) if grid.active else None
            drops0 = self.phase.drops
            self.phase.update(t_audio, levels, beat, self.rhythm.state, self.rhythm.bpm)
            if self.phase.drops != self._seen_drops:          # le kick revient apres un vide : ce kick est le « 1 » d'une phrase (Temps 1 auto)
                self._seen_drops = self.phase.drops
                self.rhythm.on_drop(self.phase.drop_kick if self.phase.drop_kick is not None else t_audio)
            fire = self._lead_step(t_audio, beat)
        except Exception:               # le rythme et les phases sont un confort : jamais d'arret de l'analyse pour eux
            fire = beat
        else:
            if self.brain is not None:
                self._publish_brain(t_audio, now, levels, beat, edges, drops0)
        if fire != beat:                                             # les kicks des couches a sensibilite 1 sont ce meme kick : ils suivent
            for name in ("bg", "logo"):
                if abs(self.extractor.layer_sens.get(name, 1.0) - 1.0) < 1e-6:
                    edges[name] = fire
        peaks, force = levels.pop("peaks", None), levels.pop("force", {})
        with self.lock:
            self.levels = levels
            if peaks is not None:
                for hold in self._holds.values():
                    old = hold[0]
                    hold[0] = peaks if old is None else {k: ([max(a, b) for a, b in zip(v, old[k])] if k == "bands" else max(v, old[k])) for k, v in peaks.items()}
            for name, hit in edges.items():
                if hit:
                    self.t_edge[name] = now
                    if name in force:
                        self.force[name] = force[name]
                    if name == "hit":
                        self.hits += 1
            if fire:
                self.t_beat = now
                self.beats += 1

    def _publish_brain(self, t_audio: float, now: float, levels: dict, beat: bool, edges: dict, drops0: int) -> None:
        """Visualizer du cerveau (#192) : publie ce que l'analyse vient d'entendre, tel quel (aucun calcul nouveau). Les frappes, la phase et
        le drop sont dates dans le temps du son (`t_audio`) ; le statut part au plus tous les BRAIN_STATUS_S. Une panne du journal n'arrete
        jamais l'analyse."""
        try:
            brain = self.brain
            brain.set_clock(t_audio, now)
            if beat:
                brain.publish("kick", _unit01(levels.get("bass", 0.0)), t=t_audio)
            if edges.get("snare"):
                brain.publish("snare", _unit01(levels.get("force", {}).get("snare", levels.get("mid", 0.0))), t=t_audio)
            if edges.get("hat"):
                brain.publish("hihat", _unit01(levels.get("force", {}).get("hat", levels.get("high", 0.0))), t=t_audio)
            phase = self.phase
            if phase.phase != self._brain_phase:
                self._brain_phase = phase.phase
                brain.publish("phase", reason=phase.phase, t=t_audio)
                if phase.phase == "build":
                    brain.publish("build", t=t_audio)
            if phase.drops != drops0:
                drop_t = phase.drop_kick if phase.drop_kick is not None else t_audio
                brain.publish("drop", t=min(drop_t, t_audio))                     # jamais dans le futur (le journal purge par rapport au plus recent)
            if now - self._brain_status_at >= BRAIN_STATUS_S:
                self._brain_status_at = now
                rhythm, grid = self.rhythm, self.rhythm.grid
                brain.set_status(bpm=rhythm.bpm, confidence=rhythm.confidence, origin=grid.origin,
                                 grid=(grid.anchor, grid.period) if grid.active else None, phase=phase.phase, phase_since=phase.since)
        except Exception:                   # le cerveau est un affichage : jamais d'arret de l'analyse pour lui
            pass

    def _pulse_events(self, t_audio: float, lead: float) -> None:
        """Evenements de la grille de pulsation (temps, croches, doubles, mesure, phrases : `core.audio_layers.PULSE_GRIDS`), eux aussi en avance de `lead`.
        Un evenement = le franchissement de l'instant (temps predit - avance) ; l'instant de franchissement est garde pour `latest()` (`pulse_since`).
        Pulsation absente ou perdue : plus d'evenement, les sources de pulsation se taisent (voyant : Â« perdue Â»)."""
        clk = self.pulse
        usable = clk.anchor is not None and clk.confidence >= PULSE_USABLE
        self._pulse_usable = usable
        if not usable:
            self._pulse_last_k.clear()
            self.phrase_pos = None
            return
        wall = time.monotonic()
        grid = self.rhythm.grid
        if not grid.active:
            self.phrase_pos = None
        for name, (div, n) in PULSE_GRIDS.items():
            step = clk.period / div
            k = int(math.floor((t_audio + lead - clk.anchor) / step))
            last = self._pulse_last_k.get(name)
            if last is None:
                self._pulse_last_k[name] = k                        # premiere vue : rien ne part (pas d'evenement pour un temps deja passe)
                continue
            if k > last:
                self._pulse_last_k[name] = k
                if k - last > 2:
                    continue                                        # saut (horloge recreee, retard du fil) : pas de rafale
                if name == "pouls" and grid.active:                 # chaque temps : sa place dans la phrase, et les fins de cycles (#164, seulement avec une grille)
                    gb = grid.beat_index(clk.anchor + k * step)
                    self.phrase_pos = gb % PHRASE_BEATS
                    for end in END_GRIDS:
                        if cycle_end(end, gb):
                            self._pulse_wall[end] = wall
                            self.pulse_events[end] = self.pulse_events.get(end, 0) + 1
                if n > 1:
                    gi = grid.beat_index(clk.anchor + k * step) if grid.active else k       # Â« 1 temps sur N Â» : compte depuis le Â« 1 Â» de la grille si elle existe
                    if gi % n != 0:
                        continue
                self._pulse_wall[name] = wall
                self.pulse_events[name] = self.pulse_events.get(name, 0) + 1

    def _lead_step(self, t_audio: float, beat: bool) -> bool:
        """Pulsation et avance : alimente l'horloge (kicks reels) et dit si l'effet Â« sur kick Â» part maintenant. Avance 0 : exactement la detection."""
        rhythm = self.rhythm
        self.pulse.update(t_audio, beat, rhythm.bpm)
        allowed = rhythm.state == "idle" and getattr(self.phase, "phase", "groove") in ("groove", "peak")      # montee, cassure, drop : reactif
        fire = self.gate.step(t_audio, self.pulse, beat, max(float(self.lead_s), 0.0), allowed)
        self._pulse_events(t_audio, min(max(float(self.lead_s), 0.0), 0.6 * self.pulse.period))
        self.pulse_info = {"state": self.pulse.state, "confidence": round(self.pulse.confidence, 2), "phase": self.pulse.phase(t_audio), "wall": time.monotonic(),
                           "period_ms": self.pulse.period * 1000.0, "delta_ms": self.gate.delta_ms, "lead_ms": min(max(self.lead_s, 0.0), 0.6 * self.pulse.period) * 1000.0,
                           "predicting": self.gate.predicting(self.pulse, max(float(self.lead_s), 0.0), allowed), "predicted": self.gate.predicted, "reactive": self.gate.reactive}
        return fire

    def grid_position(self, wall: float) -> float | None:
        """Position (en temps, fractionnaire) de la grille « Temps 1 » depuis son « 1 » a l'instant mural `wall` ; None sans grille. Sert d'horloge aux automations
        en mesures (#266) : prolongee depuis la derniere analyse au pas du temps, pour ne pas avancer par a-coups."""
        info = self._grid_info
        if info is None:
            return None
        pos, at, period = info
        return pos + min(max(wall - at, 0.0), 0.5) / max(period, 1e-3)

    def _held(self, state: dict, wall: float) -> None:
        """Remplace les enveloppes breves par leur maximum depuis la derniere lecture DE CE FIL (le rendu et la fenetre de reglages lisent chacun a leur
        cadence : l'un ne vide pas le maximum de l'autre). Sous verrou."""
        me = threading.get_ident()
        hold = self._holds.get(me)
        if hold is not None and hold[0] is not None:
            for k, v in hold[0].items():
                state[k] = [max(a, b) for a, b in zip(v, state.get(k) or v)] if k == "bands" else max(v, state.get(k, 0.0))
        self._holds[me] = [None, wall]
        if len(self._holds) > 2:
            self._holds = {k: h for k, h in self._holds.items() if wall - h[1] < READER_FORGET_S}

    def latest(self) -> dict:
        with self.lock:
            state = dict(self.levels)
            self._held(state, time.monotonic())
            t_beat = self.t_beat
            t_edge, force = dict(self.t_edge), dict(self.force)
            state["beats"] = self.beats
            state["hits"] = self.hits
        state["phase"] = self.phase.snapshot()                  # phase du morceau et multiplicateurs lisses (voir core/phase.py)
        state["beat_index"] = self.rhythm.beat_index          # numero de temps depuis le Â« 1 Â» de la grille (None sans grille)
        state["grid_beat"] = self.grid_beat                   # idem mais continu (sans kick) : la teinte au rythme
        state["audio_age_ms"] = self.audio_age_ms             # retard de capture + attente du fil d'analyse (0 sans horodatage de capture)
        state["audio_age_floor_ms"] = self.audio_age_floor_ms
        pulse = dict(self.pulse_info)                          # pulsation calee / libre / perdue, ecart prediction - detection (voir core/pulse.py)
        now_wall = time.monotonic()
        if pulse.get("phase") is not None and pulse.get("period_ms", 0.0) > 0.0 and "wall" in pulse:        # phase a l'instant de la lecture (l'analyse date de quelques ms)
            pulse["phase_now"] = (pulse["phase"] + (now_wall - pulse["wall"]) * 1000.0 / pulse["period_ms"]) % 1.0
        else:
            pulse["phase_now"] = None
        state["pulse"] = pulse
        state["pulse_since"] = ({name: min(now_wall - w, BEAT_IDLE_S) for name, w in self._pulse_wall.items()} if self._pulse_usable else {})
        state["phrase_pos"] = self.phrase_pos if self._pulse_usable and self.rhythm.grid.active else None      # temps de la phrase (0..31) : renforts de fin de cycle
        state["one_origin"] = self.rhythm.grid.origin if self.rhythm.grid.active else None      # d'ou vient le « 1 » (manuel / drop / reprise)
        state["lead_s"] = self.lead_s
        quality = getattr(self.extractor, "quality", None)
        state["input"] = quality.snapshot() if quality is not None else {}
        since = BEAT_IDLE_S if t_beat is None else min(time.monotonic() - t_beat, BEAT_IDLE_S)
        state["since_beat"] = since
        bpm = self.rhythm.bpm                                    # retombees raccourcies quand le tempo est rapide (core.audio_layers.decay_s, #498)
        state["beat"] = math.exp(-since / decay_s("beat", bpm)) if t_beat is not None else 0.0
        now = time.monotonic()
        for name, te in t_edge.items():                          # frappes aigues et kicks par couche (voir core/audio_layers.py)
            gap = BEAT_IDLE_S if te is None else min(now - te, BEAT_IDLE_S)
            sharp = name in ("hit", "snare", "hat")              # frappes, caisse claire et hats : enveloppe vive ; kicks des couches : celle du kick
            key = name if sharp else "beat_" + name
            state["since_" + name] = gap
            state[key] = force.get(name, 1.0) * math.exp(-gap / decay_s(key if sharp else "beat", bpm)) if te is not None else 0.0
        return state
