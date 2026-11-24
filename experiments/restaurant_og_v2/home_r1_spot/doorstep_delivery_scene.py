"""Doorless 1.5x rs_garden: real gate opening and actuated tray-to-doorstep transfer.

This is independent of the previously signed expanded garden experiment.  OG
walls, furniture, and outdoor assets stay; only three door/gate LEAF bodies
are removed. A powered sliding pusher on a clearly modified Spot tray moves the
same free package onto a doorstep platform. There is no payload pose reset.
"""
from pathlib import Path
import json
import xml.etree.ElementTree as ET
import mujoco
import numpy as np
import expanded_garden as prior

HERE=Path(__file__).resolve().parent
OUT=HERE/'doorstep'
SCENE=OUT/'scene.xml'
START_R1=np.array([-.85,.75])
START_SPOT=np.array([-2.60,-14.0])
SPOT_DOCK=np.array([-2.50,-7.48])
R1_PICK=np.array([-1.62,-7.96])
R1_TABLE=np.array([-.85,1.10])
DOOR_PLATFORM=np.array([-1.45,-7.48])
TARGET_TABLE=np.array([-.52,1.10])

def build():
    OUT.mkdir(parents=True,exist_ok=True)
    prior.build()
    root=ET.parse(prior.OUTPUT).getroot()
    root.set('model','garden_doorstep_real_package_relay')
    world=root.find('worldbody')
    doors=[]
    for body in list(world.findall('body')):
        if body.get('name','').startswith(('door_','gate_')):
            doors.append(body.get('name'));world.remove(body)
    assert set(doors)=={'door_lvgliq_0','door_ktydvs_0','gate_wvbxij_0'},doors
    # The fence boundary must agree with the formerly blocked mesh gate.
    # Its original opening x [-2.17,-.81] scaled 1.5; the two real sections
    # stop at x=-3.255 and -1.215; no planner-only virtual door.
    old=next(x for x in world.findall('geom') if x.get('name','').startswith('garden_collision_south_fence_'))
    world.remove(old)
    for name,xa,xb in [('west',-9.,-3.255),('east',-1.215,7.23)]:
        ET.SubElement(world,'geom',name='garden_collision_south_fence_'+name,
            type='box',pos=prior.fmt(((xa+xb)/2,-15.15,.975)),
            size=prior.fmt(((xb-xa)/2,.12,.975)),contype='3',conaffinity='3',
            group='3',rgba='0 0 0 0')
    world.find('body[@name="base_link"]').set('pos',prior.fmt((*START_R1,0.)))
    # MuJoCo active adhesion is a contact-only force at the modified finger
    # pads, never a body-to-body weld. Require pad contact before enabling it.
    for side in (1,2):
        finger=root.find(f'.//body[@name="left_gripper_finger_link{side}"]')
        finger.find(f'geom[@name="left_gripper_finger_link{side}_pad"]').set('gap','.008')
        ET.SubElement(root.find('actuator'),'adhesion',
            name=f'adhere_r1_left_finger{side}',body=f'left_gripper_finger_link{side}',
            gain='30',ctrlrange='0 1')
    spot_root=world.find('body[@name="spot_body"]')
    spot_root.set('pos',prior.fmt((*START_SPOT,.46)))
    # This is explicitly a Spot-like *delivery* configuration: the stock
    # arm's shoulder lies directly in the tray pusher's physical cargo lane.
    # Remove only that optional arm assembly; keep original free quadruped,
    # 12 actuated joints and visible powered delivery tray.
    spot_root.remove(spot_root.find('body[@name="spot_arm_link_sh0"]'))
    for actuator in list(root.find('actuator')):
        if actuator.get('name','').startswith('spot_arm_'):
            root.find('actuator').remove(actuator)
    # Old demonstration furniture is not part of this task; delete only its
    # dynamically added props, never an original rs_garden object.
    for n in ('left_object','right_object','spot_delivery_box'):
        world.remove(world.find(f'body[@name="{n}"]'))
    for n in ('left_shelf','right_shelf'):
        world.remove(world.find(f'geom[@name="{n}"]'))
    tray=root.find('.//body[@name="spot_tray"]')
    tray.remove(tray.find('geom[@name="tray_front_lip"]'))
    # Cargo travels on an ABOVE-TORSO front cantilever.  Its first contact
    # is x=+.38, clear of the Spot body/optional arm, and its +1.02 tip
    # overlaps the remote doorstep platform without traversing the torso.
    # This disclosed powered delivery attachment is not stock Spot hardware.
    ET.SubElement(tray,'geom',name='tray_bridge_bracket',type='box',
        pos='.20 0 .055',size='.15 .018 .009',mass='.02',
        rgba='.28 .39 .49 1',contype='0',conaffinity='0')
    ET.SubElement(tray,'geom',name='spot_front_cargo_shelf',type='box',
        pos='.70 0 .11',size='.32 .060 .006',mass='.065',
        rgba='.31 .43 .52 1',friction='.85 .02 .002',contype='4',conaffinity='0')
    for name,y in (('left',.067),('right',-.067)):
        ET.SubElement(tray,'geom',name='spot_front_guide_'+name,type='box',
            pos=prior.fmt((.70,y,.138)),size='.32 .006 .023',mass='.012',
            rgba='.28 .42 .52 1',friction='.65 .02 .002',contype='4',conaffinity='0')
    slide=ET.SubElement(tray,'body',name='spot_payload_pusher',pos='.33 0 .142')
    ET.SubElement(slide,'joint',name='spot_payload_slide',type='slide',
                  axis='1 0 0',range='0 .82',damping='7')
    ET.SubElement(slide,'geom',name='spot_payload_pusher_face',type='box',
        pos='0 0 0',size='.009 .040 .030',mass='.08',rgba='.92 .69 .32 1',
        friction='1.2 .02 .002',contype='4',conaffinity='0')
    ET.SubElement(root.find('actuator'),'position',name='servo_spot_payload_slide',
        joint='spot_payload_slide',kp='100',kv='18',forcerange='-40 40',
        ctrllimited='true',ctrlrange='0 .82')
    box=ET.SubElement(world,'body',name='spot_delivery_box',
        pos=prior.fmt((START_SPOT[0]+.60,START_SPOT[1],.721)))
    ET.SubElement(box,'freejoint',name='spot_delivery_free')
    ET.SubElement(box,'geom',name='spot_delivery_geom',type='box',
        size='.017 .016 .025',mass='.030',rgba='.97 .69 .27 1',
        friction='3.5 .02 .001',solref='.005 1',contype='1',conaffinity='7')
    # A literal shelf just outside the existing door: box transfer is a
    # contact-driven tray->shelf transition, NOT a teleport or fixed weld.
    # Doorstep receives at Spot tray height, then a motorized lift raises the
    # SAME physically supported free object to R1's reachable grasp height.
    stage=ET.SubElement(world,'body',name='doorstep_lift',
        pos=prior.fmt((*DOOR_PLATFORM,.640)))
    ET.SubElement(stage,'joint',name='doorstep_lift_joint',type='slide',
        axis='0 0 1',range='0 .090',damping='16')
    ET.SubElement(stage,'geom',name='doorstep_platform',type='box',
        size='.17 .27 .012',mass='3.5',rgba='.61 .44 .30 1',
        friction='1.0 .01 .001',contype='3',conaffinity='3')
    ET.SubElement(world,'geom',name='doorstep_platform_post',type='box',
        pos=prior.fmt((-1.16,-7.37,.317)),size='.015 .015 .317',
        rgba='.49 .35 .23 1',contype='0',conaffinity='0')
    ET.SubElement(root.find('actuator'),'position',name='servo_doorstep_lift',
        joint='doorstep_lift_joint',kp='4500',kv='240',forcerange='-450 450',
        ctrllimited='true',ctrlrange='0 .090')
    # Clear living-room service table immediately beside the original OG
    # coffee table; thin tabletop + real off-center pedestal leave safe base
    # stands accessible, unlike a solid floor-to-top collision box.
    ET.SubElement(world,'geom',name='living_delivery_table',type='box',
        pos=prior.fmt((*TARGET_TABLE,.713)),size='.13 .095 .012',
        rgba='.51 .37 .28 1',friction='1.5 .02 .002',contype='3',conaffinity='3')
    ET.SubElement(world,'geom',name='living_delivery_table_post',type='box',
        pos=prior.fmt((-.43,1.12,.35)),size='.015 .015 .35',
        rgba='.44 .32 .22 1',contype='3',conaffinity='3')
    ET.ElementTree(root).write(SCENE,encoding='utf-8',xml_declaration=True)
    model=mujoco.MjModel.from_xml_path(str(SCENE))
    source_names={b.get('name') for b in ET.parse(prior.SOURCE).getroot().find('worldbody').findall('body')}
    present={b.get('name') for b in world.findall('body')}
    missing=sorted(source_names-present)
    assert set(missing)==set(doors+[
        'ceilings_dokjhl_0','ceilings_nchffa_0','ceilings_nzmqsb_0',
        'ceilings_tsfxuu_0','ceilings_xizeag_0','roof_cpxkyn_0'])
    audit={'scene':str(SCENE),'original_nonroof_bodies':len(source_names)-6,
        'removed_visual_door_leaves':doors,'removed_for_filming':[n for n in missing if n not in doors],
        'doorstep_platform':DOOR_PLATFORM.tolist(),'living_table':TARGET_TABLE.tolist(),
        'spot_start':START_SPOT.tolist(),'spot_dock':SPOT_DOCK.tolist(),
        'r1_start':START_R1.tolist(),'r1_pick':R1_PICK.tolist(),'r1_table':R1_TABLE.tolist(),
        'note':'delivery configuration omits optional Spot manipulator; powered tray pusher transfers a free box; no attachment, teleport, or runtime pose edit',
        'bodies':model.nbody,'geoms':model.ngeom}
    (OUT/'scene_manifest.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    return model,audit

if __name__=='__main__':
    m,a=build();print(json.dumps(a,ensure_ascii=False,indent=2))
