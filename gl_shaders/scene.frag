#version 330

// Passe 1, lancee DEUX fois (u_pass) : le fond (video etiree sur tout le cadre, ou motif) puis le logo
// seul avec son contour lumineux (alpha premultiplie), chacun dans son FBO. Orientation OpenGL (origine en bas).

uniform sampler2D u_video;      // rawvideo rgb24, PREMIERE ligne = haut de l'image
uniform sampler2D u_logo;       // rgba premultiplie, premiere ligne = haut
uniform vec2  u_res;            // taille du cadre en pixels
uniform float u_bg_px;          // cote d'un pixel calcule du fond, en pixels d'ecran (1 = pleine resolution ; 1.2, 1.5 : fond reduit, #523) : largeur des bords lisses
uniform vec4  u_video_crop;     // partie de u_video lue : decalage xy, part zw (0, 0, 1, 1 = toute l'image ; enregistrement vertical / carre = rognee au centre)
uniform vec4  u_logo_rect;      // centre x, centre y (origine HAUT gauche, 0..1), demi-largeur, demi-hauteur (uv)
uniform vec2  u_logo_cs;         // cos, sin de la rotation autour du centre (seuls les doodles pivotent ; sin = 0 : droit)
uniform float u_logo_on;        // 1 si un logo est charge
uniform float u_pass;           // 0 = couche fond (opaque), 1 = couche logo seule (rgba premultiplie)
uniform float u_logo_straight;  // 1 = texture en alpha droit (logo video): premultiplie ici
uniform float u_bass;           // 0..1
uniform float u_logo_opacity;   // 0..1
uniform float u_dissolve;       // dissolution en blocs d'un doodle : 0 = entier, 1 = disparu (0 pour le logo, #208)
uniform float u_glow;           // intensite du contour lumineux (0 = coupe)
uniform float u_glow_radius;    // multiplicateur du rayon du contour
uniform vec3  u_glow_color;

// Fond genere (u_bg_mode = 1): degrades qui defilent + damier qui bascule. Le mode "classic"
// reprend le visuel d'origine du banc de test (canaux R/V/B en dents de scie, damier de
// 80 px a 720 p); "duo" fait un degrade lisse entre deux couleurs.
uniform float u_bg_mode;       // 0 = video ffmpeg, 1 = motif
uniform float u_bg_palette;    // 0 = classic, 1 = duo, 2 = test (copie exacte du banc de test)
uniform float u_bg_frame;      // palette test: numero d'image (30 par seconde, comme SyntheticVideoStream)
uniform vec3  u_bg_c1;
uniform vec3  u_bg_c2;
uniform vec2  u_bg_phase;      // x = defilement cumule, y = nombre de bascules du damier
uniform float u_bg_tile;       // cote d'un carreau en pixels pour 720 px de haut
uniform float u_bg_checker;    // contraste du damier
uniform float u_bg_react;      // reaction au kick (flash)
uniform vec3  u_bg_hit;        // reactions du fond genere (#499, curseur x source x reaction generale) : x = zoom, y = contraste, z = lisere clair (Coral)
uniform float u_bg_hue;        // rotation de teinte, 0..1
uniform float u_bg_angle;      // direction du degrade duo, en degres
uniform float u_beat;          // enveloppe du kick 1 -> 0
// Palette stochastique (u_bg_palette = 3) : points ronds dont la densite dessine un champ qui bouge (halftone stochastique).
uniform vec4  u_sto;           // x = taille des points (px pour 720 px de haut), y = regularite, z = variation de taille, w = densite
uniform vec4  u_sto2;          // x = champ (0 bruit, 1 vagues, 2 degrade), y = inversion, z = arc-en-ciel, w = phase du scintillement
uniform float u_sto_soft;      // douceur 0..1 (#223) : naissance / mort des points en fondu de rayon
uniform float u_sto_levels;    // nombre de paliers de taille (#222) : 0 = rayon continu, 2 ou 3 = tailles fixes
uniform vec4  u_sto_tex;       // texture de la tache (#220) : x = 0 aucune / 1 onde / 2 pavage, y = finesse, z = contraste, w = 1 si une vague precedente reste a effacer
uniform vec4  u_sto_wave;      // onde : x = amplitude (px pour 720 px de haut), y = frequence (rad par px), z = phase (rad), w = demi-epaisseur des lignes (px)
uniform vec4  u_sto_sweep;     // pavage : x = age de la vague (s), y = duree du front (s), z = duree de croissance (s), w = cellules de la tuile par px (pour 720 px de haut)
uniform vec4  u_sto_off;       // pavage : decalage de lecture de la tuile, xy = vague courante, zw = vague precedente
uniform vec4  u_sto_front;     // front de la vague (#249, core.stotex.front_uniforms) : x = 0 droit / 1 radial / 2 organique, yz = origine (unites isotropes centrees), w = distance mini
uniform vec4  u_sto_front2;    // x = 1 / (distance maxi - mini), y = amplitude de l'irregularite, zw = decalage du bruit (par vague)
uniform vec2  u_sto_dir;       // direction du front droit : (cos, sin)
uniform vec4  u_sto_erase;     // vague d'effacement (#456) : x = 1 si active, y = vitesse relative du front, z = largeur du bord (part de la duree du front)
uniform vec4  u_sto_efront;    // front d'effacement : memes champs que u_sto_front
uniform vec4  u_sto_efront2;   // ... et u_sto_front2
uniform vec2  u_sto_edir;      // ... et u_sto_dir
uniform sampler2D u_sto_tile;  // tuile de reaction-diffusion du remplissage du texte (r = V, g = instant d'arrivee), repetee, partagee avec lui
uniform vec4  u_sto_border;   // xyz = couleur de la bordure, w = epaisseur en px pour 720 px de haut (#219 ; 0 = aucune)
uniform vec4  u_sto_au;        // x = basses, y = kick, z = nombre de kicks (deja multiplies par la reaction)
// Palette labyrinthe (u_bg_palette = 4) : etat d'une reaction-diffusion (r = U, g = V, grille en boucle, origine BAS gauche) lu trois
// fois avec un petit decalage chacune : trois couches colorees decalees, posees dans l'ordre sur le fond.
uniform sampler2D u_rd_tex;
uniform vec4  u_rd_crop;       // partie de la simulation lue : decalage xy, part zw (0, 0, 1, 1 = toute la grille ; enregistrement vertical / carre = rognee au centre, comme le fond video)
uniform vec4  u_rd;            // x = ecart des couches (fraction de la hauteur), y = demi-texel de la simulation (en hauteur)
uniform vec3  u_rd_c1;
uniform vec3  u_rd_c2;
uniform vec3  u_rd_c3;
uniform vec3  u_rd_ground;

// Fonte acide du logo (dissolution sur place) : un champ de bruit local au logo est compare a un seuil
// qui monte avec u_melt ; ce qui est sous le seuil disparait, et la lisiere ronge brille d'un acide.
uniform float u_melt;          // 0 = intact .. 1 = dissous (0 = effet coupe)
uniform float u_melt_fade;     // 0..1 : fondu d'entree et de sortie de la fonte (#388) ; le rendu de la fonte se melange au logo intact avec ce poids
uniform float u_melt_scale;    // finesse des trous
uniform float u_melt_edge;     // largeur et intensite de la lisiere acide
uniform vec3  u_melt_color;
uniform float u_melt_t;        // temps (derive lente du bruit)

// Cellules organiques du logo (Voronoi + metaballes, cell shading) : le logo se decoupe en gouttes qui
// derivent, fusionnent et se detachent en bulles, chacune rendue en aplat avec cloisons et reflet.
uniform float u_cell;          // 0 = coupe / logo intact .. 1 = entierement decompose en cellules
uniform float u_cell_scale;    // finesse des cellules
uniform float u_cell_fusion;   // rayon des cellules: petit = bulles isolees, grand = elles se touchent
uniform float u_cell_flat;     // 0 = couleurs d'origine, 1 = aplat de la couleur au centre de la cellule
uniform vec3  u_cell_ink;      // couleur du contour des cellules
uniform float u_cell_t;        // temps integre cote CPU (derive des graines)

in vec2 v_uv;
out vec4 f_color;

vec3 hue_rotate(vec3 c, float h) {
    // Rotation autour de l'axe du gris (formule de Rodrigues).
    float a = h * 6.2831853;
    vec3 k = vec3(0.57735027);
    return c * cos(a) + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - cos(a));
}

