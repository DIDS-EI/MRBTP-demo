# Restaurant OG v2：四场景协作、R1 Pro 与 Spot 家庭服务

本目录保留原有研究代码及 `restaurant_v1` 不动；`baseline/` 是147个源文件的白名单副本，来源与 SHA256 记录在 `COPY_MANIFEST.json`。餐厅任务引用本地 OmniGibson `restaurant_brunch` 网格/纹理，家庭任务选取 `rs_garden` 的真实家具素材，均重新布置工作区，不是完整导入原场景。`outputs/index.html` 汇总四项餐厅/物流任务和两项 R1 演示；**每个场景卡片都有每机器人一个的行为树按钮**（餐厅任务为脚本阶段调度下的每机 BT 蓝图＋本次执行轨迹的实际起止时间，家庭两景为真实 tick 的顺序树），点击按钮、拖动视频即可按真实时间映射查看各节点完成/当前/待执行状态。

## 统一架构与当前工作入口（2026-10 重构）

代码已增加统一分层，原成功视频、轨迹、场景、结果 JSON 和原 `outputs/index.html` 保持不变。**新开发请从 `robots/`、`scenes/`、`tasks/`、`demos/` 进入，不继续在历史目录增加控制实现。** 可视导览见 `outputs/architecture.html`，生成器为 `reports/index.py`。

```text
restaurant_og_v2/
├── robots/                         # 机器人统一接口、模型来源与控制算法
│   ├── base.py / types.py           # 抽象控制器；目标、观测、控制量和状态
│   ├── models.py                   # 六类机器人模型引用；不负责世界构建
│   ├── components/                 # 底盘/步态/IK/旋翼等计算实现
│   └── fetch/ franka/ go2/ spot/ r1pro/ x2/  # 各类 controller.py、model.py
├── scenes/                         # 场景安装、资产、任务道具和初始化
│   ├── base.py                     # Scene / SceneSpec
│   └── restaurant_brunch/ garden/ r1_lab/
├── planning/navigation.py          # 统一碰撞栅格 A*；不写物理位姿
├── sim/                            # 唯一物理时钟、ctrl 所有权与轨迹记录
│   ├── base_world.py               # ControlWorld：计算→完整batch检查→ctrl→mj_step
│   ├── restaurant_world.py         # 餐厅作业、物理验收与并发调度
│   └── recorder.py                 # 不推进物理的公共记录工具
├── tasks/                          # 六任务，各有 config.json、run.py、render.py
│   ├── fetch_go2_delivery/ triple_franka_relay/ spot_fetch_return/
│   ├── fetch_x2_delivery/ r1_dual_arm/ garden_delivery/
│   └── registry.py / entrypoints.py / restaurant_runner.py
├── demos/spot_manipulation/         # 原夹爪 Spot 独立抓提杆/前进/转向/放置
├── demos/r1_manipulation/           # R1 独立夹杆/转向/前進/放置
├── rendering/replay.py             # 本次成功轨迹只读回放；整段或显式冒烟片段
├── reports/index.py                # 架构与入口导览，不改原成果展示页
├── tests/                          # 架构、所有权、同状态控制与原证据回归
└── outputs/reorganized/            # 新运行的scene/result/trajectory/bt_trace/replay
```

### 输入、输出和职责

`RobotTarget` → `controller.set_target(target)`；当前 `Observation` + `dt` → `controller.compute_control(...)` → 本机 `ControlCommand(index, value, robot_id)`。所有机器人控制计算都在独立 shadow `MjData`，不得改写真实世界状态。`sim.ControlWorld` 检查执行器归属和完整 batch，统一写 `ctrl`，只有仿真层调用 `mj_step`。各机器人按能力组合，不强迫固定 Franka 实现导航，也不强迫无人机实现夹爪。

### 八张卡片的新入口与原视频对应

| 项目 | 新入口目录 | 原视频（保持不变） |
|---|---|---|
| 01 Fetch + Go2 | `tasks/fetch_go2_delivery/` | `outputs/og_fetch_go2/video.mp4` |
| 02 三臂 Franka | `tasks/triple_franka_relay/` | `outputs/og_triple_franka/video.mp4` |
| 03 Spot + Fetch | `tasks/spot_fetch_return/` | `outputs/og_spot_fetch/video.mp4` |
| 04 Fetch + X2 | `tasks/fetch_x2_delivery/` | `outputs/og_fetch_x2/video.mp4` |
| 05 R1 双臂 | `tasks/r1_dual_arm/` | `r1pro_demo/video.mp4` |
| 06 花园接力 | `tasks/garden_delivery/` | `home_r1_spot/armed_delivery/video.mp4` |
| Spot 独立验证 | `demos/spot_manipulation/` | `home_r1_spot/spot_controller_test/video.mp4` |
| R1 独立验证 | `demos/r1_manipulation/` | `home_r1_spot/r1_handle_test/video.mp4` |

