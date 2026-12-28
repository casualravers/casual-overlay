//! Reglages et scenes : la table vient de `export/reglages.json` (ecrite par `tools/export_prototype.py`), jamais d'une liste recopiee ici.

use std::collections::HashMap;
use std::path::{Path, PathBuf};

use serde_json::{Map, Value};

use crate::coral::Germes;

pub struct Reglage {
    pub defaut: Value,
    min: Option<f64>,
    max: Option<f64>,
    choix: Option<Vec<String>>,
    pub portee: String,
}

pub struct Table {
    ordre: Vec<String>,
    par_cle: HashMap<String, Reglage>,
    /// Champ de Noise field -> son numero dans le shader.
    pub champs_noise: Map<String, Value>,
    /// Type de halo -> son numero ; style -> [numero, saturation de base].
    pub halo_types: Map<String, Value>,
    pub halo_styles: Map<String, Value>,
    pub germes: Germes,
    /// Ce que la panique pose (`core.controls.PANIC_RESET`).
    pub panique: Map<String, Value>,
    /// Ancienne palette (classic / duo / test) -> style du damier.
    damier_anciens: Map<String, Value>,
}

/// Les valeurs de tous les reglages, completes : une cle de la table a toujours une valeur valide.
#[derive(Clone, Debug)]
pub struct Valeurs(HashMap<String, Value>);

impl Valeurs {
    pub fn nombre(&self, cle: &str) -> f64 {
        self.0.get(cle).and_then(Value::as_f64).unwrap_or(0.0)
    }

    pub fn texte(&self, cle: &str) -> &str {
        self.0.get(cle).and_then(Value::as_str).unwrap_or("")
    }

    pub fn liste(&self, cle: &str) -> Vec<f64> {
        self.0.get(cle).and_then(Value::as_array).map(|a| a.iter().filter_map(Value::as_f64).collect()).unwrap_or_default()
    }

    pub fn poser(&mut self, cle: &str, valeur: Value) {
        self.0.insert(cle.into(), valeur);
    }

    pub fn allume(&self, cle: &str) -> bool {
        self.nombre(cle) >= 0.5
    }
}

pub struct Scene {
    pub nom: String,
    pub valeurs: Valeurs,
    /// Ce que le prototype ne sait pas montrer dans cette scene, en clair.
    pub remarques: Vec<String>,
    /// Capture reduite prise par l'application (JPEG).
    pub vignette: Option<PathBuf>,
}

/// Effets non repris : (interrupteur, prefixes de leurs reglages, nom affiche).
const EFFETS_ABSENTS: &[(&str, &[&str], &str)] = &[
    ("cell_on", &["cell_"], "cellules"),
    ("melt_on", &["melt_"], "fonte acide"),
    ("text_ola_on", &["text_ola_"], "vague de lettres"),
    ("text_fill_on", &["text_fill_", "text_front_"], "remplissage du texte"),
    ("rchroma_on", &["rchroma_"], "chroma radial"),
    ("rgbtrail_on", &["rgbtrail_"], "trainee RGB"),
    ("kinv_on", &["kinv_"], "kick invert"),
    ("shock_on", &["shock_"], "shockwave"),
    ("drops_on", &["drops_"], "gouttes"),
    ("slice_on", &["slice_"], "tranches"),
    ("vhs_on", &["vhs_"], "VHS"),
    ("stutter_on", &["stutter_"], "saccades"),
    ("jelly_on", &["jelly_"], "gelatine"),
    ("twist_on", &["twist_"], "torsion"),
    ("shear_on", &["shear_"], "cisaillement"),
];

