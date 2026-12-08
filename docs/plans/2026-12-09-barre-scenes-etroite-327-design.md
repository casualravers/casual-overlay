# Barre des scenes a l'etroit (#327), partie 1 : barre compacte

## Intention

En demi-ecran (~960 px, la fenetre ne descend pas sous `MIN_WIN_W` = 940) la premiere ligne n'a presque plus de place pour la bande des touches de scene : les boutons
a largeur fixe passent d'abord (la bande est posee en dernier) et ce qu'ils laissent est quasi nul. Avec un set long, on ne voit plus les scenes. Le but : une barre
**sur une seule ligne**, compacte, qui laisse a la bande de quoi montrer plusieurs scenes en demi-ecran.

## Perimetre

- **Cette partie** : barre compacte (option 2 choisie par l'utilisateur) et suppression du titre « SCENES ».
- **Plus tard, a part** : portions repliables de l'interface. La Bibliotheque a deja son bouton « Bibliotheque ◀ / ▶ » ; les autres zones a replier seront decidees apres
  (l'issue #327 reste ouverte pour cette seconde partie).

## Objectifs

- Titre « SCENES » supprime (etiquette non cliquable qui n'apporte rien).
- Ce qui prend de la place a droite et a gauche est raccourci, sans perdre de fonction :
  - bouton de projection : `Demarrer la projection` / `Arreter la projection` -> `▶ Projeter` / `■ Arreter` (largeur fixe plus petite) ;
  - voyant de kick : `● 128 BPM` seul (largeur reduite) ; la cassure et la montee s'affichent par un symbole court (`▼` cassure, `▲` MONTEE) au lieu du mot ;
  - « reglages VJ ▾ » et « ▾ Etendre / ▴ Reduire » regroupes dans **un seul menu `≡`** (entree « Etendre / Reduire le panneau » en tete, puis les reglages VJ) ;
  - nom du set tronque plus court dans le bouton SET.
- Acceptation mesurable : a 960 px de large, la bande des scenes fait **au moins 300 px** (plusieurs touches visibles) et les fleches ◀ ▶ restent la quand tout ne tient pas.

## Non-objectifs

- Pas de deuxieme ligne, pas de changement de mise en page selon la largeur (le meme dessin partout).
- Aucune fonction supprimee : tout reste accessible, certaines a un clic de plus (le menu `≡`).
- Les repliables (partie 2) ne sont pas traites ici.

## Contraintes

- Regle « les boutons ne bougent pas » : largeurs fixes, la place du Verrou toujours reservee, aucun texte variable sans largeur fixe.
- Les references au texte du bouton de projection (`skin.PRIMARY`, tests, README, CLAUDE.md, fiches) sont mises a jour.
- Francais sans accents dans le code et les messages (les symboles `▶ ■ ▼ ▲ ≡` sont des caracteres, pas des lettres accentuees).

## Approches

1. Barre sur deux niveaux quand c'est etroit : bande sur toute la largeur, mais une ligne de plus et une mise en page qui change selon la largeur. Ecartee par l'utilisateur.
2. **Une seule ligne compacte** (retenue par l'utilisateur) : libelles courts, menu regroupe ; pas de ligne en plus.
3. Toujours deux lignes : constant mais ~36 px de hauteur perdus en permanence. Ecartee.

## A la charge du constructeur

Les libelles exacts et les largeurs (les chiffres ci-dessus sont des points de depart a ajuster a la mesure pour atteindre les 300 px), le contenu exact du menu `≡`,
et l'infobulle de chaque element raccourci.
