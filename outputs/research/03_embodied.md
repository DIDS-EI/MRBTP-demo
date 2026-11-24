# 03 具身落地专项：LLM 分布式认知智能体协同

> 调研时点：2026 年 11 月。对应报告《大模型的分布式认知智能体协同》中「这些多智能体协同到底有没有在具身（embodied / 机器人）上落地」一问。
> 本文按「逐篇核实 → 按维度归纳 → 阶段判断」组织。所有 arXiv ID、标题、作者、会议、数值均经 arXiv / OpenReview / 会议论文集 / 项目主页核对；无法核实的条目一律标「待核实」并附检索线索，不作推断填充。

---

## 0. 核实口径与证据等级

**证据等级**（后文表格中「依据」列使用）：

- **L1**：arXiv abs 页 / 会议官方论文集（ICLR、CVPR openaccess、IEEE Xplore、NeurIPS Proceedings）直接给出标题、作者、ID、日期。
- **L2**：arXiv HTML/PDF 正文、项目主页、官方 GitHub README 给出架构、平台、数值。
- **L3**：二手索引（Scholar / alphaXiv / emergentmind / 中文科技媒体）给出的补充数字，标注来源性质，不作为唯一凭据。

**几处 ID 陷阱已在核实时排除**（说明为何本报告不做「想当然」的抄录）：

| 检索中出现的错误形式 | 正确 ID | 说明 |
|---|---|---|
| `arxiv.org/abs/arXiv:2411.9022` | `2411.09022`（DART-LLM） | URL 少一位，arXiv Cite as 明确为 2411.09022 |
| `arxiv.org/abs/arXiv:2506.9049` | `2506.09049`（VIKI-R） | 同上 |
| `arxiv.org/html/2411.4679v2` | `2411.04679`（CaPo） | URL 截断；alphaxiv、arXiv HTML 与 ICLR 引用一致为 2411.04679 |
| `arxiv.org/prevnext?id=2409.20559&function=next` | `2409.20560`（LaMMA-P） | 相邻条目跳转页，正文 Cite as 为 2409.20560 |
| `arxiv.org/abs/2407.09551`、`2407.16574` | 均非 LLaMAR | 已逐一打开核验：前者为图像生成去偏（RLAIF），后者为 TLCR（RLHF token 级奖励），与具身多机器人无关 |

**用户点名条目中需要更正 / 澄清的 4 处**（详见 A5）：

1. **PARTNR** 的 arXiv ID 是 `2411.00081`（2024-10-31，FAIR/Meta），且它的主体是**人机协作**（human–robot），不是多机器人互协同。
2. **SMART-LLM** 最终发表于 **IROS 2024**（pp.12140–12147，DOI `10.1109/IROS58592.2024.10802322`），而 arXiv v1 自注「Submitted to ICRA 2024」——两个会议口径不一致，应以正式发表为准。
3. **EMAS `2502.11518` 核实无误**，但完整标题是 *Generative Multi-Agent Collaboration in Embodied AI: A Systematic Review*，EMAS 是文中对「具身多智能体系统」的缩写，并非标题。
4. **"Reinforced Embodied Coordination"** 未检索到该精确标题的论文（详见 A5），最接近的是 ReAd（`2405.14314`）与 VIKI-R（`2506.09049`）。

---

## A. 逐篇核实清单

### A1. 身份核实（2023–2024 奠基工作，用户点名优先）

| # | 工作 | arXiv ID | 完整标题 | 已核实作者 | 年份·会议 | 依据 |
|---|---|---|---|---|---|---|
| 1 | **CoELA** | `2307.02485` | Building Cooperative Embodied Agents Modularly with Large Language Models | Hongxin Zhang, Weihua Du, Jiaming Shan, Qinhong Zhou, Yilun Du, Joshua B. Tenenbaum, Tianmin Shu, Chuang Gan | ICLR 2024 | L1（arXiv v2 自注 ICLR24 + proceedings.iclr.cc） |
| 2 | **RoCo / RoCoBench** | `2307.04738` | RoCo: Dialectic Multi-Robot Collaboration with Large Language Models | Zhao Mandi, Shreeya Jain, Shuran Song | ICRA 2024（DOI `10.1109/ICRA57147.2024.10610855`） | L1（IEEE Xplore + arXiv v1） |
| 3 | **SMART-LLM** | `2309.10062` | SMART-LLM: Smart Multi-Agent Robot Task Planning using Large Language Models | Shyam Sundar Kannan, Vishnunandan L. N. Venkatesh, Byung-Cheol Min | **IROS 2024**（pp.12140–12147） | L1（NSTL / IEEE 记录；arXiv v1 写 ICRA 2024 投稿） |
| 4 | **PARTNR** | `2411.00081` | PARTNR: A Benchmark for Planning and Reasoning in Embodied Multi-agent Tasks | Matthew Chang 等 20 人（FAIR/Meta，按字母序） | 2024-10-31，arXiv preprint | L1 |
| 5 | **Habitat 3.0** | `2310.13724` | Habitat 3.0: A Co-Habitat for Humans, Avatars and Robots | Xavier Puig 等 23 人（Meta FAIR） | 2023-10-19，arXiv preprint | L1 |
| 6 | **Scalable / Centralized vs Decentralized** | `2309.15943` | Scalable Multi-Robot Collaboration with Large Language Models: Centralized or Decentralized Systems? | Yongchao Chen, Jacob Arkin, Yang Zhang, Nicholas Roy, Chuchu Fan | ICRA 2024（pp.4311–4317） | L1（Scholar 会议记录 + arXiv HTML v2） |

### A2. 身份核实（多机器人协同框架与 2025–2026 新工作）

