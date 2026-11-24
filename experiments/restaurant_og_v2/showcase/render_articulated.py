"""OG 地图中“铰链类”物体（门/窗/柜/冰箱等）集合展示：提取代表实例，网格排开渲染图与视频。

事实说明：原始 OG 场景没有真正的 hinge 关节（纯静态 mesh），这里展示的是
“真实世界中本应可开合”的物体类别，均从源场景按名称提取。
"""
import json
import subprocess
import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

LIB = Path('/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/scene_editor_web/scene_library/xml')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'articulated'
W_IMG, H_IMG = 2200, 1080
W_VID, H_VID = 1280, 720
FPS, FRAMES = 12, 144

CATEGORIES = [
    ('door', '门'), ('window', '窗'), ('cabinet', '柜'),
    ('fridge', '冰箱'), ('microwave', '微波炉'),
    ('dishwasher', '洗碗机'), ('oven', '烤箱'),
]
PER_CATEGORY = 3          # 每类最多取几个实例


def extract_body(source: Path, keyword: str):
    """从源场景提取名字含 keyword 的第一个静态 body 与其依赖资产。"""
    root = ET.parse(source).getroot()
    body = next((x for x in root.findall('worldbody/body') if keyword in x.get('name', '')), None)
    if body is None:
        return None
    body = deepcopy(body)
    original = body.get('name')
    body.set('pos', '0 0 0')
    body.set('quat', '1 0 0 0')
    for b in body.iter('body'):
        for e in list(b):
            if e.tag in ('joint', 'freejoint', 'inertial'):
                b.remove(e)
    assets = {e.get('name'): e for e in root.find('asset')}
    needed = set()

    def collect(e):
        for key in ('mesh', 'material', 'texture'):
            name = e.get(key)
            if name and name not in needed:
                needed.add(name)
                collect(assets[name])
    for e in body.iter():
        collect(e)
    compiler = root.find('compiler')
    meshdir = compiler.get('meshdir', '') if compiler is not None else ''
    copied = []
    for e in root.find('asset'):
        if e.get('name') not in needed:
            continue
        e = deepcopy(e)
        if e.get('file'):
            folder = Path(meshdir) if e.tag == 'mesh' else source.parent
            p = Path(e.get('file'))
            if not p.is_absolute():
                p = folder / p if folder.is_absolute() else source.parent / folder / p
            if not p.is_file():
                return None                      # 资产缺失，放弃该实例
            e.set('file', str(p))
        copied.append(e)
    for e in body.iter('geom'):                  # 只做展示，关碰撞
        e.set('contype', '0')
        e.set('conaffinity', '0')
        e.set('group', '2')
    return body, copied, original


def measure(body, assets):
    """单独加载一次得到 aabb。"""
    r = ET.Element('mujoco')
    ET.SubElement(r, 'compiler', angle='radian')
    ET.SubElement(r, 'asset').extend(deepcopy(assets))
    ET.SubElement(r, 'worldbody').append(deepcopy(body))
    m = mujoco.MjModel.from_xml_string(ET.tostring(r, encoding='unicode'))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    signs = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    pts = []
    for g in range(m.ngeom):
        local = m.geom_aabb[g, :3] + signs * m.geom_aabb[g, 3:]
        pts.extend(local @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g])
    return np.min(pts, axis=0), np.max(pts, axis=0)


def collect_instances():
    """跨 12 个场景为每类收集代表实例（按物体名 hash 去重外观）。"""
    instances = []
    for key, label in CATEGORIES:
        seen, taken = set(), 0
        for f in sorted(LIB.glob('*.xml')):
            if taken >= PER_CATEGORY:
                break
            root = ET.parse(f).getroot()
            for body in root.findall('worldbody/body'):
                name = body.get('name', '')
                if key not in name:                    # cabinet 实为 bottom_cabinet_* 等命名
                    continue
                digest = name.rsplit('_', 1)[0]     # 去掉尾号，按外观 hash 去重
                if digest in seen:
                    continue
                seen.add(digest)
                got = extract_body(f, key)
                if got is None:
                    continue
                body_el, asset_els, original = got
                lo, hi = measure(body_el, asset_els)
                if float((hi - lo).max()) > 3.5:      # 跳过整面墙级超大实例（幕墙/大门组合）
                    continue
                instances.append(dict(cat=key, label=label, scene=f.stem,
                                      original=original, body=body_el, assets=asset_els,
                                      size=hi - lo, lo=lo, hi=hi))
                taken += 1
                break
    return instances


