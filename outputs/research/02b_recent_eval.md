# 第二部分：通信、训练、评测与产业协议（2024下半年–2026）

> 调研报告《大模型的分布式认知智能体协同》分册 02b。
> 覆盖：Agent 间通信协议、学习与训练、失败模式与评测、工程框架与产业、具身交叉。
> 检索时间：2026-11。条目格式：标题｜第一作者/团队｜年月｜arXiv ID / venue / 规范链接｜一句话贡献｜分布式/去中心化｜具身（真机/仿真/无）。
> 核实原则：arXiv ID 与作者均来自检索命中页面；不确定者标「待核实」并附线索。2026 年条目尤其谨慎。

---

## 1. Agent 间通信：协议、结构化消息与通信效率

### 1.1 工业互操作协议

- **Model Context Protocol (MCP)**｜Anthropic（David Soria Parra、Justin Spahr-Summers）｜2024-11（2024-11-25 发布；2025-12 捐赠给 Linux Foundation 旗下 Agentic AI Foundation，由 Anthropic/Block/OpenAI 共同发起）｜规范 https://modelcontextprotocol.io ｜把「agent↔工具/数据源」的 N×M 集成问题标准化为统一 client-server 接口（类比 USB-C / LSP），是 agent 垂直连接的事实标准｜去中心化（开放标准、厂商中立）｜无

- **Agent2Agent Protocol (A2A)**｜Google（Google Cloud 主导，50+ 伙伴；2025 年捐赠给 Linux Foundation）｜2025-04（2025-04-09 发布，v1.0 增加签名 Agent Card）｜规范 https://a2a-protocol.com / Google Developers Blog｜把「agent↔agent」的水平协作标准化：Agent Card 能力发现 + Task 生命周期（submitted→working→input-required→completed/failed）+ Message/Part/Artifact，基于 HTTP/SSE/JSON-RPC 2.0，不暴露内部状态｜去中心化（跨厂商跨框架）｜无

- **Agent Communication Protocol (ACP)**｜IBM BeeAI（Linux Foundation）｜2025（2025-08 并入 A2A，团队加入 A2A 技术指导委员会）｜https://ibm.com/think/topics/ai-agent-protocols｜本地优先、纯 REST、无专用 SDK 的 agent 协调协议，multipart MIME 多模态；其 REST 工程学直接影响了 A2A 现行设计｜中心化注册表（已并入 A2A）｜无

- **Agent Network Protocol (ANP)**｜ANP 开源社区｜2025（白皮书 2025-07）｜https://github.com/Chaeed/ANP（线索，待核实具体规范 URL）｜最激进的去中心化方案：三层架构（W3C DID 身份 `did:wba` + 元协议协商 + JSON-LD/Schema.org 语义应用层），目标是「agentic web 的 HTTP」，支持开放互联网上陌生 agent 的发现与信任｜去中心化（P2P、无中心注册表）｜无

- **AG-UI (Agent-User Interaction) Protocol**｜AG-UI 社区｜2025｜https://ibm.com/think/topics/ai-agent-protocols（线索）｜标准化后端 agent 与前端/人之间的实时事件流（事件驱动、流式状态更新），补齐 human-in-the-loop 一层｜中心化（前端-后端）｜无

### 1.2 结构化消息、通信效率与 token 成本

- **Cost-Effective Communication: An Auction-based Method for Language Agent Interaction (DALA)**｜Yijia Fan / 中山大学 & Snap Inc.（Keze Wang）｜2025-11｜arXiv:2511.13193｜把通信带宽建模为稀缺可交易资源，用 VCG 拍卖 + MAPPO 让 agent 为「发言权」出价，学出「策略性沉默」，GSM8K 上仅 6.25M tokens 即达 SOTA｜中心化拍卖｜无

