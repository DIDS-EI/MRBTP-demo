"""OG 场景库地图展示渲染：每个地图 6 张多视角图 + 1 段环绕视频（只读，不推进物理）。"""
import json
import subprocess
import sys
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

LIB = Path('/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/scene_editor_web/scene_library/xml')
OUT = Path(__file__).resolve().parent / 'maps'
W, H, FPS, FRAMES = 1280, 720, 12, 144

# 6 个视角：(方位角, 俯仰角, 距离系数, 名字)
VIEWS = [
    (135, -25, 1.15, 'view_01_overview'),     # 全景俯视 45°
    ( 30,  -8, 0.85, 'view_02_eyelevel'),     # 低角度人视
    ( 90, -15, 1.30, 'view_03_front'),        # 正面远景
    (180, -20, 1.10, 'view_04_side'),         # 侧向
    ( 45, -70, 1.25, 'view_05_topdown'),      # 高空俯视
    ( 20, -12, 0.45, 'view_06_detail'),       # 局部细节
]


def scene_bounds(model, data):
    """按实际 geom 计算场景中心与尺度；排除天空/草地等超大背景几何。"""
    pos = np.asarray(data.geom_xpos)
    if pos.size == 0:
        return np.zeros(3), 10.0
    half = np.abs(np.asarray(model.geom_size))
    radius = half.max(axis=1)
    types = np.asarray(model.geom_type)
    valid = types != int(mujoco.mjtGeom.mjGEOM_PLANE)
    valid &= (radius > 0.01) & (radius < 15.0)          # 排除超大地面/背景体
    if valid.sum() >= 8:
        med = np.median(radius[valid])
        valid &= radius <= med * 15                      # 再排除远超中位数的异常体
    p = pos[valid] if valid.sum() >= 8 else pos
    lo = np.percentile(p, 3, axis=0)
    hi = np.percentile(p, 97, axis=0)
    center = (lo + hi) / 2.0
    extent = max(float(np.linalg.norm(hi - lo)), 4.0)
    return center, extent


def make_camera(center, extent, azimuth, elevation, dist_scale):
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = center
    cam.distance = max(extent * dist_scale, 1.0)
    cam.azimuth = azimuth
    cam.elevation = elevation
    return cam


def encode_video(frames, path):
    cmd = ['ffmpeg', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
           '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', 'veryfast',
           '-movflags', '+faststart', str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for frame in frames:
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode()
    if proc.wait() != 0:
        raise RuntimeError(f'ffmpeg 失败: {err[-400:]}')
    return path.stat().st_size


def render_map(xml_path, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    model = mujoco.MjModel.from_xml_path(str(xml_path))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)          # 静态场景：只需一次 forward，不 mj_step
    center, extent = scene_bounds(model, data)

    report = {'scene': xml_path.stem, 'ngeom': int(model.ngeom), 'nbody': int(model.nbody),
              'center': [round(float(v), 3) for v in center],
              'extent': round(extent, 3), 'outputs': {}, 'status': 'ok'}

    with mujoco.Renderer(model, width=W, height=H) as renderer:
        for azimuth, elevation, scale, name in VIEWS:
            cam = make_camera(center, extent, azimuth, elevation, scale)
            renderer.update_scene(data, cam)
            img = renderer.render()
            path = out_dir / f'{name}.png'
            Image.fromarray(img).save(path)
            report['outputs'][path.name] = path.stat().st_size

        # 环绕视频：方位角匀速转一圈
        frames = []
        for i in range(FRAMES):
            cam = make_camera(center, extent, 360.0 * i / FRAMES, -22.0, 1.10)
            renderer.update_scene(data, cam)
            frames.append(renderer.render())

    video = out_dir / 'tour.mp4'
    size = encode_video(frames, video)
    report['video'] = {'frames': len(frames), 'fps': FPS, 'wh': f'{W}x{H}',
                       'codec': 'h264', 'bytes': size}
    return report


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    targets = sorted(LIB.glob('*.xml'))
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only:
        targets = [p for p in targets if only in p.stem]
    report = {}
    if (OUT / '_render_report.json').exists():
        report = json.loads((OUT / '_render_report.json').read_text())
    for xml_path in targets:
        name = xml_path.stem
        if report.get(name, {}).get('status') == 'ok' and (OUT / name / 'tour.mp4').exists():
            print(f'跳过已完成 {name}')
            continue
        try:
            report[name] = render_map(xml_path, OUT / name)
            print(f'OK   {name:28s} extent={report[name]["extent"]:6.1f} '
                  f'video={report[name]["video"]["bytes"] // 1024}KB')
        except Exception as exc:
            report[name] = {'scene': name, 'status': 'failed',
                            'error': f'{type(exc).__name__}: {exc}'}
            print(f'FAIL {name:28s} {type(exc).__name__}: {str(exc)[:90]}')
        (OUT / '_render_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    ok = sum(1 for v in report.values() if v.get('status') == 'ok')
    print(f'\n完成 {ok}/{len(report)} 个场景')


if __name__ == '__main__':
    main()
