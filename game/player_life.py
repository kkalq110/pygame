"""Player knockout, its visual pose, and the explicit return home."""
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import Vec3

from building_geometry import to_world
from game_config import GRAVITY, PLAYER_RADIUS


class PlayerLife:
    def __init__(self, game):
        self.game = game
        self.practice_spawn = (game.player_x, game.player_y, game.player_z)
        self.prompt = OnscreenText(parent=game.hud, text='E  부활', pos=(0, -.61), scale=.058,
                                   font=game.npc_system['font'], fg=(1, 1, 1, 1), shadow=(0, 0, 0, 1), mayChange=True)
        self.actor = None
        self.reset()

    def reset(self):
        if self.actor is not None:
            self.actor.setP(self.original_pitch)
            self.actor.setZ(self.original_height)
            self.actor.show()
        self.actor = None
        self.active = False
        self.ready = False
        self.below_world = False
        self.revive_requested = False
        self.elapsed = 0.
        self.prompt.hide()

    def needs_knockout(self):
        if self.active:
            return True
        game = self.game
        fell = game.player_z < min(platform.bottom for platform in game.platforms) - 15.
        if game.health > 0 and not fell:
            return False
        self.begin(fell)
        return True

    def begin(self, fell=False):
        if self.active:
            return
        game = self.game
        self.active = True
        self.fall_limit = min(platform.bottom for platform in game.platforms) - 15.
        self.below_world = fell
        game.health = 0.
        game.show_notice('쓰러졌습니다.')
        sound = getattr(getattr(game, 'audio', None), 'knockout', None)
        if sound is not None:
            sound()
        game.options.hide()
        game.story_flow.release_inputs()
        game.story_flow.intro.cancel()
        if game.reference_world is not None:
            nav = game.reference_world.navigation
            if nav is not None and nav.transition is not None:nav.cancel_transition()
        game.shop_controller.close()
        if game.inventory.visible:
            game.inventory.toggle()
        game.npc_system['dialogue'].close()
        game.god_skill.cancel()
        game.charge.cancel_for_other_skill()
        game.doppelganger.stop()
        game.uppercut_effect.stop()
        game.skill_combat.reset()
        game.tools.detach()
        game.tools.jump_push_remaining = 0.
        game.tools.set_light(False)
        game.attacking = False
        game.attack_name = ''
        game._pending_attack_finish = None
        game.hurt_remaining = 0.
        game._set_attack_hitbox(False)
        game.enemy_health_bar.clear()
        self.actor = game.actor
        self.original_pitch = self.actor.getP()
        self.original_height = self.actor.getZ()
        self.actor.stop()
        game.current_animation = 'Knockout'

        backward = game.player_root.getQuat(game.render).xform(Vec3(0, 1, 0))
        game.velocity_x = 0. if fell else backward.x * 6.5
        game.velocity_y = 0. if fell else backward.y * 6.5
        game.velocity_z = 0. if fell else 4.8
        game.grounded = False
        game.player_root.setPos(game.player_x, game.player_y, game.player_z)
        if fell:
            # Keep the view on the edge of the level instead of following the
            # character down through the bottom of the rendered terrain.
            self.actor.hide()
        self.prompt.setText('E  부활')

    def request_revive(self):
        if not self.needs_knockout():
            return False
        self.revive_requested = True
        if self.ready:
            self.revive()
        return True

    def update(self, dt):
        if self.ready:
            return
        game = self.game
        self.elapsed += dt
        world = game.reference_world
        if not self.below_world:
            previous = Vec3(game.player_x, game.player_y, game.player_z)
            if game.grounded:
                friction = max(0., 1. - 13. * dt)
                game.velocity_x *= friction
                game.velocity_y *= friction
            else:
                game.velocity_z -= GRAVITY * dt
            game.player_x += game.velocity_x * dt
            game.player_y += game.velocity_y * dt
            game.player_z += game.velocity_z * dt
            if world is not None:
                world.constrain_terrain_motion(previous)
                world.follow_ground(previous)
                bounds = world.current.get('play_bounds')
                if bounds:
                    left, right, near, far = bounds
                    game.player_x = max(left + PLAYER_RADIUS, min(right - PLAYER_RADIUS, game.player_x))
                    game.player_y = max(near + PLAYER_RADIUS, min(far - PLAYER_RADIUS, game.player_y))
            game._resolve_solid_sides(previous)
            game._resolve_platforms(previous.z)
            game.player_root.setPos(game.player_x, game.player_y, game.player_z)
            if game.player_z < self.fall_limit:
                self.below_world = True
                self.actor.hide()

        progress = min(1., self.elapsed / .52)
        lean = progress * progress * (3. - 2. * progress)
        self.actor.setP(self.original_pitch - 88. * lean)
        self.actor.setZ(self.original_height + .18 * lean)
        reaction = self.actor.getAnimControl('Hit_Ground')
        if reaction is not None:
            # The existing air hit ends curled with the knees above the body.
            # Use the early extended ground hit poses for a clean back landing.
            self.actor.pose('Hit_Ground', min(reaction.getNumFrames() - 1, 1 + int(2. * progress)))
        if progress >= 1. and (game.grounded or self.below_world):
            game.velocity_x = game.velocity_y = game.velocity_z = 0.
            self.ready = True
            self.prompt.show()
            if self.revive_requested:
                self.revive()

    def revive(self):
        game = self.game
        world = game.reference_world
        e_still_held = game.tools.e_held
        try:
            if world is not None:
                on_first_island = (game.story_started and game.story_flow.intro.stage < 4
                                   and game.region_id in ('intro_house', 'home_village', 'd1', 'd2', 'd3'))
                checkpoint = None if on_first_island else game.story_flow.respawn_checkpoint()
                if checkpoint is not None:
                    region, position, heading = checkpoint
                else:
                    region, room_id = ('intro_house', 'rescuer_home') if on_first_island else ('village', 'storage')
                    home = next(room for room in world.definitions[region]['buildings'] if room['id'] == room_id)
                    position = world.definitions[region]['spawn'] if on_first_island else to_world(home, (0., .62, .17))
                    heading = home.get('heading', 0.)
                world.load(region)
            else:
                position = self.practice_spawn
        except (OSError, ValueError, KeyError, RuntimeError, StopIteration):
            self.revive_requested = False
            self.prompt.setText('집을 불러오지 못했습니다.  E  다시 시도')
            return

        self.reset()
        game.actor.show()
        game.player_x, game.player_y, game.player_z = position
        game.player_root.setPos(*position)
        game.health = game.max_health
        if world is not None:
            game.camera_yaw = heading
            game.facing_heading = (game.camera_yaw + 180.) % 360.
            game.player_root.setH(game.facing_heading)
            world.buildings.update()
        game.velocity_x = game.velocity_y = game.velocity_z = 0.
        game.grounded = False
        game.jumps_since_ground = 0
        game.uppercut_uses_before_landing = 0
        game.invulnerable_remaining = 1.75
        # The revival press must also stay consumed while the player holds E.
        game.tools.e_held = game.tools.e_consumed = e_still_held
        game.camera_base_position = None
        game._play_animation('Idle', restart=True)
        game.health_bar.update()
        game._update_camera(1.)
