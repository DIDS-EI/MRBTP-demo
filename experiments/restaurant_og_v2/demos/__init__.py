"""独立演示只读场景；原 CLI 无 output 时拒绝实际运行。"""
from scenes.base import ROOT, Scene, SceneSpec, absolute_assets, asset_dependencies, sha256


class PublishedDemoScene(Scene):
    def __init__(self, config):
        self.config = config

    def build(self, out=None):
        source = ROOT/self.config['media']['scene']
        xml = absolute_assets(source.read_text(), source)
        manifest = {'scene': self.config['name'], 'source': str(source),
                    'source_sha256': sha256(source), 'physics_steps': 0,
                    'assets': asset_dependencies(xml), 'historical_scene_only': True,
                    'limitations': [self.config['run_limitation']]}
        result = SceneSpec(xml, {'id': self.config['name'], 'kind': 'independent_demo'}, manifest)
        result.compile()
        return result.publish(out) if out is not None else result
