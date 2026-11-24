"""MRBTP action models and per-robot BT execution for the native restaurant world."""
from pathlib import Path
from math import dist
import re
import sys
from types import SimpleNamespace

import py_trees
from py_trees.common import Status

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) in sys.path:
    sys.path.remove(str(PROJECT_ROOT))
sys.path.insert(1, str(PROJECT_ROOT))

from core.btp import MRBTP
from core.behavior_tree.base_nodes.Action import Action
from core.behavior_tree.base_nodes.Condition import Condition
from core.behavior_tree.behavior_library import BehaviorLibrary
from core.envs.mujoco.planning_action import PlanningAction


def completed(action):
    return 'Completed(' + ','.join(str(action.get(k, '-')) for k in
                                  ('robot', 'type', 'src', 'dst', 'dock')) + ')'


def action_models(task):
    actions = []
    terminal = set()

    def add(robot, kind, resources, pre, effects, delete=(), **params):
        action = dict(robot=robot, type=kind, resources=tuple(resources), **params)
        args = [robot] + [str(params[k]) for k in ('object', 'src', 'dst', 'dock', 'target') if k in params]
        action['name'] = kind + '(' + ','.join(args) + ')'
        milestone = completed(action)
        model = PlanningAction(action['name'], set(pre), (set(effects) - set(pre)) | {milestone}, set(delete))
        actions.append((action, model))
        return milestone

    if task['kind'] == 'panda':
        routes = [('arm0', 'source', 'handoff0'), ('arm1', 'handoff0', 'handoff1'),
                  ('arm2', 'handoff1', 'goal')]
        for robot, source, target in routes:
            done = add(robot, 'PickPlace', ('parcel', source, target),
                       {f'At(parcel,{source})', f'Clear({target})', f'HandEmpty({robot})', f'Home({robot})'},
                       {f'At(parcel,{target})', f'Clear({source})'},
                       {f'At(parcel,{source})', f'Clear({target})'},
                       object='parcel', src=source, dst=target)
            terminal.add(done)
        return actions, terminal

    carrier = task['carrier']
    drone = task['kind'] == 'drone'
    pickup = f'Docked({carrier},pickup)'
    delivery = f'Docked({carrier},delivery)'
    empty = f'TrayEmpty({carrier})'
    on = f'On(parcel,{carrier})'
    rotors = {f'RotorsStopped({carrier})'} if drone else set()
    loaded = None
    if 'source' in task['stations']:
        if drone:
            arrived = add(carrier, 'FlyEmpty', ('air_lane', 'load_bay'),
                          {empty, f'Landed({carrier},start)', *rotors},
                          {pickup, f'Landed({carrier},work)', *rotors},
                          {f'Landed({carrier},start)'}, dock='pickup')
        else:
            arrived = None
        nav_pre = {f'AtBase(fetch0,start)', 'HandEmpty(fetch0)'}
        if arrived:
            nav_pre.add(arrived)
        nav = add('fetch0', 'NavigateDock', ('load_bay',), nav_pre,
                  {'Docked(fetch0,work)'},
                  {'AtBase(fetch0,start)', 'AtBase(fetch0,initial)', 'AtBase(fetch0,retreat)'})
        loaded = add('fetch0', 'Load', ('load_bay', 'parcel'),
                     {nav, 'Docked(fetch0,work)', 'At(parcel,source)', pickup, empty,
                      'HandEmpty(fetch0)', *rotors},
                     {on, 'Clear(source)'}, {'At(parcel,source)', empty}, object='parcel')
        retreat = add('fetch0', 'Retreat', ('fetch0_retreat',),
                      {loaded, 'Docked(fetch0,work)', 'HandEmpty(fetch0)'},
                      {'AtBase(fetch0,retreat)', 'AtBase(fetch0,start)', 'AtBase(fetch0,initial)'},
                      {'Docked(fetch0,work)'})
        terminal.add(retreat)

    departure = pickup if loaded else f'AtBase({carrier},start)'
    move_pre = {on, departure, *rotors}
    if loaded:
        move_pre.add(loaded)
    motion = 'FlyLoaded' if drone else 'WalkLoaded'
    move_effects = {delivery, *rotors}
    carrier_spec = next(r for r in task['robots'] if r['id'] == carrier)
    if task['kind'] == 'go2' and dist(task['docks']['delivery'][:2], carrier_spec['retreat'][:2]) < .03:
        move_effects.add(f'AtBase({carrier},retreat)')
    moved = add(carrier, motion, ('air_lane' if drone else 'ground_lane', 'parcel'),
                move_pre, move_effects, {pickup}, object='parcel', dock='delivery')
    nav_pre = {'AtBase(fetch1,start)', 'HandEmpty(fetch1)'}
    if drone:
        nav_pre |= {moved, delivery, *rotors}
    nav = add('fetch1', 'NavigateDock', ('unload_bay',), nav_pre,
              {'Docked(fetch1,work)'},
              {'AtBase(fetch1,start)', 'AtBase(fetch1,initial)', 'AtBase(fetch1,retreat)'})
    unloaded = add('fetch1', 'Unload', ('unload_bay', 'parcel'),
                   {nav, moved, 'Docked(fetch1,work)', delivery, on, 'Clear(goal)',
                    'HandEmpty(fetch1)', *rotors},
                   {'At(parcel,goal)', empty}, {on, 'Clear(goal)'}, object='parcel', target='goal')
    retreat = add('fetch1', 'Retreat', ('fetch1_retreat',),
                  {unloaded, 'Docked(fetch1,work)', 'HandEmpty(fetch1)'},
                  {'AtBase(fetch1,retreat)', 'AtBase(fetch1,start)', 'AtBase(fetch1,initial)'},
                  {'Docked(fetch1,work)'})
    terminal.add(retreat)
    if drone or task['kind'] == 'spot':
        motion = 'FlyEmpty' if drone else 'WalkEmpty'
        effects = {f'Landed({carrier},retreat)', *rotors} if drone else {f'AtBase({carrier},retreat)'}
        retreat = add(carrier, motion, ('air_retreat' if drone else 'ground_retreat',),
                      {unloaded, empty, delivery, *rotors}, effects,
                      {delivery, f'Landed({carrier},work)'}, dock='retreat')
        terminal.add(retreat)
    else:
        terminal.add(moved)
    return actions, terminal


