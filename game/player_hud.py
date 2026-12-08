"""Always-visible health meter, separate from optional debugging text."""
import math
from pathlib import Path

from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenText import OnscreenText
from direct.showbase.DirectObject import DirectObject
from panda3d.core import Filename, Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter, TextNode


class HealthMeter(DirectObject):
    def __init__(self, game, font):
        super().__init__()
        self.game = game
        self.root = game.hud.attachNewNode('player-health-meter')
        self.root.setBin('fixed', 10)
        self.track = DirectFrame(parent=self.root, frameSize=(0,.34,0,.006),
                                 frameColor=(.24,.24,.24,1))
        self.fill = DirectFrame(parent=self.root, frameSize=(0,.34,0,.006),
                                frameColor=(.69,.035,.045,1))
        font_path = Path(__file__).resolve().parent / 'assets/fonts/NotoSerifKR-Bold.otf'
        money_font = game.loader.loadFont(Filename.fromOsSpecific(str(font_path)).getFullpath())
        self.money = OnscreenText(parent=self.root, text='', pos=(0,-.045), scale=.042,
                                  font=money_font or font, align=TextNode.ALeft, fg=(.03,.03,.03,1),
                                  shadow=(1,1,1,.8), mayChange=True)
        self.value = None
        self.gold = None
        self.accept('window-event', self.resize)
        self.resize(game.win)
        self.update()

    def resize(self, window):
        if window == self.game.win:
            aspect = window.getXSize()/max(1,window.getYSize())
            self.root.setPos(-aspect+.035, 0, .935)
            self.game.health_overlay.hide()
            self.game.region_overlay.hide()

    def update(self):
        maximum = max(0., float(self.game.max_health))
        current = max(0., min(maximum, float(self.game.health)))
        value = current, maximum
        gold=int(getattr(self.game,'gold',0))
        if gold!=self.gold:
            self.money.setText(f'{gold} 골드')
            self.gold=gold
        if value == self.value:
            return
        self.value = value
        fraction = current/maximum if maximum else 0.
        self.fill.setSx(max(.00001, fraction))
        self.fill.hide() if fraction == 0 else self.fill.show()

    def destroy(self):
        self.ignoreAll()
        for widget in (self.track,self.fill):
            widget.destroy()
        self.root.removeNode()


class EnemyHealthMeter:
    """Original-style lower-screen red line for the last enemy struck."""
    def __init__(self,game):
        self.game=game;self.target=None;self.remaining=0.
        self.root=game.hud.attachNewNode('opponent-health-line')
        self.root.setPos(-.7,0,-.88)
        self.track=DirectFrame(parent=self.root,frameSize=(0,1.4,0,.025),frameColor=(.43,.43,.43,1))
        self.fill=DirectFrame(parent=self.root,frameSize=(0,1.4,0,.025),frameColor=(.66,.035,.045,1))
        self.skull = self.root.attachNewNode(self._skull_geometry())
        self.skull.setPos(-.105,0,.0125)
        self.skull.setTwoSided(True)
        self.root.hide()

    @staticmethod
    def _skull_geometry():
        data = GeomVertexData('enemy-health-skull', GeomVertexFormat.getV3c4(), Geom.UHStatic)
        vertices = GeomVertexWriter(data, 'vertex')
        colors = GeomVertexWriter(data, 'color')
        faces = GeomTriangles(Geom.UHStatic)

        def ellipse(cx, z, rx, rz, color, depth=0.):
            base = vertices.getWriteRow()
            for i in range(20):
                angle = math.tau * i / 20
                vertices.addData3(cx + rx * math.cos(angle), depth, z + rz * math.sin(angle))
                colors.addData4(*color)
            for i in range(1, 19):
                faces.addVertices(base, base + i, base + i + 1)

        bone, socket = (.91,.91,.89,1), (.07,.07,.075,1)
        ellipse(0, -.020, .023, .021, bone)
        ellipse(0, .010, .039, .032, bone, -.001)
        for side in (-1, 1):
            ellipse(side * .016, .005, .010, .010, socket, -.002)
        ellipse(0, -.010, .0045, .006, socket, -.002)
        for x in (-.009, 0., .009):
            ellipse(x, -.034, .0015, .006, socket, -.002)
        geometry = Geom(data)
        geometry.addPrimitive(faces)
        node = GeomNode('enemy-health-skull')
        node.addGeom(geometry)
        return node

    def on_damage(self,target):
        self.target=target;self.remaining=5. if target['health']>0 else .65
        self.root.show();self.update(0.)

    def clear(self):
        self.target=None;self.remaining=0.;self.root.hide()

    def update(self,dt):
        if self.target is None:return
        self.remaining -= dt
        if self.remaining <= 0. or self.target['root'].isEmpty():
            self.clear();return
        health=max(0.,self.target['health']);maximum=max(1.,self.target['max_health'])
        self.fill.setSx(max(.00001,min(1.,health/maximum)))
        self.fill.show() if health>0 else self.fill.hide()

    def destroy(self):
        for widget in (self.track,self.fill):widget.destroy()
        self.root.removeNode()
