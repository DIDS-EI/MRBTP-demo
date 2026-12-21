"""把 LIMO 官方网格侧面的 "01" 标识替换为 LIMO PRO 的 "02"。

官方 limo_description 的网格侧面数字是 "01"（LIMO 标准版），LIMO PRO 机身侧面为 "02"。
标识在 .dae 里是 4 个独立 geometry（每侧两个字符：24 面的 "1" 和 48 面的 "0"），
这里把它们剔除，并用扫掠（stroke）方式重新生成 "0" 和 "2" 的实体字形放回原位置。

字符朝向按各侧观察方向摆放，保证从车两侧看过去都读作 "02"。
"""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_colored_meshes import DST, SRC, parse_dae, simplify  # noqa: E402

BASE_DAE = SRC / "limo_base.dae"
TARGET_FACES = 120000

# 官方网格里的侧面标识 geometry（-x 侧与 +x 侧各一组）
LABEL_GEOMS = {"geometry1607", "geometry1617", "geometry1614", "geometry1612"}
LABEL_RGBA = (0.098, 0.098, 0.098, 1.0)

CHAR_W = 0.0175          # 字符宽（原 "0" 宽 17.5 mm）
CHAR_H = 0.0241          # 字符高（原标识 z 0.0401~0.0642）
STROKE = 0.0045          # 笔画宽
Z0 = 0.0401              # 字符底部高度（mesh 局部 z）

# 两侧标识的厚度范围（mesh 局部 x，-x 侧即车体 -y 侧）；外表面比官方略凸 0.6 mm 避免与车身共面
SIDE_X = {
    "neg": (-0.0942, -0.0868),     # (外表面, 内表面)
    "pos": (0.0944, 0.0870),
}
# 每侧两个字符的左边界（mesh 局部 y）与朝向：字符 u 轴方向
#   neg 侧（车 -y 侧）：从该侧看屏幕右 = 世界 +x = 局部 -y  -> ly = y_left - u
#   pos 侧（车 +y 侧）：从该侧看屏幕右 = 局部 +y          -> ly = y_left + u
LAYOUT = {
    "neg": {"sign": -1, "zero": 0.0135, "two": -0.0069},
    "pos": {"sign": +1, "zero": -0.0244, "two": -0.0040},
}


def stroke_outline(path, width, closed):
    """沿 2D 中心线生成左右偏移点（miter 连接）。"""
    n = len(path)
    left, right = [], []
    for i in range(n):
        if closed:
            prev, nxt = path[(i - 1) % n], path[(i + 1) % n]
        else:
            prev, nxt = path[max(i - 1, 0)], path[min(i + 1, n - 1)]
        t1 = path[i] - prev
        t2 = nxt - path[i]
        if not closed and i == 0:          # 端点只有单侧方向，避免零向量
            t1 = t2
        if not closed and i == n - 1:
            t2 = t1
        t1 = t1 / max(np.linalg.norm(t1), 1e-9)
        t2 = t2 / max(np.linalg.norm(t2), 1e-9)
        n1 = np.array([-t1[1], t1[0]])
        n2 = np.array([-t2[1], t2[0]])
        miter = n1 + n2
        norm = np.linalg.norm(miter)
        miter = miter / norm if norm > 1e-9 else n1
        scale = (width / 2) / max(float(np.dot(miter, n1)), 0.5)
        left.append(path[i] + miter * scale)
        right.append(path[i] - miter * scale)
    return np.array(left), np.array(right)


def stroke_mesh(path, width, closed):
    """把 2D 中心线扫掠成带状面片，返回 (verts2d, faces2d, closed)。"""
    left, right = stroke_outline(path, width, closed)
    n = len(path)
    verts = np.vstack([left, right])          # 0..n-1 左, n..2n-1 右
    faces = []
    segs = n if closed else n - 1
    for i in range(segs):
        j = (i + 1) % n
        faces.append([i, j, n + j])
        faces.append([i, n + j, n + i])
    if not closed:                            # 两端封口
        faces.append([0, n, 2 * n - 1])
        faces.append([0, 2 * n - 1, n - 1])
    return verts, np.array(faces), closed


def glyph_zero():
    a = (CHAR_W - STROKE) / 2
    b = (CHAR_H - STROKE) / 2
    t = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    path = np.stack([CHAR_W / 2 + a * np.cos(t), CHAR_H / 2 + b * np.sin(t)], axis=1)
    return stroke_mesh(path, STROKE, closed=True)


