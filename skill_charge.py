"""Independent in-place clips, persistent dash state, and interrupting slash.

World movement belongs to the game, never to exported character animations.
"""
from pathlib import Path
import json
from game_assets import PACK
from panda3d.core import Filename,Vec3,Vec2,Vec4,TransparencyAttrib,Material,MaterialAttrib,BitMask32,GeomNode

ROOT=Path(__file__).parent
# Match the approved 36fps Blender preview (two frames per running pose).
PREVIEW_RATE=36/120
RUN_POSE_RATE=18.0
CLIPS={'ChargeRun':(6/RUN_POSE_RATE,True),'ChargeAir':((1/3)/PREVIEW_RATE,True),'ChargeImpact':((1/3)/PREVIEW_RATE,False),'ChargeSlash':(.12/PREVIEW_RATE,False)}
CHARGE_SPEED=12.0
IMPACT_PUSH_SPEED=4.5
IMPACT_LIFT_SPEED=4.0
AIR_RISING_BOOST=2.8
SLASH_DISTANCE=6.9
SLASH_EVENT=0.0
SLASH_EFFECT_DURATION=.22
SLASH_REVEAL_DURATION=.04
SLASH_PREVIEW=json.loads((PACK/'animations/ChargeSlash_timeline.json').read_text())

def slash_effect_phase(elapsed):
    index=min(len(SLASH_PREVIEW['rows'])-1,max(0,int(elapsed*120+1e-7)))
    visible=SLASH_PREVIEW['rows'][index]['visible']
    return int(visible[0].split('_')[1]) if visible else -1

def slash_phase_time(phase):
    if phase<13:return phase*SLASH_REVEAL_DURATION/13
    if phase<25:return SLASH_REVEAL_DURATION+(phase-13)*.10/12
    return .14+(phase-25)*.08/7

def load_animations(actor):
    actor.loadAnims({name:Filename.fromOsSpecific(str(PACK/'animations'/f'{name}.bam')) for name in CLIPS})
    actor.bindAllAnims()

class SkillEffects:
    def __init__(self,game):
        self.game=game
        self.templates={name:game.loader.loadModel(Filename.fromOsSpecific(str(PACK/'effects'/file)))
                        for name,file in [('sonic','sonic.glb'),('slash','charge_slash.glb')]}
        self.pulses=[]
        self.events=[]
        # The installed glTF loader does not read KHR_materials_emissive_strength.
        strengths={'ChargeSlash_Neon_Red':4,'ChargeSlash_Hot_Edge':14,'ChargeSlash_Red_Glow':2,
                   'ChargeSlash_Ember':1.8,'ChargeSlash_Inner_Energy':1.2}
        for path in self.templates['slash'].findAllMatches('**/+GeomNode'):
            node=path.node()
            for index in range(node.getNumGeoms()):
                state=node.getGeomState(index);attribute=state.getAttrib(MaterialAttrib)
                if attribute:
                    mat=Material(attribute.getMaterial());power=next((power for name,power in strengths.items() if mat.getName().startswith(name)),1)
                    if 'HybridSupport' in mat.getName():power*=.70
                    color=mat.getEmission();mat.setEmission(Vec4(color.x*power,color.y*power,color.z*power,0))
                    node.setGeomState(index,state.addAttrib(MaterialAttrib.make(mat)))

    def emit(self,kind,position,heading,*,impact=False,distance=4):
        root=self.game.render.attachNewNode('sonic-impact' if impact else kind+'-skill-effect')
        self.templates[kind].copyTo(root);root.setPos(position);root.setH(heading)
        if kind=='slash':root.hide(BitMask32.bit(2))
        root.setTransparency(TransparencyAttrib.MAlpha);root.setDepthWrite(kind=='slash')
        emissions={}
        if kind=='slash':
            # PBR emission is independent of ColorScale. Each pulse owns its fading materials.
            for phase in root.findAllMatches('**/SlashFrame_*'):
                if not isinstance(phase.node(),GeomNode):continue
                materials=[]
                for path in [phase]:
                    node=path.node()
                    for index in range(node.getNumGeoms()):
                        state=node.getGeomState(index);attribute=state.getAttrib(MaterialAttrib)
                        if attribute:
                            mat=Material(attribute.getMaterial());base=Vec4(mat.getEmission())
                            node.setGeomState(index,state.addAttrib(MaterialAttrib.make(mat)))
                            materials.append((mat,base))
                emissions[phase.getName()]=materials
        self.pulses.append(dict(root=root,kind=kind,elapsed=0.,impact=impact,distance=distance,emissions=emissions))
        self.events.append('impact' if impact else kind)

    def update(self,dt):
        for pulse in self.pulses[:]:
            pulse['elapsed']+=dt
            elapsed=pulse['elapsed']*PREVIEW_RATE
            duration=SLASH_EFFECT_DURATION if pulse['kind']=='slash' else .10
            t=elapsed/duration
            if t>=1:
                pulse['root'].removeNode();self.pulses.remove(pulse);continue
            if pulse['kind']=='sonic':
                growth=min(1.,elapsed/.10)
                size=.25+.85*growth
                if pulse['impact']:size*=1.1
                pulse['root'].setScale(size)
            else:
                pulse['root'].setScale(1.0)
                frame=slash_effect_phase(elapsed+1e-8)
                for part in pulse['root'].findAllMatches('**/SlashFrame_*'):
                    part.show() if part.getName().startswith(f'SlashFrame_{frame:02}') else part.hide()
            alpha=(1-t)**.7
            if pulse['kind']=='sonic':
                fade=max(0.,min(1.,elapsed/.10))
                alpha=1-fade
            elif pulse['kind']=='slash':
                alpha=1.0  # Solid blade erodes along its length without layered transparency artifacts.
            if pulse['kind']=='slash' and elapsed>.14:
                alpha=max(0.,(duration-elapsed)/.08)
                pulse['root'].setDepthWrite(False)
            brightness=(1.0 if t<.18 else max(0.,(1-t)/.82)**1.1) if pulse['kind']=='slash' else alpha
            if pulse['kind']=='slash':
                for name,materials in pulse['emissions'].items():
                    if name.startswith(f'SlashFrame_{frame:02}'):
                        for mat,emission in materials:mat.setEmission(emission*brightness)
            pulse['root'].setColorScale(brightness,brightness,brightness,alpha)