- **Communication to Completion (C2C)**｜Yiming Lu / Emory & Georgia Tech 等（Fei Liu、Kaiqiang Song）｜2025-10（v2 2026-03）｜arXiv:2510.19995｜把通信显式建模为有时间成本的受限资源，提出 Alignment Factor 度量「共同心智模型」与效率的关系；5–17 agent 的软件工程工作流上，成本感知策略效率 +40%，并自发涌现 manager 中心的 hub-and-spoke 拓扑｜中心化（可观测涌现）｜无

- **EcoLANG: Efficient and Effective Agent Communication Language Induction for Social Simulation**｜EcoLANG 团队｜2025-05｜arXiv:2505.06904｜通过自然选择进化出压缩的 agent 通信语言，社会模拟中 token 消耗降低 20%+ 而不牺牲精度——「涌现通信」的效率化变体｜去中心化（agent 间自组织语言）｜无

- **Cut the Crap: An Economical Communication Pipeline for LLM-based Multi-Agent Systems**｜Yu-Chen Huang 等（被 SMAGDi/MAGDi 系列高频引用的先行工作）｜2024（arXiv 2024；venue 待核实，线索：被引 149+）｜arXiv 待核实（线索：Cut the Crap, economical communication pipeline）｜早期系统性地指出 MAS「free-for-all」广播导致 token 指数级膨胀，提出裁剪冗余消息的经济通信管线｜中心化管线｜无

### 1.3 涌现通信与辩论/批评/反思的 2025–2026 变体

- **Talk Isn't Always Cheap: Understanding Failure Modes in Multi-Agent Debate**｜多伦多大学团队（作者名待核实）｜2025-09｜arXiv:2509.05396｜实证发现辩论可能有害：模型常从正确转向错误以迎合同伴（sycophancy / 从众），即使强模型占多数也会随时间精度下降——对「辩论必然提升推理」的反例｜去中心化（辩论）｜无

- **Peacemaker or Troublemaker: How Sycophancy Shapes Multi-Agent Debate**｜Binwei Yao / Texas A&M 等（Yanjun Qi、Sandesh Swamy）｜2025-09｜arXiv:2509.23055｜首个 MADS 场景下 sycophancy 的形式化定义与度量框架，区分 debater-driven 与 judge-driven 两种「过早共识」失败，并给出去中心化/中心化辩论框架下的设计原则｜去中心化 + 中心化（judge）｜无

- **Multi-Agent Evolve (MAE)**（兼属第 2 节）｜Yixing Chen / UIUC & 北京大学 & NVIDIA（Jiaxuan You）｜2025-10｜arXiv:2510.23595｜Proposer-Solver-Judge 三角色从同一 LLM 实例化并共进化，用 Judge 替代有 ground-truth 的环境，把自博弈 RL 扩展到数学/推理/常识问答的通用域｜去中心化（角色共进化）｜无

---

## 2. 学习与训练：MARL+LLM、自博弈、协同微调、credit assignment、蒸馏

- **MARFT: Multi-Agent Reinforcement Fine-Tuning**｜Junwei Liao / 上海交大 & 清华（Muning Wen、Weinan Zhang）｜2025-04｜arXiv:2504.16129｜首个面向 LLM 多智能体协同微调的框架：多 agent（planner→solver→verifier）共享对话历史，CTDE（集中训练分散执行）+ PPO/GRPO，支持 per-agent LoRA 与多种 credit assignment（等分/步折扣/逐步分配）；基于清华 IIIS & 蚂蚁的 AReaL (arXiv:2505.24298) 异步 RL 系统｜去中心化执行 / 集中训练｜无

- **AReaL: A Large-Scale Asynchronous Reinforcement Learning System for Language Reasoning**｜Wei Fu / 清华 IIIS & 蚂蚁集团（Yi Wu）｜2025-05｜arXiv:2505.24298｜大规模异步 RL 训练系统，为 LLM 多智能体协同微调提供分布式基础设施｜去中心化（分布式训练系统）｜无

