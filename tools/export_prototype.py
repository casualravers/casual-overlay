"""Export pour le prototype Rust (`prototype-rust/`, #526) : tout ce qu'il lit de l'application actuelle, pour ne rien recopier a la main.

    python tools/export_prototype.py                                # table des reglages, scenes fabriquees, valeurs et images de reference
    python tools/export_prototype.py --textes SCENES.json DOSSIER   # images des textes de logo d'un fichier de scenes (dossier HORS du depot)
    python tools/export_prototype.py --coral                        # motifs de Coral : application contre prototype (apres `casual-proto --coral`)
    python tools/export_prototype.py --mesure [CAS ...]             # temps GPU de l'application sur les memes cas (1920 x 1080), tous ou ceux nommes

Sortie par defaut : `prototype-rust/export/` (ignore par git : se refabrique).

- `reglages.json` : la table de `core/params_schema.py` (defaut, plage, choix, portee) et l'ordre des listes que lisent les shaders ;
- `scenes.json` : les cas de test, au format du fichier de scenes de l'application ;
- `calculs.json` : entrees et resultats des fonctions pures (place du logo, portee du halo, passes du calcul de distance) ;
- `cas.json` : pour chaque cas, les valeurs envoyees a chaque shader a la derniere image ;
- `reference/*.png` : cette derniere image, dessinee par l'application ; `textes/` : l'image de chaque texte de logo.

Les images de `textes/` ont l'alpha DEJA multiplie (comme la texture de l'application). Le fichier de scenes de l'utilisateur est seulement lu.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import audio2wave_gl as gl                          # noqa: E402
from core import controls, halo_types, holo, params_schema, reaction, scenes, sto_fields  # noqa: E402
from engine.projection import logo_signature        # noqa: E402
from engine.render import load_logo, logo_layout, render_text    # noqa: E402

np = gl.np
SORTIE = ROOT / "prototype-rust" / "export"
TAILLE, IMAGES, PAS = (1280, 720), 90, 1.0 / 60.0
SEPARATEUR = "\x1f"                                  # entre les champs de la cle d'un texte (texte, police, couleur, alignement)
SILENCE = {"bass": 0.0, "mid": 0.0, "high": 0.0, "rms": 0.0, "beat": 0.0, "since_beat": 10.0, "beats": 0}
TEXTE = dict(logo_source="text", text_content="PROTOTYPE\nRUST", text_font="Arial Black")

DUO = dict(bg_palette="damier", bg_checker_style="duo")



def _coral(**reglages) -> dict:
    return dict(bg_palette="labyrinthe", **{f"bg_rd_{k}": v for k, v in reglages.items()})


# Cas fabriques : (nom, reglages du fond, reglages de l'overlay). Aucun ne vient des scenes de l'utilisateur.
CAS = (
    ("duo", DUO, {}),
    ("duo-regle", dict(bg_palette="damier", bg_checker_style="duo", bg_angle=40.0, bg_hue=0.3, bg_tile=60.0, bg_checker=0.5, bg_speed=2.0, bg_flip=3.0, bg_color1="#102040", bg_color2="#ff8800"),
     dict(logo_x=0.3, logo_y=0.6, logo_scale=0.5, logo_opacity=0.7, logo_glow=0.0)),
    ("duo-texte", dict(bg_palette="duo", bg_angle=200.0), dict(TEXTE, text_color="#ffe000", text_scale=0.3, fx_link=0.0, fxl_on=[1, 0, 1, 0], logo_x=0.4, logo_y=0.7)),      # palette au format d'avant #460
    ("classic", dict(bg_palette="damier", bg_checker_style="rainbow"), dict(master=1.5, fx_on=[1, 0, 0, 1, 1])),
    ("noise", dict(bg_palette="stochastique"), {}),
    ("noise-cellules", dict(bg_palette="stochastique", bg_sto_field="cells", bg_sto_size=20.0, bg_sto_regular=0.2, bg_sto_vary=0.8, bg_sto_density=0.6, bg_sto_soft=0.5, bg_sto_border=3.0,
                            bg_sto_border_color="#00ff66", bg_sto_rainbow=0.7), dict(logo_y=0.35)),
    ("noise-onde", dict(bg_palette="stochastique", bg_sto_field="waves", bg_sto_levels="3", bg_sto_invert=1.0, bg_sto_tex="wave", bg_sto_tex_scale=1.4, bg_angle=70.0, bg_sto_tile=3.0,
                        bg_sto_tile_stagger=1.0), dict(TEXTE, text_align="left")),
    # Halo (#536) : un cas par type sauf Oval, tous sur le fond du cas « duo » (le cout du halo est l'ecart avec lui), puis les styles, les irregularites et un texte.
    *((f"halo-{t}", DUO, dict(holo_on=1.0, holo_type=t)) for t in halo_types.VALUES if t != halo_types.LEGACY_VALUE),
    ("halo-cartoon", DUO, dict(holo_on=1.0, holo_type="rays", holo_style="cartoon", holo_a=0.2, holo_b=0.9, holo_levels=5.4, holo_edge=0.6, holo_fill=0.7, holo_hue=0.4, holo_spread=0.3, holo_sat=1.4)),
    ("halo-pastel", DUO, dict(holo_on=1.0, holo_type="corona", holo_style="pastel", holo_intensity=2.2, holo_reach=2.0, holo_outline=1.0, logo_x=0.25, logo_y=0.6, logo_scale=0.25)),
    ("halo-irregulier", DUO, dict(holo_on=1.0, holo_wobble=2.5, holo_wobble_speed=2.0, holo_speed=0.5, holo_intensity=3.0, holo_warp=2.0, holo_dust=2.5)),
    ("halo-texte", DUO, dict(TEXTE, holo_on=1.0, text_scale=0.25, logo_x=0.6, logo_y=0.3, logo_opacity=0.8)),
    # Coral (#537)
    ("coral", _coral(), {}),
    ("coral-regle", _coral(shape=0.2, scale=0.6, mix=0.7, drift=1.0, void=0.5, layers=0.8, offset=0.03, smooth=0.9, color1="#ffffff", color2="#3355ff", color3="#ff2299", ground="#201040"), {}),
    ("coral-miroir", _coral(sym="mirror_lr", free=0.0, smooth=0.0), {}),
    ("coral-quadrants", _coral(sym="quad", free=0.8, mix=0.4), {}),
    ("coral-rotation", _coral(sym="rot", branches=5, free=0.3, redraw="wave", redraw_rate=2.0, speed=4.0), {}),
    ("coral-cercles", _coral(mask="circles", mask_count=4.0, mask_size=0.6, mask_angle=30.0, mask_drift=2.0), {}),
    ("coral-bruit", _coral(mask="noise", mask_invert=1.0, mask_soft=0.9, shape=1.0), {}),
    ("coral-aimant", _coral(dens="magnet", dens_count=3.0, dens_drift=2.0, dens_amount=1.0), {}),
    ("coral-densites", _coral(dens="zones", dens_reach=0.8, scale=1.4), {}),
    ("coral-wave", _coral(redraw="wave", redraw_angle=130.0, speed=3.0), {}),
    ("coral-living", _coral(redraw="living", shape=0.9), {}),
    # vitesses et tailles du critere 5 : x1 et x16, taille 1 (cas « coral » pour x1) et 0,3
    ("coral-x16", _coral(speed=16.0), {}),
    ("coral-fin", _coral(scale=0.3), {}),
    ("coral-fin-x16", _coral(scale=0.3, speed=16.0), {}),
    # Son fabrique et reglages de salle (#538, voir EN_PLUS). Sans tremblement ni germes de kick : ils sont tires au hasard.
    ("son-duo", dict(DUO, bg_react=1.2, bg_zoom=1.5), dict(holo_on=1.0, holo_react=1.0, logo_jitter=0.0, fx_on=[1, 1, 1, 1, 1], logo_pulse=0.3)),
    ("son-noise", dict(bg_palette="stochastique", bg_sto_tex="wave", bg_react=0.8), dict(logo_jitter=0.0)),
    ("son-coral", _coral(spawn=0.0, redraw="wave", redraw_rate=2.0, layers=0.5), dict(logo_jitter=0.0)),
    ("salle-masters", DUO, dict(holo_on=1.0, holo_type="neon", fx_on=[1, 0, 0, 1, 1])),
    ("salle-panique", DUO, dict(holo_on=1.0, fx_on=[1, 1, 1, 1, 1])),
)


def _son(i: int) -> list[float]:
    """Son fabrique de l'image `i` : [basses, mediums, aigus, rms, kick, secondes depuis le kick, kicks], un kick toutes les 30 images."""
    depuis = (i % 30) * PAS + 0.004
    return [0.5 + 0.4 * math.sin(i * 0.2), 0.4 + 0.3 * math.sin(i * 0.11), 0.35 + 0.3 * math.sin(i * 0.7), 0.5, math.exp(-depuis / 0.12), depuis, i // 30 + 1]


EN_PLUS = {**{n: {"son": [_son(i) for i in range(IMAGES)]} for n in ("son-duo", "son-noise", "son-coral")},
           "salle-masters": {"masters": {"fx_master": 0.6, "bg_master": 0.4, "overlay_master": 0.7}}, "salle-panique": {"panique": True}}

# Scenes affichees l'une apres l'autre sans rien recreer ; seule la derniere image se compare, chacune finit donc sur ce qu'elle verifie.
SUITES = {
    "suite-taille": ("coral-regle", "coral"),                         # le motif garde sa matiere quand la taille change
    "suite-symetrie": ("coral", "coral-quadrants"),                   # il repart des germes, en 32 bits
    "suite-retour": ("coral", "halo-contour", "coral-living"),        # il repart aussi apres une autre scene
    "suite-halo": ("halo-contour", "duo"),                            # rien ne reste du halo
}


def _ecarts(graine: int, n: int) -> list:
    """Les tirages de `reaction.colonize` pour cette graine (decalage x, y et rayon de chaque copie d'un germe)."""
    hasard = random.Random(graine)
    return [[hasard.uniform(-1.0, 1.0) for _ in range(3)] for _ in range(n)]


def calculs_strobe() -> list:
    """Le limiteur de l'application sur des demandes a chaque image, avec un trou : ce qu'il accepte."""
    cas = []
    for hz, duree, cadence in ((10.0, 8.0, 144.0), (3.0, 2.0, 60.0), (30.0, 1.0, 60.0)):
        limiteur, instants = controls.StrobeLimiter(), [i / cadence for i in range(int(14 * cadence)) if not 4.0 < i / cadence < 5.5]
        cas.append({"hz": hz, "duree": duree, "instants": instants, "attendu": [limiteur.allow(t, hz, duree) for t in instants]})
    return cas


def calculs_coral() -> dict:
    """Fonctions pures de `core/reaction.py` : entrees et resultats."""
    rc, plans = reaction, ((False, reaction.PLAN), (True, reaction.PLAN_DENS))
    sequences = [[(300.0, "wave", 1.0, 0.0)] * 20, [(170.0, "wave", 2.0, 0.5)] * 12, [(200.0, "living", 1.0, 0.0)] * 5 + [(500.0, "none", 1.0, 0.0)] * 3 + [(30.0, "wave", 0.25, 1.0)] * 4]
    redessins = []
    for sym in rc.SYM_MODES:
        for angle, depart, pas in zip((20.0, 130.0, 303.3), ("none", "wave", "living"), sequences):
            h, vu = rc.RedrawClock(), []
            h.reset(depart)
            for temps, mode, rythme, kick in pas:
                r = h.advance(temps, mode, rythme, kick)._replace(angle=angle)
                vu += [r.pos, r.turn, r.living, *r.sow, *(rc.wave_uniforms(r, sym, 5, 16 / 9) if r.wave else (0.0, 0.0, 0.0))]
            redessins.append({"sym": sym, "angle": angle, "depart": depart, "pas": pas, "attendu": vu})
    return {
        "grilles": [{"echelle": e, "densite": d, "attendu": [*rc.grid_size(e), *rc.sim_size(e, pl)]} for d, pl in plans for e in (0.1, 0.3, 0.45, 0.6, 1.0, 1.37, 2.0)],
        "pas": [{"entrees": [dt, v, en, *rc.sim_size(e, pl)], "densite": d, "demi": demi, "attendu": list(rc.substeps(dt, v, en, rc.sim_size(e, pl), pl, demi))}
                for d, pl in plans for e in (0.3, 1.0) for dt in (0.0, 1 / 144, 1 / 60, 0.1) for v in (0.25, 1.0, 16.0) for en in (0.0, 0.7) for demi in (False, True)],
        "formes": [{"forme": f, "attendu": [*rc.shape_feed_kill(f), rc.PLAN.ds(f), rc.PLAN_DENS.ds(f)]} for f in (-1.0, 0.0, 0.3, 0.6, 1.0, 1.4, 2.0, 3.0)],
        "germes": [{"sym": sym, "branches": b, "libre": libre, "attendu": [x for g in rc.colonize(rc.initial_seeds(0, rc.base_seed_count(sym, b) if sym != "none" else rc.SEED_COUNT), sym, b, libre, 16 / 9, 0) for x in g]}
                   for sym in rc.SYM_MODES for b in (2, 5, 7, 8) for libre in (0.0, 0.6)],
        "redessins": redessins,
        "rattrapages": [{"entrees": [dt, s], "attendu": [rc.display_alpha(dt, s)]} for dt in (0.0, 1 / 60, 0.1) for s in (0.0, 0.2, 1.0)],
    }


def table() -> dict:
    """La table des reglages, prete pour le JSON."""
    return {"logo_defaut": str(gl.DEFAULT_PARAMS["logo_path"]), "champs_noise": {v: sto_fields.index(v) for v in sto_fields.VALUES},
            "damier_anciens": params_schema.LEGACY_BG_PALETTES,
            "halo_types": {v: halo_types.index(v) for v in halo_types.VALUES}, "halo_styles": {v: [halo_types.style_index(v), halo_types.style_base_sat(v)] for v in halo_types.STYLE_VALUES},
            "panique": {**{k: v for k, v in controls.PANIC_RESET.items() if k in params_schema.BY_KEY}, "fx_on": [0] * 5, "fxl_on": [0] * 4},
            "germes": {"positions": reaction.initial_seeds(0), "ecarts": _ecarts(0, 64)},
            "reglages": [{"cle": p.key, "defaut": p.default, "min": p.lo, "max": p.hi, "choix": list(p.choices) if p.choices else None, "portee": p.scope} for p in params_schema.TABLE]}


def table_de_calculs() -> dict:
    """Entrees et resultats des fonctions pures reprises en Rust, pour les comparer sans carte graphique."""
    places = [(l, h, a, e, x, y, pulse, texte) for l, h in ((1280, 720), (1920, 1080), (1024, 768)) for a in (0.4, 1.0, 6.0) for e in (0.2, 0.9)
              for x, y in ((0.5, 0.5), (0.1, 0.95)) for pulse in (0.0, 0.12, 0.5) for texte in (False, True)]
    return {"strobe": calculs_strobe(), "coral": calculs_coral(), "places": [{"entrees": list(c[:7]), "texte": c[7], "attendu": list(logo_layout(c[0], c[1], c[2], c[3], (c[4], c[5]), c[6], (0.0, 0.0), "height" if c[7] else "box"))} for c in places],
            "portees": [{"entrees": [r, l, h], "attendu": holo.halo_range(r, l, h)} for r in (0.0, 0.3, 1.3, 3.0) for l in (0.0, 0.1, 0.5, 1.7) for h in (0.0, 0.05, 0.4, 0.95)],
            "pas": [{"entrees": [l, h], "attendu": holo.jfa_steps(l, h)} for l, h in ((1, 1), (2, 1), (16, 9), (320, 180), (256, 144), (480, 270), (960, 540))]}


def scene_fabriquee(nom: str, fond: dict, overlay: dict) -> dict:
    return {"name": nom, "bg": "pattern", "mode": None, "live_overrides": None, "presets": {}, "fond": dict(fond, bg_mode="pattern"), "overlay": {"holo_on": 0.0, **overlay}}      # halo coupe sauf demande : il est allume par defaut


def valeurs(scene: dict) -> dict:
    """Les reglages que l'application pose pour cette scene, par-dessus les valeurs par defaut."""
    return {**gl.DEFAULT_PARAMS, **{k: v for k, v in scenes.scene_values(scene, dict(gl.DEFAULT_PARAMS)).items() if k != "_automation"}}


def cle_texte(p: dict) -> str | None:
    sig = logo_signature(p)
    return SEPARATEUR.join(str(v) for v in sig[1:]) if sig[0] == "text" else None


def ecrire_textes(liste: list[dict], dossier: Path) -> dict:
    """Une image par texte different ; rend {cle: nom du fichier}. Un texte vide n'a pas d'image."""
    dossier.mkdir(parents=True, exist_ok=True)
    noms: dict[str, str] = {}
    for p in liste:
        cle = cle_texte(p)
        if cle is None or cle in noms:
            continue
        rgba = render_text(*logo_signature(p)[1:])
        if rgba is None:
            continue
        noms[cle] = hashlib.sha1(cle.encode("utf-8")).hexdigest()[:16] + ".png"
        gl.PIL_Image.fromarray(rgba, "RGBA").save(dossier / noms[cle])
    (dossier / "textes.json").write_text(json.dumps(noms, ensure_ascii=False, indent=1), encoding="utf-8")
    return noms


def poser_logo(r, p: dict) -> None:
    if p["logo_source"] == "text":
        r.set_logo(render_text(*logo_signature(p)[1:]), "", "text")
    else:
        r.set_logo(load_logo(Path(p["logo_path"])), str(p["logo_path"]), "image")


def contexte():
    """Contexte OpenGL 3.3 d'une fenetre cachee (les variantes des shaders en demandent une)."""
    glfw = gl.glfw
    if glfw is None or not glfw.init():
        sys.exit("glfw indisponible : impossible de dessiner les references.")
    for hint, value in ((glfw.VISIBLE, False), (glfw.CONTEXT_VERSION_MAJOR, 3), (glfw.CONTEXT_VERSION_MINOR, 3), (glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)):
        glfw.window_hint(hint, value)
    win = glfw.create_window(64, 64, "export", None, None)
    if not win:
        sys.exit("Pas de fenetre OpenGL 3.3.")
    glfw.make_context_current(win)
    return gl.moderngl.create_context()


def _nombres(v) -> list[float]:
    return [float(x) for x in v] if isinstance(v, (tuple, list)) else [float(v)]


def en_salle(p: dict, plus: dict) -> dict:
    """Les masters ou la panique d'un cas, poses comme le fait l'application."""
    p = {**p, **plus.get("masters", {})}
    if plus.get("panique"):
        controls.panic(p)
    return p


def etat_du_son(v: list | None) -> dict:
    return dict(SILENCE) if v is None else dict(zip(("bass", "mid", "high", "rms", "beat", "since_beat", "beats"), v))


def dessiner(ctx, *suite: dict, son: list | None = None):
    """Dessine `IMAGES` images de chaque reglage de `suite`, l'un apres l'autre ; rend (image RGB haut en premier, {programme: {uniform: valeurs}}) de la derniere."""
    r = gl.Renderer(ctx, (64, 36), None)
    poser_logo(r, suite[0])
    fbo = ctx.framebuffer(color_attachments=[ctx.texture(TAILLE, 4)])
    vus: dict[str, dict] = {"scene": {}, "post": {}, "champ": {}, "graines": {}, "halo": {}, "simulation": {}, "zones": {}}
    fige: dict[str, dict] = {}
    pose, lie = r._set, r._bind_scene_units

    def note(prog, nom, valeur):
        for cle, cible in (("scene", r.scene_prog), ("post", r.post_prog), ("champ", r.sto_field_prog), ("graines", r.holo_jfa_prog), ("halo", r.holo_prog)):
            if prog is cible and nom in prog:
                vus[cle][nom] = _nombres(valeur)
        pose(prog, nom, valeur)

    def fige_scene():                                 # les valeurs du fond et du logo, avant que la fin de `draw` les remette a zero pour les doodles
        fige["scene"] = dict(vus["scene"])
        lie()
    r._set, r._bind_scene_units = note, fige_scene
    for i in range(IMAGES * len(suite)):
        p = suite[i // IMAGES]
        r.draw(fbo, TAILLE, etat_du_son(son[i] if son else None), p, i * PAS)
    for nom in ("u_au_bg", "u_au_logo"):              # tableaux ecrits en octets, hors de `_set`
        if nom in r.post_prog:
            vus["post"][nom] = [float(x) for x in np.array(r.post_prog[nom].value, dtype=float).ravel()]
    image = np.frombuffer(fbo.read(components=3), np.uint8).reshape(TAILLE[1], TAILLE[0], 3)[::-1]
    if p["bg_mode"] == "pattern" and p["bg_palette"] == "labyrinthe":      # ses passes posent leurs valeurs sans passer par `_set`
        for cle, prog in (("simulation", r.rd.prog), ("zones", r.rd.zone_prog)):
            if cle == "simulation" or r.rd.prog["u_zoned"].value:
                vus[cle] = {nom: [float(x) for x in np.array(prog[nom].value, dtype=float).ravel()] for nom in prog if hasattr(prog[nom], "value") and nom != "in_pos"}
    return image, {**vus, **fige}


def exporter(sortie: Path) -> None:
    (sortie / "reference").mkdir(parents=True, exist_ok=True)
    fabriquees = [scene_fabriquee(*c) for c in CAS]
    (sortie / "calculs.json").write_text(json.dumps(table_de_calculs()), encoding="utf-8")
    (sortie / "reglages.json").write_text(json.dumps(table(), ensure_ascii=False, indent=1), encoding="utf-8")
    (sortie / "scenes.json").write_text(json.dumps({"version": 1, "scenes": fabriquees, "sets": [], "active_set": ""}, ensure_ascii=False, indent=1), encoding="utf-8")
    ecrire_textes([valeurs(s) for s in fabriquees], sortie / "textes")
    ctx = contexte()
    cas = []
    for scene in fabriquees:
        plus = EN_PLUS.get(scene["name"], {})
        image, uniforms = dessiner(ctx, en_salle(valeurs(scene), plus), son=plus.get("son"))
        gl.PIL_Image.fromarray(image).save(sortie / "reference" / f"{scene['name']}.png")
        cas.append({"nom": scene["name"], "uniforms": uniforms, **plus})
        print(f"  {scene['name']} : {sum(len(u) for u in uniforms.values())} valeurs")
    par_nom = {s["name"]: valeurs(s) for s in fabriquees}
    for nom, suite in SUITES.items():
        gl.PIL_Image.fromarray(dessiner(ctx, *(par_nom[s] for s in suite))[0]).save(sortie / "reference" / f"{nom}.png")
    (sortie / "cas.json").write_text(json.dumps({"suites": SUITES, "carte": ctx.info["GL_RENDERER"], "taille": TAILLE, "images": IMAGES, "pas": PAS, "cas": cas}, indent=1), encoding="utf-8")
    print(f"Export ecrit dans {sortie} ({ctx.info['GL_RENDERER']})")


def comparer_coral(sortie: Path) -> bool:
    """Critere 3 de #537 : 6000 pas depuis les memes germes, l'application contre les motifs ecrits par `casual-proto --coral`, sur la meme carte."""
    from engine.reaction import ReactionDiffusion
    ctx = contexte()
    carte, autre = ctx.info["GL_RENDERER"], (sortie / "coral" / "carte.txt").read_text(encoding="utf-8")
    if carte != autre:
        sys.exit(f"Cartes differentes : prototype sur {autre}, application sur {carte}. Relancer l'un des deux.")
    vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32).tobytes())

    def aspect(v):                                    # (part couverte, taille des lignes en hauteurs d'image) : meme mesure que check_reaction_sim
        f = np.abs(np.fft.fft2(v - v.mean())) ** 2
        ky, kx = np.meshgrid(np.fft.fftfreq(v.shape[0]) * v.shape[0], np.fft.fftfreq(v.shape[1]) * v.shape[1] * 9 / 16, indexing="ij")
        return float((v > 0.25).mean()), 1.0 / float((f * np.hypot(kx, ky)).sum() / f.sum())
    print(f"Coral apres 6000 pas, {carte}")
    bon = True
    for nom, forme in (("points", 0.0), ("lignes", 1.0), ("taches", 2.0)):
        for bits in (16, 32):
            rd = ReactionDiffusion(ctx, vbo, gl.SHADER_DIR)
            rd.half = bits == 16
            rd.ensure(1.0, plan=reaction.PLAN)
            for _ in range(300):
                rd.step(20, forme, dt=reaction.PLAN.dt)
            t = rd.shown(False)
            v0 = np.frombuffer(t.read(), np.float16).reshape(rd.full[1], rd.full[0], 2)[::-1, :, 1].astype(np.float32)
            v1 = np.fromfile(sortie / "coral" / f"{nom}-{bits}.f32", "<f4").reshape(v0.shape)
            (c0, l0), (c1, l1) = aspect(v0), aspect(v1)
            ok = abs(c1 - c0) <= 0.03 and abs(l1 / l0 - 1.0) <= 0.05
            bon &= ok
            print(f"  [{'OK' if ok else 'ECHEC'}] {nom} {bits} bits : couvert {c0:.3f} / {c1:.3f}, lignes {l0:.4f} / {l1:.4f}, ecart moyen de V {float(np.abs(v1 - v0).mean()):.5f}")
    return bon


