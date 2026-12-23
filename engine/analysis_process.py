"""Capture et analyse du son dans un PROCESSUS A PART (#497).

Pourquoi : l'analyse etait un fil du programme. Quand l'interface ou le rendu garde le verrou Python (gels de 1,7 a 5,9 s mesures en Mode VJ), elle attendait :
kicks perdus ou dates en retard. Ici un petit programme sans interface ni GL fait tourner l'`AudioController` HABITUEL (capture, garde des blocs, analyse, rythme,
phases, pulsation) et publie son dernier etat en memoire partagee ; le programme principal le lit sans jamais attendre.

  * `Mailbox` : une boite a lettres (deux cases, numero et somme de controle). Le dernier message gagne ; une lecture pendant une ecriture est refaite, jamais melangee ;
  * `SharedRing` : le son brut (mono pour les modes Snap / Ridge / Sphere, stereo pour l'ecoute de l'enregistrement), ecrit par le fils, lu par le programme ;
  * cote fils : `PublishingAnalyzer`, `main` ;
  * cote programme : `RemoteController` (meme interface qu'`AudioController`), `RemoteAnalyzer` (meme interface qu'`AudioAnalyzer` : `latest()`, `rhythm`, `phase`...).

Trois voies : etat (fils -> programme, une fois par bloc) ; reglages et appuis « Temps 1 » (programme -> fils, `Mailbox`, chaque appui numerote et acquitte) ;
demandes rares (changer d'entree) en lignes JSON sur stdin / stdout. stdin ferme = le programme est mort : le fils s'arrete, jamais d'orphelin.
Horloge : `time.monotonic()`, celle du systeme, la meme dans les deux processus.
Fils mort ou muet : relance par `RemoteController._watch`, le rythme (compteurs, grille) repart de la ou il en etait. Fils impossible a lancer : `make_controller` rend
l'`AudioController` dans le programme. `CASUAL_AUDIO_INTERNE=1` force ce repli (comparaisons).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import types
import zlib
from collections import deque
from multiprocessing import shared_memory

if __name__ == "__main__":                              # lance comme un script : la racine du programme, pas engine/, et aucun module graphique
    _here = os.path.dirname(os.path.abspath(__file__))         # Python embarque du portable : le dossier du script n'est PAS dans sys.path, ne rien ecraser
    sys.path[:] = [os.path.dirname(_here)] + [p for p in sys.path if os.path.abspath(p) != _here]
    os.environ["CASUAL_SANS_IMAGE"] = "1"

import numpy as np

from core import sessionlog
from core.rhythm import BeatGrid
from engine.audio import EDGES, AudioAnalyzer, FeatureExtractor, RingBuffer, SoundDeviceInput
from engine.session import AudioController

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_ABOVE_NORMAL = getattr(subprocess, "ABOVE_NORMAL_PRIORITY_CLASS", 0)
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MONO_FRAMES = 1 << 21              # ~43 s a 48 kHz : les modes Snap / Ridge lisent des photos de plusieurs secondes
STEREO_FRAMES = 1 << 18            # ~5 s : l'ecoute de l'enregistrement (repli) survit a un gel du programme
STATE_BYTES, CONTROL_BYTES = 1 << 16, 1 << 14
PEAKS_KEPT = 24                    # maxima des derniers pas (~0,25 s) : une attaque breve entre deux images n'est pas perdue
MARKS_KEPT = 32                    # dernieres attaques datees
BRAIN_KEPT = 48
READY_TIMEOUT_S = 10.0
WATCH_EVERY_S = 0.25
SILENT_S = 1.5                     # plus de battement depuis ce temps alors que le processus vit : il est bloque
PULSE_S = 0.2                      # battement du fils
RETRY_S = 3.0                      # entre deux relances qui echouent (entree debranchee)
RPC_TIMEOUT_S = 12.0
TAP_EVERY_S = 0.01


# --- memoire partagee ---------------------------------------------------------------------------------

class Mailbox:
    """Dernier message (dict JSON) d'un ecrivain a des lecteurs, sans verrou entre les processus. Deux cases : l'ecrivain remplit celle que personne ne lit, puis
    publie son numero. Le lecteur verifie numero et somme de controle ; s'il a ete double, il relit."""

    HEAD = 8                       # entiers de 64 bits : [numero publie, -, (numero, longueur, somme) x 2]

    def __init__(self, buf, size: int):
        self.cap = (size - 8 * self.HEAD) // 2
        self.head = np.frombuffer(buf, np.int64, self.HEAD)
        self.data = [np.frombuffer(buf, np.uint8, self.cap, 8 * self.HEAD + i * self.cap) for i in (0, 1)]

    def write(self, obj: dict) -> None:
        raw = json.dumps(obj, separators=(",", ":"), default=_plain).encode()
        if len(raw) > self.cap:
            raise ValueError(f"message trop long ({len(raw)} octets)")
        n = int(self.head[0]) + 1
        i = n % 2
        at = 2 + 3 * i
        self.head[at] = -1                                    # case en travaux
        self.data[i][:len(raw)] = np.frombuffer(raw, np.uint8)
        self.head[at + 1], self.head[at + 2] = len(raw), zlib.crc32(raw)
        self.head[at] = n
        self.head[0] = n

    def read(self, last: int = 0) -> tuple[int, dict] | None:
        """(numero, message) s'il est plus recent que `last`, sinon None. Jamais bloquant."""
        for _ in range(8):
            n = int(self.head[0])
            if n == last or n <= 0:
                return None
            i = n % 2
            at = 2 + 3 * i
            size, crc = int(self.head[at + 1]), int(self.head[at + 2])
            if int(self.head[at]) != n or not 0 < size <= self.cap:
                continue
            raw = self.data[i][:size].tobytes()
            if int(self.head[at]) == n and zlib.crc32(raw) == crc:
                return n, json.loads(raw)
        return None

    def release(self) -> None:
        self.head, self.data = np.zeros(self.HEAD, np.int64), [np.zeros(self.cap, np.uint8)] * 2


