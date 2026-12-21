"""把大象官方 myCobot 280 M5 + 自适应夹爪的 URDF/COLLADA 转成 MuJoCo MJCF，并挂到 LIMO PRO 车顶。

来源：https://github.com/elephantrobotics/mycobot_ros2 (humble)
      mycobot_description/urdf/mycobot_280_m5/mycobot_280_m5_adaptive_gripper.urdf
      + G_base/joint1..7.dae + joint*.png 贴图
      + adaptive_gripper/gripper_base.dae、gripper_left1..3.dae、gripper_right1..3.dae
规格：6 DOF、工作半径 280 mm、负载 250 g、裸机 < 1 kg（按 0.85 kg 建模）+ 自适应夹爪。

要点：
  * 官方网格是 .dae（MuJoCo 不支持），这里解析 COLLADA：支持 library_nodes + instance_node
    间接引用、node 变换矩阵、单位换算，并导出带 UV 的 OBJ。
  * 材质优先用官方贴图（joint*.png / 夹爪贴图），其次 phong diffuse 颜色。
  * 官方 URDF 没有 inertial，按各 link 网格体积比例分配总质量并估算惯量。
  * 关节、限位、轴向、link 位姿全部取自官方 URDF（rpy 用 extrinsic xyz 转四元数）。
  * 夹爪的 5 个从动关节在 URDF 里是 <mimic>，转成 MuJoCo 的 equality joint 线性耦合，
    只给主控关节 gripper_controller 加执行器。
"""
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parent
DESC = ROOT.parents[1] / "third_party" / "mycobot_ros2" / "mycobot_description"
ARM_URDF = DESC / "urdf" / "mycobot_280_m5" / "mycobot_280_m5_adaptive_gripper.urdf"
BASE_XML = ROOT / "limo_pro.xml"
MESH_DIR = ROOT / "meshes" / "colored"
OUT_XML = ROOT / "limo_cobot.xml"

ARM_TOTAL_MASS = 1.05           # myCobot 280 M5 裸机 0.85 kg + 自适应夹爪约 0.2 kg
ARM_MOUNT_POS = (-0.05, 0.0, 0.044)   # 车顶后部，相对 base_link；车顶高 0.044 m
ARM_HOME = {                    # 初始姿态（rad）
    "joint2_to_joint1": 0.0,
    "joint3_to_joint2": -0.9,
    "joint4_to_joint3": -1.1,
    "joint5_to_joint4": 0.0,
    "joint6_to_joint5": 0.9,
    "joint6output_to_joint6": 0.0,
    "gripper_controller": 0.0,          # 夹爪主控关节，范围 -0.74 ~ 0.15
}
ARM_GRIPPER_MIMIC = True


def local(tag):
    return tag.split("}")[-1]


def is_elem(el, tag):
    return isinstance(el.tag, str) and local(el.tag) == tag