class ChargeSkill:
    def __init__(self,game):
        self.game=game;self.active=False;self.impact_remaining=0.
        self.rebounding=False;self.rebound_velocity=Vec3(0,0,0)
        self.slash_elapsed=None;self.slashed=False;self.elapsed=0.
        self.clip=None;self.clip_time=0.;self.previous=None;self.previous_time=0.;self.transition=0.
        self.effects=SkillEffects(game)
        self.last_slash_distance=0.;self.last_stop_reason=None
        self.cast_id=0
        self.slash_start=self.slash_end=None
        self.charge_start_health=0.
        self.charge_start_max_health=0.
        self.charge_start_defense=0.
        self.charge_attack_damage=0.
        self.collision_damage=0.
        self.hit_target=None
        self.collision_origin=None
        self.invulnerability_remaining=0.

    @property
    def invulnerable(self):
        # The latest combat rule protects the collision recoil until landing;
        # unrelated airtime and the preceding charge run grant no immunity.
        return self.rebounding and not self.game.grounded

    @property
    def phase_through_entities(self):
        return self.slash_elapsed is not None

    @property
    def owns_animation(self):return self.active or self.impact_remaining>0 or self.slash_elapsed is not None

    @property
    def movement_locked(self):return self.impact_remaining>0 or self.slash_elapsed is not None

    def _forward(self):return self.game.player_root.getQuat(self.game.render).xform(Vec3(0,-1,0))

    def _reset_blend(self):
        actor=self.game.actor;actor.setBlend(animBlend=False)
        self.clip=None;self.previous=None;self.clip_time=0.

    def start(self):
        g=self.game
        if (self.owns_animation or g.attacking or g.hurt_remaining>0
                or (hasattr(g,'god_skill') and g.god_skill.active)):return False
        current_health=max(0.,min(float(g.health),float(g.max_health)))
        if current_health<=0:return False
        self.charge_start_health=current_health
        self.charge_start_max_health=max(0.,float(g.max_health))
        self.charge_start_defense=max(0.,float(g.equipment.defense))
        self.charge_attack_damage=self.charge_start_max_health*self.charge_start_defense
        self.collision_damage=0.
        self.hit_target=None
        self.collision_origin=None
        self.cast_id+=1
        self.active=True;self.elapsed=0.;self.last_stop_reason=None
        self.slash_start=self.slash_end=None
        if not g.grounded and g.velocity_z>0:
            g.velocity_z+=AIR_RISING_BOOST
        forward=self._forward();g.velocity_x,g.velocity_y=forward.x*CHARGE_SPEED,forward.y*CHARGE_SPEED
        origin=g.player_root.getPos(g.render)-forward*.25+Vec3(0,0,.85)
        self.effects.emit('sonic',origin,g.player_root.getH(g.render))
        self._select('ChargeRun' if g.grounded else 'ChargeAir',immediate=True)
        return True

    def cancel_for_other_skill(self):
        if not self.owns_animation:return
        self.active=False;self.impact_remaining=0.;self.slash_elapsed=None;self.rebounding=False
        self.last_stop_reason='other_skill';self.game.velocity_x=self.game.velocity_y=0.
        self._reset_blend()

    def start_slash(self):
        g=self.game
        if not self.active or not g.grounded:return False
        if g.attacking or g.hurt_remaining>0 or self.impact_remaining>0 or self.slash_elapsed is not None:return False
        self.cancel_for_other_skill()
        self.cast_id+=1
        self.active=False;self.slash_elapsed=0.;self.slashed=False
        g.velocity_x=g.velocity_y=0.;self._select('ChargeSlash',immediate=True)
        self.update_animation(0.)
        self.effects.update(0.)
        return True

    def drive_velocity(self):
        if self.active:
            forward=self._forward();self.game.velocity_x,self.game.velocity_y=forward.x*CHARGE_SPEED,forward.y*CHARGE_SPEED
        elif self.rebounding:
            self.game.velocity_x,self.game.velocity_y=self.rebound_velocity.x,self.rebound_velocity.y
        elif self.movement_locked:self.game.velocity_x=self.game.velocity_y=0.

    def obstacle_hit(self,start,end,*,include_entities=True):
        """Swept horizontal capsule bounds; standing on a platform is not impact."""
        g=self.game;best=1.;target=None;p0=Vec3(start.x,start.y,0);p1=Vec3(end.x,end.y,0)
        for platform in g.platforms:
            if getattr(platform,'heightfield',None):
                point,normal=platform.heightfield.constrain_motion(start,end,g.grounded)
                if normal is not None:
                    length=Vec2(end.x-start.x,end.y-start.y).length()
                    fraction=Vec2(point[0]-start.x,point[1]-start.y).length()/max(1e-8,length)
                    if fraction<best:best=fraction;target=None
                continue
            top=platform.height_at(end.x,end.y) if hasattr(platform,'height_at') else platform.top
            if min(start.z,end.z)>=top-.035 or max(start.z,end.z)+1.72<=platform.bottom:continue
            if getattr(g,'reference_world',None) is not None and g.grounded and end.z>=top-.035:
                if abs(end.z-start.z)<=.32:continue
                if getattr(platform,'profile',()) and abs(start.z-platform.height_at(start.x,start.y))<.04:continue
            low=Vec3(platform.x-platform.width/2-.30,platform.y-platform.depth/2-.30,-1)
            high=Vec3(platform.x+platform.width/2+.30,platform.y+platform.depth/2+.30,1)
            hit=g._segment_box(p0,p1,low,high)
            if hit is not None and hit<best:best=hit;target=None
        for dummy in g.dummies if include_entities else ():
            if dummy.get('dead',False) or ('health' in dummy and dummy['health']<=0):continue
            bounds=getattr(g,'target_bounds',None)
            if bounds is not None:
                low,high=bounds(dummy)
            else:
                # ChargeSkill also supports the small standalone simulation
                # hosts used by the collision tools (without the full mixin).
                pos=dummy['root'].getPos(g.render);w,d,h=dummy.get('bounds_size',(1.5,.5,2.2))
                low,high=pos+Vec3(-w/2,-d/2,0),pos+Vec3(w/2,d/2,h)
            if min(start.z,end.z)>=high.z or max(start.z,end.z)+1.72<=low.z:continue
            hit=g._segment_box(p0,p1,Vec3(low.x-.30,low.y-.30,-1),Vec3(high.x+.30,high.y+.30,1))
            if hit is not None and hit<best:best=hit;target=dummy
        return best,target

    def obstacle_fraction(self,start,end,*,include_entities=True):
        return self.obstacle_hit(start,end,include_entities=include_entities)[0]

    def check_collision(self,start):
        if not self.active:return
        g=self.game;end=Vec3(g.player_x,g.player_y,g.player_z);fraction,target=self.obstacle_hit(start,end)
        if fraction<1:
            delta=end-start;length=max(.001,Vec2(delta.x,delta.y).length())
            fraction=max(0,fraction-.025/length)
            g.player_x=start.x+delta.x*fraction;g.player_y=start.y+delta.y*fraction
            self.collide(target)

    def collide(self,target=None):
        if not self.active:return False
        self.cast_id+=1
        g=self.game;self.active=False;self.impact_remaining=CLIPS['ChargeImpact'][0];self.last_stop_reason='collision'
        self.hit_target=target
        self.collision_damage=self.charge_attack_damage
        self.collision_origin=Vec3(g.player_x,g.player_y,g.player_z)
        self.invulnerability_remaining=0.
        backward=-self._forward()*IMPACT_PUSH_SPEED
        self.rebounding=True;self.rebound_velocity=backward
        g.velocity_x,g.velocity_y=backward.x,backward.y
        g.velocity_z=IMPACT_LIFT_SPEED;g.grounded=False
        origin=Vec3(g.player_x,g.player_y,g.player_z)+self._forward()*.55+Vec3(0,0,.85)
        self.effects.emit('sonic',origin,g.player_root.getH(g.render),impact=True)
        if hasattr(g,'add_camera_shake'):g.add_camera_shake(.075,.22)
        self._select('ChargeImpact',immediate=True)
        return True

    def _select(self,name,immediate=False):
        if self.clip==name:return
        self.clip=name;self.clip_time=0.;self.previous=None
        actor=self.game.actor;actor.stop();actor.setBlend(animBlend=False)
        actor.pose(name,0);actor.update(force=True);self.game.current_animation=name

    def _frame(self,name,time):
        duration,loop=CLIPS[name];control=self.game.actor.getAnimControl(name)
        sample_rate=RUN_POSE_RATE if name=='ChargeRun' else ((10/.12) if name=='ChargeSlash' else 30)*PREVIEW_RATE
        ticks=int((time+1e-8)*sample_rate);count=round(duration*sample_rate)
        logical=ticks%count if loop else min(count-1,ticks)
        return min(max(0,control.getNumFrames()-(1 if name=='ChargeRun' else 2)),logical*(1 if name=='ChargeRun' else 4))

    def update_animation(self,dt):
        self.invulnerability_remaining=max(0.,self.invulnerability_remaining-max(0.,dt))
        if not self.owns_animation:return False
        g=self.game
        if self.slash_elapsed is not None:
            self.slash_elapsed+=dt
            if not self.slashed and self.slash_elapsed>=SLASH_EVENT:
                self.slashed=True;start=Vec3(g.player_x,g.player_y,g.player_z);forward=self._forward();target=start+forward*SLASH_DISTANCE
                # Slash relocates in one step. Only solid world geometry may
                # shorten it; monsters and trigger hazards along the path do
                # not collide with the player's body during the relocation.
                fraction=self.obstacle_fraction(start,target,include_entities=False);distance=max(0,SLASH_DISTANCE*fraction-.025) if fraction<1 else SLASH_DISTANCE
                self.last_slash_distance=distance;target=start+forward*distance
                self.slash_start,self.slash_end=Vec3(start),Vec3(target)
                g.player_x,g.player_y=target.x,target.y
                offset=g.player_root.getQuat(g.render).xform(Vec3(*SLASH_PREVIEW['origin_local']))
                self.effects.emit('slash',target+offset,g.player_root.getH(g.render))
            if self.slash_elapsed>=CLIPS['ChargeSlash'][0]:
                self.slash_elapsed=None;self._reset_blend();return False
        elif self.impact_remaining>0:
            if self.rebounding:
                if g.grounded:
                    self.rebounding=False;self.impact_remaining=0.
                    g.velocity_x=g.velocity_y=0.
                    self._reset_blend();return False
            else:self.impact_remaining=max(0,self.impact_remaining-dt)
            if self.impact_remaining==0:self._reset_blend();return False
        else:
            self.elapsed+=dt;self._select('ChargeRun' if g.grounded else 'ChargeAir')
        self.clip_time+=dt;g.actor.pose(self.clip,self._frame(self.clip,self.clip_time))
        g.actor.update(force=True)
        return True

    def actor_changed(self):
        if self.clip and self.owns_animation:
            name,time=self.clip,self.clip_time
            self.clip=None;self._select(name,immediate=True);self.clip_time=time
            self.game.actor.pose(name,self._frame(name,time));self.game.actor.update(force=True)

