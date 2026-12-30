# LIMO 建图、选图与 RViz 导航操作指南

编写日期：2026-12-04。适用于当前已经部署 `grid_experiment` 的 LIMO 小车、ROS Noetic、阿克曼运动模式。

正确顺序：**开机连接 → 启动建图 → 遥控覆盖场地 → 保存地图 → 停止建图 → 选择地图启动导航 → 打开 RViz → 设置初始位置 → 发送目标。**

## 先看懂本文的标注

| 标注 | 含义 | 是否需要输入 |
|---|---|---|
| **【输入命令】** | 在小车 Ubuntu 终端输入或粘贴，然后按 Enter | 是 |
| **【交互输入】** | 程序询问选项时，输入选项后按 Enter | 是，仅在对应问题出现时输入 |
| **【预期输出】** | 终端运行后显示的内容，用来核对结果 | **否，不要复制执行** |
| **【界面操作】** | 在 NoMachine、Ubuntu 桌面或 RViz 中点击、拖动 | 不输入命令行 |
| **【判断】** | 根据实际输出选择下一步 | 按文字说明操作 |

本文输出均为示例或节选，时间、节点编号、文件大小和 IP 可能变化。

输入命令时注意：

- 所有命令都在**小车的 Ubuntu 终端**运行，不是在电脑的 Windows PowerShell 直接运行。
- 只复制“输入命令”代码框，不复制预期输出。
- 不输入提示符 `agilex@master:~$` 或 `$`。
- 每行命令输入后按 Enter，不在末尾添加 `\`、`<br>` 或 `&#x20;`。
- `$(rospack find limo_bringup)` 是命令的一部分，请完整保留。
- 使用两个终端：**终端 1 管理建图和导航；终端 2 打开 RViz**。
- RViz 运行时会占用终端 2。需要重新输入命令时，先在该终端按 Ctrl+C 关闭 RViz，或新开终端。

## 1. 开机并连接小车桌面

**【界面操作】**

1. 给小车开机，等待 Ubuntu 桌面启动。
2. 电脑与小车连接到可互通的同一网络。
3. 在电脑用 NoMachine 连接小车当前 IP，进入 Ubuntu 桌面。
4. 在这个桌面中打开“终端 1”。

需要确认小车 IP 时，在小车终端执行：

**【输入命令｜小车终端】**

```bash
hostname -I
```

**【预期输出｜示例，只看，不输入】**

```text
10.125.128.202 192.168.55.1
```

**【判断】** IP 可能因网络或重启变化。Wi-Fi 连接应使用实际无线网卡的局域网地址，不要直接照抄上面的示例 IP。

## 2. 选择 Noetic，加载环境

新开终端后，如果看到下面的问题：

**【预期输出｜交互提示，不是命令】**

```text
ros:noetic(1) foxy(2) ?
```

在这个提示下输入 `1` 并按 Enter：

**【交互输入｜仅在上述问题出现时输入】**

```text
1
```

回到命令提示符后执行：

**【输入命令｜终端 1】**

```bash
source ~/grid_experiment/env.sh
```

**【预期输出｜说明】** 通常没有输出，直接回到提示符，这是正常现象。后续新开的终端也需要先加载这份环境。

## 3. 检查是否已有机器人服务

**【输入命令｜终端 1】**

```bash
~/grid_experiment/bin/gridctl status
```

**【预期输出｜已有导航时可能包含以下节点】**

```text
/amcl
/map_server
/move_base
/limo_base_node
/ydlidar_lidar_publisher
```

**【判断】**

| 当前情况 | 下一步 |
|---|---|
| 刚开机，没有机器人服务，提示无法连接 ROS Master | 可以继续第 4 步启动建图 |
| 正在建图但没有保存 | 先完成保存，再停止 |
| 本实验的旧导航或建图仍在运行 | 停稳后使用下面的停止命令 |
| 有其他终端独立启动底盘、雷达或运动测试 | 先核对原启动来源，避免重复启动 |

需要停止本实验旧服务时执行：

**【输入命令｜终端 1｜需要停止时才执行】**

```bash
~/grid_experiment/bin/gridctl stop
```

**【预期输出｜只看，不输入】**

```text
Experiment session stopped; other sessions were left alone.
```

该命令只停止本实验记录的会话，其他来源的程序需要从原启动来源停止。

