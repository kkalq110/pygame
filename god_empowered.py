"""Equipment-gated additions; the approved God motion and impact stay separate."""
import json
import math
import random
from pathlib import Path

from panda3d.core import (BitMask32, CullFaceAttrib, Filename, Geom, GeomVertexArrayFormat,
                         GeomVertexFormat, GeomVertexReader, GeomVertexWriter,
                         InternalName, Shader, TransparencyAttrib, Vec3)
from game_assets import PACK
from god_of_pickaxe_timing import clamp, smooth

FOLDER = PACK / 'effects/god_empowered'
LAYOUT = json.loads((FOLDER / 'layout.json').read_text(encoding='utf8'))
VIEW_DISTANCE = LAYOUT['impact']['view_distance']
PILLAR_WAVE_SHAKES = (.27, .30)
PILLAR_SHAKE_DURATION = .35


def eligible(equipment, fully_charged):
    condition = LAYOUT['condition']
    return bool(fully_charged and equipment.armor_id == condition['armor']
                and equipment.weapon_id == condition['weapon'])


class EmpoweredEffects:
    def __init__(self, game):
        self.game = game
        self.loaded = False
        self.field_active = False
        self.field_age = 0.
        self.impacts = []
        self.events = []

    def load(self):
        if self.loaded:
            return
        self.template = self.game.loader.loadModel(Filename.fromOsSpecific(str(FOLDER / 'empowered_geometry.glb')))
        # The importer sometimes names the first UV stream texcoord.0.
        for path in self.template.findAllMatches('**/+GeomNode'):
            for i in range(path.node().getNumGeoms()):
                geom = path.node().modifyGeom(i)
                data = geom.getVertexData()
                if not data.getFormat().hasColumn(InternalName.getTexcoord()):
                    fmt = GeomVertexFormat(data.getFormat())
                    arr = GeomVertexArrayFormat()
                    arr.addColumn(InternalName.getTexcoord(), 2, Geom.NTFloat32, Geom.CTexcoord)
                    fmt.addArray(arr)
                    data = data.convertTo(GeomVertexFormat.registerFormat(fmt))
                    geom.setVertexData(data)
                    writer = GeomVertexWriter(geom.modifyVertexData(), 'texcoord')
                    if data.getFormat().hasColumn(InternalName.getTexcoordName('0')):
                        reader = GeomVertexReader(data, 'texcoord.0')
                        while not reader.isAtEnd():
                            writer.setData2(reader.getData2())
        self.shader = Shader.make(Shader.SL_GLSL, (FOLDER / 'empowered.vert').read_text(), (FOLDER / 'empowered.frag').read_text())
        self.field_root = self.game.render.attachNewNode('god-empowered-following-field')
        self.floor = self.sigil(self.field_root, 'field-floor')
        self.ceiling = self.sigil(self.field_root, 'field-ceiling')
        self.floor['root'].setZ(.065)
        self.ceiling['root'].setZ(LAYOUT['field']['height'])
        self.streams = []
        field = LAYOUT['field']
        rng = random.Random(150106)
        for i in range(field['straight_streams']):
            root = self.field_root.attachNewNode(f'straight-stream-{i:02}')
            streak = self.part(root, 'Gravity_Streak', 5)
            streak.setShaderInput('fx_seed',float(i))
            length = rng.uniform(*field['stream_length'])
            width = rng.uniform(*field['stream_width'])
            streak.setScale(width, width, length)
            if i % 2:
                streak.setP(180)
                streak.setZ(length)
            self.streams.append({'root': root, 'angle': rng.uniform(0, math.tau),
                                 'radius': rng.uniform(.82, field['radius']*.94), 'phase': rng.random(),
                                 'period': rng.uniform(*field['stream_period']), 'length': length,
                                 'width': width, 'mesh': streak,
                                 'up': i % 2 == 0})
        self.field_root.hide()
        self.loaded = True

    def style(self, node, kind):
        node.setShader(self.shader, 120)
        node.setShaderInput('fx_kind', float(kind))
        node.setShaderInput('fx_time', 0.)
        node.setShaderInput('fx_erosion', -.2)
        node.setShaderInput('fx_seed', 0.)
        node.setTwoSided(True, 120)
        node.setTransparency(TransparencyAttrib.MAlpha, 120)
        node.setDepthWrite(False, 120)
        node.hide(BitMask32.bit(2))
        return node

    def part(self, parent, name, kind):
        source = self.template.find('**/' + name)
        if source.isEmpty():
            raise ValueError('Missing empowered geometry: ' + name)
        return self.style(source.copyTo(parent), kind)

    def sigil(self, parent, name):
        root = parent.attachNewNode(name)
        groups = {key: self.part(root, 'Sigil_' + key, 0)
                  for key in ['Rim', 'Runes', 'Seal', 'Orbit']}
        return {'root': root, **groups}

    def animate_sigil(self, sigil, age, radius, alpha, growth=1.):
        root = sigil['root']
        if alpha <= .001:
            root.hide()
            return
        root.show()
        # Keep the thickness in Z even when the circle grows in its own plane.
        root.setScale(max(.001, radius * growth), max(.001, radius * growth), radius)
        root.setColorScale(1, 1, 1, alpha)
        sigil['Rim'].setH(age * 17)
        sigil['Runes'].setH(-age * 31)
        sigil['Seal'].setH(age * 24)
        sigil['Orbit'].setH(-age * 19)

    def start_field(self):
        self.load()
        self.field_age = 0.
        self.field_active = True
        self.events.append({'event': 'field_start', 'lifetime': LAYOUT['field']['lifetime']})
        self._field(0)

    def _field(self, dt):
        if not self.field_active:
            return
        self.field_age += dt
        cfg = LAYOUT['field']
        age = self.field_age
        if age >= cfg['lifetime'] - 1e-8:
            self.field_active = False
            self.field_root.hide()
            self.events.append({'event': 'field_end', 'age': age})
            return
        g = self.game
        self.field_root.setPos(g.player_x, g.player_y, g.player_z)
        self.field_root.setH(g.player_root.getH(g.render))
        self.field_root.show()
        opening = smooth(age / cfg['growth'])
        alpha = 1 - smooth((age - cfg['fade_start']) / (cfg['lifetime'] - cfg['fade_start']))
        for sigil in [self.floor, self.ceiling]:
            self.animate_sigil(sigil, age, cfg['radius'], alpha, opening)
        for stream in self.streams:
            phase = (age / stream['period'] + stream['phase']) % 1
            angle = stream['angle']
            radius = stream['radius'] * (.2 + .8 * opening)
            progress = phase if stream['up'] else 1 - phase
            z = .16 + (cfg['height'] - stream['length'] - .28) * progress
            stream['root'].setPos(radius * math.cos(angle), radius * math.sin(angle), z)
            stream['root'].setColorScale(1, 1, 1, alpha * opening * math.sin(math.pi * phase) ** .45)

    def release(self, anchor, heading):
        self.load()
        burst = ImpactBurst(self, anchor, heading)
        self.impacts.append(burst)
        self.events.append({'event': 'impact', 'anchor': list(anchor), 'heading': heading,
                            'columns': len(burst.columns)})
        burst.update(0)

    def advance(self, dt):
        dt = max(0., dt)
        self._field(dt)
        remaining = []
        for burst in self.impacts:
            burst.update(dt)
            if burst.alive:
                remaining.append(burst)
            else:
                burst.root.removeNode()
        self.impacts = remaining

    @property
    def visible(self):
        return self.field_active or bool(self.impacts)

    def camera_hint(self):
        """Return a fade weight and a fixed world centre for lingering pillars."""
        if not self.impacts:
            return None
        burst = self.impacts[-1]
        weight = 1 - smooth((burst.age - 1.35) / .77)
        return Vec3(burst.anchor.x, burst.anchor.y, burst.anchor.z + LAYOUT['impact']['view_height']), weight

    def clear(self):
        if self.loaded:
            self.field_root.hide()
        self.field_active = False
        for burst in self.impacts:
            burst.root.removeNode()
        self.impacts.clear()

    def cleanup(self):
        self.clear()
        if self.loaded:
            self.field_root.removeNode()
            self.template.removeNode()


