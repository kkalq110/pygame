"""Small additive camera impulses and user-controlled third-person zoom."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from panda3d.core import Vec3

GLOBAL_SHAKE_GAIN = 1.3
MAX_SHAKE_OFFSET = .45


@dataclass
class _Shake:
    strength: float
    duration: float
    frequency: float
    phase: float
    elapsed: float = 0.0


class CameraFeedback:
    """Return camera-local offsets without changing gameplay aim or movement.

    Every hit gets its own decaying impulse, so multiple enemies and clone hits
    accumulate.  Named continuous sources let a skill rumble while charging
    without creating an ever-growing list of impulses each frame.
    """

    def __init__(self, seed=None, gain=GLOBAL_SHAKE_GAIN):
        self._random=random.Random(seed)
        self._impulses=[]
        self._continuous={}
        self._time=0.0
        self.gain=max(0.0,float(gain))

    @staticmethod
    def zoom(current_distance, wheel_steps):
        """Positive wheel steps zoom in; distance stays within 3--20 meters."""
        return max(3.0,min(20.0,float(current_distance)*(.88**float(wheel_steps))))

    def add_shake(self,strength=.025,duration=.18,frequency=28.0):
        if strength<=0 or duration<=0:return
        self._impulses.append(_Shake(float(strength),float(duration),float(frequency),
                                     self._random.random()*math.tau))

    # Short spelling is convenient for hit and skill event callbacks.
    impulse=add_shake

    def set_continuous(self,tag,strength,frequency=22.0):
        if strength<=0:
            self._continuous.pop(tag,None)
            return
        previous=self._continuous.get(tag)
        phase=previous[2] if previous else self._random.random()*math.tau
        self._continuous[tag]=(float(strength),float(frequency),phase)

    def clear(self):
        self._impulses.clear();self._continuous.clear()

    @staticmethod
    def _offset(time,strength,frequency,phase):
        t=time*frequency*math.tau
        return Vec3(math.sin(t+phase)*strength,
                    math.sin(t*.71+phase*1.37)*strength*.22,
                    math.sin(t*.83+phase*1.91)*strength*.75)

    def update(self,dt):
        dt=max(0.0,float(dt));self._time+=dt
        result=Vec3(0,0,0);alive=[]
        for event in self._impulses:
            event.elapsed+=dt
            if event.elapsed>=event.duration:continue
            envelope=(1.0-event.elapsed/event.duration)**2
            result+=self._offset(event.elapsed,event.strength*envelope,event.frequency,event.phase)
            alive.append(event)
        self._impulses=alive
        for strength,frequency,phase in self._continuous.values():
            result+=self._offset(self._time,strength,frequency,phase)
        # Apply the shared gain once, after adding player/clone hits and skill
        # rumbles, so every source is strengthened by the same amount.
        result*=self.gain
        # Retain stacking for ordinary combat but bound exceptional crowds so
        # an accumulation cannot move the camera through nearby geometry.
        if result.lengthSquared()>MAX_SHAKE_OFFSET**2:result.normalize();result*=MAX_SHAKE_OFFSET
        return result
