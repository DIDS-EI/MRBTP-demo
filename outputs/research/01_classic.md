# 经典根基 + 2022–2023 早期里程碑（核验版）

**字段格式**：条目｜作者·年月｜出处｜核心贡献｜与分布式认知/MAS 的关系｜实验形态
**形态标记**：【真机】【仿真】【沙盒】【纯文本/软工】。arXiv ID 均经 arxiv.org/abs 逐条核对。

## ⚠️ 五处必须修正的常见错标

| 你给的线索 | 核验结果 |
|---|---|
| CoELA = arXiv 2307.02485, ICLR 2024 | ✅ 正确（v1 2023-07-05，comments 明写 ICLR24） |
| RoCo arXiv 号常被写成 2307.14435 | ❌ 实为 **2307.04738**（2023-07-10）；正式 **ICRA 2024**, pp.286–299 |
| Divergent Thinking = 2305.19187 | ❌ 实为 **2305.19118**（2023-05-30）；2305.19187 是《Generating with Confidence》UQ 论文 |
| Habitat 3: *A Platform for Human-Robot Collaboration* | ❌ 实为 **arXiv 2310.13724, "Habitat 3.0: A Co-Habitat for Humans, Avatars and Robots"**（2023-10-19） |
| *Multi-Agent Collaboration Mechanisms: A Survey of LLMs* 属 2023–24 | ❌ 实为 **arXiv 2501.06322, 2025-01**，作者 Tran/Dao/Nguyen/Pham/O'Sullivan/H.D.Nguyen |

另：**「Society of Minds」不是独立论文**，是 Du et al.(2305.14325) 摘要中对多智能体辩论的提法；独立成篇的是 NLSOM（2305.17066）。

---

## A. 理论与经典根基（非 LLM 时代）

### A1 分布式认知 / 情境认知
- **Cognition in the Wild**｜E. Hutchins, 1995（+1990 "The technology of team navigation", Galegher et al.编）｜MIT Press, DOI 10.7551/mitpress/1881.001.0001｜以美军两栖舰（USS Okinawa）导航队为认知民族志对象，论证认知系统由多人+工具+环境构成｜全报告的总理论起点：认知单元边界大于个体，是"分布式"一词的正源｜【真实舰桥田野】
- **Transactive memory**｜D. Wegner, 1985（Wegner/Giuliano/Hertel）/1987｜群组"谁知道什么"的元记忆 + 编码/存储/检索三过程｜直接对应 LLM-MAS 中的角色分工、专家路由、共享记忆库｜【人类群组实验】
- **Grounding / common ground**｜H. Clark & S. Brennan, 1991（+Clark & Wilkes-Gibbs 1986）｜*Perspectives on Socially Shared Cognition*, APA, pp.127–149｜提出 grounding criterion 与最小协作努力，沟通是需双方协调的联合行动｜LLM 多智能体"对话即协调"、确认/澄清消息的理论依据｜【人际对话】
- **Situated cognition**｜Suchman 1987《Plans and Situated Actions》；Lave & Wenger 1991｜专著｜计划是行动的即时资源而非预先脚本｜支撑具身 agent 的闭环重规划（Inner Monologue/ReAct）｜【理论】〔待核实〕
- **Distributed situation awareness**｜Stanton/Salmon/Walker et al., 2006｜Ashgate 编著｜情境意识分布于人-人、人- artefact 系统而非个体头脑｜Habitat 3.0 / 人机协同 SA 评测的概念来源｜【理论】〔待核实〕
- **Stigmergy**｜P.-P. Grassé, 1959（Theraulaz & Bonabeau 1999 推广）｜白蚁巢研究｜个体在环境留痕，他者由痕触发下一动作，无需直接通信或共同知识｜共享黑板/共享工作区、共享环境态即"外部记忆"的原型｜【生物观察】
- **Society of Mind**｜M. Minsky, 1986｜MIT Press 专著｜智能由大量无智能的简单 agent 组织涌现｜LLM "society of minds"、NLSOM、多角色框架的直接思想祖先｜【理论】

