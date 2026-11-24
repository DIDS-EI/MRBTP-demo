"""Real asynchronous text extraction; elapsed monotonic wall clock governs report validity."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import time

from .handoff_contract import ACTION, PhysicalSnapshot, TrustPolicy, authorize_handoff_start
from .handoff_shadow import executor_snapshot, input_digest
from .report_policy import semantic_input


def report_context(request_id, now, *, withdrawn=False):
    text = ('接收方说：parcel 在 goal 当前禁止交接，接收准备当前已经完成。' if withdrawn else
            '接收方说：parcel 在 goal 当前允许交接，接收准备当前已经完成。')
    return {'request_id': request_id, 'robot': 'fetch1', 'time': now, 'candidate': {'name': ACTION},
            'peers': ['go2', 'fetch0'], 'task_updates': [
                {'id': request_id + '-m1', 'time': now, 'speaker': 'go2', 'message': text,
                 'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}]}


class LiveExtraction:
    def __init__(self, client, *, clock=time.monotonic):
        self.client = client
        self.clock = clock
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='handoff-live')
        self.request = None
        self.future = None
        self.outcome = None
        self.history = []

    def submit(self, context, sim_time):
        if self.future is not None or self.outcome is not None:
            raise RuntimeError('One live extraction instance permits one attempt only')
        submitted = self.clock()
        self.request = {'context': deepcopy(context), 'submitted_at': submitted, 'submitted_sim_time': sim_time}
        self.history.append({'event': 'request_started', **deepcopy(self.request)})
        visible = semantic_input(context)
        def work():
            try:
                extraction, metrics = self.client.extract(deepcopy(context), visible)
                return {'status': 'valid', 'extraction': extraction, 'metrics': metrics,
                        'completed_at': self.clock()}
            except Exception as exc:
                from .intent_client import IntentError
                reason = str(exc) if isinstance(exc, IntentError) else type(exc).__name__
                return {'status': 'error', 'reason': reason, 'completed_at': self.clock()}
        self.future = self.pool.submit(work)

    def poll(self, sim_time):
        if self.outcome is not None or self.future is None or not self.future.done():
            return self.outcome
        self.outcome = {**self.future.result(), 'observed_at': self.clock(), 'observed_sim_time': sim_time,
                        'submitted_at': self.request['submitted_at'],
                        'submitted_sim_time': self.request['submitted_sim_time']}
        self.history.append({'event': 'response_observed', **deepcopy(self.outcome)})
        return self.outcome

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)


def live_start_check(runtime, context, task, *, now, policy=TrustPolicy()):
    physical = executor_snapshot(runtime)
    snapshot = PhysicalSnapshot(now, physical.facts, physical.robot_idle, physical.resource_free)
    record = {'checked_at': now, 'clock': 'elapsed_monotonic_wall_seconds',
              'sim_time': runtime.world.sim_time, 'context': deepcopy(context),
              'snapshot': {'observed_at': now, 'facts': sorted(snapshot.facts),
                           'robot_idle': snapshot.robot_idle, 'resource_free': snapshot.resource_free},
              'policy': {'trusted_speakers': list(policy.trusted_speakers), 'max_age': policy.max_age,
                         'query_peer': policy.query_peer}}
    outcome = task.outcome
    if outcome is None:
        return {**record, 'status': 'unavailable', 'reason': 'pending_or_not_requested', 'start_allowed': False}
    if outcome['status'] != 'valid':
        return {**record, 'status': 'unavailable', 'reason': 'extraction_error', 'start_allowed': False}
    if input_digest(context) != input_digest(task.request['context']):
        return {**record, 'status': 'unavailable', 'reason': 'input_revision_changed', 'start_allowed': False}
    if not task.request['submitted_at'] <= outcome['completed_at'] <= now:
        return {**record, 'status': 'unavailable', 'reason': 'invalid_response_clock', 'start_allowed': False}
    result = authorize_handoff_start(context, outcome['extraction'], snapshot, now=now, policy=policy)
    return {**record, 'status': 'evaluated', 'result': result, 'start_allowed': result['start_allowed']}


class LimitedUnloadCoordinator:
    def __init__(self, base, task, context, clock):
        self.base, self.task, self.context, self.clock = base, task, context, clock
        self.records = []
        self.last_check = None

    def poll(self, runtime):
        self.base.poll(runtime)
        self.task.poll(runtime.world.sim_time)

    def permit(self, robot, skill, runtime):
        base_ok = self.base.permit(robot, skill, runtime)
        if skill.key != 'unload':
            return base_ok
        self.last_check = live_start_check(runtime, self.context, self.task, now=self.clock())
        allowed = base_ok and self.last_check['start_allowed']
        record = {'event': 'limited_unload_gate', 'sim_time': runtime.world.sim_time,
                  'base_allowed': base_ok, 'allowed': allowed, 'check': self.last_check}
        if not self.records or record['allowed'] != self.records[-1]['allowed'] or (
                record['check']['status'], record['check'].get('reason')) != (
                    self.records[-1]['check']['status'], self.records[-1]['check'].get('reason')):
            self.records.append(deepcopy(record))
        return allowed

    def close(self):
        self.base.close()
        self.task.close()
