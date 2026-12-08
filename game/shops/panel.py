"""DirectGUI shop panel (p8). Project palette: black/white greys + crimson accent.

Original structure kept for browsing (SWF counter panels 2435/2464/2491…, video ep1 4:30, ep5 4:40):
products as a grid, and the product under the mouse is described with its name, stats and price.
Close: E · Esc · the close button (총괄 결정 B-5).
"""
from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton, DirectFrame
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import TextNode

from . import availability, price_for

INK = (.07, .07, .075, .97)
TEXT = (.93, .93, .93, 1)
MUTED = (.55, .55, .56, 1)
CRIMSON = (.70, .07, .10, 1)
PRICE = (.84, .84, .84, 1)
ROW_COLORS = (                      # ready / click / rollover / disabled
    (.16, .16, .17, 1),
    (.50, .05, .08, 1),
    (.27, .27, .28, 1),
    (.10, .10, .11, 1),
)
CLOSE_HINT = '닫기  E · Esc'


def describe(product):
    """One-line stats for the hovered product, from item_stats (no extra data source)."""
    from item_stats import ARMORS, TOOLS, WEAPONS
    if product.effect == 'weapon' and product.id in WEAPONS:
        w = WEAPONS[product.id]
        return f'공격력 {w.damage}  ·  공격속도 {w.speed}', w.description
    if product.effect == 'armor' and product.id in ARMORS:
        a = ARMORS[product.id]
        extra = f'  ·  체력 {a.health_bonus:+d}' if a.health_bonus else ''
        return f'방어력 {a.defense}{extra}', a.description
    if product.effect == 'tool' and product.id in TOOLS:
        return ('보조 도구' if TOOLS[product.id].passive else '도구'), TOOLS[product.id].description
    return {'skill': '스킬', 'health': '최대 체력 강화', 'attack_speed': '공격 속도 강화'}.get(product.effect, '수련'), ''


class ShopPanel:
    def __init__(self, game, font):
        self.font = font
        self.game = game
        self.root = DirectFrame(parent=game.aspect2d, frameColor=INK,
                                frameSize=(-.83, .83, -.62, .62), suppressMouse=False)
        self.root.setBin('fixed', 860)
        self.accent = DirectFrame(parent=self.root, frameColor=CRIMSON, frameSize=(-.83, -.815, -.62, .62))
        self.title = self._text(self.root, (-.72, .46), .072)
        self.balance = self._text(self.root, (.71, .465), .043, PRICE, TextNode.ARight)
        self.detail_name = self._text(self.root, (-.72, -.40), .040)
        self.detail_stats = self._text(self.root, (-.72, -.455), .034, PRICE)
        self.detail_desc = self._text(self.root, (-.72, -.505), .031, MUTED, wordwrap=34)
        self.reply = self._text(self.root, (-.72, -.575), .040, CRIMSON)
        self.prompt = OnscreenText(parent=game.aspect2d, text='E  상점 열기', font=font,
                                   pos=(0, -.76), scale=.045, fg=TEXT, shadow=(0, 0, 0, 1))
        self.close_button = DirectButton(
            parent=self.root, text=CLOSE_HINT, text_font=font, text_scale=.038, text_fg=TEXT,
            pos=(.60, 0, -.56), frameSize=(-.17, .17, -.038, .056),
            relief=DGG.FLAT, frameColor=ROW_COLORS, suppressMouse=False,
        )
        self.rows = []
        self._balance = None
        self.hide()
        self.hint(False)

    def _text(self, parent, pos, scale, color=TEXT, align=TextNode.ALeft, text='', wordwrap=None):
        return OnscreenText(parent=parent, text=text, font=self.font, pos=pos, scale=scale,
                            fg=color, align=align, mayChange=True, wordwrap=wordwrap)

    def _clear_rows(self):
        for row in self.rows:
            row.destroy()
        self.rows.clear()

    def show_detail(self, product, price_text=''):
        if product is None:
            for node in (self.detail_name, self.detail_stats, self.detail_desc):
                node.setText('')
            return
        stats, description = describe(product)
        self.detail_name.setText(product.name + (f'   {price_text}' if price_text else ''))
        self.detail_stats.setText(stats)
        self.detail_desc.setText(description)

    def show(self, catalog, game, buy, close):
        self._clear_rows()
        self.title.setText(catalog.title)
        self.close_button['command'] = close
        self.update_balance(game.gold)
        self.reply.setText('')
        self.show_detail(None)
        # The original shop presents merchandise as a horizontal shelf/grid.
        # Cards keep that browsing shape while fitting the complete catalog on screen.
        columns = 3
        card_w, card_h = .235, .095
        x_centers = (-.51, 0., .51)
        z_centers = (.29, .055, -.18)
        for index, product in enumerate(catalog.products):
            state = availability(game, product)
            enabled = state in ('available', 'duplicate')
            col, row_index = index % columns, index // columns
            row = DirectButton(
                parent=self.root, pos=(x_centers[col], 0, z_centers[row_index]),
                frameSize=(-card_w, card_w, -card_h, card_h), relief=DGG.FLAT,
                frameColor=ROW_COLORS,
                suppressMouse=False,
                state=DGG.NORMAL if enabled else DGG.DISABLED,
                command=buy if enabled else None, extraArgs=[product.id],
            )
            self._text(row, (0, .042), .035, TEXT if enabled else MUTED,
                       TextNode.ACenter, text=product.name, wordwrap=12)
            price = f'{price_for(game, product):,} gold'
            suffix = {'duplicate': ' · 보유', 'maxed': ' · 최대',
                      'unavailable': ' · 잠김'}.get(state, '')
            self._text(row, (0, -.062), .032, PRICE if enabled else MUTED,
                       TextNode.ACenter, price + suffix)
            # Original: the hovered product is described in the panel (m1..m14 frames).
            row.bind(DGG.ENTER, lambda _event, p=product, t=price + suffix: self.show_detail(p, t))
            row.bind(DGG.EXIT, lambda _event: self.show_detail(None))
            self.rows.append(row)
        self.root.show()

    def response(self, text):
        self.reply.setText(text)

    def update_balance(self, gold):
        if gold != self._balance:
            self.balance.setText(f'보유  {int(gold):,} gold')
            self._balance = gold

    def hint(self, visible):
        if visible:
            self.prompt.show()
        else:
            self.prompt.hide()

    def hide(self):
        self.root.hide()

    def destroy(self):
        self._clear_rows()
        self.prompt.destroy()
        self.root.destroy()
