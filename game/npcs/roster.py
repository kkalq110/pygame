"""NPC roster (npcs/roster.json): ids, original-source references, body/pose, dialogue with provenance.

Dialogue with status 'swf_code' (legacy) or 'project_text' (D-1: project wording, SWF flow) is shown at runtime;
'unverified' lines stay in the data for review.
Lines flagged original_controls (the original's 'D'/'S' key hints) are hidden by default because this game
uses different keys.
"""
from __future__ import annotations

import json
from pathlib import Path

from .rig import ARCHETYPES

ROSTER_PATH = Path(__file__).resolve().parent / 'roster.json'
LIMBS = ('arm_L', 'arm_R', 'leg_L', 'leg_R')
AMBIENT_RULES = ('none', 'mf_random4', 'fixed_cycle', 'mdh_toggle', 'shop_enter')


class RosterError(ValueError):
    pass


def _check(npc_id, entry):
    body = entry.get('body') or {}
    if body.get('archetype') not in ARCHETYPES:
        raise RosterError(f'{npc_id}: unknown archetype {body.get("archetype")!r}')
    h = body.get('height')
    if not isinstance(h, (int, float)) or not .3 <= h <= 3.:
        raise RosterError(f'{npc_id}: height must be 0.3..3 m')
    for limb in LIMBS:
        v = body.get(limb)
        if v is not None and (len(v) != 4 or not all(isinstance(a, (int, float)) for a in v)):
            raise RosterError(f'{npc_id}: {limb} must be [upper_fwd, upper_side, lower_fwd, lower_side]')
    dlg = entry.get('dialogue') or {}
    if dlg.get('ambient_rule', 'none') not in AMBIENT_RULES:
        raise RosterError(f'{npc_id}: unknown ambient_rule')
    for key in ('ambient', 'enter', 'idle_repeat', 'talk', 'hit'):
        for line in dlg.get(key, []):
            if not isinstance(line.get('text'), str) or not line['text']:
                raise RosterError(f'{npc_id}: empty {key} line')
    if dlg.get('ambient_rule') == 'mdh_toggle' and not dlg.get('mdh_s'):
        raise RosterError(f'{npc_id}: mdh_toggle needs mdh_s')
    for key in ('talk_radius', 'collision_radius'):
        if not isinstance(entry.get(key), (int, float)) or entry[key] <= 0:
            raise RosterError(f'{npc_id}: {key} must be positive')


def load(path=ROSTER_PATH):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if data.get('schema_version') != 1:
        raise RosterError('unsupported roster schema')
    npcs = data.get('npcs') or {}
    for npc_id, entry in npcs.items():
        _check(npc_id, entry)
    return data


_CACHE = None


def roster():
    global _CACHE
    if _CACHE is None:
        _CACHE = load()
    return _CACHE['npcs']


def get(npc_id):
    npcs = roster()
    if npc_id not in npcs:
        raise KeyError(f'unknown npc {npc_id!r}; known: {", ".join(npcs)}')
    return npcs[npc_id]


def ids():
    return tuple(roster())


def runtime_lines(entry, key, *, show_original_controls=False):
    dlg = entry.get('dialogue') or {}
    if dlg.get('status') not in ('swf_code', 'project_text'):
        return []
    return [line for line in dlg.get(key, [])
            if show_original_controls or not line.get('original_controls')]
