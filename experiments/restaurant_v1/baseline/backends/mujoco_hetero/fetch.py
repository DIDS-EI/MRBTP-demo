"""原尺寸 Fetch 的驻车固定底座近似；机器人 gravcomp=1，货物无附着。

保留源模型全部连杆原点、关节轴、限位和 mesh 比例；只移除平面底座关节。
碰撞使用圆柱、盒和胶囊，不是精确网格碰撞。指端增加 3 mm 厚摩擦 pad，
TCP 改为 gripper 局部 (0.020, 0, 0)，局部 +x 是接近方向。
惯性保留源几何分布，质量按同目录模型来源的 Fetch URDF 连杆质量归一化；
原 URDF 手指惯性不满足三角不等式，因此不直接复制它的惯性张量。
这是装卸控制器，不提供底盘行驶或通用避碰规划；站点由 test_fetch.py 实测。
"""
from copy import deepcopy
from functools import lru_cache
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np


SOURCE_XML = Path('/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/fetch_reach_mujoco/fetch.xml')
ARM_JOINTS = (
    'torso_lift_joint', 'shoulder_pan_joint', 'shoulder_lift_joint',
    'upperarm_roll_joint', 'elbow_flex_joint', 'forearm_roll_joint',
    'wrist_flex_joint', 'wrist_roll_joint',
)
FINGER_JOINTS = ('r_gripper_finger_joint', 'l_gripper_finger_joint')
# HOME 的 TCP 约 0.855 m，避免在 0.70 m 高台面回位时指尖扫到台面/货物。
HOME = np.array([.30, 0., -.9, 0., 1.5, 0., math.pi / 2 - .6, 0.])
# 根节点还包含两个固定轮外观和固定躯干，质量在此汇总；不创建车轮动力学。
_MASSES = dict(zip((
    'base_link', 'torso_lift_link', 'head_pan_link', 'head_tilt_link',
    'shoulder_pan_link', 'shoulder_lift_link', 'upperarm_roll_link',
    'elbow_flex_link', 'forearm_roll_link', 'wrist_flex_link',
    'wrist_roll_link', 'gripper_link', 'r_gripper_finger_link',
    'l_gripper_finger_link',
), (92.1153, 10.7796, 2.2556, .9087, 2.5587, 2.6615, 2.3311,
    2.1299, 1.6563, 1.725, .1354, 1.5175, .0798, .0798)))


def _numbers(values):
    return ' '.join(format(float(x), '.12g') for x in values)


@lru_cache(maxsize=1)
def _inertias():
    source = mujoco.MjModel.from_xml_path(str(SOURCE_XML))
    return {
        name: dict(pos=_numbers(source.body(name).ipos),
                   quat=_numbers(source.body(name).iquat), mass=str(mass),
                   diaginertia=_numbers(source.body(name).inertia * mass / source.body(name).mass[0]))
        for name, mass in _MASSES.items()
    }