// Palette "test": reproduit OCTET POUR OCTET SyntheticVideoStream._frame (audio2wave_gl.py) pour l'image
// numero u_bg_frame : R = gx + 3n, V = gy + 2n (entiers sur 8 bits, avec bouclage), B = 255 - gx, plus 60 sur
// un damier de 80 px (fixe, quelle que soit la resolution) qui bascule toutes les 15 images. Aucun reglage
// (teinte, taille, contraste, reaction) ne s'y applique.
vec3 test_pattern(vec2 p) {
    vec2 px = floor(p * u_res);
    // Le banc de test calcule x*255 en uint16 : ca deborde (bouclage a 65536) des x > 257, ce qui coupe le
    // degrade en bandes. Ce defaut fait partie du motif d'origine et est reproduit volontairement.
    float gx = floor(mod(px.x * 255.0, 65536.0) / max(u_res.x - 1.0, 1.0));
    float gy = floor(mod(px.y * 255.0, 65536.0) / max(u_res.y - 1.0, 1.0));
    float n = u_bg_frame;
    float r = mod(gx + mod(n * 3.0, 256.0), 256.0);
    float g = mod(gy + mod(n * 2.0, 256.0), 256.0);
    float b = 255.0 - gx;
    float check = mod(floor(px.x / 80.0) + floor(px.y / 80.0) + floor(n / 15.0), 2.0) * 60.0;
    return min(vec3(r, g, b) + check, 255.0) / 255.0;
}

