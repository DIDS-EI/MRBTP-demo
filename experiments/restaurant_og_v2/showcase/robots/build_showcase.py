#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""6 机器人合影：场景构建 + 静态图 + 环绕视频。

用法: MUJOCO_GL=glfw python -B build_showcase.py [--stage build|image|video|all]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "_build")
os.makedirs(BUILD, exist_ok=True)

MENAGERIE = "/Users/yishuaicai/mywork/mjlab_demo/franka_demos/assets/mujoco_menagerie"

# key, 显示名, 源 xml, 根 body 名, 引入方式, 是否悬停
SPECS = [
    dict(key="fetch", label="Fetch", root="base_link", mode="include", hover=False,
         src="/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/fetch_reach_mujoco/fetch.xml"),
    dict(key="panda", label="Franka Panda", root="link0", mode="include", hover=False,
         src=f"{MENAGERIE}/franka_emika_panda/panda.xml"),
    dict(key="go2", label="Unitree Go2", root="base", mode="include", hover=False,
         src=f"{MENAGERIE}/unitree_go2/go2.xml"),
    dict(key="spot", label="Spot (带臂)", root="body", mode="include", hover=False,
         src=f"{MENAGERIE}/boston_dynamics_spot/spot_arm.xml"),
    dict(key="r1pro", label="R1 Pro", root="base_link", mode="extract", hover=False,
         src="/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_og_v2/r1pro_demo/r1pro_scene.xml"),
    dict(key="x2", label="Skydio X2 (悬停)", root="x2", mode="include", hover=True,
         src=f"{MENAGERIE}/skydio_x2/x2.xml"),
]

# 需要跟随后缀一起改写的引用型属性
REF_ATTRS = {
    "mesh", "material", "texture", "hfield", "class", "childclass", "joint", "tendon",
    "site", "body", "body1", "body2", "geom", "geom1", "geom2", "target", "objname",
    "obj1name", "obj2name",
}
# 引用型属性的前缀（joint1/joint2、site1、body1 …）
REF_PREFIXES = ("joint", "site", "geom", "body", "obj", "tendon")
DROP_TAGS = {"actuator", "sensor", "equality", "keyframe", "contact", "tendon"}


# ---------------------------------------------------------------- MJCF 预处理
def _abs_asset_files(root: ET.Element, src: str) -> None:
    """把 asset 里的 file 相对路径改写成绝对路径（meshdir / texturedir / assetdir）。"""
    src_dir = os.path.dirname(src)
    comp = root.find("compiler")
    meshdir = texturedir = ""
    if comp is not None:
        meshdir = comp.get("meshdir", "")
        texturedir = comp.get("texturedir", "")
        assetdir = comp.get("assetdir", "")
        meshdir = meshdir or assetdir
        texturedir = texturedir or assetdir
    asset = root.find("asset")
    if asset is None:
        return
    for el in asset:
        f = el.get("file")
        if not f or os.path.isabs(f):
            continue
        base = texturedir if el.tag == "texture" else (meshdir if el.tag == "mesh" else meshdir)
        el.set("file", os.path.normpath(os.path.join(src_dir, base, f)))
    if comp is not None:
        for a in ("meshdir", "texturedir", "assetdir"):
            comp.attrib.pop(a, None)


def _prefix_names(root: ET.Element, prefix: str) -> None:
    """给所有 name / default class / 资源引用加前缀，避免多模型 include 时重名。"""
    # MuJoCo 对无名资源用文件名主干做隐式名，先补成显式名，保证引用能一起改
    asset = root.find("asset")
    if asset is not None:
        for el in asset:
            if el.get("name") is None and el.get("file"):
                el.set("name", os.path.splitext(os.path.basename(el.get("file")))[0])
    names = set()
    for el in root.iter():
        n = el.get("name")
        if n:
            names.add(n)
        if el.tag == "default":
            c = el.get("class")
            if c:
                names.add(c)
    mapping = {n: f"{prefix}_{n}" for n in names}
    for el in root.iter():
        if el.get("name"):
            el.set("name", mapping[el.get("name")])
        if el.tag == "default" and el.get("class"):
            el.set("class", mapping[el.get("class")])
        for attr, v in list(el.attrib.items()):
            if attr in REF_ATTRS or attr.startswith(REF_PREFIXES):
                if v in mapping:
                    el.set(attr, mapping[v])