| # | 工作 | arXiv ID / 出处 | 完整标题 | 已核实作者（含单位线索） | 年份·会议 | 依据 |
|---|---|---|---|---|---|---|
| 7 | **LaMMA-P** | `2409.20560` | LaMMA-P: Generalizable Multi-Agent Long-Horizon Task Allocation and Planning with LM-Driven PDDL Planner | Xiaopan Zhang, Hao Qin, Fuquan Wang, Yue Dong, Jiachen Li（UC Riverside / Penn State） | ICRA 2025 | L1 |
| 8 | **DART-LLM** | `2411.09022` | DART-LLM: Dependency-Aware Multi-Robot Task Decomposition and Execution using Large Language Models | Yongdong Wang, Runze Xiao, Jun Younes Louhi Kasahara, Ryosuke Yajima, Keiji Nagatani, Atsushi Yamashita, Hajime Asama（东京大学系） | 2024-11；投稿 ICRA 2025 | L1 |
| 9 | **RoboOS** | `2505.03673` | RoboOS: A Hierarchical Embodied Framework for Cross-Embodiment and Multi-Agent Collaboration | Huajie Tan, Xiaoshuai Hao, Minglan Lin, Pengwei Wang, Yaoxu Lyu, Mingyu Cao, Zhongyuan Wang, Shanghang Zhang（北大 / 智源 BAAI，中国团队） | 2025-05 | L1 |
| 10 | **COHERENT** | `2409.15146` | COHERENT: Collaboration of Heterogeneous Multi-Robot System with Large Language Models | Kehui Liu, Zixin Tang, Dong Wang, Zhigang Wang, Bin Zhao, Xuelong Li（中国团队） | 2024-09；投稿 ICRA 2025 | L1 |
| 11 | **CaPo** | `2411.04679` | CaPo: Cooperative Plan Optimization for Efficient Embodied Multi-Agent Cooperation | Jie Liu, Pan Zhou, Yingjun Du, Ah-Hwee Tan, Cees G. M. Snoek, Jan-Jakob Sonke, Efstratios Gavves（阿姆斯特丹大学 / SMU） | ICLR 2025 | L1（arXiv HTML v2 + Scholar） |
| 12 | **EMAC+** | `2505.19905` | EMAC+: Embodied Multimodal Agent for Collaborative Planning with VLM+LLM | Shuang Ao, Flora D. Salim, Simon Khan | 2025-05（v2 2025-10） | L1 |
| 13 | **CoTS** | CVPR 2025, pp.29513–29522, DOI `10.1109/CVPR52734.2025.02748`；arXiv ID **待核实** | Collaborative Tree Search for Enhancing Embodied Multi-Agent Collaboration | Lizheng Zu, Lin Lin, Song Fu, Na Zhao, Pan Zhou（哈工大 / SMU，中国团队） | CVPR 2025 | L1（CVF openaccess + 官方 GitHub `zulihit/CoTS`） |
| 14 | **EMOS** | `2410.22662` | EMOS: Embodiment-aware Heterogeneous Multi-robot Operating System with LLM Agents | Junting Chen, Checheng Yu, Xunzhe Zhou, Tianqi Xu, Yao Mu, Mengkang Hu, Wenqi Shao, Yikai Wang, Guohao Li, Lin Shao（NUS / 上海AI Lab / 清华等，中国团队） | ICLR 2025 | L1 |
| 15 | **MHRC** | `2409.16030` | MHRC: Closed-loop Decentralized Multi-Heterogeneous Robot Collaboration with Large Language Models | Wenhao Yu, Jie Peng, Yueliang Ying, Sai Li, Jianmin Ji, Yanyong Zhang（中国团队） | 2024-09 | L1 |
| 16 | **ReAd** | `2405.14314` | Towards Efficient LLM Grounding for Embodied Multi-Agent Collaboration | Yang Zhang, Shixin Yang, Chenjia Bai, Fei Wu, Xiu Li, Zhen Wang, Xuelong Li（清华 / 西工大 / TeleAI 中国电信 / 浙大，中国团队） | 2024-05（v4 2025-09） | L1 |
| 17 | **Heterogeneous Ad Hoc Teamwork** | `2406.12224` | Leveraging Large Language Model for Heterogeneous Ad Hoc Teamwork Collaboration | Xinzhu Liu, Peiyan Li, Wenju Yang, Di Guo, Huaping Liu（清华 / 北邮，中国团队） | RSS 2024 | L1 |
| 18 | **HumanTHOR** | `2406.06498` | Demonstrating HumanTHOR: A Simulation Platform and Benchmark for Human-Robot Collaboration in a Shared Workspace | 清华 / 北邮团队 | RSS 2024 | L3（中文科技媒体给出 ID 与出处，未逐页打开核验，标**待复核**） |
| 19 | **SayCoNav** | `2505.13729` | SayCoNav: Utilizing Large Language Models for Adaptive Collaboration in Decentralized Multi-Robot Navigation | Abhinav Rajvanshi, Pritish Sahu, Tixiao Shan, Karan Sikka, Han-Pang Chiu | 2025-05 | L1 |
| 20 | **VIKI-R / VIKI-Bench** | `2506.09049` | VIKI-R: Coordinating Embodied Multi-Agent Cooperation via Reinforcement Learning | Li Kang, Xiufeng Song, Heng Zhou, Yiran Qin, Jie Yang, Xiaohong Liu, Philip Torr, Lei Bai, Zhenfei Yin（上海交大 / 上海AI Lab / 中科大 / 牛津 / 港中深，中国团队） | NeurIPS 2025 Datasets & Benchmarks（v3 2026-01） | L1 |
| 21 | **RoboOS-NeXT** | `2510.26536` | RoboOS-NeXT: A Unified Memory-based Framework for Lifelong, Scalable, and Robust Multi-Robot Collaboration | Huajie Tan, Cheng Chi, Xiansheng Chen, Yuheng Ji 等 24 人（北大 / 智源，中国团队） | 2025-10 | L1 |
| 22 | **RoboMIND** | `2412.13877` | RoboMIND: Benchmark on Multi-embodiment Intelligence Normative Data for Robot Manipulation | Kun Wu, Chengkai Hou, Jiaming Liu 等 36 人 | RSS 2025 | L1 |
| 23 | **RoboMIND 2.0 / MIND-2** | `2512.24653` | RoboMIND 2.0: A Multimodal, Bimanual Mobile Manipulation Dataset for Generalizable Embodied Intelligence | Chengkai Hou, Kun Wu, Jiaming Liu 等 33 人 | 2025-12（v3 2026-02） | L1 |
| 24 | **MINDcraft / MineCollab** | `2504.17950` | Collaborating Action by Action: A Multi-agent LLM Framework for Embodied Reasoning | Isadora White, Kolby Nottingham, Ayush Maniar, Max Robinson, Hansen Lillemark, Mehul Maheshwari, Lianhui Qin, Prithviraj Ammanabrolu | 2025-04 | L1 |
| 25 | **Seeing Together / CoopSR / EgoTeam** | `2605.18431` | Seeing Together: Multi-Robot Cooperative Egocentric Spatial Reasoning with Multimodal Large Language Models | Kunyu Peng, Zhikun Zhou, Kailun Yang, Di Wen, Ruiping Liu, Yufan Chen, Junwei Zheng, Hao Shi, Yi Zhou, M. Saquib Sarfraz, Danda Pani Paudel, Luc Van Gool | 2026-05（v2） | L1（注意 v1/v2 方法名不一致：SG-CoR ↔ SP-CoR，见 A5） |
| 26 | **ROSClaw** | `2604.04664` | ROSClaw: A Hierarchical Semantic-Physical Framework for Heterogeneous Multi-Agent Collaboration | Rongfeng Zhao, Xuanhao Zhang, Zhaochen Guo, Xiang Shao, Zhongpan Zhu, Bin He, Jie Chen | 2026-04-06 | L1 |
| 27 | **ECI（浙大）** | `2606.27929` | When Multi-Robot Systems Meet Agentic AI: Towards Embodied Collective Intelligence | Yuxuan Yan, Yuanyuan Jia, Qianqian Yang（浙江大学） | 2026-06-26 | L1 |
| 28 | **Closed-Loop Multi-Robot Manipulation** | `2607.06990` | A Closed-Loop Multi-Agent Framework for Robust Multi-Robot Manipulation | Yi-Xiang He, Lan Wei, Haoming Cen, Jian-Jian Jiang, Zhuohao Li, Guanxing Lu, Yihan Yang, Dandan Zhang, Wei-Shi Zheng（中山大学 / 帝国理工 / 清华深研院，中国团队） | RSS 2026 | L1（arXiv HTML v1 + 会议报道） |
| 29 | **Physical Agentic AI** | `2608.22657` | Physical Agentic AI: An Architecture for Orchestrating a Robot Crew with LLMs | Xinyuan Liu, Eren Sadikoglu, Riana Chatterjee, Ransalu Senanayake | 2026-08-23 | L1 |

### A3. 综述 / benchmark / challenge

| # | 名称 | arXiv ID / 出处 | 说明 | 依据 |
|---|---|---|---|---|
| 30 | **EMAS 综述** | `2502.11518` | *Generative Multi-Agent Collaboration in Embodied AI: A Systematic Review*；Di Wu, Xian Wei, Guang Chen, Hao Shen, Xiangfeng Wang, Wenhao Li, Bo Jin（中国团队）；2025-02-17；按系统架构与具身模态分类，拆解 perception / planning / communication / feedback | L1（**用户给的 ID 正确**） |
| 31 | **Multi-agent Embodied AI 综述** | `2505.05108` | *Multi-agent Embodied AI: Advances and Future Directions*；Zhaohan Feng, Ruiqi Xue, Lei Yuan, Yang Yu 等；2025-05；指出既有研究多依赖简化模型、缺动态开放环境 | L1 |
| 32 | **LLM for MRS 综述** | `2502.03814` | *Large Language Models for Multi-Robot Systems: A Survey*；Peihan Li, Zijian An, Shams Abrar, Lifeng Zhou；v1 2025-02，**v5 2026-05**；按高层任务分配 / 中层运动规划 / 低层动作生成 / 人类介入分层；明确点名幻觉、时延、数学推理、缺 benchmark 为瓶颈 | L1 |
| 33 | **MARS Challenge** | 主页 `mars-eai.github.io/MARS-Challenge-Webpage/`；报告 `2601.18733` | NeurIPS 2025 SpaVLE Workshop；两赛道：①多智能体具身规划（VIKI-Bench + ManiSkill3 + RoboCasa）②多智能体控制策略（RoboFactory + ManiSkill3，多台 Panda 臂）。2025-08 热身 / 09 正式 / 10-31 结束 / 12 公布；报告 2026-01-26 | L1 |
| 34 | **MAT-THOR** | 随 `2409.20560` | LaMMA-P 提出的 AI2-THOR 家务多机器人 benchmark（两级复杂度） | L2 |
| 35 | **Habitat-MAS** | 随 `2410.22662` | EMOS 提出的异构多机器人 benchmark（操作 / 感知 / 导航 / 多层重排） | L2 |
| 36 | **VIKI-Bench** | 随 `2506.09049` | 三层：agent activation / task planning / trajectory perception；多 embodiment、多视角 | L2 |
| 37 | **CoopSR / EgoTeam** | 随 `2605.18431` | 114,227 QA、19 类问题、4 难度、3 种团队规模（Habitat + iGibson）；另含约 2,326 条真机 QA（两台四足采集） | L2 |
| 38 | **RoCoBench / RoCoBench-Text** | 随 `2307.04738` | 6 个桌面多机器人任务 + 纯文本推理数据集 | L2 |
| 39 | **PARTNR** | 随 `2411.00081` | 100,000 条自然语言任务 / 60 栋房屋 / 5,819 种物体；4 类任务（无约束、空间、时序、异构能力） | L2 |
| 40 | **MineCollab** | 随 `2504.17950` | Minecraft 中多 LLM 智能体协作推理 benchmark | L2 |

