"""God skill damage from the exported effect tracks, independent of rendering.

The five uncharged projectiles have separate hit ledgers. Repeated core,
storm and following-field hits use fixed clocks rather than rendered frames.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import gltf
from panda3d.core import NodePath, Point3, Quat, TransformState, Vec3

from game_assets import PACK
from damage_ticks import evenly_spaced_tick
from god_empowered import LAYOUT
from god_of_pickaxe_runtime import _quat
from god_of_pickaxe_timing import smooth

FPS = 120
CORE_HITS = 27
STORM_HITS = 10
FIELD_INTERVAL = .33
EPSILON = 1e-7
AXES = (Vec3(1,0,0),Vec3(0,1,0),Vec3(0,0,1))


def cylinder_overlaps(center, radius, bottom, top, low, high):
    """Partial AABB overlap counts; a target's center need not be inside."""
    if high.z < bottom or low.z > top:return False
    x=max(low.x,min(high.x,center.x));y=max(low.y,min(high.y,center.y))
    return (x-center.x)**2+(y-center.y)**2 <= radius*radius+EPSILON


def sphere_overlaps(center, radius, low, high):
    nearest=Vec3(*(max(low[i],min(high[i],center[i])) for i in range(3)))
    return (nearest-center).lengthSquared() <= radius*radius+EPSILON


@dataclass
class Box:
    center: Vec3
    half: Vec3
    axes: tuple

    def in_world(self,anchor,rotation):
        return Box(anchor+rotation.xform(self.center),self.half,
                   tuple(rotation.xform(axis) for axis in self.axes))


def swept_box_overlaps(start, end, low, high):
    """Continuous SAT for a small exported-frame movement of an oriented box.

    Both endpoint orientations contribute projected extents. This prevents a
    fast disc skipping a thin enemy while retaining its narrow mesh dimensions.
    """
    other=(low+high)*.5;half=(high-low)*.5
    axes=list(AXES)+list(start.axes)+list(end.axes)
    axes.extend(axis.cross(world) for axis in start.axes+end.axes for world in AXES)
    near,far=0.,1.;delta=end.center-start.center
    for axis in axes:
        if axis.lengthSquared()<1e-10:continue
        radius=max(sum(abs(axis.dot(a))*start.half[i] for i,a in enumerate(start.axes)),
                   sum(abs(axis.dot(a))*end.half[i] for i,a in enumerate(end.axes)))
        radius+=sum(abs(axis[i])*half[i] for i in range(3))
        offset=axis.dot(start.center-other);speed=axis.dot(delta)
        if abs(speed)<1e-10:
            if abs(offset)>radius+EPSILON:return False
        else:
            a,b=(-radius-offset)/speed,(radius-offset)/speed
            near=max(near,min(a,b));far=min(far,max(a,b))
            if near>far+EPSILON:return False
    return True


def _transform(row):
    return TransformState.makePosQuatScale(Point3(*row['position']),_quat(*row['rotation']),
                                           Vec3(*(max(.001,v) for v in row['scale']))).getMat()


def _box(bounds,matrix):
    low,high=bounds;half=(high-low)*.5;directions=[];sizes=[]
    for i,axis in enumerate(AXES):
        direction=matrix.xformVec(axis);length=direction.length()
        directions.append(direction/max(1e-12,length));sizes.append(half[i]*length)
    return Box(matrix.xformPoint((low+high)*.5),Vec3(*sizes),tuple(directions))


class EffectGeometry:
    """Cache only collision metadata from active GLBs/timelines, never new VFX."""
    def __init__(self,skill=None):
        folder=PACK/'god_of_pickaxe'
        self.uncharged=json.loads((folder/'uncharged_impact_timeline.json').read_text())
        self.charged=json.loads((folder/'charged_impact_timeline.json').read_text())
        effects=getattr(skill,'effects',None)
        uncharged=(effects.uncharged.model if effects else
                   NodePath(gltf.load_model(str(folder/'uncharged_impact.glb'))))
        charged=(effects.charged.model if effects else
                 NodePath(gltf.load_model(str(folder/'charged_impact.glb'))))
        bounds=[]
        for index in range(5):
            node=uncharged.find(f'**/GOP_Flying_Disc_{index:02}')
            if node.isEmpty():raise ValueError('Missing exported God projectile')
            bounds.append(node.getTightBounds(node))
        self.projectiles=[]
        for row in self.uncharged:
            objects=row['objects'];origin=_transform(objects['GOP_Impact_Weapon_Tip_Origin'])
            frame=[]
            for index in range(5):
                state=objects[f'GOP_Flying_Disc_{index:02}']
                frame.append(_box(bounds[index],_transform(state)*origin) if state.get('visible',True) else None)
            self.projectiles.append(frame)
        self.core_bounds={name:charged.find('**/'+name).getTightBounds(charged.find('**/'+name))
                          for name in ('GOP_Charged3D_Orb','GOP_Charged3D_Central_Plume')}
        # The central orb persists after the plume ends. Distribute the 27
        # contact opportunities over that complete exported lifetime; the
        # animated geometry below still decides whether each one actually hits.
        self.core_duration=float(self.charged[-1]['time'])
        empowered=getattr(getattr(skill,'empowered',None),'template',None)
        if empowered is None:
            empowered=NodePath(gltf.load_model(str(PACK/'effects/god_empowered/empowered_geometry.glb')))
        cfg=LAYOUT['impact'];heights=[]
        for index in range(cfg['storm_layers']):
            node=empowered.find(f'**/Storm_Band_{index%7:02}')
            low,high=node.getTightBounds(node);scale=2.2+(index%4)*.40;z=.75+index*.68
            heights.append((z+low.z*scale,z+high.z*scale))
        self.storm_bottom=min(0,min(low for low,high in heights))
        self.storm_top=max(high for low,high in heights)

    def core_overlaps(self,age,anchor,rotation,low,high):
        row=self.charged[min(len(self.charged)-1,max(0,int(age*FPS+1e-6)))]['objects']
        for name,bounds in self.core_bounds.items():
            state=row[name]
            if not state.get('visible',True):continue
            shape=_box(bounds,_transform(state)).in_world(anchor,rotation)
            if name.endswith('_Orb'):
                if sphere_overlaps(shape.center,max(shape.half),low,high):return True
            elif swept_box_overlaps(shape,shape,low,high):return True
        return False


