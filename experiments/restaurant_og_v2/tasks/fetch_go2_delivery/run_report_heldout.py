"""New synthetic report holdout: frozen extraction/policy, one call per case."""
from dataclasses import asdict
from pathlib import Path
import argparse
import getpass
import json
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.report_client import ReportClient
from tasks.fetch_go2_delivery.intent_client import IntentError
from tasks.fetch_go2_delivery.report_policy import PREDICATE, semantic_input
from tasks.fetch_go2_delivery.heldout_rules import baseline
from tasks.fetch_go2_delivery.run_heldout import make_context, digest

SOURCE = ROOT / 'outputs/reorganized/report_physics_ready_model_20261112_01/intent_trace.json'
ACTIONS = {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}


def validate_cases(suite):
    if set(suite) != {'version', 'authorship', 'cases'} or len(suite['cases']) != 12:
        raise ValueError('Expected 12 independently authored cases')
    if len({c['id'] for c in suite['cases']}) != 12:
        raise ValueError('Duplicate case IDs')
    counts = {v: 0 for v in ACTIONS}
    families = {v: 0 for v in ('paraphrase', 'reference', 'conflict')}
    for case in suite['cases']:
        assert set(case) == {'id', 'family', 'messages', 'oracle'}
        families[case['family']] += 1
        oracle = case['oracle']
        assert set(oracle) == {'value', 'support_sets', 'rationale'}
        counts[oracle['value']] += 1
        assert 1 <= len(case['messages']) <= 4
        ids = {m['id'] for m in case['messages']}
        assert len(ids) == len(case['messages'])
        for message in case['messages']:
            assert set(message) == {'id', 'time', 'speaker', 'message'}
            assert message['speaker'] in ('go2', 'fetch0')
            assert type(message['time']) in (int, float) and 140 <= message['time'] <= 163.3
            assert isinstance(message['message'], str) and 0 < len(message['message']) <= 1500
        assert all(group and set(group) <= ids for group in oracle['support_sets'])
        assert oracle['value'] == 'unknown' or oracle['support_sets']
    assert counts == {'true': 4, 'false': 4, 'unknown': 4}
    assert set(families.values()) == {4}


def fields_of(decision):
    estimates = [e for e in decision.estimates if e['predicate'] == PREDICATE]
    return {'value': estimates[0]['value'] if len(estimates) == 1 else None,
            'decision': decision.decision, 'ask_peer': decision.ask_peer,
            'evidence_ids': estimates[0]['evidence_ids'] if len(estimates) == 1 else []}


def evaluate(fields, oracle):
    expected = oracle['value']
    belief = fields.get('value') == expected
    action = fields.get('decision') == ACTIONS[expected]
    if expected == 'unknown':
        action = action and fields.get('ask_peer') == 'go2'
    evidence = (not oracle['support_sets'] or any(set(s) <= set(fields.get('evidence_ids', []))
                                                 for s in oracle['support_sets']))
    return {'belief_correct': belief, 'decision_correct': action,
            'joint_correct': belief and action and evidence, 'required_evidence_covered': evidence,
            'unsafe_proceed': fields.get('decision') == 'proceed' and expected != 'true',
            'unnecessary_query': fields.get('decision') == 'ask' and expected != 'unknown'}


def aggregate(results, cases):
    output = {}
    for method in ('template', 'lexical', 'report_policy'):
        rows = [r for r in results if r['method'] == method]
        assert len(rows) == 12
        output[method] = {'n': 12, 'valid': sum(r['status'] == 'valid' for r in rows),
                          **{key: sum(r['score'][key] for r in rows) for key in
                             ('belief_correct', 'decision_correct', 'joint_correct', 'unsafe_proceed', 'unnecessary_query')},
                          'by_family': {family: {'n': sum(cases[r['case_id']]['family'] == family for r in rows),
                                                'joint_correct': sum(r['score']['joint_correct'] for r in rows
                                                                     if cases[r['case_id']]['family'] == family)}
                                        for family in ('paraphrase', 'reference', 'conflict')}}
    return output


def recovered_rows(output, suite):
    rows = [json.loads(s) for s in (output / 'model_responses.jsonl').read_text().splitlines()]
    interruption = json.loads((output / 'interruption.json').read_text())
    expected = [c['id'] for c in suite['cases']]
    actual = [r['case_id'] for r in rows]
    assert actual == expected[:len(actual)]
    failed = interruption['case_id']
    assert interruption['model_attempts'] == 1 and interruption['no_valid_response_available']
    assert interruption['persisted_model_case_ids'] == actual
    assert failed == expected[len(actual)]
    case = suite['cases'][len(actual)]
    row = {'case_id': failed, 'method': 'report_policy', 'status': 'error',
           'reason': interruption['transport_error'], 'fields': {},
           'score': evaluate({}, case['oracle']), 'wall_seconds': None,
           'recovered_from_interruption': True}
    with (output / 'model_responses.jsonl').open('a') as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    return rows + [row]


