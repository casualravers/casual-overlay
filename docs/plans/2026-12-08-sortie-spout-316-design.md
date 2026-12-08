# Sortie Spout vers MadMapper (issue #316)

## Objectif

Publier l'image finale de la projection par **Spout** (partage de texture GPU sur Windows) pour s'en servir comme source dans MadMapper et mapper des
volumes. Aujourd'hui l'image n'est envoyee que vers la fenetre.

Criteres de reussite :
- une case « Sortie Spout » : MadMapper voit un expediteur « casual-overlay » et affiche l'image, sans latence ni capture d'ecran ;
- l'image a une **taille fixe a part**, independante de la fenetre (que l'on peut reduire ou cacher derriere MadMapper) ;
- sans le module Spout (ou hors Windows), la case est grisee avec une explication, le reste du programme ne change pas.

Hors sujet : NDI (autre PC, autre ticket si besoin), recevoir un flux Spout, envoyer le HUD ou les barres de debug.

## Approches

1. **Cible hors ecran dediee** (choisie) : le rendu dessine UNE fois par image vers une texture a la taille Spout, la texture est envoyee, la fenetre en
   recoit une copie reduite (`Renderer.blit_fit`). Meme mecanisme que l'enregistrement (`RecordingRun`).
2. Envoyer la fenetre redimensionnee : la nettete depend de la taille de la fenetre. Ecarte (l'utilisateur veut une taille fixe).
3. Dessiner deux fois (fenetre + Spout) : les animations (integrees image par image) avanceraient deux fois trop vite, le GPU travaillerait double. Ecarte.

## Decisions de l'utilisateur

- Taille fixe a part (pas la fenetre).
- **Pendant un enregistrement, Spout continue avec le format de l'enregistrement** : l'enregistrement garde la cible (un seul rendu par image), Spout
  envoie son image ; la taille de l'expediteur change donc le temps de l'enregistrement (a eviter en plein mapping ; a noter dans l'aide du reglage).

## Conception (choix de l'assistant, a corriger si besoin)

- `core/spout.py` (pur) : table des tailles `SIZES` (1280x720, 1920x1080 par defaut, 2560x1440 : toujours 16:9, donc pas de rognage `video_cover`), nom de
  l'expediteur `SENDER_NAME = "casual-overlay"`.
- `core/params_schema.py` : `spout_on` (0/1) et `spout_size` (liste), portee `device` (sauves, hors presets et scenes, comme `qr_on`).
- `engine/deps.py` : `SpoutGL` importe en facultatif (`None` si absent, `MISSING`), ajoute a `requirements-gl.txt` avec un marqueur Windows.
- `engine/spout.py` : `SpoutControl` (comme `RecordingControl`) : `frame_target` (cible recording, sinon cible Spout, sinon fenetre), `after_draw` (envoi de
  la texture, puis copie dans la fenetre), creation / liberation de la cible quand le reglage ou la taille change, `close` a la fermeture de la
  projection. Une erreur d'envoi : message unique (`s.status["msg"]`) et sortie coupee, jamais de plantage de la projection.
- `engine/projection.py` : la boucle appelle `spout.frame_target` / `spout.after_draw` autour de `Renderer.draw`, a cote de l'enregistrement.
- GUI : une case et une liste dans l'onglet Rec de `gui/gui_vj.py` (ou la zone Projection : au choix du constructeur), grisees sans Spout.
- Sortie seulement quand la projection est demarree.

## Risques et verification

- **Premier essai du plan** (jetable, avant tout code) : `SpoutGL` 0.1.2 (wheel Windows pour Python 3.12 trouvee) avec le contexte OpenGL de moderngl :
  envoi d'une texture moderngl (`sendTexture` ou `sendFbo`), orientation de l'image (inversion verticale), partage de contexte.
- Tests purs : table des tailles, valeurs par defaut, validation des reglages. Test moteur (llvmpipe, sans Spout) : choix de la cible (enregistrement >
  Spout > fenetre), liberation, un seul rendu par image.
- **Non verifie automatiquement** : reception reelle dans MadMapper, cout GPU sur la machine de la soiree, orientation de l'image vue de MadMapper.
