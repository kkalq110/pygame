"""NPC dialogue window and quest log (Panda3D DirectGUI, Malgun Gothic, black / white).

Keys (bound by npcs.controller.initialize_npcs on its own DirectObject, so core bindings are untouched):
  E      next page / confirm the only choice       (core E -> try_interact_npc -> DialogueUI.advance)
  1..9   pick a choice                              (also clickable buttons)
  Esc    close the dialogue / quest log
  J      open / close the quest log
Original: talking never stops the world - the card floats over the speaker's head (re-anchored every frame by
npcs.update_npcs -> DialogueUI.follow) while the player keeps moving. Only the quest log pauses step_game.
"""
from __future__ import annotations

FONT_PATH = 'C:/Windows/Fonts/malgun.ttf'
INK, PAPER, GREY = (.24, .24, .24, .94), (.97, .97, .97, 1), (.62, .62, .62, 1)
# Quest log uses the story screens' palette (story_ui: light paper, near-black ink, original red accent)
LOG_PAPER, LOG_INK, LOG_GREY, LOG_RED = (.96, .96, .96, .97), (.045, .045, .045, 1), (.33, .33, .33, 1), (.58, .025, .025, 1)
TITLE_FONT = 'assets/fonts/NotoSerifKR-Bold.otf'   # OFL; replaces the unverified Blackadder (2026-11-29)


def load_font(game):
    try:
        from panda3d.core import Filename
        return game.loader.loadFont(Filename.fromOsSpecific(FONT_PATH).getFullpath())
    except Exception:                                   # headless tests / missing font: default font
        return None


class DialogueSession:
    """Pure state: pages, current page, choices on the last page, callbacks."""

    def __init__(self, speaker, pages, choices=None, on_close=None):
        self.speaker = speaker
        self.pages = [p for p in pages if p] or ['...']
        self.index = 0
        self.choices = list(choices or [])               # [(label, callback or None)]
        self.on_close = on_close
        self.closed = False
        self.result = None                               # return value of the chosen callback

    @property
    def last_page(self):
        return self.index >= len(self.pages) - 1

    @property
    def text(self):
        return self.pages[self.index]

    def visible_choices(self):
        return self.choices if self.last_page else []

    def advance(self):
        """E: next page; on the last page E closes (or takes the first choice when it is the only one)."""
        if self.closed:
            return
        if not self.last_page:
            self.index += 1
            return
        if len(self.choices) == 1:
            self.choose(0)
            return
        if not self.choices:
            self.close()

    def choose(self, i):
        if self.closed or not self.last_page or not 0 <= i < len(self.choices):
            return False
        label, callback = self.choices[i]
        self.result = callback() if callback else None
        self.close()
        return True

    def close(self):
        if not self.closed:
            self.closed = True
            if self.on_close:
                self.on_close(self)


class DialogueUI:
    def __init__(self, game, font=None):
        self.game = game
        self.font = font
        self.session = None
        self.frame = None
        self.buttons = []
        self.anchor=None;self.anchor_height=2.

    def set_anchor(self,node,height=2.):
        self.anchor=node;self.anchor_height=height

    def follow(self):
        """Every frame: keep the open card pinned above the speaker's head (camera and NPC both move)."""
        if self.visible and self.frame is not None and getattr(self, '_size', None):
            self._place(*self._size)

    def _place(self,width,height):
        from panda3d.core import Point3,Point2
        aspect=self.game.getAspectRatio() if hasattr(self.game,'getAspectRatio') else 16/9
        x,y=0.,.3
        self.offscreen=False
        if self.anchor is not None and not self.anchor.isEmpty() and hasattr(self.game,'camLens'):
            point=Point2()
            pos=self.anchor.getPos(self.game.render)+Point3(0,0,self.anchor_height)
            local=self.game.cam.getRelativePoint(self.game.render,pos)
            if local.y>0:
                # project even outside the frustum, then clamp: a head just off-screen pins the card to the edge
                from panda3d.core import Vec4
                clip=self.game.camLens.getProjectionMat().xform(Vec4(local.x,local.y,local.z,1.))
                if clip.w>1e-6:
                    x,y=clip.x/clip.w*aspect,clip.y/clip.w+height+.04
                else:
                    self.offscreen=True
            else:
                self.offscreen=True                     # speaker behind the camera: hide instead of jumping
        self.frame.setPos(max(-aspect+width/2+.04,min(aspect-width/2-.04,x)),0,
                          max(-.85+height,min(.94,y)))
        if self.offscreen:self.frame.hide()
        elif self.visible:self.frame.show()

    @property
    def visible(self):
        return self.session is not None and not self.session.closed

    def _build(self):
        from direct.gui.DirectGui import DirectFrame
        from direct.gui.OnscreenText import OnscreenText
        from panda3d.core import TextNode
        parent = getattr(self.game, 'aspect2d', None)
        self.frame = DirectFrame(parent=parent, frameColor=INK, frameSize=(-.7, .7, -.2, 0), pos=(0, 0, .3))
        self.frame.setBin('fixed', 900)
        common = dict(parent=self.frame, font=self.font, mayChange=True, align=TextNode.ACenter)
        self.name_text = OnscreenText(text='', pos=(0, 0), scale=.04, fg=PAPER, **common)
        self.name_text.hide()
        self.body_text = OnscreenText(text='', pos=(0,-.045), scale=.043, fg=PAPER, wordwrap=34, **common)
        self.hint_text = OnscreenText(text='', pos=(.65, -.17), scale=.025, fg=PAPER,
                                      parent=self.frame, font=self.font, mayChange=True, align=TextNode.ARight)

    def _render(self):
        from direct.gui.DirectGui import DirectButton
        if self.frame is None:
            self._build()
        s = self.session
        for b in self.buttons:
            b.destroy()
        self.buttons = []
        self.body_text.setText(s.text)
        choices = s.visible_choices()
        width=max(.24,min(2.7,self.body_text.textNode.getWidth()*.043+.10))
        height=max(.09,self.body_text.textNode.getHeight()*.043+.07)+(.075 if choices else 0)
        if choices:width=max(width,.45*len(choices)+.08)
        self.frame['frameSize']=(-width/2,width/2,-height,0)
        self._size=(width,height)
        self.frame.show()
        self._place(width,height)
        for i, (label, _) in enumerate(choices):
            b = DirectButton(parent=self.frame, text=f'{i+1}. {label}', text_font=self.font, text_scale=.038,
                             text_fg=PAPER, frameColor=(.17,.17,.17,1), pad=(.025, .012),
                             pos=(-(len(choices)-1)*.225+i*.45,0,-height+.037),
                             command=self.choose, extraArgs=[i], relief=0)
            self.buttons.append(b)
        self.hint_text.setText('▼' if not s.last_page else '')
        self.hint_text.setPos(width/2-.025,-height+.015)

    def open(self, speaker, pages, choices=None, on_close=None):
        if self.visible:
            self.session.close()
        self.session = DialogueSession(speaker, pages, choices, on_close)
        self._render()
        return self.session

    def advance(self):
        if not self.visible:
            return False
        self.session.advance()
        self._after()
        return True

    def choose(self, i):
        if not self.visible:
            return False
        ok = self.session.choose(i)
        self._after()
        return ok

    def close(self):
        if self.visible:
            self.session.close()
        self._after()

    def _after(self):
        if self.visible:
            self._render()
        elif self.frame is not None:
            for b in self.buttons:
                b.destroy()
            self.buttons = []
            self.frame.hide()

    def destroy(self):
        for b in self.buttons:
            b.destroy()
        self.buttons = []
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        self.session = None


