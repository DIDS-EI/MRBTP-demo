"""Controlled pre-start movement perturbation using unchanged physical Retreat skill."""
from copy import deepcopy
import py_trees
from py_trees.common import Status

from core.envs.mujoco.planning_action import PlanningAction
from .bt_runtime import Skill, RestaurantAction, ContinuePhysicalSkill
from .handoff_contract import ACTION

MOVEMENT_NAME = 'RetreatPending(fetch1)'
MOVEMENT_KEY = 'pending_retreat1'


class PendingRetreat(RestaurantAction):
    def __init__(self, agent, task):
        super().__init__('fetch1')
        self.name = MOVEMENT_NAME
        self.ins_name = MOVEMENT_NAME
        self.bind_agent(agent)
        self.task = task

    def update(self):
        if self.task.future is None or self.task.future.done() or self.task.outcome is not None:
            return Status.FAILURE
        if 'unload' in self.env.started:
            return Status.FAILURE
        return super().update()


class Hold(py_trees.behaviour.Behaviour):
    def update(self):
        return Status.RUNNING


def install_pending_retreat(runtime, task):
    unload = runtime.models[ACTION]
    original = next(s for s in runtime.models.values() if s.key == 'retreat1')
    request = deepcopy(original.request)
    request['name'] = MOVEMENT_NAME
    model = PlanningAction(MOVEMENT_NAME, set(unload.model.pre),
                           {'AtBase(fetch1,retreat)', f'Completed({MOVEMENT_KEY})'}, {'Docked(fetch1,work)'})
    runtime.models[MOVEMENT_NAME] = Skill(MOVEMENT_KEY, request, model)
    agent = next(a for a in runtime.agents if a.robot_id == 'fetch1')
    previous = agent.bt
    root = py_trees.composites.Selector(name='PendingPhysicalPerturbation', memory=False,
                                       children=[ContinuePhysicalSkill(agent), PendingRetreat(agent, task), Hold('Hold')])
    agent.bt = py_trees.trees.BehaviourTree(root)
    return agent, previous


def negative_check(case, sample, request, outcome, intervention):
    """Each negative verdict must have its own observed cause, not just absence of unload."""
    check = sample['check']
    physical = check['snapshot']
    if outcome is None or outcome['status'] != 'valid' or check['start_allowed']:
        return False
    if case == 'withdrawal':
        return (intervention is not None and intervention['changed_while_pending']
                and intervention['wall_time'] < outcome['completed_at']
                and check['checked_at'] >= outcome['completed_at']
                and check.get('reason') == 'input_revision_changed'
                and sample['base_allowed_probe'] and sample['required_physical_facts_present']
                and sample.get('counterfactual', {}).get('result', {}).get('start_allowed', False))
    result = check.get('result')
    if check['status'] != 'evaluated' or result is None:
        return False
    if case == 'expiry':
        age = check['checked_at'] - request['context']['task_updates'][0]['time']
        response_age = outcome['observed_at'] - request['context']['task_updates'][0]['time']
        return (age > 120 and response_age > 120 and result['physical_guard']['value'] == 'true'
                and sample.get('counterfactual', {}).get('result', {}).get('start_allowed', False)
                and sample['base_allowed_probe'] and all(
                    result[d]['value'] == 'unknown'
                    and set(result[d]['rejected_reports'].values()) == {'stale_or_future_report'}
                    for d in ('permission', 'readiness')))
    if case == 'physical_departure':
        return (intervention is not None and intervention['departed_while_pending']
                and sample['departure_completed'] and physical['robot_idle'] and physical['resource_free']
                and result['report_decision'] == 'proceed'
                and 'Docked(fetch1,work)' in result['physical_guard']['missing_facts']
                and sample['work_distance_m'] > 0.2 and sample['retreat_distance_m'] < 0.05)
    raise ValueError('Unknown negative case')
