"""Frozen dual-dimension synthetic holdout; one attempt per case, shared backend."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import argparse
import json
import math
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import ACTION, DIMENSIONS, TrustPolicy, decide_handoff, semantic_input
from tasks.fetch_go2_delivery.handoff_frontends import HANDOFF_PROMPT, HandoffReportClient, rule_extract
from tasks.fetch_go2_delivery.run_handoff_diagnostic import aggregate, replays, score
from tasks.fetch_go2_delivery.audit_handoff_diagnostic import audit as development_audit
from tasks.fetch_go2_delivery.audit_report_heldout import audit as historical_audit
from tasks.fetch_go2_delivery.run_heldout import digest
from tasks.fetch_go2_delivery.intent_client import IntentError

FAMILIES = ('paraphrase', 'reference', 'correction_conflict')
DEVELOPMENT = ROOT / 'outputs/reorganized/handoff_contract_diagnostic_20261112_01'
HISTORY = ROOT / 'outputs/reorganized/report_new_heldout_hy4_20261112_01'
LIMITS = ['12 synthetic agent-authored/reviewed cases; no human or external validation.',
          'Common backend isolates frontend differences only relative to these fixed adapted rules.',
          'Model extraction plus trusted reports is not world truth or a safety proof.',
          'Physical replays use synthetic snapshots; no new MuJoCo execution or continuous monitoring.',
          'Both reported permission and readiness are required by design, not a universal finding.',
          'All failed calls count in the denominator; no post-result retries or tuning.']


def normalized(value):
    return json.loads(json.dumps(value))


def validate_suite(suite):
    if not isinstance(suite, dict) or set(suite) != {'version', 'authorship', 'cases'}:
        raise ValueError('Invalid suite envelope')
    cases = suite['cases']
    assert isinstance(cases, list) and len(cases) == 12
    assert [c['id'] for c in cases] == [f'u{i:02d}' for i in range(1, 13)]
    for case in cases:
        assert set(case) == {'id', 'family', 'messages', 'oracle'} and case['family'] in FAMILIES
        messages, oracle = case['messages'], case['oracle']
        assert 1 <= len(messages) <= 4
        ids = {m['id'] for m in messages}
        assert len(ids) == len(messages)
        for m in messages:
            assert set(m) == {'id', 'time', 'speaker', 'message'}
            assert isinstance(m['id'], str) and m['id']
            assert m['speaker'] in ('go2', 'fetch0')
            assert type(m['time']) in (int, float) and math.isfinite(m['time']) and 0 <= m['time'] <= 160
            assert isinstance(m['message'], str) and 0 < len(m['message']) <= 1500
        assert set(oracle) == {'permission', 'readiness', 'report_decision', 'support_sets', 'rationale'}
        assert all(oracle[d] in ('true', 'false', 'unknown') for d in DIMENSIONS)
        expected = 'wait' if any(oracle[d] == 'false' for d in DIMENSIONS) else (
            'proceed' if all(oracle[d] == 'true' for d in DIMENSIONS) else 'ask')
        assert oracle['report_decision'] == expected
        assert set(oracle['support_sets']) == set(DIMENSIONS)
        for d in DIMENSIONS:
            groups = oracle['support_sets'][d]
            assert isinstance(groups, list)
            assert oracle[d] == 'unknown' or groups
            assert all(isinstance(g, list) and g and len(set(g)) == len(g) and set(g) <= ids for g in groups)
        assert isinstance(oracle['rationale'], str) and oracle['rationale']
    assert Counter(c['family'] for c in cases) == Counter({f: 4 for f in FAMILIES})
    assert Counter(c['oracle']['report_decision'] for c in cases) == Counter({'proceed': 4, 'wait': 4, 'ask': 4})


def make_context(case):
    return {'request_id': 'handoff-heldout-' + case['id'], 'robot': 'fetch1', 'time': 160.0,
            'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'],
            'task_updates': [{**m, 'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}
                             for m in case['messages']]}


def evaluate(result, oracle):
    base = score(result, oracle)
    return {**base, **{d + '_correct': result.get(d, {}).get('value') == oracle[d] for d in DIMENSIONS},
            'unnecessary_query': result.get('report_decision') == 'ask' and oracle['report_decision'] != 'ask'}


def summarize(rows, cases):
    output = aggregate(rows)
    by_id = {c['id']: c for c in cases}
    for method, summary in output.items():
        selected = [r for r in rows if r['method'] == method]
        assert len(selected) == 12
        for key in ('permission_correct', 'readiness_correct', 'unnecessary_query'):
            summary[key] = sum(r['score'][key] for r in selected)
        summary['by_family'] = {f: {'n': 4, 'joint_correct': sum(
            r['score']['joint_correct'] for r in selected if by_id[r['case_id']]['family'] == f)} for f in FAMILIES}
    return output


def check_freeze(freeze):
    assert freeze['phase'] == 'before_new_handoff_suite_authoring'
    for group in ('files', 'historical_artifacts'):
        assert freeze[group] == {name: digest(WORKSPACE / name) for name in freeze[group]}
    assert freeze['prompt'] == HANDOFF_PROMPT and freeze['trust_policy'] == normalized(asdict(TrustPolicy()))
    assert freeze['max_calls'] == 12 and freeze['retries'] == 0 and freeze['workers'] == 1
    assert freeze['http_timeout_seconds'] == 180 and freeze['families'] == list(FAMILIES)


def run(suite_path, freeze_path, review_path, output):
    suite_path, freeze_path, review_path, output = map(Path, (suite_path, freeze_path, review_path, output))
    if not output.resolve().is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    freeze = json.loads(freeze_path.read_text())
    check_freeze(freeze)
    historical_audit(HISTORY)
    development_audit(DEVELOPMENT)
    suite = json.loads(suite_path.read_text())
    validate_suite(suite)
    review = json.loads(review_path.read_text())
    assert review['suite_sha256'] == digest(suite_path) and review['approved'] and review['frozen_before_authoring']
    client = HandoffReportClient(timeout=180)
    assert client.model == freeze['model']
    contexts = [make_context(c) for c in suite['cases']]
    minimal = [semantic_input(c) for c in contexts]
    output.mkdir(parents=True, exist_ok=False)
    for name, value in (('inputs.json', contexts), ('semantic_inputs.json', minimal)):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    manifest = {'phase': 'new_dual_dimension_synthetic_holdout', 'freeze_path': str(freeze_path.resolve()),
                'suite_path': str(suite_path.resolve()), 'review_path': str(review_path.resolve()),
                'freeze_sha256': digest(freeze_path), 'suite_sha256': digest(suite_path),
                'review_sha256': digest(review_path), 'inputs_sha256': digest(output / 'inputs.json'),
                'semantic_inputs_sha256': digest(output / 'semantic_inputs.json'),
                'case_ids': [c['id'] for c in suite['cases']], 'max_calls': 12, 'retries': 0,
                'workers': 1, 'input_modality': 'text', 'model': client.model, 'oracle_sent': False,
                'trust_time_and_physical_state_sent': False, 'common_backend': 'handoff_contract',
                'new_physical_rollouts': 0, 'no_post_result_tuning': True}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    rows = []
    started = time.monotonic()
    with (output / 'responses.jsonl').open('x') as stream, (output / 'attempts.jsonl').open('x') as attempts:
        for method in ('template', 'lexical', 'model'):
            for case, context, visible in zip(suite['cases'], contexts, minimal):
                row = {'case_id': case['id'], 'method': method}
                stage = 'extraction'
                call_started = time.monotonic()
                if method == 'model':
                    attempts.write(json.dumps({'case_id': case['id'], 'attempt': 1, 'event': 'attempt_started'}) + '\n')
                    attempts.flush()
                    os.fsync(attempts.fileno())
                try:
                    extraction, metrics = client.extract(context, visible) if method == 'model' else (
                        rule_extract(visible, method), {'request_sent': False, 'semantic_input': visible})
                    row.update(extraction=extraction, metrics=metrics)
                    stage = 'policy'
                    result = decide_handoff(context, extraction)
                    row.update(status='valid', result=result, score=evaluate(result, case['oracle']))
                except IntentError as exc:
                    row.update(status='error', reason=str(exc), stage=stage, score=evaluate({}, case['oracle']))
                except Exception as exc:
                    row.update(status='error', reason=type(exc).__name__, stage=stage, score=evaluate({}, case['oracle']))
                row['wall_seconds'] = time.monotonic() - call_started
                rows.append(row)
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
                stream.flush()
                os.fsync(stream.fileno())
                print(json.dumps({'case_id': case['id'], 'method': method, 'status': row['status'],
                                  'decision': row.get('result', {}).get('report_decision'), 'reason': row.get('reason')}), flush=True)
    replay_suite = [{**c, 'context': context} for c, context in zip(suite['cases'], contexts)]
    interventions = replays(rows, replay_suite)
    check_freeze(freeze)
    assert digest(suite_path) == manifest['suite_sha256'] and digest(review_path) == manifest['review_sha256']
    assert digest(freeze_path) == manifest['freeze_sha256']
    for name, value in (('results.json', rows), ('interventions.json', interventions)):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    summary = {'phase': manifest['phase'], 'summary': summarize(rows, suite['cases']),
               'model_attempts': 12, 'wall_seconds': time.monotonic() - started,
               'replay_count': len(interventions), 'frozen_sources_and_history_unchanged': True,
               'new_physical_rollouts': 0, 'artifact_sha256': {name: digest(output / name) for name in
                    ('results.json', 'responses.jsonl', 'attempts.jsonl', 'interventions.json')}, 'limitations': LIMITS}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('suite', 'freeze', 'review', 'output'):
        parser.add_argument('--' + flag, required=True)
    args = parser.parse_args()
    run(args.suite, args.freeze, args.review, args.output)
