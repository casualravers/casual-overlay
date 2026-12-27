"""Fichiers JSON gardes en memoire (#264) : relus seulement s'ils ont change. Sert aux scenes, aux memoires de masters (`core/scenes.py`) et aux presets
(`core/params.py`). Stdlib seulement."""
from __future__ import annotations

import json
import marshal
from pathlib import Path


def private_copy(value):
    """Copie privee et complete d'une valeur JSON (dict, liste, texte, nombre) : ~5 fois plus rapide que `copy.deepcopy`."""
    return marshal.loads(marshal.dumps(value))


class FileMemory:
    """Contenu valide des fichiers JSON garde en memoire (#264) : `scenes.json` d'une vraie bibliotheque pese 3 Mo et etait relu a CHAQUE question
    posee au carnet (17 fois par clic de scene, deux fois par seconde par la telecommande). La cle est la date de modification (ns) + la taille : un
    fichier change de l'exterieur est relu. Partagee entre les carnets d'un meme fichier. L'entree est remplacee d'un bloc, jamais modifiee : lisible
    depuis un autre fil. **Ce qui est garde est en lecture seule** : on n'en rend que des copies (`private_copy`)."""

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
