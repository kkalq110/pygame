"""Pause overlay with live graphics/audio controls and a save action."""
from direct.gui.DirectGui import DirectButton, DirectFrame, DirectSlider
from direct.gui import DirectGuiGlobals as DGG
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import TextNode
from item_stats import ARMORS, TOOLS, WEAPONS


SHADOW_SIZE = {'낮음': 512, '보통': 1536, '높음': 3072}
HISTORY_PAGE_SIZE = 3


class OptionsPanel:
    def __init__(self, game, font):
        self.game = game
        self.font = font
        self.visible = False
        self.quality = '높음'
        self.root = DirectFrame(parent=game.aspect2d, frameSize=(-3, 3, -1.1, 1.1), frameColor=(0, 0, 0, .54))
        self.root.setBin('fixed', 85)
        self.panel = DirectFrame(parent=self.root, frameSize=(-1.12, 1.12, -.63, .65), frameColor=(.085, .089, .094, 1))
        self.panel.setBin('fixed', 90)
        self.text('옵션', -1., .49, .093)
        self.text('화면 품질', -1., .25)
        self.text('소리 크기', -1., .02)
        self.text('플레이 시간', -1., -.20)
        self.clock = self.text('', -.53, -.20)
        self.text('캐릭터 상태', .19, .38, .058)
        self.character = self.text('', .19, .265, .039)
        self.loadout = self.text('', .19, .135, .033)
        self.loadout.setWordwrap(27)
        self.text('활동 기록', .19, -.065, .047)
        self.history = self.text('', .19, -.15, .034)
        self.history.setWordwrap(27)
        self.history.textNode.setMaxRows(8)
        self.history_pages = []
        self.history_index = 0
        self.history_page = self.text('', .76, -.065, .035)
        self.status = self.text('', -1., -.55, .033)
        self.quality_buttons = {}
        for x, level in zip((-.53, -.31, -.09), SHADOW_SIZE):
            self.quality_buttons[level] = self.button(level, (x, .26), self.set_quality, [level], width=.095)
        self.volume_text = self.text('100%', -.09, .02, .04)
        self.volume = DirectSlider(parent=self.panel, pos=(-.41, 0, .034), scale=.23,
                                   range=(0., 1.), value=1., pageSize=.05, command=self.set_volume)
        self.button('저장', (-.82, -.41), self.save)
        self.button('집으로 귀환', (-.37, -.41), self.request_return, width=.21)
        self.history_previous = self.button('이전', (.32, -.46), self.move_history, [-1], width=.105)
        self.history_next = self.button('다음', (.57, -.46), self.move_history, [1], width=.105)
        self.button('닫기', (.92, -.46), self.hide, width=.13)
        self.confirm_return = False
        self.refresh_quality()
        self.root.hide()

    def text(self, label, x, y, scale=.049):
        return OnscreenText(parent=self.panel, text=label, font=self.font, pos=(x, y), scale=scale,
                            fg=(.96, .96, .95, 1), align=TextNode.ALeft, mayChange=True)

    def button(self, label, pos, command, args=None, width=.17):
        return DirectButton(parent=self.panel, text=label, text_font=self.font,
                            text_fg=(1, 1, 1, 1), text_scale=.042,
                            relief=DGG.FLAT, frameColor=(.20, .21, .22, 1), frameSize=(-width, width, -.053, .071),
                            pos=(pos[0], 0, pos[1]), command=command, extraArgs=args or [])

    def set_quality(self, quality):
        size = SHADOW_SIZE[quality]
        self.game.sun_light_np.node().setShadowCaster(True, size, size)
        self.quality = quality
        self.refresh_quality()

    def refresh_quality(self):
        for name, button in self.quality_buttons.items():
            button['frameColor'] = (.53, .13, .15, 1.) if name == self.quality else (.20, .21, .22, 1.)

    def set_volume(self):
        if not hasattr(self, 'volume'):
            return
        volume = self.volume['value']
        for manager in self.game.sfxManagerList:
            manager.setVolume(volume)
        if self.game.musicManager is not None:
            self.game.musicManager.setVolume(volume)
        self.volume_text.setText(f'{volume:.0%}')

    def save(self):
        self.game.story_flow.save_now(notify=True)
        self.status.setText(self.game.notice_overlay.getText())
        self.game.notice_overlay.setText('')

    def request_return(self):
        if not self.confirm_return:
            self.confirm_return = True
            self.status.setText('한 번 더 누르면 쓰러집니다. 이후 E로 부활합니다.')
            return
        self.hide()
        self.game.player_life.begin()

    def move_history(self, pages=0):
        total = max(1, len(self.history_pages))
        self.history_index = max(0, min(total - 1, self.history_index + pages))
        self.history.setText(self.history_pages[self.history_index] if self.history_pages else '기록이 없습니다.')
        self.history_page.setText(f'{self.history_index + 1} / {total}')
        self.history_previous['state'] = DGG.NORMAL if self.history_index else DGG.DISABLED
        self.history_next['state'] = DGG.NORMAL if self.history_index + 1 < total else DGG.DISABLED

    def toggle(self):
        if self.visible:
            self.hide()
            return
        game = self.game
        if game.inventory.visible:
            game.inventory.toggle()
        game.story_flow.release_inputs()
        seconds = int(game.game_time)
        self.clock.setText(f'{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}')
        self.character.setText(f'체력 {game.health:g} / {game.max_health:g}\n'
                               f'공격력 {game.equipment.attack_damage:g}    방어력 {game.equipment.defense:g}')
        equip = game.equipment
        weapon = WEAPONS[equip.weapon_id].name if equip.weapon_id else '맨손'
        armor = ARMORS[equip.armor_id].name if equip.armor_id else '없음'
        tool = TOOLS[equip.tool_id].name if equip.tool_id else '없음'
        self.loadout.setText(f'무기  {weapon}\n갑옷  {armor}\n도구  {tool}')
        entries = list(game.notice_history)
        self.history_pages = ['\n'.join(entries[i:i + HISTORY_PAGE_SIZE])
                              for i in range(0, len(entries), HISTORY_PAGE_SIZE)]
        self.history_index = max(0, len(self.history_pages) - 1)
        self.move_history()
        self.status.setText('')
        self.confirm_return = False
        self.visible = True
        self.root.show()

    def hide(self):
        self.root.hide()
        self.visible = False

    def destroy(self):
        self.root.destroy()
