# gui/ : fenetre de reglages Tk (modules plats)

Avant de modifier un module, lis sa fiche (la mise en page, le skin et l'integration d'audio2wave sont dans gui.md) :

- `gl_gui.py` (mise en page, presets, pont), `skin.py`, `theme.py`, `icons.py`, `gui_gates.py`, `gui_colors.py`, `py_modes.py`, `gui_fond.py`, `gui_effects.py`, `gui_noise.py`, `gui_logo.py`, `gui_presets.py`, `gui_curve.py` : [docs/fonctions/gui.md](../docs/fonctions/gui.md)
- `gl_gui.py` (scenes, VJ), `gui_bar.py`, `gui_panel.py`, `gui_vj.py`, `gui_random.py`, `gui_sets.py`, `gui_drop.py`, `gui_splash.py` : [docs/fonctions/scenes-vj.md](../docs/fonctions/scenes-vj.md)
- `gui_brain.py` (panneau du visualizer du cerveau, issue #192 : bascule VJ / brain, fenetre detachee, vues, budget) : [docs/fonctions/cerveau.md](../docs/fonctions/cerveau.md)
- `gui_vj.py` (onglet Live : strobe, foudre) : [docs/fonctions/strobe-foudre.md](../docs/fonctions/strobe-foudre.md)
- `gui_audio.py` (onglets Son et Affichage : entree audio, avance, analyse) : [docs/fonctions/synchro.md](../docs/fonctions/synchro.md)
- `gui_routing.py` (onglet Routage et pastilles de source, #198) : [docs/fonctions/gui.md](../docs/fonctions/gui.md) ; moteur : [docs/fonctions/audio.md](../docs/fonctions/audio.md)
- `gui_palette.py`, `gui_stage.py` : [docs/fonctions/exploitation.md](../docs/fonctions/exploitation.md)
- `gui_remote.py`, `remote/`, onglet Rec de `gui_vj.py` : [docs/fonctions/medias-externes.md](../docs/fonctions/medias-externes.md)
