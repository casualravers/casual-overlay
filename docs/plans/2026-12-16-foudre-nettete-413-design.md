# Foudre : nettete et texture (#413)

Suite de #399. Retour apres essai : le motif de la Foudre est tres flou (Veins est le pire), la texture ne plait pas. Wrap est le style prefere : il sert de reference.

## Diagnostic (mesure sur des rendus 1080p, recadres 1:1 autour du logo)

1. **Veins** : les veines sont des bandes epaisses (seuil large sur `1 - |tanh(n)|`) calculees a demi-resolution : pas d'arete, tout est halo.
2. **Texture perlee** (Classic, Bloom, Wrap) : les rubans sont additifs (`ONE, ONE`) et leurs bouts se recouvrent d'une demi-largeur a chaque jonction : chaque jonction brille deux fois, d'ou l'effet « chapelet de perles ».
3. **Demi-resolution** : la texture de la foudre fait la moitie de l'image (1 texel = 2 px) puis est etiree : meme le coeur est adouci.
4. **Halo dominant** : le halo (niveaux 2 et 3 des mipmaps + anneau) pese environ quatre fois le coeur : l'oeil voit le halo, pas le trait.

## Proposition (maquettes dans la conversation : avant / apres)

- **Texture pleine resolution** + **melange MAX** au lieu de la somme : plus de perles, coeur net. Les niveaux de flou du halo sont decales d'un cran pour garder la meme largeur de lueur.
- **Veins refait** : la distance a la veine (en pixels, via `fwidth`) donne un trait fin d'epaisseur constante (~3 px) a bord net ; la lueur vient des mipmaps.
- Reste a decider : densite des veines (aujourd'hui 2 a 3 veines a l'ecran), texture des traits, cout.

## Cout GPU (AMD Radeon integre, 1080p, mesure du spike)

| Style | Avant | Spike (pleine res.) |
|---|---|---|
| Classic | +3,0 ms | +4,1 ms |
| Bloom | +5,3 ms | +6,7 ms |
| Mandala | +5,6 ms | +6,9 ms |
| Veins | +4,1 ms | +6,5 ms |
| Wrap | +5,2 ms | +8,3 ms |

La securite GPU (`FOUDRE_STYLE_EXTRA_MS`) serait ajustee en consequence. Option : pleine resolution seulement pour le coeur, halo a demi-resolution (cout a mesurer).

## Decisions (utilisateur, apres les maquettes)

1. Pleine resolution + melange MAX. 2. Veins refait en traits fins, plus denses (deux couches). 3. Texture : lisse et nette (celle des maquettes), non precisee autrement : a revoir si elle ne plait pas.

Realise : trait minimal 1,5 texel et intensite plancher 0,9 (le trait fin seul s'eteignait trop vite apres un kick), niveaux de halo +1, vignettes regenerees, couts de securite remesures.

## Questions posees (resolues)

1. Netteté : pleine resolution + MAX (recommande), ou 3/4 de resolution pour limiter le cout ?
2. Veins : le refaire en traits fins (plus dense), ou le retirer de la liste ?
3. Texture : lisse et nette (maquette), ou autre chose (grain, fibres, scintillement le long du trait) ? A preciser ce qui deplait dans la texture actuelle.

## Hors perimetre

Les autres styles gardent leur geometrie ; pas de nouveau reglage tant que l'utilisateur n'a pas choisi.