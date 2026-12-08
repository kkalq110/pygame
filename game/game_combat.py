"""Character attacks, target physics and damage for PickaxeGame.

GameCombatMixin uses the existing game state and skill controllers. Public
PickaxeGame methods, properties, timings and collision math stay unchanged.
"""
from __future__ import annotations

import math

from panda3d.core import Point3, Vec2, Vec3
from game_config import (
    ANIMATION_RATES, ATTACK_IMPACT_START, ATTACK_IMPACT_END, GRAVITY,
    JUMP_SPEED, PLAYER_HEIGHT,
)
from skill_combat import UPPERCUT_COSTS
from skill_uppercut import (
    SKILL_DURATION, LAUNCH_TIME, RISE_HEIGHT_RATIO, IMPACT_WINDOW, launch_velocity,
)
from game_world import surface_height
from story_unlocks import is_unlocked


class GameCombatMixin:
    """Damage, attack phases and training-target motion on the game state."""

    def _update_dummies(self, dt):
        for node, age in self.damage_numbers[:]:
            self.damage_numbers.remove((node, age))
            age += dt
            if age >= 0.85:
                node.removeNode()
            else:
                node.setZ(node.getZ() + dt * 0.65)
                node.setColorScale(1, 1, 1, 1 - age / 0.85)
                self.damage_numbers.append((node, age))
        for index, dummy in enumerate(self.dummies):
            if dummy.get('health', 1) <= 0:
                continue
            self._update_target_motion(dummy, dt)
            position = dummy['root'].getPos(self.render)
            if (self.attack_name != 'Uppercut' and self.attack_hitbox_active
                    and index not in self.hit_targets):
                center = self.attack_hitbox.getPos(self.render)
                half = self.weapon_hitbox_size * 0.5
                low, high = self.target_bounds(dummy)
                if self._weapon_overlaps_box(low, high):
                    self.hit_targets.add(index)
                    self.deal_damage(dummy, self.equipment.attack_damage, source='melee')
                    if dummy['health'] <= 0:
                        continue
            dummy['cooldown'] = max(0.0, dummy['cooldown'] - dt)
            distance = Vec2(self.player_x - position.x, self.player_y - position.y).length()
            width, depth, height = dummy.get('bounds_size', (1.5, .5, 2.2))
            touching = (abs(self.player_x-position.x) < width/2+.30 and
                        abs(self.player_y-position.y) < depth/2+.30) if 'monster' in dummy else distance < 1.7
            monster = dummy.get('monster')
            damage = dummy.get('contact_damage', 10) if touching else None
            strike_damage = dummy.get('strike_damage')
            if (strike_damage is not None and dummy.get('strike_active')
                    and distance <= dummy['contact_range']):
                forward = monster['visual'].node.getQuat(self.render).xform(Vec3(0, -1, 0))
                toward_player = Vec2(self.player_x - position.x, self.player_y - position.y)
                if toward_player.dot(Vec2(forward.x, forward.y)) >= distance * .75:
                    damage = strike_damage
            if (dummy['hostile'] and damage is not None
                    and position.z < self.player_z + PLAYER_HEIGHT and position.z + height > self.player_z
                    and dummy['cooldown'] == 0
                    and not self.charge.owns_animation and not self.charge.invulnerable
                    and self.invulnerable_remaining <= 0
                    and self.receive_damage(damage)):
                self.god_skill.cancel()
                dummy['cooldown'] = dummy.get('contact_cooldown',1.5)
                name = 'Hit_Ground' if self.grounded else 'Hit_Air'
                self.attacking = False
                self.uppercut_effect.stop()
                self._set_attack_hitbox(False)
                control = self.actor.getAnimControl(name)
                self.hurt_remaining = (control.getNumFrames() - 1) / (control.getFrameRate() * ANIMATION_RATES[name])
                self.velocity_x = self.velocity_y = 0
                if not self.grounded:
                    away = Vec2(self.player_x - position.x, self.player_y - position.y)
                    if away.lengthSquared() < 0.001:
                        backward = self.player_root.getQuat(self.render).xform(Vec3(0, 1, 0))
                        away = Vec2(backward.x, backward.y)
                    away.normalize()
                    self.velocity_x, self.velocity_y = away.x * 3.0, away.y * 3.0
                    self.velocity_z = 4.0
                self._play_animation(name, restart=True)
                if monster is not None:
                    self.invulnerable_remaining = .45

    def launch_target(self, target, speed=8., *, ceiling=None):
        """Give an enemy an upward impulse without multiplying its velocity."""
        if target.get('health', 1) <= 0 or target.get('npc_combat') or target.get('breakable'):
            return False
        target.setdefault('floor_z', target['root'].getZ(self.render))
        velocity = Vec3(target.get('velocity', Vec3(0)))
        velocity.z = max(0., float(speed))
        target['velocity'] = velocity
        target['grounded'] = False
        target['launch_ceiling'] = ceiling
        return True

    def _update_target_motion(self, target, dt):
        """Horizontal recoil fades; vertical launch uses gravity and map floors."""
        dt = max(0., dt)
        if dt <= 0 or target.get('npc_combat') or target.get('breakable'):
            return
        root = target['root']
        old = Vec3(root.getPos(self.render))
        velocity = Vec3(target.get('velocity', Vec3(0)))
        decay = math.exp(-8*dt)
        position = old + Vec3(velocity.x, velocity.y, 0) * ((1-decay)/8)
        velocity.x *= decay
        velocity.y *= decay
        width, depth, height = target.get('bounds_size', (1.5, .5, 2.2))
        monster = target.get('monster')
        if monster and monster['spec'].locomotion == 'fly':
            # The flyer controller owns altitude; keep horizontal recoil and
            # the unconsumed launch impulse without applying gravity twice.
            target['velocity'] = velocity
            root.setPos(self.render, position)
            return
        platforms = [p for p in getattr(self, 'platforms', ())
                     if abs(position.x-p.x) <= p.width/2+width/2
                     and abs(position.y-p.y) <= p.depth/2+depth/2]
        # Use actual map support instead of the old launch altitude, otherwise
        # a target stepping off a raised block would hover at that height.
        floors = [surface_height(p,position.x,position.y) for p in platforms]
        if not getattr(self, 'platforms', ()):
            floors = [target.get('floor_z', min(0., old.z))]
        supported = any(abs(old.z-floor) <= .035 for floor in floors)
        airborne = not target.get('grounded', supported) or not supported or velocity.z > 0
        if airborne:
            position.z = old.z + velocity.z*dt - .5*GRAVITY*dt*dt
            velocity.z -= GRAVITY*dt
            ceiling = target.get('launch_ceiling')
            if ceiling is not None and position.z > ceiling:
                position.z = ceiling
                velocity.z = min(0., velocity.z)
            if position.z > old.z:
                ceilings = [p.bottom-height for p in platforms
                            if old.z+height <= p.bottom and position.z+height >= p.bottom]
                if ceilings:
                    position.z = min(ceilings)
                    velocity.z = min(0., velocity.z)
            landings = [floor for floor in floors if old.z >= floor-.035 and position.z <= floor]
            if velocity.z <= 0 and landings:
                position.z = max(landings)
                velocity.z = 0
                airborne = False
                target.pop('launch_ceiling', None)
        else:
            position.z = min(floors, key=lambda floor: abs(old.z-floor))
            velocity.z = 0
        target['grounded'] = not airborne
        target['velocity'] = velocity
        root.setPos(self.render, position)

    @property
    def max_health(self):
        return max(1, self.base_max_health + self.equipment.max_health_bonus)

    @property
    def combat_targets(self):
        return tuple(target for target in self.dummies if target.get('health', 1) > 0)

    def target_bounds(self, target):
        position = target['root'].getPos(self.render)
        width, depth, height = target.get('bounds_size', (1.5, .5, 2.2))
        return position+Vec3(-width/2,-depth/2,0), position+Vec3(width/2,depth/2,height)

    def spend_health(self, amount):
        amount = max(0., float(amount))
        self.health = max(0., min(self.health, self.max_health))
        if self.health <= amount:
            self.show_notice('스킬을 사용할 체력이 부족합니다.')
            return False
        self.health -= amount
        return True

    def receive_raw_damage(self, amount):
        actual = min(max(0., float(amount)), max(0., self.health))
        self.health -= actual
        return actual

    def reset_training_targets(self):
        for target in self.dummies:
            if target.get('npc_combat'):
                continue
            target['health'] = target['max_health']
            target['damage'] = 0
            target['velocity'] = Vec3(0)
            target['grounded'] = True
            target.pop('launch_ceiling', None)
            home = target.get('home_position', Vec3(0,0,target.get('floor_z',0)))
            target['root'].setZ(self.render, home.z)
            if 'monster' in target:
                target['root'].setPos(self.render, home)
                target['root'].show()
            target['root'].clearColorScale()
            if target.get('health_label') is not None:
                target['health_label'].node().setText(f"HP {target['health']:g}")

    def add_camera_shake(self, strength=.025, duration=.18, frequency=28):
        self.camera_feedback.add_shake(strength, duration, frequency)

    def receive_damage(self, amount, *, lethal=False):
        """Contact hazards/enemies respect slash phasing and airborne recoil."""
        if self.health <= 0 or self.charge.phase_through_entities or self.charge.invulnerable or self.invulnerable_remaining > 0:
            return False
        damage = self.health if lethal else max(0, amount - self.equipment.defense)
        return self.receive_raw_damage(damage) > 0

    def deal_damage(self, dummy, amount, source='melee', knockback_origin=None, attack_type=None):
        if dummy.get('dead'):
            return 0.
        if 'breakable' in dummy:
            return self.reference_world.damage_breakable(dummy, amount)
        amount = max(0, float(amount))
        remaining = max(0., float(dummy.setdefault('health', 10000.)))
        amount = min(amount, remaining)
        if amount <= 0:
            return 0.
        dummy['health'] = remaining-amount
        dummy['damage'] = dummy.get('damage', 0.) + amount
        if dummy.get('npc_combat') and dummy['health'] > 0 and hasattr(self, 'npc_system'):
            from npcs import on_enemy_damaged
            on_enemy_damaged(self, dummy)
        from combat_fx import hit as spawn_hit_fx
        spawn_hit_fx(self, dummy, seed=int(getattr(self, 'game_time', 0.) * 1000) + int(dummy['damage']))
        if dummy.get('health_label') is not None:
            dummy['health_label'].node().setText(f"HP {dummy['health']:g}")
        if hasattr(self,'enemy_health_bar') and ('monster' in dummy or dummy.get('npc_combat')):
            self.enemy_health_bar.on_damage(dummy)
        if dummy['health'] <= 0:
            dummy['root'].setColorScale(.35,.35,.35,1)
            from combat_fx import death as spawn_death_fx
            spawn_death_fx(self, dummy, seed=int(getattr(self, 'game_time', 0.) * 1000) + int(dummy['damage']))
            if 'monster' in dummy:
                from monsters.gold_drops import drop_on_defeat
                from monsters.projectiles import clear_owner_projectiles

                clear_owner_projectiles(self, dummy)
                drop_on_defeat(self, dummy)
            if hasattr(self,'npc_system'):
                from npcs import on_enemy_defeated
                on_enemy_defeated(self,dummy)
            world=getattr(self,'reference_world',None)
            if world is not None:world.on_target_defeated(dummy)
        number = self._world_text(dummy['root'], f'{amount:g}', dummy.get('bounds_size', (0,0,2.4))[2]+.45, (1, .85, .1, 1))
        self.damage_numbers.append((number, 0.0))
        self.add_camera_shake(.012, .12)
        if hasattr(self, 'audio'):
            self.audio.hit(attack_type or self.equipment.attack_type)
        # Test dummies are anchored; expose knockback for later mobile enemies.
        origin = Vec3(knockback_origin) if knockback_origin is not None else Vec3(self.player_x, self.player_y, self.player_z)
        away = dummy['root'].getPos(self.render) - origin
        away.z = 0
        if away.lengthSquared() > 1e-6:
            away.normalize()
        dummy['last_knockback'] = away * (2.0 * self.equipment.knockback_multiplier)
        dummy['velocity'] = dummy.get('velocity', Vec3(0)) + dummy['last_knockback']
        dummy['last_source'] = source
        return amount

    def apply_doppelganger_hit(self, snapshot, hit_targets):
        position = Vec3(*snapshot['position'])
        heading = math.radians(snapshot['heading'])
        local = Vec3(*snapshot['center_local'])
        center = position + Vec3(math.cos(heading)*local.x-math.sin(heading)*local.y,
                                 math.sin(heading)*local.x+math.cos(heading)*local.y, local.z)
        for index, dummy in enumerate(self.dummies):
            if index in hit_targets or dummy.get('health', 1) <= 0:
                continue
            low, high = self.target_bounds(dummy)
            if self._oriented_box_overlaps(center, Vec3(*snapshot['half']), snapshot['heading'],
                                           low, high):
                hit_targets.add(index)
                self.deal_damage(dummy, snapshot['damage'], source='doppelganger',
                                 knockback_origin=position, attack_type=snapshot['attack_type'])

    def apply_doppelganger_skill_hit(self, pulse):
        self.skill_combat.apply_uppercut_pulse(pulse, clone=True)

    def _update_skill_damage(self, dt):
        self.skill_combat.update(dt)

    def _face_nearby_attack_target(self):
        world = getattr(self, 'reference_world', None)
        targets = getattr(self, 'monsters', ())
        origin = Vec3(self.player_x, self.player_y, self.player_z + .95)
        weapon = self.equipment.weapon_id
        reach = .95
        if weapon is not None:
            length = self.equipment.weapons[weapon]['length_m']
            reach = max(1.25, min(2.7, length + .4))
        best = None
        for target in targets:
            if target.get('health', 0) <= 0:
                continue
            low, high = self.target_bounds(target)
            if high.z < self.player_z - .15 or low.z > self.player_z + PLAYER_HEIGHT + .2:
                continue
            x = min(max(origin.x, low.x), high.x)
            y = min(max(origin.y, low.y), high.y)
            distance_sq = (x - origin.x)**2 + (y - origin.y)**2
            if distance_sq > reach**2:
                continue
            center = (low + high) * .5
            offset = Vec2(center.x - origin.x, center.y - origin.y)
            if offset.lengthSquared() < .0001:
                continue
            score = (distance_sq, offset.lengthSquared())
            if best is not None and score >= best[0]:
                continue
            if world is not None:
                end = Vec3(center.x, center.y, min(max(origin.z, low.z + .25), high.z - .04))
                if (world.clip_camera(origin, end) - end).lengthSquared() > .04:
                    continue
            best = (score, offset)
        if best is not None:
            offset = best[1]
            self.facing_heading = (180. - math.degrees(math.atan2(offset.x, offset.y))) % 360.
            self.player_root.setH(self.facing_heading)

    def _start_attack(self) -> None:
        if self.health <= 0 or self.charge.owns_animation or self.god_skill.active:
            return
        if self.hurt_remaining > 0 or (self.attacking and self.attack_name == "Uppercut"):
            return
        self.tools.detach();self.tools.jump_push_remaining=0
        self._face_nearby_attack_target()
        self.hit_targets.clear()
        name = "Attack" if self.grounded else "Attack_Air"
        self.attacking = True
        self.attack_name = name
        self.attack_elapsed = 0.0
        self._pending_attack_finish = None
        self.attack_count += 1
        if name == "Attack":
            self.velocity_x = self.velocity_y = 0.0
        control = self.actor.getAnimControl(name)
        self.attack_duration = ((max(2, control.getNumFrames()) - 1) / (control.getFrameRate() * self.equipment.attack_rate)
                                if control else 0.35)
        if name == 'Attack':
            source_period = getattr(self.equipment,'ground_attack_seconds',None)
            if source_period is not None:
                self.attack_duration = source_period
        self._play_animation(name, restart=True)

    def _start_uppercut(self) -> None:
        if not is_unlocked(self, 'uppercut') or self.inventory.visible:return
        if self.hurt_remaining > 0 or self.attacking or self.charge.owns_animation or self.god_skill.active:
            return
        if not self.grounded and self.uppercut_uses_before_landing >= self.uppercut_use_limit:
            return
        if not self.spend_health(UPPERCUT_COSTS[self.equipment.weapon_id]):
            return
        self._face_nearby_attack_target()
        self.tools.detach();self.tools.jump_push_remaining=0
        self.charge.cancel_for_other_skill()
        self.uppercut_uses_before_landing = (1 if self.grounded
                                             else self.uppercut_uses_before_landing + 1)
        self.hit_targets.clear()
        self.attack_count += 1
        self.attacking = True
        self.attack_name = "Uppercut"
        self.uppercut_animation_name = 'Uppercut' if self.grounded else 'UppercutAir'
        self.attack_elapsed = 0.0
        self.attack_duration = SKILL_DURATION
        self.uppercut_launched = False
        self.velocity_x = self.velocity_y = 0.0
        if not self.grounded:
            self.velocity_z = 0.0
        self.uppercut_effect.start()
        self._play_animation(self.uppercut_animation_name, restart=True)
        self.skill_combat.start_uppercut()

    def _update_attack(self, dt: float) -> None:
        if self.god_skill.active:
            self.god_skill.update(dt)
            return
        if not self.attacking:
            self._set_attack_hitbox(False)
            return
        self.attack_elapsed += dt
        if self.attack_name == "Uppercut" and not self.uppercut_launched and self.attack_elapsed >= LAUNCH_TIME:
            self.uppercut_launched = True
            self.grounded = False
            self.velocity_z = launch_velocity(JUMP_SPEED, GRAVITY)
            self.uppercut_ceiling = self.player_z + RISE_HEIGHT_RATIO * JUMP_SPEED**2 / (2 * GRAVITY)
            self.add_camera_shake(.065, .18)
            forward = self.player_root.getQuat(self.render).xform(Vec3(0, -1, 0))
            self.velocity_x, self.velocity_y = forward.x * 1.1, forward.y * 1.1
        progress = self.attack_elapsed / max(self.attack_duration, 0.001)
        animation_name = self.uppercut_animation_name if self.attack_name == 'Uppercut' else self.attack_name
        control = self.actor.getAnimControl(animation_name)
        if control:
            final_frame = max(0, control.getNumFrames() - 2)
            frame = int(self.attack_elapsed * 120) if self.attack_name == "Uppercut" else int(progress * (final_frame + 1))
            self.actor.pose(animation_name, min(final_frame, frame))
        previous_elapsed = max(0, self.attack_elapsed - dt)
        begin, end = IMPACT_WINDOW if self.attack_name == 'Uppercut' else (
            self.attack_duration * ATTACK_IMPACT_START, self.attack_duration * ATTACK_IMPACT_END)
        self._set_attack_hitbox(self.attack_elapsed >= begin and previous_elapsed <= end)
        if self.attack_elapsed + 1e-9 >= self.attack_duration:
            # Finish after this frame's collision checks. Short attacks can
            # cross the entire hit window in one update; clearing it here
            # silently lost the last hit. Preserve time beyond the boundary.
            self._pending_attack_finish = (self.attack_count, self.attack_name,
                                           max(0., self.attack_elapsed-self.attack_duration))

    def _finish_completed_attack(self):
        pending = getattr(self, '_pending_attack_finish', None)
        self._pending_attack_finish = None
        if pending is None or not self.attacking:
            return
        count, name, overflow = pending
        if count != self.attack_count or name != self.attack_name:
            return
        self._set_attack_hitbox(False)
        self.attacking = False
        if self.attack_held:
            self._start_attack()
            if self.attacking:
                self.attack_elapsed = overflow if name in {'Attack','Attack_Air'} else 0.

    def _place_weapon_hitbox(self) -> None:
        if not self.attack_hitbox_active or self.weapon_node.isEmpty():
            return
        self.actor.update(force=True)
        bounds = self.equipment.hitbox_bounds(self.player_root)
        if bounds:
            low, high = bounds
            low = Point3(low)
            high = Point3(high)
            # The down-strike sweeps the weapon vertically above the player,
            # but never widens its horizontal reach or the hammer's handle.
            low.z = min(low.z, .05)
            high.z = max(high.z, PLAYER_HEIGHT + .22)
            size = high - low
            if max(size) < 0.01:
                self._set_attack_hitbox(False)
                return
            self.attack_hitbox.setPos((low + high) * 0.5)
            self._resize_weapon_hitbox(Vec3(*(max(0.03, v) for v in size)))
        else:
            self._set_attack_hitbox(False)

    def _set_attack_hitbox(self, enabled: bool) -> None:
        # CollisionNode.show() also renders Panda's blue debug solid. Keep
        # hit detection independent from rendering, including clone snapshots.
        self.attack_hitbox_active=bool(enabled)
        self.attack_hitbox.hide();self.hitbox_visual.hide()

    def _weapon_overlaps_box(self, low, high):
        # Separating-axis test: the weapon box rotates with the player; dummy
        # bounds remain world-aligned. Test both boxes' horizontal axes.
        center = self.attack_hitbox.getPos(self.render)
        half = self.weapon_hitbox_size * 0.5
        return self._oriented_box_overlaps(center, half, self.attack_hitbox.getH(self.render), low, high)

    @staticmethod
    def _oriented_box_overlaps(center, half, heading, low, high):
        other_center, other_half = (low + high) * 0.5, (high - low) * 0.5
        if abs(center.z - other_center.z) > half.z + other_half.z:
            return False
        angle = math.radians(heading)
        x_axis = Vec3(math.cos(angle), math.sin(angle), 0)
        y_axis = Vec3(-math.sin(angle), math.cos(angle), 0)
        delta = other_center - center
        for axis in (x_axis, y_axis, Vec3(1, 0, 0), Vec3(0, 1, 0)):
            radius = half.x * abs(axis.dot(x_axis)) + half.y * abs(axis.dot(y_axis))
            other_radius = other_half.x * abs(axis.x) + other_half.y * abs(axis.y)
            if abs(delta.dot(axis)) > radius + other_radius:
                return False
        return True
