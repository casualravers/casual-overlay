//! La fenetre de projection : choix de l'ecran, plein ecran, cadence, clavier.

use std::collections::VecDeque;
use std::ffi::CString;
use std::num::NonZeroU32;
use std::sync::Arc;
use std::time::{Duration, Instant};

use glow::HasContext;
use glutin::config::{ConfigTemplateBuilder, GlConfig};
use glutin::context::{ContextApi, ContextAttributesBuilder, GlProfile, NotCurrentGlContext, PossiblyCurrentContext, Version};
use glutin::display::{GetGlDisplay, GlDisplay};
use glutin::surface::{GlSurface, Surface, SwapInterval, WindowSurface};
use glutin_winit::{DisplayBuilder, GlWindow};
use raw_window_handle::HasWindowHandle;
use winit::application::ApplicationHandler;
use winit::dpi::{PhysicalPosition, PhysicalSize};
use winit::event::{ElementState, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop, EventLoopProxy};
use winit::keyboard::{Key, NamedKey};
use winit::monitor::MonitorHandle;
use winit::window::{Fullscreen, Window, WindowId};

use crate::canal::{self, Canal};
use crate::chargeur::{Chargeur, Pret};
use crate::logo::ImageLogo;
use crate::reglages::{Scene, Table, Valeurs};
use crate::rendu::{Rendu, lire_pixels};
use crate::salle::Salle;
use crate::son::Micro;
use crate::verifier::{self, Chrono};
use crate::{Action, Options, dossier_shaders};

/// Projection fermee et plus personne pour la rouvrir : le moteur n'a pas de fenetre, il ne doit pas rester en memoire a l'insu de tous.
const SEUL_S: Duration = Duration::from_secs(30);

use serde_json::{Value, json};

pub fn ouvrir(options: Options, table: Table, scenes: Vec<Scene>, rang: usize, debut: Instant) -> Result<(), String> {
    let boucle = EventLoop::<()>::with_user_event().build().map_err(|e| e.to_string())?;
    let proxy = boucle.create_proxy();
    let chargeur = Chargeur::nouveau(options.textes.clone(), reveil(&proxy));
    let essai = options.action != Action::Projeter;
    let canal = (options.canal && !essai).then(|| Canal::ouvrir(&canal::fichier(), scenes.iter().map(|s| s.vignette.clone()).collect(), reveil(&proxy))).transpose()?;
    let micro = options.micro.clone().filter(|_| !essai).map(Micro::ouvrir);
    let valeurs = scenes[rang].valeurs.clone();
    let projette = !options.attente;
    let mut appli = Appli {
        options,
        table,
        scenes,
        rang,
        valeurs,
        debut,
        etat: None,
        resultat: Ok(()),
        chargeur,
        canal,
        micro,
        salle: Salle::default(),
        projette,
        publie: Value::Null,
        demandee: None,
        annonce: None,
    };
    boucle.run_app(&mut appli).map_err(|e| e.to_string())?;
    appli.resultat
}

/// Reveille la boucle d'evenements, qui dort quand rien n'est projete.
fn reveil(proxy: &EventLoopProxy<()>) -> impl Fn() + Send + Clone + 'static {
    let proxy = proxy.clone();
    move || {
        let _ = proxy.send_event(());
    }
}

struct Appli {
    options: Options,
    table: Table,
    scenes: Vec<Scene>,
    rang: usize,
    /// Reglages de la scene, masters et panique compris.
    valeurs: Valeurs,
    chargeur: Chargeur,
    canal: Option<Canal>,
    micro: Option<Micro>,
    salle: Salle,
    projette: bool,
    publie: Value,
    /// Scene demandee dont le logo se charge.
    demandee: Option<usize>,
    /// Scene posee, a annoncer des que son image est a l'ecran.
    annonce: Option<usize>,
    debut: Instant,
    etat: Option<Etat>,
    resultat: Result<(), String>,
}

