# #328 : l'onglet Look est trop charge -> deux onglets Shape et Color, sections avancees repliees

## Probleme
`new_tab("Look", lambda f: (fill_3(f), fill_4(f)))` empile deux blocs : 11 curseurs + 1 liste + 3 cases + 1 rangee de boutons radio (composition), puis 11 curseurs + 3 rangees de boutons radio + 1 case (couleur et mouvement). Environ 18 rangees dans un onglet : difficile a lire et a viser en direct, et la hauteur disponible est reglee par la poignee.

## Decision (a valider)
**Deux onglets courts a la place de Look** (8 onglets au lieu de 7 ; les noms sont courts, plus courts que Masters ou Display) :

- **Shape** : tout ce qui change la forme de l'image. Visible : menu de symetrie, Segments, Rotation, Intensity, Center X / Y, Size, Pixelate, Trails, Warp, « Logo outside symmetry », « Symmetry auto », « Segments on kicks » (7 rangees).
  Section repliee **Auto symmetry settings** : Bars, Fade, « Mesure / Drop seul / Jamais », bouton Types... (2 rangees).
- **Color** : tout ce qui change la couleur et le mouvement dans le temps. Visible : Hue cycle, Audio hue, Breath overlay, Breath bg, Breath pulse, Transition, style de transition (4 rangees).
  Sections repliees : **Breathing timing** (Period, Beats) et **Hue on beat** (case, rythme, mode, Step, Hue A / B).

## Sections repliables
- Une petite rangee-titre « ▸ / ▾ Titre » (bouton plat, largeur de la rangee) en BAS de chaque onglet : ouvrir ou fermer ne decale que ce qui est dessous, donc jamais ce que l'utilisateur vise (regle « les boutons ne bougent pas »).
- Les widgets d'une section repliee existent toujours (masques par `grid_remove`) : leurs variables, leur suivi des automations (`auto_vars`) et leur etat grise restent justes.
- Fermee par defaut, memorisee pour la session (`vj_ui["folds"]`), pas sauvee entre deux lancements.
- Un « ● » ambre dans la rangee-titre quand un reglage de la section est actif alors qu'elle est repliee (Auto symmetry : « Symmetry auto » ; Hue on beat : la case ; Breathing timing : Beats > 0), comme le point des masters (#378).

## Non-objectifs
- Aucun reglage n'est ajoute, retire ou renomme ; aucune cle ni valeur par defaut ne change (les scenes et presets se rechargent a l'identique).
- Masters, Live, Sound et Recall ne changent pas.
- Pas de sections repliables ailleurs (autres onglets : hors perimetre).

## Contraintes
- « Les boutons ne bougent pas » : largeurs fixes, sections en bas, aucune largeur ne depend de l'etat ouvert / ferme.
- Les tests de mise en page « reglages VJ (#250) » : la liste des onglets passe de 7 a 8 (`Masters, Live, Sound, Shape, Color, Recall, Display, Rec`).
- Ascenseur de l'onglet (#326) : chaque nouvel onglet utilise `new_tab` (zone defilante) comme Look.
- Lien avec #325 : les reglages de la symetrie auto sont deja ranges dans la section repliee, donc ses futurs reglages n'alourdissent pas Shape.

## Plan d'implementation
1. Test d'abord (GUI) : onglets `Shape` et `Color` presents et `Look` absent ; chaque curseur d'ancien Look existe encore (cles inchangees) ; une section repliee masque ses widgets, l'ouvrir ne decale pas les widgets du dessus ; le « ● » suit l'etat du reglage.
2. `fill_3` -> `fill_shape` (menu, curseurs, cases, section Auto), `fill_4` -> `fill_color` (curseurs, section Breathing timing, section Hue on beat) ; aide `fold(f, row, title, build, active)` dans `gui_vj.py`.
3. Mise a jour des tests de mise en page et des fiches (`docs/fonctions/scenes-vj.md`, `gui.md` si besoin).
4. Verification : `--pur`, groupe `gui`, puis la PR.

## Decisions mineures prises seul
- Noms **Shape** et **Color** (anglais, courts, comme #269) ; « Compo » / « Look » abandonnes.
- Le curseur Pixelate, Trails et Warp (cles `comp_*`) vont dans Shape : ils deforment l'image.
- Les sections ne sont pas sauvees entre deux lancements.
