# audio2wave (copie interne)

Cette copie est celle du depot `https://github.com/casualravers/audio2wave` (branche `main`), **sans modification** :

- commit : `4ee1496e452cf54a4b928ee668b30dc6bb33d7ba` (Merge pull request #17, `fix/analyzer-barres-saturees`)
- date de la copie : 2026-10-19
- fichiers : `audio2wave.py`, `audio2wave_live.py`, `audio2wave_snap.py`, `audio2wave_ridge.py`, `common.py`, `preset_registry.py`, `check_contract.py`, `CLAUDE.md`, `README.md`
  (pas `audio2wave.bat` : lanceur du depot d'origine ; pas `asset/`, `output/`, `bin/` : donnees et binaires ignores par leur `.gitignore`)

audio2wave est desormais interne a casual-overlay : le programme charge ce dossier par defaut (`audio2wave_gl.bundled_paths`), plus le depot voisin.
`--a2w-dir` / `AUDIO2WAVE_DIR` permettent toujours d'en indiquer un autre (essai d'une version).

Les modules sont **plats** (ils s'importent entre eux par leur nom : `import common`) : le dossier est ajoute a `sys.path`, ce n'est pas un paquet.
`python sources/audio2wave/check_contract.py` verifie les noms et signatures dont casual-overlay depend (lance par `check_gl.py`).

Modifier ces fichiers est maintenant permis ici, mais **chaque modification se note ci-dessous** (fichier, raison) pour pouvoir
rapporter ou refaire une synchronisation avec le depot d'origine.

## Modifications locales

- `audio2wave_sphere.py` (`add_slider`) : le libelle d'un curseur automatable (Inclinaison, Rotation) est aligne sur le milieu du curseur ; le support, plus haut que le curseur (voyant d'automation dessous), le faisait flotter 13 px plus bas que les autres lignes (#474). Les curseurs non automatisables (Bandes, Finesse du maillage, Dynamique, epaisseur des lignes, taille des points) sont poses a gauche (sticky="w", comme le support des autres) : dans la vraie fenetre la colonne des curseurs est plus large qu'eux et ils s'y centraient, desalignes de Inclinaison et Rotation (#474, complement). A rapporter dans le depot d'origine.

- `common.py` (`AUTOMATION_ROW_HOOK`, `automation_row_created`), `audio2wave_live.py` (`AutomationManager.register`, import), `audio2wave_snap.py` (`add_slider`, import), `check_contract.py` (une ligne) :
  un programme hote est prevenu quand un curseur automatable cree sa rangee « ~ » / « ∿ » (Live, Ridge et Sphere par `AutomationManager.register`, Snap par `add_slider`) et peut la remplacer.
  casual-overlay la cache et passe par l'afficheur de son curseur (clic = editeur de courbe, double-clic = automation coupee), comme dans ses propres onglets (#409). Sans crochet,
  rien ne change (la rangee reste visible). Raison : meme interface de curseur partout ; a rapporter dans le depot d'origine.

- `audio2wave_live.py` (`hooked_value`, `AutomationManager.value_hook` / `EXTRA_KEYS`, `tick`, `capture`, `apply`), `audio2wave_snap.py` (`automate_tick`, `capture_automation`,
  `apply_automation`, import de `AutomationManager` / `hooked_value`), `check_contract.py` (une ligne) : un programme hote peut moduler la valeur d'une courbe d'automation
  avec l'audio ou la declencher sur un evenement (crochet de classe `value_hook(manager, attr, state, now) -> fraction | None`) ; `capture` / `apply` gardent les cles `mod` et `trigger`
  des etats qui les ont (absentes d'un preset : remises a `None`). Sans crochet, rien ne change (valeurs et presets identiques). Raison : modulation audio et geste On event
  de casual-overlay (#349) ; a rapporter dans le depot d'origine.

- `audio2wave_live.py` (`AutomationManager.default_open_editor`, verifie au debut d'`open_editor`), `audio2wave_snap.py` (`CURVE_EDITOR_HOOK`, verifie au debut
  d'`open_curve_editor`), `check_contract.py` (une ligne pour ces deux noms) : un programme hote peut remplacer toute la fenetre de courbe d'automation
  (casual-overlay y met la sienne, `gui/gui_curve.py` : plus grande, graduee, outils). Sans crochet, rien ne change. Raison : demande de l'utilisateur ;
  a rapporter dans le depot d'origine.

- `audio2wave_live.py` (`style_var`, `shape_var`), `audio2wave_snap.py` (`style_var`, `wave_var`, `kick_glow_var`, `glow_live_var`, `gain_auto_var`),
  `audio2wave_ridge.py` (`gain_auto_var`) : la variable Tk de chaque choix qui grise d'autres reglages est rangee dans `widgets` (`GuiController.widgets`).
  Raison : `gui_gates` retrouvait ces variables en cherchant un bouton par son texte ; un libelle change et le grisage cassait en silence.
- `audio2wave_live.py`, `audio2wave_snap.py` (editeur de courbe d'automation) : curseur « Vitesse » **logarithmique** et 10 fois plus rapide (`AUTOMATE_PERIOD_MIN_S` 3 -> 0,3 s ;
  `period_to_pos` / `pos_to_period` / `period_text` ; plancher des courbes `max(0.5, ...)` -> `AUTOMATE_PERIOD_MIN_S`), et la fenetre de courbe s'ouvre au premier plan avec le focus
  (`lift`, `-topmost` 300 ms, `focus_force` : elle s'ouvrait derriere les reglages). Raison : demande de l'utilisateur ; a rapporter dans le depot d'origine.
- `audio2wave_sphere.py` (**fichier ajoute**) : le mode Sphere (options, presets, fenetre de reglages ; dessine en GL par `engine/sphere_mode.py`). Il n'existe pas dans le depot
  d'origine et n'a pas de mode ligne de commande. `audio2wave_live.py`, `audio2wave_snap.py`, `audio2wave_ridge.py` : un bouton « Sphere » a cote de Live / Snap / Ridge
  (bascule de mode seulement sous casual-overlay) ; `preset_registry.py` (`MODES`) et `check_contract.py` : le mode `sphere` en plus.
- `common.py` (`add_mode_buttons`, `MODE_BUTTONS`), `audio2wave_live.py`, `audio2wave_snap.py`, `audio2wave_ridge.py` : les boutons de bascule de mode viennent d'une seule fonction (tous les modes toujours presents, dans le meme ordre ; le mode en cours est colore). Raison : l'ancien code dupliquait trois boutons par fenetre et en omettait un (le mode en cours), d'ou un bouton Sphere a rajouter a la main partout. Les boutons sont sur une **ligne sous le selecteur d'entree** (`add_mode_buttons` range le cadre de l'entree et la nouvelle ligne dans un conteneur qui prend sa place dans la grille) : le panneau est moins large.
- `audio2wave_live.py` (`build_gui`) : argument facultatif `instant` (fonction) ; tant qu'elle rend True, un reglage est applique 10 ms apres l'ecriture au lieu d'attendre 400 ms
  d'immobilite. Raison : casual-overlay dessine le fond Live en GL et relit `args` a chaque image (#501), il n'y a plus de ffmpeg a relancer. Sans l'argument, rien ne change.
- `audio2wave_live.py` : option `--look` (`classic` / `neon`) et liste « Look » du panneau, montree seulement quand l'hote passe `instant` ; un preset sans cette cle revient a `classic`.
  Raison : look Neon du fond Live dessine par casual-overlay (#511) ; ffmpeg l'ignore.
