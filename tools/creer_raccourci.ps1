# Cree sur le Bureau un raccourci « casual-overlay » qui lance start.bat avec l'icone de l'appli (#465).
# Sans droits administrateur. Relance = le raccourci existant est REMPLACE (jamais de doublon).
#
#     powershell -ExecutionPolicy Bypass -File tools\creer_raccourci.ps1
#     powershell -ExecutionPolicy Bypass -File tools\creer_raccourci.ps1 -Dossier D:\Raccourcis     (ailleurs que sur le Bureau)
#     powershell -ExecutionPolicy Bypass -File tools\creer_raccourci.ps1 -Essai                      (affiche ce qui serait fait, ne cree rien)
param(
    [string]$Dossier = "",
    [switch]$Essai
)
$ErrorActionPreference = "Stop"
$app = Split-Path -Parent $PSScriptRoot                       # tools\.. = dossier de l'appli (celui de start.bat)
if (-not $Dossier) { $Dossier = [Environment]::GetFolderPath("Desktop") }
$lien = Join-Path $Dossier "casual-overlay.lnk"
$cible = Join-Path $app "start.bat"
$icone = Join-Path $app "asset\casual-overlay.ico"

if ($Essai) {
    "lien=$lien"
    "cible=$cible"
    "dossier=$app"
    "icone=$icone"
    exit 0
}
if (-not (Test-Path -LiteralPath $cible)) { throw "start.bat introuvable : $cible" }
if (-not (Test-Path -LiteralPath $icone)) { throw "icone introuvable : $icone (python tools\make_icon.py la fabrique)" }
if (-not (Test-Path -LiteralPath $Dossier)) { New-Item -ItemType Directory -Path $Dossier -Force | Out-Null }

$shell = New-Object -ComObject WScript.Shell
$raccourci = $shell.CreateShortcut($lien)                     # meme chemin = meme fichier : l'ancien est ecrase
$raccourci.TargetPath = $cible
$raccourci.WorkingDirectory = $app
$raccourci.IconLocation = "$icone,0"
$raccourci.Description = "casual-overlay"
$raccourci.Save()
"Raccourci cree : $lien"
