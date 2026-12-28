//! Fond Coral, partie graphique : la simulation garde son etat d'une image a l'autre dans deux textures en aller-retour (porte de `engine/reaction.py`).

use std::path::Path;
use std::sync::Arc;

use glow::HasContext;

use crate::coral::{self, Marche, Plan, Symetrie};
use crate::reglages::{Table, Valeurs};
use crate::rendu::{Programme, Surface, lier, texture};
use crate::son::Niveaux;
use crate::uniforms::Uniforms;

/// Un seul changement de taille de grille par ce delai (secondes).
const DELAI_TAILLE: f64 = 0.4;
/// Le motif est controle a cette periode ; eteint, il repart des germes.
const VEILLE: f64 = 2.0;
const ETEINT: f32 = 0.002;
/// V plafonne plus bas en regime Living : il est releve a l'affichage.
const GAIN_LIVING: f64 = 1.25;

struct Carte {
    zones: glow::Texture,
    diffusion: glow::Texture,
    fbo: glow::Framebuffer,
}

/// Tout ce qui a la taille de la grille simulee.
struct Grille {
    etat: [Surface; 2],
    courant: usize,
    /// Copie qui rattrape l'etat en douceur (Fluidity).
    affiche: Option<([Surface; 2], usize)>,
    carte: Carte,
    demi: bool,
    taille: (u32, u32),
}

pub struct Simulation {
    gl: Arc<glow::Context>,
    pas: Programme,
    zones: Programme,
    copie: Programme,
    lissage: Programme,
    agrandir: Programme,
    grille: Option<Grille>,
    grande: Option<Surface>,
    plan: Plan,
    marche: Marche,
    pas_faits: u32,
    change: Option<f64>,
    veille: Option<f64>,
}

impl Simulation {
    pub fn nouvelle(gl: &Arc<glow::Context>, shaders: &Path, coins: glow::Buffer) -> Result<Simulation, String> {
        let programme = |nom: &str| Programme::charger(gl, shaders, nom, coins);
        Ok(Simulation {
            gl: gl.clone(),
            pas: programme("rd_step.frag")?,
            zones: programme("rd_zone.frag")?,
            copie: programme("rd_copy.frag")?,
            lissage: programme("rd_smooth.frag")?,
            agrandir: programme("rd_upscale.frag")?,
            grille: None,
            grande: None,
            plan: coral::PLAN,
            marche: Marche::default(),
            pas_faits: 0,
            change: None,
            veille: None,
        })
    }

    pub fn arreter(&mut self) {
        self.marche.arreter();
    }

    /// Fait avancer le motif de `dt` secondes et rend la texture que lit `scene.frag`.
    pub fn image(&mut self, p: &Valeurs, table: &Table, son: &Niveaux, dt: f64, t: f64) -> Result<glow::Texture, String> {
        let demi = coral::demi_precision(p);
        self.tailler(p.nombre("bg_rd_scale"), Plan::de(p), demi, t)?;
        if self.marche.doit_repartir(p, t, son) {
            self.semer(table, coral::symetrie(p), p.nombre("bg_rd_free"), demi)?;
        }
        let g = self.grille.as_ref().unwrap();
        let etape = self.marche.avancer(dt, p, son, g.taille, self.plan, g.demi);
        self.avancer(etape.pas, etape.zones.as_ref(), &etape.simulation, &etape.germes);
        self.surveiller(t, table, p)?;
        let douceur = p.nombre("bg_rd_smooth");
        if douceur > 0.0 {
            self.lisser(coral::rattrapage(dt, douceur))?;
        }
        self.montrer(coral::grille(p.nombre("bg_rd_scale")), douceur > 0.0, etape.living)
    }

    /// Grille a la taille voulue ; un motif deja la est recopie, il ne repart pas de zero.
    fn tailler(&mut self, echelle: f64, plan: Plan, demi: bool, t: f64) -> Result<(), String> {
        let taille = plan.grille(echelle);
        match &self.grille {
            Some(g) if g.taille == taille => self.plan = plan,
            Some(_) if self.change.is_some_and(|avant| t - avant < DELAI_TAILLE) => {}
            ancienne => {
                let demi = ancienne.as_ref().map_or(demi, |g| g.demi);
                let neuve = Grille::nouvelle(&self.gl, taille, demi)?;
                if let Some(g) = ancienne {
                    let gl = &self.gl;
                    unsafe {
                        gl.use_program(Some(self.copie.id()));
                        self.copie.unite(gl, "u_src", 0);
                        lier(gl, 0, g.etat[g.courant].texture);
                        self.copie.passe(gl, Some(neuve.etat[0].fbo), taille);
                    }
                }
                if let Some(g) = self.grille.replace(neuve) {
                    g.liberer(&self.gl);
                }
                (self.plan, self.change) = (plan, Some(t));
            }
        }
        Ok(())
    }

