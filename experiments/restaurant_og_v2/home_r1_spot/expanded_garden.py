"""Preserve rs_garden's complete interior and yard, enlarged 1.5x.

Only 5 ceiling bodies and the roof are removed for visibility. Original bodies,
textures, meshes, landscape and relative poses otherwise stay intact. Explicit
world-frame box collision proxies are added for structural walls and low static
furniture; they share the collision grid used by both physical controllers.
"""
from __future__ import annotations
import argparse
import copy
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import mujoco
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
SOURCE=Path('/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/rs_garden_mujoco/rs_garden.xml')
BASE=HERE/'house.xml'
OUTPUT=HERE/'expanded_garden.xml'
SCALE=1.5
R1_START=np.array([-2.10,-4.55])
R1_DOCK=np.array([-2.10,-9.70])
SPOT_START=np.array([-3.00,-10.80])
SPOT_DOCK=np.array([-3.00,-10.20])
STAGE=np.array([-2.0,-9.70])
CEILING_PREFIXES=('ceilings_','roof_')
CORNERS=np.array([[x,y,z] for x in (-1,1) for y in (-1,1) for z in (-1,1)])

def vector(text):return np.fromstring(text,sep=' ')
def fmt(vals):return ' '.join(f'{float(v):.9g}' for v in vals)

def original_bounds(model,data,g):
    bb=model.geom_aabb[g]
    pts=(bb[:3]+CORNERS*bb[3:])@data.geom_xmat[g].reshape(3,3).T+data.geom_xpos[g]
    return pts.min(0),pts.max(0)

def scaled_original():
    root=ET.parse(SOURCE).getroot()
    root.set('model','full_rs_garden_1p5_r1_spot')
    comp=root.find('compiler');comp.set('meshdir',str((SOURCE.parent/'assets/meshes').resolve()))
    comp.set('texturedir',str((SOURCE.parent/'assets/tex').resolve()))
    option=root.find('option')
    option.set('timestep','.002')
    option.set('integrator','implicitfast')
    option.set('iterations','60')
    option.set('tolerance','1e-8')
    assets=root.find('asset')
    for a in assets:
        if a.tag=='mesh':
            a.set('scale',fmt(vector(a.get('scale','1 1 1'))*SCALE))
        if a.get('file'):
            f=Path(a.get('file'))
            if not f.is_absolute():a.set('file',str((SOURCE.parent/('assets/meshes' if a.tag=='mesh' else 'assets/tex')/f).resolve()))
    world=root.find('worldbody')
    removed=[]
    for body in list(world.findall('body')):
        if body.get('name','').startswith(CEILING_PREFIXES):
            removed.append(body.get('name'));world.remove(body)
    assert len(removed)==6,removed
    # Original MJCF bodies are fixed OG material instances. Scale positions and
    # the existing mesh assets uniformly; do not re-place any source furniture.
    for body in world.findall('body'):
        for e in body.iter():
            if e.get('pos') is not None:e.set('pos',fmt(vector(e.get('pos'))*SCALE))
            if e.get('size') is not None and e.tag=='geom' and e.get('type')!='mesh':
                e.set('size',fmt(vector(e.get('size'))*SCALE))
    ground=world.find('geom[@name="ground"]')
    # The original visual ground was already a plane; retain it for actual
    # ground contacts. Do not accidentally collide decorative meshes.
    ground.set('friction','1.1 .02 .002')
    head=root.find('visual/headlight')
    if head is not None:head.set('diffuse','.32 .32 .32');head.set('specular','.03 .03 .03')
    return root,removed

