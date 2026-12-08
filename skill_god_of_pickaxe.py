"""Reviewed God of Pickaxe motion with independently anchored 3-D effects."""
import json
from pathlib import Path
import gltf
from direct.actor.Actor import Actor
from panda3d.core import BitMask32, GeomVertexReader, MaterialAttrib, NodePath, Point3, Vec3
from god_of_pickaxe_runtime import SkillEffects
from skill_bloom import set_skill_bloom
from god_of_pickaxe_timing import motion_time, prepare_sample, smooth
from god_empowered import EmpoweredEffects, eligible, VIEW_DISTANCE, LAYOUT
from game_assets import PACK

ASSETS = PACK / 'god_of_pickaxe'
FPS = 120
IMPACT_TIME = 1.5
DURATION = 7 / 3
CONTACT_FRAME = 124
WINDUP_SHAKE = .020
UNCHARGED_IMPACT_SHAKE = .15
CHARGED_IMPACT_SHAKE = .21

class GodOfPickaxeSkill:
    def __init__(self, game):
        self.game = game
        self.active = self.loaded = self.impact_done = False
        self.elapsed = 0.0
        self.fully_charged = True
        self.impact_anchor = None
        self.events = []
        self.is_empowered = False
        self.empowered = EmpoweredEffects(game)
        self.manifest = json.loads((ASSETS/'parts_manifest.json').read_text(encoding='utf8'))
        self.track = json.loads((ASSETS/'prepare_attachment_track.json').read_text(encoding='utf8'))
        self.profiles = self.manifest['timing']
        self.timing = self.profiles['charged']
        self.impact_time, self.duration = self.timing['impact'], self.timing['duration']
        self.cast_id = 0
        self._shake_tick = -1

    def prewarm(self):
        """Load expensive meshes/timelines and enqueue GPU resources at startup."""
        self._load()
        self.empowered.load()
        nodes = [self.visual_root, self.impact_root, self.empowered.field_root,
                 self.empowered.template]
        for actor in self.actors.values():
            actor.bindAllAnims()
            name = actor.getAnimNames()[0]
            actor.pose(name, 0)
            actor.update(force=True)
        if self.game.win and self.game.win.getGsg():
            gsg = self.game.win.getGsg()
            prepared = gsg.getPreparedObjects()
            for root in nodes:
                root.prepareScene(gsg)
            if hasattr(self.empowered, 'shader'):
                self.empowered.shader.prepare(prepared)
        return True

    def _load(self):
        if self.loaded: return
        g = self.game
        # Parent maps source -X attack to game -Y; animation owns Actor transform.
        self.visual_root = g.player_root.attachNewNode('god-canonical-character')
        self.visual_root.setH(90)
        self.actors = {}
        for mode, filename in [('body', 'normal_motion.glb'), ('emperor', 'armored_motion.glb')]:
            actor = Actor(NodePath(gltf.load_model(str(ASSETS/filename), gltf.GltfSettings(animation_fps=FPS))))
            actor.reparentTo(self.visual_root)
            if actor.find('**/Pickaxe_Equipped').isEmpty():
                raise RuntimeError('God of Pickaxe weapon mesh is missing')
            g.equipment.install_weapon(actor)
            actor.hide()
            self.actors[mode] = actor
        self._select_actor()
        self.impact_root = g.render.attachNewNode('god-impact-world-anchor')
        self.effects = SkillEffects(self.impact_root, ASSETS)
        self.effects.prepare.parent.reparentTo(self.visual_root)
        for clip in [self.effects.prepare, self.effects.uncharged, self.effects.charged]:
            clip.model.hide(BitMask32.bit(2))
        self.loaded = True

    def _select_actor(self):
        self.actor_mode = 'emperor' if self.game.equipment.armor_id == 'A06' else 'body'
        for actor in self.actors.values():
            actor.hide()
        self.actor = self.actors[self.actor_mode]
        self.animation = self.actor.getAnimNames()[0]
        self.control = self.actor.getAnimControl(self.animation)
        self.weapon = self.game.equipment.mounts[id(self.actor)]['node']

    def start(self, fully_charged=True):
        g = self.game
        if self.active or g.attacking or g.hurt_remaining>0 or not g.grounded or g.charge.owns_animation: return False
        self._load()
        self._select_actor()
        g.charge.cancel_for_other_skill()
        g.actor.stop(); g.actor.hide(); g._set_attack_hitbox(False)
        g.attacking = True; g.attack_name = 'GodOfPickaxe'
        self.fully_charged = bool(fully_charged)
        self.is_empowered = eligible(g.equipment, self.fully_charged)
        self.timing = self.profiles['charged' if self.fully_charged else 'uncharged']
        self.impact_time, self.duration = self.timing['impact'], self.timing['duration']
        g.attack_elapsed = 0; g.attack_duration = self.duration
        g.velocity_x = g.velocity_y = 0
        self.active = True; self.elapsed = 0; self.impact_done = False; self.impact_anchor = None
        self.cast_id += 1
        self._shake_tick = -1
        self.actor.show()
        if self.is_empowered:
            self.empowered.start_field()
        self.effects.prepare.parent.setScale(1)
        # Match the approved preview's neon only while this skill is visible.
        set_skill_bloom(g.pbr_pipeline, threshold=.12, strength=.9)
        self.events.append('charged' if self.fully_charged else 'uncharged')
        if self.is_empowered:
            self.events.append('empowered')
        self.update(0)
        return True

    def _pose(self):
        source_time = motion_time(self.elapsed, self.timing)
        frame = min(self.control.getNumFrames()-1, max(0, int(source_time*FPS+1e-6)))
        self.actor.pose(self.animation, frame); self.actor.update(force=True)

    def _weapon_tip(self):
        head_points, all_points = [], []
        for path in self.weapon.findAllMatches('**/+GeomNode'):
            matrix = path.getMat(self.visual_root)
            for i in range(path.node().getNumGeoms()):
                geom = path.node().getGeom(i)
                material = path.node().getGeomState(i).getAttrib(MaterialAttrib)
                name = material.getMaterial().getName() if material else ''
                blade = 'Black_Steel' in name or 'Blade_Bevel' in name
                data = geom.getAnimatedVertexData(True)
                reader = GeomVertexReader(data, 'vertex')
                indices = {geom.getPrimitive(p).getVertex(v) for p in range(geom.getNumPrimitives()) for v in range(geom.getPrimitive(p).getNumVertices())}
                for index in indices:
                    reader.setRow(index)
                    point = matrix.xformPoint(reader.getData3())
                    all_points.append(point)
                    if blade: head_points.append(point)
        points = head_points or all_points
        local = min(points, key=lambda p:p.z) if points else Point3(*self.manifest['impact_anchor'])
        point = self.game.render.getRelativePoint(self.visual_root, local)
        point.z = self.game.player_z+.025
        return point

    def update(self, dt):
        if not self.active: return
        self.elapsed += max(0, dt); g = self.game; g.attack_elapsed = self.elapsed
        self._pose()
        if hasattr(g, 'camera_feedback'):
            g.camera_feedback.set_continuous('god-windup', WINDUP_SHAKE if self.elapsed < self.impact_time else 0.)
        elif self.elapsed < self.impact_time and hasattr(g, 'add_camera_shake'):
            tick = int(self.elapsed / .12)
            if tick != self._shake_tick:
                self._shake_tick = tick
                g.add_camera_shake(WINDUP_SHAKE, .16)
        if self.elapsed<self.impact_time-1e-7:
            if self.elapsed<self.timing['prepare_end']-1e-7:
                source_time = motion_time(self.elapsed, self.timing)
                row = self.track[min(len(self.track)-1, int(source_time*FPS+1e-6))]
                clock, scale = prepare_sample(self.elapsed, self.timing)
                self.effects.prepare.update(clock, row['anchor'])
                self.effects.prepare.parent.setScale(max(.001,scale))
            else:
                self.effects.prepare.stop()
        else:
            if not self.impact_done:
                self.actor.pose(self.animation, CONTACT_FRAME); self.actor.update(force=True)
                self.impact_anchor = self._weapon_tip()
                self.impact_root.setPos(self.impact_anchor)
                self.impact_root.setQuat(self.visual_root.getQuat(g.render))
                self.effects.release(self.fully_charged); self.impact_done = True
                if hasattr(g, 'add_camera_shake'):
                    g.add_camera_shake(CHARGED_IMPACT_SHAKE if self.fully_charged else UNCHARGED_IMPACT_SHAKE, .40)
                if self.is_empowered:
                    self.empowered.release(self.impact_anchor, g.player_root.getH(g.render))
                self._pose()
            self.effects.active_impact.update(max(0,self.elapsed-self.impact_time), (0,0,0))
        if self.elapsed>=self.duration-1e-7: self.cancel()

    def cancel(self):
        if not self.active: return
        self.active = False; self.actor.hide()
        if hasattr(self.game, 'camera_feedback'):
            self.game.camera_feedback.set_continuous('god-windup', 0.)
        for clip in [self.effects.prepare, self.effects.uncharged, self.effects.charged]: clip.stop()
        self.game.actor.show()
        set_skill_bloom(self.game.pbr_pipeline)
        if self.game.attack_name=='GodOfPickaxe':
            self.game.attacking = False; self.game.attack_name = ''; self.game.current_animation = ''
        self.game._set_attack_hitbox(False)

    def camera_view(self):
        g = self.game
        ordinary = Vec3(g.player_x,g.player_y,g.player_z+1.15)
        # Skill effects never override the player's wheel zoom or orbit target.
        return ordinary, g.camera_distance

    def advance_effects(self, dt):
        self.empowered.advance(dt)

    def cleanup(self):
        self.cancel()
        self.empowered.cleanup()
        if self.loaded:
            for actor in self.actors.values():
                self.game.equipment.mounts.pop(id(actor),None)
                actor.cleanup()
            self.visual_root.removeNode(); self.impact_root.removeNode()