### A4. 逐篇的 B 维度速查表

> 「真机」列严格区分：**真多机**＝≥2 台实体机器人在同一闭环里协同；**人机**＝1 机 + 1 人；**单次演示**＝有物理执行但非受控统计；**无**＝纯仿真。

| 工作 | ①协同主体 | ②架构 | ③仿真平台 | ③真机 | ④任务 / 通信 / 记忆 | ⑤定量结论与局限 |
|---|---|---|---|---|---|---|
| **CoELA** `2307.02485` | 2 个具身 agent 真协同；另有人机 user study | **去中心化**，每 agent 一套 LLM 认知架构；通信**占用一个环境步**（有代价）、部分可观测 | TDW-MAT、C-WAH(VirtualHome-Social) | **无** | 搬运/家务重排；自然语言消息；五模块含 Memory（语义/情景/程序）、显式对「他人状态」建模；无符号化 ToM | GPT-4 较 MHP/RHP 基线效率提升 **>40%**，C-WAH 平均步数降 **45–49%**；TDW-MAT Transport Rate **0.71–0.85** vs RHP 0.61；CoLLAMA（LoRA 微调 LLaMA-2-13B）TR≈0.70。LLaMA-2 原生明显落后。**仅 2 agent、全仿真** |
| **RoCo** `2307.04738` | 仿真多臂（示例中 2–3 个 agent）；真机是**人机** | **去中心化对话式**（dialectic multi-round dialogue），每臂一个 LLM；LLM 出子任务 + waypoint，交给**集中式 multi-arm motion planner** | RoCoBench 桌面操作（具体物理引擎**待核实**，项目页未标注）；RoCoBench-Text 为纯文本 | **1 台 UR5 机械臂 + 1 位人类**（型号来自致谢） | Sort Cubes / Pack Grocery / Make Sandwich / Sweep Floor / Arrange Cabinet / Move Rope；自然语言对话 + 环境碰撞检测反馈（in-context replan）；无共享记忆/ToM | 论文只报「6 任务均高成功率」，项目页**未给数值**（待核实原论文表）；真机瓶颈被明确归因为 **OWL-ViT 目标检测错误**；真机**不是多机器人协同** |
| **SMART-LLM** `2309.10062` | 异构多机器人**任务规划**（仿真 + 真机） | **集中式**：单一 LLM 分四阶段（分解→联盟形成→任务分配→执行），输出 Python 代码调用**预编程低层 API** | AI2-THOR（36 任务 / 4 复杂度等级） | **真机**：real mobile robots 做 visibility coverage、object image capture；heterogeneous robot teams；**具体台数未在可核实来源中明确（待核实）** | 开关灯/电视、巡逻覆盖、物体搬取；结构化 Pythonic prompt，**无 agent 间通信、无 ToM** | 指标 SR / TCR / GCR / RU / Executability；elemental 近 1.00，compound/complex 约 **70%**；GPT-4、Claude-3 最优，Llama-2-70B 因 Pythonic prompt 可比肩；消融显示去掉 coalition formation 或代码注释明显掉点。**LLM 只出计划，执行确定性** |
| **PARTNR** `2411.00081` | **人机协作**（1 机器人 + 1 人/LLM 伙伴），非多机器人互协同 | **集中式 LLM planner**（ReAct / 微调小模型）；比较「单人 / 两人 / Human-ReAct / Human-Finetuned」 | Habitat 3.0 仿真（真人通过 interface 与仿真机器人协作） | **无**（明确说明：真机 + 真人难规模化评估，故用仿真） | 家务；空间/时序/异构能力约束；需任务分工与**跟踪伙伴进度**；自然语言 | **LLM + 真人需 1.5× 步数 vs 两人协作、1.1× vs 单人**（即 AI 伙伴反而是负担）；微调小模型可比大 9× 模型、推理快 **8.6×**；SoTA 模型「协调差、任务跟踪与错误恢复失败」 |
| **Habitat 3.0** `2310.13724` | 机器人 + 人形 avatar / 真人（人在回路） | **非 LLM 工作**：RL / heuristic 端到端与启发式基线 | Habitat 3.0 仿真 + HSSD-200 + VR/键鼠人在回路 | **无**（配套发布 HomeRobot 硬件栈，但论文实验在仿真） | Social Navigation、Social Rearrangement；**隐式**协同（让路等涌现行为），无语言通信模块 | 学到让路等涌现行为；人在回路评估与自动 avatar 评估的策略排序一致。**是平台/基础设施，不是 LLM 分布式认知协同** |
| **Scalable / C vs D** `2309.15943` | 多机器人（2D 网格 + 3D 机械臂） | **本项最关键的架构对照**：DMAS（完全去中心，每机一 LLM 轮流对话）/ CMAS（单 LLM 集中）/ HMAS-1（中央初始化 + 去中心讨论）/ HMAS-2（中央出计划 + 各机局部 LLM 反馈迭代） | 4 个 2D 仓库任务（BoxNet1/2、Warehouse、BoxLift）；3D **PyBullet** + ViLD 视觉转文本 + 动力学误差 | **无** | 箱子搬运/协同抬箱/避碰；LLM 间自然语言对话 + 规则 verifier 语法检查 | 2D 平均成功率：HMAS-2 **82.5 / 57.5 / 62.5 / 100%**，全面最优；DMAS **25 / 0 / 0 / 52.5%** 且最耗 token；CMAS 最省 token（归一化 1.0–4.09）但扩展性差；DMAS token 高达 **48.56–50.34×**、API calls 16–37×。规模：2D 最多 **32** 机，Warehouse/BoxLift 只到 **10**，3D 只到 **6 臂**，每配置仅 10 trials。GPT-3.5 远逊 GPT-4。**假设每个 LLM 拥有环境完备知识**（详见 B5） |
| **LaMMA-P** `2409.20560` | 异构多机器人 | **集中式**：LM 把指令转 PDDL，再由经典启发式搜索规划器分解/分配 | MAT-THOR（AI2-THOR） | **无** | 家务长程；结构化 PDDL，**无通信、无 ToM** | 较 SMART-LLM **成功率 +105%、效率 +36%**；称支持任意机器人数、免改算法扩展。局限：纯仿真、动作确定性、PDDL 域需人工定义 |
| **DART-LLM** `2411.09022` | 多机器人 | **集中式**：QA-LLM 用 DAG 建模任务依赖 → Breakdown Function 分配 → Actuation + VLM 检测 | 仿真（三级任务复杂度；平台**待核实**） | **待核实**（论文提到 videos/code，未核实到真机统计） | 长程 + 复杂依赖 + 并行执行；结构化 DAG / 机器人分配，无通信 | DeepSeek-r1-671B 成功率最高，Llama-3.1-8B 响应时延最稳；显式依赖建模显著提升小模型 → 可部署资源受限平台 |
| **RoboOS** `2505.03673` | **3 台异构真机协同**（单臂/双臂/人形/轮式） | **集中式「云脑 + 边缘小脑」**：一个 RoboBrain(MLLM) 全局感知与决策；**Real-Time Shared Memory**（空间/时间/本体记忆）同步；每机是 Cerebellum 技能库而非独立 LLM 认知；edge-cloud + 云端分布式推理 | —（以真机为主） | **Unitree Humanoid G1 + AgileX 双臂 + RealMan 单臂**，餐厅/家庭/超市；「apple-and-knife delivery」把子任务动态分给 3 台 | 长程递送/服务；**显式共享记忆**（时空同步中枢），无 agent 间协商 | 论文与 GitHub 强调 extensive real-world experiments 与异构支持；**可核实来源中未给出统一成功率对照表（待核实）**。共享记忆是显式模块，但认知仍单点 |
| **COHERENT** `2409.15146` | 异构多机器人（四旋翼 / 机器狗 / 机械臂） | **集中式分层 + 执行器各带一个 LLM**：central task assigner 出提案，robot executor 选动作并做 self-reflection 反馈，PEFA 循环；executor 的 LLM **不参与平等协商** | 5 个大场景 / 100 长程任务 | **有真机演示**：一次「取物」六步演示（机器狗开门→无人机穿越→机械臂装篮→返回），来源明确标注「**是一次演示，非受控比较**」 | 长程取物/跨能力交接；结构化反馈消息；无 ToM | 成功率与执行效率大幅超既有方法（具体数值**待核实原论文表**）；局限：仿真基准 + 单次真机演示 |
| **CaPo** `2411.04679` | 2 个具身 agent 真协同 | **去中心化多轮讨论**：先协作生成 meta-plan（含分工/步骤），执行中按进展自适应重规划；**显式通信预算**（consensus 或预算耗尽即止） | TDW-MAT、C-WAH | **无** | 搬运/搜索救援类比；自然语言多轮讨论；长期战略计划（隐式共同基础） | 较 CoELA 完成率：GPT-3.5 **+16.7%**、GPT-4 **+4.7%**（增益随底座变强而收窄）；消除冗余动作。局限：仍是 2 agent 仿真，讨论轮数/token 成本高 |
| **EMAC+** `2505.19905` | **单 agent 内部 LLM↔VLM 协作**，不是多机器人 | 单一 LLM 静态/动态计划 + 单一 VLM 低层视觉控制，双向训练（DPO + LoRA） | ALFWorld、RT-1 | **无** | 单机器人操作/家务；模块间反馈，非 agent 间通信 | 抗噪观测、样本效率提升。**名称含 "Collaborative" 但指模块协作，属「名不副实」条目** |
| **CoTS** CVPR 2025 | 2 个具身 agent（Alice/Bob）真协同 | **去中心化**：共享 MCTS 树里多分支提案 + 互评打分 + LLM-driven reward 反向传播；plan evaluation 模块只在失效时触发重规划 | C-WAH、TDW-MAT | **无** | 长程协作；结构化树内对话；扩展记忆存协作方案并把空间距离纳入感知 | 显著优于 CoELA/RoCo 类方法（数值**待核实原论文表**）；GPT-4 > GPT-3.5；基于 LangGraph 实现。局限：搜索带来额外 LLM 调用开销、仍是 2 agent 仿真 |
| **EMOS** `2410.22662` | 异构多机器人（无人机 / 有腿 / 轮式带臂） | **分层多智能体**：以「Robot Resume」自读 URDF + 运动学工具生成物理能力描述，取代人工角色设定 | Habitat-MAS（Habitat） | **无** | 操作 / 感知 / 导航 / 多层重排；结构化能力描述（非自然语言闲聊） | 消融证明 Robot Resume 与分层设计是必要条件；论文自述按 HMRS 自动化分级「**尚无系统达到 Level 4 全自动化**」 |
| **MHRC** `2409.16030` | 3 类异构机器人（移动 / 操作 / 移动操作） | **去中心化闭环**：每机 LLM + 文本反馈 + CoT；移动机器人探索建图并把物体位置告知移动操作机器人 | PyBullet，3 种房间布局 × 3 类任务 | **无** | 探索 / 运输 / 整理；自然语言 + 结构化文本反馈；可主动求助 | 多 LLM 底座对比 + 模块消融验证有效性（具体数值**待核实**）；纯仿真 |
| **ReAd** `2405.14314` | 多 agent 协作（游戏 + 桌面操作） | 引入 MARL 的**序贯 advantage(critic)** 做信度分配，把 LLM 当优化器生成最大化 advantage 的动作；**替代**「物理验证」与「自我反思」 | Overcooked-AI、RoCoBench 困难变体 | **无** | 协作烹饪 / 桌面操作；反馈是**标量 advantage**，非自然语言协商 | 成功率超基线，且显著减少 agent 交互步数与 **LLM 查询轮数**；有 advantage-weighted regression 向多智能体扩展的理论分析。局限：需训练 critic，仿真 |
| **Heterogeneous Ad Hoc Teamwork** `2406.12224` | Ad hoc 机器人加入既有异构团队 | **去中心化**（明确 decentralized），training-free 层次动态 planner + IRoT（Interactive Reflection of Thoughts） | 自建 benchmark：异构 ad hoc multi-agent tidying-up | **有真机物理验证**：宇树四足、松灵小机器人、云迹移动机器人等异构机器人（台数**待核实**） | 整理收拾；无先验协调、需现场推断队友策略（**最接近显式心智理论/对手建模**的一类） |  Extensive 对比与消融（数值**待核实**）；论文附真机视频。RSS 2024 |
| **SayCoNav** `2505.13729` | 异构多机器人团队 | **去中心化**：LLM 先生成全局协作策略，之后**每机一个 LLM** 独立规划，导航中共享信息并持续更新各自计划 | ProcTHOR / AI2-THOR，MultiON 多目标导航 | **无**（论文把「部署到真实多机器人平台」列为 future work） | 未知大场景搜索；自然语言信息共享；无持久共享记忆 | 搜索效率最多 **+44.28%**；可动态适应队伍构成变化。局限：偶发 LLM 幻觉；紧耦合操作/感知任务未覆盖 |
| **VIKI-R / VIKI-Bench** `2506.09049` | 多种 embodiment 的具身多智能体 | **集中式单 VLM**：CoT 示范微调 + 多级奖励 RL；输出 agent 激活/任务规划/轨迹感知，不是多 LLM 协商 | VIKI-Bench（视觉驱动 benchmark） | **无** | 三层视觉推理；结构化监督信号；RL 涌现组合式协作模式 | NeurIPS 2025 D&B；显著优于各层基线（数值**待核实**）。是 benchmark + 单一 VLM 方法，不是分布式认知 |
| **RoboOS-NeXT** `2510.26536` | 异构多机器人 | **集中式 Brain–Cerebellum + 统一共享记忆 STEM**（空间场景几何 / 时间事件史 / 本体能力档案）；Brain 检索并更新 STEM 出全局计划，局部控制器执行 | 餐厅 / 超市 / 家庭，**600 个任务** | **有真机演示**：人形 + 多臂机器人（「real-world demonstrations」，非受控统计） | 长程服务；**共享记忆即长期共同基础**；动态任务再分配、故障容错（机器人离线时 Brain 用 STEM 重规划） | L3 二手解析给出：复杂餐厅任务成功率 **79.2%**；AEST 执行步数降 **20–70%**；同构团队 1→5 台步数降 **76%** 且成功率稳定；无记忆基线在长序列常完全失败。**数值来自二手解析，建议以原文表格复核** |
| **RoboMIND / 2.0** `2412.13877`、`2512.24653` | 主要是**多 embodiment 数据集**（4~6 种机器人形态各自采集），不是多机器人同时协同 | 分层双系统 MIND-2：MIND-2-VLM 高层语义分解 + MIND-2-VLA 低层动作；offline RL(IQL) | Isaac Sim 数字孪生（+20K 仿真轨迹） | 真机遥操作采集 107K / 310K+ 轨迹（Franka、UR5e、AgileX 双臂、双灵巧手人形等），**是数据采集而非协同闭环** | 2.0 含 3 个 multi-robot collaboration tasks 用于训练/评测 MIND-2；触觉 12K、移动操作 20K | 2.0 报告 offline RL 在协作任务上成功率 0.9/0.8/0.6（L3，待复核）。**属于 VLA 数据/策略工作，不属于 LLM 分布式认知协同** |
| **MINDcraft / MineCollab** `2504.17950` | 多个 LLM agent 在 Minecraft 中协作 | **去中心化**多 LLM，自然语言通信 | Minecraft（虚拟具身/游戏） | **无** | 具身推理协作；**明确把自然语言通信识别为瓶颈** | 要求 agent 通信详细任务完成计划时，性能**最多下降 15%**；结论「现有 LLM agent 对多智能体协作优化不足，需超越 in-context / imitation learning」 |
| **Seeing Together** `2605.18431` | 多机器人**视角融合推理**（QA），不是协同决策/控制闭环 | **集中式单 MLLM**（SG-CoR / SP-CoR）融合同步多机 egocentric 视频 | Habitat + iGibson（114,227 QA） | **真机测试集**：约 **2,326** 条 QA，用 **2 台四足机器人**采集（用于评测泛化，**非协同闭环**） | 空间/时间/可见性/协调类问答；隐式多视角融合，无通信 | 22 个 MLLM 基线中，较最强微调基线 Habitat **+3.87%**、iGibson **+7.12%**；对未见团队规模泛化更好。**注意 v1/v2 方法名不一致**（SG-CoR ↔ SP-CoR），引用需指定版本 |
| **ROSClaw** `2604.04664` | **3 台异构真机协同** + 7 个物理云台 | **集中式统一 VLM 控制器**（认知层 / 协调层 / 物理层三层），e-URDF 物理约束做 sim-to-real 拓扑映射，Isaac Lab 前置校验 | Isaac Lab（执行前前向动力学 + 碰撞校验） | ~60 m² 智能家居：**人形 + 固定机械臂 + 移动操作臂**；演示「移动臂开门→人形进入并携篮→固定臂取指定猕猴桃入篮→人形运至水槽」；另 7 个物理云台 | 长程时序结构化任务；Online Tool Pool 把 LLM/VLM 指令映射为 SDK/MCP/API；Local Resource Pool 记录状态与轨迹供迭代优化 | 明确的量化只有「多云台协同舞蹈生成约 3 分钟、人工仅需初始指令」；**未给标准 benchmark 成功率/消融/与具名基线的数值对照**（属系统演示） |
| **ECI（浙大）** `2606.27929` | 概念层面的多机器人团队 | 提出 Co-Perception / Co-Action / Co-Evolution；核心是**共享世界记忆继承** | 说明性导航 case study | **无** | 长期共同基础（世界上下文、任务进度、技能经验作为团队共享资源） | 作者**自己声明**案例「不是对 ECI 框架的完整评估」，仅显示新加入机器人可从合并团队记忆获益。属愿景/概念框架 |
| **Closed-Loop Multi-Robot Manipulation** `2607.06990` | **真机多机器人协同操作**（单工作空间→跨工作空间） | **分层集中 + 分工 agent**：Planning Agent 分解分配 / 每台机器人一个 Manipulation Agent（自适应工具调用）/ Verification Agent 监控物理结果并触发**分层重规划**；Planning 与 Manipulation 间双向感知查询 | —（以真机为主） | **Extensive real-world experiments**（中山大学 / 帝国理工 / 清华深研院，RSS 2026）；具体台数与型号**待核实** | 长程操作/搬运；语义反馈闭环；显式处理抓取失败、接触变化、外部干扰、工作空间不可达 | 论文称成功率显著更优、可从单机扩展到跨工作空间协作（数值**待核实原文表**）。**这是 2026 年少数把「执行不确定性 + 失败恢复」真正做进真机多机闭环的工作** |
| **Physical Agentic AI** `2608.22657` | 空地异构 2 机 / 人形+四足 2 机 | **集中式非驱动 Mission Planner + 确定性 Robot Orchestrator**；typed skill library + workflow contract；**每个动作逐次派发前校验** | Gazebo + ROS2 + PX4 SITL：Iris 无人机 + TurtleBot3（20 场景，含 8 个故障注入） | **真机**：Unitree G1 人形 + Unitree Go2 四足，**2 次物理试验**（hardware-equivalent skill 接口） | 搜索-调度 / 运输；结构化 skill 与 contract，非自然语言协商 | **最硬的真机闭环数字**：检索把 skill grounding 从 **51%→96%**，但「知情」规划器仍派发 **23–29%** 的故障步骤；逐次派发强制校验把 false dispatch 降 **0%**、无误拦；无 enforcement 时 8 个注入故障全部越界、6 个引发机器人运动，有 enforcement 时 8 个全部在运动前被拒。held-plan 消融确认收益来自安全门而非计划变化 |
| **MARS Challenge** `2601.18733` | 规划赛道：异构 agent 选择 + 符号规划；控制赛道：多 Panda 臂 | 参赛方案多样：冠军用 VLM 多次采样+投票+评判式迭代自修正；亚军用 Activate/Planning/Monitor 三 agent 闭环；控制赛道亚军 CoVLA 是**去中心化 VLA + 隐式环境介导通信**（无显式消息） | ManiSkill3 + RoboCasa + RoboFactory；**全仿真** | **无** | 规划：自然语言指令 + 场景图 → agent 子集 + 并行高层动作序列；控制：共享工作空间、部分可观测、随机化 | 规划总分集中在 **0.4–0.6**，高准确度任务稀疏；「lazy planning」（一律把所有物体都搬一遍）普遍；**双臂场景有进展，但 3 臂及以上任务近乎全失败**，动作空间组合爆炸；统一 RTX 4090 推理约束；每任务 100 trials 平均成功率 |
| **综述 30/31/32** | — | 均把架构分为集中式 / 去中心化 / 分层混合，并把通信、反馈列为独立构件 | — | — | — | `2502.03814` v5（2026-05）明确列举瓶颈：数学推理弱、幻觉、**时延**、缺鲁棒 benchmark；`2505.05108` 指出现有研究多依赖简化模型、未覆盖动态开放环境 |

