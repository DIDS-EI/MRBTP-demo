"""Synthetic development fixtures for blind annotation admission, not diagnostic gold."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1]))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import ACTION
from tasks.fetch_go2_delivery.semantic_annotation_gate import (
    AnnotationBlocked, check, compare_humans, validate_annotations,
)


def fixture():
    context = {'request_id': 'dev', 'robot': 'fetch1', 'time': 100,
               'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'],
               'task_updates': [{'id': 'dev-m1', 'time': 90, 'speaker': 'go2',
                                 'message': 'parcel 在 goal 当前允许卸货，接收准备已经完成。',
                                 'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}]}
    dataset = {'cases': [{'case_id': 'dev', 'context': context}]}
    value = {'schema_version': 1, 'dataset_sha256': 'development-only', 'annotator_id': 'A',
             'attestation': {'human': True, 'no_predictions_seen': True, 'independent': True},
             'complete': True, 'annotations': [{'case_id': 'dev', 'extraction': {
                 'request_id': 'dev', 'claims': [{'message_id': 'dev-m1', 'scope': 'target', 'references': [],
                     'permission': {'content': 'confirm', 'tense': 'current', 'quote': '当前允许卸货', 'supersedes': []},
                     'readiness': {'content': 'confirm', 'tense': 'current', 'quote': '接收准备已经完成', 'supersedes': []}}]}}]}
    return dataset, value


class AnnotationGateTests(unittest.TestCase):
    def test_missing_humans_never_ready(self):
        with patch('tasks.fetch_go2_delivery.semantic_annotation_gate.audit_packet', return_value={'audit': 'passed'}):
            result = check('not_a_real_packet')
        self.assertFalse(result['evaluation_ready'])
        self.assertEqual(result['missing_annotations'], ['A', 'B'])
        self.assertEqual(result['new_model_calls'], 0)

    def test_complete_valid_development_fixture(self):
        dataset, value = fixture()
        self.assertEqual(set(validate_annotations(value, dataset, 'development-only')), {'dev'})

    def test_two_matching_humans_required(self):
        dataset, a = fixture()
        b = deepcopy(a)
        b['annotator_id'] = 'B'
        result = compare_humans(a, b, dataset, 'development-only')
        self.assertTrue(result['evaluation_ready'])
        self.assertEqual(result['disagreement_cases'], [])

    def test_same_annotator_rejected(self):
        dataset, a = fixture()
        with self.assertRaises(AnnotationBlocked):
            compare_humans(a, deepcopy(a), dataset, 'development-only')

    def test_disagreement_blocks_gold(self):
        dataset, a = fixture()
        b = deepcopy(a)
        b['annotator_id'] = 'B'
        b['annotations'][0]['extraction']['claims'][0]['permission']['content'] = 'unconfirmed'
        result = compare_humans(a, b, dataset, 'development-only')
        self.assertFalse(result['evaluation_ready'])
        self.assertEqual(result['disagreement_cases'], ['dev'])
        self.assertIsNone(result['gold'])

    def test_quote_length_not_semantic_disagreement(self):
        dataset, a = fixture()
        b = deepcopy(a)
        b['annotator_id'] = 'B'
        b['annotations'][0]['extraction']['claims'][0]['permission']['quote'] = dataset['cases'][0]['context']['task_updates'][0]['message']
        self.assertTrue(compare_humans(a, b, dataset, 'development-only')['evaluation_ready'])

    def test_fake_quote_rejected(self):
        dataset, a = fixture()
        a['annotations'][0]['extraction']['claims'][0]['permission']['quote'] = '原文没有这句话'
        with self.assertRaises(AnnotationBlocked):
            validate_annotations(a, dataset, 'development-only')

    def test_wrong_dataset_rejected(self):
        dataset, a = fixture()
        with self.assertRaises(AnnotationBlocked):
            validate_annotations(a, dataset, 'different-dataset')

    def test_partial_and_duplicate_cases_rejected(self):
        for mutation in ('empty', 'duplicate'):
            dataset, a = fixture()
            a['annotations'] = [] if mutation == 'empty' else a['annotations'] * 2
            with self.assertRaises(AnnotationBlocked):
                validate_annotations(a, dataset, 'development-only')

    def test_agent_or_nonblind_declaration_rejected(self):
        for declaration in ('human', 'no_predictions_seen', 'independent'):
            dataset, a = fixture()
            a['attestation'][declaration] = False
            with self.assertRaises(AnnotationBlocked):
                validate_annotations(a, dataset, 'development-only')

    def test_integer_attestation_cannot_impersonate_boolean(self):
        dataset, a = fixture()
        a['attestation']['human'] = 1
        with self.assertRaises(AnnotationBlocked):
            validate_annotations(a, dataset, 'development-only')

    def test_absent_fields_must_be_empty(self):
        dataset, a = fixture()
        a['annotations'][0]['extraction']['claims'][0]['readiness']['content'] = 'absent'
        with self.assertRaises(AnnotationBlocked):
            validate_annotations(a, dataset, 'development-only')

    def test_cannot_invent_reference(self):
        dataset, a = fixture()
        a['annotations'][0]['extraction']['claims'][0]['references'] = ['missing']
        with self.assertRaises(AnnotationBlocked):
            validate_annotations(a, dataset, 'development-only')

    def test_missing_annotation_cli_has_nonzero_exit(self):
        import runpy
        script = Path(__file__).with_name('semantic_annotation_gate.py')
        with patch.object(sys, 'argv', [str(script), 'not_real']), patch('builtins.print'):
            with patch('tasks.fetch_go2_delivery.handoff_contract.validate_handoff_extraction'):
                with self.assertRaises(SystemExit) as raised:
                    with patch('pathlib.Path.read_text', side_effect=AnnotationBlocked('missing packet')):
                        runpy.run_path(str(script), run_name='__main__')
        self.assertEqual(raised.exception.code, 2)

    def test_annotation_input_not_mutated(self):
        dataset, a = fixture()
        original = deepcopy((dataset, a))
        validate_annotations(a, dataset, 'development-only')
        self.assertEqual((dataset, a), original)


if __name__ == '__main__':
    unittest.main()
