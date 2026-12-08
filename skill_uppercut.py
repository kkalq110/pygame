"""Uppercut animation and a world-oriented volumetric eruption."""
from pathlib import Path
import json
import math
from panda3d.core import Filename, Quat, Vec3,Vec4,Material,MaterialAttrib,TransparencyAttrib,BitMask32
from uppercut_effect_geometry import descriptors, sample, START, LIFETIME
from game_assets import PACK

ROOT = Path(__file__).parent
ANIMATION = PACK / 'animations/uppercut.bam'
AIR_ANIMATION = PACK / 'animations/uppercut_air.bam'
EFFECT_MODEL = PACK / 'effects/uppercut.glb'
WINDUP_DELAY = 1 / 6
LAUNCH_TIME = START + WINDUP_DELAY
SKILL_DURATION = LAUNCH_TIME + LIFETIME
IMPACT_WINDOW = (.4005, .40 + WINDUP_DELAY)
AIR_USE_LIMIT = 2
AIR_GRAVITY_SCALE = .08
RISE_HEIGHT_RATIO = .85


def gravity_scale(game):
    """Rise with jump physics, then hold the falling part of the swing."""
    if game.attacking and game.attack_name == 'Uppercut':
        if not game.uppercut_launched:
            return 0.
        return 1. if game.velocity_z > 0 else AIR_GRAVITY_SCALE
    return 1.


def launch_velocity(jump_speed, gravity):
    """Use exactly the jump's upward launch speed; height is capped separately."""
    return jump_speed


class UppercutEffect:
    def __init__(self, game):
        self.game = game
        self.root = game.render.attachNewNode('uppercut-effect-3d')
        self.model = game.loader.loadModel(Filename.fromOsSpecific(str(EFFECT_MODEL)))
        self.model.reparentTo(self.root)
        self.parts = []
        for description in descriptors():
            node = self.model.find('**/' + description['name'])
            if node.isEmpty():
                raise RuntimeError('Missing Uppercut 3D mesh: ' + description['name'])
            node.hide()
            self.parts.append((description, node))
        self.ring = next(node for d, node in self.parts if d['kind'] == 'ground')
        self.active = False
        self.tip_anchored = False
        self.root.hide()
        self.elapsed=0.
        self.cast_ground_z=0.
        self.lightning=game.loader.loadModel(Filename.fromOsSpecific(str(PACK/'effects/uppercut_lightning.glb')))
        self.lightning.reparentTo(game.render);self.lightning.hide();self.lightning.hide(BitMask32.bit(2))
        self.lightning.setTransparency(TransparencyAttrib.MAlpha)
        self.lightning_rows=json.loads((PACK/'effects/uppercut_lightning_timeline.json').read_text())
        active_frames = [i for i, row in enumerate(self.lightning_rows) if row['active']]
        self.hitbox_window = (max(LAUNCH_TIME, min(active_frames)/120),
                              min(SKILL_DURATION, (max(active_frames)+1)/120))
        self.lightning_variants=[self.lightning.find('**/Lightning_Variant_'+str(i).zfill(2)) for i in range(6)]
        self.lightning_materials=[]
        for path in self.lightning.findAllMatches('**/+GeomNode'):
            node=path.node()
            for i in range(node.getNumGeoms()):
                state=node.getGeomState(i);attribute=state.getAttrib(MaterialAttrib)
                if attribute:
                    mat=Material(attribute.getMaterial());power={'Lightning_Red_Neon':3.2,'Lightning_Hot_Red':6,'Lightning_Black_Fracture':0}.get(mat.getName(),1)
                    base=Vec4(mat.getEmission());node.setGeomState(i,state.addAttrib(MaterialAttrib.make(mat)));self.lightning_materials.append((mat,base,power))

    def start(self):
        g = self.game
        forward = g.player_root.getQuat(g.render).xform(Vec3(0, -1, 0))
        # Initial fallback uses the equipped geometry's reach, never a fixed 3m.
        distance = max(.1, g.weapon_reach)
        self.root.setPos(g.player_x + forward.x * distance, g.player_y + forward.y * distance,
                         g.player_z + .015)
        self.root.setQuat(g.player_root.getQuat(g.render))
        self.active = True
        self.tip_anchored = False
        self.elapsed=0.
        self.cast_ground_z=g.player_z
        for _, node in self.parts:
            node.hide()
        self.root.hide()
        self.lightning.hide()

    def advance(self,dt):
        if not self.active:return
        self.elapsed+=dt
        if self.elapsed>=len(self.lightning_rows)/120:
            self.stop();return
        self.update(self.elapsed-WINDUP_DELAY)

    def update(self, elapsed):
        if not self.active:return
        total=elapsed+WINDUP_DELAY
        base_time=(total if total<=.5 else .5+(total-.5)/1.4)-WINDUP_DELAY
        row=self.lightning_rows[min(len(self.lightning_rows)-1,max(0,int(total*120+1e-6)))]
        if row['active']:
            if not self.tip_anchored:self._anchor_at_weapon_tip()
            self.lightning.setPos(self.root.getX(),self.root.getY(),row['position'][2]+self.cast_ground_z)
            self.lightning.setQuat(self.root.getQuat())
            self.lightning.setScale(*(max(.001,v) for v in row['scale']))
            (self.lightning.show if min(row['scale']) >= .001 else self.lightning.hide)()
            for i,node in enumerate(self.lightning_variants):node.show() if i==row['variant'] else node.hide()
            for mat,base,power in self.lightning_materials:mat.setEmission(Vec4(base.x*power*row['fade'],base.y*power*row['fade'],base.z*power*row['fade'],0))
        else:self.lightning.hide()
        if not START <= base_time < START + LIFETIME:
            self.root.hide()
            self.ring.hide()
            return
        if not self.tip_anchored:
            self._anchor_at_weapon_tip()
        self.root.show()
        for description, node in self.parts:
            state = sample(description, base_time)
            if state is None:
                node.hide()
            else:
                node.setPos(*state['position'])
                # Tiny nonzero scales can still be singular to Panda's float
                # math. Keep the transform invertible and cull zero-size parts.
                node.setScale(*(max(.001, float(v)) for v in state['scale']))
                node.setQuat(Quat(*state['quaternion']))
                (node.show if min(state['scale']) >= .001 else node.hide)()

    def _anchor_at_weapon_tip(self):
        """Snapshot the blade end's ground projection; the VFX then stays put."""
        g = self.game
        g.actor.update(force=True)
        bounds = g.equipment.hitbox_bounds(g.player_root)
        if bounds:
            low, high = bounds
            if all(math.isfinite(v) for p in (low, high) for v in p) and (high - low).length() > .1:
                # Character forward is -Y. The pickaxe is thin in X and its
                # forwardmost blade edge is low.y, including the current pose
                # and the equipped model's scale/length.
                tip = g.render.getRelativePoint(g.player_root,
                        Vec3((low.x + high.x) * .5, low.y, low.z))
                self.root.setX(tip.x)
                self.root.setY(tip.y)
        self.tip_anchored = True

    def stop(self):
        self.active = False
        self.root.hide()
        self.lightning.hide()
        for _, node in self.parts:
            node.hide()


def load_animation(actor):
    actor.loadAnims({'Uppercut': Filename.fromOsSpecific(str(ANIMATION)),
                     'UppercutAir': Filename.fromOsSpecific(str(AIR_ANIMATION))})
    for name in ('Uppercut', 'UppercutAir'):
        control = actor.getAnimControl(name)
        if control is None or abs(control.getFrameRate() - 120) > .01:
            raise RuntimeError(name + ' 120fps animation could not be loaded')