以上新入口的运动计算走 `robots/`，物理步进走 `sim/`。三臂底层是 `robots/components/panda.py`，不是 Fetch 的固定臂分支。第五任务保留原 05 的实验轨迹/夹爪配置作为 R1 的显式控制 profile；家庭和独立提杆场景使用修正行程方向的通用 R1 控制器，不能混同配置。

### 新入口运行方式

```bash
PY=/Users/yishuaicai/.workbuddy/binaries/python/envs/mujoco/bin/python
ROOT=/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_og_v2
$PY -B "$ROOT/tests/validate_architecture.py"       # 8入口模型/资产/历史媒体检查，不运行物理
$PY -B "$ROOT/tasks/triple_franka_relay/run.py"     # 从初始化运行，结果写新目录
$PY -B "$ROOT/tasks/garden_delivery/run.py" --seconds 4300
$PY -B "$ROOT/demos/spot_manipulation/run.py"
$PY -B "$ROOT/demos/r1_manipulation/run.py"
$PY -B "$ROOT/tasks/triple_franka_relay/render.py" --video             # 新运行整段回放
$PY -B "$ROOT/demos/spot_manipulation/render.py" --video --frames 12  # 12帧冒烟片段，不是完整视频
$PY -B "$ROOT/reports/index.py"
```

默认输出为 `outputs/reorganized/<任务名>/`。非空目录拒绝覆盖；再次运行请用 `--output` 指定新目录，并在渲染时传入同一目录。`--seconds` 为本次仿真时限；时限不足仍保存真实失败，不能用历史 PASS 代替。

### 渐进兼容与验证范围

原 `baseline/`、`home_r1_spot/`、`r1pro_demo/` 等保留用于旧证据溯源及只读模型/场景/标定依赖，不移动或删掉已有成功版本。餐厅环境安装器和两个独立演示的场景/标定/验收函数仍复用冻结模块；它们不在新运行链计算机器人控制、不拥有新物理时钟。机器人外部 mesh/URDF 仍是本机依赖，本工程不是离线自包含发布包。

接口、餐厅世界、花园新链短时回归通过；四个餐厅任务已在新控制链完整重跑：Fetch/Go2 237.56s、三臂 Franka 100.60s、Spot/Fetch 494.62s、Fetch/X2 233.08s，均通过原目标与持续稳定验收。第五任务23s、Spot独立166.97s、R1独立49.97s也完成新链重跑。共7项完整运行成功。新花园链已做短物理与同状态300步控制对照，**本轮未用新链重跑3560s完整花园流程**；原成果页花园视频继续属于冻结实现。完整验证列表与新运行记录见 `outputs/architecture.html`。

以下章节说明原成果页对应的历史运行配置，保留用于对照，不是新入口的使用指南。

## 四个场景

| 任务 | 机器人 | 布景 | 执行内容 |
|---|---|---|---|
| `og_fetch_go2` | 双 Fetch + Go2 | 明亮暖色餐厅、实体OG桌椅及吧台 | 两轮驱动Fetch分头进站，装货→Go2运送→Fetch卸货 |
| `og_triple_franka` | 三臂 Franka | 明亮餐厅备餐台 | 三个固定臂依次真实接触抓放、两次桌面中转；不是三臂同时抓一件物品 |
| `og_spot_fetch` | Spot + Fetch | 明亮餐厅、3cm门槛 | Spot初态已载货，越障与Fetch进站并发，Fetch卸货 |
| `og_fetch_x2` | 双 Fetch + X2 | 浅青色物流配送区：OG货架、配送车、冷链柜与包裹架 | 起飞→物理装货→空运→落台停桨→接货Fetch入站卸货 |

三臂 Franka 的录像主视角与操作近景均切换到**桌前正面斜俯视**，参照用户给的截图；所有场景降低中心顶灯、头灯和高光强度，避免台面白爆。

