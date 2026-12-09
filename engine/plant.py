"""Atlas de tuiles muries du plantage (labyrinthe, issue #321) : 5 motifs de Gray-Scott deja formes, un par forme (points, lignes, taches...).

Chaque tuile est un carre periodique de `core.plant.TILE` cellules calcule une seule fois avec `rd_step.frag` (la meme simulation que le labyrinthe : pas de
zone, pas de symetrie, pas de germe, etat en RG32F), par petites tranches (`advance`) pour ne jamais accrocher l'affichage, puis garde en cache sur disque forme
par forme : aux lancements suivants (ou apres une fermeture en cours de calcul) l'atlas se recharge ou reprend la ou il en etait. L'atlas fini est une seule
texture RG (U, V) de `TILE * 5` x `TILE` texels, les formes cote a cote, lue par `rd_plant.frag` avec `texelFetch`. Possede par le `Renderer`, cree quand
`bg_rd_instant` passe au-dessus de 0 sur la palette labyrinthe.
"""
from __future__ import annotations

import os
from pathlib import Path

from core import params as core_params
from core import plant as pl
from engine.deps import moderngl, np
from engine.programs import make_program


def atlas_cache_path() -> Path:
    """Fichier du cache de l'atlas, a cote de gl_params.json (les tests remplacent `core.params.PARAMS_PATH`)."""
    return Path(core_params.PARAMS_PATH).parent / "rd_plant_atlas.npz"


