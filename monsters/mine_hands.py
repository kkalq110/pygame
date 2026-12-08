"""mi5 boss hand sigils and the SQ6 worker damage hand-off."""
from dataclasses import dataclass
import math

from panda3d.core import Vec3

from .area_attacks import AreaMarker
from .behaviors import AreaAttack
from .projectiles import apply_monster_hit_reaction

SOURCE_FPS = 60
# SWF boss x=725.75, son1 x=350, son2 x=860. The 3D room X scale is 40 px/m.
HAND_OFFSETS = ((350 - 725.75)/40, (860 - 725.75)/40)


@dataclass
class MineHand:
    attack: AreaAttack
    marker: AreaMarker
    warning_remaining: float
    active_remaining: float
    frame_credit: float = 0.
    hit_player: bool = False


def clear_mine_hands(monster):
    for hand in monster.pop('mine_hands', ()):
        hand.marker.node.removeNode()


def warn_mine_hands(game, world, record, player, fall_height):
    monster = record['monster']
    spec = monster['spec']
    home = record['home_position']
    indices = (0,) if player[0] < home.x else (1,)
    if player[2] < home.z - 2:
        turn = monster.get('mine_hand_turn', 0)
        indices = (1 - indices[0],) if turn % 2 == 0 else (0, 1)
        monster['mine_hand_turn'] = turn + 1
    clear_mine_hands(monster)
    hands = monster['mine_hands'] = []
    for index in indices:
        x = home.x + HAND_OFFSETS[index]
        floor = world.floor_below(game, x, home.y, home.z + 1.)
        if floor < fall_height:
            continue
        attack = AreaAttack('aim', (x, home.y, floor), spec['hand_radius'], spec['hand_damage'],
                            spec['hand_height'], spec['hand_warning'], spec['hand_active'])
        marker = AreaMarker(game.render, attack, floor)
        hands.append(MineHand(attack, marker, spec['hand_warning'], spec['hand_active']))


def _overlaps(hand, position):
    x, y, z = hand.attack.center
    return (math.hypot(position[0] - x, position[1] - y) <= hand.attack.radius
            and -.35 <= position[2] - z < hand.attack.clearance)


def advance_mine_hands(game, monster, player, dt):
    hands = monster.get('mine_hands')
    if not hands:
        return
    workers = [npc for npc in getattr(game, 'npcs', ())
               if npc['id'] == 'mine_worker' and npc.get('health', 0) > 0 and not npc['root'].isEmpty()]
    kept = []
    for hand in hands:
        active_dt = dt
        if hand.warning_remaining > 0:
            active_dt = max(0., dt - hand.warning_remaining)
            hand.warning_remaining = max(0., hand.warning_remaining - dt)
            if hand.warning_remaining > 0:
                hand.marker.update(dt)
                kept.append(hand)
                continue
            hand.marker.strike(hand.attack, hand.active_remaining)
        active_dt = min(hand.active_remaining, active_dt)
        hand.active_remaining -= active_dt
        if not hand.hit_player and _overlaps(hand, player) and game.receive_damage(hand.attack.damage):
            x, y, z = hand.attack.center
            apply_monster_hit_reaction(game, Vec3(player[0]-x, player[1]-y, player[2]-z))
            hand.hit_player = True
        hand.frame_credit += active_dt*SOURCE_FPS
        ticks = int(hand.frame_credit + 1e-9)
        hand.frame_credit -= ticks
        if ticks and workers:
            from npcs import on_npc_hit
            for npc in workers:
                if npc['health'] > 0 and _overlaps(hand, npc['root'].getPos(game.render)):
                    on_npc_hit(game, npc, monster['spec']['worker_damage']*ticks)
        hand.marker.update(active_dt)
        if hand.active_remaining > 1e-9:
            kept.append(hand)
        else:
            hand.marker.node.removeNode()
    monster['mine_hands'] = kept