### A2 DAI / MAS 经典
- **Contract Net Protocol**｜R. G. Smith, 1980-12｜IEEE Trans. Computers C-29(12):1104–1113（作者主页 reidgsmith.com 确认；dblp 页码 1095–1103 与之冲突，宜以作者主页为准）｜任务公告—投标—授予的分布式协商式任务分配｜MetaGPT/ChatDev 角色分派、SMART-LLM coalition formation 的原型｜【分布式传感仿真】
- **Partial Global Planning / 黑板 / DVMT**｜Durfee & Lesser（IJCAI 1987 "Using partial global plans…"）；Lesser & Erman 1980 "Distributed Interpretation"；Corkill 等 DVMT｜无 arXiv｜局部视图通过 PGP 与黑板共享达成全局一致｜去中心化、通信代价、共享记忆的早期形式化｜【仿真】〔Durfee 具体页码、Corkill 原始文献待核实〕
- **Joint responsibility**｜N. Jennings, 1995｜*Artificial Intelligence* 75(2), "Controlling cooperative problem solving… using joint intentions"｜用 joint intentions + conventions 规定何时可放弃承诺、必须通知谁｜LLM 团队"失败上报/不擅自退出"机制的理论源｜【工业 MAS】
- **Joint Intention / Teamwork**｜Cohen & Levesque, 1990 "Intention is choice with commitment"；1991 "Teamwork", *Noûs* 25(4)｜联合持久目标(JPG)+互信念；成员发现目标不可能时须先使团队互信才得放弃｜共享意图的形式化基石，直接影响 STEAM、人机团队｜【逻辑理论】
- **SharedPlans**｜Grosz & Kraus, 1996（+Grosz & Sidner 1990）｜*Artificial Intelligence* 86(2):269–357｜允许"部分计划"、异质成员、承诺补位与主动请求他人行动｜首个明确面向人机异质团队、容忍不完整规约的协作规划理论｜【理论】
- **BDI / STEAM**｜Bratman 1987；Rao & Georgeff 1995 BDI；M. Tambe, 1997 "Towards flexible teamwork", *JAIR* 7:83–124｜把 joint intention 编译为可执行团队算子，在模拟空战团队验证｜LLM agent 的 belief/desire/intention 记忆模块与角色层级直接承袭｜【仿真】
- **Ad hoc teamwork → zero-shot coordination**｜Stone, Kaminka, Kraus, Rosenschein, 2010, AAAI-10 24:1504–1509；Hu, Lerer, Peysakhovich, Foerster, 2020 "Other-Play", ICML 2020, PMLR 119:4399–4410（在 Hanabi 验证）｜与未见过的队友零预协调协作；OP 用对称性破 self-play 私有约定｜LLM 多智能体"即插即用新成员"、跨平台协同的问题定义来源｜【博弈/仿真】

### A3 经典认知架构 → LLM agent 借鉴
- **SOAR**(Laird/Newell/Rosenbloom 1987, chunking)、**ACT-R**(Anderson, 激活式声明性记忆+产生式)、**CLARION**(Sun 2002, 显式/隐式双层)、**LIDA**(Franklin et al. 2007, 实现 Baars 1988 **Global Workspace Theory** 的全局广播)、**Sigma**(Rosenbloom/Demski/Ustun 2016, 因子图统一基底)｜无 arXiv，均为专著/期刊｜共同结构：工作记忆 + 多长时记忆 + 序列决策循环｜Generative Agents 的 memory stream/reflection/retrieval、Reflexion 的情节记忆缓冲、Voyager 的技能库、工具库=RAG/程序性记忆，皆可回溯至此｜【认知建模】
- **CoALA**｜Sumers, Yao, Narasimhan, Griffiths, 2023-09｜arXiv:2309.02427（TMLR camera-ready）｜显式借认知科学/符号 AI 提出语言 agent 的模块化记忆+动作空间+决策循环框架｜A3 与 B 组之间最明确的"桥梁文献"｜【框架/综述】

