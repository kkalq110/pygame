"""Pure monster state machines: idle -> approach -> windup -> attack -> recover, plus hit / dead.

No Panda3D import so the logic is unit-testable. The controller turns an
``Intent`` into node motion. Timings come from balance.json runtime values;
see Spec.status() for which ones are original measurements.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .species import (
    AUREOLE_KEEPER, CULT_BOSS, CULT_WRAITH, LAKE_MERMAID_QUEEN, LAKE_MORAY, LEAP_ATTACKERS,
    MINE_BOSS, MINE_WRAITH, SEOKCHEONHONG, VORPAL_RABBIT,
)

STATES = ('idle', 'approach', 'windup', 'attack', 'recover', 'retreat', 'hit', 'dead')
# Stable animation (Blender action) names; also used by procedural fallback.
ANIMS = ('Idle', 'Move', 'Windup', 'Attack', 'Hit', 'Death')
PLAYER_RADIUS = .3      # game_config.PLAYER_RADIUS; body-overlap guard only, not balance
GROUND_WALKERS = ('run', 'walk')
TOUCH_ONLY = frozenset(('flower_hopper', 'flower_man', 'quadruped_wolf', 'mushroom_hopper', CULT_WRAITH, MINE_WRAITH))


@dataclass
class Context:
    position: tuple          # (x, y, z) of the monster root (feet / body bottom)
    player: tuple            # (x, y, z) of the player root (feet)
    floor_z: float           # supporting floor under the monster (world plugin)
    grounded: bool
    health: float
    in_attack_range: bool | None = None   # world plugin may decide; None -> distance rule
    player_attacking: bool = False


@dataclass(frozen=True)
class AreaAttack:
    kind: str
    center: tuple[float, float, float]
    radius: float
    damage: float
    clearance: float
    windup: float
    recover: float
    ignores_defense: bool = False


@dataclass
class Intent:
    move: tuple = (0., 0.)       # horizontal velocity m/s, integrated by the controller
    vz: float | None = None      # ground monsters: start a hop with this vertical speed
    target_z: float | None = None  # flyers: altitude to approach this frame
    vertical_speed: float = 0.   # flyers: max m/s toward target_z
    face: tuple | None = None    # horizontal direction to face
    hostile: bool = False        # contact damage window (core hostile contract)
    anim: str = 'Idle'
    loop: bool = True
    event: str | None = None     # 'death', 'despawn', 'revive', 'hit', 'attack_start'
    area_attack: AreaAttack | None = None
    projectile_angles: tuple[float, ...] = ()
    projectile_profile: str | None = None
    gust_speed: float = 0.


def _toward(src, dst):
    dx, dy = dst[0]-src[0], dst[1]-src[1]
    d = math.hypot(dx, dy)
    return (dx/d, dy/d, d) if d > 1e-6 else (0., 0., 0.)


class Brain:
    def __init__(self, spec, phase=0.):
        self.spec = spec
        self.state = 'idle'
        self.timer = 0.
        self.clock = phase            # desynchronises hover bob / hop timing between instances
        self.hop_cooldown = phase % max(.05, self._get('hop_interval', 1.))
        self.last_health = None
        self.lunge = (0., 0.)
        self.dive_target = None
        self.despawned = False
        self.area_turn = 0
        self.area_attack = None

    def _get(self, key, default=0.):
        try:
            return self.spec[key]
        except KeyError:
            return default

    def stop_distance(self):
        return self._get('body_radius', .4) + PLAYER_RADIUS

    def _enter(self, state, timer=0.):
        self.state, self.timer = state, timer

    def update(self, dt, ctx):
        dt = max(0., float(dt))
        self.clock += dt
        spec = self.spec
        if ctx.health <= 0:
            if self.state != 'dead':
                self._enter('dead')
                self.despawned = False
                self.last_health = ctx.health
                return Intent(anim='Death', loop=False, event='death')
            self.timer += dt
            if not self.despawned and self.timer >= self._get('death_burst', .3):
                self.despawned = True
                return Intent(anim='Death', loop=False, event='despawn')
            return Intent(anim='Death', loop=False)
        event = None
        if self.state == 'dead':                 # health restored (e.g. reset_training_targets)
            self._enter('idle')
            self.despawned = False
            self.area_turn = 0
            self.area_attack = None
            event = 'revive'
        elif self.last_health is not None and ctx.health < self.last_health - 1e-9:
            event = 'hit'
            if self._get('hit_stun', .25) > 0:      # 0 = super armour (boss keeps attacking under hits)
                self._enter('hit', self._get('hit_stun', .25))
        self.last_health = ctx.health

        if spec.species=='intro_zombie':
            # Original d3 AS2: walk at .5 px/frame, update pursuit direction
            # every 120 frames, damage on contact (no invented attack window).
            self.timer=max(0.,self.timer-dt)
            if self.state=='hit' and self.timer>0:
                return Intent(anim='Hit',loop=False,event=event)
            self._enter('approach')
            self.retarget=getattr(self,'retarget',0.)-dt
            if self.retarget<=0:
                self.retarget=2.
                self.walk_direction=_toward(ctx.position,ctx.player)[:2]
            direction=getattr(self,'walk_direction',(-1.,0.))
            distance=math.hypot(ctx.player[0]-ctx.position[0],ctx.player[1]-ctx.position[1])
            speed=spec['run_speed'] if distance>.45 else 0.
            return Intent(move=(direction[0]*speed,direction[1]*speed),face=direction,
                          hostile=True,anim='Move' if speed else 'Idle',event=event)

        fx, fy, dist = _toward(ctx.position, ctx.player)
        face = (fx, fy) if dist > 1e-6 else None
        fly = spec.locomotion == 'fly'
        hover = ctx.floor_z + self._get('hover_height', 0.) + .18*math.sin(self.clock*3.1) if fly else None
        in_range = ctx.in_attack_range if ctx.in_attack_range is not None else dist <= self._get('attack_range', 1.)

        if spec.species == AUREOLE_KEEPER:
            return self._update_aureole(dt, ctx, face, in_range, event)

        if self.state == 'hit':
            self.timer -= dt
            if self.timer <= 0:
                self._enter('approach')
            return Intent(face=face, anim='Hit', loop=False, event=event, target_z=hover,
                          vertical_speed=1.)

        if spec.species == VORPAL_RABBIT:
            return self._update_rabbit(dt, ctx, face, dist, event)
        if spec.species == SEOKCHEONHONG:
            return self._update_canyon_boss(dt, ctx, face, dist, hover, event)
        if spec.species == CULT_BOSS:
            return self._update_cult_boss(dt, ctx, face, dist, event)
        if spec.species in LEAP_ATTACKERS:
            return self._update_leap_attacker(dt, ctx, face, dist, event)
        if spec.species == LAKE_MERMAID_QUEEN:
            return self._update_lake_queen(dt, ctx, face, dist, hover, event)
        if spec.species == MINE_BOSS:
            return self._update_mine_boss(dt, face, dist, event)
        if spec.species == LAKE_MORAY:
            return self._update_moray(dt, ctx, face, dist, event)

        # Ranged creatures (the harpies and the stationary spore flower) use
        # one shared, explicit windup/fire/recover cycle.  This keeps firing
        # tied to the authored Attack animation instead of a timer in the
        # renderer/controller that could shoot while showing Idle.
        if spec.ranged:
            ranged = spec.ranged
            if self.state == 'idle':
                if dist > self._get('detect_range', 8.):
                    return Intent(anim='Idle', target_z=hover, vertical_speed=1.5, event=event)
                self._enter('approach')
                if not getattr(self, 'alerted', False):
                    self.alerted = True
                    event = event or 'alert'
            if self.state == 'approach':
                if dist > self._get('detect_range', 8.)*1.5:
                    self._enter('idle')
                    return Intent(anim='Idle', target_z=hover, vertical_speed=1.5, event=event)
                if dist <= self._get('attack_range', 10.):
                    windup = float(ranged.get('windup_s', self._get('windup', .5)))
                    self._enter('windup', windup)
                    return Intent(face=face, anim='Windup', loop=False, target_z=hover,
                                  vertical_speed=1., event=event)
                if spec.locomotion == 'fly':
                    speed = getattr(self, 'move_speed', self._get('fly_speed', 1.))
                    return Intent(move=(fx*speed, fy*speed), face=face, anim='Move',
                                  target_z=hover, vertical_speed=1.2, event=event)
                return Intent(face=face, anim='Idle', target_z=hover, event=event)
            if self.state == 'windup':
                self.timer -= dt
                if self.timer <= 1e-9:
                    period = getattr(self, 'ranged_period',
                                     sum(ranged.get('attack_period_s', (3.5, 3.5)))/2)
                    windup = float(ranged.get('windup_s', self._get('windup', .5)))
                    self._enter('recover', max(.12, period-windup))
                    return Intent(face=face, anim='Attack', loop=False, target_z=hover,
                                  event='attack_start')
                return Intent(face=face, anim='Windup', loop=False, target_z=hover,
                              vertical_speed=1., event=event)
            if self.state == 'recover':
                self.timer -= dt
                if self.timer <= 0:
                    self._enter('approach')
                return Intent(face=face, anim='Idle', target_z=hover,
                              vertical_speed=1.2 if fly else 0., event=event)
        if self.state == 'idle':
            if dist <= self._get('detect_range', 8.):
                self._enter('approach')
                if not getattr(self, 'alerted', False):
                    self.alerted = True                  # first sighting -> observed '!!' bubble (goblin)
                    event = event or 'alert'
            else:
                return Intent(anim='Idle', event=event, target_z=hover, vertical_speed=1.5)
        if self.state == 'approach':
            if dist > self._get('detect_range', 8.)*1.5:
                self._enter('idle')
                return Intent(anim='Idle', event=event, target_z=hover, vertical_speed=1.5)
            if spec.species not in TOUCH_ONLY and in_range and (ctx.grounded or fly):
                self._enter('windup', self._get('windup', .3))
                self.lunge = (fx, fy)
                return Intent(face=face, anim='Windup', loop=False, event=event, target_z=hover, vertical_speed=1.)
            return self._approach(dt, ctx, fx, fy, face, hover, event)
        if self.state == 'windup':
            self.timer -= dt
            if self.timer <= 0:
                self._enter('attack', self._get('active', .25))
                self.dive_target = (ctx.player[0], ctx.player[1], ctx.player[2]+.6)
                return Intent(face=self.lunge, hostile=True, anim='Attack', loop=False, event='attack_start')
            rise = hover + .35 if fly else None       # flyers pull up before the dive
            return Intent(face=face, anim='Windup', loop=False, event=event, target_z=rise, vertical_speed=1.2)
        if self.state == 'attack':
            self.timer -= dt
            intent = Intent(face=self.lunge, hostile=True, anim='Attack', loop=False, event=event)
            if fly and self.dive_target is not None:
                dx, dy, d = _toward(ctx.position, self.dive_target)
                speed = self._get('dive_speed', 5.)
                intent.move = (dx*speed, dy*speed) if d > self.stop_distance() else (0., 0.)
                intent.target_z, intent.vertical_speed = self.dive_target[2], speed
            elif spec.locomotion in GROUND_WALKERS and dist > self.stop_distance():
                speed = self._get('lunge_speed', 0.)
                intent.move = (self.lunge[0]*speed, self.lunge[1]*speed)
            if self.timer <= 0:
                self._enter('recover', self._get('recover', .5))
            return intent
        if self.state == 'recover':
            self.timer -= dt
            if self.timer <= 0:
                self._enter('approach')
            return Intent(face=face, anim='Idle', event=event, target_z=hover, vertical_speed=1.4)
        return Intent(event=event)

    def _update_rabbit(self, dt, ctx, face, distance, event):
        spec = self.spec
        just_attacked = ctx.player_attacking and not getattr(self, 'player_was_attacking', False)
        self.player_was_attacking = ctx.player_attacking
        self.timer -= dt
        if self.state == 'retreat':
            if self.timer <= 0:
                self._enter('approach')
            return Intent(move=self.lunge, face=face, anim='Move', event=event)
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
            self._enter('attack', spec['active'])
            return Intent(move=tuple(v*spec['lunge_speed'] for v in self.lunge), vz=spec['dash_vz'],
                          face=self.lunge, hostile=True, anim='Attack', loop=False, event='attack_start')
        if self.state == 'attack':
            if self.timer <= 0:
                self._enter('recover', spec['recover'])
                return Intent(face=self.lunge, anim='Idle', event=event)
            return Intent(move=tuple(v*spec['lunge_speed'] for v in self.lunge), face=self.lunge,
                          hostile=True, anim='Attack', loop=False, event=event)
        if self.state == 'recover' and self.timer > 0:
            return Intent(face=face, anim='Idle', event=event)
        if face is None or distance > spec['detect_range']:
            self._enter('idle')
            self.attack_wait = spec['dash_interval']
            return Intent(event=event)
        if ctx.grounded and just_attacked and distance <= spec['dodge_range']:
            self.lunge = tuple(-v*spec['lunge_speed']*.55 for v in face)
            self._enter('retreat', .4)
            return Intent(move=self.lunge, vz=spec['dodge_vz'], face=face, anim='Move', event=event)
        self.attack_wait = getattr(self, 'attack_wait', spec['dash_interval']) - dt
        if ctx.grounded and distance <= spec['attack_range'] and self.attack_wait <= 0:
            self.attack_wait = spec['dash_interval']
            self.lunge = face
            self._enter('windup', spec['windup'])
            return Intent(face=face, anim='Windup', loop=False, event=event)
        self._enter('approach')
        speed = getattr(self, 'move_speed', spec['run_speed']) if distance > self.stop_distance() else 0.
        return Intent(move=tuple(v*speed for v in face), face=face,
                      anim='Move' if speed else 'Idle', event=event)

    def _update_canyon_boss(self, dt, ctx, face, distance, hover, event):
        spec = self.spec
        self.timer -= dt
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=face, target_z=hover, anim='Windup', loop=False, event=event)
            self._enter('attack', spec['gust_duration'] if self.canyon_attack == 'gust' else spec['active'])
            self.attack_elapsed = 0.
            self.next_bolt = 0
            event = 'attack_start'
        if self.state == 'attack':
            if self.timer <= 0:
                self._enter('recover', spec['recover'])
                return Intent(face=face, target_z=hover, anim='Idle', event=event)
            self.attack_elapsed += dt
            intent = Intent(face=face, target_z=hover, anim='Attack', loop=False, event=event)
            if self.canyon_attack == 'fan':
                angles = (-7., 0., 7.)
                end = min(len(angles), int((self.attack_elapsed + 1e-9) / .05) + 1)
                intent.projectile_angles = angles[self.next_bolt:end]
                self.next_bolt = end
            elif self.canyon_attack == 'gust':
                intent.gust_speed = max(0., spec['gust_speed'] - max(0., self.attack_elapsed-.05)*9.)
            elif face is not None:
                speed = spec['dive_speed']
                intent.move = tuple(v*speed for v in face) if distance > self.stop_distance() else (0., 0.)
                intent.target_z = ctx.player[2] + .2
                intent.vertical_speed = speed
                intent.hostile = True
            return intent
        if self.state == 'recover' and self.timer > 0:
            return Intent(face=face, target_z=hover, anim='Idle', event=event)
        if face is None or distance > spec['detect_range']:
            self._enter('idle')
            self.attack_wait = spec['attack_interval']
            return Intent(target_z=hover, event=event)
        self.attack_wait = getattr(self, 'attack_wait', spec['attack_interval']) - dt
        if self.attack_wait <= 0:
            self.attack_wait = spec['attack_interval']
            self.attack_number = getattr(self, 'attack_number', 0) + 1
            if self.attack_number % 5 == 0:
                self.canyon_attack = 'gust'
            else:
                self.canyon_attack = 'sweep' if distance <= spec['attack_range'] else 'fan'
            self._enter('windup', spec['windup'])
            return Intent(face=face, target_z=hover, anim='Windup', loop=False, event=event)
        self._enter('approach')
        if distance > spec['attack_range'] * 1.5:
            return self._approach(dt, ctx, *face, face, hover, event)
        return Intent(face=face, target_z=hover, anim='Idle', event=event)

    def _burst_shots(self, dt, spacing, count):
        self.attack_elapsed += dt
        due = min(count, int((self.attack_elapsed + 1e-9) / spacing) + 1)
        shots = (0.,) * (due - self.next_bolt)
        self.next_bolt = due
        return shots

    def _update_cult_boss(self, dt, ctx, face, distance, event):
        spec = self.spec
        self.timer -= dt
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
            special = self.attack_style == 'special'
            window = spec['special_spacing']*2 + .1 if special else spec['active']
            self._enter('attack', window)
            self.attack_elapsed = 0.
            self.next_bolt = 0
            event = 'attack_start'
        if self.state == 'attack':
            if self.timer <= 0:
                self._enter('recover', spec['recover'])
                return Intent(face=face, event=event)
            intent = Intent(face=self.lunge, anim='Attack', loop=False, event=event)
            if self.attack_style == 'sweep':
                intent.hostile = True
                if distance > self.stop_distance():
                    intent.move = tuple(component*spec['lunge_speed'] for component in self.lunge)
            elif self.attack_style == 'special':
                if event == 'attack_start':
                    intent.vz = spec['special_vz']
                intent.projectile_angles = self._burst_shots(dt, spec['special_spacing'], 3)
            elif event == 'attack_start':
                intent.projectile_angles = (0.,)
            return intent
        if self.state == 'recover' and (self.timer > 0 or not ctx.grounded):
            return Intent(face=face, event=event)
        if distance > spec['detect_range']:
            self._enter('idle')
            return Intent(event=event)

        self.attack_wait = getattr(self, 'attack_wait', spec['attack_interval']) - dt
        self.special_wait = getattr(self, 'special_wait', spec['special_interval']) - dt
        if ctx.grounded and (self.attack_wait <= 1e-9 or self.special_wait <= 1e-9):
            self.attack_wait = spec['attack_interval']
            self.lunge = face or self.lunge
            if self.special_wait <= 1e-9:
                self.special_wait = spec['special_interval']
                self.attack_style, windup = 'special', spec['special_windup']
            elif distance <= spec['attack_range']:
                self.attack_style, windup = 'sweep', spec['windup']
            else:
                self.attack_style, windup = 'bolt', spec['projectile_windup']
            self._enter('windup', windup)
            return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
        self._enter('approach')
        return self._approach(dt, ctx, *(face or (0., 0.)), face, None, event)

    def _update_leap_attacker(self, dt, ctx, face, distance, event):
        spec = self.spec
        speed = getattr(self, 'move_speed', spec['run_speed'])
        period = getattr(self, 'ranged_period', 3.)
        self.timer -= dt
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
            self._enter('attack', spec['active'])
            event = 'attack_start'
        if self.state == 'attack':
            if self.timer <= 0:
                self._enter('approach')
                self.attack_wait = period - spec['windup']
                return Intent(face=face, anim='Idle', event=event)
            leap_speed = speed * spec['leap_speed_multiplier']
            return Intent(move=tuple(component * leap_speed for component in self.lunge),
                          vz=spec['leap_vz'] if event == 'attack_start' else None,
                          face=self.lunge, hostile=True, anim='Attack', loop=False, event=event)
        if distance > spec['detect_range']:
            self._enter('idle')
            return Intent(event=event)
        self.attack_wait = getattr(self, 'attack_wait', period - spec['windup']) - dt
        if ctx.grounded and distance <= spec['attack_range'] and self.attack_wait <= 1e-9:
            self.lunge = face or self.lunge
            self._enter('windup', spec['windup'])
            return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
        self._enter('approach')
        return self._approach(dt, ctx, *(face or (0., 0.)), face, None, event)

    def _update_lake_queen(self, dt, ctx, face, distance, hover, event):
        spec = self.spec
        self.timer -= dt
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=face, target_z=hover, anim='Windup', loop=False, event=event)
            self._enter('attack', spec['active'])
            self.attack_elapsed = 0.
            self.next_bolt = 0
            event = 'attack_start'
        if self.state == 'attack':
            if self.timer <= 0:
                self._enter('recover', spec['recover'])
                return Intent(face=face, target_z=hover, event=event)
            intent = Intent(face=face, target_z=hover, anim='Attack', loop=False, event=event)
            if self.area_attack is not None:
                if event == 'attack_start':
                    intent.area_attack = self.area_attack
            else:
                intent.projectile_angles = self._burst_shots(dt, spec['burst_spacing'], 3)
            return intent
        if self.state == 'recover' and self.timer > 0:
            return Intent(face=face, target_z=hover, event=event)
        if distance > spec['detect_range']:
            self._enter('idle')
            return Intent(target_z=hover, event=event)
        period = getattr(self, 'ranged_period', 3.45)
        self.attack_wait = getattr(self, 'attack_wait', period) - dt
        if self.attack_wait <= 1e-9:
            self.attack_wait = period
            self._enter('windup', spec['windup'])
            self.area_attack = None
            if distance <= spec['wave_range']:
                self.area_attack = AreaAttack('aim', ctx.player, spec['wave_radius'], spec['wave_damage'],
                                              spec['wave_height'], spec['windup'], spec['recover'], ignores_defense=True)
                event = 'area_warning'
            return Intent(face=face, target_z=hover, anim='Windup', loop=False, event=event,
                          area_attack=self.area_attack)
        self._enter('approach')
        return self._approach(dt, ctx, *(face or (0., 0.)), face, hover, event)

    def _update_mine_boss(self, dt, face, distance, event):
        spec = self.spec
        self.timer -= dt
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
            self._enter('attack', spec['active'])
            return Intent(face=self.lunge, anim='Attack', loop=False, hostile=True, event='attack_start')
        if self.state == 'attack':
            if self.timer > 0:
                return Intent(face=self.lunge, anim='Attack', loop=False, hostile=True, event=event)
            self._enter('recover', spec['recover'])
        if self.state == 'recover' and self.timer > 0:
            return Intent(face=face, event=event)
        if distance > spec['detect_range']:
            return Intent(event=event)
        self.attack_wait = getattr(self, 'attack_wait', spec['attack_interval']) - dt
        if self.attack_wait > 1e-9:
            return Intent(face=face, event=event)
        self.attack_wait = spec['attack_interval']
        self.lunge = face or self.lunge
        if distance <= spec['attack_range']:
            self._enter('windup', spec['windup'])
            return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
        self._enter('recover', spec['hand_warning']+spec['hand_active'])
        return Intent(face=self.lunge, anim='Windup', loop=False, event='mine_hand_warning')

    def _update_moray(self, dt, ctx, face, distance, event):
        spec = self.spec
        self.timer -= dt
        if self.state == 'windup':
            if self.timer > 0:
                return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
            self._enter('attack', spec['active'])
            shots = (0.,)*self.moray_shots
            return Intent(face=self.lunge, hostile=not shots, anim='Attack', loop=False,
                          event='attack_start', projectile_angles=shots, projectile_profile=self.moray_profile)
        if self.state == 'attack':
            if self.timer > 0:
                return Intent(face=self.lunge, hostile=self.moray_shots == 0, anim='Attack', loop=False, event=event)
            self._enter('recover', spec['recover'])
        if self.state == 'recover' and self.timer > 0:
            return Intent(face=face, event=event)
        if distance > spec['detect_range']:
            return Intent(event=event)
        self.attack_wait = getattr(self, 'attack_wait', spec['attack_interval']) - dt
        if self.attack_wait <= 1e-9:
            if not hasattr(self, 'moray_rng'):
                self.moray_rng = random.Random(self.clock)
            self.attack_wait = spec['attack_interval']
            mode = self.moray_rng.randrange(3)
            above_head = ctx.player[2] > ctx.position[2] + 2 and distance <= spec['attack_range']
            self.moray_profile = 'mass' if mode == 1 else None
            self.moray_shots = 0 if above_head or mode == 0 else (1 if mode == 1 else self.moray_rng.randint(1, 3))
            self.lunge = face or self.lunge
            self._enter('windup', spec['windup'])
            return Intent(face=self.lunge, anim='Windup', loop=False, event=event)
        self._enter('idle')
        return Intent(face=face, event=event)

    def _update_aureole(self, dt, ctx, face, in_range, event):
        spec = self.spec
        if self.state == 'windup':
            self.timer -= dt
            if self.timer <= 0:
                self._enter('attack', spec['active'])
                return Intent(face=self.lunge, anim='Attack', loop=False,
                              event='attack_start', area_attack=self.area_attack)
            return Intent(face=self.lunge, anim='Windup', loop=False)
        if self.state == 'attack':
            self.timer -= dt
            if self.timer <= 0:
                self._enter('recover', self.area_attack.recover)
                self.area_attack = None
            return Intent(face=self.lunge, anim='Attack', loop=False)
        if self.state == 'recover':
            self.timer -= dt
            if self.timer <= 0:
                self._enter('idle')
            return Intent(face=face)
        if not in_range or event == 'revive':
            return Intent(face=face, event=event)

        pulse = self.area_turn % 2 == 1
        kind = 'pulse' if pulse else 'aim'
        windup = spec['pulse_windup'] if pulse else spec['windup']
        recover = spec['recover']
        damage = spec[f'{kind}_damage']
        if ctx.health <= spec['max_health'] * spec['phase_threshold']:
            windup *= spec['final_windup_factor']
            recover *= spec['final_recover_factor']
            damage += spec['final_bonus_damage']
        self.area_turn += 1
        self.area_attack = AreaAttack(kind, ctx.position if pulse else ctx.player,
                                      spec[f'{kind}_radius'], damage,
                                      spec[f'{kind}_clearance'], windup, recover)
        self.lunge = face
        self._enter('windup', windup)
        return Intent(face=face, anim='Windup', loop=False, event='area_warning', area_attack=self.area_attack)

    def _approach(self, dt, ctx, fx, fy, face, hover, event):
        loc = self.spec.locomotion
        dist = math.hypot(ctx.player[0]-ctx.position[0], ctx.player[1]-ctx.position[1])
        if dist <= self.stop_distance():
            fx = fy = 0.
        if loc in GROUND_WALKERS:
            s = getattr(self, 'move_speed', self._get('run_speed', 2.))
            return Intent(move=(fx*s, fy*s), face=face, anim='Move', event=event)
        if loc == 'fly':
            s = getattr(self, 'move_speed', self._get('fly_speed', 2.))
            return Intent(move=(fx*s, fy*s), face=face, anim='Move', event=event, target_z=hover, vertical_speed=s)
        # hop: crouch on the ground, travel only while airborne
        self.hop_cooldown -= dt
        if ctx.grounded:
            if self.hop_cooldown <= 0:
                self.hop_cooldown = self._get('hop_interval', .9)
                s = self._get('hop_speed', 2.)
                return Intent(move=(fx*s, fy*s), vz=self._get('hop_vz', 5.), face=face, anim='Move',
                              loop=False, event=event)
            return Intent(face=face, anim='Idle', event=event)
        s = self._get('hop_speed', 2.)
        return Intent(move=(fx*s, fy*s), face=face, anim='Move', loop=False, event=event)