### A5. 名称存疑 / 待核实条目（专门列出，避免误引）

| 用户所列名称 | 核实结果 |
|---|---|
| `"Reinforced Embodied Coordination"` | **未检索到该精确标题**（已用精确短语与变体检索）。最接近的三个候选：① **ReAd** `2405.14314`（Reinforced Advantage feedback，MARL 信度分配，2024）；② **VIKI-R** `2506.09049`（Coordinating Embodied Multi-Agent Cooperation **via Reinforcement Learning**，2025/26）；③ *Reinforced Reasoning for Embodied Planning* `2505.22050`（仅在相似论文列表中出现，**未逐页核实**）。若报告要引用，建议改用 ReAd / VIKI-R 并写全称。检索线索：`"Reinforced Advantage feedback" RoCoBench Overcooked-AI`。 |
| **EMAC** | 用户语境是「多机器人协同框架」。核实到的 `2505.19905` **EMAC+** 是**单 agent 内部 LLM+VLM 双向训练**（ALFWorld / RT-1），标题里的 Collaborative 指模块协作，**不是多机器人**。另有 2020 年 `2010.02663` 的 EMAC（embedded multi-agent actor-critic）是 MARL 的缩写重名、且非 LLM。**不存在已核实的「EMAC 多机器人 LLM 协同框架」**。 |
| **MIND / RoboMind** | 三件不同的事，须分开：① **MINDcraft / MineCollab** `2504.17950`（Minecraft 多 LLM 协作 benchmark）；② **RoboMIND** `2412.13877`（RSS 2025 多 embodiment 遥操作数据集，**非多智能体协同**）；③ **RoboMIND 2.0 / MIND-2** `2512.24653`（含 3 个多机器人协作任务，但主体是 VLA 数据集 + 分层双系统）。三者都不是「分布式 LLM 认知协同」的代表作。 |
| **LLaMAR** | 已确认是 **NeurIPS 2024 正式论文**：S. Nayak et al., *Long-horizon planning for multi-agent robots in partially observable environments*, NeurIPS 2024, vol.37, pp.67929–67967（检索线索：该卷页码、EMAS 综述与 LaMMA-P 参考文献表均引用；`mlsanity` 相关论文图把 LLaMAR 标为 2024-07-14）。**arXiv ID 待核实**：多轮检索未定位到 abs 页，且 `2407.09551`/`2407.16574` 已排除为不相干论文。报告中若引用，建议只写会议出处，不写 arXiv ID。 |
| **CoTS** | CVPR 2025 正式论文与官方代码均已核实，但**未定位到 arXiv ID**。报告中请以 CVF openaccess / DOI `10.1109/CVPR52734.2025.02748` 引用。 |
| **RoCo 仿真引擎** | 项目主页只写「tabletop manipulation setting + centralized multi-arm motion planner」，**未标注 simulator 名称**；请勿直接写成 PyBullet/CoppeliaSim。 |
| **SMART-LLM 真机台数 / COHERENT 真机规模 / 2607.06990 真机台数** | 均标**待核实**：可核实来源只写「real mobile robots / heterogeneous teams」「一次演示」「extensive real-world experiments」，未给确切台数或受控统计。 |
| **DART-LLM 平台** | 摘要只提「三级任务复杂度」与 videos/code，**仿真/真机属性未核实**。 |
| **2026 条目版本漂移** | `2605.18431` 的 v1 与 v2 摘要中方法名不同（SG-CoR / SP-CoR）；`2502.03814` 已更新到 v5（2026-05）；`2506.09049` 已更新到 v3（2026-01）。引用 2026 工作时**必须带版本号**。 |
| **HumanTHOR** `2406.06498` | ID 与 RSS 2024 出处来自中文科技媒体报道（L3），未逐页打开 arXiv 核验，标**待复核**。它是人机协同仿真平台，不影响主结论。 |

