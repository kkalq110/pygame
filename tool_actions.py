"""Basic tool interactions: wall hang, wall jump and a following local light."""
import math
from panda3d.core import (BitMask32,Filename,PointLight,LColor,Vec2,Vec3,
                         MaterialAttrib,Material,Vec4,Shader,TransparencyAttrib)
from game_assets import PACK

WALL_REACH=.51
SLIDE_SPEED=.45
WALL_JUMP_SPEED=9.0
WALL_JUMP_PUSH_TIME=.55
ILLUMINATOR_RADIUS=7.0
ILLUMINATOR_FEATHER=.65


def make_reveal_shader(pbr_shader):
    """Add a world-space reveal sphere to the scene's existing PBR shader.

    Keeping the actual shader source preserves its materials, light inputs,
    fog and shadow settings; only the hidden object's surface alpha changes.
    The installed simplepbr package and all other scene shaders are untouched.
    """
    fragment=pbr_shader.getText(Shader.STFragment)
    marker='void main() {'
    if marker not in fragment or 'v_world_position' not in fragment:
        raise RuntimeError('The PBR shader does not expose a world-space position')
    fragment=fragment.replace(marker,'''uniform vec4 reveal_sphere;
uniform float reveal_feather;
void main() {
    float reveal_distance = distance(v_world_position, reveal_sphere.xyz);
    float reveal_amount = 1.0 - smoothstep(reveal_sphere.w - reveal_feather,
                                           reveal_sphere.w, reveal_distance);
    if (reveal_amount <= 0.001) discard;
''',1)
    marker='#ifdef USE_330\n    o_color = color;'
    if marker not in fragment:
        raise RuntimeError('The PBR shader output could not be extended')
    fragment=fragment.replace(marker,'color.a *= reveal_amount;\n'+marker,1)
    return Shader.make(Shader.SL_GLSL,pbr_shader.getText(Shader.STVertex),fragment)

