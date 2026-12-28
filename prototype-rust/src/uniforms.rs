//! Les valeurs envoyees aux shaders, comme `Renderer.draw` (engine/render.py) les calcule, pour ce que le prototype reprend : fonds Classic, Duo, damier fixe et
//! Noise field, logo image ou texte, quatre effets de base au repos. Le son (`son.rs`) arrive par `Horloge::son` ; chaque ligne de routage
//! garde sa source par defaut.

use std::collections::BTreeMap;

use crate::reglages::{Table, Valeurs};
use crate::son::Niveaux;

pub type Uniforms = BTreeMap<&'static str, Vec<f32>>;

/// Temps depuis le 1er temps de la mesure, quand on n'entend rien (comme l'application).
const SANS_MESURE: f64 = 1000.0;

/// Onde interieure de Noise field (`core.stotex.wave_params`) : amplitude, frequence, vitesse, demi-epaisseur.
fn onde(son: &Niveaux, reaction: f64) -> [f64; 4] {
    let r = reaction.clamp(0.0, 1.0);
    let part = |v: f64| v.clamp(0.0, 1.5) / 1.5;
    [24.0 * r * part(son.basses), 0.03 + 0.07 * part(son.aigus), 0.4 + 3.0 * r * part(son.mediums), 2.0 + 2.5 * r * part(son.kick)]
}

/// Declencheur du glitch (`core.audio_layers.GlitchTrigger`) : il part a chaque attaque, ses bandes sont retirees a ce moment.
#[derive(Default)]
struct Glitch {
    depuis: Option<f64>,
    creux: f64,
    repere: f64,
    monte: bool,
    tirage: u32,
    force: f64,
}

impl Glitch {
    fn avancer(&mut self, dt: f64, son: &Niveaux) {
        let mut attaque = son.depuis < self.depuis.unwrap_or(SANS_MESURE) - 1e-4 && son.kick > 0.06;
        self.depuis = Some(son.depuis);
        self.creux = son.aigus.min(self.creux + (son.aigus - self.creux) * (1.0 - (-dt / 0.15).exp()));
        let elan = son.aigus - self.creux;
        if self.monte {
            self.repere = self.repere.max(elan);
            if elan < self.repere - 0.06 {
                (self.monte, self.repere) = (false, elan);
            }
        } else {
            self.repere = self.repere.min(elan);
            if elan > self.repere + 0.12 {
                (attaque, self.monte, self.repere) = (true, true, elan);
            }
        }
        self.tirage = (self.tirage + attaque as u32) % 997;
        self.force = ((son.kick.max(0.8 * elan) - 0.06) / 0.94).max(0.0);
    }
}

/// Ce que l'on sait du logo une fois sa texture chargee.
#[derive(Clone, Copy, Debug)]
pub struct Logo {
    pub largeur: u32,
    pub hauteur: u32,
    pub est_texte: bool,
}

/// Phases d'animation integrees image par image : changer une vitesse ne fait pas sauter le motif.
#[derive(Default)]
pub struct Horloge {
    dernier: Option<f64>,
    /// Duree de la derniere image (0 a la premiere, 0,1 s au plus).
    pub dt: f64,
    defilement: f64,
    bascule: f64,
    reelle: f64,
    onde: f64,
    halo: f64,
    halo_onde: f64,
    /// Ce qu'on entend et la force du strobe, poses avant chaque image.
    pub son: Niveaux,
    pub strobe: f64,
    scintille: f64,
    glitch: Glitch,
    /// Kicks deja comptes, et instant du dernier 1er temps de mesure (un kick sur quatre).
    kicks: Option<u32>,
    mesure: u32,
    premier_temps: Option<f64>,
    /// Tremblement du logo, tire a chaque image.
    tremble: [f64; 2],
    alea: u64,
    /// Ouverture de l'ecart des couches de Coral sur les kicks.
    pub ecart: f64,
}

/// Nombre au hasard entre 0 et 1 (splitmix64).
pub fn hasard(etat: &mut u64) -> f64 {
    *etat = etat.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = *etat;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    (z ^ (z >> 31)) as f64 / u64::MAX as f64
}

