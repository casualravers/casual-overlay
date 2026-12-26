"""Scenes : un clic (ou F1 a F9) change tout le look d'un coup.

Une scene = (fond audio2wave OU fond genere) + overlay :
  - `bg` = "live" : le fond est le visuel d'audio2wave ; la scene retient le mode (live / snap / ridge) et l'etat de son
    panneau (`live_overrides`, meme forme qu'un preset d'audio2wave) **dans scenes.json** : jamais dans les presets
    d'audio2wave, qui sont autre chose (un preset est une boite de reglages, une scene un look complet) ;
  - `bg` = "pattern" : le fond est le motif genere ; la scene retient son reglage (`capture_background`), et le mode
    d'audio2wave n'est pas touche (le motif remplace le visuel, il ne le configure pas) ;
  - dans les deux cas, le reglage overlay (`capture_overlay` : logo, effets, halo, fonte, cellules, noise, automations).

Ce module est pur (aucune fenetre) : stockage ordonne, capture et valeurs a appliquer. La GUI (gl_gui.py) fait le reste.
"""
from __future__ import annotations

import contextlib
import json
import marshal
import random
import re
import sys
from pathlib import Path

from core import automation as auto
from core import controls
from core import params as prm
from core import params_schema
from core import randomizer
from core.labels import label as ui_name

SCENES_PATH = Path.home() / ".audio2wave" / "scenes.json"
MASTERS_PATH = Path.home() / ".audio2wave" / "masters.json"     # memoires de masters (reglages de salle) : dix emplacements
MASTER_SLOTS = 10
PREVIEW_DIR = Path.home() / ".audio2wave" / "previews"            # apercus des scenes (capture reduite de la projection)
IMPORT_DIR = Path.home() / ".audio2wave" / "imported"        # medias extraits des archives de set importees (voir core/setpack.py)
KEYS = 9                          # touches F1 a F9 : les 9 premieres entrees du set actif (pas de limite au-dela)
DEFAULT_SET = "principal"        # set qui recoit les scenes d'un ancien scenes.json
MAX_NAME = 200                    # pas de limite pratique : les noms longs sont affiches en entier ou raccourcis a l'ecran
VJ_SECONDS = (10, 20, 30, 60, 120, 300)          # durees proposees dans le menu du VJ
VJ_BARS = controls.BAR_CHOICES                     # changement en rythme : toutes les N mesures (4 kicks detectes chacune)
VJ_DEFAULTS = {"seconds": 30, "order": "seq", "unit": "seconds", "bars": 8, "on_drop": False}    # "seq" = dans l'ordre, "random" = au hasard (jamais la meme deux fois),
                                                 # "alea" = Full Randomizer (scene tiree a chaque changement, voir randomizer.py)
VJ_ORDERS = ("seq", "random", "alea")
VJ_DEFAULTS["random"] = randomizer.clean_settings(None)       # reglages du hasard du set (banque, sources, verrous)


# Reglages d'audio2wave qu'une scene ne retient ni n'applique jamais : l'entree audio reste celle qui est active, et la
# fenetre de rendu garde son etat (plein ecran, taille) : une scene change le look, pas l'installation.
SCENE_EXCLUDED = ("device", "fullscreen", "size")


def live_preset_name(name: str) -> str:
    """Nom que portaient les presets d'audio2wave crees par les premieres versions des scenes (migration)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "scene"
    return f"scene-{slug}"


def _copy(value):
    """Copie privee et complete d'une valeur JSON (dict, liste, texte, nombre) : ~5 fois plus rapide que `copy.deepcopy`."""
    return marshal.loads(marshal.dumps(value))