// Hachage sans trigonometrie (meme formule que chash, plus bas : la palette stochastique en fait ~45 par pixel).
float sto_hash(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

// Champ de densite 0..1 en q (0..1, origine haut gauche). La FORME (taches, vagues, cellules, marbre...) est precalculee une fois par image
// dans u_sto_ftex (gl_shaders/sto_field.frag, quart de la scene, issue #229) ; ici : contraste du kick et densite (basses).
uniform sampler2D u_sto_ftex;
uniform vec2  u_sto_tiles;     // pavage du champ (#455) : x = tuiles par cote (1 = aucun), y = 1 pour des rangees decalees d'une demi-tuile (core.stotex.tile_uv)
float sto_field(vec2 q) {
    if (u_sto_tiles.x > 1.5) {
        vec2 t = q * u_sto_tiles.x;
        if (u_sto_tiles.y > 0.5 && mod(floor(t.y), 2.0) > 0.5) {
            t.x += 0.5;
        }
        q = fract(t);
    }
    float f = texture(u_sto_ftex, vec2(q.x, 1.0 - q.y)).r;
    f = 0.5 + (f - 0.5) * (1.0 + 0.8 * u_sto_au.y);         // kick : coup de contraste
    return clamp(f + (u_sto.w + 0.25 * u_sto_au.x - 0.5) * 2.0, 0.0, 1.0);    // basses : densite en plus
}

// Grille jitteree : une cellule = un point, allume si le champ depasse son rang. Rang a faible discrepance (suite R2) = points
// repartis sans amas (bruit bleu) ; rang blanc = grain aleatoire ; la regularite melange les deux. 3 x 3 cellules voisines.
// Texture de la tache (#220) : masque 0..1 continu a travers toute la zone des points (calcule en ecran, pas par point). Onde : lignes
// d'oscilloscope horizontales qui ondulent (cisaillement continu : jamais de recouvrement). Pavage : la tuile de reaction-diffusion lue
// deux fois (vague courante et precedente) ; un front traverse l'ecran (droit, cercle, arc ou organique : core.stotex.front_pos ; sweep_tau), derriere lui le
// nouveau motif pousse (meme formule que core.textfx.fill_reveal), devant lui l'ancien reste, puis le front l'efface.
float front_hash(vec2 c) {                                                  // hachage sans sin (meme formule que core.reaction._zhash)
    vec3 p3 = fract(vec3(c.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

float front_vnoise(vec2 q) {
    vec2 i = floor(q);
    vec2 f = fract(q);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(front_hash(i), front_hash(i + vec2(1.0, 0.0)), f.x), mix(front_hash(i + vec2(0.0, 1.0)), front_hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

float front_noise(vec2 q) {                                                 // 0..1, deux octaves (core.stotex._front_noise)
    return 0.65 * front_vnoise(q) + 0.35 * front_vnoise(q * 2.0 + vec2(5.2, 1.3));
}

float sto_front_pos(vec2 p, vec4 f1, vec4 f2, vec2 dir) {                  // position 0..1 du pixel sur un front (core.stotex.front_pos) ; celui de dessin et celui d'effacement
    float pos;
    if (f1.x < 0.5) {                                                       // droit : projection sur la direction (propre au front, plus bg_angle)
        pos = clamp(dot(p - 0.5, dir) / max(0.5 * (abs(dir.x) + abs(dir.y)), 0.001) * 0.5 + 0.5, 0.0, 1.0);
    } else {                                                                // cercle / arc : distance a l'origine, normalisee sur le cadre
        vec2 pi = vec2((p.x - 0.5) * u_res.x / max(u_res.y, 1.0), p.y - 0.5);
        pos = (length(pi - f1.yz) - f1.w) * f2.x;
        if (f1.x > 1.5) {                                                   // organique : bord deforme par un bruit lent (fixe pendant la vague)
            pos += f2.y * (2.0 * front_noise(pi / 0.35 + f2.zw) - 1.0);
        }
        pos = clamp(pos, 0.0, 1.0);
    }
    return pos;
}

float sto_texture(vec2 p) {
    vec2 px = p * vec2(u_res.x / max(u_res.y, 1.0) * 720.0, 720.0);        // pixels pour 720 px de haut
    if (u_sto_tex.x < 1.5) {
        float period = 12.0 * u_sto_tex.y;
        float y = px.y + u_sto_wave.x * sin(px.x * u_sto_wave.y + u_sto_wave.z + px.y * 0.012);
        float dist = abs(fract(y / period) - 0.5) * period;                // distance a la ligne (au milieu de sa bande), en px
        float aa = 0.5 * u_bg_px * 720.0 / max(u_res.y, 1.0);
        return 1.0 - smoothstep(u_sto_wave.w - aa, u_sto_wave.w + aa, dist);
    }
    vec2 base = px * u_sto_sweep.w;
    float vc = textureLod(u_sto_tile, base + u_sto_off.xy, 0.0).r;
    float vp = textureLod(u_sto_tile, base + u_sto_off.zw, 0.0).r;
    float pos = sto_front_pos(p, u_sto_front, u_sto_front2, u_sto_dir);
    float tau = u_sto_sweep.x - pos * u_sto_sweep.y;
    float age = clamp(tau / max(u_sto_sweep.z, 0.000001), 0.0, 1.0);
    float gain = 0.75 + 0.25 * smoothstep(0.0, 1.0, age);
    float cur = smoothstep(0.08, 0.30, vc * gain) * smoothstep(0.0, 0.06, tau);
    float old = u_sto_tex.w * smoothstep(0.08, 0.30, vp);
    if (u_sto_erase.x > 0.5) {                                              // vague d'effacement (#456) : son front, plus rapide, efface l'ancien motif avant l'arrivee du dessin (core.stotex.erase_factor)
        float pe = sto_front_pos(p, u_sto_efront, u_sto_efront2, u_sto_edir);
        float te = u_sto_sweep.x - pe * u_sto_sweep.y / max(u_sto_erase.y, 0.05);
        old *= 1.0 - smoothstep(0.0, max(u_sto_erase.z * u_sto_sweep.y, 0.000001), te);
    }
    return tau > 0.0 ? cur : old;
}

// Echantillons de la bordure de groupe (en fraction de l'epaisseur) : 12 directions tous les 30 degres, a 1 et a 0,55 en alternance.
const vec2 STO_SAMPLES[12] = vec2[12](vec2(1.0, 0.0), vec2(0.4763, 0.275), vec2(0.5, 0.8660254), vec2(0.0, 0.55),
                                       vec2(-0.5, 0.8660254), vec2(-0.4763, 0.275), vec2(-1.0, 0.0), vec2(-0.4763, -0.275),
                                       vec2(-0.5, -0.8660254), vec2(0.0, -0.55), vec2(0.5, -0.8660254), vec2(0.4763, -0.275));

vec3 stochastic_pattern(vec2 p) {
    float s = max(u_sto.x * u_res.y / 720.0, 2.0);
    float grow = 1.0 + 0.3 * u_sto_au.x;                   // basses : points plus gros (la grille ne bouge pas)
    vec2 px = p * u_res;
    vec2 home = floor(px / s);
    float reg = clamp(u_sto.y, 0.0, 1.0);
    float jamp = mix(0.5, 0.3, reg);                       // decalage maximal du point dans sa cellule (en cellules)
    // Rayon plafonne a ce que le voisinage 3 x 3 peut montrer : au-dela un gros point serait coupe a plat au bord du voisinage.
    float rmax = (1.5 - jamp) * s - 1.0;
    float reach = min(0.5 * s * grow * (1.0 + abs(u_sto.z)), rmax) + u_bg_px;     // rayon maximal (bord anti-crenele compris)
    float cover = 0.0;
    float fdot = 0.0;
    float bw = u_sto_border.w * u_res.y / 720.0;
    float ins[12];                                         // bordure de groupe : couverture (0..1) de l'union des points en 12 echantillons autour du pixel (accumules dans la boucle)
    for (int q = 0; q < 12; q++) {
        ins[q] = 0.0;
    }
    bool deep = false;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 c = home + vec2(float(i), float(j));
            vec2 jit = jamp * (vec2(sto_hash(c + 1.7), sto_hash(c + 4.1)) * 2.0 - 1.0);
            vec2 ctr = (c + 0.5 + jit) * s;
            if (length(px - ctr) > reach + bw) {           // ce point ne peut atteindre ni le pixel ni (bordure) ses voisins a bw px : pas de champ a calculer
                continue;
            }
            float r2 = fract(c.x * 0.7548776662 + c.y * 0.5698402910);
            float wh = sto_hash(c);
            float epoch = floor(u_sto2.w + sto_hash(c + 7.3));    // aigus : chaque point change de rang a son tour
            // r2 uniforme + decalage independant, modulo 1 = toujours uniforme : la densite ne depend ni de la regularite ni du
            // scintillement (un melange mix(wh, r2, reg) donnait une loi triangulaire, densite fausse entre 0 et 1).
            float rank = fract(r2 + (1.0 - reg) * wh + epoch * 0.6180340);
            float f = sto_field(ctr / u_res);
            float soft = 0.15 * clamp(u_sto_soft, 0.0, 1.0);       // douceur (#223) : rampe de rayon autour du rang ; 0 = allumage sec d'origine
            if (f <= 0.0 || f < rank - soft) {
                continue;
            }
            float rad = min(0.5 * s * grow * (1.0 + u_sto.z * (f - 0.5) * 2.0), rmax);
            if (u_sto_levels > 1.5) {                      // paliers (#222) : 2 ou 3 tailles fixes selon le champ (les basses le haussent : palier suivant)
                rad = min(0.5 * s * (min(floor(f * u_sto_levels), u_sto_levels - 1.0) + 1.0) / u_sto_levels, rmax);
            }
            if (soft > 0.0) {
                rad *= smoothstep(rank - soft, rank + soft, f);
            }
            float dist = length(px - ctr);
            float k = 1.0 - smoothstep(rad - u_bg_px, rad + u_bg_px, dist);
            if (k > cover) {
                cover = k;
                fdot = f;
            }
            if (rad - dist > bw + u_bg_px) {
                deep = true;                               // pixel a plus de bw px sous la surface de CE point : tous ses echantillons y sont, jamais en bordure
            }
            if (bw > 0.0 && !deep && dist < rad + bw + u_bg_px) {       // bordure : ce point peut couvrir un des echantillons du pixel (a bw px au plus)
                for (int q = 0; q < 12; q++) {
                    ins[q] = max(ins[q], 1.0 - smoothstep(rad - u_bg_px, rad + u_bg_px, length(px + STO_SAMPLES[q] * bw - ctr)));
                }
            }
        }
    }
    vec3 dots = u_sto2.y > 0.5 ? u_bg_c2 : u_bg_c1;
    vec3 ground = u_sto2.y > 0.5 ? u_bg_c1 : u_bg_c2;
    vec3 body = hue_rotate(dots, fdot * u_sto2.z);
    if (u_sto_tex.x > 0.5 && cover > 0.0) {                // texture de la tache (#220) : la couleur du point eclaircie (assombrie si elle est deja claire)
        float luma = dot(body, vec3(0.299, 0.587, 0.114));
        vec3 lift = mix(body, luma > 0.75 ? vec3(0.0) : vec3(1.0), 0.85 * u_sto_tex.z);
        body = mix(body, lift, sto_texture(p));
    }
    // Bordure (#219) : anneau de bw px a l'interieur du contour du GROUPE de points qui se touchent ou se chevauchent (jamais autour d'un
    // point a l'interieur d'un autre). Un pixel couvert est en bordure si un point voisin, a bw px (et a bw / 2), est hors de l'union des
    // points du voisinage (12 echantillons) ; un point isole garde son anneau interieur (taille inchangee ; bw >= rayon = disque plein).
    float ring = 0.0;
    if (bw > 0.0 && cover > 0.0 && !deep) {
        for (int q = 0; q < 12; q++) {
            ring = max(ring, 1.0 - smoothstep(0.3, 0.7, ins[q]));
        }
    }
    vec3 col = mix(ground, mix(body, u_sto_border.rgb, ring), cover);
    return clamp(hue_rotate(clamp(col, 0.0, 1.0), u_bg_hue), 0.0, 1.0);
}

float rd_value(vec2 p, float angle) {
    float ar = u_res.x / max(u_res.y, 1.0);
    vec2 q = p + u_rd.x * vec2(cos(angle) / ar, sin(angle));     // decalage isotrope a l'ecran
    return texture(u_rd_tex, u_rd_crop.xy + vec2(q.x, 1.0 - q.y) * u_rd_crop.zw).g;     // la grille est 16:9 : un autre cadre la lit rognee (cellules rondes, pas etirees)
}

float rd_cover(float v, float thr) {
    // bord net sans crenelage (V varie vite pres du seuil) ; jamais plus fin qu'un pixel d'ecran (fwidth : grille fine sur grand ecran)
    float w = max(max(u_rd.y * 4.0, 0.02), 0.7 * fwidth(v));
    return smoothstep(thr - w, thr + w, v);
}

vec3 labyrinth_pattern(vec2 p) {
    // u_rd.z = ecart des seuils (bg_rd_layers) : couche 1 (dessous) epaisse, couche 3 (dessus) fine = liseres emboites visibles meme
    // sans ecart ; a 0 les trois seuils valent 0,25 (rendu d'origine).
    vec3 col = u_rd_ground;
    float top = rd_value(p, 5.7595865), thr = 0.25 + u_rd.z;
    col = mix(col, u_rd_c1, rd_cover(rd_value(p, 1.5707963), max(0.25 - u_rd.z, 0.05)));
    col = mix(col, u_rd_c2, rd_cover(rd_value(p, 3.6651914), 0.25));
    col = mix(col, u_rd_c3, rd_cover(top, thr));
    // Edge light (#499) : lisere clair au bord interieur de la couche du dessus ; le fond et l'interieur des lignes ne changent pas
    if (u_bg_hit.z > 0.001) col = mix(col, vec3(1.0), clamp(1.6 * u_bg_hit.z * rd_cover(top, thr) * (1.0 - smoothstep(thr, thr + 0.06, top)), 0.0, 0.9));
    return clamp(hue_rotate(clamp(col, 0.0, 1.0), u_bg_hue), 0.0, 1.0);
}

// p : position ecran, origine HAUT gauche.
vec3 background_base(vec2 p) {
    if (u_bg_palette > 3.5) {
        return labyrinth_pattern(p);
    }
    if (u_bg_palette > 2.5) {
        return stochastic_pattern(p);
    }
    if (u_bg_palette > 1.5) {
        return test_pattern(p);
    }
    float tile = max(u_bg_tile * u_res.y / 720.0, 2.0);
    vec2 cell = floor(p * u_res / tile);
    float parity = mod(cell.x + cell.y + floor(u_bg_phase.y), 2.0);
    vec3 base;
    if (u_bg_palette < 0.5) {
        base = vec3(fract(p.x + u_bg_phase.x * 0.353),
                    fract(p.y + u_bg_phase.x * 0.235),
                    1.0 - p.x);
    } else {
        float a = radians(u_bg_angle);
        float t = dot(p - 0.5, vec2(cos(a), sin(a))) + 0.5 + u_bg_phase.x * 0.1;
        float tri = abs(fract(t) * 2.0 - 1.0);            // aller-retour: pas de couture
        base = mix(u_bg_c1, u_bg_c2, smoothstep(0.0, 1.0, tri));
    }
    base += parity * u_bg_checker;
    base = hue_rotate(clamp(base, 0.0, 1.0), u_bg_hue);
    base *= 1.0 + u_bg_react * 0.6 * u_beat;
    return clamp(base, 0.0, 1.0);
}

// Reactions du fond genere (#499) : zoom et contraste, sur toutes les palettes sauf "test" (copie exacte du banc). Jamais de grain : il pixelisait les fonds unis.
vec3 background_pattern(vec2 p) {
    if (u_bg_palette > 1.5 && u_bg_palette < 2.5) {
        return background_base(p);
    }
    vec3 col = background_base(0.5 + (p - 0.5) * (1.0 - 0.035 * min(u_bg_hit.x, 2.0)));
    col = clamp(col + (col - 0.5) * 0.6 * min(u_bg_hit.y, 2.0), 0.0, 1.0);
    return col;
}

float mhash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float mnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mhash(i), mhash(i + vec2(1.0, 0.0)), f.x),
               mix(mhash(i + vec2(0.0, 1.0)), mhash(i + vec2(1.0, 1.0)), f.x), f.y);
}

// Champ de dissolution 0..1 dans le repere du logo (q: 0..1 sur le rectangle du logo), isotrope a l'ecran.
float melt_field(vec2 q) {
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    vec2 v = q * vec2(ar, 1.0) * (9.0 * u_melt_scale);
    vec2 drift = vec2(0.0, u_melt_t * 0.04);
    float n = 0.42 * mnoise(v + drift) + 0.34 * mnoise(v * 2.3 + 17.0 - drift * 0.7) + 0.24 * mnoise(v * 5.3 + 3.1);
    return smoothstep(0.25, 0.75, n);
}

// Hachage sans trigonometrie (appele ~9 fois par prise, et logo_at est appelee ~13 fois par pixel avec le glow).
float chash(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

// Trois valeurs d'un coup (un seul hachage au lieu de quatre par cellule candidate).
vec3 chash3(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yxz + 33.33);
    return fract((p3.xxy + p3.yzz) * p3.zyx);
}

float ctri(float x) {
    return abs(fract(x) * 2.0 - 1.0);       // onde triangulaire 0..1..0, bon marche
}


uniform float u_cell_style;   // style des cellules (core/cell_styles.py) : 0 = bulles (d'origine), 1 = vitrail, 2 = noyaux, 3 = nid d'abeille

// Contour de la silhouette du logo (#380) : une cellule coupee par le bord d'une lettre doit etre fermee par un trait, comme les autres bords.
// `v` = position en cases, `w` = epaisseur en cases ; 1 sur la bande du logo la plus proche du dehors, 0 ailleurs.
// (#394) Ce n'est PAS un contour permanent : chaque style le multiplie par la presence d'une cellule au meme endroit, donc le trait n'apparait que contre une cellule
// que le bord coupe, et la cellule prend la forme du bord. Entre deux cellules, le bord de la lettre n'est pas trace.
float cells_edge(vec2 v, vec2 sc, float w) {
    float here = textureLod(u_logo, clamp(v / sc, 0.0, 1.0), 0.0).a;
    float lo = here;
    for (int k = 0; k < 8; k++) {
        float ang = float(k) * 0.7853982;
        vec2 d = vec2(cos(ang), sin(ang)) * w;
        vec2 uvn = (v + d) / sc;                                               // hors de la texture = vide : un logo qui touche le bord de son image est cerne aussi
        float inb = step(0.0, uvn.x) * step(uvn.x, 1.0) * step(0.0, uvn.y) * step(uvn.y, 1.0);
        lo = min(lo, textureLod(u_logo, clamp(uvn, 0.0, 1.0), 0.0).a * inb);
    }
    return clamp((here - lo) * 1.6, 0.0, 1.0);
}

// --- Style 1 : VITRAIL. Cellules polygonales (frontieres de Voronoi) separees par un plomb sombre qui s'epaissit avec la decomposition.
vec4 cells_glass(vec2 q, vec4 c) {
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    vec2 sc = vec2(ar, 1.0) * (12.0 * u_cell_scale);
    vec2 v = q * sc;
    vec2 ci = floor(v);
    vec2 mid = 0.5 * sc;
    float D = u_cell;
    float d1 = 9.0;
    float d2 = 9.0;
    vec2 s1 = v;
    vec2 c1 = v;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 id = ci + vec2(float(i), float(j));
            vec3 hh = chash3(id);
            vec2 s = id + 0.5 + 0.8 * (hh.xy - 0.5);
            float h1 = hh.z;
            float h2 = fract(h1 * 7.31 + hh.x * 3.77 + hh.y * 1.93);
            vec2 wob = vec2(ctri(u_cell_t * (0.5 + h1) + h2), ctri(u_cell_t * (0.45 + h2) + h1)) * 2.0 - 1.0;
            vec2 out_dir = (s - mid) / max(length(s - mid), 0.001);
            vec2 ctr = s + D * (0.16 * wob + 0.10 * out_dir);
            float dd = length(v - ctr);
            if (dd < d1) {
                d2 = d1;
                d1 = dd;
                s1 = s;
                c1 = ctr;
            } else if (dd < d2) {
                d2 = dd;
            }
        }
    }
    float lead = 0.05 + 0.20 * D * (0.6 + 0.5 * min(max(u_cell_fusion, 0.2), 1.2));
    float fill = smoothstep(lead, lead + 0.07, d2 - d1);
    vec2 qs = (s1 + (v - c1)) / sc;
    float in_logo = step(0.0, qs.x) * step(qs.x, 1.0) * step(0.0, qs.y) * step(qs.y, 1.0);
    vec4 piece = textureLod(u_logo, clamp(qs, 0.0, 1.0), 0.5);
    piece.rgb *= mix(1.0, piece.a, u_logo_straight);
    piece *= in_logo;
    vec4 cc = textureLod(u_logo, clamp(s1 / sc, 0.0, 1.0), 3.0);
    cc.rgb *= mix(1.0, cc.a, u_logo_straight);
    vec3 own_col = piece.a > 0.02 ? piece.rgb / piece.a : vec3(1.0);
    vec3 flat_col = cc.a > 0.004 ? cc.rgb / cc.a : own_col;
    vec3 col = mix(own_col, flat_col, u_cell_flat);
    float tone = 1.08 - 0.34 * smoothstep(0.0, 0.7, d1);
    vec4 cellc = vec4(col * tone * piece.a, piece.a);
    float leadA = (1.0 - fill) * max(piece.a, c.a);
    vec4 res = cellc * fill + vec4(u_cell_ink * leadA, leadA);
    float rim = cells_edge(v, sc, 0.12) * c.a;                              // le bord des lettres est ferme par le meme plomb
    res.rgb = mix(res.rgb, u_cell_ink * max(res.a, rim * c.a), rim);
    res.a = max(res.a, rim * c.a);
    return mix(c, res, D);
}

