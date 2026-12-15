# Automations des masters (#378)

## But

Pouvoir faire varier les masters tout seuls (une montee de l'overlay sur 16 mesures, un fond qui respire, une teinte qui tourne...) **sans alourdir l'onglet Masters** de l'espace de controle VJ.

## Decisions de David

- **UX : option A + le point de C.** L'onglet Masters ne change pas ; un seul bouton **« Auto... »** ouvre une fenetre a part, une ligne par master (case `~`, bouton de courbe, valeur en direct). Un **point** (●) devant le nom d'un master automatise dit, d'un coup d'oeil, que le curseur bouge tout seul.
- **Les cinq masters sans le tempo** : `react_master` (Reac), `overlay_master` (Overlay), `bg_master` (Background), `hue_master` (Hue), `fx_master` (Effets). Le **tempo reste manuel / tap / auto** : sa courbe changerait la vitesse de toutes les courbes (y compris la sienne) et se battrait avec « Tempo auto » et le tap tempo. `master` (intensite globale +/-) n'est pas dans l'onglet : hors perimetre.
- **Portee : la salle et les memoires de masters**, pas la scene. Un master qui monte sur 16 mesures ne repart pas a chaque scene du Mode VJ ; les courbes se rappellent avec les memoires de masters.

## Fenetre « Master automations »

- Ouverte par le bouton « Auto... » de l'onglet Masters (largeur fixe, place reservee dans la grille : rien ne se decale). Une seule fenetre (la deuxieme demande la remet devant), Echap la ferme, elle ne bloque rien.
- Une ligne par master : nom (en anglais, comme l'onglet), case `~`, bouton de courbe (la fenetre de courbe de #349 / #266, avec ses modes secondes / mesures, creneau, modulation audio), barre de valeur en direct.
- Les courbes sont **enregistrees des le demarrage** dans des cadres invisibles (comme les curseurs de l'onglet VJ de #377 : les onglets se construisent a la demande), la fenetre ne fait que piloter case et bouton.
- Le point (●) devant le nom du curseur suit la case `~` ; largeur du nom inchangee (« ● Background » tient dans les 12 colonnes).

## Reglages et enregistrement

- `AUTOMATION_SPECS` : cinq entrees, plage = celle du curseur (Reac 0 a 2, Overlay 0 a 1, Background 0 a 1, Hue 0 a 360, Effets 0 a 2), **coupees par defaut** (rien ne bouge). Elles sortent de `NON_AUTOMATABLE` (#377), sauf `tempo` et `master` qui y restent avec leur raison ; le garde-fou `check_automation_couverture` suit.
- Les courbes de masters sont sauvees comme les autres (`_automation` : `gl_params.json`, auto-sauvegarde) mais **ne sont ni capturees ni appliquees par les scenes et les presets d'overlay / de fond** (meme mecanisme que la separation fond / overlay de `params._split_automation`, avec `MASTER_AUTOMATION_KEYS`) : charger une scene garde les courbes de masters en cours. Elles sont **ajoutees aux memoires de masters** (`MasterBook`) : rappeler une memoire rappelle valeurs et courbes.

## Garde-fous

- **Panique (X)** : coupe la case `~` des cinq masters (la panique gagne ; les valeurs qu'elle remet restent).
- **`auto_master` (touche T)** : coupe toutes les automations, masters compris, comme aujourd'hui.
- Le point (●) et la fenetre disent ce qui bouge. Un master automatise vers 0 (Overlay, Background) cache l'image : c'est le choix de l'utilisateur, la panique le coupe.

## Approches ecartees

- `~` et courbe a cote de chaque curseur (B) : l'onglet s'elargit d'environ 58 px, ce que le ticket veut eviter.
- Voyant seul avec edition par clic droit (C) : edition cachee.
- Courbes de masters dans la scene : un changement de scene du VJ pourrait couper ou relancer une montee en pleine soiree.

## Tests prevus

- **Pur** : `MASTER_AUTOMATION_KEYS` = les cinq ; ils sont dans `AUTOMATION_SPECS`, coupes par defaut, plages dans celles des reglages ; `tempo` et `master` restent exclus ; la separation scene / salle (une scene ne capture ni n'applique les courbes de masters, la memoire de masters les garde) ; panique coupe les `~` des cinq.
- **Moteur** : un master automatise suit sa courbe (valeur mesuree a deux instants), la panique le coupe.
- **GUI** : le bouton « Auto... » (largeur fixe, onglet inchange), la fenetre (cinq lignes, une seule fenetre, Echap), le point suit la case, les courbes existent avant l'ouverture de l'onglet.

Non verifie : l'usage en soiree (quels masters s'automatisent vraiment, sur de vraies mesures).
