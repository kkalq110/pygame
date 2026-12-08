#version 130
uniform vec4 p3d_ColorScale;
uniform float fx_kind;
uniform float fx_time;
uniform float fx_erosion;
uniform float fx_seed;
in vec3 local_pos;
in vec3 eye_pos;
in vec3 eye_normal;
in vec2 uv;
out vec4 result;
float hash3(vec3 p) {
    return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453);
}
float fx_noise3(vec3 p) {
    vec3 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
    return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),f.x),
                   mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),f.x),f.y),
               mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),f.x),
                   mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),f.x),f.y),f.z);
}
void main() {
    vec3 black=vec3(.0003,.0001,.00035);
    vec3 color=black;
    float alpha=p3d_ColorScale.a;
    if (fx_kind>.5 && fx_kind<1.5) {
        color=vec3(5.6,.012,.032);
    } else if (fx_kind>4.5) {
        float spine=pow(max(0.,sin(uv.x*3.14159265)),1.7);
        float leading=smoothstep(.55,.94,uv.y);
        float flow=spine*(.012+.988*leading);
        color=mix(black,vec3(3.5,.004,.018),flow);
        alpha*=smoothstep(0.,.10,uv.y)*(1.-smoothstep(.97,1.,uv.y));
    } else if (fx_kind>3.5) {
        float inset=smoothstep(.08,.26,uv.x)*(1.-smoothstep(.74,.92,uv.x));
        float start=.18+.12*fract(fx_seed*.61803399);
        float black_body=smoothstep(start,start+.035,uv.y)*(1.-smoothstep(start+.46,start+.495,uv.y));
        color=mix(black,vec3(4.3,.008,.024),inset*(1.-black_body));
    } else if (fx_kind>2.5) {
        float facing=abs(dot(normalize(eye_normal),normalize(-eye_pos)));
        float silhouette=smoothstep(.18,.45,facing);
        float streak=sin(uv.x*50.265+sin(uv.y*11.-fx_time*19.)*.28);
        float black_seam=smoothstep(.88,.98,streak)*.83;
        float surge=.85+.15*sin(uv.y*28.-fx_time*26.);
        color=mix(black,vec3(4.8,.006,.022)*surge,silhouette*(1.-black_seam));
    } else if (fx_kind>1.5) {
        float torn=fx_noise3(vec3(uv.x*42.,uv.y*7.,fx_time*1.7));
        float edge=pow(abs(uv.y*2.-1.),5.);
        color=mix(black,vec3(.12,.0002,.002),edge*.24);
        // Preserve the swept point: no transverse UV crop before the tip.
        alpha*=mix(.58,1.,torn)*pow(max(0.,sin(uv.x*3.14159265)),.16);
    }
    if (fx_erosion>-.1) {
        float field=.64*uv.y+.36*fx_noise3(local_pos*vec3(9.,9.,19.));
        alpha*=smoothstep(fx_erosion-.06,fx_erosion+.06,field);
    }
    if (alpha<.007) discard;
    result=vec4(color,alpha);
}