## 4. 启动建图，并确认地图来源

本流程按当前阿克曼运动模式编写，请保持机械结构和实际运动模式匹配。

**【输入命令｜终端 1】**

```bash
~/grid_experiment/bin/gridctl map
```

**【预期输出｜只看，不输入】**

```text
Mapping session started; log: /home/agilex/grid_experiment/logs/mapping.log. No navigation goal was sent.
```

这表示后台启动命令已经发出。等待几秒后继续检查：

**【输入命令｜终端 1】**

```bash
~/grid_experiment/bin/gridctl check-live
rostopic info /map
```

**【预期输出｜rostopic info /map 的节选】**

```text
Type: nav_msgs/OccupancyGrid

Publishers:
 * /slam_gmapping (...)
```

**【判断】**

- `/slam_gmapping` 发布 `/map`：正在生成地图，可以继续遥控建图。
- `/map_server` 发布 `/map`：正在加载已保存的地图，不是新建图。
- 多个程序同时发布 `/map`：先处理重复服务，再继续。
- `check-live` 应取得激光、里程计、地图和坐标变换。`error_code = 0` 表示底盘此时未上报故障；非零时看具体告警。

**保存新图之前，必须确认地图来自 `/slam_gmapping`。导航时执行 `save-map`，只是把当前旧地图另存一份。**

## 5. 打开建图 RViz，遥控覆盖场地

**【界面操作】** 在 NoMachine 的 Ubuntu 桌面中新开“终端 2”，如询问 ROS 版本，选择 `1`。

**【输入命令｜终端 2】**

```bash
source ~/grid_experiment/env.sh
rosrun rviz rviz -d "$(rospack find limo_bringup)/rviz/gmapping.rviz"
```

**【预期输出｜说明】** RViz 窗口打开，终端可能继续打印日志。这个终端暂时被 RViz 占用。

**【界面操作｜RViz】**

1. 左侧 **Global Options → Fixed Frame** 设置为 `map`。
2. 勾选 **Map**，其 **Topic** 设置为 `/map`。
3. 勾选 **LaserScan**，其 **Topic** 设置为 `/scan`。
4. 缺少相应显示项时，可用左下方 **Add** 添加 Map 或 LaserScan。
5. 鼠标滚轮调整缩放，观察地图轮廓和激光。

**【现场操作｜不在命令行输入】**

1. 用遥控器或 App 低速驾驶小车，覆盖准备使用的区域和通道。
2. 缓慢转弯，尽量绕行后回到起点附近，观察墙体是否有明显重影或错位。
3. 不要用手推动小车，以免里程计与实际运动不一致。
4. 完成覆盖后停稳，保持建图服务运行，继续保存步骤。

建图阶段通过遥控驾驶；仅有 RViz 的 `2D Nav Goal` 按钮，不代表导航服务已运行。地图总尺寸大，也不代表已覆盖的场地区域足够大。

## 6. 保存新地图

本文统一使用新地图名 **`lab_new01`**。这是操作示例名，不代表小车上已存在该图。保存前可以再次运行第 4 步的 `rostopic info /map`，确认发布者仍为 `/slam_gmapping`。

**【输入命令｜终端 1｜车已停稳，建图仍运行时执行】**

```bash
~/grid_experiment/bin/gridctl save-map lab_new01
```

**【预期输出｜示例，只看，不输入】**

```text
[ INFO] [...]: Waiting for the map
[ INFO] [...]: Received a ... X ... map @ 0.050 m/pix
[ INFO] [...]: Writing map occupancy data to /home/agilex/grid_experiment/maps/lab_new01.pgm
[ INFO] [...]: Writing map occupancy data to /home/agilex/grid_experiment/maps/lab_new01.yaml
[ INFO] [...]: Done
Saved map: /home/agilex/grid_experiment/maps/lab_new01.yaml
```

看到 `Saved map:` 后，检查两个文件：

**【输入命令｜终端 1】**

```bash
ls -lh ~/grid_experiment/maps/lab_new01.*
```

**【预期输出｜示例节选，只看，不输入】**

```text
... /home/agilex/grid_experiment/maps/lab_new01.pgm
... /home/agilex/grid_experiment/maps/lab_new01.yaml
```

