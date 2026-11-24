"""有限轮无辅助抓杆/抬升/持物/桌面释放标定；保存每一子步及失败结果。"""
import argparse
import hashlib
import json
from pathlib import Path
import time
import traceback
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from spot_mobile_controller import (ARM_NAMES, MODEL_PATHS, SpotMobileController,
                                    build_scene, reset_scene, wrap)

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'spot_controller_test'


def audit_original(model):
    """编译原模型逐项比较全部原 body/joint/geom/actuator，而非仅比较文件哈希。"""
    original = mujoco.MjModel.from_xml_path(str(MODEL_PATHS['spot']))
    failures, count = [], 0
    groups = [
        ('body', original.nbody, ['body_mass', 'body_inertia', 'body_ipos', 'body_iquat',
                                  'body_gravcomp', 'body_quat']),
        ('joint', original.njnt, ['jnt_type', 'jnt_pos', 'jnt_axis', 'jnt_range', 'jnt_limited']),
        ('actuator', original.nu, ['actuator_gainprm', 'actuator_biasprm', 'actuator_ctrlrange',
                                  'actuator_forcerange', 'actuator_gear']),
    ]
    for kind, number, attrs in groups:
        for i in range(1 if kind == 'body' else 0, number):
            name = getattr(original, kind)(i).name
            j = getattr(model, kind)('spot_' + name).id
            for attr in attrs:
                count += 1
                if not np.allclose(getattr(original, attr)[i], getattr(model, attr)[j], atol=1e-9):
                    failures.append(f'{kind}:{name}:{attr}')
    for i in range(1, original.nbody):
        name = original.body(i).name
        j = model.body('spot_' + name).id
        if name != 'body' and not np.allclose(original.body_pos[i], model.body_pos[j]):
            failures.append(f'body:{name}:pos')
        old = np.flatnonzero(original.geom_bodyid == i)
        new = np.flatnonzero(model.geom_bodyid == j)
        if len(old) != len(new):
            failures.append(f'body:{name}:geom_count')
            continue
        for a, b in zip(old, new):
            for attr in ['geom_type', 'geom_pos', 'geom_quat', 'geom_size', 'geom_contype',
                         'geom_conaffinity', 'geom_condim', 'geom_friction', 'geom_solref',
                         'geom_solimp', 'geom_priority', 'geom_margin', 'geom_gap']:
                count += 1
                if not np.allclose(getattr(original, attr)[a], getattr(model, attr)[b], atol=1e-8):
                    failures.append(f'geom:{name}:{a}:{attr}')
    return {'checks': count, 'passed': not failures, 'failures': failures,
            'original_geom_count': original.ngeom,
            'source_sha256': hashlib.sha256(Path(MODEL_PATHS['spot']).read_bytes()).hexdigest(),
            'equality_count': model.neq, 'cargo_gravcomp': float(model.body_gravcomp[model.body('parcel').id])}


def audit_control(controller):
    d = controller.data
    fields = ['qpos', 'qvel', 'qacc', 'qfrc_applied', 'xfrc_applied', 'eq_active']
    before = {key: getattr(d, key).copy() for key in fields}
    ctrl_before = d.ctrl.copy()
    controller.update(controller.model.opt.timestep)
    unchanged = {key: bool(np.array_equal(value, getattr(d, key))) for key, value in before.items()}
    allowed = set(controller.aids.tolist() + controller.gait.aids.tolist() + [controller.gaid])
    changed = set(np.flatnonzero(d.ctrl != ctrl_before).tolist())
    return {'state_arrays_unchanged': unchanged, 'only_owned_ctrl': changed <= allowed,
            'leg_arm_ownership_released': controller.gait.arm_aids == []}