### A4 机器心智理论与涌现通信
- **Machine Theory of Mind**｜N. Rabinowitz et al.(DeepMind), 2018-02｜arXiv:1802.07740, ICML 2018 (PMLR v80)｜ToMnet 用元学习从少量行为观测推断他者信念/意图，通过 Sally-Anne 错误信念测试｜LLM 时代"对手建模/伙伴建模"的前 LLM 基线｜【gridworld 仿真】
- **Learning to Communicate (RIAL/DIAL)**｜Foerster, Assael, de Freitas, Whiteson, 2016-05｜arXiv:1605.06676, NeurIPS 2016｜端到端学出通信协议，集中训练/分散执行｜涌现通信脉络起点；Sukhbaatar et al. 2016 *Learning Multiagent Communication with Backpropagation*（NeurIPS 2016，arXiv ID 待核实）｜【仿真】
- **Emergence of Grounded Compositional Language**｜Mordatch & Abbeel, 2017-03｜arXiv:1703.04908, AAAI 2018｜多智能体群体中涌现带词汇/句法的接地离散语言，禁用语言时出现指指点点等非言语通信｜自然语言作为协调介质、stigmergy 式间接通信的实证｜【仿真】

---

## B. 2022–2023 LLM 智能体 / 多智能体奠基（29 条）

### B1 具身 LLM 规划线
- **Language Models as Zero-Shot Planners**｜Huang, Abbeel, Pathak, Mordatch, 2022-01｜arXiv:2201.07207｜LLM 零样本把"做早餐"分解为可执行动作并语义翻译成 admissible actions｜最早把 LLM 世界知识用于具身规划的实证｜【VirtualHome 仿真】
- **SayCan**｜Ahn et al.(Google Robotics), 2022-04｜arXiv:2204.01691｜LLM 语义打分 × 技能价值函数可供性打分，长程指令接地｜"LLM 出语义、机器人做手眼"＝Hutchins 式人-工具认知分工｜【真机】移动操作臂
- **Inner Monologue**｜Huang et al.(Google), 2022-07｜arXiv:2207.05608｜把成功检测/场景描述/人类反馈以自然语言闭环注入 LLM 规划｜环境反馈作为分布式认知中的"外部表征"，闭环重规划｜【仿真+真机】桌面重排、厨房长程操作
- **RT-1**｜Brohan et al.(Google), 2022-12｜arXiv:2212.06817｜大规模真机数据 + 高容量 transformer 的 scalable 机器人策略｜非 LLM 规划，但为 VLA 路线提供执行底座｜【真机】13 台机器人 130k+ 轨迹
- **PaLM-E**｜Driess et al.(Google), 2023-03｜arXiv:2303.03378｜把视觉/连续状态编码交织进多模态句子，562B 单一模型多任务正迁移｜多模态"共同表征"可视为分布式认知的共享外部符号｜【真机】机器人操作规划
- **RT-2**｜Brohan et al.(Google), 2023-07｜arXiv:2307.15818｜动作文本化为 token 与 web VQA 共微调，VLA 涌现语义推理与 CoT｜把互联网规模知识"分布"到机器人控制｜【真机】6k 次评测

### B2 单智能体：推理-行动 / 工具 / 反思 / 技能库
- **ReAct**｜Yao et al.(Princeton/Google), 2022-10｜arXiv:2210.03629（ICLR 2023 camera-ready）｜推理轨迹与动作交织，可查 Wikipedia API 抑制幻觉｜agent 与外部知识源构成分布式认知系统；ALFWorld/WebShop 为后来多智能体通用底座｜【纯文本/文本环境】
- **Toolformer**｜Schick et al.(Meta), 2023-02｜arXiv:2302.04761｜自监督学会何时/如何调用计算器、搜索、翻译、日历 API｜工具即外部认知资源｜【纯文本】〔venue 待核实〕
- **Reflexion**｜Shinn, Cassano, Berman, Gopinath, Narasimhan, Yao, 2023-03｜arXiv:2303.11366｜不更新权重，用语言反馈自反思并写入情节记忆缓冲，HumanEval 91%｜"反思/记忆"模块对应 ACT-R 声明性记忆，被后续 MAS 普遍复用｜【纯文本/代码】〔venue 待核实〕
- **Voyager**｜Wang et al.(NVIDIA/Caltech/UT Austin), 2023-05｜arXiv:2305.16291｜自动课程 + 可执行代码技能库 + 环境反馈迭代提示，Minecraft 终身学习｜技能库＝可共享的程序性记忆/外部符号，为多智能体技能复用奠基｜【Minecraft 仿真】
- **AutoGPT**｜T. B. Richards (Significant Gravitas), 2023-03-30｜开源项目，**无 arXiv/正式论文**（README 演示视频日期 2023-03-30）｜GPT-4 自主拆子目标、调用工具、长短期记忆循环｜把"自主 agent"推向大众，但无协同机制｜【纯文本/软工】
- **BabyAGI**｜Y. Nakajima, 2023-03-28（推文）/04-03（GitHub）｜开源脚本，**无正式论文**｜任务创建→优先级重排→执行的三 LLM 循环（GPT-4+Pinecone/LangChain）｜极简"任务黑板"式协同雏形｜【纯文本/软工】

