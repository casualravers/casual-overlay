//! Le canal local par lequel un autre programme pilote la projection : TCP sur 127.0.0.1, une ligne de JSON par message, jeton exige d'abord.
//!
//! Client -> moteur : `{"jeton": "..."}`, puis `scene` {index}, `master` {key, value}, `strobe` {down}, `panic`, `ecran` {index}, `projection` {on}, `mesure`,
//! `vignette` {index}, `quitter`, sous la forme `{"cmd": "scene", "index": 3}`. Moteur -> client : `etat` (a chaque changement, 5 fois par seconde au plus), `affichee` (une scene est a
//! l'ecran), `vignette` (JPEG en base64, ou rien), `mesure`, `erreur`. Un strobe tenu doit etre redit au moins toutes les 0,6 s : un client tue ou fige ne laisse jamais un strobe allume.

use std::collections::BTreeMap;
use std::io::{ErrorKind, Read, Write};
use std::net::{Ipv4Addr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use base64::Engine;
use serde_json::{Value, json};

const LIGNE_MAX: usize = 4096;
const CLIENTS_MAX: usize = 4;
const VIGNETTE_MAX: u64 = 1_000_000;
const JETON_S: Duration = Duration::from_secs(2);
const STROBE_S: Duration = Duration::from_millis(600);
const ENTRE_ETATS: Duration = Duration::from_millis(200);

/// Les demandes pas encore lues par le dessin. Seule la derniere valeur compte : un curseur en mouvement ne fait pas de file.
#[derive(Default, Debug)]
pub struct Demandes {
    pub scene: Option<usize>,
    pub masters: BTreeMap<String, f64>,
    pub panique: bool,
    pub ecran: Option<usize>,
    pub projection: Option<bool>,
    pub mesure: bool,
    pub quitter: bool,
    /// Un appui, meme plus court qu'une image.
    pub appui: bool,
    pub strobe: bool,
}

#[derive(Default)]
struct Partage {
    demandes: Demandes,
    /// Clients qui tiennent le strobe.
    tenu: Vec<u64>,
    clients: Vec<(u64, Sender<Value>)>,
    /// Depuis quand plus personne ne pilote.
    seul: Option<Instant>,
    vignettes: Vec<Option<PathBuf>>,
    etat: Value,
    /// Le dessin a deja ete reveille et n'a pas encore lu les demandes : un flot de commandes ne le reveille qu'une fois.
    reveille: bool,
}

/// Previent le dessin, sauf s'il est deja prevenu.
fn prevenir(partage: &Mutex<Partage>, reveil: &dyn Fn()) {
    if !std::mem::replace(&mut partage.lock().unwrap().reveille, true) {
        reveil();
    }
}

/// Cote dessin.
pub struct Canal {
    partage: Arc<Mutex<Partage>>,
    fichier: PathBuf,
}

/// Ou un client lit le port et le jeton : le dossier temporaire de l'utilisateur, jamais `~/.audio2wave`.
pub fn fichier() -> PathBuf {
    std::env::temp_dir().join("casual-proto").join("canal.json")
}

impl Canal {
    /// `reveil` est appele quand une demande arrive (le dessin peut dormir, projection arretee).
    pub fn ouvrir(fichier: &Path, vignettes: Vec<Option<PathBuf>>, reveil: impl Fn() + Send + Clone + 'static) -> Result<Canal, String> {
        let ecoute = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).map_err(|e| format!("canal local : {e}"))?;
        let port = ecoute.local_addr().map_err(|e| e.to_string())?.port();
        let mut octets = [0u8; 32];
        getrandom::fill(&mut octets).map_err(|e| e.to_string())?;
        let jeton: String = octets.iter().map(|o| format!("{o:02x}")).collect();
        let partage = Arc::new(Mutex::new(Partage { vignettes, seul: Some(Instant::now()), ..Default::default() }));
        std::fs::create_dir_all(fichier.parent().ok_or("canal : dossier")?).map_err(|e| e.to_string())?;
        let texte = json!({"port": port, "jeton": jeton, "pid": std::process::id()}).to_string();
        std::fs::write(fichier, texte).map_err(|e| format!("{} : {e}", fichier.display()))?;
        let p = partage.clone();
        std::thread::spawn(move || {
            for (numero, flux) in ecoute.incoming().flatten().enumerate() {
                let (p, jeton, reveil) = (p.clone(), jeton.clone(), reveil.clone());
                std::thread::spawn(move || servir(flux, numero as u64, &jeton, &p, &reveil));
            }
        });
        Ok(Canal { partage, fichier: fichier.to_path_buf() })
    }

    /// Prend tout ce qui a ete demande depuis la derniere image.
    pub fn prendre(&self) -> Demandes {
        let mut p = self.partage.lock().unwrap();
        let strobe = !p.tenu.is_empty();
        p.reveille = false;
        Demandes { strobe, ..std::mem::take(&mut p.demandes) }
    }

    /// Depuis combien de temps plus personne ne pilote ; `None` s'il y a quelqu'un.
    pub fn seul(&self) -> Option<Duration> {
        self.partage.lock().unwrap().seul.map(|t| t.elapsed())
    }

    /// Publie l'etat ; les clients ne recoivent que les changements.
    pub fn publier(&self, etat: Value) {
        self.partage.lock().unwrap().etat = etat;
    }

    /// Message immediat a tous les clients.
    pub fn dire(&self, message: Value) {
        self.partage.lock().unwrap().clients.iter().for_each(|(_, c)| {
            let _ = c.send(message.clone());
        });
    }
}

