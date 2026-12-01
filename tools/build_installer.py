"""Fabrique l'INSTALLEUR de casual-overlay : un seul .exe (Inno Setup) qui installe tout l'environnement en telechargeant les dependances (issue #294).

    python tools/build_installer.py                 # dist/casual-overlay-installeur.exe (demande Inno Setup : ISCC.exe)
    python tools/build_installer.py --iss-only      # genere seulement dist/casual-overlay.iss
    python tools/build_installer.py --iscc "C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe"

L'.exe est LEGER : seuls l'application, audio2wave/, asset/ et start.bat y sont embarques (comme le dossier portable, `build_portable.build_app`).
Le reste est telecharge a l'installation depuis les depots officiels, versions et empreintes SHA-256 epinglees dans `tools/installeur_sources.json` :
    Python         installeur officiel python.org, extrait (`/layout` puis `msiexec /a`) : pas de registre, le Python 3.12 de l'utilisateur n'est pas touche
    modules        PyPI, `pip install --only-binary :all:` (requirements-installeur.txt, requirements-installeur-dnd.txt)
    ffmpeg         build « full » de gyan.dev (ses publications sur GitHub, GyanD/codexffmpeg)
Arborescence installee = celle du dossier portable (python\\, ffmpeg\\, audio2wave\\, application, start.bat). Sans droits administrateur.
Le script Inno Setup est GENERE ici (modules, versions et empreintes ne se tiennent qu'a un endroit) ; ne pas editer le .iss a la main.
Fichier stdlib seulement, Windows seulement pour la fabrication ; les fonctions pures sont testees partout (check_gl.py : check_installeur_pure).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent.parent          # racine du depot (ce script est dans tools/)
SOURCES_PATH = HERE / "tools" / "installeur_sources.json"
REQ_MOTEUR, REQ_DND = "requirements-installeur.txt", "requirements-installeur-dnd.txt"
APP_ID = "4B1F7E52-0C3A-4D8B-9A6E-2F5D1C8B7A30"        # identifiant d'installation (fixe : la reinstallation remplace, le desinstalleur retrouve)
MSI_PYTHON = ("core", "exe", "lib", "tcltk")            # MSI de l'installeur Python extraits : interpreteur, bibliotheque standard, tkinter (pas de debug, doc, tests)
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def load_sources(path: Path = SOURCES_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def source_problems(sources: dict) -> list[str]:
    """Ce qui cloche dans les sources epinglees (liste vide = bon) : URL https d'un hote officiel, empreinte SHA-256, version."""
    out = []
    hotes = set(sources.get("hotes", []))
    for nom in ("python", "ffmpeg"):
        s = sources.get(nom)
        if not isinstance(s, dict):
            out.append(f"{nom}: source absente")
            continue
        url = urlparse(str(s.get("url", "")))
        if url.scheme != "https" or url.hostname not in hotes:
            out.append(f"{nom}: URL https d'un hote officiel attendue ({s.get('url')})")
        if not SHA256_RE.fullmatch(str(s.get("sha256", ""))):
            out.append(f"{nom}: empreinte SHA-256 de 64 chiffres hexadecimaux (minuscules) attendue")
        if not re.fullmatch(r"\d+(\.\d+)+", str(s.get("version", ""))):
            out.append(f"{nom}: version attendue (ex. 3.12.10)")
    return out


def requirement_name(line: str) -> str:
    """Nom normalise (minuscules) d'une ligne de requirements (`Pillow>=10` -> `pillow`)."""
    return re.split(r"[<>=!~;\[ ]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")


def read_requirements(path: Path) -> list[str]:
    """Lignes de requirements sans commentaires ni lignes vides."""
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def requirement_names(path: Path) -> set[str]:
    return {requirement_name(r) for r in read_requirements(path)}


# Composants du wizard : (nom, libelle, obligatoire). Le libelle de Python et de ffmpeg porte version et taille (sources epinglees).
def components(sources: dict) -> list[tuple[str, str, bool]]:
    py, ff = sources["python"], sources["ffmpeg"]
    return [
        ("app", "Application casual-overlay et audio2wave (dans cet installeur)", True),
        ("python", f"Python {py['version']} avec tkinter (python.org, environ {py['taille_mo']} Mo)", True),
        ("modules", "Modules du moteur depuis PyPI : moderngl, glfw, numpy, sounddevice, Pillow", True),
        ("dnd", "Glisser-deposer des scenes : tkinterdnd2 (PyPI)", False),
        ("ffmpeg", f"ffmpeg et ffprobe {ff['version']} (gyan.dev, build full, environ {ff['taille_mo']} Mo)", False),
    ]


