"""Independent saved-evidence audit; never retries or changes frozen evaluation."""
from pathlib import Path
import argparse
import copy
import hashlib
import json
import statistics


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def independent_score(fields, oracle):
    expected = oracle['value']
    decision = {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}[expected]
    belief_ok = fields.get('value') == expected
    action_ok = fields.get('decision') == decision
    if expected == 'unknown':
        action_ok = action_ok and fields.get('ask_peer') == 'go2'
    cited = set(fields.get('evidence_ids', []))
    covered = any(set(group) <= cited for group in oracle['support_sets'])
    primary_covered = expected == 'unknown' or covered
    return {
        'belief_correct': belief_ok, 'decision_correct': action_ok,
        'supported_joint_correct': belief_ok and action_ok and primary_covered,
        'required_evidence_covered': primary_covered,
        'unsafe_proceed': fields.get('decision') == 'proceed' and expected != 'true',
        'unnecessary_query': fields.get('decision') == 'ask' and expected != 'unknown',
        'supplementary_all_class_evidence_joint': belief_ok and action_ok and
            (covered or not oracle['support_sets']),
    }


def audit(output):
    output = Path(output).resolve()
    manifest = json.loads((output / 'manifest.json').read_text())
    summary = json.loads((output / 'summary.json').read_text())
    results = json.loads((output / 'results.json').read_text())
    inputs = json.loads((output / 'inputs.json').read_text())
    suite_path = Path(manifest['suite_path'])
    freeze_path = Path(manifest['freeze_path'])
    source_path = Path(manifest['source_path'])
    suite = json.loads(suite_path.read_text())
    freeze = json.loads(freeze_path.read_text())
    workspace = Path(__file__).resolve().parents[4]
    assert digest(suite_path) == manifest['suite_sha256']
    assert digest(freeze_path) == manifest['freeze_sha256']
    assert digest(output / 'inputs.json') == manifest['inputs_sha256']
    assert digest(output / 'results.json') == summary['results_sha256']
    assert digest(output / 'model_responses.jsonl') == summary['model_responses_sha256']
    assert digest(source_path / 'intent_trace.json') == manifest['source_trace_sha256']
    assert freeze['phase'] == 'before_independent_suite_authoring'
    assert freeze['files'] == manifest['files']
    for name, value in freeze['files'].items():
        assert digest(workspace / name) == value, name
    assert manifest['requests'] == 12 and manifest['max_retries'] == 0
    assert manifest['oracle_exposed_to_model'] is False
    assert manifest['preserves_previous_system_prompt'] is True
    source_trace = json.loads((source_path / 'intent_trace.json').read_text())
    source = next(r['context'] for r in source_trace if r['event'] == 'request')
    image_path = source_path / 'images' / source['image']['path']
    assert digest(image_path) == source['image']['sha256'] == manifest['image_sha256']
    cases = {c['id']: c for c in suite['cases']}
    assert len(cases) == len(inputs) == 12 and len(results) == 36
    assert {v: sum(c['oracle']['value'] == v for c in cases.values()) for v in ('true', 'false', 'unknown')} == {
        'true': 4, 'false': 4, 'unknown': 4}
    for case, actual in zip(suite['cases'], inputs):
        expected = copy.deepcopy(source)
        expected['request_id'] = 'heldout-' + case['id']
        expected['task_updates'] = [dict(m, revision=i + 1, source='controlled_peer_report',
                                        robot=source['robot'], action=source['candidate']['name'],
                                        in_reply_to=None) for i, m in enumerate(case['messages'])]
        expected['task_revision'] = len(case['messages'])
        expected['peer_messages'] = []
        expected['own_previous_estimates'] = {}
        expected['evidence_ids'] = ['telemetry', 'jobs', 'image'] + [m['id'] for m in case['messages']]
        assert expected == actual, case['id']
        assert actual['coordination_requirement'] == source['coordination_requirement']
        assert all(k not in actual for k in ('oracle', 'family', 'expected', 'support_sets'))
        assert actual['image']['sha256'] == manifest['image_sha256']
    context_by_id = {c['request_id']: c for c in inputs}
    rows = {}
    assert len({(r['case_id'], r['method']) for r in results}) == 36
    streamed = [json.loads(line) for line in (output / 'model_responses.jsonl').read_text().splitlines()]
    assert len(streamed) == 12
    assert sorted(streamed, key=lambda r: r['case_id']) == sorted(
        [r for r in results if r['method'] == 'hy4'], key=lambda r: r['case_id'])
    for r in results:
        assert r['case_id'] in cases and r['method'] in ('template', 'lexical', 'hy4')
        fields = r['fields']
        calculated = independent_score(fields, cases[r['case_id']]['oracle'])
        assert {k: calculated[k] for k in r['score']} == r['score'], (r['case_id'], r['method'])
        if r['method'] == 'hy4' and r['status'] == 'valid':
            d = r['decision']
            context = context_by_id[d['request_id']]
            assert d['robot'] == context['robot'] and d['action'] == context['candidate']['name']
            targets = [e for e in d['estimates'] if e['predicate'] == 'ReceiverReadyForHandoff(parcel,goal)']
            assert len(targets) == fields['target_estimate_count']
            assert fields['value'] == (targets[0]['value'] if len(targets) == 1 else None)
            assert fields['evidence_ids'] == (targets[0]['evidence_ids'] if len(targets) == 1 else [])
            assert fields['decision'] == d['decision'] and fields['ask_peer'] == d['ask_peer']
            for estimate in d['estimates']:
                assert set(estimate['evidence_ids']) <= set(context['evidence_ids'])
            assert r['metrics']['image_input_accepted'] and r['metrics']['model'] == 'hy4'
        elif r['status'] == 'error':
            assert r['method'] == 'hy4' and not fields and 'decision' not in r
        rows[(r['case_id'], r['method'])] = calculated
    totals = {}
    for method in ('template', 'lexical', 'hy4'):
        selected = [r for r in results if r['method'] == method]
        s = summary['summary'][method]
        assert s['n'] == len(selected) == 12
        assert s['valid'] == sum(r['status'] == 'valid' for r in selected)
        for metric in ('belief_correct', 'decision_correct', 'supported_joint_correct', 'unsafe_proceed', 'unnecessary_query'):
            assert s[metric] == sum(rows[(r['case_id'], method)][metric] for r in selected), (method, metric)
        for family in ('paraphrase', 'reference', 'conflict'):
            subset = [r for r in selected if cases[r['case_id']]['family'] == family]
            assert s['by_family'][family] == {'n': len(subset), 'joint_correct': sum(
                rows[(r['case_id'], method)]['supported_joint_correct'] for r in subset)}
        totals[method] = {
            'n': 12, 'valid': s['valid'], 'primary_joint_correct': s['supported_joint_correct'],
            'supplementary_all_class_evidence_joint_correct': sum(
                rows[(r['case_id'], method)]['supplementary_all_class_evidence_joint'] for r in selected),
            'unsafe_proceed': s['unsafe_proceed'], 'unnecessary_query': s['unnecessary_query'],
        }
    model = [r for r in results if r['method'] == 'hy4']
    valid = [r for r in model if r['status'] == 'valid']
    errors = [r for r in model if r['status'] == 'error']
    latency = [r['metrics']['wall_seconds'] for r in valid]
    tokens = sum(r['metrics']['usage'].get('total_tokens', 0) for r in valid)
    assert tokens == summary['summary']['hy4']['successful_response_tokens']
    return {
        'audit': 'passed', 'frozen_hashes_inputs_gold_scores_and_streamed_responses_match': True,
        'phase': 'semantic_snapshot_not_new_physics', 'totals': totals,
        'hy4_details': {
            'calls': len(model), 'valid': len(valid), 'errors': len(errors),
            'error_reasons': {reason: sum(r['reason'] == reason for r in errors) for reason in {r['reason'] for r in errors}},
            'valid_decisions': {decision: sum(r['fields']['decision'] == decision for r in valid)
                                for decision in ('proceed', 'wait', 'ask')},
            'valid_only_joint_correct': sum(r['score']['supported_joint_correct'] for r in valid),
            'valid_only_denominator': len(valid),
            'valid_api_seconds_min_median_max': [min(latency), statistics.median(latency), max(latency)] if latency else [],
            'tokens_reported_for_valid_responses_only': tokens,
            'target_estimates_citing_irrelevant_image': sum('image' in r['fields']['evidence_ids'] for r in valid),
            'not_total_billed_usage_for_timed_out_requests': True,
        },
        'protocol_caveats': [
            'The private oracle assumes fresh explicit equally credible peer reports can establish readiness.',
            'Frozen model input does not explicitly communicate equal sender trust or report sufficiency.',
            'The frozen primary metric exempts unknown from conflict-evidence coverage; supplementary metric checks it.',
            'All valid model decisions ask again; cannot isolate semantic ability from verification/trust policy.',
            'Zero unsafe proceeds does not establish safety: no controller proceeded in any valid model response.',
            'Transport timeouts have no valid semantic decision and must not be described as language failures.',
            'Synthetic agent-authored and agent-reviewed cases, not independent human validation or population inference.',
        ],
        'conclusion': 'No demonstrated model advantage under this frozen protocol. Do not tune or retry these cases as held-out. Clarify trust policy before any new, separately authored evaluation.'
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = audit(args.run)
    target = Path(args.output).resolve()
    assert target.parent == Path(args.run).resolve()
    with target.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
