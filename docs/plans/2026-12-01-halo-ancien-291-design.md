# Halo : case a cocher pour retrouver l'ancien rendu (#291)

Spec validee dans le chat le 2026-12-01.

## Intention

Les retouches du halo holographique depuis le 25/11 (#240 anneaux qui suivent le contour, #256 irregularites, #263 psychedelique, #278 hautes intensites)
ont change le rendu. Une case a cocher dans les reglages du halo redonne le rendu d'origine, celui du commit `4ad3246`, pour le comparer ou le retrouver en soiree.

## Approche (une seule voie sensee)

Le champ des anneaux n'est plus calcule de la meme facon (jump flooding au lieu des mipmaps du logo) : le regler ne ramene pas l'ancien rendu. On garde donc
l'ancien code, a cote du nouveau.

- `gl_shaders/holo_legacy.frag` : l'ancien `holo.frag` tel quel (commit `4ad3246`), lit les mipmaps du logo, pas de jump flooding.
- Reglage `holo_legacy` (table `core/params_schema.py`, 0 ou 1, defaut 0, sauve avec la scene comme les autres reglages du halo).
- `engine/render.py` : case cochee = programme `holo_legacy` avec ses anciens uniforms (`u_holo_reach`, `u_holo_center`, `u_holo_lod0`), sans les passes du jump flooding.
- `gl_shaders/post.frag` : uniform `u_holo_legacy`. Coche : ancienne formule de lumiere `irid * (0.32 * env + 1.5 * fringe * env^2) * intensite * open`, franges a la puissance 3,
  sans plafond de la lumiere lointaine (#240) ni compression des hautes intensites (#278). Decoche : le code actuel, inchange.
- GUI (onglet Logo, section Halo) : case « Halo d'origine (avant #240) » ; `holo_wobble` et `holo_wobble_speed` grises quand elle est cochee (inexistants dans l'ancien rendu).

## Ce qui ne change pas

- Intensite, portee, deformation, poussiere, vitesse, reactions audio (lignes de routage) et automations marchent dans les deux modes.
- Plages des curseurs : celles d'aujourd'hui.
- Full Randomizer : ne coche jamais la case.

## Hors perimetre

Pas de nouveau reglage, pas de retour en arriere sur #260 (plage de vitesse) ni sur les routages.

## Verification

- Test pur : le reglage existe (defaut 0, plage 0..1), est valide et sauve avec la scene ; le Randomizer ne le coche pas.
- Rendu : case decochee = image identique a avant (planche de preuves) ; case cochee = image du commit `4ad3246` (a l'oeil, meme scene, `tools/planche.py` ou script de comparaison).
- Non verifie automatiquement : le rendu sur le videoprojecteur avec la vraie musique.