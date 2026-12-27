# core/ : Python pur (stdlib seulement)

Regle : aucun import du moteur, de la GUI, de Tk, numpy, GL, PIL ni audio2wave (`check_core_purity`). Avant de modifier un module, lis sa fiche :

- `filememory.py` (scenes, memoires et presets gardes en memoire, #264), `macros.py` (macros d'ambiance, #86), `params_schema.py`, `scenes.py`, `randomizer.py`, `safety.py`, `uistats.py`, `symetrie.py` (symetries vivantes, #267) : [docs/fonctions/scenes-vj.md](../docs/fonctions/scenes-vj.md)
- `brain.py` (journal du visualizer du cerveau, issue #192) : [docs/fonctions/cerveau.md](../docs/fonctions/cerveau.md)
- `inputquality.py` (cable, salle ou telephone, #496), `onset.py`, `rhythm.py`, `tempo.py`, `phase.py`, `audio_layers.py`, `explain.py`, `routing.py` (routage audio par effet, #198) : [docs/fonctions/audio.md](../docs/fonctions/audio.md)
- `pulse.py`, `latency.py` : [docs/fonctions/synchro.md](../docs/fonctions/synchro.md)
- `strobe_auto.py`, `foudre.py`, `foudre_styles.py`, `foudre_breath.py`, `fractal.py` (styles de la foudre, #399), `controls.py` (strobe, montee) : [docs/fonctions/strobe-foudre.md](../docs/fonctions/strobe-foudre.md)
- `controls.py` (panique, tap tempo), `hue_beat.py` (teinte au rythme, #302), `sessionlog.py`, `autosave.py`, `palette.py` : [docs/fonctions/exploitation.md](../docs/fonctions/exploitation.md)
- `bgscale.py` (resolution du fond genere, #523), `shader_variants.py` (shaders sans les effets coupes, #522), `gpu_level.py` (budget GPU visible : niveaux vert / orange / rouge, #318), `gpu_load.py` (images manquees a cause du GPU, cout reel d'une scene, #530), `gpu_card.py` (carte dediee ou integree au lancement, #528) : [docs/fonctions/projection.md](../docs/fonctions/projection.md)
- `reaction.py`, `plant.py` (plantage d'un motif forme dans les zones qui s'ouvrent, #321), `playback.py`, `sto_fields.py` (champs du stochastique, #229), `stotex.py` (texture de la tache du stochastique, #220) : [docs/fonctions/fond.md](../docs/fonctions/fond.md)
- `noise_drive.py` (Noise A et B, #518), `textcycle.py`, `textfx.py` (vague de lettres et remplissage du texte, #199), `holo.py` (halo holographique : champ de distance au contour, #240), `schedule.py`, `automation.py`, `barclock.py` (automations en mesures, #266), `curvelib.py` (bibliotheque de formes de courbe, #349), `automod.py` (modulation audio et evenements des automations, #349) : [docs/fonctions/logo.md](../docs/fonctions/logo.md)
- `fuzz.py` (tirage reproductible de jeux de reglages depuis la table, #195) : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `params.py` (presets overlay / fond, `PresetBook`, `menu_layout`), `response.py` (reponse en puissance d'un curseur, #260) : [docs/fonctions/gui.md](../docs/fonctions/gui.md)
- `doodles.py`, `qrcode.py`, `recording.py`, `remote_auth.py`, `remote_fx.py` (pads d'effets et lancement sur le 1 de la telecommande, #180), `remote_state.py`, `setpack.py`, `spout.py` (sortie Spout, #316) : [docs/fonctions/medias-externes.md](../docs/fonctions/medias-externes.md)
- `faderscale.py` (maths des curseurs fader : pas, bornes, decimales, molette, #403) : [docs/fonctions/gui.md](../docs/fonctions/gui.md)
- `labels.py` (noms affiches de l'interface en anglais, table unique, #269) : [docs/fonctions/gui.md](../docs/fonctions/gui.md)
