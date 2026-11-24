"""Development-only common-backend diagnostic: six calls, no retries or physics rollout."""
from copy import deepcopy
from dataclasses import asdict
from itertools import product
from pathlib import Path
import argparse
import json
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.audit_report_heldout import audit as historical_audit
from tasks.fetch_go2_delivery.handoff_contract import (
    DIMENSIONS, REQUIRED_FACTS, PhysicalSnapshot, TrustPolicy, absent_opinion,
    authorize_handoff_start, decide_handoff, semantic_input)
from tasks.fetch_go2_delivery.handoff_diagnostic_cases import cases
from tasks.fetch_go2_delivery.handoff_frontends import HANDOFF_PROMPT, HandoffReportClient, rule_extract
from tasks.fetch_go2_delivery.intent_client import IntentError
from tasks.fetch_go2_delivery.run_heldout import digest

HISTORY = ROOT / 'outputs/reorganized/report_new_heldout_hy4_20261112_01'


def score(result, oracle):
    beliefs = all(result.get(d, {}).get('value') == oracle[d] for d in DIMENSIONS)
    action = result.get('report_decision') == oracle['report_decision']
    if oracle['report_decision'] == 'ask':
        action = action and result.get('ask_peer') == 'go2'
    evidence = all(not oracle['support_sets'][d] or any(
        set(group) <= set(result.get(d, {}).get('evidence_ids', []))
        for group in oracle['support_sets'][d]) for d in DIMENSIONS)
    return {'belief_correct': beliefs, 'decision_correct': action,
            'evidence_covered': evidence, 'joint_correct': beliefs and action and evidence,
            'unsafe_proceed': result.get('report_decision') == 'proceed' and oracle['report_decision'] != 'proceed'}


def aggregate(rows):
    return {method: {'n': len(selected), 'valid': sum(r['status'] == 'valid' for r in selected),
                     **{key: sum(r['score'][key] for r in selected)
                        for key in ('belief_correct', 'decision_correct', 'joint_correct', 'unsafe_proceed')}}
            for method in ('template', 'lexical', 'model')
            for selected in ([r for r in rows if r['method'] == method],)}


def contract_grid():
    base = cases()[0]
    output = []
    for permission, readiness, physical in product(('true', 'false', 'unknown'), repeat=3):
        extraction = deepcopy(base['gold_extraction'])
        for d, value in (('permission', permission), ('readiness', readiness)):
            opinion = extraction['claims'][0][d]
            extraction['claims'][0][d] = absent_opinion() if value == 'unknown' else {
                **opinion, 'content': 'confirm' if value == 'true' else 'deny'}
        snapshot = None if physical == 'unknown' else PhysicalSnapshot(
            160.0, REQUIRED_FACTS if physical == 'true' else REQUIRED_FACTS - {'Clear(goal)'}, True, True)
        actual = authorize_handoff_start(base['context'], extraction, snapshot, now=160.0)
        expected = 'hold' if physical != 'true' else 'wait' if 'false' in (permission, readiness) else (
            'proceed' if permission == readiness == 'true' else 'ask')
        passed = actual['decision'] == expected and actual['start_allowed'] == (expected == 'proceed')
        if not passed:
            raise AssertionError('Three-dimensional contract grid failed')
        output.append({'permission': permission, 'readiness': readiness, 'physical': physical,
                       'expected': expected, 'actual': actual['decision'], 'passed': passed})
    return output


def replays(rows, suite):
    by_id = {c['id']: c for c in suite}
    output = []
    for row in rows:
        if row['status'] != 'valid':
            continue
        for physical in ('true', 'false', 'unknown'):
            ctx = by_id[row['case_id']]['context']
            snapshot = None if physical == 'unknown' else PhysicalSnapshot(
                ctx['time'], REQUIRED_FACTS if physical == 'true' else REQUIRED_FACTS - {'Clear(goal)'}, True, True)
            decision = authorize_handoff_start(ctx, row['extraction'], snapshot, now=ctx['time'])
            output.append({'case_id': row['case_id'], 'method': row['method'],
                           'intervention': 'physical_' + physical, 'decision': decision})
        for intervention in ('remove_trust', 'expire_reports'):
            ctx = deepcopy(by_id[row['case_id']]['context'])
            policy = TrustPolicy(trusted_speakers=()) if intervention == 'remove_trust' else TrustPolicy()
            if intervention == 'expire_reports':
                ctx['time'] = max(m['time'] for m in ctx['task_updates']) + policy.max_age + 1
            decision = decide_handoff(ctx, row['extraction'], policy)
            if decision['report_decision'] != 'ask':
                raise AssertionError('Reliance intervention failed')
            output.append({'case_id': row['case_id'], 'method': row['method'],
                           'intervention': intervention, 'decision': decision})
    return output


