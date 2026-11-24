"""Report interpretation and reliance are separate; validated quotes are not truth proofs."""
from dataclasses import asdict, dataclass
import json
import math

from .intent_client import IntentError, parse_decision
from .peer_verification import PREDICATE

ACTION = 'Unload(fetch1,parcel,goal)'


@dataclass(frozen=True)
class TrustPolicy:
    trusted_speakers: tuple = ('go2', 'fetch0')
    max_age: float = 120.0
    query_peer: str = 'go2'

    def __post_init__(self):
        if not math.isfinite(self.max_age) or self.max_age <= 0:
            raise ValueError('Invalid report age')
        if not set(self.trusted_speakers) <= {'go2', 'fetch0'} or self.query_peer != 'go2':
            raise ValueError('Unsupported receiver-contact policy')


def reports(context):
    items = context.get('task_updates', [])
    if not isinstance(items, list) or len(items) > 12:
        raise IntentError('invalid_report_count')
    output = {}
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get('id'), str)
                or item['id'] in output or not isinstance(item.get('message'), str)
                or not 0 < len(item['message']) <= 1500
                or type(item.get('time')) not in (int, float) or not math.isfinite(item['time'])):
            raise IntentError('invalid_report_metadata')
        output[item['id']] = item
    return output


def semantic_input(context):
    source = reports(context)
    return {'request_id': context['request_id'],
            'target': {'object': 'parcel', 'receiver_location': 'goal'},
            'reports': [{'id': r['id'], 'speaker': r.get('speaker'), 'text': r['message']}
                        for r in source.values()]}


def validate_extraction(value, context):
    source = reports(context)
    if (not isinstance(value, dict) or set(value) != {'request_id', 'claims'}
            or value['request_id'] != context['request_id'] or not isinstance(value['claims'], list)
            or len(value['claims']) != len(source)):
        raise IntentError('invalid_claim_envelope')
    seen = set()
    normalized = []
    fields = {'message_id', 'scope', 'content', 'tense', 'quote', 'references', 'supersedes'}
    for claim in value['claims']:
        if not isinstance(claim, dict) or set(claim) != fields:
            raise IntentError('invalid_claim_fields')
        mid = claim['message_id']
        if not isinstance(mid, str) or mid not in source or mid in seen:
            raise IntentError('invalid_claim_source')
        seen.add(mid)
        if claim['scope'] not in ('target', 'other', 'unresolved'):
            raise IntentError('invalid_claim_scope')
        if claim['content'] not in ('confirm', 'deny', 'intent', 'unconfirmed', 'mention', 'irrelevant'):
            raise IntentError('invalid_claim_content')
        if claim['tense'] not in ('current', 'past', 'future', 'unspecified'):
            raise IntentError('invalid_claim_tense')
        quote = claim['quote']
        if not isinstance(quote, str) or not quote.strip() or quote not in source[mid]['message']:
            raise IntentError('quote_not_in_source')
        for key in ('references', 'supersedes'):
            ids = claim[key]
            if (not isinstance(ids, list) or not all(isinstance(x, str) for x in ids)
                    or len(set(ids)) != len(ids) or any(x not in source or x == mid for x in ids)):
                raise IntentError('invalid_claim_reference')
            if any(source[x]['time'] > source[mid]['time'] for x in ids):
                raise IntentError('future_claim_reference')
        if claim['supersedes']:
            if (not set(claim['supersedes']) <= set(claim['references'])
                    or claim['scope'] != 'target' or claim['content'] not in ('confirm', 'deny')
                    or claim['tense'] != 'current'
                    or any(source[x]['time'] >= source[mid]['time'] for x in claim['supersedes'])):
                raise IntentError('invalid_explicit_correction')
        normalized.append(dict(claim, references=list(claim['references']), supersedes=list(claim['supersedes'])))
    if seen != set(source):
        raise IntentError('incomplete_claim_coverage')
    by_id = {c['message_id']: c for c in normalized}
    def visit(mid, active):
        if mid in active:
            raise IntentError('cyclic_claim_reference')
        for ref in by_id[mid]['references']:
            visit(ref, active | {mid})
    for mid in by_id:
        visit(mid, set())
    return {'request_id': value['request_id'], 'claims': normalized}


