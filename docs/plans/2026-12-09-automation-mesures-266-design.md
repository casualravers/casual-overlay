# Automations sur les mesures (#266) : conception

Issue : #266. Theme : vj / rythme / effets. Statut : spec a valider (Refs #266).

## Ce qu'on veut

Une automation (courbe d'un reglage de l'overlay ou du fond, `params["_automation"]`) se regle en **mesures** et non plus seulement en secondes :

- « 1 tour de courbe = N mesures », quel que soit le BPM, et le sommet revient sur le « 1 » de la musique ;
- un **creneau sur une fin de phrase** (« bas pendant la phrase, haut sur les M dernieres mesures ») en un geste, sans dessiner la courbe.

Decisions de l'utilisateur (brainstorming du 2026-12-09) :
1. Sans grille « Temps 1 » mais avec un BPM : la courbe suit le BPM, sans ancre (duree juste, sommet pas sur le temps) ; des que la grille existe, elle s'y cale sans saut.
2. L'assistant creneau est dans cette PR (simple).
3. Pas de remise a zero au changement de scene : en mode mesures la position vient de la musique. (Le mode secondes reste comme avant.)

## Hors perimetre

Courbes pilotees par le son (#198), sequenceur / grille de pas, export DJ, courbes des panneaux Live / Ridge / Sphere / Snap (elles sont a audio2wave : le mode mesures n'apparait que sur les courbes de `_automation`).

## Approche retenue

### 1. Horloge musicale lisse (`core/barclock.py`, Python pur, test d'abord)

`BarClock.step(now, bpm, grid_pos, period_s_fallback_rate)` -> position `B` en **temps** (continue, monotone par morceaux) :

- elle avance au rythme `bpm / 60` temps par seconde (integration : pas de saut quand le BPM bouge) ;
- sans BPM (silence, telephone) : elle continue a la **vitesse du dernier tour en secondes** de l'automation (`4 x N / period` temps par seconde), donc sans saut non plus ; le voyant dit « tempo perdu : secondes » ;
- avec une grille (`grid_pos` = position fractionnaire en temps depuis le « 1 ») : l'ecart `e = grid_pos - B`, ramene dans [-16, 16[ temps (la grille deplace son ancre de phrases de 32 temps, `BeatGrid.nudge`), est corrige **en douceur** (au plus 0,5 temps par seconde en plus ou en moins) quand |e| <= 1 temps ; au-dela (drop, appui sur le « 1 », reprise : la grille a ete re-ancree) on **cale franc** : la courbe repart avec la nouvelle phrase, ce qui est voulu.

Une horloge par processus (partagee par toutes les automations en mesures : meme `B`), pas une par automation.

### 2. Position dans la courbe

Par entree : `phase = ((B - decalage) / (4 x N)) mod 1` ; `N` en mesures (4 temps par mesure, comme `BeatGrid.BEATS_PER_BAR`). `decalage` en temps (0 a 4, pas 0,25) cale la courbe sur le temps.

Quand la grille est active, `B` est cale sur le « 1 » : N = 1, 2, 4, 8 (diviseurs de la phrase de 32 temps) tombent exactement sur le « 1 » de chaque cycle. Pour N = 16 ou 32, l'horloge est calee modulo 32 temps ; le debut du cycle est la phrase ou l'automation a ete activee (ou le dernier cale franc).

### 3. Donnees (compatibles)

Chaque entree de `_automation` gagne des champs **facultatifs** : `unit` (`"s"` par defaut, `"bars"`), `bars` (N, 0,25 a 32), `offset` (temps), `gate` (`null` ou `{"phrase": P, "last": M}`). Absents = secondes (anciennes scenes et reglages identiques). `merge_automation` les valide (valeur invalide = defaut). Les scenes les sauvent deja avec `_automation`.

`AutomationEngine.step(params, now, clock=None)` : `clock` = objet qui donne `B` et l'etat (grille / bpm / secondes) ; sans lui (tests, anciens appels) tout reste en secondes. L'ancien chemin n'est pas modifie pour `unit == "s"` : mesure par test que les valeurs sont identiques bit pour bit.

### 4. Creneau (assistant)

Un creneau n'est **pas** dessine dans les 12 points de la courbe (`AUTOMATION_POINTS` = 12 : un front de 1 mesure sur 16 ne tient pas, et l'interpolation lineaire en ferait une rampe). Il est calcule par le moteur : `gate = {"phrase": P, "last": M}` avec `P` = 4, 8 ou 16 mesures, `M` = 1, 2, 4 mesures ou « 1 temps » ; valeur = bas (0 %) pendant `P - M`, haut (100 %) sur les `M` dernieres, front franc (lissage 1/16 de temps contre le clic). L'assistant regle aussi `unit = "bars"`, `bars = P`, `offset = 0`. Dessiner ou changer la forme dans l'editeur efface le `gate`.

### 5. Interface (fenetre courbe, `gui/gui_curve.py`)

Sous « Vitesse » (visible seulement si la courbe est dans `_automation`) : bascule **Secondes | Mesures** ; en mesures : liste 1/2, 1, 2, 4, 8, 16, 32 + champ libre, « Decalage » (temps), puis une ligne « Creneau : phrase [4|8|16] mesures, les [1|2|4 mesures|1 temps] dernieres » + bouton « Appliquer ». Une ligne de **voyant** : « cale sur le 1 », « suit le BPM 128 (pas de grille) » ou « tempo perdu : secondes ». `CurveManager.capture` / `apply` portent les nouveaux champs.

### 6. Moteur

`projection.py` fournit au `AutomationEngine` l'horloge : `grid.pos(t_audio + lead)` (meme base de temps que `state["grid_beat"]`) et `rhythm.bpm`, publies dans `Session.status` pour le voyant (`auto_clock`). Pas de nouvel etat partage cote GUI.

## Risques / garde-fous

- BPM faux : la vitesse suit une estimation, lissee par l'integration ; un BPM absent ne fige jamais la courbe.
- Plancher de 0,3 s (`MIN_PERIOD_S`) : en mesures, un tour ne descend pas sous 0,3 s (1/4 de mesure a 200 BPM).
- Rien ne change pour `unit == "s"` : test d'identite des valeurs sur les courbes par defaut.

## Verifications

Pur (TDD) : `BarClock` (integration, absence de saut au changement de BPM, perte de BPM, calage doux puis franc, modulo 32), phase / creneau (fronts exacts), `merge_automation` (champs invalides, anciennes scenes), identite du mode secondes. GUI : bascule, champs sauvegardes dans la scene, voyant. Non verifie (materiel) : sommet exactement sur le « 1 » avec une vraie musique et un vrai changement de tempo.
