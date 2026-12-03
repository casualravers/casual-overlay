# Titres de section des listes deroulantes (issue #306)

## Objectif

Les titres de section de la liste des symetries (onglet Look : MIROIRS, KALEIDOSCOPES, PAVAGES, PAPIER PEINT) etaient des entrees `state="disabled"`
en majuscules precedees d'un separateur : grisees et collees aux entrees voisines, elles ne ressemblaient pas a des titres. Ils doivent se lire comme des
en-tetes, sans passer pour des entrees eteintes.

Criteres de reussite :
- un titre se distingue d'un coup d'oeil des entrees (fond et couleur de survol en permanence, sans gras) ;
- il n'est jamais selectionnable ;
- son texte reste lisible sur le fond d'accent (contraste >= 4,5) ;
- le choix reste en un clic (pas de sous-menus).

Hors sujet : un menu entierement personnalise ; les menus de presets, de routage et de la barre des scenes (ils n'ont pas de titres grises).

## Recensement des textes « etranges » du meme genre

Le menu des symetries est le seul a titres grises. Presets : sous-menus par dossier. Routage et barre des scenes : separateurs sans titre. Les entrees
« (aucun resultat) » et « (aucun autre set) » sont de vraies entrees desactivees et doivent rester grisees.

## Approches

1. **Entree de menu natif stylee** (choisie) : le titre a en permanence l'apparence d'une entree survolee (fond et texte de survol du menu), sans gras.
   Premiere version (bandeau sombre, gras bleu clair) rejetee par l'utilisateur : le gras est moche.
2. Sous-menus en cascade : un clic de plus en plein live, ecartes.
3. Menu entierement personnalise : lourd et fragile pour un seul usage, ecarte.

## Conception

- `gui/skin.py` : `section_title(menu, texte)` : lit `activebackground` / `activeforeground` du menu (l'accent de la palette), regle `disabledforeground`
  du menu sur le texte de survol (option du menu, pas de l'entree) et ajoute l'entree `disabled`, en majuscules, `background` = fond de survol. Pas de
  constante de theme : les couleurs suivent la palette.
- `gui/gui_vj.py` : `sym_menu` appelle `skin.section_title` et n'ajoute plus de separateur.
- Reutilisable par toute future liste groupee.

## Verification

`check_menu_titres` (Tk) : etat, absence de gras, fond de survol, couleur et contraste (4,9) ; la liste des symetries passe par `section_title`. Rendu reel
capture d'un menu Tk natif avec la palette de l'appli : bandeaux bleus de survol, texte non gras.

Suite : sous Windows, Tk dessine le texte desactive avec un halo blanc qui le rend flou (l'utilisateur n'en veut pas). Le titre est donc une entree
« normale » aux couleurs de survol, sans halo ; un clic dessus ne choisit rien et ferme la liste.

Non verifie : le rendu dans la vraie fenetre de reglages, sur le bleu de la palette au survol.
