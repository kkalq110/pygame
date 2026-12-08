"""NPC visuals: assets/npcs/{npc_id}.glb (Actor with Idle / Talk) or a procedural 3-D fallback.

The fallback is built from the same npcs.rig.parts() description the Blender builder uses: real tube /
ellipsoid volumes (no billboards), grouped under per-bone pivots so Idle / Talk can move chest, head and arm.
"""
from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (Filename, Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat,
                          GeomVertexWriter, NodePath, Vec3)

from . import rig

ASSET_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'npcs'
COLORS = {'ink': (.04, .04, .045, 1), 'eye': (.92, .92, .9, 1), 'cloth': (.13, .13, .14, 1),
          'hair': (.06, .06, .065, 1), 'glass': (.55, .56, .56, 1), 'prop': (.3, .3, .3, 1)}


def _sub(a, b):
    return Vec3(a[0]-b[0], a[1]-b[1], a[2]-b[2])


def _frame(t):
    t = Vec3(t)
    if t.length() < 1e-9:
        t = Vec3(0, 0, 1)
    t.normalize()
    ref = Vec3(0, 0, 1) if abs(t.z) < .9 else Vec3(1, 0, 0)
    side = t.cross(ref)
    side.normalize()
    nrm = side.cross(t)
    nrm.normalize()
    return side, nrm


def _writer(name):
    data = GeomVertexData(name, GeomVertexFormat.getV3n3c4(), Geom.UHStatic)
    return data, GeomVertexWriter(data, 'vertex'), GeomVertexWriter(data, 'normal'), GeomVertexWriter(data, 'color')


def tube(name, points, radii, color, origin, ring=10):
    """Closed tube along points (world coords) relative to origin; radii (side, front); zero radius = tip."""
    data, vw, nw, cw = _writer(name)
    tris = GeomTriangles(Geom.UHStatic)
    pts = [Vec3(*p) - Vec3(*origin) for p in points]
    n = len(pts)
    rows = []
    idx = 0
    for i, c in enumerate(pts):
        t = pts[min(n-1, i+1)] - pts[max(0, i-1)]
        side, nrm = _frame(t)
        rw, rt = radii[i]
        row = []
        for k in range(ring):
            a = 2*math.pi*k/ring
            d = side*math.cos(a)*rw + nrm*math.sin(a)*rt
            nd = side*math.cos(a) + nrm*math.sin(a)
            vw.addData3(c + d)
            nw.addData3(nd)
            cw.addData4(*color)
            row.append(idx)
            idx += 1
        rows.append(row)
    for r0, r1 in zip(rows, rows[1:]):
        for k in range(ring):
            a, b, c2, d = r0[k], r0[(k+1) % ring], r1[(k+1) % ring], r1[k]
            tris.addVertices(a, b, c2)
            tris.addVertices(a, c2, d)
    for row, p, flip in ((rows[0], pts[0], True), (rows[-1], pts[-1], False)):
        vw.addData3(p)
        nw.addData3(_sub(pts[0], pts[-1]) if flip else _sub(pts[-1], pts[0]))
        cw.addData4(*color)
        centre = idx
        idx += 1
        for k in range(ring):
            a, b = row[k], row[(k+1) % ring]
            tris.addVertices(*((b, a, centre) if flip else (a, b, centre)))
    geom = Geom(data)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def ellipsoid(name, center, radii, forward, up, color, origin, seg=12, ring=8):
    data, vw, nw, cw = _writer(name)
    tris = GeomTriangles(Geom.UHStatic)
    y = Vec3(*forward)
    if y.length() < 1e-9:
        y = Vec3(0, -1, 0)
    y.normalize()
    upv = Vec3(*up)
    if abs(y.dot(upv)) > .98 * max(1e-9, upv.length()):
        upv = Vec3(0, 0, 1) if abs(y.z) < .9 else Vec3(0, -1, 0)
    x = y.cross(upv)
    x.normalize()
    z = x.cross(y)
    z.normalize()
    c = Vec3(*center) - Vec3(*origin)
    rx, ry, rz = radii
    for i in range(ring+1):
        phi = math.pi*i/ring
        for j in range(seg+1):
            th = 2*math.pi*j/seg
            lx, ly, lz = math.sin(phi)*math.cos(th), math.sin(phi)*math.sin(th), math.cos(phi)
            vw.addData3(c + x*lx*rx + y*ly*ry + z*lz*rz)
            n = x*(lx/max(rx, 1e-6)) + y*(ly/max(ry, 1e-6)) + z*(lz/max(rz, 1e-6))
            n.normalize()
            nw.addData3(n)
            cw.addData4(*color)
    for i in range(ring):
        for j in range(seg):
            a = i*(seg+1)+j
            b = a+seg+1
            tris.addVertices(a, b, a+1)
            tris.addVertices(a+1, b, b+1)
    geom = Geom(data)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _dominant(bones):
    """Bone that carries a whole loft in the rigid fallback: the anchor nearest the middle of the loft."""
    if isinstance(bones, str):
        return bones
    return min(bones, key=lambda ub: abs(ub[0]-.5))[1]


