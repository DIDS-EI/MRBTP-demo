"""真实接触 Panda Transfer。执行期只经 ctrl / mj_step 改变物理状态。"""
from copy import deepcopy
import numpy as np
import mujoco

from .scene_builder import build_scene
from .controller import PandaController


class PhysicsWorld:
    PHASES = ('open', 'approach', 'descend', 'align', 'close', 'lift', 'travel',
              'lower', 'open_release', 'retreat', 'home', 'verify')

    def __init__(self, spec: dict, seed=0):
        self.spec = deepcopy(spec)
        self.xml = build_scene(self.spec)
        self.model = mujoco.MjModel.from_xml_string(self.xml)
        self.data = mujoco.MjData(self.model)
        self.controllers = {r['id']: PandaController(self.model, r) for r in self.spec['robots']}
        self.objects = {o['id']: o for o in self.spec['objects']}
        self.object_bodies = {o: self.model.body(f'object_{o}').id for o in self.objects}
        self.object_geoms = {o: self.model.geom(f'object_{o}_geom').id for o in self.objects}
        self.capabilities = {(str(r['robot']), r['src'], r['dst']) for r in self.spec['routes']}
        self.table_geom = self.model.geom('table_top').id
        self.obstacle_geoms = [self.model.geom('obstacle_' + o['name']).id for o in self.spec.get('obstacles', [])]
        self.geom_owners = {}
        self.geom_parts = {}
        self.geom_names = {}
        for g in range(self.model.ngeom):
            b = self.model.geom_bodyid[g]
            name = mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_BODY, b) or ''
            self.geom_names[g] = mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_GEOM, g) or f'geom{g}'
            for robot in self.controllers:
                if name.startswith(robot + '_'):
                    self.geom_owners[g] = robot
                    self.geom_parts[g] = name[len(robot) + 1:]
        self.geom_objects = {g: o for o, g in self.object_geoms.items()}
        self.reset(seed)

    @property
    def sim_time(self):
        return float(self.data.time)

    def reset(self, seed=0):
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        # MuJoCo's borrowed NumPy views cannot be made writable again. A reset
        # creates fresh solver data rather than bypassing the execution guard.
        if not self.data.qpos.flags.writeable or not self.data.qvel.flags.writeable:
            self.data = mujoco.MjData(self.model)
        mujoco.mj_resetData(self.model, self.data)
        for c in self.controllers.values():
            # 仅 reset 允许写实际机器人初态；物体由 MJCF 的 freejoint 初态定义。
            self.data.qpos[c.qadr] = c.home
            self.data.qpos[c.fingers] = .04
        mujoco.mj_forward(self.model, self.data)
        for c in self.controllers.values():
            c.reset(self.data)
            c.write_ctrl(self.data)
        self.jobs = {}
        self.events = []
        self.failure_reason = None
        self._lock_owner = None
        self._last_warning = np.array([w.number for w in self.data.warning])
        self._previous_positions = {o: self.object_position(o) for o in self.objects}
        self._initial_positions = {o: self.object_position(o) for o in self.objects}
        self.metrics = {
            'mode': 'strict_actuator_contact', 'mujoco_version': mujoco.__version__,
            'robot_gravcomp': 1.0, 'object_gravcomp': 0.0, 'object_welds': 0,
            'execution_qpos_writes': 0, 'execution_qvel_writes': 0,
            'substeps': 0, 'transfers_started': 0, 'transfers_succeeded': 0,
            'max_penetration': 0.0, 'max_forbidden_penetration': 0.0,
            'collision_counts': {}, 'objects': {o: {'max_speed': 0., 'max_angular_speed': 0.,
                'max_step_displacement': 0., 'path_length': 0., 'max_lift': 0.,
                'min_obstacle_clearance': None} for o in self.objects},
            'substep_samples': [], 'transfers': [],
        }
        self._read_contacts()
        self._event('reset', seed=seed, robot_gravcomp=1.0, object_gravcomp=0.0)

    def object_position(self, obj):
        return self.data.xpos[self.object_bodies[obj]].copy()

    def tcp_position(self, robot):
        return self.data.site_xpos[self.controllers[robot].site].copy()

    def object_velocity(self, obj):
        velocity = np.zeros(6)
        mujoco.mj_objectVelocity(self.model, self.data, mujoco.mjtObj.mjOBJ_BODY,
                                self.object_bodies[obj], velocity, 0)
        return velocity[3:].copy(), velocity[:3].copy()

    def _event(self, kind, **kwargs):
        self.events.append({'time': self.sim_time, 'type': kind, **kwargs})

    def _fail(self, reason, robot=None):
        if self.failure_reason is None:
            self.failure_reason = reason
            self._event('failure', robot=robot, reason=reason)
        for rid, job in self.jobs.items():
            if job['status'] == 'running':
                job['status'] = 'failure'
                job['failure_reason'] = reason
                job['evidence'].update(status='failure', failed_at=self.sim_time, failure_reason=reason)
                self.controllers[rid].hold()
        # 故障时保持锁，不能把占用区交给另一机械臂。

    def job_status(self, robot):
        return self.jobs.get(robot, {}).get('status', 'idle')

    def clear_job(self, robot):
        if self.job_status(robot) == 'success':
            del self.jobs[robot]

    def start_transfer(self, robot: str, obj: str, src: str, dst: str) -> bool:
        robot = str(robot)
        old = self.jobs.get(robot)
        if old is not None:
            return old['key'] == (obj, src, dst) and old['status'] in ('running', 'success')
        if self.failure_reason or robot not in self.controllers or obj not in self.objects:
            return False
        if self._lock_owner is not None:
            return False
        if (robot, src, dst) not in self.capabilities:
            return False
        state = self.observe()
        if f'At({obj},{src})' not in state or f'Free({robot})' not in state or f'Clear({dst})' not in state:
            return False
        self._lock_owner = robot
        c = self.controllers[robot]
        pos = self.object_position(obj)
        target = np.array(self.spec['stations'][dst], dtype=float)
        half = np.asarray(self.objects[obj].get('half_size', [.023] * 3))
        target[2] += half[2]
        height = max(pos[2], target[2]) + .16
        for obstacle in self.spec.get('obstacles', []):
            # 保守使用场景最高障碍；负载底部保留 65 mm 净空。
            height = max(height, obstacle['pos'][2] + obstacle['half_size'][2] + half[2] + .065)
        evidence = {'robot': robot, 'object': obj, 'src': src, 'dst': dst, 'started': self.sim_time,
                    'dual_contact_substeps': 0, 'max_dual_normal_force': [0., 0.], 'max_lift': 0.,
                    'max_grasp_slip': 0., 'released_support_substeps': 0, 'max_dual_force_gap_seconds': 0.}
        job = {'robot': robot, 'object': obj, 'src': src, 'dst': dst, 'key': (obj, src, dst),
               'status': 'running', 'phase': 'open', 'phase_started': self.sim_time,
               'started': self.sim_time, 'source_position': pos, 'target': target, 'height': height,
               'grip': 255., 'stable': 0., 'dual_stable': 0., 'grasp_offset': None,
               'evidence': evidence}
        self.jobs[robot] = job
        self.metrics['transfers'].append(evidence)
        self.metrics['transfers_started'] += 1
        c.hold()
        self._event('transfer_started', robot=robot, object=obj, src=src, dst=dst)
        self._event('phase', robot=robot, phase='open')
        return True

    def _transition(self, robot, phase):
        job = self.jobs[robot]
        c = self.controllers[robot]
        obj = job['object']
        job['phase'], job['phase_started'], job['stable'] = phase, self.sim_time, 0.
        self._event('phase', robot=robot, object=obj, phase=phase)
        if phase == 'approach':
            goal = job['source_position'].copy()
            goal[2] = job['height']
            c.move(self.data, goal)
        elif phase in ('descend', 'align'):
            # TCP 位于两侧真实指垫中点，而不是手掌。
            goal = self.object_position(obj)
            c.move(self.data, goal, speed=.10 if phase == 'descend' else .035)
        elif phase == 'close':
            job['grip'] = 0.
        elif phase == 'lift':
            job['grasp_offset'] = self.object_position(obj) - self.tcp_position(robot)
            goal = self.tcp_position(robot)
            goal[2] = job['height']
            c.move(self.data, goal, speed=.12)
        elif phase == 'travel':
            goal = job['target'] - job['grasp_offset']
            goal[2] = job['height']
            c.move(self.data, goal, speed=.16)
        elif phase == 'lower':
            # 使用当前物体-TCP 偏移，先消除带载弹性偏差再缓慢落桌。
            offset = self.object_position(obj) - self.tcp_position(robot)
            goal = job['target'] - offset
            goal[2] -= .001
            c.move(self.data, goal, speed=.07)
        elif phase == 'open_release':
            job['grip'] = 255.
        elif phase == 'retreat':
            goal = self.tcp_position(robot)
            goal[2] = job['height'] + .035
            c.move(self.data, goal, speed=.14)
        elif phase == 'home':
            c.go_home(self.data)

    def _advance_fsm(self, robot):
        job = self.jobs[robot]
        if job['status'] != 'running':
            return
        c = self.controllers[robot]
        phase, obj = job['phase'], job['object']
        age = self.sim_time - job['phase_started']
        if age > max(9., c.duration + 5.):
            self._fail(f'{robot}/{phase}: 阶段超时，TCP={self.tcp_position(robot).round(4).tolist()}，IK残差={c.ik_error}', robot)
            return
        if phase == 'open':
            if np.min(self.data.qpos[c.fingers]) > .035 and age > .12:
                self._transition(robot, 'approach')
        elif phase in ('approach', 'descend', 'align'):
            if c.arrived(self.data):
                if phase == 'align':
                    error = np.linalg.norm((self.tcp_position(robot) - self.object_position(obj))[:2])
                    if error < .003 and age > .2:
                        self._transition(robot, 'close')
                else:
                    self._transition(robot, 'descend' if phase == 'approach' else 'align')
        elif phase == 'close':
            if job['dual_stable'] >= .20 and c.grip_cmd < 1.:
                self._transition(robot, 'lift')
            elif age > 2.8 or (age > 1.2 and np.max(self.data.qpos[c.fingers]) < .006):
                self._fail(f'{robot}/close: 夹取失败，没有持续同时双指接触', robot)
        elif phase == 'lift':
            if c.arrived(self.data):
                if job['evidence']['max_lift'] < .09:
                    self._fail(f'{robot}/lift: 物体没有随夹爪抬升', robot)
                else:
                    self._event('lift_verified', robot=robot, object=obj, height=job['evidence']['max_lift'])
                    self._transition(robot, 'travel')
        elif phase == 'travel':
            if c.arrived(self.data):
                self._transition(robot, 'lower')
        elif phase == 'lower':
            pos = self.object_position(obj)
            v, _ = self.object_velocity(obj)
            ready = (self.contacts[obj]['support_force'] > self.objects[obj].get('mass', .07) * 9.81 * .45
                     and np.linalg.norm(pos[:2] - job['target'][:2]) < .008 and np.linalg.norm(v) < .025)
            job['stable'] = job['stable'] + .02 if ready else 0.
            if job['stable'] >= .12:
                self._transition(robot, 'open_release')
        elif phase == 'open_release':
            ready = (np.min(self.data.qpos[c.fingers]) > .035 and self._at(obj, job['dst'])
                     and not self.contacts[obj]['hand_robots'])
            job['stable'] = job['stable'] + .02 if ready else 0.
            if job['stable'] >= .2:
                self._event('release_verified', robot=robot, object=obj, support_force=self.contacts[obj]['support_force'])
                self._transition(robot, 'retreat')
        elif phase == 'retreat':
            if c.arrived(self.data) and not self.contacts[obj]['hand_robots']:
                self._transition(robot, 'home')
        elif phase == 'home':
            if c.at_home(self.data) and self.sim_time - c.started >= c.duration:
                self._transition(robot, 'verify')
        elif phase == 'verify':
            ready = c.at_home(self.data) and self._at(obj, job['dst']) and not self.contacts[obj]['hand_robots']
            job['stable'] = job['stable'] + .02 if ready else 0.
            if job['stable'] >= .5:
                job['status'] = 'success'
                job['evidence']['finished'] = self.sim_time
                job['evidence']['final_position'] = self.object_position(obj).tolist()
                self.metrics['transfers_succeeded'] += 1
                self._lock_owner = None
                self._event('transfer_success', robot=robot, object=obj, dst=job['dst'])

    def _read_contacts(self):
        contacts = {o: {'support_force': 0., 'hand_robots': set(), 'finger_forces': {r: [0., 0.] for r in self.controllers},
                        'pairs': []} for o in self.objects}
        forbidden = []
        penetration = 0.
        force = np.zeros(6)
        for i in range(self.data.ncon):
            con = self.data.contact[i]
            a, b = int(con.geom1), int(con.geom2)
            mujoco.mj_contactForce(self.model, self.data, i, force)
            normal_force = float(max(force[0], 0.))
            depth = max(0., -float(con.dist))
            penetration = max(penetration, depth)
            ra, rb = self.geom_owners.get(a), self.geom_owners.get(b)
            oa, ob = self.geom_objects.get(a), self.geom_objects.get(b)
            for obj, other, g in ((oa, b, a), (ob, a, b)):
                if obj is None:
                    continue
                info = contacts[obj]
                info['pairs'].append((self.geom_names[g], self.geom_names[other], normal_force, depth))
                owner, part = self.geom_owners.get(other), self.geom_parts.get(other)
                if owner:
                    info['hand_robots'].add(owner)
                    if part in ('left_finger', 'right_finger'):
                        info['finger_forces'][owner][0 if part == 'left_finger' else 1] += normal_force
                if (other == self.table_geom and abs(con.frame[2]) > .75
                        and con.pos[2] < self.object_position(obj)[2] - .008):
                    info['support_force'] += normal_force * abs(float(con.frame[2]))
            kind = None
            if ra and rb:
                kind = 'robot_robot' if ra != rb else 'robot_self'
            elif ra or rb:
                robot, rg, other, obj = (ra, a, b, ob) if ra else (rb, b, a, oa)
                part = self.geom_parts[rg]
                if obj:
                    job = self.jobs.get(robot)
                    allowed = (job is not None and job['status'] == 'running' and job['object'] == obj
                               and part in ('left_finger', 'right_finger')
                               and job['phase'] in ('align', 'close', 'lift', 'travel', 'lower', 'open_release'))
                    if not allowed:
                        kind = 'robot_object'
                elif not (part == 'link0' and other == self.table_geom):
                    kind = 'robot_obstacle' if self.geom_names[other].startswith('obstacle_') else 'robot_environment'
            elif (oa or ob) and self.geom_names[b if oa else a].startswith('obstacle_'):
                kind = 'object_obstacle'
            if kind:
                forbidden.append({'kind': kind, 'geoms': [self.geom_names[a], self.geom_names[b]],
                                  'penetration': depth, 'force': normal_force})
        self.contacts = contacts
        self._forbidden_contacts = forbidden
        self._penetration = penetration

    def hand_contacts(self, robot, obj):
        """返回当前子步真实双侧法向力，以及任一手/臂接触标记。"""
        info = self.contacts[obj]
        return {'left_force': info['finger_forces'][robot][0], 'right_force': info['finger_forces'][robot][1],
                'contact': robot in info['hand_robots']}

    def _bottom(self, obj):
        half = np.asarray(self.objects[obj].get('half_size', [.023] * 3))
        rotation = self.data.xmat[self.object_bodies[obj]].reshape(3, 3)
        return float(self.object_position(obj)[2] - np.abs(rotation[2]) @ half)

    def _at(self, obj, station):
        p, s = self.object_position(obj), np.asarray(self.spec['stations'][station])
        v, w = self.object_velocity(obj)
        info = self.contacts[obj]
        return (np.linalg.norm(p[:2] - s[:2]) < .012 and abs(self._bottom(obj) - s[2]) < .004
                and info['support_force'] > self.objects[obj].get('mass', .07) * 9.81 * .5
                and np.linalg.norm(v) < .02 and np.linalg.norm(w) < .25 and not info['hand_robots'])

    def observe(self) -> set[str]:
        state = {f'Capable({r},{s},{d})' for r, s, d in self.capabilities}
        for obj in self.objects:
            for station in self.spec['stations']:
                if self._at(obj, station):
                    state.add(f'At({obj},{station})')
            for robot in self.controllers:
                f = self.contacts[obj]['finger_forces'][robot]
                if min(f) > .05:
                    state.add(f'Grasped({robot},{obj})')
                if robot in self.contacts[obj]['hand_robots']:
                    state.add(f'Contact({robot},{obj})')
        for station, p in self.spec['stations'].items():
            occupied = any(np.linalg.norm(self.object_position(obj)[:2] - np.asarray(p)[:2]) < .065
                           and abs(self._bottom(obj) - p[2]) < .03 for obj in self.objects)
            if not occupied:
                state.add(f'Clear({station})')
        for robot, c in self.controllers.items():
            if (self.job_status(robot) != 'running' and c.at_home(self.data)
                    and not any(robot in v['hand_robots'] for v in self.contacts.values())):
                state.add(f'Free({robot})')
        return state

    def _audit_substep(self):
        self._read_contacts()
        m = self.metrics
        m['substeps'] += 1
        m['max_penetration'] = max(m['max_penetration'], self._penetration)
        for contact in self._forbidden_contacts:
            kind = contact['kind']
            m['collision_counts'][kind] = m['collision_counts'].get(kind, 0) + 1
            m['max_forbidden_penetration'] = max(m['max_forbidden_penetration'], contact['penetration'])
            if contact['force'] > .05 and contact['penetration'] > .0002:
                self._fail(f"异常碰撞 {kind}: {contact['geoms']}, 穿透 {contact['penetration']:.6f}m")
        sample = {'time': self.sim_time, 'objects': {}, 'forbidden': self._forbidden_contacts,
                  'max_penetration': self._penetration}
        for obj in self.objects:
            pos = self.object_position(obj)
            v, w = self.object_velocity(obj)
            delta = float(np.linalg.norm(pos - self._previous_positions[obj]))
            self._previous_positions[obj] = pos
            om = m['objects'][obj]
            om['max_speed'] = max(om['max_speed'], float(np.linalg.norm(v)))
            om['max_angular_speed'] = max(om['max_angular_speed'], float(np.linalg.norm(w)))
            om['max_step_displacement'] = max(om['max_step_displacement'], delta)
            om['path_length'] += delta
            if self.obstacle_geoms:
                clearance = min(float(mujoco.mj_geomDistance(self.model, self.data,
                                self.object_geoms[obj], g, 10., None)) for g in self.obstacle_geoms)
                old_clearance = om['min_obstacle_clearance']
                om['min_obstacle_clearance'] = clearance if old_clearance is None else min(clearance, old_clearance)
            om['max_lift'] = max(om['max_lift'], float(pos[2] - self._initial_positions[obj][2]))
            ci = self.contacts[obj]
            sample['objects'][obj] = {'position': pos.tolist(), 'velocity': v.tolist(), 'angular_velocity': w.tolist(),
                                      'displacement': delta, 'support_force': ci['support_force'],
                                      'finger_forces': deepcopy(ci['finger_forces']), 'contacts': ci['pairs']}
            if delta > .015 or np.linalg.norm(v) > 1.5:
                self._fail(f'{obj}: 货物异常高速或单步位移')
            if pos[2] < self.spec['table']['center'][2] - self.spec['table']['half_size'][2]:
                self._fail(f'{obj}: 货物掉出台面')
        m['substep_samples'].append(sample)
        for robot, job in self.jobs.items():
            if job['status'] != 'running':
                continue
            obj, phase = job['object'], job['phase']
            evidence = job['evidence']
            forces = self.contacts[obj]['finger_forces'][robot]
            dual = min(forces) > .05
            job['dual_stable'] = job['dual_stable'] + .002 if dual else 0.
            if dual:
                evidence['dual_contact_substeps'] += 1
                evidence['max_dual_normal_force'] = [max(a, b) for a, b in zip(evidence['max_dual_normal_force'], forces)]
            pos = self.object_position(obj)
            evidence['max_lift'] = max(evidence['max_lift'], float(pos[2] - job['source_position'][2]))
            if phase in ('lift', 'travel', 'lower'):
                offset = pos - self.tcp_position(robot)
                slip = float(np.linalg.norm(offset - job['grasp_offset']))
                evidence['max_grasp_slip'] = max(evidence['max_grasp_slip'], slip)
                supported = self.contacts[obj]['support_force'] > .2
                # Constraint force allocation can cross zero briefly at table liftoff.
                # Debounce for at most 10 ms, while retaining the slip gate and
                # reporting the maximum force gap. Sustained contact loss fails.
                missing = not dual and not (phase in ('lift', 'lower') and supported)
                job['dual_gap'] = job.get('dual_gap', 0.) + .002 if missing else 0.
                evidence['max_dual_force_gap_seconds'] = max(evidence['max_dual_force_gap_seconds'], job['dual_gap'])
                if job['dual_gap'] > .010001 or slip > .012:
                    self._fail(f'{robot}/{phase}: 抓持丢失，双指力={forces}，滑移={slip:.5f}m', robot)
            if phase in ('open_release', 'retreat', 'home', 'verify') and self._at(obj, job['dst']):
                evidence['released_support_substeps'] += 1
            if phase in ('retreat', 'home', 'verify') and not self._at(obj, job['dst']):
                self._fail(f'{robot}/{phase}: 释放后目标支撑或稳定状态丢失', robot)
        warnings = np.array([w.number for w in self.data.warning])
        if np.any(warnings > self._last_warning) or not np.all(np.isfinite(self.data.qpos)):
            self._fail('MuJoCo 数值异常或约束缓存警告')
        self._last_warning = warnings

    def step(self):
        # A failed rollout is frozen until reset; never integrate hidden motion.
        if self.failure_reason:
            return
        for robot in list(self.jobs):
            self._advance_fsm(robot)
            if self.failure_reason:
                return
        for robot, c in self.controllers.items():
            job = self.jobs.get(robot)
            grip = job['grip'] if job else 255.
            c.update(self.data, grip)
        # 所有机器人写完控制后统一步进，不按机器人分别推进世界。
        for substep in range(10):
            for c in self.controllers.values():
                c.write_ctrl(self.data, (substep + 1) / 10.)
            mujoco.mj_step(self.model, self.data)
            # mj_step 后刷新与积分后 qpos 一致的 FK、速度及接触/约束力。
            mujoco.mj_forward(self.model, self.data)
            self._audit_substep()
            if self.failure_reason:
                break
        if self.sim_time > self.spec.get('max_sim_time', 100):
            self._fail('超过 max_sim_time')
