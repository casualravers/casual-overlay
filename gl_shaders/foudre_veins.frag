#version 330

// Foudre, style Veins (#399) : des veines procedurales plein ecran. Un champ de bruit (somme de sinus) deforme par lui-meme ; ses CRETES donnent les veines, une
// palette irisee les colore (la teinte court avec la distance au centre du logo et le temps). Pas de graphe : le cout est celui d'un shader plein ecran (pleine resolution depuis #413).
// Meme sortie que foudre.frag (coeur blanc + corps colore) : post.frag compose le resultat comme les autres styles.
uniform float u_aspect;
uniform float u_time;
uniform float u_reveal;     // 0..1 : etendue et force des veines (l'energie de la musique, lissee)
uniform float u_bass;
uniform float u_high;
uniform float u_psy;
uniform vec3 u_color;
uniform vec2 u_center;      // centre du logo, repere de la foudre (centre de l'image = (0, 0), hauteur = 1, y vers le haut)
uniform vec2 u_pulse[8];    // ondes : (rayon, energie) ; le rayon part du centre du logo

in vec2 v_uv;
out vec4 frag;

float sines(vec2 p, float seed) {
    float s = 0.0;
    for (int k = 0; k < 6; k++) {
        float th = float(k) * 2.39996 + seed * 1.7;
        float f = 1.0 * pow(1.6, float(k)) + 0.5;
        s += pow(0.7, float(k)) * sin(f * (p.x * cos(th) + p.y * sin(th)) + float(k) * 1.3 + seed * 3.1);
    }
    return s * 0.5;
}

void main() {
    vec2 q = (v_uv - 0.5) * vec2(u_aspect, 1.0) - u_center;
    float t = u_time * 0.25;
    vec2 p = q * 3.2;
    vec2 w = vec2(sines(p + vec2(3.1 + t, t * 0.7), 1.0), sines(p + vec2(-t * 0.8, -2.2 + t), 2.0)) * (0.55 + 0.25 * u_bass);
    float n = sines(p + w, 3.0);
    // Traits fins a bord net (#413) : la veine est le zero du champ ; sa distance en pixels (n / fwidth(n)) donne un trait d'epaisseur constante, quel que soit le zoom.
    // Deux couches : les grandes veines, et un reseau plus fin (autre graine, deux fois plus serre) plus mince et plus discret.
    float dpx = abs(n) / max(fwidth(n), 1e-4);
    float n2 = sines(p * 2.1 + w * 1.4 + vec2(5.0, -t * 0.5), 4.0);
    float dpx2 = abs(n2) / max(fwidth(n2), 1e-4);
    float veins = max(1.0 - smoothstep(0.7, 2.0, dpx), 0.7 * (1.0 - smoothstep(0.5, 1.4, dpx2)));
    float soft = max(1.0 - smoothstep(1.0, 9.0, dpx), 0.5 * (1.0 - smoothstep(0.8, 5.0, dpx2))) * 0.35;
    float r = length(q);
    float reach = 0.30 + 0.95 * u_reveal;                                   // les veines couvrent de plus en plus l'ecran avec l'energie
    float mask = exp(-pow(r / reach, 2.0)) * smoothstep(0.0, 0.05, u_reveal);
    float pulse = 0.0;
    for (int k = 0; k < 8; k++) {
        float d = (r - u_pulse[k].x * 0.8) / 0.09;
        pulse += u_pulse[k].y * exp(-d * d);
    }
    float scint = 1.0 + 0.5 * u_high * (0.5 + 0.5 * sin(30.0 * u_time + 40.0 * n));
    float a = clamp(veins, 0.0, 1.0);
    float inten = (veins * (0.30 + 0.70 * u_reveal) + soft * u_reveal) * mask * (1.0 + 0.9 * pulse) * scint;
    float hue = n * 0.35 + r * 1.3 + u_time * 0.05 + u_bass * 0.15;
    vec3 col = mix(u_color, 0.5 + 0.5 * cos(6.2831853 * (hue + vec3(0.0, 0.33, 0.67))), u_psy);
    float core = a * a * a;
    frag = vec4(vec3(core) * 0.6 + col * a, 1.0) * inten;
}
