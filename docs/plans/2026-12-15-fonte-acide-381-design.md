# Fonte acide : cout GPU et nouveaux rendus (#381)

## Le probleme

Meme demande que pour Cells (#380) : mesurer le cout de la fonte acide (`melt_*`, touche M), l'optimiser si besoin, et la retravailler avec une maquette d'abord (pas d'obligation de rester iso).

## Mesures (1080p, ce PC, fonte au plus profond du cycle)

La fonte n'est active que pendant son cycle (`u_melt` suit un triangle sur `melt_period`) : les mesures forcent `Renderer._melt_t = 0.47` (profondeur maximale). Cout = scene avec fonte - la meme scene sans fonte.

| Cas | Sans pre-rendu du logo | Avec pre-rendu (#380) |
|---|---|---|
| Scene « light aura slow melt » complete (halo + contour lumineux) | +0,58 ms | +0,04 ms |
| Scene « Scene 51 » complete (halo + cellules + contour + les 5 effets) | +0,78 ms | +0,12 ms |
| Fonte seule | ~0 ms | ~0 ms |
| Fonte + contour lumineux (effet « logo » actif) | +0,72 ms | +0,49 ms |
| Fonte + halo | ~0 ms | ~0 ms |
| Fonte + halo + contour | +0,60 ms | +0,16 ms |
| Fonte seule, `melt_scale` 0,75 / 1,0 / 1,95 | +0,07 / +0,07 / +0,06 ms | +0,09 / +0,16 / +0,18 ms |

**Conclusion : la fonte acide est bon marche** (au pire +0,8 ms, sans pre-rendu et avec contour lumineux). Son champ (`melt_field`, trois octaves de bruit de valeur) est trop simple pour valoir une optimisation, et le pre-rendu de #380 la couvre deja. **Pas d'optimisation a faire** ; le budget de securite (`core/safety.py`, fonte = 1,5 ms) la surestime legerement, sans consequence. Le ticket se concentre donc sur le rendu.

## Nouveaux rendus (la maquette = de vrais rendus du moteur)

Un reglage `melt_style` (liste, comme `cell_style`) ; **Acide reste le defaut** (le rendu d'avant : les scenes existantes ne changent pas). Planche `melt_planche_2.png` : trois niveaux de `melt_depth` (0,35 / 0,6 / 0,9), meme logo, meme fond. Chaque nouveau style ferme les formes coupees par la silhouette des lettres par un trait d'environ 1,5 pixel (demande de David pour Cells), quelle que soit la taille a l'ecran.

| Style | Idee |
|---|---|
| 0 Acide (actuel) | trous ronges par un acide, lisere vert qui brille ; a profondeur 0,9 le logo disparait entierement |
| 1 Cire qui coule | chaque colonne a sa coulee : le bord bas des lettres s'allonge en gouttes qui s'amincissent et finissent en bulbe, reflet sur les gouttes ; les lettres restent lisibles |
| 2 Glitch | bandes horizontales qui glissent, separation rouge / bleu, quelques bandes eteintes, balayage ; ca bouge par pas |
| 3 Cendre | le logo se consume du bas vers le haut : carres qui retrecissent, braise (couleur de l'acide) puis cendre noire |

Observation : la cire change peu avec la profondeur (les gouttes s'allongent mais les lettres restent entieres) ; si on la veut plus dramatique, on peut aussi amincir le haut des lettres.

## Prototype (ce qui est dans la branche)

`core/melt_styles.py` (liste, defaut `acid`), parametre `melt_style` dans la table, uniform `u_melt_style` dans le moteur, trois fonctions de style dans `scene.frag` (`melt_wax`, `melt_glitch`, `melt_ash`, appelees tout au debut de `logo_at` : elles lisent le logo seul). **Pas encore fait** (apres le choix de David) : liste « Style » dans l'onglet fonte, noms anglais dans `core/labels.py`, tests, doc, PR ; et le branchement des styles apres les autres etapes de `logo_at` (remplissage, vague de lettres, cellules : aujourd'hui les nouveaux styles les ignorent).

## Decisions (David : « garde les tous »)

Les trois styles (cire, glitch, cendre) sont gardes, Acid reste le defaut et n'est pas modifie (pas de trait de bord ajoute a Acid). Liste « Style » dans la GUI, noms anglais (Acid, Wax, Glitch, Ash). Reste a l'etat de limite connue : les trois nouveaux styles remplacent le remplissage, la vague de lettres et les cellules pendant la fonte.

## Ancien point a decider

- Quels styles garder (parmi cire, glitch, cendre) et quoi changer dans leur rendu.
- Acide : on le garde tel quel (defaut), ou on lui ajoute aussi un trait de bord ?

Non verifie : l'aspect en mouvement ; le cout des trois nouveaux styles (leurs prises de texture multiples sont a mesurer apres choix).