**【判断】** `.yaml` 保存地图参数，`.pgm` 保存图像，两者都要保留。看到保存成功且文件存在后，才停止建图。

如果提示同名文件存在，换成 `lab_new02` 等新名字，后续导航命令也要同步替换。新文件名或今天的保存时间，都不能证明内容来自新建图。

## 7. 停止建图

**【界面操作】** 在终端 2 按 **Ctrl+C** 关闭建图 RViz。后台建图还需用下面的命令停止。

**【输入命令｜终端 1｜确认保存成功后执行】**

```bash
~/grid_experiment/bin/gridctl stop
```

**【预期输出｜只看，不输入】**

```text
Experiment session stopped; other sessions were left alone.
```

等待停止完成，再启动定位与导航。

## 8. 选择地图，启动导航

先列出已保存的地图：

**【输入命令｜终端 1】**

```bash
source ~/grid_experiment/env.sh
ls ~/grid_experiment/maps/*.yaml
```

**【预期输出｜示例，实际文件可能不同】**

```text
/home/agilex/grid_experiment/maps/lab_new01.yaml
/home/agilex/grid_experiment/maps/map1.yaml
/home/agilex/grid_experiment/maps/map2.yaml
```

**【判断】** 地图通过导航启动命令选择。RViz 显示 `/map`；其 **File → Open** 用来打开显示配置，不用于选择 `.yaml` 地图。

选择刚才保存的 `lab_new01`：

**【输入命令｜终端 1】**

```bash
~/grid_experiment/bin/gridctl nav ackermann /home/agilex/grid_experiment/maps/lab_new01.yaml
```

**【预期输出｜只看，不输入】**

```text
Navigation session started with physical-mode guard; log: /home/agilex/grid_experiment/logs/navigation.log
```

**【判断】**

- 使用其他地图时，将末尾替换为实际 `.yaml` 完整路径，一次只启动一张地图。
- 已有导航运行且需要换图时，先停稳、执行 `gridctl stop`，再启动所需地图。
- 当前按阿克曼模式使用 `ackermann`，不要为了绕过检查随意更改。
- 导航前让遥控器或 App 释放运动控制权，按设备说明切回指令控制，保持实际运动模式不变。

等待几秒后检查：

**【输入命令｜终端 1】**

```bash
~/grid_experiment/bin/gridctl check-live
~/grid_experiment/bin/gridctl status
pgrep -a -x map_server
```

**【预期输出｜status 中应包含】**

```text
/amcl
/map_server
/move_base
/limo_base_node
/ydlidar_lidar_publisher
```

**【预期输出｜map_server 进程参数示例】**

```text
12345 /opt/ros/noetic/lib/map_server/map_server /home/agilex/grid_experiment/maps/lab_new01.yaml ...
```

**【判断】** 进程编号会变化。重点核对地图文件路径。节点存在、检查完成后，仍需要在 RViz 中核对实际定位。

## 9. 打开导航 RViz

在 NoMachine 桌面终端 2 执行；若仍被旧 RViz 占用，先按 Ctrl+C。

**【输入命令｜终端 2】**

```bash
source ~/grid_experiment/env.sh
rosrun rviz rviz -d "$(rospack find limo_bringup)/rviz/navigation_ackerman.rviz"
```

**【预期输出｜说明】** 导航 RViz 窗口打开，显示第 8 步导航服务加载的地图。终端可能继续打印日志。

注意：模式参数是 `ackermann`，配置文件名是 `navigation_ackerman.rviz`，其中 `ackerman` 结尾只有一个 `n`。

**【界面操作｜RViz】**

1. **Global Options → Fixed Frame** 设置为 `map`。
2. 勾选 **Map**，**Topic** 设置为 `/map`。
3. 勾选 **LaserScan**，**Topic** 设置为 `/scan`。
4. 核对地图是否对应当前场地，必要时调整缩放。
5. 地图不对时，先检查第 8 步的实际文件路径，暂不发送目标。缩放只改变视角，不会改变地图内容。

## 10. 先定位，再发导航目标

### 10.1 设置小车初始位置

**【界面操作｜RViz｜不在命令行输入】**

1. 小车停稳，观察实际位置和车头朝向。
2. 点击顶部 **2D Pose Estimate**。
3. 在地图上小车实际所在位置按住鼠标左键。
4. 沿实际车头方向拖动形成箭头，再松开。
5. 等待定位更新，确认激光点与墙体、固定障碍物基本重合。
6. 确认机器人轮廓没有压在地图墙体或障碍物上。