// --- Style 2 : NOYAUX. Cellules vivantes, lisibles de loin : corps plein, membrane epaisse (teinte plus sombre de la cellule), gros noyau qui bat et derive, un reflet.
vec4 cells_nuclei(vec2 q, vec4 c) {
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    vec2 sc = vec2(ar, 1.0) * (12.0 * u_cell_scale);
    vec2 v = q * sc;
    vec2 ci = floor(v);
    vec2 mid = 0.5 * sc;
    float D = u_cell;
    float Rb = 0.78 * min(max(u_cell_fusion, 0.2), 1.2) * (1.0 - 0.20 * D);
    float best = 1.0;
    vec2 best_seed = v;
    vec2 best_ctr = v;
    float best_h = 0.0;
    float best_rad = 1.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 id = ci + vec2(float(i), float(j));
            vec3 hh = chash3(id);
            vec2 s = id + 0.5 + 0.68 * (hh.xy - 0.5);
            float h1 = hh.z;
            float h2 = fract(h1 * 7.31 + hh.x * 3.77 + hh.y * 1.93);
            vec2 wob = vec2(ctri(u_cell_t * (0.5 + h1) + h2), ctri(u_cell_t * (0.45 + h2) + h1)) * 2.0 - 1.0;
            vec2 out_dir = (s - mid) / max(length(s - mid), 0.001);
            vec2 ctr = s + D * (0.24 * wob + 0.10 * out_dir);
            float breathe = 1.0 + 0.07 * sin(u_cell_t * (1.1 + h2) * 2.0 + 6.2831 * h1);         // la cellule respire
            float rad = Rb * (0.85 + 0.35 * h1) * breathe;
            float r = length(v - ctr) / rad;
            if (r < best) {
                best = r;
                best_seed = s;
                best_ctr = ctr;
                best_h = h1;
                best_rad = rad;
            }
        }
    }
    if (best >= 1.0) {
        return mix(c, vec4(0.0), smoothstep(0.0, 0.10, D));                      // entre deux noyaux : rien (le bord de la lettre n'est pas trace hors d'une cellule, #394)
    }
    vec2 qs = (best_seed + (v - best_ctr)) / sc;
    float in_logo = step(0.0, qs.x) * step(qs.x, 1.0) * step(0.0, qs.y) * step(qs.y, 1.0);
    vec4 piece = textureLod(u_logo, clamp(qs, 0.0, 1.0), 0.5);
    piece.rgb *= mix(1.0, piece.a, u_logo_straight);
    piece *= in_logo;
    vec4 cc = textureLod(u_logo, clamp(best_seed / sc, 0.0, 1.0), 3.0);
    cc.rgb *= mix(1.0, cc.a, u_logo_straight);
    vec3 own_col = piece.a > 0.02 ? piece.rgb / piece.a : vec3(1.0);
    vec3 flat_col = cc.a > 0.004 ? cc.rgb / cc.a : own_col;
    vec3 col = mix(own_col, flat_col, u_cell_flat);
    vec2 lp = (v - best_ctr) / best_rad;
    float ang = u_cell_t * (0.5 + best_h) + best_h * 6.2831;
    vec2 noff = 0.20 * vec2(cos(ang), sin(ang * 1.3));
    float nrad = 0.40 + 0.05 * sin(u_cell_t * 2.3 + best_h * 9.0);                              // le noyau bat
    float nuc = 1.0 - smoothstep(nrad - 0.05, nrad + 0.03, length(lp - noff));
    float membrane = smoothstep(0.68, 0.78, best) * (1.0 - smoothstep(0.93, 1.0, best));
    float shine = 1.0 - smoothstep(0.08, 0.20, length(lp - vec2(-0.40, -0.44)));
    vec3 shade = col * 0.55 + u_cell_ink * 0.45;                                                // teinte sombre de la cellule
    vec3 body = col * (1.02 - 0.20 * best * best);
    vec3 inner = mix(body, mix(col * 0.38, u_cell_ink, 0.55), clamp(nuc, 0.0, 1.0));
    inner += vec3(0.45) * shine * (1.0 - nuc);
    vec3 rgb = mix(inner, shade, membrane);
    rgb = mix(rgb, u_cell_ink, smoothstep(0.90, 0.99, best) * 0.85);
    float inside = 1.0 - smoothstep(0.90, 1.0, best);                           // dans le noyau (sa membrane comprise)
    float edge = cells_edge(v, sc, 0.12) * c.a * inside;                         // la cellule coupee par le bord de la lettre est fermee par un trait, la ou elle le touche seulement
    rgb = mix(rgb, u_cell_ink, edge * 0.9);
    float a = max(piece.a, edge) * c.a;                                          // la partie qui deborderait prend la forme du bord : rien hors de la zone de l'overlay
    return mix(c, vec4(rgb * a, a), D);
}

