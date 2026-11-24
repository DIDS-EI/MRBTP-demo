"""Physical Spot-to-R1 doorstep transfer: no runtime package qpos writes or welds.

One MuJoCo clock, two actually ticked Sequences.  A powered tray pusher slides
one free package to a doorstep lift; Spot backs away; only after platform
support + lift does R1 grasp, carry through an actual door, and release on the
living-room service tabletop.  All unverified runs are labeled PARTIAL / FAIL.
"""
from __future__ import annotations
from pathlib import Path
import argparse
import json
import math
import numpy as np
import mujoco
import house_demo as h
import doorstep_delivery_scene as s
from run_expanded import GardenCollisionGrid

OUT=s.OUT
BOUNDS=(-9.,-18.,9.,22.)
RETREAT=np.array([-2.50,-8.85])
PRE_DOOR=np.array([-2.10,-5.10])
PICK_DOCK=s.R1_PICK-np.array([.10,0.])
PICK_FINAL=s.R1_PICK
TABLE_STAND=s.START_R1.copy()  # open stand at the living service table's left edge


def gid(model,name):return model.geom(name).id

def contact(data,a,b):
    return any({int(c.geom1),int(c.geom2)}=={a,b} for c in data.contact)

def box_contacts(ctx):
    m,d=ctx['model'],ctx['data']
    box=gid(m,'spot_delivery_geom')
    tray={gid(m,n) for n in ('spot_front_cargo_shelf',
                             'spot_front_guide_left','spot_front_guide_right')}
    pads=[gid(m,f'left_gripper_finger_link{i}_pad') for i in (1,2)]
    return {'tray':any(box in (int(c.geom1),int(c.geom2)) and
                       bool(tray & {int(c.geom1),int(c.geom2)}) for c in d.contact),
            'door':contact(d,box,gid(m,'doorstep_platform')),
            'living':contact(d,box,gid(m,'living_delivery_table')),
            'pads':[contact(d,box,pad) for pad in pads]}


def event(ctx,name):ctx['events'].append({'t':round(float(ctx['data'].time),3),'event':name})


class LoadedUnload:
    """Actuated real transfer, retract, retreat and lift; never edit payload pose."""
    name='spot_push_package_to_real_doorstep'
    def __init__(self,retreat,route):
        self.phase='settle';self.started=None;self.retreat=np.asarray(retreat)
        self.nav=h.Navigate('spot_retreat_after_unload','spot',route,'spot_legs')
        self.support_samples=0
    def tick(self,ctx):
        m,d,c=ctx['model'],ctx['data'],ctx['spot']
        pusher=m.actuator('servo_spot_payload_slide').id
        lift=m.actuator('servo_doorstep_lift').id
        if self.started is None:
            self.started=float(d.time);event(ctx,'spot_pusher_started')
        dt=d.time-self.started
        d.ctrl[pusher]=min(.80,(dt-2.)*.04) if 2.<=dt<28. else 0.
        d.ctrl[lift]=0.
        if dt>=32. and self.phase=='settle':
            self.phase='retreat'
            event(ctx,'spot_left_package_on_doorstep_and_retreating')
        if self.phase=='retreat':
            if self.nav.tick(ctx)=='SUCCESS':
                self.phase='lift';event(ctx,'doorstep_lift_started')
        if self.phase=='lift':
            d.ctrl[lift]=.090
            info=box_contacts(ctx)
            z=float(d.body('spot_delivery_box').xpos[2])
            actuator_pos=float(d.qpos[m.jnt_qposadr[m.joint('doorstep_lift_joint').id]])
            self.support_samples=self.support_samples+1 if info['door'] and not info['tray'] and z>.745 and actuator_pos>.075 else 0
            if self.support_samples>=50:
                event(ctx,'spot_package_unloaded_and_lifted')
                return 'SUCCESS'
        return 'RUNNING'


