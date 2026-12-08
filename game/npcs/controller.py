"""NPC runtime API. Combat targets are registered by NPC ID.

root wiring:
  initialize_npcs(game)                 once after the HUD exists (creates game.gold = 0 when missing,
                                         quest state, dialogue window, keys Esc / 1..9)
  populate_npcs(game, placements)       placements = [{'id': 'landlord', 'pos': (x, y, z), 'heading': deg,
                                                        'key': optional unique name}]
  update_npcs(game, dt)                 every frame while step_game runs
  try_interact_npc(game) -> bool        from the E handler, before doors / chests (True = E consumed)
  clear_npcs(game)                      on region change (quest state is kept)
  on_enemy_defeated(game, target)       from deal_damage's 0-HP callback
  on_region_enter(game, canonical_id)   after a region load
  on_item_acquired(game, item_id)
  ui_visible(game) -> bool              compatibility check for the retired modal UI (talking never pauses)
  dialogue_open(game) -> bool           a speech card is open (E should advance it before other interactions)
  npc_blockers(game) -> [(x, y, radius)] optional solid cylinders for player collision
Model contract: -Y forward, +Z up, origin at the feet; heading 0 faces -Y (Panda setH convention).
"""
from __future__ import annotations

import math
import random
import zlib

from . import roster as roster_mod
from .dialogue_ui import DialogueUI, load_font
from .quests import QuestState
from .visuals import NPCVisual

TURN_SPEED = 240.          # deg/s, visual turns toward the player while close
TALK_FACE_RANGE = 2.0      # x talk_radius
LANDLORD_DEAD = 'LANDLORD_DEAD'
# SWF home frame 110 and mainland frame 130. The tutorial fight uses the separate intro_zombie monster.
COMBAT_HP = {'landlord': 10, 'hunched_zombie': 5}
# [SWF frame_130/PlaceObject2_2334_12] the hunched zombie drops a 35-gold corpse coin; after the 300-gold
# treasure trade (좀비보물) it drops 35+300 and stays dead for good (좀비뒤짐, qst/bubble hidden).
ZOMBIE_GONE = '좀비뒤짐'
ZOMBIE_GOLD, ZOMBIE_TRADE_BONUS = 35, 300
NPC_HIT_HP = {'mine_worker': 100}   # F-2 SQ6: frame_485/PlaceObject2_2948_33 load hp = 100


class AmbientChatter:
    """Original bubble timing (roster.json timing_rules), deterministic with a seed. Pure logic."""

    def __init__(self, entry, seed=0):
        self.dlg = entry.get('dialogue') or {}
        self.rule = self.dlg.get('ambient_rule', 'none')
        self.ambient = roster_mod.runtime_lines(entry, 'ambient')
        self.enter = roster_mod.runtime_lines(entry, 'enter')
        self.repeat = roster_mod.runtime_lines(entry, 'idle_repeat')
        self.rng = random.Random(seed)
        self.hide_s = float(self.dlg.get('hide_s', 3.))
        self.text = None
        if self.rule == 'mdh_toggle':
            self.period = float(self.dlg['mdh_s'])
            self.timer = self.rng.random()*self.period          # md = random(mdh)
        else:
            self.timer = self.hide_s
        if self.rule in ('shop_enter', 'fixed_cycle') and self.enter:
            self.text = self.enter[0]['text']                   # mf = 1 on load
            self.timer = 3.0 if self.rule == 'shop_enter' else (180 + 10)/60

    def update(self, dt):
        """Advance; returns the line to show now (or None)."""
        if self.rule == 'none':
            return None
        self.timer -= dt
        while self.timer <= 0:
            self._next()
        return self.text

    def _next(self):
        if self.rule == 'mdh_toggle':
            if self.text is not None:
                self.text = None
            else:
                k = self.rng.randrange(3) + 1                   # mf = random(3) + 1
                self.text = self.ambient[k-1]['text'] if k <= len(self.ambient) else None
            self.timer += self.period
            return
        if self.text is not None:                               # bubble ends -> silence
            self.text = None
            self.timer += self.hide_s
            return
        if self.rule == 'mf_random4':
            slots = int(self.dlg.get('silence_slots', 1))
            k = self.rng.randrange(len(self.ambient) + slots)   # random(4): 0 = silence
            if k < slots:
                self.timer += self.hide_s
            else:
                line = self.ambient[k-slots]
                self.text = line['text']
                self.timer += float(line.get('show_s', 3.))
        elif self.rule == 'fixed_cycle' and self.ambient:
            self.text = self.ambient[0]['text']
            self.timer += float(self.ambient[0].get('show_s', 3.))
        elif self.rule == 'shop_enter' and self.repeat:
            self.text = self.repeat[0]['text']
            self.timer += 3.
        else:
            self.timer += self.hide_s


