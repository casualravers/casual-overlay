# Halo : irregularite poussee, motif qui circule vers l'exterieur, formes psychedeliques (#263)

## Intention
Les irregularites des anneaux (#256) sont sages meme au maximum du curseur (1) : decalage de v d'environ 40 % de l'ecart entre deux anneaux, les anneaux ne se
croisent presque jamais, et le motif « bout » plus qu'il ne circule (le bruit avance de ~2 % de la portee par seconde vers l'exterieur, mais glisse aussi en
ecran dans une direction fixe). Demande : (1) pouvoir pousser l'irregularite beaucoup plus loin, (2) un motif qui derive au cours du temps comme un drapeau
au vent, sans repetition visible, (3) aux valeurs extremes des formes fluides et psychedeliques.

## Decisions (utilisateur)
- Le motif circule **vers l'exterieur** (des ondulations qui s'eloignent du logo, comme une onde le long d'un drapeau dont le logo est le mat).

## Decisions (Claude, a corriger si besoin)
- **Plage** : `holo_wobble` passe de 0..1 a **0..3** (table, curseur, automation, plafond de la reaction au son `REACT_MAX`). Notons `a` l'irregularite : `a <= 1`
  garde l'amplitude et les frequences de #256 (meme dessin a un instant donne), le reste de la course (`a` de 1 a 3, soit `e = (a - 1) / 2` de 0 a 1) ajoute les
  effets extremes. Les scenes et presets sauves (valeurs <= 1) restent valides. Le curseur garde sa reponse en puissance 2 (#260) sur 0..3 (1 a 58 % de la course).
- **Circulation vers l'exterieur** (dans `holo.frag`) : `v` est le 3e axe du bruit, donc faire avancer ce 3e axe avec le temps (`v x K + flux x t`) fait passer
  chaque irregularite d'un anneau au suivant, vers l'exterieur (v decroit vers la portee). On **supprime la translation ecran fixe** (0,7 ; -0,4) de #256
  (ce serait un « vent » d'une direction, pas la circulation demandee) et on **accelere le flux** : environ un anneau toutes les 2,5 s a la vitesse 1
  (`WOBBLE_FLOW` ~ 0,9 unites de bruit par seconde, contre ~0,2 aujourd'hui ; a regler a l'oeil sur capture), `holo_wobble_speed` (0..2) le multiplie.
  Pas de modulo ni de periode : le bruit de valeur 3D n'en a pas, le temps reste en flottant sans saut (comme #256).
- **Effets extremes** (`e` > 0 seulement, donc cout nul quand `a <= 1`) : (1) amplitude qui croit jusqu'a plus d'une periode d'anneau (`WOBBLE_AMP x (1 + 2 e)` ;
  les lignes de niveau se plient, fusionnent et se separent : la forme psychedelique) ; (2) **deformation du domaine** : les coordonnees du bruit sont poussees
  par un second bruit basse frequence (marbrure, tourbillons), `WOBBLE_WARP x e` ; (3) **une seconde octave** a frequence double, amplitude `0,5 e`.
  Les deux motifs (deformation du fond et franges) lisent le meme `v'` : aucun changement dans `post.frag`.
- **Garde-fous inchanges** : le masque `wobble_mask` eteint l'effet pres du sujet (contour fidele, #240) et a la portee ; `v'` borne a 0..1 ; contour du logo
  intact ; tout cela a basse resolution (1/4 d'ecran), cout negligeable (a mesurer avant / apres).
- **Pur** : `core.holo.wobble_amp(a)` (amplitude effective : identique a #256 jusqu'a 1, croit ensuite, bornee) et `wobble_v` accepte `a` jusqu'a 3 ; constantes
  `WOBBLE_*` communes avec le shader.
- **GUI** : curseur « Irregularite » 0..3 (reponse en puissance 2), info-bulle qui dit ce que font les valeurs extremes.

## Hors perimetre
Direction de la deformation du fond recalculee sur le champ perturbe (elle reste radiale) ; circulation en rotation ou dans une direction fixe ; vitesse des
irregularites au-dela de 2 ; irregularite du contour du sujet lui-meme.

## Verifications
Pures : `wobble_amp` (identique a #256 pour a <= 1, croissante et bornee au-dela, NaN / negatif = rien), `wobble_v` jusqu'a 3, bornes 0..1, contour et portee
inchanges, reaction au son plafonnee a 3 ; table, automation et curseur (0..3) ; scenes sauvees a 1 inchangees. Rendu (champ du halo) : a 0 identique ; a
`t = 0` et a <= 1, identique a #256 (comparaison pixel a pixel avec `main`, faite une fois a la main) ; a = 3 tres different de a = 1 ; **circulation
vers l'exterieur** : le decalage de la perturbation entre deux instants, mesure sur le profil radial de `v`, va vers l'exterieur ; **sans repetition** : le
champ a t et a t + 10 / 30 / 60 s n'est jamais identique ; logo intact ; vitesse 0 = figee. Non verifie (materiel) : le rendu au projecteur (le flux, l'amplitude
et la marbrure sont a regler a l'oeil : curseur a 2 = fluide, a 3 = psychedelique).
