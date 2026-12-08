"""Species definitions from monsters/balance.json.

Each value keeps its evidence status (confirmed / observed / observed_min /
creator / wiki / unconfirmed). Runtime code only reads ``runtime`` values; the
status stays queryable so unconfirmed numbers are never mistaken for original
measurements.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

BALANCE_PATH = Path(__file__).resolve().parent / 'balance.json'
STATUSES = frozenset({'authored', 'confirmed', 'swf_code', 'observed', 'provisional', 'observed_min', 'creator', 'wiki',
                      'unconfirmed', 'invalidated'})
AUREOLE_KEEPER = 'aureole_keeper'
VORPAL_RABBIT = 'vorpal_rabbit'
SEOKCHEONHONG = 'seokcheonhong'
CULT_WARDEN = 'cult_warden'
CULT_BOSS = 'cult_boss'
LAKE_FISHMAN = 'lake_fishman'
LAKE_MERMAID = 'lake_mermaid'
LAKE_AMMONITE = 'lake_ammonite'
LAKE_MERMAID_QUEEN = 'lake_mermaid_queen'
LAKE_JUMP_DOG = 'lake_jump_dog'
LAKE_MORAY = 'lake_moray'
CULT_GUARD = 'cult_guard'
CULT_WRAITH = 'cult_wraith'
MINE_SCOUT = 'mine_scout'
MINE_ROLLER = 'mine_roller'
MINE_WRAITH = 'mine_wraith'
MINE_BOSS = 'mine_boss'
FORT_HEXER = 'fort_hexer'
FORT_SOLDIER = 'fort_soldier'
FORT_RAIDER = 'fort_raider'
FORT_BOSS = 'fort_boss'
CITADEL_TRAP = 'citadel_trap'
CITADEL_SENTINEL = 'citadel_sentinel'
CITADEL_HEAVY = 'citadel_heavy'
CITADEL_GATE = 'citadel_gate_boss'
CITADEL_CHAMPION = 'citadel_champion'
CITADEL_VANGUARD = 'citadel_vanguard_boss'
LATE_FORTRESS_SPECIES = (FORT_HEXER, FORT_SOLDIER, FORT_RAIDER, FORT_BOSS, CITADEL_TRAP,
                        CITADEL_SENTINEL, CITADEL_HEAVY, CITADEL_GATE, CITADEL_CHAMPION, CITADEL_VANGUARD)
LEAP_ATTACKERS = frozenset({LAKE_AMMONITE, LAKE_JUMP_DOG, MINE_ROLLER})
# Implemented first-region set. quadruped_wolf keeps its exported model id (original name: 개).
SPECIES = ('flower_hopper', 'flower_man', 'quadruped_wolf', 'cave_bat', 'big_flower',
           # second forest / mountain (2026-11-26)
           'mushroom_hopper', 'mountain_snake', 'club_goblin', 'intro_zombie',
           'canyon_harpy','great_harpy','spore_flower', AUREOLE_KEEPER, VORPAL_RABBIT, SEOKCHEONHONG,
           CULT_WARDEN, CULT_BOSS, LAKE_FISHMAN, LAKE_MERMAID, LAKE_AMMONITE, LAKE_MERMAID_QUEEN, LAKE_JUMP_DOG,
           CULT_GUARD, CULT_WRAITH, MINE_SCOUT, MINE_ROLLER, MINE_WRAITH, MINE_BOSS, LAKE_MORAY,
           *LATE_FORTRESS_SPECIES)
LOCOMOTION = {'flower_hopper': 'hop', 'flower_man': 'walk', 'quadruped_wolf': 'run', 'cave_bat': 'fly',
              'big_flower': 'walk', 'mushroom_hopper': 'hop', 'mountain_snake': 'run', 'club_goblin': 'walk'}
LOCOMOTION['intro_zombie']='walk'
LOCOMOTION.update(canyon_harpy='fly',great_harpy='fly',spore_flower='turret')
LOCOMOTION[AUREOLE_KEEPER] = 'turret'
LOCOMOTION.update({VORPAL_RABBIT: 'run', SEOKCHEONHONG: 'fly'})
LOCOMOTION.update({CULT_WARDEN: 'walk', CULT_BOSS: 'walk', LAKE_FISHMAN: 'walk',
                   LAKE_MERMAID: 'fly', LAKE_AMMONITE: 'run', LAKE_MERMAID_QUEEN: 'fly', LAKE_JUMP_DOG: 'run'})
LOCOMOTION.update({CULT_GUARD: 'walk', CULT_WRAITH: 'fly', MINE_SCOUT: 'walk',
                   MINE_ROLLER: 'run', MINE_WRAITH: 'fly', MINE_BOSS: 'turret'})
LOCOMOTION[LAKE_MORAY] = 'turret'
LOCOMOTION.update({species: 'walk' for species in LATE_FORTRESS_SPECIES})
LOCOMOTION[CITADEL_TRAP] = 'turret'
LOCOMOTION[FORT_HEXER] = 'fly'


class BalanceError(ValueError):
    pass


@dataclass(frozen=True)
class Value:
    runtime: float
    status: str
    path: str

    @property
    def is_original(self):
        return self.status in ('confirmed', 'swf_code', 'observed', 'creator')


@dataclass(frozen=True)
class Spec:
    species: str
    display_name: str
    locomotion: str
    values: dict = field(repr=False)
    escort: tuple = ()          # ((species, count), ...) spawned with this monster (observed for big_flower)
    boss: bool = False
    hp_range: tuple | None = None
    alert_s: float = 0.         # >0: show the observed '!!' bubble for this long when it first notices the player
    ranged: dict = field(default_factory=dict, repr=False)
    attack_patterns: dict = field(default_factory=dict, repr=False)

    def __getitem__(self, key):
        return self.values[key].runtime

    def status(self, key):
        return self.values[key].status

    def unconfirmed(self):
        return sorted(k for k, v in self.values.items() if v.status == 'unconfirmed')


def _value(node, path, default_status=None):
    if not isinstance(node, dict) or 'runtime' not in node:
        raise BalanceError(f'{path}: runtime value missing')
    status = node.get('status', default_status)
    if status not in STATUSES:
        raise BalanceError(f'{path}: unknown status {status!r}')
    runtime = node['runtime']
    if isinstance(runtime, bool) or not isinstance(runtime, (int, float)) or runtime != runtime or runtime < 0:
        raise BalanceError(f'{path}: runtime must be a finite non-negative number')
    return Value(float(runtime), status, path)


# runtime key -> path inside a species entry ("attack.windup_s" etc.)
COMMON_KEYS = {
    'max_health': 'hp', 'contact_damage': 'contact_damage', 'hit_stun': 'hit_stun_s', 'body_radius': 'body_radius',
    'detect_range': 'movement.detect_range', 'attack_range': 'attack.range',
    'windup': 'attack.windup_s', 'active': 'attack.active_s', 'recover': 'attack.recover_s',
}
LOCOMOTION_KEYS = {
    'hop': {'hop_interval': 'movement.hop_interval_s', 'hop_speed': 'movement.hop_speed', 'hop_vz': 'movement.hop_vz'},
    'run': {'run_speed': 'movement.run_speed', 'lunge_speed': 'attack.lunge_speed'},
    'walk': {'run_speed': 'movement.run_speed', 'lunge_speed': 'attack.lunge_speed'},
    'fly': {'hover_height': 'movement.hover_height', 'fly_speed': 'movement.fly_speed', 'dive_speed': 'attack.dive_speed'},
    'turret': {'hover_height':'movement.hover_height'},
}
SPECIES_KEYS = {'big_flower': {
    'strike_damage': 'attack.damage', 'strike_damage_gs4': 'attack.gs4_damage',
}, VORPAL_RABBIT: {
    'dash_damage': 'attack.damage', 'dash_interval': 'attack.interval_s',
    'dodge_range': 'movement.dodge_range', 'dodge_vz': 'movement.dodge_vz',
    'dash_vz': 'attack.launch_vz', 'cave_speed': 'movement.sn2_run_speed',
}, SEOKCHEONHONG: {
    'strike_damage': 'attack.damage', 'attack_interval': 'attack.interval_s',
    'gust_speed': 'attack.gust_speed', 'gust_duration': 'attack.gust_duration_s',
}, CULT_WARDEN: {
    'strike_damage': 'attack.damage',
}, CULT_BOSS: {
    'strike_damage': 'attack.damage', 'attack_interval': 'attack.interval_s',
    'projectile_windup': 'attack.projectile_windup_s', 'special_interval': 'attack.special_interval_s',
    'special_windup': 'attack.special_windup_s', 'special_spacing': 'attack.special_spacing_s',
    'special_vz': 'attack.special_vz', 'ambush_duration': 'attack.ambush_duration_s',
}, LAKE_MERMAID_QUEEN: {
    'wave_range': 'attack.wave.range', 'wave_radius': 'attack.wave.radius',
    'wave_damage': 'attack.wave.damage', 'wave_height': 'attack.wave.height',
    'burst_spacing': 'attack.burst_spacing_s',
}, MINE_SCOUT: {
    'strike_damage': 'attack.damage',
}, MINE_BOSS: {
    'strike_damage': 'attack.damage', 'attack_interval': 'attack.interval_s',
    'hand_radius': 'attack.hands.radius', 'hand_height': 'attack.hands.height',
    'hand_warning': 'attack.hands.windup_s', 'hand_active': 'attack.hands.active_s',
    'hand_damage': 'attack.hands.damage', 'worker_damage': 'attack.hands.worker_damage',
}, LAKE_MORAY: {
    'strike_damage': 'attack.damage', 'attack_interval': 'attack.interval_s',
}, AUREOLE_KEEPER: {
    'phase_threshold': 'attack.phase_threshold',
    'aim_radius': 'attack.aim.radius', 'aim_damage': 'attack.aim.damage',
    'aim_clearance': 'attack.aim.clearance',
    'pulse_radius': 'attack.pulse.radius', 'pulse_damage': 'attack.pulse.damage',
    'pulse_clearance': 'attack.pulse.clearance', 'pulse_windup': 'attack.pulse.windup_s',
    'final_windup_factor': 'attack.final_phase.windup_factor',
    'final_recover_factor': 'attack.final_phase.recover_factor',
    'final_bonus_damage': 'attack.final_phase.bonus_damage',
}}
for name in LEAP_ATTACKERS:
    SPECIES_KEYS[name] = {'leap_speed_multiplier': 'attack.leap_speed_multiplier', 'leap_vz': 'attack.leap_vz',
                          'leap_damage_multiplier': 'attack.leap_damage_multiplier'}
for name in (FORT_RAIDER, CITADEL_SENTINEL):
    SPECIES_KEYS[name] = {'strike_damage': 'attack.damage'}


def _lookup(entry, dotted):
    node = entry
    for part in dotted.split('.'):
        if not isinstance(node, dict) or part not in node:
            raise BalanceError(f'missing {dotted}')
        node = node[part]
    return node


def load(path=BALANCE_PATH):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if data.get('schema_version') not in (2, 3):
        raise BalanceError('unsupported balance schema')
    species = data.get('species', {})
    specs = {}
    for name in SPECIES:
        if name not in species:
            raise BalanceError(f'species {name} missing')
        entry = species[name]
        locomotion = LOCOMOTION[name]
        keys = {**COMMON_KEYS, **LOCOMOTION_KEYS[locomotion], **SPECIES_KEYS.get(name, {})}
        values = {key: _value(_lookup(entry, dotted), f'{name}.{dotted}') for key, dotted in keys.items()}
        if values['max_health'].runtime <= 0:
            raise BalanceError(f'{name}: max_health must be positive')
        burst = entry.get('death', {}).get('burst_s', .3)
        values['death_burst'] = Value(float(burst), entry.get('death', {}).get('status', 'observed'), f'{name}.death.burst_s')
        escort = ()
        if 'escort' in entry:
            e = entry['escort']
            if e.get('species') not in SPECIES or e['species'] == name or int(e.get('count', 0)) < 0:
                raise BalanceError(f'{name}: bad escort')
            escort = ((e['species'], int(e['count'])),)
        hp_range = entry['hp'].get('range')
        if hp_range is not None and not (hp_range[0] <= values['max_health'].runtime <= hp_range[1]):
            raise BalanceError(f'{name}: runtime hp outside its observed range')
        alert = entry.get('alert')
        alert_s = _value(alert['bubble_s'], f'{name}.alert.bubble_s').runtime if alert else 0.
        specs[name] = Spec(name, entry.get('display_name', name), locomotion, values, escort,
                           bool(entry.get('boss')), tuple(hp_range) if hp_range else None, alert_s,
                           dict(entry.get('ranged',{})), dict(entry.get('attack_patterns', {})))
    return specs


_CACHE = None


def get(species):
    global _CACHE
    if _CACHE is None:
        _CACHE = load()
    if species not in _CACHE:
        raise KeyError(f'unknown monster species {species!r}; known: {", ".join(SPECIES)}')
    return _CACHE[species]