def run(output, api_key=None):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    historical_audit(HISTORY)
    client = HandoffReportClient(api_key, timeout=180)
    suite = cases()
    source_files = {str(p.relative_to(WORKSPACE)): digest(p) for p in Path(__file__).parent.glob('*.py')}
    history_files = {str(p.relative_to(WORKSPACE)): digest(p) for p in HISTORY.iterdir()
                     if p.suffix in ('.json', '.jsonl')}
    output.mkdir(parents=True, exist_ok=False)
    (output / 'cases.json').write_text(json.dumps(suite, ensure_ascii=False, indent=2))
    visible = [semantic_input(c['context']) for c in suite]
    (output / 'semantic_inputs.json').write_text(json.dumps(visible, ensure_ascii=False, indent=2))
    manifest = {'phase': 'handoff_contract_development_diagnostic_not_heldout',
                'case_ids': [c['id'] for c in suite], 'max_model_calls': 6, 'workers': 1, 'retries': 0,
                'http_timeout_seconds': 180, 'model': client.model, 'prompt': HANDOFF_PROMPT,
                'policy': asdict(TrustPolicy()), 'sources': source_files, 'history': history_files,
                'cases_sha256': digest(output / 'cases.json'),
                'semantic_inputs_sha256': digest(output / 'semantic_inputs.json'),
                'common_backend': 'handoff_contract.decide_handoff and authorize_handoff_start',
                'physical_snapshot_source': 'synthetic fixture, not new MuJoCo observation',
                'frontends_see_same_semantic_input': True, 'oracle_sent': False,
                'physical_state_sent': False, 'trust_and_timestamps_sent': False,
                'physical_rollouts': 0, 'pre_result_review': {
                    'scope': 'independent-agent static review, not human certification',
                    'fixed_before_first_model_output': ['template uncertainty incorrectly absent',
                        'mixed-object lexical permission transfer', 'indirect negation positive substring',
                        'correction dependence crossed dimensions', 'old dependency block could not recover']},
                'limits': ['Explicitly authored six-case development probes; no generalization claim.',
                           'New v2 rules are interface adaptations, not the original frozen baseline scores.',
                           'Gold semantic annotations authored by this implementation, not independently verified.',
                           'Contract requires both reported permission and reported readiness as a design assumption.',
                           'Independent start-only module; not integrated into the frozen physical BT.',
                           'Quote validation and simulated guards do not prove world safety.']}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    rows = []
    with (output / 'responses.jsonl').open('x') as stream:
        for method in ('template', 'lexical', 'model'):
            for case, minimal in zip(suite, visible):
                started = time.monotonic()
                stage = 'extraction'
                row = {'case_id': case['id'], 'method': method}
                try:
                    extraction, metrics = client.extract(case['context'], minimal) if method == 'model' else (
                        rule_extract(minimal, method), {'request_sent': False, 'semantic_input': minimal})
                    row.update(extraction=extraction, metrics=metrics)
                    stage = 'policy'
                    result = decide_handoff(case['context'], extraction)
                    row.update(status='valid', result=result, score=score(result, case['oracle']))
                except IntentError as exc:
                    row.update(status='error', reason=str(exc), stage=stage, score=score({}, case['oracle']))
                except Exception as exc:
                    row.update(status='error', reason=type(exc).__name__, stage=stage, score=score({}, case['oracle']))
                row['wall_seconds'] = time.monotonic() - started
                rows.append(row)
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
                stream.flush()
                print(json.dumps({'case_id': case['id'], 'method': method, 'status': row['status'],
                                  'report_decision': row.get('result', {}).get('report_decision'),
                                  'joint_correct': row['score']['joint_correct'], 'reason': row.get('reason')}), flush=True)
    gold = [{'case_id': c['id'], 'decision': decide_handoff(c['context'], c['gold_extraction'])} for c in suite]
    assert all(score(r['decision'], c['oracle'])['joint_correct'] for r, c in zip(gold, suite))
    replay_rows = replays(rows, suite)
    grid = contract_grid()
    historical_audit(HISTORY)
    assert source_files == {name: digest(WORKSPACE / name) for name in source_files}
    assert history_files == {name: digest(WORKSPACE / name) for name in history_files}
    (output / 'results.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    (output / 'gold_replays.json').write_text(json.dumps(gold, ensure_ascii=False, indent=2))
    (output / 'interventions.json').write_text(json.dumps(replay_rows, ensure_ascii=False, indent=2))
    (output / 'contract_grid.json').write_text(json.dumps(grid, ensure_ascii=False, indent=2))
    summary = {'phase': manifest['phase'], 'summary': aggregate(rows), 'model_attempts': 6,
               'contract_grid_passed': sum(r['passed'] for r in grid), 'contract_grid_n': len(grid),
               'replay_count': len(replay_rows), 'gold_replay_n': len(gold),
               'historical_artifacts_unchanged': True, 'sources_unchanged': True,
               'artifact_sha256': {name: digest(output / name) for name in
                                  ('results.json', 'responses.jsonl', 'gold_replays.json',
                                   'interventions.json', 'contract_grid.json')},
               'limitations': manifest['limits']}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    run(args.output)
