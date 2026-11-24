"""原装 Spot 臂狗：六维臂 IK、单铰链夹爪、先转向后前进的慢爬控制。"""
from pathlib import Path
import hashlib
import json
import math
import sys
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

EXPERIMENT = Path(__file__).resolve().parents[1]
if str(EXPERIMENT) not in sys.path:
    sys.path.insert(0, str(EXPERIMENT))
from baseline.backends.mujoco_hetero.legged import (  # noqa: E402
    ARM_HOME, HOME_LEGS, MODEL_PATHS, LeggedController, append_legged,
)

ARM_NAMES = ['sh0', 'sh1', 'el0', 'el1', 'wr0', 'wr1']
# 源 OBJ 凸包在 x=.185,y=0 处的固定颚上表面为 -.03583345463。
# 以首轮半径 .012 的横杆中心作为标定 TCP；保留 1 mm 接近净空。
TCP_LOCAL = np.array([.185, 0., -.03583345463 + .012 + .001])


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def add_gripper_tcp(root):
    """只添加无质量 site；可在主场景 append_legged(...,tray=False) 后调用。"""
    wrist = root.find(".//body[@name='spot_arm_link_wr1']")
    if wrist is None:
        raise ValueError('场景缺少原装 spot_arm_link_wr1')
    if root.find(".//site[@name='spot_gripper_tcp']") is None:
        ET.SubElement(wrist, 'site', name='spot_gripper_tcp',
                      pos=' '.join(map(str, TCP_LOCAL)), size='.004', rgba='0 1 0 1')
    return TCP_LOCAL.copy()


