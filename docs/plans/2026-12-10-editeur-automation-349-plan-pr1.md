# Editeur d'automation par gestes (#349) : plan de la PR 1

> **Pour les agents :** sous-skill requis : `superpowers:executing-plans` (ou `subagent-driven-development`). Les etapes utilisent des cases `- [ ]`.

**Objectif :** refondre la fenetre de courbe (`gui/gui_curve.py`) autour de trois gestes (Free loop, Bars loop, Phrase hit), sans champ ignore, avec grille, nombre de points reglable, copier-coller, bibliotheque de formes et apercu en direct ; aucune capacite moteur nouvelle sauf la publication de la phase des courbes.

**Architecture :** helpers purs dans `core/` (`resample_points`, `gesture_of`, `curvelib`), testes d'abord (TDD) ; la fenetre lit le geste dans l'entree (jamais de champ `gesture` stocke) ; les panneaux d'audio2wave n'ont que Free loop (leur moteur ne sait rien d'autre) ; l'etat stocke garde ses champs actuels (`unit`, `bars`, `offset`, `gate`, `period`, `points`).

**Stack :** Python 3.12, Tk (gui/), tests dans `tools/check_gl.py`.

**Spec :** `docs/plans/2026-12-10-editeur-automation-349-design.md` (valide le 2026-12-10).

## Contraintes globales

- Documentation, commentaires, messages et libelles d'aide en francais **sans accents** ; **noms affiches en anglais technique** via `core/labels.py` (`label()` importe comme `ui_name` dans `gui/`).
- Jamais de commit sur `main` ; branche `automation-editeur-349` (la spec y est deja commitee). Push, PR et merge seulement sur demande explicite.
- `core/` reste pur (stdlib seulement, aucun import du moteur, de la GUI, de Tk) : `check_core_purity`.
- Une nouvelle verification : son nom dans `SUITE` (et `PURES` si pure), et, si elle est GUI, dans `GROUPES["gui"]` (`check_groupes`).
- Aucun champ existant ne change de sens ; une entree sans champ nouveau se comporte exactement comme avant. Le decalage (`offset`) n'est plus affiche ni modifie, mais reste lu et reecrit a l'identique.
- Les boutons ne bougent pas : la fenetre garde sa taille d'un geste a l'autre (cadres superposes dans une meme cellule).
- Verification : `.venv\Scripts\python.exe tools/check_gl.py --pur`, puis `--seulement curve` (et `automation`) pour la GUI, puis la suite complete en arriere-plan avant la PR. Un seul `check_gl.py` a la fois.

## Points a surveiller (revue)

- Une scene d'avant #266, une scene #266 avec `offset != 0` et une scene en creneau s'ouvrent sur le bon geste et rendent les memes valeurs qu'avant (test dedie, tache 1 et 4).
- `AutomationManager.apply` d'audio2wave **ignore** une courbe dont la longueur differe de celle de son etat (`len(points) == len(state["points"])`) : `CurveManager.apply` doit donc poser la longueur recue avant `super().apply`, sinon une courbe de 24 points est perdue au rechargement (tache 4.2). Les gestionnaires des panneaux gardent 12 points : la rangee Points / Grid ne s'y affiche pas.
- Changer de geste puis revenir ne perd ni `points`, ni la phrase / partie haute choisies.
- Fenetre ouverte pendant qu'une scene se charge : elle reprend le geste (`sync_unit` devient `sync_ui`).
- Ecriture de `curve_library.json` interrompue ou fichier corrompu : bibliotheque vide, jamais d'exception dans un callback Tk (le bouton paraitrait inerte).
- 128 points : le trace reste lisible (pas de poignee par point au-dela de 48, seule la poignee survolee).

---

### Tache 1 : helpers purs de geste et de points (`core/automation.py`)

**Fichiers :** modifier `core/automation.py` ; tests : `tools/check_gl.py` (nouvelle `check_curve_gestes_pure`, dans `SUITE` et `PURES`).

**Interfaces — produit :**
`POINTS_MIN = 2`, `POINTS_MAX = 128` ; `GESTURES = ("sec", "bars", "gate")` ;
`resample_points(points, n: int) -> list[float]` (courbe **bouclee** : la valeur a la phase `i/n` s'interpole entre les deux points voisins du cycle, le dernier rejoignant le premier ; `n` borne a `POINTS_MIN..POINTS_MAX` ; copie si `n == len(points)`) ;
`gesture_of(entry: dict) -> str` (`"gate"` si `entry.get("gate")`, sinon `"bars"` si `entry.get("unit") == "bars"`, sinon `"sec"`).

- [ ] **Etape 1 : ecrire `check_curve_gestes_pure`**, assertions : `gesture_of` sur `{}`, `{"unit": "s"}`, `{"unit": "bars", "bars": 4}`, `{"unit": "bars", "gate": {"phrase": 8, "last": 2.0}}`, `{"gate": None, "unit": "bars"}` (-> `"bars"`), entree d'avant #266 `{"points": [...], "period": 9.0}` (-> `"sec"`) ; `resample_points(p12, 24)[::2] == p12` exactement ; `resample_points(resample_points(p12, 24), 12) == p12` ; une courbe constante reste constante ; toutes les valeurs restent dans 0..1 ; `n` hors bornes est borne (`resample_points(p, 1)` rend 2 points, `resample_points(p, 500)` en rend 128) ; `merge_automation` accepte 24 points (liste conservee, bornes 0..1 appliquees), 128 points, refuse 1 point et 129 points (retombe sur la courbe par defaut), refuse une liste contenant un non-nombre ; une entree a 12 points d'avant la marque `v` est toujours convertie par `legacy_to_full` (non-regression).
- [ ] **Etape 2 : lancer** `.venv\Scripts\python.exe tools/check_gl.py --pur --seulement curve_gestes` : echec (noms absents). Attendu : FAIL / ImportError sur `resample_points`.
- [ ] **Etape 3 : implementer** dans `core/automation.py` : constantes, `resample_points`, `gesture_of` ; dans `merge_automation` remplacer `len(points) == AUTOMATION_POINTS` par `POINTS_MIN <= len(points) <= POINTS_MAX` (le reste inchange). Verifier par `grep AUTOMATION_POINTS` qu'aucun autre validateur ne force 12 (validation des scenes / presets dans `core/params.py`, `core/scenes.py`) ; en cas de validateur, le relacher de la meme facon et ajouter une assertion.
- [ ] **Etape 4 : relancer** la meme commande puis `--pur` entier : tout vert (hors echec local connu « capture sans l'entree audio »).
- [ ] **Etape 5 : commit** `Courbes : gestes et nombre de points variable (helpers purs) (Refs #349)`.

### Tache 2 : bibliotheque de formes (`core/curvelib.py`)

**Fichiers :** creer `core/curvelib.py` ; tests : `tools/check_gl.py` (`check_curvelib_pure`, `SUITE` + `PURES`) ; modifier `core/CLAUDE.md` (ligne vers `docs/fonctions/logo.md`, Automations).

**Interfaces — produit :**
`LIBRARY_PATH` (`~/.audio2wave/curve_library.json`, remplace par les tests dans CE module) ;
`normalize_name(name) -> str` (espaces fusionnes et rognes, 40 caracteres au plus, `""` si vide) ;
`clean_entry(entry) -> dict | None` (garde `points` 2..128 bornes 0..1, `unit` ("s" / "bars"), `bars` 0,25..32, `period` > 0, `gate` valide comme `_merge_bars` ; jette `enabled`, `offset`, `v` et tout le reste ; `None` si pas de points valides) ;
`factory() -> dict[str, dict]` (« Rise 8 bars », « Hit end of 8 », « Pulse per beat », « Slow drift », construites avec `curve_points` / gate, noms en anglais) ;
`load() -> dict[str, dict]` (fichier absent ou invalide -> `{}`), `save(name, entry) -> str | None` (rend le nom enregistre ; refuse un nom vide, un nom d'origine, une entree invalide), `delete(name) -> bool`, `all_shapes() -> dict[str, dict]` (origine puis utilisateur, l'utilisateur ne masque jamais une forme d'origine).

- [ ] **Etape 1 : tests d'abord** : `normalize_name("  a   b ")`, nom vide, nom trop long ; `clean_entry` retire `enabled` / `offset` / `v`, borne les points, rejette 1 point ; `save` puis `load` aller-retour (dans un dossier temporaire : `curvelib.LIBRARY_PATH` remplace) ; fichier absent, vide, JSON casse, JSON de mauvaise forme -> `{}` sans exception ; `save("Rise 8 bars", ...)` refuse (nom d'origine) ; `delete` d'un nom absent -> `False` ; `factory()` : chaque forme passe `clean_entry` inchangee et `gesture_of` rend le geste attendu (la forme de creneau rend `"gate"`).
- [ ] **Etape 2 : lancer** : echec (module absent).
- [ ] **Etape 3 : implementer** `core/curvelib.py` (stdlib : `json`, `pathlib`, `os`) ; ecriture atomique (fichier `.tmp` puis `os.replace`).
- [ ] **Etape 4 : lancer** `--pur` : vert ; `check_core_purity` doit accepter le module.
- [ ] **Etape 5 : commit** `Courbes : bibliotheque de formes (core/curvelib.py) (Refs #349)`.

### Tache 3 : libelles anglais de l'editeur (`core/labels.py`)

**Fichiers :** modifier `core/labels.py`.

**Interfaces — produit :** cles `curve.*` utilisables par `label("curve.x")` : `gesture` (Gesture), `g_sec` (Free loop), `g_bars` (Bars loop), `g_gate` (Phrase hit), `cycle` (Cycle), `loop` (Loop), `phrase` (Phrase), `hit_on` (Hit on), `shape` (Shape), `sine` (Sine), `triangle` (Triangle), `square` (Square), `saw` (Saw), `random` (Random), `invert` (Invert), `fill` (Fill 0-100), `grid` (Grid), `points` (Points), `copy` (Copy), `paste` (Paste), `library` (Library), `save_current` (Save current...), `delete` (Delete), `now` (Now), `active` (Active), `close` (Close).
Anciens noms (tuple de la table) : `Sinus`, `Carre`, `Dents de scie`, `Aleatoire`, `Inverser`, `Plein 0-100 %`, `Fermer`, `Actif`, `Vitesse` **seulement si** `check_labels_pure` reste vert (certains existent comme libelles ailleurs dans `gui/` ; sinon tuple vide pour ceux-la).

- [ ] **Etape 1 :** ajouter les lignes ; **Etape 2 :** `--pur --seulement labels` vert (cles uniques, anciens noms uniques) ; **Etape 3 : commit** `Courbes : libelles anglais de l'editeur (Refs #349, #269)`.

### Tache 4 : fenetre de courbe par gestes (`gui/gui_curve.py`)

**Fichiers :** modifier `gui/gui_curve.py` ; tests : creer `check_curve_gestes` dans `tools/check_gl.py` (SUITE + `GROUPES["gui"]`) et **reecrire** les blocs de `check_gui` qui visent l'ancienne fenetre : le bloc `curve_editor` (boutons `"Inverser"`, `"Plein 0-100 %"`, `"Fermer"`, `cw_.active`, libelle `"100 %"` / `"1,00"`) et le bloc `curve_mesures` (`unit_buttons`, `offset_scale`, `apply_gate`, `gate_phrase`, `gate_last`, `bars_text`, `_entry_bars`, `_clock_text`) ainsi que les lignes qui les verifient (chercher `curve_editor` et `curve_mesures` dans `check_gl.py`, vers les lignes 863-943 et 2027). `check_curve_modes` (panneaux) cherche `winfo_children()[0].winfo_children()` pour trouver le canevas : le garder vert.

**Harnais de test commun** (dans `check_curve_gestes`) : une racine Tk, `live = audio2wave_live` (importe comme dans `check_curve_modes`), `mgr = gui_curve.curve_manager_class(live)(root, live.Tooltip, "#111", "#888", "#4af")`, `holder = tk.Frame(root)`, `mgr.register(holder, "bg_rd_void", "Test", 0.0, 1.0)`, `win = mgr.open_editor("bg_rd_void")`. Nettoyage : annuler les `after` de la racine avant `destroy`.

**Interfaces — produit (`CurveWindow`) :**
`gesture() -> str` (via `gesture_of` sur l'etat) ; `set_gesture(name: str) -> None` ; `set_phrase(phrase: int) -> None` ; `set_hit(last: float) -> None` ; `set_loop(bars: float) -> None` ; `sync_ui() -> None` (remplace `sync_unit`, rafraichit tout apres un chargement de scene) ; widgets : `gesture_buttons: dict[str, tk.Button]`, `gesture_text: tk.Label`, `fields: dict[str, tk.Frame]` (`"sec"`, `"bars"`, `"gate"`), `phrase_buttons: dict[int, tk.Button]`, `hit_buttons: dict[float, tk.Button]`, `loop_buttons: dict[float, tk.Button]`.
Regles de `set_gesture` : `"sec"` -> `unit = "s"`, `gate = None` ; `"bars"` -> `unit = "bars"`, `gate = None`, `bars` inchange ; `"gate"` -> `gate = {"phrase", "last"}` pris dans `self.memo` (defaut 8 / 2.0), `unit = "bars"`, `bars = phrase`. `self.memo` retient la derniere phrase / partie haute posees. `points` et `offset` ne sont jamais touches. Sans `"unit"` dans l'etat (panneaux d'audio2wave) : pas de rangee GESTURE, seul le geste Free loop et son champ Cycle existent.
`set_hit(last)` : si `last >= phrase`, ramene a la plus grande partie haute valide inferieure a la phrase. `set_phrase(p)` : si la partie haute devient invalide, meme regle.

#### 4.1 Geste, champs, suppression du decalage et du bouton Appliquer

- [ ] **Etape 1 : ecrire les tests** de `check_curve_gestes` : a l'ouverture d'une entree `{"unit": "bars", "bars": 2, ...}` le geste est `"bars"` ; d'une entree en creneau `"gate"` ; d'une entree ancienne (secondes) `"sec"` ; le cadre visible est celui du geste (`fields[g].winfo_ismapped()` pour un seul `g`) ; `set_gesture("gate")` donne `capture()["bg_rd_void"]["gate"] == {"phrase": 8, "last": 2.0}` et `unit == "bars"` ; `set_phrase(16)` puis `set_hit(4.0)` ; `set_phrase(4)` ramene la partie haute a 2.0 ; revenir a `"bars"` retire `gate` de la capture, **garde `points` identiques**, puis `"gate"` rend la phrase 4 / partie haute 2.0 (memoire) ; un `offset = 1.5` charge par `apply` est reecrit `1.5` par `capture` apres un changement de geste ; aucun widget `Scale` du decalage ni bouton `"Apply"` (`not hasattr(win, "offset_scale")`, `"Apply" not in win.buttons`) ; en `"gate"` `on_drag` ne change pas `points` ; la fenetre garde `winfo_reqwidth()` / `winfo_reqheight()` identiques pour les trois gestes ; sur un gestionnaire de panneau (`check_curve_modes`) pas de `gesture_buttons`.
- [ ] **Etape 2 : lancer** `--sans-pur --seulement curve_gestes` : echec attendu (attributs absents).
- [ ] **Etape 3 : implementer** : remplacer `_build_unit` / `_build_bars` / `apply_gate` / `_clear_gate` / `_entry_bars` et le champ libre de mesures par la rangee GESTURE (trois boutons exclusifs, le geste actif en accent, `self.gesture_text` = phrase d'aide du geste : Free loop « tourne en N secondes, sans lien avec la musique », Bars loop « un tour = N mesures, cale sur le 1 de la grille », Phrase hit « bas pendant la phrase, haut sur sa fin ; la courbe dessinee n'est pas utilisee ») et trois cadres superposes dans une meme cellule (`fields`) : Cycle (curseur logarithmique existant), Loop (boutons 1/4 a 32 + la ligne d'etat de l'horloge conservee), Phrase + Hit on (boutons `4 bars`, `8 bars`, `16 bars` / `last beat`, `last bar`, `last 2 bars`, `last 4 bars`) ; `on_drag`, `set_points` et les boutons de forme ne font rien en `"gate"` (la rangee Shape est masquee) ; en `"gate"` le trace montre le creneau calcule (`core.barclock.gate_value`, zone haute coloree) au lieu de la courbe ; renommer les libelles par `ui_name(...)` (Free loop, Cycle, Loop, Phrase, Hit on, Shape, Sine, Triangle, Square, Saw, Random, Invert, Fill 0-100, Active, Close) ; `CurveManager.apply` appelle `window.sync_ui()` ; supprimer `GATE_LAST_LABELS`, `BARS_CHOICES` reste. Mettre a jour les tests de `check_gui` cites plus haut sur les nouveaux noms.
- [ ] **Etape 4 : relancer** `--sans-pur --seulement curve_gestes`, `--seulement check_gui`, `--seulement curve_modes` : verts (hors echec local connu « selecteur Source »).
- [ ] **Etape 5 : commit** `Courbes : fenetre par gestes, sans decalage ni bouton Appliquer (Refs #349)`.

#### 4.2 Grille, repères et nombre de points

**Interfaces — produit :** fonction module `grid_marks(gesture: str, bars: float, phrase: int, period: float) -> list[tuple[float, bool, str]]` (fraction 0..1 de la largeur, repere fort, etiquette : `bars` -> un repere par temps, fort a chaque mesure, etiquette `bar N` sur les mesures ; `gate` -> une mesure par repere, etiquette sur la phrase ; `sec` -> 4 reperes, etiquette en secondes) ; `CurveWindow.set_point_count(n: int) -> None` (re-echantillonne `state["points"]` par `resample_points`, redessine) ; `set_grid(mode: str)` avec `"beat"` / `"half"` / `"free"` (en Bars loop : points = `bars * 4` ou `bars * 8`, bornes 2..128 ; `"free"` = le nombre choisi dans la rangee Points 12 / 24 / 48).

- [ ] **Etape 1 : tests** : `grid_marks("bars", 4.0, 8, 4.0)` rend 17 reperes dont 5 forts ; `grid_marks("gate", ...)` rend `phrase + 1` ; `set_point_count(24)` : `len(points) == 24` et la capture les contient ; `set_grid("beat")` avec Loop 2 -> 8 points ; Loop 32 + `"half"` -> 128 (plafond) ; `capture()` puis `apply()` sur un second gestionnaire (24 points) **conserve les 24 points** (piege `AutomationManager.apply`) ; sur un gestionnaire de panneau la rangee Points / Grid n'existe pas ; `index_at` / `x_of` correctes avec 128 points ; `set_point_count` sur une courbe plate la laisse plate.
- [ ] **Etape 2 : lancer** : echec.
- [ ] **Etape 3 : implementer** : rangee `GRID` (3 boutons Snap) visible en Bars loop, rangee `POINTS` (12 / 24 / 48) visible en Free loop et en Bars loop en mode libre, uniquement si `"unit" in state` ; `redraw` dessine les reperes de `grid_marks` (trait fin pour un temps, fort pour une mesure, etiquette en bas) et, au-dela de 48 points, seule la poignee survolee ; `CurveManager.apply` pose `st["points"] = clean_points` (longueur 2..128) **avant** `super().apply(data)`, puis laisse la base poser `period` / `enabled` ; changer `Loop` en mode `beat` / `half` recalcule les points.
- [ ] **Etape 4 : relancer** les verifications ; **Etape 5 : commit** `Courbes : grille de temps, aimantation, nombre de points (Refs #349)`.

#### 4.3 Copier, coller, bibliotheque

**Interfaces — produit :** `CLIPBOARD: dict | None` (module) ; `entry_of_state(state: dict) -> dict` (via `curvelib.clean_entry`) ; `apply_entry(state: dict, entry: dict) -> None` (pose `points`, `unit`, `bars`, `period`, `gate` ; **ne touche ni `enabled` ni `offset`** ; sur un etat sans `"unit"` : `points` et `period` seulement, et un creneau est ignore) ; methodes `CurveWindow.copy()`, `paste()`, `library_apply(name)`, `library_save(name) -> str | None`, `library_delete(name) -> bool` (testables sans dialogue) ; le menu Library (`tk.Menubutton`) liste les formes d'origine, une barre, les formes de l'utilisateur, puis « Save current... » (petite fenetre de nom, Entree = enregistrer, Echap = annuler) et « Delete » (sous-menu + `live.confirm_dialog`).

- [ ] **Etape 1 : tests** : copier une courbe du reglage A, coller sur B (plages differentes) : memes `points`, `enabled` de B inchange, geste copie (un creneau copie vers un gestionnaire de panneau n'est pas colle) ; coller sans copie : rien ; `library_save("Ma montee")` ecrit dans un `LIBRARY_PATH` temporaire (remplace dans `core.curvelib`), `library_apply` le recharge, `library_delete` le retire, forme d'origine non supprimable ; `library_save("")` -> `None` sans exception ; fichier de bibliotheque corrompu : le menu s'ouvre avec les formes d'origine seulement.
- [ ] **Etape 2 : lancer** : echec ; **Etape 3 : implementer** ; **Etape 4 : relancer** ; **Etape 5 : commit** `Courbes : copier-coller et bibliotheque de formes (Refs #349)`.

#### 4.4 Apercu en direct : curseur de lecture et ligne Now

**Fichiers :** `core/automation.py` (`AutomationEngine.phase: dict[str, float]` rempli a chaque `step` pour chaque automation active : position 0..1 dans son cycle ; en creneau, la phase dans la phrase), `engine/projection.py` (publie `s.status["auto_phase"]` a cote de `auto_clock`, et `auto_clock` devient `(mode, bpm, b)`), `gui/gl_gui.py` (`automation.phase_reader`, sur le modele de `clock_reader`), `gui/gui_curve.py`.

- [ ] **Etape 1 : tests purs** (dans `check_curve_gestes_pure`) : apres `step` avec une horloge en mesures, `engine.phase["bg_hue"]` vaut la `cycle_phase` attendue ; en secondes la phase vaut `((now - start) / period) % 1` ; une automation coupee n'a pas de phase ; en creneau la phase est celle de la phrase. **Tests GUI** : `phase_reader` rend `{"bg_rd_void": 0.25}` -> le trace contient l'objet « curseur de lecture » (tag canvas `playhead`) a `x_of` correspondant (`phase * n / (n - 1)` de la largeur, borne a 1) ; sans `phase_reader` ou automation coupee : pas de curseur ; la ligne `Now` affiche la valeur lue par `value_reader` (virgule, memes decimales que `value_text`) ; `_clock_text` accepte les tuples a 2 ou 3 elements (le test existant passe 2 elements).
- [ ] **Etape 2 : lancer** : echec ; **Etape 3 : implementer** (`phase` d'abord dans le moteur, TDD pur ; ensuite publication et GUI) ; `CurveManager.phase_reader = None` par defaut, pose par `gl_gui` pour l'overlay et le fond ; les panneaux d'audio2wave n'ont pas de curseur (le moteur de la courbe est celui d'audio2wave, qui n'expose pas la phase) ; la fenetre garde son rafraichissement de 100 ms et ne redessine que si la phase ou la valeur change.
- [ ] **Etape 4 : relancer** `--pur`, `--seulement curve`, `--seulement automation`, `--seulement check_projection` si present ; **Etape 5 : commit** `Courbes : curseur de lecture et valeur en direct (Refs #349)`.

### Tache 5 : documentation et verification finale

**Fichiers :** `docs/fonctions/gui.md` (paragraphe « Fenetre courbe » : gestes, regles de `set_gesture`, grille, bibliotheque, piege `apply` / longueur de points), `docs/fonctions/logo.md` (Automations : `gesture_of`, `resample_points`, `AutomationEngine.phase`, points 2..128), `core/CLAUDE.md` (`curvelib.py`), `CLAUDE.md` racine inchange (pas de nouvelle fiche, il reste sous 300 lignes : `check_claude_md`).

- [ ] **Etape 1 :** mettre a jour les fiches ; **Etape 2 :** `--pur` ; `--seulement curve` ; `--seulement automation` ; groupe `gui` entier ; puis la suite complete en arriere-plan (~7 min), en notant les echecs deja connus (« selecteur Source », « capture sans l'entree audio », « audio coupe: image identique a la video » en local) ; **Etape 3 :** ouvrir l'editeur en vrai (`python audio2wave_gl.py --gui`) : les trois gestes, sans decalage ni bouton Appliquer, une scene existante en creneau et une scene en mesures s'ouvrent sur le bon geste ; dire ce qui n'est pas verifie (ressenti sur ecran du portable, projecteur) ; **Etape 4 : commit** `Courbes : documentation de l'editeur par gestes (Refs #349)`.
- [ ] **Etape 5 : revue finale** de toute la branche avec un relecteur frais (`superpowers:requesting-code-review`), corrections en une passe, puis attendre « pr et merge » (carte du board en « A tester », issue ouverte avec `a-tester`, `Refs #349`).

## Couverture de la spec

Gestes et regles de donnees : taches 1 et 4.1. Decalage retire de l'interface sans perte : 4.1. Points 2..128, re-echantillonnage, grille : 1 et 4.2. Bibliotheque, copier-coller : 2 et 4.3. Apercu : 4.4. Noms anglais : 3 et 4. Compatibilite : tests des taches 1, 4.1 et 4.2. Hors PR 1 (PR 2) : modulation audio, geste On event, crochet `value_hook` d'audio2wave.
