"""AgileX LIMO / LIMO Pro (four-wheel differential mode) as an MJCF fragment.

Geometry, wheel layout and masses follow the official URDF
(limo_ros2/limo_description/urdf/limo_four_diff.xacro, limo_xacro.xacro):

  wheelbase 0.20 m, wheel joints at y = +/-0.065 m, collision wheel offset
  +/-0.0225 m outward (contact track 0.175 m), base mass 2.1557 kg,
  wheel mass 0.5 kg, base_link 0.15 m above base_footprint.

Deviations, all explicit:
  * free-floating base (6 DOF), so weight, skid and tipping come from contact
    physics rather than from a planar servo;
  * wheel collision is a sphere of the measured mesh radius 0.048 m (the URDF
    collision cylinder is 0.045 m); sphere-box contact is more stable than
    cylinder-box contact in MuJoCo;
  * inertias are recomputed from the mesh bounding box / solid cylinders,
    because the URDF values (ixx = 0.24 kg m^2 for a 2 kg base) are placeholders;
  * the chassis collision is the visual-mesh bounding box (0.32 x 0.19 m)
    instead of the URDF's 0.13 x 0.12 m box, so planners keep real clearance;
  * each wheel has an independent velocity-servo motor with a torque limit,
    mirroring the four hub motors of the real robot.
"""
from pathlib import Path
import math
import xml.etree.ElementTree as ET

ASSETS = Path(__file__).resolve().parent / "assets"

WHEELBASE = 0.20
WHEEL_JOINT_Y = 0.065
WHEEL_OUTWARD = 0.0225
WHEEL_RADIUS = 0.048
CONTACT_TRACK = 2 * (WHEEL_JOINT_Y + WHEEL_OUTWARD)
BASE_LINK_Z = 0.15
WHEEL_Z = -0.10
BASE_MASS = 2.1557
WHEEL_MASS = 0.5
MAX_WHEEL_SPEED = 1.0 / WHEEL_RADIUS
WHEEL_TORQUE = 1.2
WHEEL_KV = 0.6
CHASSIS_HALF = (0.160, 0.095, 0.075)
CHASSIS_Z = 0.105 - BASE_LINK_Z
WHEELS = {"fl": (+1, +1), "fr": (+1, -1), "rl": (-1, +1), "rr": (-1, -1)}


def _fmt(*values):
    return " ".join(f"{v:.6g}" for v in values)


def _ensure_assets(root):
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    names = {m.get("name") for m in asset.findall("mesh")}
    if "limo_base_mesh" not in names:
        ET.SubElement(asset, "mesh", name="limo_base_mesh", file=str(ASSETS / "limo_base.stl"))
        ET.SubElement(asset, "mesh", name="limo_wheel_mesh", file=str(ASSETS / "limo_wheel.stl"))
        ET.SubElement(asset, "material", name="limo_shell", rgba=".16 .17 .19 1", specular=".3", shininess=".4")
        ET.SubElement(asset, "material", name="limo_tyre", rgba=".05 .05 .05 1", specular=".05")
    return asset


