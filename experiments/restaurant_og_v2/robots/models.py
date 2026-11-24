"""Robot model references; scenes own placement, not controller classes."""
from dataclasses import dataclass, asdict
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parents[1]

@dataclass(frozen=True)
class RobotModelSpec:
    kind: str
    source: str
    mobility: str
    capabilities: tuple
    note: str

    def manifest(self):
        value=asdict(self)
        value['exists']=Path(self.source).is_file()
        return value


def get_model_spec(kind):
    from robots.components.legged import MODEL_PATHS
    specs={
      'fetch':RobotModelSpec('fetch',str(ROOT/'baseline/backends/mujoco_hetero/scene.py'),'differential_drive',('navigate','arm_ik','gripper'),'Scene factory imports Fetch assets and constructs physical differential wheels.'),
      'franka':RobotModelSpec('franka',str(ROOT/'baseline/backends/mujoco/scene_builder.py'),'fixed',('arm_ik','gripper'),'Fixed Panda model is inserted by the scene factory; controller does not navigate a base.'),
      'go2':RobotModelSpec('go2',str(MODEL_PATHS['go2']),'quadruped',('navigate',),'Original free-base quadruped model; no arm.'),
      'spot':RobotModelSpec('spot',str(MODEL_PATHS['spot']),'quadruped',('navigate','arm_ik','gripper'),'Original 6DOF arm and rotational jaw; TCP is a calibrated site, not a constraint.'),
      'r1pro':RobotModelSpec('r1pro',str(ROOT/'r1pro_demo/build_scene.py'),'planar_position_servo',('navigate','dual_arm_ik','gripper'),'URDF conversion factory. Gripper travel direction repair is explicit in garden scene; compiled task scenes are not single-robot source assets.'),
      'x2':RobotModelSpec('x2',str(ROOT/'baseline/backends/mujoco_hetero/scene.py'),'quadrotor',('fly',),'Procedural four-rotor model factory; no fictitious standalone XML.'),
    }
    if kind not in specs:raise ValueError(kind)
    return specs[kind]

if __name__=='__main__':
    print(json.dumps([get_model_spec(k).manifest() for k in ('fetch','franka','go2','spot','r1pro','x2')],ensure_ascii=False,indent=2))