# ---------------------------------------------------------------- setup
class _RetiredQuestLog:
    """Compatibility for existing core callers until their UI bindings are removed."""

    visible = False

    def toggle(self):
        pass

    def hide(self):
        pass


def initialize_npcs(game):
    if getattr(game, 'npc_system', None) is not None:
        return game.npc_system
    if not hasattr(game, 'gold') or game.gold is None:
        game.gold = 0
    game.npcs = getattr(game, 'npcs', [])
    font = load_font(game)
    system = dict(quests=QuestState(), font=font)
    system['dialogue'] = DialogueUI(game, font)
    system['questlog'] = _RetiredQuestLog()
    game.npc_system = system
    _bind_keys(game, system)
    task_mgr = getattr(game, 'taskMgr', None)
    if task_mgr is not None:
        # After the game update has moved the camera and before rendering (igLoop sort 50): no one-frame lag.
        def follow(task):
            # The core registers its keys after NPC initialization.
            events = getattr(game, 'gameplay_events', None)
            if events is not None and 'j' in events:
                game.ignore('j')
                events.discard('j')
            system['dialogue'].follow()
            notice = system.get('progress_notice')
            if notice is not None and not notice.isHidden() and _real_time() >= system['progress_until']:
                notice.hide()
            return task.cont
        task_mgr.add(follow, 'npc-dialogue-follow', sort=49)
    return system


def _frame():
    try:
        from panda3d.core import ClockObject
        return ClockObject.getGlobalClock().getFrameCount()
    except Exception:
        return 0


def _mark_consumed(game, key):
    """Remember that the NPC UI used `key` in this frame (root checks key_consumed / npc_ui_esc_handled)."""
    stamps = getattr(game, 'npc_ui_consumed', None)
    if stamps is None:
        stamps = game.npc_ui_consumed = {}
    stamps[key] = _frame()
    if key == 'escape':
        game.npc_ui_esc_handled = stamps[key]


def key_consumed(game, key):
    """True when the NPC UI owns `key` right now: a window is open (root must not act on it), or the UI
    already handled this key in the current frame (handler order between DirectObjects is not fixed)."""
    if ui_visible(game) or (dialogue_open(game) and (key.isdigit() or key == 'escape')):
        return True
    return getattr(game, 'npc_ui_consumed', {}).get(key) == _frame()


def escape_consumed(game):
    """root's Esc handler: `if npcs.escape_consumed(game): return` before quitting / opening the menu.
    Closes an open NPC window itself when root's handler runs first."""
    if ui_visible(game) or dialogue_open(game):
        handle_escape(game)
        return True
    return key_consumed(game, 'escape')


def handle_escape(game):
    s = getattr(game, 'npc_system', None)
    if not s:
        return False
    if s['dialogue'].visible:
        s['dialogue'].close()
    elif s['questlog'].visible:
        s['questlog'].hide()
    else:
        return False
    _mark_consumed(game, 'escape')
    return True


def _bind_keys(game, system):
    try:
        from direct.showbase.DirectObject import DirectObject
    except Exception:
        return
    keys = DirectObject()

    def digit(i):
        if system['dialogue'].visible:
            system['dialogue'].choose(i-1)
            _mark_consumed(game, str(i))

    keys.accept('escape', handle_escape, [game])
    for i in range(1, 10):
        keys.accept(str(i), digit, [i])
    system['keys'] = keys


def _system(game):
    return getattr(game, 'npc_system', None) or initialize_npcs(game)


def ui_visible(game):
    """Legacy modal query. The retired quest log never becomes visible."""
    s = getattr(game, 'npc_system', None)
    return bool(s and s['questlog'].visible)


def dialogue_open(game):
    s = getattr(game, 'npc_system', None)
    return bool(s and s['dialogue'].visible)