/// Reglages que le prototype applique vraiment.
const REPRIS: &[&str] = &[
    "fx_on",
    "fx_int",
    "fx_link",
    "fxl_on",
    "fxl_int",
    "master",
    "logo_source",
    "logo_path",
    "text_content",
    "text_font",
    "text_color",
    "text_align",
    "text_border",
    "text_scale",
    "logo_x",
    "logo_y",
    "logo_scale",
    "logo_opacity",
    "logo_glow",
    "logo_glow_radius",
    "logo_glow_color",
    "bg_mode",
    "bg_palette",
    "bg_checker_style",
    "bg_color1",
    "bg_color2",
    "bg_angle",
    "bg_hue",
    "bg_speed",
    "bg_tile",
    "bg_checker",
    "bg_flip",
    "bg_react",
    "bg_sto_field",
    "bg_sto_size",
    "bg_sto_regular",
    "bg_sto_vary",
    "bg_sto_density",
    "bg_sto_soft",
    "bg_sto_invert",
    "bg_sto_rainbow",
    "bg_sto_border",
    "bg_sto_border_color",
    "bg_sto_levels",
    "bg_sto_tile",
    "bg_sto_tile_stagger",
    "bg_sto_tex",
    "bg_sto_tex_scale",
    "bg_sto_tex_contrast",
    "bg_rd_shape",
    "bg_rd_scale",
    "bg_rd_speed",
    "bg_rd_redraw",
    "bg_rd_redraw_rate",
    "bg_rd_redraw_angle",
    "bg_rd_offset",
    "bg_rd_color1",
    "bg_rd_color2",
    "bg_rd_color3",
    "bg_rd_ground",
    "bg_rd_mix",
    "bg_rd_drift",
    "bg_rd_smooth",
    "bg_rd_void",
    "bg_rd_dens",
    "bg_rd_dens_amount",
    "bg_rd_dens_reach",
    "bg_rd_dens_count",
    "bg_rd_dens_drift",
    "bg_rd_layers",
    "bg_rd_sym",
    "bg_rd_branches",
    "bg_rd_free",
    "bg_rd_mask",
    "bg_rd_mask_count",
    "bg_rd_mask_size",
    "bg_rd_mask_angle",
    "bg_rd_mask_soft",
    "bg_rd_mask_invert",
    "bg_rd_mask_drift",
    "holo_on",
    "holo_type",
    "holo_style",
    "holo_a",
    "holo_b",
    "holo_intensity",
    "holo_reach",
    "holo_warp",
    "holo_dust",
    "holo_speed",
    "holo_wobble",
    "holo_wobble_speed",
    "holo_levels",
    "holo_edge",
    "holo_outline",
    "holo_sat",
    "holo_spread",
    "holo_fill",
    "holo_hue",
];

/// Reglages du son que le detecteur simple ne suit pas (sources, retards, routage), ou qui ne se voient qu'avec du son : pas signales.
const SON: &[&str] = &[
    "src_",
    "sens_",
    "lag_",
    "smooth_",
    "rt_",
    "rg_",
    "rn_",
    "noise_",
    "logo_pulse",
    "logo_jitter",
    "bg_zoom",
    "bg_contrast",
    "bg_edge",
    "xfx_react",
    "holo_react",
    "bg_rd_spawn",
    "bg_rd_bud",
];

/// Vieux noms que l'application convertit et qui ne touchent que le son : rien ne manque a l'image du prototype, on ne les signale pas.
const ANCIENS: &[&str] = &["noise_fx", "holo_react_"];

