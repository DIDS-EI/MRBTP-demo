"""Validate native demo clocks, immutable evidence and honest time limits."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
import ast

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True
from demos.runners import run
from scenes.base import OUTPUT_ROOT

class Tests(unittest.TestCase):
    def test_limits_and_new_output(self):
        for name in ('spot_manipulation','r1_manipulation'):
            out=Path(tempfile.mkdtemp(prefix=name+'_limit_',dir=OUTPUT_ROOT))
            r=run(name,out,seconds=.5)
            self.assertFalse(r.get('success',r.get('passed',False)))
            self.assertLessEqual(r.get('simulated_seconds',r.get('simulation_seconds',0)),.51)
            self.assertEqual(r['physics_steps'],250)
            self.assertTrue(r['frozen_controller_hashes_unchanged'])
            self.assertFalse(r['historical_trajectory_reused'])
            with self.assertRaises(FileExistsError):run(name,out,seconds=.5)

    def test_full_native_records(self):
        for folder in ('native_spot_demo_v2','native_r1_demo_v2'):
            p=OUTPUT_ROOT/folder/'result.json'
            r=json.loads(p.read_text())
            self.assertTrue(r.get('success',r.get('passed',False)))
            self.assertIn('native robots',r['execution_mode'])
            self.assertGreater(r['physics_steps'],10000)
            self.assertTrue(r['frozen_controller_hashes_unchanged'])

    def test_no_demo_owned_physics_step(self):
        tree=ast.parse((ROOT/'demos/runners.py').read_text())
        calls=[n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)]
        self.assertNotIn('mj_step',calls)
        self.assertNotIn('mj_step1',calls)
        self.assertNotIn('mj_step2',calls)

if __name__=='__main__':unittest.main(verbosity=2)
