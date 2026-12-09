# Randomizer separe de ses reglages et bibliotheque filtrable (#265, partie randomizer + bibliotheque)

Issue : #265. Perimetre decide avec l'utilisateur : **seulement** le randomizer et la bibliotheque. Hors perimetre : bandeau des scenes, mode scene, virtualisation complete de la liste, budget global « tous les panneaux ouverts ».

## Ce que l'on veut

En soiree, l'operateur enchaine des scenes, il ne regle pas le Full Randomizer. Passer en ordre « Full Randomizer » ne doit pas afficher (ni construire) tous ses reglages ; la bibliotheque doit se parcourir par filtre et tri, sans charger toutes les vignettes.

## Etat actuel

- `gui_panel.build_random_body` construit d'un coup, a chaque passage en ordre `alea`, toutes les lignes : banques FOND / OVERLAY, sources du fond et de l'overlay, poids, modes a2w, texte, verrous, tirage.
- Bibliotheque (`build_library`, `fill_library`) : `ttk.Treeview`, recherche par nom, dossiers (un niveau), favoris, ×N ; vignettes chargees pour les dossiers ouverts **et pour toutes les scenes de la racine**. Pas de tri ni de filtre.

## Design

### 1. Randomizer : une ligne de soiree + une fenetre de reglages

- Ordre `alea` : le corps du panneau etendu n'affiche qu'une **ligne compacte** : resume (« tirage toutes les N s »), boutons *Tirer maintenant*, *Garder ce tirage...*, **les 3 verrous** (fond / media / effets : utiles en soiree), le texte du dernier tirage, et un bouton **« Reglages... »** (largeur fixe).
- « Reglages... » ouvre une **fenetre a part** (`Toplevel`, habillee par `skin.apply`) : banques FOND / OVERLAY (+ Rescanner, categories), sources du fond et poids, modes a2w, sources de l'overlay, texte. Elle est **construite a l'ouverture et detruite a la fermeture** ; une seule a la fois (la rouvrir ramene la fenetre existante). Les reglages s'ecrivent comme avant (`set_random_option`), et la fenetre se rafraichit sur place quand la banque finit son scan.
- `build_random_body` est scinde en `build_random_strip(inner, settings)` (ligne de soiree) et `build_random_settings(win, settings)` ; **aucun changement** du format `scene_book.vj()["random"]`, de `set_random_option` ni de `core/randomizer.py`. La remote (`gui_remote.py`) et le tirage ne changent pas.
- `panel_signature` : le contenu de la fenetre de reglages n'y entre pas (elle se rafraichit elle-meme) ; la ligne de soiree n'ajoute que ses verrous et le texte du tirage, deja presents.

### 2. Bibliotheque : filtre, tri, vignettes a la demande

- Deux menus de **largeur fixe** a cote de la recherche :
  - **Filtre** : Tout / Favoris / Dans le set / Pas dans le set / un type de fond (`scenes.fond_folder` : snap, ridge, sphere, live, labyrinthe, duo, test, stochastique, video).
  - **Tri** : Nom (defaut) / Recentes d'abord / Type de fond.
- Fonctions **pures** dans `core/scenes.py` (TDD) : `library_filter(scenes, kind, used_names)` et `library_sort(scenes, key)` ; `library_tree` les applique avant le rangement par dossiers (recherche par nom conservee, composee avec le filtre). « Recentes » s'appuie sur un champ d'ordre existant de la scene ; sinon le rang d'enregistrement dans le fichier (a verifier a l'implementation, sans migration de `scenes.json`).
- Les deux choix entrent dans `library_signature` (identiques = rien ne se reconstruit) et sont gardes dans la session (pas de nouveau reglage persistant).
- **Vignettes des scenes de la racine** : chargees a la demande (quand la ligne est visible : `Treeview` ne sait pas le dire, donc par lots autour de la position de defilement, rappel sur le defilement), comme aujourd'hui pour les dossiers ouverts. Les vignettes deja en cache ne se rechargent pas.

### 3. Mesure

- `check_fluidite_vj` : mesurer avant / apres, sur 40 scenes et panneau etendu ouvert, (a) le passage seq -> alea, (b) l'ouverture de la bibliotheque, (c) le changement de filtre. Les chiffres vont dans `docs/fonctions/scenes-vj.md`. Si (a) ne gagne pas, on le dit.

### 4. Regles du depot

- Largeurs et emplacements fixes (bouton « Reglages... », menus Filtre / Tri, ligne de verrous) : test « la partie ... garde une largeur constante » etendu.
- Documentation dans `docs/fonctions/scenes-vj.md` ; commentaires en francais sans accents.

## Verifications

- Tests purs (d'abord) : filtre (favoris, dans / pas dans le set, type de fond), tri (nom, recentes, type), composition avec la recherche, scene sans champ de date.
- GUI : en ordre `alea`, aucun widget de banque / poids / modes dans le panneau (seulement la ligne de soiree) ; « Reglages... » cree la fenetre, qui contient les reglages d'avant ; la fermer la detruit ; les cases ecrivent toujours `vj["random"]` ; les verrous restent dans la ligne de soiree ; Filtre et Tri changent l'arbre, sans reconstruction quand rien ne change ; largeurs constantes.
- Non verifie (a faire en vrai) : lisibilite de la ligne de soiree sur le portable en penombre, ressenti de fluidite avec la vraie bibliotheque.

## Hors perimetre / risques

- Pas de virtualisation de la liste (a envisager seulement si la mesure montre un cout restant).
- Risque : la remote ou un test lit des widgets du corps du Full Randomizer (`gui_remote.py`, tests de `check_gl.py`) : a rechercher avant de scinder.