def _extract_body(root: ET.Element, body_name: str) -> ET.Element:
    """从已编译场景里摘出指定根 body 子树，丢弃与本体无关的 worldbody 内容。"""
    world = root.find("worldbody")
    target = None
    for b in world.findall("body"):
        if b.get("name") == body_name:
            target = b
            break
    if target is None:
        raise RuntimeError(f"找不到 body {body_name}")
    for child in list(world):
        world.remove(child)
    world.append(target)
    for tag in DROP_TAGS:
        el = root.find(tag)
        if el is not None:
            root.remove(el)
    return target


def prepare_standalone(spec: dict) -> str:
    """生成去冲突 + 绝对路径的独立 xml，返回路径。"""
    out = os.path.join(BUILD, f"{spec['key']}.xml")
    tree = ET.parse(spec["src"])
    root = tree.getroot()
    root.set("model", spec["key"])
    if spec["mode"] == "extract":
        _extract_body(root, spec["root"])
    _abs_asset_files(root, spec["src"])
    _prefix_names(root, spec["key"])
    tree.write(out, encoding="utf-8", xml_declaration=True)
    return out


def build_scene_xml(prepared: dict) -> str:
    inc = "\n".join(f'  <include file="{p}"/>' for p in prepared.values())
    xml = f"""<mujoco model="robot_showcase">
  <compiler angle="radian"/>
  <option gravity="0 0 -9.81" timestep="0.002"/>
  <visual>
    <global offwidth="1920" offheight="1080" ellipsoidinertia="true"/>
    <quality shadowsize="4096"/>
  </visual>
  <asset>
    <texture name="grid" type="2d" builtin="checker" rgb1=".72 .74 .77" rgb2=".52 .55 .58"
             width="512" height="512" mark="edge" markrgb=".45 .47 .5"/>
    <material name="grid" texture="grid" texrepeat="24 24" texuniform="true" reflectance="0.15"/>
    <texture name="skybox" type="skybox" builtin="gradient" rgb1=".82 .86 .90" rgb2=".45 .52 .60"
             width="512" height="512"/>
  </asset>
{inc}
  <worldbody>
    <light name="key" pos="0 -6 8" dir="0 0.4 -1" diffuse="0.85 0.85 0.85" specular="0.25 0.25 0.25"
           castshadow="true"/>
    <light name="fill" pos="6 4 5" dir="-0.6 -0.5 -1" diffuse="0.35 0.35 0.38" specular="0 0 0"/>
    <geom name="ground" type="plane" size="40 40 0.05" material="grid" condim="3" friction="1 0.1 0.01"/>
  </worldbody>
</mujoco>
"""
    path = os.path.join(BUILD, "showcase.xml")
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)
    return path


# ---------------------------------------------------------------- 布局
def quat_yaw(yaw: float) -> np.ndarray:
    """绕 Z 轴旋转 yaw 弧度，返回 wxyz。"""
    return np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)])


def geom_world_aabb(m, d, g):
    a = m.geom_aabb[g]
    corners = np.array([[a[0 + i], a[1 + j], a[2 + k]]
                        for i in (0, 3) for j in (0, 3) for k in (0, 3)])
    M = np.zeros(9, dtype=np.float64)
    mujoco.mju_quat2Mat(M, np.asarray(m.geom_quat[g], dtype=np.float64))
    local = corners @ M.reshape(3, 3).T + m.geom_pos[g]
    b = m.geom_bodyid[g]
    world = d.xpos[b] + local @ d.xmat[b].reshape(3, 3).T
    return world.min(axis=0), world.max(axis=0)


