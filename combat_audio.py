"""Small original synthesized hit sounds, with no downloaded dependencies."""
import math
import random
import struct
import wave
from panda3d.core import Filename
from game_assets import PACK


class CombatAudio:
    def __init__(self, game):
        self.sounds = {}
        self.last_type = None
        folder = PACK / 'audio'
        folder.mkdir(exist_ok=True)
        for kind in ('blunt', 'slash', 'knockout'):
            path = folder / (kind + '_hit.wav')
            if not path.exists():
                rng = random.Random(92 if kind == 'blunt' else 34)
                rate, length = 22050, .44 if kind == 'knockout' else .16
                samples = []
                previous = 0.0
                for index in range(int(rate * length)):
                    t = index / rate
                    noise = rng.uniform(-1, 1)
                    if kind == 'blunt':
                        previous = previous * .75 + noise * .25
                        value = (.65 * math.sin(math.tau * (105 * t - 140 * t * t)) + previous) * math.exp(-t * 32)
                    elif kind == 'slash':
                        value = (noise * .55 + math.sin(math.tau * (1800 * t - 3500 * t * t)) * .13) * math.exp(-t * 23)
                    else:
                        previous = previous * .87 + noise * .13
                        value = (.70 * math.sin(math.tau * (108 * t - 98 * t * t)) + previous) * math.exp(-t * 11)
                    samples.append(struct.pack('<h', int(max(-1, min(1, value)) * 16000)))
                with wave.open(str(path), 'wb') as output:
                    output.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
                    output.writeframes(b''.join(samples))
            self.sounds[kind] = game.loader.loadSfx(Filename.fromOsSpecific(str(path)))

    def hit(self, kind):
        self.last_type = kind
        sound = self.sounds.get(kind)
        if sound:
            sound.setVolume(.35)
            sound.play()

    def knockout(self):
        self.hit('knockout')
