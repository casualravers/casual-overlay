# Budget GPU visible en live (#318) : design

## Intention

Voir la charge GPU **en permanence**, pas seulement quand le budget est depasse : vert quand il y a de la marge, orange quand on approche de la limite, rouge quand
c'est depasse. Le but : anticiper une scene trop lourde avant que l'image saccade en soiree.

## Etat actuel

- `PerfGuard` (`engine/render.py`) lisse le temps GPU (`avg`) et connait le budget d'une image (`budget_ms`, 16,7 ms au plus). Il n'alerte qu'apres 2 s
  au-dessus de 90 % du budget (`HIGH`, `HOLD_S`) et leve l'alerte sous 80 % (`LOW`).
- `engine/projection.py` publie deja `s.status["gpu_ms"]` et `["gpu_budget_ms"]` a chaque mesure ; l'alerte rouge passe par `s.status["perf"]`.
- La GUI n'affiche que l'alerte rouge (zone de statut de l'onglet Affichage) ; le panneau cerveau a sa propre jauge, seulement quand il est ouvert.

## Objectifs

- Un voyant GPU toujours visible dans la **barre des scenes** (decision de l'utilisateur).
- Une barre GPU dans le **HUD de la projection** (touche H, decision de l'utilisateur).
- Trois niveaux : vert / orange / rouge, calcules au meme endroit pour les deux affichages.

## Non-objectifs

- Aucune action automatique (ne coupe rien : c'est le role de `core/safety.py` pour la scene suivante).
- Pas de changement du declenchement de l'alerte rouge existante (delai de 2 s, message avec conseil).
- Pas d'historique ni de graphe (le cerveau a deja sa jauge).

## Contraintes

- **Les boutons ne bougent pas** : le voyant a une largeur fixe et un emplacement reserve dans la barre des scenes.
- `core/` reste pur : le calcul du niveau y vit, testable sans materiel.
- Francais sans accents ; le texte du voyant ne doit pas dependre de la langue des chiffres (ex. `GPU 9 / 17 ms`).
- Pas de mesure quand rien n'est projete ou pendant un enregistrement (le budget d'affichage ne s'applique plus, voir `projection.py` : `warning = None`) :
  le voyant est alors neutre (gris, `GPU --`).

## Approches

1. **Niveau calcule dans `core/` + deux affichages qui le lisent** (retenue). Une fonction pure `core/gpu_level.py` : `level(avg_ms, budget_ms) -> "ok" | "warn" | "over"`
   et `ratio`. La projection publie `s.status["gpu_level"]` ; la barre des scenes et le HUD n'ont qu'a l'afficher. Une seule definition des seuils.
2. Chaque affichage calcule ses couleurs : seuils dupliques, risque de desaccord entre le voyant et le HUD. Ecartee.
3. Reutiliser la jauge du cerveau : elle n'existe que panneau ouvert. Ecartee.

## Design

- **Seuils** (proposition de l'utilisateur sur `PerfGuard`, a regler a l'usage) : vert sous 70 % du budget, orange de 70 a 90 %, rouge au-dela de 90 %
  (`PerfGuard.HIGH`). Hysterese de quelques points a la descente pour que la couleur ne clignote pas (meme esprit que `LOW`).
  Le rouge du voyant suit `PerfGuard.active` (donc le delai de 2 s) : le voyant ne devient pas rouge avant l'alerte.
- **Barre des scenes** (`gui/gui_bar.py`, creee a cote du voyant de kick) : etiquette a largeur fixe `GPU 9 / 17 ms` (temps moyen / budget), couleur du texte
  selon le niveau, bulle d'aide qui explique les trois couleurs. Rafraichie par `refresh()` de `gl_gui.py` depuis `s.status`.
- **HUD** (`gl_shaders/post.frag`, bloc `u_hud`) : une barre horizontale de plus a cote des barres de son, longueur = temps GPU / budget (plafonnee), couleur
  vert / orange / rouge selon le niveau. Deux uniforms (`u_gpu_ratio`, `u_gpu_level`) poses dans `Renderer`.
- **Sans mesure** (projection arretee, enregistrement en cours) : voyant gris `GPU --`, barre HUD absente.

## Verifications prevues

- `core/` : tests purs des niveaux (frontieres 70 / 90 %, hysterese, budget nul ou avg nul).
- Voyant : largeur constante quand le texte change (regle des boutons qui ne bougent pas) ; couleurs selon `s.status`.
- HUD : uniforms poses, rendu sans erreur de compilation du shader.
- Non verifie sans materiel : lisibilite des couleurs sur le videoprojecteur reel.

## A la charge du constructeur

Valeurs exactes des seuils et de l'hysterese (points de depart ci-dessus), position et taille de la barre HUD, forme exacte du texte du voyant.
