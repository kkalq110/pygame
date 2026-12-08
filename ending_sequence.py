"""Ending after the final boss (p6 owner; interface agreed with root 2026-11-29, BACKLOG A-4).

Contract
  EndingSequence(game, restored_color: bool, on_finish: callable)
  start() / update(dt) / skip() / finish(), property `active`, handle_event(event).
  While active the core freezes world simulation, hides the HUD, releases inputs and forwards
  e / enter / space / escape to handle_event (-> skip). finish() restores camera, FOV and HUD and calls
  on_finish(self) exactly once. The core records FINAL_BOSS_DEFEATED / ENDING_SEEN and saves; never during
  the ending. game.ending_anchor = (x, y, z) is the final boss's last position (set by the core).

This is the timing/interface stub: a simple fade with the project's own closing line. The staged 3-D
ending replaces _build/update later without changing the contract.
"""
from __future__ import annotations

# Branch structure from p8_ENDING_FLOW (flow only): good ending (MQ >= 10) ~12 s scene + colour credits,
# bad ending ~15 s scene and no credits; then the core saves the clear and returns to the title.
GOOD_SCENE, BAD_SCENE, CREDITS = 12.2, 15.4, 60.
FADE_IN = 3.
LINES = ('빛의 고리가 꺼졌다.', '', '곡괭이는 조용히 땅에 놓였다.')   # project's own text
CREDIT_LINES = ('흑백의 곡괭이 3D', '', '제작', '이 프로젝트 팀', '', '플레이해 주셔서 고맙습니다')   # own credits


class EndingSequence:
    def __init__(self, game, restored_color, on_finish):
        self.game = game
        self.restored_color = bool(restored_color)
        self.scene_len = GOOD_SCENE if self.restored_color else BAD_SCENE
        self.duration = self.scene_len + (CREDITS if self.restored_color else 0.)
        self.on_finish = on_finish
        self.elapsed = 0.
        self.started = self.finished = False
        self.ui = self.veil = self.text = None
        self._hud_hidden = None
        self._camera = self._fov = None

    @property
    def active(self):
        return self.started and not self.finished

    def start(self):
        if self.started:
            return
        self.started = True
        g = self.game
        hud = getattr(g, 'hud', None)
        if hud is not None:
            self._hud_hidden = hud.isHidden()
            hud.hide()
        if hasattr(g, 'camera') and hasattr(g, 'camLens'):
            self._camera = g.camera.getTransform()
            self._fov = g.camLens.getFov()
        self._build()

    def _build(self):
        g = self.game
        if not hasattr(g, 'aspect2d'):
            return                                        # headless tests: timing only
        from direct.gui.DirectGui import DirectFrame
        from direct.gui.OnscreenText import OnscreenText
        from pathlib import Path
        from panda3d.core import Filename
        self.ui = g.aspect2d.attachNewNode('ending-sequence')
        self.ui.setBin('fixed', 2300)
        self.veil = DirectFrame(parent=self.ui, frameSize=(-3, 3, -1.2, 1.2), frameColor=(0, 0, 0, 0))
        font = None
        path = Path(__file__).resolve().parent / 'assets/fonts/NotoSerifKR-Bold.otf'
        if path.exists():
            font = g.loader.loadFont(Filename.fromOsSpecific(str(path)).getFullpath())
        self.text = OnscreenText(parent=self.ui, text='\n'.join(LINES), font=font, scale=.065,
                                 fg=(.95, .95, .95, 0), pos=(0, .05), mayChange=True)

    def update(self, dt):
        if not self.active:
            return
        self.elapsed += dt
        t = self.elapsed
        veil = min(1., t / FADE_IN)
        in_credits = t >= self.scene_len
        if in_credits:
            text, lines = min(1., (t - self.scene_len) / 2.), CREDIT_LINES
        elif t < FADE_IN:
            text, lines = 0., LINES
        else:
            text, lines = min(1., (t - FADE_IN) / 2., max(0., (self.scene_len - t) / 2.)), LINES
        if self.veil is not None:
            # good ending: the credits roll over a backdrop that slowly warms (the colour coming back)
            warm = min(1., (t - self.scene_len) / 8.) if in_credits else 0.
            self.veil['frameColor'] = (.06 + .25*warm, .06 + .05*warm, .06 + .05*warm, veil)
        if self.text is not None:
            self.text.setText('\n'.join(lines))
            self.text['fg'] = (.95, .3, .3, text) if (in_credits and self.restored_color) else (.95, .95, .95, text)
        if t >= self.duration:
            self.finish()

    def handle_event(self, event):
        if self.active and event in ('e', 'enter', 'space', 'escape'):
            self.skip()

    def skip(self):
        self.finish()

    def finish(self):
        if self.finished:
            return
        self.finished = True
        g = self.game
        if self.ui is not None:
            self.ui.removeNode()
            self.ui = self.veil = self.text = None
        if self._camera is not None:
            g.camera.setTransform(self._camera)
            g.camLens.setFov(self._fov)
        hud = getattr(g, 'hud', None)
        if hud is not None and self._hud_hidden is False:
            hud.show()
        if self.on_finish:
            self.on_finish(self)
