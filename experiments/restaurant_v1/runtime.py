"""Execute the copied heterogeneous backend inside restaurant geometry.

Only this file enables dynamics for restaurant_v1. It never edits the source
workspace and never copies symbolic effects into MuJoCo state.
"""
from pathlib import Path
import sys, json, time, hashlib, fcntl
import xml.etree.ElementTree as ET
import numpy as np
import mujoco

HERE=Path(__file__).resolve().parent
BASE=HERE/'baseline'
sys.path.insert(0,str(BASE));sys.dont_write_bytecode=True
from build import task_spec, restaurant_xml, config
import backends.mujoco_hetero.world as world_module
world_module.build=restaurant_xml
from backends.mujoco_hetero.backend import HeteroBackend
from backends.mujoco_hetero.fetch import SOURCE_XML as FETCH_XML
from backends.mujoco_hetero.legged import MODEL_PATHS
from backends.mujoco_hetero.drone import SOURCE_XML as DRONE_XML

TASKS=tuple(t['id'] for t in config()['tasks'])


def _geom_world_bounds(model,data,gid):
    c=model.geom_aabb[gid,:3];h=model.geom_aabb[gid,3:]
    corners=c+np.array([[x,y,z] for x in (-1,1) for y in (-1,1) for z in (-1,1)])*h
    world=corners@data.geom_xmat[gid].reshape(3,3).T+data.geom_xpos[gid]
    return world.min(axis=0),world.max(axis=0)


def safety_report(env):
    w=env.world;m=w.model;d=w.data;spec=env.spec
    static=[]
    for gid in range(m.ngeom):
        name=m.geom(gid).name or ''
        if not name.startswith('restaurant_'):continue
        lo,hi=_geom_world_bounds(m,d,gid)
        static.append({'name':name,'lo':lo.tolist(),'hi':hi.tolist()})
    p0=np.array(spec['docks']['pickup'][:2]);p1=np.array(spec['docks']['delivery'][:2])
    samples=np.linspace(p0,p1,max(2,int(np.linalg.norm(p1-p0)/.02)+1))
    kind=spec['kind'];radius={'go2':.36,'spot':.42,'drone':.32}[kind]
    min_clear=float('inf');nearest=None
    for obstacle in static:
        lo=np.array(obstacle['lo'][:2]);hi=np.array(obstacle['hi'][:2])
        delta=np.maximum(np.maximum(lo-samples,0),samples-hi)
        clearance=float(np.min(np.linalg.norm(delta,axis=1)))-radius
        if clearance<min_clear:min_clear,nearest=clearance,obstacle['name']
    # Initial restaurant-only contact audit is stronger than an AABB overlap.
    actual=[]
    for a,b,force,depth,point in w.contacts:
        names=(m.geom(a).name or '',m.geom(b).name or '')
        if any(n.startswith('restaurant_') for n in names) and force>.05:
            actual.append({'geoms':names,'force_N':force,'penetration_m':depth,'point':point.tolist()})
    return {'path_xy':[p0.tolist(),p1.tolist()],'carrier_radius_m':radius,
            'nearest_restaurant_geometry':nearest,'minimum_centerline_clearance_after_radius_m':min_clear,
            'initial_restaurant_contacts':actual,'route_clear':min_clear>.05,
            'work_zone_free':not actual,'rotors_stopped_initial':(
                bool(np.max(d.ctrl[w.cctrl.motor_ids])<1e-9 and w.carrier_stable()) if kind=='drone' else None),
            'method':'2cm centerline sampling against fixed restaurant geom world AABBs; dynamic collision audit remains authoritative'}


def bind_action_guards(world):
    original=world.start
    def guarded(action):
        if action['type'] in ('Load','Unload') and world.kind[world.carrier]=='drone':
            state=world.cctrl.state(world.data)
            stopped=bool(np.max(np.abs(world.data.ctrl[world.cctrl.motor_ids]))<1e-9)
            passed=bool(stopped and state['supported'] and state['mode']=='supported')
            world.events.append({'time':world.sim_time,'event':'restaurant_safety_gate',
                                 'action':action['type'],'rotors_stopped':stopped,
                                 'carrier_supported':state['supported'],'passed':passed})
            if not passed:
                world.fail('Load/Unload requires landed, supported X2 with zero rotor thrust')
                return False
        return original(action)
    world.start=guarded


def postflight_route(env):
    positions=np.array([s['carrier_position'] for s in env.world.snapshots])
    zone_id='air_service' if env.spec['kind']=='drone' else 'service_corridor'
    zone=next(z for z in config()['zones'] if z['id']==zone_id)['rect']
    radius={'go2':.36,'spot':.42,'drone':.32}[env.spec['kind']]
    inside=((positions[:,0]>=zone[0]+radius)&(positions[:,0]<=zone[2]-radius)&
            (positions[:,1]>=zone[1]+radius)&(positions[:,1]<=zone[3]-radius))
    return {'zone':zone_id,'zone_rect_xy':zone,'carrier_radius_m':radius,
            'samples':len(positions),'all_footprint_samples_inside':bool(np.all(inside)),
            'outside_samples':int(np.sum(~inside)),'actual_xy_min':positions[:,:2].min(axis=0).tolist(),
            'actual_xy_max':positions[:,:2].max(axis=0).tolist(),
            'actual_z_range':[float(positions[:,2].min()),float(positions[:,2].max())],
            'forbidden_contact_count':len(env.world.metrics['forbidden_contacts']),
            'method':'actual 20ms carrier body positions + full footprint radius inside declared corridor; dynamic contact audit remains authoritative'}


