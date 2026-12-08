"""Runtime entry points: create_monster(game, species, position) and update_monsters(game, dt).

Records are appended to ``game.dummies`` with the same keys as the training
dummies (root, hostile, cooldown, health, max_health, health_label, floor_z,
grounded, velocity, damage, home_position), so every existing damage path
(melee, uppercut, charge, sonic dash, doppelganger, god skill, deal_damage,
launch_target, knockback, reset_training_targets) applies unchanged.

Frame order (wired by root in core): ``game._update_dummies(dt)`` first (core
physics, melee hit, hostile contact damage), then ``update_monsters(game, dt)``.
Monster-specific data lives under record['monster']; core never needs it.
"""
from __future__ import annotations

import math
import random

from panda3d.core import Vec3

from . import species as species_mod
from . import swf_source
from .area_attacks import clear_marker, update_area_attack
from .behaviors import Brain, Context
from .mine_hands import advance_mine_hands, clear_mine_hands, warn_mine_hands
from .species import (
    AUREOLE_KEEPER, CULT_BOSS, CULT_WARDEN, LAKE_JUMP_DOG, LAKE_MERMAID, LAKE_MERMAID_QUEEN, LAKE_MORAY,
    LEAP_ATTACKERS, MINE_BOSS, MINE_SCOUT, SEOKCHEONHONG, VORPAL_RABBIT,
)
from .visuals import MonsterVisual, SIZE, _ellipsoid
from .world import DefaultWorld

DEFAULT_WORLD = DefaultWorld()
FLY_GRAVITY = 12.0          # flyers fall back to hover height after a launch at half gravity
SWF_FRAMES_PER_SECOND = 60


def set_world(game, world):
    """Plug in the 3D-terrain world: player_position / floor_below / in_attack_range (+ optional constrain)."""
    game.monster_world = world


def _world(game):
    return getattr(game, 'monster_world', None) or DEFAULT_WORLD


def _stats(species, spec, source_label, source_instance, seed):
    """HP / contact damage: the original AS2 roll of the given (or the species' default) SWF instance.
    Species without an original placement fall back to balance.json runtime values (provenance says so)."""
    if swf_source.available(species):
        r = swf_source.roll(species, source_label, source_instance, seed)
        contact = r['contact_damage'] if r['contact_damage'] is not None else spec['contact_damage']
        prov = dict(r['provenance'])
        if r['contact_damage'] is None:
            prov['contact_damage_fallback'] = 'balance_runtime'
        return r['hp'], contact, prov
    if source_label is not None or source_instance is not None:
        raise swf_source.SourceError(f'{species}: no original SWF placement to resolve {source_label}/{source_instance}')
    return spec['max_health'], spec['contact_damage'], {'source': 'balance_runtime', 'species': species,
                                                        'hp_status': spec.status('max_health')}


