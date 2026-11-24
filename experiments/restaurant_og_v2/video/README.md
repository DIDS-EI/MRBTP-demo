# video/ —— 全部视频与图片集中副本

本目录只是**副本**，原文件仍在各自位置未被移动。视频按语义重命名便于浏览，图片按来源子目录放在 `images/` 下。

## 六个主场景（对应 `outputs/index.html` 的卡片 01–06）

| 文件 | 场景 | 原位置 |
|---|---|---|
| `01_fetch_go2.mp4` | 双 Fetch + Go2 分区送餐 | `outputs/og_fetch_go2/video.mp4` |
| `02_triple_franka.mp4` | 三臂 Franka 分站备餐接力 | `outputs/og_triple_franka/video.mp4` |
| `03_spot_fetch.mp4` | Spot 越 3cm 门槛 + Fetch 卸货 | `outputs/og_spot_fetch/video.mp4` |
| `04_fetch_x2.mp4` | 双 Fetch + X2 物流分拣配送 | `outputs/og_fetch_x2/video.mp4` |
| `05_r1_dual_arm.mp4` | R1 Pro 全向底座＋双臂抓起、搬运、放下 | `r1pro_demo/video.mp4` |
| `06_garden_relay.mp4` | Spot 提杆送到屋门 → R1 前向导航接力入客厅 | `home_r1_spot/armed_delivery/video.mp4` |

`06_garden_relay.mp4` 是完整的一次连续物理：3560 秒仿真、8× 回放（约 445 秒视频），体积 282 MB。

## 两个独立控制器验证（结果页的 SPOT / R1 卡）

| 文件 | 内容 | 原位置 |
|---|---|---|
| `demo_spot_gripper.mp4` | 原装夹爪 Spot：抓提杆、持物前进转向、放桌 | `home_r1_spot/spot_controller_test/video.mp4` |
| `demo_r1_nav.mp4` | R1 Pro：朝向导航、转弯持物、双指放置 | `home_r1_spot/r1_handle_test/video.mp4` |

## 历史版本（被当前结果页替换，仅作留档）

| 文件 | 说明 |
|---|---|
| `legacy_doorstep_pusher.mp4` | 场景 6 旧版：托盘推杆 + 门口升降台 |
| `legacy_expanded_garden.mp4` | 更早的花园基线 |
| `legacy_scene6_compatible.mp4` | 场景 6 兼容版长视频 |
| `legacy_home_r1_spot.mp4` / `legacy_detail_excerpt.mp4` / `legacy_preview.mp4` | 其他历史片段 |

## 新架构（`robots/` + `sim/`）重跑的回放

| 文件 | 说明 |
|---|---|
| `new_triple_franka_replay.mp4` | 三臂任务在新统一控制链下重跑的短回放 |
| `new_r1_dual_arm_replay.mp4` | R1 双臂实验新链回放 |
| `new_r1_demo_replay.mp4` | R1 独立演示完整回放 |

这三个是抽帧/短片段，**不是完整长视频**，不能与上面的主场景视频等价比较。

## images/ —— 53 张图片

按来源子目录保留，避免 `preview.png` 之类重名冲突：

```text
images/
├── outputs/            # all_scenes_trees、各任务 preview/overview/layout/contact_sheet
│   ├── og_fetch_go2/  og_triple_franka/  og_spot_fetch/  og_fetch_x2/  og_dual_franka/
├── home_r1_spot/       # 花园参考帧、armed_delivery/doorstep/expanded 各阶段预览
├── r1pro_demo/         # R1 预览与相机图
└── outputs/reorganized/ # 新架构回放预览
```
