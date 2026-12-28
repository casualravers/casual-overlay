# Prototype Rust : rapport de decision (#527, parent #271)

Question : continue-t-on la reecriture en Rust avec une interface web, ou s'arrete-t-on la ?

**En bref** : les trois criteres mesurables sont tenus, avec une reserve sur le premier (cout GPU, voir plus bas). Le gain le plus net est l'interface : elle ne ralentit plus l'image et elle repond
tout de suite. Le prototype ne couvre qu'une petite partie de l'application ; le gros du travail, et le vrai risque (la detection du son), sont devant. Les criteres 4 et 5 sont a juger par l'utilisateur.

![Ecran de jeu, scenes fabriquees](images/prototype-rust-ecran-527.png)

Strobe tenu, puis moteur arrete :

![Strobe tenu](images/prototype-rust-strobe-527.png)
![Moteur arrete](images/prototype-rust-arret-527.png)

## Ancien et nouveau

Poste de dev, 28/12/2026, projection en fenetre 1280 x 720, bibliotheque de 120 scenes fabriquees, meme scene Coral pour les images. Application : set de 40 scenes, son synthetique. Prototype : les
120 scenes affichees, sans son. Session Windows verrouillee : ni l'un ni l'autre n'attend l'ecran, seul leur limiteur (147 images/s) les retient.

| | Application, RX 5500M | Prototype, RX 5500M | Application, integree | Prototype, integree |
|---|---|---|---|---|
| Interface utilisable, projection fermee | non mesure | **1,0 s** (1,0 a 1,6) | 15 s (*) | **1,5 s** |
| Interface utilisable, projection ouverte des le depart | 24 s (*) | non mesure | 24 s (*) | non mesure |
| Images par seconde au repos | 118 | **147** | 109 | **147** |
| Image la plus longue au repos | 20,9 ms | **8,9 ms** | 21,7 ms | **9,0 ms** |
| ... pendant 60 s de gestes | 29,0 ms | **10,7 ms** | 28,3 ms | **12,2 ms** |
| Du clic a l'image, mediane / pire (**) | 37 / 496 ms | **17 / 52 ms** | 30 / 490 ms | **17 / 62 ms** |
| Interface occupee apres un clic, mediane / pire | 696 / 921 ms | non mesuree : l'image suit dans le delai ci-dessus | 879 / 1236 ms | idem |
| Memoire | 762 Mo | **397 Mo** (ecran 219, moteur 178) | 736 Mo | **389 Mo** |
| Processeur au repos, en part d'un coeur | 167 % | **16 %** | 175 % | **16 %** |

(*) A prendre avec prudence : la documentation du projet donne 4,6 s pour l'application, mesurees dans d'autres conditions (session ouverte, autre bibliotheque). Ici, avec un set vide et sans projection,
il en faut deja 9. L'ordre de grandeur de l'ecart est sur, le chiffre exact ne l'est pas.
(**) Prototype : du vrai clic dans la page a l'annonce « affichee » du moteur. Application : de l'appel que fait le clic a la premiere image aux nouvelles couleurs. Les deux methodes different un peu.

**Ce que la comparaison ne dit pas.** L'application fait beaucoup plus de choses : analyse complete du son, automations, Mode VJ, centaines de reglages. Une partie de sa memoire et de son processeur
paie cela, et le prototype grossira. Son avantage de structure, lui, restera : deux programmes separes, donc aucun verrou commun entre l'interface et l'image.

**Avec et sans l'ecran de jeu** (la page web utilise aussi la carte graphique) : image mediane 6,8 ms dans les deux cas ; pire image 8,9 ms avec et 10,3 sans sur la RX, 9,0 et 8,6 sur l'integree. Pas de cout visible.

**Pannes provoquees** : ecran fige ou tue pendant un strobe tenu, la projection continue et le strobe s'arrete seul (0,7 s fige, 0,2 s tue) ; ecran relance en 0,6 a 0,7 s, il retrouve scene, masters
et projection ; moteur tue, l'ecran le dit et START ENGINE le relance.

## Les cinq criteres de #271

