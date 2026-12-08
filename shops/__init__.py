"""Shop transactions and counter/input integration for the live game."""
from __future__ import annotations

import math
from dataclasses import dataclass

from building_geometry import contains, parts, to_local
from game_config import PLAYER_RADIUS
from item_stats import TOOLS
from story_unlocks import ownership_flag
from .catalog import CATALOGS, Catalog


# Only bind rooms with a known shop role. New room definitions can specify
# shop_id, shop_dealer (NPC id) and shop_counter ([x,y,z] in room coordinates).
ROOMS = {
    'equipment_shop': ('weapon_1', 'weapon_dealer'),
    'tool_shop': ('tool_1', 'tool_dealer'),
    'skill_shop': ('skill_1', 'skill_dealer'),
    'gym': ('training_1', 'trainer'),
    'city_weapon_shop': ('weapon_2', 'weapon_dealer'),
    'city_skill_shop': ('skill_2', 'skill_dealer'),
    'city_gym': ('training_2', None),
    'secret_tool_shop': ('secret_tools', 'tool_dealer'),
}
RESPONSES = {
    'open': '상품을 골라보세요.',
    'bought': '고맙습니다.',
    'no_money': '골드가 부족합니다.',
    'duplicate': '이미 구입한 상품입니다.',
    'unavailable': '지금은 구입할 수 없습니다.',
    'maxed': '이미 최고 단계입니다.',
}
CLOSE_AND_FORWARD = frozenset(('f10', 'f7', 'shift-f7', 'm', 'o', 'j'))


def _shop_role(room):
    shop_id, dealer_id = ROOMS.get(room['id'], (None, None))
    return room.get('shop_id', shop_id), room.get('shop_dealer', dealer_id)


@dataclass(frozen=True)
class Counter:
    shop_id: str
    room: dict
    dealer: dict | None


def find_counter(game):
    world = getattr(game, 'reference_world', None)
    if world is None or not world.current:
        return None
    player = (game.player_x, game.player_y, game.player_z)
    for room in world.current.get('buildings', ()):
        shop_id, dealer_id = _shop_role(room)
        if shop_id not in CATALOGS or not contains(room, player):
            continue
        x, y, z = to_local(room, player)
        anchor = room.get('shop_counter')
        if anchor is not None:
            near = math.hypot(x - anchor[0], y - anchor[1]) <= 1.15 and abs(z - anchor[2]) <= .9
        else:
            props = {p['name']: p for p in parts(room)}
            counter = props.get('Counter')
            if counter is not None:
                cx, cy, _ = counter['pos']
                width, depth, _ = counter['size']
                front = cx - width / 2
                near = (front - 1.0 <= x <= front + PLAYER_RADIUS
                        and abs(y - cy) <= depth / 2 + PLAYER_RADIUS and abs(z - .14) <= .9)
            else:
                mat = props.get('TrainingMat')
                near = (mat is not None and abs(x) <= mat['size'][0] / 2
                        and abs(y) <= mat['size'][1] / 2 and abs(z - .14) <= .9)
        if near:
            dealer = next((r for r in getattr(game, 'npcs', ()) if r['id'] == dealer_id
                           and not r['root'].isEmpty()
                           and contains(room, r['root'].getPos(game.render))), None)
            return Counter(shop_id, room, dealer)
    return None


def _quest_state(game):
    return game.npc_system['quests']


def catalog_for(game, shop_id):
    catalog = CATALOGS[shop_id]
    if shop_id == 'skill_1' and getattr(getattr(game, 'story_flow', None), 'world_stage', 1) >= 3:
        world = getattr(game, 'reference_world', None)
        rooms = getattr(world, 'definitions', {}).values()
        if not any(_shop_role(room)[0] == 'skill_2' for region in rooms for room in region.get('buildings', ())):
            # Existing layouts without a later counter keep access to purchased skill progression.
            return Catalog(catalog.title, catalog.source_sprite, catalog.products + CATALOGS['skill_2'].products)
    return catalog


def _health_training_count(game):
    return max(0, int(_quest_state(game).flags.get('shop_health_training', 0)))


def price_for(game, product):
    if product.effect == 'health':
        return product.price * (1 + _health_training_count(game))
    if product.effect == 'attack_speed':
        return product.price * (1 + max(0, int(getattr(game, 'attack_speed_upgrades', 0))))
    return product.price


def availability(game, product):
    """Return a UI status independent of the buyer's current purse."""
    eq = game.equipment
    effect = product.effect
    item = product.id
    if effect is None:
        return 'unavailable'
    if effect == 'health':
        return 'maxed' if _health_training_count(game) >= 80 else 'available'
    if effect == 'attack_speed':
        return 'available'
    if effect == 'skill':
        equipped = False
    elif effect == 'weapon':
        if item not in eq.weapons:
            return 'unavailable'
        equipped = eq.weapon_id == item or (item == 'W00' and game.first_pickaxe_collected)
    elif effect == 'armor':
        if item not in eq.armors:
            return 'unavailable'
        equipped = eq.armor_id == item
    elif effect == 'tool' and item in TOOLS:
        equipped = item == eq.tool_id or item in eq.passive_tools
    else:
        return 'unavailable'
    return 'duplicate' if equipped or _quest_state(game).flags.get(ownership_flag(item)) else 'available'


