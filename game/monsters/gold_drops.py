"""Per-instance SWF gold rules and their one-coin 3D representation."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache
import json
import math
from pathlib import Path
import random

from panda3d.core import BitMask32, NodePath

from game_config import GRAVITY, PLAYER_HEIGHT, PLAYER_RADIUS
from .swf_source import parse_expr

TABLE_PATH = Path(__file__).with_name('observations') / 'swf_gold_drops.json'
COIN_RADIUS = .22
FLOOR_EPSILON = .001
COIN_ASSET = Path(__file__).resolve().parents[1] / 'assets' / 'game_ready' / 'items' / 'gold_coin.glb'
HUNCHED_ZOMBIE_TREASURE_BONUS = 300  # SWF frame 130, PlaceObject2_2334_12


@dataclass(frozen=True)
class GoldDrop:
    status: str
    rolled_gold: int = 0
    pickup_code: str | None = None
    seed_key: str = ''

    @property
    def has_coin(self):
        return self.rolled_gold > 0 or self.pickup_code is not None

    def pickup_amount(self):
        if self.pickup_code is None:
            return self.rolled_gold
        rng = random.Random(f'{self.seed_key}|pickup')
        return self.rolled_gold + _roll(self.pickup_code, rng)


@cache
def load_drop_table():
    data = json.loads(TABLE_PATH.read_text(encoding='utf-8'))
    if data['schema_version'] != 1:
        raise ValueError('Unsupported SWF gold drop table version')
    instances = data['instances']
    table = {(row['species'], row['label'], row['instance']): row for row in instances}
    if len(table) != len(instances):
        raise ValueError('Duplicate instance in SWF gold drop table')
    return table


def _roll(code, rng):
    base, count = parse_expr(code)
    if not base.is_integer() or count < 1:
        raise ValueError(f'Invalid SWF gold drop expression: {code}')
    return int(base) + rng.randrange(count)


def resolve_drop(provenance):
    """Resolve only map instances with an explicit SWF label and instance."""
    if provenance.get('resolution') != 'explicit':
        return GoldDrop('unconfirmed')
    key = (provenance.get('species'), provenance.get('source_label'),
           provenance.get('source_instance'))
    row = load_drop_table().get(key)
    if row is None or not row['in_runtime_swf_monsters']:
        return GoldDrop('unconfirmed')

    status = row['status']
    if status == 'confirmed_no_drop':
        return GoldDrop(status)
    if status not in ('swf_code', 'swf_code_no_own_coin'):
        return GoldDrop('unconfirmed')

    own = row['own_coin']
    if own.get('conditional'):
        return GoldDrop('unconfirmed')
    species, label, instance = key
    seed_key = f"gold|{provenance.get('seed', 0)}|{species}|{label}|{instance}"
    rng = random.Random(seed_key)
    amount = 0
    pickup_code = None
    if own['pickup_code']:
        if own['timing'] == 'on_pickup':
            pickup_code = own['code']
        else:
            amount = _roll(own['code'], rng)
    for donor in row['extra_coins']:
        amount += sum(_roll(donor['code'], rng) for _ in range(donor['count']))
    return GoldDrop(status, amount, pickup_code, seed_key)


@dataclass
class GoldCoin:
    root: NodePath
    drop: GoldDrop
    fall_z: float
    velocity_z: float = 2.5
    landed: bool = False


def _make_coin(parent, loader=None):
    if loader is not None and COIN_ASSET.is_file():
        from panda3d.core import Filename
        root = parent.attachNewNode('gold-coin')
        model = loader.loadModel(Filename.fromOsSpecific(str(COIN_ASSET)).getFullpath())
        model.reparentTo(root)
        model.setPos(0, 0, COIN_RADIUS)
        root.hide(BitMask32.bit(2))
        return root
    from .visuals import _ellipsoid

    root = parent.attachNewNode('gold-coin')
    rim = _ellipsoid('coin-rim', (COIN_RADIUS, .052, COIN_RADIUS), (.78, .43, .065, 1))
    face = _ellipsoid('coin-face', (.179, .065, .179), (1, .75, .22, 1))
    for part in (rim, face):
        part.reparentTo(root)
        part.setZ(COIN_RADIUS)
    root.setLightOff()
    root.setShaderOff(1)
    root.hide(BitMask32.bit(2))  # Exclude the pickup from the world shadow pass.
    return root


def drop_on_defeat(game, record):
    """Called only when combat damage takes a live target to zero HP."""
    monster = record.get('monster')
    if not monster or monster.get('fell') or 'gold_drop' in record:
        return
    authored_gold = record.get('gold_reward')
    if type(authored_gold) is int and authored_gold > 0:
        drop = GoldDrop('authored_balance', authored_gold)
    else:
        drop = resolve_drop(record.get('provenance', {}))
    _spawn_defeat_coin(game, record, drop)


def drop_hunched_zombie_gold(game, record, *, paid):
    """Queue the mainland NPC's corpse coin. The treasure flag is sampled on death."""
    if (record.get('id') != 'hunched_zombie' or not record.get('npc_combat')
            or record.get('health', 1) > 0 or 'gold_drop' in record):
        return
    source = load_drop_table()['intro_zombie', '신대륙', 'zombie']
    amount = int(parse_expr(source['own_coin']['code'])[0])
    if paid:
        amount += HUNCHED_ZOMBIE_TREASURE_BONUS
    _spawn_defeat_coin(game, record, GoldDrop(source['status'], amount))


