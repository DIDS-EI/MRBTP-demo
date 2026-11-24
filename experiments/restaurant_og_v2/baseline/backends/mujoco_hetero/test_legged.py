"""独立 nativeScene 动力学回归；不依赖 shared builder，不渲染视频。"""
import argparse
import json
import math
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from legged import LeggedController, append_legged, HOME_LEGS, ARM_HOME

OUTPUT = Path(__file__).resolve().parents[2] / 'outputs/mujoco_hetero/dev_legged'


def native_scene(kind, obstacle=False, prefix='robot_', yaw=0., origin=(0., 0.)):
    root = ET.Element('mujoco', model='nativeScene_' + kind)
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    ET.SubElement(root, 'option', timestep='.002', integrator='implicitfast',
                  cone='elliptic', impratio='100', gravity='0 0 -9.81')
    world = ET.SubElement(root, 'worldbody')
    ET.SubElement(world, 'geom', name='ground', type='plane', size='4 3 .1',
                  friction='.8 .02 .01', rgba='.7 .7 .7 1')
    info = append_legged(root, kind, prefix, [*origin, .27 if kind == 'go2' else .46], yaw)
    terrain = None
    if obstacle:
        terrain = {'boxes': [{'x0': .36, 'x1': .48, 'y0': -.8, 'y1': .8, 'height': .03}]}
        ET.SubElement(world, 'geom', name='low_barrier', type='box', pos='.42 0 .015',
                      size='.06 .8 .015', friction='.8 .02 .01', rgba='.5 .3 .1 1')
    load = ET.SubElement(world, 'body', name='payload', pos='0 0 1')
    ET.SubElement(load, 'freejoint', name='payload_free')
    ET.SubElement(load, 'geom', name='payload_geom', type='box', size='.025 .025 .015',
                  mass='.05', friction='.9 .02 .01', rgba='.8 .3 .2 1')
    m = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding='unicode'))
    d = mujoco.MjData(m)
    c = LeggedController(m, d, prefix, kind, terrain)
    # 仅仿真开始时设置实际 home。运行循环里绝不改写这些数组。
    mujoco.mj_resetData(m, d)
    d.qpos[c.qids] = HOME_LEGS[kind]
    if c.arm_qids:
        d.qpos[c.arm_qids] = ARM_HOME
    mujoco.mj_forward(m, d)
    tray = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, prefix + 'tray_top')
    j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, 'payload_free')
    qa = int(m.jnt_qposadr[j])
    d.qpos[qa:qa + 3] = d.site_xpos[tray] + [0., 0., .0155]
    d.qpos[qa + 3:qa + 7] = [math.cos(yaw / 2), 0., 0., math.sin(yaw / 2)]
    mujoco.mj_forward(m, d)
    actual_before = d.qpos.copy(), d.qvel.copy(), d.ctrl.copy()
    c.reset(d)
    assert all(np.array_equal(a, b) for a, b in zip(actual_before, [d.qpos, d.qvel, d.ctrl]))
    return m, d, c, info, tray


def _audit_update(c, d):
    fields = ['qpos', 'qvel', 'qacc', 'qfrc_applied', 'xfrc_applied', 'mocap_pos', 'mocap_quat']
    before = {field: getattr(d, field).copy() for field in fields}
    ctrl = d.ctrl.copy()
    c.update(d, .002)
    for field in fields:
        assert np.array_equal(before[field], getattr(d, field)), f'update 非法改写 {field}'
    other = np.ones(c.model.nu, dtype=bool)
    other[c.aids] = False
    other[c.arm_aids] = False
    assert np.array_equal(d.ctrl[other], ctrl[other]), '改写其他机器人的 ctrl'


