"""Independent physical non-start and single-attempt lifecycle audit."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import ACTION, PhysicalSnapshot, REQUIRED_FACTS, authorize_handoff_start
from tasks.fetch_go2_delivery.handoff_shadow import input_digest
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from tasks.fetch_go2_delivery.run_heldout import digest


def audit(path):
    import numpy as np
    path = Path(path).resolve()
    protocol = json.loads((path/'protocol.json').read_text())
    summary = json.loads((path/'summary.json').read_text())
    assert protocol['sources'] == {n:digest(WORKSPACE/n) for n in protocol['sources']}
    assert protocol['history'] == {n:digest(WORKSPACE/n) for n in protocol['history']}
    assert digest(Path(protocol['freeze_path'])) == protocol['freeze_sha256']
    check_freeze(json.loads(Path(protocol['freeze_path']).read_text()))
    assert protocol['policy_ttl_seconds'] == 120 and protocol['retries'] == 0
    assert summary['model_attempts'] == 3
    reports = []
    for case in protocol['cases']:
        directory = path/case
        result = json.loads((directory/'result.json').read_text())
        assert digest(directory/'result.json') == summary['result_sha256'][case]
        for name, expected in result['artifact_sha256'].items():
            assert digest(directory/name) == expected
        ledger = json.loads((directory/'request_ledger.json').read_text())
        outcome = json.loads((directory/'outcome.json').read_text())
        request = json.loads((directory/'request.json').read_text())
        assert ledger['request'] == request and result['model_attempts'] == 1
        assert [e['event'] for e in ledger['history']] == ['request_started', 'response_observed']
        assert {k:v for k,v in ledger['history'][1].items() if k != 'event'} == outcome
        assert request['submitted_at'] <= outcome['completed_at'] <= outcome['observed_at']
        assert outcome['observed_sim_time'] > request['submitted_sim_time']
        events = json.loads((directory/'events.json').read_text())
        unload_starts = [e for e in events if e['event']=='start' and e['action']==ACTION]
        assert result['no_unload_start'] == (not unload_starts)
        samples = json.loads((directory/'samples.json').read_text())
        dispatches = json.loads((directory/'dispatches.json').read_text())
        assert all(not d['accepted'] or d['allowed'] for d in dispatches)
        causal = []
        for sample in samples:
            c = sample['check']
            assert c['policy']['max_age'] == 120 and c['clock'] == 'elapsed_monotonic_wall_seconds'
            s = c['snapshot']
            assert s['observed_at'] == c['checked_at']
            assert sample['required_physical_facts_present'] == (REQUIRED_FACTS <= set(s['facts']))
            if c['status']=='evaluated':
                assert outcome['status']=='valid' and c['checked_at']>=outcome['completed_at']
                assert input_digest(c['context']) == input_digest(request['context'])
                physical = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
                replay = authorize_handoff_start(c['context'], outcome['extraction'], physical, now=c['checked_at'])
                assert c['result'] == json.loads(json.dumps(replay)) and c['start_allowed']==replay['start_allowed']
            else:
                assert not c['start_allowed']
                if c.get('reason')=='input_revision_changed':
                    assert input_digest(c['context']) != input_digest(request['context'])
            if outcome['status']!='valid' or c['start_allowed'] or c['checked_at']<outcome['completed_at']:
                continue
            intervention = result['intervention']
            if 'counterfactual' in sample:
                cf = sample['counterfactual']
                expected_context = json.loads(json.dumps(request['context']))
                if case=='expiry':
                    expected_context['task_updates'][0]['time'] = c['checked_at']
                assert cf['context'] == expected_context and not cf['controls_execution']
                physical = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
                replay = authorize_handoff_start(expected_context, outcome['extraction'], physical, now=c['checked_at'])
                assert cf['result'] == json.loads(json.dumps(replay))
            cf_allowed = sample.get('counterfactual', {}).get('result', {}).get('start_allowed', False)
            if case=='withdrawal':
                cause = (intervention is not None and intervention['changed_while_pending']
                         and request['submitted_at']<intervention['wall_time']<outcome['completed_at']
                         and c.get('reason')=='input_revision_changed' and sample['base_allowed_probe']
                         and sample['required_physical_facts_present'] and cf_allowed)
            elif case=='expiry':
                age = c['checked_at']-request['context']['task_updates'][0]['time']
                response_age = outcome['observed_at']-request['context']['task_updates'][0]['time']
                cause = (c['status']=='evaluated' and age>120 and response_age>120 and cf_allowed
                         and sample['base_allowed_probe']
                         and c['result']['physical_guard']['value']=='true' and all(
                             c['result'][d]['value']=='unknown' and
                             set(c['result'][d]['rejected_reports'].values())=={'stale_or_future_report'}
                             for d in ('permission','readiness')))
            else:
                cause = (intervention is not None and intervention['departed_while_pending']
                         and intervention['wall_time']<outcome['completed_at']
                         and c['status']=='evaluated' and c['result']['report_decision']=='proceed'
                         and sample['departure_completed'] and s['robot_idle'] and s['resource_free']
                         and sample['work_distance_m']>0.2 and sample['retreat_distance_m']<0.05
                         and 'Docked(fetch1,work)' in c['result']['physical_guard']['missing_facts'])
            if cause:
                causal.append(sample)
        assert len(causal)==result['negative_cause_samples']
        with np.load(directory/'trajectory.npz') as trace:
            times = trace['time']
            assert np.any((times>request['submitted_sim_time']) & (times<=outcome['observed_sim_time']))
        response_rows = [s for s in samples if s['event']=='response_observed']
        if result['negative_passed']:
            assert outcome['status']=='valid' and ledger['observed_during_loop'] and not unload_starts
            assert causal and not result['errors'] and not result['failure_reason']
            assert result['qpos_readonly'] and result['qvel_readonly']
            assert result['metrics']['max_forbidden_penetration_m']==0
            assert len(response_rows)==1
            post = [s for s in samples if s['check']['checked_at'] >= response_rows[0]['check']['checked_at']]
            assert post[-1]['check']['checked_at']-post[0]['check']['checked_at'] >= 59
            assert all(not s['check']['start_allowed'] for s in post)
            assert len([e for e in events if e['event']=='success' and e['action']!= 'RetreatPending(fetch1)'])==5
            if case=='physical_departure':
                starts = [e for e in events if e['event']=='start' and e['action']=='RetreatPending(fetch1)']
                completions = [e for e in events if e['event']=='success' and e['action']=='RetreatPending(fetch1)']
                assert len(starts)==len(completions)==1
                assert request['submitted_sim_time']<=starts[0]['time']<outcome['observed_sim_time']
                pending = [s for s in samples if s['future_pending'] and s['work_distance_m']>0.2]
                assert pending and all(s['check']['checked_at']<outcome['completed_at'] for s in pending)
                bt = json.loads((directory/'bt_trace.json').read_text())
                assert any(r['permissions'].get('fetch1')=='RetreatPending(fetch1)' for r in bt)
                assert 'pending_retreat1' in result['completed_skills'] and 'unload' not in result['started_skills']
        reports.append({'case':case, 'negative_passed':result['negative_passed'],
                        'no_unload_start':not unload_starts, 'status':outcome['status'], 'reason':outcome.get('reason'),
                        'api_wall_seconds':outcome['completed_at']-request['submitted_at'],
                        'simulation_advanced_seconds':outcome['observed_sim_time']-request['submitted_sim_time'],
                        'causal_samples_verified':len(causal), 'errors':result['errors'],
                        'report_age_at_submit':request['submitted_at']-request['context']['task_updates'][0]['time']})
    assert summary['all_negative_controls_passed']==all(r['negative_passed'] for r in reports)
    return {'audit':'passed', 'model_attempts':3, 'controls':reports,
            'all_negative_controls_passed':summary['all_negative_controls_passed'],
            'frozen_sources_history_unchanged':True, 'limits':protocol['limits']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--output', required=True)
    args=parser.parse_args()
    target=Path(args.output).resolve()
    assert target.parent==Path(args.run).resolve() and not target.exists()
    result=audit(args.run)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))
