# showcase/ —— OG 场景、机器人与铰链物体展示渲染

一键重渲染：`MUJOCO_GL=glfw /Users/…/envs/mujoco/bin/python -B render_maps.py`（地图）、
`python -B robots/build_showcase.py`（合影）、`python -B render_articulated.py`（铰链物体）。
全部为只读渲染（`mj_forward` 一次，不 `mj_step`），不修改任何源场景。

## maps/ —— 12 个 OG 地图 ×（6 张多视角图 + 1 段环绕视频）

源：`OmniEmbodiedAgent/.../scene_library/xml/`（restaurant_brunch、Rs_garden、house_single_floor 等 12 个）。
每个地图一个子目录：`view_01_overview … view_06_detail.png` + `tour.mp4`（144 帧 / 12fps / 720p H.264）。
相机按各场景实际包围盒自动适配（排除草地/天空等超大背景几何）。渲染状态见 `_render_report.json`。

## robots/ —— 6 种机器人同框

`all_robots.png`（1920×720，带名称与身高标签）+ `all_robots.mp4`（180 帧环绕）。
来源：Fetch（OmniEmbodiedAgent fetch.xml）、Franka Panda / Unitree Go2 / Spot(带臂) / Skydio X2（MuJoCo Menagerie）、
R1 Pro（从 `r1pro_demo/r1pro_scene.xml` 提取本体）。X2 按悬停 0.5 m 展示。
注意：四个轮式/四足机器人的根为 freejoint，摆位修正走 qpos 而非 body_pos。构建脚本 `robots/build_showcase.py`，中间场景在 `robots/_build/`。

## articulated/ —— “铰链类”物体集合

`all_articulated.png`（2200×1080）+ `all_articulated.mp4`（环绕）+ `scene.xml` + `result.json`。
从 12 个地图提取 门 / 窗 / 柜 / 冰箱 / 微波炉 / 洗碗机 / 烤箱 各 3 个代表实例（21 件），
每实例 mesh/material 资产名唯一化后网格排开；单件尺寸上限 3.5 m（排除整面幕墙级实例）。

**如实说明：原始 OG 场景没有任何 hinge/slide 关节（纯静态 mesh），这些物体在仿真里不可开合；
“铰链类”指真实世界中本应可开合的物体类别，按名称（door/window/cabinet/fridge/...）提取。**

## 已同步副本

4 个合集产物（合影与铰链物体的图/视频）已复制到 `../video/`；12 个地图目录体积较大，保留在本目录。