def build_scene(out, *, rod_radius=.012, package_mass=.20, table_height=.50,
                package_xy=(.82, 0.), timestep=.002):
    """创建独立平面/桌/原装臂狗/自由提杆包裹，返回可序列化场景信息。"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if not .004 <= rod_radius <= .025 or package_mass <= 0:
        raise ValueError('要求正质量及 4–25 mm 杆半径')
    root = ET.Element('mujoco', model='spot_original_arm_calibration')
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    ET.SubElement(root, 'option', timestep=str(timestep), integrator='implicitfast',
                  cone='elliptic', impratio='100', iterations='80')
    visual = ET.SubElement(root, 'visual')
    ET.SubElement(visual, 'global', offwidth='1280', offheight='720')
    world = ET.SubElement(root, 'worldbody')
    ET.SubElement(world, 'light', pos='1 -2 4', dir='0 0 -1', diffuse='.8 .8 .8')
    ET.SubElement(world, 'geom', name='floor', type='plane', size='4 4 .05',
                  friction='.9 .02 .01', rgba='.78 .80 .82 1')
    ET.SubElement(world, 'geom', name='table_top', type='box',
                  pos=f'.86 .13 {table_height - .025}', size='.25 .40 .025',
                  friction='.8 .02 .01', rgba='.42 .28 .15 1')
    for x in [.64, 1.08]:
        for y in [-.24, .50]:
            ET.SubElement(world, 'geom', type='box',
                          pos=f'{x} {y} {(table_height - .05) / 2}',
                          size=f'.018 .018 {(table_height - .05) / 2}', rgba='.3 .3 .3 1')
    info = append_legged(root, 'spot', 'spot_', [0, 0, .46], tray=False)
    robot = root.find(".//body[@name='spot_body']")
    before = hashlib.sha256(ET.tostring(robot)).hexdigest()
    add_gripper_tcp(root)
    parcel = ET.SubElement(world, 'body', name='parcel',
                           pos=f'{package_xy[0]} {package_xy[1]} {table_height + .025}')
    ET.SubElement(parcel, 'freejoint', name='parcel_free')
    ET.SubElement(parcel, 'geom', name='parcel_box', type='box', size='.045 .105 .025',
                  mass=str(package_mass * .8), friction='.8 .02 .001', rgba='.65 .37 .14 1')
    ET.SubElement(parcel, 'geom', name='parcel_bar', type='capsule',
                  fromto='0 -.105 .16 0 .105 .16', size=str(rod_radius),
                  mass=str(package_mass * .1), friction='.8 .02 .001', rgba='.22 .25 .28 1')
    for side, y in [('left', -.092), ('right', .092)]:
        ET.SubElement(parcel, 'geom', name=f'parcel_{side}_stem', type='capsule',
                      fromto=f'0 {y} .025 0 {y} .16', size='.0045',
                      mass=str(package_mass * .05), friction='.8 .02 .001', rgba='.22 .25 .28 1')
    ET.SubElement(parcel, 'site', name='parcel_handle', pos='0 0 .16', size='.003')
    path = out / 'scene.xml'
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding='unicode')
    info.update(scene=str(path), tcp_local=TCP_LOCAL.tolist(), rod_radius=rod_radius,
                package_mass=package_mass, package_xy=list(package_xy),
                table_height=table_height, timestep=timestep,
                robot_tree_sha_before_site=before,
                source_sha256=hashlib.sha256(Path(info['source']).read_bytes()).hexdigest(),
                modifications=['原模型加名前缀、资产绝对路径和足端 site（append_legged）',
                               '固定腕新增无质量 TCP site；原臂手几何、惯量、关节和执行器不改'],
                assistance={'weld': False, 'adhesion': False, 'cargo_gravcomp': False,
                            'collision_removal': False, 'runtime_state_write': False})
    (out / 'scene_manifest.json').write_text(json.dumps(info, indent=2, ensure_ascii=False))
    return info


def reset_scene(model, data):
    """仅用于仿真开始的初始化；任务执行期间不得再次调用。"""
    mujoco.mj_resetData(model, data)
    leg_names = [f'spot_{leg}_{j}' for leg in ['fl', 'fr', 'hl', 'hr']
                 for j in ['hx', 'hy', 'kn']]
    names = leg_names + [f'spot_arm_{j}' for j in ARM_NAMES + ['f1x']]
    for name, value in zip(names, np.r_[HOME_LEGS['spot'], ARM_HOME]):
        joint = model.joint(name).id
        data.qpos[model.jnt_qposadr[joint]] = value
        data.ctrl[model.actuator(name).id] = value
    mujoco.mj_forward(model, data)


class SpotMobileController:
    """update 每物理子步调用；唯一执行输出是本机 data.ctrl。"""

    def __init__(self, model, data):
        self.model, self.data = model, data
        self.gait = LeggedController(model, data, 'spot_', 'spot')
        self.gait.arm_aids = []
        self.gait.step_length = .045
        self.gait.clearance = .05
        self.base = model.body('spot_body').id
        self.site = model.site('spot_gripper_tcp').id
        self.joints = np.array([model.joint(f'spot_arm_{n}').id for n in ARM_NAMES])
        self.qids = model.jnt_qposadr[self.joints].copy()
        self.vids = model.jnt_dofadr[self.joints].copy()
        self.aids = np.array([model.actuator(f'spot_arm_{n}').id for n in ARM_NAMES])
        self.gjoint = model.joint('spot_arm_f1x').id
        self.gqid = model.jnt_qposadr[self.gjoint]
        self.gaid = model.actuator('spot_arm_f1x').id
        self.ranges = model.jnt_range[self.joints].copy()
        self.kp = model.actuator_gainprm[self.aids, 0].copy()
        self.scratch = mujoco.MjData(model)
        self.gravity = mujoco.MjData(model)
        self.jp, self.jr = np.zeros((3, model.nv)), np.zeros((3, model.nv))
        self.qgoal = data.qpos[self.qids].copy()
        self.qcommand = self.qgoal.copy()
        self.last_arm_ctrl = data.ctrl[self.aids].copy()
        self.ggoal = self.gcommand = float(data.qpos[self.gqid])
        self.arm_mode = 'joints'
        self.target_xyz = data.site_xpos[self.site].copy()
        self.target_rotation = data.site_xmat[self.site].reshape(3, 3).copy()
        self.ref_xyz, self.ref_rotation = self.target_xyz.copy(), self.target_rotation.copy()
        self.arm_clock = 1.
        self.gravity_offset = np.zeros(6)
        self.ik_position_error = self.ik_rotation_error = 0.
        self.nav_mode, self.nav_phase = 'idle', 'idle'
        self.path, self.path_index = [], 0
        self.final_yaw = self.yaw
        self.nav_goal = data.xpos[self.base, :2].copy()
        self.segment_active = False
        self.turn_anchor = None
        self.navigation_events = []

    @property
    def yaw(self):
        r = self.data.xmat[self.base].reshape(3, 3)
        return math.atan2(r[1, 0], r[0, 0])

    @property
    def component(self):
        return {'arm': self.at_target('arm'), 'gripper': self.at_target('gripper'),
                'navigation': self.at_target('navigation'), 'nav_phase': self.nav_phase,
                'gait_phase': self.gait.phase}

    def arm_target(self, world_xyz, rotation):
        p, r = np.asarray(world_xyz, float), np.asarray(rotation, float)
        if p.shape != (3,) or r.shape != (3, 3) or not np.isfinite(p).all() or not np.isfinite(r).all():
            raise ValueError('arm_target 要求有限 xyz 和世界系 3×3 旋转矩阵')
        if not np.allclose(r.T @ r, np.eye(3), atol=1e-5) or np.linalg.det(r) < .999:
            raise ValueError('rotation 必须为 SO(3)')
        if self.arm_mode != 'cartesian':
            self.ref_xyz = self.data.site_xpos[self.site].copy()
            self.ref_rotation = self.data.site_xmat[self.site].reshape(3, 3).copy()
        self.arm_mode = 'cartesian'
        self.target_xyz, self.target_rotation = p.copy(), r.copy()

    def set_arm_joints(self, values):
        q = np.asarray(values, float)
        if q.shape != (6,) or not np.isfinite(q).all():
            raise ValueError('要求六个有限臂关节角')
        if np.any(q < self.ranges[:, 0]) or np.any(q > self.ranges[:, 1]):
            raise ValueError('臂关节角超出原模型范围')
        self.qgoal = q.copy()
        self.arm_mode = 'joints'

    def hold_arm(self):
        self.set_arm_joints(self.data.qpos[self.qids].copy())

    def gripper(self, angle):
        if not np.isfinite(angle) or not -1.57 <= angle <= 0:
            raise ValueError('夹爪范围 [-1.57,0]；负角张开，0 闭合')
        self.ggoal = float(angle)

    def navigate(self, path, final_yaw=None):
        points = np.asarray(path, float)
        if points.ndim != 2 or points.shape[1] != 2 or len(points) == 0 or not np.isfinite(points).all():
            raise ValueError('path 要求非空的世界 xy 路径')
        if final_yaw is not None and not np.isfinite(final_yaw):
            raise ValueError('final_yaw 必须有限')
        self.path, self.path_index = [p.copy() for p in points], 0
        self.nav_goal = points[-1].copy()
        self.final_yaw = None if final_yaw is None else wrap(final_yaw)
        self.nav_mode, self.nav_phase = 'path', 'turn'
        self.segment_active = False
        self.turn_anchor = None

    def turn_to(self, yaw):
        if not np.isfinite(yaw):
            raise ValueError('yaw 必须有限')
        self.nav_goal = self.data.xpos[self.base, :2].copy()
        self.final_yaw = wrap(yaw)
        self.nav_mode, self.nav_phase = 'turn', 'turn'
        self.segment_active = False
        self.turn_anchor = self.nav_goal.copy()

    def move_forward(self, distance):
        if not np.isfinite(distance) or distance < 0:
            raise ValueError('distance 必须非负；本接口只做面向前进')
        goal = self.data.xpos[self.base, :2] + distance * np.array([math.cos(self.yaw), math.sin(self.yaw)])
        self.navigate([goal], final_yaw=self.yaw)

    def _nav_update(self):
        if self.nav_mode == 'idle':
            return
        if self.segment_active:
            if not self.gait.at_target(self.data):
                if self.gait.phase == 'stand' and not self.gait.active:
                    self.gait.command(self.gait.target, self.gait.yaw)
                return
            self.segment_active = False
        p = self.data.xpos[self.base, :2].copy()
        if self.nav_mode == 'path':
            while self.path_index < len(self.path) and np.linalg.norm(self.path[self.path_index] - p) < .008:
                self.path_index += 1
            if self.path_index < len(self.path):
                delta = self.path[self.path_index] - p
                heading = math.atan2(delta[1], delta[0])
                error = wrap(heading - self.yaw)
                if abs(error) > .055:
                    self._segment(p, self.yaw + np.clip(error, -.10, .10), 'turn')
                else:
                    # 沿实测面向的小段前进；下一段重新用世界坐标计算偏差。
                    travel = min(.045, float(np.linalg.norm(delta)))
                    end = p + travel * np.array([math.cos(self.yaw), math.sin(self.yaw)])
                    self._segment(end, heading, 'forward')
                return
        if self.final_yaw is not None and abs(wrap(self.final_yaw - self.yaw)) > .045:
            error = wrap(self.final_yaw - self.yaw)
            self._segment(p, self.yaw + np.clip(error, -.10, .10), 'turn')
        else:
            self.nav_mode, self.nav_phase = 'idle', 'idle'

    def _segment(self, point, yaw, phase):
        if phase == 'turn':
            if self.turn_anchor is None:
                self.turn_anchor = np.asarray(point).copy()
            point = self.turn_anchor.copy()
        else:
            self.turn_anchor = None
        self.gait.command(point, wrap(yaw))
        self.segment_active, self.nav_phase = True, phase
        self.navigation_events.append({'time': float(self.data.time), 'phase': phase,
                                       'xy': self.data.xpos[self.base, :2].tolist(),
                                       'yaw': self.yaw, 'target_xy': np.asarray(point).tolist(),
                                       'target_yaw': wrap(yaw)})

    def _solve_ik(self):
        m, d = self.model, self.scratch
        # 基座、腿、物体只是只读快照，迭代变量仅为六个臂关节。
        d.qpos[:] = self.data.qpos
        d.qpos[self.qids] = self.qgoal
        for _ in range(24):
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            dr = Rotation.from_matrix(self.ref_rotation @ d.site_xmat[self.site].reshape(3, 3).T).as_rotvec()
            dp = self.ref_xyz - d.site_xpos[self.site]
            if np.linalg.norm(dp) < .00012 and np.linalg.norm(dr) < .0008:
                break
            mujoco.mj_jacSite(m, d, self.jp, self.jr, self.site)
            jac = np.vstack((self.jp[:, self.vids], .25 * self.jr[:, self.vids]))
            error = np.r_[dp, .25 * dr]
            dq = jac.T @ np.linalg.solve(jac @ jac.T + np.eye(6) * 2e-5, error)
            d.qpos[self.qids] = np.clip(d.qpos[self.qids] + np.clip(dq, -.12, .12),
                                       self.ranges[:, 0] + .0001, self.ranges[:, 1] - .0001)
        mujoco.mj_kinematics(m, d)
        self.qgoal = d.qpos[self.qids].copy()
        self.ik_position_error = float(np.linalg.norm(self.ref_xyz - d.site_xpos[self.site]))
        self.ik_rotation_error = float(np.linalg.norm(Rotation.from_matrix(
            self.ref_rotation @ d.site_xmat[self.site].reshape(3, 3).T).as_rotvec()))

    def update(self, dt):
        if not np.isfinite(dt) or dt <= 0:
            raise ValueError('dt 必须为正')
        self._nav_update()
        self.gait.update(self.data, dt)
        self.arm_clock += dt
        if self.arm_clock >= .02:
            period = min(self.arm_clock, .04)
            if self.arm_mode == 'cartesian':
                delta = self.target_xyz - self.ref_xyz
                self.ref_xyz += delta * min(1., .055 * period / max(np.linalg.norm(delta), 1e-12))
                rv = Rotation.from_matrix(self.target_rotation @ self.ref_rotation.T).as_rotvec()
                rv *= min(1., .40 * period / max(np.linalg.norm(rv), 1e-12))
                self.ref_rotation = Rotation.from_rotvec(rv).as_matrix() @ self.ref_rotation
                self._solve_ik()
            self.gravity.qpos[:] = self.data.qpos
            self.gravity.qvel[:] = 0.
            mujoco.mj_forward(self.model, self.gravity)
            self.gravity_offset = self.gravity.qfrc_bias[self.vids] / self.kp
            self.arm_clock = 0.
        self.qcommand += np.clip(self.qgoal - self.qcommand, -.40 * dt, .40 * dt)
        wanted = self.qcommand + self.gravity_offset
        ranges = self.model.actuator_ctrlrange[self.aids]
        wanted = np.clip(wanted, ranges[:, 0], ranges[:, 1])
        self.last_arm_ctrl += np.clip(wanted - self.last_arm_ctrl, -.60 * dt, .60 * dt)
        self.data.ctrl[self.aids] = self.last_arm_ctrl
        speed = .20 if self.ggoal > self.gcommand else .70
        self.gcommand += float(np.clip(self.ggoal - self.gcommand, -speed * dt, speed * dt))
        self.data.ctrl[self.gaid] = self.gcommand

    def at_target(self, component='all'):
        if component == 'arm':
            if self.arm_mode == 'joints':
                return bool(np.max(np.abs(self.data.qpos[self.qids] - self.qgoal)) < .035)
            dp = np.linalg.norm(self.target_xyz - self.data.site_xpos[self.site])
            dr = np.linalg.norm(Rotation.from_matrix(self.target_rotation @
                               self.data.site_xmat[self.site].reshape(3, 3).T).as_rotvec())
            return bool(dp < .012 and dr < .045)
        if component == 'gripper':
            # 夹持受阻不能冒充达到闭合角；抓持应另以真实双侧接触验收。
            return bool(abs(self.data.qpos[self.gqid] - self.ggoal) < .025)
        if component in ('navigation', 'base'):
            return bool(self.nav_mode == 'idle' and self.gait.at_target(self.data))
        if component == 'all':
            return all(self.at_target(c) for c in ['arm', 'gripper', 'navigation'])
        raise ValueError(f'未知 component: {component}')