LEAVE_FACTOR = 2.5          # walking this many talk radii away closes the card (no lock-in)


# ---------------------------------------------------------------- placement / update
def populate_npcs(game, placements):
    quests = _system(game)['quests']
    if LANDLORD_DEAD not in quests.flags and quests.flags.get('은인사망'):
        quests.set_flag(LANDLORD_DEAD, 1)
    made = []
    for i, p in enumerate(placements):
        npc_id = p['id']
        if npc_id == 'landlord' and quests.flags.get(LANDLORD_DEAD):
            continue
        if npc_id == 'hunched_zombie' and quests.flags.get(ZOMBIE_GONE):
            continue
        entry = roster_mod.get(npc_id)
        if not quests.conditions_met(entry.get('visible_when')):   # F-1 M2: original load-time hide checks
            continue
        x, y, z = (float(v) for v in p['pos'])
        root = game.render.attachNewNode(f'npc-{p.get("key", npc_id)}')
        root.setPos(x, y, z)
        visual = NPCVisual(game, npc_id, entry, root)
        heading = float(p.get('heading', 0.))
        visual.node.setH(heading)
        visual.play('Idle')
        record = dict(id=npc_id, key=p.get('key', f'{npc_id}#{i}'), entry=entry, root=root, visual=visual,
                      home_heading=heading, heading=heading, bubble=None, bubble_text=None, override=None,
                      override_t=0., chatter=AmbientChatter(entry, seed=zlib.crc32(f'{npc_id}|{i}'.encode())),
                      talk_index=0)
        if npc_id in NPC_HIT_HP:                       # F-2: monster-hit NPC, not a player target (no dummies)
            record.update(health=float(NPC_HIT_HP[npc_id]), max_health=float(NPC_HIT_HP[npc_id]))
        hp = COMBAT_HP.get(npc_id)
        if hp is not None:
            diameter = 2 * entry['collision_radius']
            record.update(npc_combat=True, health=hp, max_health=hp, hostile=False,
                          contact_damage=0,
                          cooldown=0., bounds_size=(diameter, diameter, entry['body']['height']))
            if not hasattr(game, 'dummies'):
                game.dummies = []
            game.dummies.append(record)
        game.npcs.append(record)
        made.append(record)
    _refresh_quest_markers(game)
    return made


def _player_xy(game):
    return float(getattr(game, 'player_x', 0.)), float(getattr(game, 'player_y', 0.)), float(getattr(game, 'player_z', 0.))


def _set_bubble(game, record, text):
    if text == record['bubble_text']:
        return
    if record['bubble'] is not None:
        record['bubble'].removeNode()
        record['bubble'] = None
    record['bubble_text'] = text
    if text and hasattr(game, 'render'):
        record['bubble'] = _bubble_node(game, record, text)


BUBBLE_WRAP = 9.            # em per line: original bubbles break after a few words
BUBBLE_MAX_SCALE = .16      # world metres per em when far away
BUBBLE_ANGULAR = .022       # metres per em per metre of camera distance (bounds the on-screen size)


def _bubble_node(game, record, text):
    """Grey speech card with white text, sized by camera distance."""
    from panda3d.core import TextNode, BitMask32, Filename
    label = TextNode('npc-bubble')
    if not hasattr(game, 'world_label_font'):
        loader = getattr(game, 'loader', None)          # headless tests have no loader: default font
        game.world_label_font = (loader.loadFont(Filename.fromOsSpecific('C:/Windows/Fonts/malgun.ttf').getFullpath())
                                 if loader is not None else None)
    if game.world_label_font is not None:label.setFont(game.world_label_font)
    label.setText(text);label.setAlign(TextNode.ACenter)
    label.setWordwrap(BUBBLE_WRAP);label.setTextColor(.97, .97, .97, 1)
    label.setCardColor(.24, .24, .24, .94);label.setCardAsMargin(.35, .35, .22, .22);label.setCardDecal(True)
    node = record['root'].attachNewNode(label)
    node.setPos(0, 0, record['visual'].talk_height + .15)
    node.setBillboardPointEye();node.setLightOff();node.setShaderOff();node.setDepthOffset(1)
    node.hide(BitMask32.bit(2))
    _fit_bubble(game, node)
    return node


