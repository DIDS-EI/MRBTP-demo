"""Validate frozen blind inputs and two human annotations; never generate predictions."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import argparse
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WORKSPACE))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import validate_handoff_extraction
from tasks.fetch_go2_delivery.report_policy import semantic_input


class AnnotationBlocked(ValueError):
    pass


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise AnnotationBlocked(message)


def audit_packet(path):
    path = Path(path).resolve()
    require(path.parent == ROOT / 'outputs/reorganized', 'Packet must be a top-level output directory')
    manifest = read(path / 'manifest.json')
    require(set(manifest) == {'dataset.json', 'blind_packet.json', 'design_coverage.json', 'annotate.html', 'protocol.json'},
            'Incomplete packet manifest')
    for name, expected in manifest.items():
        require(sha(path / name) == expected, 'Packet changed: ' + name)
    protocol, dataset, blind = [read(path / n) for n in ('protocol.json', 'dataset.json', 'blind_packet.json')]
    freeze = ROOT / 'outputs/reorganized/handoff_semantic_rules_v3_freeze_20261112.json'
    engineering = ROOT / 'outputs/reorganized/handoff_engineering_baseline_freeze_20261112.json'
    require(protocol['baseline_freeze'] == str(freeze) and protocol['baseline_freeze_sha256'] == sha(freeze),
            'Baseline freeze changed')
    require(protocol['engineering_freeze'] == str(engineering) and protocol['engineering_freeze_sha256'] == sha(engineering),
            'Engineering freeze changed')
    for name, expected in read(freeze)['files'].items():
        require(sha(WORKSPACE / name) == expected, 'Frozen rule/history changed: ' + name)
    for group in ('files', 'historical_artifacts'):
        for name, expected in read(engineering)[group].items():
            require(sha(WORKSPACE / name) == expected, 'Engineering baseline changed: ' + name)
    expected_sources = {str(Path(__file__).with_name(n).relative_to(WORKSPACE)) for n in (
        'prepare_semantic_blind.py', 'semantic_blind_annotation.html',
        'semantic_annotation_gate.py', 'test_semantic_annotation_gate.py')}
    require(set(protocol['sources']) == expected_sources, 'Preparation source manifest incomplete')
    for name, expected in protocol['sources'].items():
        require(sha(WORKSPACE / name) == expected, 'Preparation source changed: ' + name)
    dataset_sha = sha(path / 'dataset.json')
    require(dataset_sha == protocol['dataset_sha256'] == blind['dataset_sha256'], 'Dataset identity mismatch')
    require(dataset['phase'] == 'unlabelled_before_predictions', 'Packet already contains evaluated state')
    require(protocol['phase'] == 'awaiting_two_independent_human_annotations', 'Unexpected protocol state')
    require(protocol['new_model_calls'] == protocol['new_physical_rollouts'] == 0, 'Preparation must not call models or executors')
    require(protocol['gold_labels_available'] is False and protocol['predictions_generated'] is False,
            'Predictions or labels cannot be prepopulated')
    cases = dataset['cases']
    require(len(cases) == protocol['case_count'] == 40, 'Unexpected case count')
    require(sum(len(c['context']['task_updates']) for c in cases) == protocol['report_count'] == 48,
            'Unexpected report count')
    require(len({c['case_id'] for c in cases}) == len(cases), 'Duplicate case IDs')
    expected_blind = [{'case_id': c['case_id'], 'visible': semantic_input(c['context'])} for c in cases]
    require(blind['cases'] == expected_blind, 'Blind UI differs from evaluation inputs')
    coverage = read(path / 'design_coverage.json')
    require(coverage['gold_labels'] is None, 'Author labels are not human gold')
    require(set(coverage['case_membership']) == {c['case_id'] for c in cases}, 'Incomplete coverage mapping')
    require(dict(Counter(coverage['case_membership'].values())) == coverage['intended_families'], 'Coverage mismatch')
    require(len(coverage['intended_families']) == 10 and set(coverage['intended_families'].values()) == {4},
            'Design coverage is not balanced')
    page = (path / 'annotate.html').read_text()
    match = re.search(r'<script id="packet" type="application/json">(.*?)</script>', page, re.S)
    require(match is not None and json.loads(match.group(1)) == blind, 'Embedded annotation inputs differ')
    return {'audit': 'passed', 'cases': 40, 'reports': 48, 'designed_families': 10,
            'dataset_sha256': dataset_sha, 'gold_available': False, 'predictions_generated': False,
            'rule_and_text_authorship_independent': False,
            'human_independence_verified': False, 'new_model_calls': 0, 'new_physical_rollouts': 0}


def validate_annotations(value, dataset, dataset_sha):
    require(isinstance(value, dict) and set(value) == {
        'schema_version', 'dataset_sha256', 'annotator_id', 'attestation', 'complete', 'annotations'},
        'Invalid annotation envelope')
    require(type(value['schema_version']) is int and value['schema_version'] == 1, 'Unsupported annotation schema')
    require(value['dataset_sha256'] == dataset_sha and value['complete'] is True, 'Wrong dataset or incomplete annotation')
    require(isinstance(value['annotator_id'], str) and re.fullmatch(r'[A-Za-z0-9_-]{1,40}', value['annotator_id']) is not None,
            'Use a short anonymous ASCII annotator ID')
    require(value['attestation'] == {'human': True, 'no_predictions_seen': True, 'independent': True},
            'Independent human/blind attestation required')
    require(all(type(v) is bool for v in value['attestation'].values()), 'Attestation must use booleans')
    annotations = value['annotations']
    require(isinstance(annotations, list), 'Annotations must be a list')
    expected = {c['case_id']: c['context'] for c in dataset['cases']}
    by_id = {}
    for row in annotations:
        require(isinstance(row, dict) and set(row) == {'case_id', 'extraction'}, 'Invalid annotation row')
        key = row['case_id']
        require(isinstance(key, str) and key in expected and key not in by_id, 'Unknown or duplicate case')
        try:
            by_id[key] = validate_handoff_extraction(row['extraction'], expected[key])
        except Exception as e:
            raise AnnotationBlocked(key + ': invalid schema/quote/reference: ' + str(e)) from e
    require(set(by_id) == set(expected), 'Every case must be independently annotated')
    return by_id


def semantic_labels(extraction):
    rows = []
    for claim in sorted(extraction['claims'], key=lambda c: c['message_id']):
        row = {k: claim[k] for k in ('message_id', 'scope')}
        row['references'] = sorted(claim['references'])
        for dimension in ('permission', 'readiness'):
            opinion = claim[dimension]
            row[dimension] = {'content': opinion['content'], 'tense': opinion['tense'],
                              'supersedes': sorted(opinion['supersedes'])}
        rows.append(row)
    return rows


def compare_humans(first, second, dataset, dataset_sha):
    a = validate_annotations(first, dataset, dataset_sha)
    b = validate_annotations(second, dataset, dataset_sha)
    require(first['annotator_id'] != second['annotator_id'], 'Two distinct human annotator IDs required')
    disagreements = [key for key in a if semantic_labels(a[key]) != semantic_labels(b[key])]
    counts = {d: dict(Counter(extraction['claims'][i][d]['content'] for extraction in a.values()
                             for i in range(len(extraction['claims'])))) for d in ('permission', 'readiness')}
    return {'evaluation_ready': not disagreements,
            'phase': 'human_disagreement_requires_resolution' if disagreements else 'human_labels_validated_before_predictions',
            'case_count': len(a), 'disagreement_cases': disagreements,
            'annotator_ids': [first['annotator_id'], second['annotator_id']],
            'content_distribution_first_annotator': counts,
            'independence': 'Self-attested human independence; cannot be technically established.',
            'gold': None if disagreements else [{'case_id': key, 'extraction': deepcopy(a[key])} for key in a]}


def check(path, first=None, second=None):
    audit = audit_packet(path)
    if first is None or second is None:
        return {'evaluation_ready': False, 'phase': 'awaiting_two_independent_human_annotations',
                'missing_annotations': [label for label, p in (('A', first), ('B', second)) if p is None],
                'packet_audit': audit, 'new_model_calls': 0, 'new_physical_rollouts': 0}
    result = compare_humans(read(first), read(second), read(Path(path) / 'dataset.json'), audit['dataset_sha256'])
    result['packet_audit'] = audit
    result['annotation_sha256'] = {'A': sha(first), 'B': sha(second)}
    result['new_model_calls'] = result['new_physical_rollouts'] = 0
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet')
    parser.add_argument('--a')
    parser.add_argument('--b')
    parser.add_argument('--output')
    args = parser.parse_args()
    try:
        result = check(args.packet, args.a, args.b)
    except AnnotationBlocked as e:
        result = {'evaluation_ready': False, 'phase': 'annotation_validation_failed', 'reason': str(e),
                  'new_model_calls': 0, 'new_physical_rollouts': 0}
    if args.output:
        target = Path(args.output).resolve()
        require(target.parent == ROOT / 'outputs/reorganized', 'Audit output must not overwrite a frozen packet')
        with target.open('x') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result['evaluation_ready']:
        sys.exit(2 if result['phase'] == 'annotation_validation_failed' else 3)
