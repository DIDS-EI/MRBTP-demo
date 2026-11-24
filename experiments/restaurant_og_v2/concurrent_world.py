"""Concurrent heterogeneous dynamics with physical wheel/foot navigation.

One global MuJoCo clock and one job per robot. Fetch has passive planar DOFs;
only two wheel motors drive it. A static-contact A* route is validated before
navigation starts and its turning waypoints are passed to the physical
controller. Manipulation keeps contact-based success and collision auditing.
"""
import math
import numpy as np
import mujoco
from backends.mujoco_hetero.fetch import FetchController
from backends.mujoco_hetero.legged import LeggedController
from backends.mujoco_hetero.drone import DroneController
from backends.mujoco_hetero.scene import initialize as hetero_initialize
from backends.mujoco.controller import PandaController
from navigation import CollisionGrid, NavigationError

PANDA_HOME = [0., -.4, 0., -2.1, 0., 1.7, math.pi / 4]


class DiffDriveBase:
    """Two-wheel differential drivetrain; wheel angular velocity is the only
    physical actuation, and the base planar DOFs (nav_x/nav_y/nav_yaw) carry no
    direct servo. MuJoCo integrates base motion from elliptic wheel-ground
    friction, so heading and speed follow the standard unicycle kinematics.

    Control is a turn-drive-turn pose controller: rotate in place to face the
    target, drive forward with a trapezoidal speed profile, then rotate to the
    final heading. Wheel angle targets are integrated each cycle and written to
    stiff position actuators on the wheel hinges.
    """
    def __init__(self, model, data, prefix):
        self.model, self.prefix = model, prefix
        self.body = model.body(prefix + 'base_link').id
        self.nav_dof = np.array([model.jnt_dofadr[model.joint(prefix + n).id] for n in ('nav_x', 'nav_y', 'nav_yaw')])
        self.wheels = {}
        for side in ('l', 'r'):
            jid = model.joint(prefix + 'wheel_' + side + '_joint').id
            self.wheels[side] = {'dof': model.jnt_dofadr[jid],
                                 'act': model.actuator(prefix + 'wheel_' + side + '_motor').id}
        self.track_half = .18
        self.radius = .075
        self.max_v = .20
        self.accel = .5
        self.max_w = .5
        self.theta = {'l': 0., 'r': 0.}
        self.nav_yaw_qadr = model.jnt_qposadr[model.joint(prefix + 'nav_yaw').id]
        R = data.xmat[self.body].reshape(3, 3)
        self.home_heading = math.atan2(R[1, 0], R[0, 0])
        self.target = data.xpos[self.body, :2].copy()
        self.target_yaw = self.home_heading
        self.state = 'align'
        self.settle = 0.

    def forward_yaw(self, data):
        # Continuous heading: the nav_yaw hinge angle (range ±3π) plus the fixed
        # base quaternion heading. Avoids the ±π wrap discontinuity of atan2.
        return self.home_heading + float(data.qpos[self.nav_yaw_qadr])

    @staticmethod
    def _wrap(a):
        return (a + math.pi) % (2 * math.pi) - math.pi

    def command(self, target_xy, yaw=0.):
        self.target = np.asarray(target_xy, dtype=float)[:2].copy()
        # yaw=0 keeps the base at its construction heading (the nav_yaw hinge
        # home), matching the previous fixed-hinge convention.
        self.target_yaw = self.home_heading + float(yaw)
        self.state = 'turn'
        self.settle = 0.

    def update(self, data, dt=.02):
        pos = data.xpos[self.body, :2]
        heading = self.forward_yaw(data)
        yaw_rate = float(data.qvel[self.nav_dof[2]])
        d = self.target - pos
        dist = float(np.linalg.norm(d))
        to_target = math.atan2(d[1], d[0]) if dist > 1e-4 else heading
        h_err = self._wrap(to_target - heading)
        y_err = self._wrap(self.target_yaw - heading)
        if self.state == 'turn':
            if dist < .04:
                self.state = 'align'
                v = 0.; w = 0.
            elif abs(h_err) < .05 and abs(yaw_rate) < .06:
                self.settle += dt
                v = 0.; w = 0.
                if self.settle > .4:
                    self.state = 'drive'
            else:
                self.settle = 0.
                v = 0.
                w = math.copysign(min(self.max_w, abs(h_err) * 1.5), h_err)
        elif self.state == 'drive':
            if dist < .04:
                self.state = 'align'
                v = 0.; w = 0.
            elif abs(h_err) > .25:
                # Heading drifted far off the line: stop and re-turn in place.
                self.state = 'turn'
                self.settle = 0.
                v = 0.; w = 0.
            else:
                brake = self.max_v ** 2 / (2. * self.accel)
                v = self.max_v if dist >= brake else math.sqrt(2. * self.accel * dist)
                # Gentle proportional steering counters the slow drift without
                # exceeding the outer wheel's traction (no slip).
                w = .5 * h_err
        else:  # align
            forward = math.cos(heading) * d[0] + math.sin(heading) * d[1]
            if abs(y_err) > .04:
                v = 0.
                w = math.copysign(min(self.max_w, abs(y_err) * 1.5), y_err)
            elif dist > .025:
                sign = 1. if forward >= 0. else -1.
                v = sign * min(.15, .9 * dist)
                w = 1.5 * y_err
            else:
                v = 0.
                w = 0.
        w = max(-self.max_w, min(self.max_w, w))
        wl = (v - self.track_half * w) / self.radius
        wr = (v + self.track_half * w) / self.radius
        # Velocity servos: torque proportional to the wheel angular-velocity error.
        kv = 1.6
        data.ctrl[self.wheels['l']['act']] = kv * (wl - data.qvel[self.wheels['l']['dof']])
        data.ctrl[self.wheels['r']['act']] = kv * (wr - data.qvel[self.wheels['r']['dof']])

    def position(self, data):
        return data.xpos[self.body, :2].copy()

    def arrived(self, data):
        pos = self.position(data)
        vel = data.qvel[self.nav_dof[:2]]
        return bool(np.linalg.norm(pos - self.target) < .025 and np.linalg.norm(vel) < .08
                    and abs(self._wrap(self.target_yaw - self.forward_yaw(data))) < .04)