impl Horloge {
    pub fn avancer(&mut self, t: f64, p: &Valeurs) {
        let dt = self.dernier.map_or(0.0, |avant| (t - avant).clamp(0.0, 0.1));
        (self.dernier, self.dt) = (Some(t), dt);
        let (son, react) = (self.son, p.nombre("bg_react"));
        let nouveaux = son.nombre.wrapping_sub(self.kicks.unwrap_or(son.nombre.saturating_sub(1)));
        self.kicks = Some(son.nombre);
        for _ in 0..nouveaux.min(8) {
            if self.mesure.is_multiple_of(4) {
                self.premier_temps = Some(t);
            }
            self.mesure = self.mesure.wrapping_add(1);
        }
        self.glitch.avancer(dt, &son);
        self.tremble = [0, 1].map(|_| hasard(&mut self.alea) * 2.0 - 1.0);
        self.scintille += dt * react * son.aigus * 6.0;
        if crate::coral::actif(p) && dt > 0.0 {
            let x = ((son.kick - 0.25) / 0.75).clamp(0.0, 1.0);
            let but = x * x * (3.0 - 2.0 * x);
            self.ecart = if but > self.ecart { self.ecart + (but - self.ecart) * (1.0 - (-dt / 0.05).exp()) } else { but.max(self.ecart * (-dt / 0.12).exp()) };
        }
        self.defilement += dt * p.nombre("bg_speed") * (1.0 + react * son.basses * 1.5);
        self.bascule += dt * p.nombre("bg_flip");
        self.reelle += dt;
        self.halo += dt * p.nombre("holo_speed") * (1.0 + p.nombre("holo_react") * son.basses * 3.0);
        self.halo_onde += dt * p.nombre("holo_wobble_speed").max(0.0);
        if noise_field(p) && p.texte("bg_sto_tex") == "wave" {
            self.onde = (self.onde + dt * onde(&son, react)[2]) % 6283.185307;
        }
    }
}

pub fn noise_field(p: &Valeurs) -> bool {
    p.texte("bg_mode") == "pattern" && p.texte("bg_palette") == "stochastique"
}

/// Le fond est-il de ceux que le prototype dessine ? Sinon : noir.
fn fond_repris(p: &Valeurs) -> bool {
    p.texte("bg_mode") == "pattern"
}

pub fn couleur(texte: &str, repli: &str) -> [f64; 3] {
    for candidat in [texte, repli] {
        let c = candidat.trim().trim_start_matches('#');
        if c.len() == 6 && c.bytes().all(|b| b.is_ascii_hexdigit()) {
            let canal = |i: usize| u8::from_str_radix(&c[i..i + 2], 16).unwrap_or(0) as f64 / 255.0;
            return [canal(0), canal(2), canal(4)];
        }
    }
    [0.37, 0.83, 0.78]
}

/// (cx, cy, demi-largeur, demi-hauteur) du logo, origine haut gauche : `logo_layout`. `pulsation` (0,12 = +12 %) ne le fait jamais sortir du cadre.
pub fn placer_logo(largeur: f64, hauteur: f64, aspect: f64, echelle: f64, centre: (f64, f64), pulsation: f64, est_texte: bool) -> [f64; 4] {
    let (mut l, mut h);
    if est_texte {
        h = (echelle * hauteur).min(0.95 * hauteur).max(2.0);
        l = h * aspect;
    } else {
        let cote = (echelle * hauteur).min(0.95 * largeur.min(hauteur)).max(2.0);
        (l, h) = if aspect >= 1.0 { (cote, cote / aspect) } else { (cote * aspect, cote) };
    }
    if l > 0.95 * largeur {
        (l, h) = (0.95 * largeur, 0.95 * largeur / aspect);
    }
    let (dl, dh) = (l / largeur / 2.0, h / hauteur / 2.0);
    let (cx, cy) = (centre.0.max(dl).min(1.0 - dl), centre.1.max(dh).min(1.0 - dh));
    let limite = (cx / dl).min((1.0 - cx) / dl).min(cy / dh).min((1.0 - cy) / dh).max(1.0);
    let s = if pulsation > 0.0 { (1.0 + pulsation).min(limite) } else { 1.0 };
    let (dl, dh) = (dl * s, dh * s);
    [cx.max(dl).min(1.0 - dl), cy.max(dh).min(1.0 - dh), dl, dh]
}

