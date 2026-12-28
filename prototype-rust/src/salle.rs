//! Les reglages de salle, qu'aucune scene ne touche : masters, strobe maintenu et panique.

use std::collections::BTreeMap;

use serde_json::Value;

use crate::reglages::{Table, Valeurs};

/// Les trois masters de l'ecran de jeu : intensite des effets, fond, overlay.
pub const MASTERS: [&str; 3] = ["fx_master", "bg_master", "overlay_master"];
/// Reglages que `fx_master` multiplie (`Renderer.draw`), parmi ceux que le prototype reprend.
const SUIT_INTENSITE: [&str; 4] = ["master", "holo_intensity", "holo_warp", "holo_dust"];
const ECLAIR_S: f64 = 0.07;
const PAUSE_S: f64 = 3.0;

/// Limiteur du strobe (securite du public), le meme que `core.controls.StrobeLimiter` : jamais plus de `hz` eclairs par seconde, et une rafale ne depasse pas
/// `duree` secondes, sinon pause forcee.
#[derive(Default)]
pub struct Limiteur {
    dernier: Option<f64>,
    rafale: Option<f64>,
    bloque: f64,
}

impl Limiteur {
    pub fn permet(&mut self, t: f64, hz: f64, duree: f64) -> bool {
        let (hz, duree) = (hz.clamp(1.0, 30.0), duree.clamp(1.0, 120.0));
        if t < self.bloque {
            return false;
        }
        let ecart = self.dernier.map_or(f64::MAX, |d| t - d);
        if ecart > 1.0 {
            self.rafale = None;
        }
        if ecart < 1.0 / hz - 1e-9 {
            return false;
        }
        match self.rafale {
            None => self.rafale = Some(t),
            Some(debut) if t - debut > duree => {
                (self.bloque, self.rafale) = (t + PAUSE_S, None);
                return false;
            }
            _ => {}
        }
        self.dernier = Some(t);
        true
    }
}

#[derive(Default)]
pub struct Salle {
    masters: BTreeMap<&'static str, f64>,
    panique: bool,
    limiteur: Limiteur,
    eclair: Option<f64>,
}

impl Salle {
    /// Les trois masters, pour l'etat publie.
    pub fn masters(&self) -> serde_json::Map<String, Value> {
        MASTERS.iter().map(|m| (m.to_string(), Value::from(self.masters.get(m).copied().unwrap_or(1.0)))).collect()
    }

    /// Faux si la cle n'est pas un master.
    pub fn regler(&mut self, table: &Table, cle: &str, valeur: f64) -> bool {
        let Some(cle) = MASTERS.iter().find(|m| **m == cle) else { return false };
        if let Some(v) = table.valider(cle, &Value::from(valeur)).and_then(|v| v.as_f64()) {
            self.masters.insert(cle, v);
        }
        true
    }

    /// Coupe ce qui deforme, masque ou fait clignoter ; les masters reviennent a 1. Dure jusqu'a la scene suivante.
    pub fn paniquer(&mut self) {
        self.masters.clear();
        (self.panique, self.eclair) = (true, None);
    }

    pub fn nouvelle_scene(&mut self) {
        self.panique = false;
    }

    /// Les reglages de la scene tels que le rendu doit les lire.
    pub fn appliquer(&self, scene: &Valeurs, table: &Table) -> Valeurs {
        let mut p = scene.clone();
        for (cle, v) in &self.masters {
            p.poser(cle, Value::from(*v));
        }
        if self.panique {
            for (cle, v) in &table.panique {
                p.poser(cle, v.clone());
            }
        }
        let intensite = p.nombre("fx_master");
        for cle in SUIT_INTENSITE {
            p.poser(cle, Value::from(p.nombre(cle) * intensite));
        }
        p
    }

    /// Force de l'eclair a l'instant `t`, 1 -> 0. `tenu` : quelqu'un maintient le strobe.
    pub fn strobe(&mut self, t: f64, tenu: bool, p: &Valeurs) -> f64 {
        if tenu && self.limiteur.permet(t, p.nombre("strobe_max_hz"), p.nombre("strobe_max_s")) {
            self.eclair = Some(t);
        }
        self.eclair.map_or(0.0, |debut| (1.0 - (t - debut) / ECLAIR_S).max(0.0))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::reglages::{lire_json, nombres};

    #[test]
    fn meme_limiteur_que_l_application() {
        let c = lire_json(&crate::dossier_export().join("calculs.json")).unwrap();
        for cas in c["strobe"].as_array().unwrap() {
            let (hz, duree) = (cas["hz"].as_f64().unwrap(), cas["duree"].as_f64().unwrap());
            let mut l = Limiteur::default();
            let permis: Vec<bool> = nombres(&cas["instants"]).iter().map(|t| l.permet(*t, hz, duree)).collect();
            let attendu: Vec<bool> = cas["attendu"].as_array().unwrap().iter().map(|x| x.as_bool().unwrap()).collect();
            assert_eq!(permis, attendu, "{hz} Hz, {duree} s");
        }
    }

    #[test]
    fn strobe_tenu_puis_lache() {
        let table = Table::lire(&crate::dossier_export().join("reglages.json")).unwrap();
        let (p, mut s) = (table.defauts(), Salle::default());
        let eclairs = |s: &mut Salle, de: f64, a: f64, tenu: bool| {
            let n = ((a - de) * 144.0) as usize;
            let v: Vec<f64> = (0..n).map(|i| s.strobe(de + i as f64 / 144.0, tenu, &p)).collect();
            v.windows(2).filter(|w| w[1] > w[0]).count() + (v[0] == 1.0) as usize
        };
        let un = eclairs(&mut s, 0.0, 1.0, true);
        assert!((8..=10).contains(&un), "{un} eclairs en une seconde (10 au plus)");
        let reste = eclairs(&mut s, 1.0, 20.0, true);
        assert!(reste < 150, "la pause forcee coupe une rafale trop longue : {reste}");
        s.strobe(20.0, false, &p);
        assert_eq!(s.strobe(20.0 + ECLAIR_S * 2.0, false, &p), 0.0, "lache : eteint");
    }

    #[test]
    fn masters_et_panique() {
        let table = Table::lire(&crate::dossier_export().join("reglages.json")).unwrap();
        let mut s = Salle::default();
        assert!(s.regler(&table, "bg_master", 7.0) && s.regler(&table, "fx_master", 0.5) && !s.regler(&table, "logo_x", 0.1));
        let p = s.appliquer(&table.defauts(), &table);
        assert_eq!((p.nombre("bg_master"), p.nombre("master"), p.nombre("logo_x")), (1.0, 0.5, 0.5), "borne, multiplie, et rien d'autre");
        s.paniquer();
        let p = s.appliquer(&table.defauts(), &table);
        assert_eq!((p.nombre("holo_on"), p.nombre("fx_master"), p.liste("fx_on")), (0.0, 1.0, vec![0.0; 5]));
        s.nouvelle_scene();
        assert!(s.appliquer(&table.defauts(), &table).allume("holo_on"));
    }
}
