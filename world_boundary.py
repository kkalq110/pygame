"""Depth-aware refraction of the landscape beyond a nearby region boundary."""
from panda3d.core import GraphicsOutput,Point2,Point3,PTA_LVecBase4f,Texture,Vec2,Vec3,Vec4


MAX_VISIBLE_GATES = 8
SIDE_INDEX = {'east': 0, 'west': 1, 'north': 2, 'south': 3}


UNIFORMS='''
uniform float boundary_enabled;
uniform float boundary_time;
uniform vec4 boundary_bounds;
uniform vec4 boundary_strength;
uniform vec4 boundary_ground;
uniform vec4 boundary_gates[8];
uniform vec3 boundary_camera;
uniform vec3 boundary_forward;
uniform vec3 boundary_ray00;
uniform vec3 boundary_ray10;
uniform vec3 boundary_ray01;
uniform vec3 boundary_ray11;
uniform vec2 boundary_nearfar;
uniform sampler2D boundary_depth;
'''

FUNCTIONS='''
float boundary_hash(vec2 p) { return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453); }
float boundary_noise(vec2 p) {
    vec2 i=floor(p),f=fract(p);f=f*f*(3.0-2.0*f);
    return mix(mix(boundary_hash(i),boundary_hash(i+vec2(1,0)),f.x),
               mix(boundary_hash(i+vec2(0,1)),boundary_hash(i+vec2(1,1)),f.x),f.y);
}
vec4 boundary_sample(vec2 uv) {
    vec4 original=texture2D(tex,uv);
    if(boundary_enabled<.5) return original;
    vec3 ray=normalize(mix(mix(boundary_ray00,boundary_ray10,uv.x),mix(boundary_ray01,boundary_ray11,uv.x),uv.y));
    float depth=texture2D(boundary_depth,uv).r;
    float scene_distance=(boundary_nearfar.x*boundary_nearfar.y)/
        max(.0001,boundary_nearfar.y-depth*(boundary_nearfar.y-boundary_nearfar.x));
    scene_distance/=max(.02,dot(ray,boundary_forward));
    float closest=1.0e8;float strength=0.;float tangent=0.;float altitude=0.;float passage=0.;
    for(int i=0;i<4;++i) {
        bool along_x=i<2;
        float direction=along_x?ray.x:ray.y;
        if(abs(direction)<.0001) continue;
        float limit=i==0?boundary_bounds.y:i==1?boundary_bounds.x:i==2?boundary_bounds.w:boundary_bounds.z;
        float t=(limit-(along_x?boundary_camera.x:boundary_camera.y))/direction;
        if(t<=0. || t>=closest || t>=scene_distance-.06) continue;
        vec3 hit=boundary_camera+ray*t;
        float side=along_x?hit.y:hit.x;
        float lo=along_x?boundary_bounds.z:boundary_bounds.x;
        float hi=along_x?boundary_bounds.w:boundary_bounds.y;
        if(side<lo || side>hi) continue;
        float value=i==0?boundary_strength.x:i==1?boundary_strength.y:i==2?boundary_strength.z:boundary_strength.w;
        float ground=i==0?boundary_ground.x:i==1?boundary_ground.y:i==2?boundary_ground.z:boundary_ground.w;
        float gate_strength=0.;
        for(int j=0;j<8;++j) {
            vec4 gate=boundary_gates[j];
            if(gate.x!=float(i)) continue;
            float gate_height=hit.z-gate.w;
            float aperture=(1.-smoothstep(max(0.,gate.z-.65),gate.z+.25,abs(side-gate.y))) *
                smoothstep(-.65,.1,gate_height)*(1.-smoothstep(4.,6.,gate_height));
            gate_strength=max(gate_strength,aperture);
        }
        float height=hit.z-ground;
        float vertical=smoothstep(-.5,.6,height)*(1.-smoothstep(9.,15.,height));
        float endfade=smoothstep(0.,1.5,min(side-lo,hi-side));
        value*=max(vertical,gate_strength)*endfade;
        if(value>.001) { closest=t;strength=value;tangent=side;altitude=height;passage=gate_strength; }
    }
    if(strength<.001) return original;
    vec2 p=vec2(tangent*.48,altitude*.65-boundary_time*.55);
    float n=boundary_noise(p)+.5*boundary_noise(p*2.4+boundary_time*.1);
    float nx=boundary_noise(p+vec2(2.3,1.7));
    vec2 flow=vec2(sin(tangent*.73+altitude*1.1-boundary_time*3.2),
                   sin(altitude*.95-tangent*.53-boundary_time*2.6));
    vec2 displacement=mix(vec2(n-.75,nx-.5)*.016,flow*.016,passage)*strength;
    vec3 behind=texture2D(tex,clamp(uv+displacement,vec2(.001),vec2(.999))).rgb;
    float frost=smoothstep(.3,1.2,n)*strength;
    // A broad moving translucent surface, never a drawn wire or portal arch.
    behind=mix(behind,behind*.68+vec3(.08),frost*.55);
    behind=mix(behind,mix(behind,vec3(.93),.17+.10*flow.x),passage);
    return vec4(mix(original.rgb,behind,strength),original.a);
}
'''


