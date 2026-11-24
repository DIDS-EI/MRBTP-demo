"""Publication frames and full-span videos of verified MRBTP trajectories."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import imageio.v2 as imageio
import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scenes.visual_style import dress, verify_physics, named_geometry_xml
from tasks.registry import get_config


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def nearest(times, target):
    j = min(int(np.searchsorted(times, target)), len(times)-1)
    return j-1 if j > 0 and abs(times[j-1]-target) < abs(times[j]-target) else j


def keyframes(events, times, name):
    starts = [e for e in events if e['event'] == 'start']
    ends = {e['action']: e['time'] for e in events if e['event'] == 'success'}
    frames = [('01_initial', float(times[0])+5.)]
    for event in starts:
        action, robot, start = event['action'], event['robot'], event['time']
        end = ends.get(action, float(times[-1]))
        kind = action.split('(', 1)[0]
        phases = [e for e in events if e['event'] == 'phase' and e.get('robot') == robot and start <= e['time'] <= end]
        if kind in ('Load', 'Unload', 'PickPlace'):
            phase = next((e for e in phases if e.get('phase') in ('transfer', 'travel')), None)
            target = phase['time']+min(1.4, (end-phase['time'])*.15) if phase else start+(end-start)*.5
            frames.append((f'{len(frames)+1:02d}_{robot}_{kind.lower()}', target))
            if kind == 'PickPlace':
                frames.append((f'{len(frames)+1:02d}_{robot}_handoff', end))
        elif kind in ('WalkLoaded', 'FlyLoaded'):
            frames.append((f'{len(frames)+1:02d}_{robot}_transport', start+(end-start)*.55))
    frames.append((f'{len(frames)+1:02d}_completed', float(times[-1])))
    return [(label, nearest(times, target)) for label, target in frames]


def restore(model, data, rows, index):
    for name, width in [('qpos', model.nq), ('qvel', model.nv), ('ctrl', model.nu)]:
        if rows[name].shape != (len(rows['time']), width):
            raise ValueError('Trajectory/model mismatch: ' + name)
        getattr(data, name)[:] = rows[name][index]
    data.time = float(rows['time'][index])
    mujoco.mj_forward(model, data)


def camera(task, data, cargo, *, close=False, azimuth=105., elevation=-24.):
    cam = mujoco.MjvCamera()
    if close:
        cam.lookat[:] = data.xpos[cargo] + [0, 0, .16]
        cam.distance = 2.25 if task['kind'] != 'panda' else 1.65
        cam.azimuth = 35.
        cam.elevation = -32.
    else:
        positions = np.array([r.get('work', r['initial']) for r in task['robots']])
        center = positions.mean(axis=0)
        cam.lookat[:] = [center[0], .12, .60 if task['kind'] != 'panda' else .90]
        cam.distance = 6.8 if task['kind'] == 'drone' else (5.6 if task['kind'] == 'panda' else 6.0)
        cam.azimuth, cam.elevation = azimuth, elevation
    return cam


def font(size):
    paths = ['/System/Library/Fonts/Helvetica.ttc', '/System/Library/Fonts/Supplemental/Arial.ttf']
    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def montage(images, labels, path, *, columns=3, tile_width=800):
    tile_height = round(images[0].height*tile_width/images[0].width)
    rows = (len(images)+columns-1)//columns
    canvas = Image.new('RGB', (columns*tile_width, rows*(tile_height+50)), 'white')
    draw = ImageDraw.Draw(canvas)
    for i, (image, label) in enumerate(zip(images, labels)):
        x, y = (i%columns)*tile_width, (i//columns)*(tile_height+50)
        canvas.paste(image.resize((tile_width, tile_height), Image.Resampling.LANCZOS), (x, y))
        draw.text((x+12, y+tile_height+12), label, fill=(38, 48, 48), font=font(23))
    canvas.save(path, dpi=(300, 300))


def render(name, source, output, *, video=True, fps=24, speed=3., azimuth=105., elevation=-24., preview=False):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError('Refusing to overwrite media: ' + str(output))
    output.mkdir(parents=True, exist_ok=True)
    paths = {n: source/n for n in ('scene.xml', 'trajectory.npz', 'result.json', 'events.json',
                                  'bt_trace.json', 'run_manifest.json', 'execution_manifest.json')}
    before = {n: sha(p) for n, p in paths.items()}
    result = json.loads(paths['result.json'].read_text())
    execution = json.loads(paths['execution_manifest.json'].read_text())
    run = json.loads(paths['run_manifest.json'].read_text())
    if not result['success'] or not execution['new_run_success'] or execution['name'] != name or run['name'] != name:
        raise ValueError('Only this task\'s newly successful physics evidence can be rendered')
    if execution['historical_trajectory_reused'] is not False:
        raise ValueError('Historical trajectory reuse is forbidden')
    for n in ('scene.xml', 'trajectory.npz', 'result.json', 'bt_trace.json'):
        if execution['evidence_sha256'][n] != before[n]:
            raise ValueError('Evidence hash mismatch: ' + n)
    config = get_config(name)
    task = next(t for t in json.loads((ROOT/'scenes/tasks.json').read_text())['tasks'] if t['id'] == config['legacy_id'])
    original_xml = paths['scene.xml'].read_text()
    styled_xml, style = dress(original_xml, task, output/'textures')
    (output/'presentation_scene.xml').write_text(styled_xml)
    original, model = mujoco.MjModel.from_xml_string(named_geometry_xml(original_xml)), mujoco.MjModel.from_xml_string(styled_xml)
    audit = verify_physics(original, model)
    data = mujoco.MjData(model)
    cargo = model.body(config['cargo_bodies'][0]).id
    events = json.loads(paths['events.json'].read_text())
    option = mujoco.MjvOption()
    option.geomgroup[3] = 0
    option.sitegroup[:] = 0
    frames, image_records = [], []
    started = time.monotonic()

    def no_step(*args, **kw):
        raise AssertionError('Presentation rendering must not advance physics')

    with patch.object(mujoco, 'mj_step', side_effect=no_step), patch.object(mujoco, 'mj_step1', side_effect=no_step), \
         patch.object(mujoco, 'mj_step2', side_effect=no_step), np.load(paths['trajectory.npz'], allow_pickle=False) as rows:
        times = rows['time']
        selected = keyframes(events, times, name)
        width, height = (1280, 720) if preview else (2560, 1440)
        renderer = mujoco.Renderer(model, width=width, height=height)
        try:
            if preview:
                label, index = selected[len(selected)//2]
                restore(model, data, rows, index)
                images, labels = [], []
                for angle in (75., 95., 115., 135., 155., 175.):
                    cam = camera(task, data, cargo, azimuth=angle, elevation=elevation)
                    renderer.update_scene(data, camera=cam, scene_option=option)
                    image = Image.fromarray(renderer.render().copy())
                    filename = f'camera_{int(angle)}.png'
                    image.save(output/filename, dpi=(300, 300))
                    images.append(image)
                    labels.append(f'azimuth {angle:.0f} | t={data.time:.2f}s')
                    image_records.append({'file': filename, 'index': index, 'time': data.time, 'azimuth': angle})
                montage(images, labels, output/'camera_selection.png')
            else:
                for label, index in selected:
                    restore(model, data, rows, index)
                    for view in ('overview', 'closeup'):
                        cam = camera(task, data, cargo, close=view=='closeup', azimuth=azimuth, elevation=elevation)
                        renderer.update_scene(data, camera=cam, scene_option=option)
                        image = Image.fromarray(renderer.render().copy())
                        filename = f'{label}_{view}.png'
                        image.save(output/filename, dpi=(300, 300))
                        image_records.append({'file': filename, 'stage': label, 'view': view,
                                              'index': index, 'time': float(data.time),
                                              'camera': {'lookat': cam.lookat.tolist(), 'distance': cam.distance,
                                                         'azimuth': cam.azimuth, 'elevation': cam.elevation}})
                        if view == 'overview':
                            frames.append(image)
                montage(frames, [f'({chr(97+i)}) {label[3:].replace("_", " ")} | {times[index]:.1f} s'
                                 for i, (label, index) in enumerate(selected)], output/'paper_storyboard.png')
        finally:
            renderer.close()
        if not preview:
            original.vis.global_.offwidth, original.vis.global_.offheight = width, height
            raw_data = mujoco.MjData(original)
            raw_cargo = original.body(config['cargo_bodies'][0]).id
            raw_renderer = mujoco.Renderer(original, width=width, height=height)
            try:
                for label, index in selected:
                    restore(original, raw_data, rows, index)
                    cam = camera(task, raw_data, raw_cargo, azimuth=azimuth, elevation=elevation)
                    raw_renderer.update_scene(raw_data, camera=cam, scene_option=option)
                    raw_image = Image.fromarray(raw_renderer.render().copy())
                    filename = f'{label}_raw.png'
                    raw_image.save(output/filename, dpi=(300, 300))
                    image_records.append({'file': filename, 'stage': label, 'view': 'raw_original',
                                          'index': index, 'time': float(raw_data.time), 'visual_dressing': False})
            finally:
                raw_renderer.close()
        video_record = None
        if video and not preview:
            renderer = mujoco.Renderer(model, width=1280, height=720)
            targets = np.arange(times[0], times[-1], speed/fps)
            indices = [nearest(times, t) for t in targets]
            if not indices or indices[-1] != len(times)-1:
                indices.append(len(times)-1)
            writer = imageio.get_writer(str(output/'rollout.mp4'), fps=fps, codec='libx264',
                                        quality=8, macro_block_size=16,
                                        output_params=['-pix_fmt', 'yuv420p', '-crf', '18'])
            try:
                for k, index in enumerate(indices):
                    restore(model, data, rows, index)
                    cam = camera(task, data, cargo, azimuth=azimuth, elevation=elevation)
                    renderer.update_scene(data, camera=cam, scene_option=option)
                    image = Image.fromarray(renderer.render().copy())
                    draw = ImageDraw.Draw(image)
                    draw.rounded_rectangle((14, 14, 590, 64), radius=9, fill=(249, 250, 247))
                    draw.text((28, 25), f'MRBTP | {name} | {data.time:.1f} s | {speed:g}x replay',
                              fill=(32, 49, 48), font=font(20))
                    writer.append_data(np.asarray(image))
                    if k%240 == 0:
                        print(f'{name}: video {k}/{len(indices)}, physical t={data.time:.1f}s', flush=True)
            finally:
                writer.close()
                renderer.close()
            reader = imageio.get_reader(str(output/'rollout.mp4'))
            try:
                decoded = reader.count_frames()
            finally:
                reader.close()
            if decoded != len(indices):
                raise RuntimeError('MP4 frame-count integrity check failed')
            video_record = {'file': 'rollout.mp4', 'fps': fps, 'speed': speed, 'frames': decoded,
                            'duration_seconds': decoded/fps, 'physical_start_seconds': float(times[0]),
                            'physical_end_seconds': float(times[-1]), 'complete_trajectory_span': True,
                            'cuts': False, 'interpolation': False, 'sample_indices': indices}
    if before != {n: sha(p) for n, p in paths.items()}:
        raise AssertionError('Rendering modified original physics evidence')
    artifacts = {str(p.relative_to(output)): sha(p) for p in output.rglob('*') if p.is_file()}
    manifest = {'task': name, 'source_success': True, 'source': str(source),
                'source_sha256': before, 'output': str(output), 'style': style,
                'physics_parameter_audit': audit, 'physics_steps': 0,
                'inputs_unchanged': True, 'preview': preview, 'png_resolution': [width, height],
                'images': image_records, 'video': video_record, 'artifact_sha256': artifacts,
                'renderer_source_sha256': {str(p.relative_to(ROOT)): sha(p) for p in
                                          (Path(__file__), ROOT/'scenes/visual_style.py')},
                'wall_seconds': time.monotonic()-started,
                'paper_disclosure': 'MuJoCo visualization of a verified MRBTP rollout. Architectural dressing is visual-only; it was not a newly tested obstacle environment. Robot/cargo states are unmodified recorded samples.'}
    (output/'media_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps({'task': name, 'output': str(output), 'images': len(image_records),
                      'video': video_record and {k:v for k,v in video_record.items() if k!='sample_indices'},
                      'physics_audit': audit['passed']}, ensure_ascii=False, indent=2), flush=True)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True, choices=('fetch_go2_delivery', 'triple_franka_relay', 'spot_fetch_return', 'fetch_x2_delivery'))
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--images-only', action='store_true')
    parser.add_argument('--fps', type=int, default=24)
    parser.add_argument('--speed', type=float, default=3.)
    parser.add_argument('--azimuth', type=float, default=105.)
    parser.add_argument('--elevation', type=float, default=-24.)
    args = parser.parse_args()
    if args.fps <= 0 or not np.isfinite(args.speed) or args.speed <= 0:
        parser.error('fps and speed must be positive')
    render(args.task, args.source, args.output, video=not args.images_only, fps=args.fps,
           speed=args.speed, azimuth=args.azimuth, elevation=args.elevation, preview=args.preview)
