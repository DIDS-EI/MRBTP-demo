# experiments 总览：两个独立机器人实验工程

本目录下是两个**互不影响**的 MuJoCo 多机器人实验工程。它们各自有源码、场景、结果页和视频，不共享产物。

| 目录 | 主题 | 场景 | 结果页 |
|---|---|---|---|
| `restaurant_v1/` | 早期餐厅服务草案：中央工作单元 + 三个送餐任务 | 自建 8 桌餐厅模型（`scenes/restaurant.json`） | `restaurant_v1/outputs/index.html` |
| `restaurant_og_v2/` | 当前正式版本：真实 OG 素材餐厅四任务 + R1 Pro 双臂 + 完整花园家庭接力 | `restaurant_brunch`（餐厅）与 `rs_garden`（家庭花园）真实素材 | `restaurant_og_v2/outputs/index.html` |

**当前对外展示的是 `restaurant_og_v2`**，它的结果页共 8 个项目卡片（另有一段非卡片补充）。本文所有"结果页"默认指这一个。

---

## 一、restaurant_og_v2（当前主工程）

### 当前代码架构入口

`restaurant_og_v2` 已按 `robots/`（抽象父类＋六机器人控制器＋模型引用）、`scenes/`（场景构建）、`planning/`（路径）、`sim/`（唯一物理时钟）、`tasks/`（六任务）和 `demos/`（两独立验证）建立统一分层。各任务/演示有独立 `config.json`、`run.py`、`render.py`，新运行输出在 `outputs/reorganized/`。详细结构和命令见 `restaurant_og_v2/README.md`，可视导览见 `restaurant_og_v2/outputs/architecture.html`。

用户选定的原 `restaurant_og_v2/outputs/index.html`、视频和验收证据保持不变。下面表格的控制路径描述的是**原视频实际运行的代码**，不是重构后新任务入口；不可把原视频改名冒充新架构全量重跑。

### 1.1 结果页上的 8 个项目与源码、视频、控制代码

| # | 项目 | 视频位置 | 运动/操作控制代码 |
|---|---|---|---|
| 01 | 双 Fetch + Go2 分区送餐 | `outputs/og_fetch_go2/video.mp4` | `runtime.py` 调度 + `baseline/backends/mujoco_hetero/fetch.py`（`FetchController`，两轮差速驱动/导航/IK）与 `legged.py`（`LeggedController`，四足慢爬） |
| 02 | 三臂 Franka 分站备餐接力 | `outputs/og_triple_franka/video.mp4` | `runtime.py` + `concurrent_world.py`；`baseline/backends/mujoco/controller.py`（`PandaController`，固定臂 IK + 夹爪） |
| 03 | Spot 越 3cm 门槛 + Fetch 卸货 | `outputs/og_spot_fetch/video.mp4` | `legged.py`（Spot 四足）+ `fetch.py` |
| 04 | 双 Fetch + X2 物流分拣配送 | `outputs/og_fetch_x2/video.mp4` | `drone.py`（`DroneController`，四旋翼）+ `fetch.py` |
| 05 | R1 Pro 全向底座＋双臂抓起、搬运、放下 | `r1pro_demo/video.mp4` | `r1pro_demo/run_demo.py`（`least_squares` 双臂 IK + 基座/夹爪位置伺服，唯一 `mj_step` 时钟） |
| 06 | Spot 提杆送到屋门，R1 前向导航接力入客厅 | `home_r1_spot/armed_delivery/video.mp4` | `home_r1_spot/armed_delivery.py` 调度；`home_r1_spot/spot_mobile_controller.py`（`SpotMobileController`：原机械臂 IK + 单旋转夹爪 + 转向/朝向行走）与 `home_r1_spot/r1_mobile_controller.py`（`R1MobileController`：先转向再沿机身朝向前进 + 双臂 IK + 夹爪） |
| SPOT 卡 | 原夹爪 Spot 抓杆/持物前进转向/放桌（独立验证） | `home_r1_spot/spot_controller_test/video.mp4` | `spot_mobile_controller.py` + `test_spot_mobile_controller.py` |
| R1 卡 | R1 Pro 朝向导航、转弯持物与双指放置（独立验证） | `home_r1_spot/r1_handle_test/video.mp4` | `r1_mobile_controller.py` + `test_r1_handle.py`、`test_r1_mobile_controller.py` |

