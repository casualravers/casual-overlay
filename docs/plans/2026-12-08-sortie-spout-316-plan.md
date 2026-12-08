# Sortie Spout (#316) : plan d'implementation

> **Pour l'executant** : execution native (comme #198), tache par tache. Les etapes sont des cases a cocher.

**But** : publier l'image de la projection par Spout (taille fixe a part) pour MadMapper.

**Architecture** : `core/spout.py` (pur : tailles, nom) ; `engine/spout.py` (`SpoutControl`, sur le modele de `RecordingControl`) ; la boucle GL (`engine/projection.py`) l'appelle autour de `Renderer.draw` ; reglages `spout_on` / `spout_size` (portee `device`) ; case et liste dans l'onglet Rec de `gui/gui_vj.py`.

**Pile** : Python 3.12, moderngl, `SpoutGL` 0.1.2 (wheel Windows), Tk.

**Spec** : [2026-12-08-sortie-spout-316-design.md](2026-12-08-sortie-spout-316-design.md)

## Resultat de l'essai jetable (deja fait, avant ce plan)

Avec `.venv` (Python 3.12, `pip install SpoutGL`) : un contexte glfw cache + moderngl, une texture RGBA de 64x32 ; `SpoutGL.SpoutSender()`, `setSenderName(nom)`, `sendTexture(texture.glo, 0x0DE1, w, h, invert, 0)` et `sendFbo(fbo.glo, w, h, invert)` rendent `True` ; un `SpoutReceiver` du meme processus recoit l'image (`receiveImage(buf, enums.GL_RGBA, False, 0)` apres `setReceiverName`, `isUpdated()`, `getSenderWidth()`). Avec `invert=False`, la premiere ligne recue est la ligne du BAS de la texture OpenGL : le SDK inverse par defaut, on envoie donc avec **`invert=True`** (a confirmer a l'oeil dans MadMapper : non verifiable ici). `releaseSender()` ferme l'expediteur.

## Contraintes globales (de la spec)

