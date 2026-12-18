---
description: Affine des tickets (numeros, intervalle) ou transforme des notes brutes en tickets prets
argument-hint: [405 397 | 448-461 | notes en vrac]  [--maquettes]
---

Entree : $ARGUMENTS

**Reconnais d'abord le type d'entree** (annonce-le en une phrase, ne me demande pas) :

- **Numeros** : uniquement des nombres, eventuellement precedes de `#` et separes par des espaces ou des virgules (`405 397 303`, `#12, #15`).
- **Intervalle** : `A-B`, `A..B` ou `A a B` (ex. `448-461`) : tous les tickets de A a B inclus. Les melanges sont permis (`405 448-461 303`). Ignore les numeros qui sont des pull requests, ou des tickets deja fermes sans le label `a-tester` (dis-le dans le compte rendu).
- **Notes brutes** : tout le reste (texte libre, une ou plusieurs lignes). Ce ne sont PAS des consignes d'implementation.
- **Option `--maquettes`** (a part, n'importe ou dans l'entree) : voir « Maquettes ».

Dans tous les cas : **ne code rien**, ne prends aucun ticket, ne fusionne rien. Toute proposition, tout choix que tu me soumets passe par un **formulaire** (outil de questions, 4 par tour au plus, recommandation en premier), jamais par une simple liste dans le texte.

## Cas 1 et 2 : tickets existants (numeros ou intervalle)

Pour chaque ticket :

1. **Lire** : `gh issue view N --json title,state,labels,body,comments`.
2. **Verifier dans le code** (greps, fiches de `docs/fonctions/`, fichiers cites) ce qui existe et ce que le ticket vise.
3. **Contradictions et doublons** : cherche dans les tickets ouverts (`gh issue list --search`), les tickets fermes `a-tester` et `docs/plans/` ce qui touche le meme sujet ou se contredit (ex. un ticket qui change un reglage pendant qu'un autre reorganise l'onglet qui le porte). Un doublon : propose-moi de fusionner (formulaire). Une contradiction : signale-la dans les deux tickets (« a coordonner avec #N ») et dans le compte rendu.
4. **Questions avant de reecrire** (formulaire) : seulement celles dont la reponse change ce qui est construit ; regrouper celles de tous les tickets dans les memes tours ; pour le trivial, decider moi-meme et le dire.
5. **Reecrire** (`gh issue edit N --title ... --body-file ...`, fichier UTF-8 sans BOM) : Ce que je veux voir (texte d'origine garde), Contexte, Comportement attendu (criteres testables), Decisions prises, **Depend de** (voir ci-dessous), Pistes (fichiers, fiches), **Pieges connus**, Hors perimetre, Verification avec ligne « non verifie » pour le materiel. Titre clair, sans « Idee : ».
   - **Depend de** : une ligne `Depend de : #N, #M` ou `Depend de : aucun`, que `/dev` lit pour fixer l'ordre. Signale aussi les tickets qui touchent les memes fichiers (« meme PR conseillee que #N »).
   - **Pieges connus** : recopie les pieges de la fiche du theme (`docs/fonctions/`) et de CLAUDE.md qui concernent ce ticket (ex. regles d'interface « les boutons ne bougent pas », « un seul check_gl.py a la fois », fichiers d'audio2wave a noter dans `VENDORED.md`), pour que le developpement ne retombe pas dedans.
6. **Trop gros** : le ticket garde le premier lot, les suivants deviennent de nouveaux tickets qui citent le parent et ce dont ils dependent.
7. **Un ticket ferme `a-tester` que mes remarques contredisent** : le rouvrir (label retire, carte « En cours », statut « In progress ») avec un commentaire qui precise.

## Cas 3 : notes brutes

1. **Decouper** en demandes distinctes (une ligne = une demande, sauf deux lignes du meme sujet : les regrouper). Annoncer le decoupage en une phrase.
2. **Verifier dans le code** ce que chaque demande vise.
3. **Questions avant de creer quoi que ce soit** (formulaire, memes regles).
4. **Creer un ticket par demande**, au meme modele qu'au cas 1 (`gh issue create --body-file`), labels `idee` + un theme (`gui`, `vj`, `visuel`, `audio`), `bug` en plus pour un defaut. Si une demande concerne un ticket existant (meme sujet, ou ticket ferme `a-tester` que la note contredit), le **mettre a jour ou le rouvrir** plutot que d'en creer un doublon, et applique le point 3 des cas 1 et 2 (contradictions et doublons).

## Effort et checklist « pret » (cas 1, 2 et 3)

- **Effort** : un label grossier `effort-s` (un fichier, moins d'une heure), `effort-m` (quelques fichiers, une demi-journee) ou `effort-l` (transverse, moteur + GUI + migration). Retire l'ancien label d'effort s'il y en a un. `effort-l` est un signal pour decouper.
- **Checklist « pret »** avant de passer un ticket en « Pret » : criteres d'acceptation **testables** ; fichiers et fiches cites ; ligne `Depend de` ; hors perimetre ; ligne « non verifie » ; **aucune question ouverte**. S'il manque quelque chose, le ticket reste en « A specifier » (carte) et le compte rendu liste ce qui manque.

## Maquettes (option `--maquettes`)

Pour un ticket qui change un **aspect** (icone, effet, mise en page, forme de courbe), produis **2 ou 3 images a comparer** avant de figer la spec (rendu synthetique ou dessin : `--screenshot`, scripts du scratchpad, `show_widget`), envoie-les-moi et pose la question de choix dans un formulaire. La proposition retenue est decrite dans le ticket. Sans l'option, ne fais pas de maquette sauf si le choix l'exige vraiment.

## Dans tous les cas

- **Board** : carte en « Pret » (si la checklist passe) et statut natif « Todo » (ids : section « Commandes Claude Code (/affiner, /dev) » de `docs/fonctions/outillage.md` ; `gh project item-add` pour un ticket neuf, puis `item-edit`). Cree les labels d'effort s'ils manquent.
- Tout est ecrit en francais SANS accents (corps des tickets, commentaires).
- Si rien n'est exploitable (numeros introuvables, texte vide), le dire et s'arreter.
- **Compte rendu court** : une ligne par ticket (`#numero titre`, effort, dependances), ce qui a ete regroupe ou decoupe, les contradictions et doublons trouves, ce que j'ai decide sans toi, les interpretations a relire, les tickets rester « A specifier » et pourquoi.
- **Lots de PR proposes** : regroupe les tickets prets par fichiers touches et par theme, et donne pour chaque lot la commande `/dev` prete a copier (ex. `/dev 448-461`), en respectant les dependances.