def build_scene(instances):
    """按类别分行网格布局，组装单一展示场景。"""
    root = ET.Element('mujoco', model='og_articulated_showcase')
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    ET.SubElement(ET.SubElement(root, 'visual'), 'global',
                  offwidth='2200', offheight='1080')
    opt = ET.SubElement(root, 'option', timestep='0.002')
    ET.SubElement(opt, 'flag', gravity='disable')        # 静态展示，避免滑动
    asset = ET.SubElement(root, 'asset')
    ET.SubElement(asset, 'texture', name='grid', type='2d', builtin='checker',
                  rgb1='.55 .58 .62', rgb2='.45 .48 .52', width='512', height='512')
    ET.SubElement(asset, 'material', name='floor', texture='grid',
                  texrepeat='20 20', reflectance='0.08')
    world = ET.SubElement(root, 'worldbody')
    ET.SubElement(world, 'light', pos='0 -8 12', dir='0 .5 -1', diffuse='.9 .9 .9')
    ET.SubElement(world, 'light', pos='8 6 8', dir='-1 -.5 -1', diffuse='.4 .4 .42')
    ET.SubElement(world, 'geom', name='floor', type='plane', size='60 60 .1',
                  material='floor', contype='0', conaffinity='0')

    used = set()
    placed = []                                          # (instance, world_pos)
    per_row, y = 6, 0.0
    for start in range(0, len(instances), per_row):
        rows = instances[start:start + per_row]
        width = sum(it['size'][0] + 1.8 for it in rows)
        x = -width / 2.0
        depth = max(it['size'][1] for it in rows) + 2.2
        for it in rows:
            x += it['size'][0] / 2.0 + 0.9
            pos = np.array([x, y, 0.0])
            offset = -(it['lo'] + it['hi']) / 2.0
            offset[2] = -it['lo'][2]                     # 贴地
            pfx = f"i{len(placed)}_"
            outer = ET.SubElement(world, 'body', name=f"item_{len(placed)}",
                                  pos=' '.join(f'{v:.4f}' for v in pos))
            inner = deepcopy(it['body'])
            inner.set('name', f"item_{len(placed)}_v")
            inner.set('pos', ' '.join(f'{v:.4f}' for v in offset))
            for i, e in enumerate(inner.iter()):
                if e is not inner and e.get('name'):
                    e.set('name', f"i{len(placed)}_{i}")
            for e in inner.iter():                       # 资产引用同步加前缀（跨场景防同名冲突）
                for attr in ('mesh', 'material', 'texture'):
                    v = e.get(attr)
                    if v:
                        e.set(attr, pfx + v)
            outer.append(inner)
            for e in it['assets']:
                e2 = deepcopy(e)
                e2.set('name', pfx + e2.get('name'))
                if e2.get('texture'):
                    e2.set('texture', pfx + e2.get('texture'))
                asset.append(e2)
            placed.append((it, pos))
            x += it['size'][0] / 2.0 + 0.9
        y -= depth
    xml = ET.tostring(root, encoding='unicode')
    # 资产引用改名：body 内 mesh/material 引用加同样前缀较复杂；改为全局唯一化
    # —— 简化方案：直接按原始名引用，若重名冲突在编译时暴露再处理。
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    (OUT / 'scene.xml').write_text(xml)
    return m, d, placed


def bounds(m, d):
    pos = np.asarray(d.geom_xpos)
    types = np.asarray(m.geom_type)
    half = np.abs(np.asarray(m.geom_size))
    valid = (types != int(mujoco.mjtGeom.mjGEOM_PLANE)) & (half.max(axis=1) < 30.0)
    p, h = pos[valid], half[valid]
    lo = (p - h).min(axis=0)
    hi = (p + h).max(axis=0)
    return (lo + hi) / 2.0, float(np.linalg.norm(hi - lo))


def make_cam(center, extent, az, el, scale=1.0):
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = center
    cam.distance = extent * scale
    cam.azimuth, cam.elevation = az, el
    return cam


