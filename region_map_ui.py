"""The original main-frame-25 world selector as a real 3-D panorama (never a flat screenshot)."""
from dataclasses import dataclass
import json

from panda3d.core import TextNode
from story_ui import ModalScreen, ROOT, INK, RED, PAPER


@dataclass(frozen=True)
class Destination:
    name: str
    source: str
    region: str
    point: tuple
    regions: tuple


# Marker positions and order: original root frame 25 / d1..d10 instances. Names: project place names (D-2, 2026-11-29).
# fy/gs/gi travel straight to the canonical original rooms (fy1, gs1, gi1; root split 2026-11-28); the legacy
# aliases night_forest / flower_arena / canopy_gorge / rock_canyon stay in each group for old saves.
DESTINATIONS = (
    Destination('바닷가 마을', '마을2', 'village', (100.25, 349.4), ('village', 'shop_interior', 'training_room')),
    Destination('너른 들', 'fy1', 'fy1', (172.25, 339.15), ('fy1', 'fy2', 'fy3', 'fy4', 'night_forest', 'flower_arena')),
    Destination('네 갈래 숲', 'gs1', 'gs1', (275.3, 329.5), ('gs1', 'gs2', 'gs3', 'gs4', 'canopy_gorge')),
    Destination('구름재', 'sn1', 'forest_ridge', (361.75, 287.05), ('forest_ridge', 'cave_approach', 'dark_den')),
    Destination('매바위 협곡', 'gi1', 'gi1', (444.75, 296.65), ('gi1', 'gi2', 'gi3', 'gi4', 'rock_canyon')),
    Destination('성벽 도시', '마을3_1', 'city', (536.35, 326.25), ('city', 'cathedral', 'inn', 'tavern')),
    Destination('고요 호수', 'wt1', 'coastal_plain', (647.55, 330.), ('coastal_plain', 'seabed', 'white_maze')),
    Destination('버려진 광산', 'mi1', 'mountain_mine', (765.25, 308.05), ('mountain_mine', 'mine_interior')),
    Destination('마귀 요새', 'br1', 'fort', (876.35, 287.7), ('fort', 'floating_castle', 'floating_islands')),
    Destination('뜬섬', 'su1', 'crystal_arena', (951.35, 170.7), ('crystal_arena', 'royal_castle', 'throne', 'final_arena')),
)


def destination_index(region):
    return next((index for index, entry in enumerate(DESTINATIONS) if region in entry.regions), None)


def crosses_region(origin, target):
    a, b = destination_index(origin), destination_index(target)
    return a is not None and b is not None and a != b


def unlocked(index, *, stage=1, visited=(), preview=False):
    # Original new-game stage=1; selector clamps to [1, stage+1]. Previously
    # visited areas stay available. Preview mode exposes the existing builds.
    return preview or index <= max(1, stage) or any(r in visited for r in DESTINATIONS[index].regions)


# ---------------------------------------------------------------- 3-D world selector scene
# [SWF root frame 25 / sprites 233+1141; extracted reference image retired to pygame_제작자료/assets/ui_story_retired_20261129] the original selector is a side
# panorama of the continent seen from the sea: village hill, plain, forest clump, jagged range with the
# canyon, the walled city, a flat lake, the mine plateau, the demon base and the tall horned tower, a
# floating island beside the sun, big clouds at both ends, scalloped sea in front. Rebuilt here as real
# geometry (no flat screenshot); 1 original root pixel = 0.1 m, x = (root_x + 24) * 0.1, height from the
# silhouette in the source art. Depth (Y) is designed.
PX = .1


def _mx(root_x):
    return (root_x + 24.) * PX


PROFILE = [(0, -1.), (60, -.4), (100, 1.5), (124, 3.2), (170, 3.4), (196, 3.), (240, 3.3), (300, 4.2), (350, 4.8),
           (380, 8.), (400, 6.5), (420, 9.5), (440, 7.), (465, 9.), (490, 6.5), (510, 8.), (528, 3.8), (560, 3.),
           (600, 2.6), (622, 1.1), (705, 1.1), (745, 3.5), (785, 7.5), (850, 8.), (900, 8.2), (950, 8.6), (975, 9.),
           (1040, 8.), (1100, 5.), (1130, .5), (1244, -1.)]


