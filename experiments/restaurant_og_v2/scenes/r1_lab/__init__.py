from scenes.base import ROOT, Scene, SceneSpec, absolute_assets, asset_dependencies, sha256


class R1LabScene(Scene):
    def build(self, out=None):
        source = ROOT / "r1pro_demo/r1pro_scene.xml"
        xml = absolute_assets(source.read_text(), source)
        manifest = {"scene": "r1_lab", "source": str(source), "source_sha256": sha256(source),
                    "builder": "只读已编译 r1pro_demo/r1pro_scene.xml；仅解析资产绝对路径",
                    "physics_steps": 0, "assets": asset_dependencies(xml),
                    "limitations": ["R1 底座为 x/y/yaw 位置伺服，不是轮式底盘动力学。"]}
        spec = {"id": "r1pro_demo", "kind": "r1pro", "robots": [{"id": "r1", "kind": "r1pro", "base": [0, 0, 0]}],
                "initial": ["At(left_object,source)", "At(right_object,source)"],
                "goal": ["PlacedAndReleased(left_object)", "PlacedAndReleased(right_object)"]}
        result = SceneSpec(xml, spec, manifest)
        result.compile()
        return result.publish(out) if out is not None else result
