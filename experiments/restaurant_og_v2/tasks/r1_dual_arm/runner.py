"""R1 05 task acceptance on a unified world, no legacy runtime.run."""
import json
from pathlib import Path
import mujoco
import numpy as np
from scenes.base import ROOT,sha256
from scenes.r1_lab import R1LabScene
from robots.r1pro.dual_arm import R1DualArmController
from robots.components.r1_dual_arm import *
from sim.base_world import ControlWorld

def run(output, seconds=23.):
    out=Path(output)
    out.mkdir(parents=True,exist_ok=True)
    result_path=out/'result.json'
    scene=R1LabScene().build(out)
    SCENE=scene.xml_path
    HERE=out
    (out/'control_map.json').write_bytes((ROOT/'r1pro_demo/control_map.json').read_bytes())
    video_path=None
    model = mujoco.MjModel.from_xml_path(str(SCENE))
    data = mujoco.MjData(model)
    groups = json.loads((HERE / 'control_map.json').read_text())
    actuators = {name: model.actuator('servo_' + name).id for names in groups.values() for name in names}
    joints = {side: [model.joint(f'{side}_arm_joint{i}').id for i in range(1, 8)] for side in SIDES}
    sites = {side: model.site(f'{side}_gripper_tcp').id for side in SIDES}
    controller=R1DualArmController(model,data,groups)
    world=ControlWorld(model,data,[controller])
    ik_errors=controller.ik_errors
    mujoco.mj_forward(model, data)
    initial_boxes = {side: data.body(f'{side}_object').xpos.copy() for side in SIDES}
    samples = []
    physical_states = []
    stats = {side: {'max_height': 0.0, 'both_pad_contact_samples': 0, 'lift_contact_samples': 0, 'carry_contact_samples': 0, 'minimum_tcp_error_at_close': 10.0, 'maximum_servo_tracking_error': 0.0} for side in SIDES}
    phases_seen = []
    max_speed = 0.0
    max_object_step = 0.0
    last_box = {side: initial_boxes[side].copy() for side in SIDES}
    max_base_displacement = 0.0
    starts = [start for start, _ in TIMELINE]
    for step in range(int(seconds / model.opt.timestep)):
        phase = phase_at(data.time)
        if not phases_seen or phases_seen[-1] != phase:
            phases_seen.append(phase)
        before=(data.qpos.tobytes(),data.qvel.tobytes(),data.ctrl.tobytes())
        commands=world.compute()
        assert before==(data.qpos.tobytes(),data.qvel.tobytes(),data.ctrl.tobytes())
        world.apply(commands)
        for side in SIDES:
            qids=model.jnt_qposadr[joints[side]]
            aids=[actuators[f'{side}_arm_joint{i}'] for i in range(1,8)]
            stats[side]['maximum_servo_tracking_error']=max(stats[side]['maximum_servo_tracking_error'],float(np.max(np.abs(data.qpos[qids]-data.ctrl[aids]))))
        world.integrate()
        if not np.all(np.isfinite(data.qpos)):
            raise RuntimeError(f'Non-finite simulation state at t={data.time:.3f}')
        if step % 25 == 0:
            entry = {'t': round(data.time, 3), 'phase': phase, 'objects': {}, 'tcp': {}, 'tcp_z_axis': {}, 'pad_centers': {}, 'contacts': {}, 'base': np.round([data.qpos[model.jnt_qposadr[model.joint(name).id]] for name in groups['base']], 5).tolist()}
            for side, site in sites.items():
                pos = data.body(f'{side}_object').xpos.copy()
                pads = contacts(model, data, side)
                both = all(pads)
                entry['objects'][side] = np.round(pos, 5).tolist()
                entry['tcp'][side] = np.round(data.site_xpos[site], 5).tolist()
                entry['tcp_z_axis'][side] = np.round(data.site_xmat[site].reshape(3, 3)[:, 2], 4).tolist()
                entry['pad_centers'][side] = [np.round(data.geom(f'{side}_gripper_finger_link{i}_pad').xpos, 5).tolist() for i in (1, 2)]
                entry['contacts'][side] = pads
                stats[side]['max_height'] = max(stats[side]['max_height'], float(pos[2]))
                stats[side]['both_pad_contact_samples'] += int(both)
                stats[side]['lift_contact_samples'] += int(both and phase == 'lift' and (pos[2] > initial_boxes[side][2] + 0.055))
                stats[side]['carry_contact_samples'] += int(both and phase == 'carry' and (pos[2] > initial_boxes[side][2] + 0.055))
                if phase == 'close':
                    stats[side]['minimum_tcp_error_at_close'] = min(stats[side]['minimum_tcp_error_at_close'], float(np.linalg.norm(data.site_xpos[site] - pos - [0, 0, 0.015])))
                max_object_step = max(max_object_step, float(np.linalg.norm(pos - last_box[side])))
                last_box[side] = pos
            samples.append(entry)
            physical_states.append((data.qpos.copy(), data.qvel.copy(), data.ctrl.copy()))
            max_base_displacement = max(max_base_displacement, abs(entry['base'][0]))
            max_speed = max(max_speed, float(np.max(np.abs(data.qvel))))
    outcome = {}
    for side in SIDES:
        s = stats[side]
        final = samples[-1]['objects'][side]
        carried = s['carry_contact_samples'] > 4 and any((sample['objects'][side][0] < initial_boxes[side][0] - 0.055 for sample in samples if sample['phase'] == 'carry'))
        placed = abs(final[0] - 0.16) < 0.05 and abs(final[1] - initial_boxes[side][1]) < 0.055 and (abs(final[2] - (TABLE_TOP + 0.025)) < 0.04) and (not any(samples[-1]['contacts'][side]))
        outcome[side] = {'lifted_by_two_finger_contact': s['lift_contact_samples'] > 4, 'carried_with_contact': bool(carried), 'placed_and_released': bool(placed), 'final_object_position': final, **s}
        outcome[side]['success'] = bool(outcome[side]['lifted_by_two_finger_contact'] and carried and placed)
    result = {'success': all((x['success'] for x in outcome.values())), 'model_compiled': True, 'links': 43, 'meshes': model.nmesh, 'joints': model.njnt, 'actuators': model.nu, 'cameras': model.ncam, 'camera_names': [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_CAMERA, i) for i in range(model.ncam)], 'base_model': '3-DOF Cartesian position servo; NOT a wheeled dynamics controller', 'base': {'start': samples[0]['base'], 'final': samples[-1]['base'], 'max_abs_x': max_base_displacement, 'target_x': BASE_GOAL, 'shelf_to_chassis_proxy_lateral_clearance_m': 0.045}, 'ik_waypoint_position_errors_m': ik_errors, 'physics': {'time_step': model.opt.timestep, 'duration': round(data.time, 3), 'max_abs_qvel': max_speed, 'max_sampled_object_displacement_per_0.05s': max_object_step}, 'phases_seen': phases_seen, 'arms': outcome, 'trace_sample_period_s': 0.05, 'trace': samples}
    if physical_states:
        np.savez_compressed(HERE / 'trajectory.npz', time=np.asarray([s['t'] for s in samples]), qpos=np.asarray([s[0] for s in physical_states]), qvel=np.asarray([s[1] for s in physical_states]), ctrl=np.asarray([s[2] for s in physical_states]))
    result['execution_mode']='native robots + ControlWorld / preserved 05 trajectory profile'
    result['physics_steps']=world.physics_steps
    result['source_sha256']={str(p.relative_to(ROOT)):sha256(p) for p in [Path(__file__),ROOT/'robots/r1pro/dual_arm.py',ROOT/'robots/components/r1_dual_arm.py',ROOT/'sim/base_world.py']}
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'trace'}, indent=2, ensure_ascii=False))
    return result