def decide_reports(context, extraction, policy=TrustPolicy()):
    if context['robot'] != 'fetch1' or context['candidate']['name'] != ACTION:
        raise IntentError('report_policy_wrong_bt_candidate')
    if PREDICATE not in context['condition_vocabulary'] or policy.query_peer not in context['peers']:
        raise IntentError('report_policy_missing_interface')
    now = context['time']
    if type(now) not in (int, float) or not math.isfinite(now):
        raise IntentError('invalid_observation_time')
    extraction = validate_extraction(extraction, context)
    source = reports(context)
    claims = {c['message_id']: c for c in extraction['claims']}
    def dependencies(mid):
        result = {mid}
        for ref in claims[mid]['references']:
            result.update(dependencies(ref))
        return result
    def metadata_error(mid):
        r = source[mid]
        if (r.get('source') != 'controlled_peer_report' or r.get('speaker') not in policy.trusted_speakers
                or r.get('robot') != context['robot'] or r.get('action') != ACTION):
            return 'untrusted_or_wrong_scope'
        if not 0 <= now - r['time'] <= policy.max_age:
            return 'stale_or_future_report'
        return None
    eligible, rejected, blocked = {}, {}, set()
    for mid, claim in claims.items():
        reason = metadata_error(mid)
        if reason:
            rejected[mid] = reason
            continue
        if claim['scope'] == 'other':
            rejected[mid] = 'non_target'
            continue
        if claim['tense'] in ('past', 'future'):
            rejected[mid] = 'non_current_statement'
            continue
        dependency_error = next((metadata_error(eid) for eid in dependencies(mid) if metadata_error(eid)), None)
        if dependency_error or claim['scope'] == 'unresolved':
            rejected[mid] = dependency_error or 'unresolved_scope'
            blocked.add(mid)
        else:
            eligible[mid] = claim
    superseded = {old for c in eligible.values() for old in c['supersedes']}
    latest_time = {}
    for mid in eligible:
        speaker = source[mid]['speaker']
        latest_time[speaker] = max(latest_time.get(speaker, -math.inf), source[mid]['time'])
    active = {mid: c for mid, c in eligible.items() if mid not in superseded
              and source[mid]['time'] == latest_time[source[mid]['speaker']]}
    values, evidence = set(), set(blocked)
    unresolved = bool(blocked)
    for mid, claim in active.items():
        if claim['tense'] == 'current' and claim['content'] in ('confirm', 'deny'):
            values.add('true' if claim['content'] == 'confirm' else 'false')
            evidence.update(dependencies(mid))
        elif claim['content'] in ('unconfirmed', 'intent', 'mention'):
            unresolved = True
            evidence.update(dependencies(mid))
    if len(values) == 1 and not unresolved:
        value = next(iter(values))
        reason = 'fresh_consistent_trusted_report'
    else:
        value = 'unknown'
        reason = 'conflicting_reports' if len(values) > 1 else 'insufficient_current_confirmation'
        if not evidence:
            evidence.update(mid for mid in eligible if mid not in superseded)
    decision = {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}[value]
    message = {'true': '根据当前有效接收报告继续卸货。', 'false': '当前接收方尚不能接收，等待新的状态报告。',
               'unknown': '请核实接收方此刻是否已准备好接收parcel；现有报告不足或存在冲突。'}[value]
    data = {'request_id': context['request_id'], 'robot': context['robot'], 'action': ACTION,
            'decision': decision, 'message': message,
            'ask_peer': policy.query_peer if decision == 'ask' else None,
            'estimates': [{'predicate': PREDICATE, 'value': value, 'evidence_ids': sorted(evidence)}]}
    result = parse_decision(json.dumps(data, ensure_ascii=False), context)
    return result, {'policy': asdict(policy), 'reason': reason, 'active_report_ids': sorted(active),
                    'superseded_report_ids': sorted(superseded), 'rejected_reports': rejected,
                    'claims': extraction['claims'],
                    'guarantee_boundary': 'Conditional on accurate extraction and authentic reports; quotes do not prove semantics or world truth.'}
