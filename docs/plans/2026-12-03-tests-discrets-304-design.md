# Tests discrets : plus de fenetre devant l'utilisateur (issue #304)

## Objectif

Pendant `tools/check_gl.py` (~7 min en complet), l'utilisateur continue a se servir de son PC. Aujourd'hui la suite ouvre de vraies fenetres
(environ 245 `tk.Tk()` dans `check_gl.py`, plus les fenetres glfw de `engine/window.py`) : elles passent devant ses applications, peuvent prendre le
focus clavier et font ramer la machine. Cote utilisateur, il demande : le mode discret (approche 1 choisie dans le chat) et une **priorite faible**.

Criteres de reussite :
- lancee sans option, la suite n'affiche rien devant les autres applications et ne garde jamais le premier plan ;
- les verifications de mise en page, qui mesurent de vraies fenetres, donnent les memes resultats qu'avant ;
- la suite tourne en priorite « Faible » (gestionnaire des taches) ;
- `--visible` redonne le comportement d'origine (pour regarder un test) ; Linux / CI : rien ne change.

Hors sujet : le vrai programme (jamais de mode discret), la vitesse de la suite, les verifications faites par les sous-processus lances par les tests
(ils heritent de la priorite et de la variable d'environnement, pas des correctifs Tk).

## Approches

1. **Fenetres invisibles mais bien presentes** (choisie). Opacite 0, premier plan rendu aussitot, sans bouton dans la barre des taches, traversee par la souris :
   la fenetre garde sa taille, sa position et son contenu, donc les tests de mise en page mesurent la meme chose. Correction centralisee, pas test par test.
2. **Bureau Windows cache** (`CreateDesktop`). Plus propre en theorie, mais un contexte OpenGL glfw n'est pas garanti sur un autre bureau : ecartee.

## Conception

- **`engine/discret.py`** : `enabled()` (variable `CASUAL_DISCRET=1`, Windows seulement), `quiet_styles` / `quiet_hwnd` (styles etendus
  `WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW` ; pas `WS_EX_NOACTIVATE` : la fenetre n'aurait plus le vrai focus que les tests de touches simulees exigent,
  comme l'Echap de la fenetre de courbe en CI), `guard_action` + `start_focus_guard` (fil qui rend le premier plan a la fenetre de
  l'utilisateur si une fenetre du processus le prend), `low_priority` (`IDLE_PRIORITY_CLASS`, heritee par les sous-processus).
- **`engine/window.py`** : sous `discret.enabled()`, la fenetre glfw est creee sans focus (`FOCUSED`, `FOCUS_ON_SHOW` a faux), opacite 0, styles discrets.
- **`tools/check_gl.py`** : `install_discret()` (sauf `--visible`) : priorite faible, garde du premier plan, variable d'environnement, et sur Tk :
  `Tk` / `Toplevel` passent a l'opacite 0 avec les styles discrets des leur creation ; `-alpha` redemande par le programme est memorise (les tests le
  relisent) mais l'ecran reste a 0. `focus_force` reste le vrai : les tests qui simulent le clavier (Entree sur un champ de couleur, Echap sur la
  fenetre de courbe) en ont besoin, et c'est la garde du premier plan qui rend le focus a l'utilisateur (le remplacer par `focus_set` faisait
  echouer 3 verifications en CI, qui tourne sous Windows).
- **Piege mesure** : ne JAMAIS poser `WS_EX_LAYERED` a la main. Sans les attributs que pose `-alpha`, la fenetre ne se dessine plus et un curseur Tk
  n'appelle plus sa commande (3 verifications de `check_gui` echouaient). L'opacite 0 suffit a la rendre « en couches ».
- Le style discret n'est pose que sur le cadre de niveau superieur (`GetAncestor(GA_ROOT)`), pas sur la fenetre interne de Tk.

## Verification

`check_discret` (pur) : styles, garde du premier plan, activation par variable d'environnement. Mesure a la main : `check_gui` en mode discret donne
les memes echecs que `--visible` (2 verifications deja en echec sur ce poste, `aide des raccourcis` et `selecteur Source`) et les fenetres de test
ne gardent jamais le premier plan (0 sondage sur 100 000 a 2 ms).

Non verifie : l'effet sur un poste ou l'utilisateur est en plein jeu plein ecran (le premier plan peut etre repris un instant avant d'etre rendu).