    /// Repart de l'etat initial, dans le format voulu.
    fn semer(&mut self, table: &Table, sym: Symetrie, libre: f64, demi: bool) -> Result<(), String> {
        let taille = self.grille.as_ref().unwrap().taille;
        if self.grille.as_ref().unwrap().demi != demi {
            let neuve = Grille::nouvelle(&self.gl, taille, demi)?;
            self.grille.replace(neuve).unwrap().liberer(&self.gl);
        }
        let germes = table.germes.initiaux(sym, libre, taille.0 as f64 / taille.1 as f64);
        let etat = coral::etat_initial(taille, &germes, self.plan.reduction, demi);
        let g = self.grille.as_ref().unwrap();
        let octets: Vec<u8> = etat.iter().flat_map(|x| x.to_ne_bytes()).collect();
        unsafe {
            lier(&self.gl, 0, g.etat[g.courant].texture);
            self.gl.tex_sub_image_2d(glow::TEXTURE_2D, 0, 0, 0, taille.0 as i32, taille.1 as i32, glow::RG, glow::FLOAT, glow::PixelUnpackData::Slice(Some(&octets)));
        }
        Ok(())
    }

    fn avancer(&mut self, pas: u32, zones: Option<&Uniforms>, valeurs: &Uniforms, germes: &[[f64; 3]]) {
        if pas == 0 {
            return;
        }
        let (gl, g) = (&self.gl, self.grille.as_mut().unwrap());
        unsafe {
            if let Some(z) = zones {
                self.zones.preparer(gl, z);
                self.zones.passe(gl, Some(g.carte.fbo), g.taille);
            }
            lier(gl, 1, g.carte.zones);
            lier(gl, 2, g.carte.diffusion);
            self.pas.preparer(gl, valeurs);
            for (nom, unite) in [("u_state", 0), ("u_zone", 1), ("u_ds", 2)] {
                self.pas.unite(gl, nom, unite);
            }
            let mut paquets = germes.chunks(4);
            for _ in 0..pas {
                let paquet = paquets.next().unwrap_or_default();
                if !paquet.is_empty() {
                    let mut v = [0f32; 12];
                    for (place, [x, y, rayon]) in v.chunks_mut(3).zip(paquet) {
                        place.copy_from_slice(&[*x as f32, *y as f32, (rayon / self.plan.reduction) as f32]);
                    }
                    self.pas.poser(gl, "u_seeds", &v);
                }
                self.pas.poser(gl, "u_nseeds", &[paquet.len() as f32]);
                self.pas.poser(gl, "u_step", &[(self.pas_faits % 4096) as f32]);
                self.pas_faits = self.pas_faits.wrapping_add(1);
                lier(gl, 0, g.etat[g.courant].texture);
                g.courant = 1 - g.courant;
                self.pas.passe(gl, Some(g.etat[g.courant].fbo), g.taille);
            }
        }
    }

    /// Un motif eteint (moyenne de V presque nulle) repart des germes. L'application change alors de graine ; ici, les memes germes.
    fn surveiller(&mut self, t: f64, table: &Table, p: &Valeurs) -> Result<(), String> {
        let depuis = *self.veille.get_or_insert(t);
        if t - depuis < VEILLE {
            return Ok(());
        }
        self.veille = Some(t);
        let g = self.grille.as_ref().unwrap();
        let mut octets = [0u8; 8];
        unsafe {
            lier(&self.gl, 0, g.etat[g.courant].texture);
            self.gl.generate_mipmap(glow::TEXTURE_2D);
            let niveau = g.taille.0.max(g.taille.1).ilog2() as i32;
            self.gl.get_tex_image(glow::TEXTURE_2D, niveau, glow::RG, glow::FLOAT, glow::PixelPackData::Slice(Some(&mut octets)));
        }
        if f32::from_ne_bytes([octets[4], octets[5], octets[6], octets[7]]) < ETEINT {
            self.semer(table, coral::symetrie(p), p.nombre("bg_rd_free"), g.demi)?;
        }
        Ok(())
    }

    fn lisser(&mut self, part: f64) -> Result<(), String> {
        let (gl, g) = (&self.gl, self.grille.as_mut().unwrap());
        let (paire, courant, part) = match g.affiche.take() {
            Some((paire, courant)) => (paire, courant, part),
            None => ([Surface::grille(gl, g.demi, g.taille)?, Surface::grille(gl, g.demi, g.taille)?], 0, 1.0),
        };
        unsafe {
            gl.use_program(Some(self.lissage.id()));
            self.lissage.unite(gl, "u_state", 0);
            self.lissage.unite(gl, "u_shown", 1);
            self.lissage.poser(gl, "u_alpha", &[part as f32]);
            lier(gl, 0, g.etat[g.courant].texture);
            lier(gl, 1, paire[courant].texture);
            self.lissage.passe(gl, Some(paire[1 - courant].fbo), g.taille);
        }
        g.affiche = Some((paire, 1 - courant));
        Ok(())
    }