def run(kind='go2', obstacle=False, stand_only=False, duration=160., tag='run', prefix='robot_', yaw=0., distance=.7):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    m, d, c, info, tray = native_scene(kind, obstacle, prefix, yaw)
    assert not np.any(m.body_gravcomp), '不允许人工重力补偿'
    assert m.neq == 0 and m.nmocap == 0, '不允许基座约束或 mocap'
    payload = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, 'payload')
    path = OUTPUT / f'{kind}_{"barrier" if obstacle else "flat"}_{tag}'
    start = d.xpos[c.base].copy()
    target = start[:2] + distance * np.array([math.cos(yaw), math.sin(yaw)])
    commanded, stop_start, failure = False, None, None
    records, samples = [], []
    begin = time.perf_counter()
    phase_last = None
    total = 5. if stand_only else 5. + duration
    with path.with_suffix('.jsonl').open('w') as log:
        for step in range(int(round(total / .002))):
            if not stand_only and step == 2500:
                standing = [s for s in samples if 3. <= s['time'] <= 5.]
                stand_good = standing and all(s['base_pos'][2] > c.height * .75 and
                                              max(abs(x) for x in s['roll_pitch_yaw'][:2]) < .12
                                              for s in standing)
                if not stand_good:
                    failure = '站立不合格，未启动行走'
                    break
                c.command(target, yaw)
                commanded = True
            if step % 250 == 0:
                _audit_update(c, d)
            else:
                c.update(d, .002)
            mujoco.mj_step(m, d)
            if step % 25 == 0 or step == int(round(total / .002)) - 1:
                mujoco.mj_forward(m, d)
                state = c.state(d)
                state['time'] = float(d.time)
                state['payload_local'] = ((d.xpos[payload] - d.site_xpos[tray]) @ d.site_xmat[tray].reshape(3, 3)).tolist()
                state['payload_speed'] = float(np.linalg.norm(d.qvel[-6:-3]))
                state['nonfoot_terrain_contacts'] = 0
                state['proximal_terrain_contacts'] = 0
                state['distal_mesh_contacts'] = []
                state['foot_barrier_contacts'] = [0] * 4
                for contact_id in range(d.ncon):
                    contact = d.contact[contact_id]
                    g1, g2 = int(contact.geom1), int(contact.geom2)
                    for robot_geom, other_geom in [(g1, g2), (g2, g1)]:
                        if m.body_rootid[m.geom_bodyid[robot_geom]] == c.base and m.geom_bodyid[other_geom] == 0:
                            force = np.zeros(6)
                            mujoco.mj_contactForce(m, d, contact_id, force)
                            if force[0] > 1.:
                                if robot_geom not in c.feet:
                                    state['nonfoot_terrain_contacts'] += 1
                                    distances = np.linalg.norm(d.geom_xpos[c.feet] - contact.pos, axis=1)
                                    nearest = int(np.argmin(distances))
                                    same_body = m.geom_bodyid[robot_geom] == m.geom_bodyid[c.feet[nearest]]
                                    if same_body and distances[nearest] < 2 * c.radius[nearest]:
                                        state['distal_mesh_contacts'].append({
                                            'body': mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, int(m.geom_bodyid[robot_geom])),
                                            'geom_id': robot_geom, 'normal_force': float(force[0]),
                                            'position': contact.pos.tolist(), 'distance_to_foot': float(distances[nearest])})
                                    else:
                                        state['proximal_terrain_contacts'] += 1
                                elif mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, other_geom) == 'low_barrier':
                                    state['foot_barrier_contacts'][list(c.feet).index(robot_geom)] += 1
                state['arm_error_max'] = float(np.max(np.abs(d.qpos[c.arm_qids] - ARM_HOME))) if c.arm_qids else None
                log.write(json.dumps(state, ensure_ascii=False) + '\n')
                samples.append(state)
                if state['phase'] != phase_last:
                    records.append({'time': state['time'], 'phase': state['phase'], 'x': state['base_pos'][0], 'steps': c.steps})
                    phase_last = state['phase']
                if not np.isfinite(d.qpos).all() or state['base_pos'][2] < .5 * c.height or max(abs(x) for x in state['roll_pitch_yaw'][:2]) > .6:
                    failure = '状态非有限或跌倒，停止并保留日志'
                    break
                if commanded and c.at_target(d):
                    if stop_start is None:
                        stop_start = d.time
                    if d.time - stop_start >= 5.:
                        break
                else:
                    stop_start = None
    final = samples[-1]
    stand = [s for s in samples if 3. <= s['time'] <= 5.001]
    stand_pass = bool(final['time'] >= 4.99 and stand and all(s['qpos_finite'] and s['base_pos'][2] > .75 * c.height and
                      max(abs(x) for x in s['roll_pitch_yaw'][:2]) < .12 and
                      sum(f > 1. for f in s['foot_normal_forces']) >= 3 for s in stand))
    load_pass = all(abs(s['payload_local'][0]) < .07 and abs(s['payload_local'][1]) < .06 and
                    .008 < s['payload_local'][2] < .03 for s in samples if s['time'] > .2)
    # 原 Spot 小腿 mesh 的脚跟区域也会触地；保留并单独报告，不冒充命名足球。
    body_contact_pass = not any(s['proximal_terrain_contacts'] for s in samples)
    distal = [contact for s in samples for contact in s['distal_mesh_contacts']]
    crossed = (all(p[0] > .48 + radius for p, radius in zip(final['foot_positions'], c.radius))
               if obstacle else None)
    walk_pass = bool(commanded and stop_start is not None and final['time'] - stop_start >= 5. - .01)
    liftoffs = [sum(samples[j - 1]['foot_normal_forces'][i] > 1. and s['foot_normal_forces'][i] <= 1.
                    for j, s in enumerate(samples) if j > 0 and s['time'] > 5.) for i in range(4)]
    result = {'model': info['source'], 'kind': kind, 'native_scene': True, 'prefix': prefix,
              'mujoco_version': mujoco.__version__, 'obstacle': c.terrain,
              'payload_mass_kg': .05, 'original_inertia_preserved': True,
              'runtime_actual_state_write': False, 'actuation': '12 motors' if kind == 'go2' else '12 leg position kp500 kv40 + 7 home arm position',
              'stand_pass': stand_pass, 'walk_pass': walk_pass,
              'payload_pass': load_pass, 'stand_only': stand_only, 'body_contact_pass': body_contact_pass,
              'barrier_crossed_all_feet': crossed, 'foot_liftoffs': liftoffs,
              'named_foot_spheres_only': not any(s['nonfoot_terrain_contacts'] for s in samples),
              'nonfoot_contact_samples': sum(s['nonfoot_terrain_contacts'] > 0 for s in samples),
              'proximal_contact_samples': sum(s['proximal_terrain_contacts'] > 0 for s in samples),
              'distal_mesh_contact_max_force_N': max((v['normal_force'] for v in distal), default=0.),
              'distal_mesh_contact_max_distance_m': max((v['distance_to_foot'] for v in distal), default=0.),
              'contact_acceptance': '允许原足球以及同一末端小腿 body 内距足球中心小于两倍半径的原始网格接触；不允许近端腿部或躯干触地',
              'foot_touched_barrier': [any(s['foot_barrier_contacts'][i] for s in samples) for i in range(4)],
              'stop_hold_seconds': float(final['time'] - stop_start) if stop_start is not None else 0.,
              'final_speed_mps': float(np.linalg.norm(final['base_velocity'][:3])),
              'all_pass': bool(stand_pass and load_pass and body_contact_pass and
                               (stand_only or (walk_pass and min(liftoffs) >= 1 and (not obstacle or crossed)))),
              'failure': failure, 'simulation_seconds': final['time'], 'wall_seconds': time.perf_counter() - begin,
              'displacement_x': final['base_pos'][0] - start[0],
              'displacement_xy': float(np.linalg.norm(np.array(final['base_pos'][:2]) - start[:2])),
              'max_roll_pitch_rad': [max(abs(s['roll_pitch_yaw'][i]) for s in samples) for i in range(2)],
              'z_range': [min(s['base_pos'][2] for s in samples), max(s['base_pos'][2] for s in samples)],
              'final': final, 'phases': records, 'control_log': str(path.with_suffix('.jsonl'))}
    path.with_suffix('.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    brief = {k: v for k, v in result.items() if k not in ['phases', 'final']}
    brief['final'] = {k: final[k] for k in ['base_pos', 'roll_pitch_yaw', 'error_xy', 'foot_normal_forces', 'payload_local', 'phase', 'steps', 'arm_error_max']}
    print(json.dumps(brief, ensure_ascii=False, indent=2), flush=True)
    return result


def contracts():
    from legged import MODEL_PATHS
    root = ET.Element('mujoco', model='prefix_contracts')
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    infos = [append_legged(root, 'go2', 'alpha/', [1., 2., .27], .4),
             append_legged(root, 'spot', 'beta:', [-1., -2., .46], -.3)]
    m = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding='unicode'))
    d = mujoco.MjData(m)
    controllers = []
    for kind, prefix, info in zip(['go2', 'spot'], ['alpha/', 'beta:'], infos):
        c = LeggedController(m, d, prefix, kind)
        controllers.append(c)
        d.qpos[c.qids] = HOME_LEGS[kind]
        if c.arm_qids:
            d.qpos[c.arm_qids] = ARM_HOME
        original = mujoco.MjModel.from_xml_path(str(MODEL_PATHS[kind]))
        for b in range(1, original.nbody):
            name = mujoco.mj_id2name(original, mujoco.mjtObj.mjOBJ_BODY, b)
            merged = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, prefix + name)
            for field in ['body_mass', 'body_inertia', 'body_ipos', 'body_iquat']:
                assert np.allclose(getattr(m, field)[merged], getattr(original, field)[b]), (kind, name, field)
        assert len(c.aids) == 12
        if kind == 'spot':
            assert np.allclose(m.actuator_gainprm[c.aids, 0], 500.)
            assert np.allclose(m.actuator_biasprm[c.aids, 2], -40.)
    mujoco.mj_forward(m, d)
    for c in controllers:
        before = d.qpos.copy(), d.qvel.copy(), d.ctrl.copy()
        c.reset(d)
        assert all(np.array_equal(a, b) for a, b in zip(before, [d.qpos, d.qvel, d.ctrl]))
        assert np.allclose(d.xpos[c.base], m.body_pos[c.base])
        c.command(d.xpos[c.base, :2], c.yaw)
        _audit_update(c, d)
        assert c.at_target(d), '零位移命令应允许到位'
        c.command(d.xpos[c.base, :2] + [.1, 0.], 0.)
        _audit_update(c, d)
    result = {'pass': True, 'prefixes': ['alpha/', 'beta:'], 'original_inertia_preserved': True,
              'root_world_position_preserved': True, 'only_own_ctrl_written': True,
              'actual_state_unchanged_by_reset_update': True, 'source_models': [i['source'] for i in infos]}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / 'contracts.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--kind', choices=['go2', 'spot'], default='go2')
    parser.add_argument('--obstacle', action='store_true')
    parser.add_argument('--stand-only', action='store_true')
    parser.add_argument('--duration', type=float, default=160.)
    parser.add_argument('--tag', default='run')
    parser.add_argument('--prefix', default='robot_')
    parser.add_argument('--yaw', type=float, default=0.)
    parser.add_argument('--distance', type=float, default=.7)
    parser.add_argument('--contracts', action='store_true')
    args = parser.parse_args()
    if args.contracts:
        contracts()
    else:
        result = run(args.kind, args.obstacle, args.stand_only, args.duration, args.tag, args.prefix, args.yaw, args.distance)
        raise SystemExit(0 if result['all_pass'] else 1)
