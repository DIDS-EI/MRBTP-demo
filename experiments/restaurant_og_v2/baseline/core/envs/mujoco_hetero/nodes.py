"""Only these BT leaves may grant an action permission to the physical world."""
from core.behavior_tree.base_nodes.Action import Action
from core.behavior_tree.base_nodes.Condition import Condition
from py_trees.common import Status


class PhysicalAction(Action):
    can_be_expanded=True
    def update(self):
        env=self.env;w=env.world
        if w.failure_reason:return Status.FAILURE
        action,model=env.models[self.name]
        robot=action['robot']
        if robot!=self.agent.robot_id:
            w.fail('Tree tried to control another robot');return Status.FAILURE
        job=w.job
        if job and job['status']=='running':
            if job['robot']!=robot:return Status.RUNNING
            if job['key']!=self.name:
                w.fail('Tree changed active action identity');return Status.FAILURE
            env.permissions[robot]=self.name
            return Status.RUNNING
        if job and job['key']==self.name and job['status']=='success':
            if not model.add<=w.observe() or model.del_set&w.observe():
                w.fail('Action physical postconditions not satisfied');return Status.FAILURE
            return Status.SUCCESS
        if not model.pre<=w.observe():return Status.FAILURE
        env.permissions[robot]=self.name
        return Status.RUNNING if w.start(action) else Status.FAILURE


class PhysicalCondition(Condition):
    def update(self):
        return Status.SUCCESS if self.name in self.env.world.observe() else Status.FAILURE
