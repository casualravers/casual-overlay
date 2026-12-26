"""Variantes allegees des deux gros shaders (#522), cote OpenGL : choix a chaque image, compilation sans saccade. Les regles sont dans `core/shader_variants.py`.

- `LiveProgram` se comporte comme le programme moderngl qu'il remplace (`nom in prog`, `prog[nom].value`, `prog[nom].write`) : il garde les valeurs et les
  envoie, au moment de dessiner, au programme choisi (seulement celles qui ont change). `LiveVao.render` dessine avec la variante de la cle courante si elle
  est prete, sinon avec le programme complet : **meme image dans les deux cas**, on peut passer de l'un a l'autre a tout moment.
- `Compiler` : compiler prend 0,2 a 0,9 s et bloquerait l'image ; meme un second contexte PARTAGE la bloque (verrou du pilote, mesure). La compilation se fait
  donc dans un contexte INDEPENDANT, dans un fil, par ctypes (qui rend le verrou Python), et le programme passe d'un contexte a l'autre sous sa forme
  binaire (`glGetProgramBinary` / `glProgramBinary` : ~1,5 ms a charger, pire image 6 ms pendant la compilation). Un pilote sans format binaire, ou la moindre
  erreur : pas de variante, le programme complet continue comme avant.
"""
from __future__ import annotations

import ctypes
import queue
import sys
import threading
import time

from core import shader_variants as sv
from engine.deps import glfw, moderngl

MAX_VARIANTS = 48                # par shader ; au-dela la plus ancienne non utilisee est liberee
_u, _i, _vp, _cp = ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p
_fp = ctypes.POINTER(ctypes.c_float)
_FUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
SETTERS = {"float": "glUniform1fv", "vec2": "glUniform2fv", "vec3": "glUniform3fv", "vec4": "glUniform4fv"}


class GLFunctions:
    """Les quelques fonctions OpenGL que moderngl n'expose pas, resolues par glfw (le contexte courant doit etre celui d'une fenetre glfw)."""

    SIGNATURES = {
        "glCreateShader": (_u, _u), "glShaderSource": (None, _u, _i, ctypes.POINTER(_cp), _vp), "glCompileShader": (None, _u), "glDeleteShader": (None, _u),
        "glGetShaderiv": (None, _u, _u, ctypes.POINTER(_i)), "glGetShaderInfoLog": (None, _u, _i, _vp, _vp),
        "glCreateProgram": (_u,), "glAttachShader": (None, _u, _u), "glLinkProgram": (None, _u), "glDeleteProgram": (None, _u), "glUseProgram": (None, _u),
        "glGetProgramiv": (None, _u, _u, ctypes.POINTER(_i)), "glProgramParameteri": (None, _u, _u, _i),
        "glGetProgramBinary": (None, _u, _i, ctypes.POINTER(_i), ctypes.POINTER(_u), _vp), "glProgramBinary": (None, _u, _u, _vp, _i),
        "glGetUniformLocation": (_i, _u, _cp), "glGetAttribLocation": (_i, _u, _cp), "glUniform1i": (None, _i, _i),
        "glUniform1fv": (None, _i, _i, _fp), "glUniform2fv": (None, _i, _i, _fp), "glUniform3fv": (None, _i, _i, _fp), "glUniform4fv": (None, _i, _i, _fp),
        "glBindVertexArray": (None, _u), "glDrawArrays": (None, _u, _i, _i), "glGetIntegerv": (None, _u, ctypes.POINTER(_i)), "glGetError": (_u,)}

    def __init__(self) -> None:
        for name, (res, *args) in self.SIGNATURES.items():
            address = ctypes.cast(glfw.get_proc_address(name), _vp).value
            if not address:
                raise RuntimeError(f"fonction OpenGL absente : {name}")
            setattr(self, name, _FUNCTYPE(res, *args)(address))

    def geti(self, enum: int) -> int:
        out = _i(0)
        self.glGetIntegerv(enum, ctypes.byref(out))
        return out.value

    def program_iv(self, program: int, enum: int) -> int:
        out = _i(0)
        self.glGetProgramiv(program, enum, ctypes.byref(out))
        return out.value


