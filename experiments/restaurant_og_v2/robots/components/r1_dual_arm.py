"""Preserved 05 laboratory control helpers; no physics clock or builder."""
import argparse
import json
import mujoco
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
SIDES = ('left', 'right')
TABLE_TOP = 0.72
BASE_GOAL = 0.1
TIMELINE = ((0.0, 'settle'), (0.6, 'base_move'), (2.0, 'approach'), (5.0, 'descend'), (8.0, 'close'), (9.5, 'lift'), (12.0, 'carry'), (15.0, 'lower'), (18.0, 'release'), (19.5, 'retreat'), (22.5, 'done'))
END_TIME = 23.0
POSITIONS = {'approach': (0.25, 0.85), 'descend': (0.25, 0.76), 'close': (0.25, 0.76), 'lift': (0.25, 0.88), 'carry': (0.16, 0.88), 'lower': (0.16, 0.76), 'release': (0.16, 0.76), 'retreat': (0.11, 0.85), 'done': (0.11, 0.85)}

def phase_at(t):
    return next((name for start, name in reversed(TIMELINE) if t >= start))

def target(side, phase):
    x, z = POSITIONS[phase]
    y = 0.37 if side == 'left' else -0.37
    if side == 'right' and phase in ('lower', 'release'):
        y += 0.04
    return np.array([x, y, z])

def contacts(model, data, side):
    box = model.geom(f'{side}_object_geom').id
    pads = [model.geom(f'{side}_gripper_finger_link{i}_pad').id for i in (1, 2)]
    return [any((c.geom1 == pad and c.geom2 == box or (c.geom2 == pad and c.geom1 == box) for c in data.contact)) for pad in pads]

def plan_waypoints(model, joints, sites):
    """Solve robot-only kinematics on a separate MjData, without advancing physics."""
    planning = mujoco.MjData(model)
    planning.qpos[model.jnt_qposadr[model.joint('base_x').id]] = BASE_GOAL
    mujoco.mj_forward(model, planning)
    waypoints = {}
    errors = {}
    for side in SIDES:
        ids = joints[side]
        qadr = model.jnt_qposadr[ids]
        lower = model.jnt_range[ids, 0] + 0.008
        upper = model.jnt_range[ids, 1] - 0.008
        q = np.clip(np.zeros(7), lower, upper)
        waypoints[side] = {'base_move': q.copy(), 'settle': q.copy()}
        errors[side] = {}
        for phase in ('approach', 'descend', 'lift', 'carry', 'lower', 'retreat'):
            xyz = target(side, phase)
            previous = q.copy()

            def residual(candidate):
                planning.qpos[qadr] = candidate
                mujoco.mj_forward(model, planning)
                rotation = planning.site_xmat[sites[side]].reshape(3, 3)
                return np.r_[planning.site_xpos[sites[side]] - xyz, 0.18 * (rotation - np.eye(3)).ravel(), 0.003 * (candidate - previous)]
            fit = least_squares(residual, q, bounds=(lower, upper), max_nfev=180)
            residual(fit.x)
            error = float(np.linalg.norm(planning.site_xpos[sites[side]] - xyz))
            errors[side][phase] = round(error, 5)
            if error > 0.02:
                raise RuntimeError(f'{side} {phase}: IK target error {error:.3f} m')
            q = fit.x.copy()
            waypoints[side][phase] = q.copy()
        for phase, reference in (('close', 'descend'), ('release', 'lower'), ('done', 'retreat')):
            waypoints[side][phase] = waypoints[side][reference].copy()
    return (waypoints, errors)

def blend(t, start, end):
    x = np.clip((t - start) / (end - start), 0.0, 1.0)
    return x * x * (3 - 2 * x)
