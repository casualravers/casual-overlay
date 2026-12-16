# Curseurs : longueur, clic sur l'afficheur, teinte, sans contour ; alignement des pages (#409)

Spec de l'issue #409, suite de #403 (curseurs fader). Une seule PR, deux parties : **A** le widget `FaderScale`, **B** le balayage
d'alignement des pages Fond et Overlay. A passe en premier (il change la mise en page), B se mesure apres.

## Decisions deja prises (chat)

- Les curseurs s'allongent pour **remplir la largeur libre de la colonne** (min 120 px, plafond 260 px).
- Le bouton « ∿ » disparait ; le « ~ » est deja masque depuis #403.
- **Un clic sur le rectangle de la valeur ouvre l'editeur de courbe. Un double-clic desactive l'automation.**
- Plus de contour de couleur a la selection du curseur.
- Teinte legere de la couleur de zone sur la partie gauche de la zone de glissement (variante a choisir : voir plus bas).

## A. Le widget (`gui/faderscale.py`, `core/faderscale.py`, `gui/theme.py`, `gui/gl_gui.py`)

### A.1 Longueur extensible

- `length` devient la **longueur minimale** (120 par defaut). `core/faderscale.py` gagne `stretch_length(avail, lo=MIN_LEN, hi=MAX_LEN)` :
  `avail` = largeur allouee a la plaque + espace + afficheur ; rend la longueur de la plaque, bornee a `[lo, hi]` (120 / 260).
- `FaderScale` ecoute `<Configure>` : si la largeur allouee change d'au moins 2 px, il recalcule `_length`, supprime ses items et rappelle
  `_build()` puis `_paint_all()` (une seule fois, via `after_idle`). L'afficheur garde sa largeur fixe a droite.
- **La largeur DEMANDEE du canevas ne change jamais** (on ne reconfigure pas `width`) : un curseur qui s'allonge ne fait pas grandir sa
  colonne ni la fenetre. La largeur en plus vient de la colonne, pas du curseur.
- `add_slider` : le conteneur passe a `sticky="ew"` et la colonne de controles de la zone prend `weight=1` (seulement quand la zone ne
  contient que des curseurs dans cette colonne ; les rangees de listes, de cases et de boutons restent `sticky="w"`).
  Le conteneur de l'automation (colonne 2), maintenant vide, est retire de la grille (`grid_remove`) : sa largeur revient aux curseurs.
- Les curseurs de `faders_for_panels()` (audio2wave) gardent leur longueur actuelle : `stretch=False` (leur colonne a ses propres regles).

### A.2 Plus de bouton « ∿ »

- `add_auto` (`gl_gui.py`) ne montre plus rien a cote du curseur : le conteneur est retire de la grille, les widgets (case, bouton)
  restent crees (le modele `AutomationManager` est inchange, rien ne bouge dans `sources/audio2wave/`).
- `FaderScale.bind_auto(var, toggle, edit=None)` : `edit()` ouvre l'editeur (`automation.open_editor(key)`), `toggle()` bascule la meme
  variable que la case masquee. Un reglage sans automation n'appelle pas `bind_auto` : son afficheur n'a aucune action.

### A.3 Rectangle de la valeur : clic et double-clic

- Zone cliquable = **tout le rectangle** de l'afficheur (le cadre, pas seulement le verre ni le voyant), du bord gauche du cadre au bord
  droit du canevas. Le curseur de la souris y est une **main** (`hand2`) tant que le reglage est automatable et actif (`state != disabled`) ;
  ailleurs, la fleche habituelle. Le voyant n'est plus cliquable a part : c'est un simple indicateur (allume = automation active).
- **Un clic** ouvre l'editeur de courbe, avec un delai de **250 ms** (`DOUBLE_MS`) : le delai laisse passer un second clic. Un double-clic
  annule l'ouverture en attente. C'est le prix de ne pas ouvrir une fenetre qu'on referme aussitot.
- **Un double-clic desactive l'automation** (si elle est active : `toggle()` ; si elle est deja coupee, il ne fait rien). Il ne remet pas
  le defaut du curseur (ce double-clic-la reste sur la plaque, inchange).
- **Activer** une automation se fait dans l'editeur de courbe (la case « Active » de son en-tete existe deja). Cette spec ne la deplace pas.
- Info-bulle du rectangle (anglais technique, `core/labels.py`) : « Click: curve editor · Double-click: automation off ».
- Dans le mode scene et les panneaux d'audio2wave (pas de `bind_auto`) : aucun changement.