impl Table {
    pub fn lire(chemin: &Path) -> Result<Table, String> {
        let v = lire_json(chemin).map_err(|e| format!("{e}\nLance d'abord : python tools/export_prototype.py"))?;
        let mut table = Table {
            ordre: Vec::new(),
            par_cle: HashMap::new(),
            champs_noise: Map::new(),
            halo_types: Map::new(),
            halo_styles: Map::new(),
            germes: Germes::lire(&v["germes"]),
            panique: v["panique"].as_object().cloned().unwrap_or_default(),
            damier_anciens: Map::new(),
        };
        let textes = |v: &Value| -> Vec<String> { v.as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default() };
        table.champs_noise = v["champs_noise"].as_object().cloned().unwrap_or_default();
        table.halo_types = v["halo_types"].as_object().cloned().unwrap_or_default();
        table.halo_styles = v["halo_styles"].as_object().cloned().unwrap_or_default();
        table.damier_anciens = v["damier_anciens"].as_object().cloned().unwrap_or_default();
        for r in v["reglages"].as_array().ok_or("reglages.json : la liste « reglages » manque")? {
            let cle = r["cle"].as_str().ok_or("reglages.json : un reglage sans cle")?.to_string();
            let mut defaut = r["defaut"].clone();
            if cle == "logo_path" {
                defaut = v["logo_defaut"].clone();
            }
            let choix = r["choix"].is_array().then(|| textes(&r["choix"]));
            let portee = r["portee"].as_str().unwrap_or("look").to_string();
            table.par_cle.insert(cle.clone(), Reglage { defaut, min: r["min"].as_f64(), max: r["max"].as_f64(), choix, portee });
            table.ordre.push(cle);
        }
        Ok(table)
    }

    pub fn defauts(&self) -> Valeurs {
        Valeurs(self.par_cle.iter().map(|(k, r)| (k.clone(), r.defaut.clone())).collect())
    }

    /// Meme regle que `params_schema.validate` : mauvais type, mauvaise longueur ou valeur hors des choix = refuse ; un nombre hors plage est ramene dedans.
    pub fn valider(&self, cle: &str, valeur: &Value) -> Option<Value> {
        let r = self.par_cle.get(cle)?;
        let borner = |x: f64| x.max(r.min.unwrap_or(f64::MIN)).min(r.max.unwrap_or(f64::MAX));
        match &r.defaut {
            Value::Array(modele) => {
                let liste = valeur.as_array().filter(|l| l.len() == modele.len())?;
                let mut sortie = Vec::with_capacity(liste.len());
                for (x, d) in liste.iter().zip(modele) {
                    let n = borner(x.as_f64()?);
                    sortie.push(if d.is_f64() { Value::from(n) } else { Value::from(n.trunc() as i64) });
                }
                Some(Value::Array(sortie))
            }
            Value::String(_) | Value::Null => {
                let s = valeur.as_str()?;
                r.choix.as_ref().is_none_or(|c| c.iter().any(|x| x == s)).then(|| valeur.clone())
            }
            _ => valeur.as_f64().map(|x| Value::from(borner(x))),
        }
    }

    /// Une scene du fichier -> ses reglages, comme `core.scenes.scene_values` par-dessus les valeurs par defaut. Rien n'arrete la lecture : tout ce qui ne va pas est liste.
    pub fn scene(&self, brute: &Value) -> Scene {
        let mut valeurs = self.defauts();
        let mut remarques = Vec::new();
        let nom = brute["name"].as_str().unwrap_or("(sans nom)").to_string();
        let source = brute["bg"].as_str().unwrap_or("live").to_string();
        if let Some(overlay) = brute["overlay"].as_object() {
            let mut overlay = overlay.clone();
            // Ancienne case « Halo d'origine » : 1 -> Oval, 0 -> Contour, sauf si le type est deja ecrit.
            if let Some(ancien) = overlay.remove("holo_legacy") {
                overlay.entry("holo_type").or_insert(Value::from(if ancien.as_f64().is_some_and(|x| x >= 0.5) { "oval" } else { "contour" }));
            }
            self.poser(&mut valeurs, &overlay, |portee| portee == "look", &mut remarques);
        }
        if let (true, Some(fond)) = (source != "live", brute["fond"].as_object()) {
            let mut fond = fond.clone();
            // Ancienne palette (#460) : classic / duo / test -> damier + son style.
            if let Some(style) = fond.get("bg_palette").and_then(Value::as_str).and_then(|p| self.damier_anciens.get(p)).cloned() {
                fond.insert("bg_palette".into(), "damier".into());
                fond.insert("bg_checker_style".into(), style);
            }
            self.poser(&mut valeurs, &fond, |portee| portee == "bg", &mut remarques);
        }
        valeurs.0.insert("bg_mode".into(), Value::from(source.as_str()));
        self.manques(&valeurs, brute, &mut remarques);
        Scene { nom, valeurs, remarques, vignette: None }
    }

