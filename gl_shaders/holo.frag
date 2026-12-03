#version 330

// Passe "champ holographique", a BASSE resolution (1/4 de l'ecran) : transforme la distance au contour du sujet (jump flooding, holo_jfa.frag)
// en champ lu par le post-traitement. Pour chaque texel elle ecrit
//     r = v  : 1 contre le sujet, 0 a la portee (core.holo.halo_v)
//     g, b   : direction (unitaire, espace uv) qui pointe vers le sujet
//     a      : densite locale du logo (0 hors du logo, 1 en plein dedans)
// Les anneaux sont des COPIES DU CONTOUR (distance exacte) pres du sujet et s'arrondissent doucement vers un cercle loin de lui
// (core.holo.ring_distance) : le halo garde la forme du sujet (texte, video, logo, plusieurs formes) au lieu d'un ovale centre.
// Memes formules que core/holo.py (ROUND_START / ROUND_END / CIRC_K / CURVE).

uniform sampler2D u_logo;       // couche logo (rgba), mipmaps construites (densite locale `own`)
uniform sampler2D u_state;      // jump flooding termine : RG = position (uv) de la graine la plus proche, (-1, -1) si aucune
uniform vec2  u_res;            // taille de l'ecran en pixels (pas celle de cette passe)
uniform vec4  u_holo_shape;     // x = portee (hauteurs d'ecran), y = rayon du cercle de l'arrondi, z = 1 si l'arrondi est actif
uniform vec2  u_holo_center;    // centre du logo (uv, origine bas gauche) : centre du cercle de l'arrondi
uniform float u_holo_lod0;      // log2(hauteur de l'ecran / 720)
uniform vec4  u_ola;            // vague de lettres (comme scene.frag) : x = 1 si active, y = tau, z = duree, w = fondu ; le halo suit le fondu des lettres
uniform vec4  u_ola_x;          // x, largeur (uv) du texte a l'ecran ; z, w = rang 0 et rang 1 dans la texture du texte (position horizontale, 0..1)
float ola_alpha(float rank, float tau, float dur, float fade) {   // meme formule que scene.frag / core.textfx.ola_alpha
    float half_ = 0.5 * dur;
    float fd = min(max(fade, 0.02), half_);
    if (tau < 0.0 || tau >= dur) {
        return 1.0;
    }
    float span = half_ - fd;
    if (tau < half_) {
        float s0 = rank * span;
        return 1.0 - smoothstep(s0, s0 + fd, tau);
    }
    float s1 = half_ + rank * span;
    return smoothstep(s1, s1 + fd, tau);
}
uniform vec2  u_holo_wobble;   // x = irregularite des anneaux (0..3 ; 0 = anneaux parfaits, comme avant), y = temps du bruit (integre cote CPU)

in vec2 v_uv;
out vec4 f_color;

const float ROUND_START = 0.2;
const float ROUND_END = 2.7;
const float CIRC_K = 0.9;
const float CURVE = 1.0;
// Irregularites des anneaux (#256, #263) : memes valeurs que core.holo (WOBBLE_*)
const float WOBBLE_AMP = 0.11;
const float WOBBLE_FREQ = 4.0;
const float WOBBLE_RING_K = 9.0;
const float WOBBLE_MAX = 3.0;
const float WOBBLE_EXTRA = 2.0;
const float WOBBLE_WARP = 0.9;
const float WOBBLE_FLOW = 0.9;
const float WOBBLE_FAR = 0.12;
const vec2  WOBBLE_NEAR = vec2(0.80, 0.97);

float wob_hash(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.zyx + 31.32);
    return fract((p.x + p.y) * p.z);
}

float wob_noise(vec3 p) {                                   // bruit de valeur 3D, 0..1
    vec3 i = floor(p);
    vec3 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = mix(mix(wob_hash(i), wob_hash(i + vec3(1, 0, 0)), f.x), mix(wob_hash(i + vec3(0, 1, 0)), wob_hash(i + vec3(1, 1, 0)), f.x), f.y);
    float b = mix(mix(wob_hash(i + vec3(0, 0, 1)), wob_hash(i + vec3(1, 0, 1)), f.x), mix(wob_hash(i + vec3(0, 1, 1)), wob_hash(i + vec3(1, 1, 1)), f.x), f.y);
    return mix(a, b, f.z);
}