impl Drop for Canal {
    fn drop(&mut self) {
        // un autre moteur a pu ecrire le sien entre-temps
        let a_nous = crate::reglages::lire_json(&self.fichier).is_ok_and(|v| v["pid"].as_u64() == Some(std::process::id() as u64));
        if a_nous {
            let _ = std::fs::remove_file(&self.fichier);
        }
    }
}

/// Meme duree quel que soit le premier caractere faux.
fn meme_jeton(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0, |d, (x, y)| d | (x ^ y)) == 0
}

fn servir(flux: TcpStream, numero: u64, jeton: &str, partage: &Arc<Mutex<Partage>>, reveil: &dyn Fn()) {
    let _ = (flux.set_read_timeout(Some(Duration::from_millis(100))), flux.set_write_timeout(Some(Duration::from_secs(2))), flux.set_nodelay(true));
    let Ok(ecriture) = flux.try_clone() else { return };
    let mut lignes = Lignes { flux, tampon: Vec::new() };
    let debut = Instant::now();
    let premiere = loop {
        match lignes.suivante() {
            Ok(Some(l)) => break l,
            Ok(None) if debut.elapsed() < JETON_S => {}
            _ => return,
        }
    };
    if !premiere["jeton"].as_str().is_some_and(|j| meme_jeton(j, jeton)) {
        return;
    }
    let (envoi, reception) = mpsc::channel();
    {
        let mut p = partage.lock().unwrap();
        if p.clients.len() >= CLIENTS_MAX {
            return;
        }
        p.clients.push((numero, envoi.clone()));
        p.seul = None;
    }
    let p = partage.clone();
    std::thread::spawn(move || ecrire(ecriture, &reception, &p));
    let mut tenu: Option<Instant> = None;
    let lacher = |partage: &Mutex<Partage>| partage.lock().unwrap().tenu.retain(|n| *n != numero);
    loop {
        match lignes.suivante() {
            Ok(Some(message)) if message["cmd"] == "vignette" => {
                // lue ici, dans le fil de ce client : le dessin n'en sait rien
                let index = message["index"].as_u64().unwrap_or(u64::MAX) as usize;
                let fichier = partage.lock().unwrap().vignettes.get(index).cloned().flatten();
                let _ = envoi.send(json!({"type": "vignette", "index": index, "data": fichier.and_then(|f| lire_vignette(&f))}));
            }
            Ok(Some(message)) => {
                let mut p = partage.lock().unwrap();
                match demander(&mut p.demandes, &message) {
                    Ok(None) => {}
                    Ok(Some(bas)) => {
                        p.tenu.retain(|n| *n != numero);
                        if bas {
                            p.demandes.appui |= tenu.is_none();
                            p.tenu.push(numero);
                        }
                        tenu = bas.then(Instant::now);
                    }
                    Err(e) => {
                        let _ = envoi.send(json!({"type": "erreur", "message": e}));
                    }
                }
                drop(p);
                prevenir(partage, reveil);
            }
            Ok(None) => {}
            Err(()) => break,
        }
        if tenu.is_some_and(|t| t.elapsed() > STROBE_S) {
            tenu = None;
            lacher(partage);
            prevenir(partage, reveil);
        }
    }
    lacher(partage);
    {
        let mut p = partage.lock().unwrap();
        p.clients.retain(|(n, _)| *n != numero);
        if p.clients.is_empty() {
            p.seul = Some(Instant::now());
        }
    }
    prevenir(partage, reveil);
}

fn lire_vignette(fichier: &Path) -> Option<String> {
    let court = std::fs::metadata(fichier).is_ok_and(|m| m.len() <= VIGNETTE_MAX);
    let octets = court.then(|| std::fs::read(fichier).ok()).flatten().filter(|o| o.starts_with(&[0xFF, 0xD8]))?;
    Some(base64::engine::general_purpose::STANDARD.encode(octets))
}

