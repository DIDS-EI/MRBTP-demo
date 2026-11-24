"""New full-garden relay: original Spot arm/gripper, fixed tables, no adhesion.
Previous doorstep/ results and models remain untouched.
"""
from pathlib import Path
import copy
import hashlib
import json
import xml.etree.ElementTree as ET
import mujoco
import numpy as np
from spot_mobile_controller import add_gripper_tcp
from test_r1_handle import repair_gripper_ranges, configure_contact_solver

HERE = Path(__file__).resolve().parent
OUT = HERE / 'armed_delivery'
SCENE = OUT / 'scene.xml'
START_SPOT = np.array([-2.40, -14.0])
START_R1 = np.array([-.85, .75])
SOURCE_TABLE = START_SPOT + [.82, 0]
DOOR_TABLE = np.array([-1.45, -7.48])
SPOT_DOCK = DOOR_TABLE - [0, .82]
SPOT_PARK = np.array([-1.90, -9.10])
PRE_DOOR = np.array([-2.10, -5.60])
R1_PICK = DOOR_TABLE - [.25, .37]
LIVING_TABLE = np.array([-.52, 1.1])
R1_PLACE = LIVING_TABLE - [.25, .37]


def fmt(values):
    return ' '.join(str(float(x)) for x in values)


def build():
    OUT.mkdir(exist_ok=True)
    source = HERE / 'expanded_garden.xml'
    root = ET.parse(source).getroot()
    root.set('model', 'original_spot_gripper_r1_heading_relay')
    world = root.find('worldbody')
    removed = []
    for b in list(world.findall('body')):
        if b.get('name', '').startswith(('door_', 'gate_')):
            removed.append(b.get('name')); world.remove(b)
    for name in ['left_object', 'right_object', 'spot_delivery_box']:
        b = world.find(f"body[@name='{name}']")
        if b is not None: world.remove(b)
    for name in ['left_shelf', 'right_shelf']:
        g = world.find(f"geom[@name='{name}']")
        if g is not None: world.remove(g)
    spot = world.find("body[@name='spot_body']")
    spot.set('pos', fmt([*START_SPOT, .46]))
    tray = spot.find("body[@name='spot_tray']")
    if tray is not None: spot.remove(tray)
    add_gripper_tcp(root)
    r1 = world.find("body[@name='base_link']")
    r1.set('pos', fmt([*START_R1, 0]))
    grip_changes = repair_gripper_ranges(root)
    # 只调整派生场景的 R1 位置伺服，克服原花园接地静摩擦死区。
    r1_servo_changes = []
    for name, kp, kv in [('base_x', 6000, 1200), ('base_y', 6000, 1200), ('base_rz', 12000, 400)]:
        servo = root.find(f"./actuator/position[@name='servo_{name}']")
        r1_servo_changes.append(dict(name='servo_'+name, old_kp=servo.get('kp'),
                                     old_kv=servo.get('kv'), kp=kp, kv=kv))
        servo.set('kp', str(kp)); servo.set('kv', str(kv))
    solver_changes = configure_contact_solver(root)
    fence = next(g for g in world.findall('geom') if g.get('name', '').startswith('garden_collision_south_fence_'))
    world.remove(fence)
    for name, a, b in [('west', -9, -3.255), ('east', -1.215, 7.23)]:
        ET.SubElement(world, 'geom', name='garden_collision_south_fence_'+name,
                      type='box', pos=fmt([(a+b)/2, -15.15, .975]),
                      size=fmt([(b-a)/2, .12, .975]), contype='3', conaffinity='3',
                      group='3', rgba='0 0 0 0')
    # Copy exactly the 200g handled parcel used in both successful standalone tests.
    parcel = copy.deepcopy(ET.parse(HERE/'spot_controller_test/scene.xml').find(".//body[@name='parcel']"))
    parcel.set('pos', fmt([*SOURCE_TABLE, .525]))
    world.append(parcel)
    for name, xy, height in [('source', SOURCE_TABLE, .50), ('door', DOOR_TABLE, .66), ('living', LIVING_TABLE, .66)]:
        ET.SubElement(world, 'geom', name=name+'_table', type='box',
                      pos=fmt([*xy, height-.025]), size='.15 .14 .025',
                      friction='.8 .02 .01', rgba='.48 .32 .19 1', contype='3', conaffinity='3')
        # Thin off-centre pedestal, outside either docking footprint.
        ET.SubElement(world, 'geom', name=name+'_table_leg', type='box',
                      pos=fmt([xy[0]+.13, xy[1]+.11, (height-.05)/2]),
                      size=fmt([.016,.016,(height-.05)/2]), rgba='.32 .24 .18 1', contype='3', conaffinity='3')
    assert not root.findall('./equality/*')
    assert not root.findall('./actuator/adhesion')
    ET.indent(root)
    ET.ElementTree(root).write(SCENE, encoding='unicode')
    m = mujoco.MjModel.from_xml_path(str(SCENE))
    manifest = dict(source=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                    removed_door_leaves=removed, original_spot_arm_restored=True,
                    tray_pusher_and_elevator=False, r1_gripper_correction=grip_changes,
                    solver=solver_changes, r1_servo_changes=r1_servo_changes,
                    parcel_mass_kg=float(m.body('parcel').mass[0]),
                    source_table=SOURCE_TABLE.tolist(), door_table=DOOR_TABLE.tolist(), living_table=LIVING_TABLE.tolist(),
                    assistance={'weld':False,'adhesion':False,'cargo_gravcomp':False},
                    start_spot=START_SPOT.tolist(), start_r1=START_R1.tolist())
    (OUT/'scene_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    return m, manifest

if __name__ == '__main__':
    print(json.dumps(build()[1],ensure_ascii=False,indent=2))
