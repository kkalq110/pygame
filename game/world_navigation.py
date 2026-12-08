"""Proximity boundary ripples, visible exits and player-controlled navigation."""
from __future__ import annotations
import math
from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (BitMask32,Filename,Geom,GeomNode,GeomTriangles,GeomVertexData,
    GeomVertexFormat,GeomVertexWriter,LineSegs,TextNode,TransparencyAttrib,Vec3)

NORMALS={'east':(1,0),'west':(-1,0),'north':(0,1),'south':(0,-1)}
FADE_OUT_SECONDS=.4
FADE_IN_SECONDS=.4


def fade_alpha(progress):
    t=max(0.,min(1.,progress))
    return t*t*(3-2*t)


def boundary_segments(bounds,portals):
    """Solid wall intervals leave genuine gaps for active transition gates."""
    a,b,c,d=bounds;result=[]
    for side in NORMALS:
        lo,hi=(c,d) if side in ('east','west') else (a,b)
        gaps=sorted((p['pos'][1 if side in ('east','west') else 0]-p['width']/2,
                     p['pos'][1 if side in ('east','west') else 0]+p['width']/2)
                    for p in portals if p['kind']=='boundary' and p['side']==side)
        cursor=lo
        for left,right in gaps+[(hi,hi)]:
            left=max(lo,min(hi,left));right=max(lo,min(hi,right))
            if left>cursor+.01:result.append((side,cursor,left))
            cursor=max(cursor,right)
    return result


