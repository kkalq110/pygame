"""Shared solid-house plans: Blender meshes and runtime boxes use one source."""
import math


SHOP_KINDS=('shop','tool','skill','smith')
INN_STEP=.85               # four landings: .99 / 1.84 / 2.69 / 3.54
INN_UPPER_Z=3.54           # upper floor top (local z)
INN_UPPER_FROM=.9          # upper floor spans local y .9 .. depth/2


def inn_points(building):
    """World positions for the core: upstairs respawn (feet) + heading, storage chest, counter."""
    w,d=building['width'],building['depth']
    return dict(respawn=to_world(building,(w/2-2.6,d/2-1.7,INN_UPPER_Z)),respawn_heading=building['heading'],
                chest=to_world(building,(w/2-1.2,d/2-.8,INN_UPPER_Z)),counter=to_world(building,(w/2-1.6,-d*.15,.14)))
STORAGE_CHEST = (0., 2., .14)


def to_world(building,point):
    angle=math.radians(building.get('heading',0));c,s=math.cos(angle),math.sin(angle)
    x,y,z=point;px,py,pz=building['pos']
    return (px+c*x-s*y,py+s*x+c*y,pz+z)


def to_local(building,point):
    px,py,pz=building['pos'];x,y,z=point
    angle=math.radians(building.get('heading',0));c,s=math.cos(angle),math.sin(angle)
    return (c*(x-px)+s*(y-py),-s*(x-px)+c*(y-py),z-pz)


def doorway(building,outside=.6):
    return to_world(building,(building.get('door_x',0.),-building['depth']/2-outside,.14))


def contains(building,point,margin=.12):
    x,y,z=to_local(building,point)
    return abs(x)<building['width']/2-margin and abs(y)<building['depth']/2-margin and -.15<z<building['height']-.1


