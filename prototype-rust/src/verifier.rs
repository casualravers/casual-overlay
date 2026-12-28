//! Comparaison des images avec celles de l'application, et mesure du temps GPU, hors ecran.

use std::sync::Arc;

use glow::HasContext;

use crate::reglages::{Scene, Table, Valeurs, lire_json};
use crate::rendu::{HorsEcran, Rendu};
use crate::salle::Salle;
use crate::son::Niveaux;
use crate::{dossier_export, dossier_shaders, logo, uniforms};

/// Ecart moyen accepte entre les deux images, sur 255 (critere 5 de #526).
const ECART_MOYEN: f64 = 2.0;

/// Les reglages d'un cas : ceux de la scene, avec les masters ou la panique que l'application a recus aussi.
pub fn valeurs_du_cas(cas: &serde_json::Value, s: &Scene, table: &Table) -> Valeurs {
    let mut salle = Salle::default();
    for (cle, v) in cas["masters"].as_object().into_iter().flatten() {
        salle.regler(table, cle, v.as_f64().unwrap_or(1.0));
    }
    if cas["panique"].as_bool() == Some(true) {
        salle.paniquer();
    }
    salle.appliquer(&s.valeurs, table)
}

fn preparer(gl: &Arc<glow::Context>, s: &Scene) -> Result<Rendu, String> {
    let mut r = Rendu::nouveau(gl.clone(), &dossier_shaders())?;
    r.poser_logo(logo::charger(&s.valeurs, &[dossier_export().join("textes")])?.as_ref())?;
    Ok(r)
}

pub fn comparer(gl: &Arc<glow::Context>, table: &Table, scenes: &[Scene]) -> Result<(), String> {
    let export = dossier_export();
    let attendu = lire_json(&export.join("cas.json"))?;
    let taille = (attendu["taille"][0].as_u64().unwrap_or(0) as u32, attendu["taille"][1].as_u64().unwrap_or(0) as u32);
    let (images, pas) = (attendu["images"].as_u64().unwrap_or(1), attendu["pas"].as_f64().unwrap_or(1.0 / 60.0));
    println!("References dessinees sur : {}", attendu["carte"].as_str().unwrap_or("?"));
    let sorties = export.join("prototype");
    std::fs::create_dir_all(&sorties).map_err(|e| e.to_string())?;
    let mut rates = 0;
    // Chaque scene seule, puis plusieurs l'une apres l'autre dans le meme rendu : rien ne doit rester de la precedente.
    let mut essais: Vec<(&str, Vec<&Scene>)> = scenes.iter().map(|s| (s.nom.as_str(), vec![s])).collect();
    for (nom, suite) in attendu["suites"].as_object().ok_or("cas.json : enchainements absents")? {
        let suite = suite.as_array().into_iter().flatten().map(|n| scenes.iter().find(|s| n.as_str() == Some(&s.nom)).ok_or(format!("{nom} : scene {n} absente")));
        essais.push((nom, suite.collect::<Result<_, _>>()?));
    }
    for (nom, enchaine) in essais {
        let s = *enchaine.last().unwrap();
        let cas = attendu["cas"].as_array().into_iter().flatten().find(|c| c["nom"] == nom).unwrap_or(&serde_json::Value::Null);
        let valeurs: Vec<Valeurs> = enchaine.iter().map(|s| valeurs_du_cas(cas, s, table)).collect();
        let mut r = preparer(gl, s)?;
        let ecran = HorsEcran::nouveau(gl, taille)?;
        for i in 0..images * enchaine.len() as u64 {
            r.horloge.son = Niveaux::lire(&cas["son"][i as usize]);
            r.dessiner(ecran.cible(), taille, &valeurs[(i / images) as usize], table, i as f64 * pas)?;
        }
        let img = ecran.lire(gl);
        img.save(sorties.join(format!("{}.png", nom))).map_err(|e| e.to_string())?;
        let reference = image::open(export.join("reference").join(format!("{}.png", nom))).map_err(|e| format!("reference de {} : {e}", nom))?.to_rgb8();
        if reference.dimensions() != img.dimensions() {
            return Err(format!("reference de {} : taille differente", nom));
        }
        let ecarts = || img.as_raw().iter().zip(reference.as_raw()).map(|(a, b)| a.abs_diff(*b));
        let moyen = ecarts().map(f64::from).sum::<f64>() / img.as_raw().len() as f64;
        let (pire, loin) = (ecarts().max().unwrap_or(0), ecarts().filter(|e| *e > 8).count() as f64 / img.as_raw().len() as f64);
        // Effets coupes = aucune passe de plus : fond et composition, le champ de Noise field, le logo, et le halo (graines, distances, champ).
        let halo = if uniforms::halo_allume(valeurs.last().unwrap(), r.logo()) { 2 + uniforms::pas_halo((taille.0 / 4, taille.1 / 4)).len() } else { 0 };
        let prevues = 2 + uniforms::noise_field(&s.valeurs) as usize + r.logo().is_some() as usize + halo;
        if r.passes != prevues {
            println!("  {} : {} passes au lieu de {prevues}", nom, r.passes);
        }
        let bon = moyen <= ECART_MOYEN && r.passes == prevues;
        rates += !bon as u32;
        println!("  [{}] {:16} ecart moyen {moyen:.4} / 255, pire {pire}, valeurs a plus de 8 : {:.3} %", if bon { "OK" } else { "ECHEC" }, nom, loin * 100.0);
    }
    if rates > 0 { Err(format!("{rates} image(s) trop differentes de l'application (voir {})", sorties.display())) } else { Ok(()) }
}