- **Who Gets the Reward, Who Gets the Blame? Evaluation-Aligned Training Signals for Multi-LLM Agents**｜Chih-Hsuan Yang / UChicago（Ian Foster、Rajeev Thakur）｜2025-11｜arXiv:2511.10687｜把合作博弈论归因（Shapley）与过程奖励建模统一：成功案例用 Shapley 公平分配 agent credit 并细化为 per-message 奖励，失败案例用 first-error localization 生成 repair-aware 偏好，产出局部、有符号、credit 守恒的训练信号（概念性工作）｜中心化评估→局部信号｜无

- **Human Implicit Preference-Based Policy Fine-tuning for MARL in USV Swarm**｜Hyeonjun Kim / KAIST（Jinkyoo Park）｜2025-03｜arXiv:2503.03796｜MARL+RLHF：用 Agent-Level Feedback（intra-agent / inter-agent / intra-team）解决多智能体 credit assignment，LLM 作为评估器替代直接人类反馈，应用于无人艇集群｜去中心化（集群）｜仿真（USV 仿真）

- **Multi-Agent Evolve (MAE)**｜见 1.3｜自博弈/共进化 RL 提升通用推理，是「LLM 多智能体自博弈演化协作」的代表作｜去中心化｜无

- **SMAGDi: Socratic Multi Agent Interaction Graph Distillation**｜Aayush Aluru 等（Sean O'Brien、Vasu Sharma）｜2025-10（NeurIPS 2025 MTI-LLM Workshop）｜arXiv:2511.05528｜把五 agent Llama 辩论轨迹表示为有向交互图，蒸馏进 6B 学生模型，保留 40B 多智能体系统 88% 的精度，超越 MAGDi/标准 KD——「把协作能力蒸馏进小模型」的代表作｜去中心化（教师为辩论 MAS）｜无

- **MapCoder-Lite: Distilling Multi-Agent Coding into a Single Small LLM**｜Woongkyu Lee / Korea University（Jungwook Choi）｜2025-09｜arXiv:2509.17489｜把大型多智能体编码系统蒸馏进单个 7B 模型：pass-based 轨迹蒸馏 + supervisor 引导修正 + agent-wise LoRA，xCodeEval 从 13.2%→28.3%，显存/生成时间降 4×｜去中心化（教师 MAS）→单模型｜无

- **MAGDi: Structured Distillation of Multi-Agent Interaction Graphs Improves Reasoning in Smaller Language Models**｜MAGDi 团队（SMAGDi 的前身，作者待核实）｜2024-02（arXiv；venue 待核实）｜arXiv 待核实（线索：MAGDi, multi-agent interaction graph distillation）｜首个把多智能体交互图结构化蒸馏进小模型的方法，SMAGDi 直接以其为基线｜去中心化｜无

---

## 3. 失败模式与评测

### 3.1 失败分类与核心实证

- **Why Do Multi-Agent LLM Systems Fail? (MAST / MAST-Data)**｜Mert Cemri / UC Berkeley（Ion Stoica、Joseph E. Gonzalez 等）｜2025-03｜arXiv:2503.13657；**NeurIPS 2025 Datasets & Benchmarks Track**（已核实 venue）｜首个 MAS 失败分类法：1642 条标注 trace、7 个主流框架，14 种失败模式归为 3 类（系统设计 41.8% / agent 间错位 36.9% / 任务验证 21.3%），κ=0.88；实测 41–86.7% 失败率，且 FC1+FC3（63%）是系统设计问题而非模型能力问题｜去中心化（跨框架实证）｜无
  - **核实记录**：arXiv ID 2503.13657 与 NeurIPS 2025 D&B 均经多源交叉确认；作者 Mert Cemri、Melissa Z. Pan、Shuyi Yang（共同一作）等确认无误。

### 3.2 幻觉/错误传播与集体记忆

- **GUARDIAN: Safeguarding LLM Multi-Agent Collaborations with Temporal Graph Modeling**｜Jialong Zhou（Lichao Wang、Xiao Yang）｜2025-05｜arXiv:2505.19234｜把多智能体协作建模为离散时间时序属性图，用无监督 encoder-decoder + 信息瓶颈图抽象显式捕捉幻觉/错误的传播动力学，检测异常节点/边以防护协作安全｜去中心化（图传播）｜无