这是提供初始位置，不是发送行驶目标。位置必须对应小车实际所在位置，不能为了让轮廓离开墙体而随便放到别处。明显不重合时，先重新定位或核实地图。

### 10.2 发送导航目标

**【界面操作｜RViz｜松开目标后可能立即运动】**

1. 确认定位稳定、现场可急停。
2. 点击 **2D Nav Goal**。
3. 在前方附近、开阔且已知可通行的白色区域按住鼠标左键。
4. 拖动箭头设置终点车头朝向，再松开。
5. 第一次用短距离目标，终点方向尽量与当前车头同向，给阿克曼转弯留出空间。
6. 观察路径、障碍物和小车实际运动。

阿克曼模式不能原地旋转。灰色未知区、墙体和过窄通道不适合作为首次目标。**出现导航线不等于已经产生可执行的速度指令。**

## 11. 下次只用已有地图，不重新建图

**【输入命令｜终端 1｜先检查状态】**

```bash
source ~/grid_experiment/env.sh
~/grid_experiment/bin/gridctl status
```

**【判断】** 所需地图的导航已经运行时，直接打开 RViz。相关服务均未启动时，执行下面的启动命令；要换图时先停稳并停止旧实验会话。只有独立底盘与雷达在运行时，见第 14 节的复用方式。

**【输入命令｜终端 1｜确认可以启动后执行】**

```bash
~/grid_experiment/bin/gridctl nav ackermann /home/agilex/grid_experiment/maps/lab_new01.yaml
~/grid_experiment/bin/gridctl check-live
```

然后执行第 9、10 节：打开 RViz、定位、发送目标。使用已有地图无需再执行 `save-map`。

如果只是关闭了 RViz，导航后台仍在运行，直接执行第 9 节两行命令即可。定位服务未重启且实际定位仍准确时，不需要随意重设位置；服务重启或定位丢失时再重新初始化。

## 12. 停止实验和关机

**【现场操作】** 先让车停稳，异常运动时优先使用现场急停。

**【输入命令｜终端 1】**

```bash
~/grid_experiment/bin/gridctl stop
~/grid_experiment/bin/gridctl status
```

**【预期输出｜停止命令通常显示】**

```text
Experiment session stopped; other sessions were left alone.
```

**【界面操作】** 如有其他来源的底盘或运动程序，从原启动来源停止。最后通过 Ubuntu 桌面正常关机，等待系统关闭后按设备要求断电。

关闭 SSH、NoMachine 或 RViz，不等于停止后台导航。`gridctl stop` 只停止本实验会话，不是硬件急停。

## 13. 只有导航线、车不动时怎么检查

**【输入命令｜终端 1】**

```bash
rostopic echo -n 1 /move_base/status
tail -n 60 ~/grid_experiment/logs/navigation.log
```

**【预期输出｜失败目标示例，只看，不输入】**

```text
status: 4
text: "Failed to find a valid control. Even after executing recovery behaviors."
```

**【预期输出｜已到达目标示例，只看，不输入】**

```text
status: 3
text: "Goal reached."
```

**【判断】**

| 输出 | 含义与检查方向 |
|---|---|
| `status: 1` | 目标正在执行；不动时继续检查控制输出和底盘状态 |
| `status: 3` | 系统认为已到达；可能在目标容差内，旧路径线也可能仍保留 |
| `status: 4` | 本次目标失败，结合日志判断 |
| `status_list: []` | 列表没有目标记录，确认是否正确使用 2D Nav Goal |
| `trajectory is not feasible` | 局部轨迹不可行，检查定位、车身重叠障碍物、转弯空间与配置 |
| `Failed to get Lidar Data` | 当时雷达数据异常，检查是否持续出现及实时数据是否恢复 |
| `transform timeout` | 当时坐标变换不及时，检查数据是否持续更新 |

状态列表可能包含历史目标，要核对最新目标和文字说明，不能只看任意一个状态码。

需要进一步检查时，在目标执行期间读取速度：

**【输入命令｜终端 1｜诊断时使用】**

```bash
rostopic echo /cmd_vel
```

