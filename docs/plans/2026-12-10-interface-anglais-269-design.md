# Interface en anglais pour les noms techniques (#269)

Statut : a valider par David. Branche `labels-269`, une seule PR (spec + code), `Refs #269`.

## Intention

Un VJ connait wobble, ripple, strobe, trails, lock, panic ; pas « ondulation », « choc », « trainee ». L'interface prend le
vocabulaire du metier. Les termes inventes pour l'appli recoivent un vrai nom.

## Decisions de David (chat)

- **Noms et libelles en anglais** ; **infobulles et messages restent en francais** pour l'instant (traduction complete plus tard).
- **Stochastique devient « Noise field »** (choix de David, apres comparaison avec Cloud, Smoke, Aurora, Stochastic).
- Pas de choix de langue dans les reglages pour cette PR (choix du depot : la table de libelles le rendra facile plus tard).

## Perimetre

Change : ce que l'utilisateur voit comme **nom** (onglets, libelles de curseurs, boutons, menus, titres de sections, noms d'effets
dans les voyants de `core/explain.py`, palette Ctrl+K, telecommande telephone).
Ne change pas : cles de reglages (`holo_wobble`, `sto_*`, `comp_sym`...), scenes / presets sauves (se rechargent a l'identique), doc,
commentaires, fiches, noms de variables, phrases d'aide, infobulles, messages de la barre.

## Glossaire

Repris de l'issue (« Etat des lieux ») : Wobble, Ripple, Chroma, Trails, Warp, Pixelate, Symmetry / Mirror L / Mirror T / Quadrants,
Hue cycle, Audio hue, Breathing, Pulse, Build-up / Drop / Break / Peak, Strobe, Lightning, Dark, Lock, Panic, Routing, Acid melt, Cells,
Logo aura, Master memories, History, Recall, onglets Sound / Look / Recall / Display, Background, Logo, Overlay, Lead, Audio input, Sync,
Scene, Set, Library.

Noms maison (propositions a valider) :

| Aujourd'hui | Nouveau |
|---|---|
| Labyrinthe | Coral |
| Stochastique | **Noise field** (valide) |
| Halo holographique | Holo halo |
| Cerveau | Brain |
| Mode scene | Stage mode |
| Full Randomizer, Doodles | inchanges |
| Planche, Ambiance | a relire dans le code avant de choisir (liste dans la PR) |

## Approches

1. **Table de libelles unique `core/labels.py`** (Python pur, une cle par libelle, valeur anglaise) lue par la GUI, la palette et la
   telecommande. Un seul vocabulaire, un test (« toute cle utilisee existe », « aucun ancien libelle francais dans gui/ »), pret pour
   un futur choix de langue. **Retenue.**
2. Remplacement direct en place : rapide, mais deux vocabulaires possibles (GUI / telecommande) et aucun garde-fou contre les oublis.
   Ecartee.
3. Table + selecteur de langue : plus de travail, hors besoin actuel. Reporte.

## Conception

- `core/labels.py` : `LABELS: dict[str, str]` et `label(key)`. Les cles sont stables (`fx.wobble`, `tab.sound`, `bg.coral`...).
- Les modules `gui/*.py`, `core/explain.py` (`FX_NAMES`), `core/palette.py` et `gui/remote/` remplacent leurs chaines de nom par `label(...)`.
- Les valeurs sauvees qui sont des **noms d'affichage** (ex. nom d'un onglet memorise) : on garde la cle interne, pas le libelle.
- Tests de `check_gl.py` qui cherchent des textes francais (onglets `Son / Look / Rappel / Affichage`...) : mis a jour avec la table.

## Hors perimetre

Traduction des infobulles / messages ; selecteur de langue ; renommage des cles ; doc et commentaires.

## Verification

- `check_gl.py --pur` + `--seulement gui` : onglets et libelles anglais, aucun decalage (largeurs fixes respectees, mots plus larges
  verifies : tests de mise en page).
- Test pur : chaque cle de `LABELS` utilisee, chaque libelle utilise existe, plus d'ancien nom francais de la liste.
- Chargement d'une scene / d'un preset sauve avant le changement : identique.
- Non verifie (a faire a l'oeil) : lisibilite sur le videoprojecteur, largeur reelle de chaque mot anglais.
