# Plan : randomizer separe de ses reglages et bibliotheque filtrable (#265)

Spec : `2026-12-09-vj-randomizer-bibliotheque-265.md`. Execution en ligne, une seule PR.

## Taches

1. **Pur (TDD)** : `scenes.library_kinds`, `scenes.library_tree(..., kind, used, order)` ; tests dans `check_sets_pure` (favoris, dans / pas dans le set, type de fond, composition avec la recherche, tri Recentes / Type, filtre et tri inconnus).
2. **Bibliotheque GUI** (`gui/gui_panel.py`) : menus Filtre et Tri de largeur fixe, choix dans `s.lib_kind` / `s.lib_order` (entrent dans `library_signature`), vignettes a la demande (`load_visible`, appelee au remplissage et au defilement). Test `x_library_view`.
3. **Randomizer GUI** : `random_kit` (aides communes), `build_random_settings` (fenetre), `build_random_strip` (ligne de soiree), `open_random_settings` / `refresh_random_settings` / `close_random_settings`, `panel_signature` reduite aux verrous. Tests `gui_random_steps` : le panneau n'a que la ligne de soiree, la fenetre contient banques / categories / modes, une seule fenetre, fermee en fin de test (sinon le test des info-bulles la voit).
4. **Mesure et doc** : `check_fluidite_vj` avant / apres (bascule de l'ordre) ; fiche `docs/fonctions/scenes-vj.md`.
5. **Verification** : `--pur`, `--seulement check_gui`, suite complete en arriere-plan ; echecs deja presents sur `main` notes (`scene: capture sans l'entree audio`, `selecteur Source`).
