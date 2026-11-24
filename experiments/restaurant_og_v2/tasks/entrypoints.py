"""共享 CLI：validate 只读编译，run 使用新输出，历史 PASS 不冒充新执行。"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from scenes.base import OUTPUT_ROOT, absolute_assets, asset_dependencies, safe_output, sha256
from tasks.registry import ALL_NAMES, DEMOS, TASKS, create_scene, get_config


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def successful(result):
    return result.get('success') is True or result.get('passed') is True


def source_hashes(name):
    config = get_config(name)
    group = 'demos' if name in DEMOS else 'tasks'
    paths = [ROOT/'tasks/registry.py', ROOT/'tasks/entrypoints.py', ROOT/'tasks/__init__.py',
             ROOT/group/name/'run.py', ROOT/group/name/'render.py', ROOT/group/name/'config.json']
    paths += [ROOT/path for path in config['backend_sources']]
    return {str(p.relative_to(ROOT)): sha256(p) for p in dict.fromkeys(paths)}


def demo_cli(config):
    """静态核对已读 CLI，不执行 test_* 模块，固定目录不伪装成 output 参数。"""
    tree = ast.parse((ROOT/config['legacy_script']).read_text())
    flags = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'add_argument':
            flags.update(arg.value for arg in node.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str))
    argv = config['legacy_argv']
    for token in argv:
        if token.startswith('--') and token not in flags:
            raise ValueError(f'原 CLI 不支持 {token}')
    return {'script': config['legacy_script'], 'argv': argv, 'declared_flags': sorted(flags),
            'historical_cli_output_supported': False, 'new_entry_output_supported': True,
            'new_runner': 'demos/runners.py', 'reason': config['run_limitation']}


def history_manifest(name):
    config = get_config(name)
    media = config['media']
    paths = {key: ROOT/value for key, value in media.items() if key != 'sha256'}
    hashes = {key: sha256(path) for key, path in paths.items()}
    errors = [f'历史 {key} 哈希不符' for key, expected in media['sha256'].items() if hashes.get(key) != expected]
    result = json.loads(paths['result'].read_text())
    metadata = json.loads(paths['manifest'].read_text())
    if not successful(result):
        errors.append('历史 result 必须 success=true 或 passed=true')
    if metadata.get('result_success') is not True:
        errors.append('历史视频 manifest 的 result_success 不为 true')
    keys = {'scene': 'scene_sha256', 'trajectory': 'trajectory_sha256', 'result': 'result_sha256',
            'trace': 'bt_trace_sha256', 'source': 'video_sha256'}
    for key, field in keys.items():
        if key in hashes and field in metadata and hashes[key] != metadata[field]:
            errors.append(f'视频 manifest {field} 不符')
    for relative, expected in metadata.get('source_sha256', {}).items():
        path = paths['manifest'].parent/relative
        if not path.is_file() or sha256(path) != expected:
            errors.append(f'视频 manifest source_sha256 不符：{relative}')
    for key, filename in metadata.get('source_files', {}).items():
        mapped = 'trace' if key == 'bt_trace' else key
        if mapped in paths and Path(filename).resolve() != paths[mapped].resolve():
            errors.append(f'视频 manifest source_files 路径不符：{key}')
    stale = []
    for relative, expected in result.get('source_sha256', {}).items():
        path = ROOT/relative
        if not path.is_file() or sha256(path) != expected:
            stale.append(relative)
    return {'name': name, 'passed': not errors, 'historical_only': True, 'physics_steps': 0,
            'new_run_success': None, 'media_source': str(paths['source']),
            'files': {key: str(path) for key, path in paths.items()}, 'sha256': hashes,
            'historical_result_success': successful(result), 'errors': errors,
            'historical_physics_source_drift': stale,
            'note': '只读检查历史视频、结果及哈希；不执行物理，不证明新入口端到端成功。'}


def validate_run(name):
    from unittest.mock import patch
    import mujoco
    config = get_config(name)
    def no_step(*args, **kwargs):
        raise AssertionError('--validate 禁止物理步进')
    with patch.object(mujoco, 'mj_step', side_effect=no_step), \
         patch.object(mujoco, 'mj_step1', side_effect=no_step), \
         patch.object(mujoco, 'mj_step2', side_effect=no_step):
        scene = create_scene(name).build(None)
        dimensions = scene.dimensions
        assets = asset_dependencies(scene.xml)
        history = history_manifest(name)
        execution_scene = None
        if name == 'garden_delivery':
            # 原 runner 当前无 ArmedGardenScene 时使用快照，不能把新 GardenScene 冒称实际后端。
            from scenes import garden
            if not hasattr(garden, 'ArmedGardenScene'):
                snapshot = ROOT/'home_r1_spot/armed_delivery/scene.xml'
                xml = absolute_assets(snapshot.read_text(), snapshot)
                model = mujoco.MjModel.from_xml_string(xml)
                execution_scene = {'provider': 'compiled_snapshot_fallback', 'source': str(snapshot),
                                   'sha256': sha256(snapshot), 'nq': int(model.nq),
                                   'note': '注册 GardenScene 已编译；实际 runner 暂用已编译快照。'}
        cli = demo_cli(config) if name in DEMOS else None
    missing = [a['path'] for a in assets if not a['exists']]
    return {'name': name, 'mode': 'validate_only', 'passed': history['passed'] and not missing,
            'physics_steps': 0, 'controller_execution': False, 'new_run_success': None,
            'backend': config['backend'], 'dimensions': dimensions,
            'assets_checked': len(assets), 'external_assets': sum(a['external'] for a in assets),
            'missing_assets': missing, 'scene_manifest': scene.manifest,
            'execution_scene': execution_scene, 'history': history, 'demo_cli': cli,
            'source_sha256': source_hashes(name),
            'contract': '仅编译模型、检查资产/registry/历史媒体及哈希，不初始化任务、不执行物理、不写输出。'}


def new_output(path):
    path = safe_output(path)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise FileExistsError(f'新运行输出必须为空或不存在，拒绝覆盖 {path}')
    path.mkdir(parents=True, exist_ok=True)
    return path


def execute(name, output, seconds=None):
    config = get_config(name)
    if seconds is not None and (not math.isfinite(seconds) or seconds <= 0):
        raise ValueError('seconds 必须是正数')
    from planning.legacy import load_module, redirected
    out = new_output(output)
    write_json(out/'run_manifest.json', {'name': name, 'backend': config['backend'],
               'output': str(out), 'seconds': seconds if seconds is not None else config['default_seconds'],
               'historical_trajectory_reused': False, 'source_sha256': source_hashes(name),
               'note': config['run_limitation']})
    if name in DEMOS:
        from demos.runners import run
        result = run(name, out, seconds=seconds)
    elif name in tuple(TASKS)[:4]:
        from tasks.restaurant_runner import run
        result = run(config['legacy_id'], output=out, seconds=seconds)
    elif name == 'garden_delivery':
        from tasks.garden_delivery.runner import run
        result = run(output=out, seconds=seconds if seconds is not None else config['default_seconds'])
    else:
        from tasks.r1_dual_arm.runner import run
        result = run(out, seconds=seconds if seconds is not None else config['default_seconds'])
        write_json(out/'bt_trace.json', result['trace'])
    evidence = {p.name: sha256(p) for p in out.iterdir() if p.is_file() and p.name != '.run.lock'}
    write_json(out/'execution_manifest.json', {'name': name, 'backend': config['backend'],
               'completed': True, 'new_run_success': successful(result), 'evidence_sha256': evidence,
               'source_sha256': source_hashes(name), 'historical_trajectory_reused': False})
    print(json.dumps({'name': name, 'output': str(out), 'success': successful(result),
                      'backend': config['backend']}, ensure_ascii=False))
    return 0 if successful(result) else 1


def run_entry(name, argv=None):
    config = get_config(name)
    parser = argparse.ArgumentParser(description=f"{name}；{config['backend']}；默认实际运行，--validate 只读不执行物理。")
    parser.add_argument('--validate', action='store_true', help='只编译资产并核对 registry/历史视频 success/hash；不执行物理、不写输出')
    parser.add_argument('--seconds', type=float, help='本次仿真最大秒数；限时未完成如实标记失败，不使用历史 PASS')
    parser.add_argument('--output', type=Path, default=OUTPUT_ROOT/name, help='新运行目录，默认 outputs/reorganized/<name>，必须为空或不存在')
    args = parser.parse_args(argv)
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds <= 0):
        parser.error('--seconds 必须为有限正数')
    try:
        if args.validate:
            result = validate_run(name)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result['passed'] else 1
        return execute(name, args.output, args.seconds)
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        parser.exit(2, f'{name}: {error}\n')


def render_entry(name, argv=None):
    parser = argparse.ArgumentParser(description=f'{name}：历史验证或本次成功输出的独立 MjData 轻量回放；不执行物理。')
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--validate', action='store_true', help='只读历史视频 source manifest 与 success/hash；不执行物理')
    modes.add_argument('--video', action='store_true', help='回放 --output 内本次成功的完整 scene/trajectory；--frames 可限制为冒烟片段')
    modes.add_argument('--preview', action='store_true', help='只抽取本次成功输出的一帧 PNG')
    parser.add_argument('--output', type=Path, default=OUTPUT_ROOT/name, help='本次运行证据与新渲染共用目录')
    parser.add_argument('--frames', type=int, default=None, help='可选冒烟片段帧数；默认生成整段12fps视频')
    args = parser.parse_args(argv)
    if args.frames is not None and args.frames < 1:
        parser.error('--frames 必须是正整数')
    try:
        if args.validate:
            result = history_manifest(name)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result['passed'] else 1
        from rendering.replay import replay
        result = replay(name, args.output, frames=1 if args.preview else args.frames, preview=args.preview)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        parser.exit(2, f'{name}: {error}\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='共享入口；直接脚本及 -m 均支持')
    parser.add_argument('name', choices=ALL_NAMES)
    parser.add_argument('mode', choices=('run', 'render'))
    args, rest = parser.parse_known_args()
    raise SystemExit((run_entry if args.mode == 'run' else render_entry)(args.name, rest))
