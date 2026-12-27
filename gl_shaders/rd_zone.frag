#version 330

// Carte de forme de la palette « labyrinthe » : (F, K) par cellule de la grille, calculee UNE fois par image (rd_step.frag la lit a chaque
// pas). Chemin points (0) -> lignes (1) -> taches (2), bruit lent qui derive, replie par la symetrie de colonisation ; la Liberte y ajoute un
// bruit non replie. La recalculer a chaque pas coutait jusqu'a +11 ms par image (rotation, 24 pas, Intel UHD 605).
uniform float u_mix;           // variete des zones
uniform float u_base;          // forme de base (0..2)
uniform float u_zone_t;        // temps de derive integre
uniform vec2 u_fk3[3];         // (F, K) de SPOTS, MAZE, BLOB
uniform vec2 u_zone_cells;     // reseau periodique du bruit des zones (cellules sur la grille)
uniform int u_sym;             // 0 aucune, 1 miroir gauche-droite, 2 miroir haut-bas, 3 quatre quadrants, 4 rotation
uniform int u_branches;        // branches de la rotation
uniform float u_free;          // liberte 0..1
uniform float u_aspect;        // largeur / hauteur de la grille (rotation ronde a l'ecran)
uniform float u_free_zone;     // part du bruit non replie des zones a liberte 1
uniform float u_void;          // zones vides et denses (0 = aucune)
uniform vec2 u_void_fk;        // (F, K) d'une zone vide : le motif s'y eteint
uniform vec2 u_void_cells;     // reseau periodique du bruit des vides
uniform float u_void_thr;      // seuil du bruit au-dela duquel la zone est vide
uniform float u_void_edge;     // demi-largeur de la transition
uniform float u_dense_thr;     // sous ce niveau de bruit, zone dense
uniform float u_dense_pull;    // part de la forme tiree vers les taches dans une zone dense
uniform float u_void_t;        // temps de derive des vides
// Masque d'expansion (#178) : formules de core/reaction.py (mask_value), preparees cote Python (mask_uniforms)
uniform int u_mask;            // 0 aucun, 1 cercles, 2 bandes, 3 degrade, 4 bruit
uniform float u_mask_count;    // nombre de zones
uniform float u_mask_size;     // part de l'image ou la matiere vit
uniform vec2 u_mask_rot;       // (cos, sin) de l'angle
uniform float u_mask_edge;     // demi-largeur du bord
uniform float u_mask_r;        // rayon des cercles (unites de maille)
uniform float u_mask_thr;      // seuil du bruit
uniform vec2 u_mask_cells;     // reseau periodique du bruit
uniform int u_mask_invert;
uniform float u_mask_t;        // derive
uniform float u_mask_salt;     // decalage des indices de cellule (hache(0, 0) = 0)
// Densite variable (#160) : formules de core/reaction.py (dens_value), preparees cote Python (dens_uniforms) ; le canal B de la carte = facteur de diffusion ds
uniform int u_dens;            // 0 aucune, 1 aimant, 2 zones
uniform float u_dens_amount;   // (1 - ds mini) x intensite
uniform float u_dens_r;        // rayon d'un foyer (hauteur = 1)
uniform int u_dens_n;          // nombre de foyers
uniform vec2 u_dens_pts[4];    // foyers (0..1)
uniform vec2 u_dens_cells;     // reseau periodique des zones
uniform float u_dens_t;        // derive des zones
uniform float u_dens_salt;
// Redessin continu (#532) : formules de core/reaction.py (wave_value), preparees cote Python (redraw_uniforms).
uniform int u_wave;            // 1 = une bande traverse l'image
uniform vec2 u_wave_dir;       // sens de la bande (cos, sin)
uniform float u_wave_front;    // position du front
uniform vec2 u_wave_len;       // longueur effacee, longueur semee derriere
uniform float u_wave_edge;
uniform vec3 u_wave_wobble;    // ondulation du front : amplitude, pulsation, phase
uniform vec2 u_wave_fk;        // (F, K) dans la bande
uniform float u_living;        // part du regime Living 0..1
uniform vec2 u_living_fk[2];   // (F, K) de Living a la forme 0 et 1
uniform vec2 u_sow;            // semis de la bascule vers Living : tirages concernes par cette image
uniform float u_sow_grid;      // mailles du semis par hauteur d'image
uniform float u_sow_radius;    // rayon d'un germe, en mailles
uniform float u_sow_share;     // part des mailles semees par la bande
uniform float u_sow_salt;
uniform float u_sow_jitter;    // decalage du semis par la Liberte (hauteur = 1)

