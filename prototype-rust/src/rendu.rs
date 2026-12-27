//! Les passes OpenGL : champ de Noise field, fond, logo, puis effets et composition. Les shaders viennent de `gl_shaders/`, sans copie ni modification.

use std::collections::HashMap;
use std::path::Path;
use std::sync::Arc;

use glow::HasContext;

use crate::logo::ImageLogo;
use crate::reglages::{Table, Valeurs};
use crate::uniforms::{self, Horloge, Logo, Uniforms};

/// Le champ de Noise field est calcule au quart de la taille de l'image (`STO_FIELD_DOWNSCALE`).
const REDUCTION_CHAMP: u32 = 4;

struct Programme {
    id: glow::Program,
    vao: glow::VertexArray,
    /// nom -> (emplacement, type GLSL)
    uniforms: HashMap<String, (glow::UniformLocation, u32)>,
}

struct Surface {
    texture: glow::Texture,
    fbo: glow::Framebuffer,
    taille: (u32, u32),
}

pub struct Rendu {
    gl: Arc<glow::Context>,
    scene: Programme,
    post: Programme,
    champ: Programme,
    fond: Option<Surface>,
    couche: Option<Surface>,
    champ_tex: Option<Surface>,
    noir: glow::Texture,
    logo: glow::Texture,
    logo_info: Option<Logo>,
    pub horloge: Horloge,
}

impl Rendu {
    pub fn nouveau(gl: Arc<glow::Context>, shaders: &Path) -> Result<Rendu, String> {
        unsafe {
            gl.pixel_store_i32(glow::UNPACK_ALIGNMENT, 1);
            gl.pixel_store_i32(glow::PACK_ALIGNMENT, 1);
            let coins = gl.create_buffer()?;
            gl.bind_buffer(glow::ARRAY_BUFFER, Some(coins));
            let sommets: Vec<u8> = [-1f32, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0].iter().flat_map(|x| x.to_ne_bytes()).collect();
            gl.buffer_data_u8_slice(glow::ARRAY_BUFFER, &sommets, glow::STATIC_DRAW);
            let lire = |nom: &str| std::fs::read_to_string(shaders.join(nom)).map_err(|e| format!("{} : {e}", shaders.join(nom).display()));
            let vert = lire("quad.vert")?;
            let programme = |nom: &str| Programme::nouveau(&gl, &vert, &lire(nom)?, coins).map_err(|e| format!("{nom} : {e}"));
            let (scene, post, champ) = (programme("scene.frag")?, programme("post.frag")?, programme("sto_field.frag")?);
            let noir = texture(&gl, glow::RGBA8, (1, 1), Some(&[0, 0, 0, 0]))?;
            let logo = texture(&gl, glow::RGBA8, (1, 1), Some(&[0, 0, 0, 0]))?;
            Ok(Rendu { gl, scene, post, champ, fond: None, couche: None, champ_tex: None, noir, logo, logo_info: None, horloge: Horloge::default() })
        }
    }