class Compiler:
    """Compile les variantes a cote de l'image. A creer et a fermer dans le fil GL (glfw), contexte du rendu courant."""

    def __init__(self) -> None:
        self.gl = GLFunctions()                    # adresses pour le contexte du RENDU
        if self.gl.geti(0x87FE) < 1:               # GL_NUM_PROGRAM_BINARY_FORMATS
            raise RuntimeError("le pilote n'exporte pas ses programmes")
        self.jobs: queue.SimpleQueue = queue.SimpleQueue()
        self.done: queue.SimpleQueue = queue.SimpleQueue()
        self.stopping = False
        current = glfw.get_current_context()
        for hint, value in ((glfw.VISIBLE, False), (glfw.CONTEXT_VERSION_MAJOR, 3), (glfw.CONTEXT_VERSION_MINOR, 3), (glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)):
            glfw.window_hint(hint, value)
        self.window = glfw.create_window(16, 16, "casual-overlay shaders", None, None)          # contexte independant, jamais montre
        glfw.default_window_hints()
        glfw.make_context_current(current)
        if not self.window:
            raise RuntimeError("second contexte OpenGL refuse")
        self.thread = threading.Thread(target=self._run, name="shaders", daemon=True)
        self.thread.start()

    def request(self, owner, key: tuple, vertex: str, fragment: str) -> None:
        self.jobs.put((owner, key, vertex, fragment))

    def _run(self) -> None:
        try:
            glfw.make_context_current(self.window)
            gl = GLFunctions()
        except Exception as exc:
            print(f"Variantes de shader indisponibles : {exc}", file=sys.stderr)
            return
        try:
            while True:
                job = self.jobs.get()
                if job is None or self.stopping:
                    return
                owner, key, vertex, fragment = job
                try:
                    self.done.put((owner, key, self._build(gl, vertex, sv.freeze(fragment, key)), None))      # figer le texte ici : ~15 ms, trop pour le fil du rendu
                except Exception as exc:
                    self.done.put((owner, key, None, str(exc)))
        finally:
            glfw.make_context_current(None)

    @staticmethod
    def _build(gl: GLFunctions, vertex: str, fragment: str) -> tuple[int, bytes]:
        program, shaders = gl.glCreateProgram(), []
        try:
            gl.glProgramParameteri(program, 0x8257, 1)                 # GL_PROGRAM_BINARY_RETRIEVABLE_HINT
            for kind, text in ((0x8B31, vertex), (0x8B30, fragment)):
                shader = gl.glCreateShader(kind)
                shaders.append(shader)
                data = _cp(text.encode("utf-8"))
                gl.glShaderSource(shader, 1, ctypes.byref(data), None)
                gl.glCompileShader(shader)
                ok = _i(0)
                gl.glGetShaderiv(shader, 0x8B81, ctypes.byref(ok))
                if not ok.value:
                    log = ctypes.create_string_buffer(2048)
                    gl.glGetShaderInfoLog(shader, 2048, None, log)
                    raise RuntimeError(log.value.decode("utf-8", "replace"))
                gl.glAttachShader(program, shader)
            gl.glLinkProgram(program)
            size = gl.program_iv(program, 0x8741) if gl.program_iv(program, 0x8B82) else 0      # GL_PROGRAM_BINARY_LENGTH, GL_LINK_STATUS
            if size <= 0:
                raise RuntimeError("edition de liens refusee")
            data, kind, got = ctypes.create_string_buffer(size), _u(0), _i(0)
            gl.glGetProgramBinary(program, size, ctypes.byref(got), ctypes.byref(kind), data)
            if got.value <= 0:
                raise RuntimeError("programme non exporte")
            return kind.value, data.raw[:got.value]
        finally:
            for shader in shaders:
                gl.glDeleteShader(shader)
            gl.glDeleteProgram(program)

    def collect(self) -> None:
        """Livre les variantes pretes (appele a chaque image, fil GL) ; au plus une par image."""
        try:
            owner, key, made, error = self.done.get_nowait()
        except queue.Empty:
            return
        if owner.compiler is not self:             # shaders recharges entre-temps : cette variante n'a plus d'objet
            return
        target = None
        if made is not None:
            try:
                target = RawTarget(self.gl, owner, *made)
            except Exception as exc:
                error = str(exc)
        owner.deliver(key, target, error)

    def close(self) -> None:
        """Arrete le fil (une compilation en cours se termine : moins d'une seconde), puis detruit le contexte."""
        self.stopping = True
        self.jobs.put(None)
        self.thread.join(timeout=5.0)
        if not self.thread.is_alive():
            glfw.destroy_window(self.window)


class Slot:
    """Valeur d'un uniform, vue comme un `moderngl.Uniform`."""

    __slots__ = ("live", "name", "stored", "version")

    def __init__(self, live, name: str) -> None:
        self.live, self.name, self.stored, self.version = live, name, None, 0

    @property
    def value(self):
        self.live.full.upload(self.live)
        return self.live.full.program[self.name].value

    @value.setter
    def value(self, value) -> None:
        if value != self.stored:
            self.stored = value
            self.live.clock += 1
            self.version = self.live.clock

    def write(self, data: bytes) -> None:
        self.value = data


class ModernTarget:
    """Le programme complet (ou, dans les tests, une variante compilee par moderngl)."""

    def __init__(self, live, program) -> None:
        self.program = program
        self.vao = live.ctx.vertex_array(program, [(live.vbo, "2f", "in_pos")])
        self.slots = [live.slots[n] for n in live.slots if n in program]
        self.seen = -1

    def upload(self, live) -> None:
        if self.program.extra is not live:                 # programme partage entre plusieurs rendus (tests) : tout est a renvoyer
            self.program.extra, self.seen = live, -1
        for slot in self.slots:
            if slot.version > self.seen and slot.stored is not None:
                uniform = self.program[slot.name]
                if isinstance(slot.stored, bytes):
                    uniform.write(slot.stored)
                else:
                    uniform.value = slot.stored
        self.seen = live.clock

    def draw(self, live) -> None:
        self.upload(live)
        self.vao.render(moderngl.TRIANGLE_STRIP)

    def release(self) -> None:
        self.vao.release()