class SharedRing(RingBuffer):
    """`RingBuffer` dont les echantillons et le compteur vivent en memoire partagee : un processus ecrit, l'autre lit (`latest`, `total`)."""

    HEAD_BYTES = 64

    def __init__(self, buf, size: int, channels: int = 1, offset: int = 0):
        self.head = np.frombuffer(buf, np.int64, 1, offset)
        self.stamps_shared = np.frombuffer(buf, np.float64, 3, offset + 8)      # instant du dernier echantillon, son numero, battement du fils
        self.channels = channels
        super().__init__(1)                                   # verrou, evenement, dates ; le tampon prive est remplace
        self.size = size
        flat = np.frombuffer(buf, np.float32, size * channels, offset + self.HEAD_BYTES)
        self.buf = flat if channels == 1 else flat.reshape(size, channels)
        self.pos = int(self.head[0]) % size                   # un fils relance continue le compte du precedent

    @staticmethod
    def bytes_for(size: int, channels: int = 1) -> int:
        return SharedRing.HEAD_BYTES + 4 * size * channels

    @property
    def total(self) -> int:
        return int(self.head[0])

    @total.setter
    def total(self, value: int) -> None:                      # RingBuffer.write : le compteur est publie APRES les echantillons
        if value:
            self.head[0] = value

    def stamp(self) -> tuple[int, float]:
        """(compteur, instant du dernier echantillon), pris ensemble."""
        for _ in range(100):
            total, t_end = self.total, float(self.stamps_shared[0])
            if self.stamps_shared[1] == total == self.total:
                break
        return total, t_end

    def write(self, x, t_end: float | None = None) -> None:
        t_end = time.monotonic() if t_end is None else t_end
        if self.channels == 1:
            super().write(x, t_end)
        else:
            x = np.asarray(x, np.float32)[-self.size:]
            idx = (self.pos + np.arange(len(x))) % self.size
            self.buf[idx] = x
            self.pos = (self.pos + len(x)) % self.size
            self.head[0] += len(x)
        self.stamps_shared[0] = t_end
        self.stamps_shared[1] = self.head[0]

    def latest(self, n: int):
        return self.span(self.total, n)

    def span(self, end: int, n: int):
        """Les `n` echantillons qui finissent au numero `end` (zeros avant le debut) ; relus si l'ecrivain les a recouverts pendant la copie."""
        shape = (n,) if self.channels == 1 else (n, self.channels)
        for _ in range(3):
            out = np.zeros(shape, np.float32)
            valid = min(n, end, self.size)
            if valid > 0:
                a = (end - valid) % self.size
                k = min(valid, self.size - a)
                out[n - valid:n - valid + k] = self.buf[a:a + k]
                if k < valid:
                    out[n - valid + k:] = self.buf[:valid - k]
            if self.total - (end - valid) <= self.size:
                return out
            end = self.total
        return out

    def release(self) -> None:
        shape = self.buf.shape
        self.head, self.stamps_shared = np.array(self.head), np.array(self.stamps_shared)
        self.buf = np.zeros((1,) + shape[1:], np.float32)
        self.size, self.pos = 1, 0


