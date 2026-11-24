"""Import the upstream R1 Pro URDF without copying its meshes; add physical grippers."""
from __future__ import annotations

import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parent / "r1pro_upstream/R1Pro/urdf_r1pro_g1z_2026"
URDF = UPSTREAM / "urdf/r1pro_2026.urdf"
XML = HERE / "r1pro_scene.xml"


def fmt(values):
    return " ".join(f"{float(v):.9g}" for v in values)


def attrs(origin):
    if origin is None:
        return {}
    xyz = [float(s) for s in origin.get("xyz", "0 0 0").split()]
    rpy = [float(s) for s in origin.get("rpy", "0 0 0").split()]
    result = {"pos": fmt(xyz)}
    if any(rpy):
        q = Rotation.from_euler("xyz", rpy).as_quat()
        result["quat"] = fmt([q[3], *q[:3]])
    return result


def build():
    robot = ET.parse(URDF).getroot()
    links = {x.get("name"): x for x in robot.findall("link")}
    joints = {x.find("child").get("link"): x for x in robot.findall("joint")}
    children = {name: [] for name in links}
    for child, joint in joints.items():
        children[joint.find("parent").get("link")].append(child)
    assert len(links) == 43 and len(joints) == 42, (len(links), len(joints))
    assert set(links) - set(joints) == {"base_link"}

    root = ET.Element("mujoco", model="r1pro_upstream_b81c325_contact_demo")
    ET.SubElement(root, "compiler", angle="radian", autolimits="true", inertiafromgeom="auto")
    ET.SubElement(root, "option", timestep="0.002", gravity="0 0 -9.81", integrator="implicitfast", iterations="60", tolerance="1e-8")
    assets = ET.SubElement(root, "asset")
    mesh_names = set()
    for link in links.values():
        mesh = link.find("visual/geometry/mesh")
        if mesh is not None:
            name = Path(mesh.get("filename")).name
            mesh_names.add(name)
    for name in sorted(mesh_names):
        ET.SubElement(assets, "mesh", name=name.removesuffix(".STL"), file=str(Path("../r1pro_upstream/R1Pro/urdf_r1pro_g1z_2026/meshes") / name))
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(world, "light", pos="0 0 3", dir="0 0 -1", diffuse="0.9 0.9 0.9")
    ET.SubElement(world, "geom", name="floor", type="plane", size="4 4 0.1", pos="0 0 -0.02", rgba="0.8 0.83 0.85 1", friction="1 0.01 0.001")
    # Separate static shelves leave 45 mm of lateral clearance outside the chassis proxy.
    # Only the two boxes have free joints; neither shelf is attached to a hand.
    for side, y in (("left", 0.37), ("right", -0.37)):
        ET.SubElement(world, "geom", name=f"{side}_shelf", type="box", pos=fmt((0.20, y, 0.70)),
                      size="0.17 0.075 0.02", rgba="0.54 0.42 0.32 1", friction="1.2 0.01 0.001")
        obj = ET.SubElement(world, "body", name=f"{side}_object", pos=fmt((0.25, y, 0.747)))
        ET.SubElement(obj, "freejoint", name=f"{side}_object_free")
        ET.SubElement(obj, "geom", name=f"{side}_object_geom", type="box", size="0.016 0.016 0.025", mass="0.075", rgba="0.95 0.54 0.20 1" if side == "left" else "0.25 0.68 0.93 1", friction="2.8 0.015 0.001", solref="0.005 1")

    def add_link(name, parent):
        link = links[name]
        source_joint = joints.get(name)
        body = ET.SubElement(parent, "body", name=name, **(attrs(source_joint.find("origin")) if source_joint is not None else {}))
        inertia = link.find("inertial")
        tensor = inertia.find("inertia")
        ET.SubElement(body, "inertial", **attrs(inertia.find("origin")), mass=inertia.find("mass").get("value"),
                      fullinertia=" ".join(tensor.get(k) for k in ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")))
        if source_joint is None:
            for axis, joint_type in (("x", "slide"), ("y", "slide"), ("rz", "hinge")):
                ET.SubElement(body, "joint", name="base_" + axis, type=joint_type,
                              axis={"x": "1 0 0", "y": "0 1 0", "rz": "0 0 1"}[axis], damping="30")
        elif source_joint.get("type") != "fixed":
            kind = source_joint.get("type")
            joint_attrs = {"name": source_joint.get("name"), "type": "slide" if kind == "prismatic" else "hinge",
                           "axis": source_joint.find("axis").get("xyz"), "damping": "0.3" if kind == "prismatic" else "0.8", "armature": "0.002"}
            limit = source_joint.find("limit")
            if limit is not None and kind != "continuous":
                lower, upper = limit.get("lower"), limit.get("upper")
                if "gripper_finger" in name:
                    # Explicit actuator-ready retrofit: upstream has lower=upper=effort=velocity=0.
                    lower, upper = ("0", "0.036") if name.endswith("link1") else ("-0.036", "0")
                    joint_attrs.update(damping="3", armature="0.001")
                joint_attrs["range"] = lower + " " + upper
            ET.SubElement(body, "joint", **joint_attrs)
        visual = link.find("visual")
        mesh = visual.find("geometry/mesh") if visual is not None else None
        if mesh is not None:
            mesh_name = Path(mesh.get("filename")).stem
            color = visual.find("material/color")
            ET.SubElement(body, "geom", name=name + "_visual", type="mesh", mesh=mesh_name,
                          contype="0", conaffinity="0", group="2", **attrs(visual.find("origin")),
                          rgba=color.get("rgba") if color is not None else "0.7 0.7 0.7 1")
        if name == "base_link":
            ET.SubElement(body, "geom", name="chassis_proxy", type="box", pos="-0.06 0 0.19", size="0.32 0.25 0.15", rgba="0.3 0.3 0.3 0", contype="0", conaffinity="0")
        if name.endswith("gripper_link"):
            ET.SubElement(body, "site", name=name.replace("_link", "_tcp"), pos="0 0 -0.062", size="0.006", rgba="0 1 0 1")
            ET.SubElement(body, "geom", name=name + "_palm_proxy", type="box", pos="0 0 0.02", size="0.028 0.037 0.023", contype="1", conaffinity="1", rgba="0.2 0.2 0.2 0")
        if "gripper_finger_link" in name:
            idx = 1 if name.endswith("link1") else 2
            sign = 1 if idx == 1 else -1
            ET.SubElement(body, "geom", name=name + "_pad", type="box", pos=fmt((-0.017 * sign, 0.018 * sign, -0.077)),
                          size="0.011 0.004 0.03", mass="0.006", rgba="0.18 0.21 0.23 0.8", friction="3.5 0.03 0.002", solref="0.005 1")
        if name in ("camera_head_left_link", "camera_head_right_link"):
            ET.SubElement(body, "camera", name=name.replace("_link", ""), pos="0 0 0", xyaxes="0 1 0 0 0 1", fovy="65")
        if name in ("left_d405_link", "right_d405_link"):
            ET.SubElement(body, "camera", name=name.replace("_d405_link", "_wrist"), pos="0 0 0", xyaxes="0 1 0 0 0 1", fovy="70")
        for child in children[name]:
            add_link(child, body)
        return body

    add_link("base_link", world)
    actuators = ET.SubElement(root, "actuator")
    control_groups = {"base": ["base_x", "base_y", "base_rz"],
                      "torso": [f"torso_joint{i}" for i in range(1, 5)],
                      "left_arm": [f"left_arm_joint{i}" for i in range(1, 8)],
                      "right_arm": [f"right_arm_joint{i}" for i in range(1, 8)],
                      "left_gripper": [f"left_gripper_finger_joint{i}" for i in (1, 2)],
                      "right_gripper": [f"right_gripper_finger_joint{i}" for i in (1, 2)]}
    for group, names in control_groups.items():
        for name in names:
            if group == "base":
                kp, force, rng = ("1200", "2000", "-2 2") if name != "base_rz" else ("800", "1200", "-3.14 3.14")
            elif group == "torso":
                kp, force, rng = "850", "700", "-3.2 3.2"
            elif group.endswith("arm"):
                kp, force, rng = "650", "450", "-4.5 3.2"
            else:
                kp, force, rng = "1000", "35", "-0.036 0.036"
            ET.SubElement(actuators, "position", name="servo_" + name, joint=name, kp=kp,
                          kv=("500" if name in ("base_x", "base_y") else "100") if group == "base"
                          else ("35" if group in ("torso", "left_arm", "right_arm") else "8"),
                          forcerange=f"-{force} {force}", ctrllimited="true", ctrlrange=rng)
    XML.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
    (HERE / "control_map.json").write_text(json.dumps(control_groups, indent=2) + "\n", encoding="utf-8")
    return {"links": len(links), "upstream_joints": len(joints), "meshes": len(mesh_names), "controls": sum(map(len, control_groups.values()))}


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
