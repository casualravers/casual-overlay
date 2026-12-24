#version 330

// Passe 2 : post-traitement de l'image entiere (wobble, ripple, aberration chromatique,
// glitch) + HUD de debug. Musique coupee => tous les u_fx_* effectifs valent 0 ou les
// niveaux audio valent 0 : l'image sort quasi identique a la scene.

uniform sampler2D u_scene;    // couche FOND (opaque)
uniform sampler2D u_logo;     // couche LOGO (rgba premultiplie, transparente hors logo)
uniform vec2  u_res;
uniform float u_time;

uniform float u_bass;
uniform float u_mid;
uniform float u_high;
uniform float u_rms;
uniform float u_beat;         // enveloppe 1 -> 0 apres chaque kick
uniform float u_since_beat;   // secondes depuis le dernier kick
uniform vec4 u_au_bg[4];      // audio vu par la couche fond / logo, UN vecteur par effet (0 ondulation, 1 onde de choc, 2 glitch, 3 aberration) : basses, aigus, kick, secondes depuis le kick
uniform vec4 u_au_logo[4];
// Noise : une "musique imaginaire" au hasard, ajoutee a l'audio reel pour les effets coches (u_nz_fx = wobble, onde,
// aberration, glitch). u_nz = houle 0..1, u_nz_beat = enveloppe du dernier coup, u_nz_since = secondes depuis ce coup,
// u_nz_amount = force (deja appliquee a u_nz / u_nz_beat).
uniform float u_nz;
uniform float u_nz_beat;
uniform float u_nz_since;
uniform float u_nz_amount;
uniform vec4  u_nz_fx;
uniform vec4  u_nz_gate_bg;    // #440 : 0 pour un effet dont la ligne de routage est coupee (None ou 0 %) : le Noise ne le contourne pas (ondulation, onde, aberration, glitch)
uniform vec4  u_nz_gate_logo;
uniform float u_csym;         // symetrie : 0 aucune, 1 miroir gauche, 2 miroir haut, 3 quatre quadrants, 4 kaleidoscope, 5 papillon, 6 rosace, 7 deux centres, 8 spirale, 9 nid d'abeille, 10 nuage de clones, 11-15 papier peint, 16 miroir glitch
uniform float u_cseg;         // segments du kaleidoscope / de la rosace / des deux centres / de la spirale
uniform float u_csym2;        // symetrie auto : type vers lequel on fond (u_cmix = avancement du fondu, 0 = aucun), ses segments, axe et cote du miroir glitch
uniform float u_cseg2;
uniform float u_cmix;
uniform float u_cgx;
uniform float u_cgs;
uniform float u_camount;      // intensite de la symetrie 0..1 (melange des coordonnees)
uniform float u_clogo;        // 1 = le logo est dessine hors symetrie
uniform float u_ccx;          // centre de la rosace (UV)
uniform float u_ccy;
uniform float u_ctile;        // taille des cellules (nid d'abeille) / nombre de copies (nuage)
uniform float u_crot;         // rotation du kaleidoscope (radians)
uniform float u_cpix;         // pixelisation 0..1 (0 = aucune ; au-dela : blocs de 2 a 8 px ecran, echelle logarithmique)
uniform float u_cwarp;        // deformation globale 0..1
uniform float u_ctime;        // temps de la composition (integre cote CPU)
uniform float u_trail;        // trainee : part de l'image precedente conservee
uniform sampler2D u_prev;     // image finale precedente
uniform float u_hue;          // teinte globale (radians) : rotation de couleur appliquee a tout (fond et logo)
uniform float u_strobe;      // eclair blanc court du strobe (1 -> 0 en 70 ms)
uniform float u_strobe_dark;    // seuil de luminosite : le strobe ne touche que les parties plus sombres (1 = tout)
uniform float u_foudre;       // foudre : intensite (0 = coupee, la texture n'est alors pas lue)
uniform sampler2D u_foudre_tex;   // foudre : rubans en pleine resolution (#413), mipmaps construites (halo)
uniform vec3 u_foudre_color;  // couleur du halo (le coeur est blanc)
uniform float u_foudre_new;   // 1 = style de #399 (couleur par segment dans la texture, derriere le logo, lumiere et deformation du fond) ; 0 = Classic, compose comme avant
uniform float u_foudre_glow;  // lueur de la respiration (1 = neutre)
uniform float u_foudre_spill; // part de la lumiere et de la deformation qui agit sur le fond
uniform float u_warmth;       // macro Warmth (#86) : -1 froid .. 0 rien .. 1 chaud
uniform float u_dark;         // macro Darkness : 0 rien .. 1 = seules les zones claires restent
uniform float u_dark_beat;    // enveloppe du kick (master de reactivite compris) : le seuil descend un peu
uniform float u_bg_level;     // master du fond : 0 = noir (logo seul), 1 = normal
uniform float u_trans;          // transition de scene : progression 0 -> 1 (-1 = aucune)
uniform float u_trans_kind;     // 0 = fondu enchaine, 1 = zoom avec aberration
uniform sampler2D u_trans_tex;  // image finale d'avant le changement de scene
uniform float u_flash;        // transition du VJ : 1 -> 0 en ~0,5 s (flash blanc + bandes de glitch)
uniform vec4  u_drop_uv;      // Drop (core/drop.py) : -, -, -, aspiration (> 0 vers le centre, < 0 expulsion)
uniform vec4  u_drop_fx;      // Drop : tranches decalees 0..1, negatif 0..1, graine des tranches, taille des blocs de la mosaique (px a 1080 de haut, 0 = rien)
uniform vec4  u_drop_light;   // Drop : assombrissement du blackout 0..1, explosion de lumiere coloree 0..1, sa teinte (radians), -

// Effets complementaires (#429 a #432, core/xfx.py) : onze effets sur TOUTE l'image composee. u_x_on = 0 : rien n'est calcule, l'image est identique a celle d'avant.
uniform float u_x_on;
uniform vec4  u_x_rc;         // chroma radial : x = intensite, y = courbe
uniform vec4  u_x_trail;      // traine RGB : x = quantite, y = persistance (part de l'image precedente gardee)
uniform vec4  u_x_kinv;       // kick invert / poster : x = enveloppe 0..1, y = mode (0 inverse, 1 posterise), z = niveaux, w = dosage
uniform vec4  u_x_shock[4];   // shockwave : x, y (uv), rayon (hauteurs d'ecran), force
uniform vec4  u_x_shock_w;    // x = epaisseur
uniform vec4  u_x_n;          // x = nombre d'anneaux de shockwave actifs, y = nombre de gouttes actives (les boucles s'arretent la : rien n'est lu pour les autres)
uniform vec4  u_x_drop[8];    // gouttes : x, y (uv), age 0..1, force
uniform vec4  u_x_slice;      // slice shift : x = amplitude, y = nombre de tranches, z = graine
uniform vec4  u_x_vhs;        // VHS : x = lignes, y = bruit, z = tremblement
uniform vec4  u_x_hold;       // stutter : x = 1 -> l'image precedente reste affichee
uniform vec4  u_x_jelly;      // jelly : x = deplacement du ressort (deja multiplie par la force), y = temps
uniform vec4  u_x_twist;      // twist : x = angle max (rad), y = rayon, z = rotation continue (rad)
uniform vec4  u_x_shear;      // shear wave : x = amplitude, y = ondulations, z = phase (rad)

// Intensite effective de chaque effet (interrupteur x intensite x intensite globale), une fois par
// couche : x = wobble, y = ripple, z = aberration chromatique, w = glitch. Avec des reglages identiques
// et un centre commun, le resultat est celui d'un post-traitement unique sur l'image composee.
uniform vec4  u_fx_bg;
uniform vec4  u_fx_logo;
uniform vec2  u_center_logo;  // centre de l'onde de choc / de l'aberration sur la couche logo (origine bas gauche)
uniform float u_salt_logo;    // decale le hasard du glitch du logo (0 = memes bandes que le fond)
uniform float u_logo_on;
uniform float u_layer_on;   // 1 si la couche logo contient quelque chose (logo ou doodles)

// Halo holographique: lumiere irisee a grande portee qui deforme le FOND autour du logo (le logo reste
// intact) et y traine de la poussiere d'etoiles. u_holo = 0 => coupe.
uniform float u_holo;         // interrupteur x reaction a l'audio (1 = normal, 0 = coupe)
uniform float u_holo_light;   // intensite de la lumiere irisee
uniform float u_holo_type;    // type de halo (#353, core/halo_types.py) : 0 contour, 1 oval (halo d'origine, champ de holo_legacy.frag), 2 sonar, 3 neon, 4 rays, 5 echo, 6 prism
uniform float u_holo_a;       // reglage A du type (0..1) : sonar ondes, neon tubes, rays rais, echo copies, prism ecart
uniform float u_holo_style;     // style de texture du halo (#364) : 0 holo (rien de change), 1 cartoon, 2 pastel ; toujours 0 pour Oval
uniform float u_holo_levels;    // paliers de luminosite (2 a 8)
uniform float u_holo_edge;      // nettete du bord entre deux paliers (0 doux, 1 franc)
uniform float u_holo_outline;   // lumiere retiree au bord des paliers (deja multipliee par STYLE_OUTLINE_MAX)
uniform float u_holo_sat;       // saturation des aplats (base du style x curseur)
uniform float u_holo_spread;    // variete des teintes (0 une seule, 1 tout le cercle)
uniform float u_holo_hue;       // teinte de base
uniform float u_holo_fill;      // opacite des aplats (#368) : 0 = lumiere ajoutee au fond (defaut), 1 = l'aplat remplace le fond
uniform vec2  u_holo_box;       // demi-boite du sujet (hauteurs d'ecran : x corrige de l'aspect), pour les formes propres de #371
uniform float u_holo_range;     // portee du halo en hauteurs d'ecran (celle du champ de distance)
uniform float u_holo_b;       // reglage B du type (0..1) : sonar largeur, neon ecart, rays longueur, echo espacement, prism rotation
uniform float u_holo_reach;   // portee (multiplicateur de l'etendue)
uniform float u_holo_warp;    // deformation du fond
uniform float u_holo_dust;    // quantite de poussiere d'etoiles
uniform float u_holo_phase;   // temps d'animation integre cote CPU
uniform vec2  u_holo_center;  // centre du logo (uv, origine bas gauche): origine de la derive de la poussiere
uniform sampler2D u_holo_tex; // champ holographique (holo.frag): r = distance log, gb = gradient