页面底部还有一段说明：`og_dual_franka`（双臂 Franka）只编译了场景与每机动作模型，未在 OG 场景重复执行物理，产物在 `outputs/og_dual_franka/`。

### 1.2 目录结构（关键部分）

```text
restaurant_og_v2/
├── report.py                    # 生成 outputs/index.html（全部卡片）
├── armed_report.py              # 注入两套独立控制器卡、替换 06 卡、生成 armed_controllers.html
├── runtime.py                   # 四个餐厅任务的物理执行入口（调度 + 每机动作）
├── build.py                     # MJCF 编译、OG 素材导入、静态检查
├── concurrent_world.py          # 多机共享同一 MuJoCo 时钟的并发世界
├── navigation.py                # 静态碰撞几何 A*（餐厅与家庭场景共用）
├── interfaces.py / og_assets.py / behavior_lib/
├── scenes/tasks.json            # 四个餐厅任务布局
├── baseline/backends/mujoco_hetero/
│   ├── fetch.py                 # FetchController（差速轮 + 臂 IK）
│   ├── legged.py                # LeggedController（Go2 / Spot 四足）
│   ├── drone.py                 # DroneController（X2 旋翼）
│   ├── world.py                 # HeteroWorld：并发世界与接触审计
│   └── backend.py / scene.py / test_*.py
├── r1pro_demo/                  # 05：run_demo.py、build_scene.py、render_scene.py、r1pro_scene.xml
├── home_r1_spot/                # 06 及两套独立控制器
│   ├── armed_delivery.py / armed_delivery_scene.py
│   ├── spot_mobile_controller.py / r1_mobile_controller.py
│   ├── render_armed_delivery.py / render_doorstep.py / render_expanded.py
│   ├── test_spot_mobile_controller.py / test_r1_mobile_controller.py
│   ├── test_r1_handle.py / test_r1_garden_relay.py / test_doorstep.py / test_expanded.py
│   ├── armed_delivery/          # 当前 06 的正式产物（scene.xml、result.json、trajectory.npz、bt_trace.json、video.mp4）
│   ├── spot_controller_test/    # SPOT 卡产物
│   ├── r1_handle_test/          # R1 卡产物
│   ├── r1_controller_test/      # R1 导航回归产物
│   ├── doorstep/                # 历史版（托盘推杆 + 门口升降台），已不在结果页
│   └── expanded/                # 更早期的家庭双机会合基线
└── outputs/                     # 结果页与四个餐厅任务产物
    ├── index.html               # 主结果页
    ├── armed_controllers.html   # 两套独立控制器演示入口
    ├── og_fetch_go2/ og_triple_franka/ og_spot_fetch/ og_fetch_x2/
    └── og_dual_franka/
```

每个产物目录内的 `result.json`、`trajectory.npz`、`bt_trace.json`、`scene.xml`、`video_metadata.json` 是对应视频的证据；`video_metadata.json` 绑定了场景/结果/轨迹/视频的 SHA256。

### 1.3 复现命令

```bash
PY=/Users/yishuaicai/.workbuddy/binaries/python/envs/mujoco/bin/python
ROOT=/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_og_v2
$PY -B "$ROOT/runtime.py" --task og_fetch_go2        # 其他三个 ID 同理
$PY -B "$ROOT/render.py" --task og_fetch_go2 --video
$PY -B "$ROOT/r1pro_demo/run_demo.py" --seconds 23
$PY -B "$ROOT/home_r1_spot/armed_delivery.py" --seconds 4300      # 06 完整接力（约 20 分钟）
$PY -B "$ROOT/home_r1_spot/render_armed_delivery.py" --source relay
$PY -B "$ROOT/home_r1_spot/test_spot_mobile_controller.py"        # SPOT 卡
$PY -B "$ROOT/home_r1_spot/test_r1_handle.py"                     # R1 卡
$PY -B "$ROOT/report.py"                                          # 生成两个页面
```

---

## 二、restaurant_v1（早期餐厅草案，保留未动）

