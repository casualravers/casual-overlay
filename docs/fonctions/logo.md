# Logo (texte, video, halo, fonte, cellules, effets par couche, noise, automations)

Fiche de [CLAUDE.md](../../CLAUDE.md) (issue #132 : detail deplace tel quel). Fichiers : engine/render.py (render_text, load_logo, logo_layout, Renderer), engine/video.py (LogoVideo), core/textcycle.py, core/schedule.py, core/automation.py, gl_shaders/scene.frag (logo_at), gl_shaders/holo.frag, gl_shaders/post.frag (layer_fx, holo).

- **Texte a incruster** (source `text`, `--text`, GUI : Source > Texte) : `render_text()`
  dessine le texte avec Pillow (plusieurs lignes, police, couleur, alignement), le
  premultiplie comme un PNG (`_premultiplied`, plafond 2048 px) avec une marge transparente de
  0,18 x la taille (le contour lumineux n'est pas coupe), puis `Renderer.set_logo(..., "text")`
  : **tout le reste du logo s'applique** (position, opacite, pulsation, tremblement, contour).
  Differences : la taille du texte est sa **hauteur** (`logo_layout(fit="height")`, reduite si
  elle depasse la largeur), pas un carre englobant qui ecraserait une ligne. La texture n'est
  regeneree que si `logo_signature()` change (texte, police, couleur, alignement, source),
  donc taper est immediat et bouger/redimensionner ne coute rien. Polices : `TEXT_FONTS`
  (14 polices Windows courantes, seules les installees sont proposees), ou un .ttf/.otf par
  chemin ; police introuvable -> repli sur la police integree de Pillow (un texte doit toujours
  s'afficher). Piege : `multiline_textbbox` renvoie des **flottants** pour un texte sur
  plusieurs lignes (et des entiers pour une ligne), d'ou `floor`/`ceil` avant de creer l'image.
- **Textes en rotation** (`core/textcycle.py`, pur, temps et kicks injectes ; reglages `logo_texts` (un texte par ligne, `\\n` = retour a la ligne) et `text_bars` (1 a 16 mesures, 4 par defaut), portee `look` : presets overlay et scenes ; etats `text_idx` et `text_fade`, portee `state`) : sous le texte principal, la zone « Textes suivants » ; la boucle est le principal puis chaque ligne. `TextCycle.update(now, beats, count, bars, tempo, bpm)` rend (indice, fondu) : `BarTimer` compte N mesures de 4 kicks (repli au temps sans kick, au moins 8 s), puis le logo s'efface en 0,2 s, le texte change, il revient en 0,2 s. Tout tourne dans la boucle GL (`engine/projection.py`, avant `apply_logo_request`) : fonctionne sans GUI ; `logo_signature` prend `text_at(principal, logo_texts, text_idx)` donc la texture n'est regeneree qu'a chaque changement ; `text_fade` multiplie la presence de l'overlay dans `Renderer.draw`. Le champ du texte principal n'est jamais modifie par la rotation ; hors source Texte la rotation est suspendue (fondu 1). Le planning continue de poser le texte principal. **Full Randomizer** : le champ « texte » accepte plusieurs textes separes par `|` (`randomizer.texts_list`), un tirage en choisit un (memoire de recence comme les fichiers de la banque). `check_gl.py` : `check_textcycle` (pur, dans `PURES`).
- **Planning du texte** (`core/schedule.py`, pur, heure injectee ; reglages `sched_on` / `sched_lines`, portee `device` : sauves, jamais dans les presets ni les scenes) : dans la source Texte, la case *Suivre le planning* et une zone « une ligne par passage » (`22:30 NOM DU DJ`, `23h30 - NOM`, `\\n` = retour a la ligne).
  Toutes les 5 s (`gui_logo.sched_tick`) le passage en cours est cherche ; quand il CHANGE, la source passe en Texte et le texte est pose (une fois : taper a la main entre deux passages n'est pas ecrase). Les heures avant 18 h comptent apres minuit (`DAY_START`). Une ligne invalide est ignoree.
- **Logo anime** (source `video`, `--logo-video`, `--logo-key`, GUI : Source > Video) : un second ffmpeg
  (`LogoVideo`, `logo_video_command`) decode le fichier **en boucle** (`-stream_loop -1`) a sa cadence
  native (`-re`) en rawvideo **rgba** vers un pipe a gros tampon (`spawn_big_pipe`, factorise avec
  `spawn_producer`) lu par un `FrameReader` (latest wins) ; `Renderer.draw` reecrit la texture du logo
  depuis le fil GL a chaque nouvelle image (`upload_to`). Taille decodee plafonnee a 960 px (`ffprobe`
  pour la connaitre avant le lancement). Tout le reste du logo s'applique (position, taille en mode
  "boite", opacite, pulsation, tremblement, contour).
  - **Detourage** : il faut un canal alpha dans le fichier (WebM VP9/VP8 avec alpha, MOV ProRes 4444,
    GIF, APNG, WebP anime) ou `--logo-key #00ff00` (filtre `colorkey`, similarite 0,3 / fondu 0,1 fixes)
    pour un MP4 a fond uni. Sans l'un ni l'autre le rectangle entier est opaque.
  - Piege : le decodeur vp9 **natif** d'ffmpeg ignore l'alpha des .webm ; `-c:v libvpx-vp9` (ou
    `libvpx` pour vp8) est force avant `-i`.
  - Alpha **droit** (non premultiplie) dans la texture : `u_logo_straight` fait premultiplier dans
    `logo_at()` (scene.frag), sinon halo sombre. Pas de mipmaps (la texture change a chaque image).
  - Une video morte sans image (codec absent, fichier corrompu) : message dans le statut, logo retire.
    Changer de source arrete le ffmpeg (aucun processus residuel). La signature du logo
    (`logo_signature`) contient fichier + couleur de detourage : les changer relance le decodage.
  - Non automatisable dans la GUI quand la source video est affichee (le curseur "Taille" partage la
    variable de celui de l'image, dont c'est lui qui porte la case `~`).
- Logo : alpha **premultiplie** cote CPU (`load_logo`) et dans le shader, sinon halo sombre
  aux bords ; mipmaps + anisotropie. `logo_layout()` (fonction pure) calcule le rectangle et
  garantit que pulse/jitter ne le sortent jamais du cadre.

### Halo holographique (`holo_*`, touche C)

Lumiere irisee a **grande portee** qui **deforme le fond** autour du logo (image, texte ou video) et y
traine de la poussiere d'etoiles ; **le logo reste intact**. Il remplace un premier "halo chrome" (relief
du logo + faux studio reflechi, ajoute en lumiere juste autour des traits) juge "completement flou" : il
etalait de la lumiere sur un logo a traits fins et n'avait qu'une portee de quelques pixels.
Trois passes, toutes dans le post-traitement :
1. **Champ** (#240 : `holo_jfa.frag` + `holo.frag`, **basse resolution**, 1/4 de l'ecran, `HOLO_DOWNSCALE`, RGBA16F) : **distance au contour** de la couche
   logo par **jump flooding** (graines = texels ou l'alpha moyenne sur 4 x 4 pixels depasse `SEED_ALPHA`, deux textures RG16F de ping-pong lues sans filtrage,
   passes de pas 2^k decroissant puis une passe de correction : `core.holo.jfa_steps`). `holo.frag` en tire `v` (formules pures dans `core/holo.py`, **repliquees**
   en GLSL) : **portee** `halo_range` = `holo_reach` x 0,9 x racine de l'aire du logo (rapport largeur / hauteur plafonne a 3 : une ligne de texte plein cadre
   garde une portee raisonnable), bornee a 0,10-0,60 hauteur d'ecran ; **anneaux = copies exactes du contour** pres du sujet, **arrondi progressif** vers un
   cercle au-dela de 0,2 x portee (total a 2,7 x portee : `round_blend`, `ring_distance`), `v = 1 - distance / portee` (1 contre le sujet, 0 a la portee).
   Plusieurs formes (deux mots, logo a trous) : le champ est celui de leur union, sans cas particulier ; couche vide = aucune graine = pas de halo. Sortie :
   `r` = `v`, `gb` = direction unitaire vers le sujet (espace uv), `a` = densite locale du logo (flou ~10 px a 720 p, inchangee). **Pourquoi pas le flou a
   7 echelles d'avant** : loin du sujet, les gros flous efface sa forme, les lignes d'egale valeur devenaient des cercles / ellipses, et l'intensite (qui
   multiplie la lumiere des franges) les mettait en avant : a forte intensite le halo « s'ellipsifiait » et perdait la forme du sujet (texte, video, logo).
   Cout mesure en 1920 x 1080 (Radeon integre) : +3,9 ms, le meme qu'avant (la construction des mipmaps de la couche domine).
2. **Portee** (`holo_reach`) : multiplie la portee `Dmax` ci-dessus (plus de homothetie du champ, plus de fondu radial fixe : il coupait les formes
   allongees en ellipse). `u_holo_center` ne sert plus qu'au centre du cercle de l'arrondi lointain et a la derive de la poussiere.
3. **Application** (`post.frag`, `holo()`) : deformation du fond = deplacement le long du gradient modules par
   une onde `sin(v*24 - phase)` (ondes concentriques qui partent du logo) + dispersion spectrale (rouge
   pousse plus loin que bleu) dans `layer_fx(..., disp)` ; lumiere = palette irisee (franges sur les courbes
   de niveau, teinte = distance + direction + temps, **sans `atan`** : sa coupure d'angle faisait une
   couture de teinte) ; poussiere d'etoiles sur une **grille polaire** centree sur le logo qui derive vers
   l'exterieur, coeur etire le long du rayon (traine). Le logo est pose par-dessus, jamais deforme par ceci.
   `field.a` eteint lumiere, deformation et poussiere **dans** le logo : avec le PNG a traits fins du
   depot, sinon le halo se voyait a travers ses trous et le rendait illisible.
   **Plafond de la lumiere lointaine** (#240, `core.holo.light_gain`) : l'intensite effective `u_holo_light x u_holo` (donc aussi le kick via `holo_react`) vaut `min(I, 1) + (I - min(I, 1)) x smoothstep(0, 0,85, v)` : jusqu'a 1 rien ne change ; au-dela le surplus ne s'applique que pres du sujet, la lumiere de la portee reste a celle de l'intensite 1 (x2,1 proches contre x1,16 lointains mesure a l'intensite 3). La deformation et la poussiere ne sont pas plafonnees. **Hautes intensites** (#278, core.holo.halo_extra / ringe_power / halo_light, miroir dans post.frag) : au-dela du gain 1 la lumiere ne sature plus en blanc : franges plus creusees (puissance 3 -> 5), couleur plus saturee (x1,4 de l'ecart a la luminance), puis genou doux sur le canal le plus fort (teinte conservee, 1 -> 0,6 de genou des que le surplus atteint 0,25). Tout est nul jusqu'au gain 1 (scenes existantes identiques) ; la mesure de rendu a l'intensite 3 donne x1,88 pour les anneaux proches (x2,1 avant).

**Types de halo** (#353, liste « Type » avec vignette en tete des reglages du halo, reglage `holo_type`, defaut `contour` ; `core/halo_types.py` = la table et les formules, miroirs du shader). Sept types : **Contour** (le halo actuel : anneaux irises qui suivent le contour), **Oval** (le halo d'origine #291, ex-case « Halo d'origine » : `gl_shaders/holo_legacy.frag` = l'ancien `holo.frag` du commit `4ad3246` tel quel, champ par mipmaps, pas de jump flooding, lumiere sans plafond ni compression ; **mesure** : identique image pour image au rendu du vrai commit aux intensites 1 et 3), puis cinq nouveaux qui partent du MEME champ que Contour (jump flooding + `holo.frag`) et ne changent que la lumiere de `post.frag` : **Sonar** (une a trois ondes qui partent du contour et s'eteignent), **Neon** (1 a 5 tubes fins a distance croissante du contour), **Rays** (rais : flou radial de la couche logo module par des rais angulaires, 12 lectures), **Echo** (2 a 8 copies decalees et attenuees du sujet sur un cercle qui tourne), **Prism** (spectre en 6 bandes le long du contour : la silhouette lue a 6 decalages vers le sujet). Deux reglages generiques `holo_a` / `holo_b` (0 a 1, defaut 0,5) dont le nom et le sens suivent le type (`halo_types.names_ab` : Waves / Width, Tubes / Gap, Rays / Length, Copies / Spacing, Split / Spin) ; grises pour Contour et Oval. Les nouveaux types passent par la meme queue que Contour (gain, plafond de la lumiere lointaine #240, compression #278) et sont masques hors de la portee (`smoothstep(0, 0.1, v)`). Deformation du fond, poussiere, irregularites (sauf Oval) et routages marchent pour tous. **Migration** : `holo_legacy` (#291) est retire ; une scene ou un fichier qui le portait lit `holo_type = oval` (1) ou `contour` (0) (`halo_types.migrate_legacy`, appele par `coerce_params`). **Vignettes** : `asset/halo_types/<type>.png` (48 x 27), `python tools/make_halo_icons.py [--planche fichier.png]`, a relancer si un type change ; embarquees dans le portable. **Randomizer** : Contour une fois sur deux, chaque nouveau type un dixieme, jamais Oval. **Cout GPU** (`core/safety.py`, `HALO_TYPE_EXTRA_MS`, mesure 1080p sur AMD integre, au-dessus de Contour) : Sonar +0,15 ms (nul), Prism +0,75, Rays +0,6, Neon +1,1, Echo +2,1 ms. Ajouter un type = une ligne dans `halo_types.TYPES`, une fonction `halo_*` et un cas dans `holo()` de `post.frag`, ses formules dans `core/halo_types.py` + tests, une vignette. Piege : l'ancien shader d'Oval est GELE, une correction du halo actuel ne le touche pas.

**Huit types de plus (#363)** : Sparks (etincelles qui s'echappent du contour), Arcs (arcs electriques), Aurora (rideaux de lumiere), Halftone (trame de points), Holo grid (grille qui epouse le contour), Corona (flammes solaires), Smoke (fumee), Glitch (bandes decalees cyan / magenta), soit quinze types. Memes regles que les cinq de #353 : ils lisent le champ de Contour (v = 1 contre le sujet, 0 a la portee), passent par la meme queue (gain, plafond, compression), sont masques hors de la portee, et ont deux reglages A / B nommes (`halo_types.names_ab` : Density / Speed, Arcs / Jitter, Bands / Sway, Dots / Contrast, Cells / Line, Flares / Length, Puffs / Rise, Slices / Shift). **Ecart a la spec #353** : Sparks et Arcs sont dessines dans `post.frag` a partir du champ (cellules de particules, filaments angulaires), pas dans une passe de rendu a part : une passe de plus aurait coute un FBO et une copie pour un resultat identique. Glitch garde toujours sa bande du milieu decalee (sinon, a certaines phases, aucune bande ne croise le sujet et le halo disparait). **Randomizer** : Contour environ une fois sur quatre, les quatorze autres (hors Oval) un vingtieme chacun. **Cout GPU** (`HALO_TYPE_EXTRA_MS`, 1080p, AMD integre, au-dessus de Contour, bruit de mesure d'environ 0,4 ms retire) : Halftone et Holo grid +0,5, Sparks +0,6, Corona +0,8, Glitch +0,9, Smoke +1,1, Aurora +1,2, **Arcs +2,9** (le plus cher). **Les vignettes** (`tools/make_halo_icons.py`) sont regenerees pour les quinze types. Test : `check_halo_types` (formules, bornes, Randomizer, securite GPU, vignettes) et `check_holo_contour` (chaque type dessine un halo different, rien hors de la portee, A / B changent l'image). Non verifie en vrai : l'aspect a l'ecran en mouvement (la planche est une image fixe) et la comparaison avec la maquette.

**Deformation et poussiere des formes propres (retour d'essai de #371)** : avec leurs valeurs par defaut (1), la deformation du fond et la poussiere d'etoiles lisaient le champ de distance au contour pour TOUS les types, donc elles redessinaient autour de chaque forme le meme nuage holographique que Contour (invisible dans les rendus de preuve, qui les mettaient a 0). Maintenant `holo()` calcule `shape` (force locale de la lumiere du type, `max(hl)`) et, pour Rays, Echo, Prism et les huit formes propres (`own_fx`), la poussiere ne vit que la ou le type est lumineux (`(0,25 + 0,75 shape) x smoothstep(0, 0,2, shape)`) et la deformation devient une lentille locale (`sin(phase + 8 shape) x shape`), au lieu de l'enveloppe du champ. Contour, Sonar, Neon et Oval gardent leur nuage et leurs ondes (leur enveloppe EST le contour). **Echo et Prism changent donc d'aspect quand la poussiere ou la deformation sont actives** (images identiques a 0). Tests : `check_holo_contour` (« poussiere » et « deformation » : moins de 10 % des pixels de poussiere / deformes hors de la lumiere du type, mesure sur un fond raye pour la deformation).

**Formes propres (#371)** : avant, tous les types sauf Oval sortaient de la meme enveloppe (le champ de distance au contour, masque `smoothstep(0, 0.1, v)`) et ne differaient que par leur texture. Maintenant **Rays et les huit types de #363 tracent leur forme depuis la BOITE du sujet** : `engine/render.py` pose `u_holo_box` (demi-boite en hauteurs d'ecran, x corrige de l'aspect) et `u_holo_range` (la portee du champ, `core.holo.halo_range`) ; `post.frag` en tire `halo_d` (vecteur depuis le centre), `halo_bd` (distance a la boite) et `halo_env` (rien au-dela de la portee), et le masque du champ ne s'applique plus qu'a Contour, Sonar, Neon, Echo et Prism (le dispatch teste `own`). **Formes** : Rays = eventail de coins pleins evases qui partent de la boite ; Sparks = particules qui partent des deux extremites horizontales et s'eloignent presque a l'horizontale (boucle de 8 a 24 particules, limitee a deux zones de l'ecran, sinon +10 ms) ; Arcs = filaments zigzags qui jaillissent de points du bord de la boite ; Aurora = 2 a 6 rubans ondules qui traversent le cadre ; Halftone = trame de points serree le long de la boite ; Holo grid = grille sur la boite elargie, qui s'efface vers l'exterieur ; Corona = anneau elliptique de fins rais ; Smoke = bulles translucides (une cellule sur deux) ; Glitch = le sujet lu decale par bandes, sans lueur de fond. **Inchanges, image pour image** (verifie avant / apres a deux intensites) : Contour, Oval, Sonar, Neon, Echo, Prism. **A noter** : une scene sauvee avec Rays change d'aspect (seul type d'avant cette session touche). **Cout GPU** remesure (`HALO_TYPE_EXTRA_MS`) : Sparks +1,6 ms, Arcs +2,2 (le plus cher), les autres de +0,4 a +1,0. Test : `check_holo_contour` (silhouette de chaque type redessine : recouvrement < 85 % avec n'importe quel autre type, mesure : au pire 73 % pour Holo grid ; la forme suit le sujet quand il bouge ou grandit). Les vignettes sont regenerees ; reglages de vignette propres : Sparks (1, 0,5), Arcs (1, 0,8), Glitch (0,3, 1) ; seuil de remplissage du test #361 abaisse a 10 %. Non verifie : la ressemblance avec la maquette (a juger a l'oeil) et le rendu en mouvement au videoprojecteur.

**Sparks, naissance (#374)** : les particules etaient nees a 92 % de la demi-largeur de la boite, donc SOUS le sujet : le halo n'etant jamais dessine dans le sujet (`open_`), elles sortaient coupees, et en Cartoon leurs paliers concentriques rendaient la coupure tres visible ; leurs lueurs s'additionnaient aussi en gros blobs. Maintenant elles naissent a `box.x + 0,035` (a l'exterieur, avec une marge superieure a leur lueur), apparaissent en fondu (`smoothstep(0, 0,18, age)`) et se combinent par `max` et non par somme. Test `Sparks` : aucun pixel eclaire dans les 8 px autour du sujet, en Holo, Cartoon et Pastel, a 20 phases (2 200 pixels avant le correctif). Arcs, Corona et Rays partent aussi de la boite mais ne sont pas des particules : leur naissance au bord du sujet est voulue (verifie sur les rendus de preuve). Vignette de Sparks regeneree.

**Style de texture du halo (#364)** : un axe a part du type. `holo_style` = `holo` (defaut, le rendu irise actuel, **image pour image identique** : mesure sur les quinze types a deux intensites, 30 images identiques au rendu d'avant), `cartoon` (aplats nets, colores, contour sombre) ou `pastel` (aplats doux et clairs). Six curseurs, actifs seulement hors Holo : `holo_levels` (2 a 8 paliers), `holo_edge` (nettete du bord entre paliers), `holo_outline` (contour sombre), `holo_sat` (multiple de la saturation du style), `holo_spread` (variete des teintes : 0 = une couleur, 1 = tout le cercle), `holo_hue` (teinte de base). **Un seul endroit** : `halo_texture()` de `gl_shaders/post.frag`, appelee sur la lumiere du type APRES gain, plafond et compression, avant `light = hl * open_` : la forme reste celle du type, les quinze types en profitent (et les futurs). Principe : la force de la lumiere (`1 - exp(-1,4 x)`, miroir `core.halo_types.style_level`) est posterisee en paliers plats ; la couleur est celle du palier (teinte = `holo_hue` + `holo_spread` x numero du palier, qui derive doucement avec le temps) ; le contour est de la **lumiere retiree** au bord des paliers (bornee a `STYLE_OUTLINE_MAX` = 0,35 : le fond s'assombrit, jamais de noir plein). Par defaut le halo est de la lumiere ADDITIONNEE au fond (sur un fond clair elle sature : l'aplat se lave). **Opacity** (`holo_fill`, 0 a 1, defaut 0 = rien ne change, #368) fait remplacer le fond par l'aplat : `holo()` sort une couverture `cov` (couverture du palier x `u_holo_fill` x `open_`, donc jamais dans le sujet) et `main()` compose `fond x u_bg_level x (1 - cov) + lumiere` ; a 1 le fond ne se voit plus sous le halo, le contour sombre reste. Sans effet en style Holo et pour Oval (l'uniform est force a 0). Mesure : sur un fond clair, le Cartoon additif est blanchi (planche de preuve) et l'opaque garde ses couleurs ; test `aplat opaque` (memes pixels sur fond clair et sombre a 1, fond visible a 0). **Oval n'a pas de style** (halo d'origine gele). `engine/render.py` pose `u_holo_style` (0 pour Oval), `u_holo_levels`, `u_holo_edge`, `u_holo_outline` (deja x 0,35), `u_holo_sat` (base du style x curseur : cartoon 0,9, pastel 0,4), `u_holo_spread`, `u_holo_hue`. GUI : liste « Style » sous les reglages A / B du type, puis les six curseurs (Levels, Edge, Outline, Saturation, Spread, Hue), grises en Holo et pour Oval (`gl_gui`, `gates`). **Cout GPU** : `HALO_STYLE_EXTRA_MS` = +0,4 ms (mesure 1080p sur cinq types : +0,3 a +0,7). Le Randomizer ne change jamais le style. Test : `check_halo_types` (table, plages, ancienne scene = Holo, miroir du shader), `check_holo_contour` (Holo identique avec ou sans les curseurs, differences par type, Oval intact, coins et halo coupe inchanges, chaque curseur change l'image, 2 paliers = deux aplats), `check_gui` (grisages). Non verifie : l'aspect a l'ecran en mouvement et la ressemblance avec la maquette (a juger a l'oeil).
Teinte : palette irisee **tres metallique, peu saturee, un peu terne** (`HOLO_METAL` 0,70 = part de reflet
d'acier froid qui vire au champagne, `HOLO_SAT` 0,62, `HOLO_DULL` 0,86, constantes en tete de `holo_palette`
dans post.frag). Poussiere : **fluide de grains minuscules** : trois couches de grains de 3 a 8 px a 720 p
(coeur doux, quasi ronds) dont la densite suit des voiles lents qui ondulent et derivent (`flow`), plutot que
des etoiles isolees.
Reglages : `holo_on`, `holo_intensity` (lumiere) 1, `holo_reach` 1,3 (1 = ~1,5 x la taille du logo),
`holo_warp` 1, `holo_dust` 1, `holo_speed` 0,15, `holo_react` **0** (defaut : non audioreactif ; > 0 =
intensite et deformation au kick, animation acceleree par les basses). `u_holo` = interrupteur x reaction,
`u_holo_light` = intensite : **deformation et poussiere sont independantes de l'intensite** (un test a
revele qu'a intensite 0 tout s'eteignait). La phase est **integree** (`_holo_t`), comme celle du motif.
**Automation et reaction par reglage (#247)** : les cinq curseurs (`holo_intensity|reach|warp|dust|speed`) ont une courbe d'automation (`AUTOMATION_SPECS`,
**coupee par defaut**, plage = celle du curseur). Chacun a aussi sa reaction audio : une ligne de routage `lg_holo_<nom>` (source `rt_`, dosage `rg_` ;
`READS` = basses). **#259 : la pastille de cette ligne est a DROITE de son curseur, comme les effets** (plus de case « Reactions par reglage », plus de
curseurs « au son » : le reglage `holo_react_<nom>` n'existe plus, son role est le **dosage** de la pastille). **Defaut propre a la ligne** (`Route.default`,
`core/routing.py`) : « Rien » pour les six lignes du halo (aucune reaction tant qu'on n'a pas choisi, rendu d'avant), « herite » pour toutes les autres ;
ligne par defaut = sautee dans `Renderer.draw` (aucun calcul). Valeur effective = `core.holo.react_value(cle, base, niveau)` = `base x (1 + niveau x K)`,
`niveau` = composante basses de la ligne, dosage compris, K = 1 (intensite, deformation, poussiere, irregularite), 0,5 (portee), 3 (vitesse), bornee a la
plage du curseur sauf la vitesse ; calculee sur la copie `p` (apres le master des effets), avant les uniforms. S'ajoute a `holo_react` (reaction generale,
inchangee, son curseur + sa pastille). La ligne est grisee quand le halo est coupe ou quand SON reglage vaut 0 (`VEC_GATES`). Les lignes sont aussi dans l'onglet
Routage. **Migration** : `routing.migrate_halo_reactions`, appelee par `coerce_params` (fichier de reglages, presets, scenes, reprise), convertit un ancien
`holo_react_<nom>` > 0 en source (celle deja choisie, sinon « Comme la couche ») et dosage `reaction x ancien dosage` (borne 2), le retire sinon.
Specs : docs/plans/2026-11-27-halo-automation-routage-247-design.md, docs/plans/2026-11-27-halo-pastilles-259-design.md.

**Curseurs moins sensibles (#260)** : l'usage mesure (116 valeurs de presets et scenes) tenait dans les 20 a 40 % de la course. `holo_speed` a une plage **0..0,5** (table,
curseur, automation ; defaut 0,15 = 30 % de la course ; une ancienne valeur au-dela est ramenee a 0,5 par `coerce_params`). Intensite, portee, deformation, poussiere
et irregularite gardent leur plage (les valeurs sauvees, jusqu'a 2,75, restent valides) mais leur curseur a une **reponse en puissance 2** (`curve` dans `gui/gl_gui.py`,
voir gui.md) : 1,5 sur 0..3 est a 71 % de la course (50 % avant), le defaut 1 a 58 % (33 % avant). Laisses lineaires : vitesse des irregularites, « Reaction audio »
generale, dosages des pastilles. Spec : docs/plans/2026-11-27-halo-curseurs-260-design.md.

**Irregularites des anneaux (#256)** : les anneaux sont les courbes de niveau de `v` (parfaitement lisse : trop « dessin a la regle »). `holo.frag` ajoute a `v`
un bruit de valeur 3D (position x `WOBBLE_FREQ`, **`v` x `WOBBLE_RING_K` en 3e axe** : chaque anneau voit une tranche differente, donc sa propre
deformation, sans coupure ; le temps fait deriver la tranche et la position) : `v' = v + irregularite x WOBBLE_AMP x masque(v) x bruit`
(`core.holo.wobble_v`, memes constantes que le shader). Fait une seule fois a basse resolution (1/4 d'ecran) : deformation, franges, enveloppe et poussiere
suivent le meme `v'`, `post.frag` ne change pas. Le masque `wobble_mask` s'eteint a la portee (`v` = 0, pas de bord franc) et pres du sujet (`v` > 0,8 :
son contour reste fidele, #240). Reglages `holo_wobble` (0..1, defaut **0** = anneaux parfaits, scenes existantes inchangees) et `holo_wobble_speed`
(0..2, defaut 1 ; 0 = figees ; temps propre `Renderer._holo_wt`, independant de `holo_speed`, sans modulo : un saut serait visible). Automatisables (coupes par
defaut). Reaction au son : ligne `lg_holo_wobble` (pastille a droite du curseur, #259 ; K = 1, plafonnee a 1 ; **elle multiplie l'irregularite : a 0 elle reste a 0**).
Amplitude et frequence choisies a l'oeil sur une capture (0,35 = discret, 0,8 = net sans etre brouillon), a revoir sur le projecteur. Spec :
docs/plans/2026-11-27-halo-irregularite-256-design.md.

**Irregularite poussee, circulation vers l'exterieur (#263)** : `holo_wobble` va de **0 a 3** (table, curseur a reponse en puissance 2, automation, plafond de la reaction au son
`REACT_MAX`). Jusqu'a 1 : l'amplitude et les frequences de #256 (verifie pixel a pixel contre `main` a `t = 0`, image et champ identiques) ; de 1 a 3 (`e = (a - 1) / 2`) :
amplitude croissante (`core.holo.wobble_amp` : `WOBBLE_AMP x (min(a, 1) + WOBBLE_EXTRA x e)`, jusqu'a x3 ; les lignes de niveau se plient, fusionnent, se separent),
**deformation du domaine** du bruit (`WOBBLE_WARP x e` : marbrure, tourbillons) et **seconde octave** (frequence double, poids 0,5 e) ; cout nul quand a <= 1 (branche `e > 0`).
**Circulation** : le temps avance le 3e axe du bruit (`z = v x WOBBLE_RING_K + WOBBLE_FLOW x t`, v decroit vers la portee) : les irregularites passent d'un anneau au suivant
vers l'EXTERIEUR (~un anneau toutes les 2,5 s a la vitesse 1, `WOBBLE_FLOW` 0,9) ; la translation ecran fixe de #256 est supprimee ; `WOBBLE_TIME` vaut 1 (secondes de bruit par
seconde a la vitesse 1). Pas de modulo ni de periode (bruit de valeur 3D ; float32 tient des heures). Mesures (`check_holo_flux`, texels du champ a 1/4 de l'ecran) : decalage
de la perturbation de +3 vers l'exterieur en 0,6 s ; champ a t + 1 / 10 / 30 / 60 / 600 s toujours different ; deformation moyenne x2,2 a 3 par rapport a 1. Contour du sujet
(`wobble_mask`) et logo inchanges. A regler a l'oeil : flux, amplitude, marbrure (capture a 0 / 1 / 2 / 3 : discret, organique, liquide irise, marbre brise). Hors perimetre : la
deformation du fond reste radiale (pas perpendiculaire aux anneaux tres deformes). Spec : docs/plans/2026-11-28-halo-psy-263-design.md.
- Additif : la lumiere ne fonce jamais le fond, mais la **deformation** se voit aussi sur un fond sombre.
- Plus de marge transparente sur les textures du logo (l'ancien `LOGO_PAD`) : elle n'avait de sens que
  pour le chrome, et le logo retrouve exactement son echantillonnage d'avant.
- Actif par defaut ; `check_gl.py` le coupe pour les comparaisons de pixels
  (`DEFAULT_PARAMS["holo_on"] = 0`) et `check_holo()` le rallume. GUI : case "Halo holographique" et ses
  six curseurs dans l'onglet "Aura du logo".

### Fonte acide du logo (`melt_*`, touche M)

Le logo (image, texte ou video) se **dissout sur place** puis se reforme, en boucle. Tout est dans
`logo_at()` de `scene.frag`, donc dans la **couche logo** : la lisiere de glow, l'aura holographique (son
champ est calcule sur l'alpha de cette couche) et les effets par couche suivent la forme rongee.
- `melt_field()` : bruit de valeur a trois octaves, dans le repere du logo (isotrope a l'ecran, colle au logo
  quand il bouge), compare a un seuil `m` qui monte avec `u_melt`. Sous le seuil : la matiere disparait
  (`vis`) ; juste au-dessus (`band`) : elle **vire a l'acide** (remplacement de couleur, pas seulement additif :
  un logo blanc + additif ne donnait qu'un jaune pale) avec un coeur chaud (`core`) et un liseré additif.
  La matiere s'affaisse un peu (`q.y` decale) la ou elle cede. Rien ne deborde du rectangle du logo.
- Cycle cote CPU (`Renderer.draw`) : phase **integree** `_melt_t` (cycles), triangle 0 -> 1 -> 0 adouci avec
  un palier intact et un palier dissous ; `melt_depth` plafonne l'amplitude, `melt_period` en secondes.
  `u_melt` = 0 coupe tout (`melt_on` = 0, le defaut : une marque ne doit pas disparaitre sans l'avoir voulu).
  La branche `u_melt > 0.001` evite le cout du bruit quand l'effet est coupe (logo_at est appelee ~25 fois
  par pixel pour le glow).
- Reglages : `melt_on`, `melt_depth` 0,9, `melt_period` 14 s, `melt_scale` 1 (grain), `melt_edge` 1 (lisiere),
  `melt_color` `#a6ff00`, `melt_react` **0** (> 0 : cycle accelere par les basses). GUI : onglet "Fonte du logo".
  `check_gl.py` (`check_melt`) : intact aux deux bouts du cycle, symetrique, lisiere acide, rien hors du logo.

### Cellules organiques du logo (`cell_*`, touche V)

Le logo **se decompose en cellules** (Voronoi + cell shading) ; il garde sa forme. Comme la fonte, tout est dans
`logo_at()` de `scene.frag` (`logo_cells()`), donc dans la couche logo : glow, aura et effets par couche suivent.
- Une premiere version remplissait des cellules **dans le rectangle du logo** (champ de metaballes + logo flou) :
  elles reprenaient la zone occupee et non la forme (signale : "les cellules ne reprennent absolument pas le
  logo"). Remplacee par une **decomposition du vrai logo** : chaque cellule est un disque qui contient le morceau
  de logo correspondant (`qs` = position du morceau dans le logo : `graine + (v - centre)`), et qui glisse
  (`wob`, ondes triangulaires bon marche), s'ecarte du centre et se retrecit avec `u_cell` (decomposition). Les
  pixels sans logo restent vides car la couleur et l'alpha viennent du logo echantillonne en `qs`.
- Grille jitteree de graines (`cell_base`), 3x3 candidates par pixel, la cellule retenue est celle dont le
  disque (rayon `0,75 x cell_fusion x (1 - 0,25 x decomposition)`, un peu inegal d'une cellule a l'autre) contient
  le pixel au plus pres de son centre. Deplacement <= 0,28 case et rayon <= 0,9 : **3x3 suffisent** (au-dela,
  des cellules seraient coupees net). A `u_cell` = 0 le logo est intact (melange avec l'original par `u_cell`).
- Rendu cell shading : aplat de la couleur moyenne du logo autour de la graine (lod 3) melange a la couleur
  d'origine par `cell_flat`, deux tons, reflet de bulle, contour en `cell_ink`, translucide.
- Pieges : **`textureLod` et non `texture`** dans cette fonction (retour anticipe = derivees fausses, mauvais
  niveau de mipmap aux frontieres des cellules, traits parasites) ; hachage **sans `sin`** (`chash3`, un seul appel pour les trois valeurs d'une cellule), car
  `logo_at` est appelee ~13 fois par pixel avec le glow ; les cellules restent **dans le rectangle du logo**
  (les textes ont une marge transparente de 0,18 x la taille).
- Reglages : `cell_on` 0, `cell_amount` 0,65 (decomposition), `cell_fusion` 1 (rayon des cellules, 0,2 a 1,2),
  `cell_scale` 1, `cell_speed` 0,3, `cell_flat` 0,85, `cell_ink` `#14103a`, `cell_react` **0** (> 0 : derive
  acceleree par les basses, cellules gonflees au kick). GUI : onglet "Cellules". `check_gl.py`
  (`check_cells`) : intact a 0, decompose, couleurs gardees, **les cellules ne couvrent que la forme du logo** (logo
  a moitie transparent), rien hors du rectangle, contour de la couleur choisie, derive, audio.

La mosaique de doodles du logo (`mosaic_*`) a ete **supprimee** (issue #217) : les anciennes cles `mosaic_*` d'un reglage ou d'une scene sauvegardes sont ignorees.

### Overlay texte : bordure noire et ligne du front (`text_*`, issue #199)

- **Bordure noire et vague de lettres** : l'anneau lit le rang de la lettre **a chaque lecture** (`ring_tap`), pas au pixel : le rang d'un pixel hors du cadre de la lettre valait 0, la bordure suivait donc la premiere lettre et apparaissait avant les autres. Test : `check_text_border` (« elle suit sa lettre pendant la vague »). **Pas d'empreinte avant le front** : en mode transparent le contour (et sa bordure) n'apparait qu'avec le front, et les cartes de rang / portee debordent de 2 px autour de chaque lettre (`_MAP_PAD` : le texte est lu avec interpolation, les cartes sans ; sans marge, le texel juste hors du rectangle d'une lettre lisait « rang 0, portee 0 » et dessinait une fine ligne le long des montants des lettres pas encore arrivees).
- **Ligne du front** (retour d'essai : « le front d'onde doit etre encore plus visible » ; maquettes validees dans le chat : bande pleine rose rejetee, etincelles rejetees (« cheap »), traine rejetee) : une **ligne franche de 3 px, de la couleur du texte, sans traine**, collee a l'avant du front, plus large que le trait du motif (~3 px) et qui comble ses trous : on la voit passer. scene.frag `front_band` : `d` = distance au front en texels = temps local x vitesse du front ; la vitesse = portee typique d'une lettre (`text_reach_px`, mediane des lettres) / duree du front. Scintillement = frisson de luminosite lisse (-35 % au plus) qui court le long de la ligne, sans bruit. Elle ne fait qu'ajouter de la matiere (jamais n'en retire) et disparait avec la vague (image identique une fois finie). Lettres transparentes : ligne de la couleur du texte ; **lettres pleines** (case decochee) : le motif est noir, la ligne l'est aussi (elle assombrit au lieu d'ajouter). Tests : `check_text_fill` (« front: »). Non verifie : lisibilite et rythme au projecteur.

### Overlay texte : vague de lettres et remplissage (`text_ola_*`, `text_fill_*`, issue #199)

Deux effets de la source **Texte** seulement (jamais le logo image ni video, jamais les doodles : `_draw_doodles` remet `u_ola` et `u_fill_k` a zero), chacun avec sa case, **cumulables** entre eux et avec halo, fonte, cellules, mosaique. Rien n'est coche par defaut (image strictement identique a avant). Spec : [docs/plans/2026-11-25-texte-ola-remplissage-199.md](../plans/2026-11-25-texte-ola-remplissage-199.md).
- **Vague de lettres** : calendrier dans `core/textfx.py` (pur : `clean_ola`, `ola_alpha`, `OlaClock`). Un cycle dure `text_ola_every` s ; au debut un balayage de `text_ola_dur` s : de 0 a D/2 les lettres s'eteignent en fondu (`text_ola_fade`, borne a D/2) de gauche a droite, de D/2 a D elles se rallument dans le meme sens, puis le texte reste entier. Le premier balayage demarre a l'activation de la case (decocher puis recocher le redemarre). `Renderer.draw` pose `u_ola = (actif, tau, D, fondu)` ; `scene.frag` (`logo_at`) **multiplie l'alpha** de chaque lettre par `ola_alpha(rang)` (meme formule que Python, avant cellules / mosaique / fonte / contour : une lettre eteinte disparait vraiment). Horloge libre en secondes (pas de lien avec l'audio dans cette version).
- **Rang d'une lettre** : `text_rank_map(rgba)` (`engine/render.py`) calcule, depuis l'alpha du texte, une carte R8 (unite 2, NEAREST) : bandes de lignes, groupes de colonnes des « grandes » bandes = lettres, accents et points rattaches par recouvrement de colonnes ; rang = position du centre sur toute la largeur du texte. Regeneree dans `set_logo` seulement (comme la texture du texte). **Limite** : des lettres qui se touchent (police script) forment un seul groupe.
- **Remplissage** (vague 2, retours d'essai de l'utilisateur : le budget explosait, il voulait une colonisation en vague, lettre par lettre, du bas vers le haut, puis des lettres transparentes sauf le bord) : un motif de Gray-Scott est calcule **une seule fois** sur une **tuile periodique** de 512 x 512 cellules (`engine/textfill.py`, `TextPattern` + `gl_shaders/textfill_step.frag`, forme 1,5 « corail » et diffusion x0,20 choisies sur maquette : un motif beaucoup plus petit que le trait des lettres, sinon il ne fait que des bandes), avec pour chaque cellule l'**instant ou elle a ete colonisee** (normalise : 1 = le 95e centile). Le calcul se fait par petites tranches (`TILE_STEPS` = 2000 pas, 8 par image, la moitie si `PerfGuard.active`, soit ~4 s la premiere fois) puis la tuile est **mise en cache sur disque** (`~/.audio2wave/text_fill_tile.npz`, cle `textfx.tile_key()` : tout changement de parametre du motif invalide le cache ; un cache illisible est ignore). `scene.frag` **rejoue** la tuile : temps local d'un pixel `tau = temps - rang x ecart de depart - portee x front` (rang = lettre de gauche a droite ; **portee** = distance a vol d'oiseau au **point de depart de la lettre, le milieu de son bas** (un seul par lettre, normalisee par le pixel le plus eloigne) : le front de colonisation est un **cercle qui grandit depuis ce seul point** ; deux cartes R8 dans la texture RG `text_rank_tex` : `text_rank_map` et `text_reach_map`, toutes deux construites depuis `_letters`), le front est net et la matiere est la meme partout : seul l'**age** change (`core.textfx.fill_reveal` : gain de 0,75 a 1 sur la croissance, fondu du front 0,06 s : front net, les taches denses d'abord, le motif s'epaissit derriere le front) ; **plus de date d'arrivee tiree de la tuile** (retour d'essai : les motifs apparaissaient au hasard pres des precedents, on ne voyait pas de vague ; le canal d'arrivee de la tuile n'est plus lu). Memes formules en GLSL (`fill_tau` / `fill_reveal`). **Cout** : plus aucune simulation par image, quelques lectures de texture par pixel du texte (mesure 1920 x 1080 : +0,2 ms) ; la preparation de la tuile coute en moyenne +3,7 ms par image pendant ~4 s, **une seule fois** (aux lancements suivants : cache), avec un a-coup d'environ 50 ms a la toute fin du calcul.
- **Remises a zero** (`FillClock`, pure) : premiere fois (tuile prete), **changement de texte** (`Renderer.text_epoch`), **rallumage de la vague de lettres** quand elle est cochee, sinon toutes les `text_fill_every` s. A chaque remise a zero la vague de colonisation repart (`_fill_t0`) et la tuile est lue avec un **decalage au hasard** (`u_fill_geom.zw`) : un motif different a chaque cycle. Une fois la vague finie (`fill_total`), le motif ne bouge plus.
- **Bordure noire du texte** (`text_border`, 2 texels par defaut, 0 a 8 ; slider « Bordure noire » de l'onglet Logo, source Texte) : un anneau **exterieur** noir et opaque autour des lettres (`text_ring` de `scene.frag` : 16 lectures de l'alpha sur deux cercles, anneau = alpha dilatee - alpha, ajoute a l'alpha, rgb premultiplie inchange), calcule avant les cellules / la fonte / le contour lumineux, **multiplie par la vague de lettres** (il s'eteint avec les lettres) ; jamais sur un logo image ni sur les doodles (`u_text_border` remis a 0 avant eux). `check_text_border`.
- **Reglages** (portee `look` : presets overlay et scenes) : `text_ola_on` / `_dur` (6 s, ralenti de moitie apres essai) / `_every` (20 s) / `_fade` (1 s) ; `text_fill_on` / `_dur` (2,7 s par lettre, 3 s au plus : front circulaire 80 % + epaississement du motif derriere lui 20 %) / `_stagger` (3 s entre le depart de la premiere et de la derniere lettre) / `_scale` (finesse, 1 = ~2 cellules de tuile par pixel de la texture du texte, 0,5 a 2) / `_contrast` (0,9, lettres pleines) / `_edge` (3 px de la texture du texte, bord conserve en mode transparent) / `_clear` (**1 par defaut** : lettres transparentes sauf le bord, la colonisation les remplit ; 0 : lettres pleines que la matiere assombrit) / `_every` (20 s) ; `text_front_edge` (3 px de la texture du texte, 0 = aucune) et `text_front_glint` (0,5) pour la **ligne du front**. Pas dans le Randomizer, les automations ni la telecommande. **Panique** coupe les deux cases (`PANIC_RESET`).
- **GUI** : onglet Logo, bloc Texte (`gui/gui_logo.py`, `effect_block`) : deux cases et leurs curseurs (Duree par lettre, Ecart de depart, Finesse, Contraste, Bord, Remise a zero), grises tant que la case est decochee (`gates` de `gl_gui`), plus la case **« Lettres transparentes (bords seuls) »** (`text_fill_clear`) ; visibles avec la source Texte seulement ; **deux cases dans l'onglet Masters** du panneau de controle global (`gui_vj.py`, `toggle`) branchees sur les memes reglages (`update_master_panel` et la synchro periodique de `gl_gui` les gardent a jour des deux cotes, panique comprise).
- **Securite GPU** : `EFFECT_COST_MS` (`core/safety.py`) : remplissage **0,5 ms** (mesure +0,2 ms a 1080p une fois la tuile prete, avec prudence), le moins cher des effets couteux, donc le dernier coupe ; cite aussi dans `PerfGuard.COSTLY`. La vague de lettres ne coute presque rien (un echantillon de texture par pixel du texte).
- **Verifications** : `check_textfx` (pur : calendrier de la vague de colonisation `fill_tau` / `fill_reveal` / `fill_total`, duree par lettre bornee a 3 s, tranches de preparation de la tuile, cle du cache, reglages, presets, scenes, panique, securite), `check_text_rank` (rang et portee du front de chaque lettre), `check_text_border` (bordure noire : anneau exterieur, epaisseur reglable, s'eteint avec la vague de lettres, jamais sur un logo image), `check_text_ola` (lettres eteintes puis rallumees dans l'ordre sur le vrai shader, cumul fonte, logo image intact), `check_text_fill` (rendu : texte comme avant tant que la tuile n'est pas prete, preparation par tranches, cache disque, lettres transparentes sauf le bord au depart, bas avant haut, premiere lettre avant la derniere, fin figee, lettres pleines, remises a zero, cumul vague, cache recharge sans calcul / ignore si la cle change ou s'il est illisible, logo image intact), `check_gui` (grisage).
- **Non verifie** (materiel) : rendu et lisibilite au projecteur dans le noir, rythme 3 s / 20 s a l'echelle d'une soiree, cout sur le PC de soiree, videos verticales enregistrees regardees a l'oeil.

### Noise : un hasard unique et prereglé (`noise_amount`, `noise_fx`)

**Un seul noise, non parametrable** (`NoiseDrive`, audio2wave_gl.py) : une valeur continue au hasard (`noise_value`, noise de
valeur 1D a hachage entier, deterministe ; `NOISE_SPEED` 3 valeurs/s, `NOISE_SMOOTH` 0,8, constantes en dur) dont on tire,
comme d'une **musique imaginaire**, une **houle** douce 0..1 (`swell()`, comme les basses) et des **coups** au hasard
(`beat()` = enveloppe 1 -> 0, `since` = secondes depuis le dernier ; un coup part quand le noise remonte franchement :
hysterese + delai minimum 0,45 s, environ un coup toutes les 1,7 s). Phase integree image par image.
- Deux reglages seulement : `noise_amount` (force 0..1, defaut 0,6 ; 0 = aucun effet) et `noise_fx` (5 cases : wobble, onde de
  choc, aberration, glitch, reaction du logo). **Rien n'est coche par defaut : le rendu est celui d'avant.**
- Il **s'ajoute a l'audio reel** (`max(reel, noise)`) pour les effets coches, donc il agit **meme sans aucun son** : une premiere
  version multipliait seulement l'intensite des effets (x `1 + dosage x bruit`), ce qui ne se voyait pas puisque tous les effets
  sont pilotes par l'audio (ondulation = basses, onde et aberration = kick, glitch = seuil) ; signale "je ne percois pas son effet".
- Shader (`post.frag`, `layer_fx`, uniforms `u_nz`, `u_nz_beat`, `u_nz_since`, `u_nz_amount`, `u_nz_fx`) : wobble =
  `max(basses, houle)`, aberration = `max(kick, coup)`, glitch declenche par un coup, onde de choc partant du dernier coup s'il
  est plus recent que le dernier kick (force `u_nz_amount`). S'applique aux deux couches (fond et logo). La reaction du logo
  (indice 4 : pulsation, tremblement, contour) est calculee cote CPU dans `Renderer.draw` (`beat_l`, `high_l`, `bass_l`). Seuls
  les effets **allumes** dans l'onglet Effets bougent : cocher le noise sur un effet coupe ne l'allume pas.
- Les cles sont dans `DEFAULT_PARAMS` (donc dans les presets overlay et la sauvegarde P, jamais dans les presets de fond).
- GUI : onglet **Noise** : curseur Intensite, 5 cases "Le noise agit sur", et un indicateur (houle / coup, relu dans
  `s.status["noise"]` que la boucle GL met a jour) qui montre ce que le noise envoie aux effets.
- `check_gl.py` (`check_noise`) : plage, determinisme, cadence des coups et delai minimum, houle ni plate ni saturee, dt = 0,
  rendu **sans aucun son** (chaque effet coche bouge ; rien de coche ou intensite 0 = image inchangee) et GUI (cases, preset).

### Effets par couche (fond / logo decorreles)

Le rendu a 3 passes : `scene.frag` tourne **deux fois** (`u_pass` 0 = fond opaque dans `scene_fbo`,
1 = logo seul dans `layer_fbo`, rgba **premultiplie** avec le contour lumineux AJOUTE en rgb et
l'alpha du logo : composite `rgb + fond*(1-a)` = additif, comme avant), puis `post.frag` applique
`layer_fx()` (wobble, ripple, glitch, aberration) a chaque couche avec ses intensites
(`u_fx_bg`, `u_fx_logo`, vec4) et pose le logo sur le fond, puis le HUD.
- **Onde de choc : baisse de luminosite** (demande de l'utilisateur, 2026-11-25). En plus de pousser les pixels, l'onde assombrit son
  passage. Historique : un premier filet de -20 % (gaussienne), puis un essai « ombre froide » (saturation + virage bleu + voile bleu
  nuit, comme en peinture) abandonne : l'utilisateur est revenu a **la luminosite seule, accentuee a -70 %**. `layer_fx` (etape 2)
  multiplie les trois canaux par `1 - RIPPLE_DARK x ripple_k` (`RIPPLE_DARK` = 0,70 : la teinte ne bouge pas, jamais un noir complet ;
  l'alpha n'est pas touche : texture premultipliee, un logo sombre ne devient pas transparent). Profil **net puis lisse** : un premier bord franc (`RIPPLE_EDGE` = 0,01, demande « beaucoup plus net ») a ete **lisse** sur
  validation d'une simulation a 4 variantes (variante D retenue : montee lisse + sommet arrondi). `ripple_k` = `smoothstep(-RIPPLE_EDGE,
  0, derriere)` (montee devant le pic, `RIPPLE_EDGE` = 0,06 de hauteur d'ecran) x traine `exp(-(x / RIPPLE_TRAIL)^1,5)` (pente nulle au
  pic : le sommet est arrondi, avec `exp(-x / L)` il y avait un angle ; `RIPPLE_TRAIL` = 0,14, recalee pour s'annuler a ~3 longueurs :
  le centre reste intact), pic a `RIPPLE_FRONT` = 0,02 devant le rayon de la deformation, x extinction de l'onde en 1 s x `fx.y` x force
  du noise. Pour retrouver l'ancien bord franc : `RIPPLE_EDGE` = 0,010.
  **Aucun reglage nouveau** : le curseur « Onde de choc » le regle (a 0 il n'y a plus ni deformation ni ombre), constantes dans
  `post.frag`. Memes couches, centres et declencheurs que la deformation (kick, « 1 » de la mesure, noise, onde du drop). Teste
  (`check_render`, image grise uniforme pour isoler l'assombrissement) : jusqu'a -63 % a 0,1 s, trois canaux au meme facteur, jamais
  noir, front lisse devant (montee progressive) et sommet arrondi, traine derriere, rayon au bon endroit, plus rien apres 1 s ou a curseur 0. **Non verifie** : le rendu au
  projecteur dans le noir (-70 % sur un fond deja sombre peut paraitre tres marque).- **`fx_link` = 1 (defaut)** : le logo reprend les reglages du fond et le centre de l'image, donc le
  resultat est celui de l'ancien post-traitement unique. `fx_link` = 0 : reglages propres
  (`fxl_on`, `fxl_int`, 4 effets), ondes de choc et aberration centrees sur le **centre du logo**
  (`u_center_logo`), glitch avec un autre tirage (`u_salt_logo`). `layer_effects()` calcule les
  intensites effectives ; `set_fx_link()` copie les reglages du fond en deliant (rien ne saute).
- `fx_on[0..3]`/`fx_int[0..3]` = fond ; l'indice 4 (pulsation, tremblement, contour) reste l'effet
  "logo" a part, il n'est pas duplique : **un seul etat**, que le logo soit lie ou non (`Renderer.draw` : `logo_fx = fx_on[4] x fx_int[4] x
  master`, qui multiplie `logo_pulse`, `logo_jitter` et `logo_glow`). Automations `fxl_int0..3` (actives par defaut, periodes
  differentes de celles du fond) ; `get_param`/`set_param` gerent `fx_intN` et `fxl_intN`.
- **Bug #197** : la section « Effets sur le logo » (logo delie) n'avait que 4 cases, pas « Logo (pulse/contour) » : la decocher en entier
  laissait le logo pulser, trembler et briller au son, sans rien pour le couper la. Elle a maintenant **la meme case et le meme curseur**
  que la liste du fond (variables Tk partagees : aucun nouvel etat, donc aucune migration des presets ni des scenes ; agrandir `fxl_on`
  a 5 cases aurait fait rejeter les anciennes sauvegardes, `validate` refusant une liste de mauvaise longueur). Test : `check_gui`
  (case et curseur partages, fenetre toujours sous 700 px) et `check_render` (logo separe, tout decoche : aucune reaction au son).
  **Ce qui fait reagir le logo au son sans passer par les cases Effets** (mesure) : la respiration sur la pulsation (`breath_pulse`) et
  les curseurs de reactivite du halo, de la fonte et des cellules (`holo_react`, `melt_react`, `cell_react`, nuls par defaut) ; le master
  de reactivite (`react_master` = 0) les coupe tous. Le bruit et la teinte qui suit le spectre ne font pas reagir un logo aux effets decoches.
- Aberration chromatique sur la couche logo : chaque canal de couleur vient de son decalage, l'alpha
  est le max des trois (pas de frange sombre aux bords).
- Touches : Maj+1..4 (effet sur le logo, delie si besoin), L (lier/separer). GUI : case « Memes effets que
  le fond » (panneau Effets sur le logo, masque tant qu'elle est cochee).
- Un glitch de la couche logo decale ses bandes jusqu'a ~100 px a 640 px de large : un test qui
  compare "hors du logo" doit raisonner par **lignes**, pas par marge autour du logo.

### Automations (`AUTOMATION_SPECS`, touche T, `--no-automation`)

Pour que les visuels vivent tout seuls : 28 reglages (dont 4 pour les effets de la couche logo) peuvent suivre une courbe (fond motif :
teinte, angle, vitesse, carreaux, contraste, cadence ; logo : position X/Y, tailles,
opacite, pulsation, contour et son rayon ; effets : les 5 intensites). Meme principe que
"Variation automatique" d'audio2wave (points de controle boucles, interpoles lineairement,
une courbe et une vitesse PAR reglage) et **meme editeur** (`live.AutomationManager` :
case `~`, bouton de courbe, presets sinus/triangle/carre/dents de scie/aleatoire, vitesse).
- **Le moteur tourne dans le fil de rendu** (`AutomationEngine.step`, une fois par image) :
  valeur = fonction pure du temps, precision a l'image, et ca marche aussi **sans `--gui`**.
  La GUI n'est que l'editeur : elle copie son etat dans `params["_automation"]` toutes les
  200 ms (remplacement atomique du dict) et fait suivre les curseurs automatises toutes les
  60 ms. On n'appelle pas `AutomationManager.tick`, c'est ce moteur qui pilote.
- `AUTOMATION_SPECS` (cle -> libelle, min, max, courbe, periode, active par defaut) est la
  source unique : la GUI s'en sert pour enregistrer les editeurs, le moteur pour les plages.
  **Depuis la version 2 des courbes, min / max = TOUTE la plage du curseur** (bas de l'editeur = 0 %, haut = 100 % ; avant, une
  plage plus etroite : le Vide du labyrinthe n'allait que de 15 a 60 %, demande de l'utilisateur). Les anciennes plages restent dans
  `DEFAULT_RANGES` : les courbes PAR DEFAUT y tiennent toujours (memes valeurs qu'avant pour qui ne touche a rien), et une courbe
  sauvee avant (presets overlay / fond, scenes, sets, `gl_params.json`, auto-sauvegarde) est convertie a la lecture par
  `merge_automation` (`legacy_to_full`) : memes valeurs, a 1e-16 pres. Chaque entree porte la marque `"v": 2` (`CURVE_VERSION`,
  posee par `default_automation`, `merge_automation` et la capture de l'editeur) : sans elle une courbe serait reconvertie a
  chaque lecture. Le curseur suit ; tant que la case `~` est cochee, le deplacer a la main est ecrase.
- **Automations partout ou cela a un sens (#377)** : 53 curseurs de plus ont leur courbe (108 en tout), **tous coupes par defaut** (rien ne bouge tout seul) : le grain du bruit (`noise_amount`), la teinte (cycle, spectre, pas / A / B de la teinte au temps), les trois respirations, la composition (intensite, centre X / Y, taille, rotation, pixelisation, trainees, deformation), la foudre (intensite, portee) et le drop, le texte (bordure, fondu de lettre, ecart, finesse, contraste, ligne et scintillement du front, bord), le tremblement du logo, le halo (reaction audio, options A / B, et les sept curseurs du style : paliers, bord, contour, saturation, opacite, ecart des teintes, teinte), la fonte acide et les cellules (tous leurs curseurs, reaction audio comprise), la reaction du fond et cinq curseurs du Coral (vitesse, lissage, naissances...). Les plages sont celles des curseurs (`DEFAULT_RANGES` : la forme de depart tient dans une fenetre resserree autour de la valeur par defaut). Le bouton de courbe est a droite de la valeur : automatique pour les curseurs de `param_slider` ; ajoute a la main pour les deux options du halo (`gui_effects`) et pour les curseurs de l'onglet VJ (`gui_vj.slider` : la valeur du moteur arrive par `FollowKnob`, qui remet le curseur a l'echelle affichee sans rien ecrire dans `params`). **Pas d'automation, par choix** (`NON_AUTOMATABLE`, cle -> raison, dans `core/automation.py`) : les interrupteurs et entiers, les durees et cadences (une courbe les ferait sauter), la calibration audio et la latence (un decalage en direct deregle le son), le limiteur du strobe (le limiteur reste maitre), les phases du morceau (deja pilotees par la phase detectee), la derive du labyrinthe (deja un mouvement), les dosages de routage (`rg_*`, dans la table de routage) et **les masters** (`master`, `hue_master`, `tempo`... : ticket #378, une interface a part pour ne pas polluer les reglages VJ). Garde-fou (`check_automation_couverture`, pur) : chaque reglage numerique borne est dans `AUTOMATION_SPECS` ou dans `NON_AUTOMATABLE` avec sa raison, donc un nouveau reglage ne peut pas etre oublie.
- **Actives par defaut** (23) : fond (dont 5 de la palette labyrinthe), effets, contour du logo, pulsation. **Coupees par
  defaut** : position X/Y, tailles et opacite du logo (une marque ne doit pas se promener sans
  l'avoir voulu). Periodes toutes differentes entre les actives (79, 53, 37, 29, 23...), donc
  l'ensemble ne se repete jamais a l'identique. Plages volontairement moderees (contour <=
  1,5, damier <= 0,32, glitch <= 1,0) : une premiere version (contour jusqu'a 2,2, damier 0,40)
  noyait le texte et saturait des zones en blanc, vu sur un montage a quatre instants.
- `auto_master` (case "Automations actives", touche T, `--no-automation`) fige toutes les
  valeurs sans toucher aux cases individuelles ; a la reprise chaque courbe repart de son debut.
  (Le bouton « Ambiance par defaut », qui remettait les courbes et interrupteurs d'origine, a ete supprime le 2026-11-28 ; `default_automation()` reste utilise par la lecture des reglages.)
- Sauvegarde : `_automation` (cases, points, periodes) et `auto_master` sont dans
  `~/.audio2wave/gl_params.json` (P / "Sauver reglages"), completes par les valeurs par defaut
  pour toute cle absente ou invalide (`merge_automation`). Les presets d'audio2wave ne les
  contiennent pas (ils ne couvrent que les options live).
- Interpolation "boucle" : le dernier point rejoint le premier. Une courbe en dents de scie
  fait donc un retour en arriere rapide sur sa derniere portion ; pour une grandeur cyclique
  comme la teinte, les valeurs par defaut utilisent un sinus (aller-retour) plutot qu'un tour complet.


- **Halo et vague de lettres** : les graines du halo (jump flooding) existent des que l'alpha d'une lettre depasse SEED_ALPHA, donc le halo apparaissait et disparaissait d'un coup, lettre par lettre : ca clignotait au rallumage et cachait la vague. holo.frag multiplie maintenant  par ola_alpha du rang lu a la position du PIXEL (entre la premiere et la derniere lettre) ; **piege #311** : le rang etait d'abord celui de la graine la plus proche, or une lettre encore pale qui passait le seuil des graines volait d'un coup les pixels de sa voisine deja allumee, attenuee selon son propre rang (presque zero) : le halo clignotait (preset « big ola wave 2 » : fondu court, lettres rapprochees ; saut d'une image a l'autre 0,096 -> 0,032 du maximum, test « lettres rapprochees et fondu court ») (	ext_rank_span, u_ola, u_ola_x) : le halo suit le fondu des lettres. Piege essaye puis abandonne : porter l'alpha de la graine dans le canal Z du jump flooding (l'alpha de traits fins est trop bas pour servir de reference, le halo restait faible). Test : « vague + halo ».
- **Vague et remplissage avec un fond labyrinthe** (piege #330) : avec la palette labyrinthe, la vague de lettres clignotait et le remplissage etait faux (autre fond : tout allait bien). Cause : les unites de texture. `u_text_rank` (l'ordre des lettres, qui pilote la vague et le remplissage) est sur l'**unite 2**, liee dans `draw` AVANT `_labyrinth` ; or la passe des zones de la simulation (`engine/reaction.py`, densite en zones / masque) lie sa texture de densite sur les unites 1 et 2 pour ses propres calculs. L'unite 2 gardait donc la densite du labyrinthe : le texte lisait « l'ordre des lettres » dans la densite du labyrinthe (d'ou le lien avec `bg_rd_dens`, le masque...). Correctif : `text_rank_tex.use(2)` apres `_labyrinth` (comme l'unite 0 et la 1 qui l'etaient deja ; le remplissage est sur l'unite 3, que le labyrinthe n'utilise pas). **Regle** : tout ce qui lie une texture pendant `draw` (simulation, passes annexes) doit laisser les unites du shader de scene comme il les a trouvees, ou les re-lier avant le rendu. Mesure sur la scene « labyrinthe/RD Noise » + overlay « big ola wave 2 » (kicks a 128 bpm) : 7 sauts brusques du texte sur 17 s avant, 0 apres (comme avec un fond duo). Test : « texte : vague de lettres identique quel que soit le fond (labyrinthe) » (`check_text_labyrinthe`).

## Automations sur les mesures (#266)

Une automation de l'overlay ou du fond (`params["_automation"]`) se regle en **secondes** (comme avant, defaut) ou en **mesures** : « 1 tour = N mesures » (1/4 a 32, 4 temps par mesure), cale sur le « 1 » de la grille Temps 1 quand elle existe. Spec : docs/plans/2026-12-09-automation-mesures-266-design.md.

- **Horloge** (`core/barclock.py`, une seule pour tout le moteur, creee dans `engine/projection.py` : `bar_clock`) : position musicale `b` en temps, avancee au rythme du BPM (integration : un BPM qui bouge ne fait jamais sauter la courbe). Grille active (`Analyzer.grid_position(wall)`, position en temps depuis le « 1 », prolongee entre deux analyses) : ecart <= 1 temps = rattrapage doux (0,5 temps / s au plus), au-dela = cale franc (drop, appui, reprise : la phrase repart) ; l'ecart se mesure modulo 32 temps (`BeatGrid.nudge` deplace l'ancre de phrases entieres). Sans grille mais avec BPM : suit le BPM sans ancre. **Sans BPM : continue au dernier BPM connu (120 sans), jamais de gel.** Ecart a la spec : elle disait « vitesse du tour en secondes » ; une horloge commune n'a pas de vitesse propre par automation, le dernier BPM a le meme effet (pas de saut, pas d'arret). Le mode est publie dans `s.status["auto_clock"] = (mode, bpm)` pour le voyant.
- **Phase** : `cycle_phase(b, bars, offset, bpm)` ; un tour ne descend pas sous `MIN_PERIOD_S` (0,3 s : 1/4 de mesure a 300 BPM compte pour 0,375). N = 1, 2, 4, 8 retombent exactement sur le « 1 » ; 16 / 32 : le debut du cycle est un « 1 » de phrase (lequel : celui ou l'horloge a demarre).
- **Donnees** : champs facultatifs de l'entree `unit` (`"s"` / `"bars"`), `bars`, `offset` (temps, 0 a < 4), `gate` (`{"phrase": 4|8|16, "last": 0,25|1|2|4}`), valides par `core.automation._merge_bars` (invalide ou absent = secondes, comme avant : les anciennes scenes ne changent pas). `AutomationEngine.step(params, now, clock=None)` : le chemin en secondes n'est pas modifie (test d'identite bit pour bit).
- **Creneau** : calcule par le moteur (`gate_value`, front de 1/16 de temps), pas dessine : la courbe n'a que 12 points interpoles, un front net de « 1 mesure sur 16 » n'y tiendrait pas. Dans la fenetre courbe, **Phrase hit** est un geste a part (#349) : la courbe dessinee n'y est pas utilisee, elle est gardee (changer de geste la retrouve), pas effacee.
- **Interface** : fenetre courbe de `gui/gui_curve.py` (`CurveManager` ajoute `unit` / `bars` / `offset` / `gate` a chaque etat ; seules les courbes de `_automation` ont ce mode, celles des panneaux d'audio2wave restent en secondes). Depuis #349 la fenetre est organisee par **gestes** (voir la section suivante) : plus de decalage ni de bouton « Appliquer », un cadre de champs par geste. Voyant : « Calee sur le 1 », « Suit le BPM », « Tempo perdu ». Tests : `check_barclock_pure` (pur), `curve_mesures` (check_gui).
- **Onde de choc sur un creneau** (#337) : une automation a creneau sur `fx_int1` / `fxl_int1` ne regle pas seulement l'intensite (haute sur la fin de phrase) : l'onde de choc part **une seule fois, au front du creneau**, au lieu de suivre le son (chaque temps, chaque kick, ligne de routage) pendant toute la partie haute. `AutomationEngine.gate_since` (secondes depuis le front, `core.barclock.gate_since`) est pose sur `Renderer.ripple_gate` par la boucle de rendu ; le rendu remplace alors le vecteur de l'onde de choc par `(0, 0, 1, since)` (apres le routage). Lies, le logo suit l'automation du fond ; sans creneau (courbe dessinee), l'onde redevient celle du son. Tests : « onde de choc a creneau (#337) » (pixels), « creneau (#337) » (`check_barclock_pure`).
- **Non verifie (materiel)** : sommet exactement sur le « 1 » avec une vraie musique et un vrai changement de tempo.

## Fenetre courbe par gestes (#349)

Refonte de l'editeur (`gui/gui_curve.py`). Spec : docs/plans/2026-12-10-editeur-automation-349-design.md ; plan de la PR 1 : docs/plans/2026-12-10-editeur-automation-349-plan-pr1.md. La PR 2 ajoute le geste « On event » et le bloc « Audio mod » (plan : docs/plans/2026-12-10-editeur-automation-349-plan-pr2.md), jouables aussi par les panneaux d'audio2wave.

- **Quatre gestes** (Free loop, Bars loop, Phrase hit, On event), jamais stockes : `core.automation.gesture_of(entry)` les deduit (`gate` -> Phrase hit, sinon `unit == "bars"` -> Bars loop, sinon Free loop ; `GESTURES`). Une scene ou un preset ancien s'ouvre donc sur le bon geste, sans migration. `CurveWindow.set_gesture` ecrit les champs du nouveau geste et retire ceux de l'ancien ; `points` et `offset` ne sont jamais touches ; la derniere phrase / partie haute choisies sont retenues (`memo`). Les panneaux d'audio2wave (etat sans `unit`) n'ont que Free loop : leur moteur ne sait rien d'autre, aucune option n'est montree puis ignoree.
- **Le decalage n'est plus dans l'interface** : le moteur le lit toujours (une scene #266 avec `offset` ne change pas) et la capture le reecrit a l'identique.
- **Hauteur fixe** : les champs de chaque geste (et les outils de dessin / la note de Phrase hit) sont des cadres superposes dans une meme cellule, montres par `grid` / `grid_remove`, dans une pile figee a la hauteur du plus haut (`_freeze_stacks`) : la fenetre garde sa taille d'un geste a l'autre (598 x 674). Test : `check_curve_gestes`.
- **Points 2..128** : `POINTS_MIN` / `POINTS_MAX`, `resample_points(points, n)` (courbe **bouclee**, 12 -> 24 -> 12 rend la courbe d'origine), `merge_automation` accepte toute longueur de 2 a 128. Rangee Points (12 / 24 / 48) et rangee Grid (1 ou 2 points par temps, `beat` / `half` / `free`, 128 au plus) pour l'overlay et le fond seulement : les panneaux d'audio2wave gardent 12 points. **Piege** : `AutomationManager.apply` d'audio2wave ignore une courbe dont la longueur differe de celle en place ; `CurveManager.apply` pose donc la bonne longueur avant d'appeler la base (sinon une courbe de 24 points est perdue au rechargement d'une scene).
- **Trace** : un point est a la phase `i / n` (le dernier rejoint le premier en bord droit : la courbe est fermee), si bien que la grille des temps (`grid_marks`) tombe exactement sur les points ; au-dela de 48 points seule la poignee survolee est dessinee.
- **Copier / coller / bibliotheque** : `core/curvelib.py` (formes d'origine non supprimables + `~/.audio2wave/curve_library.json`, fichier absent ou abime = vide, ecriture atomique, `LIBRARY_PATH` remplace par les tests dans ce module). Presse-papier = variable de module `gui_curve.CLIPBOARD`. Coller pose la forme ET le geste, jamais `enabled` ni `offset` ; sur un panneau d'audio2wave : points re-echantillonnes a 12 et periode bornee, ni mesures ni creneau.
- **Apercu** : `AutomationEngine.phase` (0..1 dans le tour, dans la phrase en creneau ; seulement les automations allumees) est publie dans `s.status["auto_phase"]` (`engine/projection.py`), lu par `CurveManager.phase_reader` (pose par `gl_gui`) : curseur de lecture sur le trace (tag `playhead`) et valeur « Now » dans l'en-tete. Les panneaux d'audio2wave n'en ont pas (leur moteur ne publie pas sa phase).
- **On event** (`trigger`) : l'enveloppe dessinee joue UNE fois a chaque evenement (kick, drop, montee, caisse claire), puis la valeur reste sur le dernier point (une enveloppe qui redescend revient donc d'elle-meme). `trigger = {"src", "length" (0,1..8 s ; 0,25 / 0,5 / 1 / 2 / 4 dans l'interface), "retrigger"}` ; l'enveloppe est **ouverte** (`envelope_value` : le dernier point est a `length`, au lieu de boucler) et dure `length` secondes reelles, sans lien avec le tempo. Les evenements sont des **compteurs monotones** (`core/automod.py` `EventCounters` : kick / caisse claire = `since_beat` / `since_snare` qui baisse, drop = `drop_fx` qui change, montee = `build` qui passe de 0 a > 0), si bien que le fil Tk des panneaux (20 Hz) n'en rate aucun. Phrase hit et On event s'excluent (`merge_fields` : le creneau gagne).
- **Audio mod** (`mod = {"src", "mode", "depth"}`, sur TOUTES les automations sauf Phrase hit, jamais module : un creneau reste net ; la modulation choisie est gardee pour les autres gestes) : `Multiply` -> `v * (1 - depth + depth * niveau)` (la courbe est le plafond), `Add` -> `min(1, v + depth * niveau)`. Sources : basses / mediums / aigus / kick / frappes / caisse claire / tout (`mod_level`, niveaux de `core/audio_layers.layer_levels`). Aucune modulation sans niveaux (moteur arrete) : la courbe seule.
- **Chaine** : `engine/projection.py` calcule `levels` / `events` (`audio_inputs`) avant `AutomationEngine.step(..., levels, events)` et les publie dans `s.status["auto_audio"]` ; `clear_status` les retire a l'arret. Une entree sans `mod` ni `trigger` donne exactement les memes valeurs qu'avant la PR 2 (test `check_curve_gestes_pure`).
- **Panneaux d'audio2wave** (Live / Ridge / Sphere / Snap) : le crochet `AutomationManager.value_hook(manager, attr, state, now) -> fraction | None` (copie interne, `hooked_value`, `EXTRA_KEYS = ("mod", "trigger")`, notes dans `VENDORED.md`, ligne de `check_contract.py`) est pose par `gui_curve.install` (`panel_value`, niveaux / evenements lus par `gui_curve.AUDIO_READER` = `s.status["auto_audio"]`, pose par `gl_gui`). Un panneau n'a que Free loop + On event + Audio mod (pas d'horloge musicale : ni Bars loop ni Phrase hit) et seulement si le crochet est pose (`CurveWindow.has_hook`). `capture` / `apply` gardent `mod` et `trigger` dans les presets ; un preset sans ces cles les remet a `None`. Un crochet qui leve ou rend `None` laisse la valeur d'origine. Test : `check_curve_hook`.
- **Fenetre** : trace plus bas (`CANVAS_H` 200, fenetre 598 x ~675 pour tenir sur un portable 1366 x 768). Piege : le texte du geste doit tenir sur UNE ligne, sinon la fenetre change de hauteur d'un geste a l'autre.
- **Noms** : `curve.*` dans `core/labels.py` (Free loop, Bars loop, Phrase hit, Cycle, Loop, Phrase, Hit on, Shape, Grid, Points, Copy, Paste, Library...).
- **Tests** : `check_curve_gestes_pure` (geste, points, fusion, phase), `check_curvelib_pure`, `check_automod_pure`, `check_auto_audio_loop`, `check_curve_gestes` (fenetre), `curve_mesures` (check_gui), `check_curve_modes` et `check_curve_hook` (panneaux).
- **Non verifie (materiel / a l'ecran)** : lisibilite de la grille et des boutons sur l'ecran du portable, ressenti du curseur de lecture avec la vraie musique, On event et Audio mod avec de vrais kicks / drops (seuls des etats synthetiques sont testes), les panneaux d'audio2wave avec un vrai micro.