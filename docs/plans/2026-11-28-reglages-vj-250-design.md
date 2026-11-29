# Reglages VJ : moins d'onglets, un onglet Son lisible, un Affichage sans scroll (#250)

## Intention
L'espace de controle VJ (`gui/gui_vj.py`, `build_master_panel`) a **9 onglets** : Masters, Live, Audio, Compo, Auto, Memoires, Historique, Affichage, Rec. Constat de
l'utilisateur : trop d'onglets, certains trop charges ; l'onglet Audio porte trois lignes d'information (sources, effets, mesures des phases) en gris et en petit :
« rien ne ressort », il n'en utilisait aucune ; Historique prend un onglet entier pour une liste de 4 lignes ; Affichage est un fourre-tout qu'il faut scroller
(entree audio, synchro avance / pulsation, puis diagnostic, rapport de bug, automations, medias, QR).

## Decisions (utilisateur)
- Garder **les trois lignes d'information**, au moins pour essayer (c'est parce qu'elles n'etaient pas lisibles qu'il n'en utilisait aucune).

## Decisions (Claude, a corriger si besoin)
- **7 onglets** (au lieu de 9) : **Masters** (inchange) · **Live** (inchange) · **Son** (l'actuel Audio + l'entree audio et la synchro, prises a Affichage) · **Look**
  (Compo + Auto reunis : meme nature, des deformations et des teintes) · **Rappel** (Memoires de masters + Historique des scenes : deux facons de rappeler un etat) ·
  **Affichage** (allege) · **Rec** (inchange). L'historique n'a plus un onglet a lui seul. (6 si l'on veut : Rappel dans Masters, a voir selon la hauteur.)
- **Onglet Son** (de haut en bas) : « Detecteur » (curseur Kick + voyant, case Phases auto, **phase en cours en grand**, accent) ; « Ce que le son pilote » : trois blocs
  lisibles, un par ligne d'information ; « Entree audio » ; « Synchro » (mode, avance auto, pulsation) : ces deux derniers deplaces depuis Affichage.
- **Trois blocs lisibles** : chacun = un titre (corps du theme, gras), puis ses elements **un par ligne** (au lieu de « a | b | c » sur une ligne grise),
  couleur de texte normale (pas la couleur « attenuee »), taille du corps (pas « petit »). Contenu : **Sources** (qui pilote le fond et le logo, selon la phase),
  **Effets** (ce que la phase change : tempo, reactivite, effets, fond, teinte ; x1,00 = rien ne change), **Mesures** (kicks par seconde, energie, montee 8 s / 20 s :
  pourquoi une montee n'est pas vue). Les textes eux-memes (`core/explain.py`) ne changent pas ; une fonction pure `explain.lines_of(texte)` les decoupe en (titre,
  lignes). Les infobulles restent.
- **Affichage** : apres le deplacement, il reste Diagnostic + rapport de bug, Automations actives, Recuperer les medias, QR : il **tient sans scroll** a la hauteur
  par defaut du panneau (mesure a l'implementation : hauteur requise <= hauteur minimale du panneau).
- **Mecanisme** : `gui_audio` construit l'entree audio et la synchro dans un cadre a part (`tab_sync`), cree avec la fenetre comme `tab_aff` ; l'onglet Son le pose
  (meme technique que `fill_7` pour Affichage : on ne re-parente pas un widget Tk). Variables et liens (`bind_param`, voyants mis a jour par le pont) inchanges.
  `setattr(s, "master_tab", index)` : l'index change avec l'ordre ; les references aux anciens noms d'onglets (palette Ctrl+K, aide, tests, fiches) sont mises a jour.
- Rien a migrer (interface seulement : aucun reglage, aucune scene, aucun preset).

## Hors perimetre
Contenu de Masters, Live et Rec ; reformulation des textes ; refonte des onglets Effets / Logo / Aura (reglages de la partie OVERLAY, pas de l'espace VJ) ;
apprentissage des seuils.

## Verifications
Pures : `explain.lines_of` (titre + une ligne par element, texte sans « | », vide ou « - » = pas de ligne, aucun element perdu pour chacun des trois textes reels).
GUI (fenetre reelle) : les 7 onglets dans l'ordre ; Rappel contient les 8 memoires et la liste de l'historique (double-clic = rejouer, Retour) ; Son contient les
trois blocs, l'entree audio, la synchro ; Affichage ne contient plus l'entree audio ni la synchro et n'a pas d'ascenseur a la hauteur par defaut ; les voyants
(phase, sources, effets, mesures, avance, pulsation) se mettent toujours a jour ; couleur et police des blocs = couleur normale et corps. Non verifie (materiel) :
la lisibilite en vrai sur l'ecran de regie (taille, contraste), a juger a l'oeil.
