"""Resolution-independent, modal save-file selection in the original grey palette."""
from pathlib import Path

from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton, DirectFrame
from direct.gui.OnscreenImage import OnscreenImage
from direct.gui.OnscreenText import OnscreenText
from direct.showbase.DirectObject import DirectObject
from panda3d.core import Filename, TextNode, TransparencyAttrib

ROOT = Path(__file__).resolve().parent
INK = (.045, .045, .045, 1)
PAPER = (.96, .96, .96, 1)
RED = (.58, .025, .025, 1)


class ModalScreen(DirectObject):
    canvas_size = (1280, 720)
    opaque_background = True
    def __init__(self, flow, name):
        super().__init__()
        self.flow, self.game = flow, flow.game
        self.visible = False
        self.root = self.game.pixel2d.attachNewNode(name)
        self.root.setBin('fixed', 1500)
        self.root.setDepthTest(False)
        self.root.setDepthWrite(False)
        self.font = self.game.loader.loadFont(Filename.fromOsSpecific('C:/Windows/Fonts/malgun.ttf').getFullpath())
        # Noto Serif KR Bold (SIL OFL 1.1, assets/fonts/README.md) replaces the unverified Blackadder title font.
        self.title_font = self.game.loader.loadFont(Filename.fromOsSpecific(str(ROOT / 'assets/fonts/NotoSerifKR-Bold.otf')).getFullpath())
        self.content = None
        self.widgets = []
        self.root.hide()

    def show(self):
        self.visible = True
        self._hud_hidden = self.game.hud.isHidden()
        self.game.hud.hide()
        self.flow.release_inputs()
        self.root.show()
        self.accept('window-event', self.resize)
        if hasattr(self.game,'capture_review_frame'):
            self.bind('f12', self.game.capture_review_frame)
        self.resize(self.game.win)

    def bind(self, event, callback, *args):
        def dispatch():
            if self.visible:
                self.flow.consume_input()
                callback(*args)
        self.accept(event, dispatch)

    def resize(self, window):
        if not self.visible or window != self.game.win:
            return
        width, height = max(1, window.getXSize()), max(1, window.getYSize())
        ref_width, ref_height = self.canvas_size
        scale = min(width / ref_width, height / ref_height)
        self.root.setScale(scale)
        self.root.setPos((width - ref_width * scale) / 2, 0, -(height - ref_height * scale) / 2)

    def clear(self):
        for widget in self.widgets:
            widget.destroy()
        self.widgets.clear()
        if self.content is not None:
            self.content.removeNode()
        self.content = self.root.attachNewNode('screen-content')
        if self.opaque_background:
            self.frame(frameSize=(-4000, 4000, -4000, 4000), frameColor=PAPER)

    def frame(self, **options):
        widget = DirectFrame(parent=self.content, **options)
        self.widgets.append(widget)
        return widget

    def text(self, text, x, y, size=22, color=INK, title=False, align=TextNode.ALeft):
        return OnscreenText(parent=self.content, text=text, pos=(x, -y), scale=size,
                            font=self.title_font if title else self.font, fg=color,
                            align=align, mayChange=True)

    def button(self, text, x, y, width, height, command, *, selected=False, size=20):
        base = (.18, .18, .18, 1) if selected else (.88, .88, .88, .96)
        widget = DirectButton(parent=self.content, text=text, text_font=self.font,
                            text_scale=size, text_align=TextNode.ALeft, text_pos=(18, -height / 2 - size / 3),
                            text_fg=(1, 1, 1, 1) if selected else INK,
                            frameSize=(0, width, -height, 0), pos=(x, 0, -y),
                            frameColor=(base, (.68, .68, .68, 1), (.76, .76, .76, 1), base),
                            relief=DGG.FLAT, command=command)
        self.widgets.append(widget)
        return widget

    def picture(self, path, x, y, width, height):
        node = OnscreenImage(parent=self.content, image=Filename.fromOsSpecific(str(path)).getFullpath(), pos=(x + width / 2, 0, -y - height / 2),
                             scale=(width / 2, 1, height / 2))
        node.setTransparency(TransparencyAttrib.MAlpha)
        return node

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        self.ignoreAll()
        self.root.hide()
        if not self._hud_hidden:
            self.game.hud.show()
        self.flow.consume_input()

    def destroy(self):
        self.hide()
        for widget in self.widgets:
            widget.destroy()
        self.widgets.clear()
        self.root.removeNode()


