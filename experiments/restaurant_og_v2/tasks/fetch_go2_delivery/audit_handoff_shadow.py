"""Paired physical trace and non-authorizing shadow audit, no execution or API calls."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import PhysicalSnapshot, REQUIRED_FACTS, authorize_handoff_start
from tasks.fetch_go2_delivery.run_heldout import digest
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze


def audit(path):
    import numpy as np
    path = Path(path).resolve()
    protocol = json.loads((path / 'protocol.json').read_text())
    summary = json.loads((path / 'summary.json').read_text())
    assert protocol['sources'] == {name: digest(WORKSPACE / name) for name in protocol['sources']}
    assert digest(Path(protocol['frozen_holdout_path'])) == protocol['frozen_holdout_sha256']
    assert digest(Path(protocol['cached_source_path'])) == protocol['cached_source_sha256']
    check_freeze(json.loads(Path(protocol['frozen_holdout_path']).read_text()))
    assert not protocol['shadow_authorizes_or_vetoes_actions'] and protocol['new_model_calls'] == 0
    assert protocol['new_physical_rollouts'] == 2 and summary['new_physical_rollouts'] == 2
    assert not protocol['execution_interface']['vision_localization']
    results = {}
    for name in ('baseline', 'shadow'):
        directory = path / name
        assert digest(directory / 'result.json') == summary['results_sha256'][name]
        result = json.loads((directory / 'result.json').read_text())
        assert result['success'] and not result['failure_reason'] and not result['observer_errors']
        assert result['completed_skills'] == ['load', 'nav0', 'nav1', 'retreat0', 'retreat1', 'unload', 'walk']
        assert result['model_calls'] == 0 and not result['shadow_controls_execution']
        assert result['qpos_readonly'] and result['qvel_readonly']
        for filename, expected in result['evidence_sha256'].items():
            assert digest(directory / filename) == expected
        calls = json.loads((directory / 'skill_calls.json').read_text())
        events = json.loads((directory / 'events.json').read_text())
        assert all(c['accepted'] and 'observer_error' not in c for c in calls)
        assert len(calls) == 7
        assert [(c['time'], c['request']['name']) for c in calls] == [
            (e['time'], e['action']) for e in events if e['event'] == 'start']
        nav = [e for e in events if e['event'] == 'navigation_plan']
        assert len(nav) == 5 and all(e['audit']['segments_free'] for e in nav)
        results[name] = result
    for name in ('events.json', 'bt_trace.json', 'intent_trace.json', 'scenario.json', 'skill_calls.json'):
        assert json.loads((path / 'baseline' / name).read_text()) == json.loads((path / 'shadow' / name).read_text())
    with np.load(path / 'baseline/trajectory.npz') as a, np.load(path / 'shadow/trajectory.npz') as b:
        assert set(a.files) == set(b.files) == {'time', 'qpos', 'qvel', 'ctrl'}
        for key in a.files:
            assert a[key].dtype == b[key].dtype and a[key].shape == b[key].shape
            assert a[key].tobytes() == b[key].tobytes(), 'Shadow changed saved physical snapshot bytes: ' + key
        snapshots = len(a['time'])
    records = json.loads((path / 'shadow/shadow_trace.json').read_text())
    assert not json.loads((path / 'baseline/shadow_trace.json').read_text())
    assert len(records) == results['shadow']['shadow_samples'] == results['shadow']['observer_mutation_checks']
    phases = {}
    before_start = []
    for r in records:
        assert not r['controls_execution'] and r['clock'] == 'simulation'
        phases.setdefault(r['schedule_phase'], []).append(r)
        ctx, packet = r['context'], r['packet_input']
        reason = None
        if ctx.get('robot') != 'fetch1' or ctx.get('candidate', {}).get('name') != 'Unload(fetch1,parcel,goal)':
            reason = 'wrong_target_action'
        elif packet is None:
            reason = 'report_request_pending_or_unavailable'
        elif packet['clock'] != r['clock']:
            reason = 'clock_domain_mismatch'
        elif packet['received_at'] > r['time']:
            reason = 'report_request_pending'
        else:
            keys = ('request_id', 'robot', 'candidate', 'task_updates', 'peers')
            if {k: ctx[k] for k in keys} != {k: packet['context'][k] for k in keys}:
                reason = 'report_input_or_revision_changed'
        if reason is not None:
            assert r['status'] == 'unavailable' and r['reason'] == reason
        else:
            assert r['status'] == 'evaluated'
            assert packet['submitted_at'] <= packet['received_at'] <= r['time']
        if r['status'] == 'evaluated':
            s = r['snapshot']
            snapshot = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
            replay = authorize_handoff_start(r['context'], r['extraction'], snapshot, now=r['time'])
            assert r['result'] == json.loads(json.dumps(replay))
            assert r['would_start'] == replay['start_allowed'] and r['decision'] == replay['decision']
        else:
            assert r['status'] in ('invalid', 'unavailable') and r['decision'] == 'hold' and not r['would_start']
        if r['event'] == 'before_unload_dispatch':
            before_start.append(r)
    required = {'delayed_pending': 'hold', 'delayed_expired': 'ask', 'fresh': 'proceed',
                'revision_changed': 'hold', 'withdrawn': 'wait', 'request_unavailable': 'hold', 'restored': 'proceed'}
    for phase, decision in required.items():
        assert phase in phases and any(r['decision'] == decision for r in phases[phase])
    assert all(not r['would_start'] for phase in ('delayed_pending', 'delayed_expired', 'revision_changed',
                                                'withdrawn', 'request_unavailable') for r in phases[phase])
    assert len(before_start) == 1
    dispatch = before_start[0]
    assert dispatch['would_start'] and dispatch['result']['physical_guard']['value'] == 'true'
    assert REQUIRED_FACTS <= set(dispatch['snapshot']['facts'])
    start = next(e for e in json.loads((path / 'shadow/events.json').read_text())
                 if e['event'] == 'start' and e['action'] == 'Unload(fetch1,parcel,goal)')
    assert dispatch['time'] == start['time']
    assert any(r['result']['physical_guard']['value'] == 'false' and r['decision'] == 'hold'
               for r in records if r['status'] == 'evaluated')
    return {'audit': 'passed', 'both_physical_rollouts_successful': True,
            'identical_physical_snapshots': snapshots,
            'qpos_qvel_ctrl_and_time_bitwise_identical': True, 'bt_events_and_skill_calls_identical': True,
            'shadow_samples_verified': len(records), 'observer_mutation_checks_passed': len(records),
            'lifecycle_phases': {phase: {'n': len(rs), 'decisions': sorted({r['decision'] for r in rs})}
                                 for phase, rs in phases.items()},
            'unload_dispatch_sim_time': dispatch['time'], 'new_model_calls': 0, 'new_physical_rollouts': 2,
            'execution_source': 'local job API; MuJoCo state localization, configured targets, static paths',
            'visual_localization_implemented': False, 'shadow_controls_execution': False,
            'limitations': protocol['limits']}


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
