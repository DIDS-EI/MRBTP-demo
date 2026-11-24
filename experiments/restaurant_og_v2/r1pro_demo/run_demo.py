"""Actuator-only dual-hand physical pick/place of two free boxes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import mujoco
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
SCENE = HERE / "r1pro_scene.xml"
SIDES = ("left", "right")
TABLE_TOP = 0.72
BASE_GOAL = 0.10
# Each waypoint is an actuator target, never a box pose or a constraint switch.
TIMELINE = ((0.0, "settle"), (0.6, "base_move"), (2.0, "approach"),
            (5.0, "descend"), (8.0, "close"), (9.5, "lift"),
            (12.0, "carry"), (15.0, "lower"), (18.0, "release"),
            (19.5, "retreat"), (22.5, "done"))
END_TIME = 23.0
POSITIONS = {"approach": (0.25, 0.85), "descend": (0.25, 0.76),
             "close": (0.25, 0.76), "lift": (0.25, 0.88),
             "carry": (0.16, 0.88), "lower": (0.16, 0.76),
             "release": (0.16, 0.76), "retreat": (0.11, 0.85),
             "done": (0.11, 0.85)}


def phase_at(t):
    return next(name for start, name in reversed(TIMELINE) if t >= start)


def target(side, phase):
    x, z = POSITIONS[phase]
    y = 0.37 if side == "left" else -0.37
    # Right wrist carries a 4-6 cm lateral servo bias at the lower shelf.
    # Apply a control-target correction; never edit the free box state.
    if side == "right" and phase in ("lower", "release"):
        y += 0.04
    return np.array([x, y, z])


def contacts(model, data, side):
    box = model.geom(f"{side}_object_geom").id
    pads = [model.geom(f"{side}_gripper_finger_link{i}_pad").id for i in (1, 2)]
    return [any((c.geom1 == pad and c.geom2 == box) or
                (c.geom2 == pad and c.geom1 == box) for c in data.contact)
            for pad in pads]


def plan_waypoints(model, joints, sites):
    """Solve robot-only kinematics on a separate MjData, without advancing physics."""
    planning = mujoco.MjData(model)
    planning.qpos[model.jnt_qposadr[model.joint("base_x").id]] = BASE_GOAL
    mujoco.mj_forward(model, planning)
    waypoints = {}
    errors = {}
    for side in SIDES:
        ids = joints[side]
        qadr = model.jnt_qposadr[ids]
        lower = model.jnt_range[ids, 0] + 0.008
        upper = model.jnt_range[ids, 1] - 0.008
        q = np.clip(np.zeros(7), lower, upper)
        waypoints[side] = {"base_move": q.copy(), "settle": q.copy()}
        errors[side] = {}
        for phase in ("approach", "descend", "lift", "carry", "lower", "retreat"):
            xyz = target(side, phase)
            previous = q.copy()

            def residual(candidate):
                planning.qpos[qadr] = candidate
                mujoco.mj_forward(model, planning)
                rotation = planning.site_xmat[sites[side]].reshape(3, 3)
                return np.r_[planning.site_xpos[sites[side]] - xyz,
                             0.18 * (rotation - np.eye(3)).ravel(),
                             0.003 * (candidate - previous)]

            fit = least_squares(residual, q, bounds=(lower, upper), max_nfev=180)
            residual(fit.x)
            error = float(np.linalg.norm(planning.site_xpos[sites[side]] - xyz))
            errors[side][phase] = round(error, 5)
            if error > 0.02:
                raise RuntimeError(f"{side} {phase}: IK target error {error:.3f} m")
            q = fit.x.copy()
            waypoints[side][phase] = q.copy()
        for phase, reference in (("close", "descend"), ("release", "lower"), ("done", "retreat")):
            waypoints[side][phase] = waypoints[side][reference].copy()
    return waypoints, errors


def blend(t, start, end):
    x = np.clip((t - start) / (end - start), 0.0, 1.0)
    return x * x * (3 - 2 * x)


def render_trace(samples, outcome, path):
    """Encode an honest 2-D projection of recorded simulated positions and contacts."""
    import imageio.v2 as imageio
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default()
    success = all(x["success"] for x in outcome.values())
    with imageio.get_writer(str(path), fps=8, codec="libx264", quality=7,
                            macro_block_size=16, output_params=["-pix_fmt", "yuv420p"]) as writer:
        for sample in samples[::2]:  # 0.10 s between frames; play at 8 fps.
            image = Image.new("RGB", (800, 480), (245, 247, 250))
            draw = ImageDraw.Draw(image)
            draw.text((24, 18), "R1Pro  |  recorded MuJoCo positions & pad contacts", fill=(18, 32, 48), font=font)
            draw.text((24, 40), f"t={sample['t']:.2f}s  phase={sample['phase']}  success={success}",
                      fill=(110, 38, 38) if not success else (20, 105, 60), font=font)
            for n, side in enumerate(SIDES):
                cx, cy = 210 + 390 * n, 235
                draw.text((cx - 150, 76), f"{side.upper()} | top / side projection", fill=(30, 50, 70), font=font)
                draw.rectangle((cx - 158, 94, cx + 158, 280), outline=(160, 180, 190), width=2)
                # Top view: x increases right; y increases upward.
                draw.rectangle((cx - 137, 135, cx + 135, 257), fill=(215, 203, 184))
                ox, oy, oz = sample["objects"][side]
                tx, ty, tz = sample["tcp"][side]
                sx = lambda x: cx - 85 + int(470 * x)
                sy = lambda y: cy - int(310 * (y - (0.37 if side == "left" else -0.37)))
                draw.ellipse((sx(ox)-9, sy(oy)-9, sx(ox)+9, sy(oy)+9),
                             fill=(231, 135, 53) if side == "left" else (53, 142, 216))
                draw.ellipse((sx(tx)-6, sy(ty)-6, sx(tx)+6, sy(ty)+6), fill=(36, 54, 57))
                draw.line((sx(tx), sy(ty), sx(ox), sy(oy)), fill=(104, 112, 118), width=1)
                draw.text((cx - 147, 290), "side:  z=0.72 shelf line;  box=o, TCP=+", fill=(68, 78, 86), font=font)
                draw.line((cx - 145, 395, cx + 145, 395), fill=(127, 95, 64), width=4)
                draw.ellipse((sx(ox)-7, 395-int((oz-TABLE_TOP)*530)-7,
                              sx(ox)+7, 395-int((oz-TABLE_TOP)*530)+7),
                             fill=(231, 135, 53) if side == "left" else (53, 142, 216))
                py = 395 - int((tz - TABLE_TOP) * 530)
                draw.line((sx(tx)-7, py, sx(tx)+7, py), fill=(36, 54, 57), width=3)
                draw.line((sx(tx), py-7, sx(tx), py+7), fill=(36, 54, 57), width=3)
                draw.text((cx - 145, 426), f"pads={sample['contacts'][side]}  box_z={oz:.3f}",
                          fill=(30, 50, 70), font=font)
            writer.append_data(np.asarray(image))


def run(seconds, result_path, video_path=None):
    model = mujoco.MjModel.from_xml_path(str(SCENE))
    data = mujoco.MjData(model)
    groups = json.loads((HERE / "control_map.json").read_text())
    actuators = {name: model.actuator("servo_" + name).id
                 for names in groups.values() for name in names}
    joints = {side: [model.joint(f"{side}_arm_joint{i}").id for i in range(1, 8)] for side in SIDES}
    sites = {side: model.site(f"{side}_gripper_tcp").id for side in SIDES}
    waypoints, ik_errors = plan_waypoints(model, joints, sites)
    mujoco.mj_forward(model, data)
    initial_boxes = {side: data.body(f"{side}_object").xpos.copy() for side in SIDES}
    samples = []
    physical_states = []
    stats = {side: {"max_height": 0.0, "both_pad_contact_samples": 0,
                    "lift_contact_samples": 0, "carry_contact_samples": 0,
                    "minimum_tcp_error_at_close": 10.0,
                    "maximum_servo_tracking_error": 0.0} for side in SIDES}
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
        if step % 5 == 0:
            data.ctrl[actuators["base_x"]] = BASE_GOAL * blend(data.time, 0.6, 2.0)
            for name in ("base_y", "base_rz", *groups["torso"]):
                data.ctrl[actuators[name]] = 0.0
            phase_index = next(i for i, start in enumerate(starts) if start > data.time) - 1 if data.time < starts[-1] else len(starts)-1
            next_phase = TIMELINE[min(phase_index + 1, len(TIMELINE)-1)][1]
            end = starts[min(phase_index + 1, len(starts)-1)]
            alpha = blend(data.time, starts[phase_index], end) if end > starts[phase_index] else 1.0
            for side in SIDES:
                ids = joints[side]
                site = sites[side]
                qadr = model.jnt_qposadr[ids]
                goal_q = (1-alpha)*waypoints[side][phase] + alpha*waypoints[side][next_phase]
                if phase not in ("settle", "base_move"):
                    xyz = (1-alpha)*target(side, phase) + alpha*target(side, next_phase)
                    jpos = np.zeros((3, model.nv))
                    jrot = np.zeros((3, model.nv))
                    mujoco.mj_jacSite(model, data, jpos, jrot, site)
                    dofs = model.jnt_dofadr[ids]
                    j = np.vstack((jpos[:, dofs], 0.18*jrot[:, dofs]))
                    rotation = data.site_xmat[site].reshape(3, 3)
                    error = np.r_[xyz - data.site_xpos[site],
                                  0.18*Rotation.from_matrix(rotation.T).as_rotvec()]
                    correction = j.T @ np.linalg.solve(j @ j.T + np.eye(6)*0.012, error)
                    goal_q += np.clip(correction, -0.025, 0.025)
                for jid, value in zip(ids, goal_q):
                    name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, jid)
                    data.ctrl[actuators[name]] = np.clip(value, *model.jnt_range[jid])
                # Fully closed q=0 has a 28 mm pad gap around the 32 mm box.
                opening = 0.033 if phase not in ("close", "lift", "carry", "lower") else 0.0
                for i, value in ((1, opening), (2, -opening)):
                    data.ctrl[actuators[f"{side}_gripper_finger_joint{i}"]] = value
                stats[side]["maximum_servo_tracking_error"] = max(
                    stats[side]["maximum_servo_tracking_error"],
                    float(np.max(np.abs(data.qpos[qadr] - goal_q))))
        mujoco.mj_step(model, data)
        if not np.all(np.isfinite(data.qpos)):
            raise RuntimeError(f"Non-finite simulation state at t={data.time:.3f}")
        if step % 25 == 0:
            entry = {"t": round(data.time, 3), "phase": phase, "objects": {},
                     "tcp": {}, "tcp_z_axis": {}, "pad_centers": {}, "contacts": {},
                     "base": np.round([data.qpos[model.jnt_qposadr[model.joint(name).id]]
                                       for name in groups["base"]], 5).tolist()}
            for side, site in sites.items():
                pos = data.body(f"{side}_object").xpos.copy()
                pads = contacts(model, data, side)
                both = all(pads)
                entry["objects"][side] = np.round(pos, 5).tolist()
                entry["tcp"][side] = np.round(data.site_xpos[site], 5).tolist()
                entry["tcp_z_axis"][side] = np.round(data.site_xmat[site].reshape(3, 3)[:, 2], 4).tolist()
                entry["pad_centers"][side] = [np.round(data.geom(f"{side}_gripper_finger_link{i}_pad").xpos, 5).tolist() for i in (1, 2)]
                entry["contacts"][side] = pads
                stats[side]["max_height"] = max(stats[side]["max_height"], float(pos[2]))
                stats[side]["both_pad_contact_samples"] += int(both)
                stats[side]["lift_contact_samples"] += int(both and phase == "lift" and pos[2] > initial_boxes[side][2] + 0.055)
                stats[side]["carry_contact_samples"] += int(both and phase == "carry" and pos[2] > initial_boxes[side][2] + 0.055)
                if phase == "close":
                    stats[side]["minimum_tcp_error_at_close"] = min(
                        stats[side]["minimum_tcp_error_at_close"],
                        float(np.linalg.norm(data.site_xpos[site] - pos - [0, 0, 0.015])))
                max_object_step = max(max_object_step, float(np.linalg.norm(pos - last_box[side])))
                last_box[side] = pos
            samples.append(entry)
            physical_states.append((data.qpos.copy(), data.qvel.copy(), data.ctrl.copy()))
            max_base_displacement = max(max_base_displacement, abs(entry["base"][0]))
            max_speed = max(max_speed, float(np.max(np.abs(data.qvel))))
    outcome = {}
    for side in SIDES:
        s = stats[side]
        final = samples[-1]["objects"][side]
        carried = s["carry_contact_samples"] > 4 and any(
            sample["objects"][side][0] < initial_boxes[side][0]-0.055
            for sample in samples if sample["phase"] == "carry")
        placed = (abs(final[0]-0.16) < 0.05 and abs(final[1]-initial_boxes[side][1]) < 0.055
                  and abs(final[2]-(TABLE_TOP+0.025)) < 0.04
                  and not any(samples[-1]["contacts"][side]))
        outcome[side] = {"lifted_by_two_finger_contact": s["lift_contact_samples"] > 4,
                         "carried_with_contact": bool(carried),
                         "placed_and_released": bool(placed), "final_object_position": final,
                         **s}
        outcome[side]["success"] = bool(outcome[side]["lifted_by_two_finger_contact"]
                                         and carried and placed)
    result = {"success": all(x["success"] for x in outcome.values()),
              "model_compiled": True, "links": 43, "meshes": model.nmesh,
              "joints": model.njnt, "actuators": model.nu, "cameras": model.ncam,
              "camera_names": [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_CAMERA, i)
                               for i in range(model.ncam)],
              "base_model": "3-DOF Cartesian position servo; NOT a wheeled dynamics controller",
              "base": {"start": samples[0]["base"], "final": samples[-1]["base"],
                       "max_abs_x": max_base_displacement, "target_x": BASE_GOAL,
                       "shelf_to_chassis_proxy_lateral_clearance_m": 0.045},
              "ik_waypoint_position_errors_m": ik_errors,
              "physics": {"time_step": model.opt.timestep, "duration": round(data.time, 3),
                          "max_abs_qvel": max_speed,
                          "max_sampled_object_displacement_per_0.05s": max_object_step},
              "phases_seen": phases_seen, "arms": outcome, "trace_sample_period_s": 0.05,
              "trace": samples}
    if result['success']:
        np.savez_compressed(HERE / 'trajectory.npz',
                            time=np.asarray([s['t'] for s in samples]),
                            qpos=np.asarray([s[0] for s in physical_states]),
                            qvel=np.asarray([s[1] for s in physical_states]),
                            ctrl=np.asarray([s[2] for s in physical_states]))
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    if video_path:
        render_trace(samples, outcome, video_path)
    print(json.dumps({k: v for k, v in result.items() if k != "trace"}, indent=2, ensure_ascii=False))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=END_TIME)
    parser.add_argument("--result", type=Path, default=HERE / "result.json")
    parser.add_argument("--video", type=Path, default=None,
                        help="Encode a labeled 2-D projection of sampled physical positions")
    args = parser.parse_args()
    run(args.seconds, args.result, args.video)