def static_collision_proxies(root):
    """Conservative world-frame colliders from original OG geometry.

    Wall spans with real openings are split at measured original mesh door
    apertures, never cleared in the planner after stamping. Other low furniture
    uses scaled AABB conservative footprint; canopy geometry is represented as
    trunk disks only. Proxy collisions do not mutate original visual meshes.
    """
    original=mujoco.MjModel.from_xml_path(str(SOURCE))
    data=mujoco.MjData(original);mujoco.mj_forward(original,data)
    world=root.find('worldbody')
    added=[]
    def add(name,lo,hi):
        lo=np.asarray(lo,dtype=float)*SCALE;hi=np.asarray(hi,dtype=float)*SCALE
        if np.any(hi[:2]-lo[:2]<.004):return
        center=(lo+hi)/2;half=(hi-lo)/2
        # low obstacles: ground-level proxy tall enough for arm and quadruped.
        half[2]=max(.05,half[2]);
        ET.SubElement(world,'geom',name=f'garden_collision_{name}_{len(added)}',type='box',
            pos=fmt(center),size=fmt(half),contype='3',conaffinity='3',
            rgba='0 0 0 0',group='3',friction='1 .02 .002')
        added.append(name)
    skip={'ground','roof_cpxkyn_0'}
    low_floor=('floors_','lawn_','driveway_','background_','carpet_','ceilings_','roof_','window_','spotlight_','picture_','plate_','table_lamp_','wall_nail_')
    for gid in range(original.ngeom):
        body=original.body(int(original.geom_bodyid[gid])).name or ''
        if body in skip or body.startswith(low_floor) or body.startswith(('door_','gate_')):
            continue
        lo,hi=original_bounds(original,data,gid)
        if hi[2]<.06 or lo[2]>.90:continue
        if body.startswith('tree_') or body.startswith('bush_') or body.startswith('pot_plant_'):
            # Tree/bush quads span meters; only small physical trunks are obstacles.
            xy=data.xpos[original.geom_bodyid[gid],:2];radius=.18 if body.startswith('bush_') else .30
            add(body,(* (xy-radius),0),(*(xy+radius),.8))
            continue
        if body.startswith('walls_rmyocr_0'):
            # OG mesh has two physical doorway voids; open static door panels
            # remain visible rotated aside, the wall geometry itself is split.
            x0,x1=lo[0],hi[0]
            gaps=[(-1.71,-.82),(1.829,2.609)]
            parts=[(x0,gaps[0][0]),(gaps[0][1],gaps[1][0]),(gaps[1][1],x1)]
            for k,(a,b) in enumerate(parts):
                add(body+f'_wall{k}',(a,lo[1],0),(b,hi[1],2.15))
            continue
        if body.startswith('walls_veyrhp_0'):
            for k,(a,b) in enumerate(((lo[0],-1.811),(-.951,hi[0]))):
                add(body+f'_wall{k}',(a,lo[1],0),(b,hi[1],2.15))
            continue
        # All other original walls, inside and exterior, remain obstacles.
        if body.startswith('walls_'):
            add(body,(lo[0],lo[1],0),(hi[0],hi[1],2.15))
            continue
        # garden tree boundary strip is visual; explicit trunks and retained
        # original indoor furnishings cover the intended navigation regions.
        if body.startswith('rail_fence_'):
            # A single U-shaped fence mesh has a 11x24m AABB; stamping its
            # convex bounding rectangle would fill the ENTIRE yard. Replace
            # with four narrow perimeter segments around the true estate.
            continue
        if body.startswith(('fence_','pillar_')):
            add(body,(lo[0],lo[1],0),(hi[0],hi[1],1.0))
            continue
        # Furniture bottom may start slightly above ground; conservatively
        # stamp its footprint down to z=0 so the planner and collider agree.
        if -5.0<lo[0]<5 and -5<lo[1]<13 and hi[2]>.12 and not body.startswith('tree_'):
            add(body,(lo[0],lo[1],0),(hi[0],hi[1],min(max(hi[2],.2),1.25)))
    # Four actual boundary strips rather than the fence mesh's filled AABB.
    for name,lo,hi in (('west_fence',(-6,-10.18,0),(-5.84,14.08,1.3)),
                       ('east_fence',(4.82,-10.18,0),(4.98,14.08,1.3)),
                       ('south_fence',(-5.84,-10.18,0),(4.82,-10.02,1.3)),
                       ('north_fence',(-5.84,13.92,0),(4.82,14.08,1.3))):
        add(name,lo,hi)
    return added

