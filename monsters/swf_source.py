"""Original SWF (AS2) monster numbers: per-instance HP / contact-damage expressions and reproducible rolls.

Source: monsters/observations/swf_monsters.json 'instances' (exact join of FFDec PlaceObject (root frame, depth,
character) with root's static_inventory). The AS2 code is ``hp = base + random(n)``; Flash random(n) is an
integer in [0, n-1], so a roll here is ``base + R.randrange(n)`` with R seeded from
sha256("<seed>|<species>|<label>|<instance>") -> the same arguments always give the same numbers.

Labels are ROOT timeline frame labels (fy1..fy4, gs1..gs4, sn1..sn4, gi1..) - the original map unit.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

SOURCE_PATH = Path(__file__).resolve().parent / 'observations' / 'swf_monsters.json'
# Used when no source label is given: the species' first region in the original (lowest root frame).
DEFAULT_LABEL = {'flower_hopper': 'fy1', 'flower_man': 'fy2', 'quadruped_wolf': 'fy3', 'big_flower': 'fy4',
                 'mushroom_hopper': 'gs2', 'mountain_snake': 'sn1', 'club_goblin': 'sn1', 'cave_bat': 'sn3'}
DEFAULT_LABEL.update(intro_zombie='d3', canyon_harpy='gi1', great_harpy='gi3', spore_flower='gs4')
DEFAULT_LABEL.update(vorpal_rabbit='gs1', seokcheonhong='gi4')
DEFAULT_LABEL.update(cult_warden='감금실', cult_boss='희윤이네', lake_jump_dog='wt1', lake_fishman='wt2',
                     lake_mermaid='wt3', lake_ammonite='wt4', lake_mermaid_queen='wt4')
DEFAULT_LABEL.update(cult_guard='교회지하', cult_wraith='감금실', mine_scout='mi2',
                     mine_roller='mi2', mine_wraith='mi3', mine_boss='mi5', lake_moray='wt5')
DEFAULT_LABEL.update(fort_hexer='br2', fort_soldier='br2', fort_raider='br2', fort_boss='br2', citadel_trap='su1',
                     citadel_sentinel='su1', citadel_heavy='su2', citadel_gate_boss='su3',
                     citadel_champion='su5', citadel_vanguard_boss='su7')
_EXPR = re.compile(r'^\s*(?:(?P<a>\d+(?:\.\d+)?)\s*\+\s*random\((?P<n>\d+)\)|random\((?P<n2>\d+)\)\s*\+\s*(?P<a2>\d+(?:\.\d+)?)'
                   r'|(?P<c>\d+(?:\.\d+)?))\s*$')


class SourceError(ValueError):
    pass


def parse_expr(expr):
    """'15 + random(5)' -> (15.0, 5); '30' -> (30.0, 1); None -> None. Anything else is rejected."""
    if expr is None:
        return None
    m = _EXPR.match(expr)
    if not m:
        raise SourceError(f'unsupported AS2 expression {expr!r}')
    if m.group('c') is not None:
        return float(m.group('c')), 1
    base, n = (m.group('a'), m.group('n')) if m.group('a') is not None else (m.group('a2'), m.group('n2'))
    return float(base), int(n)


def expr_range(expr):
    parsed = parse_expr(expr)
    return None if parsed is None else (parsed[0], parsed[0] + parsed[1] - 1)


_CACHE = None


def load(path=SOURCE_PATH):
    global _CACHE
    if _CACHE is None or path != SOURCE_PATH:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if 'instances' not in data:
            raise SourceError('swf_monsters.json has no exact instance table')
        if path != SOURCE_PATH:
            return data
        _CACHE = data
    return _CACHE


def available(species):
    try:
        return any(r['species'] == species for r in load()['instances'])
    except (OSError, SourceError, ValueError):
        return False


def lookup(species, label=None, instance=None):
    """Return the instance row. Explicit label/instance that do not exist in the original raise SourceError
    (never silently substitute). Without an instance the label's first instance (lowest depth) is used."""
    rows = [r for r in load()['instances'] if r['species'] == species]
    if not rows:
        raise SourceError(f'{species}: no original SWF placement (not a mapped species)')
    resolution = 'explicit'
    if label is None:
        if instance is not None:
            raise SourceError('source_instance needs source_label (instance names repeat across labels)')
        label, resolution = DEFAULT_LABEL[species], 'species_default_label'
    in_label = [r for r in rows if r['label'] == label]
    if not in_label:
        raise SourceError(f'{species}: label {label!r} not in the original (has {sorted({r["label"] for r in rows})})')
    if instance is None:
        row = min(in_label, key=lambda r: r['depth'])
        resolution = resolution if resolution != 'explicit' else 'label_first_instance'
    else:
        row = next((r for r in in_label if r['instance'] == instance), None)
        if row is None:
            raise SourceError(f'{species}: instance {instance!r} not in {label} ({sorted(r["instance"] for r in in_label)})')
    return dict(row, resolution=resolution)


def instances_in(label, species=None):
    return [r for r in load()['instances'] if r['label'] == label and (species is None or r['species'] == species)]


def _rng(seed, species, label, instance):
    key = f'{seed}|{species}|{label}|{instance}'.encode('utf-8')
    return random.Random(int(hashlib.sha256(key).hexdigest()[:16], 16))


def roll(species, label=None, instance=None, seed=0):
    """HP and contact damage exactly as the instance's AS2 load script draws them (reproducible)."""
    row = lookup(species, label, instance)
    rng = _rng(seed, species, row['label'], row['instance'])
    hp_base, hp_n = parse_expr(row['hp_code'])
    hp = hp_base + rng.randrange(hp_n)
    contact = None
    if row['contact_damage_code'] is not None:
        c_base, c_n = parse_expr(row['contact_damage_code'])
        contact = c_base + rng.randrange(c_n)
    data = load()
    result = {
        'hp': hp, 'contact_damage': contact,
        'provenance': {
            'source': 'swf_code', 'sha256': data['source']['sha256'], 'species': species,
            'source_label': row['label'], 'source_instance': row['instance'], 'resolution': row['resolution'],
            'character_id': row['character_id'], 'root_frame': row['frame'], 'depth': row['depth'],
            'hp_code': row['hp_code'], 'hp_range': list(expr_range(row['hp_code'])), 'hp_rolled': hp,
            'contact_damage_code': row['contact_damage_code'],
            'contact_damage_range': list(expr_range(row['contact_damage_code'])) if row['contact_damage_code'] else None,
            'contact_damage_rolled': contact, 'seed': seed, 'script': row['script']}}
    for code_key, rolled_key in (('contact_cooldown_code', 'contact_cooldown_frames'),
                                 ('move_speed_tenths_code', 'move_speed_tenths'),
                                 ('attack_period_code', 'attack_period_frames'),
                                 ('strike_damage_code', 'strike_damage_rolled')):
        code = row.get(code_key)
        if code is not None:
            base, count = parse_expr(code)
            result['provenance'][code_key] = code
            result['provenance'][rolled_key] = int(base) + rng.randrange(count)
    if row.get('contact_ignores_defense'):
        result['provenance']['contact_ignores_defense'] = True
    return result
