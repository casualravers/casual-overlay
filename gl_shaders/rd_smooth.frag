#version 330
uniform sampler2D u_state;
uniform sampler2D u_shown;
uniform float u_alpha;
in vec2 v_uv;
out vec4 o;
void main() { vec2 s = texture(u_state, v_uv).rg; vec2 d = texture(u_shown, v_uv).rg; o = vec4(mix(d, s, u_alpha), 0.0, 1.0); }
