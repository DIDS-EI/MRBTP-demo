"""Concrete execution for the four OG-material tasks.

Mobile Fetch closed-loop (planar translation) plus true multi-robot concurrency:
several non-conflicting intents share one MuJoCo clock. A lightweight per-robot
scheduler issues intents respecting resources and physical preconditions; the
designed per-robot BT blueprints (behavior_lib) remain the integration target.
"""
from pathlib import Path
import sys, json, time, hashlib, fcntl
import numpy as np
import mujoco

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / 'baseline')); sys.dont_write_bytecode = True
from build import config, make_spec, create
from concurrent_world import ConcurrentWorld


def load_task(task_id):
    return next(t for t in config()['tasks'] if t['id'] == task_id)


def assemble(task):
    spec, xml, provenance = create(task)
    spec['robots_by_id'] = {r['id']: r for r in task['robots']}
    spec['threshold'] = task.get('threshold')
    spec['flight'] = task.get('flight', {})
    spec['task_initial'] = task['initial']
    spec['task_goal'] = task['goal']
    spec['initial'] = task['initial']
    spec['goal'] = task['goal']
    spec['max_sim_time'] = 800
    if task['kind'] in ('go2', 'spot'):
        spec['docks']['retreat'] = next(r for r in task['robots'] if r['id'] == task['carrier'])['retreat']
    return spec, xml, provenance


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


def run(task_id, output=None):
    task = load_task(task_id)
    out = Path(output or HERE / 'outputs' / task_id); out.mkdir(parents=True, exist_ok=True)
    with (out / '.run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        started = time.monotonic()
        spec, xml, provenance = assemble(task)
        # Pin only the physics/control dependency closure for this experiment.
        # Independent home/R1 demos and read-only video renderer must not
        # invalidate a previously signed restaurant dynamics result.
        physics_sources = [HERE/name for name in ('build.py','runtime.py',
            'concurrent_world.py','navigation.py','og_assets.py',
            'behavior_lib/actions.py','scenes/tasks.json')]
        physics_sources += list((HERE/'baseline').rglob('*.py'))
        physics_sources += list((HERE/'baseline'/'scenes').rglob('*.json'))
        code_hash = {str(p.relative_to(HERE)):hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(set(physics_sources)) if p.is_file()}
        world = ConcurrentWorld(spec, xml)
        script = scripts(task)
        per_robot_actions = {}
        # Drone load/unload rotor guard: land and stop before any arm approach.
        def guarded(action):
            if task['kind'] == 'drone' and action['type'] in ('Load', 'Unload') and not world.drone_landed(task['carrier']):
                world.fail('Load/Unload requires landed, supported X2 with zero rotor thrust')
                return False
            return world.request(action)
        for phase_no, phase in enumerate(script):
            completed = set(); issued = set()
            while not world.failure_reason and completed != {a['name'] for a in phase}:
                for action in phase:
                    if action['name'] in completed:
                        continue
                    if guarded(action):
                        if action['name'] not in issued:
                            issued.add(action['name'])
                            per_robot_actions.setdefault(action['robot'], []).append(action['name'])
                world.step()
                for action in phase:
                    j = world.jobs.get(action['robot'])
                    if j and j['key'] == action['name'] and j['status'] == 'success':
                        completed.add(action['name'])
        # Drain any trailing settle and confirm goal.
        stable = 0.
        while not world.failure_reason and not world.success(set(task['goal'])):
            world.step()
        for _ in range(50):
            if world.failure_reason:
                break
            world.step()
            stable = stable + .02 if world.success(set(task['goal'])) else 0.
            if stable >= 1.:
                break
        metrics = world.metrics
        result = {'task': task_id, 'title': task['title'], 'status': 'PHYSICS_VALIDATED' if world.success(set(task['goal'])) and stable >= 1 else 'FAILED',
                  'success': world.success(set(task['goal'])) and stable >= 1, 'failure_reason': world.failure_reason,
                  'sim_time': world.sim_time, 'wall_seconds': time.monotonic() - started,
                  'robot_count': len(spec['robots']), 'initial': sorted(world.initial), 'goal': sorted(task['goal']),
                  'final': sorted(world.observe()), 'metrics': metrics,
                  'concurrency': {'max_concurrent_jobs': metrics['max_concurrent_jobs'],
                                  'concurrent_frames': metrics['concurrent_frames'],
                                  'concurrent_samples': metrics['concurrent_samples'],
                                  'note': 'concurrent_frames counts control samples with 2+ running intents'},
                  'mobile_fetch': {'note': 'two-wheel differential drive (see scene.xml wheel bodies + motor actuators); turn-drive-align pose controller'} if not world.is_panda else {'note': 'fixed three-arm relay; no mobile base'},
                  'per_robot_actions': {r: [a for a in acts if a] for r, acts in per_robot_actions.items()},
                  'limitations': task.get('pending', []),
                  'runtime_qpos_readonly': not world.data.qpos.flags.writeable,
                  'mujoco_version': mujoco.__version__, 'source_sha256': code_hash}
        (out / 'scene.xml').write_text(xml)
        (out / 'events.json').write_text(json.dumps(world.events, ensure_ascii=False, indent=2))
        snaps = world.snapshots
        np.savez_compressed(out / 'trajectory.npz', time=np.array([s['time'] for s in snaps]),
                            qpos=np.array([s['qpos'] for s in snaps]), qvel=np.array([s['qvel'] for s in snaps]),
                            ctrl=np.array([s['ctrl'] for s in snaps]))
        (out / 'bt_trace.json').write_text(json.dumps([{k: v for k, v in s.items() if k not in ('qpos', 'qvel', 'ctrl')} for s in snaps], ensure_ascii=False))
        evidence = ['scene.xml', 'events.json', 'trajectory.npz', 'bt_trace.json']
        result['evidence_sha256'] = {name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in evidence}
        (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps({k: result[k] for k in ('task', 'status', 'success', 'failure_reason', 'sim_time', 'concurrency')}, ensure_ascii=False, indent=2), flush=True)
        return result


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser(); p.add_argument('--task', required=True); p.add_argument('--all', action='store_true'); a = p.parse_args()
    ids = [t['id'] for t in config()['tasks'] if t['id'] != 'og_dual_franka']
    selected = ids if a.all else [a.task]
    ok = True
    for t in selected:
        ok = run(t)['success'] and ok
    raise SystemExit(0 if ok else 1)
