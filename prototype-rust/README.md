# Prototype Rust (#271 ; lots faits : #526, #536, #537, #538, #527)

Une projection en Rust, et son ecran de jeu en web, qui affichent de vraies scenes de casual-overlay avec les shaders de l'application (`../gl_shaders/`, lus sur place, ni copies ni modifies).
Il sert a decider si la reecriture continue : voir le rapport, `docs/plans/2026-12-28-prototype-rust-rapport-527.md`. L'application en service reste celle de Python ; la CI ne compile pas ce dossier.

## Lancer

Rust, variante `gnullvm` choisie par `rust-toolchain.toml` (rustup l'installe a la premiere compilation) : tout vient de Rust, sans les outils C++ de Microsoft. Puis depuis la racine du depot, avec le Python du projet :

```powershell
python tools/export_prototype.py            # table des reglages, scenes fabriquees, references (prototype-rust/export/, ignore par git)
cd prototype-rust
cargo run --release                         # les scenes fabriquees ; fleches = scene, F = plein ecran, Echap = quitter
cargo run --release -- --aide
cargo test                                  # reglages, scenes, et chaque valeur envoyee aux shaders contre l'application
cargo run --release -- --verifier           # les images contre celles de l'application
cargo run --release -- --mesurer            # temps GPU
cargo run --release -- --coral              # motifs murs de Coral, a comparer ensuite avec : python tools/export_prototype.py --coral (depuis la racine)
```

Avec ses propres scenes (fichier seulement lu ; les images des textes de logo vont HORS du depot) :

```powershell
python tools/export_prototype.py --textes "$env:USERPROFILE\.audio2wave\scenes.json" "$env:TEMP\textes-proto"
cargo run --release -- "$env:USERPROFILE\.audio2wave\scenes.json" --textes "$env:TEMP\textes-proto" --liste
```

`--liste` dit, scene par scene, ce que le prototype n'en montre pas.

## Ecran de jeu (#527)

```powershell
cargo build --release --workspace           # le moteur (casual-proto.exe) et l'ecran (casual-ecran.exe)
.\target\release\casual-ecran.exe "$env:USERPROFILE\.audio2wave\scenes.json" --textes "$env:TEMP\textes-proto" --micro defaut --plein-ecran
```

L'ecran lance le moteur s'il n'y en a pas et lui passe ses options (depuis `prototype-rust`). Sans option : les scenes fabriquees. Avec un seul ecran, ne pas mettre `--plein-ecran` : la projection
couvrirait l'ecran de jeu (F bascule, Echap ferme la projection).

Deux programmes : l'ecran ferme, fige ou tue, la projection continue ; relance, il retrouve la scene, les masters et la projection, car il ne garde rien lui-meme. Projection fermee et plus personne
pour piloter, le moteur s'arrete seul au bout de 30 s. Une scene incomplete porte « ! N MISSING » ; le detail est dans son infobulle et sous la scene active.

`ecran/` : `src/main.rs` relaie les messages entre la page et le canal, `web/` est la page, sans outil de construction. `python tools/essai_ecran.py` la pilote avec de vrais clics.

## Son

`--micro defaut` (ou un rang ou un morceau de nom de `--liste-micros`). Micro absent ou debranche : message, l'image continue, nouvel essai toutes les 2 s. Le detecteur est volontairement simple
(trois bandes par filtres, kick = montee franche des graves) : ce n'est pas celui de l'application, ni snare, ni hat, ni tempo, ni phases. Chaque reglage garde sa source par defaut.

## Pilotage par un autre programme

`--canal` ouvre un canal TCP sur 127.0.0.1 ; port et jeton sont dans `%TEMP%\casual-proto\canal.json`, retire a la fermeture. Une ligne de JSON par message, `{"jeton": "..."}` d'abord, puis :

| Commande | Effet |
|---|---|
| `{"cmd": "scene", "index": 3}` | affiche la scene ; `{"type": "affichee", "index": 3}` quand elle est a l'ecran |
| `{"cmd": "master", "key": "bg_master", "value": 0.5}` | `fx_master`, `bg_master` ou `overlay_master` |
| `{"cmd": "strobe", "down": true}` | tenu ; a redire toutes les 0,6 s au plus, sinon il s'arrete (client tue ou fige) |
| `{"cmd": "panic"}` | coupe effets, halo et strobe, masters a 1, jusqu'a la scene suivante |
| `{"cmd": "ecran", "index": 1}`, `{"cmd": "projection", "on": true}` | choix de l'ecran, ouvrir ou fermer la projection |
| `{"cmd": "vignette", "index": 3}` | l'image rangee par l'application avec la scene (`previews/`), en base64, ou rien |
| `{"cmd": "mesure"}`, `{"cmd": "quitter"}` | duree des images depuis la derniere mesure ; ferme le moteur |

L'etat revient a chaque changement, 5 fois par seconde au plus, avec les champs de la telecommande (`core/remote_state.py`). Seule la derniere valeur d'un curseur compte. Avec `--canal`, Echap ferme
la projection sans quitter, tant que quelqu'un pilote. `python tools/essai_canal.py` verifie le tout avec un client sans interface.

## Organisation

- `reglages.rs` : la table exportee, la validation (meme regle que `params_schema.validate`), une scene -> ses reglages, ce qui manque.
- `uniforms.rs` : les valeurs envoyees aux shaders, portees de `Renderer.draw`. `logo.rs` : l'image du logo. `rendu.rs` : les passes OpenGL 3.3.
- `coral.rs` : tous les calculs de Coral, sans carte graphique ; `simulation.rs` : ses passes et son etat garde d'une image a l'autre.
- `son.rs` : capture et detecteur ; `salle.rs` : masters, panique, limiteur du strobe ; `canal.rs` : les commandes ; `chargeur.rs` : les logos lus hors du fil de dessin.
- `fenetre.rs` : ecran, plein ecran, cadence, clavier. `verifier.rs` : comparaison et mesures. `build.rs` : symboles qui reclament la carte dediee.

## Ce qui est repris

Fonds Classic, Duo, damier fixe et Noise field (tous les champs, texture Wave), logo image ou texte (place, taille, opacite, contour, bordure), forces des quatre effets de base.
Coral (#537) : forme, taille, vitesse, couleurs, couches, Variety, Void, symetries, Liberte, masque, densite, Fluidity, Redraw (Wave, Living).
Halo du logo (#536) : tous les types sauf Oval, styles, couleurs, irregularites ; le calcul de distance garde ses formats et son nombre de passes. Halo coupe : aucune passe de plus (`--verifier` les compte).

**Laisse de cote, et signale** : halo Oval (l'ancien ; la scene s'affiche sans halo), Instant colonization de Coral, reglages complets, automations, cellules, fonte acide, vague et
remplissage du texte, sources et routage du son, rotation des textes, effets complementaires, texture Tiling, logo video, fonds video et audio2wave (fond noir). Les vieux noms de reglages que l'application convertit
(`noise_fx`, `holo_react_*`) ne concernent que le son : ils ne sont pas signales. `holo_legacy` est converti en type Oval ou Contour.

## Mesures (27/12/2026, poste de dev)

**Image** : ecart moyen au plus 0,0009 sur 255 (2 acceptes) sur les 7 cas sans halo et 0,0021 sur les 18 cas avec halo ; 0,0023 sur les 14 cas de Coral ; 0,0027 avec un son fabrique, les masters ou la panique, a 1280 x 720 apres 90 images, sur les deux cartes. Les references viennent de la puce integree.

**Temps GPU** (ms, 1920 x 1080, mediane de 200 images, logo compris). « Complet » : le meme programme que le prototype ; « variantes » : ce que l'application emploie vraiment depuis #522.

| Cas | Integree : prototype | appli, complet | appli, variantes | RX 5500M : prototype | appli, complet | appli, variantes |
|---|---|---|---|---|---|---|
| duo | 5,19 | 5,77 | 2,76 | 1,00 | 3,45 | 1,76 |
| duo-regle | 4,02 | 4,59 | 2,40 | 0,83 | 2,64 | 1,40 |
| duo-texte | 17,64 | 18,60 | 7,52 | 3,53 | 3,82 | 2,66 |
| classic | 5,07 | 5,71 | 2,73 | 0,98 | 2,24 | 1,71 |
| noise | 8,68 | 9,27 | 6,11 | 1,65 | 2,26 | 2,85 |
| noise-cellules | 11,06 | 11,68 | 8,55 | 2,04 | 2,60 | 2,59 |
| noise-onde | 13,41 | 14,61 | 8,58 | 3,77 | 4,30 | 2,66 |

A programme egal, le cout est le meme ou un peu plus bas. **Les variantes de #522 seraient a reprendre** : sans elles, le prototype coute jusqu'a 2,3 fois ce que coute l'application sur la puce
integree. Les chiffres de la RX sont a prendre avec prudence : elle baisse sa frequence quand la charge est legere.

**Halo**, memes conditions (28/12/2026), sur le fond du cas `duo` :

| Cas | Integree : prototype | appli, complet | appli, variantes | RX 5500M : prototype | appli, complet | appli, variantes |
|---|---|---|---|---|---|---|
| duo (sans halo) | 5,35 | 5,92 | 2,76 | 1,03 | 2,49 | 1,71 |
| halo-contour | 9,09 | 10,17 | 7,29 | 1,83 | 3,88 | 4,13 |
| halo-arcs | 11,13 | 12,22 | 9,22 | 2,29 | 2,91 | 3,50 |

Sur la puce integree, le halo ajoute donc 3,7 ms (Contour) et 5,8 ms (Arcs), contre 4,3 et 6,3 dans le programme complet de l'application, 4,5 et 6,5 dans ses variantes.

**Coral**, memes conditions (28/12/2026) : Pattern speed x1 et x16, taille 1 et 0,3 (`fin`).

| Cas | Integree : prototype | appli, complet | appli, variantes | RX 5500M : prototype | appli, complet | appli, variantes |
|---|---|---|---|---|---|---|
| coral | 5,90 | 6,77 | 3,09 | 1,14 | 3,56 | 2,00 |
| coral-x16 | 6,58 | 7,43 | 4,18 | 2,32 | 4,81 | 3,02 |
| coral-fin | 6,48 | 7,10 | 4,02 | 1,33 | 4,15 | 2,38 |
| coral-fin-x16 | 10,78 | 11,52 | 7,80 | 2,79 | 6,21 | 5,68 |

**Fidelite de Coral** apres 6000 pas depuis les memes germes, a carte egale : motif identique a celui de l'application (ecart moyen de V nul a 5 decimales) en points, lignes et taches, en 16 et en
32 bits, sur les deux cartes. Le ticket n'en demandait pas tant (part couverte a 0,03 pres, lignes a 5 % pres).

**Demarrage**, du lancement a la fenetre visible, 5 essais : prototype **0,64 s** (0,63 a 0,65) ; application, projection seule sans reglages (`--synthetic`), 1,45 s (1,43 a 1,54). Le tout premier
lancement d'un programme neuf est plus long, le temps que le pilote compile les shaders : 4,0 s observees une fois, donc au-dela des 3 s visees.

**Images par seconde** : 144 (la frequence de l'ecran) en regime etabli avec Duo ; irregulier (47 a 121) avec `duo-texte` en plein ecran sur la RX. Le dessin prend 0,4 ms de processeur ; le reste est
de l'attente de la carte, dont le temps par image varie de 3,6 a 11,6 ms d'un lancement a l'autre pour la meme scene. L'application, sur son visuel synthetique, tient 63 a 68 images/s sur cette carte.

**Canal** (`tools/essai_canal.py --secondes 60 --sans-synchro --micro defaut`, 28/12/2026, 120 scenes fabriquees, fenetre 1280 x 720) :

| | RX 5500M | Integree |
|---|---|---|
| Image la plus longue au repos | 8,9 ms | 8,7 ms |
| ... sous 115 000 commandes en 60 s (meme scene) | 9,7 ms | 12,6 ms |
| De la commande a la scene affichee, mediane / pire | 11 / 50 ms | 11 / 55 ms |
| Client tue pendant un strobe tenu : arret en | 203 ms | 202 ms |

## Pieges

- Le numero d'un champ de Noise field n'est pas son rang dans la liste : il est exporte.
- Coral : les tirages au hasard de Python sont exportes (positions et decalages des germes), pas refaits. Un motif eteint repart ici des memes germes ; l'application change alors de graine.
- Coral en 16 bits : l'arrondi au hasard depend du compteur de pas ; deux essais ne se comparent que s'ils partent du meme compteur.
- Comparer Coral a une reference de l'AUTRE carte : presque exact sur 90 images, mais 0,73 / 255 apres un changement de taille en cours de motif (0,0007 a carte egale).
- Session Windows verrouillee : toute fenetre tombe a 4 images/s, l'application aussi. Ne rien mesurer en fenetre dans cet etat.
- L'application n'a pas de rotation du logo : rien a reprendre. La pulsation au kick est dans le calcul de la place du logo (compare a Python) et suit le kick (#538).
- Le halo est allume par defaut : une scene qui n'en parle pas en a un.
- Multiplier l'alpha AVANT de reduire un grand logo, sinon ses bords prennent un lisere.
- La variante `gnu` de Rust ne suffit plus des qu'un paquet recent de Windows entre (`cpal`, et Tauri) : elle demande `dlltool` et un assembleur qu'elle ne livre pas, et les bibliotheques refaites
  avec les outils LLVM donnent un programme qui plante au demarrage. La variante `gnullvm` avec `rust-lld` (`.cargo/config.toml`) n'a besoin de rien d'autre : le dossier systeme, en dernier chemin de recherche, fournit les DLL de Windows dont Rust ne livre pas la version d'import.
- Tauri sans les outils de Microsoft : `tauri-build` appelle `windres` pour incruster icone et version dans le `.exe` ; `ecran/build.rs` saute cette etape (l'icone de la fenetre est la, pas celle
  du fichier) et copie `WebView2Loader.dll` a cote du programme. L'option `common-controls-v6` demande le meme outil : elle est coupee.
- Strobe : dans l'application, le bouton manuel tenu ne donne qu'un eclair par appui. Ici il se repete tant qu'il est tenu, sous le meme limiteur (10 par seconde, 8 s, puis pause).
- Les germes que les kicks sement dans Coral sont tires au hasard : meme nombre que l'application, pas aux memes places.
- L'installeur des outils C++ de Microsoft n'a pas abouti sur le poste (annule deux fois) ; Tauri les demande officiellement, mais s'en passe ici.
- Tuer l'ecran de jeu AVEC ses descendants (`taskkill /T`) emporte le moteur qu'il a lance.

**Non verifie** : la cadence en fenetre de Coral et du halo (session verrouillee pendant les essais ; le canal est mesure sans attendre l'ecran), de la vraie musique, un micro debranche en cours de route, le videoprojecteur, un deuxieme ecran (un seul etait branche), un autre PC.
