//! Prototype de casual-overlay en Rust (#526) : une projection qui affiche de vraies scenes avec les shaders de l'application actuelle.

mod canal;
mod chargeur;
mod coral;
mod fenetre;
mod logo;
mod reglages;
mod rendu;
mod salle;
mod simulation;
mod son;
mod uniforms;
mod verifier;

use std::path::PathBuf;
use std::process::ExitCode;
use std::time::Instant;

use reglages::{Table, lire_scenes};

/// Lus par les pilotes NVIDIA et AMD : le programme demande la carte graphique dediee (voir build.rs).
#[cfg(feature = "carte-dediee")]
#[used]
#[unsafe(no_mangle)]
pub static NvOptimusEnablement: u32 = 1;
#[cfg(feature = "carte-dediee")]
#[used]
#[unsafe(no_mangle)]
pub static AmdPowerXpressRequestHighPerformance: u32 = 1;

const AIDE: &str = "casual-proto [SCENES.json] [options]
  (sans fichier : les scenes de test de prototype-rust/export)
  --scene NOM|RANG      scene a afficher (rang a partir de 1 ; defaut : la premiere)
  --liste               liste les scenes et ce que le prototype n'en montre pas, puis quitte
  --textes DOSSIER      images des textes de logo (tools/export_prototype.py --textes)
  --ecran N             ecran de projection, a partir de 0 (defaut : le premier qui n'est pas le principal)
  --plein-ecran         plein ecran sur cet ecran
  --taille LxH          taille de la fenetre (defaut 1280x720)
  --duree S             quitte apres S secondes
  --capture FICHIER.png sauve la derniere image a la sortie
  --micro NOM|RANG      le visuel reagit a cette entree (« defaut » : celle de Windows ; sans cette option : silence)
  --liste-micros        liste les entrees, puis quitte
  --canal               se laisse piloter par un autre programme (canal local, voir README.md)
  --attente             avec --canal : n'ouvre pas la projection tout de suite
  --sans-synchro        n'attend pas l'ecran (pour mesurer)
  --stats               images par seconde, pire intervalle et temps GPU toutes les 5 s
  --verifier            compare les scenes de test a l'application, image par image
  --mesurer             temps GPU de chaque scene de test (1920x1080)
  --coral               ecrit les motifs de Coral a comparer avec tools/export_prototype.py --coral
Touches : Echap quitte, F plein ecran, fleches gauche et droite changent de scene.";

/// Ce que la ligne de commande demande.
pub struct Options {
    pub scenes: Option<PathBuf>,
    pub scene: Option<String>,
    pub textes: Vec<PathBuf>,
    pub ecran: Option<usize>,
    pub plein_ecran: bool,
    pub taille: (u32, u32),
    pub duree: Option<f64>,
    pub capture: Option<PathBuf>,
    pub stats: bool,
    pub micro: Option<String>,
    pub canal: bool,
    pub attente: bool,
    pub sans_synchro: bool,
    pub action: Action,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Action {
    Projeter,
    Lister,
    Verifier,
    Mesurer,
    Coral,
    ListerMicros,
}

pub fn dossier_export() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("export")
}

pub fn dossier_shaders() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("gl_shaders")
}

