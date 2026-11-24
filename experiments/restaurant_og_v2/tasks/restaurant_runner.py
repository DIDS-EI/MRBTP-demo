"""四餐厅原生运行入口；不调用 runtime.run、旧 world 或历史轨迹。

任务调度由 core.btp.MRBTP 生成的每机器人行为树驱动；scripts 仅保留旧测试兼容。
legacy 边界：scenes.restaurant_brunch 仅内存 assemble/initialize 与静态导航。
每个实际物理子步均经适配器 compute_control -> ControlWorld.step。
"""
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import math
import time

import mujoco
import numpy as np

from planning.mrbtp import RestaurantBackend
from scenes.base import ROOT, safe_output, sha256
from scenes.restaurant_brunch import RestaurantBrunchScene, TASK_IDS
from sim.restaurant_world import RestaurantWorld

COPIED_RUNTIME_SOURCE_SHA256 = '97ae8057229813cd95800424b6049190e6fb358912288c146ce0941e56d7ad7f'


def load_task(task_id):
    if task_id not in TASK_IDS:
        raise ValueError(f'非注册餐厅任务 {task_id}')
    return next(t for t in json.loads((ROOT / 'scenes/tasks.json').read_text())['tasks'] if t['id'] == task_id)


# 来源：runtime.py:A/scripts，只生成任务 intents，不使用旧执行后端。
def A(robot, typ, resources, **kw):
    kw['robot'] = robot; kw['type'] = typ; kw['resources'] = resources
    kw['name'] = typ + '(' + robot + (',' + kw['dock'] if 'dock' in kw else '') + \
                 (',' + kw['object'] if 'object' in kw else '') + \
                 (',' + kw['target'] if 'target' in kw else '') + ')'
    return kw


def scripts(task):
    tid = task['id']; c = task.get('carrier')
    if tid == 'og_fetch_go2':
        return [
            [A('fetch0', 'NavigateDock', ('load_bay',)),
             A('fetch1', 'NavigateDock', ('unload_bay',))],
            [A('fetch0', 'Load', ('load_bay',), object='parcel')],
            [A('fetch0', 'Retreat', ('fetch0_retreat',)),
             A('go2', 'WalkLoaded', ('ground_lane',), dock='delivery', object='parcel')],
            [A('fetch1', 'Unload', ('unload_bay',), object='parcel', target='goal')],
            [A('fetch1', 'Retreat', ('fetch1_retreat',))],
        ]
    if tid == 'og_spot_fetch':
        return [
            [A('spot', 'WalkLoaded', ('ground_lane',), dock='delivery', object='parcel'),
             A('fetch1', 'NavigateDock', ('unload_bay',))],
            [A('fetch1', 'Unload', ('unload_bay',), object='parcel', target='goal')],
            [A('fetch1', 'Retreat', ('fetch1_retreat',)),
             A('spot', 'WalkEmpty', ('ground_retreat',), dock='retreat')],
        ]
    if tid == 'og_fetch_x2':
        return [
            [A('drone', 'FlyEmpty', ('air_lane',), dock='pickup')],
            [A('fetch0', 'NavigateDock', ('load_bay',))],
            [A('fetch0', 'Load', ('load_bay',), object='parcel')],
            [A('fetch0', 'Retreat', ('fetch0_retreat',)),
             A('drone', 'FlyLoaded', ('air_lane',), dock='delivery', object='parcel')],
            [A('fetch1', 'NavigateDock', ('unload_bay',))],
            [A('fetch1', 'Unload', ('unload_bay',), object='parcel', target='goal')],
            [A('fetch1', 'Retreat', ('fetch1_retreat',)),
             A('drone', 'FlyEmpty', ('air_retreat',), dock='retreat')],
        ]
    if tid == 'og_triple_franka':
        return [
            [A('arm0', 'PickPlace', ('handoff0',), object='parcel', src='source', dst='handoff0')],
            [A('arm1', 'PickPlace', ('handoff1',), object='parcel', src='handoff0', dst='handoff1')],
            [A('arm2', 'PickPlace', ('goal',), object='parcel', src='handoff1', dst='goal')],
        ]
    raise ValueError(tid)


