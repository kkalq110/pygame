"""Monster visuals: assets/monsters/{species}.glb (Actor) or a curved procedural fallback.

Contract shared with tools/map_rebuild/build_monsters.py:
* model faces -Y (same as the player body), +Z up, origin at the feet / body bottom
* bone names in RIG (stable pivots; scripts may exposeJoint them)
* actions: Idle, Move, Windup, Attack, Hit, Death (behaviors.ANIMS)
The fallback builds the same named pivots from smooth ellipsoids / cones so
gameplay can run before the GLB is built. It is a stand-in, not the final model.
"""
from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (
    Filename, Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat,
    GeomVertexWriter, NodePath, Vec3,
)

from .species import (
    AUREOLE_KEEPER, CULT_BOSS, CULT_GUARD, CULT_WARDEN, CULT_WRAITH, LAKE_AMMONITE, LAKE_FISHMAN,
    LAKE_JUMP_DOG, LAKE_MERMAID, LAKE_MERMAID_QUEEN, LAKE_MORAY, MINE_BOSS, MINE_ROLLER, MINE_SCOUT,
    MINE_WRAITH, SEOKCHEONHONG, VORPAL_RABBIT,
)

ASSET_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'monsters'
PROCEDURAL_SPECIES = frozenset({VORPAL_RABBIT, SEOKCHEONHONG, CULT_WARDEN, CULT_BOSS,
                                LAKE_JUMP_DOG, LAKE_FISHMAN, LAKE_MERMAID, LAKE_AMMONITE, LAKE_MERMAID_QUEEN,
                                CULT_GUARD, CULT_WRAITH, MINE_SCOUT, MINE_ROLLER, MINE_WRAITH, MINE_BOSS, LAKE_MORAY})
TWIN_ARM_RIG = ('root', 'body', 'head', 'arm_L', 'arm_R', 'leg_L', 'leg_R', 'pivot_attack', 'pivot_hitbox')
SWIMMER_RIG = ('root', 'body', 'head', 'fin_L', 'fin_R', 'tail', 'pivot_attack', 'pivot_hitbox')
RUNNER_RIG = ('root', 'body', 'head', 'tail', 'front_L', 'front_R', 'hind_L', 'hind_R',
              'pivot_attack', 'pivot_hitbox')

RIG = {
    'flower_hopper': ('root', 'stem', 'head', 'jaw', 'petal_0', 'petal_1', 'petal_2', 'petal_3', 'petal_4',
                      'petal_5', 'leaf_L', 'leaf_R', 'root_L', 'root_R', 'pivot_attack', 'pivot_hitbox'),
    'quadruped_wolf': ('root', 'spine', 'chest', 'neck', 'head', 'jaw', 'ear_L', 'ear_R',
                       'leg_FL_upper', 'leg_FL_lower', 'leg_FR_upper', 'leg_FR_lower',
                       'leg_BL_upper', 'leg_BL_lower', 'leg_BR_upper', 'leg_BR_lower',
                       'tail_0', 'tail_1', 'sign', 'pivot_attack', 'pivot_hitbox'),
    'cave_bat': ('root', 'body', 'head', 'jaw', 'ear_L', 'ear_R', 'wing_L_arm', 'wing_L_hand',
                 'wing_R_arm', 'wing_R_hand', 'leg_L', 'leg_R', 'tail', 'pivot_attack', 'pivot_hitbox'),
    'flower_man': ('root', 'pelvis', 'spine', 'neck', 'head', 'jaw', 'petal_0', 'petal_1', 'petal_2', 'petal_3',
                   'petal_4', 'petal_5', 'arm_L_upper', 'arm_L_lower', 'arm_R_upper', 'arm_R_lower',
                   'leg_L_upper', 'leg_L_lower', 'leg_R_upper', 'leg_R_lower', 'pivot_attack', 'pivot_hitbox'),
    'big_flower': ('root', 'body', 'leg_L_upper', 'leg_L_lower', 'leg_R_upper', 'leg_R_lower', 'leaf_L', 'leaf_R',
                   'stem_0', 'stem_1', 'stem_2', 'head', 'jaw', 'petal_0', 'petal_1', 'petal_2', 'petal_3',
                   'petal_4', 'pivot_attack', 'pivot_hitbox'),
    'mushroom_hopper': ('root', 'pelvis', 'body', 'head', 'jaw', 'arm_L', 'arm_R', 'leg_L_upper', 'leg_L_lower',
                        'leg_R_upper', 'leg_R_lower', 'pivot_attack', 'pivot_hitbox'),
    'mountain_snake': ('root', 'body_0', 'body_1', 'body_2', 'tail', 'neck', 'head', 'jaw', 'pivot_attack',
                       'pivot_hitbox'),
    'club_goblin': ('root', 'pelvis', 'spine', 'chest', 'neck', 'head', 'jaw', 'arm_L_upper', 'arm_L_lower',
                    'arm_R_upper', 'arm_R_lower', 'club', 'leg_L_upper', 'leg_L_lower', 'leg_R_upper', 'leg_R_lower',
                    'pivot_attack', 'pivot_hitbox'),
}
# Height of the HP label above the root and gameplay size (w, d, h) in metres.
RIG['intro_zombie']=tuple(b for b in RIG['club_goblin'] if b!='club')
RIG['canyon_harpy']=RIG['great_harpy']=('root','pelvis','spine','chest','neck','head','jaw','wing_L_arm','wing_L_hand','wing_R_arm','wing_R_hand','leg_L_upper','leg_L_lower','leg_R_upper','leg_R_lower','pivot_attack','pivot_hitbox')
RIG['spore_flower']=('root','body','leg_L_upper','leg_L_lower','leg_R_upper','leg_R_lower','leaf_L','leaf_R','stem_0','stem_1','head','petal_0','petal_1','petal_2','petal_3','petal_4','petal_5','petal_6','pivot_attack','pivot_hitbox')
RIG[AUREOLE_KEEPER] = ('root', 'body', 'head', 'arm_L', 'fist_L', 'arm_R', 'fist_R',
                       'outer_halo', 'inner_halo', 'pivot_attack', 'pivot_hitbox')
RIG[VORPAL_RABBIT] = ('root', 'body', 'visor', 'crest', 'leg_L', 'leg_R', 'pivot_attack', 'pivot_hitbox')
RIG[SEOKCHEONHONG] = ('root', 'body', 'mask', 'wing_L', 'wing_R', 'tail', 'pivot_attack', 'pivot_hitbox')
RIG[CULT_WARDEN] = RIG[CULT_BOSS] = RIG[LAKE_FISHMAN] = TWIN_ARM_RIG
RIG[LAKE_MERMAID] = RIG[LAKE_MERMAID_QUEEN] = RIG[LAKE_MORAY] = SWIMMER_RIG
RIG[LAKE_JUMP_DOG] = RIG[LAKE_AMMONITE] = RUNNER_RIG
RIG[CULT_GUARD] = RIG[MINE_SCOUT] = RIG[MINE_BOSS] = TWIN_ARM_RIG
RIG[CULT_WRAITH] = RIG[MINE_WRAITH] = SWIMMER_RIG
RIG[MINE_ROLLER] = RUNNER_RIG
SIZE = {'flower_hopper': (.7, .6, .75), 'quadruped_wolf': (1.05, .36, .78), 'cave_bat': (1.3, .35, .7),
        'flower_man': (.6, .4, 1.62), 'big_flower': (2.6, 2.6, 4.2),
        'mushroom_hopper': (.62, .56, .95), 'mountain_snake': (.4, 1.0, .45), 'club_goblin': (.62, .5, 1.45)}
