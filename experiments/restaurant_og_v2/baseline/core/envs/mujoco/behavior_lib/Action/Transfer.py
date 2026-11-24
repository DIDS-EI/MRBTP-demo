"""Long-running physical pick/place primitive selected by a generated BT.

Its internal continuous controller has grasp/lift/transport/release/home phases.
Only this leaf can request a robot transfer. No global hard-coded route runner.
"""
from core.behavior_tree.base_nodes.Action import Action
from py_trees.common import Status
from core.envs.mujoco.planning_action import PlanningAction


class Transfer(Action):
    can_be_expanded = True
    num_args = 4

    @classmethod
    def get_planning_action_list(cls, robot, spec):
        result = []
        for route in spec["routes"]:
            if route["robot"] != robot:
                continue
            r, o, s, d = (route[k] for k in ("robot", "object", "src", "dst"))
            result.append(PlanningAction(
                f"Transfer({r},{o},{s},{d})",
                pre={f"At({o},{s})", f"Free({r})", f"Clear({d})", f"Capable({r},{s},{d})"},
                add={f"At({o},{d})", f"Clear({s})"},
                del_set={f"At({o},{s})", f"Clear({d})"}, cost=1.0))
        return result

    def update(self):
        r, o, s, d = self.args
        if r != self.agent.robot_id:
            self.env.world._fail("Behavior tree attempted to command another robot", r)
            return Status.FAILURE
        w = self.env.world
        job = w.jobs.get(r)
        if job is not None and job["key"] != (o, s, d):
            if job['status'] == 'success':
                # A reactive selector may skip the old leaf once its outcome is
                # observed. Reap that completed job before the next primitive.
                old_o, old_s, old_d = job['key']
                old_model = self.env.action_by_name[f'Transfer({r},{old_o},{old_s},{old_d})']
                observed = w.observe()
                if not old_model.add <= observed or old_model.del_set & observed:
                    w._fail('Completed transfer lost its observed postconditions', r)
                    return Status.FAILURE
                w.clear_job(r)
                job = None
            else:
                w._fail("Behavior tree switched action while another transfer was active", r)
                return Status.FAILURE
        self.env.requested[r] = (o, s, d)
        if job is not None:
            if job["status"] == "success":
                # Postconditions come from the solver state, not action.add.
                model = self.env.action_by_name[self.name]
                observed = w.observe()
                valid = model.add <= observed and not (model.del_set & observed)
                if not valid:
                    w._fail("Physical postconditions do not match the action model", r)
                    return Status.FAILURE
                w.clear_job(r)
                return Status.SUCCESS
            return Status.FAILURE if job["status"] == "failure" else Status.RUNNING
        observed = w.observe()
        model = self.env.action_by_name[self.name]
        if not model.pre <= observed:
            return Status.FAILURE
        if w.start_transfer(r, o, s, d):
            return Status.RUNNING
        # Resource contention is a bounded wait, not a successful action.
        return Status.FAILURE if w.failure_reason else Status.RUNNING
