"""Independent v2 admission contract; reported beliefs never become physical facts."""
from copy import deepcopy
from dataclasses import asdict, dataclass
import math

from .intent_client import IntentError
from .report_policy import ACTION, TrustPolicy, reports, semantic_input

DIMENSIONS = ('permission', 'readiness')
REQUIRED_FACTS = frozenset({'Completed(nav1)', 'Completed(walk)', 'Completed(retreat0)',
                            'On(parcel,go2)', 'Docked(go2,delivery)', 'Docked(fetch1,work)',
                            'Clear(goal)', 'HandEmpty(fetch1)'})
CONTENTS = ('confirm', 'deny', 'unconfirmed', 'absent')
TENSES = ('current', 'past', 'future', 'unspecified')
BOUNDARY = ('Conditional on authentic reports and correct interpretation. Reported permission and '
            'reported readiness are separate beliefs, neither is a receiver sensor observation. '
            'This is a start-only contract, not continuous monitoring or safe interruption.')


def absent_opinion():
    return {'content': 'absent', 'tense': 'unspecified', 'quote': '', 'supersedes': []}


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_handoff_extraction(value, context):
    source = reports(context)
    if (not isinstance(value, dict) or set(value) != {'request_id', 'claims'}
            or value['request_id'] != context['request_id'] or not isinstance(value['claims'], list)
            or len(value['claims']) != len(source)):
        raise IntentError('invalid_handoff_envelope')
    seen = set()
    fields = {'message_id', 'scope', 'references', *DIMENSIONS}
    for claim in value['claims']:
        if not isinstance(claim, dict) or set(claim) != fields:
            raise IntentError('invalid_handoff_claim')
        mid = claim['message_id']
        if not isinstance(mid, str) or mid not in source or mid in seen:
            raise IntentError('invalid_handoff_source')
        seen.add(mid)
        if claim['scope'] not in ('target', 'other', 'unresolved'):
            raise IntentError('invalid_handoff_scope')
        refs = claim['references']
        if (not isinstance(refs, list) or not all(isinstance(r, str) for r in refs)
                or len(set(refs)) != len(refs) or any(r not in source or r == mid for r in refs)
                or any(source[r]['time'] > source[mid]['time'] for r in refs)):
            raise IntentError('invalid_handoff_reference')
        for dimension in DIMENSIONS:
            opinion = claim[dimension]
            if (not isinstance(opinion, dict) or set(opinion) != {'content', 'tense', 'quote', 'supersedes'}
                    or opinion['content'] not in CONTENTS or opinion['tense'] not in TENSES):
                raise IntentError('invalid_handoff_opinion')
            quote, supersedes = opinion['quote'], opinion['supersedes']
            if not isinstance(quote, str):
                raise IntentError('invalid_handoff_quote')
            if opinion['content'] == 'absent':
                if opinion != absent_opinion():
                    raise IntentError('invalid_absent_opinion')
            elif not quote.strip() or quote not in source[mid]['message']:
                raise IntentError('handoff_quote_not_in_source')
            if (not isinstance(supersedes, list) or not all(isinstance(r, str) for r in supersedes)
                    or len(set(supersedes)) != len(supersedes)
                    or any(r not in source or r == mid for r in supersedes)):
                raise IntentError('invalid_handoff_correction_reference')
            if supersedes and (claim['scope'] != 'target' or opinion['content'] not in ('confirm', 'deny')
                               or opinion['tense'] != 'current'
                               or any(source[r]['time'] >= source[mid]['time'] for r in supersedes)):
                raise IntentError('invalid_handoff_correction')
    by_id = {c['message_id']: c for c in value['claims']}
    def visit(mid, dimension, active):
        if mid in active:
            raise IntentError('cyclic_handoff_reference')
        for ref in set(by_id[mid]['references']) | set(by_id[mid][dimension]['supersedes']):
            visit(ref, dimension, active | {mid})
    for mid in by_id:
        for dimension in DIMENSIONS:
            visit(mid, dimension, set())
    return deepcopy(value)


