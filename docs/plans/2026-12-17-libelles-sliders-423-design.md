# Libelles de curseurs : largeur fixe et valeur blanche (#423)

Spec de l'issue #423, apres les maquettes (planches A, B, C puis D, E, F). **Variante retenue : C** (libelles a largeur fixe, comme un tableau),
avec la **valeur blanche de A** (premiere recommandation).

## Decisions deja prises (chat)

- Les libelles des curseurs restent a gauche du fader, **a largeur fixe**, alignes d'un bloc et d'un onglet a l'autre.
- La valeur de l'afficheur passe de la couleur de zone au **blanc** (`T.FG`) ; grisee = `T.FAINT` comme avant. Le voyant et la rainure gardent la couleur de zone.
- Les libelles gardent leur police et leur couleur actuelles (pas de petit gris : cela masquait l'etat grise).

## Le composant (`gui/skin.py`, `core/labels.py`)

- `core/labels.py` (pur) : `ellipsize(text, max_px, measure)` rend `text` s'il tient dans `max_px`, sinon le texte coupe + `...` (ASCII) de sorte que
  `measure(resultat) <= max_px` ; `max_px` trop petit = `...` ; texte vide = vide ; `measure` est injecte (en GUI : `tkinter.font.Font.measure`).
- `skin.SliderLabel(tk.Label)` : **le seul composant de libelle de curseur**. Largeur fixe `SLIDER_LABEL_CHARS` = **22 caracteres** (`width=`, `anchor="w"`) :
  le plus long libelle actuel (« Renfort fins de cycle ») fait 21, donc rien n'est coupe aujourd'hui ; la largeur ne depend plus du texte.
  - Le texte AFFICHE est ellipse (`core.labels.ellipsize`), mais `cget("text")` rend toujours le texte COMPLET : les grisages (`gui_gates.row_of_label`, `find`) et les tests
    retrouvent une ligne par son libelle, comme avant. `configure(text=...)` met a jour le texte complet et recalcule l'affichage.
  - Coupe : l'info-bulle de la ligne montre le texte complet (suivi de l'info-bulle propre au curseur, s'il y en a une).
- `gl_gui.add_slider` (et donc `param_slider`) cree son libelle avec `skin.SliderLabel` au lieu de `add_label`. Les libelles des autres lignes (listes, couleurs,
  cases) gardent leur largeur naturelle : la colonne prend la plus grande des deux.
- Rien d'autre ne cree un libelle de curseur : `check_gui` le garde (voir tests).

## Valeur blanche (`gui/faderscale.py`)

- `_paint_value` : le texte de l'afficheur est `T.FG` quand le curseur est actif, `T.FAINT` quand il est grise (`col` ne sert plus qu'au capuchon, au repere et au voyant).
  Les curseurs sans `readout` ne changent pas.

## Alignement (#409)

- Une largeur de libelle fixe rend la colonne des controles identique dans toutes les zones de curseurs : l'aligneur (`align_zone_columns`) ne bouge plus ces zones ;
  il reste pour les lignes qui ont d'autres libelles (listes, cases).
- La largeur des colonnes ne grandit qu'a la premiere construction (comme `layout`) : les tests « la partie LIVE garde une largeur constante » et « reglages VJ (#250) »
  doivent passer. Si le libelle de 22 caracteres elargit une colonne, la mesure est notee dans la PR (avant / apres).

## Tests

- **Pur** (`check_labels_pure`, nouveau, dans `PURES`) : `ellipsize` (tient = inchange ; trop long = coupe avec `...` et mesure <= largeur ; un seul caractere de plus que la
  largeur ; largeur nulle ou negative ; vide ; mesure a chasse variable).
- **GUI** (`check_gui`) :
  - tous les libelles de curseurs sont des `SliderLabel` de meme largeur demandee (un seul ensemble de largeurs), au moins 60 ;
  - un libelle plus long que la largeur est coupe a l'affichage, `cget("text")` le rend en entier et l'info-bulle le montre ;
  - les grisages retrouvent toujours leurs lignes (tests existants de `gui_gates`) ;
  - la valeur de l'afficheur est blanche quand le curseur est actif, grise quand il est desactive (`check_faderscale_gui`).
- **Alignement** (`check_gui`, #409) : zero ecart sur chaque onglet et sur la colonne LIVE.

## Hors perimetre

- Les libelles des panneaux d'audio2wave (Live, Ridge, Sphere, Snap) : ils viennent d'audio2wave, pas de `add_slider` (leur longueur de curseur est un ticket a part).
- Les cases a cocher des effets (« Wobble », « Ripple »...) : ce sont des `Checkbutton`, pas des libelles de curseur.

## Non verifie automatiquement

Le rendu reel (largeur de la colonne des libelles, valeur blanche lisible sur les trois couleurs de zone) reste a regarder en vrai.
