from copy import deepcopy
from scenes.base import ROOT, Scene, SceneSpec, asset_dependencies, sha256
from planning.legacy import RestaurantProvider, load_module

TASK_IDS = ("og_fetch_go2", "og_triple_franka", "og_spot_fetch", "og_fetch_x2")


class RestaurantBrunchScene(Scene):
    def __init__(self, task_id, provider=None):
        if task_id not in TASK_IDS:
            raise ValueError(f"非注册餐厅任务 {task_id}")
        self.task_id = task_id
        self.provider = provider or RestaurantProvider()

    def build(self, out=None):
        spec, xml, provenance = self.provider.assemble(self.task_id)
        manifest = {"scene": "restaurant_brunch", "task_id": self.task_id,
                    "builder": "runtime.assemble(task) -> build.create(task)",
                    "backend": self.provider.backend, "physics_steps": 0,
                    "source": str(ROOT / "scenes/tasks.json"),
                    "source_sha256": sha256(ROOT / "scenes/tasks.json"),
                    "provenance": provenance, "assets": asset_dependencies(xml),
                    "limitations": ["环境组装暂复用冻结 builder；任务运行采用 robots 与 sim.ControlWorld，不调用旧 runtime.run。"]}
        result = SceneSpec(xml, deepcopy(spec), manifest)
        result.compile()
        return result.publish(out) if out is not None else result

    def initialize(self, scene_spec, data=None):
        import numpy as np
        import mujoco
        initialized = load_module("build.py").initialize(scene_spec.compile(), scene_spec.spec, scene_spec.spec["kind"])
        if data is None:
            return initialized
        np.copyto(data.qpos, initialized.qpos)
        np.copyto(data.qvel, initialized.qvel)
        np.copyto(data.ctrl, initialized.ctrl)
        data.time = initialized.time
        mujoco.mj_forward(scene_spec.compile(), data)
        return data
