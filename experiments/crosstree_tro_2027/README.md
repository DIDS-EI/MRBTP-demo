# CrossTree · T-RO 2027

实验的统一入口。复用本仓库中的 RankedPolicy、机器人仿真模型和传感接口。固定试次与论文共用同一份归档，默认按相邻的 IEEE-TRO-MRBTP 仓库定位。路径变化时用 CROSSTREE_TRO 指向 neurosymbolic_plan_20261214。

从 mrbtp-demo 根目录执行以下命令即可重新核验 原始配对与复测、新增 1054 次工位记录、两组各 72 次基线分派、三次接口复测与实机占位标注。此操作无需网络或真机。

    .venv/bin/python -B experiments/crosstree_tro_2027/run.py verify

可选参数 joint-score、native-score、replay 分别重新评分和生成可视化页面。joint 在已有语言解析结果上运行缺失的 MuJoCo 主试次，已存在记录会跳过，需使用具备 MLX、MuJoCo、视觉权重与机器人资产的 Python 环境。upstream-check 核对两个固定提交，未找到仓库时从公开来源拉取。

- [联合闭环源码与完整复现顺序](https://github.com/Caiyishuai/CrossTree/blob/main/neurosymbolic_plan_20261214/ns_eval/joint/README.md)
- [交互轨迹回放](https://github.com/Caiyishuai/CrossTree/blob/main/neurosymbolic_plan_20261214/ns_eval/joint/viewer.html)
- [官方基线调用、程序解释、仿真和计分](https://github.com/Caiyishuai/CrossTree/blob/main/neurosymbolic_plan_20261214/ns_eval/Native_baselines/README.md)
- [真机拟定协议与离线验收器](https://github.com/Caiyishuai/CrossTree/blob/main/neurosymbolic_plan_20261214/ns_eval/Hardware_validation/README.md)

这里的脚本不连接硬件。

从 GitHub 下载两个仓库后，可在当前仓库根目录运行

    export CROSSTREE_TRO="$(cd ../CrossTree/neurosymbolic_plan_20261214 && pwd)"
    python3 -B experiments/crosstree_tro_2027/run.py verify

离线核验需要 Python 3.11、Pillow、PyMuPDF。重跑推理与物理仿真另需模型、AI2-THOR、MuJoCo 及机器人资产。第三方网格独立获取，LIMO ROS 资产来源为 [agilexrobotics/limo_ros](https://github.com/agilexrobotics/limo_ros/tree/4c78efc674cfc154012fe851fbda89c50be5b983)。

## 多工位与异构团队扩展

| 工作 | run.py 的参数 | 运行环境 |
|---|---|---|
| 检查两套归档及论文数字 | verify | Python 3.11、Pillow 和 PyMuPDF |
| 重算多工位与追加表达 | joint-more-score | Python 3.11 和 Pillow |
| 重算四个布局的对照 | native-more-score | Python 3.11 |
| 生成离线对比页 | compare | Python 3.11 |
| 语言提取与物理试次 | joint-more-language → joint-more | 本地 MLX、MuJoCo、DINOv2、相应模型与网格 |
| 核对版本与采集布局 | upstream-check → native-inventory | Git、AI2-THOR |
| 运行官方规划及格式对照 | native-generate → native-format → native-receipts | 本地 MLX、Fast Downward |
| 执行白名单技能 | native-execute → native-literals | AI2-THOR |

完整运行请在工作副本中按说明另存旧输出。计分和离线检查可以直接对下载的归档运行。各阶段共享任意布局下的两个仓库，通过 MRBTP_DEMO 和 CROSSTREE_TRO 定位。初始版本与扩展数据独立计数，部分请求或物理复位重复使用。

- [工位设计、语言结果及初态配对](https://github.com/Caiyishuai/CrossTree/tree/main/neurosymbolic_plan_20261214/ns_eval/joint_more)
- [厨房任务、程序及 Unity 轨迹](https://github.com/Caiyishuai/CrossTree/tree/main/neurosymbolic_plan_20261214/ns_eval/Native_baselines/expanded)
