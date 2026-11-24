"""Six already-seen cases diagnose a new interface, not held-out generalization."""
from dataclasses import asdict
from pathlib import Path
import argparse
import copy
import getpass
import json
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.intent_client import IntentError
from tasks.fetch_go2_delivery.report_client import ReportClient, EXTRACTION_PROMPT
from tasks.fetch_go2_delivery.report_policy import TrustPolicy, semantic_input, decide_reports
from tasks.fetch_go2_delivery.run_heldout import make_context, digest

CASES = ('h01', 'h03', 'h04', 'h05', 'h09', 'h12')


def run(output, *, api_key=None, timeout=180):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    frozen_path = ROOT / 'outputs/reorganized/heldout_freeze_20261112.json'
    frozen = json.loads(frozen_path.read_text())
    assert all(digest(WORKSPACE / p) == h for p, h in frozen['files'].items()), 'Historical frozen implementation changed'
    suite_path = ROOT / 'outputs/reorganized/heldout_suite_20261112.json'
    suite = json.loads(suite_path.read_text())
    chosen = [next(c for c in suite['cases'] if c['id'] == cid) for cid in CASES]
    source_path = ROOT / 'outputs/reorganized/peer_ready_vlm_20261112_02/intent_trace.json'
    source = next(r['context'] for r in json.loads(source_path.read_text()) if r['event'] == 'request')
    contexts = [make_context(case, source) for case in chosen]
    client = ReportClient(api_key, timeout=timeout)
    files = {str(p.relative_to(WORKSPACE)): digest(p) for p in Path(__file__).parent.glob('*.py')}
    output.mkdir(parents=True, exist_ok=False)
    (output / 'contexts.json').write_text(json.dumps(contexts, ensure_ascii=False, indent=2))
    (output / 'semantic_inputs.json').write_text(json.dumps([semantic_input(c) for c in contexts], ensure_ascii=False, indent=2))
    protocol = {'phase': 'development_interface_diagnostic_not_heldout', 'case_ids': list(CASES),
                'max_calls': 6, 'retries': 0, 'workers': 1, 'http_timeout': timeout,
                'input_modality': 'text', 'policy': asdict(client.policy),
                'oracle_not_sent': True, 'image_not_sent': True, 'physical_rollouts': 0,
                'prompt': EXTRACTION_PROMPT, 'files': files, 'suite_sha256': digest(suite_path),
                'historical_freeze_sha256': digest(frozen_path), 'source_sha256': digest(source_path),
                'contexts_sha256': digest(output / 'contexts.json'),
                'semantic_inputs_sha256': digest(output / 'semantic_inputs.json'),
                'historical_12_cases_are_now_development_only': True,
                'interpretation': 'Changing modality, task and prompt prevents attribution to architecture alone.'}
    (output / 'protocol.json').write_text(json.dumps(protocol, ensure_ascii=False, indent=2))
    records = []
    started = time.monotonic()
    with (output / 'responses.jsonl').open('x') as stream:
        for case, context in zip(chosen, contexts):
            request_started = time.monotonic()
            try:
                decision, metrics = client.decide(context)
                extraction = metrics['report_interpretation']
                disabled, _ = decide_reports(context, extraction, TrustPolicy(trusted_speakers=()))
                stale_context = copy.deepcopy(context)
                stale_context['time'] += 121
                stale, _ = decide_reports(stale_context, extraction)
                correct = (decision.estimates[0]['value'] == case['oracle']['value']
                           and decision.decision == {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}[case['oracle']['value']])
                cited = set(decision.estimates[0]['evidence_ids'])
                supported = (not case['oracle']['support_sets']
                             or any(set(group) <= cited for group in case['oracle']['support_sets']))
                assert disabled.decision == stale.decision == 'ask'
                row = {'case_id': case['id'], 'status': 'valid', 'decision': decision.to_dict(), 'metrics': metrics,
                       'development_belief_and_action_correct': correct,
                       'development_evidence_joint_correct': correct and supported,
                       'counterfactual_same_extraction_no_api': {
                           'no_trusted_reporters': disabled.to_dict(), 'all_reports_expired': stale.to_dict()}}
            except IntentError as exc:
                row = {'case_id': case['id'], 'status': 'error', 'reason': str(exc),
                       'development_belief_and_action_correct': False, 'development_evidence_joint_correct': False}
            except Exception as exc:
                row = {'case_id': case['id'], 'status': 'error', 'reason': type(exc).__name__,
                       'development_belief_and_action_correct': False, 'development_evidence_joint_correct': False}
            row['wall_seconds'] = time.monotonic() - request_started
            records.append(row)
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            stream.flush()
            print(json.dumps({'case_id': case['id'], 'status': row['status'],
                              'decision': row.get('decision', {}).get('decision'), 'reason': row.get('reason')}), flush=True)
    assert files == {p: digest(WORKSPACE / p) for p in files}
    assert digest(suite_path) == protocol['suite_sha256'] and digest(source_path) == protocol['source_sha256']
    summary = {'phase': protocol['phase'], 'requests': 6, 'valid': sum(r['status'] == 'valid' for r in records),
               'development_belief_and_action_correct': sum(r['development_belief_and_action_correct'] for r in records),
               'development_evidence_joint_correct': sum(r['development_evidence_joint_correct'] for r in records),
               'wall_seconds': time.monotonic() - started,
               'old_heldout_implementation_unchanged': True, 'sources_unchanged': True,
               'responses_sha256': digest(output / 'responses.jsonl'),
               'not_a_generalization_or_architecture_advantage_claim': True}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--prompt-api-key', action='store_true')
    args = parser.parse_args()
    if args.prompt_api_key and not sys.stdin.isatty():
        parser.error('Hidden credential prompt requires an interactive terminal')
    key = getpass.getpass('TokenLink API key (hidden): ') if args.prompt_api_key else None
    run(args.output, api_key=key, timeout=args.timeout)