    fn poser(&self, valeurs: &mut Valeurs, lus: &Map<String, Value>, garde: impl Fn(&str) -> bool, remarques: &mut Vec<String>) {
        for (cle, valeur) in lus {
            if cle == "_automation" {
                continue;
            }
            let Some(r) = self.par_cle.get(cle) else {
                if !ANCIENS.iter().any(|a| cle.starts_with(a)) {
                    remarques.push(format!("reglage inconnu : {cle}"));
                }
                continue;
            };
            if !garde(&r.portee) {
                continue; // reglage de salle ou de l'autre couche : une scene n'y touche pas
            }
            match self.valider(cle, valeur) {
                Some(v) => {
                    valeurs.0.insert(cle.clone(), v);
                }
                None => remarques.push(format!("valeur refusee : {cle}")),
            }
        }
    }

    fn manques(&self, p: &Valeurs, brute: &Value, remarques: &mut Vec<String>) {
        match (p.texte("bg_mode"), p.texte("bg_palette")) {
            ("pattern", "labyrinthe") if p.nombre("bg_rd_instant") > 0.0 => remarques.push("Instant colonization : ignoree".into()),
            ("pattern", "stochastique") if p.texte("bg_sto_tex") == "tiling" => remarques.push("texture Tiling : points pleins".into()),
            ("pattern", _) => {}
            ("video", _) => remarques.push("fond video : fond noir".into()),
            _ => remarques.push(format!("fond audio2wave ({}) : fond noir", brute["mode"].as_str().unwrap_or("live"))),
        }
        if p.allume("holo_on") && p.texte("holo_type") == "oval" {
            remarques.push("halo Oval : pas de halo".into());
        }
        if p.texte("logo_source") == "video" {
            remarques.push("logo video : pas de logo".into());
        }
        if p.texte("logo_source") == "text" && !p.texte("logo_texts").trim().is_empty() {
            remarques.push("rotation des textes : premier texte seulement".into());
        }
        let mut couverts: Vec<&str> = Vec::new();
        for (interrupteur, prefixes, nom) in EFFETS_ABSENTS {
            if p.allume(interrupteur) {
                remarques.push(format!("effet non repris : {nom}"));
            }
            couverts.extend(*prefixes);
        }
        let automations = |bloc: &str| brute[bloc]["_automation"].as_object().is_some_and(|a| a.values().any(|x| x["enabled"].as_bool() == Some(true)));
        if automations("overlay") || automations("fond") {
            remarques.push("automations : reglages fixes".into());
        }
        for cle in &self.ordre {
            let r = &self.par_cle[cle];
            let ignore = REPRIS.contains(&cle.as_str()) || SON.iter().chain(&couverts).any(|x| cle.starts_with(x));
            let autre_fond = cle.starts_with("bg_rd_") || cle.starts_with("bg_video") || cle.starts_with("bg_sto_");
            let autre = autre_fond || matches!(cle.as_str(), "logo_video" | "logo_key" | "logo_texts" | "text_bars" | "auto_master");
            if !ignore && !autre && (r.portee == "look" || r.portee == "bg") && !egales(&p.0[cle], &r.defaut) {
                remarques.push(format!("reglage non repris : {cle}"));
            }
        }
    }
}

fn egales(a: &Value, b: &Value) -> bool {
    match (a.as_f64(), b.as_f64()) {
        (Some(x), Some(y)) => (x - y).abs() < 1e-9,
        _ => a == b,
    }
}