每个场景是独立 MuJoCo 实例，并非所有机器人同时存在。餐厅资产的网格保持真实 OG 外观，新添原生盒/柱碰撞代理。物流仓库家具和餐厅家具分别布置，路线区无穿过家具的导航声明；颜色条纹仅作视觉引导。X2 四个旋翼盘**启用碰撞**，不是用关闭旋翼碰撞来让机械臂穿过。原碰撞代理采用扫掠盘近似，并不模拟柔性桨叶或旋转桨叶空气动力学。无人机飞行期间接货侧 Fetch 不提前进入相交的手臂工作区；必须先落台、支撑、四路推力零再入站操作。X2 顶部托盘是改装件，不是原厂配置。

Fetch 底座由两个独立力矩电机驱动的接触球形轮提供牵引和差速转向。平面 x/y/yaw 是**无直接执行器**的底盘约束；控制层用轮速反馈进行转向、前进、到位刹车。它是可复现的两轮差速动力学近似，**不是原厂 Fetch 车轮/万向轮实体复刻**。机器人/物体运行期不靠直接设置 qpos 或 weld 吸附完成任务。每机动作在一个物理时钟下并发推进、区域交接互斥；`behavior_lib/actions.py` 的每机 BT JSON 仍为动作蓝图，`runtime.py` 当前是按阶段下发每机作业的脚本调度器，**不是网络分布式系统，也不能称这些 BT 已经独立 tick 执行**。旧 `interfaces.py` 留作下一步替换脚本调度的接口。

## R1 Pro（独立第五场景）

`r1pro_demo/` 从用户指定的 `userguide-galaxea/URDF` 仓库 `galaxea/main`、提交 `b81c32520b1d1a3b3299df0c038e042001b46ae3` 引用完整上游模型：43 连杆、38网格、4躯干关节、左右各7关节机械臂。25个独立位置执行器覆盖3DOF全向平面底座、躯干、双臂和两套双指夹爪；头部左右及手腕左右共4个 MuJoCo 相机。上游 URDF 的四手指关节限位原为零，实验中**显式改装至约±36mm并加入接触指垫**，不能声称是未修改原厂机器人。底座为3DOF位置伺服，不是实体全向轮动力学；本演示驶动约0.10m后左右臂各抓一个自由箱，接触抬起搬运再放下。三维视频为真实 MuJoCo 轨迹的只读回放；结果见 `r1pro_demo/result.json` 与 `trajectory.npz`。目前是**单一确定布局的短程实验**，不证明复杂导航/任意物品鲁棒抓放，也未接入餐厅四任务的逐机BT。

上游原文件保留在 `r1pro_upstream/` 只读稀疏仓库中，mesh 不复制第二套。重用/分发前应独立核实上游授权，原 package.xml 标注 BSD、许可证正文未核实。

## R1 Pro + Spot：无屋顶家庭协作（独立第六场景）

场景 6 现由 `home_r1_spot/armed_delivery_scene.py` 基于原 `rs_garden.xml` **等比 1.5 倍的完整室内与花园**构建，并写入 `home_r1_spot/armed_delivery/scene.xml`：保留原场景的室内家具、庭院树木、围栏和墙，仅为拍摄去掉 5 块天花与屋顶，按要求**整体拆除两扇房门和一扇庭院门的可见门板**。真实墙洞、院门开口和碰撞代理一致，不仅在 A* 栅格中“开虚拟门”；原 OG 静态视觉 mesh 的碰撞仍由实测低位代理近似，而非逐件精确碰撞。**Spot 恢复原模型六自由度机械臂与单旋转夹爪**（不再是可配送改装的推杆/升降台版本）。

