"""Regression checks for full rs_garden preservation and causal cooperation."""
import json
import unittest
from pathlib import Path
import sys
import numpy as np
import mujoco

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from run_expanded import GardenCollisionGrid
import expanded_garden as garden

class ExpandedGardenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model,cls.manifest=garden.build()
        cls.data=mujoco.MjData(cls.model)
        mujoco.mj_forward(cls.model,cls.data)

    def test_all_indoor_and_outdoor_assets_preserved(self):
        import xml.etree.ElementTree as ET
        source=ET.parse(garden.SOURCE).getroot()
        target=ET.parse(garden.OUTPUT).getroot()
        src={x.get('name') for x in source.findall('./worldbody/body')}
        dst={x.get('name') for x in target.findall('./worldbody/body')}
        self.assertEqual(src-dst,set(self.manifest['removed_for_filming']))
        self.assertEqual(len(src-dst),6)
        self.assertTrue(any(n.startswith('tree_') for n in dst))
        self.assertTrue(any(n.startswith('sofa_') for n in dst))
        self.assertTrue(any(n.startswith('rail_fence_') for n in dst))
        self.assertGreaterEqual(self.model.nmesh,350)
        self.assertTrue(any((self.model.geom(i).name or '').startswith('garden_collision_walls_')
                            for i in range(self.model.ngeom)))

    def test_routes_cross_only_real_door_and_avoid_obstacles(self):
        bounds=(-8.,-16.,8.,17.)
        for radius,start,goal in ((.36,garden.R1_START,garden.R1_DOCK),
                                  (.44,garden.SPOT_START,garden.SPOT_DOCK)):
            grid=GardenCollisionGrid.from_mujoco(self.model,self.data,bounds,radius=radius)
            route=grid.plan(start,goal)
            self.assertTrue(grid.audit(route)['segments_free'])
        self.assertGreater(np.linalg.norm(garden.R1_START-garden.R1_DOCK),5.)
        self.assertLess(garden.R1_START[1],0)
        self.assertTrue(garden.R1_START[1]>-6>garden.R1_DOCK[1])
        self.assertFalse(grid.segment_free((-4.2,-7.4),(3.2,-7.4)))

    def test_physics_evidence_is_causally_gated(self):
        result=json.loads((HERE/'expanded/result.json').read_text())
        self.assertTrue(result['success'])
        self.assertEqual(result['bt_index']['r1'],len(result['behavior_trees']['r1']))
        self.assertEqual(result['bt_index']['spot'],len(result['behavior_trees']['spot']))
        events={e['event']:e['t'] for e in result['events']}
        self.assertLess(events['r1_navigation_arrived'],events['spot_inspect_and_deliver_arrived'])
        self.assertLess(events['spot_inspect_and_deliver_arrived'],events['wait_for_spot_loaded_arrival_satisfied'])
        self.assertLess(events['wait_for_spot_loaded_arrival_satisfied'],events['r1_grasp_start'])
        self.assertGreater(result['r1_lift_contact_samples']['left'],4)
        self.assertTrue(result['stable_support_last_1s'])
        self.assertEqual(result['behavior_trees']['r1'][2],'r1_left_arm_contact')
        self.assertNotIn('right',result['r1_lift_contact_samples'])
        self.assertEqual(result['wall_furniture_contact_sample_counts'],{'r1':0,'spot':0})

if __name__=='__main__':unittest.main()