SIZE['intro_zombie']=(.96,.88,1.85)
SIZE.update(canyon_harpy=(1.6,.55,1.94),great_harpy=(2.5,.7,3.01),spore_flower=(6.4,.55,6.59),harpy_bolt=(.3,1.1,.25),spore=(.9,.9,.9))
SIZE[AUREOLE_KEEPER] = (2.3, 1.5, 5.62)
SIZE[VORPAL_RABBIT] = (.65, .86, .87)
SIZE[SEOKCHEONHONG] = (2.15, 1.55, 2.1)
SIZE.update({CULT_WARDEN: (.97, .85, 2.12), CULT_BOSS: (1.75, 1.37, 3.15),
             LAKE_FISHMAN: (.73, .64, 1.6), LAKE_MERMAID: (1.13, 1.16, 1.15),
             LAKE_MERMAID_QUEEN: (2., 1.9, 1.9), LAKE_AMMONITE: (1.2, 1.26, 1.12),
             LAKE_JUMP_DOG: (.7, 1.19, .87)})
SIZE.update({CULT_GUARD: (.81, .76, 1.83), CULT_WRAITH: (.86, .65, 1.43), MINE_SCOUT: (1.05, .85, 1.72),
             MINE_ROLLER: (1.30, 1.38, 1.24), MINE_WRAITH: (.68, .78, 1.51), MINE_BOSS: (3.66, 2.70, 5.20)})
SIZE[LAKE_MORAY] = (2.4, 3.8, 2.9)

DARK, SOFT, PALE, BONE = (.06, .06, .07, 1), (.2, .2, .22, 1), (.62, .62, .6, 1), (.9, .88, .8, 1)


def _ellipsoid(name, radii, color, seg=14, ring=10, offset=(0, 0, 0)):
    fmt = GeomVertexFormat.getV3n3c4()
    data = GeomVertexData(name, fmt, Geom.UHStatic)
    vw, nw, cw = (GeomVertexWriter(data, k) for k in ('vertex', 'normal', 'color'))
    rx, ry, rz = radii
    for i in range(ring+1):
        phi = math.pi*i/ring
        for j in range(seg+1):
            th = 2*math.pi*j/seg
            x, y, z = math.sin(phi)*math.cos(th), math.sin(phi)*math.sin(th), math.cos(phi)
            vw.addData3(x*rx+offset[0], y*ry+offset[1], z*rz+offset[2])
            n = Vec3(x/max(rx, 1e-4), y/max(ry, 1e-4), z/max(rz, 1e-4))
            n.normalize()
            nw.addData3(n)
            cw.addData4(*color)
    tris = GeomTriangles(Geom.UHStatic)
    for i in range(ring):
        for j in range(seg):
            a, b = i*(seg+1)+j, (i+1)*(seg+1)+j
            tris.addVertices(a, b, a+1)
            tris.addVertices(a+1, b, b+1)
    geom = Geom(data)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _cone(name, radius, length, color, seg=8):
    """Tooth / ear / claw: cone along +Z from the pivot."""
    fmt = GeomVertexFormat.getV3n3c4()
    data = GeomVertexData(name, fmt, Geom.UHStatic)
    vw, nw, cw = (GeomVertexWriter(data, k) for k in ('vertex', 'normal', 'color'))
    for j in range(seg):
        th = 2*math.pi*j/seg
        vw.addData3(math.cos(th)*radius, math.sin(th)*radius, 0)
        nw.addData3(math.cos(th), math.sin(th), radius/length)
        cw.addData4(*color)
    vw.addData3(0, 0, length); nw.addData3(0, 0, 1); cw.addData4(*color)
    tris = GeomTriangles(Geom.UHStatic)
    for j in range(seg):
        tris.addVertices(j, (j+1) % seg, seg)
    geom = Geom(data)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _pivot(parent, name, pos=(0, 0, 0), hpr=(0, 0, 0)):
    node = parent.attachNewNode(name)
    node.setPos(*pos)
    node.setHpr(*hpr)
    return node


def _part(pivot, geom, pos=(0, 0, 0), hpr=(0, 0, 0)):
    geom.reparentTo(pivot)
    geom.setPos(*pos)
    geom.setHpr(*hpr)
    geom.setTwoSided(True)
    return geom


def _flower(root):
    p = {'root': root}
    p['stem'] = _pivot(root, 'stem', (0, 0, .12))
    _part(p['stem'], _ellipsoid('stem-geo', (.022, .022, .2), DARK), (0, 0, .19))
    for side, sx in (('L', -1), ('R', 1)):
        leaf = p[f'leaf_{side}'] = _pivot(root, f'leaf_{side}', (sx*.02, 0, .17), (0, 0, sx*-70))
        _part(leaf, _ellipsoid('leaf-geo', (.055, .14, .014), SOFT), (0, .13, .02))
        leg = p[f'root_{side}'] = _pivot(root, f'root_{side}', (sx*.03, 0, .14), (0, 0, sx*-55))
        _part(leg, _ellipsoid('rootleg-geo', (.014, .1, .014), DARK), (0, .09, -.04), (0, -40, 0))
    p['head'] = _pivot(p['stem'], 'head', (0, -.03, .43), (0, 90, 0))   # bloom faces forward (-Y)
    _flower_head(p['head'], p, 6, .055, (.04, .085, .012), False)
    for sx in (-1, 1):
        _part(p['head'], _ellipsoid('eye-geo', (.01, .01, .006), BONE), (sx*.02, .01, .05))
    p['pivot_attack'] = _pivot(p['head'], 'pivot_attack', (0, 0, .1))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .38))
    return p


def _wolf(root):
    """Lean hound fallback: arched back, long thin legs and curled tail; no mouth prop."""
    p = {'root': root}
    p['spine'] = _pivot(root, 'spine', (0, .2, .55))
    _part(p['spine'], _ellipsoid('belly-geo', (.11, .25, .11), DARK), (0, -.02, .03), (0, 8, 0))
    p['chest'] = _pivot(p['spine'], 'chest', (0, -.25, -.02))
    _part(p['chest'], _ellipsoid('chest-geo', (.13, .16, .15), DARK))
    p['neck'] = _pivot(p['chest'], 'neck', (0, -.12, .0), (0, -25, 0))   # head held low
    _part(p['neck'], _ellipsoid('neck-geo', (.06, .12, .06), DARK), (0, -.07, 0))
    p['head'] = _pivot(p['neck'], 'head', (0, -.16, -.02), (0, 15, 0))
    _part(p['head'], _ellipsoid('skull-geo', (.075, .1, .07), DARK), (0, -.04, 0))
    _part(p['head'], _ellipsoid('muzzle-geo', (.045, .09, .04), DARK), (0, -.15, -.02))
    for side, sx in (('L', -1), ('R', 1)):
        ear = p[f'ear_{side}'] = _pivot(p['head'], f'ear_{side}', (sx*.045, 0, .05), (0, -25, sx*12))
        _part(ear, _cone('ear-geo', .025, .07, DARK))
    p['jaw'] = _pivot(p['head'], 'jaw', (0, -.08, -.05))
    _part(p['jaw'], _ellipsoid('jaw-geo', (.04, .1, .022), DARK), (0, -.07, 0))
    for sx in (-1, 1):
        _part(p['jaw'], _cone('fang', .009, .03, BONE), (sx*.025, -.14, .02))
    # The creature is empty-mouthed. Keep only the invisible compatibility
    # pivot so existing animation/model contracts can still bind the bone.
    p['sign'] = _pivot(p['head'], 'sign', (0, -.2, -.04))
    for leg, (x, y, parent) in {'FL': (-.08, -.05, 'chest'), 'FR': (.08, -.05, 'chest'),
                                'BL': (-.08, .22, 'spine'), 'BR': (.08, .22, 'spine')}.items():
        up = p[f'leg_{leg}_upper'] = _pivot(p[parent], f'leg_{leg}_upper', (x, y, -.08))
        _part(up, _ellipsoid('thigh-geo', (.035, .045, .14), DARK), (0, 0, -.12))
        low = p[f'leg_{leg}_lower'] = _pivot(up, f'leg_{leg}_lower', (0, 0, -.25))
        _part(low, _ellipsoid('shin-geo', (.02, .025, .13), DARK), (0, 0, -.11))
    p['tail_0'] = _pivot(p['spine'], 'tail_0', (0, .24, .05), (0, 50, 0))       # curls upward
    _part(p['tail_0'], _ellipsoid('tail-geo', (.02, .16, .02), DARK), (0, .14, 0))
    p['tail_1'] = _pivot(p['tail_0'], 'tail_1', (0, .28, 0), (0, 40, 0))
    _part(p['tail_1'], _ellipsoid('tail2-geo', (.015, .12, .015), DARK), (0, .1, 0))
    p['pivot_attack'] = _pivot(p['head'], 'pivot_attack', (0, -.36, -.04))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .36))
    return p