**【预期输出｜非零前进指令示例，只看，不输入】**

```text
linear:
  x: 0.1
  y: 0.0
  z: 0.0
angular:
  x: 0.0
  y: 0.0
  z: 0.0
```

**【判断】** 这条命令只读数据，不会让车运动。观察结束按 Ctrl+C。目标结束后可能没有输出；执行中没有非零速度，优先查规划与定位；持续有非零速度却不动，再查控制权、底盘告警和运动反馈。不要通过关闭避障、缩小车身轮廓来强行让车运动。

## 14. 常见提示与地图问题

### 命令或软件包找不到

**【预期输出｜示例，只看，不输入】**

```text
roslaunch: command not found
[rospack] Error: package 'limo_bringup' not found
```

**【输入命令｜重新加载环境后检查】**

```bash
source ~/grid_experiment/env.sh
rospack find limo_bringup
```

不要反复向 `.bashrc` 追加命令。

### 已有会话或相关进程

**【预期输出｜可能出现其中一条，只看，不输入】**

```text
Experiment session already exists. Use gridctl status or gridctl stop.
Other robot ROS processes are running. Check them before starting a second stack.
```

先查看状态并核对原启动来源，不要重复启动或使用 `killall` 批量结束进程。

只有在确认**独立底盘与雷达已正常运行，没有其他建图、定位、EKF、导航或运动控制程序**时，可用下面的复用启动代替完整导航启动：

**【输入命令｜仅在上述条件满足时执行】**

```bash
~/grid_experiment/bin/nav-existing ackermann /home/agilex/grid_experiment/maps/lab_new01.yaml
```

**【预期输出｜只看，不输入】**

```text
Existing base, physical mode and map checks passed. No motion goal will be sent.
Navigation layers started using the existing base. Log: /home/agilex/grid_experiment/logs/navigation_existing.log
```

完整启动与复用启动二选一，复用脚本报冲突时先处理对应来源。复用启动的日志是 `navigation_existing.log`。

### 地图同名或运动模式不匹配

**【预期输出｜可能出现其中一条，只看，不输入】**

```text
Map already exists; choose another name.
Selected mode differs from the reported physical mode
```

同名地图应换新名字，并同步替换导航路径。模式不一致应核对机械结构与实际模式，不要改参数绕过保护。

### 地图内容不对

**【输入命令｜先检查实际加载文件和地图发布者】**

```bash
pgrep -a -x map_server
rostopic info /map
```

**【判断】**

1. 核对实际 `.yaml` 路径，以及 RViz 的 Map Topic 是否为 `/map`。
2. 路径正确但轮廓不符时，检查该地图文件本身的内容，不要仅凭名字和保存日期判断。
3. 最近核对发现：`map_20261204_1` 图像与旧 `map1` 相同，`map_20261204` 与 `map2` 相同。
4. 在导航模式保存，会导出当时加载的地图，不会自动完成新建图。
5. 确实没有所需地图时，重新建图；在 `/slam_gmapping` 仍发布地图时保存，再停止建图。

## 15. 输入命令速查表

本表全部为**需要输入的命令**，但仍须按前文顺序和条件使用，不要整表连续执行。

| 用途 | 输入命令 |
|---|---|
| 加载环境 | `source ~/grid_experiment/env.sh` |
| 查看状态 | `~/grid_experiment/bin/gridctl status` |
| 开始新建图 | `~/grid_experiment/bin/gridctl map` |
| 查看地图来源 | `rostopic info /map` |
| 保存新地图 | `~/grid_experiment/bin/gridctl save-map lab_new01` |
| 停止本实验服务 | `~/grid_experiment/bin/gridctl stop` |
| 列出地图 | `ls ~/grid_experiment/maps/*.yaml` |
| 使用指定地图导航 | `~/grid_experiment/bin/gridctl nav ackermann /home/agilex/grid_experiment/maps/lab_new01.yaml` |
| 检查实时数据 | `~/grid_experiment/bin/gridctl check-live` |
| 查看实际地图路径 | `pgrep -a -x map_server` |
| 查看目标状态 | `rostopic echo -n 1 /move_base/status` |

建图 RViz 命令见第 5 节，导航 RViz 命令见第 9 节。`2D Pose Estimate` 和 `2D Nav Goal` 是 RViz 按钮名称，不是命令行指令。