/// Range une demande ; `Ok(Some(enfonce))` pour le strobe, que l'appelant associe a son client.
fn demander(d: &mut Demandes, m: &Value) -> Result<Option<bool>, String> {
    let index = || m["index"].as_u64().filter(|n| *n < 10_000).map(|n| n as usize).ok_or("'index' doit etre un entier");
    let vrai = |cle: &str| m[cle].as_bool().ok_or(format!("'{cle}' doit etre vrai ou faux"));
    match m["cmd"].as_str().ok_or("'cmd' manque")? {
        "scene" => d.scene = Some(index()?),
        "ecran" => d.ecran = Some(index()?),
        "projection" => d.projection = Some(vrai("on")?),
        "master" => {
            let cle = m["key"].as_str().filter(|k| crate::salle::MASTERS.contains(k)).ok_or(format!("'key' doit etre l'un de : {}", crate::salle::MASTERS.join(", ")))?;
            let valeur = m["value"].as_f64().filter(|v| v.is_finite()).ok_or("'value' doit etre un nombre")?;
            d.masters.insert(cle.into(), valeur);
        }
        "strobe" => return vrai("down").map(Some),
        "panic" => (d.panique, d.masters) = (true, BTreeMap::new()),
        "mesure" => d.mesure = true,
        "quitter" => d.quitter = true,
        autre => return Err(format!("commande inconnue : {}", autre.chars().take(20).collect::<String>())),
    }
    Ok(None)
}

/// Fil d'ecriture d'un client : les messages tout de suite, l'etat quand il change.
fn ecrire(mut flux: TcpStream, messages: &mpsc::Receiver<Value>, partage: &Mutex<Partage>) {
    let mut envoye = Value::Null;
    let mut envoyer = |v: &Value| flux.write_all(format!("{v}\n").as_bytes()).is_ok();
    let mut prochain = Instant::now();
    loop {
        match messages.recv_timeout(prochain.saturating_duration_since(Instant::now()).max(Duration::from_millis(1))) {
            Ok(m) => {
                if !envoyer(&m) {
                    return;
                }
            }
            Err(RecvTimeoutError::Timeout) => {
                let etat = partage.lock().unwrap().etat.clone();
                if etat != envoye && !etat.is_null() {
                    if !envoyer(&json!({"type": "etat", "etat": etat})) {
                        return;
                    }
                    envoye = etat;
                }
                prochain = Instant::now() + ENTRE_ETATS;
            }
            Err(RecvTimeoutError::Disconnected) => return,
        }
    }
}

struct Lignes {
    flux: TcpStream,
    tampon: Vec<u8>,
}

impl Lignes {
    /// Une ligne de JSON ; `Ok(None)` si rien n'est arrive, `Err` si le client est parti ou ecrit n'importe quoi.
    fn suivante(&mut self) -> Result<Option<Value>, ()> {
        if let Some(fin) = self.tampon.iter().position(|o| *o == b'\n') {
            let ligne: Vec<u8> = self.tampon.drain(..=fin).collect();
            return serde_json::from_slice(&ligne).ok().filter(Value::is_object).map(Some).ok_or(());
        }
        if self.tampon.len() > LIGNE_MAX {
            return Err(());
        }
        let mut lu = [0u8; 2048];
        match self.flux.read(&mut lu) {
            Ok(0) => Err(()),
            Ok(n) => {
                self.tampon.extend_from_slice(&lu[..n]);
                Ok(None)
            }
            Err(e) if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut | ErrorKind::Interrupted) => Ok(None),
            Err(_) => Err(()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufRead, BufReader};

    fn attendre(quoi: &str, mut vrai: impl FnMut() -> bool) {
        let debut = Instant::now();
        while !vrai() {
            assert!(debut.elapsed() < Duration::from_secs(3), "{quoi}");
            std::thread::sleep(Duration::from_millis(5));
        }
    }

    fn ouvrir(nom: &str) -> (Canal, u16, String) {
        let f = std::env::temp_dir().join(format!("casual-proto-essai-{}", std::process::id())).join(nom);
        let c = Canal::ouvrir(&f, vec![Some(f.with_extension("jpg")), Some(f.clone())], || {}).unwrap();
        let v = crate::reglages::lire_json(&f).unwrap();
        (c, v["port"].as_u64().unwrap() as u16, v["jeton"].as_str().unwrap().into())
    }

    fn client(port: u16, jeton: &str) -> TcpStream {
        let mut s = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).unwrap();
        writeln!(s, "{}", json!({"jeton": jeton})).unwrap();
        s
    }