// --- Style 3 : NID D'ABEILLE. Cases hexagonales pleines (une seule a evaluer : le moins cher) : elles se retrecissent chacune a son rythme sans jamais disparaitre,
// le logo garde sa forme (couverture lue sur les 7 cases voisines) et chaque case a sa teinte, plus claire au centre.
float cells_hexd(vec2 p) {
    p = abs(p);
    return max(dot(p, vec2(0.5, 0.8660254)), p.x);
}
vec4 cells_hive(vec2 q, vec4 c) {
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    vec2 sc = vec2(ar, 1.0) * (9.0 * u_cell_scale);                                   // cases plus grosses que les bulles : un aplat se lit de loin
    vec2 v = q * sc;
    float D = u_cell;
    vec2 rr = vec2(1.0, 1.7320508);
    vec2 hh2 = rr * 0.5;
    vec2 ga = mod(v, rr) - hh2;
    vec2 gb = mod(v - hh2, rr) - hh2;
    vec2 gv = dot(ga, ga) < dot(gb, gb) ? ga : gb;
    vec2 cen = v - gv;
    vec3 h = chash3(cen);
    float pulse = 0.5 + 0.5 * sin(u_cell_t * (1.2 + 1.6 * h.x) + 6.2831 * h.y);
    float size = 0.5 * (1.0 - D * (0.07 + 0.30 * (1.0 - pulse)));                    // au plus 37 % plus petite : la case ne disparait jamais
    float dist = cells_hexd(gv);
    float body = 1.0 - smoothstep(size - 0.025, size, dist);
    float rim = smoothstep(size - 0.13, size - 0.07, dist) * body;
    // La silhouette du logo reste exacte (alpha du pixel) : les hexagones sont creuses DANS les lettres, jamais a cote. Couleur : celle du centre de la case si elle est dans le logo, sinon la couleur du pixel.
    vec4 cc = textureLod(u_logo, clamp(cen / sc, 0.0, 1.0), 1.0);
    cc.rgb *= mix(1.0, cc.a, u_logo_straight);
    vec3 own = c.a > 0.02 ? c.rgb / c.a : vec3(1.0);
    vec3 flat_col = cc.a > 0.2 ? cc.rgb / cc.a : own;
    vec3 col = mix(own, flat_col, u_cell_flat);
    col *= 0.86 + 0.26 * h.z;                                                          // chaque case a sa teinte
    col *= 0.92 + 0.16 * (1.0 - smoothstep(0.0, size, dist)) * pulse;                  // un peu plus lumineuse au centre, au rythme de la case (sans delaver la couleur)
    vec3 rgb = mix(col, u_cell_ink, rim * 0.85);
    float near = 1.0 - smoothstep(size - 0.02, size + 0.07, dist);                      // la case, un peu elargie : le trait du bord n'existe que contre elle (#394)
    float edge = cells_edge(v, sc, 0.12) * c.a * near;
    rgb = mix(rgb, u_cell_ink, edge);
    float a = max(body * c.a, edge);
    return mix(c, vec4(rgb * a, a), smoothstep(0.0, 0.10, D));
}

// Logo deja calcule (#380) : quand le contour lumineux est actif avec un logo cher (cellules, fonte...), `logo_at` est rendu une fois dans cette texture (passe 2)
// et le contour la relit, au lieu de recalculer le logo a chacun de ses 24 echantillons.
uniform sampler2D u_logo_pre;
uniform float u_use_pre;     // 1 = la passe logo lit `u_logo_pre`

// Le logo `c` (premultiplie) se DECOMPOSE en cellules : la grille de Voronoi decoupe le logo en morceaux ; chaque
// morceau est un disque (une cellule) qui contient la partie du logo qui lui correspond et qui s'en ecarte, se
// retrecit et se balade (u_cell = degre de decomposition). Les pixels hors du logo restent vides : les cellules
// ne reprennent que la forme du logo, jamais la zone qu'il occupe.
vec4 logo_cells(vec2 q, vec4 c) {
    if (u_cell_style > 2.5) {
        return cells_hive(q, c);
    }
    if (u_cell_style > 1.5) {
        return cells_nuclei(q, c);
    }
    if (u_cell_style > 0.5) {
        return cells_glass(q, c);
    }
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    vec2 sc = vec2(ar, 1.0) * (12.0 * u_cell_scale);
    vec2 v = q * sc;
    vec2 ci = floor(v);
    vec2 mid = 0.5 * sc;                                           // centre du logo, dans le repere des cellules
    float D = u_cell;
    float Rb = 0.75 * min(max(u_cell_fusion, 0.2), 1.2) * (1.0 - 0.25 * D);   // rayon d'une cellule (en cases)
    float best = 1.0;
    vec2 best_seed = v;
    vec2 best_ctr = v;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 id = ci + vec2(float(i), float(j));
            vec3 hh = chash3(id);
            vec2 s = id + 0.5 + 0.68 * (hh.xy - 0.5);                    // graine au repos (grille jitteree)
            float h1 = hh.z;
            float h2 = fract(h1 * 7.31 + hh.x * 3.77 + hh.y * 1.93);
            vec2 wob = vec2(ctri(u_cell_t * (0.5 + h1) + h2), ctri(u_cell_t * (0.45 + h2) + h1)) * 2.0 - 1.0;
            vec2 out_dir = (s - mid) / max(length(s - mid), 0.001);
            vec2 ctr = s + D * (0.26 * wob + 0.10 * out_dir);            // la cellule glisse et s'ecarte du centre
            float r = length(v - ctr) / (Rb * (0.8 + 0.4 * h1));         // rayons un peu inegaux
            if (r < best) {
                best = r;
                best_seed = s;
                best_ctr = ctr;
            }
        }
    }
    if (best >= 1.0) {
        return vec4(0.0);
    }
    vec2 qs = (best_seed + (v - best_ctr)) / sc;                          // ou, dans le logo, se trouve ce morceau
    float in_logo = step(0.0, qs.x) * step(qs.x, 1.0) * step(0.0, qs.y) * step(qs.y, 1.0);
    // textureLod et non texture(): ici le flot de controle diverge (return anticipe), les derivatives de 	exture seraient fausses
    // et choisiraient un mauvais niveau de mipmap aux frontieres des cellules (traits parasites).
    vec4 piece = textureLod(u_logo, clamp(qs, 0.0, 1.0), 0.5);
    piece.rgb *= mix(1.0, piece.a, u_logo_straight);
    piece *= in_logo;
    float mask = 1.0 - smoothstep(0.90, 1.0, best);
    // Couleur en aplat: moyenne (floue) du logo autour du morceau, melangee a la couleur d'origine.
    vec4 cc = textureLod(u_logo, clamp(best_seed / sc, 0.0, 1.0), 3.0);
    cc.rgb *= mix(1.0, cc.a, u_logo_straight);
    vec3 own_col = piece.a > 0.02 ? piece.rgb / piece.a : vec3(1.0);
    vec3 flat_col = cc.a > 0.004 ? cc.rgb / cc.a : own_col;
    vec3 col = mix(own_col, flat_col, u_cell_flat);
    float tone = best < 0.62 ? 1.0 : 0.8;                                     // deux niveaux: cell shading
    float hl = smoothstep(0.20, 0.12, length((v - best_ctr) / max(Rb, 0.05) - vec2(-0.38, -0.42)));   // reflet de bulle
    float ink = smoothstep(0.70, 0.95, best);                                 // contour de la cellule
    vec3 rgb = mix(col * tone + vec3(0.5) * hl, u_cell_ink, ink * 0.85);
    float a = mask * piece.a * (0.86 + 0.14 * ink);
    return mix(c, vec4(rgb * a, a), D);
}

