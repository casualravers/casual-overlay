#version 330

// Plantage d'un motif deja forme (labyrinthe, issue #321) : une passe par image, avant les pas de la simulation. Les cellules qui viennent de passer de
// eteintes a vivantes (la part de vide `gone` de rd_zone.frag franchit u_thr vers le bas entre l'image d'avant et celle-ci) prennent l'etat de la tuile
// mure de leur forme (atlas de engine/plant.py, 5 formes cote a cote), lue aux coordonnees de la cellule (repliees par la symetrie, decalees par u_offset,
// modulo la tuile) ; les autres cellules sont recopiees telles quelles. `etat = mix(etat, tuile, u_amount)`.
uniform sampler2D u_state;     // etat de la simulation : (U, V), ou (W = 1 - U, V) en demi-precision (u_w = 1)
uniform sampler2D u_gone;      // carte de cette image : (gone, forme / 2, coordonnees repliees x, y)
uniform sampler2D u_gone_prev; // carte de l'image d'avant (seul .r sert)
uniform sampler2D u_atlas;     // formes cote a cote, RG = (U, V) murs, lues avec texelFetch
uniform vec2 u_grid;           // taille de la grille, en cellules
uniform ivec2 u_offset;        // decalage de lecture de la tuile (core.plant.plant_offset)
uniform float u_amount;        // bg_rd_instant : 0 = rien, 1 = tuile entiere
uniform float u_thr;           // core.plant.PLANT_THR
uniform int u_w;               // 1 = l'etat stocke W = 1 - U
uniform int u_tile;            // cote d'une tuile (core.plant.TILE)
uniform int u_stops;           // nombre de formes

in vec2 v_uv;
out vec4 f_color;

void main() {
    vec2 c = texture(u_state, v_uv).rg;
    vec4 g = texture(u_gone, v_uv);
    float gp = texture(u_gone_prev, v_uv).r;
    if (gp >= u_thr && g.r < u_thr) {
        int stop = clamp(int(floor(g.g * float(u_stops - 1) + 0.5)), 0, u_stops - 1);    // forme normalisee (0..1 sur les formes) -> indice de la tuile
        ivec2 cell = ivec2(floor(fract(g.ba) * u_grid)) + u_offset;
        cell = ((cell % u_tile) + u_tile) % u_tile;
        vec2 t = texelFetch(u_atlas, ivec2(cell.x + stop * u_tile, cell.y), 0).rg;
        if (u_w > 0) {
            t.r = 1.0 - t.r;
        }
        c = mix(c, t, u_amount);
    }
    f_color = vec4(c, 0.0, 1.0);
}
