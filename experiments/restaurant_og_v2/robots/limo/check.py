"""Physical sanity checks for the LIMO MuJoCo model (runs on macOS CPU).

python -m robots.limo.check [--render out.png]

Checks: settles on its wheels without tipping; drives straight at the commanded
speed; turns in place by skid steering; reaches a sequence of waypoints within
tolerance; two LIMOs collide physically instead of passing through each other.
"""
import argparse
import json
import math
import time

import mujoco
import numpy as np

from . import model as M
from .controller import LimoDriveBase


def _run(m, d, bases, until, limit, dt_ctrl=.02):
    steps = max(1, round(dt_ctrl / m.opt.timestep))
    t0 = d.time
    while d.time - t0 < limit:
        for b in bases:
            b.update(d, dt_ctrl)
        mujoco.mj_step(m, d, nstep=steps)
        if until():
            return d.time - t0
    return None


def check(render=None):
    report = {}
    m = mujoco.MjModel.from_xml_string(M.standalone_xml([("limo0", (0.0, 0.0), 0.0)]))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    b = LimoDriveBase(m, d, "limo0")
    mujoco.mj_step(m, d, nstep=500)
    z_settle = float(d.qpos[b.qadr + 2])
    report["settle"] = dict(base_link_z=round(z_settle, 4), tilt_deg=round(math.degrees(b.tilt(d)), 3),
                            total_mass=round(float(m.body_subtreemass[b.body]), 3))

    # straight line: 2 m at max_v
    wall = time.perf_counter()
    b.command((2.0, 0.0), 0.0)
    t = _run(m, d, [b], lambda: b.arrived(d), 30)
    p = b.position(d)
    report["straight_2m"] = dict(sim_s=round(t or -1, 2), err_m=round(float(np.linalg.norm(p - [2, 0])), 4),
                                 yaw_err_deg=round(math.degrees(b._wrap(b.yaw(d))), 2))

    # turn in place by 90 deg
    b.command(b.position(d), math.pi / 2)
    t = _run(m, d, [b], lambda: b.arrived(d), 20)
    report["turn_90"] = dict(sim_s=round(t or -1, 2), drift_m=round(float(np.linalg.norm(b.position(d) - p)), 4),
                             yaw_err_deg=round(math.degrees(b._wrap(math.pi / 2 - b.yaw(d))), 2))

    # waypoint square
    errs, times, max_tilt = [], [], 0.0
    for wp in [(2.0, 1.5), (0.0, 1.5), (0.0, 0.0), (1.0, -1.0)]:
        b.command(wp, None)
        tilt = [0.0]

        def done():
            tilt[0] = max(tilt[0], b.tilt(d))
            return b.arrived(d)
        t = _run(m, d, [b], done, 40)
        times.append(round(t or -1, 2))
        errs.append(round(float(np.linalg.norm(b.position(d) - wp)), 4))
        max_tilt = max(max_tilt, tilt[0])
    report["waypoints"] = dict(sim_s=times, err_m=errs, max_tilt_deg=round(math.degrees(max_tilt), 2))
    report["wall_s_per_sim_s"] = round((time.perf_counter() - wall) / max(d.time, 1e-9), 4)

    # two LIMOs driving head-on must make contact, not interpenetrate
    m2 = mujoco.MjModel.from_xml_string(M.standalone_xml([("a", (-1.0, 0.0), 0.0), ("b", (1.0, 0.0), math.pi)]))
    d2 = mujoco.MjData(m2)
    mujoco.mj_forward(m2, d2)
    ba, bb = LimoDriveBase(m2, d2, "a"), LimoDriveBase(m2, d2, "b")
    ba.command((1.0, 0.0), None)
    bb.command((-1.0, 0.0), None)
    _run(m2, d2, [ba, bb], lambda: False, 6)
    gap = float(np.linalg.norm(ba.position(d2) - bb.position(d2)))
    report["head_on"] = dict(center_gap_m=round(gap, 3), blocked=bool(gap > 2 * M.CHASSIS_HALF[0] - .02))

    if render:
        r = mujoco.Renderer(m2, 720, 1280)
        cam = mujoco.MjvCamera()
        cam.lookat[:] = [0, 0, .1]
        cam.distance, cam.azimuth, cam.elevation = 1.4, 135, -25
        r.update_scene(d2, cam)
        from PIL import Image
        Image.fromarray(r.render()).save(render)
        report["render"] = render
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render")
    print(json.dumps(check(ap.parse_args().render), indent=2))