class FileMemory:
    """Contenu valide des fichiers JSON garde en memoire (#264) : `scenes.json` d'une vraie bibliotheque pese 3 Mo et etait relu a CHAQUE question
    posee au carnet (17 fois par clic de scene, deux fois par seconde par la telecommande). La cle est la date de modification (ns) + la taille : un
    fichier change de l'exterieur est relu. Partagee entre les carnets d'un meme fichier. L'entree est remplacee d'un bloc, jamais modifiee : lisible
    depuis un autre fil. **Ce qui est garde est en lecture seule** : on n'en rend que des copies (`_copy`)."""

    def __init__(self, clean) -> None:
        self.clean = clean                         # fonction(contenu JSON brut) -> contenu valide
        self.entries: dict = {}                    # chemin -> (cle, texte, contenu valide, {id(partie): partie serialisee})

    @staticmethod
    def key(path: Path):
        try:
            st = path.stat()
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def entry(self, path: Path) -> tuple:
        key, kept = self.key(path), self.entries.get(str(path))
        if kept is not None and key is not None and kept[0] == key:
            return kept
        try:
            text = path.read_text(encoding="utf-8") if key is not None else ""
        except (OSError, ValueError):
            text = ""
        try:
            raw = json.loads(text)
        except ValueError:
            raw = None
        return self._keep(path, key, text, raw)        # cle prise AVANT la lecture : une ecriture entre les deux fera relire

    def _keep(self, path: Path, key, text: str, raw) -> tuple:
        made = (key, text, self.clean(raw), {})
        self.entries[str(path)] = made
        return made

    @staticmethod
    def blob(entry: tuple, part) -> bytes:
        """Forme serialisee d'une partie de `entry[2]` (une scene), gardee avec l'entree. Meme contenu = memes octets (format 2 : sans references)."""
        found = entry[3].get(id(part))                 # `part` vit aussi longtemps que l'entree : son id ne peut pas etre repris
        if found is None:
            found = entry[3][id(part)] = marshal.dumps(part, 2)
        return found

    def private(self, entry: tuple, part):
        """Copie privee d'une partie souvent demandee : seule la relecture de sa forme serialisee coute."""
        return marshal.loads(self.blob(entry, part))

    def write(self, path: Path, text: str, raw=None) -> None:
        """Ecrit le fichier et garde ce qu'il contient, sans le relire (`raw` : ce que `text` donne une fois decode, si l'appelant l'a deja)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self._keep(path, self.key(path), text, json.loads(text) if raw is None else raw)


class TextMemory:
    """Texte JSON (indente) de chaque scene, garde d'une ecriture a l'autre (#264) : refaire les 3 Mo a chaque clic d'une case du set prenait ~0,1 a 0,3 s.
    Le texte rendu est EXACTEMENT celui de `json.dumps(..., indent=2, ensure_ascii=False)` : le format du fichier ne change pas."""

    def __init__(self) -> None:
        self.kept: dict = {}                       # scene serialisee -> (texte, scene decodee) ; seulement celles de la derniere ecriture

    def render(self, data: dict) -> tuple[str, dict]:
        """(texte du fichier, son contenu decode)."""
        made, parts = {}, []
        for scene in data["scenes"]:
            try:
                key = marshal.dumps(scene, 2)
            except ValueError:                     # valeur que marshal ne connait pas (sous-classe de nombre) : pas de memoire pour celle-la
                key = None
            got = self.kept.get(key) if key is not None else None
            if got is None:
                text = json.dumps(scene, indent=2, ensure_ascii=False)
                got = (text.replace("\n", "\n    "), json.loads(text))
            if key is not None:
                made[key] = got
            parts.append(got)
        self.kept = made
        sets = json.dumps(data["sets"], indent=2, ensure_ascii=False)
        scenes_text = "[\n    " + ",\n    ".join(p[0] for p in parts) + "\n  ]" if parts else "[]"
        text = ('{\n  "version": 2,\n  "scenes": ' + scenes_text + ',\n  "sets": ' + sets.replace("\n", "\n  ")
                + ',\n  "active_set": ' + json.dumps(data["active_set"], ensure_ascii=False) + "\n}")
        return text, {"version": 2, "scenes": [p[1] for p in parts], "sets": json.loads(sets), "active_set": data["active_set"]}


class MasterBook:
    """Memoires de masters : `MASTER_SLOTS` emplacements, chacun `{"name", "values"}` ou vide (None). `values` ne garde que les cles de
    `params.MEMORY_KEYS` (reglages de salle sans etats du moment), validees par `coerce_params`. Fichier JSON illisible = emplacements vides."""

    def __init__(self, path_getter) -> None:
        self._path_getter = path_getter

    @property
    def path(self) -> Path:
        return Path(self._path_getter())

    def slots(self) -> list:
        return _copy(self._memory.entry(self.path)[2])

    @staticmethod
    def _clean(data) -> list:
        raw = data.get("slots") if isinstance(data, dict) else None
        out: list = [None] * MASTER_SLOTS
        for i, slot in enumerate(raw[:MASTER_SLOTS] if isinstance(raw, list) else []):
            if isinstance(slot, dict) and isinstance(slot.get("values"), dict) and isinstance(slot.get("name"), str):
                values = {k: v for k, v in prm.coerce_params(slot["values"]).items() if k in prm.MEMORY_KEYS and k in slot["values"]}
                out[i] = {"name": slot["name"][:MAX_NAME] or f"M{i + 1}", "values": values}
                if isinstance(slot.get("automation"), dict):      # (#378) les courbes des cinq masters, rappelees avec la memoire
                    merged = auto.merge_automation(slot["automation"])
                    out[i]["automation"] = {k: merged[k] for k in auto.MASTER_AUTOMATION_KEYS}
        return out

    def save(self, index: int, name: str, params: dict) -> bool:
        if not 0 <= index < MASTER_SLOTS:
            return False
        slots = self.slots()
        slots[index] = {"name": (name or "").strip()[:MAX_NAME] or f"M{index + 1}",
                        "values": json.loads(json.dumps({k: params[k] for k in prm.MEMORY_KEYS if k in params}))}
        state = params.get("_automation")
        if isinstance(state, dict) and any(k in state for k in auto.MASTER_AUTOMATION_KEYS):
            slots[index]["automation"] = json.loads(json.dumps({k: state[k] for k in auto.MASTER_AUTOMATION_KEYS if k in state}))
        self._memory.write(self.path, json.dumps({"version": 1, "slots": slots}, indent=2))
        return True

    def get(self, index: int) -> dict | None:
        slots = self.slots()
        return slots[index] if 0 <= index < len(slots) else None

    _memory = FileMemory(lambda raw: MasterBook._clean(raw))


class SceneBook:
    """La **bibliotheque de scenes** et les **sets** (enchainements de scenes) ; fichier JSON ecrit par `_save` :
    `{"version": 2, "scenes": [...], "sets": [{"name", "entries": [{"scene", "media"}], "vj"}], "active_set": "..."}`.

    Les scenes sont des briques : un set les **reference par nom** (autant qu'on veut, plusieurs fois, dans plusieurs sets),
    chaque entree pouvant porter son propre `media` (logo / texte / video, voir `capture_media`). Modifier une scene la
    modifie dans tous les sets. Les touches F1..F9 sont celles des 9 premieres entrees du set actif. Un fichier d'avant les
    sets (`{"scenes": [...], "vj": {...}}`) est lu comme un set `principal` qui les contient toutes."""

    UNDO_LIMIT = 40
    # etiquette de chaque operation (par nom de la methode qui ecrit), pour « Annuler : ... »
    LABELS = {"put": "Enregistrer la scene", "delete": "Supprimer la scene", "new_set": "Nouveau set", "rename_set": "Renommer le set",
              "delete_set": "Supprimer le set", "add_entry": "Ajouter au set", "remove_entry": "Retirer du set",
              "remove_entries": "Retirer des lignes", "move_entry": "Deplacer une ligne", "set_entry_media": "Media d'une ligne",
              "set_entry_a2w": "Media d'une ligne", "set_entry_bg_video": "Video de fond d'une ligne", "set_entry_vj": "Duree / VJ d'une ligne",
              "set_entries_vj": "Duree / VJ des lignes", "duplicate_entries": "Dupliquer des lignes", "copy_entries_to_set": "Copier vers un set",
              "rename_scene": "Renommer la scene", "set_vj": "Reglages du VJ", "keep_scene": "Garder la scene", "import_set": "Importer un set",
              "set_preview": "Apercu de la scene", "set_star": "Etoile d'une scene"}
    _HISTORY: dict = {}                            # chemin du fichier -> {"undo": [...], "redo": [...], "depth": 0, "pushed": False, "label": None}

    def __init__(self, path_getter) -> None:
        self._path_getter = path_getter            # relu a chaque appel (les tests remplacent le chemin)

    @property
    def path(self) -> Path:
        return Path(self._path_getter())

    def _shared(self) -> dict:
        """Contenu valide garde en memoire, EN LECTURE SEULE : ne jamais le modifier ni le rendre a un appelant (voir `_copy`)."""
        return self._memory.entry(self.path)[2]

    @staticmethod
    def _clean_vj(raw) -> dict:
        out = dict(VJ_DEFAULTS)
        if isinstance(raw, dict):
            if isinstance(raw.get("seconds"), (int, float)) and not isinstance(raw["seconds"], bool):
                out["seconds"] = min(max(float(raw["seconds"]), 5.0), 300.0)
            if raw.get("order") in VJ_ORDERS:
                out["order"] = raw["order"]
            if raw.get("unit") in ("seconds", "bars"):
                out["unit"] = raw["unit"]
            if isinstance(raw.get("bars"), int) and not isinstance(raw["bars"], bool) and raw["bars"] in VJ_BARS:
                out["bars"] = raw["bars"]
            if isinstance(raw.get("on_drop"), bool):
                out["on_drop"] = raw["on_drop"]                  # changer de scene au drop detecte (en plus du minuteur)
        out["random"] = randomizer.clean_settings(raw.get("random") if isinstance(raw, dict) else None)
        return out

    @staticmethod
    def _entry(e: dict, scene_name: str) -> dict:
        """Entree de set validee : `media` (overlay : logo / texte / video du logo, dict ou None), `a2w` (medias d'audio2wave :
        videos `video` interieure et `video2` exterieure du mode Snap, dict de chemins ou None), `seconds` (duree propre au VJ, 5..300, ou None = celle du set),
        `skip` (True = le VJ ne la joue pas ; on peut toujours la charger a la main), `bg_video` (video de fond propre a l'entree : remplace le
        fond de la scene, chemin ou None)."""
        media = e.get("media")
        a2w = e.get("a2w")
        a2w = {k: a2w[k] for k in A2W_MEDIA_KEYS if isinstance(a2w.get(k), str) and a2w[k].strip()} if isinstance(a2w, dict) else {}
        bgv = e.get("bg_video")
        bgv = bgv.strip() if isinstance(bgv, str) and bgv.strip() else None
        sec = e.get("seconds")
        seconds = min(max(float(sec), 5.0), 300.0) if isinstance(sec, (int, float)) and not isinstance(sec, bool) else None
        return {"scene": scene_name, "media": media if isinstance(media, dict) and media else None,
                "a2w": a2w or None, "bg_video": bgv, "seconds": seconds, "skip": e.get("skip") is True}

    @staticmethod
    def _rename_old_folders(library: list[dict]) -> tuple[list[dict], dict]:
        """Dossiers automatiques d'avant (`stochastique/`, `labyrinthe/`, `fond/`) -> noms anglais (`OLD_FOLDERS`, #269). Rend (bibliotheque, alias) ou `alias` :
        ancien nom en minuscules -> nouveau, pour que les entrees des sets suivent. Un nom deja pris garde son ancien dossier ; ecrit au prochain enregistrement."""
        taken = {x["name"].lower() for x in library}
        alias: dict[str, str] = {}
        for x in library:
            folder, leaf = scene_folder(x["name"])
            new = f"{OLD_FOLDERS[folder]}{FOLDER_SEP}{leaf}" if folder in OLD_FOLDERS else None
            if new is not None and new.lower() not in taken:
                alias[x["name"].lower()] = new
                taken.add(new.lower())
        if not alias:
            return library, alias
        return [dict(x, name=alias[x["name"].lower()]) if x["name"].lower() in alias else x for x in library], alias

    def _load(self) -> dict:
        """Contenu valide et complet, en copie privee : c'est le point de depart des methodes qui ecrivent."""
        return _copy(self._shared())

    @classmethod
    def _clean(cls, raw) -> dict:
        """Contenu brut du fichier -> contenu valide et complet (ancien format migre, entrees orphelines retirees, toujours au moins un set)."""
        raw = raw if isinstance(raw, dict) else {}
        items = raw.get("scenes")
        library = [x for x in items if isinstance(x, dict) and isinstance(x.get("name"), str)] if isinstance(items, list) else []
        library, alias = cls._rename_old_folders(library)
        known = {x["name"].lower() for x in library}
        raw_sets = raw.get("sets")
        sets = []
        if isinstance(raw_sets, list):
            for item in raw_sets:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                    continue
                entries = []
                for e in item.get("entries") if isinstance(item.get("entries"), list) else []:
                    ref = alias.get(e["scene"].lower(), e["scene"]) if isinstance(e, dict) and isinstance(e.get("scene"), str) else None
                    if ref is not None and ref.lower() in known:
                        entries.append(cls._entry(e, next(x["name"] for x in library if x["name"].lower() == ref.lower())))
                sets.append({"name": item["name"], "entries": entries, "vj": cls._clean_vj(item.get("vj"))})
        if not sets:                                   # ancien format (ou fichier vide) : un set principal avec toutes les scenes
            sets = [{"name": DEFAULT_SET, "entries": [cls._entry({}, x["name"]) for x in library],
                     "vj": cls._clean_vj(raw.get("vj"))}]
        active = raw.get("active_set")
        if not any(x["name"] == active for x in sets):
            active = sets[0]["name"]
        return {"scenes": library, "sets": sets, "active_set": active}

    def _save(self, data: dict, track: bool = True) -> None:
        if track:
            self._track(sys._getframe(1).f_code.co_name)
        self._memory.write(self.path, *self._texts.render(data))

    # ---- annuler / retablir : l'etat d'avant chaque ecriture est garde en memoire (partage entre les fenetres reconstruites)
    def _hist(self) -> dict:
        return SceneBook._HISTORY.setdefault(str(self.path), {"undo": [], "redo": [], "depth": 0, "pushed": False, "label": None})

    def _text(self) -> str:
        return self._memory.entry(self.path)[1]

    def _track(self, method: str) -> None:
        h = self._hist()
        if h["depth"] and h["pushed"]:
            return                                        # meme groupe : un seul pas d'annulation
        h["undo"].append((h["label"] if h["depth"] else self.LABELS.get(method, "Modification du set"), self._text()))
        del h["undo"][:-self.UNDO_LIMIT]
        h["redo"].clear()
        if h["depth"]:
            h["pushed"] = True

    @contextlib.contextmanager
    def group(self, label: str):
        """Les ecritures faites dans ce bloc ne forment qu'UN pas d'annulation (ex. « +5 » = cinq scenes, un seul Annuler)."""
        h = self._hist()
        if h["depth"] == 0:
            h["pushed"], h["label"] = False, label
        h["depth"] += 1
        try:
            yield
        finally:
            h["depth"] -= 1

    def undo_label(self) -> str | None:
        h = self._hist()
        return h["undo"][-1][0] if h["undo"] else None

    def redo_label(self) -> str | None:
        h = self._hist()
        return h["redo"][-1][0] if h["redo"] else None

    def clear_history(self) -> None:
        h = self._hist()
        h["undo"].clear()
        h["redo"].clear()

    def _swap(self, src_key: str, dst_key: str) -> str | None:
        h = self._hist()
        if not h[src_key]:
            return None
        label, text = h[src_key].pop()
        h[dst_key].append((label, self._text()))
        keep_active = self._shared()["active_set"]
        try:
            data = json.loads(text) if text.strip() else {}
        except ValueError:
            data = {}
        if isinstance(data, dict) and keep_active and any(isinstance(x, dict) and x.get("name") == keep_active for x in data.get("sets", [])):
            data["active_set"] = keep_active              # annuler ne change pas le set affiche (sauf s'il n'existait pas encore)
        self._memory.write(self.path, json.dumps(data, indent=2, ensure_ascii=False))
        return label

    def undo(self) -> str | None:
        """Annule la derniere modification (scenes, sets, entrees, reglages du VJ) ; rend son etiquette, None s'il n'y a rien."""
        return self._swap("undo", "redo")

    def redo(self) -> str | None:
        return self._swap("redo", "undo")

    @staticmethod
    def _find(items: list[dict], name: str) -> int | None:
        low = name.strip().lower()
        for i, x in enumerate(items):
            if x["name"].lower() == low:
                return i
        return None

    @staticmethod
    def _active(data: dict) -> dict:
        return next(x for x in data["sets"] if x["name"] == data["active_set"])

    # ---- bibliotheque de scenes
    def list(self) -> list[dict]:
        return _copy(self._shared()["scenes"])

    def names(self) -> list[str]:
        return [x["name"] for x in self._shared()["scenes"]]

    def index_of(self, name: str) -> int | None:
        return self._find(self._shared()["scenes"], name)

    def get(self, name: str) -> dict | None:
        items = self._shared()["scenes"]
        i = self._find(items, name)
        return _copy(items[i]) if i is not None else None

    def put(self, scene: dict, add_to_set: bool = True) -> bool:
        """Ajoute la scene a la bibliotheque (et, si elle est nouvelle, a la fin du set actif), ou remplace celle du meme nom :
        elle change alors dans tous les sets qui l'utilisent. Pas de limite de nombre : toujours True."""
        data = self._load()
        i = self._find(data["scenes"], scene["name"])
        if i is not None:
            data["scenes"][i] = scene
        else:
            data["scenes"].append(scene)
            if add_to_set:
                self._active(data)["entries"].append(self._entry({}, scene["name"]))
        self._save(data)
        return True

    def delete(self, name: str) -> dict | None:
        """Retire la scene de la bibliotheque **et de tous les sets**."""
        data = self._load()
        i = self._find(data["scenes"], name)
        if i is None:
            return None
        gone = data["scenes"].pop(i)
        for st in data["sets"]:
            st["entries"] = [e for e in st["entries"] if e["scene"].lower() != gone["name"].lower()]
        self._save(data)
        return gone

    # ---- sets
    def set_names(self) -> list[str]:
        return [x["name"] for x in self._shared()["sets"]]

    def get_set(self, name: str) -> dict | None:
        items = self._shared()["sets"]
        i = self._find(items, name)
        return _copy(items[i]) if i is not None else None

    def active_set_name(self) -> str:
        return self._shared()["active_set"]

    def set_active(self, name: str) -> bool:
        data = self._load()
        i = self._find(data["sets"], name)
        if i is None:
            return False
        data["active_set"] = data["sets"][i]["name"]
        self._save(data, track=False)                  # changer de set n'est pas une modification a annuler
        return True

    def new_set(self, name: str, copy_of: str | None = None) -> bool:
        """Cree un set vide (ou copie de `copy_of`). False si le nom est pris (sans tenir compte de la casse) ou vide."""
        name = name.strip()[:MAX_NAME]
        data = self._load()
        if not name or self._find(data["sets"], name) is not None:
            return False
        source = data["sets"][self._find(data["sets"], copy_of)] if copy_of and self._find(data["sets"], copy_of) is not None else None
        data["sets"].append({"name": name, "entries": json.loads(json.dumps(source["entries"])) if source else [],
                             "vj": self._clean_vj(source["vj"] if source else None)})
        self._save(data)
        return True

    def rename_set(self, old: str, new: str) -> bool:
        new = new.strip()[:MAX_NAME]
        data = self._load()
        i = self._find(data["sets"], old)
        j = self._find(data["sets"], new) if new else None
        if i is None or not new or (j is not None and j != i):
            return False
        was_active = data["sets"][i]["name"] == data["active_set"]
        data["sets"][i]["name"] = new
        if was_active:
            data["active_set"] = new
        self._save(data)
        return True

    def delete_set(self, name: str) -> bool:
        """Supprime un set (jamais les scenes, qui restent dans la bibliotheque). Refuse de supprimer le dernier."""
        data = self._load()
        i = self._find(data["sets"], name)
        if i is None or len(data["sets"]) <= 1:
            return False
        gone = data["sets"].pop(i)
        if gone["name"] == data["active_set"]:
            data["active_set"] = data["sets"][0]["name"]
        self._save(data)
        return True

    # ---- entrees du set actif : (scene, media) dans l'ordre de passage
    HEAVY = ("overlay", "fond", "live_overrides")          # les reglages d'une scene : inutiles pour afficher une liste

    def rows(self, light: bool = False) -> list[dict]:
        """Entrees du set actif : `{"index", "name", "scene", "media"}`. Le rang donne la touche F1..F9 (`KEYS` premieres).
        `light` : les scenes sans leurs reglages (`HEAVY`), pour les listes et les compteurs."""
        entry = self._memory.entry(self.path)
        data = entry[2]
        lib = {x["name"].lower(): x for x in data["scenes"]}
        return [{"index": i, "name": e["scene"], "scene": self._light(lib[e["scene"].lower()]) if light else self._memory.private(entry, lib[e["scene"].lower()]), "media": _copy(e["media"]),
                 "a2w": _copy(e["a2w"]), "bg_video": e.get("bg_video"), "seconds": e["seconds"], "skip": e["skip"]} for i, e in enumerate(self._active(data)["entries"])]

    def _light(self, scene: dict) -> dict:
        return _copy({k: v for k, v in scene.items() if k not in self.HEAVY})

    def stamp(self) -> int:
        """Empreinte de tout ce que contiennent les entrees du set actif et leurs scenes : la meme = rien n'a change (session en cours seulement)."""
        entry = self._memory.entry(self.path)
        data = entry[2]
        lib = {x["name"].lower(): x for x in data["scenes"]}
        entries = self._active(data)["entries"]
        return hash((marshal.dumps(entries, 2), tuple(self._memory.blob(entry, lib[e["scene"].lower()]) for e in entries)))

    def row_names(self) -> list[str]:
        return [e["scene"] for e in self._active(self._shared())["entries"]]

    def add_entry(self, scene_name: str, media: dict | None = None, at: int | None = None) -> bool:
        """Ajoute une entree au set actif : a la fin, ou au rang `at` (glisser-deposer depuis la bibliotheque)."""
        data = self._load()
        i = self._find(data["scenes"], scene_name)
        if i is None:
            return False
        entries = self._active(data)["entries"]
        entry = self._entry({"media": media}, data["scenes"][i]["name"])
        if at is None or at >= len(entries):
            entries.append(entry)
        else:
            entries.insert(max(int(at), 0), entry)
        self._save(data)
        return True

    # ---- operations sur plusieurs entrees du set actif (selection multiple)
    def _valid_indexes(self, entries: list, indexes) -> list[int]:
        return sorted({int(i) for i in indexes if isinstance(i, int) and 0 <= i < len(entries)})

    def remove_entries(self, indexes) -> int:
        """Retire plusieurs entrees du set actif (les scenes restent dans la bibliotheque) ; rend combien."""
        data = self._load()
        entries = self._active(data)["entries"]
        idx = self._valid_indexes(entries, indexes)
        for i in reversed(idx):
            entries.pop(i)
        if idx:
            self._save(data)
        return len(idx)

    def set_entries_vj(self, indexes, seconds="keep", skip=None) -> int:
        """`set_entry_vj` pour plusieurs entrees a la fois (duree propre 5..300 ou None = celle du set, participation au VJ)."""
        data = self._load()
        entries = self._active(data)["entries"]
        idx = self._valid_indexes(entries, indexes)
        for i in idx:
            if seconds != "keep":
                entries[i]["seconds"] = seconds
            if skip is not None:
                entries[i]["skip"] = bool(skip)
            entries[i] = self._entry(entries[i], entries[i]["scene"])
        if idx:
            self._save(data)
        return len(idx)

    def duplicate_entries(self, indexes) -> int:
        """Copie chaque entree choisie juste apres elle (meme scene de la bibliotheque, memes medias, duree et participation au VJ)."""
        data = self._load()
        entries = self._active(data)["entries"]
        idx = self._valid_indexes(entries, indexes)
        for i in reversed(idx):
            entries.insert(i + 1, json.loads(json.dumps(entries[i])))
        if idx:
            self._save(data)
        return len(idx)

    def copy_entries_to_set(self, indexes, set_name: str) -> int:
        """Copie des entrees du set actif a la fin d'un autre set (ou du meme) ; rend combien, -1 si le set n'existe pas."""
        data = self._load()
        j = self._find(data["sets"], set_name)
        if j is None:
            return -1
        entries = self._active(data)["entries"]
        idx = self._valid_indexes(entries, indexes)
        data["sets"][j]["entries"].extend(json.loads(json.dumps(entries[i])) for i in idx)
        if idx:
            self._save(data)
        return len(idx)

    def set_star(self, name: str, on: bool) -> bool:
        """Marque (ou non) la scene comme favorite : elle passe en tete de la bibliotheque. False si elle n'existe pas."""
        data = self._load()
        i = self._find(data["scenes"], name)
        if i is None:
            return False
        if on:
            data["scenes"][i]["star"] = True
        else:
            data["scenes"][i].pop("star", None)
        self._save(data)
        return True

    def set_preview(self, name: str, filename: str | None) -> bool:
        """Associe a la scene le fichier d'apercu `filename` (dans PREVIEW_DIR) ; l'ancien fichier est supprime. Pas un pas d'annulation."""
        data = self._load()
        i = self._find(data["scenes"], name)
        if i is None:
            return False
        old = data["scenes"][i].get("preview")
        if filename:
            data["scenes"][i]["preview"] = filename
        else:
            data["scenes"][i].pop("preview", None)
        self._save(data, track=False)
        if old and old != filename:
            try:
                (PREVIEW_DIR / Path(old).name).unlink()
            except OSError:
                pass
        return True

    # ---- scenes provisoires (tirees par « + » / « +5 » : a trier)
    def temp_names(self) -> list[str]:
        return [x["name"] for x in self._shared()["scenes"] if x.get("temp")]

    def keep_scene(self, name: str, new_name: str | None = None) -> str | None:
        """Garde une scene provisoire (retire le drapeau `temp`), en la renommant si `new_name` est donne. Rend le nom final,
        None si la scene n'existe pas ou si le nouveau nom est vide ou deja pris."""
        data = self._load()
        i = self._find(data["scenes"], name)
        if i is None:
            return None
        final = data["scenes"][i]["name"]
        with self.group("Garder la scene"):
            if new_name is not None and new_name.strip()[:MAX_NAME] != final:
                if not self.rename_scene(final, new_name):
                    return None
                final = new_name.strip()[:MAX_NAME]
            data = self._load()
            i = self._find(data["scenes"], final)
            data["scenes"][i].pop("temp", None)
            self._save(data)
        return final

    def remove_entry(self, index: int) -> bool:
        data = self._load()
        entries = self._active(data)["entries"]
        if not 0 <= index < len(entries):
            return False
        entries.pop(index)
        self._save(data)
        return True

    def move_entry(self, index: int, delta: int) -> int | None:
        """Deplace l'entree de `delta` rangs ; renvoie son nouveau rang (None si impossible)."""
        data = self._load()
        entries = self._active(data)["entries"]
        j = index + delta
        if not (0 <= index < len(entries) and 0 <= j < len(entries)):
            return None
        entries.insert(j, entries.pop(index))
        self._save(data)
        return j

    def set_entry_media(self, index: int, media: dict | None) -> bool:
        data = self._load()
        entries = self._active(data)["entries"]
        if not 0 <= index < len(entries):
            return False
        entries[index]["media"] = media or None
        self._save(data)
        return True

    def set_entry_a2w(self, index: int, key: str, path: str | None) -> bool:
        """Pose (ou retire, `path` None) la video d'audio2wave `key` (`video` ou `video2`) de l'entree."""
        data = self._load()
        entries = self._active(data)["entries"]
        if key not in A2W_MEDIA_KEYS or not 0 <= index < len(entries):
            return False
        a2w = dict(entries[index]["a2w"] or {})
        if path:
            a2w[key] = str(path)
        else:
            a2w.pop(key, None)
        entries[index]["a2w"] = a2w or None
        self._save(data)
        return True

    def set_entry_bg_video(self, index: int, path: str | None) -> bool:
        """Pose (ou retire, `path` None) la video de fond propre a l'entree : a l'application elle remplace le fond de la scene."""
        data = self._load()
        entries = self._active(data)["entries"]
        if not 0 <= index < len(entries):
            return False
        entries[index]["bg_video"] = str(path) if path else None
        entries[index] = self._entry(entries[index], entries[index]["scene"])
        self._save(data)
        return True

    def set_entry_vj(self, index: int, seconds="keep", skip=None) -> bool:
        """Reglages VJ d'une entree : `seconds` (None = duree du set, sinon 5..300), `skip` (True = jamais jouee par le VJ)."""
        data = self._load()
        entries = self._active(data)["entries"]
        if not 0 <= index < len(entries):
            return False
        if seconds != "keep":
            entries[index]["seconds"] = seconds
        if skip is not None:
            entries[index]["skip"] = bool(skip)
        entries[index] = self._entry(entries[index], entries[index]["scene"])
        self._save(data)
        return True

    def rename_scene(self, old: str, new: str) -> bool:
        """Renomme une scene de la bibliotheque (les entrees de tous les sets suivent). False si le nom est vide ou pris."""
        new = new.strip()[:MAX_NAME]
        data = self._load()
        i = self._find(data["scenes"], old)
        j = self._find(data["scenes"], new) if new else None
        if i is None or not new or (j is not None and j != i):
            return False
        before = data["scenes"][i]["name"]
        data["scenes"][i]["name"] = new
        for st in data["sets"]:
            for e in st["entries"]:
                if e["scene"] == before:
                    e["scene"] = new
        self._save(data)
        return True

    def organize(self) -> tuple[int, int]:
        """Range par type de fond (#241) les scenes SANS dossier (`fond_folder`) ; les dossiers de l'utilisateur ne sont jamais touches. Une scene dont
        le nom range existe deja reste a la racine. Rend (rangees, laissees faute de place). Les sets suivent (`rename_scene`)."""
        moved = kept = 0
        for scene in self.list():
            name = scene["name"]
            if scene_folder(name)[0]:
                continue
            target = auto_name(name, scene)
            if self.rename_scene(name, target):
                moved += 1
            else:
                kept += 1
        return moved, kept

    def rename_preset(self, kind: str, old: str, new: str) -> int:
        """Les scenes qui citent le preset `old` (`kind` : "overlay" ou "fond") citent desormais `new`. Rend le nombre de scenes changees."""
        data = self._load()
        n = 0
        for scene in data["scenes"]:
            cited = scene.get("presets")
            if isinstance(cited, dict) and cited.get(kind) == old:
                cited[kind] = new
                n += 1
        if n:
            self._save(data)
        return n

    # ---- reglages du VJ : propres a chaque set
    def vj(self) -> dict:
        """Reglages du mode VJ du set actif (duree par scene en secondes, ordre), valides, completes par les valeurs par defaut."""
        return _copy(self._active(self._shared())["vj"])

    def set_vj(self, **kw) -> None:
        data = self._load()
        st = self._active(data)
        st["vj"] = self._clean_vj({**st["vj"], **kw})
        self._save(data)

    _memory = FileMemory(lambda raw: SceneBook._clean(raw))
    _texts = TextMemory()


def next_scene_index(count: int, current: int | None, order: str, rng=random) -> int | None:
    """Rang de la scene suivante du VJ : `seq` = la suivante (en boucle, la premiere si aucune n'est active), `random` = une
    autre au hasard (jamais la meme deux fois de suite). None s'il n'y a pas de scene."""
    if count <= 0:
        return None
    if count == 1:
        return 0
    if order == "random":
        pick = rng.randrange(count - 1) if current is not None else rng.randrange(count)
        return pick + 1 if (current is not None and pick >= current) else pick
    return 0 if current is None else (current + 1) % count


def next_entry_index(rows: list[dict], current: int | None, order: str, rng=random) -> int | None:
    """Rang de la prochaine entree que le VJ joue parmi celles qui ne sont pas exclues (`skip`) : memes regles que
    `next_scene_index` (en boucle dans l'ordre ; au hasard sans jamais rejouer la meme deux fois de suite). None si aucune."""
    cands = [i for i, r in enumerate(rows) if not r.get("skip")]
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    if order == "random":
        return rng.choice([i for i in cands if i != current])
    after = [i for i in cands if current is not None and i > current]
    return after[0] if after else cands[0]


def strip_live_overrides(overrides: dict | None) -> dict | None:
    """`overrides` sans les reglages exclus des scenes (voir SCENE_EXCLUDED)."""
    if not isinstance(overrides, dict):
        return overrides
    return {k: v for k, v in overrides.items() if k not in SCENE_EXCLUDED}


FOLDER_SEP = "/"


def scene_folder(name: str) -> tuple[str, str]:
    """`club/neon` -> (`club`, `neon`) ; un nom sans `/` est a la racine (dossier vide). Un seul niveau."""
    folder, sep, leaf = name.partition(FOLDER_SEP)
    return (folder.strip(), leaf.strip()) if sep and folder.strip() and leaf.strip() else ("", name)


FOND_PALETTES = ("duo", "test", "stochastique", "labyrinthe")     # palettes du fond genere qui ont leur dossier (core.params : bg_palette)
# Noms des dossiers automatiques en anglais (#269) : ceux des fonds generes viennent de la table des noms affiches (`core/labels.py`), en minuscules comme
# les autres dossiers (snap, ridge...). La valeur enregistree de la palette (`labyrinthe`, `stochastique`) ne change pas, seul le dossier.
PALETTE_FOLDERS = {"stochastique": ui_name("bg.noise_field").lower(), "labyrinthe": ui_name("bg.coral").lower()}
BACKGROUND_FOLDER = ui_name("ui.background").lower()               # fond genere d'une palette inconnue
OLD_FOLDERS = {**PALETTE_FOLDERS, "fond": BACKGROUND_FOLDER}       # ancien dossier -> nouveau : un fichier d'avant est relu avec les nouveaux (`SceneBook._load`)
LIVE_MODES = ("live", "snap", "ridge", "sphere")                   # modes d'audio2wave (comme gui.py_modes.MODES, copie : core/ n'importe pas la GUI)


def fond_folder(scene: dict) -> str:
    """Dossier automatique d'une scene (#241), d'apres son fond : palette du fond genere (`stochastique`...), `video`, ou mode d'audio2wave
    (`snap`, `ridge`, `sphere`, `live`). Un cas inconnu ne leve rien : `fond` (fond genere d'une palette inconnue) ou `live`."""
    bg = scene.get("bg")
    if bg == "pattern":
        fond = scene.get("fond")
        palette = params_schema.bg_variant(fond) if isinstance(fond, dict) else None      # #460 : « damier » + style -> classic / duo / test, comme avant
        return PALETTE_FOLDERS.get(palette, palette) if palette in FOND_PALETTES else BACKGROUND_FOLDER
    if bg == "video":
        return "video"
    mode = scene.get("mode")
    return mode if mode in LIVE_MODES else "live"


def auto_name(name: str, scene: dict) -> str:
    """`name` rangee dans le dossier de son type de fond (`neon` -> `snap/neon`) ; un nom qui a deja un dossier est rendu tel quel."""
    name = name.strip()
    return name if scene_folder(name)[0] else f"{fond_folder(scene)}{FOLDER_SEP}{name}"


def library_kinds(library: list[dict]) -> list[str]:
    """Types de fond presents dans la bibliotheque (`fond_folder`), tries : les entrees du menu Filtre (#265)."""
    return sorted({fond_folder(x) for x in library})


def _library_keep(x: dict, kind: str, used: set[str]) -> bool:
    """Une scene passe-t-elle le filtre `kind` : `all`, `star`, `in_set` / `not_in_set` (d'apres `used`, noms en minuscules) ou `fond:<type>`.
    Un filtre inconnu laisse tout passer."""
    if kind == "star":
        return bool(x.get("star"))
    if kind == "in_set":
        return x["name"].lower() in used
    if kind == "not_in_set":
        return x["name"].lower() not in used
    if kind.startswith("fond:"):
        return fond_folder(x) == kind[5:]
    return True


def library_tree(library: list[dict], needle: str = "", kind: str = "all", used: set[str] | None = None, order: str = "name") -> dict:
    """Bibliotheque rangee : `starred` (noms des scenes favorites), `folders` (dossier -> noms) et `root` (noms sans dossier) ; avec `needle`, seules
    les scenes dont le nom le contient ; `kind` filtre (voir `_library_keep`, `used` = noms du set actif en minuscules) ; `order` : `name` (sans
    tenir compte de la casse, defaut), `recent` (ordre de la bibliotheque inverse : la derniere enregistree en tete) ou `type` (type de fond puis nom).
    Les dossiers restent tries par nom. `total` = nombre de scenes avant filtre (#265)."""
    low = needle.strip().lower()
    used = used or set()
    shown = [x for x in library if (not low or low in x["name"].lower()) and _library_keep(x, kind, used)]
    if order == "recent":
        shown.reverse()
    elif order == "type":
        shown.sort(key=lambda x: (fond_folder(x), x["name"].lower()))
    else:
        shown.sort(key=lambda x: x["name"].lower())
    folders: dict[str, list[str]] = {}
    root: list[str] = []
    for x in shown:
        folder, _leaf = scene_folder(x["name"])
        (folders.setdefault(folder, []) if folder else root).append(x["name"])
    return {"starred": [x["name"] for x in shown if x.get("star")], "folders": dict(sorted(folders.items(), key=lambda kv: kv[0].lower())),
            "root": root, "total": len(library), "shown": len(shown)}


def clean_presets(presets: dict | None) -> dict:
    """Noms des presets (overlay, fond) affiches au moment de la capture : `{"overlay": nom, "fond": nom}`, sans les vides."""
    if not isinstance(presets, dict):
        return {}
    return {k: str(v) for k, v in presets.items() if k in ("overlay", "fond") and isinstance(v, str) and v.strip()}


def capture_scene(name: str, params: dict, mode: str, live_overrides: dict | None, presets: dict | None = None) -> dict:
    """Instantane de l'etat courant. `live_overrides` : etat du panneau d'audio2wave (fond audio2wave seulement).
    `presets` : noms des presets overlay / fond choisis dans les menus, gardes pour que charger la scene les reaffiche."""
    bg_mode = params.get("bg_mode")
    own = bg_mode in ("pattern", "video")       # fond genere / fond video : ni mode ni etat d'audio2wave
    return {
        "presets": clean_presets(presets),
        "name": name,
        "bg": bg_mode if own else "live",
        "mode": None if own else mode,
        "live_overrides": None if own else strip_live_overrides(live_overrides),
        "fond": prm.capture_background(params) if own else None,
        "overlay": prm.capture_overlay(params),
    }


def scene_values(scene: dict, current: dict) -> dict:
    """Reglages overlay a poser pour la scene : le reglage overlay (jamais le fond) + soit le motif genere, soit
    seulement `bg_mode = live` (le visuel d'audio2wave est regle a part, par son propre preset). Meme forme que
    `params.overlay_preset_values` (`_automation` complet si la scene en a)."""
    values = prm.overlay_preset_values(scene.get("overlay") or {}, current)
    if scene.get("bg") in ("pattern", "video") and isinstance(scene.get("fond"), dict):
        bg = prm.background_preset_values(scene["fond"], current)
        bg_auto = bg.pop("_automation", None)
        values.update(bg)
        if bg_auto is not None:
            merged = auto.merge_automation(values.get("_automation", current.get("_automation")))
            for key in prm.BG_AUTOMATION_KEYS:
                merged[key] = bg_auto[key]
            values["_automation"] = merged
        values["bg_mode"] = scene["bg"]           # "pattern" ou "video"
    else:
        values["bg_mode"] = "live"
    return values


# ---- media d'une entree de set : le logo / texte / video que cette entree pose par-dessus le look de la scene
A2W_MEDIA_KEYS = ("video", "video2")        # medias d'audio2wave (mode Snap, style pencil) : video interieure / exterieure
MEDIA_KEYS = ("logo_source", "logo_path", "logo_video", "logo_key", "text_content", "text_font", "text_color", "text_align")


def capture_media(params: dict) -> dict:
    """Le media affiche en ce moment : les reglages de la source courante seulement (image, texte ou video)."""
    source = params.get("logo_source", "image")
    keys = {"text": ("text_content", "text_font", "text_color", "text_align"),
            "video": ("logo_video", "logo_key")}.get(source, ("logo_path",))
    return {k: params[k] for k in ("logo_source",) + keys if k in params}


def media_values(media: dict | None, current: dict) -> dict:
    """Reglages a poser pour `media` (valides, seulement les cles de MEDIA_KEYS) ; {} si aucun media."""
    if not isinstance(media, dict) or not media:
        return {}
    full = prm.coerce_params({k: v for k, v in media.items() if k in MEDIA_KEYS})
    return {k: full[k] for k in MEDIA_KEYS if k in media}


def media_missing(media: dict | None) -> str | None:
    """Chemin du fichier du media qui n'existe pas (image ou video), sinon None."""
    if not isinstance(media, dict):
        return None
    source = media.get("logo_source", "image")
    path = media.get("logo_video") if source == "video" else media.get("logo_path") if source == "image" else None
    return path if path and not Path(path).exists() else None


def scene_a2w_media(scene: dict) -> dict:
    """Videos d'audio2wave que la scene a capturees elle-meme (dans l'etat de son panneau Snap) : {"video": ..., "video2": ...}."""
    over = scene.get("live_overrides") if isinstance(scene, dict) else None
    if not isinstance(over, dict):
        return {}
    return {k: str(over[k]) for k in A2W_MEDIA_KEYS if isinstance(over.get(k), (str, Path)) and str(over[k]).strip()}


def scene_bg_video(scene: dict) -> str | None:
    """Video de fond que la scene a capturee elle-meme (fond `video`), sinon None."""
    fond = scene.get("fond") if isinstance(scene, dict) and scene.get("bg") == "video" else None
    path = fond.get("bg_video") if isinstance(fond, dict) else None
    return str(path) if path else None


def scene_with_bg_video(scene: dict, path: str) -> dict:
    """Copie de la scene dont le fond est la video `path` (cadrage de la scene s'il existe, sinon `cover`) : ni motif ni etat
    audio2wave. Le meme fichier d'une scene a l'autre ne relance pas le decodage."""
    fond = dict(scene.get("fond") or {}) if scene.get("bg") == "video" else {}
    fond.update(bg_mode="video", bg_video=str(path), bg_video_fit=fond.get("bg_video_fit", "cover"))
    return {**scene, "bg": "video", "mode": None, "live_overrides": None, "fond": fond}


def bg_video_missing(path: str | None) -> str | None:
    """Le chemin absolu de la video de fond s'il n'existe pas (sinon None)."""
    return path if path and Path(path).is_absolute() and not Path(path).exists() else None


def a2w_missing(a2w: dict | None) -> list[str]:
    """Videos d'audio2wave a chemin absolu qui n'existent pas (un chemin relatif est cherche par audio2wave dans son dossier
    d'assets : on ne peut pas le savoir ici)."""
    return [p for p in (a2w or {}).values() if Path(p).is_absolute() and not Path(p).exists()]


def media_label(media: dict | None) -> str:
    if not media:
        return ""
    source = media.get("logo_source", "image")
    if source == "text":
        text = str(media.get("text_content", "")).replace("\n", " / ")
        return "texte \"" + (text if len(text) <= 24 else text[:23] + ".") + "\""
    path = media.get("logo_video") if source == "video" else media.get("logo_path")
    return ("video " if source == "video" else "image ") + (Path(path).name if path else "(aucune)")


# ---- export / import d'un set : un seul fichier autonome (le set + les scenes qu'il utilise ; les medias restent des chemins)
EXPORT_FORMAT = "casual-overlay-set"
EXPORT_VERSION = 1


PRESET_KINDS = ("overlay", "fond")


def clean_export_presets(raw) -> dict:
    """`{"overlay": {nom: reglages}, "fond": {...}}` valide : noms texte sans `_` initial ni `default`, reglages en dict."""
    out: dict = {k: {} for k in PRESET_KINDS}
    if isinstance(raw, dict):
        for kind in PRESET_KINDS:
            block = raw.get(kind)
            for name, values in (block.items() if isinstance(block, dict) else []):
                if isinstance(name, str) and name.strip() and not name.startswith("_") and name != "default" and isinstance(values, dict):
                    out[kind][name] = json.loads(json.dumps(values))
    return out


def export_set(book: SceneBook, set_name: str | None = None, overlay_book=None, background_book=None) -> dict:
    """Le set + les scenes utilisees (+ les presets overlay / fond que ces scenes citent, quand les carnets sont donnes)."""
    data = book._load()
    name = set_name or data["active_set"]
    i = book._find(data["sets"], name)
    if i is None:
        raise ValueError(f"set inconnu: {name}")
    st = data["sets"][i]
    used = []
    for e in st["entries"]:
        if e["scene"] not in used:
            used.append(e["scene"])
    lib = {x["name"]: x for x in data["scenes"]}
    used_scenes = [json.loads(json.dumps(lib[n])) for n in used]
    presets: dict = {k: {} for k in PRESET_KINDS}
    for kind, pbook in (("overlay", overlay_book), ("fond", background_book)):
        if pbook is None:
            continue
        have = pbook.load_user()
        for scene in used_scenes:
            name = clean_presets(scene.get("presets")).get(kind)
            if name and name in have:
                presets[kind][name] = json.loads(json.dumps(have[name]))
    out = {"format": EXPORT_FORMAT, "version": EXPORT_VERSION,
           "set": {"name": st["name"], "vj": st["vj"], "entries": json.loads(json.dumps(st["entries"]))},
           "scenes": used_scenes}
    if any(presets.values()):
        out["presets"] = presets
    return out


def parse_import(raw) -> dict:
    """Valide le contenu d'un fichier de set (texte JSON ou dict). Leve ValueError avec un message clair, sans rien modifier."""
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ValueError("ce fichier n'est pas un set (JSON illisible)") from None
    if not isinstance(raw, dict) or raw.get("format") != EXPORT_FORMAT:
        raise ValueError("ce fichier n'est pas un set de casual-overlay")
    version = raw.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("version du set illisible")
    if version > EXPORT_VERSION:
        raise ValueError(f"set d'une version plus recente (v{version}) : mets casual-overlay a jour pour l'ouvrir")
    st = raw.get("set")
    if not isinstance(st, dict) or not isinstance(st.get("name"), str) or not st["name"].strip():
        raise ValueError("set sans nom")
    scenes_in = raw.get("scenes")
    lib = [x for x in scenes_in if isinstance(x, dict) and isinstance(x.get("name"), str) and x["name"].strip()] \
        if isinstance(scenes_in, list) else []
    known = {x["name"].lower() for x in lib}
    entries = []
    for e in st.get("entries") if isinstance(st.get("entries"), list) else []:
        if isinstance(e, dict) and isinstance(e.get("scene"), str) and e["scene"].lower() in known:
            entries.append(SceneBook._entry(e, e["scene"]))
    return {"set": {"name": st["name"].strip()[:MAX_NAME], "entries": entries, "vj": SceneBook._clean_vj(st.get("vj"))},
            "scenes": lib, "presets": clean_export_presets(raw.get("presets"))}


def _same(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def unique_name(name: str, taken: list[str]) -> str:
    """`name`, ou `name (2)`, `name (3)`... jamais un nom de `taken` (casse ignoree), dans la limite de MAX_NAME."""
    low = {x.lower() for x in taken}
    if name.lower() not in low:
        return name
    n = 2
    while True:
        suffix = f" ({n})"
        cand = name[:max(MAX_NAME - len(suffix), 1)] + suffix
        if cand.lower() not in low:
            return cand
        n += 1


def import_conflicts(book: SceneBook, parsed: dict) -> dict:
    """Ce qui est deja pris : `set` (le nom du set existe) et `scenes` (noms de scenes qui existent avec un autre contenu ;
    une scene strictement identique n'est pas un conflit, on la reutilise)."""
    data = book._load()
    clash = []
    for scene in parsed["scenes"]:
        i = book._find(data["scenes"], scene["name"])
        if i is not None and not _same(data["scenes"][i], scene):
            clash.append(scene["name"])
    return {"set": book._find(data["sets"], parsed["set"]["name"]) is not None, "scenes": clash}


def import_set(book: SceneBook, parsed: dict, set_mode: str = "rename", scene_mode: str = "rename",
               overlay_book=None, background_book=None) -> dict:
    """Ajoute le set importe. `set_mode` / `scene_mode` : "rename" (le nouveau prend un autre nom : `nom (2)`) ou "replace"
    (ecrase l'existant). Une scene identique a celle de la bibliotheque est reutilisee. Ecriture en une seule fois.
    Les presets du fichier sont ajoutes aux carnets donnes quand leur nom est libre ; un nom deja pris (contenu different) garde le
    preset de la machine (`presets_kept`), un contenu identique est ignore. Les scenes portent leurs reglages : elles marchent dans tous les cas.
    Renvoie {"set", "renamed": {ancien: nouveau}, "replaced": [scenes], "added": [scenes], "missing": [fichiers de medias],
    "presets_added": ["overlay:nom"], "presets_kept": ["fond:nom"]}."""
    data = book._load()
    renamed, replaced, added = {}, [], []
    set_renamed = None
    mapping = {}
    for scene in parsed["scenes"]:
        scene = json.loads(json.dumps(scene))
        i = book._find(data["scenes"], scene["name"])
        if i is None:
            data["scenes"].append(scene)
            added.append(scene["name"])
            mapping[scene["name"].lower()] = scene["name"]
        elif _same(data["scenes"][i], scene):
            mapping[scene["name"].lower()] = data["scenes"][i]["name"]
        elif scene_mode == "replace":
            scene["name"] = data["scenes"][i]["name"]
            data["scenes"][i] = scene
            replaced.append(scene["name"])
            mapping[scene["name"].lower()] = scene["name"]
        else:
            orig = scene["name"]
            new = unique_name(orig, [x["name"] for x in data["scenes"]])
            renamed[orig] = new
            scene["name"] = new
            data["scenes"].append(scene)
            added.append(new)
            mapping[orig.lower()] = new
    entries = []
    for e in parsed["set"]["entries"]:
        target = mapping.get(e["scene"].lower())
        if target is not None:
            entries.append({**e, "scene": target})
    st = {"name": parsed["set"]["name"], "entries": entries, "vj": parsed["set"]["vj"]}
    j = book._find(data["sets"], st["name"])
    if j is not None and set_mode == "replace":
        st["name"] = data["sets"][j]["name"]
        data["sets"][j] = st
    elif j is not None:
        new = unique_name(st["name"], [x["name"] for x in data["sets"]])
        set_renamed = (st["name"], new)
        st["name"] = new
        data["sets"].append(st)
    else:
        data["sets"].append(st)
    book._save(data)
    presets_added, presets_kept = [], []
    for kind, pbook in (("overlay", overlay_book), ("fond", background_book)):
        if pbook is None:
            continue
        mine = pbook.load_user()
        for name, values in (parsed.get("presets") or {}).get(kind, {}).items():
            if name not in mine:
                pbook.save(name, values)
                presets_added.append(f"{kind}:{name}")
            elif not _same(mine[name], values):
                presets_kept.append(f"{kind}:{name}")
    missing = sorted({m for e in entries for m in [media_missing(e["media"]), *a2w_missing(e.get("a2w")), bg_video_missing(e.get("bg_video"))] if m})
    return {"set": st["name"], "set_renamed": set_renamed, "renamed": renamed, "replaced": replaced, "added": added,
            "missing": missing, "presets_added": presets_added, "presets_kept": presets_kept}