def robot_aabb(m, d, geoms):
    lo = np.array([np.inf] * 3)
    hi = np.array([-np.inf] * 3)
    for g in geoms:
        a, b = geom_world_aabb(m, d, g)
        lo = np.minimum(lo, a)
        hi = np.maximum(hi, b)
    if not np.isfinite(lo).all():
        return np.zeros(3), np.zeros(3)
    return lo, hi


def layout(m, d) -> dict:
    """测量 -> 按体型排开 -> 贴地修正。返回每个机器人的最终位姿与包围盒。"""
    info = {}
    for spec in SPECS:
        bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"{spec['key']}_{spec['root']}")
        if bid < 0:
            raise RuntimeError(f"模型里找不到根 body {spec['key']}_{spec['root']}")
        geoms = [g for g in range(m.ngeom)
                 if _root_of(m, m.geom_bodyid[g]) == bid and m.geom_bodyid[g] != 0]
        info[spec["key"]] = dict(bid=bid, geoms=geoms, spec=spec,
                                 free=[j for j in range(m.njnt)
                                       if m.jnt_bodyid[j] == bid
                                       and m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE])

    # 阶段 1：拉开距离单独测量（统一朝向 +90°，即面朝 +Y 相机）
    yaw = quat_yaw(np.pi / 2)
    for i, (key, it) in enumerate(info.items()):
        b = it["bid"]
        m.body_pos[b] = [i * 40.0, 0.0, 0.0]
        m.body_quat[b] = yaw
        for j in it["free"]:
            qa = m.jnt_qposadr[j]
            d.qpos[qa:qa + 3] = 0.0
            d.qpos[qa + 3:qa + 7] = [1.0, 0.0, 0.0, 0.0]
    mujoco.mj_forward(m, d)

    sizes = {}
    for key, it in info.items():
        lo, hi = robot_aabb(m, d, it["geoms"])
        sizes[key] = hi - lo
        it["size"] = sizes[key]

    # 阶段 2：按半宽 + 间距沿 X 排开
    gap = 0.55
    xs = []
    cur = 0.0
    for spec in SPECS:
        half = sizes[spec["key"]][0] / 2.0
        cur += half
        xs.append(cur)
        cur += half + gap
    span = cur - gap
    offset = -span / 2.0
    xs = [x + offset for x in xs]

    # 阶段 3：落位 + Z 贴地（X2 悬停 0.5m）。根 body 若是 freejoint，位置必须走 qpos。
    def _root_free(m, b):
        j = m.body_jntadr[b]
        if 0 <= j < m.njnt and m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
            return m.jnt_qposadr[j]
        return None

    for spec, x in zip(SPECS, xs):
        it = info[spec["key"]]
        qa = _root_free(m, it["bid"])
        if qa is not None:
            d.qpos[qa] = x
            d.qpos[qa + 2] = 0.0
        else:
            m.body_pos[it["bid"]] = [x, 0.0, 0.0]
    mujoco.mj_forward(m, d)
    for spec, x in zip(SPECS, xs):
        it = info[spec["key"]]
        lo, hi = robot_aabb(m, d, it["geoms"])
        target = 0.5 if spec["hover"] else 0.0
        qa = _root_free(m, it["bid"])
        if qa is not None:
            d.qpos[qa + 2] += target - lo[2]
        else:
            m.body_pos[it["bid"]][2] += target - lo[2]
        mujoco.mj_forward(m, d)

    bbox_lo = np.array([np.inf] * 3)
    bbox_hi = np.array([-np.inf] * 3)
    for spec in SPECS:
        it = info[spec["key"]]
        lo, hi = robot_aabb(m, d, it["geoms"])
        it["aabb"] = (lo.tolist(), hi.tolist())
        it["x"] = float(d.xpos[it["bid"]][0])
        it["height"] = float(hi[2] - lo[2])
        it["center"] = ((lo + hi) / 2.0).tolist()
        bbox_lo = np.minimum(bbox_lo, lo)
        bbox_hi = np.maximum(bbox_hi, hi)
    return dict(info=info, bbox=(bbox_lo.tolist(), bbox_hi.tolist()), span=span)


