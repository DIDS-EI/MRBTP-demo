"""独立的无顶家庭场景：统一 mj_step、R1 伺服、Spot 自由基座步态、双 BT。"""
from __future__ import annotations

import argparse
import copy
import heapq
import importlib.util
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
BASELINE = PARENT / "r1pro_demo"
SOURCE = BASELINE / "r1pro_scene.xml"
SPOT_SOURCE = Path.home() / "mywork/mjlab_demo/franka_demos/assets/mujoco_menagerie/boston_dynamics_spot/spot_arm.xml"
LEGGED_SOURCE = PARENT / "baseline/backends/mujoco_hetero/legged.py"
SCENE = HERE / "house.xml"
R1_START = np.array([-1.15, -0.85])
SPOT_START = np.array([1.56, -0.98])
R1_GOAL = np.array([0.0, 0.0])  # navigation docking point before manipulator approach
R1_FINAL = np.array([0.10, 0.0])  # actuator-driven 10 cm stand-off adjustment
SPOT_GOAL = np.array([1.56, 0.12])  # service bay before narrow cabinet, not wall-side dead end
WORK_ORIGIN = np.zeros(2)  # world offset of the validated R1 shelf/grasp primitive
RIGHT_GRASP_X_BIAS = 0.0  # optional millimeter-scale target correction for garden
IK_TOLERANCE = .02  # default unchanged for previous validated baseline
GRIP_CLOSED_OPENING = 0.0  # previous baseline pinches fully closed
GRIP_HOLD_OPENING = 0.0  # per-task grip while carrying; baseline unchanged
TRACK_GRASP_OBJECT = None  # optional real-body visual servo during close/lift
SPOT_WAYPOINT_TOLERANCE = .10  # baseline exact; long gait can override
SPOT_REBASE_STAND_FROM_MEASUREMENT = False  # correct long-route gait drift
ACTIVE_SIDES = ('left','right')  # extended collaboration may operate one safe hand
NAV_BOUNDS = (-2.50,-1.85,2.55,1.85)
SCENE_OBSTACLE_NAMES = None  # garden overrides with its measured wall/furniture proxies
GRID_CLASS = None  # garden adapter clips remote tree proxies before shared A*
OBSTACLES = [
    # x, y, half-x, half-y, half-z, display color; every wall/furniture has a real collision geom.
    ("south_wall", 0, -1.83, 2.55, .07, .45, ".82 .78 .70 1"),  # cutaway wall, not a fake passage
    ("north_wall", 0, 1.83, 2.55, .07, 1.20, ".72 .74 .71 1"),
    ("west_wall", -2.48, 0, .07, 1.83, 1.20, ".69 .73 .72 1"),
    ("east_wall", 2.48, 0, .07, 1.83, 1.20, ".69 .73 .72 1"),
    ("partition_south", .75, -1.14, .075, .69, 1.15, ".75 .77 .73 1"),
    ("partition_north", .75, 1.315, .075, .515, 1.15, ".75 .77 .73 1"),
    ("living_sofa", -1.53, .73, .45, .37, .37, ".36 .55 .52 1"),
    ("living_coffee_table", -.65, .55, .25, .23, .25, ".55 .39 .28 1"),
    ("entry_cabinet", 2.18, 1.49, .16, .19, .53, ".55 .43 .35 1"),
    ("entry_bench", 2.15, 1.01, .14, .16, .28, ".53 .43 .35 1"),
]
# x/y are centers, bottom at z=0; doorway at x=.75, y=-.45..+.80, physically open.


