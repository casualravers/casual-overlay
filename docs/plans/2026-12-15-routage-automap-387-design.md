# Auto map du routage (#387) et fonte acide abrupte (#388) : design

Refs #387, #388. Une seule PR (spec + code), validation de la spec dans le chat.

## 1. Auto map aleatoire (#387)

### But
Un bouton **Auto map** dans l'onglet Routage tire, pour chaque ligne de la table (`rt_<id>`), une source de reactivite **au hasard pondere** : chaque clic donne une carte differente, avec plus de chances qu'elle soit interessante a voir. Outil de decouverte, pas de reglage fin.

### Decisions (deja validees par l'utilisateur)
- Hasard **pondere** : chaque ligne a des sources « naturelles » qui sortent plus souvent ; les autres restent possibles.
- **Minimum de reactivite, faible** : plancher bas (quelques lignes actives, pas toutes sur la meme source), pas de carte morte.
- Les scenes et le Full Randomizer gardent la table qu'ils portent : l'Auto map ne change que la table courante.

### Ce que je propose (a valider)
1. **Pas de protection des lignes reglees a la main.** L'idee initiale (« garder mes choix ») empeche un second clic de rien changer : apres un premier tirage plus aucune ligne n'est au defaut, donc tout serait « protege ». A la place : **Undo** (retour a la table d'avant, jusqu'a 10 tirages en arriere) et la graine pour retrouver une carte.
2. **Lignes du halo exclues** (`lg_holo_*`, defaut « Rien », #259) : elles restent comme elles sont. Les autres lignes `fx` / `vec` sont tirees ; les lignes `info` (strobe, foudre, noise) n'ont aucun reglage.
3. **Le dosage (`rg_<id>`) n'est pas touche** : l'Auto map ne change que la source.
4. **Sources tirables** : niveaux (`tout`, `basses`, `mediums`, `aigus`), bandes (`sub`, `corps`, `presence`, `air`), rythme (`kick`, `frappes`, `snare`, `elan`), grilles (`pouls`... `phrase32`, `fin8`...). Ni `herite` (ce serait « ne rien changer »), ni `auto` (le moteur choisit lui-meme), ni `rien` (la reactivite minimale s'obtient autrement, voir 5).
5. **Plancher** : au moins `AUTOMAP_MIN_SOURCES = 3` sources differentes sur l'ensemble des lignes tirees. Comme `rien` n'est pas tire, toutes les lignes reagissent ; le plancher ne sert donc qu'a eviter « tout sur la meme source ». Si un tirage ne le respecte pas, on re-tire avec la graine suivante (jusqu'a 8 fois), sinon on force une ligne sur une source absente. *(Le « minimum faible » de l'utilisateur est donc un plancher de diversite ; dis-moi si tu preferes laisser quelques lignes a « Rien » : ajouter `rien` a faible poids, plancher de lignes actives.)*

### Poids
Table `AUTOMAP_WEIGHTS` dans `core/routing.py`, par **profil de lecture** de la ligne (`READS` : composante basses 0, aigus 1, kick 2) :

| Profil | Lignes | Sources lourdes (poids) | Sources legeres |
|---|---|---|---|
| basses (0) | wobble, scroll, glow, halo, melt, cells, breath | basses 5, tout 3, sub 3, corps 2 | kick 1, mediums 1, elan 1 |
| aigus (1) | sparkle, jitter | aigus 5, frappes 3, presence 2, air 2 | mediums 1, tout 1 |
| kick (2) | glitch, chroma, flash, pulse | kick 5, frappes 3, snare 2, elan 2 | basses 1, tout 1 |
| instant (aucune composante lue) | ripple | kick 4, frappes 3, snare 3, pouls 2, mesure 2 | fin8 1 |
| global | hue | tout 4, basses 2, mediums 2, aigus 2 | — |

Les poids ne sont pas des reglages utilisateur : ils s'ajustent a l'oeil sur de la vraie musique. Une source absente d'un profil a un poids de base `AUTOMAP_BASE_WEIGHT = 0.3` (possible, rare).

### Cote `core/` (pur, TDD)
```python
AUTOMAP_UNDO_MAX = 10
def automap_lines() -> tuple[Route, ...]            # lignes tirees : routables, hors halo
def automap(seed: int) -> dict[str, str]            # {rt_<id>: source} ; meme graine = meme carte
```
`automap` utilise `random.Random(seed)`, tire chaque ligne selon son profil, applique le plancher de diversite. Aucun import hors stdlib.

### Cote GUI (`gui/gui_routing.py`)
- Une rangee en haut de l'onglet, sous le texte d'introduction : `[Auto map]  [Undo]  Seed [______]  « 14 lignes tirees »`.
- **Auto map** : graine = champ Seed s'il est rempli (entier), sinon une graine neuve ; ecrit les `rt_<id>` par `src.set(...)` (donc pastilles, scenes, presets suivent) ; empile la table d'avant ; remplit le champ Seed et le message.
- **Undo** : depile et restaure ; grise quand la pile est vide.
- Largeurs fixes (message de largeur fixe : rien ne bouge). Noms anglais dans `core/labels.py` : `route.automap` « Auto map », `route.undo` « Undo », `route.seed` « Seed », voyant « N lines drawn » (anglais technique).
- Les pastilles de source des autres onglets suivent d'elles-memes (memes variables Tk).

### Tests
- Pur : chaque ligne recoit une source de ses sources tirables ; meme graine = meme carte, deux graines = cartes differentes ; sur 2000 graines les sources lourdes de chaque profil sortent nettement plus souvent que les legeres ; plancher de 3 sources respecte ; halo et lignes `info` absents du resultat.
- GUI : le bouton ecrit les `rt_<id>`, la graine rejouee redonne la meme carte, Undo restaure l'etat d'avant (et se grise a vide), aucun widget ne deborde.

## 2. Fonte acide abrupte au debut et a la fin du pattern (#388)

Bug, pas de spec : suivre `systematic-debugging`. Cause a trouver avant toute correction (le terme `melt_*` de `logo_at()` passe-t-il de 0 a sa valeur sans rampe ? le motif est-il coupe net a la boucle ?), puis rampe douce (smoothstep) en entree et en sortie, test de continuite (pas de saut entre deux images autour du debut et de la fin, milieu du motif inchange).

**Coordination** : la PR #386 (« Fonte acide : styles Wax, Glitch et Ash », #381) touche la meme fonction. Verifier a l'ouverture si elle est fusionnee ; sinon ecrire le correctif sur la base de `main` et rebaser apres elle.

## Ordre
1. Spec validee dans le chat. 2. Auto map (core TDD, puis GUI). 3. #388. 4. Fiche `docs/fonctions/gui.md` (routage) + `logo.md` (fonte). 5. `check_gl.py` complet, relecture, PR sur demande.