def append_fetch(root, prefix, pos, yaw=0):
    """将有独立命名空间的固定 Fetch 合并到 MJCF Element；不改变 root 的仿真选项。

    名称统一为 ``prefix_原名``（prefix 自带下划线时不重复追加）。assets 使用绝对路径，
    多台 Fetch 各自复制资产定义但不修改源资产或缩放；返回新增的根 body。
    """
    if not isinstance(prefix, str) or not prefix or any(c.isspace() for c in prefix):
        raise ValueError('prefix 必须是非空且不含空白的命名空间')
    namespace = prefix if prefix.endswith('_') else prefix + '_'
    position = np.asarray(pos, dtype=float)
    if position.shape != (3,) or not np.isfinite(position).all() or not np.isfinite(yaw):
        raise ValueError('pos 必须是有限三维坐标，yaw 必须有限')
    source = ET.parse(SOURCE_XML).getroot()
    compiler = root.find('compiler')
    if compiler is not None and compiler.get('angle', 'degree') != 'radian':
        # 只拒绝存在的显式/默认角度制，避免把其他机器人的数值静默改义。
        raise ValueError('合并 Fetch 前请将 root compiler.angle 设置为 radian')
    if compiler is None:
        ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    if any(e.get('name', '').startswith(namespace) for e in root.iter()):
        raise ValueError(f'命名空间已存在：{namespace}')

    def section(tag):
        element = root.find(tag)
        return element if element is not None else ET.SubElement(root, tag)

    meshdir = (SOURCE_XML.parent / source.find('compiler').get('meshdir')).resolve()
    asset = deepcopy(source.find('asset'))
    for entry in asset:
        if 'file' in entry.attrib:
            entry.set('file', str((meshdir / entry.get('file')).resolve()))

    defaults = ET.Element('default', {'class': 'robot'})
    for entry in source.find('default'):
        defaults.append(deepcopy(entry))
    defaults.find('geom').set('group', '2')
    defaults.find('geom').set('mass', '0')
    defaults.find('joint').set('armature', '.02')
    collision = ET.SubElement(defaults, 'default', {'class': 'collision'})
    ET.SubElement(collision, 'geom', contype='1', conaffinity='1', group='3',
                  mass='0', friction='.8 .005 .0001', condim='4',
                  solref='.008 1', solimp='.95 .99 .001', rgba='.22 .4 .6 .3')
    pad = ET.SubElement(defaults, 'default', {'class': 'pad'})
    ET.SubElement(pad, 'geom', contype='1', conaffinity='1', group='0', mass='0',
                  friction='1.2 .005 .0001', condim='4', priority='1',
                  solref='.008 1', solimp='.95 .99 .001', rgba='.12 .13 .15 1')

    body = deepcopy(source.find('worldbody/body'))
    body.set('pos', _numbers(position))
    body.set('quat', _numbers((math.cos(yaw / 2), 0., 0., math.sin(yaw / 2))))
    body.set('childclass', 'robot')
    for joint in list(body.findall('joint')):
        body.remove(joint)
    for link in body.iter('body'):
        name = link.get('name')
        link.set('gravcomp', '1')
        ET.SubElement(link, 'inertial', **_inertias()[name])
        for index, geom in enumerate(link.findall('geom')):
            geom.set('name', f'{name}_visual{index}')
            # 显式隔离宿主 default，视觉网格永不再次参与碰撞/质量推算。
            geom.set('class', 'robot')
            geom.set('contype', '0')
            geom.set('conaffinity', '0')
            geom.set('mass', '0')
    links = {entry.get('name'): entry for entry in body.iter('body')}

    def convex(link, suffix='collision', **attrs):
        ET.SubElement(links[link], 'geom', {'name': f'{link}_{suffix}',
                                          'class': 'collision', **attrs})

    convex('base_link', type='cylinder', pos='0 0 .185', size='.28 .185')
    convex('base_link', 'column_collision', type='box', pos='-.12 0 .42', size='.105 .115 .15')
    convex('torso_lift_link', type='box', pos='0 0 .27', size='.08 .105 .27')
    convex('head_pan_link', type='box', pos='.055 0 .04', size='.09 .09 .065')
    convex('head_tilt_link', type='box', pos='.015 0 .015', size='.06 .12 .05')
    for link, endpoint, radius in (
        ('shoulder_pan_link', '.11 0 .06', '.060'),
        ('shoulder_lift_link', '.20 0 0', '.050'),
        ('upperarm_roll_link', '.115 0 0', '.045'),
        ('elbow_flex_link', '.178 0 0', '.042'),
        ('forearm_roll_link', '.108 0 0', '.036'),
        ('wrist_flex_link', '.12 0 0', '.033'),
        ('wrist_roll_link', '.028 0 0', '.030'),
    ):
        convex(link, type='capsule', fromto='.012 0 0 ' + endpoint, size=radius)
    convex('gripper_link', type='box', pos='-.077 0 0', size='.044 .054 .025')
    links['wrist_roll_link'].remove(links['wrist_roll_link'].find('site'))
    ET.SubElement(links['gripper_link'], 'site', name='tcp', pos='.020 0 0',
                  size='.005', rgba='1 .65 .1 1')
    for side, sign in (('r', 1), ('l', -1)):
        name = f'{side}_gripper_finger_link'
        convex(name, type='box', size='.031 .0065 .013', pos=_numbers((0, -.009 * sign, 0)))
        ET.SubElement(links[name], 'geom', {'name': f'{side}_pad', 'class': 'pad',
                      'type': 'box', 'size': '.010 .0015 .013',
                      'pos': _numbers((.021, -.017 * sign, 0))})

    actuator = ET.Element('actuator')
    efforts = (450., 33.82, 131.76, 76.94, 88.28, 29.35, 25.7, 7.36, 20., 20.)
    kps = (4500., 900., 1400., 650., 1000., 500., 500., 220., 700., 700.)
    kvs = (350., 65., 90., 35., 60., 25., 24., 12., 8., 8.)
    joints = {entry.get('name'): entry for entry in body.iter('joint')}
    for name, effort, kp, kv in zip(ARM_JOINTS + FINGER_JOINTS, efforts, kps, kvs):
        joint = joints[name]
        joint.set('class', 'robot')
        joint.set('limited', 'true')
        joint.set('damping', '8' if name == 'torso_lift_joint' else '1')
        ET.SubElement(actuator, 'position', name=name + '_position', joint=name,
                      kp=str(kp), kv=str(kv), ctrllimited='true', ctrlrange=joint.get('range'),
                      forcelimited='true', forcerange=_numbers((-effort, effort)))

    # 源 defaults 的 class、资产名称和引用与 body/actuator 一起重命名。
    references = {'name', 'class', 'childclass', 'mesh', 'material', 'texture',
                  'joint', 'body', 'site', 'tendon', 'target'}
    for subtree in (asset, defaults, body, actuator):
        for element in subtree.iter():
            for key in references.intersection(element.attrib):
                element.set(key, namespace + element.get(key))
    section('asset').extend(asset)
    section('default').append(defaults)
    section('worldbody').append(body)
    section('actuator').extend(actuator)
    # 固定根并入 world 后 MuJoCo 不再自动过滤这对父子；伸缩升降柱的外壳本就套叠。
    # 仅排除相邻底座/升降柱，不关闭它们对环境或其余臂段的碰撞。
    ET.SubElement(section('contact'), 'exclude', name=namespace + 'base_torso_adjacent',
                  body1=namespace + 'base_link', body2=namespace + 'torso_lift_link')
    return body