class Block:
    """Le bloc de memoire partagee et ses quatre parties."""

    def __init__(self, name: str | None = None):
        sizes = [STATE_BYTES, CONTROL_BYTES, SharedRing.bytes_for(MONO_FRAMES), SharedRing.bytes_for(STEREO_FRAMES, 2)]
        self.owner = name is None
        self.shm = shared_memory.SharedMemory(name=name, create=self.owner, size=sum(sizes))
        if not self.owner and os.name != "nt":                # Python 3.12 (hors Windows) : le fils ne doit pas detruire le bloc du programme en partant
            from multiprocessing import resource_tracker
            resource_tracker.unregister(self.shm._name, "shared_memory")
        buf = self.shm.buf
        self.state = Mailbox(buf[:sizes[0]], sizes[0])
        self.control = Mailbox(buf[sizes[0]:sizes[0] + sizes[1]], sizes[1])
        self.mono = SharedRing(buf, MONO_FRAMES, 1, sizes[0] + sizes[1])
        self.stereo = SharedRing(buf, STEREO_FRAMES, 2, sizes[0] + sizes[1] + sizes[2])

    def close(self) -> None:
        for part in (self.state, self.control, self.mono, self.stereo):
            part.release()
        try:
            self.shm.close()
        except BufferError:                                   # un fil lit encore une vue : le systeme liberera le bloc a la fin du programme
            self.shm.close = lambda: None
        if self.owner:
            try:
                self.shm.unlink()
            except OSError:
                pass


# --- cote fils ------------------------------------------------------------------------------------------

class BrainRelay:
    """Recoit ce que l'analyse publie pour le visualizer du cerveau et le garde pour le programme principal, qui le rejoue dans son journal."""

    def __init__(self) -> None:
        self.events: deque = deque(maxlen=BRAIN_KEPT)
        self.clock, self.fields, self.seq = None, None, 0

    def set_clock(self, t_audio: float, wall: float) -> None:
        self.clock = [t_audio, wall]

    def set_status(self, **fields) -> None:
        self.fields = fields

    def publish(self, family: str, strength: float = 1.0, reason: str = "", cause=None, **kw) -> None:
        self.seq += 1
        self.events.append([self.seq, family, float(strength), reason, cause, kw])


