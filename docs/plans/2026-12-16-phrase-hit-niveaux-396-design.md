# Phrase hit : niveaux bas et haut reglables (#396) : design

Refs #396, suite de #266 / #337 / #349. Une seule PR (spec + code), validation de la spec dans le chat.

## But
Le creneau « Phrase hit » vaut aujourd'hui 0 % pendant la phrase et 100 % sur ses dernieres mesures. On veut deux niveaux **libres** (par exemple 20 % puis 80 %), regles en **deplacant deux lignes a la souris** dans la fenetre de courbe ; **croiser les deux lignes inverse** le creneau (pas de bouton). Decision de David (issue #396).

## Donnees
- Le creneau devient `gate = {"phrase": int, "last": float, "low": float, "high": float}` : `low` = niveau hors creneau (pendant la phrase), `high` = niveau dans la partie « last ». Fractions 0..1 de la plage du reglage. `high < low` = creneau inverse.
- **Defauts 0 et 1, et on ne les ecrit pas** : une entree sans `low` / `high` vaut 0 et 1 ; une entree dont les niveaux sont 0 et 1 est ecrite comme avant (`{"phrase", "last"}`). Une ancienne courbe est donc relue et recapturee **a l'identique**.
- Valeur invalide (non numerique, NaN, hors 0..1) : bornee a 0..1, sinon le defaut. Fusion des automations (`core/automation.py`), bibliotheque de formes (`core/curvelib.py`, comme le reste du geste), scenes, presets et memoires de masters passent par ces deux nettoyeurs : un seul code de validation (`clean_gate`, dans `core/barclock.py`, pur, utilise par les deux).

## Moteur (`core/barclock.py`, `core/automation.py`)
```python
def gate_value(phase, phrase, last, low=0.0, high=1.0) -> float   # low + (high - low) * rampe ; front net inchange (GATE_EDGE_BEATS)
def clean_gate(raw) -> dict | None                                 # phrase / last valides + low / high bornes, defauts omis
```
`AutomationEngine.step` passe `low` / `high` du creneau a `gate_value`. `gate_since` ne change pas.

## Onde de choc programmee sur un creneau (#337) : a trancher, je propose
Elle part **toujours au debut de la partie « last »** (le « coup » de fin de phrase), **quel que soit le sens des niveaux** : creneau normal ou inverse, meme depart, une seule fois, avec l'amplitude que la ligne a a cet instant. Raison : « Phrase hit » = un coup au moment de la fin de phrase ; partir a chaque changement de niveau ferait deux ondes par phrase. Si le niveau haut vaut moins que le bas (inverse), l'onde part donc avec le niveau haut (plus faible) : c'est le sens du dessin. *Cout si faux : un creneau inverse sur l'onde de choc donne un depart plus faible, a ajuster.*

## Fenetre de courbe (`gui/gui_curve.py`), geste Phrase hit
- Le trace montre le creneau (deja le cas) avec **deux poignees** : un rond sur le segment bas (au milieu de la partie hors creneau) et un sur le segment haut (au milieu de la partie « last »). La **ligne** de chaque niveau est le segment lui-meme ; le front est le trait vertical entre les deux.
- **Glisser** une poignee (ou n'importe quel point de son segment, zone de prise de ±10 px) deplace son niveau en continu, entre 0 et 100 %. Les deux segments occupent des zones x differentes, donc le clic en x designe la ligne meme quand les niveaux sont egaux. **Croiser** les lignes inverse le creneau : le dessin se refait tout de suite.
- **Aimantation** (propose : oui, discrete) a 0, 50 et 100 % dans ±2,5 % ; **Maj** maintenue pendant le glisser l'ignore.
- **Double-clic** sur une ligne = retour a sa valeur d'origine (bas 0 %, haut 100 %).
- Pendant le glisser et au survol, la ligne `readout` dit « Low : 20 %  (valeur) » / « High : 80 %  (valeur) » (meme format que les points : pourcentage + valeur du reglage). Le curseur de la souris devient une double fleche verticale au survol d'une ligne.
- Le texte d'aide du geste et la note de l'outil (« rien a dessiner ») sont remplaces par : « Glisse les deux lignes : bas pendant la phrase, haut sur sa fin. Croise-les pour inverser. » Une seule ligne (la fenetre ne change pas de taille d'un geste a l'autre).
- `set_gesture("gate")`, `set_phrase`, `set_hit` ecrivent le creneau complet (ils reconstruisent aujourd'hui `{"phrase", "last"}` : ils doivent garder `low` / `high`). Les niveaux survivent a un passage par un autre geste (memo, comme la phrase) et sont remis a 0 / 1 par « Free loop → Phrase hit » d'une courbe neuve.
- Les panneaux d'audio2wave n'ont pas ce geste (pas d'horloge musicale) : rien a y changer.
- Largeur / hauteur de la fenetre inchangees (aucun widget ajoute).

## Tests
- Pur : `gate_value` avec (low, high) donne bas hors creneau et haut dedans, 0 et 1 par defaut (identique a l'ancien), inverse quand high < low, bornes ; `clean_gate` : ancienne entree relue a l'identique, niveaux 0 / 1 non ecrits, valeurs invalides ramenees aux defauts ; le moteur ecrit `spec[1] + (spec[2] - spec[1]) * gate_value(...)` avec les niveaux ; `gate_since` inchange ; capture -> apply -> capture identique (automation et curvelib).
- GUI : les deux poignees existent en Phrase hit ; un glisser de la ligne haute / basse ecrit `high` / `low` (bornes 0..1) ; croiser les lignes donne `high < low` et la courbe affichee s'inverse ; l'aimantation prend a 50 % et Maj la desactive ; double-clic remet 0 / 1 ; `set_phrase` / `set_hit` gardent les niveaux ; la fenetre garde sa taille et rien ne sort du cadre (tests de #357 / #359 existants).

## Documentation
`docs/fonctions/logo.md` (section Fenetre courbe par gestes, geste Phrase hit) ; une ligne dans `docs/fonctions/audio.md` si le creneau y est decrit.
