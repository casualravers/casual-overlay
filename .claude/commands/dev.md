---
description: Developpe des tickets prets (numeros, intervalle) en autonomie, une seule PR, fusion sans squash
argument-hint: [405 397 | 448-461 | 448-461 --sans-merge]
---

Tickets a developper : $ARGUMENTS

Travaille en **autonomie** sur tous ces tickets, **les uns a la suite des autres**, dans **une seule branche et une seule PR**. Ne me pose pas de question en route sauf blocage reel (voir « Quand s'arreter »).

## 1. Lire l'entree

- Numeros (`405 397`, `#12, #15`) et/ou intervalles (`A-B`, `A..B`, `A a B`) : meme syntaxe que `/affiner`, melanges permis. Pas de texte libre : si l'entree n'est pas faite de numeros, dis-le et arrete-toi.
- Option `--sans-merge` : fais tout jusqu'a la PR verte, puis arrete-toi **sans fusionner** et dis-moi que c'est pret.
- Ignore les numeros qui sont des pull requests ou des tickets deja fermes (dis-le dans le compte rendu).
- Ne developpe que des tickets **prets** (carte « Pret » du board, spec dans le corps, pas de question ouverte). **Verifie ca AVANT toute autre action**, des que la commande est tapee (`gh project item-list` pour les cartes, lecture des corps). S'il y a des tickets pas prets (« Vrac », « A specifier », spec a trancher, questions ouvertes), **dis-le tout de suite** (liste #numero : raison) et **demande-moi de confirmer, dans un formulaire** (outil de questions : « continuer sans eux » recommande / « m'arreter, je lance /affiner »), **avant de creer la moindre branche**. Sans ma confirmation, ne commence rien. Une fois confirme, ces tickets sont sautes et repris dans le compte rendu. Ne devine jamais une spec.

## 2. Preparer

- Lis chaque ticket (corps et commentaires) et la fiche de son theme (`docs/fonctions/`) avant de le toucher.
- **Ordre** : respecte les dependances annoncees (« depend de #N », « apres #N ») ; a defaut, regroupe les tickets qui touchent les memes fichiers et traite les plus petits d'abord. Annonce l'ordre en une ligne.
- `git fetch`, puis un **worktree dedie** depuis `origin/main` (`git worktree add ..\casual-overlay-<sujet> -b <branche> origin/main`) : jamais de commit sur `main`, jamais dans le dossier principal. Branche : `lot-<premier>-<dernier>` (ou `dev-<N>` pour un seul ticket).
- Ouvre un **registre de progression** dans le scratchpad (une ligne par ticket : fait / saute / en cours, hash du commit) pour reprendre apres une compaction du contexte.

## 3. Pour chaque ticket, dans l'ordre

1. Carte du board en « En cours » et statut natif « In progress » (ids : section « Commandes Claude Code (/affiner, /dev) » de `docs/fonctions/outillage.md`).
2. Developpe selon les criteres d'acceptation du ticket. `core/` (Python pur) : test d'abord (TDD), il doit echouer avant le code. GUI, shaders, moteur : tests de mise en page / de rendu quand c'est possible. Corrige les bugs par `systematic-debugging` (cause racine avant correctif).
3. Respecte CLAUDE.md : francais SANS accents dans docs, commentaires et messages ; nouvelle verification inscrite dans `SUITE` (et `PURES` si pure) de `tools/check_gl.py` ; fiche du theme mise a jour (une ligne dans l'index de CLAUDE.md seulement si c'est un nouveau theme) ; notes dans `sources/audio2wave/VENDORED.md` si un fichier d'audio2wave est modifie.
4. Verifie : `tools/check_gl.py --pur`, puis `--seulement <motif>` pour la zone touchee. Un seul `check_gl.py` a la fois.
5. **Un commit par ticket**, message en francais sans accents se terminant par `(Refs #N)`, avec la ligne `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Ne melange jamais deux tickets dans un commit.
6. Carte du board et statut natif suivent (« In review » a l'ouverture de la PR).

## 4. Quand s'arreter sur un ticket (puis passer au suivant)

Ne bloque pas tout le lot pour un ticket : **saute-le, laisse un commentaire sur le ticket** (ce qui bloque, ce que tu as essaye), remets sa carte en « Pret », et continue. Cas : spec contradictoire avec le code, decision de conception qui change le resultat et que le ticket ne tranche pas, test qui reste rouge apres trois tentatives, perimetre qui deborde sur un autre ticket. Un echec qui existe aussi sur `origin/main` n'est pas le tien : note-le, ne le « corrige » pas.

## 5. Finir : une seule PR

1. Fusionne `origin/main` dans la branche (resous les conflits ; au moindre doute, relance les tests de la zone). Si `main` a avance pendant le travail, refais-le avant de pousser.
2. Lance la **suite complete** `tools/check_gl.py --sans-pur` en arriere-plan (une seule a la fois) ; ne touche a rien d'autre pendant ce temps. Tout echec est lu : le tien se corrige, un echec connu ou present sur `main` se note.
3. Pousse la branche et ouvre **une PR** avec le gabarit du depot : resume (une ligne par ticket), `Refs #N` pour chacun, theme, ce qui a ete verifie, **liste de controle de ce qui demande du materiel**, ligne « Non verifie » explicite, tickets sautes et pourquoi. Lie-la avec `mcp__ccd_pr__bind_pr`.
4. Attends les huit controles verts de la CI (`mcp__ccd_pr__get_status`, pas de sondage maison). S'ils echouent : corrige, pousse, recommence.
5. Fusionne avec **`gh pr merge <n> --merge`** : un **merge commit, JAMAIS de squash** (l'historique garde un commit par ticket). Jamais `--admin`, jamais de push force.
6. Apres la fusion, pour chaque ticket **fait** : label `a-tester`, issue **fermee** (terminee), statut natif « Done », carte « A tester ». Un ticket saute reste ouvert en « Pret ».
7. Mets a jour le dossier principal depuis `origin/main` (`git merge --ff-only`) sauf conflit avec le travail d'une autre session ; retire le worktree et la branche locale.

## 6. Compte rendu final (court)

Tableau `#numero titre : fait / saute (raison)`, lien de la PR, resultat des tests (et echecs connus), **ce qui n'est pas verifie** (rendu a l'ecran, projecteur, micro) et ce que je dois essayer en vrai.

Regles du depot : jamais de commit sur `main`, un seul `check_gl.py` a la fois, rien de pousse hors de cette branche, ne touche pas aux worktrees des autres sessions.
