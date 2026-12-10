# Editeur d'automation : modulation audio, geste « On event », mineurs (#349) : plan de la PR 2

> **Pour les agents :** sous-skill requis : `superpowers:executing-plans` (ou `subagent-driven-development`). Les etapes utilisent des cases `- [ ]`.

**Objectif :** la PR 1 (fusionnee, #355) a refait l'editeur ; la PR 2 y ajoute la **modulation audio** (la courbe donne la forme, le son l'anime) et le geste **On event** (la courbe joue une fois quand un kick, un drop, une montee ou une caisse claire arrive), jusque dans les panneaux d'audio2wave (Live, Ridge, Sphere, Snap), et corrige les 7 mineurs de la revue de la PR 1.

**Architecture :** helpers purs dans `core/automod.py` (niveau d'une source, modulation, compteurs d'evenements, enveloppe) testes d'abord ; `AutomationEngine.step` recoit `levels` et `events` ; la boucle de rendu les calcule et les publie dans `s.status["auto_audio"]` ; les panneaux d'audio2wave (fil Tk) les lisent par un crochet de classe `AutomationManager.value_hook` ajoute a la copie interne, et leurs presets sauvegardent `mod` / `trigger` ; la fenetre de courbe gagne le geste On event et le bloc Audio mod.

**Spec :** `docs/plans/2026-12-10-editeur-automation-349-design.md` (sections « Modulation audio », « Panneaux d'audio2wave »). Portee des panneaux decidee le 2026-12-10 : **Live, Ridge, Sphere ET Snap**.

## Contraintes globales

- Francais sans accents (documentation, commentaires, messages, infobulles) ; **noms affiches en anglais technique** via `core/labels.py` (`label()` importe comme `ui_name`).
- Jamais de commit sur `main` ; branche `automation-moteur-349` (deja creee depuis `origin/main`). Push, PR et merge seulement sur demande explicite.
- `core/` pur (stdlib seulement, aucun import du moteur, de la GUI, de Tk) : `check_core_purity`.
- Une nouvelle verification : son nom dans `SUITE` (et `PURES` si pure), et `GROUPES["gui"]` si elle ouvre une fenetre (`check_groupes`).
- Une entree sans champ nouveau (`mod`, `trigger`) se comporte **exactement** comme avant : meme valeur, meme geste. Un geste que le moteur d'un panneau ne sait pas jouer n'est pas propose.
- audio2wave : toute modification de `sources/audio2wave/` se note dans `sources/audio2wave/VENDORED.md` (fichier, raison) et le test de contrat `check_contract.py` gagne une ligne (`check_audio2wave_interne` echoue sinon). Aucun import de casual-overlay depuis audio2wave : le crochet est injecte par `gui_curve.install`.
- La fenetre de courbe doit rester sous **700 px de haut** (portable 1366 x 768) : `CANVAS_H` passe de 260 a 200 (le test `check_gui` qui exige `>= 240` devient `>= 190`).
- Verification : `.venv\Scripts\python.exe tools/check_gl.py --pur`, puis `--sans-pur --seulement <motif>`, puis la suite complete en arriere-plan avant la PR. Un seul `check_gl.py` a la fois.

## Points a surveiller (revue)

- Une entree d'avant la PR 2 (dont creneau, decalage, 24 points) rend les memes valeurs ; `step` appele sans `levels` / `events` (tests, anciens appels) = comportement actuel bit pour bit.
- Un compteur d'evenement qui **recule** (reprise de la projection, nouvelle session) ne declenche jamais une enveloppe ; deux evenements dans la meme image n'en font qu'un seul depart.
- Phase en creneau (Phrase hit) : jamais modulee ; `depth = 0` ne change rien ; `v` reste dans 0..1 pour `add` et `mul` ; niveau hors 0..1 borne.
- Evenement `drop` : le compteur `drop_fx` des reglages (`params`) et non un champ audio ; `build` : front montant de `params["build"]` (0 -> > 0) ; kick / snare : une baisse de `since_beat` / `since_snare` entre deux images.
- Panneaux d'audio2wave : le crochet rend `None` (calcul d'origine) tant qu'une automation n'a ni `mod` ni `trigger` ; une entree sans ces champs RECHARGEE sur un panneau les remet a `None` (un preset ne laisse pas fuir la modulation du precedent) ; plantage du crochet = valeur d'origine, jamais une exception dans `tick` (elle arreterait toutes les automations du panneau).
- Fenetre : 4 gestes + bloc Audio mod ne changent pas la taille d'un geste a l'autre ; en Phrase hit le bloc dit qu'il n'est pas module ; l'enveloppe On event est **ouverte** (le dernier point ne rejoint pas le premier), le trace et le test d'index le disent.
- Mineurs : chacun a son test (tache 1).

---

### Tache 1 : les 7 mineurs de la revue de la PR 1

**Fichiers :** `core/automation.py`, `gui/gui_curve.py`, `engine/projection.py`, `tools/check_gl.py`.

- [ ] **Etape 1 : tests d'abord** (`check_curve_gestes_pure` et `check_curve_gestes`) :
  1. `merge_automation` d'une entree `{"gate": {"phrase": 8, "last": 2.0}}` **sans** `unit` rend `unit == "bars"` (le creneau est alors joue par le moteur : `step` avec une horloge donne la valeur du creneau) ; une entree sans creneau garde son unite ;
  2. `CurveManager.apply` avec `{"points": [1.5] * 12}` : `st["points"] == [1.0] * 12` apres l'apply (la base d'audio2wave ne borne pas) ;
  3. Bars loop 2 mesures -> Phrase hit -> Bars loop : le tour vaut 2 (`memo["bars"]`) ;
  4. glisser en cours (`win.last = (47, 0.5)`) puis `sync_ui` apres une scene de 12 points : `win.last is None` et `win.on_motion` / `win.on_drag` ne levent pas ;
  5. scene chargee fenetre ouverte pendant la grille « 1 per beat » : `win.grid_mode == "free"` et le bouton Grid affiche Free ;
  6. `core.automation.clear_status(status)` retire `auto_clock`, `auto_phase`, `auto_audio` et rien d'autre (test pur) ;
  7. coller un Phrase hit sur un panneau d'audio2wave ne change rien (`apply_entry` rend `False`, points et periode inchanges) ; mettre a jour le test de la PR 1 qui attendait un re-echantillonnage.