pub fn nombres(v: &Value) -> Vec<f64> {
    v.as_array().map(|a| a.iter().filter_map(Value::as_f64).collect()).unwrap_or_default()
}

pub fn lire_json(chemin: &Path) -> Result<Value, String> {
    let texte = std::fs::read_to_string(chemin).map_err(|e| format!("{} : {e}", chemin.display()))?;
    serde_json::from_str(texte.trim_start_matches('\u{feff}')).map_err(|e| format!("{} : {e}", chemin.display()))
}

/// Les scenes d'un fichier de l'application (lecture seule). Les vignettes sont dans `previews`, a cote du fichier ; seul leur nom compte, jamais un chemin.
pub fn lire_scenes(chemin: &Path, table: &Table) -> Result<Vec<Scene>, String> {
    let v = lire_json(chemin)?;
    let liste = v["scenes"].as_array().ok_or_else(|| format!("{} : pas de liste « scenes »", chemin.display()))?;
    let previews = chemin.parent().unwrap_or(Path::new("")).join("previews");
    let vignette = |s: &Value| Some(previews.join(Path::new(s["preview"].as_str()?).file_name()?)).filter(|f| f.is_file());
    Ok(liste.iter().filter(|s| s.is_object()).map(|s| Scene { vignette: vignette(s), ..table.scene(s) }).collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn table() -> Table {
        Table::lire(&crate::dossier_export().join("reglages.json")).unwrap()
    }

    #[test]
    fn valide_comme_python() {
        let t = table();
        assert_eq!(t.valider("logo_scale", &json!(9)), Some(json!(0.95)), "hors plage : ramene dedans");
        assert_eq!(t.valider("bg_sto_field", &json!("spirale")), None, "hors des choix : refuse");
        assert_eq!(t.valider("fx_on", &json!([1, 0])), None, "mauvaise longueur : refuse");
        assert_eq!(t.valider("fx_on", &json!([3, 0, 1, -1, 1])), Some(json!([1, 0, 1, 0, 1])));
        assert_eq!(t.valider("logo_x", &json!("0.5")), None, "mauvais type : refuse");
        assert_eq!(t.valider("nexiste_pas", &json!(1)), None);
    }

    #[test]
    fn scene_ancienne_palette_et_salle() {
        let t = table();
        let s = t.scene(&json!({"name": "a", "bg": "pattern", "fond": {"bg_palette": "duo", "logo_x": 0.1}, "overlay": {"bg_angle": 12, "holo_on": 0.0, "noise_fx": [0, 0, 0, 0, 0], "overlay_master": 0.2}}));
        assert_eq!((s.valeurs.texte("bg_palette"), s.valeurs.texte("bg_checker_style")), ("damier", "duo"));
        assert_eq!((s.valeurs.nombre("logo_x"), s.valeurs.nombre("bg_angle"), s.valeurs.nombre("overlay_master")), (0.5, 0.0, 1.0), "chaque bloc ne touche que sa portee");
        assert!(s.remarques.is_empty(), "{:?}", s.remarques);
    }

    #[test]
    fn ce_qui_manque_est_dit_sans_arret() {
        let t = table();
        let s = t.scene(
            &json!({"name": "b", "bg": "pattern", "fond": {"bg_palette": "labyrinthe", "bg_rd_instant": 0.5}, "overlay": {"cell_on": 1.0, "futur": 3, "logo_x": "gauche", "logo_source": "video", "holo_legacy": 1}}),
        );
        let tout = s.remarques.join(" | ");
        for mot in ["Instant colonization", "cellules", "halo Oval", "futur", "logo_x", "logo video"] {
            assert!(tout.contains(mot), "{mot} absent de : {tout}");
        }
        assert!(t.scene(&json!({"bg": "live", "mode": "snap"})).remarques.iter().any(|r| r.contains("snap")));
        assert!(t.scene(&json!({})).remarques.iter().any(|r| r.contains("audio2wave")), "scene vide : affichee, pas d'arret");
    }
}
