# Restaurant v1：独立餐厅场景与任务草案

## 本次范围

保留现有 `mrbtp-demo` 异构工作单元，复制相关代码和配置到本目录 `baseline/`。
原代码、原场景和原视频不修改；不复制所有会话、虚拟环境或大视频。`COPY_MANIFEST.json` 记录原文件及哈希。
机器人模型资产仍引用本机已存在的 Fetch / Menagerie，副本不是离线自包含发布包。

第一阶段已搭好餐厅布局、三个任务、关键接口、符号行为树与静态图；随后按下述门槛继续接入复制后的物理后端。

**当前验证范围**：中央短程工作单元已经完成真实动力学闭环，三个任务分别运行 182.36 / 147.28 / 92.12 仿真秒，8/8 餐厅专项测试通过。编号餐桌仍是服务目的地语义，尚未验证机器人从中央通道绕桌行走到桌边；这条边界没有因物理闭环通过而删除。

## 目录与立即可用入口

```text
restaurant_v1/
├── baseline/                 # 当前版代码/配置快照，含core规划器与behavior_lib
├── scenes/restaurant.json    # 8桌餐厅、吧台/储物区/通道、三个任务与相机
├── interfaces.py             # 观测/运动/行为树/安全门槛协议与公开入口
├── build.py                  # 编译MJCF、声明初态符号规划、静态渲染
├── runtime.py                # 餐厅几何 + 复制后端的真实物理/每机BT执行
├── render.py                 # 只读回放已验证轨迹，不重跑控制器
├── test_suite.py             # 餐厅专项物理/签名/阻塞路线测试
├── report.py                 # 验收后结果页生成
├── COPY_MANIFEST.json        # 精确白名单、源路径和SHA256
└── outputs/                  # 轨迹、视频、各机.bt、动作模型与结果页
```

```bash
PY=/Users/yishuaicai/.workbuddy/binaries/python/envs/mujoco/bin/python
ROOT=/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_v1
$PY -B $ROOT/build.py --all                 # 静态布局/符号规划
$PY -B $ROOT/runtime.py --all               # 真实物理+每机BT
$PY -B $ROOT/test_suite.py                  # 8项专项测试
$PY -B $ROOT/render.py --task restaurant_go2_service --video
$PY -B $ROOT/render.py --task restaurant_spot_return --video
$PY -B $ROOT/render.py --task restaurant_drone_service --video
$PY -B $ROOT/report.py                      # 全部完成后汇总
```

`outputs/index.html` 可直接打开。每个任务的 `task_and_actions.json` 包含 **declared/observed initial、goal、robot_count、每机 pre/add/del/cost**。`result.json`、`trajectory.npz`、`bt_trace.json` 和 `.bt` 来自实际绑定执行。

静态 `task.json` 仍保留草案阶段记录，并明确 `initial_measured=false`；最终验收看 `task_and_actions.json` 与 `result.json`，不能用静态符号规划替代物理结果。每份 `result.json` 绑定运行源码、外部机器人模型/mesh、scene/events/trajectory/BT/action-model 文件的 SHA256；测试和结果页都会重新计算这些哈希。

## 场景设计

参考本会话 `restaurant_tasks/` 中“主吧台→4号桌”“侧吧台→7/8号桌”的任务主题；
该目录与 `coop_tasks/` 同级，不在其内部。没有从视频反演场景，也没有复刻旧场景所有家具。

- 约8m×6m开敞餐厅，8张餐桌、16张餐椅、主/侧吧台、咖啡机、固定杯盘、储物架、货箱与植物。
- 家具有碰撞；杯盘当前为固定背景碰撞体，操作对象仍为40g封装餐盒/餐具盒代理。
- 中央保留原尺寸机器人工作单元，周围丰富餐厅布置。先沿用低位出餐台、停靠点与通道参数，避免未验证就拉长路线。
- 主吧台高约1m，实际取放仍在0.55m低位出餐台；不让Fetch被默认安排到够不到的高台面。
- 4/7/8号桌服务台是配送语义标签，**还没有把现有短路径改为真正绕桌送餐**。后续按可达性移动服务台/驻车位。
- 无人机任务为无顾客隔离后厨的独立场景，不飞越就餐区；取放只能在落台停桨后。
- 无顶盖、前墙留空，其他墙与家具保持完整。全景看餐厅，近景看动作；不能通过关碰撞消除遮挡。