class ToolActions:
    def __init__(self,game):
        self.game=game;self.e_held=False;self.e_consumed=False;self.hanging=False
        self.wall=None;self.wall_normal=Vec2(0,0);self.detach_cooldown=0.;self.jump_push_remaining=0.;self.jump_push=Vec2(0,0)
        self.mini_template=game.loader.loadModel(Filename.fromOsSpecific(str(PACK/'tools/mini_pickaxe.glb')))
        self.mini_models={}
        self.light_active=False;self.light_root=game.render.attachNewNode('following-illuminator')
        self.light_model=game.loader.loadModel(Filename.fromOsSpecific(str(PACK/'tools/illuminator.glb')));self.light_model.reparentTo(self.light_root)
        for path in self.light_model.findAllMatches('**/+GeomNode'):
            node=path.node()
            for i in range(node.getNumGeoms()):
                state=node.getGeomState(i);attr=state.getAttrib(MaterialAttrib)
                if attr and 'White' in attr.getMaterial().getName():
                    mat=Material(attr.getMaterial());c=mat.getEmission();mat.setEmission(Vec4(c.x*8,c.y*8,c.z*8,0));node.setGeomState(i,state.addAttrib(MaterialAttrib.make(mat)))
        lamp=PointLight('illuminator-local-light');lamp.setColor(LColor(5.6,5.2,4.5,1));lamp.setAttenuation((.45,.10,.085))
        self.light_np=self.light_root.attachNewNode(lamp);self.light_np.setZ(.19);self.light_root.hide()
        self._reveal_shader=None;self._reveal_source=None
        self.actor_changed()

    def actor_changed(self):
        actor=self.game.actor
        if id(actor) not in self.mini_models:
            socket=self.game.equipment.mounts[id(actor)]['control']
            model=self.mini_template.copyTo(socket);model.setName('wall-hang-mini-pickaxe');model.hide();self.mini_models[id(actor)]=model
        if self.hanging:self.pose()

    def selection_changed(self):
        self.detach();self.set_light(False);self.e_held=False;self.e_consumed=False;self.jump_push_remaining=0

    def set_e(self,pressed):
        g=self.game
        if not pressed:
            self.e_held=False;self.e_consumed=False
            if self.hanging:self.detach()
            return
        life = getattr(g, 'player_life', None)
        if life is not None and (life.active or g.health <= 0):
            if not self.e_held:
                life.request_revive()
                self.e_held = self.e_consumed = True
            return
        if hasattr(g,'inventory') and g.inventory.visible:return
        if self.e_held:return
        self.e_held=True;self.e_consumed=False
        if g.try_interact():
            self.e_consumed=True;self.detach();return
        if g.equipment.tool_id=='illuminator':self.set_light(not self.light_active)

    def set_light(self,enabled):
        self.light_active=bool(enabled)
        if enabled:
            self.light_root.setPos(self.game.player_x+.65,self.game.player_y,self.game.player_z+1.65)
            self.light_root.show();self.game.render.setLight(self.light_np)
        else:self.light_root.hide();self.game.render.clearLight(self.light_np)

    def contact(self):
        g=self.game;forward=g.player_root.getQuat(g.render).xform(Vec3(0,-1,0));best=None
        for wall in g.climb_walls:
            if not wall.bottom+.15<g.player_z+1.55<wall.top-.02:continue
            x1,x2=wall.x-wall.width/2,wall.x+wall.width/2;y1,y2=wall.y-wall.depth/2,wall.y+wall.depth/2
            cy=max(y1,min(y2,g.player_y));cx=max(x1,min(x2,g.player_x))
            sides=[(Vec2(x1,cy),Vec2(-1,0)),(Vec2(x2,cy),Vec2(1,0)),(Vec2(cx,y1),Vec2(0,-1)),(Vec2(cx,y2),Vec2(0,1))]
            for point,normal in sides:
                delta=point-Vec2(g.player_x,g.player_y);distance=delta.length()
                if distance>WALL_REACH or (-delta).dot(normal)<-.025:continue
                toward=delta/distance if distance>.0001 else -normal
                if Vec2(forward.x,forward.y).dot(toward)<-1e-6:continue
                if best is None or distance<best[0]:best=(distance,wall,point,normal)
        return best

    def before_step(self,dt):
        self.detach_cooldown=max(0,self.detach_cooldown-dt)
        self.jump_push_remaining=max(0,self.jump_push_remaining-dt)
        g=self.game
        # E-hold is buffered only for wall hanging. Doors, pickups and chests
        # consume a fresh key press in set_e(), never a later proximity change.
        if self.hanging and (not self.e_held or self.e_consumed or g.equipment.tool_id!='mini_pickaxe' or g.attacking or g.hurt_remaining>0 or g.charge.owns_animation):self.detach()
        if self.hanging:
            g.velocity_x=g.velocity_y=0.;g.velocity_z=-SLIDE_SPEED;g.grounded=False

    def after_step(self):
        g=self.game
        if self.hanging:
            if g.grounded:self.detach()
            else:self.pose()
        elif (g.equipment.tool_id=='mini_pickaxe' and self.e_held and not self.e_consumed and self.detach_cooldown<=0
              and not g.grounded and not g.attacking and not g.charge.owns_animation and g.hurt_remaining<=0):
            hit=self.contact()
            if hit:
                _,self.wall,point,self.wall_normal=hit
                # Keep the short shaft and both hands outside the wall while
                # letting the small pickaxe head bite into its surface.
                g.player_x,g.player_y=(point+self.wall_normal*.47)
                toward=-self.wall_normal;g.facing_heading=180-math.degrees(math.atan2(toward.x,toward.y));g.player_root.setH(g.facing_heading)
                self.hanging=True;self.jump_push_remaining=0.;g.velocity_x=g.velocity_y=0.;g.velocity_z=-SLIDE_SPEED;self.pose()

    def pose(self):
        g=self.game;g.actor.stop();g.actor.pose('WallHang',0);g.actor.update(force=True);g.current_animation='WallHang'
        for key,model in self.mini_models.items():model.show() if key==id(g.actor) else model.hide()

    def detach(self):
        if not self.hanging:return
        self.hanging=False;self.wall=None;self.game.current_animation='';self.game.velocity_z=min(0,self.game.velocity_z)
        for model in self.mini_models.values():model.hide()
        self.game.equipment.update_visibility()

    def jump(self):
        if not self.hanging:return False
        normal=Vec2(self.wall_normal);self.detach();g=self.game
        g.grounded=False;g.velocity_z=12.;self.jump_push=normal*WALL_JUMP_SPEED;self.jump_push_remaining=WALL_JUMP_PUSH_TIME;self.detach_cooldown=.18
        g.velocity_x,g.velocity_y=self.jump_push.x,self.jump_push.y
        g.facing_heading=180-math.degrees(math.atan2(normal.x,normal.y));g.player_root.setH(g.facing_heading)
        g._play_animation('Jump',restart=True);return True

    def drive_velocity(self):
        if self.jump_push_remaining>0 and not self.hanging:
            self.game.velocity_x,self.game.velocity_y=self.jump_push.x,self.jump_push.y
        if self.hanging:self.game.velocity_x=self.game.velocity_y=0.;self.game.velocity_z=-SLIDE_SPEED

    def update_light(self,dt):
        g=self.game
        if self.light_active:
            offset=g.player_root.getQuat(g.render).xform(Vec3(.65,.12,1.65))
            target=Vec3(g.player_x,g.player_y,g.player_z)+offset
            self.light_root.setPos(self.light_root.getPos()+(target-self.light_root.getPos())*min(1,dt*12))
        inside=g.cave_bounds[0]<g.player_x<g.cave_bounds[1] and g.cave_bounds[2]<g.player_y<g.cave_bounds[3] and g.player_z<7
        if inside!=g.in_cave:
            g.in_cave=inside
            if inside:
                g.player_root.setLightOff(g.sun_light_np);g.player_root.setLightOff(g.ambient_np);g.player_root.setLight(g.cave_ambient_np)
            else:
                g.player_root.clearLight(g.sun_light_np);g.player_root.clearLight(g.ambient_np);g.player_root.clearLight(g.cave_ambient_np)
        self._update_secret_reveal()

    def _update_secret_reveal(self):
        g=self.game
        # ToolActions is constructed before simplepbr; compile lazily once its
        # real shader is available, and rebuild only if the pipeline changes.
        shader=g.render.getShader()
        if shader is not None and shader!=self._reveal_source:
            self._reveal_shader=make_reveal_shader(shader);self._reveal_source=shader
        center=self.light_np.getPos(g.render)
        for chest in g.chests:
            if chest['opened']:continue
            if chest['secret']:
                root=chest['root']
                if self._reveal_shader is not None:
                    root.setShader(self._reveal_shader)
                    root.setShaderInput('reveal_sphere',Vec4(center.x,center.y,center.z,ILLUMINATOR_RADIUS))
                    root.setShaderInput('reveal_feather',ILLUMINATOR_FEATHER)
                    root.setTransparency(TransparencyAttrib.MAlpha)
                bounds=root.getTightBounds(g.render)
                nearest=(Vec3(*(max(bounds[0][i],min(bounds[1][i],center[i])) for i in range(3)))
                         if bounds else root.getPos(g.render))
                visible=(self.light_active and self._reveal_shader is not None
                         and (nearest-center).length()<ILLUMINATOR_RADIUS)
                chest['visible']=visible
                if visible:root.show()
                else:root.hide()
                # An unrevealed chest must not betray itself via an otherwise
                # fully visible shadow outside the illuminator sphere.
                root.hide(BitMask32.bit(2))