def parts(building):
    """Named closed boxes; apertures remain real gaps through all wall layers."""
    w,d,h=building['width'],building['depth'],building['height'];t=.23;floor=.14
    result=[]
    def add(name,pos,size,material='plaster',solid=True):
        result.append(dict(name=name,pos=pos,size=size,material=material,solid=solid))
    add('Floor',(0,0,.03),(w,d,.22),'wood')
    add('Ceiling',(0,0,h+.04),(w+.12,d+.12,.18),'wood')
    def wall(name,length,fixed,axis,holes):
        xs=sorted({-length/2,length/2,*[v for a,b,z0,z1 in holes for v in (a,b)]})
        zs=sorted({floor,h,*[v for a,b,z0,z1 in holes for v in (z0,z1)]})
        for i,(a,b) in enumerate(zip(xs,xs[1:])):
            for j,(z0,z1) in enumerate(zip(zs,zs[1:])):
                if b-a<.01 or z1-z0<.01:continue
                x=(a+b)/2;z=(z0+z1)/2
                if any(aa<x<bb and za<z<zb for aa,bb,za,zb in holes):continue
                pos=(x,fixed,z) if axis=='x' else (fixed,x,z)
                size=(b-a,t,z1-z0) if axis=='x' else (t,b-a,z1-z0)
                add(name+str(i)+'_'+str(j),pos,size)
        for i,(a,b,z0,z1) in enumerate(holes):
            if z0<=floor+.01:continue
            pos=((a+b)/2,fixed,(z0+z1)/2) if axis=='x' else (fixed,(a+b)/2,(z0+z1)/2)
            size=(b-a,.045,z1-z0) if axis=='x' else (.045,b-a,z1-z0)
            add(name+'WindowPane'+str(i),pos,size,'clear_glass')
            for value in (a,b):
                p=(value,fixed,(z0+z1)/2) if axis=='x' else (fixed,value,(z0+z1)/2)
                size=(.10,.30,z1-z0+.15) if axis=='x' else (.30,.10,z1-z0+.15)
                add(name+'WindowJamb'+str(i)+str(value),p,size,'wood',False)
            for value in (z0,z1,(z0+z1)/2):
                p=((a+b)/2,fixed,value) if axis=='x' else (fixed,(a+b)/2,value)
                size=(b-a+.12,.30,.10) if axis=='x' else (.30,b-a+.12,.10)
                add(name+'WindowRail'+str(i)+str(value),p,size,'wood',False)
    dw=building.get('door_width',2.15);dh=building.get('door_height',2.85);dx=building.get('door_x',0.)
    # front_windows: [(centre_x, width, z0, z1)] e.g. home 2123: big window right of the door
    front=[(dx-dw/2,dx+dw/2,floor,dh)]+[(c-ww/2,c+ww/2,z0,z1) for c,ww,z0,z1 in building.get('front_windows',[])]
    wall('Front',w,-d/2,'x',front)
    shop=building.get('interior') in SHOP_KINDS
    # [fa5YuBMMcn8 4:40-5:30] shops: window on the back-right, goods board on the back-left wall
    wall('Back',w,d/2,'x',[(w/2-2.9,w/2-1.3,1.55,3.0)] if shop else [(-1.1,1.1,1.55,3.15)])
    wall('Left',d,-w/2,'y',[(-1.0,1.0,1.55,3.15)])
    wall('Right',d,w/2,'y',[(-1.0,1.0,1.55,3.15)])
    add('Threshold',(dx,-d/2-.23,.055),(dw+.18,.64,.15),'masonry')
    for x in (dx-dw/2-.08,dx+dw/2+.08):add('DoorFrame'+str(x),(x,-d/2-.04,dh/2),(.16,.32,dh),'wood',False)
    add('DoorLintel',(dx,-d/2-.04,dh),(dw+.4,.32,.18),'wood',False)
    # The open leaf lies against the inner side of the wall, never in the gap.
    leaf=-1 if building.get('door_leaf')=='left' else 1
    add('OpenDoorLeaf',(dx+leaf*(dw/2+.14),-d/2+dw/2,.14+(dh-.2)/2),(.12,dw,dh-.2),'wood')
    for x in (-w/2+.13,w/2-.13):
        for y in (-d/2+.13,d/2-.13):add('CornerPost'+str(x)+str(y),(x,y,h/2),(.18,.18,h),'wood',False)
    kind=building.get('interior','home')
    if kind=='home':
        add('Bed',(w*.25,d*.22,.37),(2.35,1.45,.64),'wood')
        add('Mattress',(w*.25,d*.22,.76),(2.25,1.35,.24),'linen',False)
        add('Blanket',(w*.25-.3,d*.22,.90),(1.5,1.32,.10),'cloth',False)
        add('Pillow',(w*.25+.72,d*.22,.94),(.55,1.10,.18),'linen',False)
        add('BedsideChest',(w*.31,-.1,.52),(.8,.65,.85),'wood')
        add('SmallTable',(-w*.29,d*.28,.80),(1.45,.85,.14),'table_wood')
        for dx in (-.54,.54):
            for dy in (-.30,.30):add('TableLeg'+str(dx)+str(dy),(-w*.29+dx,d*.28+dy,.42),(.10,.10,.76),'wood')
    elif kind in SHOP_KINDS:
        # Keep the walking space clear and mount the merchandise on the rear wall.
        add('Counter',(w/2-1.6,d*.08,.6),(.9,d*.46,1.0),'wood')
        add('CounterTop',(w/2-1.6,d*.08,1.13),(1.05,d*.5,.08),'table_wood',False)
        add('CounterPlate',(w/2-2.08,d*.08,.75),(.04,.9,.38),'linen',False)
        bw=min(w*.55,w-4.2);bx=-w/2+.35+bw/2;by=d/2-.18
        add('WareBoard',(bx,by,2.05),(bw,.06,1.9),'cloth',False)
        add('PlantPot',(-w/2+.55,-d/2+.75,.36),(.5,.5,.45),'masonry')
        add('PlantLeaves',(-w/2+.55,-d/2+.75,.95),(.62,.62,.8),'cloth',False)
    elif kind=='cannon':
        # F-2 SQ7 workshop: a big cannon on a carriage aimed at the back wall's high window, a workbench left.
        add('CannonCarriage',(w*.12,d*.12,.45),(2.2,2.6,.9),'wood')
        for k in range(5):                                   # barrel built from stepped boxes, rising to the back
            add('CannonBarrel'+str(k),(w*.12,d*.12+.2+k*.55,1.05+k*.32),(1.0-.08*k,.6,1.0-.08*k),'iron',False)
        add('Workbench',(-w/2+1.2,0,.5),(1.4,3.,1.),'wood')
    elif kind=='inn':
        # Two-storey inn (2026-11-29, B-1): counter on the right like the shops, a stair of four jumpable
        # 0.85 m landings along the left wall (single jump <= 3 m, no step-up in the controller) up to an
        # upper floor over the back half; bed and storage chest upstairs, where the inn respawn point is.
        add('Counter',(w/2-1.6,-d*.15,.6),(.9,d*.3,1.0),'wood')
        add('CounterTop',(w/2-1.6,-d*.15,1.13),(1.05,d*.34,.08),'table_wood',False)
        for k in range(4):
            top=.14+INN_STEP*(k+1)
            add('InnStair'+str(k),(-w/2+1.0,-d/2+1.8+k*1.3,top/2),(1.6,1.3,top),'wood')
        add('InnUpperFloor',(0,(INN_UPPER_FROM+d/2)/2,INN_UPPER_Z-.1),(w,d/2-INN_UPPER_FROM,.2),'wood')
        add('InnRail',(.9,INN_UPPER_FROM+.05,INN_UPPER_Z+.5),(w-2.6,.08,.08),'wood',False)
        add('InnBed',(-w*.18,d/2-1.2,INN_UPPER_Z+.32),(2.3,1.4,.6),'linen')
        add('InnChestCollider',(w/2-1.2,d/2-.8,INN_UPPER_Z+.35),(1.1,.7,.7),'wood')   # collision only: root places storage_chest.glb
    elif kind in ('storage','gym'):
        add('Shelf',(-w*.40,d*.12,1.25),(.55,d*.55,2.2),'wood')
        if kind=='storage':
            for x,y in [(-2,1.5),(2,1.2)]:add('StorageCrate'+str(x),(x,y,.65),(1.15,1.0,1.1),'wood')
            x, y, z = STORAGE_CHEST
            add('EquipmentChestCollider',(x,y,z+.41),(1.24,.91,.82),'wood')
        if kind=='gym':
            add('WeightRack',(w*.29,d*.21,.6),(1.8,1.0,.95),'iron')
            add('TrainingMat',(0,0,.17),(2.8,2.4,.06),'cloth',False)
    elif kind=='tavern':
        add('Bar',(0,d*.30,.70),(w*.65,.9,1.12),'wood')
    elif kind=='chapel':
        add('Altar',(0,d*.31,.76),(2.8,1.1,1.25),'marble')
        for x in (-w*.28,w*.28):
            for y in (-.7,1.1):add('Pew'+str(x)+str(y),(x,y,.55),(2.0,.6,.8),'wood')
    return result


def world_box(building,part):
    x,y,z=to_world(building,part['pos']);w,d,h=part['size']
    if round(building.get('heading',0)/90)%2:w,d=d,w
    return x,y,w,d,z+h/2,h
