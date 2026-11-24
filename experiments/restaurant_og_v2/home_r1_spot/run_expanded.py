"""Actuator-only shared-clock physical cooperation in full scaled rs_garden."""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
import mujoco
import house_demo as h
import expanded_garden as garden

HERE=Path(__file__).resolve().parent
OUT=HERE/'expanded'
sys.path.insert(0,str(HERE.parent))
from navigation import CollisionGrid

class GardenCollisionGrid(CollisionGrid):
    """Filter genuinely remote trees before invoking the shared static A*."""
    def __init__(self,obstacles,bounds,resolution=.08,radius=.30):
        x0,y0,x1,y1=bounds
        nearby=(b for b in obstacles if
                b[2]+radius>x0 and b[0]-radius<x1 and
                b[3]+radius>y0 and b[1]-radius<y1)
        super().__init__(nearby,bounds,resolution=resolution,radius=radius)

def run(seconds=300):
    h.build_scene=garden.build
    h.SCENE=garden.OUTPUT
    h.R1_START=garden.R1_START
    h.R1_GOAL=garden.R1_DOCK
    h.R1_FINAL=garden.STAGE
    h.SPOT_START=garden.SPOT_START
    h.SPOT_GOAL=garden.SPOT_DOCK
    h.WORK_ORIGIN=garden.STAGE-np.array([.10,0.])
    h.RIGHT_GRASP_X_BIAS=0.
    # The full-scene right-pad double-contact is fragile. Validate the left
    # contact task only; do not imply the right item was manipulated.
    h.ACTIVE_SIDES=('left',)
    h.GRID_CLASS=GardenCollisionGrid
    h.NAV_BOUNDS=(-8.,-16.,8.,17.)
    # Audit ONLY actual physical world-frame wall/furniture proxy contacts;
    # source visual-only OG geoms are not silently treated as rigid solids.
    garden.build()
    model=mujoco.MjModel.from_xml_path(str(garden.OUTPUT))
    h.SCENE_OBSTACLE_NAMES=[model.geom(i).name for i in range(model.ngeom)
                            if (model.geom(i).name or '').startswith('garden_collision_')]
    result=h.run(seconds,output_dir=OUT,require_delivery_before_grasp=True,
                 stop_on_success=True)
    (OUT/'scene_manifest.json').write_text((HERE/'expanded_scene_manifest.json').read_text())
    print(json.dumps({k:v for k,v in result.items() if k not in ('final','initial','r1_ik_errors')},
                     ensure_ascii=False,indent=2))
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seconds',type=float,default=300.)
    args=parser.parse_args()
    run(args.seconds)
