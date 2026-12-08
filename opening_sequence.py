"""A real-time 3-D opening, with original OP events and separately posed actors."""
import json,math
from pathlib import Path
import gltf
from direct.actor.Actor import Actor
from direct.gui.DirectGui import DirectButton,DirectFrame
from panda3d.core import BitMask32,Filename,Fog,LColor,NodePath,Vec3

ASSETS=Path(__file__).resolve().parent/'assets/cinematics/opening'
PLAN=json.loads((ASSETS/'opening_shots.json').read_text(encoding='utf-8'))   # tools/map_rebuild/opening_plan.py
SHOTS=[(s['t0'],s['t1'],s['eye0'],s['eye1'],s['target0'],s['target1'],s['fov'],s.get('near')) for s in PLAN['shots']]


class OpeningSequence:
    def __init__(self,game):
        self.game=game;self.active=True;self.elapsed=0.;self.restored=False
        timing=json.loads((ASSETS/'timing.json').read_text(encoding='utf-8'))
        self.duration=timing['duration'];self.fps=timing['fps']
        self.saved_camera=game.camera.getTransform();self.saved_fov=game.camLens.getFov();self.saved_near=game.camLens.getNear()
        self.saved_sun=game.sun_light_np.getTransform()
        self.sun_color=game.sun_light_np.node().getColor();self.ambient_color=game.ambient_np.node().getColor()
        self.background=game.getBackgroundColor()
        nodes=[game.reference_world.root,game.player_root,*[r['root'] for r in game.monsters],*[r['root'] for r in game.npcs]]
        self.hidden=[(n,n.isHidden()) for n in nodes]
        for n,_ in self.hidden:n.hide()
        self.hud_hidden=game.hud.isHidden();game.hud.hide()
        self.root=game.render.attachNewNode('original-opening-3d')
        world=NodePath(gltf.load_model(str(ASSETS/'world.glb')));world.reparentTo(self.root)
        self.root.setShader(game.reference_world.terrain_shader,0)
        for rainbow in world.findAllMatches('**/*Rainbow*'):
            rainbow.setShaderOff(20);rainbow.setLightOff(20);rainbow.hide(BitMask32.bit(2))
        self.rainbow=world.find('**/RainbowSky')
        # r7 set cheat: the pickaxe tree at (0,0) (trunk/branches/foliage) can be hidden per cut (PLAN hide_tree)
        self.pickaxe_tree=[]
        self.fall_peak=list(world.findAllMatches('**/FallPeakBehindSummit*'))   # shown only in the fall cut
        for node in world.findAllMatches('**/+GeomNode'):
            name=node.getName()
            if not name.startswith(('Trunk','Branch','Limb','Foliage','Leaf','Canopy','BuriedRoot','Root')):continue
            bounds=node.getTightBounds(world)
            if bounds and abs((bounds[0].x+bounds[1].x)/2)<3. and abs((bounds[0].y+bounds[1].y)/2)<3. and bounds[0].z>PLAN['top']-2.:
                self.pickaxe_tree.append(node)
        from reference_world import SKY_HDR,HAZE_HDR
        self.sky,self.haze=2.4,HAZE_HDR   # OP sky is light grey (#ececec); clouds are pure (emissive) white
        self.fog=Fog('opening-distance');self.fog.setColor(HAZE_HDR,HAZE_HDR,HAZE_HDR);self.fog.setExpDensity(.0025)
        self.root.setFog(self.fog)
        self.hero=Actor(Filename.fromOsSpecific(str(ASSETS/'hero.glb')))
        self.rival=Actor(Filename.fromOsSpecific(str(ASSETS/'rival.glb')))
        from panda3d.core import OmniBoundingVolume
        for actor in (self.hero,self.rival):
            actor.reparentTo(self.root);actor.setShader(game.render.getShader(),0)
            # Skinned vertices move far from the bind pose: never frustum-cull them on stale bounds.
            for geom in actor.findAllMatches('**/+GeomNode'):geom.node().setBounds(OmniBoundingVolume());geom.node().setFinal(True)
        self.eyes=list(self.rival.findAllMatches('**/*RedEye*'));self.white_eyes=list(self.rival.findAllMatches('**/*WhiteEye*'))
        self.landlord=Actor(Filename.fromOsSpecific(str(Path(__file__).parent/'assets/npcs/landlord.glb')))
        self.landlord.reparentTo(self.root);self.landlord.setPos(0,-10.0,0);self.landlord.setH(180);self.landlord.hide()
        self.landlord.setShader(game.render.getShader(),0)
        for geom in self.landlord.findAllMatches('**/+GeomNode'):geom.node().setBounds(OmniBoundingVolume());geom.node().setFinal(True)
        pick=PLAN['pickaxe'];self.weapon=game.equipment.templates['W00'].copyTo(self.root)
        self.weapon.setPos(*pick['stuck_pos']);self.weapon.setHpr(*pick['stuck_hpr']);self.grab_time=pick['grab_time']
        self.hand=self.hero.exposeJoint(None,'modelRoot',pick['hand']) if self.hero.getJoints(jointName=pick['hand']) else None
        self.teeth=list(self.rival.findAllMatches('**/*Tooth*'))
        self.hand_open=list(self.hero.findAllMatches('**/*OPHandOpen*'));self.hand_grip=list(self.hero.findAllMatches('**/*OPHandGrip*'))
        self.head=self.hero.exposeJoint(None,'modelRoot','head') if self.hero.getJoints(jointName='head') else None
        self.ui=game.aspect2d.attachNewNode('opening-controls')
        for bottom,top in ((.88,1.1),(-1.1,-.88)):
            DirectFrame(parent=self.ui,frameSize=(-3,3,bottom,top),frameColor=(0,0,0,1))
        self.fade=DirectFrame(parent=self.ui,frameSize=(-3,3,-1.1,1.1),frameColor=(0,0,0,0))
        self.fade.setBin('fixed',2100)
        # Original OP: a white script 'Skip' sits on the bottom letterbox bar, bottom-right (video 0-59 s).
        script=Path(__file__).resolve().parent/'assets/fonts/NotoSerifKR-Bold.otf'   # OFL; replaces the script face
        skip_font=game.loader.loadFont(Filename.fromOsSpecific(str(script)).getFullpath()) if script.exists() else game.npc_system['font']
        self.skip_anchor=game.a2dBottomRight.attachNewNode('opening-skip')
        self.skip=DirectButton(parent=self.skip_anchor,text='Skip',text_font=skip_font,text_scale=.07,
                               text_fg=(.97,.97,.97,1),frameColor=(0,0,0,0),relief=None,
                               pos=(-.16,0,.06),command=self.finish)
        self.skip.setBin('fixed',2200)
        self.notice=self._notice_strokes();self.broken=False;self.head_piece=None;self.stub=None
        game.opening_active=True;game.sun_light_np.setPos(20,25,65);game.sun_light_np.lookAt(0,0,15)
        game.camLens.setFov(48.);self.update(0.)

    def update(self,dt):
        if not self.active:return
        self.elapsed+=dt;t=self.elapsed;g=self.game
        hide=any(a<=t<b for a,b in PLAN.get('hide_tree',()))
        for node in self.pickaxe_tree:
            node.hide() if hide else node.show()
        if hide and t<self.grab_time:self.weapon.hide()       # the stuck pickaxe goes with its tree
        elif not self.weapon.isEmpty() and t<self.grab_time:self.weapon.show()
        fall=any(a<=t<b for a,b in PLAN.get('fall_peak',()))
        for node in self.fall_peak:
            node.show() if fall else node.hide()
        self.hero.setPos(*(PLAN.get('fall_offset',(0,0,0)) if fall else (0,0,0)))
        shift=next(((dx,dy) for a,b,dx,dy in PLAN.get('tree_shift',()) if a<=t<b),(0.,0.))
        for node in self.pickaxe_tree:node.setPos(shift[0],shift[1],0)
        if t<self.grab_time and self.weapon.getParent()==self.root:
            sp=PLAN['pickaxe']['stuck_pos'];self.weapon.setPos(sp[0]+shift[0],sp[1]+shift[1],sp[2])
        if t>=self.duration:
            if not self.restored:self._restore();self.root.hide();self.skip.hide()
            alpha=max(0.,1-(t-self.duration)/.3);self.fade['frameColor']=(0,0,0,alpha)
            if alpha<=0:self.finish()
            return
        for actor in (self.hero,self.rival):
            control=actor.getAnimControl('Opening')
            if control is None:raise RuntimeError('Opening animation missing from cinematic actor')
            actor.pose('Opening',min(control.getNumFrames()-1,int(t*self.fps)));actor.update(force=True)
        for eye in self.eyes:   # [SWF 760] white eyes until 31 s, then red
            if t<PLAN['visitor_eyes_after']:eye.hide()
            else:eye.show()
        for eye in self.white_eyes:
            if t<PLAN['visitor_eyes_after']:eye.show()
            else:eye.hide()
        if PLAN['visitor_shown_from']<=t<PLAN['visitor_hidden_after']:self.rival.show()
        else:self.rival.hide()
        gripping=not (self.grab_time-1.6<=t<self.grab_time)   # open only while reaching (video 49.4-50.0); fist/grip otherwise
        for part in self.hand_open:
            if gripping:part.hide()
            else:part.show()
        for part in self.hand_grip:
            if gripping:part.show()
            else:part.hide()
        n=PLAN.get('notice')    # beat 13: three short strokes beside the hero's head (video 40.0 s)
        if n and n['t0']<=t<n['t1'] and self.head is not None:
            self.notice.show();self.notice.setPos(self.head.getPos(self.root)+Vec3(.12,0,.28))
        else:self.notice.hide()
        bt=PLAN.get('break_time')   # beat 19: the pickaxe snaps on the hit
        if bt is not None and t>=bt and not self.broken and self.weapon.getParent()==self.hand:self._break_pickaxe()
        if self.head_piece is not None:
            k=max(0.,t-bt);self.head_piece.setPos(self.break_origin+Vec3(1.6*k,-2.2*k,2.4*k-4.9*k*k))
            self.head_piece.setHpr(self.break_hpr+Vec3(0,540*k,220*k))
        if self.hand is not None and t>=self.grab_time and self.weapon.getParent()!=self.hand and not self.broken:
            self.weapon.reparentTo(self.hand);self.weapon.setPosHpr(*PLAN['pickaxe'].get('hand_poshpr',(0,0,0,0,0,90)))   # pulled out of the tree (f3001-3121)
        elif t<self.grab_time and self.weapon.getParent()!=self.root:
            self.weapon.reparentTo(self.root);self.weapon.setPos(*PLAN['pickaxe']['stuck_pos']);self.weapon.setHpr(*PLAN['pickaxe']['stuck_hpr'])
        if t>=PLAN['landlord_after']:
            self.weapon.hide();self.landlord.show();self.landlord.pose('Idle',0)
            for piece in (self.stub,self.head_piece):
                if piece is not None:piece.hide()
            # video 55.5-58 s: a light-grey daytime forest; the darkening is the final fade only
            self.fog.setColor(self.haze,self.haze,self.haze);self.fog.setExpDensity(.012)
            g.setBackgroundColor(self.sky,self.sky,self.sky,1);g.sun_light_np.node().setColor(LColor(2.2,2.2,2.2,1))
            g.ambient_np.node().setColor(LColor(.4,.4,.4,1))
            if not self.rainbow.isEmpty():self.rainbow.hide()
        else:
            g.setBackgroundColor(self.sky,self.sky,self.sky,1);g.sun_light_np.node().setColor(LColor(2.4,2.4,2.4,1))
            g.ambient_np.node().setColor(LColor(.35,.35,.35,1))
        shot=next((s for s in SHOTS if s[0]<=t<s[1]),SHOTS[-1]);a,b,p0,p1,g0,g1,fov,near=shot
        g.camLens.setNear(near or self.saved_near)   # first-person shots clip the hero's own head/shoulders
        f=(t-a)/(b-a);f=f*f*(3-2*f)
        eye=Vec3(*p0)*(1-f)+Vec3(*p1)*f;g.camera.setPos(eye);g.camera.lookAt(Vec3(*g0)*(1-f)+Vec3(*g1)*f)
        g.camLens.setFov(fov)
        g.pbr_pipeline.world_boundary.update(g)
        alpha=min(1.,max(0.,(.45-t)/.45))+min(1.,max(0.,(t-(self.duration-.8))/.8))
        self.fade['frameColor']=(0,0,0,alpha)

    def _notice_strokes(self):
        from panda3d.core import LineSegs
        lines=LineSegs('opening-notice');lines.setThickness(3.);lines.setColor(.02,.02,.02,1)
        for x0,z0,x1,z1 in ((0,.0,.10,.16),(.10,-.02,.24,.08),(.12,-.10,.26,-.10)):
            lines.moveTo(x0,0,z0);lines.drawTo(x1,0,z1)
        node=self.root.attachNewNode(lines.create());node.setBillboardPointEye();node.setLightOff();node.setShaderOff()
        node.hide();return node

    def _break_pickaxe(self):
        """Hide the held pickaxe: a short handle stays in the hand, the head flies off (designed debris)."""
        self.broken=True;g=self.game
        self.break_origin=self.weapon.getPos(self.root)+self.weapon.getQuat(self.root).xform(Vec3(0,0,1.1))
        self.break_hpr=self.weapon.getHpr(self.root)
        self.stub=g.equipment.templates['W00'].copyTo(self.hand);self.stub.setTransform(self.weapon.getTransform());self.stub.setSz(.42)
        self.head_piece=g.equipment.templates['W00'].copyTo(self.root);self.head_piece.setScale(.55)
        self.head_piece.setPos(self.break_origin);self.weapon.hide()

    def _restore(self):
        if self.restored:return
        g=self.game;self.restored=True
        for node,was_hidden in self.hidden:
            if not node.isEmpty() and not was_hidden:node.show()
        if not self.hud_hidden:g.hud.show()
        g.sun_light_np.setTransform(self.saved_sun);g.sun_light_np.node().setColor(self.sun_color)
        g.ambient_np.node().setColor(self.ambient_color);g.setBackgroundColor(self.background)
        g.camLens.setFov(self.saved_fov);g.camLens.setNear(self.saved_near);g.camera.setTransform(self.saved_camera)
        g.reference_world.buildings.update();g.camera_base_position=None
        g._update_camera(1.)

    def finish(self):
        if not self.active:return
        self._restore();self.active=False;self.game.opening_active=False
        for actor in (self.hero,self.rival,self.landlord):actor.cleanup()
        self.root.removeNode();self.ui.removeNode();self.skip_anchor.removeNode()
        self.game.pbr_pipeline.world_boundary.update(self.game)
