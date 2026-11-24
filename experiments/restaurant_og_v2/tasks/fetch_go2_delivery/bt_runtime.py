"""MRBTP-generated trees over unchanged restaurant physics skills."""
from dataclasses import dataclass
from types import SimpleNamespace

import py_trees
from py_trees.common import Status

from core.behavior_tree.base_nodes.Action import Action
from core.behavior_tree.base_nodes.Condition import Condition
from core.behavior_tree.behavior_library import BehaviorLibrary
from core.btp import MRBTP
from core.envs.mujoco.planning_action import PlanningAction
from .task_updates import HandoffScenario


@dataclass
class Skill:
    key: str
    request: dict
    model: PlanningAction


def skills():
    def make(key, robot, kind, resources, pre, add, delete=(), **parameters):
        request = dict(robot=robot, type=kind, resources=resources, **parameters)
        args = [robot] + [parameters[k] for k in ('dock', 'object', 'target') if k in parameters]
        request['name'] = f'{kind}({",".join(args)})'
        model = PlanningAction(request['name'], set(pre), set(add) | {f'Completed({key})'}, set(delete))
        return Skill(key, request, model)

    result = []
    for robot, key, bay in (('fetch0', 'nav0', 'load_bay'), ('fetch1', 'nav1', 'unload_bay')):
        result.append(make(key, robot, 'NavigateDock', [bay],
                           [f'AtBase({robot},start)', f'HandEmpty({robot})'],
                           [f'Docked({robot},work)'],
                           [f'AtBase({robot},{p})' for p in ('start', 'initial', 'retreat')]))
    result.append(make('load', 'fetch0', 'Load', ['load_bay'],
                       ['Completed(nav0)', 'Completed(nav1)', 'Docked(fetch0,work)',
                        'At(parcel,source)', 'TrayEmpty(go2)', 'Docked(go2,pickup)', 'HandEmpty(fetch0)'],
                       ['On(parcel,go2)', 'Clear(source)'], ['At(parcel,source)', 'TrayEmpty(go2)'],
                       object='parcel'))
    result.append(make('retreat0', 'fetch0', 'Retreat', ['fetch0_retreat'],
                       ['Completed(load)', 'Docked(fetch0,work)', 'HandEmpty(fetch0)'],
                       [f'AtBase(fetch0,{p})' for p in ('start', 'initial', 'retreat')],
                       ['Docked(fetch0,work)']))
    result.append(make('walk', 'go2', 'WalkLoaded', ['ground_lane'],
                       ['Completed(load)', 'On(parcel,go2)', 'Docked(go2,pickup)'],
                       ['Docked(go2,delivery)', 'AtBase(go2,retreat)'],
                       ['Docked(go2,pickup)', 'AtBase(go2,start)', 'AtBase(go2,initial)'],
                       dock='delivery', object='parcel'))
    result.append(make('unload', 'fetch1', 'Unload', ['unload_bay'],
                       ['Completed(nav1)', 'Completed(walk)', 'Completed(retreat0)',
                        'On(parcel,go2)', 'Docked(go2,delivery)', 'Docked(fetch1,work)',
                        'Clear(goal)', 'HandEmpty(fetch1)'],
                       ['At(parcel,goal)', 'TrayEmpty(go2)'], ['On(parcel,go2)', 'Clear(goal)'],
                       object='parcel', target='goal'))
    result.append(make('retreat1', 'fetch1', 'Retreat', ['fetch1_retreat'],
                       ['Completed(unload)', 'Docked(fetch1,work)', 'HandEmpty(fetch1)'],
                       [f'AtBase(fetch1,{p})' for p in ('start', 'initial', 'retreat')],
                       ['Docked(fetch1,work)']))
    return result


class PhysicalFact(Condition):
    def update(self):
        return Status.SUCCESS if self.name in self.env.state else Status.FAILURE


class RestaurantAction(Action):
    def update(self):
        env = self.env
        skill = env.models[self.name]
        robot = self.agent.robot_id
        if skill.request['robot'] != robot:
            env.world.fail('BT attempted to control another robot')
            return Status.FAILURE
        if env.world.failure_reason:
            return Status.FAILURE
        if skill.key in env.completed:
            return Status.SUCCESS
        if not skill.model.pre <= env.state:
            return Status.FAILURE
        if env.coordinator is not None and not env.coordinator.permit(robot, skill, env):
            return Status.RUNNING
        if env.world.failure_reason:
            return Status.FAILURE
        if not skill.model.pre <= env.state:
            return Status.FAILURE
        if not env.scenario.before_start(env, robot, skill):
            return Status.FAILURE
        if env.world.request(skill.request):
            env.permissions[robot] = self.name
            env.started.add(skill.key)
        return Status.RUNNING


class ContinuePhysicalSkill(py_trees.behaviour.Behaviour):
    def __init__(self, agent):
        super().__init__(f'ContinuePhysicalSkill({agent.robot_id})')
        self.agent = agent

    def update(self):
        env = self.agent.env
        job = env.world.jobs.get(self.agent.robot_id)
        if not job or job['status'] != 'running':
            return Status.FAILURE
        skill = env.models.get(job['key'])
        if skill is None or skill.key not in env.started or skill.request['robot'] != self.agent.robot_id:
            env.world.fail('Unrecognized running job cannot be authorized')
            return Status.FAILURE
        env.permissions[self.agent.robot_id] = job['key']
        return Status.RUNNING


