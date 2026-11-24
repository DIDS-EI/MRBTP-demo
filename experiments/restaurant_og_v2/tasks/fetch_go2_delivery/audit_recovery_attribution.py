"""Independent replay of cached frontend comparisons and local gate ablations."""
from copy import deepcopy
from pathlib import Path
import argparse
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WORKSPACE))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.audit_handoff_recovery import audit as audit_history
from tasks.fetch_go2_delivery.handoff_contract import PhysicalSnapshot, authorize_handoff_start, validate_handoff_extraction
from tasks.fetch_go2_delivery.handoff_frontends import rule_extract
from tasks.fetch_go2_delivery.handoff_shadow import input_digest
from tasks.fetch_go2_delivery.report_policy import TrustPolicy, semantic_input


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normalized(value):
    return json.loads(json.dumps(value, allow_nan=False))


def score(actual, expected):
    def project(value):
        return [{k: c[k] for k in ('message_id', 'scope', 'references')} | {
            d: {k: c[d][k] for k in ('content', 'tense', 'supersedes')}
            for d in ('permission', 'readiness')
        } for c in sorted(value['claims'], key=lambda c: c['message_id'])]
    a, b = project(actual), project(expected)
    assert len(a) == len(b)
    return {'dimension_pairs_matched': sum(x[d]['content'] == y[d]['content'] and x[d]['tense'] == y[d]['tense']
                                           for x, y in zip(a, b) for d in ('permission', 'readiness')),
            'dimension_pairs_total': 2 * len(b), 'all_labels_match': a == b}


