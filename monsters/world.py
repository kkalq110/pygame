"""World plugin: how monsters see the player, floors and attack range.

The default uses the current core state (game.player_x/y/z, game.platforms with
.x/.y/.width/.depth/.top). The new 3D terrain can supply its own object with the
same three methods through ``monsters.controller.set_world(game, world)``
without any change to monsters/*.
"""
from __future__ import annotations

import math


class DefaultWorld:
    step_up = .35          # a floor this much above the feet still counts as "under" (slopes / steps)

    def player_position(self, game):
        return (float(game.player_x), float(game.player_y), float(game.player_z))

    def floor_below(self, game, x, y, z):
        """Highest floor top at (x, y) not above z+step_up; 0.0 (ground plane) when nothing matches."""
        best = None
        for p in getattr(game, 'platforms', ()) or ():
            if abs(x-p.x) <= p.width/2 and abs(y-p.y) <= p.depth/2:
                h = p.height_at(x, y) if hasattr(p, 'height_at') else p.top   # ramps: profile height here
                if h <= z+self.step_up:
                    best = h if best is None else max(best, h)
        return 0. if best is None else best

    def in_attack_range(self, game, record, spec, player):
        """None lets the brain use plain horizontal distance; here we also require vertical overlap."""
        pos = record['root'].getPos(game.render)
        horizontal = math.hypot(player[0]-pos.x, player[1]-pos.y)
        if horizontal > spec['attack_range']:
            return False
        if spec.locomotion == 'fly':
            return True                       # the dive itself closes vertical distance
        return abs(player[2]-pos.z) <= 1.2