- [ ] **Etape 2 : lancer** `--sans-pur --seulement curve_gestes` : les 7 echouent.
- [ ] **Etape 3 : corriger** : (1) `_merge_bars` pose `unit = "bars"` des qu'un creneau valide est lu ; (2) `CurveManager.apply` rebornes `st["points"]` apres `super().apply` ; (3) `memo["bars"]` retenu en quittant Bars loop, restaure en y revenant depuis Phrase hit ; (4) `on_drag` / `on_motion` : `if self.last is not None and self.last[0] >= len(points): self.last = None`, et `sync_ui` remet `last` et `hot` a `None` ; (5) `CurveManager.apply` remet `window.grid_mode = "free"` et `window._grid_cache = None` avant `sync_ui` ; (6) `AUTO_STATUS_KEYS` et `clear_status` dans `core/automation.py`, appele a la sortie de la boucle de rendu (`engine/projection.py`) et a l'arret de la projection ; (7) `apply_entry` refuse un creneau (et une entree en mesures) sur un etat sans `unit`.
- [ ] **Etape 4 : relancer** `--pur`, `--seulement curve_gestes`, `--seulement check_gui`, `--seulement curve_modes` : verts. **Etape 5 : commit** `Courbes : les mineurs de la revue de la PR 1 (Refs #349)`.

### Tache 2 : `core/automod.py` (pur) : niveaux, modulation, evenements, enveloppe

**Fichiers :** creer `core/automod.py` ; tests `check_automod_pure` (`SUITE` + `PURES`) ; `core/CLAUDE.md` (une ligne) ; `docs/fonctions/audio.md` ou `logo.md` en tache 6.

