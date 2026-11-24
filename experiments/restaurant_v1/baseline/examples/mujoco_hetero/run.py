"""Execute actual MRBTP trees in original-model heterogeneous MuJoCo tasks."""
from pathlib import Path
import sys
import json
import hashlib
import fcntl
import time
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
from backends.mujoco_hetero.backend import HeteroBackend


def run(task,output=None):
    out=Path(output or ROOT/'outputs/mujoco_hetero'/task);out.mkdir(parents=True,exist_ok=True)
    with (out/'.run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        start=time.monotonic()
        hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for base in (ROOT/'backends/mujoco_hetero',ROOT/'core/envs/mujoco_hetero') for p in base.rglob('*.py') if not p.name.startswith('test_')}
        env=HeteroBackend(task);w=env.world
        stable=0.;event_idx=0
        if not w.failure_reason:
            env.plan()
            for a in env.agents:a.bt.save_btml(str(out/(a.robot_id+'.bt')))
            plan={'scenario':env.spec,'observed_initial':sorted(env.get_initial_state()),'goal':sorted(env.goal),'robot_count':len(env.agents),'actions':{a.robot_id:[m.to_dict() for m in env.action_lists[a.id]] for a in env.agents},'planner':'core.btp.MRBTP/MABTP','duration_adapter':'local memory sequence for each primitive'}
            (out/'task_and_actions.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
            while not w.failure_reason:
                env.step()
                for event in w.events[event_idx:]:print(json.dumps(event,ensure_ascii=False),flush=True)
                event_idx=len(w.events)
                stable=stable+.02 if env.success() else 0.
                if stable>1.:break
        result={'task':env.spec['id'],'title':env.spec['title'],'success':env.success() and stable>1.,'failure_reason':w.failure_reason,'sim_time':w.sim_time,'wall_seconds':time.monotonic()-start,'robot_count':len(env.agents),'initial':sorted(w.initial),'goal':sorted(env.goal),'final':sorted(w.observe()),'metrics':w.metrics,'limitations':env.spec['limitations'],'bt_ticks':{a.robot_id:a.ticks for a in env.agents},'source_sha256':hashes,'mujoco_version':__import__('mujoco').__version__,'runtime_qpos_readonly':not w.data.qpos.flags.writeable}
        (out/'scene.xml').write_text(w.xml)
        (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
        (out/'events.json').write_text(json.dumps(w.events,ensure_ascii=False,indent=2))
        snaps=w.snapshots
        np.savez_compressed(out/'trajectory.npz',time=np.array([s['time'] for s in snaps]),qpos=np.array([s['qpos'] for s in snaps]),qvel=np.array([s['qvel'] for s in snaps]),ctrl=np.array([s['ctrl'] for s in snaps]))
        (out/'bt_trace.json').write_text(json.dumps([{k:v for k,v in s.items() if k not in ('qpos','qvel','ctrl')} for s in snaps],ensure_ascii=False))
        print(json.dumps({k:result[k] for k in ('task','success','failure_reason','sim_time','bt_ticks')},ensure_ascii=False,indent=2),flush=True)
        return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--task',choices=['fetch_go2','spot_terrain','drone_airlift'],required=True);p.add_argument('--output')
    a=p.parse_args();r=run(a.task,a.output)
    raise SystemExit(0 if r['success'] else 1)
