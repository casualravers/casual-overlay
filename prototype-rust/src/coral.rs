//! Fond Coral, partie calcul : plan de la simulation, germes, zones, masque, densite et redessin continu, portes de `core/reaction.py` et de
//! `Renderer._labyrinth`. Aucun appel graphique ici ; les passes sont dans `simulation.rs`.
//! « Instant colonization » n'est pas repris. Les germes des kicks sont tires au hasard, pas aux memes places.

use std::f64::consts::PI;

use serde_json::Value;

use crate::reglages::Valeurs;
use crate::son::Niveaux;
use crate::uniforms::{Uniforms, hasard};

const TACHES: [f64; 2] = [0.0367, 0.0649];
const LIGNES: [f64; 2] = [0.0290, 0.0570];
const PLAGES: [f64; 2] = [0.0440, 0.0600];
const LIVING: [[f64; 2]; 2] = [[0.0180, 0.0550], [0.0180, 0.0510]];
const PAS_PAR_S: f64 = 600.0;
const PAS_MAX: u32 = 110;
/// Cellules x pas par image au plus : etat en 32 bits, en 16 bits.
const BUDGET: (u32, u32) = (12_500_000, 20_000_000);
const RAYON_GERME: f64 = 3.0;
const DECALAGE_LIBRE: f64 = 0.04;
const SEL: f64 = 11.0;
/// Bande de Wave : largeur effacee, largeur semee, bord, ondulation (amplitude, pulsation).
const BANDE: (f64, f64, f64, (f64, f64)) = (0.18, 0.16, 0.02, (0.03, 7.0));
const TEMPS_BANDE: f64 = 2400.0;
const TEMPS_LIVING: f64 = 1500.0;
/// Delai avant de repartir des germes quand la symetrie change.
const DELAI_SYMETRIE: f64 = 0.4;

/// Comment la simulation est calculee (#407) : cellules affichees par cellule simulee, duree maximale d'un pas, correction de la diffusion (points, lignes).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Plan {
    pub reduction: f64,
    pub duree: f64,
    gain: (f64, f64),
}

pub const PLAN: Plan = Plan { reduction: 2.0, duree: 3.0, gain: (1.18, 1.08) };
pub const PLAN_DENSITE: Plan = Plan { reduction: std::f64::consts::SQRT_2, duree: 1.8, gain: (1.08, 1.03) };

impl Plan {
    pub fn de(p: &Valeurs) -> Plan {
        if p.texte("bg_rd_dens") == "none" { PLAN } else { PLAN_DENSITE }
    }

    pub fn diffusion(&self, forme: f64) -> f64 {
        let k = (forme / 0.6).clamp(0.0, 1.0);
        (self.gain.0 + (self.gain.1 - self.gain.0) * k) / (self.reduction * self.reduction)
    }

    /// Taille de la grille simulee.
    pub fn grille(&self, echelle: f64) -> (u32, u32) {
        let (l, h) = grille(echelle);
        let reduire = |n: u32| ((n as f64 / self.reduction).round_ties_even() as u32).max(1);
        (reduire(l), reduire(h))
    }
}

/// Taille de la grille affichee : plus l'echelle est grande, plus le motif est gros.
pub fn grille(echelle: f64) -> (u32, u32) {
    let s = echelle.clamp(0.3, 2.0);
    ((384.0 / s).round_ties_even() as u32, (216.0 / s).round_ties_even() as u32)
}

/// (nombre de pas, duree de chacun) pour cette image : le temps simule est exact, sauf au-dela du plafond.
pub fn pas_par_image(dt: f64, vitesse: f64, energie: f64, (l, h): (u32, u32), plan: Plan, demi: bool) -> (u32, f64) {
    let voulu = dt.max(0.0) * PAS_PAR_S * vitesse.max(0.0) * (1.0 + energie.max(0.0));
    if voulu <= 1e-9 {
        return (0, 0.0);
    }
    let n = (voulu / plan.duree - 1e-9).ceil();
    let plafond = (if demi { BUDGET.1 } else { BUDGET.0 } / (l * h).max(1)).clamp(1, PAS_MAX);
    if n > plafond as f64 { (plafond, plan.duree) } else { (n as u32, voulu / n) }
}

