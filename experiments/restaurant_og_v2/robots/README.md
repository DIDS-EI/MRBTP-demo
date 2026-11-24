# robots/ —— 机器人统一接口与控制算法

所有机器人的「目标输入 → 控制输出」收口在这里。控制器只计算本机执行器命令，不推进物理、不改写真实世界状态。

## 目录

| 文件/目录 | 作用 |
|---|---|
| `base.py` | 抽象父类 `RobotController`；`ShadowController` 用独立 `MjData` shadow 隔离控制计算；`ComponentProxy` 兼容旧 runner 的 `c.gait`/`c.base_controller` 调用 |
| `types.py` | `RobotTarget`（目标）、`Observation`（观测）、`ControlCommand`（本机控制输出）、`Feedback`（状态） |
| `models.py` | `RobotModelSpec` 与 `get_model_spec`：六种机器人的模型来源、移动方式与能力声明 |
| `components/` | 从冻结源码复制的 canonical 控制实现（`copied_sources.json` 记录来源） |
| `fetch/` `franka/` `go2/` `spot/` `r1pro/` `x2/` | 六种机器人子类，各有 `controller.py` + `model.py` |

## 抽象契约

```python
class RobotController(ABC):
    def set_target(self, target: RobotTarget): ...                     # 接受目标
    def compute_control(self, observation, dt) -> ControlCommand: ...  # 观测 → 本机控制
    @property
    def status(self) -> Feedback: ...                                  # 到位/超时/失败
```

控制计算发生在 shadow `MjData`（`mj_copyData` 同步），输出只覆盖本机 `owned_indices`。执行器所有权由 `sim.ControlWorld` 统一校验并写 `ctrl`，`mj_step` 只在仿真层发生。

## 六种机器人

| 机器人 | 移动方式 | 能力 |
|---|---|---|
| Fetch | 双轮差速 | 导航 / 臂 IK / 夹爪 |
| Franka (Panda) | 固定底座 | 臂 IK / 夹爪 |
| Go2 | 四足 | 导航 |
| Spot | 四足 | 导航 / 原臂 IK / 旋转夹爪 |
| R1 Pro | 平面位置伺服 | 导航 / 双臂 IK / 夹爪 |
| X2 | 四旋翼 | 飞行 |

模型来源与已知修复（如 R1 夹爪行程方向）见 `models.py` 与 `components/`。
