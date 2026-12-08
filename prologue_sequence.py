"""3-D boat passage on the original Prologue stage; no game-state shortcuts."""
from __future__ import annotations

import json
import math
from pathlib import Path

ASSETS=Path(__file__).resolve().parent/'assets/cinematics/prologue'
DURATION=2157/60.  # original sprite1125 timeline, not recording playback speed
CAMERA_POS=(5.5,-38.,1.9);CAMERA_TARGET=(5.5,0.,2.5)
BODY=chr(10).join(('한 사람이 낯선 세계로 건너간다.','그곳에서 휘둘러질 곡괭이는','이제 당신의 손에 쥐어진다.','','기억하라 —','무엇이 무너지든','그 시작은 당신이다.'))   # project's own prologue text (2026-11-29: no original text copied)
TITLE='프롤로그'
FONT=Path(__file__).resolve().parent/'assets/fonts/NotoSerifKR-Bold.otf'   # OFL (assets/fonts/README.md)


HULL_TOP=1.0   # the original boat rides on top of the wave rows (half-moon fully visible)


def half_moon_hull(parent,length=4.2,beam=1.4,depth=.95,color=(.075,.075,.075,1)):   # linear ~ sRGB .3
    """SWF 1125: dark half-moon boat, flat top, round bottom; lies along X, bow at -X."""
    from panda3d.core import GeomVertexFormat,GeomVertexData,GeomVertexWriter,GeomTriangles,Geom,GeomNode
    data=GeomVertexData('hull',GeomVertexFormat.getV3c4(),Geom.UHStatic)
    vw,cw=GeomVertexWriter(data,'vertex'),GeomVertexWriter(data,'color')
    n,k=24,8;rows=[]
    for i in range(n+1):
        t=i/n;s=math.sqrt(max(0.,1-(2*t-1)**2))
        x=-length/2+length*t;row=[]
        for j in range(k+1):
            a=math.pi*j/k
            vw.addData3(x,math.cos(a)*beam/2*max(.08,s**.5),HULL_TOP-math.sin(a)*depth*s);cw.addData4(*color)
            row.append(i*(k+1)+j)
        rows.append(row)
    prim=GeomTriangles(Geom.UHStatic)
    for i in range(n):
        for j in range(k):
            a,b,c,d=rows[i][j],rows[i+1][j],rows[i+1][j+1],rows[i][j+1]
            prim.addVertices(a,b,c);prim.addVertices(a,c,d)
    for i in range(n):                                    # flat deck lid
        prim.addVertices(rows[i][0],rows[i][k],rows[i+1][k]);prim.addVertices(rows[i][0],rows[i+1][k],rows[i+1][0])
    geom=Geom(data);geom.addPrimitive(prim);node=GeomNode('OriginalHalfMoonBoat');node.addGeom(geom)
    hull=parent.attachNewNode(node);hull.setTwoSided(True);hull.setShaderOff(1);hull.setLightOff(1);hull.setFogOff(1)
    return hull


