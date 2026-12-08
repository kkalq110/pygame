"""Shared NPC skeleton + body parts (pure Python, no bpy / Panda3D).

Used by tools/map_rebuild/build_npcs.py (Blender GLB) and npcs/visuals.py (procedural fallback), so the
exported model and the fallback always agree on bone names, joint positions and silhouette.

Conventions: metres, -Y forward, +Z up, origin on the ground under the feet (or under the seat).
Limb poses in roster.json are [upper_fwd, upper_side, lower_fwd, lower_side] in degrees, ABSOLUTE
directions measured from straight down: fwd 90 = horizontal toward -Y (the face), 180 = straight up,
negative = toward +Y (behind); side 90 = horizontal outward (away from the body centre), negative = inward.
"""
from __future__ import annotations

import math

BONES = ('root', 'pelvis', 'spine', 'chest', 'neck', 'head',
         'arm_L_upper', 'arm_L_lower', 'hand_L', 'arm_R_upper', 'arm_R_lower', 'hand_R',
         'leg_L_upper', 'leg_L_lower', 'leg_R_upper', 'leg_R_lower', 'pivot_talk')
PARENT = {'root': None, 'pelvis': 'root', 'spine': 'pelvis', 'chest': 'spine', 'neck': 'chest', 'head': 'neck',
          'arm_L_upper': 'chest', 'arm_L_lower': 'arm_L_upper', 'hand_L': 'arm_L_lower',
          'arm_R_upper': 'chest', 'arm_R_lower': 'arm_R_upper', 'hand_R': 'arm_R_lower',
          'leg_L_upper': 'pelvis', 'leg_L_lower': 'leg_L_upper', 'leg_R_upper': 'pelvis', 'leg_R_lower': 'leg_R_upper',
          'pivot_talk': 'head'}
ACTIONS = ('Idle', 'Talk')
SIDES = (('L', -1), ('R', 1))

# Proportions as fractions of the standing height H. Half-widths / half-depths for radii.
ARCHETYPES = {
    #            shoulder chest(w,d)     waist(w,d)     hip(w,d)       arm(up,fore)  leg(thigh,shin) head(w,d,h)        leg  torso
    'slim_man': (.118, (.088, .058), (.078, .054), (.084, .058), (.026, .021), (.038, .028), (.058, .064, .072), .47, .30),
    'burly':    (.140, (.130, .090), (.122, .092), (.110, .080), (.040, .033), (.050, .040), (.060, .066, .070), .45, .31),
    'muscle':   (.165, (.140, .086), (.084, .060), (.090, .064), (.050, .036), (.056, .040), (.048, .054, .060), .46, .31),
    'woman':    (.100, (.082, .060), (.064, .050), (.098, .070), (.022, .018), (.036, .026), (.058, .064, .072), .48, .29),
    'hunched':  (.110, (.090, .064), (.080, .060), (.082, .060), (.028, .022), (.036, .028), (.056, .066, .066), .46, .31),
    'child':    (.120, (.100, .072), (.092, .068), (.092, .066), (.030, .025), (.042, .033), (.100, .100, .110), .40, .28),
    'toddler':  (.130, (.130, .100), (.122, .100), (.122, .100), (.040, .034), (.056, .046), (.140, .140, .150), .32, .26),
}
DEFAULT_LIMB = {'arm_L': [4, 8, 4, 4], 'arm_R': [4, 8, 4, 4], 'leg_L': [0, 5, 0, 0], 'leg_R': [0, 5, 0, 0]}


def _v(a, b, k=1.):
    return (a[0]+b[0]*k, a[1]+b[1]*k, a[2]+b[2]*k)


def limb_dir(fwd, side, sx):
    f, s = math.radians(fwd), math.radians(side)
    d = (sx*math.sin(s), -math.sin(f)*math.cos(s), -math.cos(f)*math.cos(s))
    n = math.sqrt(sum(c*c for c in d)) or 1.
    return tuple(c/n for c in d)


def _up(angle):
    a = math.radians(angle)
    return (0., -math.sin(a), math.cos(a))          # leaning forward = toward -Y


