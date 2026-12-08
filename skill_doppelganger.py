"""A delayed visual/attack replay, without copying skill VFX or physics bodies."""
from collections import deque
import math

from direct.actor.Actor import Actor
from panda3d.core import BitMask32, Mat4, Material, TransparencyAttrib, Vec3, Vec4
from render_safety import transform_has_inverse

HEALTH_COST_RATIO = .20
SECONDS_PER_HEALTH = .20
REPLAY_DELAY = .35
IDLE_BACK_DISTANCE = .40
CLONE_SCALE = .97
CLONE_ALPHA = .30


class DoppelgangerSkill:
    def __init__(self, game):
        self.game = game
        self.root = game.render.attachNewNode('doppelganger')
        self.root.hide()
        self.root.hide(BitMask32.bit(2))
        self.root.setTransparency(TransparencyAttrib.MAlpha, 200)
        self.root.setDepthWrite(False, 200)
        self.root.setColorScale(1, 1, 1, CLONE_ALPHA, 200)
        self.root.setScale(CLONE_SCALE)
        grey = Material('doppelganger-grey')
        grey.setBaseColor(Vec4(.48, .48, .48, 1))
        grey.setEmission(Vec4(.035, .035, .035, 0))
        grey.setMetallic(0)
        grey.setRoughness(.8)
        self.root.setMaterial(grey, 200)
        self.root.setTextureOff(200)
        self.active = False
        self.elapsed = 0.
        self.duration = 0.
        self.health_paid = 0.
        self.history = deque()
        self.pulse_history = deque()
        self.replayed_events = set()
        self.actors = {}
        self.visible_actor = None
        self.attack_key = None
        self.hit_targets = set()
        self.last_snapshot = None
        self._last_launch = None
        self.cast_id = 0
        self.events = []
        self._idle_back = 0.

    def start(self):
        g = self.game
        if self.active or g.hurt_remaining > 0 or g.charge.owns_animation or g.god_skill.active:
            return False
        cost = max(0., float(g.max_health)) * HEALTH_COST_RATIO
        # A paused equipment change can lower maximum HP before the next game
        # step clamps current HP. That clamp is not health paid for this skill.
        health_before = min(float(g.health), max(0., float(g.max_health)))
        if cost <= 0 or health_before <= cost:
            return False
        if not g.spend_health(cost):
            return False
        self.health_paid = max(0., health_before-float(g.health))
        self.duration = self.health_paid * SECONDS_PER_HEALTH
        if self.duration <= 0:
            return False
        self.elapsed = 0.
        self.history.clear()
        self.pulse_history.clear()
        self.replayed_events.clear()
        self.hit_targets.clear()
        self.attack_key = self._last_launch = None
        self.active = True
        self.cast_id += 1
        self._idle_back = 0.
        initial = self._snapshot()
        self.history.append((0., initial))
        self._display(initial)
        self.root.show()
        if hasattr(g, 'add_camera_shake'):
            g.add_camera_shake(.065, .22)
        self.events.append('spawn')
        return True

    def _snapshot(self):
        g = self.game
        source = g.god_skill.actor if g.god_skill.active else g.actor
        clip = g.god_skill.animation if g.god_skill.active else (
            g.charge.clip if g.charge.owns_animation else g.current_animation)
        control = source.getAnimControl(clip) if clip else None
        frame = max(0, control.getFrame()) if control else 0
        record = g.equipment.mounts.get(id(source))
        valid_attack = bool(g.attacking and not g.god_skill.active and
                            not g.charge.owns_animation and
                            g.attack_name in {'Attack', 'Attack_Air'})
        uppercut_active = bool(g.attacking and not g.god_skill.active and
                               not g.charge.owns_animation and g.attack_name == 'Uppercut')
        combat = getattr(g, 'skill_combat', None)
        return {
            'source': source, 'clip': clip, 'frame': frame,
            'position': tuple(g.player_root.getPos(g.render)),
            'heading': float(g.player_root.getH(g.render)),
            'local_mat': Mat4(source.getMat(g.player_root)),
            'armor_id': g.equipment.armor_id, 'weapon_id': g.equipment.weapon_id,
            'weapon_transform': record['node'].getTransform() if record else None,
            # Exported clips use a collapsed grip to hide the weapon. Its
            # visibility flag can still be from the previous pose, especially
            # on the first echo snapshot, so do not replay singular geometry.
            'weapon_visible': bool(record and not record['node'].isHidden()
                                   and transform_has_inverse(record['control'].getNetTransform())),
            'attack_id': (g.attack_count, g.attack_name),
            'attack_name': g.attack_name,
            'attack_active': valid_attack and g.attack_hitbox_active,
            'center_local': tuple(g.attack_hitbox.getPos(g.player_root)),
            'half': tuple(g.weapon_hitbox_size * .5),
            'damage': g.equipment.attack_damage,
            'attack_type': g.equipment.attack_type,
            'uppercut_launch': uppercut_active and g.uppercut_launched,
            # Pulses describe world-space eruptions, so they remain replayable
            # after the character's attack animation has already ended.
            'skill_pulses': tuple(dict(pulse) for pulse in getattr(combat, 'replay_pulses', ())),
        }

    def _copy_actor(self, source):
        # Actor's copy constructor duplicates the skeleton/animation controls;
        # posing the echo must never pose the player's live character.
        actor = Actor(other=source, copy=True)
        actor.reparentTo(self.root)
        actor.stop()
        actor.setBlend(animBlend=False)
        actor.show()
        if actor.getNumChildren():
            actor.getChild(0).show()
        for node in actor.findAllMatches('**/equipped-*'):
            node.removeNode()
        original = actor.find('**/Pickaxe_Equipped')
        if not original.isEmpty():
            original.hide()
        return {'actor': actor, 'weapon_id': object(), 'weapon': None, 'control': None}

    def _display(self, state, dt=0.):
        source = state['source']
        key = id(source)
        record = self.actors.get(key)
        if record is None:
            record = self._copy_actor(source)
            self.actors[key] = record
        actor = record['actor']
        if self.visible_actor is not actor:
            if self.visible_actor is not None:
                self.visible_actor.hide()
            self.visible_actor = actor
            actor.show()
        self.root.setH(state['heading'])
        target_back = IDLE_BACK_DISTANCE if state['clip'] == 'Idle' and not state['attack_active'] else 0.
        if dt <= 0 or state['attack_active']:
            self._idle_back = target_back
        else:
            self._idle_back += (target_back-self._idle_back) * (1-math.exp(-12*dt))
        backward = self.root.getQuat(self.game.render).xform(Vec3(0, self._idle_back, 0))
        self.root.setPos(Vec3(*state['position']) + backward)
        actor.setMat(state['local_mat'])
        if state['clip'] in actor.getAnimNames():
            control = actor.getAnimControl(state['clip'])
            actor.pose(state['clip'], min(control.getNumFrames()-1, state['frame']))
            actor.update(force=True)
        weapon_id = state['weapon_id']
        if record['weapon_id'] != weapon_id:
            if record['weapon'] is not None:
                record['weapon'].removeNode()
            control = actor.exposeJoint(None, 'modelRoot',
                                       'hand.R' if weapon_id is None else 'pickaxe_control')
            record['control'] = control
            record['weapon'] = (control.attachNewNode('echo-unarmed') if weapon_id is None
                                else self.game.equipment.templates[weapon_id].copyTo(control))
            record['weapon_id'] = weapon_id
        if state['weapon_transform'] is not None:
            record['weapon'].setTransform(state['weapon_transform'])
        # The replay pose can differ from the live pose by REPLAY_DELAY. Test
        # the replay's actual joint as well: a near-zero exported scale cannot
        # supply the inverse normal matrix needed by the material shader.
        visible = (state['weapon_visible']
                   and transform_has_inverse(record['control'].getNetTransform()))
        (record['weapon'].show if visible else record['weapon'].hide)()
        self.last_snapshot = state

    def update(self, dt):
        if not self.active:
            return
        self.elapsed += max(0., dt)
        if self.elapsed >= self.duration - 1e-8:
            self.stop()
            return
        snapshot = self._snapshot()
        self.history.append((self.elapsed, snapshot))
        for pulse in snapshot.get('skill_pulses', ()):
            self.pulse_history.append((self.elapsed, pulse))
        target = self.elapsed - REPLAY_DELAY
        while len(self.history) > 1 and self.history[1][0] <= target + 1e-8:
            self.history.popleft()
        state = self.history[0][1]
        self._display(state, dt)
        if state['attack_id'] != self.attack_key:
            self.attack_key = state['attack_id']
            self.hit_targets.clear()
        if target < 0:
            return
        if state['uppercut_launch'] and state['attack_id'] != self._last_launch:
            self._last_launch = state['attack_id']
            if hasattr(self.game, 'add_camera_shake'):
                self.game.add_camera_shake(.065, .18)
        if state['attack_active']:
            # The small cosmetic scale reduction does not reduce attack reach.
            self.game.apply_doppelganger_hit(state, self.hit_targets)
        # A separate event queue preserves every tick when a larger update
        # skips over more than one recorded animation sample.
        while self.pulse_history and self.pulse_history[0][0] <= target + 1e-8:
            _, pulse = self.pulse_history.popleft()
            event_id = tuple(pulse['event_id'])
            if event_id in self.replayed_events:
                continue
            self.replayed_events.add(event_id)
            if hasattr(self.game, 'apply_doppelganger_skill_hit'):
                self.game.apply_doppelganger_skill_hit(pulse)

    def stop(self):
        self.active = False
        self.root.hide()
        self.history.clear()
        self.pulse_history.clear()
        self.events.append('end')

    def cleanup(self):
        self.stop()
        for record in self.actors.values():
            record['actor'].cleanup()
        self.actors.clear()
        self.root.removeNode()
