"""Small world-space hit and death bursts shared by enemy/NPC combat."""
from __future__ import annotations

import math
import random


def _spawn(game, target, *, death=False, seed=0):
    from monsters.visuals import _ellipsoid
    from panda3d.core import Vec3

    root = target.get('root')
    if root is None or root.isEmpty():
        return
    pos = root.getPos(game.render)
    _, _, height = target.get('bounds_size', (0.5, 0.5, 1.6))
    origin = Vec3(pos.x, pos.y, pos.z + min(height * (.48 if death else .62), 1.15))
    rng = random.Random(seed)
    particles = getattr(game, 'combat_fx', None)
    if particles is None:
        particles = game.combat_fx = []
    count = 11 if death else 7
    for i in range(count):
        if death:
            radius = rng.uniform(.09, .18)
            color = (.20, .20, .22, .7)
            velocity = Vec3(rng.uniform(-1.1, 1.1), rng.uniform(-1.1, 1.1), rng.uniform(.7, 2.2))
            life = rng.uniform(.42, .66)
            node = _ellipsoid('death-smoke-puff', (radius, radius*.82, radius), color, seg=10, ring=7)
        else:
            radius = rng.uniform(.025, .052)
            color = (.78, .045, .055, 1.)
            angle = math.tau * (i / count) + rng.uniform(-.24, .24)
            velocity = Vec3(math.cos(angle)*rng.uniform(1.3, 2.8),
                            math.sin(angle)*rng.uniform(1.3, 2.8), rng.uniform(.65, 2.1))
            life = rng.uniform(.20, .34)
            node = _ellipsoid('hit-blood-fleck', (radius*.7, radius*1.8, radius*.7), color,
                              seg=8, ring=6)
        node.reparentTo(game.render)
        node.setPos(origin + Vec3(rng.uniform(-.08,.08), rng.uniform(-.08,.08), 0))
        node.setLightOff()
        node.setShaderOff(1)
        particles.append({'node': node, 'velocity': velocity, 'age': 0., 'life': life,
                          'initial_scale': node.getScale().x, 'smoke': death})


def hit(game, target, seed=0):
    _spawn(game, target, death=False, seed=seed)


def death(game, target, seed=0):
    _spawn(game, target, death=True, seed=seed)


def update(game, dt):
    particles = getattr(game, 'combat_fx', None)
    if not particles:
        return
    kept = []
    for p in particles:
        node = p['node']
        if node.isEmpty():
            continue
        p['age'] += max(0., dt)
        t = p['age'] / p['life']
        if t >= 1.:
            node.removeNode()
            continue
        vel = p['velocity']
        vel.z -= (1.2 if p['smoke'] else 5.5) * dt
        node.setPos(node.getPos() + vel * dt)
        if p['smoke']:
            scale = p['initial_scale'] * (1. + 1.8*t)
        else:
            scale = p['initial_scale'] * max(.25, 1. - .65*t)
        node.setScale(scale)
        node.setColorScale(1., 1., 1., 1. - t)
        kept.append(p)
    game.combat_fx = kept


def clear(game):
    for p in getattr(game, 'combat_fx', ()):
        if not p['node'].isEmpty():
            p['node'].removeNode()
    game.combat_fx = []