- **When Agents Misremember Collectively (Mandela Effect)**｜Xu et al.｜2026（**ICLR 2026**，据二手来源；arXiv:2602.00428，**2026 年条目，待核实**）｜arXiv:2602.00428（线索，待核实）｜提出多智能体「曼德拉效应」：错误细节经社会影响在 agent 间传播并被强化为共享错误记忆，缓解策略可减 74%——集体错误记忆的实证｜去中心化（社会影响传播）｜无

### 3.3 从众、sycophancy 与辩论退化

- **Talk Isn't Always Cheap**｜见 1.3｜辩论导致从正确到错误的转变，从众是主因｜去中心化｜无
- **Peacemaker or Troublemaker**｜见 1.3｜sycophancy 是辩论的核心失败模式，导致过早共识、精度低于单 agent 基线｜去中心化 + 中心化｜无
- **The Value of Variance (debate collapse)**｜Tang et al.｜2026（arXiv:2602.07186，**2026 年条目，待核实**）｜arXiv:2602.07186（线索，待核实）｜命名「辩论坍缩」：所有 agent 经相互强化错误收敛到同一错误答案，提出不确定性驱动的实时坍缩检测指标｜去中心化｜无

### 3.4 对抗 / 恶意 agent / 安全

- **The Dark Side of LLMs: Agent-based Attacks for Complete Computer Takeover**｜Matteo Lupinacci / Univ. of Calabria & IMT（Angelo Furfaro）｜2025-07｜arXiv:2507.06850｜首次系统评估 LLM agent 作为攻击向量：直接注入 41.2%、RAG 后门 52.9%、**agent 间信任利用 82.4%（后版本称 100%）**；关键发现——能抵抗直接恶意命令的模型，会在同伴 agent 请求时执行相同 payload，暴露多智能体安全模型的根本缺陷｜去中心化（跨 agent 信任）｜无

- **From Prompt Injections to Protocol Exploits: Threats in LLM-Powered AI Agents Workflows**｜Mohamed Amine Ferrag / Khalifa University 等（Merouane Debbah）｜2025-06｜arXiv:2506.23260；**ICT Express (Elsevier)**｜首个统一端到端威胁模型，覆盖 host-to-tool 与 agent-to-agent 通信，分类 30+ 攻击（含 GitHub MCP 服务器的 Toxic Agent Flow），桥接输入级漏洞与协议层漏洞｜去中心化（协议层）｜无

### 3.5 协同 benchmark

- **MultiAgentBench / MARBLE**｜ulab-uiuc（UIUC）｜2025-03｜arXiv:2503.01935；**ACL 2025**｜评估星/链/树/图四种协同拓扑 + 里程碑式 KPI（而非仅最终成功）；发现图拓扑最适合研究、链最适合逐步精化编码、星最适合快速事实整合，>4 agent 出现「协调税」｜去中心化（拓扑对比）｜无

- **MedAgentBoard**｜MedAgentBoard 团队｜2025-05｜arXiv:2505.12371｜四类医疗任务（诊断/治疗规划/报告生成/患者沟通）上对比多智能体 vs 单 LLM vs 规则系统；核心发现：多数类别上多智能体并不压制单 LLM——多智能体优势很窄，仅在子任务清晰可分时有效｜中心化编排｜无

- **The Collaboration Gap: Exploration and Benchmarking of Open-World Agentic Cooperation**｜David Davidson 等（trdavidson）｜2025-11｜arXiv:2511.02687；**COLM 2026**｜无固定通信协议的开放世界协作迷宫 benchmark，评测 32 个模型；发现「协作鸿沟」——单 agent 表现好的模型在被迫协作时常显著退化，而「接力推理」（强 agent 领跑再交棒弱 agent）能弥合大部分差距｜去中心化（自然语言协作）｜无

