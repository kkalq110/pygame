"""Quest state machine for npcs/quests.json (original SQ1 / SQ2 flow; pure Python, no Panda3D).

Per quest: stage index + status
  'locked'    stage requirements not met (flags)
  'available' giver offers the stage on talk
  'active'    counter runs (original: _global.꽃 etc. only count while SQ == 2 / 5)
  'between'   previous stage rewarded, next stage not offered yet
  'done'      every stage rewarded
Talking to the giver returns a Conversation (pages, optional choices, follow-up bubble). Rewards add to
game.gold (created as 0 when missing). Everything is data-driven so order / requirements can be tuned.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

QUESTS_PATH = Path(__file__).resolve().parent / 'quests.json'
OPS = {'>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b, '==': lambda a, b: a == b,
       '>': lambda a, b: a > b, '<': lambda a, b: a < b, '!=': lambda a, b: a != b}


class QuestError(ValueError):
    pass


@dataclass
class Conversation:
    pages: list
    choices: list = field(default_factory=list)       # [(label, callback)]
    bubble: str | None = None                         # short line shown above the NPC afterwards
    notices: list = field(default_factory=list)       # HUD notices (reward / progress text)


def load(path=QUESTS_PATH):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if data.get('schema_version') != 1:
        raise QuestError('unsupported quests schema')
    ids = set()
    for q in data['quests']:
        if q['id'] in ids:
            raise QuestError(f'duplicate quest {q["id"]}')
        ids.add(q['id'])
        if not q.get('stages'):
            raise QuestError(f'{q["id"]}: no stages')
        for st in q['stages']:
            c = st['counter']
            if int(c['need']) < 1 or not isinstance(st.get('reward_gold', 0), int) or st.get('reward_gold', 0) < 0:
                raise QuestError(f'{q["id"]}.{st["id"]}: bad counter/reward')
            for r in st.get('requires', []):
                if r.get('op') not in OPS or r.get('flag') not in data['flags']:
                    raise QuestError(f'{q["id"]}.{st["id"]}: bad requirement {r}')
    for step in data.get('story_steps', []):
        for c in step.get('when', []):
            if 'quest' in c:
                if c['quest'] not in ids:
                    raise QuestError(f'{step["id"]}: unknown quest {c["quest"]}')
                continue
            names = c.get('any_flag') or [c.get('flag')]
            if c.get('op') not in OPS or any(n not in data['flags'] for n in names):
                raise QuestError(f'{step["id"]}: bad condition {c}')
        for name in step.get('set_flags', {}):
            if name not in data['flags']:
                raise QuestError(f'{step["id"]}: unknown flag {name}')
        if int(step.get('cost_gold', 0)) < 0:
            raise QuestError(f'{step["id"]}: negative cost')
    for name, rules in data.get('events', {}).items():          # F-1: story events (defeats, wall, ambush)
        if name.startswith('_'):
            continue
        for rule in rules:
            for c in rule.get('when', []):
                if c.get('op') not in OPS or c.get('flag') not in data['flags']:
                    raise QuestError(f'event {name}: bad condition {c}')
            for flag in rule.get('set_flags', {}):
                if flag not in data['flags']:
                    raise QuestError(f'event {name}: unknown flag {flag}')
    for item, flag in data.get('item_flags', {}).items():
        if not item.startswith('_') and flag not in data['flags']:
            raise QuestError(f'item_flags: unknown flag {flag}')
    return data


class QuestState:
    def __init__(self, data=None):
        self.data = data or load()
        self.flags = {k: v['initial'] for k, v in self.data['flags'].items()}
        self.quests = {q['id']: {'stage': 0, 'status': 'locked', 'count': 0}
                       for q in sorted(self.data['quests'], key=lambda q: q.get('order', 0))}
        self.log = []                                  # [(quest id, text)] newest last
        self.steps_done = set()
        import random
        self.rng = random.Random()                     # drop chances (tests may replace it)
        self.refresh()

    # ------------------------------------------------------------ data access
    def quest(self, qid):
        return next(q for q in self.data['quests'] if q['id'] == qid)

    def stage(self, qid):
        q, s = self.quest(qid), self.quests[qid]
        return q['stages'][s['stage']] if s['stage'] < len(q['stages']) else None

    def by_giver(self, npc_id):
        return [q for q in sorted(self.data['quests'], key=lambda q: q.get('order', 0)) if q['giver'] == npc_id]

    def _requires_met(self, stage):
        return all(OPS[r['op']](self.flags.get(r['flag'], 0), r['value']) for r in stage.get('requires', []))

    def refresh(self):
        for qid, s in self.quests.items():
            st = self.stage(qid)
            if st is None:
                s['status'] = 'done'
            elif s['status'] in ('locked', 'between') and self._requires_met(st) and not s.get('await_reenter'):
                s['status'] = 'available'
            elif s['status'] == 'available' and not self._requires_met(st):
                s['status'] = 'locked' if s['stage'] == 0 else 'between'

    def region_entered(self):
        for s in self.quests.values():
            s.pop('await_reenter', None)
        self.refresh()

    def set_flag(self, name, value):
        self.flags[name] = value
        self.refresh()

    # ------------------------------------------------------------ events
    def _count(self, matcher, game=None, key=None):
        notices = []
        for qid, s in self.quests.items():
            st = self.stage(qid)
            if s['status'] != 'active' or st is None or not matcher(st['counter']):
                continue
            c = st['counter']
            # B-7 (SQ3): optional per-event drop chance (dog: luck = random(5)+1 == 1) and per-source
            # amounts (lake monsters add 2/4/6 해산물). Defaults keep the one-per-event SQ1/SQ2 rules.
            if float(c.get('chance', 1.)) < 1. and self.rng.random() >= float(c['chance']):
                continue
            s['count'] += int(c.get('amounts', {}).get(key, 1)) if key is not None else 1
            text = st['counter']['progress_text'].replace('{n}', str(s['count']))
            notices.append(text)
            self.log.append((qid, text))
        return notices

    def enemy_defeated(self, species, source_label=None):
        def match(c):
            if species not in c.get('species', ()):
                return False
            labels = c.get('source_labels')
            # B-3: a labelled counter only accepts kills with an explicit original room label.
            return not labels or (source_label is not None and source_label in labels)
        return self._count(match, key=species)

    def item_acquired(self, item_id):
        flag = self.data.get('item_flags', {}).get(item_id)
        if flag and not item_id.startswith('_'):
            self.set_flag(flag, 1)
        return self._count(lambda c: item_id in c.get('items', ()))

    def _cond(self, c):
        if 'quest' in c:
            return self.quests[c['quest']]['status'] == c['status']
        names = c.get('any_flag') or [c['flag']]
        return any(OPS[c['op']](self.flags.get(n, 0), c['value']) for n in names)

    def conditions_met(self, conditions):
        return all(self._cond(c) for c in conditions or ())

    def event(self, name):
        """F-1: apply the first matching rule of quests.json events[name]; returns its log lines."""
        for rule in self.data.get('events', {}).get(name, ()):
            if self.conditions_met(rule.get('when')):
                self.flags.update(rule.get('set_flags', {}))
                for flag, value in rule.get('raise_flags', {}).items():   # F-2: 던전 progress never goes down
                    self.flags[flag] = max(self.flags.get(flag, 0), value)
                self.log += [('MQ', line) for line in rule.get('log_lines', [])]
                self.refresh()
                return list(rule.get('log_lines', []))
        return []

    def _talk_effects(self, npc_id):
        """F-2 talk side effects (SQ4 '여자소개'): each listed NPC counts once while the conditions hold."""
        notices = []
        for rule in self.data.get('talk_effects', ()):
            if npc_id not in rule.get('npcs', ()):
                continue
            once = f'{rule["once_prefix"]}{npc_id}'
            if self.flags.get(once) or not self.conditions_met(rule.get('when')):
                continue
            self.flags[once] = 1
            for flag, step in rule.get('add_flags', {}).items():
                self.flags[flag] = self.flags.get(flag, 0) + step
            text = rule['text'].replace('{n}', str(self.flags.get(rule.get('count_flag', ''), 0)))
            notices.append(text)
            self.log.append((rule.get('log_id', 'SQ'), text))
        if notices:
            self.refresh()
        return notices

    def story_ready(self, npc_id):
        """A one-shot story step is waiting at this NPC (the original 'quest' frame mark)."""
        return any(s['npc'] == npc_id and not s.get('repeatable') and s['id'] not in self.steps_done
                   and self.conditions_met(s.get('when')) for s in self.data.get('story_steps', []))

    def _story(self, npc_id, game):
        steps = sorted((s for s in self.data.get('story_steps', []) if s['npc'] == npc_id), key=lambda s: s['order'])
        for step in steps:
            if (step['id'] in self.steps_done and not step.get('repeatable')) or                     not all(self._cond(c) for c in step.get('when', [])):
                continue
            cost = int(step.get('cost_gold', 0))
            if cost:
                gold = int(getattr(game, 'gold', 0) or 0) if game is not None else 0
                if gold < cost:
                    return Conversation([step['insufficient_text']])
                game.gold = gold - cost
            # F-2: gold reward, fixed or looked up by a counter flag (SQ4: 200 doubling, cap 12800, all 9 -> 25600)
            reward = int(step.get('reward_gold', 0))
            table = step.get('reward_gold_table')
            if table:
                n = int(self.flags.get(table['flag'], 0))
                reward = table['values'][min(max(n, 1), len(table['values'])) - 1]
            for name, value in step.get('set_flags', {}).items():
                self.flags[name] = value
            self.steps_done.add(step['id'])
            log_lines = list(step.get('log_lines', []))
            if reward:
                if game is not None:
                    game.gold = int(getattr(game, 'gold', 0) or 0) + reward
                log_lines.append(step.get('reward_text', '{gold} gold를 받았다.').replace('{gold}', str(reward)))
            self.log += [('MQ', line) for line in log_lines]
            self.refresh()
            return Conversation([step['text']], bubble=step.get('bubble'),
                                notices=[line for line in log_lines if 'gold' in line])
        return None

    # ------------------------------------------------------------ talking
    def accept(self, qid):
        s, st = self.quests[qid], self.stage(qid)
        if s['status'] != 'available' or st is None:
            return False
        s['status'], s['count'] = 'active', 0          # original resets _global.꽃 / 거대꽃 / ... to 0
        self.log += [(qid, line) for line in st['log_lines']]
        return True

    def talk(self, npc_id, game=None):
        """Conversation for this giver, or None when it has no quest business."""
        self.refresh()
        found = self._talk_effects(npc_id)
        story = self._story(npc_id, game)
        if story is not None:
            story.notices += found
            return story
        if found:                                     # the original shows only the count line on this D press
            return Conversation(found, notices=found)
        prompt = self.data.get('accept_prompt', {})
        for q in self.by_giver(npc_id):
            qid, s, st = q['id'], self.quests[q['id']], self.stage(q['id'])
            if s['status'] == 'active':
                if s['count'] >= st['counter']['need']:
                    return self._reward(q, game)
                return Conversation([st['progress_bubble']], bubble=st['progress_bubble'])
            if s['status'] == 'available':
                if prompt.get('enabled', True):
                    def on_accept(qid=qid, st=st):
                        self.accept(qid)
                        return st['accepted_bubble']
                    return Conversation([st['offer_text']], choices=[(prompt.get('accept_label', '수락'), on_accept),
                                                                     (prompt.get('close_label', '닫기'), None)])
                self.accept(qid)
                return Conversation([st['offer_text']], bubble=st['accepted_bubble'])
            if s['status'] == 'between':
                prev = q['stages'][s['stage']-1]
                return Conversation([prev.get('between_bubble') or prev['reward_bubble']],
                                    bubble=prev.get('between_bubble'))
        quests = self.by_giver(npc_id)
        if quests and all(self.quests[q['id']]['status'] == 'done' for q in quests):
            line = quests[-1].get('after_all_bubble')
            return Conversation([line], bubble=line) if line else None
        return None

    def _reward(self, q, game):
        qid, s, st = q['id'], self.quests[q['id']], self.stage(q['id'])
        gold = int(st.get('reward_gold', 0))
        if game is not None:
            game.gold = int(getattr(game, 'gold', 0) or 0) + gold
        self.log.append((qid, st['reward_log']))
        s['stage'] += 1
        s['count'] = 0
        s['await_reenter'] = True      # original: the next offer appears only after the map reloads (clip load)
        s['status'] = 'done' if s['stage'] >= len(q['stages']) else 'between'
        self.refresh()
        return Conversation([st['reward_text']], bubble=st['reward_bubble'], notices=[st['reward_log']])

    # ------------------------------------------------------------ quest log / persistence
    def entries(self):
        out = []
        for q in sorted(self.data['quests'], key=lambda q: q.get('order', 0)):
            s = self.quests[q['id']]
            if s['status'] in ('locked', 'available') and s['stage'] == 0:
                continue
            st = self.stage(q['id'])
            if s['status'] == 'active':
                text = ' '.join(x.strip() for x in st['log_lines'][1:]).strip()
                progress = f'{st["counter"]["name"]} {min(s["count"], st["counter"]["need"])}/{st["counter"]["need"]}'
                if s['count'] >= st['counter']['need']:
                    progress += '  (보고 가능)'
                blocked = st['counter'].get('blocked_note')
                out.append({'id': q['id'], 'title': q['title'], 'status': 'active', 'text': text,
                            'progress': progress, 'blocked': blocked})
            elif s['status'] == 'done':
                out.append({'id': q['id'], 'title': q['title'], 'status': 'done', 'text': '완료', 'progress': ''})
            else:
                out.append({'id': q['id'], 'title': q['title'], 'status': s['status'],
                            'text': '다음 부탁을 기다리는 중', 'progress': ''})
        return out

    def to_dict(self):
        return {'flags': dict(self.flags), 'quests': {k: dict(v) for k, v in self.quests.items()},
                'log': [list(x) for x in self.log[-200:]], 'steps_done': sorted(self.steps_done)}

    def load_dict(self, saved):
        self.flags.update(saved.get('flags', {}))
        for qid, s in saved.get('quests', {}).items():
            if qid in self.quests:
                self.quests[qid].update({k: s[k] for k in ('stage', 'status', 'count', 'await_reenter') if k in s})
        self.log = [tuple(x) for x in saved.get('log', [])]
        self.steps_done = set(saved.get('steps_done', []))
        self.refresh()