class WorldNavigation:
    def __init__(self,world):
        self.world=world;self.game=world.game;self.time=0.;self.cooldown=.8
        self.transition=None;self.defeated_bosses=set();self.visited=set();self.waypoint_progress={}
        self.indoor_returns={};self.failed_portals=set()
        self.fx=None;self.pickup=None;self.region_id=None;self.selected=0;self.last_fx=-1.;self.visibility={}
        self.font=self.game.loader.loadFont(Filename.fromOsSpecific('C:/Windows/Fonts/malgun.ttf').getFullpath())
        common=dict(parent=self.game.hud,font=self.font,fg=(.06,.06,.06,1),shadow=(1,1,1,.85),mayChange=True)
        self.objective=OnscreenText(text='',pos=(.56,.87),scale=.039,align=TextNode.ACenter,**common)
        self.arrow_anchor=self.game.hud.attachNewNode('navigation-direction-anchor')
        self.arrow_anchor.setPos(.56,0,.69)
        self.arrow=OnscreenText(text='↑',pos=(0,0),scale=.085,**dict(common,parent=self.arrow_anchor))
        self.edge_notice=OnscreenText(text='',pos=(0,-.68),scale=.04,**common)
        self.objective.hide();self.arrow_anchor.hide();self.edge_notice.hide()
        self.fade=DirectFrame(parent=self.game.aspect2d,frameSize=(-10,10,-10,10),frameColor=(0,0,0,1))
        self.fade.setTransparency(TransparencyAttrib.MAlpha)
        self.fade.setDepthTest(False);self.fade.setDepthWrite(False)
        # gui-popup (60) follows both fixed (40) and unsorted HUD text (50).
        self.fade.setBin('gui-popup',100000,100);self.fade.hide()
        self.load_region()

    def load_region(self):
        if self.fx is not None:self.fx.removeNode()
        if self.pickup is not None:self.pickup.removeNode();self.pickup=None
        self.region_id=self.world.current.get('settlement_id',self.world.current['id']);self.visited.add(self.region_id);self.selected=0
        self.portals=[dict(p) for p in self.world.current.get('portals',[])];self.cooldown=max(self.cooldown,.8)
        self.arena_barrier = None
        self.landmarks=self.world.current.get('landmarks',[])
        if self.region_id in self.indoor_returns:
            origin=self.indoor_returns[self.region_id]
            for p in self.portals:
                if p['id']=='back':
                    p['to']=origin;p['label']=self.world.definitions[origin]['title']
        self.fx=self.world.root.attachNewNode('navigation-boundary-effects')
        self.fx.setShaderOff(20);self.fx.setLightOff(20);self.fx.hide(BitMask32.bit(2))
        self.fx.setTransparency(TransparencyAttrib.MAlpha);self.fx.setDepthWrite(False)
        self.effects=self.fx.attachNewNode('animated-ripples');self.labels=[];self.last_fx=-1
        self.visibility={}
        for portal in self.portals:
            anchor=self.fx.attachNewNode('exit-label');anchor.setPos(*portal['pos'])
            text=TextNode('destination');text.setFont(self.font);text.setText(portal['label'])
            text.setAlign(TextNode.ACenter);text.setTextColor(.07,.07,.07,1);text.setShadow(.04,.04)
            text.setShadowColor(1,1,1,.9)
            label=anchor.attachNewNode(text);label.setZ(7.8 if portal['kind']=='boundary' else 3.5)
            label.setScale(.25);label.setBillboardPointEye();self.labels.append((portal,anchor))
        if self.needs_pickaxe():
            from building_geometry import to_world
            house=next(b for b in self.world.current['buildings'] if b['id']=='rescuer_home')
            self.pickup_pos=to_world(house,(-.7,1.1,.14))
            self.pickup=self.game.equipment.templates['W00'].copyTo(self.world.root)
            self.pickup.setName('first-rescuer-pickaxe');self.pickup.setPos(*self.pickup_pos)
            self.pickup.setZ(self.pickup_pos[2]+.55);self.pickup.setScale(.8)
        self.update(0.)

    def needs_pickaxe(self):
        # Original home(110): the rescuer's pickaxe lies in the first house (home_village asset).
        return (self.region_id=='home_village' and self.game.story_started and not self.game.first_pickaxe_collected
                and any(b['id']=='rescuer_home' for b in self.world.current.get('buildings',[])))

    def alive_boss(self):
        return next((m for m in getattr(self.game,'monsters',[]) if m['health']>0
                     and m.get('boss')),None)

    def is_open(self,portal):
        flow=getattr(self.game,'story_flow',None)
        if portal.get('preview_only') and getattr(self.game, 'story_started', False):return False
        if (self.region_id=='d3' and flow is not None and flow.intro.stage>=1
                and not portal.get('story_force')):return False
        if (self.region_id,portal['id']) in self.failed_portals:return False
        quests = getattr(self.game, 'npc_system', {}).get('quests')
        flags = quests.flags if quests else {}
        mq = flags.get('MQ', 0)
        if 'quest_flag' in portal and not flags.get(portal['quest_flag']):return False
        required_mq = portal.get('quest_mq')
        if required_mq is not None and mq != required_mq:
            if mq < required_mq or not flags.get(portal.get('quest_traversed_flag')):return False
        if mq < portal.get('quest_mq_min', mq) and mq != portal.get('ambush_at_mq'):return False
        if self.region_id == 'final_arena' and portal['id'] == 'forward' and getattr(self.game, 'story_started', False):
            if not flags.get('ENDING_SEEN'):return False
        if portal.get('unlock')!='boss':return True
        label=portal.get('boss_source_label',self.region_id)
        return not self._boss_blocks(label, portal.get('boss_instance'))

    def _boss_blocks(self, label, instance):
        # The original locks this specific exit only while its controlling boss
        # is alive. A cleared room respawns its boss on re-entry, so the saved
        # kill history must not keep that newly spawned boss's gate open.
        active=next((m for m in getattr(self.game,'monsters',())
                     if m.get('boss') and (m.get('health',0)>0 or m.get('monster',{}).get('fell'))
                     and m.get('provenance',{}).get('source_label',self.region_id)==label
                     and m.get('provenance',{}).get('source_instance',m.get('monster',{}).get('species'))==instance),None)
        return active is not None

    def _update_arena_lock(self):
        lock = self.world.current.get('arena_lock')
        if not lock or not getattr(self.game, 'story_started', False):
            return
        platforms = self.game.platforms
        if not self._boss_blocks(self.region_id, lock['boss_instance']):
            if self.arena_barrier is not None:
                platforms.remove(self.arena_barrier)
                self.arena_barrier = None
            return
        if self.arena_barrier is None and self.game.player_x >= lock['trigger_x']:
            _, right, near, far = self.world.current['play_bounds']
            bounds = (lock['retreat_x'], right, near, far)
            self.arena_barrier = self.world._boundary_wall(bounds, 'west', near, far)
            platforms.append(self.arena_barrier)

    def cycle_goal(self):
        count=len(self.portals)+len(self.landmarks)
        if count and not self.transition and not self.game.inventory.visible:
            self.selected=(self.selected+1)%count

    def goal(self):
        if self.needs_pickaxe():return self.pickup_pos,'은인의 곡괭이 줍기 (E)',None
        boss=self.alive_boss()
        if boss is not None:
            return tuple(boss['root'].getPos(self.game.render)),'거대 꽃 처치',None
        waypoints=self.world.current.get('waypoints',[])
        index=self.waypoint_progress.get(self.region_id,0)
        if self.selected==0 and index<len(waypoints):
            point=waypoints[index]
            if math.hypot(self.game.player_x-point['pos'][0],self.game.player_y-point['pos'][1])<4.5:
                self.waypoint_progress[self.region_id]=index+1;return self.goal()
            return point['pos'],point['label'],None
        if self.selected>=len(self.portals) and self.landmarks:
            point=self.landmarks[(self.selected-len(self.portals))%len(self.landmarks)]
            return point['pos'],point['label'],None
        if not self.portals:return None,'주변을 둘러보기',None
        portal=self.portals[self.selected%len(self.portals)]
        return portal['pos'],portal['label']+'로 이동',portal

    def request(self,portal):
        g=self.game
        if self.transition or (self.cooldown>0 and not portal.get('story_force')) or not self.is_open(portal) or g.health<=0 or g.inventory.visible:return False
        if g.god_skill.active or g.attacking or g.hurt_remaining>0 or g.charge.slash_elapsed is not None or g.charge.impact_remaining>0:return False
        if 'ambush_at_mq' in portal and g.npc_system['quests'].flags.get('MQ') == portal['ambush_at_mq']:
            from monsters import start_cult_ambush
            from npcs import on_story_event
            return start_cult_ambush(g, on_complete=lambda: on_story_event(g, 'cult_ambush_finished'))
        opened_flag = portal.get('quest_traversed_flag')
        if opened_flag and portal.get('cinematic') and g.npc_system['quests'].flags.get(opened_flag):
            portal = dict(portal, cinematic=None)
        flow=getattr(g,'story_flow',None)   # root's world map (StoryFlow.route_portal); bypass_map avoids recursion
        if flow is not None and not portal.get('bypass_map') and flow.route_portal(portal):return True
        self.transition=dict(portal=portal,from_region=self.region_id,elapsed=0.,loaded=False,
                             black_frame=False,
                             charging=g.charge.active,heading=g.facing_heading)
        self.fade.show();self.fade.setColorScale(1,1,1,0)
        return True

    def try_interact(self):
        g=self.game
        if self.needs_pickaxe() and math.dist((g.player_x,g.player_y,g.player_z),self.pickup_pos)<2.2:
            if g.equipment.equip_weapon('W00'):
                g.first_pickaxe_collected=True
                from npcs import on_item_acquired
                on_item_acquired(g,'W00')
                if self.pickup is not None:self.pickup.hide()
                g.show_notice('은인의 곡괭이를 주웠습니다.')
            return True
        doors=[p for p in self.portals if p['kind']=='door' and self.is_open(p) and
               math.hypot(g.player_x-p['pos'][0],g.player_y-p['pos'][1])<2.7 and abs(g.player_z-p['pos'][2])<2.0]
        if doors:
            nearest=min(doors,key=lambda p:math.hypot(g.player_x-p['pos'][0],g.player_y-p['pos'][1]))
            self.request(nearest)
            return True  # a nearby interaction consumes E even during cooldown
        return False

    def advance_transition(self,dt):
        state=self.transition
        if state is None:return
        state['elapsed']+=dt
        if not state['loaded'] and state['elapsed']+1e-9>=FADE_OUT_SECONDS:
            if not state['black_frame']:
                self.fade.setColorScale(1,1,1,1);state['black_frame']=True
                return  # present a completely opaque frame before synchronous IO
            g=self.game;target=state['portal']['to']
            action=state['portal'].get('action')
            if action is not None:
                try:action()
                except Exception as error:
                    import traceback
                    traceback.print_exc()
                    self.last_error=repr(error);self.cancel_transition()
                    g.show_notice('장면을 불러오지 못했습니다. '+str(error))
                    return
                state['loaded']=True;state['elapsed']=FADE_OUT_SECONDS
                self.fade.setColorScale(1,1,1,1)
                return
            if state['portal']['kind']=='door' and self.world.definitions.get(target,{}).get('biome')=='interior':
                self.indoor_returns[target]=state['from_region']
            try:self.world.load(target)
            except Exception as error:
                self.last_error=repr(error)
                if self.world.current['id']!=state['from_region']:
                    self.world.load(state['from_region'])
                self.failed_portals.add((state['from_region'],state['portal']['id']))
                nx,ny=NORMALS.get(state['portal']['side'],(0,1))
                g.player_x=state['portal']['pos'][0]-nx*6;g.player_y=state['portal']['pos'][1]-ny*6
                g.player_z=self.world.ground_height(g.player_x,g.player_y)+.03
                g.player_root.setPos(g.player_x,g.player_y,g.player_z)
                g.velocity_x=g.velocity_y=g.velocity_z=0.
                self.world.set_portal_open(state['portal']['id'],False);self.cancel_transition()
                g.show_notice('지역을 불러오지 못했습니다. 다른 출구를 선택하세요.')
                return
            opened_flag = state['portal'].get('quest_traversed_flag')
            if opened_flag:
                g.npc_system['quests'].set_flag(opened_flag, 1)
            incoming=next((p for p in self.portals if p['to']==state['from_region']),None)
            arrive=state['portal'].get('arrive')   # original AS2 spawn, converted (home island)
            if arrive:
                x,y=arrive;g.player_x,g.player_y=x,y;g.player_z=self.world.ground_height(x,y)+.03
                g.player_root.setPos(g.player_x,g.player_y,g.player_z)
            elif incoming:
                nx,ny=NORMALS.get(incoming['side'],(0,1))
                x=incoming['pos'][0]-nx*6;y=incoming['pos'][1]-ny*6
                g.player_x,g.player_y=x,y;g.player_z=self.world.ground_height(x,y)+.03
                g.player_root.setPos(g.player_x,g.player_y,g.player_z)
            g.invulnerable_remaining=max(g.invulnerable_remaining,1.5)
            g.facing_heading=state['heading'];g.player_root.setH(g.facing_heading)
            if state['charging']:
                g.charge.collision_origin=Vec3(g.player_x,g.player_y,g.player_z)
            g.camera_base_position=None
            g._update_camera(1.)  # place the new camera while still fully black
            state['loaded']=True;state['elapsed']=FADE_OUT_SECONDS
        alpha=(fade_alpha(state['elapsed']/FADE_OUT_SECONDS) if not state['loaded'] else
               1-fade_alpha((state['elapsed']-FADE_OUT_SECONDS)/FADE_IN_SECONDS))
        self.fade.setColorScale(1,1,1,alpha)
        if state['loaded'] and state['elapsed']+1e-9>=FADE_OUT_SECONDS+FADE_IN_SECONDS:
            self.fade.hide();self.transition=None;self.cooldown=1.

    def cancel_transition(self):
        self.transition=None;self.fade.hide();self.cooldown=1.

    def _ripple(self,*args,**kwargs):
        # BoundaryRefraction bends the actual scenery behind the boundary.
        # No wire, arch or independent mesh is drawn over the landscape.
        return

    def _draw_effects(self):
        self.effects.removeNode();self.effects=self.fx.attachNewNode('animated-ripples')
        g=self.game;bounds=self.world.current.get('play_bounds');self.visibility={}
        near_message=''
        if bounds:
            indoor=self.world.current['biome'] in ('interior','castle','ufo')
            a,b,c,d=bounds
            positions={'east':(b,g.player_y,b-g.player_x),'west':(a,g.player_y,g.player_x-a),
                       'north':(g.player_x,d,d-g.player_y),'south':(g.player_x,c,g.player_y-c)}
            for side,(x,y,distance) in positions.items():
                if indoor and side!='south':continue  # physical room walls are already visible
                strength=max(0.,min(1.,((4-distance)/3) if indoor else (10-distance)/8))
                self.visibility[side]=strength
                at_gate=any(p['kind']=='boundary' and p['side']==side and
                            abs((p['pos'][1]-y) if side in ('east','west') else (p['pos'][0]-x))<p['width']/2+1 for p in self.portals)
                if strength>0 and not at_gate:
                    self._ripple(side,x,y,17,strength)
                    if distance<6:near_message='지역 경계가 가까워집니다'
        for portal,anchor in self.labels:
            distance=math.hypot(g.player_x-portal['pos'][0],g.player_y-portal['pos'][1])
            if distance>45:anchor.hide();continue
            anchor.hide()  # destinations are marked by physical road signs
            if distance<22:
                self._ripple(portal['side'],portal['pos'][0],portal['pos'][1],portal['width'],
                             min(1.,(24-distance)/14),True,3. if portal['kind']=='door' else 7.)
            if distance<6:
                if (self.region_id,portal['id']) in self.failed_portals:near_message='사용할 수 없는 출구입니다. Tab으로 다른 목적지를 선택하세요.'
                elif portal['kind']=='door':near_message='E: '+portal['label']+('로 나가기' if self.world.current['biome']=='interior' else ' 들어가기')
                else:near_message=portal['label']+'로 이어지는 출구' if self.is_open(portal) else '거대 꽃을 처치하면 출구가 열립니다'
        pos,_,_=self.goal()
        pos=None  # physical roads and signposts guide travel, not floating rings
        if pos and math.hypot(g.player_x-pos[0],g.player_y-pos[1])<75:
            marker=LineSegs('destination-ground-marker');marker.setThickness(2.8)
            marker.setColor(.95,.95,.95,.65+.2*math.sin(self.time*2))
            for radius in (1.8,2.1):
                for i in range(49):
                    angle=i*math.tau/48;x=pos[0]+radius*math.cos(angle);y=pos[1]+radius*math.sin(angle)
                    p=(x,y,self.world.ground_height(x,y)+.12)
                    if i==0:marker.moveTo(*p)
                    else:marker.drawTo(*p)
            for i in range(3):
                z=self.world.ground_height(pos[0],pos[1])+1.1+i*.7+.12*math.sin(self.time*2)
                marker.moveTo(pos[0]-.35,pos[1],z+.25);marker.drawTo(pos[0],pos[1],z)
                marker.drawTo(pos[0]+.35,pos[1],z+.25)
            self.effects.attachNewNode(marker.create())
        self.edge_notice.setText('')

    def update(self,dt):
        self.time+=dt;self.cooldown=max(0,self.cooldown-dt)
        g=self.game
        self._update_arena_lock()
        for portal in self.portals:
            self.world.set_portal_open(portal['id'],self.is_open(portal))
        pos,label,portal=self.goal()
        if pos:
            dx,dy=pos[0]-g.player_x,pos[1]-g.player_y;distance=math.hypot(dx,dy)
            yaw=math.radians(g.camera_yaw);right=dx*math.cos(yaw)+dy*math.sin(yaw);forward=-dx*math.sin(yaw)+dy*math.cos(yaw)
            self.arrow.setR(math.degrees(math.atan2(right,forward)))
            self.objective.setText('')
            self.arrow.hide()
        else:self.objective.setText('');self.arrow.hide()
        if self.time-self.last_fx>=1/24:
            self.last_fx=self.time;self._draw_effects()
        for portal in self.portals:
            if portal['kind']!='boundary' or not self.is_open(portal):continue
            nx,ny=NORMALS[portal['side']];dx=g.player_x-portal['pos'][0];dy=g.player_y-portal['pos'][1]
            outward=dx*nx+dy*ny;tangent=abs(-dx*ny+dy*nx)
            if outward>=-.95 and tangent<portal['width']/2-.15:
                if self.request(portal):break
                # An uncancellable attack/cooldown must not let the player
                # escape through the gate and miss its transition afterwards.
                if outward>-.4:
                    g.player_x-=nx*(outward+.4);g.player_y-=ny*(outward+.4)
                    normal_speed=max(0.,g.velocity_x*nx+g.velocity_y*ny)
                    g.velocity_x-=nx*normal_speed;g.velocity_y-=ny*normal_speed
                    g.player_root.setPos(g.player_x,g.player_y,g.player_z)

    def destroy(self):
        if self.fx is not None:self.fx.removeNode()
        self.objective.destroy();self.arrow.destroy();self.arrow_anchor.removeNode();self.edge_notice.destroy();self.fade.destroy()