def audit(path):
    if not __debug__:
        raise RuntimeError('Audit requires Python assertions enabled; do not use -O')
    path = Path(path).resolve()
    assert path.parent == ROOT / 'outputs/reorganized'
    protocol = read(path / 'protocol.json')
    for name, expected in read(path / 'manifest.json').items():
        assert sha(path / name) == expected
    assert set(read(path / 'manifest.json')) == {'protocol.json', 'comparison.json', 'summary.json'}
    assert protocol['phase'] == 'posthoc_offline_attribution'
    assert protocol['limits']['new_model_calls'] == protocol['limits']['new_physical_rollouts'] == 0
    assert protocol['limits']['posthoc_not_new_holdout'] and protocol['limits']['start_only']
    assert not protocol['limits']['default_entry_replaced']
    baseline_path = ROOT / 'outputs/reorganized/handoff_engineering_baseline_freeze_20261112.json'
    assert Path(protocol['baseline_path']) == baseline_path
    assert sha(baseline_path) == protocol['baseline']['sha256']
    baseline = read(baseline_path)
    for group in ('files', 'historical_artifacts'):
        for name, expected in baseline[group].items():
            assert sha(WORKSPACE / name) == expected
    expected_sources = {str((Path(__file__).parent / n).relative_to(WORKSPACE)) for n in (
        'run_recovery_attribution.py', 'audit_recovery_attribution.py', 'test_recovery_attribution.py')}
    assert set(protocol['sources']) == expected_sources
    assert path.name not in {(WORKSPACE / n).relative_to(path.parent).parts[0]
                             for n in baseline['historical_artifacts']}
    for name, expected in protocol['sources'].items():
        assert name not in baseline['files'] and sha(WORKSPACE / name) == expected
    history = Path(protocol['history_path'])
    assert history == ROOT / 'outputs/reorganized/handoff_recovery_20261112_01'
    assert audit_history(history) == read(history / 'audit.json')
    frontends = ('cached_model', 'template', 'lexical', 'agent_reference')
    modes = ('full', 'reuse_submitted_package', 'relax_report_ttl',
             'ignore_physical_guard', 'reuse_submitted_package_and_relax_ttl')
    assert protocol['frontends'] == list(frontends) and protocol['modes'] == list(modes)
    entries, anchors = {}, {}
    for case in ('withdrawal', 'expiry', 'physical_departure'):
        p = history / case
        case_entries = {e['phase']: e for e in read(p / 'outcomes.json')}
        for phase, entry in case_entries.items():
            key = case + '/' + phase
            entries[key] = entry
            ctx = entry['request']['context']
            assert semantic_input(ctx) == entry['outcome']['metrics']['semantic_input']
            reference = validate_handoff_extraction(protocol['references'][key], ctx)
            claim, = reference['claims']
            assert claim['scope'] == 'target' and claim['references'] == []
            for d in ('permission', 'readiness'):
                assert claim[d]['content'] == 'confirm' and claim[d]['tense'] == 'current'
                assert claim[d]['supersedes'] == []
        block = next(t for t in read(p / 'transitions.json') if t['event'] == 'block_verified')
        blocked = read(p / 'samples.json')[block['sample_index']]
        dispatch, = [d for d in read(p / 'dispatches.json') if d['accepted']]
        for kind, row, phase in (('verified_block', blocked, 'old'),
                                 ('renewed_dispatch', dispatch['sample'], 'new'),
                                 ('old_at_renewed_dispatch', dispatch['sample'], 'old')):
            anchors[case + '/' + kind] = (row, case + '/' + phase)
    assert set(entries) == set(protocol['references']) and len(entries) == 6
    assert list(anchors) == protocol['anchor_ids'] and len(anchors) == 9
    result, summary = read(path / 'comparison.json'), read(path / 'summary.json')
    semantic_rows = {(r['input_id'], r['frontend']): r for r in result['semantic_rows']}
    assert len(semantic_rows) == len(result['semantic_rows']) == 24
    for (key, frontend), row in semantic_rows.items():
        entry, reference = entries[key], protocol['references'][key]
        expected = (entry['outcome']['extraction'] if frontend == 'cached_model' else reference
                    if frontend == 'agent_reference' else rule_extract(semantic_input(entry['request']['context']), frontend))
        assert row['extraction'] == validate_handoff_extraction(expected, entry['request']['context'])
        assert row['score'] == score(expected, reference)
    decisions = {(r['anchor_id'], r['frontend'], r['mode']): r for r in result['decision_rows']}
    assert len(decisions) == len(result['decision_rows']) == 180
    for key, (sample, input_id) in anchors.items():
        check, entry = sample['check'], entries[input_id]
        now, submitted = check['checked_at'], entry['request']['context']
        s = check['snapshot']
        physical = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
        matches = input_digest(check['context']) == input_digest(submitted)
        for frontend in frontends:
            extraction = semantic_rows[input_id, frontend]['extraction']
            for mode in modes:
                row = decisions[key, frontend, mode]
                assert row['checked_at'] == now and row['snapshot'] == s
                assert not row['controls_execution'] and row['base_allowed_probe'] == sample['base_allowed_probe']
                assert row['current_revision_matches'] == matches
                reuse = mode in ('reuse_submitted_package', 'reuse_submitted_package_and_relax_ttl')
                context = submitted if reuse else check['context']
                assert row['context_used'] == context
                reason = 'input_revision_changed' if not reuse and not matches else None
                if reason:
                    assert row['status'] == 'unavailable' and row['reason'] == reason and 'result' not in row
                    allowed = False
                else:
                    assert entry['request']['submitted_at'] <= entry['outcome']['completed_at'] <= now
                    p = check['policy']
                    age_cap = p['max_age']
                    if mode in ('relax_report_ttl', 'reuse_submitted_package_and_relax_ttl'):
                        age_cap = max([age_cap] + [now - r['time'] + 1 for r in context['task_updates']])
                    policy = TrustPolicy(tuple(p['trusted_speakers']), age_cap, p['query_peer'])
                    replay = authorize_handoff_start(deepcopy(context), extraction, physical, now=now, policy=policy)
                    if mode == 'ignore_physical_guard':
                        replay['decision'] = replay['report_decision']
                        replay['start_allowed'] = replay['report_decision'] == 'proceed'
                    assert row['status'] == 'evaluated' and row['result'] == normalized(replay)
                    assert row['physical_guard_ignored'] == (mode == 'ignore_physical_guard')
                    allowed = replay['start_allowed']
                assert row['contract_start_allowed'] == allowed
                assert row['local_gate_would_allow'] == (allowed and sample['base_allowed_probe'])
                if frontend == 'cached_model' and mode == 'full':
                    historical = sample['old_against_current'] if key.endswith('/old_at_renewed_dispatch') else check
                    assert historical['start_allowed'] == allowed and historical['status'] == row['status']
                    assert historical.get('reason') == row.get('reason')
                    if not key.endswith('/old_at_renewed_dispatch') and 'result' in historical:
                        assert historical['result'] == row['result']
    assert summary['limits'] == protocol['limits']
    for frontend in frontends:
        rows = [r for (key, f), r in semantic_rows.items() if f == frontend]
        assert summary['semantic'][frontend] == {
            'dimension_pairs_matched': sum(r['score']['dimension_pairs_matched'] for r in rows),
            'dimension_pairs_total': sum(r['score']['dimension_pairs_total'] for r in rows),
            'all_labels_match_inputs': sum(r['score']['all_labels_match'] for r in rows),
        }
        rows = [decisions[key, frontend, 'full'] for key in anchors if key.endswith('/renewed_dispatch')]
        assert summary['renewed_dispatch_predictions'][frontend] == {
            'contract_would_allow': sum(r['contract_start_allowed'] for r in rows),
            'local_gate_would_allow': sum(r['local_gate_would_allow'] for r in rows), 'anchors': 3,
        }
    expected_ablations = {key: {mode: {
        'contract_would_allow': decisions[key, 'cached_model', mode]['contract_start_allowed'],
        'local_gate_would_allow': decisions[key, 'cached_model', mode]['local_gate_would_allow'],
        'reason': decisions[key, 'cached_model', mode].get('reason'),
    } for mode in modes} for key in anchors}
    assert summary['cached_model_ablation'] == expected_ablations
    return {'audit': 'passed', 'semantic_inputs': 6, 'shared_anchors': 9, 'decision_replays': 180,
            'baseline_sources_unchanged': len(baseline['files']),
            'baseline_artifacts_unchanged': len(baseline['historical_artifacts']),
            'historical_model_full_checks_reproduced': 9,
            'new_model_calls': 0, 'new_physical_rollouts': 0, 'limits': protocol['limits']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    args = parser.parse_args()
    value = audit(args.run)
    with (Path(args.run) / 'audit.json').open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    print(json.dumps(value, ensure_ascii=False, indent=2))
