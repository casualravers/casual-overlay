# Nouvelles symetries de la composition (#267) : conception

## Intention
La composition globale (onglet Look des reglages VJ, reglage `comp_sym`) n'a que 5 symetries (aucune, miroir G, miroir H, quadrants, kaleidoscope).
David veut des symetries qui paraissent **naturelles** (critere : les quadrants, voir l'issue : repli en miroir, pas de couture, peu de repetitions)
et qui, en soiree, **bougent toutes seules** avec la musique.

## Decisions de David (issue #267 et chat)
- Retenues : Papillon (180 degres), Deux centres, Segments sur les kicks, Rosace N, Spirale, Nid d'abeille, Nuage de clones, Miroir glitch, Suit la phase du morceau.
- Ajouts : kaleidoscope a deux centres, kaleidoscope en spirale, groupes de papier peint (« plus c'est exotique, mieux c'est »).
- **Un seul interrupteur « auto »** pour tout (fusion des idees 24 « aleatoire sur le temps » et 25 « selon la phase »).
- **Option « logo hors symetrie »** : le logo reste intact pendant que le fond se plie. Desactivee par defaut.
- Trois lots, une PR par lot (cette spec part avec la PR du lot 1).

## Etat du code
- `comp_uv` (`gl_shaders/post.frag`) calcule `cuv` a la place de `v_uv` : une symetrie est une **transformation de coordonnees**, une branche de plus.
  `cuv` sert au fond, au logo, au halo et a la foudre.
- `comp_sym` : 0..4 (`core/params_schema.py`, portee salle `room`, donc jamais capturee par les scenes) ; radios `SYM_MODES` dans `gui/gui_vj.py`.
- Reglages voisins : `comp_seg` (segments), `comp_rot` (rotation, deg/s), pixelisation, trainee, deformation.

## Principes (regles de conception)
- **Pas de couture** : repli en miroir (continu aux plis) ou fondu ; jamais la rotation seule (« moulin a vent »).
- **Peu de repetitions par defaut** ; le nombre de branches / copies est un curseur.
- **Intensite** (0 = image naturelle, 1 = symetrie pleine) : melange des coordonnees `mix(uv, uv_sym, k)`, sans second echantillon de l'image.
- Les valeurs `comp_sym` 0 a 4 ne changent pas (scenes, presets, memoires de masters restent valides).

## Approches (retenue : 1)
1. **Tout dans `post.frag`, selecteur en liste deroulante groupee (retenue)** : `comp_sym` passe de 0..4 a 0..~30, une branche par type, un fondu par melange
   de coordonnees. Peu couteux, un seul chemin de rendu.
2. Famille + sous-type (deux reglages) : plus lisible a l'ecran, mais deux reglages a migrer et a capturer, plus de cas dans les scenes ; ecartee.
3. Un second passage de rendu par symetrie : fondu parfait, mais double echantillonnage de l'image et un FBO de plus a 30 fps sur le projecteur ; ecartee.

## Lot 1 : socle et symetries pures
- `comp_logo_free` (0/1, defaut 0) : le logo est dessine avec `drop_uv(comp_uv)` calcule **sans symetrie** (la pixelisation, la deformation et le drop restent).
- `comp_amount` (0..1, defaut 1) : intensite de la symetrie.
- Nouveaux types (valeurs a partir de 5, ordre stable) :
  Papillon (pli sur l'axe vertical puis rotation 180 degres, bord adouci), Rosace N (`comp_seg` 3..24, miroir, centre reglable `comp_cx`, `comp_cy`),
  Deux centres (deux rosaces dont les centres tournent l'un autour de l'autre, fondues par distance), Spirale (chaque tour decale et agrandi),
  Nid d'abeille (cellules hexagonales en miroir, taille `comp_tile`), Nuage de clones (N copies decalees se chevauchant, fondu entre voisines).
- GUI : liste deroulante groupee (Aucune / Miroirs / Kaleidoscopes / Pavages), la case « logo hors symetrie » et le curseur d'intensite (livre). Les curseurs
  non pertinents pour le type choisi ne sont PAS grises dans ce lot (a voir).
- Choix de construction (livre) : papillon = pli sur l'axe vertical puis aile retournee ; nuage de clones = pavage en miroir sur un reseau tourne (sans couture) ;
  nid d'abeille = rosace a 6 branches par cellule.

## Lot 2 : papier peint (livre : 5 groupes a miroirs, valeurs `comp_sym` 11 a 15 dans la meme liste, sans selecteur separe)
Constat a la construction : les groupes a rotations ou a glissements ne peuvent pas etre continus avec une image quelconque (couture inevitable) ; seuls pm, pmm,
p4m, p3m1 et p6m sont livres. Le reste est ecarte (a rediscuter si David veut des coutures assumees).

Prevu a l'origine :
- `comp_wall` (selecteur) + `comp_tile` (taille). Groupes faits par **pliage dans le domaine fondamental** (sans couture) : pmm, cmm, p4m, p4g, p3m1, p31m, p6m ;
  rotations p2, p3, p4, p6. Les groupes avec glissement (pg, pgg, pmg) viennent ensuite si l'effet est different de ce qui existe.

## Lot 3 : symetries vivantes (livre : `core/symetrie.py`, `comp_auto`, `comp_auto_bars`, `comp_fade`, `comp_seg_kick`, `comp_sym` 16 = miroir glitch)
Ecarts a la spec : la liste de types autorises n'existe pas (les types viennent des reserves par phase, `POOLS`) ; le voyant « type en cours » de l'auto n'est pas dans la GUI.

Prevu a l'origine :
- Segments sur les kicks : `comp_seg` pilote par l'audio (6 -> 8 -> 12, retour apres), via la source audio existante (kick).
- Miroir glitch : l'axe saute d'un cote a l'autre sur les frappes (changement net, jamais continu).
- **Auto** (`comp_auto`, 0/1, un seul interrupteur) : le type change a la mesure (`BarTimer`) ou sur le drop, tire dans une liste de types autorises ; la phase du
  morceau (`core/phase.py`) pondere le choix (calme = miroir, groove = quadrants, montee = rosace qui s'ouvre, pic = kaleidoscope serre) ; fondu de transition
  `comp_fade` (secondes) par melange des coordonnees des deux symetries. Logique dans un module pur `core/symetrie.py` (testable sans GL).
- Reglage de salle ; la panique (X) remet `comp_sym = 0` et coupe l'auto.

## Hors lot
Miroirs simples, pavages autres que nid d'abeille et papier peint, distorsions : ecartes (restent dans l'issue pour memoire).

## Risques
- **Cout GPU** : toutes les branches sont dans `comp_uv`, mais seule celle du type choisi s'execute ; le fondu en execute deux (le temps du fondu seulement).
  Mesurer avec `PerfGuard` sur un fond reel (labyrinthe).
- **Cadres non 16:9** (enregistrement vertical / carre) : le repli sort du cadre ; garder le repli final en miroir (`1 - abs(1 - mod(p, 2))`), test existant.
- **Auto** : trop de changements = epuisant ; garde-fou : pas plus d'un changement par mesure, et au moins 2 mesures entre deux (curseur).
- Le logo « hors symetrie » doit rester coherent avec le halo (qui lit `cuv`) : le halo suit la symetrie du fond, le logo non.

## Comment on saura que c'est bon
- Chaque type rend une image sans couture visible (test : la derivee de `cuv` est continue sauf aux axes declares), `comp_sym` 0..4 inchange image pour image.
- « Logo hors symetrie » : le logo est identique pixel pour pixel avec et sans symetrie.
- `core/symetrie.py` : tirage reproductible (graine), jamais deux changements dans la meme mesure, fondu monotone.
- Fuzz des reglages (`tools/fuzz_reglages.py`) et planche de preuves (`tools/planche.py`) avec les nouveaux types.
- Non verifie automatiquement : le « naturel » (a l'oeil, sur un fond reel, compare aux quadrants), le cout GPU sur le projecteur.