struct Etat {
    fenetre: Window,
    surface: Surface<WindowSurface>,
    contexte: PossiblyCurrentContext,
    gl: Arc<glow::Context>,
    rendu: Rendu,
    ecran: MonitorHandle,
    depart: Instant,
    cadence: Cadence,
    chronos: VecDeque<Chrono>,
    premiere: bool,
    logo: Option<Arc<ImageLogo>>,
    ecrans: Vec<MonitorHandle>,
}

/// Limiteur a la frequence de l'ecran + 2 % : en plein ecran sans bordure, la synchronisation verticale ne tient pas toujours (mesure dans l'application).
struct Cadence {
    pas: Duration,
    prochaine: Instant,
    derniere: Option<Instant>,
    /// Intervalles entre deux images affichees et temps GPU, en ms, depuis le dernier affichage des mesures.
    intervalles: Vec<f64>,
    gpu: Vec<f64>,
    depuis: Instant,
    /// Intervalles depuis la derniere mesure demandee par le canal.
    mesure: Vec<f64>,
}

impl Cadence {
    fn nouvelle(hz: f64) -> Cadence {
        let t = Instant::now();
        Cadence { pas: Duration::from_secs_f64(1.0 / (hz.max(20.0) * 1.02)), prochaine: t, derniere: None, intervalles: Vec::new(), gpu: Vec::new(), depuis: t, mesure: Vec::new() }
    }

    fn image(&mut self) {
        let t = Instant::now();
        if let Some(avant) = self.derniere.replace(t) {
            let ms = (t - avant).as_secs_f64() * 1000.0;
            self.intervalles.push(ms);
            self.mesure.push(ms);
            if self.mesure.len() > 200_000 {
                self.mesure.clear(); // jamais demandee : on ne la garde pas indefiniment
            }
        }
        self.prochaine = (self.prochaine + self.pas).max(t); // en retard : on repart de maintenant, sans rafale pour rattraper
    }

    fn mesurer(&mut self) -> Value {
        let mut v = std::mem::take(&mut self.mesure);
        v.sort_by(f64::total_cmp);
        let part = |x: f64| v.get(((v.len() as f64 - 1.0) * x) as usize).copied().unwrap_or(0.0);
        json!({"type": "mesure", "images": v.len(), "mediane": part(0.5), "p99": part(0.99), "pire": part(1.0), "duree": v.iter().sum::<f64>() / 1000.0})
    }

    fn resume(&mut self) -> String {
        let secondes = self.depuis.elapsed().as_secs_f64().max(1e-3);
        let pire = self.intervalles.iter().copied().fold(0.0, f64::max);
        self.gpu.sort_by(f64::total_cmp);
        let gpu = self.gpu.get(self.gpu.len() / 2).copied().unwrap_or(0.0);
        let ligne = format!("{:.1} images/s | pire intervalle {pire:.1} ms | gpu {gpu:.2} ms", self.intervalles.len() as f64 / secondes);
        (self.intervalles, self.gpu, self.depuis) = (Vec::new(), Vec::new(), Instant::now());
        ligne
    }
}

fn choisir_ecran(boucle: &ActiveEventLoop, voulu: Option<usize>) -> Result<MonitorHandle, String> {
    let ecrans: Vec<_> = boucle.available_monitors().collect();
    if let Some(n) = voulu {
        return ecrans.get(n).cloned().ok_or(format!("--ecran {n} invalide ({} ecran(s) detecte(s))", ecrans.len()));
    }
    let principal = boucle.primary_monitor();
    let autre = ecrans.iter().find(|e| Some(*e) != principal.as_ref()).cloned();
    autre.or(principal).or_else(|| ecrans.first().cloned()).ok_or("aucun ecran".into())
}

