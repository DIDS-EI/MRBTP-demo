"""Single physical world: Spot grip/carry/release, clear bay, then R1 relay.
All main-state qpos writes are confined to initialization. Stop on failed gates.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import traceback
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation
import armed_delivery_scene as scene
from spot_mobile_controller import SpotMobileController, reset_scene, ARM_HOME
from r1_mobile_controller import R1MobileController
from test_r1_handle import calibrate_gripper, handle_tcp_target
from run_expanded import GardenCollisionGrid

SPOT_NODES = ['spot_grasp_handle','spot_carry_to_door','spot_release_on_door','spot_clear_handoff']
R1_NODES = ['r1_wait_for_delivery','r1_face_and_navigate_to_door','r1_grasp_handle','r1_carry_to_living','r1_release_on_living']

class Relay:
    def __init__(self, out, seconds):
        self.out=Path(out); self.out.mkdir(parents=True,exist_ok=True)
        self.model,_=scene.build()
        self.data=mujoco.MjData(self.model)
        reset_scene(self.model,self.data)
        self.spot=SpotMobileController(self.model,self.data)
        self.r1=R1MobileController(self.model,self.data)
        self.calibration=calibrate_gripper(self.model)
        self.limit=seconds; self.dt=self.model.opt.timestep
        self.indices={'spot':0,'r1':0}; self.phases={'spot':'settle','r1':'wait'}
        self.trees={'spot':SPOT_NODES,'r1':R1_NODES}
        self.events=[]; self.bt=[]; self.paths={}
        self.states={k:[] for k in ('time','qpos','qvel','ctrl','spot','r1','box')}
        self.stats={'spot_hold_samples':0,'r1_hold_samples':0,'door_supported_samples':0,'living_supported_samples':0,
                    'max_static_penetration_m':0.,'state_guard_steps':0}
        self.force=np.zeros(6); self.step=0; self.last_print=-30.
        self.cargo=self.model.body('parcel').id; self.bar=self.model.geom('parcel_bar').id
        self.fixed=self.model.body('spot_arm_link_wr1').id; self.moving=self.model.body('spot_arm_link_fngr').id
        self.pads=[self.model.geom('left_gripper_finger_link'+str(i)+'_pad').id for i in (1,2)]
        self.tables={name:self.model.geom(name+'_table').id for name in ('source','door','living')}
        self.spot_root=self.model.body('spot_body').id; self.r1_root=self.model.body('base_link').id
        self.r1.gripper('left',.060,timeout=3600)
        self.result={'success':False,'label':'NOT VALIDATED','errors':[],
                     'behavior_trees':self.trees,'assistance':{'weld':False,'adhesion':False,'cargo_gravcomp':False},
                     'limitations':['R1 uses x/y/yaw position servos, not wheel dynamics.',
                                    'Contact proxies approximate original garden walls and furniture.',
                                    'R1 finger travel direction is repaired in this derived scene.']}

    def contacts(self):
        out={'spot':np.zeros(2),'r1':np.zeros(2),'tables':{k:0. for k in self.tables},'other':0.}
        for i,c in enumerate(self.data.contact):
            a,b=int(c.geom1),int(c.geom2); ba,bb=self.model.geom_bodyid[[a,b]]
            if self.cargo not in (ba,bb): continue
            mujoco.mj_contactForce(self.model,self.data,i,self.force)
            normal=max(0.,float(self.force[0])); other=b if ba==self.cargo else a
            cg=a if ba==self.cargo else b; body=self.model.geom_bodyid[other]
            if cg==self.bar and body in (self.fixed,self.moving):out['spot'][int(body==self.moving)]+=normal
            elif cg==self.bar and other in self.pads:out['r1'][self.pads.index(other)]+=normal
            elif other in self.tables.values():
                key=next(k for k,v in self.tables.items() if v==other)
                world=c.frame.reshape(3,3).T@self.force[:3]
                out['tables'][key]+=float(world[2])*(1 if bb==self.cargo else -1)
            else:out['other']+=normal
        return out

    def tick(self):
        d,m=self.data,self.model
        before=[d.qpos.copy(),d.qvel.copy(),d.xfrc_applied.copy(),d.qfrc_applied.copy()]
        self.spot.update(self.dt); self.r1.update()
        for key,value in zip(('qpos','qvel','xfrc_applied','qfrc_applied'),before):
            assert np.array_equal(getattr(d,key),value), 'Controller wrote '+key
        self.stats['state_guard_steps']+=1
        mujoco.mj_step(m,d)
        self.step+=1
        if self.step%25==0:
            mujoco.mj_forward(m,d)
            c=self.contacts()
            for name in ('spot','r1'):
                if np.all(c[name]>.05) and sum(c['tables'].values())<.05:self.stats[name+'_hold_samples']+=1
            for name in ('door','living'):
                if c['tables'][name]>1.8 and not np.any(c['spot']>.05) and not np.any(c['r1']>.05):self.stats[name+'_supported_samples']+=1
            for contact in d.contact:
                a,b=int(contact.geom1),int(contact.geom2)
                na,nb=m.geom(a).name,m.geom(b).name
                if (na.startswith('garden_collision') and m.body_rootid[m.geom_bodyid[b]] in (self.spot_root,self.r1_root)) or (nb.startswith('garden_collision') and m.body_rootid[m.geom_bodyid[a]] in (self.spot_root,self.r1_root)):
                    self.stats['max_static_penetration_m']=max(self.stats['max_static_penetration_m'],-float(contact.dist))
            self.record()
        if d.time-self.last_print>30:
            print('t',round(d.time,1),self.indices,self.phases,'dog',d.body('spot_body').xpos.round(2),'parcel',d.body('parcel').xpos.round(3),flush=True)
            self.last_print=d.time
        if not np.isfinite(d.qpos).all() or d.body('spot_body').xmat[8]<.80 or d.body('spot_body').xpos[2]<.30:
            raise RuntimeError('Spot instability')
        if d.body('parcel').xpos[2]<.35:raise RuntimeError('Parcel dropped')
        if d.time>self.limit:raise TimeoutError('Global simulation limit')

    def record(self):
        d=self.data
        for k in ('qpos','qvel','ctrl'):self.states[k].append(getattr(d,k).copy())
        self.states['time'].append(float(d.time))
        for k,b in [('spot','spot_body'),('r1','base_link'),('box','parcel')]:self.states[k].append(d.body(b).xpos.copy())
        status={k:'SUCCESS' if self.indices[k]>=len(v) else 'RUNNING' for k,v in self.trees.items()}
        node={k:v[min(self.indices[k],len(v)-1)] for k,v in self.trees.items()}
        self.bt.append(dict(t=float(d.time),index=self.indices.copy(),status=status,node=node,phase=self.phases.copy()))

    def phase(self, robot, name, duration, command=None, done=None, minimum=0):
        self.phases[robot]=name; start=float(self.data.time)
        self.events.append(dict(t=start,event=robot+':'+name+':begin'))
        if command:command()
        reached=False
        while self.data.time<start+duration:
            self.tick()
            if done and self.data.time-start>=minimum and done():reached=True;break
        self.events.append(dict(t=float(self.data.time),event=robot+':'+name+':end'))
        if done and not reached:
            if robot=='r1': print('R1_STATUS',self.r1.status(),flush=True)
            raise TimeoutError(robot+' / '+name+' did not converge')

    def finish(self, robot):
        self.events.append(dict(t=float(self.data.time),event=self.trees[robot][self.indices[robot]]+':SUCCESS'))
        self.indices[robot]+=1

    def spot_arm(self,name,target,rotation,duration=16,minimum=.8):
        self.phase('spot',name,duration,lambda:self.spot.arm_target(target,rotation),lambda:self.spot.at_target('arm'),minimum)

    def spot_nav(self,name,path,yaw,timeout=2000):
        self.phase('spot',name,timeout,lambda:self.spot.navigate(path,final_yaw=yaw),lambda:self.spot.at_target('base'),3.)

    def r1_arm(self,name,target,rotation,duration=25):
        self.phase('r1',name,duration+1,lambda:self.r1.arm_target('left',target,rotation,timeout=duration),lambda:self.r1.at_target('left_arm'),.2)

    def r1_cartesian(self,name,target,rotation,step=.008):
        start=self.data.site('left_gripper_tcp').xpos.copy()
        n=max(1,int(np.ceil(np.linalg.norm(target-start)/step)))
        for point in np.linspace(start,target,n+1)[1:]:self.r1_arm(name,point,rotation,8)

    def plan(self,key,start,end,radius=.36):
        g=GardenCollisionGrid.from_mujoco(self.model,self.data,(-9,-18,9,22),radius=radius)
        route=g.plan(start,end);audit=g.audit(route)
        assert audit['segments_free']
        # Only remove collinear lattice points; never cut obstacle corners.
        clean=[np.array(route[0])]
        for i in range(1,len(route)-1):
            a=np.asarray(route[i])-np.asarray(route[i-1]);b=np.asarray(route[i+1])-np.asarray(route[i])
            if abs(a[0]*b[1]-a[1]*b[0])>1e-8:clean.append(np.array(route[i]))
        clean.append(np.array(route[-1]))
        self.paths[key]=dict(points=np.asarray(clean).tolist(),audit=audit)
        return clean

    def execute(self):
        c,d=self.spot,self.data;I=np.eye(3)
        self.phase('spot','settle',3.)
        self.phase('spot','unfold',12,lambda:(c.gripper(-.8),c.set_arm_joints([0,-1.45,2,0,-.55,0])),lambda:c.at_target('arm'),1)
        pick=d.site('parcel_handle').xpos.copy()+[0,0,.001]
        self.spot_arm('approach_high',pick+[-.14,0,.15],I)
        self.spot_arm('approach_low',pick+[-.14,0,0],I)
        self.spot_arm('insert',pick,I,10,3.5)
        self.phase('spot','close',5,lambda:c.gripper(-.12))
        assert np.all(self.contacts()['spot']>.05),'Spot bilateral grip missing'
        self.spot_arm('lift',pick+[0,0,.16],I,10,4)
        self.phase('spot','hold',2)
        assert np.all(self.contacts()['spot']>.05) and sum(self.contacts()['tables'].values())<.05
        self.finish('spot');c.hold_arm()
        route=self.plan('spot_delivery',d.body('spot_body').xpos[:2],scene.SPOT_DOCK,.44)
        self.spot_nav('carry',route,math.pi/2,2500)
        assert np.all(self.contacts()['spot']>.05),'Grip lost during delivery'
        self.finish('spot')
        rot=Rotation.from_euler('z',math.pi/2).as_matrix()
        relative=d.site('spot_gripper_tcp').xmat.reshape(3,3).T@(d.site('parcel_handle').xpos-d.site('spot_gripper_tcp').xpos)
        place=np.r_[scene.DOOR_TABLE,.845]-rot@relative
        self.spot_arm('door_align',place+[0,0,.12],rot)
        self.spot_arm('door_lower',place,rot)
        self.phase('spot','release',3,lambda:c.gripper(-1.3))
        self.spot_arm('jaw_clear_down',place-[0,0,.020],rot,5,2)
        self.spot_arm('withdraw',place-[0,0,.020]-rot[:,0]*.20,rot,8,4)
        self.phase('spot','door_support_check',2)
        assert self.contacts()['tables']['door']>1.8 and not np.any(self.contacts()['spot']>.05),'Door support not released'
        self.finish('spot')
        self.phase('spot','fold_arm',18,lambda:c.set_arm_joints(ARM_HOME[:6]),lambda:c.at_target('arm'),2)
        route=self.plan('spot_retreat',d.body('spot_body').xpos[:2],scene.SPOT_PARK,.44)
        self.spot_nav('clear_doorway',route,None,1100)
        self.finish('spot');self.phases['spot']='parked'
        assert self.contacts()['tables']['door']>1.8,'Package lost before R1 arrival'
        self.finish('r1')
        self.execute_r1()

    def r1_compact_arm(self, side, local_xyz, name):
        # 延续已展开的 IK 支路；原 mesh 不变，收肘把左右外廓由约1.04m降至0.70m。
        rot=Rotation.from_euler('z',self.r1.yaw).as_matrix()
        start=self.data.site(side+'_gripper_tcp').xpos.copy()
        target=np.r_[self.r1.world_xy,0.]+rot@np.asarray(local_xyz)
        count=max(1,int(np.ceil(np.linalg.norm(target-start)/.015)))
        for point in np.linspace(start,target,count+1)[1:]:
            self.phase('r1',name,10,
                       lambda point=point:self.r1.arm_target(side,point,rot,timeout=9),
                       lambda:self.r1.at_target(side+'_arm'),.2)

    def execute_r1(self):
        d=self.data; I=np.eye(3)
        # Raise both hands before driving: low home fingers otherwise strike
        # the real doorstep table during the final heading alignment.
        for side,y in [('left',.37),('right',-.37)]:
            rot=Rotation.from_euler('z',self.r1.yaw).as_matrix()
            target=np.r_[self.r1.world_xy,0.]+rot@np.array([.25,y,.94])
            self.phase('r1','navigation_arm_clearance',30,
                       lambda side=side,target=target:self.r1.arm_target(side,target,rot,timeout=29),
                       lambda side=side:self.r1.at_target(side+'_arm'),.2)
        for side,sign in [('left',1),('right',-1)]:
            self.r1_compact_arm(side,[.25,sign*.16,.94],'navigation_tuck_in')
            self.r1_compact_arm(side,[.35,sign*.16,.94],'navigation_compact')
        # 起点紧邻原花盆，先沿原朝向倒退35cm再转向，避免高位手腕扫入花盆。
        self.phase('r1','back_out_before_turn',15,lambda:self.r1.move_forward(-.35,timeout=15),
                   lambda:self.r1.at_target(),1)
        # R1 reads the delivered parcel position, not a nominal Spot endpoint.
        handle=d.site('parcel_handle').xpos.copy()
        stand=handle[:2]-[.25,.37]
        to_entry=self.plan('r1_to_entry',self.r1.world_xy,scene.PRE_DOOR)
        to_box=self.plan('r1_entry_to_package',scene.PRE_DOOR,stand)
        self.r1.TURN_POSITION_TOL=.015  # pivot drift only; final waypoint stays 6mm
        self.phase('r1','face_and_approach',300,lambda:self.r1.navigate(to_entry+to_box[1:],0.,timeout=300),lambda:self.r1.at_target(),1)
        self.finish('r1')
        self.r1.gripper('left',.060,timeout=3600)
        self.phase('r1','open',1.5)
        grasp=handle_tcp_target(d.site('parcel_handle').xpos.copy(),I,self.calibration)
        self.r1_arm('approach',grasp+[0,0,.11],I)
        self.r1_cartesian('descend',grasp,I)
        self.phase('r1','align',.5)
        self.phase('r1','close',2,lambda:self.r1.gripper('left',self.r1.gripper_limits('left')[0]+.0001,timeout=3600))
        assert np.all(self.contacts()['r1']>.2),'R1 bilateral grip missing'
        self.r1_cartesian('lift',grasp+[0,0,.12],I)
        self.phase('r1','hold',2)
        assert np.all(self.contacts()['r1']>.2) and sum(self.contacts()['tables'].values())<.05
        self.finish('r1')
        height=float(d.site('left_gripper_tcp').xpos[2])
        self.r1_compact_arm('left',[.25,.16,height],'loaded_tuck_in')
        self.r1_compact_arm('left',[.35,.16,height],'loaded_compact')
        back=self.plan('r1_package_to_entry',self.r1.world_xy,scene.PRE_DOOR)
        living_stage=np.array([-1.20,scene.R1_PLACE[1]])
        living=self.plan('r1_entry_to_living',scene.PRE_DOOR,living_stage)
        self.phase('r1','face_and_carry',350,lambda:self.r1.navigate(back+living[1:],0.,timeout=350),lambda:self.r1.at_target(),1)
        # 在花盆外侧安全站位恢复侧向持物，避免横杆/前伸右腕插进花盆代理。
        height=float(d.site('left_gripper_tcp').xpos[2])
        self.r1_compact_arm('left',[.25,.37,height],'living_unfold_loaded')
        self.r1_compact_arm('right',[.15,-.30,.94],'living_retract_empty')
        self.phase('r1','living_final_approach',25,
                   lambda:self.r1.navigate([scene.R1_PLACE],0.,timeout=25),lambda:self.r1.at_target(),1)
        assert np.all(self.contacts()['r1']>.2),'R1 grip lost in house'
        self.finish('r1')
        relative=d.site('left_gripper_tcp').xmat.reshape(3,3).T@(d.site('parcel_handle').xpos-d.site('left_gripper_tcp').xpos)
        target=np.r_[scene.LIVING_TABLE,.845]-relative
        above=target.copy();above[2]=d.site('left_gripper_tcp').xpos[2]
        self.r1_cartesian('place_align',above,I)
        self.r1_cartesian('place_lower',target,I,.006)
        self.phase('r1','place_settle',.8)
        self.phase('r1','release',1.5,lambda:self.r1.gripper('left',.060,timeout=20))
        self.r1_cartesian('withdraw',d.site('left_gripper_tcp').xpos.copy()+[0,0,.10],I)
        self.phase('r1','living_support_check',2.1)
        assert self.contacts()['tables']['living']>1.8 and not np.any(self.contacts()['r1']>.05)
        self.finish('r1')
        self.result.update(success=True,label='PHYSICS PASS')

    def save(self):
        self.record()
        np.savez_compressed(self.out/'trajectory.npz',**{k:np.asarray(v) for k,v in self.states.items()})
        (self.out/'bt_trace.json').write_text(json.dumps(self.bt,separators=(',',':')))
        self.result.update(simulated_seconds=float(self.data.time),events=self.events,paths=self.paths,stats=self.stats,
                           bt_index=self.indices,bt_status=self.bt[-1]['status'],spot_steps=self.spot.gait.steps,
                           final={b:self.data.body(b).xpos.tolist() for b in ('parcel','spot_body','base_link')},
                           sample_period=.05,model_file=str(scene.SCENE),trajectory_samples=len(self.bt))
        self.result['source_sha256']={n:hashlib.sha256((scene.HERE/n).read_bytes()).hexdigest() for n in
            ('armed_delivery_scene.py','armed_delivery.py','spot_mobile_controller.py','r1_mobile_controller.py')}
        (self.out/'result.json').write_text(json.dumps(self.result,ensure_ascii=False,indent=2))
        print(json.dumps({k:self.result[k] for k in ('success','simulated_seconds','errors','stats','bt_index')},indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--seconds',type=float,default=4000);p.add_argument('--out',type=Path,default=scene.OUT);a=p.parse_args()
    relay=Relay(a.out,a.seconds)
    try:relay.execute()
    except Exception as error:
        relay.result['errors'].append(str(error));traceback.print_exc()
    finally:relay.save()
