"""Prices from REVIEW_gi_gs_20261128.md §5 and the SWF release handlers."""
from dataclasses import dataclass

from item_stats import ARMORS, TOOLS, WEAPONS


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    price: int
    effect: str | None = None


@dataclass(frozen=True)
class Catalog:
    title: str
    source_sprite: int
    products: tuple[Product, ...]


def _equipment(kind, item_id, price):
    items = {'weapon': WEAPONS, 'armor': ARMORS, 'tool': TOOLS}[kind]
    return Product(item_id, items[item_id].name, price, kind)


def weapon(item_id, price):
    return _equipment('weapon', item_id, price)


def armor(item_id, price):
    return _equipment('armor', item_id, price)


def tool(item_id, price):
    return _equipment('tool', item_id, price)


CATALOGS = {
    'weapon_1': Catalog('무기 상점', 2435, (
        weapon('W00', 150), weapon('W09', 500), weapon('W08', 1200), weapon('W07', 2000),
        armor('A00', 350), armor('A01', 2009), weapon('W06', 3800),
    )),
    'tool_1': Catalog('도구 상점', 2464, (
        tool('mini_pickaxe', 850), tool('illuminator', 500),
    )),
    'skill_1': Catalog('스킬 상점', 2491, (
        Product('uppercut', '올려치기', 3500, 'skill'), Product('charge', '돌진', 5000, 'skill'),
    )),
    'training_1': Catalog('훈련소', 2525, (
        Product('health_training', '체력 수련', 100, 'health'),
        Product('strength_training', '완력 수련', 10000, 'attack_speed'),
    )),
    'weapon_2': Catalog('무기 상점', 2934, (
        weapon('W05', 8282), weapon('W04', 14444), weapon('W03', 36900),
        armor('A02', 5000), armor('A03', 11000), armor('A04', 24000),
    )),
    'skill_2': Catalog('스킬 상점', 2940, (
        Product('doppelganger', '분신', 10000, 'skill'), Product('god_of_pickaxe', '곡괭이 강림', 30000, 'skill'),
    )),
    'training_2': Catalog('고급 훈련소', 2954, (
        Product('charge_training', '돌진 수련', 3500),
        Product('doppelganger_training', '분신 수련', 5000),
        Product('emergency_jump', '공중 탈출', 1000),
        Product('uppercut_training', '올려치기 수련', 3000),
    )),
    'secret_tools': Catalog('뒷골목 도구점', 3110, (
        tool('robak_shoes', 1500),
        tool('strength_bracelet', 27500), tool('power_gloves', 1500),
    )),
}
