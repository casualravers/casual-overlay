# Plantage d'un motif deja forme (#321) : plan d'implementation

**But :** `bg_rd_instant` plante un motif mur dans les cellules qui passent de eteintes a vivantes (masque d'expansion, Vide), sans changer l'image a 0.
**Architecture :** module pur `core/plant.py` (formes, cle de cache, franchissement, decalage, tranches) ; `engine/plant.py` calcule et met en cache un atlas de 5 tuiles muries ; `rd_zone.frag` garde `gone` (ping-pong) ; `rd_plant.frag` plante, une passe par image dans `ReactionDiffusion.step` ; reglage, curseur et ligne d'avancement.
**Spec :** `docs/plans/2026-12-09-rd-plantage-321.md` (a relire d'abord ; ce plan ne la repete pas).

## Contraintes globales

- Francais SANS accents (code, commentaires, messages, docs). Python 3.12, `.venv` du dossier principal (`<principal>\.venv\Scripts\python.exe tools/check_gl.py`). Un seul `check_gl.py` a la fois.
- `core/` : stdlib seulement. Une nouvelle verification : son nom dans `SUITE` (et `PURES` si pure) de `tools/check_gl.py`.
- Reglage a 0 = image strictement identique a avant (a l'octet pres) : aucune passe de plus, aucune texture lue en plus.
- Ne pas commiter sur `main` ; la branche est `rd-plantage-321` (worktree `..\casual-overlay-rd-plant`). Push / PR / merge seulement sur demande.

## Points a surveiller (Review Focus)

- Reglage 0 : deux rendus (avant / apres) identiques ; aucune allocation de l'atlas.
- Premiere image apres activation, redimensionnement de la grille, `reset`, symetrie changee, masque coupe puis remis : jamais de plantage fantome sur toute l'image.
- Plantage symetrique (miroir, quadrants, rotation) et avec `bg_rd_mix` > 0 (forme par cellule).
- Etat en demi-precision (`u_w` = 1, W = 1 - U) et en pleine precision.
- Cache absent, illisible, cle changee : recalcul sans plantage ; atlas pas pret : aucun effet.

## Tache 1 : le module pur `core/plant.py` et le reglage (TDD)

**Fichiers :** creer `core/plant.py` ; modifier `core/params_schema.py`, `core/safety.py`, `core/CLAUDE.md`, `tools/check_gl.py`.
**Produit :** `STOPS = (0.0, 0.5, 1.0, 1.5, 2.0)`, `TILE = 512`, `PLANT_THR = 0.5`, `PLANT_STEPS` (valeur provisoire 3000, fixee a la tache 2), `STEPS_PER_FRAME = 24`, `SEED_BLOCK = 24`, `SEED_RADIUS = 2`, `SEED = 11`, `VERSION = 1`, `DRIFT = (1.5, 1.1)` ; `stop_index(shape: float) -> int` (la forme `s` bornee a 0..2, `round(2 s)`) ; `stop_fk(i: int) -> tuple[float, float]` (`reaction.shape_feed_kill(STOPS[i])`) ; `plant_key() -> str` ; `crossed(prev_gone: float, gone: float, thr: float = PLANT_THR) -> bool` ; `plant_offset(t: float) -> tuple[int, int]` ; `plant_batch(done: int, total: int, slow: bool) -> int` ; `total_steps() -> int` ; `PLANT_COST_MS` (provisoire 0,3, mesure a la tache 3). `core.params_schema` : `bg_rd_instant` (0,0 ; 0,0 a 1,0 ; portee `bg`).

- [ ] **Tests d'abord** (fonction pure `check_plant_pure`, dans `SUITE` et `PURES`) : `stop_index` (0 -> 0, 1 -> 2, 1,24 -> 2, 1,26 -> 3, bornee hors 0..2) ; `stop_fk(2) == reaction.MAZE` ; `crossed(1.0, 0.2)` vrai, `crossed(0.2, 0.1)` faux, `crossed(1.0, 0.8)` faux, `crossed(0.3, 0.9)` faux, `crossed(0.5, 0.49)` vrai ; `plant_offset` : deux instants a 0,05 s different d'au plus 1 cellule par axe, et `plant_offset(0)` != `plant_offset(10)` ; `plant_key` change quand `VERSION` change (monkeypatch) ; `plant_batch` = 24, moitie si `slow`, 0 quand fini, jamais plus que le reste ; schema : defaut 0, bornes, portee `bg`, `coerce_params` borne ; `background_cost` ajoute `PLANT_COST_MS` seulement si `bg_rd_instant` > 0 (palette labyrinthe) ; le test existant des « 30 reglages du fond » passe a 31. Lancer : ils echouent (module absent).
- [ ] **Implementer** ce qui est decrit dans « Produit » ; `core/CLAUDE.md` : ligne `plant.py` -> `docs/fonctions/fond.md`. Relancer `--pur` : seul l'echec habituel de `main` (« scene: capture sans l'entree audio »).
- [ ] **Commit** « Plantage (#321) : module pur et reglage ».

## Tache 2 : l'atlas de tuiles muries `engine/plant.py`

**Fichiers :** creer `engine/plant.py` ; tests rendu dans `tools/check_gl.py` (`check_rd_plant_atlas`, groupe `labyrinthe`).
**Consomme :** `core.plant`. **Produit :** `PlantAtlas(ctx, vbo, shader_dir)` avec `ready`, `failed`, `progress` (0..1), `texture` (bande `TILE x (TILE * 5)`... cotes : 2560 x 512, RG32F ou RG16F, NEAREST, formes cote a cote), `load_cache() -> bool`, `advance(n: int)`, `release()`, `read() -> numpy (512, 2560, 2)` (tests) ; `atlas_cache_path()` (a cote de `gl_params.json`, `rd_plant_atlas.npz`, remplacable par les tests comme `tile_cache_path`).

- [ ] **Tests** : avec une tuile de test (`core.plant.TILE`, `PLANT_STEPS` reduits par monkeypatch) : atlas pas pret = `ready` faux et `texture` None ; apres `advance` par tranches (jamais plus de `STEPS_PER_FRAME` pas par appel) il est pret, `progress` atteint 1 ; chaque tuile a une couverture V > 0,2 entre 0,05 et 0,7 et la couverture differe d'une forme a l'autre ; cache ecrit forme par forme puis recharge sans calcul (`done == 0`, valeurs egales a 2e-3) ; cle changee, fichier illisible, mauvaise taille = ignores ; deux calculs donnent la meme bande (graine fixe).
- [ ] **Implementer** sur le modele de `engine/textfill.py` (`TextPattern`) : programme `rd_step.frag` (jamais de zone, ni germes, ni arrondi : `u_w` = 0, etat RG32F), un germe par bloc de 24 cellules, une forme apres l'autre, tranches, lecture a la fin de chaque forme, ecriture dans la bande et du cache.
- [ ] **Mesurer** la maturite : couverture V > 0,2 en fonction du nombre de pas pour chaque forme (formes lignes / taches) ; fixer `PLANT_STEPS` au point ou elle se stabilise (consigner dans la fiche) ; mesurer la duree totale et la memoire.
- [ ] **Commit** « Plantage (#321) : atlas de tuiles muries et cache ».

## Tache 3 : `gone`, passe de plantage et integration

**Fichiers :** modifier `gl_shaders/rd_zone.frag`, `engine/reaction.py`, `engine/render.py`, `engine/projection.py`, `core/safety.py` ; creer `gl_shaders/rd_plant.frag` ; tests rendu (`check_rd_plant`, groupe `labyrinthe`).
**Consomme :** `PlantAtlas`, `core.plant`. **Produit :** `ReactionDiffusion.step(..., plant=None)` ou `plant = PlantArgs(atlas_tex, amount, offset)` ; `Renderer.plant_progress` (0..1 ou None) publie dans `Session.status["rd_plant"]`.

- [ ] **`rd_zone.frag`** : 3e sortie `layout(location = 2) out vec4 f_gone = (gone, s * 0.5, fold(v_uv))`. **`engine/reaction.py`** : deux textures `gone` RGBA32F (ping-pong, NEAREST) et deux `zone_fbo` (attachements : `zone_tex`, `ds_tex`, `gone[i]`) ; indice qui alterne a chaque passe de carte ; compteur `_gone_frames` remis a 0 par `_alloc`, `reset`, et quand la passe de carte ne tourne pas ; liberer dans `_alloc`.
- [ ] **`rd_plant.frag`** (`#version 330`) : uniforms `u_state`, `u_gone`, `u_gone_prev`, `u_atlas`, `u_grid`, `u_offset` (ivec2), `u_amount`, `u_thr`, `u_w`, `u_tile`, `u_stops` ; sortie `vec4(etat, 0, 1)` ; si `gone_prev >= thr` et `gone < thr` : forme = `round(g.g * (u_stops - 1))`, cellule = `floor(g.ba * u_grid) + u_offset` (modulo `u_tile`, positif), `texelFetch(u_atlas, ivec2(cell.x + forme * u_tile, cell.y), 0).rg` ; en demi-precision `t.r = 1 - t.r` ; `etat = mix(etat, t, u_amount)`.
- [ ] **`ReactionDiffusion.step`** : si `plant` donne, que la passe de carte a tourne et que `_gone_frames >= 2` : une passe `rd_plant` sur l'etat courant (ping-pong normal des textures d'etat) avant les pas. Sinon rien (aucune lecture de plus a 0).
- [ ] **`Renderer._labyrinth`** : cree `self.plant_atlas` quand `bg_rd_instant` > 0 (premiere fois) ; `load_cache()` puis, s'il n'est pas pret, `advance(plant_batch(...))` (moitie si `PerfGuard.active`) ; passe `plant=` a `rd.step` seulement quand l'atlas est pret ; `plant_progress` ; `engine/projection.py` : `s.status["rd_plant"]` a cote de `s.status["rd"]`. `core/safety.py` : le cout (deja prevu a la tache 1) est mesure ici (1280 x 720 et 384 x 216) et ajuste.
- [ ] **Tests rendu** (tuile et pas reduits par monkeypatch, comme `check_text_fill`) : a `bg_rd_instant` 0, deux rendus identiques et `r.plant_atlas is None` ; a 1, masque `circles` qui derive : apres l'ouverture, la couverture V de la zone ouverte atteint au moins la moitie de celle du motif mur en 3 images, alors qu'a 0 elle reste sous un dixieme ; les cellules vivantes hors du front sont inchangees ; symetrie `mirror_lr` : image symetrique ; pas de plantage a la premiere image, apres `reset`, apres redimensionnement ; atlas pas pret : image identique a 0.
- [ ] **Commit** « Plantage (#321) : gone, passe de plantage, integration ».

## Tache 4 : curseur, ligne d'avancement, documentation

**Fichiers :** `gui/gui_fond.py`, `gui/gl_gui.py` (si besoin d'un acces a `Session.status`), `docs/fonctions/fond.md`, `tools/check_gl.py` (`check_gui`).

- [ ] **GUI** : curseur « Colonisation instantanee » (`bg_rd_instant`, 0 a 1, pas 0,05) dans le bloc labyrinthe pres de « Masque » ; ligne a largeur fixe sous lui (« Tuiles en preparation : 40 % » ou vide) mise a jour avec la synchro periodique existante a partir de `Session.status["rd_plant"]` ; info-bulle. Test `check_gui` : le curseur existe, ecrit le reglage, la ligne garde sa largeur quand le texte change.
- [ ] **Docs** : fiche `docs/fonctions/fond.md` (principe, constantes, mesures de la tache 2 et 3, pieges, limites : masque coupe = pas de plantage de tout l'ecran), une phrase dans la ligne « Fond » de `CLAUDE.md` si besoin (<= 300 lignes).
- [ ] **Commit** « Plantage (#321) : curseur, avancement, documentation ».

## Tache 5 : verification d'ensemble

- [ ] `check_gl.py --pur`, puis `--seulement plant`, `--seulement labyrinthe`, `--seulement check_gui`, `--seulement claude_md`, puis la suite complete en arriere-plan (~7 min) ; seuls les echecs de `main` / de mise en page instables sont acceptes, a nommer.
- [ ] Rapport : ce qui est verifie, ce qui ne l'est pas (impression a l'ecran, GPU de la salle), mesures (cout de la passe, duree et memoire de l'atlas). Pas de push ni de PR sans demande.