- Documentation, commentaires et messages en francais SANS accents.
- Nom de l'expediteur : `casual-overlay`. Tailles 16:9 seulement : 1280x720, **1920x1080 (defaut)**, 2560x1440 ; pas de `video_cover`.
- Reglages `spout_on` et `spout_size` : portee `device` (sauves, hors presets et scenes, comme `qr_on`).
- UN seul `Renderer.draw` par image. Pendant un enregistrement, l'enregistrement garde la cible et **Spout envoie l'image de l'enregistrement** (la taille de l'expediteur change).
- `SpoutGL` facultatif (`engine/deps.py`, `None` si absent) : sans lui ou hors Windows, la case est grisee avec une explication, rien d'autre ne change. Une erreur d'envoi ne plante jamais la projection (message unique, sortie coupee).
- Sortie seulement quand la projection est demarree. Pas de HUD envoye (la cible est dessinee sans lui : meme cible que l'enregistrement).
- Branche `spout-316` (deja creee, la spec y est commitee) ; push / PR / merge seulement sur demande explicite.

## Review Focus (cas que la spec laisse ouverts)

1. Case cochee puis decochee pendant la projection : la cible hors ecran est liberee, l'expediteur ferme, la fenetre redevient la cible (Tache 2).
2. Changement de taille pendant la sortie : la cible est recreee, l'expediteur continue (Tache 2).
3. Un enregistrement demarre puis s'arrete pendant la sortie : Spout suit la cible de l'enregistrement, puis revient a la sienne, sans image noire ni deuxieme rendu (Tache 2).
4. `SpoutGL` absent ou envoi en echec : un seul message, jamais d'exception dans la boucle (Tache 2).
5. Fenetre reduite a rien (minimisee) : `blit_fit` ne fait rien, l'envoi continue (Tache 2).

## Structure des fichiers

- Creer : `core/spout.py`, `engine/spout.py`.
- Modifier : `core/params_schema.py` (2 reglages), `engine/deps.py` (`SpoutGL`), `requirements-gl.txt`, `engine/recorder.py` (`RecordingControl.source()`), `engine/projection.py` (boucle + fermeture), `gui/gui_vj.py` (onglet Rec), `tools/check_gl.py` (tests), `docs/fonctions/medias-externes.md`, `core/CLAUDE.md`, `engine/CLAUDE.md`.

---

### Tache 1 : tailles et reglages (pur)

**Fichiers** : creer `core/spout.py` ; modifier `core/params_schema.py` ; tests dans `tools/check_gl.py` (`check_spout_pure`, dans `PURES` et `SUITE`).

**Interfaces** : produit `core.spout.SENDER_NAME: str`, `SIZES: dict[str, tuple[int, int]]` (`"hd"` 1280x720, `"fullhd"` 1920x1080, `"qhd"` 2560x1440), `DEFAULT_SIZE = "fullhd"`, `size_of(key) -> tuple[int, int]` (cle inconnue : celle du defaut), `label(key) -> str` (ex. `"1920x1080"`).

- [ ] **Etape 1 : test qui echoue** `check_spout_pure` : `SENDER_NAME == "casual-overlay"` ; `size_of("fullhd") == (1920, 1080)` ; `size_of("x") == size_of(DEFAULT_SIZE)` ; toutes les tailles en 16:9 (`w * 9 == h * 16`) ; `label("hd") == "1280x720"` ; schema : `ps.BY_KEY["spout_on"].default == 0.0`, `ps.BY_KEY["spout_size"].default == "fullhd"`, portee `device` pour les deux, `ps.validate("spout_size", "x")[0] is False`, `ps.validate("spout_on", 5) == (True, 1.0)`.
- [ ] **Etape 2 : la lancer** : `.venv\Scripts\python.exe tools/check_gl.py --pur --seulement spout` ; attendu : echec (module absent).
- [ ] **Etape 3 : ecrire `core/spout.py`** (stdlib seulement) et les deux lignes de `core/params_schema.py` a cote de `qr_on` (`spout_size` : `choices=tuple(spout.SIZES)`).
- [ ] **Etape 4 : relancer** ; attendu : OK. Lancer aussi `--pur` entier (purete de `core/`, `check_groupes`).
- [ ] **Etape 5 : commit** `Spout : tailles et reglages (#316)`.

### Tache 2 : `SpoutControl` (moteur)

**Fichiers** : creer `engine/spout.py` ; modifier `engine/deps.py`, `requirements-gl.txt` (`SpoutGL; sys_platform == "win32"`), `engine/recorder.py` ; tests `check_spout_render` (dans `SUITE`, meme groupe que `check_recording_render`).

**Interfaces** :
- Consomme : `core.spout.size_of / SENDER_NAME`, `Renderer.blit_fit(target, tex, src_size, dst_size)`.
- Produit `engine.recorder.RecordingControl.source() -> tuple[texture, tuple[int, int]] | None` (la texture et la taille de l'enregistrement en cours, sinon `None`).
- Produit `engine.spout.SpoutSender` : `open(name: str) -> bool`, `send(texture_id: int, size: tuple[int, int]) -> bool` (appelle `sendTexture(id, 0x0DE1, w, h, True, 0)`), `close() -> None` ; `available() -> bool` (`deps.SpoutGL is not None` et Windows).
- Produit `engine.spout.SpoutControl(s, ctx, renderer, sender_factory=SpoutSender)` : `frame_target(params: dict, target, draw_size, recording_active: bool) -> tuple` (cible du rendu : celle recue si un enregistrement est actif ou si la sortie est coupee, sinon la cible Spout creee a la demande a `size_of(params["spout_size"])`), `after_draw(screen, screen_size, rec_source) -> None` (envoie `rec_source` ou la texture Spout, puis copie la texture Spout dans la fenetre par `blit_fit` seulement quand il n'y a pas d'enregistrement), `close() -> None`, propriete `active`.

- [ ] **Etape 1 : tests qui echouent** (contexte standalone, faux expediteur qui note ses appels `(texture_id, size)`) :
  - sortie coupee : `frame_target` rend la cible recue, aucun envoi ;
  - sortie activee : `frame_target` rend une cible a 1920x1080 (`draw_size`), `after_draw` envoie une fois `(texture_id, (1920, 1080))` et la fenetre recoit une copie qui garde le rapport ;
  - taille changee (`"hd"`) : la cible est recreee a 1280x720, l'expediteur n'est pas rouvert ;
  - case decochee : cible liberee (`active` faux), expediteur ferme, `frame_target` rend la fenetre ;
  - enregistrement actif : `frame_target` rend la cible de l'enregistrement, `after_draw(rec_source=(tex, (320, 568)))` envoie la texture de l'enregistrement a sa taille, sans copie vers la fenetre (l'enregistrement s'en charge) ; fin de l'enregistrement : retour a la cible Spout ;
  - `open` en echec ou `send` en echec : un seul message dans `s.status["msg"]`, aucune exception, plus d'envoi, ni `active` ;
  - fenetre de taille nulle : aucune exception ;
  - un seul `Renderer.draw` par image (compteur, comme `check_recording_render`) ;
  - controle reel (si `SpoutSender.available()`) : `send` rend `True` ou le test est ignore avec la raison (la CI n'a pas toujours le partage DirectX).
- [ ] **Etape 2 : les lancer** : echec attendu (module absent).
- [ ] **Etape 3 : implementer** `deps.SpoutGL = _optional_import("SpoutGL", "SpoutGL")`, `RecordingControl.source()`, `engine/spout.py`. Le message d'erreur : « Sortie Spout indisponible : ... » (sans accents) ; l'etat d'erreur dure jusqu'a ce que la case soit decochee puis recochee.
- [ ] **Etape 4 : relancer** `--seulement spout` puis `--seulement recording` (non regression de l'enregistrement) ; attendu : OK.
- [ ] **Etape 5 : commit** `Spout : SpoutControl, cible hors ecran et envoi (#316)`.

### Tache 3 : branchement dans la boucle GL

**Fichiers** : modifier `engine/projection.py` (creation a cote de `recording` ligne ~299, appels autour de `renderer.draw` lignes ~577-583, fermeture dans le `finally` ligne ~229) ; test `check_spout_loop` (code source : la boucle appelle `spout.frame_target` apres `recording.frame_target`, `spout.after_draw` apres `recording.after_draw`, `s.spout = None` a la fermeture) plus, si un test de boucle complete existe deja pour l'enregistrement, le meme avec `spout_on=1`.

**Interfaces** : consomme `SpoutControl` (Tache 2) ; produit `s.spout` (comme `s.recording`).

- [ ] **Etape 1 : test qui echoue** (sur le code, comme les autres controles de branchement de `check_gl.py`).
- [ ] **Etape 2 : implementer** : `spout = s.spout = SpoutControl(s, ctx, renderer)` ; apres `recording.frame_target(...)` : `target, draw_size = spout.frame_target(params, target, draw_size, recording.active)` ; apres `recording.after_draw(...)` : `spout.after_draw(ctx.screen, size, recording.source())` ; fermeture : `s.spout.close()` dans le `finally`, entouree comme celle de l'enregistrement.
- [ ] **Etape 3 : verifier** : `--seulement spout --seulement projection --seulement recording` ; rendu synthetique : `python audio2wave_gl.py --synthetic --no-fullscreen --max-seconds 3` (la fenetre doit tourner, sortie coupee par defaut : aucun changement visible).
- [ ] **Etape 4 : commit** `Spout : branchement dans la boucle de rendu (#316)`.

### Tache 4 : GUI (onglet Rec)

**Fichiers** : modifier `gui/gui_vj.py` (onglet Rec, `fill_8`, une ligne sous le dossier) ; test dans le groupe GUI existant (`check_spout_gui`).

**Interfaces** : consomme `core.spout.SIZES / label`, `engine.deps.SpoutGL`, `Session.params` (`spout_on`, `spout_size`).

- [ ] **Etape 1 : test qui echoue** : l'onglet Rec contient la case « Sortie Spout » (liee a `spout_on`) et une liste de tailles (`spout_size`) ; avec `deps.SpoutGL = None` (remplace par le test) la case est grisee et son infobulle explique pourquoi (« module SpoutGL absent ou systeme non Windows ») ; cocher la case ecrit `spout_on = 1.0` ; la liste ecrit `spout_size`.
- [ ] **Etape 2 : implementer** avec les memes aides que `rec_format` / `qr_on` (`radios`, case) ; infobulle : nom de l'expediteur `casual-overlay` visible dans MadMapper, taille fixe independante de la fenetre, « pendant un enregistrement, l'image envoyee prend le format de l'enregistrement : evite d'enregistrer pendant un mapping » ; les boutons ne bougent pas (largeurs fixes, voir la regle de la racine).
- [ ] **Etape 3 : verifier** `--seulement spout --groupe gui` ; la suite GUI entiere (mise en page : un seul `check_gl.py` a la fois).
- [ ] **Etape 4 : commit** `Spout : case et taille dans l'onglet Rec (#316)`.

### Tache 5 : documentation et verification finale

**Fichiers** : `docs/fonctions/medias-externes.md` (paragraphe Spout : fonctionnement, taille fixe, enregistrement, orientation `invert=True`, essai jetable, limites), `core/CLAUDE.md` et `engine/CLAUDE.md` (une ligne chacun vers la fiche), `CLAUDE.md` (mention dans la ligne « Medias externes » de l'index).

- [ ] **Etape 1** : rediger la fiche et les pointeurs (`check_claude_md` : `CLAUDE.md` <= 300 lignes, pointeurs valides).
- [ ] **Etape 2** : `.venv\Scripts\python.exe tools/check_gl.py --pur`, puis la suite complete en arriere-plan (~7-10 min) ; attendu : tout passe, sauf l'echec connu et local « scene: capture sans l'entree audio ».
- [ ] **Etape 3** : revue finale d'un relecteur sur toute la branche (executing-plans) ; corriger les points critiques en une passe.
- [ ] **Etape 4** : commit `Spout : documentation (#316)`. Le reste (push, PR avec `Refs #316`, fusion sur CI verte, issue fermee avec `a-tester`, carte en « A tester ») seulement sur demande de l'utilisateur.

**Non verifie (a dire dans la PR)** : reception reelle dans MadMapper, sens de l'image vu de MadMapper (`invert=True`), cout GPU sur la machine de la soiree.
