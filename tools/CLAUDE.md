# tools/ : verifications et outils

Avant de modifier un outil, lis sa fiche :

- `check_gl.py`, `build_portable.py` : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `mesure_latence.py`, `calibrer_avance.py`, `bench_kick.py`, `bench_audio.py` et `annoter_drums.py` (banc kick / snare / hat sur de la vraie musique, #493) : [docs/fonctions/synchro.md](../docs/fonctions/synchro.md)
- `regler_detecteurs.py` (poids des detecteurs kick / snare / hat, validation sur extraits non vus, #96 et #495) : [docs/fonctions/audio.md](../docs/fonctions/audio.md)
- `etude_reseau.py` (petit reseau snare / hat, #502 ; demande torch dans un environnement a part) : [docs/fonctions/audio.md](../docs/fonctions/audio.md)
- `mesure_cerveau.py` (cout du panneau du cerveau), `rejoue_cerveau.py` (stabilite de l'affichage sur de la vraie musique ou un journal) : [docs/fonctions/cerveau.md](../docs/fonctions/cerveau.md)
- `planche.py` (+ `planches/`), `fuzz_reglages.py` : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `rd_sweep.py`, `make_sto_icons.py` (vignettes de la liste « Champ » du stochastique, #229) : [docs/fonctions/fond.md](../docs/fonctions/fond.md)
- `make_halo_icons.py` (vignettes de la liste « Type » du halo holographique, #353) : [docs/fonctions/logo.md](../docs/fonctions/logo.md)
- `make_foudre_icons.py` (vignettes de la liste « Style » de la foudre, #399) : [docs/fonctions/strobe-foudre.md](../docs/fonctions/strobe-foudre.md)
- `export_prototype.py` (reglages, scenes fabriquees et images de reference pour `prototype-rust/`, #526) : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `essai_canal.py` (pilotage du prototype Rust par un client sans interface, #538) : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `essai_ecran.py` (ecran de jeu du prototype Rust pilote par de vrais clics, #527) : [docs/fonctions/outillage.md](../docs/fonctions/outillage.md)
- `make_logo_chargement.py` : [docs/fonctions/scenes-vj.md](../docs/fonctions/scenes-vj.md)
