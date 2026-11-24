"""Audit saved report-policy decisions and physical handoff evidence without API calls."""
from pathlib import Path
import argparse
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.run_neuro import hashes
from tasks.fetch_go2_delivery.report_policy import decide_reports, TrustPolicy, semantic_input, ACTION
from tasks.fetch_go2_delivery.run_heldout import digest


def audit_run(path):
    path = Path(path).resolve()
    result = json.loads((path / 'result.json').read_text())
    assert result['source_groups_sha256'] == hashes()
    assert result['success'] and not result['degraded'] and result['sources_unchanged_during_run']
    assert result['runtime_qpos_readonly'] and result['runtime_qvel_readonly']
    assert result['metrics']['object_welds'] == 0 and result['metrics']['max_forbidden_penetration_m'] == 0
    assert set(result['goal']) <= set(result['final']) and result['goal_stable_seconds'] >= 1
    for name, sha in result['evidence_sha256'].items():
        assert digest(path / name) == sha, name
    assert digest(path / 'scene.xml') == result['model_xml_sha256']
    task = json.loads((path / 'task_updates.json').read_text())
    assert task == result['task_update_validation'] and not task['violations']
    assert not task['physical_perturbation']
    events = json.loads((path / 'events.json').read_text())
    starts = [e for e in events if e.get('event') == 'start']
    ends = [e for e in events if e.get('event') == 'success']
    assert len(starts) == len(ends) == len(result['completed_skills']) == 7
    unload = next(e for e in starts if e['action'] == ACTION)
    assert unload['time'] >= task['released_at']
    if not task['ready_initially']:
        assert abs(task['released_at'] - task['started_at'] - 300) < .021
    trace = json.loads((path / 'intent_trace.json').read_text())
    sequence = []
    first_input = None
    requests = {r['context']['request_id']: r['context'] for r in trace if r['event'] == 'request'}
    responses = [r for r in trace if r['event'] == 'response']
    if result['mode'] == 'report':
        assert result['status'] == 'REPORT_POLICY_PHYSICS_VALIDATED'
        assert result['model_adaptation_validation']['model_verification_validated']
        assert result['input_modality'] == 'text' and result['image_requests_accepted'] == 0
        policy = TrustPolicy(**{**result['trust_policy'],
                                'trusted_speakers': tuple(result['trust_policy']['trusted_speakers'])})
        queries = {q['request_id']: q for q in task['queries']}
        assert responses and result['valid_model_responses']['fetch1'] == len(responses)
        assert all(result['valid_model_responses'][r] == 0 for r in ('fetch0', 'go2'))
        for record in responses:
            decision = record['decision']
            context = requests[decision['request_id']]
            metrics = record['metrics']
            assert decision['robot'] == 'fetch1' and decision['action'] == ACTION
            visible = [m for m in task['events'] if m['time'] <= context['time']]
            assert visible == context['task_updates']
            assert context['task_revision'] == visible[-1]['revision']
            current = [m for m in task['events'] if m['time'] <= record['time']][-1]
            assert current['revision'] == context['task_revision']
            assert context['time'] <= record['time']
            assert not metrics['image_input_accepted'] and metrics['request_sent']
            assert metrics['semantic_input'] == semantic_input(context)
            extraction = metrics['report_interpretation']
            replay, reliance = decide_reports(context, extraction, policy)
            assert replay.to_dict() == decision
            assert json.loads(json.dumps(reliance)) == metrics['reliance']
            if context['task_revision'] == 1:
                assert replay.decision == 'ask' and replay.estimates[0]['value'] == 'unknown'
                query = queries[decision['request_id']]
                assert query['peer'] == 'go2' and query['time'] == record['time']
                assert any(m['in_reply_to'] == decision['request_id'] and m['time'] >= query['due'] for m in task['events'])
            sequence.append({'time': record['time'], 'decision': replay.decision,
                             'value': replay.estimates[0]['value'], 'evidence_ids': replay.estimates[0]['evidence_ids'],
                             'api_seconds': metrics['wall_seconds'], 'claims': extraction['claims']})
        permissions = [r for r in trace if r['event'] == 'report_permission_confirmed']
        assert permissions
        authorization = next(r for r in permissions if r['time'] == unload['time'] and r['action'] == ACTION)
        response = next(r for r in responses if r['decision']['request_id'] == authorization['request_id'])
        current = [m for m in task['events'] if m['time'] <= authorization['time']]
        assert authorization['context']['task_updates'] == current
        assert authorization['context']['time'] == unload['time']
        replay, reliance = decide_reports(authorization['context'], response['metrics']['report_interpretation'], policy)
        assert replay.decision == 'proceed' and replay.to_dict() == authorization['decision']
        assert json.loads(json.dumps(reliance)) == authorization['reliance']
        assert response['time'] <= authorization['time']
        first_input = responses[0]['metrics']['semantic_input']
    else:
        assert result['mode'] == 'rule' and result['status'] == 'RULE_PHYSICS_VALIDATED'
        assert result['model_calls'] == 0 and not responses
        sequence = [r for r in trace if r['event'] == 'rule_decision']
    expected = ['ask', 'proceed'] if task['ready_initially'] else ['ask', 'wait', 'proceed']
    assert [r['decision'] for r in sequence] == expected
    assert sequence[-1]['time'] <= unload['time']
    return {'path': path, 'result': result, 'task': task, 'sequence': sequence,
            'first_input': first_input, 'unload_start': unload['time'],
            'api_errors': sum(r['event'] in ('request_retry', 'model_error') for r in trace)}