class PublishingAnalyzer(AudioAnalyzer):
    """L'analyse habituelle, qui lit ses reglages avant chaque pas et publie son etat apres."""

    def __init__(self, ring: RingBuffer, extractor: FeatureExtractor, block: Block):
        super().__init__(ring, extractor)
        self.block = block
        self.brain = BrainRelay()
        self._holds = {0: [None, 0.0]}
        self.recent_peaks: deque = deque(maxlen=PEAKS_KEPT)
        self.marks: deque = deque(maxlen=MARKS_KEPT)
        self.step = 0
        self._control_n, self._control, self._set_on = 0, None, None
        self._ack = 0
        self._resumed = False

    def _controls(self) -> None:
        got, ex = self.block.control.read(self._control_n), self.extractor
        if got is not None:
            self._control_n, self._control = got
        elif self._control is None or ex is self._set_on:
            return
        c, self._set_on = self._control, ex                   # extracteur recree (autre frequence) : les reglages se remettent
        ex.sensitivity, ex.hit_sens, ex.layer_sens = c["sensitivity"], c["hit_sens"], dict(c["layer_sens"])
        self.phase.calm_react, self.lead_s, self.rhythm.auto_one = c["calm_react"], c["lead_s"], c["auto_one"]
        resume = c.get("resume")
        if resume and not self._resumed:                      # relance : les compteurs et la grille continuent (sinon le strobe ou un drop partirait tout seul)
            self.beats, self.hits, self.rhythm.builds, self.rhythm.drop.drops = resume["beats"], resume["hits"], resume["builds"], resume["drops"]
            self.rhythm.grid.anchor, self.rhythm.grid.period, self.rhythm.grid.origin = resume["grid"]
            self._ack = resume["ack"]
        self._resumed = True
        for seq, name, args in c["commands"]:
            if seq > self._ack:
                self._ack = seq
                getattr(self.rhythm.grid, name)(*args)

    def _analyze(self, total: int, rate: float, now: float) -> None:
        try:
            self._controls()
        except Exception as exc:                              # un reglage illisible n'arrete jamais l'analyse
            print(f"Reglages de l'analyse : {exc}", file=sys.stderr)
        before, edges = self.t_beat, dict(self.t_edge)
        super()._analyze(total, rate, now)
        self.step += 1
        with self.lock:
            hold = self._holds[0]
            if hold[0] is not None:
                self.recent_peaks.append([self.step, hold[0]])
                hold[0] = None
        if self.t_beat != before:
            self.marks.append(["kick", self.t_beat])
        for name in EDGES:
            if self.t_edge[name] != edges[name]:
                self.marks.append([name, self.t_edge[name]])
        self.block.state.write(self.export())

    def export(self) -> dict:
        r, g, brain = self.rhythm, self.rhythm.grid, self.brain
        return {"step": self.step, "wall": time.monotonic(), "rate": self.extractor.rate, "levels": self.levels, "peaks": list(self.recent_peaks), "marks": list(self.marks),
                "t_beat": self.t_beat, "t_edge": self.t_edge, "force": self.force, "beats": self.beats, "hits": self.hits,
                "phase": self.phase.snapshot(), "grid_beat": self.grid_beat, "ages": [self.audio_age_ms, self.audio_age_floor_ms],
                "pulse_info": self.pulse_info, "pulse_wall": self._pulse_wall, "pulse_usable": self._pulse_usable, "phrase_pos": self.phrase_pos,
                "grid_info": self._grid_info, "quality": self.extractor.quality.snapshot(), "attack_age": self.extractor.attack_age, "detect_ms": self.detect_ms,
                "rhythm": {"bpm": r.bpm, "confidence": r.confidence, "state": r.state, "drops": r.drops, "builds": r.builds, "beat_index": r.beat_index,
                           "_last_kick": r._last_kick},
                "grid": [g.anchor, g.period, g.origin], "ack": self._ack,
                "brain": [brain.clock, brain.fields, list(brain.events)]}


def source_info(ctl: AudioController) -> dict:
    src = ctl.src
    return {"name": ctl.name, "rate": ctl.rate, "block": ctl.block, "channels": getattr(src, "channels", 1), "capture_device": getattr(src, "capture_device", None),
            "blocksize": getattr(src, "blocksize", 512), "capture_latency_s": getattr(src, "capture_latency_s", 0.1), "latency_ms": getattr(src, "latency_ms", 0.0),
            "device": ctl.device}