- **同一件带提杆包裹的物理接力**：包裹为 200g 自由刚体，由箱体与一根 24mm 横杆组成。Spot 在花园入口桌用原夹爪夹住横杆提起包裹，持物转向并朝前行走约 5.8m 到固定屋门桌 `(-1.45,-7.48)`，放稳、张爪、退手并折臂撤离到 `(-1.90,-9.10)`。R1 在该落桌条件与让位条件同时成立后才收臂、转向并前向导航到取货位，夹住**同一根横杆**提起包裹，穿原外墙门洞返回客厅，在服务桌 `(-0.52,1.10)` 放下并张爪退手，最后 2.1 秒仅由客厅桌面支撑。全程 **3560.4 秒**连续物理，Spot 4/4、R1 5/5 节点 `SUCCESS`：Spot 持物采样 47273、R1 持物采样 3469、门口桌支撑 18720、客厅桌支撑 224，静态代理最大穿透 0.36mm。
- **两套独立运动导航操作控制器**：`spot_mobile_controller.py` 保留原臂爪与四足步态，支持转向、沿机身朝向前进、路径导航、6 维臂 IK 与夹爪；构造后即解除脚步控制器对臂爪 HOME 的覆写，执行期只写 ctrl。`r1_mobile_controller.py` 先转向再沿机身朝向前进，支持导航、双臂 IK 与按真实几何标定的夹爪开口。两者独立验证：Spot 166.96s（抬 15.5cm、持物前进 6cm、转 28°、转后前进 4.6cm、释放后 3s 桌面支撑，1114 项原模型参数比对通过）；R1 81.36s 导航回归与 49.97s 同款提杆抓放（抬 11.9cm、转 29.9°、前进 13.8cm、双侧接触 100%、滑移 0.26mm）。入口见 `outputs/armed_controllers.html`。
- **诚实的模型边界**：本版**没有**吸附、焊接、电动推杆或门口升降台，抓取是真实接触夹持。R1 原派生模型的夹爪行程方向会让两指垫互相穿越，仅在新派生场景修正为 joint1 `[-.030,0]`、joint2 `[0,.030]`（真实开口 5.0–65.0mm），不动 body/mesh/摩擦；并在该派生场景调整 R1 基座伺服增益。R1 底座仍是 x/y/yaw 位置伺服而非轮式动力学，Spot 慢爬转向存在约 8cm 躯干暂态摆动。
- **三视角与交互**：视频 `home_r1_spot/armed_delivery/video.mp4` 使用**同一物理轨迹只读重放**（5341 帧、445 秒、8× 回放并标注真实物理时间）：左全景、右上跟随 Spot、右下跟随 R1。结果页两个按钮显示两机**实际执行**的行为树并按 8× 时间映射高亮节点，依据 `armed_delivery/bt_trace.json`。旧 `home_r1_spot/doorstep/` 推杆+升降台版本完整保留为历史记录。

- **同一件物资的物理接力**：Spot 配置成无原可选机械臂的四足配送机，前方固定货架载有一个初态自由关节箱体，从花园门附近 `(-2.60,-14.00)` 实际行走约 6.52m 至屋门外 `(-2.50,-7.48)`。**改装的电动推杆**经前托架把此箱接触推动至真实门口升降平台，推杆收回、Spot 退让约 1.37m 后，升降台实体托起同一个箱体。R1 从屋内客厅远处 `(-0.85,0.75)` 经实体门洞抵达交接区，根据**实测货箱位置**动态重规划站位；同一个箱体由 R1 左手改装指垫接触后主动粘附夹起、穿原外墙门洞运回客厅，在服务桌 `(-0.52,1.10)` 断开粘附并张爪释放，最后至少 1 秒仅由客厅桌面支撑。
- **控制与行为树**：R1 x/y/yaw 独立位置伺服接受世界坐标平面前后、左右及旋转目标，**不是轮式动力学**；Spot 四足控制器接受世界 XY+yaw，可转向、侧移和后退，其驱动为足端控制而非底盘自由关节“瞬移”。两棵 Sequence 共用 MuJoCo 0.002s 物理钟、各自每 20ms tick，含真实卸载门控。Spot 于 **449.88s** 到屋门、**589.92s** 完成卸载及托举；R1 此时才获许接近，**634.26s** 实际抓举，**703.24s** 回到客厅，**710.28s** 两机 8/8 和 3/3 节点均为 `SUCCESS`。Spot 实际落脚 360 次；门口箱体支撑 3026 个 50ms 采样、客厅桌支撑 121 个采样、R1 双指抬举 127 个子采样。指定静态代理最大穿透约 1.70mm，不是全身逐步零碰撞证明。
- **诚实的改装边界**：这不是未改装的 Spot 自主抓取；为了让货物真正离开配送机、避免机械狗原装可选臂的肩部挡住物资通道，配送配置移除了该可选臂并添加前伸托架/电动推杆、独立屋门升降台。R1 的双指采用明确的 **MuJoCo 接触粘附执行器**（只在双指接触货箱后通电，客厅释放时断电），不是原厂无辅助纯摩擦抓持。全程**不对货物 qpos 做运行期写入，也不使用 weld 或更换物体**。
- **三视角与交互**：视频 `home_r1_spot/doorstep/video.mp4` 使用**同一物理轨迹只读重放**：左侧完整室内/庭院全景；右上固定跟随 Spot；右下固定跟随 R1（R1 俯视以防墙挡住）。为避免超过 11 分钟的视频，采用 4× 时间压缩并逐帧打印真实仿真时间；结果页两个按钮显示两机**实际执行**的行为树并按 4× 时间映射高亮节点，依据 `doorstep/bt_trace.json`。`test_doorstep.py` 核查真实拆门、规划通路、同箱持续支撑与真实因果顺序。

