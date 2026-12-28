# gl_shaders/ : shaders GLSL (rechargeables a chaud avec R)

Avant de modifier un shader, lis la fiche du theme touche :

- `scene.frag` : fond genere (`background_pattern`, `stochastic_pattern`, `labyrinth_pattern`) [docs/fonctions/fond.md](../docs/fonctions/fond.md) ; logo, fonte, cellules (`logo_at`) [docs/fonctions/logo.md](../docs/fonctions/logo.md)
- `post.frag` : effets par couche, halo, composition [docs/fonctions/logo.md](../docs/fonctions/logo.md) ; strobe, foudre [docs/fonctions/strobe-foudre.md](../docs/fonctions/strobe-foudre.md) ; transitions de scene [docs/fonctions/scenes-vj.md](../docs/fonctions/scenes-vj.md)
- `holo.frag`, `holo_jfa.frag` (halo : distance au contour par jump flooding, #240), `holo_legacy.frag` (type de halo Oval = halo d'origine, #291 ; les autres types sont dans `post.frag`, #353) : [docs/fonctions/logo.md](../docs/fonctions/logo.md)
- `rd_step.frag`, `rd_zone.frag` (labyrinthe), `rd_upscale.frag`, `rd_copy.frag`, `rd_smooth.frag` (agrandissement, recopie et lissage de sa grille, lus aussi par `prototype-rust/`), `sto_field.frag` (champ du stochastique precalcule, #229) : [docs/fonctions/fond.md](../docs/fonctions/fond.md)
- `foudre_veins.frag` (style Veins de la foudre, #399), `foudre.vert`, `foudre.frag` : [docs/fonctions/strobe-foudre.md](../docs/fonctions/strobe-foudre.md)
- `mode_*.vert` / `mode_*.frag` (Snap, Ridge, Sphere dessines en GL) : [docs/fonctions/gui.md](../docs/fonctions/gui.md)

**Nouvel effet dans `scene.frag` ou `post.frag`** : ajouter son interrupteur aux listes de `core/shader_variants.py`, sinon il coute au GPU meme coupe (#522, [docs/fonctions/projection.md](../docs/fonctions/projection.md)).
