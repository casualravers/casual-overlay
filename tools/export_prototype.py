"""Export pour le prototype Rust (`prototype-rust/`, #526) : tout ce qu'il lit de l'application actuelle, pour ne rien recopier a la main.

    python tools/export_prototype.py                                # table des reglages, scenes fabriquees, valeurs et images de reference
    python tools/export_prototype.py --textes SCENES.json DOSSIER   # images des textes de logo d'un fichier de scenes (dossier HORS du depot)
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
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import audio2wave_gl as gl                          # noqa: E402
from core import halo_types, holo, params_schema, scenes, sto_fields  # noqa: E402
from engine.projection import logo_signature        # noqa: E402
from engine.render import load_logo, logo_layout, render_text    # noqa: E402

np = gl.np
SORTIE = ROOT / "prototype-rust" / "export"
TAILLE, IMAGES, PAS = (1280, 720), 90, 1.0 / 60.0
SEPARATEUR = "\x1f"                                  # entre les champs de la cle d'un texte (texte, police, couleur, alignement)
SILENCE = {"bass": 0.0, "mid": 0.0, "high": 0.0, "rms": 0.0, "beat": 0.0, "since_beat": 10.0, "beats": 0}
TEXTE = dict(logo_source="text", text_content="PROTOTYPE\nRUST", text_font="Arial Black")

DUO = dict(bg_palette="damier", bg_checker_style="duo")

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
)


def table() -> dict:
    """La table des reglages, prete pour le JSON."""
    return {"logo_defaut": str(gl.DEFAULT_PARAMS["logo_path"]), "champs_noise": {v: sto_fields.index(v) for v in sto_fields.VALUES},
            "damier_anciens": params_schema.LEGACY_BG_PALETTES,
            "halo_types": {v: halo_types.index(v) for v in halo_types.VALUES}, "halo_styles": {v: [halo_types.style_index(v), halo_types.style_base_sat(v)] for v in halo_types.STYLE_VALUES},
            "reglages": [{"cle": p.key, "defaut": p.default, "min": p.lo, "max": p.hi, "choix": list(p.choices) if p.choices else None, "portee": p.scope} for p in params_schema.TABLE]}


def table_de_calculs() -> dict:
    """Entrees et resultats des fonctions pures reprises en Rust, pour les comparer sans carte graphique."""
    places = [(l, h, a, e, x, y, pulse, texte) for l, h in ((1280, 720), (1920, 1080), (1024, 768)) for a in (0.4, 1.0, 6.0) for e in (0.2, 0.9)
              for x, y in ((0.5, 0.5), (0.1, 0.95)) for pulse in (0.0, 0.12, 0.5) for texte in (False, True)]
    return {"places": [{"entrees": list(c[:7]), "texte": c[7], "attendu": list(logo_layout(c[0], c[1], c[2], c[3], (c[4], c[5]), c[6], (0.0, 0.0), "height" if c[7] else "box"))} for c in places],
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


def dessiner(ctx, p: dict):
    """Dessine `IMAGES` images ; rend (image RGB haut en premier, {programme: {uniform: valeurs}}) de la derniere."""
    r = gl.Renderer(ctx, (64, 36), None)
    poser_logo(r, p)
    fbo = ctx.framebuffer(color_attachments=[ctx.texture(TAILLE, 4)])
    vus: dict[str, dict] = {"scene": {}, "post": {}, "champ": {}, "graines": {}, "halo": {}}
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
    for i in range(IMAGES):
        r.draw(fbo, TAILLE, dict(SILENCE), p, i * PAS)
    for nom in ("u_au_bg", "u_au_logo"):              # tableaux ecrits en octets, hors de `_set`
        if nom in r.post_prog:
            vus["post"][nom] = [float(x) for x in np.array(r.post_prog[nom].value, dtype=float).ravel()]
    image = np.frombuffer(fbo.read(components=3), np.uint8).reshape(TAILLE[1], TAILLE[0], 3)[::-1]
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
        image, uniforms = dessiner(ctx, valeurs(scene))
        gl.PIL_Image.fromarray(image).save(sortie / "reference" / f"{scene['name']}.png")
        cas.append({"nom": scene["name"], "uniforms": uniforms})
        print(f"  {scene['name']} : {sum(len(u) for u in uniforms.values())} valeurs")
    (sortie / "cas.json").write_text(json.dumps({"carte": ctx.info["GL_RENDERER"], "taille": TAILLE, "images": IMAGES, "pas": PAS, "cas": cas}, indent=1), encoding="utf-8")
    print(f"Export ecrit dans {sortie} ({ctx.info['GL_RENDERER']})")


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
    args = ap.parse_args()
    if args.textes:
        source, dossier = Path(args.textes[0]), Path(args.textes[1]).resolve()
        if ROOT in dossier.parents or dossier == ROOT:
            sys.exit("Le dossier des textes doit etre HORS du depot (textes de l'utilisateur).")
        donnees = json.loads(source.read_text(encoding="utf-8"))
        noms = ecrire_textes([valeurs(s) for s in donnees.get("scenes", []) if isinstance(s, dict)], dossier)
        print(f"{len(noms)} texte(s) ecrit(s) dans {dossier}")
    elif args.mesure is not None:
        mesurer(args.mesure)
    else:
        exporter(args.sortie.resolve())


if __name__ == "__main__":
    main()
