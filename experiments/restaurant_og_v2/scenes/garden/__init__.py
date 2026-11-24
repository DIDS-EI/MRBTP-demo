"""派生花园场景；不调用旧 builder，不从 test_* 或测试产物读取包裹。"""
from copy import deepcopy
from pathlib import Path
import xml.etree.ElementTree as ET
import mujoco
import numpy as np
from scenes.base import ROOT, OUTPUT_ROOT, Scene, SceneSpec, absolute_assets, asset_dependencies, sha256
from robots.components.spot_mobile_controller import add_gripper_tcp, ARM_NAMES
from robots.components.legged import HOME_LEGS, ARM_HOME

OUT = OUTPUT_ROOT / "garden_delivery"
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
FIXTURE = Path(__file__).with_name("parcel_fixture.xml")
FIXTURE_SOURCE = ROOT / "home_r1_spot/armed_delivery/scene.xml"
FIXTURE_SOURCE_SHA256 = "2384bdf0a558610c56cceee8fb49fbd0e7e8eea90b1bb92487eb88bd91982108"


def fmt(values):
    return " ".join(str(float(x)) for x in values)


def repair_gripper_ranges(root):
    changes = []
    for side in ("left", "right"):
        for i, bounds in ((1, "-0.030 0"), (2, "0 0.030")):
            name = f"{side}_gripper_finger_joint{i}"
            joint = root.find(f".//joint[@name='{name}']")
            servo = root.find(f"./actuator/position[@name='servo_{name}']")
            if joint is None or servo is None:
                raise ValueError(f"缺少原装关节或位置伺服 {name}")
            changes.append(dict(joint=name, old_range=joint.get("range"), old_ctrlrange=servo.get("ctrlrange"), new_range=bounds))
            joint.set("range", bounds)
            servo.set("ctrlrange", bounds)
    return changes


def configure_contact_solver(root):
    option = root.find("option")
    changes = {}
    for key, value in (("cone", "elliptic"), ("impratio", "100"), ("iterations", "80")):
        changes[key] = dict(old=option.get(key), new=value)
        option.set(key, value)
    return changes


def reset_scene(model, data):
    """仅在物理执行开始前初始化 Spot 与 R1；运行中不得调用。"""
    mujoco.mj_resetData(model, data)
    names = [f"spot_{leg}_{j}" for leg in ("fl", "fr", "hl", "hr") for j in ("hx", "hy", "kn")]
    names += [f"spot_arm_{j}" for j in ARM_NAMES + ["f1x"]]
    for name, value in zip(names, np.r_[HOME_LEGS["spot"], ARM_HOME]):
        data.qpos[model.jnt_qposadr[model.joint(name).id]] = value
        data.ctrl[model.actuator(name).id] = value
    for side in ("left", "right"):
        for i, value in ((1, -.030), (2, .030)):
            name = f"{side}_gripper_finger_joint{i}"
            data.qpos[model.jnt_qposadr[model.joint(name).id]] = value
            data.ctrl[model.actuator("servo_" + name).id] = value
    mujoco.mj_forward(model, data)
    return data


