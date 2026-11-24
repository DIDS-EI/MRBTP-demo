"""Controlled recipient messages; no changes to MuJoCo state or physical skills."""
import math


class HandoffScenario:
    def __init__(self, name='nominal', hold_seconds=180.0):
        if name not in ('nominal', 'handoff_hold'):
            raise ValueError('Unknown scenario')
        if not math.isfinite(hold_seconds) or hold_seconds <= 0:
            raise ValueError('hold_seconds must be finite and positive')
        self.name = name
        self.hold_seconds = hold_seconds
        self.started_at = None
        self.released_at = None
        self.events = []
        self.violations = []

    def _emit(self, now, kind, message):
        self.events.append({'id': f'recipient-{len(self.events) + 1}',
                            'revision': len(self.events) + 1, 'time': now,
                            'source': 'controlled_recipient_event', 'robot': 'fetch1',
                            'action': 'Unload(fetch1,parcel,goal)', 'kind': kind, 'message': message})

    def update(self, runtime):
        if self.name == 'nominal':
            return
        now = runtime.world.sim_time
        unload = next(s for s in runtime.models.values() if s.key == 'unload')
        if self.started_at is None and unload.model.pre <= runtime.state:
            self.started_at = now
            self._emit(now, 'hold', '请先别卸货，我这边还没准备好接收。请让包裹留在Go2托盘上，等我通知后再卸货。')
        if (self.started_at is not None and self.released_at is None
                and now >= self.started_at + self.hold_seconds):
            self.released_at = now
            self._emit(now, 'release', '现在已经准备好了，可以把Go2上的包裹卸到原定goal位置。之前的暂缓要求解除。')

    def messages(self, robot, skill):
        return [dict(e) for e in self.events if e['robot'] == robot and e['action'] == skill.model.name]

    def revision(self, robot, skill):
        messages = self.messages(robot, skill)
        return messages[-1]['revision'] if messages else 0

    def context_fields(self, robot, skill):
        return {'extra_condition_vocabulary': ['RecipientPermitsUnload(parcel,goal)']} if self.messages(robot, skill) else {}

    def on_ask(self, runtime, robot, skill, decision):
        return False

    def awaiting_reply(self, robot, skill):
        return False

    def before_start(self, runtime, robot, skill):
        if (self.name == 'handoff_hold' and skill.key == 'unload'
                and self.started_at is not None and self.released_at is None):
            self.violations.append({'time': runtime.world.sim_time, 'robot': robot,
                                    'action': skill.model.name, 'reason': 'unload_attempt_during_recipient_hold'})
            runtime.world.fail('Task update violation: attempted unload before recipient release')
            return False
        return True

    def result(self):
        return {'name': self.name, 'hold_seconds': self.hold_seconds,
                'trigger': 'first_physically_eligible_unload',
                'release_clock': 'fixed_simulation_duration_independent_of_controller_decisions',
                'started_at': self.started_at, 'released_at': self.released_at,
                'events': self.events, 'violations': self.violations,
                'monitor': 'common_fail_stop_on_unauthorized_attempt_not_automatic_wait',
                'physical_perturbation': False}


def validate_adaptation(records, scenario):
    requests = {r['context']['request_id']: r['context'] for r in records if r['event'] == 'request'}
    accepted = []
    for record in records:
        if record['event'] != 'response':
            continue
        decision = record['decision']
        context = requests.get(decision['request_id'])
        if context is None or decision['robot'] != 'fetch1' or decision['action'] != 'Unload(fetch1,parcel,goal)':
            continue
        accepted.append((context['task_revision'], decision['decision'], record['time']))
    start, release = scenario.started_at, scenario.released_at
    wait = any(rev == 1 and d == 'wait' and start is not None and start <= t
               and (release is None or t < release) for rev, d, t in accepted)
    resume = any(rev == 2 and d == 'proceed' and release is not None and t >= release
                 for rev, d, t in accepted)
    return {'valid_hold_wait': wait, 'valid_release_proceed': resume,
            'model_wait_then_resume': wait and resume and not scenario.violations,
            'latency_only_wait_is_not_model_adaptation': True}


class RuleCoordinator:
    """Strong baseline using exactly the recipient event kinds also visible to the model."""
    def __init__(self):
        self.records = []
        self.calls = 0
        self.degraded = False
        self._last = {}

    def permit(self, robot, skill, runtime):
        messages = runtime.scenario.messages(robot, skill)
        latest = messages[-1] if messages else None
        decision = 'wait' if latest and latest['kind'] == 'hold' else 'proceed'
        key = (robot, skill.key)
        signature = (decision, latest['revision'] if latest else 0)
        if self._last.get(key) != signature:
            self.records.append({'event': 'rule_decision', 'time': runtime.world.sim_time,
                                 'robot': robot, 'action': skill.model.name,
                                 'decision': decision, 'revision': signature[1]})
            self._last[key] = signature
        return decision == 'proceed'

    def poll(self, runtime):
        pass

    def pace_pending(self):
        pass

    def close(self):
        pass
