# Editeur de courbe d'automation : gestes, modulation audio, declenchement (#349)

Spec a valider. Chantier en **deux PR** (decision du 2026-12-10) : PR 1 = refonte de l'editeur (gestes, grille, copier-coller, apercu) ;
PR 2 = moteur (modulation audio, geste « On event ») et branchement sur les panneaux d'audio2wave.

## Intention

Depuis #266 (mesures + creneau de fin de phrase), l'editeur de courbe (`gui/gui_curve.py`) empile : duree en secondes ou en mesures,
nombre de mesures, decalage, creneau (phrase + partie haute), bouton « Appliquer », et une courbe dessinee ignoree quand un creneau est
actif. On ne sait plus quel mode est actif ni ce qui est ignore. Direction donnee : **ne pas masquer la complexite, retirer ce qui ne
sert pas et dire a quoi sert chaque reglage**. Le but plus large : faire de cette fenetre l'outil de reference pour une projection
audio reactive (la courbe donne la forme, le son la fait vivre).

## Decisions (reponses de l'utilisateur)

- Usages gardes : courbe en secondes, courbe sur N mesures, coup de fin de phrase. **Le decalage (`offset`) ne sert pas : il disparait de
  l'interface.** Les anciennes donnees qui en contiennent restent lues telles quelles par le moteur (aucune scene ne change), l'editeur
  ne les modifie plus ni ne les ecrit autrement qu'a l'identique.
- Structure : un **choix de geste** en tete ; chaque geste n'affiche que ses reglages, avec une phrase qui dit a quoi il sert.
  Une seule chose est active a la fois : plus de champ « ignore ».
- Nouveautes retenues : modulation audio, declenchement par evenement (**geste a part entiere**), grille de temps avec aimantation,
  copier-coller + bibliotheque de formes, apercu en direct. Ecartes : combiner deux courbes, aleatoire par tour, courbes lissees.
- Modulation audio sur **toutes** les automations (overlay, fond, et panneaux Live / Ridge / Sphere / Snap d'audio2wave).
- Maquette validee dans le chat (quatre gestes, grille de mesures, bloc « Audio mod », ligne « NOW »).

## Les gestes

| Geste (nom affiche) | Ce que ca fait | Reglages affiches | Donnees (`_automation[cle]`) |
|---|---|---|---|
| Free loop | une courbe qui tourne en N secondes, sans lien avec la musique | Cycle (curseur logarithmique actuel) | `unit = "s"`, `period` |
| Bars loop | un tour = N mesures, cale sur le « 1 » de la grille Temps 1, suit le BPM | Loop (1/4 a 32 mesures) | `unit = "bars"`, `bars` |
| Phrase hit | bas pendant la phrase, haut sur sa fin ; aucune courbe | Phrase (4 / 8 / 16 mesures), Hit on (dernier temps, 1 / 2 / 4 dernieres mesures) | `unit = "bars"`, `gate = {phrase, last}` |
| On event (PR 2) | la courbe joue UNE fois quand un evenement arrive | Trigger (Kick / Drop / Build-up / Snare), Length (s), Retrigger | `trigger = {src, length, retrigger}` |

Le geste n'est **pas** une donnee nouvelle : il se deduit de l'entree (`trigger` present -> On event ; `gate` -> Phrase hit ; `unit == "bars"`
-> Bars loop ; sinon Free loop). Une entree ancienne s'ouvre donc sur le bon geste, sans migration. Changer de geste ecrit les champs du
nouveau geste et retire ceux de l'ancien (jamais deux gestes dans une meme entree) ; un clic sur « Phrase hit » reprend la phrase et la
partie haute deja choisies avant, sinon 8 mesures / 2 dernieres.

- **Phrase hit** : plus de bouton « Appliquer » (le choix s'applique), la courbe dessinee est masquee et remplacee par le creneau calcule
  (zone haute coloree). La courbe dessinee n'est pas perdue : elle revient en changeant de geste (`points` n'est jamais efface).
- **On event** : l'enveloppe dessinee part au declenchement et dure `length` secondes ; hors lecture la valeur est celle du dernier point.
  `retrigger` coche : un nouvel evenement relance l'enveloppe meme en cours de lecture, sinon il est ignore tant qu'elle joue.
- Les panneaux d'audio2wave n'ont pas toujours le moteur correspondant (voir « Panneaux d'audio2wave ») : **un geste que le moteur du
  panneau ne sait pas jouer n'est pas propose** (pas d'option affichee puis ignoree).

## Courbe, grille, points

- Nombre de points : 12 (defaut actuel), 24 ou 48 ; en Bars loop la grille propose « 1 point par temps » / « 2 par temps » (plafond 128
  points). L'aimantation place les points sur les temps : le trace de la courbe porte les reperes (temps en trait fin, mesures en trait
  fort, phrase annoncee en Phrase hit, secondes en Free loop / On event).