// Vague de lettres (ola, texte uniquement) : rang de la lettre de chaque pixel (R8, 0 = la plus a gauche .. 1 = la plus a droite, unite 2).
// Meme formule que `core.textfx.ola_alpha` : extinction de gauche a droite de 0 a dur/2, rallumage dans le meme sens de dur/2 a dur.
uniform sampler2D u_text_rank;
uniform vec4 u_ola;            // x = 1 si la vague est active, y = tau (secondes depuis le debut du cycle), z = duree du balayage, w = fondu d'une lettre
float ola_alpha(float rank, float tau, float dur, float fade) {
    float half_ = 0.5 * dur;
    float fd = min(max(fade, 0.02), half_);
    if (tau < 0.0 || tau >= dur) {
        return 1.0;
    }
    float span = half_ - fd;
    if (tau < half_) {
        float s = rank * span;
        return 1.0 - smoothstep(s, s + fd, tau);
    }
    float s = half_ + rank * span;
    return smoothstep(s, s + fd, tau);
}

// Remplissage des lettres (texte uniquement) : une tuile de motif de reaction-diffusion, calculee une fois (engine/textfill.py), est rejouee
// par une vague. Tuile RG : V (matiere) et instant d'arrivee normalise (0 = colonisee d'emblee, 1 = la derniere), periodique. Chaque pixel a un
// temps local tau = temps - depart de sa lettre (rang) - arrivee du front (portee : distance au point de depart de la lettre, le milieu de son bas,
// le front est un cercle qui grandit depuis ce seul point) ; sa matiere apparait a l'instant d'arrivee
// de la tuile (meme formules que core.textfx.fill_tau / fill_reveal). Lettres transparentes : on garde le bord (alpha - alpha erodee) et la
// matiere remplit l'interieur ; lettres pleines : la matiere assombrit.
uniform sampler2D u_fill;
uniform vec4 u_fill_k;         // x = 1 si le remplissage est actif, y = contraste (lettres pleines), z = 1 lettres transparentes, w = epaisseur du bord (texels)
uniform vec4 u_fill_t;         // secondes depuis la remise a zero, ecart de depart des lettres, duree du front, duree d'apparition derriere le front
uniform vec4 u_fill_geom;      // uv de la tuile par uv du texte (x, y), decalage de lecture (z, w)
uniform vec2 u_fill_px;        // taille de la texture du texte, en texels
const float FILL_SOFT = 0.06;  // fondu d'apparition (core.textfx.FILL_SOFT_S)
float fill_matter(vec2 q) {
    vec2 rr = textureLod(u_text_rank, clamp(q, 0.0, 1.0), 0.0).rg;           // rang (gauche -> droite), portee du front (0 = point de depart de la lettre)
    float tau = u_fill_t.x - rr.x * u_fill_t.y - rr.y * u_fill_t.z;
    vec2 tile = textureLod(u_fill, q * u_fill_geom.xy + u_fill_geom.zw, 0.0).rg;
    float age = clamp(tau / max(u_fill_t.w, 0.000001), 0.0, 1.0);             // le front est net, le motif s'epaissit derriere lui (core.textfx.fill_reveal)
    float gain = mix(0.75, 1.0, smoothstep(0.0, 1.0, age));
    return smoothstep(0.08, 0.30, tile.r * gain) * smoothstep(0.0, FILL_SOFT, tau);
}
// Bord du front : une ligne franche de la couleur du texte, de u_front.x texels, collee a l'avant du front (elle remplit les trous du motif : on la
// voit passer). Le scintillement est un leger frisson de luminosite qui court le long de la ligne (core.textfx.front_line, memes formules).
uniform vec4 u_front;          // x = epaisseur (texels, 0 = aucun), y = scintillement 0..1, z = vitesse du front (texels / s)
float front_band(vec2 q) {
    if (u_front.x <= 0.0) {
        return 0.0;
    }
    vec2 rr = textureLod(u_text_rank, clamp(q, 0.0, 1.0), 0.0).rg;
    float tau = u_fill_t.x - rr.x * u_fill_t.y - rr.y * u_fill_t.z;
    float d = tau * u_front.z;                                               // texels derriere le front
    float line = smoothstep(0.0, 1.0, d) * (1.0 - smoothstep(u_front.x, u_front.x + 1.0, d));    // bords nets : 1 texel d'anticrenelage
    vec2 cell = q * u_fill_px;
    float shimmer = 1.0 - 0.35 * u_front.y * (0.5 + 0.5 * sin(0.18 * (cell.x + 0.7 * cell.y) - u_fill_t.x * 14.0));
    return clamp(line * shimmer, 0.0, 1.0);
}// alpha du texte erode du rayon du bord : 0 a moins d'un bord d'une frontiere de lettre
float fill_inner(vec2 q) {
    vec2 e = u_fill_k.w / u_fill_px;
    vec2 g = e * 0.7071;
    float m = textureLod(u_logo, q, 0.0).a;
    m = min(m, textureLod(u_logo, q + vec2(e.x, 0.0), 0.0).a);
    m = min(m, textureLod(u_logo, q - vec2(e.x, 0.0), 0.0).a);
    m = min(m, textureLod(u_logo, q + vec2(0.0, e.y), 0.0).a);
    m = min(m, textureLod(u_logo, q - vec2(0.0, e.y), 0.0).a);
    m = min(m, textureLod(u_logo, q + g, 0.0).a);
    m = min(m, textureLod(u_logo, q - g, 0.0).a);
    m = min(m, textureLod(u_logo, q + vec2(g.x, -g.y), 0.0).a);
    m = min(m, textureLod(u_logo, q + vec2(-g.x, g.y), 0.0).a);
    return m;
}
// Bordure noire du texte : anneau EXTERIEUR de la lettre, epais de u_text_border.x texels (16 lectures : 2 cercles de 8), noir et opaque. L'anneau est
// ajoute a l'alpha, sa couleur est noire (rgb premultiplie inchange).
uniform vec3 u_text_border;    // x = epaisseur (texels, 0 = aucune), yz = taille de la texture du texte (texels)
// alpha d'une lecture de l'anneau, eteint comme sa lettre pendant la vague (le rang se lit a la lecture, pas au pixel : l'anneau deborde du cadre)
float ring_tap(vec2 t) {
    float a = textureLod(u_logo, t, 0.0).a;
    if (a > 0.0) {
        vec2 rr = textureLod(u_text_rank, clamp(t, 0.0, 1.0), 0.0).rg;
        if (u_ola.x > 0.5) {
            a *= ola_alpha(rr.x, u_ola.y, u_ola.z, u_ola.w);
        }
        if (u_fill_k.x > 0.5 && u_fill_k.z > 0.5) {                            // lettres transparentes : pas d'empreinte (contour, bordure) avant l'arrivee du front
            a *= smoothstep(0.0, FILL_SOFT, u_fill_t.x - rr.x * u_fill_t.y - rr.y * u_fill_t.z);
        }
    }
    return a;
}
float text_ring(vec2 q, float a) {
    vec2 e = u_text_border.x / u_text_border.yz;
    float m = a;
    for (int k = 0; k < 8; k++) {
        float ang = 0.7853982 * float(k);
        vec2 dir = vec2(cos(ang), sin(ang));
        m = max(m, ring_tap(q + dir * e));
        m = max(m, ring_tap(q + dir * e * 0.5));
    }
    return clamp(m - a, 0.0, 1.0);
}