def _fit_bubble(game, node):
    try:
        distance = (node.getPos(game.render) - game.camera.getPos(game.render)).length()
    except Exception:
        distance = 6.
    node.setScale(max(.035, min(BUBBLE_MAX_SCALE, BUBBLE_ANGULAR * distance)))


def _turn_toward(current, target, max_step):
    diff = (target - current + 180.) % 360. - 180.
    return current + max(-max_step, min(max_step, diff))


def _remove_quest_marker(record):
    node = record.pop('quest_marker', None)
    if node is not None:
        node.removeNode()


def _refresh_quest_markers(game):
    from panda3d.core import BitMask32, TextNode

    system = getattr(game, 'npc_system', None)
    if not system:
        return
    quests = system['quests']
    ready = set()
    for quest in quests.data['quests']:
        qid = quest['id']
        state = quests.quests[qid]
        if (state['status'] == 'available' or
                (state['status'] == 'active' and
                 state['count'] >= quests.stage(qid)['counter']['need'])):
            ready.add(quest['giver'])
    ready.update(r['id'] for r in getattr(game, 'npcs', ()) if quests.story_ready(r['id']))   # F-1 M2
    for record in getattr(game, 'npcs', ()):
        if record.get('dead') or record['id'] not in ready:
            _remove_quest_marker(record)
        elif record.get('quest_marker') is None:
            label = TextNode('quest-turn-in')
            label.setText('!')
            label.setAlign(TextNode.ACenter)
            label.setTextColor(1., .84, .27, 1.)
            label.setCardColor(.13, .13, .13, .95)
            label.setCardAsMargin(.46, .46, .16, .16)
            label.setCardDecal(True)
            node = record['root'].attachNewNode(label)
            node.setZ(record['visual'].talk_height + .62)
            node.setScale(.29)
            node.setBillboardPointEye()
            node.setLightOff()
            node.setShaderOff()
            node.hide(BitMask32.bit(2))
            record['quest_marker'] = node


def update_npcs(game, dt):
    s = getattr(game, 'npc_system', None)
    px, py, _ = _player_xy(game)
    talking_to = s.get('talking_to') if s else None
    for r in getattr(game, 'npcs', ()):
        if r.get('dead'):
            continue
        pos = r['root'].getPos(game.render)
        dx, dy = px - pos.x, py - pos.y
        near = math.hypot(dx, dy) <= r['entry']['talk_radius'] * TALK_FACE_RANGE
        target = r['home_heading']
        if r['entry'].get('turn_to_player') and (near or talking_to is r):
            target = 180.0 - math.degrees(math.atan2(dx, dy))       # same convention as monster visuals
        r['heading'] = _turn_toward(r['heading'], target, TURN_SPEED*dt)
        r['visual'].node.setH(r['heading'])
        text = r['chatter'].update(dt)
        if r['override'] is not None:
            r['override_t'] -= dt
            if r['override_t'] <= 0:
                r['override'] = None
            else:
                text = r['override']
        _set_bubble(game, r, text)
        if r['bubble'] is not None:
            _fit_bubble(game, r['bubble'])
        r['visual'].play('Talk' if (text or talking_to is r) else 'Idle')
        r['visual'].update(dt)
    if s and talking_to is not None and s['dialogue'].visible and talking_to in getattr(game, 'npcs', ()):
        pos = talking_to['root'].getPos(game.render)
        if math.hypot(px - pos.x, py - pos.y) > talking_to['entry']['talk_radius'] * LEAVE_FACTOR:
            s['dialogue'].close()
    if s:
        s['dialogue'].follow()


def npc_blockers(game):
    out = []
    for r in getattr(game, 'npcs', ()):
        if r.get('dead'):
            continue
        p = r['root'].getPos(game.render)
        out.append((p.x, p.y, float(r['entry']['collision_radius'])))
    return out


# ---------------------------------------------------------------- interaction
def nearest_npc(game):
    px, py, pz = _player_xy(game)
    best = None
    for r in getattr(game, 'npcs', ()):
        if r.get('dead') or r.get('down'):   # F-2: a fallen mine_worker cannot be talked to
            continue
        p = r['root'].getPos(game.render)
        d = math.hypot(px - p.x, py - p.y)
        if d <= r['entry']['talk_radius'] and abs(pz - p.z) < 2.2 and (best is None or d < best[0]):
            best = (d, r)
    return best[1] if best else None