def add_limo(root, prefix, xy, yaw=0.0, accent=".95 .55 .10 1"):
    """Append one LIMO to ``root`` (an MJCF <mujoco> element). Returns joint/actuator names."""
    prefix = prefix if prefix.endswith("_") else prefix + "_"
    _ensure_assets(root)
    world = root.find("worldbody")
    actuator = root.find("actuator")
    if actuator is None:
        actuator = ET.SubElement(root, "actuator")
    z = BASE_LINK_Z - 0.002
    quat = _fmt(math.cos(yaw / 2), 0, 0, math.sin(yaw / 2))
    base = ET.SubElement(world, "body", name=prefix + "base_link", pos=_fmt(xy[0], xy[1], z), quat=quat)
    ET.SubElement(base, "freejoint", name=prefix + "root")
    lx, ly, lz = 2 * CHASSIS_HALF[0], 2 * CHASSIS_HALF[1], 2 * CHASSIS_HALF[2]
    ET.SubElement(base, "inertial", pos=_fmt(0, 0, CHASSIS_Z), mass=_fmt(BASE_MASS),
                  diaginertia=_fmt(BASE_MASS / 12 * (ly**2 + lz**2), BASE_MASS / 12 * (lx**2 + lz**2),
                                   BASE_MASS / 12 * (lx**2 + ly**2)))
    ET.SubElement(base, "geom", name=prefix + "shell", type="mesh", mesh="limo_base_mesh",
                  pos=_fmt(0, 0, -BASE_LINK_Z), euler=_fmt(0, 0, 1.5708), material="limo_shell",
                  contype="0", conaffinity="0", group="1", mass="0")
    ET.SubElement(base, "geom", name=prefix + "accent", type="box", pos=_fmt(-.090, 0, .044),
                  size=".030 .070 .004", rgba=accent, contype="0", conaffinity="0", group="1", mass="0")
    ET.SubElement(base, "geom", name=prefix + "chassis_collision", type="box", pos=_fmt(0, 0, CHASSIS_Z),
                  size=_fmt(*CHASSIS_HALF), friction=".3 .005 .0001", rgba=".2 .2 .2 0", group="3", mass="0")
    ET.SubElement(base, "site", name=prefix + "payload", pos=_fmt(0, 0, .19 - BASE_LINK_Z + .005), size=".01")
    ET.SubElement(base, "site", name=prefix + "imu", pos="0 0 0", size=".005")
    names = {"root": prefix + "root", "wheels": {}, "motors": {}}
    r = WHEEL_RADIUS
    for key, (sx, sy) in WHEELS.items():
        wheel = ET.SubElement(base, "body", name=f"{prefix}wheel_{key}",
                              pos=_fmt(sx * WHEELBASE / 2, sy * WHEEL_JOINT_Y, WHEEL_Z))
        ET.SubElement(wheel, "joint", name=f"{prefix}wheel_{key}_joint", type="hinge", axis="0 1 0",
                      damping=".002", armature=".0005")
        ET.SubElement(wheel, "inertial", pos=_fmt(0, sy * WHEEL_OUTWARD, 0), mass=_fmt(WHEEL_MASS),
                      diaginertia=_fmt(WHEEL_MASS * (3 * r * r + .045**2) / 12, .5 * WHEEL_MASS * r * r,
                                       WHEEL_MASS * (3 * r * r + .045**2) / 12))
        ET.SubElement(wheel, "geom", name=f"{prefix}wheel_{key}_visual", type="mesh", mesh="limo_wheel_mesh",
                      euler="0 0 0" if sy > 0 else "3.14159 0 0", material="limo_tyre",
                      contype="0", conaffinity="0", group="1", mass="0")
        ET.SubElement(wheel, "geom", name=f"{prefix}wheel_{key}_geom", type="sphere", size=_fmt(r),
                      pos=_fmt(0, sy * WHEEL_OUTWARD, 0), friction="1.0 .01 .0005", condim="3",
                      solref=".004 1", solimp=".95 .99 .001", rgba="0 0 0 0", group="3", mass="0")
        ET.SubElement(actuator, "velocity", name=f"{prefix}wheel_{key}_motor", joint=f"{prefix}wheel_{key}_joint",
                      kv=_fmt(WHEEL_KV), ctrlrange=_fmt(-MAX_WHEEL_SPEED, MAX_WHEEL_SPEED),
                      forcerange=_fmt(-WHEEL_TORQUE, WHEEL_TORQUE), forcelimited="true", ctrllimited="true")
        names["wheels"][key] = f"{prefix}wheel_{key}_joint"
        names["motors"][key] = f"{prefix}wheel_{key}_motor"
    return names


def standalone_xml(robots=(("limo0", (0.0, 0.0), 0.0),), timestep=0.002, floor_half=(4.0, 4.0),
                   obstacles=()):
    """Minimal scene: box ground (same collision type as the restaurant floor) and LIMOs."""
    root = ET.Element("mujoco", model="limo_standalone")
    ET.SubElement(root, "option", timestep=_fmt(timestep), integrator="implicitfast", cone="elliptic")
    vis = ET.SubElement(root, "visual")
    ET.SubElement(vis, "headlight", diffuse=".6 .6 .6", ambient=".3 .3 .3")
    ET.SubElement(vis, "global", offwidth="1280", offheight="720")
    ET.SubElement(root, "asset")
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(world, "light", pos="0 0 4", dir="0 0 -1", diffuse=".8 .8 .8")
    ET.SubElement(world, "geom", name="ground", type="box", size=_fmt(floor_half[0], floor_half[1], .04),
                  pos="0 0 -.04", rgba=".86 .82 .74 1", friction="1 .005 .0001")
    for i, (pos, half) in enumerate(obstacles):
        ET.SubElement(world, "geom", name=f"obstacle_{i}", type="box", pos=_fmt(*pos), size=_fmt(*half),
                      rgba=".55 .45 .35 1")
    ET.SubElement(root, "actuator")
    for prefix, xy, yaw in robots:
        add_limo(root, prefix, xy, yaw)
    return ET.tostring(root, encoding="unicode")
