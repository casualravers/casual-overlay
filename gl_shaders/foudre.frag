#version 330

// Foudre : coeur blanc + corps de la couleur choisie, en melange MAX (#413 : pas de perles aux jonctions ; le halo vient du flou par mipmaps dans post.frag).
in float v_across;
in float v_int;
in vec3 v_col;
out vec4 frag;

void main() {
    float a = 1.0 - abs(v_across);
    float core = a * a * a;
    frag = vec4(vec3(core) + v_col * a, 1.0) * v_int;
}
