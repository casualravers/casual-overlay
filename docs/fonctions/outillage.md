# Outillage (diagnostic, portable, verifications, CI, mesures)

Fiche de [CLAUDE.md](../../CLAUDE.md) (issue #132 : detail deplace tel quel). Fichiers : engine/diagnostics.py, tools/build_portable.py, tools/check_gl.py, .github/workflows/check.yml, start.bat.

- **Version portable** : `build_portable.APP_FILES` inclut tous les `gui_*.py` (glob) ; `check_portable_modules` verifie qu'aucun module du depot
  importe par le code embarque ne manque (le script de fabrication ne lance pas la GUI : un oubli ne se verrait que sur le PC de la soiree).

## Diagnostic de demarrage et version portable

- **`engine/diagnostics.py`** (stdlib seulement, importe par `audio2wave_gl`) : `run_checks(a2w_dir, synthetic, gui, opengl, ...)` rend des
  `Check(name, level, detail, hint)` (`ok` / `warn` / `fail`) : Python (>= 3.10), modules (obligatoires = fail ; tkinter fail avec
  `--gui` sinon warn ; tkinterdnd2 warn ; sounddevice warn en `--synthetic`), ffmpeg / DirectShow / ffprobe (fail sauf
  `--synthetic`), audio2wave (fail sauf synthetique sans GUI, comme `load_live`), **OpenGL** (`moderngl.create_standalone_context()`,
  `version_code` >= 330 ; rendu logiciel = warn, sauté si moderngl manque), micro (`sounddevice.query_devices`), dossier des reglages
  inscriptible. **Tout est injectable** (`import_module`, `which`, `run`, `create_context`, `sd`, `settings_dir`, `python_version`) :
  les tests simulent un PC sans ffmpeg / OpenGL / micro. `format_report` (rapport, `only_problems` pour les manques), `summary_line`
  (une ligne pour la GUI), `preflight` (`(checks, ok)`), `run_cli` (`--diagnostic`, code 0 / 1).
- **Au lancement** (`main`) : `--diagnostic` rapporte et quitte ; sinon (hors `--dry-run` / `--list-*`) `preflight` s'execute, les
  manques sont imprimes sur stderr, **une erreur arrete le programme (code 1) avec un message clair au lieu d'une trace**,
  `args.diag_checks` garde le resultat. GUI : `summary_line` n'est plus affichee au demarrage (#324 : la ligne de messages sous la barre est supprimee, ce rappel n'apportait rien) ; bouton **Diagnostic** (section *Affichage et analyse*,
  `diagnostic_report`) = verifications refaites sauf OpenGL (resultat du demarrage : pas de second contexte GL pendant le rendu),
  dans `choice_dialog`.