uniform float u_hud;              // 1 = affiche les barres de debug
uniform float u_fx_state[5];      // etat des 5 interrupteurs (pour le HUD)
uniform float u_gpu_ratio;        // budget GPU (#318) : temps GPU moyen / budget d'une image (barre du HUD)
uniform float u_gpu_level;        // -1 = pas de mesure (pas de barre), 0 = vert, 1 = orange, 2 = rouge

in vec2 v_uv;
vec2 cuv;                       // UV apres la composition (symetrie, pixelisation, deformation) : tout le reste les utilise
out vec4 f_color;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

// Onde de choc : en plus de la deformation, l'onde assombrit son passage (baisse de luminosite seule, la teinte ne change pas). Front
// lisse (le pic de l'ombre est arrondi, sans angle), traine douce derriere (sillage vers le centre). Meme cadence, meme centre et meme
// curseur que la deformation.
const float RIPPLE_DARK    = 0.70;                     // baisse de luminosite au plus fort (juste apres le kick, curseur a 1) : -70 %, jamais un noir complet
const float RIPPLE_FRONT   = 0.020;                    // le pic de l'ombre est un peu en avant du rayon de la deformation (distance corrigee de l'aspect)
const float RIPPLE_EDGE    = 0.060;                    // largeur de la montee devant le pic (plus petit = bord plus franc ; 0,010 = l'ancien bord net)
const float RIPPLE_TRAIL   = 0.14;                     // longueur de la traine douce derriere le pic

// Les quatre effets appliques a UNE couche (texture premultipliee: les 4 canaux suivent les memes UV).
// Aberration chromatique: chaque canal de couleur vient de son propre decalage; l'alpha est le plus
// grand des trois, pour ne pas laisser de frange sombre sur les bords d'un logo.
// `au[i]` (sauf le glitch, voir plus bas) = audio vu par l'effet i de cette couche (voir core/audio_layers.py) : x = basses, y = aigus, z = enveloppe du kick, w = secondes depuis le kick.
vec4 layer_fx(sampler2D tex, vec4 fx, vec2 center, float salt, vec2 disp, vec4 au[4], vec4 nzf) {      // nzf : couplage au Noise de CETTE couche (u_nz_fx x la coupure du routage)
    float aspect = u_res.x / u_res.y;
    vec2 uv = cuv;

    // 1. Wobble : ondulation sinusoidale des UV, amplitude = basses + coup au kick (kick_push).
    float bass_e = max(au[0].x, u_nz * nzf.x);
    uv += fx.x * bass_e * 0.012 *
          vec2(sin(uv.y * 18.0 + u_time * 2.3), cos(uv.x * 14.0 + u_time * 1.9));

    // 2. Ripple : onde de choc depuis le centre, rayon = temps ecoule depuis le kick.
    vec2 d = (uv - center) * vec2(aspect, 1.0);
    float dist = length(d);
    // Onde de choc: celle du dernier kick reel, ou du dernier coup du noise s'il est plus recent et coche.
    bool by_noise = nzf.y > 0.5 && u_nz_amount > 0.001 && u_nz_since < au[1].w;
    float since = by_noise ? u_nz_since : au[1].w;
    float strength = by_noise ? u_nz_amount : 1.0;
    float radius = since * 0.9;
    float w = (dist - radius) / 0.07;
    // L'onde s'eteint sur ~1 s (plus lentement que u_beat), donc visible pendant sa course.
    float ring = exp(-w * w) * clamp(1.0 - since, 0.0, 1.0);
    uv += (d / max(dist, 1e-4)) / vec2(aspect, 1.0) * ring * 0.05 * fx.y * strength;
    // Ombre : montee lisse devant le pic (smoothstep de largeur RIPPLE_EDGE), pic en RIPPLE_FRONT, traine douce derriere, meme extinction
    // en 1 s. La traine est exp(-(x/L)^1,5), pente nulle au pic : le sommet est arrondi (avec exp(-x/L) il y avait un angle) ; recalee
    // pour s'annuler a ~3 longueurs, le centre reste intact.
    float behind = (radius + RIPPLE_FRONT) - dist;                      // > 0 : derriere le pic (vers le centre), < 0 : devant
    float prof = smoothstep(-RIPPLE_EDGE, 0.0, behind) *
                 max(exp(-pow(max(behind, 0.0) / RIPPLE_TRAIL, 1.5)) - 0.05, 0.0) / 0.95;
    float ripple_k = clamp(prof * clamp(1.0 - since, 0.0, 1.0) * fx.y * strength, 0.0, 1.0);

    // 3. Glitch : bandes horizontales decalees. au[2] = (0, 0, force, tirage) : une attaque de la source = un tirage des bandes (#498,
    // core/audio_layers.GlitchTrigger). Les coups du noise et le flash du VJ, sans attaque, gardent l'horloge de 14 Hz.
    float gs = au[2].z * fx.w;
    float gn = max(step(0.45, u_nz_beat) * u_nz_beat * nzf.w * fx.w, u_flash * 0.9);
    float g = max(gs, gn);
    if (g > 0.001) {
        float tq = (gs >= gn ? au[2].w * 3.0 + 1.0 : floor(u_time * 14.0)) + salt;
        float band = floor(uv.y * 26.0);
        float hb = hash(vec2(band, tq));
        if (hb > 0.72) {
            uv.x += (hash(vec2(band, tq + 7.0)) - 0.5) * 0.16 * g;
        }
    }

    // 4. Aberration chromatique : canaux R/G/B decales depuis le centre, amplitude = kick.
    // `disp` (halo holographique) deforme le fond avec une legere dispersion spectrale: le rouge est
    // pousse plus loin que le bleu, d'ou les franges irisees. Toujours le niveau 0 des mipmaps (la couche
    // logo en a pour le halo): rien n'est flou.
    float beat_e = max(au[3].z, u_nz_beat * nzf.z);
    vec2 off = (uv - center) * 0.022 * beat_e * fx.z;
    if (u_x_rc.x > 0.001) {                  // chroma radial (#429) : l'ecart des canaux grandit du centre vers les bords (lineaire a carre selon la courbe)
        vec2 cc = uv - 0.5;
        float rr = length(cc * vec2(aspect, 1.0));
        off += cc * mix(rr, rr * rr, u_x_rc.y) * 0.045 * u_x_rc.x;
    }
    vec4 sr = textureLod(tex, uv + off + disp * 1.35, 0.0);
    vec4 sg = textureLod(tex, uv + disp, 0.0);
    vec4 sb = textureLod(tex, uv - off + disp * 0.65, 0.0);
    // Texture premultipliee : on assombrit les couleurs (meme facteur sur les trois canaux : la teinte ne bouge pas), jamais l'opacite
    // (un logo sombre ne devient pas transparent).
    return vec4(vec3(sr.r, sg.g, sb.b) * (1.0 - RIPPLE_DARK * ripple_k), max(sr.a, max(sg.a, sb.a)));
}

// --- Halo holographique --------------------------------------------------------------------
// Le champ (distance "logarithmique" au logo + gradient) est calcule a basse resolution par holo.frag
// et lu ici en bilineaire. Le gradient donne la direction "vers le logo" : il sert de lentille
// (deformation du fond), de direction de derive pour la poussiere d'etoiles et de teinte irisee.
// Palette irisee tirant vers le metal : l'arc-en-ciel d'origine est melange (HOLO_METAL) a un reflet
// d'acier froid qui vire doucement au champagne, ce qui garde un peu d'irisation sans les couleurs vives.
const float HOLO_METAL = 0.70;       // part de metal (0 = arc-en-ciel d'origine, 1 = acier pur)
const float HOLO_SAT = 0.62;         // saturation de ce qui reste d'irisation
const float HOLO_DULL = 0.86;        // luminosite globale: un metal brosse, pas un neon
vec3 holo_palette(float t) {
    vec3 irid = 0.5 + 0.5 * cos(6.2831853 * (vec3(0.0, 0.33, 0.67) + t));
    irid = mix(vec3(dot(irid, vec3(0.299, 0.587, 0.114))), irid, HOLO_SAT);
    vec3 steel = mix(vec3(0.62, 0.69, 0.80), vec3(0.84, 0.79, 0.70), 0.5 + 0.5 * sin(6.2831853 * t * 0.5));
    return mix(irid, steel, HOLO_METAL) * HOLO_DULL;
}