def _flower_head(parent, p, count, radius, petal, teeth):
    _part(parent, _ellipsoid('core-geo', (radius, radius, radius*.7), DARK))
    for i in range(count):
        petal_node = p[f'petal_{i}'] = _pivot(parent, f'petal_{i}', (0, 0, 0), (0, 0, i*360/count))
        _part(petal_node, _ellipsoid('petal-geo', petal, SOFT), (0, petal[1]+radius*.8, 0))
        if teeth:                                   # serrated rim (observed on the boss as a white dotted edge)
            for k in range(3):
                _part(petal_node, _cone('rim-tooth', petal[0]*.18, petal[0]*.5, BONE),
                      (petal[0]*.8, radius*.8+petal[1]*(.6+k*.5), 0), (0, 0, -90))
    p['jaw'] = _pivot(parent, 'jaw', (0, 0, radius*.6))
    for i in range(8):
        ang = math.radians(i*45)
        _part(p['jaw'], _cone('tooth', radius*.14, radius*.5, BONE),
              (radius*.6*math.cos(ang), radius*.6*math.sin(ang), 0))


def _flower_man(root):
    """flower_man: thin stick-figure body with a star-shaped flower head, arms hanging. ~1.6 m."""
    p = {'root': root}
    p['pelvis'] = _pivot(root, 'pelvis', (0, 0, .8))
    _part(p['pelvis'], _ellipsoid('hip-geo', (.09, .07, .07), DARK))
    p['spine'] = _pivot(p['pelvis'], 'spine', (0, 0, .05))
    _part(p['spine'], _ellipsoid('torso-geo', (.075, .06, .27), DARK), (0, 0, .25))
    p['neck'] = _pivot(p['spine'], 'neck', (0, 0, .52))
    _part(p['neck'], _ellipsoid('neck-geo', (.03, .03, .07), DARK), (0, 0, .06))
    p['head'] = _pivot(p['neck'], 'head', (0, -.02, .2), (0, 75, 0))     # bloom faces forward (-Y)
    _flower_head(p['head'], p, 6, .07, (.045, .1, .018), False)
    p['pivot_attack'] = _pivot(p['spine'], 'pivot_attack', (0, -.35, .35))
    for side, sx in (('L', -1), ('R', 1)):
        arm = p[f'arm_{side}_upper'] = _pivot(p['spine'], f'arm_{side}_upper', (sx*.1, 0, .48), (0, 0, sx*-6))
        _part(arm, _ellipsoid('arm-geo', (.022, .022, .15), DARK), (0, 0, -.14))
        fore = p[f'arm_{side}_lower'] = _pivot(arm, f'arm_{side}_lower', (0, 0, -.29))
        _part(fore, _ellipsoid('forearm-geo', (.018, .018, .15), DARK), (0, 0, -.14))
        leg = p[f'leg_{side}_upper'] = _pivot(p['pelvis'], f'leg_{side}_upper', (sx*.06, 0, -.03))
        _part(leg, _ellipsoid('thigh-geo', (.028, .028, .2), DARK), (0, 0, -.19))
        shin = p[f'leg_{side}_lower'] = _pivot(leg, f'leg_{side}_lower', (0, 0, -.38))
        _part(shin, _ellipsoid('shin-geo', (.022, .022, .2), DARK), (0, 0, -.19))
        _part(shin, _ellipsoid('foot-geo', (.03, .06, .02), DARK), (0, -.03, -.38))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .85))
    return p


def _big_flower(root):
    """big_flower: bow legs, small body with eyes, two crescent leaves, continuous stem, 5-petal pinwheel."""
    p = {'root': root}
    for side, sx in (('L', -1), ('R', 1)):
        up = p[f'leg_{side}_upper'] = _pivot(root, f'leg_{side}_upper', (sx*.18, 0, 1.15), (0, 0, sx*35))
        _part(up, _ellipsoid('thigh-geo', (.14, .14, .32), DARK), (0, 0, -.3))
        lo = p[f'leg_{side}_lower'] = _pivot(up, f'leg_{side}_lower', (0, 0, -.6), (0, 0, sx*-55))
        _part(lo, _ellipsoid('shin-geo', (.1, .1, .3), DARK), (0, 0, -.28))
    p['body'] = _pivot(root, 'body', (0, 0, 1.3))
    _part(p['body'], _ellipsoid('body-geo', (.28, .22, .26), DARK))
    for sx in (-1, 1):
        _part(p['body'], _ellipsoid('eye-geo', (.03, .012, .028), BONE), (sx*.075, -.2, .06))
    for side, sx in (('L', -1), ('R', 1)):
        leaf = p[f'leaf_{side}'] = _pivot(p['body'], f'leaf_{side}', (sx*.15, 0, 0), (0, 0, sx*-75))
        _part(leaf, _ellipsoid('leaf-geo', (.4, .8, .05), SOFT), (0, .75, .15), (0, 20, 0))
    p['stem_0'] = _pivot(p['body'], 'stem_0', (0, 0, .15))
    _part(p['stem_0'], _ellipsoid('stem0-geo', (.15, .15, .35), DARK), (0, 0, .3))
    p['stem_1'] = _pivot(p['stem_0'], 'stem_1', (0, -.02, .5))
    _part(p['stem_1'], _ellipsoid('stem1-geo', (.13, .13, .33), DARK), (0, 0, .28))
    p['stem_2'] = _pivot(p['stem_1'], 'stem_2', (0, -.08, .5))
    _part(p['stem_2'], _ellipsoid('stem2-geo', (.11, .11, .3), DARK), (0, 0, .25))
    p['head'] = _pivot(p['stem_2'], 'head', (0, -.1, .45), (0, 90, 0))
    _flower_head(p['head'], p, 5, .26, (.22, .45, .05), True)
    p['pivot_attack'] = _pivot(p['head'], 'pivot_attack', (0, 0, .6))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, 1.6))
    return p


