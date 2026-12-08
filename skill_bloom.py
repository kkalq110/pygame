"""HDR glow for emissive skill surfaces, before the existing PBR tonemap."""
from panda3d.core import Shader, Texture, FrameBufferProperties
from simplepbr import shaderutils


def install_skill_bloom(pipeline):
    quad = pipeline._post_process_quad
    scene = quad.getShaderInput('tex').getTexture()
    vertex = shaderutils._load_shader_str('post.vert')
    fragment = '''#version 120
uniform sampler2D source;
uniform vec2 direction;
uniform float extract;
uniform float glow_threshold;
varying vec2 v_texcoord;
vec3 sampleGlow(vec2 uv) {
    vec3 c = texture2D(source, uv).rgb;
    if (extract > 0.5) {
        float peak = max(c.r, max(c.g, c.b));
        c *= max(peak - glow_threshold, 0.0) / max(peak, 0.0001);
        float redEnergy = smoothstep(1.3, 1.8, c.r / max(max(c.g, c.b), 0.0001));
        float blueEnergy = smoothstep(1.3, 1.8, c.b / max(max(c.r, c.g), 0.0001));
        c *= max(redEnergy, blueEnergy);
    }
    return c;
}
void main() {
    vec3 c = vec3(0.0);
    float total = 0.0;
    for (int i = -10; i <= 10; ++i) {
        float weight = exp(-float(i*i) / 32.0);
        c += sampleGlow(v_texcoord + direction * float(i)) * weight;
        total += weight;
    }
    gl_FragColor = vec4(c / total, 1.0);
}
'''
    blur_shader = Shader.make(Shader.SL_GLSL, vertex, fragment)
    props = FrameBufferProperties()
    props.setFloatColor(True)
    props.setRgbaBits(16, 16, 16, 16)
    textures = []
    previous = scene
    stages = []
    for name, direction, extract in [
        ('skill-glow-horizontal', (0.0015625, 0), 1),
        ('skill-glow-vertical', (0, 0.00277778), 0),
    ]:
        texture = Texture(name)
        texture.setFormat(Texture.F_rgba16)
        texture.setComponentType(Texture.T_float)
        texture.setMinfilter(Texture.FT_linear)
        texture.setMagfilter(Texture.FT_linear)
        stage = pipeline._filtermgr.renderQuadInto(name=name, div=2, colortex=texture, fbprops=props)
        if stage is None:
            raise RuntimeError('Could not create skill glow buffer')
        stage.setShader(blur_shader)
        stage.setShaderInput('source', previous)
        stage.setShaderInput('direction', *direction)
        stage.setShaderInput('extract', extract)
        stage.setShaderInput('glow_threshold', 1.2)
        stages.append(stage)
        previous = texture
        textures.append(texture)
    tonemap = shaderutils._load_shader_str('tonemap.frag')
    tonemap = tonemap.replace('uniform float exposure;', 'uniform float exposure;\nuniform sampler2D skill_glow;\nuniform float skill_glow_strength;')
    tonemap = tonemap.replace('color *= exposure;', 'color += texture2D(skill_glow, v_texcoord).rgb * skill_glow_strength;\n    color *= exposure;')
    from world_boundary import inject_boundary_refraction,BoundaryRefraction
    tonemap=inject_boundary_refraction(tonemap)
    quad.setShader(Shader.make(Shader.SL_GLSL, vertex, tonemap))
    quad.setShaderInput('skill_glow', previous)
    quad.setShaderInput('skill_glow_strength', 0.32)
    pipeline.skill_glow_textures = textures
    pipeline.skill_glow_stages = stages
    pipeline.world_boundary=BoundaryRefraction(pipeline,quad)


def set_skill_bloom(pipeline, threshold=1.2, strength=0.32):
    for stage in pipeline.skill_glow_stages:
        stage.setShaderInput('glow_threshold', float(threshold))
    pipeline._post_process_quad.setShaderInput('skill_glow_strength', float(strength))
