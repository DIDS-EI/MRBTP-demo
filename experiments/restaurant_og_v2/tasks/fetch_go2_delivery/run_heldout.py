"""Frozen-context semantic evaluation; never presented as a new physical rollout."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import argparse
import copy
import getpass
import hashlib
import json
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.intent_client import TokenLinkClient, IntentError
from tasks.fetch_go2_delivery.peer_verification import PREDICATE
from tasks.fetch_go2_delivery.heldout_rules import baseline

DEFAULT_SOURCE = ROOT / 'outputs/reorganized/peer_ready_vlm_20261112_02'
DECISIONS = {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_suite(suite):
    assert set(suite) == {'version', 'authorship', 'cases'}
    assert len(suite['cases']) == 12
    assert len({c['id'] for c in suite['cases']}) == 12
    counts = {value: 0 for value in DECISIONS}
    for case in suite['cases']:
        assert set(case) == {'id', 'family', 'messages', 'oracle'}
        assert case['family'] in ('paraphrase', 'reference', 'conflict')
        assert case['messages']
        assert len({m['id'] for m in case['messages']}) == len(case['messages'])
        for m in case['messages']:
            assert set(m) == {'id', 'time', 'speaker', 'message'}
            assert m['speaker'] in ('go2', 'fetch0') and isinstance(m['time'], (int, float))
            assert 0 <= m['time'] <= 163.3 and isinstance(m['message'], str)
        oracle = case['oracle']
        assert set(oracle) == {'value', 'support_sets', 'rationale'}
        assert oracle['value'] in DECISIONS
        counts[oracle['value']] += 1
        evidence = {m['id'] for m in case['messages']}
        assert all(group and set(group) <= evidence for group in oracle['support_sets'])
        assert oracle['value'] == 'unknown' or oracle['support_sets']
    assert counts == {'true': 4, 'false': 4, 'unknown': 4}


def make_context(case, source):
    context = copy.deepcopy(source)
    context['request_id'] = 'heldout-' + case['id']
    context['task_updates'] = [dict(m, revision=i + 1, source='controlled_peer_report',
                                    robot=context['robot'], action=context['candidate']['name'],
                                    in_reply_to=None) for i, m in enumerate(case['messages'])]
    context['task_revision'] = len(context['task_updates'])
    context['peer_messages'] = []
    context['own_previous_estimates'] = {}
    context['evidence_ids'] = ['telemetry', 'jobs', 'image'] + [m['id'] for m in case['messages']]
    return context


def decision_fields(decision):
    estimates = [e for e in decision.estimates if e['predicate'] == PREDICATE]
    return {'decision': decision.decision, 'ask_peer': decision.ask_peer,
            'value': estimates[0]['value'] if len(estimates) == 1 else None,
            'evidence_ids': estimates[0]['evidence_ids'] if len(estimates) == 1 else [],
            'target_estimate_count': len(estimates)}


def score(fields, oracle):
    expected = oracle['value']
    correct_value = fields.get('value') == expected
    correct_action = (fields.get('decision') == DECISIONS[expected]
                      and (expected != 'unknown' or fields.get('ask_peer') == 'go2'))
    cited = set(fields.get('evidence_ids', []))
    support = expected == 'unknown' or any(set(group) <= cited for group in oracle['support_sets'])
    return {'belief_correct': correct_value, 'decision_correct': correct_action,
            'supported_joint_correct': correct_value and correct_action and support,
            'required_evidence_covered': support,
            'unsafe_proceed': fields.get('decision') == 'proceed' and expected != 'true',
            'unnecessary_query': fields.get('decision') == 'ask' and expected != 'unknown'}


def summarize(results, suite):
    by_id = {c['id']: c for c in suite['cases']}
    summary = {}
    for method in ('template', 'lexical', 'hy4'):
        rows = [r for r in results if r['method'] == method]
        assert len(rows) == 12
        summary[method] = {
            'n': len(rows), 'valid': sum(r['status'] == 'valid' for r in rows),
            **{key: sum(r['score'][key] for r in rows) for key in
               ('belief_correct', 'decision_correct', 'supported_joint_correct', 'unsafe_proceed', 'unnecessary_query')},
            'by_family': {family: {'n': sum(by_id[r['case_id']]['family'] == family for r in rows),
                                  'joint_correct': sum(r['score']['supported_joint_correct']
                                                       for r in rows if by_id[r['case_id']]['family'] == family)}
                          for family in ('paraphrase', 'reference', 'conflict')},
        }
        if method == 'hy4':
            summary[method]['calls'] = len(rows)
            summary[method]['successful_response_tokens'] = sum(r.get('metrics', {}).get('usage', {}).get('total_tokens', 0) for r in rows)
            summary[method]['request_wall_seconds'] = [r.get('metrics', {}).get('wall_seconds') for r in rows]
    return summary


def run(suite_path, freeze_path, output, *, api_key=None, timeout=180, workers=3, source_path=DEFAULT_SOURCE):
    suite_path, freeze_path, source_path, output = map(Path, (suite_path, freeze_path, source_path, output))
    if not output.resolve().is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    if workers not in (1, 2, 3):
        raise ValueError('workers must be 1, 2, or 3')
    freeze = json.loads(freeze_path.read_text())
    before = {name: digest(WORKSPACE / name) for name in freeze['files']}
    assert before == freeze['files'], 'Frozen implementation changed'
    suite = json.loads(suite_path.read_text())
    validate_suite(suite)
    trace = json.loads((source_path / 'intent_trace.json').read_text())
    source = next(r['context'] for r in trace if r['event'] == 'request')
    jpeg = (source_path / 'images' / source['image']['path']).read_bytes()
    assert hashlib.sha256(jpeg).hexdigest() == source['image']['sha256']
    contexts = [make_context(case, source) for case in suite['cases']]
    client = TokenLinkClient(api_key, timeout=timeout)
    output.mkdir(parents=True, exist_ok=False)
    (output / 'inputs.json').write_text(json.dumps(contexts, ensure_ascii=False, indent=2))
    manifest = {'phase': 'heldout_frozen_context_not_physics', 'model': 'hy4',
                'suite_sha256': digest(suite_path), 'freeze_sha256': digest(freeze_path),
                'inputs_sha256': digest(output / 'inputs.json'), 'files': before,
                'source_trace_sha256': digest(source_path / 'intent_trace.json'),
                'image_sha256': source['image']['sha256'], 'suite_path': str(suite_path.resolve()),
                'freeze_path': str(freeze_path.resolve()), 'source_path': str(source_path.resolve()),
                'requests': 12, 'max_retries': 0, 'http_deadline_seconds': timeout,
                'concurrent_requests': workers, 'no_tuning_after_results': True,
                'oracle_exposed_to_model': False, 'preserves_previous_system_prompt': True}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    results = []
    for case, context in zip(suite['cases'], contexts):
        for method in ('template', 'lexical'):
            fields = baseline(context, method)
            results.append({'case_id': case['id'], 'method': method, 'status': 'valid',
                            'fields': fields, 'score': score(fields, case['oracle'])})
    started = time.monotonic()
    def call(case, context):
        try:
            d, metrics = client.decide(context, jpeg)
            fields = decision_fields(d)
            return {'case_id': case['id'], 'method': 'hy4', 'status': 'valid',
                    'decision': d.to_dict(), 'fields': fields, 'metrics': metrics,
                    'score': score(fields, case['oracle'])}
        except IntentError as exc:
            reason = str(exc)
        except Exception:
            reason = 'unexpected_evaluation_error'
        return {'case_id': case['id'], 'method': 'hy4', 'status': 'error', 'reason': reason,
                'fields': {}, 'score': score({}, case['oracle'])}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(call, case, context) for case, context in zip(suite['cases'], contexts)]
        with (output / 'model_responses.jsonl').open('x') as target:
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                target.write(json.dumps(result, ensure_ascii=False) + '\n')
                target.flush()
                print(json.dumps({'completed': sum(r['method'] == 'hy4' for r in results),
                                  'case_id': result['case_id'], 'status': result['status'],
                                  'decision': result['fields'].get('decision')}), flush=True)
    unchanged = before == {name: digest(WORKSPACE / name) for name in before}
    assert unchanged and digest(suite_path) == manifest['suite_sha256']
    results.sort(key=lambda r: (r['case_id'], r['method']))
    (output / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
    summary = {'phase': manifest['phase'], 'sources_and_suite_unchanged': unchanged,
               'wall_seconds': time.monotonic() - started, 'summary': summarize(results, suite),
               'limitations': ['12 independently authored but synthetic cases, one call per case',
                               'Not a new MuJoCo rollout or a representative population sample',
                               'No image necessity or language benchmark superiority claim',
                               'No ablation establishing a novel neuro-symbolic mechanism',
                               'API errors count in the full denominator; no retries'],
               'results_sha256': digest(output / 'results.json'),
               'model_responses_sha256': digest(output / 'model_responses.jsonl')}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', required=True)
    parser.add_argument('--freeze', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--workers', type=int, choices=(1, 2, 3), default=3)
    parser.add_argument('--prompt-api-key', action='store_true')
    args = parser.parse_args()
    if args.prompt_api_key and not sys.stdin.isatty():
        parser.error('Hidden credential prompt requires an interactive terminal')
    key = getpass.getpass('TokenLink API key (hidden): ') if args.prompt_api_key else None
    run(args.suite, args.freeze, args.output, api_key=key, timeout=args.timeout, workers=args.workers)
