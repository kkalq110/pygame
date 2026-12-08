"""Python/Panda3D third-person 3D character test."""

from __future__ import annotations

import argparse
import math
import os
from collections import deque
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

from direct.actor.Actor import Actor
from direct.gui.OnscreenText import OnscreenText
from direct.showbase.ShowBase import ShowBase
import simplepbr
from skill_uppercut import (UppercutEffect, load_animation, WINDUP_DELAY, LAUNCH_TIME,
                            SKILL_DURATION, IMPACT_WINDOW, gravity_scale, launch_velocity,
                            RISE_HEIGHT_RATIO)
from skill_charge import ChargeSkill, load_animations as load_charge_animations
from skill_god_of_pickaxe import GodOfPickaxeSkill
from game_assets import PACK
from equipment import Equipment
from equipment_ui import EquipmentUI
from story_unlocks import is_unlocked
from tool_actions import ToolActions
from camera_feedback import CameraFeedback
from skill_doppelganger import DoppelgangerSkill
from combat_audio import CombatAudio
from skill_combat import SkillCombat, UPPERCUT_COSTS
from panda3d.core import (
    AmbientLight, BitMask32, CollisionBox, CollisionCapsule, CollisionNode,
    DirectionalLight, Filename, Geom, GeomNode, GeomTriangles, GeomVertexData,
    GeomVertexFormat, GeomVertexWriter, LColor, NodePath, Point3, TextNode,
    TransparencyAttrib, Vec2, Vec3, WindowProperties, loadPrcFileData,
)


from game_config import (
    ROOT, MODEL_PATH, EMPEROR_MODEL_PATH, MOVE_SPEED,
    GROUND_ACCELERATION, ANIMATION_RATES, AIR_ACCELERATION, TURN_SPEED,
    JUMP_SPEED, GRAVITY, PLAYER_RADIUS, PLAYER_HEIGHT,
    ATTACK_IMPACT_START, ATTACK_IMPACT_END,
)
from game_world import GameWorldMixin, Platform, create_cube, create_sun_disc, surface_height
from game_combat import GameCombatMixin