1. **Memes fonds, cout GPU egal ou inferieur : tenu, avec une reserve.** Ecart moyen d'au plus 0,0027 sur 255 pour Duo, Noise field, Coral et le halo. A programme egal, le cout est egal ou plus bas.
   Mais l'application emploie depuis #522 des variantes allegees que le prototype n'a pas : sur la puce integree, il coute jusqu'a 2,3 fois plus cher qu'elle. A reprendre en premier.
2. **Aucune image perdue pendant qu'on manipule l'interface : tenu.** Au pire 3,2 ms de plus qu'au repos en 60 s de gestes (25 permises).
3. **Du lancement a l'image projetee en moins de 3 s : tenu**, 0,64 s (#526). Exception : le tout premier lancement apres une mise a jour, 4,0 s une fois, le temps que le pilote compile les shaders.
4. **L'ecran de jeu plait** : a l'utilisateur.
5. **La suite est credible** : a l'utilisateur, avec l'estimation ci-dessous.

## Plus dur que prevu

- **Les outils de compilation.** L'installeur de Microsoft n'a pas abouti. Tout compile sans lui (variante `gnullvm` de Rust), mais Tauri ne prevoit pas ce cas : le `.exe` n'a pas son icone dans
  l'Explorateur, et deux contournements sont a surveiller a chaque mise a jour. Avec les outils de Microsoft, ils disparaissent.
- **Comparer honnetement.** Une bonne part du travail est l'export des valeurs et des images de reference de l'application. C'est aussi ce qui a donne des ecarts presque nuls : a garder pour la suite.
- **Le texte du logo** est encore dessine par Python : les textes sont exportes en images.

Plus facile que prevu : les shaders repris sans une retouche, et l'ecran web, dont la page fait environ 310 lignes.

## La suite, si on continue

Un lot = la taille d'un ticket du prototype. Repere : d'apres l'heure des commits, #537 et #538 ont pris 20 min et 1 h 10 a Claude, essais automatiques compris, sans compter les essais en vrai de l'utilisateur,
qui fixeront le rythme. Le nombre de lots est une estimation, pas une mesure.

| Ordre | Contenu | Lots |
|---|---|---|
| 1 | Variantes de shaders (#522), halo Oval, Tiling, Instant colonization, texte dessine sans Python | 2 |
| 2 | **Son complet** : kick, caisse claire, reseau de neurones, tempo, phases, strobe auto ; meme musique en entree, memes attaques en sortie | 4 |
| 3 | Effets : cellules, fonte acide, vague et remplissage du texte, noise, foudre, onze effets complementaires | 3 |
| 4 | Automations, horloge musicale, sources audio par couche | 2 |
| 5 | Sets, Mode VJ, transitions, memoires, Randomizer ; ecriture des scenes | 3 |
| 6 | Ecran de reglages complet | 5 |
| 7 | Fonds video, logo video, modes audio2wave (Live, Snap, Ridge, Sphere) | 3 |
| 8 | Telecommande, doodles, QR code, enregistrement, Spout, MIDI | 4 |
| 9 | Auto-sauvegarde, journal, garde-fous GPU, diagnostic, installeur, CI | 2 |
| | **Total** | **environ 28** |

**Le lot 2 passe tot expres** : c'est le seul qui peut faire echouer le projet. S'il n'egale pas l'application sur la meme musique, mieux vaut le savoir avant d'avoir refait l'interface.

Cout cache : tant que les deux versions vivent, chaque nouveaute de l'application est a refaire dans l'autre. Geler les nouveautes de l'application pendant la reecriture raccourcirait nettement la suite.

## Avis

Continuer est defendable : le prototype regle ce que l'application ne peut pas regler sans changer de structure, et rien de bloquant n'est apparu. Deux conditions : commencer par les lots 1 et 2, et refaire
un point apres le lot 2, avant tout le reste. S'arreter l'est aussi si l'application actuelle suffit en soiree : elle tient plus de 100 images/s ici, et une partie de sa lenteur se corrige sans reecriture.

## Non verifie

Videoprojecteur, plein ecran sur un deuxieme ecran, vraie musique, soiree longue, autre PC, session Windows ouverte pour les mesures de ce rapport, telephone et platines (hors prototype).
Refaire les mesures : `python tools/essai_ecran.py --sans-synchro` (prototype). Le pilote de mesure de l'application etait temporaire et n'est pas dans le depot.
