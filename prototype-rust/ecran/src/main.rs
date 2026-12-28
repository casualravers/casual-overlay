//! Ecran de jeu du prototype (#527) : une page web dans une fenetre Tauri, qui pilote la projection.
//!
//! Ce programme ne connait du moteur que son canal local (voir ../src/canal.rs) : il relaie les messages entre la page et lui, et sait le lancer. Ferme, fige ou tue,
//! il n'emporte rien : la projection est dans l'autre programme.
#![windows_subsystem = "windows"]

use std::io::{BufRead, BufReader, Write};
use std::net::{Ipv4Addr, TcpStream};
use std::os::windows::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, SyncSender};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::{Value, json};
use tauri::ipc::Channel;
use tauri::{State, WebviewUrl, WebviewWindowBuilder};

const SANS_CONSOLE: u32 = 0x0800_0000;
const REESSAI: Duration = Duration::from_millis(400);

#[derive(Default)]
struct Relais {
    page: Mutex<Option<Channel<Value>>>,
    /// File vers le moteur, vide de sens quand il n'est pas la.
    moteur: Mutex<Option<SyncSender<Value>>>,
    /// Dernier etat recu : une page rechargee le retrouve sans rien demander.
    etat: Mutex<Option<Value>>,
}

impl Relais {
    fn dire(&self, message: Value) {
        if let Some(page) = &*self.page.lock().unwrap() {
            let _ = page.send(message);
        }
    }

    fn lien(&self) -> Value {
        json!({"type": "lien", "moteur": self.moteur.lock().unwrap().is_some()})
    }
}

/// La page est prete : elle recevra tout ce que dit le moteur.
#[tauri::command]
fn brancher(page: Channel<Value>, relais: State<Arc<Relais>>) {
    let _ = page.send(relais.lien());
    if let Some(etat) = &*relais.etat.lock().unwrap() {
        let _ = page.send(etat.clone());
    }
    *relais.page.lock().unwrap() = Some(page);
}

/// Une commande pour le moteur. Jamais d'attente : un moteur fige ne fige pas la fenetre, la commande est perdue et la page le sait.
#[tauri::command]
fn envoyer(message: Value, relais: State<Arc<Relais>>) -> Result<(), String> {
    let moteur = relais.moteur.lock().unwrap();
    moteur.as_ref().ok_or("moteur absent")?.try_send(message).map_err(|_| "moteur fige".into())
}

#[tauri::command]
fn demarrer(relais: State<Arc<Relais>>) -> Result<(), String> {
    if relais.moteur.lock().unwrap().is_some() { Ok(()) } else { lancer_moteur() }
}

/// Le moteur est a cote de ce programme et recoit ses options (fichier de scenes, --micro, --plein-ecran...).
fn lancer_moteur() -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?.with_file_name("casual-proto.exe");
    Command::new(&exe)
        .args(std::env::args().skip(1))
        .args(["--canal", "--attente"])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(SANS_CONSOLE)
        .spawn()
        .map(|_| ())
        .map_err(|e| format!("{} : {e}", exe.display()))
}

fn connecter() -> Option<TcpStream> {
    let texte = std::fs::read_to_string(std::env::temp_dir().join("casual-proto").join("canal.json")).ok()?;
    let v: Value = serde_json::from_str(&texte).ok()?;
    let mut flux = TcpStream::connect((Ipv4Addr::LOCALHOST, u16::try_from(v["port"].as_u64()?).ok()?)).ok()?;
    let _ = (flux.set_nodelay(true), flux.set_write_timeout(Some(Duration::from_secs(2))));
    writeln!(flux, "{}", json!({"jeton": v["jeton"]})).ok()?;
    Some(flux)
}

/// Garde le lien avec le moteur, tant que la fenetre vit.
fn suivre(relais: &Relais) {
    if connecter().is_none() {
        // personne a piloter (une connexion d'essai ne coute rien : le moteur l'oublie)
        if let Err(e) = lancer_moteur() {
            relais.dire(json!({"type": "erreur", "message": e}));
        }
    }
    loop {
        if let Some(flux) = connecter() {
            relier(flux, relais);
            relais.dire(relais.lien());
        }
        std::thread::sleep(REESSAI);
    }
}

fn relier(flux: TcpStream, relais: &Relais) {
    let Ok(mut ecriture) = flux.try_clone() else { return };
    let (envoi, reception) = mpsc::sync_channel::<Value>(256);
    std::thread::spawn(move || {
        // un seul fil ecrit : les commandes partent dans l'ordre des gestes
        while let Ok(m) = reception.recv() {
            if writeln!(ecriture, "{m}").is_err() {
                break;
            }
        }
        let _ = ecriture.shutdown(std::net::Shutdown::Both);
    });
    let mut annonce = false;
    for ligne in BufReader::new(flux).lines() {
        let Ok(message) = ligne.map_err(drop).and_then(|l| serde_json::from_str::<Value>(&l).map_err(drop)) else { break };
        if !annonce {
            // le premier message prouve que le moteur a accepte le jeton
            annonce = true;
            *relais.moteur.lock().unwrap() = Some(envoi.clone());
            relais.dire(relais.lien());
        }
        if message["type"] == "etat" {
            *relais.etat.lock().unwrap() = Some(message.clone());
        }
        relais.dire(message);
    }
    (*relais.moteur.lock().unwrap(), *relais.etat.lock().unwrap()) = (None, None);
}

fn main() {
    let relais = Arc::new(Relais::default());
    tauri::Builder::default()
        .manage(relais.clone())
        .invoke_handler(tauri::generate_handler![brancher, envoyer, demarrer])
        .setup(move |app| {
            std::thread::spawn(move || suivre(&relais));
            WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
                .title("Casual Overlay - Play")
                .inner_size(1240.0, 780.0)
                .min_inner_size(980.0, 640.0)
                .background_color(tauri::window::Color(11, 12, 14, 255))
                // jamais dans ~/.audio2wave ni a cote de l'application
                .data_directory(std::env::temp_dir().join("casual-proto").join("web"))
                .build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("fenetre de l'ecran de jeu");
}
