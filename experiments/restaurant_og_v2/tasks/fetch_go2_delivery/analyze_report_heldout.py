"""Post-result diagnostics only: saved extraction replay, no network or rescoring."""
from copy import deepcopy
from pathlib import Path
import argparse
import json
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.audit_report_heldout import audit
from tasks.fetch_go2_delivery.report_policy import TrustPolicy, decide_reports, PREDICATE
from tasks.fetch_go2_delivery.run_heldout import digest


def counterfactuals(rows, contexts, policy):
    output = []
    for row in rows:
        if row['method'] != 'report_policy' or row['status'] != 'valid':
            continue
        for intervention in ('remove_trust', 'expire_all_reports'):
            context = deepcopy(contexts[row['case_id']])
            replay_policy = policy
            if intervention == 'remove_trust':
                replay_policy = TrustPolicy(trusted_speakers=(), max_age=policy.max_age,
                                            query_peer=policy.query_peer)
            else:
                context['time'] = max(r['time'] for r in context['task_updates']) + policy.max_age + 1
            decision, trace = decide_reports(context, row['metrics']['report_interpretation'], replay_policy)
            target = next(e for e in decision.estimates if e['predicate'] == PREDICATE)
            passed = (target['value'] == 'unknown' and decision.decision == 'ask'
                      and decision.ask_peer == policy.query_peer)
            if not passed:
                raise AssertionError('Counterfactual failed: ' + row['case_id'] + '/' + intervention)
            output.append({'case_id': row['case_id'], 'intervention': intervention,
                           'original_value': row['fields']['value'], 'value': target['value'],
                           'decision': decision.decision, 'ask_peer': decision.ask_peer,
                           'reason': trace['reason'], 'passed': passed})
    return output


def analyze(path):
    path = Path(path).resolve()
    manifest = json.loads((path / 'manifest.json').read_text())
    preserved = [path / name for name in ('manifest.json', 'inputs.json', 'semantic_inputs.json',
                                         'results.json', 'summary.json', 'model_responses.jsonl',
                                         'interruption.json', 'continuation.json', 'audit.json')]
    preserved += [Path(manifest[key]) for key in ('suite_path', 'freeze_path', 'source_path')]
    hashes = {str(p): digest(p) for p in preserved}
    verified = audit(path)
    rows = json.loads((path / 'results.json').read_text())
    contexts = {c['request_id'].removeprefix('report-new-'): c
                for c in json.loads((path / 'inputs.json').read_text())}
    policy = TrustPolicy(**{**manifest['trust_policy'],
                           'trusted_speakers': tuple(manifest['trust_policy']['trusted_speakers'])})
    replays = counterfactuals(rows, contexts, policy)
    valid = [r for r in rows if r['method'] == 'report_policy' and r['status'] == 'valid']
    errors = [r for r in rows if r['method'] == 'report_policy' and r['status'] == 'error']
    latency = [r['metrics']['wall_seconds'] for r in valid]
    diagnostics = {}
    for method in ('template', 'lexical', 'report_policy'):
        selected = [r for r in rows if r['method'] == method]
        diagnostics[method] = {
            'n': len(selected), 'valid': sum(r['status'] == 'valid' for r in selected),
            'belief_correct': sum(r['score']['belief_correct'] for r in selected),
            'decision_correct': sum(r['score']['decision_correct'] for r in selected),
            'joint_correct': sum(r['score']['joint_correct'] for r in selected),
            'correct_action_missing_required_evidence_case_ids': [
                r['case_id'] for r in selected if r['score']['decision_correct']
                and not r['score']['required_evidence_covered']],
            'unsafe_proceed': sum(r['score']['unsafe_proceed'] for r in selected),
            'unnecessary_query': sum(r['score']['unnecessary_query'] for r in selected)}
    after = audit(path)
    assert after == verified
    assert hashes == {str(p): digest(p) for p in preserved}
    return {
        'phase': 'posthoc_diagnostic_not_new_holdout', 'original_audit_reverified': True,
        'original_artifacts_unchanged': True, 'input_sha256': hashes,
        'analysis_script_sha256': digest(Path(__file__)),
        'new_model_requests': 0, 'new_physical_rollouts': 0,
        'original_denominator': 12, 'diagnostics': diagnostics,
        'failed_cases': [{'case_id': r['case_id'], 'reason': r['reason'],
                          'semantic_correctness': 'not_observed', 'no_retry': True} for r in errors],
        'counterfactuals': replays, 'counterfactual_count': len(replays),
        'counterfactual_passed': sum(r['passed'] for r in replays),
        'counterfactual_changed_from_known_count': sum(r['original_value'] != 'unknown' for r in replays),
        'counterfactual_scope': 'Saved valid extractions only; not independent model trials or a safety proof.',
        'peer_set_matches_trusted_speakers_all_cases': all(
            set(c['peers']) == set(policy.trusted_speakers) for c in contexts.values()),
        'cost': {
            'valid_api_seconds_sum': sum(latency),
            'valid_api_seconds_min_median_max': [min(latency), statistics.median(latency), max(latency)] if latency else [],
            'token_counts': {k: sum(r['metrics']['usage'].get(k, 0) for r in valid)
                             for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
            'failed_call_seconds_and_tokens': 'unavailable; excluded from valid-call totals',
            'continuation_wall_seconds_not_full_run': True,
            'monetary_cost': 'not_computed_without_rate_information'},
        'findings': [
            'Action correctness is 11/12 vs 4/12; the advantage is not solely evidence scoring.',
            'Rules lose two additional joint points on n11/n12 for empty conflict evidence, not wrong actions.',
            'Peer sets match on all cases, but temporal/correction backends differ; frontend effects are not isolated.',
            'No observed semantic decision error in eleven valid responses; n08 transport failure remains a failure.',
            'Removing trust or expiring reports forces ask in 22/22 local replays, including unchanged unknown cases.',
            'Receiving permission and physical readiness are conflated by the current contract; neither world truth nor equivalence is established.'],
        'next_controlled_comparison': {
            'status': 'not_executed',
            'preserve_original_suite_and_results': True,
            'first': 'Define separately reported permission, reported readiness and the executor guard; clarify their relation before changing the interface.',
            'second': 'Freeze a common claims/evidence interface and identical trust/temporal/correction backend for a frontend comparison.',
            'third': 'Use independently reviewed semantic annotations for policy replay; keep n08 unavailable, not retroactively correct.',
            'architecture_claim_only': 'Pre-register same model/input/budget direct-decision vs symbolic-policy comparison with matched trust information.',
            'no_expansion_to_other_tasks_or_retries_on_this_suite': True},
        'limits': ['Post-result analysis, not additional generalization evidence.',
                   'Twelve synthetic agent-authored cases without human/external validation.',
                   'Zero unsafe actions on this suite does not establish real-world safety.',
                   'API usage may include provider-specific accounting; latency and tokens do not establish monetary cost.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    target = Path(args.output).resolve()
    assert target.parent == Path(args.run).resolve()
    if target.exists():
        parser.error('Analysis output already exists; preserve the original artifact')
    result = analyze(args.run)
    with target.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ('phase', 'original_audit_reverified', 'original_artifacts_unchanged',
                                           'diagnostics', 'counterfactual_count', 'counterfactual_passed',
                                           'counterfactual_changed_from_known_count', 'cost', 'findings')},
                     ensure_ascii=False, indent=2))