def _bat(root):
    p = {'root': root}
    p['body'] = _pivot(root, 'body', (0, 0, .4))
    _part(p['body'], _ellipsoid('torso-geo', (.11, .1, .17), DARK))
    p['head'] = _pivot(p['body'], 'head', (0, -.02, .19))
    _part(p['head'], _ellipsoid('head-geo', (.08, .08, .07), DARK))
    for side, sx in (('L', -1), ('R', 1)):
        ear = p[f'ear_{side}'] = _pivot(p['head'], f'ear_{side}', (sx*.045, 0, .05), (0, 0, sx*-14))
        _part(ear, _cone('ear-geo', .025, .09, DARK))
        arm = p[f'wing_{side}_arm'] = _pivot(p['body'], f'wing_{side}_arm', (sx*.09, 0, .1), (0, 0, sx*-10))
        _part(arm, _ellipsoid('membrane-geo', (.2, .012, .14), SOFT), (sx*.2, 0, -.05))
        hand = p[f'wing_{side}_hand'] = _pivot(arm, f'wing_{side}_hand', (sx*.38, 0, 0), (0, 0, sx*-15))
        _part(hand, _ellipsoid('membrane-tip-geo', (.22, .01, .16), SOFT), (sx*.2, 0, -.08))
        leg = p[f'leg_{side}'] = _pivot(p['body'], f'leg_{side}', (sx*.04, 0, -.15))
        _part(leg, _ellipsoid('leg-geo', (.02, .02, .09), DARK), (0, 0, -.08))
    p['jaw'] = _pivot(p['head'], 'jaw', (0, -.07, -.03))
    for sx in (-1, 1):
        _part(p['jaw'], _cone('fang', .01, .04, BONE), (sx*.02, 0, 0), (0, 180, 0))
    p['tail'] = _pivot(p['body'], 'tail', (0, .03, -.17), (0, -20, 0))
    _part(p['tail'], _ellipsoid('tail-geo', (.03, .03, .12), DARK), (0, 0, -.1))
    p['pivot_attack'] = _pivot(p['head'], 'pivot_attack', (0, -.1, 0))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .4))
    return p


def _mushroom(root):
    """mushroom_hopper: spotted dome cap wider than a stocky body, short bow legs, stubby arms. ~0.95 m."""
    p = {'root': root}
    p['pelvis'] = _pivot(root, 'pelvis', (0, 0, .32))
    p['body'] = _pivot(p['pelvis'], 'body', (0, 0, .08))
    _part(p['body'], _ellipsoid('trunk-geo', (.17, .14, .2), DARK), (0, 0, .1))
    p['head'] = _pivot(p['body'], 'head', (0, 0, .22))
    _part(p['head'], _ellipsoid('cap-geo', (.3, .27, .2), SOFT), (0, 0, .12))
    for i in range(7):
        a = math.radians(i * 51)
        _part(p['head'], _ellipsoid('spot-geo', (.035, .035, .012), PALE),
              (.2*math.cos(a), .18*math.sin(a) - .02, .22), (0, 0, 0))
    p['jaw'] = _pivot(p['head'], 'jaw', (0, -.13, -.02))
    for side, sx in (('L', -1), ('R', 1)):
        arm = p[f'arm_{side}'] = _pivot(p['body'], f'arm_{side}', (sx*.15, 0, .16), (0, 0, sx*-15))
        _part(arm, _ellipsoid('arm-geo', (.04, .04, .1), DARK), (0, 0, -.1))
        up = p[f'leg_{side}_upper'] = _pivot(p['pelvis'], f'leg_{side}_upper', (sx*.08, 0, .02), (0, 0, sx*25))
        _part(up, _ellipsoid('thigh-geo', (.05, .05, .1), DARK), (0, 0, -.08))
        lo = p[f'leg_{side}_lower'] = _pivot(up, f'leg_{side}_lower', (0, 0, -.17), (0, 0, sx*-40))
        _part(lo, _ellipsoid('shin-geo', (.04, .05, .09), DARK), (0, -.02, -.08))
    p['pivot_attack'] = _pivot(p['head'], 'pivot_attack', (0, -.3, 0))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .45))
    return p


def _snake(root):
    """mountain_snake: S-wave body along the ground (+Y behind), raised neck and head facing -Y. ~1.1 m."""
    p = {'root': root}
    p['body_0'] = _pivot(root, 'body_0', (0, -.4, .05))
    _part(p['body_0'], _ellipsoid('seg0-geo', (.05, .14, .045), DARK), (.05, .12, 0), (-25, 0, 0))
    p['body_1'] = _pivot(p['body_0'], 'body_1', (.1, .22, 0))
    _part(p['body_1'], _ellipsoid('seg1-geo', (.05, .15, .045), DARK), (-.05, .12, 0), (35, 0, 0))
    p['body_2'] = _pivot(p['body_1'], 'body_2', (-.18, .25, 0))
    _part(p['body_2'], _ellipsoid('seg2-geo', (.045, .14, .04), DARK), (.05, .12, 0), (-30, 0, 0))
    p['tail'] = _pivot(p['body_2'], 'tail', (.1, .24, 0))
    _part(p['tail'], _ellipsoid('tail-geo', (.025, .14, .025), DARK), (-.03, .12, 0))
    p['neck'] = _pivot(p['body_0'], 'neck', (0, 0, 0), (0, 70, 0))
    _part(p['neck'], _ellipsoid('neck-geo', (.042, .042, .17), DARK), (0, 0, .15))
    p['head'] = _pivot(p['neck'], 'head', (0, 0, .32), (0, -70, 0))
    _part(p['head'], _ellipsoid('head-geo', (.055, .08, .04), DARK), (0, -.05, 0))
    for sx in (-1, 1):
        _part(p['head'], _ellipsoid('eye-geo', (.01, .01, .01), BONE), (sx*.04, -.07, .02))
    p['jaw'] = _pivot(p['head'], 'jaw', (0, -.06, -.02))
    p['pivot_attack'] = _pivot(p['head'], 'pivot_attack', (0, -.14, 0))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .2))
    return p


def _goblin(root):
    """club_goblin: hunched, round back, bald head with a long pointed nose, spiked club on the right shoulder."""
    p = {'root': root}
    p['pelvis'] = _pivot(root, 'pelvis', (0, .02, .64))
    p['spine'] = _pivot(p['pelvis'], 'spine', (0, 0, .08))
    _part(p['spine'], _ellipsoid('back-geo', (.2, .19, .24), DARK), (0, .06, .15))
    p['chest'] = _pivot(p['spine'], 'chest', (0, .04, .3))
    p['neck'] = _pivot(p['chest'], 'neck', (0, -.08, .12))
    p['head'] = _pivot(p['neck'], 'head', (0, -.08, .1))
    _part(p['head'], _ellipsoid('head-geo', (.1, .11, .1), DARK), (0, 0, .02))
    _part(p['head'], _cone('nose-geo', .035, .19, DARK), (0, -.08, .02), (0, -100, 0))
    _part(p['head'], _ellipsoid('eye-geo', (.018, .01, .014), BONE), (.055, -.07, .06))
    p['jaw'] = _pivot(p['head'], 'jaw', (0, -.06, -.08))
    for side, sx in (('L', -1), ('R', 1)):
        up = p[f'arm_{side}_upper'] = _pivot(p['chest'], f'arm_{side}_upper', (sx*.2, 0, 0))
        _part(up, _ellipsoid('arm-geo', (.045, .045, .13), DARK), (0, 0, -.12))
        lo = p[f'arm_{side}_lower'] = _pivot(up, f'arm_{side}_lower', (0, 0, -.24))
        _part(lo, _ellipsoid('forearm-geo', (.04, .04, .11), DARK), (0, 0, -.1))
        lu = p[f'leg_{side}_upper'] = _pivot(p['pelvis'], f'leg_{side}_upper', (sx*.1, 0, 0), (0, 0, sx*15))
        _part(lu, _ellipsoid('thigh-geo', (.06, .06, .16), DARK), (0, 0, -.15))
        ll = p[f'leg_{side}_lower'] = _pivot(lu, f'leg_{side}_lower', (0, 0, -.3), (0, 0, sx*-20))
        _part(ll, _ellipsoid('shin-geo', (.05, .05, .15), DARK), (0, 0, -.14))
    p['club'] = _pivot(p['arm_R_lower'], 'club', (0, -.05, -.2), (0, 160, 0))
    _part(p['club'], _ellipsoid('club-geo', (.06, .06, .34), PALE), (0, 0, .32))
    for i in range(8):
        a = math.radians(i*45)
        _part(p['club'], _cone('spike', .015, .06, DARK), (.06*math.cos(a), .06*math.sin(a), .45 + .08*(i % 2)),
              (math.degrees(a)+90, 0, -90))
    p['pivot_attack'] = _pivot(p['club'], 'pivot_attack', (0, 0, .66))
    p['pivot_hitbox'] = _pivot(root, 'pivot_hitbox', (0, 0, .75))
    return p


