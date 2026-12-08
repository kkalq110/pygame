"""Zombie flashback (MQ 0 -> 1), p6 owner; same contract as ending_sequence (agreed with root 2026-11-29).

  ZombieFlashback(game, on_finish)   start() / update(dt) / skip() / finish(), property active, handle_event(event)
While active the core freezes the world, hides the HUD, releases inputs and forwards e/enter/space/escape here.
finish() calls npcs.on_region_enter(game, 'zombie_flashback') (quests.json region_flags -> MQ >= 1) and then
on_finish(self) exactly once; the core records ZOMBIE_FLASHBACK_SEEN, saves and opens the world map.

Flow reference (structure only, p8_FLASHBACK_FLOW.md): ~37 s, one character (the zombie), beach -> climbs a
cliff lip -> a distant summit glows with the only colour on screen -> back on the cliff, a shout, turns away.
This stub provides timing and the contract; the staged 3-D scene replaces _build/update without changing it.
"""
from __future__ import annotations

DURATION = 37.
BEATS = ((0., '…'), (4.3, ''), (16.3, ''), (20.3, '!'), (36., ''))   # beach / climb / far glow / cliff / out


class ZombieFlashback:
    def __init__(self, game, on_finish=None):
        self.game = game
        self.on_finish = on_finish
        self.elapsed = 0.
        self.started = self.finished = False
        self.ui = self.veil = self.text = None
        self._hud_hidden = None

    @property
    def active(self):
        return self.started and not self.finished

    def start(self):
        if self.started:
            return
        self.started = True
        hud = getattr(self.game, 'hud', None)
        if hud is not None:
            self._hud_hidden = hud.isHidden()
            hud.hide()
        self._build()

    def _build(self):
        g = self.game
        if not hasattr(g, 'aspect2d'):
            return                                        # headless tests: timing only
        from direct.gui.DirectGui import DirectFrame
        from direct.gui.OnscreenText import OnscreenText
        self.ui = g.aspect2d.attachNewNode('zombie-flashback')
        self.ui.setBin('fixed', 2300)
        self.veil = DirectFrame(parent=self.ui, frameSize=(-3, 3, -1.2, 1.2), frameColor=(.9, .9, .9, 1))
        self.text = OnscreenText(parent=self.ui, text='', scale=.09, fg=(.05, .05, .05, 1), pos=(0, 0), mayChange=True)

    def update(self, dt):
        if not self.active:
            return
        self.elapsed += dt
        if self.text is not None:
            line = ''
            for start, text in BEATS:
                if self.elapsed >= start:
                    line = text
            self.text.setText(line)
            # the far-glow beat is the only coloured moment (crimson stand-in in this stub)
            self.text['fg'] = (.78, .03, .06, 1) if 16.3 <= self.elapsed < 20.3 else (.05, .05, .05, 1)
        if self.elapsed >= DURATION:
            self.finish()

    def handle_event(self, event):
        if self.active and event in ('e', 'enter', 'space', 'escape'):
            self.skip()

    def skip(self):
        self.finish()

    def finish(self):
        if self.finished or not self.started:
            return
        self.finished = True
        if self.ui is not None:
            self.ui.removeNode()
            self.ui = self.veil = self.text = None
        hud = getattr(self.game, 'hud', None)
        if hud is not None and self._hud_hidden is False:
            hud.show()
        try:
            from npcs import on_region_enter
            on_region_enter(self.game, 'zombie_flashback')
        except Exception:
            if getattr(self.game, 'npc_system', None) is not None:
                raise                                       # real game: never hide a broken quest hook
        if self.on_finish:
            self.on_finish(self)
