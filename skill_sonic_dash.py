"""Independent in-place clips, persistent dash state, and interrupting blink.

World movement belongs to the game, never to exported character animations.
"""
from pathlib import Path
import math
from panda3d.core import Filename,Vec3,Vec2,TransparencyAttrib

ROOT=Path(__file__).parent
CLIPS={'DashRun':(.20,True),'DashAir':(.40,True),'DashImpact':(.30,False),'BlinkStrike':(1/3,False)}
DASH_SPEED=12.0
BLINK_DISTANCE=4.0
BLINK_EVENT=.05
TRANSITION_TIME=.045

def load_animations(actor):
    actor.loadAnims({name:Filename.fromOsSpecific(str(ROOT/'assets/animations'/f'{name}_120fps.bam')) for name in CLIPS})
    actor.bindAllAnims()

class SkillEffects:
    def __init__(self,game):
        self.game=game
        self.templates={name:game.loader.loadModel(Filename.fromOsSpecific(str(ROOT/'assets/models/effects'/file)))
                        for name,file in [('sonic','sonic_wave.glb'),('blink','blink_slash.glb')]}
        self.pulses=[]
        self.events=[]

    def emit(self,kind,position,heading,*,impact=False,distance=4):
        root=self.game.render.attachNewNode('sonic-impact' if impact else kind+'-skill-effect')
        self.templates[kind].copyTo(root);root.setPos(position);root.setH(heading)
        root.setTransparency(TransparencyAttrib.MAlpha);root.setDepthWrite(False)
        self.pulses.append(dict(root=root,kind=kind,elapsed=0.,impact=impact,distance=distance))
        self.events.append('impact' if impact else kind)

    def update(self,dt):
        for pulse in self.pulses[:]:
            pulse['elapsed']+=dt
            duration=.38 if pulse['kind']=='blink' else .32
            t=pulse['elapsed']/duration
            if t>=1:
                pulse['root'].removeNode();self.pulses.remove(pulse);continue
            if pulse['kind']=='sonic':
                size=.25+.85*(1-(1-t)**2)
                if pulse['impact']:size*=1.1
                pulse['root'].setScale(size)
            else:
                pulse['root'].setScale(1,max(.08,pulse['distance']/4),1)
            pulse['root'].setColorScale(1,1,1,(1-t)**.7)