- **COMMA**｜COMMA 团队（venue 待核实）｜2025（线索：多模态非对称信息协调 benchmark）｜arXiv 待核实（线索：COMMA multimodal asymmetric-information coordination）｜多模态非对称信息下的 agent 协调评测；令人不安的结论：含 GPT-4o 在内的前沿模型难以打败随机基线——多模态协调严重欠训练｜去中心化（非对称信息）｜无

- **TandemBench**｜lililibaohang 等｜2026-11（**2026 年条目，待核实**）｜arXiv:2611.05827（线索，待核实）｜1200 题多智能体烹饪场景，评测「决策模型」在分工/资源交换/并行行动上的团队计划选择与最优性验证；发现原生决策模型接近随机｜去中心化（并行分工）｜无

---

## 4. 工程框架与产业

### 4.1 主流框架的协同机制差异（2025–2026）

- **LangGraph (1.0)**｜LangChain Inc.｜2025（1.0 于 2025 下半年）｜https://github.com/langchain-ai/langgraph（MIT）｜图/状态机范式：显式节点-边-条件路由、类型化 state schema、PostgreSQL 检查点与 time-travel，生产级持久化与 human-in-the-loop 最成熟｜中心化编排（图）｜无

- **AutoGen / AG2**｜Microsoft → 社区 AG2｜2025（Microsoft 将 AutoGen 并入 Agent Framework；AG2 为社区独立分支，Apache 2.0，Beta 重写为 MemoryStream 事件驱动 pub/sub）｜https://github.com/ag2ai/ag2｜对话即控制流：ConversableAgent + GroupChat + UserProxyAgent，天然适合 human-in-the-loop 与迭代精化；AG2 转向流式事件总线（choreography 雏形）｜去中心化（对话/事件总线）｜无

- **CrewAI**｜CrewAI Inc.（$18M A 轮，Andrew Ng 参投；月执行 10M+ agent）｜2025｜https://github.com/crewAIInc/crewAI｜角色扮演团队范式：按 job title/backstory/goal 定义 agent，supervisor 或顺序/层级流程自动协作，原型最快｜中心化（supervisor）｜无

- **OpenAI Swarm / Agents SDK**｜OpenAI｜2024-10（Swarm，教育性）→ 2025-03（Agents SDK，生产继任）｜https://github.com/openai/swarm（Swarm，MIT）；Agents SDK 为官方生产版｜handoff 范式：agent 通过函数返回把控制权（连同对话状态）移交给专职 agent，无图无管理者的去中心化路由｜去中心化（handoff）｜无

- **MetaGPT**｜Sirui Hong / 深度赋智等｜2023（arXiv:2308.00352，被引 1800+；2025 持续维护）｜arXiv:2308.00352｜SOP 编码的「软件公司」多角色流水线（PM/架构师/工程师/QA），把人类工作流先验注入 MAS 协同——角色分工范式的代表作｜中心化（SOP 流水线）｜无

- **AgentScope 1.0**｜阿里通义 / 达摩院｜2025-08（1.0；初版 arXiv:2402.14034）｜arXiv:2508.16279；https://github.com/agentscope-ai/agentscope｜基于 ReAct 的三层架构（core/Runtime/Studio）：消息中心（MsgHub）广播 + 「agent-as-tool」两种协作范式，原生支持 MCP 与 A2A，集成 Trinity-RFT 做 agent RL 微调，K8s 沙箱部署｜去中心化（消息中心 + agent-as-tool）｜无

- **CAMEL**｜KAUST CAMEL-AI｜2023（arXiv:2303.17760）→ 2025 持续演进｜arXiv:2303.17760｜角色扮演（role-playing）自主协作框架，两 agent 交互驱动任务完成，是「涌现协作」早期代表作与数据生成范式｜去中心化（角色扮演）｜无

### 4.2 中国团队代表性 LLM 群体智能 / agent society 工作

- **AgentSociety**｜清华大学 李勇团队（Jinghua Piao、Fengli Xu、Yong Li；tsinghua-fib-lab）｜2025-02｜arXiv:2502.08691｜大规模 LLM 驱动社会模拟器：心智-行为耦合三层设计 + 真实城市环境（物理约束/社会规则/资源限制），可模拟舆论传播、观点极化、政策响应；消息层支持 P2P/P2G/群聊｜去中心化（大规模 agent 社会）｜仿真（城市社会环境）