旧 `home_r1_spot/expanded/` 原双机庭院会合视频/结果保留作为历史基线，不再是首页第六场景；`house.xml` 为更早的两区小模型基线。

`navigation.py` 是四餐厅场景及新家庭场景共用的静态碰撞几何 A*：按机器人足迹膨胀、禁斜穿、拒绝被占起终点、逐段检查路径净空。旧场景的 Fetch、Go2、Spot 在每个 `NavigateDock/Walk/Retreat` 物理 job 中实际调用这一接口，规划事件写入 `events.json`；家庭的两机也实际通过此接口取路。调用示例：

```python
from navigation import CollisionGrid
# model/data 已加载并 mj_forward；bounds=(xmin, ymin, xmax, ymax)
grid = CollisionGrid.from_mujoco(model, data, bounds, radius=0.36)
path_xy = grid.plan(start_xy, goal_xy)
assert grid.audit(path_xy)["segments_free"]
# 将 path_xy 航点交给真实底盘/足端执行器；规划函数本身不移动机器人。
```

**无人机三维飞行仍由原有起飞—巡航—降落控制器执行，二维 A* 没有覆盖空域；动态人、机器人之间实时重规划及完整扫掠体避障尚未实现。**

## 运行和验收

```bash
PY=/Users/yishuaicai/.workbuddy/binaries/python/envs/mujoco/bin/python
ROOT=/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_og_v2
$PY -B "$ROOT/runtime.py" --task og_fetch_go2     # 其他三个ID如上表
$PY -B "$ROOT/render.py" --task og_fetch_go2 --video
$PY -B "$ROOT/r1pro_demo/run_demo.py" --seconds 23
$PY -B "$ROOT/r1pro_demo/render_scene.py"
$PY -B "$ROOT/home_r1_spot/armed_delivery.py" --seconds 4300   # 原夹爪接力（约20分钟）
$PY -B "$ROOT/home_r1_spot/render_armed_delivery.py" --source relay   # 仅PASS允许三联只读录像
$PY -B "$ROOT/home_r1_spot/test_spot_mobile_controller.py"     # 原臂爪抓杆/持物/放桌
$PY -B "$ROOT/home_r1_spot/test_r1_mobile_controller.py"       # 朝向导航+IK回归
$PY -B "$ROOT/home_r1_spot/test_r1_handle.py"                  # R1 提杆抓取与持物转向
# 历史推杆版：$PY -B "$ROOT/home_r1_spot/doorstep_delivery.py" --seconds 2100
# 历史基线另行运行：$PY -B "$ROOT/home_r1_spot/test_expanded.py"
$PY -B "$ROOT/report.py"   # 生成 index.html 与 armed_controllers.html
```

先跑物理，再用只读轨迹重放视频；源码/场景改变后旧视频和结果应重新生成。主页面位于 `outputs/index.html`，四条长视频位于各 `outputs/<task>/video.mp4`；当前展示的 R1 视频在 `r1pro_demo/video.mp4`，第六场景接力在 `home_r1_spot/armed_delivery/video.mp4`，两套独立控制器演示在 `outputs/armed_controllers.html` 与首页“独立控制器与接触抓放验证”一节。独立控制器视频分别位于 `home_r1_spot/spot_controller_test/video.mp4` 与 `home_r1_spot/r1_handle_test/video.mp4`。四场景结果需满足最终物理谓词、真实接触审计和完成后稳定窗。R1 指标检查左右双指同时接触、抬举、搬运和释放；这些是该布局的演示而非能力基准。不可用静态 `build.py --all` 的蓝图报告替代物理验收或覆盖已发布结果。

## 后续边界

未验证全餐厅绕桌导航、动态人员避障、无人机三维A*和真实旋翼叶片安全距离、R1 原厂手指无粘附纯摩擦抓持/底盘轮地动力学、Spot原厂手臂主动抓取、完整花园所有房间的逐点可达性和不同物件的泛化。场景6只实测花园入口到屋门、屋内远处到门口与客厅桌这些路线，不能外推全部通道；OG素材若移动至其他机器应重新解决绝对路径依赖。R1机载相机已定义但部分视角存在自遮挡；仅以外部相机做本轮视频。下一步将 `runtime.py` 脚本阶段切换为逐机BT实际 tick，添加完整扫掠体与资源锁失败反例，再扩大布局与载荷扰动测试。