class ConcurrentWorld:
    def __init__(self, spec, xml):
        self.spec = spec
        self.task = spec
        self.xml = xml
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = hetero_initialize(self.model, self.spec)
        self.kind = {r['id']: r['kind'] for r in self.spec['robots']}
        self.is_panda = any(k == 'panda' for k in self.kind.values())
        self.carrier = self.spec.get('carrier')
        self.controllers = {}
        self.bases = {}
        # Set fixed-arm (panda) home pose before any forward pass.
        if self.is_panda:
            for r in self.spec['robots']:
                if r['kind'] == 'panda':
                    for i, v in enumerate(PANDA_HOME, 1):
                        self.data.qpos[self.model.jnt_qposadr[self.model.joint(r['id'] + f'_joint{i}').id]] = v
                    for i in (1, 2):
                        self.data.qpos[self.model.jnt_qposadr[self.model.joint(r['id'] + f'_finger_joint{i}').id]] = .04
            mujoco.mj_forward(self.model, self.data)
        terrain = {'ground_z': self.spec.get('ground_z', 0.), 'boxes': [
            {'x0': o['pos'][0]-o['half'][0], 'x1': o['pos'][0]+o['half'][0],
             'y0': o['pos'][1]-o['half'][1], 'y1': o['pos'][1]+o['half'][1],
             'height': o['pos'][2]+o['half'][2]} for o in self.spec.get('obstacles', [])]}
        for r in self.spec['robots']:
            rid, kind = r['id'], r['kind']
            if kind == 'fetch':
                self.controllers[rid] = FetchController(self.model, self.data, rid + '_')
                self.bases[rid] = DiffDriveBase(self.model, self.data, rid + '_')
            elif kind == 'drone':
                c = DroneController(self.model, self.data, rid + '_')
                p = c.base_position(self.data); p[2] -= .002
                c.command(p, r.get('yaw', 0))
                self.controllers[rid] = c
            elif kind == 'panda':
                self.controllers[rid] = PandaController(self.model, r)
                self.controllers[rid].reset(self.data)
            else:
                self.controllers[rid] = LeggedController(self.model, self.data, rid + '_', kind, terrain)
        if self.carrier:
            self.cctrl = self.controllers[self.carrier]
            self.base = self.cctrl.body_id if self.kind[self.carrier] == 'drone' else self.cctrl.base
            self.tray_geom = self.model.geom(self.carrier + ('_tray_floor' if self.kind[self.carrier] == 'drone' else '_tray_plate')).id
            self.tray_site = self.model.site(self.carrier + ('_tray_center' if self.kind[self.carrier] == 'drone' else '_tray_top')).id
        else:
            self.cctrl = None
        self.objects = {o['id']: o for o in self.spec['objects']}
        self.objs = {o: self.model.body('object_' + o).id for o in self.objects}
        self.objgeoms = {o: self.model.geom('object_' + o + '_geom').id for o in self.objects}
        if self.is_panda:
            # Panda stations are marker sites; the table surface is the support.
            self.table_geom = self.model.geom('table_top').id
            self.stations = {s: self.table_geom for s in self.spec['stations']}
        else:
            self.table_geom = None
            self.stations = {s: self.model.geom('station_' + s).id for s in self.spec['stations']}
        self.owner = {}
        for g in range(self.model.ngeom):
            name = self.model.body(int(self.model.geom_bodyid[g])).name
            for r in self.kind:
                if name.startswith(r + '_'):
                    self.owner[g] = r
        self.jobs = {}
        self.resources = {}
        self.failure_reason = None
        self.events = []
        self.tick_index = 0
        self._read_contacts()
        self.metrics = {'mode': 'concurrent_actuator_contact', 'object_welds': 0, 'runtime_pose_write_guard': True,
                        'max_contact_penetration_m': 0., 'max_forbidden_penetration_m': 0., 'forbidden_contacts': [],
                        'max_cargo_speed': 0., 'completed_actions': [], 'bilateral_grasp_samples': 0,
                        'max_grasp_slip_m': 0., 'physics_steps': 0, 'max_concurrent_jobs': 0,
                        'concurrent_samples': 0, 'concurrent_frames': 0}
        self.last_positions = {o: self.object_position(o) for o in self.objects}
        self.snapshots = []
        self.settling = True
        for _ in range(250):
            self.step()
            if self.failure_reason:
                break
        self.settling = False
        self.data.qpos.flags.writeable = False
        self.data.qvel.flags.writeable = False
        self.initial = self.observe()
        if not self.failure_reason:
            missing = set(self.task['initial']) - self.initial
            if missing:
                self.fail('Initial physical state is not satisfied: ' + repr(sorted(missing)))

    @property
    def sim_time(self):
        return float(self.data.time)

    def navigation_route(self, robot, destination):
        """Shared grid planner, followed by an actuator-driven controller.

        3-D X2 flight is outside the 2-D ground grid. The grid includes real
        static collision geoms, walls and table legs; it does not clear visual
        walls or silently snap an obstructed start/goal to free space.
        """
        kind=self.kind[robot]
        radius={'fetch':.30,'go2':.30,'spot':.40}[kind]
        if not hasattr(self,'_nav_grids'):
            self._nav_grids={}
        if radius not in self._nav_grids:
            self._nav_grids[radius]=CollisionGrid.from_mujoco(
                self.model,self.data,(-6.4,-5.2,6.4,5.3),radius=radius)
        grid=self._nav_grids[radius]
        if kind=='fetch':
            start=self.bases[robot].position(self.data)
        else:
            start=self.data.xpos[self.controllers[robot].base,:2].copy()
        goal=np.asarray(destination,dtype=float)[:2]
        route=grid.plan(start,goal)
        proof=grid.audit(route)
        if not proof['segments_free']:
            raise NavigationError('route crosses static collision geometry')
        # Keep exact target and sharp turns, while avoiding a stop at every
        # 14cm grid sample. Straight segments preserve the validated baseline.
        if grid.segment_free(start,goal):
            commands=[goal.copy()]
        else:
            commands=[]
            points=route
            i=0
            while i<len(points)-1:
                j=len(points)-1
                while j>i+1 and not grid.segment_free(points[i],points[j]):
                    j-=1
                commands.append(points[j].copy())
                i=j
            commands[-1]=goal.copy()
        return commands,proof

    def object_position(self, o):
        return self.data.xpos[self.objs[o]].copy()

    def tcp_position(self, r):
        return self.data.site_xpos[self.controllers[r].site].copy()

    def tray_position(self):
        return self.data.site_xpos[self.tray_site].copy()

    def velocity(self, b):
        out = np.zeros(6); mujoco.mj_objectVelocity(self.model, self.data, mujoco.mjtObj.mjOBJ_BODY, b, out, 0)
        return out

    def fail(self, reason):
        if self.failure_reason is None:
            self.failure_reason = reason
            self.events.append({'time': self.sim_time, 'event': 'failure', 'reason': reason})
        for j in self.jobs.values():
            if j['status'] == 'running':
                j['status'] = 'failure'

    def _read_contacts(self):
        self.support = {o: {} for o in self.objs}
        self.hand = {o: {} for o in self.objs}
        self.contacts = []
        force = np.zeros(6)
        rev = {g: o for o, g in self.objgeoms.items()}
        for i in range(self.data.ncon):
            c = self.data.contact[i]; a, b = int(c.geom1), int(c.geom2)
            mujoco.mj_contactForce(self.model, self.data, i, force)
            f = float(max(0, force[0])); depth = max(0., -float(c.dist))
            self.contacts.append((a, b, f, depth, np.array(c.pos)))
            for g, other, sign in ((a, b, -1), (b, a, 1)):
                if g not in rev:
                    continue
                obj = rev[g]
                vertical = float(sign * (c.frame.reshape(3, 3).T @ force[:3])[2])
                if vertical > .001:
                    self.support[obj][other] = self.support[obj].get(other, 0) + vertical
                owner = self.owner.get(other)
                if owner and self.kind[owner] == 'fetch':
                    part = self.model.body(int(self.model.geom_bodyid[other])).name
                    if 'gripper_finger' in part:
                        side = 0 if '_r_gripper_' in part else 1
                        self.hand[obj].setdefault(owner, [0., 0.])[side] += f
                elif owner and self.kind[owner] == 'panda':
                    part = self.model.body(int(self.model.geom_bodyid[other])).name
                    if part.endswith(('left_finger', 'right_finger')):
                        side = 0 if part.endswith('left_finger') else 1
                        self.hand[obj].setdefault(owner, [0., 0.])[side] += f

    def _half(self, o):
        h = self.objects[o].get('half', self.objects[o].get('half_size'))
        return np.asarray(h, dtype=float)

    def supported(self, o, g):
        return self.support[o].get(g, 0) > self.objects[o]['mass'] * 9.81 * .45

    def held(self, o):
        return any(max(fs) > .02 for fs in self.hand[o].values())

    def at(self, o, s):
        p = self.object_position(o); t = np.array(self.spec['stations'][s]); h = self._half(o)
        R = self.data.xmat[self.objs[o]].reshape(3, 3)
        bottom = p[2] - np.abs(R[2]) @ h
        return (np.linalg.norm(p[:2] - t[:2]) < .012 and abs(bottom - t[2]) < .005
                and self.supported(o, self.stations[s]) and not self.held(o)
                and np.linalg.norm(self.velocity(self.objs[o])) < .05)

    def on(self, o):
        rel = self.data.xmat[self.base].reshape(3, 3).T @ (self.object_position(o) - self.tray_position())
        return bool(np.max(np.abs(rel[:2])) < .06 and abs(rel[2] - self._half(o)[2]) < .008
                    and self.supported(o, self.tray_geom) and not self.held(o))

    def carrier_stable(self):
        if self.kind[self.carrier] == 'drone':
            s = self.cctrl.state(self.data)
            return self.cctrl.at_target(self.data) and s['supported'] and s['mode'] == 'supported'
        return self.cctrl.at_target(self.data)

    def docked(self, dock):
        p = self.data.xpos[self.base]
        target = np.array(self.spec['docks'][dock])
        return np.linalg.norm(p[:2] - target[:2]) < .03 and self.carrier_stable()

    def robot_pos(self, rid):
        kind = self.kind[rid]
        if kind == 'fetch':
            return self.data.xpos[self.model.body(rid + '_base_link').id][:2]
        if kind == 'drone':
            return self.data.xpos[self.model.body(rid + '_x2').id][:2]
        return self.data.xpos[self.controllers[rid].base][:2]

    def robot_near(self, rid, key):
        key = 'initial' if key == 'start' else key
        return np.linalg.norm(self.robot_pos(rid) - np.array(self.task['robots_by_id'][rid][key])[:2]) < .05

    def hand_empty(self, r):
        c = self.controllers[r]
        thr = .035 if self.kind[r] == 'panda' else .045
        return np.min(self.data.qpos[c.fingers]) > thr

    def panda_holding(self, r):
        return any(max(self.hand[o].get(r, [0., 0.])) > .02 for o in self.objs)

    def drone_landed(self, r):
        s = self.controllers[r].state(self.data)
        return bool(s['supported'] and s['mode'] == 'supported' and np.max(np.abs(self.data.ctrl[self.controllers[r].motor_ids])) < 1e-9)

    def observe(self):
        state = set()
        for o in self.objs:
            for s in self.stations:
                if self.at(o, s):
                    state.add(f'At({o},{s})')
            if not self.is_panda and self.on(o):
                state.add(f'On({o},{self.carrier})')
        for s in self.stations:
            if not any(np.linalg.norm((self.object_position(o) - np.array(self.spec['stations'][s]))[:2]) < .09 for o in self.objs):
                state.add(f'Clear({s})')
        if not self.is_panda:
            if not any(np.linalg.norm((self.object_position(o) - self.tray_position())[:2]) < .09 and abs((self.object_position(o) - self.tray_position())[2]) < .09 for o in self.objs):
                state.add(f'TrayEmpty({self.carrier})')
            for dock in self.spec['docks']:
                if self.docked(dock):
                    state.add(f'Docked({self.carrier},{dock})')
        for r in self.spec['robots']:
            rid = r['id']
            if r['kind'] == 'fetch':
                if self.hand_empty(rid):
                    state.add(f'HandEmpty({rid})')
                if self.robot_near(rid, 'work'):
                    state.add(f'Docked({rid},work)')
                for key in ('start', 'initial', 'retreat'):
                    if self.robot_near(rid, key):
                        state.add(f'AtBase({rid},{key})')
            elif r['kind'] == 'drone':
                if self.drone_landed(rid):
                    state.add(f'RotorsStopped({rid})')
                    for key in ('start', 'initial', 'work', 'retreat'):
                        if self.robot_near(rid, key):
                            state.add(f'Landed({rid},{key})')
            elif r['kind'] == 'panda':
                if self.hand_empty(rid) and not self.panda_holding(rid):
                    state.add(f'HandEmpty({rid})')
                if self.controllers[rid].at_home(self.data):
                    state.add(f'Home({rid})')
            else:
                for key in ('start', 'initial', 'retreat'):
                    if self.robot_near(rid, key):
                        state.add(f'AtBase({rid},{key})')
        return state

    def request(self, action):
        if self.failure_reason:
            return False
        robot = action['robot']
        if robot in self.jobs and self.jobs[robot]['status'] == 'running':
            return self.jobs[robot]['key'] == action['name']
        for r, j in self.jobs.items():
            if j['status'] == 'running' and set(action.get('resources', ())) & set(j.get('resources', ())):
                return False
        for res in action.get('resources', ()):
            self.resources[res] = robot
        self.jobs[robot] = {'robot': robot, 'key': action['name'], 'status': 'running', 'phase': 'init',
                            'type': action['type'], 'definition': action, 'object': action.get('object'),
                            'started': self.sim_time, 'phase_started': self.sim_time, 'stable': 0., 'gap': 0.,
                            'resources': action.get('resources', ()),
                            'evidence': {'lift': 0., 'dual_samples': 0, 'max_slip': 0., 'max_force_gap': 0., 'nav_distance': 0.}}
        self.events.append({'time': self.sim_time, 'event': 'start', 'action': action['name'], 'robot': robot})
        return True

    def _phase(self, j, name):
        j['phase'] = name; j['phase_started'] = self.sim_time; j['stable'] = 0.
        self.events.append({'time': self.sim_time, 'event': 'phase', 'robot': j['robot'], 'phase': name})

    def destination(self, j):
        if j['type'] == 'Load':
            p = self.tray_position()
        else:
            p = np.array(self.spec['stations'][j['definition']['target']])
        return p + [0, 0, self.objects[j['object']]['half'][2]]

    def finish(self, j):
        j['status'] = 'success'
        for res in j['resources']:
            self.resources.pop(res, None)
        self.events.append({'time': self.sim_time, 'event': 'success', 'action': j['key'], 'evidence': j['evidence'].copy()})
        self.metrics['completed_actions'].append({'name': j['key'], 'seconds': self.sim_time - j['started'], **j['evidence']})

    def advance_job(self, j):
        if j['status'] != 'running':
            return
        phase = j['phase']; r = j['robot']; kind = self.kind[r]; age = self.sim_time - j['phase_started']
        t = j['type']
        if t in ('NavigateDock', 'Retreat'):
            if phase == 'init':
                goal=self.task['robots_by_id'][r]['work' if t == 'NavigateDock' else 'retreat'][:2]
                try:
                    j['nav_commands'],j['nav_proof']=self.navigation_route(r,goal)
                except NavigationError as exc:
                    self.fail(f'{r}/{t} static navigation rejected: {exc}')
                    return
                j['nav_index']=0
                self.events.append({'time':self.sim_time,'event':'navigation_plan',
                                    'robot':r,'action':j['key'],'audit':j['nav_proof'],
                                    'waypoints':[p.tolist() for p in j['nav_commands']]})
                self.bases[r].command(j['nav_commands'][0], 0.)
                self._phase(j, 'drive')
            elif self.bases[r].arrived(self.data):
                j['stable'] = j['stable'] + .02
                if j['stable'] > .3:
                    j['nav_index']+=1
                    j['stable']=0.
                    if j['nav_index']<len(j['nav_commands']):
                        self.bases[r].command(j['nav_commands'][j['nav_index']],0.)
                    else:
                        self.finish(j)
            elif age > 60:
                self.fail(f'{r}/{t} navigation timeout')
        elif t in ('WalkEmpty', 'WalkLoaded'):
            if phase == 'init':
                goal=self.spec['docks'][j['definition']['dock']][:2]
                try:
                    j['nav_commands'],j['nav_proof']=self.navigation_route(r,goal)
                except NavigationError as exc:
                    self.fail(f'{r}/{t} static navigation rejected: {exc}')
                    return
                j['nav_index']=0
                self.events.append({'time':self.sim_time,'event':'navigation_plan',
                                    'robot':r,'action':j['key'],'audit':j['nav_proof'],
                                    'waypoints':[p.tolist() for p in j['nav_commands']]})
                self.cctrl.command(j['nav_commands'][0], 0.)
                self._phase(j, 'walk')
            if j['nav_index']<len(j['nav_commands'])-1 and self.carrier_stable():
                near=np.linalg.norm(self.data.xpos[self.base,:2]-
                                    j['nav_commands'][j['nav_index']])<.10
                if near:
                    j['nav_index']+=1
                    self.cctrl.command(j['nav_commands'][j['nav_index']],0.)
            ready = self.carrier_stable() and self.docked(j['definition']['dock'])
            if t == 'WalkLoaded':
                ready = ready and self.on(j['object'])
            j['stable'] = j['stable'] + .02 if ready else 0.
            if j['stable'] > .5:
                self.finish(j)
            elif age > 500:
                self.fail(f'{r}/{t} motion timeout')
        elif t in ('FlyEmpty', 'FlyLoaded'):
            if phase == 'init':
                p = self.data.xpos[self.base].copy(); p[2] = self.spec['cruise_z']
                self.cctrl.command(p, 0.); self._phase(j, 'ascend')
            ready = self.cctrl.at_target(self.data)
            if ready and phase == 'ascend':
                p = np.array(self.spec['docks'][j['definition']['dock']]); p[2] = self.spec['cruise_z']
                self.cctrl.command(p, 0.); self._phase(j, 'cruise'); ready = False
            elif ready and phase == 'cruise':
                self.cctrl.command(self.spec['docks'][j['definition']['dock']], 0.)
                self._phase(j, 'land'); ready = False
            elif phase == 'land':
                ready = ready and self.carrier_stable() and (t == 'FlyEmpty' or self.on(j['object']))
            j['stable'] = j['stable'] + .02 if ready else 0.
            if j['stable'] > .6:
                self.finish(j)
            elif age > 120:
                self.fail(f'{r}/{t} flight timeout')
        elif t in ('Load', 'Unload'):
            self._advance_arm(j, phase, r, age)
        elif t == 'PickPlace':
            self._advance_panda(j, phase, r, age)
        else:
            self.fail(f'unknown action type {t}')

    def _arm_transition(self, j, name):
        j['phase'] = name; j['phase_started'] = self.sim_time; j['stable'] = 0.
        self.events.append({'time': self.sim_time, 'event': 'phase', 'robot': j['robot'], 'phase': name})
        r = j['robot']; o = j['object']; c = self.controllers[r]
        if name == 'approach':
            p = self.object_position(o); p[2] = j['height']; c.move(self.data, p, .15)
        elif name in ('descend', 'align'):
            c.move(self.data, self.object_position(o), .08)
        elif name == 'close':
            c.set_grip(True)
        elif name == 'lift':
            j['offset'] = self.object_position(o) - self.tcp_position(r)
            p = self.tcp_position(r); p[2] = j['height']; c.move(self.data, p, .10)
        elif name == 'transfer':
            p = self.destination(j) - j['offset']; p[2] = j['height']; c.move(self.data, p, .12)
        elif name == 'lower':
            p = self.destination(j) - (self.object_position(o) - self.tcp_position(r)); p[2] -= .001
            c.move(self.data, p, .06)
        elif name == 'release':
            c.set_grip(False)
        elif name == 'retreat':
            p = self.tcp_position(r); p[2] = max(j['height'], self.tray_position()[2] + .3); c.move(self.data, p, .12)
        elif name == 'home':
            c.go_home(self.data)

    def _advance_arm(self, j, phase, r, age):
        o = j['object']; c = self.controllers[r]
        if phase == 'init':
            c.set_grip(False)
            j['origin'] = self.object_position(o)
            j['height'] = max(j['origin'][2], self.destination(j)[2]) + .16
            self._arm_transition(j, 'open')
            return
        if age > max(14., c.duration + 6):
            self.fail(f'{r}/{phase}: timeout; IK {c.ik_error}, tcp={self.tcp_position(r).round(3)}')
            return
        if phase == 'open':
            if np.min(self.data.qpos[c.fingers]) > .045 and age > .2:
                self._arm_transition(j, 'approach')
        elif phase in ('approach', 'descend', 'align'):
            if c.arrived(self.data):
                if phase == 'align':
                    if age > .2 and np.linalg.norm(self.tcp_position(r) - self.object_position(o)) < .004:
                        self._arm_transition(j, 'close')
                else:
                    self._arm_transition(j, 'descend' if phase == 'approach' else 'align')
        elif phase == 'close':
            dual = min(self.hand[o].get(r, [0, 0])) > .05
            j['stable'] = j['stable'] + .02 if dual else 0.
            if j['stable'] > .25 and np.max(c.grip_cmd) < .005:
                self._arm_transition(j, 'lift')
            elif age > 3.5:
                self.fail(f'{r}: no stable bilateral grasp')
        elif phase == 'lift':
            if c.arrived(self.data):
                if j['evidence']['lift'] < .09:
                    self.fail('Cargo did not lift')
                else:
                    self._arm_transition(j, 'transfer')
        elif phase == 'transfer':
            if c.arrived(self.data):
                self._arm_transition(j, 'lower')
        elif phase == 'lower':
            support = self.tray_geom if j['type'] == 'Load' else self.stations[j['definition']['target']]
            ready = self.supported(o, support) and np.linalg.norm(self.object_position(o)[:2] - self.destination(j)[:2]) < .012
            j['stable'] = j['stable'] + .02 if ready else 0
            if j['stable'] > .12:
                self._arm_transition(j, 'release')
        elif phase == 'release':
            ok = self.on(o) if j['type'] == 'Load' else self.at(o, j['definition']['target'])
            ready = ok and np.min(self.data.qpos[c.fingers]) > .045 and not self.held(o)
            j['stable'] = j['stable'] + .02 if ready else 0
            if j['stable'] > .3:
                self._arm_transition(j, 'retreat')
        elif phase == 'retreat':
            if c.arrived(self.data):
                self._arm_transition(j, 'home')
        elif phase == 'home':
            if c.at_home(self.data):
                self._arm_transition(j, 'verify')
        elif phase == 'verify':
            ready = (self.on(o) if j['type'] == 'Load' else self.at(o, j['definition']['target'])) and c.at_home(self.data)
            j['stable'] = j['stable'] + .02 if ready else 0
            if j['stable'] > .5:
                self.finish(j)

    def _panda_destination(self, j):
        p = np.array(self.spec['stations'][j['definition']['dst']], dtype=float)
        return p + [0, 0, self._half(j['object'])[2]]

    def _panda_transition(self, j, name):
        j['phase'] = name; j['phase_started'] = self.sim_time; j['stable'] = 0.
        self.events.append({'time': self.sim_time, 'event': 'phase', 'robot': j['robot'], 'phase': name})
        r = j['robot']; o = j['object']; c = self.controllers[r]
        if name == 'approach':
            p = self.object_position(o); p[2] = j['height']; c.move(self.data, p, .15)
        elif name in ('descend', 'align'):
            c.move(self.data, self.object_position(o), .10 if name == 'descend' else .035)
        elif name == 'close':
            j['grip'] = 0.
        elif name == 'lift':
            j['offset'] = self.object_position(o) - self.tcp_position(r)
            p = self.tcp_position(r); p[2] = j['height']; c.move(self.data, p, .12)
        elif name == 'travel':
            p = self._panda_destination(j) - j['offset']; p[2] = j['height']; c.move(self.data, p, .16)
        elif name == 'lower':
            offset = self.object_position(o) - self.tcp_position(r)
            p = self._panda_destination(j) - offset; p[2] -= .001; c.move(self.data, p, .07)
        elif name == 'open_release':
            j['grip'] = 255.
        elif name == 'retreat':
            p = self.tcp_position(r); p[2] = j['height'] + .035; c.move(self.data, p, .14)
        elif name == 'home':
            c.go_home(self.data)

    def _advance_panda(self, j, phase, r, age):
        o = j['object']; c = self.controllers[r]
        if phase == 'init':
            j['grip'] = 255.
            j['origin'] = self.object_position(o)
            j['height'] = max(j['origin'][2], self._panda_destination(j)[2]) + .16
            self._panda_transition(j, 'open')
            return
        if age > max(14., c.duration + 6):
            self.fail(f'{r}/{phase}: timeout; IK {c.ik_error}, tcp={self.tcp_position(r).round(3)}')
            return
        if phase == 'open':
            if np.min(self.data.qpos[c.fingers]) > .035 and age > .12:
                self._panda_transition(j, 'approach')
        elif phase in ('approach', 'descend', 'align'):
            if c.arrived(self.data):
                if phase == 'align':
                    if np.linalg.norm((self.tcp_position(r) - self.object_position(o))[:2]) < .003 and age > .2:
                        self._panda_transition(j, 'close')
                else:
                    self._panda_transition(j, 'descend' if phase == 'approach' else 'align')
        elif phase == 'close':
            dual = min(self.hand[o].get(r, [0, 0])) > .05
            j['stable'] = j['stable'] + .02 if dual else 0.
            if j['stable'] > .2 and c.grip_cmd < 1.:
                self._panda_transition(j, 'lift')
            elif age > 2.8:
                self.fail(f'{r}/close: no stable bilateral grasp')
        elif phase == 'lift':
            if c.arrived(self.data):
                if j['evidence']['lift'] < .09:
                    self.fail('Cargo did not lift')
                else:
                    self._panda_transition(j, 'travel')
        elif phase == 'travel':
            if c.arrived(self.data):
                self._panda_transition(j, 'lower')
        elif phase == 'lower':
            ready = self.supported(o, self.table_geom) and np.linalg.norm(self.object_position(o)[:2] - self._panda_destination(j)[:2]) < .008
            j['stable'] = j['stable'] + .02 if ready else 0.
            if j['stable'] > .12:
                self._panda_transition(j, 'open_release')
        elif phase == 'open_release':
            ready = np.min(self.data.qpos[c.fingers]) > .035 and self.at(o, j['definition']['dst']) and not self.held(o)
            j['stable'] = j['stable'] + .02 if ready else 0.
            if j['stable'] > .2:
                self._panda_transition(j, 'retreat')
        elif phase == 'retreat':
            if c.arrived(self.data) and not self.held(o):
                self._panda_transition(j, 'home')
        elif phase == 'home':
            if c.at_home(self.data):
                self._panda_transition(j, 'verify')
        elif phase == 'verify':
            ready = c.at_home(self.data) and self.at(o, j['definition']['dst']) and not self.held(o)
            j['stable'] = j['stable'] + .02 if ready else 0.
            if j['stable'] > .5:
                self.finish(j)

    def audit(self):
        self._read_contacts(); m = self.metrics; m['physics_steps'] += 1
        for a, b, force, depth, point in self.contacts:
            m['max_contact_penetration_m'] = max(m['max_contact_penetration_m'], depth)
            if force < .05:
                continue
            ra, rb = self.owner.get(a), self.owner.get(b)
            forbidden = False
            if ra and rb:
                if ra != rb:
                    forbidden = True
                else:
                    forbidden = depth > .003
            elif ra or rb:
                robot, own, other = (ra, a, b) if ra else (rb, b, a)
                othername = self.model.geom(other).name or ''
                if other in self.objgeoms.values():
                    obj = next(o for o, g in self.objgeoms.items() if g == other)
                    if robot == self.carrier:
                        forbidden = own != self.tray_geom and 'tray' not in (self.model.geom(own).name or '')
                    else:
                        part = self.model.body(int(self.model.geom_bodyid[own])).name
                        is_finger = 'gripper_finger' in part or part.endswith(('left_finger', 'right_finger'))
                        active = any(j['robot'] == robot and j['object'] == obj and j['status'] == 'running' and j['phase'] in ('align', 'close', 'lift', 'transfer', 'travel', 'lower', 'release', 'open_release') for j in self.jobs.values())
                        forbidden = (not is_finger or not active)
                elif self.kind[robot] == 'fetch':
                    part = self.model.body(int(self.model.geom_bodyid[own])).name
                    # The low-friction base skirt and the two driven wheels are
                    # the only parts allowed to touch the ground/floor.
                    on_ground = othername in ('ground', 'floor')
                    forbidden = not on_ground or not (part.endswith('base_link') or 'wheel_' in part)
                elif self.kind[robot] == 'panda':
                    # A fixed arm may only touch the table through its base link;
                    # everything else (arm, hand) contacting the environment is
                    # forbidden.
                    part = self.model.body(int(self.model.geom_bodyid[own])).name
                    forbidden = not (part.endswith('link0') and othername == 'table_top')
                elif self.kind[robot] in ('go2', 'spot'):
                    feet = self.cctrl.feet
                    ground = othername in ('ground', 'walkway') or othername.startswith('obstacle_')
                    allowed = own in feet and ground
                    forbidden = not allowed
                else:
                    forbidden = not (own in self.cctrl.landing_geom_ids and othername.startswith('pad_'))
            elif a in self.objgeoms.values() or b in self.objgeoms.values():
                other = b if a in self.objgeoms.values() else a
                forbidden = (self.model.geom(other).name or '').startswith('obstacle_')
            if forbidden:
                m['max_forbidden_penetration_m'] = max(m['max_forbidden_penetration_m'], depth)
                record = {'time': self.sim_time, 'geoms': [self.model.geom(a).name, self.model.geom(b).name], 'force': force, 'depth': depth}
                if len(m['forbidden_contacts']) < 30:
                    m['forbidden_contacts'].append(record)
                if depth > .0002 or force > .5:
                    self.fail('Unexpected collision: ' + repr(record))
        if self.carrier:
            R = self.data.xmat[self.base].reshape(3, 3)
            tilt = math.acos(float(np.clip(R[2, 2], -1, 1)))
            max_tilt = .55 if self.kind[self.carrier] == 'drone' else .30
            if tilt > max_tilt:
                self.fail('Carrier lost stable attitude')
        for o in self.objs:
            delta = float(np.linalg.norm(self.object_position(o) - self.last_positions[o]))
            self.last_positions[o] = self.object_position(o)
            speed = np.linalg.norm(self.velocity(self.objs[o])[3:])
            m['max_cargo_speed'] = max(m['max_cargo_speed'], float(speed))
            if speed > 1.5 or self.object_position(o)[2] < -.02:
                self.fail('Cargo fell or moved abnormally fast')
        for j in list(self.jobs.values()):
            if j['status'] != 'running':
                continue
            o = j.get('object'); r = j['robot']; p = j['phase']; ev = j['evidence']
            if j['type'] in ('Load', 'Unload', 'PickPlace'):
                ev['lift'] = max(ev['lift'], float(self.object_position(o)[2] - j['origin'][2]))
                dual = min(self.hand[o].get(r, [0, 0])) > .05
                if dual:
                    ev['dual_samples'] += 1; m['bilateral_grasp_samples'] += 1
                if p in ('lift', 'transfer', 'travel', 'lower'):
                    slip = float(np.linalg.norm(self.object_position(o) - self.tcp_position(r) - j['offset']))
                    ev['max_slip'] = max(ev['max_slip'], slip); m['max_grasp_slip_m'] = max(m['max_grasp_slip_m'], slip)
                    permitted = set(self.stations.values())
                    if self.carrier:
                        permitted.add(self.tray_geom)
                    supported = any(g in permitted and self.supported(o, g) for g in self.support[o])
                    j['gap'] = j['gap'] + .002 if not dual and not supported else 0
                    ev['max_force_gap'] = max(ev['max_force_gap'], j['gap'])
                    if slip > .012 or j['gap'] > .02001:
                        self.fail(f'{r}/{p}: grasp lost, slip={slip:.5f}, gap={j["gap"]:.4f}')
            elif j['type'] in ('WalkLoaded', 'FlyLoaded'):
                rel = R.T @ (self.object_position(o) - self.tray_position())
                if np.max(np.abs(rel[:2])) > .065 or rel[2] < 0 or rel[2] > .1:
                    self.fail('Cargo left the physical tray')
        running = sum(1 for j in self.jobs.values() if j['status'] == 'running')
        m['max_concurrent_jobs'] = max(m['max_concurrent_jobs'], running)
        if running > 1:
            m['concurrent_frames'] += 1
        m['concurrent_samples'] += 1
        if any(w.number for w in self.data.warning) or not np.isfinite(self.data.qpos).all():
            self.fail('MuJoCo solver warning/non-finite state')

    def snapshot(self):
        running = [j for j in self.jobs.values() if j['status'] == 'running']
        carrier_pos = self.data.xpos[self.base].tolist() if self.carrier else None
        self.snapshots.append({'time': self.sim_time, 'qpos': self.data.qpos.copy(), 'qvel': self.data.qvel.copy(),
                               'ctrl': self.data.ctrl.copy(),
                               'actions': [j['key'] for j in running],
                               'phase': 'settle' if self.settling else ('idle' if not running else '+'.join(j['phase'] for j in running)),
                               'robots': [j['robot'] for j in running],
                               'concurrent': len(running),
                               'contact_evidence': {o: {'position': self.object_position(o).tolist()} for o in self.objs},
                               'carrier_position': carrier_pos})

    def step(self):
        if self.failure_reason:
            return
        for j in list(self.jobs.values()):
            self.advance_job(j)
        if self.failure_reason:
            return
        for r, c in self.controllers.items():
            if self.kind[r] == 'fetch':
                c.update(self.data, .02)
                if r in self.bases:
                    self.bases[r].update(self.data, .02)
            elif self.kind[r] == 'panda':
                job = self.jobs.get(r)
                grip = job.get('grip', 255.) if job and job['status'] == 'running' else 255.
                c.update(self.data, grip, .02)
        for substep in range(10):
            for r, c in self.controllers.items():
                if self.kind[r] == 'panda':
                    c.write_ctrl(self.data, (substep + 1) / 10.)
                elif self.kind[r] != 'fetch':
                    c.update(self.data, .002)
            mujoco.mj_step(self.model, self.data)
            mujoco.mj_forward(self.model, self.data)
            self.audit()
            if self.failure_reason:
                return
        self.tick_index += 1
        self.snapshot()
        if self.sim_time > self.spec.get('max_sim_time', 800):
            self.fail('Task simulation timeout')

    def success(self, goal):
        return not self.failure_reason and set(goal) <= self.observe() and not any(j['status'] == 'running' for j in self.jobs.values())
