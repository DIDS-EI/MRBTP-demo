"""从官方 COLLADA(.dae) 提取带材质颜色的网格，按颜色分组导出为 MuJoCo 可用 OBJ。

官方 limo_description 的 visual 用 .dae（MuJoCo 不支持），但 .dae 里带有材质颜色：
limo_base.dae 有 1619 个 geometry、4 种颜色（白车身 / 深灰黑 / 红 / 绿指示灯），
limo_wheel.dae 有 3 个 geometry、1 种颜色。这里按颜色把几何分组、逐 geometry 简化后
合并导出，同时写出颜色表供 MJCF 生成 material。
"""
import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import fast_simplification
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parent
SRC = ROOT.parents[1] / "third_party" / "limo_ros2" / "limo_description" / "meshes"
DST = ROOT / "meshes" / "colored"

# (dae 文件, 输出前缀, 目标总面数)
JOBS = [
    ("limo_base.dae", "limo_base", 120000),
    ("limo_wheel.dae", "limo_wheel", 14000),
]


def local(tag):
    return tag.split("}")[-1]


def parse_dae(path):
    """返回 {geometry_id: (verts, faces, rgba)}。"""
    effects, materials, geoms, node_material = {}, {}, {}, {}
    for _, el in ET.iterparse(path, events=("end",)):
        tag = local(el.tag)
        if tag == "effect":
            color = None
            for c in el.iter():
                if local(c.tag) == "diffuse":
                    for cc in c:
                        if local(cc.tag) == "color":
                            color = tuple(round(float(x), 4) for x in cc.text.split())
            effects[el.get("id")] = color
            el.clear()
        elif tag == "material":
            for c in el:
                if local(c.tag) == "instance_effect":
                    materials[el.get("id")] = (c.get("url") or "").lstrip("#")
            el.clear()
        elif tag == "geometry":
            mesh = next(c for c in el if local(c.tag) == "mesh")
            sources = {}
            for s in mesh:
                if local(s.tag) == "source":
                    arr = next((c for c in s if local(c.tag) == "float_array"), None)
                    if arr is not None and arr.text:
                        sources[s.get("id")] = np.fromstring(arr.text, sep=" ", dtype=np.float64)
            verts_el = next(c for c in mesh if local(c.tag) == "vertices")
            vert_input = next(c for c in verts_el if local(c.tag) == "input")
            pos = sources[vert_input.get("source").lstrip("#")].reshape(-1, 3)

            faces = []
            for t in mesh:
                if local(t.tag) != "triangles":
                    continue
                inputs = [c for c in t if local(c.tag) == "input"]
                stride = len(inputs)
                offset = next(i for i, c in enumerate(inputs) if c.get("semantic") == "VERTEX")
                p = next((c for c in t if local(c.tag) == "p"), None)
                if p is None or not p.text:
                    continue
                idx = np.fromstring(p.text, sep=" ", dtype=np.int64)
                faces.append(idx.reshape(-1, stride)[:, offset])
            tri = np.concatenate(faces).reshape(-1, 3) if faces else np.zeros((0, 3), np.int64)
            geoms[el.get("id")] = (pos, tri)
            el.clear()
        elif tag == "node":
            gid = mat = None
            for c in el.iter():
                if local(c.tag) == "instance_geometry":
                    gid = c.get("url").lstrip("#")
                elif local(c.tag) == "instance_material":
                    mat = c.get("target").lstrip("#")
            if gid:
                node_material[gid] = mat
            el.clear()

    out = {}
    for gid, (pos, faces) in geoms.items():
        mat = node_material.get(gid)
        rgba = effects.get(materials.get(mat, ""), None)
        out[gid] = (pos, faces, rgba)
    return out


def simplify(verts, faces, target):
    if len(faces) <= target or target < 4:
        return verts, faces
    v, f = fast_simplification.simplify(
        np.asarray(verts, dtype=np.float32),
        np.asarray(faces, dtype=np.int32),
        target_count=target,
    )
    return v, f


def main():
    DST.mkdir(parents=True, exist_ok=True)
    palette = {}
    for src_name, prefix, target in JOBS:
        geoms = parse_dae(SRC / src_name)
        total = sum(len(f) for _, f, _ in geoms.values())
        groups = defaultdict(list)
        for pos, faces, rgba in geoms.values():
            if len(faces) == 0:
                continue
            groups[rgba].append((pos, faces))

        for rgba, parts in groups.items():
            merged_v, merged_f, offset = [], [], 0
            for pos, faces in parts:
                part = trimesh.Trimesh(vertices=pos, faces=faces, process=True)
                sub_target = max(4, int(round(target * len(faces) / total)))
                v, f = simplify(part.vertices, part.faces, sub_target)
                merged_v.append(np.asarray(v))
                merged_f.append(np.asarray(f) + offset)
                offset += len(v)
            out = trimesh.Trimesh(vertices=np.vstack(merged_v),
                                  faces=np.vstack(merged_f), process=False)
            key = "_".join(f"{int(round(c * 255)):03d}" for c in rgba[:3])
            name = f"{prefix}_{key}.obj"
            out.export(DST / name)
            palette[name] = list(rgba)
            print(f"{src_name} {rgba}: {len(parts)} geoms, {sum(len(f) for _, f in parts)} -> "
                  f"{len(out.faces)} faces, bounds(m)={np.round(out.bounds, 3).tolist()} -> {name}")

    (DST / "palette.json").write_text(json.dumps(palette, indent=2), encoding="utf-8")
    print("palette ->", DST / "palette.json")


if __name__ == "__main__":
    main()