### B3 多智能体框架 / 社会仿真
- **Generative Agents**｜Park, O'Brien, Cai, Morris, Liang, Bernstein (Stanford/Google), 2023-04｜arXiv:2304.03442, **UIST 2023 Best Paper**｜记忆流+反思+规划架构，25 个 agent 在 Smallville 自发传播派对邀请｜分布式认知在社会尺度的最早 LLM 实证：信息扩散、关系形成、共同活动涌现｜【2D 沙盒仿真】
- **CAMEL**｜Li, Hammoud, Itani, Khizbullin, Ghanem (KAUST), 2023-03｜arXiv:2303.17760, **NeurIPS 2023**｜inception prompting + role-playing 实现两 agent 自主协作并生成对话数据｜最早系统化"角色分工 + 对话式协同"框架｜【纯文本】
- **ChatDev**｜Qian et al.(清华/OpenBMB), 2023-07｜arXiv:2307.07924, **ACL 2024**｜chat chain + communicative dehallucination，语言统一设计/编码/测试全流程｜把软件开发流水线编码为多角色 SOP，最接近 Contract Net + SharedPlans 的 LLM 复刻｜【纯文本/软工】
- **MetaGPT**｜Hong et al.(DeepWisdom/KAUST), 2023-08｜arXiv:2308.00352｜SOP 编码进 prompt 序列，流水线式角色分工并交叉校验中间产物｜显式组织结构与共享制品（stigmergy/黑板）抑制级联幻觉｜【纯文本/软工】〔venue 待核实〕
- **AutoGen**｜Wu et al.(Microsoft), 2023-08｜arXiv:2308.08155｜可定制、可对话 agent，LLM/人/工具自由组合，用自然语言与代码共同定义对话模式｜通用多智能体会话基础设施，影响后续几乎所有框架｜【纯文本/软工】〔venue 待核实〕
- **AgentVerse**｜Chen et al.(清华/OpenBMB), 2023-08｜arXiv:2308.10848（comments: Under review，**无正式 venue**）｜受人类群体动力学启发动态调整团队构成，观测涌现社会行为（正/负）｜从"静态角色"转向"自组织团队"，关联 Minsky/分布式认知｜【纯文本+沙盒】
- **NLSOM / Mindstorms**｜Zhuge et al.(KAUST/IDSIA 等 26 人), 2023-05｜arXiv:2305.17066（ NeurIPS 2023 R0-FoMo Workshop；期刊版 *Computational Visual Media* 11(1), 2025）｜最多 129 个异质 LLM/专家以自然语言"mindstorm"面试式协作，含 embodied AI 任务｜Minsky Society of Mind 的显式 LLM 实现；模块化可插拔成员｜【多模态/含具身任务，非真机】

### B4 辩论 / 协商
- **Improving Factuality and Reasoning … Multiagent Debate**｜Y. Du, S. Li, Torralba, Tenenbaum, Mordatch (MIT/Google), 2023-05｜arXiv:2305.14325｜多个 LLM 实例多轮提案—辩论—收敛，提升数学/策略推理与事实性｜即 "**society of minds**" 提法出处；分歧作为分布式纠错机制｜【纯文本】
- **Encouraging Divergent Thinking … (MAD)**｜T. Liang et al.(清华/上交/腾讯 AI Lab), 2023-05｜**arXiv:2305.19118**（非 19187），EMNLP 2024 主会〔待核实〕｜提出 Degeneration-of-Thought，用 "tit for tat" 辩论 + judge 打破自反思固化｜反同质化＝维持群体认知多样性｜【纯文本】
- **Society of Minds（概念条）**｜见上 2305.14325 + 2305.17066 + Minsky 1986｜无独立论文｜—｜请勿单列为一篇文献｜—