def jacobian_check(c):
    m, d = c.model, c.scratch
    d.qpos[:] = c.data.qpos
    d.qpos[c.qids] = [0.2, -1.3, 1.8, .15, -.4, -.2]
    mujoco.mj_kinematics(m, d)
    mujoco.mj_comPos(m, d)
    mujoco.mj_jacSite(m, d, c.jp, c.jr, c.site)
    analytic = np.vstack((c.jp[:, c.vids], c.jr[:, c.vids]))
    numeric = np.zeros((6, 6))
    for k, qid in enumerate(c.qids):
        q = d.qpos[qid]
        values = []
        for sign in [1, -1]:
            d.qpos[qid] = q + sign * 1e-6
            mujoco.mj_kinematics(m, d)
            values.append((d.site_xpos[c.site].copy(), d.site_xmat[c.site].reshape(3, 3).copy()))
        d.qpos[qid] = q
        numeric[:3, k] = (values[0][0] - values[1][0]) / 2e-6
        numeric[3:, k] = Rotation.from_matrix(values[0][1] @ values[1][1].T).as_rotvec() / 2e-6
    error = float(np.max(np.abs(analytic - numeric)))
    return {'max_absolute_error': error, 'passed': error < 1e-6, 'frame': 'world',
            'optimized_joint_count': 6}


