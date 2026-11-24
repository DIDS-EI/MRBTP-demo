"""自由基座四足慢爬：实际状态只读，IK 使用独立 MjData，输出仅本机 ctrl。"""
from pathlib import Path
import copy
import math
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

ASSET_ROOT = Path.home() / 'mywork/mjlab_demo/franka_demos/assets/mujoco_menagerie'
MODEL_PATHS = {'go2': ASSET_ROOT / 'unitree_go2/go2.xml',
               'spot': ASSET_ROOT / 'boston_dynamics_spot/spot_arm.xml'}
HOME_LEGS = {'go2': np.tile([0., .9, -1.8], 4),
             'spot': np.tile([0., 1.04, -1.8], 4)}
ARM_HOME = np.array([0., -3.14, 3.06, 0., 0., 0., 0.])


def _section(root, name):
    elem = root.find(name)
    return elem if elem is not None else ET.SubElement(root, name)


def append_legged(root, kind, prefix, pos, yaw=0., *, tray=True, model_path=None):
    """合并原模型；pos 是原自由根 body 世界坐标，不增加基座约束。

    原惯量/关节/碰撞/执行器保持不变。只移除 keyframe，限定默认类作用域，
    绝对化资产，添加前缀、足端 site 和可选背部托盘。返回根 body 名等信息。
    """
    if kind not in MODEL_PATHS:
        raise ValueError(kind)
    path = Path(model_path or MODEL_PATHS[kind]).expanduser().resolve()
    src = ET.parse(path).getroot()
    compiler = src.find('compiler')
    meshdir = path.parent / compiler.get('meshdir', '')
    texturedir = path.parent / compiler.get('texturedir', '')
    src.remove(compiler)
    for keyframe in list(src.findall('keyframe')):
        src.remove(keyframe)
    for asset in src.findall('./asset/*'):
        if 'file' in asset.attrib:
            if 'name' not in asset.attrib:
                asset.set('name', Path(asset.get('file')).stem)
            directory = texturedir if asset.tag == 'texture' else meshdir
            asset.set('file', str((directory / asset.get('file')).resolve()))
    root_body = src.find('./worldbody/body')
    root_body.set('pos', ' '.join(map(str, pos)))
    root_body.set('quat', f'{math.cos(yaw / 2)} 0 0 {math.sin(yaw / 2)}')
    free = root_body.find('freejoint')
    if not free.get('name'):
        free.set('name', 'freejoint')
    foot_labels = ['FL', 'FR', 'RL', 'RR'] if kind == 'go2' else ['FL', 'FR', 'HL', 'HR']
    foot_pos = '-0.002 0 -0.213' if kind == 'go2' else '0 0 -0.3365'
    for body in root_body.iter('body'):
        for geom in body.findall('geom'):
            if geom.get('name') in foot_labels:
                ET.SubElement(body, 'site', name=geom.get('name') + '_foot',
                              pos=geom.get('pos', foot_pos), size='.008', rgba='0 1 0 1')
    if tray:
        # 独立固定子 body 的惯量，不重算/替换原躯干惯量。
        z = .075 if kind == 'go2' else .12
        traybody = ET.SubElement(root_body, 'body', name='tray', pos=f'-.07 0 {z}')
        ET.SubElement(traybody, 'geom', name='tray_plate', type='box', size='.10 .09 .006',
                      mass='.08', friction='0.9 .02 .01', rgba='.25 .35 .45 1')
        ET.SubElement(traybody, 'site', name='tray_top', pos='0 0 .006', size='.004')
    references = {'joint', 'joint1', 'joint2', 'body', 'body1', 'body2', 'geom', 'geom1',
                  'geom2', 'site', 'site1', 'site2', 'mesh', 'material', 'texture', 'target',
                  'tendon', 'actuator', 'objname', 'class', 'childclass'}
    for elem in src.iter():
        for key in list(elem.attrib):
            if key == 'name' or key in references:
                elem.set(key, prefix + elem.get(key))
    for tag in ['default', 'asset', 'worldbody', 'contact', 'equality', 'tendon', 'actuator', 'sensor']:
        part = src.find(tag)
        if part is not None:
            destination = _section(root, tag)
            for child in part:
                destination.append(copy.deepcopy(child))
    return {'body': prefix + ('base' if kind == 'go2' else 'body'),
            'freejoint': prefix + 'freejoint', 'source': str(path),
            'home_z': .27 if kind == 'go2' else .46,
            'feet': [prefix + label for label in foot_labels]}


