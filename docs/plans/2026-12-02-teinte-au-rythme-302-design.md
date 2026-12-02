# Teinte au rythme (#302) : spec

Issue : #302. Decisions de l'utilisateur (formulaire) : fond et logo lies, rythmes chaque temps / 1/2 mesure / 1 mesure, modes pas fixe et aller-retour, source = grille Temps 1 / BPM, changement net, commandes = interrupteur + rythme + mode.

## Comportement

La teinte de TOUTE l'image (fond et logo : c'est le role de `hue_master`, applique a la fin du rendu) saute d'un coup a chaque « top » du rythme choisi.

- **Rythme** (`hue_beat_every`) : 1 = chaque temps, 2 = 1/2 mesure (tous les 2 temps), 4 = 1 mesure. Le top tombe sur les temps de la mesure : un rythme de 2 change sur les temps 1 et 3, de 4 sur le 1.
- **Mode** (`hue_beat_mode`) :
  - `pas` : a chaque top la teinte avance d'un pas fixe (`hue_beat_step`, degres, defaut 60) : decalage = n x pas, modulo 360 ;
  - `aller_retour` : deux teintes (`hue_beat_a` defaut 0, `hue_beat_b` defaut 180, degres) qui s'alternent : decalage = a aux tops pairs, b aux tops impairs.
- Le decalage s'AJOUTE a la teinte existante (`hue_master`, cycle, spectre, montee) : rien d'autre ne change, les automations de `hue_master` continuent.
- **Interrupteur** (`hue_beat_on`) : eteint, le decalage vaut 0 (retour net a la teinte normale).
- **Sans tempo** (grille Temps 1 absente ou perdue) : aucun top, le decalage reste a sa derniere valeur (pas de saut a la perte du tempo) ; il reprend quand la grille revient.
- **Panique** : remet `hue_beat_on` a 0 avec les autres effets (comme `hue_cycle`).
- Pas de fondu (hors perimetre), pas de liste de teintes ni de tirage aleatoire, pas de 2 mesures, pas de source kick.

## Source du temps

La grille Temps 1 (`Rhythm.grid`). Le numero de temps est `state["grid_beat"]` (`floor(grid.pos(t_audio + avance) + 0,05)`, calcule a chaque pas d'analyse : change au passage du temps, avec ou sans kick ; None sans grille) ; `beat_index` de `Rhythm` ne change qu'aux kicks et ne convient donc pas. Le numero de top est `grid_beat // nombre de temps du rythme`. Le « 1 » est celui donne par l'operateur ou par le Temps 1 auto (meme referentiel que le strobe auto).

## Structure

- `core/hue_beat.py` (pur, TDD dans `check_gl.py`) : `beat_index_of(beat, every) -> int | None`, `offset(index, mode, step, a, b) -> float | None` (degres, 0..360) et `HueBeat.update(params, beat) -> float` (garde le dernier decalage ; 0 interrupteur coupe).
- `core/params_schema.py` : 6 reglages `room` (`hue_beat_on` 0/1, `hue_beat_every` enum `beat` / `half` / `bar`, `hue_beat_mode` enum `step` / `pingpong`, `hue_beat_step` 0..360, `hue_beat_a`, `hue_beat_b` 0..360) ; `core/controls.py` : `hue_beat_on` dans la liste de la panique.
- `engine/render.py` : au calcul de `hue_deg` (ligne du `hue_master`), ajout du decalage.
- **Reglages VJ** (`gui/gui_vj.py`, onglet Look, a cote du cycle de teinte) : case « Teinte au rythme », boutons radio « Rythme » (temps / 1/2 mesure / mesure) et « Mode » (pas fixe / aller-retour), avec le pas et les teintes A / B, grises selon le mode.
- **Telecommande telephone** (`core/remote_auth.py`, `engine/remote.py`, page, `gui/gui_remote.py`) : l'interrupteur rejoint `AUTO_KEYS` ; rythme et mode par une petite commande de choix validee contre les enums du schema. L'etat reel est publie au telephone (le voyant suit l'ecran).
- Documentation : fiche `docs/fonctions/exploitation.md` (telecommande) et `docs/fonctions/logo.md`... a ranger a la mise en oeuvre selon le fichier touche ; ligne d'index inchangee.

## Verifications

Pures : sauts exacts au passage de temps (chaque temps, 1/2 mesure sur les temps 1 et 3, mesure), pas modulo 360, aller-retour pair/impair, grille absente = pas de top, interrupteur coupe = 0, reglages valides par le schema et la telecommande (valeurs hors enum refusees), panique. Rendu : teinte de l'image changee d'un coup sur un `beat_index` simule, inchangee entre deux tops. Non verifie sans materiel : le ressenti sur la vraie musique (cale sur les kicks) et le telephone.

## Questions deja tranchees
Fondu : non. Couches : liees (la teinte globale agit sur tout). Source : grille Temps 1.
