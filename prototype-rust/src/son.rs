//! Le son : capture du micro dans un fil a part, niveaux basses / mediums / aigus et kick simple.
//! Ce n'est PAS le detecteur de l'application (FFT, batterie, tempo) : le porter est un lot de la suite. Ni la capture ni le dessin n'attendent l'autre.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use cpal::{Sample, SampleFormat};

/// Retombee de l'enveloppe du kick (secondes), comme l'application.
const RETOMBEE_KICK: f64 = 0.12;
/// Temps depuis le dernier kick quand on n'en a entendu aucun.
pub const SANS_KICK: f64 = 10.0;
/// Bloc d'analyse, en secondes.
const BLOC: f64 = 0.005;
const REFRACTAIRE: f64 = 0.22;
/// Sans un seul bloc recu depuis ce temps, le micro est considere muet.
const MUET: Duration = Duration::from_millis(500);
const NOUVEL_ESSAI: Duration = Duration::from_secs(2);

/// Ce que lisent les shaders, au moment de dessiner une image.
#[derive(Clone, Copy, Debug)]
pub struct Niveaux {
    pub basses: f64,
    pub mediums: f64,
    pub aigus: f64,
    pub rms: f64,
    /// Enveloppe du dernier kick, 1 -> 0.
    pub kick: f64,
    pub depuis: f64,
    /// Kicks entendus depuis le debut.
    pub nombre: u32,
}

impl Niveaux {
    /// [basses, mediums, aigus, rms, kick, secondes depuis le kick, nombre de kicks] ; absent = silence.
    pub fn lire(v: &serde_json::Value) -> Niveaux {
        match crate::reglages::nombres(v)[..] {
            [basses, mediums, aigus, rms, kick, depuis, nombre] => Niveaux { basses, mediums, aigus, rms, kick, depuis, nombre: nombre as u32 },
            _ => Niveaux::default(),
        }
    }
}

impl Default for Niveaux {
    fn default() -> Self {
        Niveaux { basses: 0.0, mediums: 0.0, aigus: 0.0, rms: 0.0, kick: 0.0, depuis: SANS_KICK, nombre: 0 }
    }
}

/// Passe-bas du second ordre (Butterworth), deux fois : 24 dB par octave.
#[derive(Clone, Default)]
struct PasseBas {
    b: [f64; 3],
    a: [f64; 2],
    memoire: [[f64; 2]; 2],
}

impl PasseBas {
    fn nouveau(coupure: f64, debit: f64) -> PasseBas {
        let (s, c) = (2.0 * std::f64::consts::PI * coupure / debit).sin_cos();
        let alpha = s / std::f64::consts::SQRT_2;
        let a0 = 1.0 + alpha;
        PasseBas { b: [(1.0 - c) / 2.0 / a0, (1.0 - c) / a0, (1.0 - c) / 2.0 / a0], a: [-2.0 * c / a0, (1.0 - alpha) / a0], memoire: Default::default() }
    }

    fn filtrer(&mut self, mut x: f64) -> f64 {
        for m in &mut self.memoire {
            let y = self.b[0] * x + m[0];
            *m = [self.b[1] * x - self.a[0] * y + m[1], self.b[2] * x - self.a[1] * y];
            x = y;
        }
        x
    }
}

/// Un niveau 0..1 qui s'adapte au volume : rapport a la plus forte energie recente.
#[derive(Clone, Default)]
struct Enveloppe {
    sommet: f64,
    valeur: f64,
}

impl Enveloppe {
    fn avancer(&mut self, energie: f64, relachement: f64) {
        const SILENCE: f64 = 0.0006;
        self.sommet = energie.max(self.sommet * 0.5f64.powf(BLOC / 8.0)); // le sommet s'oublie de moitie en 8 s
        let but = ((energie - SILENCE) / (self.sommet.max(SILENCE * 6.0) - SILENCE)).clamp(0.0, 1.0);
        let tau = if but > self.valeur { 0.006 } else { relachement };
        self.valeur += (but - self.valeur) * (1.0 - (-BLOC / tau).exp());
    }
}