def _say(game, record, text, seconds=3.):
    record['override'], record['override_t'] = text, seconds


def _quest_talk(quests, npc_id, game):
    # Load/restore can replace QuestState; apply the live rule to each instance.
    prompt = quests.data.get('accept_prompt', {})
    if prompt.get('enabled', True):
        quests.data = {**quests.data, 'accept_prompt': {**prompt, 'enabled': False}}
    states = [quests.quests[q['id']] for q in quests.by_giver(npc_id)]
    was_active = [state['status'] == 'active' for state in states]
    conversation = quests.talk(npc_id, game)
    accepted = any(state['status'] == 'active' and not active
                   for state, active in zip(states, was_active))
    return conversation, accepted


# [SWF frame_275/PlaceObject2_1633_135] inn counter: 10 gold makes the inn's upper room the respawn home
# (_global.집 = "여관2층"); a guest who already stays there is not charged again. Root contract (B-1):
# StoryFlow.set_respawn_home(region_id, room_id) -> bool, True only when the room has a respawn point.
INN_PRICE = 10
INN_HOME = ('city', 'inn_upstairs')


def inn_check_in(game, record):
    lines = (record['entry'].get('dialogue') or {}).get('events', {})
    flow = getattr(game, 'story_flow', None)
    home = getattr(flow, 'respawn_home', None) or {}
    if (home.get('region'), home.get('room')) == INN_HOME:
        _say(game, record, lines.get('already', ''))
        return True
    if int(getattr(game, 'gold', 0) or 0) < INN_PRICE:
        _say(game, record, lines.get('no_money', ''))
        return True
    setter = getattr(flow, 'set_respawn_home', None)
    if setter is None or not setter(*INN_HOME):
        _say(game, record, lines.get('unavailable', ''))   # inn room not built yet: never charge
        return True
    game.gold = int(game.gold) - INN_PRICE
    _say(game, record, lines.get('checked_in', ''))
    _notify(game, [f'{INN_PRICE} gold'])
    return True


def try_interact_npc(game):
    s = _system(game)
    ui = s['dialogue']
    if ui.visible:
        ui.advance()
        return True
    if s['questlog'].visible:
        return False
    r = nearest_npc(game)
    if r is None:
        return False
    if r['id'] == 'inn_keeper':
        return inn_check_in(game, r)
    entry = r['entry']
    conv, accepted = _quest_talk(s['quests'], r['id'], game)
    if conv is not None:
        _notify(game, conv.notices)
        _refresh_quest_markers(game)
        # Quest offers auto-accept and stay in the overhead speech bubble.
        # The original has no quest-log or accept/decline modal.
        line = conv.bubble or (conv.pages[0] if conv.pages else '')
        if accepted:
            line = line.split("\n(")[0]
        if line:
            _say(game, r, line)
        return True
    talk = roster_mod.runtime_lines(entry, 'talk')
    if talk:
        line = talk[r['talk_index'] % len(talk)]['text']
        r['talk_index'] += 1
    else:
        ambient = roster_mod.runtime_lines(entry, 'ambient') or roster_mod.runtime_lines(entry, 'enter')
        if not ambient:
            return False                                  # e.g. children: no confirmed words -> E falls through
        line = ambient[r['talk_index'] % len(ambient)]['text']
        r['talk_index'] += 1
    s['talking_to'] = r

    def closed(session):
        s['talking_to'] = None
    ui.set_anchor(r['root'],r['visual'].talk_height+.2)
    ui.open(entry['display_name'], [line], on_close=closed)
    return True


# ---------------------------------------------------------------- game events
def _notify(game, notices):
    for n in notices:
        if hasattr(game, 'show_notice'):
            game.show_notice(n)


def _real_time():
    from panda3d.core import ClockObject
    return ClockObject.getGlobalClock().getRealTime()


