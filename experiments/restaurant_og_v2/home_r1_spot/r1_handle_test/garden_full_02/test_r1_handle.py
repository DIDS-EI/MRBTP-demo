"""独立 R1 原夹爪接触提杆；仅向 r1_handle_test 写产物。

python -B test_r1_handle.py --mode probe|grasp|full --attempt NAME
主场景可复用 repair_gripper_ranges(root)、calibrate_gripper(model)、
handle_tcp_target(handle_xyz, rotation, calibration) 和 run_grasp(h)。
派生 XML 修复关节/位置伺服行程，采用 Spot 的接触求解参数。
R1 整棵 body 复制花园模型（含碰撞体）；包裹复制 Spot 产物中的原 body。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
import traceback
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from r1_mobile_controller import R1MobileController

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'r1pro_demo/r1pro_scene.xml'
ROBOT_SOURCE = HERE / 'expanded_garden.xml'
PARCEL_SOURCE = HERE / 'spot_controller_test/scene.xml'
OUT = HERE / 'r1_handle_test'
TABLE_HEIGHT = .66
PARCEL_XY = np.array([.25, .37])
TURN = math.pi / 6
FORWARD = .14


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def repair_gripper_ranges(root):
    """就地修复派生 ET 根；不动指垫/body/mesh/摩擦/增益，返回改动清单。

    两指 slide 轴同向：joint1 负方向、joint2 正方向才是张开。
    q=(0,0) 开口5.006mm；q=(-.030,+.030) 开口65.006mm。
    旧 q=(+.033,-.033) 已穿越，不能用绝对间距宣称张开。
    """
    changes = []
    for side in ('left', 'right'):
        for i, bounds in ((1, '-0.030 0'), (2, '0 0.030')):
            name = f'{side}_gripper_finger_joint{i}'
            joint = root.find(f".//joint[@name='{name}']")
            servo = root.find(f"./actuator/position[@name='servo_{name}']")
            if joint is None or servo is None:
                raise ValueError(f'缺少原装关节或位置伺服 {name}')
            changes.append(dict(joint=name, old_range=joint.get('range'),
                                old_ctrlrange=servo.get('ctrlrange'), new_range=bounds))
            joint.set('range', bounds)
            servo.set('ctrlrange', bounds)
    return changes


def configure_contact_solver(root):
    """复用 Spot 成功场景的摩擦求解设置；不改接触几何或摩擦系数。"""
    option = root.find('option')
    changes = {}
    for key, value in (('cone', 'elliptic'), ('impratio', '100'), ('iterations', '80')):
        changes[key] = dict(old=option.get(key), new=value)
        option.set(key, value)
    return changes


def calibrate_gripper(model, side='left'):
    """独立 scratch FK 标定实际 pad 与 TCP，不写主物理状态。"""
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
                             pad_midpoint_tcp_local_m=np.mean(local, axis=0).tolist(),
                             gap_signed_m=signed)
    result['pad_half_sizes_m'] = model.geom_size[pads].tolist()
    result['closing_axis_tcp_local'] = (r.T @ axis).tolist()
    result['tcp_to_pad_midpoint_m'] = result['closed']['pad_midpoint_tcp_local_m']
    result['notes'] = 'legacy 配置只在 scratch 作几何反证，不参与物理执行；世界姿态 I 时夹缝沿 Y，杆需沿 X。'
    return result


def handle_tcp_target(handle_xyz, rotation, calibration):
    """把真实提杆中心转换到 TCP 目标，不能用箱体中心代替提杆。"""
    offset = np.asarray(calibration['tcp_to_pad_midpoint_m'])
    return np.asarray(handle_xyz, float) - np.asarray(rotation, float) @ offset


def build_scene(out, *, table_height=TABLE_HEIGHT, package_xy=PARCEL_XY):
    out = Path(out)
    require(out.is_dir(), '产物目录必须先创建')
    root = ET.parse(SOURCE).getroot()
    world = root.find('worldbody')
    world.remove(world.find("body[@name='base_link']"))
    garden_robot = copy.deepcopy(ET.parse(ROBOT_SOURCE).find(".//body[@name='base_link']"))
    garden_origin = garden_robot.get('pos')
    garden_robot.set('pos', '0 0 0')
    world.append(garden_robot)
    robot_before = copy.deepcopy(garden_robot)
    changes = repair_gripper_ranges(root)
    solver_changes = configure_contact_solver(root)
    robot_after = copy.deepcopy(root.find(".//body[@name='base_link']"))
    for side in ('left', 'right'):
        for i in (1, 2):
            query = f".//joint[@name='{side}_gripper_finger_joint{i}']"
            robot_after.find(query).set('range', robot_before.find(query).get('range'))
    require(ET.tostring(robot_before) == ET.tostring(robot_after), '修改了范围之外的机器人 body')
    world = root.find('worldbody')
    world.find("geom[@name='floor']").set('conaffinity', '3')
    removed = []
    for child in list(world):
        if child.get('name') in ('left_object', 'right_object', 'left_shelf', 'right_shelf'):
            removed.append(child.get('name'))
            world.remove(child)
    for asset in root.findall('./asset/*'):
        if asset.get('file'):
            asset.set('file', str((SOURCE.parent / asset.get('file')).resolve()))
    parcel = copy.deepcopy(ET.parse(PARCEL_SOURCE).find(".//body[@name='parcel']"))
    require(parcel is not None, 'Spot 原产物无 parcel body')
    original_children = b''.join(ET.tostring(child) for child in parcel)
    parcel.set('pos', ' '.join(map(str, [*package_xy, table_height + .025])))
    parcel.set('quat', f'{math.sqrt(.5)} 0 0 {math.sqrt(.5)}')
    world.append(parcel)
    require(original_children == b''.join(ET.tostring(child) for child in parcel), '改写了原包裹形状或属性')
    target_xy = Rotation.from_euler('z', TURN).as_matrix()[:2, :2] @ np.asarray(package_xy)
    target_xy += FORWARD * np.array([math.cos(TURN), math.sin(TURN)])
    for name, xy, color in (('source_table', package_xy, '.45 .29 .16 1'),
                            ('target_table', target_xy, '.25 .40 .45 1')):
        ET.SubElement(world, 'geom', name=name, type='box',
                      pos=' '.join(map(str, [*xy, table_height - .025])),
                      size='.15 .058 .025', friction='.8 .02 .01', rgba=color, conaffinity='3')
        for sign in (-1, 1):
            ET.SubElement(world, 'geom', name=f'{name}_leg_{sign}', type='box',
                          pos=f'{xy[0] + .13} {xy[1] + sign * .04} {(table_height - .05) / 2}',
                          size=f'.012 .012 {(table_height - .05) / 2}', rgba=color, conaffinity='3')
    ET.indent(root)
    path = out / 'scene.xml'
    ET.ElementTree(root).write(path, encoding='unicode')
    return dict(scene=str(path), robot_source=str(ROBOT_SOURCE), parcel_source=str(PARCEL_SOURCE),
                wrapper_source=str(SOURCE), original_garden_base_pos=garden_origin,
                garden_robot_all_collision_geoms_preserved=True, environment_conaffinity=3,
                base_root_reposition_only='从花园站位平移到0 0 0；机器人子树未改',
                range_repair=changes, robot_body_unchanged_except_ranges=True,
                parcel_children_sha256=hashlib.sha256(original_children).hexdigest(),
                parcel_original_children_unchanged=True, parcel_yaw_deg=90.,
                parcel_box_half_size_m=[.045, .105, .025], parcel_mass_kg=.2,
                rod_radius_m=.012, rod_axis_world=[-1, 0, 0], handle_box_offset_m=[0, 0, .16],
                source_table_top_z_m=table_height, target_table_top_z_m=table_height,
                source_table_xy=list(map(float, package_xy)), target_table_xy=target_xy.tolist(),
                table_half_size_m=[.15, .058, .025],
                table_leg_xy_offsets_m=[[.13, -.04], [.13, .04]],
                table_construction='静止外侧双腿悬臂桌；桌腿位于+x侧，避开完整底盘转向前进扫掠区',
                initial_base_xyz=[0, 0, 0],
                target_base_xy=(FORWARD * np.array([math.cos(TURN), math.sin(TURN)])).tolist(),
                target_base_yaw_deg=30., forward_command_m=FORWARD, removed_world_items=removed,
                solver_changes=solver_changes, contact_geometry_changes=False)


class Harness:
    def __init__(self, model, summary):
        self.model, self.summary = model, summary
        self.data = mujoco.MjData(model)
        mujoco.mj_forward(model, self.data)
        self.controller = R1MobileController(model, self.data)
        self.calibration = calibrate_gripper(model)
        self.parcel = model.body('parcel').id
        self.parcel_geoms = set(np.flatnonzero(model.geom_bodyid == self.parcel).tolist())
        self.bar = model.geom('parcel_bar').id
        self.pads = [model.geom(f'left_gripper_finger_link{i}_pad').id for i in (1, 2)]
        self.tables = [model.geom(f'{name}_table').id for name in ('source', 'target')]
        self.rows = {k: [] for k in ('time', 'qpos', 'qvel', 'ctrl', 'phase', 'base_phase',
                     'parcel_xyz', 'handle_xyz', 'tcp_xyz', 'tcp_rotation', 'base_pose',
                     'pad_bar_normal_N', 'table_support_z_N', 'other_cargo_contact_N',
                     'opening_m', 'handle_tcp_local_m')}
        self.guarded_calls = 0
        self.command_log = []
        self.force = np.empty(6)
        require(model.neq == 0, '禁止 equality 辅助')
        require(model.body_gravcomp[self.parcel] == 0, '禁止货物 gravcomp')
        require(np.isclose(model.body_mass[self.parcel], .2), '包裹不再是200g')
        require(np.all(model.actuator_trntype == mujoco.mjtTrn.mjTRN_JOINT), '只允许原关节位置伺服，禁止 adhesion 等体执行器')
        self.initial_parcel_z = None

    def guarded(self, fn, *args, **kwargs):
        d = self.data
        keys = ('qpos', 'qvel', 'qacc', 'qacc_warmstart', 'act', 'qfrc_applied', 'xfrc_applied',
                'mocap_pos', 'mocap_quat', 'eq_active')
        before = {k: getattr(d, k).copy() for k in keys}
        t = d.time
        result = fn(*args, **kwargs)
        require(d.time == t, '控制调用改写物理时间')
        for key in keys:
            require(np.array_equal(getattr(d, key), before[key]), f'控制调用改写主 data.{key}')
        self.guarded_calls += 1
        return result

    def contacts(self):
        normals, support = np.zeros(2), np.zeros(2)
        other = 0.
        for i in range(self.data.ncon):
            con = self.data.contact[i]
            a, b = int(con.geom1), int(con.geom2)
            if a not in self.parcel_geoms and b not in self.parcel_geoms:
                continue
            mujoco.mj_contactForce(self.model, self.data, i, self.force)
            pair = {a, b}
            known = False
            for j, pad in enumerate(self.pads):
                if pair == {pad, self.bar}:
                    normals[j] += max(float(self.force[0]), 0.)
                    known = True
            for j, table in enumerate(self.tables):
                if table in pair:
                    world_force = con.frame.reshape(3, 3).T @ self.force[:3]
                    support[j] += float(world_force[2]) * (1 if b in self.parcel_geoms else -1)
                    known = True
            if not known:
                other += max(float(self.force[0]), 0.)
        return normals, support, other

    def tick(self, phase):
        d, m, c = self.data, self.model, self.controller
        self.guarded(c.update)
        mujoco.mj_forward(m, d)
        normals, support, other = self.contacts()
        tcp = d.site('left_gripper_tcp')
        handle = d.site('parcel_handle').xpos.copy()
        self.rows['time'].append(float(d.time))
        for key in ('qpos', 'qvel', 'ctrl'):
            self.rows[key].append(getattr(d, key).copy())
        self.rows['phase'].append(phase)
        self.rows['base_phase'].append(c.base_phase)
        self.rows['parcel_xyz'].append(d.body(self.parcel).xpos.copy())
        self.rows['handle_xyz'].append(handle)
        self.rows['tcp_xyz'].append(tcp.xpos.copy())
        self.rows['tcp_rotation'].append(tcp.xmat.copy())
        self.rows['base_pose'].append(np.r_[c.world_xy, c.yaw])
        self.rows['pad_bar_normal_N'].append(normals)
        self.rows['table_support_z_N'].append(support)
        self.rows['other_cargo_contact_N'].append(other)
        self.rows['opening_m'].append(c.status()['left_gripper']['actual_opening'])
        self.rows['handle_tcp_local_m'].append(tcp.xmat.reshape(3, 3).T @ (handle - tcp.xpos))
        mujoco.mj_step(m, d)
        mujoco.mj_forward(m, d)
        require(np.isfinite(d.qpos).all() and np.isfinite(d.qvel).all(), '非有限物理状态')
        require(not np.any(d.warning.number), f'MuJoCo警告 {d.warning.number}')
        require(c.status()['left_gripper']['actual_opening'] > 0, '两指垫穿越')
        if phase in ('lift', 'hold', 'turn', 'forward', 'transport_hold'):
            require(d.body(self.parcel).xpos[2] > self.summary['scene']['source_table_top_z_m'], '包裹坠落')

    def seconds(self, phase, duration):
        end = self.data.time + duration
        while self.data.time < end - 1e-9:
            self.tick(phase)

    def until(self, phase, component, limit=24.):
        end = self.data.time + limit
        while self.data.time < end:
            self.tick(phase)
            if self.controller.at_target(component):
                print(f'{phase}: t={self.data.time:.3f}, parcel={self.data.body(self.parcel).xpos}, forces={self.contacts()[0]}', flush=True)
                return
            status = self.controller.status()[component]
            require(status['state'] not in ('timeout', 'ik_failed', 'stopped'), f'{phase}: {status}')
        raise AssertionError(f'{phase} 未到位 {self.controller.status()[component]}')

    def arm(self, xyz, rotation, phase, timeout=24.):
        xyz, rotation = np.asarray(xyz), np.asarray(rotation)
        info = self.guarded(self.controller.arm_target, 'left', xyz, rotation, timeout=timeout)
        self.command_log.append(dict(time=float(self.data.time), call='arm_target', phase=phase,
                                     side='left', xyz=xyz.tolist(), rotation=rotation.tolist(), ik=info))
        require(info['success'], f'{phase} IK失败 {info}')
        self.until(phase, 'left_arm', timeout + 1)

    def cartesian(self, xyz, rotation, phase, step=.012):
        start = self.data.site('left_gripper_tcp').xpos.copy()
        count = max(1, int(np.ceil(np.linalg.norm(np.asarray(xyz) - start) / step)))
        for fraction in np.linspace(0, 1, count + 1)[1:]:
            self.arm(start + fraction * (xyz - start), rotation, phase)

    def grip(self, opening, phase):
        self.guarded(self.controller.gripper, 'left', opening, timeout=240.)
        self.command_log.append(dict(time=float(self.data.time), call='gripper', phase=phase,
                                     side='left', opening_m=float(opening), timeout=240.))

    def metrics(self, phases):
        mask = np.isin(self.rows['phase'], phases)
        require(np.any(mask), f'无阶段数据 {phases}')
        times = np.asarray(self.rows['time'])[mask]
        forces = np.asarray(self.rows['pad_bar_normal_N'])[mask]
        offsets = np.asarray(self.rows['handle_tcp_local_m'])[mask]
        z = np.asarray(self.rows['parcel_xyz'])[mask, 2]
        simultaneous = np.all(forces > .2, axis=1)
        longest, current = 0, 0
        for present in simultaneous:
            current = 0 if present else current + 1
            longest = max(longest, current)
        return dict(duration_s=float(times[-1] - times[0] + self.model.opt.timestep),
                    min_lift_m=float(z.min() - self.initial_parcel_z),
                    max_lift_m=float(z.max() - self.initial_parcel_z),
                    pad_normal_min_N=forces.min(axis=0).tolist(),
                    pad_normal_mean_N=forces.mean(axis=0).tolist(),
                    simultaneous_bilateral_fraction=float(simultaneous.mean()),
                    max_bilateral_gap_s=longest * self.model.opt.timestep,
                    max_handle_relative_slip_m=float(np.linalg.norm(offsets - offsets[0], axis=1).max()),
                    table_support_max_N=float(np.asarray(self.rows['table_support_z_N'])[mask].max()),
                    other_contact_max_N=float(np.asarray(self.rows['other_cargo_contact_N'])[mask].max()))

    def save(self, out):
        arrays = {k: np.asarray(v) for k, v in self.rows.items()}
        arrays['joint_names'] = np.array([self.model.joint(i).name for i in range(self.model.njnt)])
        arrays['actuator_names'] = np.array([self.model.actuator(i).name for i in range(self.model.nu)])
        np.savez_compressed(Path(out) / 'trajectory.npz', **arrays)


def run_grasp(h):
    c, d = h.controller, h.data
    h.grip(.060, 'open')
    h.seconds('settle', 1.5)
    h.initial_parcel_z = float(d.body(h.parcel).xpos[2])
    rotation = np.eye(3)
    grasp = handle_tcp_target(d.site('parcel_handle').xpos.copy(), rotation, h.calibration)
    h.summary['grasp_target_xyz_m'] = grasp.tolist()
    h.summary['grasp_tcp_minus_handle_world_m'] = (grasp - d.site('parcel_handle').xpos).tolist()
    h.summary['initial_parcel_z_m'] = h.initial_parcel_z
    h.arm(grasp + [0, 0, .11], rotation, 'approach')
    grasp = handle_tcp_target(d.site('parcel_handle').xpos.copy(), rotation, h.calibration)
    h.summary['grasp_target_xyz_m'] = grasp.tolist()
    h.cartesian(grasp, rotation, 'descend')
    h.seconds('align', .5)
    h.summary['preclose_actual_tcp_m'] = d.site('left_gripper_tcp').xpos.tolist()
    h.summary['preclose_actual_handle_m'] = d.site('parcel_handle').xpos.tolist()
    h.grip(c.gripper_limits('left')[0] + .0001, 'close')
    h.seconds('close', 2.)
    require(np.all(h.contacts()[0] > .2), f'闭合没有同时双pad接触杆：{h.contacts()}')
    h.cartesian(grasp + [0, 0, .12], rotation, 'lift', step=.008)
    h.seconds('hold', 2.)
    h.summary['pure_grasp'] = h.metrics(['hold'])
    metrics = h.summary['pure_grasp']
    require(metrics['min_lift_m'] >= .10, f'抬高不足10cm {metrics}')
    require(metrics['simultaneous_bilateral_fraction'] >= .99, 'hold 双侧接触不连续')
    require(metrics['table_support_max_N'] < .01 and metrics['other_contact_max_N'] < .01, '有非夹爪支撑')
    h.summary['pure_grasp_success'] = True


def run_transport(h):
    c, d = h.controller, h.data
    h.summary['transport_start_base_pose'] = np.r_[c.world_xy, c.yaw].tolist()
    h.guarded(c.turn_to, TURN, timeout=30.)
    h.command_log.append(dict(time=float(d.time), call='turn_to', yaw_rad=TURN, timeout=30.))
    h.until('turn', 'base', 31.)
    h.seconds('turn', .5)
    h.summary['turn_actual_deg'] = math.degrees(c.yaw)
    forward_start = c.world_xy.copy()
    h.guarded(c.move_forward, FORWARD, timeout=30.)
    h.command_log.append(dict(time=float(d.time), call='move_forward', distance_m=FORWARD, timeout=30.))
    h.until('forward', 'base', 31.)
    h.seconds('transport_hold', 1.)
    h.summary['forward_actual_m'] = float(np.linalg.norm(c.world_xy - forward_start))
    h.summary['transport'] = h.metrics(['turn', 'forward', 'transport_hold'])
    metrics = h.summary['transport']
    require(abs(c.yaw - TURN) < .012, '转向不足30度容差')
    require(h.summary['forward_actual_m'] >= .10, '持物前进不足10cm')
    require(metrics['min_lift_m'] >= .10, f'运输中高度不足 {metrics}')
    require(metrics['simultaneous_bilateral_fraction'] >= .99, '运输双侧接触不连续')
    require(metrics['max_handle_relative_slip_m'] < .012, '运输杆相对夹爪滑移超限')
    require(metrics['table_support_max_N'] < .01 and metrics['other_contact_max_N'] < .01, '运输依赖其他支撑')
    h.summary['transport_success'] = True
    rotation = Rotation.from_euler('z', c.yaw).as_matrix()
    target_handle = np.r_[h.summary['scene']['target_table_xy'], h.summary['scene']['target_table_top_z_m'] + .185]
    # 以当前实际杆-TCP关系补偿受力下垂，只移动控制目标，不写状态。
    actual_local = d.site('left_gripper_tcp').xmat.reshape(3, 3).T @ (d.site('parcel_handle').xpos - d.site('left_gripper_tcp').xpos)
    place_tcp = target_handle - rotation @ actual_local
    h.summary['place_tcp_xyz_m'] = place_tcp.tolist()
    h.summary['loaded_handle_tcp_local_m'] = actual_local.tolist()
    above = place_tcp.copy()
    above[2] = d.site('left_gripper_tcp').xpos[2]
    h.cartesian(above, rotation, 'place_align')
    h.cartesian(place_tcp, rotation, 'place_lower', step=.006)
    h.seconds('place_settle', .8)
    h.grip(.060, 'release')
    h.seconds('release', 1.5)
    h.cartesian(d.site('left_gripper_tcp').xpos.copy() + [0, 0, .10], rotation, 'retreat')
    h.seconds('released_support', 2.1)
    mask = np.asarray(h.rows['phase']) == 'released_support'
    support = np.asarray(h.rows['table_support_z_N'])[mask, 1]
    pad = np.asarray(h.rows['pad_bar_normal_N'])[mask]
    positions = np.asarray(h.rows['parcel_xyz'])[mask]
    velocity = np.asarray(h.rows['qvel'])[mask]
    free = h.model.joint('parcel_free').id
    vi = h.model.jnt_dofadr[free]
    metrics = dict(duration_s=int(mask.sum()) * h.model.opt.timestep,
                   target_support_min_N=float(support.min()), target_support_mean_N=float(support.mean()),
                   pad_normal_max_N=float(pad.max()),
                   other_contact_max_N=float(np.asarray(h.rows['other_cargo_contact_N'])[mask].max()),
                   final_parcel_xyz_m=positions[-1].tolist(),
                   parcel_position_drift_m=float(np.linalg.norm(positions - positions[0], axis=1).max()),
                   max_linear_speed_m_s=float(np.linalg.norm(velocity[:, vi:vi + 3], axis=1).max()),
                   actual_opening_m=c.status()['left_gripper']['actual_opening'])
    h.summary['released_support'] = metrics
    require(metrics['duration_s'] >= 2., '释放后稳定窗不足2秒')
    require(metrics['target_support_min_N'] > 1.8, '第二桌没有持续承担200g重量')
    require(metrics['pad_normal_max_N'] == 0 and metrics['other_contact_max_N'] < .01, '松手后仍有夹爪或额外接触支撑')
    require(metrics['parcel_position_drift_m'] < .003 and metrics['max_linear_speed_m_s'] < .01, '释放后未稳定')
    require(abs(positions[-1, 2] - (TABLE_HEIGHT + .025)) < .003, '包裹不在第二桌面')
    h.summary['release_success'] = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=('probe', 'grasp', 'full'), default='full')
    parser.add_argument('--attempt', default='full_01')
    args = parser.parse_args()
    require(Path(args.attempt).name == args.attempt, 'attempt 必须是单个目录名')
    OUT.mkdir(exist_ok=True)
    out = OUT / args.attempt
    out.mkdir(exist_ok=False)
    for source in (Path(__file__), HERE / 'r1_mobile_controller.py'):
        shutil.copy2(source, out / source.name)
    watched = [SOURCE, PARCEL_SOURCE, HERE / 'expanded_garden.xml', HERE / 'house.xml']
    before = {str(p): digest(p) for p in watched}
    summary = dict(success=False, mode=args.mode, assistance=dict(weld=False, adhesion=False,
                   cargo_gravcomp=False, runtime_state_write=False), source_sha256=before)
    h = None
    try:
        summary['scene'] = build_scene(out)
        model = mujoco.MjModel.from_xml_path(str(out / 'scene.xml'))
        h = Harness(model, summary)
        summary['calibration'] = h.calibration
        summary['gripper_limits_m'] = {s: h.controller.gripper_limits(s) for s in ('left', 'right')}
        summary['mujoco_version'] = mujoco.__version__
        summary['timestep_s'] = model.opt.timestep
        summary['integration'] = dict(
            range_repair_call='repair_gripper_ranges(root)，仅对将写入派生 scene.xml 的 ET 调用',
            contact_solver_call='configure_contact_solver(root)：cone=elliptic, impratio=100, iterations=80；与Spot成功场景一致',
            calibration_call='calibrate_gripper(model, side="left")，独立 scratch FK',
            target_call='handle_tcp_target(data.site("parcel_handle").xpos, world_rotation, calibration)',
            grasp_calls=['gripper("left", .060, timeout=240)',
                         'arm_target("left", handle_tcp + [0,0,.11], I)',
                         '小步 arm_target 到 handle_tcp；每步 update + 外层 mj_step 直到物理到位',
                         'gripper("left", gripper_limits("left")[0] + .0001, timeout=240)',
                         '闭合2s并检查同时双pad接触；以8mm步长抬高.12m；hold 2s'],
            carry_calls=['turn_to(pi/6, timeout=30)', '到位后 move_forward(.14, timeout=30)'],
            frame_mapping='本测试 base 起点为世界原点/yaw0；主场景按站位 B,Rz 将全部局部 xyz 映射为 B+Rz@xyz，姿态映射为 Rz@I。高度需保留本测试世界桌面z=.66m。',
            blocked_gripper='接触闭合不会满足位置 at_target；用接触力门禁并设置足够长 timeout，避免默认6s超时撤去预压力。',
            robot_model_scope='继承原模型位置伺服/碰撞代理，不证明轮式底盘驱动力；未改 mesh、body 惯量、pad 摩擦/增益。')
        summary['contact_schema'] = dict(pad_bar_normal_N=['left_pad1—parcel_bar', 'left_pad2—parcel_bar'],
                                         table_support_z_N=['source_table 对包裹向上力', 'target_table 对包裹向上力'],
                                         pad_friction=model.geom_friction[h.pads].tolist(),
                                         parcel_friction=model.geom_friction[h.bar].tolist())
        if args.mode == 'probe':
            targets = [[.25, .37, z] for z in (.8478, .9578, .9678)]
            summary['ik_probe'] = [dict(target=p, info=h.guarded(h.controller.arm_target, 'left', p, np.eye(3))) for p in targets]
            require(all(x['info']['success'] for x in summary['ik_probe']), '标定目标 IK 不可达')
        else:
            run_grasp(h)
            if args.mode == 'full':
                run_transport(h)
        summary['success'] = True
    except Exception as error:
        summary['error'] = str(error)
        summary['traceback'] = traceback.format_exc()
    finally:
        summary['original_models_unchanged'] = all(digest(p) == sha for p, sha in before.items())
        summary['success'] &= summary['original_models_unchanged']
        if h is not None:
            h.save(out)
            summary['control_calls'] = h.command_log
            summary['invariants'] = dict(no_main_state_writes=True, guarded_calls=h.guarded_calls,
                                         equality_count=h.model.neq, cargo_gravcomp=float(h.model.body_gravcomp[h.parcel]),
                                         main_physics_clock='Harness.tick: mj_step；控制器不持有物理钟',
                                         robot_bias_compensation='原控制器 ctrl += qfrc_bias/kp，货物无外力补偿')
            summary['samples'] = len(h.rows['time'])
            summary['simulated_seconds'] = float(h.data.time)
        summary['trajectory_schema'] = '每个 time/qpos/qvel 是步前实际状态；ctrl 用于随后 mj_step；phase 是任务阶段。接触力由该状态/ctrl 的 mj_forward 求得。'
        (out / 'result.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
        if summary['success'] and args.mode == 'full':
            for name in ('scene.xml', 'trajectory.npz'):
                shutil.copy2(out / name, OUT / name)
            selected = dict(summary, selected_attempt=args.attempt,
                            scene_file=str(OUT / 'scene.xml'), trajectory_file=str(OUT / 'trajectory.npz'))
            selected['attempts'] = []
            for path in sorted(OUT.glob('*/result.json')):
                prior = json.loads(path.read_text())
                selected['attempts'].append(dict(directory=path.parent.name, success=prior.get('success'),
                                                mode=prior.get('mode', 'original_regression'), error=prior.get('error')))
            (OUT / 'result.json').write_text(json.dumps(selected, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({k: v for k, v in summary.items() if k not in ('control_calls', 'scene', 'source_sha256', 'trajectory_schema')}, ensure_ascii=False, indent=2), flush=True)
    return 0 if summary['success'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