in vec2 v_uv;
layout(location = 0) out vec4 f_color;                      // (F, K)
layout(location = 1) out vec2 f_ds;                         // facteur de diffusion (#160), V minimal pose par le semis (#532)
layout(location = 2) out vec4 f_gone;                       // (gone, forme / 2, coordonnees repliees) : lu par rd_plant.frag (#321) ; ignore sans 3e attachement

float zhash(vec2 c) {                                       // hachage sans sin
    vec3 p3 = fract(vec3(c.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

float pnoise(vec2 q, vec2 cells) {                          // bruit de valeur periodique (indices modulo cells : la grille boucle)
    vec2 i = floor(q);
    vec2 f = fract(q);
    f = f * f * (3.0 - 2.0 * f);
    vec2 i0 = mod(i, cells);
    vec2 i1 = mod(i + 1.0, cells);
    return mix(mix(zhash(i0), zhash(vec2(i1.x, i0.y)), f.x), mix(zhash(vec2(i0.x, i1.y)), zhash(i1), f.x), f.y);
}

float pnoise_salt(vec2 q, vec2 cells, float salt) {         // pnoise dont les cellules sont decalees (le masque : un reseau de 2 cellules n'est pas plat)
    vec2 i = floor(q);
    vec2 f = fract(q);
    f = f * f * (3.0 - 2.0 * f);
    vec2 i0 = mod(i, cells) + salt;
    vec2 i1 = mod(i + 1.0, cells) + salt;
    return mix(mix(zhash(i0), zhash(vec2(i1.x, i0.y)), f.x), mix(zhash(vec2(i0.x, i1.y)), zhash(i1), f.x), f.y);
}

float zone_noise(vec2 uv) {                                // 0..1, deux octaves, derive dans le temps
    vec2 q = uv * u_zone_cells + vec2(u_zone_t, 0.37 * u_zone_t);
    return 0.65 * pnoise(q, u_zone_cells) + 0.35 * pnoise(q * 2.0 + 5.2, u_zone_cells * 2.0);
}

float void_noise(vec2 uv) {                                  // 0..1, deux octaves, grandes zones qui derivent (autre graine que les formes)
    vec2 q = uv * u_void_cells + vec2(u_void_t + 7.3, -0.6 * u_void_t + 2.9);
    return 0.7 * pnoise(q, u_void_cells) + 0.3 * pnoise(q * 2.0 + 1.7, u_void_cells * 2.0);
}

vec2 fold(vec2 uv) {                                         // coordonnees des zones repliees par la symetrie choisie
    if (u_sym == 1 || u_sym == 3) {
        uv.x = 0.5 - abs(uv.x - 0.5);
    }
    if (u_sym == 2 || u_sym == 3) {
        uv.y = 0.5 - abs(uv.y - 0.5);
    }
    if (u_sym == 4) {
        vec2 d = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.5);  // repere isotrope centre
        float sector = 6.2831853 / float(max(u_branches, 2));
        float a = mod(atan(d.y, d.x), sector);
        a = min(a, sector - a);                               // miroir dans le secteur : pas de couture entre deux branches
        float r = length(d);
        uv = vec2(0.5 + r * cos(a) / u_aspect, 0.5 + r * sin(a));
    }
    return uv;
}

float mask_at(vec2 uv) {                                     // 1 = la matiere vit, 0 = eteinte (bord progressif)
    vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.5);      // repere isotrope centre
    vec2 r = vec2(p.x * u_mask_rot.x + p.y * u_mask_rot.y, -p.x * u_mask_rot.y + p.y * u_mask_rot.x);
    float f;
    if (u_mask == 4) {
        vec2 q = vec2(r.x / u_aspect + 0.5, r.y + 0.5) * u_mask_cells + vec2(u_mask_t + 3.1, -0.6 * u_mask_t + 1.3);
        float n = 0.7 * pnoise_salt(q, u_mask_cells, u_mask_salt) + 0.3 * pnoise_salt(q * 2.0 + 1.7, u_mask_cells * 2.0, u_mask_salt);
        f = u_mask_thr - n;
    } else {
        vec2 q = r * u_mask_count + vec2(u_mask_t, 0.6 * u_mask_t);
        vec2 c = q - floor(q);
        if (u_mask == 1) {
            f = u_mask_r - length(c - 0.5);
        } else if (u_mask == 2) {
            f = u_mask_size * 0.5 - abs(c.x - 0.5);
        } else {
            f = u_mask_size - abs(c.x * 2.0 - 1.0);
        }
    }
    float m = smoothstep(-u_mask_edge, u_mask_edge, f);
    return u_mask_invert != 0 ? 1.0 - m : m;
}

float dens_at(vec2 uv) {                                     // 0..1, 1 = le plus serre
    if (u_dens == 1) {
        float best = 0.0;
        for (int i = 0; i < 4; i++) {
            if (i >= u_dens_n) {
                break;
            }
            vec2 d = uv - u_dens_pts[i];
            d -= floor(d + 0.5);                              // tore : la grille boucle
            d.x *= u_aspect;
            best = max(best, 1.0 - smoothstep(0.0, u_dens_r, length(d)));
        }
        return best;
    }
    vec2 q = uv * u_dens_cells + vec2(u_dens_t + 5.7, -0.6 * u_dens_t + 2.3);
    float n = 0.7 * pnoise_salt(q, u_dens_cells, u_dens_salt) + 0.3 * pnoise_salt(q * 2.0 + 1.7, u_dens_cells * 2.0, u_dens_salt);
    return smoothstep(0.35, 0.8, n);
}

float sow_at(vec2 p, bool trail) {                           // V d'un semis en mailles decalees au hasard ; `p` : repere isotrope replie, donc symetrique
    vec2 g = p * u_sow_grid;
    vec2 c0 = floor(g);
    float v = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 c = c0 + vec2(float(i), float(j));
            vec2 k = c + 211.0 + 37.0 * u_sow_salt;
            float h = zhash(k + 5.0);
            if ((trail && h < u_sow_share) || (h >= u_sow.x && h < u_sow.y)) {
                float r = length(g - c - vec2(zhash(k), zhash(k + 59.0))) / u_sow_radius;
                if (r <= 2.0) {
                    v = max(v, 0.4 * exp(-0.6931472 * r * r));       // germe doux (core.reaction.seed_value)
                }
            }
        }
    }
    return v;
}

