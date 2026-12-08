"""Video-referenced 3-D map previews, kept separate from the original training map.

The source footage and registration metadata are evidence. These metre-scale
layouts are editable adaptations; F7 browses assets, not original-game portals.
Only one region is resident at a time. No existing character or skill is replaced.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from random import random
from time import perf_counter

import gltf
from panda3d.core import AmbientLight, Fog, LColor, Material, MaterialAttrib, NodePath, Shader, Vec3, Vec4
from terrain_heightfield import HeightField

from game_world import Platform, surface_height

ASSETS = Path(__file__).resolve().parent / 'assets/world_maps'
SKY_HDR, HAZE_HDR, HAZE_DENSITY, SKY_DARK = 5.0, 1.9, .006, .12   # shared with opening_sequence


def region_definitions():
    data = json.loads((ASSETS / 'regions.json').read_text(encoding='utf-8'))
    return {r['id']: r for r in data['regions']}


class ReferenceWorld:
    def __init__(self, game, region_id):
        self.game = game
        self.definitions = region_definitions()
        self.order = [key for key, value in self.definitions.items()
                      if not value.get('hidden_from_selector')]
        self.root = None
        self.current = None
        self.navigation = None
        self.portal_barriers = {}
        self.buildings = None
        self.original_camera_fov=game.camLens.getFov()
        self.original_camera_pitch=game.camera_pitch
        self.load(region_id, initial=True)

    def load(self, region_id, *, initial=False):
        """Load first, then replace the current map, so an invalid asset is harmless."""
        region = self.definitions[region_id]
        # Older save slots and tools still name the broad prototype maps.
        # Resolve them to the first original room while keeping the old records
        # available for migration and explicit compatibility tests.
        if region.get('legacy_alias'):
            alias=region['legacy_alias']
            if region_id=='canopy_gorge' and self.navigation is not None:
                cleared=self.navigation.defeated_bosses
                if 'canopy_gorge' in cleared or 'gs4:bossfl2' in cleared:
                    alias='gs4'
            region_id = alias
            region = self.definitions[region_id]
        # Canonical split rooms store asset_region=None because each has a
        # same-named GLB. dict.get(key, default) returns an explicit None, so
        # use `or` to fall back to the canonical region ID.
        path = ASSETS / (region.get('asset_region') or region_id) / 'world.glb'
        if not path.is_file():
            raise FileNotFoundError(f'지형 에셋을 먼저 생성해야 합니다: {path}')
        started = perf_counter()
        model = NodePath(gltf.load_model(str(path)))
        new_root = NodePath('reference-world-' + region_id)
        model.reparentTo(new_root)
        breakable_meshes = {}
        for entry in region.get('breakables', ()):
            mesh = model.find('**/' + entry['model_node'])
            if mesh.isEmpty():
                raise ValueError(f"{path} is missing {entry['model_node']}")
            mesh.wrtReparentTo(new_root)
            breakable_meshes[entry['id']] = mesh
        from panda3d.core import BitMask32
        for colored in model.findAllMatches('**/*Rainbow*'):
            colored.setShaderOff(20);colored.setLightOff(20);colored.hide(BitMask32.bit(2))
        for nodepath in model.findAllMatches('**/+GeomNode'):
            node=nodepath.node()
            for index in range(node.getNumGeoms()):
                state=node.getGeomState(index);attr=state.getAttrib(MaterialAttrib)
                if attr is not None:
                    source=attr.getMaterial();strength={'laser':8.,'light':.5}.get(source.getName())
                    if strength is not None:
                        mat=Material(source);emission=mat.getEmission()
                        mat.setEmission(Vec4(emission.x*strength,emission.y*strength,emission.z*strength,0))
                        node.setGeomState(index,state.addAttrib(MaterialAttrib.make(mat)))
        self.geometry_nodes_before = len(model.findAllMatches('**/+GeomNode'))
        # Static scenery can share draw batches. Actors, collision proxies and
        # the editable Blender hierarchy remain separate and unchanged.
        model.flattenStrong()
        self.geometry_nodes_after = len(model.findAllMatches('**/+GeomNode'))
        self.model = model
        game = self.game
        if not initial:
            if self.buildings is not None:self.buildings.detach()
            if hasattr(game,'npc_system'):
                from npcs import clear_npcs
                clear_npcs(game)
            from monsters import remove_all_monsters
            remove_all_monsters(game)
            for node, _ in game.damage_numbers:
                node.removeNode()
            game.damage_numbers.clear()
            game.tools.detach()
            # Moving from a dark room must also clear its per-character light.
            game.player_root.clearLight(game.cave_ambient_np)
            game.player_root.clearLight(game.sun_light_np)
            game.player_root.clearLight(game.ambient_np)
        if self.root is not None:
            self.root.removeNode()
        self.root, self.current = new_root, region
        new_root.reparentTo(game.render)
        game.region_id = region_id
        game.platforms = [Platform(p['x'], p['y'], p['width'], p['depth'], p['top'],
                                   p['thickness'], p.get('climbable', p['thickness'] >= 3.),
                                   tuple(tuple(v) for v in p.get('profile', ())),
                                   HeightField.from_record(p) if p.get('heightfield') else None,
                                   p.get('camera_blocking',True))
                          for p in region['platforms'] if p.get('collision') is not False]
        self.terrain_platforms = list(game.platforms)
        from building_state import BuildingState
        self.buildings=BuildingState(self)
        self.buildings.install_collision()
        self.install_breakables(breakable_meshes)
        self.portal_barriers = {}
        if region.get('play_bounds'):
            from world_navigation import boundary_segments
            bounds=region['play_bounds']
            for side,start,end in boundary_segments(bounds,region.get('portals',[])):
                game.platforms.append(self._boundary_wall(bounds,side,start,end))
            for portal in region.get('portals',[]):
                if portal['kind']=='boundary':
                    tangent=portal['pos'][1 if portal['side'] in ('east','west') else 0]
                    barrier=self._boundary_wall(bounds,portal['side'],tangent-portal['width']/2,tangent+portal['width']/2)
                    self.portal_barriers[portal['id']]=barrier
                    game.platforms.append(barrier)
        # Axis-aligned architecture proxies are independent of the visible mesh.
        for prop in region['props']:
            if prop['type'] == 'house':
                x, y, z = prop['pos']; scale = prop.get('scale', 1.)
                h = 6.6 if prop.get('sign') in ('INN', 'HALL', 'BLACKSMITH','GYM') else 4.3
                game.platforms.append(Platform(x, y, 7.3*scale, 6.2*scale,
                                                z + h*scale, h*scale, True))
            elif prop['type'] in ('room','intro_room','tavern_room','shop_room','gym_room'):
                x, y, z = prop['pos']
                game.platforms.extend([Platform(x, y+8, 35, .5, z+9, 9, True),
                                       Platform(x-17, y, .5, 16, z+9, 9, True),
                                       Platform(x+17, y, .5, 16, z+9, 9, True)])
                if prop['type']=='intro_room':game.platforms.append(Platform(x+10,y+3,5,3,z+1.,1.,False))
                if prop['type']=='tavern_room':
                    game.platforms.extend(Platform(x+dx,y+2,3.6,3.6,z+1.3,1.3,False) for dx in (-9,0,9))
                if prop['type'] in ('shop_room','gym_room'):game.platforms.append(Platform(x+10,y+4,8,2.6,z+1.7,1.7,False))
            elif prop['type']=='laser_room':
                x,y,z=prop['pos']
                game.platforms.extend([Platform(x,y+8.3,62,.5,z+12,12,True),Platform(x-30,y,.5,16,z+12,12,True),Platform(x+30,y,.5,16,z+12,12,True)])
                game.platforms.extend(Platform(x+dx,y,.24,.24,z+10,10,False) for dx in (-18,-5,14))
            elif prop['type'] in ('castle_hall','shaft_wall'):
                x,y,z=prop['pos'];scale=prop.get('scale',1.)
                width,height=(78,30) if prop['type']=='castle_hall' else (25,24)
                game.platforms.append(Platform(x,y+scale,width*scale,1.3*scale,z+height*scale,height*scale,True))
                if prop['type']=='shaft_wall':
                    for side in (-1,1):game.platforms.append(Platform(x+side*13*scale,y-3*scale,scale,18*scale,z+24*scale,24*scale,True))
            elif prop['type'] in ('tree','columns'):
                x,y,z=prop['pos'];scale=prop.get('scale',1.)
                width,height=(1.0,7.) if prop['type']=='tree' else (1.4,10.3)
                game.platforms.append(Platform(x,y,width*scale,width*scale,z+height*scale,height*scale,False))
            elif prop['type']=='boulder' and prop.get('collision'):
                x,y,z=prop['pos'];width,depth,height=prop['size']
                game.platforms.append(Platform(x,y,width*.78,depth*.78,z+height*.82,height*.9,True))
            elif prop['type']=='cave_roof':
                x,y,z=prop['pos'];game.platforms.append(Platform(x,y,220,180,z+23.5,6.,False))
            elif prop['type']=='stalactites':
                x,y,z=prop['pos'];scale=prop.get('scale',1.)
                game.platforms.append(Platform(x,y+3*scale,76*scale,15*scale,z+2.1*scale,2.2*scale,False))
        game.climb_walls = [p for p in game.platforms if p.climbable]
        game.camera_obstacles = []
        game.cave_root = new_root.attachNewNode('cave-local-light')
        ambient = AmbientLight('cave-ambient')
        ambient.setColor(LColor(.055, .065, .085, 1))
        game.cave_ambient_np = game.cave_root.attachNewNode(ambient)
        dark = region['biome'] in ('cave', 'dark', 'underwater')
        game.cave_bounds = (-10000, 10000, -10000, 10000) if dark else (0, 0, 0, 0)
        game.in_cave = False
        game.chests = []
        self.buildings.install_storage_chest()
        self.install_treasure_chests()
        night = region['biome'] == 'night_forest'
        background = (.045, .055, .075, 1) if dark or night else (.43, .53, .62, 1)
        game.setBackgroundColor(*background)
        ambient_color=(.12,.15,.21,1) if dark else (.26,.29,.35,1) if night else (.3,.34,.4,1)
        sun_color=(.8,.9,1.15,1) if dark else (1.4,1.6,1.9,1) if night else (3.2,2.9,2.25,1)
        game.ambient_np.node().setColor(LColor(*ambient_color))
        game.sun_light_np.node().setColor(LColor(*sun_color))
        film=180 if region.get('landscape_3d') else 42
        game.sun_light_np.node().getLens().setFilmSize(film,film)
        game.sun_light_np.node().getLens().setNearFar(1,320 if region.get('landscape_3d') else 105)
        game.camera_pitch=12. if region.get('landscape_3d') else self.original_camera_pitch
        game.camLens.setFov(60. if region.get('landscape_3d') else self.original_camera_fov)
        game.sun_visual.hide()
        game.player_x, game.player_y, game.player_z = region['spawn']
        game.velocity_x = game.velocity_y = game.velocity_z = 0.
        game.grounded = False
        game.jumps_since_ground = 0
        game.camera_base_position = None
        self.load_seconds = perf_counter()-started
        if initial:
            game.camera_distance = 12.
        if not initial:
            self.configure_materials()
            game.player_root.setPos(game.player_x, game.player_y, game.player_z)
            self.populate()
            self.populate_npcs()
            if self.navigation is not None:self.navigation.load_region()
            game.show_notice('')
            self.update_hud()

    @staticmethod
    def _boundary_wall(bounds,side,start,end):
        a,b,c,d=bounds
        if side in ('east','west'):
            return Platform(b+.5 if side=='east' else a-.5,(start+end)/2,1,end-start,
                            100.,140.,False,(),None,False)
        return Platform((start+end)/2,d+.5 if side=='north' else c-.5,end-start,1,
                        100.,140.,False,(),None,False)

    def install_treasure_chests(self):
        from game_assets import PACK

        game = self.game
        quests = getattr(game, 'npc_system', {}).get('quests')
        for entry in self.current.get('treasure_chests', ()):
            model = NodePath(gltf.load_model(str(PACK / 'items/storage_chest.glb')))
            model.reparentTo(self.root)
            model.setName(entry['item'])
            model.setPos(*entry['pos'])
            lid = model.find('**/StorageChestLid')
            opened = bool(quests and quests.flags.get(entry['flag']))
            if opened:
                lid.setP(-76.)
            game.chests.append(dict(root=model, visible=True, opened=opened, secret=False,
                                    item=entry['item'], lid=lid))

    def install_breakables(self, meshes):
        quests = getattr(self.game, 'npc_system', {}).get('quests')
        self.breakables = []
        for entry in self.current.get('breakables', ()):
            mesh = meshes[entry['id']]
            if quests and quests.flags.get(entry['flag']):
                mesh.hide()
                continue
            x, y, z = entry['pos']
            width, depth, height = entry['size']
            collider = Platform(x, y, width, depth, z + height, height, False)
            self.game.platforms.append(collider)
            target = self.root.attachNewNode(entry['id'])
            target.setPos(x, y, z)
            self.breakables.append(dict(breakable=entry, mesh=mesh, root=target, collider=collider,
                                        health=entry['hp'], max_health=entry['hp'], bounds_size=tuple(entry['size']),
                                        hostile=False, cooldown=0.))

    def damage_breakable(self, target, amount):
        entry = target['breakable']
        quests = self.game.npc_system['quests']
        if quests.flags.get('MQ', 0) < entry.get('quest_mq_min', 0):
            return 0.
        damage = min(max(0., float(amount)), target['health'])
        if damage <= 0.:
            return 0.
        target['health'] -= damage
        if target['health'] == 0.:
            from npcs import on_story_event
            target['mesh'].hide()
            collider = target['collider']
            self.game.platforms[:] = [p for p in self.game.platforms if p is not collider]
            on_story_event(self.game, entry['story_event'])
        return damage

    def set_portal_open(self,ident,is_open):
        barrier=self.portal_barriers.get(ident)
        if barrier is None:return
        present=any(p is barrier for p in self.game.platforms)
        if is_open and present:self.game.platforms.remove(barrier)
        elif not is_open and not present:self.game.platforms.append(barrier)

    def ground_height(self,x,y):
        tops=[surface_height(p,x,y) for p in self.terrain_platforms
              if abs(x-p.x)<=p.width/2+.01 and abs(y-p.y)<=p.depth/2+.01]
        return max(tops) if tops else self.current['spawn'][2]

    def enable_navigation(self):
        from world_navigation import WorldNavigation
        self.navigation=WorldNavigation(self)

    def on_target_defeated(self,target):
        flow=getattr(self.game,'story_flow',None)
        if flow is not None:flow.intro.on_defeated(target)
        if self.current['id'] == 'cult_chamber' and target.get('monster', {}).get('species') == 'cult_boss':
            # MQ advances before this hook. Reveal the conversation without
            # requiring a room reload through the still-locked exit.
            from npcs import populate_npcs
            if not any(npc['id'] == 'cult_leader' for npc in self.game.npcs):
                populate_npcs(self.game, self.current.get('npc_spawns', ()))
        if (self.navigation is not None and target.get('boss')
                and not target['monster'].get('fell')):
            provenance=target.get('provenance',{})
            label=provenance.get('source_label',self.current['id'])
            instance=provenance.get('source_instance',target['monster'].get('species','boss'))
            self.navigation.defeated_bosses.add(f'{label}:{instance}')
            if label == 'final_arena' and instance == 'aureole_keeper':
                self.game.npc_system['quests'].set_flag('FINAL_BOSS_DEFEATED',1)
                self.game.ending_anchor = tuple(target['root'].getPos(self.game.render))

    def configure_materials(self):
        """Use terrain normal maps without changing the character/menu pipeline."""
        if not hasattr(self,'terrain_shader'):
            from world_shading import make_terrain_shader
            self.terrain_shader=make_terrain_shader(self.game.pbr_pipeline,'tent9',.25)
        # Priority zero lets the light camera's priority-one depth shader win
        # during the shadow pass, while overriding the inherited scene shader.
        self.root.setShader(self.terrain_shader, 0)
        dark=self.current['biome'] in ('cave','dark','underwater')
        # simplepbr tonemaps the clear colour: HDR 5.0 shows as near-white (~.97), like the
        # original's white sky. The haze stays lower so near terrain is not washed out.
        sky=SKY_DARK if dark else SKY_HDR;haze=SKY_DARK if dark else HAZE_HDR
        fog=Fog('grayscale-distance-haze');fog.setColor(haze,haze,haze)
        fog.setExpDensity(HAZE_DENSITY if self.current.get('landscape_3d') else .0)
        self.root.setFog(fog)
        self.game.setBackgroundColor(sky,sky,sky,1)
        sunlight=.7 if dark else 2.4;ambient=.12 if dark else .30
        self.game.sun_light_np.node().setColor(LColor(sunlight,sunlight,sunlight,1))
        self.game.ambient_np.node().setColor(LColor(ambient,ambient,ambient,1))

    def follow_ground(self, previous):
        """Follow a continuous ramp, or a small step, without snapping over gaps."""
        game = self.game
        if not game.grounded or game.velocity_z > 0:
            return
        supports = [p for p in game.platforms if abs(previous.x-p.x) <= p.width/2+.30
                    and abs(previous.y-p.y) <= p.depth/2+.30
                    and abs(previous.z-surface_height(p,previous.x,previous.y)) <= .04]
        next_tops = [surface_height(p,game.player_x,game.player_y) for p in supports
                     if abs(game.player_x-p.x) <= p.width/2+.30 and abs(game.player_y-p.y) <= p.depth/2+.30]
        steps = [surface_height(p,game.player_x,game.player_y) for p in game.platforms
                 if abs(game.player_x-p.x) <= p.width/2+.30 and abs(game.player_y-p.y) <= p.depth/2+.30
                 and 0 < surface_height(p,game.player_x,game.player_y)-previous.z <= .32]
        if steps:
            game.player_z = max(steps)
        elif next_tops:
            top = min(next_tops, key=lambda z: abs(z-previous.z))
            if abs(top-previous.z) <= .65:
                game.player_z = top

    def constrain_terrain_motion(self,previous):
        """Use the rendered heightfield as floor and reject steep side entry."""
        game=self.game
        for p in self.terrain_platforms:
            if p.heightfield is None:continue
            end=(game.player_x,game.player_y,game.player_z)
            point,normal=p.heightfield.constrain_motion(previous,end,game.grounded)
            if normal is None:continue
            game.player_x,game.player_y=point
            # Slide along the face once rather than sticking to a diagonal wall.
            dx,dy=end[0]-point[0],end[1]-point[1]
            inward=min(0.,dx*normal[0]+dy*normal[1])
            tangent=(dx-inward*normal[0],dy-inward*normal[1])
            if math.hypot(*tangent)>1e-6:
                slid,_=p.heightfield.constrain_motion((point[0],point[1],previous.z),
                    (point[0]+tangent[0],point[1]+tangent[1],end[2]),game.grounded)
                game.player_x,game.player_y=slid
            inward=min(0.,game.velocity_x*normal[0]+game.velocity_y*normal[1])
            game.velocity_x-=inward*normal[0];game.velocity_y-=inward*normal[1]

    def populate(self):
        from monsters import create_monster, restore_cult_boss_corpse, set_world
        game = self.game
        if hasattr(game,'enemy_health_bar'):game.enemy_health_bar.clear()
        game.dummies = [npc for npc in getattr(game, 'npcs', ()) if npc.get('npc_combat')]
        game.dummies.extend(getattr(self, 'breakables', ()))
        game.monsters = []
        set_world(game, self)
        quests=getattr(game,'npc_system',{}).get('quests')
        flags = quests.flags if quests else {}
        mq = flags.get('MQ', 0)
        for i, spawn in enumerate(self.current['enemies']):
            if spawn['species'] == 'aureole_keeper' and flags.get('FINAL_BOSS_DEFEATED'):
                continue
            if mq > spawn.get('quest_mq_max', mq) or flags.get(spawn.get('unless_flag')):
                continue
            chance = spawn.get('spawn_probability')
            if chance is not None and random() >= chance:
                continue
            record = create_monster(game, spawn['species'], spawn['pos'], seed=20261125+i,
                                    escorts=spawn.get('escorts'),
                                    source_label=spawn.get('source_label'),source_instance=spawn.get('source_instance'))
            if 'gold_reward' in spawn:record['gold_reward'] = spawn['gold_reward']
            if spawn['species'] == 'cult_boss' and mq >= 10:
                restore_cult_boss_corpse(record, ambush_spent=mq >= 12)
        # Main-timeline d3/125 contains zombie/2334. It belongs to the first
        # visit only, rather than the generic preview-layout monster list.
        if self.current['id']=='d3' and (quests is None or quests.flags.get('INTRO_STAGE',0)==0):
            x,y=17.04,0.
            create_monster(game,'intro_zombie',(x,y,self.ground_height(x,y)),
                           seed=12512,escorts=False,source_label='d3',source_instance='zombie')

    def populate_npcs(self):
        if not hasattr(self.game,'npc_system'):return
        from npcs import populate_npcs,on_region_enter
        from npc_placements import placements_for
        populate_npcs(self.game, [*placements_for(self.current), *self.current.get('npc_spawns', ())])
        on_region_enter(self.game,self.current.get('settlement_id',self.current['id']))
        state=self.game.npc_system['quests']
        for flag,value in self.current.get('quest_entry_flags',{}).items():
            if flag == 'MQ' and getattr(self.game, 'story_started', False) and self.current.get('settlement_id') == 'village':
                # Only the east-exit flashback grants this stage in story mode.
                continue
            state.set_flag(flag,max(value,state.flags.get(flag,0)))

    def update_hud(self):
        game = self.game
        if hasattr(game, 'region_overlay'):
            room=self.buildings.inside if self.buildings is not None else None
            name=next((p['label'] for p in self.current.get('landmarks',[]) if room is not None and p['id']==room['id']),None)
            game.region_overlay.setText('');game.region_overlay.hide()

    def status_label(self):
        if self.current.get('landscape_3d'):return '흑백 3D 지형 · 배치 검토'
        if self.current.get('source_geometry',{}).get('source_kind')=='original_swf_collision':
            return '원본 윤곽 · 3D 깊이 설계'
        return '윤곽 참고' if self.current.get('source_geometry') else '배치 초안 · 형상 미검증'

    def cycle(self, step=1):
        game = self.game
        if game.inventory.visible:
            return
        if game.attacking or game.charge.owns_animation or game.god_skill.active:
            game.show_notice('동작이 끝난 뒤 맵을 바꿀 수 있습니다.')
            return
        index = (self.order.index(self.current['id']) + step) % len(self.order)
        self.load(self.order[index])

    def update(self, dt):
        game = self.game
        self.buildings.update()
        self.update_hud()
        from npcs import update_npcs
        update_npcs(game,dt)
        from monsters import update_monsters
        update_monsters(game, dt)
        for target in game.monsters:
            if (target['monster']['species'] in ('big_flower','intro_zombie','seokcheonhong') and target['monster'].get('fell')
                    and self.navigation is not None and self.current['id'] not in self.navigation.defeated_bosses):
                target['health']=target['max_health'];target['velocity']=Vec3(0)
                target['root'].setPos(target['home_position']);target['root'].show()
        # Keep a useful shadow map around the player rather than the old origin.
        game.sun_light_np.setPos(game.player_x+20, game.player_y+30, game.player_z+40)
        game.sun_light_np.lookAt(game.player_x, game.player_y, game.player_z)
        fall_limit = min(p.bottom for p in game.platforms)-15
        for target in game.monsters:
            if target['root'].getZ(game.render) < fall_limit and target['health'] > 0:
                target['health'] = 0.
                target['monster']['fell']=True
                target['hostile'] = False
                target['root'].hide()
        if self.navigation is not None:self.navigation.update(dt)

    # Monster-world contract. A missing floor is not an invisible plane at Z=0.
    def player_position(self, game):
        return game.player_x, game.player_y, game.player_z

    def floor_below(self, game, x, y, z):
        tops = [surface_height(p,x,y) for p in game.platforms if abs(x-p.x) <= p.width/2 and
                abs(y-p.y) <= p.depth/2 and surface_height(p,x,y) <= z+.35]
        return max(tops) if tops else min(p.bottom for p in game.platforms)-20.

    def in_attack_range(self, game, record, spec, player):
        pos = record['root'].getPos(game.render)
        return math.hypot(player[0]-pos.x, player[1]-pos.y) <= spec['attack_range'] and (
            spec.locomotion == 'fly' or abs(player[2]-pos.z) <= max(1.2, record['bounds_size'][2]))

    def constrain(self, game, record, previous, proposed):
        if record['monster']['spec'].locomotion == 'turret':
            # A fixed turret's combat bounds are not a body for scenery to
            # push away from its authored position.
            return proposed
        from horizontal_collision import slide_move
        width, depth, height = record['bounds_size']
        boxes = [(p.x-p.width/2-width/2, p.y-p.depth/2-depth/2,
                  p.x+p.width/2+width/2, p.y+p.depth/2+depth/2)
                 for p in game.platforms if not p.heightfield and previous.z < surface_height(p,proposed.x,proposed.y)-.035 and previous.z+height > p.bottom+.01]
        xy, _ = slide_move((previous.x, previous.y), (proposed.x-previous.x, proposed.y-previous.y), boxes)
        proposed.x, proposed.y = xy
        bounds=self.current.get('play_bounds')
        if bounds:
            a,b,c,d=bounds
            proposed.x=max(a+width/2,min(b-width/2,proposed.x))
            proposed.y=max(c+depth/2,min(d-depth/2,proposed.y))
        if record.get('grounded') and record['monster']['spec'].locomotion != 'fly':
            floor=self.floor_below(game,proposed.x,proposed.y,previous.z)
            if abs(floor-previous.z)<=.35:
                proposed.z=floor
        return proposed

    def clip_camera(self, start, end):
        """Intersect actual ramp prisms, not a box extending above their low end.

        Each profile segment is a convex prism. Half-space clipping keeps the
        exact slope and catches thin walls without frame-dependent ray steps.
        """
        fraction=1.;padding=.18;delta=end-start
        for p in self.game.platforms:
            if not p.camera_blocking:continue
            if p.heightfield:
                entry=p.heightfield.camera_entry(tuple(start),tuple(end),padding)
                if entry is not None:fraction=min(fraction,max(0.,entry-.01))
                continue
            profile=p.profile or ((p.x-p.width/2,p.top),(p.x+p.width/2,p.top))
            for (x0,z0),(x1,z1) in zip(profile,profile[1:]):
                slope=(z1-z0)/max(x1-x0,1e-8);intercept=z0-slope*x0
                planes=[((1,0,0),x1+padding),((-1,0,0),-x0+padding),
                        ((0,1,0),p.y+p.depth/2+padding),((0,-1,0),-p.y+p.depth/2+padding),
                        ((0,0,-1),-p.bottom+padding),
                        ((-slope,0,1),intercept+padding*math.sqrt(1+slope*slope))]
                near,far=0.,1.
                for normal,bound in planes:
                    origin=sum(normal[i]*start[i] for i in range(3))-bound
                    direction=sum(normal[i]*delta[i] for i in range(3))
                    if abs(direction)<1e-9:
                        if origin>0:near=2.;break
                    elif direction>0:far=min(far,-origin/direction)
                    else:near=max(near,-origin/direction)
                    if near>far:break
                if near<=far and 0<=near<=1:
                    fraction=min(fraction,max(0.,near-.01))
        return start+delta*fraction