def ground(x, y=0.):
    ix = x / PX
    h = PROFILE[-1][1]
    for (x0, h0), (x1, h1) in zip(PROFILE, PROFILE[1:]):
        if x0 <= ix <= x1:
            t = (ix - x0) / (x1 - x0)
            h = h0 + (h1 - h0) * (t * t * (3 - 2 * t))
            break
    fall = max(0., min(1., (y + 4.) / 10.)) * max(0., min(1., (46. - y) / 14.))   # shore in front, fades behind
    return -1.2 + (h + 1.2) * fall


class MapScene:
    SKY = (.915, .915, .915, 1)

    def __init__(self, game):
        from panda3d.core import (NodePath, Camera, PerspectiveLens, AmbientLight, DirectionalLight)
        self.game = game
        self.root = NodePath('world-map-3d')
        lens = PerspectiveLens()
        lens.setFov(42)
        lens.setNearFar(1., 900.)
        self.lens = lens
        cam = Camera('world-map-camera', lens)
        self.camera = self.root.attachNewNode(cam)
        self.region = game.win.makeDisplayRegion()
        self.region.setSort(5)                         # over the game view, under the 2-D overlay
        self.region.setCamera(self.camera)
        self.region.setClearColor(self.SKY)
        self.region.setClearColorActive(True)
        self.region.setClearDepthActive(True)
        self.region.setActive(False)
        amb = AmbientLight('map-ambient')
        amb.setColor((.5, .5, .5, 1))
        sun = DirectionalLight('map-sun')
        sun.setColor((.62, .62, .62, 1))
        sun_np = self.root.attachNewNode(sun)
        sun_np.setHpr(25, -40, 0)
        self.root.setLight(self.root.attachNewNode(amb))
        self.root.setLight(sun_np)
        self.anchors = []
        self._build()
        self.focus = self.anchors[0][0] if self.anchors else 0.
        self.time = 0.

    # -------- tiny mesh kit (flat shaded, vertex colours) --------
    def _mesh(self, name, tris, color, parent=None, unlit=False):
        from panda3d.core import (GeomVertexFormat, GeomVertexData, GeomVertexWriter, GeomTriangles, Geom,
                                  GeomNode, Vec3)
        data = GeomVertexData(name, GeomVertexFormat.getV3n3c4(), Geom.UHStatic)
        vw, nw, cw = (GeomVertexWriter(data, k) for k in ('vertex', 'normal', 'color'))
        prim = GeomTriangles(Geom.UHStatic)
        i = 0
        for a, b, c in tris:
            a, b, c = Vec3(*a), Vec3(*b), Vec3(*c)
            n = (b - a).cross(c - a)
            n = n.normalized() if n.length() > 1e-9 else Vec3(0, 0, 1)
            for p in (a, b, c):
                vw.addData3(p)
                nw.addData3(n)
                cw.addData4(*color)
            prim.addVertices(i, i + 1, i + 2)
            i += 3
        geom = Geom(data)
        geom.addPrimitive(prim)
        node = GeomNode(name)
        node.addGeom(geom)
        np_ = (parent or self.root).attachNewNode(node)
        np_.setTwoSided(True)
        if unlit:
            np_.setLightOff(1)
        return np_

    def box(self, name, c, s, color, **kw):
        x, y, z = c
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        v = [(x + dx * hx, y + dy * hy, z + dz * hz) for dz in (-1, 1) for dy in (-1, 1) for dx in (-1, 1)]
        q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return self._mesh(name, [t for a, b, c2, d in q for t in ((v[a], v[b], v[c2]), (v[a], v[c2], v[d]))], color, **kw)

    def cone(self, name, base, radius, height, color, segs=7, lean=(0., 0.), jag=0., **kw):
        import math
        x, y, z = base
        tip = (x + lean[0], y + lean[1], z + height)
        ring = []
        for k in range(segs):
            a = 2 * math.pi * k / segs
            r = radius * (1 + jag * math.sin(k * 2.7))
            ring.append((x + r * math.cos(a), y + r * math.sin(a), z))
        tris = [(ring[k], ring[(k + 1) % segs], tip) for k in range(segs)]
        tris += [(ring[(k + 1) % segs], ring[k], (x, y, z)) for k in range(segs)]
        return self._mesh(name, tris, color, **kw)

    def blob(self, name, c, r, color, segs=10, rings=6, **kw):
        import math
        x, y, z = c
        pts = [[(x + r[0] * math.sin(math.pi * j / rings) * math.cos(2 * math.pi * i / segs),
                 y + r[1] * math.sin(math.pi * j / rings) * math.sin(2 * math.pi * i / segs),
                 z + r[2] * math.cos(math.pi * j / rings)) for i in range(segs)] for j in range(rings + 1)]
        tris = []
        for j in range(rings):
            for i in range(segs):
                a, b = pts[j][i], pts[j][(i + 1) % segs]
                c2, d = pts[j + 1][(i + 1) % segs], pts[j + 1][i]
                tris += [(a, d, c2), (a, c2, b)]
        return self._mesh(name, tris, color, **kw)

    def house(self, x, y, s=1., color=(.62, .62, .62, 1)):
        z = ground(x, y)
        self.box('MapHouse', (x, y, z + .45 * s), (1.0 * s, .9 * s, .9 * s), color)
        r = (.4, .4, .4, 1)
        a, b = (x - .6 * s, y - .5 * s, z + .9 * s), (x + .6 * s, y - .5 * s, z + .9 * s)
        c, d = (x - .6 * s, y + .5 * s, z + .9 * s), (x + .6 * s, y + .5 * s, z + .9 * s)
        p, q = (x, y - .5 * s, z + 1.45 * s), (x, y + .5 * s, z + 1.45 * s)
        self._mesh('MapRoof', [(a, b, p), (d, c, q), (a, p, q), (a, q, c), (b, d, q), (b, q, p)], r)

    # -------- the panorama --------
    def _build(self):
        import math
        import random
        rnd = random.Random(1141)
        land, rock, dark = (.8, .8, .8, 1), (.86, .86, .86, 1), (.45, .45, .45, 1)
        # terrain ribbon (x 0..124 m, depth -4..46 m)
        xs = [k * .8 for k in range(0, 157)]
        ys = [-4 + k * 2. for k in range(26)]
        tris = []
        for j in range(len(ys) - 1):
            for i in range(len(xs) - 1):
                p = [(xs[i + a], ys[j + b], ground(xs[i + a], ys[j + b])) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
                tris += [(p[0], p[1], p[2]), (p[0], p[2], p[3])]
        self._mesh('MapLand', tris, land)
        # scalloped sea in front + far water behind
        sea = []
        for j in range(30):
            y0, y1 = -70 + j * 2.4, -70 + (j + 1) * 2.4
            for i in range(90):
                x0, x1 = -60 + i * 3., -60 + (i + 1) * 3.
                z0 = -.6 + .35 * abs(math.sin(x0 * .55 + j))
                z1 = -.6 + .35 * abs(math.sin(x1 * .55 + j))
                sea += [((x0, y0, -.6), (x1, y0, -.6), (x1, y1, z1)), ((x0, y0, -.6), (x1, y1, z1), (x0, y1, z0))]
        self.sea = self._mesh('MapSea', sea, (.72, .72, .72, 1))
        self.box('MapFarWater', (62, 120, -1.3), (600, 170, .2), (.88, .88, .88, 1), unlit=True)
        # 1 village on the hill
        for k, (dx, dy) in enumerate(((-1.6, 2), (0, 3.5), (1.6, 1.8), (.4, 6))):
            self.house(_mx(100.25) + dx, dy, .9)
        # 2 plain: low grass tufts and a signpost
        for k in range(14):
            x, y = _mx(172.25) + rnd.uniform(-3, 3), rnd.uniform(0, 10)
            self.cone('MapGrass', (x, y, ground(x, y)), .25, .5, (.7, .7, .7, 1), segs=4)
        self.box('MapSignPost', (_mx(172.25), 1.5, ground(_mx(172.25), 1.5) + .6), (.12, .12, 1.2), dark)
        # 3 forest clump (dark round crowns)
        for k in range(16):
            x, y = _mx(275.3) + rnd.uniform(-4.5, 4.5), rnd.uniform(0, 9)
            z = ground(x, y)
            self.box('MapTrunk', (x, y, z + .6), (.25, .25, 1.2), dark)
            self.blob('MapCrown', (x, y, z + 1.7), (1.1, 1.1, .9), (.52, .52, .52, 1), segs=8, rings=5)
        # 4/5 jagged range and the canyon (SWF silhouette peaks)
        for k in range(26):
            x = _mx(345) + k * .7 + rnd.uniform(-.3, .3)
            y = rnd.uniform(3, 22)
            h = 4 + 5 * abs(math.sin(k * 1.9)) + (3 if 6 < k < 12 else 0)
            self.cone('MapPeak', (x, y, ground(x, y) - 1), 2.2 + rnd.uniform(0, 1.2), h, rock, segs=6, jag=.25,
                      lean=(rnd.uniform(-.6, .6), 0))
        cx = _mx(444.75)
        for side in (-1, 1):                                   # canyon: two jagged rock walls with a gorge between
            for k in range(4):
                self.cone('MapCanyonWall', (cx + side * (1.6 + .5 * (k % 2)), 2 + k * 2.2, ground(cx, 2 + k * 2.2) - 1),
                          1.5, 6.5 + k % 2, (.8, .8, .8, 1), segs=4, jag=.15)
        # 6 city: houses, wall, small tower
        cx = _mx(536.35)
        for k in range(7):
            self.house(cx - 3 + k * 1.0, 1.5 + (k % 3) * 1.4, .8 + .15 * (k % 2), (.55, .55, .55, 1))
        self.box('MapCityTower', (cx + .3, 4, ground(cx, 4) + 2.4), (.9, .9, 4.8), (.5, .5, .5, 1))
        self.cone('MapCitySpire', (cx + .3, 4, ground(cx, 4) + 4.8), .65, 1.6, (.45, .45, .45, 1), segs=4)
        self.box('MapCityWall', (cx, -.3, ground(cx, 0) + .4), (8, .3, .8), (.6, .6, .6, 1))
        # 7 lake: flat bright water in the low land
        cx = _mx(647.55)
        self.blob('MapLake', (cx, 4, 1.05), (4.2, 5., .05), (.97, .97, .97, 1), segs=18, rings=3)
        # 8 mine plateau with an entrance and huts
        cx = _mx(765.25)
        self.box('MapMineMouth', (cx, 1.2, ground(cx, 1.2) - .2), (1.6, .6, 2.2), (.25, .25, .25, 1))
        for k in range(3):
            self.house(cx + 2 + k * 1.1, 3 + k, .6, (.6, .6, .6, 1))
        # 9 demon base: palisade and huts on the plateau
        cx = _mx(876.35)
        for k in range(9):
            self.cone('MapStake', (cx - 3 + k * .7, 1, ground(cx, 1)), .18, 1.4, dark, segs=4)
        for k in range(3):
            self.house(cx - 1.5 + k * 1.4, 4, .7, (.48, .48, .48, 1))
        # 10 the tall horned tower (부모리스 대륙)
        cx = _mx(951.35)
        base = ground(cx, 6)
        self.cone('MapTowerFoot', (cx, 6, base - 1), 3.2, 8, (.8, .8, .8, 1), segs=7, jag=.2)
        self.box('MapTower', (cx, 6, base + 10), (1.6, 1.6, 20), (.78, .78, .78, 1))
        for side in (-1, 1):
            self.cone('MapHorn', (cx + side * .6, 6, base + 19.5), .35, 4, (.74, .74, .74, 1), segs=5,
                      lean=(side * 1.4, 0))
        # floating island beside the sun (the demon base's sky castle)
        fx, fz = _mx(765.), 31.
        isl = self.cone('MapFloatingIsland', (fx, 18, fz), 3.2, -8.5, (.84, .84, .84, 1), segs=8, jag=.3)
        self.cone('MapFloatingSpire', (fx, 18, fz), 1.6, 5.5, (.84, .84, .84, 1), segs=6, jag=.2)
        for dx, dz in ((-4.5, -1.5), (4, -2.5)):
            self.cone('MapIslet', (fx + dx, 18, fz + dz), .7, -2., (.84, .84, .84, 1), segs=5)
        self.sun = self.blob('MapSun', (_mx(616), 90, 34), (3.4, .1, 3.4), (1, 1, 1, 1), segs=20, rings=10, unlit=True)
        # big clouds: left and right bookends, one behind the lake
        for cx, cy, cz, n, s in ((-6, 18, 2, 9, 3.4), (8, 30, 4, 6, 2.4), (130, 18, 3, 9, 3.6), (70, 34, 2.5, 5, 2.)):
            for k in range(n):
                self.blob('MapCloud', (cx + rnd.uniform(-2.5, 2.5) * s, cy + rnd.uniform(-1, 1) * s,
                                       cz + rnd.uniform(0, 2.2) * s), (1.6 * s, 1.2 * s, 1.1 * s), (1, 1, 1, 1),
                          segs=10, rings=6, unlit=True)
        # route between the ten destinations in original order: small dark stones on the ground
        stops = [(_mx(d.point[0]), 2.5) for d in DESTINATIONS]
        for (x0, y0), (x1, y1) in zip(stops, stops[1:]):
            n = max(2, int(abs(x1 - x0) / 1.2))
            for k in range(1, n):
                x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
                self.box('MapRouteDot', (x, y - 2, ground(x, y - 2) + .08), (.28, .28, .16), (.35, .35, .35, 1))
        for d in DESTINATIONS:
            x = _mx(d.point[0])
            top = max(ground(x, y) for y in (0., 2., 4., 6.)) + 1.6
            if d.source == 'su1':
                top = ground(x, 6) + 24.5
            self.anchors.append((x, 2.5, top))

    # -------- view --------
    def show(self):
        self.region.setActive(True)

    def hide(self):
        self.region.setActive(False)

    def destroy(self):
        self.hide()
        self.game.win.removeDisplayRegion(self.region)
        self.root.removeNode()

    def update(self, dt, selected):
        import math
        self.time += dt
        w, h = max(1, self.game.win.getXSize()), max(1, self.game.win.getYSize())
        self.lens.setAspectRatio(w / h)
        # wide panorama like the original selector; the camera only drifts toward the selected region
        tx = 30. + (self.anchors[selected][0] - 12.) * .75
        self.focus += (tx - self.focus) * min(1., dt * 3.)
        sway = math.sin(self.time * .25) * 1.5
        self.camera.setPos(self.focus + sway, -118., 9.)
        self.camera.lookAt(self.focus, 15., 12.)
        self.sea.setX(math.sin(self.time * .6) * .8)

    def project(self, point):
        """3-D point -> window pixels (x right, y down) or None when behind the camera."""
        from panda3d.core import Point2, Point3
        p = self.camera.getRelativePoint(self.root, Point3(*point))
        out = Point2()
        if p.y <= 0 or not self.lens.project(p, out):
            return None
        w, h = self.game.win.getXSize(), self.game.win.getYSize()
        return (out.x + 1) / 2 * w, (1 - out.y) / 2 * h


class RegionMap(ModalScreen):
    opaque_background = False
    def __init__(self, flow):
        super().__init__(flow, 'world-region-map')
        self.selected = 0
        self.portal = None
        self.message = ''
        self.scene = None
        self.markers = []

    def show(self, portal=None):
        self.portal = dict(portal) if portal else None
        self.message = ''
        region = (portal['to'] if portal and portal['to']!='world' else self.game.region_id)
        self.selected = self.initial_index(region)
        if self.scene is None:
            self.scene = MapScene(self.game)
            self.scene.focus = 30. + (self.scene.anchors[self.selected][0] - 12.) * .75
        self.scene.show()
        super().show()
        self.game.taskMgr.add(self._tick, 'world-map-3d')
        for event, delta in (('arrow_right', 1), ('arrow_left', -1), ('d', 1), ('a', -1)):
            self.bind(event, self.move, delta)
        self.bind('enter', self.travel)
        self.bind('e', self.travel)
        self.bind('escape', self.cancel)
        self.bind('m', self.cancel)
        self.draw()

    def initial_index(self, region):
        """Open marker for the requested region, else the current region's, else d1 (never a locked one)."""
        for candidate in (region, self.game.region_id):
            index = destination_index(candidate)
            if index is not None and self.available(index):
                return index
        return 0

    def available(self, index):
        nav = self.game.reference_world.navigation
        return unlocked(index, stage=self.flow.world_stage, visited=nav.visited,
                        preview=not self.game.story_started)

    def select(self, index):
        self.selected = index
        self.message = ''
        self.draw()

    def move(self, delta):
        # [SWF frame 25 / PlaceObject2_1146_31] the cursor is clamped to 1..던전+1 and never wraps.
        # Skip regions that are still locked (their markers are hidden) and stop at either end.
        index = self.selected + delta
        while 0 <= index < len(DESTINATIONS) and not self.available(index):
            index += delta
        if 0 <= index < len(DESTINATIONS):
            self.select(index)

    def _canvas(self, pixel):
        """Window pixels -> this screen's 1280x720 canvas (ModalScreen.resize letterboxing)."""
        w, h = max(1, self.game.win.getXSize()), max(1, self.game.win.getYSize())
        k = min(w / 1280, h / 720)
        return (pixel[0] - (w - 1280 * k) / 2) / k, (pixel[1] - (h - 720 * k) / 2) / k

    def _tick(self, task):
        if not self.visible or self.scene is None:
            return task.done
        self.scene.update(globalClock.getDt(), self.selected)
        self._place_markers()
        return task.cont

    def _place_markers(self):
        for index, (marker, arrow) in enumerate(self.markers):
            if marker is None:                        # locked region: no marker (frame 25 d{n}._visible = false)
                continue
            pixel = self.scene.project(self.scene.anchors[index])
            if pixel is None:
                marker.hide(); arrow.hide() if arrow else None
                continue
            x, y = self._canvas(pixel)
            y = max(y, 190.)                          # never under the title band (tall tower)
            marker.show(); marker.setPos(x - 18, 0, -(y - 18))
            if arrow:
                arrow.show(); arrow.setPos(x, -(y - 28))

    def draw(self):
        self.clear()
        # legibility bands over the 3-D view (same grey palette as the save screen)
        self.frame(frameSize=(0, 1280, -150, 0), frameColor=(PAPER[0], PAPER[1], PAPER[2], .78))
        self.frame(frameSize=(0, 1280, -720, -590), frameColor=(PAPER[0], PAPER[1], PAPER[2], .86))
        self.text('World map', 640, 72, 57, title=True, align=TextNode.ACenter)
        self.text('이동할 지역을 선택하세요' if self.portal else '지역 지도', 640, 109, 20, align=TextNode.ACenter)
        self.markers = []
        for index, entry in enumerate(DESTINATIONS):
            selected, available = index == self.selected, self.available(index)
            if not available:
                # [SWF frame 25 / PlaceObject2_1144_*] markers beyond the reached stage are invisible.
                self.markers.append((None, None))
                continue
            marker = self.button(str(index + 1), 0, 0, 36, 36, lambda i=index: self.select(i), selected=selected, size=16)
            marker['text_align'] = TextNode.ACenter
            marker['text_pos'] = (18, -24)
            arrow = None
            if selected:
                marker['frameColor'] = RED
                arrow = self.text('▼', 0, 0, 25, RED, align=TextNode.ACenter)
            elif not available:
                marker['frameColor'] = (.72, .72, .72, .8)
                marker['text_fg'] = (.44, .44, .44, 1)
            self.markers.append((marker, arrow))
        if self.scene is not None:
            self._place_markers()
        entry = DESTINATIONS[self.selected]
        self.text(entry.name, 640, 627, 29, align=TextNode.ACenter)
        title = self.game.reference_world.definitions[entry.region].get('title', entry.name)
        status = '이동 가능' if self.available(self.selected) else '아직 열리지 않은 지역'
        self.text(self.message or status + '  ·  ' + title, 640, 657, 17,
                  RED if self.message else INK, align=TextNode.ACenter)
        self.text('← → / A D 선택   클릭으로 선택   Enter / E 이동   Esc 돌아가기', 640, 698, 17, align=TextNode.ACenter)
        self.button('돌아가기', 72, 608, 170, 43, self.cancel)
        if self.portal:
            self.button('이동', 1040, 608, 168, 43, self.travel, selected=True)

    def travel(self):
        if not self.portal:
            self.message = '큰 지역으로 이어지는 출구에서 목적지를 선택해 이동할 수 있습니다.'
            return self.draw()
        if not self.available(self.selected):
            self.message = '현재 지역을 진행하면 다음 목적지가 열립니다.'
            return self.draw()
        self.flow.travel(self.portal, DESTINATIONS[self.selected].region)

    def hide(self):
        if self.scene is not None:
            self.scene.hide()
        self.game.taskMgr.remove('world-map-3d')
        super().hide()

    def destroy(self):
        if self.scene is not None:
            self.scene.destroy()
            self.scene = None
        super().destroy()

    def cancel(self):
        self.hide()
        self.flow.cancel_map(self.portal)