    /// Remplace le logo (None = aucun).
    pub fn poser_logo(&mut self, image: Option<&ImageLogo>) -> Result<(), String> {
        let gl = &self.gl;
        unsafe {
            gl.delete_texture(self.logo);
            self.logo_info = image.map(|i| i.info());
            self.logo = match image {
                None => texture(gl, glow::RGBA8, (1, 1), Some(&[0, 0, 0, 0]))?,
                Some(i) => {
                    let t = texture(gl, glow::RGBA8, i.pixels.dimensions(), Some(i.pixels.as_raw()))?;
                    gl.generate_mipmap(glow::TEXTURE_2D);
                    gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_MIN_FILTER, glow::LINEAR_MIPMAP_LINEAR as i32);
                    gl.tex_parameter_f32(glow::TEXTURE_2D, glow::TEXTURE_MAX_ANISOTROPY_EXT, 8.0);
                    t
                }
            };
        }
        Ok(())
    }

    fn surfaces(&mut self, taille: (u32, u32)) -> Result<(), String> {
        if self.couche.as_ref().is_some_and(|s| s.taille == taille) {
            return Ok(());
        }
        for ancienne in [self.fond.take(), self.couche.take(), self.champ_tex.take()].into_iter().flatten() {
            unsafe {
                self.gl.delete_framebuffer(ancienne.fbo);
                self.gl.delete_texture(ancienne.texture);
            }
        }
        self.fond = Some(Surface::nouvelle(&self.gl, glow::RGBA8, taille)?);
        self.couche = Some(Surface::nouvelle(&self.gl, glow::RGBA8, taille)?);
        self.champ_tex = Some(Surface::nouvelle(&self.gl, glow::R16F, ((taille.0 / REDUCTION_CHAMP).max(16), (taille.1 / REDUCTION_CHAMP).max(9)))?);
        Ok(())
    }

    /// Dessine l'image de l'instant `t` dans `cible` (None = la fenetre).
    pub fn dessiner(&mut self, cible: Option<glow::Framebuffer>, taille: (u32, u32), p: &Valeurs, table: &Table, t: f64) -> Result<(), String> {
        self.surfaces(taille)?;
        self.horloge.avancer(t, p);
        let (gl, logo) = (&self.gl, self.logo_info);
        let (fond, couche, champ_tex) = (self.fond.as_ref().unwrap(), self.couche.as_ref().unwrap(), self.champ_tex.as_ref().unwrap());
        unsafe {
            gl.disable(glow::BLEND);
            gl.disable(glow::DEPTH_TEST);
            if let Some(u) = uniforms::champ(p, &self.horloge, table, taille) {
                self.champ.preparer(gl, &u);
                self.champ.passe(gl, Some(champ_tex.fbo), champ_tex.taille);
            }
            // Toutes les textures de la scene d'un coup, juste avant ses passes : aucune unite ne garde celle d'une passe annexe (#330).
            for (unite, tex) in [(0, self.noir), (1, self.logo), (2, self.noir), (3, self.noir), (5, self.noir), (6, self.noir), (7, champ_tex.texture), (8, self.noir)] {
                lier(gl, unite, tex);
            }
            self.scene.preparer(gl, &uniforms::scene(p, &self.horloge, logo, taille));
            for (nom, unite) in [("u_video", 0), ("u_logo", 1), ("u_text_rank", 2), ("u_fill", 3), ("u_sto_tile", 5), ("u_rd_tex", 6), ("u_sto_ftex", 7), ("u_logo_pre", 8)] {
                self.scene.unite(gl, nom, unite);
            }
            self.scene.poser(gl, "u_pass", &[0.0]);
            self.scene.passe(gl, Some(fond.fbo), taille);
            if logo.is_some() {
                self.scene.poser(gl, "u_pass", &[1.0]);
                self.scene.passe(gl, Some(couche.fbo), taille);
            } else {
                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(couche.fbo));
                gl.clear_color(0.0, 0.0, 0.0, 0.0);
                gl.clear(glow::COLOR_BUFFER_BIT);
            }
            for (unite, tex) in [(0, fond.texture), (1, couche.texture), (2, self.noir), (3, self.noir), (5, self.noir), (7, self.noir)] {
                lier(gl, unite, tex);
            }
            self.post.preparer(gl, &uniforms::post(p, &self.horloge, logo, taille, t));
            for (nom, unite) in [("u_scene", 0), ("u_logo", 1), ("u_holo_tex", 2), ("u_prev", 3), ("u_trans_tex", 5), ("u_foudre_tex", 7)] {
                self.post.unite(gl, nom, unite);
            }
            self.post.passe(gl, cible, taille);
            match gl.get_error() {
                glow::NO_ERROR => Ok(()),
                e => Err(format!("erreur OpenGL 0x{e:04x}")),
            }
        }
    }
}

impl Programme {
    unsafe fn nouveau(gl: &glow::Context, vert: &str, frag: &str, coins: glow::Buffer) -> Result<Programme, String> {
        unsafe {
            let id = gl.create_program()?;
            for (genre, source) in [(glow::VERTEX_SHADER, vert), (glow::FRAGMENT_SHADER, frag)] {
                let s = gl.create_shader(genre)?;
                gl.shader_source(s, source);
                gl.compile_shader(s);
                if !gl.get_shader_compile_status(s) {
                    return Err(gl.get_shader_info_log(s));
                }
                gl.attach_shader(id, s);
                gl.delete_shader(s);
            }
            gl.link_program(id);
            if !gl.get_program_link_status(id) {
                return Err(gl.get_program_info_log(id));
            }
            let mut uniforms = HashMap::new();
            for i in 0..gl.get_active_uniforms(id) {
                if let Some(u) = gl.get_active_uniform(id, i)
                    && let Some(place) = gl.get_uniform_location(id, &u.name)
                {
                    uniforms.insert(u.name.trim_end_matches("[0]").to_string(), (place, u.utype));
                }
            }
            let vao = gl.create_vertex_array()?;
            gl.bind_vertex_array(Some(vao));
            gl.bind_buffer(glow::ARRAY_BUFFER, Some(coins));
            let place = gl.get_attrib_location(id, "in_pos").ok_or("attribut in_pos absent de quad.vert")?;
            gl.enable_vertex_attrib_array(place);
            gl.vertex_attrib_pointer_f32(place, 2, glow::FLOAT, false, 0, 0);
            Ok(Programme { id, vao, uniforms })
        }
    }

    unsafe fn preparer(&self, gl: &glow::Context, valeurs: &Uniforms) {
        unsafe {
            gl.use_program(Some(self.id));
            valeurs.iter().for_each(|(nom, v)| self.poser(gl, nom, v));
        }
    }

