"""Acceptance tests for the restaurant fork and its honest boundaries."""
from pathlib import Path
import sys,json,hashlib,unittest,numpy as np,mujoco
HERE=Path(__file__).resolve().parent;BASE=HERE/'baseline'
sys.path.insert(0,str(BASE));sys.path.insert(0,str(HERE));sys.dont_write_bytecode=True
from build import config,task_spec,restaurant_xml
from runtime import safety_report
import backends.mujoco_hetero.world as world_module
world_module.build=restaurant_xml
from backends.mujoco_hetero.backend import HeteroBackend

TASKS=tuple(t['id'] for t in config()['tasks'])


class RestaurantAcceptance(unittest.TestCase):
    def test_01_three_signed_physics_results(self):
        for task in TASKS:
            with self.subTest(task=task):
                out=HERE/'outputs'/task;r=json.loads((out/'result.json').read_text())
                self.assertTrue(r['success'],r['failure_reason']);self.assertEqual(r['status'],'PHYSICS_VALIDATED')
                self.assertTrue(set(r['goal'])<=set(r['final']))
                self.assertFalse(r['metrics']['forbidden_contacts'])
                self.assertTrue(r['runtime_qpos_readonly'])
                self.assertTrue(r['postflight_route']['all_footprint_samples_inside'])
                self.assertEqual(r['postflight_route']['forbidden_contact_count'],0)
                for name,digest in r['source_sha256'].items():
                    self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(),digest,name)
                for name,digest in r['evidence_sha256'].items():
                    self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(),digest,name)
                for name,digest in r['external_asset_sha256'].items():
                    self.assertEqual(hashlib.sha256(Path(name).read_bytes()).hexdigest(),digest,name)

    def test_02_restaurant_geometry_present_and_noninterfering(self):
        for task in TASKS:
            m=mujoco.MjModel.from_xml_path(str(HERE/'outputs'/task/'scene.xml'))
            names=[m.geom(i).name or '' for i in range(m.ngeom)]
            restaurant=[n for n in names if n.startswith('restaurant_')]
            self.assertGreater(len(restaurant),100)
            self.assertIn('restaurant_table4_top',restaurant)
            r=json.loads((HERE/'outputs'/task/'result.json').read_text())
            self.assertTrue(r['safety_preflight']['route_clear'])
            self.assertTrue(r['safety_preflight']['work_zone_free'])
            self.assertFalse(r['safety_preflight']['initial_restaurant_contacts'])

    def test_03_declared_and_observed_initial_are_equal(self):
        for task in TASKS:
            x=json.loads((HERE/'outputs'/task/'task_and_actions.json').read_text())
            self.assertEqual(set(x['declared_initial']),set(x['observed_initial']))

    def test_04_one_tree_per_robot_and_owned_actions(self):
        for task in TASKS:
            x=json.loads((HERE/'outputs'/task/'task_and_actions.json').read_text());scenario=x['scenario']
            self.assertEqual(x['robot_count'],len(scenario['robots']))
            for r in scenario['robots']:
                self.assertTrue((HERE/'outputs'/task/(r['id']+'.bt')).is_file())
                self.assertTrue(all(a['name'].split('(',1)[1].startswith(r['id']+',') for a in x['action_models'][r['id']]))

    def test_05_blocked_restaurant_route_is_rejected(self):
        spec=task_spec('restaurant_go2_service');env=HeteroBackend(spec)
        gid=env.world.model.geom('restaurant_main_bar').id
        env.world.model.geom_pos[gid,:2]=[.60,0]
        mujoco.mj_forward(env.world.model,env.world.data)
        report=safety_report(env)
        self.assertFalse(report['route_clear'])
        self.assertLess(report['minimum_centerline_clearance_after_radius_m'],0)

    def test_06_drone_initially_landed_and_rotors_stopped(self):
        p=HERE/'outputs/restaurant_drone_service'
        r=json.loads((p/'result.json').read_text())
        self.assertTrue(r['safety_preflight']['rotors_stopped_initial'])
        z=np.load(HERE/'outputs/restaurant_drone_service/trajectory.npz')
        m=mujoco.MjModel.from_xml_path(str(HERE/'outputs/restaurant_drone_service/scene.xml'))
        aids=[m.actuator(f'drone_thrust{i}').id for i in range(1,5)]
        self.assertLess(np.max(np.abs(z['ctrl'][0,aids])),1e-9)
        self.assertGreater(np.max(z['ctrl'][:,aids]),1)
        self.assertLess(np.max(np.abs(z['ctrl'][-1,aids])),1e-8)
        events=json.loads((p/'events.json').read_text())
        gates=[e for e in events if e.get('event')=='restaurant_safety_gate']
        self.assertEqual([e['action'] for e in gates],['Load','Unload'])
        self.assertTrue(all(e['passed'] and e['rotors_stopped'] and e['carrier_supported'] for e in gates))

    def test_07_copy_snapshot_and_original_are_unchanged(self):
        manifest=json.loads((HERE/'COPY_MANIFEST.json').read_text())
        for item in manifest['items']:
            digest=item['sha256']
            self.assertEqual(hashlib.sha256(Path(item['source']).read_bytes()).hexdigest(),digest)
            self.assertEqual(hashlib.sha256((HERE/item['copy']).read_bytes()).hexdigest(),digest)

    def test_08_no_claim_of_full_table_navigation(self):
        layout=config()
        self.assertEqual(layout['status'],'PHYSICS_VALIDATED_CENTRAL_WORKCELL__TABLE_NAV_PENDING')
        # Runtime results validate the central workcell inside the restaurant,
        # while the configuration keeps the service-table semantic disclaimer.
        for task in layout['tasks']:
            self.assertTrue(any('服务台' in v for v in task['station_labels'].values()))
            result=json.loads((HERE/'outputs'/task['id']/'result.json').read_text())
            self.assertTrue(any('完整绕桌导航' in line for line in result['limitations']))


if __name__=='__main__':
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RestaurantAcceptance))
    result={'tests_run':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'success':r.wasSuccessful(),
            'failed':[{'name':str(t),'details':e} for t,e in r.failures+r.errors]}
    (HERE/'outputs/test_report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if r.wasSuccessful() else 1)