- `merge_automation` n'accepte aujourd'hui que 12 points : il accepte **n'importe quelle longueur de 2 a 128** (les autres entrees sont
  ecartees comme avant) ; le moteur et l'editeur lisent deja `len(points)`. Changer le nombre de points re-echantillonne la courbe
  (interpolation lineaire), sans la deformer.
- Outils conserves : formes (Sine, Triangle, Square, Saw, Random), Invert, Fill 0-100. Ajoutes : Copy, Paste, Library.

## Copier-coller et bibliotheque

- `core/curvelib.py` (pur) : une entree de bibliotheque = nom + `points` + reglages du geste (`unit`, `bars`, `period`, `gate`, `trigger`, `mod`),
  **sans** `enabled`. Les points sont normalises 0..1 : une forme se colle sur n'importe quel reglage, quelle que soit sa plage.
  Fichier `~/.audio2wave/curve_library.json` (absent ou mal forme = bibliotheque vide, jamais une erreur). Fonctions : `load`, `save(name, entry)`,
  `delete(name)`, `normalize_name` (meme regle que les presets).
- Copy / Paste : presse-papier en memoire (le meme que Library, une entree volatile), jamais ecrit sur disque.
- Paste applique la forme **et** le geste ; il ne coupe ni n'allume l'automation.
- Library : menu (formes de l'utilisateur, plus quelques formes d'origine : « Montee 8 mesures », « Coup fin de 8 », « Pulsation par temps »,
  construites par `curve_points` / `gate`), « Save current... », « Delete ». Suppression avec confirmation.

## Apercu en direct

- Un **curseur de lecture** parcourt la courbe pour tous les gestes (la position vient de l'horloge du moteur : `clock_reader` renvoie
  `(mode, bpm, b)` au lieu de `(mode, bpm)`), et la ligne « NOW » montre la valeur resultante, modulation audio comprise.
- La ligne d'etat de l'horloge est conservee (« Locked on beat 1 (Temps 1 grid) » / « Following BPM » / « Tempo lost »).

## Modulation audio (PR 2)

- Donnee : `mod = {"src": "basses"|"kick"|"mediums"|"aigus"|"frappes"|"tout", "mode": "mul"|"add", "depth": 0..1}` ; absente = aucune
  modulation. Sources : celles de `core/audio_layers.py` (`layer_levels`), reutilisees telles quelles.
- Calcul (fonction pure, `core/automation.py`) : `mul` : `v * (1 - depth + depth * level)` ; `add` : `min(1, v + depth * level)`. `v` est la
  valeur 0..1 de la courbe (ou de l'enveloppe), `level` le niveau 0..1 de la source. Profondeur 0 = aucun effet ; `v` reste borne a 0..1.
- `AutomationEngine.step(params, now, clock=None, levels=None, events=None)` : `levels` = `{source: niveau}`, `events` = `{"kick", "drop",
  "build", "snare": bool}` de l'image courante, fournis par la boucle de rendu (`engine/projection.py`) a partir de ce qu'elle calcule deja
  (bandes, kick, `DropDetector`, frappes). Sans eux (tests, anciens appels) : aucune modulation, aucun declenchement, comportement actuel.
- Le geste Phrase hit n'est pas module (un creneau net reste net) : le bloc « Audio mod » est grise avec une phrase qui le dit.

## Panneaux d'audio2wave (Live / Ridge / Sphere / Snap)

L'editeur est deja le meme partout (`default_open_editor`), mais **la lecture des courbes de ces panneaux se fait dans l'`AutomationManager`
d'audio2wave** (fil Tk, `tick()` toutes les 50 ms), pas dans `core.automation.AutomationEngine`. Pour que les gestes et la modulation y
marchent, la copie interne d'audio2wave gagne un crochet de classe (modification a noter dans `sources/audio2wave/VENDORED.md`, test de
contrat `check_contract.py` mis a jour) :

