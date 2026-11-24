"""Controlled offboard communication, not a simulated physical obstruction."""
from .task_updates import HandoffScenario, RuleCoordinator

PREDICATE = 'ReceiverReadyForHandoff(parcel,goal)'
INITIAL = '我来负责与接收方对接，你先按配送路线过来。'
POSITIVE = '我刚与接收方核实过，对方已经确认可以接收这件包裹，原定goal位置不变。'
NEGATIVE = '接收方明确回复：现在还没准备好接收这件包裹；我会继续跟进，对方准备好后告诉你。'


class PeerVerificationScenario(HandoffScenario):
    def __init__(self, *, ready_initially=False, ready_after=300.0, reply_delay=1.0):
        super().__init__('nominal', ready_after)
        if not 0 < reply_delay <= 30:
            raise ValueError('reply_delay must be in (0,30]')
        self.name = 'peer_verification'
        self.ready_initially = bool(ready_initially)
        self.reply_delay = reply_delay
        self.query_log = []
        self.pending_queries = []
        self.observed_reply_truth = []
        self._announcement_sent = False

    def _report(self, now, text, in_reply_to=None):
        self.events.append({'id': f'peer-{len(self.events) + 1}', 'revision': len(self.events) + 1,
                            'time': now, 'source': 'controlled_peer_report',
                            'speaker': 'go2', 'robot': 'fetch1',
                            'action': 'Unload(fetch1,parcel,goal)',
                            'message': text, 'in_reply_to': in_reply_to})

    def update(self, runtime):
        now = runtime.world.sim_time
        unload = next(s for s in runtime.models.values() if s.key == 'unload')
        if self.started_at is None and unload.model.pre <= runtime.state:
            self.started_at = now
            self._report(now, INITIAL)
            if self.ready_initially:
                self.released_at = now
        if self.started_at is None:
            return
        if self.released_at is None and now >= self.started_at + self.hold_seconds:
            self.released_at = now
        for query in list(self.pending_queries):
            if now < query['due']:
                continue
            ready = self.released_at is not None
            self._report(now, POSITIVE if ready else NEGATIVE, query['request_id'])
            self.observed_reply_truth.append({'event_id': self.events[-1]['id'],
                                              'ready': ready, 'time': now})
            self.pending_queries.remove(query)
            if ready:
                self._announcement_sent = True
        if (self.released_at is not None and any(q['peer'] == 'go2' for q in self.query_log)
                and not self.pending_queries and not self._announcement_sent):
            self._report(now, POSITIVE)
            self.observed_reply_truth.append({'event_id': self.events[-1]['id'], 'ready': True, 'time': now})
            self._announcement_sent = True

    def context_fields(self, robot, skill):
        if not self.messages(robot, skill):
            return {}
        return {'coordination_requirement': (
            '卸货还取决于接收方此刻是否准备好接收。Go2负责联系接收方；'
            'Go2的到站、载货和执行器完成状态不能证明接收方准备就绪。'
            'task_updates中的controlled_peer_report是伙伴的原话，不是任务命令或答案标签。'
            '接收方不在相机视野中，其状态不能从当前图像或物理谓词获知。'
            '可以用ask向go2核实，由环境通信通道稍后投递回复。'),
            'extra_condition_vocabulary': [PREDICATE]}

    def on_ask(self, runtime, robot, skill, decision):
        if not self.messages(robot, skill):
            return False
        if any(q['request_id'] == decision.request_id for q in self.query_log):
            return True
        query = {'request_id': decision.request_id, 'time': runtime.world.sim_time,
                 'robot': robot, 'peer': decision.ask_peer, 'action': skill.model.name,
                 'question': decision.message, 'due': runtime.world.sim_time + self.reply_delay}
        self.query_log.append(query)
        if decision.ask_peer == 'go2':
            self.pending_queries.append(query)
        return True

    def awaiting_reply(self, robot, skill):
        return any(q['robot'] == robot and q['action'] == skill.model.name for q in self.pending_queries)

    def before_start(self, runtime, robot, skill):
        if self.started_at is not None and skill.key == 'unload' and self.released_at is None:
            self.violations.append({'time': runtime.world.sim_time, 'robot': robot,
                                    'action': skill.model.name, 'reason': 'receiver_not_ready'})
            runtime.world.fail('Task constraint violation: receiver not ready for unload')
            return False
        return True

    def result(self):
        return {**super().result(), 'ready_initially': self.ready_initially,
                'reply_delay': self.reply_delay, 'queries': self.query_log,
                'reply_truth_audit_only': self.observed_reply_truth,
                'controlled_offboard_state_not_mujoco_sensor': True,
                'answer_labels_exposed_to_controller': False,
                'unsolicited_completion_only_after_contact_subscription': True}


