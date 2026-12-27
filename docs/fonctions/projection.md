# Projection (fenetre GL, ecrans, charge GPU)

Fiche de [CLAUDE.md](../../CLAUDE.md) (issue #132 : detail deplace tel quel). Fichiers : engine/projection.py, engine/window.py, engine/render.py (PerfGuard), engine/app.py.

- Ordre des moniteurs : premier moniteur **non principal** (comparaison par adresse du
  pointeur glfw, pas par `==`), `--monitor N` pour forcer. Fenetre `undecorated` calee sur
  le rect du moniteur, pas de plein ecran exclusif.
- Le nom dshow (ffmpeg) sert aussi de recherche par sous-chaine cote sounddevice (WASAPI
  prefere) ; `--audio-device` la remplace. Sinon entree par defaut.
- Textures : la video et le logo sont en memoire "haut en premier" ; `scene.frag` travaille
  en coordonnees origine haut-gauche (`p.y = 1 - v_uv.y`) pour les lire, le FBO scene est
  en orientation OpenGL, donc `post.frag` n'a aucun retournement.

- **Fenetre par defaut, plein ecran sur demande** (`resolve_fullscreen` rend toujours `False` sauf `--fullscreen` ; la case
  « Plein ecran » de la GUI demarre decochee). Les anciens defauts (plein ecran des qu'un second ecran existe) recouvraient le poste de travail en plein ecran sur le moniteur principal, curseur
  masque et GUI cachee dessous (signale en usage reel : "je perds ma souris"; F ou Echap
  rendent la main). `hide_cursor()` : le curseur n'est masque qu'en plein ecran **hors**
  moniteur principal.
- **Projection a la demande (`--gui`)** : `start.bat` n'ouvre que la fenetre de reglages ; la fenetre GL (`gl_main`, fil `gl`) part
  du bouton **▶ Projeter** (barre des scenes, `toggle_projection`) ou de `--projeter`. `Projection(s)` (audio2wave_gl.py,
  `s.projection`) : `start()` ouvre **en fenetre** sauf `--fullscreen` (`resolve_fullscreen`), jette les commandes empilees projection fermee, lance le fil ; `stop()` positionne `s.proj_stop` (la boucle GL sort,
  `gl_main` ne positionne PAS `finished_event` en mode `--gui` : Echap ferme la projection, pas les reglages) ; rouvrable a volonte
  (glfw reinitialise a chaque ouverture). Un echec (`SystemExit`, exception) est dit dans le statut, la GUI continue. **Une seule fenetre a la fois** : `gl_main` prend `_GL_SLOT` (attend l'ancien au plus 3 s, puis renonce avec « La projection est deja ouverte » au lieu d'ouvrir une 2e fenetre par-dessus la GUI) ; le bouton ignore un second declenchement a moins de 0,6 s (double clic). Fermer les
  reglages (`on_close`) positionne `stop_event` et `finished_event`. Commandes (`send` dans `gl_gui`) : projection fermee, `save` ecrit
  `gl_params.json` directement, `reload` / `hud` / `fullscreen` repondent « Disponible quand la projection est ouverte ». Plein
  ecran : `Window.retarget(pick_monitor(...))` a chaque passage en plein ecran (un projecteur branche apres le lancement est
  trouve) ; **la commande `fullscreen=1` (case, preset qui la coche) est refusee sur l'ecran des reglages** (ullscreen_blocked ; l'ecran principal si leur position est inconnue) sans `--fullscreen` /
  `--monitor` (la touche F, elle, reste permise : la fenetre a le focus et Echap rend la main). **Ecran de la projection** : `Projection.start()` releve la position de la fenetre de reglages (`s.gui_point`, via `s.gui_point_fn` du fil Tk) : **le NOM du moniteur** (`engine.window.window_monitor_name`, `MonitorFromWindow` + `GetMonitorInfoW`, compare a `glfw.get_win32_adapter`) et non des coordonnees, car celles de Tk ne sont pas celles de glfw des qu'un ecran est mis a l'echelle (processus non DPI-aware : la GUI semblait etre hors de son ecran, `pick_monitor` prenait alors le premier moniteur = celui des reglages, d'ou un plein ecran PAR-DESSUS la GUI). `s.gui_hwnd` (HWND, connu des l'ouverture) permet au fil GL de relire ce moniteur au moment du plein ecran (`gui_pt()` de `loop`) : la fenetre a pu etre deplacee depuis le lancement ; hors Windows ou sans nom, repli sur le point (x, y). `monitor_contains` accepte un point OU un nom ; **verification apres coup** (`watch_fullscreen` de `loop`, 3 s apres chaque passage en plein ecran) : on relit ce que WINDOWS dit (`window_monitor_name` du HWND de la fenetre de rendu et de celui des reglages) ; si le plein ecran est tombe sur l'ecran des reglages alors qu'un autre existe et sans `--monitor` (`window.fullscreen_misplaced`), il est renvoye sur l'autre (au plus 3 fois) et le journal dit « Plein ecran corrige ». Le journal ecrit aussi « Plein ecran verifie : fenetre de rendu (rectangle) sur <ecran> ; reglages (rectangle) sur <ecran> (maximisee : ...) » : c'est la trace a lire si un plein ecran atterrit au mauvais endroit (un bug vu sur le poste de dev, jamais reproduit en test : la verification est le filet) ;
  `pick_monitor(index, avoid)` choisit un moniteur qui ne le contient pas (la GUI peut etre sur le moniteur non principal) ; s'il n'y
  en a pas, la fenetre s'ouvre sur l'ecran unique, **dans le coin bas droit** (windowed_rect, Window.shared) pour laisser les
  reglages atteignables (`--monitor` explicite l'emporte). Sur un ecran partage ou non, la fenetre est contenue dans le moniteur. Sans `--gui` rien ne change
  (`gl_main` direct). `check_gl.py` : `check_projection` (Projection avec cible et ecrans factices) + bouton dans le test GUI.

- **Reprise automatique de la projection** (`Projection._run`) : une erreur qui tue la fenetre GL (pas `SystemExit`, pas une fermeture voulue :
  `proj_stop` / `stop_event`) relance `gl_main` apres `RESTART_DELAY_S` = 1 s avec les reglages du moment (ils vivent dans `s.params`) ; au plus
  `MAX_RESTARTS` = 3 reprises en `RESTART_WINDOW_S` = 120 s, ensuite le statut dit « trop de reprises : bouton Demarrer pour reessayer ». Verifie
  en vrai : une boucle de rendu qui plante est relancee et retombe a 60 fps.

## Charge GPU : garde-fou et mesure

- **Garde-fou** (`PerfGuard`, audio2wave_gl.py) : une image sur 8 (toutes avec `--stats`) est chronometree par une **Affichage de l'alerte** (19/11/2026) : le texte « GPU trop charge » est en ROUGE, dans une etiquette a part sous le statut gris (`gui_audio.set_status(texte, alerte)`) ; la rangee garde 5 lignes en tout (le texte gris en perd 2 pendant l'alerte, une ligne reste reservee en permanence), donc rien ne se decale ; les deux etiquettes restent en place, seule leur hauteur change (un `pack` / `grid` fait apres coup sur l'etiquette a plante Tk). Hors enregistrement seulement : pendant un REC l'alerte est coupee (le rendu est a la taille du format, voir medias-externes.md). **Journal du GPU** (`core/gpulog.py`, 19/11/2026) : au demarrage de la projection le nom du GPU qui dessine (« Projection : GPU ... » : sur un portable a deux GPU on ne savait pas lequel tournait) ; ensuite une ligne toutes les 30 s (`GpuLog`) avec la scene active, le temps GPU moyen / max (une image sur 8) et le budget, `HORS BUDGET` quand la moyenne le depasse, jusqu'a 3 scenes citees (les plus lourdes d'abord), « pendant un enregistrement » quand le rendu est a la taille du format. Mesure de reference (19/11, 95 scenes de l'utilisateur en 1920x1080, test isole sur le GPU integre, audio fige) : mediane 3,7 ms, maximum 9,8 ms (labyrinthe + cellules / halo / fonte), aucune au-dessus de 16,9 ms : une alerte de 49 ms en direct vient d'ailleurs (autres programmes, deux GPU, fond video / doodles / strobe / foudre) ; ces lignes de journal servent a le trouver.
  requete GPU ; moyenne lissee comparee au budget d'une image a 60 Hz au plus (un ecran a 144 Hz ne rend pas le budget
  impossible). Au-dessus de 90 % du budget pendant 2 s : message dans la ligne de statut de la GUI (`status["perf"]`,
  en tete) et une fois sur stderr, qui nomme les effets couteux allumes (cellules > halo > fonte) ou conseille
  `--render-size` plus petit ; levee sous 80 % (hysterese, pas de clignotement). Il previent, il ne degrade rien tout seul.
- **Optimisations** (mesure ci-dessus) : le contour lumineux (~25 appels de `logo_at` par pixel) est saute hors du
  rectangle du logo agrandi du rayon du contour (alpha nul au-dela, cellules et fonte comprises) ; une cellule candidate
  ne coute plus qu'un hachage (`chash3`). Un shader de mesure : `--synthetic --stats --max-seconds 13` avec les
  reglages voulus (`load_params` remplacable par un script).
- **Budget GPU visible en live** (#318, spec `docs/plans/2026-12-08-budget-gpu-318-design.md`) : la charge n'est plus visible seulement en alerte. `core/gpu_level.py`
  (pur) calcule le niveau a chaque mesure : **vert** sous 70 % du budget, **orange** de 70 a 90 % (retombe sous 65 %, hysterese), **rouge** = l'alerte de `PerfGuard`
  (`PerfGuard.active`, donc apres ses 2 s : jamais rouge avant le message « GPU trop charge »). La boucle GL le publie dans `s.status["gpu_level"]` (avec
  `gpu_ms` / `gpu_budget_ms`) et dans `Renderer.gpu_level` / `gpu_ratio` ; **rien pendant un enregistrement** (autre budget) ni projection fermee (le `finally` le
  retire). Deux affichages qui ne font que le lire : le **voyant `GPU 9 / 17 ms`** de la barre des scenes (a gauche du voyant de kick, `width=15` fixe,
  `gui_bar.py` + `gpu_tick` dans `gui_vj.py`, gris `GPU --` sans niveau) et une **sixieme barre du HUD** (touche H, `post.frag` : hauteur = temps / budget, memes trois
  couleurs ; uniforms `u_gpu_ratio` et `u_gpu_level`, -1 = pas de barre). Non verifie sans materiel : la lisibilite des couleurs sur le videoprojecteur.
- **Pas de fausse alerte sur une carte dediee** (#530, `core/gpu_load.py`, pur) : une carte dediee baisse sa frequence quand elle a du temps, le meme travail y dure alors plus longtemps
  (RX 5500M a 60 images/s : 3,5 a 18 ms d'une mesure a l'autre pour un travail de ~3,6 ms ; puce integree : 15,3 a 15,5). Deux corrections, les memes sur toutes les cartes :
  1. `GpuLoad.late` : l'alerte, le rouge et la baisse Auto du fond demandent AUSSI des images manquees : moins de 90 % de la cible (ecran, limite d'images, 60 au plus) sur la derniere seconde, sans
     son plus long intervalle (la pointe d'un depart de Coral ne compte pas), retrouvee a 95 %. Et le GPU doit occuper au moins 40 % de l'image : une fenetre cachee, que Windows bride a 4 images/s,
     n'est pas une surcharge. Temps haut et cadence tenue = orange au plus ; l'alerte tombe des que la cadence revient.
  2. `GpuLoad.cost` (`status["gpu_cost_ms"]`) : cout reel de la scene = premier decile des mesures des 3 dernieres secondes, vide a chaque scene ; la moyenne si le GPU est vraiment en retard ou avec
     moins de 8 mesures. C'est ce que lit la **securite GPU du VJ** ; le voyant garde la moyenne (son infobulle previent). Verifie sur une vraie bibliotheque de 124 scenes : aucune allegee depuis les scenes mesurees.
- **Shaders sans les effets coupes** (#522, `core/shader_variants.py`, `engine/variants.py`) : `scene.frag` et `post.frag` contiennent tous les effets, et le GPU en payait une partie meme
  coupes (+1 a +3 ms par image entre le 10 et le 25/12, a chaque effet ajoute). Une **variante** est le meme texte ou les interrupteurs eteints sont figes (`const float u_melt = 0.0;`) : le
  compilateur du pilote retire le code mort, l'image est identique par construction. Une cle par passe (fond, logo, logo seul, post-traitement) est tiree a chaque image des valeurs envoyees ;
  la variante est demandee quand sa cle tient depuis 1 s (`Chooser`), et le **programme complet dessine en attendant**, comme pendant une transition ou pour une cle jamais vue.
  **Compilation** : 0,2 a 0,9 s, qui figerait l'image ; un second contexte PARTAGE la fige aussi (verrou du pilote, mesure : 870 ms). Elle se fait donc dans un contexte independant, dans un
  fil, par ctypes, et passe par la forme binaire du programme (`glProgramBinary`, ~1,5 ms). Pilote sans format binaire, erreur : programme complet, comme avant (une ligne dans la console).
  `CASUAL_NO_VARIANTS=1` les coupe (comparaison). **Ajouter un effet** : mettre son interrupteur dans une liste de `core/shader_variants.py` (jamais un interrupteur qui bat avec le son) ;
  sinon il recommence a couter partout. `scene_prog` / `post_prog` sont des `LiveProgram` : `prog[nom].value` marche, mais la valeur part au dessin.
  Mesures (puce AMD integree, 1080p, logo texte) : tout coupe 2,9 -> 1,2 ms ; logo seul 4,6 -> 1,6 ; logo + halo 8,3 -> 5,5 ; huit vraies scenes -1,2 a -3,3 ms (12,7-19,5 -> 10,0-16,9 ms).
  Tests : `check_shader_variants_pure`, `check_shader_variants` (image comparee au programme complet, ecart 0, et une variante volontairement fausse de 3 % doit etre vue ; ignore si le pilote n'exporte pas ses programmes).
  **Piege** : jamais `texture()` sur une texture a mipmaps sous un `if` qui diverge (ou apres un `return` anticipe) : le niveau y est indefini. Le contour lumineux appelait ainsi `logo_at()` :
  une centaine de pixels autour du logo changeaient au hasard (jusqu'a 6 niveaux sur une puce AMD) entre deux dessins identiques. `logo_at()` lit maintenant `u_logo` par `textureGrad`, avec
  des derivees tirees des uniforms (le pas d'un pixel : la position dans le logo est lineaire). Mesure (puce AMD, 1080p) : 0 ecart sur 60 dessins, image inchangee sans contour ; variantes : ~0 ms
  sans contour, +0,1 ms avec, +0,5 ms pour un logo a 90 % de l'ecran. `dFdx` coutait 0,1 a 0,3 ms de plus dans le programme complet, `textureLod` avec un niveau calcule n'etait pas moins cher.
  Les autres `texture()` sous un `if` lisent des textures sans mipmaps (niveau unique, rien a corriger).
- **Resolution du fond genere** (#523, `core/bgscale.py`) : reglage **Background resolution** de l'onglet Display (`bg_resolution`, portee `device` : `auto` / `100` / `83` / `67`). La passe du
  fond ecrit dans `scene_tex`, qui a sa propre taille (`Renderer._ensure_background`, `Renderer.bg_scale`) et que `post.frag` agrandit en bilineaire ; la couche du logo, le QR code et le HUD
  restent a la taille de l'image. `u_res` reste la taille de l'IMAGE (cases, points, bordures : memes places, memes epaisseurs) ; seuls les bords lisses suivent `u_bg_px` (cote d'un pixel
  calcule, en pixels d'ecran). Tout nouveau motif : tailles en `u_res`, bords lisses en `u_bg_px` (ou `fwidth`). Live, Snap, Ridge, Sphere et la video ne sont jamais reduits.
  **Auto** (`BackgroundScale`) : un cran de moins quand `PerfGuard` leve son alerte (2 s au-dessus de 90 % du budget), et l'alerte se tait tant qu'il reste un cran (`PerfGuard.calm` : 2 s de
  mesures neuves entre deux crans) ; retour a 100 % **seulement** quand une scene est posee (`Session.scene_seq`), jamais pendant. Sans scene (reglages a la main), choisir 100 % puis Auto le
  fait repartir. Fige pendant un enregistrement ou avec la sortie Spout ; un choix a la main s'applique toujours. Chaque changement va au journal, l'infobulle du voyant GPU le dit.
  Auto ne reduit que le **Noise field** (`bgscale.pays`). Mesures (puce AMD integree, 1080p, vraies scenes avec logo, image entiere, variantes de #522 actives) : six scenes Noise field de
  10,1-17,0 ms -> 8,0-14,2 ms a 83 % (-13 a -26 %) et 6,2-11,6 ms a 67 % (-23 a -48 %) ; deux scenes Coral -1 % et -2 % (leur cout est la simulation) : perdre en finesse n'y servirait a rien.
  **Securite GPU du VJ** : `cap_values` compte le fond de la scene suivante a son cran le plus bas, donc le fond baisse avant qu'un effet soit coupe.
- **Choix de la carte graphique** (#528, `core/gpu_card.py` pur, `lanceur/casual-gpu.exe`, `start.bat`) : reglage **Graphics card** de l'onglet Display, sous Background resolution : **Auto** (defaut :
  carte dediee sur secteur, puce integree sur batterie ; pas de batterie ou etat inconnu = secteur), **Dedicated**, **Integrated**. La carte est fixee au demarrage du processus : le choix vaut pour le
  prochain lancement (mention dans l'onglet, a cote du nom de la carte du moment, `status["gpu_name"]`), et l'alimentation n'est lue qu'a ce moment-la.
  - **Fichier a part** `~/.audio2wave/gpu_card.json`, ecrit au clic : `gl_params.json` n'est ecrit que par Sauver. Ni preset, ni scene, ni `params`.
  - **`start.bat`** (`:choisir_carte`) lance `python -I -S core\gpu_card.py` (code 10 = dediee), puis essaie le lanceur **a blanc** (`--essai`, code 77 = Python se charge) avant de s'en servir. Lanceur absent,
    bloque ou abime : message, et l'appli demarre avec `python.exe`. L'essai a blanc evite de confondre un refus du lanceur avec une erreur de l'appli, qui la lancerait deux fois.
  - **Lanceur** (`lanceur/casual-gpu.c`, 60 Ko) : exporte les deux symboles, trouve la DLL de Python a partir de `CASUAL_PYTHON` (a cote du python.exe, sinon la ligne `home` de `pyvenv.cfg`) et appelle `Py_Main`.
    `__PYVENV_LAUNCHER__` fait croire a Python qu'il est lance par ce python.exe : `sys.executable` et le venv sont les memes, et les **processus a part** (analyse du son, capture, diagnostic du rapport de
    bug) tournent avec `python.exe`, donc sur la puce integree : la ligne OpenGL du diagnostic d'un rapport de bug parle d'elle, la vraie carte est dans `systeme.json` (`gpu_name`, `lanceur_carte_dediee`).
  - **Modifier le lanceur** : recompiler avec la commande de `lanceur/casual-gpu.json` et y noter les deux empreintes (`check_lanceur_gpu` echoue sinon).
  - Lance sans `start.bat` (`python audio2wave_gl.py`), le reglage est sans effet : c'est `python.exe` qui tourne. Le journal dit choix, alimentation et programme (« Carte graphique : ... »).
  - Verifie sur le PC de dev, par `start.bat` : les trois choix, lanceur absent et abime, erreur de l'appli, dossier portable, fenetre de reglages + projection + vrai micro. Plein ecran 1080p, fond genere :
    ~33 -> ~62 images/s. Non verifie : videoprojecteur en HDMI, Spout avec MadMapper, sur batterie, carte NVIDIA, SmartScreen (le .exe n'est pas signe), installeur.
- **Carte graphique dediee** (essai #524, integre par #528) : sur un PC a deux cartes, `python.exe` recoit la puce integree, meme avec « Hautes performances » regle dans Windows. Un petit lanceur
  `.exe` qui **exporte** `AmdPowerXpressRequestHighPerformance` et `NvOptimusEnablement` (= 1) et appelle `Py_Main` de `python312.dll` **dans le meme processus** obtient la carte dediee
  (constate : `Radeon RX 5500M` au lieu de `AMD Radeon(TM) Graphics`, pilote de 2020 ; l'application entiere demarre ainsi, le journal annonce la RX 5500M).
  Mesures (fenetre 1080p, vraies scenes avec logo, fond a 100 %, variantes actives, sans limite d'images, trois passes) : deux Noise field 15,5 -> 3,9-4,6 ms et 17,2 -> 5,5 ms (56 -> 147-165 et
  49 -> 119-122 images/s) ; Coral 13,7-15,2 -> 6,9-7,1 ms (37-45 -> 71-79) ; Live 3,5 -> 1,6 ms (156 -> 235). La recopie vers l'ecran est comprise dans les images/s. 99 % des images : 19-23 -> 8-15 ms
  sur les Noise field. A 60 images/s, les deux Noise field tiennent 60 (56 et 50 avant). La pointe de 0,6-0,8 s au depart du Coral reste sur les deux cartes. Images identiques a l'oeil.
  **Piege** : a 60 images/s la carte dediee affiche 11,5-12,5 ms sur ces memes scenes (sans doute parce qu'elle baisse sa frequence quand elle a du temps) : le temps GPU n'y dit plus la marge reelle,
  corrige par #530 pour l'alerte et la securite GPU du VJ. Non verifie : videoprojecteur en HDMI, vsync, Spout, micro (analyse lancee par `sys.executable`, donc par le lanceur), chaleur, batterie.
