//! Les logos se lisent dans un fil a part : ouvrir un grand PNG prend des dizaines de millisecondes, l'image ne doit pas s'arreter pour autant.

use std::path::PathBuf;
use std::sync::Arc;
use std::sync::mpsc::{self, Receiver, Sender};

use crate::logo::{self, ImageLogo};
use crate::reglages::Valeurs;

/// Logos gardes en memoire : ceux des dernieres scenes.
const GARDES: usize = 12;

pub struct Pret {
    pub rang: usize,
    pub logo: Option<Arc<ImageLogo>>,
    /// Ce qui a empeche de lire le logo, a dire.
    pub souci: Option<String>,
}

pub struct Chargeur {
    demandes: Sender<(usize, Valeurs)>,
    prets: Receiver<Pret>,
}

impl Chargeur {
    pub fn nouveau(textes: Vec<PathBuf>, reveil: impl Fn() + Send + 'static) -> Chargeur {
        let (demandes, a_faire) = mpsc::channel::<(usize, Valeurs)>();
        let (envoi, prets) = mpsc::channel();
        std::thread::spawn(move || {
            let mut gardes: Vec<(String, Arc<ImageLogo>)> = Vec::new();
            while let Ok(mut demande) = a_faire.recv() {
                while let Ok(suivante) = a_faire.try_recv() {
                    demande = suivante; // seule la derniere scene demandee compte
                }
                let (rang, p) = demande;
                let cle = logo::cle(&p);
                let connu = gardes.iter().position(|(c, _)| *c == cle).map(|i| gardes.remove(i).1);
                let (logo, souci) = match connu.map(Ok).unwrap_or_else(|| logo::charger(&p, &textes).map(|l| l.map(Arc::new)).and_then(|l| l.ok_or(String::new()))) {
                    Ok(l) => {
                        gardes.push((cle, l.clone()));
                        gardes.drain(..gardes.len().saturating_sub(GARDES));
                        (Some(l), None)
                    }
                    Err(e) => (None, (!e.is_empty()).then_some(e)),
                };
                if envoi.send(Pret { rang, logo, souci }).is_err() {
                    return;
                }
                reveil();
            }
        });
        Chargeur { demandes, prets }
    }

    pub fn demander(&self, rang: usize, p: &Valeurs) {
        let _ = self.demandes.send((rang, p.clone()));
    }

    /// Le logo le plus recemment pret, sans attendre.
    pub fn pret(&self) -> Option<Pret> {
        self.prets.try_iter().last()
    }

    pub fn attendre(&self) -> Option<Pret> {
        self.prets.recv().ok()
    }
}