// Poussiere d'etoiles sur une grille POLAIRE centree sur le logo : chaque anneau a son nombre de
// cellules, et tout l'ensemble derive vers l'exterieur (coordonnee radiale - temps), d'ou des etoiles
// qui s'eloignent du logo en laissant une courte traine radiale. Stable et lisse (aucune dependance au
// gradient du champ, qui serait bruite).
float dust_layer(vec2 px, vec2 c, float cell, float stretch, float speed, float seed) {
    vec2 d = px - c;
    float r = length(d);
    float a = r / (cell * stretch) - u_holo_phase * speed;
    float ia = floor(a);
    float ring_r = max((ia + u_holo_phase * speed + 0.5) * cell * stretch, cell);
    float n = max(floor(6.2831853 * ring_r / cell), 6.0);                   // cellules sur cet anneau
    float b = atan(d.y, d.x) / 6.2831853 * n;
    vec2 id = vec2(ia, floor(b));
    float h = hash(id + seed);
    float present = step(0.45, h) * (0.3 + 0.7 * hash(id + seed + 5.3));         // grains d'intensites variees
    vec2 o = (vec2(hash(id + seed + 3.1), hash(id + seed + 7.7)) - 0.5) * 0.6;
    vec2 f = vec2(fract(a), fract(b)) - 0.5 - o;
    // grain diffus : coeur doux (chute quadratique, pas de bord net), legerement etire le long du rayon
    float core = smoothstep(0.55, 0.0, length(vec2(f.x, f.y * stretch / 1.4)));
    core *= core;
    float twinkle = 0.45 + 0.55 * sin(u_time * (1.5 + 3.0 * h) + h * 40.0);
    return present * core * twinkle;
}
// ---- Types de halo (#353) : memes formules que core/halo_types.py. Chacun rend la lumiere de base (intensite 1) a partir du champ : v = 1 contre le sujet, 0 a la portee.
bool holo_is(float t) { return abs(u_holo_type - t) < 0.5; }

vec3 halo_sonar(float v, vec3 irid) {                      // une onde (ou quelques-unes) qui part du contour et s'eteint en s'eloignant
    float n = 1.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 2.0 + 0.5);
    float w = 0.02 + 0.08 * clamp(u_holo_b, 0.0, 1.0);
    float s = 0.0;
    for (int k = 0; k < 3; k++) {
        if (float(k) >= n) break;
        float age = fract(u_holo_phase * 0.35 + float(k) / n);
        float d = (v - (1.0 - age)) / w;
        s += exp(-d * d) * pow(1.0 - age, 1.5);
    }
    return irid * s * 1.6;
}

vec3 halo_neon(float v, float hue) {                       // tubes fins a distance croissante du contour : coeur blanc, lueur coloree
    float n = 1.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 4.0 + 0.5);
    float gap = 0.06 + 0.18 * clamp(u_holo_b, 0.0, 1.0);
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 5; i++) {
        if (float(i) >= n) break;
        float lv = 1.0 - gap * float(i + 1);
        if (lv <= 0.02) break;
        float d = v - lv;
        float core = exp(-(d / 0.012) * (d / 0.012));
        float glow = 0.5 * exp(-(d / 0.05) * (d / 0.05));
        vec3 col = holo_palette(hue + float(i) * 0.15);
        acc += mix(col, vec3(1.0), 0.75) * core + col * glow;
    }
    return acc * 1.1;
}

// ---- Formes propres (#371) : Rays et les huit types de #363 ne passent plus par l'enveloppe du champ de distance au contour ; chacun trace sa forme
// depuis la BOITE du sujet (centre u_holo_center, demi-dimensions u_holo_box, en hauteurs d'ecran) et la portee u_holo_range.
vec2 halo_d(vec2 uv) { return (uv - u_holo_center) * vec2(u_res.x / u_res.y, 1.0); }
float halo_bd(vec2 d) {                                    // distance (hauteurs d'ecran) a la boite du sujet : 0 dedans
    vec2 q = abs(d) - u_holo_box;
    return length(max(q, 0.0));
}
float halo_env(float bd) { return 1.0 - smoothstep(0.7, 1.0, bd / max(u_holo_range, 1e-4)); }     // rien au-dela de la portee

vec3 halo_rays(vec2 uv, float v, vec3 irid) {              // eventail de coins pleins qui partent de la boite du sujet, evases vers l'exterieur
    float count = 6.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 42.0 + 0.5);
    float len = 0.35 + 0.65 * clamp(u_holo_b, 0.0, 1.0);
    vec2 d = halo_d(uv);
    float bd = halo_bd(d);
    float L = max(u_holo_range * len, 1e-4);
    float c = 0.5 + 0.5 * cos(count * atan(d.y, d.x) + u_holo_phase * 0.4);
    float m = smoothstep(0.62, 0.7, c);
    float rad = 1.0 - smoothstep(0.2, 1.0, bd / L);
    return mix(vec3(1.0, 0.86, 0.58), irid, 0.3) * m * rad * 0.9;
}

vec3 halo_echo(vec2 uv, float v, float hue) {              // copies decalees et attenuees du sujet, sur un cercle qui tourne
    float n = 2.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 6.0 + 0.5);
    float sp = 0.015 + 0.075 * clamp(u_holo_b, 0.0, 1.0);
    float aspect = u_res.x / u_res.y;
    vec3 acc = vec3(0.0);
    for (int k = 1; k <= 8; k++) {
        if (float(k) > n) break;
        float th = u_holo_phase * 0.7 + float(k) * 0.45;
        vec2 q = uv - sp * float(k) * vec2(cos(th), sin(th)) / vec2(aspect, 1.0);
        if (q.x < 0.0 || q.x > 1.0 || q.y < 0.0 || q.y > 1.0) continue;
        float fade = pow(1.0 - float(k) / (n + 1.0), 1.5);
        acc += holo_palette(hue + float(k) * 0.12) * textureLod(u_logo, q, 0.0).a * fade;
    }
    return acc * 0.7;
}

vec3 halo_prism(vec2 uv, vec2 toward, float env, vec3 irid) {   // spectre le long du contour : la silhouette lue a 6 decalages vers le sujet, une couleur par bande
    float split = 0.006 + 0.04 * clamp(u_holo_a, 0.0, 1.0);
    float spin = (clamp(u_holo_b, 0.0, 1.0) - 0.5) * 6.2831853;
    vec2 dir = vec2(cos(spin) * toward.x - sin(spin) * toward.y, sin(spin) * toward.x + cos(spin) * toward.y);
    vec2 step_uv = dir * vec2(1.0, u_res.x / u_res.y) * split / 6.0;     // meme convention que la deformation du fond : isotrope a l'ecran
    vec3 acc = vec3(0.0);
    float prev = 0.0;
    for (int j = 0; j < 6; j++) {
        float al = textureLod(u_logo, clamp(uv + step_uv * float(j + 1), 0.0, 1.0), 0.0).a;
        float band = max(al - prev, 0.0);                                // 1 seulement dans la bande j (au-dela de la bande j - 1)
        prev = max(prev, al);
        acc += (0.5 + 0.5 * cos(6.2831853 * (float(j) / 6.0 * 0.8 + vec3(0.0, 0.33, 0.67)))) * band;
    }
    return acc * 1.5 + irid * env * 0.1;
}

// ---- Types de #363 : memes formules que core/halo_types.py (reglages A / B -> valeurs reelles). Prism et Echo partent du champ (v = 1 contre le sujet, 0 a la portee) ; Rays et les huit suivants tracent leur forme depuis la boite du sujet (#371).
float halo_vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

vec3 halo_sparks(vec2 uv, float hue) {                      // particules qui partent des deux extremites horizontales de la boite et s'eloignent presque a l'horizontale en s'eteignant
    float cnt = 8.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 16.0 + 0.5);
    float spd = 0.25 + 1.25 * clamp(u_holo_b, 0.0, 1.0);
    vec2 d = halo_d(uv);
    if (abs(d.x) < u_holo_box.x + 0.005 || abs(d.x) > u_holo_box.x + u_holo_range || abs(d.y) > u_holo_box.y * 0.6 + 0.35 * u_holo_range) return vec3(0.0);   // les particules ne vivent que de part et d'autre de la boite : le reste de l'ecran ne paie pas la boucle
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 24; i++) {
        if (float(i) >= cnt) break;
        float fi = float(i);
        float t = u_holo_phase * spd + hash(vec2(fi, 1.3));
        float age = fract(t);
        vec2 seed = vec2(fi, floor(t));                                   // une nouvelle trajectoire a chaque cycle
        float side = hash(vec2(fi, 2.7)) > 0.5 ? 1.0 : -1.0;
        float travel = u_holo_range * (0.35 + 0.65 * hash(seed + 7.9));
        vec2 pos = vec2(side * (u_holo_box.x + 0.035 + travel * age), (hash(seed + 3.1) - 0.5) * 1.1 * u_holo_box.y + (hash(seed + 5.3) - 0.5) * 0.6 * u_holo_range * age);
        float r = (0.006 + 0.007 * hash(seed + 9.1)) * (1.0 - 0.5 * age);
        float k = length(d - pos) / r;
        acc = max(acc, mix(vec3(1.0, 0.62, 0.22), holo_palette(hue + hash(vec2(fi, 4.4))), 0.25) * exp(-k * k) * (1.0 - age) * smoothstep(0.0, 0.18, age));      // naissance en fondu, a l'exterieur de la boite : jamais coupee par le sujet, particules qui se chevauchent sans se sommer (#374)
    }
    return acc * 2.2;
}

