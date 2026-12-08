"""Original tutorial: d3 surrender -> home/2272 -> boat/1125 -> new continent.

Progress lives in the ordinary quest save. Scene instances and input state do
not: interrupted scenes restart at their saved chapter. Source is the original
AS2 home/d3/prol timeline, corroborated by fa5YuBMMcn8 (3:10--4:05).
"""
from __future__ import annotations

import math

RECONCILIATION = (   # project's own lines (D-1, 2026-11-29); same beats: host asks, zombie explains, offers the trip
    '저 손님은 누구지?',
    '음, 그게 말이지..',
    '그때 네 손에 떠밀려\n바다로 떨어졌어.\n한참을 정신 잃고..',
    '눈을 떠 보니\n처음 보는 땅이었지.',
    '분해서 이를 악물고\n헤엄쳐서\n여기까지 따라온 거야.',
    '이제 앙금은 없으니\n목숨 건진 값으로\n그 땅에 데려다줄게.',
)
# Original 2272 is automatic. E/Enter can advance the same small speech card.
PAGE_SECONDS = (2.6, 1.7, 4.1, 3.7, 4.3, 4.3)


def _landlord_can_speak(record):
    return (record is not None and not record.get('dead') and record.get('health', 1) > 0
            and not record['root'].isEmpty())