BUILDERS = {'flower_hopper': _flower, 'quadruped_wolf': _wolf, 'cave_bat': _bat, 'flower_man': _flower_man,
            'big_flower': _big_flower, 'mushroom_hopper': _mushroom, 'mountain_snake': _snake, 'club_goblin': _goblin}


def _zombie(root):
    p=_goblin(root)
    p.pop('club').removeNode()
    p['pivot_attack']=_pivot(p['arm_R_lower'],'pivot_attack',(0,-.2,-.15))
    root.setScale(1.27)
    return p


BUILDERS['intro_zombie']=_zombie


def _aureole_keeper(root):
    obsidian = (.05, .05, .055, 1.)   # black / grey / crimson project palette
    brass = (.46, .46, .47, 1.)       # grey metal (was brass)
    light = (.80, .04, .07, 1.)       # crimson glow (was cyan)
    body = _pivot(root, 'body', (0., 0., 2.))
    head = _pivot(body, 'head', (0., -.09, 1.74))
    outer_halo = _pivot(root, 'outer_halo', (0., .66, 3.64))
    inner_halo = _pivot(root, 'inner_halo', (0., .61, 3.64))
    for halo, radius, tint in ((outer_halo, 1.82, brass), (inner_halo, 1.31, light)):
        for sector in range(18):
            angle = math.tau * sector / 18
            _part(halo, _ellipsoid('halo-piece', (.26, .07, .08), tint, seg=10, ring=6),
                  (math.cos(angle)*radius, 0., math.sin(angle)*radius), (0., 0., -math.degrees(angle)))
    _part(body, _ellipsoid('hanging-robes', (.72, .55, 1.55), obsidian), (0., 0., -.18))
    _part(body, _ellipsoid('chest', (1.04, .54, .64), obsidian), (0., 0., .96))
    _part(body, _ellipsoid('heart', (.25, .12, .33), light), (0., -.54, .96))
    _part(head, _ellipsoid('mask', (.34, .22, .50), brass))
    _part(head, _ellipsoid('visor', (.18, .07, .05), light), (0., -.22, .08))
    pivots = {part.getName(): part for part in (root, body, head, outer_halo, inner_halo)}
    for side, sign in (('L', -1), ('R', 1)):
        arm = _pivot(body, f'arm_{side}', (sign*.98, 0., 1.13))
        fist = _pivot(arm, f'fist_{side}', (sign*.7, -.08, -.63))
        _part(arm, _ellipsoid('shoulder', (.54, .42, .33), obsidian))
        _part(fist, _ellipsoid('gauntlet', (.33, .24, .65), brass))
        _part(fist, _ellipsoid('gauntlet-light', (.09, .07, .26), light), (0., -.23, 0.))
        pivots.update({part.getName(): part for part in (arm, fist)})
    pivots['pivot_attack'] = _pivot(body, 'pivot_attack', (0., -.69, .96))
    pivots['pivot_hitbox'] = _pivot(body, 'pivot_hitbox', (0., 0., -.52))
    return pivots


BUILDERS[AUREOLE_KEEPER] = _aureole_keeper


def _ash_runner(root):
    crimson = (.65, .025, .065, 1.)
    body = _pivot(root, 'body', (0, .03, .34))
    visor = _pivot(body, 'visor', (0, -.28, .09))
    crest = _pivot(body, 'crest', (.11, .15, .16), (0, -29, 0))
    _part(body, _ellipsoid('runner-shell', (.28, .41, .23), DARK))
    _part(body, _ellipsoid('shoulder-plating', (.24, .20, .14), PALE), (0, -.13, .095))
    _part(visor, _ellipsoid('mask', (.22, .16, .12), SOFT))
    _part(visor, _ellipsoid('crimson-slit', (.145, .05, .026), crimson), (0, -.137, .015))
    _part(crest, _cone('single-crest', .09, .36, BONE, seg=4))
    pivots = {part.getName(): part for part in (root, body, visor, crest)}
    for side, sign in (('L', -1), ('R', 1)):
        leg = _pivot(body, f'leg_{side}', (sign*.21, .16, -.16))
        _part(leg, _ellipsoid('folded-leg', (.13, .22, .12), SOFT))
        _part(leg, _ellipsoid('runner-foot', (.11, .20, .08), PALE), (0, -.10, -.094))
        pivots[leg.getName()] = leg
    pivots['pivot_attack'] = _pivot(visor, 'pivot_attack', (0, -.13, 0))
    pivots['pivot_hitbox'] = _pivot(body, 'pivot_hitbox')
    return pivots


def _canyon_blade(root):
    crimson = (.73, .028, .085, 1.)
    body = _pivot(root, 'body', (0, 0, .93))
    mask = _pivot(body, 'mask', (0, -.41, .31))
    tail = _pivot(body, 'tail', (0, .58, -.23), (0, -93, 0))
    _part(body, _ellipsoid('body-plating', (.55, .58, .69), DARK))
    _part(body, _ellipsoid('breast-plate', (.40, .18, .43), PALE), (0, -.47, -.04))
    _part(body, _ellipsoid('crimson-inlay', (.22, .10, .025), crimson), (0, -.61, -.11))
    _part(mask, _ellipsoid('angular-mask', (.39, .34, .24), SOFT, seg=8, ring=5))
    _part(mask, _ellipsoid('visor-slit', (.245, .075, .036), crimson), (0, -.28, .04))
    _part(tail, _cone('tail-blade', .21, .58, PALE, seg=4))
    pivots = {part.getName(): part for part in (root, body, mask, tail)}
    for side, sign in (('L', -1), ('R', 1)):
        wing = _pivot(body, f'wing_{side}', (sign*.44, .10, .17))
        pivot = _pivot(wing, f'wing-frame-{side}', (0, 0, 0), (0, 0, sign*67))
        _part(pivot, _ellipsoid('wing-brace', (.24, .34, .68), SOFT, seg=8, ring=6), (0, .10, .34))
        for i, length in enumerate((1.15, .91, .67)):
            _part(pivot, _cone(f'wing-blade-{i}', .17, length, PALE if i != 1 else DARK, seg=4),
                  (0, .19 + .30*i, .30), (0, -18 - 6*i, 0))
        pivots[wing.getName()] = wing
    pivots['pivot_attack'] = _pivot(mask, 'pivot_attack', (0, -.31, -.14))
    pivots['pivot_hitbox'] = _pivot(body, 'pivot_hitbox')
    return pivots


BUILDERS.update({VORPAL_RABBIT: _ash_runner, SEOKCHEONHONG: _canyon_blade})


OBSIDIAN = (.06, .06, .06, 1.)
SHALE = (.27, .27, .27, 1.)
STEEL = (.71, .71, .71, 1.)
CRIMSON = (.72, .045, .085, 1.)