def mesurer(noms=(), taille=(1920, 1080), images: int = 240) -> None:
    """Temps GPU median de l'application, programme complet puis variantes allegees (#522)."""
    from engine.variants import Compiler
    ctx = contexte()
    print(f"Application actuelle, {taille[0]} x {taille[1]}, {ctx.info['GL_RENDERER']}")
    fbo = ctx.framebuffer(color_attachments=[ctx.texture(taille, 4)])
    for scene in (scene_fabriquee(*c) for c in CAS if not noms or c[0] in noms):
        p, res = valeurs(scene), []
        for allege in (False, True):
            r = gl.Renderer(ctx, (64, 36), None)
            poser_logo(r, p)
            if allege:
                r.set_compiler(Compiler())
                fin, i = time.monotonic() + 15.0, 0
                while time.monotonic() < fin and (r.scene_prog.last is None or r.post_prog.last is None):
                    r.draw(fbo, taille, dict(SILENCE), p, i * PAS)
                    i += 1
                    time.sleep(0.01)
            query, ms = ctx.query(time=True), []
            for i in range(images):
                with query:
                    r.draw(fbo, taille, dict(SILENCE), p, 20.0 + i * PAS)
                ms.append(query.elapsed / 1e6)
            res.append(float(np.median(ms[40:])))
        print(f"  {scene['name']:16s} programme complet {res[0]:6.2f} ms   variantes {res[1]:6.2f} ms")


