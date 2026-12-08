"""Save selection -> opening/continue, and world-map travel between major areas."""
from __future__ import annotations

import json
from copy import deepcopy

from panda3d.core import ClockObject
from save_slots import SaveError, SaveStore, validate_state
from story_unlocks import ownership_flag


# Historical boss keys remain valid for older slots. Later encounter rules can
# add their source keys here when their runtime records are available.
WORLD_STAGE_KILLS = (
    (2, {'flower_arena', 'fy4:bossflower'}),
    (3, {'canopy_gorge', 'gs4:bossfl2'}),
    (4, {'sn4:boss'}),
    (5, {'gi4:mhe'}),
    (8, {'mi5:boss'}),
    (9, {'br2:boss'}),
)


class StoryFlow:
    def __init__(self, game, save_directory=None):
        self.game = game
        self.store = SaveStore(save_directory)
        self.active_slot = None
        self.world_stage = 1
        self.opening_seen = False
        self.slots = self.map = None
        self.cinematic = None
        self.respawn_home = None
        self._blocked_frame = -1
        self._elapsed = 0.
        self._fingerprint = None
        self._last_region = game.region_id
        from intro_story import IntroStory
        self.intro = IntroStory(self)

    @property
    def visible(self):
        return any(screen is not None and screen.visible for screen in (self.slots, self.map))

    @property
    def blocks_input(self):
        return self.visible or self._blocked_frame == ClockObject.getGlobalClock().getFrameCount()

    @property
    def cinematic_active(self):
        return self.cinematic is not None and self.cinematic.active

    def consume_input(self):
        self._blocked_frame = ClockObject.getGlobalClock().getFrameCount()

    def set_respawn_home(self, region_id, room_id='inn_upstairs'):
        world = self.game.reference_world
        if world is None or room_id not in world.definitions.get(region_id, {}).get('respawn_points', {}):
            return False
        self.respawn_home = {'region': region_id, 'room': room_id}
        return True

    def respawn_checkpoint(self):
        if self.respawn_home is None:
            return None
        world = self.game.reference_world
        region = self.respawn_home['region']
        room = self.respawn_home['room']
        point = world.definitions.get(region, {}).get('respawn_points', {}).get(room)
        return (region, point['pos'], point.get('heading', 0.)) if point else None

    def release_inputs(self):
        g = self.game
        for key in g.keys:
            g.keys[key] = False
        g.attack_held = g.camera_dragging = False
        g.last_mouse = None
        g.tools.set_e(False)

    def show_slots(self):
        if self.visible:
            return
        from story_ui import SaveSelection
        if self.slots is None:
            self.slots = SaveSelection(self)
        self.slots.show()

    def show_map(self):
        if self.visible or self.game.opening_active or self.game.reference_world is None:
            return
        self._show_map()

    def _show_map(self, portal=None):
        from region_map_ui import RegionMap
        if self.map is None:
            self.map = RegionMap(self)
        self.map.show(portal)

    def route_portal(self, portal):
        """Navigation hook; False means the ordinary local transition continues."""
        from region_map_ui import crosses_region
        if portal.get('bypass_map') or portal.get('kind') != 'boundary':
            return False
        game = self.game
        story = getattr(game, 'story_started', False)
        if portal.get('preview_direct'):
            if not story:
                return False
            # The direct route coordinates are for preview only. Story travel
            # starts from the current destination marker and uses each map's spawn.
            portal = dict(portal, to='world')
            portal.pop('arrive', None)
        if not portal.get('world_map') and portal['to'] != 'world' and not crosses_region(game.region_id, portal['to']):
            return False
        if story:
            flags = game.npc_system['quests'].flags
            if (game.region_id == 'village' and portal['side'] == 'east' and flags.get('INTRO_STAGE', 0) >= 4
                    and not flags.get('MQ') and not flags.get('ZOMBIE_FLASHBACK_SEEN')):
                from zombie_flashback import ZombieFlashback
                self._start_cinematic(ZombieFlashback(game, lambda scene: self._finish_flashback(portal)))
            else:
                self._enter_story_map(portal)
        else:
            self._show_map(portal)
        return True

    def _enter_story_map(self, portal):
        from world_navigation import NORMALS
        game = self.game
        self._sync_world_stage(game.reference_world.navigation)
        self.world_stage = max(self.world_stage, portal.get('world_stage_on_exit', 1))
        game.health = game.max_health
        game.health_bar.update()
        if self.active_slot is not None:
            dx, dy = NORMALS[portal['side']]
            x = portal['pos'][0] - dx * 2.
            y = portal['pos'][1] - dy * 2.
            z = game.reference_world.ground_height(x, y) + .03
            self.save_now(checkpoint_position=(x, y, z))
        self._show_map(portal)

    def _sync_world_stage(self, nav, *, loaded=False):
        for stage, keys in WORLD_STAGE_KILLS:
            if keys & nav.defeated_bosses:
                self.world_stage = max(self.world_stage, stage)
        if self.game.region_id == 'city' and self.world_stage >= 5:
            self.world_stage = max(self.world_stage, 6)
        if loaded:
            # Prior direct-route builds could reach later places with stage 3.
            # Preserve those slots' progress when switching to map-gated travel.
            from region_map_ui import destination_index
            prior = max((destination_index(room) or 0 for room in nav.visited), default=1)
            self.world_stage = max(self.world_stage, min(9, prior))
            if 'city' in nav.visited:
                self.world_stage = max(self.world_stage, 6)

    def travel(self, portal, destination):
        nav = self.game.reference_world.navigation
        request = dict(portal, to=destination, bypass_map=True)
        if destination != portal['to']:
            request.pop('arrive', None)
        self.map.hide()
        self.game.charge.cancel_for_other_skill()
        if not nav.request(request):
            self._show_map(portal)
            self.map.message = '현재 동작이 끝난 뒤 이동할 수 있습니다.'
            self.map.draw()

    def cancel_map(self, portal):
        if not portal:
            return
        from world_navigation import NORMALS
        nav = self.game.reference_world.navigation
        nx, ny = NORMALS.get(portal['side'], (0, 0))
        g = self.game
        g.player_x = portal['pos'][0] - nx * 2.
        g.player_y = portal['pos'][1] - ny * 2.
        g.velocity_x = g.velocity_y = 0.
        g.player_root.setPos(g.player_x, g.player_y, g.player_z)
        nav.cooldown = 1.2

    def advance_cinematic(self, dt):
        if self.cinematic_active:
            self.cinematic.update(dt)
            return True
        game = self.game
        world = game.reference_world
        if not game.story_started or world is None or world.navigation.transition:
            return False
        flags = game.npc_system['quests'].flags
        if not flags.get('FINAL_BOSS_DEFEATED') or flags.get('ENDING_SEEN'):
            return False
        from ending_sequence import EndingSequence
        if game.region_id != 'final_arena':
            world.load('final_arena')
            game._update_camera(1.)
        if getattr(game, 'ending_anchor', None) is None:
            game.ending_anchor = tuple(next(spawn['pos'] for spawn in world.current['enemies']
                                            if spawn['species'] == 'aureole_keeper'))
        self._save_cinematic_checkpoint()
        self._start_cinematic(EndingSequence(game, flags.get('MQ', 0) >= 10, self._finish_ending))
        return True

    def _start_cinematic(self, scene):
        self.release_inputs()
        self.cinematic = scene
        scene.start()

    def _save_cinematic_checkpoint(self):
        if self.active_slot is None:
            return
        game = self.game
        x, y = game.player_x, game.player_y
        z = game.reference_world.ground_height(x, y) + .03
        self.save_now(checkpoint_position=(x, y, z))

    def _finish_ending(self, scene):
        self.cinematic = None
        self.consume_input()
        quests = self.game.npc_system['quests']
        quests.set_flag('ENDING_SEEN', 1)
        quests.set_flag('GAME_CLEARED', 1)
        self._save_cinematic_checkpoint()
        self.game._show_main_menu()

    def _finish_flashback(self, portal):
        self.cinematic = None
        self.consume_input()
        self.game.npc_system['quests'].set_flag('ZOMBIE_FLASHBACK_SEEN', 1)
        self._enter_story_map(portal)

    def capture(self):
        g = self.game
        world = g.reference_world
        nav = world.navigation if world else None
        return dict(region=g.region_id, region_title=world.current['title'] if world else '연습장',
                    position=[g.player_x, g.player_y, g.player_z], heading=g.facing_heading,
                    health=g.health, base_max_health=g.base_max_health, gold=int(g.gold),
                    play_seconds=g.game_time, attack_speed_upgrades=int(getattr(g, 'attack_speed_upgrades', 0)),
                    equipment=dict(weapon=g.equipment.weapon_id, armor=g.equipment.armor_id,
                                   tool=g.equipment.tool_id, passive_tools=sorted(g.equipment.passive_tools)),
                    first_pickaxe_collected=g.first_pickaxe_collected, opening_seen=self.opening_seen,
                    respawn_home=self.respawn_home,
                    world_stage=self.world_stage, quests=g.npc_system['quests'].to_dict(),
                    visited=sorted(nav.visited) if nav else [],
                    defeated_bosses=sorted(nav.defeated_bosses) if nav else [])

    def save_now(self, *, notify=False, new_game=False, checkpoint_position=None):
        if self.active_slot is None:
            if notify:
                self.game.show_notice('메인 화면의 story mode에서 저장 파일을 먼저 선택하세요.')
            return False
        if self.cinematic_active:
            return False
        if not new_game and checkpoint_position is None and not self.safe_to_save():
            if notify:
                self.game.show_notice('착지하고 현재 동작이 끝나면 저장할 수 있습니다.')
            return False
        try:
            state = self.capture()
            if checkpoint_position is not None:
                state['position'] = list(checkpoint_position)
            self.store.write(self.active_slot, state, new_game=new_game)
            self._fingerprint = self.fingerprint(state)
            self._elapsed = 0.
            if notify:
                self.game.show_notice(f'FILE {self.active_slot}에 저장했습니다.')
            return True
        except (OSError, SaveError) as error:
            self.game.show_notice('저장하지 못했습니다: ' + str(error))
            return False

    def safe_to_save(self):
        g = self.game
        nav = g.reference_world.navigation if g.reference_world else None
        return (not self.cinematic_active and not self.intro.busy and not g.opening_active and g.health > 0 and g.grounded and
                not g.attacking and not g.god_skill.active and not g.charge.owns_animation and
                not g.tools.hanging and g.hurt_remaining <= 0 and not (nav and nav.transition))

    @staticmethod
    def fingerprint(state):
        value = deepcopy(state)
        value.pop('position', None)
        value.pop('heading', None)
        value['play_seconds'] = int(value['play_seconds'] // 30)
        value['health'] = round(value['health'], 1)
        return json.dumps(value, sort_keys=True, ensure_ascii=False)

    def _cancel_transients(self):
        g = self.game
        if self.cinematic is not None:
            self.cinematic.on_finish = None
            self.cinematic.finish()
            self.cinematic = None
        g.ending_anchor = None
        g.options.hide()
        g.notice_history.clear()
        g.player_life.reset()
        self.intro.cancel()
        self.release_inputs()
        if g.opening is not None:
            g.opening.finish()
            g.opening = None
        g.god_skill.cancel()
        g.charge.cancel_for_other_skill()
        g.doppelganger.stop()
        g.uppercut_effect.stop()
        g.skill_combat.reset()
        g.tools.detach()
        g.tools.jump_push_remaining = 0.
        g.attacking = False
        g.attack_name = ''
        g._pending_attack_finish = None
        g._set_attack_hitbox(False)
        g.hurt_remaining = 0.
        if g.inventory.visible:
            g.inventory.toggle()
        if g.npc_system['dialogue'].visible:
            g.npc_system['dialogue'].close()
        if g.npc_system['questlog'].visible:
            g.npc_system['questlog'].hide()
        if g.reference_world is not None:
            g.reference_world.navigation.cancel_transition()

    def _enter_game(self):
        if self.slots is not None:
            self.slots.hide()
        if self.game.main_menu is not None:
            self.game.main_menu.hide()
        g = self.game
        if g.reference_world is None:
            # F10 from the old training sandbox can also start/continue a
            # story. Keep its geometry separate from the new physical world.
            from reference_world import ReferenceWorld
            world = ReferenceWorld(g, 'intro_house')
            for node in g.training_scenery:
                node.removeNode()
            g.training_scenery.clear()
            g.reference_world = world
            world.configure_materials()
            world.populate()
            world.populate_npcs()
            world.enable_navigation()
            g.debug_hud.hide()
            g.health_overlay.setPos(-1.65, .90)
            g.region_overlay.setPos(-1.65, .81)
            for text in (g.health_overlay, g.region_overlay):
                text.setFg((.04, .04, .04, 1))
                text.setShadow((1, 1, 1, 1))
            g.health_bar.resize(g.win)

    def new_slot(self, slot):
        from npcs.quests import QuestState
        # Read first, so an unreadable existing file cannot be replaced by a
        # new run. The UI separately confirms deliberate new-game replacement.
        try:
            self.store.read(slot)
            g = self.game
            self.active_slot = None
            self._cancel_transients()
            self._enter_game()
            g.npc_system['quests'] = QuestState()
            g.gold = 0
            g.base_max_health = 100.
            g.health = 100.
            g.game_time = 0.
            g.attack_speed_upgrades = 0
            g.story_started = g.first_pickaxe_collected = False
            self.world_stage = 1
            self.opening_seen = False
            self.respawn_home = None
            nav = g.reference_world.navigation
            nav.visited.clear()
            nav.defeated_bosses.clear()
            nav.waypoint_progress.clear()
            nav.indoor_returns.clear()
            nav.failed_portals.clear()
            g.equipment.passive_tools.clear()
            g.reference_world.load('intro_house')
            g.start_story()
            self.active_slot = slot
            self._last_region = g.region_id
            self.save_now(new_game=True)
        except (OSError, ValueError, RuntimeError) as error:
            self._show_error(str(error))

    def _validated_load(self, slot):
        from item_stats import TOOLS
        from npcs.quests import QuestState
        record = self.store.read(slot)
        if record is None:
            raise SaveError('빈 저장 슬롯입니다.')
        state = validate_state(record['state'])
        g = self.game
        if g.reference_world is None:
            from reference_world import region_definitions
            definitions = region_definitions()
        else:
            definitions = g.reference_world.definitions
        if state['region'] not in definitions:
            raise SaveError('이 저장 파일의 지역은 현재 버전에 없습니다.')
        equipment = state['equipment']
        for name, choices in (('weapon', g.equipment.weapons), ('armor', g.equipment.armors), ('tool', TOOLS)):
            if equipment.get(name) is not None and equipment[name] not in choices:
                raise SaveError('현재 버전에 없는 장비가 저장되어 있습니다.')
        if any(key not in TOOLS or not TOOLS[key].passive for key in equipment.get('passive_tools', [])):
            raise SaveError('저장된 보조 도구를 읽을 수 없습니다.')
        bounds = definitions[state['region']].get('play_bounds')
        x, y, z = state['position']
        if abs(z) > 10000 or (bounds and not (bounds[0] <= x <= bounds[1] and bounds[2] <= y <= bounds[3])):
            raise SaveError('저장된 위치가 현재 맵의 경계 밖에 있습니다.')
        quests = QuestState()
        try:
            quests.load_dict(state.get('quests', {}))
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
            raise SaveError('저장된 퀘스트 정보를 읽을 수 없습니다.') from error
        if ('INTRO_STAGE' not in state.get('quests',{}).get('flags',{}) and
                state['region'] not in ('intro_house','home_village','d1','d2','d3')):
            quests.set_flag('INTRO_STAGE',4)  # a legacy mainland save has already left the tutorial
        return state, quests

    def load_slot(self, slot):
        try:
            state, quests = self._validated_load(slot)
            g = self.game
            self.active_slot = None
            self._cancel_transients()
            self._enter_game()
            g.story_started = True
            g.first_pickaxe_collected = bool(state.get('first_pickaxe_collected'))
            self.world_stage = max(1, min(9, state.get('world_stage', 1)))
            self.opening_seen = bool(state.get('opening_seen', True))
            self.respawn_home = state.get('respawn_home')
            nav = g.reference_world.navigation
            nav.defeated_bosses = set(state.get('defeated_bosses', []))
            nav.visited = set(state.get('visited', []))
            nav.failed_portals.clear()
            nav.waypoint_progress.clear()
            g.npc_system['quests'] = quests  # spawn decisions must see the loaded story stage
            saved_region=state['region']
            cleared = bool(quests.flags.get('GAME_CLEARED'))
            g.reference_world.load('city' if cleared else saved_region)
            self._sync_world_stage(nav, loaded=True)
            g.npc_system['quests'] = quests  # loading is not a new quest visit
            saved_equipment = state['equipment']
            for item in (saved_equipment.get('weapon'), saved_equipment.get('armor'),
                         saved_equipment.get('tool'), *saved_equipment.get('passive_tools', [])):
                if item is not None:
                    quests.set_flag(ownership_flag(item), 1)
            g.equipment.passive_tools = set(state['equipment'].get('passive_tools', []))
            g.equipment.equip_weapon(state['equipment'].get('weapon'))
            g.equipment.equip_armor(state['equipment'].get('armor'))
            g.equipment.equip_tool(None)
            if state['equipment'].get('tool'):
                g.equipment.equip_tool(state['equipment']['tool'])
            g.base_max_health = state.get('base_max_health', 100.)
            g.health = min(max(1., state.get('health', 100.)), g.max_health)
            g.gold = state.get('gold', 0)
            g.game_time = state.get('play_seconds', 0.)
            g.attack_speed_upgrades = state.get('attack_speed_upgrades', 0)
            # A legacy broad-room save may contain coordinates unrelated to
            # the newly split original room. Preserve inventory/story state,
            # but land at that room's entrance instead of inside terrain.
            position=(g.reference_world.current['spawn'] if g.region_id!=saved_region
                      else state['position'])
            if cleared:
                return_gate = next((p for p in g.reference_world.definitions['final_arena']['portals']
                                    if p['to'] == 'city' and p.get('arrive')), None)
                if return_gate:
                    x, y = return_gate['arrive']
                    position = (x, y, g.reference_world.ground_height(x, y) + .03)
            g.player_x, g.player_y, g.player_z = position
            g.facing_heading = state.get('heading', 180.)
            g.player_root.setPos(g.player_x, g.player_y, g.player_z)
            g.player_root.setH(g.facing_heading)
            g.velocity_x = g.velocity_y = g.velocity_z = 0.
            g.invulnerable_remaining = 1.5
            nav.load_region()
            g._play_animation('Idle', restart=True)
            g.camera_base_position = None
            g._update_camera(1.)
            self.active_slot = slot
            self._fingerprint = self.fingerprint(state)
            self._last_region = g.region_id
            if not self.opening_seen:
                from opening_sequence import OpeningSequence
                g.opening = OpeningSequence(g)
            else:
                g.show_notice(f'FILE {slot}을 불러왔습니다.  F5: 저장   M: 지역 지도')
        except (OSError, ValueError, RuntimeError) as error:
            self._show_error(str(error))

    def _show_error(self, message):
        g = self.game
        if g.opening_active:
            g.opening.finish()
        if g.main_menu is None or not g.main_menu.visible:
            g._show_main_menu()
        if self.slots is None or not self.slots.visible:
            self.show_slots()
        self.slots.message = message
        self.slots.draw()

    def update(self, dt):
        self.intro.update(dt)
        if self.active_slot is None:
            return
        g = self.game
        if not g.opening_active and not self.opening_seen:
            self.opening_seen = True
            self._fingerprint = None
        nav = g.reference_world.navigation
        self._sync_world_stage(nav)
        self._elapsed += dt
        if self._elapsed < 1. or not self.safe_to_save():
            return
        self._elapsed = 0.
        state = self.capture()
        changed_region = g.region_id != self._last_region
        if changed_region or self.fingerprint(state) != self._fingerprint:
            self.save_now()
        self._last_region = g.region_id

    def destroy(self):
        self.intro.cancel()
        for screen in (self.slots, self.map):
            if screen is not None:
                screen.destroy()
