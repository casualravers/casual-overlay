#version 330
// Fond Live : spectre en barres ou en courbe (#501). Une rangee de hauteurs (0..1) par colonne, meme dessin que showfreqs + drawgrid.
// Rangee 0 de l'image = haut, comme une image video.
uniform sampler2D u_data;
uniform vec2 u_size;
uniform int u_cols;
uniform int u_line;          // 0 = barres, 1 = courbe
uniform float u_gap;         // separateur noir a gauche de chaque barre, en pixels
uniform float u_half;        // demi-epaisseur de la courbe, en pixels
uniform vec3 u_ink;
uniform vec3 u_bg;
uniform float u_alpha;       // part de la couleur gardee sur un fond qui n'est pas noir (colorkey)
out vec4 frag;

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

float curve(vec2 p, float cell) {
    int c = int(floor(p.x / cell - 0.5));
    float best = 1e9;
    for (int k = -1; k <= 1; k++) {
        vec2 a = vec2((float(c + k) + 0.5) * cell, height_at(c + k)), b = vec2((float(c + k) + 1.5) * cell, height_at(c + k + 1));
        vec2 d = b - a;
        best = min(best, length(p - a - d * clamp(dot(p - a, d) / dot(d, d), 0.0, 1.0)));
    }
    return clamp(u_half + 0.5 - best, 0.0, 1.0);
}

void main() {
    vec2 p = vec2(gl_FragCoord.x, u_size.y - gl_FragCoord.y);      // y depuis le bas de l'image affichee
    float cell = u_size.x / float(u_cols);
    float cov = u_line == 1 ? curve(p, cell) : bars(p, cell);
    frag = vec4(mix(u_bg, u_ink, cov * u_alpha), 1.0);
}