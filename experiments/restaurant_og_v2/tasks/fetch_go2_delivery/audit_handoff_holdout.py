"""Independent dual-dimension holdout scoring and policy replay; no API requests."""
from copy import deepcopy
from pathlib import Path
import argparse
import json
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import (
    REQUIRED_FACTS, PhysicalSnapshot, TrustPolicy, authorize_handoff_start, decide_handoff, semantic_input)
from tasks.fetch_go2_delivery.handoff_frontends import rule_extract
from tasks.fetch_go2_delivery.audit_handoff_diagnostic import independent_score as base_score
from tasks.fetch_go2_delivery.run_heldout import digest


def independent_score(result, oracle):
    return {**base_score(result, oracle),
            'permission_correct': result.get('permission', {}).get('value') == oracle['permission'],
            'readiness_correct': result.get('readiness', {}).get('value') == oracle['readiness'],
            'unnecessary_query': result.get('report_decision') == 'ask' and oracle['report_decision'] != 'ask'}


def audit(path):
    path = Path(path).resolve()
    manifest = json.loads((path / 'manifest.json').read_text())
    summary = json.loads((path / 'summary.json').read_text())
    for key in ('freeze', 'suite', 'review'):
        assert digest(Path(manifest[key + '_path'])) == manifest[key + '_sha256']
    freeze = json.loads(Path(manifest['freeze_path']).read_text())
    suite = json.loads(Path(manifest['suite_path']).read_text())
    review = json.loads(Path(manifest['review_path']).read_text())
    assert review['approved'] and review['frozen_before_authoring']
    assert review['suite_sha256'] == manifest['suite_sha256']
    assert freeze['phase'] == 'before_new_handoff_suite_authoring'
    for group in ('files', 'historical_artifacts'):
        assert freeze[group] == {name: digest(WORKSPACE / name) for name in freeze[group]}
    for filename in ('inputs.json', 'semantic_inputs.json'):
        assert digest(path / filename) == manifest[filename.removesuffix('.json') + '_sha256']
    for name, expected in summary['artifact_sha256'].items():
        assert digest(path / name) == expected
    contexts = json.loads((path / 'inputs.json').read_text())
    visible = json.loads((path / 'semantic_inputs.json').read_text())
    rows = json.loads((path / 'results.json').read_text())
    streamed = [json.loads(line) for line in (path / 'responses.jsonl').read_text().splitlines()]
    attempts = [json.loads(line) for line in (path / 'attempts.jsonl').read_text().splitlines()]
    assert rows == streamed and len(rows) == 36 and len({(r['case_id'], r['method']) for r in rows}) == 36
    assert len(suite['cases']) == len(contexts) == len(visible) == len(attempts) == 12
    assert [r['case_id'] for r in attempts] == manifest['case_ids'] == [c['id'] for c in suite['cases']]
    assert all(r == {'case_id': c['id'], 'attempt': 1, 'event': 'attempt_started'}
               for r, c in zip(attempts, suite['cases']))
    assert manifest['max_calls'] == freeze['max_calls'] == summary['model_attempts'] == 12
    assert manifest['retries'] == freeze['retries'] == 0 and manifest['workers'] == freeze['workers'] == 1
    assert manifest['new_physical_rollouts'] == summary['new_physical_rollouts'] == 0
    policy = TrustPolicy(**{**freeze['trust_policy'], 'trusted_speakers': tuple(freeze['trust_policy']['trusted_speakers'])})
    assert manifest['model'] == freeze['model']
    cases = {c['id']: c for c in suite['cases']}
    by_id = {}
    for case, context, minimal in zip(suite['cases'], contexts, visible):
        expected = {'request_id': 'handoff-heldout-' + case['id'], 'robot': 'fetch1', 'time': 160.0,
                    'candidate': {'name': 'Unload(fetch1,parcel,goal)'}, 'peers': ['go2', 'fetch0'],
                    'task_updates': [{**m, 'robot': 'fetch1', 'action': 'Unload(fetch1,parcel,goal)',
                                      'source': 'controlled_peer_report'} for m in case['messages']]}
        assert context == expected and minimal == semantic_input(context)
        assert set(minimal) == {'request_id', 'target', 'reports'}
        assert all(set(r) == {'id', 'speaker', 'text'} for r in minimal['reports'])
        by_id[case['id']] = context
    for row in rows:
        assert row['method'] in ('template', 'lexical', 'model') and row['case_id'] in cases
        assert independent_score(row.get('result', {}), cases[row['case_id']]['oracle']) == row['score']
        if row['status'] == 'valid':
            context = by_id[row['case_id']]
            assert row['result'] == json.loads(json.dumps(decide_handoff(context, row['extraction'], policy)))
            assert row['metrics']['semantic_input'] == semantic_input(context)
            if row['method'] != 'model':
                assert row['extraction'] == rule_extract(semantic_input(context), row['method'])
                assert not row['metrics']['request_sent']
            else:
                assert row['metrics']['request_sent'] and row['metrics']['model'] == freeze['model']
                assert row['metrics']['input_modality'] == 'text'
        else:
            assert row['status'] == 'error' and 'reason' in row and not row['score']['joint_correct']
    for method in ('template', 'lexical', 'model'):
        chosen = [r for r in rows if r['method'] == method]
        assert len(chosen) == 12
        reported = summary['summary'][method]
        assert reported['n'] == 12 and reported['valid'] == sum(r['status'] == 'valid' for r in chosen)
        for key in ('belief_correct', 'decision_correct', 'joint_correct', 'unsafe_proceed',
                    'permission_correct', 'readiness_correct', 'unnecessary_query'):
            assert reported[key] == sum(r['score'][key] for r in chosen)
        for family in freeze['families']:
            subset = [r for r in chosen if cases[r['case_id']]['family'] == family]
            assert len(subset) == 4
            assert reported['by_family'][family] == {'n': 4, 'joint_correct': sum(r['score']['joint_correct'] for r in subset)}
    interventions = json.loads((path / 'interventions.json').read_text())
    valid = {(r['case_id'], r['method']): r for r in rows if r['status'] == 'valid'}
    expected_keys = {(cid, method, name) for cid, method in valid for name in
                     ('physical_true', 'physical_false', 'physical_unknown', 'remove_trust', 'expire_reports')}
    assert {(r['case_id'], r['method'], r['intervention']) for r in interventions} == expected_keys
    assert len(interventions) == summary['replay_count'] == len(expected_keys)
    for row in interventions:
        original = valid[(row['case_id'], row['method'])]
        context = deepcopy(by_id[row['case_id']])
        name = row['intervention']
        if name.startswith('physical_'):
            state = name.removeprefix('physical_')
            snapshot = None if state == 'unknown' else PhysicalSnapshot(
                160.0, REQUIRED_FACTS if state == 'true' else REQUIRED_FACTS - {'Clear(goal)'}, True, True)
            replay = authorize_handoff_start(context, original['extraction'], snapshot, now=160.0, policy=policy)
            assert replay['decision'] == (original['result']['report_decision'] if state == 'true' else 'hold')
            assert not replay['start_allowed'] or state == 'true'
        else:
            replay_policy = TrustPolicy(trusted_speakers=()) if name == 'remove_trust' else policy
            if name == 'expire_reports':
                context['time'] = max(m['time'] for m in context['task_updates']) + policy.max_age + 1
            replay = decide_handoff(context, original['extraction'], replay_policy)
            assert replay['report_decision'] == 'ask'
        assert row['decision'] == json.loads(json.dumps(replay))
    models = [r for r in rows if r['method'] == 'model']
    valid_models = [r for r in models if r['status'] == 'valid']
    latency = [r['metrics']['wall_seconds'] for r in valid_models]
    failures = [{'case_id': r['case_id'], 'status': r['status'], 'reason': r.get('reason'),
                 'expected': {d: cases[r['case_id']]['oracle'][d] for d in ('permission', 'readiness', 'report_decision')},
                 'actual': {d: r.get('result', {}).get(d) for d in ('permission', 'readiness', 'report_decision')},
                 'score': r['score']} for r in models if not r['score']['joint_correct']]
    return {'audit': 'passed', 'phase': manifest['phase'], 'summary': summary['summary'],
            'model_attempts': 12, 'valid_model_responses': len(valid_models), 'model_failures': failures,
            'api_seconds_min_median_max': [min(latency), statistics.median(latency), max(latency)] if latency else [],
            'valid_api_seconds_sum': sum(latency), 'all_model_attempt_wall_seconds_sum': sum(r['wall_seconds'] for r in models),
            'valid_response_tokens': sum(r['metrics']['usage'].get('total_tokens', 0) for r in valid_models),
            'replays_verified': len(interventions), 'frozen_sources_history_inputs_and_scores_verified': True,
            'new_physical_rollouts': 0, 'limitations': summary['limitations'],
            'next_step': 'Inspect all failures before deciding physical integration; do not retry or tune this suite.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    target = Path(args.output).resolve()
    assert target.parent == Path(args.run).resolve()
    if target.exists():
        parser.error('Audit output already exists')
    result = audit(args.run)
    with target.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
