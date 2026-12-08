"""Shared deterministic 3D effect geometry/timeline for Blender and the game."""
import math
import random

START = 1 / 3
LIFETIME = 19 / 30


def descriptors():
    rng = random.Random(51005)
    result = []
    for i in range(7):
        angle = math.tau * i / 7
        result.append(dict(name=f'UC3_Pillar_{i:02}', kind='pillar', angle=angle,
                           radius=.22 if i else 0, height=rng.uniform(3.5, 5.1),
                           width=rng.uniform(.16, .27), delay=rng.uniform(0, .025)))
    for i in range(32):
        result.append(dict(name=f'UC3_Rock_{i:02}', kind='rock',
                           angle=math.tau * i / 32 + rng.uniform(-.15, .15),
                           radius=rng.uniform(.15, .9), speed=rng.uniform(1, 3.8),
                           lift=rng.uniform(3.0, 7.0), size=rng.uniform(.12, .31),
                           tilt=rng.uniform(-.6, .6), spin=rng.uniform(-5, 5)))
    for i in range(18):
        result.append(dict(name=f'UC3_Ember_{i:02}', kind='ember',
                           angle=rng.uniform(0, math.tau), radius=rng.uniform(.05, .5),
                           height=rng.uniform(.6, 3.7), speed=rng.uniform(2, 5),
                           size=rng.uniform(.025, .055), length=rng.uniform(.35, .9)))
    for i in range(2):
        result.append(dict(name=f'UC3_Halo_{i:02}', kind='halo', index=i))
    result.append(dict(name='UC3_Ground_Ring', kind='ground'))
    return result


def _quaternion(rx, ry, rz):
    # Hamilton quaternion, Blender/Panda both accept (w,x,y,z).
    def mul(a, b):
        w,x,y,z=a;v,u,t,s=b
        return (w*v-x*u-y*t-z*s,w*u+x*v+y*s-z*t,
                w*t-x*s+y*v+z*u,w*s+x*t-y*u+z*v)
    return mul(mul((math.cos(rz/2),0,0,math.sin(rz/2)),
                   (math.cos(rx/2),math.sin(rx/2),0,0)),
               (math.cos(ry/2),0,math.sin(ry/2),0))


def sample(d, elapsed):
    t=elapsed-START
    if not 0 <= t < LIFETIME:
        return None
    kind=d['kind'];q=(1,0,0,0)
    if kind=='pillar':
        u=t-d['delay']
        if not 0 <= u < .25:return None
        grow=min(1,u/.07);shrink=min(1,max(0,1-(u-.12)/.13))
        a=d['angle'];r=d['radius'];pos=(math.cos(a)*r,math.sin(a)*r,max(0,u-.12)*9)
        scale=(d['width']*shrink,d['width']*.8*shrink,d['height']*grow*shrink)
        q=_quaternion(.045*math.cos(a),.045*math.sin(a),a)
    elif kind=='rock':
        if t>.47:return None
        a=d['angle']+.28*t;r=d['radius']+d['speed']*t
        pos=(math.cos(a)*r,math.sin(a)*r,.06+d['lift']*t-4*t*t)
        size=d['size']*min(1,.2+t/.035)*min(1,max(0,1-(t-.22)/.25))
        scale=(size,size*.65,size*1.7)
        q=_quaternion(d['tilt']+t*d['spin'],.2,t*d['spin']+a)
    elif kind=='ember':
        u=t-.07
        if not 0<=u<.53:return None
        a=d['angle'];r=d['radius']+.4*u
        pos=(math.cos(a)*r,math.sin(a)*r,d['height']+d['speed']*u)
        shrink=min(1,max(0,1-(u-.16)/.37));scale=(d['size']*shrink, d['size']*shrink,d['length']*shrink)
        q=_quaternion(.08*math.cos(a),.08*math.sin(a),a)
    elif kind=='halo':
        u=t-.025*d['index']
        if not 0<=u<.32:return None
        radius=(.6+u*1.8)*(1-.4*d['index']);shrink=min(1,max(0,1-(u-.14)/.18))
        pos=(0,0,.12+u*(7+2*d['index']));scale=(radius,radius,shrink)
        q=_quaternion(.10,0,t*3)
    else:
        if t>.37:return None
        radius=.8+min(1,t/.16)*.8
        pos=(0,0,.023);scale=(radius,radius,max(.02,1-t/.37))
    return dict(position=pos,scale=scale,quaternion=q)


def mesh(kind):
    if kind in ('halo','ground'):
        # Closed tubes, not flat rings or line primitives.
        vertices=[];faces=[];segments=80;sides=6;tube=.023 if kind=='halo' else .018
        for i in range(segments):
            a=math.tau*i/segments
            for j in range(sides):
                b=math.tau*j/sides;r=1+tube*math.cos(b)
                vertices.append((r*math.cos(a),r*math.sin(a),tube*math.sin(b)))
        for i in range(segments):
            for j in range(sides):
                faces.append((i*sides+j,((i+1)%segments)*sides+j,
                              ((i+1)%segments)*sides+(j+1)%sides,i*sides+(j+1)%sides))
        return vertices,faces
    # Irregular closed six-sided shards with a sharp top and bottom.
    vertices=[(0,0,-.35 if kind=='rock' else 0)]
    for i in range(6):
        a=math.tau*i/6;r=.45 if i%2 else .6
        vertices.append((math.cos(a)*r,math.sin(a)*r,.2 if kind=='pillar' else 0))
    vertices.append((.06,-.05,1.0 if kind=='pillar' else .6))
    faces=[]
    for i in range(6):
        j=1+i;k=1+(i+1)%6;faces.extend([(0,k,j),(7,j,k)])
    return vertices,faces