def _dimension_belief(context, claims, source, dimension, policy):
    now = context['time']
    def metadata_error(mid):
        r = source[mid]
        if (r.get('source') != 'controlled_peer_report' or r.get('speaker') not in policy.trusted_speakers
                or r.get('robot') != context['robot'] or r.get('action') != ACTION):
            return 'untrusted_or_wrong_action'
        return None if 0 <= now - r['time'] <= policy.max_age else 'stale_or_future_report'
    def dependencies(mid):
        found = {mid}
        for ref in set(claims[mid]['references']) | set(claims[mid][dimension]['supersedes']):
            found.update(dependencies(ref))
        return found
    eligible, rejected, blocked = {}, {}, set()
    for mid, claim in claims.items():
        opinion = claim[dimension]
        reason = metadata_error(mid)
        if reason:
            rejected[mid] = reason
        elif claim['scope'] == 'other':
            rejected[mid] = 'non_target'
        elif opinion['content'] == 'absent':
            rejected[mid] = 'dimension_not_asserted'
        elif opinion['tense'] in ('past', 'future'):
            rejected[mid] = 'non_current_statement'
        elif (claim['scope'] == 'unresolved'
              or any(metadata_error(ref) for ref in dependencies(mid))):
            blocked.add(mid)
            rejected[mid] = 'unresolved_scope_or_invalid_dependency'
        else:
            eligible[mid] = opinion
    superseded = {old for opinion in eligible.values() for old in opinion['supersedes']}
    latest = {}
    for mid in set(eligible) | blocked:
        speaker = source[mid]['speaker']
        latest[speaker] = max(latest.get(speaker, -math.inf), source[mid]['time'])
    active = {mid: opinion for mid, opinion in eligible.items() if mid not in superseded
              and source[mid]['time'] == latest[source[mid]['speaker']]}
    active_blocked = {mid for mid in blocked if mid not in superseded
                      and source[mid]['time'] == latest[source[mid]['speaker']]}
    values, evidence = set(), set(active_blocked)
    unresolved = bool(active_blocked)
    for mid, opinion in active.items():
        evidence.update(dependencies(mid))
        if opinion['tense'] == 'current' and opinion['content'] in ('confirm', 'deny'):
            values.add('true' if opinion['content'] == 'confirm' else 'false')
        else:
            unresolved = True
    value = next(iter(values)) if len(values) == 1 and not unresolved else 'unknown'
    return {'value': value, 'evidence_ids': sorted(evidence),
            'reason': 'consistent_current_reports' if value != 'unknown' else
                      'conflict' if len(values) > 1 else 'insufficient_current_reports',
            'active_report_ids': sorted(active), 'superseded_report_ids': sorted(superseded),
            'rejected_reports': rejected}


def decide_handoff(context, extraction, policy=TrustPolicy()):
    if context['robot'] != 'fetch1' or context['candidate']['name'] != ACTION:
        raise IntentError('handoff_wrong_candidate')
    if policy.query_peer not in context['peers'] or not _finite(context['time']):
        raise IntentError('handoff_invalid_context')
    extraction = validate_handoff_extraction(extraction, context)
    source = reports(context)
    claims = {c['message_id']: c for c in extraction['claims']}
    beliefs = {d: _dimension_belief(context, claims, source, d, policy) for d in DIMENSIONS}
    values = {b['value'] for b in beliefs.values()}
    decision = 'wait' if 'false' in values else 'proceed' if values == {'true'} else 'ask'
    return {'request_id': context['request_id'], **beliefs, 'report_decision': decision,
            'ask_peer': policy.query_peer if decision == 'ask' else None,
            'policy': asdict(policy), 'boundary': BOUNDARY}


@dataclass(frozen=True)
class PhysicalSnapshot:
    observed_at: float
    facts: frozenset
    robot_idle: bool
    resource_free: bool

    def __post_init__(self):
        if (not _finite(self.observed_at) or not isinstance(self.facts, frozenset)
                or not all(isinstance(f, str) for f in self.facts)
                or type(self.robot_idle) is not bool or type(self.resource_free) is not bool):
            raise ValueError('Invalid executor snapshot')


def physical_guard(snapshot, now, max_age=0.5):
    if not _finite(now) or not _finite(max_age) or max_age <= 0:
        raise ValueError('Invalid executor observation time or age limit')
    if snapshot is None:
        return {'value': 'unknown', 'reason': 'missing_executor_observation', 'missing_facts': []}
    if not isinstance(snapshot, PhysicalSnapshot):
        raise ValueError('Physical guard requires an executor snapshot, not report claims')
    if not 0 <= now - snapshot.observed_at <= max_age:
        return {'value': 'unknown', 'reason': 'stale_or_future_executor_observation', 'missing_facts': []}
    missing = sorted(REQUIRED_FACTS - snapshot.facts)
    satisfied = not missing and snapshot.robot_idle and snapshot.resource_free
    return {'value': 'true' if satisfied else 'false', 'reason': 'physical_start_preconditions',
            'missing_facts': missing, 'robot_idle': snapshot.robot_idle, 'resource_free': snapshot.resource_free,
            'observed_at': snapshot.observed_at, 'max_age': max_age}


def authorize_handoff_start(context, extraction, snapshot, *, now, policy=TrustPolicy(), physical_max_age=0.5):
    current = deepcopy(context)
    current['time'] = now
    reliance = decide_handoff(current, extraction, policy)
    guard = physical_guard(snapshot, now, physical_max_age)
    decision = reliance['report_decision'] if guard['value'] == 'true' else 'hold'
    return {**reliance, 'physical_guard': guard, 'decision': decision,
            'start_allowed': decision == 'proceed', 'checked_at': now,
            'lifecycle': 'admission_only; running-skill interruption is not implemented'}
