# Halo : une forme propre a chaque type, comme la maquette (#371)

## Intention

Aujourd'hui tous les types de halo, sauf Oval, sortent de la **meme enveloppe** : le champ de distance au contour du sujet (`v` = 1 contre le sujet, 0 a la
portee) multiplie par le meme masque `smoothstep(0, 0.1, v)`. Ils ne different que par la texture de ce qui s'y trouve, donc ils se ressemblent. La maquette
(2026-12-10) donnait au contraire a chaque type **une silhouette a lui** et des rendus simples. On veut que deux types se distinguent par leur **forme**, pas
seulement par leur texture, sur les vignettes comme a l'ecran.

## Objectifs / non-objectifs

- Objectif : Rays et les huit types de #363 (Sparks, Arcs, Aurora, Halftone, Holo grid, Corona, Smoke, Glitch) prennent la forme de leur case de la maquette.
- Objectif : rendus simples (peu de couches, formes nettes), qui se lisent aussi dans le style Cartoon / Pastel (#364) et en aplat opaque (#368).
- Non-objectif : toucher **Contour, Oval, Sonar, Neon, Echo, Prism** : ils suivent deja le contour ou dupliquent le sujet, comme dans la maquette. Leurs images
  restent identiques (verifie par comparaison avant / apres, comme #364).
- Non-objectif : changer les reglages A / B, leurs noms, la table, le Randomizer ou les cles sauvees (les scenes se rechargent, le rendu de Rays et des huit
  types change : Rays est le seul type d'avant cette session touche, a annoncer dans la PR).
- Anti-objectif : un type qui ne suit plus le sujet quand le logo bouge ou change de taille, ou qui sort du cadre sans que `holo_reach` le regle.

## Approches

1. **Geometrie propre par type, calculee depuis la boite du sujet** (retenue) : un uniform `u_holo_box` (demi-largeur, demi-hauteur du sujet, en uv) s'ajoute au
   centre deja connu (`u_holo_center`). Chaque type concerne calcule sa silhouette (rais radiaux, rubans, bulles, ellipse de flammes, bandes) a partir de
   cette boite et de `holo_reach`, et **ne passe plus par le masque du champ** ; Contour, Sonar, Neon et Echo gardent le champ. Un seul endroit (la queue
   commune : gain, plafond, compression, style, opacite) reste partage.
2. **Un second champ par type** (distance a la boite, a un cercle...) calcule cote CPU : plus de passes et de cout GPU pour des formes que le shader sait
   tracer seul. Ecartee.
3. **Laisser le champ et jouer sur les reglages A / B** pour changer l'allure : ne change pas la silhouette, donc ne repond pas au ticket. Ecartee.

## Conception : la forme de chaque type

La boite du sujet est `B = (bx, by)` (demi-dimensions) autour du centre `C` ; `R` = portee (`holo_reach`) ; les distances sont en hauteurs d'ecran.

| Type | Forme actuelle | Nouvelle forme (maquette) |
|---|---|---|
| **Rays** | flou radial de la couche logo (suit le sujet) | **eventail de coins** (rais pleins, evases) qui partent du centre, derriere le sujet, longueur reglable (B), nombre (A) ; masque : tout ce qui est hors du sujet jusqu'a `R` |
| **Sparks** | etincelles dans toute l'enveloppe | **particules qui partent des deux extremites horizontales** du sujet et s'eloignent presque a l'horizontale en s'eteignant (densite A, vitesse B) |
| **Arcs** | filaments qui partent du contour | filaments qui jaillissent de **points tires sur le bord de la boite**, plus nets (zigzag a 2 couches), changement de place par saccades |
| **Aurora** | blobs qui suivent le contour | **2 a 6 rubans ondules larges** qui traversent le cadre derriere le sujet (bande horizontale centree, hauteur ~ boite + portee), deux teintes |
| **Halftone** | points dans toute l'enveloppe | **trame de points serree le long du bord du sujet** (bande etroite de largeur ~ 0,15 R), points qui rapetissent en s'eloignant |
| **Holo grid** | grille dans toute l'enveloppe | **grille fine sur le rectangle de la boite elargie**, qui s'efface vers l'exterieur ; le balayage reste |
| **Corona** | flammes pleines sur l'enveloppe | **anneau elliptique de fins rais** a distance constante autour de la boite (soleil), longueur ondulante |
| **Smoke** | nuage de bruit | **bulles** (disques translucides de tailles variees) qui montent depuis le haut de la boite, sans bruit de nuage |
| **Glitch** | bandes pleines + lueur | **copies horizontales du sujet decalees par bandes** (cyan a gauche, magenta a droite), sans lueur de fond |

Contour, Oval, Sonar, Neon, Echo et Prism : inchanges.

**Parametres de forme** : `u_holo_box` (nouveau, pose par `engine/render.py` depuis le rectangle du logo, deja connu : `rect`) ; `holo_reach` mis a l'echelle
par chaque forme (un type ne depasse jamais `R x taille du sujet`). Les reglages A / B gardent leurs noms et leur sens.

**Style et opacite** : les formes sortent toujours une `hl` (lumiere de base) qui passe par la meme queue ; `halo_texture` (Cartoon / Pastel) et l'aplat opaque
continuent de s'appliquer a tous, sans changement.

## Verifications

- **Types inchanges** : Contour, Oval, Sonar, Neon, Echo, Prism ; rendus avant / apres identiques au pixel pres (deux intensites, comme #364).
- **Silhouettes distinctes** : pour chacun des neuf types redessines, le masque des pixels eclaires (reduit en 32 x 18) a un recouvrement (IoU) **inferieur** a
  un seuil avec Contour et avec chacun des autres types ; seuils fixes d'apres la mesure, notes dans la PR.
- **Chaque type garde ses regles** : visible (assez de pixels), rien hors de la portee, coupe quand le halo est coupe, A et B changent l'image, le style
  Cartoon / Pastel et l'opacite agissent (tests existants etendus aux nouvelles formes).
- **Le sujet bouge** : deux positions / tailles du logo donnent des halos qui se translatent / se mettent a l'echelle avec lui (pas de forme collee au cadre).
- **Planche de preuve** (`tools/make_halo_icons.py --planche`) : quinze cases, comparee a la maquette ; vignettes regenerees.
- **Non verifie** (a juger a l'oeil par David) : la ressemblance avec la maquette, le rendu en mouvement au videoprojecteur, le cout GPU reel.

## Laisse au constructeur

Les constantes de chaque forme (nombre de rais, largeur des rubans, taille des bulles...), tant que les verifications tiennent et que la planche ressemble a la
maquette. Decisions mineures de Claude, a corriger si besoin : Echo et Prism restent tels quels (ils dupliquent deja le sujet, comme la maquette) ; Contour,
Sonar et Neon gardent le champ ; seuls Rays et les huit types de #363 changent ; le cout GPU est remesure et `HALO_TYPE_EXTRA_MS` mis a jour.