def parse_dae(path):
    """解析 COLLADA，返回 [(verts(m), faces, uvs(per-corner), rgba, texture)]。"""
    root = ET.parse(path).getroot()
    unit = next((e for e in root.iter() if is_elem(e, "unit")), None)
    to_meter = float(unit.get("meter", "1.0")) if unit is not None else 1.0

    effects, materials, geoms, images = {}, {}, {}, {}
    for el in root.iter():
        tag = local(el.tag)
        if tag == "image":
            for c in el:
                if is_elem(c, "init_from") and c.text:
                    images[el.get("id")] = c.text.strip()
        elif tag == "effect":
            color, texture = None, None
            for c in el.iter():
                if is_elem(c, "diffuse"):
                    for cc in c:
                        if is_elem(cc, "color"):
                            color = tuple(round(float(x), 4) for x in cc.text.split())
                        elif is_elem(cc, "texture"):
                            texture = cc.get("texture")
            if texture is not None:              # sampler2D -> surface -> image -> 文件名
                surface_sid = None
                for np_el in el.iter():
                    if is_elem(np_el, "newparam") and np_el.get("sid") == texture:
                        src = next((c for c in np_el.iter() if is_elem(c, "source")), None)
                        if src is not None and src.text:
                            surface_sid = src.text.strip()
                init = None
                for np_el in el.iter():
                    if is_elem(np_el, "newparam") and np_el.get("sid") == surface_sid:
                        init = next((c for c in np_el.iter() if is_elem(c, "init_from")), None)
                texture = images.get((init.text or "").strip()) if init is not None else None
            effects[el.get("id")] = (color, texture)
        elif tag == "material":
            for c in el:
                if is_elem(c, "instance_effect"):
                    materials[el.get("id")] = (c.get("url") or "").lstrip("#")
        elif tag == "geometry":
            mesh = next(c for c in el if is_elem(c, "mesh"))
            sources = {}
            for s in mesh:
                if is_elem(s, "source"):
                    arr = next((c for c in s if is_elem(c, "float_array")), None)
                    if arr is not None and arr.text:
                        sources[s.get("id")] = np.fromstring(arr.text, sep=" ", dtype=np.float64)
            verts_el = next(c for c in mesh if is_elem(c, "vertices"))
            vert_input = next(c for c in verts_el if is_elem(c, "input"))
            pos = sources[vert_input.get("source").lstrip("#")].reshape(-1, 3)

            tri_v, tri_uv = [], []
            for t in mesh:
                if not is_elem(t, "triangles"):
                    continue
                inputs = [c for c in t if is_elem(c, "input")]
                stride = len(inputs)
                v_off = next(i for i, c in enumerate(inputs) if c.get("semantic") == "VERTEX")
                uv_off = next((i for i, c in enumerate(inputs) if c.get("semantic") == "TEXCOORD"), None)
                p = next((c for c in t if is_elem(c, "p")), None)
                if p is None or not p.text:
                    continue
                idx = np.fromstring(p.text, sep=" ", dtype=np.int64).reshape(-1, stride)
                tri_v.append(idx[:, v_off])
                if uv_off is not None:
                    uv_src = sources[inputs[uv_off].get("source").lstrip("#")].reshape(-1, 2)
                    tri_uv.append(uv_src[idx[:, uv_off]])
            if not tri_v:
                continue
            faces = np.concatenate(tri_v).reshape(-1, 3)
            uvs = np.concatenate(tri_uv).reshape(-1, 3, 2) if tri_uv else None
            geoms[el.get("id")] = (pos, faces, uvs)

    lib_nodes = {n.get("id"): n for n in root.iter() if is_elem(n, "node") and n.get("id")}
    scene = next(el for el in root.iter() if is_elem(el, "visual_scene"))
    results = []

    def walk(node, parent_m, inherited_mat):
        m = parent_m
        for c in node:
            tag = local(c.tag)
            if tag == "matrix":
                m = m @ np.array(c.text.split(), dtype=np.float64).reshape(4, 4)
            elif tag == "translate":
                t = np.eye(4)
                t[:3, 3] = np.fromstring(c.text, sep=" ")
                m = m @ t
            elif tag == "rotate":
                values = np.fromstring(c.text, sep=" ")
                axis, angle = values[:3], np.deg2rad(values[3])
                t = np.eye(4)
                t[:3, :3] = Rotation.from_rotvec(
                    axis / max(np.linalg.norm(axis), 1e-9) * angle).as_matrix()
                m = m @ t
            elif tag == "scale":
                m = m @ np.diag([*np.fromstring(c.text, sep=" "), 1.0])
        mat = inherited_mat
        for c in node:
            if is_elem(c, "instance_material"):
                mat = c.get("target").lstrip("#")
        for c in node:
            tag = local(c.tag)
            if tag == "instance_geometry":
                gid = c.get("url").lstrip("#")
                local_mat = mat
                for cc in c.iter():           # bind_material/technique_common/instance_material
                    if is_elem(cc, "instance_material"):
                        local_mat = cc.get("target").lstrip("#")
                if gid in geoms:
                    results.append((gid, local_mat, m))
            elif tag == "instance_node":
                target = lib_nodes.get(c.get("url").lstrip("#"))
                if target is not None:
                    walk(target, m, mat)
            elif tag == "node":
                walk(c, m, mat)

    for n in scene:
        if is_elem(n, "node"):
            walk(n, np.eye(4), None)

    out = []
    for gid, mat, m in results:
        pos, faces, uvs = geoms[gid]
        verts = (pos @ m[:3, :3].T + m[:3, 3]) * to_meter
        color, texture = effects.get(materials.get(mat, ""), (None, None))
        out.append((verts, faces, uvs, color, texture))
    return out