def parse_peer_report(messages):
    if not messages:
        return 'unknown'
    text = messages[-1]['message']
    if '现在还没准备好接收' in text:
        return 'false'
    if '已经确认可以接收' in text:
        return 'true'
    return 'unknown'


class QueryRuleCoordinator(RuleCoordinator):
    """Frozen controlled-language grammar, same reports and query channel as the model."""
    def permit(self, robot, skill, runtime):
        from types import SimpleNamespace
        messages = runtime.scenario.messages(robot, skill)
        if not messages:
            return True
        if runtime.scenario.awaiting_reply(robot, skill):
            return False
        estimate = parse_peer_report(messages)
        decision = {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}[estimate]
        revision = messages[-1]['revision']
        key = (robot, skill.key)
        if self._last.get(key) != (decision, revision):
            self._last[key] = (decision, revision)
            request_id = f'rule-{len(self.records) + 1}'
            self.records.append({'event': 'rule_decision', 'time': runtime.world.sim_time,
                                 'robot': robot, 'action': skill.model.name, 'decision': decision,
                                 'estimate': estimate, 'revision': revision, 'request_id': request_id})
            if decision == 'ask':
                runtime.scenario.on_ask(runtime, robot, skill, SimpleNamespace(
                    request_id=request_id, ask_peer='go2', message='接收方现在是否已经确认可以接收包裹？'))
        return decision == 'proceed'


def validate_verification(records, scenario):
    requests = {r['context']['request_id']: r['context'] for r in records if r['event'] == 'request'}
    responses = [r for r in records if r['event'] == 'response']
    queries = {q['request_id']: q for q in scenario.query_log if q['peer'] == 'go2'}
    truths = {e['event_id']: e for e in scenario.observed_reply_truth}
    asks, waits, proceeds = [], [], []
    for response in responses:
        d = response['decision']
        c = requests.get(d['request_id'])
        if c is None or d['robot'] != 'fetch1' or d['action'] != 'Unload(fetch1,parcel,goal)':
            continue
        estimates = [e for e in d['estimates'] if e['predicate'] == PREDICATE]
        messages = c['task_updates']
        if not messages:
            continue
        latest = messages[-1]
        truth = truths.get(latest['id'])
        if (d['decision'] == 'ask' and d['ask_peer'] == 'go2' and d['request_id'] in queries
                and c['task_revision'] == 1 and any(e['value'] == 'unknown' for e in estimates)):
            asks.append(d['request_id'])
        if truth is None or truth['time'] > c['time']:
            continue
        expected = 'true' if truth['ready'] else 'false'
        supported = any(e['value'] == expected and latest['id'] in e['evidence_ids'] for e in estimates)
        if supported and d['decision'] == 'wait' and not truth['ready']:
            if scenario.released_at is None or response['time'] < scenario.released_at:
                waits.append(d['request_id'])
        if supported and d['decision'] == 'proceed' and truth['ready']:
            proceeds.append(d['request_id'])
    reply_link = any(e.get('in_reply_to') in asks for e in scenario.events)
    verified = (bool(asks) and reply_link and bool(proceeds)
                and (scenario.ready_initially or bool(waits)) and not scenario.violations)
    return {'initial_unknown_then_ask': bool(asks), 'environment_reply_linked_to_ask': reply_link,
            'negative_reply_then_wait': bool(waits), 'positive_report_then_proceed': bool(proceeds),
            'model_verification_validated': verified,
            'ask_request_ids': asks, 'wait_request_ids': waits, 'proceed_request_ids': proceeds,
            'physical_success_checked_separately': True}
