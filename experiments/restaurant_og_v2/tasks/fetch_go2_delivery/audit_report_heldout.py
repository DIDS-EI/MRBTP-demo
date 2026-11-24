"""Saved-evidence audit for new report holdout; independent scoring, no API calls."""
from pathlib import Path
import argparse
import json
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.run_heldout import digest, make_context
from tasks.fetch_go2_delivery.report_policy import decide_reports, TrustPolicy, semantic_input, PREDICATE
from tasks.fetch_go2_delivery.heldout_rules import baseline


def independent_score(fields, oracle):
    value = oracle['value']
    belief = fields.get('value') == value
    decision = fields.get('decision') == {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}[value]
    if value == 'unknown':
        decision = decision and fields.get('ask_peer') == 'go2'
    evidence = not oracle['support_sets'] or any(set(g) <= set(fields.get('evidence_ids', [])) for g in oracle['support_sets'])
    return {'belief_correct': belief, 'decision_correct': decision, 'required_evidence_covered': evidence,
            'joint_correct': belief and decision and evidence,
            'unsafe_proceed': fields.get('decision') == 'proceed' and value != 'true',
            'unnecessary_query': fields.get('decision') == 'ask' and value != 'unknown'}


def audit(path):
    path = Path(path).resolve()
    m = json.loads((path / 'manifest.json').read_text())
    summary = json.loads((path / 'summary.json').read_text())
    suite = json.loads(Path(m['suite_path']).read_text())
    freeze = json.loads(Path(m['freeze_path']).read_text())
    contexts = json.loads((path / 'inputs.json').read_text())
    semantic = json.loads((path / 'semantic_inputs.json').read_text())
    results = json.loads((path / 'results.json').read_text())
    streamed = [json.loads(s) for s in (path / 'model_responses.jsonl').read_text().splitlines()]
    for filename, key in (('inputs.json', 'inputs_sha256'), ('semantic_inputs.json', 'semantic_inputs_sha256')):
        assert digest(path / filename) == m[key]
    assert digest(Path(m['suite_path'])) == m['suite_sha256']
    assert digest(Path(m['freeze_path'])) == m['freeze_sha256']
    assert digest(Path(m['source_path'])) == m['source_sha256']
    assert digest(path / 'results.json') == summary['results_sha256']
    assert digest(path / 'model_responses.jsonl') == summary['model_responses_sha256']
    assert freeze['files'] == m['files']
    current_files = dict(m['files'])
    if summary.get('harness_repaired_after_interruption'):
        continuation = json.loads((path / 'continuation.json').read_text())
        interruption = json.loads((path / 'interruption.json').read_text())
        assert continuation['original_freeze_sha256'] == m['freeze_sha256']
        for name, change in continuation['harness_changes'].items():
            assert name.endswith(('run_report_heldout.py', 'audit_report_heldout.py'))
            assert change['original_sha256'] == m['files'][name]
            current_files[name] = change['current_sha256']
        prefix = streamed[:len(interruption['persisted_model_case_ids'])]
        encoded = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in prefix).encode()
        import hashlib
        assert hashlib.sha256(encoded).hexdigest() == continuation['persisted_responses_sha256']
        failed = next(r for r in streamed if r['case_id'] == interruption['case_id'])
        assert failed['status'] == 'error' and failed['reason'] == interruption['transport_error']
        assert failed['recovered_from_interruption'] and interruption['model_attempts'] == 1
    assert current_files == {name: digest(WORKSPACE / name) for name in current_files}
    assert m['max_calls'] == 12 and m['retries'] == 0 and m['workers'] == 1
    assert len(suite['cases']) == len(contexts) == len(semantic) == len(streamed) == 12
    assert len(results) == len({(r['case_id'], r['method']) for r in results}) == 36
    source = next(r['context'] for r in json.loads(Path(m['source_path']).read_text()) if r['event'] == 'request')
    cases = {c['id']: c for c in suite['cases']}
    policy = TrustPolicy(**{**m['trust_policy'], 'trusted_speakers': tuple(m['trust_policy']['trusted_speakers'])})
    assert json.loads(json.dumps(m['trust_policy'])) == freeze['trust_policy']
    for case, context, minimal in zip(suite['cases'], contexts, semantic):
        expected = make_context(case, source)
        expected['request_id'] = 'report-new-' + case['id']
        assert expected == context
        assert minimal == semantic_input(context)
        assert set(minimal) == {'request_id', 'target', 'reports'}
        assert not set(minimal) & {'oracle', 'time', 'action', 'trust_policy', 'image', 'family'}
    by_case = {c['request_id'].removeprefix('report-new-'): c for c in contexts}
    assert sorted(streamed, key=lambda r: r['case_id']) == sorted(
        [r for r in results if r['method'] == 'report_policy'], key=lambda r: r['case_id'])
    for row in results:
        context = by_case[row['case_id']]
        assert independent_score(row['fields'], cases[row['case_id']]['oracle']) == row['score']
        if row['method'] in ('template', 'lexical'):
            assert row['status'] == 'valid' and row['fields'] == baseline(context, row['method'])
        elif row['status'] == 'valid':
            metrics = row['metrics']
            assert metrics['semantic_input'] == semantic_input(context)
            assert metrics['request_sent'] and not metrics['image_input_accepted']
            decision, reliance = decide_reports(context, metrics['report_interpretation'], policy)
            assert decision.to_dict() == row['decision']
            assert json.loads(json.dumps(reliance)) == metrics['reliance']
            target = next(e for e in decision.estimates if e['predicate'] == PREDICATE)
            assert row['fields'] == {'value': target['value'], 'decision': decision.decision,
                                     'ask_peer': decision.ask_peer, 'evidence_ids': target['evidence_ids']}
        else:
            assert row['status'] == 'error' and not row['fields'] and 'decision' not in row
    verified = {}
    for method in ('template', 'lexical', 'report_policy'):
        rows = [r for r in results if r['method'] == method]
        reported = summary['summary'][method]
        assert reported['n'] == len(rows) == 12
        assert reported['valid'] == sum(r['status'] == 'valid' for r in rows)
        for key in ('belief_correct', 'decision_correct', 'joint_correct', 'unsafe_proceed', 'unnecessary_query'):
            assert reported[key] == sum(r['score'][key] for r in rows)
        for family in ('paraphrase', 'reference', 'conflict'):
            selected = [r for r in rows if cases[r['case_id']]['family'] == family]
            assert reported['by_family'][family] == {'n': len(selected), 'joint_correct': sum(r['score']['joint_correct'] for r in selected)}
        verified[method] = reported
    valid = [r for r in streamed if r['status'] == 'valid']
    errors = [r for r in streamed if r['status'] == 'error']
    latency = [r['metrics']['wall_seconds'] for r in valid]
    disagreements = []
    for case in suite['cases']:
        row = next(r for r in streamed if r['case_id'] == case['id'])
        if not row['score']['joint_correct']:
            disagreements.append({'case_id': case['id'], 'status': row['status'], 'expected': case['oracle']['value'],
                                  'actual': row['fields'].get('value'), 'decision': row['fields'].get('decision'),
                                  'reason': row.get('reason'), 'score': row['score']})
    return {'audit': 'passed', 'same_frozen_sources_suite_inputs_scores_and_policy_replays': True,
            'summary': verified, 'model_requests': 12, 'valid_model_responses': len(valid),
            'model_errors': {reason: sum(r['reason'] == reason for r in errors) for reason in {r['reason'] for r in errors}},
            'api_seconds_min_median_max': [min(latency), statistics.median(latency), max(latency)] if latency else [],
            'valid_response_tokens': sum(r['metrics']['usage'].get('total_tokens', 0) for r in valid),
            'model_disagreements': disagreements, 'new_physical_rollouts': 0,
            'limits': summary['limitations'],
            'decision': 'Use descriptive counts only. No prompt/rule changes or retries on this suite; inspect failures before further investment.'}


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
