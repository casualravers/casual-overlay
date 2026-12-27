"""Palette « labyrinthe » du fond genere : simulation Gray-Scott sur le GPU (textures ping-pong, `gl_shaders/rd_step.frag`).

La logique pure (parametres selon la forme, grille, germes, pas par image) est dans `core/reaction.py`. Cette classe est possedee par le
`Renderer`, qui la pilote et lie sa texture a `scene.frag`. L'etat (r = U, g = V) vit sur une grille fixe, independante de la fenetre. Depuis #407 cette grille
est plus petite que celle qu'on affiche (`core.reaction.Plan`) : `shown` l'agrandit en bicubique, une fois par image, a la taille que `scene.frag` lisait avant.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import NamedTuple

from core import plant as pl
from core import reaction as rc
from engine.deps import moderngl, np
from engine.programs import make_program


class PlantArgs(NamedTuple):
    """Plantage d'un motif forme (#321) pour une image : texture de l'atlas, part plantee (`bg_rd_instant`), decalage de lecture (`core.plant.plant_offset`)."""
    atlas: object
    amount: float
    offset: tuple


# Agrandissement Catmull-Rom (9 lectures bilineaires) : passe par les valeurs de la grille, donc les seuils de couleur ne bougent pas ; un simple bilineaire montrait
# les cellules (7 a 8 par ligne) sur le bord des formes.
UPSCALE_FRAG = """#version 330
uniform sampler2D u_src;
uniform vec2 u_size;
uniform float u_gain;
in vec2 v_uv;
out vec4 o;
void main() {
    vec2 p = v_uv * u_size;
    vec2 c = floor(p - 0.5) + 0.5;
    vec2 f = p - c;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w = w1 + w2;
    vec2 a = (c - 1.0) / u_size, b = (c + w2 / w) / u_size, d = (c + 2.0) / u_size;
    vec2 s = (texture(u_src, vec2(a.x, a.y)).rg * w0.x + texture(u_src, vec2(b.x, a.y)).rg * w.x + texture(u_src, vec2(d.x, a.y)).rg * w3.x) * w0.y
           + (texture(u_src, vec2(a.x, b.y)).rg * w0.x + texture(u_src, vec2(b.x, b.y)).rg * w.x + texture(u_src, vec2(d.x, b.y)).rg * w3.x) * w.y
           + (texture(u_src, vec2(a.x, d.y)).rg * w0.x + texture(u_src, vec2(b.x, d.y)).rg * w.x + texture(u_src, vec2(d.x, d.y)).rg * w3.x) * w3.y;
    o = vec4(s.r, s.g * u_gain, 0.0, 1.0);
}
"""


class ReactionDiffusion:
    def __init__(self, ctx, vbo, shader_dir: Path):
        self.ctx = ctx
        vert = (shader_dir / "quad.vert").read_text(encoding="utf-8")
        frag = (shader_dir / "rd_step.frag").read_text(encoding="utf-8")
        self.prog = make_program(ctx, vert, frag)
        self.vao = ctx.vertex_array(self.prog, [(vbo, "2f", "in_pos")])
        zfrag = (shader_dir / "rd_zone.frag").read_text(encoding="utf-8")
        self.zone_prog = make_program(ctx, vert, zfrag)
        self.zone_vao = ctx.vertex_array(self.zone_prog, [(vbo, "2f", "in_pos")])
        copy_frag = ("#version 330\nuniform sampler2D u_src;\nin vec2 v_uv;\nout vec4 o;\n"
                     "void main() { o = texture(u_src, v_uv); }\n")      # recopie bilineaire (changement de taille de la grille)
        self.copy_prog = make_program(ctx, vert, copy_frag)
        self.copy_vao = ctx.vertex_array(self.copy_prog, [(vbo, "2f", "in_pos")])
        smooth_frag = ("#version 330\nuniform sampler2D u_state;\nuniform sampler2D u_shown;\nuniform float u_alpha;\nin vec2 v_uv;\nout vec4 o;\n"
                       "void main() { vec2 s = texture(u_state, v_uv).rg; vec2 d = texture(u_shown, v_uv).rg; o = vec4(mix(d, s, u_alpha), 0.0, 1.0); }\n")
        self.smooth_prog = make_program(ctx, vert, smooth_frag)   # affichage lisse (issue #189) : rattrape l'etat
        self.smooth_vao = ctx.vertex_array(self.smooth_prog, [(vbo, "2f", "in_pos")])
        self._vbo, self._shader_dir = vbo, shader_dir
        self.plant_prog = self.plant_vao = None                 # passe de plantage (#321) : compilee a la premiere demande
        self.gone_tex: list = []                                # cartes `gone` (3e sortie de la passe de zones), ping-pong : creees a la premiere demande de plantage
        self.gone_fbo: list = []                                # un framebuffer par carte (zone_tex, ds_tex, gone[i])
        self._gone_i = 0                                        # carte ecrite a la derniere passe de zones
        self._gone_frames = 0                                   # passes de zones consecutives avec plantage demande (>= 2 : l'image d'avant existe)
        self._gone_failed = False                               # allocation impossible : le plantage reste coupe
        self.disp_tex: list = []                              # affichage lisse, ping-pong (meme format que l'etat) ; vide = pas de lissage
        self.disp_fbo: list = []
        self.disp_cur = 0
        self._disp_ok = False                                 # False : le prochain lissage recopie l'etat (grille neuve ou redimensionnee)
        self._resize_t: float | None = None                   # instant du dernier changement de taille de la grille
        self.zone_tex = self.zone_fbo = None                  # carte (F, K) des zones, a la taille de la grille
        self.ds_tex = None                                    # facteur de diffusion par cellule (densite variable, #160), 2e sortie de la passe de carte
        self.tex: list = []
        self.fbo: list = []
        self.cur = 0
        self.size: tuple[int, int] | None = None          # grille simulee
        self.full: tuple[int, int] | None = None          # grille affichee (`shown`)
        self.plan = rc.FULL                               # calcul en cours (#407) : reduction de la grille et pas de temps
        self.up_prog = self.up_vao = self.up_tex = self.up_fbo = None      # agrandissement, cree au premier besoin
        self.seed = 0
        self.steps = 0                                     # pas faits depuis la creation : graine du bruit de Liberte
        self._watch_t: float | None = None
        self.half = False                                  # format voulu pour l'etat : True = RG16F (W = 1 - U, issue #225), False = RG32F ; voir `reset(half=)`
        self.dtype = "f4"                                  # format reel de l'etat : "f4" (U, V) ou "f2" (W = 1 - U, V)

    @property
    def texture(self):
        return self.tex[self.cur]

    @property
    def display(self):
        """Texture a afficher : l'affichage lisse si `smooth` a deja tourne sur cette grille, sinon l'etat brut."""
        return self.disp_tex[self.disp_cur] if self._disp_ok and self.disp_tex else self.tex[self.cur]

    def shown(self, smoothed: bool, living: float = 0.0):
        """Texture a lire par `scene.frag`, a la taille de la grille affichee : l'etat (ou l'affichage lisse) tel quel si le calcul se fait deja a cette taille,
        sinon agrandi en bicubique (#407). `living` : part du regime Living (#532), dont V est releve a l'affichage."""
        src = self.display if smoothed else self.texture
        if self.size == self.full:
            return src
        if self.up_prog is None:
            self.up_prog = make_program(self.ctx, (self._shader_dir / "quad.vert").read_text(encoding="utf-8"), UPSCALE_FRAG)
            self.up_vao = self.ctx.vertex_array(self.up_prog, [(self._vbo, "2f", "in_pos")])
        if self.up_tex is None or self.up_tex.size != self.full:
            if self.up_tex is not None:
                self.up_fbo.release()
                self.up_tex.release()
            self.up_tex = self.ctx.texture(self.full, 2, dtype="f2")
            self.up_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.up_tex.repeat_x = self.up_tex.repeat_y = True
            self.up_fbo = self.ctx.framebuffer(color_attachments=[self.up_tex])
        prev = self.ctx.fbo
        self.up_fbo.viewport = (0, 0, *self.full)
        self.up_fbo.use()
        src.use(0)
        self.up_prog["u_src"].value = 0
        self.up_prog["u_size"].value = (float(self.size[0]), float(self.size[1]))
        self.up_prog["u_gain"].value = 1.0 + (rc.LIVING_GAIN - 1.0) * float(living)
        self.up_vao.render(moderngl.TRIANGLE_STRIP)
        if prev is not None and hasattr(prev.mglo, "use"):       # premiere image, tempo a 0 : le framebuffer actif a pu etre libere entre-temps
            prev.use()
        return self.up_tex

    def smooth(self, alpha: float) -> None:
        """Un pas de lissage de l'affichage : affiche = mix(affiche, etat, alpha) (une passe a la taille de la grille, ~80 000 cellules).
        Grille neuve ou redimensionnee : recopie l'etat (alpha 1). Allocation impossible : l'affichage reste l'etat brut."""
        if not self.tex:
            return
        if not self.disp_tex:
            try:
                self.disp_tex = [self.ctx.texture(self.size, 2, dtype=self.dtype) for _ in range(2)]
                self.disp_fbo = [self.ctx.framebuffer(color_attachments=[t]) for t in self.disp_tex]
            except Exception:
                self.disp_tex, self.disp_fbo = [], []
                return
            for t in self.disp_tex:
                t.filter = (moderngl.LINEAR, moderngl.LINEAR)
                t.repeat_x = t.repeat_y = True
            self.disp_cur, self._disp_ok = 0, False
        if not self._disp_ok:
            alpha = 1.0
        prev = self.ctx.fbo
        w, h = self.size
        dst = 1 - self.disp_cur
        self.disp_fbo[dst].viewport = (0, 0, w, h)
        self.disp_fbo[dst].use()
        self.tex[self.cur].use(0)
        self.disp_tex[self.disp_cur].use(1)
        prog = self.smooth_prog
        for name, value in (("u_state", 0), ("u_shown", 1), ("u_alpha", float(min(max(alpha, 0.0), 1.0)))):
            if name in prog:
                prog[name].value = value
        self.smooth_vao.render(moderngl.TRIANGLE_STRIP)
        self.disp_cur, self._disp_ok = dst, True
        if prev is not None:
            prev.use()

    def read_display_v(self):
        """V affiche (lisse) en float32, forme (h, w), haut en premier."""
        w, h = self.size
        raw = np.frombuffer(self.display.read(), dtype=np.float16 if self.dtype == "f2" else np.float32)
        return raw.reshape(h, w, 2)[::-1, :, 1].astype(np.float32)

    def _alloc(self, size: tuple[int, int]) -> None:
        for obj in (*self.fbo, *self.tex, *(o for o in (self.zone_fbo, self.zone_tex, self.ds_tex) if o is not None)):
            obj.release()
        for obj in (*self.disp_fbo, *self.disp_tex):            # l'affichage lisse suit la grille : reallouee au prochain lissage
            obj.release()
        self.disp_tex, self.disp_fbo, self._disp_ok = [], [], False
        for obj in (*self.gone_fbo, *self.gone_tex):            # cartes `gone` du plantage (#321) : suivent la grille, recreees a la prochaine demande
            obj.release()
        self.gone_tex, self.gone_fbo, self._gone_frames, self._gone_failed = [], [], 0, False
        self.tex, self.fbo = [], []
        self.zone_tex = self.zone_fbo = self.ds_tex = None
        # RG32F : U et V. RG16F : W = 1 - U et V (issue #225) : en RG16F un increment F x (1 - U) plus petit que le demi-ulp pres de 1 etait perdu et le
        # motif se figeait en un point fixe d'arrondi apres ~15 s ; W est petit la ou le motif est vide (precis), l'increment F x W n'est plus perdu.
        # `half` = format voulu (RG16F : un pas ~2 fois moins cher aux grilles fines) ; l'autre sert de repli (RG32F absent : RG16F, donc W).
        for dtype in (("f2", "f4") if self.half else ("f4", "f2")):
            try:
                tex = [self.ctx.texture(size, 2, dtype=dtype) for _ in range(2)]
                fbo = [self.ctx.framebuffer(color_attachments=[t]) for t in tex]
            except Exception:
                continue
            self.tex, self.fbo, self.dtype = tex, fbo, dtype
            break
        for t in self.tex:
            t.filter = (moderngl.LINEAR, moderngl.LINEAR)
            t.repeat_x = t.repeat_y = True
        if self.tex:
            try:                                           # carte (F, K) en RG32F meme quand l'etat est en RG16F : la precision de F et de K compte (bande utile etroite)
                self.zone_tex = self.ctx.texture(size, 2, dtype="f4")
            except Exception:
                self.zone_tex = self.ctx.texture(size, 2, dtype=self.dtype)
            self.zone_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.ds_tex = self.ctx.texture(size, 2, dtype="f2")    # facteur de diffusion ds (#160) et semis du redessin (#532) : RG16F, lu par le pas seulement quand l'un des deux sert
            self.ds_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.zone_fbo = self.ctx.framebuffer(color_attachments=[self.zone_tex, self.ds_tex])
        self.size, self.cur = size, 0

    def ensure(self, scale: float, now: float | None = None, plan: rc.Plan = rc.FULL) -> None:
        """Grille a la taille voulue ; une grille existante de taille differente est recopiee (bilineaire, sur le GPU : ~0,1 ms au lieu
        de ~12 ms par numpy), sans repartir de zero. Avec `now` (l'echelle est automatisee), pas plus d'un changement de taille par
        RESIZE_MIN_S : un curseur en mouvement ne realloue pas la grille a chaque image. `plan` (#407) : reduction de la grille simulee."""
        size, full = rc.sim_size(scale, plan), rc.grid_size(scale)
        if size == self.size:
            self.plan, self.full = plan, full
            return
        if self.size and now is not None and self._resize_t is not None and now - self._resize_t < rc.RESIZE_MIN_S:
            return
        self._resize_t = now
        if not self.size:
            self.plan, self.full = plan, full
            self._alloc(size)
            self.reset(self.seed)
            return
        prev = self.ctx.fbo
        old = (self.fbo, self.tex, self.zone_fbo, self.zone_tex, self.ds_tex)
        src = self.tex[self.cur]
        self.fbo, self.tex, self.zone_fbo, self.zone_tex, self.ds_tex = [], [], None, None, None       # _alloc ne libere pas l'ancien avant la copie
        self._alloc(size)
        if not self.tex:                                  # allocation impossible : on garde l'ancienne grille
            self.fbo, self.tex, self.zone_fbo, self.zone_tex, self.ds_tex = old
            return
        self.plan, self.full = plan, full
        src.filter = (moderngl.LINEAR, moderngl.LINEAR)
        src.repeat_x = src.repeat_y = True
        self.fbo[0].viewport = (0, 0, *size)
        self.fbo[0].use()
        src.use(0)
        self.copy_prog["u_src"].value = 0
        self.copy_vao.render(moderngl.TRIANGLE_STRIP)
        for obj in (*old[0], *old[1], *(o for o in old[2:] if o is not None)):
            obj.release()
        if prev is not None:
            prev.use()

    def reset(self, seed: int, zone: rc.Zone | None = None, half: bool | None = None) -> None:
        """Etat initial : U = 1, V = 0, et des disques de V = 1 aux germes de la graine (positions deterministes). Avec une symetrie
        (`zone.sym`), les germes sont repetes en orbite (moins de germes de base : ~40 au total). `half` (issue #225) : format voulu de l'etat
        (True = RG16F, False = RG32F) ; s'il change, la grille est reallouee a la meme taille (le motif repart de toute facon)."""
        if half is not None:
            self.half = bool(half)
            if self.tex and (self.dtype == "f2") != self.half:
                self._alloc(self.size)
        self.seed = seed
        self._gone_frames = 0                              # plantage (#321) : l'etat repart, la carte de l'image d'avant ne dit plus rien
        w, h = self.size
        zone = zone or rc.Zone()
        count = rc.base_seed_count(zone.sym, zone.branches) if zone.sym in rc.SYM_MODES[1:] else rc.SEED_COUNT
        seeds = rc.colonize(rc.initial_seeds(seed, count), zone.sym, zone.branches, zone.free, w / h, salt=seed)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        v = np.zeros((h, w), np.float32)
        for sx, sy, rad in seeds:
            dx = np.abs(xx + 0.5 - sx * w)
            dy = np.abs(yy + 0.5 - sy * h)
            dx, dy = np.minimum(dx, w - dx), np.minimum(dy, h - dy)            # grille en boucle
            v[dx * dx + dy * dy <= (rad / self.plan.reduce) ** 2] = 1.0           # rayon donne en cellules affichees
        self.write(np.ones((h, w), np.float32), v)

    def write(self, u, v) -> None:
        """Ecrit l'etat (U, V : tableaux (h, w), haut en premier) dans la texture courante (en RG16F : W = 1 - U)."""
        first = 1.0 - np.asarray(u, np.float32) if self.dtype == "f2" else u
        data = np.stack([first, v], axis=2)[::-1].astype(np.float16 if self.dtype == "f2" else np.float32)
        self.tex[self.cur].write(np.ascontiguousarray(data).tobytes())

    def _read(self):
        """(U, V) en float32, forme (h, w), haut en premier (en RG16F, U = 1 - W)."""
        w, h = self.size
        raw = np.frombuffer(self.tex[self.cur].read(), dtype=np.float16 if self.dtype == "f2" else np.float32)
        a = raw.reshape(h, w, 2)[::-1].astype(np.float32)
        first = 1.0 - a[:, :, 0] if self.dtype == "f2" else a[:, :, 0].copy()
        return first, a[:, :, 1].copy()

    def read_v(self):
        """V en float32, forme (h, w), haut en premier."""
        return self._read()[1]

    def _ensure_gone(self) -> bool:
        """Cree (une fois par grille) les deux cartes `gone` et leurs framebuffers, et compile la passe de plantage. Faux si c'est impossible."""
        if self._gone_failed:
            return False
        if self.gone_tex:
            return True
        try:
            if self.plant_prog is None:
                vert = (self._shader_dir / "quad.vert").read_text(encoding="utf-8")
                frag = (self._shader_dir / "rd_plant.frag").read_text(encoding="utf-8")
                self.plant_prog = make_program(self.ctx, vert, frag)
                self.plant_vao = self.ctx.vertex_array(self.plant_prog, [(self._vbo, "2f", "in_pos")])
            tex = [self.ctx.texture(self.size, 4, dtype="f4") for _ in range(2)]
            for t in tex:
                t.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.gone_tex = tex
            self.gone_fbo = [self.ctx.framebuffer(color_attachments=[self.zone_tex, self.ds_tex, t]) for t in tex]
        except Exception:
            for obj in (*self.gone_fbo, *self.gone_tex):
                obj.release()
            self.gone_tex, self.gone_fbo, self._gone_failed = [], [], True
            return False
        self._gone_i, self._gone_frames = 0, 0
        return True

    def _plant(self, plant: PlantArgs) -> None:
        """Plante (#321) : les cellules dont `gone` vient de passer sous le seuil prennent l'etat de la tuile mure de leur forme (`rd_plant.frag`). Une passe
        sur l'etat courant, ecrite dans l'autre texture (ping-pong normal) ; les autres cellules sont recopiees telles quelles."""
        prog = self.plant_prog
        w, h = self.size
        for name, value in (("u_state", 0), ("u_gone", 3), ("u_gone_prev", 4), ("u_atlas", 5), ("u_grid", (float(self.full[0]), float(self.full[1]))),      # la tuile mure est en cellules affichees
                            ("u_offset", (int(plant.offset[0]), int(plant.offset[1]))), ("u_amount", float(min(max(plant.amount, 0.0), 1.0))),
                            ("u_thr", float(pl.PLANT_THR)), ("u_w", int(self.dtype == "f2")), ("u_tile", int(pl.TILE)), ("u_stops", len(pl.STOPS))):
            if name in prog:
                prog[name].value = value
        dst = 1 - self.cur
        self.fbo[dst].viewport = (0, 0, w, h)
        self.fbo[dst].use()
        self.tex[self.cur].use(0)
        self.gone_tex[self._gone_i].use(3)
        self.gone_tex[1 - self._gone_i].use(4)
        plant.atlas.use(5)
        self.plant_vao.render(moderngl.TRIANGLE_STRIP)
        self.cur = dst

    def step(self, n: int, shape: float, seeds=(), zone: rc.Zone | None = None, bud: bool = False, plant: PlantArgs | None = None,
             dt: float = 1.0) -> list:
        """`n` pas Gray-Scott a la forme `shape` (axe 0..2 : points, lignes, taches). Germes : (x, y) ou (x, y, rayon), positions normalisees
        origine haut gauche, poses 4 par pas sur les pas successifs (le shader n'en prend que 4). `zone` : carte de forme qui derive et
        symetrie (None = forme uniforme). `bud` (#187) : un germe ne prend que s'il touche de la matiere (sinon il est jete). `plant` (#321) :
        plantage d'un motif forme dans les zones qui s'ouvrent (None = comme avant : aucune passe, aucune lecture de plus).
        `dt` : duree d'un pas (`core.reaction.substeps`). Rayons des germes en cellules affichees.
        Rend les germes qui n'ont pas pu etre poses (moins de pas que de paquets de 4)."""
        if n <= 0 or not self.tex:
            return list(seeds)
        prev = self.ctx.fbo
        w, h = self.size
        prog = self.prog
        zone = zone or rc.Zone()
        prog["u_state"].value = 0
        prog["u_texel"].value = (1.0 / w, 1.0 / h)
        prog["u_grid"].value = (float(w), float(h))
        prog["u_fk"].value = rc.shape_feed_kill(shape)
        sym = rc.SYM_MODES.index(zone.sym) if zone.sym in rc.SYM_MODES else 0
        mask = zone.mask
        mask_on = mask.shape in rc.MASK_SHAPES[1:]
        dens_on = zone.dens.mode in rc.DENS_MODES[1:] and float(zone.dens.amount) > 0.0
        zoned = zone.mix > 0.0 or zone.void > 0.0 or mask_on or dens_on or zone.redraw.on
        if zoned:                                         # carte (F, K) des zones : une passe par appel, pas une par pas
            zp = self.zone_prog
            for name, value in (("u_mix", float(zone.mix)), ("u_base", float(shape)), ("u_zone_t", float(zone.t)),
                                ("u_fk3", [rc.SPOTS, rc.MAZE, rc.BLOB]), ("u_zone_cells", tuple(float(c) for c in rc.ZONE_CELLS)),
                                ("u_sym", sym), ("u_branches", rc.orbit_size("rot", zone.branches)), ("u_free", float(zone.free)),
                                ("u_aspect", w / h), ("u_free_zone", rc.FREE_ZONE),
                                ("u_void", float(zone.void)), ("u_void_fk", rc.VOID_FK), ("u_void_cells", tuple(float(c) for c in rc.VOID_CELLS)),
                                ("u_void_thr", rc.void_threshold(zone.void)), ("u_void_edge", rc.VOID_EDGE), ("u_dense_thr", rc.DENSE_THR),
                                ("u_dense_pull", rc.DENSE_PULL * min(max(float(zone.void), 0.0), 1.0)), ("u_void_t", float(zone.t) * rc.VOID_SPEED),
                                *rc.mask_uniforms(mask), *rc.dens_uniforms(zone.dens if dens_on else rc.Dens()),
                                *rc.redraw_uniforms(zone.redraw, zone.sym, zone.branches, w / h, self.full[1])):
                if name in zp:
                    zp[name].value = value
            planting = plant is not None and plant.amount > 0.0 and self._ensure_gone()
            if planting:                                   # plantage (#321) : la passe ecrit aussi `gone` (3e sortie), en ping-pong ; sinon la passe d'origine, rien de plus
                gi = 1 - self._gone_i
                zfbo = self.gone_fbo[gi]
            else:
                zfbo = self.zone_fbo
                self._gone_frames = 0
            zfbo.viewport = (0, 0, w, h)
            zfbo.use()
            self.zone_vao.render(moderngl.TRIANGLE_STRIP)
            self.zone_tex.use(1)
            self.ds_tex.use(2)
            if planting:
                self._gone_i = gi
                self._gone_frames += 1
                if self._gone_frames >= 2:                 # la carte de l'image d'avant existe : les cellules qui viennent de s'ouvrir sont plantees
                    self._plant(plant)
        else:
            self._gone_frames = 0
        free_noise = rc.FREE_NOISE if self.dtype == "f4" else 0.0          # en 16 bits un increment de 1e-3 serait perdu
        for name, value in (("u_zoned", int(zoned)), ("u_zone", 1), ("u_ds", 2), ("u_ds_on", int(dens_on)), ("u_sow_on", int(zone.redraw.sows)), ("u_sym", sym), ("u_free", float(zone.free)),
                            ("u_free_noise", free_noise), ("u_bud", int(bool(bud))), ("u_bud_level", rc.BUD_LEVEL),
                            ("u_w", int(self.dtype == "f2")), ("u_dt", float(dt)), ("u_diff", self.plan.ds(shape)), ("u_cell", 1.0 / self.plan.reduce)):
            if name in prog:
                prog[name].value = value
        cell = 1.0 / self.plan.reduce
        queue = [(s[0], s[1], (s[2] if len(s) > 2 else rc.SEED_RADIUS) * cell) for s in seeds]
        for i in range(n):
            batch, queue = queue[:4], queue[4:]
            if "u_seeds" in prog and batch:
                prog["u_seeds"].value = batch + [(0.0, 0.0, 0.0)] * (4 - len(batch))
            if "u_nseeds" in prog:
                prog["u_nseeds"].value = len(batch)
            if "u_step" in prog:
                prog["u_step"].value = self.steps % 4096
            self.steps += 1
            dst = 1 - self.cur
            self.fbo[dst].viewport = (0, 0, w, h)
            self.fbo[dst].use()
            self.tex[self.cur].use(0)
            self.vao.render(moderngl.TRIANGLE_STRIP)
            self.cur = dst
        if prev is not None:                               # contexte autonome (tests) : pas de framebuffer actif a rendre
            prev.use()
        return [(x, y, r / cell) for x, y, r in queue]

    def watch(self, now: float, zone: rc.Zone | None = None) -> bool:
        """Toutes les WATCH_S s, moyenne de V (mipmaps, niveau 1 x 1) ; motif eteint = ressemee (graine suivante, germes en orbite selon
        `zone`). Rend True si ressemee."""
        if self._watch_t is None:
            self._watch_t = now
            return False
        if now - self._watch_t < rc.WATCH_S or not self.tex:
            return False
        self._watch_t = now
        tex = self.tex[self.cur]
        tex.build_mipmaps()
        level = int(math.floor(math.log2(max(self.size))))
        raw = np.frombuffer(tex.read(level=level), dtype=np.float16 if self.dtype == "f2" else np.float32)
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        if float(raw[1]) < rc.DEAD_LEVEL:
            self.reset(self.seed + 1, zone)
            return True
        return False
