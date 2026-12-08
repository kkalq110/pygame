"""Source geometry for the portable, volumetric empowered God skill assets."""
import json
import math
import struct
from pathlib import Path

TAU = math.tau


class Mesh:
    def __init__(self):
        self.positions, self.normals, self.uvs, self.indices = [], [], [], []

    def vertex(self, p, n, uv=(0, 0)):
        self.positions.append(p)
        self.normals.append(n)
        self.uvs.append(uv)
        return len(self.positions) - 1

    def quad(self, a, b, c, d):
        self.indices.extend((a, b, c, a, c, d))

    def tube(self, points, radius, sides=6, closed=False):
        """A closed solid stroke, rather than a screen-space line."""
        count = len(points)
        start = len(self.positions)
        for i, p in enumerate(points):
            prior = points[(i - 1) % count] if closed or i else points[i]
            after = points[(i + 1) % count] if closed or i + 1 < count else points[i]
            dx, dy = after[0] - prior[0], after[1] - prior[1]
            length = max(1e-9, math.hypot(dx, dy))
            for j in range(sides):
                angle = TAU * j / sides
                normal = (-dy / length * math.cos(angle), dx / length * math.cos(angle), math.sin(angle))
                self.vertex(tuple(p[k] + normal[k] * radius for k in range(3)), normal, (i / count, j / sides))
        for i in range(count if closed else count - 1):
            for j in range(sides):
                a = start + i * sides + j
                b = start + ((i + 1) % count) * sides + j
                c = start + ((i + 1) % count) * sides + (j + 1) % sides
                d = start + i * sides + (j + 1) % sides
                self.quad(a, b, c, d)
        if not closed:
            for i, reverse in [(0, True), (count - 1, False)]:
                center = self.vertex(points[i], (0, 0, -1 if reverse else 1))
                for j in range(sides):
                    a, b = start + i * sides + j, start + i * sides + (j + 1) % sides
                    self.indices.extend((center, b, a) if reverse else (center, a, b))

    def ring(self, radius, width, z=0, center=(0, 0), segments=160):
        self.tube([(center[0] + radius * math.cos(TAU * i / segments),
                    center[1] + radius * math.sin(TAU * i / segments), z)
                   for i in range(segments)], width, 8, True)


def circle_meshes(stroke_scale=1.22):
    rim, runes, seal, orbit = Mesh(), Mesh(), Mesh(), Mesh()
    for r, w in [(1, .010), (.966, .004), (.782, .006), (.752, .003)]:
        rim.ring(r, w*stroke_scale)
    for i in range(48):
        a = TAU * i / 48
        ca, sa = math.cos(a), math.sin(a)
        # Distinct radial sigils with stems, branches and diamonds.
        def stroke(coords):
            runes.tube([(ca * r - sa * t, sa * r + ca * t, .002) for r, t in coords], .005*stroke_scale)
        stroke([(.815, -.018), (.91, -.018)])
        stroke([(.84, -.018), (.878, .025), (.90, .010)])
        if i % 3 == 0:
            stroke([(.815, .018), (.844, .041), (.873, .018), (.844, -.004), (.815, .018)])
        elif i % 3 == 1:
            stroke([(.828, -.045), (.87, -.018), (.91, -.045)])
        else:
            stroke([(.86, -.018), (.884, -.047), (.91, -.018)])
    seal.ring(.58, .006*stroke_scale)
    seal.ring(.29, .005*stroke_scale)
    for shift in [0, math.pi / 4]:
        points = [(.69 * math.cos(shift + TAU * ((i * 3) % 8) / 8),
                   .69 * math.sin(shift + TAU * ((i * 3) % 8) / 8), .003) for i in range(8)]
        seal.tube(points, .006*stroke_scale, closed=True)
    for i in range(8):
        a = TAU * i / 8
        center = (.63 * math.cos(a), .63 * math.sin(a))
        orbit.ring(.075, .0045*stroke_scale, center=center, segments=40)
        orbit.tube([(center[0] + .045 * math.cos(a + TAU * j / 4),
                     center[1] + .045 * math.sin(a + TAU * j / 4), .004) for j in range(4)], .004*stroke_scale, closed=True)
    orbit.ring(.16, .005*stroke_scale)
    return {'Sigil_Rim': rim, 'Sigil_Runes': runes, 'Sigil_Seal': seal, 'Sigil_Orbit': orbit}