def project(r, m, pt, W, H):
    c = r.scene.camera[0]
    pos, fwd, up = np.asarray(c.pos), np.asarray(c.forward), np.asarray(c.up)
    right = np.cross(fwd, up)
    view = np.asarray(pt, float) - pos
    z = float(view @ fwd)
    if z <= 1e-6:
        return None
    x, y = float(view @ right), float(view @ up)
    f = 1.0 / np.tan(np.deg2rad(float(m.vis.global_.fovy)) / 2.0)
    px = (f * x / z / (W / H) + 1.0) * 0.5 * W
    py = (1.0 - (f * y / z + 1.0) * 0.5) * H
    return float(px), float(py)


def label_image(img, r, m, d, placed):
    overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.truetype('/System/Library/Fonts/STHeiti Medium.ttc', 24)
        title = ImageFont.truetype('/System/Library/Fonts/STHeiti Medium.ttc', 30)
    except OSError:
        font = title = ImageFont.load_default()
    W, H = img.size
    names = dict(CATEGORIES)
    tags = []
    for it, pos in placed:
        anchor = np.array([pos[0], pos[1], it['hi'][2] + 0.12])
        pt = project(r, m, anchor, W, H)
        if pt is None:
            continue
        text = f"{names.get(it['cat'], it['cat'])} · {it['scene']}"
        tw = dr.textlength(text, font=font) + 18
        tags.append(dict(px=pt[0], py=pt[1], text=text, tw=tw))
    # 防重叠：按屏幕 x 排序，水平太挤的交替上移
    tags.sort(key=lambda t: (round(t['py'] / 40), t['px']))
    for k, t in enumerate(tags):
        dy = 0.0
        for q in tags[max(0, k - 3):k]:
            if abs(q['py'] - t['py']) < 46 and abs(q['px'] - t['px']) < (q['tw'] + t['tw']) * 0.55:
                dy = max(dy, q.get('dy', 0.0) + 40.0)
        t['dy'] = dy
    for t in tags:
        px, py = t['px'], t['py'] - t['dy']
        dr.rounded_rectangle([px - t['tw'] / 2, py - 34, px + t['tw'] / 2, py], radius=7,
                             fill=(255, 255, 255, 205), outline=(40, 44, 52, 255), width=2)
        dr.text((px, py - 30), t['text'], font=font, fill=(25, 28, 34, 255), anchor='ma')
    dr.rectangle([0, 0, W, 58], fill=(255, 255, 255, 215))
    dr.text((W / 2, 29), 'OG 场景中的“铰链类”物体集合（门 / 窗 / 柜 / 冰箱 / 微波炉 / 洗碗机 / 烤箱）—— 原始场景为静态 mesh，无真实铰链关节',
            font=title, fill=(25, 28, 34, 255), anchor='mm')
    return Image.alpha_composite(img.convert('RGBA'), overlay).convert('RGB')


def encode(frames, path, W, H):
    cmd = ['ffmpeg', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'medium',
           '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    for fr in frames:
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode()
    if proc.wait() != 0:
        raise RuntimeError(f'ffmpeg: {err[-300:]}')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    instances = collect_instances()
    print(f"提取实例 {len(instances)} 个：",
          {k: sum(1 for i in instances if i['cat'] == k) for k, _ in CATEGORIES})
    m, d, placed = build_scene(instances)
    center, extent = bounds(m, d)
    print(f"场景编译 OK ngeom={m.ngeom} extent={extent:.1f}m")

    with mujoco.Renderer(m, width=W_IMG, height=H_IMG) as r:
        cam = make_cam(center, extent, 270, -24, scale=0.62)
        r.update_scene(d, cam)
        img = label_image(Image.fromarray(r.render()), r, m, d, placed)
        img.save(OUT / 'all_articulated.png')
        print('image:', OUT / 'all_articulated.png')

        frames = []
        for i in range(FRAMES):
            cam = make_cam(center, extent, 360 * i / FRAMES, -28, scale=0.78)
            r.update_scene(d, cam)
            frames.append(r.render())
    encode(frames, OUT / 'all_articulated.mp4', W_VID, H_VID)
    probe = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0',
                            '-show_entries', 'stream=nb_read_frames', '-of', 'json',
                            str(OUT / 'all_articulated.mp4')], capture_output=True, text=True)
    result = {'instances': [{k: (v if k in ('cat', 'label', 'scene', 'original') else None)
                             for k, v in it.items()} for it in instances],
              'count': len(instances), 'video_probe': json.loads(probe.stdout),
              'backend': 'glfw'}
    (OUT / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print('video:', OUT / 'all_articulated.mp4', result['video_probe']['streams'][0])


if __name__ == '__main__':
    main()