def _legged_module():
    spec = importlib.util.spec_from_file_location("house_legged_readonly", LEGGED_SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_scene():
    root = ET.parse(SOURCE).getroot()
    root.set("model", "r1_spot_roofless_house_not_full_rs_garden")
    root.find("option").set("timestep", "0.002")
    light=root.find('./worldbody/light')
    if light is not None:
        light.set('diffuse','.44 .43 .40');light.set('specular','.035 .035 .035')
    visual=root.find('visual')
    if visual is None:visual=ET.SubElement(root,'visual')
    ET.SubElement(visual,'headlight',ambient='.32 .32 .32',diffuse='.26 .26 .26',specular='.02 .02 .02')
    for mesh in root.findall("./asset/mesh"):
        mesh.set("file", str((BASELINE / mesh.get("file")).resolve()))
    world = root.find("worldbody")
    for element in list(world):
        if element.tag == "light" or element.tag == "body" and element.get("name") == "base_link":
            continue
        world.remove(element)
    r1 = next(body for body in world.findall("body") if body.get("name") == "base_link")
    r1.set("pos", f"{R1_START[0]} {R1_START[1]} 0")
    r1.find("geom[@name='chassis_proxy']").set("contype", "1")
    r1.find("geom[@name='chassis_proxy']").set("conaffinity", "1")
    # URDF 的 43 个原生碰撞 mesh：与对应 link 共体、质量 0，不篡改视觉网格/动力学惯量。
    for body in r1.iter("body"):
        visual = body.find(f"geom[@name='{body.get('name')}_visual']")
        if visual is None:
            continue
        # STL 凸包参与全身与家具/Spot 碰撞 (bit 2)，但不和小盒碰撞；
        # 小盒只与真实手指接触 pad (bit 1)，避免凸包间隙隔空击飞物体。
        ET.SubElement(body, "geom", name=body.get("name") + "_collision", type="mesh",
                      mesh=visual.get("mesh"), pos=visual.get("pos", "0 0 0"),
                      **({"quat": visual.get("quat")} if visual.get("quat") else {}),
                      mass="0", contype="2", conaffinity="0", group="3", rgba="0 0 0 0")
    floor = ET.SubElement(world, "geom", name="floor", type="plane", size="3 2.2 .1",
                          pos="0 0 -.02", rgba=".79 .74 .65 1", friction="1 .01 .001")
    for name, x, y, hx, hy, hz, color in OBSTACLES:
        # Imported sofa/table/shelf visuals are rendered inside this same
        # collision volume; hide only the proxy's pixels, never its collision.
        visual_only=name in ('living_sofa','living_coffee_table','entry_bench','entry_cabinet')
        ET.SubElement(world, "geom", name=name, type="box", pos=f"{x} {y} {hz}",
                      size=f"{hx} {hy} {hz}", rgba="0 0 0 0" if visual_only else color,
                      friction="1 .01 .001",contype="3", conaffinity="3")
    from rs_visuals import append as append_rs_garden
    append_rs_garden(root,OBSTACLES)
    # 操作台位置和两件物体沿用真实接触成功的 R1 基线，不在运行期重写物体位姿。
    for side, y in (("left", .37), ("right", -.37)):
        ET.SubElement(world, "geom", name=f"{side}_shelf", type="box",
                      pos=f".20 {y} .70", size=".17 .075 .02", rgba=".62 .46 .33 1",
                      friction="1.2 .01 .001")
        obj = ET.SubElement(world, "body", name=f"{side}_object", pos=f".25 {y} .747")
        ET.SubElement(obj, "freejoint", name=f"{side}_object_free")
        ET.SubElement(obj, "geom", name=f"{side}_object_geom", type="box",
                      size=".016 .016 .025", mass=".075" if side == "left" else ".045", rgba=".95 .54 .20 1" if side == "left" else ".25 .68 .93 1",
                      friction="2.8 .015 .001", solref=".005 1")
    legged = _legged_module()
    spot = legged.append_legged(root, "spot", "spot_", (*SPOT_START, .46), tray=True, model_path=SPOT_SOURCE)
    spot_collision_class = root.find(".//default[@class='spot_collision']/geom")
    spot_collision_class.set("contype", "3")
    spot_collision_class.set("conaffinity", "3")
    tray = root.find(".//body[@name='spot_tray']")
    tray.find("geom[@name='spot_tray_plate']").set("contype", "3")
    tray.find("geom[@name='spot_tray_plate']").set("conaffinity", "3")
    for name, pos, size in (("tray_front_lip", ".108 0 .027", ".006 .10 .022"),
                            ("tray_back_lip", "-.108 0 .027", ".006 .10 .022"),
                            ("tray_left_lip", "0 .097 .027", ".105 .006 .022"),
                            ("tray_right_lip", "0 -.097 .027", ".105 .006 .022")):
        ET.SubElement(tray, "geom", name=name, type="box", pos=pos, size=size,
                      mass=".02", rgba=".25 .35 .45 1", contype="3", conaffinity="3")
    box = ET.SubElement(world, "body", name="spot_delivery_box",
                        pos=f"{SPOT_START[0]-.07} {SPOT_START[1]} .621")
    ET.SubElement(box, "freejoint", name="spot_delivery_free")
    ET.SubElement(box, "geom", name="spot_delivery_geom", type="box", size=".048 .043 .032",
                  mass=".11", rgba=".97 .69 .27 1", friction="1.5 .02 .001")
    # 固定交接台；配送盒不能瞬移：到站条件必须以实际 free body 和托盘接触判定。
    ET.SubElement(world, "geom", name="handoff_table", type="box", pos="1.08 1.39 .37",
                  size=".21 .16 .37", rgba=".47 .36 .29 1")
    ET.SubElement(world, "camera", name="house_overhead", pos="0 -2.6 7.8",
                  xyaxes="1 0 0 0 .95 .32", fovy="49")
    ET.ElementTree(root).write(SCENE, encoding="utf-8", xml_declaration=True)
    return spot


class Grid:
    """Only static collision boxes are stamped; neither doors nor obstacles can be cleared post hoc."""
    def __init__(self, radius, resolution=.08):
        self.radius, self.res = radius, resolution
        self.xmin, self.ymin = -2.50, -1.85
        self.width, self.height = 64, 47
        self.blocked = np.zeros((self.height, self.width), dtype=bool)
        for _, x, y, hx, hy, _, _ in OBSTACLES:
            for row in range(self.height):
                yy = self.ymin + (row + .5) * self.res
                if abs(yy - y) > hy + radius:
                    continue
                for col in range(self.width):
                    xx = self.xmin + (col + .5) * self.res
                    self.blocked[row, col] |= abs(xx - x) <= hx + radius

    def cell(self, xy):
        return (int(math.floor((xy[1] - self.ymin) / self.res)),
                int(math.floor((xy[0] - self.xmin) / self.res)))

    def xy(self, cell):
        row, col = cell
        return np.array([self.xmin + (col + .5) * self.res,
                         self.ymin + (row + .5) * self.res])

    def free(self, cell):
        r, c = cell
        return 0 <= r < self.height and 0 <= c < self.width and not self.blocked[r, c]

    def path(self, start, goal):
        src, dst = self.cell(start), self.cell(goal)
        if not self.free(src) or not self.free(dst):
            raise ValueError(f"机器人站位处有实体障碍：{src} {dst}")
        queue = [(0., src)]
        cost, previous = {src: 0.}, {}
        while queue:
            _, cur = heapq.heappop(queue)
            if cur == dst:
                break
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == dc == 0:
                        continue
                    nxt = (cur[0]+dr, cur[1]+dc)
                    if not self.free(nxt) or dr and dc and (not self.free((cur[0]+dr, cur[1])) or not self.free((cur[0], cur[1]+dc))):
                        continue
                    new_cost = cost[cur] + math.hypot(dr, dc)
                    if new_cost >= cost.get(nxt, math.inf):
                        continue
                    cost[nxt], previous[nxt] = new_cost, cur
                    heapq.heappush(queue, (new_cost + math.dist(nxt, dst), nxt))
        if dst not in cost:
            raise ValueError(f"真实门洞内路径不连通：{src} -> {dst}")
        cells = [dst]
        while cells[-1] != src:
            cells.append(previous[cells[-1]])
        cells.reverse()
        # Dense cell centers: no string-pull through corner of an occupied cell.
        return [np.asarray(start)] + [self.xy(c) for c in cells[1:-1]] + [np.asarray(goal)]


def _id(model, name, kind=mujoco.mjtObj.mjOBJ_JOINT):
    return mujoco.mj_name2id(model, kind, name)


class Sequence:
    def __init__(self, name, children):
        self.name, self.children, self.index = name, children, 0

    def tick(self, context):
        if self.index == len(self.children):
            return "SUCCESS"
        result = self.children[self.index].tick(context)
        if result == "SUCCESS":
            self.index += 1
            # A successful child must not mark the whole Sequence successful
            # before every later physical predicate has actually been ticked.
            return "SUCCESS" if self.index == len(self.children) else "RUNNING"
        return result


class Navigate:
    def __init__(self, name, robot, route, resource):
        self.name, self.robot, self.route, self.resource = name, robot, route, resource
        self.index = 1

    def tick(self, context):
        owner = context["resources"].get(self.resource)
        assert owner in (None, self.robot), f"同一控制资源并发冲突 {self.resource}"
        context["resources"][self.resource] = self.robot
        model, data = context["model"], context["data"]
        if self.robot == "spot":
            controller = context["spot"]
            if self.index < len(self.route):
                # 控制器 ref 到点后，真实自由基座仍有 4-7 cm 柔顺跟踪误差；
                # 按实测落脚点容差推进航点，最终交付另由物体物理位置核验。
                near = np.linalg.norm(data.xpos[controller.base, :2]-self.route[self.index]) < SPOT_WAYPOINT_TOLERANCE
                if controller.phase == "stand" and not controller.active and near:
                    self.index += 1
                elif controller.phase == "stand" and not controller.active:
                    if SPOT_REBASE_STAND_FROM_MEASUREMENT:
                        # Over a long walk the real free base can lag the
                        # nominal footprint. Re-plan footsteps from measured
                        # COM without ever resetting its free-joint qpos.
                        controller.cycle_center=data.xpos[controller.base,:2].copy()
                        controller.ref[:2]=controller.cycle_center
                    controller.command(self.route[self.index], 0.)
        else:
            actual = np.array([data.qpos[model.jnt_qposadr[_id(model, "base_"+axis)]]
                               for axis in ("x", "y")]) + R1_START
            if self.index < len(self.route):
                last = self.index == len(self.route)-1
                dist = np.linalg.norm(actual-self.route[self.index])
                speed = np.linalg.norm([data.qvel[model.jnt_dofadr[_id(model, "base_"+a)]] for a in ("x", "y")])
                ctrl_error = np.linalg.norm([data.ctrl[_id(model, "servo_base_"+a, mujoco.mjtObj.mjOBJ_ACTUATOR)]-
                                             (self.route[self.index][j]-R1_START[j])
                                             for j, a in enumerate(("x", "y"))])
                if dist < (.008 if last else .055) and (not last or speed < .02 and ctrl_error < .008):
                    self.index += 1
            if self.index < len(self.route):
                target = self.route[self.index] - R1_START
                # Single-step bounded servo reference; qpos changes only through mj_step.
                for axis, value in zip(("x", "y"), target):
                    actuator = _id(model, "servo_base_"+axis, mujoco.mjtObj.mjOBJ_ACTUATOR)
                    data.ctrl[actuator] = np.clip(value, data.ctrl[actuator]-.003, data.ctrl[actuator]+.003)
                data.ctrl[_id(model, "servo_base_rz", mujoco.mjtObj.mjOBJ_ACTUATOR)] = 0.
        if self.index == len(self.route):
            context["resources"].pop(self.resource, None)
            context["events"].append({"t": round(data.time, 3), "event": self.name+"_arrived"})
            return "SUCCESS"
        return "RUNNING"


class PhysicalCondition:
    def __init__(self, name, test):
        self.name, self.test = name, test

    def tick(self, context):
        if self.test(context):
            if not getattr(self,'reported',False):
                context['events'].append({'t':round(context['data'].time,3),'event':self.name+'_satisfied'})
                self.reported=True
            return "SUCCESS"
        return "RUNNING"


PHASES = [(0, "settle"), (.6, "base_move"), (2, "approach"), (5, "descend"),
          (8, "close"), (9.5, "lift"), (12, "carry"), (15, "lower"),
          (18, "release"), (19.5, "retreat"), (22.5, "done")]
TARGETS = {"approach": (.25, .85), "descend": (.25, .76), "close": (.25, .76),
           "lift": (.25, .88), "carry": (.16, .88), "lower": (.16, .76),
           "release": (.16, .76), "retreat": (.11, .85), "done": (.11, .85)}


class DualArmContact:
    def __init__(self):
        self.sides=tuple(ACTIVE_SIDES)
        self.name = 'r1_dual_arm_contact' if len(self.sides)==2 else 'r1_left_arm_contact'
        self.start, self.waypoints, self.errors = None, None, None
        self.contact_samples = {side: 0 for side in self.sides}
        self.lift_samples = {side: 0 for side in self.sides}

    def _plan(self, model):
        plan = mujoco.MjData(model)
        plan.qpos[model.jnt_qposadr[_id(model, "base_x")]] = R1_FINAL[0] - R1_START[0]
        plan.qpos[model.jnt_qposadr[_id(model, "base_y")]] = R1_FINAL[1] - R1_START[1]
        waypoints, errors = {}, {}
        for side in self.sides:
            ids = [_id(model, f"{side}_arm_joint{i}") for i in range(1, 8)]
            adr = model.jnt_qposadr[ids]
            site = _id(model, f"{side}_gripper_tcp", mujoco.mjtObj.mjOBJ_SITE)
            lo, hi = model.jnt_range[ids, 0]+.008, model.jnt_range[ids, 1]-.008
            q = np.clip(np.zeros(7), lo, hi)
            waypoints[side], errors[side] = {"settle": q.copy(), "base_move": q.copy()}, {}
            for phase in ("approach", "descend", "lift", "carry", "lower", "retreat"):
                x, z = TARGETS[phase]
                if side == 'right' and phase in ('descend','close','lift','carry'):
                    x += RIGHT_GRASP_X_BIAS
                y = (.37 if side == "left" else -.37) + (.04 if side == "right" and phase == "lower" else 0)
                prior = q.copy()
                def residual(candidate):
                    plan.qpos[adr] = candidate
                    mujoco.mj_forward(model, plan)
                    return np.r_[plan.site_xpos[site] - [x+WORK_ORIGIN[0], y+WORK_ORIGIN[1], z],
                                 .18*(plan.site_xmat[site].reshape(3, 3)-np.eye(3)).ravel(),
                                 .003*(candidate-prior)]
                fit = least_squares(residual, q, bounds=(lo, hi), max_nfev=180)
                residual(fit.x)
                error = float(np.linalg.norm(plan.site_xpos[site]-[x+WORK_ORIGIN[0], y+WORK_ORIGIN[1], z]))
                errors[side][phase] = round(error, 5)
                if error > IK_TOLERANCE:
                    raise RuntimeError(f"{side}/{phase} IK={error:.4f}m")
                q = fit.x.copy()
                waypoints[side][phase] = q
            for phase, src in (("close", "descend"), ("release", "lower"), ("done", "retreat")):
                waypoints[side][phase] = waypoints[side][src].copy()
        return waypoints, errors

    def tick(self, context):
        model, data = context["model"], context["data"]
        for resource in (f'r1_{side}_arm' for side in self.sides):
            assert context["resources"].get(resource) in (None, self.name)
            context["resources"][resource] = self.name
        if self.start is None:
            self.waypoints, self.errors = self._plan(model)
            self.start = data.time
            context["events"].append({"t": round(data.time, 3), "event": "r1_grasp_start"})
        elapsed = data.time - self.start
        # Reproduce the independently validated mobile-manipulation approach:
        # after the A* dock, advance the base by 10 cm while the open hands
        # rise. Starting directly at x=.10 moved one finger through the box.
        mix = np.clip((elapsed-.6)/1.4,0.,1.)
        mix = mix*mix*(3-2*mix)
        data.ctrl[_id(model,'servo_base_x',mujoco.mjtObj.mjOBJ_ACTUATOR)] = (
            R1_GOAL[0]-R1_START[0]+.10*mix)
        idx = max(i for i, (t, _) in enumerate(PHASES) if t <= elapsed)
        start, phase = PHASES[idx]
        finish, nxt = PHASES[min(idx+1, len(PHASES)-1)]
        alpha = np.clip((elapsed-start)/max(finish-start, .001), 0., 1.)
        alpha *= alpha*(3-2*alpha)
        for side in self.sides:
            target = (1-alpha)*self.waypoints[side][phase]+alpha*self.waypoints[side][nxt]
            if phase not in ("settle", "base_move", "done"): 
                # 与只读物理基线相同的 TCP 误差反馈，仍然只写 actuator ctrl。
                x0, z0 = TARGETS[phase]
                x1, z1 = TARGETS[nxt]
                if side == 'right':
                    x0 += RIGHT_GRASP_X_BIAS*int(phase in ('descend','close','lift','carry'))
                    x1 += RIGHT_GRASP_X_BIAS*int(nxt in ('descend','close','lift','carry'))
                xyz = np.array([WORK_ORIGIN[0]+(1-alpha)*x0+alpha*x1,
                                WORK_ORIGIN[1]+(.37 if side == "left" else -.37) +
                                (.04*((1-alpha)*int(phase in ("lower","release")) +
                                      alpha*int(nxt in ("lower","release"))) if side == "right" else 0.),
                                (1-alpha)*z0+alpha*z1])
                if TRACK_GRASP_OBJECT and phase in ('close','lift','carry'):
                    box_xy=data.body(TRACK_GRASP_OBJECT).xpos[:2]
                    if np.linalg.norm(box_xy-xyz[:2])<.075:
                        xyz[:2]=box_xy
                site = _id(model, f"{side}_gripper_tcp", mujoco.mjtObj.mjOBJ_SITE)
                ids = [_id(model, f"{side}_arm_joint{j}") for j in range(1, 8)]
                jp, jr = np.zeros((3, model.nv)), np.zeros((3, model.nv))
                mujoco.mj_jacSite(model, data, jp, jr, site)
                dofs = model.jnt_dofadr[ids]
                jac = np.vstack((jp[:, dofs], .18*jr[:, dofs]))
                rotation = data.site_xmat[site].reshape(3, 3)
                error = np.r_[xyz-data.site_xpos[site],
                              .18*Rotation.from_matrix(rotation.T).as_rotvec()]
                correction = jac.T @ np.linalg.solve(jac @ jac.T+np.eye(6)*.012, error)
                target += np.clip(correction, -.025, .025)
            for j, value in enumerate(target, 1):
                actuator = _id(model, f"servo_{side}_arm_joint{j}", mujoco.mjtObj.mjOBJ_ACTUATOR)
                data.ctrl[actuator] = value
            opening = (.033 if phase not in ("close", "lift", "carry", "lower") else
                       GRIP_CLOSED_OPENING if phase == 'close' else GRIP_HOLD_OPENING)
            for j, value in ((1, opening), (2, -opening)):
                actuator = _id(model, f"servo_{side}_gripper_finger_joint{j}", mujoco.mjtObj.mjOBJ_ACTUATOR)
                data.ctrl[actuator] = value
        if elapsed >= 22:
            for resource in (f'r1_{side}_arm' for side in self.sides):
                context["resources"].pop(resource, None)
            return "SUCCESS"
        return "RUNNING"


def _contact_and_penetration(context):
    model, data = context["model"], context["data"]
    record = {"wall_furniture_max_penetration": 0., "r1_wall_furniture_contacts": 0,
              "spot_wall_furniture_contacts": 0, "box_tray_contacts": 0,
              "shelf_support": {s: False for s in ("left", "right")},
              "arm_pad_contacts": {s: [False, False] for s in ("left", "right")}}
    obstacle_ids = ({_id(model, name, mujoco.mjtObj.mjOBJ_GEOM)
                     for name, *_ in OBSTACLES} if SCENE_OBSTACLE_NAMES is None else
                    {_id(model, name, mujoco.mjtObj.mjOBJ_GEOM)
                     for name in SCENE_OBSTACLE_NAMES})
    tray = {_id(model, "spot_tray_plate", mujoco.mjtObj.mjOBJ_GEOM),
            *(_id(model, "spot_"+name, mujoco.mjtObj.mjOBJ_GEOM) for name in
              ("tray_front_lip", "tray_back_lip", "tray_left_lip", "tray_right_lip"))}
    box = _id(model, "spot_delivery_geom", mujoco.mjtObj.mjOBJ_GEOM)
    pads = {(side, j): _id(model, f"{side}_gripper_finger_link{j}_pad", mujoco.mjtObj.mjOBJ_GEOM)
            for side in ("left", "right") for j in (1, 2)}
    objects = {side: _id(model, f"{side}_object_geom", mujoco.mjtObj.mjOBJ_GEOM)
               for side in ("left", "right")}
    shelves = {side: _id(model, f"{side}_shelf", mujoco.mjtObj.mjOBJ_GEOM)
               for side in ("left", "right")}
    for c in data.contact:
        a, b = int(c.geom1), int(c.geom2)
        for side in ("left", "right"):
            record['shelf_support'][side] |= ({a,b}=={objects[side],shelves[side]})
        if box in (a, b) and (a in tray or b in tray):
            record["box_tray_contacts"] += 1
        for (side, j), pad in pads.items():
            if {a, b} == {pad, objects[side]}:
                record["arm_pad_contacts"][side][j-1] = True
        if a not in obstacle_ids and b not in obstacle_ids:
            continue
        other = b if a in obstacle_ids else a
        robot_body = model.geom_bodyid[other]
        root = model.body_rootid[robot_body]
        r1_root = model.body_rootid[_id(model, "base_link", mujoco.mjtObj.mjOBJ_BODY)]
        spot_root = model.body_rootid[_id(model, "spot_body", mujoco.mjtObj.mjOBJ_BODY)]
        who = "r1" if root == r1_root else "spot" if root == spot_root else None
        if who:
            record[who+"_wall_furniture_contacts"] += 1
            record["wall_furniture_max_penetration"] = max(record["wall_furniture_max_penetration"], -float(c.dist))
    return record


def run(seconds, render=False, output_dir=None, require_delivery_before_grasp=False,
        stop_on_success=False):
    output_dir=Path(output_dir or HERE)
    output_dir.mkdir(parents=True,exist_ok=True)
    build_scene()
    model = mujoco.MjModel.from_xml_path(str(SCENE))
    data = mujoco.MjData(model)
    legged = _legged_module()
    # Initial configuration ONLY; after mj_forward no code writes qpos or free-box pose.
    spot_joints = [f"spot_{leg}_{part}" for leg in ("fl", "fr", "hl", "hr") for part in ("hx", "hy", "kn")]
    for name, q in zip(spot_joints, legged.HOME_LEGS["spot"]):
        data.qpos[model.jnt_qposadr[_id(model, name)]] = q
    for name, q in zip(("spot_"+s for s in ("arm_sh0", "arm_sh1", "arm_el0", "arm_el1", "arm_wr0", "arm_wr1", "arm_f1x")), legged.ARM_HOME):
        data.qpos[model.jnt_qposadr[_id(model, name)]] = q
    # Open both fingers BEFORE approaching the workbench. During the long
    # navigation the original zero ctrl held the jaws shut and pushed boxes
    # off the shelves before the grasp task even started.
    for side in ("left", "right"):
        for index, opening in ((1,.033),(2,-.033)):
            data.ctrl[_id(model,f"servo_{side}_gripper_finger_joint{index}",mujoco.mjtObj.mjOBJ_ACTUATOR)] = opening
    mujoco.mj_forward(model, data)
    initial = {name: data.body(name).xpos.copy().tolist() for name in ("base_link", "spot_body", "spot_delivery_box", "left_object", "right_object")}
    spot = legged.LeggedController(model, data, "spot_", "spot")
    # Shared static-contact A* interface used by the restaurant tasks as well.
    import sys
    sys.path.insert(0,str(PARENT))
    from navigation import CollisionGrid
    grid_type=GRID_CLASS or CollisionGrid
    r1_grid = grid_type.from_mujoco(model,data,NAV_BOUNDS,radius=.36)
    spot_grid = grid_type.from_mujoco(model,data,NAV_BOUNDS,radius=.44)
    r1path = r1_grid.plan(R1_START,R1_GOAL)
    spotpath = spot_grid.plan(SPOT_START,SPOT_GOAL)
    arms = DualArmContact()
    def object_on_shelf(ctx,side):
        m,d=ctx['model'],ctx['data']
        pos=d.body(side+'_object').xpos
        a=_id(m,side+'_object_geom',mujoco.mjtObj.mjOBJ_GEOM)
        b=_id(m,side+'_shelf',mujoco.mjtObj.mjOBJ_GEOM)
        has_support=any({int(c.geom1),int(c.geom2)}=={a,b} for c in d.contact)
        # Storage-area goal: 8cm around the marked shelf target, with a real
        # support contact and margin to the shelf edge (not merely a TCP pose).
        return (has_support and abs(pos[0]-(WORK_ORIGIN[0]+.16))<.08 and
                abs(pos[1]-(WORK_ORIGIN[1]+(.37 if side=='left' else -.37)))<.075 and
                abs(pos[2]-.745)<.025)
    def delivered(ctx):
        return (np.linalg.norm(ctx['data'].body('spot_delivery_box').xpos[:2]-SPOT_GOAL)<.35 and
                ctx['last_contact']['box_tray_contacts']>0 and
                np.linalg.norm(ctx['data'].body('spot_body').xpos[:2]-SPOT_GOAL)<.20)
    r1_nodes=[Navigate('r1_navigation','r1',r1path,'r1_base')]
    if require_delivery_before_grasp:
        # Explicit causal cooperation: R1 does not start either hand until Spot
        # has physically arrived WITH its freely-moving cargo on the tray.
        r1_nodes.append(PhysicalCondition('wait_for_spot_loaded_arrival',
                                           lambda ctx:ctx.get('spot_nav_done',False) and delivered(ctx)))
    r1_nodes.extend([arms,PhysicalCondition('r1_handled_items_released_on_real_shelves',
                      lambda ctx:all(object_on_shelf(ctx,s) for s in arms.sides) and
                          all(arms.lift_samples[s]>4 for s in arms.sides))])
    r1_bt=Sequence('r1_pro',r1_nodes)
    spot_bt = Sequence('spot', [Navigate('spot_inspect_and_deliver','spot',spotpath,'spot_legs'),
        PhysicalCondition('physical_delivery_and_r1_meal_prepared',lambda ctx:
            delivered(ctx) and all(object_on_shelf(ctx,s) for s in arms.sides) and
            all(arms.lift_samples[s]>4 for s in arms.sides) and
            (not require_delivery_before_grasp or ctx.get('r1_tree_complete',False)))])
    context = {"model": model, "data": data, "spot": spot, "resources": {}, "events": [],
               'r1_tree_complete':False,'spot_nav_done':False,
               "last_contact": _contact_and_penetration({"model": model, "data": data})}
    samples = []
    physical_states = []
    statuses = {"r1": "RUNNING", "spot": "RUNNING"}
    max_penetration, contact_steps = 0., {"r1": 0, "spot": 0}
    renderer = None
    writer = None
    if render:
        import imageio.v2 as imageio
        renderer = mujoco.Renderer(model, height=480, width=640)
        writer = imageio.get_writer(str(HERE / "preview.mp4"), fps=10, codec="libx264")
    try:
        for i in range(int(seconds / model.opt.timestep)):
            if i % 10 == 0:
                statuses["r1"] = r1_bt.tick(context)
                context['r1_tree_complete']=statuses['r1']=='SUCCESS'
                statuses["spot"] = spot_bt.tick(context)
                context['spot_nav_done']=spot_bt.index>=1
            spot.update(data, model.opt.timestep)
            previous_time=float(data.time)
            mujoco.mj_step(model, data)
            if data.time < previous_time+model.opt.timestep*.5:
                raise RuntimeError(f'MuJoCo reset clock after unstable integration at {previous_time:.4f}s')
            if not np.isfinite(data.qpos).all():
                raise RuntimeError(f"MuJoCo 数值发散 t={data.time:.3f}")
            if i % 25 == 0:
                contact = _contact_and_penetration(context)
                context["last_contact"] = contact
                max_penetration = max(max_penetration, contact["wall_furniture_max_penetration"])
                for name in ("r1", "spot"):
                    contact_steps[name] += int(contact[name+"_wall_furniture_contacts"] > 0)
                for side in arms.sides:
                    pads = contact["arm_pad_contacts"][side]
                    arms.contact_samples[side] += int(all(pads))
                    arms.lift_samples[side] += int(all(pads) and arms.start is not None and
                                                    8 <= data.time-arms.start <= 15 and
                                                    data.body(side+"_object").xpos[2] > .80)
                physical_states.append((data.qpos.copy(),data.qvel.copy(),data.ctrl.copy()))
                samples.append({"time": round(data.time, 4),
                                'bt_node':{'r1':r1_bt.children[min(r1_bt.index,len(r1_bt.children)-1)].name,
                                           'spot':spot_bt.children[min(spot_bt.index,len(spot_bt.children)-1)].name},
                                'bt_index':{'r1':r1_bt.index,'spot':spot_bt.index},
                                "r1": data.body("base_link").xpos.tolist(),
                                "spot": data.body("spot_body").xpos.tolist(),
                                "box": data.body("spot_delivery_box").xpos.tolist(),
                                "left": data.body("left_object").xpos.tolist(),
                                "right": data.body("right_object").xpos.tolist(),
                                "spot_feet_steps": spot.steps, "contact": contact,
                                "bt": statuses.copy(), "resource_owners": context["resources"].copy()})
            if renderer is not None and i % 50 == 0:
                renderer.update_scene(data, camera="house_overhead")
                writer.append_data(renderer.render())
            if stop_on_success and len(samples)>=20 and all(s=='SUCCESS' for s in statuses.values()) and all(
                    arms.lift_samples[side]>4 for side in arms.sides) and all(
                    entry['contact']['box_tray_contacts']>0 and
                    all(entry['contact']['shelf_support'].values()) for entry in samples[-20:]):
                break
    finally:
        if writer is not None:
            writer.close()
        if renderer is not None:
            renderer.close()
    # The success tick can fall between 50ms telemetry samples. Persist the
    # actual terminal state so both read-only video and the clickable BT end
    # in SUCCESS rather than displaying an earlier RUNNING sample.
    if samples and all(s=='SUCCESS' for s in statuses.values()) and data.time-samples[-1]['time']>.001:
        final_contact=_contact_and_penetration(context)
        terminal=samples[-1].copy()
        terminal.update({'time':round(data.time,4),'contact':final_contact,
            'r1':data.body('base_link').xpos.tolist(),
            'spot':data.body('spot_body').xpos.tolist(),
            'box':data.body('spot_delivery_box').xpos.tolist(),
            'left':data.body('left_object').xpos.tolist(),
            'right':data.body('right_object').xpos.tolist(),
            'spot_feet_steps':spot.steps,'bt':statuses.copy(),
            'bt_node':{'r1':r1_bt.children[-1].name,'spot':spot_bt.children[-1].name},
            'bt_index':{'r1':r1_bt.index,'spot':spot_bt.index},
            'resource_owners':context['resources'].copy()})
        samples.append(terminal)
        physical_states.append((data.qpos.copy(),data.qvel.copy(),data.ctrl.copy()))
    last = samples[-1] if samples else {}
    stable = (len(samples)>=20 and all(s['contact']['box_tray_contacts']>0 and
              all(s['contact']['shelf_support'].values()) for s in samples[-20:]))
    completed = (all(s == 'SUCCESS' for s in statuses.values()) and stable and
                 max_penetration < .002 and all(n>4 for n in arms.lift_samples.values()))
    summary = {"label": "PHYSICS PASS" if completed else "PARTIAL / FAIL",
               "stable_support_last_1s":stable,"success":completed,
               "scene_kind": ("complete original rs_garden layout, uniformly scaled, with roof and ceilings removed; collision proxies approximate mesh footprints" if require_delivery_before_grasp else
                              "rs_garden inspired, simplified collision-furniture; NOT complete rs_garden"),
               "roof": False, "model": {"bodies": model.nbody, "geoms": model.ngeom,
               "meshes": model.nmesh, "actuators": model.nu, "timestep": model.opt.timestep},
               "initial": initial, "target": {"r1_dock": R1_GOAL.tolist(), "r1_final": R1_FINAL.tolist(), "spot_base": SPOT_GOAL.tolist(),
               "r1_box_x": float(WORK_ORIGIN[0]+.16), "spot_box": "freely resting on physical tray at rendezvous"},
               'behavior_trees':{'r1':[n.name for n in r1_bt.children],
                                 'spot':[n.name for n in spot_bt.children]},
               'causal_delivery_gate':require_delivery_before_grasp,
               'static_plans':{'r1':r1_grid.audit(r1path),'spot':spot_grid.audit(spotpath)},
               'sample_period_s':.05,
               "simulated_seconds": float(data.time), "bt_status": statuses,
               "bt_index": {"r1": r1_bt.index, "spot": spot_bt.index},
               "spot_actual_steps": spot.steps, "r1_plan_cells": len(r1path),
               "spot_plan_cells": len(spotpath), "initial_separation_m": float(np.linalg.norm(R1_START-SPOT_START)),
               "max_wall_furniture_penetration_m": max_penetration,
               "wall_furniture_contact_sample_counts": contact_steps,
               "r1_two_pad_samples": arms.contact_samples,
               "r1_lift_contact_samples": arms.lift_samples,
               "r1_ik_errors": arms.errors, "final": last, "events": context["events"],
               "limitations": ["Spot 箱体为初始自由体托盘载荷，尚未实现 Spot 主动从玄关抓取/交接台卸货",
                               "R1 平面 base_x/y/rz 是物理位置伺服，不是轮式动力学",
                               "R1 双臂操作是否成功仅以 pad 接触、举升和最终物体位置核验"]}
    (output_dir / "result.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False)+"\n")
    (output_dir / 'bt_trace.json').write_text(json.dumps([
        {'t':s['time'],'status':s['bt'],'node':s['bt_node'],'index':s['bt_index']}
        for s in samples],ensure_ascii=False))
    np.savez_compressed(output_dir / "trajectory.npz", time=[s["time"] for s in samples],
                        r1=[s["r1"] for s in samples], spot=[s["spot"] for s in samples],
                        box=[s["box"] for s in samples], left=[s["left"] for s in samples],
                        right=[s["right"] for s in samples],
                        spot_feet_steps=[s["spot_feet_steps"] for s in samples],
                        qpos=[s[0] for s in physical_states],qvel=[s[1] for s in physical_states],
                        ctrl=[s[2] for s in physical_states])
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--seconds", type=float, default=8.)
    parser.add_argument("--render", action="store_true")
    options = parser.parse_args()
    if options.build:
        build_scene()
        model = mujoco.MjModel.from_xml_path(str(SCENE))
        print(json.dumps({"compiled": True, "nbody": model.nbody, "ngeom": model.ngeom,
                          "r1_plan": len(Grid(.36).path(R1_START, R1_GOAL)),
                          "spot_plan": len(Grid(.44).path(SPOT_START, SPOT_GOAL))}))
    else:
        result = run(options.seconds, options.render)
        print(json.dumps({k: v for k, v in result.items() if k not in ("final", "initial", "r1_ik_errors")}, ensure_ascii=False, indent=2))