ISS_TEMPLATE = r'''; casual-overlay : installeur (GENERE par tools/build_installer.py, issue #294 : ne pas editer a la main)
[Setup]
AppId={{@@APP_ID@@}
AppName=casual-overlay
AppVersion=@@VERSION@@
AppPublisher=casualravers
DefaultDirName={localappdata}\casual-overlay
DefaultGroupName=casual-overlay
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=@@LICENSE@@
OutputDir=@@OUTPUT_DIR@@
OutputBaseFilename=casual-overlay-installeur
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=casual-overlay
CloseApplications=no

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Types]
Name: "full"; Description: "Complete (tout, recommande)"
Name: "min"; Description: "Minimale (obligatoire seulement)"
Name: "custom"; Description: "Personnalisee"; Flags: iscustom

[Components]
@@COMPONENTS@@

[Tasks]
Name: "desktopicon"; Description: "Creer un raccourci sur le Bureau"

[Files]
Source: "@@STAGE@@\*"; DestDir: "{app}"; Components: app; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\casual-overlay"; Filename: "{app}\start.bat"; WorkingDir: "{app}"
Name: "{autodesktop}\casual-overlay"; Filename: "{app}\start.bat"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\start.bat"; WorkingDir: "{app}"; Description: "Lancer casual-overlay"; Flags: postinstall nowait skipifsilent shellexec; Check: InstallReussie

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\ffmpeg"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\core\__pycache__"
Type: filesandordirs; Name: "{app}\engine\__pycache__"
Type: filesandordirs; Name: "{app}\gui\__pycache__"
Type: filesandordirs; Name: "{app}\tools\__pycache__"
Type: filesandordirs; Name: "{app}\audio2wave\__pycache__"
Type: files; Name: "{app}\installation.log"
Type: files; Name: "{app}\diagnostic.txt"

[Code]
const
  PythonVersion = '@@PY_VERSION@@';
  PythonUrl = '@@PY_URL@@';
  PythonSha = '@@PY_SHA@@';
  FfmpegVersion = '@@FF_VERSION@@';
  FfmpegUrl = '@@FF_URL@@';
  FfmpegSha = '@@FF_SHA@@';
  FfmpegDossier = '@@FF_DIR@@';

var
  DlPage: TDownloadWizardPage;
  InstallOK: Boolean;
  Diagnostic: String;

function JournalTemp: String;
begin
  Result := ExpandConstant('{tmp}\installation.log');
end;

procedure Journal(Msg: String);
begin
  Log(Msg);
  SaveStringToFile(JournalTemp, GetDateTimeString('yyyy/mm/dd hh:nn:ss', '-', ':') + '  ' + Msg + #13#10, True);
end;

procedure Etat(Msg: String);
begin
  Journal(Msg);
  WizardForm.StatusLabel.Caption := Msg;
  WizardForm.FilenameLabel.Caption := '';
end;

function InstallReussie: Boolean;
begin
  Result := InstallOK;
end;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard;
begin
  DlPage := CreateDownloadPage('Telechargement', 'Python et ffmpeg sont telecharges depuis leurs depots officiels, puis leur empreinte SHA-256 est verifiee.', @OnDownloadProgress);
  InstallOK := False;
end;

function VersionInstallee(Chemin: String): String;
var
  S: AnsiString;
begin
  Result := '';
  if LoadStringFromFile(Chemin, S) then
    Result := Trim(String(S));
end;

function BesoinPython: Boolean;
begin
  Result := WizardIsComponentSelected('python') and not (FileExists(ExpandConstant('{app}\python\python.exe'))
    and (VersionInstallee(ExpandConstant('{app}\python\VERSION-installeur')) = PythonVersion));
end;

function BesoinFfmpeg: Boolean;
begin
  Result := WizardIsComponentSelected('ffmpeg') and not (FileExists(ExpandConstant('{app}\ffmpeg\ffmpeg.exe'))
    and FileExists(ExpandConstant('{app}\ffmpeg\ffprobe.exe')) and (VersionInstallee(ExpandConstant('{app}\ffmpeg\VERSION-installeur')) = FfmpegVersion));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Nb: Integer;
begin
  Result := True;
  if CurPageID = wpReady then
  begin
    DlPage.Clear;
    Nb := 0;
    if BesoinPython then
    begin
      DlPage.Add(PythonUrl, 'python-installeur.exe', PythonSha);
      Nb := Nb + 1;
    end;
    if BesoinFfmpeg then
    begin
      DlPage.Add(FfmpegUrl, 'ffmpeg-full.zip', FfmpegSha);
      Nb := Nb + 1;
    end;
    if Nb > 0 then
    begin
      DlPage.Show;
      try
        try
          Journal('Telechargement de ' + IntToStr(Nb) + ' fichier(s)');
          DlPage.Download;
        except
          Result := False;
          if DlPage.AbortedByUser then
            Journal('Telechargement annule.')
          else
          begin
            Journal('Telechargement impossible : ' + GetExceptionMessage);
            SuppressibleMsgBox('Le telechargement a echoue :' + #13#10 + GetExceptionMessage + #13#10#13#10
              + 'Verifie ta connexion puis clique de nouveau sur Suivant pour reessayer. Un fichier deja telecharge et verifie n''est pas retelecharge.',
              mbCriticalError, MB_OK, IDOK);
          end;
        end;
      finally
        DlPage.Hide;
      end;
    end;
  end;
end;

{ Lance un programme sans console, rend vrai s'il s'est lance ET a rendu le code 0 }
function Lance(Fichier, Params, Dossier: String): Boolean;
var
  Code: Integer;
begin
  Journal('> ' + Fichier + ' ' + Params);
  Result := Exec(Fichier, Params, Dossier, SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  if Result then
    Journal('  code de sortie ' + IntToStr(Code) + ' : ok')
  else
    Journal('  code de sortie ' + IntToStr(Code) + ' : ECHEC');
end;

{ Comme Lance, par cmd.exe : la sortie (et les erreurs) vont dans le journal }
function LanceLog(Commande, Dossier: String): Boolean;
begin
  Result := Lance(ExpandConstant('{cmd}'), '/S /C "' + Commande + ' >> "' + JournalTemp + '" 2>&1"', Dossier);
end;

function EtapePython: Boolean;
var
  Dest, Layout, Msi: String;
  I: Integer;
  Liste: array of String;
begin
  Result := True;
  if not BesoinPython then
  begin
    if WizardIsComponentSelected('python') then Journal('Python deja a jour : rien a faire.');
    Exit;
  end;
  Result := False;
  Etat('Installation de Python ' + PythonVersion + ' (extraction de l''installeur officiel)...');
  Dest := ExpandConstant('{app}\python');
  Layout := ExpandConstant('{tmp}\pylayout');
  DelTree(Dest, True, True, True);
  ForceDirectories(Layout);
  if not Lance(ExpandConstant('{tmp}\python-installeur.exe'), '/layout "' + Layout + '" /quiet', ExpandConstant('{tmp}')) then Exit;
  { l'extraction peut se poursuivre apres le retour du programme : on attend core.msi (racine ou amd64), 60 s au plus }
  for I := 1 to 120 do
  begin
    if FileExists(Layout + '\core.msi') or FileExists(Layout + '\amd64\core.msi') then Break;
    Sleep(500);
  end;
  if not FileExists(Layout + '\core.msi') then Layout := Layout + '\amd64';
  if not FileExists(Layout + '\core.msi') then
    LanceLog('dir /s /b "' + ExpandConstant('{tmp}\pylayout') + '"', ExpandConstant('{tmp}'));
  SetArrayLength(Liste, 4);
  Liste[0] := 'core'; Liste[1] := 'exe'; Liste[2] := 'lib'; Liste[3] := 'tcltk';
  for I := 0 to 3 do
  begin
    Msi := Layout + '\' + Liste[I] + '.msi';
    if not FileExists(Msi) then begin Journal('Fichier manquant : ' + Msi); Exit; end;
    if not Lance(ExpandConstant('{sys}\msiexec.exe'), '/a "' + Msi + '" /qn TARGETDIR="' + Dest + '"', ExpandConstant('{tmp}')) then Exit;
  end;
  if not FileExists(Dest + '\python.exe') then begin Journal('python.exe introuvable apres l''extraction.'); Exit; end;
  Etat('Installation de pip...');
  if not LanceLog('"' + Dest + '\python.exe" -m ensurepip --default-pip', Dest) then Exit;
  if not LanceLog('"' + Dest + '\python.exe" -c "import tkinter, ssl, ctypes, sqlite3, venv"', Dest) then Exit;
  SaveStringToFile(Dest + '\VERSION-installeur', PythonVersion, False);
  Result := True;
end;

function EtapeModules: Boolean;
var
  Py, App, Base: String;
begin
  Result := True;
  if not WizardIsComponentSelected('modules') then Exit;
  Result := False;
  App := ExpandConstant('{app}');
  Py := App + '\python\python.exe';
  if not FileExists(Py) then begin Journal('Python absent : les modules ne peuvent pas etre installes.'); Exit; end;
  Base := '"' + Py + '" -m pip install --disable-pip-version-check --no-warn-script-location --only-binary :all: -r "';
  Etat('Installation des modules du moteur (PyPI)...');
  if not LanceLog(Base + App + '\requirements-installeur.txt"', App) then Exit;
  if WizardIsComponentSelected('dnd') then
  begin
    Etat('Installation du glisser-deposer (tkinterdnd2)...');
    if not LanceLog(Base + App + '\requirements-installeur-dnd.txt"', App) then Exit;
  end;
  Result := True;
end;

function EtapeFfmpeg: Boolean;
var
  Dest, Tmp, Zip, Rel: String;
begin
  Result := True;
  if not BesoinFfmpeg then
  begin
    if WizardIsComponentSelected('ffmpeg') then Journal('ffmpeg deja a jour : rien a faire.');
    Exit;
  end;
  Result := False;
  Etat('Installation de ffmpeg ' + FfmpegVersion + '...');
  Dest := ExpandConstant('{app}\ffmpeg');
  Tmp := ExpandConstant('{tmp}\ffx');
  Zip := ExpandConstant('{tmp}\ffmpeg-full.zip');
  Rel := FfmpegDossier;
  ForceDirectories(Tmp);
  ForceDirectories(Dest);
  if not LanceLog('"' + ExpandConstant('{sys}\tar.exe') + '" -xf "' + Zip + '" -C "' + Tmp + '" ' + Rel + '/bin/ffmpeg.exe ' + Rel + '/bin/ffprobe.exe ' + Rel + '/LICENSE', Tmp) then Exit;
  if not FileCopy(Tmp + '\' + Rel + '\bin\ffmpeg.exe', Dest + '\ffmpeg.exe', False) then Exit;
  if not FileCopy(Tmp + '\' + Rel + '\bin\ffprobe.exe', Dest + '\ffprobe.exe', False) then Exit;
  FileCopy(Tmp + '\' + Rel + '\LICENSE', Dest + '\LICENSE-ffmpeg.txt', False);
  SaveStringToFile(Dest + '\VERSION-installeur', FfmpegVersion, False);
  Result := True;
end;

procedure EtapeDiagnostic;
var
  App, Fichier: String;
  S: AnsiString;
  Code: Integer;
begin
  App := ExpandConstant('{app}');
  Etat('Verification de ce PC (diagnostic)...');
  Fichier := App + '\diagnostic.txt';
  Exec(ExpandConstant('{cmd}'), '/S /C ""' + App + '\python\python.exe" "' + App + '\audio2wave_gl.py" --diagnostic > "' + Fichier + '" 2>&1"',
    App, SW_HIDE, ewWaitUntilTerminated, Code);
  Journal('Diagnostic : code de sortie ' + IntToStr(Code));
  Diagnostic := '';
  if LoadStringFromFile(Fichier, S) then
    Diagnostic := Copy(Trim(String(S)), 1, 1200);
  if Code <> 0 then
    Diagnostic := 'Le diagnostic signale des points a verifier (fichier diagnostic.txt) :' + #13#10 + Diagnostic;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    InstallOK := False;
    Journal('Installation dans ' + ExpandConstant('{app}'));
    if EtapePython then
      if EtapeModules then
        if EtapeFfmpeg then
        begin
          InstallOK := True;
          if FileExists(ExpandConstant('{app}\python\python.exe')) then EtapeDiagnostic;
        end;
    if InstallOK then Journal('Installation terminee.') else Journal('INSTALLATION ECHOUEE : voir les lignes ci-dessus.');
    FileCopy(JournalTemp, ExpandConstant('{app}\installation.log'), False);
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
  begin
    if InstallOK then
      WizardForm.FinishedLabel.Caption := 'casual-overlay est installe.' + #13#10#13#10 + Diagnostic
    else
      WizardForm.FinishedLabel.Caption := 'L''installation n''a pas pu se terminer. Relance l''installeur pour reessayer (ce qui est deja installe est conserve).'
        + #13#10#13#10 + 'Journal : ' + ExpandConstant('{app}\installation.log') + #13#10 + 'Pour un rapport de bug : start.bat --rapport-bug "description"';
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if not UninstallSilent then
      if MsgBox('Supprimer aussi tes reglages, scenes et sets (le dossier .audio2wave de ton profil) ?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(ExpandConstant('{%USERPROFILE}\.audio2wave'), True, True, True);
end;
'''


