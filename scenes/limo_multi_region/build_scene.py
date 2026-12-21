"""生成「多区域协作搬运」MuJoCo 场景。

场地 3.0 m × 2.4 m，白色围栏围出外边界，内部用围栏划分 A、B、C 三个子区域：
A 在左下角、B 在右上角（斜对、互不连通），C 占据中间竖条 + 左上角 + 右下角；
A–C、B–C 各留一个 0.5 m 门洞。门洞处放隐形门禁 geom，靠 contype/conaffinity
掩码让带臂车出不去、搬运车和方块可以自由通过。

车辆模型来自 real_robots/limo_mujoco/：
  - limo_pro.xml   ：LIMO PRO 底盘（搬运车 carrier）
  - limo_cobot.xml ：LIMO PRO + myCobot 280 M5 + 自适应夹爪（armA / armB）

用法：
    python build_scene.py        # 生成 multi_region_transport.xml
"""
import copy
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LIMO_DIR = ROOT / "real_robots" / "limo_mujoco"
MESH_DIR = LIMO_DIR / "meshes" / "colored"
OUT_XML = HERE / "multi_region_transport.xml"

# ---------------- 场地与围栏 ----------------
FIELD_X, FIELD_Y = 1.5, 1.2            # 场地半尺寸
FENCE_H, FENCE_T = 0.30, 0.02          # 围栏高 / 厚
BASE_Z = 0.15                          # base_link 离地高度（官方 base_joint）

X_A, X_B = -0.5, 0.5                   # A|C、B|C 的竖围栏
Y_A_TOP, Y_B_BOTTOM = 0.2, -0.2        # A 区上边界 / B 区下边界
GATE_AC = (-0.65, -0.15)               # A–C 门洞的 y 范围
GATE_BC = (0.15, 0.65)                 # B–C 门洞的 y 范围

# (名称, x0, y0, x1, y1) 轴对齐线段
FENCES = [
    ("fence_north", -FIELD_X, FIELD_Y, FIELD_X, FIELD_Y),
    ("fence_south", -FIELD_X, -FIELD_Y, FIELD_X, -FIELD_Y),
    ("fence_west", -FIELD_X, -FIELD_Y, -FIELD_X, FIELD_Y),
    ("fence_east", FIELD_X, -FIELD_Y, FIELD_X, FIELD_Y),
    ("fence_A_C_lower", X_A, -FIELD_Y, X_A, GATE_AC[0]),
    ("fence_A_C_upper", X_A, GATE_AC[1], X_A, Y_A_TOP),
    ("fence_C_B_lower", X_B, Y_B_BOTTOM, X_B, GATE_BC[0]),
    ("fence_C_B_upper", X_B, GATE_BC[1], X_B, FIELD_Y),
    ("fence_A_top", -FIELD_X, Y_A_TOP, X_A, Y_A_TOP),
    ("fence_B_bottom", X_B, Y_B_BOTTOM, FIELD_X, Y_B_BOTTOM),
]
GATES = [
    ("gate_A_C", X_A, GATE_AC[0], X_A, GATE_AC[1]),
    ("gate_B_C", X_B, GATE_BC[0], X_B, GATE_BC[1]),
]

# ---------------- 区域地面标记（纯视觉） ----------------
# 地板颜色避开红/绿/蓝，避免与方块撞色：B 区用浅紫而不是蓝色
REGION_TINT = [
    ("region_A", -FIELD_X, -FIELD_Y, X_A, Y_A_TOP, "0.95 0.72 0.45 1"),
    ("region_B", X_B, Y_B_BOTTOM, FIELD_X, FIELD_Y, "0.80 0.72 0.93 1"),
    ("region_C_mid", X_A, -FIELD_Y, X_B, FIELD_Y, "0.78 0.80 0.82 1"),
    ("region_C_nw", -FIELD_X, Y_A_TOP, X_A, FIELD_Y, "0.78 0.80 0.82 1"),
    ("region_C_se", X_B, -FIELD_Y, FIELD_X, Y_B_BOTTOM, "0.78 0.80 0.82 1"),
]

