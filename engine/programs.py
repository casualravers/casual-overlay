"""Creation des programmes GLSL, avec un partage facultatif pour les TESTS (#272).

Avec un OpenGL logiciel (Mesa llvmpipe : la CI) le premier dessin d'un programme compile son shader (~7 s pour `scene.frag`), et chaque objet
neuf (Renderer, simulation du labyrinthe...) recreait ses programmes donc recompilait tout. `SHARE = True` (mis par `tools/check_gl.py`) fait
reutiliser les programmes de meme source par tous les objets d'un meme contexte OpenGL : ils sont gardes DANS le contexte et disparaissent avec lui.
`SHARE = False` (le vrai programme) : un programme neuf a chaque appel, comportement inchange.
"""
from __future__ import annotations

SHARE = False


def make_program(ctx, vertex: str, fragment: str):
    """Programme GLSL de ces deux sources ; partage par contexte quand `SHARE` est vrai."""
    if not SHARE:
        return ctx.program(vertex_shader=vertex, fragment_shader=fragment)
    cache = ctx.__dict__.setdefault("_casual_programs", {})
    key = (vertex, fragment)
    if key not in cache:
        cache[key] = ctx.program(vertex_shader=vertex, fragment_shader=fragment)
    return cache[key]