def physics_sources():
    """新执行闭包与只读建景闭包分列；不把历史媒体/报告纳入物理签名。"""
    native = ['tasks/restaurant_runner.py', 'sim/restaurant_world.py', 'sim/base_world.py',
              'sim/__init__.py', 'robots/__init__.py', 'robots/base.py', 'robots/types.py',
              'robots/components/__init__.py', 'scenes/__init__.py', 'scenes/base.py',
              'scenes/restaurant_brunch/__init__.py', 'planning/__init__.py', 'planning/legacy.py',
              'planning/navigation.py', 'planning/mrbtp.py', 'scenes/tasks.json']
    for kind in ('fetch', 'franka', 'go2', 'spot', 'x2'):
        native += [f'robots/{kind}/__init__.py', f'robots/{kind}/controller.py']
    native += [f'robots/components/{name}.py' for name in
               ('fetch', 'panda', 'diff_drive', 'legged', 'drone', 'drone_pid', 'drone_mixer', 'spot_mobile_controller')]
    initialization = [ROOT / name for name in ('build.py', 'runtime.py', 'concurrent_world.py', 'og_assets.py')]
    initialization += list((ROOT / 'baseline/backends').rglob('*.py'))
    initialization += list((ROOT / 'baseline/behavior_lib').rglob('*.py'))
    initialization += list((ROOT / 'baseline/scenes').rglob('*.json'))
    return {'native_control_and_jobs': sorted({ROOT / name for name in native}),
            'readonly_scene_build_initialization_imports': sorted(set(initialization))}


def source_hashes():
    groups = {key: {str(p.relative_to(ROOT)): sha256(p) for p in paths if p.is_file()}
              for key, paths in physics_sources().items()}
    project = ROOT.parents[1]
    groups['mrbtp_core'] = {'../../' + str(p.relative_to(project)): sha256(p)
                            for p in sorted((project / 'core').rglob('*.py'))}
    return groups, {name: value for group in groups.values() for name, value in group.items()}


