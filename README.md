# casual-overlay

Fenetre OpenGL plein ecran pour videoprojecteur : le visuel `audio2wave_live` (spectre du
micro), un logo PNG, un texte tape a la main ou une animation video detouree incruste par-dessus, et des deformations (wobble, onde de choc, aberration
chromatique, glitch, pulsation du logo) pilotees en temps reel par les basses et le kick.

audio2wave (le visuel de fond : spectre, Snap, Ridge) est **interne** : une copie vit dans `sources/audio2wave/` (origine, commit et modifications locales :
`sources/audio2wave/VENDORED.md`). Plus de depot voisin a cloner ; `--a2w-dir` permet d'essayer une autre version (il faut `common.API_VERSION` >= 2,
sinon le programme s'arrete avec un message clair).

## Installeur .exe (assistant, dependances telechargees)

`casual-overlay-installeur.exe` (artefact du workflow « Portable et installeur », a lancer a la demande dans l'onglet Actions ; ou `python tools/build_installer.py` avec Inno Setup 6) : un assistant avec des cases a cocher (Python, modules, glisser-deposer, ffmpeg ; tout coche par defaut) qui telecharge les dependances des depots officiels et installe tout dans `%LOCALAPPDATA%\casual-overlay`, sans droits administrateur. Les reglages (`~/.audio2wave`) sont conserves a la reinstallation. L'.exe n'est pas signe : Windows peut afficher un avertissement SmartScreen (« Informations complementaires > Executer quand meme »). Detail : docs/fonctions/outillage.md.

## Version portable (rien a installer)

Pour un PC de salle ou de scene : `python tools/build_portable.py --zip` (sur ta machine de dev) fabrique `dist/casual-overlay-portable/`
(+ un `.zip`) avec **son Python 3.12, ffmpeg et audio2wave dedans**. Copie le dossier sur le PC cible, double-clic sur `start.bat` :
c'est tout. Le dossier fait environ 500 Mo (surtout ffmpeg : un build « essentials » est plus leger, `--ffmpeg-dir`). Le script
verifie le dossier fabrique en le lancant avec SON Python (diagnostic + un rendu synthetique) ; `--no-ffmpeg` pour ne pas embarquer
ffmpeg, `--no-verify` pour sauter la verification. Tes scenes, sets et presets restent dans le dossier de l'utilisateur
(`.audio2wave`) : remplacer le dossier par une version plus recente ne perd rien.

## Diagnostic : ce PC est-il pret ?

`python audio2wave_gl.py --diagnostic` (ou `start.bat --diagnostic`) verifie : Python, modules (numpy, glfw, moderngl, Pillow,
sounddevice, tkinter, tkinterdnd2), ffmpeg / ffprobe (et DirectShow, pour le micro), audio2wave, **OpenGL 3.3** (et refuse de
confondre un GPU avec un rendu logiciel, tres lent), un **micro**, le dossier des reglages. Chaque manque est dit clairement avec
son remede (`[ERREUR]` : le programme ne peut pas demarrer ; `[ATTENTION]` : il demarre sans une fonction). Le meme controle
tourne au lancement : une erreur arrete le programme avec ce message au lieu d'une trace d'erreur, les avertissements sont
resumes dans la fenetre de reglages (ligne des scenes) et le rapport complet est dans **Affichage et analyse > Diagnostic**.

**Rapport de bug** : bouton **Rapport de bug** (onglet *Affichage*, a cote de Diagnostic) ou `python audio2wave_gl.py --rapport-bug "ce qui
s'est passe"` (si la fenetre ne demarre plus) : un zip `casual-bug-AAAA-MM-JJ_HHhMM.zip` sur le Bureau avec le journal, les plantages, le
diagnostic, les ecrans, la fluidite de l'interface et les reglages, **sans cle ni jeton**. Il est prive : a lire, ou a donner a Claude.

## Installation (developpement)

Prerequis : Python 3.12 (3.14 n'a pas encore de wheel `moderngl`), `ffmpeg` dans le PATH.

```bash
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-gl.txt
```

## Lancement

**Double-clic sur [start.bat](start.bat)** : ouvre **la fenetre de reglages seule** (choisis l'entree audio, prepare tes scenes).
Le bouton **▶ Projeter** (en haut a gauche) ouvre la fenetre video : **en fenetre**, sur un autre ecran que les reglages s'il y en a un
(la case *Plein ecran* demarre decochee ; --fullscreen ou F pour passer en plein ecran).
Echap dans la projection la ferme sans fermer les reglages, le meme bouton (*■ Arreter*) aussi, et on la rouvre quand on
veut. Si le projecteur est branche apres le lancement, F (ou la case *Plein ecran*) le trouve a ce moment-la ; le plein ecran
demande par la case ou par un preset est **refuse sur l'ecran des reglages** (sauf `--fullscreen`). `start.bat --projeter` ouvre aussi
la projection tout de suite. Il accepte les memes options que le script, par exemple
`start.bat -d "Microphone (Realtek(R) Audio)"` ou `start.bat --text "CASUAL RAVERS"`.

**PC a deux cartes graphiques** : `start.bat` prend la carte dediee sur secteur et la puce integree sur batterie. Pour imposer l'une ou l'autre : onglet *Display*, **Graphics card** (pris au prochain lancement).

La **console** se reduit toute seule dans la barre des taches une fois l'appli lancee (elle reste visible pour les premieres questions d'installation, pour `--diagnostic`, `--rapport-bug`, `--list-devices`, `--dry-run`... et avec `set CASUAL_CONSOLE=1` avant `start.bat`). Si l'appli s'arrete avec une erreur, la console reduite reste ouverte, intitulee « casual-overlay : ERREUR » : clique-la dans la barre des taches pour lire le message.

En ligne de commande :

```bash
python audio2wave_gl.py --list-devices                    # nom exact de l'entree dshow
python audio2wave_gl.py -d "Microphone (Realtek(R) Audio)"
python audio2wave_gl.py -d "Microphone (Realtek(R) Audio)" --gui   # avec la fenetre de reglages
python audio2wave_gl.py --gui --no-fullscreen             # GUI seule: choisir l'entree dans la fenetre
python audio2wave_gl.py --background pattern --gui        # fond en motif genere (pas besoin de -d)
python audio2wave_gl.py --bg-video clip.mp4 --gui         # fond = un fichier video brut en boucle (pas besoin de -d)
python audio2wave_gl.py --synthetic --no-fullscreen       # essai sans micro ni ffmpeg
python tools/check_gl.py                                        # verifications hors materiel
```

La fenetre s'ouvre sur le premier moniteur non principal (`--monitor N` pour choisir).
Logo anime : `--logo-video anim.webm` (WebM VP9 avec alpha, MOV ProRes 4444, GIF, APNG ; pour un MP4 a fond
uni, ajoute `--logo-key #00ff00`), ou GUI > Source > Video. Lu en boucle, avec pulsation et contour comme le logo.

Options principales : `--logo`, `--logo-video`, `--logo-key`, `--text "LIGNE 1\nLIGNE 2"`, `--logo-scale`, `--logo-pos x,y`, `--render-size`,
`--audio-device`, `--live-args "..."`, `--hud`, `--stats`.

## Fenetre de reglages (`--gui`)

La fenetre a **deux grandes parties**, separees par un trait violet et chacune coiffee d'un titre
de sa couleur (bleu LIVE, violet OVERLAY, ambre SCENES) ; chaque section porte son repere colore. Style sombre et sobre :
boutons arrondis (l'accent est reserve aux actions principales, comme *Sauvegarder*), radios en anneau, cases a coche, listes
deroulantes a chevron, curseurs a poignee d'accent, fenetre *courbe* comprise. Cet habillage s'applique aussi aux panneaux
d'audio2wave (Live, Snap, Ridge).

**SCENES (rangee ambre, tout en haut, toujours visible)** : une scene change **tout le look d'un clic** (ou F1 a F9 dans la
fenetre de rendu, avec `--gui`). Une scene = **le fond (audio2wave OU motif genere) + l'overlay**, car le motif genere
remplace le visuel d'audio2wave : s'il est choisi, la scene retient son reglage, sinon elle retient le mode (Live, Snap ou
Ridge) et son preset. Pour en creer une : regle tout comme d'habitude, clique *+ Nouvelle scene*, donne un nom, *Enregistrer*
(elle capture l'etat actuel). Clic sur une touche = charger ; **clic droit** = mettre a jour avec l'etat actuel, supprimer.
**Mode VJ** (a droite de la rangee) : *▶ VJ* enchaine tes scenes tout seul, une toutes les N secondes, avec un **flash blanc
et des bandes de glitch d'une demi-seconde** a chaque changement (le chiffre sur le bouton = secondes avant la prochaine).
*▶▶* passe tout de suite a la suivante. *reglages VJ* : **dans l'ordre** ou **au hasard** (jamais la meme scene deux fois
de suite), et la duree (10 s, 20 s, 30 s, 1 min, 2 min, 5 min). Choisir une scene a la main met le VJ en pause, pour qu'il ne
se batte pas avec toi. Dans la fenetre de rendu : **Espace** = lecture / pause, **fleche droite** = scene suivante. Il faut
au moins 2 scenes dans le set. Un changement de mode (Live, Snap, Ridge) prend environ une seconde : le flash le masque en partie.
**Une scene ne change ni l'entree audio (elle reste celle qui est active), ni le plein ecran / la taille de la fenetre de
rendu**, et quand le VJ tourne la fenetre de reglages garde sa taille meme si une scene change de mode.
**Full Randomizer** : un 3e ordre du VJ (menu *≡* de la barre, ou *Etendre* > *ordre*), qui **fabrique une scene au hasard a chaque
changement** au lieu de lire le set (il marche meme avec un set vide). Le panneau etendu affiche alors ses reglages, propres a chaque
set. **Deux banques d'assets, chacune avec autant de dossiers que tu veux** : la banque **FOND** (des videos plein cadre, qui servent
de fond) et la banque **OVERLAY** (images png / jpg / bmp, animations et videos, qui servent de logo). **C'est le dossier qui
classe, pas l'extension** (un .mov peut etre une animation a fond transparent comme une video) : pour qu'une video serve aux deux,
declare son dossier dans les deux banques. Les **sous-dossiers sont des categories** que l'on coche, par banque. Le Full
Randomizer tire aussi les **sources du fond** (preset de fond genere, preset audio2wave du mode courant sans changer de mode, video
de la banque FOND, ou **config aleatoire** : un fond entierement nouveau, genere ou un visuel audio2wave dans un mode (Live / Snap /
Ridge, au choix) et un preset de ce mode tires au hasard), celles de l'**overlay** (preset overlay, ou **config
aleatoire** : logo, contour, effets, halo / fonte / cellules et noise entierement nouveaux, avec au plus deux effets couteux a la
fois ; effets du logo allumes au hasard par-dessus un preset ; media de la banque OVERLAY) et respecte des **verrous** (fond, media, effets : la couche verrouillee
reste telle quelle pendant que le reste varie). **L'overlay est toujours centre et statique** (position au centre, automation de position coupee, meme avec un
preset qui le decale). Jamais deux fois de suite le meme media ni le meme preset. *Tirer maintenant* tire
tout de suite ; *Garder ce tirage...* ouvre une fenetre qui propose les **noms du preset de fond, du preset overlay et de la scene**
(un champ vide = pas enregistre) : un tirage en config aleatoire qui te plait devient ainsi un vrai preset, reutilisable ailleurs.
La duree est celle du set (*duree par defaut*).
**Sets** : un set est un enchainement de scenes enregistre sous un nom. Les scenes sont des **briques** (une
bibliotheque, sans limite) : un set les **reference**, autant de fois qu'on veut et dans plusieurs sets ; modifier une scene
la modifie partout. Chaque entree d'un set peut porter son **propre media** (logo image, texte ou video : clic droit >
*Media de cette entree : utiliser le logo / texte actuel*, pastille ● sur la touche) : la meme scene peut passer deux fois,
avec deux logos differents. Le menu **SET** (a gauche de la rangee) change de set, en cree (vide ou copie), renomme,
supprime (les scenes restent), **exporte** le set dans un fichier `.json` autonome (le set et les scenes qu'il utilise ;
les medias restent des chemins, un media absent sur l'autre machine est signale) et **importe** un set. A l'import, un nom de
set ou de scene deja pris : *Renommer* (on garde les deux : `nom (2)`) ou *Remplacer* (avec confirmation) ; un fichier illisible
ou d'une version plus recente donne un message, sans rien effacer. **Changer de set redemarre le VJ** s'il tournait (premiere
scene du nouveau set), et chaque set a son ordre et sa duree de VJ. F1..F9 sont les 9 premieres entrees du set actif ; au-dela,
elles n'ont pas de touche mais restent dans la barre (le VJ les joue toutes). *+ Scene* : nouvelle scene depuis l'etat actuel, ou ajout d'une scene deja
enregistree. La barre met toutes les touches dans une **bande qui defile** (molette, fleches ◀ ▶ qui apparaissent quand tout ne tient pas ;
la scene active reste visible) : les boutons du VJ restent toujours visibles. Clic droit sur une touche : mettre a jour la
scene, media, monter / descendre, retirer du set, supprimer de la bibliotheque.
**Export en archive** : *Exporter ce set* ecrit par defaut un `.zip` qui embarque le set ET les medias qu'il utilise (images, videos, animations ; un media
identique n'est copie qu'une fois). Sur une autre machine, *Importer* ce `.zip` extrait les medias (dossier `~/.audio2wave/imported`) et refait les chemins : le set
se rejoue tel quel. Un `.json` seul reste possible (sans medias). **Annuler / Retablir** (Ctrl+Z / Ctrl+Y, menu SET, boutons du panneau etendu) defait les
operations sur les scenes et les sets (retrait, deplacement, +5, import...). **Apercu** : chaque scene garde une miniature de la projection (prise a l'enregistrement
ou au premier passage, clic droit pour la refaire). **Securite GPU** : quand le VJ enchaine, une scene dont les effets (cellules, halo, fonte) ne tiendraient plus
dans le budget d'une image est allegee ; une scene choisie a la main n'est jamais modifiee.
**Rythme detecte** : l'application estime le **BPM** a partir des kicks (libelle « BPM auto » dans l'onglet *Masters*). *Tempo auto* cale le master du
tempo (et la cadence du strobe en mode Cadence) dessus ; le tap tempo reste disponible. Elle repere aussi la **montee et le drop** (les basses disparaissent
un moment, puis reviennent d'un coup) : *Montee / drop auto* lance la montee sur la cassure et la relache au drop (flash), et le reglage de set
*Changer de scene sur le drop detecte* (menu « reglages VJ ») fait enchainer la scene suivante au drop.
**Strobe** (onglet *Live*) : modes Manuel, Kick et **Leger** (un kick sur N, 4 par defaut = un eclair par mesure). Le curseur **Sombre** limite l'eclair aux **parties sombres** de l'image (seuil de luminosite ; 100 % = toute l'image). La detection du kick a ete rendue plus sensible (elle manquait deux kicks sur trois sur un morceau realiste). Le Verrou est dans l'onglet *Masters*.
**Textes en rotation** (onglet *Logo*, source Texte) : sous le texte principal, la zone « Textes suivants » (un par ligne). Les textes se succedent en boucle toutes les N mesures (menu « Changer toutes les », 4 par defaut) avec un fondu court ; sans kick, le changement se fait quand meme au temps. Le Full Randomizer accepte aussi plusieurs textes dans son champ « texte », separes par `|` : chaque tirage en choisit un.

**Foudre** (interrupteur **Strobe / Foudre** de l'onglet *Live*) : une alternative subtile au strobe. Sur chaque kick, un reseau de lumiere vivant, comme un systeme nerveux ou des racines, grandit depuis le centre : de nouvelles routes poussent et se rejoignent en boucles, les principales se consolident et portent des ramifications de plus en plus fines, les anciennes s'effacent, et un pouls court le long des routes du centre vers la peripherie a chaque kick. Le plafond d'energie suit la phase du morceau, les basses le font respirer, les aigus font scintiller les fines branches, le silence le retracte en quelques secondes. Le bouton Strobe maintenu le tient au maximum, la Montee releve son plafond, le Drop declenche une grande decharge, la PANIQUE le vide. Reglages : Intensite, Portee, Couleur du halo (coeur toujours blanc) ; jamais de flash plein ecran.
**Menu *≡* > *Etendre le panneau*** (a droite de la barre) : un panneau sous la barre montre le set en detail, et la fenetre grandit de sa
hauteur (elle reprend sa taille quand on *Reduit*). Une ligne par entree : sa scene (clic = la charger), son **media lie avec
sa vignette** (image, premiere image d'une video ; pour un texte, le texte ; en rouge si le fichier est introuvable), la
**duree propre** a l'entree dans le VJ (ou celle du set), une case **VJ** (decochee : le VJ la saute, mais elle reste
chargeable a la main), *Renommer* (la scene, dans tous les sets) et *Retirer*. **Changer l'ordre : glisse le numero
d'une ligne** sur la ligne visee. **Lignes cochees** (case a gauche, Maj = une plage) : retirer du set, VJ off / on, duree, dupliquer, copier
vers un autre set. **Bibliotheque** (bouton en bas a droite du panneau) : toute la liste des scenes a gauche du set, a glisser sur la liste pour
les ajouter a l'endroit voulu. Les scenes tirees par *+* / *+5* sont **provisoires** (✱) : *Garder* (avec renommage sur place) pour les conserver,
*Retirer les ✱* pour ecarter celles qui ne plaisent pas. Sous la liste : *+* (une scene aleatoire), *+5* (cinq d'un coup) et *Dupliquer la derniere*.
En tete : l'ordre et la duree par defaut du set, et la duree d'une boucle.
**Deux familles de medias** : ceux de l'**overlay** (logo image, texte, video du logo) et ceux d'**audio2wave** (en mode
Snap, style pencil : *video interieure* et *video exterieure*). Une scene capture les siens a l'enregistrement (ceux de
l'overlay, et ceux du panneau Snap) ; chaque entree d'un set peut en plus en **remplacer** (pose par-dessus ceux de la
scene). Le panneau etendu montre, pour chaque entree, trois zones : OVERLAY, AUDIO2WAVE video int., AUDIO2WAVE video ext.
(media propre a l'entree en couleur avec sa croix, media capture par la scene en gris ; les zones audio2wave sont grisees
si la scene n'est pas une scene Snap).
**Glisser-deposer** : depose un fichier **sur la zone voulue** du panneau : la video interieure ou exterieure d'audio2wave (une
video seulement) ou l'overlay (image png / jpg / bmp, video ou animation gif / webm / mp4 / mov / mkv / avi / webp). Depose
sur une **touche de la barre**, un petit menu demande la destination. Si la scene est a l'ecran, le media s'affiche tout de
suite. Plusieurs fichiers : le premier est pris. Demande le paquet `tkinterdnd2` (dans `requirements-gl.txt` ; s'il manque,
tout marche sauf le glisser-deposer).
**Enregistrement** : les champs de fichier tapes a la main sans Entree (logo, video du logo, videos d'audio2wave, texte)
sont valides juste avant la capture : une scene retient toujours ce qui est a l'ecran.
Tout est dans `~/.audio2wave/scenes.json` (un ancien fichier est lu comme un set `principal`), **tout y compris l'etat du panneau d'audio2wave** : les scenes
n'ajoutent rien aux presets d'audio2wave (une scene et un preset sont deux choses differentes). Les scenes creees avec
une ancienne version (elles rangeaient un preset `scene-<nom>` chez audio2wave) sont migrees toutes seules au
lancement suivant, et ces presets sont retires de leurs listes.

**LIVE (titre bleu, a gauche)** : **la fenetre de reglages d'`audio2wave_live.py --gui`, reprise telle
quelle** du depot audio2wave (meme theme, automations de courbes, info-bulles) pour le visuel de fond
ffmpeg : chaque reglage remplace le flux a chaud (environ 0,4 s apres le dernier), sans que la
fenetre video ne bouge. La taille de fenetre n'y est pas reprise ; la case *Plein ecran* commande la fenetre
video. **Ses presets sont la** (section *PRESETS LIVE*, en bas : Charger / Mettre a jour / Supprimer /
Sauvegarder sous), partages avec audio2wave (memes fichiers).

**Live, Snap, Ridge** : les boutons *Live / Snap / Ridge* (a cote de l'entree audio) changent le mode d'audio2wave
qui fournit le fond, dans la meme fenetre : le panneau de gauche devient celui du mode (ses reglages, ses
presets *PRESETS SNAP* / *PRESETS RIDGE*, ceux d'audio2wave), la partie OVERLAY reste telle quelle. Snap (photo de
l'onde : crayon, rekordbox, onde pleine) et Ridge (vagues empilees) sont dessines en Python par audio2wave, puis
affiches comme fond avec le logo et les effets par-dessus. Le panneau de ces modes est plus haut que celui de
Live : il defile (ascenseur ou molette). Ridge demande une entree audio (a choisir d'abord dans Live ou Snap).

**OVERLAY (bandeau violet, a droite)** : les panneaux propres a casual-overlay, en commencant par
les **presets overlay** (section *PRESETS OVERLAY*, en haut) : un preset = le look du logo ou
texte, des effets, du halo, de la fonte, des cellules et leurs automations (**pas le fond**, qui a ses propres presets,
ni la sensibilite du kick, qui depend du micro). Memes gestes que les presets live : *Charger* (le menu applique
tout de suite), *Mettre a jour*, *Supprimer*, *Sauvegarder sous* un nom, *Restaurer*. **Tous les presets se modifient
et se suppriment, integres compris** (`default`, `sobre`, `neon`, `chaos`) : *Restaurer* rend les integres
d'origine, sans toucher aux tiens. `default` reste toujours le premier de la liste (modifie, il devient le point de
depart ; le supprimer le remet a sa version d'origine). Ils sont dans `~/.audio2wave/overlay_presets.json`.
Le **fond** a le meme jeu de presets (section *PRESETS FOND*, dans le bloc Fond de la partie LIVE) : source
Audio2wave / motif genere, palette, couleurs, reglages du motif et leurs automations, dans
`~/.audio2wave/background_presets.json`. Charger l'un ne touche jamais l'autre.

Sous les presets, le reste de la partie OVERLAY est range en **onglets** pour que la fenetre reste courte
(environ 650 px de haut) : *Effets*, *Logo*, *Aura du logo* (halo holographique et reaction du logo a l'audio),
*Fonte du logo*, *Cellules*, *Noise* ; *Affichage et analyse* est une section repliable sous les onglets.

- **Fond video** : un fichier video ou une animation (mp4, mov, mkv, webm, avi, gif...) lu **en boucle, plein cadre, a sa cadence**, a la place
  du visuel d'audio2wave ; le logo et tous les effets s'appliquent par-dessus. Reglages : le fichier (champ, *...*, *Aucune*, ou **glisser un
  fichier sur le bloc**) et le cadrage (*Remplir* : couvre le cadre et recadre le debordement, ratio garde ; *Etirer*). Une scene retient
  son fond video (fichier + cadrage) comme un fond genere, et les presets de fond le contiennent. En ligne de commande : `--bg-video FICHIER`.
- **Fond** (en tete de la partie LIVE : un choix *Audio2wave* / *Fond genere* / *Video*, et **un seul des trois est affiche a la fois** :
  le panneau d'audio2wave, les reglages du fond genere, ou ceux du **fond video**, avec les presets de fond) : *Audio2wave* (le mode de gauche : Live, Snap ou Ridge) ou *Fond genere* (degrades + damier animes par la
  carte graphique : palette Arc-en-ciel, Duo ou Banc de test (copie exacte du motif de test, sans reglage), couleurs, angle, teinte, vitesse, taille des
  carreaux, contraste, cadence, reaction au kick ; effet immediat). Palette **Stochastique** : un tramage de points (couleur 1 sur couleur 2) dont la
  densite dessine un champ qui bouge (bruit fluide, vagues ou degrade) ; reglages propres : taille des points, regularite (1 = sans amas ni trous,
  0 = grain aleatoire), variation de taille, densite, arc-en-ciel, inversion. Le son la module : les basses ajoutent des points, le kick donne un coup
  de contraste et fait avancer les vagues, les aigus font scintiller les points. Palette **Labyrinthe** : une reaction-diffusion (motif de Turing,
  comme une empreinte digitale) simulee par la carte graphique, des taches qui ne se touchent jamais et se soudent en lignes sinueuses, en trois
  couches colorees decalees sur un fond sombre ; reglages : forme (taches -> labyrinthe), taille du motif, ecart des couches, quatre couleurs. Les
  basses poussent vers les lignes et accelerent le motif, chaque kick seme de nouvelles taches et ecarte un instant les couches.
  Variete : points, lignes et grosses taches dans la meme image, par zones qui derivent (Derive) : les lignes s'agglomerent en taches la ou la
  zone passe. Epaisseur des couches : couche 1 epaisse dessous, couche 3 fine dessus (liseres emboites). Symetrie (miroirs, quadrants, rotation a
  N branches) : l'image est colonisee de facon symetrique, mais le dessin lui-meme reste libre ; Liberte regle a quel point (0 = miroir parfait).
  Forme, ecart, variete, epaisseur et liberte suivent des automations (actives par defaut).
- **Noise** : deux sources de hasard, A et B, qui jouent le role d'une musique imaginaire : des ondulations et des coups, meme sans son.
  Chacune a son type (smooth, steps, bursts, drift, pulses, chaos), sa vitesse (libre ou calee sur les temps) et sa force ; ce qu'elles
  font bouger se choisit dans l'onglet *Routing* (« + Noise A » / « + Noise B », en bas du menu de source ; rien par defaut).
- **Effets** : les 5 effets (interrupteur + intensite), intensite globale, sensibilite du kick.
  Wobble, onde de choc, aberration et glitch s'appliquent au **fond** et au **logo** chacun dans sa
  couche : par defaut « Memes effets que le fond » est coche (comportement d'origine), decochee, le
  logo a ses propres interrupteurs et intensites, ses ondes partent de son centre et son glitch tire
  d'autres bandes (ex. un fond qui ondule sur les basses, un logo net qui n'encaisse que le glitch).
  L'effet 5 (pulsation, tremblement, contour du logo) reste a part.
- **Halo holographique** : une lumiere irisee a grande portee autour du logo (image, texte ou video) qui
  **deforme le fond** (lentille, ondes qui partent du logo, franges colorees) et y traine de la poussiere
  d'etoiles ; le logo reste net. Actif par defaut, anime par le temps seulement (reaction a l'audio a 0 ;
  touche C). Reglages (intensite, portee, deformation, poussiere, vitesse, reaction audio) dans le bloc
  (onglet *Aura du logo*).
- **Fonte acide du logo** (onglet *Fonte du logo*, touche M) : le logo, le texte ou la video se **dissout sur
  place**, ronge par un acide : des trous grandissent, leur lisiere vire au vert-jaune acide et brille, puis
  la matiere se reforme, en boucle (intact, fond, dissous, se reforme). Reglages : profondeur (1 = il disparait
  entierement), duree du cycle, grain des trous, bord acide, couleur de l'acide, reaction audio. Coupee par
  defaut et non audioreactive ; l'aura suit la forme rongee.
- **Cellules organiques** (onglet *Cellules*, touche V) : le logo, le texte ou la video **se decompose en
  cellules** (Voronoi). Il garde sa forme : il est fait de bulles qui glissent, se retrecissent et s'ecartent les
  unes des autres, chacune en aplat translucide avec contour et reflet de bulle (cell shading). Les cellules ne
  reprennent que la forme du logo, jamais la zone qu'il occupe. Reglages : decomposition (0 = logo intact, 1 =
  cellules separees), rayon des cellules (petit = bulles isolees, grand = elles se touchent), taille des
  cellules, vitesse, aplat (couleurs d'origine ou couleur du centre de la cellule), couleur du contour, reaction
  audio. Coupee par defaut et non audioreactive. Limite : les cellules restent dans le rectangle du logo.
- **Logo / texte** : source *Image* (PNG) ou *Texte* (tape directement dans la fenetre, plusieurs lignes, police, couleur, alignement, taille), puis position X/Y, opacite, pulsation au kick, tremblement, contour
  lumineux (intensite, rayon, couleur). Effet immediat.
- **Analyse audio et affichage** : entree d'analyse, plein ecran, sauver les reglages
  (barres debug et rechargement des shaders : touches H et R seulement), mesures et statut.

**Automations** : chaque curseur du motif, du logo et des effets a une case `~` (il varie tout seul) et un
bouton `∿` qui ouvre l'editeur de courbe d'audio2wave (sinus, triangle, carre, dents de scie, aleatoire,
ou dessin libre, avec sa propre vitesse). Par defaut, le fond et les effets sont animes (periodes toutes
differentes, donc jamais deux fois la meme image) et le logo reste fixe ; « Automations actives » (ou la
touche T, ou `--no-automation`) fige tout, « Ambiance par defaut » remet l'etat d'origine.
Les automations fonctionnent aussi sans `--gui`.
Trois sauvegardes distinctes : les presets live (audio2wave), les presets overlay (plusieurs, nommes), et
le bouton *Sauver reglages* (ou la touche P) qui enregistre les reglages courants de l'overlay dans
`gl_params.json`, rechargee au lancement.
Les touches ci-dessous restent actives dans la fenetre video, et la GUI suit leurs changements.

## Touches

| Touche | Action |
|---|---|
| Echap | quitter (avec la fenetre de reglages : ferme seulement la projection) |
| F | fenetre / plein ecran (cherche le projecteur a ce moment-la) |
| B | fond : spectre audio / motif genere / video (si un fichier est choisi) |
| T | automations : actives / figees |
| H | barres de debug (basses, mediums, aigus, RMS, kick + etat des effets) |
| 1 a 5 | wobble, ripple, aberration chromatique, glitch (fond), effets du logo (pulsation, contour) |
| Maj + 1 a 4 | le meme effet sur la couche du logo (delie fond et logo) |
| F1 a F9 | scenes 1 a 9 (avec `--gui`) |
| Espace | mode VJ : lecture / pause (avec `--gui`) |
| Fleche droite | mode VJ : scene suivante (avec `--gui`) |
| L | lier / separer les effets du fond et du logo |
| C | halo holographique : on / off |
| M | fonte acide du logo : on / off |
| V | cellules organiques du logo : on / off |
| + / - (ou PageUp / PageDown) | intensite globale |
| Haut / Bas | sensibilite de la detection du kick |
| R | recharge les shaders (`gl_shaders/*.glsl`) et les reglages |
| P | sauve les reglages dans `~/.audio2wave/gl_params.json` |

## Ameliorations futures

Pistes identifiees, pas encore faites (les plus lourdes en dernier) :

- **Detection du kick et des phases a affiner avec de la vraie musique** : mieux avec une musique jouee par un telephone (plancher du kick abaisse,
  bande 20-400 Hz, seuils des phases proportionnels a l'energie), mais pas encore parfait. Les seuils viennent de signaux synthetiques : relever des
  enregistrements reels (telephone a differentes distances, sono, micro de PC), noter les kicks manques ou en trop et les mauvaises phases, puis recaler
  (`WideRise`, `KICK_MIN`, `phase.thresholds`). Pistes : detecteur de kick sur un flux d'attaques multi-bandes, niveau de reference appris sur plusieurs
  minutes, voyant de confiance de la detection.
- **Fenetres de participation (doodles)** : au lieu d'un flux continu, le QR de la projection ne s'allume qu'a des moments choisis (une
  cassure, une montee) et le site n'accepte les depots que pendant ce temps. Cree un rendez-vous pour le public, et sert aussi de levier de
  moderation et de charge GPU. Risques : frustre ceux qui deposent hors fenetre, et demande au VJ d'y penser pendant un set. A decider
  d'apres les chiffres reels d'une soiree (repartition des depots dans le temps, rafales). Voir aussi : demarrage a froid (rejouer des doodles
  de soirees passees en debut de soiree, a moderer d'abord).

- **Sources audio par couche, suite** : les niveaux 1 a 3 et la source « Auto » (tableau phase x couche, avec voyants) sont faits (Auto est le defaut). Reste : l'inversion entre couches (le fond s'eclaire quand le logo se calme) et un autre micro pour une couche.
- **Mode VJ plus riche** : la base est faite (enchainement toutes les N secondes, dans l'ordre, au hasard ou Full Randomizer, flash a
  chaque changement, Espace et fleche droite, panneau « Etendre » avec duree propre et exclusion par scene, ordre libre,
  medias lies aux scenes par glisser-deposer). Reste a faire :
  - **Full Randomizer** : duree tiree dans une plage, poids / favoris et exclusions de la banque, tirage du mode audio2wave
    (Live / Snap / Ridge), position et taille du logo, tag par fichier (au lieu de tout classer par dossier).
  - **Une vraie transition** (fondu des reglages numeriques ; un changement de mode Live -> Snap coupe la source, donc
    plutot un fondu enchaine d'image a image).
  - Reglages de transition (type, duree du flash) dans le panneau etendu.
  L'interface doit rester simple et agreable : les options avancees vivent dans le panneau deplie, jamais dans la barre.
- **Sets plus riches** : la base est faite (bibliotheque de scenes, sets, media par entree, export / import avec medias en archive
  `.zip`, annuler / retablir, changement de set qui redemarre le VJ, panneau etendu, glisser-deposer). Pistes : raccourci clavier
  pour changer de set en soiree et un acces plus rapide aux scenes au-dela de F9 (pages).
- **Halo holographique plus riche** : automations de l'intensite et de la portee, teinte reglable, forme de
  la poussiere (etoiles a branches, comete), trainee directionnelle (vent) plutot que radiale, et mode
  « ombre » (soustractif) pour assombrir aussi le fond.
- **Synchro du logo anime sur le kick** : vitesse de lecture ou saut d'image au rythme de la musique
  (le fichier est lu a sa cadence propre).
- **Modes Snap et Ridge en GL** : faits (60 images/s, tous les styles de Snap, Ridge). Reste : `--stereo` / `--split-channels` (le son
  vient du tampon mono de l'analyse), brancher leurs automations de courbes sur le moteur GL et charger leur Mode VJ (enchainement de
  presets) en meme temps qu'un preset overlay.
- **Fond shader utilisateur** : un nouveau mode de fond, a cote de live, motif et video, qui charge un fichier `.frag` choisi par l'utilisateur
  (dossier `~/.audio2wave/shaders/`), sans toucher au code. Contrat d'uniforms fixe et versionne : `u_time`, `u_res`, `u_bass`, `u_mid`,
  `u_high`, `u_beat`, `u_since_beat`, `u_phase` et quatre curseurs generiques `u_p1..u_p4` ; adaptateur `mainImage` pour recopier des shaders
  Shadertoy. Rechargement automatique a l'enregistrement ; une erreur de compilation s'affiche dans le statut (avec la ligne) et l'ancien
  shader continue de tourner. S'integre aux scenes, aux presets de fond, au Full Randomizer (banque de shaders) et aux archives de set
  (le fichier est embarque). Securite GPU : cout mesure par `PerfGuard`, coupure automatique et retour au fond precedent si un shader
  est trop lourd. Pistes ensuite : effets de post-traitement utilisateur chainables (lisent l'image finale), puis un editeur integre.
- **Detourage plus fin du logo video** : similarite et fondu reglables dans la GUI (valeurs fixes),
  et relance du decodage sans a-coup.
- **Plusieurs logos ou textes a la fois**, chacun avec sa couche d'effets.
- **Latence audio -> image** : la chaine logicielle est mesuree (~29 ms mediane, `tools/mesure_latence.py`). Reste l'affichage
  (balayage de l'ecran, traitement du videoprojecteur : camera rapide ou photodiode) et les leviers (bloc de capture plus petit,
  fenetre d'analyse plus courte).
- **Version portable** : essai sur un PC vierge ou une machine virtuelle (prerequis Visual C++ de numpy), build ffmpeg
  « essentials » plus leger par defaut, et un vrai installateur ou un `.exe` si le dossier ne suffit plus.
- **Sortie Spout/NDI** vers un logiciel de VJing.
- **Entree MIDI** pour piloter les reglages (masters, scenes, panique, strobe), avec un apprentissage par clic (« learn »).
- **Phases auto, etape suivante** : memoriser les seuils appris d'un morceau ou d'une soiree, lier des scenes aux phases
  (« pic » = scene energique, « ambiance » = scene calme, en Mode VJ) et afficher la timeline des phases dans la console.
- **Changement de scene au drop ou a la montee** (le VJ le fait deja au drop), avec un fondu enchaine d'image a image plutot
  qu'un flash ; rejoint la « vraie transition » du Mode VJ.
- **Telecommande sur telephone** : petite page web servie en local (scenes, panique, masters, VJ), pour piloter sans avoir
  l'ordinateur sous la main. A securiser (reseau local seulement, code d'acces).

Details d'architecture, pieges et mesures : [CLAUDE.md](CLAUDE.md).

## Telecommande telephone

Pilote les scenes, le VJ, le Verrou, le strobe, la montee / drop, les masters (reactivite, effets, overlay, fond, teinte, tempo), les 4 memoires, « Temps 1 » et le texte du logo depuis un telephone, sur le Wi-Fi local.

1. Dans les reglages, onglet *Affichage* : coche **Telecommande telephone** (desactivee a chaque lancement), puis **QR / code...**.
2. Scanne le QR avec l'appareil photo du telephone (meme Wi-Fi que l'ordi), ou ouvre l'adresse affichee et tape le code a 6 chiffres.
3. Optionnel : « Ajouter a l'ecran d'accueil » pour l'ouvrir comme une appli.

Limites et securite : reseau local seulement (les adresses hors reseau prive sont refusees), trafic **non chiffre** (HTTP) : ne l'utilise pas sur un Wi-Fi public ; un seul telephone a la fois ; pas de bouton PANIQUE ni de tap tempo (reste sur l'ordi). Si le telephone ne trouve pas l'ordi : autorise Python dans le pare-feu Windows pour le profil *Prive*, et verifie que le routeur n'a pas l'isolation des clients (« AP isolation »). L'apercu de l'ecran est facultatif et coupe par defaut.