class ImpactBurst:
    def __init__(self, owner, anchor, heading):
        self.owner = owner
        self.anchor = Vec3(anchor)
        self.age, self.alive = 0., True
        self._shaken_waves = set()
        self.root = owner.game.render.attachNewNode('god-empowered-X-impact')
        self.root.setPos(anchor)
        self.root.setH(heading)
        self.columns = []
        cfg = LAYOUT['impact']
        for wave_index, wave in enumerate(cfg['waves']):
            for direction, degrees in enumerate(cfg['angles_degrees_from_forward']):
                angle = math.radians(degrees)
                position = Vec3(wave['radius'] * math.sin(angle), -wave['radius'] * math.cos(angle), .035)
                root = self.root.attachNewNode(f'column-wave{wave_index}-direction{direction}')
                root.setPos(position)
                marker = owner.sigil(root, 'column-location-sigil')
                marker['root'].setZ(.045)
                neon = owner.part(marker['root'], 'Sigil_Rim', 1)
                neon.setScale(.985)
                body = owner.part(root, 'Column_Solid', 3)
                outline = owner.part(root, 'Column_Solid', 0)
                # An inverted solid hull gives a real black silhouette from
                # every direction, including when the red surface blooms.
                outline.setTwoSided(False, 130)
                outline.setAttrib(CullFaceAttrib.make(CullFaceAttrib.MCullCounterClockwise), 140)
                cap = owner.part(root, 'Column_Cap', 0)
                cap_glow = owner.part(root, 'Column_Cap', 1)
                cap_glow.setScale(.84)
                self.columns.append({'root': root, 'marker': marker, 'body': body, 'outline': outline,
                                     'cap': cap, 'cap_glow': cap_glow, 'wave': wave,
                                     'wave_index': wave_index, 'direction': direction})
        self.wind = []
        for i in range(cfg['storm_layers']):
            node = owner.part(self.root, f'Storm_Band_{i % 7:02}', 2)
            self.wind.append(node)
        self.inner_wind = []
        for i in range(cfg['inner_wisps']):
            node = owner.part(self.root, f'Inner_Wisp_{i % 4:02}', 2)
            self.inner_wind.append(node)
        self.debris = []
        rng = random.Random(151015)
        for i in range(cfg['debris_count']):
            node = owner.part(self.root, 'Straight_Shard', 1 if i % 5 == 0 else 0)
            self.debris.append((node, rng.uniform(0, math.tau), cfg['storm_radius']*rng.uniform(.90,1.04),
                                rng.uniform(.4,9.2),rng.uniform(.45,1.55)))

    def update(self, dt):
        self.age += max(0., dt)
        t = self.age
        cfg = LAYOUT['impact']
        # Four columns rise together in each wave. Emit one impulse for that
        # appearance, even when a slow frame crosses both start timestamps.
        for wave_index, wave in enumerate(cfg['waves']):
            if wave_index not in self._shaken_waves and t >= wave['column_start'] - 1e-8:
                self._shaken_waves.add(wave_index)
                if hasattr(self.owner.game, 'add_camera_shake'):
                    strength = PILLAR_WAVE_SHAKES[min(wave_index, len(PILLAR_WAVE_SHAKES)-1)]
                    self.owner.game.add_camera_shake(strength, PILLAR_SHAKE_DURATION)
        self.alive = t < cfg['storm_lifetime']
        if not self.alive:
            self.root.hide()
            return
        for col in self.columns:
            wave = col['wave']
            marker_t = t - wave['marker_start']
            local = t - wave['column_start']
            marker_alpha = smooth(marker_t / .09) * (1 - smooth((local - .45) / .40))
            self.owner.animate_sigil(col['marker'], max(0, marker_t), wave['width'] * 2.35,
                                     marker_alpha if marker_t >= 0 else 0,
                                     smooth(max(0, marker_t) / .10))
            if local < 0 or local >= cfg['column_lifetime']:
                for key in ['body', 'outline', 'cap', 'cap_glow']:
                    col[key].hide()
                continue
            growth = 1 - (1 - clamp(local / cfg['rise'])) ** 3
            height = max(.001, wave['height'] * growth)
            fade = 1 - smooth((local - .65) / .60)
            body = col['body']
            body.show()
            body.hide(BitMask32.bit(2))
            body.setScale(wave['width'], wave['width'], height)
            body.setColorScale(1, 1, 1, fade)
            body.setShaderInput('fx_time', t)
            body.setShaderInput('fx_erosion', -.2 if local < .68 else (local - .68) / .57)
            outline = col['outline']
            outline.show()
            outline.hide(BitMask32.bit(2))
            outline.setScale(wave['width']*1.23, wave['width']*1.23, height)
            outline.setColorScale(1,1,1,fade)
            outline.setShaderInput('fx_erosion', -.2 if local < .68 else (local - .68)/.57)
            # Opaque depth resolves both the backface outline and opposite
            # cylinder faces; fade switches to the translucent pass together.
            for surface in [body, outline]:
                surface.setTransparency(TransparencyAttrib.MNone if fade>.999 else TransparencyAttrib.MAlpha, 125)
                surface.setDepthWrite(fade>.999, 125)
            for key, size in [('cap', 1.23), ('cap_glow', .84)]:
                cap = col[key]
                cap.show()
                cap.hide(BitMask32.bit(2))
                cap.setPos(0, 0, height)
                cap.setScale(wave['width'] * size, wave['width'] * size, .55)
                cap.setColorScale(1, 1, 1, fade)
        grow = smooth(t / cfg['storm_growth'])
        fade = 1 - smooth((t - 1.20) / (cfg['storm_lifetime']-1.20))
        for i, node in enumerate(self.wind):
            radius = cfg['storm_radius'] * (.58 + .42 * grow) + (i % 4 - 1.5) * .65
            node.setScale(radius, radius, 2.2 + (i % 4) * .40)
            node.setZ(.75 + i * .68)
            node.setH(i * 137.5 + t * (cfg['storm_rotation'] + i * 21))
            node.setColorScale(1, 1, 1, fade * grow * (.84 if i < 6 else .64))
            node.setShaderInput('fx_time', t)
        # Fine, low sweeps bridge the space from the orb to the column waves.
        for i,node in enumerate(self.inner_wind):
            radius = (7.5+(i%4)*3.2)*(.7+.3*grow)
            node.setScale(radius,radius,1.15+(i%3)*.4)
            node.setZ(.24+(i%4)*.22)
            node.setH(i*137.5+t*(360+i*17))
            node.setColorScale(1,1,1,fade*grow*(.46+(i%3)*.08))
            node.setShaderInput('fx_time',t)
        for i, (node, angle, radius, z, length) in enumerate(self.debris):
            a = angle + t * (6.3 + i % 3 * .4)
            node.setPos((radius * (.45 + .55 * grow)) * math.cos(a),
                        (radius * (.45 + .55 * grow)) * math.sin(a), z + t * 1.75)
            node.setHpr(math.degrees(a) + 90, 84, i * 27)
            node.setScale(.05 + i % 3 * .018, .028, length)
            node.setColorScale(1, 1, 1, fade * grow)