def hashes():
    files=[p for p in HERE.rglob('*') if p.is_file() and p.suffix in ('.py','.json')
           and 'outputs' not in p.parts and '__pycache__' not in p.parts
           and p.name not in ('render.py','test_suite.py','report.py')]
    return {str(p.relative_to(HERE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def external_hashes(spec,xml):
    paths={Path(e.get('file')) for e in ET.fromstring(xml).iter() if e.get('file')}
    paths.add(Path(FETCH_XML))
    paths.add(Path(DRONE_XML) if spec['kind']=='drone' else Path(MODEL_PATHS[spec['kind']]))
    missing=[str(p) for p in paths if not p.is_file()]
    if missing:raise FileNotFoundError(missing)
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def run(task_id):
    if task_id not in TASKS:raise ValueError(task_id)
    out=HERE/'outputs'/task_id;out.mkdir(parents=True,exist_ok=True)
    with (out/'.run.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError('another restaurant rollout owns '+str(out)) from exc
        started=time.monotonic();code_hash=hashes();spec=task_spec(task_id)
        env=HeteroBackend(spec);w=env.world;bind_action_guards(w);safe=safety_report(env)
        if (not safe['route_clear'] or not safe['work_zone_free']
                or (spec['kind']=='drone' and not safe['rotors_stopped_initial'])):
            w.fail('Restaurant preflight rejected route, work zone, or initial rotor state')
        stable=0.
        if not w.failure_reason:
            env.plan()
            for a in env.agents:a.bt.save_btml(str(out/(a.robot_id+'.bt')))
            env.create_action_model()
            (out/'task_and_actions.json').write_text(json.dumps({
                'scenario':spec,'observed_initial':sorted(env.get_initial_state()),'declared_initial':spec['initial'],
                'goal':sorted(env.goal),'robot_count':len(env.agents),
                'action_models':{a.robot_id:[x.to_dict() for x in env.action_lists[a.id]] for a in env.agents},
                'planner':'copied core.btp.MRBTP/MABTP','restaurant_safety_preflight':safe},ensure_ascii=False,indent=2))
            while not w.failure_reason:
                env.step();stable=stable+.02 if env.success() else 0.
                if stable>=1.:break
        metrics=w.metrics
        result={'task':task_id,'title':spec['title'],'status':'PHYSICS_VALIDATED' if env.success() and stable>=1 else 'FAILED',
            'success':env.success() and stable>=1,'failure_reason':w.failure_reason,'sim_time':w.sim_time,
            'wall_seconds':time.monotonic()-started,'robot_count':len(env.agents),
            'initial':sorted(w.initial),'goal':sorted(env.goal),'final':sorted(w.observe()),
            'safety_preflight':safe,'postflight_route':postflight_route(env),'metrics':metrics,'limitations':spec['limitations']+[
                '餐厅版当前保留中央短程工作单元；编号餐桌是服务目的地语义，未验证完整绕桌导航',
                '固定餐具/家具为背景碰撞，动态操作仍用40g封装餐盒代理'],
            'bt_ticks':{a.robot_id:a.ticks for a in env.agents},'runtime_qpos_readonly':not w.data.qpos.flags.writeable,
            'mujoco_version':mujoco.__version__,'source_sha256':code_hash,
            'external_asset_sha256':external_hashes(spec,w.xml)}
        (out/'scene.xml').write_text(w.xml)
        (out/'events.json').write_text(json.dumps(w.events,ensure_ascii=False,indent=2))
        snaps=w.snapshots
        np.savez_compressed(out/'trajectory.npz',time=np.array([s['time'] for s in snaps]),qpos=np.array([s['qpos'] for s in snaps]),qvel=np.array([s['qvel'] for s in snaps]),ctrl=np.array([s['ctrl'] for s in snaps]))
        (out/'bt_trace.json').write_text(json.dumps([{k:v for k,v in s.items() if k not in ('qpos','qvel','ctrl')} for s in snaps],ensure_ascii=False))
        evidence=['scene.xml','events.json','trajectory.npz','bt_trace.json','task_and_actions.json']+[a.robot_id+'.bt' for a in env.agents]
        result['evidence_sha256']={name:hashlib.sha256((out/name).read_bytes()).hexdigest() for name in evidence}
        (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print(json.dumps({k:result[k] for k in ('task','status','success','failure_reason','sim_time','bt_ticks')},ensure_ascii=False,indent=2),flush=True)
        return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--task',choices=TASKS);p.add_argument('--all',action='store_true');a=p.parse_args()
    selected=TASKS if a.all else (a.task,)
    if selected==(None,):p.error('choose --task or --all')
    ok=True
    for task in selected:ok=run(task)['success'] and ok
    raise SystemExit(0 if ok else 1)