/// Intensites des quatre deformations : (fond, logo). Lie, le logo reprend celles du fond.
fn effets(p: &Valeurs) -> (Vec<f64>, Vec<f64>) {
    let force = |on: &str, int: &str| -> Vec<f64> { p.liste(on).iter().zip(p.liste(int)).take(4).map(|(a, b)| a * b * p.nombre("master")).collect() };
    let fond = force("fx_on", "fx_int");
    let logo = if p.allume("fx_link") { fond.clone() } else { force("fxl_on", "fxl_int") };
    (fond, logo)
}

/// Force de l'effet « logo » (le 5e) : elle dose sa pulsation, son tremblement et son contour.
fn force_logo(p: &Valeurs) -> f64 {
    let au = |cle: &str| p.liste(cle).get(4).copied().unwrap_or(0.0);
    au("fx_on") * au("fx_int") * p.nombre("master")
}

fn rectangle(p: &Valeurs, hl: &Horloge, logo: Option<Logo>, (l, h): (u32, u32)) -> [f64; 4] {
    let force = force_logo(p);
    let ecart = p.nombre("logo_jitter") * hl.son.aigus * force;
    let aspect = logo.map_or(1.0, |x| x.largeur as f64 / x.hauteur as f64);
    let est_texte = logo.is_some_and(|x| x.est_texte);
    placer_logo(
        l as f64,
        h as f64,
        aspect,
        p.nombre(if est_texte { "text_scale" } else { "logo_scale" }),
        (p.nombre("logo_x") + hl.tremble[0] * ecart, p.nombre("logo_y") + hl.tremble[1] * ecart),
        p.nombre("logo_pulse") * hl.son.kick * force,
        est_texte,
    )
}

/// Le halo est-il dessine ? Oval (l'ancien halo) n'est pas repris.
pub fn halo_allume(p: &Valeurs, logo: Option<Logo>) -> bool {
    p.allume("holo_on") && logo.is_some() && p.texte("holo_type") != "oval"
}

/// Portee du halo en hauteurs d'ecran (`core.holo.halo_range`) pour un logo de cette taille.
pub fn portee_halo(portee: f64, largeur: f64, hauteur: f64) -> f64 {
    let (l, h) = (largeur.max(0.0), hauteur.max(0.0));
    let aire = l.min(3.0 * h) * h.min(3.0 * l);
    (portee.max(0.0) * 0.9 * aire.sqrt()).clamp(0.10, 0.60)
}

/// Pas, en texels, des passes du calcul de distance (`core.holo.jfa_steps`) : puissances de deux decroissantes, puis une correction a 1.
pub fn pas_halo((l, h): (u32, u32)) -> Vec<u32> {
    let m = l.max(h).max(1);
    if m <= 1 {
        return vec![1];
    }
    let mut pas: Vec<u32> = std::iter::successors(Some(m.next_power_of_two() / 2), |k| (*k > 1).then_some(k / 2)).collect();
    pas.push(1);
    pas
}

/// Taille du logo en hauteurs d'ecran.
fn taille_logo(rect: &[f64; 4], taille: (u32, u32)) -> (f64, f64) {
    (2.0 * rect[2] * taille.0 as f64 / taille.1.max(1) as f64, 2.0 * rect[3])
}

/// Les valeurs des deux passes du halo : (`holo_jfa.frag`, `holo.frag`). `champ` = taille du champ de distance ; `u_init` et `u_step` sont poses par le rendu.
pub fn halo(p: &Valeurs, hl: &Horloge, logo: Option<Logo>, taille: (u32, u32), champ: (u32, u32)) -> (Uniforms, Uniforms) {
    let rect = rectangle(p, hl, logo, taille);
    let (l, h) = taille_logo(&rect, taille);
    let mut g = Sortie(Uniforms::new());
    g.v("u_texel", &[1.0 / champ.0 as f64, 1.0 / champ.1 as f64]);
    g.n("u_aspect", taille.0 as f64 / taille.1.max(1) as f64);
    g.n("u_seed_alpha", 0.03);
    let mut u = Sortie(Uniforms::new());
    u.v("u_res", &[taille.0 as f64, taille.1 as f64]);
    u.v("u_holo_shape", &[portee_halo(p.nombre("holo_reach"), l, h), 0.9 * l.min(h) / 2.0, 1.0, 0.0]);
    u.n("u_holo_lod0", (taille.1.max(1) as f64 / 720.0).log2());
    u.v("u_ola", &[0.0, 0.0, 1.0, 0.1]);
    u.v("u_holo_wobble", &[p.nombre("holo_wobble").clamp(0.0, 3.0), hl.halo_onde]);
    u.v("u_holo_center", &[rect[0], 1.0 - rect[1]]);
    (g.0, u.0)
}