def _armored_figure(root, species):
    width, _, height = SIZE[species]
    body = _pivot(root, 'body', (0, 0, height*.54))
    head = _pivot(body, 'head', (0, -.025, height*.285))
    _part(body, _ellipsoid('breastplate', (width*.36, width*.29, height*.26), OBSIDIAN, seg=8, ring=6))
    _part(head, _ellipsoid('visor-helmet', (width*.23, width*.22, height*.13), SHALE, seg=8, ring=6))
    _part(head, _ellipsoid('visor-slit', (width*.16, width*.035, height*.012), CRIMSON),
          (0, -width*.204, height*.015))
    if species in (CULT_BOSS, MINE_BOSS):
        _part(body, _cone('asymmetric-crimson-seam', width*.09, height*.46, CRIMSON, seg=4),
              (-width*.11, -width*.29, -height*.27), (0, 0, -7))
        _part(head, _cone('broken-crown', width*.14, height*.18, STEEL, seg=4), (width*.13, 0, height*.04))
    elif species in (CULT_WARDEN, MINE_SCOUT, CULT_GUARD):
        _part(body, _cone('sentry-lantern', width*.16, height*.17, STEEL, seg=4), (0, -width*.32, -height*.14))
    else:
        for offset in (-.11, 0, .11):
            _part(body, _ellipsoid('gill-rib', (width*.23, width*.043, height*.018), STEEL),
                  (0, -width*.26, height*offset))
    p = {part.getName(): part for part in (root, body, head)}
    for side, sign in (('L', -1), ('R', 1)):
        arm = _pivot(body, f'arm_{side}', (sign*width*.34, 0, height*.13))
        leg = _pivot(root, f'leg_{side}', (sign*width*.205, .035, height*.34))
        cuff = width*(.18 if species == CULT_BOSS and side == 'R' else .13)
        _part(arm, _ellipsoid('shoulder', (width*.21, width*.18, height*.08), STEEL, seg=8, ring=6))
        _part(arm, _ellipsoid('armour-cuff', (cuff, width*.13, height*.17), SHALE),
              (sign*width*.06, 0, -height*.15))
        _part(leg, _ellipsoid('greave', (width*.12, width*.19, height*.18), SHALE), (0, -.055, -height*.17))
        p.update({part.getName(): part for part in (arm, leg)})
    p['pivot_attack'] = _pivot(body, 'pivot_attack', (0, -width*.54, height*.065))
    p['pivot_hitbox'] = _pivot(body, 'pivot_hitbox')
    return p


def _lake_swimmer(root, species):
    width, depth, height = SIZE[species]
    body = _pivot(root, 'body', (0, 0, height*.40))
    head = _pivot(body, 'head', (0, -depth*.25, height*.11))
    tail = _pivot(body, 'tail', (0, depth*.2, -height*.08))
    _part(body, _ellipsoid('keel', (width*.23, depth*.43, height*.23), OBSIDIAN))
    _part(head, _ellipsoid('porcelain-visor', (width*.17, depth*.16, height*.16), STEEL, seg=10))
    _part(head, _ellipsoid('crimson-slit', (width*.12, depth*.034, height*.023), CRIMSON), (0, -depth*.14, 0))
    _part(tail, _ellipsoid('streamlined-tail', (width*.115, depth*.46, height*.086), SHALE), (0, depth*.28, 0))
    p = {part.getName(): part for part in (root, body, head, tail)}
    if species == LAKE_MERMAID_QUEEN:
        for side in (-1, 0, 1):
            _part(head, _cone('crest-tooth', width*.085, height*.28, STEEL, seg=4),
                  (side*width*.12, depth*.13, height*.077), (0, -30, side*18))
    elif species == LAKE_MORAY:
        _part(head, _ellipsoid('crescent-jaw', (width*.22, depth*.18, height*.117), SHALE, seg=9),
              (0, -depth*.15, -.19))
        _part(head, _ellipsoid('crimson-throat', (width*.16, depth*.064, height*.042), CRIMSON),
              (0, -depth*.26, -.08))
        for i in range(4):
            _part(tail, _ellipsoid('stone-tail-segment', (width*(.145 - i*.019), depth*.099, height*.1),
                                   STEEL if i % 2 == 0 else SHALE),
                  (math.sin(i*.75)*width*.22, depth*(.13 + .14*i), height*.05*i))
    for side, sign in (('L', -1), ('R', 1)):
        fin = _pivot(body, f'fin_{side}', (sign*width*.18, 0, 0), (0, 14, sign*62))
        _part(fin, _cone('coasting-fin', width*.18, width*.44, STEEL, seg=5))
        p[fin.getName()] = fin
    p['pivot_attack'] = _pivot(head, 'pivot_attack', (0, -depth*.20, 0))
    p['pivot_hitbox'] = _pivot(body, 'pivot_hitbox')
    return p


def _lake_runner(root, species):
    width, depth, height = SIZE[species]
    body = _pivot(root, 'body', (0, 0, height*.43))
    head = _pivot(body, 'head', (0, -depth*.32, height*.10))
    tail = _pivot(body, 'tail', (0, depth*.32, height*.06))
    _part(body, _ellipsoid('runner-carapace', (width*.34, depth*.45, height*.23), OBSIDIAN))
    _part(head, _ellipsoid('forward-mask', (width*.22, depth*.19, height*.16), SHALE, seg=8, ring=6))
    _part(head, _ellipsoid('red-notch', (width*.13, depth*.038, height*.028), CRIMSON), (0, -depth*.17, 0))
    _part(tail, _cone('tail-vane', width*.11, depth*.24, SHALE, seg=4), (0, 0, 0), (0, -59, 0))
    p = {part.getName(): part for part in (root, body, head, tail)}
    if species in (LAKE_AMMONITE, MINE_ROLLER):
        shell_segments = 8 if species == MINE_ROLLER else 14
        _part(body, _ellipsoid('rolled-shell', (width*.30, depth*.28, height*.36), STEEL, seg=shell_segments),
              (0, depth*.13, height*.20))
        for side in (-1, 1):
            for index in range(8):
                theta = index*.71
                radius = (.08 + .021*index) * height
                _part(body, _ellipsoid('spiral-rib', (.045, .052, .052), SHALE),
                      (side*width*.282, depth*.13 + radius*math.cos(theta), height*.20 + radius*math.sin(theta)))
    else:
        _part(body, _ellipsoid('runner-ridge', (width*.15, depth*.38, height*.12), STEEL), (0, 0, height*.2))
    for leg, side in (('front', 1), ('hind', -1)):
        for name, sign in (('L', -1), ('R', 1)):
            foot = _pivot(body, f'{leg}_{name}', (sign*width*.28, -side*depth*.22, -height*.11))
            _part(foot, _ellipsoid('jointed-pad', (width*.13, depth*.13, height*.17), SHALE), (0, -.015, -height*.13))
            p[foot.getName()] = foot
    p['pivot_attack'] = _pivot(head, 'pivot_attack', (0, -depth*.22, 0))
    p['pivot_hitbox'] = _pivot(body, 'pivot_hitbox')
    return p


def _stone_wraith(root, species):
    width, depth, height = SIZE[species]
    body = _pivot(root, 'body', (0, 0, height*.55))
    head = _pivot(body, 'head', (0, -depth*.22, height*.23))
    tail = _pivot(body, 'tail', (0, 0, -.10), (0, 180, 0))
    _part(body, _ellipsoid('shroud', (width*.31, depth*.42, height*.38), OBSIDIAN, seg=7, ring=6))
    _part(head, _ellipsoid('floating-visor', (width*.25, depth*.19, height*.17), STEEL, seg=7, ring=5))
    _part(head, _ellipsoid('visor-light', (width*.15, .028, .023), CRIMSON), (0, -depth*.17, 0))
    _part(tail, _cone('tattered-tip', width*.21, height*.44, SHALE, seg=4))
    p = {part.getName(): part for part in (root, body, head, tail)}
    for side, sign in (('L', -1), ('R', 1)):
        strip = _pivot(body, f'fin_{side}', (sign*width*.3, 0, -.13), (0, 140, -sign*22))
        _part(strip, _cone('edge-fold', width*.11, height*.44, SHALE, seg=4))
        p[strip.getName()] = strip
    p['pivot_attack'] = _pivot(head, 'pivot_attack', (0, -.15, 0))
    p['pivot_hitbox'] = _pivot(body, 'pivot_hitbox')
    return p