impl Etat {
    fn nouveau(boucle: &ActiveEventLoop, o: &Options) -> Result<Etat, String> {
        let ecran = choisir_ecran(boucle, o.ecran)?;
        let (coin, place) = (ecran.position(), ecran.size());
        let (l, h) = (o.taille.0.min(place.width.saturating_sub(40).max(320)), o.taille.1.min(place.height.saturating_sub(80).max(240)));
        let attributs = Window::default_attributes()
            .with_title("casual-overlay prototype")
            .with_visible(false)
            .with_inner_size(PhysicalSize::new(l, h))
            .with_position(PhysicalPosition::new(coin.x + (place.width.saturating_sub(l) / 2) as i32, coin.y + (place.height.saturating_sub(h) / 2) as i32));
        let (fenetre, config) = DisplayBuilder::new()
            .with_window_attributes(Some(attributs))
            .build(boucle, ConfigTemplateBuilder::new(), |configs| configs.min_by_key(|c| (c.num_samples(), c.alpha_size())).expect("aucun format de pixels"))
            .map_err(|e| format!("Impossible de creer la fenetre OpenGL : {e}"))?;
        let fenetre = fenetre.ok_or("fenetre non creee")?;
        let affichage = config.display();
        let poignee = fenetre.window_handle().map_err(|e| e.to_string())?.as_raw();
        let voulu = ContextAttributesBuilder::new().with_context_api(ContextApi::OpenGl(Some(Version::new(3, 3)))).with_profile(GlProfile::Core).build(Some(poignee));
        let contexte = unsafe { affichage.create_context(&config, &voulu) }.map_err(|e| format!("OpenGL 3.3 indisponible : {e}"))?;
        let surface =
            unsafe { affichage.create_window_surface(&config, &fenetre.build_surface_attributes(Default::default()).map_err(|e| e.to_string())?) }.map_err(|e| e.to_string())?;
        let contexte = contexte.make_current(&surface).map_err(|e| e.to_string())?;
        let gl = Arc::new(unsafe { glow::Context::from_loader_function(|nom| affichage.get_proc_address(&CString::new(nom).expect("nom OpenGL")) as *const _) });
        println!("Carte graphique : {}", unsafe { gl.get_parameter_string(glow::RENDERER) });
        let rendu = Rendu::nouveau(gl.clone(), &dossier_shaders())?;
        let hz = ecran.refresh_rate_millihertz().unwrap_or(60_000) as f64 / 1000.0;
        Ok(Etat {
            fenetre,
            surface,
            contexte,
            gl,
            rendu,
            ecran,
            depart: Instant::now(),
            cadence: Cadence::nouvelle(hz),
            chronos: VecDeque::new(),
            premiere: true,
            logo: None,
            ecrans: boucle.available_monitors().collect(),
        })
    }

    fn montrer(&mut self, o: &Options) {
        let _ = self.surface.set_swap_interval(&self.contexte, if o.sans_synchro { SwapInterval::DontWait } else { SwapInterval::Wait(NonZeroU32::MIN) });
        self.cadence.derniere = None; // le temps passe ferme n'est pas une image lente
        if o.plein_ecran {
            self.fenetre.set_fullscreen(Some(Fullscreen::Borderless(Some(self.ecran.clone()))));
        }
        self.curseur();
        self.fenetre.set_visible(true);
        self.fenetre.request_redraw();
    }

    fn cacher(&mut self) {
        self.fenetre.set_fullscreen(None);
        self.fenetre.set_visible(false);
    }

    /// Passe sur un autre ecran, en gardant le plein ecran.
    fn changer_ecran(&mut self, rang: usize) {
        let Some(ecran) = self.ecrans.get(rang).cloned() else { return };
        let (coin, place, taille) = (ecran.position(), ecran.size(), self.fenetre.outer_size());
        let plein = self.fenetre.fullscreen().is_some();
        self.fenetre.set_fullscreen(None);
        let milieu = |c: i32, p: u32, t: u32| c + (p.saturating_sub(t) / 2) as i32;
        self.fenetre.set_outer_position(PhysicalPosition::new(milieu(coin.x, place.width, taille.width), milieu(coin.y, place.height, taille.height)));
        if plein {
            self.fenetre.set_fullscreen(Some(Fullscreen::Borderless(Some(ecran.clone()))));
        }
        self.cadence = Cadence::nouvelle(ecran.refresh_rate_millihertz().unwrap_or(60_000) as f64 / 1000.0);
        self.ecran = ecran;
        self.curseur();
    }

