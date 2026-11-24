# scenes/ —— 场景构建与初始化

场景回答「世界里有什么」：建筑、家具、碰撞、灯光，以及机器人和物体如何装入。**不包含任务执行流程**。

## 目录

| 文件/目录 | 作用 |
|---|---|
| `base.py` | `Scene`(ABC)：`build(out=None) -> SceneSpec`；`SceneSpec.compile/publish/dimensions`；`safe_output` 阻止覆盖旧源码/证据 |
| `restaurant_brunch/` | 餐厅场景（复用冻结的 OG 素材装配器） |
| `garden/` | 家庭花园 + 门口桌与带提杆包裹（`parcel_fixture.xml`） |
| `r1_lab/` | R1 Pro 实验室（只读已编译的 `r1pro_scene.xml`） |
| `tasks.json` | 历史场景/任务配置 |

## 约定

- `build(out)` 只编译场景、不推进物理；`out` 为 `None` 时只在内存返回 `SceneSpec`。
- 输出仅允许 `outputs/reorganized/`，`SceneSpec.publish` 会拒绝覆盖已有产物。
- 场景只安装机器人和道具；抓取/放置的站位与目标属于任务配置，不写死在场景或控制器里。