### B5 具身多智能体协同（重点）
- **CoELA**｜Hongxin Zhang, Weihua Du, Shan, Zhou, Yilun Du, Tenenbaum, Tianmin Shu, Chuang Gan (UMass/MIT), 2023-07｜**arXiv:2307.02485, ICLR 2024**｜认知启发模块化框架（感知/记忆/通信/规划/执行），去中心化、通信有代价、长程任务｜**本条线最直接命中**：显式借鉴 Soar，抗集中控制器假设，涌现有效通信；含人机用户研究｜【ThreeDWorld TDW-MAT + VirtualHome C-WAH 仿真】
- **RoCo**｜Zhao Mandi, Shreeya Jain, Shuran Song (Columbia), 2023-07｜**arXiv:2307.04738, ICRA 2024 pp.286–299**｜多臂以自然语言辩证对话协同任务，LLM 生成 3D waypoint 交给集中 RRT 运动规划，碰撞检测反馈再改进；提出 RoCoBench(6任务)｜高层通信 + 低层规划双层分布式协同，讨论式 grounding｜【仿真为主 + 真机 human-in-the-loop 演示】
- **SMART-LLM**｜Kannan, Venkatesh, Min (Purdue), 2023-09｜arXiv:2309.10062｜few-shot 提示驱动 任务分解→联盟形成→任务分配 三阶段多机器人任务规划，附 4 类指令基准｜契约网/ coalition formation 的 LLM 化｜【仿真 + 真机】〔venue 冲突：arXiv v1 注 "Submitted to ICRA 2024"，Scholar 记为 **IROS 2024**，待核实〕

### B6 Benchmark / 环境
- **Habitat 3.0**｜Puig et al.(Meta AI/Georgia Tech), 2023-10｜arXiv:2310.13724｜家庭场景下人形 avatar 与机器人协同的仿真平台，Social Navigation + Social Rearrangement，支持 VR 真人 in-the-loop｜人机分布式协同评测基础设施｜【仿真 + 真人 HITL】〔venue 待核实〕
- **TDW-MAT / C-WAH**｜由 **CoELA (2307.02485) 首次提出**，非独立论文｜前身：*ThreeDWorld* (Gan et al., arXiv:2007.04954, NeurIPS 2021 D&B Oral)、*ThreeDWorld Transport Challenge* (Gan et al., ICRA 2022)、*Watch-And-Help* (Puig et al., **arXiv:2010.09890**, ICLR 2021)｜两智能体第一视角 RGB-D + 有限字符通信 + 容器工具使用的搬运/家务任务｜LLM 具身多智能体协同事实标准测试床（CoELA/RoCo/CaPo 均用）｜【仿真】
- **Overcooked-AI**｜Carroll, Shah, Ho, Griffiths, Seshia, Abbeel, Dragan (UCB/Princeton), 2019-10｜**arXiv:1910.05789**, NeurIPS 2019 pp.5175–5186（注意 1910.05764 是代数论文）｜提出基于《胡闹厨房》的完全协作人机环境，揭示 self-play 学到的约定无法迁移给人｜zero-shot/ad hoc 人机协同的经典评测｜【网格仿真 + 真人用户实验】
- **Hanabi Challenge**｜Bard, Foerster, Chandar, … Bowling (DeepMind/Alberta), 2019-02｜arXiv:1902.00506, *Artificial Intelligence* 2020 (DOI 10.1016/j.artint.2019.103216)｜纯合作+不完全信息纸牌，把对他人信念/意图的推理推到前台 + Hanabi Learning Environment｜心智理论、Other-Play、隐式约定/grounding 的标准测试床｜【纸牌仿真】

---

## C. 重要综述