class SonicDash:
    def __init__(self,game):
        self.game=game;self.active=False;self.impact_remaining=0.
        self.blink_elapsed=None;self.blinked=False;self.elapsed=0.
        self.clip=None;self.clip_time=0.;self.previous=None;self.previous_time=0.;self.transition=0.
        self.effects=SkillEffects(game)
        self.last_blink_distance=0.;self.last_stop_reason=None

    @property
    def owns_animation(self):return self.active or self.impact_remaining>0 or self.blink_elapsed is not None

    @property
    def movement_locked(self):return self.impact_remaining>0 or self.blink_elapsed is not None

    def _forward(self):return self.game.player_root.getQuat(self.game.render).xform(Vec3(0,-1,0))

    def _reset_blend(self):
        actor=self.game.actor;actor.setBlend(animBlend=False)
        self.clip=None;self.previous=None;self.clip_time=0.

    def start(self):
        g=self.game
        if self.owns_animation or g.attacking or g.hurt_remaining>0:return False
        self.active=True;self.elapsed=0.;self.last_stop_reason=None
        forward=self._forward();g.velocity_x,g.velocity_y=forward.x*DASH_SPEED,forward.y*DASH_SPEED
        origin=g.player_root.getPos(g.render)-forward*.25+Vec3(0,0,.85)
        self.effects.emit('sonic',origin,g.player_root.getH(g.render))
        self._select('DashRun' if g.grounded else 'DashAir',immediate=True)
        return True

    def cancel_for_other_skill(self):
        if not self.owns_animation:return
        self.active=False;self.impact_remaining=0.;self.blink_elapsed=None
        self.last_stop_reason='other_skill';self.game.velocity_x=self.game.velocity_y=0.
        self._reset_blend()

    def start_blink(self):
        g=self.game
        if g.attacking or g.hurt_remaining>0 or self.impact_remaining>0 or self.blink_elapsed is not None:return False
        self.cancel_for_other_skill()
        self.active=False;self.blink_elapsed=0.;self.blinked=False
        g.velocity_x=g.velocity_y=0.;self._select('BlinkStrike',immediate=True)
        return True

    def drive_velocity(self):
        if self.active:
            forward=self._forward();self.game.velocity_x,self.game.velocity_y=forward.x*DASH_SPEED,forward.y*DASH_SPEED
        elif self.movement_locked:self.game.velocity_x=self.game.velocity_y=0.

    def obstacle_fraction(self,start,end):
        """Swept horizontal capsule bounds; standing on a platform is not impact."""
        g=self.game;best=1.;p0=Vec3(start.x,start.y,0);p1=Vec3(end.x,end.y,0)
        for platform in g.platforms:
            if min(start.z,end.z)>=platform.top-.035 or max(start.z,end.z)+1.72<=platform.bottom:continue
            low=Vec3(platform.x-platform.width/2-.30,platform.y-platform.depth/2-.30,-1)
            high=Vec3(platform.x+platform.width/2+.30,platform.y+platform.depth/2+.30,1)
            hit=g._segment_box(p0,p1,low,high)
            if hit is not None:best=min(best,hit)
        for dummy in g.dummies:
            pos=dummy['root'].getPos(g.render)
            if min(start.z,end.z)>=pos.z+2.2 or max(start.z,end.z)+1.72<=pos.z:continue
            hit=g._segment_box(p0,p1,Vec3(pos.x-1.05,pos.y-.55,-1),Vec3(pos.x+1.05,pos.y+.55,1))
            if hit is not None:best=min(best,hit)
        return best

    def check_collision(self,start):
        if not self.active:return
        g=self.game;end=Vec3(g.player_x,g.player_y,g.player_z);fraction=self.obstacle_fraction(start,end)
        if fraction<1:
            delta=end-start;length=max(.001,Vec2(delta.x,delta.y).length())
            fraction=max(0,fraction-.025/length)
            g.player_x=start.x+delta.x*fraction;g.player_y=start.y+delta.y*fraction
            self.collide()

    def collide(self):
        if not self.active:return False
        g=self.game;self.active=False;self.impact_remaining=.30;self.last_stop_reason='collision'
        g.velocity_x=g.velocity_y=0.
        origin=Vec3(g.player_x,g.player_y,g.player_z)+self._forward()*.55+Vec3(0,0,.85)
        self.effects.emit('sonic',origin,g.player_root.getH(g.render),impact=True)
        self._select('DashImpact',immediate=True)
        return True

    def _select(self,name,immediate=False):
        if self.clip==name:return
        actor=self.game.actor
        self.previous=self.clip if not immediate else None;self.previous_time=self.clip_time
        self.clip=name;self.clip_time=0.;self.transition=0.
        actor.stop();actor.setBlend(animBlend=True)
        for clip in actor.getAnimNames():actor.setControlEffect(clip,0)
        actor.pose(name,0);actor.setControlEffect(name,0 if self.previous else 1)
        if self.previous:actor.pose(self.previous,self._frame(self.previous,self.previous_time));actor.setControlEffect(self.previous,1)
        self.game.current_animation=name

    def _frame(self,name,time):
        duration,loop=CLIPS[name];control=self.game.actor.getAnimControl(name)
        time=time%duration if loop else min(time,duration)
        return min(max(0,control.getNumFrames()-2),int(time*120))

    def update_animation(self,dt):
        if not self.owns_animation:return False
        g=self.game
        if self.blink_elapsed is not None:
            self.blink_elapsed+=dt
            if not self.blinked and self.blink_elapsed>=BLINK_EVENT:
                self.blinked=True;start=Vec3(g.player_x,g.player_y,g.player_z);forward=self._forward();target=start+forward*BLINK_DISTANCE
                fraction=self.obstacle_fraction(start,target);distance=max(0,BLINK_DISTANCE*fraction-.025) if fraction<1 else BLINK_DISTANCE
                self.last_blink_distance=distance;target=start+forward*distance
                g.player_x,g.player_y=target.x,target.y
                self.effects.emit('blink',target+Vec3(0,0,.35),g.player_root.getH(g.render),distance=distance)
            if self.blink_elapsed>=CLIPS['BlinkStrike'][0]:
                self.blink_elapsed=None;self._reset_blend();return False
        elif self.impact_remaining>0:
            self.impact_remaining=max(0,self.impact_remaining-dt)
            if self.impact_remaining==0:self._reset_blend();return False
        else:
            self.elapsed+=dt;self._select('DashRun' if g.grounded else 'DashAir')
        self.clip_time+=dt;g.actor.pose(self.clip,self._frame(self.clip,self.clip_time))
        if self.previous:
            self.previous_time+=dt;self.transition+=dt;alpha=min(1,self.transition/TRANSITION_TIME)
            g.actor.pose(self.previous,self._frame(self.previous,self.previous_time))
            g.actor.setControlEffect(self.previous,1-alpha);g.actor.setControlEffect(self.clip,alpha)
            if alpha==1:self.previous=None
        else:g.actor.setControlEffect(self.clip,1)
        g.actor.update(force=True)
        return True

    def actor_changed(self):
        if self.clip and self.owns_animation:
            name,time=self.clip,self.clip_time
            self.clip=None;self._select(name,immediate=True);self.clip_time=time
            self.game.actor.pose(name,self._frame(name,time));self.game.actor.update(force=True)