def audit(paths):
    runs = [audit_run(p) for p in paths]
    indexed = {(r['result']['mode'], r['task']['ready_initially']): r for r in runs}
    assert set(indexed) == {('report', True), ('report', False), ('rule', True), ('rule', False)}
    reference = runs[0]
    trigger = reference['task']['started_at']
    with np.load(reference['path'] / 'trajectory.npz') as values:
        prefix = {k: values[k][values['time'] <= trigger] for k in ('time', 'qpos', 'qvel')}
    for run in runs:
        assert run['result']['source_groups_sha256'] == reference['result']['source_groups_sha256']
        assert run['result']['model_xml_sha256'] == reference['result']['model_xml_sha256']
        assert run['task']['started_at'] == trigger
        for name in ('action_models.json', 'fetch0.bt', 'fetch1.bt', 'go2.bt'):
            assert (run['path'] / name).read_bytes() == (reference['path'] / name).read_bytes()
        with np.load(run['path'] / 'trajectory.npz') as values:
            for k in prefix:
                assert np.array_equal(prefix[k], values[k][values['time'] <= trigger])
    assert indexed[('report', True)]['first_input'] == indexed[('report', False)]['first_input']
    return {'audit': 'passed', 'phase': 'development_report_policy_physical_loop',
            'same_sources_scene_actions_and_generated_trees': True,
            'identical_pre_trigger_snapshots': len(prefix['time']),
            'identical_initial_semantic_inputs_for_ready_pending': True,
            'permission_rechecked_at_actual_physical_unload_start': True,
            'rows': [{'mode': r['result']['mode'], 'ready_initially': r['task']['ready_initially'],
                      'status': r['result']['status'], 'sim_seconds': r['result']['sim_time'],
                      'wall_seconds': r['result']['wall_seconds'], 'model_calls': r['result']['model_calls'],
                      'valid_model_responses': r['result']['valid_model_responses'],
                      'api_errors': r['api_errors'], 'sequence': r['sequence'],
                      'unload_start': r['unload_start']} for r in runs],
            'limitations': reference['result']['limitations']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', nargs=4)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = audit(args.runs)
    output = Path(args.output).resolve()
    assert output.is_relative_to((ROOT / 'outputs/reorganized').resolve())
    with output.open('x') as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
