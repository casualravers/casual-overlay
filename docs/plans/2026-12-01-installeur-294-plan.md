# Installeur .exe (#294) : plan

Spec : docs/plans/2026-12-01-installeur-294-design.md

## Taches

1. Sources epinglees et listes de modules : `tools/installeur_sources.json`, `requirements-installeur.txt`, `requirements-installeur-dnd.txt`. Verifie par `check_installeur_pure`.
2. Generateur : `tools/build_installer.py` (`components`, `render_iss`, `main`, `--iss-only`). Test pur d'abord dans `tools/check_gl.py` (`check_installeur_pure`, enregistre dans PURES et SUITE).
3. Verification d'un dossier installe : `build_portable.py --verifier DOSSIER`.
4. CI : job `portable` retire de `check.yml` ; `portable.yml` a la demande seulement (jobs `portable`, `installeur` avec cinq essais : installation silencieuse, resultat, lancement, reinstallation, desinstallation).
5. Essai reel sur un serveur (Inno Setup absent du poste de dev) : declenchement temporaire du workflow sur la branche, correction du script d'apres les journaux, puis retrait du declencheur.
6. Documentation : `docs/fonctions/outillage.md`, README.
7. Verifications : `--pur`, `--seulement check_installeur_pure`, `check_groupes`, `check_claude_md`, suite complete ; PR (Refs #294, label a-tester), fusion sur CI verte.

## Non verifie sans materiel

PC vierge, installation sans droits administrateur (`msiexec /a`), antivirus / SmartScreen, Python 3.12 deja present non modifie.