- `AutomationManager.value_hook(manager, attr, state, now) -> float | None` : si le crochet rend une fraction 0..1, elle remplace le calcul
  par defaut ; `None` = calcul d'origine. casual-overlay le pose avec les fonctions de `core/automation.py` (gestes, modulation,
  declenchement) et lit horloge, niveaux et evenements dans la `Session`.
- **Risque a lever au debut de la PR 2** : Snap a son automation locale (pas un `AutomationManager`). Si son `tick` n'est pas branchable de la
  meme facon, Snap n'aura que Free loop et le dit (aucune option fantome) ; le cas est signale a l'utilisateur avant de poursuivre, pas
  tranche en silence.

## Compatibilite

- Scenes, presets, sets, autosauvegardes : aucun champ existant ne change de sens. Champs nouveaux facultatifs : `mod`, `trigger`, nombre de
  points different de 12. Une entree sans ces champs se comporte exactement comme avant (test : une entree d'avant #266 et une entree #266
  avec `offset` donnent les memes valeurs qu'avant).
- `capture` / `apply` de `CurveManager` (`gui/gui_curve.py`) ecrivent / lisent les champs nouveaux ; `_merge_bars` (ou son voisin) ajoute
  `_merge_mod` et `_merge_trigger` (valeurs invalides ecartees, jamais d'exception).
- Les noms affiches sont en anglais technique, via `core/labels.py` (Free loop, Bars loop, Phrase hit, On event, Cycle, Loop, Phrase, Hit on,
  Trigger, Length, Retrigger, Audio mod, Source, Mode, Depth, Shape, Grid, Points, Copy, Paste, Library). Phrases d'aide en francais sans accents.

## Decoupage

**PR 1 : refonte de l'editeur (GUI + donnees, aucune nouvelle capacite moteur)**
1. `core/automation.py` : `merge_automation` accepte 2..128 points ; fonction pure `resample_points(points, n)` ; `gesture_of(entry)`.
2. `core/curvelib.py` + formes d'origine ; tests purs d'abord (TDD).
3. `gui/gui_curve.py` : selecteur de geste (Free loop, Bars loop, Phrase hit), champs propres a chaque geste, suppression du decalage de
   l'interface et du bouton « Appliquer », grille avec aimantation et nombre de points, Copy / Paste / Library, curseur de lecture et ligne
   « NOW », explication d'une phrase par geste.
4. Documentation (`docs/fonctions/gui.md`, `logo.md`), labels, tests GUI.

**PR 2 : moteur**
1. `core/automation.py` : `apply_mod`, `trigger_value` (enveloppe a l'evenement), `levels` / `events` dans `step` ; tests purs d'abord.
2. `engine/projection.py` : fournit `levels` et `events` ; `core/automation.py` `merge` des champs `mod` et `trigger`.
3. Editeur : geste « On event » et bloc « Audio mod » (affiches seulement quand le moteur du reglage les joue).
4. audio2wave : crochet `value_hook`, `VENDORED.md`, `check_contract.py`, branchement Live / Ridge / Sphere, puis Snap si possible.

## Verifications

- Pur (`check_gl.py --pur`) : `gesture_of` sur chaque forme d'entree (dont anciennes) ; `merge_automation` 2..128 points et rejets ; `resample_points`
  (aller-retour, bornes) ; `curvelib` (nom, ecriture, fichier absent / corrompu) ; PR 2 : `apply_mod` (profondeur 0 et 1, bornes, `add`), `trigger_value`
  (avant / pendant / apres, `retrigger`), `step` sans `levels` identique a avant.
- GUI : chaque geste n'affiche que ses champs (pas de champ du geste voisin) ; une entree ancienne s'ouvre sur le bon geste ; changer de
  geste puis revenir garde ses reglages ; copier-coller entre deux reglages de plages differentes ; le decalage n'apparait plus ; la
  fenetre garde sa taille d'un geste a l'autre (les boutons ne bougent pas, regle du depot).
- Moteur (PR 2) : une automation modulee par `kick` bouge avec les kicks et pas sans ; un declenchement `kick` joue l'enveloppe une fois ;
  verifie sur la projection synthetique (`--synthetic`).
- Non verifie (materiel) : ressenti avec la vraie musique (modulation, declenchement), lisibilite de la grille sur l'ecran du portable.

## Hors perimetre

Combiner deux courbes, aleatoire par tour, courbes lissees (non retenus) ; automation d'autres parametres que les curseurs deja automatables ;
refonte de l'editeur propre a audio2wave quand il n'est pas remplace par le notre.
