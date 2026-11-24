# 2024 下半年–2026 最新工作｜第一部分：组织结构与认知机制

> 调研报告《大模型的分布式认知智能体协同》分册 02a
> 检索时间：2026-11 ｜ 覆盖 arXiv / OpenReview / ACL Anthology / 项目主页
> 标注约定：**去中心化/分布式**列区分「中心化编排」「去中心化（无中心编排器）」「分布式（跨节点/跨设备/联邦）」；**具身**列区分「真机」「仿真」「无（纯文本/推理基准）」。
> 诚实性声明：所有 arXiv ID 与标题均来自检索结果原文；2026 年条目（arXiv 26xx）多为预印本、部分经二手聚合站转述，已附可访问链接并标注「待核实」。

---

## 1. 协作规模与组织

| # | 标题 | 第一作者/团队 | 年月 | arXiv ID / venue | 一句话贡献 | 去中心化/分布式 | 具身 |
|---|------|--------------|------|------------------|-----------|----------------|------|
| 1 | Scaling Large Language Model-based Multi-Agent Collaboration | Chen Qian（清华 THUNLP / OpenBMB，ChatDev 团队） | 2024-06 | arXiv:2406.07155 ｜ ICLR 2025 | 提出 MacNet，用 DAG 组织上千个智能体的协作网络，实证发现「协作 scaling law」——性能随智能体数量呈 logistic 增长，且协作涌现早于神经涌现；不规则拓扑优于规则拓扑。 | 中心化（拓扑编排） | 无 |
| 2 | More Agents Is All You Need | Junyou Li（腾讯 AI，叶德珩团队） | 2024-02 | arXiv:2402.05120 ｜ TMLR 2024-10 | 用最简单的采样-投票（Agent Forest）证明 LLM 性能随实例化智能体数量单调提升，小模型暴力集成可逼近大模型；增强程度与任务难度正相关。 | 中心化（投票聚合） | 无 |
| 3 | Mixture-of-Agents Enhances Large Language Model Capabilities | Junlin Wang（Together AI / Duke） | 2024-06 | arXiv:2406.04692 ｜ ICLR 2025 Spotlight | 提出分层 MoA 架构（proposer→aggregator），发现 LLM 的「collaborativeness」现象；纯开源模型堆叠在 AlpacaEval 2.0 达 65.1%，超过 GPT-4o 的 57.5%。 | 中心化（分层） | 无 |
| 4 | Agent-as-a-Judge: Evaluate Agents with Agents | Mingchen Zhuge（Meta AI / KAUST） | 2024-10 | arXiv:2410.10934 ｜ ICML 2025 | 用智能体评估智能体，在 LLM-as-a-Judge 基础上引入过程级中间反馈；配套 DevAI 基准（55 任务/365 需求），与人类评估一致率 90.44%。 | 中心化 | 无 |
| 5 | Language Agents as Optimizable Graphs（GPTSwarm） | Mingchen Zhuge（KAUST AI Initiative / IDSIA，Schmidhuber 组） | 2024-02 | arXiv:2402.16823 ｜ ICML 2024 Oral | 首篇把 LLM 智能体统一表示为可优化计算图：节点为操作、边为信息流，图可递归组合成多智能体蜂群；用节点/边优化自动改进提示与编排拓扑。 | 中心化（图优化） | 无 |
| 6 | AFlow: Automating Agentic Workflow Generation | Jiayi Zhang（MetaGPT / 深势，Chenglin Wu 组） | 2024-10 | arXiv:2410.10762 ｜ ICLR 2025 Oral | 把工作流优化形式化为「代码表示工作流」空间上的搜索问题，用 MCTS 自动生成与精炼智能体工作流；小模型在特定任务以 4.55% 成本超过 GPT-4o。 | 中心化（工作流搜索） | 无 |
| 7 | Cut the Crap: An Economical Communication Pipeline for LLM-based Multi-Agent Systems（AgentPrune） | Guibin Zhang（同济 / 港中文，Tianlong Chen 组） | 2024-10 | arXiv:2410.02506 ｜ ICLR 2025 | 首次定义多智能体「通信冗余」问题，在时空消息传递图上做一次性剪枝，token 成本降至 1/8（$5.6 vs $43.7）且抗对抗攻击。 | 中心化（拓扑剪枝） | 无 |
| 8 | Why Do Multi-Agent LLM Systems Fail? | Mert Cemri（UC Berkeley，Ion Stoica / Joseph Gonzalez 组） | 2025-03 | arXiv:2503.13657 ｜ NeurIPS 2025 D&B Spotlight | 首个多智能体失败分类学 MAST：分析 7 个框架 1600+ 轨迹，归纳 14 种失败模式（系统设计/智能体间失配/任务验证三类），实证 41%–86.7% 失败率，回答「为什么多智能体不一定更好」。 | 中心化 | 无 |
| 9 | MorphAgent: Empowering Agents through Self-Evolving Profiles and Decentralized Collaboration | Siyuan Lu（Westlake University，Tao Lin 组） | 2024-10 | arXiv:2410.15048 | 自演化智能体画像 + 去中心化协作，智能体依据三指标动态调整自身角色与能力，摆脱预定义角色与中心编排。 | 去中心化 | 无 |
| 10 | SwarmSys: Decentralized Swarm-Inspired Agents for Scalable and Adaptive Reasoning | Ruohao Li（HKUST(GZ) 等，Mingming Fan / Chen Liang） | 2025-10 | arXiv:2510.10047 | 群体智能启发的闭环分布式推理框架：Explorer/Worker/Validator 三角色 + 信息素强化 + 嵌入匹配，实现无全局监督的自组织任务分配；提出「协调 scaling 可与模型 scaling 相当」。 | 去中心化 | 无 |