// p : position ecran, origine HAUT gauche. Renvoie le logo premultiplie (0 hors du rectangle).
// Dissolution en blocs d'un doodle (#208) : une grille de carres s'eteint dans un ordre aleatoire (le meme a l'apparition, a l'envers).
// Un bloc en cours d'extinction clignote (il saute d'un etat a l'autre, jamais de fondu) et porte une lisere lumineuse.
const float DISSOLVE_COLS = 18.0;      // blocs sur la largeur du media
const float DISSOLVE_BAND = 0.30;      // part de la progression pendant laquelle un bloc est « en train de partir »
vec4 dissolve_blocks(vec2 q, vec4 c) {
    vec2 px = 2.0 * u_logo_rect.zw * u_res;                                  // taille du media en pixels : des blocs carres
    vec2 grid = vec2(DISSOLVE_COLS, max(floor(DISSOLVE_COLS * px.y / px.x + 0.5), 1.0));
    vec2 cell = floor(q * grid);
    vec2 f = fract(q * grid);
    float order = mhash(cell + 17.0);                                         // moment ou ce bloc part, 0..1
    float phase = clamp((u_dissolve - order * (1.0 - DISSOLVE_BAND)) / DISSOLVE_BAND, 0.0, 1.0);   // 0 entier, 1 eteint
    float flick = mhash(cell + floor(phase * 5.0) * 3.1 + 41.0);              // tirage qui change par paliers : le bloc scintille
    float on = (phase >= 1.0) ? 0.0 : ((phase <= 0.0) ? 1.0 : step(phase, flick));
    float glow_k = 4.0 * phase * (1.0 - phase);                               // 0 aux deux extremes, 1 a mi-chemin
    float edge = 1.0 - smoothstep(0.0, 0.14, min(min(f.x, 1.0 - f.x), min(f.y, 1.0 - f.y)));
    c.rgb += c.a * glow_k * (0.25 + 0.75 * edge) * 0.8;                      // premultiplie : la lisere reste dans l'alpha du media
    return c * on;
}


// ---- Styles de la fonte (#381, prototype) : 0 = acide (d'origine, plus bas), 1 = cire, 2 = glitch, 3 = cendre. Chaque style rend le logo seul (texture) :
// l'integration finale les fera passer par le meme chemin que le reste de `logo_at` (remplissage, vague, cellules).
uniform float u_melt_style;
const vec3 MELT_INK = vec3(0.08, 0.06, 0.20);

vec4 melt_tex(vec2 q) {
    float inb = step(0.0, q.x) * step(q.x, 1.0) * step(0.0, q.y) * step(q.y, 1.0);
    vec4 c = textureLod(u_logo, clamp(q, 0.0, 1.0), 0.0);
    c.rgb *= mix(1.0, c.a, u_logo_straight);
    return c * inb;
}

// Trait fin (environ 1,5 pixel) le long du bord de ce qui est dessine : le bord est ferme par la couleur d'encre, comme les cellules.
vec2 melt_px() {
    return vec2(1.5 / (2.0 * u_logo_rect.z * u_res.x), 1.5 / (2.0 * u_logo_rect.w * u_res.y));
}

// --- CIRE : chaque colonne a sa coulee ; le bord bas des lettres s'allonge en goutte qui s'amincit puis finit en bulbe.
vec4 melt_wax_at(vec2 q) {
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    float xs = q.x * ar * 16.0 * u_melt_scale;
    float id = floor(xs);
    float fx = fract(xs) - 0.5;
    float h1 = chash(vec2(id, 1.7));
    float h2 = chash(vec2(id, 5.3));
    float len = u_melt * (0.06 + 0.55 * h1 * h1);
    vec4 best = melt_tex(q);
    float drip = 0.0;
    float sway = (h2 - 0.5) * 0.18;
    for (int k = 1; k <= 6; k++) {
        float t = float(k) / 6.0;
        float w = 0.30 + 0.55 * (1.0 - t) + 0.22 * smoothstep(0.78, 1.0, t);       // s'amincit, puis le bulbe de la goutte
        float m = 1.0 - smoothstep(0.5 * w - 0.05, 0.5 * w, abs(fx - sway * t));
        vec4 s = melt_tex(vec2(q.x, q.y - len * t)) * m;
        if (s.a > best.a + 0.02) {
            best = s;
            drip = 1.0;
        }
    }
    float shine = (1.0 - smoothstep(0.0, 0.14, abs(fx + 0.12))) * 0.30;
    best.rgb += best.a * shine * drip;                                  // le reflet ne se pose que sur les gouttes
    return best;
}
vec4 melt_wax(vec2 q) {
    vec4 b = melt_wax_at(q);
    vec2 e = melt_px();
    float lo = min(min(melt_wax_at(q + vec2(e.x, 0.0)).a, melt_wax_at(q - vec2(e.x, 0.0)).a), min(melt_wax_at(q + vec2(0.0, e.y)).a, melt_wax_at(q - vec2(0.0, e.y)).a));
    float edge = clamp((b.a - lo) * 1.6, 0.0, 1.0);
    return vec4(mix(b.rgb, MELT_INK * b.a, edge), b.a);
}

// --- GLITCH : bandes horizontales qui glissent, separation des canaux rouge / bleu, quelques bandes eteintes ; ca bouge par pas.
vec4 melt_glitch_at(vec2 q, float ch) {
    float rows = 22.0 * u_melt_scale;
    float rid = floor(q.y * rows);
    float tt = floor(u_melt_t * 1.5);
    float hh = chash(vec2(rid, tt));
    float act = step(0.62 - 0.40 * u_melt, hh);
    float sh = (chash(vec2(rid, tt + 9.0)) - 0.5) * 0.36 * u_melt * act;
    float gone = step(0.93 - 0.18 * u_melt, chash(vec2(rid, tt + 3.0))) * act;                // une bande de temps en temps disparait
    return melt_tex(vec2(q.x - sh - ch * 0.025 * u_melt * act, q.y)) * (1.0 - gone);
}
vec4 melt_glitch_full(vec2 q) {
    vec4 r = melt_glitch_at(q, 1.0);
    vec4 g = melt_glitch_at(q, 0.0);
    vec4 b = melt_glitch_at(q, -1.0);
    float a = max(r.a, max(g.a, b.a));
    vec3 rgb = vec3(r.r, g.g, b.b);
    rgb = min(rgb, vec3(a));
    return vec4(rgb, a);
}
vec4 melt_glitch(vec2 q) {
    vec4 b = melt_glitch_full(q);
    vec2 e = melt_px();
    float lo = min(min(melt_glitch_full(q + vec2(e.x, 0.0)).a, melt_glitch_full(q - vec2(e.x, 0.0)).a), min(melt_glitch_full(q + vec2(0.0, e.y)).a, melt_glitch_full(q - vec2(0.0, e.y)).a));
    float edge = clamp((b.a - lo) * 1.6, 0.0, 1.0);
    float scan = 1.0 - 0.10 * step(0.5, fract(q.y * 90.0)) * smoothstep(0.0, 0.5, u_melt);
    return vec4(mix(b.rgb, MELT_INK * b.a, edge) * scan, b.a);
}

// --- CENDRE : le logo se consume du bas vers le haut ; les carres se retrecissent, prennent la couleur de la braise puis noircissent.
vec4 melt_ash(vec2 q) {
    float ar = (u_logo_rect.z * u_res.x) / max(u_logo_rect.w * u_res.y, 1.0);
    vec2 sc = vec2(ar, 1.0) * (34.0 * u_melt_scale);
    vec2 v = q * sc;
    vec2 id = floor(v);
    vec2 f = fract(v) - 0.5;
    float h = chash(id);
    float b = clamp(u_melt * 2.1 - (0.70 * (1.0 - q.y) + 0.30 * h), 0.0, 1.0);          // avancement de la combustion de cette case
    vec4 orig = melt_tex(q);
    float e = cells_edge(v, sc, 0.9);                                                        // la silhouette restante est fermee par un trait
    orig.rgb = mix(orig.rgb, MELT_INK * orig.a, e);
    if (b <= 0.001) {
        return orig;
    }
    float sz = 0.5 * (1.0 - smoothstep(0.30, 1.0, b));
    vec2 jit = (vec2(chash(id + 3.1), chash(id + 7.7)) - 0.5) * 0.35 * b;
    float d = max(abs(f.x - jit.x), abs(f.y - jit.y));
    float body = 1.0 - smoothstep(sz - 0.04, sz, d);
    vec4 cc = melt_tex((id + 0.5) / sc);
    vec3 col = cc.a > 0.004 ? cc.rgb / cc.a : vec3(1.0);
    vec3 ember = mix(col, u_melt_color * 1.15, smoothstep(0.05, 0.55, b));
    ember = mix(ember, vec3(0.12, 0.10, 0.14), smoothstep(0.65, 1.0, b));
    float rim = smoothstep(sz - 0.14, sz - 0.06, d) * body;
    vec3 rgb = mix(ember, MELT_INK, rim * 0.85);
    float a = body * smoothstep(0.1, 0.5, cc.a);
    vec4 blocks = vec4(rgb * a, a);
    return mix(orig, blocks, smoothstep(0.0, 0.12, b));
}

vec4 melt_variant(vec2 q) {
    if (u_melt_style > 2.5) {
        return melt_ash(q);
    }
    if (u_melt_style > 1.5) {
        return melt_glitch(q);
    }
    return melt_wax(q);
}

