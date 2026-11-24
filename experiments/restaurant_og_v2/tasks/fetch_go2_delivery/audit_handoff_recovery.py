"""Offline audit: verified block, new request, current admission, real delivery and return."""
from pathlib import Path
import argparse
import json
import sys

ROOT=Path(__file__).resolve().parents[2]
WORKSPACE=ROOT.parents[1]
sys.path.insert(0,str(WORKSPACE))
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True

from tasks.fetch_go2_delivery.handoff_contract import ACTION,PhysicalSnapshot,authorize_handoff_start
from tasks.fetch_go2_delivery.handoff_shadow import input_digest
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from tasks.fetch_go2_delivery.run_heldout import digest


def replay_check(c, entry):
    out,request=entry['outcome'],entry['request']
    if c['status']=='evaluated':
        assert out is not None and out['status']=='valid' and out['completed_at']<=c['checked_at']
        assert input_digest(c['context'])==input_digest(request['context'])
        s=c['snapshot']
        physical=PhysicalSnapshot(s['observed_at'],frozenset(s['facts']),s['robot_idle'],s['resource_free'])
        replay=authorize_handoff_start(c['context'],out['extraction'],physical,now=c['checked_at'])
        assert json.loads(json.dumps(replay))==c['result'] and replay['start_allowed']==c['start_allowed']
    else:
        assert not c['start_allowed']
        if c.get('reason')=='input_revision_changed':
            assert input_digest(c['context'])!=input_digest(request['context'])