def _show_progress(game, notices):
    if not notices:
        return
    _refresh_quest_markers(game)
    parent = getattr(game, 'hud', None)
    if parent is None:
        parent = getattr(game, 'aspect2d', None)
    if parent is None or getattr(game, 'taskMgr', None) is None:
        _notify(game, notices)
        return

    from direct.gui.OnscreenText import OnscreenText
    system = game.npc_system
    label = system.get('progress_notice')
    if label is None:
        label = system['progress_notice'] = OnscreenText(
            parent=parent, pos=(0, -.70), text='', font=system.get('font'),
            scale=.044, fg=(1., .94, .76, 1.), shadow=(0, 0, 0, 1), mayChange=True)
    label.setText('\n'.join(notices))
    label.show()
    system['progress_until'] = _real_time() + 2.5


def on_enemy_defeated(game, target):
    if not isinstance(target, dict):
        return []
    if target.get('npc_combat') and target.get('id') in COMBAT_HP:
        if target['health'] > 0 or target.get('dead'):
            return []
        # Keep the root and slot until unload. Combat is still inside a hit
        # iteration and uses the root for the lethal hit's feedback.
        target['dead'] = True
        system = _system(game)
        if target['id'] == 'landlord':
            system['quests'].set_flag(LANDLORD_DEAD, 1)
        elif target['id'] == 'hunched_zombie':
            traded = bool(system['quests'].flags.get('좀비보물'))
            if traded:
                system['quests'].set_flag(ZOMBIE_GONE, 1)
            _drop_zombie_gold(game, target, traded)   # root is still alive here (p7 requirement)
        if system.get('talking_to') is target:
            system['talking_to'] = None
            system['dialogue'].close()
        _set_bubble(game, target, None)
        _remove_quest_marker(target)
        target['override'], target['override_t'] = None, 0.
        target['visual'].node.hide()
        return []
    m = target.get('monster')
    if not m:
        return []
    provenance = target.get('provenance') or {}
    # B-3 (p7 review): swf_source fills a species default label for unplaced monsters; only an explicit
    # original (label, instance) placement may satisfy a room-limited quest counter.
    label = provenance.get('source_label') if provenance.get('resolution') == 'explicit' else None
    notices = _system(game)['quests'].enemy_defeated(m.get('species'), label)
    notices += on_story_event(game, f'defeated:{m.get("species")}', show=False)   # F-1: cult_warden, cult_boss
    if label:                                         # F-2: room-specific boss steps (던전: big_flower@fy4 / @gs4)
        notices += on_story_event(game, f'defeated:{m.get("species")}@{label}', show=False)
    _show_progress(game, notices)
    return notices


def on_npc_greeted(game, npc_id):
    """F-2: a keeper whose E opens another UI first (shop counter) still counts as talked to for talk
    effects (SQ4 skill_dealer). Shops call this when they open; returns the notice lines."""
    lines = _system(game)['quests']._talk_effects(npc_id)
    _show_progress(game, lines)
    return lines


def on_npc_hit(game, record, damage):
    """F-2 SQ6 (p7 contract): a monster attack hits a story NPC that is not a player target (mine_worker:
    mine_boss hands, 10 per original 60 fps frame). At 0 the NPC falls for this visit only and the
    'npc_down:<id>' event fires once. Returns True when this hit knocked it down."""
    if not isinstance(record, dict) or record.get('down') or record.get('dead'):
        return False
    hp = record.setdefault('health', float(NPC_HIT_HP.get(record.get('id'), 100)))
    record['health'] = max(0., hp - float(damage))
    if record['health'] > 0:
        return False
    record['down'] = True
    system = _system(game)
    if system.get('talking_to') is record:
        system['talking_to'] = None
        system['dialogue'].close()
    _set_bubble(game, record, None)
    _remove_quest_marker(record)
    node = record['visual'].node
    node.setR(90)                                     # original: _rotation = 90, lies on the floor
    on_story_event(game, f'npc_down:{record["id"]}')
    return True


def on_story_event(game, name, show=True):
    """F-1 story events (quests.json events): 'chapel_wall_broken' (root, breakable chapel wall),
    'cult_ambush_finished' (root/p7, after the exit ambush at MQ 11), 'defeated:<species>' (from on_enemy_defeated).
    Returns the log lines; refreshes quest marks so the next NPC shows '!' at once."""
    lines = _system(game)['quests'].event(name)
    _refresh_quest_markers(game)
    if show:
        _show_progress(game, lines)
    return lines


