"""Training map, character construction and HUD for PickaxeGame.

GameWorldMixin supplies construction/interactions on the game's existing state.
It has no separate update loop and does not own gameplay timing or damage.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from direct.actor.Actor import Actor
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (
    AmbientLight, BitMask32, CollisionBox, CollisionCapsule, CollisionNode,
    DirectionalLight, Filename, Geom, GeomNode, GeomTriangles, GeomVertexData,
    GeomVertexFormat, GeomVertexWriter, LColor, NodePath, Point3, TextNode,
    TransparencyAttrib, Vec2, Vec3,
)
from game_assets import PACK
from game_config import EMPEROR_MODEL_PATH, MODEL_PATH, PLAYER_RADIUS
from skill_uppercut import load_animation
from skill_charge import load_animations as load_charge_animations
from terrain_heightfield import HeightField


@dataclass(frozen=True)
class Platform:
    x: float
    y: float
    width: float
    depth: float
    top: float
    thickness: float
    climbable: bool = False
    profile: tuple = ()
    heightfield: HeightField | None = None
    camera_blocking: bool = True

    @property
    def bottom(self) -> float:
        return (self.heightfield.minimum if self.heightfield else min(z for _, z in self.profile) if self.profile else self.top) - self.thickness

    def height_at(self, x: float, y: float = 0.) -> float:
        if self.heightfield:return self.heightfield.height_at(x,y)
        if not self.profile:
            return self.top
        if x <= self.profile[0][0]:
            return self.profile[0][1]
        for (left, z0), (right, z1) in zip(self.profile, self.profile[1:]):
            if x <= right:
                return z0+(z1-z0)*(x-left)/max(right-left, 1e-8)
        return self.profile[-1][1]


def surface_height(platform, x, y):
    """Flat training blocks and video-traced ramps share the same physics API."""
    height_at = getattr(platform, 'height_at', None)
    return height_at(x, y) if height_at is not None else platform.top


def create_cube(parent: NodePath, name: str, color: tuple[float, ...]) -> NodePath:
    """Create an untextured unit cube without external model assets."""
    data = GeomVertexData(name, GeomVertexFormat.getV3n3c4(), Geom.UHStatic)
    vertices = GeomVertexWriter(data, "vertex")
    normals = GeomVertexWriter(data, "normal")
    colors = GeomVertexWriter(data, "color")
    faces = [
        ((1, 0, 0), [(0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (0.5, 0.5, 0.5), (0.5, -0.5, 0.5)]),
        ((-1, 0, 0), [(-0.5, 0.5, -0.5), (-0.5, -0.5, -0.5), (-0.5, -0.5, 0.5), (-0.5, 0.5, 0.5)]),
        ((0, 1, 0), [(0.5, 0.5, -0.5), (-0.5, 0.5, -0.5), (-0.5, 0.5, 0.5), (0.5, 0.5, 0.5)]),
        ((0, -1, 0), [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, -0.5, 0.5), (-0.5, -0.5, 0.5)]),
        ((0, 0, 1), [(-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]),
        ((0, 0, -1), [(-0.5, 0.5, -0.5), (0.5, 0.5, -0.5), (0.5, -0.5, -0.5), (-0.5, -0.5, -0.5)]),
    ]
    triangles = GeomTriangles(Geom.UHStatic)
    for face_index, (normal, points) in enumerate(faces):
        first = face_index * 4
        for point in points:
            vertices.addData3(*point)
            normals.addData3(*normal)
            colors.addData4(*color)
        triangles.addVertices(first, first + 1, first + 2)
        triangles.addVertices(first, first + 2, first + 3)
    geometry = Geom(data)
    geometry.addPrimitive(triangles)
    node = GeomNode(name)
    node.addGeom(geometry)
    return parent.attachNewNode(node)


def create_sun_disc(parent: NodePath) -> NodePath:
    data = GeomVertexData("sun-disc", GeomVertexFormat.getV3c4(), Geom.UHStatic)
    vertices = GeomVertexWriter(data, "vertex")
    colors = GeomVertexWriter(data, "color")
    vertices.addData3(0, 0, 0)
    colors.addData4(1.0, 0.74, 0.12, 1.0)
    segments = 40
    for index in range(segments):
        angle = math.tau * index / segments
        vertices.addData3(math.cos(angle), 0, math.sin(angle))
        colors.addData4(1.0, 0.74, 0.12, 1.0)
    triangles = GeomTriangles(Geom.UHStatic)
    for index in range(segments):
        triangles.addVertices(0, index + 1, (index + 1) % segments + 1)
    geometry = Geom(data)
    geometry.addPrimitive(triangles)
    node = GeomNode("sun-disc")
    node.addGeom(geometry)
    sun = parent.attachNewNode(node)
    sun.setTwoSided(True)
    sun.setLightOff()
    sun.setShaderOff()
    sun.setDepthTest(True)
    sun.setDepthWrite(False)
    # World depth occludes the sun behind walls, characters and equipment.
    sun.setBin("fixed", 10)
    return sun


class GameWorldMixin:
    """World construction and interactions shared by the game instance."""

    def accept(self, event, method, extraArgs=None):
        shop = getattr(self, 'shop_controller', None)
        if shop is not None and event in getattr(self, 'gameplay_events', ()):
            gameplay_handler = method

            def handle_shop_first(*args):
                if not shop.handle_input(event):
                    return gameplay_handler(*args)

            method = handle_shop_first
        return super().accept(event, method, [] if extraArgs is None else extraArgs)

    def destroy(self):
        shop = getattr(self, 'shop_controller', None)
        if shop is not None:
            self.taskMgr.remove('shop-counter')
            shop.destroy()
            self.shop_controller = None
        super().destroy()

    def _build_lighting_and_sun(self) -> None:
        ambient = AmbientLight("ambient")
        ambient.setColor(LColor(0.24, 0.27, 0.31, 1))
        ambient_np = self.render.attachNewNode(ambient)
        self.ambient_np=ambient_np
        self.render.setLight(ambient_np)

        # This is a real world-space object and light, not a 2-D interface icon.
        # Keep it far enough away to read as a sun while remaining visible above
        # the horizon with the default, downward-looking third-person camera.
        sun_position = Point3(10, 35, 13)
        self.sun_position = sun_position
        sunlight = DirectionalLight("sunlight")
        sunlight.setColor(LColor(3.2, 2.9, 2.25, 1))
        sunlight.setShadowCaster(True, 3072, 3072)
        sunlight.setCameraMask(BitMask32.bit(2))
        sunlight.getLens().setFilmSize(36, 36)
        sunlight.getLens().setNearFar(1, 70)
        self.sun_light_np = self.render.attachNewNode(sunlight)
        self.sun_light_np.setPos(sun_position)
        self.sun_light_np.lookAt(0, 0, 0)
        self.render.setLight(self.sun_light_np)

        self.sun_visual = create_sun_disc(self.render)
        self.sun_visual.setPos(sun_position)
        self.sun_visual.setScale(1.8)
        self.sun_visual.setBillboardPointEye()

    def _build_world(self) -> None:
        if getattr(self, 'region_id', 'training') != 'training':
            from reference_world import ReferenceWorld
            self.reference_world = ReferenceWorld(self, self.region_id)
            return
        self.climb_walls=[p for p in self.platforms if p.climbable]
        self.cave_bounds=(12.5,29.5,10.5,28.5)
        self.cave_root=self.render.attachNewNode('dark-cave')
        dim=AmbientLight('cave-ambient');dim.setColor(LColor(.009,.010,.014,1))
        self.cave_ambient_np=self.cave_root.attachNewNode(dim)
        self.cave_root.setLightOff(self.sun_light_np);self.cave_root.setLightOff(self.ambient_np);self.cave_root.setLight(self.cave_ambient_np)
        for index, platform in enumerate(self.platforms):
            color = (0.18, 0.34, 0.23, 1) if index == 0 else (0.35, 0.66, 0.34, 1)
            if index == 7:
                color = (0.66, 0.27, 0.12, 1)
            if 8<=index<=9:color=(.13,.17,.20,1)
            if index>=10:color=(.18,.19,.22,1)
            box = create_cube(self.cave_root if index>=10 else self.render, f"platform-{index}", color)
            box.setPos(platform.x, platform.y, platform.top - platform.thickness * 0.5)
            box.setScale(platform.width, platform.depth, platform.thickness)
            self.camera_obstacles.append(box)
            if index == 7:
                label = self._world_text(self.render, "CHARGE TEST WALL", platform.top + 0.45, (1, 0.9, 0.7, 1))
                label.setX(platform.x)
                label.setY(platform.y)
        floor=create_cube(self.cave_root,'cave-floor',(.24,.25,.28,1));floor.setPos(21,20,-.015);floor.setScale(18,18,.04)
        self._world_text(self.render,'WALL JUMP',2.7,(.9,.95,1,1)).setPos(-11.5,-15.5,2.7)
        self._world_text(self.render,'DARK CAVE',7.7,(.9,.95,1,1)).setPos(21,10,7.7)
        self.chests=[]
        for x,y,secret in [(-11.5,-2,False),(22,24,True)]:
            root=(self.cave_root if secret else self.render).attachNewNode('interactable-chest');root.setPos(x,y,0)
            box=create_cube(root,'chest-box',(.36,.22,.08,1));box.setPos(0,0,.38);box.setScale(.95,.72,.76)
            lid=create_cube(root,'chest-lid',(.51,.32,.12,1));lid.setPos(0,0,.82);lid.setScale(1.02,.79,.16)
            latch=create_cube(root,'chest-latch',(.82,.64,.22,1));latch.setPos(0,-.405,.68);latch.setScale(.14,.05,.21)
            self.chests.append(dict(root=root,secret=secret,visible=not secret,opened=False))
            if secret:root.hide()

    def try_interact(self):
        life = getattr(self, 'player_life', None)
        if life is not None and life.request_revive():return True
        if getattr(getattr(self, 'options', None), 'visible', False):return True
        if hasattr(self,'inventory') and self.inventory.visible:return False
        from npcs import dialogue_open, on_item_acquired, ui_visible, try_interact_npc
        # A live speech card owns E while it is open. Otherwise a nearby chest,
        # door, or wall hang can steal the key before the dialogue advances.
        if dialogue_open(self):return try_interact_npc(self)
        # The quest log is modal but has no E action. Consume the key so it
        # cannot fall through to an equipped utility tool (for example the
        # illuminator) or a world object underneath the overlay.
        if ui_visible(self):return True
        shop = getattr(self, 'shop_controller', None)
        if shop is not None and shop.handle_input('e'):
            return True
        for chest in self.chests:
            position=chest['root'].getPos(self.render)
            if (not chest['opened'] and chest['visible'] and abs(self.player_z-position.z)<1.4
                and Vec2(self.player_x-position.x,self.player_y-position.y).length()<1.55):
                if chest.get('storage'):
                    if not self.reference_world.buildings.storage_available(chest):continue
                    self.inventory.open_storage(chest['lid'])
                    return True
                chest['opened'] = True
                self.interactions += 1
                if chest.get('item'):
                    chest['lid'].setP(-76.)
                    on_item_acquired(self, chest['item'])
                else:
                    chest['root'].hide()
                self.show_notice('상자를 열었습니다.');return True
        if self.reference_world is not None and self.reference_world.navigation is not None:
            if self.reference_world.navigation.try_interact():return True
        if try_interact_npc(self):return True
        return False

    def show_notice(self,text):
        history=getattr(self,'notice_history',None)
        if text and history is not None and (not history or history[-1]!=text):history.append(text)
        if hasattr(self,'notice_overlay'):self.notice_overlay.setText(text)
        self.status_remaining=2.5

    def _build_player(self) -> None:
        self.player_root = self.render.attachNewNode("player-root")
        model_path = EMPEROR_MODEL_PATH if self.equipped_armor == "emperor" else MODEL_PATH
        self.actor = Actor(Filename.fromOsSpecific(str(model_path)))
        load_animation(self.actor)
        load_charge_animations(self.actor)
        self.actor.loadAnims({'WallHang':Filename.fromOsSpecific(str(PACK/'animations/WallHang.bam'))})
        self.actor.bindAllAnims()
        if self.actor.isEmpty():
            raise RuntimeError(f"캐릭터 모델을 불러오지 못했습니다: {model_path}")
        self.actor.reparentTo(self.player_root)
        self.actor.setColorScale(1.35, 1.35, 1.35, 1)
        # Rotate the gameplay root, not the animated model.  Imported root-bone
        # animation can overwrite the Actor transform every frame.
        self.actor.setH(0)
        self.player_root.setH(self.facing_heading)

        body = CollisionNode("player-body-hitbox")
        body.addSolid(CollisionCapsule(0, 0, 0.32, 0, 0, 1.40, PLAYER_RADIUS))
        body.setFromCollideMask(BitMask32.allOff())
        body.setIntoCollideMask(BitMask32.bit(0))
        self.body_hitbox = self.player_root.attachNewNode(body)

        attack = CollisionNode("weapon-impact-hitbox")
        attack.setFromCollideMask(BitMask32.bit(1))
        attack.setIntoCollideMask(BitMask32.allOff())
        # pickaxe_control contains zero-scale visibility keys in the imported
        # animation.  A rigid weapon must use the stable right-hand socket.
        self.weapon_control = self.actor.exposeJoint(None, "modelRoot", "weapon_socket.R")
        if self.weapon_control.isEmpty():
            self.weapon_control = self.actor.exposeJoint(None, "modelRoot", "hand.R")
        self.attack_hitbox = self.player_root.attachNewNode(attack)
        self.hitbox_visual = create_cube(self.attack_hitbox, "weapon-impact-preview", (1, 0.16, 0.02, 0.24))
        self.hitbox_visual.setTransparency(TransparencyAttrib.MAlpha)
        self.hitbox_visual.setDepthWrite(False)
        self.hitbox_visual.setShaderOff()
        self.hitbox_visual.setBin("transparent", 30)
        self._configure_weapon_hitbox()
        self._set_attack_hitbox(False)
        self.player_root.setPos(self.player_x, self.player_y, self.player_z)

    def equip_armor(self, armor: str) -> None:
        """Swap the equipped mesh while preserving movement and animation phase."""
        self.equipment.equip_armor('A06' if armor=='emperor' else None if armor=='none' else armor)

    def _configure_weapon_hitbox(self) -> None:
        """Match the entire equipped pickaxe in its animated control space."""
        self.weapon_node = self.actor.find("**/Pickaxe_Equipped")
        bounds = (self.weapon_node.getTightBounds(self.weapon_control)
                  if not self.weapon_node.isEmpty() and not self.weapon_control.isEmpty() else None)
        if bounds:
            minimum, maximum = bounds
            size = maximum - minimum
            center = (minimum + maximum) * 0.5
        else:
            size = Vec3(0.18, 0.75, 1.35)
            center = Point3(0, 0, 0)
        self.weapon_reach = max(size.x, size.y, size.z)
        self.attack_hitbox.setPos(center)
        self.weapon_hitbox_size = Vec3(max(0.12, size.x), max(0.12, size.y), max(0.12, size.z))
        self._resize_weapon_hitbox(self.weapon_hitbox_size)

    def _resize_weapon_hitbox(self, size: Vec3) -> None:
        self.weapon_hitbox_size = size
        node = self.attack_hitbox.node()
        node.clearSolids()
        node.addSolid(CollisionBox(Point3(0, 0, 0), size.x * 0.5, size.y * 0.5, size.z * 0.5))
        self.hitbox_visual.setScale(size)

    def _world_text(self, parent, text, height, color):
        label = TextNode('world-label')
        if not hasattr(self,'world_label_font'):
            self.world_label_font=self.loader.loadFont(Filename.fromOsSpecific('C:/Windows/Fonts/malgun.ttf').getFullpath())
        label.setFont(self.world_label_font);label.setShadow(.035,.035);label.setShadowColor(0,0,0,.8)
        label.setText(text)
        label.setAlign(TextNode.ACenter)
        label.setTextColor(*color)
        node = parent.attachNewNode(label)
        node.setPos(0, 0, height)
        node.setScale(0.25)
        node.setBillboardPointEye()
        node.setLightOff()
        node.setShaderOff()
        node.hide(BitMask32.bit(2))
        return node

    def _build_dummies(self):
        from monsters.visuals import make_projectile_visual
        self.monster_projectiles=[]
        self.monster_projectile_visual=lambda kind,parent:make_projectile_visual(self,kind,parent)
        if self.reference_world is not None:
            self.reference_world.populate()
            return
        self.dummies = []
        for x, y, hostile in ((0, 3, False), (4, -3, True)):
            root = self.render.attachNewNode('training-dummy')
            root.setPos(x, y, 0)
            color = (0.75, 0.22, 0.12, 1) if hostile else (0.8, 0.62, 0.22, 1)
            for name, pos, size in (
                    ('post', (0, 0, 0.7), (0.18, 0.18, 1.4)),
                    ('torso', (0, 0, 1.25), (0.8, 0.45, 0.85)),
                    ('head', (0, 0, 1.95), (0.45, 0.45, 0.45)),
                    ('arms', (0, 0, 1.5), (1.5, 0.18, 0.18))):
                part = create_cube(root, name, color)
                part.setPos(*pos)
                part.setScale(*size)
            self._world_text(root, 'HIT TEST' if hostile else 'DAMAGE TEST', 2.5, (1, 1, 1, 1))
            hp_label = self._world_text(root, 'HP 10000', 2.25, (.9, .95, 1, 1))
            self.dummies.append(dict(root=root, hostile=hostile, cooldown=0.0, damage=0,
                                     max_health=10000., health=10000., health_label=hp_label,
                                     home_position=Vec3(x,y,0), floor_z=0., grounded=True,
                                     velocity=Vec3(0)))

    def _build_interface(self) -> None:
        self.hud=self.aspect2d.attachNewNode('game-hud')
        self.debug_hud=self.hud.attachNewNode('optional-control-help')
        common = dict(parent=self.debug_hud,font=self.loader.loadFont(Filename.fromOsSpecific("C:/Windows/Fonts/malgun.ttf").getFullpath()), align=TextNode.ALeft, shadow=(0.02, 0.04, 0.06, 1))
        title = 'PYTHON 3D TEST' if self.reference_world is None else '지역 미리보기'
        OnscreenText(text=title, pos=(-1.30, 0.90), scale=0.055, fg=(1, 1, 1, 1), **common)
        OnscreenText(text="WASD 이동 | Space 점프 | 좌클릭 공격 | 우클릭 시점 | O 옵션",
                     pos=(-1.30, 0.81), scale=0.041, fg=(1, 0.94, 0.62, 1), **common)
        OnscreenText(text="Q 올려치기 / 차지 중 돌진베기 | F 차지 | E 도구", pos=(-1.30, 0.64),
                     scale=0.039, fg=(1, 0.80, 0.75, 1), **common)
        self.armor_overlay = OnscreenText(text="갑옷: 제왕의 갑옷", pos=(-1.30, 0.57),
                                          scale=0.039, fg=(1, 0.80, 0.75, 1), **common)
        self.state_overlay = OnscreenText(text="STATE: IDLE", pos=(-1.30, 0.73), scale=0.041,
                                          fg=(0.80, 1, 0.86, 1), **common)
        OnscreenText(text="C 곡괭이 강림(차징) | Shift+C 비차징 비교", pos=(-1.30, 0.49),
                     scale=0.039, fg=(1, 0.55, 0.55, 1), **common)
        OnscreenText(text='X 분신 | 작은 곡괭이: E 유지 + Space 벽 점프',pos=(-1.30,.42),scale=.035,fg=(.88,.9,.94,1),**common)
        reset_label='T 체력·몬스터 복구' if self.reference_world is not None else 'T 테스트 체력·허수아비 복구'
        OnscreenText(text=reset_label,pos=(-1.30,.29),scale=.032,fg=(.75,.8,.86,1),**common)
        self.notice_overlay=OnscreenText(parent=self.hud,text='',pos=(0,-.89),scale=.045,font=common['font'],fg=(1,.95,.75,1),mayChange=True)
        self.health_overlay=OnscreenText(parent=self.hud,text='',pos=(-1.30,.35),scale=.035,
                                        font=common['font'],align=TextNode.ALeft,fg=(1,.9,.85,1),mayChange=True)
        self.region_overlay=OnscreenText(parent=self.hud,text='',pos=(-1.30,-.76),scale=.033,
                                        font=common['font'],align=TextNode.ALeft,fg=(.92,.95,1,1),mayChange=True)
        if self.reference_world is not None:
            self.debug_hud.hide()
            self.health_overlay.setPos(-1.65,.90)
            self.region_overlay.setPos(-1.65,.81)
            for text in (self.health_overlay,self.region_overlay):
                text.setFg((.04,.04,.04,1));text.setShadow((1,1,1,1))
            self.reference_world.update_hud()
        from player_hud import HealthMeter,EnemyHealthMeter
        self.health_bar = HealthMeter(self, common['font'])
        self.enemy_health_bar = EnemyHealthMeter(self)
        from shops import ShopController
        from shops.panel import ShopPanel
        self.shop_controller = ShopController(self, ShopPanel(self, common['font']))
        self.taskMgr.add(self.shop_controller.tick, 'shop-counter', sort=10)