class Trial:
    def __init__(self, out, mode, radius, mass, close_angle):
        self.out, self.mode = Path(out), mode
        self.info = build_scene(out, rod_radius=radius, package_mass=mass)
        self.model = mujoco.MjModel.from_xml_path(self.info['scene'])
        self.data = mujoco.MjData(self.model)
        reset_scene(self.model, self.data)
        self.c = SpotMobileController(self.model, self.data)
        self.dt = self.model.opt.timestep
        self.close_angle = close_angle
        self.parcel = self.model.body('parcel').id
        self.bar = self.model.geom('parcel_bar').id
        self.box = self.model.geom('parcel_box').id
        self.table = self.model.geom('table_top').id
        self.handle = self.model.site('parcel_handle').id
        self.fixed = self.model.body('spot_arm_link_wr1').id
        self.moving = self.model.body('spot_arm_link_fngr').id
        self.cargo_dof = self.model.jnt_dofadr[self.model.joint('parcel_free').id]
        self.initial_parcel = self.data.xpos[self.parcel].copy()
        self.records = {key: [] for key in ['time', 'qpos', 'qvel', 'ctrl', 'phase', 'event',
                                          'parcel_pos', 'tcp_pos', 'handle_pos', 'base_pos',
                                          'yaw', 'tilt', 'jaw_forces', 'table_force',
                                          'hand_force', 'cargo_speed', 'relative_handle',
                                          'arm_error', 'gripper_angle', 'nav_phase']}
        self.events, self.phases = [], []
        self.state_guard_steps = 0
        self.result = {'mode': mode, 'configuration': self.info,
                       'model_audit': audit_original(self.model),
                       'control_audit': audit_control(self.c),
                       'jacobian_audit': jacobian_check(self.c),
                       'close_angle': close_angle, 'errors': []}
        self.pending_event = ''

    def contacts(self):
        jaw = np.zeros(2)
        table, hand = 0., 0.
        for i in range(self.data.ncon):
            contact = self.data.contact[i]
            a, b = int(contact.geom1), int(contact.geom2)
            ba, bb = self.model.geom_bodyid[[a, b]]
            if self.parcel not in (ba, bb):
                continue
            force = np.zeros(6)
            mujoco.mj_contactForce(self.model, self.data, i, force)
            normal = max(0., float(force[0]))
            other = b if ba == self.parcel else a
            cargo_geom = a if ba == self.parcel else b
            body = self.model.geom_bodyid[other]
            if body in (self.fixed, self.moving):
                hand += normal
                if cargo_geom == self.bar:
                    jaw[int(body == self.moving)] += normal
            if other == self.table and cargo_geom == self.box:
                table += normal
        return jaw, table, hand

    def record(self, phase):
        d, c = self.data, self.c
        jaw, table, hand = self.contacts()
        rot = d.site_xmat[c.site].reshape(3, 3)
        value = {'time': float(d.time), 'qpos': d.qpos.copy(), 'qvel': d.qvel.copy(),
                 'ctrl': d.ctrl.copy(), 'phase': phase, 'event': self.pending_event,
                 'parcel_pos': d.xpos[self.parcel].copy(), 'tcp_pos': d.site_xpos[c.site].copy(),
                 'handle_pos': d.site_xpos[self.handle].copy(), 'base_pos': d.xpos[c.base].copy(),
                 'yaw': c.yaw, 'tilt': float(np.arccos(np.clip(d.xmat[c.base].reshape(3, 3)[2, 2], -1, 1))),
                 'jaw_forces': jaw, 'table_force': table, 'hand_force': hand,
                 'cargo_speed': float(np.linalg.norm(d.qvel[self.cargo_dof:self.cargo_dof + 3])),
                 'relative_handle': rot.T @ (d.site_xpos[self.handle] - d.site_xpos[c.site]),
                 'arm_error': float(np.linalg.norm(c.target_xyz - d.site_xpos[c.site])),
                 'gripper_angle': float(d.qpos[c.gqid]), 'nav_phase': c.nav_phase}
        for key in self.records:
            self.records[key].append(value[key])
        self.pending_event = ''

    def phase(self, name, duration, command=None, component=None, minimum=.8):
        start = float(self.data.time)
        self.pending_event = f'begin:{name}'
        self.events.append({'time': start, 'event': self.pending_event})
        if command:
            command()
        reached = False
        for _ in range(round(duration / self.dt)):
            before_qpos, before_qvel = self.data.qpos.copy(), self.data.qvel.copy()
            self.c.update(self.dt)
            if not (np.array_equal(before_qpos, self.data.qpos) and np.array_equal(before_qvel, self.data.qvel)):
                raise RuntimeError('控制器在执行期修改了主 data 状态')
            self.state_guard_steps += 1
            mujoco.mj_step(self.model, self.data)
            # 证据中的接触、运动学与 qpos/time 同步，不使用前一子步碰撞结果。
            mujoco.mj_forward(self.model, self.data)
            self.record(name)
            if not np.isfinite(self.data.qpos).all() or self.records['tilt'][-1] > .65 or self.data.xpos[self.c.base, 2] < .28:
                raise RuntimeError(f'{name}: 仿真非有限或基座跌倒')
            if component and self.data.time - start >= minimum and self.c.at_target(component):
                reached = True
                break
        entry = {'name': name, 'start': start, 'end': float(self.data.time),
                 'at_target': reached if component else None,
                 'component': component, 'tcp': self.data.site_xpos[self.c.site].tolist(),
                 'handle': self.data.site_xpos[self.handle].tolist(),
                 'parcel': self.data.xpos[self.parcel].tolist(),
                 'jaw_forces': self.contacts()[0].tolist(),
                 'gripper': float(self.data.qpos[self.c.gqid]),
                 'ik_errors': [self.c.ik_position_error, self.c.ik_rotation_error],
                 'base': self.data.xpos[self.c.base].tolist(), 'yaw': self.c.yaw}
        self.phases.append(entry)
        print(json.dumps(entry, ensure_ascii=False), flush=True)
        self.events.append({'time': float(self.data.time), 'event': f'end:{name}',
                            'at_target': entry['at_target']})
        if component and not reached:
            self.result['errors'].append(f'{name}: {component} 未在有限时限内到位')
        return reached

    def execute(self):
        c = self.c
        identity = np.eye(3)
        handle = self.info['table_height'] + .025 + .16
        pick = np.array([.82, 0., handle + .001])
        lift = pick + [0, 0, .16]
        self.phase('stand', 3.)
        self.phase('unfold', 10., lambda: (c.gripper(-.8), c.set_arm_joints([0, -1.45, 2., 0, -.55, 0])), 'arm')
        self.phase('pregrasp_high', 9., lambda: c.arm_target([.68, 0, handle + .15], identity), 'arm')
        self.phase('pregrasp_low', 7., lambda: c.arm_target([.68, 0, pick[2]], identity), 'arm')
        self.phase('insert', 7., lambda: c.arm_target(pick, identity), 'arm', minimum=3.5)
        self.phase('close', 5., lambda: c.gripper(self.close_angle))
        self.phase('lift', 8., lambda: c.arm_target(lift, identity), 'arm', minimum=4.)
        self.phase('hold', 3.)
        held = np.asarray(self.records['phase']) == 'hold'
        jaw = np.asarray(self.records['jaw_forces'])[held]
        pos = np.asarray(self.records['parcel_pos'])[held]
        if not (np.mean(np.all(jaw > .05, axis=1)) > .8 and np.min(pos[:, 2]) > self.initial_parcel[2] + .10):
            self.result['errors'].append('抓持门禁失败：未满足连续双侧杆接触与至少10cm抬升，停止后续搬运')
            return
        if self.mode == 'mobile':
            c.hold_arm()
            self.phase('forward_loaded', 35., lambda: c.move_forward(.06), 'navigation', minimum=10.)
            self.phase('turn_loaded', 110., lambda: c.turn_to(np.deg2rad(30)), 'navigation', minimum=10.)
            self.phase('forward_turned_loaded', 30., lambda: c.move_forward(.04), 'navigation', minimum=10.)
            self.phase('hold_mobile', 3.)
            rotation = Rotation.from_euler('z', c.yaw).as_matrix()
            place = np.array([.83, .32, pick[2]])
        else:
            rotation = identity
            place = np.array([.82, .26, pick[2]])
        self.phase('transfer', 12., lambda: c.arm_target(place + [0, 0, .16], rotation), 'arm', minimum=3.)
        self.phase('place_lower', 9., lambda: c.arm_target(place, rotation), 'arm', minimum=4.)
        self.phase('release', 3., lambda: c.gripper(-1.3))
        clear = place - [0, 0, .020]
        self.phase('jaw_clear_down', 3., lambda: c.arm_target(clear, rotation), 'arm', minimum=2.)
        back = clear - rotation[:, 0] * .20
        self.phase('retreat', 7., lambda: c.arm_target(back, rotation), 'arm', minimum=5.)
        self.phase('final_support', 3.)
        self.result['place_target_xy'] = place[:2].tolist()

    def summarize(self):
        arrays = {key: np.asarray(value) for key, value in self.records.items()}
        phases = arrays['phase']
        metrics = {}
        for phase in dict.fromkeys(phases.tolist()):
            mask = phases == phase
            jaws = arrays['jaw_forces'][mask]
            relative = arrays['relative_handle'][mask]
            metrics[phase] = {
                'duration': float(mask.sum() * self.dt),
                'dual_contact_fraction': float(np.mean(np.all(jaws > .05, axis=1))),
                'jaw_force_min': jaws.min(axis=0).tolist(),
                'jaw_force_mean': jaws.mean(axis=0).tolist(),
                'parcel_min_lift': float(arrays['parcel_pos'][mask, 2].min() - self.initial_parcel[2]),
                'parcel_max_lift': float(arrays['parcel_pos'][mask, 2].max() - self.initial_parcel[2]),
                'relative_handle_span': float(np.linalg.norm(np.ptp(relative, axis=0))),
                'table_support_fraction': float(np.mean(arrays['table_force'][mask] > .05)),
                'table_force_mean': float(arrays['table_force'][mask].mean()),
                'hand_contact_fraction': float(np.mean(arrays['hand_force'][mask] > .05)),
                'cargo_max_speed': float(arrays['cargo_speed'][mask].max()),
                'max_tilt': float(arrays['tilt'][mask].max()),
                'base_start': arrays['base_pos'][mask][0].tolist(),
                'base_end': arrays['base_pos'][mask][-1].tolist(),
                'yaw_start': float(arrays['yaw'][mask][0]), 'yaw_end': float(arrays['yaw'][mask][-1]),
            }
        hold = metrics.get('hold', {})
        final = metrics.get('final_support', {})
        checks = {
            'original_model_unchanged': self.result['model_audit']['passed'],
            'world_rotation_jacobian': self.result['jacobian_audit']['passed'],
            'ctrl_only': all(self.result['control_audit']['state_arrays_unchanged'].values()) and self.result['control_audit']['only_owned_ctrl'],
            'standing_dual_jaw_hold': hold.get('dual_contact_fraction', 0) > .95,
            'standing_lift_10cm': hold.get('parcel_min_lift', 0) > .10,
            'standing_hold_slip_lt_15mm': hold.get('relative_handle_span', 1) < .015,
            'released_table_support': final.get('table_support_fraction', 0) > .95,
            'released_hand_clear': final.get('hand_contact_fraction', 1) == 0,
            'released_stable': final.get('cargo_max_speed', 1) < .03,
        }
        if self.mode == 'mobile':
            for name in ['forward_loaded', 'turn_loaded', 'forward_turned_loaded']:
                metric = metrics.get(name, {})
                checks[name + '_held'] = metric.get('dual_contact_fraction', 0) > .95 and metric.get('parcel_min_lift', 0) > .10
                checks[name + '_target'] = any(p['name'] == name and p['at_target'] for p in self.phases)
            turn = metrics.get('turn_loaded', {})
            checks['turn_30deg'] = abs(wrap(turn.get('yaw_end', -10) - np.deg2rad(30))) < .06
            if 'turn_loaded' in metrics:
                turn_mask = phases == 'turn_loaded'
                turn_xy = arrays['base_pos'][turn_mask, :2]
                metrics['turn_loaded']['pivot_final_drift'] = float(np.linalg.norm(turn_xy[-1] - turn_xy[0]))
                metrics['turn_loaded']['pivot_max_excursion'] = float(np.linalg.norm(turn_xy - turn_xy[0], axis=1).max())
                checks['turn_fixed_pivot_final_3cm'] = metrics['turn_loaded']['pivot_final_drift'] < .03
            if 'forward_loaded' in metrics:
                fwd = metrics['forward_loaded']
                diff = np.asarray(fwd['base_end'])[:2] - np.asarray(fwd['base_start'])[:2]
                direction = np.array([np.cos(fwd['yaw_start']), np.sin(fwd['yaw_start'])])
                fwd['actual_forward_m'] = float(diff @ direction)
                fwd['lateral_error_m'] = float(abs(np.cross(np.r_[direction, 0], np.r_[diff, 0])[2]))
                checks['forward_6cm_within_1cm'] = abs(fwd['actual_forward_m'] - .06) < .01
                checks['forward_lateral_lt_1cm'] = fwd['lateral_error_m'] < .01
            if 'forward_turned_loaded' in metrics:
                fwd = metrics['forward_turned_loaded']
                diff = np.asarray(fwd['base_end'])[:2] - np.asarray(fwd['base_start'])[:2]
                heading = float(np.arctan2(diff[1], diff[0]))
                fwd['motion_heading'] = heading
                fwd['heading_error'] = abs(wrap(heading - fwd['yaw_start']))
                fwd['actual_distance'] = float(np.linalg.norm(diff))
                checks['turned_forward_aligned_with_yaw'] = fwd['heading_error'] < .10
                checks['turned_forward_4cm_within_1cm'] = abs(fwd['actual_distance'] - .04) < .01
        if 'final_support' in metrics:
            hand_geoms = np.flatnonzero(np.isin(self.model.geom_bodyid, [self.fixed, self.moving]) &
                                        (self.model.geom_contype != 0))
            parcel_geoms = np.flatnonzero(self.model.geom_bodyid == self.parcel)
            clearance = min(mujoco.mj_geomDistance(self.model, self.data, int(a), int(b), 1., None)
                            for a in hand_geoms for b in parcel_geoms)
            self.result['final_hand_cargo_clearance_m'] = float(clearance)
            checks['released_geometric_clearance_2cm'] = clearance > .02
            signs = np.array([[a, b, c] for a in [-1, 1] for b in [-1, 1] for c in [-1, 1]])
            corners = (signs * self.model.geom_size[self.box]) @ self.data.geom_xmat[self.box].reshape(3, 3).T + self.data.geom_xpos[self.box]
            table_center = self.model.geom_pos[self.table, :2]
            table_size = self.model.geom_size[self.table, :2]
            checks['box_footprint_inside_table'] = bool(np.all(np.abs(corners[:, :2] - table_center) < table_size))
            checks['table_carries_full_weight'] = abs(final['table_force_mean'] - self.info['package_mass'] * 9.81) < .1
        if len(arrays['time']):
            max_rates = np.max(np.abs(np.diff(arrays['ctrl'][:, self.c.aids], axis=0)), axis=0) / self.dt
            self.result['arm_ctrl_max_rate_rad_s'] = max_rates.tolist()
            checks['arm_ctrl_rate_limited'] = bool(np.max(max_rates) <= .60001)
            checks['finite_trajectory'] = bool(np.isfinite(arrays['qpos']).all() and np.isfinite(arrays['qvel']).all())
        self.result.update(checks=checks, passed=all(checks.values()) and not self.result['errors'],
                           phase_metrics=metrics, phases=self.phases, events=self.events,
                           navigation_events=self.c.navigation_events,
                           simulation_seconds=float(self.data.time),
                           runtime_qpos_qvel_guard_steps=self.state_guard_steps,
                           warning_counts=self.data.warning.number.tolist(),
                           trajectory_sample_period=self.dt,
                           contact_evidence='每个物理子步 mj_forward 后，同一时刻原固定腕/活动指与同一 parcel_bar 法向力；桌面仅 parcel_box/table_top')
        np.savez_compressed(self.out / 'trajectory.npz', **arrays)
        (self.out / 'result.json').write_text(json.dumps(self.result, indent=2, ensure_ascii=False))
        (self.out / 'events.json').write_text(json.dumps(self.events, indent=2, ensure_ascii=False))
        return self.result


