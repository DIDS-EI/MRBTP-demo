"""无渲染接触抓取回归；路线调度在测试侧，不在 PhysicsWorld 内。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backends.mujoco.physics import PhysicsWorld


def make_spec(task='two'):
    xs = [-1., 0., 1.] if task == 'three' else [-.48, .48]
    sx = [-1., -.5, .5, 1.] if task == 'three' else [-.48, 0., .48]
    names = ['source', 'handoff0', 'handoff1', 'goal'] if task == 'three' else ['source', 'handoff', 'goal']
    routes = [{'robot': f'arm{i}', 'object': 'parcel', 'src': names[i], 'dst': names[i + 1]} for i in range(len(xs))]
    if task == 'single':
        routes = routes[:1]
    return {'id': 'panda_relay_' + task, 'title': '真实接触桌面接力',
            'robots': [{'id': f'arm{i}', 'base': [x, -.45, .72], 'yaw': math.pi / 2} for i, x in enumerate(xs)],
            'stations': {name: [x, 0., .72] for name, x in zip(names, sx)},
            'objects': [{'id': 'parcel', 'station': 'source', 'shape': 'box', 'half_size': [.023] * 3,
                         'mass': .07, 'rgba': [.9, .3, .1, 1]}], 'routes': routes,
            'obstacles': [{'name': 'divider', 'pos': [-.24, .02, .78], 'half_size': [.035, .16, .06]}] if task == 'divider' else [],
            'goal': ['At(parcel,' + routes[-1]['dst'] + ')'],
            'table': {'center': [0., -.12, .68], 'half_size': [1.5 if task == 'three' else 1., .55, .04]},
            'max_sim_time': 100.}


def run(task, seed, verbose=False):
    start = time.monotonic()
    world = PhysicsWorld(make_spec(task), seed)
    # NumPy 层禁写实际状态；MuJoCo C 积分器仍可正常积分。
    world.data.qpos.flags.writeable = False
    world.data.qvel.flags.writeable = False
    for _ in range(30):
        world.step()
    if verbose:
        print('初始观测', sorted(world.observe()), flush=True)
    next_event = len(world.events)
    checks = {'重复启动不重建': True, '互斥忙返回False': True, '每步0.02秒': True, '成功清理不改状态': True}
    for route in world.spec['routes']:
        robot, obj, src, dst = (route[k] for k in ('robot', 'object', 'src', 'dst'))
        if not world.start_transfer(robot, obj, src, dst):
            print('启动失败', route, world.failure_reason, sorted(world.observe()), flush=True)
            break
        job = world.jobs[robot]
        checks['重复启动不重建'] &= world.start_transfer(robot, obj, src, dst) and world.jobs[robot] is job
        for other in world.spec['routes']:
            if other['robot'] != robot:
                checks['互斥忙返回False'] &= not world.start_transfer(other['robot'], obj, other['src'], other['dst'])
        while world.job_status(robot) == 'running' and not world.failure_reason:
            t = world.sim_time
            world.step()
            checks['每步0.02秒'] &= abs(world.sim_time - t - .02) < 1e-10
            if verbose:
                for event in world.events[next_event:]:
                    if event['type'] in ('phase', 'failure', 'transfer_success'):
                        phase = world.jobs[robot]['phase']
                        print(json.dumps(event, ensure_ascii=False),
                              'tcp', world.tcp_position(robot).round(4), 'obj', world.object_position(obj).round(4),
                              'force', world.hand_contacts(robot, obj), flush=True)
                next_event = len(world.events)
        if world.failure_reason:
            break
        before = world.data.qpos.copy()
        world.clear_job(robot)
        checks['成功清理不改状态'] &= np.array_equal(before, world.data.qpos) and world.job_status(robot) == 'idle'
    if not world.failure_reason:
        for _ in range(50):
            world.step()
    success = (not world.failure_reason and set(world.spec['goal']).issubset(world.observe())
               and world.metrics['transfers_succeeded'] == len(world.spec['routes']) and all(checks.values()))
    summary = {'task': task, 'seed': seed, 'success': success, 'failure_reason': world.failure_reason,
               'sim_time': world.sim_time, 'wall_seconds': time.monotonic() - start,
               'observations': sorted(world.observe()), 'checks': checks,
               'metrics': {k: v for k, v in world.metrics.items() if k != 'substep_samples'},
               'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in Path(__file__).parent.glob('*.py') if p.name in ('physics.py', 'controller.py', 'scene_builder.py')}}
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return success


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--task', choices=['single', 'two', 'three', 'divider'], default='two')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args()
    sys.exit(0 if run(args.task, args.seed, args.verbose) else 1)
