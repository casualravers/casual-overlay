# Best of des medias, version travaillee (#283) : design

Suite de `2026-11-19-best-of-medias-design.md` (#106). Statut : **a valider** (une seule PR spec + code).

## Intention
Le best of automatique est un diaporama : chaque media plein cadre, bandes noires, fondus. On veut un montage plus soigne : 9:16 qui remplit le cadre
de haut en bas, doodles et emojis poses PAR-DESSUS les photos, duree cible choisie.

## Ce qui change
1. **Fond flou (9:16 plein cadre)** : pour chaque photo, le fond est la meme photo agrandie jusqu'a couvrir 720x1280 (recadree au centre), floutee et
   assombrie un peu ; la photo nette est posee au centre par-dessus (reduite pour tenir, jamais deformee). Plus aucune bande noire.
2. **Doodles / emojis en surcouche** : un media avec plus de `CUTOUT_SHARE` (10 %) de pixels transparents est une surcouche (meme regle que
   `core.doodles`) ; les autres sont des photos. Les surcouches sont reparties **regulierement** entre les photos : N surcouches, P photos -> la photo i
   recoit les surcouches `[i*N//P, (i+1)*N//P)` (ordre d'arrivee conserve, parts egales a une pres), au plus `MAX_OVERLAYS` = 6 par photo (le surplus est
   ecarte en gardant des surcouches espacees regulierement, premiere et derniere comprises). Chaque surcouche apparait par un fondu, a un instant
   decale (reparti sur la premiere moitie de la duree de la photo), a une position et une taille deterministes (graine = nom du fichier : le meme
   dossier donne toujours le meme montage), sans sortir du cadre ni cacher le centre de la photo plus que necessaire (zones laterales et hautes de
   preference). Taille : 22 a 38 % de la largeur du cadre.
3. **Sans photo** : les surcouches sont groupees par 4 sur un fond sombre (degrade noir / bleu nuit), une diapo par groupe. **Sans surcouche** :
   photos seules, comme avant (mais avec le fond flou).
4. **Duree cible reglable, 30 s a 3 min** (defaut 60 s, pas de 5 s) dans l'onglet Rec, gardee dans `bestof.json` (`target_s`, les anciens fichiers
   sans cle = defaut). Nombre de diapos et duree d'une diapo : `slot = cible / nombre`, bornee entre `SLOT_MIN_S` (1,5 s) et `SLOT_MAX_S` (porte a
   8 s : une soiree avec peu de medias ne donne plus des diapos de 5 s qui se ressemblent). Trop de diapos pour la cible (plus de cible / 1,5) :
   on en garde un sous-ensemble espace regulierement, premiere et derniere comprises. Trop peu : la video est plus courte que la cible (le message du
   bouton dit la duree reelle). Musique : plus longue que la video -> coupee avec le fondu final existant ; plus courte -> rejouee en boucle (comme avant).

## Hors perimetre (idees gardees pour la suite)
Synchro des coupes sur le tempo, mouvement des photos (zoom lent), intro / outro avec logo, transitions variees, selection des plus beaux medias.

## Contraintes / pieges
- **Aucune moderation** : tout ce qui a ete affiche entre dans le choix ; seule la duree cible peut en ecarter, de facon reguliere, jamais selon le contenu.
- ffmpeg : une commande par segment (lot) puis assemblage sans re-encodage (existant) ; chaque photo porte jusqu'a 6 surcouches, donc le lot se
  compte en ENTREES ffmpeg (au plus `BATCH_INPUTS` = 40 par commande), pas en medias, pour tenir dans la ligne de commande de Windows.
- Les surcouches sont des PNG avec alpha : `format=rgba` avant `overlay`, fondu en alpha (`fade=...:alpha=1`).
- Plan, repartition, positions et commandes sont **purs** dans `core/bestof.py` (TDD) ; `engine/bestof.py` ne fait que les fichiers et lancer ffmpeg.

## Approches envisagees
- **A. Filtre ffmpeg unique par photo** (retenue) : fond flou + photo + surcouches dans le meme `filter_complex`. Reste dans l'architecture actuelle,
  testable avec le vrai ffmpeg, aucune dependance nouvelle.
- B. Composer chaque diapo en Pillow (image fixe avec toutes les couches) puis ffmpeg : plus simple a regler, mais plus de fondu d'apparition des
  surcouches (diapo statique) et Pillow dans le montage.
- C. Rejouer la vraie projection OpenGL : fidele a la soiree, mais bien plus lourd et hors du perimetre d'un bouton de fin de soiree.

## Verifications
- Pur (`check_bestof`) : surcouche / photo par transparence, repartition reguliere (parts egales a une pres, ordre conserve, plafond, premiere et derniere
  gardees), sous-ensemble regulier si trop de diapos, duree d'une diapo bornee, positions deterministes et dans le cadre, reglage `target_s`
  (defaut, bornes 30..180, ancien fichier), commande (fond flou, surcouches, lots comptes en entrees).
- Moteur avec le vrai ffmpeg (`check_bestof_engine`) : photo paysage -> coins de l'image rendue non noirs (plus de bandes), surcouche visible sur la photo
  (pixels differents de la meme diapo sans surcouche), duree reelle = cible (+/- 1 s) avec assez de medias, plus courte sans eux, musique coupee / bouclee.
- GUI (`check_gui`) : le reglage de duree existe, est borne, est sauve.
- **Non verifie** : un vrai best of d'une soiree (medias reels, rendu des surcouches sur photos claires, lecture TikTok / Instagram).