struct Sortie(Uniforms);

impl Sortie {
    fn n(&mut self, nom: &'static str, v: f64) {
        self.0.insert(nom, vec![v as f32]);
    }
    fn v(&mut self, nom: &'static str, v: &[f64]) {
        self.0.insert(nom, v.iter().map(|x| *x as f32).collect());
    }
}

/// Les valeurs de `scene.frag` (fond et logo). `u_pass` est pose par le rendu.
pub fn scene(p: &Valeurs, hl: &Horloge, logo: Option<Logo>, taille: (u32, u32)) -> Uniforms {
    let mut u = Sortie(Uniforms::new());
    let couleur_de = |cle: &str, repli: &str| couleur(p.texte(cle), repli);
    let (son, react, overlay) = (hl.son, p.nombre("bg_react").max(0.0), p.nombre("overlay_master"));
    let kicks = if react > 0.0 { son.nombre as f64 } else { 0.0 };
    let texte = logo.filter(|l| l.est_texte);

    u.v("u_res", &[taille.0 as f64, taille.1 as f64]);
    u.n("u_bg_px", 1.0);
    u.v("u_video_crop", &[0.0, 0.0, 1.0, 1.0]);
    // logo
    u.v("u_logo_rect", &rectangle(p, hl, logo, taille));
    u.n("u_logo_on", logo.is_some() as u8 as f64);
    u.n("u_logo_straight", 0.0);
    u.n("u_logo_opacity", p.nombre("logo_opacity").clamp(0.0, 1.0) * overlay);
    u.n("u_glow", (p.nombre("logo_glow") * force_logo(p)).min(3.0) * overlay);
    u.n("u_bass", son.basses);
    u.n("u_beat", son.kick);
    u.n("u_glow_radius", p.nombre("logo_glow_radius"));
    u.v("u_glow_color", &couleur_de("logo_glow_color", "#5fd4c8"));
    let (tl, th) = logo.map_or((1.0, 1.0), |l| (l.largeur as f64, l.hauteur as f64));
    u.v("u_text_border", &[if texte.is_some() { p.nombre("text_border").clamp(0.0, 8.0) } else { 0.0 }, tl, th]);
    u.v("u_ola", &[0.0, 0.0, 1.0, 0.1]);
    // fond genere
    u.n("u_bg_mode", fond_repris(p) as u8 as f64);
    u.n(
        "u_bg_palette",
        match (p.texte("bg_palette"), p.texte("bg_checker_style")) {
            ("damier", "duo") => 1.0,
            ("damier", "fixed") => 2.0,
            ("stochastique", _) => 3.0,
            ("labyrinthe", _) => 4.0,
            _ => 0.0,
        },
    );
    u.n("u_bg_frame", (hl.reelle * 30.0).trunc());
    u.v("u_bg_c1", &couleur_de("bg_color1", "#3a1cff"));
    u.v("u_bg_c2", &couleur_de("bg_color2", "#14f0d8"));
    u.v("u_bg_phase", &[hl.defilement, hl.bascule + kicks]);
    u.n("u_bg_tile", p.nombre("bg_tile"));
    u.n("u_bg_checker", p.nombre("bg_checker"));
    u.n("u_bg_react", p.nombre("bg_react").max(0.0));
    u.n("u_bg_hue", p.nombre("bg_hue"));
    u.n("u_bg_angle", p.nombre("bg_angle"));
    // Noise field
    u.v("u_sto", &[p.nombre("bg_sto_size"), p.nombre("bg_sto_regular"), p.nombre("bg_sto_vary"), p.nombre("bg_sto_density")]);
    let champ = match p.texte("bg_sto_field") {
        "waves" => 1.0,
        "gradient" => 2.0,
        _ => 0.0,
    };
    u.v("u_sto2", &[champ, p.nombre("bg_sto_invert"), p.nombre("bg_sto_rainbow"), hl.scintille]);
    u.n("u_sto_soft", p.nombre("bg_sto_soft"));
    u.v("u_sto_tiles", &[p.nombre("bg_sto_tile").round_ties_even().clamp(1.0, 8.0), p.allume("bg_sto_tile_stagger") as u8 as f64]);
    u.n(
        "u_sto_levels",
        match p.texte("bg_sto_levels") {
            "2" => 2.0,
            "3" => 3.0,
            _ => 0.0,
        },
    );
    let b = couleur_de("bg_sto_border_color", "#ffffff");
    u.v("u_sto_border", &[b[0], b[1], b[2], p.nombre("bg_sto_border")]);
    let ondule = noise_field(p) && p.texte("bg_sto_tex") == "wave";
    if ondule {
        let [amplitude, frequence, _, epaisseur] = onde(&son, react);
        u.v("u_sto_wave", &[amplitude, frequence, hl.onde, epaisseur]);
    }
    u.v("u_sto_tex", &[ondule as u8 as f64, p.nombre("bg_sto_tex_scale").clamp(0.3, 3.0), p.nombre("bg_sto_tex_contrast").clamp(0.0, 1.0), 0.0]);
    // Coral : ecart et seuils des trois couches, couleurs
    if crate::coral::actif(p) {
        let lignes = crate::coral::grille(p.nombre("bg_rd_scale")).1 as f64;
        u.v("u_rd", &[p.nombre("bg_rd_offset") * (1.0 + 1.5 * react * hl.ecart), 0.5 / lignes, p.nombre("bg_rd_layers") * 0.05, 0.0]);
        u.v("u_rd_crop", &[0.0, 0.0, 1.0, 1.0]);
        for (nom, cle, repli) in
            [("u_rd_c1", "bg_rd_color1", "#ff4a2a"), ("u_rd_c2", "bg_rd_color2", "#2f6bff"), ("u_rd_c3", "bg_rd_color3", "#19d6a5"), ("u_rd_ground", "bg_rd_ground", "#120d14")]
        {
            u.v(nom, &couleur_de(cle, repli));
        }
    }
    // reactions du fond ; ni caisse claire ni charley : le detecteur du prototype ne les distingue pas
    u.v("u_bg_hit", &[react * p.nombre("bg_zoom") * son.kick, 0.0, 0.0]);
    u.v("u_sto_au", &[react * son.basses, react * son.kick, kicks, 0.0]);
    // interrupteurs des effets non repris
    for nom in ["u_cell", "u_melt", "u_melt_fade", "u_use_pre"] {
        u.n(nom, 0.0);
    }
    u.v("u_fill_k", &[0.0; 4]);
    u.0
}