BUILDERS.update({CULT_WARDEN: lambda root: _armored_figure(root, CULT_WARDEN),
                 CULT_BOSS: lambda root: _armored_figure(root, CULT_BOSS),
                 LAKE_FISHMAN: lambda root: _armored_figure(root, LAKE_FISHMAN),
                 LAKE_MERMAID: lambda root: _lake_swimmer(root, LAKE_MERMAID),
                 LAKE_MERMAID_QUEEN: lambda root: _lake_swimmer(root, LAKE_MERMAID_QUEEN),
                 LAKE_MORAY: lambda root: _lake_swimmer(root, LAKE_MORAY),
                 LAKE_AMMONITE: lambda root: _lake_runner(root, LAKE_AMMONITE),
                 LAKE_JUMP_DOG: lambda root: _lake_runner(root, LAKE_JUMP_DOG),
                 CULT_GUARD: lambda root: _armored_figure(root, CULT_GUARD),
                 CULT_WRAITH: lambda root: _stone_wraith(root, CULT_WRAITH),
                 MINE_SCOUT: lambda root: _armored_figure(root, MINE_SCOUT),
                 MINE_ROLLER: lambda root: _lake_runner(root, MINE_ROLLER),
                 MINE_WRAITH: lambda root: _stone_wraith(root, MINE_WRAITH),
                 MINE_BOSS: lambda root: _armored_figure(root, MINE_BOSS)})


class MonsterVisual:
    """Wraps either an Actor (GLB actions) or the procedural pivots."""

    def __init__(self, game, species, parent, asset_dir=ASSET_DIR):
        self.species = species
        self.node = parent.attachNewNode(f'monster-visual-{species}')
        self.actor = None
        self.pivots = {}
        self.base = {}
        self.anim = None
        self.anim_time = 0.
        path = Path(asset_dir) / f'{species}.glb'
        if path.exists():
            try:
                from direct.actor.Actor import Actor
                actor = Actor(Filename.fromOsSpecific(str(path)))
                if not actor.isEmpty():
                    actor.reparentTo(self.node)
                    self.actor = actor
                    self.available = set(actor.getAnimNames())
            except Exception as error:          # broken export must not break gameplay
                self.load_error = repr(error)
        if self.actor is None:
            # facing rotates self.node; the 'root' pivot underneath is posed by the animation
            self.pivots = BUILDERS[species](self.node.attachNewNode('root'))
            self.base = {k: (v.getPos(), v.getHpr()) for k, v in self.pivots.items()}
        self.source = 'glb' if self.actor is not None else 'procedural_fallback'

    def play(self, anim, loop=True, restart=False):
        if anim == self.anim and not restart:
            return
        self.anim, self.anim_time = anim, 0.
        if self.actor is not None and anim in getattr(self, 'available', ()):
            (self.actor.loop if loop else self.actor.play)(anim)

    def destroy(self):
        """Release the Actor's anim controls / part bundles now (not at GC time) and drop the nodes."""
        if self.actor is not None:
            self.actor.cleanup()
            self.actor = None
        self.pivots, self.base = {}, {}
        if not self.node.isEmpty():
            self.node.removeNode()

    def face(self, direction):
        if direction is not None and (abs(direction[0]) + abs(direction[1])) > 1e-6:
            self.node.setH(180.0 - math.degrees(math.atan2(direction[0], direction[1])))

    def attack_origin(self):
        """Return the animated muzzle pivot when exported, otherwise the visual root."""
        if self.actor is not None:
            try:
                joint=self.actor.exposeJoint(None, 'modelRoot', 'pivot_attack')
                if not joint.isEmpty():return joint
            except Exception:
                pass
        pivot=self.node.find('**/pivot_attack')
        return self.node if pivot.isEmpty() else pivot

    def update(self, dt):
        self.anim_time += dt
        if self.actor is None:
            procedural_pose(self.species, self.anim or 'Idle', self.anim_time, self.pivots, self.base)


