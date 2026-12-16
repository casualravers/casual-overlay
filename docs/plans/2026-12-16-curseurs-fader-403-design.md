# Curseurs « fader metal » (#403) : design

Refs #403. Une seule PR (spec + code, en trois commits), validation de la spec dans le chat.

## But
Remplacer le style des curseurs (`tk.Scale` habille par `gui/skin.py` : piste sombre fine, poignee plate a l'accent) par un widget **dessine sur un `Canvas`**, inspire des faders des platines Pioneer (CDJ) : plaque metal en relief, rainure creusee, capuchon a bandes, repere du defaut, afficheur de valeur a verre fume avec voyant. Choix de David apres maquettes : **design H compact** + **afficheur « verre fume » avec voyant** (variante 1 des quatre).

## Le design

### Un curseur (une ligne)
```
LABEL      [ plaque : rainure + capuchon + repere du defaut ]   [ cadre metal | verre fume : 062  o ]
```
- **Plaque** : rectangle `PLATE` avec un filet clair en haut (`PLATE_HI`) et sombre en bas (`PLATE_LO`) : le relief tient en deux lignes.
- **Rainure** : rectangle noir (`#05070a`) de 5 px, filet noir en haut et clair en bas (creusee). Elle va du bord gauche au bord droit de la plaque, avec 14 px de marge.
- **Capuchon** : 16 x `CAP_H` px, 4 bandes horizontales de gris (du clair en haut au fonce en bas : `#6a7080`, `#4d5260`, `#3a3e49`, `#2c2f38`), filet noir autour, **trait central de 2 px** a la couleur de la zone (`accent_for`) ; blanc si la zone n'a pas d'accent, gris eteint si le curseur est grise. C'est la seule couleur du curseur.
- **Repere du defaut** : petit trait de 2 x 5 px au-dessus de la rainure, a la position de la valeur par defaut du reglage ; il s'allume a la couleur de la zone quand la valeur y est (a 2 % pres), sinon gris tres sombre. Sans valeur par defaut connue : pas de repere.
- **Afficheur** (a droite, largeur fixe `READOUT_W` = 62 px) : cadre metal en relief (meme matiere que la plaque, biseau inverse) autour d'un **verre fume** `#161a25` (bleu-gris profond, **pas de noir pur**), filets `#0b0d13` en haut / a gauche et `#2a3144` en bas / a droite. La valeur est en police a chasse fixe, 3 chiffres signifiants au plus (decimales tirees du pas : `step` 1 -> « 062 », 0,05 -> « 0.35 »), a la couleur de la zone ; grisee : `FAINT`.
- **Voyant** (rond de 6 px a droite du verre) : allume a la couleur de la zone quand l'**automation** du reglage est active, sinon `#1a1f2b`. Il remplace la case « ~ » (voir plus bas).
- Couleurs : toutes derivees de `gui/theme.py` (pas de nouvelle couleur de zone : violet fond / ambre logo / turquoise LIVE via `skin.accent_for`). Les valeurs de matiere ci-dessus deviennent des constantes `FADER_*` dans `theme.py`.
- Etats : normal, survol (le capuchon s'eclaircit d'une bande), glisse (trait central blanc), grise (`state="disabled"` : capuchon et verre eteints, pas de survol, pas de saisie).

### Dimensions et regle « rien ne bouge »
- Hauteur de ligne : plaque `FADER_H` = 24 px, capuchon `CAP_H` = 20 px. **Budget** : la hauteur de ligne d'un curseur ne depasse pas l'actuelle de plus de 4 px (`check` : on mesure `compact_scale` avant / apres et on echoue au-dela) ; les maquettes montrent 28 px, a ramener a 24 si la mesure l'exige.
- Largeur : `length` garde son sens (longueur de la plaque) ; le verre + le cadre ajoutent `READOUT_W`. La case « ~ » disparait (le voyant la remplace), ce qui compense a peu pres le surplus (a verifier : `layout["live_w"]` et le test « la partie LIVE garde une largeur constante »). Toutes les largeurs sont fixes : changer une valeur ne decale rien.

## Cote `core/` (pur, TDD)
`core/faderscale.py` (stdlib) : les maths du curseur, testables sans Tk.
```python
def snap(value, lo, hi, step) -> float                  # borne et arrondit au pas (resolution), comme tk.Scale
def frac_of(value, lo, hi) -> float                     # position 0..1
def value_at(frac, lo, hi, step) -> float               # position -> valeur arrondie au pas
def decimals_of(step) -> int                            # decimales affichees
def format_value(value, step) -> str                    # « 062 » / « 0.35 » (largeur fixe)
def nudge(value, lo, hi, step, direction, big=False) -> float   # fleche / molette : un pas, ou 10 pas (Maj / PageUp)
```
Meme semantique que `tk.Scale` (resolution, bornes, `to < from_` interdit). Le calcul de `decimals` existant de `compact_scale` y est deplace tel quel.

## Le widget (`gui/faderscale.py`, `FaderScale(tk.Canvas)`)
Sous-ensemble de l'interface de `tk.Scale` **effectivement utilise** (relevé dans le code : `gui/` et audio2wave) :
- Constructeur : `from_`, `to`, `resolution`, `orient="horizontal"` (seule orientation), `variable`, `length`, `showvalue`, `command`, `state`, `width` / `sliderlength` / `bd` / `bg` / `fg` / `troughcolor` / `highlightthickness` (acceptes et ignores : le style est le notre), plus les nouveautes `default=None` (valeur par defaut : repere + double-clic) et `auto=None` (voir voyant).
- Methodes : `get()`, `set(v)`, `configure` / `config` / `cget` (`state`, `from_`, `to`, `resolution`, `length`, `variable`, `command`), `winfo_class()` renvoie `"Scale"` (22 verifications existantes testent cette classe ; on la garde plutot que de les reecrire), `focus`, `bind` standard.
- `command(value_str)` appelee comme `tk.Scale` (valeur en chaine) apres chaque changement venant de la souris, de la molette ou du clavier ; jamais quand la valeur change par `variable` ou `set()` venant du code... sauf que `tk.Scale.set()` appelle `command` : on garde ce comportement.
- Variable : lecture a chaque ecriture (`trace_add`), **un seul redessin** par changement ; une valeur hors plage ou illisible est bornee, jamais d'exception.
- Souris : clic sur la plaque = valeur ; glisser = valeur en continu (le capuchon suit le curseur sans saut) ; **molette** = un pas (Maj : dix) ; **double-clic** = `default` (si connu) ; clic droit : rien. Clavier (focus par clic, anneau de focus : filet a l'accent autour de la plaque) : fleches = un pas, PageUp / PageDown = dix, Debut / Fin = bornes.
- Dessin : items crees une fois (≈ 16 items), deplaces avec `coords` / `itemconfigure` ; **aucune boucle `after`** par widget ; pas de redessin si rien n'a change (valeur, etat, survol). Pas de PIL, pas d'image : tout est rectangle, ligne, ovale, texte (donc ni flou ni degrade ni oblique : le relief vient des filets et des bandes).
- Skin : `_noskin = True` (comme les pastilles de `gui_routing`) : `skin.apply` ne touche pas ce widget ; `skin._scale_options` reste pour les `tk.Scale` non migres.

### Le voyant d'automation
Le reglage porte deja sa case « ~ » (creee par `automation.register(holder, ...)` dans `add_auto`, avec le bouton « ∿ » d'edition). Decision proposee : **le voyant est cette case**.
- `add_auto` retrouve la case (`Checkbutton` de la rangee creee par `register`), la **masque** (`pack_forget`, elle reste vivante) et passe au curseur `auto=<la case>` ; le voyant reflete sa variable (`trace_add`) et un clic sur le voyant fait `case.invoke()` : meme variable, meme `command` (`on_toggle` demarre / arrete la courbe), aucun changement dans le code d'audio2wave. Le bouton « ∿ » reste a droite, inchange.
- Sans automation pour ce reglage : voyant absent (cadre plus etroit de la largeur du voyant) ou eteint et inerte ; on garde la largeur fixe en reservant sa place.
- Info-bulle du voyant : « Automation : cliquer pour allumer / couper ».

## Integration
1. **`compact_scale`** (`gui/gl_gui.py`) : cree un `FaderScale` (readout inclus) a la place de `tk.Scale` + `Label` ; le chemin `curve > 1` (position 0..1) en garde la logique ; `frame.scale` et `frame.pos_var` gardent leur sens. `add_slider` / `param_slider` passent `default=` (`gl.DEFAULT_PARAMS[key]`) et l'automation. **C'est la que passent ~110 curseurs.**
2. **Sites directs de `gui/`** : `gui_curve.py` (cycle et profondeur : migres, leur etiquette de valeur propre reste), `gui_vj.py` (migre), `gui_panel.py` (migre, `showvalue=True` -> afficheur) ; **hors perimetre** : `gui_stage.py` (curseur tactile 300 x 34 px du mode scene, a un autre usage) et `gui_brain.py` (curseur d'angle de 64 px) : ils gardent `tk.Scale` habille.
3. **Panneaux d'audio2wave** (Live, Ridge, Snap, Sphere : 11 `tk.Scale`) : dernier commit, detachable. `audio2wave_gl` remplace `tk.Scale` par une fabrique `FaderScale` avant de construire ces panneaux (`showvalue=True` -> afficheur ; options inconnues ignorees ; `widgets[attr]` ne sert qu'a `get` / `set`). Si un panneau casse, on rend `tk.Scale` a ce panneau seulement. Rien n'est modifie dans `sources/audio2wave/` : donc rien a noter dans `VENDORED.md`.
4. `docs/fonctions/gui.md` : section « Curseurs (#403) » ; `core/CLAUDE.md` : une ligne pour `faderscale.py` ; `check_core_purity` verifie la regle.

## Tests
- **Pur** (`check_faderscale_pure`) : `snap` / `value_at` / `frac_of` identiques a `tk.Scale` sur une grille de bornes et de pas (0,001 ; 0,05 ; 1 ; 0,25) ; `decimals_of`, `format_value` (largeur fixe, signes, bornes) ; `nudge` ; une valeur NaN / hors plage est bornee.
- **GUI** (`check_faderscale_gui`) : `winfo_class() == "Scale"` ; `get` / `set` / `configure(state=...)` / `cget` ; `command` recoit la valeur en chaine ; variable -> redessin unique ; clic et glisser (evenements simules) ; molette (Maj = dix) ; clavier ; double-clic = defaut ; repere du defaut s'allume ; etat grise (aucune saisie) ; voyant : clic bascule la meme variable et appelle `on_toggle` via la case masquee ; **hauteur de ligne <= l'actuelle + 4 px** ; largeur du cadre fixe quand la valeur change ; rien ne deborde ; pas d'exception quand le widget est detruit pendant un `trace`.
- **Regression** : les verifications existantes qui touchent des curseurs (`check_gui`, `check_routage_gui`, `check_curve_*`, `check_manager`...) passent telles quelles (c'est le role de `winfo_class() == "Scale"`) ; celles qui lisent des options de `tk.Scale` (couleurs de poignee, `sliderrelief`) sont adaptees une par une.
- **Performance** (`check_faderscale_perf`) : construire 120 curseurs et en changer 120 valeurs ; seuils larges (CI sans GPU) ; le temps est affiche, l'echec est reserve aux derives grossieres.

## Hors perimetre
Curseurs verticaux, potentiometres a anneau, curseur du mode scene (`gui_stage`) et de l'angle du cerveau (`gui_brain`) ; refonte des cases a cocher et des boutons (autres elements du skin) ; themes clairs.

## Risques et points ouverts
- **Hauteur** : 24 px de plaque est une cible ; si la mesure montre un depassement du budget (+4 px), on resserre (capuchon 18 px, filets d'un pixel).
- **audio2wave** : le remplacement global est la partie la moins sure (options et methodes de `tk.Scale` utilisees par du code qu'on ne maitrise pas). C'est pourquoi c'est un commit a part, avec repli par panneau.
- **Voyant = case « ~ »** : masquer la case depend de la structure creee par `register` (une rangee avec un `Checkbutton` et un `Button`) ; un test fige cette structure pour que la prochaine mise a jour d'audio2wave la signale.
- **Rendu a l'ecran** : les maquettes sont faites en navigateur ; couleurs, filets et hauteur se verifient en vrai (projecteur et ecran de dev) avant de dire « fini » : ce sera dit « non verifie » dans la PR tant que David n'a pas regarde.

## Ordre
1. `core/faderscale.py` + `check_faderscale_pure` (TDD).
2. `gui/faderscale.py` + `theme.py` (`FADER_*`) + tests GUI ; `compact_scale`, `add_slider` / `param_slider`, sites directs, voyant, tests adaptes, fiche.
3. Panneaux d'audio2wave (detachable), suite complete, mesures de hauteur et de temps.