class SaveSelection(ModalScreen):
    canvas_size = (800, 400)
    opaque_background = False
    def __init__(self, flow):
        super().__init__(flow, 'save-file-selection')
        self.selected = 0
        self.confirm_new = False
        self.message = ''
        self.keyboard_select = False
        # Project-made save screen (2026-11-29): own panel art + Noto Sans KR (OFL) instead of SWF-extracted art/font.
        self.font = self.game.loader.loadFont(Filename.fromOsSpecific(str(ROOT/'assets/fonts/NotoSansKR-Regular.otf')).getFullpath())

    def show(self):
        self.confirm_new = False
        self.message = ''
        self.keyboard_select = False
        menu=getattr(self.game,'main_menu',None)
        if menu is not None and menu.visible:menu.set_background_only(True)
        super().show()
        self.records = self.flow.store.list_slots()
        for event, delta in (('arrow_down', 1), ('arrow_up', -1), ('s', 1), ('w', -1)):
            self.bind(event, self.move, delta)
        for slot in range(1, 4):
            self.bind(str(slot), self.select, slot - 1)
        self.bind('enter', self.activate)
        self.bind('n', self.new_game)
        self.bind('escape', self.cancel)
        self.draw()

    def hide(self):
        if not self.visible:return
        super().hide()
        menu=getattr(self.game,'main_menu',None)
        if menu is not None:menu.set_background_only(False)

    def move(self, delta):
        self.select((self.selected + delta) % 3)

    def select(self, index):
        self.selected = index
        self.keyboard_select = True
        self.confirm_new = False
        self.message = ''
        self.draw()

    def draw(self):
        self.clear()
        assets=ROOT/'assets/ui/story'
        self.picture(assets/'save_heading_alpha.png',0,0,800,70)
        for index, record in enumerate(self.records):
            slot, save = record['slot'], record['save']
            cy=(124,231,337)[index]
            if record['error']:
                self.picture(assets/'slot_saved.png',144.3,cy-50.3,521,101)
                self.text('저장 파일을 읽을 수 없습니다',389,cy-8,12,(.8,.8,.8,1))
                self.text('원본 파일은 보존됩니다',389,cy+12,12,(.8,.8,.8,1))
            elif save is None:
                self.picture(assets/'slot_empty.png',139.3,cy-55.3,531,110)
            else:
                state = save['state']
                from item_stats import WEAPONS, ARMORS, TOOLS
                equipment=state.get('equipment',{})
                weapon=WEAPONS.get(equipment.get('weapon'),WEAPONS[None])
                armor=ARMORS.get(equipment.get('armor'),ARMORS[None])
                max_health=state.get('base_max_health',100)+armor.health_bonus
                strength=state.get('attack_speed_upgrades',0)+sum(TOOLS[k].attack_speed_bonus for k in equipment.get('passive_tools',[]) if k in TOOLS)
                self.picture(assets/'slot_saved.png',144.3,cy-50.3,521,101)
                seconds = int(state.get('play_seconds', 0))
                h, rem = divmod(seconds, 3600)
                m, s = divmod(rem, 60)
                color=(.8,.8,.8,1)
                self.text('골드 :',389,cy-25,12,color)
                self.text(f"{state.get('gold',0)} gold",430,cy-25,12,color)
                self.text(f'체력 : {max_health:g}\n완력 : {strength:g}',389,cy-5,12,color)
                self.text(f'공격력 : {weapon.damage:g}\n방어력 : {armor.defense:g}',499,cy-5,12,color)
                self.text('플레이 시간 :',389,cy+29,12,color)
                self.text(f'{h}시간 {m}분 {s}초',466,cy+29,12,color)
                for kind,(x,y),empty in zip(('weapon','armor','tool'),((222.95,cy-2.2),(282.65,cy-2.65),(341.75,cy-2.5)),('weapon_none','armor_none','tool_none')):
                    item = equipment.get(kind) or empty
                    icon = assets/'icons'/f'{item}.png'
                    if item and icon.is_file():
                        self.picture(icon,x-16,y-16,32,32)
            button=self.button('',144.3,cy-50.3,520.4,100,lambda i=index:self.click(i),size=12)
            button['frameColor']=(0,0,0,0)
            if index==self.selected:                    # always visible, 3 px, for keyboard and mouse alike
                for rect in ((144.3,664.7,-cy+47.3,-cy+50.3),(144.3,664.7,-cy-49.7,-cy-46.7),
                             (141.3,144.3,-cy-49.7,-cy+50.3),(664.7,667.7,-cy-49.7,-cy+50.3)):
                    self.frame(frameSize=rect,frameColor=(.95,.95,.95,.95))
        # key guide (same wording style as the world map / quest log)
        self.frame(frameSize=(676,792,-300,-118),frameColor=(.1,.1,.1,.85))     # right margin: clear of the slots
        self.text('조작',688,140,12,(.95,.95,.95,1))
        for row,line in enumerate(('↑↓ · 1-3  선택','Enter · 클릭  열기','N  새 게임','Esc  닫기')):
            self.text(line,688,170+row*28,11,(.9,.9,.9,1))
        if self.confirm_new:
            self.frame(frameSize=(220,580,-260,-140),frameColor=(.1,.1,.1,.98))
            self.text('이 슬롯에서 새 게임을 시작할까요?',400,174,12,(.9,.9,.9,1),align=TextNode.ACenter)
            self.text('이전 기록은 사본으로 남습니다.  Enter 새 게임 · Esc 취소',400,194,11,(.8,.8,.8,1),align=TextNode.ACenter)
            self.button('새 게임',245,215,130,30,self.start_new,size=12)
            self.button('취소',425,215,130,30,self.cancel,size=12)
        elif self.message:
            self.frame(frameSize=(144,665,-74,-50),frameColor=(.1,.1,.1,.92))
            self.text(self.message,400,66,12,(.92,.92,.92,1),align=TextNode.ACenter)

    def click(self, index):
        self.select(index)
        self.activate()

    def activate(self):
        if self.confirm_new:
            return self.start_new()
        record = self.records[self.selected]
        if record['error']:
            self.message = record['error']
            return self.draw()
        if record['save'] is None:
            self.start_new()
        else:
            self.flow.load_slot(record['slot'])

    def new_game(self):
        record = self.records[self.selected]
        if record['error']:
            self.message = record['error']
        elif record['save'] is None:
            return self.start_new()
        else:
            self.confirm_new = True
        self.draw()

    def start_new(self):
        self.flow.new_slot(self.selected + 1)

    def cancel(self):
        if self.confirm_new:
            self.confirm_new = False
            self.draw()
        else:
            self.hide()