def _plain(value):
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="analysis_process")
    ap.add_argument("--shm", required=True)
    ap.add_argument("--device", default="null", help="numero ou nom JSON de l'entree, null = par defaut")
    ap.add_argument("--sensitivity", type=float, default=1.0)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--block", type=int, default=0)
    args = ap.parse_args(argv)
    out_lock = threading.Lock()
    out = sys.stdout
    sys.stdout = sys.stderr                                   # un print d'une bibliotheque ne se melange pas aux reponses

    def emit(obj: dict) -> None:
        with out_lock:
            out.write(json.dumps(obj, default=_plain) + "\n")
            out.flush()
    block = Block(args.shm)

    def pulse() -> None:                                      # le programme distingue un fils bloque d'une entree muette
        while True:
            block.mono.stamps_shared[2] = time.monotonic()
            time.sleep(PULSE_S)

    def factory(device, ring, blocksize=None):
        src = SoundDeviceInput(device, ring, blocksize=blocksize)
        src.tap = lambda b, t_end, _lost: block.stereo.write(b, t_end)
        return src
    try:
        ctl = AudioController(block.mono, args.sensitivity, args.synthetic, json.loads(args.device), input_factory=factory, block=args.block or None,
                              on_message=lambda msg: emit({"message": msg, "info": source_info(ctl)}),
                              analyzer_factory=lambda ring, ex: PublishingAnalyzer(ring, ex, block))
        ctl.start()
    except (Exception, SystemExit) as exc:
        emit({"failed": f"{type(exc).__name__}: {exc}"[:300]})
        return 2
    threading.Thread(target=pulse, name="battement", daemon=True).start()
    emit({"ready": True, "info": source_info(ctl)})
    try:
        for line in sys.stdin:                                # finit quand le programme ferme stdin ou meurt
            try:
                req = json.loads(line)
                if req["op"] == "stop":
                    break
                if req["op"] == "switch":
                    ctl.switch(req["device"])
                elif req["op"] == "refresh":
                    if not ctl.refresh_devices():
                        raise RuntimeError("aucune entree audio ne s'ouvre")
                emit({"id": req["id"], "ok": True, "info": source_info(ctl)})
            except (Exception, SystemExit) as exc:
                emit({"id": req.get("id") if isinstance(locals().get("req"), dict) else None, "ok": False, "error": f"{exc}"[:300]})
    except (OSError, ValueError):
        pass
    ctl.stop()
    return 0


# --- cote programme principal ------------------------------------------------------------------------------

class RemoteGrid(BeatGrid):
    """La grille « Temps 1 » vue du programme : un appui agit tout de suite ici et part au fils, qui fait foi ensuite."""

    def __init__(self, send) -> None:
        super().__init__()
        self._send = send

    def set_one(self, now, bpm, last_kick=None, origin="manuel") -> None:
        super().set_one(now, bpm, last_kick, origin)
        self._send("set_one", [now, bpm, last_kick, origin])

    def anchor_at(self, t, bpm, origin) -> None:
        super().anchor_at(t, bpm, origin)
        self._send("anchor_at", [t, bpm, origin])

    def clear(self) -> None:
        super().clear()
        self._send("clear", [])


class RemotePhase:
    """Ce que le programme lit et regle de la phase du morceau."""

    def __init__(self, first: dict) -> None:
        self.calm_react = 1.0
        self.data = first

    def snapshot(self) -> dict:
        return dict(self.data)

    phase = property(lambda self: self.data["name"])
    drops = property(lambda self: self.data["drops"])


