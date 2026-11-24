"""轻量双视图回放：独立 MjData、第三人称与真实碰撞接触点近景。"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from scenes.base import safe_output, sha256
from tasks.registry import get_config
from tasks.entrypoints import source_hashes, successful, write_json

NOTE = ('新 replay 是简化双视图抽帧/回放，与历史 layout 不同；不代表新物理执行。'
        '完整历史三屏仍可通过 registry media.source 或旧 render.py 访问。'
        '接触点来自独立 MjData 的 mj_forward 碰撞几何，不声称重现录制时求解器力。')


def replay(name, output, frames=None, preview=False):
    import json
    import mujoco
    import numpy as np
    from PIL import Image, ImageDraw
    from unittest.mock import patch

    if frames is not None and (not isinstance(frames, int) or frames < 1):
        raise ValueError('frames 必须是正整数；不传表示整段回放')
    if preview and frames != 1:
        raise ValueError('preview 必须一帧')
    out = safe_output(output)
    paths = {key: out/filename for key, filename in
             [('scene', 'scene.xml'), ('trajectory', 'trajectory.npz'), ('result', 'result.json'),
              ('trace', 'bt_trace.json'), ('run', 'run_manifest.json'), ('execution', 'execution_manifest.json')]}
    before = {key: sha256(path) for key, path in paths.items()}
    result = json.loads(paths['result'].read_text())
    run = json.loads(paths['run'].read_text())
    execution = json.loads(paths['execution'].read_text())
    if run.get('name') != name or execution.get('name') != name:
        raise ValueError('本次 run/execution manifest 与入口不一致')
    if run.get('historical_trajectory_reused') is not False or execution.get('historical_trajectory_reused') is not False:
        raise ValueError('拒绝复用历史 trajectory 作为本次运行')
    if not successful(result) or execution.get('new_run_success') is not True:
        raise ValueError('只回放本次 success=true 或 passed=true；限时未完成结果不能用历史 PASS 替代')
    for key in ('scene', 'trajectory', 'result', 'trace'):
        if execution['evidence_sha256'].get(paths[key].name) != before[key]:
            raise ValueError(f'本次执行证据哈希不符：{key}')
    stem = 'replay_preview' if preview else 'replay'
    image_path = out/(stem+'.png')
    video_path = out/'replay.mp4'
    manifest_path = out/(stem+'_manifest.json')
    targets = [image_path, manifest_path] + ([] if preview else [video_path])
    if any(path.exists() for path in targets):
        raise FileExistsError('渲染目标已存在；保留现有渲染，不覆盖')
    model = mujoco.MjModel.from_xml_path(str(paths['scene']))
    data = mujoco.MjData(model)
    config = get_config(name)
    cargo = {model.body(body).id for body in config['cargo_bodies']}
    focus = [model.body(body).id for body in config['focus_bodies']]
    speed, fps = float(config['render']['speed']), 12
    def no_step(*args, **kwargs):
        raise AssertionError('replay 禁止物理步进')
    def restore(rows, index):
        for key, width in [('qpos', model.nq), ('qvel', model.nv), ('ctrl', model.nu)]:
            if rows[key].shape != (len(rows['time']), width):
                raise ValueError(f'trajectory {key} 维度与本次 scene 不一致')
            getattr(data, key)[:] = rows[key][index]
        data.time = float(rows['time'][index])
        mujoco.mj_forward(model, data)
    def contacts():
        return [c for c in data.contact if float(c.dist) <= 0 and
                (int(model.geom_bodyid[c.geom1]) in cargo or int(model.geom_bodyid[c.geom2]) in cargo)]
    samples, camera_evidence = [], []
    writer = None
    renderer = None
    with patch.object(mujoco, 'mj_step', side_effect=no_step), \
         patch.object(mujoco, 'mj_step1', side_effect=no_step), \
         patch.object(mujoco, 'mj_step2', side_effect=no_step), \
         np.load(paths['trajectory'], allow_pickle=False) as rows:
        times = rows['time']
        if times.ndim != 1 or not len(times) or not np.isfinite(times).all() or np.any(np.diff(times) < 0):
            raise ValueError('trajectory.time 必须非空、有限且单调')
        # Full replay begins at the true first sample. Explicit frame limits
        # are smoke excerpts, never presented as a complete video.
        count = 1 if preview else int(np.floor((times[-1]-times[0])*fps/speed))+1
        if frames is not None:
            count = min(count, frames)
        targets_s = times[0]+np.arange(count)*speed/fps
        indices = np.searchsorted(times, targets_s).clip(0, len(times)-1)
        previous = np.maximum(indices-1, 0)
        indices = np.where(np.abs(times[previous]-targets_s) < np.abs(times[indices]-targets_s), previous, indices)
        try:
            renderer = mujoco.Renderer(model, height=360, width=640)
            option = mujoco.MjvOption()
            option.geomgroup[3] = 0
            if not preview:
                import imageio.v2 as imageio
                writer = imageio.get_writer(str(video_path), fps=fps, codec='libx264',
                                           macro_block_size=16, output_params=['-pix_fmt', 'yuv420p'])
            for index in indices:
                restore(rows, int(index))
                real = contacts()
                world_points = data.xpos[focus+sorted(cargo)]
                overview = mujoco.MjvCamera()
                overview.lookat[:] = world_points.mean(axis=0)
                overview.distance = max(2., float(np.linalg.norm(np.ptp(world_points, axis=0)))*1.5+1.)
                overview.azimuth, overview.elevation = 125, -35
                detail = mujoco.MjvCamera()
                point = np.asarray(real[0].pos).copy() if real else data.xpos[sorted(cargo)].mean(axis=0)
                detail.lookat[:] = point
                detail.distance, detail.azimuth, detail.elevation = .85, 120, -25
                panels = []
                for camera in (overview, detail):
                    renderer.update_scene(data, camera=camera, scene_option=option)
                    panels.append(renderer.render().copy())
                image = Image.fromarray(np.concatenate(panels, axis=1))
                draw = ImageDraw.Draw(image)
                draw.rectangle((0, 0, 1280, 27), fill=(15, 24, 32))
                label = 'contact geometry close-up' if real else 'cargo close-up (no cargo contact)'
                draw.text((10, 7), f'{name} | recorded t={data.time:.3f}s | third-person', fill='white')
                draw.text((650, 7), label+' | replay only', fill='white')
                if not samples:
                    with image_path.open('xb') as stream:
                        image.save(stream, format='PNG')
                if writer is not None:
                    writer.append_data(np.asarray(image))
                samples.append(int(index))
                camera_evidence.append({'index': int(index), 'time': float(data.time),
                                        'cargo_contact_count': len(real), 'detail_target': point.tolist(),
                                        'contact_geoms': [[model.geom(c.geom1).name, model.geom(c.geom2).name] for c in real]})
        finally:
            if writer is not None:
                writer.close()
            if renderer is not None:
                renderer.close()
    if {key: sha256(path) for key, path in paths.items()} != before:
        raise AssertionError('只读回放修改了本次输入')
    decoded_frames = None
    if not preview:
        import imageio.v2 as imageio
        reader = imageio.get_reader(str(video_path), format='FFMPEG')
        try:
            decoded_frames = reader.count_frames()
        finally:
            reader.close()
        if decoded_frames != len(samples):
            raise RuntimeError(f'Incomplete video: {decoded_frames}/{len(samples)}')
    artifact_hashes = {str(path): sha256(path) for path in targets if path != manifest_path}
    manifest = {'name': name, 'mode': 'preview' if preview else ('full_replay' if frames is None else 'smoke_excerpt'),
                'complete_replay': not preview and frames is None,
                'decoded_frames': decoded_frames,
                'duration_s': len(samples)/fps,
                'physical_start_s': float(times[0]), 'physical_end_s': float(times[-1]),
                'new_run_success': True, 'independent_mjdata': True, 'physics_steps': 0,
                'controller_execution': False, 'interpolation': False, 'inputs_unchanged': True,
                'source_files': {key: str(path) for key, path in paths.items()}, 'input_sha256': before,
                'source_sha256': {**source_hashes(name), 'rendering/replay.py': sha256(Path(__file__))},
                'artifact_sha256': artifact_hashes, 'fps': fps, 'speed': speed, 'frames': len(samples),
                'sample_indices': samples, 'camera_evidence': camera_evidence,
                'view_layout': '左世界第三人称；右真实包裹接触点近景，无接触时明确显示包裹近景',
                'note': NOTE}
    write_json(manifest_path, manifest)
    return manifest


if __name__ == '__main__':
    import argparse
    from tasks.registry import ALL_NAMES
    parser = argparse.ArgumentParser(description='只回放新输出；不执行物理，历史视频只读')
    parser.add_argument('--task', required=True, choices=ALL_NAMES)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--frames', type=int, default=None)
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    replay(args.task, args.output, frames=1 if args.preview else args.frames, preview=args.preview)
