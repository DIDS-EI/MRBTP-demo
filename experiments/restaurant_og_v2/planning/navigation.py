"""Shared static collision-grid A* for restaurant, logistics and roofless home.

Only scene geometry with real contact masks is admitted. This is a path planner,
not a motion controller: execute returned waypoints through each robot's actuators
and audit full robot geometry in MuJoCo. Never clear walls in the grid unless the
corresponding wall geometry contains an actual gap in the MJCF.
"""
from __future__ import annotations
import heapq
import math
import numpy as np
import mujoco

GROUND = {'ground', 'floor', 'walkway', 'garden_ground'}
CORNERS = np.array([[x, y, z] for x in (-1., 1.) for y in (-1., 1.) for z in (-1., 1.)])

class NavigationError(ValueError):
    pass

class CollisionGrid:
    def __init__(self, obstacles, bounds, resolution=.08, radius=.30):
        """obstacles: iterable (xmin,ymin,xmax,ymax) in world meters."""
        if radius < 0 or resolution <= 0:
            raise ValueError('invalid grid resolution or robot radius')
        self.bounds = tuple(float(x) for x in bounds)  # xmin, ymin, xmax, ymax
        x0,y0,x1,y1=self.bounds
        self.res = float(resolution)
        self.radius = float(radius)
        self.width=int(math.ceil((x1-x0)/self.res))
        self.height=int(math.ceil((y1-y0)/self.res))
        self.grid=np.zeros((self.height,self.width),dtype=bool)
        self.obstacles=list(obstacles)
        for ax,ay,bx,by in self.obstacles:
            c0=max(0,math.floor((ax-radius-x0)/self.res))
            c1=min(self.width,math.ceil((bx+radius-x0)/self.res))
            r0=max(0,math.floor((ay-radius-y0)/self.res))
            r1=min(self.height,math.ceil((by+radius-y0)/self.res))
            self.grid[r0:r1,c0:c1]=True

    @classmethod
    def from_mujoco(cls, model, data, bounds, *, radius=.30, resolution=.08,
                    z_min=.04, z_max=.50, ignore=()):
        """World AABBs of fixed contact geoms in [z_min,z_max].

        Excludes all dynamic robots and task bodies by requiring static worldbody
        descendants (body_dofnum==0 and body_weldid==0); only explicitly named
        ground planes/surfaces are ignored. For a curated house, pass immutable
        wall/furniture geom name prefixes through `only` to avoid table-top
        support boxes being treated as floor-level navigation obstacles.
        """
        boxes=[]
        for gid in range(model.ngeom):
            name=model.geom(gid).name or ''
            if name in GROUND or (ignore and name.startswith(tuple(ignore))):
                continue
            if not (model.geom_contype[gid] and model.geom_conaffinity[gid]):
                continue
            body=int(model.geom_bodyid[gid])
            if body != 0 and (model.body_dofnum[body] or model.body_weldid[body] != 0):
                continue
            if model.geom_type[gid]==mujoco.mjtGeom.mjGEOM_PLANE:
                continue
            center=model.geom_aabb[gid,:3];half=model.geom_aabb[gid,3:]
            corners=(center+CORNERS*half)@data.geom_xmat[gid].reshape(3,3).T+data.geom_xpos[gid]
            low,high=corners.min(axis=0),corners.max(axis=0)
            if high[2] <= z_min or low[2] >= z_max:
                continue
            boxes.append((float(low[0]),float(low[1]),float(high[0]),float(high[1])))
        return cls(boxes,bounds,resolution,radius)

    def cell(self,xy):
        x,y=xy[:2];x0,y0,_,_=self.bounds
        return math.floor((y-y0)/self.res),math.floor((x-x0)/self.res)

    def xy(self,cell):
        row,col=cell;x0,y0,_,_=self.bounds
        return np.array((x0+(col+.5)*self.res,y0+(row+.5)*self.res))

    def free(self,cell):
        row,col=cell
        return 0<=row<self.height and 0<=col<self.width and not self.grid[row,col]

    def segment_free(self,a,b):
        length=float(np.linalg.norm(np.asarray(b)[:2]-np.asarray(a)[:2]))
        return all(self.free(self.cell((1-t)*np.asarray(a)[:2]+t*np.asarray(b)[:2]))
                   for t in np.linspace(0,1,max(2,math.ceil(length/(self.res*.4))+1)))

    def plan(self,start,goal):
        start=np.asarray(start,dtype=float)[:2];goal=np.asarray(goal,dtype=float)[:2]
        src,dst=self.cell(start),self.cell(goal)
        if not self.free(src) or not self.free(dst):
            raise NavigationError(f'physical start/goal overlaps inflated obstacle: {src} -> {dst}')
        queue=[(0.,src)];best={src:0.};previous={}
        while queue:
            priority,cur=heapq.heappop(queue)
            if cur==dst:break
            for dr in (-1,0,1):
                for dc in (-1,0,1):
                    if not dr and not dc:continue
                    nxt=(cur[0]+dr,cur[1]+dc)
                    if not self.free(nxt):continue
                    if dr and dc and (not self.free((cur[0]+dr,cur[1])) or
                                      not self.free((cur[0],cur[1]+dc))):continue
                    cost=best[cur]+math.hypot(dr,dc)
                    if cost>=best.get(nxt,float('inf')):continue
                    best[nxt]=cost;previous[nxt]=cur
                    heapq.heappush(queue,(cost+math.dist(nxt,dst),nxt))
        if dst not in best:
            raise NavigationError(f'no free path {src} -> {dst}')
        cells=[dst]
        while cells[-1]!=src:cells.append(previous[cells[-1]])
        cells.reverse()
        points=[start]+[self.xy(cell) for cell in cells[1:-1]]+[goal]
        # Skip only visible, collision-checked segments; never cut a corner.
        pruned=[points[0]];i=0
        while i<len(points)-1:
            j=len(points)-1
            while j>i+1 and not self.segment_free(points[i],points[j]):j-=1
            pruned.append(points[j]);i=j
        dense=[pruned[0]]
        for a,b in zip(pruned,pruned[1:]):
            n=max(1,math.ceil(np.linalg.norm(b-a)/.14))
            dense.extend((a+(b-a)*t/n) for t in range(1,n+1))
        if not all(self.segment_free(a,b) for a,b in zip(dense,dense[1:])):
            raise NavigationError('post-smoothed path crosses occupied cell')
        return np.asarray(dense)

    def audit(self,path):
        return {'waypoints':len(path),'length_m':float(np.linalg.norm(np.diff(path,axis=0),axis=1).sum()),
                'radius_m':self.radius,'resolution_m':self.res,
                'blocked_cells':int(self.grid.sum()),'total_cells':int(self.grid.size),
                'segments_free':all(self.segment_free(a,b) for a,b in zip(path,path[1:]))}