---

## 2. 去中心化 / 分布式

| # | 标题 | 第一作者/团队 | 年月 | arXiv ID / venue | 一句话贡献 | 去中心化/分布式 | 具身 |
|---|------|--------------|------|------------------|-----------|----------------|------|
| 11 | Symphony: A Decentralized Multi-Agent Framework for Scalable Collective Intelligence | Ji Wang（独立/工业界团队） | 2025-08 | arXiv:2508.20019 | 去中心化 MAS：去中心化账本记录能力 + Beacon 选择协议动态分配任务 + 基于 CoT 的加权投票，让消费级 GPU 上的轻量 LLM 协同，隐私友好、可容错。 | 去中心化 | 无 |
| 12 | AgentNet: Decentralized Evolutionary Coordination for LLM-based Multi-Agent Systems | Yingxuan Yang（上海交大，Weinan Zhang 组） | 2025-04 | arXiv:2504.00587 | 基于 RAG 的去中心化框架，智能体在动态 DAG 中自主专业化、演化与协作，依据局部专长调整连接与路由任务，消除中心编排器与单点故障。 | 去中心化 | 无 |
| 13 | Consensus Is All You Need: Gossip-Based Reasoning Among Large Language Models | Saksham Arora | 2025-08 | arXiv:2508.18292 | 借鉴分布式系统 gossip 协议：每个 LLM 作为 P2P 网络节点，交换答案与推理链逐步达成共识，实现鲁棒、容错的去中心化多模型推理。 | 去中心化（gossip） | 无 |
| 14 | Distributed Mixture-of-Agents（边缘分布式 MoA，收录于综述） | Mitra et al.（综述：Towards Pervasive Distributed Agentic Generative AI） | 2024–2025 | 见 arXiv:2506.13324 §Edge/Fog | 将 MoA 架构下沉到边缘设备：每个设备本地 LLM 作为 proposer/aggregator，经去中心化 gossip 协议协作，无需中心服务器即可获得高质量响应并保证队列稳定。 | 分布式（边缘 gossip） | 无 |
| 15 | Federated Attention: A Distributed Paradigm for Collaborative LLM Inference over Edge Networks | Xiumei Deng | 2025-11 | arXiv:2511.02647 | 把联邦范式引入自注意力：参与方在本地 token 上做自注意力、周期性交换聚合 KV 矩阵，协作生成响应而不暴露私有 prompt；给出质量-通信/计算权衡的理论刻画。 | 分布式（联邦/边缘） | 无 |
| 16 | UFO3: Weaving the Digital Agent Galaxy | Chaoyun Zhang（微软） | 2025-11 | arXiv:2511.11332 | 跨设备（桌面/服务器/移动/边缘）统一编排的分布式智能体系统：把请求建模为可演化的 TaskConstellation 分布式 DAG，异步执行、自适应恢复；NebulaBench 上 55 跨设备任务。 | 分布式（跨设备编排） | 仿真（GUI/设备） |
| 17 | Towards Pervasive Distributed Agentic Generative AI – A State of The Art | （综述，多机构） | 2025-06 | arXiv:2506.13324 | 系统综述普适分布式智能体生成式 AI：覆盖云-边-端分工、SpeziLLM/AI Flow、EdgeShard 模型分片、分布式 MoA 等，是与「分布式」字面最贴合的路线图。 | 分布式（云边端） | 部分（含边缘部署） |
| 18 | Collaborative Inference and Learning between Edge SLMs and Cloud LLMs: A Survey | （综述，多机构） | 2025-07 | arXiv:2507.16731 | 综述边缘 SLM 与云 LLM 的协作推理与学习：路由/卸载/早退/通信优化四类范式，以及 MoE 与 Agent 架构的模块化协作（AgentVerse、EcoAgent 等）。 | 分布式（边云协同） | 无 |

---

## 3. 认知机制

