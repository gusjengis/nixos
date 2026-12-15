#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140, binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 panel;
    vec2 displaySize;
    vec2 photoSize;
};
layout(binding=1) uniform sampler2D glyph;
layout(binding=2) uniform sampler2D photo;

float coverage(vec2 offset) {
    return texture(glyph, qt_TexCoord0 + offset / panel).a;
}
void main() {
    float a = coverage(vec2(0));
    // Smooth the glyph contour at several radii to bend light near its edges.
    vec2 normal = vec2(0);
    float edge = 0., shadow = 0.;
    for (int i = 0; i < 12; ++i) {
        float angle = float(i) * 0.523599;
        vec2 d = vec2(cos(angle), sin(angle));
        normal += d * (coverage(d * 5.) + coverage(d * 12.)) / 8.;
        edge += (1. - coverage(d * 1.8)) / 6.;
        shadow += coverage(d * 4. - vec2(0., 3.)) / 12.;
    }
    // Match hyprpaper's centered cover crop, even for non-16:9 photos.
    vec2 scale = displaySize / photoSize;
    vec2 size = photoSize * max(scale.x, scale.y);
    vec2 p = (qt_TexCoord0 - .5) * panel + normal * 18.;
    vec3 light = vec3(0);
    for (int i = -1; i <= 1; ++i)
        for (int j = -1; j <= 1; ++j)
            light += texture(photo, .5 + (p + vec2(i,j) * 4.) / size).rgb / 9.;
    float luma = dot(light, vec3(.2126,.7152,.0722));
    float facing = dot(normal, vec2(.55,.83));
    vec3 glass = mix(light, vec3(1.), .50 + .10 * facing);
    glass += min(edge,1.) * (.17 + .35 * facing);
    float shade = shadow * (.34 + .40 * luma);
    fragColor = qt_Opacity * vec4(clamp(glass,0.,1.) * a, a + (1.-a) * shade);
}
