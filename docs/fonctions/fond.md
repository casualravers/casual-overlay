# Fond (video, genere, labyrinthe)

Fiche de [CLAUDE.md](../../CLAUDE.md) (issue #132 : detail deplace tel quel). Fichiers : engine/video.py (BgVideo, BgVideoManager), engine/reaction.py, core/reaction.py, core/playback.py, gl_shaders/scene.frag (background_pattern, stochastic_pattern, labyrinth_pattern), gl_shaders/rd_step.frag, gl_shaders/rd_zone.frag, tools/rd_sweep.py.

### Fond video (`bg_mode` = `video`, `--bg-video`, `--background video`)

Troisieme fond : un **fichier video brut** lu en boucle plein cadre, a la place du visuel d'audio2wave. Reglages `bg_video` (chemin, "" =
aucun) et `bg_video_fit` (`cover` = remplit en recadrant, ratio garde ; `stretch`), cles `bg_*` donc dans les presets de fond et dans
`capture_background`. Le shader ne change pas (`u_bg_mode` = 1 seulement pour le motif) : la video arrive par la meme texture que le flux
d'audio2wave. `BgVideoManager` (audio2wave_gl.py, instancie dans `loop`, `s.bgvideo`) lance / arrete le decodage quand mode, fichier ou
cadrage changent : `BgVideo` = `bg_video_command` (ffmpeg `-re -stream_loop -1`, `scale` + `crop` ou `scale`, rgb24 a la taille du rendu,
meme format que le producteur) + `FrameReader` (latest wins, pipe a gros tampon, sous-classe de `LogoVideo` pour `error()` / `stop()`).
`reader_for(params)` rend le lecteur a utiliser, **None tant que la premiere image n'est pas arrivee** (on garde le fond d'avant, jamais
d'ecran noir) ; messages dans `s.status["bgvideo"]` (introuvable, illisible avec le message d'ffmpeg, "choisis un fichier"), affiches
dans le bloc de la GUI. Quitter le mode arrete ffmpeg (aucun processus residuel). Touche B : live -> motif -> video (seulement si un fichier
est choisi). Scenes : `capture_scene` range un fond video comme un fond genere (`bg` = `"video"`, `fond` = `capture_background`, pas
d'etat audio2wave) et `scene_values` rend le mode, le fichier et le cadrage. GUI : bloc `bgvid_box` dans le meme `pattern_holder` que le
fond genere (un seul des trois contenus visible, `show_bg`), fichier tape sans Entree valide avant une capture (`flush_pending_inputs`),
glisser-deposer d'un fichier sur le bloc (`drop_bg_video`, `a2w_from_file` : une video seulement) qui passe le fond en mode video.
`check_gl.py` (`check_bg_video`, `gui_bgvideo_steps`) : commande, cover / stretch, decodage reel en boucle, relance au changement,
arret propre, fichier absent / vide / corrompu, scenes, trois modes exclusifs, depot.

**Reprise des medias** (`core/playback.py`, pur, horloge injectee ; `PLAYBACK`, registre unique) : un media (video du logo, video de fond, videos interieure / exterieure de Snap) qui disparait quand la scene change (VJ ou a la main) **repart la ou il s'etait arrete**
au retour, au lieu du debut. `LogoVideo.__init__` (donc aussi `BgVideo`, sous-classe) appelle `PLAYBACK.start(chemin, duree ffprobe)` et passe la position a `logo_video_command` / `bg_video_command` (`start`, `-ss` en entree **apres** `-stream_loop` : seule la premiere lecture
est decalee, les boucles suivantes repartent de 0) ; `LogoVideo.stop` appelle `PLAYBACK.stop(chemin)`. Position = (position au lancement + temps ecoule) ramenee dans la duree du fichier (il boucle) ; le temps passe scene absente ne compte pas (le media est « en pause ») ; moins de 0,5 s ou
moins de 0,5 s de la fin = du debut ; oublie depuis 1 h (`EXPIRE_S`) = du debut ; 64 fichiers retenus au plus ; duree inconnue (ffprobe absent, image animee) = position brute. Cle = chemin : deux decodeurs du meme fichier en meme temps se partagent l'entree (cas rare). Pas de reglage ni de voyant
(rien n'est decide automatiquement : le media reprend simplement). Limite : `-ss` tombe sur l'image cle precedente (quelques dixiemes de seconde d'ecart sur un mp4 long), et le temps de lancement de ffmpeg (~0,3 s) n'est pas compte. `check_gl.py` : `check_playback` (pure, dans `PURES`).

### Fond genere (`--background pattern`, touche B) ; affiche « Generative » dans l'interface (#459 : `ui.generated_bg`, icone `generative` dans `gui/icons.py` et `skin.ICON_TOGGLES`)

**Reactions du fond genere (#499 ; `background_pattern` et `labyrinth_pattern` dans `scene.frag`, uniform `u_bg_hit`)** : trois effets, chacun avec son curseur (bloc Generative, 0 = coupe, 0 a 2) et
sa ligne de routage (pastille a cote du curseur : n'importe quelle source, dosage, Noise A ou B). **Zoom** (`bg_zoom`, 3,5 % a 1, a la LECTURE : la croissance de Coral ne change pas ; source de depart :
celle du fond), **Contrast** (`bg_contrast` ; source de depart : snare), **Edge light** (`bg_edge`, Coral seulement : lisere clair au bord interieur de la couche du dessus ; source de depart : hats ;
**coupe par defaut**). Tous x `bg_react`, le reglage general (0,5 par defaut ; 0 = rien ne reagit). La mire « Fixed checker », copie exacte du banc, n'en a aucun. Regle : une reaction se voit dans
l'interface, se dose, se coupe, et n'est jamais attachee a un instrument.
**Piege, le grain retire** : une premiere version ajoutait aux hats un grain de carres de 3 px sur toute l'image ; il pixelisait les fonds unis (sur du noir, 35 % des pixels s'allumaient). Pas de grain ajoute.
**Scenes d'avant** : `routing.migrate_bg_reactions` donne a Zoom la ligne « Flash du motif » (source, dosage, Noise) et a Contrast son dosage, ou « Rien » si le fond ecoute un instrument autre que la snare :
meme image, grain en moins. `bg_sparkle` ne fait plus que scintiller les points du Noise field (grisee ailleurs). Tests : `check_fond_reactions_pure`, `check_fond_details`. **Non verifie** : le projecteur.
Halo, fonte et cellules lisent les memes enveloppes rapides par leurs lignes `lg_*`, sans reglage de plus.

Second mode de fond, a cote du spectre ffmpeg (`bg_mode` = `live` | `pattern` | `video`) : le motif
du banc de test (degrades qui defilent + damier qui bascule), calcule **dans `scene.frag`**
(`background_pattern()`), donc sans flux video ni limite de numpy. Palette `classic` = le
visuel d'origine (canaux R/V/B en dents de scie, damier de 80 px a 720 p, valeurs reprises
de `SyntheticVideoStream`) ou `duo` = degrade lisse (aller-retour, sans couture) entre deux
couleurs avec un angle. Reglages (tous dans `params`, cles `bg_*`, sauves avec P) : palette,
couleurs 1/2, angle, teinte (rotation autour de l'axe du gris), vitesse, taille des carreaux
(en px pour 720 px de haut, mise a l'echelle), contraste du damier, cadence de bascule,
reaction a l'audio (flash au kick, damier qui bascule a chaque kick, defilement accelere par
les basses).
- **Pavage du champ (#455)** : `bg_sto_tile` (curseur « Tiles », 1 a 8, defaut 1 = image identique a avant) repete le champ du Noise field en N x N tuiles qui gardent le ratio de l'image : `sto_field(q)` de `scene.frag` lit le champ en `fract(q x N)` (`core.stotex.tile_uv`, meme formule) ; les points gardent leur taille (leur grille reste en pixels), seul le CHAMP (qui decide ou ils s'allument) est repete. `bg_sto_tile_stagger` (case « Stagger tiles », grisee a 1 tuile) decale une rangee sur deux d'une demi-tuile (briques). Les bords de tuile sont aussi nets que le champ (pas de raccord force : un champ non periodique y montre une coupure). Ne pas confondre avec la texture « Tiling » (pavage de reaction-diffusion balaye par la vague). Tests : `check_front_pure` (formule), `check_bg_stochastic` (pixels).
- **Vague d'effacement du pavage (#456)** : avec la texture `tiling`, la case « Erase wave » (`bg_sto_erase`, defaut coupee = image identique a avant) ajoute un SECOND front, aux reglages propres (`bg_sto_erase_front` / `_angle` / `_curve` / `_rough` / `_origin`, memes formes que celui de dessin), qui efface l'ancien motif : `core.stotex.erase_factor(age, pos, front, speed, width)` (meme formule que `scene.frag`, `sto_front_pos` factorise la position sur un front). Le front d'effacement traverse l'ecran en `front / bg_sto_erase_speed` secondes (defaut 1,6 : il prend de l'avance sur le dessin et laisse un vide, l'aplat, entre les deux fronts) et son bord s'efface sur `bg_sto_erase_width x front` secondes. **Decision** : pas de reglage « Delay » (un effacement EN RETARD sur le dessin ne se voit pas : l'ancien motif n'existe deja plus derriere le front de dessin), on regle la vitesse. Cinq automations (angle, courbure, irregularite, vitesse, largeur), la case est non automatisable. Tests : `check_front_pure` (formule) et `check_bg_stochastic_tex` (pixels).
- **Palette « Damier » (#460)** : `bg_palette` n'a plus que trois valeurs, `damier` / `stochastique` (Noise field) / `labyrinthe` (Coral) ; `damier` a un style `bg_checker_style` = `rainbow` (ex `classic`), `duo`, `fixed` (ex `test`, « Fixed checker (80 px) »). **Migration** : `params_schema.migrate_bg_palette` (appelee par `coerce_params`) convertit une ancienne valeur `classic` / `duo` / `test` (scene, preset de fond, `gl_params.json`) sans toucher au dictionnaire de l'appelant ; `params_schema.bg_variant(values)` rend le nom a l'ancienne (ancien OU nouveau format) : c'est ce que lisent le shader (`u_bg_palette`, inchange : 0 / 1 / 2), les grisages (`gl_gui`) et le dossier automatique d'une scene (`core/scenes.fond_folder`), qui restent donc identiques. Le tirage du Full Randomizer rend le nouveau format (ses cases `bg_palettes` gardent `classic` / `duo`). Piege : ne PAS confondre `bg_checker_style` (le style) avec `bg_checker` (le contraste des carreaux, curseur). Test : `check_fond_damier_pure`.
- **Palette `test` ("Banc de test")** : copie **octet pour octet** de `SyntheticVideoStream._frame` (`test_pattern()`
  dans scene.frag, numero d'image `u_bg_frame` = horloge reelle x 30, `_bg_clock`). Aucun reglage du motif ne
  s'y applique (teinte, taille, contraste, vitesse, reaction) : carreaux de 80 px fixes. Elle reproduit un
  **defaut du flux de test** : `x*255` y est calcule en uint16 et deborde pour x > 257, d'ou un degrade coupe
  en bandes ; c'est ce qui la distingue d'Arc-en-ciel (version "propre" du meme visuel). `check_gl.py` compare
  8 images au flux de test, ecart 0.
- **Automations du stochastique** (#338) : les 12 curseurs numeriques de la palette ont leur courbe (`AUTOMATION_SPECS` : taille, regularite, variation, densite, douceur, arc-en-ciel, bordure, finesse et contraste de la texture, direction / courbure / irregularite du front), toutes **coupees par defaut** (rien ne bouge tout seul ; l'ancienne regle « le front ne tourne pas tout seul » reste vraie tant qu'on n'allume pas la courbe). Pas d'automation pour les choix (champ, paliers, texture, forme du front), les interrupteurs, la couleur de bordure ni l'intervalle des vagues du pavage (`bg_sto_tex_every`). Tous ces reglages sont des uniforms du shader, relus a chaque image : le cout d'une variation continue est nul cote CPU. Test : « stochastique (#338) » (`check_stotex`).
- **Palette `stochastique`** (halftone stochastique ; spec et plan : `docs/plans/2026-10-27-fond-stochastique-*.md`) : `stochastic_pattern()` de
  `scene.frag`, `u_bg_palette` = 3. **Grille jitteree** : une cellule de `bg_sto_size` px (pour 720 px de haut) porte un point, allume si le champ
  (evalue au centre du point) depasse son **rang** ; rang = suite R2 (`fract(c.x * 0,7549 + c.y * 0,5698)`, faible discrepance : points sans amas,
  esprit bruit bleu) + `(1 - bg_sto_regular) x hachage blanc`, modulo 1 (0 = grain aleatoire brut). **Le rang reste uniforme** quelle que soit la
  regularite (un `mix` des deux donnait une loi triangulaire : densite fausse entre 0 et 1, et qui pulsait avec les aigus). Decalage du point dans sa
  cellule 0,3 a 0,5 ; 3 x 3 cellules voisines par pixel, **rayon plafonne** a ce que ce voisinage montre (`(1,5 - decalage) x s - 1`, sinon les gros
  points etaient coupes a plat), et **une voisine hors de portee du pixel ne calcule pas le champ** (-40 % de temps GPU, image identique).
  Champs (`bg_sto_field`) : `noise` (2 octaves de bruit de valeur, hachage sans `sin`), `waves` (bandes vers `bg_angle`), `gradient` (aller-retour
  comme Duo) ; ils derivent avec `_bg_scroll`. **Types de bruit** (issue #229 ; design et plan : `docs/plans/2026-11-26-stochastique-bruits-229-*.md`) :
  8 champs (`core/sto_fields.py`, ordre de la liste) : Taches (`noise`, d'origine), Organique (`organic`, Perlin 4 octaves), Cellules (`cells`, Worley
  F1, germes qui orbitent), Reseau (`network`, F2 - F1 : bords des cellules), Veines (`veins`, cretes du bruit de gradient), Marbre (`marble`,
  domaine deforme), Vagues, Degrade ; numeros du shader : les 3 d'origine gardent 0, 1, 2. **Champ precalcule** : `gl_shaders/sto_field.frag`
  calcule la FORME du champ (0..1, derive et quart d'onde des vagues compris) une fois par image dans `Renderer.sto_field_tex` (R16F, 1/4 de la
  scene, `STO_FIELD_DOWNSCALE`, unite 5), seulement quand le stochastique est affiche ; `stochastic_pattern()` la lit au centre de chaque point
  puis applique le coup de contraste du kick et la densite. Mesure (1280 x 720, meme session, par rapport au duo) : taches +2,9 -> +1,7 ms, tous
  les champs +1,5 a +2,2 ms (la boucle des 9 points voisins domine) ; `BG_STO_COST_MS` = 4,5 ms a 1080p pour chacun. Chaque champ est ramene a
  0..1 avec une couverture de 24 a 49 % a densite 0,5 (« Densite » garde son sens). **Liste « Champ »** (`gui_fond.sto_field_menu`) : Menubutton
  de largeur fixe (`STO_MENU_PX`) + Menu, une entree par champ avec sa vignette 48 x 27 (`asset/sto_fields/<valeur>.png`, les vrais points du
  stochastique rendus par le shader de l'appli : `python tools/make_sto_icons.py [--planche fichier.png]`, a relancer si un champ change) ;
  vignettes absentes = texte seul. Full Randomizer : parmi les 8. Reglages propres : `bg_sto_vary` (le rayon suit le champ), `bg_sto_density` (decale le champ),
  `bg_sto_invert` (echange couleur 1 = points et couleur 2 = fond), `bg_sto_rainbow` (teinte des points = champ), `bg_sto_soft` (« Douceur », #223 :
  rayon x `smoothstep(rang - l, rang + l, champ)`, `l` = 0,15 x douceur, uniform `u_sto_soft` ; les points naissent et meurent en grossissant au lieu
  de s'allumer d'un coup, plus de gresillement aux bords des zones quand le champ derive ; 0 = image d'origine ; cout mesure +0,1 ms en 1280 x 720),
  `bg_sto_border` / `bg_sto_border_color` (« Taille de bordure » 0..12 px pour 720 px de haut et « Couleur de bordure », #219 : uniform `u_sto_border`,
  anneau trace DANS le contour du **groupe** : des points qui se touchent ou se chevauchent n'ont qu'UNE bordure autour de l'ensemble, jamais a l'interieur
  d'un autre point. Le shader accumule dans la boucle des 9 cellules la couverture de l'union des points en 12 echantillons a bw (et 0,55 bw) autour du
  pixel ; un pixel est en bordure si un echantillon est hors de l'union ; un pixel a plus de bw + 1 px sous la surface d'un seul point est interieur
  (raccourci, sans echantillon). Le point isole garde sa taille et la grille ne change pas ; bordure >= rayon = disque plein pour un point isole (un
  groupe garde son interieur) ; 0 = image d'origine. Cout (1080p, AMD) : +1,4 ms a 2 px, +5,2 ms a 12 px (`core.safety.BG_STO_BORDER_*`, compte dans la securite GPU).
  Le Randomizer la tire une fois sur deux, 1 a 4 px, blanc / noir / couleur 2),
  `bg_sto_levels` (« Paliers de taille », #222 : `continuous` / `2` / `3`, uniform `u_sto_levels` ; en paliers le rayon vaut
  `0,5 x s x (palier + 1) / n` avec `palier = min(floor(champ x n), n - 1)` : taille fixe selon le champ, facon trame d'imprimerie ; remplace
  la variation de taille et la croissance aux basses, mais les basses haussent le champ donc des points passent au palier suivant ; se combine avec
  douceur et bordure ; `continuous` = image d'origine ; le Randomizer tire continu une fois sur deux, sinon 2 ou 3),
  **texture de la tache** (`bg_sto_tex` = `none` / `wave` / `tiling`, #220 ; spec : [docs/plans/2026-11-26-stochastique-texture-220-design.md](../plans/2026-11-26-stochastique-texture-220-design.md) ; la tache = l'union
  des points, la texture est un masque `sto_texture(p)` en coordonnees ecran, continu a travers tous les points, qui eclaircit la couleur du point
  (assombrie si elle est deja claire : `bg_sto_tex_contrast`), la bordure restant par-dessus ; `none` = image d'origine). **Onde** : lignes horizontales
  d'espacement 12 px x `bg_sto_tex_scale` (pour 720 px de haut), cisaillees par un sinus continu (jamais de recouvrement) ; `core.stotex.wave_params` : basses =
  amplitude, aigus = frequence, mediums = vitesse de la phase (integree : `_sto_phase`), kick = epaisseur, `bg_react` = 0 : lignes droites. **Pavage** : la tuile
  de Gray-Scott du remplissage du texte (`Renderer.text_tile`, **partagee**, meme cache disque ; tant qu'elle n'est pas prete : aplat) lue deux fois, vague
  courante et precedente (decalages `core.stotex.epoch_offset`), front de forme reglable (voir **Front de la vague** plus bas ; `sweep_tau`, `front_times`) : derriere le front le motif pousse
  (formule de `textfx.fill_reveal`), devant lui l'ancien reste puis est efface. `core.stotex.SweepClock` : une vague toutes les `bg_sto_tex_every` s, ou toutes
  les `bg_sto_tex_bars` mesures sur le temps 1 (`DownbeatGate`, `since_down`) avec `bg_sto_tex_sync`, repli en secondes sans temps 1 connu et garde-fou en
  silence (`max(4 x mesures, 8)` s). **Front de la vague** (issue #249 ; spec et plan : `docs/plans/2026-11-27-front-onde-249-*.md`) : avant, le front
  suivait `bg_angle` (« Angle du degrade »), dont l'automatisation est active par defaut (sinus 53 s, 20 a 160 degres) : il pivotait tout seul. Il a
  maintenant ses reglages (`bg_sto_front` droit / cercle / arc / organique, `_angle` direction 0 = de la gauche, `_curve`, `_rough`, `_origin`
  centre / cote), **aucune automatisation** ; `bg_angle` ne sert plus qu'au degrade et au champ. Seule la facon de calculer `pos` (0 depart, 1 arrivee) change,
  `tau = age - pos x duree` et toute la synchro (BPM, mesures, croissance) sont intacts. `core.stotex.front_pos` (replique de `scene.frag`, uniforms
  par `front_uniforms`) : **droit** = projection d'avant ; **cercle** = distance au centre (unites isotropes, hauteur = 1), normalisee sur les quatre coins ;
  **arc** = distance a un point hors cadre du cote d'ou vient la vague, a `1 / (1/40 + courbure x 39/40)` demi-etendues du centre (courbure 0 = presque droit,
  1 = origine au bord) ; **organique** = cercle (origine centre) ou arc (origine cote) + `rough x 0,25 x (2 n - 1)`, n = bruit de valeur a deux octaves
  (cellule 0,35, hachage de `core.reaction._zhash`), decale par epoque (`epoch_offset` x 37 : un autre bord a chaque vague, fixe pendant la vague). Les
  anneaux restent ronds a l'ecran quel que soit le cadre. **Compatibilite** : defaut `straight`, direction 0 ; une scene enregistree avec un autre
  angle de degrade voit son front partir de la gauche. Verifie en pixels pendant la PREMIERE vague (seul ce que le front a traverse est eclairci :
  `check_bg_stochastic_tex`). GUI : lignes « Front de la vague », « Direction du front », « Courbure », « Irregularite », « Origine » (grisees selon la forme,
  `sto_box`) ; « Angle du degrade » n'est plus actif pour le pavage seul. Randomizer : tire avec le pavage, apres le reste. Unites de texture : la tuile (ou une texture vide) sur l'**unite 5** de la passe de scene. Cout : un masque par pixel
  couvert (onde : un `sin` ; pavage : deux lectures de tuile) ; le Randomizer tire aucune une fois sur deux) ; `bg_hue` et `bg_speed`
  s'appliquent, pas le damier (grise par `gui_gates`). **Son** (`u_sto_au`, niveaux du fond `bg_au` x `bg_react`) : basses = densite + taille,
  kick = coup de contraste du champ + quart d'onde des vagues par kick, aigus = scintillement (`Renderer._sto_flick`, phase integree : chaque point
  change de rang a son tour, `fract(rang + epoque x 0,618)`, donc aussi en bruit bleu). Reglages de la GUI dans `sto_box` (bloc « Fond genere »,
  visible seulement pour cette palette). Le Full Randomizer la tire une fois sur quatre. **Cout mesure** (Radeon integre, fenetre 1280 x 720 ; la
  scene est rendue a la taille de la fenetre, pas a `--render-size`) : Duo 1,75 ms, stochastique bruit 4,0 ms, vagues 3,1 ms, donc ~+5 ms (bruit)
  et ~+3 ms (vagues) en 1080p plein ecran ; **compte par la securite GPU du VJ** (`core.safety.background_cost`, `BG_STO_COST_MS` : le fond n'est
  jamais coupe, mais les effets de la scene suivante sautent a temps, et un fond deja affiche n'est pas compte deux fois). Limite : approximation du
  bruit bleu (plan B : texture void-and-cluster). Ce n'est PAS un motif de reaction-diffusion (taches qui ne se touchent jamais et se soudent en
  lignes, type motif de Turing) : les points sont independants et se touchent quand la densite monte ; la reaction-diffusion est une autre palette.
  `check_gl.py` : `check_bg_stochastic` (pixels : densite, regularite mesuree par blocs, variation, inversion, arc-en-ciel, teinte, champs,
  resolution, derive, son, reaction 0) ; schema, scene rejouee, GUI et Randomizer dans leurs verifications.
- **Palette `labyrinthe`** (reaction-diffusion, motif de Turing ; spec et plan : `docs/plans/2026-10-27-fond-labyrinthe-*.md`) : taches qui se
  repoussent (jamais collees) et se soudent en lignes sinueuses, en trois couches colorees decalees (le look du pull montre par l'utilisateur).
  **Simulation Gray-Scott sur le GPU** : `engine/reaction.py` (`ReactionDiffusion`, possedee par le `Renderer`, creee au premier besoin) +
  `gl_shaders/rd_step.frag` (laplacien 3 x 3, Du 1, Dv 0,5, dt 1) ; logique pure dans `core/reaction.py` (`feed_kill`, `grid_size`, `Plan`, `substeps`,
  germes). Etat **RG32F** (repli RG16F) en ping-pong sur une **grille affichee fixe** de 384 x 216 (/ `bg_rd_scale` ; la grille simulee est plus petite, voir « Grille reduite »), bords en boucle, independante de la
  fenetre ; changer d'echelle recopie l'etat (bilineaire, numpy). **Piege du demi-flottant** : en RG16F un increment `F x (1 - U)` plus petit que le
  demi-ulp pres de 1 est perdu, et le motif se figeait en un point fixe d'arrondi apres ~15 s (vu en revue, test « se reorganise encore apres
  10000 pas ») ; il faussait aussi le reglage des taches. `bg_rd_shape` interpole (F, K) de **taches (0,0367 ; 0,0649)** a **labyrinthe
  (0,0290 ; 0,0570)** (valeurs classiques ; en RG32F : 238 taches regulieres, aucun contact, motif toujours actif). Etat initial : 40 germes (graine fixe), refait a chaque activation de la palette et a chaque nouveau
  Renderer (ouverture de la projection). Garde-fou : toutes les 2 s, moyenne de V (mipmaps 1 x 1) ; motif eteint = ressemee. Temps simule :
  600 / s x `bg_rd_speed` (#339) x (1 + basses), `dt` deja multiplie par le tempo (tempo 0 = fige).
  **Vitesse du motif** (issue #319 ; spec : `docs/plans/2026-12-08-rd-vitesse-319.md`) : `bg_rd_speed` (0,25 a 16 depuis #407, 8 avant ; defaut 1, portee `bg`) est le **seul** reglage de vitesse
  du motif du labyrinthe (#339 : avant, il multipliait la Vitesse du fond `bg_speed`, qui reste celle du defilement des degrades ; le moteur, la securite GPU et la ligne
  du maximum possible ne lisent plus que `bg_rd_speed`). **Migration** : `coerce_params` convertit une scene ou un preset d'avant (palette labyrinthe, `bg_speed`
  present, pas de `bg_rd_speed`) en posant `bg_rd_speed = bg_speed` (ramene a la plage), la vitesse du motif ne change pas ; un `bg_rd_speed` deja present est
  respecte (les scenes sauvees entre #319 et #339 avec `bg_speed` different de 1 vont a `bg_rd_speed` seul : non converties, cas rare). Curseur « Vitesse du motif » sous « Taille du motif ». La ligne « Vitesse » du fond est grisee pour Coral (comme pour la mire) : elle n'y fait que defiler les degrades.
  **Grille reduite** (#407 : la vitesse ne depend plus de la taille du motif ; avant, x6 au plus a l'echelle 1 et x1 a 0,3) : `core.reaction.Plan` (`reduce`, `dt`, `gain`).
  Diviser la diffusion par `reduce`^2 donne le meme motif avec `reduce` fois moins de cellules dans chaque sens, et rend stable un pas de temps plus grand
  (`dt` x `ds` <= 1 ; rupture mesuree a 1,1). `PLAN` : grille / 2, pas de duree 3, soit ~12 fois moins de calcul ; `PLAN_DENS` (racine de 2, 1,8) quand une densite variable est
  choisie, car elle divise deja la diffusion par 4 au plus dense. `gain` corrige le motif, qui sort un peu trop fin sur une grille grossiere (depend de la forme, cale par balayage).
  `substeps` rend (nombre de pas, duree) : la duree s'ajuste, le temps simule est exact a chaque image et il n'y a plus de reste a reporter. **Affichage** : une passe Catmull-Rom par
  image (`gl_shaders/rd_upscale.frag`, `ReactionDiffusion.shown`) ramene l'etat a la taille de la grille affichee ; `scene.frag` n'a pas change. **Fidelite** (`check_reaction_sim`, contre la grille
  entiere `FULL`) : part couverte a 0,03 pres et taille des lignes a 5 % pres, points / lignes / taches, 16 et 32 bits ; en points purs, quelques-uns sont un peu plus ovales. Le motif n'est
  pas le meme au pixel pres qu'avant. **Plafond** : `MAX_CELL_STEPS` 12,5 millions (32 bits) / `MAX_CELL_STEPS_HALF` 20 millions et `MAX_STEPS` 110 ; `speed_cap` depasse 16 a toutes les
  tailles, sauf avec la densite variable aux tailles fines (~x7,8 en 16 bits, ~x4,9 en 32 bits a 0,3) : une ligne a hauteur fixe sous le curseur le dit (« Plafonne a xN par la Density map »),
  vide sinon. La securite GPU (`step_load`, `core.safety.background_cost`) suit la grille simulee et `bg_rd_speed`. **Cout mesure** (Radeon integree, 1080p, taille 0,3, image entiere ; Duo seul
  2,8 ms) : x1 4,0 ms (6,7 avant, deja plafonne), x4 4,9, x8 6,0, x16 8,0 ; avec symetrie (32 bits) 4,8 / 6,5 / 8,7 / 13,3 ms.
  **Redessin continu** (#532, `bg_rd_redraw` : none / wave / living, affiche « Redraw » : Off / Wave / Living ; Off par defaut = image identique bit pour bit, aucune passe de plus).
  `core.reaction.RedrawClock` (une par `Renderer`) avance en temps SIMULE : le redessin suit Pattern speed et se fige avec le tempo. Il rend un `Redraw`, pose dans `Zone.redraw`.
  *Wave* : une bande (`WAVE_WIDTH` 0,18 hauteur, front ondule) ou (F, K) glisse vers `WAVE_FK` traverse l'image en `WAVE_TIME` 2400 unites (4 s a x1) / `bg_rd_redraw_rate` (0,25 a 2), dans
  le sens `bg_rd_redraw_angle` ; l'enveloppe du kick x reaction du fond la presse (`WAVE_KICK`). Derriere elle, un **semis** calcule dans `rd_zone.frag` (`sow_at`, 2e canal de la texture
  de densite, lu par `rd_step.frag` seulement quand il sert) : mailles de `SOW_CELLS` 17 cellules affichees, 60 % semees (`SOW_SHARE`), position au hasard, autres tirages a chaque passage. Le
  semis est en coordonnees repliees : il suit la symetrie, n'encombre pas la file des kicks et n'est pas arrete par « Only against pattern ». **Pieges mesures** : maille de 13 pleine = les
  germes s'affament et meurent ; mailles toutes semees = des rangees visibles et des lignes qui restent des points ; germe tenu moins de ~150 unites = il meurt (la zone semee s'allonge donc
  avec l'allure). A x16 la bande avance de presque sa largeur par image : bande et semis s'allongent de l'avancee (`stretch`), rien n'est saute.
  *Living* : couple (F, K) `LIVING`, de (0,018 ; 0,055) a Shape 0 a (0,018 ; 0,051) a Shape 1, qui ne se stabilise jamais. La bascule glisse en `LIVING_TIME` 1500 unites et seme chaque
  maille une fois : sans ce semis un motif installe s'eteint presque entierement. V y plafonne plus bas : `LIVING_GAIN` 1,25 a l'affichage (dans la passe d'agrandissement). Un kick y seme
  jusqu'a `LIVING_KICK_SEEDS` 9 germes de plus, selon la reaction. **Instant colonization ignore la bande** : elle replanterait la meme tuile a chaque passage, l'inverse d'un redessin (elle
  sert toujours aux masques et au Vide). **Mesures** (`check_rd_redraw`) : en deux passages tout l'ancien motif est efface, couverture revenue a 0,02 pres ; Living : 53 a 73 % des cellules
  bougent (ecart de V > 0,05) en 600 unites apres 12000, couverture 0,18 a 0,20 ; bascules : jamais moins de 60 % de la couverture d'avant. Cout (Radeon integree, 1080p) : +0,4 a +1,0 ms,
  +1,8 ms a la taille 0,3 et x16 ; compte par `BG_RD_ZONE_COST_MS`. Full Randomizer : une fois sur trois. Rate et Angle automatisables, coupes par defaut.
  **Mesures** (banc d'essai jetable, AMD Radeon integre, RG16F, 2 pas) : 0,25 ms a 768 x 432, 0,60 ms a 1280 x 720 (~0,05 / 0,12 / 0,30 ms le pas a 384 x 216 / 768 x 432 /
  1280 x 720) ; fusionner deux pas en une passe est PLUS lent (x0,8), l'arrondi stochastique ne coute rien ; laplacien en 4 lectures bilineaires x1,2 a x1,4 (#322) ; « petit motif
  ET expansion tres rapide » = motif deja forme plante dans les zones nouvelles (#321). Rendu (`scene.frag`,
  `labyrinth_pattern`, palette 4, texture unite 6) : V lu trois fois a 120 degres d'ecart (`bg_rd_offset`), seuil 0,25 anti-crenele, couches
  `bg_rd_color1/2/3` sur `bg_rd_ground`, puis `bg_hue`. **Son** (x `bg_react`) : basses = forme + 0,4 (vers les lignes) et vitesse, chaque kick seme
  3 germes (`kick_seeds`), l'enveloppe du kick ouvre l'ecart (x 2,5) via `core.reaction.gap_open` : zone morte sous 0,25 (0,3 avant #498 : l'enveloppe du kick est plus courte), ouverture en ~0,05 s et fermeture en ~0,12 s (#312 : l'ouverture etait immediate, chaque kick, vrai ou faux, decalait les trois couches d'un coup en une image : le labyrinthe sautait et gresillait ; maintenant au plus 0,28 d'ouverture par image a 60 i/s, pic ~0,65 a 0,75 soit un ecart x2 ; sans la zone morte, l'ecart suivait chaque fremissement de l'enveloppe : vibration constante des liseres quand `bg_rd_offset` > 0). Un kick tombe pendant une division : deux blobs colles un instant (normal).
  **Colonisation instantanee** (issue #321 ; spec et plan : `docs/plans/2026-12-09-rd-plantage-321*.md`) : `bg_rd_instant` (0 a 1, defaut 0 = rien de change ni de calcule, portee `bg`).
  Une zone qui s'ouvre (`gone` passe sous 0,5 : masque ou Vide qui derive) recoit un motif deja forme au lieu de se remplir depuis ses bords : `state = mix(state, tuile, bg_rd_instant)`
  (`gl_shaders/rd_plant.frag`, passe dans `ReactionDiffusion._plant`). Les cellules vivantes ne sont pas touchees. Tuiles : atlas de 5 motifs murs periodiques
  (`core/plant.py` : `TILE` 512 x 512, formes 0 / 0,5 / 1 / 1,5 / 2, `PLANT_STEPS` 2000, `STEPS_PER_FRAME` 12), calcules par tranches avec `rd_step.frag` (`engine/plant.py`
  `PlantAtlas`, jamais en un bloc) puis gardes sur disque (`rd_plant_atlas.npz` a cote de `gl_params.json`, cle `plant_key()`, reprise partielle) ; la tuile est lue aux
  coordonnees repliees de la cellule + un decalage qui derive lentement. Tant que l'atlas n'est pas pret : aucun effet ; ligne « Tuiles en preparation : 40 % » sous le curseur
  (`s.status["rd_plant"]`). `gone` = 3e cible de rendu (RGBA32F, seulement quand le plantage est demande). Cout : `core.plant.PLANT_COST_MS` dans la securite GPU quand le reglage > 0.
  **Limites** : un masque coupe d'un coup ne plante pas tout l'ecran (le motif repart des bords) ; seules les zones (masque / Vide) plantent, pas les graines des kicks.
  **Cout** : +0,6 ms a 1280 x 720 ; `core.safety.BG_RD_COST_MS` = 1,0. Bloc `rd_box` dans « Fond genere ». Le Full Randomizer la tire une fois sur
  cinq. `check_gl.py` : `check_reaction_pure` (pur), `check_reaction_sim` (vivant a trois formes, taches separees et regulieres, lignes, germes,
  echelle, garde-fou), `check_bg_labyrinthe` (pixels : couches, teinte, taille de fenetre, tempo, son, reaction 0, changement de palette).
  **Zones, symetries, epaisseur** (issue #102 ; spec et plan : `docs/plans/2026-11-01-labyrinthe-evolution-*.md`) : axe interne de forme **0..2**
  (`core.reaction.shape_feed_kill` : 0 points `SPOTS`, 1 lignes `MAZE`, 2 taches `BLOB` = (0,044 ; 0,060), trouve par `tools/rd_sweep.py` : grosse
  masse pleine percee de trous, ~50 % de l'image ; la bande utile est etroite, au-dessus de F 0,04 un K de 0,058 ou moins envahit tout). **Carte de
  forme** (`bg_rd_mix` variete, `bg_rd_drift` derive) : `gl_shaders/rd_zone.frag` calcule (F, K) par cellule **une fois par image** (texture RG32F,
  unite 1, lue par `rd_step.frag` ; recalculee a chaque pas elle coutait jusqu'a +11 ms en rotation sur Intel UHD 605) : bruit de valeur periodique
  a 2 octaves (`ZONE_CELLS` 5 x 3), temps integre `Renderer._rd_zone_t` (`ZONE_SPEED` x drift x dt du tempo, seulement quand des pas sont faits) ;
  une ligne qui entre dans une zone > 1 s'agglomere. **Symetrie de colonisation** (`bg_rd_sym` none / mirror_lr / mirror_tb / quad / rot,
  `bg_rd_branches`, `bg_rd_free` Liberte) : germes en orbite (`core.reaction.colonize`, ~40 au total via `base_seed_count`, decalage et rayon
  x Liberte, deterministes), zones lues aux coordonnees repliees (rotation : repli en miroir dans le secteur, pas de couture) + bruit non replie
  x Liberte, et un faible bruit de V (`FREE_NOISE`, sans effet mesurable : ce sont les germes et les zones qui liberent le motif). **Mesure** : la
  REPARTITION (part de V > 0,25 par bloc) reste en miroir (0,89 a Liberte 0,1 apres 10 s, 0,19 sans symetrie), les pixels se liberent en ~10 s ;
  Liberte 0 = miroir parfait qui ne se defait jamais (calcul deterministe). **Un motif deja installe ne prend pas la symetrie** (elle ne vit que dans les germes) : changer `bg_rd_sym` (ou `bg_rd_branches` en rotation) relance donc le motif des germes (`Renderer._rd_sig` / `_rd_want`, apres `RESEED_DELAY_S` 0,4 s de stabilite pour qu'un curseur en mouvement ne relance pas a chaque cran) ; variete, liberte, forme, derive et epaisseur (automatisables) ne relancent jamais. Germes en file (`queue_seeds`, 32 au plus, 4 par pas ; 4 sans symetrie
  comme avant). **Epaisseur des couches** (`bg_rd_layers`, `LAYER_SPREAD` 0,05) : seuils 0,20 / 0,25 / 0,30, couche 1 (dessous) epaisse, couche 3
  (dessus) fine : liseres emboites visibles meme sans ecart (V plafonne vers 0,35 : un seuil plus haut fait disparaitre la couche du dessus).
  **Zones vides et denses** (`bg_rd_void`, curseur « Vide », 0 par defaut ; contre la monotonie d'un motif qui remplit toujours tout l'ecran) : un
  second bruit a grande echelle (`VOID_CELLS` 3 x 2, autre graine, derive a `VOID_SPEED` x celle des formes), dans `rd_zone.frag` ; au-dessus du seuil
  `void_threshold(void)` (0,92 -> 0,6 : ~0 % a ~53 % de vide, mesure sur 12 cycles de derive) (F, K) glisse vers `VOID_FK` (0,037 ; 0,071), au-dela de la
  limite d'existence du motif : la matiere s'eteint, et le bord s'amincit en points epars (`VOID_EDGE`) ; sous `DENSE_THR` 0,5 (~13 % de l'image) la
  forme est tiree vers les taches (`DENSE_PULL`, x Vide : nid d'abeille, plus de matiere). Les vides suivent la symetrie (bruit replie, Liberte). Une
  zone qui se libere est recolonisee par les bords et les germes des kicks (ceux tombes dans un vide meurent). `u_zoned` (rd_step.frag) = carte lue
  si mix > 0 ou void > 0 ; a 0 partout : bit pour bit l'ancien comportement. **Valeurs neutres** (mix 0, layers 0, sym none, void 0) = simulation et
  image identiques bit pour bit a la version d'avant. Automations actives par defaut : forme, ecart, variete, epaisseur, liberte, vide (0,15 a 0,6,
  periode 107 s ; pas derive ni symetrie). Securite GPU : `BG_RD_ZONE_COST_MS` 1,5 ms si mix > 0 ou void > 0 ou masque.
  **Masque d'expansion** (issue #178 ; spec et plan : `docs/plans/2026-11-27-masque-rd-178-*.md`) : limite ou la matiere a le droit de vivre (le motif se
  revele dans des cercles, bandes, un degrade ou un bruit qui derivent). `bg_rd_mask` (none / circles / bands / gradient / noise, none par defaut),
  `_count` (1..8 zones), `_size` (0,1..0,9, part de l'image vivante), `_angle`, `_soft` (bord 0 net .. 1 progressif), `_invert`, `_drift` (0..2 x
  `MASK_SPEED` 0,05 cycle / s) ; automatisables (coupes par defaut) : taille, angle, douceur, derive. **Meme mecanisme que le Vide** : dans `rd_zone.frag`,
  `mask_at(fold(uv))` donne m (1 = vit) et `gone = 1 - (1 - gone_vide) x m` : (F, K) glisse vers `VOID_FK` ; aucune passe de plus (un germe tombe hors zone
  meurt tout de suite). Formules pures et repliquees : `core.reaction.mask_value` (Python) / `mask_at` (GLSL), `mask_uniforms` prepare tout cote Python ;
  GPU = CPU a 0,014 pres (bruit) ou mieux (`check_rd_mask`). Cercles : reseau de `count` cellules par hauteur, rayon `min(sqrt(size / pi), 0,5)` (la part
  vivante plafonne a ~78 %) ; bandes : periode 1 cellule, part `size` ; degrade : rampe triangulaire ; bruit : `pnoise` a deux octaves a `mask_cells(count)`
  cellules (3 zones = `VOID_CELLS`, au moins 2 par axe), indices decales de `MASK_SALT` (hache(0, 0) = 0 : un reseau d'une cellule serait plat), seuil
  `MASK_NOISE_CENTER` + (size - 0,5) x `MASK_NOISE_SPREAD` (calibre : part vivante 0,23 / 0,40 / 0,68 pour size 0,3 / 0,5 / 0,7 a 3 zones). Derive :
  `Renderer._rd_mask_t` (integre comme `_rd_zone_t`, fige a tempo 0, publie dans `s.status["rd_mask_t"]`) ; les bandes bouclent a t = 1, les cercles a 5.
  Pas de « Liberte » dans le masque (il reste replie strictement par la symetrie). **Cout mesure** (Radeon integree, grille 1280 x 720) : carte
  seule 0,63 ms -> avec Vide 1,46 ms ; + cercles +0,08 ms, + bruit +0,4 ms (dans les 1,5 ms de `BG_RD_ZONE_COST_MS`). **GUI** (`gui_fond.py`) : « Masque »
  (radio), « Apercu du masque » (vignette 96 x 54 calculee en Python par `mask_value` sur le temps de derive publie, redessinee a ~4 Hz seulement si
  un reglage ou la derive change ; **piege Tk** : les rappels d'une variable partent du plus recent au plus ancien, le rappel de la vignette lit la
  variable et non `params`, pas encore a jour) + Inverser, curseurs grises sans forme. Randomizer : une fois sur trois (tire apres tout le reste).
  Un masque qui bouge plus vite que le motif ne le suit pas (la zone reste vide tant qu'aucun germe n'y tombe) : `MASK_SPEED` est lent a dessein.
  **Densite variable** (issue #160 ; spec et plan : `docs/plans/2026-11-27-densite-rd-160-*.md`) : des lignes plus serrees pres d'un « aimant » (foyers) ou dans des
  zones, plusieurs densites dans la meme image (ferrofluide). **Methode** (mesure : le laplacien x `ds` donne une longueur d'onde en racine de `ds` :
  16,1 cellules a ds 1, 11,3 a 0,5, 7,7 a 0,25) : `rd_zone.frag` ecrit en 2e sortie (`f_ds`, texture `ReactionDiffusion.ds_tex`, RG16F depuis #532 : le 2e canal porte le semis du redessin) un facteur de diffusion
  par cellule, `rd_step.frag` fait `lap *= ds` ; `ds` <= 1 (au-dela : instable, `Du` = 1 `dt` = 1), donc **plus serre** que la taille reglee, jamais plus large.
  `u_ds_on` (0 sans densite) : **aucune lecture de plus** sans densite (une premiere version, RGBA32F, coutait +1,3 ms par image pour tous les labyrinthes
  zones ; la texture a part ne coute rien hors densite). Reglages `bg_rd_dens` (none / magnet / zones), `_amount` (0..1, ds = 1 - 0,75 x intensite x d),
  `_reach` (0,1..1 : rayon d'un foyer `DENS_R0` + `DENS_R1` x portee en hauteurs d'image, ou finesse des zones), `_count` (1..4 foyers), `_drift`
  (x `DENS_SPEED` 0,03 cycle / s) ; automatisables (coupes) : intensite, portee. Formules pures `core.reaction.dens_value` / `diffusion_scale` / `dens_points`
  (foyers deterministes qui derivent sur le tore, `_zhash`) / `dens_dist` (distance sur le tore, repere isotrope) / `dens_uniforms`, repliquees en GLSL ; zones =
  bruit du masque (`pnoise_salt`, `mask_cells(8 - 6 x portee)`), `smoothstep(0,35 ; 0,8)`. Repliees par la symetrie. Derive : `Renderer._rd_dens_t` (comme le
  masque). **Mesure** : longueur d'onde 8,9 cellules pres du foyer contre 16,1 loin (`check_rd_dens`, simulation 9000 pas, grille 384 x 216) ; cout (Radeon
  integree, 1280 x 720, 10 pas) : Vide seul 7,2 ms (inchange), + aimant ~+0,3 a +0,5 ms, + zones ~+0,5 a +0,7 ms (`BG_RD_ZONE_COST_MS` 1,5 ms couvre la carte).
  Piege : le motif met des centaines de pas a se reorganiser, une derive rapide laisse des traces. GUI : « Densite » (radio) + 4 curseurs (grises sans mode,
  foyers seulement pour l'aimant). Randomizer : une fois sur trois, tire apres le masque.
  **Apparitions** (issue #187 ; design et plan : `docs/plans/2026-11-26-labyrinthe-apparitions-187-*.md`) : en cours de route les nouvelles
  taches ne viennent QUE des germes des kicks. `bg_rd_spawn` (curseur « Apparitions », 1 par defaut) = part des kicks qui sement
  (`core.reaction.kick_spawns`, tirage deterministe par kick ; 0 = le motif grandit seul depuis ses bords). `bg_rd_bud` (case « Seulement contre
  le motif », 0 par defaut) = bourgeons : `rd_step.frag` (`u_bud`, `touches_matter`) ne pose un germe que si l'une de 8 lectures de V sur un cercle
  de 2 x rayon + 2 cellules depasse `BUD_LEVEL` 0,1 (grille en boucle comprise) ; `BUD_SEEDS` 4 candidats par kick au lieu de 3 (une partie tombe
  dans le vide et est jetee). Germes initiaux, relance de symetrie et garde-fou (`watch`, jamais d'ecran vide) : inchanges. Les taches qui se
  divisent ne sont pas des germes (croissance du motif). Defauts = simulation et image identiques. Full Randomizer : apparitions 0,4 a 1, bourgeons
  une fois sur trois (tires apres les autres reglages). **Non verifie** : ressenti au videoprojecteur avec de la vraie musique.
  **Taille du motif** (`bg_rd_scale`, 0,3 a 2) : automatisable (courbe 0,6 a 1,6, periode 127 s, **coupee par defaut** : chaque changement de
  taille floute un peu le motif). `ReactionDiffusion.ensure(scale, now)` recopie l'etat sur le GPU (passe de recopie bilineaire, ~0,1 ms ; l'ancien
  numpy coutait ~12 ms) et, avec `now`, ne change la taille de la grille qu'une fois par `RESIZE_MIN_S` (0,4 s). Echelle 0,3 = grille affichee de 1280 x 720,
  simulee en 640 x 360 (voir « Grille reduite », #407). `core.reaction.step_load` entre dans l'estimation de la securite GPU.
  **Demi-precision sans symetrie (#225)** : quand `bg_rd_sym` = `none`, l'etat est en **RG16F** (`ReactionDiffusion.half`, `reset(half=)`, reallocation
  au changement de symetrie) : il y stocke **W = 1 - U** (shader `u_w` : `W' = W + lap(W) + U V^2 - F W`, le chemin RG32F reste identique bit pour bit,
  verifie par empreinte) et le shader arrondit **stochastiquement** (bruit de +-1/2 ulp avant l'ecriture : V varie de ~1e-4 par pas, sous l'ulp 2,4e-4,
  sans cela le motif se figeait). La Liberte (bruit de V) exige 32 bits : avec une symetrie l'etat reste en RG32F. Plafond `MAX_CELL_STEPS_HALF` et `HALF_STEP_COST` (0,55) dans `step_load` / securite GPU. Carte (F, K) toujours en RG32F. Mesure (AMD) :
  echelle 0,3 +5,7 -> +5,0 ms avec 2 fois plus de pas ; echelle 0,5 +3,9 -> +2,5 ms. Le motif n'est plus identique au pixel pres (meme nature).
  `check_gl.py` : `check_reaction_pure` (chemin, orbites, file), `check_reaction_sim` (regime taches, chemin vivant), `check_rd_zones`,
  `check_rd_symmetry`, `check_bg_labyrinthe` (tempo 0, relance a la symetrie, rafale, epaisseur).
  **Fluidite** (issue #189 ; spec : `docs/plans/2026-11-19-labyrinthe-fluide-189.md`) : le motif « claquait » a la naissance d'une tache, a la
  soudure de deux points et a la rupture d'une ligne (une image = ~10 pas : le pont franchit le seuil 0,25 +/- 0,02 d'un coup ; un germe etait un
  disque plein de V = 1 pose en un pas). Deux corrections : (1) **affichage lisse** : `ReactionDiffusion.smooth(alpha)` garde une copie affichee
  (ping-pong, meme format que l'etat, une passe a la taille de la grille, cout negligeable) qui rattrape l'etat (`mix(affiche, etat, alpha)`,
  `core.reaction.display_alpha(dt reel, bg_rd_smooth)` : tau = 0,25 s x fluidite, independant de la cadence, `dt` REEL et non multiplie par le
  tempo : un motif fige est rejoint) ; `scene.frag` lit `display` (texture unite 6). La simulation n'est pas touchee. Grille neuve ou redimensionnee :
  l'affichage repart de l'etat ; reactivation de la palette : recopie (alpha 1) ; relance (garde-fou, symetrie) : fondu. (2) **germes doux** :
  profil gaussien de hauteur `SEED_PEAK` 0,4 (moitie au rayon, rien au-dela de 2 rayons, `seed_value`, meme formule dans `rd_step.frag`), la
  simulation fait grandir la tache elle-meme ; l'etat initial (`reset`) garde ses disques pleins. **Mesure** (`check_rd_fluide`, kick toutes les
  20 images, aire qui bascule d'un coup dans une fenetre 9 x 9 cellules) : 80 cellules sur 81 avant, ~60 avec les germes doux seuls, ~17 avec la
  fluidite 0,5 par defaut (6 a 10 a la naissance) ; sans kick l'evolution ne fait basculer que ~7 cellules par image (pas de vrai saut). Curseur
  « Fluidite » (`bg_rd_smooth`, 0,5 ; 0 = affichage brut). Bord : jamais plus fin que `0,7 x fwidth(V)` (grille fine sur grand ecran).
- Les phases d'animation (`_bg_scroll`, `_bg_flip_t`) sont **integrees image par image**
  (`dt * vitesse`), pas calculees par `vitesse * temps` : changer la vitesse dans la GUI ne
  fait jamais sauter le motif.
- Le producteur ffmpeg continue de tourner en mode motif (negligeable, et le retour au
  spectre est instantane) ; la GUI n'affiche alors plus son statut.
- Le logo et tous les effets post-traitement s'appliquent aussi au motif.

- **Analyzer : reglages qu'on contournait, corriges a la source** (signales par casual-overlay, repris par audio2wave ; `check_bar_gap` et
  `check_line_resolution` verifient le nouveau comportement, vrai filtre ffmpeg a l'appui) : (1) `bar_gap` >= 1 faisait un separateur noir plus
  large que la barre = ecran noir (preset `devil` a 1,4) : plafonne a `MAX_BAR_GAP` = 0,7 dans `build_filter` ET dans la plage du curseur ;
  (2) analyzer en courbe (`--shape line`) = escalier flou avec 128 points / fenetre de 512 : 400 points (`LINE_ANALYZER_BARS`) et fenetre de 2048
  (`LINE_WIN_SIZE`) par defaut. Overlay n'y touche plus (`limit_bar_gap` et `sharpen_line` supprimes).

## Fond Live dessine en OpenGL (#501)

Le spectre d'audio2wave_live (`--style analyzer`) est dessine par `engine/live_mode.py` + `gl_shaders/mode_live.frag` depuis le tampon de l'analyse commune : **aucun ffmpeg de
capture, une seule ouverture du micro**, une image par image d'ecran. `engine/live_link.py` (sans GL, importable partout) dit qui dessine : `covers(s)`, `active_source(s)`.
`CASUAL_LIVE_FFMPEG=1`, ou l'absence de numpy / moderngl, rend tout le mode au `ProducerManager`.

- **Meme dessin** : formules mesurees sur le vrai `showfreqs` : amplitude = |X| / somme des w^2 (un sinus d'amplitude A donne 2A/3) ; colonnes `log` = `w - w^((n-f-1)/(n-1))` (graves
  etales), `rlog` = `w^(f/(n-1))` (aigus etales), `lin` = proportionnel. `resolve_gain`, `live_win_size`, `resolve_bars` d'audio2wave sont appeles, pas recopies.
- **Mouvement** : montee immediate, `averaging` ne regle que la retombee (duree = (images - 1) / 30 s, la meme a 60 et a 144 Hz).
- **Attaques** : une fenetre de Hann ne voit un son neuf qu'a moitie de sa duree (16 ms en barres, 64 ms en courbe). Un deuxieme spectre, dont la fenetre redescend en 6 ms du cote du
  present, est ajoute la ou il depasse 1,4 fois ce que les sons stables y laissent fuir (`LiveTracker._leak`). **Piege** : sans cette table de fuite, chaque note stable
  s'entoure d'une jupe large. Mesure : un tic atteint 70 % de sa hauteur en 5 ms ; cout 0,2 a 0,3 ms par image (CPU).
- **Stereo** : le tampon est mono. Case cochee, les couleurs des deux canaux s'additionnent (comme ffmpeg la ou ils se recouvrent) ; l'ecart gauche / droite n'existe plus.
- La GUI passe `instant=` a `build_gui` : un reglage ou une courbe s'applique en 10 ms au lieu de 400 ms (plus de ffmpeg a relancer).
- Verification : `check_live_mode` (comparaison avec le vrai filtre, retard, retombee, couleurs, bascules). **Non verifie** : projecteur.
- **Onde** (`--style radio`, #510) : le dernier 1/30 s, comme `showwaves` en `cline` : un trait centre par echantillon, empiles par colonne (la luminosite dit combien d'echantillons
  atteignent cette hauteur ; `WAVE_ROWS` = 16 rangees d'amplitudes triees). Les colonnes sont calees sur le numero absolu des echantillons : l'onde glisse d'un nombre entier de colonnes, sans
  trembler. Stereo : `showwaves` fait la **moyenne** des deux couleurs, la ou `showfreqs` les additionne. Depuis #510 aucun style Live ne lance ffmpeg (hors repli).
- **Look** (`--look classic|neon`, liste « Look » du panneau Live, #511) : `Neon` = bouts arrondis, lueur dans la couleur des barres, trait de crete clair (tenu 0,4 s, puis retombee a
  raison d'une hauteur en 0,6 s) ; en courbe, la lueur seule. Barres de moins de 4 pixels : bouts droits. Grise en onde ; `Classic` avec le repli ffmpeg, et pour une scene ou un preset sans
  cette cle. La lueur est une distance a la barre la plus proche (6 voisines au plus), pas un flou ; `neon_rows` donne au shader la voisine la plus haute et la plus basse pour ne
  rien calculer loin des barres (1,5 -> 0,6 ms de plus que Classic, 344 barres en 1080p, puce graphique du poste de dev).
