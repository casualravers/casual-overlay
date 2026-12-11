# Halo : style de texture (cartoon colore) sans changer de type (#364)

## Intention

Un meme type de halo (Contour, Neon, Sonar...) doit pouvoir prendre des aspects tres differents selon la scene. Aujourd'hui tous les rendus sont
**irises et holographiques** (franges fines, degrades, dispersion) ; la maquette des types (2026-12-10) montrait des **aplats colores, nets, cartoon**.
La texture devient un axe a part du type : un reglage **Style** et quelques curseurs de texture, appliques a **tous les types** (les quinze) par la queue
commune de `post.frag`. Le rendu actuel reste le defaut, image pour image.

## Objectifs / non-objectifs

- Objectif : Style `Holo` (defaut, rien ne change), `Cartoon` (aplats nets, couleurs franches, contour sombre), `Pastel` (aplats doux, peu satures).
- Objectif : curseurs de texture communs : `Levels`, `Edge`, `Outline`, `Saturation`, `Spread`, `Hue`.
- Objectif : les reglages se sauvent dans les scenes et presets ; une ancienne scene se recharge a l'identique (defauts = `Holo`).
- Non-objectif : un halo opaque qui masque le fond (le halo reste de la lumiere ajoutee, comme aujourd'hui) ; une nouvelle palette de couleurs libre
  (choix d'une teinte + etendue, pas de selecteur de couleurs) ; l'automation / le routage des nouveaux curseurs (ticket a part si besoin).
- Anti-objectif : un cartoon qui illisible la forme du sujet, ou qui coute plus cher que le halo qu'il habille.

## Approches

1. **Etage de texture apres la lumiere du type** (retenue) : `holo()` calcule `hl` (lumiere du type, gain, plafond, compression) ; si le style n'est pas
   Holo, `hl` passe par `halo_texture(hl, v, hue)` avant `light = hl * open_`. Un seul endroit pour les quinze types, le chemin Holo n'est pas touche (une
   branche `if` sur un uniform), donc l'image par defaut est bit pour bit celle d'avant. Le style lit la luminance de `hl` : sa forme reste celle du type.
2. **Un jeu de shaders par style** : chaque type aurait sa variante cartoon. Rend mieux au cas par cas mais multiplie le code par le nombre de styles
   (quinze types x styles) et ne s'applique pas tout seul aux futurs types. Ecartee.
3. **Passe de post-traitement sur l'image finale** : poster-iser toute l'image apres coup. Touche aussi le fond et le logo : faux. Ecartee.

## Conception

**Reglages** (table `core/params_schema.py`, portee overlay comme `holo_type`) :

| Cle | Plage | Defaut | Role |
|---|---|---|---|
| `holo_style` | `holo` / `cartoon` / `pastel` | `holo` | choisit le traitement ; `holo` = rendu actuel, les curseurs ci-dessous sont grises |
| `holo_levels` | 2 a 8 | 4 | nombre de paliers de luminosite (posterisation) |
| `holo_edge` | 0 a 1 | 0,8 | nettete du bord entre deux paliers (0 = degrade doux, 1 = marche franche) |
| `holo_outline` | 0 a 1 | 0,5 | contour sombre au bord des paliers (lumiere negative bornee : assombrit le fond, jamais de noir plein) |
| `holo_sat` | 0 a 2 | 1,3 (cartoon) / 0,55 (pastel) | saturation des aplats |
| `holo_spread` | 0 a 1 | 1 | variete des teintes : 0 = une seule couleur (`holo_hue`), 1 = tout l'arc-en-ciel du halo actuel |
| `holo_hue` | 0 a 1 | 0 | teinte de base quand `holo_spread` < 1 |

Defauts propres au style : choisir `Cartoon` ou `Pastel` ne change pas les curseurs deja touches ; leurs valeurs par defaut sont celles du tableau
(la saturation par defaut suit le style, les autres sont communes).

**Shader** (`gl_shaders/post.frag`, fonction `halo_texture`), uniforms `u_holo_style`, `u_holo_levels`, `u_holo_edge`, `u_holo_outline`, `u_holo_sat`,
`u_holo_spread`, `u_holo_hue` poses par `engine/render.py` :

- `m = max(hl.r, hl.g, hl.b)` (force de la lumiere) ; `x = m * levels` ; palier `k = floor(x)`, fraction `f = fract(x)` ; bord `s = smoothstep(0.5 - w, 0.5 + w, f)`
  avec `w = 0.5 * (1 - edge) + 0.01` ; niveau aplati `q = (k + s) / levels` (continu quand `edge` est bas, marche franche quand il est haut).
- Couleur : teinte = `mix(holo_hue, hue_du_halo, spread)` (la teinte du halo actuel) quantifiee par palier pour que chaque palier ait sa couleur franche ;
  saturation `holo_sat` ; valeur = `q`. Pastel : meme chose avec saturation basse et plancher de luminosite releve.
- Contour : `edge_mask = 1 - smoothstep(0, e, abs(f - 0.5) - 0.5 + ...)` autour des changements de palier (largeur en pixels via `fwidth`) ; `light -= outline * 0.35 * edge_mask`
  borne a `-0.35` : le fond s'assombrit au bord des paliers, le sujet n'est jamais touche (`open_` s'applique apres).
- Rien n'est calcule quand `u_holo_style == 0` : l'image `Holo` est identique a celle d'avant.

**GUI** (`gui/gui_effects.py`, bloc du halo) : une liste « Style » (Holo / Cartoon / Pastel) sous « Type », puis les six curseurs sous un en-tete « Texture » ;
grises quand le style est `Holo` (meme mecanisme que `holo_a` / `holo_b` pour Contour). Noms en anglais, infobulles en francais (#269).

**Randomizer** : le style reste `holo` (le Randomizer ne change pas l'aspect d'une scene qu'on a regle) ; un tirage `cartoon` peut venir plus tard.

**Securite GPU** (`core/safety.py`) : `halo_texture` ajoute quelques operations par pixel de halo ; cout mesure a 1080p et ajoute a `HALO_TYPE_EXTRA_MS`
si > 0,3 ms (le surcout du style est independant du type).

## Verifications

- **Defaut inchange** : pour chacun des quinze types, rendu avec `holo_style = "holo"` identique (egalite exacte) au rendu sans la cle ; test pur : la cle absente
  d'une ancienne scene donne `holo`.
- **Cartoon / Pastel** : pour chaque type, le rendu differe du rendu Holo, ne depasse pas la portee (coins identiques a l'image sans halo), reste sans effet quand le halo est coupe.
- **Curseurs** : chaque curseur change l'image en style Cartoon ; sans effet en style Holo ; `Levels` = 2 donne au plus deux paliers non nuls (comptage des niveaux).
- **Sauvegarde** : un preset overlay et une scene gardent style et curseurs ; une scene sans ces cles se recharge en Holo.
- **GUI** : curseurs grises en Holo, largeurs fixes (rien ne se decale), pas de texte coupe.
- **Non verifie** (a juger a l'oeil par David) : la ressemblance avec la maquette et le rendu en mouvement sur le videoprojecteur ; le cout GPU reel sur sa machine.

## Laisse au constructeur

Les valeurs exactes des constantes du shader (largeurs de bord, plancher du pastel), tant que les defauts du tableau et les verifications tiennent.
Ecarts constates a l'implementation : `holo_sat` est un **multiple** (defaut 1) de la saturation propre au style (cartoon 0,9, pastel 0,4), pas un reglage a defaut variable ; **Oval n'a pas de style** (halo d'origine gele, ses curseurs et sa liste sont grises) ; la couleur d'un palier vient de son numero (derive lente avec le temps), pas de la teinte spatiale du halo ; l'aplat opaque est suivi dans #368.

Decisions mineures prises par Claude, a corriger si besoin : trois styles seulement (pas de « Peinture » ni « Neon plat » : le Neon est deja un type) ;
contour par lumiere negative bornee plutot qu'une passe de contour ; halo toujours additif.