def audit(path):
    import numpy as np
    path=Path(path).resolve()
    protocol=json.loads((path/'protocol.json').read_text())
    summary=json.loads((path/'summary.json').read_text())
    for group in ('sources','history'):
        assert protocol[group]=={n:digest(WORKSPACE/n) for n in protocol[group]}
    assert digest(Path(protocol['freeze_path']))==protocol['freeze_sha256']
    check_freeze(json.loads(Path(protocol['freeze_path']).read_text()))
    assert protocol['retries']==0 and protocol['max_calls']==6 and protocol['report_ttl_seconds']==120
    reports=[]
    attempt_count=0
    for case in protocol['cases']:
        p=path/case
        result=json.loads((p/'result.json').read_text())
        assert digest(p/'result.json')==summary['result_sha256'][case]
        assert not result.get('evidence_incomplete'), 'Cannot certify incomplete evidence'
        for n,expected in result['artifact_sha256'].items():
            assert digest(p/n)==expected
        entries=json.loads((p/'outcomes.json').read_text())
        ledger=json.loads((p/'ledger.json').read_text())
        assert len(entries)==len(ledger)==result['model_attempts']<=2
        assert len({r['phase'] for r in entries})==len(entries)
        by_phase={r['phase']:r for r in entries}
        attempt_count+=len(entries)
        for r in ledger:
            entry=by_phase[r['phase']]
            assert r['request']==entry['request']
            assert [e['event'] for e in r['history']]==['request_started','response_observed']
            assert {k:v for k,v in r['history'][1].items() if k!='event'}==entry['outcome']
            out=entry['outcome']
            assert out['submitted_at']<=out['completed_at']<=out['observed_at']
            assert out['observed_sim_time']>out['submitted_sim_time']
        samples=json.loads((p/'samples.json').read_text())
        for row in samples:
            replay_check(row['check'],by_phase[row['active_phase']])
            if 'old_against_current' in row:
                replay_check(row['old_against_current'],by_phase['old'])
                replay_check(row['old_original'],by_phase['old'])
                assert not row['old_against_current']['start_allowed']
                assert row['old_against_current'].get('reason')=='input_revision_changed'
            if 'counterfactual' in row:
                cf=row['counterfactual']
                expected=json.loads(json.dumps(by_phase['old']['request']['context']))
                if case=='expiry':
                    expected['task_updates'][0]['time']=row['check']['checked_at']
                assert cf['context']==expected and not cf['controls_execution']
                s=row['check']['snapshot']
                physical=PhysicalSnapshot(s['observed_at'],frozenset(s['facts']),s['robot_idle'],s['resource_free'])
                replay=authorize_handoff_start(expected,by_phase['old']['outcome']['extraction'],physical,now=row['check']['checked_at'])
                assert cf['result']==json.loads(json.dumps(replay))
        transitions=json.loads((p/'transitions.json').read_text())
        dispatch=json.loads((p/'dispatches.json').read_text())
        events=json.loads((p/'events.json').read_text())
        starts=[e for e in events if e['event']=='start' and e['action']==ACTION]
        accepted=[d for d in dispatch if d['accepted']]
        assert all(not d['accepted'] or d['allowed'] for d in dispatch)
        gates=json.loads((p/'gate_trace.json').read_text())
        assert [g['phase'] for g in gates]==[g['phase'] for g in ledger]
        for group in gates:
            for gate in group['records']:
                replay_check(gate['check'],by_phase[group['phase']])
                assert gate['allowed']==(gate['base_allowed'] and gate['check']['start_allowed'])
        if result['recovery_success']:
            if case!='physical_departure':
                assert gates[0]['records'] and any(not g['allowed'] for g in gates[0]['records'])
            else:
                assert not any(g['allowed'] for g in gates[0]['records'])
            assert any(g['allowed'] for g in gates[-1]['records'])
            assert result['physical_success'] and not result['errors'] and not result['failure_reason']
            assert result['initial_negative_cause_verified'] and len(entries)==2
            old,new=by_phase['old'],by_phase['new']
            assert all(r['outcome']['status']=='valid' and not r.get('observed_after_loop') for r in (old,new))
            assert old['request']['context']['request_id']!=new['request']['context']['request_id']
            assert old['request']['context']['task_updates'][0]['id']!=new['request']['context']['task_updates'][0]['id']
            renew=next(t for t in transitions if t['event']=='renewed_report_issued')
            block=next(t for t in transitions if t['event']=='block_verified')
            assert renew['wall_time']-block['wall_time']>=5
            assert new['request']['context']['task_updates'][0]['time']>=block['wall_time']
            assert len(starts)==len(accepted)==1
            d=accepted[0]
            assert d['stage']=='renewed' and d['sample']['active_phase']=='new'
            assert d['wall_time']>=new['outcome']['completed_at'] and d['sim_time']==starts[0]['time']
            c=d['sample']['check']
            assert c['start_allowed'] and c['result']['physical_guard']['value']=='true'
            assert all(c['result'][dim]['value']=='true' for dim in ('permission','readiness'))
            assert d['sample']['base_allowed_probe']
            assert d['sample']['old_against_current']['reason']=='input_revision_changed'
            blocked=[r for r in samples if block['wall_time']<=r['check']['checked_at']<renew['wall_time']]
            assert blocked and all(not r['check']['start_allowed'] for r in blocked)
            cause=samples[block['sample_index']]
            window=[r for r in samples if r['event']=='block_window_check']
            assert window and window[-1]['check']['checked_at']-block['wall_time']>=5
            for row in window:
                check=row['check']
                if case=='withdrawal':
                    assert check.get('reason')=='input_revision_changed' and row['counterfactual']['result']['start_allowed']
                elif case=='expiry':
                    assert row['counterfactual']['result']['start_allowed']
                    assert check['result']['physical_guard']['value']=='true'
                    assert all(check['result'][dim]['value']=='unknown' and
                               set(check['result'][dim]['rejected_reports'].values())=={'stale_or_future_report'}
                               for dim in ('permission','readiness'))
                else:
                    assert check['result']['report_decision']=='proceed' and row['departure_completed']
                    assert check['snapshot']['robot_idle'] and check['snapshot']['resource_free']
                    assert row['work_distance_m']>0.2 and row['retreat_distance_m']<0.05
                    assert 'Docked(fetch1,work)' in check['result']['physical_guard']['missing_facts']
            if case=='withdrawal':
                update=result['intervention']
                assert update['changed_while_pending'] and update['wall_time']<old['outcome']['completed_at']
                assert cause['check']['reason']=='input_revision_changed' and cause['counterfactual']['result']['start_allowed']
            elif case=='expiry':
                age=old['outcome']['observed_at']-old['request']['context']['task_updates'][0]['time']
                assert age>120 and cause['counterfactual']['result']['start_allowed']
                assert all(cause['check']['result'][dim]['value']=='unknown' and
                           set(cause['check']['result'][dim]['rejected_reports'].values())=={'stale_or_future_report'}
                           for dim in ('permission','readiness'))
            else:
                change=result['intervention']
                assert change['departed_while_pending'] and change['wall_time']<old['outcome']['completed_at']
                assert cause['departure_completed'] and cause['work_distance_m']>0.2
                assert cause['check']['result']['report_decision']=='proceed'
                assert 'Docked(fetch1,work)' in cause['check']['result']['physical_guard']['missing_facts']
                for action in ('RetreatPending(fetch1)','ReturnToWork(fetch1)'):
                    assert len([e for e in events if e['event']=='success' and e['action']==action])==1
                returned=next(r for r in samples if r['event']=='return_completed')
                assert returned['return_completed'] and returned['work_distance_m']<0.05
                assert not returned['old_against_current']['start_allowed']
                assert new['request']['submitted_sim_time']>=returned['check']['sim_time']
                assert 'pending_retreat1' in result['completed_skills'] and 'return_work1' in result['completed_skills']
                bt=json.loads((p/'bt_trace.json').read_text())
                assert all(any(r['permissions'].get('fetch1')==a for r in bt)
                           for a in ('RetreatPending(fetch1)','ReturnToWork(fetch1)'))
                assert d['sample']['return_completed']
            success_events=[e['action'] for e in events if e['event']=='success']
            assert len(success_events)==(9 if case=='physical_departure' else 7)
            assert success_events==[a['name'] for a in result['metrics']['completed_actions']]
            assert result['qpos_readonly'] and result['qvel_readonly'] and result['metrics']['max_forbidden_penetration_m']==0
        with np.load(p/'trajectory.npz') as trace:
            for r in entries:
                assert np.any((trace['time']>r['request']['submitted_sim_time']) & (trace['time']<=r['outcome']['observed_sim_time']))
        reports.append({'case':case,'recovery_success':result['recovery_success'],'physical_success':result['physical_success'],
                        'model_attempts':len(entries),'errors':result['errors'],
                        'requests':[{'phase':r['phase'],'status':r['outcome']['status'],'reason':r['outcome'].get('reason'),
                                     'api_seconds':r['outcome']['completed_at']-r['request']['submitted_at'],
                                     'simulation_advanced_seconds':r['outcome']['observed_sim_time']-r['request']['submitted_sim_time']}
                                    for r in entries], 'unload_start_count':len(starts)})
    assert attempt_count==summary['model_attempts']<=6
    assert summary['all_recoveries_passed']==all(r['recovery_success'] for r in reports)
    return {'audit':'passed','model_attempts':attempt_count,'recoveries':reports,
            'all_recoveries_passed':summary['all_recoveries_passed'],'sources_history_unchanged':True,
            'limits':protocol['limits']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    target=Path(args.output).resolve()
    assert target.parent==Path(args.run).resolve() and not target.exists()
    result=audit(args.run)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
