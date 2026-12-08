"""Shared, exact triangle interpolation for rendered and physical 3-D terrain."""
from dataclasses import dataclass,field
import math


@dataclass(frozen=True)
class HeightField:
    x:float
    y:float
    width:float
    depth:float
    rows:tuple
    minimum:float=field(init=False)
    maximum:float=field(init=False)

    def __post_init__(self):
        if self.width<=0 or self.depth<=0 or len(self.rows)<2 or len(self.rows[0])<2:
            raise ValueError('Terrain requires positive dimensions and at least a 2x2 grid')
        if any(len(row)!=len(self.rows[0]) for row in self.rows):raise ValueError('Unequal terrain rows')
        flat=[z for row in self.rows for z in row]
        if not all(math.isfinite(z) for z in flat):raise ValueError('Non-finite terrain height')
        object.__setattr__(self,'minimum',min(flat));object.__setattr__(self,'maximum',max(flat))

    @classmethod
    def from_record(cls,p):
        return cls(p['x'],p['y'],p['width'],p['depth'],tuple(tuple(row) for row in p['heightfield']))

    def height_at(self,x,y):
        ny=len(self.rows);nx=len(self.rows[0])
        gx=max(0.,min(nx-1.,(x-self.x+self.width/2)/self.width*(nx-1)))
        gy=max(0.,min(ny-1.,(y-self.y+self.depth/2)/self.depth*(ny-1)))
        ix=min(nx-2,int(gx));iy=min(ny-2,int(gy));u=gx-ix;v=gy-iy
        a,b=self.rows[iy][ix:ix+2];c,d=self.rows[iy+1][ix:ix+2]
        # Mesh diagonal is bottom-left -> top-right, matching the Blender mesh.
        return a+(b-a)*u+(d-b)*v if u>=v else a+(d-c)*u+(c-a)*v

    def camera_entry(self,start,end,padding=.18):
        """Find the first terrain crossing, then refine it to sub-centimetres."""
        def inside(t):
            x=start[0]+(end[0]-start[0])*t;y=start[1]+(end[1]-start[1])*t
            z=start[2]+(end[2]-start[2])*t
            return abs(x-self.x)<=self.width/2 and abs(y-self.y)<=self.depth/2 and z<=self.height_at(x,y)+padding
        distance=math.dist(start,end);steps=max(8,math.ceil(distance/.25));last=0.
        if inside(0):return 0.
        for i in range(1,steps+1):
            t=i/steps
            if inside(t):
                lo,hi=last,t
                for _ in range(9):
                    mid=(lo+hi)/2
                    if inside(mid):hi=mid
                    else:lo=mid
                return hi
            last=t
        return None

    def constrain_motion(self,start,end,grounded=False,max_slope=1.2):
        """Sweep feet against solid terrain; jumping may clear a ledge.

        A heightfield is a solid landscape, not an invisible floor that can
        teleport a falling character onto a cliff above their feet.
        """
        dx=end[0]-start[0];dy=end[1]-start[1]
        length=math.hypot(dx,dy)
        if length<1e-8:return (end[0],end[1]),None
        h0=self.height_at(start[0],start[1])
        def safe(t):
            x=start[0]+dx*t;y=start[1]+dy*t
            if abs(x-self.x)>self.width/2 or abs(y-self.y)>self.depth/2:return True
            height=self.height_at(x,y)
            if grounded:
                # The incline limit is independent of render FPS/step size.
                return height-h0<=length*t*max_slope+1e-6
            if end[2]<=start[2] and height<=start[2]+.025:
                return True  # descending onto this surface is a landing
            feet=start[2]+(end[2]-start[2])*t
            return height<=feet+.025
        # A spawn recovery is handled by the vertical resolver, not a horizontal
        # sweep with no valid starting point.
        if not safe(0.):return (start[0],start[1]),None
        previous=0.
        for i in range(1,max(1,math.ceil(length/.06))+1):
            t=i/max(1,math.ceil(length/.06))
            if safe(t):previous=t;continue
            lo,hi=previous,t
            for _ in range(12):
                mid=(lo+hi)/2
                if safe(mid):lo=mid
                else:hi=mid
            x=start[0]+dx*lo;y=start[1]+dy*lo
            gx=self.height_at(x+.03,y)-self.height_at(x-.03,y)
            gy=self.height_at(x,y+.03)-self.height_at(x,y-.03)
            norm=math.hypot(gx,gy)
            normal=(-gx/norm,-gy/norm) if norm>1e-7 else (-dx/length,-dy/length)
            return (x,y),normal
        return (end[0],end[1]),None