class TurnR1:
    name='r1_actuator_yaw_demo'
    def __init__(self,target=.35):self.target=target;self.started=False
    def tick(self,ctx):
        m,d=ctx['model'],ctx['data']
        d.ctrl[m.actuator('servo_base_rz').id]=self.target
        q=float(d.qpos[m.jnt_qposadr[m.joint('base_rz').id]])
        v=float(d.qvel[m.jnt_dofadr[m.joint('base_rz').id]])
        if abs(q-self.target)<.02 and abs(v)<.05:
            if not self.started:event(ctx,'r1_physically_rotated_using_yaw_servo');self.started=True
            return 'SUCCESS'
        return 'RUNNING'


class TurnSpot:
    name='spot_freebase_yaw_demo_after_unload'
    def __init__(self,target=.4):self.target=target;self.commanded=False
    def tick(self,ctx):
        c,d=ctx['spot'],ctx['data']
        rot=d.body('spot_body').xmat.reshape(3,3)
        yaw=math.atan2(rot[1,0],rot[0,0])
        err=abs(math.atan2(math.sin(yaw-self.target),math.cos(yaw-self.target)))
        if (not self.commanded or c.phase=='stand' and not c.active and err>=.13):
            actual=d.body('spot_body').xpos[:2].copy()
            c.cycle_center=actual.copy();c.ref[:2]=actual
            c.command(actual,self.target)
            self.commanded=True
        if not c.active and c.phase=='stand' and err<.13:
            event(ctx,'spot_physically_rotated_using_legged_controller')
            return 'SUCCESS'
        return 'RUNNING'


class WaitForTransfer:
    name='r1_wait_for_physically_unloaded_package'
    def tick(self,ctx):
        if ctx.get('spot_unloaded') and box_contacts(ctx)['door']:
            if not getattr(self,'reported',False):event(ctx,'r1_transfer_permission_granted');self.reported=True
            return 'SUCCESS'
        return 'RUNNING'


class AdaptivePickupNavigate:
    """Dock relative to the *measured* unloaded free box, not ideal Spot XY."""
    name='r1_entry_to_doorstep'
    def __init__(self):self.nav=None
    def tick(self,ctx):
        if self.nav is None:
            m,d=ctx['model'],ctx['data']
            package=d.body('spot_delivery_box').xpos[:2].copy()
            stand=package-np.array([.255,.37])
            dock=stand-np.array([.10,0.])
            grid=GardenCollisionGrid.from_mujoco(m,d,BOUNDS,radius=.36)
            route=grid.plan(PRE_DOOR,dock)
            ctx['adaptive_pick_path']=grid.audit(route)
            h.R1_GOAL=dock;h.R1_FINAL=stand;h.WORK_ORIGIN=stand
            ctx['pickup_stand']=stand.tolist()
            ctx['events'].append({'t':round(float(d.time),3),
                                  'event':'r1_visual_dock_to_measured_package',
                                  'box_xy':package.tolist(),'stand_xy':stand.tolist()})
            self.nav=h.Navigate(self.name,'r1',route,'r1_base')
        return self.nav.tick(ctx)


class AdaptiveCarryNavigate:
    name='r1_carry_package_into_living_room'
    def __init__(self):self.nav=None
    def tick(self,ctx):
        if self.nav is None:
            m,d=ctx['model'],ctx['data']
            pos=d.body('base_link').xpos[:2].copy()
            grid=GardenCollisionGrid.from_mujoco(m,d,BOUNDS,radius=.36)
            route=np.vstack((grid.plan(pos,PRE_DOOR)[:-1],grid.plan(PRE_DOOR,TABLE_STAND)))
            ctx['adaptive_carry_path']=grid.audit(route)
            self.nav=h.Navigate(self.name,'r1',route,'r1_base')
        return self.nav.tick(ctx)


class Grasp:
    name='r1_grasp_same_spot_package'
    def __init__(self):
        self.arm=h.DualArmContact()
        self.arm.name=self.name
        self.adhesion_enabled=False
    def tick(self,ctx):
        state=self.arm.tick(ctx)
        m,d=ctx['model'],ctx['data']
        info=box_contacts(ctx)
        z=float(d.body('spot_delivery_box').xpos[2])
        if self.arm.start is not None:
            elapsed=d.time-self.arm.start
            if 8<elapsed<15 and all(info['pads']) and z>.80:
                ctx['lift_samples']+=1
            if elapsed>=8 and all(info['pads']) and not self.adhesion_enabled:
                self.adhesion_enabled=True;event(ctx,'r1_contact_adhesive_fingertips_activated')
            if self.adhesion_enabled:
                for finger in (1,2):
                    d.ctrl[m.actuator(f'adhere_r1_left_finger{finger}').id]=1.
        if state=='SUCCESS':
            if ctx['lift_samples']<5 or not all(info['pads']) or z<.79:
                return 'RUNNING'
            event(ctx,'r1_package_grasp_and_lift_confirmed')
        return state