fn options(mut args: impl Iterator<Item = String>) -> Result<Options, String> {
    let mut o = Options {
        scenes: None,
        scene: None,
        textes: vec![dossier_export().join("textes")],
        ecran: None,
        plein_ecran: false,
        taille: (1280, 720),
        duree: None,
        capture: None,
        stats: false,
        micro: None,
        canal: false,
        attente: false,
        sans_synchro: false,
        action: Action::Projeter,
    };
    while let Some(a) = args.next() {
        let mut valeur = || args.next().ok_or(format!("{a} : valeur manquante"));
        match a.as_str() {
            "--scene" => o.scene = Some(valeur()?),
            "--textes" => o.textes.insert(0, valeur()?.into()),
            "--ecran" => o.ecran = Some(valeur()?.parse().map_err(|_| "--ecran : un nombre a partir de 0")?),
            "--taille" => {
                let v = valeur()?;
                o.taille = v
                    .split_once('x')
                    .and_then(|(l, h)| Some((l.parse().ok()?, h.parse().ok()?)))
                    .filter(|(l, h)| *l >= 16 && *h >= 16)
                    .ok_or("--taille : LARGEURxHAUTEUR, par exemple 1280x720")?;
            }
            "--duree" => o.duree = Some(valeur()?.parse().map_err(|_| "--duree : un nombre de secondes")?),
            "--capture" => o.capture = Some(valeur()?.into()),
            "--plein-ecran" => o.plein_ecran = true,
            "--stats" => o.stats = true,
            "--micro" => o.micro = Some(valeur()?),
            "--liste-micros" => o.action = Action::ListerMicros,
            "--canal" => o.canal = true,
            "--attente" => o.attente = true,
            "--sans-synchro" => o.sans_synchro = true,
            "--liste" => o.action = Action::Lister,
            "--verifier" => o.action = Action::Verifier,
            "--mesurer" => o.action = Action::Mesurer,
            "--coral" => o.action = Action::Coral,
            _ if a.starts_with('-') => return Err(format!("option inconnue : {a}\n\n{AIDE}")),
            _ => o.scenes = Some(a.into()),
        }
    }
    if o.attente && !o.canal {
        return Err("--attente demande --canal : rien d'autre ne pourrait ouvrir la projection".into());
    }
    Ok(o)
}

fn lancer(debut: Instant) -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.iter().any(|a| a == "--aide" || a == "--help" || a == "-h") {
        println!("{AIDE}");
        return Ok(());
    }
    let o = options(args.into_iter())?;
    if o.action == Action::ListerMicros {
        son::entrees().iter().enumerate().for_each(|(i, e)| println!("{i}  {e}"));
        return Ok(());
    }
    let table = Table::lire(&dossier_export().join("reglages.json"))?;
    let essai = matches!(o.action, Action::Verifier | Action::Mesurer | Action::Coral);
    let fichier = o.scenes.clone().filter(|_| !essai).unwrap_or_else(|| dossier_export().join("scenes.json"));
    let scenes = lire_scenes(&fichier, &table)?;
    if scenes.is_empty() {
        return Err(format!("{} : aucune scene", fichier.display()));
    }
    if o.action == Action::Lister {
        for (i, s) in scenes.iter().enumerate() {
            println!("{:4}  {}{}", i + 1, s.nom, if s.remarques.is_empty() { String::new() } else { format!("\n        {}", s.remarques.join("\n        ")) });
        }
        let entieres = scenes.iter().filter(|s| s.remarques.is_empty()).count();
        println!("{} scene(s), dont {entieres} sans rien qui manque", scenes.len());
        return Ok(());
    }
    let rang = match &o.scene {
        None => 0,
        Some(s) => scenes
            .iter()
            .position(|x| &x.nom == s)
            .or_else(|| s.parse::<usize>().ok().filter(|n| (1..=scenes.len()).contains(n)).map(|n| n - 1))
            .ok_or(format!("scene introuvable : {s} (voir --liste)"))?,
    };
    fenetre::ouvrir(o, table, scenes, rang, debut)
}

fn main() -> ExitCode {
    match lancer(Instant::now()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lire(texte: &str) -> Result<Options, String> {
        options(texte.split_whitespace().map(String::from))
    }

    #[test]
    fn ligne_de_commande() {
        let o = lire("scenes.json --scene 3 --ecran 1 --plein-ecran --taille 1920x1080").unwrap();
        assert_eq!((o.scenes, o.scene.as_deref(), o.ecran, o.plein_ecran, o.taille), (Some("scenes.json".into()), Some("3"), Some(1), true, (1920, 1080)));
        for faux in ["--taille 12", "--taille 0x0", "--ecran", "--ecran deux", "--inconnue", "--attente"] {
            assert!(lire(faux).is_err(), "{faux}");
        }
    }
}
