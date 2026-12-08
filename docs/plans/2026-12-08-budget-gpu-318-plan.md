# Budget GPU visible en live (#318) : plan d'implementation

> **Pour l'executant** : execution native (comme #316), tache par tache. Les etapes sont des cases a cocher.

**But** : afficher en permanence la charge GPU (vert / orange / rouge) dans la barre des scenes et dans le HUD de la projection.

**Architecture** : `core/gpu_level.py` (pur : niveau et libelle) ; la boucle GL (`engine/projection.py`) calcule le niveau a chaque mesure et le publie (`s.status["gpu_level"]`, attributs du `Renderer` pour le HUD) ; la barre des scenes (`gui/gui_bar.py` + `gui/gui_vj.py`) et `gl_shaders/post.frag` ne font que l'afficher.

**Pile** : Python 3.12, moderngl / GLSL, Tk.

**Spec** : [2026-12-08-budget-gpu-318-design.md](2026-12-08-budget-gpu-318-design.md)

## Contraintes globales (de la spec)

- Documentation, commentaires et messages en francais SANS accents.
- Seuils : vert sous 70 % du budget, orange de 70 a 90 %, rouge au-dela de 90 % ; le rouge suit `PerfGuard.active` (delai de 2 s deja en place), jamais avant l'alerte. Hysterese a la descente pour que la couleur ne clignote pas.
- Les boutons ne bougent pas : voyant a largeur fixe dans la barre des scenes.
- `core/` reste pur (stdlib seulement). Aucune action automatique, l'alerte rouge existante (`s.status["perf"]`, message avec conseil) ne change pas.
- Sans mesure (projection arretee, enregistrement en cours) : voyant gris `GPU --`, pas de barre HUD.
- Branche `budget-gpu-318` (deja creee, la spec y est) ; push / PR / merge seulement sur demande explicite.

## Review Focus (cas que la spec laisse ouverts)

1. Budget ou temps nul / negatif (pas encore de mesure) : pas de niveau, jamais de division par zero (Tache 1).
2. Valeur pile sur une frontiere (70 %, 90 %) et oscillation autour d'elle : la couleur ne clignote pas (Tache 1).
3. Un enregistrement demarre puis s'arrete : le voyant passe au gris puis revient, sans niveau obsolete (Tache 2).
4. Projection fermee : plus de niveau publie, le voyant redevient gris (Tache 2).
5. Libelle tres long (temps GPU a 3 chiffres) : le voyant garde sa largeur (Tache 3).

## Structure des fichiers

- Creer : `core/gpu_level.py`.
- Modifier : `engine/projection.py` (publication, nettoyage a la fermeture), `engine/render.py` (attributs et uniforms), `gl_shaders/post.frag` (barre HUD), `gui/gui_bar.py` (voyant), `gui/gui_vj.py` (rafraichissement), `tools/check_gl.py` (tests), `docs/fonctions/projection.md`, `docs/fonctions/gui.md`, `core/CLAUDE.md`, `CLAUDE.md` (index, une ligne).

---

### Tache 1 : niveau et libelle (pur)

**Fichiers** : creer `core/gpu_level.py` ; tests dans `tools/check_gl.py` (`check_gpu_level_pure`, dans `PURES` et `SUITE`).

