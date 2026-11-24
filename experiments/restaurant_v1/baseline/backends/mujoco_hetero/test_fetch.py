"""固定原尺寸 Fetch 的严格双指摩擦搬运回归；所有 mj_step 仅在本文件。

使用指定 MuJoCo Python 执行本文件；--survey 额外采样空场景可达性，
--render 在产物目录写仿真时钟采样视频。输出 JSON/NPZ/XML，不创建文档。
执行期不写机器人或货物 qpos/qvel；初始化和独立 scratch FK/IK 除外。
"""
import argparse
import json
import math
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

if __package__:
    from .fetch import ARM_JOINTS, FINGER_JOINTS, HOME, SOURCE_XML, FetchController, append_fetch
else:
    from fetch import ARM_JOINTS, FINGER_JOINTS, HOME, SOURCE_XML, FetchController, append_fetch


OUTPUT = Path(__file__).resolve().parents[2] / 'outputs/mujoco_hetero/dev_fetch'
SOURCE = np.array([.62, -.12, .57])
TARGET = np.array([.62, .12, .57])
LIFT = .125


def make_scene(table=True, second=False, base_pos=(0, 0, 0), yaw=0., height=.55):
    root = ET.Element('mujoco', model='parked_fetch_friction_test')
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    ET.SubElement(root, 'option', timestep='.002', gravity='0 0 -9.81',
                  integrator='implicitfast', iterations='100', cone='elliptic')
    visual = ET.SubElement(root, 'visual')
    ET.SubElement(visual, 'global', offwidth='960', offheight='720')
    world = ET.SubElement(root, 'worldbody')
    ET.SubElement(world, 'light', pos='0 -1 3', dir='0 0 -1', diffuse='.8 .8 .8')
    ET.SubElement(world, 'light', pos='2 2 3', dir='-1 -1 -1', diffuse='.6 .6 .6')
    ET.SubElement(world, 'geom', name='floor', type='plane', size='3 3 .1', rgba='.21 .24 .28 1')
    if table:
        ET.SubElement(world, 'geom', name='table_top', type='box', pos=f'.645 0 {height - .025}',
                      size='.275 .38 .025', rgba='.56 .40 .25 1', friction='.8 .005 .0001',
                      solref='.008 1', solimp='.95 .99 .001')
        for x in (.42, .86):
            for y in (-.32, .32):
                half = (height - .05) / 2
                ET.SubElement(world, 'geom', type='box', pos=f'{x} {y} {half}',
                              size=f'.025 .025 {half}', rgba='.22 .24 .27 1')
        box = ET.SubElement(world, 'body', name='cargo', pos=f'{SOURCE[0]} {SOURCE[1]} {height + .02}')
        ET.SubElement(box, 'freejoint', name='cargo_free')
        ET.SubElement(box, 'geom', name='cargo_geom', type='box', size='.02 .02 .02',
                      mass='.04', rgba='.90 .40 .12 1', friction='1.2 .005 .0001',
                      condim='4', solref='.008 1', solimp='.95 .99 .001')
        ET.SubElement(world, 'site', name='target_marker', type='box', pos=f'.62 .12 {height + .001}',
                      size='.035 .035 .001', rgba='.2 .8 .5 .4')
    append_fetch(root, 'fetch', base_pos, yaw)
    if second:
        append_fetch(root, 'other_', (2., 1., .1), yaw=1.2)
    return root


def compile_scene(root):
    return mujoco.MjModel.from_xml_string(ET.tostring(root, encoding='unicode'))


def initialize(model, prefixes=('fetch',)):
    data = mujoco.MjData(model)
    # 唯一实际状态初始化区；任务开始后不得再调用。
    for prefix in prefixes:
        ns = prefix if prefix.endswith('_') else prefix + '_'
        for name, value in zip(ARM_JOINTS, HOME):
            data.qpos[model.jnt_qposadr[model.joint(ns + name).id]] = value
        for name in FINGER_JOINTS:
            data.qpos[model.jnt_qposadr[model.joint(ns + name).id]] = .05
    mujoco.mj_forward(model, data)
    controllers = [FetchController(model, data, prefix) for prefix in prefixes]
    return data, controllers


class FetchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = make_scene(second=True)
        cls.model = compile_scene(cls.root)

    def setUp(self):
        self.data, self.controllers = initialize(self.model, ('fetch', 'other'))
        self.controller = self.controllers[0]

    def test_fixed_base_limits_inertias_collisions(self):
        m = self.model
        self.assertEqual((m.nq, m.nv, m.nu, m.neq), (27, 26, 20, 0))
        for ns in ('fetch_', 'other_'):
            self.assertEqual(m.body(ns + 'base_link').jntnum[0], 0)
            for suffix in ('base_x', 'base_y', 'base_yaw'):
                self.assertEqual(mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, ns + suffix), -1)
            for name in ARM_JOINTS + FINGER_JOINTS:
                act = m.actuator(ns + name + '_position').id
                self.assertTrue(m.actuator_ctrllimited[act] and m.actuator_forcelimited[act])
                self.assertTrue(np.isfinite(m.actuator_ctrlrange[act]).all())
            for body in range(1, m.nbody):
                if m.body(body).name.startswith(ns):
                    inertia = m.body_inertia[body]
                    self.assertGreater(m.body_mass[body], 0.)
                    self.assertTrue(np.all(inertia > 0))
                    self.assertLessEqual(2 * max(inertia), sum(inertia) + 1e-10)
                    self.assertEqual(m.body_gravcomp[body], 1.)
            for joint in ARM_JOINTS:
                bid = m.jnt_bodyid[m.joint(ns + joint).id]
                geoms = np.flatnonzero(m.geom_bodyid == bid)
                self.assertTrue(any(m.geom_contype[g] and m.geom_conaffinity[g] for g in geoms))
        self.assertEqual(m.body_gravcomp[m.body('cargo').id], 0.)
        self.assertAlmostEqual(m.body('cargo').mass[0], .04)
        for mesh in self.root.findall('asset/mesh'):
            self.assertTrue(Path(mesh.get('file')).is_absolute())
            self.assertIsNone(mesh.get('scale'))

    def test_controller_only_writes_own_ctrl_and_no_clock(self):
        d, c = self.data, self.controller
        d.ctrl[c.act] = 0.
        before = {name: getattr(d, name).copy() for name in ('qpos', 'qvel', 'qacc', 'qfrc_applied', 'xfrc_applied')}
        other_ctrl = d.ctrl[self.controllers[1].act].copy()
        oldtime = d.time
        c.reset(d)
        c.move(d, SOURCE)
        c.set_grip(True)
        c.update(d)
        c.solve_ik(d, TARGET, iterations=100)
        c.go_home(d)
        c.update(d)
        c.tcp_position(d)
        c.arrived(d)
        c.at_home(d)
        for name, value in before.items():
            np.testing.assert_array_equal(getattr(d, name), value)
        np.testing.assert_array_equal(d.ctrl[self.controllers[1].act], other_ctrl)
        self.assertEqual(d.time, oldtime)
        self.assertLessEqual(np.max(np.abs(c.qcmd - HOME) / c.velocity_limit), .04 + 1e-9)

    def test_local_quaternion_error_matches_world_jacobian(self):
        c, d = self.controllers[1], self.data
        scratch = mujoco.MjData(self.model)
        scratch.qpos[:] = d.qpos
        dq = np.array([0., .2, -.3, .1, .25, -.2, .4, -.1]) * 1e-6
        scratch.qpos[c.qadr] += dq
        mujoco.mj_forward(self.model, scratch)
        desired = np.empty(4)
        mujoco.mju_mat2Quat(desired, scratch.site_xmat[c.site])
        original = c.quat.copy()
        c.quat = desired
        _, world_error = c.pose_error(d, d.site_xpos[c.site])
        mujoco.mj_jacSite(self.model, d, c.jp, c.jr, c.site)
        np.testing.assert_allclose(world_error, c.jr[:, c.dadr] @ dq, atol=2e-12)
        c.quat = original
        np.testing.assert_allclose(d.site_xmat[c.site].reshape(3, 3)[:, 0], [0, 0, -1], atol=1e-10)

    def test_low_station_ik_with_torso_at_limit(self):
        c = self.controller
        before = self.data.qpos.copy()
        solution = c.solve_ik(self.data, [.62, -.12, .47], seed=HOME, iterations=200)
        self.assertLess(c.ik_error[0], .0002)
        self.assertLess(c.ik_error[1], .001)
        self.assertTrue(np.all(solution >= c.low) and np.all(solution <= c.high))
        np.testing.assert_array_equal(self.data.qpos, before)

    def test_two_fetch_single_clock_motion(self):
        d, m = self.data, self.model
        for c in self.controllers:
            rotation = d.xmat[c.base].reshape(3, 3)
            c.move(d, d.xpos[c.base] + rotation @ np.array([.62, -.12, .72]))
        for _ in range(250):
            before = d.time
            for c in self.controllers:
                c.update(d)
                self.assertEqual(d.time, before)
            for _ in range(10):
                mujoco.mj_step(m, d)
        mujoco.mj_forward(m, d)
        self.assertAlmostEqual(d.time, 5., places=9)
        for c in self.controllers:
            self.assertTrue(c.arrived(d), c.pose_error(d, c.goal))

    def test_merge_preserves_source_fk_and_yaw(self):
        source = mujoco.MjModel.from_xml_path(str(SOURCE_XML))
        sd = mujoco.MjData(source)
        for name, value in zip(ARM_JOINTS, HOME):
            sd.qpos[source.jnt_qposadr[source.joint(name).id]] = value
        mujoco.mj_forward(source, sd)
        d, m = self.data, self.model
        for bid in range(1, source.nbody):
            name = source.body(bid).name
            if 'finger' in name:
                continue
            np.testing.assert_allclose(d.xpos[m.body('fetch_' + name).id], sd.xpos[bid], atol=1e-10)
        rotation = d.xmat[m.body('other_base_link').id].reshape(3, 3)
        np.testing.assert_allclose(self.controllers[1].tcp_position(d),
                                   np.array([2., 1., .1]) + rotation @ self.controller.tcp_position(d), atol=1e-9)
        with self.assertRaises(ValueError):
            append_fetch(self.root, 'fetch', (0, 0, 0))


