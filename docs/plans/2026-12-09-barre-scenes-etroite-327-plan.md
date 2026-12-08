# Barre des scenes a l'etroit (#327), partie 1 : plan d'implementation

> **Pour l'executant** : execution native, tache par tache. Etapes a cocher.

**But** : barre des scenes compacte sur une ligne, sans le titre « SCENES », avec une bande de scenes d'au moins 300 px a 960 px de large.

**Architecture** : tout dans `gui/gui_bar.py` (construction de la barre) et `gui/gui_vj.py` (voyant de kick, `kick_tick`) ; texte du bouton de projection dans `gui/gl_gui.py` (`proj_text`).

**Spec** : [2026-12-09-barre-scenes-etroite-327-design.md](2026-12-09-barre-scenes-etroite-327-design.md)

## Contraintes globales (de la spec)

- Une seule ligne, aucune fonction supprimee ; les boutons ne bougent pas (largeurs fixes, place du Verrou reservee).
- Bouton de projection : `▶ Projeter` / `■ Arreter` ; kick : `● 128 BPM` + `▼` (cassure) / `▲` (MONTEE) ; menu `≡` = Etendre / Reduire + reglages VJ.
- Acceptation : `strip.winfo_width() >= 300` quand la fenetre fait 960 px de large.
- Francais sans accents ; branche `budget-gpu-318` (deja la : le #326 et le #324 y sont) ; push / PR / merge seulement sur demande.

## Review Focus

1. Set a 40 scenes aux noms longs a 960 px : fleches ◀ ▶ visibles, touche active recentree (existant, a ne pas casser).
2. Cassure / montee : le voyant garde sa largeur (pas de decalage) quel que soit le symbole.
3. Menu `≡` : « Etendre / Reduire » bascule bien le panneau et son libelle suit l'etat.
4. Les tests et fiches qui citent « Demarrer la projection » / « SCENES » / « reglages VJ » / « Etendre » sont a jour.

## Fichiers

- Modifier : `gui/gui_bar.py`, `gui/gui_vj.py`, `gui/gl_gui.py` (`proj_text`), `gui/skin.py` (`PRIMARY`), `tools/check_gl.py`, `README.md`, `CLAUDE.md`, `docs/fonctions/gui.md`, `docs/fonctions/scenes-vj.md`, `docs/fonctions/projection.md`.

---

### Tache 1 : mesure et test d'acceptation (rouge)

- [ ] Dans `tools/check_gl.py`, `gui_bar_etroite_steps(c, s, out)` (appelee dans la chaine de `check_gui`) : fenetre a 960 px (`root.geometry`), set de 12 scenes aux noms longs, `strip.winfo_width()` mesure ; `out["bar327"]` = largeur de la bande, presence des fleches, titre « SCENES » absent, une seule ligne (`scene_bar.winfo_height()` inchange). Check : bande >= 300, pas de bouton « SCENES », `scene_bar` meme hauteur.
- [ ] Lancer `check_gl.py --seulement check_gui` : echec attendu (bande < 300, titre present) ; noter la largeur mesuree.

### Tache 2 : compacter la barre

- [ ] Retirer `scenes_title` (`gui_bar.py`). `proj_text()` -> `▶ Projeter` / `■ Arreter`, bouton `width` ~12 ; `skin.PRIMARY` suit.
- [ ] Voyant de kick (`gui_vj.kick_tick`, `gui_bar.py`) : `● 128 BPM` + `▼` / `▲` ; `width` reduit ; infobulle mise a jour.
- [ ] Menu `≡` (un `Menubutton`) a la place de « reglages VJ » et du bouton Etendre : entree « Etendre le panneau » / « Reduire le panneau » en tete (libelle selon `scenes_expanded`), puis les entrees actuelles des reglages VJ.
- [ ] Nom du set tronque plus court (`SET  nom ▾`).
- [ ] Relancer le test : bande >= 300 a 960 px ; sinon raccourcir davantage (GPU, REC) jusqu'a l'atteindre.

### Tache 3 : tests, documentation, verification

- [ ] Mettre a jour les tests qui citent les anciens libelles (`Demarrer la projection`, `Arreter la projection`, `reglages VJ`, `Etendre` / `Reduire`, `SCENES`) ; le test du voyant de kick (symboles, largeur fixe).
- [ ] Documentation : `README.md`, `CLAUDE.md` (commande `--gui`), fiches `gui.md` / `scenes-vj.md` / `projection.md`.
- [ ] `check_gl.py --pur`, `--seulement check_gui`, puis la suite complete en arriere-plan ; commit.