class RemoteAnalyzer(AudioAnalyzer):
    """Le miroir de l'analyse : `latest()` et les attributs lus par le rendu et la GUI viennent du dernier etat publie. Aucun fil, aucune attente."""

    def __init__(self, ring: SharedRing, block: Block, rate: int, sensitivity: float):
        self._pull_lock = threading.RLock()
        self._block: Block | None = None                      # pas de lecture pendant la construction
        stub = types.SimpleNamespace(rate=rate, sensitivity=float(sensitivity), hit_sens=1.0, layer_sens={"bg": 1.0, "logo": 1.0}, win_size=2048,
                                     quality=types.SimpleNamespace(snapshot=lambda: self._quality), attack_age={})
        self._rhythm = None
        super().__init__(ring, stub)
        self._quality: dict = {}
        first = self.phase.snapshot()
        self.phase = RemotePhase(first)
        self._commands: deque = deque(maxlen=32)
        self._cmd_seq = 0
        self._rhythm = types.SimpleNamespace(bpm=None, confidence=0.0, state="idle", drops=0, builds=0, beat_index=None, _last_kick=None, auto_one=True,
                                             grid=RemoteGrid(self._command))
        self.resume: dict | None = None
        self.marks: list = []
        self.step, self.wall = 0, 0.0
        self._n = 0
        self._brain_seq = 0
        self._sent: dict | None = None
        self._block = block
        self.push()

    def start(self) -> None:
        pass

    def stop(self) -> None:
        with self._pull_lock:
            self._block = None

    @property
    def rhythm(self):
        self.pull()
        return self._rhythm

    @rhythm.setter
    def rhythm(self, value) -> None:                          # AudioAnalyzer.__init__ pose le sien : le miroir garde sa facade
        if self._rhythm is None:
            self._rhythm = value

    def _command(self, name: str, args: list) -> None:
        with self._pull_lock:
            self._cmd_seq += 1
            self._commands.append([self._cmd_seq, name, args])
            self.push()

    def push(self) -> None:
        """Envoie les reglages s'ils ont change."""
        if self._block is None:
            return
        ex = self.extractor
        c = {"sensitivity": float(ex.sensitivity), "hit_sens": float(ex.hit_sens), "layer_sens": {k: float(v) for k, v in ex.layer_sens.items()},
             "calm_react": float(self.phase.calm_react), "lead_s": float(self.lead_s), "auto_one": bool(self._rhythm.auto_one),
             "commands": list(self._commands), "resume": self.resume}
        if c != self._sent:
            self._sent = c
            self._block.control.write(c)

    def pull(self) -> None:
        with self._pull_lock:
            if self._block is None:
                return
            self.push()
            got = self._block.state.read(self._n)
            if got is None:
                return
            self._n, d = got
            self._apply(d)

    def _apply(self, d: dict) -> None:
        peaks = [p for s, p in d["peaks"] if s > self.step or d["step"] < self.step]
        with self.lock:
            self.levels = d["levels"]
            for p in peaks:
                for hold in self._holds.values():
                    old = hold[0]
                    hold[0] = dict(p) if old is None else {k: ([max(a, b) for a, b in zip(v, old[k])] if k == "bands" else max(v, old[k])) for k, v in p.items()}
            self.t_beat, self.t_edge, self.force, self.beats, self.hits = d["t_beat"], d["t_edge"], d["force"], d["beats"], d["hits"]
        self.step, self.wall, self.marks = d["step"], d["wall"], d["marks"]
        self.phase.data = d["phase"]
        self.grid_beat, self.phrase_pos = d["grid_beat"], d["phrase_pos"]
        self.audio_age_ms, self.audio_age_floor_ms = d["ages"]
        self.pulse_info, self._pulse_wall, self._pulse_usable, self._grid_info = d["pulse_info"], d["pulse_wall"], d["pulse_usable"], d["grid_info"]
        self._quality, self.extractor.attack_age, self.extractor.rate, self.detect_ms = d["quality"], d["attack_age"], d["rate"], d["detect_ms"]
        r = self._rhythm
        for k, v in d["rhythm"].items():
            setattr(r, k, v)
        if d["ack"] >= self._cmd_seq:                         # sinon un appui est encore en route : l'ancienne grille ne l'ecrase pas
            r.grid.anchor, r.grid.period, r.grid.origin = d["grid"]
        self._replay_brain(*d["brain"])

    def _replay_brain(self, clock, fields, events) -> None:
        brain = self.brain
        if brain is None:
            return
        if events and events[-1][0] < self._brain_seq:        # fils relance : sa numerotation repart
            self._brain_seq = 0
        if clock:
            brain.set_clock(*clock)
        for seq, family, strength, reason, cause, kw in events:
            if seq > self._brain_seq:
                self._brain_seq = seq
                brain.publish(family, strength, reason=reason, cause=cause, **kw)
        if fields:
            brain.set_status(**{**fields, "grid": tuple(fields["grid"]) if fields.get("grid") else None})

    def latest(self) -> dict:
        self.pull()
        return super().latest()

    def grid_position(self, wall: float) -> float | None:
        self.pull()
        return super().grid_position(wall)

    def carry_on(self) -> None:
        """Avant une relance : le nouveau fils reprendra ces compteurs et cette grille."""
        with self._pull_lock:
            r = self._rhythm
            self.resume = {"beats": self.beats, "hits": self.hits, "builds": r.builds, "drops": r.drops, "grid": [r.grid.anchor, r.grid.period, r.grid.origin],
                           "ack": self._cmd_seq}
            self._sent = None
            self.push()