class PlantAtlas:
    def __init__(self, ctx, vbo, shader_dir: Path):
        self.ctx = ctx
        self.vbo = vbo
        self.shader_dir = shader_dir
        self.ready = False                                  # vrai quand `texture` contient les 5 tuiles
        self.failed = False                                 # allocation impossible : le plantage reste coupe
        self.from_cache = False                             # recharge entierement du disque
        self.texture = None                                 # RG (U, V), TILE * 5 x TILE, NEAREST, formes cote a cote
        self.stop = 0                                       # forme en cours de calcul (== len(STOPS) quand tout est fait)
        self.steps = 0                                      # pas faits sur la forme en cours
        self.strip = None                                   # tuiles finies (TILE, TILE * 5, 2) float16
        self.tex: list = []                                 # etat de calcul de la forme en cours (ping-pong), libere a la fin de chaque forme
        self.fbo: list = []
        self.cur = 0
        self.prog = self.vao = None

    @property
    def progress(self) -> float:
        """Avancement 0..1 de la preparation de l'atlas."""
        if self.ready:
            return 1.0
        return min((self.stop * pl.PLANT_STEPS + self.steps) / float(max(pl.total_steps(), 1)), 1.0)

    # ---- cache
    def load_cache(self) -> bool:
        """Recharge du disque les formes deja calculees si la cle (`core.plant.plant_key`) et la taille sont les bonnes ; une preparation interrompue reprend a
        la forme suivante. Rend True si l'atlas est complet et publie."""
        try:
            with np.load(atlas_cache_path(), allow_pickle=False) as z:
                if str(z["key"]) != pl.plant_key():
                    return False
                done, strip = int(z["done"]), z["strip"].astype(np.float16)
        except (OSError, ValueError, KeyError):
            return False
        n = len(pl.STOPS)
        if strip.shape != (pl.TILE, pl.TILE * n, 2) or not 0 < done <= n:
            return False
        self.strip, self.stop, self.steps = strip, done, 0
        if done >= n:
            self._publish()
            self.from_cache = self.ready
        return self.ready

    def _save_cache(self) -> None:
        path = atlas_cache_path()
        tmp = path.with_name(path.stem + ".tmp.npz")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(tmp, key=np.asarray(pl.plant_key()), done=np.asarray(self.stop), strip=self.strip)
            os.replace(tmp, path)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass

    def _publish(self) -> None:
        """Ecrit l'atlas fini dans la texture lue par le plantage."""
        data = np.ascontiguousarray(self.strip).tobytes()
        try:
            tex = self.ctx.texture((pl.TILE * len(pl.STOPS), pl.TILE), 2, data=data, dtype="f2")
        except Exception:
            self.failed = True
            return
        tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        tex.repeat_x = tex.repeat_y = False
        self.texture, self.ready = tex, True

    # ---- calcul par tranches
    def _begin_stop(self) -> None:
        """Prepare le calcul de la forme `self.stop` : programme, textures d'etat (RG32F, periodiques) et germes (un par bloc, position au hasard)."""
        s = pl.TILE
        try:
            if self.prog is None:
                vert = (self.shader_dir / "quad.vert").read_text(encoding="utf-8")
                frag = (self.shader_dir / "rd_step.frag").read_text(encoding="utf-8")
                self.prog = make_program(self.ctx, vert, frag)
                self.vao = self.ctx.vertex_array(self.prog, [(self.vbo, "2f", "in_pos")])
            self.tex = [self.ctx.texture((s, s), 2, dtype="f4") for _ in range(2)]
            self.fbo = [self.ctx.framebuffer(color_attachments=[t]) for t in self.tex]
        except Exception:
            self.failed = True
            return
        for t in self.tex:
            t.filter = (moderngl.NEAREST, moderngl.NEAREST)
            t.repeat_x = t.repeat_y = True
        rng = np.random.default_rng(pl.SEED + self.stop)
        st = np.zeros((s, s, 2), np.float32)
        st[..., 0] = 1.0                                    # U = 1 (rien), V = 0
        block = pl.SEED_BLOCK
        nb = -(-s // block)
        cy = (np.arange(nb)[:, None] * block + rng.integers(0, block, (nb, nb))) % s
        cx = (np.arange(nb)[None, :] * block + rng.integers(0, block, (nb, nb))) % s
        r = pl.SEED_RADIUS
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    st[(cy + dy) % s, (cx + dx) % s, :] = 0.5
        data = np.ascontiguousarray(st).tobytes()
        for t in self.tex:
            t.write(data)
        self.cur, self.steps = 0, 0
        prog = self.prog
        for name, value in (("u_state", 0), ("u_texel", (1.0 / s, 1.0 / s)), ("u_grid", (float(s), float(s))), ("u_fk", pl.stop_fk(self.stop)),
                            ("u_nseeds", 0), ("u_zoned", 0), ("u_zone", 1), ("u_ds", 2), ("u_ds_on", 0), ("u_sym", 0), ("u_free", 0.0),
                            ("u_free_noise", 0.0), ("u_step", 0), ("u_w", 0), ("u_bud", 0)):
            if name in prog:
                prog[name].value = value

    def advance(self, n: int) -> None:
        """Fait `n` pas de calcul (a cheval sur plusieurs formes si besoin) ; a la fin de chaque forme, la range dans l'atlas et ecrit le cache."""
        if self.ready or self.failed or n <= 0:
            return
        prev = self.ctx.fbo
        s = pl.TILE
        left = int(n)
        while left > 0 and self.stop < len(pl.STOPS) and not self.failed:
            if not self.tex:
                self._begin_stop()
                if self.failed:
                    break
            take = min(left, pl.PLANT_STEPS - self.steps)
            for _ in range(take):
                dst = 1 - self.cur
                self.fbo[dst].viewport = (0, 0, s, s)
                self.fbo[dst].use()
                self.tex[self.cur].use(0)
                self.vao.render(moderngl.TRIANGLE_STRIP)
                self.cur = dst
            self.steps += take
            left -= take
            if self.steps >= pl.PLANT_STEPS:
                self._finish_stop()
        if prev is not None:
            try:
                prev.use()
            except Exception:                              # noqa: BLE001 : contexte autonome (tests) : le dernier framebuffer actif etait celui d'une forme finie, deja libere
                pass

    def _finish_stop(self) -> None:
        s = pl.TILE
        raw = np.frombuffer(self.tex[self.cur].read(), dtype=np.float32).reshape(s, s, 2)
        if self.strip is None:
            self.strip = np.zeros((s, s * len(pl.STOPS), 2), np.float16)
        self.strip[:, self.stop * s:(self.stop + 1) * s, :] = raw.astype(np.float16)
        self._release_state()
        self.stop += 1
        self.steps = 0
        self._save_cache()
        if self.stop >= len(pl.STOPS):
            self._publish()

    def _release_state(self) -> None:
        for obj in (*self.fbo, *self.tex):
            obj.release()
        self.tex, self.fbo = [], []

    def release(self) -> None:
        self._release_state()
        if self.texture is not None:
            self.texture.release()
            self.texture = None
        self.ready = False

    def read(self):
        """Atlas fini (TILE, TILE * 5, 2) float32 : U, V (tests)."""
        raw = np.frombuffer(self.texture.read(), dtype=np.float16)
        return raw.reshape(pl.TILE, pl.TILE * len(pl.STOPS), 2).astype(np.float32)