def _root_of(m, bid):
    while bid != 0 and m.body_parentid[bid] != 0:
        bid = m.body_parentid[bid]
    return bid


# ---------------------------------------------------------------- 相机 / 渲染
def make_camera(model_bbox, width, height, az=270.0, el=-22.0, pad=1.22):
    lo = np.array(model_bbox[0])
    hi = np.array(model_bbox[1])
    center = (lo + hi) / 2.0
    extent = hi - lo
    fovy = 38.0
    dist_v = (extent[2] / 2.0) / np.tan(np.deg2rad(fovy) / 2.0)
    fovx = 2.0 * np.arctan(np.tan(np.deg2rad(fovy) / 2.0) * width / height)
    dist_h = (extent[0] / 2.0) / np.tan(fovx / 2.0)
    dist = max(dist_v, dist_h) * pad + 1.0
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat = np.array([center[0], center[1], max(center[2], 0.45)])
    cam.distance = float(dist)
    cam.azimuth = float(az)
    cam.elevation = float(el)
    return cam


def font(size):
    for p in ("/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/Helvetica.ttc"):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _project(r, model, world_pt, W, H):
    """用渲染器当前相机把世界坐标投到像素坐标（MjvGLCamera + fovy 透视）。"""
    c = r.scene.camera[0]
    pos, fwd, up = (np.asarray(c.pos, float), np.asarray(c.forward, float),
                    np.asarray(c.up, float))
    right = np.cross(fwd, up)
    view = np.asarray(world_pt, float) - pos
    z = float(view @ fwd)
    if z <= 1e-6:
        return None
    x, y = float(view @ right), float(view @ up)
    f = 1.0 / np.tan(np.deg2rad(float(model.vis.global_.fovy)) / 2.0)
    aspect = W / H
    px = (f * x / z / aspect + 1.0) * 0.5 * W
    py = (1.0 - (f * y / z + 1.0) * 0.5) * H
    return float(px), float(py)


def draw_labels(img: Image.Image, r, cam, m, lay) -> Image.Image:
    d = img.convert("RGBA")
    overlay = Image.new("RGBA", d.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(overlay)
    f_name = font(30)
    f_sub = font(20)
    W, H = d.size
    labels = []
    for spec in SPECS:
        it = lay["info"][spec["key"]]
        bottom = np.array(it["aabb"][0])
        anchor = np.array([it["center"][0], it["center"][1], bottom[2] - 0.12])
        pt = _project(r, m, anchor, W, H)
        if pt is None:
            continue
        px, py = pt
        text = spec["label"]
        sub = f'{it["height"]:.2f} m'
        tw = dr.textlength(text, font=f_name)
        sw = dr.textlength(sub, font=f_sub)
        labels.append(dict(px=px, py=py, text=text, sub=sub, bw=max(tw, sw) + 28))
    # 防重叠：按屏幕 x 排序，水平太挤的标签交替上移
    labels.sort(key=lambda t: t["px"])
    prev = None
    for k, t in enumerate(labels):
        t["dy"] = 0.0
        if prev is not None and t["px"] - prev["px"] < (prev["bw"] + t["bw"]) * 0.45:
            t["dy"] = 70.0 * (1 + k % 2)
        prev = t
    bh = 62
    for t in labels:
        px, py = t["px"], t["py"]
        bw = t["bw"]
        x0 = px - bw / 2.0
        y0 = min(max(py - t["dy"], 4.0), H - bh - 6.0)
        dr.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=10,
                             fill=(255, 255, 255, 225), outline=(40, 44, 52, 255), width=2)
        dr.text((px, y0 + 7), t["text"], font=f_name, fill=(25, 28, 34, 255), anchor="ma")
        dr.text((px, y0 + 38), t["sub"], font=f_sub, fill=(95, 100, 110, 255), anchor="ma")
    # 标题
    dr.rectangle([0, 0, W, 60], fill=(255, 255, 255, 210))
    dr.text((W / 2, 30), "6 种机器人同框对比  ·  MuJoCo 渲染", font=font(30),
            fill=(25, 28, 34, 255), anchor="mm")
    return Image.alpha_composite(d, overlay).convert("RGB")