class BoundaryRefraction:
    def __init__(self,pipeline,quad):
        self.pipeline=pipeline;self.quad=quad
        self.depth=Texture('boundary-scene-depth');self.depth.setFormat(Texture.FDepthComponent)
        self.depth.setMinfilter(Texture.FTNearest);self.depth.setMagfilter(Texture.FTNearest)
        self.depth.setWrapU(Texture.WMClamp);self.depth.setWrapV(Texture.WMClamp)
        self.buffer=pipeline._filtermgr.buffers[0]
        self.buffer.addRenderTexture(self.depth,GraphicsOutput.RTMBindOrCopy,GraphicsOutput.RTPDepth)
        quad.setShaderInput('boundary_depth',self.depth)
        self.gates = PTA_LVecBase4f.emptyArray(MAX_VISIBLE_GATES)
        for index in range(MAX_VISIBLE_GATES):self.gates[index] = Vec4(-1,0,0,0)
        quad.setShaderInput('boundary_gates',self.gates)
        for key,value in dict(boundary_enabled=0.,boundary_time=0.,boundary_bounds=Vec4(-1,1,-1,1),
                              boundary_strength=Vec4(0),boundary_ground=Vec4(0),boundary_camera=Vec3(0),
                              boundary_forward=Vec3(0,1,0),boundary_nearfar=Vec2(.1,1000),
                              boundary_ray00=Vec3(-1,1,-1),boundary_ray10=Vec3(1,1,-1),
                              boundary_ray01=Vec3(-1,1,1),boundary_ray11=Vec3(1,1,1)).items():quad.setShaderInput(key,value)

    def update(self,game):
        world=getattr(game,'reference_world',None);quad=self.quad
        enabled=world is not None and world.current.get('play_bounds') and not getattr(game,'opening_active',False)
        quad.setShaderInput('boundary_enabled',float(bool(enabled)))
        if not enabled:return
        a,b,c,d=world.current['play_bounds'];x,y=game.player_x,game.player_y
        strengths=[max(0.,min(1.,(8-dist)/6)) for dist in (b-x,x-a,d-y,y-c)]
        if world.buildings.inside is not None:strengths=[0.,0.,0.,0.]
        quad.setShaderInput('boundary_bounds',Vec4(a,b,c,d))
        quad.setShaderInput('boundary_strength',Vec4(*strengths))
        gates = []
        nav = world.navigation
        if nav is not None and max(strengths) > 0.:
            for portal in nav.portals:
                if portal['kind'] != 'boundary' or not nav.is_open(portal):continue
                side = SIDE_INDEX[portal['side']]
                if strengths[side] <= 0.:continue
                px, py, pz = portal['pos']
                gates.append(( (px - x)**2 + (py - y)**2,
                               Vec4(side, py if side < 2 else px, portal['width']/2, pz)))
        gates.sort(key=lambda gate:gate[0])
        for index in range(MAX_VISIBLE_GATES):
            self.gates[index] = gates[index][1] if index < len(gates) else Vec4(-1,0,0,0)
        quad.setShaderInput('boundary_gates',self.gates)
        quad.setShaderInput('boundary_ground',Vec4(world.ground_height(b,y),world.ground_height(a,y),world.ground_height(x,d),world.ground_height(x,c)))
        quad.setShaderInput('boundary_time',float(game.game_time))
        quad.setShaderInput('boundary_camera',game.camera.getPos(game.render))
        quad.setShaderInput('boundary_forward',game.camera.getQuat(game.render).xform(Vec3(0,1,0)))
        quad.setShaderInput('boundary_nearfar',Vec2(game.camLens.getNear(),game.camLens.getFar()))
        for name,u,v in [('00',-1,-1),('10',1,-1),('01',-1,1),('11',1,1)]:
            near=Point3();far=Point3();game.camLens.extrude(Point2(u,v),near,far)
            ray=game.render.getRelativePoint(game.cam,far)-game.cam.getPos(game.render)
            quad.setShaderInput('boundary_ray'+name,ray)


def inject_boundary_refraction(fragment):
    fragment=fragment.replace('void main() {',UNIFORMS+'\n'+FUNCTIONS+'\nvoid main() {')
    return fragment.replace('texture2D(tex, v_texcoord)','boundary_sample(v_texcoord)')