## 三个任务与每机职责

| 任务ID | 机器人 | 职责和目标 |
|---|---|---|
| restaurant_go2_service | Fetch0、Go2、Fetch1 | Load→WalkLoaded→Unload；餐盒到4号桌服务台、Go2在终点空载、各机Ready |
| restaurant_spot_return | Spot、Fetch1 | 初态已载餐具盒；越3cm门槛→Unload到7号桌服务台；未加Spot地面抓取 |
| restaurant_drone_service | Fetch0、X2、Fetch1 | Load→FlyLoaded→Unload到8号桌出餐服务台；终态落台停桨、空托盘、各机Ready |

原语模型和行为节点完整保留在 `baseline/core/envs/mujoco_hetero/`：
`Load/Unload/WalkLoaded/FlyLoaded`；条件为 `At/On/Docked/Ready/TrayEmpty/Clear`。
新加的餐厅规则建议后续用 `RouteClear`、`WorkZoneFree`、`RotorsStopped` 显式扩展；
**当前只是扩展计划，没有伪造这些谓词的检测实现。**

## 关键接口（interfaces.py）

- `ObservationBridge`：由真实位姿、接触力、速度更新谓词；提供支持面高度和障碍几何。
- `MotionBridge`：路线扫掠净空检查；完整ActionRequest身份；只写ctrl；取消动作后不继续旧原语。
- `TreeBridge`：复用快照MRBTP，每机一棵树，统一tick；物理世界统一时钟，不能一机推进一次全世界。
- `SafetyGate`：装卸前静止/支撑/停桨，完成前检查 `(pre-del)∪add` 和删除效果，检查镜头可见性。
- `RestaurantRuntime.run()`：公开入口委派 `runtime.py`；运行前做餐厅固定几何路线净空、初始工作区接触和无人机停桨检查。

## 实施状态、验收门槛与下一步

1. **已完成｜中央工作单元布局与预检**：8桌餐厅不侵入中央装卸区；固定几何按2cm采样检查载运中心线并计入机器人半径；执行后再用20ms真实载运位姿及完整足迹半径核对全程留在声明服务/空域通道，动态碰撞审计仍为最终门禁。阻塞路径负例能在运行前拒绝。
2. **已完成｜观测与物理原语**：declared initial 与真实观测一致；At/On/Docked/Ready/TrayEmpty/Clear 来自位姿、速度和接触。Fetch双指夹持、四足足地行走、X2推力飞行与停桨在餐厅几何中重新执行。
3. **已完成｜每机行为树调度**：三个任务分别绑定3/2/3棵MRBTP树；动作完整身份授权、抢占冻结和物理后置条件检查继承复制基线。餐厅专项8/8测试通过。
4. **已完成｜只读回放录像**：先验收真实轨迹，再在独立MjData中恢复记录状态；全景使用前方高俯角看完整餐厅，近景跟踪当前动作，显示真实BT状态。视频签发前核对源哈希与可解码帧数。
5. **下一阶段｜真正扩展到编号桌边**：新增餐厅导航路径和避障原语，使Go2/Spot从中央通道进入4/7号桌服务区；重新布置移动Fetch或改用可移动操作机器人；无人机仍限制在隔离后厨。每增长一段路线都要重新做扫掠体、足地/夹持、取消与失败测试，不从当前短路径外推。

当前“成功”严格指中央短程工作单元在丰富餐厅碰撞几何中完成，不代表任意餐桌导航、动态顾客、液体/餐具或实机鲁棒性。