def main() -> None:
    ap = argparse.ArgumentParser(description="Export pour le prototype Rust")
    ap.add_argument("--sortie", type=Path, default=SORTIE)
    ap.add_argument("--textes", nargs=2, metavar=("SCENES", "DOSSIER"), help="images des textes de logo de ce fichier de scenes")
    ap.add_argument("--mesure", nargs="*", metavar="CAS", help="temps GPU de l'application sur ces cas (tous si aucun nom)")
    ap.add_argument("--coral", action="store_true", help="compare les motifs de Coral ecrits par le prototype (casual-proto --coral) a ceux de l'application")
    args = ap.parse_args()
    if args.textes:
        source, dossier = Path(args.textes[0]), Path(args.textes[1]).resolve()
        if ROOT in dossier.parents or dossier == ROOT:
            sys.exit("Le dossier des textes doit etre HORS du depot (textes de l'utilisateur).")
        donnees = json.loads(source.read_text(encoding="utf-8"))
        noms = ecrire_textes([valeurs(s) for s in donnees.get("scenes", []) if isinstance(s, dict)], dossier)
        print(f"{len(noms)} texte(s) ecrit(s) dans {dossier}")
    elif args.coral:
        sys.exit(0 if comparer_coral(args.sortie.resolve()) else 1)
    elif args.mesure is not None:
        mesurer(args.mesure)
    else:
        exporter(args.sortie.resolve())


if __name__ == "__main__":
    main()
