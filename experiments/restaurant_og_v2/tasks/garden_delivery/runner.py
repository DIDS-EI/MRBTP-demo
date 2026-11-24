"""原生花园接力：复制冻结 Relay 行为，控制只经适配器及统一 world。

默认只运行两秒；长程必须显式传 --seconds 4000。本入口不读取历史 PASS
作为新执行结果。场景 API 迁移期间可只读复制已编译快照，不调用旧 builder。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import inspect
import json
import math
from pathlib import Path
import traceback

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from robots.spot.controller import SpotController
from robots.r1pro.controller import R1ProController
from robots.components.legged import ARM_HOME
from scenes import garden as scene
from scenes.base import ROOT, OUTPUT_ROOT, SceneSpec, safe_output, absolute_assets
from sim.base_world import ControlWorld
from planning.navigation import CollisionGrid

DEFAULT_OUTPUT = OUTPUT_ROOT / "garden_delivery_native"
SNAPSHOT = ROOT / "home_r1_spot/armed_delivery/scene.xml"
CONTINUATION_CONFIG = {
    "task": "garden_delivery", "entrypoint": "tasks.garden_delivery.runner:run",
    "seconds": 4000., "requires_explicit_fullrun": True,
    "resume_controller_cache_supported": False,
    "note": "从初始化重新完整运行；历史 trajectory 不含控制器缓存，不能据此恢复长程阶段。",
}
SPOT_NODES = ['spot_grasp_handle', 'spot_carry_to_door', 'spot_release_on_door', 'spot_clear_handoff']
R1_NODES = ['r1_wait_for_delivery', 'r1_face_and_navigate_to_door', 'r1_grasp_handle', 'r1_carry_to_living', 'r1_release_on_living']
GUARD_ARRAYS = ("qpos", "qvel", "qacc", "qacc_warmstart", "ctrl", "act", "act_dot",
                "qfrc_applied", "xfrc_applied", "qfrc_bias", "qfrc_constraint", "efc_force",
                "mocap_pos", "mocap_quat", "eq_active", "userdata", "plugin_state")


def state_bytes(data):
    return tuple(getattr(data, name).tobytes() for name in GUARD_ARRAYS) + (np.float64(data.time).tobytes(),)


def guarded_command(data, command):
    before = state_bytes(data)
    try:
        return command()
    finally:
        if before != state_bytes(data):
            raise AssertionError("任务命令修改了主物理状态或 ctrl")


class GuardedControlWorld(ControlWorld):
    def compute(self, dt=None):
        before = state_bytes(self.data)
        try:
            return super().compute(dt)
        finally:
            if before != state_bytes(self.data):
                raise AssertionError("控制计算修改了主物理状态或 ctrl")


class GardenCollisionGrid(CollisionGrid):
    def __init__(self, obstacles, bounds, resolution=.08, radius=.30):
        x0, y0, x1, y1 = bounds
        nearby = (b for b in obstacles if b[2]+radius > x0 and b[0]-radius < x1
                  and b[3]+radius > y0 and b[1]-radius < y1)
        super().__init__(nearby, bounds, resolution=resolution, radius=radius)


def _calibrate_gripper(model, side='left'):
    """过渡机械工具：仅 scratch FK；待场景 agent 提供 calibration 模块后自动使用。"""
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    tcp = model.site(f'{side}_gripper_tcp').id
    pads = [model.geom(f'{side}_gripper_finger_link{i}_pad').id for i in (1, 2)]
    joints = [model.joint(f'{side}_gripper_finger_joint{i}').id for i in (1, 2)]
    qids = model.jnt_qposadr[joints]
    configs = {'closed': [0., 0.], 'open': [-.030, .030],
               'legacy_crossed_scratch_only': [.033, -.033]}
    result = {}
    for label, q in configs.items():
        data.qpos[qids] = q
        mujoco.mj_forward(model, data)
        r = data.site_xmat[tcp].reshape(3, 3)
        local = [(r.T @ (data.geom_xpos[g] - data.site_xpos[tcp])).tolist() for g in pads]
        axis = data.xaxis[joints[0]]
        extent = sum(np.abs(data.geom_xmat[g].reshape(3, 3).T @ axis) @ model.geom_size[g] for g in pads)
        signed = float((data.geom_xpos[pads[1]] - data.geom_xpos[pads[0]]) @ axis - extent)
        result[label] = dict(q=q, pad_centres_tcp_local_m=local,
                             pad_midpoint_tcp_local_m=np.mean(local, axis=0).tolist(), gap_signed_m=signed)
    result['pad_half_sizes_m'] = model.geom_size[pads].tolist()
    result['closing_axis_tcp_local'] = (r.T @ axis).tolist()
    result['tcp_to_pad_midpoint_m'] = result['closed']['pad_midpoint_tcp_local_m']
    result['notes'] = 'legacy 配置只在 scratch 作几何反证，不参与物理执行；世界姿态 I 时夹缝沿 Y，杆需沿 X。'
    return result


def _handle_tcp_target(handle_xyz, rotation, calibration):
    offset = np.asarray(calibration['tcp_to_pad_midpoint_m'])
    return np.asarray(handle_xyz, float) - np.asarray(rotation, float) @ offset


def mechanical_tools():
    if importlib.util.find_spec("scenes.garden.calibration") is not None:
        module = importlib.import_module("scenes.garden.calibration")
        return module.calibrate_gripper, module.handle_tcp_target, module.__file__
    return _calibrate_gripper, _handle_tcp_target, __file__


def build_scene(output):
    """优先消费新 ArmedGardenScene；未发布时只读使用旧编译快照。"""
    if hasattr(scene, "ArmedGardenScene"):
        cls = scene.ArmedGardenScene
        if "output" in inspect.signature(cls).parameters:
            builder = cls(output)
            result = builder.build()
        else:
            builder = cls()
            result = builder.build(output)
        if not isinstance(result, SceneSpec):
            raise TypeError("ArmedGardenScene.build 必须返回 SceneSpec")
        if result.xml_path is None:
            result.publish(output)
        result.manifest["runner_scene_provider"] = "scenes.garden.ArmedGardenScene"
        return result
    xml = absolute_assets(SNAPSHOT.read_text(), SNAPSHOT)
    result = SceneSpec(xml=xml, spec=dict(id="armed_delivery", kind="garden"),
                       manifest=dict(runner_scene_provider="compiled_snapshot_fallback",
                                     snapshot=str(SNAPSHOT), snapshot_sha256=hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest(),
                                     legacy_builder_called=False, physics_steps=0))
    return result.publish(output)


def initialize_scene(scene_spec):
    model = scene_spec.compile()
    data = mujoco.MjData(model)
    if importlib.util.find_spec("scenes.garden.initializer") is not None:
        module = importlib.import_module("scenes.garden.initializer")
        initializer = getattr(module, "reset_scene", None) or getattr(module, "initialize")
        initialized = initializer(model, data)
        source = module.__file__
    else:
        initialized = scene.reset_scene(model, data)
        source = scene.__file__
    return data if initialized is None else initialized, source


class Relay:
    def __init__(self, out=DEFAULT_OUTPUT, seconds=2., *, scene_spec=None, initial_data=None):
        if not np.isfinite(seconds) or seconds <= 0:
            raise ValueError("seconds 必须是有限正数")
        self.out = safe_output(out)
        self.out.mkdir(parents=True, exist_ok=True)
        if any((self.out/name).exists() for name in ("result.json", "trajectory.npz", "bt_trace.json")):
            raise FileExistsError("新运行必须使用没有执行证据的新输出目录")
        self.scene_spec = build_scene(self.out) if scene_spec is None else scene_spec
        if self.scene_spec.xml_path is None:
            self.scene_spec.publish(self.out)
        self.model = self.scene_spec.compile()
        if initial_data is None:
            self.data, self.initializer_source = initialize_scene(self.scene_spec)
        else:
            # 仅供隔离测试夹具在构造前恢复录制状态；执行期间无状态恢复入口。
            self.data = initial_data
            self.initializer_source = "isolated_test_fixture"
        self.calibrate, self.handle_tcp_target, self.calibration_source = mechanical_tools()
        self.calibration = guarded_command(self.data, lambda: self.calibrate(self.model))
        self.spot = guarded_command(self.data, lambda: SpotController(self.model, self.data, mode="full"))
        self.r1 = guarded_command(self.data, lambda: R1ProController(self.model, self.data))
        self.world = GuardedControlWorld(self.model, self.data, [self.spot, self.r1])
        if set(self.world.ownership) != set(range(self.model.nu)):
            raise ValueError("花园全部执行器必须归属 Spot/R1")
        self.limit = float(seconds)
        self.dt = float(self.model.opt.timestep)
        self.start_time = float(self.data.time)
        self.deadline = self.start_time + self.limit
        self.sample_stride = round(.05 / self.dt)
        if self.sample_stride < 1 or abs(self.sample_stride*self.dt - .05) > 1e-10:
            raise ValueError("花园记录周期必须恰为 0.05 秒的整数物理步")
        self.indices = {'spot': 0, 'r1': 0}
        self.phases = {'spot': 'settle', 'r1': 'wait'}
        self.trees = {'spot': SPOT_NODES, 'r1': R1_NODES}
        self.events, self.bt, self.paths = [], [], {}
        self.states = {k: [] for k in ('time', 'qpos', 'qvel', 'ctrl', 'spot', 'r1', 'box')}
        self.stats = {'spot_hold_samples': 0, 'r1_hold_samples': 0, 'door_supported_samples': 0,
                      'living_supported_samples': 0, 'max_static_penetration_m': 0., 'state_guard_steps': 0,
                      'execution_state_write_count': 0, 'solver_warnings': 0}
        self.force = np.zeros(6)
        self.step, self.last_print = 0, self.start_time
        self.cargo = self.model.body('parcel').id
        self.bar = self.model.geom('parcel_bar').id
        self.fixed = self.model.body('spot_arm_link_wr1').id
        self.moving = self.model.body('spot_arm_link_fngr').id
        self.pads = [self.model.geom('left_gripper_finger_link'+str(i)+'_pad').id for i in (1, 2)]
        self.tables = {name: self.model.geom(name+'_table').id for name in ('source', 'door', 'living')}
        self.spot_root = self.model.body('spot_body').id
        self.r1_root = self.model.body('base_link').id
        guarded_command(self.data, lambda: self.r1.gripper('left', .060, timeout=3600))
        self.result = dict(success=False, label="NATIVE NOT VALIDATED", errors=[], behavior_trees=self.trees,
                           assistance=dict(weld=False, adhesion=False, cargo_gravcomp=False, runtime_state_write=False),
                           limitations=["新短回归不等于历史长程 PHYSICS PASS。", "R1 保留平面位置伺服，不证明轮动力学。",
                                        "world 每物理步 forward；旧 Relay 每25步刷新观测，轨迹不保证逐步一致。"],
                           continuation_config=CONTINUATION_CONFIG.copy())

    def tick(self):
        if self.data.time >= self.deadline - 1e-10:
            raise TimeoutError("Global simulation limit（原生限时运行未完成）")
        self.world.step()
        self.step += 1
        self.stats['state_guard_steps'] += 1
        d, m = self.spot.shadow, self.model
        if d.time != self.data.time or self.r1.shadow.time != self.data.time:
            raise AssertionError("world.step 未刷新适配器 shadow")
        if self.step % self.sample_stride == 0:
            contacts = self.contacts()
            for name in ('spot', 'r1'):
                if np.all(contacts[name] > .05) and sum(contacts['tables'].values()) < .05:
                    self.stats[name+'_hold_samples'] += 1
            for name in ('door', 'living'):
                if contacts['tables'][name] > 1.8 and not np.any(contacts['spot'] > .05) and not np.any(contacts['r1'] > .05):
                    self.stats[name+'_supported_samples'] += 1
            for contact in d.contact:
                a, b = int(contact.geom1), int(contact.geom2)
                na, nb = m.geom(a).name or '', m.geom(b).name or ''
                if ((na.startswith('garden_collision') and m.body_rootid[m.geom_bodyid[b]] in (self.spot_root, self.r1_root))
                        or (nb.startswith('garden_collision') and m.body_rootid[m.geom_bodyid[a]] in (self.spot_root, self.r1_root))):
                    self.stats['max_static_penetration_m'] = max(self.stats['max_static_penetration_m'], -float(contact.dist))
            self.record()
        if not np.isfinite(d.qpos).all() or not np.isfinite(d.qvel).all() or d.body('spot_body').xmat[8] < .80 or d.body('spot_body').xpos[2] < .30:
            raise RuntimeError('Spot instability')
        if d.body('parcel').xpos[2] < .35:
            raise RuntimeError('Parcel dropped')
        self.stats['solver_warnings'] = int(np.sum(d.warning.number))
        if self.stats['solver_warnings']:
            raise RuntimeError('MuJoCo solver warning')

    def phase(self, robot, name, duration, command=None, done=None, minimum=0):
        self.phases[robot] = name
        start = float(self.data.time)
        self.events.append(dict(t=start, event=robot+':'+name+':begin'))
        if command:
            guarded_command(self.data, command)
        reached = False
        while self.data.time < start+duration-1e-10:
            self.tick()
            if done and self.data.time-start >= minimum and guarded_command(self.data, done):
                reached = True
                break
        self.events.append(dict(t=float(self.data.time), event=robot+':'+name+':end'))
        if done and not reached:
            raise TimeoutError(robot+' / '+name+' did not converge')


    def contacts(self):
        out={'spot':np.zeros(2),'r1':np.zeros(2),'tables':{k:0. for k in self.tables},'other':0.}
        for i,c in enumerate(self.spot.shadow.contact):
            a,b=int(c.geom1),int(c.geom2); ba,bb=self.model.geom_bodyid[[a,b]]
            if self.cargo not in (ba,bb): continue
            mujoco.mj_contactForce(self.model,self.spot.shadow,i,self.force)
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

    def record(self):
        d=self.r1.shadow
        for k in ('qpos','qvel','ctrl'):self.states[k].append(getattr(d,k).copy())
        self.states['time'].append(float(d.time))
        for k,b in [('spot','spot_body'),('r1','base_link'),('box','parcel')]:self.states[k].append(d.body(b).xpos.copy())
        status={k:'SUCCESS' if self.indices[k]>=len(v) else 'RUNNING' for k,v in self.trees.items()}
        node={k:v[min(self.indices[k],len(v)-1)] for k,v in self.trees.items()}
        self.bt.append(dict(t=float(d.time),index=self.indices.copy(),status=status,node=node,phase=self.phases.copy()))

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
        # 仅删除共线栅格点，不跨障碍拐角。
        clean=[np.array(route[0])]
        for i in range(1,len(route)-1):
            a=np.asarray(route[i])-np.asarray(route[i-1]);b=np.asarray(route[i+1])-np.asarray(route[i])
            if abs(a[0]*b[1]-a[1]*b[0])>1e-8:clean.append(np.array(route[i]))
        clean.append(np.array(route[-1]))
        self.paths[key]=dict(points=np.asarray(clean).tolist(),audit=audit)
        return clean

    def execute(self):
        c,d=self.spot,self.spot.shadow;I=np.eye(3)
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
        d=self.r1.shadow; I=np.eye(3)
        # 行驶前抬升双手，避免原低位手指撞到门口桌。
        # 最终朝向调整也保留实物桌碰撞。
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
        # R1 读取真实包裹位置，不读取 Spot 名义终点。
        handle=d.site('parcel_handle').xpos.copy()
        stand=handle[:2]-[.25,.37]
        to_entry=self.plan('r1_to_entry',self.r1.world_xy,scene.PRE_DOOR)
        to_box=self.plan('r1_entry_to_package',scene.PRE_DOOR,stand)
        self.r1.impl.TURN_POSITION_TOL=.015  # 只放宽原地转向漂移，最终路径点仍为6mm
        self.phase('r1','face_and_approach',300,lambda:self.r1.navigate(to_entry+to_box[1:],0.,timeout=300),lambda:self.r1.at_target(),1)
        self.finish('r1')
        self.r1.gripper('left',.060,timeout=3600)
        self.phase('r1','open',1.5)
        grasp=self.handle_tcp_target(d.site('parcel_handle').xpos.copy(),I,self.calibration)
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
        self.result.update(success=True,label='NATIVE PHYSICS PASS')

    def save(self):
        if not self.states['time'] or self.states['time'][-1] != float(self.data.time):
            self.record()
        np.savez_compressed(self.out/'trajectory.npz', **{k: np.asarray(v) for k, v in self.states.items()})
        (self.out/'bt_trace.json').write_text(json.dumps(self.bt, separators=(',', ':')))
        active = [Path(__file__), Path(inspect.getfile(SpotController)), Path(inspect.getfile(R1ProController)),
                  ROOT/'robots/base.py', ROOT/'robots/types.py', ROOT/'sim/base_world.py',
                  ROOT/'robots/components/spot_mobile_controller.py', ROOT/'robots/components/r1_mobile_controller.py',
                  ROOT/'robots/components/legged.py', Path(scene.__file__), Path(self.calibration_source),
                  Path(inspect.getfile(CollisionGrid))]
        if self.initializer_source != 'isolated_test_fixture':
            active.append(Path(self.initializer_source))
        self.result.update(simulated_seconds=float(self.data.time), elapsed_simulation_seconds=float(self.data.time)-self.start_time,
                           events=self.events, paths=self.paths, stats=self.stats, bt_index=self.indices.copy(),
                           bt_status=self.bt[-1]['status'], spot_steps=self.spot.gait.steps,
                           final={b: self.spot.shadow.body(b).xpos.tolist() for b in ('parcel', 'spot_body', 'base_link')},
                           sample_period=.05, observation_forward_period=self.dt, control_period=self.dt,
                           model_file=str(self.scene_spec.xml_path), trajectory_samples=len(self.bt),
                           physics_steps=self.world.physics_steps, source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in dict.fromkeys(active)}, model_sha256=hashlib.sha256(self.scene_spec.xml.encode()).hexdigest(),
                           scene_provider=self.scene_spec.manifest.get('runner_scene_provider', 'provided_SceneSpec'),
                           initializer_source=self.initializer_source, calibration_source=self.calibration_source,
                           controller_generation={c.robot_id: c.generation for c in (self.spot, self.r1)},
                           task_nodes_complete=all(self.indices[k] == len(v) for k, v in self.trees.items()))
        # 运行证据不借用历史 result.success；所有成功必须来自本次 execute 的最终接触验收。
        (self.out/'result.json').write_text(json.dumps(self.result, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
        return self.result


def run(output=DEFAULT_OUTPUT, seconds=2.):
    relay = Relay(output, seconds)
    try:
        relay.execute()
    except Exception as error:
        relay.result['success'] = False
        relay.result['label'] = 'NATIVE INCOMPLETE' if isinstance(error, TimeoutError) else 'NATIVE FAILED'
        relay.result['errors'].append(str(error))
        relay.result['error_type'] = type(error).__name__
    finally:
        relay.save()
    return relay.result


def main(argv=None):
    parser = argparse.ArgumentParser(description='原生花园接力；默认两秒，不以短回归声称完整任务成功')
    parser.add_argument('--seconds', type=float, default=2.)
    parser.add_argument('--output', '--out', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    result = run(output=args.output, seconds=args.seconds)
    print(json.dumps({k: result[k] for k in ('success', 'label', 'simulated_seconds', 'physics_steps', 'errors')}, ensure_ascii=False))
    return 0 if result['success'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
