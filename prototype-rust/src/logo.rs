//! L'image du logo : un PNG lu tel quel, ou l'image d'un texte preparee par `tools/export_prototype.py` (Pillow et le prototype ne dessinent pas les lettres pareil).

use std::path::{Path, PathBuf};

use image::{RgbaImage, imageops};

use crate::reglages::{Valeurs, lire_json};
use crate::uniforms::Logo;

const COTE_MAX: u32 = 2048;

/// Pixels RGBA a alpha deja multiplie, premiere ligne = haut.
pub struct ImageLogo {
    pub pixels: RgbaImage,
    pub est_texte: bool,
}

impl ImageLogo {
    pub fn info(&self) -> Logo {
        Logo { largeur: self.pixels.width(), hauteur: self.pixels.height(), est_texte: self.est_texte }
    }
}

/// Deux scenes de meme cle ont le meme logo.
pub fn cle(p: &Valeurs) -> String {
    match p.texte("logo_source") {
        "text" => cle_texte(p),
        source => format!("{source}\u{1f}{}", p.texte("logo_path")),
    }
}

/// Celle de `tools/export_prototype.py` : texte, police, couleur, alignement.
fn cle_texte(p: &Valeurs) -> String {
    ["text_content", "text_font", "text_color", "text_align"].map(|k| p.texte(k)).join("\u{1f}")
}

/// Le logo de la scene : `Ok(None)` s'il n'y en a pas, `Err` si on n'a pas pu le lire (a signaler, jamais un arret).
pub fn charger(p: &Valeurs, dossiers_textes: &[PathBuf]) -> Result<Option<ImageLogo>, String> {
    match p.texte("logo_source") {
        "text" => {
            if p.texte("text_content").trim().is_empty() {
                return Ok(None);
            }
            let cle = cle_texte(p);
            for dossier in dossiers_textes {
                let Ok(noms) = lire_json(&dossier.join("textes.json")) else { continue };
                if let Some(nom) = noms[cle.as_str()].as_str() {
                    return Ok(Some(ImageLogo { pixels: ouvrir(&dossier.join(nom))?, est_texte: true }));
                }
            }
            Err("image du texte absente : python tools/export_prototype.py --textes SCENES.json DOSSIER, puis --textes DOSSIER".into())
        }
        "video" => Ok(None),
        _ => {
            let chemin = p.texte("logo_path");
            if chemin.is_empty() || chemin.eq_ignore_ascii_case("none") {
                return Ok(None);
            }
            Ok(Some(ImageLogo { pixels: multiplier(ouvrir(Path::new(chemin))?), est_texte: false }))
        }
    }
}

fn ouvrir(chemin: &Path) -> Result<RgbaImage, String> {
    // le message ne donne que le nom du fichier : le chemin complet appartient a l'utilisateur
    let nom = chemin.file_name().unwrap_or_default().to_string_lossy().into_owned();
    Ok(image::open(chemin).map_err(|e| format!("logo illisible ({nom}) : {e}"))?.to_rgba8())
}

/// Alpha multiplie, puis image reduite a 2048 pixels au plus. Multiplier AVANT de reduire evite un lisere sombre ou clair sur les bords transparents.
fn multiplier(mut img: RgbaImage) -> RgbaImage {
    for px in img.pixels_mut() {
        let [couleur @ .., alpha] = &mut px.0;
        let a = *alpha as f32 / 255.0;
        couleur.iter_mut().for_each(|c| *c = (*c as f32 * a).round_ties_even() as u8);
    }
    let grand = img.width().max(img.height());
    if grand <= COTE_MAX {
        return img;
    }
    let k = COTE_MAX as f64 / grand as f64;
    let cote = |n: u32| ((n as f64 * k).round_ties_even() as u32).max(1);
    imageops::resize(&img, cote(img.width()), cote(img.height()), imageops::FilterType::Lanczos3)
}
