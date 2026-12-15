# #328 : l'onglet Look est trop charge -> un seul onglet, trois blocs repliables

## Probleme
`new_tab("Look", lambda f: (fill_3(f), fill_4(f)))` empile deux blocs : 11 curseurs + 1 liste + 3 cases + 1 rangee de boutons radio (composition), puis 11 curseurs + 3 rangees de boutons radio + 1 case (couleur et mouvement). Environ 18 rangees dans un onglet : difficile a lire et a viser en direct, et la hauteur disponible est reglee par la poignee.

## Decision (David : « tous les reglages qui modifient le look en un seul onglet »)
**Un seul onglet Look** (7 onglets, comme aujourd'hui), reorganise en deux blocs titres, **Shape** et **Color**, que l'on replie d'un clic, avec les reglages rarement touches ranges dans des sections avancees repliees par defaut.

```
Look
v Shape
    Symmetry : Kaleidoscope
    Segments | Pixelate        Rotation | Trails        Warp | Intensity
    Center X | Center Y        Size | [ ] Logo outside symmetry
    [x] Symmetry auto   [ ] Segments on kicks
    > Auto symmetry settings            (Bars, Fade, Mesure / Drop seul / Jamais, Types...)
v Color
    Hue cycle | Audio hue      Breath overlay | Breath bg      Breath pulse | Transition
    (o) Fade  ( ) Zoom
    > Breathing timing                  (Period, Beats)
    > Hue on beat                       (case, rythme, mode, Step, Hue A / B)
```

Rangees visibles par defaut : Shape 7 + Color 4 (les 7 rangees de details sont dans trois sections repliees), au lieu de 18 aujourd'hui ; et on peut replier un bloc entier quand on ne s'en sert pas.

## Sections repliables
- Une petite rangee-titre « v / > Titre » (bouton plat, largeur de la rangee). Un bloc (Shape, Color) ou une section avancee. Les sections avancees sont toujours en BAS de leur bloc : les ouvrir ne decale que ce qui est dessous, jamais ce que l'utilisateur vise (regle « les boutons ne bougent pas »).
- Les widgets d'une section repliee existent toujours (masques par `grid_remove`) : leurs variables, leur suivi des automations (`auto_vars`) et leur etat grise restent justes.
- Par defaut : Shape et Color ouverts, sections avancees fermees. Etat memorise pour la session (`vj_ui["folds"]`), pas sauve entre deux lancements.
- Un « ● » ambre dans la rangee-titre quand un reglage de la section est actif alors qu'elle est repliee (Auto symmetry settings : « Symmetry auto » ; Hue on beat : la case ; Breathing timing : Beats > 0 ; un bloc replie : l'un de ses curseurs n'est pas a sa valeur d'origine), comme le point des masters (#378).

## Non-objectifs
- Aucun reglage n'est ajoute, retire ou renomme ; aucune cle ni valeur par defaut ne change (les scenes et presets se rechargent a l'identique).
- Les onglets Masters, Live, Sound, Recall, Display, Rec ne changent pas.
- Pas de sections repliables ailleurs (autres onglets : hors perimetre).
- Pas de reglage « repliee / ouverte » sauve entre deux lancements (suite possible si l'usage le demande).

## Contraintes
- « Les boutons ne bougent pas » : largeurs fixes, sections avancees en bas de leur bloc, aucune largeur ne depend de l'etat ouvert / ferme.
- Les tests de mise en page « reglages VJ (#250) » : la liste des onglets ne change pas.
- Ascenseur de l'onglet (#326) : l'onglet reste dans `new_tab` (zone defilante), comme aujourd'hui.
- Lien avec #325 : les reglages de la symetrie auto sont deja ranges dans une section repliee, donc ses futurs reglages n'alourdissent pas la vue d'ouverture.

## Plan d'implementation
1. Test d'abord (GUI) : onglet `Look` toujours seul ; blocs `Shape` et `Color` presents ; chaque curseur d'avant existe encore (cles inchangees) ; une section repliee masque ses widgets et l'ouvrir ne decale pas les widgets du dessus ; replier un bloc masque ses curseurs ; le « ● » suit l'etat du reglage.
2. `fill_3` et `fill_4` : aide `fold(f, row, title, build, active)` dans `gui_vj.py`, trois sections repliees (Auto symmetry settings, Breathing timing, Hue on beat) et deux blocs repliables (Shape, Color).
3. Mise a jour des tests de mise en page et des fiches (`docs/fonctions/scenes-vj.md`).
4. Verification : `--pur`, groupe `gui`, puis la PR.

## Decisions mineures prises seul
- Titres de blocs : **Shape** et **Color** (anglais, courts, comme #269).
- Pixelate, Trails et Warp (cles `comp_*`) vont dans Shape : ils deforment l'image.
- Blocs et sections non sauves entre deux lancements.