vec3 halo_arcs(vec2 uv, float v, vec3 irid) {              // filaments electriques zigzags qui jaillissent de points du bord de la boite et changent de place plusieurs fois par seconde
    float n = 1.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 5.0 + 0.5);
    float jit = 0.02 + 0.16 * clamp(u_holo_b, 0.0, 1.0);
    vec2 d = halo_d(uv);
    float tq = floor(u_holo_phase * 6.0);
    float acc = 0.0;
    for (int k = 0; k < 6; k++) {
        if (float(k) >= n) break;
        float fk = float(k);
        float a0 = hash(vec2(fk, tq)) * 6.2831853 - 3.1415927;
        vec2 dir = vec2(cos(a0), sin(a0));
        vec2 ad = max(abs(dir), vec2(1e-3));
        float s0 = min(u_holo_box.x / ad.x, u_holo_box.y / ad.y);        // distance du centre au bord de la boite dans cette direction
        float len = u_holo_range * (0.35 + 0.5 * hash(vec2(fk + 7.0, tq)));
        float s = dot(d, dir) - s0;
        float lat = dot(d, vec2(-dir.y, dir.x));
        float zig = jit * u_holo_range * 0.8 * (0.6 * sin(s * 85.0 + fk * 3.1 + u_holo_phase * 40.0) + 0.4 * sin(s * 210.0 - fk * 1.7 + u_holo_phase * 55.0));
        float e = (lat - zig) / 0.0035;
        float e2 = (lat - zig) / 0.016;
        float along = smoothstep(0.0, 0.02, s) * (1.0 - smoothstep(len * 0.7, len, s));
        float flick = 0.6 + 0.4 * hash(vec2(fk, floor(u_time * 30.0)));
        acc += (exp(-e * e) + 0.3 * exp(-e2 * e2)) * along * flick;
    }
    return mix(vec3(0.82, 0.9, 1.0), irid, 0.25) * acc * 1.4;
}

vec3 halo_aurora(vec2 uv, float v) {                       // larges rubans ondules qui traversent le cadre derriere le sujet, deux teintes
    float n = 2.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 4.0 + 0.5);
    float sw = 0.3 + 1.7 * clamp(u_holo_b, 0.0, 1.0);
    vec2 d = halo_d(uv);
    float span = u_holo_box.y + 0.5 * u_holo_range;           // demi-hauteur occupee par les rubans
    vec3 acc = vec3(0.0);
    for (int k = 0; k < 6; k++) {
        if (float(k) >= n) break;
        float fk = float(k);
        float yc = ((fk + 0.5) / n - 0.5) * 1.6 * span + 0.25 * span * sin(d.x * (2.5 + 0.8 * fk) + u_holo_phase * sw * (1.0 + 0.3 * fk) + fk * 1.9);
        float th = 0.5 * span / n + 0.012;
        float a = 1.0 - smoothstep(th * 0.55, th, abs(d.y - yc));
        vec3 col = mix(vec3(0.2, 1.0, 0.6), vec3(0.7, 0.35, 1.0), fract(fk * 0.37 + 0.3 * sin(u_holo_phase)));
        acc += col * a * 0.6;
    }
    return acc;
}

vec3 halo_halftone(vec2 uv, float hue) {                   // trame de points serree le long de la boite du sujet, qui rapetissent en s'eloignant
    float cell = (5.0 + 11.0 * clamp(u_holo_a, 0.0, 1.0)) * u_res.y / 720.0;
    float k = 0.6 + 1.4 * clamp(u_holo_b, 0.0, 1.0);
    vec2 px = uv * u_res / cell;
    vec2 id = floor(px);
    float bc = halo_bd(halo_d((id + 0.5) * cell / u_res));
    float s = 1.0 - clamp(bc / (0.35 * u_holo_range), 0.0, 1.0);
    float rad = 0.5 * pow(s, 1.0 / k);
    float dot_ = 1.0 - smoothstep(rad - 0.08, rad, length(fract(px) - 0.5));
    return holo_palette(hue + s * 0.3) * dot_ * step(0.02, s) * 1.6;
}

vec3 halo_grid(vec2 uv, float v, float hue) {              // grille fine sur la boite du sujet elargie, qui s'efface vers l'exterieur ; un balayage la parcourt
    float cell = (8.0 + 24.0 * clamp(u_holo_a, 0.0, 1.0)) * u_res.y / 720.0;
    float wd = 0.06 + 0.2 * clamp(u_holo_b, 0.0, 1.0);
    vec2 g = fract(uv * u_res / cell);
    g = min(g, 1.0 - g);
    float line = 1.0 - smoothstep(0.0, wd, min(g.x, g.y));
    float t = halo_bd(halo_d(uv)) / max(u_holo_range, 1e-4);
    float scan = exp(-((t - fract(u_holo_phase * 0.5)) / 0.08) * ((t - fract(u_holo_phase * 0.5)) / 0.08));
    return mix(vec3(0.2, 0.9, 1.0), holo_palette(hue), 0.3) * line * ((1.0 - smoothstep(0.0, 0.7, t)) * 0.95 + 1.2 * scan * (1.0 - smoothstep(0.5, 1.0, t)));
}

vec3 halo_corona(vec2 uv, float v) {                       // anneau elliptique de fins rais autour de la boite, comme un soleil ; la longueur des rais ondule
    float n = 4.0 * (5.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 19.0 + 0.5));
    float len = 0.3 + 0.7 * clamp(u_holo_b, 0.0, 1.0);
    vec2 q = halo_d(uv) / (u_holo_box + vec2(0.2 * u_holo_range));
    float e = length(q);                                       // 1 sur l'ellipse
    float ang = atan(q.y, q.x);
    float sp = pow(0.5 + 0.5 * sin(ang * n + u_holo_phase * 1.3 + 2.0 * sin(ang * 3.0 - u_holo_phase * 0.7)), 6.0);
    float flen = 0.1 + 0.4 * len * (0.5 + 0.5 * sin(ang * 7.0 + u_holo_phase));
    float ray = sp * smoothstep(-0.015, 0.015, e - 1.0) * (1.0 - smoothstep(0.0, flen, e - 1.0));
    float ring = exp(-((e - 1.0) / 0.02) * ((e - 1.0) / 0.02));
    vec3 col = mix(vec3(1.0, 0.9, 0.4), vec3(1.0, 0.35, 0.05), clamp((e - 1.0) / 0.3, 0.0, 1.0));
    return col * (ray * 2.2 + ring * 0.9);
}

vec3 halo_smoke(vec2 uv, float v) {                        // bulles translucides de tailles variees qui montent autour de la boite
    float sc = 2.0 + 8.0 * clamp(u_holo_a, 0.0, 1.0);
    float rise = 0.1 + 0.9 * clamp(u_holo_b, 0.0, 1.0);
    float cs = 0.55 / sc;                                      // cote d'une cellule, en hauteurs d'ecran
    vec2 p = halo_d(uv);
    p.y -= u_holo_phase * rise * 0.3;
    vec2 id = floor(p / cs);
    vec2 f = fract(p / cs);
    if (hash(id + 1.3) > 0.55) return vec3(0.0);               // une cellule sur deux environ porte une bulle
    float r = 0.12 + 0.22 * hash(id + 2.2);
    vec2 c = 0.5 + (vec2(hash(id + 4.1), hash(id + 8.8)) - 0.5) * (1.0 - 2.0 * r - 0.04);
    float dist = length(f - c);
    float fill = (1.0 - smoothstep(r - 0.02, r, dist)) * 0.35;
    float rim = exp(-((dist - r) / 0.02) * ((dist - r) / 0.02)) * 0.6;
    return vec3(0.75, 0.8, 0.9) * (fill + rim) * 1.5;
}

vec3 halo_glitch(vec2 uv, float v) {                       // bandes horizontales : le sujet lu decale a gauche (cyan) et a droite (magenta), sans lueur de fond
    float ns = 6.0 + floor(clamp(u_holo_a, 0.0, 1.0) * 26.0 + 0.5);
    float sh = 0.01 + 0.09 * clamp(u_holo_b, 0.0, 1.0);
    float row = floor(uv.y * ns);
    float tq = floor(u_holo_phase * 5.0);
    float on = max(step(0.3, hash(vec2(row, tq))), step(abs(row - floor(ns * 0.5)), 0.5));   // la bande du milieu est toujours decalee : le glitch ne disparait jamais
    float ofs = (hash(vec2(row + 11.0, tq)) - 0.5) * 3.2 * sh * on * u_res.y / u_res.x;
    float a1 = textureLod(u_logo, vec2(clamp(uv.x - ofs, 0.0, 1.0), uv.y), 0.0).a;
    float a2 = textureLod(u_logo, vec2(clamp(uv.x + ofs, 0.0, 1.0), uv.y), 0.0).a;
    return (vec3(0.0, 0.9, 1.0) * a1 + vec3(1.0, 0.15, 0.85) * a2) * on * 1.2;
}