class RestaurantCondition(Condition):
    def update(self):
        return Status.SUCCESS if self.name in self.env.state else Status.FAILURE


class RestaurantAction(Action):
    def update(self):
        env = self.env
        world = env.world
        if world.failure_reason:
            return Status.FAILURE
        action, model = env.models[self.name]
        robot = action['robot']
        if robot != self.agent.robot_id:
            world.fail('Tree tried to control another robot')
            return Status.FAILURE
        job = world.jobs.get(robot)
        if job and job['status'] == 'running':
            if job['key'] != self.name:
                world.fail('Tree changed active action identity')
                return Status.FAILURE
            env.permissions[robot] = self.name
            return Status.RUNNING
        if completed(action) in env.milestones:
            return Status.SUCCESS
        if not model.pre <= env.state:
            return Status.FAILURE
        if env.task['kind'] == 'drone' and action['type'] in ('Load', 'Unload', 'NavigateDock'):
            if not world.drone_landed(env.task['carrier']):
                return Status.FAILURE
        if world.request(action):
            env.permissions[robot] = self.name
            return Status.RUNNING
        return Status.FAILURE


class RestaurantBackend:
    def __init__(self, world, task):
        self.world, self.task = world, task
        models, terminal = action_models(task)
        self.models = {a['name']: (a, m) for a, m in models}
        self.goal = set(task['goal']) | terminal
        self.milestones = set()
        self.permissions = {}
        self.print_ticks = False
        self.agents = [SimpleNamespace(id=i, robot_id=r['id'], env=self, ticks=0, bt=None)
                       for i, r in enumerate(task['robots'])]
        self.action_lists = [[m for a, m in self.models.values() if a['robot'] == agent.robot_id]
                             for agent in self.agents]
        self.planner = None
        self.trace = []
        self.event_index = 0

    @property
    def state(self):
        return self.world.observe() | self.milestones

    def check_conflict(self, state):
        locations = {}
        for fact in state:
            match = re.fullmatch(r'(At|On)\(([^,]+),([^,]+)\)', fact)
            if match:
                kind, obj, location = match.groups()
                if obj in locations and locations[obj] != (kind, location):
                    return True
                locations[obj] = (kind, location)
                if kind == 'At' and f'Clear({location})' in state:
                    return True
                if kind == 'On' and f'TrayEmpty({location})' in state:
                    return True
        return False

    def plan(self):
        if self.world.failure_reason:
            raise RuntimeError(self.world.failure_reason)
        lib = BehaviorLibrary()
        facts = self.goal | self.state
        for _, model in self.models.values():
            facts |= model.pre | model.add | model.del_set
        lib.load_from_dict({
            'Action': [type(kind, (RestaurantAction,), {'__module__': __name__})
                       for kind in sorted({a['type'] for a, _ in self.models.values()})],
            'Condition': [type(kind, (RestaurantCondition,), {'__module__': __name__})
                          for kind in sorted({f.split('(', 1)[0] for f in facts})],
        })
        planner = MRBTP(self, self.goal, self.state, self.action_lists,
                        num_agent=len(self.agents), max_time_limit=20)
        planner.planning()
        symbolic = planner.build_scheduler().run_symbolic(self.state)
        if not symbolic.success:
            raise RuntimeError('MRBTP has no grounded plan: ' + symbolic.reason)
        planner.get_btml_and_bt_ls(behavior_lib=[lib.clone() for _ in self.agents])
        for agent, bt in zip(self.agents, planner.bt_ls):
            for node in bt.root.iterate():
                if isinstance(node, (py_trees.composites.Sequence, py_trees.composites.Selector)):
                    node.memory = True
            bt.bind_agent(agent)
            agent.bt = bt
        self.planner = planner
        return planner

    def step(self):
        if self.planner is None:
            raise RuntimeError('Must bind one MRBTP tree per robot')
        if self.world.failure_reason:
            return
        self.permissions.clear()
        for agent in self.agents:
            agent.bt.tick()
            agent.ticks += 1
        for robot, job in self.world.jobs.items():
            if job['status'] == 'running' and self.permissions.get(robot) != job['key']:
                self.world.fail('Active action no longer requested by its own tree: ' + robot)
        self.world.step()
        for event in self.world.events[self.event_index:]:
            if event['event'] == 'success':
                action, model = self.models[event['action']]
                physical_effects = model.add - {completed(action)}
                observed = self.world.observe()
                if not physical_effects <= observed or model.del_set & observed:
                    self.world.fail('Action physical postconditions not satisfied: ' + action['name'])
                    break
                self.milestones.add(completed(action))
        self.event_index = len(self.world.events)
        self.trace.append({'time': self.world.sim_time,
                           'bt_status': {a.robot_id: a.bt.root.status.name for a in self.agents},
                           'permissions': self.permissions.copy(), 'state': sorted(self.state),
                           'actions': [j['key'] for j in self.world.jobs.values() if j['status'] == 'running']})

    def success(self):
        return self.world.success(self.task['goal']) and self.goal <= self.state