def _drop_zombie_gold(game, target, paid):
    """Corpse coin via the p7 drop path (monsters.gold_drops.drop_hunched_zombie_gold): data, landing and
    the single pickup belong to p7; 35 gold, or 35+300 after the treasure trade. Never grant gold here."""
    target['gold_reward_expected'] = ZOMBIE_GOLD + (ZOMBIE_TRADE_BONUS if paid else 0)
    try:
        from monsters.gold_drops import drop_hunched_zombie_gold
    except ImportError:
        target['pending_gold_drop'] = target['gold_reward_expected']   # p7 API not loaded yet
        return False
    drop_hunched_zombie_gold(game, target, paid=paid)
    return True


def on_enemy_damaged(game, target):
    """Show only the NPC's source-script reaction line after a nonlethal hit."""
    if not isinstance(target, dict) or not target.get('npc_combat') or target.get('dead'):
        return False
    lines = roster_mod.runtime_lines(target['entry'], 'hit')
    if not lines:
        return False
    _say(game, target, lines[0]['text'], float(lines[0].get('show_s', 2.0)))
    return True


def on_item_acquired(game, item_id):
    notices = _system(game)['quests'].item_acquired(item_id)
    _show_progress(game, notices)
    return notices


def on_region_enter(game, canonical_id):
    q = _system(game)['quests']
    q.region_entered()
    for flag, value in (q.data.get('region_flags', {}).get(canonical_id) or {}).items():
        if q.flags.get(flag, 0) < value:
            q.set_flag(flag, value)
    for flag, value in (q.data.get('region_resets', {}).get(canonical_id) or {}).items():
        q.set_flag(flag, value)                       # F-2: per-visit state (SQ6 mine boss room retry)
    _refresh_quest_markers(game)


def clear_npcs(game):
    s = getattr(game, 'npc_system', None)
    if s is not None:
        if s['dialogue'].visible:
            s['dialogue'].close()
        s['talking_to'] = None
        if s.get('progress_notice') is not None:
            s['progress_notice'].hide()
    records = getattr(game, 'npcs', ())
    if hasattr(game, 'dummies'):
        ids = {id(r) for r in records if r.get('npc_combat')}
        if ids:
            game.dummies[:] = [target for target in game.dummies if id(target) not in ids]
    for r in records:
        _remove_quest_marker(r)
        if r['bubble'] is not None:
            r['bubble'].removeNode()
        r['visual'].destroy()
        r['root'].removeNode()
    if hasattr(game, 'npcs'):
        game.npcs.clear()


def shutdown_npcs(game):
    """Full teardown (game exit): NPCs, windows, key bindings."""
    task_mgr = getattr(game, 'taskMgr', None)
    if task_mgr is not None:
        task_mgr.remove('npc-dialogue-follow')
    clear_npcs(game)
    s = getattr(game, 'npc_system', None)
    if s is None:
        return
    s['dialogue'].destroy()
    if s.get('progress_notice') is not None:
        s['progress_notice'].destroy()
    if s.get('keys') is not None:
        s['keys'].ignoreAll()
    game.npc_system = None


# ---------------------------------------------------------------- UI review states (screenshots)
UI_STATES = ('dialogue_pages', 'dialogue_reward', 'dialogue_insufficient', 'hide')


def show_ui_state(game, name):
    """Open a representative window for screenshots without touching the real quest state.
    Call show_ui_state(game, 'hide') afterwards. Texts are the original quest texts."""
    s = _system(game)
    ui = s['dialogue']
    data = s['quests'].data
    sq1 = next(q for q in data['quests'] if q['id'] == 'SQ1')['stages'][0]
    story = {st['id']: st for st in data.get('story_steps', [])}
    if ui.visible:
        ui.close()
    if name == 'dialogue_pages':
        ui.open(roster_mod.get('hunched_zombie')['display_name'], [story['mq_zombie_hint']['text'], story['mq_zombie_waiting']['text']])
    elif name == 'dialogue_reward':
        ui.open(roster_mod.get('poncho_man')['display_name'], [sq1['reward_text']])
    elif name == 'dialogue_insufficient':
        ui.open(roster_mod.get('hunched_zombie')['display_name'], [story['mq_zombie_pay']['insufficient_text']])
    elif name != 'hide':
        raise ValueError(f'unknown UI state {name!r}; use one of {UI_STATES}')
    return name
