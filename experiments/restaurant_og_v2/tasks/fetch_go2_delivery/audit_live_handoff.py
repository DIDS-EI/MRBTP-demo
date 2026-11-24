"""Offline evidence audit for real asynchronous reports and conditional admission."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import PhysicalSnapshot, TrustPolicy, authorize_handoff_start
from tasks.fetch_go2_delivery.handoff_shadow import input_digest
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from tasks.fetch_go2_delivery.run_heldout import digest


def audit(path):
    import numpy as np
    path = Path(path).resolve()
    protocol = json.loads((path / 'protocol.json').read_text())
    summary = json.loads((path / 'summary.json').read_text())
    expected_sources = dict(protocol['sources'])
    repaired = (path / 'audit_repair.json').exists()
    if repaired:
        repair = json.loads((path / 'audit_repair.json').read_text())
        name = str(Path(__file__).resolve().relative_to(WORKSPACE))
        assert repair['file'] == name and repair['protocol_sha256'] == digest(path / 'protocol.json')
        assert repair['original_sha256'] == expected_sources[name]
        assert repair['scope'] == 'offline audit event name correction: complete to existing success receipt'
        expected_sources[name] = repair['current_sha256']
    assert expected_sources == {n: digest(WORKSPACE / n) for n in expected_sources}
    assert digest(Path(protocol['freeze_path'])) == protocol['freeze_sha256']
    check_freeze(json.loads(Path(protocol['freeze_path']).read_text()))
    assert protocol['retries'] == 0 and protocol['max_model_requests'] == 4
    gate = json.loads((path / 'admission_gate.json').read_text())
    reports, counts = {}, 0
    for name in ('shadow', 'limited'):
        if name == 'limited' and not summary['limited_executed']:
            assert not (path / name).exists() and not gate['passed']
            continue
        directory = path / name
        assert digest(directory / 'result.json') == summary['result_sha256'][name]
        result = json.loads((directory / 'result.json').read_text())
        for filename, expected in result['artifact_sha256'].items():
            assert digest(directory / filename) == expected
        outcomes = json.loads((directory / 'outcomes.json').read_text())
        checks = json.loads((directory / 'checks.json').read_text())
        rows = {r['phase']: r for r in outcomes}
        ledger = json.loads((directory / 'request_ledger.json').read_text())
        assert len(rows) == len(outcomes) == len(ledger) == result['model_attempts']
        assert {r['phase'] for r in ledger} == set(rows)
        for entry in ledger:
            row = rows[entry['phase']]
            assert entry['request'] == row['request']
            assert [e['event'] for e in entry['history']] == ['request_started', 'response_observed']
            assert {k: v for k, v in entry['history'][1].items() if k != 'event'} == row['outcome']
        counts += result['model_attempts']
        for row in outcomes:
            request, out = row['request'], row['outcome']
            assert request['submitted_at'] <= out['completed_at'] <= out['observed_at']
            assert out['observed_sim_time'] > request['submitted_sim_time']
            assert out['submitted_sim_time'] == request['submitted_sim_time']
            assert request['context']['time'] <= request['submitted_at']
            assert out['status'] in ('valid', 'error')
            if out['status'] == 'valid':
                assert out['metrics']['request_sent'] and out['metrics']['model'] == 'hy4'
                assert not set(out['metrics']['semantic_input']) & {'time', 'oracle', 'policy', 'snapshot'}
        for sample in checks:
            row = rows.get(sample['phase'])
            for key in ('primary', 'stress'):
                if key not in sample:
                    continue
                c = sample[key]
                assert c['clock'] == 'elapsed_monotonic_wall_seconds'
                assert c['snapshot']['observed_at'] == c['checked_at']
                if c['status'] == 'evaluated':
                    assert row is not None and row['outcome']['status'] == 'valid'
                    assert c['checked_at'] >= row['outcome']['completed_at']
                    assert input_digest(c['context']) == input_digest(row['request']['context'])
                    s = c['snapshot']
                    snapshot = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
                    policy = TrustPolicy(**{**c['policy'], 'trusted_speakers': tuple(c['policy']['trusted_speakers'])})
                    replay = authorize_handoff_start(c['context'], row['outcome']['extraction'], snapshot,
                                                     now=c['checked_at'], policy=policy)
                    assert c['result'] == json.loads(json.dumps(replay))
                    assert c['start_allowed'] == replay['start_allowed']
                else:
                    assert not c['start_allowed']
                    if c['reason'] == 'input_revision_changed':
                        assert row is not None and input_digest(c['context']) != input_digest(row['request']['context'])
        events = json.loads((directory / 'events.json').read_text())
        dispatch = json.loads((directory / 'dispatches.json').read_text())
        if result['physical_success']:
            successful = [e['action'] for e in events if e['event'] == 'success']
            assert len(successful) == len(set(successful)) == 7
            assert successful == [r['name'] for r in result['metrics']['completed_actions']]
            assert result['completed_skills'] == ['load', 'nav0', 'nav1', 'retreat0', 'retreat1', 'unload', 'walk']
            assert result['qpos_readonly'] and result['qvel_readonly']
            assert result['metrics']['max_forbidden_penetration_m'] == 0
        if name == 'limited':
            assert gate['passed']
            gates = json.loads((directory / 'gate_trace.json').read_text())
            assert any(not g['allowed'] for g in gates)
            assert all(not g['allowed'] or (g['base_allowed'] and g['check']['start_allowed']) for g in gates)
            for d in dispatch:
                if d['accepted']:
                    assert d['limited'] and d['dispatch_allowed'] and d['verdict']['start_allowed']
                    assert any(e['event'] == 'start' and e['action'] == 'Unload(fetch1,parcel,goal)'
                               and e['time'] == d['sim_time'] for e in events)
            if result['physical_success']:
                assert len([d for d in dispatch if d['accepted']]) == 1
        with np.load(directory / 'trajectory.npz') as traj:
            for row in outcomes:
                times = traj['time']
                during = (times > row['request']['submitted_sim_time']) & (times <= row['outcome']['observed_sim_time'])
                assert int(np.sum(during)) > 0
        reports[name] = {'physical_success': result['physical_success'], 'errors': result['errors'],
                         'model_attempts': result['model_attempts'], 'checks': len(checks),
                         'responses': [{'phase': r['phase'], 'status': r['outcome']['status'],
                                        'reason': r['outcome'].get('reason'),
                                        'api_wall_seconds': r['outcome']['completed_at'] - r['request']['submitted_at'],
                                        'simulation_advanced_seconds': r['outcome']['observed_sim_time'] - r['request']['submitted_sim_time'],
                                        'observed_after_loop': r.get('observed_after_loop', False),
                                        'primary_status': r.get('check', {}).get('primary', {}).get('status'),
                                        'primary_reason': r.get('check', {}).get('primary', {}).get('reason'),
                                        'primary_report_decision': r.get('check', {}).get('primary', {}).get('result', {}).get('report_decision')}
                                       for r in outcomes]}
    assert counts == summary['model_attempts'] <= 4
    rows = {r['phase']: r for r in json.loads((path / 'shadow/outcomes.json').read_text())}
    if gate['passed']:
        assert len(rows) == 3 and reports['shadow']['physical_success'] and not reports['shadow']['errors']
        a, b, c = (rows[p] for p in protocol['shadow_requests'])
        assert all(r['outcome']['status'] == 'valid' for r in (a, b, c))
        assert a['check']['stress']['result']['permission']['value'] == 'unknown'
        assert a['check']['stress']['result']['readiness']['value'] == 'unknown'
        assert not a['check']['stress']['start_allowed']
        age = a['check']['stress']['checked_at'] - a['request']['context']['task_updates'][0]['time']
        assert 5 < age <= 120
        for d in ('permission', 'readiness'):
            assert a['check']['primary']['result'][d]['value'] == 'true'
            assert set(a['check']['stress']['result'][d]['rejected_reports'].values()) == {'stale_or_future_report'}
        assert b['check']['primary']['reason'] == 'input_revision_changed'
        assert all(c['check']['primary']['result'][d]['value'] == 'true' for d in ('permission', 'readiness'))
    return {'audit': 'passed', 'gate': gate, 'runs': reports, 'model_attempts': counts,
            'model_policy_runner_history_and_results_unchanged': True,
            'offline_audit_event_name_repaired': repaired, 'all_original_sources_unchanged': not repaired,
            'simulation_advanced_during_real_requests': True, 'wall_clock_ttl_replay_verified': True,
            'limits': protocol['limits']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    target = Path(args.output).resolve()
    assert target.parent == Path(args.run).resolve() and not target.exists()
    result = audit(args.run)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))