// Ecart d'ecran -> ecart dans la texture du logo (rotation, puis taille). Lineaire : sert aussi aux derivees.
vec2 logo_uv_delta(vec2 d) {
    if (u_logo_cs.y != 0.0) {
        vec2 px = d * u_res;                                                 // la rotation se fait en pixels (pas d'etirement)
        d = vec2(u_logo_cs.x * px.x + u_logo_cs.y * px.y, -u_logo_cs.y * px.x + u_logo_cs.x * px.y) / u_res;
    }
    return d / (2.0 * u_logo_rect.zw);
}

vec4 logo_at(vec2 p) {
    vec2 q = logo_uv_delta(p - u_logo_rect.xy) + 0.5;
    float inside = step(0.0, q.x) * step(q.x, 1.0) * step(0.0, q.y) * step(q.y, 1.0);
    if (u_melt_style > 0.5 && u_melt > 0.001 && inside > 0.5) {
        return mix(melt_tex(q), melt_variant(q), u_melt_fade);
    }
    float n = 1.0;
    if (u_melt > 0.001 && inside > 0.5) {
        n = melt_field(q);
        q.y -= u_melt * 0.025 * (1.0 - n);                 // la matiere qui cede s'affaisse un peu
    }
    // Derivees explicites, jamais texture() ici : le contour lumineux appelle `logo_at` sous un `if` qui diverge, ou le niveau de mipmap de texture() est
    // indefini (des pixels changeaient au hasard d'un dessin a l'autre). La position est lineaire : ses derivees sont le pas d'un pixel, sans dFdx (moins cher).
    vec4 c = textureGrad(u_logo, clamp(q, 0.0, 1.0), logo_uv_delta(vec2(1.0 / u_res.x, 0.0)), logo_uv_delta(vec2(0.0, 1.0 / u_res.y)));
    c.rgb *= mix(1.0, c.a, u_logo_straight);
    if (u_fill_k.x > 0.5 && inside > 0.5) {
        float matter = fill_matter(q);
        if (u_fill_k.z > 0.5) {                                              // lettres transparentes : le bord reste, la matiere remplit l'interieur
            float inner = fill_inner(q);
            vec2 rr0 = textureLod(u_text_rank, clamp(q, 0.0, 1.0), 0.0).rg;
            float edge = clamp(c.a - inner, 0.0, 1.0) * smoothstep(0.0, FILL_SOFT, u_fill_t.x - rr0.x * u_fill_t.y - rr0.y * u_fill_t.z);   // le contour arrive avec le front
            float want = clamp(edge + matter * inner, 0.0, 1.0);
            float band = front_band(q);
            vec3 txt = c.rgb / max(c.a, 0.001);                              // couleur du texte (droite)
            float a0 = c.a;
            c *= clamp(want / max(c.a, 0.001), 0.0, 1.0);
            if (band > 0.0) {                                                // le bord du front : ligne pleine de la couleur du texte
                c = mix(c, vec4(txt * a0, a0), band);
            }
        } else {                                                             // lettres pleines : la matiere assombrit
            c.rgb *= 1.0 - u_fill_k.y * max(matter, front_band(q));         // la ligne du front a la couleur du motif (noire), comme en mode transparent
        }
    }
    float ola_f = 1.0;
    if (u_ola.x > 0.5 && inside > 0.5) {
        // les lettres eteintes disparaissent vraiment (avant les cellules, la fonte, la mosaique et le contour lumineux)
        ola_f = ola_alpha(textureLod(u_text_rank, clamp(q, 0.0, 1.0), 0.0).r, u_ola.y, u_ola.z, u_ola.w);
        c *= ola_f;
    }
    if (u_text_border.x > 0.0 && inside > 0.5) {                             // fine bordure noire autour du texte (elle s'eteint avec la vague de lettres)
        float ring = text_ring(q, textureLod(u_logo, clamp(q, 0.0, 1.0), 0.0).a * ola_f) * (1.0 - c.a);
        c.a += ring;
    }
    if (u_cell > 0.001 && inside > 0.5) {
        c = logo_cells(q, c);
    }
    if (u_melt > 0.001 && inside > 0.5) {
        vec4 c_intact = c;                                              // le logo sans le liseré ni l'acide : le fondu de la fonte y revient (#388)
        float w = 0.07 + 0.22 * u_melt_edge;
        float m = u_melt * (1.0 + w + 0.03);
        float vis = smoothstep(m - 0.015, m + 0.015, n);                // matiere restante
        float band = 1.0 - smoothstep(m, m + w, n);                     // zone attaquee par l'acide
        float core = 1.0 - smoothstep(m, m + w * 0.30, n);              // coeur chaud de la lisiere
        vec3 acid = mix(u_melt_color, vec3(0.82, 1.0, 0.45), core * 0.6);
        float a0 = c.a;
        c.rgb *= vis;
        c.a *= vis;
        // La matiere pres des trous VIRE a l'acide (on remplace la couleur, sinon un logo blanc + additif
        // ne donne qu'un jaune pale), avec un liseré lumineux par-dessus. Jamais hors du logo.
        float tint = band * clamp(0.9 * u_melt_edge, 0.0, 1.0);
        c.rgb = mix(c.rgb, acid * c.a, tint);
        c.rgb += acid * band * vis * a0 * u_melt_edge * 0.35;
        c = mix(c_intact, c, u_melt_fade);
    }
    if (u_dissolve > 0.001 && inside > 0.5) {
        c = dissolve_blocks(q, c);
    }
    return c * inside;
}

void main() {
    // Rawvideo arrive haut en premier : on passe en origine HAUT gauche pour lire les textures.
    vec2 p = vec2(v_uv.x, 1.0 - v_uv.y);

    if (u_pass > 1.5) {
        f_color = logo_at(p);                         // passe 2 : le logo seul (premultiplie, sans opacite ni contour), pour `u_logo_pre`
        return;
    }
    if (u_pass > 0.5) {
        // Couche LOGO seule: rgb premultiplie + contour lumineux ajoute (alpha = celui du logo), pour
        // que le post-traitement la deforme independamment du fond puis la pose par-dessus.
        vec4 lg = (u_use_pre > 0.5 ? textureLod(u_logo_pre, vec2(p.x, 1.0 - p.y), 0.0) : logo_at(p)) * u_logo_opacity;   // premultiplie: on pondere les 4 canaux
        vec3 rgb = lg.rgb;

        // Contour lumineux : moyenne de l'alpha sur deux anneaux autour du pixel, gardee hors du logo.
        if (u_glow > 0.001) {
            float radius = mix(0.006, 0.03, u_bass) * u_glow_radius;
            vec2 asp = vec2(u_res.y / u_res.x, 1.0);
            float acc = 0.0;
            // Hors du rectangle du logo agrandi du rayon du contour, tous les echantillons seraient vides : on les saute
            // (la plupart des pixels de l'ecran, ~25 appels de logo_at chacun, cellules et fonte comprises).
            vec2 half_ext = u_logo_rect.zw;
            if (u_logo_cs.y != 0.0) {                                       // pivote : le carre englobant devient le cercle de la diagonale
                float diag = length(u_logo_rect.zw * u_res);
                half_ext = vec2(diag / u_res.x, diag / u_res.y);
            }
            vec2 reach = vec2(half_ext.x + radius * asp.x, half_ext.y + radius);
            vec2 away = abs(p - u_logo_rect.xy);
            if (away.x < reach.x && away.y < reach.y) {
                for (int i = 0; i < 12; i++) {
                    float ang = float(i) * 0.5235988;   // 2*pi/12
                    vec2 dir = vec2(cos(ang), sin(ang)) * asp;
                    vec2 pa = p + dir * radius;
                    vec2 pb = p + dir * radius * 0.5;
                    if (u_use_pre > 0.5) {
                        acc += textureLod(u_logo_pre, vec2(pa.x, 1.0 - pa.y), 0.0).a;      // texture sans mipmaps : niveau 0, explicite sous ce `if`
                        acc += textureLod(u_logo_pre, vec2(pb.x, 1.0 - pb.y), 0.0).a;
                    } else {
                        acc += logo_at(pa).a;
                        acc += logo_at(pb).a;
                    }
                }
            }
            float halo = clamp(acc / 24.0 * 1.6, 0.0, 1.0) * (1.0 - lg.a);
            rgb += u_glow_color * halo * u_glow * (0.25 + 0.75 * u_bass);
        }
        f_color = vec4(clamp(rgb, 0.0, 1.0), lg.a);
        return;
    }

    // Couche FOND: video ffmpeg ou motif genere.
    vec3 col = (u_bg_mode > 0.5) ? background_pattern(p) : texture(u_video, u_video_crop.xy + p * u_video_crop.zw).rgb;
    f_color = vec4(clamp(col, 0.0, 1.0), 1.0);
}