/// Les valeurs de `sto_field.frag`, ou `None` si le fond n'est pas Noise field.
pub fn champ(p: &Valeurs, hl: &Horloge, table: &Table, taille: (u32, u32)) -> Option<Uniforms> {
    noise_field(p).then(|| {
        let mut u = Sortie(Uniforms::new());
        u.v("u_res", &[taille.0 as f64, taille.1 as f64]);
        u.n("u_phase", hl.defilement);
        u.n("u_angle", p.nombre("bg_angle"));
        u.n("u_kick", if p.nombre("bg_react") > 0.0 { hl.son.nombre as f64 } else { 0.0 });
        u.n("u_field", table.champs_noise.get(p.texte("bg_sto_field")).and_then(|n| n.as_f64()).unwrap_or(0.0));
        u.0
    })
}

/// Les valeurs de `post.frag` (effets de chaque couche et composition).
pub fn post(p: &Valeurs, hl: &Horloge, table: &Table, logo: Option<Logo>, taille: (u32, u32), t: f64) -> Uniforms {
    let mut u = Sortie(Uniforms::new());
    let rect = rectangle(p, hl, logo, taille);
    let (son, overlay) = (hl.son, p.nombre("overlay_master"));
    let lie = p.allume("fx_link");
    let present = logo.is_some() as u8 as f64;
    let (fond, sur_logo) = effets(p);
    u.n("u_logo_on", present);
    u.n("u_layer_on", present);
    u.v("u_fx_bg", &fond);
    u.v("u_fx_logo", &sur_logo);
    u.v("u_fx_state", &p.liste("fx_on"));
    u.v("u_center_logo", &if lie { [0.5, 0.5] } else { [rect[0], 1.0 - rect[1]] });
    u.n("u_salt_logo", if lie { 0.0 } else { 13.0 });
    u.v("u_res", &[taille.0 as f64, taille.1 as f64]);
    u.n("u_time", t);
    u.n("u_ctime", hl.reelle);
    // un vecteur audio par effet (ondulation, onde de choc, glitch, aberration) : basses, aigus, kick, secondes depuis le kick
    let coup = if son.kick > 0.0 { (son.basses + 0.5 * son.kick).min(1.5) } else { son.basses }; // l'ondulation prend un coup a l'attaque
    let mesure = hl.premier_temps.map_or(SANS_MESURE, |debut| t - debut);
    let au = [
        [coup, son.aigus, son.kick, son.depuis],
        [son.basses, son.aigus, son.kick, mesure],
        [0.0, 0.0, hl.glitch.force, hl.glitch.tirage as f64],
        [son.basses, son.aigus, son.kick, son.depuis],
    ]
    .concat();
    u.v("u_au_bg", &au);
    u.v("u_au_logo", &au);
    for (nom, v) in [
        ("u_since_beat", son.depuis),
        ("u_bass", son.basses),
        ("u_mid", son.mediums),
        ("u_high", son.aigus),
        ("u_rms", son.rms),
        ("u_beat", son.kick),
        ("u_dark_beat", son.kick.clamp(0.0, 1.0)),
        ("u_strobe", hl.strobe),
    ] {
        u.n(nom, v);
    }
    // reglages de salle, a leur valeur neutre : une scene n'y touche pas
    for (nom, v) in [
        ("u_bg_level", p.nombre("bg_master")),
        ("u_camount", p.nombre("comp_amount")),
        ("u_ccx", p.nombre("comp_cx")),
        ("u_ccy", p.nombre("comp_cy")),
        ("u_ctile", p.nombre("comp_tile")),
        ("u_cseg", p.nombre("comp_seg")),
        ("u_cseg2", p.nombre("comp_seg")),
        ("u_cgx", 0.5),
        ("u_cgs", 1.0),
        ("u_strobe_dark", p.nombre("strobe_dark")),
        ("u_trans", -1.0),
        ("u_gpu_level", -1.0),
        ("u_gpu_ratio", 0.0),
    ] {
        u.n(nom, v);
    }
    for nom in [
        "u_flash",
        "u_foudre",
        "u_hue",
        "u_warmth",
        "u_dark",
        "u_csym",
        "u_csym2",
        "u_cmix",
        "u_clogo",
        "u_crot",
        "u_cpix",
        "u_cwarp",
        "u_trail",
        "u_trans_kind",
        "u_hud",
        "u_x_on",
    ] {
        u.n(nom, 0.0);
    }
    // halo
    let (genre, style) = (p.texte("holo_type"), p.texte("holo_style"));
    let (numero_style, saturation) = table.halo_styles.get(style).map_or((0.0, 0.0), |s| (s[0].as_f64().unwrap_or(0.0), s[1].as_f64().unwrap_or(0.0)));
    let (l, h) = taille_logo(&rect, taille);
    for (nom, v) in [
        ("u_holo", halo_allume(p, logo) as u8 as f64 * (1.0 + p.nombre("holo_react") * son.kick * 1.5) * overlay),
        ("u_holo_light", p.nombre("holo_intensity") * overlay),
        ("u_holo_type", table.halo_types.get(genre).and_then(|n| n.as_f64()).unwrap_or(0.0)),
        ("u_holo_a", p.nombre("holo_a")),
        ("u_holo_b", p.nombre("holo_b")),
        ("u_holo_style", if genre == "oval" { 0.0 } else { numero_style }),
        ("u_holo_levels", (p.nombre("holo_levels") + 0.5).floor().clamp(2.0, 8.0)),
        ("u_holo_edge", p.nombre("holo_edge")),
        ("u_holo_outline", p.nombre("holo_outline") * 0.35),
        ("u_holo_sat", saturation * p.nombre("holo_sat")),
        ("u_holo_spread", p.nombre("holo_spread")),
        ("u_holo_hue", p.nombre("holo_hue")),
        ("u_holo_fill", if genre == "oval" || numero_style == 0.0 { 0.0 } else { p.nombre("holo_fill") }),
        ("u_holo_reach", p.nombre("holo_reach").max(0.05)),
        ("u_holo_warp", p.nombre("holo_warp")),
        ("u_holo_dust", p.nombre("holo_dust")),
        ("u_holo_phase", hl.halo),
        ("u_holo_range", portee_halo(p.nombre("holo_reach"), l, h)),
    ] {
        u.n(nom, v);
    }
    u.v("u_holo_center", &[rect[0], 1.0 - rect[1]]);
    u.v("u_holo_box", &[l / 2.0, h / 2.0]);
    for nom in ["u_drop_uv", "u_drop_fx", "u_drop_light", "u_nz_bg", "u_nz_logo"] {
        u.v(nom, &[0.0; 4]);
    }
    u.0
}