def build():
    root,removed=scaled_original()
    house=ET.parse(BASE).getroot()
    world=root.find('worldbody');assets=root.find('asset')
    names={(e.tag,e.get('name')) for e in assets}
    for a in house.find('asset'):
        if a.get('name','').startswith('home_'):continue
        if (a.tag,a.get('name')) in names:continue
        assets.append(copy.deepcopy(a))
    for section in ('default','contact','actuator'):
        source=house.find(section)
        if source is None:continue
        dest=root.find(section)
        if dest is None:dest=ET.SubElement(root,section)
        for e in source:dest.append(copy.deepcopy(e))
    old=house.find('worldbody')
    # The earlier shelf demo clamps the R1 base servo to +/-2m; a garden
    # navigation trip of 5.15m needs only a wider target range, not a pose
    # write or a stronger motor. Physics is still advanced by mj_step.
    for axis in ('x','y'):
        root.find(f"./actuator/position[@name='servo_base_{axis}']").set('ctrlrange','-20 20')
    r1=copy.deepcopy(old.find('body[@name="base_link"]'))
    r1.set('pos',fmt((*R1_START,0)))
    spot=copy.deepcopy(old.find('body[@name="spot_body"]'))
    spot.set('pos',fmt((*SPOT_START,.46)))
    for b in (r1,spot):world.append(b)
    # Original doors are retained; open each visual panel ~75deg around its
    # own pivot without deleting the surrounding original wall material.
    for b in world.findall('body'):
        if not b.get('name','').startswith('door_'):continue
        # Explicitly hide the flat door leaf in the visual doorway by rotating
        # its entire fixed body; collider for the leaf was never imported.
        oldq=vector(b.get('quat','1 0 0 0'))
        angle=np.deg2rad(75);yaw=np.array([np.cos(angle/2),0,0,np.sin(angle/2)])
        q=np.empty(4);mujoco.mju_mulQuat(q,oldq,yaw);b.set('quat',fmt(q))
    proxies=static_collision_proxies(root)
    for side,y in (('left',STAGE[1]+.37),('right',STAGE[1]-.37)):
        ET.SubElement(world,'geom',name=side+'_shelf',type='box',pos=fmt((STAGE[0]+.10,y,.70)),
                      size='.17 .075 .02',rgba='.55 .39 .28 1',friction='1.2 .01 .001')
        # Boxes have actual free joints and are not attached to either hand.
        obj=ET.SubElement(world,'body',name=side+'_object',
                          pos=fmt((STAGE[0]+.15,y,.747)))
        ET.SubElement(obj,'freejoint',name=side+'_object_free')
        ET.SubElement(obj,'geom',name=side+'_object_geom',type='box',size='.016 .016 .025',
                      mass='.075' if side=='left' else '.045',  # free-body item; no grasp weld
                      rgba='.95 .54 .20 1' if side=='left' else '.25 .68 .93 1',
                      friction='2.8 .015 .001',solref='.005 1')
    box=ET.SubElement(world,'body',name='spot_delivery_box',pos=fmt((SPOT_START[0]-.07,SPOT_START[1],.621)))
    ET.SubElement(box,'freejoint',name='spot_delivery_free')
    ET.SubElement(box,'geom',name='spot_delivery_geom',type='box',size='.048 .043 .032',
                  mass='.11',rgba='.97 .69 .27 1',friction='1.5 .02 .001')
    ET.SubElement(world,'camera',name='full_garden_overhead',pos='-2 -8 20',xyaxes='1 0 0 0 .99 .16',fovy='52')
    ET.SubElement(world,'camera',name='garden_meet',pos='-2 -14 4',xyaxes='1 0 0 0 .25 1',fovy='65')
    ET.ElementTree(root).write(OUTPUT,encoding='utf-8',xml_declaration=True)
    model=mujoco.MjModel.from_xml_path(str(OUTPUT))
    source_bodies={b.get('name') for b in ET.parse(SOURCE).getroot().find('worldbody').findall('body')}
    final_bodies={b.get('name') for b in world.findall('body')}
    retained=(source_bodies-final_bodies)==set(removed)
    assert retained,(source_bodies-final_bodies)
    result={'scale':SCALE,'source':str(SOURCE),'source_top_bodies':len(source_bodies),
            'retained_original_bodies':len(source_bodies)-len(removed),'removed_for_filming':removed,
            'retained_every_nonroof_original_body':retained,'static_proxies':len(proxies),
            'compiled_bodies':model.nbody,'compiled_geoms':model.ngeom,'compiled_meshes':model.nmesh,
            'r1_start':R1_START.tolist(),'r1_dock':R1_DOCK.tolist(),
            'spot_start':SPOT_START.tolist(),'spot_dock':SPOT_DOCK.tolist(),
            'stage':STAGE.tolist(),'operational_collision_note':'OG decorative meshes remain visual-only; measured ground-height physical boxes for walls/furniture/tree trunks are added.'}
    (HERE/'expanded_scene_manifest.json').write_text(json.dumps(result,indent=2,ensure_ascii=False))
    return model,result

def preview():
    m,r=build();m.vis.global_.offwidth=1100;m.vis.global_.offheight=700
    data=mujoco.MjData(m);mujoco.mj_forward(m,data)
    # Snapshot is an INITIALIZATION preview, not an executed task trajectory.
    for name,center,distance in (('expanded_overview.png',(-1.,-5.,.2),22.),
                                  ('expanded_meet.png',(-2.5,-9.,.8),9.)):
        cam=mujoco.MjvCamera();cam.lookat[:]=center;cam.distance=distance
        cam.azimuth=130;cam.elevation=-50 if distance>10 else -34
        opts=mujoco.MjvOption();opts.geomgroup[3]=0;opts.sitegroup[:]=0
        with mujoco.Renderer(m,width=1100,height=700) as rend:
            rend.update_scene(data,camera=cam,scene_option=opts)
            Image.fromarray(rend.render()).save(HERE/name)
    print(json.dumps(r,ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preview',action='store_true');args=p.parse_args()
    if args.preview:preview()
    else:
        _,result=build();print(json.dumps(result,ensure_ascii=False,indent=2))