void main() {
    float aspect = u_res.x / u_res.y;
    vec2 s = texture(u_state, v_uv).xy;
    // Densite locale du logo (flou d'environ 10 px a 720 p) a la vraie position: sert a eteindre la lumiere et la deformation DANS le logo
    // (les trous d'un logo a traits fins, sinon, laisseraient voir le halo au travers et le rendraient illisible).
    float own = textureLod(u_logo, v_uv, max(u_holo_lod0 + 3.8, 0.0)).a;
    if (s.x < 0.0) {                                        // aucune graine (couche vide) : pas de halo
        f_color = vec4(0.0, 0.0, 0.0, own);
        return;
    }
    vec2 dv = (s - v_uv) * vec2(aspect, 1.0);               // vers le sujet, en hauteurs d'ecran
    float d = length(dv);
    float dmax = max(u_holo_shape.x, 0.001);
    float w = smoothstep(ROUND_START * dmax, ROUND_END * dmax, d) * u_holo_shape.z;
    float dcirc = max(length((v_uv - u_holo_center) * vec2(aspect, 1.0)) - u_holo_shape.y, 0.0);
    float sd = d * (1.0 - w) + CIRC_K * w * dcirc;
    float v = pow(1.0 - clamp(sd / dmax, 0.0, 1.0), CURVE);
    if (u_holo_wobble.x > 0.0) {
        // Irregularites (#256, #263) : v sur le 3e axe du bruit = chaque anneau a sa propre deformation (core.holo.wobble_v / wobble_amp). Le temps avance CE 3e axe
        // (v decroit vers la portee) : les irregularites passent d'un anneau au suivant, VERS L'EXTERIEUR, comme une onde le long d'un drapeau ; plus de glissement fixe
        // a l'ecran. Jusqu'a l'irregularite 1 c'est #256 ; de 1 a 3 (e de 0 a 1) : deformation du domaine (marbrure, tourbillons), seconde octave, amplitude croissante.
        float amount = clamp(u_holo_wobble.x, 0.0, WOBBLE_MAX);
        float e = clamp((amount - 1.0) * 0.5, 0.0, 1.0);
        float z = v * WOBBLE_RING_K + WOBBLE_FLOW * u_holo_wobble.y;
        vec2 q = v_uv * vec2(aspect, 1.0) * WOBBLE_FREQ;
        if (e > 0.0) {
            vec2 wq = vec2(wob_noise(vec3(q * 0.5, z * 0.5 + 3.1)), wob_noise(vec3(q * 0.5 + 7.7, z * 0.5 + 11.3))) * 2.0 - 1.0;
            q += WOBBLE_WARP * e * wq;
        }
        float n = 2.0 * wob_noise(vec3(q, z)) - 1.0;
        if (e > 0.0) {
            float n2 = 2.0 * wob_noise(vec3(q * 2.0 + 5.3, z * 2.0 + 1.7)) - 1.0;
            n = (n + 0.5 * e * n2) / (1.0 + 0.5 * e);
        }
        float m = smoothstep(0.0, WOBBLE_FAR, v) * (1.0 - smoothstep(WOBBLE_NEAR.x, WOBBLE_NEAR.y, v));
        v = clamp(v + WOBBLE_AMP * (min(amount, 1.0) + WOBBLE_EXTRA * e) * m * n, 0.0, 1.0);
    }
    // Vague de lettres (#199) : le halo d'une lettre suit son fondu. Sans cela il apparaissait d'un coup des que l'alpha de la lettre passait le seuil
    // des graines (holo_jfa.frag) et disparaissait de meme : il clignotait lettre par lettre et cachait la vague. Le rang se lit a la position du PIXEL
    // (rang = position gauche -> droite entre la premiere et la derniere lettre), pas a celle de sa graine la plus proche (#311) : une lettre encore pale
    // qui passait le seuil des graines volait d'un coup les pixels de sa voisine deja allumee, attenuee selon SON rang (presque zero) : le halo clignotait.
    if (u_ola.x > 0.5) {
        float rank = clamp(((v_uv.x - u_ola_x.x) / max(u_ola_x.y, 0.0001) + 0.5 - u_ola_x.z) / max(u_ola_x.w - u_ola_x.z, 0.0001), 0.0, 1.0);
        v *= ola_alpha(rank, u_ola.y, u_ola.z, u_ola.w);
    }
    vec2 g = d > 0.0001 ? vec2(dv.x * aspect, dv.y) / d : vec2(0.0);   // direction du gradient de v dans l'espace uv (v croit vers le sujet)
    f_color = vec4(v, g, own);
}
