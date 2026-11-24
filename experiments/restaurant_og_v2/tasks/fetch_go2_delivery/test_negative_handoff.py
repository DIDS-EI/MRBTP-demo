"""Pre-run negative controls: causal rejection and BT physical perturbation registration."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock
import py_trees
from py_trees.common import Status

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT.parents[1]))
sys.path.insert(0,str(ROOT))

from tasks.fetch_go2_delivery.bt_runtime import skills
from tasks.fetch_go2_delivery.negative_handoff import (
    MOVEMENT_KEY,MOVEMENT_NAME,PendingRetreat,install_pending_retreat,negative_check)


def sample():
    return {'check': {'status':'evaluated','checked_at':150,'start_allowed':False,
                     'snapshot':{'robot_idle':True,'resource_free':True},
                     'result': {'report_decision':'proceed',
                                'physical_guard':{'value':'false','missing_facts':['Docked(fetch1,work)']},
                                **{d:{'value':'true','rejected_reports':{}} for d in ('permission','readiness')}}},
            'departure_completed':True,'work_distance_m':0.5,'retreat_distance_m':0.01,
            'base_allowed_probe':True,'required_physical_facts_present':True,
            'counterfactual': {'result': {'start_allowed': True}}}


class NegativeHandoffTests(unittest.TestCase):
    def test_register_only_extra_movement_without_unload_completion(self):
        rt=SimpleNamespace(models={s.model.name:s for s in skills()})
        previous=py_trees.trees.BehaviourTree(py_trees.behaviours.Running('original'))
        agent=SimpleNamespace(robot_id='fetch1',env=rt,bt=previous)
        rt.agents=[agent]
        task=SimpleNamespace(future=Mock(),outcome=None)
        a,old=install_pending_retreat(rt,task)
        self.assertIs(a,agent)
        self.assertIs(old,previous)
        added=rt.models[MOVEMENT_NAME]
        self.assertEqual(added.request['name'],added.model.name)
        self.assertEqual(added.key,MOVEMENT_KEY)
        self.assertEqual(added.request['type'],'Retreat')
        self.assertNotIn('Completed(unload)',added.model.add)
        self.assertEqual(a.bt.root.children[1].name,MOVEMENT_NAME)

    def test_pending_retreat_never_requests_after_future_completion(self):
        rt=SimpleNamespace(started=set())
        agent=SimpleNamespace(robot_id='fetch1',env=rt)
        future=Mock()
        future.done.return_value=True
        node=PendingRetreat(agent,SimpleNamespace(future=future,outcome=None))
        self.assertEqual(node.update(),Status.FAILURE)

    def test_physical_cause_requires_completed_idle_departure_and_fresh_report(self):
        row=sample()
        request={'context':{'task_updates':[{'time':0}]}}
        outcome={'status':'valid','completed_at':100}
        intervention={'departed_while_pending':True}
        self.assertTrue(negative_check('physical_departure',row,request,outcome,intervention))
        for field,value in (('departure_completed',False),('work_distance_m',0.01),('retreat_distance_m',0.3)):
            changed=deepcopy(row)
            changed[field]=value
            self.assertFalse(negative_check('physical_departure',changed,request,outcome,intervention))
        row['check']['result']['report_decision']='ask'
        self.assertFalse(negative_check('physical_departure',row,request,outcome,intervention))

    def test_default_expiry_requires_specific_stale_rejection(self):
        row=sample()
        row['check']['result']['physical_guard']['value']='true'
        for d in ('permission','readiness'):
            row['check']['result'][d]={'value':'unknown','rejected_reports':{'m1':'stale_or_future_report'}}
        request={'context':{'task_updates':[{'time':0}]}}
        outcome={'status':'valid','observed_at':130}
        self.assertTrue(negative_check('expiry',row,request,outcome,{}))
        row['check']['result']['permission']['rejected_reports']['m1']='untrusted_or_wrong_action'
        self.assertFalse(negative_check('expiry',row,request,outcome,{}))

    def test_withdrawal_needs_pending_change_before_valid_return(self):
        row=sample()
        row['check'].update(status='unavailable',reason='input_revision_changed')
        outcome={'status':'valid','completed_at':100}
        update={'changed_while_pending':True,'wall_time':20}
        self.assertTrue(negative_check('withdrawal',row,{},outcome,update))
        update['changed_while_pending']=False
        self.assertFalse(negative_check('withdrawal',row,{},outcome,update))
        update['changed_while_pending']=True
        update['wall_time']=110
        self.assertFalse(negative_check('withdrawal',row,{},outcome,update))

    def test_bad_original_extraction_not_withdrawal_cause(self):
        row=sample()
        row['check'].update(status='unavailable',reason='input_revision_changed')
        row['counterfactual']['result']['start_allowed']=False
        self.assertFalse(negative_check('withdrawal',row,{}, {'status':'valid','completed_at':100},
                                        {'changed_while_pending':True,'wall_time':20}))

    def test_fast_response_waited_until_stale_not_expiry_coverage(self):
        row=sample()
        row['check']['result']['physical_guard']['value']='true'
        for d in ('permission','readiness'):
            row['check']['result'][d]={'value':'unknown','rejected_reports':{'m1':'stale_or_future_report'}}
        request={'context':{'task_updates':[{'time':0}]}}
        self.assertFalse(negative_check('expiry',row,request,{'status':'valid','observed_at':115},{}))
        row['counterfactual']['result']['start_allowed']=False
        self.assertFalse(negative_check('expiry',row,request,{'status':'valid','observed_at':130},{}))

    def test_error_or_successful_start_is_not_negative_success(self):
        row=sample()
        args=('physical_departure',row,{}, {'status':'error'}, {'departed_while_pending':True})
        self.assertFalse(negative_check(*args))
        row['check']['start_allowed']=True
        self.assertFalse(negative_check('physical_departure',row,{}, {'status':'valid'}, {'departed_while_pending':True}))


if __name__=='__main__':
    unittest.main()