---

## B. 按维度归纳（用户点名的 5 个必答项）

### B1. 是「多个具身 agent 真协同」，还是单机器人 + 人类，还是纯 LLM 高层规划交给传统控制器？

这一问必须**分三类**，否则会把大量工作误算成「具身落地」：

- **A 类｜多个具身 agent 真协同（且各自有认知/LLM）**：CoELA、RoCo（仿真）、CaPo、CoTS、Scalable 的 DMAS/HMAS、MHRC、SayCoNav、Heterogeneous Ad Hoc Teamwork、PARTNR 的「两人/人机」对照臂。这是最贴近报告主题的一类，但**绝大多数只有 2 个 agent、全仿真**。
- **B 类｜单机器人 + 人类 / 人机协作**：PARTNR（主体）、Habitat 3.0（全部）、RoCo 真机部分（1 UR5 + 1 人）、HumanTHOR。**这些常被算作「具身多智能体」，但机器人只有一台**，另一方是人或人控 avatar。
- **C 类｜LLM 只做高层规划，执行交给传统控制器/预编程 API**（本报告称之为「半落地」）：SMART-LLM（Python 代码调 API）、LaMMA-P（LLM→PDDL→启发式搜索）、DART-LLM（DAG→分配→Actuation）、COHERENT（PEFA 循环）、RoboOS / RoboOS-NeXT / ROSClaw / ECI（云脑 + 技能库）、EMOS（Robot Resume + 分层调度）、VIKI-R（单 VLM 出计划）、EMAC+（LLM planner + VLM controller，且只有单 agent）。**这一类是 2024–2026 的主流**，也是「落地」一词最容易被夸大的地方。
- **D 类｜名义协同，实为感知/数据集**：EMAC+（模块协作）、RoboMIND / 2.0（多 embodiment 数据）、Seeing Together（多机视频 QA）、MINDcraft（游戏虚拟具身）、ECI（概念框架）。