def run(task_id, output, *, seconds=None):
    """运行实际动力学并写独立证据；seconds 是从复位算起的最大仿真秒数。

    未达到目标连续稳定 1s 时绝不返回成功。output 必填，工程内只允许
    outputs/reorganized；拒绝覆盖已有结果/历史媒体。
    """
    task = load_task(task_id)
    if seconds is not None and (not math.isfinite(seconds) or seconds <= 0):
        raise ValueError('seconds 必须为有限正数')
    out = safe_output(output)
    out.mkdir(parents=True, exist_ok=True)
    evidence = ['scene.xml', 'events.json', 'trajectory.npz', 'bt_trace.json']
    with (out / '.run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((out / name).exists() for name in [*evidence, 'result.json']):
            raise FileExistsError(f'保留已有证据，拒绝覆盖 {out}')
        started = time.monotonic()
        scene = RestaurantBrunchScene(task_id)
        scene_spec = scene.build()
        spec, xml = scene_spec.spec, scene_spec.xml
        if seconds is not None:
            spec['max_sim_time'] = min(float(spec.get('max_sim_time', 800)), float(seconds))
        groups, code_hash = source_hashes()
        world = RestaurantWorld(scene_spec, scene=scene)
        env = RestaurantBackend(world, task)
        env.plan()
        for agent in env.agents:
            agent.bt.save_btml(str(out / (agent.robot_id + '.bt')))
        plan = {'planner': 'core.btp.MRBTP / MABTP', 'initial': sorted(env.state),
                'physical_goal': sorted(task['goal']), 'planning_goal': sorted(env.goal),
                'actions': {a.robot_id: [m.to_dict() for m in env.action_lists[a.id]] for a in env.agents},
                'expanded_conditions': env.planner.record_expanded_num,
                'planning_seconds': env.planner.expanded_time,
                'termination_reason': env.planner.planning_algorithm.termination_reason}
        (out / 'task_and_actions.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2))
        stable_ticks = 0
        while not world.failure_reason and stable_ticks < 50:
            env.step()
            stable_ticks = stable_ticks + 1 if env.success() else 0
        success = bool(env.success() and stable_ticks >= 50)
        per_robot_actions = {}
        for event in world.events:
            if event['event'] == 'start':
                per_robot_actions.setdefault(event['robot'], []).append(event['action'])
        if not success and not world.failure_reason:
            world.fail('Goal was not continuously stable for one second')
        metrics = world.metrics
        final_groups, final_hash = source_hashes()
        sources_unchanged = code_hash == final_hash
        if not sources_unchanged:
            world.fail('Physics dependency sources changed during the run')
            success = False
        scene_boundary = {
            'build': 'scenes.restaurant_brunch -> readonly runtime.assemble/build.create',
            'initialize': 'scenes.restaurant_brunch.initialize -> readonly build.initialize',
            'legacy_execution_called': False, 'legacy_task_intents_called': False,
            'legacy_per_step_controller_called': False,
            'navigation': 'planning.legacy.load_module(navigation.py), static CollisionGrid only',
        }
        result = {
            'task': task_id, 'title': task['title'],
            'status': 'PHYSICS_VALIDATED' if success else 'FAILED',
            'success': success, 'failure_reason': world.failure_reason,
            'backend': 'native_restaurant_control_world',
            'entrypoint': 'tasks.restaurant_runner:run',
            'sim_time': world.sim_time, 'max_sim_time': spec['max_sim_time'],
            'goal_stable_seconds': stable_ticks * .02,
            'wall_seconds': time.monotonic() - started,
            'robot_count': len(spec['robots']), 'initial': sorted(world.initial),
            'goal': sorted(task['goal']), 'final': sorted(world.observe()), 'metrics': metrics,
            'concurrency': {key: metrics[key] for key in ('max_concurrent_jobs', 'concurrent_frames', 'concurrent_samples')},
            'mobile_fetch': {'note': '二轮差速接触驱动，无运行时基座 qpos 写入'} if not world.is_panda else {'note': '固定三臂依次接力，无移动基座'},
            'per_robot_actions': per_robot_actions,
            'planner': plan['planner'], 'planning': plan,
            'bt_ticks': {a.robot_id: a.ticks for a in env.agents},
            'bt_execution': 'one MRBTP-generated tree per robot, independent tick, resource-exclusive durative actions',
            'task_scripts_called': False,
            'limitations': [*task.get('limitations', task.get('pending', [])),
                            'Shared observed state; not distributed communication or a continuous-control completeness proof',
                            'Durative BT composites retain the running branch until measured completion'],
            'runtime_qpos_readonly': not world.data.qpos.flags.writeable,
            'runtime_qvel_readonly': not world.data.qvel.flags.writeable,
            'mujoco_version': mujoco.__version__, 'source_sha256': code_hash,
            'source_groups_sha256': groups, 'sources_unchanged_during_run': sources_unchanged,
            'model_xml_sha256': hashlib.sha256(xml.encode()).hexdigest(),
            'scene_provenance': scene_spec.manifest.get('provenance'),
            'legacy_boundary': scene_boundary,
            'control_architecture': {
                'world': 'sim.base_world.ControlWorld', 'job_period_seconds': .02,
                'physics_timestep_seconds': .002, 'physics_substeps_per_tick': 10,
                'physics_steps': world.control_world.physics_steps,
                'compute_control_calls': {r: c.generation for r, c in world.controllers.items()},
                'controllers': {r: type(c).__module__ + '.' + type(c).__name__ for r, c in world.controllers.items()},
                'actuator_ownership': {r: c.owned_indices.tolist() for r, c in world.controllers.items()},
                'spot_mode': 'legged' if 'spot' in world.kind.values() else None,
            },
        }
        (out / 'scene.xml').write_text(xml)
        (out / 'events.json').write_text(json.dumps(world.events, ensure_ascii=False, indent=2))
        snaps = world.snapshots
        np.savez_compressed(out / 'trajectory.npz', time=np.array([s['time'] for s in snaps]),
                            qpos=np.array([s['qpos'] for s in snaps]), qvel=np.array([s['qvel'] for s in snaps]),
                            ctrl=np.array([s['ctrl'] for s in snaps]))
        (out / 'bt_trace.json').write_text(json.dumps(env.trace, ensure_ascii=False))
        evidence += ['task_and_actions.json', *[a.robot_id + '.bt' for a in env.agents]]
        result['evidence_sha256'] = {name: sha256(out / name) for name in evidence}
        (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps({k: result[k] for k in ('task', 'status', 'success', 'failure_reason', 'sim_time', 'concurrency')}, ensure_ascii=False, indent=2), flush=True)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--task', required=True, choices=TASK_IDS)
    parser.add_argument('--output', required=True)
    parser.add_argument('--seconds', type=float)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.task, args.output, seconds=args.seconds)['success'] else 1)
