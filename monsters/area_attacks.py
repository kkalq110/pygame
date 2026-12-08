"""Ground telegraphs and impact resolution for monster area attacks."""
from __future__ import annotations

import math

from panda3d.core import (
    Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter,
    TransparencyAttrib, Vec3,
)

from .projectiles import apply_monster_hit_reaction, receive_monster_damage

COLORS = {'aim': (.78, .03, .06), 'pulse': (.94, .94, .94)}   # crimson aimed strike, white pulse (B/W + crimson palette)
SEGMENTS = 64


def _ring(parent, name, inner, outer, color, *, raised=0., end_z=0.):
    data = GeomVertexData(name, GeomVertexFormat.getV3c4(), Geom.UHStatic)
    vertex = GeomVertexWriter(data, 'vertex')
    tint = GeomVertexWriter(data, 'color')
    triangles = GeomTriangles(Geom.UHStatic)
    for section in range(SEGMENTS + 1):
        angle = math.tau * section / SEGMENTS
        x, y = math.cos(angle), math.sin(angle)
        vertex.addData3(x * inner, y * inner, raised)
        vertex.addData3(x * outer, y * outer, end_z)
        tint.addData4(*color)
        tint.addData4(*color)
        if section:
            a = (section - 1) * 2
            triangles.addVertices(a, a + 1, a + 3)
            triangles.addVertices(a, a + 3, a + 2)
    geometry = Geom(data)
    geometry.addPrimitive(triangles)
    node = GeomNode(name)
    node.addGeom(geometry)
    return parent.attachNewNode(node)


class AreaMarker:
    def __init__(self, parent, attack, floor):
        self.node = parent.attachNewNode(f'aureole-{attack.kind}-warning')
        self.floor = floor
        self.node.setPos(attack.center[0], attack.center[1], floor + .045)
        self.node.setShaderOff(1)
        self.node.setLightOff(1)
        self.node.setTextureOff(1)
        self.node.setTransparency(TransparencyAttrib.MAlpha)
        self.node.setDepthWrite(False)
        self.node.setDepthOffset(2)
        self.node.setTwoSided(True)
        self.node.setScale(attack.radius, attack.radius, 1.)
        self.color = COLORS[attack.kind]
        self.duration = attack.windup
        self.elapsed = 0.
        self.impact = False
        self._draw_warning()

    def _draw_warning(self):
        _ring(self.node, 'danger-fill', 0., .99, (*self.color, .24))
        _ring(self.node, 'danger-edge', .943, 1., (*self.color, .96))
        _ring(self.node, 'danger-outline', .89, .906, (*self.color, .7))
        self.progress = _ring(self.node, 'time-until-impact', .91, .987, (1., .97, .9, .86),
                              raised=.012, end_z=.012)
        self.progress.setScale(.18, .18, 1.)

    def strike(self, attack, lifetime):
        for child in self.node.getChildren():
            child.removeNode()
        self.node.setName(f'aureole-{attack.kind}-impact')
        _ring(self.node, 'impact-flash', 0., 1., (*self.color, .64))
        self.progress = _ring(self.node, 'released-energy', .75, .99, (*self.color, .82), end_z=.17)
        self.progress.setScale(.34, .34, 1.)
        if attack.kind == 'aim':
            _ring(self.node, 'rising-column', .43, .24, (*self.color, .53), end_z=attack.clearance)
            _ring(self.node, 'column-core', .23, .11, (1., .8, .54, .72), end_z=attack.clearance)
        self.elapsed = 0.
        self.duration = lifetime
        self.impact = True

    def update(self, dt):
        self.elapsed += dt
        progress = min(1., self.elapsed / self.duration)
        if self.impact:
            scale = .34 + .66 * (1. - (1. - progress) ** 2)
            self.node.setColorScale(1., 1., 1., 1. - progress)
        else:
            scale = .18 + .82 * progress
        self.progress.setScale(scale, scale, 1.)
        return self.impact and progress >= 1.


def clear_marker(monster):
    marker = monster.pop('area_marker', None)
    if marker is not None:
        marker.node.removeNode()


def update_area_attack(game, world, monster, intent, player, dt):
    attack = intent.area_attack
    marker = monster.get('area_marker')
    if intent.event == 'area_warning':
        clear_marker(monster)
        floor = world.floor_below(game, *attack.center)
        monster['area_marker'] = AreaMarker(game.render, attack, floor)
    elif attack is not None and intent.event == 'attack_start':
        marker.strike(attack, monster['spec']['active'])
        dx, dy = player[0] - attack.center[0], player[1] - attack.center[1]
        distance = math.hypot(dx, dy)
        if distance <= attack.radius and -.35 <= player[2] - marker.floor < attack.clearance:
            if receive_monster_damage(game, attack.damage, ignores_defense=attack.ignores_defense):
                apply_monster_hit_reaction(game, Vec3(dx, dy, 0.))
        if distance < attack.radius + 2. and hasattr(game, 'add_camera_shake'):
            game.add_camera_shake(.04, .21)
    elif marker is not None and marker.update(dt):
        clear_marker(monster)