def create_monster(game, species, position, *, heading=None, seed=None, escorts=None,
                   source_label=None, source_instance=None):
    """Spawn one monster. HP / contact damage come from the original SWF instance (source_label = root frame
    label such as 'fy3', source_instance = its instance name such as 'dog1'); without them the species'
    default original label is used. The draw is reproducible from (seed, species, label, instance) and is
    recorded in record['provenance'].

    escorts=None (default): big_flower spawns its observed 2 flower_hopper escorts ONLY when no source
    placement is given - a map built from the SWF already lists those flowers (fy4: flower21/flower31),
    so passing source_label never duplicates them. Escorts are in record['monster']['escorts'] and in
    game.dummies."""
    spec = species_mod.get(species)
    world = _world(game)
    if not hasattr(game, 'dummies'):
        game.dummies = []
    if not hasattr(game, 'monsters'):
        game.monsters = []
    if seed is None:
        seed = len(game.monsters)
    hp, contact, provenance = _stats(species, spec, source_label, source_instance, seed)
    if escorts is None:
        escorts = source_label is None and source_instance is None
    x, y, z = (float(v) for v in position)
    floor = world.floor_below(game, x, y, z)
    if spec.locomotion == 'fly' and z <= floor + .05:
        z = floor + spec['hover_height']
    root = game.render.attachNewNode(f'monster-{species}')
    root.setPos(x, y, z)
    visual = MonsterVisual(game, species, root)
    if heading is not None:
        visual.node.setH(heading)
    height = SIZE[species][2]
    label = (game._world_text(root, f'HP {hp:g}', height+.4, (.9, .95, 1, 1))
             if hasattr(game, '_world_text') else None)
    if label is not None:label.hide()
    rng = random.Random(seed)
    cooldown_frames = provenance.get('contact_cooldown_frames')
    cooldown = cooldown_frames / SWF_FRAMES_PER_SECOND if cooldown_frames is not None else (
        2. if species == 'intro_zombie' else 1.5)
    ranged = dict(spec.ranged)
    alternate_speed = ranged.get('speed_by_source_label', {}).get(provenance.get('source_label'))
    if alternate_speed is not None:
        ranged['speed'] = alternate_speed
    attack_frames = provenance.get('attack_period_frames')
    attack_period = attack_frames / SWF_FRAMES_PER_SECOND if attack_frames is not None else (
        rng.uniform(*ranged.get('attack_period_s', (2., 2.))) if ranged else 0.)
    brain = Brain(spec, phase=rng.random()*2)
    if 'move_speed_tenths' in provenance:
        brain.move_speed = provenance['move_speed_tenths'] * SWF_FRAMES_PER_SECOND / (10 * 40)
    if attack_period > 0:
        brain.ranged_period = attack_period
    if species == LAKE_JUMP_DOG:
        brain.attack_wait = rng.uniform(0., attack_period)
    record = dict(
        root=root, hostile=False, cooldown=0., damage=0, max_health=hp, health=hp, health_label=label,
        home_position=Vec3(x, y, z), floor_z=floor,
        grounded=spec.locomotion != 'fly' and abs(z-floor) <= .035, velocity=Vec3(0),
        contact_damage=contact,                    # original AS2 mdmg roll (core subtracts defense itself)
        hurts_on_touch=bool(contact > 0 and (not ranged or species in (SEOKCHEONHONG, CULT_BOSS, LAKE_MORAY))
                            and species != 'club_goblin'),
        contact_range=max(spec['attack_range'], spec['body_radius'] + .3),
        contact_cooldown=cooldown,
        attack_period=attack_period,
        boss=spec.boss,
        provenance=provenance,
        # world-axis AABB used by core (melee/skill/clone/charge/contact). The root is not rotated
        # (only the visual turns), so the footprint must not depend on facing: square of the longest side.
        bounds_size=(max(SIZE[species][:2]), max(SIZE[species][:2]), SIZE[species][2]),
        monster=dict(species=species, spec=spec, brain=brain, visual=visual, ranged=ranged,
                     air_z=z if spec.locomotion == 'fly' else None, air_vz=0., debris=[], debris_t=0.,
                     home_floor=floor, fell=False,
                     escorts=[]),
    )
    if species == 'big_flower':
        strike_key = 'strike_damage_gs4' if provenance.get('source_label') == 'gs4' else 'strike_damage'
        record['strike_damage'] = spec[strike_key]
    elif species in (SEOKCHEONHONG, CULT_WARDEN, CULT_BOSS, MINE_SCOUT, MINE_BOSS, LAKE_MORAY):
        record['strike_damage'] = provenance.get('strike_damage_rolled', spec['strike_damage'])
    elif species == VORPAL_RABBIT or species in LEAP_ATTACKERS:
        record['monster']['base_contact_damage'] = contact
        if provenance.get('source_label') == 'sn2':
            record['monster']['brain'].move_speed = spec['cave_speed']
    if provenance.get('contact_ignores_defense'):
        record['monster']['base_contact_damage'] = contact
    game.dummies.append(record)
    game.monsters.append(record)
    if escorts:
        k = 0
        boss_label = provenance.get('source_label')
        for escort_species, count in spec.escort:
            # the original boss room's own escort instances (fy4: flower21, flower31) when available
            pool = [r['instance'] for r in swf_source.instances_in(boss_label, escort_species)] if boss_label else []
            for _ in range(count):
                side = -1 if k % 2 == 0 else 1
                offset = side * (spec['body_radius'] + 1.0 + .6*(k // 2))
                child = create_monster(game, escort_species, (x + offset, y, z), seed=rng.randrange(1 << 30),
                                       escorts=False, source_label=boss_label if k < len(pool) else None,
                                       source_instance=pool[k] if k < len(pool) else None)
                child['monster']['escort_of'] = record
                record['monster']['escorts'].append(child)
                k += 1
    return record


def restore_cult_boss_corpse(record, *, ambush_spent=False):
    """Restore the MQ >= 10 visual without reporting a new kill or starting a drop."""
    monster = record['monster']
    if monster['species'] != CULT_BOSS:
        raise ValueError('Only the chamber boss has a quest corpse')
    record.update(health=0., dead=True, hostile=False, strike_active=False, velocity=Vec3(0))
    monster['ambush_spent'] = bool(ambush_spent)
    monster.pop('ambush', None)
    monster['brain'].state = 'dead'
    monster['brain'].despawned = True
    monster['visual'].play('Death', loop=False, restart=True)
    monster['visual'].update(monster['spec']['death_burst'])
    record['root'].show()


def start_cult_ambush(game, *, on_complete):
    """Begin the MQ 11 exit feint. The corpse stays absent from combat targets."""
    for record in getattr(game, 'monsters', ()):
        m = record['monster']
        if (m['species'] != CULT_BOSS or record['health'] > 0 or record['root'].isEmpty()
                or m.get('ambush_spent') or m.get('ambush')):
            continue
        m['ambush'] = dict(remaining=m['spec']['ambush_duration'], on_complete=on_complete)
        record['root'].show()
        m['visual'].play('Attack', loop=False, restart=True)
        return True
    return False


def _update_cult_ambush(game, record, position, dt):
    m = record['monster']
    active = m['ambush']
    m['visual'].update(dt)
    active['remaining'] -= dt
    if active['remaining'] <= 1e-9:
        m.pop('ambush')
        m['ambush_spent'] = True
        m['visual'].play('Death', loop=False, restart=True)
        _spawn_debris(game, m, position, m['spec'])
        active['on_complete']()


def _player(game, world):
    return world.player_position(game)


def update_monsters(game, dt):
    world = _world(game)
    player = _player(game, world)
    from .gold_drops import update_gold_coins
    from .projectiles import update_projectiles
    for record in getattr(game, 'monsters', ()):
        _update_one(game, world, record, player, dt)
    update_projectiles(game,dt,world,player)
    update_gold_coins(game, dt, world, player)


LEDGE_DROP = .6             # walkers refuse a step that drops more than this (hoppers may jump down)
FALL_MARGIN = 15.           # below the lowest platform bottom by this much = fell out of the map


def _no_floor_level(game):
    """Floors below every platform bottom mean 'no floor here' (finite cliff maps)."""
    plats = getattr(game, 'platforms', ()) or ()
    # Platform.bottom = min(profile z) - thickness on ramps; old flat blocks fall back to top - thickness
    return min(getattr(p, 'bottom', p.top - p.thickness) for p in plats) if plats else None


def fall_limit(game, world, record):
    custom = getattr(world, 'fall_limit', None)
    if custom is not None:
        return custom(game)
    gap = _no_floor_level(game)
    if gap is not None:
        return gap - FALL_MARGIN
    home = record.get('home_position')
    if home is None:
        home = record['root'].getPos(game.render)
    return home.z - FALL_MARGIN


def _flyer_floor(game, world, m, x, y, direction):
    """Hover reference for flyers: highest floor under / just ahead of the flyer, held over gaps."""
    gap = _no_floor_level(game)
    best = None
    for dx, dy in ((0., 0.), (direction[0]*1.2, direction[1]*1.2)):
        f = world.floor_below(game, x+dx, y+dy, 1e5)
        if gap is not None and f < gap:
            continue                                   # over a pit: not a floor
        best = f if best is None else max(best, f)
    if best is None:
        best = m.get('ref_floor', m['home_floor'])
    m['ref_floor'] = best
    return best


def _update_one(game, world, record, player, dt):
    m = record['monster']
    spec, brain, visual = m['spec'], m['brain'], m['visual']
    root = record['root']
    pos = root.getPos(game.render)
    if m.get('ambush') is not None:
        _update_cult_ambush(game, record, pos, dt)
        return
    fly = spec.locomotion == 'fly'
    if fly:
        if m['air_vz'] == 0. and abs(pos.z - m['air_z']) > .5:
            m['air_z'] = pos.z                         # moved by someone else (reset_training_targets, map code)
        pos.z = m['air_z']
        vel = record.get('velocity', Vec3(0))
        if vel.z > 0:                       # launched by an uppercut / god skill this frame
            m['air_vz'] = max(m['air_vz'], vel.z)
        record['velocity'] = Vec3(vel.x, vel.y, 0)
        record['grounded'] = False
    if spec.boss:                            # observed: the boss keeps its stance under W00 hits (3:45-3:49)
        vel = record.get('velocity', Vec3(0))
        record['velocity'] = Vec3(0, 0, vel.z)
    alive = record.get('health', 0) > 0
    if alive and pos.z < fall_limit(game, world, record):
        if spec.boss:
            # A boss that falls off a finite map returns to its perch. Falling
            # is not a kill and must not leave the arena permanently locked.
            root.setPos(game.render, record['home_position'])
            record['health'] = record['max_health']
            record['velocity'] = Vec3(0)
            record['grounded'] = spec.locomotion != 'fly'
            if fly:
                m['air_z'], m['air_vz'] = record['home_position'].z, 0.
            m['fell'] = False
            m['brain'] = Brain(spec, phase=random.random()*2)
            clear_marker(m)
            clear_mine_hands(m)
            root.show()
            if record.get('health_label') is not None:
                record['health_label'].node().setText(f"HP {record['health']:g}")
            return
        record['health'] = 0                           # fell out of a finite map: silent despawn, no kill burst
        m['fell'] = True
        root.hide()
        alive = False
    if alive and spec.species == AUREOLE_KEEPER:
        if pos != record['home_position']:
            pos = record['home_position']
            root.setPos(game.render, pos)
        record['velocity'] = Vec3(0)
        record['grounded'] = True
        record.pop('launch_ceiling', None)
    if fly:
        dx, dy = player[0]-pos.x, player[1]-pos.y
        d = math.hypot(dx, dy) or 1.
        floor = _flyer_floor(game, world, m, pos.x, pos.y, (dx/d, dy/d))
    else:
        floor = world.floor_below(game, pos.x, pos.y, pos.z)
        record['floor_z'] = floor
    in_range = world.in_attack_range(game, record, spec, player) if alive else False
    ctx = Context((pos.x, pos.y, pos.z), player, floor, bool(record.get('grounded')) or fly,
                  float(record.get('health', 0)), in_range, bool(getattr(game, 'attacking', False)))
    intent = brain.update(dt, ctx)

    record['strike_active'] = bool(intent.hostile and alive)
    record['hostile'] = bool(alive and (record['strike_active'] or record['hurts_on_touch']))
    if m['species'] == VORPAL_RABBIT:
        record['contact_damage'] = spec['dash_damage'] if record['strike_active'] else m['base_contact_damage']
    elif m['species'] in LEAP_ATTACKERS:
        multiplier = spec['leap_damage_multiplier'] if record['strike_active'] else 1
        record['contact_damage'] = m['base_contact_damage'] * multiplier
    elif record['provenance'].get('contact_ignores_defense'):
        record['contact_damage'] = m['base_contact_damage'] + getattr(getattr(game, 'equipment', None), 'defense', 0)
    if intent.event == 'death' and not m.get('fell') and m['species']!='intro_zombie':
        _spawn_debris(game, m, pos, spec)
    elif intent.event == 'despawn' and m['species'] not in ('intro_zombie', CULT_BOSS):
        root.hide()
        record['hostile'] = False
    elif intent.event == 'revive':
        m['fell'] = False
        root.show()
        root.clearColorScale()
        if record.get('health_label') is not None:
            record['health_label'].node().setText(f"HP {record['health']:g}")
        if fly:
            m['air_z'], m['air_vz'] = record['home_position'].z, 0.
            m['ref_floor'] = m['home_floor']
    if intent.event == 'alert' and spec.alert_s > 0 and hasattr(game, '_world_text'):
        if m.get('bubble') is not None:
            m['bubble'].removeNode()
        m['bubble'] = game._world_text(root, '!!', SIZE[m['species']][2] + .75, (1, 1, 1, 1))
        m['bubble_t'] = spec.alert_s
    if m.get('bubble') is not None:
        m['bubble_t'] -= dt
        if m['bubble_t'] <= 0 or not alive:
            m['bubble'].removeNode()
            m['bubble'] = None
    _update_debris(m, dt)
    if not alive:
        clear_marker(m)
        if m['species'] == MINE_BOSS:
            clear_mine_hands(m)
        visual.play('Death', loop=False)
        visual.update(dt)
        if fly and not m.get('fell'):          # dead flyers drop to the floor below them
            below = world.floor_below(game, pos.x, pos.y, m['air_z'])
            m['air_vz'] -= FLY_GRAVITY*dt
            m['air_z'] = max(below, m['air_z'] + m['air_vz']*dt)
            root.setZ(game.render, m['air_z'])
        return

    new = Vec3(pos)
    new.x += intent.move[0]*dt
    new.y += intent.move[1]*dt
    if (spec.locomotion in ('run', 'walk') and record.get('grounded')
            and (new.x != pos.x or new.y != pos.y)
            and world.floor_below(game, new.x, new.y, pos.z) < floor - LEDGE_DROP):
        new.x, new.y = pos.x, pos.y                     # do not walk off a ledge into a pit
    if intent.vz is not None and record.get('grounded'):
        v = Vec3(record.get('velocity', Vec3(0)))
        v.z = intent.vz
        record['velocity'] = v
        record['grounded'] = False
    if fly:
        target = intent.target_z
        if target is not None:
            target = max(floor + .3, target)            # never chase below the reference floor (pits)
        if m['air_vz'] != 0.:
            m['air_z'] += m['air_vz']*dt
            m['air_vz'] -= FLY_GRAVITY*dt
            if m['air_vz'] < 0 and target is not None and m['air_z'] <= target:
                m['air_vz'] = 0.
        elif target is not None:
            step = max(.5, intent.vertical_speed)*dt
            m['air_z'] += max(-step, min(step, target - m['air_z']))
        m['air_z'] = max(floor + .15, m['air_z'])
        new.z = m['air_z']
        record['floor_z'] = floor
    constrain = getattr(world, 'constrain', None)
    if constrain is not None:
        new = constrain(game, record, pos, new) or new
    root.setPos(game.render, new)
    visual.face(intent.face)
    if intent.area_attack is not None or m.get('area_marker') is not None:
        update_area_attack(game, world, m, intent, player, dt)
    if m['species'] == MINE_BOSS:
        if intent.event == 'mine_hand_warning':
            warn_mine_hands(game, world, record, player, fall_limit(game, world, record))
        advance_mine_hands(game, m, player, dt)
    if intent.projectile_angles:
        from .projectiles import fire
        target = (player[0], player[1], player[2] + .6)
        prof = m['ranged'].get('variants', {}).get(intent.projectile_profile, m['ranged'])
        for angle in intent.projectile_angles:
            fire(game, record, target, prof, angle=angle)
    if m['species'] == SEOKCHEONHONG:
        if intent.gust_speed > 0 and intent.face is not None and hasattr(game, 'velocity_x'):
            dx, dy = intent.face
            outward_velocity = game.velocity_x*dx + game.velocity_y*dy
            to_add = max(0., intent.gust_speed - outward_velocity)
            game.velocity_x += dx*to_add
            game.velocity_y += dy*to_add
    elif (m['ranged'] and intent.event == 'attack_start'
          and m['species'] not in (CULT_BOSS, LAKE_MERMAID_QUEEN, LAKE_MORAY)):
        from .projectiles import fire
        target = (player[0], player[1], player[2] + .6) if m['species'] == LAKE_MERMAID else player
        fire(game, record, target, m['ranged'])
    restart = intent.vz is not None or intent.event in ('hit', 'attack_start')
    visual.play(intent.anim, loop=intent.loop, restart=restart)
    visual.update(dt)


def _spawn_debris(game, m, pos, spec):
    """Observed death: dark chunks burst outward for ~0.3 s (creator_part1 7:01.87-7:02.13)."""
    rng = random.Random(int(pos.x*997+pos.y*131))
    height = SIZE[m['species']][2]
    for i in range(9):
        chunk = _ellipsoid('death-chunk', (.06+rng.random()*.06,)*3, (.04, .04, .05, 1), seg=8, ring=6)
        chunk.reparentTo(game.render)
        chunk.setPos(pos.x, pos.y, pos.z+height*.5)
        a = rng.random()*math.tau
        m['debris'].append((chunk, Vec3(math.cos(a)*2.4, math.sin(a)*2.4, 1.5+rng.random()*2.5)))
    m['debris_t'] = spec['death_burst']


def _update_debris(m, dt):
    if not m['debris']:
        return
    m['debris_t'] -= dt
    if m['debris_t'] <= 0:
        for chunk, _ in m['debris']:
            chunk.removeNode()
        m['debris'] = []
        return
    kept = []
    for chunk, v in m['debris']:
        v.z -= 9.8*dt
        chunk.setPos(chunk.getPos() + v*dt)
        chunk.setScale(max(.05, chunk.getScale().x*(1-2.5*dt)))
        kept.append((chunk, v))
    m['debris'] = kept


def remove_all_monsters(game):
    """Detach every monster (e.g. on map change). Clears index-based hit sets that point into dummies."""
    from .gold_drops import clear_gold_coins

    clear_gold_coins(game)
    monsters = getattr(game, 'monsters', [])
    for projectile in getattr(game,'monster_projectiles',[]):
        if not projectile['root'].isEmpty():projectile['root'].removeNode()
    game.monster_projectiles=[]
    ids = {id(r) for r in monsters}
    game.dummies[:] = [d for d in game.dummies if id(d) not in ids]
    for record in monsters:
        clear_marker(record['monster'])
        clear_mine_hands(record['monster'])
        for chunk, _ in record['monster']['debris']:
            chunk.removeNode()
        record['monster']['debris'] = []
        if record['monster'].get('bubble') is not None:
            record['monster']['bubble'].removeNode()
        record['monster']['visual'].destroy()          # Actor.cleanup(): anim bindings released immediately
        record['root'].removeNode()
    monsters.clear()
    if hasattr(game, 'hit_targets'):
        game.hit_targets.clear()
    clone = getattr(game, 'doppelganger', None)         # the clone keeps its own index-based hit set
    if clone is not None and hasattr(clone, 'hit_targets'):
        clone.hit_targets.clear()