# ---------------- 车辆与方块 ----------------
# (前缀, x, y, yaw 度, 源 xml, 是否带机械臂)
CARS = [
    ("carrier", 0.0, 0.0, 90.0, "limo_pro.xml", False),
    ("armA", -1.0, -0.5, 0.0, "limo_cobot.xml", True),
    ("armB", 1.0, 0.5, 180.0, "limo_cobot.xml", True),
]

BLOCK_HALF = 0.010                     # 2 cm 立方体（官方夹爪最大张开约 27 mm，留出对准余量）
BLOCK_MASS = 0.02
BLOCKS = [
    ("block_red", -0.85, -0.25, "0.85 0.12 0.12 1"),
    ("block_green", -0.85, -0.75, "0.15 0.75 0.25 1"),
    ("block_blue", 0.85, 0.95, "0.15 0.35 0.9 1"),
]

GOAL_POS = (-1.15, -1.0)               # 目标区：A 区左下（armA 可达）
GOAL_RADIUS = 0.18

ARM_MOUNT_POS = "-0.02 0 0.014"        # 机械臂安装点：接近车体中心，base 位置受车头朝向影响小。
# 安装高度很关键：joint2 限位 ±2.4434 rad（±140°）意味着机械臂从竖直向上最多前倾
# 140°，装在 +0.044（base 高 0.193 m）时够不到地面方块（需要约 140° 才能指向
# 斜下方），必须压低到 base 高 0.163 m 左右才抓得到地面上的东西。
BASE_COLLISION_SIZE = "0.065 0.07 0.05"  # 官方半宽 0.06 m，比实车 0.22 m 车宽窄，加宽到 0.10 m
GRIPPER_RANGE = ("-1.0", "0.5")        # 主控关节：负值张开、正值闭合（上限放宽以便过闭合产生夹持力）
GRIPPER_FOLLOW_RANGE = ("-1.0", "1.0")  # 从动关节

ASSET_TAGS = {"mesh", "material", "texture", "hfield", "skin"}
REF_ATTRS = {"joint", "site", "joint1", "joint2", "objname", "body", "body1", "body2",
             "geom", "geom1", "geom2"}


def local(tag):
    return tag.split("}")[-1]


def is_elem(el, tag):
    """元素标签可能是注释（ET.Comment 的 tag 是函数），需要过滤。"""
    return isinstance(el.tag, str) and local(el.tag) == tag


def fmt(values):
    return " ".join(f"{v:.6g}" for v in np.atleast_1d(values))


def rename_tree(el, prefix):
    """给所有非资产元素（body/joint/geom/site/actuator/sensor）及其引用加前缀。

    mesh/material/texture 三辆车共用同一份，不加前缀。
    """
    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        if node.get("name") and local(node.tag) not in ASSET_TAGS:
            node.set("name", prefix + node.get("name"))
        for attr in REF_ATTRS:
            v = node.get(attr)
            if v:
                node.set(attr, prefix + v)


def apply_masks(car, prefix, has_arm):
    """碰撞掩码：带臂车车体含 bit1（撞门禁），搬运车只有 bit0；视觉 geom 不参与碰撞。"""
    mask = "3" if has_arm else "1"
    for g in car.iter():
        if not is_elem(g, "geom"):
            continue
        name = g.get("name") or ""
        if name.endswith("_collision"):
            g.set("contype", mask)
            g.set("conaffinity", mask)
        else:
            g.set("contype", "0")
            g.set("conaffinity", "0")
            g.set("group", "2")
    # 机械臂连杆与夹爪只做运动学与可视化
    if has_arm:
        for g in car.iter():
            if is_elem(g, "geom") and "_arm_" in (g.get("name") or ""):
                g.set("contype", "0")
                g.set("conaffinity", "0")
                g.set("group", "2")