def reachability_survey(output):
    model = compile_scene(make_scene(table=False))
    data, (controller,) = initialize(model)
    rows = []
    for top in (.36, .40, .45, .50, .55, .60, .65, .70):
        for x in (.45, .55, .65, .75, .85):
            for y in (-.25, -.12, 0., .12, .25):
                target = np.array([x, y, top + .02])
                choices = []
                for seed in (HOME, np.array([.01, 0., -.5, 0., 1.8, 0., math.pi / 2 - 1.3, 0.])):
                    q = controller.solve_ik(data, target, seed=seed, iterations=140)
                    ep, er = controller.ik_error
                    mujoco.mj_forward(model, controller.scratch)
                    penetrations = [float(c.dist) for c in controller.scratch.contact if c.dist < -.001]
                    valid = ep < .002 and er < .02 and not penetrations
                    choices.append((not valid, ep + .1 * er, q, ep, er, penetrations))
                best = min(choices, key=lambda item: (item[0], item[1]))
                q = best[2]
                lifted = controller.solve_ik(data, target + [0, 0, LIFT], seed=q, iterations=140)
                lift_error = controller.ik_error
                mujoco.mj_forward(model, controller.scratch)
                lift_clear = not any(c.dist < -.001 for c in controller.scratch.contact)
                rows.append(dict(table_height=top, target=target.tolist(), q=q.tolist(),
                                 position_error=best[3], orientation_error=best[4],
                                 penetrating_contacts=best[5], reachable=not best[0],
                                 lift_reachable=bool(lift_error[0] < .002 and lift_error[1] < .02 and lift_clear),
                                 lift_q=lifted.tolist()))
    report = dict(scope='离散静态空场景 FK/IK；检查机器人自碰撞/地面，不证明真实托盘避碰或连续路径',
                  grid_count=len(rows), rows=rows)
    (output / 'reachability.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    for top in (.36, .40, .45, .50, .55, .60, .65, .70):
        successes = [r for r in rows if r['table_height'] == top and r['reachable'] and r['lift_reachable']]
        print(f'静态可达采样：托盘面 {top:.2f} m，抓取且抬升 {len(successes)}/25', flush=True)
    return report


def run_transport(output, render=False, height=.55):
    SOURCE = np.array([.62, -.12, height + .02])
    TARGET = np.array([.62, .12, height + .02])
    root = make_scene(height=height)
    model = compile_scene(root)
    data, (controller,) = initialize(model)
    (output / 'scene.xml').write_text(ET.tostring(root, encoding='unicode'))
    cargo = model.body('cargo').id
    cargo_geom = model.geom('cargo_geom').id
    table_geom = model.geom('table_top').id
    pads = [model.geom('fetch_' + s + '_pad').id for s in ('r', 'l')]
    finger_geom = [model.geom('fetch_' + s + '_gripper_finger_link_collision').id for s in ('r', 'l')]
    force = np.empty(6)
    initial_z = float(data.xpos[cargo, 2])
    states, contacts, phases, milestones = [], [], [], []
    ik_sites = {}
    for name, target in (('source', SOURCE), ('target', TARGET), ('source_lift', SOURCE + [0, 0, LIFT])):
        q = controller.solve_ik(data, target, seed=HOME, iterations=200)
        ik_sites[name] = dict(requested=target.tolist(), fk=controller.scratch.site_xpos[controller.site].tolist(),
                              q=q.tolist(), errors=list(controller.ik_error))
        if controller.ik_error[0] > .002 or controller.ik_error[1] > .02:
            raise AssertionError(f'{name} 静态 IK 未到达：{controller.ik_error}')
    renderer = writer = None
    render_warning = None
    frames = 0
    captured_lift = False
    next_frame_time = 0.
    camera = mujoco.MjvCamera()
    camera.lookat[:] = [.40, 0, .64]
    camera.distance = 2.05
    camera.azimuth = 135
    camera.elevation = -22
    if render:
        try:
            import imageio.v2 as imageio
            renderer = mujoco.Renderer(model, height=720, width=960)
            writer = imageio.get_writer(str(output / 'transport.mp4'), fps=30, codec='libx264', macro_block_size=1)
        except Exception as exc:
            render_warning = str(exc)
            if renderer is not None:
                renderer.close()
            renderer = writer = None
    current_phase = 'settle'
    violations = []
    unexpected_contacts = {}
    control_steps = 0

    def tick():
        nonlocal control_steps, frames, next_frame_time, captured_lift
        # 每个控制周期审计真实状态，控制器不得隐式 step 或写执行状态。
        q_before, v_before, t_before = data.qpos.copy(), data.qvel.copy(), data.time
        controller.update(data, dt=.02)
        np.testing.assert_array_equal(data.qpos, q_before)
        np.testing.assert_array_equal(data.qvel, v_before)
        assert data.time == t_before
        control_steps += 1
        for _ in range(10):
            mujoco.mj_step(model, data)
            # 刷新到积分后的真实状态，使接触证据与记录位姿同一时刻。
            mujoco.mj_forward(model, data)
            normal = np.zeros(2)
            pad_force = np.zeros(2)
            support = 0.
            for cid, contact in enumerate(data.contact):
                pair = {int(contact.geom1), int(contact.geom2)}
                mujoco.mj_contactForce(model, data, cid, force)
                if cargo_geom in pair:
                    for side in range(2):
                        if pads[side] in pair or finger_geom[side] in pair:
                            normal[side] += max(0., force[0])
                        if pads[side] in pair:
                            pad_force[side] += max(0., force[0])
                    if table_geom in pair:
                        support += max(0., force[0])
                names = [model.geom(g).name for g in pair]
                if (any(name.startswith('fetch_') for name in names)
                        and cargo_geom not in pair and force[0] > .05):
                    key = '|'.join(sorted(names))
                    unexpected_contacts[key] = max(unexpected_contacts.get(key, 0.), float(force[0]))
            tcp = controller.tcp_position(data)
            relative = data.site_xmat[controller.site].reshape(3, 3).T @ (data.xpos[cargo] - tcp)
            tcp_quat = np.empty(4)
            mujoco.mju_mat2Quat(tcp_quat, data.site_xmat[controller.site])
            states.append(np.r_[data.time, tcp, data.xpos[cargo], data.xquat[cargo], relative,
                                data.qpos[controller.qadr], data.qpos[controller.fingers],
                                data.qvel[controller.dadr], data.ctrl[controller.act],
                                np.linalg.norm(controller.pose_error(data, controller.goal)[1]), tcp_quat,
                                data.actuator_force[controller.act], data.actuator_force[controller.finger_act]])
            contacts.append(np.r_[normal, pad_force, support])
            phases.append(current_phase)
            if not np.isfinite(data.qpos).all() or not np.isfinite(data.qvel).all():
                raise AssertionError('仿真出现非有限状态')
            if renderer is not None and data.time + 1e-10 >= next_frame_time:
                renderer.update_scene(data, camera=camera)
                frame = renderer.render()
                writer.append_data(frame)
                if frames == 0:
                    imageio.imwrite(str(output / 'scene.png'), frame)
                if current_phase == 'lift' and not captured_lift and data.xpos[cargo, 2] > initial_z + .10:
                    imageio.imwrite(str(output / 'lift.png'), frame)
                    captured_lift = True
                frames += 1
                next_frame_time += 1 / 30

    def hold(seconds):
        for _ in range(round(seconds / .02)):
            tick()

    def mark(name):
        entry = dict(phase=name, time=float(data.time), tcp=controller.tcp_position(data).tolist(),
                     cargo_xyz=data.xpos[cargo].tolist(), cargo_quat=data.xquat[cargo].tolist(),
                     bilateral_normal_N=contacts[-1][:2].tolist(), finger_qpos=data.qpos[controller.fingers].tolist())
        milestones.append(entry)
        print(json.dumps(entry, ensure_ascii=False), flush=True)

    def move(name, xyz, speed=.12):
        nonlocal current_phase
        current_phase = name
        controller.move(data, xyz, speed)
        deadline = data.time + controller.duration + 5.
        while data.time < deadline:
            tick()
            if controller.arrived(data):
                hold(.2)
                mark(name)
                return
        raise AssertionError(f'{name} 超时，真实位姿误差：{tuple(float(np.linalg.norm(e)) for e in controller.pose_error(data, xyz))}')

    error = None
    try:
        controller.set_grip(False)
        hold(.5)
        mark('settle')
        move('approach', SOURCE + [0, 0, LIFT])
        move('descend', SOURCE, .07)
        current_phase = 'close'
        controller.set_grip(True)
        hold(2.4)
        mark('close')
        if min(contacts[-1][:2]) < .05:
            raise AssertionError('闭合后未形成同一时刻双指真实接触')
        move('lift', SOURCE + [0, 0, LIFT], .08)
        if data.xpos[cargo, 2] - initial_z < .12:
            raise AssertionError('货物真实抬升不足 0.12 m')
        move('transfer', TARGET + [0, 0, LIFT], .10)
        move('place', TARGET, .06)
        current_phase = 'release'
        controller.set_grip(False)
        hold(1.5)
        mark('release')
        move('retreat', TARGET + [0, 0, LIFT], .08)
        current_phase = 'home'
        controller.go_home(data)
        deadline = data.time + controller.duration + 5.
        while data.time < deadline and not controller.at_home(data):
            tick()
        if not controller.at_home(data):
            raise AssertionError('真实关节未回到 HOME')
        current_phase = 'home_stable'
        hold(1.)
        mark('home_stable')
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
        violations.append(error)
    finally:
        if writer is not None:
            writer.close()
        if renderer is not None:
            renderer.close()

    state = np.array(states)
    contact = np.array(contacts)
    phase = np.array(phases)
    transport_mask = np.isin(phase, ('lift', 'transfer'))
    stable_mask = phase == 'home_stable'
    bilateral = np.min(contact[:, :2], axis=1) > .05
    pad_bilateral = np.min(contact[:, 2:4], axis=1) > .05
    lift_mm = float((state[:, 6].max() - initial_z) * 1000)
    xy_error = float(np.linalg.norm(data.xpos[cargo, :2] - TARGET[:2]))
    final_support = bool(stable_mask.any() and np.min(contact[stable_mask, 4]) > .1)
    released = bool(stable_mask.any() and np.max(contact[stable_mask, :4]) < 1e-6
                    and np.min(data.qpos[controller.fingers]) > .045)
    relative = state[transport_mask, 11:14]
    slip = float(np.max(np.linalg.norm(relative - relative[0], axis=1))) if len(relative) else None
    checks = dict(no_runtime_error=error is None, lift_at_least_12cm=lift_mm >= 120.,
                  simultaneous_bilateral_transport=bool(transport_mask.any() and np.all(bilateral[transport_mask])),
                  simultaneous_pad_transport=bool(transport_mask.any() and np.all(pad_bilateral[transport_mask])),
                  slip_below_3mm=slip is not None and slip < .003,
                  final_xy_error_below_1cm=xy_error < .01,
                  final_height_error_below_3mm=abs(float(data.xpos[cargo, 2]) - TARGET[2]) < .003,
                  supported_after_home=final_support, released_after_home=released,
                  at_home=controller.at_home(data), no_unexpected_robot_contacts=not unexpected_contacts,
                  no_recontact_during_home=bool(stable_mask.any() and np.max(contact[np.isin(phase, ('home', 'home_stable')), :4]) < 1e-6),
                  airborne_transfer=bool(np.any(phase == 'transfer') and np.max(contact[phase == 'transfer', 4]) < 1e-6),
                  actuator_force_limits=bool(np.all(np.abs(state[:, -10:]) <= model.actuator_forcerange[:, 1] + 1e-8)),
                  no_solver_warnings=not any(w.number for w in data.warning), no_equality=model.neq == 0)
    checks = {name: bool(value) for name, value in checks.items()}
    report = dict(success=all(checks.values()), checks=checks, mujoco_version=mujoco.__version__,
                  source_xml=str(SOURCE_XML), base_approximation='驻车固定根，无 base_x/base_y/base_yaw、无动力车轮',
                  gravity_compensation='仅 Fetch 各 body gravcomp=1；货物 gravcomp=0',
                  inertia_approximation='源几何分布按 Fetch URDF 质量归一化，非硬件辨识惯性',
                  collision_approximation='全部臂段胶囊，躯干/夹爪盒，底盘圆柱，指端 3mm pad',
                  tcp_in_gripper=[.020, 0, 0], tcp_approach_axis='+x 朝下', robot_mass_kg=float(sum(model.body_mass) - .04),
                  cargo_edge_m=.04, cargo_mass_kg=.04, base_world=[0., 0., 0.],
                  source_base=SOURCE.tolist(), target_base=TARGET.tolist(),
                  support_top_m=height, lift_command_m=LIFT, ik_sites=ik_sites,
                  collision_exclusions=['仅底座与套叠升降柱相邻对；两者对环境和其他臂段碰撞仍开启'],
                  suggested_dock_top_m=.55, go2_nominal_tray_raise_m=.19, x2_nominal_tray_raise_m=.15,
                  measured_max_lift_mm=lift_mm, transport_max_slip_m=slip,
                  transport_bilateral_fraction=float(np.mean(bilateral[transport_mask])) if transport_mask.any() else 0.,
                  transport_pad_fraction=float(np.mean(pad_bilateral[transport_mask])) if transport_mask.any() else 0.,
                  transport_normal_min_N=np.min(contact[transport_mask, :2], axis=0).tolist() if transport_mask.any() else [],
                  transport_normal_max_N=np.max(contact[transport_mask, :2], axis=0).tolist() if transport_mask.any() else [],
                  final_xyz=data.xpos[cargo].tolist(), final_xy_error_m=xy_error,
                  unexpected_contacts_N=unexpected_contacts, violations=violations,
                  sim_seconds=float(data.time), simulation_steps=len(states), control_updates=control_steps,
                  step_owner='test_fetch.tick；每 .02s 控制更新后唯一执行 10 × .002s mj_step',
                  state_columns=['time'] + [f'tcp_{a}' for a in 'xyz'] + [f'cargo_{a}' for a in 'xyz']
                  + [f'cargo_quat_{a}' for a in 'wxyz'] + [f'cargo_in_tcp_{a}' for a in 'xyz']
                  + list(ARM_JOINTS) + list(FINGER_JOINTS) + [n + '_velocity' for n in ARM_JOINTS]
                  + [n + '_ctrl' for n in ARM_JOINTS] + ['orientation_error_rad']
                  + [f'tcp_quat_{a}' for a in 'wxyz'] + [n + '_force' for n in ARM_JOINTS + FINGER_JOINTS],
                  contact_columns=['right_normal_N', 'left_normal_N', 'right_pad_N', 'left_pad_N', 'table_support_N'],
                  video_frames=frames, video_fps=30 if frames else None, render_warning=render_warning,
                  milestones=milestones)
    np.savez_compressed(output / 'trace.npz', state=state, contact=contact, phase=phase)
    (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k: report[k] for k in ('success', 'checks', 'measured_max_lift_mm', 'transport_max_slip_m', 'final_xyz', 'sim_seconds')}, ensure_ascii=False, indent=2), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--survey', action='store_true')
    parser.add_argument('--render', action='store_true')
    parser.add_argument('--unit-only', action='store_true')
    parser.add_argument('--height', type=float, default=.55, help='测试工作台面高度，单位 m')
    args = parser.parse_args()
    if not .30 <= args.height <= .75:
        parser.error('--height 必须在 .30 到 .75 m 之间')
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(FetchContractTests)
    unit = unittest.TextTestRunner(verbosity=2).run(suite)
    if not unit.wasSuccessful():
        return 1
    if args.unit_only:
        return 0
    output = OUTPUT if args.height == .55 else OUTPUT / f'height_{args.height:.3f}'
    output.mkdir(parents=True, exist_ok=True)
    report = run_transport(output, render=args.render, height=args.height)
    if args.survey:
        reachability_survey(output)
    return 0 if report['success'] else 1


if __name__ == '__main__':
    sys.exit(main())