**Interfaces — produit :**
`MOD_SOURCES = ("tout", "basses", "mediums", "aigus", "kick", "frappes", "snare")` ; `MOD_MODES = ("mul", "add")` ; `EVENT_SOURCES = ("kick", "drop", "build", "snare")` ; `TRIGGER_LENGTHS = (0.25, 0.5, 1.0, 2.0, 4.0)` (secondes) ;
`clean_mod(entry) -> dict | None` (`{"src", "mode", "depth"}` valides, `depth` borne 0..1 ; `None` si invalide ou `depth == 0` n'est PAS un rejet : une profondeur nulle est gardee) ;
`clean_trigger(entry) -> dict | None` (`{"src", "length", "retrigger"}` ; `length` 0,1..8 s) ;
`mod_level(state: dict, source: str) -> float` (le plus fort de `layer_levels(state, source)[0:3]`, borne 0..1 ; `0.0` pour une source inconnue ou un etat vide) ;
`apply_mod(v: float, level: float, mode: str, depth: float) -> float` (`mul` : `v * (1 - depth + depth * level)` ; `add` : `min(1, v + depth * level)` ; resultat borne 0..1) ;
`audio_inputs(state: dict, params: dict, counters: "EventCounters") -> tuple[dict, dict]` (`levels = {src: mod_level}` pour chaque `MOD_SOURCES`, `events = counters.update(state, params)`) ;
`class EventCounters` : `update(state, params) -> dict[str, int]` (compteurs **monotones** `kick`, `snare`, `drop`, `build` ; kick / snare : `since_beat` / `since_snare` plus petit que celui de l'image precedente ; drop : `params["drop_fx"]` change ; build : `params["build"]` passe de 0 a > 0 ; premiere image : aucun evenement) ;
`class Envelope` : `update(count: int, now: float, length: float, retrigger: bool) -> float | None` (fraction 0..1 de l'enveloppe en cours, `None` au repos ; un compteur qui augmente demarre ; en cours sans `retrigger` il est ignore ; un compteur qui recule se resynchronise sans demarrer) ;
`envelope_value(points, fraction: float) -> float` (interpolation **ouverte** sur `n - 1` intervalles, borne 0..1) ;
`loop_value(points, phase: float) -> float` (interpolation bouclee : l'interpolation actuelle de `AutomationEngine`, extraite ; le moteur l'utilise).

- [ ] **Etape 1 : tests** : `apply_mod` (depth 0 = identite ; `mul` niveau 0 profondeur 1 = 0 ; `add` borne a 1 ; `mode` inconnu = identite ; niveaux hors 0..1 bornes) ; `mod_level` sur des etats synthetiques par source (`basses` suit `bass`, `kick` suit `beat`, etat vide = 0) ; `EventCounters` : sequence de `since_beat` `[1.0, 0.5, 0.0, 0.02, 0.3, 0.05]` donne 2 kicks (les baisses), un `since_beat` qui recule apres une reprise (`NO_KICK` grand) ne compte pas deux fois, deux baisses dans une meme image = 1, `drop_fx` 3 -> 4 = 1 drop, `build` 0 -> 0,2 -> 0,5 -> 0 -> 0,1 = 2 montees ; `Envelope` : avant / pendant / apres, `retrigger` vrai relance, faux ignore, compteur qui recule sans depart, `length` tres court ; `envelope_value([0, 1, 0], 0.5) == 1.0` et `([0, 1, 0], 1.0) == 0.0` ; `loop_value` : meme resultat que l'ancienne formule sur 1000 phases (non-regression) ; `clean_mod` / `clean_trigger` : invalides rejetes, bornes.
- [ ] **Etape 2 : lancer** `--pur --seulement automod` : echec (module absent). **Etape 3 : implementer** (stdlib + `core.audio_layers`). **Etape 4 : relancer** `--pur`. **Etape 5 : commit** `Courbes : niveaux, modulation et evenements (core/automod.py) (Refs #349)`.

### Tache 3 : le moteur joue modulation et evenements

**Fichiers :** `core/automation.py` (`gesture_of`, `GESTURES`, `_merge_mod`, `_merge_trigger`, `AutomationEngine.step`), `tools/check_gl.py`.

**Interfaces — produit :** `GESTURES = ("sec", "bars", "gate", "evt")` ; `gesture_of(entry)` rend `"evt"` si `entry.get("trigger")` (le creneau reste prioritaire ; un `trigger` et un `gate` ensemble sont ecartes a la fusion : le creneau gagne) ; `merge_automation` garde `mod` et `trigger` valides ; `AutomationEngine.step(params, now, clock=None, levels=None, events=None) -> None`.
Regles de `step` : `evt` : `value = envelope_value(points, fraction)` pendant l'enveloppe, `points[-1]` au repos (l'etat `Envelope` est par automation) ; `phase[key]` = la fraction pendant l'enveloppe, absente au repos ; `mod` : `apply_mod(v, levels[src], mode, depth)` si `levels` est fourni et que le geste n'est pas `gate` ; `levels` / `events` absents = ni modulation ni declenchement (l'enveloppe reste au repos).

- [ ] **Etape 1 : tests** (`check_curve_gestes_pure`) : l'ancienne `GESTURES` attendue par le test de la PR 1 devient `("sec", "bars", "gate", "evt")` ; `step` sans `levels` identique a avant (secondes, mesures, creneau) ; une entree `mod` basses `mul` profondeur 1 avec `levels = {"basses": 0.0}` donne le bas de la plage, avec 1.0 la valeur de la courbe ; `add` ; creneau jamais module ; `evt` : au repos la valeur est le dernier point, un compteur `kick` 0 -> 1 lance l'enveloppe (valeurs successives le long de `length`), un second avant la fin est ignore sans `retrigger` et relance avec ; entrees invalides (`mod` d'un autre type, `trigger` sans `src`) ignorees par `merge_automation` ; entree d'avant sans champ : valeurs inchangees.
- [ ] **Etape 2 : lancer** : echec ; **Etape 3 : implementer** ; **Etape 4 : relancer** `--pur` et `--seulement check_automation` ; **Etape 5 : commit** `Courbes : le moteur joue la modulation audio et le geste On event (Refs #349)`.

### Tache 4 : la boucle de rendu fournit niveaux et evenements

**Fichiers :** `engine/projection.py`, `tools/check_gl.py`.

- [ ] **Etape 1 : test** : une fonction pure `audio_inputs` existe deja (tache 2) ; verifier par `check_automod_pure` qu'une suite d'etats synthetiques produit `levels` et `events` attendus, puis un test `check_projection` / de la boucle (voir les tests existants de `engine/projection.py`) qui execute quelques images synthetiques et verifie `s.status["auto_audio"]` (cles `levels` et `events`) et sa suppression a l'arret (`clear_status`).
- [ ] **Etape 2 : implementer** : deplacer `state = analyzer.latest()` **avant** `automation.step` (un seul appel, le second est retire), creer `counters = EventCounters()` avant la boucle, calculer `levels, events = audio_inputs(state, params, counters)`, appeler `automation.step(params, now, clock=bar_clock, levels=levels, events=events)` et publier `s.status["auto_audio"] = {"levels": levels, "events": events}` (dicts remplaces a chaque image : jamais mutes, le fil Tk les lit sans verrou) ; a la sortie de la boucle `clear_status(s.status)`.
- [ ] **Etape 3 : relancer** `--seulement check_projection`, `--seulement check_render` ; fumee : `python audio2wave_gl.py --synthetic --no-fullscreen --max-seconds 3` sans trace. **Etape 4 : commit** `Courbes : niveaux et evenements audio publies par la boucle de rendu (Refs #349)`.

### Tache 5 : la fenetre de courbe (geste On event, bloc Audio mod, bibliotheque)

**Fichiers :** `gui/gui_curve.py`, `core/curvelib.py`, `core/labels.py`, `tools/check_gl.py`.

**Interfaces — produit (`CurveWindow`) :** `set_trigger(src=None, length=None, retrigger=None) -> None` ; `set_mod(src: str | None = None, mode: str | None = None, depth: float | None = None) -> None` (`src == "off"` = aucune modulation : `state["mod"] = None`) ; `gesture_buttons["evt"]` ; `trigger_buttons: dict[str, Radiobutton]`, `length_buttons: dict[float, Radiobutton]`, `retrigger_var`, `mod_src_buttons`, `mod_mode_buttons`, `mod_depth: tk.Scale` ; module : `CurveWindow.x_of(i, n, loop=True)` et `index_at(x, n, loop=True)` (`loop=False` : `x = PAD_L + i * W / (n - 1)`) ; `grid_marks("evt", ..., period=length)` (4 reperes etiquetes en secondes, comme `sec`).
Etat : `CurveManager.register` ajoute `st["mod"] = None`, `st["trigger"] = None` ; `capture` les ecrit s'ils sont poses ; `apply` les relit (absents = `None`). Un etat de panneau (base d'audio2wave) recoit `mod` / `trigger` par `state.setdefault` a la premiere ecriture par la fenetre.
Geste On event : propose si `has_unit` ou si `live.AutomationManager.value_hook` est pose (`self.has_hook`) ; `set_gesture("evt")` pose `trigger = {"src": memo, "length": memo, "retrigger": memo}` (defaut Kick, 0,5 s, sans retrigger), retire `gate`, met `unit = "s"` ; les autres gestes posent `trigger = None`. Bars loop et Phrase hit restent reserves a `has_unit`. Bloc Audio mod : propose si `has_unit` ou `has_hook` ; grise (cadre « Phrase hit n'est pas module ») en Phrase hit.

- [ ] **Etape 1 : tests** (`check_curve_gestes`) : le geste On event s'ouvre pour une entree `trigger` ; changer de geste retire `trigger` et garde `points` ; `set_trigger` / `set_mod` ecrivent la capture ; `capture` / `apply` aller-retour de `mod` et `trigger` ; une entree sans ces champs les remet a `None` ; l'enveloppe se dessine ouverte (`index_at(x_of(i, n, loop=False), n, loop=False) == i`, dernier point au bord droit) ; le bloc Audio mod est cache en Phrase hit (note visible) ; `winfo_reqheight()` identique pour les quatre gestes et **<= 700** ; `curvelib.clean_entry` garde `mod` et `trigger` valides et rejette le reste ; copier / coller et bibliotheque emportent `mod` et `trigger` (panneau : coller un `trigger` est accepte quand le crochet est pose, refuse sinon) ; forme d'origine « Kick flash » (On event, Kick, 0,5 s) ; panneau sans crochet : ni geste On event ni bloc Audio mod.
- [ ] **Etape 2 : lancer** : echec ; **Etape 3 : implementer** (`CANVAS_H = 200` ; cadres superposes a hauteur fixe comme en PR 1 ; noms `curve.g_evt`, `curve.trigger`, `curve.length`, `curve.retrigger`, `curve.mod`, `curve.source`, `curve.mode`, `curve.depth`, `curve.kick`, `curve.drop`, `curve.build_up`, `curve.snare`, `curve.bass`, `curve.mids`, `curve.highs`, `curve.hits`, `curve.all`, `curve.off`, `curve.multiply`, `curve.add` dans `core/labels.py`) ; **Etape 4 : relancer** `--seulement curve_gestes`, `check_gui`, `curve_modes`, `curvelib` ; **Etape 5 : commit** `Courbes : geste On event et bloc Audio mod dans l'editeur (Refs #349)`.

### Tache 6 : audio2wave : crochet `value_hook` et presets des panneaux

**Fichiers :** `sources/audio2wave/audio2wave_live.py` (`AutomationManager.value_hook`, `tick`, `capture`, `apply`), `sources/audio2wave/audio2wave_snap.py` (`automate_tick`, `capture_automation`, `apply_automation`), `sources/audio2wave/check_contract.py`, `sources/audio2wave/VENDORED.md`, `gui/gui_curve.py` (`install`), `gui/gl_gui.py` (lecteurs), `tools/check_gl.py`.

**Interfaces — produit :** `AutomationManager.value_hook: Callable[[object, str, dict, float], float | None] | None = None` (arguments : gestionnaire, attribut, etat, `time.monotonic()` ; rend une fraction 0..1 qui remplace le calcul d'origine, ou `None` pour le garder) ; `AutomationManager.EXTRA_KEYS = ("mod", "trigger")` : `capture` ecrit ces cles des etats qui les ont, `apply` les relit et les remet a `None` quand l'entree ne les a pas ; Snap : memes champs dans `capture_automation` / `apply_automation` et le meme crochet (`AutomationManager.value_hook`, importe) dans `automate_tick`.
Cote casual-overlay : `gui_curve.panel_value(manager, attr, state, now) -> float | None` : `None` si l'etat n'a ni `mod` ni `trigger` ; sinon la valeur de base (`trigger` : enveloppe d'un `Envelope` rangee dans `state["_env"]`, ou le dernier point au repos ; sinon `loop_value` sur la phase `((now - start) / period) % 1`) puis `apply_mod`, niveaux / evenements lus par `gui_curve.AUDIO_READER` (`callable() -> dict | None`, pose par `gl_gui` : `lambda: s.status.get("auto_audio")`), toute exception = `None`. `install(live, snap)` pose `live.AutomationManager.value_hook = panel_value`.

- [ ] **Etape 1 : tests** : `check_contract.py` : ligne `AutomationManager.value_hook` + `EXTRA_KEYS` ; `check_curve_modes` etendu : sur chacun des panneaux (Live, Ridge, Snap) avec le crochet installe, une automation `mod` basses `mul` profondeur 1 et un `levels` qui change fait changer la valeur ecrite sur le curseur (appeler `automation.tick` / `automate_tick` une fois avec un `AUDIO_READER` factice) ; un `trigger` Kick joue l'enveloppe quand le compteur augmente puis revient au dernier point ; **sans** `mod` ni `trigger` la valeur est exactement celle d'avant ; `capture` -> `apply` aller-retour de `mod` / `trigger` ; un preset sans ces cles remet l'etat a `None` ; un crochet qui leve = valeur d'origine, `tick` continue.
- [ ] **Etape 2 : lancer** : echec ; **Etape 3 : implementer** (copie interne d'audio2wave modifiee **sans** import de casual-overlay ; notes dans `VENDORED.md` : fichier + raison pour `audio2wave_live.py` et `audio2wave_snap.py`) ; `python sources/audio2wave/check_contract.py` vert ; `check_audio2wave_interne` vert ; **Etape 4 : relancer** `--seulement curve_modes`, `check_audio2wave`, `check_contract` ; **Etape 5 : commit** `Courbes : modulation et On event dans les panneaux d'audio2wave (crochet value_hook) (Refs #349)`.

### Tache 7 : documentation, verification finale

**Fichiers :** `docs/fonctions/logo.md` (section « Fenetre courbe par gestes (#349) » : On event, Audio mod, `core/automod.py`, crochet des panneaux, pieges), `docs/fonctions/audio.md` (une ligne : evenements et niveaux publies pour les automations), `docs/fonctions/gui.md` (renvoi), `core/CLAUDE.md` (`automod.py`), `sources/audio2wave/VENDORED.md` (deja note).

- [ ] **Etape 1 :** fiches ; **Etape 2 :** `--pur`, `--seulement curve`, `--seulement automation`, groupe `gui`, puis la suite complete en arriere-plan (~10 min), en notant les echecs locaux connus (« capture sans l'entree audio », « selecteur Source », « audio coupe », test de mise en page fragile) ; **Etape 3 :** fumee reelle : `python audio2wave_gl.py --gui` (ouvrir l'editeur sur l'overlay, un panneau Live et Snap, activer On event / Audio mod) ; dire ce qui n'est pas verifie (vraie musique, kick reel, drop reel, ecran du portable) ; **Etape 4 : commit** `Courbes : documentation de la modulation et du geste On event (Refs #349)` ; **Etape 5 :** revue finale de toute la branche par un relecteur frais (`superpowers:requesting-code-review`), une seule passe de corrections (important / critique avec test d'abord ; mineurs notes), puis attendre « pr et merge ».

## Couverture de la spec

Modulation audio (formule, sources, profondeur, mode) : taches 2, 3, 5. Geste On event (declencheurs, `length`, `retrigger`, repos = dernier point) : taches 2, 3, 5. `levels` / `events` dans `step` et la boucle de rendu : taches 3, 4. Panneaux d'audio2wave : tache 6 (Live / Ridge / Sphere par `AutomationManager`, Snap par sa boucle locale). Phrase hit non module : taches 3 et 5. Compatibilite des anciennes entrees : tests des taches 2, 3 et 6. Les 7 mineurs : tache 1. Hors perimetre (inchange) : combiner deux courbes, aleatoire par tour, courbes lissees.
