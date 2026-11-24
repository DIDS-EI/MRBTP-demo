"""Read-only dual-contract admission observations; never grants BT permissions."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import math

from .handoff_contract import ACTION, PhysicalSnapshot, authorize_handoff_start
from .intent_client import IntentError


def input_digest(context):
    bound = {key: context[key] for key in ('request_id', 'robot', 'candidate', 'task_updates', 'peers')}
    return hashlib.sha256(json.dumps(bound, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class ReportPacket:
    context: dict
    extraction: dict
    submitted_at: float
    received_at: float
    clock: str = 'simulation'

    def __post_init__(self):
        if (not all(type(t) in (int, float) and math.isfinite(t) for t in (self.submitted_at, self.received_at))
                or self.received_at < self.submitted_at):
            raise ValueError('Invalid report packet lifecycle')
        object.__setattr__(self, 'context', deepcopy(self.context))
        object.__setattr__(self, 'extraction', deepcopy(self.extraction))


def executor_snapshot(runtime):
    world = runtime.world
    facts = frozenset(world.observe()) | frozenset(f'Completed({key})' for key in runtime.completed)
    job = world.jobs.get('fetch1')
    idle = job is None or job['status'] != 'running'
    free = 'unload_bay' not in world.resources and not any(
        j['status'] == 'running' and 'unload_bay' in j.get('resources', ()) for j in world.jobs.values())
    return PhysicalSnapshot(world.sim_time, facts, idle, free)


class HandoffShadow:
    def __init__(self):
        self.records = []

    def sample(self, runtime, context, packet, *, event='periodic', clock='simulation'):
        now = runtime.world.sim_time
        snapshot = executor_snapshot(runtime)
        record = {'event': event, 'time': now, 'clock': clock, 'controls_execution': False,
                  'context': deepcopy(context),
                  'packet_input': None if packet is None else {
                      'context': deepcopy(packet.context), 'extraction': deepcopy(packet.extraction),
                      'submitted_at': packet.submitted_at, 'received_at': packet.received_at, 'clock': packet.clock},
                  'snapshot': {'observed_at': snapshot.observed_at, 'facts': sorted(snapshot.facts),
                               'robot_idle': snapshot.robot_idle, 'resource_free': snapshot.resource_free}}
        reason = None
        if context.get('robot') != 'fetch1' or context.get('candidate', {}).get('name') != ACTION:
            reason = 'wrong_target_action'
        elif packet is None:
            reason = 'report_request_pending_or_unavailable'
        elif packet.clock != clock:
            reason = 'clock_domain_mismatch'
        elif packet.received_at > now:
            reason = 'report_request_pending'
        elif input_digest(context) != input_digest(packet.context):
            reason = 'report_input_or_revision_changed'
        if reason:
            record.update(status='unavailable', reason=reason, decision='hold', would_start=False)
        else:
            try:
                result = authorize_handoff_start(context, packet.extraction, snapshot, now=now)
                record.update(status='evaluated', decision=result['decision'], would_start=result['start_allowed'],
                              result=result, packet={'submitted_at': packet.submitted_at,
                                                     'received_at': packet.received_at,
                                                     'input_sha256': input_digest(packet.context)},
                              context=deepcopy(context), extraction=deepcopy(packet.extraction))
            except (IntentError, ValueError, KeyError, TypeError) as exc:
                record.update(status='invalid', reason=type(exc).__name__, decision='hold', would_start=False)
        self.records.append(record)
        return deepcopy(record)