class PickaxeGame(GameWorldMixin, GameCombatMixin, ShowBase):
    jump_speed = JUMP_SPEED
    gravity = GRAVITY
    def __init__(self, *, offscreen: bool = False, start_in_menu: bool = False,
                 region: str = 'training', save_directory=None) -> None:
        loadPrcFileData("", "window-title " + os.environ.get('PICKAXE_WINDOW_TITLE', 'God of Pickaxe - Python 3D Test'))
        loadPrcFileData("", "win-size 1280 720")
        loadPrcFileData("", "sync-video true")
        if offscreen:
            loadPrcFileData("", "window-type offscreen")
        if os.environ.get('PICKAXE_REVIEW_DIR'):
            loadPrcFileData('', 'png-compression-level 1')
            properties=WindowProperties.getDefault()
            properties.setForeground(False)
            WindowProperties.setDefault(properties)
        super().__init__()
        if os.environ.get('PICKAXE_REVIEW_DIR'):
            globalClock.setMode(globalClock.MLimited)
            globalClock.setFrameRate(max(5.,min(60.,float(os.environ.get('PICKAXE_REVIEW_FPS','60')))))
        self.disableMouse()
        self.main_menu = None
        self.story_started = False
        self.first_pickaxe_collected = False
        self.opening_active=False;self.opening=None
        self.region_id = region
        self.reference_world = None
        self.setBackgroundColor(0.38, 0.62, 0.88, 1)

        self.platforms = [
            Platform(0, 0, 110, 110, 0, 1),
            Platform(-7, 5, 5, 5, 1.2, 0.6),
            Platform(2, 8, 4, 4, 2.3, 0.6),
            Platform(8, 3, 6, 5, 1.5, 0.6),
            Platform(-10, -5, 7, 4, 1.8, 0.6),
            Platform(2, -8, 5, 5, 1.0, 0.6),
            Platform(11, -7, 5, 6, 2.6, 0.6),
            Platform(0, 5, 4, 1, 3.2, 3.2, True),
            Platform(-15, -10, 1, 9, 18, 18, True),
            Platform(-8, -10, 1, 9, 18, 18, True),
            Platform(12, 20, 1, 19, 7, 7, True),
            Platform(30, 20, 1, 19, 7, 7, True),
            Platform(21, 29, 18, 1, 7, 7, True),
            Platform(21, 20, 19, 19, 7.6, .6),
        ]
        self.player_x,self.player_y = -11.5,-17.0
        self.player_z = 0.02
        self.velocity_x = self.velocity_y = self.velocity_z = 0.0
        self.running_reached = False
        self.grounded = False
        self.jumps_since_ground = 0
        self.facing_heading = 180.0
        self.keys = {key: False for key in ("forward", "back", "left", "right")}
        self.attack_held = False
        self.attacking = False
        self.attack_name = ""
        self.attack_elapsed = self.attack_duration = 0.0
        self.attack_count = 0
        self.current_animation = ""
        self.equipped_armor = "emperor"
        self.camera_yaw = 0.0
        self.camera_pitch = 22.0
        self.camera_distance = 8.5
        self.camera_dragging = False
        self.last_mouse = None
        self.hurt_remaining = 0.0
        self.damage_numbers = []
        self.hit_targets = set()
        self.camera_obstacles = []
        self.in_cave=False
        self.status_remaining=0
        self.notice_history=deque(maxlen=32)
        self.interactions=0
        self.camera_feedback = CameraFeedback()
        self.camera_base_position = None
        self.health = 100.0
        self.base_max_health = 100.0
        self.invulnerable_remaining = 0.0
        self.game_time = 0.0

        self._build_lighting_and_sun()
        before_world = set(self.render.getChildren())
        self._build_world()
        self.training_scenery = [node for node in self.render.getChildren() if node not in before_world] if self.reference_world is None else []
        self._build_player()
        self.uppercut_effect = UppercutEffect(self)
        self.uppercut_launched = False
        self.uppercut_ceiling = None
        self.uppercut_animation_name = 'Uppercut'
        self.uppercut_uses_before_landing = 0
        self.uppercut_use_limit = 2
        self._build_dummies()
        if self.reference_world is None:
            self.training_scenery.extend(target['root'] for target in self.dummies)
        self.charge = ChargeSkill(self)
        self.equipment = Equipment(self)
        self.god_skill = GodOfPickaxeSkill(self)
        self.tools=ToolActions(self)
        self.camLens.setNear(0.08)
        # Initialize PBR after the shadow-casting sun and scene geometry exist.
        # This lets simplepbr discover the directional light immediately.
        self.pbr_pipeline = simplepbr.init(msaa_samples=8, enable_shadows=True, shadow_bias=0.0015,
                                           max_lights=4, use_normal_maps=False)
        from skill_bloom import install_skill_bloom
        install_skill_bloom(self.pbr_pipeline)
        if self.reference_world is not None:
            self.reference_world.configure_materials()
        self._build_interface()
        self.inventory=EquipmentUI(self)
        from npcs import initialize_npcs
        initialize_npcs(self)['keys'].ignoreAll()  # one owner for gameplay/UI keys
        if self.reference_world is not None:self.reference_world.populate_npcs()
        if self.reference_world is not None:self.reference_world.enable_navigation()
        from player_life import PlayerLife
        from options_ui import OptionsPanel
        self.player_life = PlayerLife(self)
        self.options = OptionsPanel(self, self.npc_system['font'])
        self._bind_controls()
        self._play_animation("Idle")
        self.audio = CombatAudio(self)
        self.god_skill.prewarm()
        self.doppelganger = DoppelgangerSkill(self)
        self.skill_combat = SkillCombat(self)
        self.skill_combat.god.prewarm()
        from story_flow import StoryFlow
        self.story_flow = StoryFlow(self, save_directory)
        self.play_review = None
        if os.environ.get('PICKAXE_REVIEW_DIR'):
            from tools.map_rebuild.play_review_input import PlayReviewInput
            self.play_review=PlayReviewInput(self,os.environ['PICKAXE_REVIEW_DIR'])
        self._update_camera(1.0)
        self.taskMgr.add(self._update, "game-update")
        if start_in_menu:
            self._show_main_menu()

    def _show_main_menu(self):
        if hasattr(self, 'options'):self.options.hide()
        if hasattr(self,'story_flow'):
            if self.story_flow.visible:return
            self.story_flow.save_now()
        if self.reference_world is not None and self.reference_world.navigation is not None:
            self.reference_world.navigation.cancel_transition()
        if self.main_menu is None:
            from main_menu import MainMenu
            self.main_menu = MainMenu(self)
        self.main_menu.show()

    def start_story(self,play_opening=True):
        if self.main_menu is not None:self.main_menu.hide()
        if self.story_started:return
        self.story_started=True
        if self.reference_world is not None and self.region_id=='intro_house':
            self.equipment.passive_tools.clear()
            self.equipment.equip_weapon(None)
            self.equipment.equip_armor(None)
            self.equipment.equip_tool(None)
            self.reference_world.navigation.load_region()
            self.show_notice('')
            if play_opening:
                from opening_sequence import OpeningSequence
                self.opening=OpeningSequence(self)

    def destroy(self):
        if hasattr(self, 'options'):self.options.destroy()
        if hasattr(self, 'player_life'):self.player_life.prompt.destroy()
        if hasattr(self,'health_bar'):self.health_bar.destroy()
        if hasattr(self,'enemy_health_bar'):self.enemy_health_bar.destroy()
        if hasattr(self,'story_flow'):
            self.story_flow.save_now()
            self.story_flow.destroy()
        if getattr(self,'opening',None) is not None:self.opening.finish()
        if hasattr(self,'npc_system'):
            from npcs import shutdown_npcs
            shutdown_npcs(self)
        menu = getattr(self, "main_menu", None)
        if menu is not None:
            menu.destroy()
            self.main_menu = None
        if self.reference_world is not None:
            if self.reference_world.navigation is not None:self.reference_world.navigation.destroy()
            from monsters import remove_all_monsters
            remove_all_monsters(self)
        super().destroy()

    def userExit(self):
        if hasattr(self,'story_flow'):
            self.story_flow.save_now()
        super().userExit()


    def _bind_controls(self) -> None:
        self.gameplay_events = set()
        def bind(event, method, args=None):
            self.gameplay_events.add(event)
            def dispatch(*values):
                if event=='f12':method(*values);return
                if hasattr(self,'story_flow') and self.story_flow.blocks_input:return
                if self.opening_active:
                    if event in ('escape','space','enter'):self.opening.finish()
                    return
                if self.story_flow.cinematic_active:
                    if event in ('e','enter','space','escape'):self.story_flow.cinematic.handle_event(event)
                    return
                if self.health <= 0 or self.player_life.active:
                    if event in ('e', 'e-up', 'f10'):method(*values)
                    return
                if hasattr(self,'story_flow') and self.story_flow.intro.busy:
                    self.story_flow.intro.handle_event(event)
                    return
                if self.options.visible:
                    if event in ('o', 'escape'):self.options.hide()
                    return
                nav=self.reference_world.navigation if self.reference_world is not None else None
                allowed=('w','s','a','d','w-up','s-up','a-up','d-up','e-up','mouse1-up','escape','f10')
                if nav is not None and nav.transition is not None and event not in allowed:return
                from npcs import ui_visible
                if ui_visible(self) and event not in ('e','e-up','j','1','2','3','4','5','6','7','8','9','w-up','s-up','a-up','d-up','mouse1-up','escape'):return
                method(*values)
            self.accept(event, dispatch, [] if args is None else args)
        for event, key in (("w", "forward"), ("s", "back"), ("a", "left"), ("d", "right")):
            bind(event, self._set_key, [key, True])
            bind(event + "-up", self._set_key, [key, False])
        for number in range(1,10):bind(str(number),self._number_key,[number])
        bind("0", self.equip_armor, ["none"])
        bind('j',self._toggle_quest_log)
        bind('f1',self._toggle_help)
        bind('f5',lambda:self.story_flow.save_now(notify=True))
        bind('f12',self.capture_review_frame)
        bind('m',lambda:self.story_flow.show_map())
        bind('enter',lambda:None)
        bind("space", self._jump)
        bind("q", self._q_skill)
        bind("f", self._start_charge)
        bind("c", self._start_god, [True])
        bind("shift-c", self._start_god, [False])
        bind('o',self.options.toggle)
        bind('e',self.tools.set_e,[True]);bind('e-up',self.tools.set_e,[False])
        bind('x',self._doppelganger_placeholder)
        bind("mouse1", self._set_attack, [True])
        bind("mouse1-up", self._set_attack, [False])
        bind("mouse3", self._set_camera_drag, [True])
        bind("mouse3-up", self._set_camera_drag, [False])
        bind('wheel_up', self._zoom_camera, [1])
        bind('wheel_down', self._zoom_camera, [-1])
        bind('t', self._reset_training)
        bind("escape", self._escape)
        bind("f10", self._show_main_menu)
        bind('f7', self._cycle_reference_region, [1])
        bind('shift-f7', self._cycle_reference_region, [-1])
        bind('tab', self._cycle_navigation_goal)

    def _cycle_navigation_goal(self):
        if self.reference_world is not None:self.reference_world.navigation.cycle_goal()

    def _cycle_reference_region(self, step):
        if self.reference_world is not None:
            self.reference_world.cycle(step)

    def _escape(self):
        if self.npc_system['dialogue'].visible:self.npc_system['dialogue'].close();return
        if self.npc_system['questlog'].visible:self.npc_system['questlog'].hide();return
        if self.inventory.visible:self.inventory.toggle()
        else:self.userExit()

    def _number_key(self,number):
        if self.npc_system['dialogue'].visible:
            self.npc_system['dialogue'].choose(number-1)
        elif number == 1 and not self.npc_system['questlog'].visible and is_unlocked(self, 'A06'):
            self.equip_armor('emperor')

    def _toggle_quest_log(self):
        if not self.npc_system['dialogue'].visible:self.npc_system['questlog'].toggle()

    def _toggle_help(self):
        if self.debug_hud.isHidden():self.debug_hud.show()
        else:self.debug_hud.hide()

    def _doppelganger_placeholder(self):
        if is_unlocked(self, 'doppelganger') and not self.inventory.visible and not self.charge.owns_animation:
            self.doppelganger.start()

    def _q_skill(self):
        if self.charge.active:
            return self._start_slash()
        return self._start_uppercut()

    def _zoom_camera(self, steps):
        if not self.inventory.visible:
            self.camera_distance = self.camera_feedback.zoom(self.camera_distance, steps)

    def _start_charge(self):
        if not is_unlocked(self, 'charge') or self.inventory.visible or self.god_skill.active:return
        self.tools.detach();self.tools.jump_push_remaining=0;self.charge.start()

    def _start_slash(self):
        if not self.inventory.visible and is_unlocked(self, 'charge'):
            self.charge.start_slash()

    def _start_god(self,fully_charged=True):
        if (is_unlocked(self, 'god_of_pickaxe') and not self.inventory.visible
                and not self.charge.owns_animation and self.health > 0):
            if self.god_skill.start(fully_charged):
                self.skill_combat.god.start_cast(self.god_skill)

    def _reset_training(self):
        if self.inventory.visible:
            return
        self.reset_training_targets()
        if self.reference_world is not None:
            nav=self.reference_world.navigation
            prefix=self.region_id+':'
            nav.defeated_bosses={key for key in nav.defeated_bosses
                                 if key!=self.region_id and not key.startswith(prefix)}
            if any(spawn.get('boss') for spawn in self.monsters) and nav.alive_boss() is None:
                from monsters import remove_all_monsters
                remove_all_monsters(self);self.reference_world.populate()
        self.health = self.max_health
        self.show_notice('체력과 몬스터를 복구했습니다.' if self.reference_world is not None else '테스트 체력과 허수아비를 복구했습니다.')

    def _set_key(self, key: str, pressed: bool) -> None:
        if pressed and self.inventory.visible:return
        self.keys[key] = pressed

    def _set_attack(self, pressed: bool) -> None:
        if pressed and self.inventory.visible:return
        self.attack_held = pressed
        if pressed and not self.attacking:
            self._start_attack()

    def _set_camera_drag(self, pressed: bool) -> None:
        if pressed and self.inventory.visible:return
        self.camera_dragging = pressed
        self.last_mouse = None

    def _jump(self) -> None:
        if self.inventory.visible or self.charge.owns_animation:return
        if self.tools.jump():return
        if self.hurt_remaining > 0 or not self.grounded or self.charge.movement_locked or self.god_skill.active or (self.attacking and self.attack_name in {"Attack", "Uppercut"}):
            return
        self.jumps_since_ground = 1
        self.grounded = False
        self.velocity_z = JUMP_SPEED
        if not self.charge.active:
            self._play_animation("Jump", restart=True)


    def _update(self, task):
        if self.play_review is not None:self.play_review.before_step()
        # Keep simulation time when rendering falls below 20 FPS. Small steps
        # avoid tunnelling through floors; a long IO stall is capped at .25 s.
        elapsed=max(0.,min(globalClock.getDt(), .25))
        if getattr(self,'_discard_loading_dt',False):
            elapsed=min(elapsed,1/30)
            self._discard_loading_dt=False
        steps=max(1,math.ceil(elapsed/(1/60)))
        self.last_simulation_steps=0
        for _ in range(steps):
            world=getattr(self,'reference_world',None)
            nav=world.navigation if world is not None else None
            before_black=bool(nav and nav.transition and nav.transition.get('black_frame'))
            before_loaded=bool(nav and nav.transition and nav.transition.get('loaded'))
            self.step_game(elapsed/steps)
            self.last_simulation_steps+=1
            # The loading fade must reach a real rendered black frame before
            # the next substep is allowed to perform synchronous region IO.
            if nav and nav.transition and nav.transition.get('black_frame') and not before_black:
                break
            if nav and nav.transition and nav.transition.get('loaded') and not before_loaded:
                self._discard_loading_dt=True
                break
        if self.play_review is not None:self.play_review.after_step()
        return task.cont

    def step_game(self, dt: float) -> None:
        if self.main_menu is not None and self.main_menu.visible:return
        if self.story_flow.visible:return
        if self.opening_active:
            self.opening.update(dt);self.story_flow.update(dt);return
        if self.player_life.needs_knockout():
            self._advance_knockout(dt)
            return
        if self.options.visible:return
        if self.story_flow.advance_cinematic(dt):return
        self.story_flow.update(dt)
        from npcs import ui_visible
        if ui_visible(self):return
        self.npc_ui_esc_handled=False
        if self.reference_world is not None and self.reference_world.navigation is not None:
            if self.reference_world.navigation.transition is not None:
                self.reference_world.navigation.advance_transition(dt)
                return
        if self.story_flow.intro.active:return
        if self.inventory.visible:return
        self.game_time += dt
        self.invulnerable_remaining = max(0, self.invulnerable_remaining - dt)
        self.health = min(self.health, self.max_health)
        if (self.health > 0 and self.equipment.armor_id == 'A06' and not any(self.keys.values()) and not self.attacking
                and self.grounded and self.hurt_remaining <= 0
                and Vec2(self.velocity_x, self.velocity_y).lengthSquared() < .0025):
            self.health = min(self.max_health, self.health + self.equipment.stationary_regen * dt)
        self.status_remaining=max(0,self.status_remaining-dt)
        if self.status_remaining<=0:self.notice_overlay.setText('')
        previous_position = Vec3(self.player_x, self.player_y, self.player_z)
        self.hurt_remaining = max(0.0, self.hurt_remaining - dt)
        self._update_mouse_camera()
        self.tools.before_step(dt)
        if self.attack_held and not self.attacking:
            self._start_attack()

        movement = self._movement_direction()
        skill_locked = (self.attacking and self.attack_name == "Uppercut") or self.charge.owns_animation or self.god_skill.active or self.tools.hanging or self.tools.jump_push_remaining>0
        ground_attack_locked = (self.grounded and self.attacking and self.attack_name in {"Attack", "Uppercut"}) or self.charge.movement_locked or self.god_skill.active or self.tools.hanging
        if ground_attack_locked or self.hurt_remaining > 0:
            movement = Vec2(0, 0)
            if self.grounded:
                self.velocity_x = self.velocity_y = 0.0
        acceleration = GROUND_ACCELERATION if self.grounded else AIR_ACCELERATION
        if self.hurt_remaining <= 0 and not skill_locked:
            velocity = Vec2(self.velocity_x, self.velocity_y)
            speed = velocity.length()
            if movement.lengthSquared() > 0.001:
                # Accelerate speed separately from steering so turns cannot
                # cancel velocity and briefly switch Run back to Walk.
                speed = MOVE_SPEED if self.equipment.instant_acceleration else self._move_toward(speed, MOVE_SPEED, acceleration * dt)
                velocity = movement.normalized() * speed
            elif speed > 0:
                velocity *= max(0.0, speed - acceleration * dt) / speed
            self.velocity_x, self.velocity_y = velocity.x, velocity.y
        self.charge.drive_velocity()
        self.tools.drive_velocity()
        speed = Vec2(self.velocity_x, self.velocity_y).length()
        if speed < 0.01:
            self.running_reached = False
        elif speed >= MOVE_SPEED - 0.001:
            self.running_reached = True
        elif not any(self.keys.values()) and speed < MOVE_SPEED * .75:
            self.running_reached = False

        air_attack_facing_locked = (self.attacking and self.attack_name in {"Attack_Air", "Uppercut"}) or self.charge.owns_animation or self.god_skill.active or self.tools.hanging or self.tools.jump_push_remaining>0
        if movement.lengthSquared() > 0.001 and not ground_attack_locked and not air_attack_facing_locked:
            # Panda's positive heading turns +Y toward -X. The model faces -Y.
            movement_heading = 180.0 - math.degrees(math.atan2(movement.x, movement.y))
            self.facing_heading = self._smooth_angle(self.facing_heading, movement_heading, TURN_SPEED * dt)
            self.player_root.setH(self.facing_heading)

        old_z = self.player_z
        if not self.grounded and not self.tools.hanging:
            self.velocity_z -= GRAVITY * gravity_scale(self) * dt
        self.player_x += self.velocity_x * dt
        self.player_y += self.velocity_y * dt
        self.player_z += self.velocity_z * dt
        if self.reference_world is not None:
            if not self.charge.active:self.reference_world.constrain_terrain_motion(previous_position)
            self.reference_world.follow_ground(previous_position)
        if (self.attacking and self.attack_name == 'Uppercut' and self.uppercut_launched
                and self.uppercut_ceiling is not None and self.player_z >= self.uppercut_ceiling):
            self.player_z = self.uppercut_ceiling
            self.velocity_z = min(0., self.velocity_z)
        if self.charge.active:
            self.charge.check_collision(previous_position)
            self._resolve_platforms(old_z)
        else:
            self._resolve_solid_sides(previous_position)
            self._resolve_platforms(old_z)
        self.tools.after_step()
        if self.grounded:
            self.tools.jump_push_remaining=0
            self.jumps_since_ground=0
        if self.grounded and not (self.attacking and self.attack_name == "Uppercut"):
            self.uppercut_uses_before_landing = 0
        self._update_attack(dt)
        self._update_animation(movement, dt)
        self.player_root.setPos(self.player_x, self.player_y, self.player_z)
        self.equipment.update_visibility()
        self.tools.update_light(dt)
        self._place_weapon_hitbox()
        self._update_dummies(dt)
        if self.player_life.needs_knockout():
            self._advance_knockout(0.)
            return
        if self.reference_world is not None:
            self.reference_world.update(dt)
        self.god_skill.advance_effects(dt)
        self.uppercut_effect.advance(dt)
        self._update_skill_damage(dt)
        if self.player_life.needs_knockout():
            self._advance_knockout(0.)
            return
        self._finish_completed_attack()
        self.doppelganger.update(dt)
        self._update_camera(dt)
        self.charge.effects.update(dt)
        self.state_overlay.setText("STATE: " + self._state_name().upper())
        self.health_bar.update()
        self.enemy_health_bar.update(dt)
        from combat_fx import update as update_combat_fx
        update_combat_fx(self, dt)

    def _advance_knockout(self, dt):
        self.game_time += dt
        self.player_life.update(dt)
        if not self.player_life.active:return
        if not self.player_life.below_world:
            self._update_camera(dt)
        self.state_overlay.setText('STATE: KNOCKOUT')
        self.health_bar.update()
        self.charge.effects.update(dt)
        self.god_skill.advance_effects(dt)
        from combat_fx import update as update_combat_fx
        update_combat_fx(self, dt)

    def _movement_direction(self) -> Vec2:
        forward_input = float(self.keys["forward"]) - float(self.keys["back"])
        right_input = float(self.keys["right"]) - float(self.keys["left"])
        yaw = math.radians(self.camera_yaw)
        # Camera position is behind the target on this vector, so its view
        # direction on the ground is (-sin(yaw), cos(yaw)).  The perpendicular
        # vector is exactly the right-hand side of the screen.
        forward = Vec2(-math.sin(yaw), math.cos(yaw))
        screen_right = Vec2(math.cos(yaw), math.sin(yaw))
        movement = forward * forward_input + screen_right * right_input
        if movement.lengthSquared() > 1:
            movement.normalize()
        return movement

    def _update_mouse_camera(self) -> None:
        if not self.camera_dragging or not self.mouseWatcherNode.hasMouse():
            self.last_mouse = None
            return
        mouse = self.mouseWatcherNode.getMouse()
        current = Vec2(mouse.x, mouse.y)
        if self.last_mouse is not None:
            delta = current - self.last_mouse
            self.camera_yaw -= delta.x * 115
            self.camera_pitch = max(-55, min(80, self.camera_pitch - delta.y * 90))
        self.last_mouse = current

    def _update_camera(self, dt: float) -> None:
        yaw = math.radians(self.camera_yaw)
        pitch = math.radians(self.camera_pitch)
        target, distance = self.god_skill.camera_view()
        if self.player_life.active:
            target.z = self.player_z + .55
        if self.reference_world is not None:
            indoor=self.reference_world.buildings.inside is not None
            if self.reference_world.current.get('landscape_3d'):self.camLens.setFov(78. if indoor else 60.)
            if indoor:distance=min(distance,4.6)
        horizontal = math.cos(pitch) * distance
        if self.attacking and self.attack_name == "Uppercut":
            forward = self.player_root.getQuat(self.render).xform(Vec3(0, -1, 0))
            target += forward * 1.25
        desired = target + Vec3(math.sin(yaw) * horizontal, -math.cos(yaw) * horizontal,
                                math.sin(pitch) * distance)
        blend = min(1.0, dt * 8.0)
        current = self.camera_base_position if self.camera_base_position is not None else desired
        candidate = current + (desired - current) * blend
        self.camera_base_position = self._clip_camera(target, candidate)
        self.camera.setPos(self.camera_base_position)
        self.camera.lookAt(target)
        shake = self.camera_feedback.update(dt)
        offset = self.camera.getQuat(self.render).xform(shake)
        self.camera.setPos(self._clip_camera(target, self.camera_base_position + offset))
        if hasattr(self,'pbr_pipeline'):self.pbr_pipeline.world_boundary.update(self)

    @staticmethod
    def _segment_box(start, end, low, high):
        near, far = 0.0, 1.0
        for axis in range(3):
            direction = end[axis] - start[axis]
            if abs(direction) < 1e-8:
                if not low[axis] <= start[axis] <= high[axis]:
                    return None
                continue
            a, b = (low[axis] - start[axis]) / direction, (high[axis] - start[axis]) / direction
            near, far = max(near, min(a, b)), min(far, max(a, b))
            if near > far:
                return None
        return near

    def _clip_camera(self, target, desired):
        if getattr(self,'reference_world',None) is not None:
            return self.reference_world.clip_camera(target,desired)
        fraction = 1.0
        padding = Vec3(0.18, 0.18, 0.18)
        for obstacle in self.camera_obstacles:
            bounds = obstacle.getTightBounds(self.render)
            if bounds:
                low, high = bounds
                hit = self._segment_box(target, desired, low - padding, high + padding)
                if hit is not None:
                    fraction = min(fraction, max(0.0, hit - 0.01))
        return target + (desired - target) * fraction

    def _resolve_platforms(self, old_z: float) -> None:
        if self.grounded and self._supporting_platform() is None:
            self.grounded = False
        if self.velocity_z > 0:
            old_head, new_head = old_z + PLAYER_HEIGHT, self.player_z + PLAYER_HEIGHT
            for platform in (self.platforms if getattr(self,'reference_world',None) is not None else self.platforms[1:]):
                if self._overlaps(platform) and old_head <= platform.bottom <= new_head:
                    self.player_z, self.velocity_z = platform.bottom - PLAYER_HEIGHT, 0.0
                    break
        if self.velocity_z <= 0:
            landings = [p for p in self.platforms if self._overlaps(p)
                        and (old_z >= surface_height(p,self.player_x,self.player_y) - 0.03
                             or (getattr(p,'heightfield',None) and self.player_z >= p.bottom))
                        and self.player_z <= surface_height(p,self.player_x,self.player_y)]
            if landings:
                platform = max(landings, key=lambda item: surface_height(item,self.player_x,self.player_y))
                self.player_z, self.velocity_z, self.grounded = surface_height(platform,self.player_x,self.player_y), 0.0, True
                if self.attack_name == "Attack_Air":
                    self.attacking = False
                    self._set_attack_hitbox(False)

    def _resolve_solid_sides(self,start):
        from horizontal_collision import slide_move

        end = Vec3(self.player_x, self.player_y, self.player_z)
        boxes = []
        for p in (self.platforms if getattr(self,'reference_world',None) is not None else self.platforms[1:]):
            if getattr(p,'heightfield',None):continue  # Continuous terrain uses its actual X/Y surface.
            top = surface_height(p,end.x,end.y)
            if min(start.z,end.z)>=top-.035 or max(start.z,end.z)+PLAYER_HEIGHT<=p.bottom+.01:continue
            if (p.profile and abs(start.z-surface_height(p,start.x,start.y))<.04 and end.z>=top-.035):continue
            if (getattr(self,'reference_world',None) is not None and self.grounded
                    and end.z>=top-.035 and abs(end.z-start.z)<=.32):continue
            # A descending character can land on the top without being treated
            # as a side impact on the same frame and losing horizontal speed.
            if self.velocity_z <= 0 and start.z >= top-.035 and end.z <= top:
                continue
            # Crossing an overhead slab hits its underside. Treating that
            # crossing as a side overlap ejects an indoor jumper through a
            # room wall before the vertical resolver can stop the ascent.
            if self.velocity_z > 0 and start.z + PLAYER_HEIGHT <= p.bottom + .01:
                continue
            boxes.append((p.x-p.width/2-PLAYER_RADIUS, p.y-p.depth/2-PLAYER_RADIUS,
                          p.x+p.width/2+PLAYER_RADIUS, p.y+p.depth/2+PLAYER_RADIUS))
        position, normals = slide_move((start.x, start.y), (end.x-start.x, end.y-start.y), boxes)
        self.player_x, self.player_y = position
        if not self.charge.rebounding and self.tools.jump_push_remaining <= 0:
            # Keep tangent speed: contacting a wall only removes inward motion.
            for normal_x, normal_y in normals:
                if self.velocity_x * normal_x < 0:
                    self.velocity_x = 0.0
                if self.velocity_y * normal_y < 0:
                    self.velocity_y = 0.0

    def _supporting_platform(self) -> Platform | None:
        return next((p for p in self.platforms if self._overlaps(p) and abs(self.player_z - surface_height(p,self.player_x,self.player_y)) <= 0.04), None)

    def _overlaps(self, platform: Platform) -> bool:
        return (abs(self.player_x - platform.x) <= platform.width * 0.5 + PLAYER_RADIUS
                and abs(self.player_y - platform.y) <= platform.depth * 0.5 + PLAYER_RADIUS)


    def _update_animation(self, movement: Vec2, dt: float = 0.0) -> None:
        if self.tools.hanging:return
        if self.charge.update_animation(dt):
            return
        if self.attacking or self.hurt_remaining > 0:
            return
        if not self.grounded:
            self._play_animation("Jump" if self.velocity_z > 0 else "Fall")
        elif Vec2(self.velocity_x, self.velocity_y).length() > 0.01:
            self._play_animation("Run" if self.running_reached else "Walk")
        else:
            self._play_animation("Idle")

    def _play_animation(self, name: str, *, restart: bool = False) -> None:
        if name == self.current_animation and not restart:
            return
        if name not in self.actor.getAnimNames():
            return
        self.actor.setPlayRate(ANIMATION_RATES.get(name, 1.0), name)
        if name in {"Idle", "Walk", "Run", "Fall"}:
            self.actor.loop(name, restart=restart)
        else:
            control = self.actor.getAnimControl(name)
            final_frame = max(0, control.getNumFrames() - 2) if control else None
            if final_frame is None:
                self.actor.play(name)
            else:
                self.actor.play(name, fromFrame=0, toFrame=final_frame)
        self.current_animation = name

    def _state_name(self) -> str:
        if self.tools.hanging:return '벽 매달리기'
        if self.god_skill.active:
            return '곡괭이 강림 차징' if self.god_skill.fully_charged else '곡괭이 강림 비차징'
        if self.charge.owns_animation:
            return {"ChargeRun": "차지", "ChargeAir": "차지 공중", "ChargeImpact": "차지 충돌", "ChargeSlash": "차지베기"}.get(self.charge.clip, "차지")
        if self.attacking:
            if self.attack_name == "Uppercut":
                return "uppercut"
            return "ground attack locked" if self.attack_name == "Attack" else "air attack"
        if not self.grounded:
            return "jump" if self.velocity_z > 0 else "fall"
        if abs(self.velocity_x) + abs(self.velocity_y) > 0.15:
            return "run"
        return "idle"

    @staticmethod
    def _move_toward(current: float, target: float, amount: float) -> float:
        return min(current + amount, target) if current < target else max(current - amount, target)

    @staticmethod
    def _smooth_angle(current: float, target: float, weight: float) -> float:
        difference = (target - current + 180.0) % 360.0 - 180.0
        return current + difference * min(1.0, weight)

    def save_screenshot(self, path: Path) -> None:
        self.graphicsEngine.renderFrame()
        self.graphicsEngine.renderFrame()
        if not self.win.getScreenshot().write(Filename.fromOsSpecific(str(path))):
            raise RuntimeError(f"스크린샷 저장 실패: {path}")

    def capture_review_frame(self, *, render=True, texture=None):
        directory=os.environ.get('PICKAXE_REVIEW_DIR')
        if not directory:return
        if render and self.play_review is not None:
            self.play_review.pending_capture=True
            return
        import json
        import time
        from PIL import Image
        root=Path(directory);root.mkdir(parents=True,exist_ok=True)
        path=root/(datetime.now().strftime('%H%M%S_%f')+'_'+self.region_id+'.png')
        # The background bridge calls after igLoop, so this is the frame that
        # was just rendered. It does not render the entire scene two more times.
        started=time.perf_counter()
        if render:self.graphicsEngine.renderFrame()
        if texture is None:texture=self.win.getScreenshot()
        acquired=time.perf_counter()
        if texture is None:raise RuntimeError('게임 프레임을 읽지 못했습니다.')
        pixels=bytes(texture.getRamImageAs('RGB'))
        readback=time.perf_counter()
        image=Image.frombytes('RGB',(texture.getXSize(),texture.getYSize()),pixels)
        image=image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        image.save(path,compress_level=1)
        encoded=time.perf_counter()
        data=dict(region=self.region_id,position=[self.player_x,self.player_y,self.player_z],
                  camera=list(self.camera.getPos(self.render)),camera_yaw=self.camera_yaw,
                  animation=self.current_animation,grounded=self.grounded,
                  opening_time=self.opening.elapsed if self.opening_active else None,
                  slots=self.story_flow.slots.visible if self.story_flow.slots else False,
                  map=self.story_flow.map.visible if self.story_flow.map else False)
        data['keys']=dict(self.keys)
        data['fps']=globalClock.getAverageFrameRate()
        self.review_capture_times=dict(acquire_ms=(acquired-started)*1000,
                                       swizzle_ms=(readback-acquired)*1000,
                                       readback_ms=(readback-started)*1000,
                                       encode_ms=(encoded-readback)*1000,
                                       total_ms=(encoded-started)*1000)
        data['capture']=self.review_capture_times
        path.with_suffix('.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
        return path


def run_self_test() -> None:
    game = PickaxeGame(offscreen=True)
    game.player_x,game.player_y,game.player_z=-35,-35,0
    game.player_root.setPos(-35,-35,0)
    expected = {"Idle", "Walk", "Run", "Jump", "Fall", "Attack", "Attack_Air", "Hit_Ground", "Hit_Air"}
    assert expected.issubset(set(game.actor.getAnimNames()))
    assert game.equipped_armor == "emperor"
    assert not game.actor.find("**/Emperor_Slotted_under_chin_gorget").isEmpty()
    assert game.actor.find("**/Emperor_Head_fitted_vented_helmet").isEmpty()
    original_frames = {name: game.actor.getAnimControl(name).getNumFrames() for name in expected}
    game.equip_armor("none")
    assert game.actor.find("**/Emperor_Slotted_under_chin_gorget").isEmpty()
    game.equip_armor("emperor")
    assert original_frames == {name: game.actor.getAnimControl(name).getNumFrames() for name in expected}
    assert not game.weapon_control.isEmpty()
    assert len(game.platforms) >= 7
    assert game.weapon_reach > 0.7 and game.weapon_hitbox_size.x < 1.0
    for _ in range(20):
        game.step_game(1 / 60)
    assert game.grounded

    game.keys["forward"] = True
    start_y = game.player_y
    for _ in range(20):
        game.step_game(1 / 60)
    assert game.player_y > start_y

    game.camera_yaw = 90.0
    heading_before = game.facing_heading
    game.step_game(1 / 60)
    assert heading_before < game.facing_heading < 270.0
    # Keep W held while turning the camera: model forward must follow view forward.
    for yaw in (90.0, -90.0, 180.0, 0.0):
        game.camera_yaw = yaw
        for _ in range(45):
            game.step_game(1 / 60)
        model_forward = game.player_root.getQuat(game.render).xform(Vec3(0, -1, 0))
        desired = game._movement_direction()
        assert model_forward.dot(Vec3(desired.x, desired.y, 0)) > 0.999
    assert game.actor.find("**/Pickaxe_Equipped").isHidden()
    assert not game.weapon_node.isEmpty() and game.weapon_node.getName()=='equipped-W00'
    assert game.weapon_node.getParent()==game.weapon_control
    assert game.actor.find("**/rigid-pickaxe").isEmpty()
    game.camera_yaw = 0.0

    game._set_attack(True)
    locked = Vec2(game.player_x, game.player_y)
    for _ in range(35):
        game.step_game(1 / 60)
    assert Vec2(game.player_x, game.player_y).almostEqual(locked, 0.001)
    assert game.attack_count >= 2
    assert game.current_animation == "Attack"
    assert game.hitbox_visual.isHidden()
    game.attack_elapsed = game.attack_duration * 0.90
    game._update_attack(0)
    game._place_weapon_hitbox()
    assert game.attack_hitbox_active and game.hitbox_visual.isHidden()
    game._set_attack(False)
    for _ in range(20):
        game.step_game(1 / 60)

    game._jump()
    for _ in range(5):
        game.step_game(1 / 60)
    assert not game.grounded
    air_start = game.player_y
    game._set_attack(True)
    for _ in range(10):
        game.step_game(1 / 60)
    assert game.player_y > air_start and game.attack_name == "Attack_Air"
    game._set_attack(False)
    for _ in range(150):
        game.step_game(1 / 60)
    assert game.grounded
    game.destroy()
    print("PYTHON_3D_TEST_PASS")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--menu-screenshot", type=Path)
    parser.add_argument("--play", action="store_true", help="메인 화면을 건너뛰고 선택한 맵 시작")
    parser.add_argument('--background-review',action='store_true',help='검토용 게임 렌더를 창 없이 실행(PICKAXE_REVIEW_DIR 필요)')
    parser.add_argument('--region', default='intro_house', help='시작 지역. training은 기존 테스트 맵')
    parser.add_argument('--list-regions', action='store_true', help='창을 띄우지 않고 제작 맵 목록 표시')
    args = parser.parse_args()
    if args.background_review and not os.environ.get('PICKAXE_REVIEW_DIR'):
        parser.error('--background-review requires PICKAXE_REVIEW_DIR')
    if args.list_regions:
        from reference_world import region_definitions
        print('training: 기존 캐릭터·스킬 테스트 맵')
        for key,region in region_definitions().items():print(key+': '+region['title'])
        return
    if args.test:
        run_self_test()
    elif args.menu_screenshot:
        game = PickaxeGame(offscreen=True, start_in_menu=True)
        for _ in range(6):
            game.taskMgr.step()
        game.save_screenshot(args.menu_screenshot.resolve())
        game.destroy()
    elif args.screenshot:
        game = PickaxeGame(offscreen=True, region=args.region)
        for _ in range(6):
            game.taskMgr.step()
        game.save_screenshot(args.screenshot.resolve())
        game.destroy()
    else:
        PickaxeGame(offscreen=args.background_review,start_in_menu=not args.play, region=args.region).run()


if __name__ == "__main__":
    main()