**真机侧的真实分布**：真机条目共 10 个左右，其中**真·多台实体机器人闭环协同**的只有 RoboOS（3 台异构）、ROSClaw（3 台异构 + 7 云台）、RoboOS-NeXT（人形 + 多臂演示）、`2607.06990`（多机操作，台数待核实）、`2608.22657`（G1 + Go2 两次物理试验）、Heterogeneous Ad Hoc Teamwork（多台异构物理验证，台数待核实）、COHERENT（单次演示）、SMART-LLM（真机计划生成，台数待核实）。**其余真机要么是人机，要么是数据采集/单次演示。**

### B2. 架构：集中式 vs 去中心化 / 分布式（最关键一问）

**结论先行：真正做「每台机器人一个 LLM + 通信有代价」的分布式认知协同，到 2026 年仍是少数派，且几乎全部停留在仿真。工程上占绝对主流的是集中式。**

**（1）唯一系统性回答架构问题的硬证据**：`2309.15943`（ICRA 2024）把 4 种框架放在同一套任务里对比，结论对报告非常有用：

| 框架 | 定义 | 平均成功率（BoxNet1/2/Warehouse/BoxLift） | 归一化 token（同序） | 结论 |
|---|---|---|---|---|
| **DMAS**（去中心） | 每机一 LLM，轮流对话，前序回复拼进后续 prompt，直到某 agent 输出 `EXECUTE` | 25.0 / 0.0 / 0.0 / 52.5 % | 48.56 / – / – / 50.34 | **最差且最贵**：多轮对话重复、context dilution、易超 token 上限 |
| **CMAS**（集中） | 单 LLM 一次给所有机器人分动作 | 75.0 / 27.5 / 15.0 / 90.0 % | 4.09 / 1.00 / 1.00 / 1.00 | **最省 token/API**，但规模一大、任务一复杂就崩 |
| **HMAS-1** | 中央出初始计划 → 各机 LLM 去中心讨论 | 52.5 / 7.5 / 5.0 / 67.5 % | 13.80 / 9.32 / 14.02 / 24.54 | 改善 DMAS，但会陷入 endless dialogue |
| **HMAS-2** | 中央出动作 → 各机局部 LLM 仅检查自己那份并反馈 → 中央迭代重规划 | **82.5 / 57.5 / 62.5 / 100.0 %** | 9.00 / 5.22 / 9.21 / 21.52 | **全面最优**；优势来自「中央全局 + 局部纠错」 |

> 这张表可直接回答用户最关心的一问：**纯去中心化（每机一个 LLM 自由对话）在规模化上是最差的**，token 消耗可达集中式的 10–50 倍、成功率反而更低；工业界因此普遍选择集中式或「中央 + 局部轻量反馈」的混合式。换言之，**「分布式认知」在当前工程现实里是被规避的目标，而不是已实现的能力**。

**（2）去中心化阵营清单**（每 agent 有自己的 LLM / 显式通信）：
CoELA、RoCo、CaPo、CoTS、DMAS/HMAS-1/HMAS-2、MHRC、SayCoNav、Heterogeneous Ad Hoc Teamwork、MINDcraft、MARS 控制赛道亚军 CoVLA（去中心化 VLA）。共同特征：**2–3 个 agent 为主，全部仿真（Ad Hoc Teamwork 例外有真机验证）**，且几乎都用自然语言对话作为通信。

**（3）集中式阵营清单**（一个 LLM/VLM 统一规划）：
SMART-LLM、LaMMA-P、DART-LLM、COHERENT（PEFA 中央分配器）、EMOS、VIKI-R、RoboOS / RoboOS-NeXT、ROSClaw、Seeing Together、ECI、`2607.06990`（Planning Agent 是单点）、`2608.22657`（Mission Planner 单点）、MARS 规划赛道冠军。共同特征：**更容易上真机**，因为省去了 agent 间协商的时延、一致性和不确定性。

**（4）值得单独点名的「伪分布式」**：RoboOS 的 Real-Time Shared Memory、RoboOS-NeXT 的 STEM、ECI 的共享世界记忆继承，容易被读成「分布式共享认知」。它们确实是**显式共享记忆模块**，但认知决策仍由**单一 Brain/RoboBrain** 完成，机器人端只是技能执行器 + 状态上报。这是**「集中式认知 + 分布式执行 + 共享状态」**，不是「分布式认知」。同理 COHERENT 虽给每个 executor 配了独立 LLM，但它只做动作选择与自反思反馈，不构成平等协商。

**（5）通信代价被显式建模的只有少数**：CoELA（通信占用一个环境步，agent 因而自发学会「该说才说」）、CaPo（显式 communication budget，达成共识或预算耗尽即止）、`2309.15943`（token 与 API calls 作为一等指标）、PARTNR（以步数为代价）、MINDcraft（把通信本身识别为主要瓶颈，性能最多掉 15%）。**其余绝大多数工作假定通信免费、同步、无丢包**——这正是 C 部分要点的核心缺口。

### B3. 实验平台：仿真 vs 真机

**仿真平台分布**（按用户给出的清单核对）：

| 平台 | 使用它的工作 |
|---|---|
| ThreeDWorld **TDW-MAT** | CoELA、CaPo、CoTS |
| VirtualHome **C-WAH** | CoELA、CaPo、CoTS |
| **AI2-THOR** / ProcTHOR | SMART-LLM、LaMMA-P(MAT-THOR)、SayCoNav |
| **Habitat** 3.0 / Habitat-MAS | PARTNR、Habitat 3.0、EMOS、Seeing Together（另有 iGibson） |
| **PyBullet** | `2309.15943` 的 3D 部分、MHRC |
| **ManiSkill3 + RoboCasa + RoboFactory** | MARS Challenge 两赛道 |
| **Isaac Sim / Isaac Lab** | RoboMIND 数字孪生、ROSClaw 执行前校验 |
| **Gazebo + ROS2 + PX4 SITL** | `2608.22657` 空地协同 |
| **RoCoBench** / Overcooked-AI / ALFWorld / RT-1 / Minecraft | RoCo、ReAd、EMAC+、MINDcraft |
| 2D 网格（BoxNet/Warehouse/BoxLift） | `2309.15943` |

> 用户清单里的 **BEHAVIOR、Robosuite** 在本专项核实的具身多智能体 LLM 工作中**未出现为主平台**（不排除个别未覆盖条目），不宜写进结论。**AI2-THOR / Habitat / TDW-MAT / C-WAH / PyBullet / ManiSkill3 / Gazebo / Isaac** 才是实际主力。

**真机清单（尽量精确到型号与台数，未核实处明确标注）**：

| 工作 | 机器人 | 台数 | 性质 |
|---|---|---|---|
| RoCo (ICRA 2024) | UR5 机械臂 | **1 台 + 1 人类** | **人机协同**，非多机器人 |
| SMART-LLM (IROS 2024) | real mobile robots（heterogeneous） | 待核实 | 计划生成 + 预编程 API 执行 |
| Heterogeneous Ad Hoc Teamwork (RSS 2024) | 宇树四足、松灵小机器人、云迹移动机器人等异构 | 待核实（≥2） | **真机物理验证**（随遇协同） |
| COHERENT (2024/25) | 四旋翼 + 机器狗 + 机械臂 | ≥3 类 | **单次六步演示**，非受控比较 |
| RoboOS (2025) | Unitree Humanoid G1 + AgileX 双臂 + RealMan 单臂 | **3 台** | 餐厅/家庭/超市 extensive real-world |
| RoboOS-NeXT (2025) | 人形 + 多臂 | 待核实 | real-world demonstrations |
| Seeing Together (2026) | 2 台四足 | **2 台** | 仅用真机**采集 QA 测试集**（约 2,326 条），非协同闭环 |
| ROSClaw (2026-04) | 人形 + 固定机械臂 + 移动操作臂；另 7 个物理云台 | **3 台（+7 云台）** | 60 m² 智能家居长程演示 |
| Closed-Loop Multi-Robot Manipulation (RSS 2026) | 多机操作（型号待核实） | 待核实（≥2） | **extensive real-world experiments + 失败恢复** |
| Physical Agentic AI (2026-08) | Unitree G1 人形 + Unitree Go2 四足 | **2 台** | **2 次物理试验** + Gazebo 20 场景 |
| VIKI-R / MARS / CoELA / CaPo / CoTS / LaMMA-P / EMOS / MHRC / SayCoNav / PARTNR | — | — | **纯仿真（或无真机）** |