class FetchController:
    """连续 6D 朝下控制；仅 scratch IK 写 qpos，实际 data 仅写 ctrl。

    set_grip(True) 闭合、False 张开。reset 只初始化目标，不重置关节状态。
    世界目标姿态为 base yaw 后绕局部 y 转 +pi/2，使 TCP +x 朝世界 -z。
    """
    def __init__(self, model, data, prefix):
        self.model = model
        self.prefix = prefix if prefix.endswith('_') else prefix + '_'
        self.scratch = mujoco.MjData(model)
        self.joints = np.array([model.joint(self.prefix + name).id for name in ARM_JOINTS])
        self.qadr = model.jnt_qposadr[self.joints]
        self.dadr = model.jnt_dofadr[self.joints]
        self.act = np.array([model.actuator(self.prefix + name + '_position').id for name in ARM_JOINTS])
        self.finger_joints = np.array([model.joint(self.prefix + name).id for name in FINGER_JOINTS])
        self.fingers = model.jnt_qposadr[self.finger_joints]
        self.finger_act = np.array([model.actuator(self.prefix + name + '_position').id for name in FINGER_JOINTS])
        self.site = model.site(self.prefix + 'tcp').id
        self.base = model.body(self.prefix + 'base_link').id
        self.home = HOME.copy()
        self.low = model.jnt_range[self.joints, 0] + .001
        self.high = model.jnt_range[self.joints, 1] - .001
        self.velocity_limit = np.array([.09, .7, .7, .9, .8, .9, .9, 1.])
        self.jp = np.zeros((3, model.nv))
        self.jr = np.zeros((3, model.nv))
        self.quat = np.empty(4)
        down = np.array([math.sqrt(.5), 0., math.sqrt(.5), 0.])
        mujoco.mju_mulQuat(self.quat, model.body_quat[self.base], down)
        self.ik_error = (0., 0.)
        self.reset(data)

    def reset(self, data):
        self.qcmd = data.qpos[self.qadr].copy()
        self.qspeed = np.zeros(8)
        self.grip_cmd = np.clip(data.qpos[self.fingers].copy(), 0., .05)
        self.grip_target = self.grip_cmd.copy()
        self.reference = self.tcp_position(data)
        self.goal = self.reference.copy()
        self.start = self.reference.copy()
        self.qstart = self.qcmd.copy()
        self.started = float(data.time)
        self.duration = 0.
        self.mode = 'hold'
        data.ctrl[self.act] = self.qcmd
        data.ctrl[self.finger_act] = self.grip_cmd

    def tcp_position(self, data):
        return data.site_xpos[self.site].copy()

    def pose_error(self, data, target):
        current = np.empty(4)
        local = np.empty(3)
        mujoco.mju_mat2Quat(current, data.site_xmat[self.site])
        mujoco.mju_subQuat(local, self.quat, current)
        # subQuat 为当前局部坐标，mj_jacSite 的旋转雅可比为世界坐标。
        world = data.site_xmat[self.site].reshape(3, 3) @ local
        return np.asarray(target) - data.site_xpos[self.site], world

    def solve_ik(self, data, target, seed=None, iterations=18):
        scratch = self.scratch
        scratch.qpos[:] = data.qpos
        q = np.clip(self.qcmd if seed is None else np.array(seed, copy=True), self.low, self.high)
        for _ in range(iterations):
            scratch.qpos[self.qadr] = q
            mujoco.mj_kinematics(self.model, scratch)
            mujoco.mj_comPos(self.model, scratch)
            ep, er = self.pose_error(scratch, target)
            if np.linalg.norm(ep) < .0001 and np.linalg.norm(er) < .0005:
                break
            mujoco.mj_jacSite(self.model, scratch, self.jp, self.jr, self.site)
            jac = np.vstack((self.jp[:, self.dadr], .3 * self.jr[:, self.dadr]))
            inverse = jac.T @ np.linalg.solve(jac @ jac.T + np.eye(6) * .00003, np.eye(6))
            delta = inverse @ np.r_[ep, .3 * er]
            # 冗余躯干升降与七关节用同一套限位；微弱 home 零空间项抑制漂移。
            delta += (np.eye(8) - inverse @ jac) @ ((self.home - q) * .005)
            # 升降柱触及下限后，必须用剩余关节重解；单纯 clip 会在低站点留系统误差。
            blocked = ((q <= self.low + 1e-8) & (delta < 0)) | ((q >= self.high - 1e-8) & (delta > 0))
            if np.any(blocked):
                free = ~blocked
                reduced = jac[:, free]
                inverse = reduced.T @ np.linalg.solve(reduced @ reduced.T + np.eye(6) * .00003, np.eye(6))
                delta[:] = 0.
                delta[free] = inverse @ np.r_[ep, .3 * er]
                delta[free] += (np.eye(sum(free)) - inverse @ reduced) @ ((self.home[free] - q[free]) * .005)
            q = np.clip(q + delta * min(1., .12 / max(np.max(np.abs(delta)), 1e-12)), self.low, self.high)
        scratch.qpos[self.qadr] = q
        mujoco.mj_kinematics(self.model, scratch)
        ep, er = self.pose_error(scratch, target)
        self.ik_error = float(np.linalg.norm(ep)), float(np.linalg.norm(er))
        return q.copy()

    def move(self, data, target_xyz, speed=.15):
        target = np.asarray(target_xyz, dtype=float)
        if target.shape != (3,) or not np.isfinite(target).all() or not np.isfinite(speed) or speed <= 0:
            raise ValueError('目标必须是有限三维坐标，speed 必须为有限正数')
        if self.mode == 'cart' and np.array_equal(target, self.goal):
            return
        self.start = self.reference.copy() if self.mode == 'cart' else self.tcp_position(data)
        self.goal = target.copy()
        self.started = float(data.time)
        self.duration = max(.5, 1.875 * np.linalg.norm(self.goal - self.start) / speed)
        self.mode = 'cart'

    def set_grip(self, closed):
        self.grip_target = np.full(2, .004 if closed else .05)

    def go_home(self, data):
        if self.mode == 'home':
            return
        self.qstart = self.qcmd.copy()
        self.duration = max(1., 1.875 * np.max(np.abs(self.home - self.qstart) / self.velocity_limit))
        self.started = float(data.time)
        self.mode = 'home'
        self.set_grip(False)

    def update(self, data, dt=.02):
        if not np.isfinite(dt) or dt <= 0:
            raise ValueError('dt 必须为有限正数')
        u = np.clip((data.time - self.started + dt) / max(self.duration, dt), 0., 1.)
        blend = u ** 3 * (10 - 15 * u + 6 * u * u)
        if self.mode == 'cart':
            self.reference = self.start + blend * (self.goal - self.start)
            desired = self.solve_ik(data, self.reference)
        elif self.mode == 'home':
            desired = self.qstart + blend * (self.home - self.qstart)
        else:
            desired = self.qcmd.copy()
        error = desired - self.qcmd
        velocity = np.clip(error / dt, -self.velocity_limit, self.velocity_limit)
        acceleration = np.r_[.3, np.full(7, 2.5)]
        self.qspeed += np.clip(velocity - self.qspeed, -acceleration * dt, acceleration * dt)
        delta = self.qspeed * dt
        crossed = delta * error >= 0
        delta[crossed] = np.sign(error[crossed]) * np.minimum(np.abs(delta[crossed]), np.abs(error[crossed]))
        self.qcmd = np.clip(self.qcmd + delta, self.low, self.high)
        self.grip_cmd += np.clip(self.grip_target - self.grip_cmd, -.025 * dt, .05 * dt)
        data.ctrl[self.act] = self.qcmd
        data.ctrl[self.finger_act] = self.grip_cmd

    def arrived(self, data):
        ep, er = self.pose_error(data, self.goal)
        return bool(self.mode == 'cart' and data.time - self.started >= self.duration
                    and np.linalg.norm(ep) < .003 and np.linalg.norm(er) < .025
                    and np.max(np.abs(data.qvel[self.dadr])) < .06)

    def at_home(self, data):
        return bool(np.max(np.abs(data.qpos[self.qadr] - self.home)) < .012
                    and np.max(np.abs(data.qvel[self.dadr])) < .035
                    and np.min(data.qpos[self.fingers]) > .045)