/// L'analyse, sans temps reel : elle recoit des echantillons et compte le temps avec eux (testable sans micro).
pub struct Analyse {
    taille: usize,
    grave: PasseBas,
    medium: PasseBas,
    /// Somme des carres du bloc en cours : basses, mediums, aigus, tout.
    sommes: [f64; 4],
    n: usize,
    bandes: [Enveloppe; 4],
    fond: f64,
    avant: f64,
    temps: f64,
    pub dernier_kick: Option<f64>,
    pub kicks: u32,
}

impl Analyse {
    pub fn nouvelle(debit: f64) -> Analyse {
        Analyse {
            taille: ((debit * BLOC) as usize).max(1),
            grave: PasseBas::nouveau(150.0, debit),
            medium: PasseBas::nouveau(2000.0, debit),
            sommes: [0.0; 4],
            n: 0,
            bandes: Default::default(),
            fond: 0.0,
            avant: 0.0,
            temps: 0.0,
            dernier_kick: None,
            kicks: 0,
        }
    }

    pub fn echantillon(&mut self, x: f64) {
        let x = if x.is_finite() { x } else { 0.0 };
        let grave = self.grave.filtrer(x);
        let bas = self.medium.filtrer(x);
        for (s, v) in self.sommes.iter_mut().zip([grave, bas - grave, x - bas, x]) {
            *s += v * v;
        }
        self.n += 1;
        if self.n == self.taille {
            let energies = self.sommes.map(|s| (s / self.n as f64).sqrt());
            (self.sommes, self.n) = ([0.0; 4], 0);
            self.bloc(energies);
        }
    }

    fn bloc(&mut self, energies: [f64; 4]) {
        self.temps += BLOC;
        for ((b, e), relachement) in self.bandes.iter_mut().zip(energies).zip([0.18, 0.12, 0.05, 0.15]) {
            b.avancer(e, relachement);
        }
        // Kick : les graves montent d'un coup, nettement au-dessus de leur moyenne recente et assez pres des plus forts deja entendus.
        let e = energies[0];
        let franc = e > 0.002 && e > self.avant && e > self.fond * 1.7 && e > self.bandes[0].sommet * 0.4;
        if franc && self.temps > 0.3 && self.dernier_kick.is_none_or(|t| self.temps - t > REFRACTAIRE) {
            self.dernier_kick = Some(self.temps);
            self.kicks = self.kicks.wrapping_add(1);
        }
        self.fond += (e - self.fond) * (1.0 - (-BLOC / 0.15f64).exp());
        self.avant = e;
    }

    pub fn niveaux(&self) -> Niveaux {
        let depuis = self.dernier_kick.map_or(SANS_KICK, |t| self.temps - t);
        let [basses, mediums, aigus, rms] = [0, 1, 2, 3].map(|i| self.bandes[i].valeur);
        Niveaux { basses, mediums, aigus, rms, depuis, kick: if self.dernier_kick.is_some() { (-depuis / RETOMBEE_KICK).exp() } else { 0.0 }, nombre: self.kicks }
    }
}

struct Publie {
    niveaux: Niveaux,
    instant: Instant,
}

/// Le micro, vu par le dessin.
pub struct Micro {
    publie: Arc<Mutex<Option<Publie>>>,
    message: Arc<Mutex<String>>,
    arret: Arc<AtomicBool>,
    dernier: Niveaux,
    instant: Option<Instant>,
}

pub fn entrees() -> Vec<String> {
    let hote = cpal::default_host();
    hote.input_devices().map(|l| l.map(|d| d.to_string()).collect()).unwrap_or_default()
}

