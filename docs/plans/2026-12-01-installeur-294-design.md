# Installeur .exe avec wizard pour la version portable (#294)

Spec a valider dans le chat. Une seule PR : cette spec, son plan et le code. Fiche a lire : [docs/fonctions/outillage.md](../fonctions/outillage.md) (diagnostic, version portable, CI).

## Ce que veut l'utilisateur

Un VJ sur un PC vierge double-clique **un seul `.exe`**, voit un **wizard** avec des **cases a cocher**, et tout l'environnement est telecharge et installe. Decisions (2026-12-01) :
- **Toutes les dependances, facultatives comprises**, sont proposees ; **tout est coche par defaut**, avec « tout selectionner » ;
- telechargements **depuis les depots officiels** uniquement ;
- le job de CI qui produit le portable / l'installeur est **declenchable a la demande, jamais joue automatiquement** ;
- technologie : **Inno Setup** ; Python : **installeur officiel python.org** ; ffmpeg : **gyan.dev, release « full »** ; perimetre : installation + desinstallation + reinstallation par-dessus, en ligne seulement.

## Etat des lieux

`tools/build_portable.py` fabrique `dist/casual-overlay-portable/` en **copiant le Python de la machine de build** (tkinter compris), les modules de `requirements-gl.txt` (moderngl, glfw, numpy, sounddevice, Pillow, tkinterdnd2 : sans versions epinglees), `ffmpeg.exe` / `ffprobe.exe` et les fichiers de l'application, puis verifie le dossier (`--diagnostic` + rendu synthetique avec **son** Python). Le programme retrouve `python\`, `ffmpeg\`, `audio2wave\` a cote de lui (`bundled_paths`, `start.bat`). Les reglages, scenes et sets vivent dans `~/.audio2wave`, hors du dossier : on peut le remplacer sans rien perdre. Le job `portable` de `.github/workflows/check.yml` tourne aujourd'hui sur chaque PR (~1 min, sans ffmpeg).

**L'installeur reproduit exactement cette arborescence**, au meme emplacement relatif : le programme, `start.bat`, le diagnostic et la verification de build sont inchanges.

## L'installeur (Inno Setup 6.1 ou plus)

Un `.exe` **leger** (quelques Mo : seuls l'application, `audio2wave/`, `asset/` et `start.bat` y sont embarques) produit par `tools/build_installer.py` a partir d'un script `.iss` **genere** (les modules viennent de `requirements-gl.txt`, les versions et empreintes de `tools/installeur_sources.json` : pas de liste a tenir a deux endroits).

| Ecran | Contenu |
|---|---|
| Bienvenue, licences | texte de `LICENCES.txt` (dont ffmpeg full, GPL) a accepter |
| Dossier | defaut `%LOCALAPPDATA%\casual-overlay` ; **sans droits administrateur** (`PrivilegesRequired=lowest`) |
| **Composants** | cases a cocher, **toutes cochees**, type d'installation « Complete » par defaut ; taille et role de chaque ligne (voir plus bas) |
| Telechargement et installation | progression par etape (telecharger, verifier, installer), annulable, journal |
| Fin | resultat du diagnostic (`--diagnostic` : ffmpeg, OpenGL 3.3, micro), case « Lancer casual-overlay » |

### Composants (tout coche par defaut)

| Composant | Source | Obligatoire |
|---|---|---|
| Application casual-overlay + audio2wave | embarquee dans l'`.exe` | oui |
| Python 3.12 (tkinter compris) | python.org | oui |
| Modules du moteur : moderngl, glfw, numpy, sounddevice, Pillow | PyPI (versions epinglees) | oui |
| Glisser-deposer des scenes : tkinterdnd2 | PyPI | non (coche) |
| ffmpeg + ffprobe (live, enregistrement) | gyan.dev, release « full » (version fixe) | non (coche) ; sans lui : mode synthetique et micro seul |
| Raccourcis (Bureau, menu Demarrer) | local | non (coche) |

« Tout cocher » = le type d'installation **Complete** ; un type « Minimale » (obligatoires seulement) et « Personnalisee » sont proposes. Pas de pilote audio virtuel dans cette version (il demande les droits administrateur et n'a pas de depot officiel simple).

### Telechargement, verification, installation

