# Types de halo holographique : liste avec images (#353)

Premier lot valide dans le chat le 2026-12-10 : les 2 types existants (renommes) + 5 nouveaux (Sonar, Neon, Rays, Echo, Prism).
Noms valides : « Contour » (halo actuel) et « Oval » (halo d'origine, #291).

## Intention

Un seul rendu de halo limite les scenes. Le halo devient une famille de types choisis dans une liste deroulante AVEC une vignette par type,
comme la liste « Champ » du stochastique (#229). Certains types ont un aspect et un fonctionnement tres differents des anneaux.

## Types du premier lot

Tous les types sauf Oval partent du meme champ que le halo actuel (distance au contour par jump flooding, `holo.frag`) : `v` = 1 contre le sujet,
0 a la portee, direction `toward` vers le sujet, `own` = densite du logo. Ils different par la facon de transformer ce champ en lumiere dans `post.frag`.

| Type | Valeur | Rendu | Reglage A | Reglage B |
|---|---|---|---|---|
| Contour | `contour` | anneaux irises qui suivent le contour (halo actuel, inchange) | - | - |
| Oval | `oval` | anneaux ovales centres (halo d'origine #291, inchange) | - | - |
| Sonar | `sonar` | UNE onde (ou quelques-unes) qui part du contour et s'eteint en s'eloignant ; pas de champ d'anneaux permanent | Waves (1 a 4) | Width |
| Neon | `neon` | tubes fins a distance croissante du contour : coeur blanc + lueur coloree | Tubes (1 a 5) | Gap |
| Rays | `rays` | rayons de lumiere partant du sujet (god rays) : flou radial de la couche logo module par des rais angulaires | Rays (6 a 48) | Length |
| Echo | `echo` | copies decalees et attenuees du sujet (images remanentes) qui tournent doucement autour de lui | Copies (2 a 8) | Spacing |
| Prism | `prism` | silhouette du sujet separee en rouge / vert / bleu (dispersion), franges colorees le long du contour | Split | Spin |

Rays, Echo et Prism lisent la couche logo (`u_logo`, deja liee a `post.frag`, mipmaps construites quand le halo est actif) : de 4 a 16 prises
de texture par pixel, seulement la ou `v > 0` (ou dans le rayon de decalage pour Echo / Prism). Sonar et Neon ne lisent que le champ (cout quasi nul).

## Architecture

- `core/halo_types.py` (Python pur, comme `core/sto_fields.py`) : `TYPES` = (valeur, nom affiche, numero dans le shader, description, nom du reglage A, nom du reglage B),
  `VALUES`, `DEFAULT = "contour"`, `index(value)`, `label(value)`, `describe(value)`, `names_ab(value)`, `ICON_SIZE = (48, 27)`, `ICON_DIR = "asset/halo_types"`,
  et les formules des types qui se calculent sans GPU (valeur reelle d'un reglage A / B, position de l'onde du Sonar, decalages des copies d'Echo) avec leur miroir GLSL (meme regle que `core/holo.py`).
- Reglage `holo_type` (liste, defaut `contour`) dans `core/params_schema.py` ; **remplace `holo_legacy`**. Deux reglages generiques `holo_a`, `holo_b` (0 a 1, defaut 0,5) dont le sens et le nom changent avec le type (pas de reglage par type dans la table).
- **Migration** : une scene ou un `gl_params.json` qui porte `holo_legacy = 1` et pas de `holo_type` lit `holo_type = "oval"` ; `holo_legacy = 0` donne `contour`. Meme mecanisme que la conversion des anciens `holo_react_*` (`core/params.py` / `core/routing.py`). La cle `holo_legacy` disparait de la table.
- `engine/render.py` : `holo_type == oval` = chemin legacy actuel (programme `holo_legacy.frag`, pas de jump flooding) ; tous les autres types : jump flooding + `holo.frag` comme aujourd'hui. Uniforms `u_holo_type` (numero), `u_holo_a`, `u_holo_b` envoyes a `post.frag`.
- `gl_shaders/post.frag` : `holo()` calcule la lumiere de base du type (a l'intensite 1), puis une **queue commune** applique le gain, le plafond de la lumiere lointaine (#240) et la compression des hautes intensites (#278) : tous les types ont le meme comportement aux fortes intensites. Oval garde sa propre formule (gelee). Deformation du fond, poussiere : communes a tous les types (curseurs Warp / Dust).
- GUI (`gui/gui_effects.py`) : la case « Halo d'origine » est remplacee par une liste « Type » avec vignettes (meme widget que `sto_field_menu`), puis deux curseurs dont les noms suivent le type (`holo_a` / `holo_b`) ; ils sont grises pour Contour et Oval. Les curseurs d'irregularite restent actifs pour tous les types sauf Oval. Libelles en anglais technique (`core/labels.py`, #269).
- Vignettes : `tools/make_halo_icons.py` (modele : `tools/make_sto_icons.py`) rend chaque type avec le vrai Renderer sur un sujet de reference ; fichiers `asset/halo_types/<valeur>.png`, embarques dans le portable.
- Full Randomizer : tire le type (Contour 50 %, chacun des 5 nouveaux 10 %, jamais Oval) et des valeurs de A / B.
- Securite GPU (`core/safety.py`) : cout du halo par type ; Rays, Echo et Prism comptes plus chers que Contour (a mesurer, valeur dans la fiche).

## Hors perimetre

- Sparks (particules), Arcs (arcs electriques) : passe de rendu a eux, second ticket.
- Aurora, Halftone, Holo grid, Corona : plus tard, une fois la structure en place (ajouter un type = une ligne dans la table, un cas dans `post.frag`, une vignette).
- Routage audio par reglage A / B : non (les routages existants du halo restent ceux d'aujourd'hui).
- Aucun changement du rendu de Contour et d'Oval.

## Verification

- Pur : table des types (valeurs uniques, defaut present, noms A / B, ordre), migration `holo_legacy` -> `holo_type`, formules (onde du Sonar, decalages d'Echo), le Randomizer ne tire jamais Oval.
- Rendu (`check_gl.py`) : Contour = image identique a aujourd'hui ; Oval = identique a #291 ; chaque nouveau type dessine un halo different des autres et du coupe ; hors portee (`v = 0`) aucune lumiere ; case coupee = image d'origine ; A / B changent l'image ; planche de preuves des 7 types.
- Non verifie automatiquement : aspect et cout reels sur le videoprojecteur avec la vraie musique, lisibilite des vignettes dans la vraie fenetre.