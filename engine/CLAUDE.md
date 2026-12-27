# engine/ : moteur sans GUI

Avant de modifier un module, lis sa fiche :

- `projection.py`, `window.py`, `app.py`, `render.py` (PerfGuard) : [docs/fonctions/projection.md](../docs/fonctions/projection.md)
- `render.py` (logo, halo, fonte, cellules, texte), `textfill.py` (remplissage des lettres, #199) : [docs/fonctions/logo.md](../docs/fonctions/logo.md) ; (strobe, foudre) : [docs/fonctions/strobe-foudre.md](../docs/fonctions/strobe-foudre.md)
- `analysis_process.py` (capture et analyse dans un processus a part, #497) : [docs/fonctions/audio.md](../docs/fonctions/audio.md)
- `audio.py`, `spectral.py` (analyse multi-resolution, #494), `drums.py` et `drum_weights.py` (kick, snare, hat, #96 et #495 ; poids ecrits par `tools/regler_detecteurs.py`) : [docs/fonctions/audio.md](../docs/fonctions/audio.md) et [docs/fonctions/synchro.md](../docs/fonctions/synchro.md)
- `video.py`, `reaction.py` : [docs/fonctions/fond.md](../docs/fonctions/fond.md) ; `video.py` (ProducerManager) : [docs/fonctions/gui.md](../docs/fonctions/gui.md)
- `live_mode.py`, `live_link.py` (fond Live en GL, #501) : [docs/fonctions/fond.md](../docs/fonctions/fond.md)
- `native_modes.py`, `sphere_mode.py` : [docs/fonctions/gui.md](../docs/fonctions/gui.md)
- `variants.py` (shaders sans les effets coupes, compiles hors de l'image, #522) : [docs/fonctions/projection.md](../docs/fonctions/projection.md)
- `preview.py` : [docs/fonctions/scenes-vj.md](../docs/fonctions/scenes-vj.md)
- `doodle_feed.py`, `recorder.py`, `remote.py`, `spout.py` (sortie Spout, #316) : [docs/fonctions/medias-externes.md](../docs/fonctions/medias-externes.md)
- `discret.py` (mode discret des verifications : fenetres transparentes, sans focus, priorite faible, #304) : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `diagnostics.py`, `deps.py` (dependances facultatives, `MISSING`), `programs.py` (programmes GLSL partages dans les tests, #272) : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `audio.py` (`_publish_brain`), `render.py` (`_brain_publish`, `brain_cause`), `session.py` (`Session.brain`) : publications du visualizer du cerveau (#192) : [docs/fonctions/cerveau.md](../docs/fonctions/cerveau.md)
- `session.py` (etat partage GL / GUI / fils : la regle des threads est dans la racine, section Architecture) : [docs/fonctions/projection.md](../docs/fonctions/projection.md)
