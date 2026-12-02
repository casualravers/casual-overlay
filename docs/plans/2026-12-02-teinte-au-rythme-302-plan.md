# Teinte au rythme (#302) : plan

Spec : docs/plans/2026-12-02-teinte-au-rythme-302-design.md

1. Fonction pure `core/hue_beat.py` (`beat_index_of`, `offset`, `HueBeat`) : test d'abord (`check_hue_beat`, PURES + SUITE), puis le code.
2. Reglages (`core/params_schema.py` : `hue_beat_on / every / mode / step / a / b`, salle) et panique (`PANIC_RESET`).
3. Moteur : `AudioAnalyzer.grid_beat` (numero de temps continu de la grille, avec l'Avance) publie dans l'etat ; `Renderer` ajoute le decalage a `hue_deg` ; test de rendu.
4. Reglages VJ (`gui/gui_vj.py`, onglet Look) : case, rythme, mode, pas et teintes A / B grises selon le mode.
5. Telecommande : `hue_beat_on` dans `AUTO_KEYS`, commande `choice`, etat `hue_beat`, page (interrupteur + deux listes).
6. Documentation (`docs/fonctions/exploitation.md`, `core/CLAUDE.md`), suite complete, PR (Refs #302), CI verte, fusion, carte « A tester » + label `a-tester` + issue fermee.

Ecart a la spec : le numero de temps vient de `grid_beat` (continu, calcule dans l'analyse) et non de `state["beat_index"]` (qui ne change qu'aux kicks : un temps sans kick n'aurait pas change la teinte).
