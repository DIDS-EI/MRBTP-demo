"""Regression gates for the signed doorstep-to-living-room same-package run."""
import json
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import mujoco
from run_expanded import GardenCollisionGrid
import doorstep_delivery_scene as scene
import doorstep_delivery as task

OUT=scene.OUT

class DoorstepRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=mujoco.MjModel.from_xml_path(str(scene.SCENE))
        cls.data=mujoco.MjData(cls.model)
        mujoco.mj_forward(cls.model,cls.data)

    def test_actual_door_panels_removed_walls_and_yard_retained(self):
        src={x.get('name') for x in ET.parse(scene.prior.SOURCE).getroot().find('worldbody').findall('body')}
        dst={x.get('name') for x in ET.parse(scene.SCENE).getroot().find('worldbody').findall('body')}
        self.assertEqual(src-dst,{
            'door_lvgliq_0','door_ktydvs_0','gate_wvbxij_0',
            'ceilings_dokjhl_0','ceilings_nchffa_0','ceilings_nzmqsb_0',
            'ceilings_tsfxuu_0','ceilings_xizeag_0','roof_cpxkyn_0'})
        self.assertTrue(any(x.startswith('walls_') for x in dst))
        self.assertTrue(any(x.startswith('tree_') for x in dst))
        self.assertGreaterEqual(self.model.nmesh,350)
        self.assertLess(self.model.joint('spot_payload_slide').id,self.model.njnt)
        self.assertLess(self.model.joint('doorstep_lift_joint').id,self.model.njnt)
        self.assertFalse(any((self.model.body(i).name or '').startswith('spot_arm_link_sh0')
                             for i in range(self.model.nbody)))

    def test_physical_routes_no_virtual_wall_openings(self):
        for rr,a,b in ((.44,scene.START_SPOT,scene.SPOT_DOCK),
                       (.44,scene.SPOT_DOCK,task.RETREAT),
                       (.36,scene.START_R1,task.PRE_DOOR),
                       (.36,task.PRE_DOOR,task.PICK_DOCK),
                       (.36,task.PICK_FINAL,task.PRE_DOOR),
                       (.36,task.PRE_DOOR,task.TABLE_STAND)):
            g=GardenCollisionGrid.from_mujoco(self.model,self.data,task.BOUNDS,radius=rr)
            p=g.plan(a,b)
            self.assertTrue(g.audit(p)['segments_free'])
        # Real gate aperture lies in the measured south fence opening.
        g=GardenCollisionGrid.from_mujoco(self.model,self.data,task.BOUNDS,radius=.44)
        self.assertTrue(g.free(g.cell((-2.45,-15.15))))
        self.assertFalse(g.free(g.cell((-1.0,-15.15))))

    def test_same_free_body_causes_sequential_success(self):
        r=json.loads((OUT/'result.json').read_text())
        self.assertTrue(r['success'],r['label'])
        self.assertEqual(r['bt_status'],{'r1':'SUCCESS','spot':'SUCCESS'})
        self.assertTrue(all(r['bt_index'][name]==len(r['behavior_trees'][name]) for name in ('r1','spot')))
        times={x['event']:x['t'] for x in r['events']}
        for earlier,later in (
            ('spot_garden_gate_to_house_door_arrived','spot_pusher_started'),
            ('spot_package_unloaded_and_lifted','r1_transfer_permission_granted'),
            ('r1_transfer_permission_granted','r1_grasp_start'),
            ('r1_package_grasp_and_lift_confirmed','r1_carry_package_into_living_room_arrived'),
            ('r1_carry_package_into_living_room_arrived','same_package_sustained_on_living_table')):
            self.assertLessEqual(times[earlier],times[later])
        self.assertTrue(all(r['support_samples'][n]>5 for n in
            ('on_tray_initial','on_door','on_living_table','two_pad_lift')))
        self.assertTrue(r['final']['contacts']['living'])
        self.assertFalse(any(r['final']['contacts']['pads']))
        with np.load(OUT/'trajectory.npz') as z:
            self.assertEqual(len(z['time']),len(json.loads((OUT/'bt_trace.json').read_text())))
            self.assertEqual(z['qpos'].shape[1],self.model.nq)
            box=z['box']
            speed=np.linalg.norm(np.diff(box,axis=0),axis=1)
            self.assertLess(float(speed.max()),.12)
            self.assertLess(float(np.linalg.norm(box[-1,:2]-scene.TARGET_TABLE)),.14)

if __name__=='__main__':unittest.main()