- **Python** : `python-3.12.x-amd64.exe` depuis python.org (version epinglee). **Point a trancher en implementation** : l'installeur officiel, lance normalement, **enregistre** Python dans le registre de l'utilisateur et **traite un Python 3.12 deja installe comme une mise a jour de lui-meme** : il pourrait modifier le Python 3.12 du VJ. Methode retenue : l'installeur officiel en mode **`/layout`** (telecharge les MSI sans rien installer), puis extraction de chaque MSI par `msiexec /a` (installation administrative : copie les fichiers sans registre ni raccourci) dans `{app}\python`, puis `ensurepip`. On obtient le meme dossier `python\` que le portable actuel (tkinter via `tcltk.msi`). Verification : le build de l'installeur controle que `import tkinter, ssl, ctypes` marche avec ce Python avant la publication. **Repli si l'extraction echoue** : le paquet NuGet `python` (nuget.org, meme contenu, simple archive a decompresser).
- **Modules** : `python -m pip install --only-binary :all: -r requirements-installeur.txt` depuis PyPI (versions et, a terme, empreintes epinglees, copiees de l'environnement de dev valide ; **pas** de compilation : les wheels existent pour Python 3.12 Windows).
- **ffmpeg** : archive `ffmpeg-<version>-full_build.7z` ou `.zip` de gyan.dev, version fixe ; on extrait `ffmpeg.exe` et `ffprobe.exe` dans `{app}\ffmpeg`.
- **Integrite** : chaque telechargement direct (Python, ffmpeg) est verifie par une **empreinte SHA-256 epinglee** dans `tools/installeur_sources.json` (`DownloadTemporaryFile` d'Inno Setup la verifie) ; elle est calculee et controlee a la mise a jour de la version par `tools/maj_sources_installeur.py` (empreinte publiee par gyan.dev, MD5 / signature de python.org). Une empreinte qui ne correspond pas = arret et message clair.
- **Reprise** : un fichier deja telecharge et verifie n'est pas retelecharge ; coupure reseau = bouton « Reessayer » sans tout recommencer.
- **Echec** : journal `%LOCALAPPDATA%\casual-overlay\installation.log` (etapes, codes de sortie, sortie de pip), message en francais disant quoi faire, rappel de `--rapport-bug`.

### Reinstallation, mise a jour, desinstallation

- Relancer un `.exe` plus recent sur un dossier existant **remplace les fichiers de l'application** (et les modules dont la version a change), sans toucher a `~/.audio2wave` (reglages, scenes, sets, medias) ni a ce qui est deja bon (Python et ffmpeg a la bonne version ne sont pas retelecharges).
- **Desinstalleur** fourni (Ajout / Suppression de programmes) : retire le dossier d'installation et les raccourcis ; **demande** s'il faut aussi supprimer `~/.audio2wave` (non par defaut).
- Pas de mise a jour automatique depuis l'application (hors de cette PR).

## Signature

Le `.exe` n'est **pas signe** (pas de certificat) : SmartScreen avertit au premier lancement. Le `LISEZMOI` et la page de telechargement disent « Informations complementaires » puis « Executer quand meme » (comme pour le portable aujourd'hui). La signature de code est un ticket a part.

## CI : a la demande seulement

- Le job `portable` **quitte** `.github/workflows/check.yml` (plus de declenchement sur push, PR ni nuit). Ce qu'il garantissait (aucun module oublie dans `APP_FILES`) reste couvert **sans runner Windows** par `check_portable_modules`, verification pure deja jouee par le job `pur`.
- Nouveau workflow `.github/workflows/portable.yml`, `on: workflow_dispatch` **uniquement** (bouton « Run workflow » ou `gh workflow run portable.yml`), jobs :
  1. **portable** : l'ancien job (`build_portable.py` + verification), avec choix « avec / sans ffmpeg » ; le zip est publie en artefact ;
  2. **installeur** : installe Inno Setup (`choco install innosetup`), produit l'`.exe` en artefact, puis **l'essaie** : installation silencieuse (`/VERYSILENT /SUPPRESSMSGBOXES /DIR=...`) sur le runner, puis `--diagnostic` et un rendu synthetique de 3 s avec le Python installe, puis desinstallation silencieuse.
- Aucune verification `--seulement` supplementaire dans le flux normal : `check_gl.py` garde `check_installeur_pure` (voir plus bas) qui, elle, tourne partout.

## Fichiers

`tools/build_installer.py` (genere le `.iss` et appelle `ISCC`), `tools/installeur_sources.json` (versions, URL, SHA-256), `tools/maj_sources_installeur.py`, `requirements-installeur.txt` (versions epinglees), `.github/workflows/portable.yml` (nouveau), `.github/workflows/check.yml` (job `portable` retire), `docs/fonctions/outillage.md`, `tools/check_gl.py`, `README.md` / `LISEZMOI` (installation par l'`.exe`).

## Verifications

- **Pur** (`check_installeur_pure`) : le `.iss` genere contient toutes les entrees de `requirements-gl.txt` et de `installeur_sources.json` ; chaque source a une URL `https` d'un des hotes officiels autorises (python.org, files.pythonhosted.org / pypi.org, gyan.dev) et une empreinte SHA-256 valide ; les versions epinglees couvrent chaque module du moteur ; `PrivilegesRequired=lowest` ; type « Complete » coche tout ; le job `portable` n'est plus dans `check.yml` et `portable.yml` n'a que `workflow_dispatch` ; l'arborescence installee = celle de `build_portable` (memes dossiers).
- **A la demande** (workflow) : installation silencieuse reelle sur un runner Windows, diagnostic, rendu synthetique, desinstallation.
- **Non verifie (materiel)** : installation sur un PC vierge de la soiree (reseau d'une salle, antivirus, SmartScreen), avec un autre Python 3.12 deja present (non modifie), pilote OpenGL du videoprojecteur.

## Risques

- **Extraction par `msiexec /a`** : methode connue mais non documentee par python.org ; mesuree en implementation (taille, tkinter, pip), repli NuGet.
- **Disponibilite des sources** : gyan.dev ou PyPI indisponibles = installation impossible (message clair, journal) ; les versions epinglees evitent qu'une mise a jour casse l'installation.
- **Antivirus** sur un `.exe` Inno Setup non signe : moins de faux positifs qu'un `.exe` PyInstaller, mais possibles.
- **Taille** : ~400 Mo telecharges avec ffmpeg full.

## Hors de cette PR

Mode hors ligne (installeur complet), signature de code, mise a jour automatique depuis l'application, pilote audio virtuel, installation « pour tous les utilisateurs », macOS / Linux.
