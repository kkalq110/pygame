"""Deterministic melee/charge skill events, separate from render-frame posing."""
import math
from panda3d.core import Vec3
from damage_ticks import evenly_spaced_tick
from skill_uppercut import LAUNCH_TIME, SKILL_DURATION, RISE_HEIGHT_RATIO
from god_skill_damage import GodDamage

# Progression order supplied by the player; the starter explicitly costs one.
UPPERCUT_COSTS = {key: index+1 for index, key in enumerate(
    ('W00', 'W09', 'W08', 'W07', 'W06', 'W05', 'W04', 'W03', 'W02', 'W01'))}
UPPERCUT_COSTS[None] = 1
UPPERCUT_TICKS = 5
# Player uppercut rises 85% of a jump; five enemy lifts reach 25% above that.
UPPERCUT_ENEMY_HEIGHT_MULTIPLIER = 1.25


def cylinder_overlaps(low, high, origin, radius, height):
    if high.z < origin.z or low.z > origin.z+height:
        return False
    nearest_x = max(low.x, min(high.x, origin.x))
    nearest_y = max(low.y, min(high.y, origin.y))
    return (nearest_x-origin.x)**2 + (nearest_y-origin.y)**2 <= radius**2


class SkillCombat:
    def __init__(self, game):
        self.game = game
        self.god = GodDamage(game)
        self.reset()

    def reset(self):
        self.uppercut_cast = None
        self.replay_pulses = []
        self.events = set()
        self.active_hitboxes = []
        self.uppercut_lifts = {}
        if hasattr(self.god, 'reset'):
            self.god.reset()

    def start_uppercut(self):
        g = self.game
        # Preserve the preceding cast for its delayed clone, not older casts.
        self.uppercut_lifts = {key: state for key, state in self.uppercut_lifts.items()
                               if key[1] >= g.attack_count-1}
        self.uppercut_cast = dict(cast_id=g.attack_count, tick=0,
                                 damage=g.equipment.attack_damage*1.2,
                                 projectile_damage=g.equipment.attack_damage,
                                 attack_type=g.equipment.attack_type,
                                 window=getattr(g.uppercut_effect, 'hitbox_window',
                                                (LAUNCH_TIME, SKILL_DURATION)))

    def update(self, dt):
        self.replay_pulses = []
        self.active_hitboxes = []
        self._uppercut()
        self._charge_and_slash()
        self.god.update(dt)

    def _uppercut(self):
        g, cast = self.game, self.uppercut_cast
        if not cast:
            return
        if not g.attacking or g.attack_name != 'Uppercut' or g.attack_count != cast['cast_id']:
            self.uppercut_cast = None
            return
        while cast['tick'] < UPPERCUT_TICKS:
            tick = cast['tick']
            at = evenly_spaced_tick(*cast['window'], UPPERCUT_TICKS, tick)
            if g.attack_elapsed+1e-8 < at:
                break
            cast['tick'] += 1
            origin = g.uppercut_effect.root.getPos(g.render)
            pulse = dict(event_id=('uppercut', cast['cast_id'], tick),
                         position=tuple(origin), radius=.85, height=5.2,
                         damage=cast['damage'], projectile_damage=cast['projectile_damage'],
                         attack_type=cast['attack_type'],
                         attack_name='Uppercut', at=at)
            self.active_hitboxes.append(pulse)
            self.replay_pulses.append(pulse)
            self.apply_uppercut_pulse(pulse)

    def apply_uppercut_pulse(self, pulse, *, clone=False):
        g = self.game
        origin = Vec3(*pulse['position'])
        for target in g.combat_targets:
            if target.get('health', 1) <= 0:
                continue
            low, high = g.target_bounds(target)
            if cylinder_overlaps(low, high, origin, pulse['radius'], pulse['height']):
                actual = g.deal_damage(target, pulse['damage'],
                                       source='doppelganger_uppercut' if clone else 'uppercut',
                                       knockback_origin=origin, attack_type=pulse['attack_type'])
                if actual and target.get('health', 1) > 0:
                    self._lift_uppercut_target(target, pulse, clone)

        from monsters.projectiles import damage_projectiles

        def overlaps(low, high):
            return cylinder_overlaps(low, high, origin, pulse['radius'], pulse['height'])

        event_id = (clone, *pulse['event_id'])
        damage_projectiles(g, pulse.get('projectile_damage', pulse['damage']), event_id, overlaps)

    def _lift_uppercut_target(self, target, pulse, clone):
        g = self.game
        event_id = tuple(pulse['event_id'])
        key = (clone, event_id[1], id(target))
        position = target['root'].getPos(g.render)
        state = self.uppercut_lifts.setdefault(key, dict(base=position.z, events=set()))
        if event_id in state['events']:
            return
        state['events'].add(event_id)
        full_height = (RISE_HEIGHT_RATIO * g.jump_speed**2 / (2*g.gravity)
                       * UPPERCUT_ENEMY_HEIGHT_MULTIPLIER)
        ceiling = state['base'] + full_height*len(state['events'])/UPPERCUT_TICKS
        if ceiling > position.z:
            g.launch_target(target, math.sqrt(2*g.gravity*(ceiling-position.z)), ceiling=ceiling)

    def _charge_and_slash(self):
        g, charge = self.game, self.game.charge
        if charge.slash_elapsed is not None and charge.slashed:
            key = ('slash', charge.cast_id)
            if key not in self.events:
                self.events.add(key)
                start, end = charge.slash_start, charge.slash_end
                for target in g.combat_targets:
                    if target.get('health', 1) <= 0:
                        continue
                    low, high = g.target_bounds(target)
                    padding = Vec3(.15, .25, 0)
                    if g._segment_box(start+Vec3(0,0,1), end+Vec3(0,0,1), low-padding, high+padding) is not None:
                        g.deal_damage(target, g.equipment.attack_damage*6, source='slash')
        if charge.last_stop_reason == 'collision' and charge.rebounding:
            key = ('charge', charge.cast_id)
            if key in self.events:
                return
            self.events.add(key)
            outgoing = charge.collision_damage
            if charge.hit_target is None:
                reflected = outgoing
            else:
                reflected = g.deal_damage(charge.hit_target, outgoing, source='charge',
                                          knockback_origin=charge.collision_origin)
            # Reflection is the actual HP loss, not another armor-reduced or
            # invulnerability-filtered enemy hit.
            g.receive_raw_damage(reflected)