pub fn mesurer(gl: &Arc<glow::Context>, table: &Table, scenes: &[Scene]) -> Result<(), String> {
    let taille = (1920, 1080);
    println!("Prototype, {} x {}", taille.0, taille.1);
    for s in scenes {
        let mut r = preparer(gl, s)?;
        let ecran = HorsEcran::nouveau(gl, taille)?;
        let mut ms = Vec::new();
        for i in 0..240 {
            let chrono = Chrono::nouveau(gl)?;
            r.dessiner(ecran.cible(), taille, &s.valeurs, table, 20.0 + i as f64 / 60.0)?;
            ms.push(chrono.finir(gl));
        }
        let mut utiles = ms.split_off(40);
        utiles.sort_by(f64::total_cmp);
        println!("  {:16} {:6.2} ms", s.nom, utiles[utiles.len() / 2]);
    }
    Ok(())
}

/// Motifs murs de Coral pour `tools/export_prototype.py --coral` : 6000 pas depuis les memes germes, trois formes, etat en 16 et en 32 bits.
pub fn coral(gl: &Arc<glow::Context>, table: &Table) -> Result<(), String> {
    let sorties = dossier_export().join("coral");
    std::fs::create_dir_all(&sorties).map_err(|e| e.to_string())?;
    let mut r = Rendu::nouveau(gl.clone(), &dossier_shaders())?;
    for (nom, forme) in [("points", 0.0), ("lignes", 1.0), ("taches", 2.0)] {
        for demi in [true, false] {
            let v = r.essai_coral(table, forme, demi, 6000)?;
            let octets: Vec<u8> = v.iter().flat_map(|x| x.to_le_bytes()).collect();
            std::fs::write(sorties.join(format!("{nom}-{}.f32", if demi { 16 } else { 32 })), octets).map_err(|e| e.to_string())?;
        }
    }
    let carte = unsafe { gl.get_parameter_string(glow::RENDERER) };
    std::fs::write(sorties.join("carte.txt"), &carte).map_err(|e| e.to_string())?;
    println!("Motifs ecrits dans {} ({carte}). Suite : python tools/export_prototype.py --coral", sorties.display());
    Ok(())
}

/// Temps passe par la carte graphique entre la creation et `arreter`.
pub struct Chrono(glow::Query);

impl Chrono {
    pub fn nouveau(gl: &glow::Context) -> Result<Chrono, String> {
        unsafe {
            let q = gl.create_query()?;
            gl.begin_query(glow::TIME_ELAPSED, q);
            Ok(Chrono(q))
        }
    }

    pub fn arreter(&self, gl: &glow::Context) {
        unsafe { gl.end_query(glow::TIME_ELAPSED) }
    }

    /// Le resultat en millisecondes s'il est pret (`attendre` : on bloque jusque-la), puis libere la mesure.
    pub fn resultat(&self, gl: &glow::Context, attendre: bool) -> Option<f64> {
        unsafe {
            if !attendre && gl.get_query_parameter_u32(self.0, glow::QUERY_RESULT_AVAILABLE) == 0 {
                return None;
            }
            let ns = gl.get_query_parameter_u32(self.0, glow::QUERY_RESULT);
            gl.delete_query(self.0);
            Some(ns as f64 / 1e6)
        }
    }

    fn finir(self, gl: &glow::Context) -> f64 {
        self.arreter(gl);
        self.resultat(gl, true).unwrap_or(0.0)
    }
}
