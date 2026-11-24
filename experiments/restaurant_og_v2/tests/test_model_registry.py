"""Read-only model registry checks; never instantiate a physical runtime."""
from pathlib import Path
import json
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
from robots.models import get_model_spec

class ModelTests(unittest.TestCase):
    def test_sources_and_capabilities(self):
        models=[get_model_spec(k).manifest() for k in ('fetch','franka','go2','spot','r1pro','x2')]
        for model in models:
            self.assertTrue(model['exists'])
            self.assertTrue(Path(model['source']).is_file())
            self.assertTrue(model['capabilities'])
            self.assertTrue(model['note'])
        self.assertEqual(models[1]['mobility'],'fixed')
        self.assertNotIn('navigate',models[1]['capabilities'])
        self.assertEqual(models[5]['mobility'],'quadrotor')
        (ROOT/'outputs/architecture_model_tests.json').write_text(json.dumps({'passed':True,'model_count':6,'physics_steps':0,'models':models},ensure_ascii=False,indent=2))

if __name__=='__main__':unittest.main(verbosity=2)
