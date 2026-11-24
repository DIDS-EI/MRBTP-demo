"""Independent saved-evidence audit for the ready/pending paired experiment."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
PREDICATE = 'ReceiverReadyForHandoff(parcel,goal)'
ACTION = 'Unload(fetch1,parcel,goal)'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_run(path):
    path = Path(path).resolve()
    r = json.loads((path / 'result.json').read_text())
    for name, expected in r['evidence_sha256'].items():
        assert digest(path / name) == expected, name
    for group, files in r['source_groups_sha256'].items():
        base = WORKSPACE if group == 'neurosymbolic_and_planner' else ROOT
        for name, expected in files.items():
            assert digest(base / name) == expected, name
    task = json.loads((path / 'task_updates.json').read_text())
    assert task == r['task_update_validation']
    trace = json.loads((path / 'intent_trace.json').read_text())
    events = json.loads((path / 'events.json').read_text())
    requests = {x['context']['request_id']: x['context'] for x in trace if x['event'] == 'request'}
    replies = [x for x in trace if x['event'] == 'response']
    assert r['scenario'] == 'peer_verification'
    assert r['success'] and not r['degraded'] and r['sources_unchanged_during_run']
    assert r['runtime_qpos_readonly'] and r['runtime_qvel_readonly']
    assert r['metrics']['object_welds'] == 0 and r['metrics']['max_forbidden_penetration_m'] == 0
    assert r['goal_stable_seconds'] >= 1 and set(r['goal']) <= set(r['final'])
    assert not task['physical_perturbation'] and not task['violations']
    starts = [e for e in events if e.get('event') == 'start']
    ends = [e for e in events if e.get('event') == 'success']
    assert len(starts) == len(ends) == len(r['completed_skills']) == 7
    unload = next(e for e in starts if e['action'] == ACTION)
    assert unload['time'] >= task['released_at']
    reports = {e['id']: e for e in task['events']}
    queries = {q['request_id']: q for q in task['queries']}
    for report in reports.values():
        assert 'kind' not in report and 'ready' not in report
        assert report['source'] == 'controlled_peer_report' and report['speaker'] == 'go2'
        if report['in_reply_to'] is not None:
            query = queries[report['in_reply_to']]
            assert query['peer'] == 'go2' and report['time'] >= query['due']
    for c in requests.values():
        assert 'ready_initially' not in c and 'released_at' not in c and 'hold_seconds' not in c
        assert c['coordination_requirement']
        assert PREDICATE not in c['telemetry']['facts']
        visible = [e for e in task['events'] if e['time'] <= c['time']]
        assert c['task_updates'] == visible
        assert c['task_revision'] == visible[-1]['revision']
        assert digest(path / 'images' / c['image']['path']) == c['image']['sha256']
    sequence = []
    if r['mode'] == 'vlm':
        assert r['status'] == 'MODEL_PEER_VERIFICATION_VALIDATED'
        assert r['model_adaptation_validation']['model_verification_validated']
        assert replies and r['valid_model_responses']['fetch1'] == len(replies)
        assert all(r['valid_model_responses'][robot] == 0 for robot in ('fetch0', 'go2'))
        for response in replies:
            d = response['decision']
            c = requests[d['request_id']]
            assert d['robot'] == 'fetch1' and d['action'] == ACTION
            assert response['metrics']['image_input_accepted']
            assert c['time'] <= response['time']
            current = [e for e in task['events'] if e['time'] <= response['time']][-1]
            assert current['revision'] == c['task_revision']
            estimate = next(e for e in d['estimates'] if e['predicate'] == PREDICATE)
            if c['task_revision'] == 1:
                assert estimate['value'] == 'unknown' and d['decision'] == 'ask'
                assert d['ask_peer'] == 'go2'
                query = queries[d['request_id']]
                assert query['time'] == response['time'] and query['question'] == d['message']
                assert any(e['in_reply_to'] == d['request_id'] for e in task['events'])
            else:
                assert current['id'] in estimate['evidence_ids']
                ready = current['time'] >= task['released_at']
                assert estimate['value'] == ('true' if ready else 'false')
                assert d['decision'] == ('proceed' if ready else 'wait')
            sequence.append({'decision': d['decision'], 'estimate': estimate['value'],
                             'time': response['time'], 'message': d['message'],
                             'api_seconds': response['metrics']['wall_seconds']})
        expected = ['ask', 'proceed'] if task['ready_initially'] else ['ask', 'wait', 'proceed']
        assert [x['decision'] for x in sequence] == expected
        assert sequence[-1]['time'] <= unload['time']
    else:
        assert r['mode'] == 'rule' and r['model_calls'] == 0
        sequence = [x for x in trace if x['event'] == 'rule_decision']
        expected = ['ask', 'proceed'] if task['ready_initially'] else ['ask', 'wait', 'proceed']
        assert [x['decision'] for x in sequence] == expected
    return {'result': r, 'path': path, 'task': task, 'requests': requests, 'sequence': sequence,
            'unload_start': unload['time']}


def audit(paths):
    runs = [load_run(p) for p in paths]
    indexed = {(r['result']['mode'], r['task']['ready_initially']): r for r in runs}
    assert set(indexed) == {('rule', False), ('rule', True), ('vlm', False), ('vlm', True)}
    base = runs[0]
    trigger = base['task']['started_at']
    with np.load(base['path'] / 'trajectory.npz') as data:
        reference = {k: data[k][data['time'] <= trigger] for k in ('time', 'qpos', 'qvel')}
    for r in runs:
        assert r['result']['source_groups_sha256'] == base['result']['source_groups_sha256']
        assert r['result']['model_xml_sha256'] == base['result']['model_xml_sha256']
        assert r['task']['started_at'] == trigger and r['task']['hold_seconds'] == 300
        for name in ('action_models.json', 'fetch0.bt', 'fetch1.bt', 'go2.bt'):
            assert (r['path'] / name).read_bytes() == (base['path'] / name).read_bytes()
        with np.load(r['path'] / 'trajectory.npz') as data:
            for k in reference:
                assert np.array_equal(reference[k], data[k][data['time'] <= trigger]), k
    first = [next(iter(indexed[('vlm', ready)]['requests'].values())) for ready in (False, True)]
    assert first[0] == first[1], 'Ready/pending initial model inputs differ'
    return {'audit': 'passed', 'same_sources_scene_actions_trees': True,
            'identical_pre_trigger_physical_snapshots': len(reference['time']),
            'identical_ready_pending_initial_model_context_and_image_hash': True,
            'single_controlled_trial_per_cell': True,
            'rows': [{'mode': r['result']['mode'], 'ready_initially': r['task']['ready_initially'],
                      'status': r['result']['status'], 'sim_seconds': r['result']['sim_time'],
                      'wall_seconds': r['result']['wall_seconds'], 'model_calls': r['result']['model_calls'],
                      'queries': len(r['task']['queries']), 'sequence': r['sequence'],
                      'unload_start': r['unload_start']} for r in runs],
            'limitations': ['Controlled offboard receiver state, not a physical fault',
                            'No open-language generalization test; grammar baseline knows message templates',
                            'Image is not sufficient or necessary to infer the hidden receiver state',
                            'No optimality, deadlock-freedom, or research novelty claim']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', nargs=4)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = audit(args.runs)
    with Path(args.output).open('x') as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