class NPCVisual:
    def __init__(self, game, npc_id, entry, parent, asset_dir=ASSET_DIR):
        self.npc_id = npc_id
        self.node = parent.attachNewNode(f'npc-visual-{npc_id}')
        self.actor = None
        self.pivots = {}
        self.base = {}
        self.anim = None
        self.t = 0.
        skel = rig.skeleton(entry['body'])
        self.talk_height = skel['talk'][2]
        path = Path(asset_dir) / f'{npc_id}.glb'
        if path.exists():
            try:
                from direct.actor.Actor import Actor
                actor = Actor(Filename.fromOsSpecific(str(path)))
                if not actor.isEmpty():
                    actor.reparentTo(self.node)
                    self.actor = actor
                    self.available = set(actor.getAnimNames())
            except Exception as error:                  # a broken export must not break the town
                self.load_error = repr(error)
        if self.actor is None:
            self._build_fallback(entry, skel)
        self.source = 'glb' if self.actor is not None else 'procedural_fallback'

    def _build_fallback(self, entry, skel):
        table = rig.bone_table(skel)
        heads = {name: head for name, _, head, _ in table}
        for name, parent, head, _ in table:
            parent_np = self.node if parent is None else self.pivots[parent]
            ph = (0, 0, 0) if parent is None else heads[parent]
            p = parent_np.attachNewNode(f'pivot-{name}')
            p.setPos(head[0]-ph[0], head[1]-ph[1], head[2]-ph[2])
            self.pivots[name] = p
        for k, part in enumerate(rig.parts(entry)):
            color = COLORS.get(part['mat'], COLORS['ink'])
            if part['kind'] == 'loft':
                bone = _dominant(part['bones'])
                geo = tube(f'{self.npc_id}-{k}', part['points'], part['radii'], color, heads[bone])
            else:
                bone = part['bone']
                geo = ellipsoid(f'{self.npc_id}-{k}', part['center'], part['radii'], part['forward'], part['up'],
                                color, heads[bone])
            geo.reparentTo(self.pivots[bone])
        self.base = {k: (v.getPos(), v.getHpr()) for k, v in self.pivots.items()}

    def play(self, anim):
        if anim == self.anim:
            return
        self.anim, self.t = anim, 0.
        if self.actor is not None and anim in getattr(self, 'available', ()):
            self.actor.loop(anim)

    def update(self, dt):
        self.t += dt
        if self.actor is not None or not self.pivots:
            return
        for name, (pos, hpr) in self.base.items():
            self.pivots[name].setPos(pos)
            self.pivots[name].setHpr(hpr)
        breath = math.sin(self.t*2.2)
        self.pivots['chest'].setP(self.base['chest'][1][1] + 1.5*breath)
        if self.anim == 'Talk':
            self.pivots['head'].setP(self.base['head'][1][1] + 6*math.sin(self.t*7))
            self.pivots['arm_R_lower'].setP(self.base['arm_R_lower'][1][1] - 12*(1+math.sin(self.t*4))/2)
        else:
            self.pivots['head'].setH(self.base['head'][1][0] + 4*math.sin(self.t*.7))

    def destroy(self):
        if self.actor is not None:
            self.actor.cleanup()
            self.actor = None
        self.pivots, self.base = {}, {}
        if not self.node.isEmpty():
            self.node.removeNode()