// Style de texture (#364) : la lumiere du type (apres gain, plafond et compression) devient des aplats. Miroir : core.halo_types.style_level.
vec3 halo_hsv(float h, float s) {
    vec3 p = abs(fract(vec3(h) + vec3(0.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0);
    return mix(vec3(1.0), clamp(p - 1.0, 0.0, 1.0), s);
}
vec3 halo_texture(vec3 hl, out float cov) {
    float m = max(hl.r, max(hl.g, hl.b));
    float n = clamp(floor(u_holo_levels + 0.5), 2.0, 8.0);
    float x = (1.0 - exp(-1.4 * max(m, 0.0))) * n;                  // force ramenee dans [0, n)
    float k = floor(x);
    float f = x - k;
    float w = 0.5 * (1.0 - clamp(u_holo_edge, 0.0, 1.0)) + 0.01;
    float q = (k + smoothstep(0.5 - w, 0.5 + w, f)) / n;            // niveau aplati : plat sur chaque palier, marche au bord
    float band = floor(x + 0.5);                                    // numero du palier : sa couleur est franche, elle derive doucement avec le temps
    float h = u_holo_hue + u_holo_spread * (band / n * 0.85 + u_holo_phase * 0.15);
    float cover = smoothstep(0.0, 0.5 / n, q);                      // rien la ou la lumiere est nulle
    cov = cover * u_holo_fill;                                      // part du fond remplacee par l'aplat (#368)
    float val = u_holo_style > 1.5 ? 0.72 + 0.28 * q : 0.5 + 0.5 * q;   // aplats clairs : jamais de palier sombre ; pastel : plancher plus haut
    vec3 col = halo_hsv(h, clamp(u_holo_sat, 0.0, 1.0)) * val * cover;
    float ew = clamp(fwidth(x) * 0.8, 0.004, 0.12);                  // le contour fait environ 1,5 pixel d'ecran
    float edge = 1.0 - smoothstep(0.0, ew, abs(f - 0.5));
    return max(col - vec3(u_holo_outline * edge), vec3(-u_holo_outline));
}
void holo(vec2 uv, out vec2 disp, out vec3 light, out float cov) {
    cov = 0.0;
    vec4 field = texture(u_holo_tex, uv);
    float v = field.r;
    vec2 g = field.gb;
    // Pas de lumiere ni de deformation DANS le logo (field.a = sa densite locale): un logo a traits fins
    // reste net, le halo ne s'etale qu'autour de lui.
    float open_ = 1.0 - smoothstep(0.015, 0.16, field.a);
    vec2 toward = g / max(length(g), 1e-5);                               // vers le logo
    float ph = u_holo_phase * 6.2831853;
    float env = smoothstep(0.0, 0.55, v) * (1.0 - 0.35 * v);             // nul loin (sans bord net), fort pres du logo

    // Deformation du fond: ondes concentriques qui se propagent depuis le logo (le fond est pousse
    // vers / loin du logo selon la phase), comme une lentille holographique.
    bool own = holo_is(4.0) || u_holo_type > 6.5;                          // formes propres (#371)
    bool own_fx = own || holo_is(5.0) || holo_is(6.0);                     // deformation et poussiere : suivent la lumiere du type (formes propres, Echo, Prism), pas l'enveloppe du champ ; Contour, Sonar, Neon et Oval gardent la leur
    float shape = 0.0;                                                     // force locale de la lumiere du type (remplie plus bas pour les formes propres)
    float wave = sin(v * 24.0 - ph * 2.0);
    disp = toward * u_holo_warp * u_holo * 0.028 * wave * env * open_ * vec2(1.0, u_res.x / u_res.y);
    if (own_fx) disp = vec2(0.0);

    // Lumiere irisee: franges (courbes de niveau du champ) sur un voile doux; teinte = distance +
    // direction (sans coupure d'angle) + temps.
    float hue = v * 1.4 + u_holo_phase * 1.5 + toward.x * 0.22 + toward.y * 0.12;
    vec3 irid = holo_palette(hue);
    if (holo_is(1.0)) {                              // Oval : le halo d'origine (#291), formule d'avant #240 / #278, sans plafond ni compression
        float fringe0 = pow(0.5 + 0.5 * sin(v * 30.0 - ph * 3.0), 3.0);
        light = irid * (0.32 * env + 1.5 * fringe0 * env * env) * u_holo_light * u_holo * open_;
    } else {
        // Plafond de la lumiere lointaine (#240, core.holo.light_gain) : jusqu'a l'intensite 1 rien ne change ; au-dela, le surplus ne s'applique que pres
        // du sujet (v >= 0,85), la lumiere de la portee reste a celle de l'intensite 1 : la forme du sujet reste lisible meme a forte intensite et au kick.
        float inten = u_holo_light * u_holo;
        float gain = min(inten, 1.0) + (inten - min(inten, 1.0)) * smoothstep(0.0, 0.85, v);
        // Hautes intensites (#278, core.holo.halo_extra / fringe_power / halo_light) : franges plus creusees, couleur plus saturee, puis genou doux sur le
        // canal le plus fort (teinte conservee) : plus de blanc sature. Tout est nul jusqu'au gain 1.
        float extra = clamp((gain - 1.0) / 2.0, 0.0, 1.0);
        vec3 hl;
        if (holo_is(0.0)) {                          // Contour : le halo actuel
            float fringe = pow(0.5 + 0.5 * sin(v * 30.0 - ph * 3.0), 3.0 + 2.0 * extra);
            hl = irid * (0.32 * env + 1.5 * fringe * env * env) * gain;
        } else {                                     // types de #353 : lumiere de base du type, puis la meme queue (gain, plafond, compression) ; rien hors de la portee
            vec3 base;
            if (holo_is(2.0)) base = halo_sonar(v, irid);
            else if (holo_is(3.0)) base = halo_neon(v, hue);
            else if (holo_is(4.0)) base = halo_rays(uv, v, irid);
            else if (holo_is(5.0)) base = halo_echo(uv, v, hue);
            else if (holo_is(7.0)) base = halo_sparks(uv, hue);
            else if (holo_is(8.0)) base = halo_arcs(uv, v, irid);
            else if (holo_is(9.0)) base = halo_aurora(uv, v);
            else if (holo_is(10.0)) base = halo_halftone(uv, hue);
            else if (holo_is(11.0)) base = halo_grid(uv, v, hue);
            else if (holo_is(12.0)) base = halo_corona(uv, v);
            else if (holo_is(13.0)) base = halo_smoke(uv, v);
            else if (holo_is(14.0)) base = halo_glitch(uv, v);
            else base = halo_prism(uv, toward, env, irid);
            bool own = holo_is(4.0) || u_holo_type > 6.5;          // formes propres (#371) : Rays et les huit types de #363 tracent leur forme depuis la boite du sujet, pas depuis le champ
            hl = base * (own ? halo_env(halo_bd(halo_d(uv))) : smoothstep(0.0, 0.1, v)) * gain;
        }
        shape = clamp(max(hl.r, max(hl.g, hl.b)), 0.0, 1.0);
        if (own_fx) disp = toward * u_holo_warp * u_holo * 0.028 * sin(ph * 2.0 + shape * 8.0) * shape * open_ * vec2(1.0, u_res.x / u_res.y);     // lentille locale : le fond ne se deforme que la ou le type est lumineux
        if (extra > 0.0) {
            float lum = dot(hl, vec3(0.299, 0.587, 0.114));
            hl = max(vec3(lum) + (hl - lum) * (1.0 + 0.4 * extra), 0.0);
            float knee = mix(1.0, 0.6, clamp(extra / 0.25, 0.0, 1.0));
            float m = max(hl.r, max(hl.g, hl.b));
            if (m > knee) {
                float room = max(1.0 - knee, 1e-5);
                hl *= (knee + room * (1.0 - exp(-(m - knee) / room))) / m;
            }
        }
        if (u_holo_style > 0.5) hl = halo_texture(hl, cov);               // style de texture (#364) : un seul endroit pour les quinze types
        light = hl * open_;
        cov *= open_;                                                      // jamais de remplacement du fond DANS le sujet (comme la lumiere)
    }

    // Poussiere d'etoiles : deux couches (fine et large) qui derivent le long des lignes de champ,
    // allongees en traine, plus denses pres du logo.
    vec2 px = uv * u_res;
    float scale = u_res.y / 720.0;
    vec2 c = u_holo_center * u_res;
    // Une poussiere de grains minuscules (3 a 8 px) dont la densite suit des voiles lents qui ondulent et
    // derivent : l'ensemble se lit comme un fluide fait de grains plutot que comme des etoiles isolees.
    vec2 dd = px / scale - c / scale;
    float flow = 0.5 + 0.5 * sin(dot(dd, vec2(0.011, 0.007)) - u_holo_phase * 3.0
                                 + 2.0 * sin(dd.y * 0.013 - u_holo_phase * 2.0)
                                 + 2.0 * sin(dd.x * 0.009 + u_holo_phase * 1.5));
    flow = 0.12 + 0.88 * smoothstep(0.2, 0.95, flow);
    float dust = dust_layer(px, c, 3.2 * scale, 1.2, 0.9, 0.0)
               + 0.8 * dust_layer(px, c, 5.0 * scale, 1.2, 0.6, 11.0)
               + 0.6 * dust_layer(px, c, 8.0 * scale, 1.2, 0.35, 23.0);
    light += holo_palette(hue + 0.3) * dust * flow * (0.25 + 0.75 * (own_fx ? shape : v)) * smoothstep(0.0, own_fx ? 0.2 : 0.25, own_fx ? shape : v) * u_holo_dust * u_holo * 2.6 * open_;
}
// Repli en miroir d'un point hors cadre : jamais ecrase sur le bord.
vec2 frame_mirror(vec2 p) {
    return 1.0 - abs(1.0 - mod(p, 2.0));
}
// Rosace : le plan (centre sur l'origine, aspect corrige) est replie en `seg` secteurs en miroir (continu aux plis, sans couture).
vec2 fold_rosette(vec2 q, float seg, float rot) {
    float r = length(q);
    float s = 6.2831853 / max(seg, 2.0);
    float a = atan(q.y, q.x) + rot;
    a = abs(mod(a, s) - s * 0.5);
    return r * vec2(cos(a), sin(a));
}
// Onde triangulaire de periode 2a, a valeurs dans [0, a] : continue (repli en miroir d'une coordonnee).
float tri_wave(float x, float a) {
    return a - abs(a - mod(x, 2.0 * a));
}
// Repli dans le triangle equilateral de cote 1 (sommets (0,0), (1,0), (0.5,0.866)) du reseau triangulaire : les trois familles de droites sont d'abord
// ramenees par ondes triangulaires (pour les points loin du triangle), puis des reflexions sur les cotes finissent le travail.
vec2 fold_tri(vec2 p) {
    const float H = 0.8660254;
    const vec2 n1 = vec2(0.0, 1.0);
    const vec2 n2 = vec2(0.8660254, -0.5);
    const vec2 n3 = vec2(-0.8660254, -0.5);
    for (int i = 0; i < 2; i++) {
        float s = dot(p, n1) / H; p += n1 * H * (tri_wave(s, 1.0) - s);
        s = dot(p, n2) / H;       p += n2 * H * (tri_wave(s, 1.0) - s);
        s = dot(p, n3) / H;       p += n3 * H * (tri_wave(s, 1.0) - s);
    }
    for (int i = 0; i < 12; i++) {
        float d1 = dot(p, n1);
        if (d1 < 0.0) p -= 2.0 * d1 * n1;
        float d2 = dot(p, n2);
        if (d2 < 0.0) p -= 2.0 * d2 * n2;
        float d3 = dot(p - vec2(1.0, 0.0), n3);
        if (d3 < 0.0) p -= 2.0 * d3 * n3;
    }
    return p;
}
vec2 rot2(vec2 q, float a) {
    float c = cos(a), s = sin(a);
    return vec2(c * q.x - s * q.y, s * q.x + c * q.y);
}
// Une symetrie (valeur de comp_sym `sym`, `seg` segments) appliquee aux coordonnees ; 0 = rien. Pas de melange d'intensite ici.
vec2 sym_uv(vec2 p, float sym, float seg) {
    float aspect = u_res.x / u_res.y;
    vec2 asp = vec2(aspect, 1.0);
    if (sym > 0.5 && sym < 3.5) {              // miroirs : on garde la moitie gauche / haute
        if (sym < 1.5 || sym > 2.5) p.x = 0.5 - abs(p.x - 0.5);
        if (sym > 1.5) p.y = 0.5 - abs(p.y - 0.5);
    } else if (sym > 3.5 && sym < 4.5) {       // kaleidoscope : le plan est replie en seg secteurs
        vec2 q = fold_rosette((p - 0.5) * asp, seg, u_crot);
        p = q / asp + 0.5;
        p = frame_mirror(p);                                 // le repli sort du cadre (coins d'un cadre vertical : rayon > demi-largeur) : reflechi en miroir, jamais ecrase sur le bord
    } else if (sym > 15.5) {                                // miroir glitch (#267, lot 3) : l'axe saute d'une frappe a l'autre (axe u_cgx, cote u_cgs), changement net, jamais continu
        p.x = u_cgx - u_cgs * abs(p.x - u_cgx);
    } else if (sym > 4.5) {                       // symetries ajoutees (#267) : toutes en repli en miroir, sans couture
        vec2 q = (p - 0.5) * asp;
        if (sym < 5.5) {                                  // papillon : pli sur l'axe vertical, puis l'aile est retournee (180 deg) et tourne doucement
            q.x = abs(q.x);
            q.y = -q.y;
            q = rot2(q, u_crot);
            p = q / asp + 0.5;
        } else if (sym < 6.5) {                           // rosace : kaleidoscope dont le centre se regle
            vec2 c = (vec2(u_ccx, u_ccy) - 0.5) * asp;
            q = fold_rosette(q - c, seg, u_crot) + c;
            p = q / asp + 0.5;
        } else if (sym < 7.5) {                           // deux centres : deux rosaces qui tournent l'une autour de l'autre, fondues par la distance
            float ph = u_ctime * 0.35;
            vec2 o = 0.22 * vec2(cos(ph), sin(ph));
            vec2 q1 = fold_rosette(q - o, seg, u_crot) + o;
            vec2 q2 = fold_rosette(q + o, seg, -u_crot) - o;
            float w = smoothstep(-0.08, 0.08, length(q + o) - length(q - o));
            p = mix(q2, q1, w) / asp + 0.5;
        } else if (sym < 8.5) {                           // spirale : l'angle de lecture suit le logarithme du rayon (chaque tour decale et agrandi)
            float r = length(q);
            float a = atan(q.y, q.x) + u_crot + 0.55 * log(max(r, 0.02));
            float s = 6.2831853 / max(seg, 2.0);
            a = abs(mod(a, s) - s * 0.5);
            q = r * vec2(cos(a), sin(a));
            p = q / asp + 0.5;
        } else if (sym < 9.5) {                           // nid d'abeille : cellules hexagonales, chacune une rosace a 6 branches (miroir sur chaque bord : continu)
            float R = mix(0.07, 0.45, u_ctile);
            vec2 g = q / R;
            vec2 sz = vec2(1.0, 1.7320508);
            vec2 ga = mod(g, sz) - sz * 0.5;
            vec2 gb = mod(g - sz * 0.5, sz) - sz * 0.5;
            vec2 loc = dot(ga, ga) < dot(gb, gb) ? ga : gb;
            loc = fold_rosette(loc, 6.0, 0.0);
            p = loc * R * 1.5 / asp + 0.5;
        } else if (sym < 10.5) {                          // nuage de clones : le cadre pave en miroir sur un reseau tourne (les copies se touchent sans couture)
            float n = mix(2.0, 5.0, u_ctile);
            vec2 u = rot2(q, 0.45 + u_crot) / asp * n + 0.5;
            p = u;
        } else {                                             // papier peint (#267, lot 2) : groupes a miroirs, l'image est lue dans le domaine fondamental (continu, sans couture)
            float T = mix(0.10, 0.60, u_ctile);              // taille de la maille (hauteur d'ecran = 1)
            vec2 w = rot2(q, u_crot) / T;                    // en unites de maille
            vec2 loc;
            if (sym < 11.5) {                             // pm : miroirs verticaux seulement (bandes)
                loc = vec2(tri_wave(w.x, 1.0) - 0.5, w.y);
            } else if (sym < 12.5) {                      // pmm : miroirs horizontaux et verticaux (rectangles)
                loc = vec2(tri_wave(w.x, 1.0) - 0.5, tri_wave(w.y, 0.7) - 0.35);
            } else if (sym < 13.5) {                      // p4m : carres, plus les deux diagonales (triangles 45-45-90)
                vec2 s = vec2(tri_wave(w.x, 1.0), tri_wave(w.y, 1.0));
                if (s.x > s.y) s = s.yx;
                loc = s - 0.5;
            } else if (sym < 14.5) {                      // p3m1 : triangles equilateraux, miroir sur chaque cote
                loc = fold_tri(w) - vec2(0.5, 0.2886751);
            } else {                                         // p6m : hexagones, chacun une rosace a 6 branches (comme le nid d'abeille)
                vec2 sz = vec2(1.0, 1.7320508);
                vec2 ga = mod(w, sz) - sz * 0.5;
                vec2 gb = mod(w - sz * 0.5, sz) - sz * 0.5;
                loc = fold_rosette(dot(ga, ga) < dot(gb, gb) ? ga : gb, 6.0, 0.0);
            }
            p = loc * T * 1.5 / asp + 0.5;
        }
        p = frame_mirror(p);
    }
    return p;
}
// `sym` = faux : la composition SANS symetrie (logo hors symetrie : pixelisation et deformation restent).
vec2 comp_uv(vec2 uv, bool sym) {
    vec2 p = uv;
    float aspect = u_res.x / u_res.y;
    if (u_cwarp > 0.001) {                                  // deformation globale : ondes lentes sur tout le cadre
        p += u_cwarp * 0.03 * vec2(sin(p.y * 9.0 + u_ctime * 1.3) + 0.5 * sin(p.y * 23.0 - u_ctime * 2.1),
                                   sin(p.x * 7.0 - u_ctime * 1.1) + 0.5 * sin(p.x * 19.0 + u_ctime * 1.7));
    }
    if (u_cpix > 0.001) {                                   // pixelisation (#277) : blocs de 2 a 8 px ECRAN (2 x 4^curseur), quelle que soit la resolution
        float sz = 2.0 * pow(4.0, u_cpix);
        vec2 g = u_res / sz;
        p = (floor(p * g) + 0.5) / g;
    }
    vec2 p0 = p;
    if (sym && (u_csym > 0.5 || u_cmix > 0.001)) {
        vec2 ps = sym_uv(p0, u_csym, u_cseg);
        if (u_cmix > 0.001) ps = mix(ps, sym_uv(p0, u_csym2, u_cseg2), u_cmix);      // fondu entre deux types (symetrie auto, #267) : melange des coordonnees
        p = u_camount < 0.999 ? mix(p0, ps, u_camount) : ps;
    }
    return clamp(p, 0.0, 1.0);
}

vec2 drop_uv(vec2 p) {                       // Drop : aspiration, tranches, mosaique (rien quand tout est a 0)
    if (abs(u_drop_uv.w) + u_drop_fx.x + u_drop_fx.w < 1e-5) return p;
    float aspect = u_res.x / u_res.y;
    vec2 q = (p - 0.5) * vec2(aspect, 1.0);
    float r = length(q);
    q *= 1.0 + u_drop_uv.w * (1.0 - smoothstep(0.0, 0.9, r)) * 1.6;   // aspiration : le centre de l'image est etire vers l'exterieur, le pourtour reste
    p = q / vec2(aspect, 1.0) + 0.5;
    if (u_drop_fx.x > 0.001) {                                // fracture : 12 grandes tranches decalees, chacune dans son sens
        float band = floor(p.y * 12.0);
        float h = hash(vec2(band, u_drop_fx.z));
        p.x += (h - 0.5) * 0.32 * u_drop_fx.x * step(0.25, h);
    }
    if (u_drop_fx.w > 1.0) {                                  // mosaique (#303) : l'image est lue par gros blocs (taille donnee a 1080 de haut, mise a l'echelle du rendu)
        float b = max(u_drop_fx.w * u_res.y / 1080.0, 1.0);
        p = (floor(p * u_res / b) + 0.5) * b / u_res;
    }
    return clamp(p, 0.0, 1.0);
}

// Deformations des effets complementaires (#430 a #432), appliquees aux coordonnees de TOUTE l'image apres la composition et le drop. Replie en miroir : jamais de bord etire.
vec2 fx_uv(vec2 p) {
    if (u_x_on < 0.5) return p;
    float aspect = u_res.x / u_res.y;
    vec2 asp = vec2(aspect, 1.0);
    if (u_x_shear.x > 0.0005) {                                   // vague de cisaillement : les lignes se decalent en vague
        p.x += u_x_shear.x * 0.1 * sin(p.y * u_x_shear.y * 6.2831853 + u_x_shear.z);
    }
    if (abs(u_x_jelly.x) > 0.0005) {                              // gelatine : ecrasement elastique autour du centre + ondulation des lignes, au rythme du ressort
        float s = u_x_jelly.x;
        vec2 q = p - 0.5;
        q.x *= 1.0 - s * 0.6;
        q.y *= 1.0 + s * 0.6;
        q.x += s * 0.12 * sin(q.y * 7.0 + u_x_jelly.y);
        p = q + 0.5;
    }
    if (u_x_twist.x > 0.0005) {                                   // torsion : rotation d'autant plus forte qu'on est pres du centre ; trois lobes tournent (periodique : l'image ne s'enroule jamais)
        vec2 q = (p - 0.5) * asp;
        float k = 1.0 - smoothstep(0.0, max(u_x_twist.y, 0.05), length(q));
        float lobes = 1.0 + 0.5 * sin(3.0 * atan(q.y, q.x) + u_x_twist.z);
        q = rot2(q, u_x_twist.x * k * k * lobes);
        p = q / asp + 0.5;
    }
    for (int i = 0; i < 4; i++) {                                 // shockwave : jusqu'a 4 anneaux qui s'elargissent
        if (float(i) >= u_x_n.x) break;
        vec4 r = u_x_shock[i];
        if (r.w > 0.001) {
            vec2 d = (p - r.xy) * asp;
            float dist = length(d);
            float w = (dist - r.z) / (0.07 * max(u_x_shock_w.x, 0.05));
            p += (d / max(dist, 1e-4)) / asp * exp(-w * w) * 0.04 * r.w;
        }
    }
    for (int i = 0; i < 8; i++) {                                 // gouttes : cercles concentriques qui s'estompent
        if (float(i) >= u_x_n.y) break;
        vec4 dr = u_x_drop[i];
        if (dr.w > 0.001) {
            vec2 d = (p - dr.xy) * asp;
            float dist = length(d);
            float env = exp(-dist * 3.5) * (1.0 - dr.z) * smoothstep(0.0, 0.04, dist);
            p += (d / max(dist, 1e-4)) / asp * sin(dist * 38.0 - dr.z * 16.0) * env * 0.03 * dr.w;
        }
    }
    if (u_x_slice.x > 0.001) {                                    // tranches decalees : la graine change tous les N temps
        float band = floor(p.y * u_x_slice.y);
        float h = hash(vec2(band, u_x_slice.z));
        if (h > 0.5) p.x += (hash(vec2(band + 7.0, u_x_slice.z)) - 0.5) * 0.3 * u_x_slice.x;
    }
    if (u_x_vhs.z > 0.001) {                                      // tremblement de tracking : quelques bandes se decalent, qui changent plusieurs fois par seconde
        float tq = floor(u_time * 12.0);
        float on = step(0.82, hash(vec2(floor(p.y * 14.0), tq)));
        p.x += on * (hash(vec2(floor(p.y * 220.0), tq + 3.0)) - 0.5) * 0.04 * u_x_vhs.z + 0.0015 * u_x_vhs.z * sin(p.y * 400.0 + u_time * 9.0);
    }
    return frame_mirror(p);
}

vec3 hue_rotate(vec3 c, float a) {           // rotation autour de l'axe du gris (1,1,1)
    vec3 k = vec3(0.57735027);
    return c * cos(a) + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - cos(a));
}

// ---- Foudre, styles de #399 : la texture porte deja la couleur de chaque segment (teinte psychedelique) ; la lumiere agit sur le fond.
float foudre_lum(vec2 uv, float lod) {
    return dot(textureLod(u_foudre_tex, uv, lod).rgb, vec3(0.333));
}
vec2 foudre_disp(vec2 uv) {                                  // deformation du fond autour des branches : pente de la lueur, comme la lentille du halo
    float e = 5.0 / u_res.y;
    vec2 ex = vec2(e / (u_res.x / u_res.y), 0.0), ey = vec2(0.0, e);
    vec2 g = vec2(foudre_lum(uv + ex, 4.0) - foudre_lum(uv - ex, 4.0), foudre_lum(uv + ey, 4.0) - foudre_lum(uv - ey, 4.0));
    return -g * 0.045 * u_foudre_spill * u_foudre * vec2(1.0, u_res.x / u_res.y);
}
vec3 foudre_soft(vec2 uv, float lod) {                      // lecture adoucie d'un niveau de flou : 4 prises decalees cassent les carres des mipmaps
    float d = exp2(lod) * 0.9 / u_res.y;
    vec2 o = vec2(d / (u_res.x / u_res.y), d);
    return 0.25 * (textureLod(u_foudre_tex, uv + o * vec2(1.0, 1.0), lod).rgb + textureLod(u_foudre_tex, uv + o * vec2(-1.0, 1.0), lod).rgb
                 + textureLod(u_foudre_tex, uv + o * vec2(1.0, -1.0), lod).rgb + textureLod(u_foudre_tex, uv + o * vec2(-1.0, -1.0), lod).rgb);
}
vec3 foudre_ring(vec2 uv, float r_px) {                      // lueur large : 8 prises sur un cercle de r_px pixels, dans un niveau de flou doux (pas de carres : les gros mipmaps en montrent)
    vec2 o = vec2(r_px / u_res.y / (u_res.x / u_res.y), r_px / u_res.y);
    vec3 s = vec3(0.0);
    for (int k = 0; k < 8; k++) {
        float a = float(k) * 0.7853982;
        s += textureLod(u_foudre_tex, uv + o * vec2(cos(a), sin(a)), 4.0).rgb;
    }
    return s * 0.125;
}
vec3 foudre_new(vec3 col) {
    vec3 core = textureLod(u_foudre_tex, cuv, 0.0).rgb;
    vec3 wide = 0.5 * (foudre_ring(cuv, 14.0) + foudre_ring(cuv, 34.0));
    vec3 glow = (textureLod(u_foudre_tex, cuv, 3.0).rgb * 1.0 + foudre_soft(cuv, 4.0) * 1.4 + wide * 1.8) * u_foudre_glow;
    vec3 raw = (core + glow) * u_foudre;
    vec3 add = 1.0 - exp(-raw * 1.25);                                        // genou doux : jamais de blanc plein, la teinte reste
    float bl = dot(col, vec3(0.299, 0.587, 0.114));
    float on = clamp(dot(add, vec3(0.333)) * 1.6, 0.0, 1.0);                 // 0 loin des branches, 1 dessus
    vec3 lit = col + wide * (3.0 * u_foudre_spill * u_foudre * u_foudre_glow);      // la lumiere deborde sur le fond (teintee comme les branches)
    vec3 screen_ = 1.0 - (1.0 - lit) * (1.0 - min(add, vec3(0.98)));
    float light_bg = smoothstep(0.55, 0.85, bl);                             // fond clair : un melange additif disparait, on assombrit et on teinte a la place
    vec3 dark_ = lit * (1.0 - 0.6 * on) + clamp(add, 0.0, 1.0) * (0.55 * on);
    return mix(screen_, dark_, light_bg);
}

void main() {
    cuv = fx_uv(drop_uv(comp_uv(v_uv, true)));
    vec2 cuv_sym = cuv;
    // Halo holographique: deformation du fond + lumiere (jamais sur le logo: pose dessus, intact).
    vec2 disp = vec2(0.0);
    vec3 light = vec3(0.0);
    float halo_cov = 0.0;                                    // part du fond remplacee par un aplat du halo (#368, 0 = lumiere ajoutee seulement)
    if (u_holo > 0.001 && u_layer_on > 0.5) {
        holo(cuv, disp, light, halo_cov);
    }
    // Fond et logo deformes chacun avec leurs reglages, puis logo pose par-dessus (alpha premultiplie).
    if (u_foudre > 0.001 && u_foudre_new > 0.5 && u_foudre_spill > 0.001) disp += foudre_disp(cuv);       // foudre (#399) : le fond se deforme autour des branches
    vec3 col = layer_fx(u_scene, u_fx_bg, vec2(0.5), 0.0, disp, u_au_bg, u_nz_fx * u_nz_gate_bg).rgb * u_bg_level * (1.0 - halo_cov) + light;
    if (u_foudre > 0.001 && u_foudre_new > 0.5) col = foudre_new(col);                                       // foudre (#399) : derriere le logo
    if (u_layer_on > 0.5) {
        if (u_clogo > 0.5 && u_csym > 0.5) cuv = fx_uv(drop_uv(comp_uv(v_uv, false)));      // logo hors symetrie (#267) : le fond se plie, le logo reste intact
        vec4 lg = layer_fx(u_logo, u_fx_logo, u_center_logo, u_salt_logo, vec2(0.0), u_au_logo, u_nz_fx * u_nz_gate_logo);
        cuv = cuv_sym;
        col = lg.rgb + col * (1.0 - lg.a);
    }

    if (abs(u_hue) > 0.001) {
        col = clamp(hue_rotate(col, u_hue), 0.0, 1.0);
    }
    if (abs(u_warmth) > 0.0005) {                           // macro Warmth : une balance, plus une teinte dont la force suit surtout la luminosite percue (le contraste reste) et un
        float lum = dot(col, vec3(0.299, 0.587, 0.114)), top = max(col.r, max(col.g, col.b));      // peu la composante la plus forte (un bleu pur se rechauffe aussi)
        float v = 0.62 * lum + 0.38 * top;
        vec3 ramp = u_warmth > 0.0 ? vec3(1.35, 0.95 * v + 0.12, 0.75 * v * v) * v : vec3(0.85 * v * v, 0.9 * v, 1.0) * mix(v, 1.0, 0.15 * v);
        col = mix(col, clamp(mix(col * (u_warmth > 0.0 ? vec3(1.15, 0.9, 0.5) : vec3(0.5, 0.9, 1.15)), ramp, 0.75), 0.0, 1.0), abs(u_warmth));
    }
    if (u_dark > 0.0005) {                                  // macro Darkness : tout ce qui n'est pas clair s'eteint, en douceur ; le kick entrouvre
        float lum = dot(col, vec3(0.299, 0.587, 0.114)), lo = 0.75 * u_dark - 0.2 * u_dark * u_dark_beat;      // luminosite percue : un bleu vif est sombre, un blanc est clair
        col *= mix(1.0, smoothstep(lo - 0.12, lo + 0.22, lum), min(u_dark * 4.0, 1.0));
    }
    if (u_drop_fx.y > 0.001) {                              // Drop « negatif »
        col = mix(col, 1.0 - col, u_drop_fx.y);
    }
    if (u_drop_light.x > 0.001) col *= 1.0 - u_drop_light.x;      // Drop « blackout » (#303) : coupure au noir
    if (u_drop_light.y > 0.001) {                               // ... puis explosion de lumiere COLOREE (teinte saturee, jamais du blanc) partie du centre
        vec3 tc = clamp(abs(mod(u_drop_light.z / 6.2831853 * 6.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
        float rr = length((v_uv - 0.5) * vec2(u_res.x / u_res.y, 1.0));
        col = min(col + tc * u_drop_light.y * (1.15 - 0.85 * smoothstep(0.0, 0.9, rr)), vec3(1.0));
    }
    if (u_trail > 0.001) {                                  // trainee : l'image precedente (finale) s'estompe de u_trail par image
        col = max(col, texture(u_prev, gl_FragCoord.xy / u_res).rgb * u_trail);
    }
    if (u_x_on > 0.5) {                                     // effets complementaires de couleur (#429, #431)
        vec2 suv = gl_FragCoord.xy / u_res;
        if (u_x_trail.x > 0.001) {                          // traine RGB : le rouge et le bleu restent derriere l'image (recursif : un retard de quelques images)
            vec3 pr = texture(u_prev, suv).rgb;
            col.r = mix(col.r, max(col.r, pr.r * u_x_trail.y), u_x_trail.x);
            col.b = mix(col.b, max(col.b, pr.b * u_x_trail.y), u_x_trail.x);
        }
        if (u_x_vhs.x > 0.001) {                            // lignes de balayage
            float period = max(u_res.y / 270.0, 2.0);
            col *= 1.0 - u_x_vhs.x * 0.4 * (0.5 + 0.5 * sin(gl_FragCoord.y * 6.2831853 / period));
        }
        if (u_x_vhs.y > 0.001) {                            // neige de bande
            col += (hash(gl_FragCoord.xy + floor(u_time * 30.0) * 17.0) - 0.5) * 0.3 * u_x_vhs.y;
        }
        if (u_x_kinv.x > 0.001) {                           // kick invert / poster : un coup, retombee douce
            float e = u_x_kinv.x * u_x_kinv.w;
            vec3 alt = u_x_kinv.y > 0.5 ? floor(clamp(col, 0.0, 1.0) * u_x_kinv.z + 0.5) / max(u_x_kinv.z, 1.0) : 1.0 - col;
            col = mix(col, alt, e);
        }
        if (u_x_hold.x > 0.5) col = texture(u_prev, suv).rgb;    // saccade : l'image precedente reste affichee
    }
    if (u_foudre > 0.001 && u_foudre_new < 0.5) {            // foudre Classic : coeur blanc + halo tire des mipmaps, ajout doux plafonne (jamais de blanc plein ecran)
        vec3 core = textureLod(u_foudre_tex, cuv, 0.0).rgb;
        float halo = dot(textureLod(u_foudre_tex, cuv, 3.0).rgb, vec3(0.333)) * 2.0 + dot(textureLod(u_foudre_tex, cuv, 5.0).rgb, vec3(0.333)) * 4.0;   // niveaux +1 depuis #413 (texture en pleine resolution : meme largeur de lueur qu'avant)
        vec3 add = min((core + u_foudre_color * halo) * u_foudre, vec3(0.9));
        float bl = dot(col, vec3(0.299, 0.587, 0.114));
        add *= 0.35 + 1.1 * mix(vec3(bl), col, 0.6);                              // la lumiere s'incruste : elle prend la luminosite et la teinte du fond sous elle (plus claire sur du clair, nuancee par ses couleurs)
        col = max(col, min(1.0 - (1.0 - col) * (1.0 - add), vec3(0.9)));          // la foudre ne pousse jamais un pixel au-dela de 0,9 (la trainee la reinjecte : sans plafond, elle tendrait vers le blanc)
    }
    // Le strobe ne blanchit que les parties sombres de l'image (luminance sous le seuil, transition large et douce : pas de cassure nette) ; seuil a 1 = toute l'image.
    float lum = dot(col, vec3(0.299, 0.587, 0.114));
    float dark_k = u_strobe_dark >= 0.999 ? 1.0 : 1.0 - smoothstep(max(u_strobe_dark - 0.45, 0.0), u_strobe_dark, lum);
    col = mix(col, vec3(1.0), max(u_flash * 0.8, u_strobe * dark_k));
    //        // flash de transition du VJ
    if (u_trans >= 0.0) {                                   // transition de scene : l'ancienne image se dissout dans la nouvelle
        float k = u_trans * u_trans * (3.0 - 2.0 * u_trans);
        vec2 tuv = gl_FragCoord.xy / u_res;
        vec3 old;
        if (u_trans_kind > 0.5) {                           // zoom : l'ancienne image fonce vers nous, se separe en couleurs et s'efface
            vec2 d = tuv - 0.5;
            float z = 1.0 - 0.45 * k;
            float ab = 0.035 * k;
            old = vec3(texture(u_trans_tex, 0.5 + d * (z - ab)).r, texture(u_trans_tex, 0.5 + d * z).g, texture(u_trans_tex, 0.5 + d * (z + ab)).b);
        } else {
            old = texture(u_trans_tex, tuv).rgb;
        }
        col = mix(old, col, k);
    }

    // HUD : barres bass / mid / high / rms / beat en bas a gauche + 5 pastilles d'effets.
    if (u_hud > 0.5) {
        float s = max(u_res.y / 1080.0, 0.5);
        vec2 px = gl_FragCoord.xy;
        float x0 = 16.0 * s;
        float bw = 16.0 * s;
        float gap = 8.0 * s;
        float hmax = 110.0 * s;
        float levels[5] = float[5](u_bass, u_mid, u_high, u_rms, u_beat);
        vec3 colors[5] = vec3[5](vec3(1.0, 0.35, 0.3), vec3(0.4, 1.0, 0.45), vec3(0.4, 0.7, 1.0),
                                  vec3(0.9), vec3(1.0, 0.9, 0.2));
        for (int i = 0; i < 5; i++) {
            float bx = x0 + float(i) * (bw + gap);
            if (px.x >= bx && px.x < bx + bw && px.y >= 16.0 * s && px.y < 16.0 * s + hmax) {
                float fill = step(px.y - 16.0 * s, hmax * clamp(levels[i], 0.0, 1.0));
                col = mix(vec3(0.05), colors[i], fill * 0.95 + 0.0);
            }
            // pastille d'etat d'effet au-dessus de chaque barre
            float py0 = 16.0 * s + hmax + 8.0 * s;
            if (px.x >= bx && px.x < bx + bw && px.y >= py0 && px.y < py0 + bw) {
                col = mix(vec3(0.15, 0.0, 0.0), vec3(0.2, 1.0, 0.4), u_fx_state[i]);
            }
        }
        // barre GPU (#318) : sixieme colonne, hauteur = temps GPU / budget, vert / orange / rouge selon le niveau
        if (u_gpu_level > -0.5) {
            float gx = x0 + 5.0 * (bw + gap);
            if (px.x >= gx && px.x < gx + bw && px.y >= 16.0 * s && px.y < 16.0 * s + hmax) {
                vec3 gc = u_gpu_level < 0.5 ? vec3(0.3, 0.9, 0.4) : (u_gpu_level < 1.5 ? vec3(1.0, 0.62, 0.1) : vec3(1.0, 0.25, 0.2));
                float fill = step(px.y - 16.0 * s, hmax * clamp(u_gpu_ratio, 0.0, 1.0));
                col = mix(vec3(0.05), gc, fill * 0.95);
            }
        }
    }

    f_color = vec4(clamp(col, 0.0, 1.0), 1.0);
}
