"""Optional client-compatible coordinator; the historical controller stays frozen."""
from .coordination import IntentCoordinator
from .report_policy import decide_reports


class ReportCoordinator(IntentCoordinator):
    def __init__(self, client, **kwargs):
        if kwargs.get('on_error', 'stop') != 'stop':
            raise ValueError('Report policy requires fail-closed model errors')
        kwargs.setdefault('scope', 'task-updates')
        super().__init__(client, **kwargs)

    def permit(self, robot, skill, runtime):
        admitted = super().permit(robot, skill, runtime)
        if not admitted or runtime.scenario.revision(robot, skill) == 0:
            return admitted
        response = next((r for r in reversed(self.records)
                         if r['event'] == 'response' and r['decision']['robot'] == robot
                         and r['decision']['action'] == skill.model.name), None)
        if response is None or 'report_interpretation' not in response['metrics']:
            runtime.world.fail('Missing extraction evidence for symbolic report permission')
            return False
        context = self.context(robot, skill, runtime, response['decision']['request_id'])
        try:
            decision, trace = decide_reports(context, response['metrics']['report_interpretation'], self.client.policy)
        except Exception:
            runtime.world.fail('Report policy recheck failed')
            return False
        if decision.decision != 'proceed':
            self.accepted.pop((robot, skill.key), None)
            self.records.append({'event': 'report_permission_invalidated', 'time': runtime.world.sim_time,
                                 'robot': robot, 'action': skill.model.name, 'reason': trace['reason']})
            return False
        marker = (robot, skill.key, runtime.scenario.revision(robot, skill), runtime.world.sim_time)
        if getattr(self, '_last_permission', None) != marker:
            self.records.append({'event': 'report_permission_confirmed', 'time': runtime.world.sim_time,
                                 'robot': robot, 'action': skill.model.name,
                                 'request_id': response['decision']['request_id'],
                                 'context': context, 'decision': decision.to_dict(), 'reliance': trace})
            self._last_permission = marker
        return True