    fn basculer(&mut self) {
        let plein = self.fenetre.fullscreen().is_none().then(|| Fullscreen::Borderless(self.fenetre.current_monitor()));
        self.fenetre.set_fullscreen(plein);
        self.curseur();
    }

    /// Souris cachee seulement en plein ecran hors de l'ecran principal : sur le principal, l'utilisateur la perdrait.
    fn curseur(&self) {
        let ici = self.fenetre.current_monitor();
        self.fenetre.set_cursor_visible(self.fenetre.fullscreen().is_none() || ici == self.fenetre.primary_monitor());
    }

    fn poser_logo(&mut self, s: &Scene, total: usize, pret: Pret) -> Result<(), String> {
        let rang = pret.rang;
        println!("Scene {}/{total} : {}", rang + 1, s.nom);
        s.remarques.iter().for_each(|r| println!("    {r}"));
        pret.souci.iter().for_each(|e| println!("    {e}"));
        // Le meme logo que la scene d'avant : rien a envoyer a la carte graphique.
        let meme = match (&self.logo, &pret.logo) {
            (Some(a), Some(b)) => Arc::ptr_eq(a, b),
            (a, b) => a.is_none() && b.is_none(),
        };
        if !meme {
            self.rendu.poser_logo(pret.logo.as_deref())?;
            self.logo = pret.logo;
        }
        Ok(())
    }

    fn dessiner(&mut self, p: &Valeurs, table: &Table, t: f64, stats: bool, capture: Option<&std::path::Path>) -> Result<(), String> {
        let taille = self.fenetre.inner_size();
        let (Some(l), Some(h)) = (NonZeroU32::new(taille.width), NonZeroU32::new(taille.height)) else { return Ok(()) }; // fenetre reduite
        let chrono = stats.then(|| Chrono::nouveau(&self.gl)).transpose()?;
        self.rendu.dessiner(None, (l.get(), h.get()), p, table, t)?;
        if let Some(c) = chrono {
            c.arreter(&self.gl);
            self.chronos.push_back(c);
        }
        if let Some(chemin) = capture {
            lire_pixels(&self.gl, None, (l.get(), h.get())).save(chemin).map_err(|e| e.to_string())?; // avant l'echange : apres, le tampon est indefini
        }
        self.surface.swap_buffers(&self.contexte).map_err(|e| e.to_string())?;
        self.cadence.image();
        while let Some(ms) = self.chronos.front().and_then(|c| c.resultat(&self.gl, false)) {
            self.cadence.gpu.push(ms);
            self.chronos.pop_front();
        }
        Ok(())
    }
}

impl Appli {
    fn arreter(&mut self, boucle: &ActiveEventLoop, resultat: Result<(), String>) {
        self.resultat = resultat;
        boucle.exit();
    }

    fn demarrer(&mut self, boucle: &ActiveEventLoop) -> Result<bool, String> {
        let mut etat = Etat::nouveau(boucle, &self.options)?;
        match self.options.action {
            Action::Verifier => return verifier::comparer(&etat.gl, &self.table, &self.scenes).map(|()| false),
            Action::Mesurer => return verifier::mesurer(&etat.gl, &self.table, &self.scenes).map(|()| false),
            Action::Coral => return verifier::coral(&etat.gl, &self.table).map(|()| false),
            _ => {}
        }
        self.chargeur.demander(self.rang, &self.scenes[self.rang].valeurs);
        let pret = self.chargeur.attendre().ok_or("le fil des logos s'est arrete")?;
        etat.poser_logo(&self.scenes[self.rang], self.scenes.len(), pret)?;
        if self.projette {
            etat.montrer(&self.options);
        }
        self.etat = Some(etat);
        Ok(true)
    }

    fn changer(&mut self, pas: isize) -> Result<(), String> {
        let n = self.scenes.len();
        let depart = self.demandee.unwrap_or(self.rang);
        self.demander_scene((depart as isize + pas).rem_euclid(n as isize) as usize);
        Ok(())
    }

    fn demander_scene(&mut self, rang: usize) {
        if let Some(s) = self.scenes.get(rang) {
            self.demandee = Some(rang);
            self.chargeur.demander(rang, &s.valeurs);
        }
    }