**关键辨析**：PARTNR 的「真人参与」是**真人通过接口操控仿真中的角色**，Meta 在论文与博客中明确说明，因真机 + 真人难以规模化、标准化并有安全风险，故全部评估在仿真；Habitat 3.0 的 human-in-the-loop 同理（键盘/鼠标/VR 接入仿真）。**「有真人」≠「有真机」。**

### B4. 任务类型、通信方式、心智理论与共享记忆

**任务类型**：搬运/运输（CoELA TDW-MAT、CaPo、BoxNet、MHRC、Ad Hoc tidying-up）、桌面重排与装配（RoCo 六任务、CoTS、ReAd）、家务/长程（C-WAH、PARTNR、LaMMA-P、SMART-LLM、EMOS 多层重排）、导航与搜索（SayCoNav MultiON、Habitat 3.0 Social Navigation、MARS 场景、`2608.22657` 搜索-调度）、服务递送（RoboOS 苹果与刀、RoboOS-NeXT 餐厅/超市、ROSClaw 猕猴桃）、协同操作/跨工作空间（`2607.06990`、MARS 控制赛道）。**「紧密耦合的接触式协同操作」（如两台机器人共同抬/递/装配一个物体）仍是最薄弱环节**：MARS 报告 3 臂以上近乎全失败，是这一判断的直接证据。

**通信方式**：
- **自然语言对话**：CoELA、RoCo（dialectic）、CaPo、CoTS（树内对话）、DMAS/HMAS、MHRC、SayCoNav、MINDcraft、PARTNR 人机。
- **结构化消息 / 符号**：SMART-LLM 的 Pythonic prompt 与代码、LaMMA-P 的 PDDL、DART-LLM 的 DAG、COHERENT 的反馈消息、EMOS 的 Robot Resume（URDF 派生能力描述）、`2608.22657` 的 typed skill + workflow contract、MARS 的符号动作序列、VIKI-Bench 的结构化监督信号。
- **隐式 / stigmergy（环境介导，无显式消息）**：Habitat 3.0 的让路行为、MARS 控制赛道亚军 **CoVLA**（每台臂独立跑 π0 VLA，仅通过各自相机观察共享工作空间来自适应）、Seeing Together 的多视角融合、RoboOS 系的共享记忆（状态写入共享黑板，机器人不互相「说话」）。
- **无通信**（单机或纯集中式分配）：EMAC+、SMART-LLM 高层阶段、LaMMA-P 分配阶段等。

**显式心智理论（ToM）**：**几乎没有工作实现符号化/形式化的递归信念模型**。最接近的是：
- CoELA 的 Memory Module 显式维护「对世界**和他人**的理解」，LLM 会推断伙伴是否忙、是否缺工具，从而主动帮忙或改计划——论文与二手解析称其为「涌现的类 ToM」，但**不是显式 ToM 模块**；
- PARTNR 明确要求「tracking partner's progress」，但结果显示 LLM 恰恰在这项上失败；
- Heterogeneous Ad Hoc Teamwork 的 IRoT 需现场推断陌生队友策略，是**对手/队友建模**最接近的一类；
- CaPo 的多轮互评、CoTS 的 Alice 提案 / Bob 打分，构成「共同基础（common ground）」的轻量形式；
- `2606.27929`(ECI) 提出共享世界记忆作为团队级资源，但作者自述只是概念 + 说明性案例。
> 二手资料（emergentmind 的 EMAC+ 主题页）提到 2025 年有 BeliefNest / 层级信念世界等 Dec-POMDP 信念建模工作，但**本次未逐篇核实 arXiv ID**，故不列入正式清单，仅作为「该方向已出现但需另行核实」的线索。

**共享记忆模块（显式）**：RoboOS 的 Real-Time Shared Memory（空间/时间/本体三类）、RoboOS-NeXT 的 **STEM**（空间场景几何 + 时间事件史 + 本体能力档案，可直接支持故障接管与终身复用）、ROSClaw 的 Local Resource Pool、ECI 的共享世界记忆继承、CoELA 的 Semantic/Episodic/Procedural 记忆（**每 agent 私有**）、CoTS 的扩展记忆（存协作方案 + 空间距离）。**注意：CoELA 的记忆是分布式的、私有的；RoboOS 系的记忆是集中式共享的**——这个差别正好是「分布式认知」与「共享状态」的分界线。

### B5. 主要定量结论、规模上限与局限性

**规模上限（最能说明「没做实」的一组数字）**：

| 来源 | 上限 | 备注 |
|---|---|---|
| `2309.15943` | 2D 网格 **32** 机；Warehouse/BoxLift **10** 机；3D PyBullet **6 臂** | 每配置仅 10 trials；32 机只出现在最简 BoxNet1/2 |
| CoELA / CaPo / CoTS | **2 个 agent** | 全部 TDW-MAT + C-WAH 仿真 |
| RoCo / RoCoBench | 仿真示例 2–3 臂；真机 **1 臂 + 人** | — |
| MARS Challenge 控制赛道 | **双臂有进展，3 臂及以上近乎全失败** | 联合动作空间指数爆炸；冠军需用 2^N−1 个 MoE 专家硬扛 |
| RoboOS-NeXT | 同构团队 **1→5 台**步数降 76% | 但是集中式调度 + 共享记忆，分布式认知未扩展 |
| VIKI-Bench / Seeing Together | 3 种团队规模，真机 **2 台**（QA 采集） | 感知推理，不是协同控制 |
| MARS 规划赛道 | 分数集中 **0.4–0.6** | 20 个最难任务上顶尖队伍也挣扎 |

**其他关键定量结论汇总**：CoELA >40% 效率提升 / C-WAH 步数降 45–49% / TR 0.71–0.85；CaPo 较 CoELA +16.7%(GPT-3.5) / +4.7%(GPT-4)；LaMMA-P 较 SMART-LLM 成功率 +105%、效率 +36%；SayCoNav 搜索效率 +44.28%；MINDcraft 通信详细计划时性能最多 −15%；PARTNR LLM+真人 1.5× 步数；`2608.22657` skill grounding 51%→96%、faulted dispatch 23–29%→0%；RoboOS-NeXT 79.2% / AEST −20–70%（L3 待复核）；Seeing Together +3.87% / +7.12%（QA 准确率）。

**反复出现的局限性**（跨论文高度一致，可直接作为报告「还缺什么」的证据）：

1. **依赖完备环境知识与人工定义接口**。`2309.15943` 明写「assume that each LLM agent has full knowledge of the environment and each robot's capabilities」，并由人把观测转成文本 prompt、把 LLM 输出映射到预定义动作；LaMMA-P 需人工 PDDL 域；SMART-LLM 需预编程技能 API；EMOS 需 URDF；EMOS 论文自述**尚无 HMRS 达到自动化 Level 4**。
2. **token / 时延是硬约束**。DMAS token 达集中式 10–50×；GPT-3.5 显著劣于 GPT-4，说明「框架补不了底座能力」；`2502.03814` 综述把 latency 列为瓶颈；RoboOS 系要靠 edge-cloud + 云端分布式推理才能压住高频交互。
3. **执行被视为理想原子动作**。这是 `2607.06990`（RSS 2026）明确批评的现状：「现有多机器人框架只做高层规划，把 manipulation 当作理想原语」，忽略抓取打滑、接触变化、外部干扰、工作空间不可达——**直到 2026 年才出现把 Verification Agent / 分层恢复做进真机闭环的工作**。
4. **真机评估多为演示而非受控统计**。COHERENT 的六步取物被来源明确标注为「一次演示，非受控比较」；ROSClaw 无标准成功率/消融表；RoboOS、RoboOS-NeXT、SMART-LLM 的真机部分缺统一数值对照。
5. **感知是真机瓶颈而非推理**。RoCo 真机把失败主要归因于 OWL-ViT 检测错误；`2608.22657` 指出关键事实（受害者坐标）在规划时根本不存在，只能运行时绑定。
6. **底座模型鲁棒性 / 幻觉**。SayCoNav 承认偶发幻觉；MARS 报告「lazy planning」普遍；PARTNR 指出任务跟踪与错误恢复失败；综述 32 把幻觉、数学推理、缺 benchmark 并列。
7. **评估规模小**：每个配置 10 trials（2309.15943）、100 任务（COHERENT）、36 任务（SMART-LLM）、24 episodes（CoELA TDW-MAT，来自官方 README）。

