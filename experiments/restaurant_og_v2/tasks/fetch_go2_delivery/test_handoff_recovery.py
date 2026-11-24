"""Pre-call tests for fresh identity and native return registration, no network or simulation."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock
import py_trees

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT.parents[1]))
sys.path.insert(0,str(ROOT))

from tasks.fetch_go2_delivery.bt_runtime import skills
from tasks.fetch_go2_delivery.handoff_contract import ACTION,REQUIRED_FACTS
from tasks.fetch_go2_delivery.handoff_recovery import RETURN_KEY,RETURN_NAME,install_return_to_work,renewed_context
from tasks.fetch_go2_delivery.live_handoff import report_context,live_start_check,LimitedUnloadCoordinator
from tasks.fetch_go2_delivery.negative_handoff import MOVEMENT_KEY


def ready_runtime():
    world=SimpleNamespace(sim_time=300.0,observe=lambda:set(REQUIRED_FACTS),jobs={},resources={})
    return SimpleNamespace(world=world,completed=set())


def valid_task(ctx,completed_at):
    report=ctx['task_updates'][0]
    extraction={'request_id':ctx['request_id'],'claims':[{
        'message_id':report['id'],'scope':'target','references':[],
        **{d:{'content':'confirm','tense':'current','quote':report['message'],'supersedes':[]}
           for d in ('permission','readiness')}}]}
    return SimpleNamespace(request={'context':ctx,'submitted_at':ctx['time']},
                           outcome={'status':'valid','completed_at':completed_at,'extraction':extraction})


class HandoffRecoveryTests(unittest.TestCase):
    def test_return_uses_native_navigation_and_verified_departure(self):
        rt=SimpleNamespace(models={s.model.name:s for s in skills()})
        agent=SimpleNamespace(robot_id='fetch1',env=rt,bt=py_trees.trees.BehaviourTree(py_trees.behaviours.Running('Hold')))
        rt.agents=[agent]
        install_return_to_work(rt)
        model=rt.models[RETURN_NAME]
        self.assertEqual(model.key,RETURN_KEY)
        self.assertEqual(model.request['type'],'NavigateDock')
        self.assertEqual(model.request['resources'],['unload_bay'])
        self.assertIn('Completed('+MOVEMENT_KEY+')',model.model.pre)
        self.assertIn('AtBase(fetch1,retreat)',model.model.pre)
        self.assertIn('Docked(fetch1,work)',model.model.add)
        self.assertNotIn('Completed(unload)',model.model.add)
        self.assertEqual(agent.bt.root.children[1].name,RETURN_NAME)
        self.assertIn('AtBase(fetch1,retreat)',model.model.del_set)
        self.assertEqual(len(rt.models),8)

    def test_new_context_has_real_new_message_identity(self):
        for case in ('withdrawal','expiry','physical_departure'):
            old=report_context('recovery-'+case+'-v1',10)
            new=renewed_context(case,50)
            self.assertNotEqual(old['request_id'],new['request_id'])
            self.assertNotEqual(old['task_updates'][0]['id'],new['task_updates'][0]['id'])
            self.assertEqual(new['task_updates'][0]['time'],50)
            self.assertEqual(new['candidate']['name'],ACTION)

    def test_old_result_rejected_even_when_position_restored_and_report_fresh(self):
        old=report_context('recovery-physical_departure-v1',10)
        new=renewed_context('physical_departure',50)
        task=valid_task(old,20)
        self.assertTrue(live_start_check(ready_runtime(),old,task,now=60)['start_allowed'])
        rejected=live_start_check(ready_runtime(),new,task,now=60)
        self.assertFalse(rejected['start_allowed'])
        self.assertEqual(rejected['reason'],'input_revision_changed')

    def test_new_pending_cannot_reuse_previous_permission(self):
        new=renewed_context('withdrawal',50)
        pending=SimpleNamespace(outcome=None)
        base=SimpleNamespace(permit=Mock(return_value=True))
        gate=LimitedUnloadCoordinator(base,pending,new,lambda:60)
        self.assertFalse(gate.permit('fetch1',SimpleNamespace(key='unload'),ready_runtime()))
        base.permit.assert_called_once()

    def test_new_result_usable_only_with_current_physics(self):
        new=renewed_context('expiry',50)
        task=valid_task(new,70)
        rt=ready_runtime()
        self.assertTrue(live_start_check(rt,new,task,now=71)['start_allowed'])
        rt.world.observe=lambda:set(REQUIRED_FACTS)-{'Docked(fetch1,work)'}
        self.assertFalse(live_start_check(rt,new,task,now=71)['start_allowed'])
        rt=ready_runtime()
        self.assertFalse(live_start_check(rt,new,task,now=171)['start_allowed'])

    def test_no_unload_completion_fact_added_by_return(self):
        rt=SimpleNamespace(models={s.model.name:s for s in skills()})
        rt.agents=[SimpleNamespace(robot_id='fetch1',env=rt,bt=None)]
        install_return_to_work(rt)
        self.assertEqual(rt.models[RETURN_NAME].model.add,{'Docked(fetch1,work)','Completed(return_work1)'})


if __name__=='__main__':
    unittest.main()
