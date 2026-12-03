# Titres de section des listes deroulantes (issue #306)

## Objectif

Les titres de section de la liste des symetries (onglet Look : MIROIRS, KALEIDOSCOPES, PAVAGES, PAPIER PEINT) etaient des entrees `state="disabled"`
en majuscules precedees d'un separateur : grisees et collees aux entrees voisines, elles ne ressemblaient pas a des titres. Ils doivent se lire comme des
en-tetes, sans passer pour des entrees eteintes.

Criteres de reussite :
- un titre se distingue d'un coup d'oeil des entrees (fond, graisse, couleur) ;
- il n'est jamais selectionnable ;
- il reste lisible sur la palette (contraste >= 4,5), le survol des vraies entrees aussi ;
- le choix reste en un clic (pas de sous-menus).

Hors sujet : un menu entierement personnalise ; les menus de presets, de routage et de la barre des scenes (ils n'ont pas de titres grises).

## Recensement des textes « etranges » du meme genre

Le menu des symetries est le seul a titres grises. Presets : sous-menus par dossier. Routage et barre des scenes : separateurs sans titre. Les entrees
« (aucun resultat) » et « (aucun autre set) » sont de vraies entrees desactivees et doivent rester grisees.

## Approches

1. **Entree de menu natif stylee** (choisie, validee sur apercu dans le chat) : bandeau `T.BG`, gras, bleu clair `T.SECTION_FG`.
2. Sous-menus en cascade : un clic de plus en plein live, ecartes.
3. Menu entierement personnalise : lourd et fragile pour un seul usage, ecarte.

## Conception

- `gui/theme.py` : `SECTION_FG = "#7fb0ff"` (contraste 7,6 sur `BG`).
- `gui/skin.py` : `section_title(menu, texte)` : regle `disabledforeground` du menu a `SECTION_FG` (option du menu, pas de l'entree) et ajoute l'entree
  `disabled`, en majuscules, `font=T.FONT_KICKER`, `background` et `activebackground` = `T.BG`.
- `gui/gui_vj.py` : `sym_menu` appelle `skin.section_title` et n'ajoute plus de separateur.
- Reutilisable par toute future liste groupee.

## Verification

`check_menu_titres` (Tk) : etat, graisse, fond, couleur et contraste ; la liste des symetries passe par `section_title`. Rendu reel capture d'un menu
Tk natif avec la palette de l'appli : bandeau et gras bien rendus.

Limite connue : sous Windows, Tk dessine le texte desactive avec un leger halo blanc (relief), visible au zoom. L'eviter demanderait une entree
« normale » (un clic fermerait alors le menu sans rien choisir) : non retenu.

Non verifie : le rendu dans la vraie fenetre de reglages, sur le bleu de la palette au survol.