def skeleton(body):
    """Joint positions for one NPC body (dict from roster.json 'body')."""
    H = float(body['height'])
    sh, chest, waist, hip, arm_r, leg_r, head, leg_ratio, torso_ratio = ARCHETYPES[body['archetype']]
    lean, hunch, head_pitch = body.get('lean', 0.), body.get('hunch', 0.), body.get('head_pitch', 0.)
    thigh, shin = H*leg_ratio*.53, H*leg_ratio*.47
    foot_h, foot_len = H*.035, H*.13
    upper, fore, hand = H*.18, H*.15, H*.055
    torso, neck_len = H*torso_ratio, H*.035
    head_r = (head[0]*H, head[1]*H, head[2]*H)
    j = {}
    # legs relative to the pelvis, then lift so the lowest sole touches z = 0 (or the seat height)
    legs = {}
    for side, sx in SIDES:
        a = body.get(f'leg_{side}', DEFAULT_LIMB[f'leg_{side}'])
        hip_j = (sx*hip[0]*H*.62, 0., 0.)
        knee = _v(hip_j, limb_dir(a[0], a[1], sx), thigh)
        ankle = _v(knee, limb_dir(a[2], a[3], sx), shin)
        legs[side] = (hip_j, knee, ankle)
    lowest = min(l[2][2] for l in legs.values()) - foot_h
    pelvis_z = body['seat_z'] if body.get('seat_z') is not None else -lowest
    pelvis = (0., 0., pelvis_z)
    j['root'] = (0., 0., 0.)
    j['pelvis'] = pelvis
    for side, (hp, kn, an) in legs.items():
        j[f'hip_{side}'] = _v(pelvis, hp)
        j[f'knee_{side}'] = _v(pelvis, kn)
        j[f'ankle_{side}'] = _v(pelvis, an)
        j[f'toe_{side}'] = _v(j[f'ankle_{side}'], (0., -foot_len*.75, -foot_h*.6))
    j['spine_top'] = _v(pelvis, _up(lean), torso*.45)
    j['chest_top'] = _v(j['spine_top'], _up(lean+hunch*.6), torso*.55)
    j['neck_top'] = _v(j['chest_top'], _up(lean+hunch), neck_len)
    head_up = _up(lean+hunch+head_pitch)
    j['head_center'] = _v(j['neck_top'], head_up, head_r[2]*.95)
    j['head_top'] = _v(j['neck_top'], head_up, head_r[2]*2.)
    j['talk'] = _v(j['head_top'], (0., 0., 1.), .28)
    shoulder_base = _v(j['chest_top'], _up(lean+hunch*.6), -torso*.06)
    for side, sx in SIDES:
        a = body.get(f'arm_{side}', DEFAULT_LIMB[f'arm_{side}'])
        s = (shoulder_base[0]+sx*sh*H, shoulder_base[1], shoulder_base[2])
        e = _v(s, limb_dir(a[0], a[1], sx), upper)
        d2 = limb_dir(a[2], a[3], sx)
        w = _v(e, d2, fore)
        j[f'shoulder_{side}'], j[f'elbow_{side}'], j[f'wrist_{side}'] = s, e, w
        j[f'hand_{side}'] = _v(w, d2, hand)
    j['_dims'] = dict(H=H, chest=chest, waist=waist, hip=hip, arm_r=arm_r, leg_r=leg_r, head=head_r,
                      foot_h=foot_h, foot_len=foot_len, hand=hand)
    return j


def bone_table(j):
    """[(name, parent, head, tail)] for the armature (Blender edit bones / fallback pivots)."""
    t = [('root', None, j['root'], (0., 0., .1)),
         ('pelvis', 'root', j['pelvis'], _v(j['pelvis'], (0, 0, .06))),
         ('spine', 'pelvis', j['pelvis'], j['spine_top']),
         ('chest', 'spine', j['spine_top'], j['chest_top']),
         ('neck', 'chest', j['chest_top'], j['neck_top']),
         ('head', 'neck', j['neck_top'], j['head_top'])]
    for side, _ in SIDES:
        t += [(f'arm_{side}_upper', 'chest', j[f'shoulder_{side}'], j[f'elbow_{side}']),
              (f'arm_{side}_lower', f'arm_{side}_upper', j[f'elbow_{side}'], j[f'wrist_{side}']),
              (f'hand_{side}', f'arm_{side}_lower', j[f'wrist_{side}'], j[f'hand_{side}'])]
    for side, _ in SIDES:
        t += [(f'leg_{side}_upper', 'pelvis', j[f'hip_{side}'], j[f'knee_{side}']),
              (f'leg_{side}_lower', f'leg_{side}_upper', j[f'knee_{side}'], j[f'ankle_{side}'])]
    t.append(('pivot_talk', 'head', j['talk'], _v(j['talk'], (0, 0, .08))))
    return t


