# Effets complementaires : onze effets sur l'image composee (#429 a #432)

Onze effets en plus de wobble, ripple, chroma et glitch, regroupes dans l'onglet **Extra FX** de l'overlay. Tous COUPES par defaut ; une seule table (`core/xfx.py`, `EFFECTS`) fait foi : la table des reglages
(`params_schema`), les automations, l'onglet de la GUI, les tests et cette fiche en sont derives.

| Famille | Effet | Ce qu'il fait |
|---|---|---|
| Chroma | **Radial chroma** | les canaux R / V / B s'ecartent du centre vers les bords (lineaire a carre selon `Curve`) |
| Chroma | **RGB trail** | le rouge et le bleu trainent derriere l'image (recursif sur l'image precedente : persistance = 1 - 1 / `Delay`) |
| Chroma | **Kick invert / poster** | sur un kick, inversion ou posterisation (2 a 8 niveaux), retombee amortie ; **limiteur du strobe** (jamais plus de 3 coups par seconde) |
| Ripple | **Shockwave** | un anneau part du centre (ou du logo) a chaque kick, plusieurs anneaux coexistent (4 au plus) |
| Ripple | **Drops** | gouttes a des endroits tires au hasard (kick, frappe aigue ou hasard), cercles qui s'estompent (8 au plus) |
| Glitch | **Slice shift** | tranches horizontales decalees, graine changee tous les N temps |
| Glitch | **VHS** | lignes de balayage, neige, tremblement de tracking (trois reglages independants) |
| Glitch | **Stutter** | l'image precedente reste figee quelques images sur certains temps (mode Freeze ou Echo) |
| Wobble | **Jelly** | ressort amorti excite par les kicks (depassement puis retour) |
| Wobble | **Twist** | torsion d'autant plus forte qu'on est pres du centre, trois lobes qui tournent |
| Wobble | **Shear wave** | les lignes se decalent horizontalement en vague |

## Architecture

- **Python pur** (`core/xfx.py`) : `Spring` (Jelly), `Stutter`, `Rings` (anneaux et gouttes, file plafonnee), `FlashEnv` (eclair du kick), `Engine.update(...)` qui rend une `Frame` (une valeur par uniform). Le hasard a une **graine fixe** (reproductible) ; le temps est injecte. Les phases de Twist et Shear sont prises modulo un tour : l'image ne s'enroule jamais, aucune perte de precision.
- **Moteur** (`engine/render.py`, `Renderer._xfx_frame`) : alimente `Engine.update` (kicks, frappes aigues, basses, temps courant `bar_pos`, centre du logo, limiteur du strobe) puis copie la `Frame` dans les uniforms `u_x_*` de `post.frag`. Aucun effet actif : un seul uniform (`u_x_on` = 0), l'image est **identique** a celle d'avant.
- **Shader** (`gl_shaders/post.frag`) : les DEFORMATIONS (`fx_uv`) modifient les coordonnees lues apres la composition et le drop (repli en miroir : jamais de bord etire) ; le chroma radial est dans `layer_fx` ; les effets de COULEUR (traine, VHS, kick invert, saccades) passent apres la composition. La traine RGB et les saccades relisent l'image finale precedente (`u_prev`) : `xfx.needs_prev(p)` garde le ping-pong de textures de la trainee de la composition.
- **Reglages** : `rchroma_*`, `rgbtrail_*`, `kinv_*`, `shock_*`, `drops_*`, `slice_*`, `vhs_*`, `stutter_*`, `jelly_*`, `twist_*`, `shear_*` (un `<effet>_on` chacun) et `xfx_react`. Portee `look` : captures par les presets overlay et les scenes. Chaque curseur continu a sa courbe d'automation (coupee par defaut) ; interrupteurs, entiers et durees sont exclus avec leur raison (`NON_AUTOMATABLE`).

## Decisions

- **Image entiere, pas par couche** : ces effets agissent sur le fond ET le logo ensemble. Pas de lignes « Like background / Like logo » dans la table de routage ; une seule reaction au son (`xfx_react` : 0 = intensite reglee seule, les kicks restent les declencheurs ; 1 = l'intensite suit les basses).
- **Stutter** : le mode « retour en arriere » d'une vraie rediffusion demanderait un historique de plusieurs images ; les deux modes sont `Freeze` (l'image precedente reste) et `Echo` (une image sur deux).
- **Cout GPU** (1080p, AMD integre, base mesuree avant et apres) : chaque effet +0,4 a +1,0 ms, les onze ensemble +2,6 ms ; declare dans `core/safety.py` (`XFX_COST_MS`).
- **Securite** : Kick invert passe par `StrobeLimiter` du moteur et ne declenche jamais plus de 3 coups par seconde, quelle que soit la duree reglee.

## Tests

`check_xfx_pure` (table, ressort, saccades, anneaux, limiteur, graine, phases, Phrase hit), `check_xfx_rendu` (chaque effet change l'image, coupe ou a 0 : image identique, traine RGB, saccades), `check_gui` (onglet), `check_automation_couverture`, `check_params_schema`. Une planche de rendu reel (les onze effets cote a cote) a ete faite a la main avec le vrai moteur pour valider les rendus a l'oeil ; elle n'est pas un outil du depot.