def cylinder():
    mesh = Mesh()
    segments = 96
    for i in range(9):
        for j in range(segments + 1):
            a = TAU * j / segments
            mesh.vertex((math.cos(a), math.sin(a), i / 8), (math.cos(a), math.sin(a), 0), (j / segments, i / 8))
    for i in range(8):
        for j in range(segments):
            a = i * (segments + 1) + j
            mesh.quad(a, a + 1, a + segments + 2, a + segments + 1)
    for z, normal in [(0, -1), (1, 1)]:
        center = mesh.vertex((0, 0, z), (0, 0, normal), (.5, .5))
        for j in range(segments):
            a, b = TAU * j / segments, TAU * (j + 1) / segments
            p = mesh.vertex((math.cos(a), math.sin(a), z), (0, 0, normal), (j / segments, z))
            q = mesh.vertex((math.cos(b), math.sin(b), z), (0, 0, normal), ((j + 1) / segments, z))
            mesh.indices.extend((center, p, q) if normal > 0 else (center, q, p))
    return mesh


def lance():
    mesh = Mesh()
    rings = [(0, 0), (.12, 1), (.88, 1), (1, 0)]
    for face in range(4):
        start = len(mesh.positions)
        for z, radius in rings:
            for side in range(2):
                a = TAU * (face + side) / 4 + math.pi / 4
                mesh.vertex((radius * math.cos(a), radius * math.sin(a), z),
                            (math.cos(a), math.sin(a), 0), (side, z))
        for i in range(3):
            mesh.quad(start + i*2, start + i*2+1, start + i*2+3, start + i*2+2)
    return mesh


def gravity_streak():
    """Long needle with a fine trailing tail and a compact leading tip."""
    mesh = Mesh()
    profile = [(0, 0), (.12, .17), (.42, .38), (.70, .62), (.89, 1), (.96, .54), (1, 0)]
    for face in range(6):
        start = len(mesh.positions)
        for z, radius in profile:
            for side in range(2):
                a = TAU * (face + side) / 6
                mesh.vertex((radius*math.cos(a), radius*math.sin(a), z),
                            (math.cos(a), math.sin(a), 0), (side, z))
        for i in range(len(profile)-1):
            mesh.quad(start+i*2, start+i*2+1, start+i*2+3, start+i*2+2)
    return mesh


def wind_band(seed, span=None, width_factor=1.):
    """A thick curved volume, with tapered torn ends and a hollow centre."""
    mesh = Mesh()
    segments = 240
    span = span if span is not None else (1.35 + seed * .075) * math.pi
    rings = []
    for i in range(segments + 1):
        u = i / segments
        a = span * u
        taper = math.sin(math.pi * u) ** (.90 + (seed % 3)*.12) if 0 < i < segments else 0.
        r = 1 + .018 * math.sin(a * 4 + seed) + .008 * math.sin(a * 11 - seed)
        z = .20 * math.sin(a * 2 + seed) + .075 * math.sin(a * 5 - seed)
        half_width = (.13 + .055 * math.sin(a * 3 + seed) ** 2) * taper * width_factor
        if i in [0, segments]:
            rings.append([mesh.vertex((r*math.cos(a),r*math.sin(a),z),
                                      (math.cos(a),math.sin(a),0),(u,.5))])
            continue
        ring = []
        for radial, vertical in [(-.010, -1), (.010, -1), (.010, 1), (-.010, 1)]:
            rr = r + radial * taper
            ring.append(mesh.vertex((rr * math.cos(a), rr * math.sin(a), z + vertical * half_width),
                                    (math.cos(a), math.sin(a), 0), (u, (vertical + 1) / 2)))
        rings.append(ring)
    for i in range(segments):
        prior, after = rings[i], rings[i+1]
        for j in range(4):
            if len(prior)==1:
                mesh.indices.extend((prior[0],after[j],after[(j+1)%4]))
            elif len(after)==1:
                mesh.indices.extend((prior[j],after[0],prior[(j+1)%4]))
            else:
                mesh.quad(prior[j],after[j],after[(j+1)%4],prior[(j+1)%4])
    return mesh