    /// Un uniform que le compilateur a elimine est ignore (comme `Renderer._set`).
    unsafe fn poser(&self, gl: &glow::Context, nom: &str, v: &[f32]) {
        let Some((place, genre)) = self.uniforms.get(nom) else { return };
        unsafe {
            match *genre {
                glow::FLOAT => gl.uniform_1_f32_slice(Some(place), v),
                glow::FLOAT_VEC2 => gl.uniform_2_f32_slice(Some(place), v),
                glow::FLOAT_VEC3 => gl.uniform_3_f32_slice(Some(place), v),
                glow::FLOAT_VEC4 => gl.uniform_4_f32_slice(Some(place), v),
                _ => gl.uniform_1_i32(Some(place), v[0] as i32),
            }
        }
    }

    unsafe fn unite(&self, gl: &glow::Context, nom: &str, unite: i32) {
        if let Some((place, _)) = self.uniforms.get(nom) {
            unsafe { gl.uniform_1_i32(Some(place), unite) }
        }
    }

    unsafe fn passe(&self, gl: &glow::Context, cible: Option<glow::Framebuffer>, taille: (u32, u32)) {
        unsafe {
            gl.bind_framebuffer(glow::FRAMEBUFFER, cible);
            gl.viewport(0, 0, taille.0 as i32, taille.1 as i32);
            gl.bind_vertex_array(Some(self.vao));
            gl.draw_arrays(glow::TRIANGLE_STRIP, 0, 4);
        }
    }
}

impl Surface {
    fn nouvelle(gl: &glow::Context, format: u32, taille: (u32, u32)) -> Result<Surface, String> {
        unsafe {
            let texture = texture(gl, format, taille, None)?;
            let fbo = gl.create_framebuffer()?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(fbo));
            gl.framebuffer_texture_2d(glow::FRAMEBUFFER, glow::COLOR_ATTACHMENT0, glow::TEXTURE_2D, Some(texture), 0);
            match gl.check_framebuffer_status(glow::FRAMEBUFFER) {
                glow::FRAMEBUFFER_COMPLETE => Ok(Surface { texture, fbo, taille }),
                e => Err(format!("surface de rendu incomplete (0x{e:04x})")),
            }
        }
    }
}

/// Surface hors ecran, pour comparer et mesurer.
pub struct HorsEcran(Surface);

impl HorsEcran {
    pub fn nouveau(gl: &glow::Context, taille: (u32, u32)) -> Result<HorsEcran, String> {
        Surface::nouvelle(gl, glow::RGBA8, taille).map(HorsEcran)
    }

    pub fn cible(&self) -> Option<glow::Framebuffer> {
        Some(self.0.fbo)
    }

    pub fn lire(&self, gl: &glow::Context) -> image::RgbImage {
        lire_pixels(gl, self.cible(), self.0.taille)
    }
}

/// Pixels RGB d'un tampon, premiere ligne = haut. Pour la fenetre : a appeler AVANT l'echange des tampons.
pub fn lire_pixels(gl: &glow::Context, tampon: Option<glow::Framebuffer>, (l, h): (u32, u32)) -> image::RgbImage {
    let mut octets = vec![0u8; (l * h * 3) as usize];
    unsafe {
        gl.bind_framebuffer(glow::FRAMEBUFFER, tampon);
        gl.read_pixels(0, 0, l as i32, h as i32, glow::RGB, glow::UNSIGNED_BYTE, glow::PixelPackData::Slice(Some(&mut octets)));
    }
    let mut img = image::RgbImage::from_raw(l, h, octets).expect("taille du tampon");
    image::imageops::flip_vertical_in_place(&mut img);
    img
}

unsafe fn lier(gl: &glow::Context, unite: u32, tex: glow::Texture) {
    unsafe {
        gl.active_texture(glow::TEXTURE0 + unite);
        gl.bind_texture(glow::TEXTURE_2D, Some(tex));
    }
}

/// Texture filtree en bilineaire, bords fixes ; laisse la texture liee.
unsafe fn texture(gl: &glow::Context, format: u32, (l, h): (u32, u32), donnees: Option<&[u8]>) -> Result<glow::Texture, String> {
    unsafe {
        let t = gl.create_texture()?;
        gl.active_texture(glow::TEXTURE0);
        gl.bind_texture(glow::TEXTURE_2D, Some(t));
        let (canaux, genre) = if format == glow::R16F { (glow::RED, glow::HALF_FLOAT) } else { (glow::RGBA, glow::UNSIGNED_BYTE) };
        gl.tex_image_2d(glow::TEXTURE_2D, 0, format as i32, l as i32, h as i32, 0, canaux, genre, glow::PixelUnpackData::Slice(donnees));
        for (reglage, valeur) in [
            (glow::TEXTURE_MIN_FILTER, glow::LINEAR),
            (glow::TEXTURE_MAG_FILTER, glow::LINEAR),
            (glow::TEXTURE_WRAP_S, glow::CLAMP_TO_EDGE),
            (glow::TEXTURE_WRAP_T, glow::CLAMP_TO_EDGE),
        ] {
            gl.tex_parameter_i32(glow::TEXTURE_2D, reglage, valeur as i32);
        }
        Ok(t)
    }
}