    #[test]
    fn jeton_exige() {
        let (c, port, jeton) = ouvrir("jeton.json");
        for faux in ["", "faux", &jeton[1..]] {
            let mut s = client(port, faux);
            let _ = writeln!(s, "{}", json!({"cmd": "panic"}));
            assert_eq!(s.read(&mut [0; 8]).unwrap_or(0), 0, "connexion fermee sans reponse");
        }
        let mut web = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).unwrap();
        web.write_all(b"POST / HTTP/1.1\r\n\r\n{\"cmd\": \"panic\"}\n").unwrap();
        assert_eq!(web.read(&mut [0; 8]).unwrap_or(0), 0, "une page web ne peut pas parler au canal");
        assert!(!c.prendre().panique);
    }

    #[test]
    fn seule_la_derniere_valeur_compte() {
        let (c, port, jeton) = ouvrir("valeurs.json");
        let mut s = client(port, &jeton);
        for i in 0..500 {
            writeln!(s, "{}", json!({"cmd": "master", "key": "bg_master", "value": i as f64 / 1000.0})).unwrap();
        }
        writeln!(s, "{}\n{}", json!({"cmd": "scene", "index": 3}), json!({"cmd": "scene", "index": 7})).unwrap();
        let mut dernier = None;
        attendre("scene 7", || {
            let d = c.prendre();
            assert!(d.masters.len() <= 1);
            dernier = d.masters.get("bg_master").copied().or(dernier);
            d.scene == Some(7)
        });
        assert_eq!(dernier, Some(0.499));
        // mauvaises demandes : une erreur en retour, le client reste connecte
        writeln!(s, "{}", json!({"cmd": "master", "key": "logo_path", "value": 1})).unwrap();
        writeln!(s, "{}", json!({"cmd": "formater"})).unwrap();
        c.publier(json!({"v": 1}));
        let mut r = BufReader::new(s.try_clone().unwrap()).lines().map(|l| serde_json::from_str::<Value>(&l.unwrap()).unwrap());
        let recus: Vec<String> = (0..3).map(|_| r.next().unwrap()["type"].as_str().unwrap().into()).collect();
        assert_eq!((recus.iter().filter(|t| *t == "erreur").count(), recus.iter().filter(|t| *t == "etat").count()), (2, 1), "{recus:?}");
        writeln!(s, "{}", json!({"cmd": "panic"})).unwrap();
        attendre("panique", || c.prendre().panique);
    }

    #[test]
    fn vignettes_et_plus_personne() {
        let (c, port, jeton) = ouvrir("vignettes.json");
        std::fs::write(c.fichier.with_extension("jpg"), [0xFF, 0xD8, 1]).unwrap();
        assert!(c.seul().is_some(), "personne encore");
        let mut s = client(port, &jeton);
        for index in [0, 1, 99] {
            writeln!(s, "{}", json!({"cmd": "vignette", "index": index})).unwrap();
        }
        let mut r = BufReader::new(s.try_clone().unwrap()).lines().map(|l| serde_json::from_str::<Value>(&l.unwrap()).unwrap());
        assert_eq!(r.next().unwrap(), json!({"type": "vignette", "index": 0, "data": "/9gB"}));
        assert!((0..2).all(|_| r.next().unwrap()["data"].is_null()), "pas un JPEG, puis hors de la liste : rien");
        assert!(c.seul().is_none());
        drop((s, r));
        attendre("plus personne", || c.seul().is_some());
    }

    #[test]
    fn strobe_lache_quand_le_client_part_ou_se_tait() {
        let (c, port, jeton) = ouvrir("strobe.json");
        let bas = json!({"cmd": "strobe", "down": true});
        let mut s = client(port, &jeton);
        writeln!(s, "{bas}").unwrap();
        attendre("tenu", || c.prendre().strobe);
        drop(s);
        let debut = Instant::now();
        attendre("client parti", || !c.prendre().strobe);
        assert!(debut.elapsed() < Duration::from_millis(500));
        let mut fige = client(port, &jeton);
        writeln!(fige, "{bas}").unwrap();
        attendre("tenu", || c.prendre().strobe);
        let debut = Instant::now();
        attendre("client fige", || !c.prendre().strobe);
        assert!(debut.elapsed() < Duration::from_secs(1), "{:?}", debut.elapsed());
        // appui et relachement entre deux images : l'appui n'est pas perdu
        writeln!(fige, "{bas}\n{}", json!({"cmd": "strobe", "down": false})).unwrap();
        attendre("appui bref", || c.prendre().appui);
    }
}