class FetchGo2Runtime:
    def __init__(self, world, coordinator=None, scenario=None):
        self.world = world
        self.coordinator = coordinator
        self.scenario = scenario if scenario is not None else HandoffScenario()
        self.goal = set(world.task['goal'])
        self.completed = set()
        self.started = set()
        self.models = {s.model.name: s for s in skills()}
        self.permissions = {}
        self.agents = [SimpleNamespace(id=i, robot_id=r, env=self, bt=None, ticks=0)
                       for i, r in enumerate(('fetch0', 'go2', 'fetch1'))]
        self.print_ticks = False
        self.planner = None
        self.trace = []
        self._last_trace = None
        self._facts = set(world.observe())

    @property
    def state(self):
        return self._facts | {f'Completed({key})' for key in self.completed}

    def check_conflict(self, state):
        locations = [p for p in ('At(parcel,source)', 'At(parcel,goal)', 'On(parcel,go2)') if p in state]
        if len(locations) > 1:
            return True
        if 'On(parcel,go2)' in state and 'TrayEmpty(go2)' in state:
            return True
        if any(f'At(parcel,{p})' in state and f'Clear({p})' in state for p in ('source', 'goal')):
            return True
        for r in ('fetch0', 'fetch1'):
            if f'Docked({r},work)' in state and any(f'AtBase({r},{p})' in state for p in ('start', 'initial', 'retreat')):
                return True
        return 'Docked(go2,pickup)' in state and 'Docked(go2,delivery)' in state

    def plan(self):
        if self.world.failure_reason:
            raise RuntimeError(self.world.failure_reason)
        library = BehaviorLibrary()
        predicates = {p.split('(')[0] for s in self.models.values()
                      for p in s.model.pre | s.model.add | s.model.del_set} | {'Completed'}
        library.load_from_dict({
            'Action': [type(kind, (RestaurantAction,), {}) for kind in
                       sorted({s.request['type'] for s in self.models.values()})],
            'Condition': [type(kind, (PhysicalFact,), {}) for kind in sorted(predicates)],
        })
        action_lists = [[s.model for s in self.models.values() if s.request['robot'] == a.robot_id]
                        for a in self.agents]
        goal = self.goal | {f'Completed({s.key})' for s in self.models.values()}
        self.planner = MRBTP(self, goal, self.state, action_lists, num_agent=3, max_time_limit=20)
        self.planner.planning()
        self.planner.get_btml_and_bt_ls(behavior_lib=[library.clone() for _ in self.agents])
        for agent, tree in zip(self.agents, self.planner.bt_ls):
            tree.bind_agent(agent)
            agent.generated_tree = tree
            root = py_trees.composites.Selector(name=f'PhysicalLifecycle({agent.robot_id})', memory=False,
                                              children=[ContinuePhysicalSkill(agent), tree.root])
            agent.bt = py_trees.trees.BehaviourTree(root)
        return self.planner

    def refresh(self):
        self._facts = set(self.world.observe())
        for robot, job in self.world.jobs.items():
            skill = self.models.get(job['key'])
            if skill is None or skill.request['robot'] != robot:
                self.world.fail('Unknown or wrong-owner job receipt')
                continue
            if job['status'] != 'success' or skill.key in self.completed:
                continue
            if skill.key not in self.started:
                self.world.fail('Completed job has no authorized BT start')
                continue
            physical_add = {p for p in skill.model.add if not p.startswith('Completed(')}
            if not physical_add <= self._facts or skill.model.del_set & self._facts:
                self.world.fail(f'Physical postcondition mismatch: {skill.key}')
                continue
            self.completed.add(skill.key)

    def step(self):
        if self.planner is None:
            raise RuntimeError('Call plan before execution')
        if self.world.failure_reason:
            return
        self.refresh()
        self.scenario.update(self)
        self.permissions.clear()
        if self.coordinator is not None:
            self.coordinator.poll(self)
        for agent in self.agents:
            agent.bt.tick()
            agent.ticks += 1
        for robot, job in self.world.jobs.items():
            if job['status'] == 'running' and self.permissions.get(robot) != job['key']:
                self.world.fail('Running skill lost its own BT authorization')
        view = {'permissions': dict(self.permissions), 'completed': sorted(self.completed),
                'trees': {a.robot_id: self.nodes(a.bt.root) for a in self.agents}}
        if view != self._last_trace:
            self.trace.append({'time': self.world.sim_time, **view})
            self._last_trace = view
        self.world.step()

    @staticmethod
    def nodes(root):
        output = []
        def visit(node, path):
            output.append({'path': path, 'name': node.name, 'status': node.status.name})
            for i, child in enumerate(node.children):
                visit(child, f'{path}/{i}')
        visit(root, '0')
        return output

    def success(self):
        return (not self.world.failure_reason and self.goal <= set(self.world.observe())
                and len(self.completed) == len(self.models)
                and not any(j['status'] == 'running' for j in self.world.jobs.values()))
