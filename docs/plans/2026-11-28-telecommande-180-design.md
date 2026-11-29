# Telecommande : coherence avec la GUI, ecran Live a une main, DA tekno / platines Pioneer (#180)

## Intention
La telecommande (`gui/remote/`, `core/remote_auth.py`, `core/remote_state.py`, `engine/remote.py`, `gui/gui_remote.py`) a ete faite avant la refonte de la GUI :
elle n'expose pas ce que l'utilisateur joue en live et son interface est « simpliste ». Usage vise (decision de l'utilisateur) : **live, debout, a une main** ;
besoin : acceder vite a quelques parametres pour faire du VJing (introduire des effets sur la fin d'un 8, lancer un drop au bon moment). Pas besoin de revoir la
projection sur le telephone.

## Decisions (utilisateur)
- **Montee et Drop : deux boutons separes** (comme dans la GUI) au lieu du bouton unique « un appui = montee, le suivant = drop ».
- **Vocabulaire technique en anglais** partout dans la page : Build, Drop, Strobe, Wobble, Ripple, Glitch, Chroma, Halo, Lightning, Hue, Kick, React, FX, Bar, Phase,
  Scenes, Memory, Setup.
- **DA tekno** (noir, angles coupes, police mono, aucun arrondi, aucun halo, pas de look « IA ») **aux couleurs des platines Pioneer** : fond carbone, **orange**
  (CUE / afficheur : Build, BPM, quantize), **rouge** (Drop), **bleu** (FX ON : pads actifs, mesure ecoulee, onglet courant), **vert** (PLAY : connexion). Maquette validee
  dans le chat (ecran Live).
- **Pads d'effets** : ils pilotent **le fond** (cible `BG` par defaut) ; un selecteur `BG / LOGO / BOTH` choisit la couche.
- **Quantize « sur le 1 »** : un effet arme part sur le prochain 1 de la grille (Temps 1) ; sans grille calee, il part tout de suite et la page le dit.
- **Drop** : au prochain 1 par defaut, ou tout de suite (reglage).
- Onglets Scenes et Memory **gardes** ; nouvel onglet **Setup** (reglages secondaires).
- Reglages ajoutes : **Hue** (deja la, remonte sur l'ecran Live) et **Kick** (sensibilite). Pas de Panique ni de Tap tempo (decision anterieure inchangee). Un seul telephone.
- **Apercu de l'ecran retire** (inutile pour l'usage live) : plus de capture, de route `/api/preview`, de vignettes liees a l'apercu a garder si elles servent encore aux scenes (a verifier).

## Partie 1 : retablir la coherence avec la GUI
Ecarts releves (a corriger avant d'ajouter) :
- masters : la liste blanche `MASTER_KEYS` (6 cles) n'a pas `sensitivity` ; ajouter `sensitivity` (0,25 a 4) et, dans Setup, `strobe_dark`, `build_time`, `drop_amount`
  (memes plages que la GUI, lues dans `core/params_schema.py`, jamais copiees) ;
- le choix Strobe / Foudre (`strobe_kind`) et ses reglages (Portee, Intensite) : dans Setup ;
- vocabulaire et ordre des onglets alignes sur la GUI (Masters / Live / Son / Look / Rappel / Affichage / Rec) pour ce qui existe cote telephone ;
- voyants (phase, sources, mesures) : un element par ligne comme dans l'onglet Son de la GUI (`explain.lines_of`) ;
- memoires : 10 emplacements avec le nom (deja le cas cote GUI), et le nom aussi sur l'onglet Memory ;
- l'etat (`build_state`, version `v`) porte les nouveaux champs ; la page ignore ce qu'elle ne connait pas (compatibilite entre versions).

## Partie 2 : ecran Live
Ecran principal, de haut en bas : bandeau **BPM / PHASE / BAR n / 8** ; rangee de 8 blocs (mesures ecoulees) ; **BUILD** (duree et % de remplissage) et **DROP**
(« ON NEXT 1 » ou « NOW ») ; **STROBE** (maintenu) ; selecteur de cible `BG / LOGO / BOTH` + **QUANTIZE ON 1** ; six pads **WOBBLE, RIPPLE, GLITCH, CHROMA, HALO,
LIGHTNING** ; quatre curseurs **HUE, KICK, REACT, FX** ; barre d'onglets `LIVE / SCENES / MEMORY / SETUP`.
- Pads = bascules (un appui = marche, un autre = arret) ; WOBBLE / RIPPLE / CHROMA / GLITCH agissent sur `fx_on` (fond) ou `fxl_*` (logo) selon la cible, HALO sur
  `holo_on`, LIGHTNING bascule `strobe_kind`. Le voyant du pad suit l'etat reel (relu dans l'etat publie, jamais suppose).
- Quantize : la commande `fx` porte `at: "next_one" | "now"` ; le serveur ne decide pas : le pont (fil Tk) arme l'effet et le declenche quand la grille signale un 1
  (`BarTimer` / Temps 1). Une demande en attente s'affiche « ARMED » et s'annule par un second appui.
- Curseurs : « soft takeover » (le curseur ne saute pas : il suit la valeur du PC jusqu'a ce que le doigt la rejoigne), meme regle de debit que les masters actuels.
- Gros boutons, zones tactiles >= 48 px, actions critiques en bas, retour haptique (vibration courte), ecran garde allume (deja fait).

## Hors perimetre
Panique / Tap tempo ; plusieurs telephones ; Look, Halo detaille et routage audio sur le telephone ; edition des scenes ; theme clair.

## Verifications
Pures : `remote_auth` (nouvelles commandes `fx`, `master` avec `sensitivity`, bornes, liste blanche, rejet des cles inconnues) ; `remote_state` (nouveaux champs, `v`,
stabilite du JSON) ; page (`check_remote_page` : onglets, ids, textes en anglais, poids < 150 Ko, aucun style en ligne ni script externe) ; quantize (logique d'armement
sur une grille simulee : part au 1, pas avant, annulation, sans grille = immediat). GUI / serveur reel (`x_remote_bridge`) : requetes HTTP pour Build, Drop, un pad, un
curseur, Verrou refuse tout de suite. **Non verifie** (materiel) : le ressenti en vrai sur le telephone, la lisibilite dans le noir, la latence du Wi-Fi de la salle, la
justesse du quantize avec la vraie musique.