---

## C. 结论：到 2026 年，LLM 分布式认知协同在具身上的落地处于什么阶段

**一句话判断**：**处于「高层任务规划已在真机上跑通、但『分布式认知』本身基本没落地」的阶段**——更准确地说，是 **「仿真里的对话式协同 + 真机上的集中式调度」这种错配状态**。若把「分布式认知协同」严格定义为「每台机器人拥有自己的 LLM/认知循环、在部分可观测下通过有代价的通信达成共同基础并闭环执行」，那么到 2026 年 11 月，**它在真机上仍没有可复现、可规模化、带受控统计的验证**；所有满足该定义的实证几乎都在 TDW-MAT / C-WAH / AI2-THOR / Habitat / 2D 网格里，且 agent 数多为 2。已经上真机的系统，绝大多数是**一个 LLM/VLM 当中央大脑、把子任务下发给确定性技能库**的集中式架构，机器人端并没有独立的认知与协商。因此报告不宜写「多智能体协同已在机器人上落地」，而应写「**LLM 作为高层规划器已进入真机，多智能体认知协同仍在仿真验证期**」。

**哪些是真做实了**：
（1）**异构真机多机闭环确实存在，且 2025 年后明显加速、中国团队占比高**——RoboOS 的 3 台（Unitree G1 / AgileX 双臂 / RealMan 单臂）、ROSClaw 的 3 台（人形 + 固定臂 + 移动臂，60 m² 智能家居）、RoboOS-NeXT、清华/北邮 RSS 2024 的宇树四足 + 松灵 + 云迹随遇协同、中山大学等 RSS 2026 `2607.06990` 的多机操作闭环、以及 `2608.22657` 在 Unitree G1 + Go2 上的物理试验，都能完成跨机器人分工的长程任务；（2）**执行闭环与失败恢复这块在 2026 年被真正补上**：`2607.06990` 的 Verification Agent + 分层重规划、`2608.22657` 的逐次派发强制校验（faulted dispatch 23–29%→0%，8 个注入故障全部在运动前被拒），说明社区已经从「生成一份计划」转向「计划—执行—验证—纠错」的物理闭环，这是比 2023–2024 年最实质的进步；（3）**共享记忆/长期共同基础从概念变成了可用模块**：RoboOS 的 Real-Time Shared Memory、RoboOS-NeXT 的 STEM（支持故障接管、79.2% 复杂餐厅任务成功率、1→5 台扩展步数降 76%）、ROSClaw 的状态累积池；（4）**benchmark 与社区评测成型**：PARTNR 10 万任务、VIKI-Bench 三层、Habitat-MAS、MAT-THOR、MARS Challenge（NeurIPS 2025）与 2026 年 1 月的技术报告，把「协同」从定性演示拉到了可比较的分数；（5）**架构选择有了实证依据**：`2309.15943` 用四种框架证明纯去中心化对话最贵且最不准、混合式 HMAS-2 最优，为工程上「为什么大家都用集中式」给出了量化解释。

**哪些只是把仿真里的对话规划叫「协同」**：
（1）**RoCo 的真机是 1 台 UR5 + 1 个人**，不是多机器人；其 multi-robot 结论来自仿真桌面任务。（2）**PARTNR 与 Habitat 3.0 的「人」是在仿真里通过键鼠/VR 接入的**，论文与 Meta 博客都明说真机 + 真人不可规模化，全部评估在仿真——它们是 benchmark / 平台，不是 LLM 分布式认知系统，Habitat 3.0 甚至不是 LLM 工作。（3）**SMART-LLM、LaMMA-P、DART-LLM、COHERENT、EMOS、VIKI-R 的「多智能体」主要是任务分配**：一个 LLM 分解指令、生成代码/PDDL/DAG、交给确定性执行器，机器人之间不通信、不协商、不建模彼此；（4）**EMAC+ 名字里的 Collaborative 指单 agent 内 LLM 与 VLM 的模块协作**（ALFWorld / RT-1），RoboMIND / MIND-2 是多 embodiment 数据集与 VLA 策略，Seeing Together 是多机视频 QA（真机 2 台四足只用于采集测试集），MINDcraft 是 Minecraft 虚拟具身——这些都不构成物理多机器人协同；（5）**ECI（`2606.27929`）作者自己声明案例「不是对框架的完整评估」**，属愿景而非验证；（6）大量 2024–2025 工作的「协同」本质是**同步、免费、无丢包的 prompt 往返**，与物理多机器人系统的通信现实相差甚远。

**还缺什么（按重要性排序，均能在上文找到对应证据）**：

1. **真实多机器人异步通信**：几乎全部工作假设同步轮次、消息必达、无时延。`2309.15943` 用 token/API calls 把「通信代价」量化了，但那是 API 成本不是无线链路时延；`2502.03814` 综述把 latency 列为瓶颈。**缺「延迟/丢包/乱序下的协同」实验**。
2. **部分可观测下的联合信念**：CoELA 虽有部分可观测和私有记忆，但只有 2 个 agent；PARTNR 显示 LLM 恰恰在「跟踪伙伴进度」上失败；`2309.15943` 反而假设每个 LLM 有完备环境知识。**缺 Dec-POMDP 意义上的递归信念 / 显式 ToM 的规模化验证**。
3. **通信带宽受限与协议**：除 CoELA（通信占一步）、CaPo（显式通信预算）、MINDcraft（通信是瓶颈，掉 15%）外，几乎无人限制带宽或设计压缩协议；CoVLA 的「完全隐式、零显式消息」是 MARS 里一个有意思的反例，但只在双臂上成立。
4. **长期共同基础 / 跨任务记忆**：RoboOS-NeXT 的 STEM 与 ECI 的共享世界记忆继承是最接近的尝试，但前者是集中式黑板、后者是概念框架。**缺「分布式、各自私有又可扩展的团队级记忆」以及跨天/跨场景的持续协作评测**（现有工作几乎都是 episode 结束即 reset）。
5. **真机闭环与执行不确定性**：`2607.06990` 与 `2608.22657` 在 2026 年才开始正面处理抓取失败、外部干扰、运行时事实绑定；此前主流把操作当理想原子动作。**缺在真机上带受控统计、消融、多 seed、与具名基线对比的多机闭环实验**——目前真机结果多为演示、少有成功率表。
6. **异构机器人的规模化**：MARS Challenge 给出最刺眼的边界——**双臂尚可，3 臂及以上近乎全失败**，联合动作空间指数爆炸；`2309.15943` 的 32 机只出现在最简 2D 网格。RoboOS-NeXT 的 1→5 台扩展依赖集中式调度，**不是分布式认知的扩展**。
7. **去「完备知识 + 人工接口」依赖**：PDDL 域、技能 API、URDF → Robot Resume、vision-to-text prompt 都是人工搭的桥；EMOS 自述无系统达自动化 Level 4。**缺从感知到协商到控制的端到端可迁移性，以及 sim-to-real 的一致性验证**（ROSClaw 的 e-URDF + Isaac Lab 前置校验是少见的正经尝试）。
8. **评测与统计 rigor**：每配置 10 trials、24 episodes、单次演示、二手来源给出的数值（RoboOS-NeXT 79.2% 等）都提示：这个领域目前**证据强度远低于其叙事热度**。综述 32（v5, 2026-05）仍把「缺鲁棒 benchmarking」列为核心挑战。

**给报告的建议落点**：可以写「具身是 LLM 多智能体协同**最活跃但最不成熟**的应用面」——2023–2024 年由 CoELA / RoCo / SMART-LLM 在仿真中定义了「去中心化 + 通信有代价 + 部分可观测」的问题设定；2024–2025 年主流回退到集中式 LLM 规划 + 经典控制器，并靠 ICRA 2024 的架构对照实验给出了「为什么回退」的量化答案；2025–2026 年中国团队（北大/智源 RoboOS 系、上海AI Lab VIKI-R / MARS、中山/清华 `2607.06990`、浙大 ECI 等）把**异构真机、共享记忆、闭环纠错**推到了物理世界，但**「每台机器人一个 LLM、彼此协商、带宽受限、长期共处」这一原始愿景，到 2026 年 11 月仍未在真机上被做实**。真正卡住的不是 LLM 的推理能力，而是通信、部分可观测、执行不确定性与规模化的联合动作空间——MARS 的三臂失效与 `2608.22657` 的「51%→96% 仍派发 23–29% 故障步骤」是这一判断最有力的两个数字。

---

*核实日期：2026-11-08。所有「待核实 / 待复核」条目均已在 A5 汇总并附检索线索，供报告定稿前二次查证；2026 年条目均标注了 arXiv 版本漂移情况。*
