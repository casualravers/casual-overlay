# Fluidite de la partie VJ (#264) : conception

## Intention
En soiree, un clic de scene, la scene suivante du VJ ou la bascule de l'ordre (Full Randomizer <-> dans l'ordre) doivent repondre sans que
l'interface fige. Cible : moins de ~100 ms ressenties sur un set de 40 scenes ; plus aucun poste au-dessus de ~150 ms de pire cas sur ces trois gestes.

## Mesures (set de 40 scenes, panneau etendu ouvert, fenetre sans projection, GPU logiciel ; `check_fluidite_vj`)
| Geste | Avant (mediane) | Ou va le temps |
|---|---|---|
| Clic sur une scene | ~300 ms | ~280 ms dans `sync_widgets` : chaque ecriture d'une des ~420 variables relance TOUS les grisages (`Gates.refresh`, 33 fois, ~360 widgets chacun) |
| Scene suivante (VJ) | ~300 ms | meme cause (`apply_values` -> `sync_widgets`) |
| Bascule de l'ordre | ~2400 ms | `refresh_scene_bar` (1,5 s) detruit et reconstruit les 40 touches, puis `refresh_scene_panel` (1,2 s) detruit et reconstruit les 40 lignes (~1200 widgets : le `destroy` seul fait 1,3 s) |

Le reste (`refresh_scene_bar` et `refresh_scene_panel` sur le chemin rapide, `routage`, `vj_tick`) pese moins de 30 ms par geste.

## Approches
1. **Corriger poste par poste, sur mesure (retenue)** : regrouper les grisages, ne pas reconstruire ce qui n'a pas change, puis fixer un budget.
2. Alleger globalement (ne plus detruire les widgets, pool de lignes) : gros chantier, risque de regressions dans un panneau tres teste ; rejetee tant que les corrections ciblees suffisent.
3. Deplacer le travail sur un fil : Tk n'est pas thread-safe, rejetee.

## Lots (une seule PR : mesure + corrections + budget)
- **Lot 0 (fait) : mesure** `check_fluidite_vj` dans `tools/check_gl.py` : 40 scenes, trois gestes chronometres (appel + repaint), `FLUID_VERBOSE=1` pour le detail par poste, `FLUID_PROFILE=<geste>` pour un profil cProfile.
- **Lot 1 : grisages groupes** : `Gates` gagne un mode groupe (`with gates.batch():` : les rafraichissements demandes pendant le bloc sont fusionnes en un seul a la sortie) ; `sync_widgets` l'utilise. Effet attendu : clic / suivante de ~300 ms a moins de 50 ms. Aucun changement de comportement : l'etat grise final est le meme.
- **Lot 2 : bascule d'ordre sans reconstruction** :
  - la barre ne se reconstruit plus pour un changement de reglage du VJ (ordre, duree, mesures, drop) : ses variables de menu sont mises a jour en place (`bar_signature` ne contient plus les reglages VJ) ;
  - le panneau etendu : dans l'ordre <-> au hasard ne change que le libelle « ordre : ... » et le resume (mise a jour en place, comme `panel_update_in_place` le fait deja pour la duree) ; vers / depuis Full Randomizer, le corps change : les lignes des scenes sont **cachees et gardees** (pas detruites) tant que le Full Randomizer est actif, et re-affichees en revenant (seul le petit corps du Full Randomizer est construit / detruit). Effet attendu : de ~2400 ms a moins de 150 ms.
- **Lot 3 : budget** : dans `check_fluidite_vj`, des limites sur la mediane de chaque geste (marge large pour le GPU logiciel de la CI : environ 3 x la valeur corrigee), pour que ca ne regresse pas.

## Hors lot (a mesurer apres, avec la projection ouverte)
- Les gels de `vj_tick` (jusqu'a ~2 s) vus dans la suite : cause non trouvee dans la fenetre de test (plausible : construction initiale ou vignettes) ; a reprendre apres ce lot avec une trace sur le PC de la soiree.
- Habillage (`skin.apply`) des widgets deja habilles : ~25 ms par reconstruction, secondaire une fois les reconstructions evitees.

## Risques
- Les grisages groupes : ne changent que le nombre de recalculs ; le piege Tk du curseur rendu a une valeur perimee est deja couvert par `Gates._apply`, et l'instantane de `sync_widgets` est remis dans `params` apres le dernier recalcul.
- Lignes gardees cachees : toute action qui suppose les lignes detruites (reconstruction apres ajout / suppression / deplacement d'une scene) doit les detruire vraiment : la signature des lignes (noms, medias, ordre) decide ; sinon on les garde.

## Comment on saura que c'est bon
- `check_fluidite_vj` : clic < 100 ms, suivante < 100 ms, ordre < 150 ms (medianes, cote test, GPU logiciel), budgets verifies.
- Rien ne change a l'ecran : memes grisages, memes libelles, ligne active en jaune, position de l'ascenseur gardee.
- Non verifie : le ressenti reel avec la projection ouverte (a faire sur le PC de la soiree avec un vrai set).
