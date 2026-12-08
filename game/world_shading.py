"""Map-only grayscale PBR with filtered, bounded directional shadows."""
from panda3d.core import Shader


def make_terrain_shader(pipeline, shadow_filter='hard', bias_scale=1.):
    from simplepbr import shaderutils
    defines={'MAX_LIGHTS':pipeline.max_lights,'USE_NORMAL_MAP':True,
             'USE_EMISSION_MAP':pipeline.use_emission_maps,'ENABLE_SHADOWS':pipeline.enable_shadows,
             'ENABLE_FOG':True,'USE_OCCLUSION_MAP':pipeline.use_occlusion_maps,'USE_330':pipeline.use_330,
             'IS_WEBGL':pipeline._is_webgl,'ENABLE_SKINNING':False,
             'CALC_NORMAL_Z':pipeline.calculate_normalmap_blue}
    fragment=shaderutils._load_shader_str('simplepbr.frag',dict(defines))
    fragment=fragment.replace('    // Exponential fog',
        '    float keep_neon=step(0.05,emission.r-emission.g);\n'
        '    color.rgb=mix(vec3(dot(color.rgb,vec3(0.2126,0.7152,0.0722))),color.rgb,keep_neon);\n'
        '    // Exponential fog')
    fragment=fragment.replace('length(v_view_position);','max(0.0,length(v_view_position)-28.0);')
    start=fragment.index('float shadow_caster_contrib(')
    end=fragment.index('\n}\n',start)+3
    points={'hard':[(0,0,1)],'rotated4':[(-.8,-.3,1),(.3,-.8,1),(.8,.3,1),(-.3,.8,1)],
            'tent9':[(x,y,(2 if x==0 else 1)*(2 if y==0 else 1)) for y in (-1,0,1) for x in (-1,0,1)]}
    if shadow_filter not in points:raise ValueError(shadow_filter)
    taps=points[shadow_filter];normalizer=sum(w for _,_,w in taps)
    sample='texture' if pipeline.use_330 else 'shadow2D'
    suffix='' if pipeline.use_330 else '.r'
    lines=['float shadow_caster_contrib(sampler2DShadow shadowmap,vec4 shadowpos) {',
           '    vec3 p=shadowpos.xyz/shadowpos.w;',
           '    if(p.z<=0.0 || p.z>=1.0 || p.x<=0.0 || p.x>=1.0 || p.y<=0.0 || p.y>=1.0) return 1.0;',
           f'    p.z-=global_shadow_bias*{bias_scale:.6f};',
           '    float shadow=0.0;']
    for x,y,w in taps:
        lines.append(f'    shadow+={float(w):.1f}*{sample}(shadowmap,p+vec3({x/3072:.9f},{y/3072:.9f},0.0)){suffix};')
    lines.extend([f'    shadow/={float(normalizer):.1f};',
                  '    float edge=min(min(p.x,1.0-p.x),min(p.y,1.0-p.y));',
                  '    return mix(1.0,shadow,smoothstep(0.0,0.12,edge));','}'])
    fragment=fragment[:start]+'\n'.join(lines)+'\n'+fragment[end:]
    return Shader.make(Shader.SL_GLSL,shaderutils._load_shader_str('simplepbr.vert',dict(defines)),fragment)