def glyph_two():
    """返回若干段 stroke（圆弧 / 斜线 / 底横线），分段生成避免锐角 miter 自交。"""
    r = (CHAR_W - STROKE) / 2
    cu = CHAR_W / 2
    cv = CHAR_H - STROKE / 2 - r
    arc = np.deg2rad(np.linspace(180, -45, 18))
    arc_path = np.array([(cu + r * np.cos(a), cv + r * np.sin(a)) for a in arc])
    diag_path = np.array([arc_path[-1], (STROKE / 2, STROKE / 2)])
    base_path = np.array([(STROKE / 2, STROKE / 2), (CHAR_W - STROKE / 2, STROKE / 2)])
    return [stroke_mesh(p, STROKE, closed=False) for p in (arc_path, diag_path, base_path)]


def fill_side_walls(verts2d, faces2d, closed, side, y_left):
    """带状面片 + 前后两层 + 轮廓侧壁 -> 封闭实体。"""
    x_out, x_in = SIDE_X[side]
    sign = LAYOUT[side]["sign"]
    u, v = verts2d[:, 0], verts2d[:, 1]
    ly = y_left + sign * u
    lz = Z0 + v
    n = len(verts2d)
    front = np.stack([np.full_like(ly, x_out), ly, lz], axis=1)
    back = np.stack([np.full_like(ly, x_in), ly, lz], axis=1)
    verts = np.vstack([front, back])
    faces = [f.copy() for f in faces2d] + [f[::-1] + n for f in faces2d]

    half = n // 2
    for offset in (0, half):                 # 左、右两条轮廓
        segs = half if closed else half - 1
        for i in range(segs):
            a = offset + i
            b = offset + (i + 1) % half
            faces.append([a, b, b + n])
            faces.append([a, b + n, a + n])
    return trimesh.Trimesh(vertices=verts, faces=np.array(faces), process=True)


def build_labels():
    """返回 [(verts, faces, rgba)]，即 4 个新标识字符。"""
    out = []
    for side, cfg in LAYOUT.items():
        for glyph, key in ((glyph_zero(), "zero"), (glyph_two(), "two")):
            segments = glyph if isinstance(glyph, list) else [glyph]
            pieces = []
            for verts2d, faces2d, closed in segments:
                mesh = fill_side_walls(verts2d, faces2d, closed, side, cfg[key])
                if mesh.volume < 0:             # 绕序朝内则整体翻转（无需 networkx）
                    mesh.invert()
                pieces.append(mesh)
            merged = trimesh.util.concatenate(pieces)
            out.append((np.asarray(merged.vertices), np.asarray(merged.faces), LABEL_RGBA))
    return out


def main():
    geoms = parse_dae(BASE_DAE)
    # (pos, faces, rgba, 是否允许简化)；新生成的字形不简化，否则会被压成碎片
    parts = [(pos, faces, rgba, True) for gid, (pos, faces, rgba) in geoms.items()
             if gid not in LABEL_GEOMS and len(faces) > 0]
    removed = [gid for gid in geoms if gid in LABEL_GEOMS]
    print(f"removed label geoms: {sorted(removed)}")
    parts += [(pos, faces, rgba, False) for pos, faces, rgba in build_labels()]

    total = sum(len(f) for _, f, _, _ in parts)
    groups = defaultdict(list)
    for pos, faces, rgba, can_simplify in parts:
        groups[rgba].append((pos, faces, can_simplify))

    for rgba, items in groups.items():
        merged_v, merged_f, offset = [], [], 0
        for pos, faces, can_simplify in items:
            part = trimesh.Trimesh(vertices=pos, faces=faces, process=True)
            if can_simplify:
                target = max(4, int(round(TARGET_FACES * len(faces) / total)))
                v, f = simplify(part.vertices, part.faces, target)
            else:
                v, f = part.vertices, part.faces
            merged_v.append(np.asarray(v))
            merged_f.append(np.asarray(f) + offset)
            offset += len(v)
        out = trimesh.Trimesh(vertices=np.vstack(merged_v), faces=np.vstack(merged_f),
                              process=False)
        key = "_".join(f"{int(round(c * 255)):03d}" for c in rgba[:3])
        name = f"limo_base_{key}.obj"
        out.export(DST / name)
        print(f"{rgba}: {len(items)} parts -> {len(out.faces)} faces -> {name}")


if __name__ == "__main__":
    main()