class PrologueSequence:
    def __init__(self,game):
        self.game=game;self.restored=False
        self.root=self.ui=self.skip_anchor=self.swimmer=self.weapon=None
        self.hidden=[]
        try:self._build(game)
        except Exception:
            self.finish()
            raise

    def _build(self,game):
        import gltf
        from panda3d.core import NodePath,Vec3,Fog
        from direct.gui.DirectGui import DirectFrame,DirectButton
        from direct.gui.OnscreenText import OnscreenText
        from npcs.visuals import NPCVisual
        from npcs.roster import get
        self.game=game;self.elapsed=0.;self.complete=False;self.restored=False
        stage=json.loads((ASSETS/'stage.json').read_text(encoding='utf-8'))
        model=NodePath(gltf.load_model(str(ASSETS/'world.glb')))
        self.camera=game.camera.getTransform();self.fov=game.camLens.getFov();self.near=game.camLens.getNear()
        self.sun=game.sun_light_np.getTransform();self.background=game.getBackgroundColor()
        self.sun_color=game.sun_light_np.node().getColor();self.ambient=game.ambient_np.node().getColor()
        self.player_parent=game.player_root.getParent();self.player_transform=game.player_root.getTransform()
        self.player_hidden=game.player_root.isHidden();self.hud_hidden=game.hud.isHidden()
        nodes=[game.reference_world.root,*[r['root'] for r in game.monsters],*[r['root'] for r in game.npcs],
               game.reference_world.navigation.fx]
        self.hidden=[(n,n.isHidden()) for n in nodes]
        for n,_ in self.hidden:n.hide()
        game.hud.hide()
        self.root=game.render.attachNewNode('original-prologue-3d')
        model.reparentTo(self.root);model.setShader(game.reference_world.terrain_shader,0)
        fog=Fog('prologue-white-haze');fog.setColor(1.9,1.9,1.9);fog.setExpDensity(.003)
        model.setFog(fog)
        # [SWF 1125 f600 / fa5YuBMMcn8 3:45-4:00] side view: boat across the frame, bow (and the swimming
        # zombie towing it) on the left, the hero standing at the right end with the pickaxe raised.
        boat=self.root.find('**/PrologueBoat')
        if not boat.isEmpty():boat.hide()                  # replaced by the original's half-moon hull below
        self.boat=half_moon_hull(self.root)
        for cloud in self.root.findAllMatches('**/Cloud*'):   # flat white puffs sitting on the horizon
            cloud.setZ(-10);cloud.setShaderOff(1);cloud.setLightOff(1);cloud.setTextureOff(1);cloud.setMaterialOff(1)
            cloud.setColor(1,1,1,1,1);cloud.setFogOff(1)
            cloud.setColorScale(5,5,5,1)               # same HDR white as the sky (tone-mapped pipeline)
        sea=self.root.find('**/ProloguSea*')
        if not sea.isEmpty():sea.setSz(3.)                 # scalloped rows read at this distance (SWF 1125)
        self.deck=HULL_TOP
        game.player_root.reparentTo(self.root);game.player_root.setPos(1.35,0,HULL_TOP)
        game.player_root.setH(-90);game.player_root.show()
        game._play_animation('Idle',restart=True)
        game.actor.stop();game.actor.pose('Attack',0);game.actor.update(force=True)
        hand=game.actor.exposeJoint(None,'modelRoot','hand.R')
        self.weapon=game.equipment.templates['W00'].copyTo(hand)
        self.weapon.setHpr(0,0,90)
        # SWF 1125: hero stands upright holding the pickaxe up. Keep the raised pickaxe angle of Attack f0,
        # but put the body in the upright Idle pose.
        quat=self.weapon.getQuat(game.render)
        game.actor.pose('Idle',0);game.actor.update(force=True)
        self.weapon.setQuat(game.render,quat)
        self.swimmer_root=self.root.attachNewNode('swimming-zombie')
        self.swimmer=NPCVisual(game,'hunched_zombie',get('hunched_zombie'),self.swimmer_root)
        self.swimmer.node.setH(-90);self.swimmer.play('Move' if 'Move' in getattr(self.swimmer,'available',()) else 'Idle')
        game.setBackgroundColor(5,5,5,1)
        game.sun_light_np.setPos(10,-15,40);game.sun_light_np.lookAt(0,0,0)
        game.sun_light_np.node().setColor((2.4,2.4,2.4,1));game.ambient_np.node().setColor((.35,.35,.35,1))
        # Far, low, square-on camera: the boat is small, left of centre, the horizon high; text on the right.
        game.camLens.setNear(.3);game.camLens.setFov(48)
        game.camera.setPos(CAMERA_POS);game.camera.lookAt(CAMERA_TARGET)
        self.ui=game.aspect2d.attachNewNode('prologue-text')            # the original has no letterbox
        from panda3d.core import Filename
        font=game.loader.loadFont(Filename.fromOsSpecific(str(FONT)).getFullpath()) if FONT.exists() else game.npc_system['font']
        self.title=OnscreenText(parent=self.ui,text=TITLE,font=font,scale=.11,pos=(.7,.45),fg=(.04,.04,.04,1))
        self.body=OnscreenText(parent=self.ui,text=BODY,font=font,scale=.05,pos=(.7,.3),fg=(.04,.04,.04,1))
        self.skip_anchor=game.a2dBottomRight.attachNewNode('prologue-skip')
        self.button=DirectButton(parent=self.skip_anchor,text='Skip',text_font=font,text_scale=.07,
                                 text_fg=(1,1,1,1),frameColor=(0,0,0,0),relief=None,pos=(-.16,0,.06),command=self.skip)
        self.button.setBin('fixed',2200)
        self.update(0.)

    def update(self,dt):
        if self.restored:return
        self.elapsed+=dt;t=self.elapsed;g=self.game
        self.complete=self.complete or t>=DURATION
        bob=.025*math.sin(t*1.7)
        self.boat.setZ(bob);self.boat.setR(1.2*math.sin(t*1.1))
        g.player_root.setZ(self.deck+bob)
        self.swimmer_root.setPos(-2.45+.05*math.sin(t*.6),0.,-.75+.07*math.sin(t*3.2))   # at the bow, towing
        self.swimmer.update(dt)
        self.title.setPos(.7,.47-.013*t);self.body.setPos(.7,.3-.013*t)
        g.pbr_pipeline.world_boundary.update(g)

    def skip(self):
        self.complete=True

    def finish(self):
        if self.restored:return
        self.restored=True;g=self.game
        if self.swimmer is not None:self.swimmer.destroy()
        if self.weapon is not None:self.weapon.removeNode()
        if not hasattr(self,'player_parent'):return  # loading failed before scene ownership changed
        g.player_root.reparentTo(self.player_parent);g.player_root.setTransform(self.player_transform)
        if self.player_hidden:g.player_root.hide()
        else:g.player_root.show()
        for node in (self.root,self.ui,self.skip_anchor):
            if node is not None:node.removeNode()
        for node,hidden in self.hidden:
            if not node.isEmpty() and not hidden:node.show()
        if not self.hud_hidden:g.hud.show()
        g.camera.setTransform(self.camera);g.camLens.setFov(self.fov);g.camLens.setNear(self.near)
        g.sun_light_np.setTransform(self.sun);g.sun_light_np.node().setColor(self.sun_color)
        g.ambient_np.node().setColor(self.ambient);g.setBackgroundColor(self.background)