def write_assets(folder, sigil_stroke_scale=1.22):
    """Write glTF in Y-up, preserving the author's Z-up game coordinates."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    geometry = circle_meshes(sigil_stroke_scale)
    geometry['Column_Solid'] = cylinder()
    geometry['Straight_Shard'] = lance()
    geometry['Gravity_Streak'] = gravity_streak()
    cap = Mesh()
    cap.ring(1, .065)
    cap.ring(.89, .025)
    geometry['Column_Cap'] = cap
    for i in range(7):
        geometry[f'Storm_Band_{i:02}'] = wind_band(i)
    for i in range(4):
        geometry[f'Inner_Wisp_{i:02}'] = wind_band(i, span=math.pi*(.42+i*.09), width_factor=.46)
    data = {'asset': {'version': '2.0', 'generator': 'God empowered volumetric geometry'},
            'scene': 0, 'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [],
            'materials': [{'name': 'Empowered_Black', 'pbrMetallicRoughness': {'baseColorFactor': [.002, .001, .003, 1], 'metallicFactor': 0, 'roughnessFactor': .8}, 'doubleSided': True}],
            'accessors': [], 'bufferViews': []}
    binary = bytearray()

    def accessor(values, width, kind, minimum=False):
        binary.extend(b'\0' * ((-len(binary)) % 4))
        start = len(binary)
        flat = [v for row in values for v in row] if width > 1 else values
        binary.extend(struct.pack('<' + ('f' if kind == 5126 else 'I') * len(flat), *flat))
        view = len(data['bufferViews'])
        data['bufferViews'].append({'buffer': 0, 'byteOffset': start, 'byteLength': len(binary) - start})
        item = {'bufferView': view, 'componentType': kind, 'count': len(values), 'type': {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3'}[width]}
        if minimum:
            item['min'] = [min(p[k] for p in values) for k in range(width)]
            item['max'] = [max(p[k] for p in values) for k in range(width)]
        result = len(data['accessors'])
        data['accessors'].append(item)
        return result

    for name, mesh in geometry.items():
        positions = [(x, z, -y) for x, y, z in mesh.positions]
        normals = [(x, z, -y) for x, y, z in mesh.normals]
        primitive = {'attributes': {'POSITION': accessor(positions, 3, 5126, True),
                                     'NORMAL': accessor(normals, 3, 5126),
                                     'TEXCOORD_0': accessor(mesh.uvs, 2, 5126)},
                     'indices': accessor(mesh.indices, 1, 5125), 'material': 0}
        index = len(data['nodes'])
        data['nodes'].append({'name': name, 'mesh': len(data['meshes'])})
        data['meshes'].append({'name': name, 'primitives': [primitive]})
        data['scenes'][0]['nodes'].append(index)
    binary.extend(b'\0' * ((-len(binary)) % 4))
    data['buffers'] = [{'byteLength': len(binary)}]
    encoded = json.dumps(data, separators=(',', ':')).encode()
    encoded += b' ' * ((-len(encoded)) % 4)
    raw = struct.pack('<III', 0x46546C67, 2, 28 + len(encoded) + len(binary))
    raw += struct.pack('<II', len(encoded), 0x4E4F534A) + encoded
    raw += struct.pack('<II', len(binary), 0x004E4942) + binary
    (folder / 'empowered_geometry.glb').write_bytes(raw)
    return {'meshes': len(geometry), 'vertices': sum(len(m.positions) for m in geometry.values()),
            'triangles': sum(len(m.indices) // 3 for m in geometry.values())}