def _grant(game, product):
    eq = game.equipment
    item = product.id
    effect = product.effect
    if effect == 'health':
        game.base_max_health += 5
        game.health = game.max_health
        state = _quest_state(game)
        state.set_flag('shop_health_training', _health_training_count(game) + 1)
        return '체력을 단련했습니다.'
    if effect == 'attack_speed':
        game.attack_speed_upgrades = int(getattr(game, 'attack_speed_upgrades', 0)) + 1
        return '완력을 단련했습니다.'
    if effect != 'skill' and not getattr(eq, f'equip_{effect}')(item):
        return None
    _quest_state(game).set_flag(ownership_flag(item), 1)
    if effect == 'skill':
        return f'{product.name} 습득'
    return f'{product.name} 획득'


class ShopController:
    def __init__(self, game, view):
        self.game = game
        self.view = view
        self.counter = None
        self.region_root = None

    def _blocked(self):
        g = self.game
        from npcs import dialogue_open, ui_visible

        world = getattr(g, 'reference_world', None)
        nav = getattr(world, 'navigation', None)
        flow = getattr(g, 'story_flow', None)
        return (world is None or getattr(nav, 'transition', None) is not None
                or getattr(g, 'health', 1) <= 0
                or getattr(getattr(g, 'options', None), 'visible', False)
                or getattr(g, 'opening_active', False)
                or (flow is not None and (flow.blocks_input or flow.intro.busy or flow.intro.active))
                or getattr(getattr(g, 'inventory', None), 'visible', False)
                or getattr(getattr(g, 'main_menu', None), 'visible', False)
                or dialogue_open(g) or ui_visible(g))

    def _current_counter(self):
        return None if self._blocked() else find_counter(self.game)

    def _validate(self, current):
        if self.counter is None:
            return False
        if (current is None or self.region_root is not self.game.reference_world.root
                or current.room is not self.counter.room or current.shop_id != self.counter.shop_id
                or current.dealer is not self.counter.dealer):
            self.close()
            return False
        return True

    def handle_input(self, event):
        if event == 'e' or self.counter is not None:
            current = self._current_counter()
            if self._validate(current):
                if event in ('e', 'escape'):
                    self.close()
                    return True
                if event in CLOSE_AND_FORWARD:
                    self.close()
                    return False
                return event == 'mouse1'
            if event == 'e' and current is not None:
                self.counter = current
                self.region_root = self.game.reference_world.root
                self.game.attack_held = False
                self.view.show(catalog_for(self.game, current.shop_id), self.game, self.buy, self.close)
                self.view.hint(False)
                self._respond('open')
                if current.dealer is not None:
                    from npcs import on_npc_greeted

                    on_npc_greeted(self.game, current.dealer['id'])
                return True
        return False

    def _respond(self, event):
        dealer = self.counter.dealer
        line = None
        if dealer is not None:
            events = dealer['entry']['dialogue'].get('events', {})
            line = events.get(event)
            if dealer['id'] == 'tool_dealer':
                if event == 'no_money':
                    line = line or events.get('refuse')
                elif event == 'duplicate':
                    line = line or RESPONSES['duplicate']
            if line:
                dealer['override'], dealer['override_t'] = line, 3.
        text = line or RESPONSES[event]
        self.view.response(text)
        return text

    def buy(self, item_id):
        """Entry point for a product button release. Recheck counter and balance."""
        if not self._validate(self._current_counter()):
            return False
        g = self.game
        product = next((p for p in catalog_for(g, self.counter.shop_id).products if p.id == item_id), None)
        if product is None:
            return False
        price = price_for(g, product)
        state = availability(g, product)
        if state == 'unavailable':
            self._respond(state)
            return False
        balance = int(g.gold)
        if balance < price:
            self._respond('no_money')
            return False
        if state != 'available':
            self._respond(state)
            return False
        g.gold = balance - price
        try:
            notice = _grant(g, product)
        except Exception:
            g.gold = balance
            raise
        if notice is None:
            g.gold = balance
            self._respond('unavailable')
            return False
        _quest_state(g).log.append(('SHOP', f'{notice} · {price:,} gold'))
        response = self._respond('bought')
        g.show_notice(f'{notice} · {response}')
        meter = getattr(g, 'health_bar', None)
        if meter is not None:
            meter.update()
        self.close()
        return True

    def close(self):
        self.counter = None
        self.region_root = None
        self.view.hide()

    def tick(self, task):
        current = self._current_counter()
        if self._validate(current):
            self.view.update_balance(self.game.gold)
        self.view.hint(current is not None and self.counter is None)
        return task.cont

    def destroy(self):
        self.close()
        self.view.destroy()