### A.4 Sans contour de selection

- `ids["focus"]` et `_focused` ne dessinent plus rien. Le curseur garde `takefocus`, le focus au clic et tout le clavier (fleches, Page,
  Debut / Fin, molette) : seule l'indication visuelle disparait. Le survol du capuchon (teinte plus claire) reste.

### A.5 Teinte de la partie reglee

- Pas d'alpha dans un `Canvas` : `core/faderscale.py` gagne `blend(accent, base, ratio)` (couleurs `#rrggbb`, rend un `#rrggbb`).
  On precalcule la teinte une fois par couleur de zone ; elle suit `skin.accent_for` (fond / logo) et se grise avec le curseur
  (`T.FAINT`, ratio divise par deux).
- Variante a choisir (maquette fournie) :
  - **A · rainure teintee** : la rainure se remplit du debut au capuchon (30 % de l'accent), la plaque ne change pas ;
  - **B · plaque teintee** : la plaque, a gauche du capuchon, prend 14 % de l'accent, la rainure reste noire ;
  - **C · plaque + rainure** : plaque a 10 %, rainure a 45 %.
- Deux items de plus par curseur (`tint_plate`, `tint_slot`), mis a jour par `_paint_value` avec le capuchon : pas de cout notable
  (le budget de `check_faderscale_gui` : 120 curseurs, un tour de valeurs sous 25 ms, reste la limite).

## B. Alignement des pages Fond et Overlay

Faite apres A (la longueur variable change les abscisses).

1. **Releve** : un test `check_alignement` (groupe `gui`) ouvre chaque onglet des parties Fond (colonne LIVE, fond genere) et Overlay
   (Fond, Effets, Logo, Analyse...) et mesure, par page : abscisse des libelles, du bord gauche des curseurs, du bord droit des
   afficheurs, largeur des elements de meme classe (boutons, listes) et marges des groupes. Il liste chaque ecart **au-dela de 2 px**
   (valeur a confirmer) et rend un rapport avant / apres.
2. **Planche** de captures avant / apres par page (`tools/planche.py`) pour valider a l'oeil.
3. **Corrections** page par page, un commit par page, chacune avec son test d'alignement. Rien ne change au contenu ni aux reglages.
4. Les tests existants (`reglages VJ (#250)`, « la partie LIVE garde une largeur constante ») et la regle « les boutons ne bougent pas »
   doivent passer apres chaque commit.

## Tests

- **Pur** (`check_faderscale_pure`) : `stretch_length` (bornes, valeur entre les deux, `avail` trop petit), `blend` (0, 1, 0,5, valeurs
  invalides refusees).
- **GUI** (`check_faderscale_gui`) :
  - le curseur s'etire de 120 a 260 quand sa colonne s'elargit, mais sa largeur demandee et celle de la fenetre ne bougent pas ;
  - plus aucun bouton « ∿ » ni case « ~ » visible a cote d'un curseur automatable ;
  - le curseur de la souris est `hand2` sur tout le rectangle de la valeur (pas sur la plaque) ; il ne l'est pas grise ;
  - un clic ouvre l'editeur apres le delai (faux `open_editor`) ; un double-clic ne l'ouvre pas et coupe l'automation ;
  - aucun item de focus n'est colore apres `focus_set` ; le clavier fonctionne toujours ;
  - la teinte suit la zone (fond / logo) et le grisage.
- **Alignement** (`check_alignement`) : zero ecart au-dela de la tolerance sur chaque page apres les corrections.

## Non verifie automatiquement

Le rendu reel (teinte, main, absence de contour, delai du clic), le glisser a la vraie souris et les panneaux d'audio2wave avec un micro.

## Risques

- Le delai de 250 ms avant l'ouverture de l'editeur se sent ; si c'est gênant, on ouvre au clic et le double-clic ferme + coupe
  (a trancher a l'usage, pas dans cette PR).
- `<Configure>` sur ~100 curseurs : le recalcul se fait une fois par changement de largeur (pas a chaque pixel) ; mesure dans le test.
- La colonne de controles en `weight=1` peut etirer d'autres elements de la zone : chaque zone est verifiee dans la partie B.