def quat_to_mat(q):
    """单位四元数 (wxyz) -> 3x3 旋转矩阵。"""
    w, x, y, z = (float(v) for v in q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def quat_from_z(axis):
    """把局部 z 轴转到 axis 方向的单位四元数（wxyz）。"""
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    z = np.array([0.0, 0.0, 1.0])
    v = np.cross(z, axis)
    c = float(z @ axis)
    if c < -1 + 1e-9:
        return np.array([0.0, 1.0, 0.0, 0.0])
    q = np.array([1 + c, v[0], v[1], v[2]])
    return q / np.linalg.norm(q)


MECANUM_RADIUS = 0.0481      # 轮半径（与官方一致）
MECANUM_ROLLER_R = 0.008     # 滚子半径
MECANUM_ROLLER_HALF = 0.014  # 滚子半长（相邻滚子切向间隔约 21 mm，不能互相重叠）
MECANUM_ROLLERS = 12         # 每个轮子的滚子数


def add_mecanum_wheels(car, prefix, mask="3"):
    """把四个圆柱碰撞轮换成麦克纳姆轮：每个轮子由 N 个 45° 斜置滚子组成。

    四轮差速原地转向时驱动力臂（轮距/2 = 0.065 m）小于滑动摩擦力臂（轮心到
    车心 0.119 m），轮子只能打滑，转向极慢（约 11°/s）。麦克纳姆轮靠 45° 滚子
    把一部分轮面速度转成侧向力，可以横移和原地转向。

    每个滚子是独立刚体 + 绕自身轴线的被动铰链（真实滚子可自由滚动）。用各向
    异性摩擦近似"可滚动"是不可靠的：实测接触切向力只有 0.5~0.9 N，远未饱和，
    横移完全失效。
    滚子旋向：左前/右后一种，右前/左后另一种（与 control.set_wheels 的解算对应）。
    """
    r, h, n = MECANUM_ROLLER_R, MECANUM_ROLLER_HALF, MECANUM_ROLLERS
    rc = MECANUM_RADIUS - r
    for body in list(car.iter()):
        name = body.get("name") or ""
        if not is_elem(body, "body") or "wheel_link" not in name:
            continue
        for g in list(body):
            if is_elem(g, "geom") and (g.get("name") or "").endswith("wheel_collision"):
                body.remove(g)
            elif is_elem(g, "inertial"):
                g.set("mass", "0.38")           # 0.12 kg 分给 12 个滚子
        left = "left" in name
        front = "front" in name
        sign = 1.0 if (left == front) else -1.0     # 旋向：左前/右后同向
        y_off = 0.0063 if left else -0.0063
        for k in range(n):
            th = 2 * np.pi * k / n
            centre = np.array([rc * np.cos(th), y_off, rc * np.sin(th)])
            tangent = np.array([-np.sin(th), 0.0, np.cos(th)])
            axis = tangent * np.cos(np.pi / 4) + np.array([0.0, 1.0, 0.0]) * sign * np.sin(np.pi / 4)
            roller = ET.SubElement(body, "body", name=f"{name}_roller_{k}",
                                   pos=fmt(centre), quat=fmt(quat_from_z(axis)))
            ET.SubElement(roller, "inertial", pos="0 0 0", mass="0.01",
                          diaginertia=fmt([4e-6, 4e-6, 2e-6]))
            ET.SubElement(roller, "joint", name=f"{name}_roller_{k}_joint", type="hinge",
                          axis="0 0 1", damping="0.0005", armature="1e-5")
            # 滚子之间不互相碰撞（contype=2 / conaffinity=1），否则相邻滚子挤压会
            # 抵消掉侧向力；与地面、车体、门禁、方块仍正常碰撞
            ET.SubElement(roller, "geom", name=f"{name}_roller_{k}_geom", type="capsule",
                          size=fmt([r, h]), rgba="0.22 0.23 0.26 1",
                          contype="2", conaffinity="1", friction="1.8 0.01 0.001", group="3")


def add_fingertip_collision(body, prefix):
    """在指尖 mesh 末端生成球形碰撞体（contype=17，只与方块/货盘碰撞）。

    最初用 mesh 包围盒生成 box（24×58×44 mm），但手指姿态不固定时 box 的宽面
    会先碰到方块侧面，下探时直接把方块推走。改成半径 9 mm 的球后接触面积小、
    与姿态无关，夹爪闭合时两球从两侧夹住方块，靠摩擦力真实夹持。
    """
    visual = next((g for g in body if is_elem(g, "geom")), None)
    if visual is None:
        return
    mesh_name = visual.get("mesh")
    mesh_file = MESH_DIR / f"mycobot280_{mesh_name.split('arm_')[-1]}.obj"
    if not mesh_file.exists():
        return
    mesh = trimesh.load(mesh_file, force="mesh")
    lo, hi = mesh.bounds
    pos = np.fromstring(visual.get("pos", "0 0 0"), sep=" ")
    quat = np.fromstring(visual.get("quat", "1 0 0 0"), sep=" ")
    rot = quat_to_mat(quat)
    # 指尖末端 = 沿手指轴（body 原点 -> 包围盒中心）方向上最远的点，横向取中心。
    # 直接取包围盒最远角点会落在手指外侧，两球心距过大（63 mm）夹不住 20 mm 方块。
    corners = [pos + rot @ np.array([x, y, z])
               for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    centre = np.mean(corners, axis=0)
    axis = centre / max(float(np.linalg.norm(centre)), 1e-9)
    reach = max(float(c @ axis) for c in corners)
    tip = axis * reach * 0.92               # 略往回收一点，避免只在尖端接触
    ET.SubElement(body, "geom",
                  name=f"{body.get('name')}_collision", type="sphere",
                  pos=fmt(tip), size="0.014",
                  rgba="0.9 0.5 0.2 0.3",
                  contype="17", conaffinity="17", group="3",
                  friction="2.0 0.01 0.001")


def add_tray(car, prefix):
    """搬运车车顶货盘 + 四周挡边。

    货盘与挡边只与方块碰撞（contype 17），不与车体/围栏干涉，
    因此可以比车体宽，交接时带臂车可以贴着它停靠。
    """
    ET.SubElement(car, "geom", name=f"{prefix}_tray", type="box",
                  pos="0 0 0.055", size="0.14 0.16 0.005",
                  rgba="0.55 0.57 0.60 1", contype="17", conaffinity="17",
                  friction="1.6 0.01 0.001")
    for tag, pos, size in (("front", "0.1375 0 0.0725", "0.005 0.16 0.0125"),
                           ("rear", "-0.1375 0 0.0725", "0.005 0.16 0.0125"),
                           ("left", "0 0.1575 0.0725", "0.14 0.005 0.0125"),
                           ("right", "0 -0.1575 0.0725", "0.14 0.005 0.0125")):
        ET.SubElement(car, "geom", name=f"{prefix}_tray_rim_{tag}", type="box",
                      pos=pos, size=size, rgba="0.42 0.44 0.47 1",
                      contype="17", conaffinity="17", friction="1.6 0.01 0.001")


def build_assets(root, sources):
    """合并三辆车用到的 mesh / material / texture（去重）。"""
    asset = ET.SubElement(root, "asset")
    seen = set()
    for src in sources:
        for node in next(c for c in src if is_elem(c, "asset")):
            if not is_elem(node, "asset") and node.get("name") and node.get("name") not in seen:
                seen.add(node.get("name"))
                asset.append(copy.deepcopy(node))
    return asset


def main():
    sources = {name: ET.parse(LIMO_DIR / name).getroot()
               for name in {c[4] for c in CARS}}

    root = ET.Element("mujoco", model="multi_region_transport")
    root.append(ET.Comment(
        " 多区域协作搬运场景：A/B 斜对且不连通，C 居中并与 A、B 各通过一个门洞连通；"
        "两辆带臂车只能在 A/B 区内活动，一辆搬运车可穿梭三区。\n"
        " 由 build_scene.py 生成，车辆模型来自 real_robots/limo_mujoco/"
        "（limo_pro.xml / limo_cobot.xml）。"))
    rel = "../../real_robots/limo_mujoco/meshes/colored"
    ET.SubElement(root, "compiler", angle="radian", autolimits="true",
                  meshdir=rel, texturedir=rel)
    ET.SubElement(root, "option", timestep="0.002", integrator="implicitfast",
                  cone="elliptic", impratio="5")
    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "global", offwidth="1600", offheight="1000")
    ET.SubElement(visual, "quality", shadowsize="4096")
    ET.SubElement(visual, "headlight", ambient="0.25 0.25 0.27", diffuse="0.3 0.3 0.3",
                  specular="0.05 0.05 0.05")

    asset = build_assets(root, sources.values())
    # 天空盒 / 地面网格纹理与 floor 材质直接复用车辆模型 asset 里的同名定义
    ET.SubElement(asset, "material", name="fence", rgba="0.96 0.96 0.97 1",
                  specular="0.2", shininess="0.2")
    for name, _, _, _, _, rgba in REGION_TINT:
        ET.SubElement(asset, "material", name=name, rgba=rgba, specular="0.05", shininess="0.1")
    for name, _, _, rgba in BLOCKS:
        ET.SubElement(asset, "material", name=name, rgba=rgba, specular="0.3", shininess="0.3")

    # ---------------- worldbody ----------------
    worldbody = ET.SubElement(root, "worldbody")
    ET.SubElement(worldbody, "light", name="key", pos="0.6 -0.8 1.6", dir="-0.3 0.4 -1",
                  directional="true", diffuse="0.55 0.55 0.55", specular="0.2 0.2 0.2",
                  castshadow="true")
    ET.SubElement(worldbody, "light", name="fill", pos="-0.8 0.6 1.2", dir="0.4 -0.3 -1",
                  directional="true", diffuse="0.18 0.19 0.22", specular="0 0 0",
                  castshadow="false")
    ET.SubElement(worldbody, "geom", name="floor", type="plane", size="4 4 0.05",
                  material="floor", condim="3", friction="0.9 0.005 0.0001")

    worldbody.append(ET.Comment(" 区域地面标记（纯视觉，不参与碰撞） "))
    for name, x0, y0, x1, y1, _ in REGION_TINT:
        ET.SubElement(worldbody, "geom", name=name, type="box",
                      pos=fmt([(x0 + x1) / 2, (y0 + y1) / 2, 0.001]),
                      size=fmt([abs(x1 - x0) / 2, abs(y1 - y0) / 2, 0.001]),
                      material=name, contype="0", conaffinity="0", group="2")

    worldbody.append(ET.Comment(" 目标区：三个方块最终要集中到这里 "))
    ET.SubElement(worldbody, "site", name="goal", type="cylinder",
                  pos=fmt([GOAL_POS[0], GOAL_POS[1], 0.004]),
                  size=fmt([GOAL_RADIUS, 0.002]), rgba="1 0.85 0.2 0.55")

    worldbody.append(ET.Comment(" 白色围栏：外边界 + 内部划分 "))
    for name, x0, y0, x1, y1 in FENCES:
        horizontal = abs(y1 - y0) < 1e-9
        half = [abs(x1 - x0) / 2 + FENCE_T / 2, FENCE_T / 2, FENCE_H / 2] if horizontal \
            else [FENCE_T / 2, abs(y1 - y0) / 2 + FENCE_T / 2, FENCE_H / 2]
        ET.SubElement(worldbody, "geom", name=name, type="box",
                      pos=fmt([(x0 + x1) / 2, (y0 + y1) / 2, FENCE_H / 2]),
                      size=fmt(half), material="fence",
                      contype="1", conaffinity="1", friction="0.6 0.01 0.001")

    worldbody.append(ET.Comment(
        " 门禁：只挡带臂车（车体 contype 含 bit1），搬运车与方块可自由通过 "))
    for name, x0, y0, x1, y1 in GATES:
        ET.SubElement(worldbody, "geom", name=name, type="box",
                      pos=fmt([(x0 + x1) / 2, (y0 + y1) / 2, 0.3]),
                      size=fmt([FENCE_T / 2, abs(y1 - y0) / 2, 0.3]),
                      rgba="1 0.3 0.3 0.15", contype="2", conaffinity="2", group="4")

    worldbody.append(ET.Comment(" 方块 "))
    for name, x, y, rgba in BLOCKS:
        body = ET.SubElement(worldbody, "body", name=name, pos=fmt([x, y, BLOCK_HALF]))
        ET.SubElement(body, "freejoint", name=f"{name}_joint")
        inertia = BLOCK_MASS * (2 * BLOCK_HALF ** 2) / 3
        ET.SubElement(body, "inertial", pos="0 0 0", mass=f"{BLOCK_MASS:g}",
                      diaginertia=fmt([inertia] * 3))
        ET.SubElement(body, "geom", name=f"{name}_geom", type="box",
                      size=fmt([BLOCK_HALF] * 3), material=name,
                      contype="17", conaffinity="17", friction="1.0 0.01 0.001",
                      solref="0.01 1", group="2")

    # ---------------- 车辆 ----------------
    actuator = ET.SubElement(root, "actuator")
    sensor = ET.SubElement(root, "sensor")
    for prefix, cx, cy, yaw, src_name, has_arm in CARS:
        src = sources[src_name]
        car = copy.deepcopy(next(b for b in next(c for c in src if is_elem(c, "worldbody"))
                                 if is_elem(b, "body") and b.get("name") == "base_link"))
        pfx = f"{prefix}_"
        rename_tree(car, pfx)
        apply_masks(car, pfx, has_arm)

        # 车体碰撞盒加宽到实车宽度
        for g in car.iter():
            if is_elem(g, "geom") and (g.get("name") or "").endswith("base_collision"):
                g.set("size", BASE_COLLISION_SIZE)

        if has_arm:
            for b in car.iter():
                if is_elem(b, "body") and (b.get("name") or "").endswith("arm_mount"):
                    b.set("pos", ARM_MOUNT_POS)
            # 放宽夹爪关节范围（官方 -0.74~0.15 时最大张开仅 27 mm）
            for j in car.iter():
                if not is_elem(j, "joint") or "gripper" not in (j.get("name") or ""):
                    continue
                if (j.get("name") or "").endswith("gripper_controller"):
                    j.set("range", f"{GRIPPER_RANGE[0]} {GRIPPER_RANGE[1]}")
                else:
                    j.set("range", f"{GRIPPER_FOLLOW_RANGE[0]} {GRIPPER_FOLLOW_RANGE[1]}")
            # 指尖碰撞体（TCP 计算与可视化）
            for b in car.iter():
                if is_elem(b, "body") and "gripper_left1" in (b.get("name") or ""):
                    add_fingertip_collision(b, prefix)
                if is_elem(b, "body") and "gripper_right1" in (b.get("name") or ""):
                    add_fingertip_collision(b, prefix)
            add_mecanum_wheels(car, pfx)             # 带臂车：麦克纳姆轮（可横移/原地转向）
        else:
            add_tray(car, prefix)

        half = np.deg2rad(yaw) / 2
        car.set("pos", fmt([cx, cy, BASE_Z]))
        car.set("quat", fmt([np.cos(half), 0, 0, np.sin(half)]))
        worldbody.append(car)

        for act in next(c for c in src if is_elem(c, "actuator")):
            node = copy.deepcopy(act)
            rename_tree(node, pfx)
            if is_elem(node, "position") and "gripper" in (node.get("name") or ""):
                node.set("ctrlrange", f"{GRIPPER_RANGE[0]} {GRIPPER_RANGE[1]}")
            if is_elem(node, "position"):          # 机械臂/夹爪伺服
                # kp=40 时位置伺服有 1~2 cm 的稳态误差（重力矩 2 N·m / kp），
                # 夹爪下探不到方块；kp 太大（>=200）又会带着车体抖动
                node.set("kp", "100")
                node.set("forcerange", "-12 12")
            elif is_elem(node, "velocity"):        # 车轮速度伺服：原 ±6 N·m 原地转向太慢
                node.set("kv", "8.0")
                node.set("forcerange", "-30 30")
            actuator.append(node)

        src_sensor = next((c for c in src if is_elem(c, "sensor")), None)
        if src_sensor is not None:
            for s in src_sensor:
                node = copy.deepcopy(s)
                rename_tree(node, pfx)
                sensor.append(node)

    # ---------------- keyframe ----------------
    keyframe = ET.SubElement(root, "keyframe")
    ET.SubElement(keyframe, "key", name="home",
                  ctrl="0 0 0 0 0 0 0 0 0 -0.9 -1.1 0 0.9 0 0 0 0 0 0 0 -0.9 -1.1 0 0.9 0 0")

    ET.indent(root, space="  ")
    ET.ElementTree(root).write(OUT_XML, encoding="utf-8", xml_declaration=True)
    print(f"written -> {OUT_XML}")


if __name__ == "__main__":
    main()