class IntroStory:
    def __init__(self, flow):
        self.flow = flow
        self.game = flow.game
        self.phase = None
        self.timer = 0.
        self.visitor = self.scene = self.plea = None
        self.target = None
        self._canceling = False
        self.error=None

    @property
    def stage(self):
        system = getattr(self.game, 'npc_system', None)
        return int(system['quests'].flags.get('INTRO_STAGE', 0)) if system else 0

    def _set_stage(self, value):
        self.game.npc_system['quests'].set_flag('INTRO_STAGE', value)

    @property
    def active(self):
        """Only the boat passage owns the camera and runs without world simulation."""
        return self.phase == 'boat'

    @property
    def busy(self):
        """Scripted chapters that own input. The 2272 talk is not one: in the original (fa5YuBMMcn8
        3:15-3:30) it plays in the normal game camera, card over the speaker, and the player can move."""
        return self.phase is not None and self.phase != 'dialogue'

    def on_defeated(self, target):
        g = self.game
        if (not getattr(g, 'story_started', False) or g.region_id != 'd3'
                or self.stage != 0 or target.get('monster', {}).get('species') != 'intro_zombie'
                or target['monster'].get('fell')):
            return
        self._set_stage(1)
        self.phase, self.timer, self.target = 'plea', 0., target
        self.flow.release_inputs()
        g.invulnerable_remaining = max(g.invulnerable_remaining, 5.)
        from npcs.controller import _bubble_node
        from types import SimpleNamespace
        self.plea = _bubble_node(g,dict(root=target['root'],visual=SimpleNamespace(talk_height=1.9)), '으악, 살려 줘!')

    def _portal(self, destination, action=None):
        g = self.game
        return dict(id='intro-'+destination, to=destination, side='east', kind='cinematic',
                    pos=[g.player_x, g.player_y, g.player_z], width=3.,
                    label='', bypass_map=True, story_force=True,
                    **({'action': action} if action is not None else {}))

    def _request_return(self):
        nav = self.game.reference_world.navigation
        if nav.request(self._portal('intro_house')):
            self._drop_plea()
            self.phase = 'returning'

    def _drop_plea(self):
        if self.plea is not None:
            self.plea.removeNode()
            self.plea = None

    def _start_dialogue(self):
        from npcs.visuals import NPCVisual
        from npcs.roster import get
        g = self.game
        self._set_stage(2)
        # Both participants remain in the actual seamless house, beside the
        # player. This temporary visitor does not replace the town's NPC list.
        parent = g.reference_world.root.attachNewNode('reconciliation-visitor')
        parent.setPos(g.player_x+1.3, g.player_y+.65, g.player_z)
        self.visitor = NPCVisual(g, 'hunched_zombie', get('hunched_zombie'), parent)
        self.visitor.play('Talk')
        self.visitor.node.setH(90.)
        landlord = next((r for r in g.npcs if r['id']=='landlord' and _landlord_can_speak(r)), None)
        self.landlord = landlord
        self.dialogue_page_offset = 1 if landlord is None else 0
        # Normal game camera (no takeover). First card over the landlord, the rest over the zombie;
        # DialogueUI.follow keeps it above the speaker's head every frame.
        ui = g.npc_system['dialogue']
        if landlord is not None:ui.set_anchor(landlord['root'],landlord['visual'].talk_height+.15)
        else:ui.set_anchor(parent,self.visitor.talk_height+.15)
        ui.open('', list(RECONCILIATION[self.dialogue_page_offset:]), on_close=self._dialogue_closed)
        self.page = 0
        self.phase, self.timer = 'dialogue', 0.

    def _dialogue_closed(self, _session):
        if not self._canceling:
            self.phase, self.timer = 'boat_pending', 0.

    def _begin_boat(self):
        from prologue_sequence import PrologueSequence
        self._remove_visitor()
        try:self.scene = PrologueSequence(self.game)
        except Exception as error:
            self.error=repr(error)
            self.phase='boat_error'  # retain the house; never loop scene construction every frame
            raise
        self._set_stage(3)
        self.phase = 'boat'

    def _land(self):
        if self.scene is not None:
            self.scene.finish()
            self.scene = None
        g = self.game
        g.reference_world.load('new_continent')
        g._update_camera(1.)
        self._set_stage(4)
        self.phase = 'landing'

    def _advance_page(self):
        self.game.npc_system['dialogue'].advance()
        self._sync_page()

    def _sync_page(self):
        """Pages advance by the timer or by E through the ordinary NPC path: re-anchor on any change."""
        ui = self.game.npc_system['dialogue']
        if not ui.visible:
            return
        if self.dialogue_page_offset == 0 and ui.session.index == 0 and not _landlord_can_speak(self.landlord):
            ui.advance()
        if ui.session.index == self.page:
            return
        self.page, self.timer = ui.session.index, 0.
        if self.visitor is not None:
            ui.set_anchor(self.visitor.node.getParent(),self.visitor.talk_height+.15)
            ui._render()

    def update(self, dt):
        g = self.game
        if not getattr(g,'story_started',False) or getattr(g,'opening_active',False):return
        nav = g.reference_world.navigation if g.reference_world else None
        if nav is None:return
        # Resume after a save/load without respawning a defeated tutorial boss.
        if self.phase is None:
            if self.stage == 1:self.phase = 'plea';self.timer = 2.
            elif self.stage == 2:self.phase = 'returning'
            elif self.stage == 3:self.phase = 'boat_pending'
            else:return
        self.timer += dt
        if self.phase == 'plea':
            # Core dummy physics intentionally ignores dead monsters. Settle
            # the surrender actor on the real terrain instead of suspending it.
            if self.target is not None:
                p=self.target['root'].getPos(g.render)
                floor=g.reference_world.ground_height(p.x,p.y)
                self.target['root'].setZ(max(floor,p.z-3.5*dt))
            if self.timer>=2. and not nav.transition and g.grounded:self._request_return()
        elif self.phase == 'returning' and nav.transition is None:
            if g.region_id not in ('home_village','intro_house'):self._request_return()
            else:self._start_dialogue()
        elif self.phase == 'dialogue':
            self.visitor.update(dt)
            p=g.player_root.getPos(g.render);v=self.visitor.node.getParent().getPos(g.render)
            self.visitor.node.setH(180.-math.degrees(math.atan2(p.x-v.x,p.y-v.y)))   # zombie faces the hero
            ui=g.npc_system['dialogue']
            self._sync_page()
            if ui.visible and self.timer >= PAGE_SECONDS[self.dialogue_page_offset + ui.session.index]:
                self._advance_page()
        elif self.phase == 'boat_pending' and not nav.transition:
            nav.request(self._portal(g.region_id,self._begin_boat))
        elif self.phase == 'boat':
            self.scene.update(dt)
            if self.scene.complete and nav.transition is None:
                self.phase='boat_ending'
                if not nav.request(self._portal('new_continent',self._land)):self.phase='boat'
        elif self.phase == 'landing' and nav.transition is None:
            self.phase=None

    def handle_event(self, event):
        if self.phase=='boat_error':
            if event in ('e','enter'):self.phase='boat_pending'
            elif event=='escape':
                self.cancel();self.game._show_main_menu()
            return
        if self.phase=='dialogue' and event in ('e','enter','space'):
            self._advance_page()
        elif self.phase=='boat' and event in ('e','enter','space','escape'):
            self.scene.skip()
        # No gameplay key reaches the character during an automatic chapter.
        # All held keys were released before entering it.

    def _remove_visitor(self):
        if self.visitor is not None:
            parent=self.visitor.node.getParent()
            self.visitor.destroy();parent.removeNode();self.visitor=None
        if hasattr(self,'saved_fov'):
            self.game.camLens.setFov(self.saved_fov);del self.saved_fov

    def cancel(self):
        self._canceling=True
        system=getattr(self.game,'npc_system',None)
        if self.phase=='dialogue' and system:system['dialogue'].close()
        if self.scene is not None:self.scene.finish();self.scene=None
        self._drop_plea();self._remove_visitor()
        self.target=None;self.phase=None;self.timer=0.
        self._canceling=False