def procedural_pose(species, anim, t, p, base):
    for name, (pos, hpr) in base.items():
        p[name].setPos(pos)
        p[name].setHpr(hpr)

    def turn(name, h=0., pitch=0., r=0.):
        if name in p:
            b = base[name][1]
            p[name].setHpr(b[0]+h, b[1]+pitch, b[2]+r)

    if species in (CULT_WARDEN, CULT_BOSS, CULT_GUARD, LAKE_FISHMAN, MINE_SCOUT, MINE_BOSS):
        stride = math.sin(t*9.)*24 if anim == 'Move' else 0.
        for side, sign in (('L', -1), ('R', 1)):
            turn(f'leg_{side}', pitch=sign*stride)
            turn(f'arm_{side}', pitch=-sign*stride*.6)
        if anim == 'Windup':
            lift = min(t/.36, 1.)
            turn('body', pitch=-18*lift)
            turn('arm_R', pitch=-108*lift)
        elif anim == 'Attack':
            swing = min(t/.27, 1.)
            turn('body', pitch=26*swing)
            turn('arm_R', pitch=-95+158*swing, r=-12)
        elif anim == 'Hit':
            turn('head', pitch=-15*(1.-min(t/.17, 1.)))
        elif anim == 'Death':
            fall = min(t/.45, 1.)
            turn('body', r=78*fall)
            p['body'].setZ(base['body'][0].z*(1.-.67*fall))
            for side in ('L', 'R'):
                turn(f'leg_{side}', pitch=70*fall)
    elif species in (LAKE_MERMAID, LAKE_MERMAID_QUEEN, LAKE_MORAY, CULT_WRAITH, MINE_WRAITH):
        sway = math.sin(t*6.)
        turn('tail', h=sway*28)
        turn('fin_L', r=sway*18)
        turn('fin_R', r=-sway*18)
        if anim in ('Windup', 'Attack'):
            tuck = -27 if anim == 'Windup' else 34
            turn('head', pitch=tuck)
            turn('fin_L', r=-tuck)
            turn('fin_R', r=tuck)
        elif anim == 'Death':
            turn('body', r=68*min(t/.45, 1.))
    elif species in (LAKE_JUMP_DOG, LAKE_AMMONITE, MINE_ROLLER):
        stride = math.sin(t*15.)*31 if anim in ('Move', 'Attack') else 0.
        for leg, sign in (('front_L', 1), ('front_R', -1), ('hind_L', -1), ('hind_R', 1)):
            turn(leg, pitch=sign*stride)
        if anim == 'Windup':
            p['body'].setZ(base['body'][0].z*(1.-.3*min(t/.45, 1.)))
            turn('head', pitch=-22)
        elif anim == 'Attack':
            turn('body', pitch=-20)
        elif anim == 'Death':
            turn('body', r=70*min(t/.35, 1.))
    elif species == VORPAL_RABBIT:
        stride = math.sin(t*21) * 29 if anim in ('Move', 'Attack') else 0.
        turn('leg_L', pitch=stride)
        turn('leg_R', pitch=-stride)
        if anim == 'Windup':
            crouch = min(t/.5, 1.)
            p['body'].setZ(base['body'][0].z - .14*crouch)
            turn('visor', pitch=-22*crouch)
        elif anim == 'Attack':
            turn('body', pitch=-19)
        elif anim == 'Death':
            turn('body', r=80*min(t/.26, 1.))
    elif species == SEOKCHEONHONG:
        flap = math.sin(t*(13 if anim == 'Attack' else 7))*21
        if anim == 'Windup':
            flap = 31*min(t/.5, 1.)
            turn('mask', pitch=-15)
        elif anim == 'Death':
            fall = min(t/.6, 1.)
            flap = -49*fall
            turn('body', pitch=57*fall)
        turn('wing_L', r=flap)
        turn('wing_R', r=-flap)
        turn('tail', pitch=flap*.35)
    elif species == AUREOLE_KEEPER:
        turn('outer_halo', r=(t*23) % 360)
        turn('inner_halo', r=(-t*35) % 360)
        if anim == 'Windup':
            lift = min(t/.76, 1.)
            turn('arm_L', r=-34*lift)
            turn('arm_R', r=34*lift)
            turn('body', pitch=-12*lift)
        elif anim == 'Attack':
            recoil = 1. - min(t/.48, 1.)
            turn('arm_L', pitch=38*recoil, r=18*recoil)
            turn('arm_R', pitch=38*recoil, r=-18*recoil)
            turn('body', pitch=15*recoil)
        elif anim == 'Death':
            fall = min(t/1.15, 1.)
            turn('body', pitch=-72*fall)
            turn('outer_halo', pitch=80*fall, r=34*fall)
            turn('inner_halo', pitch=-58*fall, r=-57*fall)
            p['body'].setZ(base['body'][0].z-1.6*fall)
    elif species == 'flower_hopper':
        sway = math.sin(t*4)*6
        turn('stem', r=sway)
        if anim == 'Move':
            k = math.sin(min(t/.45, 1)*math.pi)
            turn('leaf_L', r=-25*k); turn('leaf_R', r=25*k)
            turn('root_L', pitch=-30*k); turn('root_R', pitch=-30*k)
        elif anim == 'Windup':
            turn('head', pitch=-35)
            for i in range(6):
                turn(f'petal_{i}', pitch=-15)
        elif anim == 'Attack':
            turn('stem', pitch=40); turn('head', pitch=25)
            p['jaw'].setScale(1.4)
        if anim != 'Attack':
            p['jaw'].setScale(1)
    elif species == 'quadruped_wolf':
        gait = math.sin(t*12) if anim == 'Move' else 0.
        for leg, sign in (('FL', 1), ('BR', 1), ('FR', -1), ('BL', -1)):
            turn(f'leg_{leg}_upper', pitch=32*gait*sign)
            turn(f'leg_{leg}_lower', pitch=-18*max(0., gait*sign))
        turn('tail_0', r=math.sin(t*5)*12)
        if anim == 'Windup':
            p['spine'].setZ(base['spine'][0].z-.08); turn('head', pitch=-15)
        elif anim == 'Attack':
            turn('neck', pitch=-25); turn('jaw', pitch=-35)
    elif species == 'cave_bat':
        speed = {'Move': 16, 'Idle': 11, 'Windup': 6, 'Hit': 4}.get(anim, 11)
        flap = math.sin(t*speed)
        if anim == 'Attack':
            flap = -.9                                   # wings swept back during the dive
        elif anim == 'Windup':
            flap = .9
        for side, sx in (('L', -1), ('R', 1)):
            turn(f'wing_{side}_arm', r=sx*-45*flap)
            turn(f'wing_{side}_hand', r=sx*-30*flap)
        p['body'].setZ(base['body'][0].z+.05*flap)
        if anim == 'Attack':
            turn('jaw', pitch=30)
    elif species == 'flower_man':
        walk = math.sin(t*7) if anim == 'Move' else 0.
        for side, sign in (('L', 1), ('R', -1)):
            turn(f'leg_{side}_upper', pitch=28*walk*sign)
            turn(f'leg_{side}_lower', pitch=-20*max(0., -walk*sign))
            turn(f'arm_{side}_upper', pitch=-18*walk*sign)
        turn('head', r=math.sin(t*2.5)*5)
        if anim == 'Windup':
            turn('arm_L_upper', pitch=-70); turn('arm_R_upper', pitch=-70); turn('spine', pitch=-8)
        elif anim == 'Attack':
            turn('arm_L_upper', pitch=55); turn('arm_R_upper', pitch=55); turn('spine', pitch=15)
    elif species == 'big_flower':
        turn('stem_1', r=math.sin(t*1.5)*3)
        turn('leaf_L', r=math.sin(t*1.2)*5); turn('leaf_R', r=-math.sin(t*1.2)*5)
        if anim == 'Move':
            step = math.sin(t*4)
            turn('leg_L_upper', pitch=20*step); turn('leg_R_upper', pitch=-20*step)
        elif anim == 'Windup':
            turn('stem_0', pitch=-12); turn('stem_1', pitch=-18); turn('head', pitch=-20)
        elif anim == 'Attack':                       # head swung down to the ground in front (3:46.4)
            turn('stem_0', pitch=30); turn('stem_1', pitch=40); turn('stem_2', pitch=30); turn('head', pitch=10)
    elif species == 'mushroom_hopper':
        turn('head', r=math.sin(t*2)*3)
        if anim == 'Move':
            k = math.sin(min(t/.45, 1)*math.pi)
            turn('leg_L_upper', pitch=-25*k); turn('leg_R_upper', pitch=-25*k)
        elif anim == 'Windup':
            turn('body', pitch=-15); turn('head', pitch=-10)
        elif anim == 'Attack':
            turn('body', pitch=25); turn('head', pitch=15)
    elif species == 'mountain_snake':
        wave = 2.5 if anim == 'Move' else 1.
        for i, name in enumerate(('body_0', 'body_1', 'body_2', 'tail')):
            turn(name, h=math.sin(t*4*wave - i*1.2)*12)
        if anim == 'Windup':
            turn('neck', pitch=-25)
        elif anim == 'Attack':
            turn('neck', pitch=40); turn('head', pitch=10)
    elif species in ('club_goblin','intro_zombie'):
        walk = math.sin(t*6) if anim == 'Move' else 0.
        turn('leg_L_upper', pitch=25*walk); turn('leg_R_upper', pitch=-25*walk)
        if anim == 'Windup':
            turn('arm_R_upper', pitch=-110); turn('spine', pitch=-10)
        elif anim == 'Attack':
            turn('arm_R_upper', pitch=20); turn('spine', pitch=20)
    if anim == 'Hit':
        jitter = math.sin(t*60)*6*max(0., 1-t/.3)
        first = RIG[species][1]
        turn(first, r=jitter)
    elif anim == 'Death':
        first = RIG[species][1]
        turn(first, r=min(1., t/.3)*80)


def make_projectile_visual(game, kind, parent):
    """Attach the authored projectile GLB; retain a small fallback if its asset is absent."""
    if kind in ('cult_shard', 'lake_current', 'moray_orb'):
        radii = {'cult_shard': (.15, .82, .17), 'lake_current': (.115, .35, .12), 'moray_orb': (.5, .5, .5)}[kind]
        node = _ellipsoid(kind, radii, CRIMSON if kind == 'cult_shard' else STEEL, seg=8, ring=6)
        node.reparentTo(parent)
        return node
    path = ASSET_DIR / f'{kind}.glb'
    if path.is_file():
        try:
            from direct.actor.Actor import Actor
            actor = Actor(Filename.fromOsSpecific(str(path)))
            if not actor.isEmpty():
                actor.reparentTo(parent)
                names = set(actor.getAnimNames())
                if 'Move' in names:
                    actor.loop('Move')
                elif 'Idle' in names:
                    actor.loop('Idle')
                return actor
        except Exception:
            pass
    node = _ellipsoid(f'{kind}-projectile-fallback', SIZE.get(kind, (.3, .3, .3)), DARK)
    node.reparentTo(parent)
    return node
