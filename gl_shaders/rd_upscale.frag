#version 330
uniform sampler2D u_src;
uniform vec2 u_size;
uniform float u_gain;
in vec2 v_uv;
out vec4 o;
void main() {
    vec2 p = v_uv * u_size;
    vec2 c = floor(p - 0.5) + 0.5;
    vec2 f = p - c;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w = w1 + w2;
    vec2 a = (c - 1.0) / u_size, b = (c + w2 / w) / u_size, d = (c + 2.0) / u_size;
    vec2 s = (texture(u_src, vec2(a.x, a.y)).rg * w0.x + texture(u_src, vec2(b.x, a.y)).rg * w.x + texture(u_src, vec2(d.x, a.y)).rg * w3.x) * w0.y
           + (texture(u_src, vec2(a.x, b.y)).rg * w0.x + texture(u_src, vec2(b.x, b.y)).rg * w.x + texture(u_src, vec2(d.x, b.y)).rg * w3.x) * w.y
           + (texture(u_src, vec2(a.x, d.y)).rg * w0.x + texture(u_src, vec2(b.x, d.y)).rg * w.x + texture(u_src, vec2(d.x, d.y)).rg * w3.x) * w3.y;
    o = vec4(s.r, s.g * u_gain, 0.0, 1.0);
}
