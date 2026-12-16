# #328 : l'onglet Look est trop charge -> un seul onglet, trois categories de reglages

## Probleme
`new_tab("Look", lambda f: (fill_3(f), fill_4(f)))` empile deux blocs : 11 curseurs + 1 liste + 3 cases + 1 rangee de boutons radio (composition), puis 11 curseurs + 3 rangees de boutons radio + 1 case (couleur et mouvement). Environ 18 rangees dans un onglet : difficile a lire et a viser en direct, et la hauteur disponible est reglee par la poignee.

## Decision (David)
**Un seul onglet Look** (« tous les reglages qui modifient le look en un seul onglet »), et un **tri de chaque bouton** en trois categories :

- **Necessaire** : visible en permanence.
- **Rarement utile** : range **en bas**, dans une section repliee par defaut.
- **Inutile** : **retire de l'interface** (la cle du reglage et son comportement dans le moteur ne changent pas : une ancienne scene qui l'utilisait se recharge a l'identique).

### Le tri
| Reglage | Categorie |
|---|---|
| Rotation, Pixelate, Intensity, Size | **rarement utile** (section « Shape settings ») |
| Center X, Center Y, Segments on kicks | **inutile** (retires) |
| Menu de symetrie, Segments, Trails, Warp, Logo outside symmetry, Symmetry auto | necessaire |
| Bars, Fade, Mesure / Drop seul / Jamais, Types... | section « Auto symmetry settings » (deja secondaire : on regle l'auto une fois) |
| Hue cycle, Audio hue, Breath overlay, Breath bg, Breath pulse, Transition et son style | necessaire |
| Period, Beats de la respiration | section « Breathing timing » |
| Teinte au rythme (case, rythme, mode, Step, Hue A / B) | section « Hue on beat » |

```
Look
v Shape
    Symmetry : Kaleidoscope
    Segments | Trails          Warp | [ ] Logo outside symmetry
    [x] Symmetry auto
    > Shape settings              (Rotation, Pixelate, Intensity, Size)
    > Auto symmetry settings      (Bars, Fade, Mesure / Drop seul / Jamais, Types...)
v Color
    Hue cycle | Audio hue      Breath overlay | Breath bg      Breath pulse | Transition
    (o) Fade  ( ) Zoom
    > Breathing timing            (Period, Beats)
    > Hue on beat                 (case, rythme, mode, Step, Hue A / B)
```

Rangees visibles a l'ouverture : Shape 3, Color 4 (au lieu de 18) ; on peut aussi replier un bloc entier quand on ne s'en sert pas.

## Sections repliables
- Une petite rangee-titre « v / > Titre » (bouton plat, largeur de la rangee) : les deux blocs (Shape, Color) et les quatre sections. Les sections sont toujours en BAS de leur bloc : les ouvrir ne decale que ce qui est dessous, jamais ce que l'utilisateur vise (regle « les boutons ne bougent pas »).
- Les widgets d'une section repliee existent toujours (masques par `grid_remove`) : leurs variables, leur suivi des automations (`auto_vars`) et leur etat grise restent justes.
- Par defaut : Shape et Color ouverts, les quatre sections fermees. Etat memorise pour la session (`vj_ui["folds"]`), pas sauve entre deux lancements.
- Un « ● » ambre dans la rangee-titre quand un reglage de la section n'est plus a sa valeur d'origine (ou, pour Auto symmetry settings, quand « Symmetry auto » est coche ; pour Hue on beat, quand sa case est cochee ; pour Breathing timing, quand Beats > 0) alors qu'elle est repliee, comme le point des masters (#378).

## Retrait des trois reglages inutiles
- Plus de curseur Center X / Center Y ni de case « Segments on kicks » dans l'onglet.
- `comp_cx` / `comp_cy` n'ayant plus de curseur, ils perdent leur courbe d'automation (113 -> 111 courbes) : ils rejoignent `NON_AUTOMATABLE` avec leur raison. Le moteur les lit toujours (centre 0,5 par defaut).
- `comp_seg_kick` reste lu par le moteur et remis a 0 par la panique ; sans case, il ne change que pour une ancienne scene qui l'avait cochee.

## Non-objectifs
- Aucun reglage n'est ajoute ni renomme ; aucune cle ni valeur par defaut ne change.
- Les onglets Masters, Live, Sound, Recall, Display, Rec ne changent pas.
- Pas de sections repliables ailleurs ; pas de memorisation entre deux lancements (suite possible).

## Contraintes
- « Les boutons ne bougent pas » : largeurs fixes, sections en bas de leur bloc, aucune largeur ne depend de l'etat ouvert / ferme.
- Les tests de mise en page « reglages VJ (#250) » : la liste des onglets ne change pas.
- Ascenseur de l'onglet (#326) : l'onglet reste dans `new_tab` (zone defilante).
- Lien avec #325 : les reglages de la symetrie auto sont deja dans une section repliee.

## Plan d'implementation
1. Test d'abord (GUI) : onglet `Look` toujours seul ; blocs et sections presents, etats par defaut ; plus de Center X / Y ni de « Segments on kicks » ; tous les autres curseurs existent encore ; ouvrir une section ne decale pas ce qui est au-dessus ; replier un bloc masque ses curseurs ; le « ● » suit l'etat du reglage. Tests purs : 111 courbes, `comp_cx` / `comp_cy` exclus avec leur raison.
2. `fold(...)` dans `gui_vj.py`, `fill_3` / `fill_4` reorganises en `fill_shape` / `fill_color` avec leurs sections (les textes des infobulles ne changent pas).
3. Fiches (`docs/fonctions/scenes-vj.md`, `logo.md`).
4. Verification : `--pur`, groupe `gui`, puis la PR.

## Decisions mineures prises seul
- Titres de blocs : **Shape** et **Color** (anglais, courts, comme #269).
- Pixelate, Trails et Warp (cles `comp_*`) restent dans Shape : ils deforment l'image ; Trails et Warp sont visibles, Pixelate est range avec les rarement utiles comme demande.
- Les reglages de la symetrie auto restent dans leur section (pas classes « necessaire »).