def _yaw_matrix(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, -s, 0.], [s, c, 0.], [0., 0., 1.]])


def _smooth(t):
    t = float(np.clip(t, 0., 1.))
    return t * t * t * (10. + t * (-15. + 6. * t))


def _inside_triangle(point, triangle, margin):
    center = triangle.mean(axis=0)
    point = point.copy()
    for _ in range(12):
        for a, b in zip(triangle, np.roll(triangle, -1, axis=0)):
            edge = b - a
            normal = np.array([-edge[1], edge[0]])
            normal /= max(np.linalg.norm(normal), 1e-9)
            if np.dot(normal, center - a) < 0:
                normal *= -1
            point += max(0., margin - np.dot(normal, point - a)) * normal
    return point


class LeggedController:
    def __init__(self, model, data, prefix, kind='go2', terrain=None):
        self.model, self.prefix, self.kind = model, prefix, kind
        self.terrain = terrain
        self.base = self._id(mujoco.mjtObj.mjOBJ_BODY, 'base' if kind == 'go2' else 'body')
        self.free = int(model.body_jntadr[self.base])
        if model.jnt_type[self.free] != mujoco.mjtJoint.mjJNT_FREE:
            raise ValueError('要求原始自由基座')
        self.qa, self.va = int(model.jnt_qposadr[self.free]), int(model.jnt_dofadr[self.free])
        labels = ['FL', 'FR', 'RL', 'RR'] if kind == 'go2' else ['FL', 'FR', 'HL', 'HR']
        names = ([f'{leg}_{joint}_joint' for leg in labels for joint in ['hip', 'thigh', 'calf']]
                 if kind == 'go2' else
                 [f'{leg.lower()}_{joint}' for leg in labels for joint in ['hx', 'hy', 'kn']])
        self.joints = np.array([self._id(mujoco.mjtObj.mjOBJ_JOINT, name) for name in names])
        self.qids = model.jnt_qposadr[self.joints].copy()
        self.vids = model.jnt_dofadr[self.joints].copy()
        self.aids = np.array([int(np.flatnonzero(model.actuator_trnid[:, 0] == j)[0]) for j in self.joints])
        self.feet = np.array([self._id(mujoco.mjtObj.mjOBJ_GEOM, leg) for leg in labels])
        self.radius = model.geom_size[self.feet, 0].copy()
        self.arm_aids, self.arm_qids, self.arm_vids = [], [], []
        for name in ['arm_sh0', 'arm_sh1', 'arm_el0', 'arm_el1', 'arm_wr0', 'arm_wr1', 'arm_f1x']:
            j = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, prefix + name)
            if j >= 0:
                self.arm_qids.append(int(model.jnt_qposadr[j]))
                self.arm_vids.append(int(model.jnt_dofadr[j]))
                self.arm_aids.append(int(np.flatnonzero(model.actuator_trnid[:, 0] == j)[0]))
        self.scratch = mujoco.MjData(model)
        self.jp, self.jr = np.zeros((3, model.nv)), np.zeros((3, model.nv))
        self.mass = float(model.body_subtreemass[self.base]) + .05
        self.height = .27 if kind == 'go2' else .46
        self.step_length = .055 if kind == 'go2' else .075
        self.shift_time, self.swing_time, self.land_time = 1.0, .8, .25
        self.clearance = .055 if kind == 'go2' else .085
        self.margin = .028 if kind == 'go2' else .038
        self.order = [2, 0, 3, 1]
        self.reset(data)

    def _id(self, kind, name):
        index = mujoco.mj_name2id(self.model, kind, self.prefix + name)
        if index < 0:
            raise ValueError(f'缺少模型对象 {self.prefix + name}')
        return index

    def _ground(self, xy):
        if self.terrain is None:
            return 0.
        if callable(self.terrain):
            return float(self.terrain(float(xy[0]), float(xy[1])))
        height = float(self.terrain.get('ground_z', 0.))
        for box in self.terrain.get('boxes', []):
            if box['x0'] <= xy[0] <= box['x1'] and box.get('y0', -1e6) <= xy[1] <= box.get('y1', 1e6):
                height = max(height, float(box['height']))
        return height

    def reset(self, data):
        """只读取实际状态，重置控制器目标/缓存；不初始化仿真状态。"""
        self.target = data.xpos[self.base, :2].copy()
        r = data.xmat[self.base].reshape(3, 3)
        self.yaw = math.atan2(r[1, 0], r[0, 0])
        self.ref = data.xpos[self.base].copy()
        self.ref[2] = self.height + self._ground(self.ref[:2])
        self.anchors = data.geom_xpos[self.feet].copy()
        self.anchors[:, 2] = [self._ground(p[:2]) + radius - .001 for p, radius in zip(self.anchors, self.radius)]
        self.nominal = (data.geom_xpos[self.feet] - data.xpos[self.base]) @ r
        self.nominal[:, 2] = 0.
        self.cycle_center = self.ref[:2].copy()
        self.phase, self.phase_t, self.leg_index = 'stand', 0., 0
        self.active = False
        self.qdes = data.qpos[self.qids].copy()
        self.qdes_vel = np.zeros(12)
        self.ik_clock = 1.
        self.feet_des = self.anchors.copy()
        self.force_des = np.zeros((4, 3))
        self.last_tau = np.zeros(12)
        self.steps = 0

    def command(self, target_xy, yaw=0.):
        target = np.asarray(target_xy, dtype=float)
        if target.shape != (2,) or not np.isfinite(target).all() or not np.isfinite(yaw):
            raise ValueError('target_xy 必须是有限二维世界坐标')
        self.target = target.copy()
        self.yaw = float(yaw)
        self.active = True

    def _begin_shift(self, data):
        if self.leg_index == 0:
            diff = self.target - self.cycle_center
            distance = np.linalg.norm(diff)
            self.cycle_center += diff * min(1., self.step_length / max(distance, 1e-9))
        self.swing_leg = self.order[self.leg_index]
        support = [i for i in range(4) if i != self.swing_leg]
        offset = data.subtree_com[self.base, :2] - data.xpos[self.base, :2]
        com = _inside_triangle(self.cycle_center + offset, self.anchors[support, :2], self.margin)
        self.ref_start = self.ref.copy()
        self.ref_end = self.ref.copy()
        self.ref_end[:2] = com - offset
        self.ref_end[2] = self.height + .25 * sum(self._ground(p[:2]) for p in self.anchors)
        self.swing_start = self.anchors[self.swing_leg].copy()
        self.swing_end = np.zeros(3)
        self.swing_end[:2] = self.cycle_center + (_yaw_matrix(self.yaw) @ self.nominal[self.swing_leg])[:2]
        if isinstance(self.terrain, dict):
            for box in self.terrain.get('boxes', []):
                pad = self.radius[self.swing_leg] + .008
                x, y = self.swing_end[:2]
                if (box.get('y0', -1e6) - pad < y < box.get('y1', 1e6) + pad and
                        box['x0'] - pad < x < box['x1'] + pad):
                    candidates = [box['x0'] - pad, box['x1'] + pad]
                    if box['x1'] - box['x0'] > 2 * pad:
                        candidates.append(float(np.clip(x, box['x0'] + pad, box['x1'] - pad)))
                    self.swing_end[0] = min(candidates, key=lambda value: abs(value - x))
        self.swing_end[2] = self._ground(self.swing_end[:2]) + self.radius[self.swing_leg] - .001
        # 沿足端轨迹采样地形，抬脚高度覆盖低路障而非穿透。
        heights = [self._ground((1 - t) * self.swing_start[:2] + t * self.swing_end[:2])
                   for t in np.linspace(0, 1, 21)]
        self.swing_peak = max(max(heights) + self.radius[self.swing_leg] + self.clearance,
                              self.swing_start[2] + self.clearance, self.swing_end[2] + self.clearance)
        self.phase, self.phase_t = 'shift', 0.

    def _plan(self, data, dt):
        self.phase_t += dt
        self.feet_des = self.anchors.copy()
        if self.phase == 'stand':
            if self.active:
                if (np.linalg.norm(self.target - self.ref[:2]) > .006 or
                        abs(self._yaw_error(data)) > .03):
                    self._begin_shift(data)
                else:
                    self.ref[:2] = self.target
                    self.active = False
        elif self.phase == 'shift':
            self.ref = self.ref_start + _smooth(self.phase_t / self.shift_time) * (self.ref_end - self.ref_start)
            if self.phase_t >= self.shift_time:
                self.phase, self.phase_t = 'swing', 0.
        elif self.phase == 'swing':
            t = self.phase_t / self.swing_time
            p = self.swing_start + _smooth(t) * (self.swing_end - self.swing_start)
            p[2] = ((1 - _smooth(2 * t)) * self.swing_start[2] + _smooth(2 * t) * self.swing_peak
                    if t < .5 else
                    (1 - _smooth(2 * t - 1)) * self.swing_peak + _smooth(2 * t - 1) * self.swing_end[2])
            self.feet_des[self.swing_leg] = p
            if t >= 1.:
                self.anchors[self.swing_leg] = self.swing_end
                self.phase, self.phase_t = 'land', 0.
                self.steps += 1
        elif self.phase == 'land':
            if self.phase_t >= self.land_time:
                self.leg_index = (self.leg_index + 1) % 4
                if self.leg_index == 0 and np.linalg.norm(self.target - self.cycle_center) < .001:
                    self.ref_start = self.ref.copy()
                    self.ref_end = np.r_[self.target, self.height + self._ground(self.target)]
                    self.phase, self.phase_t = 'settle', 0.
                else:
                    self._begin_shift(data)
        elif self.phase == 'settle':
            self.ref = self.ref_start + _smooth(self.phase_t / 1.5) * (self.ref_end - self.ref_start)
            if self.phase_t >= 1.5:
                self.phase, self.active = 'stand', False

    def _ik(self, data):
        m, d = self.model, self.scratch
        d.qpos[:] = data.qpos
        d.qpos[self.qa:self.qa + 3] = self.ref
        d.qpos[self.qa + 3:self.qa + 7] = [math.cos(self.yaw / 2), 0, 0, math.sin(self.yaw / 2)]
        d.qpos[self.qids] = self.qdes
        for _ in range(7):
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            errors = self.feet_des - d.geom_xpos[self.feet]
            if np.max(np.abs(errors)) < 2e-5:
                break
            for leg, geom in enumerate(self.feet):
                ids = slice(3 * leg, 3 * leg + 3)
                mujoco.mj_jacGeom(m, d, self.jp, self.jr, int(geom))
                jac = self.jp[:, self.vids[ids]]
                dq = jac.T @ np.linalg.solve(jac @ jac.T + np.eye(3) * 1e-6, errors[leg])
                q = d.qpos[self.qids[ids]] + np.clip(dq, -.12, .12)
                ranges = m.jnt_range[self.joints[ids]]
                d.qpos[self.qids[ids]] = np.clip(q, ranges[:, 0] + .005, ranges[:, 1] - .005)
        new = d.qpos[self.qids].copy()
        self.qdes_vel = np.clip((new - self.qdes) / self.ik_clock, -4., 4.)
        self.qdes = new
        self.ik_clock = 0.

    def _yaw_error(self, data):
        r = data.xmat[self.base].reshape(3, 3)
        angle = self.yaw - math.atan2(r[1, 0], r[0, 0])
        return math.atan2(math.sin(angle), math.cos(angle))

    def update(self, data, dt=.002):
        if not np.isfinite(dt) or dt <= 0:
            raise ValueError('dt 必须为正')
        self._plan(data, dt)
        self.ik_clock += dt
        if self.ik_clock >= .01:
            self._ik(data)
        m = self.model
        r = data.xmat[self.base].reshape(3, 3)
        velocity = data.qvel[self.va:self.va + 3]
        omega = r @ data.qvel[self.va + 3:self.va + 6]
        acceleration = 35. * (self.ref - data.xpos[self.base]) - 10. * velocity
        force = self.mass * (np.clip(acceleration, -3., 3.) + np.array([0., 0., 9.81]))
        desired_r = _yaw_matrix(self.yaw)
        orientation_error = .5 * sum((np.cross(r[:, i], desired_r[:, i]) for i in range(3)), np.zeros(3))
        torque = self.mass * (5. * orientation_error - 1.2 * omega)
        support = [i for i in range(4) if not (self.phase == 'swing' and i == self.swing_leg)]
        blocks = []
        for i in support:
            p = data.geom_xpos[self.feet[i]] - data.subtree_com[self.base]
            cross = np.array([[0., -p[2], p[1]], [p[2], 0., -p[0]], [-p[1], p[0], 0.]])
            blocks.append(np.vstack((np.eye(3), cross)))
        allocation = np.concatenate(blocks, axis=1)
        wrench = np.r_[force, torque]
        forces = allocation.T @ np.linalg.solve(allocation @ allocation.T + np.eye(6) * 1e-5, wrench)
        self.force_des[:] = 0.
        for i, f in zip(support, forces.reshape(-1, 3)):
            f[2] = np.clip(f[2], 0., self.mass * 9.81)
            f[:2] = np.clip(f[:2], -.65 * f[2], .65 * f[2])
            self.force_des[i] = f
        tau = data.qfrc_bias[self.vids].copy()
        for leg, geom in enumerate(self.feet):
            ids = slice(3 * leg, 3 * leg + 3)
            mujoco.mj_jacGeom(m, data, self.jp, self.jr, int(geom))
            tau[ids] -= self.jp[:, self.vids[ids]].T @ self.force_des[leg]
        if self.kind == 'go2':
            tau += 100. * (self.qdes - data.qpos[self.qids]) + 5. * (self.qdes_vel - data.qvel[self.vids])
            controls = tau / m.actuator_gear[self.aids, 0]
        else:
            controls = self.qdes + (tau + 40. * self.qdes_vel) / 500.
        self.last_tau = tau.copy()
        ranges = m.actuator_ctrlrange[self.aids]
        data.ctrl[self.aids] = np.clip(controls, ranges[:, 0], ranges[:, 1])
        if self.arm_aids:
            data.ctrl[self.arm_aids] = ARM_HOME + data.qfrc_bias[self.arm_vids] / 500.

    def at_target(self, data):
        r = data.xmat[self.base].reshape(3, 3)
        tilt = math.acos(np.clip(r[2, 2], -1., 1.))
        return bool(self.phase == 'stand' and not self.active and
                    np.linalg.norm(data.xpos[self.base, :2] - self.target) < .03 and
                    abs(self._yaw_error(data)) < .06 and tilt < .1 and
                    abs(data.xpos[self.base, 2] - self.ref[2]) < .05 and
                    np.linalg.norm(data.qvel[self.va:self.va + 3]) < .025 and
                    np.linalg.norm(data.qvel[self.va + 3:self.va + 6]) < .08)

    def state(self, data):
        r = data.xmat[self.base].reshape(3, 3)
        normals = np.zeros(4)
        counts = np.zeros(4, dtype=int)
        for contact_id in range(data.ncon):
            contact = data.contact[contact_id]
            for i, geom in enumerate(self.feet):
                other = int(contact.geom2 if contact.geom1 == geom else contact.geom1)
                if (contact.geom1 == geom or contact.geom2 == geom) and self.model.body_rootid[self.model.geom_bodyid[other]] != self.base:
                    f = np.zeros(6)
                    mujoco.mj_contactForce(self.model, data, contact_id, f)
                    normals[i] += max(0., f[0])
                    counts[i] += int(f[0] > .1)
        return {'kind': self.kind, 'phase': self.phase, 'steps': self.steps,
                'base_pos': data.xpos[self.base].tolist(),
                'base_velocity': data.qvel[self.va:self.va + 6].tolist(),
                'roll_pitch_yaw': [math.atan2(r[2, 1], r[2, 2]), math.asin(np.clip(-r[2, 0], -1., 1.)), math.atan2(r[1, 0], r[0, 0])],
                'target_xy': self.target.tolist(), 'error_xy': float(np.linalg.norm(data.xpos[self.base, :2] - self.target)),
                'reference': self.ref.tolist(), 'foot_positions': data.geom_xpos[self.feet].tolist(),
                'foot_contacts': counts.tolist(), 'foot_normal_forces': normals.tolist(),
                'desired_forces': self.force_des.tolist(), 'ctrl': data.ctrl[self.aids].tolist(),
                'joint_positions': data.qpos[self.qids].tolist(),
                'joint_velocities': data.qvel[self.vids].tolist(), 'joint_targets': self.qdes.tolist(),
                'qpos_finite': bool(np.isfinite(data.qpos).all()), 'at_target': self.at_target(data)}