/// Uniforms que le prototype n'envoie pas, et pourquoi l'image n'en depend pas. Un nom absent d'ici et different de l'application fait echouer la comparaison.
#[cfg(test)]
fn sans_effet(nom: &str) -> bool {
    let coupes = ["u_foudre_", "u_cell_", "u_melt_", "u_nz_"]; // reglages d'effets dont l'interrupteur est a zero (compare, lui)
    let unites = [
        "u_video",
        "u_logo",
        "u_text_rank",
        "u_fill",
        "u_sto_tile",
        "u_sto_ftex",
        "u_rd_tex",
        "u_scene",
        "u_prev",
        "u_trans_tex",
        "u_pass",
        "u_holo_tex",
        "u_state",
        "u_init",
        "u_step",
        "u_ola_x",
        "u_zone",
        "u_ds",
        "u_seeds",
        "u_nseeds",
    ]; // numeros de texture et passe
    unites.contains(&nom) || (coupes.iter().any(|c| nom.starts_with(c)) && !matches!(nom, "u_nz_bg" | "u_nz_logo" | "u_melt_fade"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::reglages::{lire_json, lire_scenes};

    #[test]
    fn logo_dans_le_cadre() {
        let r = placer_logo(1280.0, 720.0, 1.0, 0.5, (0.0, 1.0), 0.0, false);
        assert!((r[0] - r[2]).abs() < 1e-12 && (r[1] + r[3] - 1.0).abs() < 1e-12, "un logo pousse dans un coin y reste entier : {r:?}");
        let r = placer_logo(1280.0, 720.0, 40.0, 0.5, (0.5, 0.5), 0.0, true);
        assert!((r[2] - 0.475).abs() < 1e-12, "un texte tres long tient dans la largeur : {r:?}");
    }

    #[test]
    fn memes_calculs_que_python() {
        let c = lire_json(&crate::dossier_export().join("calculs.json")).unwrap();
        let nombres = |v: &serde_json::Value| -> Vec<f64> { v.as_array().unwrap().iter().map(|x| x.as_f64().unwrap()).collect() };
        for cas in c["places"].as_array().unwrap() {
            let e = nombres(&cas["entrees"]);
            let r = placer_logo(e[0], e[1], e[2], e[3], (e[4], e[5]), e[6], cas["texte"].as_bool().unwrap());
            assert!(r.iter().zip(nombres(&cas["attendu"])).all(|(a, b)| (a - b).abs() < 1e-9), "{cas} : {r:?}");
        }
        for cas in c["portees"].as_array().unwrap() {
            let e = nombres(&cas["entrees"]);
            assert!((portee_halo(e[0], e[1], e[2]) - cas["attendu"].as_f64().unwrap()).abs() < 1e-9, "{cas}");
        }
        for cas in c["pas"].as_array().unwrap() {
            let e = nombres(&cas["entrees"]);
            assert_eq!(pas_halo((e[0] as u32, e[1] as u32)).iter().map(|x| *x as f64).collect::<Vec<_>>(), nombres(&cas["attendu"]), "{cas}");
        }
    }

    #[test]
    fn couleurs() {
        assert_eq!(couleur("#ff0000", "#000000"), [1.0, 0.0, 0.0]);
        assert_eq!(couleur("rouge", "#0000ff"), [0.0, 0.0, 1.0]);
        assert_eq!(couleur("#\u{e9}\u{e9}\u{e9}", "#00ff00"), [0.0, 1.0, 0.0], "six octets mais pas six chiffres");
    }

    /// Chaque valeur envoyee aux shaders, sur chaque cas exporte, contre celle de l'application.
    #[test]
    fn memes_valeurs_que_l_application() {
        let export = crate::dossier_export();
        let table = Table::lire(&export.join("reglages.json")).unwrap();
        let ref_ = lire_json(&export.join("cas.json")).unwrap();
        let scenes = lire_scenes(&export.join("scenes.json"), &table).unwrap();
        let taille = (ref_["taille"][0].as_u64().unwrap() as u32, ref_["taille"][1].as_u64().unwrap() as u32);
        let (images, pas) = (ref_["images"].as_u64().unwrap(), ref_["pas"].as_f64().unwrap());
        let cas = ref_["cas"].as_array().unwrap();
        assert_eq!(cas.len(), scenes.len());
        let mut ecarts = Vec::new();
        for (c, s) in cas.iter().zip(&scenes) {
            assert!(s.remarques.is_empty(), "{} : {:?}", s.nom, s.remarques);
            let logo = crate::logo::charger(&s.valeurs, &[export.join("textes")]).unwrap().map(|l| l.info());
            let valeurs = crate::verifier::valeurs_du_cas(c, s, &table);
            let entendre = |i: u64| Niveaux::lire(&c["son"][i as usize]);
            let mut hl = Horloge::default();
            for i in 0..images {
                hl.son = entendre(i);
                hl.avancer(i as f64 * pas, &valeurs);
            }
            let t = (images - 1) as f64 * pas;
            let (graines, champ_halo) = if halo_allume(&valeurs, logo) { halo(&valeurs, &hl, logo, taille, (taille.0 / 4, taille.1 / 4)) } else { Default::default() };
            let mut etape = None;
            if crate::coral::actif(&valeurs) {
                let (plan, demi) = (crate::coral::Plan::de(&valeurs), crate::coral::demi_precision(&valeurs));
                let (mut marche, mut h) = (crate::coral::Marche::default(), Horloge::default());
                for i in 0..images {
                    h.son = entendre(i);
                    h.avancer(i as f64 * pas, &valeurs);
                    marche.doit_repartir(&valeurs, i as f64 * pas, &h.son);
                    etape = Some(marche.avancer(h.dt, &valeurs, &h.son, plan.grille(valeurs.nombre("bg_rd_scale")), plan, demi));
                }
            }
            let (zones, simulation) = etape.map_or(Default::default(), |e| (e.zones.unwrap_or_default(), e.simulation));
            for (programme, calcule) in [
                ("zones", zones),
                ("simulation", simulation),
                ("graines", graines),
                ("halo", champ_halo),
                ("scene", scene(&valeurs, &hl, logo, taille)),
                ("post", post(&valeurs, &hl, &table, logo, taille, t)),
                ("champ", champ(&valeurs, &hl, &table, taille).unwrap_or_default()),
            ] {
                for (nom, attendu) in c["uniforms"][programme].as_object().unwrap() {
                    if sans_effet(nom) || nom == "u_ola" {
                        continue; // u_ola : seul son premier nombre (eteinte) compte, compare ci-dessous
                    }
                    let attendu: Vec<f64> = attendu.as_array().unwrap().iter().map(|x| x.as_f64().unwrap()).collect();
                    match calcule.get(nom.as_str()) {
                        None => ecarts.push(format!("{} / {programme} : {nom} pas envoye (application : {attendu:?})", s.nom)),
                        Some(v) if v.len() != attendu.len() || v.iter().zip(&attendu).any(|(a, b)| (*a as f64 - b).abs() > 1e-4 * b.abs().max(1.0)) => {
                            ecarts.push(format!("{} / {programme} : {nom} = {v:?}, application {attendu:?}", s.nom))
                        }
                        _ => {}
                    }
                }
            }
            assert_eq!(c["uniforms"]["scene"]["u_ola"][0].as_f64(), Some(0.0));
        }
        assert!(ecarts.is_empty(), "{} ecart(s) :\n{}", ecarts.len(), ecarts.join("\n"));
    }
}
