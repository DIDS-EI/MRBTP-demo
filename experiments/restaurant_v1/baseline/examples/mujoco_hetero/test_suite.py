"""Heterogeneous physical/BT acceptance tests; negative tests never replace rollouts."""
from pathlib import Path
import sys
import json
import hashlib
import copy
import math
import time
import unittest
import numpy as np
import mujoco

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
from backends.mujoco_hetero.backend import HeteroBackend
from backends.mujoco_hetero.scene import load_spec
from core.envs.mujoco_hetero.models import models
from core.interfaces import SimBackend,make_backend


class HeterogeneousAcceptance(unittest.TestCase):
    def test_01_three_real_rollouts_and_source_provenance(self):
        for task,count,actions in [('fetch_go2',3,3),('spot_terrain',2,2),('drone_airlift',3,3)]:
            with self.subTest(task=task):
                p=ROOT/'outputs/mujoco_hetero'/task
                r=json.loads((p/'result.json').read_text())
                self.assertTrue(r['success'],r['failure_reason'])
                self.assertEqual(r['robot_count'],count)
                self.assertEqual(len(r['metrics']['completed_actions']),actions)
                self.assertTrue(set(r['goal'])<=set(r['final']))
                self.assertFalse(r['metrics']['forbidden_contacts'])
                for name,digest in r['source_sha256'].items():
                    self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),digest)
                self.assertLess(r['metrics']['max_grasp_slip_m'],.012)
                self.assertLess(r['metrics']['max_loaded_contact_penetration_m'],.002)
                self.assertLess(r['metrics']['max_cargo_step_m'],.003)
                for action in r['metrics']['completed_actions']:
                    if action['name'].startswith(('Load','Unload')):
                        self.assertGreater(action['dual_samples'],100)
                        self.assertGreater(action['lift'],.09)
                        self.assertLessEqual(action['max_force_gap'],.02001)
                for robot in r['bt_ticks']:
                    self.assertGreater(r['bt_ticks'][robot],100)
                    self.assertTrue((p/(robot+'.bt')).is_file())

    def test_02_original_robot_identities_and_tree_ownership(self):
        expected={'fetch_go2':{'fetch':2,'go2':1},'spot_terrain':{'spot':1,'fetch':1},'drone_airlift':{'fetch':2,'drone':1}}
        for task,kinds in expected.items():
            e=HeteroBackend(task);e.plan()
            actual={k:list(e.world.kind.values()).count(k) for k in set(e.world.kind.values())}
            self.assertEqual(actual,kinds)
            self.assertEqual(len({id(a.bt) for a in e.agents}),len(e.agents))
            for a in e.agents:
                leaves=[n for n in a.bt.root.iterate() if type(n).__name__ in ('Load','Unload','WalkLoaded','FlyLoaded')]
                self.assertTrue(leaves)
                self.assertTrue(all(n.args[0]==a.robot_id for n in leaves))

    def test_03_models_grounded_and_disjoint(self):
        for task in ('fetch_go2','spot_terrain','drone_airlift'):
            spec=load_spec(task)
            for a,m in models(spec):
                self.assertFalse(m.pre&m.add)
                self.assertFalse(m.add&m.del_set)
                self.assertIn(a['robot'],[r['id'] for r in spec['robots']])
                if a['type']=='WalkLoaded':self.assertIn(spec['kind'],('go2','spot'))
                if a['type']=='FlyLoaded':self.assertEqual(spec['kind'],'drone')

    def test_04_factory_initial_and_state_write_guard(self):
        e=make_backend('mujoco_hetero',scene='drone_airlift')
        self.assertIsInstance(e,SimBackend)
        self.assertEqual(set(e.spec['initial']),e.get_initial_state())
        with self.assertRaises(ValueError):e.world.data.qpos[0]=0
        with self.assertRaises(ValueError):e.world.data.qvel[0]=0
        self.assertEqual(e.world.model.nmocap,0)
        self.assertFalse(any(x==mujoco.mjtEq.mjEQ_WELD for x in e.world.model.eq_type))
        np.testing.assert_array_equal(e.world.data.xfrc_applied,0)
        np.testing.assert_array_equal(e.world.data.qfrc_applied,0)
        e.reset();self.assertFalse(e.world.data.qpos.flags.writeable)

    def test_05_no_tree_no_task_and_no_autonomous_navigation(self):
        e=HeteroBackend('drone_airlift')
        before=e.world.data.xpos[e.world.base].copy()
        with self.assertRaises(RuntimeError):e.step()
        for _ in range(100):e.world.step()
        self.assertLess(np.linalg.norm(e.world.data.xpos[e.world.base]-before),.002)
        self.assertFalse(e.world.metrics['completed_actions'])
        spec=copy.deepcopy(load_spec('drone_airlift'))
        drone=next(r for r in spec['robots'] if r['kind']=='drone')
        drone['base'][0]+=.08
        e=HeteroBackend(spec)
        self.assertIn('Initial physical state',e.world.failure_reason)
        self.assertGreater(e.world.data.xpos[e.world.base,0],.30)

    def test_06_disabled_carrier_tree_prevents_delivery(self):
        e=HeteroBackend('drone_airlift');e.plan()
        next(a for a in e.agents if a.robot_id=='drone').bt.tick=lambda:None
        for _ in range(2600):
            e.step()
            if e.world.failure_reason:break
        self.assertIsNone(e.world.failure_reason)
        self.assertEqual(len(e.world.metrics['completed_actions']),1)
        self.assertIn('On(parcel,drone)',e.state)
        self.assertIn('Docked(drone,pickup)',e.state)
        self.assertFalse(e.success())

    def test_07_preemption_freezes_actual_world(self):
        e=HeteroBackend('fetch_go2');e.plan();e.step()
        a=next(a for a in e.agents if a.robot_id=='fetch0');a.bt.tick=lambda:None
        e.step();self.assertIn('no longer requested',e.world.failure_reason)
        q=e.world.data.qpos.copy();t=e.world.sim_time
        for _ in range(20):e.step();e.world.step()
        self.assertEqual(e.world.sim_time,t)
        np.testing.assert_array_equal(e.world.data.qpos,q)

    def test_08_wrong_robot_cannot_command_other(self):
        e=HeteroBackend('fetch_go2');e.plan()
        leaf=next(n for n in e.agents[-1].bt.root.iterate() if type(n).__name__=='Unload')
        leaf.bind_agent(e.agents[0]);leaf.update()
        self.assertIn('another robot',e.world.failure_reason)
        self.assertFalse(e.success())

    def test_09_finish_cannot_bypass_physical_postconditions(self):
        e=HeteroBackend('drone_airlift');e.plan();e.step()
        e.world.finish()
        self.assertIn('contract failed',e.world.failure_reason)
        self.assertFalse(e.world.metrics['completed_actions'])
        self.assertFalse(e.success())

    def test_10_physical_one_finger_open_fault_fails(self):
        e=HeteroBackend('drone_airlift');e.plan()
        for _ in range(1500):
            e.step()
            if e.world.job and e.world.job['phase']=='transfer':break
        self.assertIsNone(e.world.failure_reason)
        self.assertEqual(e.world.job['phase'],'transfer')
        # Physical fault injection via an actual finger actuator target, not
        # editing observed predicates or object state.
        e.world.controllers['fetch0'].grip_target[0]=.05
        for _ in range(300):
            e.step()
            if e.world.failure_reason:break
        self.assertIsNotNone(e.world.failure_reason)
        self.assertFalse(e.success())

    def test_11_feet_really_cross_barrier(self):
        p=ROOT/'outputs/mujoco_hetero/spot_terrain'
        r=json.loads((p/'result.json').read_text());z=np.load(p/'trajectory.npz')
        m=mujoco.MjModel.from_xml_path(str(p/'scene.xml'));d=mujoco.MjData(m)
        d.qpos[:]=z['qpos'][-1];d.qvel[:]=z['qvel'][-1];mujoco.mj_forward(m,d)
        for name in ('spot_FL','spot_FR','spot_HL','spot_HR'):
            self.assertGreater(d.geom_xpos[m.geom(name).id,0],.48)
            self.assertGreater(r['metrics']['foot_liftoffs'][name],5)
        self.assertLess(np.linalg.norm(d.xpos[m.body('spot_body').id,:2]-[.9,0]),.03)
        self.assertLess(r['metrics']['max_foot_penetration_m'],.003)
        self.assertLess(r['metrics']['max_carrier_roll_pitch_rad'],.15)

    def test_12_drone_lands_and_stops_actual_motors(self):
        p=ROOT/'outputs/mujoco_hetero/drone_airlift';z=np.load(p/'trajectory.npz')
        m=mujoco.MjModel.from_xml_path(str(p/'scene.xml'));d=mujoco.MjData(m)
        d.qpos[:]=z['qpos'][-1];d.qvel[:]=z['qvel'][-1];d.ctrl[:]=z['ctrl'][-1];mujoco.mj_forward(m,d)
        ids=[m.actuator(f'drone_thrust{i}').id for i in range(1,5)]
        np.testing.assert_allclose(d.ctrl[ids],0,atol=1e-8)
        self.assertGreater(z['ctrl'][:,ids].max(),1.)
        b=m.body('drone_x2').id;self.assertLess(np.linalg.norm(d.xpos[b]-[1.25,0,.36]),.025)
        self.assertLess(np.linalg.norm(d.qvel[m.jnt_dofadr[m.body_jntadr[b]]:][:6]),.01)


if __name__=='__main__':
    t=time.monotonic();r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(HeterogeneousAcceptance))
    out={'tests_run':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'success':r.wasSuccessful(),'seconds':time.monotonic()-t,
         'failed':[{'name':str(test),'details':err} for test,err in r.failures+r.errors]}
    p=ROOT/'outputs/mujoco_hetero/test_report.json';p.write_text(json.dumps(out,ensure_ascii=False,indent=2))
    raise SystemExit(0 if r.wasSuccessful() else 1)