void main() {
    float z = 2.0 * zone_noise(fold(v_uv)) - 1.0;
    if (u_sym > 0) {
        z += u_free * u_free_zone * (2.0 * zone_noise(v_uv + vec2(0.31, 0.17)) - 1.0);
    }
    float s = clamp(u_base + u_mix * z, 0.0, 2.0);
    float gone = 0.0;                                         // part de vide de la cellule
    if (u_void > 0.0) {
        float n = void_noise(fold(v_uv));
        if (u_sym > 0) {
            n += u_free * u_free_zone * (void_noise(v_uv + vec2(0.41, 0.23)) - 0.5);
        }
        gone = smoothstep(u_void_thr - u_void_edge, u_void_thr + u_void_edge, n);
        float dense = 1.0 - smoothstep(u_dense_thr - u_void_edge, u_dense_thr + u_void_edge, n);
        s = mix(s, 2.0, u_dense_pull * dense);
    }
    if (u_mask > 0) {
        gone = 1.0 - (1.0 - gone) * mask_at(fold(v_uv));        // le masque et le Vide cohabitent : une cellule est eteinte si l'un des deux l'eteint
    }
    vec2 fk = s <= 1.0 ? mix(u_fk3[0], u_fk3[1], s) : mix(u_fk3[1], u_fk3[2], s - 1.0);
    if (u_living > 0.0) {
        fk = mix(fk, mix(u_living_fk[0], u_living_fk[1], min(s, 1.0)), u_living);
    }
    fk = mix(fk, u_void_fk, gone);
    float sown = 0.0;
    if (u_wave > 0 || u_sow.y > u_sow.x) {
        vec2 p = (fold(v_uv) - 0.5) * vec2(u_aspect, 1.0);
        bool trail = false;
        if (u_wave > 0) {
            float side = p.y * u_wave_dir.x - p.x * u_wave_dir.y;
            float behind = u_wave_front + u_wave_wobble.x * sin(side * u_wave_wobble.y + u_wave_wobble.z) - dot(p, u_wave_dir);
            fk = mix(fk, u_wave_fk, smoothstep(0.0, u_wave_edge, behind) * (1.0 - smoothstep(u_wave_len.x, u_wave_len.x + u_wave_edge, behind)));
            trail = behind >= u_wave_len.x && behind <= u_wave_len.x + u_wave_len.y;
        }
        if (trail || u_sow.y > u_sow.x) {
            if (u_sym > 0 && u_free > 0.0) {                  // la Liberte decale chaque copie du semis, comme pour les germes des kicks
                p += u_free * u_sow_jitter * (2.0 * vec2(pnoise(v_uv * 6.0, vec2(6.0)), pnoise(v_uv * 6.0 + 2.5, vec2(6.0))) - 1.0);
            }
            sown = sow_at(p, trail) * (1.0 - gone);
        }
    }
    float ds = 1.0;                                           // facteur de diffusion (rd_step.frag : lap *= ds) ; exactement 1 sans densite
    if (u_dens > 0) {
        ds = 1.0 - u_dens_amount * dens_at(fold(v_uv));
    }
    f_color = vec4(fk, 0.0, 1.0);
    f_ds = vec2(ds, sown);
    f_gone = vec4(gone, s * 0.5, fold(v_uv));
}
