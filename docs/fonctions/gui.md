# Fenetre de reglages (GUI)

Fiche de [CLAUDE.md](../../CLAUDE.md) (issue #132 : detail deplace tel quel). Fichiers : gui/gl_gui.py, gui/gui_*.py, gui/skin.py, gui/theme.py, gui/icons.py, gui/py_modes.py, gui/gui_gates.py, gui/gui_colors.py, engine/native_modes.py, engine/sphere_mode.py, engine/video.py (ProducerManager).

- **`build_window` decoupee en blocs `gui_*.py`** (`gl_gui.py` : 3675 -> ~2000 lignes, la fonction de ~3500 -> ~1500) : chaque module est un bloc
  contigu de `build_window` **coupe tel quel** (memes noms, meme indentation) en `install(c)`. Les noms de la fenetre dont le bloc depend arrivent
  par le contexte `c` (`types.SimpleNamespace` construit a l'appel dans `build_window`), ceux que le reste utilise sont rendus par `install` puis
  re-lies dans `build_window` (`ask_delete_set = gui_sets_ctl.ask_delete_set`...), si bien que les fermetures d'origine continuent de marcher.
  Un nom defini PLUS LOIN dans `build_window` arrive par un renvoi tardif (`lambda *a, **k: refresh_scene_bar(*a, **k)` pour une fonction,
  `Late(lambda: scene_ui)` pour un objet : `gl_gui.Late` relit l'objet a chaque acces). Les constantes et fonctions de niveau module de `gl_gui`
  (`SCENE_COLOR`, `Zone`, `choice_dialog`...) sont importees dans `install` (import tardif : `gl_gui` importe ces modules, pas l'inverse).
  **Pour extraire un autre bloc** : trouver un bloc contigu dont les dependances sont peu nombreuses (analyse des noms libres avec `ast` : noms
  definis dans le bloc / utilises hors du bloc / a fournir), le couper, generer le module, relier les noms rendus, puis `check_gl.py`. Tout
  etat partage que deux blocs creent doit etre cree AVANT eux (ex. `panel_state`, partage par le panneau etendu et le Full Randomizer, est
  defini dans `build_window`). Les tests lisent les sources de `gl_gui.py` ET de tous les `gui_*.py` (curseurs, reglages lus par le code).

- Reste dans `build_window` : mise en page adaptative, barre des scenes (`refresh_scene_bar`), scenes / VJ (`apply_scene*`, `vj_*`), presets,
  helpers de disposition (`add_slider`, `param_slider`...), pont vers le moteur. Suite prevue : continuer le decoupage (scenes / VJ, barre,
  mise en page), sortir le moteur de rendu en `engine/`, puis (si audio2wave est internalise) `sources/` ; la GUI ne devra parler au moteur que
  par `Session` (params, commandes, requetes).

## Design de la fenetre de reglages (`theme.py`, `skin.py`)

**Titres de section d'un menu deroulant groupe (#306)** : `skin.section_title(menu, texte)` (liste des symetries de l'onglet Look, `gui_vj.sym_menu`) ajoute une entree
en majuscules qui a **en permanence l'apparence d'une entree survolee** : fond `activebackground` et texte `activeforeground` du menu (l'accent de la palette,
poses par audio2wave), sans gras (le gras avait ete essaye et juge laid). Un bandeau, sans separateur, au lieu d'une entree grisee collee aux autres.
L'entree est **normale, pas `disabled`** : Windows dessine le texte desactive avec un halo blanc (relief) qui le rend flou (version #309 rejetee par l'utilisateur).
Un clic sur un titre ne choisit rien (commande vide) et ferme la liste. Recensement : c'est le seul menu a titres grises ; presets (sous-menus par dossier), routage et barre des scenes n'ont que des separateurs, et
« (aucun resultat) » / « (aucun autre set) » sont de vraies entrees desactivees. Verification : `check_menu_titres`. Spec : [docs/plans/2026-12-03-menu-titres-306-design.md](../plans/2026-12-03-menu-titres-306-design.md).

Direction : **sombre sobre, un accent fin par partie** (LIVE bleu `#3b82f6`, OVERLAY violet, SCENES ambre), boutons arrondis, radios en
anneau, cases a coche, listes a chevron, curseurs a poignee d'accent, titres de section a repere colore.
- **`theme.py`** (stdlib) : jetons (surfaces `BG` / `PANEL` / `CARD` / `HOVER` / `LINE` / `TROUGH`, texte, accents, rayons, polices) et
  `mix` / `lighten` / `darken`. `BG` et `PANEL` sont ceux d'audio2wave (`common.GUI_*`) : ses panneaux se fondent avec les notres.
- **`skin.py`** : habille les VRAIS widgets Tk (classe, `invoke()`, `state`, variables inchanges : `gui_gates`, `gui_colors`, les tests
  et le code d'audio2wave marchent tels quels) avec des **images arrondies Pillow** (dessinees a 4x, reduites ; coins transparents sur le
  fond du parent). `skin.apply(racine)` parcourt l'arbre **apres la construction**, y compris les panneaux d'audio2wave (sans option dediee dans leurs fichiers) ; idempotent. Appelee dans `build_window` **avant de mesurer `layout["wide_need"]`** (les images changent la largeur
  naturelle : apres, la fenetre se croyait trop etroite et passait en mise en page empilee, 1013 px de haut), par `refresh_scene_bar`
  (barre + panneau etendu) et `choice_dialog`. Un widget habille a une `_sk` ; `configure` / `cget` des classes Button, Radiobutton,
  Checkbutton, Menubutton, Scale sont interceptes **seulement pour lui** (`bg` = couleur de remplissage voulue, le vrai fond du widget
  est celui du parent ; `text`, `width`, `state` re-dessinent ; le `vj_tick` qui reecrit le bouton VJ toutes les 250 ms ne
  redessine que si la cle change).
  - Boutons : neutres (`CARD`) par defaut, **accent de la zone (`skin.zone(conteneur, couleur)`) seulement pour les actions principales**
    (`PRIMARY` : Sauvegarder, Enregistrer) ; le fond d'accent plein d'audio2wave (`option_add`, = `theme.LIVE`) devient neutre ; une couleur propre
    (touche de scene active en ambre) est respectee ; fond = fond du parent -> bouton « fantome » (survol `CARD`). Survol / appui /
    desactive = variantes. Un widget qui a deja une image (vignette, icone) n'est pas touche.
  - Radio (anneau + point) et case (carre arrondi + coche) : `indicatoron=0`, `image` / `selectimage`, a l'accent de la zone.
    OptionMenu : champ arrondi a chevron, largeur = la plus longue entree du menu. Menubutton « ghost » (fleche dans le texte) : survol.
  - Curseur (`tk.Scale`) : le `bg` d'un Scale est la couleur de sa poignee ; un Scale **sans valeur affichee** (les notres) a donc une
    poignee d'accent sur piste sombre ; un Scale **a valeur affichee** (audio2wave : `bg` en est aussi le fond du texte) garde `bg` et
    prend une poignee en relief, accent au survol. Gris (`gui_gates`) = poignee eteinte, **un seul `configure`** (piege de la valeur perimee).
  - Champs (`Entry`) : fond `PANEL`, filet `LINE`, accent au focus, lecture seule sombre (pas de blanc). Titres : `skin.title`
    (repere d'accent + texte, `style_band` et les deux bandeaux de partie l'utilisent) ; **le texte des titres n'est jamais modifie**
    (`tidy_mode_gui` et les tests le retrouvent par leur texte ; les bandeaux d'audio2wave par `widgets["section_titles"]`). Onglets ttk : selectionne = `CARD` + texte d'accent.
  - Couleurs lues sur un widget : `_norm` (nom Tk / systeme -> `#rrggbb`). Les `PhotoImage` sont gardees par racine Tk (`root._skin_photos`,
    plusieurs racines dans les tests). Hauteur : boutons ~24 px, champs 1 px de bord (la fenetre reste sous 700 px).
- **Icones** (`icons.py`, Pillow, aucun fichier image ni police d'emojis : leur rendu varie d'un PC a l'autre) : 50 icones sur une grille de 24 x 24, traits arrondis de 2
  unites (style Lucide), sur-echantillonnees puis reduites ; `icons.image(nom, taille, couleur)`. **Les libelles ne changent jamais** : `icons.for_text(libelle)`
  rend l'icone d'un libelle connu (`TEXT_ICONS`, casse ignoree ; un libelle qui commence deja par un glyphe ▶ ▾ ■ ◀ n'en recoit pas ; un nom libre comme
  « 1  Devil Kinky » non plus), et `skin` ajoute l'image : **boutons** (`_icon_button_image` : forme + icone + libelle dessines ensemble avec la police PIL equivalente
  a la police Tk, `compound="none"` ; ATTENTION : `compound="image"` n'existe pas pour un Button Tk, l'erreur `TclError` est avalee par `apply` et le bouton reste
  nu), **titres de section** (`tick_icon_image` : repere + icone a l'accent), **onglets** ttk (`skin_notebook` : icone grise, celle de l'onglet choisi a l'accent,
  mise a jour sur `<<NotebookTabChanged>>`), **cases et radios** de `ICON_TOGGLES` seulement (`with_icon`). Un libelle sur plusieurs lignes n'a pas d'icone. **Icone seule** (skin.ICON_ONLY : Supprimer, Mettre a jour, Restaurer, Actualiser, Sauvegarder, Dupliquer la derniere, Tirer maintenant, Rescanner, Centrer, Aucun / Aucune, Plein ecran (bouton)) : l'image ne porte que l'icone, le widget garde son libelle (cget, tests), et _tip_enter / _tip_leave l'affichent en info-bulle ; si le code de la GUI a deja pose une info-bulle (celle d'audio2wave est une Toplevel enfant du widget), le libelle en devient la premiere ligne au lieu d'en ouvrir une seconde. **Mode VJ** : la barre des scenes, le panneau etendu (menus SET / ordre / duree : skin pose l'icone sur les menus a fleche dans le texte, Tk la place a gauche ; Renommer / Retirer en icone seule), les onglets et boutons de l'espace de controle (Strobe, Verrou, Montee ↑ / Drop ↓, Tap tempo, Phases auto...) et la **Console VJ** (fenetre a boutons 	k.Button hors habillage : tn(..., icon=...) pose une icone de 26 px, check_gl.py x_console_icons) ont leurs icones. Les actions critiques ou ambigues gardent leur texte (PANIQUE, ▶ Projeter, Diagnostic, Tap tempo, Strobe, Verrou...). Pour
  ajouter une icone : une fonction `_nom(p)` dans `icons.py` (+ son nom dans `_NAMES`) et une ligne dans `TEXT_ICONS` ; `check_gl.py` (`check_icons`) verifie que
  chaque libelle pointe vers une icone dessinee, que toutes se dessinent, et que boutons / titres / onglets / cases gardent leur texte. `icons.py` est dans
  `APP_FILES` du portable (`check_portable_modules` l'a rappele).
- **Accent d'audio2wave** : leur `GUI_ACCENT` (turquoise) devient `theme.LIVE` par le point d'extension `common.set_gui_accent`
  (`apply_a2w_palette()`, avant `live.style_gui` : leurs widgets le lisent a la creation ; Snap / Ridge, importes plus tard, lisent la
  valeur de `common`). `skin` reconnait leurs boutons a accent par `theme.LIVE`.
- **Fenetre « courbe » de casual-overlay** (`gui/gui_curve.py`, `curve_manager_class(live)` : classe derivee de
  `live.AutomationManager`, la copie d'audio2wave n'est pas modifiee) : fenetre plus grande (trace 560 x 260 au lieu de 220 x 90),
  graduee a 0 / 25 / 50 / 75 / 100 % avec la vraie valeur du reglage, courbe remplie, poignees qui s'eclairent au survol, glisser qui
  peint la courbe (les points sautes par un geste rapide sont remplis en ligne droite), lecture du point vise, ligne « valeur
  actuelle » (`value_reader` = `params`, rafraichie toutes les 100 ms), case « Actif » (la meme variable que `~`), formes de depart,
  outils **Invert** et **Fill 0-100** (`invert_points`, `stretch_points`), vitesse, Echap ferme. **Depuis #349 la fenetre est organisee par gestes** (Free loop / Bars loop / Phrase hit / On event, plus un bloc Audio mod), avec grille, nombre de points, copier-coller, bibliotheque et curseur de lecture : voir logo.md, « Fenetre courbe par gestes ». `capture()` ajoute la marque de
  version (`"v": 2`, voir logo.md, Automations). Test : `check_gui` (« fenetre de courbe: ... »).
  **Meme fenetre pour les panneaux d'audio2wave** (`gui_curve.install`, appele par `install_curve_skin`) : Live / Ridge / Sphere par le
  crochet de classe `AutomationManager.default_open_editor(manager, attr)` (accent du gestionnaire), Snap par
  `audio2wave_snap.CURVE_EDITOR_HOOK(root, state, attr)` (son editeur a lui, accent bleu) ; deux crochets ajoutes a la copie interne
  (notes dans `sources/audio2wave/VENDORED.md`, ligne dans `check_contract.py`). `CurveWindow` ne travaille que sur le dict d'etat de la
  courbe (le meme partout) et ne pose jamais `state["canvas"]` (l'ancien trace d'audio2wave n'y dessine pas) ; elle se redessine seule
  quand les points changent ailleurs (preset charge) et, sans `value_reader`, calcule la « valeur actuelle » depuis la courbe (horloge
  d'audio2wave). Leurs courbes couvraient deja toute la plage du curseur. Test : `check_curve_modes` (Live, Ridge, Snap).
  Le crochet d'habillage ci-dessous ne sert plus que si aucune fenetre n'est installee.
- **Fenetre « courbe »** (editeur d'audio2wave) : `install_curve_skin` affecte le crochet de classe
  `AutomationManager.default_on_editor_open(manager, fenetre, attr, canvas)`, appele une fois la fenetre construite (aussi pour les
  gestionnaires crees par les `build_gui` d'audio2wave) : `skin.zone` a l'accent du gestionnaire (violet pour le notre, bleu pour
  celui d'audio2wave), canvas sombre, `Label` remis au fond du panneau, `skin.apply`. Le bouton d'edition est `curve_label` (« ∿ » par
  defaut chez eux : plus de boucle qui le restyle ; `check_gl.py` compte les boutons `∿`).
- **Ascenseurs** (`skin.scrollbar`) : le `tk.Scrollbar` de Windows ignore les couleurs (rail gris clair + fleches, un bloc clair dans une
  fenetre sombre, vu sur la page, le panneau d'audio2wave et le panneau etendu) ; on prend un `ttk.Scrollbar` (theme `clam`, seul theme
  dont les couleurs se reglent) au style `Casual.Vertical.TScrollbar` : rail `BG`, poignee discrete, plus claire au survol, accent
  LIVE quand on la tient, 10 px, sans fleches. Meme interface (`set`, `command`, pack / grid), a utiliser pour tout nouvel ascenseur.
  Pas encore habille : la liste du Mode VJ de Snap (dialogue d'audio2wave, leur `tk.Scrollbar`), voir l'audit des accrochages.
- **Menus deroulants et selects** : c'est audio2wave qui rend le survol lisible (`common.readable_fg(accent)` dans `style_gui` et
  `style_option_menu`, a partir de l'accent pose par `set_gui_accent`) ; overlay n'a plus de style de menu (`skin.style_menu` et le correctif
  de `_render_field` supprimes). `apply_a2w_palette` passe `theme.FG` comme texte « sur accent » (`readable_fg` choisit alors du texte clair sur
  le bleu LIVE ; avec le quasi-noir `ON_ACCENT` il choisissait du noir, d'ou le « texte noir au survol » d'avant). Contraste mesure : texte
  `FG` sur `#3b82f6` = 3,0 (clair mais moyen : un bleu plus profond, `#2563eb`, donnerait ~5). `check_menu_style` + le test de la fenetre.
- **Boutons jamais colles** : `BTN_MARGIN` = 3 x 1 px transparents autour de l'image d'un bouton (a hauteur totale constante : la forme
  est plus basse d'autant), meme dans les conteneurs d'audio2wave qui n'ont pas d'espacement.
- `check_gl.py` (`check_skin`) : classe / texte / `invoke` conserves, neutre / accent / couleur propre, desactive et cache d'images,
  redimensionnement, radio / case / curseur / champ / liste / titre, idempotence, widget a image, deuxieme racine Tk, fichiers embarques
  dans le portable ; le reste de la suite (hauteur sous 700 px, info-bulles, mise en page, gates) verifie que rien n'a casse.

### Routage audio par effet : onglet « Routage » et pastilles (#198, [gui_routing.py](../../gui/gui_routing.py))

Moteur et reglages : `docs/fonctions/audio.md` (section Routage audio par effet). Deux endroits, UNE donnee (`rt_<id>`, `rg_<id>`) :
- **Pastille** (`Routing.pill`, `Routing.pill_after` pour une ligne posee par `param_slider`) a cote du curseur d'intensite de chaque effet (onglet Effets, colonne 3 ; couche logo dans « Effets sur le logo ») et de chaque reaction du logo (Pulsation, Tremblement, Contour lumineux de l'onglet Aura ; « Reaction audio » du halo, de la fonte, des cellules). **Pas de pastille** pour le motif du fond (colonne LIVE : la fenetre atteint deja 692 px sur 700 dans le pire cas, motif ouvert) ni pour respiration / teinte (grille serree des masters VJ) : ces lignes se reglent dans l'onglet Routage. Largeur fixe (`routing.PILL_CHARS` caracteres, police 9) : grise « Comme le fond » par defaut, a l'accent « Basses 80 % » quand la ligne est reglee, encore plus terne si l'effet est coupe ou sa reaction a 0 (`routing.line_enabled`). Clic = menu des sources par familles (Reglage, Niveaux, Bandes, Rythme, Structure : `SOURCE_FAMILIES`) + sous-menu Dosage (0 a 200 %). Dessinee par le module (`_noskin` : le skin en ferait un champ de liste).
- **Onglet Routage** (7e onglet OVERLAY, `Routing.build_tab`) : mini-spectre 20 Hz - 20 kHz (echelle log) qui surligne la plage de la ligne survolee ou dit « evenement, pas une bande » (kick, grilles...) ; puis Fond / Logo / Global : libelle, pastille (sans dosage), temoin de niveau (`s.status["routes_now"]`, rafraichi toutes les 250 ms par `ui_every("routage")`), curseur de dosage 0..2, bouton de remise a zero ; « Tout remettre » par zone. Strobe, foudre, noise : une ligne de texte (ils decident seuls).
- **Variables partagees** : `Routing.vars(rid)` reprend la variable deja liee dans `synced` (sinon la cree et la lie avec `bind_param`) : pastille et tableau editent la meme variable, et l'application d'une scene (qui ecrit `synced`) met les deux a jour.
- **Logo lie** : ses 4 effets du shader affichent « Suit le fond » (le moteur lit la ligne du fond) ; pastille et curseur de dosage desactives (`routing.follows_bg`) ; ses reactions (pulsation...) gardent leur ligne. Le grisage et « Suit le fond » suivent `fx_link`, `fx_on`, `bg_mode` (motif seulement pour flash / defilement / scintillement) au rafraichissement (250 ms).
- **Mini-spectre** : la source montree est celle que le moteur ecoute : la source resolue publiee (`routes_now`) pour une ligne en Auto, sinon la source de la ligne, ou celle de la couche (lie : celle du fond pour tout le logo ; globales : le son entier).
- **Auto map (#387)** : une rangee en haut de l'onglet, `[Auto map] [Undo] Seed [____]` et un voyant « N lines drawn » (largeur fixe). Un clic tire une source pour chaque ligne (`core/routing.py` : `automap(seed)`, tirage pondere par profil de lecture de la ligne : basses / aigus / kick / instant / global, table `AUTOMAP_WEIGHTS` a ajuster a l'oeil ; une source hors profil reste possible, poids `AUTOMAP_BASE_WEIGHT`). Meme graine = meme carte, mais **seule une graine TAPEE est rejouee** : la graine que l'appli ecrit elle-meme dans le champ apres un tirage n'est jamais relue au clic suivant (piege #391 : avant, le champ affichait la graine tiree, le clic suivant la relisait et redonnait la meme carte, donc « Auto map ne marche qu'une fois »). `Routing._seed_edited` (trace du champ) marque une saisie (frappe, collage, `set`), `_seed_typed` est remis a faux apres chaque tirage, `_seed_writing` protege l'ecriture de l'appli ; vide, illisible ou non retapee = graine neuve, affichee. Pour reproduire une carte, on retape sa graine. Plancher : au moins `AUTOMAP_MIN_SOURCES` (3) sources differentes, sinon nouveau tirage puis correction minimale. Les lignes du halo (defaut « Rien ») et les dosages (`rg_*`) ne changent pas ; ni `herite`, ni `auto`, ni `rien` ne sont tires. **Undo** (`Routing._undo`, 10 tirages au plus) rend la carte d'avant ; pas de « garder mes choix » (apres un premier tirage plus aucune ligne n'est au defaut). Ecrit par les variables Tk de la ligne : pastilles, scenes et presets suivent. Spec : `docs/plans/2026-12-15-routage-automap-387-design.md`. Tests : `check_routage_automap_pure`, `check_routage_automap_gui`.
`check_gl.py` : `check_routage_gui` (fenetre Tk isolee, `gui_routing.stub_context`) ; `check_gui` (onglets, pastilles des 8 effets liees au tableau ; l'onde de choc n'a plus de menu « Onde de choc sur » : sa pastille le remplace). **Non verifie** : lisibilite au videoprojecteur / en soiree.

### GUI (`--gui`, [gl_gui.py](../../gui/gl_gui.py))

**La partie Live n'est pas reecrite : c'est la fenetre de reglages d'`audio2wave_live.py`
(`build_gui`), importee du depot audio2wave comme dependance**, donc avec ses presets, ses
automations de courbes, ses info-bulles, son theme et toute evolution future de ce depot.
`gl_gui.run_gui()` :

1. appelle `live.build_gui(live_args, largeur, hauteur, status, restart_event, stop_event, finished_event, on_switch_mode=...,
   parent=host, embedded=True, compact=True, presets_first=True)` et garde le `common.GuiController` renvoye (`panel["ctrl"]`).
   Contrat (API hote de la copie interne) : `build_gui` mute les options `args` en place (un `apply()` par reglage,
   anti-rebond de 400 ms, ou `AUTO_RESTART_INTERVAL_S` = 2 s pour les automations), puis positionne `restart_event` ;
   `status["text"]` alimente sa ligne de statut ; `finished_event` ne ferme plus rien (`embedded`) ; pas de `mainloop()` (il est
   ici). Le **controleur** remplace tout ce qu'on faisait en fouillant leurs widgets : `capture_state()` (etat du panneau, automations
   comprises, valide d'abord la saisie en cours), `apply_state(dict)` (charge un etat comme un preset, rend les cles ignorees ; en live il
   relance aussi le producteur), `commit_pending()`, `widgets` (un widget nomme par attribut d'`args`) ;
2. le mise en page se fait par leurs options (`PANEL_OPTIONS` = `embedded`, `compact`, `presets_first`, conteneur dedie `parent=host`),
   puis `tidy_mode_gui(host, mode, widgets)` : titre de fenetre (« Reglages Live ») retire, titres de section
   (`widgets["section_titles"]`) en bandeaux, "Taille fenetre" renommee "Taille du rendu" et figee (`readonly`). Les grisages
   (`gui_gates`) et les aides de couleur (`gui_colors`) retrouvent leurs lignes par les **widgets nommes** (`bar_gap`, `averaging`,
   `colors`...) ; restent trouves par leur texte : boutons radio et cases (style, forme, halo...), crossover et gain de Snap (absents
   de `widgets`). Les boutons de bascule Live / Snap / Ridge sont **gardes** : voir "Modes Snap et Ridge" plus bas ;
3. fait le **pont** `restart_event` -> `ProducerManager` (`poll_bridge`, dans le fil tkinter
   toutes les 100 ms, donc apres que `apply()` a fini de muter `args`) : copie des options,
   `size` toujours remise a la taille du rendu (la texture video est fixee au lancement),
   aucun redemarrage si `producer_command()` est identique a celle du producteur courant
   (plein ecran seul, automation qui ne change rien), message du gestionnaire reecrit dans
   leur ligne de statut ;
4. accroche a droite, dans la meme fenetre, la partie OVERLAY : les **presets overlay** toujours visibles en haut
   (`preset_bar`), puis un `ttk.Notebook` en **onglets** (chaque curseur automatisable porte sa case `~` et son
   bouton de courbe dans une 3e colonne, sur la meme ligne) : *Fond* (**en tete de la partie LIVE** : un choix Audio2wave / Fond genere (`tab_fond`, hors du canvas) ; dessous, **exclusivement** l'un des deux, deux fenetres du meme canvas defilant (`host_item` = panneau d'audio2wave, `pattern_item` = `pattern_holder` avec presets fond + reglages), basculees par `show_bg` (`state` hidden / normal : le panneau masque n'est pas detruit, les scenes et les tests continuent de l'actionner) ; la taille du canvas ne depend pas du fond affiche (la fenetre ne saute pas) et `cap` en retire la hauteur de l'en-tete ; reglages du fond genere +
   reglages du motif), *Effets* (les 5 effets, intensite globale, sensibilite, effets propres au logo), *Logo*
   (source Image/Texte/Video, position, opacite), *Aura du logo* (halo holographique + reaction a l'audio :
   pulsation, tremblement, contour), *Fonte du logo* (fonte acide), *Cellules*, *Noise* (hasard sur les effets coches) ; **dans la partie VJ** (pas dans l'overlay) : onglet *Affichage* de l'espace de controle global du panneau etendu (le contenu `tab_aff` est construit avec la fenetre, parent = la barre, puis pose dans l'onglet par `pack(in_=...)` ; `toggle_aff(True)` ouvre le panneau sur cet onglet, `False` le referme) *Affichage et analyse* (entree d'analyse sounddevice, boutons plein ecran / sauver (les barres debug H et le rechargement des shaders R ne sont plus que des touches de la fenetre de rendu), automations, mesures bass/mid/high/beat et statut fps/logo/messages).
   **Hauteur** : la fenetre depassait la hauteur d'un ecran (deux colonnes empilees : 850 px au repos, plus de
   1100 px avec le motif ouvert + les effets du logo delies + le halo deplie). Les onglets l'ont ramenee a
   **648 px au repos et 653 px dans le pire cas** (1300-1380 px de large) ; elle est maintenant dictee par le
    panneau LIVE d'audio2wave (763 px a l'origine), dont on **resserre les marges** par leur option `compact=True` (6 / 2 / 4 px au
    lieu de 11 / 4 / 7, plus de boucle qui reecrit leurs `pady`). Le panneau d'audio2wave est dans un **canvas defilant** plafonne a 600 px
   (`LIVE_MAX_HEIGHT`, ascenseur + molette) : Snap (~950 px) et Ridge (~850 px) sont plus hauts que Live. `check_gl.py` verifie qu'elle reste sous 700 px. Pieges : (1) une cellule
   de grille qui s'etend sur plusieurs lignes (`rowspan`) etire les lignes voisines (la ligne 1 de la fenetre a
   maintenant trois cellules sans `rowspan` : panneau d'audio2wave | trait | partie OVERLAY) ; (2) `ttk.Notebook` ne prend pas le theme sombre tout seul (`theme_use("clam")` + couleurs
   des onglets, filets clairs a neutraliser `bordercolor/lightcolor/darkcolor`) ; (3) un widget d'un onglet
   non affiche ne recoit pas les evenements clavier : les tests selectionnent l'onglet Logo avant de taper du texte.
   **Fenetre agrandie au lancement** (`reveal` de `run_gui` : `gl_gui.maximize`, etat « zoomed » de Windows, barre des taches visible ; `CASUAL_NO_MAXIMIZE=1` le coupe, `check_gl.py` le pose : les tests mesurent la fenetre a sa taille naturelle). Agrandie, elle garde sa taille : `set_expanded`, la poignee du panneau et la taille gardee pendant le VJ ne lui imposent plus de geometrie (`is_maximized` ; Windows l'ignorait deja, la garde sert ailleurs). `check_gl.py` : `gui_zoom_steps`. **Fenetre redimensionnable et adaptative** (`resizable(True, True)`, minimum `MIN_WIN_W` x `MIN_WIN_H` = 940 x 420 ;
   elle etait figee par un `root.resizable(False, False)` herite de `build_gui` d'audio2wave). Tout le contenu est dans
   une **page** (`page`, un frame dans `page_canvas`, avec son ascenseur et la molette) : rien n'est jamais coupe, et
   la page prend au moins la hauteur de son contenu. Trois etats, choisis par la largeur du canvas (`set_layout`,
   `on_page_config`) : (1) **large** (>= `layout["wide_need"]`, la largeur naturelle cote a cote mesuree a l'ouverture) :
   LIVE | trait | OVERLAY, la hauteur et la largeur en plus vont aux panneaux (colonne OVERLAY et ligne 1 ont un poids) ;
   (2) **moyenne** : bandeau LIVE, panneau d'audio2wave a sa hauteur naturelle, bandeau OVERLAY, partie OVERLAY a toute
   la largeur ; (3) **basse** : meme chose, avec l'ascenseur de la page. En mode large le panneau d'audio2wave garde
   son propre ascenseur (`cap_now`, 600 px au depart) ; empile il n'a plus de plafond et c'est la page qui defile.
   **Cote a cote la page ne defile pas** : LIVE (canvas d'audio2wave) et OVERLAY (`right_cv` / `right_bar`, la colonne `right` est dans un canvas defilant, `right_wrap` est ce qui est place dans la grille) ont chacun leur ascenseur et se partagent la hauteur de la fenetre ; empilee, c'est la page qui defile. La molette defile ce qui est sous la souris (`under(widget, conteneur)`, test exact du chemin Tk), **Maj + molette = defilement horizontal** (bande des scenes, liste du panneau etendu).
   Pieges : la taille **voulue** du canvas de page suit celle du contenu (sinon `root.winfo_reqheight()` ne bouge plus et la
   fenetre ne s'ouvre pas a la bonne taille) ; changer de mise en page change les tailles voulues, d'ou un deuxieme
   passage de `on_page_config` (`after_idle`), sans quoi la page garde la hauteur de l'etat precedent (vu : 1250 px de
   haut en revenant en large).
   **Taille voulue de la page surveillee** (`watch_page`, 300 ms) : ouvrir « Affichage et analyse » (ou un onglet plus haut) change la taille VOULUE de la page sans changer sa taille, donc aucun `<Configure>` : l'ascenseur et la zone de defilement restaient figes (contenu coupe, plus defilable en fenetre agrandie). `on_page_config` est rappelee des que la taille voulue change.
   Le bouton « Plein ecran » de « Affichage et analyse » demande un ETAT (`fullscreen=0|1` selon `s.window.fullscreen`), comme la case : refuse sur l'ecran des reglages avec un message au lieu de les recouvrir ; seule la touche F de la fenetre de rendu bascule sans garde.
   Les curseurs de casual-overlay (`compact_scale`) affichent leur valeur a COTE et non au-dessus (-22 px par ligne).
   **Reponse en puissance (#260)** : `compact_scale` / `add_slider` / `param_slider` acceptent `curve` (1 = lineaire, comme avant). Avec `curve` = 2 la valeur est
   `bas + (haut - bas) x position^2` : le `Scale` Tk manipule une position 0..1 (variable `pos_var`, aussi posee sur le cadre du curseur), synchronisee dans les
   deux sens avec la variable de VALEUR liee au reglage (`bind_param` : automation, scenes, presets, Randomizer et telecommande ne voient rien), avec un drapeau
   contre la reentrance (la valeur n'est pas re-arrondie quand elle vient de l'exterieur). Conversions pures et bornees : `core/response.py` (`to_value`, `to_pos`).
   Pour les reglages dont l'usage tient dans le bas de la plage : le halo (intensite, portee, deformation, poussiere, irregularite) ; la plage et les valeurs
   sauvees ne changent pas.
- **Presets en tete de chaque bloc** : presets overlay (`preset_bar`), presets fond (haut du fond genere) et presets d'audio2wave
  (`presets_first=True` de leur `build_gui` : le bloc `PRESETS ...`, `Charger`, `Sauvegarder sous` et `Mode VJ` de Snap passent sous
  le titre, la ligne de statut reste en bas ; c'est `common.move_rows_to_top`, sur des numeros de lignes enregistres, plus un
  deplacement par texte de libelle). `check_gl.py` (`presets_top_state` : les presets viennent avant SOURCE, tout en haut).
- **Info-bulles dans la fenetre** : `live.Tooltip` (audio2wave, aussi pour Snap, Ridge et nos panneaux) mesure l'info-bulle puis la garde
  dans la fenetre de reglages (decalee a gauche si elle depasse a droite, au-dessus du widget si elle depasse en bas) : c'est
  audio2wave qui le fait (avant, `install_tooltip_clamp` remplacait sa methode `_show` ; supprime, comme `tooltip_position`).
  `check_gl.py` (`tooltip_violations`) survole chaque widget qui porte une info-bulle et verifie qu'elle est dans la fenetre (large, 940 px, 420 px de haut, panneau etendu, panneau Snap). Seuil de la mise en page empilee
  (`layout["wide_need"]`) : sans la largeur de l'ascenseur du panneau d'audio2wave, qui apparait ou disparait selon la hauteur (une
  fenetre a sa taille naturelle sans ascenseur passait en empile ; course avec la minuterie `settled`, vue par le test de taille VJ).
- **Structure visible** : deux grandes parties, LIVE (titre bleu, fenetre d'audio2wave) et OVERLAY
  (bandeau violet), separees par un trait violet de 3 px ; le titre d'audio2wave est retire de la ligne 0
  pour y poser les bandeaux. Toutes les sections sont des **bandeaux** (`style_band`, fond `GUI_PANEL_BG`, texte
  gras colore) : ceux d'audio2wave (SOURCE, SPECTRE, COULEURS, SORTIE, PRESETS -> "PRESETS LIVE") sont
  restyles par `tidy_mode_gui`, les notres par `add_section_title`. Le bloc "Motif genere" doit etre pose
  avec `sticky="new"` + `columnconfigure(2, weight=1)` pour que son bandeau prenne toute la largeur.
  Le halo holographique n'est plus replie (il a son onglet).

- **Modes Snap et Ridge** ([py_modes.py](../../gui/py_modes.py), `activate_mode` / `build_window` dans gl_gui.py) : les boutons
  Live / Snap / Ridge d'audio2wave changent la **source du fond**, sans nouvelle fenetre et sans modifier
  audio2wave (leurs `build_gui` appellent `on_switch_mode`, qu'on branche). Snap et Ridge dessinent leurs images
  en Python : avec l'API hote d'audio2wave on les lance **sans fenetre ni ffplay** : `parse_args(argv)` (`make_args`) construit leurs
  options, `start_headless(args, size=..., frame_sink=f, status=...)` ouvre la capture micro (ffmpeg dshow, comme leur `run_app`) et leur
  fil de rendu, et chaque image va dans un `PushStream` (derniere gagne, aucune image melangee) lu par un `FrameReader` normal.
  `PyModeSource` = un mode en marche (**repli** depuis que Snap et Ridge sont dessines en GL : voir `engine/native_modes.py` juste apres ; actif avec
  `CASUAL_MODES_PYTHON=1` ou sans numpy / moderngl). Plus de remplacement de leur module `subprocess` ni d'echange de `sys.argv`. Les tests mettent un
  faux micro dans le module `subprocess` de snap / ridge (`check_gl.fake_microphone`, test seulement) et verifient qu'aucun ffplay
  n'est lance.
  - Le fil GL relit `s.reader` a chaque image : changer de mode = changer `s.reader` (flux Live du
    `ProducerManager`, ou flux du `PyModeSource`). **Live est suspendu** pendant Snap/Ridge
    (`ProducerManager.suspend()` arrete ffmpeg, `resume(args)` le relance en doux au retour) ; l'arret d'un mode
    Python ferme son flux (le `run()` s'arrete a sa prochaine ecriture) puis se termine en arriere-plan.
  - **Seul le panneau d'audio2wave est reconstruit a chaque bascule** (`swap_live_panel`, appelee par `request_mode` ; `build_window` n'est appelee qu'une fois, a l'ouverture) : l'etat vit dans `s.params` (reglages overlay, `_automation` copie avant la
    reconstruction), les widgets le relisent a leur creation ; les `root.after` de la fenetre passent par
    `after()` qui s'arrete tout seul (`alive`). Les options de chaque mode sont gardees (`s.mode_args`) : revenir
    a Snap retrouve ses reglages. L'entree audio suit d'un mode a l'autre.
  - Le panneau du mode est construit dans un `tk.Frame` dedie pose dans un canvas (`parent=host` de leur `build_gui`, avec `embedded` : pas
    de titre, de redimensionnement ni de `protocol`, et la fenetre n'est jamais detruite par eux). Leur `refresh()` ne ferme rien en
    mode `embedded` ; on leur donne quand meme un evenement jamais positionne pour Snap/Ridge, et c'est notre `refresh()` qui ferme la
    fenetre quand `s.finished_event` l'est.
  - **Plus de visionneur a fermer** : `run()` / `start_headless()` d'audio2wave envoient chaque image a `frame_sink(frame, size)` (un
    `FrameSinkViewer` dans leur code remplace ffplay) ; `--fullscreen` n'agit plus, la taille se pilote par `args.size`. Une image d'une
    autre taille que le rendu est ignoree (`PyModeSource._sink`), jamais de decalage ; seul `PyModeSource.stop()` ferme le flux. La
    frame recue est le tampon de travail de `run()` : `PushStream.write` la copie. Le champ taille et la case Plein ecran de Snap/Ridge
    sont figes dans la GUI. (Ancien piege, disparu avec le faux `ffplay` : fermer un visionneur fermait le flux, fond noir apres le
    preset `club`.)
  - Presets : chaque mode a ses presets (`live_presets.json`, `snap_presets.json`, `ridge_presets.json` dans
    `~/.audio2wave/`, memes fichiers que dans audio2wave), section "PRESETS LIVE / SNAP / RIDGE". Ridge exige
    une entree audio (refus avec message sinon) ; Snap sans entree attend qu'on en choisisse une.
  - **Snap et Ridge dessines en GL** (`engine/native_modes.py`, `gl_shaders/mode_pencil.frag`, `mode_bars.frag`, `mode_ridge.frag` ; par defaut quand
    numpy et moderngl sont la, **meme en `--synthetic`**, sans ffmpeg ni ffplay ni micro supplementaire) : l'ANALYSE reste celle d'audio2wave (`pencil_heights`,
    `detect_kicks`, `render_ridge_line`, `resolve_gain`, `RidgeGain`... appelees telles quelles sur le PCM du tampon `session.audio.ring`, mono) mais le DESSIN est un
    shader : une photo (a chaque `args.interval`, calee sur l'horloge) devient des tableaux de hauteurs de colonnes envoyes en texture (R32F), et la revelation colonne
    par colonne qui occupait tout l'intervalle n'est qu'un reglage anime (`u_drawn`, calcule sur l'horloge de la photo : `t0` -> `t1` = l'echeance). `NativeModeSource`
    (fil d'analyse + pont) a les memes attributs que `PyModeSource` (`args`, `status`, `stop_event`, `finished_event`, `capture_state` = `RingCapture` pour le bouton
    « Mesurer », `module`) ; `render(ctx, now)` est appele par le fil GL (`engine.projection.loop`) et rend la texture du fond, que `Renderer.mode_tex` met a la place de
    `video_tex` (fond « video » du VJ prioritaire) ; les ressources GL (`ModeGL`) se creent dans le fil GL et se refont si le contexte change (projection fermee puis
    rouverte). **Verifie pixel a pixel** : pencil (trait, `--wave`, halo des kicks, trait epais / couleurs, video interieure et exterieure, revelation progressive) et Ridge
    (6 lignes de suite : decalage, occultation, trait) = EXACTEMENT les memes pixels que `compose_pencil` / `paint_ridge_line` (ecart <= 1 niveau) ; simple et rekordbox
    (barres de `showwavespic` : `bar_scale` = lin / log10(1 + 32767 a) / log10(32768) / racine carree / racine cubique, crete ou moyenne de |x| par colonne, agrandissement au
    plus proche voisin centre sur le pixel, passe-bas du rekordbox refaits en numpy a 24 dB/octave, sans phase) comparees a ffmpeg : 0,4 a 3 % de pixels differents, des
    bords a un pixel. Les roundings d'audio2wave (`round()` pair) sont faits cote Python (rangees 5 / 6 des donnees) pour que les halos soient identiques. Videos `--video` /
    `--video2` : `BgVideo` (cover) -> textures `u_vid` / `u_vid_out`. Changer l'entree dans le panneau du mode fait suivre l'analyse (`_follow_device`, meme nom,
    comparaison par prefixe). `--stereo` / `--split-channels` : sans objet (tampon mono) ; l'image du mode n'est plus codee en 8 bits RGB par le tube, mais le
    rendu final passe de toute facon par le post-traitement du fond.
  - Limites : la case "Plein ecran" de Snap/Ridge n'existe pas (c'est notre fenetre GL qui gere l'affichage) ; le Mode VJ
    d'audio2wave (enchainement de presets) n'est pas verifie ici ; le repli Python (`PyModeSource`) ouvre le micro une fois de plus (ffmpeg dshow).
- **Mode Sphere** (`engine/sphere_mode.py`, `gl_shaders/mode_sphere.vert` / `.frag`, `sources/audio2wave/audio2wave_sphere.py` : options, presets, fenetre de reglages ; bouton « Sphere » a cote de Live / Snap / Ridge) : le spectre du son projete sur une sphere
  vue de face. **Les frequences partent du centre** (graves au milieu, aigus vers le bord ; la face arriere repete la face avant) et poussent la surface vers l'exterieur ; l'**angle autour du centre decale l'historique** (`history` secondes reparties
  sur le tour : relief en spirale, 0 = anneaux identiques). **La taille de la sphere suit l'intensite du morceau** (`size_react`, `SpectrumTracker.scale` : niveau RMS rapporte au plus fort niveau recent, oubli lent, attaque 0,15 s / relachement 0,7 s ;
  0 = taille fixe) et pulse sur les graves (`pulse`). Trois **sous-options de style** (`style`) : `wire` (fil de fer, additif), `surface` (eclairee, ombrage plat, tests de profondeur), `points` (nuage). Camera fixe (`tilt`, `spin` = 0 par defaut). **Curseur « Forme »** (`shape` 0..5, automatisable : une courbe fait morpher toute seule) : sphere, tore, noeud de trefle, ressort enroule, fleur (superformule de Gielis), bouteille de Klein ; entre deux valeurs les formes se melangent (fondu). Une forme = un point central Q + un decalage O (`shape_at` dans `mode_sphere.vert`), le relief grossit O ; la bande de frequences et l'historique ne dependent que de (azimut, angle depuis le centre), jamais de la forme.
  Dessin GL seulement (pas de repli Python : sans numpy / moderngl le mode est refuse avec un message). Pas de fil d'analyse : `SphereSource.render` (fil GL) lit 2048 echantillons du tampon (`session.audio.ring`), FFT, bandes logarithmiques
  (`bands`, 40 Hz - 12 kHz, compensation de la pente du spectre 4,5 dB / octave, dynamique `db_range` relative au plus fort niveau recent, silence = aucun relief), lissage (`smooth`), historique de 128 lignes (une par 1/60 s) en texture R32F lue par
  le sommet. Meme interface que `NativeModeSource` (dont elle herite), donc `activate_mode` / `build_live_panel` / scenes (`mode` = `sphere`) / presets (`sphere_presets.json`, `preset_registry.MODES`) la traitent comme Snap et Ridge.
  Dans les modes du Full Randomizer (`randomizer.A2W_MODES` : tout nouveau mode d'audio2wave s'y ajoute, avec la case de `gui_panel` ; un set deja enregistre ne coche pas Sphere tout seul ; sans numpy / moderngl `random_scene` ne le tire pas). Ecarts a l'origine d'audio2wave : `sources/audio2wave/VENDORED.md`. `check_gl.py` : `check_sphere_mode` (bandes, silence, taille qui suit l'intensite, trois styles, bascule, presets, fenetre).
- **Reglages incompatibles grises** ([gui_gates.py](../../gui/gui_gates.py)) : un reglage sans objet dans le mode ou l'etat
  courant est **grise** (jamais retire : la disposition ne bouge pas et on voit qu'il existe). Pour les panneaux
  d'audio2wave (sans option dediee dans leur code) : `install_mode_gates` retrouve les widgets par leur texte et
  suit leurs variables Tk par une **trace Tcl** (`trace add variable`) ; surtout pas `tk.StringVar(name=...)`, dont
  le ramasse-miettes detruirait la variable d'audio2wave. Regles : Live radio -> Forme, Lissage, Echelle des
  frequences, Espace entre barres ; analyzer en ligne -> Espace entre barres ; Snap pencil -> Echelle, Filtre
  colonne, Crossover ; Snap autre style -> trait, sinusoide, halo des kicks, videos (+ "Temps reel" et "Rayon du
  halo" sans halo coche, oscillations sans sinusoide) ; Snap hors rekordbox -> Crossover ; Snap/Ridge en gain
  automatique -> Gain manuel. Chez nous (`Gates`) : curseurs du halo / de la fonte / des cellules tant que l'effet
  est coupe ; palette du fond (couleurs 1/2 et angle seulement en Duo, rien en Banc de test).
  Un widget vise par plusieurs regles n'est actif que si **toutes** sont satisfaites, et son etat d'origine
  (champ deja en lecture seule) est restaure, pas ecrase. Piege corrige au passage : la taille du rendu etait figee
  en rendant en lecture seule tous les champs de 6 caracteres, ce qui figeait aussi le **crossover de Snap** ;
  on cible maintenant la ligne "Taille du rendu". Un test qui detruit une fenetre d'audio2wave doit laisser tourner
  leur `refresh()` apres `finished_event.set()` (sinon bruit Tcl, ou boucle d'evenements sans fin).
- **Aides a la saisie des couleurs** ([gui_colors.py](../../gui/gui_colors.py)) : les champs texte de couleur d'audio2wave
  ("Couleurs", "Couleur de fond" ; "Couleur du trait" de Ridge) gardent leur champ mais gagnent, dans la meme cellule
  de la grille, une **pastille par couleur** (un clic ouvre le selecteur et remplace CETTE couleur, ecrite en
  `0xRRGGBB`), un **menu de 14 couleurs nommees** (remplace la premiere) et un **"+"** pour ajouter une couleur
  aux champs qui en acceptent plusieurs ("Couleurs" de Live et de Snap/rekordbox). Les pastilles suivent le champ
  par une trace Tcl (taper, charger un preset, choisir une couleur). Nos propres champs (`color_row`) avaient deja
  leur selecteur. Pieges : le champ est **re-grille dans un conteneur** (`entry.grid(in_=box)`) et doit etre remonte
  (`tkraise(box)`), sinon le conteneur le cache ; Snap et Ridge n'appliquent leur champ que sur Entree / perte de
  focus, d'ou `focus_force()` + `<Return>` simules apres un choix (Tk ne livre un evenement clavier qu'a la fenetre
  qui a le focus) ; un nom que PIL ne connait pas donne une pastille grise "?" (le champ reste valide pour ffmpeg).
- **Case "Plein ecran"** de leur fenetre : `args.fullscreen` change -> commande
  `fullscreen=0|1` envoyee au fil GL (`Session.commands`), sans redemarrer ffmpeg. La
  touche F de la fenetre GL ne remet pas la case a jour (sens unique).
- **Presets live (audio2wave)** : deja presents dans la fenetre d'audio2wave integree (section "PRESETS",
  rebaptisee "PRESETS LIVE"), partages avec le depot audio2wave (memes fichiers, `USER_PRESETS_PATH`) ; ils
  ne contiennent que les options live + automations des reglages live. Aucun code de notre cote.
- **Presets overlay et presets fond** (deux jeux **decorreles**, comme les deux parties de la GUI) : `OVERLAY_PRESETS`
  (`OVERLAY_PRESETS_PATH` = `~/.audio2wave/overlay_presets.json`) = logo, effets, halo, fonte, cellules, automations
  non `bg_` ; `BACKGROUND_PRESETS` (`BACKGROUND_PRESETS_PATH` = `~/.audio2wave/background_presets.json`) = cles `bg_*`
  (`BG_KEYS`) + automations `bg_*` (`BG_AUTOMATION_KEYS`). `capture_overlay` / `capture_background` fabriquent un preset,
  `overlay_preset_values` / `background_preset_values` le rendent applicable : un preset overlay **ignore** toute cle
  `bg_*` (meme dans un ancien fichier) et garde le fond courant, un preset de fond ne change que `bg_*`
  (`_split_automation` fusionne les automations de chaque cote). Memes gestes dans l'interface (`make_preset_bar`
  dans gl_gui.py, une fois pour la partie OVERLAY, une fois dans le bloc Fond de la partie LIVE) : menu qui applique,
  Mettre a jour, Supprimer avec `live.confirm_dialog`, Sauvegarder sous, Restaurer. **Tout est modifiable** : la classe
  `PresetBook` (core/params.py) ne connait qu'UN preset integre, `default` (vide), toujours present et **toujours en tete** (le supprimer le remet a sa version d'origine) ;
  tous les autres sont des presets d'utilisateur traites pareil (mettre a jour, supprimer). Plus de `sobre` / `neon` / `chaos` integres, plus de bouton Restaurer ; ceux deja ecrits dans le fichier restent.
  **Rangement** (`make_preset_bar`, une fois pour l'overlay, une fois pour le fond) : un nom `dossier/nom` (un seul niveau, minuscules) range le preset dans un sous-menu ; **favoris** (bouton ☆ / ★, cle reservee `_favorites` du fichier)
  et **derniers charges** (`_recent`) en tete du menu ; champ **Chercher** (liste plate des noms qui contiennent le texte) ; `core.params.menu_layout` est la mise en forme pure. Les cles du fichier qui commencent par `_` ne sont jamais des presets.
  **Indicateur « modifie »** : `base["snap"]` = la capture que donnerait le preset choisi ; toutes les 600 ms `check_modified` la compare a l'etat courant (`core.params.differs_from` : ignore les reglages que les automations allumees font bouger et le bruit d'arrondi) ;
  « ● modifie » + bouton **Revenir** (recharge le preset). Une scene retient les noms des presets overlay / fond (`scene["presets"]`) et les reaffiche au chargement (`select`), la comparaison dit alors si l'etat de la scene s'en ecarte. Charger = valeurs validees par `coerce_params`
  puis `sync_widgets()`. Les integres sont partiels et ne touchent pas aux automations sauf si le preset en contient ;
  un preset utilisateur les contient toujours. Les tests utilisent des fichiers temporaires
  (`gl.OVERLAY_PRESETS_PATH` / `gl.BACKGROUND_PRESETS_PATH` remplaces le temps de `run_gui`), jamais ceux de l'utilisateur.
  **Piege (vu en ecrivant ces tests)** : `Gates` grise des groupes de curseurs en reconfigurant leur `state`, et Tk rend
  alors a un `Scale` la valeur perimee de sa variable, qui reecrit `params` par la trace : charger un preset restaurait
  l'ancienne valeur d'un curseur. `Gates._apply` ne reconfigure que si l'etat change et reprend la valeur de la variable,
  et `sync_widgets` part d'un instantane, passe deux fois et le remet dans `params`.
- Trois sauvegardes distinctes : presets live, presets overlay, et `gl_params.json` (touche P / bouton
  "Sauver reglages", reglages courants recharges au lancement).
- **Reglages logo / effets / fond motif / sensibilite** : `params` (dict), effet immediat.
  `--logo`, `--text`, `--logo-scale`, `--logo-pos`, `--sensitivity`, `--background` l'emportent sur les
  valeurs sauvees.
- **`ProducerManager`** (dans audio2wave_gl.py) possede le producteur et son `FrameReader` et
  reprend le principe du redemarrage "doux" d'audio2wave_live : nouveau producteur lance a
  cote, **chauffe** (frames ENTIERES lues et jetees pendant `producer_warmup_seconds`, sinon
  ffmpeg bloque sur un pipe plein et sa moyenne `--averaging` ne converge pas), puis
  `FrameReader.switch_stream()` : le lecteur finit l'ancien flux, jette sa frame partielle et
  repart sur le nouveau ; l'ancien producteur est termine ensuite. Si le nouveau meurt
  pendant la chauffe, l'ancien reste et le statut l'indique. Les demandes rapprochees sont
  fusionnees. Mesure avec le vrai ffmpeg/micro : changement de style analyzer -> radio,
  plus grand trou dans le flux video 63 ms (~2 frames), aucun ffmpeg residuel. La fenetre GL
  n'est jamais touchee.
- **Sans `-d`, le micro du PC est choisi d'office** (`main`) : `pick_default_device()` (pure) prend l'entree
  DirectShow qui correspond a l'entree par defaut de Windows (`system_default_input_name()`, sounddevice ; noms
  tronques a 31 caracteres cote DirectShow, d'ou la comparaison par prefixe), sinon un nom de micro evident, en
  ecartant mixage stereo / boucles / cables virtuels (`NOT_A_MIC`). Fonctionne donc sur n'importe quel PC, `--dry-run`
  compris ; `-d` l'emporte. `NoDeviceManager` ne sert plus que si aucune entree n'existe : le fond demarre alors au
  premier choix d'entree dans leur menu. En `--synthetic`, leur GUI s'affiche mais ses reglages sont
  ignores (message dans leur statut).
- La resolution du rendu ffmpeg (`--render-size`) n'est pas reglable dans la GUI.

- **Piege (modales)** : `a2w` (palette d'audio2wave) n'est pas un nom du module `gl_gui`, seulement un import local de `build_window` : une
  modale de niveau module (`choice_dialog`, `keep_dialog`) qui l'utilise doit faire `import audio2wave as a2w` elle-meme. `choice_dialog`
  plantait ainsi sans qu'aucun test le voie (ils remplacent les dialogues par `scene_ui`) ; `check_dialogs` ouvre les vraies modales.
- **Barre des scenes compacte** (#327, spec `docs/plans/2026-12-09-barre-scenes-etroite-327-design.md`) : en demi-ecran (960 px, la fenetre ne descend pas sous
  `MIN_WIN_W` = 940) la bande des touches de scene, posee en dernier, ne recevait presque plus rien. La barre reste sur UNE ligne mais ses elements fixes sont
  raccourcis : plus de titre « SCENES » (etiquette non cliquable), bouton de projection `▶ Projeter` / `■ Arreter` (`proj_text`, `skin.PRIMARY`), voyant de kick
  `● 128 BPM` avec `▼` (cassure) / `▲` (montee) a la place des mots, nom du set tronque a 12 caracteres, et UN menu `≡` (Etendre / Reduire le panneau, puis les
  reglages du VJ) a la place des deux boutons « reglages VJ » et « Etendre ». Mesure : la bande passe a ~359 px a 960 px de large (`gui_bar_etroite_steps`, seuil
  300 px). Partie 2 de #327 : la Bibliotheque a son bouton `Bibliotheque ◀ / ▶` (barre des lignes cochees du panneau etendu), mais il etait pose en DERNIER dans le `pack` de
  la barre : en fenetre etroite (960 px : bouton a x = 1218) les autres boutons le repoussaient hors de la fenetre et la bibliotheque ne se repliait plus. Il est maintenant
  pose en premier (`build_selbar`, premier arrive = premier servi : meme regle que les boutons du VJ dans la barre des scenes) ; test `gui_lib_btn_steps`. Les autres
  portions a pouvoir replier ne sont pas definies (a decider avec l'utilisateur).

## Noms affiches en anglais (#269, `core/labels.py`)

- **Les NOMS de l'interface** (onglets, curseurs, boutons, titres, noms d'effets des voyants) sont en anglais technique : Wobble, Ripple, Chroma, Trails, Warp, Pixelate, Symmetry, Hue cycle, Pulse, Lightning, Lock, Panic, Routing, Sound / Look / Recall / Display, Background, Build-up, Acid melt, Cells, Logo aura, Holo halo, Stage mode, Brain, Coral (ex-Labyrinthe), Noise field (ex-Stochastique). **Les infobulles et les messages restent en francais** (traduction complete reportee).
- Table unique : `core/labels.py` (`RENAMED` : cle, nom affiche, anciens noms ; `label(cle)`). Dans les modules : `from core.labels import label as ui_name` puis `ui_name("fx.wobble")`. **Un nouveau nom affiche = une ligne dans `RENAMED`**, jamais une chaine ecrite en dur.
- **Blocs Noise field et Coral** : leurs noms de curseurs, de listes et de cases (`nf.*`, `coral.*`), les noms des palettes (`Rainbow`, `Test bench`) et les noms des courbes d'automation (`Noise field: dot size`, `Coral: layer offset`, helper `coral()` de `core/automation.py`) viennent de la table. Les valeurs des listes (Aucune, Cercles, Droit...), le nom des champs du Noise field (`core/sto_fields.py`) et les infobulles restent en francais. Les gates de `gl_gui.py` et les tests retrouvent une ligne par son nom affiche : renommer = changer la table, rien d'autre.
- **Ne change pas** : cles de reglages (`holo_wobble`, `sto_*`), valeurs enregistrees (`labyrinthe`, `stochastique`, `foudre` : seules leurs etiquettes changent), scenes / presets sauves.
- Test : `check_labels_pure` (cles uniques, cle inconnue = `KeyError`, aucun ancien nom francais comme libelle entier dans `gui/` et les textes de `core/`). Les icones (`icons.py`) sont cherchees par le texte du libelle en minuscules : renommer un libelle = renommer sa cle d'icone.
- La palette Ctrl+K garde des mots-cles francais (`panique`, `verrou`, `montee`) : on retrouve une commande avec l'ancien mot.
- Non verifie (a l'oeil, projecteur) : largeur reelle de chaque mot anglais. « Planche » et « Ambiance » n'apparaissent pas dans l'interface : non renommes. Les mots courants (Scene, Set, Overlay, Rec, Live, Look, Masters) sont inchanges.
- **Deuxieme vague (#406)** : le vocabulaire technique des sources audio (`core/audio_layers.py` `LABELS`), du routage (familles Setting / Levels / Bands / Rhythm, pastilles `Like background`, `Like logo`, `All sound`, `core/routing.py`) et des noms de courbes (`core/automation.py` : Gradient angle, Glow, Halo: warp, Wobble intensity...) est en anglais ; ainsi que les libelles propres a notre interface (Acid edge, Cell size, Letter wave, Letter fill, Text color, Color 1 / 2, Gradient angle, Tile size, Irregularity, Sweep duration...). Les valeurs et les cles enregistrees ne changent pas (une scene d'avant se recharge a l'identique), les infobulles et les messages restent en francais. **Ne pas renommer les libelles d'audio2wave** (Gain automatique, Epaisseur du trait, Halo sur les kicks, Taille fenetre...) : leur fenetre reste en francais et nos grisages les cherchent par ce texte (`gui_gates`). Reste a traduire (suite de #406) : les noms des symetries (`SYM_GROUPS`), les valeurs de liste generiques (Aucune, Cercles, Droit...) et les libelles partages avec des textes en francais (Texte, Mesure, Temps).

## Effets sur le fond / sur le logo, deux reperes de couleur (#343)

- Dans l'onglet Effets de l'overlay, les deux parties sont **« Effets sur le fond »** (violet, `theme.PART_BG`) et **« Effets sur le logo »** (ambre, `theme.PART_LOGO`, precedee d'un trait ambre de 2 px) : on les distingue sans lire. `add_separator(zone, titre, couleur)` / `add_section_title` prennent la couleur du repere.
- Test : `x_fx_parts` (deux titres, deux couleurs differentes).

## Libelles complets et largeur de l'espace de controle (#347)

- Les noms anglais de #269 sont plus longs que les anciens : le nom des curseurs de l'espace de controle (`gui_vj.py`, colonne de 12 caracteres, avant 9) ne rogne plus « Background » ni « Breath overlay ». **Regle** : un libelle a largeur fixe doit tenir ; le test `x_clipped347` mesure chaque libelle (police et largeur reelles) dans les six onglets et echoue au moindre rognage.
- **Poignee sur le bord gauche de l'espace de controle** (Masters, Live, Sound...), comme celle de la bibliotheque : glisser vers la gauche l'elargit (la liste du set garde 320 px), vers la droite le retrecit jusqu'a sa largeur naturelle (`BrainPanel.slot_min`, qui ne fait que grandir). Largeur retenue dans `master_w` (portee `device`, 0 = naturelle). Test : `x_master_w347`.

## Marge de l'ascenseur des zones defilantes (#351)

- L'ascenseur de `skin.scroll_area` se pose **par-dessus** le bord droit (rien ne s'elargit) : le contenu doit lui laisser sa place, sinon les valeurs alignees a droite (« 1.5 s », « aucun ») passent dessous et sont coupees (vu dans l'onglet Look). Quand l'ascenseur est la, le cadre interieur perd `SCROLL_WIDTH + 2` px de large (`fit_width`) ; sans ascenseur, il prend toute la largeur comme avant.
- Test : `check_scrollbar` (« zone defilante (#351) » : le contenu s'arrete avant l'ascenseur).

## Vignettes de la liste « Type » du halo : en gros plan (#361)

- Les deux listes a vignettes (« Champ » du Noise field, « Type » du halo) ont la meme taille de vignette (48 x 27) **et la meme largeur de menu (168 px)**. Celle du halo etait illisible parce que le halo n'occupait que 5 a 11 % du cadre (un petit logo sur un grand fond sombre) alors que les textures du Noise field le remplissent.
- `tools/make_halo_icons.py` rend maintenant le sujet plus grand (`SUBJECT_SCALE = 0.46`) et ne garde que le centre du rendu (`CROP = 0.74`) : le halo remplit 18 a 66 % de la vignette. Relancer le script apres tout changement du rendu d'un type ; `--planche` ecrit la planche agrandie pour juger a l'oeil.
- Test : `check_icons` (« listes a vignettes (#361) » : chaque vignette remplit au moins 15 % du cadre, menus de meme largeur).

## Curseurs : fader metal sur Canvas (#403, `gui/faderscale.py`, `core/faderscale.py`)

Les curseurs ne sont plus des `tk.Scale` : `FaderScale(tk.Canvas)` dessine une plaque en relief, une rainure creusee, un capuchon a quatre bandes avec un trait central a la couleur de la zone (`skin.accent_for`), un repere du defaut qui s'allume quand la valeur y est, et un afficheur « verre fume » (`#161a25`, jamais de noir pur) avec un voyant d'automation. Les constantes sont `FADER_*` de `theme.py` ; la plaque fait `FADER_H` = 24 px.
- **Meme interface que `tk.Scale`** (from_, to, resolution, orient, variable, length, showvalue, command, state, get / set / configure / cget, `winfo_class() == "Scale"` : les grisages de `gui_gates` et les tests de classe marchent sans changement). Les options de style (`width`, `sliderlength`, `bg`, `fg`, `troughcolor`, `bd`...) sont acceptees et ignorees. `cget("command")` rend un nom de commande Tcl, comme `tk.Scale`.
- **Quand la commande part** (mesure sur un vrai `tk.Scale`) : `set()` l'appelle si le curseur est affiche, une ecriture de la variable ne l'appelle jamais, une action de l'utilisateur toujours. Arrondi `floor(x / pas + 0.5)`, decimales du pas (`core/faderscale.py` : `snap`, `value_at`, `format_value`, `digits_for`, `nudge`).
- **Le voyant remplace la case « ~ » et le bouton « ∿ »** (#409) : `add_auto` cache la case (elle reste le modele : variable et demarrage de la courbe inchanges) et retire le conteneur de la grille ; `scale.bind_auto(variable, check.invoke, edit=...)` relie l'afficheur. **Sur tout le rectangle de la valeur** (cadre compris, pointeur en main) : un clic ouvre l'editeur de courbe apres `DOUBLE_MS` (250 ms, un double-clic l'annule), un double-clic **bascule** l'automation (#417) : il coupe celle qui est active et reactive celle qui est coupee (sa courbe est gardee) ; on peut aussi l'activer dans l'editeur (case « Active »). Le voyant n'est qu'un indicateur. **Zone vide d'un fader etire (#416)** : avec `stretch`, la plaque s'arrete a `MAX_LEN` mais le widget remplit sa colonne ; `drawn_width()` (plaque + afficheur) borne ce qui est a lui : au-dela, `in_readout` est faux (ni main, ni editeur) et `on_wheel` rend `None` (pas de `break`), la molette va alors au panneau qui defile. Piege : tout nouveau geste de souris sur un fader se borne a `drawn_width()`, pas a la largeur du widget. Les panneaux d'audio2wave (Live, Ridge, Sphere, Snap) font de meme : `common.AUTOMATION_ROW_HOOK` (crochet ajoute dans la copie interne, note dans `VENDORED.md`) est appele quand un curseur cree sa rangee « ~ / ∿ », et `faders_for_panels()` le branche sur `bind_panel_row` (la rangee est retiree, l'afficheur du curseur la remplace ; un curseur sans afficheur garde sa rangee).
- **Longueur extensible** (#409) : `FaderScale(stretch=True)` (`compact_scale`) prend la place allouee a sa colonne, de 120 a 260 px (`core.faderscale.stretch_length`) ; sa largeur DEMANDEE ne change jamais, donc ni la colonne ni la fenetre ne grandissent. `add_slider` met la colonne des controles en `weight=1` et le conteneur en `sticky="ew"`. Sans `stretch` (panneaux d'audio2wave, mode scene, fenetre de courbe) la longueur reste fixe.
- **Comme avant #403** (#409) : la course du capuchon est la longueur moins le capuchon (104 px pour 120, comme `tk.Scale` : 88 px avant, un reglage de 101 pas n'atteignait plus que 89 valeurs en glissant) ; un clic dans la rainure avance d'**un pas** vers le clic, repete tant que le bouton est tenu (`REPEAT_DELAY_MS` / `REPEAT_MS`) et s'arrete au clic, il ne saute plus. La molette et le clavier restent ceux de #403.
- **Teinte et focus** (#409) : la rainure est teintee de l'accent de zone a 70 % du debut au capuchon (`T.FADER_TINT_SLOT`, `core.faderscale.blend`, grise : moitie moins fort) ; plus de contour de couleur a la selection (le clavier marche toujours).
- **Libelles de curseurs** (#423, `skin.SliderLabel`, `core/labels.py` : `ellipsize`) : le seul libelle de curseur (cree par `add_slider`, donc `param_slider`) ; largeur fixe de `SLIDER_LABEL_CHARS` = 22 caracteres (le plus long actuel, « Renfort fins de cycle », en fait 21), alignes d'un bloc a l'autre comme un tableau. Un texte plus long est coupe a l'affichage avec « ... » et l'info-bulle montre le texte complet ; `cget("text")` rend TOUJOURS le texte complet (les grisages de `gui_gates` retrouvent une ligne par son libelle). La valeur de l'afficheur est blanche (`T.FG`), grise quand le curseur est desactive. Maquettes essayees : A (petit gris + valeur blanche : masque l'etat grise), B (libelle au-dessus : +50 % de hauteur), D / E / F (etiquette metal, serigraphie sur la plaque, libelle qui s'allume) ; C retenue. Les libelles des panneaux d'audio2wave et les cases des effets (« Wobble »...) ne sont pas concernes.
- **Alignement des onglets** (#409) : `align_zone_columns()` (`gl_gui.py`, appelee a chaque `<Map>` d'une zone) amene, dans un meme onglet, la colonne des controles de toutes les zones a la meme abscisse ecran en elargissant la colonne des libelles de celles en retard (jamais l'inverse). Test : `check_gui` (releve onglet par onglet, tolerance 1 px).
- **Options en plus** : `default` (repere et double-clic), `readout` (`None` : la valeur ; fonction : son texte, ex. reponse en puissance ; `False` : pas d'afficheur, pour les curseurs a etiquette a part : fenetre de courbe, bouton VJ).
- **Panneaux d'audio2wave** (Live, Ridge, Snap, Sphere : 11 `tk.Scale`) : `gl_gui` construit chaque panneau dans `faderscale.faders_for_panels()`, le temps de `build_gui`, `tkinter.Scale` rend `panel_scale` (afficheur pris sur la longueur : la ligne garde sa largeur ; `showvalue=False` : pas d'afficheur ; un echec a la construction retombe sur le `tk.Scale` d'origine). Rien n'est modifie dans `sources/audio2wave/` (donc rien dans `VENDORED.md`) ; un curseur cree plus tard par ces panneaux reste un `tk.Scale`.
- **Pas migres** : `gui_stage` (mode scene) et `gui_brain` (angle) gardent `tk.Scale` ; `gui_panel` (4 poids) aussi, son afficheur large decalerait le panneau.

## Habillage : barre d'onglets, radios, pastilles, separateur, ascenseurs, onglet Logo, fenetre de courbe (#420 a #427)

- **Barre de menu de l'overlay (#420)** : `skin.tab_bar(notebook, accent=OVERLAY_COLOR)` (comme la barre des reglages VJ) : onglets de largeur egale, le choisi passe en violet (texte et icone) sans changer de taille ni de fond. Huit onglets tiennent dans la colonne (706 px, ~88 px chacun).
- **Radios en boutons segmentes (#421)** : `skin._render_pill`. Deux images pleines de MEME taille (choisi = accent de la zone, autres = carte sombre), libelle dessine dans l'image (`cget("text")` reste le texte : tests et `gui_gates` inchanges), icone facultative (`ICON_TOGGLES`), survol repeint, etat grise dessine. Un libelle sur plusieurs lignes, ou sans police PIL, retombe sur l'ancien anneau. La cle de rendu `_sk["key"]` est `(grise, accent, icone, survol, texte)` (l'icone reste a l'indice 2). Les cases a cocher ne changent pas.
- **Pastilles de couleur rondes (#422)** : `skin.ColorChip(parent, couleur, commande)` (Canvas 22 px). `configure(bg=...)` / `cget("bg")` rendent et changent la couleur de la pastille (drop-in du rectangle d'avant) ; `set_color("")` dessine un anneau creux (aucune couleur). Un clic ouvre le selecteur. Utilisee par `color_row` (halo, fonte, cellules, fond, texte), la couleur a detourer du logo, la couleur de la foudre et les champs de couleur des panneaux d'audio2wave (`gui_colors.ColorField`). La valeur hex reste modifiable a cote (petite police).
- **Separateur LIVE | OVERLAY neutre (#424)** : `theme.SEPARATOR`, un trait de 2 px qui n'appartient a aucune des deux parties (ni turquoise, ni violet).
- **Ascenseurs qui s'effacent (#425)** : `skin.autohide(bar)` (appele par `skin.scrollbar`). Au repos le rail et la poignee ont la couleur du fond de leur conteneur (`Casual.Hidden<fond>.Vertical.TScrollbar`) ; ils prennent le style normal quand la souris est dans leur colonne, et s'effacent `SCROLL_HIDE_MS` (900 ms) apres l'avoir quittee. Un seul minuteur de 100 ms par fenetre lit la position du pointeur (plus fiable que les evenements Enter / Leave des cadres). Leur place reste reservee : rien ne se decale. `skin.is_scroll_style(nom)` reconnait les deux styles ; `skin.autohide_update(bar, dedans, maintenant)` est la partie testable.
- **Radios en boutons segmentes (#421, #461)** : toutes les radios passent par `skin._render_pill` (un seul habillage : celui des selecteurs Live / Snap / Ridge / Sphere) ; le choix actif ne change PAS de fond (#461) : seuls son texte et son icone prennent l'accent de la partie (`T.lighten(accent, 0.15)`), pour que rien ne soit un aplat colore ; survol = fond `T.HOVER` pour tous. Une radio a libelle sur plusieurs lignes garde l'ancien anneau (repli). `sk["colors"]` expose ((fond, texte) libre, (fond, texte) actif) aux tests. Cases a cocher non concernees.
- **Pastilles de couleur (#422, #452)** : un seul composant, `skin.ColorChip` (canevas rond, taille fixe) ; bordure de **2 px** (`ColorChip.BORDER`, dans la taille de la pastille : l'ovale est trace a 2 px du bord du canevas, rien ne bouge), `T.MUTED` au repos, `T.FG` au survol, anneau en pointilles pour une couleur vide, bordure et remplissage grises quand le canevas est desactive (`disabledoutline`). Un nouveau selecteur de couleur utilise ce composant, pas un `Button` colore.
- **Onglet Live des reglages VJ en trois sections (#454)** : `fill_1` de `gui_vj.py` utilise `fold(...)` (comme l'onglet Look) pour ranger les reglages par fonction : **Build and Drop** (boutons Build / Drop, `build_time`, `drop_amount`), **Strobe** (Strobe / Lightning `strobe_kind`, bouton Strobe, Strobe auto, Dark, ligne d'etat) et **Lightning** (Style, Color, Reach, Intensity, Psychedelic, Breath, Spill). Une seule colonne de curseurs pleine largeur. Build and Drop et la section du mode actif sont ouvertes au depart ; Lightning est grisee, pas retiree, quand le mode est Strobe (`sync_kind`) ; choisir un mode ouvre sa section. L'etat ouvert / ferme et le point ambre sont ceux de `fold`, retenus pour la session. Aucune cle, aucun reglage retire ; test « reglages VJ, onglet Live (#454) ».
- **Curseurs des reglages VJ (#453)** : `slider(...)` de `gui_vj.py` pose le meme `FaderScale` complet que le reste de l'appli (`stretch=True`, afficheur integre avec l'unite et les decimales d'avant via `readout`, repere `default` = double-clic sur la plaque). Les reglages automatisables (hors masters) ont le voyant d'automation (`bind_auto` : clic sur la valeur = editeur de courbe, double-clic = bascule dans les deux sens) ; la case « ~ » et le bouton de courbe ont disparu, leur infobulle est reprise sur le curseur. Les masters gardent le point devant le nom (`master_names`, #378). `FollowKnob` ecrit `shown`, dont l'afficheur suit ; test « reglages VJ (#453) ».
- **Barres de presets : plus de ligne d'info, « Filtre » (#470)** : le texte « Un preset = ... » n'est plus affiche (la ligne de message reste, vide : de l'air ; le texte est l'infobulle du menu des presets) ; « Chercher » devient « Filtre » et se place a droite de l'icone Renommer sur la ligne du menu ; « Sauvegarder sous » est seul sur sa ligne.
- **Onglet Look : air sous Symmetry et bouton Types (#471)** : la liste Symmetry a 6 px d'air de plus sous elle ; le bouton « Types » (sans « ... ») de la symetrie auto est sur sa propre ligne, au bord gauche des noms de curseurs (meme alignement que les autres boutons) ; test « onglet Look (#471) ».
- **Masters : voyant d'automation sur le fader (#469)** : les cinq masters (Reac, Overlay, Background, Hue, Effets) ont, comme tous les curseurs, le voyant d'automation dans l'afficheur (`bind_auto` : clic sur la valeur = editeur de courbe du master, double-clic = coupe / relance dans les deux sens) ; le point devant le nom (#378) disparait, le bouton « Auto... » et la fenetre « Master automations » restent (vue d'ensemble). `vj_ui["master_scales"]` donne les faders aux tests.
- **Curseurs des deux colonnes de meme largeur (#468)** : dans les onglets VJ a deux colonnes de curseurs (Masters, Look), les faders de gauche et de droite ont la meme largeur, a la largeur de depart et fenetre elargie (209 / 209 px mesures dans Masters apres #453 : l'ecart signale avant ce lot ne se reproduit plus) ; le test « reglages VJ (#468) » le garde.
- **Voyant BPM qui ne depasse plus (#467)** : `FitLabel` (gui_vj.py) remplace l'etiquette a largeur fixe en caracteres : elle ne demande qu'une largeur minime, prend celle de sa cellule (deux colonnes, `sticky="we"`) et raccourcit son texte avec des points de suspension s'il ne tient pas (`full_text()` rend le texte entier). La largeur de l'onglet Masters ne depend plus du texte du BPM ; test « reglages VJ (#467) ».
- **Icone sur Auto map (#473)** : `icons.py` associe « auto map » a l'icone du de (celle de « Tirer maintenant ») ; le bouton garde son texte et sa largeur fixe.
- **Bordure des color pickers plus foncee (#475)** : `theme.CHIP_BORDER` = `darken(MUTED, 0.25)` (au repos ; au survol elle passe a la couleur de texte) ; test : couleur du contour, plus sombre que `MUTED`, contraste >= 1,5 avec le fond du panneau.
- **Sphere : libelles des curseurs automatables alignes (#474)** : le support d'un curseur automatable (Inclinaison, Rotation) est plus haut que le curseur (voyant d'automation dessous) et centrait le libelle de la ligne 13 px plus bas ; `add_slider` d'`audio2wave_sphere.py` aligne le libelle sur le milieu du curseur (note dans `VENDORED.md`). Test : `check_sphere_mode` (meme abscisse, meme longueur, libelle a moins de 3 px du milieu du curseur).
- **Barres de presets compactes (#448)** : 145 px -> 105 px (fond et overlay identiques). Plus de libelle « Charger » ; « Chercher » et « Sauvegarder sous » partagent une ligne ; « Revenir » est une icone (infobulle) ; le message tient sur une ligne (tronque a 58 caracteres, le texte entier reste dans `msg`) ; le bandeau de section ne reserve plus 11 px de marge. Aucune fonction retiree. Pas aussi bas qu'une ligne de curseur : le bandeau, le menu et la recherche restent des lignes distinctes (les fusionner ne tient pas a la largeur minimale de la colonne).
- **Barre d'onglets de l'overlay alignee (#449)** : `skin.tab_bar(..., inset=ROW_PADX)` retrait la barre et ses deux traits de `ROW_PADX` (6 px) de chaque cote : leurs bords tombent sur ceux des etiquettes et des curseurs des onglets au lieu de toucher les bords de la colonne ; test « barre d'onglets de l'overlay (#449) ».
- **Barre de separation LIVE | OVERLAY (#450)** : en disposition large, la barre verticale s'etend sur les deux rangees de la fenetre (`rowspan=2`, `sticky="ns"`) et monte donc jusqu'en haut, au niveau de la barre des scenes ; test « separateur LIVE | OVERLAY ».
- **Scene sans preset (#451)** : charger une scene dont `presets` ne cite pas de preset overlay / fond (ou dont le preset n'existe plus) met la barre correspondante sur **« No preset »** (`gui_presets.NO_PRESET`, `bar["select_none"]()`, texte attenue, `base["snap"] = None` donc jamais « modifie ») au lieu de garder le nom du precedent ; `refresh_menu` ne remet pas `default` a la place ; la capture d'une scene ecrit `""` (pas « No preset ») quand une barre est dans cet etat. `show_scene_presets` (`gl_gui.py`).
- **Onglet Logo (#426, #457, #458)** : **Position X / Y, Opacite et Centrer sont juste sous le choix de la source** (#457, avant les blocs image / texte / video : pour deplacer un bloc, deplacer ses lignes AVANT `source_row = zone_logo.next_row()`, les rangees sont numerotees dans l'ordre de creation) ; « Text 1 » (texte principal) et « Text 2 » (textes suivants) sont cote a cote, avec « changer toutes les N mesures » en petite pile verticale a leur DROITE (#458, `bars_row`, 3e colonne de `texts_row`) ; le planning et la police sont dans une section « Advanced » repliee par defaut (`grid_remove` : les widgets existent toujours, variables et planning inchanges). L'etat ouvert / ferme se garde tant que le programme tourne (`gui_logo.ADVANCED`).
- **Fenetre de courbe (#427)** : `CurveWindow._build` fait `withdraw()` des la creation, construit tout (widgets, habillage, hauteurs figees, `update_idletasks`), puis `deiconify()` : plus de fenetre vide ni de widgets qui arrivent un par un. `shown_early` (doit rester `False`) et `build_ms` sont gardes pour le test.
- Tests : `check_gui` (`gui_lot420_steps`), `check_scrollbar`, `check_params_schema`.

## Alignement et couleurs de l'overlay (#441 a #445)

- **Titres de section a la couleur de leur zone (#445)** : `gl_gui.zone_color(widget)` remonte les parents jusqu'a la colonne OVERLAY (`_RIGHT`, posee a sa creation) : violet dedans, bleu partout ailleurs (fond, sync audio, affichage : tout le cote LIVE). `style_band` et `add_section_title` l'appellent quand aucune couleur n'est forcee (`T.PART_BG` / `T.PART_LOGO` restent des reperes volontaires). Piege : ne jamais passer `OVERLAY_COLOR` en dur pour un titre qui peut etre cote LIVE (le fond, `gui_fond`, en avait un).
- **Deux traits de 1 px autour de la barre d'onglets de l'overlay (#442)** : `skin.tab_bar(..., lines=True)` pose deux cadres `T.SEPARATOR` (marques `_tab_bar_line`) au-dessus et en dessous de la barre, dont le fond est celui des boutons. Hauteur fixe, rien ne bouge d'un onglet a l'autre. Le test du separateur LIVE | OVERLAY (#424) les ecarte par cette marque.
- **Curseurs qui remplissent leur colonne et colonne de routage unique (#441, #443)** : une boite de reglages (`box`, `holo_box`, `logo_fx_box`, blocs du Logo) se pose avec `columnspan=4, sticky="new"` et `columnconfigure(1, weight=1)` : sinon elle ne prenait que la largeur de ses curseurs (120 px) et la colonne n'avait rien a donner a un curseur etire. Les rangees « case + curseur » (`fx_holder`...) sont `sticky="ew"`. Resultat mesure : dans chaque onglet tous les curseurs ont la meme largeur (368 px sur 702, 518 sans colonne de routage) et les pastilles de routage sont a UNE abscisse, juste apres l'afficheur. Les panneaux d'audio2wave (Live, Snap, Ridge) gardent leur mise en page a deux colonnes etroites : leurs curseurs (~90 px) ne sont pas etires. Le test mesure la largeur des `FaderScale` et la colonne des pastilles de chaque onglet (sauf la table du Routage).
- **Ligne « Render size » / « Plein ecran » retiree (#444)** : `tidy_mode_gui` fait `grid_remove` sur toute la ligne (les widgets restent construits : variables, `apply` et commande ffmpeg d'audio2wave inchanges, aucune modification de la copie interne) ; cote Live le titre « SORTIE » part avec elle, car il ne contenait que cette ligne. Ridge (dossier PNG) et Snap (gain, tuning, images/s du trace) gardent leur section : ces reglages n'ont pas d'equivalent dans les reglages VJ.
- **Ligne « Mode VJ / Ouvrir... » de Snap et libelle « Sauvegarder sous » retires (#485, #489)** : meme mecanisme (`tidy_mode_gui` : `grid_remove`, widgets gardes dans `host._hidden_labels`, aucun fichier d'audio2wave modifie). Le Mode VJ d'enchainement de presets d'audio2wave fait doublon avec celui de casual-overlay ; le champ de nom (`widgets["save_name"]`) et le bouton de sauvegarde suffisent sans libelle (barres de presets overlay / fond : `gui_presets.py`, infobulles « Sauvegarder sous ce nom »).

## Automations des cases a cocher (#398)

- **Sept cases de rendu** (`core.automation.SWITCH_KEYS`) : Letter wave, Letter fill, Lettres transparentes, Invert (Noise field), Sync wave to bar, Only against pattern (Coral), Invert mask (Coral). Les cases d'EFFETS (Wobble..., onze effets d'Extra FX) restent exclues : elles ont deja un curseur d'intensite ; idem halo / fonte / cellules (leur curseur de profondeur les coupe a 0), strobe, materiel et modes automatiques (raison dans `NON_AUTOMATABLE`).
- **Moteur** : une entree de `AUTOMATION_SPECS` normale (plage 0..1, creneau de depart « carre », periode de quelques secondes, coupee par defaut), mais `_write` n'ecrit que `0.0` ou `1.0` pour ces cles : coche des 50 % de la courbe. Tout le reste (tours en secondes ou en mesures, creneau « Phrase hit », enveloppes) marche sans changement.
- **GUI** (`gl_gui.add_switch_auto(check, cle, variable)`) : clic droit = menu « Create automation... » (ouvre l'editeur de courbe, active) / « Edit automation... » / « Cut automation » / « Resume automation » / « Remove automation » ; **un clic ou espace sur une case pilotee coupe l'automation** (la courbe est gardee, la coupure est recopiee dans `params` AVANT que le clic change la case : le moteur ne la rallume pas). `follow_automation` fait suivre la case a la valeur du moteur (0 / 1).
- **Indicateur** : `skin.SwitchBorder`, quatre traits d'1 px poses (`place`, `bordermode="outside"`) a 1 px de la case, a la couleur de la zone, dans le conteneur de la page (rognes avec elle) ; un seul minuteur par fenetre (`skin.start_blink`, 500 ms) les fait clignoter, `skin.blink_step` est le pas (tests). Piege de test : le minuteur relit `skin.blink_step` a chaque tour ; `gui_lot398_steps` le neutralise et donne les pas a la main, sinon il eteint la bordure au milieu de la mesure (echec au hasard en CI). Ils ne bougent rien dans la grille.
- **Panique** : `core.controls.PANIC_CUT_AUTOMATIONS` = masters + `Letter wave` / `Letter fill` (les deux cases que la panique remet a 0) : leur automation est coupee aussi, sinon le moteur les rallumerait a l'image suivante. Piege : une nouvelle case automatisable qui entre dans `PANIC_RESET` doit entrer dans `PANIC_SWITCH_AUTOMATIONS` (test).
- **Sauvegarde** : dans `_automation` de la scene, comme un curseur ; une ancienne scene se charge (cases coupees).

- **Radios au style des boutons de mode (#461, suite)** : `skin._render_pill` dessine les radios comme les boutons Live / Snap / Ridge / Sphere : police GRASSE en permanence (la largeur ne change jamais au choix), marge `PILL_PADX = 12` comme les boutons, memes fond, survol et etat grise ; le choix actif ne change que la couleur du texte et de l'icone. La hauteur suit la police (`linespace` + `2 * PILL_PADY`) : un peu plus basse que les boutons de mode (compacte, les fenetres a hauteur comptee ne grandissent pas). Piege : Tk decale d'un pixel (bas, droite) l'image d'un radio SELECTIONNE sans indicateur (relief « enfonce ») : l'image du choix actif est dessinee decalee de (-1, -1) (`nudge`), sinon le bouton sautait d'un pixel au clic.

- **Pastille de routage AVANT le curseur (#466)** : l'ordre d'une ligne est libelle, pastille, curseur. La pastille (`gui_routing.pill_after`) se pose dans un emplacement de largeur fixe (`Zone.slot_size`, `holder.slot`) en tete du cadre du curseur ; tout curseur de la zone (`Zone.register_holder`), avec ou sans pastille, reserve le meme emplacement, et `equalize_pill_slots` (appele par `align_zone_columns`) l'etend a toutes les zones de l'onglet : les curseurs gardent la meme largeur et la meme abscisse (#441, #443), la colonne ne grandit pas. Cause du ticket : le curseur (colonne de poids 1) s'etirait et repoussait la pastille, posee dans la colonne 3, contre le bord droit. Les lignes de l'onglet Effets (curseur pose directement) enregistrent leur cadre par `register_holder`. Test : `fill` de `gui_lot441_steps` (cinquieme valeur : pastille avant son curseur, curseurs alignes).

- **Une mini-icone par choix de radio (#461)** : tous les boutons radio habilles (`skin._render_pill`) ont la police grasse et les marges des boutons de mode ; l'icone vient de `icons.radio_icon(texte)` (table `icons.RADIO_ICONS` : source du fond / du logo, formes, placement, effets, son et rythme, styles d'audio2wave). Un choix **chiffre** (`1`, `4`, `1/2 mesure`, `30 i/s`, `1280x720`) ou technique (`x264`, `icons.TEXT_ONLY`) garde le gras et les marges sans icone (`icons.is_text_only`). Ajouter un radio : son texte va dans `RADIO_ICONS` (ou est chiffre), sinon le test `x_radio_icons` echoue. Les choix de la fenetre de courbe (`gui_curve._choice` : gestes, tours, valeurs) restent en texte, en gras et avec les memes marges : un nom ou un nombre se lit mieux qu'une icone (#486).

- **Boutons-icone de la fenetre de courbe (#486)** : `gui_curve._button(..., icon=)` pose `_skin_icon` / `_skin_icon_only` sur le bouton (lus par `skin._render_button`) : l'image remplace le libelle, le widget garde son texte (cle de `self.buttons`, tests) et le libelle devient l'info-bulle. Sont des icones : les formes (Sine, Triangle, Square, Saw en mini-courbes, Random = de), Invert (fleches haut / bas), Fill 0-100, Copy, Paste et Close. Restent en texte : les gestes, les valeurs (points, tours, phrases), Grid, les menus Stairs / Pulses / Library, la modulation audio et le declencheur. Le test de texte coupe (#357) ignore les boutons-icone.

- **Poignee entre LIVE et OVERLAY (#487)** : le trait de la frontiere (`separator`, 2 px) est pose sur une zone de prise de meme largeur (`grip`, curseur `sb_h_double_arrow`). **Glisser** donne de la largeur a LIVE : `layout["live_extra"]` s'ajoute a la colonne LIVE (`fit` : `minsize` de la colonne 0, largeur du canvas, largeur des cadres du panneau) et la colonne OVERLAY, la seule a poids, prend le reste ; la fenetre garde sa largeur. Borne : `live_extra_max()` = largeur de la page moins `layout["wide_need"]` (la largeur naturelle cote a cote, qui ne compte jamais la poignee) ; chaque partie garde donc au moins sa largeur naturelle. Un seul redimensionnement par passage de la boucle (`after_idle`), le trait prend l'accent pendant le glisser. **Double-clic** : retour a 0 (repartition par defaut). Reglage de salle `live_extra_w` (`device`, comme `library_w` : sauve, hors presets et scenes, non automatisable) ; `on_page_config` le rejoue une fois la mise en page posee, borne a la place libre (une fenetre etroite le reduit un moment, une fenetre large le retrouve). Aucun effet en mise en page empilee. Test : `gui_live_grip_steps` (`live_grip`).