| # | 标题 | 第一作者/团队 | 年月 | arXiv ID / venue | 一句话贡献 | 去中心化/分布式 | 具身 |
|---|------|--------------|------|------------------|-----------|----------------|------|
| 19 | Adaptive Theory of Mind for LLM-based Multi-Agent Coordination（A-ToM） | （待核实第一作者） | 2026-03 | arXiv:2603.16264（待核实）｜ [链接](https://arxiv.org/html/2603.16264v1) | 指出多智能体协作退化的深层原因是「ToM 阶数错配」；提出首个自适应 ToM 智能体，实时估计伙伴 ToM 阶数并以在线学习（Expert Advice）对齐，在矩阵博弈/网格导航/Overcooked 验证。 | 中心化 | 仿真（网格/Overcooked） |
| 20 | Bi-Directional Mental Model Reconciliation for Human-Robot Interaction with LLMs | Nina Moorman（Georgia Tech，Matthew Gombolay 组） | 2025 | arXiv（OpenReview，ID 待核实）｜ [线索](https://lacuna.tiptreesystems.com/paper/bi-directional-mental-model-reconciliation-for-human-robot-interaction-with) | 提出双向心智模型对齐框架：用 LLM 把自然语言映射为 PDDL 事实，人机双方互为师徒、迭代收敛到共享心智模型，突破传统「单方为专家」假设。 | 中心化 | 真机/仿真（HRI，Dinner Party 域） |
| 21 | Towards Cognitive Synergy in LLM-Based Multi-Agent Systems: Integrating Theory of Mind and Critical Evaluation | Adam Kostka（与 Jarosław A. Chudziak） | 2025-07 | arXiv:2507.21969 | 在 MAS 中同时引入 ToM 提示与专职 Critic 智能体，实证出现「认知协同」：论证质量、批判参与、风险消解（48.75% vs 0%）显著优于任一单独机制。 | 中心化 | 无 |
| 22 | Learning "Partner-Aware" Collaborators in Multi-Party Collaboration | Abhijnan Nath（与 Nikhil Krishnaswamy，Colorado State） | 2025-10 | arXiv:2510.22462 | 从共同基础（common ground）与安全可中断视角建模 LLM 协作：发现 RLHF 训练的智能体天然倾向忽略伙伴干预，提出 ICR 算法训练 CG-最优的「伙伴感知」协作者。 | 中心化 | 无 |
| 23 | TRACE: Real-Time Multimodal Common Ground Tracking in Situated Collaborative Dialogues | （待核实第一作者） | 2025-03 | arXiv:2503.09511 ｜ NAACL 2025 Demos | 实时多模态共同基础追踪系统：融合语音/动作/手势/视觉注意力，动态更新群体对任务相关命题的认知立场，为多方具身协作对话奠定基础。 | 中心化 | 仿真/真机（情境化协作对话） |
| 24 | Multi-Agent Transactive Memory（MATM） | To Eun Kim（CMU，Fernando Diaz 组） | 2026-06 | arXiv:2606.19911（待核实）｜ [链接](https://arxiv.org/pdf/2606.19911) | 把心理学的「交互记忆系统」引入 LLM-MAS：群体级轨迹共享库，生产者贡献轨迹、消费者检索复用程序性知识；ALFWorld/WebArena 上成功率与步数双改善，无需协调或联合训练。 | 去中心化（群体级记忆） | 仿真（ALFWorld/WebArena） |
| 25 | United Minds or Isolated Agents? Exploring Coordination of LLMs under Cognitive Load Theory（CoThinker） | （待核实第一作者） | 2025-06 | arXiv:2506.06843 ｜ [链接](https://arxiv.org/html/2506.06843v1) | 用认知负荷理论设计多智能体 ICL 架构：并行思考 + 交互记忆系统（TMS）+ 通信调节器构成「认知小世界网络」，把分布式认知（Hutchins）操作化以分摊认知负荷。 | 中心化 | 无 |
| 26 | Collaborative Memory: Multi-User Memory Sharing in Multi-User LLM Agents with Dynamic Access Control | （待核实第一作者） | 2025-05 | arXiv:2505.18279 ｜ [链接](https://arxivlens.com/zh/paper/2505.18279-zh) | 面向多用户多智能体的协作记忆框架：用二分图编码非对称、时变的访问控制，维护私有/共享两层记忆并携带不可变出处属性，实现安全可审计的跨用户知识共享。 | 分布式（多用户/多智能体） | 无 |
| 27 | The Collaboration Gap: Exploration and Benchmarking of Open-World Agentic Cooperation | Tim R. Davidson（微软研究院，Eric Horvitz / Ece Kamar 组） | 2025-11 | arXiv:2511.02687 ｜ COLM 2026 | 无固定通信协议的开放世界协作基准：32 个模型在 solo/同质/异质配对下评测，发现「协作鸿沟」——单独强模型协作时显著退化；relay 推理（强带弱）可弥合大部分差距，直指共同基础建立难题。 | 中心化 | 仿真（迷宫求解） |

---

## 4. 理论 / 综述 / 立场

| # | 标题 | 第一作者/团队 | 年月 | arXiv ID / venue | 一句话贡献 | 去中心化/分布式 | 具身 |
|---|------|--------------|------|------------------|-----------|----------------|------|
| 28 | Multi-Agent Collaboration Mechanisms: A Survey of LLMs | Khanh-Tung Tran（University College Cork，Hoang D. Nguyen 组） | 2025-01 | arXiv:2501.06322 | 提出五维协作分类框架（参与者/类型/结构/策略/协调协议），显式纳入 peer-to-peer、中心化、分布式三种结构，并把 Society of Mind、ToM 等人类集体智能理论引入 LLM-MAS 设计。 | 三种结构均覆盖 | 无 |
| 29 | Beyond Individual Intelligence: Surveying Collaboration, Failure Attribution, and Self-Evolution in LLM-based Multi-Agent Systems | Shihao Qi（西安交大 KLINNS Lab） | 2026-05 | arXiv:2605.14892（待核实）｜ [链接](https://arxiv.org/abs/2605.14892) | 用因果链「LIFE 递进」（能力奠基→协作集成→故障归因→自主进化）统一综述 MAS，形式化相邻阶段依赖，指向能持续诊断失败、重组结构的闭环自组织集体智能。 | 覆盖自组织/去中心化趋势 | 无 |
| 30 | MINDGAMES: A Live Arena for Evaluating Social and Strategic Reasoning in Multi-Agent LLMs | （待核实第一作者） | 2026-05 | arXiv:2605.29512（待核实）｜ [链接](https://arxiv.org/abs/2605.29512) | 多博弈竞技场评测 LLM 的社会/策略推理（信念归因、对手建模、知识不对称下的合作推断、社交推理中的欺骗），944 个智能体/76 队；揭示规则遵循脆弱、排行榜效度随环境差异大。 | 中心化（评测平台） | 无 |

---

## 补充：具身多智能体协同（与「分布式认知」最贴近的真机/仿真线索）

| # | 标题 | 第一作者/团队 | 年月 | arXiv ID / venue | 一句话贡献 | 去中心化/分布式 | 具身 |
|---|------|--------------|------|------------------|-----------|----------------|------|
| 31 | REMAC: Self-Reflective and Self-Evolving Multi-Agent Collaboration for Long-Horizon Robot Manipulation | Puzhen Yuan（UC Berkeley / UCLA，Mingyu Ding 组） | 2025-03 | arXiv:2503.22122 | 基于 RoboCasa 的多机器人长程操作：自反思（前/后置条件检查）+ 自演化模块，机器人可互相调用并行协作；成功率较单机 +40%、执行效率 +52.7%。 | 中心化（可并行调度） | 仿真（RoboCasa） |
| 32 | RoboCasa: Large-Scale Simulation of Everyday Tasks for Generalist Robots | Soroush Nasiriany（UT Austin / NVIDIA，Yuke Zhu 组） | 2024-06 | arXiv:2406.02523 ｜ RSS 2024 | 大规模家庭场景仿真框架，用 LLM（GPT-4）引导生成复合任务，为多智能体具身协作提供可扩展的任务与环境基础；支持 sim-to-real 迁移到 Franka/Stretch。 | 中心化 | 仿真（可真机迁移） |

---

### 检索备注与待核实项

1. **MacNet（条目 1）** arXiv ID 2406.07155 已由 Google Scholar 与多来源交叉确认，ICLR 2025 收录。
2. **2026 年条目（19、24、29、30）** 的 arXiv ID（2603.16264 / 2606.19911 / 2605.14892 / 2605.29512）来自 arXiv HTML 页或 SciRate/聚合站检索结果，格式合法但建议在正式引用前访问 arXiv abs 页二次核验作者与版本。
3. **条目 20（Bi-Directional Mental Model Reconciliation）** 与 **条目 23（TRACE）** 的确切 arXiv ID 未在检索结果中直接给出（TRACE 有 2503.09511 线索），标注「待核实」。
4. **条目 14（Distributed MoA）** 为综述 arXiv:2506.13324 中转述的 Mitra et al. 工作，原始独立论文的 arXiv ID 需进一步定位。
5. DyLAN（A Dynamic LLM-Powered Agent Network for Task-Oriented Agent Collaboration, Zijun Liu et al.）为动态智能体网络的重要前驱，但首发于 2023-10，略早于本分册时间窗，故未单列；在 AFlow/AgentPrune 的对比实验中作为基线反复出现，可作为组织结构一节的追溯引用。
