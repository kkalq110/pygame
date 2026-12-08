"""Continuous indoor/outdoor collision, local room light and camera comfort."""
from panda3d.core import LColor,PointLight,NodePath
from building_geometry import INN_UPPER_FROM, INN_UPPER_Z, STORAGE_CHEST, contains, inn_points, parts, to_local, to_world, world_box
from game_world import Platform


class BuildingState:
    def __init__(self,world):
        self.world=world;self.game=world.game;self.buildings=world.current.get('buildings',[])
        self.inside=None
        self.storage=None
        light=PointLight('active-room-daylight');light.setColor(LColor(.75,.75,.75,1))
        light.setAttenuation((1,.025,.018))
        self.light=world.root.attachNewNode(light)
        self.lit=False

    def install_collision(self):
        for b in self.buildings:
            for piece in parts(b):
                if not piece['solid']:continue
                x,y,w,d,top,h=world_box(b,piece)
                floor=piece['name']=='Floor'
                p=Platform(x,y,w,d,top,h,not floor and h>2.9,(),None,not floor)
                self.game.platforms.append(p)
                if floor:self.world.terrain_platforms.append(p)

    def install_storage_chest(self):
        import gltf
        from game_assets import PACK

        for room in self.buildings:
            if room['id'] not in ('storage', 'inn'):continue
            lodging = room['id'] == 'inn'
            position = inn_points(room)['chest'] if lodging else to_world(room, STORAGE_CHEST)
            model = NodePath(gltf.load_model(str(PACK / 'items/storage_chest.glb')))
            model.reparentTo(self.world.root)
            model.setPos(*position)
            model.setH(room.get('heading', 0.))
            lid = model.find('**/StorageChestLid')
            if lid.isEmpty():raise ValueError('Equipment chest is missing its lid pivot')
            prompt = self.game._world_text(model, 'E  보관함', 1.14, (.95,.95,.94,1.))
            prompt.setX(-.74)
            prompt.hide()
            self.storage = dict(root=model, visible=True, opened=False, secret=False,
                                storage=True, lid=lid, room=room, prompt=prompt, lodging=lodging)
            self.game.chests.append(self.storage)

    def storage_available(self, chest):
        if self.inside is not chest['room']:
            return False
        if not chest['lodging']:
            return True
        flow = getattr(self.game, 'story_flow', None)
        return flow is not None and flow.respawn_home == {'region': 'city', 'room': 'inn_upstairs'}

    def update(self):
        g=self.game;position=(g.player_x,g.player_y,g.player_z)
        self.inside=next((b for b in self.buildings if contains(b,position)),None)
        if self.storage is not None:
            chest = self.storage
            point = chest['root'].getPos(g.render)
            available = self.storage_available(chest)
            near = available and abs(point.z-g.player_z) < 1.4 and (point.x-g.player_x)**2+(point.y-g.player_y)**2 < 2.3**2
            if near and g.health > 0 and not g.inventory.visible:chest['prompt'].show()
            else:chest['prompt'].hide()
            if available and chest['lodging'] and g.health > 0:
                _, local_y, local_z = to_local(self.inside, position)
                if local_y >= INN_UPPER_FROM and local_z >= INN_UPPER_Z - .05:
                    g.health = g.max_health
        if self.inside:
            b=self.inside;self.light.setPos(b['pos'][0],b['pos'][1],b['pos'][2]+b['height']-.5)
            if not self.lit:g.player_root.setLight(self.light);self.world.root.setLight(self.light);self.lit=True
        elif self.lit:
            g.player_root.clearLight(self.light);self.world.root.clearLight(self.light);self.lit=False

    def detach(self):
        if self.lit:self.game.player_root.clearLight(self.light)
        self.light.removeNode()