- **Rapport de bug** (issue #136, `core/bugreport.py` pur + `engine/bugreport.py` ; bouton **Rapport de bug** de l'onglet *Affichage*, `--rapport-bug [DESCRIPTION]`, `tools/rapport_bug.py` qui passe par `audio2wave_gl.py`) : zip prive `casual-bug-AAAA-MM-JJ_HHhMM.zip` sur le Bureau (dossier donne par Windows, OneDrive compris ; sinon `~/.audio2wave/rapports/`). Contenu : `LISEZMOI.txt` (description, version, installation, URL du depot SANS identifiants, requete ni fragment, notes), journaux (2 derniers Mo), plantages, `diagnostic.txt`, `systeme.json` (moniteurs lus par Windows, fenetre de reglages, projection, temps GPU), `fluidite.txt` (GUI seulement), `gl_params` / `autosave.precedent` / `masters` passes par `redact` (cle contenant key / token / secret / password / anon = `***`), `scenes_resume.json`. Jamais : `depot.json`, un JSON invalide (non masquable), `scenes.json` complet, presets, medias. Version = commit git, sinon fichier `VERSION` ecrit par `build_portable.py`. Diagnostic : depuis la GUI sans second contexte OpenGL ; en ligne de commande dans un SOUS-PROCESSUS (un pilote GL qui plante n'empeche pas le zip : « Diagnostic interrompu (code X) »). Nom reserve sur le disque (fichier cree en exclusif) et provisoire unique : deux rapports simultanes ne se melangent pas ; bouton grise pendant l'ecriture ; toute erreur = message. Description demandee par `s.bug_ask` (tests) ; `s.bug_out_dir` (tests) remplace le Bureau. **Limites** : le masquage ne lit que les NOMS des cles (un secret dans un journal, une URL de `qr_url` ou un texte passerait) ; `logo_key` (couleur de detourage) est masque aussi ; l'echelle des ecrans est celle d'un processus non DPI-aware. `check_gl.py` : `check_bugreport` (pur), `check_bugreport_cli`, `gui_diag_steps`.
- **Version portable** (`build_portable.py`, stdlib, Windows) : un dossier `dist/casual-overlay-portable/` = `python/` (copie de
  l'installation Python de base du venv, sans Doc / tests / pip, avec tcl/tk, + `site-packages` du `.venv`), les `.py`, `gl_shaders/`,
  `asset/` (fichiers du dossier et de `asset/images/`, ni `animations/` ni `videos/` perso), `audio2wave/` (leurs `*.py`, copie de `sources/audio2wave/`), `ffmpeg/` (ffmpeg.exe +
  ffprobe.exe), `start.bat`, `LISEZMOI.txt`. **Pas de gel (PyInstaller)** : audio2wave est importe dynamiquement et tkinter /
  modules varient selon le mode. `audio2wave_gl.bundled_paths(script_dir, path)` : `audio2wave/` a cote du programme l'emporte sur le
  copie interne (`DEFAULT_A2W_DIR`), `ffmpeg/` est ajoute en tete du `PATH` (donc `shutil.which`, audio2wave et nos sous-processus le
  trouvent). `start.bat` prend `python\python.exe` puis `.venv\Scripts\python.exe` (par `lanceur\casual-gpu.exe` pour la carte dediee, #528 : voir projection.md). Le script **verifie le dossier fabrique** avec
  son propre Python (diagnostic + rendu synthetique de 3 s). Verifie a la main : lance avec un PATH reduit a `C:\Windows\System32`,
  tout est trouve dans le dossier (python, modules, ffmpeg, audio2wave), OpenGL et micro detectes. Taille ~520 Mo dont 424 Mo de
  ffmpeg « full » (un build « essentials » est plus leger ; licence GPL du build : ne pas redistribuer publiquement sans la respecter).
  Les reglages restent dans `~/.audio2wave` (pas dans le dossier). `dist/` est dans `.gitignore`.
- `check_gl.py` (`check_diagnostics`) : chaque verification avec des fausses sources, rapport, resume, `preflight`, `--diagnostic`
  en vrai (ce PC, PC sans ffmpeg = code 1, synthetique = avertissement, audio2wave absent), demarrage sans ffmpeg = arret propre sans
  trace, `bundled_paths`, assemblage du dossier portable (sans les animations perso), `copy_tree`.

## Verifications

**Mode discret (#304, Windows)** : `check_gl.py` ne montre plus ses fenetres. Sans `--visible`, `install_discret()` passe le processus en priorite faible (`IDLE_PRIORITY_CLASS`, heritee par les sous-processus), met toute fenetre Tk / glfw a l'opacite 0, sans bouton de barre des taches et traversee par la souris (jamais `WS_EX_NOACTIVATE` : les tests de touches simulees ont besoin du vrai focus), garde le vrai `focus_force` (les tests qui simulent le clavier en dependent ; ne pas le remplacer par `focus_set`) et lance une garde qui rend le premier plan a l'utilisateur si une fenetre du test le prend (`engine/discret.py`, variable `CASUAL_DISCRET=1`, jamais posee par le vrai programme). **Piege** : ne pas poser `WS_EX_LAYERED` a la main (la fenetre ne se dessine plus, les curseurs Tk n'appellent plus leur commande) ; l'opacite 0 suffit. `--visible` redonne l'ancien comportement. Spec : [docs/plans/2026-12-03-tests-discrets-304-design.md](../plans/2026-12-03-tests-discrets-304-design.md). Verification : `check_discret` (pur).

**Dossier personnel isole** : `check_gl.py` pose `USERPROFILE` (`HOME` hors Windows) sur un dossier temporaire vide AVANT d'importer le programme (les chemins de `core/` se calculent a l'import) ; toute la suite et ses sous-processus ignorent donc `~/.audio2wave` et n'y ecrivent jamais, comme en CI. **Piege** : avant, `gl.load_params()` lisait le vrai `gl_params.json` : un fond genere ou une source texte enregistres sur le poste faisaient echouer `check_render`, `check_scenes` et `check_gui` alors que la CI passait. Verification : `check_dossier_personnel` (pure) ; un nouveau fichier de reglages s'y ajoute.

`python tools/check_gl.py` (aucun peripherique requis) : lecteur de frames avec faux producteur
par blocs de 4 Ko (aucune frame melangee, ordre conserve, partielle jetee, latest-wins) ;
features sur signaux synthetiques (un beat par salve a 48 et 44,1 kHz, periode 500 ms,
-30 dB, bruit blanc, sinus continu, silence, isolation des bandes, ring buffer) ; reglages
(P) ; remplacement du producteur a chaud (`switch_stream` sans frame melangee, ancien flux
conserve si le nouveau meurt, demandes fusionnees, arret propre) avec de faux producteurs ;
GUI : la vraie fenetre d'audio2wave_live integree, pilotee par ses propres widgets (curseur
Gain, radio Style, case Plein ecran) : taille figee, presets et
automations presents, rafale de reglages = un seul redemarrage sur une copie, taille du
rendu toujours remise, plein ecran = commande GL sans redemarrage ffmpeg, statut relaye,
et nos panneaux (couleur invalide ignoree, logo, effets, fond) ; bascule Live -> Snap -> Ridge -> Live avec un
faux micro (mode actif, ffmpeg live suspendu puis relance sur la meme entree, images du mode lues par le rendu,
bandeau / presets / boutons du mode, fenetre sous 700 px) ;
presets overlay et fond decorreles (chargement d'un integre, widgets qui suivent, sensibilite exclue, fond jamais touche par un preset overlay et inversement, integres modifiables / supprimables / restaurables, `default` toujours en tete, sauvegarde /
rechargement d'un preset utilisateur avec texte et curseurs, integre non ecrasable, `default` non modifiable,
menu, suppression) ;
halo holographique (actif par defaut et non audioreactif ; logo strictement intact ; fond modifie loin du logo ;
portee, deformation / lumiere / poussiere independantes ; holo_reach monotone ; independant de la resolution ;
suit la position du logo ; texte et video ; couper apres allumer rend l'image d'origine) ;
effets par couche (intensites effectives lie/separe, delier copie, wobble sur le logo seul = fond strictement
intact, wobble sur le fond seul = logo strictement intact, lie = les deux deformes, glitch du logo limite a
ses lignes, pas de frange noire, sans logo = fond seul) ;
logo anime (webm VP9 alpha conserve et non premultiplie, boucle, detourage colorkey, changement de
source sans ffmpeg residuel, rendu : moitie opaque rouge / moitie transparente) ;
fond motif (non vide, defile, fige a vitesse 0, taille des carreaux, palette duo, teinte de
120 degres, flash et bascule au kick, logo par-dessus) et selecteur de fond de la GUI ;
rendu en contexte standalone (image identique a la video quand l'audio est coupe,
chaque effet visible isolement, image ni noire ni saturee, logo incruste et video intacte
ailleurs, logo jamais hors cadre, shader invalide refuse sans perdre l'ancien).
**Integration continue** (`.github/workflows/check.yml`, GitHub Actions, Windows ; `main` est protegee : une PR doit avoir les trois jobs verts) :
- `pur` (~40 s) : `python tools/check_gl.py --pur` (lecteur, features audio, scenes, schema des reglages, purete de `core/`, couches, portable, grille du temps, planning, palette... ; ni GPU, ni micro, ni ffmpeg). `PURES` dans `check_gl.py` en est la liste : y ajouter toute nouvelle verification qui ne demande rien de materiel.
- `complet` (7 jobs en parallele, **~10 a 12 min** ; la suite sequentielle faisait 24 min, puis 4 groupes dont `moteur` a 33 min en CI le 2026-11-26 : coupe en quatre, #232) : TOUTE la suite sur le serveur, avec **Mesa llvmpipe** (OpenGL logiciel : `opengl32.dll` + `libgallium_wgl.dll` copies dans le dossier de Python par l'action `.github/actions/mesa`, version epinglee) et ffmpeg (choco). Le journal de chaque groupe est un artefact (`journaux-verifications-<groupe>`) et son tableau des durees est dans le resume du job.
  **Groupes et options de `check_gl.py`** (spec `docs/plans/2026-11-13-optimiser-tests-et-flux-design.md`, issue #121) : `SUITE` = toutes les verifications dans l'ordre d'execution ; `GROUPES` = `labyrinthe`, `moteur` (rendu des effets, du logo : `check_render`), `rendu` (foudre, drop, modes GL, routage en pixels), `fond` (stochastique, cadre vertical), `medias` (doodles, enregistrement, extraits), `gui` (dont `check_gui`) ; tout `check_*` absent de `GROUPES` va dans le groupe `reste` (une verification ajoutee n'est jamais oubliee). **Un groupe se declare a DEUX endroits** : `GROUPES` et la matrice `groupe: [...]` du workflow ; `check_groupes` echoue si les deux listes different (un groupe absent du workflow ne tournerait jamais). **Reequilibrer** : lire « Verifications les plus longues » en fin de job, deplacer les plus lourdes ; `check_render`, `check_foudre_render` (~6 min chacune en OpenGL logiciel) et `check_bg_stochastic` sont les plus longues, une seule par groupe. **Ajouter une verification** : son nom dans `SUITE` (`check_groupes` echoue sinon : elle ne tournerait jamais en CI), et dans `PURES` si elle ne demande rien de materiel. Options : `--groupe NOM`, `--seulement MOTIF` (sous-chaine du nom, repetable ; un motif sans correspondance est une erreur), `--sans-pur` (saute celles de `PURES`, deja passees par le job `pur`), `--duree` (tableau complet des durees ; la fin de chaque run imprime les 14 plus longues). Un groupe se lance seul en local et passe seul (`ENV_AVANT` pose les variables d'environnement qu'une verification demande, ex. `check_gui`). Les durees servent de budget : la famille labyrinthe etait de ~590 s sur 1440.
  **Quand ca tourne** : sur chaque PR (`pur`, les 7 groupes) ; sur un push de `main` seulement `pur` (la PR vient de passer la meme suite) ; `complet` en entier **chaque nuit** sur `main` (cron) et a la demande (`workflow_dispatch`).
  Deux garde-fous contre les faux echecs, dans `check_gl.py` : (1) **`FRAGILES`** = tests de mise en page de la fenetre qui echouent parfois seuls (etat de l'ecran, focus, minuteurs de Tk) ; si TOUS les echecs d'une execution en font partie le programme sort avec le **code 3**, ecrit les verifications concernees dans `CHECK_RERUN_FILE` et le workflow relance **ces seules verifications** (`--seulement`, pas tout le groupe ; un echec qui revient reste un echec) ;
  (2) **`SCREEN_DEPENDENT`** = tests qui supposent un grand ecran (mise en page large, fenetre sous 700 px...) : sur un ecran de moins de 1500 x 900 (le serveur est en 1024 x 768) ils sont ecartes, avec la liste affichee. Ajouter un test de mise en page : l'inscrire dans l'une des deux listes s'il en depend.
  Le job ecrit aussi la **latence logicielle** (`tools/mesure_latence.py`) dans le resume du run : indicatif, jamais un seuil (serveur partage).
- **Plus de job `portable` ici** (#294) : le dossier portable et l'installeur se fabriquent a la demande (`.github/workflows/portable.yml`, voir plus bas) ; ce qui garantissait qu'aucun module ne soit oublie reste couvert par `check_portable_modules` (pur).
## Icone et raccourci du lanceur `start.bat` (#465)

`start.bat` n'a que l'icone generique d'un fichier de commandes : le depot fournit `asset/casual-overlay.ico` (16, 24, 32, 48, 64, 128 et 256 px) et un script qui cree le raccourci.

- **Image** : `asset/casual-overlay-icone.png` (512 x 512), une capture de test (rendu synthetique) : la waveform d'un kick, blanche, legerement glitchee, avec une separation RGB tres forte, proposition « barres » validee par l'utilisateur parmi trois. `python tools/make_icon.py [image.png sortie.ico]` la convertit (`build_ico`, Pillow, recadrage carre au centre) ; le .ico est versionne.
- **Raccourci** : `powershell -ExecutionPolicy Bypass -File tools\creer_raccourci.ps1` cree `casual-overlay.lnk` sur le Bureau (cible `start.bat`, dossier de travail = le dossier de l'appli, `IconLocation` = le .ico). Sans droits administrateur ; relance = le meme fichier est ecrase (jamais de doublon). `-Dossier D:\x` change l'emplacement, `-Essai` affiche lien, cible, dossier et icone sans rien creer.
- **Icone dans la barre des taches (#465)** : `core/appicon.py` (pur : `icon_path`, `set_app_id` a appel injectable) ; `audio2wave_gl.main` pose l'identifiant d'application `casualravers.casual-overlay` (`SetCurrentProcessExplicitAppUserModelID`) AVANT toute fenetre, `gl_gui.apply_window_icon` met le .ico sur la fenetre de reglages et sur celles qui suivent (`iconbitmap`, aussi sur l'ecran de chargement), `engine/window._set_icon` met le PNG a 16 / 32 / 48 / 64 px sur la fenetre de rendu (`glfw.set_window_icon(fenetre, nombre, images)`). Un double-clic sur `start.bat` montre donc l'icone des fenetres de l'appli (pas celle de Python) ; la console reduite que lance `start.bat` garde son icone. Hors Windows, sans fichier ou en cas d'erreur : aucun echec. Tests : `check_icone_appli_pure`, `x_win_icon` (groupe gui ; `wm_iconbitmap()` ne relit pas l'icone, le test verifie que la pose reussit).
- **Portable** : `asset/` (racine) et `tools/` sont deja copies par `tools/build_portable.py` (`APP_DIRS`, boucle sur `asset/`) : le .ico et le script y sont ; le LISEZMOI du portable cite la commande.
- **Test** : `check_icone_pure` (.ico valide avec les sept tailles, essai, creation, remplacement sans doublon, relecture du raccourci par WScript.Shell ; la creation n'est testee que sous Windows). **Non verifie** : rendu de l'icone dans l'Explorateur a 100 / 150 % d'echelle.

## Installeur .exe (issue #294)

Spec : docs/plans/2026-12-01-installeur-294-design.md ; plan : docs/plans/2026-12-01-installeur-294-plan.md. Fichiers : `tools/build_installer.py` (genere le script Inno Setup et lance `ISCC`), `tools/installeur_sources.json` (URL, SHA-256 et tailles epingles de Python et ffmpeg, hotes autorises), `requirements-installeur.txt` / `requirements-installeur-dnd.txt` (versions epinglees des modules), `.github/workflows/portable.yml`.
- **Principe** : un seul `casual-overlay-installeur.exe` leger (programme, audio2wave, `asset`, `start.bat`) ; l'assistant propose des cases a cocher (tout coche par defaut : types Complete / Minimale / Personnalisee) et telecharge les dependances **des depots officiels** : Python (python.org), modules (PyPI, roues seulement), ffmpeg 9.0 full build (gyan.dev via GitHub). Les telechargements directs sont verifies par SHA-256. Meme arborescence que le portable (`python\`, `ffmpeg\`, `audio2wave\`, `start.bat`). Pas de droits administrateur (`PrivilegesRequired=lowest`, dossier par defaut `%LOCALAPPDATA%\casual-overlay`).
- **Python** : l'installeur officiel ne s'extrait pas sans s'installer (les MSI sont dans son conteneur ; `/layout` ne rend que les paquets de debogage, mesure en CI). L'installeur pose donc Python **pour l'utilisateur dans un dossier temporaire** (sans lanceur, association ni PATH), **copie** ce dossier (un Python se deplace), puis le **desinstalle** : aucune trace. Si un Python 3.12 64 bits est deja la (registre), c'est **sa copie** qui sert, sans rien lancer ; s'il est declare mais introuvable, l'installeur s'arrete avec un message (il ne repare ni ne desinstalle un Python qu'il n'a pas pose). Marque `python\VERSION-installeur` : une reinstallation par-dessus ne retelecharge ni Python ni ffmpeg a jour.
- **Reglages** (`~/.audio2wave`) : jamais touches par l'installation ni la reinstallation ; le desinstalleur demande s'il faut les supprimer (pas en mode silencieux).
- **Journal** : `installation.log` et `diagnostic.txt` dans le dossier installe. Un echec d'etape en mode silencieux ne change pas le code de sortie de l'installeur : les essais CI verifient les fichiers.
- **CI a la demande** (`portable.yml`, `workflow_dispatch` seulement : jamais joue automatiquement, `check_installeur_pure` l'impose) : job `portable` (dossier + zip) et job `installeur` (compile avec Inno Setup, puis ESSAIE : installation silencieuse complete, fichiers / modules / ffmpeg, diagnostic et rendu avec le Python installe, reinstallation par-dessus, desinstallation). Le serveur ayant deja un Python 3.12, l'essai masque d'abord son entree de registre pour exercer le chemin « installeur officiel dans un dossier temporaire » (l'autre chemin, la copie, a ete essaye seul au premier passage). Lancer : `gh workflow run portable.yml` ou « Run workflow » dans l'onglet Actions ; ajouter `-f ffmpeg=true` pour embarquer ffmpeg dans le zip portable.
- **Non verifie** (materiel) : PC vierge, installation sans droits administrateur (le serveur est administrateur), antivirus / SmartScreen (l'.exe n'est pas signe : « Informations complementaires > Executer quand meme »), Python 3.12 deja present sur un vrai PC.

Piege rencontre : rejouer `check_gui()` dans le meme processus bloque (fenetre Tk et fils d'audio de la premiere passe) et la partie GUI n'est pas autonome (elle depend de l'etat laisse par les verifications d'avant) : on relance donc toute la suite (ou son groupe, `--groupe gui`), jamais un morceau de `check_gui` ; les autres verifications se relancent seules (`--seulement`).
Controle visuel : `--screenshot fichier.png --max-seconds N` (avec `--hud`).

Non verifie automatiquement (demande le materiel) : touches clavier (F, H, R, P, 1-5, +/-),
rendu sur le vrai videoprojecteur (DPI, ordre des moniteurs), phase du kick avec la musique
reelle, latence acoustique bout en bout.

## Planche de preuves, fuzz des reglages, checklist d'essai (#195)

But : essayer une fonctionnalite plus vite (ce qui grossit avec l'appli n'est pas « rien d'autre n'est casse » mais l'essai de la nouveaute elle-meme). Trois outils, aucun ne touche le code de production.

- **Planche de preuves** (`tools/planche.py`, recettes dans `tools/planches/`) : rend des cas (reglages + instant) avec le vrai moteur, fond synthetique et audio silencieux, et assemble une planche PNG etiquetee dans `output/planches/` (hors Git) ; `--liste` liste les recettes, `python tools/planche.py NOM [--sortie CHEMIN]` en rend une, un cas avec `zoom` ecrit aussi `<nom>_zoom.png` (x3). Une recette = un module `tools/planches/<nom_avec_underscores>.py` qui expose `RECETTE` (`Cas`, `Recette` : voir `tools/planches/__init__.py` ; `attente(renderer, dessiner)` prepare le rendu, ex. attendre la tuile du texte). **Regle** : toute PR visuelle ajoute (ou met a jour) la recette de sa fonctionnalite et la planche est envoyee a l'utilisateur dans le chat **avant** de pousser. Premiere recette : `texte-remplissage` (vague, lettres transparentes / pleines, bordure). Pas un test de pixels : aucune image de reference (les GPU different), c'est pour l'oeil ; `check_planche` verifie seulement que le generateur tourne.
- **Fuzz des reglages** : `core/fuzz.py` (pur, stdlib) tire des jeux de reglages valides depuis `core.params_schema` (`draw_params`, `cases(graine, n)`, `describe`) : defaut, bornes (tirees plus souvent que le hasard : c'est la que ca casse) ou valeur uniforme ; le jeu `k` d'une graine ne depend que de la graine et de `k`. Les cles dont le defaut est `None` (chemin du logo) sont absentes. `tools/fuzz_reglages.py` rend ces jeux (portee `look`, sources texte et image, 640 x 360, deux images a 2 s d'ecart) et echoue sur une **exception**, une **erreur OpenGL** ou une **image impossible** (uniforme alors que rien ne cache le logo). Un cas sur deux epingle la presence du logo (opacite, taille, fonte a 0) : sinon le tirage le cache presque toujours ; l'opacite / le master / la taille faibles, la **fonte profonde** (`melt_on` et `melt_depth` >= 0,8, elle dissout le logo : c'est son role), la vague de lettres et le remplissage transparent sont des cacheurs legitimes. `python tools/fuzz_reglages.py [--graine G] [--cas N] [--depuis K]` ; un echec : `graine, cas, source, raison, reglages`. **`--depuis K` rejoue tout le prefixe** (l'etat du moteur passe d'un jeu au suivant : un cas seul ne se rejoue pas a l'identique). CI : `check_fuzz` (pur) et `check_fuzz_reglages` (20 jeux, graine 2026, ~1 s, groupe `reste`). Mesure : 1 500 jeux = ~27 s ; balayages 300 x 2 graines et 1 500 : aucun echec (pas de bug reel trouve sur `look`). Piege rencontre : `logo_source` n'est pas lu par le rendu (ne pas l'aligner).
- **Checklist d'essai** : le corps d'une PR a deux listes tirees de « Comment je saurai que c'est bon » de l'issue : **Verifie par Claude** (chaque ligne cite le test ou la planche) et **A verifier par toi** (oeil, projecteur, micro, telephone). C'est une convention (gabarit `.github/pull_request_template.md`), pas un outil.
- **Hors perimetre** (idees a reprendre a part) : casser les fonctions geantes de la GUI (`build_window` ~1 900 lignes), eclater `check_gl.py` (112 des 200 derniers commits le touchent), mode demo `--demo`, regression par images de reference.
## Mesures (poste de dev : AMD Radeon integre, ffmpeg 9.0, micro Realtek, moniteur cible 59 Hz)

| Mesure | Resultat |
|---|---|
| Rendu, 720p et 1080p, plein ecran | 58-60 fps stables (limiteur), pire intervalle 32 ms occasionnel |
| Producteur ffmpeg (720p et 1080p) | 29-30 frames/s |
| Upload texture | 0,5 ms (720p), 1,0-1,2 ms (1080p) |
| Temps GPU par frame (2 passes) | 5-7 ms |
| Halo holographique (champ a 1/4 de resolution + post), image + relecture | +1,7 ms a 720 p (6,9 -> 8,6), +3,3 ms a 1080 p (10,6 -> 13,9) |
| Temps GPU 1080 p, effets du logo (fonte, cellules, halo, glow) tous allumes | 21,2 ms avant optimisation -> **14,5 ms** (budget 16,9 ms a 59 Hz) ; cellules seules 19,6 -> 12,7 ms ; defaut 12,8 -> 6,0 ms |
| Temps GPU 720 p, tout allume | 11,1 ms avant optimisation |
| Capture sounddevice | latence rapportee ~22 ms (blocs de 512, WASAPI, 48 kHz) |
| Detection du kick (logicielle) | 25 ms mediane, 29 ms max (hop 10,7 ms + fenetre 2048), sur un vrai kick a attaque instantanee |

## Commandes Claude Code (/affiner, /dev) (#482)

Deux commandes du depot, dans `.claude/commands/` (suivies par git : presentes dans chaque copie et chaque worktree ; `.claude/settings.local.json`, personnel, est ignore). Elles supposent `gh` connecte au depot et l'outil de formulaire (questions a choix) de Claude Code.

- **`/affiner`** : `numeros` (`405 397`), `intervalle` (`448-461`) ou `notes brutes` (texte libre) ; option `--maquettes`. Lit les tickets, verifie le code, pose ses questions dans un formulaire, reecrit (ou cree) des tickets **prets** (contexte, criteres testables, decisions, `Depend de`, pistes, pieges connus, hors perimetre, verification), pose un label d'effort `effort-s` / `effort-m` / `effort-l`, met le board a jour, propose des lots de PR. Ne code rien.
- **`/dev`** : memes numeros et intervalles ; option `--sans-merge`. Verifie d'abord que les tickets sont **prets** (sinon demande confirmation dans un formulaire), puis travaille en autonomie sur tous, un commit par ticket (`Refs #N`), **une seule PR**, fusion par `gh pr merge --merge` (**jamais de squash**, jamais `--admin`), puis `a-tester` + issue fermee + « Done » + carte « A tester ».
- Toute proposition ou tout choix soumis a l'utilisateur passe par un **formulaire**, pas par une liste dans le texte.
- Ajouter une commande : un fichier `.claude/commands/<nom>.md` avec un en-tete `description` et `argument-hint` et `$ARGUMENTS` dans le corps ; le test `check_commandes_claude` verifie ces points.

### Ids du board et statuts

- **Projet** : numero `1`, proprietaire `casualravers`, id `PVT_kwHOEw9WQs4BpCf9`. **Champ Status** : `PVTSSF_lAHOEw9WQs4BpCf9zhnf32o`.
- **Cartes** (option du champ Status) : Vrac `0c755561`, A specifier `868a76c4`, Spec a valider `4d585940`, Pret `a4ece2f3`, En cours `1ce18a56`, A tester `212b6db2`, Fait `dcaac743`.
- **Ajouter un ticket** : `gh project item-add 1 --owner casualravers --url <issue> --format json` (champ `id`) ; **deplacer** : `gh project item-edit --id <item> --project-id PVT_kwHOEw9WQs4BpCf9 --field-id PVTSSF_lAHOEw9WQs4BpCf9zhnf32o --single-select-option-id <option>`.
- **Statut natif des issues** (a tenir a jour en plus de la carte) : Backlog `IS_kgAC`, Todo `IS_kgAD`, In progress `IS_kgAE`, In review `IS_kgAI`, Done `IS_kgAF`. Mutation GraphQL `updateIssue(input:{id:$id,statusId:$s})` avec `$id` = `gh issue view N --json id`.
- Sous PowerShell 5.1, passer les requetes GraphQL par un **fichier** (`-F query=@fichier`) : les guillemets d'une requete en ligne sont avales.

## Prototype Rust (#271, #526, #536 a #538, #527)

`prototype-rust/` : une projection en Rust, et son ecran de jeu Tauri (`ecran/`), qui lit les shaders de `gl_shaders/` sur place, pour decider si la reecriture continue. Mode d'emploi, mesures et pieges : `prototype-rust/README.md`.

- **`tools/export_prototype.py`** ecrit dans `prototype-rust/export/` (ignore par git) la table des reglages, des scenes fabriquees (fonds, un halo par type : #536, Coral : #537, son fabrique, masters et panique : #538) et, pour chacune, les valeurs envoyees aux shaders et l'image de
  reference. Le prototype compare d'abord les valeurs (`cargo test`), puis l'image (`--verifier`) : un ecart se localise tout de suite. A relancer apres un changement de reglage, de shader ou de
  `Renderer.draw` ; les enchainements (`SUITES`) verifient que rien ne reste de la scene d'avant ; `check_export_prototype` (pur) verifie que l'export suit la table.
- `--mesure [CAS ...]` : temps GPU de l'application sur les memes cas, programme complet et variantes (#522). `--textes SCENES DOSSIER` : images des textes de logo, refusees dans le depot (textes de l'utilisateur).
- `--coral` (apres `casual-proto --coral`, meme carte) : part couverte et taille des lignes de Coral apres 6000 pas, points / lignes / taches, 16 et 32 bits.
- La CI ne compile pas le prototype : apres un changement qui le touche, lancer `cargo test` et `--verifier` a la main.
- **`tools/essai_canal.py`** (#538) : un client sans interface pilote le prototype (120 scenes fabriquees) ; duree des images sous un flot de commandes, delai d'une scene, strobe lache quand le client est tue.
- **`tools/essai_ecran.py`** (#527) : l'ecran de jeu Tauri pilote par de vrais clics (protocole de debogage de WebView2, aucun code d'essai dans le programme) ; delai du clic a l'image, 60 s de gestes, ecran fige, tue,
  relance, moteur tue. `--captures DOSSIER` garde des images de l'ecran. `check_export_prototype` verifie en plus que la page n'emploie que des elements et des commandes qui existent.
- **Rapport de decision** : `docs/plans/2026-12-28-prototype-rust-rapport-527.md`.
- **Outils** : Rust variante `gnullvm`, tout vient de rustup, sans les outils C++ de Microsoft ; la variante `gnu` ne compile pas les paquets Windows recents (voir le README du prototype).

## Hors POC

Presets combines live + overlay (les deux se chargent separement), automation des reglages live via le moteur GL (ils gardent celle d'audio2wave, qui
redemarre ffmpeg), MIDI,
sortie Spout/NDI, plusieurs logos a la fois, synchro de la lecture du logo anime sur le kick.

Lanceur : [start.bat](../../start.bat) (demande explicite, malgre le "pas de .bat" du plan d'origine) : va dans
son dossier, utilise `python\python.exe` puis `.venv\Scripts\python.exe` ; s'ils manquent il **propose (O/N) de creer `.venv`** (`py -3.12 -m venv` + `pip install -r requirements-gl.txt`, Python 3.12 par winget si besoin, `.venv` retire si pip echoue) et, si ffmpeg manque (PATH ou `ffmpeg\`), **de l'installer par winget** (`Gyan.FFmpeg`, source `winget` : `msstore` a echoue sur un certificat) puis de copier `ffmpeg.exe` / `ffprobe.exe` dans `ffmpeg\` (le PATH de la console n'est pas mis a jour par winget) ; ce controle est saute avec `--synthetic`, `--diagnostic` et `--list-*`. Le fichier doit rester en CRLF (etiquettes `goto`). Verifie par essai dans un dossier temporaire (refus, `.venv` present, `ffmpeg\` present, arguments a parentheses) ; **jamais essaye avec une vraie installation**. Lance
`audio2wave_gl.py --gui %*` (arguments transmis, donc `-d`, `--text`, `--synthetic`... marchent) puis **relance l'appli dans une console REDUITE** (#401 : `start "casual-overlay" /min cmd /c ""%~f0" %*"", variable `CASUAL_MIN` herite par la nouvelle console, qui saute les verifications ; **`cmd /c`, jamais `start` sur le .bat** : il utilise `cmd /k` (console jamais refermee) et casse les arguments a guillemets, comme `-d "Microphone (Realtek(R) Audio)"`) ; la premiere console se ferme en ~0,3 s. La console reste visible pour les options qui impriment (`--diagnostic`, `--rapport-bug`, `--list-devices`, `--list-audio-devices`, `--dry-run`, `--stats`, `--max-seconds`, `--screenshot`, `-h` / `--help` : sous-routine `:skip_mini`) et avec `CASUAL_CONSOLE=1`. Si le programme sort avec un code d'erreur, la console reduite reste ouverte (`pause`, titre « casual-overlay : ERREUR code N ») : elle se repere dans la barre des taches. **Verifie a la main** (poste de dev, console classique) : console reduite, fenetre de l'appli pas reduite, arguments a parentheses intacts, console refermee avec l'appli ; **non verifie** : Windows Terminal comme terminal par defaut, double-clic reel depuis l'Explorateur. Garde-fou : `check_start_bat` (statique : CRLF, `cmd /c`, options existantes). Fichier en ASCII + CRLF (accents
interdits, comme le reste). Une sortie anormale isolee (code -1073740022) a ete vue une fois au tout premier
lancement, non reproduite sur 17 lancements suivants.

**Programmes GLSL partages dans les tests (#272)** : avec l'OpenGL logiciel de la CI (Mesa llvmpipe), le premier dessin d'un programme compile son shader (~7 s pour
`scene.frag`, mesure), et chaque `Renderer` neuf (ou simulation du labyrinthe) recreait tous ses programmes : `check_bg_stochastic` (140 rendus) prenait **1003 s** et
le groupe `fond` 23 min. `engine/programs.py` (`make_program(ctx, vertex, fragment)`, drapeau `SHARE`) garde les programmes de meme source DANS le contexte OpenGL
(ils disparaissent avec lui, jamais reutilises d'un contexte a l'autre) ; `tools/check_gl.py` met `SHARE = True` au debut de `main`, le vrai programme garde `False`
(un programme neuf a chaque appel). Resultat mesure en reproduisant la CI sur le poste de dev : `check_bg_stochastic` 1003 s -> 21 s, `check_bg_labyrinthe` 386 -> 82 s,
`check_reaction_sim` 213 -> 127 s, `check_rd_cover` 95 -> 30 s ; memes assertions, memes seuils. Verification : `check_programmes_partages` (pure). **Piege** : sur une carte
graphique reelle un `Renderer` neuf coute 5 ms, donc rien de tout cela ne se voit en local ; pour mesurer le temps de la CI il faut le meme OpenGL logiciel : telecharger
`mesa3d-<version>-release-msvc.7z` (version de `.github/actions/mesa`), poser `opengl32.dll` et `libgallium_wgl.dll` a cote d'une COPIE de `python.exe` (jamais dans le Python
du poste), avec `GALLIUM_DRIVER=llvmpipe`, `MESA_GL_VERSION_OVERRIDE=4.6`, `MESA_GLSL_VERSION_OVERRIDE=460`, `PYTHONHOME` et `PYTHONPATH` vers l'environnement virtuel.