def export_obj(path, verts, faces, uvs):
    """导出带 UV 的 OBJ（MuJoCo 支持 texcoord）。"""
    lines = [f"# {path.name}"]
    for v in verts:
        lines.append(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
    if uvs is None:
        for f in faces + 1:
            lines.append(f"f {f[0]} {f[1]} {f[2]}")
    else:
        for uv in uvs.reshape(-1, 2):
            lines.append(f"vt {uv[0]:.6f} {uv[1]:.6f}")
        for fi, f in enumerate(faces):
            base = fi * 3
            lines.append(f"f {f[0]+1}/{base+1} {f[1]+1}/{base+2} {f[2]+1}/{base+3}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def box_inertia(mass, extents):
    x, y, z = extents
    return [mass / 12 * (y * y + z * z), mass / 12 * (x * x + z * z), mass / 12 * (x * x + y * y)]


def quat_from_rpy(rpy):
    q = Rotation.from_euler("xyz", rpy).as_quat()      # (x,y,z,w)
    return [q[3], q[0], q[1], q[2]]


def fmt(values):
    return " ".join(f"{v:.6g}" for v in values)


def mesh_path_from_urdf(filename):
    """package://mycobot_description/urdf/... -> 本地路径。"""
    rel = filename.split("mycobot_description/", 1)[-1]
    return DESC / rel


def main():
    MESH_DIR.mkdir(parents=True, exist_ok=True)

    # ---------- 1) 解析官方 URDF ----------
    urdf = ET.parse(ARM_URDF).getroot()
    links, joints = {}, {}
    for el in urdf:
        if is_elem(el, "link"):
            visual = next((c for c in el if is_elem(c, "visual")), None)
            origin = next((c for c in visual if is_elem(c, "origin")), None) if visual is not None else None
            mesh = next((c for c in visual.iter() if is_elem(c, "mesh")), None) if visual is not None else None
            links[el.get("name")] = {
                "dae": mesh_path_from_urdf(mesh.get("filename")) if mesh is not None else None,
                "pos": np.fromstring(origin.get("xyz", "0 0 0"), sep=" ") if origin is not None else np.zeros(3),
                "rpy": np.fromstring(origin.get("rpy", "0 0 0"), sep=" ") if origin is not None else np.zeros(3),
            }
        elif is_elem(el, "joint"):
            origin = next(c for c in el if is_elem(c, "origin"))
            limit = next((c for c in el if is_elem(c, "limit")), None)
            axis = next((c for c in el if is_elem(c, "axis")), None)
            mimic = next((c for c in el if is_elem(c, "mimic")), None)
            joints[next(c for c in el if is_elem(c, "child")).get("link")] = {
                "name": el.get("name"),
                "type": el.get("type"),
                "parent": next(c for c in el if is_elem(c, "parent")).get("link"),
                "pos": np.fromstring(origin.get("xyz", "0 0 0"), sep=" "),
                "rpy": np.fromstring(origin.get("rpy", "0 0 0"), sep=" "),
                "axis": np.fromstring(axis.get("xyz"), sep=" ") if axis is not None else np.zeros(3),
                "range": (float(limit.get("lower")), float(limit.get("upper")))
                if limit is not None else (-3.14, 3.14),
                "mimic": (mimic.get("joint"), float(mimic.get("multiplier", "1")),
                          float(mimic.get("offset", "0"))) if mimic is not None else None,
            }

    # ---------- 2) 网格（保留 UV，不简化：每个 link 仅 1~4 万面） ----------
    mesh_of, texture_of, color_of = {}, {}, {}
    for link, info in links.items():
        if info["dae"] is None:
            continue
        parts = parse_dae(info["dae"])
        verts_all, faces_all, uvs_all, offset = [], [], [], 0
        for verts, faces, uvs, color, texture in parts:
            verts_all.append(verts)
            faces_all.append(faces + offset)
            uvs_all.append(uvs if uvs is not None else np.zeros((len(faces), 3, 2)))
            offset += len(verts)
            if texture:
                texture_of[link] = texture
            if color:
                color_of[link] = color
        verts = np.vstack(verts_all)
        faces = np.vstack(faces_all)
        uvs = np.vstack(uvs_all)
        export_obj(MESH_DIR / f"mycobot280_{link}.obj", verts, faces, uvs)
        mesh_of[link] = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
        print(f"{link}: {len(faces)} faces, bounds(m)={np.round(mesh_of[link].bounds, 3).tolist()}, "
              f"texture={texture_of.get(link)}, color={color_of.get(link)}")

    for link, texture in list(texture_of.items()):
        src = links[link]["dae"].parent / texture
        if src.exists():
            shutil.copy(src, MESH_DIR / texture)
        else:
            print(f"warning: texture {texture} not found next to {links[link]['dae'].name}")
            texture_of.pop(link, None)

    # ---------- 3) 质量按体积比例分配 ----------
    volumes = {n: max(float(m.volume) if m.is_watertight else float(np.prod(m.extents)) * 0.4,
                      1e-7) for n, m in mesh_of.items()}
    v_total = sum(volumes.values())
    masses = {n: ARM_TOTAL_MASS * v / v_total for n, v in volumes.items()}
    print("mass(kg):", {n: round(v, 3) for n, v in masses.items()})

    # ---------- 4) 生成机械臂 MJCF 片段 ----------
    def body_xml(name, depth):
        pad = "  " * depth
        link = links[name]
        m = mesh_of[name]
        inertia = box_inertia(masses[name], m.extents)
        centre = (m.bounds[0] + m.bounds[1]) / 2
        joint = joints.get(name)
        if joint:
            head = (f'{pad}<body name="arm_{name}" pos="{fmt(joint["pos"])}" '
                    f'quat="{fmt(quat_from_rpy(joint["rpy"]))}">')
        else:
            head = f'{pad}<body name="arm_{name}">'
        lines = [head]
        if joint and joint["type"] == "revolute":
            lines.append(f'{pad}  <joint name="arm_{joint["name"]}" type="hinge" '
                         f'axis="{fmt(joint["axis"])}" range="{fmt(joint["range"])}" '
                         f'damping="0.3" armature="0.02"/>')
        lines.append(f'{pad}  <inertial pos="{fmt(centre)}" mass="{masses[name]:.4f}" '
                     f'diaginertia="{fmt(inertia)}"/>')
        lines.append(f'{pad}  <geom name="arm_{name}_visual" type="mesh" mesh="arm_{name}" '
                     f'pos="{fmt(link["pos"])}" quat="{fmt(quat_from_rpy(link["rpy"]))}" '
                     f'material="arm_mat_{name}" contype="0" conaffinity="0" group="2"/>')
        for child, j in joints.items():
            if j["parent"] == name:
                lines.extend(body_xml(child, depth + 1))
        lines.append(f"{pad}</body>")
        return lines

    arm_lines = body_xml("g_base", 0)

    # ---------- 5) 合并进 LIMO PRO ----------
    tree = ET.parse(BASE_XML)
    root = tree.getroot()
    root.set("model", "limo_cobot")
    compiler = next(c for c in root if is_elem(c, "compiler"))
    compiler.set("texturedir", "meshes/colored")     # 贴图与网格同目录
    asset = next(c for c in root if is_elem(c, "asset"))
    for n in mesh_of:
        ET.SubElement(asset, "mesh", name=f"arm_{n}", file=f"mycobot280_{n}.obj")
    for n, texture in texture_of.items():
        ET.SubElement(asset, "texture", name=f"arm_tex_{n}", type="2d", file=texture)
        ET.SubElement(asset, "material", name=f"arm_mat_{n}", texture=f"arm_tex_{n}",
                      specular="0.3", shininess="0.3")
    for n in mesh_of:
        if n in texture_of:
            continue
        rgba = color_of.get(n, (0.95, 0.95, 0.96, 1.0))
        ET.SubElement(asset, "material", name=f"arm_mat_{n}", rgba=fmt(list(rgba)),
                      specular="0.3", shininess="0.3")

    worldbody = next(c for c in root if is_elem(c, "worldbody"))
    base_link = next(b for b in worldbody.iter()
                     if is_elem(b, "body") and b.get("name") == "base_link")
    mount = ET.SubElement(base_link, "body", name="arm_mount", pos=fmt(ARM_MOUNT_POS))
    mount.append(ET.Comment(" myCobot 280 M5 + 自适应夹爪：官方 URDF 关节/限位/mimic，网格与贴图由官方 .dae 转换 "))
    mount.append(ET.fromstring("\n".join(arm_lines)))

    actuator = next(c for c in root if is_elem(c, "actuator"))
    joint_order = [joints[c]["name"] for c in joints if joints[c]["type"] == "revolute"]
    driven = [n for n in joint_order if joints[next(c for c in joints if joints[c]["name"] == n)]["mimic"] is None]
    for name in driven:
        j = next(v for v in joints.values() if v["name"] == name)
        ET.SubElement(actuator, "position", name=f"arm_{name}", joint=f"arm_{name}",
                      kp="8", ctrlrange=fmt(j["range"]), forcerange="-3 3")

    # mimic -> equality joint 线性耦合（q_slave = offset + multiplier * q_master）
    if ARM_GRIPPER_MIMIC:
        equality = ET.Element("equality")
        for v in joints.values():
            if v["mimic"] is None:
                continue
            master, mult, off = v["mimic"]
            ET.SubElement(equality, "joint", name=f"mimic_{v['name']}",
                          joint1=f"arm_{master}", joint2=f"arm_{v['name']}",
                          polycoef=f"{off:g} {mult:g} 0 0 0")
        root.insert(list(root).index(actuator), equality)

    n_wheel = sum(1 for j in base_link.iter()
                  if is_elem(j, "joint") and "wheel" in (j.get("name") or ""))
    qpos = ([0, 0, 0.15, 1, 0, 0, 0] + [0] * n_wheel
            + [ARM_HOME.get(n, 0.0) for n in joint_order])
    ctrl = [0] * n_wheel + [ARM_HOME.get(n, 0.0) for n in driven]
    keyframe = ET.SubElement(root, "keyframe")
    ET.SubElement(keyframe, "key", name="home", qpos=fmt(qpos), ctrl=fmt(ctrl))

    ET.indent(tree, space="  ")
    tree.write(OUT_XML, encoding="utf-8", xml_declaration=True)
    print(f"all joints: {joint_order}")
    print(f"driven joints: {driven}")
    print(f"written -> {OUT_XML}")


if __name__ == "__main__":
    main()