class Place:
    name='r1_place_same_package_on_living_table'
    def __init__(self,grasp):self.grasp=grasp;self.start=None
    def tick(self,ctx):
        m,d=ctx['model'],ctx['data']
        if self.start is None:self.start=d.time;event(ctx,'r1_living_table_place_started')
        t=d.time-self.start
        # Turn off the disclosed active-adhesion pad force and open both
        # actual fingers; no weld and no runtime box-pose writes.
        q0=self.grasp.arm.waypoints['left']['carry']
        q1=self.grasp.arm.waypoints['left']['retreat']
        beta=np.clip((t-2.)/3.,0,1);beta=beta*beta*(3-2*beta)
        q=(1-beta)*q0+beta*q1
        for j,val in enumerate(q,1):
            d.ctrl[m.actuator(f'servo_left_arm_joint{j}').id]=val
        for finger in (1,2):d.ctrl[m.actuator(f'adhere_r1_left_finger{finger}').id]=0.
        for idx,target in ((1,.033),(2,-.033)):
            d.ctrl[m.actuator(f'servo_left_gripper_finger_joint{idx}').id]=target
        if t>=6. and box_contacts(ctx)['living'] and not any(box_contacts(ctx)['pads']):
            event(ctx,'r1_package_released_on_living_table')
            return 'SUCCESS'
        return 'RUNNING'


class StableFinal:
    name='verify_same_box_living_table_supported'
    def __init__(self):self.count=0
    def tick(self,ctx):
        m,d=ctx['model'],ctx['data']
        box=d.body('spot_delivery_box').xpos
        okay=(box_contacts(ctx)['living'] and not any(box_contacts(ctx)['pads']) and
              np.linalg.norm(box[:2]-s.TARGET_TABLE)<.14 and box[2]>.72)
        self.count=self.count+1 if okay else 0
        if self.count>=50:
            event(ctx,'same_package_sustained_on_living_table')
            return 'SUCCESS'
        return 'RUNNING'