**Interfaces** : produit `OK = "ok"`, `WARN = "warn"`, `OVER = "over"` ; `WARN_AT = 0.70`, `WARN_OFF = 0.65` ; `level(avg_ms: float, budget_ms: float, over: bool, prev: str | None = None) -> str | None` (`None` si `avg_ms <= 0` ou `budget_ms <= 0` ; `OVER` si `over` ; sinon `WARN` si ratio >= `WARN_AT`, ou si `prev` est `WARN`/`OVER` et ratio >= `WARN_OFF` ; sinon `OK`) ; `ratio(avg_ms, budget_ms) -> float` (0.0 si budget <= 0) ; `label(avg_ms, budget_ms) -> str` (ex. `"GPU 9 / 17 ms"`, arrondi a l'entier, `"GPU --"` si pas de mesure) ; `INDEX = {OK: 0, WARN: 1, OVER: 2}`.

- [ ] **Etape 1 : test qui echoue** `check_gpu_level_pure` : `level(0, 16.7, False) is None` ; `level(5, 0, False) is None` ; `level(5, 16.7, False) == OK` ; `level(11.69, 16.7, False) == WARN` (70 %) ; `level(11.0, 16.7, False) == OK` ; `level(11.0, 16.7, False, prev=WARN) == WARN` (hysterese : 66 %) ; `level(10.5, 16.7, False, prev=WARN) == OK` (63 %) ; `level(15.5, 16.7, True) == OVER` ; `level(15.5, 16.7, False) == WARN` (rouge seulement quand `over`) ; `level(12.0, 16.7, False, prev=OVER) == WARN` ; `ratio(8.35, 16.7) == 0.5` ; `ratio(5, 0) == 0.0` ; `label(9.2, 16.7) == "GPU 9 / 17 ms"` ; `label(0, 16.7) == "GPU --"`.
- [ ] **Etape 2 : la lancer** : `.venv\Scripts\python.exe tools/check_gl.py --pur --seulement gpu_level` ; attendu : echec (module absent).
- [ ] **Etape 3 : ecrire `core/gpu_level.py`** (stdlib seulement) avec les signatures ci-dessus.
- [ ] **Etape 4 : la relancer** ; attendu : tout passe.
- [ ] **Etape 5 : commit** (spec, plan et module) : `git commit -m "Budget GPU : niveaux vert / orange / rouge (#318)"` avec le trailer `Co-Authored-By` de l'attribution.

### Tache 2 : publication par la boucle GL et barre du HUD

**Fichiers** : modifier `engine/projection.py` (autour de `guard.update`, ligne ~636, et le bloc `finally`), `engine/render.py` (attributs `gpu_ratio: float = 0.0` et `gpu_level: str | None = None` du `Renderer`, uniforms dans la passe finale a cote de `u_hud`), `gl_shaders/post.frag` (bloc `u_hud`) ; tests dans `tools/check_gl.py`.

**Interfaces** : consomme `core.gpu_level.level / ratio / INDEX`. Produit `s.status["gpu_level"]` (`"ok"` / `"warn"` / `"over"`, absent sans mesure ou pendant un enregistrement) ; `Renderer.gpu_ratio`, `Renderer.gpu_level` ; uniforms `u_gpu_ratio` (float) et `u_gpu_level` (float : -1 sans mesure, 0 / 1 / 2).

- [ ] **Etape 1 : test qui echoue** `check_gpu_loop` (cablage lu dans le code source, comme `check_spout_loop`) : `engine/projection.py` importe `core.gpu_level`, appelle `level(` apres `guard.update`, publie `gpu_level` et le retire (`pop`) quand `recording.active` et dans le `finally` ; `post.frag` declare `u_gpu_ratio` et `u_gpu_level`. Et `check_gpu_hud` (rendu, meme montage que `check_spout_render`) : `Renderer` en mode HUD (`hud = True`), `gpu_level = "ok"` / `"warn"` / `"over"` avec `gpu_ratio = 0.5` : un pixel au milieu de la barre GPU (a droite des cinq barres de son, `x0 + 5 * (bw + gap)`) est dominant vert, orange, puis rouge ; avec `gpu_level = None` ce pixel garde la couleur du fond.
- [ ] **Etape 2 : les lancer** : `.venv\Scripts\python.exe tools/check_gl.py --seulement gpu_` ; attendu : echec.
- [ ] **Etape 3 : projection** : conserver `prev_level` entre deux mesures ; apres `guard.update(...)` : `lvl = core_gpu.level(guard.avg, guard.budget_ms, guard.active, prev_level)` (`None` si `recording.active`) ; `s.status["gpu_level"] = lvl` ou `pop` si `None` ; `renderer.gpu_ratio = core_gpu.ratio(...)` et `renderer.gpu_level = lvl`. Le `finally` retire `gpu_level` de `s.status` et remet `renderer.gpu_level = None`.
- [ ] **Etape 4 : rendu** : dans `Renderer`, poser `u_gpu_ratio` et `u_gpu_level` (`-1.0` si `gpu_level is None`, sinon `float(INDEX[...])`) a cote de `u_hud`.
- [ ] **Etape 5 : shader** : dans le bloc `u_hud` de `post.frag`, une sixieme barre (colonne d'indice 5, memes `bw`, `gap`, `hmax`), dessinee seulement si `u_gpu_level >= 0.0`, de hauteur `hmax * clamp(u_gpu_ratio, 0.0, 1.0)`, couleur vert `vec3(0.3, 0.9, 0.4)` / orange `vec3(1.0, 0.62, 0.1)` / rouge `vec3(1.0, 0.25, 0.2)` selon `u_gpu_level` (0 / 1 / 2).
- [ ] **Etape 6 : les relancer** ; attendu : passent. Puis `--seulement projection` et `--seulement hud` pour ne rien casser.
- [ ] **Etape 7 : commit**.

### Tache 3 : voyant de la barre des scenes

**Fichiers** : modifier `gui/gui_bar.py` (a cote de `vj_ui["kick"]`, ligne ~195), `gui/gui_vj.py` (un `gpu_tick`, a cote de `kick_tick`), `docs/fonctions/gui.md`, `docs/fonctions/projection.md`, `core/CLAUDE.md`, `CLAUDE.md` ; tests dans `tools/check_gl.py` (pas de GUI : dans la chaine `check_gui`, comme `gui_spout_steps`).

**Interfaces** : consomme `s.status["gpu_level"]`, `s.status["gpu_ms"]`, `s.status["gpu_budget_ms"]` et `core.gpu_level.label`. Produit `vj_ui["gpu"]` (`tk.Label`, `width=16`, `anchor="w"`, police du voyant de kick en plus petit).

- [ ] **Etape 1 : test qui echoue** `gui_gpu_steps` : voyant present dans la barre ; sans niveau son texte est `GPU --` en gris (`a2w.GUI_MUTED_FG`) ; avec `status["gpu_level"] = "ok"` / `"warn"` / `"over"` et `gpu_ms = 9.2`, `gpu_budget_ms = 16.7` : texte `GPU 9 / 17 ms`, couleur verte / orange / rouge (`ALERT_FG`) ; avec `gpu_ms = 123.4` le texte change mais `winfo_reqwidth()` du voyant reste identique (largeur fixe) ; retirer `gpu_level` le remet en gris.
- [ ] **Etape 2 : le lancer** : `.venv\Scripts\python.exe tools/check_gl.py --seulement gpu` ; attendu : echec.
- [ ] **Etape 3 : voyant** : dans `gui_bar.py`, `tk.Label` a largeur fixe packe a droite du voyant de kick, avec une bulle d'aide (`Tooltip`) qui explique les trois couleurs et les seuils (vert sous 70 %, orange avant 90 %, rouge au-dela) ; `vj_ui["gpu"]`.
- [ ] **Etape 4 : rafraichissement** : `gpu_tick` dans `gui_vj.py`, appele par `ui_every("gpu", 250, gpu_tick, first_ms=500)`, qui ne reconfigure le texte et la couleur que s'ils changent (comme `kick_tick`) et attrape `tk.TclError` comme lui.
- [ ] **Etape 5 : la relancer** ; attendu : passe. Puis `--seulement barre` pour la largeur constante de la barre (regle des boutons qui ne bougent pas).
- [ ] **Etape 6 : documentation** : section dans `docs/fonctions/projection.md` (a cote du garde-fou GPU : trois niveaux, seuils, ou c'est affiche), une ligne dans `docs/fonctions/gui.md` (voyant de la barre), `core/CLAUDE.md` (module `gpu_level.py`), une ligne dans l'index de `CLAUDE.md` si necessaire.
- [ ] **Etape 7 : commit**.

### Tache 4 : verification complete

- [ ] `.venv\Scripts\python.exe tools/check_gl.py --pur`, puis la suite complete en arriere-plan (~7 min, un seul `check_gl.py` a la fois) ; comparer les echecs a la base (les echecs locaux deja connus ne comptent pas).
- [ ] Dire explicitement ce qui n'est pas verifie : lisibilite des couleurs sur le videoprojecteur reel.
