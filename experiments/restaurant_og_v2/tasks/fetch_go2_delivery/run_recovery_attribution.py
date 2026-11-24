"""Post-hoc offline attribution; never requests a model or controls an executor."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import argparse
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WORKSPACE))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import (
    DIMENSIONS, PhysicalSnapshot, authorize_handoff_start, validate_handoff_extraction,
)
from tasks.fetch_go2_delivery.handoff_frontends import rule_extract
from tasks.fetch_go2_delivery.handoff_shadow import input_digest
from tasks.fetch_go2_delivery.report_policy import TrustPolicy, semantic_input

CASES = ('withdrawal', 'expiry', 'physical_departure')
FRONTENDS = ('cached_model', 'template', 'lexical', 'agent_reference')
MODES = ('full', 'reuse_submitted_package', 'relax_report_ttl',
         'ignore_physical_guard', 'reuse_submitted_package_and_relax_ttl')
BASELINE = ROOT / 'outputs/reorganized/handoff_engineering_baseline_freeze_20261112.json'
HISTORY = ROOT / 'outputs/reorganized/handoff_recovery_20261112_01'
REFERENCE_QUOTES = {
    'old': ('当前允许交接', '接收准备当前已经完成'),
    'withdrawal': ('现在允许交接', '接收准备现在已经完成'),
    'expiry': ('当前允许交接', '接收准备当前已经完成'),
    'physical_departure': ('目前允许交接', '接收准备目前已经完成'),
}
LIMITS = {
    'posthoc_not_new_holdout': True,
    'reference': 'Agent development annotation; not independent human gold; model outputs already visible.',
    'input_scope': 'Six controlled positive reports only; no submitted deny, correction or reference cases.',
    'timing': 'Every frontend inherits recorded model response timing; no rule latency or speed comparison.',
    'version_ablation': 'Reuse the entire submitted context/extraction pair, ignoring current revision; keep schema validation.',
    'ttl_ablation': 'Extend finite upper age cap beyond this anchor age; future reports remain rejected.',
    'physical_ablation': 'Ignore contract physical guard only; original BT/base probe remains unchanged.',
    'local_gate': 'Conjunction with recorded base probe only, not a counterfactual BT rollout or delivery result.',
    'recovery_strategy': 'Report renewal and physical return timing are scripted, not selected by the model.',
    'start_only': True,
    'new_model_calls': 0,
    'new_physical_rollouts': 0,
    'default_entry_replaced': False,
}


def read_json(path):
    return json.loads(Path(path).read_text())


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.loads(json.dumps(value, allow_nan=False))


def verify_baseline(path=BASELINE):
    frozen = read_json(path)
    for group in ('files', 'historical_artifacts'):
        for name, expected in frozen[group].items():
            if digest(WORKSPACE / name) != expected:
                raise ValueError('Frozen baseline changed: ' + name)
    return {'sources': len(frozen['files']), 'artifacts': len(frozen['historical_artifacts']),
            'sha256': digest(path)}


def reference_for(context, case, phase):
    report, = context['task_updates']
    permission, readiness = REFERENCE_QUOTES['old' if phase == 'old' else case]
    value = {'request_id': context['request_id'], 'claims': [{
        'message_id': report['id'], 'scope': 'target', 'references': [],
        'permission': {'content': 'confirm', 'tense': 'current', 'quote': permission, 'supersedes': []},
        'readiness': {'content': 'confirm', 'tense': 'current', 'quote': readiness, 'supersedes': []},
    }]}
    return validate_handoff_extraction(value, context)


def labels(extraction):
    return [{k: deepcopy(c[k]) for k in ('message_id', 'scope', 'references')} | {
        d: {k: deepcopy(c[d][k]) for k in ('content', 'tense', 'supersedes')} for d in DIMENSIONS
    } for c in sorted(extraction['claims'], key=lambda c: c['message_id'])]


def semantic_score(extraction, reference):
    actual, expected = labels(extraction), labels(reference)
    matched = sum((a[d]['content'], a[d]['tense']) == (b[d]['content'], b[d]['tense'])
                  for a, b in zip(actual, expected) for d in DIMENSIONS)
    return {'dimension_pairs_matched': matched, 'dimension_pairs_total': 2 * len(expected),
            'all_labels_match': actual == expected}


def frontend_extraction(entry, frontend, reference):
    context = entry['request']['context']
    if frontend == 'cached_model':
        value = entry['outcome']['extraction']
    elif frontend == 'agent_reference':
        value = reference
    else:
        value = rule_extract(semantic_input(context), frontend)
    return validate_handoff_extraction(value, context)


def load_inputs(history=HISTORY):
    inputs, anchors = [], []
    for case in CASES:
        folder = Path(history) / case
        entries = {e['phase']: e for e in read_json(folder / 'outcomes.json')}
        for phase in ('old', 'new'):
            entry = entries[phase]
            assert entry['outcome']['status'] == 'valid'
            assert semantic_input(entry['request']['context']) == entry['outcome']['metrics']['semantic_input']
            inputs.append({'id': case + '/' + phase, 'case': case, 'phase': phase,
                           'entry': entry, 'reference': reference_for(entry['request']['context'], case, phase)})
        transition = next(t for t in read_json(folder / 'transitions.json') if t['event'] == 'block_verified')
        blocked = read_json(folder / 'samples.json')[transition['sample_index']]
        dispatch, = [d for d in read_json(folder / 'dispatches.json') if d['accepted']]
        for kind, row, phase in (('verified_block', blocked, 'old'),
                                 ('renewed_dispatch', dispatch['sample'], 'new'),
                                 ('old_at_renewed_dispatch', dispatch['sample'], 'old')):
            anchors.append({'id': case + '/' + kind, 'case': case, 'kind': kind,
                            'input_id': case + '/' + phase, 'check': row['check'],
                            'base_allowed_probe': row['base_allowed_probe'],
                            'historical_check': row['old_against_current'] if kind == 'old_at_renewed_dispatch' else row['check']})
    return inputs, anchors


def evaluate(anchor, entry, extraction, mode):
    if mode not in MODES:
        raise ValueError('Unknown ablation mode')
    check = anchor['check']
    now = check['checked_at']
    current, submitted = check['context'], entry['request']['context']
    reuse = mode in ('reuse_submitted_package', 'reuse_submitted_package_and_relax_ttl')
    context = submitted if reuse else current
    row = {'mode': mode, 'checked_at': now, 'snapshot': deepcopy(check['snapshot']),
           'current_revision_matches': input_digest(current) == input_digest(submitted),
           'context_used': deepcopy(context), 'controls_execution': False,
           'base_allowed_probe': anchor['base_allowed_probe'], 'contract_start_allowed': False,
           'local_gate_would_allow': False}
    outcome = entry['outcome']
    if outcome is None or outcome['status'] != 'valid':
        return row | {'status': 'unavailable', 'reason': 'extraction_error_or_pending'}
    if not reuse and not row['current_revision_matches']:
        return row | {'status': 'unavailable', 'reason': 'input_revision_changed'}
    if not entry['request']['submitted_at'] <= outcome['completed_at'] <= now:
        return row | {'status': 'unavailable', 'reason': 'invalid_response_clock'}
    policy_data = check['policy']
    policy = TrustPolicy(tuple(policy_data['trusted_speakers']), policy_data['max_age'], policy_data['query_peer'])
    if mode in ('relax_report_ttl', 'reuse_submitted_package_and_relax_ttl'):
        max_age = max([policy.max_age] + [now - r['time'] + 1 for r in context['task_updates']])
        policy = replace(policy, max_age=max_age)
    s = check['snapshot']
    physical = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
    result = authorize_handoff_start(context, extraction, physical, now=now, policy=policy)
    if mode == 'ignore_physical_guard':
        result = result | {'decision': result['report_decision'],
                           'start_allowed': result['report_decision'] == 'proceed'}
    allowed = result['start_allowed']
    return canonical(row | {'status': 'evaluated', 'result': result,
                            'physical_guard_ignored': mode == 'ignore_physical_guard',
                            'contract_start_allowed': allowed,
                            'local_gate_would_allow': bool(allowed and anchor['base_allowed_probe'])})


def compare(inputs, anchors):
    semantic_rows, decision_rows = [], []
    extracted = {}
    by_id = {item['id']: item for item in inputs}
    for item in inputs:
        for frontend in FRONTENDS:
            value = frontend_extraction(item['entry'], frontend, item['reference'])
            extracted[item['id'], frontend] = value
            semantic_rows.append({'input_id': item['id'], 'frontend': frontend, 'extraction': value,
                                  'score': semantic_score(value, item['reference'])})
    for anchor in anchors:
        item = by_id[anchor['input_id']]
        for frontend in FRONTENDS:
            for mode in MODES:
                decision_rows.append({'anchor_id': anchor['id'], 'frontend': frontend,
                                      **evaluate(anchor, item['entry'], extracted[item['id'], frontend], mode)})
    return {'semantic_rows': semantic_rows, 'decision_rows': decision_rows}


def summarize(result):
    semantic, renewal, ablations = {}, {}, {}
    for frontend in FRONTENDS:
        rows = [r for r in result['semantic_rows'] if r['frontend'] == frontend]
        semantic[frontend] = {'dimension_pairs_matched': sum(r['score']['dimension_pairs_matched'] for r in rows),
                              'dimension_pairs_total': sum(r['score']['dimension_pairs_total'] for r in rows),
                              'all_labels_match_inputs': sum(r['score']['all_labels_match'] for r in rows)}
        rows = [r for r in result['decision_rows'] if r['frontend'] == frontend and r['mode'] == 'full'
                and r['anchor_id'].endswith('/renewed_dispatch')]
        renewal[frontend] = {'contract_would_allow': sum(r['contract_start_allowed'] for r in rows),
                             'local_gate_would_allow': sum(r['local_gate_would_allow'] for r in rows), 'anchors': len(rows)}
    for row in result['decision_rows']:
        if row['frontend'] == 'cached_model':
            ablations.setdefault(row['anchor_id'], {})[row['mode']] = {
                'contract_would_allow': row['contract_start_allowed'],
                'local_gate_would_allow': row['local_gate_would_allow'],
                'reason': row.get('reason'),
            }
    return {'semantic': semantic, 'renewed_dispatch_predictions': renewal,
            'cached_model_ablation': ablations, 'limits': LIMITS}


def isolated_output(output):
    output = Path(output).resolve()
    root = ROOT / 'outputs/reorganized'
    relative = output.relative_to(root)
    if len(relative.parts) != 1:
        raise ValueError('Attribution output must be a new top-level run directory')
    frozen = read_json(BASELINE)
    protected = {(WORKSPACE / n).relative_to(root).parts[0] for n in frozen['historical_artifacts']}
    if relative.parts[0] in protected:
        raise ValueError('Cannot write into a frozen historical run')
    return output


def run(output, history=HISTORY):
    if not __debug__:
        raise RuntimeError('Attribution requires Python assertions enabled; do not use -O')
    from tasks.fetch_go2_delivery.audit_handoff_recovery import audit as historical_audit
    output = isolated_output(output)
    baseline = verify_baseline()
    assert Path(history).resolve() == HISTORY
    assert historical_audit(history) == read_json(Path(history) / 'audit.json')
    inputs, anchors = load_inputs(history)
    output.mkdir(exist_ok=False)
    source_names = ('run_recovery_attribution.py', 'audit_recovery_attribution.py', 'test_recovery_attribution.py')
    protocol = {'phase': 'posthoc_offline_attribution', 'limits': LIMITS,
                'baseline_path': str(BASELINE), 'baseline': baseline, 'history_path': str(Path(history).resolve()),
                'sources': {str((Path(__file__).parent / n).relative_to(WORKSPACE)): digest(Path(__file__).parent / n)
                            for n in source_names},
                'frontends': FRONTENDS, 'modes': MODES,
                'references': {i['id']: i['reference'] for i in inputs},
                'anchor_ids': [a['id'] for a in anchors],
                'anchor_selection': 'First block_verified transition and unique accepted dispatch; old result uses dispatch check time/snapshot.'}
    with (output / 'protocol.json').open('x') as f:
        json.dump(protocol, f, ensure_ascii=False, indent=2, allow_nan=False)
    result = compare(inputs, anchors)
    summary = summarize(result)
    for name, value in (('comparison.json', result), ('summary.json', summary)):
        with (output / name).open('x') as f:
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
    manifest = {n: digest(output / n) for n in ('protocol.json', 'comparison.json', 'summary.json')}
    with (output / 'manifest.json').open('x') as f:
        json.dump(manifest, f, indent=2)
    verify_baseline()
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.output), ensure_ascii=False, indent=2))