/// L'entree voulue : « defaut », un rang (a partir de 0) ou un morceau du nom.
fn choisir(voulu: &str) -> Result<cpal::Device, String> {
    let hote = cpal::default_host();
    if voulu == "defaut" {
        return hote.default_input_device().ok_or("aucun micro par defaut".into());
    }
    let mut entrees = hote.input_devices().map_err(|e| e.to_string())?;
    match voulu.parse::<usize>() {
        Ok(rang) => entrees.nth(rang),
        Err(_) => entrees.find(|d| d.to_string().to_lowercase().contains(&voulu.to_lowercase())),
    }
    .ok_or(format!("micro introuvable : {voulu}"))
}

impl Micro {
    /// Ouvre le micro dans son fil ; une entree absente ou debranchee est redemandee toutes les 2 s, l'image continue pendant ce temps.
    pub fn ouvrir(voulu: String) -> Micro {
        let m = Micro { publie: Default::default(), message: Default::default(), arret: Default::default(), dernier: Niveaux::default(), instant: None };
        let (publie, message, arret) = (m.publie.clone(), m.message.clone(), m.arret.clone());
        std::thread::spawn(move || {
            let dire = |texte: String| {
                let mut m = message.lock().unwrap();
                if *m != texte {
                    println!("{texte}");
                    *m = texte;
                }
            };
            while !arret.load(Ordering::Relaxed) {
                match capturer(&voulu, &publie, &arret, &dire) {
                    Ok(()) => return,
                    Err(e) => dire(format!("Micro indisponible ({e}) : l'image continue sans le son")),
                }
                std::thread::sleep(NOUVEL_ESSAI);
            }
        });
        m
    }

    /// Les niveaux du moment. Si la capture ecrit au meme instant, on garde ceux d'avant : le dessin n'attend jamais.
    pub fn niveaux(&mut self) -> Niveaux {
        if let Ok(p) = self.publie.try_lock()
            && let Some(p) = &*p
        {
            (self.dernier, self.instant) = (p.niveaux, Some(p.instant));
        }
        let Some(instant) = self.instant else { return Niveaux::default() };
        let age = instant.elapsed();
        if age > MUET {
            return Niveaux { nombre: self.dernier.nombre, ..Niveaux::default() };
        }
        let depuis = self.dernier.depuis + age.as_secs_f64();
        Niveaux { depuis, kick: if self.dernier.kick > 0.0 { (-depuis / RETOMBEE_KICK).exp() } else { 0.0 }, ..self.dernier }
    }

    pub fn message(&self) -> String {
        self.message.lock().unwrap().clone()
    }
}

impl Drop for Micro {
    fn drop(&mut self) {
        self.arret.store(true, Ordering::Relaxed);
    }
}

