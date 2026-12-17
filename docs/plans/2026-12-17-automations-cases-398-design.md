# Automations des cases a cocher (#398) : spec

Statut : a valider dans le chat (pas de PR de spec separee ; la spec voyage avec le code).

## Ce que veut David
Pouvoir automatiser certaines **cases a cocher de rendu** : une case qui s'allume et s'eteint toute seule, en rythme, selon une automation creee par **clic droit**. Aujourd'hui seuls les curseurs ont une automation ; des cases comme « Letter wave » ou « Letter fill » ne bougent que sur un clic ou une scene.

## Decisions de David (formulaire du 2026-12-17)
1. **Quelles cases** : les cases de **rendu qui ne sont pas des effets**. Exemples cites : Letter wave, Letter fill. Les **cases des effets** (Wobble, Ripple, Chroma, Glitch, Logo et les onze effets de l'onglet Extra FX) ne sont **pas** automatisables : elles ont deja un curseur d'intensite propre (automatisable), une automation de la case serait redondante.
2. **Clic manuel sur une case pilotee** : le clic **coupe l'automation** (la case prend l'etat choisi, l'automation passe sur Off, sa courbe est gardee). Reprise : clic droit > Reprendre.
3. **Courbe -> 0/1** : le **meme editeur de courbe**, **seuil a 50 %** (au-dessus = coche), avec des **creneaux prets a l'emploi** (le mode « Gate » existant, #337/#428, sert de motif par defaut).

## Decisions de Claude (a relire)
- **Perimetre exact** (inventaire des cases du 2026-12-17) :
  - Automatisables : `text_ola_on` (Letter wave), `text_fill_on` (Letter fill), `text_fill_clear` (Lettres transparentes), `bg_sto_invert` (Invert, Noise field), `bg_rd_mask_invert` (Inverser, Coral), `bg_rd_bud` (Only against pattern, Coral), `bg_sto_tex_sync` (Sync wave to bar).
  - **Exclues, a confirmer** : Holo halo, Acid melt, Cells (`holo_on`, `melt_on`, `cell_on`) : ce sont des effets et leurs curseurs de profondeur (automatisables) les coupent a 0. Si tu les veux quand meme, c'est une ligne dans la table.
  - **Exclues, par securite ou nature** : strobe, materiel (Spout, enregistrement, QR, telecommande, doodles), planning, modes automatiques eux-memes (Tempo auto, Phases auto, Automations actives...), cases structurelles (« Same effects as background », « Reglages avances »).
  - Un test garde-fou impose « automatisable ou justifie non » pour chaque case de rendu de la table, comme pour les curseurs (#377).
- **Mecanique** : une entree de `AUTOMATION_SPECS` avec une marque « interrupteur » ; le moteur ecrit `1.0` si la valeur de la courbe est >= 0,5, sinon `0.0` (jamais de valeur intermediaire dans `params`). Rien d'autre ne change dans le moteur : tours en secondes ou en mesures, creneaux, enveloppes, panique, `auto_master`.
- **Entree par le clic droit** : menu « Creer une automation... » (ouvre l'editeur de courbe de #349 sur cette case, avec un creneau par defaut), puis « Modifier... », « Couper », « Reprendre », « Retirer ». Meme entree dans la palette Ctrl+K.
- **Indicateur (decision de David)** : une **bordure d'1 px qui clignote, a 1 px d'ecart de la case** (pas de point), a la couleur de la zone (bleu cote LIVE, violet cote OVERLAY), tant que l'automation est active ; l'info-bulle dit « pilotee par une automation ». Un seul minuteur par fenetre fait clignoter toutes les bordures ensemble (environ 2 Hz).
- **GUI** : `follow_automation` relit la valeur des cases pilotees comme celle des curseurs, la case suit l'etat sans declencher son propre clic.
- **Sauvegarde** : comme les curseurs, l'automation d'une case est sauvee dans `_automation` de la scene (et des presets qui la portent) ; une ancienne sauvegarde se charge sans erreur.
- **Pas de lutte** : pendant qu'une automation est active, la case n'est pas grisee ; un clic la coupe (decision 2), donc la main et l'automation ne se battent jamais.

## Hors perimetre
Automation des cases d'effets, des masters (#378 fait), du strobe, des modes automatiques ; nouvel editeur de creneaux par pas (ecarte : on garde l'editeur existant).

## Criteres d'acceptation
- Clic droit sur une case de la liste : creer, voir le point, modifier, couper, reprendre, retirer, en quelques gestes.
- La case s'allume et s'eteint seule au rythme de la courbe (seuil 50 %), en secondes ou en mesures ; un creneau « derniere mesure de chaque phrase de 4 » fonctionne.
- Un clic sur une case pilotee la coupe : aucune lutte, l'etat choisi est celui affiche.
- Scene : l'automation est sauvee et rechargee avec la scene ; une ancienne scene se charge sans erreur.
- Une case exclue n'offre pas le menu ; le test garde-fou liste chaque case de rendu comme automatisable ou justifiee non.

## Tests prevus
- `core` (pur) : l'interrupteur ecrit uniquement 0.0 ou 1.0 (seuil 50 %, valeurs juste sous et sur le seuil), cree / coupe / reprend, creneau en mesures, ancienne sauvegarde.
- GUI : menu clic droit (entrees selon l'etat), bordure clignotante, la case suit le moteur, un clic coupe l'automation, une case exclue n'a pas de menu.
- Garde-fou : table des cases de rendu = automatisable ou raison.

## Risques
- Une courbe rapide (< 1 s) fait clignoter un texte : prevenir dans l'info-bulle du creneau ; les cases de rendu ne sont pas du strobe (pas de limiteur), mais les effets de texte restent doux.
- Cases dont la valeur est lue par le moteur GL a chaque image : l'ecriture par le moteur est deja ce que font les curseurs, rien de plus.