    /// Ce qui est arrive depuis la derniere image : logo pret, demandes du canal. Rend (il faut quitter, le strobe est demande).
    fn suivre(&mut self) -> Result<(bool, bool), String> {
        let Some(e) = &mut self.etat else { return Ok((false, false)) };
        let mut refaire = false;
        if let Some(pret) = self.chargeur.pret().filter(|p| self.demandee == Some(p.rang)) {
            (self.rang, self.demandee, self.annonce) = (pret.rang, None, Some(pret.rang));
            e.poser_logo(&self.scenes[self.rang], self.scenes.len(), pret)?;
            self.salle.nouvelle_scene();
            refaire = true;
        }
        let (mut quitter, mut strobe) = (false, false);
        if let Some(canal) = &self.canal {
            let d = canal.prendre();
            (quitter, strobe) = (d.quitter, d.strobe || d.appui);
            if d.panique {
                self.salle.paniquer();
            }
            for (cle, v) in &d.masters {
                self.salle.regler(&self.table, cle, *v);
            }
            refaire |= d.panique || !d.masters.is_empty();
            if let Some(rang) = d.ecran {
                e.changer_ecran(rang);
            }
            if let Some(voulu) = d.projection.filter(|v| *v != self.projette) {
                self.projette = voulu;
                if voulu { e.montrer(&self.options) } else { e.cacher() }
            }
            if d.mesure {
                canal.dire(e.cadence.mesurer());
            }
            if let Some(rang) = d.scene {
                self.demander_scene(rang);
            }
        }
        if refaire {
            self.valeurs = self.salle.appliquer(&self.scenes[self.rang].valeurs, &self.table);
        }
        self.publier(strobe);
        Ok((quitter, strobe))
    }

    /// L'etat, avec les champs de la telecommande (`core/remote_state.py`) quand ils existent. `m` : ce qui manque a une scene ; `ecrans`, `ecran` : propres au prototype.
    fn publier(&mut self, strobe: bool) {
        let (Some(canal), Some(e)) = (&self.canal, &self.etat) else { return };
        let msg = self.micro.as_ref().map(|m| m.message()).unwrap_or_default();
        let principal = e.fenetre.primary_monitor();
        let vivant = json!([self.rang, self.projette, self.salle.masters(), msg, e.ecrans.iter().position(|x| *x == e.ecran), strobe]);
        if vivant == self.publie {
            return;
        }
        let ligne = |(i, s): (usize, &Scene)| json!({"i": i, "n": s.nom.chars().take(60).collect::<String>(), "m": s.remarques, "t": s.vignette.is_some()});
        let ecran = |x: &MonitorHandle| json!({"n": x.name(), "l": x.size().width, "h": x.size().height, "principal": Some(x) == principal.as_ref()});
        canal.publier(json!({
            "v": 2,
            "set": {"name": "", "scenes": self.scenes.iter().enumerate().map(ligne).collect::<Vec<_>>(), "active": self.rang},
            "masters": vivant[2],
            "projection": self.projette,
            "msg": msg,
            "ecrans": e.ecrans.iter().map(ecran).collect::<Vec<_>>(),
            "ecran": vivant[4],
            "strobe": strobe,
        }));
        self.publie = vivant;
    }

    /// Echap ou la croix : quitte, sauf si un autre programme pilote ; alors la projection s'arrete seulement.
    fn fermer(&mut self, boucle: &ActiveEventLoop) {
        match &mut self.etat {
            Some(e) if self.canal.as_ref().is_some_and(|c| c.seul().is_none()) => {
                self.projette = false;
                e.cacher();
                self.publier(false);
            }
            _ => self.arreter(boucle, Ok(())),
        }
    }