def hashes_after():
    before_file = OUTPUT / 'source_hashes_before.json'
    if not before_file.exists():
        return {}
    before = json.loads(before_file.read_text())
    after = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None for p in before}
    changed = [p for p in before if before[p] != after[p]]
    result = {'before': before, 'after': after, 'changed': changed, 'all_unchanged': not changed}
    (OUTPUT / 'source_hash_audit.json').write_text(json.dumps(result, indent=2))
    return {'all_unchanged': not changed, 'changed': changed, 'files_checked': len(before)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--mode', choices=['stand', 'mobile'], default='stand')
    parser.add_argument('--rod-radius', type=float, default=.012)
    parser.add_argument('--mass', type=float, default=.20)
    parser.add_argument('--close-angle', type=float, default=-.12)
    args = parser.parse_args()
    if not args.attempt.replace('_', '').replace('-', '').isalnum():
        parser.error('attempt 只能含字母数字、下划线与连字符')
    out = OUTPUT / args.attempt
    if out.exists():
        parser.error('保留每次失败证据：attempt 目录必须尚不存在')
    started = time.monotonic()
    trial = Trial(out, args.mode, args.rod_radius, args.mass, args.close_angle)
    for name in ['spot_mobile_controller.py', 'test_spot_mobile_controller.py']:
        (out / name).write_bytes((HERE / name).read_bytes())
    try:
        trial.execute()
    except Exception:
        trial.result['errors'].append(traceback.format_exc())
    finally:
        trial.result['wall_seconds'] = time.monotonic() - started
        trial.result['source_hash_audit'] = hashes_after()
        result = trial.summarize()
        print(json.dumps({'attempt': args.attempt, 'passed': result['passed'],
                          'checks': result['checks'], 'errors': result['errors']}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