fn melange(a: [f64; 2], b: [f64; 2], t: f64) -> [f64; 2] {
    [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
}

/// (F, K) du modele : 0 = points, 1 = lignes, 2 = grosses plages.
pub fn forme_fk(forme: f64) -> [f64; 2] {
    let s = forme.clamp(0.0, 2.0);
    if s <= 1.0 { melange(TACHES, LIGNES, s) } else { melange(LIGNES, PLAGES, s - 1.0) }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Symetrie {
    pub numero: u32,
    branches: u32,
}

impl Symetrie {
    pub fn nouvelle(nom: &str, branches: f64) -> Symetrie {
        let numero = ["none", "mirror_lr", "mirror_tb", "quad", "rot"].iter().position(|x| *x == nom).unwrap_or(0) as u32;
        Symetrie { numero, branches: (branches as i64).clamp(2, 8) as u32 }
    }

    /// Ce qui oblige a repartir des germes quand il change.
    fn signature(&self) -> (u32, u32) {
        (self.numero, if self.numero == 4 { self.branches } else { 0 })
    }

    fn copies(&self) -> u32 {
        match self.numero {
            0 => 1,
            3 => 4,
            4 => self.branches,
            _ => 2,
        }
    }

    fn orbite(&self, x: f64, y: f64, aspect: f64) -> Vec<(f64, f64)> {
        match self.numero {
            1 => vec![(x, y), (1.0 - x, y)],
            2 => vec![(x, y), (x, 1.0 - y)],
            3 => vec![(x, y), (1.0 - x, y), (x, 1.0 - y), (1.0 - x, 1.0 - y)],
            4 => {
                let (dx, dy) = ((x - 0.5) * aspect, y - 0.5);
                let tour = |i: u32| {
                    let (s, c) = (2.0 * PI * i as f64 / self.branches as f64).sin_cos();
                    (0.5 + (dx * c - dy * s) / aspect, 0.5 + dx * s + dy * c)
                };
                (0..self.branches).map(tour).collect()
            }
            _ => vec![(x, y)],
        }
    }

    /// Coordonnees repliees par la symetrie, comme `fold` du shader.
    fn replier(&self, mut x: f64, mut y: f64, aspect: f64) -> (f64, f64) {
        if matches!(self.numero, 1 | 3) {
            x = 0.5 - (x - 0.5).abs();
        }
        if matches!(self.numero, 2 | 3) {
            y = 0.5 - (y - 0.5).abs();
        }
        if self.numero == 4 {
            let (dx, dy) = ((x - 0.5) * aspect, y - 0.5);
            let secteur = 2.0 * PI / self.branches as f64;
            let a = dy.atan2(dx).rem_euclid(secteur);
            let (a, r) = (a.min(secteur - a), dx.hypot(dy));
            (x, y) = (0.5 + r * a.cos() / aspect, 0.5 + r * a.sin());
        }
        (x, y)
    }
}

/// Une copie d'un germe, decalee par la Liberte.
fn copie((x, y): (f64, f64), e: [f64; 3], libre: f64, aspect: f64) -> [f64; 3] {
    let d = DECALAGE_LIBRE * libre;
    [(x + d * e[0] / aspect).rem_euclid(1.0), (y + d * e[1]).rem_euclid(1.0), RAYON_GERME * (1.0 + 0.3 * libre * e[2])]
}

/// Tirages au hasard de Python, exportes : ils ne se refont pas a l'identique en Rust.
#[derive(Clone, Default)]
pub struct Germes {
    positions: Vec<Vec<f64>>,
    ecarts: Vec<Vec<f64>>,
}

impl Germes {
    pub fn lire(v: &Value) -> Germes {
        let listes = |v: &Value| -> Vec<Vec<f64>> { v.as_array().map(|a| a.iter().map(crate::reglages::nombres).collect()).unwrap_or_default() };
        Germes { positions: listes(&v["positions"]), ecarts: listes(&v["ecarts"]) }
    }

    /// Germes de l'etat initial (x, y, rayon), y vers le bas : repetes selon la symetrie, decales par la Liberte.
    pub fn initiaux(&self, sym: Symetrie, libre: f64, aspect: f64) -> Vec<[f64; 3]> {
        if sym.numero == 0 {
            return self.positions.iter().map(|p| [p[0], p[1], RAYON_GERME]).collect();
        }
        let base = ((self.positions.len() as f64 / sym.copies() as f64).round_ties_even() as usize).max(1);
        let libre = libre.clamp(0.0, 1.0);
        let copies = self.positions.iter().take(base).flat_map(|p| sym.orbite(p[0], p[1], aspect));
        copies.zip(&self.ecarts).map(|(p, e)| copie(p, [e[0], e[1], e[2]], libre, aspect)).collect()
    }
}

/// Redessin continu (#532) pour une image.
#[derive(Clone, Copy, Debug, Default)]
pub struct Redessin {
    bande: bool,
    position: f64,
    tour: u32,
    avance: f64,
    allure: f64,
    pub living: f64,
    semis: (f64, f64),
}

/// Avancee du redessin, en temps simule : rien ne saute quand on change de mode.
#[derive(Clone, Default)]
pub struct HorlogeRedessin {
    living: f64,
    position: f64,
    tour: u32,
}

impl HorlogeRedessin {
    pub fn repartir(&mut self, mode: &str) {
        *self = HorlogeRedessin { living: (mode == "living") as u8 as f64, position: 0.0, tour: 0 };
    }

    pub fn avancer(&mut self, temps: f64, mode: &str, rythme: f64, kick: f64) -> Redessin {
        let (temps, avant) = (temps.max(0.0), self.living);
        self.living = if mode == "living" { (avant + temps / TEMPS_LIVING).min(1.0) } else { (avant - temps / TEMPS_LIVING).max(0.0) };
        let semis = if self.living > avant { (avant, self.living) } else { (0.0, 0.0) };
        if mode != "wave" {
            (self.position, self.tour) = (0.0, 0);
            return Redessin { living: self.living, semis, allure: 1.0, ..Default::default() };
        }
        let mut depart = self.position;
        if depart >= 1.0 {
            depart = 0.0;
            self.tour += 1;
        }
        let allure = rythme.max(0.0) * (1.0 + 1.5 * kick.max(0.0));
        self.position = (depart + temps / TEMPS_BANDE * allure).min(1.0);
        if self.position > 1.0 - 1e-9 {
            self.position = 1.0;
        }
        Redessin { bande: true, position: self.position, tour: self.tour, avance: self.position - depart, allure, living: self.living, semis: (0.0, 0.0) }
    }
}

impl Redessin {
    fn actif(&self) -> bool {
        self.bande || self.living > 0.0
    }

    fn seme(&self) -> bool {
        self.bande || self.semis.1 > self.semis.0
    }

    /// (position du front, longueur effacee, longueur semee) le long du sens de la bande.
    pub fn bande(&self, sym: Symetrie, aspect: f64, angle: f64) -> [f64; 3] {
        let (aspect, angle) = ((aspect * 1000.0).round_ties_even() / 1000.0, (angle * 10.0).round_ties_even() / 10.0);
        let (s, c) = angle.to_radians().sin_cos();
        let (mut bas, mut haut) = (f64::MAX, f64::MIN);
        for i in 0..33 {
            for j in 0..19 {
                let (x, y) = sym.replier(i as f64 / 32.0, j as f64 / 18.0, aspect);
                let d = (x - 0.5) * aspect * c + (y - 0.5) * s;
                (bas, haut) = (bas.min(d), haut.max(d));
            }
        }
        let (bas, haut) = (bas - 0.02, haut + 0.02);
        let (largeur, seme, bord, (ondulation, _)) = BANDE;
        let autour = 2.0 * (ondulation + bord);
        let chemin = haut - bas + autour + largeur + seme;
        let allonge = 1.1 * self.avance * chemin / (1.0 - 1.1 * self.avance).max(0.1);
        [bas - 0.5 * autour + self.position * (chemin + allonge), largeur + allonge, seme * self.allure.max(0.5) + allonge]
    }
}

fn hache(x: f64, y: f64) -> f64 {
    let p = [x, y, x].map(|v| (v * 0.1031).rem_euclid(1.0));
    let d = p[0] * (p[1] + 33.33) + p[1] * (p[2] + 33.33) + p[2] * (p[0] + 33.33);
    ((p[0] + d + p[1] + d) * (p[2] + d)).rem_euclid(1.0)
}

/// Foyers de la densite « aimant » : positions fixees par leur rang, qui derivent avec `t`.
fn foyers(nombre: f64, t: f64) -> Vec<f64> {
    let n = (nombre.round_ties_even() as i64).clamp(1, 4);
    let signe = |v: f64| if v > 0.5 { 1.0 } else { -1.0 };
    (1..=4)
        .flat_map(|i| {
            if i > n {
                return [-10.0, -10.0];
            }
            let k = i as f64;
            let vx = (0.4 + 0.6 * hache(k, 5.3)) * signe(hache(k, 2.9));
            let vy = (0.4 + 0.6 * hache(k, 1.9)) * signe(hache(k, 8.3));
            [(hache(k, 3.7) + t * vx).rem_euclid(1.0), (hache(k, 9.1) + t * vy * 0.7).rem_euclid(1.0)]
        })
        .collect()
}

fn mailles(nombre: f64) -> [f64; 2] {
    let c = nombre.clamp(1.0, 8.0);
    [c.round_ties_even().max(2.0), (c * 2.0 / 3.0).round_ties_even().max(2.0)]
}

/// Ce que la carte graphique doit faire pour une image.
pub struct Etape {
    pub pas: u32,
    /// Carte des zones a dessiner, si un reglage en demande une.
    pub zones: Option<Uniforms>,
    pub simulation: Uniforms,
    pub living: f64,
    /// Germes des kicks a poser pendant cette image, quatre par pas.
    pub germes: Vec<[f64; 3]>,
}

/// Les temps de derive et le redessin, integres image par image.
#[derive(Clone, Default)]
pub struct Marche {
    zones: f64,
    masque: f64,
    densite: f64,
    redessin: HorlogeRedessin,
    actif: bool,
    signature: (u32, u32),
    voulue: Option<((u32, u32), f64)>,
    kicks: u32,
    attente: Vec<[f64; 3]>,
    alea: u64,
}

impl Marche {
    /// Le fond n'est plus affiche : il repartira des germes.
    pub fn arreter(&mut self) {
        self.actif = false;
    }

    /// Faut-il repartir des germes a cette image ? Oui a l'activation, et quand la symetrie a change depuis un moment (un curseur en mouvement ne relance pas a chaque cran).
    pub fn doit_repartir(&mut self, p: &Valeurs, t: f64, son: &Niveaux) -> bool {
        let signature = symetrie(p).signature();
        let repart = if !self.actif {
            true
        } else if signature == self.signature {
            self.voulue = None;
            false
        } else {
            match self.voulue {
                Some((s, depuis)) if s == signature => t - depuis >= DELAI_SYMETRIE,
                _ => {
                    self.voulue = Some((signature, t));
                    false
                }
            }
        };
        if repart {
            self.redessin.repartir(p.texte("bg_rd_redraw"));
            (self.actif, self.signature, self.voulue) = (true, signature, None);
            (self.kicks, self.attente) = (son.nombre, Vec::new());
        }
        repart
    }

    /// Avance de `dt` secondes. `taille` : grille simulee ; `demi` : etat en 16 bits.
    pub fn avancer(&mut self, dt: f64, p: &Valeurs, son: &Niveaux, taille: (u32, u32), plan: Plan, demi: bool) -> Etape {
        let react = p.nombre("bg_react").max(0.0);
        let basses = react * son.basses;
        self.semer_kicks(p, son, react, taille.0 as f64 / taille.1 as f64);
        let (pas, duree) = pas_par_image(dt, p.nombre("bg_rd_speed"), basses, taille, plan, demi);
        if pas == 0 {
            return Etape { pas, zones: None, simulation: Uniforms::new(), living: self.redessin.living, germes: Vec::new() };
        }
        self.zones += dt * 0.08 * p.nombre("bg_rd_drift");
        self.masque += dt * 0.05 * p.nombre("bg_rd_mask_drift");
        self.densite += dt * 0.03 * p.nombre("bg_rd_dens_drift");
        let redessin = self.redessin.avancer(pas as f64 * duree, p.texte("bg_rd_redraw"), p.nombre("bg_rd_redraw_rate"), react * son.kick);
        let sym = symetrie(p);
        let densite = p.texte("bg_rd_dens") != "none" && p.nombre("bg_rd_dens_amount") > 0.0;
        let zonee = p.nombre("bg_rd_mix") > 0.0 || p.nombre("bg_rd_void") > 0.0 || p.texte("bg_rd_mask") != "none" || densite || redessin.actif();
        let forme = (p.nombre("bg_rd_shape") + 0.4 * basses).clamp(0.0, 1.0);
        let mut u = simulation(taille, plan, demi, forme, duree);
        for (nom, v) in [
            ("u_zoned", zonee as u8 as f64),
            ("u_ds_on", densite as u8 as f64),
            ("u_sow_on", redessin.seme() as u8 as f64),
            ("u_sym", sym.numero as f64),
            ("u_free", p.nombre("bg_rd_free")),
            ("u_bud", p.allume("bg_rd_bud") as u8 as f64),
        ] {
            u.insert(nom, vec![v as f32]);
        }
        let germes = self.attente.drain(..self.attente.len().min(4 * pas as usize)).collect();
        Etape { pas, zones: zonee.then(|| self.carte(p, sym, taille, forme, densite, &redessin)), simulation: u, living: redessin.living, germes }
    }

    /// Chaque kick seme quelques germes, repetes selon la symetrie.
    fn semer_kicks(&mut self, p: &Valeurs, son: &Niveaux, react: f64, aspect: f64) {
        let nouveaux = son.nombre.wrapping_sub(self.kicks).min(8);
        self.kicks = son.nombre;
        if react <= 0.0 {
            return;
        }
        let (sym, living) = (symetrie(p), p.texte("bg_rd_redraw") == "living");
        let par_kick = if p.allume("bg_rd_bud") { 4 } else { 3 } + if living { (9.0 * react.min(2.0)).round_ties_even() as usize } else { 0 };
        let libre = if sym.numero == 0 { 0.0 } else { p.nombre("bg_rd_free").clamp(0.0, 1.0) };
        for _ in 0..nouveaux {
            if hasard(&mut self.alea) >= p.nombre("bg_rd_spawn") {
                continue;
            }
            for _ in 0..par_kick {
                let (x, y) = (hasard(&mut self.alea), hasard(&mut self.alea));
                for place in sym.orbite(x, y, aspect) {
                    let e = [0; 3].map(|_| hasard(&mut self.alea) * 2.0 - 1.0);
                    self.attente.push(copie(place, e, libre, aspect));
                }
            }
        }
        // les plus anciens sont oublies : jamais de file qui s'allonge
        let garde = if sym.numero == 0 && !living { 4 } else { 32 };
        self.attente.drain(..self.attente.len().saturating_sub(garde));
    }

    /// Les valeurs de `rd_zone.frag`.
    fn carte(&self, p: &Valeurs, sym: Symetrie, taille: (u32, u32), forme: f64, densite: bool, r: &Redessin) -> Uniforms {
        let mut u = Uniforms::new();
        let mut v = |nom: &'static str, v: &[f64]| {
            u.insert(nom, v.iter().map(|x| *x as f32).collect());
        };
        let aspect = taille.0 as f64 / taille.1 as f64;
        let vide = p.nombre("bg_rd_void").clamp(0.0, 1.0);
        v("u_mix", &[p.nombre("bg_rd_mix")]);
        v("u_base", &[forme]);
        v("u_zone_t", &[self.zones]);
        v("u_fk3", &[TACHES, LIGNES, PLAGES].concat());
        v("u_zone_cells", &[5.0, 3.0]);
        v("u_sym", &[sym.numero as f64]);
        v("u_branches", &[sym.branches as f64]);
        v("u_free", &[p.nombre("bg_rd_free")]);
        v("u_aspect", &[aspect]);
        v("u_free_zone", &[0.35]);
        // zones vides et denses
        v("u_void", &[vide]);
        v("u_void_fk", &[0.037, 0.071]);
        v("u_void_cells", &[3.0, 2.0]);
        v("u_void_thr", &[0.92 + (0.6 - 0.92) * vide]);
        v("u_void_edge", &[0.1]);
        v("u_dense_thr", &[0.5]);
        v("u_dense_pull", &[0.9 * vide]);
        v("u_void_t", &[self.zones * 0.7]);
        // masque
        let genre = p.texte("bg_rd_mask");
        let (nombre, part, doux) = (p.nombre("bg_rd_mask_count").clamp(1.0, 8.0), p.nombre("bg_rd_mask_size").clamp(0.0, 1.0), p.nombre("bg_rd_mask_soft").clamp(0.0, 1.0));
        let (s, c) = p.nombre("bg_rd_mask_angle").to_radians().sin_cos();
        v("u_mask", &[["none", "circles", "bands", "gradient", "noise"].iter().position(|x| *x == genre).unwrap_or(0) as f64]);
        v("u_mask_count", &[nombre]);
        v("u_mask_size", &[part]);
        v("u_mask_rot", &[c, s]);
        v("u_mask_edge", &[0.01 + if genre == "noise" { 0.15 } else { 0.4 } * doux]);
        v("u_mask_r", &[(part / PI).sqrt().min(0.5)]);
        v("u_mask_thr", &[0.6 + (part - 0.5) * 0.5]);
        v("u_mask_cells", &mailles(nombre));
        v("u_mask_invert", &[p.allume("bg_rd_mask_invert") as u8 as f64]);
        v("u_mask_t", &[self.masque]);
        v("u_mask_salt", &[SEL]);
        // densite variable ; coupee, elle garde les valeurs par defaut de l'application
        let (portee, foyer, quantite, temps) =
            if densite { (p.nombre("bg_rd_dens_reach"), p.nombre("bg_rd_dens_count"), p.nombre("bg_rd_dens_amount"), self.densite) } else { (0.4, 1.0, 0.7, 0.0) };
        let portee = portee.clamp(0.1, 1.0);
        v("u_dens", &[if densite { if p.texte("bg_rd_dens") == "magnet" { 1.0 } else { 2.0 } } else { 0.0 }]);
        v("u_dens_amount", &[0.75 * quantite.clamp(0.0, 1.0)]);
        v("u_dens_r", &[0.15 + 0.7 * portee]);
        v("u_dens_n", &[foyer.round_ties_even().clamp(1.0, 4.0)]);
        v("u_dens_pts", &foyers(foyer, temps));
        v("u_dens_cells", &mailles(8.0 - 6.0 * portee));
        v("u_dens_t", &[temps]);
        v("u_dens_salt", &[SEL]);
        // redessin
        let angle = p.nombre("bg_rd_redraw_angle");
        let (s, c) = angle.to_radians().sin_cos();
        let [front, efface, seme] = if r.bande { r.bande(sym, aspect, angle) } else { [0.0; 3] };
        let tour = (r.tour % 64) as f64;
        v("u_wave", &[r.bande as u8 as f64]);
        v("u_wave_dir", &[c, s]);
        v("u_wave_front", &[front]);
        v("u_wave_len", &[efface, seme]);
        v("u_wave_edge", &[BANDE.2]);
        v("u_wave_wobble", &[BANDE.3.0, BANDE.3.1, 1.7 * tour]);
        v("u_wave_fk", &[0.037, 0.100]);
        v("u_living", &[r.living]);
        v("u_living_fk", &LIVING.concat());
        v("u_sow", &[r.semis.0, r.semis.1]);
        v("u_sow_grid", &[grille(p.nombre("bg_rd_scale")).1 as f64 / 17.0]);
        v("u_sow_radius", &[3.0 / 17.0]);
        v("u_sow_share", &[0.6]);
        v("u_sow_salt", &[tour]);
        v("u_sow_jitter", &[DECALAGE_LIBRE]);
        u
    }
}

/// Les valeurs de `rd_step.frag` sans zones, ni symetrie, ni germes.
pub fn simulation(taille: (u32, u32), plan: Plan, demi: bool, forme: f64, duree: f64) -> Uniforms {
    let mut u = Uniforms::new();
    let fk = forme_fk(forme);
    let (l, h) = (taille.0 as f64, taille.1 as f64);
    for (nom, v) in [("u_texel", [1.0 / l, 1.0 / h]), ("u_grid", [l, h]), ("u_fk", fk)] {
        u.insert(nom, v.iter().map(|x| *x as f32).collect());
    }
    for (nom, v) in [
        ("u_zoned", 0.0),
        ("u_ds_on", 0.0),
        ("u_sow_on", 0.0),
        ("u_sym", 0.0),
        ("u_free", 0.0),
        ("u_bud", 0.0),
        ("u_nseeds", 0.0),
        ("u_free_noise", if demi { 0.0 } else { 1e-3 }),
        ("u_bud_level", 0.1),
        ("u_w", demi as u8 as f64),
        ("u_dt", duree),
        ("u_diff", plan.diffusion(forme)),
        ("u_cell", 1.0 / plan.reduction),
    ] {
        u.insert(nom, vec![v as f32]);
    }
    u
}

pub fn actif(p: &Valeurs) -> bool {
    p.texte("bg_mode") == "pattern" && p.texte("bg_palette") == "labyrinthe"
}

pub fn symetrie(p: &Valeurs) -> Symetrie {
    Symetrie::nouvelle(p.texte("bg_rd_sym"), p.nombre("bg_rd_branches"))
}

/// Etat en 16 bits sans symetrie ; en 32 bits avec, sinon le bruit de la Liberte se perd.
pub fn demi_precision(p: &Valeurs) -> bool {
    symetrie(p).numero == 0
}

/// Part de l'ecart que l'affichage rattrape en `dt` secondes ; `douceur` 0 = aucun retard.
pub fn rattrapage(dt: f64, douceur: f64) -> f64 {
    if douceur <= 0.0 {
        1.0
    } else if dt <= 0.0 {
        0.0
    } else {
        1.0 - (-dt / (0.25 * douceur.min(1.0))).exp()
    }
}

/// Etat initial (U ou W, V) : des disques pleins aux germes ; premiere ligne en bas, comme une texture.
pub fn etat_initial((l, h): (u32, u32), germes: &[[f64; 3]], reduction: f64, demi: bool) -> Vec<f32> {
    let mut etat = vec![0f32; (l * h * 2) as usize];
    if !demi {
        etat.iter_mut().step_by(2).for_each(|u| *u = 1.0);
    }
    let ecart = |i: u32, n: u32, s: f64| {
        let d = ((i as f32 + 0.5) - (s * n as f64) as f32).abs();
        d.min(n as f32 - d)
    };
    for [x, y, rayon] in germes {
        let r2 = ((rayon / reduction) * (rayon / reduction)) as f32;
        for ligne in 0..h {
            let dy = ecart(ligne, h, *y);
            for colonne in 0..l {
                let dx = ecart(colonne, l, *x);
                if dx * dx + dy * dy <= r2 {
                    etat[(((h - 1 - ligne) * l + colonne) * 2 + 1) as usize] = 1.0;
                }
            }
        }
    }
    etat
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::reglages::{Table, lire_json, nombres};

    fn proches(a: &[f64], b: &[f64]) -> bool {
        a.len() == b.len() && a.iter().zip(b).all(|(x, y)| (x - y).abs() <= 1e-6)
    }

    #[test]
    fn memes_calculs_que_python() {
        let export = crate::dossier_export();
        let c = &lire_json(&export.join("calculs.json")).unwrap()["coral"];
        let table = Table::lire(&export.join("reglages.json")).unwrap();
        let plan = |v: &Value| if v.as_bool().unwrap() { PLAN_DENSITE } else { PLAN };
        let mut compares = 0;
        let mut comparer = |quoi: &str, cas: &Value, obtenu: Vec<f64>| {
            assert!(proches(&obtenu, &nombres(&cas["attendu"])), "{quoi} {cas} : {obtenu:?}");
            compares += 1;
        };
        for cas in c["grilles"].as_array().unwrap() {
            let e = cas["echelle"].as_f64().unwrap();
            let ((a, b), (l, h)) = (grille(e), plan(&cas["densite"]).grille(e));
            comparer("grille", cas, [a, b, l, h].map(f64::from).to_vec());
        }
        for cas in c["pas"].as_array().unwrap() {
            let e = nombres(&cas["entrees"]);
            let (n, duree) = pas_par_image(e[0], e[1], e[2], (e[3] as u32, e[4] as u32), plan(&cas["densite"]), cas["demi"].as_bool().unwrap());
            comparer("pas", cas, vec![n as f64, duree]);
        }
        for cas in c["formes"].as_array().unwrap() {
            let f = cas["forme"].as_f64().unwrap();
            let fk = forme_fk(f);
            comparer("forme", cas, vec![fk[0], fk[1], PLAN.diffusion(f), PLAN_DENSITE.diffusion(f)]);
        }
        for cas in c["germes"].as_array().unwrap() {
            let sym = Symetrie::nouvelle(cas["sym"].as_str().unwrap(), cas["branches"].as_f64().unwrap());
            comparer("germes", cas, table.germes.initiaux(sym, cas["libre"].as_f64().unwrap(), 16.0 / 9.0).concat());
        }
        for cas in c["redessins"].as_array().unwrap() {
            let sym = Symetrie::nouvelle(cas["sym"].as_str().unwrap(), 5.0);
            let mut h = HorlogeRedessin::default();
            h.repartir(cas["depart"].as_str().unwrap());
            let mut obtenu = Vec::new();
            for pas in cas["pas"].as_array().unwrap() {
                let r = h.avancer(pas[0].as_f64().unwrap(), pas[1].as_str().unwrap(), pas[2].as_f64().unwrap(), pas[3].as_f64().unwrap());
                obtenu.extend([r.position, r.tour as f64, r.living, r.semis.0, r.semis.1]);
                obtenu.extend(if r.bande { r.bande(sym, 16.0 / 9.0, cas["angle"].as_f64().unwrap()) } else { [0.0; 3] });
            }
            comparer("redessin", cas, obtenu);
        }
        for cas in c["rattrapages"].as_array().unwrap() {
            let e = nombres(&cas["entrees"]);
            comparer("rattrapage", cas, vec![rattrapage(e[0], e[1])]);
        }
        assert!(compares > 100, "{compares} cas seulement");
    }
}