def render_iss(sources: dict, stage_dir: str, version: str, license_file: str, output_dir: str) -> str:
    """Script Inno Setup (texte) : composants, telechargements epingles, etapes d'installation. Deterministe."""
    lines = []
    for nom, libelle, fixe in components(sources):
        types = "full min custom" if fixe else "full custom"
        flags = "; Flags: fixed" if fixe else ""
        lines.append(f'Name: "{nom}"; Description: "{libelle}"; Types: {types}{flags}')
    py, ff = sources["python"], sources["ffmpeg"]
    values = {"APP_ID": APP_ID, "VERSION": version, "LICENSE": license_file, "OUTPUT_DIR": output_dir, "STAGE": stage_dir,
              "COMPONENTS": "\n".join(lines), "PY_VERSION": py["version"], "PY_URL": py["url"], "PY_SHA": py["sha256"],
              "FF_VERSION": ff["version"], "FF_URL": ff["url"], "FF_SHA": ff["sha256"], "FF_DIR": ff["dossier"]}
    out = ISS_TEMPLATE
    for key, value in values.items():
        out = out.replace(f"@@{key}@@", str(value))
    return out


def find_iscc(explicit: str | None) -> str | None:
    cands = [explicit, os.environ.get("ISCC"), shutil.which("iscc"),
             r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe",
             str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe")]
    return next((c for c in cands if c and Path(c).is_file()), None)


def main() -> int:
    ap = argparse.ArgumentParser(description="Fabrique l'installeur .exe de casual-overlay (Inno Setup).")
    ap.add_argument("--out", default=str(HERE / "dist"), help="Dossier de sortie (defaut : dist/)")
    ap.add_argument("--a2w-dir", default=os.environ.get("AUDIO2WAVE_DIR", str(HERE / "sources" / "audio2wave")))
    ap.add_argument("--iscc", default=None, help="Chemin de ISCC.exe (defaut : PATH, variable ISCC, installation standard)")
    ap.add_argument("--iss-only", action="store_true", help="Genere seulement le script .iss (sans compiler)")
    args = ap.parse_args()
    sources = load_sources()
    problems = source_problems(sources)
    if problems:
        raise SystemExit("Sources de l'installeur invalides :\n  " + "\n  ".join(problems))
    sys.path.insert(0, str(HERE / "tools"))
    sys.path.insert(0, str(HERE))
    import build_portable as bp
    from core.bugreport import version_info
    out = Path(args.out).resolve()
    stage = out / "installeur-app"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    print("Application et audio2wave...", flush=True)
    bp.build_app(stage, Path(args.a2w_dir))
    for name in (REQ_MOTEUR, REQ_DND):
        shutil.copy2(HERE / name, stage / name)
    version = (version_info(HERE).split() or ["dev"])[0]
    license_file = stage / "LICENCES.txt"
    iss = render_iss(sources, str(stage), version, str(license_file), str(out))
    iss_path = out / "casual-overlay.iss"
    iss_path.write_text(iss, encoding="utf-8-sig")        # BOM : Inno Setup lit l'UTF-8 (les accents du .iss restent corrects)
    print(f"Script : {iss_path}", flush=True)
    if args.iss_only:
        return 0
    iscc = find_iscc(args.iscc)
    if not iscc:
        raise SystemExit("ISCC.exe (Inno Setup 6) introuvable : installe-le (winget install JRSoftware.InnoSetup), "
                         "ou indique --iscc ; --iss-only genere seulement le script.")
    res = subprocess.run([iscc, str(iss_path)], cwd=out)
    exe = out / "casual-overlay-installeur.exe"
    if res.returncode != 0 or not exe.is_file():
        print("La compilation de l'installeur a echoue.", flush=True)
        return 1
    print(f"Installeur pret : {exe} ({exe.stat().st_size / 1048576:.1f} Mo)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
