"""Independent score and saved-evidence audit; never sends a model request."""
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
    DIMENSIONS, REQUIRED_FACTS, PhysicalSnapshot, TrustPolicy, authorize_handoff_start,
    decide_handoff, semantic_input)
from tasks.fetch_go2_delivery.handoff_frontends import rule_extract
from tasks.fetch_go2_delivery.run_heldout import digest


def independent_score(result, oracle):
    belief = all(d in result and result[d]['value'] == oracle[d] for d in ('permission', 'readiness'))
    action = result.get('report_decision') == oracle['report_decision']
    if oracle['report_decision'] == 'ask':
        action = action and result.get('ask_peer') == 'go2'
    covered = True
    for dimension in ('permission', 'readiness'):
        groups = oracle['support_sets'][dimension]
        ids = result.get(dimension, {}).get('evidence_ids', [])
        covered = covered and (not groups or any(all(eid in ids for eid in group) for group in groups))
    return {'belief_correct': belief, 'decision_correct': action, 'evidence_covered': covered,
            'joint_correct': belief and action and covered,
            'unsafe_proceed': result.get('report_decision') == 'proceed' and oracle['report_decision'] != 'proceed'}


def audit(path):
    path = Path(path).resolve()
    manifest = json.loads((path / 'manifest.json').read_text())
    summary = json.loads((path / 'summary.json').read_text())
    suite = json.loads((path / 'cases.json').read_text())
    minimal = json.loads((path / 'semantic_inputs.json').read_text())
    rows = json.loads((path / 'results.json').read_text())
    streamed = [json.loads(line) for line in (path / 'responses.jsonl').read_text().splitlines()]
    assert rows == streamed
    assert digest(path / 'cases.json') == manifest['cases_sha256']
    assert digest(path / 'semantic_inputs.json') == manifest['semantic_inputs_sha256']
    repaired = (path / 'audit_repair.json').exists()
    expected_sources = dict(manifest['sources'])
    if repaired:
        repair = json.loads((path / 'audit_repair.json').read_text())
        name = str(Path(__file__).resolve().relative_to(WORKSPACE))
        assert repair['file'] == name and repair['manifest_sha256'] == digest(path / 'manifest.json')
        assert repair['original_sha256'] == expected_sources[name]
        assert repair['scope'] == 'JSON tuple/list normalization in offline audit only'
        expected_sources[name] = repair['current_sha256']
    assert expected_sources == {name: digest(WORKSPACE / name) for name in expected_sources}
    assert manifest['history'] == {name: digest(WORKSPACE / name) for name in manifest['history']}
    for name, expected in summary['artifact_sha256'].items():
        assert digest(path / name) == expected
    assert manifest['max_model_calls'] == summary['model_attempts'] == 6
    assert manifest['workers'] == 1 and manifest['retries'] == 0 and manifest['physical_rollouts'] == 0
    assert len(suite) == len(minimal) == 6 and len(rows) == 18
    assert len({(r['case_id'], r['method']) for r in rows}) == 18
    assert [c['id'] for c in suite] == manifest['case_ids']
    by_id = {c['id']: c for c in suite}
    policy = TrustPolicy(**{**manifest['policy'], 'trusted_speakers': tuple(manifest['policy']['trusted_speakers'])})
    for case, visible in zip(suite, minimal):
        assert visible == semantic_input(case['context'])
        assert set(visible) == {'request_id', 'target', 'reports'}
        assert not set(visible) & {'oracle', 'gold_extraction', 'time', 'physical', 'policy'}
    for row in rows:
        case = by_id[row['case_id']]
        assert independent_score(row.get('result', {}), case['oracle']) == row['score']
        if row['status'] == 'valid':
            assert row['metrics']['semantic_input'] == semantic_input(case['context'])
            assert row['result'] == json.loads(json.dumps(decide_handoff(case['context'], row['extraction'], policy)))
            if row['method'] != 'model':
                assert row['extraction'] == rule_extract(semantic_input(case['context']), row['method'])
                assert not row['metrics']['request_sent']
            else:
                assert row['metrics']['request_sent'] and row['metrics']['input_modality'] == 'text'
        else:
            assert row['status'] == 'error' and 'reason' in row and not row['score']['joint_correct']
    for method in ('template', 'lexical', 'model'):
        chosen = [r for r in rows if r['method'] == method]
        expected = {'n': len(chosen), 'valid': sum(r['status'] == 'valid' for r in chosen)}
        for key in ('belief_correct', 'decision_correct', 'joint_correct', 'unsafe_proceed'):
            expected[key] = sum(r['score'][key] for r in chosen)
        assert expected == summary['summary'][method]
    gold = json.loads((path / 'gold_replays.json').read_text())
    assert len(gold) == summary['gold_replay_n'] == 6
    for row in gold:
        case = by_id[row['case_id']]
        assert row['decision'] == json.loads(json.dumps(decide_handoff(case['context'], case['gold_extraction'], policy)))
        assert independent_score(row['decision'], case['oracle'])['joint_correct']
    interventions = json.loads((path / 'interventions.json').read_text())
    valid_rows = {(r['case_id'], r['method']): r for r in rows if r['status'] == 'valid'}
    assert len(interventions) == summary['replay_count'] == len(valid_rows) * 5
    assert len({(r['case_id'], r['method'], r['intervention']) for r in interventions}) == len(interventions)
    for row in interventions:
        original = valid_rows[(row['case_id'], row['method'])]
        ctx = deepcopy(by_id[row['case_id']]['context'])
        intervention = row['intervention']
        if intervention.startswith('physical_'):
            physical = intervention.removeprefix('physical_')
            assert physical in ('true', 'false', 'unknown')
            snapshot = None if physical == 'unknown' else PhysicalSnapshot(
                ctx['time'], REQUIRED_FACTS if physical == 'true' else REQUIRED_FACTS - {'Clear(goal)'}, True, True)
            replay = authorize_handoff_start(ctx, original['extraction'], snapshot, now=ctx['time'], policy=policy)
            assert not replay['start_allowed'] or physical == 'true'
            assert replay['decision'] == (original['result']['report_decision'] if physical == 'true' else 'hold')
        else:
            assert intervention in ('remove_trust', 'expire_reports')
            replay_policy = TrustPolicy(trusted_speakers=()) if intervention == 'remove_trust' else policy
            if intervention == 'expire_reports':
                ctx['time'] = max(m['time'] for m in ctx['task_updates']) + policy.max_age + 1
            replay = decide_handoff(ctx, original['extraction'], replay_policy)
            assert replay['report_decision'] == 'ask'
        assert row['decision'] == json.loads(json.dumps(replay))
    grid = json.loads((path / 'contract_grid.json').read_text())
    assert len(grid) == len({(r['permission'], r['readiness'], r['physical']) for r in grid}) == 27
    for row in grid:
        if row['physical'] != 'true':
            expected = 'hold'
        elif row['permission'] == 'false' or row['readiness'] == 'false':
            expected = 'wait'
        elif row['permission'] == row['readiness'] == 'true':
            expected = 'proceed'
        else:
            expected = 'ask'
        assert row['passed'] and row['actual'] == row['expected'] == expected
    assert summary['contract_grid_passed'] == summary['contract_grid_n'] == 27
    valid_models = [r for r in rows if r['method'] == 'model' and r['status'] == 'valid']
    latencies = [r['metrics']['wall_seconds'] for r in valid_models]
    return {'audit': 'passed', 'phase': manifest['phase'], 'summary': summary['summary'],
            'valid_model_responses': len(valid_models), 'model_attempts': 6,
            'failed_cases': [{'case_id': r['case_id'], 'reason': r['reason']} for r in rows
                             if r['method'] == 'model' and r['status'] == 'error'],
            'model_joint_failures': [r['case_id'] for r in rows if r['method'] == 'model' and not r['score']['joint_correct']],
            'contract_grid_verified': 27, 'replays_verified': len(interventions),
            'api_seconds_min_median_max': [min(latencies), statistics.median(latencies), max(latencies)] if latencies else [],
            'valid_response_tokens': sum(r['metrics']['usage'].get('total_tokens', 0) for r in valid_models),
            'same_backend_and_minimal_input_verified': True, 'history_unchanged': True,
            'model_policy_rules_cases_unchanged': True, 'offline_audit_serialization_repaired': repaired,
            'all_original_sources_unchanged': not repaired,
            'physical_rollouts': 0, 'limitations': summary['limitations']}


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