class GardenScene(Scene):
    def build(self, out=None):
        source = ROOT / "home_r1_spot/expanded_garden.xml"
        root = ET.fromstring(absolute_assets(source.read_text(), source))
        root.set("model", "original_spot_gripper_r1_heading_relay")
        world = root.find("worldbody")
        removed = []
        for b in list(world.findall("body")):
            if b.get("name", "").startswith(("door_", "gate_")):
                removed.append(b.get("name"))
                world.remove(b)
        for name in ("left_object", "right_object", "spot_delivery_box"):
            b = world.find(f"body[@name='{name}']")
            if b is not None:
                world.remove(b)
        for name in ("left_shelf", "right_shelf"):
            g = world.find(f"geom[@name='{name}']")
            if g is not None:
                world.remove(g)
        spot = world.find("body[@name='spot_body']")
        spot.set("pos", fmt([*START_SPOT, .46]))
        tray = spot.find("body[@name='spot_tray']")
        if tray is not None:
            spot.remove(tray)
        add_gripper_tcp(root)
        world.find("body[@name='base_link']").set("pos", fmt([*START_R1, 0]))
        grip_changes = repair_gripper_ranges(root)
        servo_changes = []
        for name, kp, kv in (("base_x", 6000, 1200), ("base_y", 6000, 1200), ("base_rz", 12000, 400)):
            servo = root.find(f"./actuator/position[@name='servo_{name}']")
            servo_changes.append(dict(name="servo_"+name, old_kp=servo.get("kp"), old_kv=servo.get("kv"), kp=kp, kv=kv))
            servo.set("kp", str(kp))
            servo.set("kv", str(kv))
        solver = configure_contact_solver(root)
        fence = next(g for g in world.findall("geom") if g.get("name", "").startswith("garden_collision_south_fence_"))
        world.remove(fence)
        for name, a, b in (("west", -9, -3.255), ("east", -1.215, 7.23)):
            ET.SubElement(world, "geom", name="garden_collision_south_fence_"+name, type="box",
                          pos=fmt([(a+b)/2, -15.15, .975]), size=fmt([(b-a)/2, .12, .975]),
                          contype="3", conaffinity="3", group="3", rgba="0 0 0 0")
        fixture = ET.parse(FIXTURE).getroot()
        root.find("asset").extend(deepcopy(list(fixture.find("asset"))))
        parcel = deepcopy(fixture.find("worldbody/body[@name='parcel']"))
        parcel.set("pos", fmt([*SOURCE_TABLE, .525]))
        world.append(parcel)
        for name, xy, height in (("source", SOURCE_TABLE, .50), ("door", DOOR_TABLE, .66), ("living", LIVING_TABLE, .66)):
            ET.SubElement(world, "geom", name=name+"_table", type="box", pos=fmt([*xy, height-.025]),
                          size=".15 .14 .025", friction=".8 .02 .01", rgba=".48 .32 .19 1", contype="3", conaffinity="3")
            ET.SubElement(world, "geom", name=name+"_table_leg", type="box",
                          pos=fmt([xy[0]+.13, xy[1]+.11, (height-.05)/2]), size=fmt([.016, .016, (height-.05)/2]),
                          rgba=".32 .24 .18 1", contype="3", conaffinity="3")
        if root.findall("./equality/*") or root.findall("./actuator/adhesion"):
            raise ValueError("禁止 weld/adhesion 辅助")
        ET.indent(root)
        xml = ET.tostring(root, encoding="unicode")
        manifest = dict(scene="garden", source=str(source), source_sha256=sha256(source),
                        external_asset_dependency="当前外部 rs_garden_mujoco 资产目录，未复制/迁移",
                        removed_door_leaves=removed, original_spot_arm_restored=True,
                        tray_pusher_and_elevator=False, r1_gripper_correction=grip_changes,
                        solver=solver, r1_servo_changes=servo_changes,
                        parcel_fixture=dict(path=str(FIXTURE), sha256=sha256(FIXTURE),
                                            extracted_from=str(FIXTURE_SOURCE), source_sha256=FIXTURE_SOURCE_SHA256),
                        source_table=SOURCE_TABLE.tolist(), door_table=DOOR_TABLE.tolist(), living_table=LIVING_TABLE.tolist(),
                        assistance=dict(weld=False, adhesion=False, cargo_gravcomp=False),
                        start_spot=START_SPOT.tolist(), start_r1=START_R1.tolist(), physics_steps=0,
                        assets=asset_dependencies(xml), limitations=["R1 为位置伺服，不证明轮式动力学；旧轨迹不证明新入口端到端成功。"])
        spec = dict(id="armed_delivery", kind="garden", robots=[dict(id="spot", kind="spot", base=[*START_SPOT, .46]),
                    dict(id="r1", kind="r1pro", base=[*START_R1, 0])], initial=["At(parcel,source)"], goal=["At(parcel,living)"])
        result = SceneSpec(xml, spec, manifest)
        model = result.compile()
        result.manifest["parcel_mass_kg"] = float(model.body("parcel").mass[0])
        return result.publish(out) if out is not None else result

    def initialize(self, scene_spec, data=None):
        model = scene_spec.compile()
        return reset_scene(model, data if data is not None else mujoco.MjData(model))


ArmedGardenScene = GardenScene


def build(out=OUT):
    """供 legacy 风格的新 runner 使用，路径必须显式落在新产物区。"""
    result = GardenScene().build(out)
    return result.compile(), result.manifest