def run(seconds=850,quick=False):
    model,manifest=s.build()
    d=mujoco.MjData(model)
    for name,q in zip([f'spot_{side}_{part}' for side in ('fl','fr','hl','hr') for part in ('hx','hy','kn')],
                      h._legged_module().HOME_LEGS['spot']):
        d.qpos[model.jnt_qposadr[model.joint(name).id]]=q
    leg=h._legged_module()
    for i,v in ((1,.033),(2,-.033)):
        d.ctrl[model.actuator(f'servo_left_gripper_finger_joint{i}').id]=v
    mujoco.mj_forward(model,d)
    initial={n:d.body(n).xpos.tolist() for n in ('base_link','spot_body','spot_delivery_box')}
    spot=leg.LeggedController(model,d,'spot_','spot')
    # Faster but still fully physical sequential foot planting; no qpos driving.
    spot.step_length=.10;spot.shift_time=.70;spot.swing_time=.60;spot.land_time=.20
    h.SPOT_WAYPOINT_TOLERANCE=.16
    h.SPOT_REBASE_STAND_FROM_MEASUREMENT=True
    static_spot=GardenCollisionGrid.from_mujoco(model,d,BOUNDS,radius=.44)
    static_r1=GardenCollisionGrid.from_mujoco(model,d,BOUNDS,radius=.36)
    spot_route=static_spot.plan(s.START_SPOT,s.SPOT_DOCK)
    retreat_route=static_spot.plan(s.SPOT_DOCK,RETREAT)
    r1_pre=static_r1.plan(s.START_R1,PRE_DOOR)
    r1_pick=static_r1.plan(PRE_DOOR,PICK_DOCK)
    r1_carry=np.vstack((static_r1.plan(PICK_FINAL,PRE_DOOR)[:-1],
                        static_r1.plan(PRE_DOOR,TABLE_STAND)))
    paths={'spot_delivery':static_spot.audit(spot_route),
           'spot_retreat':static_spot.audit(retreat_route),
           'r1_pre':static_r1.audit(r1_pre),
           'r1_pick':static_r1.audit(r1_pick),
           'r1_carry':static_r1.audit(r1_carry)}
    assert all(v['segments_free'] for v in paths.values())
    # H's tested left arm primitive has 10cm approach and a persistent CLOSED
    # carry pose. Its pick/goal world coordinates are THIS task's doorstep box.
    h.R1_START=s.START_R1;h.R1_GOAL=PICK_DOCK;h.R1_FINAL=PICK_FINAL
    h.WORK_ORIGIN=PICK_FINAL;h.ACTIVE_SIDES=('left',)
    h.IK_TOLERANCE=.025  # 20.3mm residual for the lowered transfer platform
    h.GRIP_CLOSED_OPENING=.021  # gentle centering while still on door lift
    h.GRIP_HOLD_OPENING=.009  # firmer true contact after the lift begins
    h.TRACK_GRASP_OBJECT='spot_delivery_box'
    h.PHASES=[(0,'settle'),(.6,'base_move'),(2,'approach'),(5,'descend'),
              (8,'close'),(10.5,'close'),(13.5,'lift'),(16,'carry'),(1e6,'carry')]
    h.TARGETS=dict(h.TARGETS)
    h.TARGETS.update({'approach':(.25,.85),'descend':(.255,.75),
                      'close':(.255,.75),'lift':(.255,.88),
                      'carry':(.255,.88),'lower':(.255,.76),
                      'release':(.255,.76),'retreat':(.255,.85)})
    unload=LoadedUnload(RETREAT,retreat_route);grasp=Grasp();place=Place(grasp);final=StableFinal()
    spot_bt=h.Sequence('spot',[h.Navigate('spot_garden_gate_to_house_door','spot',spot_route,'spot_legs'),
                               unload,TurnSpot()])
    r1_bt=h.Sequence('r1',[h.Navigate('r1_remote_room_to_entry','r1',r1_pre,'r1_base'),
        TurnR1(),WaitForTransfer(),AdaptivePickupNavigate(),grasp,
        AdaptiveCarryNavigate(),place,final])
    ctx={'model':model,'data':d,'spot':spot,'resources':{},'events':[],
         'lift_samples':0,'spot_unloaded':False}
    record=[];states=[];status={'r1':'RUNNING','spot':'RUNNING'}
    support_on_door=0;support_on_living=0;tray_at_start=0;max_pen=0.
    box=gid(model,'spot_delivery_geom')
    contacts_summary=[]
    obstacle_ids={i for i in range(model.ngeom) if (model.geom(i).name or '').startswith('garden_collision_')}
    robot_roots={model.body_rootid[model.body(n).id] for n in ('base_link','spot_body')}
    for step in range(int(seconds/model.opt.timestep)):
        if step%10==0:
            status['spot']=spot_bt.tick(ctx)
            ctx['spot_unloaded']=spot_bt.index>=2
            status['r1']=r1_bt.tick(ctx)
        spot.update(d,model.opt.timestep)
        prev=d.time;mujoco.mj_step(model,d)
        if d.time<prev+model.opt.timestep*.5 or not np.isfinite(d.qpos).all():
            raise RuntimeError(f'physical integration invalid at t={prev}')
        if step%25==0:
            info=box_contacts(ctx)
            support_on_door+=int(info['door']);support_on_living+=int(info['living'])
            tray_at_start+=int(info['tray'] and d.time<20.)
            for c in d.contact:
                a,b=int(c.geom1),int(c.geom2)
                if a in obstacle_ids or b in obstacle_ids:
                    other=b if a in obstacle_ids else a
                    if model.body_rootid[model.geom_bodyid[other]] in robot_roots:
                        max_pen=max(max_pen,-float(c.dist))
            sample={'t':round(float(d.time),4),'r1':d.body('base_link').xpos.tolist(),
                    'spot':d.body('spot_body').xpos.tolist(),
                    'box':d.body('spot_delivery_box').xpos.tolist(),
                    'contacts':info,'bt_status':status.copy(),
                    'bt_index':{'r1':r1_bt.index,'spot':spot_bt.index},
                    'bt_node':{'r1':r1_bt.children[min(r1_bt.index,len(r1_bt.children)-1)].name,
                               'spot':spot_bt.children[min(spot_bt.index,len(spot_bt.children)-1)].name},
                    'spot_steps':spot.steps}
            record.append(sample);states.append((d.qpos.copy(),d.qvel.copy(),d.ctrl.copy()))
        if step%50000==0:print('sim',round(d.time,1),'r1',r1_bt.index,'spot',spot_bt.index,'box',np.round(d.body('spot_delivery_box').xpos,2),flush=True)
        if all(v=='SUCCESS' for v in status.values()) and final.count>=50:break
    if record and d.time-record[-1]['t']>.001:
        end=record[-1].copy();end.update({'t':round(float(d.time),4),'r1':d.body('base_link').xpos.tolist(),
            'spot':d.body('spot_body').xpos.tolist(),'box':d.body('spot_delivery_box').xpos.tolist(),
            'contacts':box_contacts(ctx),'bt_status':status.copy(),
            'bt_index':{'r1':r1_bt.index,'spot':spot_bt.index},'spot_steps':spot.steps})
        record.append(end);states.append((d.qpos.copy(),d.qvel.copy(),d.ctrl.copy()))
    for key in ('adaptive_pick_path','adaptive_carry_path'):
        if key in ctx:paths[key]=ctx[key]
    success=(all(v=='SUCCESS' for v in status.values()) and
             r1_bt.index==len(r1_bt.children) and spot_bt.index==len(spot_bt.children) and
             tray_at_start>5 and support_on_door>5 and support_on_living>5 and
             ctx['lift_samples']>5 and max_pen<.002)
    report={'label':'PHYSICS PASS' if success else 'PARTIAL / FAIL','success':success,
            'scenario':'one free package: garden gate -> doorstep (powered pusher) -> real lift -> R1 arm -> living table',
            'manifest':manifest,'paths':paths,'initial':initial,
            'target':{'doorstep':s.DOOR_PLATFORM.tolist(),'living_table':s.TARGET_TABLE.tolist()},
            'simulated_seconds':float(d.time),'bt_status':status,
            'bt_index':{'r1':r1_bt.index,'spot':spot_bt.index},
            'behavior_trees':{'r1':[n.name for n in r1_bt.children],
                              'spot':[n.name for n in spot_bt.children]},
            'support_samples':{'on_tray_initial':tray_at_start,'on_door':support_on_door,
                               'on_living_table':support_on_living,'two_pad_lift':ctx['lift_samples']},
            'max_static_penetration_m':max_pen,'spot_steps':spot.steps,
            'final':record[-1] if record else None,'events':ctx['events'],
            'limitations':['Delivery-config Spot omits its optional original arm and uses a disclosed powered tray pusher and motorized doorstep lift, not a stock Spot gripper unload',
                           'R1 base is position servo x/y/yaw, not wheeled drive',
                           'garden mesh furniture collision uses measured box/trunk proxies']}
    (OUT/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (OUT/'bt_trace.json').write_text(json.dumps([{'t':x['t'],'status':x['bt_status'],
            'node':x['bt_node'],'index':x['bt_index']} for x in record],ensure_ascii=False))
    np.savez_compressed(OUT/'trajectory.npz',time=[x['t'] for x in record],
        qpos=[v[0] for v in states],qvel=[v[1] for v in states],ctrl=[v[2] for v in states],
        r1=[x['r1'] for x in record],spot=[x['spot'] for x in record],box=[x['box'] for x in record])
    print(json.dumps({k:v for k,v in report.items() if k not in ('initial','final','paths','manifest')},ensure_ascii=False,indent=2))
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',type=float,default=850.)
    a=parser.parse_args();run(a.seconds)