class RawTarget:
    """Une variante chargee depuis sa forme binaire : moderngl ne sait pas l'adopter, on lui parle directement."""

    def __init__(self, gl: GLFunctions, live, kind: int, data: bytes) -> None:
        self.gl, self.program = gl, gl.glCreateProgram()
        gl.glProgramBinary(self.program, kind, data, len(data))
        if not gl.program_iv(self.program, 0x8B82) or gl.glGetAttribLocation(self.program, b"in_pos") != live.full.program["in_pos"].location:
            gl.glDeleteProgram(self.program)
            raise RuntimeError("binaire refuse par le pilote")
        self.slots, self.seen = [], -1
        for name, slot in live.slots.items():
            kind_, _array = live.types.get(name, ("", False))
            place = gl.glGetUniformLocation(self.program, name.encode())
            if place >= 0:
                self.slots.append((slot, place, None if kind_ == "sampler2D" else getattr(gl, SETTERS[kind_]), sv.SIZES.get(kind_, 1)))

    def draw(self, live) -> None:
        gl = self.gl
        gl.glUseProgram(self.program)
        for slot, place, setter, size in self.slots:
            value = slot.stored
            if slot.version <= self.seen or value is None:
                continue
            if setter is None:
                gl.glUniform1i(place, int(value))
            elif isinstance(value, bytes):
                setter(place, len(value) // (4 * size), ctypes.cast(ctypes.c_char_p(value), _fp))
            elif isinstance(value, (tuple, list)):
                if isinstance(value[0], (tuple, list)):                # tableau de vecteurs
                    value = [x for vector in value for x in vector]
                setter(place, len(value) // size, (ctypes.c_float * len(value))(*value))
            else:
                setter(place, 1, (ctypes.c_float * 1)(value))
        self.seen = live.clock
        gl.glBindVertexArray(live.full.vao.glo)
        gl.glDrawArrays(5, 0, 4)                                       # GL_TRIANGLE_STRIP

    def release(self) -> None:
        self.gl.glDeleteProgram(self.program)


class LiveProgram:
    """Un shader plein cadre et ses variantes, a la place du couple programme + VAO."""

    def __init__(self, ctx, vbo, program, vertex: str, fragment: str, key_of) -> None:
        self.ctx, self.vbo, self.vertex, self.fragment, self.key_of = ctx, vbo, vertex, fragment, key_of
        self.types = sv.uniform_types(fragment)
        self.clock = 0
        self.slots = {name: Slot(self, name) for name in program if isinstance(program[name], moderngl.Uniform)}
        self.full = ModernTarget(self, program)
        self.ready: dict = {}                      # cle -> variante prete
        self.chooser = sv.Chooser()
        self.compiler = None                       # Compiler, ou None : toujours le programme complet
        self.last = None                           # cle dessinee en dernier avec une variante, None = programme complet (tests, mesures)
        self.failed = 0

    def __contains__(self, name) -> bool:
        return name in self.slots

    def __getitem__(self, name) -> Slot:
        return self.slots[name]

    def __iter__(self):
        return iter(self.slots)

    def values(self) -> dict:
        return {name: slot.stored for name, slot in self.slots.items()}

    def render(self, _mode=None) -> None:
        target = self.last = None
        if self.compiler is not None or self.ready:
            key = self.key_of(_Values(self.slots))
            target = self.ready.get(key)
            if target is None and self.compiler is not None and key and self.chooser.want(key, time.monotonic()):
                self.compiler.request(self, key, self.vertex, self.fragment)
            self.last = key if target is not None else None
        (target or self.full).draw(self)

    def deliver(self, key: tuple, target, error: str | None) -> None:
        if target is None:
            self.failed += 1
            if self.failed == 1:                   # une fois : le programme complet dessine la meme image, rien n'est perdu
                print(f"Variante de shader refusee (programme complet garde) : {error}", file=sys.stderr)
            return
        while len(self.ready) >= MAX_VARIANTS:
            old = next(iter(self.ready))
            self.ready.pop(old).release()
            self.chooser.asked.discard(old)
        self.ready[key] = target

    def release_variants(self) -> None:
        for target in self.ready.values():
            target.release()
        self.ready.clear()
        self.compiler = None


class _Values:
    """Lecture des valeurs courantes par nom, sans construire de dictionnaire a chaque image."""

    __slots__ = ("slots",)

    def __init__(self, slots: dict) -> None:
        self.slots = slots

    def get(self, name, default=None):
        slot = self.slots.get(name)
        return default if slot is None or slot.stored is None else slot.stored

    def __getitem__(self, name):
        return self.slots[name].stored