- **A Survey on LLM based Autonomous Agents**｜L. Wang et al.(人大), 2023-08｜arXiv:2308.11432；期刊 *Frontiers of Computer Science* 2024, DOI 10.1007/s11704-024-40231-1｜提出 agent 统一构造框架（profile/memory/planning/action），覆盖社科/自然科学/工程应用与评测｜单智能体架构基线；多智能体仅作为应用分支｜【综述】
- **The Rise and Potential of LLM Based Agents: A Survey**｜Z. Xi et al.(复旦), 2023-09｜arXiv:2309.07864｜brain-perception-action 三分框架，专章讨论 **multi-agent scenarios / human-agent cooperation / agent societies 与社会涌现**｜与"分布式认知→agent 社会"叙事最贴合的一篇｜【综述】
- **LLM based Multi-Agents: A Survey of Progress and Challenges**｜T. Guo et al.(Notre Dame/KAUST), v1 **2024-01-21**｜arXiv:2402.01680；**IJCAI 2024 Survey Track**, pp.8048–8057｜按"领域/环境—agent 画像—通信—能力增长—数据集"组织 LLM-MA｜多智能体综述首选；注意 arXiv 编号 2402 但 v1 实为 1 月｜【综述】
- **Multi-Agent Collaboration Mechanisms: A Survey of LLMs**｜K.-T. Tran et al.(UCC/TCD/Pusan), **2025-01**｜arXiv:2501.06322｜按 actors / types(合作·竞争·竞合) / structures(P2P·集中·分布式) / strategies / 协调协议 五维建模协作机制｜不在 2023–24 时间窗，宜单列为"后续综述"；其"分布式结构"维度与本报告主题直接呼应｜【综述】

---

## 待核实清单与证据线索

1. **Toolformer / Reflexion / Voyager / MetaGPT / AutoGen / Habitat 3.0 的正式 venue**：arXiv comments 未给出，我未逐一查 Proceedings；引用时建议只写 arXiv 编号 + 年月。
2. **SMART-LLM venue 冲突**：arXiv v1 comments = "Submitted to ICRA 2024"；Google Scholar 引用条目 = "2024 IEEE/RSJ IROS"。建议查 IEEE Xplore 定稿后再定。
3. **Contract Net 页码冲突**：作者官网 reidgsmith.com / ACM Readings in DAI 记 1104–1113；dblp 的 IEEE TC vol.29 目录记 1095–1103。建议以作者主页为准并加注。
4. **Durfee & Lesser IJCAI 1987 具体页码、Corkill DVMT 原始文献、Stanton 2006 编著 ISBN、Suchman 1987 / Lave & Wenger 1991 版本**：仅由二手文献（ACM *Readings in DAI*、SciSpace/Scixa 综述、LibreTexts、组织行为学论文）交叉印证，未取得出版社原始页。
5. **Sukhbaatar et al. 2016《Learning Multiagent Communication with Backpropagation》arXiv ID**：仅确认 NeurIPS 2016 与题名，编号未核验，故未填。
6. **Liang et al. EMNLP 2024 主会**：来自 ADS/arXiv 元数据 "E-Print: EMNLP 2024 (main conference)"，未查 ACL Anthology 原文页。
7. **NLSOM 期刊卷期**：arXiv 页显示 *Computational Visual Media* 11(1):29–81 (2025)，另有 NeurIPS 2023 R0-FoMo Workshop 版本，两者并存。

**场景归类速查**（便于你做表格列）：
- 【真机】：SayCan、Inner Monologue(部分)、RT-1、PaLM-E、RT-2、SMART-LLM(部分)、RoCo(人机在环演示)
- 【仿真/沙盒】：Voyager(Minecraft)、Generative Agents(Smallville)、CoELA(TDW-MAT/C-WAH)、RoCoBench、Habitat 3.0、TDW-MAT、Overcooked-AI、Hanabi、Machine ToM、涌现通信系列
- 【纯文本/软件工程】：ReAct、Toolformer、Reflexion、AutoGPT、BabyAGI、CAMEL、MetaGPT、AutoGen、ChatDev、AgentVerse、Du/Liang 辩论、全部 C 组综述