def render_image(m, d, lay, path):
    W, H = 1920, 720
    cam = make_camera(lay["bbox"], W, H)
    r = mujoco.Renderer(m, width=W, height=H)
    r.update_scene(d, camera=cam)
    img = Image.fromarray(r.render())
    img = draw_labels(img, r, cam, m, lay)
    img.save(path)
    r.close()
    return path


def render_video(m, d, lay, path, nframes=180, fps=12, W=1280, H=720):
    cam = make_camera(lay["bbox"], W, H, pad=1.28)
    cam0 = mujoco.MjvCamera()
    cam0.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam0.lookat = cam.lookat.copy()
    cam0.distance = cam.distance
    r = mujoco.Renderer(m, width=W, height=H)
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for i in range(nframes):
        t = i / (nframes - 1)
        az = 270.0 - 42.0 * np.cos(2 * np.pi * (t - 0.5))  # 前方 ±42° 缓慢环绕
        el = -13.0 - 7.0 * np.sin(np.pi * t)
        cam0.azimuth = float(az)
        cam0.elevation = float(el)
        r.update_scene(d, camera=cam0)
        proc.stdin.write(r.render().tobytes())
        if i % 30 == 0:
            print(f"  frame {i}/{nframes}", flush=True)
    proc.stdin.close()
    err = proc.stderr.read().decode()
    rc = proc.wait()
    r.close()
    if rc != 0:
        raise RuntimeError(f"ffmpeg 失败: {err[-1500:]}")
    return nframes


def ffprobe_frames(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames,width,height,r_frame_rate",
         "-of", "json", path], capture_output=True, text=True)
    return json.loads(out.stdout)["streams"][0]


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all")
    args = ap.parse_args()

    result = {"robots": [], "notes": [], "backend": os.environ.get("MUJOCO_GL", "glfw")}

    # 逐个准备（失败跳过）
    prepared = {}
    for spec in SPECS:
        try:
            prepared[spec["key"]] = prepare_standalone(spec)
            result["robots"].append(dict(key=spec["key"], label=spec["label"],
                                         src=spec["src"], mode=spec["mode"], ok=True))
        except Exception as e:
            print(f"[SKIP] {spec['key']}: {e}", file=sys.stderr)
            result["robots"].append(dict(key=spec["key"], label=spec["label"],
                                         src=spec["src"], mode=spec["mode"], ok=False,
                                         error=str(e)))
    scene_xml = build_scene_xml(prepared)
    result["scene_xml"] = scene_xml
    print("scene:", scene_xml)

    m = mujoco.MjModel.from_xml_path(scene_xml)
    m.vis.global_.offwidth = 1920
    m.vis.global_.offheight = 1080
    d = mujoco.MjData(m)
    lay = layout(m, d)
    print("layout:")
    for spec in SPECS:
        it = lay["info"][spec["key"]]
        print(f"  {spec['key']:7s} x={it['x']:+.2f} h={it['height']:.2f} "
              f"size={np.round(it['size'],2).tolist()} zbase={it['aabb'][0][2]:.3f}")
    print("bbox:", np.round(lay["bbox"][0], 2).tolist(), np.round(lay["bbox"][1], 2).tolist())

    if args.stage in ("all", "image"):
        p = render_image(m, d, lay, os.path.join(HERE, "all_robots.png"))
        print("image:", p)
        result["image"] = p
    if args.stage in ("all", "video"):
        p = os.path.join(HERE, "all_robots.mp4")
        render_video(m, d, lay, p)
        info = ffprobe_frames(p)
        print("video:", p, info)
        result["video"] = dict(path=p, probe=info,
                               size_bytes=os.path.getsize(p))
    with open(os.path.join(HERE, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