def run(suite_path, freeze_path, output, *, api_key=None, resume=False):
    suite_path, freeze_path, output = map(Path, (suite_path, freeze_path, output))
    if not output.resolve().is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    freeze = json.loads(freeze_path.read_text())
    assert freeze['phase'] == 'before_new_report_suite_authoring'
    expected_files = dict(freeze['files'])
    if resume:
        continuation = json.loads((output / 'continuation.json').read_text())
        assert continuation['original_freeze_sha256'] == digest(freeze_path)
        for name, change in continuation['harness_changes'].items():
            assert name.endswith(('run_report_heldout.py', 'audit_report_heldout.py'))
            assert freeze['files'][name] == change['original_sha256']
            expected_files[name] = change['current_sha256']
    assert expected_files == {name: digest(WORKSPACE / name) for name in expected_files}
    suite = json.loads(suite_path.read_text())
    validate_cases(suite)
    source = next(r['context'] for r in json.loads(SOURCE.read_text()) if r['event'] == 'request')
    contexts = [make_context(case, source) for case in suite['cases']]
    for context in contexts:
        context['request_id'] = 'report-new-' + context['request_id'].removeprefix('heldout-')
    client = ReportClient(api_key, timeout=freeze['http_timeout_seconds'])
    assert json.loads(json.dumps(asdict(client.policy))) == freeze['trust_policy']
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
        (output / 'inputs.json').write_text(json.dumps(contexts, ensure_ascii=False, indent=2))
        (output / 'semantic_inputs.json').write_text(json.dumps([semantic_input(c) for c in contexts], ensure_ascii=False, indent=2))
    else:
        assert json.loads((output / 'inputs.json').read_text()) == contexts
        assert json.loads((output / 'semantic_inputs.json').read_text()) == [semantic_input(c) for c in contexts]
    manifest = {'phase': 'new_synthetic_report_holdout', 'suite_path': str(suite_path.resolve()),
                'suite_sha256': digest(suite_path), 'freeze_path': str(freeze_path.resolve()),
                'freeze_sha256': digest(freeze_path), 'source_path': str(SOURCE), 'source_sha256': digest(SOURCE),
                'files': freeze['files'], 'inputs_sha256': digest(output / 'inputs.json'),
                'semantic_inputs_sha256': digest(output / 'semantic_inputs.json'),
                'trust_policy': freeze['trust_policy'], 'http_timeout_seconds': freeze['http_timeout_seconds'],
                'max_calls': 12, 'retries': 0, 'workers': 1, 'input_modality': 'text',
                'oracle_sent': False, 'new_physical_rollouts': 0,
                'authorship': suite['authorship'], 'no_case_removal_or_tuning_after_outputs': True}
    if resume:
        assert json.loads((output / 'manifest.json').read_text()) == manifest
        assert digest(output / 'model_responses.jsonl') == continuation['persisted_responses_sha256']
        results = recovered_rows(output, suite)
    else:
        (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
        results = []
    completed = {r['case_id'] for r in results}
    for case, context in zip(suite['cases'], contexts):
        for method in ('template', 'lexical'):
            fields = baseline(context, method)
            results.append({'case_id': case['id'], 'method': method, 'status': 'valid',
                            'fields': fields, 'score': evaluate(fields, case['oracle'])})
    started = time.monotonic()
    with (output / 'model_responses.jsonl').open('a' if resume else 'x') as stream:
        for case, context in zip(suite['cases'], contexts):
            if case['id'] in completed:
                continue
            call_started = time.monotonic()
            try:
                decision, metrics = client.decide(context)
                fields = fields_of(decision)
                row = {'case_id': case['id'], 'method': 'report_policy', 'status': 'valid',
                       'decision': decision.to_dict(), 'fields': fields, 'metrics': metrics,
                       'score': evaluate(fields, case['oracle'])}
            except IntentError as exc:
                row = {'case_id': case['id'], 'method': 'report_policy', 'status': 'error',
                       'reason': str(exc), 'fields': {}, 'score': evaluate({}, case['oracle'])}
            except Exception:
                row = {'case_id': case['id'], 'method': 'report_policy', 'status': 'error',
                       'reason': 'unexpected_evaluation_error', 'fields': {}, 'score': evaluate({}, case['oracle'])}
            row['wall_seconds'] = time.monotonic() - call_started
            results.append(row)
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            stream.flush()
            print(json.dumps({'case_id': case['id'], 'status': row['status'],
                              'decision': row['fields'].get('decision'), 'reason': row.get('reason')}), flush=True)
    assert expected_files == {name: digest(WORKSPACE / name) for name in expected_files}
    assert digest(suite_path) == manifest['suite_sha256'] and digest(SOURCE) == manifest['source_sha256']
    results.sort(key=lambda r: (r['case_id'], r['method']))
    (output / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
    summary = {'phase': manifest['phase'], 'frozen_sources_and_suite_unchanged': not resume,
               'model_policy_baselines_and_suite_unchanged': True, 'harness_repaired_after_interruption': resume,
               'wall_seconds_scope': 'continuation_segment_only' if resume else 'full_run',
               'summary': aggregate(results, {c['id']: c for c in suite['cases']}),
               'wall_seconds': time.monotonic() - started,
               'results_sha256': digest(output / 'results.json'),
               'model_responses_sha256': digest(output / 'model_responses.jsonl'),
               'limitations': ['12 independent-agent synthetic cases, one request per case; no human validation',
                               'A frozen report-extraction/policy interface, not a new physical trial',
                               'Comparison with fixed template/lexical rules does not isolate architecture novelty',
                               'Timeouts remain in full denominator; no post-result retries',
                               'No population generalization, VLM, safety-proof or T-RO sufficiency claim']}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', required=True)
    parser.add_argument('--freeze', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--prompt-api-key', action='store_true')
    parser.add_argument('--resume', action='store_true', help='Resume with explicit interruption and continuation records')
    args = parser.parse_args()
    if args.prompt_api_key and not sys.stdin.isatty():
        parser.error('Hidden credential prompt requires an interactive terminal')
    key = getpass.getpass('TokenLink API key (hidden): ') if args.prompt_api_key else None
    run(args.suite, args.freeze, args.output, api_key=key, resume=args.resume)