自建 8 桌餐厅模型，中央短程工作单元完成真实动力学闭环，三个任务分别运行 182.36 / 147.28 / 92.12 仿真秒，8/8 专项测试通过。它只有餐厅，没有家庭花园，也没有 R1 Pro。

```text
restaurant_v1/
├── baseline/                 # 代码与配置快照（core 规划器、behavior_lib）
├── scenes/restaurant.json    # 餐厅布局、三个任务、相机
├── interfaces.py             # 观测/运动/行为树/安全门槛协议
├── build.py                  # MJCF 编译 + 符号规划 + 静态渲染
├── runtime.py                # 真实物理 + 每机 BT 执行（run(task_id)）
├── render.py                 # 只读回放已验证轨迹
├── test_suite.py             # 8 项餐厅专项测试
├── report.py                 # 生成 outputs/index.html
├── COPY_MANIFEST.json        # 白名单、源路径与 SHA256
└── outputs/
    ├── index.html            # v1 自己的结果页
    ├── restaurant_go2_service/     video.mp4  → go2  + 双 Fetch（legged.py / fetch.py）
    ├── restaurant_spot_return/     video.mp4  → Spot + 双 Fetch（legged.py / fetch.py）
    └── restaurant_drone_service/   video.mp4  → X2 无人机 + 双 Fetch（drone.py / fetch.py）
```

v1 的三个视频各自对应一个控制器组合，控制代码与 v2 同源（复制副本）：`baseline/backends/mujoco_hetero/fetch.py`、`legged.py`、`drone.py`，由 `runtime.py:run(task_id)` 驱动。

复现：

```bash
PY=/Users/yishuaicai/.workbuddy/binaries/python/envs/mujoco/bin/python
ROOT=/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_v1
$PY -B $ROOT/build.py --all
$PY -B $ROOT/runtime.py --all
$PY -B $ROOT/test_suite.py
$PY -B $ROOT/render.py --task restaurant_go2_service --video
$PY -B $ROOT/report.py
```

---

## 三、视频索引（当前结果页可见 + v1）

| 视频 | 大小 | 对应控制代码 |
|---|---:|---|
| `restaurant_og_v2/outputs/og_fetch_go2/video.mp4` | 28M | fetch.py + legged.py |
| `restaurant_og_v2/outputs/og_triple_franka/video.mp4` | 16M | fetch.py（固定臂） |
| `restaurant_og_v2/outputs/og_spot_fetch/video.mp4` | 100M | legged.py + fetch.py |
| `restaurant_og_v2/outputs/og_fetch_x2/video.mp4` | 35M | drone.py + fetch.py |
| `restaurant_og_v2/r1pro_demo/video.mp4` | 1.8M | r1pro_demo/run_demo.py |
| `restaurant_og_v2/home_r1_spot/armed_delivery/video.mp4` | 282M | spot_mobile_controller.py + r1_mobile_controller.py |
| `restaurant_og_v2/home_r1_spot/spot_controller_test/video.mp4` | 13M | spot_mobile_controller.py |
| `restaurant_og_v2/home_r1_spot/r1_handle_test/video.mp4` | 5.8M | r1_mobile_controller.py |
| `restaurant_v1/outputs/restaurant_go2_service/video.mp4` | 23M | v1 fetch.py + legged.py |
| `restaurant_v1/outputs/restaurant_spot_return/video.mp4` | 30M | v1 legged.py + fetch.py |
| `restaurant_v1/outputs/restaurant_drone_service/video.mp4` | 17M | v1 drone.py + fetch.py |

> 所有视频都是**只读回放已验证轨迹**得到：渲染脚本只恢复记录的 `qpos/qvel/ctrl` 并做前向计算，不重新运行控制器，也不推进物理。

## 四、边界说明

- 移动底盘多为位置伺服或差速轮/四足近似，**不是原厂轮系或整机动力学验证**。
- 场景碰撞大量来自原 OG 视觉 mesh 的**测量代理**，不是逐件精确碰撞。
- v2 的 06 与两套控制器卡为真实接触夹持（无吸附、无焊接、无运行期物体位姿改写）；历史 `home_r1_spot/doorstep/` 版本使用了改装推杆与门口升降台，已不在结果页展示，仅作记录。
- 各结果页只发布通过物理验收与哈希校验的产物；源码或场景变动后需重新跑物理并重新生成视频。