class QuestLogUI:
    def __init__(self, game, state_getter, font=None):
        self.game = game
        self.state_getter = state_getter
        self.font = font
        self.frame = None
        self.visible = False

    def _build(self):
        from direct.gui.DirectGui import DirectFrame, DirectButton
        from direct.gui.OnscreenText import OnscreenText
        from panda3d.core import TextNode
        self.frame = DirectFrame(parent=getattr(self.game, 'aspect2d', None), frameColor=LOG_INK,
                                 frameSize=(-.965, .965, -.735, .735), pos=(0, 0, .05))      # thin ink border
        self.frame.setBin('fixed', 880)
        DirectFrame(parent=self.frame, frameColor=LOG_PAPER, frameSize=(-.95, .95, -.72, .72))
        title_font = None
        try:
            from pathlib import Path
            from panda3d.core import Filename
            path = Path(__file__).resolve().parents[1] / TITLE_FONT
            title_font = self.game.loader.loadFont(Filename.fromOsSpecific(str(path)).getFullpath())
        except Exception:
            title_font = self.font
        common = dict(parent=self.frame, font=self.font, mayChange=True, align=TextNode.ALeft, fg=LOG_INK)
        OnscreenText(text='Quest', pos=(-.88, .58), scale=.09, parent=self.frame, font=title_font, fg=LOG_INK,
                     align=TextNode.ALeft)
        self.title = OnscreenText(text='퀘스트 기록', pos=(-.62, .58), scale=.05, **common)
        self.body = OnscreenText(text='', pos=(-.88, .44), scale=.045, wordwrap=38, **common)
        self.hint = OnscreenText(text='J / Esc 닫기', pos=(.62, -.665), scale=.038, parent=self.frame, font=self.font,
                                 fg=LOG_GREY, align=TextNode.ARight, mayChange=True)
        DirectButton(parent=self.frame, text='닫기', text_font=self.font, text_scale=.042, text_fg=(1, 1, 1, 1),
                     frameColor=(.18, .18, .18, 1), frameSize=(-.13, .13, -.045, .065), pos=(.79, 0, -.67),
                     relief=1, command=self.hide)

    def text(self):
        state = self.state_getter()
        entries = state.entries() if state is not None else []
        gold = int(getattr(self.game, 'gold', 0) or 0)
        lines = [f'보유 gold: {gold}', '']
        if not entries:
            lines.append('진행 중인 부탁이 없습니다.')
        for e in entries:
            mark = {'active': '▶', 'done': '✓'}.get(e['status'], '·')
            lines.append(f'{mark} {e["title"]}   {e["progress"]}'.rstrip())
            if e.get('text') and e['status'] == 'active':
                lines.append('   ' + e['text'])
            if e.get('blocked'):
                lines.append('   (현재 게임에 대상 몬스터 미구현)')
            lines.append('')
        return '\n'.join(lines)

    def toggle(self):
        self.show() if not self.visible else self.hide()

    def show(self):
        if self.frame is None:
            self._build()
        self.body.setText(self.text())
        self.frame.show()
        self.visible = True

    def hide(self):
        if self.frame is not None:
            self.frame.hide()
        self.visible = False

    def destroy(self):
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        self.visible = False
