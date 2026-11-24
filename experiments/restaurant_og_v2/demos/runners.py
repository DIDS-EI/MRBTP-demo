"""Native demo control via robots + ControlWorld, separate immutable outputs.
Frozen experiment harnesses are reused only for scene/calibration/acceptance.
They never own the physical step in these new runners.
"""
import json
import traceback
from pathlib import Path
import mujoco
import numpy as np
from planning.legacy import load_module
from scenes.base import ROOT, safe_output, sha256
from robots import SpotController, R1ProController
from sim.base_world import ControlWorld


def guarded_world(world):
    before = {k:getattr(world.data,k).copy() for k in ('qpos','qvel','ctrl','xfrc_applied','qfrc_applied')}
    commands = world.compute()
    for k,value in before.items():
        if not np.array_equal(getattr(world.data,k),value):
            raise AssertionError('Control compute wrote main '+k)
    world.apply(commands)


def spot_phase(trial, world, seconds, name, duration, command=None, component=None, minimum=.8):
    start = float(trial.data.time)
    trial.pending_event = f'begin:{name}'
    trial.events.append({'time':start,'event':trial.pending_event})
    if command: command()
    reached = False
    for _ in range(round(duration/trial.dt)):
        if seconds is not None and trial.data.time >= seconds:
            raise TimeoutError('Demo simulation limit; complete task not successful')
        guarded_world(world)
        world.integrate()
        trial.state_guard_steps += 1
        trial.record(name)
        if not np.isfinite(trial.data.qpos).all() or trial.records['tilt'][-1]>.65:
            raise RuntimeError(name+': unstable robot')
        if component and trial.data.time-start>=minimum and trial.c.at_target(component):
            reached=True
            break
    trial.phases.append({'name':name,'start':start,'end':float(trial.data.time),
                         'at_target':reached if component else None,'component':component})
    trial.events.append({'time':float(trial.data.time),'event':f'end:{name}','at_target':reached})
    if component and not reached: trial.result['errors'].append(name+': target timeout')
    return reached


def r1_tick(harness, world, seconds, phase):
    d,m,c = harness.data,harness.model,harness.controller
    if seconds is not None and d.time>=seconds:
        raise TimeoutError('Demo simulation limit; complete task not successful')
    guarded_world(world)
    mujoco.mj_forward(m,d)  # measure actual contacts at the recorded control state
    normals,support,other = harness.contacts()
    tcp=d.site('left_gripper_tcp')
    handle=d.site('parcel_handle').xpos.copy()
    values={'time':float(d.time),'phase':phase,'base_phase':c.base_phase,
        'parcel_xyz':d.body(harness.parcel).xpos.copy(),'handle_xyz':handle,
        'tcp_xyz':tcp.xpos.copy(),'tcp_rotation':tcp.xmat.copy(),
        'base_pose':np.r_[c.world_xy,c.yaw],'pad_bar_normal_N':normals,
        'table_support_z_N':support,'other_cargo_contact_N':other,
        'opening_m':c.status()['left_gripper']['actual_opening'],
        'handle_tcp_local_m':tcp.xmat.reshape(3,3).T@(handle-tcp.xpos)}
    for k in ('qpos','qvel','ctrl'):values[k]=getattr(d,k).copy()
    for k,v in values.items():harness.rows[k].append(v)
    harness.guarded_calls += 1
    world.integrate()
    if not np.isfinite(d.qpos).all() or np.any(d.warning.number):
        raise RuntimeError('Non-finite state or MuJoCo warning')
    if c.status()['left_gripper']['actual_opening']<=0:raise RuntimeError('Finger pads crossed')
    if phase in ('lift','hold','turn','forward','transport_hold'):
        if d.body(harness.parcel).xpos[2]<=harness.summary['scene']['source_table_top_z_m']:
            raise RuntimeError('Cargo dropped')


def run(name, output, seconds=None):
    out=safe_output(output);out.mkdir(parents=True,exist_ok=True)
    if (out/'result.json').exists():raise FileExistsError('Use a new output directory')
    before={str(p.relative_to(ROOT)):sha256(p) for p in ROOT.glob('home_r1_spot/*controller.py')}
    if name=='spot_manipulation':
        module=load_module('home_r1_spot/test_spot_mobile_controller.py')
        trial=module.Trial(out,'mobile',.012,.20,-.12)
        trial.c=SpotController(trial.model,trial.data,mode='full')
        world=ControlWorld(trial.model,trial.data,[trial.c])
        trial.phase=lambda *a,**kw:spot_phase(trial,world,seconds,*a,**kw)
        try:trial.execute()
        except Exception as e:trial.result['errors'].append(str(e))
        result=trial.summarize()
        phases,times=np.asarray(trial.records['phase']),np.asarray(trial.records['time'])
    elif name=='r1_manipulation':
        module=load_module('home_r1_spot/test_r1_handle.py')
        result=dict(success=False,mode='full',assistance=dict(weld=False,adhesion=False,cargo_gravcomp=False,runtime_state_write=False))
        result['scene']=module.build_scene(out)
        harness=module.Harness(mujoco.MjModel.from_xml_path(str(out/'scene.xml')),result)
        harness.controller=R1ProController(harness.model,harness.data)
        world=ControlWorld(harness.model,harness.data,[harness.controller])
        result['calibration']=harness.calibration
        harness.tick=lambda phase:r1_tick(harness,world,seconds,phase)
        try:
            module.run_grasp(harness);module.run_transport(harness);result['success']=True
        except Exception as e:
            result['error']=str(e);result['traceback']=traceback.format_exc()
        harness.save(out)
        result.update(simulated_seconds=float(harness.data.time),samples=len(harness.rows['time']))
        phases,times=np.asarray(harness.rows['phase']),np.asarray(harness.rows['time'])
    else:raise ValueError(name)
    result['execution_mode']='native robots + ControlWorld; calibration harness compatibility'
    result['physics_steps']=world.physics_steps
    result['historical_trajectory_reused']=False
    result['limitations']=['Frozen harness provides scene construction/calibration/assertions only; all runtime control is computed on shadows in robots and integrated by sim.ControlWorld.']
    files=[Path(__file__),ROOT/'sim/base_world.py',ROOT/'robots/base.py',ROOT/'robots/spot/controller.py',ROOT/'robots/r1pro/controller.py']
    files+=list((ROOT/'robots/components').glob('*.py'))
    result['source_sha256']={str(p.relative_to(ROOT)):sha256(p) for p in files}
    result['frozen_controller_hashes_unchanged']=all(sha256(ROOT/n)==v for n,v in before.items())
    (out/'bt_trace.json').write_text(json.dumps([dict(time=float(t),phase=str(p)) for t,p in zip(times,phases)],separators=(',',':')))
    (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result