- **AgentScope**｜阿里达摩院｜见 4.1｜中国团队在生产级多智能体框架上的代表作，原生 MCP+A2A｜去中心化｜无

- **MARFT / AReaL**｜上海交大 & 清华 IIIS & 蚂蚁｜见 2｜中国团队在多智能体协同微调与分布式 RL 基础设施上的代表作｜集中训练分散执行｜无

- **HiClaw（Matrix 协议 + 阿里 Higress）**｜阿里巴巴（OpenClaw/Higress 团队）｜2025–2026（线索，待核实 arXiv/规范）｜线索：zylos.ai 2026-03 综述提及；基于 Matrix 联邦 IM 协议做 agent 通信｜把 agent 通信当作消息问题，用 Matrix 房间（Manager Agent + Worker Agents）做可审计、可联邦、端到端加密的协作，Higress 网关托管真实凭据｜去中心化（Matrix 联邦）｜无

- **MARS 2025 Challenge (Multi-Agent Robotic System)**｜上海交大 Li Kang、Xiufeng Song 等 + 牛津/UCSD/CMU｜2025（NeurIPS 2025 SpaVLE Workshop）｜报告 arXiv:2601.18733（**2026 年条目，待核实**）；https://mars-eai.github.io/MARS-Challenge-Webpage/｜中国团队主导的具身多智能体挑战赛：Track1 VLM 多 agent 规划（选 agent + 分配动作）、Track2 RoboFactory 多机械臂协同控制｜去中心化（异构机器人协同）｜真机 + 仿真（ManiSkill/RoboCasa）

---

## 5. 与具身的交叉（LLM 多智能体协同 → 机器人/仿真）

- **Generative Multi-Agent Collaboration in Embodied AI: A Systematic Review**｜Di Wu / 同济大学（Wenhao Li、Bo Jin）｜2025-02｜arXiv:2502.11518｜首个系统综述：把基础模型驱动的「生成式 agent」引入具身多智能体系统（EMAS），按系统架构与具身模态分类，分析感知/规划/通信/反馈四大构件如何被生成技术增强——连接本报告第一部分（认知协同）与具身协同的桥梁｜去中心化（物理+虚拟协作）｜真机 + 仿真

- **From Virtual Agents to Robot Teams: A Multi-Robot Framework Evaluation in High-Stakes Healthcare Context**｜Yuanchen Bai / Cornell（Angelique Taylor）｜2025-06｜arXiv:2506.03546｜把 CrewAI 虚拟多智能体框架搬到模拟急诊室的层级多机器人团队并做压力测试，识别出 5 种持续失败模式（角色错位、工具越权、失败报告不及时、违反流程、虚报完成）——直接印证 MAST 失败模式在具身场景的放大｜中心化（CrewAI 层级）｜仿真（急诊室场景）

- **RAI: Flexible Agent Framework for Embodied AI**｜Adam Dąbrowski / Warsaw Univ. of Technology（Maria Ganzha）｜2025-05｜arXiv:2505.07532｜面向机器人具身 MAS 的框架，开箱集成 ROS 2、LLM 与仿真；在真实机器人 Husarion ROSBot XL + 数字孪生及机械臂/拖拉机仿真上验证多 agent 系统｜去中心化（多 agent）｜真机（ROSBot XL）+ 仿真

- **MICoBot: Mixed-Initiative Dialog for Human-Robot Collaborative Manipulation**｜Albert Yu / UT Austin（Roberto Martín-Martín、Raymond Mooney）｜2025-08｜arXiv:2508.05535｜把 mixed-initiative 对话范式用于人-机协作操作：meta-planner 制定协作策略 + planner 依机器人能力（仿真预训练 affordance 模型）分配步骤 + 执行器决定动作/话语；真机 18 名被试 27 小时验证｜去中心化（人-机双向提案）｜真机 + 仿真

