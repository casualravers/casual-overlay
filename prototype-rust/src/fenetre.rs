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
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::keyboard::{Key, NamedKey};
use winit::monitor::MonitorHandle;
use winit::window::{Fullscreen, Window, WindowId};

use crate::reglages::{Scene, Table};
use crate::rendu::{Rendu, lire_pixels};
use crate::verifier::{self, Chrono};
use crate::{Action, Options, dossier_shaders, logo};

pub fn ouvrir(options: Options, table: Table, scenes: Vec<Scene>, rang: usize, debut: Instant) -> Result<(), String> {
    let boucle = EventLoop::new().map_err(|e| e.to_string())?;
    let mut appli = Appli { options, table, scenes, rang, debut, etat: None, resultat: Ok(()) };
    boucle.run_app(&mut appli).map_err(|e| e.to_string())?;
    appli.resultat
}

struct Appli {
    options: Options,
    table: Table,
    scenes: Vec<Scene>,
    rang: usize,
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
}

impl Cadence {
    fn nouvelle(hz: f64) -> Cadence {
        let t = Instant::now();
        Cadence { pas: Duration::from_secs_f64(1.0 / (hz.max(20.0) * 1.02)), prochaine: t, derniere: None, intervalles: Vec::new(), gpu: Vec::new(), depuis: t }
    }

    fn image(&mut self) {
        let t = Instant::now();
        if let Some(avant) = self.derniere.replace(t) {
            self.intervalles.push((t - avant).as_secs_f64() * 1000.0);
        }
        self.prochaine = (self.prochaine + self.pas).max(t); // en retard : on repart de maintenant, sans rafale pour rattraper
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
        Ok(Etat { fenetre, surface, contexte, gl, rendu, ecran, depart: Instant::now(), cadence: Cadence::nouvelle(hz), chronos: VecDeque::new(), premiere: true })
    }

    fn montrer(&mut self, o: &Options) {
        let _ = self.surface.set_swap_interval(&self.contexte, SwapInterval::Wait(NonZeroU32::MIN));
        if o.plein_ecran {
            self.fenetre.set_fullscreen(Some(Fullscreen::Borderless(Some(self.ecran.clone()))));
        }
        self.curseur();
        self.fenetre.set_visible(true);
        self.fenetre.request_redraw();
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

    fn poser_scene(&mut self, s: &Scene, rang: usize, total: usize, textes: &[std::path::PathBuf]) -> Result<(), String> {
        println!("Scene {}/{total} : {}", rang + 1, s.nom);
        s.remarques.iter().for_each(|r| println!("    {r}"));
        let image = logo::charger(&s.valeurs, textes).unwrap_or_else(|e| {
            println!("    {e}");
            None
        });
        self.rendu.poser_logo(image.as_ref())
    }

    fn dessiner(&mut self, s: &Scene, table: &Table, stats: bool, capture: Option<&std::path::Path>) -> Result<(), String> {
        let taille = self.fenetre.inner_size();
        let (Some(l), Some(h)) = (NonZeroU32::new(taille.width), NonZeroU32::new(taille.height)) else { return Ok(()) }; // fenetre reduite
        let chrono = stats.then(|| Chrono::nouveau(&self.gl)).transpose()?;
        self.rendu.dessiner(None, (l.get(), h.get()), &s.valeurs, table, self.depart.elapsed().as_secs_f64())?;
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
        etat.poser_scene(&self.scenes[self.rang], self.rang, self.scenes.len(), &self.options.textes)?;
        etat.montrer(&self.options);
        self.etat = Some(etat);
        Ok(true)
    }

    fn changer(&mut self, pas: isize) -> Result<(), String> {
        let n = self.scenes.len();
        self.rang = (self.rang as isize + pas).rem_euclid(n as isize) as usize;
        match &mut self.etat {
            Some(e) => e.poser_scene(&self.scenes[self.rang], self.rang, n, &self.options.textes),
            None => Ok(()),
        }
    }

    /// Une image ; vrai quand la duree demandee est passee.
    fn image(&mut self) -> Result<bool, String> {
        let Some(e) = &mut self.etat else { return Ok(false) };
        let fini = self.options.duree.is_some_and(|d| e.depart.elapsed().as_secs_f64() >= d);
        let capture = self.options.capture.as_deref().filter(|_| fini);
        e.dessiner(&self.scenes[self.rang], &self.table, self.options.stats, capture)?;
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

    fn window_event(&mut self, boucle: &ActiveEventLoop, _id: WindowId, evenement: WindowEvent) {
        let suite = match evenement {
            WindowEvent::CloseRequested => return self.arreter(boucle, Ok(())),
            WindowEvent::Resized(t) => {
                if let (Some(e), Some(l), Some(h)) = (&self.etat, NonZeroU32::new(t.width), NonZeroU32::new(t.height)) {
                    e.surface.resize(&e.contexte, l, h);
                }
                Ok(())
            }
            WindowEvent::KeyboardInput { event, .. } if event.state == ElementState::Pressed => match event.logical_key.as_ref() {
                Key::Named(NamedKey::Escape) => return self.arreter(boucle, Ok(())),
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
            if Instant::now() >= e.cadence.prochaine {
                e.fenetre.request_redraw();
                boucle.set_control_flow(ControlFlow::Poll);
            } else {
                boucle.set_control_flow(ControlFlow::WaitUntil(e.cadence.prochaine));
            }
        }
    }
}
