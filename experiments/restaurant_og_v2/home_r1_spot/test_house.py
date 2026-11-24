"""只读上游资产；所有测试文件与产物留在当前子目录。"""
import unittest

import mujoco
import numpy as np

from house_demo import (HERE, OBSTACLES, R1_GOAL, R1_START, SCENE,
                        SPOT_GOAL, SPOT_START, build_scene)
import sys
sys.path.insert(0,str(HERE.parent))
from navigation import CollisionGrid


class HouseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_scene()
        cls.model = mujoco.MjModel.from_xml_path(str(SCENE))

    def test_two_astar_paths_are_continuous_and_collision_free(self):
        data=mujoco.MjData(self.model)
        mujoco.mj_forward(self.model,data)
        for radius, start, goal in ((.36, R1_START, R1_GOAL), (.44, SPOT_START, SPOT_GOAL)):
            grid=CollisionGrid.from_mujoco(self.model,data,(-2.50,-1.85,2.55,1.85),radius=radius)
            path=grid.plan(start,goal)
            self.assertGreater(len(path), 3)
            self.assertTrue(grid.audit(path)['segments_free'])
            for point in path:
                self.assertTrue(grid.free(grid.cell(point)), point)
            for a,b in zip(path,path[1:]):
                self.assertLess(np.linalg.norm(a-b), .15)
                for t in np.linspace(0.,1,11):
                    self.assertTrue(grid.free(grid.cell((1-t)*a+t*b)), (a,b,t))

    def test_real_collision_structure_and_open_door(self):
        m = self.model
        self.assertEqual(m.joint("spot_freejoint").type, mujoco.mjtJoint.mjJNT_FREE)
        self.assertEqual(m.joint("base_x").type, mujoco.mjtJoint.mjJNT_SLIDE)
        self.assertTrue(all(m.geom(name).contype > 0 for name, *_ in OBSTACLES))
        self.assertTrue(all(m.geom(name+"_collision").contype > 0 for name in
                            ("base_link", "head_link", "torso_link2", "left_arm_link3", "right_arm_link5")))
        self.assertFalse(any("roof" in (m.geom(i).name or "").lower() for i in range(m.ngeom)))
        self.assertEqual(sum((m.geom(i).name or '').startswith('rs_') for i in range(m.ngeom)),4)
        self.assertEqual(m.geom('living_sofa').contype,3)
        doorway = (.75, .15)
        for _, x, y, hx, hy, _, _ in OBSTACLES:
            self.assertFalse(abs(doorway[0]-x)<hx and abs(doorway[1]-y)<hy)
        self.assertGreater(float(np.linalg.norm(R1_START-SPOT_START)), 1.)
        self.assertTrue((HERE / "house.xml").exists())

    def test_planner_never_opens_virtual_gap_through_partition(self):
        # A planning-only crossing regression, not a claim that either robot
        # physically crossed the doorway in the recorded service rollout.
        data=mujoco.MjData(self.model)
        mujoco.mj_forward(self.model,data)
        grid=CollisionGrid.from_mujoco(self.model,data,(-2.50,-1.85,2.55,1.85),radius=.34)
        src=np.array([-.9,-.85]);dst=np.array([1.7,-.98])
        self.assertFalse(grid.segment_free(src,dst))
        path=grid.plan(src,dst)
        self.assertTrue(grid.audit(path)['segments_free'])
        self.assertGreater(grid.audit(path)['length_m'],np.linalg.norm(dst-src)+.5)


if __name__ == "__main__":
    unittest.main()