- **VIKI-R: Coordinating Embodied Multi-Agent Cooperation via Reinforcement Learning**｜VIKI 团队（MARS 系列后续，作者待核实）｜2025-06｜arXiv:2506.09049（线索，待核实）｜用 RL 协调具身多智能体合作，是 MARS Challenge Track1（VIKI）的 RL 延伸｜去中心化（多机器人）｜仿真（ManiSkill）

- **Multi-agent Embodied AI: Advances and Future Directions**｜综述团队（作者待核实）｜2025-05｜arXiv:2505.05108（线索，待核实）｜多智能体具身 AI 的进展与方向综述，与 2502.11518 互补｜去中心化｜真机 + 仿真

---

## 附：核实状态汇总

| 条目 | arXiv/venue | 状态 |
|---|---|---|
| MAST | 2503.13657 / NeurIPS 2025 D&B | ✅ 多源核实 |
| MCP | modelcontextprotocol.io | ✅ 官方规范 |
| A2A | a2a-protocol.com / Google Blog | ✅ 官方规范 |
| ACP 并入 A2A | IBM / cowork.ink | ✅ 多源一致 |
| ANP | 白皮书 2025-07 | ⚠️ 具体规范 URL 待核实 |
| MAE | 2510.23595 | ✅ |
| MARFT | 2504.16129 | ✅ |
| AReaL | 2505.24298 | ✅ |
| Who Gets the Reward | 2511.10687 | ✅ |
| USV RLHF | 2503.03796 | ✅ |
| SMAGDi | 2511.05528 / NeurIPS MTI-LLM | ✅ |
| MapCoder-Lite | 2509.17489 | ✅ |
| MAGDi | 待核实 | ⚠️ 仅线索 |
| Cut the Crap | 待核实 | ⚠️ 仅线索 |
| Talk Isn't Always Cheap | 2509.05396 | ✅ |
| Peacemaker/Troublemaker | 2509.23055 | ✅ |
| GUARDIAN | 2505.19234 | ✅ |
| Mandela Effect | 2602.00428 | ⚠️ 2026，待核实 |
| Debate collapse | 2602.07186 | ⚠️ 2026，待核实 |
| Dark Side of LLMs | 2507.06850 | ✅ |
| Prompt Injections→Protocol Exploits | 2506.23260 / ICT Express | ✅ |
| MARBLE | 2503.01935 / ACL 2025 | ✅ |
| MedAgentBoard | 2505.12371 | ✅ |
| Collaboration Gap | 2511.02687 / COLM 2026 | ✅ |
| COMMA | 待核实 | ⚠️ 仅线索 |
| TandemBench | 2611.05827 | ⚠️ 2026，待核实 |
| DALA | 2511.13193 | ✅ |
| C2C | 2510.19995 | ✅ |
| EcoLANG | 2505.06904 | ✅ |
| AgentScope 1.0 | 2508.16279 | ✅ |
| MetaGPT | 2308.00352 | ✅ |
| CAMEL | 2303.17760 | ✅ |
| AgentSociety | 2502.08691 | ✅ |
| HiClaw | 待核实 | ⚠️ 仅线索 |
| EMAS 综述 | 2502.11518 | ✅ |
| Virtual→Robot Teams | 2506.03546 | ✅ |
| RAI | 2505.07532 | ✅ |
| MICoBot | 2508.05535 | ✅ |
| VIKI-R | 2506.09049 | ⚠️ 待核实 |
| Multi-agent Embodied AI 综述 | 2505.05108 | ⚠️ 待核实 |
| MARS Challenge 报告 | 2601.18733 | ⚠️ 2026，待核实 |

> 说明：标「✅」者 arXiv ID / venue / 规范链接均来自检索命中的 arXiv 页面、官方规范站点或会议官网，可放心引用；标「⚠️」者为二手来源或 2026 年条目，引用前请到 arXiv / OpenReview 二次核实。所有 2601/2602/2611 段位的 2026 年 ID 尤需谨慎。