def _spawn_defeat_coin(game, record, drop):
    record['gold_drop'] = drop
    if not drop.has_coin or record['root'].isEmpty():
        return

    from .controller import _world, fall_limit

    position = record['root'].getPos(game.render)
    fall_z = fall_limit(game, _world(game), record)
    if position.z < fall_z:
        return
    root = _make_coin(game.render, getattr(game, 'loader', None))
    root.setPos(position.x, position.y, position.z + .24)
    if not hasattr(game, 'gold_coins'):
        game.gold_coins = []
    game.gold_coins.append(GoldCoin(root, drop, fall_z))


def update_gold_coins(game, dt, world, player):
    coins = getattr(game, 'gold_coins', ())
    if not coins or dt <= 0:
        return
    kept = []
    for coin in coins:
        root = coin.root
        if root.isEmpty():
            continue
        x, y, z = root.getPos(game.render)
        if not coin.landed:
            next_z = z + coin.velocity_z * dt - .5 * GRAVITY * dt * dt
            coin.velocity_z -= GRAVITY * dt
            if coin.velocity_z <= 0:
                # World floor queries permit a step above the probe. A falling
                # coin must choose a surface below its previous bottom instead.
                step_up = getattr(world, 'step_up', .35)
                floor = world.floor_below(game, x, y, z - step_up + FLOOR_EPSILON)
                if coin.fall_z <= floor <= z + FLOOR_EPSILON and next_z <= floor:
                    next_z = floor
                    coin.landed = True
            if not coin.landed and next_z < coin.fall_z:
                root.removeNode()
                continue
            z = next_z
            root.setZ(game.render, z)
        root.setH(root.getH() + 180 * dt)
        if (coin.landed and math.hypot(x - player[0], y - player[1]) <= COIN_RADIUS + PLAYER_RADIUS
                and player[2] <= z + 2 * COIN_RADIUS and player[2] + PLAYER_HEIGHT >= z):
            amount = coin.drop.pickup_amount()
            root.removeNode()
            game.gold = int(getattr(game, 'gold', 0)) + amount
            if hasattr(game, 'show_notice'):
                game.show_notice(f'{amount} gold를 습득했습니다.')
        else:
            kept.append(coin)
    game.gold_coins = kept


def clear_gold_coins(game):
    for coin in getattr(game, 'gold_coins', ()):
        coin.root.removeNode()
    game.gold_coins = []
