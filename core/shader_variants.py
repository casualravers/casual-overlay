"""Variantes allegees de `scene.frag` et `post.frag` (#522) : un effet coupe ne coute plus rien. Stdlib seulement.

Les deux shaders contiennent TOUS les effets, choisis par des `if` sur des uniforms : le GPU en paie une partie meme quand ils sont coupes. Une variante
est le MEME texte ou certains interrupteurs sont figes a la valeur qu'ils ont deja (`uniform float u_melt;` -> `const float u_melt = 0.0;`) : le compilateur
du pilote retire alors le code mort, et l'image ne peut pas changer puisque la valeur est celle qui aurait ete envoyee.

`scene_key` / `post_key` : valeurs des uniforms -> interrupteurs figes, un tuple (nom, valeur) trie qui sert de cle ; `freeze` : applique la cle au texte.
Ajouter un effet : son interrupteur dans une des listes ci-dessous. Regles :
- `ZERO` / `ZERO_VEC` : fige seulement quand la valeur est exactement nulle ; jamais un interrupteur qui bat avec le son (eclair, flash) : la cle changerait sans cesse ;
- `FIRST` : le vecteur n'est lu que si sa premiere composante est non nulle : nulle, on le fige a zero entier ;
- `EXACT` : un choix dans une liste (type de fond, de halo...), fige a sa valeur, si son effet est allume.
Le reste (compilation sans saccade, choix a chaque image) est dans `engine/variants.py`."""
from __future__ import annotations

import re

SCENE_LOGO_ZERO = ("u_glow", "u_melt", "u_cell", "u_dissolve", "u_use_pre")
SCENE_LOGO_FIRST = ("u_ola", "u_fill_k", "u_text_border")
SCENE_LOGO_EXACT = (("u_melt", "u_melt_style"), ("u_cell", "u_cell_style"))
POST_ZERO = ("u_holo", "u_foudre", "u_x_on", "u_cwarp", "u_cpix", "u_cmix", "u_csym", "u_trail", "u_hud", "u_dark", "u_warmth", "u_layer_on")
POST_ZERO_VEC = ("u_fx_bg", "u_fx_logo", "u_drop_uv", "u_drop_fx", "u_drop_light")
POST_EXACT = (("u_holo", "u_holo_type"), ("u_holo", "u_holo_style"), ("u_foudre", "u_foudre_new"))
SIZES = {"float": 1, "vec2": 2, "vec3": 3, "vec4": 4}


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _zeros(values: dict, names) -> list:
    return [(n, 0.0) for n in names if _number(values.get(n)) and values[n] == 0]


def _exact(values: dict, pairs) -> list:
    return [(n, float(values[n])) for switch, n in pairs if _number(values.get(switch)) and values[switch] != 0 and _number(values.get(n))]


def scene_key(values: dict) -> tuple:
    """Interrupteurs figes de `scene.frag` pour CETTE passe (`u_pass` : 0 fond, 1 couche du logo, 2 logo seul) : une passe ne garde que son code."""
    step = values.get("u_pass")
    if not _number(step):
        return ()
    out = [("u_pass", float(step))]
    if step < 0.5:
        mode = values.get("u_bg_mode")
        if _number(mode):
            out.append(("u_bg_mode", float(mode)))
            if mode > 0.5 and _number(values.get("u_bg_palette")):
                out.append(("u_bg_palette", float(values["u_bg_palette"])))
    else:
        out += _zeros(values, SCENE_LOGO_ZERO) + _exact(values, SCENE_LOGO_EXACT)
        out += [(n, 0.0) for n in SCENE_LOGO_FIRST if isinstance(values.get(n), (tuple, list)) and values[n][0] == 0]
    return tuple(sorted(out))


def post_key(values: dict) -> tuple:
    """Interrupteurs figes de `post.frag`. `u_trans` vaut -1 hors transition : fige aussi."""
    out = _zeros(values, POST_ZERO) + _exact(values, POST_EXACT)
    out += [(n, 0.0) for n in POST_ZERO_VEC if isinstance(values.get(n), (tuple, list)) and not any(values[n])]
    if _number(values.get("u_trans")) and values["u_trans"] < 0:
        out.append(("u_trans", -1.0))
    return tuple(sorted(out))


def freeze(source: str, key: tuple) -> str:
    """Le texte du shader avec les interrupteurs de `key` figes (declaration remplacee par une constante, meme ligne : les numeros de ligne des erreurs
    restent justes). Un nom que le shader ne declare pas comme uniform simple est ignore."""
    for name, value in key:
        def const(m, value=value, name=name) -> str:
            kind = m.group(1)
            text = repr(float(value))
            return f"const {kind} {name} = {text if kind == 'float' else f'{kind}({text})'};"
        source = re.sub(rf"\buniform\s+(float|vec2|vec3|vec4)\s+{re.escape(name)}\s*;", const, source)
    return source


def uniform_types(source: str) -> dict:
    """Uniforms declares : nom -> (type GLSL, est un tableau)."""
    return {m.group(2): (m.group(1), bool(m.group(3))) for m in re.finditer(r"^\s*uniform\s+(\w+)\s+(\w+)\s*(\[[^\]]*\])?\s*;", source, re.M)}


class Chooser:
    """Quand demander une variante : seulement si la meme cle est voulue a chaque image depuis `hold_s` secondes (une transition, un effet qui passe ne
    declenchent pas de compilation), et jamais deux fois. En attendant, le programme complet dessine la meme image. Plusieurs cles peuvent alterner dans
    une image (les passes de scene.frag, les doodles) : chacune a son propre compte."""

    GAP_S = 0.25                                   # plus longtemps sans etre voulue : le compte repart de zero

    def __init__(self, hold_s: float = 1.0) -> None:
        self.hold_s = hold_s
        self.seen: dict = {}                       # cle -> [voulue depuis, vue en dernier]
        self.asked: set = set()

    def want(self, key: tuple, now: float) -> bool:
        """Vrai une seule fois par cle : il est temps de la compiler."""
        if key in self.asked:
            return False
        times = self.seen.get(key)
        if times is None or now - times[1] > self.GAP_S:
            if len(self.seen) > 64:                # cles de passage : on oublie celles qui ne servent plus
                self.seen = {k: v for k, v in self.seen.items() if now - v[1] <= self.GAP_S}
            self.seen[key] = [now, now]
            return self._ask(key) if self.hold_s <= 0.0 else False
        times[1] = now
        return self._ask(key) if now - times[0] >= self.hold_s else False

    def _ask(self, key: tuple) -> bool:
        self.seen.pop(key, None)
        self.asked.add(key)
        return True