def _lerp(a, b, t):
    return tuple(a[i]+(b[i]-a[i])*t for i in range(3))


def parts(spec):
    """Body description as primitives. Each part:
    {'kind': 'loft', 'mat', 'points', 'radii' [(side r, front r)], 'bones' [(u, bone)]} or
    {'kind': 'ellipsoid', 'mat', 'bone', 'center', 'radii' (x, y, z), 'forward', 'up'}.
    Every part overlaps its neighbours (no floating pieces); lofts end in caps (closed volumes)."""
    body = spec['body']
    j = skeleton(body)
    D = j['_dims']
    H = D['H']
    outfit = set(spec.get('outfit') or ())
    out = []

    def loft(mat, pts, radii, bones):
        out.append({'kind': 'loft', 'mat': mat, 'points': [tuple(p) for p in pts], 'radii': radii, 'bones': bones})

    def ell(mat, bone, center, radii, forward=(0, -1, 0), up=(0, 0, 1)):
        out.append({'kind': 'ellipsoid', 'mat': mat, 'bone': bone, 'center': tuple(center), 'radii': tuple(radii),
                    'forward': tuple(forward), 'up': tuple(up)})

    hip, waist, chest = D['hip'], D['waist'], D['chest']
    # torso: hips -> waist -> chest -> shoulders -> neck (one continuous loft)
    p0 = _v(j['pelvis'], (0, 0, -H*.03))
    loft('ink', [p0, j['pelvis'], j['spine_top'], _lerp(j['spine_top'], j['chest_top'], .55), j['chest_top'],
                 j['neck_top']],
         [(hip[0]*H*.85, hip[1]*H*.8), (hip[0]*H, hip[1]*H), (waist[0]*H, waist[1]*H),
          (chest[0]*H, chest[1]*H), (chest[0]*H*.82, chest[1]*H*.85), (H*.026, H*.026)],
         [(0., 'pelvis'), (.25, 'spine'), (.55, 'spine'), (.75, 'chest'), (.9, 'neck'), (1., 'neck')])
    # shoulder yoke so arms grow out of the torso
    for side, _ in SIDES:
        loft('ink', [_lerp(j['chest_top'], j[f'shoulder_{side}'], .2), j[f'shoulder_{side}']],
             [(chest[1]*H*.75, chest[1]*H*.7), (D['arm_r'][0]*H*1.25, D['arm_r'][0]*H*1.25)],
             [(0., 'chest'), (1., f'arm_{side}_upper')])
    hr = D['head']
    head_bone_dir = tuple(j['head_top'][i]-j['neck_top'][i] for i in range(3))
    ell('ink', 'head', j['head_center'], hr, forward=(0, -1, 0), up=head_bone_dir)
    if 'long_hair' in outfit:
        back = _v(j['head_center'], (0, hr[1]*.55, 0))
        loft('hair', [_v(back, (0, 0, hr[2]*.6)), back, _v(back, (0, hr[1]*.25, -hr[2]*1.3)),
                      _v(back, (0, hr[1]*.35, -hr[2]*2.3))],
             [(hr[0]*1.02, hr[1]*.6), (hr[0]*1.05, hr[1]*.62), (hr[0]*.95, hr[1]*.45), (hr[0]*.6, hr[1]*.2)],
             [(0., 'head'), (.6, 'head'), (1., 'neck')])
    if 'headband' in outfit:
        ell('cloth', 'head', _v(j['head_center'], (0, 0, hr[2]*.25)), (hr[0]*1.06, hr[1]*1.06, hr[2]*.22))
    # eyes: two white dots on the face (observed on most sprites)
    fwd = (0., -1., 0.)
    for sx in (-1, 1):
        eye = _v(j['head_center'], (sx*hr[0]*.38, -hr[1]*.86, hr[2]*.15))
        ell('eye', 'head', eye, (hr[0]*.16, hr[1]*.07, hr[2]*.13), forward=fwd)
    # arms
    for side, _ in SIDES:
        s, e, w, h = j[f'shoulder_{side}'], j[f'elbow_{side}'], j[f'wrist_{side}'], j[f'hand_{side}']
        au, af = D['arm_r']
        loft('ink', [s, _lerp(s, e, .5), e, _lerp(e, w, .5), w],
             [(au*H, au*H), (au*H*.92, au*H*.9), (af*H*1.05, af*H*1.05), (af*H, af*H), (af*H*.75, af*H*.75)],
             [(0., f'arm_{side}_upper'), (.4, f'arm_{side}_upper'), (.6, f'arm_{side}_lower'), (1., f'arm_{side}_lower')])
        hd = tuple(h[i]-w[i] for i in range(3))
        ell('ink', f'hand_{side}', _lerp(w, h, .55), (af*H*.95, D['hand']*.62, af*H*.55), forward=hd)
    # legs + feet
    for side, _ in SIDES:
        hp, kn, an, toe = j[f'hip_{side}'], j[f'knee_{side}'], j[f'ankle_{side}'], j[f'toe_{side}']
        lt, ls = D['leg_r']
        loft('ink', [_v(hp, (0, 0, H*.02)), _lerp(hp, kn, .5), kn, _lerp(kn, an, .5), an],
             [(lt*H*1.1, lt*H*1.1), (lt*H, lt*H), (ls*H*1.05, ls*H*1.05), (ls*H, ls*H), (ls*H*.72, ls*H*.72)],
             [(0., 'pelvis'), (.12, f'leg_{side}_upper'), (.45, f'leg_{side}_upper'), (.55, f'leg_{side}_lower'),
              (1., f'leg_{side}_lower')])
        ell('ink', f'leg_{side}_lower', _lerp(an, toe, .45), (ls*H*.9, D['foot_len']*.55, D['foot_h']*.8),
            forward=tuple(toe[i]-an[i] for i in range(3)))
    # outfits
    if 'poncho' in outfit:
        top = _v(j['chest_top'], (0, 0, -H*.01))
        knee_mid = _lerp(j['knee_L'], j['knee_R'], .5)
        hem = _v(knee_mid, (H*.06, 0, H*.02))           # observed flare to one side
        loft('cloth', [_v(top, (0, 0, H*.035)), top, _lerp(top, hem, .35), _lerp(top, hem, .75), hem],
             [(D['chest'][1]*H*.6, D['chest'][1]*H*.6), (H*.16, H*.09), (H*.2, H*.12), (H*.24, H*.14),
              (H*.27, H*.15)],
             [(0., 'neck'), (.2, 'chest'), (.6, 'spine'), (1., 'spine')])
    if 'dress' in outfit:
        waist_p = j['spine_top']
        knee_mid = _lerp(j['knee_L'], j['knee_R'], .5)
        loft('cloth', [_v(waist_p, (0, 0, H*.02)), waist_p, _lerp(waist_p, knee_mid, .5), _v(knee_mid, (0, 0, -H*.02))],
             [(waist[0]*H*1.05, waist[1]*H*1.05), (waist[0]*H*1.15, waist[1]*H*1.15), (H*.12, H*.1), (H*.15, H*.12)],
             [(0., 'spine'), (.3, 'pelvis'), (1., 'pelvis')])
    # props
    prop = spec.get('prop') or ''
    if 'bottle_R' in prop or 'glass_R' in prop:
        w, h = j['wrist_R'], j['hand_R']
        grip = _lerp(w, h, .7)
        if 'bottle_R' in prop:
            loft('glass', [_v(grip, (0, 0, -H*.06)), grip, _v(grip, (0, 0, H*.06)), _v(grip, (0, 0, H*.11))],
                 [(H*.022, H*.022), (H*.024, H*.024), (H*.012, H*.012), (H*.009, H*.009)], 'hand_R')
        else:
            loft('glass', [_v(grip, (0, 0, H*.01)), _v(grip, (0, 0, H*.07))],
                 [(H*.022, H*.022), (H*.028, H*.028)], 'hand_R')
    if prop == 'bottle_ground':
        base = _v(j['pelvis'], (H*.2, -H*.05, -j['pelvis'][2]))
        loft('glass', [base, _v(base, (0, 0, H*.12)), _v(base, (0, 0, H*.17)), _v(base, (0, 0, H*.21))],
             [(H*.03, H*.03), (H*.03, H*.03), (H*.012, H*.012), (H*.01, H*.01)], 'root')
    if 'stool' in prop:
        seat = _v(j['pelvis'], (0, H*.02, -H*.05))
        ell('prop', 'root', seat, (H*.13, H*.13, H*.025), forward=(0, -1, 0))
        for k in range(3):
            a = math.radians(90 + k*120)
            top_leg = _v(seat, (math.cos(a)*H*.09, math.sin(a)*H*.09, 0))
            foot = (seat[0]+math.cos(a)*H*.13, seat[1]+math.sin(a)*H*.13, 0.)
            loft('prop', [top_leg, foot], [(H*.012, H*.012), (H*.01, H*.01)], 'root')
    return out
