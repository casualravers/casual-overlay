#version 330
// Fond Live : spectre en barres ou en courbe (#501), onde (#510). Spectre : une rangee de hauteurs (0..1) par colonne, meme dessin que showfreqs + drawgrid.
// Rangee 0 de l'image = haut, comme une image video.
uniform sampler2D u_data;
uniform vec2 u_size;
uniform int u_cols;
uniform int u_line;          // 0 = barres, 1 = courbe, 2 = onde (une rangee de demi-hauteurs par trait empile)
uniform float u_gap;         // separateur noir a gauche de chaque barre, en pixels
uniform float u_half;        // demi-epaisseur de la courbe, en pixels
uniform vec3 u_ink;
uniform vec3 u_bg;
uniform float u_alpha;       // part de la couleur gardee sur un fond qui n'est pas noir (colorkey)
uniform int u_neon;          // look Neon (#511) : barres arrondies, lueur, trait de crete (rangee 1), voisines la plus haute et la plus basse (2, 3)
uniform float u_px;          // un pixel d'une image de 720 lignes
out vec4 frag;

const float GLOW = 9.0;      // portee de la lueur, en pixels de 720 lignes ; elle s'eteint a 2,3 fois cette distance

float height_at(int c) {
    return texelFetch(u_data, ivec2(clamp(c, 0, u_cols - 1), 0), 0).r * (u_size.y - 1.0) + 1.0;       // un pixel au moins, comme showfreqs
}

float bars(vec2 p, float cell) {
    int c0 = int(floor((p.x - 0.5) / cell));
    float sum = 0.0;
    for (int k = 0; k < 2; k++) {                      // un pixel touche au plus deux barres
        int c = c0 + k;
        if (c < 0 || c >= u_cols) continue;
        float a = max(p.x - 0.5, float(c) * cell + u_gap), b = min(p.x + 0.5, float(c + 1) * cell);
        sum += max(b - a, 0.0) * clamp(height_at(c) - p.y + 0.5, 0.0, 1.0);
    }
    return min(sum, 1.0);
}

float curve_dist(vec2 p, float cell, int reach) {
    int c = int(floor(p.x / cell - 0.5));
    float best = 1e9;
    for (int k = -reach; k <= reach; k++) {
        vec2 a = vec2((float(c + k) + 0.5) * cell, height_at(c + k)), b = vec2((float(c + k) + 1.5) * cell, height_at(c + k + 1));
        vec2 d = b - a;
        best = min(best, length(p - a - d * clamp(dot(p - a, d) / dot(d, d), 0.0, 1.0)));
    }
    return best;
}

float curve(vec2 p, float cell) {
    return clamp(u_half + 0.5 - curve_dist(p, cell, 1), 0.0, 1.0);
}

// Neon : la couverture du trait, la lueur autour (distance a la barre la plus proche, jamais un flou de toute l'image) et le trait de crete
float glow(float d) {
    return max(exp(-max(d, 0.0) / (GLOW * u_px)) - 0.1, 0.0) / 0.9;
}

vec3 neon(vec2 p, float cell) {
    int here = clamp(int(floor(p.x / cell)), 0, u_cols - 1);
    float hi = texelFetch(u_data, ivec2(here, 2), 0).r * u_size.y, lo = texelFetch(u_data, ivec2(here, 3), 0).r * u_size.y, far = 2.3 * GLOW * u_px + 2.0;
    int reach = int(min(ceil(2.3 * GLOW * u_px / cell), 6.0));
    if (u_line == 1) {
        if (p.y > hi + far || p.y < lo - far) return vec3(0.0);
        float d = curve_dist(p, cell, max(reach, 1));
        return vec3(clamp(u_half + 0.5 - d, 0.0, 1.0), glow(d - u_half), 0.0);
    }
    float wide = cell - u_gap, r = wide >= 4.0 ? 0.5 * wide : 0.0;         // barre trop fine pour un arrondi : droite, sans scintillement
    int c0 = here;
    if (p.y > hi + far) reach = 0;                      // au-dessus de tout : seulement le trait de crete
    else if (p.y < lo - far) reach = 1;                 // entre deux barres hautes : seules les voisines comptent
    float best = 1e9, cap = 0.0;
    for (int k = -reach; k <= reach; k++) {
        int c = c0 + k;
        if (c < 0 || c >= u_cols) continue;
        float x = float(c) * cell + u_gap + 0.5 * wide, top = max(height_at(c), r);
        vec2 q = vec2(abs(p.x - x) - 0.5 * wide + r, p.y - top + r);       // le bas de la barre sort de l'image
        best = min(best, length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r);
        if (k == 0) {
            float peak = texelFetch(u_data, ivec2(c, 1), 0).r;
            float y = peak * (u_size.y - 1.0) + 1.0 + 3.0 * u_px;
            cap = peak > 0.01 ? clamp(0.5 * wide - abs(p.x - x) + 0.5, 0.0, 1.0) * clamp(u_px + 0.5 - abs(p.y - y), 0.0, 1.0) : 0.0;
        }
    }
    float body = r > 0.0 ? clamp(0.5 - best, 0.0, 1.0) : bars(p, cell);
    return vec3(body, glow(best), cap);
}

float wave(vec2 p, float cell) {
    int c = clamp(int(floor(p.x / cell)), 0, u_cols - 1), rows = textureSize(u_data, 0).y;
    float d = abs(p.y - 0.5 * u_size.y), sum = 0.0;
    for (int k = 0; k < rows; k++) sum += clamp(max(texelFetch(u_data, ivec2(c, k), 0).r * 0.5 * u_size.y, 0.5) - d + 0.5, 0.0, 1.0);
    return sum / float(rows);
}

void main() {
    vec2 p = vec2(gl_FragCoord.x, u_size.y - gl_FragCoord.y);      // y depuis le bas de l'image affichee
    float cell = u_size.x / float(u_cols);
    if (u_neon == 1) {
        vec3 n = neon(p, cell);
        vec3 col = u_bg + u_ink * 0.5 * n.y * (1.0 - n.x);
        col = mix(col, u_ink, n.x);
        frag = vec4(mix(min(col, 1.0), mix(u_ink, vec3(1.0), 0.75), n.z), 1.0);
        return;
    }
    float cov = u_line == 2 ? wave(p, cell) : u_line == 1 ? curve(p, cell) : bars(p, cell);
    if (u_line == 2 && u_bg != vec3(0.0)) {            // onde sur un fond de couleur : le colorkey d'audio2wave juge la couleur deja assombrie
        vec3 c = u_ink * cov;
        frag = vec4(mix(u_bg, c, clamp((length(c) / sqrt(3.0) - 0.03) / 0.15, 0.0, 1.0)), 1.0);
        return;
    }
    frag = vec4(mix(u_bg, u_ink, cov * u_alpha), 1.0);
}