fn capturer(voulu: &str, publie: &Arc<Mutex<Option<Publie>>>, arret: &AtomicBool, dire: &dyn Fn(String)) -> Result<(), String> {
    let entree = choisir(voulu)?;
    let config = entree.default_input_config().map_err(|e| e.to_string())?;
    let (canaux, debit) = (config.channels().max(1) as usize, config.sample_rate() as f64);
    let mut analyse = Analyse::nouvelle(debit);
    analyse.kicks = publie.lock().unwrap().as_ref().map_or(0, |p| p.niveaux.nombre); // un micro rebranche ne remet pas le compte a zero
    let publie = publie.clone();
    let mut recevoir = move |blocs: &mut dyn Iterator<Item = f64>| {
        blocs.for_each(|x| analyse.echantillon(x));
        if let Ok(mut p) = publie.try_lock() {
            *p = Some(Publie { niveaux: analyse.niveaux(), instant: Instant::now() });
        }
    };
    let panne: Arc<Mutex<Option<String>>> = Default::default();
    let signaler = {
        let panne = panne.clone();
        move |e: cpal::Error| {
            if !matches!(e.kind(), cpal::ErrorKind::Xrun | cpal::ErrorKind::RealtimeDenied) {
                *panne.lock().unwrap() = Some(e.to_string());
            }
        }
    };
    macro_rules! flux {
        ($genre:ty) => {
            entree.build_input_stream(
                config.config(),
                move |donnees: &[$genre], _: &cpal::InputCallbackInfo| {
                    recevoir(&mut donnees.chunks_exact(canaux).map(|c| c.iter().map(|x| f64::from(x.to_sample::<f32>())).sum::<f64>() / canaux as f64));
                },
                signaler,
                None,
            )
        };
    }
    let flux = match config.sample_format() {
        SampleFormat::F32 => flux!(f32),
        SampleFormat::I16 => flux!(i16),
        SampleFormat::I32 => flux!(i32),
        autre => return Err(format!("format {autre} non gere")),
    }
    .map_err(|e| e.to_string())?;
    flux.play().map_err(|e| e.to_string())?;
    dire(format!("Micro : {entree} ({debit:.0} Hz)"));
    while !arret.load(Ordering::Relaxed) {
        if let Some(e) = panne.lock().unwrap().take() {
            return Err(e);
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const DEBIT: f64 = 48_000.0;

    /// Son fabrique : kick a 60 Hz toutes les demi-secondes (120 BPM), charley entre deux, nappe grave tenue.
    fn morceau(t: f64, volume: f64) -> f64 {
        let (kick, hat) = (t % 0.5, (t + 0.25) % 0.5);
        let bruit = ((t * DEBIT).round() * 12.9898).sin() * 43758.5453;
        let bruit = (bruit - bruit.floor()) * 2.0 - 1.0;
        let sin = |hz: f64, t: f64| (2.0 * std::f64::consts::PI * hz * t).sin();
        volume * (0.6 * sin(60.0, kick) * (-kick / 0.07).exp() + 0.12 * bruit * (-hat / 0.02).exp() + 0.08 * sin(90.0, t))
    }

    fn jouer(secondes: f64, son: impl Fn(f64) -> f64) -> Analyse {
        let mut a = Analyse::nouvelle(DEBIT);
        (0..(secondes * DEBIT) as usize).for_each(|i| a.echantillon(son(i as f64 / DEBIT)));
        a
    }

    #[test]
    fn un_kick_par_temps_quel_que_soit_le_volume() {
        for volume in [1.0, 0.1, 0.03] {
            let a = jouer(10.0, |t| morceau(t, volume));
            assert!((19..=20).contains(&a.kicks), "volume {volume} : {} kicks pour 20 temps", a.kicks);
            let n = jouer(10.02, |t| morceau(t, volume)).niveaux();
            assert!(n.kick > 0.75 && n.depuis < 0.04, "20 ms apres un kick : {n:?}");
        }
    }

    #[test]
    fn chaque_bande_entend_la_sienne() {
        for (hz, bande) in [(80.0, 0), (700.0, 1), (6000.0, 2)] {
            let n = jouer(2.0, |t| 0.3 * (2.0 * std::f64::consts::PI * hz * t).sin()).niveaux();
            let v = [n.basses, n.mediums, n.aigus];
            // chaque bande s'adapte a son propre sommet : une fuite de filtre se voit surtout sur l'energie brute, d'ou le seuil de silence
            assert!(v[bande] > 0.9, "{hz} Hz : {v:?}");
        }
    }

    #[test]
    fn silence_et_son_tenu_ne_font_pas_de_kick() {
        let n = jouer(5.0, |_| 0.0).niveaux();
        assert!(n.nombre == 0 && n.basses == 0.0 && n.kick == 0.0 && n.depuis == SANS_KICK, "{n:?}");
        assert!(jouer(8.0, |t| 0.3 * (2.0 * std::f64::consts::PI * 70.0 * t).sin()).kicks <= 1, "une basse tenue n'est pas une suite de kicks");
        assert_eq!(jouer(1.0, |_| f64::NAN).niveaux().rms, 0.0, "echantillons invalides : silence");
    }

    #[test]
    fn micro_introuvable() {
        let mut m = Micro::ouvrir("un micro qui n'existe pas".into());
        std::thread::sleep(Duration::from_millis(400));
        assert!(m.message().contains("introuvable"), "{}", m.message());
        assert_eq!(m.niveaux().nombre, 0);
    }
}