    /// Le motif agrandi a la taille de la grille affichee.
    fn montrer(&mut self, pleine: (u32, u32), lisse: bool, living: f64) -> Result<glow::Texture, String> {
        let (gl, g) = (&self.gl, self.grille.as_ref().unwrap());
        if self.grande.as_ref().is_none_or(|s| s.taille != pleine) {
            let neuve = Surface::grille(gl, true, pleine)?;
            if let Some(s) = self.grande.replace(neuve) {
                s.liberer(gl);
            }
        }
        let grande = self.grande.as_ref().unwrap();
        let source = match &g.affiche {
            Some((paire, courant)) if lisse => paire[*courant].texture,
            _ => g.etat[g.courant].texture,
        };
        unsafe {
            gl.use_program(Some(self.agrandir.id()));
            self.agrandir.unite(gl, "u_src", 0);
            self.agrandir.poser(gl, "u_size", &[g.taille.0 as f32, g.taille.1 as f32]);
            self.agrandir.poser(gl, "u_gain", &[(1.0 + (GAIN_LIVING - 1.0) * living) as f32]);
            lier(gl, 0, source);
            self.agrandir.passe(gl, Some(grande.fbo), pleine);
        }
        Ok(grande.texture)
    }

    /// Fidelite (critere 3 de #537) : `pas` pas a cette forme depuis les germes, puis V affiche, premiere ligne en haut.
    pub fn essai(&mut self, table: &Table, forme: f64, demi: bool, pas: u32) -> Result<Vec<f32>, String> {
        self.tailler(1.0, coral::PLAN, demi, 0.0)?;
        self.semer(table, Symetrie::nouvelle("none", 4.0), 0.0, demi)?;
        self.pas_faits = 0; // l'arrondi au hasard en 16 bits en depend
        let u = coral::simulation(self.grille.as_ref().unwrap().taille, self.plan, demi, forme, self.plan.duree);
        (0..pas / 20).for_each(|_| self.avancer(20, None, &u, &[]));
        let (l, h) = coral::grille(1.0);
        self.montrer((l, h), false, 0.0)?;
        let mut octets = vec![0u8; (l * h * 8) as usize];
        unsafe {
            self.gl.bind_framebuffer(glow::FRAMEBUFFER, Some(self.grande.as_ref().unwrap().fbo));
            self.gl.read_pixels(0, 0, l as i32, h as i32, glow::RG, glow::FLOAT, glow::PixelPackData::Slice(Some(&mut octets)));
        }
        let v = |ligne: u32, colonne: u32| {
            let i = ((ligne * l + colonne) * 8 + 4) as usize;
            f32::from_ne_bytes([octets[i], octets[i + 1], octets[i + 2], octets[i + 3]])
        };
        Ok((0..h).rev().flat_map(|y| (0..l).map(move |x| (y, x))).map(|(y, x)| v(y, x)).collect())
    }
}

impl Surface {
    /// Surface de deux nombres par cellule, en boucle d'un bord a l'autre.
    fn grille(gl: &glow::Context, demi: bool, taille: (u32, u32)) -> Result<Surface, String> {
        let s = Surface::nouvelle(gl, if demi { glow::RG16F } else { glow::RG32F }, taille)?;
        unsafe {
            lier(gl, 0, s.texture);
            gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_WRAP_S, glow::REPEAT as i32);
            gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_WRAP_T, glow::REPEAT as i32);
        }
        Ok(s)
    }
}

impl Grille {
    fn nouvelle(gl: &glow::Context, taille: (u32, u32), demi: bool) -> Result<Grille, String> {
        let etat = [Surface::grille(gl, demi, taille)?, Surface::grille(gl, demi, taille)?];
        unsafe {
            // (F, K) toujours en 32 bits : la bande utile est etroite.
            let (zones, diffusion) = (texture(gl, glow::RG32F, taille, None)?, texture(gl, glow::RG16F, taille, None)?);
            let fbo = gl.create_framebuffer()?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(fbo));
            for (attache, t) in [(glow::COLOR_ATTACHMENT0, zones), (glow::COLOR_ATTACHMENT1, diffusion)] {
                lier(gl, 0, t);
                gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_MIN_FILTER, glow::NEAREST as i32);
                gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_MAG_FILTER, glow::NEAREST as i32);
                gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_WRAP_S, glow::REPEAT as i32);
                gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_WRAP_T, glow::REPEAT as i32);
                gl.framebuffer_texture_2d(glow::FRAMEBUFFER, attache, glow::TEXTURE_2D, Some(t), 0);
            }
            gl.draw_buffers(&[glow::COLOR_ATTACHMENT0, glow::COLOR_ATTACHMENT1]);
            match gl.check_framebuffer_status(glow::FRAMEBUFFER) {
                glow::FRAMEBUFFER_COMPLETE => Ok(Grille { etat, courant: 0, affiche: None, carte: Carte { zones, diffusion, fbo }, demi, taille }),
                e => Err(format!("carte des zones incomplete (0x{e:04x})")),
            }
        }
    }

    fn liberer(self, gl: &glow::Context) {
        self.etat.into_iter().chain(self.affiche.into_iter().flat_map(|(paire, _)| paire)).for_each(|s| s.liberer(gl));
        unsafe {
            gl.delete_framebuffer(self.carte.fbo);
            gl.delete_texture(self.carte.zones);
            gl.delete_texture(self.carte.diffusion);
        }
    }
}