@dataclass
class _Cast:
    cast_id: int
    started: float
    damage: float
    attack_type: str
    charged: bool
    empowered: bool
    impact_delay: float
    heading: float
    anchor: Vec3 | None = None
    rotation: Quat = field(default_factory=Quat)
    cancelled: bool = False
    field_enabled: bool = True
    field_tick: int = 0
    core_tick: int = 0
    storm_tick: int = 0
    sample: int = 0
    projectile_hits: list = field(default_factory=lambda:[set() for _ in range(5)])
    column_hits: dict = field(default_factory=dict)


class GodDamage:
    def __init__(self,game,geometry=None):
        self.game=game;self.geometry=geometry
        self.reset()

    def reset(self):
        """Discard pending zones/ticks and synchronize an explicit game reset."""
        game=self.game
        self.casts=[];self.events=[];self._known_casts=set()
        self._clock=float(getattr(game,'game_time',0.))
        self._previous_position=Vec3(game.player_x,game.player_y,game.player_z)

    def prewarm(self):
        """Build metadata at startup from the already-loaded visual models."""
        if self.geometry is None:
            self.geometry=EffectGeometry(self.game.god_skill)
        return self.geometry

    def start_cast(self,skill=None):
        skill=skill or self.game.god_skill
        if skill.cast_id in self._known_casts:return
        self._known_casts.add(skill.cast_id)
        if self.geometry is None:self.prewarm()
        g=self.game;equipment=g.equipment
        if skill.is_empowered:
            # The visible following field is refreshed, not duplicated, on recast.
            for old in self.casts:old.field_enabled=False
        now=float(getattr(g,'game_time',self._clock))
        self.casts.append(_Cast(skill.cast_id,now-max(0.,skill.elapsed),
                                float(equipment.attack_damage)*float(equipment.god_damage_multiplier),
                                equipment.attack_type,bool(skill.fully_charged),bool(skill.is_empowered),
                                float(skill.impact_time),float(g.player_root.getH(g.render))))

    def _targets(self):
        targets=getattr(self.game,'combat_targets',None)
        if callable(targets):targets=targets()
        if targets is None:targets=self.game.dummies
        return [target for target in targets if not target.get('dead',False)
                and target.get('health',target.get('hp',1))>0]

    def _hit(self,cast,target,multiplier,source,origin,tick_time=None):
        if target.get('health',target.get('hp',1))<=0:return
        amount=cast.damage*multiplier
        actual=self.game.deal_damage(target,amount,source=source,knockback_origin=origin,
                                     attack_type=cast.attack_type)
        event=dict(cast_id=cast.cast_id,source=source,target=id(target),
                   damage=amount if actual is None else actual)
        if tick_time is not None:event['tick_time']=tick_time
        self.events.append(event)

    def _field(self,cast,now,current):
        if not cast.empowered or not cast.field_enabled:return
        cfg=LAYOUT['field'];count=int((cfg['lifetime']+EPSILON)/FIELD_INTERVAL)
        while cast.field_tick<count:
            at=cast.started+(cast.field_tick+1)*FIELD_INTERVAL
            if at>now+EPSILON:break
            cast.field_tick+=1
            weight=max(0.,min(1.,(at-self._clock)/max(EPSILON,now-self._clock)))
            center=self._previous_position+(current-self._previous_position)*weight
            for target in self._targets():
                low,high=self.game.target_bounds(target)
                if cylinder_overlaps(center,cfg['radius'],center.z,center.z+cfg['height'],low,high):
                    self._hit(cast,target,.33,'god_field',center,at)

    def _impact(self,cast,age):
        geometry=self.geometry;anchor=cast.anchor;rotation=cast.rotation
        if cast.charged:
            while cast.core_tick<CORE_HITS:
                at=evenly_spaced_tick(0.,geometry.core_duration,CORE_HITS,cast.core_tick)
                if at>age+EPSILON:break
                cast.core_tick+=1
                for target in self._targets():
                    low,high=self.game.target_bounds(target)
                    if geometry.core_overlaps(at,anchor,rotation,low,high):
                        self._hit(cast,target,1.5 if cast.empowered else 1.,'god_center',anchor,
                                  cast.started+cast.impact_delay+at)
        if cast.empowered:
            cfg=LAYOUT['impact']
            while cast.storm_tick<STORM_HITS:
                at=evenly_spaced_tick(0.,cfg['storm_lifetime'],STORM_HITS,cast.storm_tick)
                if at>age+EPSILON:break
                cast.storm_tick+=1
                for target in self._targets():
                    low,high=self.game.target_bounds(target)
                    # The first slot can occur during growth; use the same
                    # expanding envelope as the visible wind, not its final
                    # radius before it has reached a distant target.
                    radius=cfg['storm_radius']*(.58+.42*smooth(at/cfg['storm_growth']))
                    if cylinder_overlaps(anchor,radius,anchor.z+geometry.storm_bottom,
                                         anchor.z+geometry.storm_top,low,high):
                        self._hit(cast,target,.5,'god_storm',anchor,
                                  cast.started+cast.impact_delay+at)
        duration=(LAYOUT['impact']['storm_lifetime'] if cast.empowered else
                  geometry.charged[-1]['time'] if cast.charged else geometry.uncharged[-1]['time'])
        last=min(int(max(0.,age)*FPS+EPSILON),int(duration*FPS+EPSILON))
        while cast.sample<=last:
            index=cast.sample;cast.sample+=1;t=index/FPS
            if not cast.charged:
                current=geometry.projectiles[min(index,len(geometry.projectiles)-1)]
                previous=geometry.projectiles[max(0,index-1)]
                for projectile,shape in enumerate(current):
                    if shape is None:continue
                    before=(previous[projectile] or shape).in_world(anchor,rotation)
                    after=shape.in_world(anchor,rotation)
                    ledger=cast.projectile_hits[projectile]
                    for target in self._targets():
                        key=id(target)
                        if key in ledger:continue
                        low,high=self.game.target_bounds(target)
                        if swept_box_overlaps(before,after,low,high):
                            ledger.add(key);self._hit(cast,target,6.,'god_projectile',after.center)
            if cast.empowered:self._columns(cast,t)

    def _columns(self,cast,age):
        cfg=LAYOUT['impact'];rotation=Quat();rotation.setHpr(Vec3(cast.heading,0,0))
        for wave_index,wave in enumerate(cfg['waves']):
            local=age-wave['column_start']
            if local<0 or local>=cfg['column_lifetime']:continue
            height=wave['height']*(1-(1-max(0.,min(1.,local/cfg['rise'])))**3)
            if height<.001:continue
            for direction,degrees in enumerate(cfg['angles_degrees_from_forward']):
                angle=math.radians(degrees)
                center=cast.anchor+rotation.xform(Vec3(wave['radius']*math.sin(angle),
                                                       -wave['radius']*math.cos(angle),.035))
                ledger=cast.column_hits.setdefault((wave_index,direction),set())
                for target in self._targets():
                    key=id(target)
                    if key in ledger:continue
                    low,high=self.game.target_bounds(target)
                    if cylinder_overlaps(center,wave['width'],center.z,center.z+height,low,high):
                        ledger.add(key);self._hit(cast,target,15. if wave_index==0 else 10.,'god_column',center)

    def update(self,dt):
        g=self.game;skill=g.god_skill
        now=float(getattr(g,'game_time',self._clock+max(0.,dt)))
        if skill.active and skill.cast_id not in self._known_casts:self.start_cast(skill)
        current=Vec3(g.player_x,g.player_y,g.player_z)
        for cast in self.casts:
            if cast.cast_id==skill.cast_id and cast.anchor is None:
                if skill.impact_done and skill.impact_anchor is not None:
                    cast.anchor=Vec3(skill.impact_anchor)
                    cast.rotation=Quat(skill.impact_root.getQuat(g.render))
                elif not skill.active:cast.cancelled=True
            self._field(cast,now,current)
            if cast.anchor is not None:self._impact(cast,max(0.,now-cast.started-cast.impact_delay))
        self.casts=[cast for cast in self.casts if now-cast.started < max(
            LAYOUT['field']['lifetime'] if cast.empowered and cast.field_enabled else 0.,
            cast.impact_delay+LAYOUT['impact']['storm_lifetime'])+EPSILON]
        self._clock=now;self._previous_position=current