class RemoteSource:
    """L'entree ouverte par le fils, vue de l'enregistreur (memes attributs que `SoundDeviceInput`). `tap` : ecoute stereo, servie depuis la memoire partagee."""

    def __init__(self, info: dict, ring: SharedRing):
        for k in ("rate", "name", "channels", "capture_device", "blocksize", "capture_latency_s", "latency_ms"):
            setattr(self, k, info[k])
        self._ring = ring
        self._tap = None
        self.tap_errors = 0

    @property
    def tap(self):
        return self._tap

    @tap.setter
    def tap(self, fn) -> None:
        self._tap = fn
        if fn is not None:
            threading.Thread(target=self._listen, args=(fn, self._ring.total), name="audio-tap", daemon=True).start()

    def _listen(self, fn, pos: int) -> None:
        while self._tap is fn:
            total, t_end = self._ring.stamp()
            lost = total - pos > self._ring.size
            n = min(total - pos, self._ring.size // 2)
            if n > 0:
                pos = total if lost else pos + n
                try:
                    fn(self._ring.span(pos, n), t_end - (total - pos) / self.rate, lost)
                except Exception:
                    self.tap_errors += 1
            if pos == total:
                time.sleep(TAP_EVERY_S)


class RemoteController(AudioController):
    """`AudioController` dont tout le travail est fait par le fils. Leve RuntimeError si le fils ne demarre pas."""

    def __init__(self, sensitivity: float, synthetic: bool, device=None, *, on_message=None, block: int = 0):
        self.synthetic, self.device, self.on_message, self.fell_back = synthetic, device, on_message, False
        self.block = block
        self._sensitivity = sensitivity
        self._lock = threading.RLock()
        self._closing = threading.Event()
        self._replies: dict = {}
        self._reply = threading.Condition()
        self._ids = 0
        self._ready = threading.Event()
        self._failure = ""
        self.proc = None
        self.relaunches = 0
        self.shared = Block()
        self.ring = self.shared.mono
        self.info: dict = {}
        try:
            self._spawn()
            if not self._ready.wait(READY_TIMEOUT_S) or self._failure:
                raise RuntimeError(self._failure or "le processus d'analyse ne repond pas")
        except (OSError, RuntimeError) as exc:
            self._kill()
            self.shared.close()
            raise RuntimeError(str(exc)) from exc
        self.src = None if synthetic else RemoteSource(self.info, self.shared.stereo)
        if synthetic:
            self.src = types.SimpleNamespace(latency_ms=0.0)
        self.analyzer = RemoteAnalyzer(self.ring, self.shared, self.rate, sensitivity)

    # --- processus ---
    def _spawn(self) -> None:
        self._ready.clear()
        self._failure = ""
        cmd = [sys.executable, os.path.abspath(__file__), "--shm", self.shared.shm.name, "--device", json.dumps(self.device), "--sensitivity", repr(float(self._sensitivity)),
               "--block", str(int(self.block or 0))] + (["--synthetic"] if self.synthetic else [])
        self._t_spawn = time.monotonic()
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=REPO_ROOT, text=True, bufsize=1,
                                     creationflags=_NO_WINDOW | _ABOVE_NORMAL)
        threading.Thread(target=self._read, args=(self.proc,), name="audio-analyse", daemon=True).start()

    def _read(self, proc) -> None:
        try:
            for line in proc.stdout:
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("info"):
                    self._take(data["info"])
                if data.get("failed"):
                    self._failure = data["failed"]
                    self._ready.set()
                elif data.get("ready"):
                    self._ready.set()
                elif data.get("message"):                     # repli des blocs de 256 a 512 : l'entree a ete rouverte
                    self.fell_back = True
                    self._renew_source()
                    sessionlog.event(data["message"])
                    self._say(data["message"])
                elif "id" in data:
                    with self._reply:
                        self._replies[data["id"]] = data
                        self._reply.notify_all()
        except (OSError, ValueError):
            pass
        if proc is self.proc and not self._ready.is_set():
            self._failure = self._failure or "le processus d'analyse s'est arrete au demarrage"
            self._ready.set()

    def _take(self, info: dict) -> None:
        self.info = info
        self.name, self.rate, self.block, self.device = info["name"], int(info["rate"]), info["block"], info["device"]

    def _renew_source(self) -> None:
        """Entree changee : un objet neuf, l'enregistrement en cours s'arrete proprement (comme avec `SoundDeviceInput`)."""
        if not self.synthetic:
            self.src = RemoteSource(self.info, self.shared.stereo)

    def _kill(self) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.stdin.close()                                # arret demande : le fils ferme la carte son proprement
            proc.wait(timeout=2.0)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            proc.kill()

    def start(self) -> None:
        threading.Thread(target=self._watch, name="audio-garde", daemon=True).start()

    def stop(self) -> None:
        self._closing.set()
        with self._lock:
            self.analyzer.stop()
            tap = getattr(self.src, "tap", None)
            if tap is not None:
                self.src.tap = None
            self._kill()
            self.shared.close()

    def _watch(self) -> None:
        """Relance le fils s'il meurt ou se tait ; relit aussi l'etat, pour que le cerveau soit nourri fenetre fermee."""
        wait = WATCH_EVERY_S
        while not self._closing.wait(wait):
            wait = WATCH_EVERY_S
            try:
                self.analyzer.pull()
                dead = self.proc.poll() is not None
                quiet = time.monotonic() - max(float(self.ring.stamps_shared[2]), self._t_spawn + SILENT_S)
                if not dead and (quiet < SILENT_S or not self._alone()):
                    continue
                wait = WATCH_EVERY_S if self._relaunch("arrete" if dead else "bloque") else RETRY_S
            except Exception as exc:
                sessionlog.error("Garde du processus d'analyse", exc)
                wait = RETRY_S

    def _alone(self) -> bool:
        """Faux si une demande (changement d'entree) est en cours : le silence est normal."""
        if self._lock.acquire(blocking=False):
            self._lock.release()
            return True
        return False

    def _relaunch(self, why: str) -> bool:
        with self._lock:
            if self._closing.is_set():
                return False
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=2.0)
            first = not self._failure
            self._sensitivity = self.analyzer.extractor.sensitivity
            self.analyzer.carry_on()
            self._spawn()
            ok = self._ready.wait(READY_TIMEOUT_S) and not self._failure
            if ok:
                self.relaunches += 1
        if ok or first:                                       # une entree debranchee : un seul message, puis des essais silencieux
            msg = f"Analyse du son : processus {why}, " + ("relance" if ok else f"relance impossible ({self._failure}), nouvel essai toutes les {RETRY_S:.0f} s")
            sessionlog.event(msg)
            self._say(msg)
        return ok

    # --- demandes ---
    def _ask(self, op: str, **args) -> None:
        with self._lock:
            self._ids += 1
            me = self._ids
            try:
                self.proc.stdin.write(json.dumps({"id": me, "op": op, **args}) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise RuntimeError("le processus d'analyse ne repond pas") from exc
            with self._reply:
                self._reply.wait_for(lambda: me in self._replies or self.proc.poll() is not None, RPC_TIMEOUT_S)
                got = self._replies.pop(me, None)
            if got is None:
                raise RuntimeError("le processus d'analyse ne repond pas")
            if not got["ok"]:
                raise RuntimeError(got["error"])
            self._renew_source()

    def switch(self, device) -> str:
        self._ask("switch", device=device)
        return self.name

    def refresh_devices(self) -> bool:
        """Relit la liste des peripheriques dans les deux processus (PortAudio la fige au demarrage de chacun)."""
        if self.synthetic:
            return False
        from engine.deps import sd
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass
        try:
            self._ask("refresh")
            return True
        except RuntimeError:
            return False

    def check_block(self, now: float) -> str | None:          # la garde des blocs tourne dans le fils
        return None


def make_controller(sensitivity: float, synthetic: bool, device=None, *, isolated: bool = True):
    """L'entree et l'analyse, dans un processus a part si possible ; sinon dans le programme, comme avant. En synthetique (tests, demonstration) : dans le programme."""
    if isolated and not synthetic and os.environ.get("CASUAL_AUDIO_INTERNE", "").strip() != "1":
        try:
            return RemoteController(sensitivity, synthetic, device)
        except Exception as exc:
            sessionlog.event(f"Analyse du son : processus a part impossible ({exc}), analyse dans le programme")
    return AudioController(RingBuffer(MONO_FRAMES), sensitivity, synthetic, device)


if __name__ == "__main__":
    raise SystemExit(main())
