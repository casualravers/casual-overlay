# Foudre : cinq styles dans une liste deroulante, psychedelique, qui respire avec la musique (#399)

Choix valide dans le chat le 2026-12-16 : « fais-les tous, accessibles dans une liste deroulante ». Maquettes : planche 0 / A / B / C / D et respiration de A
(`docs/plans/` ne les contient pas : prototypes jetables rendus hors de l'appli).

## Intention

La Foudre decoit : elle s'integre mal au fond et a l'overlay, fait « bas de gamme », n'est pas psychedelique, ne se demarque pas, ne colle pas assez a la musique
(pas d'effet de respiration), et a perdu le cote fractal et organique du v1. La ressemblance avec un vrai eclair n'a aucun interet : seul le resultat visuel compte.

## Styles (liste « Style » avec vignette, comme la liste « Champ » du stochastique #229 et la liste « Type » du halo #353)

| Valeur | Nom | Rendu | Moteur |
|---|---|---|---|
| `classic` | Classic | le reseau actuel, **inchange** (image pour image) | graphe `Lightning`, rendu actuel |
| `bloom` | Bloom | meme reseau, grand, epais, teinte qui court le long des branches, lueur forte, lumiere qui agit sur le fond | graphe `Lightning`, rendu psychedelique |
| `mandala` | Mandala | arbre fractal recursif en symetrie 6 x miroir, branches qui ondulent | arbre recursif (nouveau module pur), instancie 12 fois |
| `veins` | Veins | veines procedurales plein ecran (deformation de domaine, palette irisee) | shader plein ecran, pas de graphe |
| `wrap` | Wrap | racines fractales qui partent du contour du logo et l'enveloppent | graphe `Lightning` a plusieurs racines |

Defaut : `bloom` (le look qui repond aux reproches). `classic` reste disponible. Reglage `foudre_style` (liste), scope `room` comme les autres reglages de la foudre.

## Ce qui est commun aux nouveaux styles (bloom, mandala, veins, wrap)

- **Psychedelique** : reglage `foudre_psy` (0 a 1, defaut 0,8) : 0 = la couleur unique `foudre_color`, 1 = teinte qui court le long des branches (distance de chemin depuis la racine + temps + basses),
  meme palette irisee que le halo (`holo_palette`). Coeur blanc, plusieurs couches de lueur. Classic ignore ce reglage.
- **Respiration** : reglage `foudre_breath` (0 a 2, defaut 1). Module pur `core/foudre_breath.py` : l'enveloppe des basses lissee (attaque rapide, relachement lent : on voit un souffle, pas un tic)
  gonfle en continu l'epaisseur, la lueur et la luminosite ; un pouls a chaque temps et un grand souffle par phrase (horloge musicale `core/barclock.py`, grille Temps 1 sinon BPM) ; les aigus font scintiller les pointes.
  Sans musique (silence) le visuel se rétracte puis s'eteint doucement. Les kicks continuent de declencher la croissance.
- **Integration au fond et a l'overlay** : les nouveaux styles sont composes **derriere le logo** (le logo reste intact, comme le halo) ; la lumiere agit sur la scene : le fond s'eclaire (melange ecran teinte par la scene)
  et se deforme legerement autour des branches (refraction lue dans les mipmaps de la texture, comme la deformation du halo) ; sur un fond **clair** le melange passe a un assombrissement colore avec un liseré sombre,
  sinon le visuel disparait (maquette « A sur fond clair »). Reglage `foudre_spill` (0 a 1, defaut 0,6) : part de la lumiere et de la deformation qui agit sur le fond.
- **Presence** : traits plus larges en 1080p, portee qui monte avec l'energie jusqu'aux bords, intensite par defaut plus franche.
- **Panique (X)** efface tous les styles ; **Drop** = grande decharge dans chaque style (graphe : `drop()` ; mandala : l'arbre se deploie a pleine profondeur avec un saut de symetrie ; veins : onde plein ecran).
- Hors mode Foudre (strobe), rien n'est calcule ni dessine : le cout est nul.

## Architecture

- `core/foudre_styles.py` (pur, comme `core/sto_fields.py` et `core/halo_types.py`) : table `STYLES` (valeur, nom, numero de shader, description), `VALUES`, `DEFAULT = "bloom"`, `index`, `label`, `describe`, vignettes `asset/foudre_styles/<style>.png` (48 x 27), constantes par style (multiplicateur de portee, de vitesse de croissance, d'epaisseur).
- `core/foudre.py` : `Lightning` accepte plusieurs racines (`seeds`) pour Wrap ; le reste (croissance, pouls, consolidation, effacement) inchange pour Classic.
- `core/fractal.py` (pur) : arbre recursif organique (branches qui bougent avec le temps : bruit sur les angles), profondeur revelee par l'energie ; symetrie n x miroir faite au rendu (instancing, `gl_InstanceID`), pas dans le tampon des segments.
- `core/foudre_breath.py` (pur) : enveloppe lissee, pouls de temps, souffle de phrase, sortie = multiplicateurs (epaisseur, lueur, luminosite).
- `engine/render.py` `_draw_bolt` : choisit le rendu selon le style (rubans pour classic / bloom / wrap, instancing pour mandala, plein ecran pour veins), ecrit dans `foudre_tex` ; contour du logo = rectangle englobant de la couche logo (v1 ; contour exact en suite possible).
- `gl_shaders/foudre.vert` / `foudre.frag` : couleur par segment (teinte, `foudre_psy`), epaisseur et luminosite modulees par la respiration ; `gl_shaders/foudre_veins.frag` (nouveau) pour Veins ; `post.frag` : composition derriere le logo, melange selon la luminosite du fond, deformation du fond.
- GUI (`gui/gui_vj.py`, onglet Live, bloc de la foudre) : liste « Style » avec vignettes en tete, puis les curseurs Portee, Intensite, **Psychedelic**, **Breath**, **Spill** et la couleur ; ils sont grises en mode Strobe comme aujourd'hui.
- `tools/make_foudre_icons.py` (modele : `tools/make_halo_icons.py`) rend chaque style avec le vrai Renderer ; vignettes embarquees dans le portable.
- Libelles en anglais technique (`core/labels.py`, #269).

## Hors perimetre

- Contour exact du logo (silhouette du texte) pour Wrap : v1 = rectangle englobant.
- Routage audio par reglage de la foudre (source par curseur) ; presets / scenes (les reglages de la foudre restent des reglages de salle).
- Moteur commun avec le halo « Arcs » (#353 second lot).

## Verification

- Pur : table des styles, formules de la respiration (enveloppe, pouls, souffle, silence), arbre fractal (determinisme, profondeur, symetrie), `Lightning` a plusieurs racines (plafonds, orphelins, panique), schema des reglages, Classic inchange.
- Rendu (`check_gl.py`) : Classic = image identique a aujourd'hui ; chaque nouveau style dessine un rendu visible et different ; respiration : plus de basses = plus de lueur ; panique efface ; hors mode Foudre aucune image changee ; fond clair : le visuel reste lisible (contraste mesure) ; deformation du fond non nulle pres des branches et nulle loin.
- Cout GPU mesure a 1080p par style (valeurs dans `core/safety.py`).
- Non verifie automatiquement : aspect sur le videoprojecteur avec la vraie musique, impression de « respiration », lisibilite des vignettes, cout sur un GPU plus faible.

## Livraison

Une seule PR, en commits par style (socle + Classic / Bloom, puis Wrap, Mandala, Veins) ; chaque style est jouable avant de passer au suivant.