    /// Une image ; vrai quand la duree demandee est passee.
    fn image(&mut self) -> Result<bool, String> {
        let (quitter, strobe) = self.suivre()?;
        if quitter {
            return Ok(true);
        }
        if !self.projette {
            return Ok(false);
        }
        let Some(e) = &mut self.etat else { return Ok(false) };
        let t = e.depart.elapsed().as_secs_f64();
        e.rendu.horloge.son = self.micro.as_mut().map(|m| m.niveaux()).unwrap_or_default();
        e.rendu.horloge.strobe = self.salle.strobe(t, strobe, &self.valeurs);
        let fini = self.options.duree.is_some_and(|d| e.depart.elapsed().as_secs_f64() >= d);
        let capture = self.options.capture.as_deref().filter(|_| fini);
        e.dessiner(&self.valeurs, &self.table, t, self.options.stats, capture)?;
        if let (Some(rang), Some(canal)) = (self.annonce.take(), &self.canal) {
            canal.dire(json!({"type": "affichee", "index": rang}));
        }
        if std::mem::take(&mut e.premiere) {
            println!("Premiere image {:.0} ms apres le lancement", self.debut.elapsed().as_secs_f64() * 1000.0);
        }
        if self.options.stats && (fini || e.cadence.depuis.elapsed().as_secs_f64() >= 5.0) {
            println!("  {}", e.cadence.resume());
        }
        Ok(fini)
    }
}

impl ApplicationHandler for Appli {
    fn resumed(&mut self, boucle: &ActiveEventLoop) {
        if self.etat.is_none() {
            match self.demarrer(boucle) {
                Ok(true) => {}
                Ok(false) => self.arreter(boucle, Ok(())),
                Err(e) => self.arreter(boucle, Err(e)),
            }
        }
    }

    /// Une demande du canal ou un logo pret. En projection, la prochaine image s'en charge.
    fn user_event(&mut self, boucle: &ActiveEventLoop, _: ()) {
        if !self.projette {
            match self.suivre() {
                Ok((true, _)) => self.arreter(boucle, Ok(())),
                Ok(_) => {}
                Err(e) => self.arreter(boucle, Err(e)),
            }
        }
    }

    fn window_event(&mut self, boucle: &ActiveEventLoop, _id: WindowId, evenement: WindowEvent) {
        let suite = match evenement {
            WindowEvent::CloseRequested => return self.fermer(boucle),
            WindowEvent::Resized(t) => {
                if let (Some(e), Some(l), Some(h)) = (&self.etat, NonZeroU32::new(t.width), NonZeroU32::new(t.height)) {
                    e.surface.resize(&e.contexte, l, h);
                }
                Ok(())
            }
            WindowEvent::KeyboardInput { event, .. } if event.state == ElementState::Pressed => match event.logical_key.as_ref() {
                Key::Named(NamedKey::Escape) => return self.fermer(boucle),
                Key::Named(NamedKey::ArrowRight) => self.changer(1),
                Key::Named(NamedKey::ArrowLeft) => self.changer(-1),
                Key::Character("f" | "F") if !event.repeat => {
                    if let Some(e) = &mut self.etat {
                        e.basculer();
                    }
                    Ok(())
                }
                _ => Ok(()),
            },
            WindowEvent::RedrawRequested => match self.image() {
                Ok(true) => return self.arreter(boucle, Ok(())),
                Ok(false) => Ok(()),
                Err(e) => Err(e),
            },
            _ => Ok(()),
        };
        if let Err(e) = suite {
            self.arreter(boucle, Err(e));
        }
    }

    fn about_to_wait(&mut self, boucle: &ActiveEventLoop) {
        if let Some(e) = &self.etat {
            if !self.projette {
                match self.canal.as_ref().and_then(Canal::seul) {
                    Some(d) if d >= SEUL_S => self.arreter(boucle, Ok(())),
                    Some(d) => boucle.set_control_flow(ControlFlow::WaitUntil(Instant::now() + SEUL_S - d)),
                    None => boucle.set_control_flow(ControlFlow::Wait),
                }
            } else if Instant::now() >= e.cadence.prochaine {
                e.fenetre.request_redraw();
                boucle.set_control_flow(ControlFlow::Poll);
            } else {
                boucle.set_control_flow(ControlFlow::WaitUntil(e.cadence.prochaine));
            }
        }
    }
}
