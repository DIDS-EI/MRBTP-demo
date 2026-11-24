# 第 2 条线｜T-RO 近五年（2021–2026）多机器人任务/行为规划「机制类」最新论文

检索日期：2026-11-10　｜　重点：2024、2025、2026　｜　共 38 条：[TRO] 32 条、[RAL] 2 条、[OTHER] 4 条

## 字段与口径说明（先读）

- **[TRO]** = 正式发表在 IEEE Transactions on Robotics（有卷(期):页码）；**Early Access / 已录用未定卷**在本清单单独标成「T-RO Early Access, 待核实卷期（pp.X-Y）」，且不给卷期页。
- **[RAL]** = IEEE Robotics and Automation Letters，**不是 T-RO**；**[OTHER]** = ICRA/IROS/CASE/TASE/Autonomous Robots/Robotics and Autonomous Systems/arXiv 等。T-RO 与 **TASE** 是不同期刊。
- **年月**：优先取 IEEE Xplore / NSF PAR 一手「Date of Publication」的年月；无一手日期时只写正式**卷年**（如「2025」），不臆造月份。IEEE 常见「DOI 编号年 ≠ 卷年」（在线优先），此类在条目「注」里点明。
- **venue**：`IEEE T-RO 41:6494-6513`、`IEEE T-RO 39(5):4166-4186` 等为正式卷期页；`T-RO Early Access, 待核实卷期` 为 Early Access；`arXiv:xxxx` 为预印本。
- **核实状态**：`一手核实` = 有出版社/IEEE Xplore 一手页面或 Crossref（DOI 注册机构）/OpenAlex 元数据（含卷期页、作者全名）；`二手题录` = 仅见第三方题录/参考文献列表；`待核实` = 卷期页、DOI、作者全名或实验平台有一项以上未拿到一手证据（附检索线索，绝不编造）。
- **是否真机**：`是` / `仅仿真` / `否`（无实验，如综述）；题录未明确实验平台时写 `待核实`，并在注里说明。
- **证据 URL**：以 `https://doi.org/<DOI>`（真实可访问，解析到 IEEE Xplore）为主；部分附 IEEE Xplore、NSF PAR、作者主页、arXiv、机构库等第二证据。辨析条目的证据 URL 为实际访问过的题录页。
- 每条以 `---` 分隔；竖线字段顺序固定为：**标题｜作者｜年月｜venue｜TRO标签｜一句话贡献｜架构标签｜是否多机器人｜是否真机｜证据 URL｜核实状态**；`注：` 行为可核验细节补充。

---

## 主题 1｜多机器人任务分配与调度（MRTA）：拍卖/市场、coalition、异质能力、时间窗、重分配

---
Heterogeneous Multirobot Task Allocation for Long-Endurance Missions in Dynamic Scenarios｜Álvaro Calvo; Jesús Capitán｜2025-10｜IEEE T-RO 41:6494-6513｜[TRO]｜异质MRTA的MILP建模与在线重规划，支持联盟与充电｜MILP/拍卖·coalition/在线重规划｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3626651 ; https://ieeexplore.ieee.org/document/11219201/｜一手核实
- 注：IEEE Xplore document/11219201 一手页面给出 Volume 41、Page(s) 6494-6513、Date of Publication 28 October 2025、DOI 10.1109/TRO.2025.3626651；实验为光伏巡检用例与 ROS 执行架构，未见实物机器人。支持 coalition、任务切分/接力、电池充电与在线修复/重算。
---
Efficient Decentralized Parallel Task Allocation for Multiple Robots｜Teng Li; Hyo-Sang Shin; Antonios Tsourdos｜2025｜IEEE T-RO 41:6006-6023｜[TRO]｜DTTA去中心化并行分配，子模效用有(1-ε)/2保证｜分布式拍卖/次模优化｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3613566 ; https://dblp.org/pid/09/6669-22.html?view=bibtex｜一手核实
- 注：dblp BibTeX（DBLP:journals/trob/LiST25）与 Crossref、Scilit 题录一致；数值仿真为多目标监视场景，可扩展到上千任务/机器人。
---
Online Multirobot Coordination and Cooperation With Task Precedence Relationships｜Walker Gosrich; Saurav Agarwal; Kashish Garg; Siddharth Mayya; Matthew Malencia; Mark Yim; Vijay Kumar｜2025｜IEEE T-RO 41:5854-5874｜[TRO]｜任务优先图+联盟奖励的网络流分配与在线重分配｜MILP/网络流/在线重规划｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3613558｜一手核实
- 注：作者全名由 Crossref DOI 元数据核定（此前 Mendeley/Scopus 二手题录仅给姓+首字母）；验证为随机任务 testbed 与高保真仿真（含真实机器人动力学），含迭代重分配以应对任务失败。
---
A Distributed Auction Algorithm for Task Assignment With Robot Coalitions｜Ruiliang Deng; Rui Yan; Peinan Huang; Zongying Shi; Yisheng Zhong｜2024｜IEEE T-RO 40:4787-4804｜[TRO]｜双机器人联盟任务分配的ε-CCE分布式拍卖算法｜拍卖/coalition/3-set packing｜是｜仅仿真｜https://doi.org/10.1109/TRO.2024.3475209 ; https://bibsonomy.org/bibtex/150fe034d3816f2d5624ab0d9de959063｜一手核实
- 注：ACM DL（IEEE T-RO 镜像页）与 dblp BibTeX（journals/trob/DengYHSZ24）双证卷期页；提出 ε-coalition-competitive equilibrium，有限迭代收敛，数值仿真。
---
Distributed Matching-By-Clone Hungarian-Based Algorithm for Task Allocation of Multiagent Systems｜Arezoo Samiei; Liang Sun｜2024｜IEEE T-RO 40:851-863｜[TRO]｜隐式协调+克隆匈牙利法，有限时无冲突分配｜拍卖/分布式一致性/匈牙利算法｜是｜仅仿真｜https://doi.org/10.1109/TRO.2023.3335656｜一手核实
- 注：DOI 编号年 2023（在线优先）、正式卷年 2024（Vol 40）；ACM DL 镜像页给出 40:851-863；Monte-Carlo 仿真对比 CBBA、分布式递归匈牙利与 CBHA。
---
Temporal Logic Task Allocation in Heterogeneous Multirobot Systems｜Xusheng Luo; Michael M. Zavlanos｜2022-12｜IEEE T-RO 38(6):3602-3621｜[TRO]｜全局LTL规约经NBA剪枝+MILP分配异质机器人子任务｜LTL/符号规划/MILP｜是｜仅仿真｜https://doi.org/10.1109/TRO.2022.3181948 ; https://www.michaelmzavlanos.org/publications｜一手核实
- 注：Zavlanos 课题组论文页（J47，vol.38 no.6 pp.3602-3621, Dec 2022）与 Mendeley/Scopus、Crossref 一致；亦属主题 2，是本线 MRTA×LTL 的经典机制基线。
---

## 主题 2｜时序逻辑与形式化方法：LTL/STL、规约综合、correct-by-construction、安全与活性、BT

---
Simultaneous Task Allocation and Planning for Multirobots Under Hierarchical Temporal Logic Specifications｜Xusheng Luo; Changliu Liu｜2025-08｜IEEE T-RO 41:5040-5059｜[TRO]｜提出H-LTLf层次规约并搜索式同步分配与规划｜LTL/符号规划｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3598139 ; https://par.nsf.gov/biblio/10658526｜一手核实
- 注：NSF PAR（PAR ID 10658526）给出 Date Published 2025-08-12、Volume 41、pp.5040-5059；H-LTLf 比 flat LTLf 更具表达力，含用户研究与完备性/最优性分析，多仿真器服务任务验证。
---
KT-BT: A Framework for Knowledge Transfer Through Behavior Trees in Multirobot Systems｜Sanjay Sarma Oruganti Venkata; Ramviyas Parasuraman; Ramana Pidaparti｜2023-10｜IEEE T-RO 39(5):4114-4130｜[TRO]｜用行为树在多机器人间迁移任务知识以加速学习｜BT/知识迁移｜是｜待核实｜https://doi.org/10.1109/TRO.2023.3290449｜一手核实
- 注：Crossref 单条核实 39(5):4114-4130、2023-10 与作者全名；**本线唯一明确以「多机器人行为树」为题的 T-RO 论文**，对 BT 新颖性定位最关键。实验平台（真机/仿真）题录未明确，标待核实。
---
Active Inference and Behavior Trees for Reactive Action Planning and Execution in Robotics｜Corrado Pezzato; Carlos Hernández Corbato; Stefan Bonhof; Martijn Wisse｜2023-04｜IEEE T-RO 39(2):1050-1069｜[TRO]｜主动推断驱动行为树实现反应式动作规划与执行｜BT/主动推断｜否（单机/通用框架）｜待核实｜https://doi.org/10.1109/TRO.2022.3226144｜一手核实
- 注：Crossref 单条核实 2023-04、39(2):1050-1069、作者全名（含 Hernández Corbato）；为通用反应式执行框架而非显式多机器人，列此作 BT 机制对照。
---
Handling Concurrency in Behavior Trees｜Michele Colledanchise; Lorenzo Natale｜2022-08｜IEEE T-RO 38(4):2557-2576｜[TRO]｜为行为树引入并发节点语义与形式化定义｜BT/符号规划｜否（单机/通用框架）｜仅仿真｜https://doi.org/10.1109/TRO.2021.3125863｜一手核实
- 注：卷年口径已核实——DOI 编号含 2021（Crossref created 2021-12-16，在线优先），但 Crossref published 为 2022-08、卷 38(4) 属 2022 卷年。BT 并发语义基础论文，非多机器人。
---
Neurosymbolic Motion and Task Planning for Linear Temporal Logic Tasks｜Xiaowu Sun; Yasser Shoukry｜2024｜IEEE T-RO 40:2749-2768｜[TRO]｜符号模型嵌入NN训练，unseen LTL任务具正确性保证｜LTL/神经符号/学习｜否（单机移动机器人）｜仅仿真｜https://doi.org/10.1109/TRO.2024.3392079 ; https://dl.acm.org/doi/10.1109/TRO.2024.3392079｜一手核实
- 注：ACM DL（IEEE T-RO 镜像页）与 Google Scholar 双证 40:2749-2768；单机 LTL 机制，列供「形式化+学习」对照。
---
Physically Feasible Repair of Reactive, Linear Temporal Logic-Based, High-Level Tasks｜Adam Pacheck; Hadas Kress-Gazit｜2023-12｜IEEE T-RO 39(6):4653-4670｜[TRO]｜高层LTL任务物理不可行时自动修复规约并再综合｜LTL/符号规划/任务级重规划｜待核实｜待核实｜https://doi.org/10.1109/TRO.2023.3304009｜一手核实
- 注：Crossref 一手核定卷期页与作者；是否多机器人、实验平台题录未明确，均标待核实。与主题 4「任务级重规划」直接相关。
---

## 主题 3｜分布式/去中心化规划与执行：局部观测、通信约束、断连容忍、一致性、事件触发

---
DREAM: Decentralized Real-Time Asynchronous Probabilistic Trajectory Planning for Collision-Free Multirobot Navigation in Cluttered Environments｜Baskın Şenbaşlar; Gaurav S. Sukhatme｜2025｜IEEE T-RO 41:573-592｜[TRO]｜异步去中心化概率轨迹规划，容忍通信延迟与断连｜分布式规划/事件触发/概率规划｜是｜待核实｜https://doi.org/10.1109/TRO.2024.3509015｜一手核实
- 注：DOI 年 2024（IEEE 在线 2024-11）、正式卷年 2025（Vol 41）；Crossref 与 OpenAlex 双证 41:573-592。先由 IEEE Xplore 引用页（二手题录）发现，现升级为一手。
---
Communication- and Computation-Efficient Distributed Submodular Optimization in Robot Mesh Networks｜Zirui Xu; Sandilya Sai Garimella; Vasileios Tzoumas｜2025｜IEEE T-RO 41:3480-3499｜[TRO]｜网格网络下通信/计算双受限的分布式次模优化｜分布式优化/带宽约束｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3567540｜一手核实
- 注：Crossref 与 OpenAlex 元数据一致；直接对应「带宽/时延/通信约束」口径。
---
Toward Scalable Multirobot Control: Fast Policy Learning in Distributed MPC｜Xinglong Zhang; Wei Pan; Cong Li; Xin Xu; Xiangke Wang; Ronghua Zhang; Dewen Hu｜2025｜IEEE T-RO 41:1491-1512｜[TRO]｜分布式MPC中快速策略学习，实现跨规模多机器人控制｜分布式MPC/MARL｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3531818｜一手核实
- 注：Crossref 一手；与下文 2026 Early Access 的「Distributed Secure Learning Control」为同组工作的正式卷版本。
---
A Networked Multiagent System for Mobile Wireless Infrastructure on Demand｜Miguel Calvo-Fullana; Mikhail Gerasimenko; Daniel Mox; Leopoldo Agorio; Mariana del Castillo; Vijay Kumar; Alejandro Ribeiro; Juan Andrés Bazerque｜2024｜IEEE T-RO 40:4598-4614｜[TRO]｜机器人团队自主部署移动通信基础设施保障连通性｜通信约束/分布式规划｜是｜待核实｜https://doi.org/10.1109/TRO.2024.3463493｜一手核实
- 注：OpenAlex 一手元数据（40:4598-4614）；把「通信连通性」本身作为多机器人规划目标，是通信约束口径的代表作。是否含实物实验题录未明确，标待核实。
---

## 主题 4｜不确定性与鲁棒性：POMDP/Dec-POMDP、鲁棒/MINIMAX、故障与失效恢复、容错协同

---
Robust Task Scheduling for Heterogeneous Robot Teams Under Capability Uncertainty｜Bo Fu; William Smith; Denise M. Rizzo; Matthew Castanier; Maani Ghaffari; Kira Barton｜2023-04｜IEEE T-RO 39(2):1087-1105｜[TRO]｜随机规划+CVaR联合优化任务分解/分配/调度｜随机规划/鲁棒优化/MILP｜是｜仅仿真｜https://doi.org/10.1109/TRO.2022.3216068 ; https://dlnext.acm.org/doi/abs/10.1109/TRO.2022.3216068｜一手核实
- 注：ACM DL 镜像页给出 Vol 39(2):1087-1105、Published 01 April 2023；能力用随机分布向量表示，CVaR 作鲁棒目标，两个用例（capture-the-flag、疫情服务协同）为仿真，可扩展至 140 agents / 40 tasks。
---
Multiagent Reinforcement Learning: Rollout and Policy Iteration for POMDP With Application to Multirobot Problems｜Sushmita Bhattacharya; Siva Kailas; Sahil Badyal; Stephanie Gil; Dimitri P. Bertsekas｜2024｜IEEE T-RO 40:2003-2023｜[TRO]｜Rollout与策略迭代近似求解多智能体POMDP｜POMDP/MARL/Dec-POMDP｜是｜仅仿真｜https://doi.org/10.1109/TRO.2023.3347128 ; https://dblp.org/pid/258/2967.html?view=bibtex｜一手核实
- 注：dblp BibTeX（BhattacharyaKBGB24）与 Crossref 一致；DOI 年 2023、卷年 2024。是本线 POMDP/Dec-POMDP 口径的代表。
---
Multirobot Adversarial Resilience Using Control Barrier Functions｜Matthew Cavorsi; Lorenzo Sabattini; Stephanie Gil｜2024｜IEEE T-RO 40:797-815｜[TRO]｜CBF屏蔽恶意/故障机器人，保证团队安全与任务完成｜shielding/CBF/容错协同｜是｜仅仿真｜https://doi.org/10.1109/TRO.2023.3341570｜一手核实
- 注：Crossref 一手；DOI 年 2023、卷年 2024；对应「shielding / 安全与活性保证」口径。
---
Distributed Secure Learning Control for Large-scale Multirobots under Stealthy Actuator Attacks｜Xinglong Zhang; Qingwen Ma; Cong Li; Hui Yin; Changxin Zhang; Yueying Wang; Wei Pan; Xin Xu｜2026｜T-RO Early Access, 待核实卷期（pp.1-22）｜[TRO]｜RL+DMPC统一框架抵御隐蔽执行器攻击并跨规模泛化｜MARL/分布式MPC/容错｜是｜待核实｜https://doi.org/10.1109/TRO.2026.3737565 ; https://ieeexplore.ieee.org/xpl/mostRecentIssue.jsp?punumber=8860&isnumber=4359257｜一手核实
- 注：IEEE Xplore T-RO **Early Access** 目录页一手列出（Year 2026, Early Access, pp.1-22），Crossref 亦**无卷/期/页码**，符合「Early Access 无卷期页」纪律；中文二手报道提及轮式机器人实物实验，未见一手确认，真机标待核实。
---

## 主题 5｜学习类：MARL、图神经网络、扩散模型、LLM 辅助的多机器人高层规划

---
Physics-Informed Multiagent Reinforcement Learning for Distributed Multirobot Problems｜Eduardo Sebastián; Thai Duong; Nikolay Atanasov; Eduardo Montijano; Carlos Sagüés｜2025-06｜IEEE T-RO 41:4499-4517｜[TRO]｜port-Hamiltonian+自注意力MARL，分布式策略零样本迁移｜MARL/GNN·注意力｜是｜是｜https://doi.org/10.1109/TRO.2025.3582836 ; http://existentialrobotics.org/pages/publications.html｜一手核实
- 注：作者组主页、DTIC/Dimensions 与 dblp BibTeX 均给出 41:4499-4517（June 2025）；Georgia Tech Robotarium 多台真机、含不完美通信下的 zero-shot sim-to-real，训练时团队规模 ×6 泛化。
---
Large-Scale Multirobot Task Planning Using Efficient Hierarchical Reinforcement Learning｜Xuan Zhou; Xiang Shi; Lele Zhang; Chen Chen; Hongbo Li; Lin Ma; Fang Deng; Jie Chen｜2026｜IEEE T-RO 42:2146-2165｜[TRO]｜分层强化学习求解大规模多机器人任务规划｜MARL/分层规划｜是｜待核实｜https://doi.org/10.1109/TRO.2026.3686265｜一手核实
- 注：Crossref 单条核实给出 Vol 42、pp.2146-2165（**正式卷，非 Early Access**）；2026 年「多机器人任务规划×分层 MARL」最直接命中。实验平台题录未明确，标待核实。
---
DynaHMRC: Decentralized Heterogeneous Multi-Robot Collaboration for Dynamic Tasks with Large Language Models｜Wenhao Yu; Yu'ang Xie; Yifan Duan; Jie Peng; Guanting Ye; Ka-Veng Yuen; Yanyong Zhang; Jianmin Ji｜2026｜T-RO Early Access, 待核实卷期（pp.1-20）｜[TRO]｜LLM驱动去中心化异构多机器人长视界动态任务协作｜LLM/MARL/分布式规划｜是｜待核实｜https://doi.org/10.1109/TRO.2026.3740789 ; https://ieeexplore.ieee.org/xpl/mostRecentIssue.jsp?punumber=8860&isnumber=4359257｜一手核实
- 注：IEEE Xplore T-RO **Early Access** 目录页一手列出（Year 2026, Early Access, pp.1-20），Crossref 亦无卷期页；本线唯一 T-RO 的 LLM 辅助多机器人高层规划条目（针对集中式 LLM 调度器不可扩展的问题）。
---
4CNet: A Diffusion Approach to Map Prediction for Decentralized Multirobot Exploration｜Aaron Hao Tan; Siddarth Narasimhan; Goldie Nejat｜2026｜IEEE T-RO 42:1371-1388｜[TRO]｜扩散模型预测地图，支撑去中心化多机器人探索｜扩散模型/分布式探索｜是｜待核实｜https://doi.org/10.1109/TRO.2026.3666133｜一手核实
- 注：Crossref 单条核实 Vol 42:1371-1388（正式卷）；本线唯一 T-RO 扩散模型辅助多机器人高层规划条目。
---
GCBF+: A Neural Graph Control Barrier Function Framework for Distributed Safe Multiagent Control｜Songyuan Zhang; Oswin So; Kunal Garg; Chuchu Fan｜2025｜IEEE T-RO 41:1533-1552｜[TRO]｜图神经网络CBF实现分布式安全多智能体控制｜GNN/CBF/分布式｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3530348｜一手核实
- 注：Crossref 一手；先由 IEEE Xplore staging 引用页（二手题录，vol.41 pp.1533-1552, 2025）发现，现由 DOI 元数据升级为一手。
---

## 主题 6｜任务与运动规划（TAMP）在多机器人/多臂/移动操作团队

---
Lazy-DaSH: A Lazy Approach for Hypergraph-Based Multirobot Task and Motion Planning｜Seongwon Lee; James D. Motes; Isaac Ngui; Marco Morales Aguirre; Nancy M. Amato｜2026｜IEEE T-RO 42:3198-3214｜[TRO]｜高层任务规划+惰性运动可行性校验，扩展超图TAMP规模｜TAMP/符号规划/超图｜是｜仅仿真｜https://doi.org/10.1109/TRO.2026.3714647｜一手核实
- 注：Crossref 单条核实 Vol 42:3198-3214（**正式卷**）；Google Scholar 曾只显示「IEEE Transactions on Robotics, 2026」无卷期页，此处一手补齐。是 DaSH/超图 TAMP 线的 2026 最新进展。
---
Hypergraph-Based Multi-robot Task and Motion Planning｜James Motes; Tan Chen; Timothy Bretl; Marco Morales Aguirre; Nancy M. Amato｜2023-10｜IEEE T-RO 39(5):4166-4186｜[TRO]｜超图分解多臂重排TAMP，求解速度提升三个数量级｜TAMP/超图/符号规划｜是（多机械臂）｜仅仿真｜https://doi.org/10.1109/TRO.2023.3297011 ; https://acm-prod.literatumonline.com/doi/10.1109/TRO.2023.3297011｜一手核实
- 注：ACM DL 镜像页（Vol 39 Issue 5 pp.4166-4186, 01 October 2023）、图书馆 EI 题录、Crossref 三证；多机械臂物体重排为仿真，规划空间顶点数随机器人数线性增长。
---
Real-Time Coordination of Multiple Robotic Arms With Reactive Trajectory Modulation｜Da Sun; Qianfang Liao｜2025-01｜IEEE T-RO 41:200-219｜[TRO]｜单次示教运动基元在线调制，实现共享空间多臂实时协调｜多臂协调/反应式规划｜是（多机械臂）｜是｜https://doi.org/10.1109/TRO.2024.3502223 ; https://dl-acm-org.acm-stag.literatumonline.com/doi/10.1109/TRO.2024.3502223｜一手核实
- 注：ACM DL 镜像页给出 Volume 41、pp.200-219、Published 01 January 2025（DOI 编号含 2024）；实验使用一组真实机械臂在共享工作空间验证。
---
Long-Horizon Multi-Robot Rearrangement Planning for Construction Assembly｜Valentin N. Hartmann; Andreas Orthey; Danny Driess; Ozgur S. Oguz; Marc Toussaint｜2023-02｜IEEE T-RO 39(1):239-252｜[TRO]｜长视界多机器人装配重排规划的符号搜索框架｜TAMP/符号规划｜是（多机械臂）｜仅仿真｜https://doi.org/10.1109/TRO.2022.3198020｜一手核实
- 注：Crossref（39(1):239-252）与 ACM 参考文献列表（"IEEE Trans. Robot., vol. 39, no. 1, pp. 239–252, Feb. 2023"）一致；作者全名由 Crossref 核定。
---

## 主题 7｜覆盖/探索/编队/运输等具体任务中的高层行为规划（含显式规划机制）

---
Large-Scale Multirobot Coverage Path Planning on Grids With Path Deconfliction｜Jingtao Tang; Zining Mao; Hang Ma｜2025｜IEEE T-RO 41:3348-3367｜[TRO]｜网格大规模多机器人覆盖路径规划与路径解冲突｜覆盖规划/符号规划｜是｜仅仿真｜https://doi.org/10.1109/TRO.2025.3567476｜一手核实
- 注：Crossref 与 OpenAlex 元数据一致；显式覆盖路径规划 + 去冲突机制。
---
RACER: Rapid Collaborative Exploration With a Decentralized Multi-UAV System｜Boyu Zhou; Hao Xu; Shaojie Shen｜2023-06｜IEEE T-RO 39(3):1816-1835｜[TRO]｜去中心化多UAV协同探索，含任务分配与信息增益规划｜分布式探索/任务分配｜是｜是｜https://doi.org/10.1109/TRO.2023.3236945｜一手核实
- 注：Crossref 给出 39(3):1816-1835、2023-06；该工作为含实物多 UAV 飞行实验的去中心化协同探索系统，高层含任务分配/信息增益规划。
---
Heterogeneous Targets Trapping With Swarm Robots by Using Adaptive Density-Based Interaction｜Shuai Zhang; Xiaokang Lei; Xingguang Peng; Jia Pan｜2024｜IEEE T-RO 40:2729-2748｜[TRO]｜密度交互自适应分配机器人包围异构目标｜集群行为规划/分布式分配｜是｜是｜https://doi.org/10.1109/TRO.2024.3392078 ; https://ir.nwpu.edu.cn/handle/39AN3IGR/387962?mode=full&submit_simple=Show+full+item+record｜一手核实
- 注：西北工业大学机构库 EI/SCIE 题录明确「experiments involving up to 50 physical robots and one human-controlled transformer」；卷期页 40:2729-2748 由 dblp person 页与 Crossref 核定（机构库曾标 "Article in Press 1-20"，以正式卷期页为准）。
---

## 口径辨析组｜最易被误标成 T-RO 的边界条目（[RAL]/[OTHER]）

---
Decomposition-Based Hierarchical Task Allocation and Planning for Multi-Robots Under Hierarchical Temporal Logic Specifications｜Xusheng Luo; Shaojun Xu; Ruixuan Liu; Changliu Liu｜2024-08｜IEEE RA-L 9(8):7182-7189｜[RAL]｜层次LTL分解为任务网络并以MILP分配多机器人｜LTL/MILP/符号规划｜是｜仅仿真｜https://doi.org/10.1109/LRA.2024.3412589 ; https://arxiv.org/abs/2308.10393｜一手核实
- 注：★高频误标：标题与 [TRO] 2.1「Simultaneous Task Allocation and Planning for Multirobots Under Hierarchical Temporal Logic Specifications」几乎同构、作者同组，但此为 **IEEE Robotics and Automation Letters 9(8):7182-7189**（IEEE Xplore 一手页给出 11 June 2024 上线），**绝不可计入 T-RO**。
---
Fast Task Allocation of Heterogeneous Robots With Temporal Logic and Inter-Task Constraints｜Lin Li; Ziyang Chen; Hao Wang; Zhen Kan｜2023-08｜IEEE RA-L 8(8):4991-4998｜[RAL]｜TB-PDT决策树搜索加速带任务间约束的LTL分配｜LTL/符号规划/任务分配｜是｜是｜https://doi.org/10.1109/LRA.2023.3290531 ; https://lib.cqu.edu.cn/articlesearch/web_searchingDetail?id=2031234634340｜一手核实
- 注：★易误标：重庆大学 EI 题录与 Mendeley 均明确标 **IEEE Robotics and Automation Letters 8(8):4991-4998, DOI 10.1109/LRA.2023.3290531**，非 T-RO；题录摘要提及 simulation and experiment。
---
Hierarchical Temporal Logic Task and Motion Planning for Multi-Robot Systems｜Zhongqi Wei; Xusheng Luo; Changliu Liu｜2025-04｜arXiv:2504.18899（预印本；另见 RSS 2025 题录，待核实）｜[OTHER]｜层次LTL任务层+GCS运动层的乘积图TAMP框架｜TAMP/LTL/GCS｜是｜待核实｜https://arxiv.org/abs/2504.18899｜二手题录
- 注：★纪律示例：目前**仅见 arXiv 预印本**（2504.18899，2025-04-26 提交；arXiv 一手页面核实 ID）与 Google Scholar 的 RSS 2025 题录，**未见任何 T-RO 卷期页/DOI**，绝不写成「已发表于 T-RO」。若后续正式发表须重新核实卷(期):页码。
---
Distributed Task Planning Method for Synchronous Execution of Heterogeneous Tasks in Uncertain Environments｜L. Lu; X. Gao; H. Wang 等（作者全名待核实）｜待核实｜IEEE TASE（卷期页/DOI 待核实）｜[OTHER]｜不确定环境下异构任务同步执行的分布式任务规划｜符号规划/分布式｜是｜待核实｜https://www.mendeley.com/catalogue/306095e4-3bbf-3ca0-a6c4-45ba21386a4c｜待核实
- 注：★纪律示例：**T-RO 与 TASE 是不同期刊**。该条目仅见于 Mendeley/Scopus 参考文献列表，卷期页、DOI、作者全名均未拿到一手证据，故整体标「待核实」，未编造任何书目字段。
---
Online and scalable motion coordination for multiple robot manipulators in shared workspaces｜Shuai Zhang; Federico Pecora（据题录）｜2024｜IEEE TASE 21(3):2657-2676｜[OTHER]｜共享工作空间多机械臂在线可扩展运动协调｜符号规划/调度｜是（多机械臂）｜待核实｜https://dl-acm-org.acm-stag.literatumonline.com/doi/10.1109/TRO.2024.3502223｜二手题录
- 注：★纪律示例：**TASE 非 T-RO**；卷期页 21(3):2657-2676 来自 ACM DL 参考文献列表（二手题录），未做 DOI 一手核实，故标「二手题录」。
---
Optimization techniques for Multi-Robot Task Allocation problems: Review on the state-of-the-art｜Hamza Chakraa; François Guerin; Dimitri Lefebvre（据题录）｜2023｜Robotics and Autonomous Systems（卷期页/DOI 待核实）｜[OTHER]｜MRTA优化技术综述，可作related work分类框架｜综述/MRTA｜是｜否｜https://lib.cqu.edu.cn/articlesearch/web_searchingDetail?id=2031608270315｜二手题录
- 注：综述类 [OTHER]，卷期页/DOI 待核实；仅作为本线 MRTA 主题边界与分类框架参照。
---

## 本线检索覆盖说明

### 1. 实际访问/翻过的 dblp 卷与结果
- 尝试 `https://dblp.org/db/journals/trob/index.html`（T-RO 卷目录）及逐年卷页 `trob37.html`–`trob42.html`（Vol 37–42 / 2021–2026）；
- 尝试 dblp 搜索 API `https://dblp.org/search/publ/api?q=multi-robot%20task%20allocation&h=100&format=json`；
- 尝试两个官方镜像 `dblp.uni-trier.de`、`dblp.dagstuhl.de` 的卷页。

**结果：全部返回 Anubis 反爬工作量证明挑战页**（HTTP 202、页面标题 "Making sure you're not a bot!"、正文 7440 字节），无法逐年翻 HTML 卷目录，故**未声称「已逐年翻完 Vol 37–42」**。作为替代，通过搜索引擎缓存的 dblp 内容核对卷期页：`dblp.org/pid/09/6669-22.html?view=bibtex`（Teng Li，LiST25）、`dblp.org/pid/258/2967.html?view=bibtex`（Bhattacharya，T-RO 40:2003-2023）、`dblp.org/pid/a/SrinivasAkella.html?view=bibtex`（Agarwal & Akella，T-RO 40:1664-1683）、`dblp.dagstuhl.de/pid/121/6245.html`（Xiaokang Lei，T-RO 40:1706-1723 与 40:2729-2748）、以及 bibsonomy 的 dblp 镜像 BibTeX（DengYHSZ24、SebastianDAMS25）。

### 2. 实际使用的一手检索通道与检索式
- **Crossref REST API（主力，DOI 注册机构一手元数据）**：`https://api.crossref.org/works?query.bibliographic=<关键词>&filter=issn:1552-3098,from-pub-date:2021-01-01&rows=30&select=DOI,title,author,published,volume,issue,page,container-title,type`，共 27 组关键词，去重得 **234 条**；另对 10 条关键 DOI 做单条核实 `https://api.crossref.org/works/<doi>`（确认卷年口径、Early Access 无卷期页、作者全名）。
- **OpenAlex API**：`https://api.openalex.org/works?search=<关键词>&filter=primary_location.source.issn:1552-3098,from_publication_date:2021-01-01&per-page=50`，同 27 组关键词，去重得 **326 条**（补足 2026 卷与 Early Access 条目）。
- 27 组关键词：`multi-robot task allocation` / `heterogeneous multirobot task allocation scheduling` / `auction market-based task assignment robot coalition formation` / `task scheduling heterogeneous robot teams capability uncertainty` / `temporal logic task allocation heterogeneous multirobot systems` / `linear temporal logic multi-robot task planning` / `signal temporal logic multiagent control synthesis` / `formal methods correct-by-construction multi-robot coordination` / `distributed decentralized multi-robot task planning` / `communication constraints multi-robot coordination disconnect` / `event-triggered multi-robot planning` / `multi-robot POMDP Dec-POMDP task planning` / `robust task planning robot failure task replanning fault tolerant` / `multiagent reinforcement learning multirobot problems` / `graph neural network multi-robot planning` / `task and motion planning multi-robot multi-arm rearrangement` / `multi-robot coverage exploration planning` / `multi-robot formation cooperative transport planning` / `resilient multi-robot systems fault tolerant mission` / `large language model multi-robot task planning` / `behavior tree multi-robot task planning` / `multi-robot mission planning online replanning dynamic` / `multi-agent path finding task assignment coordination` / `heterogeneous multi-robot coordination planning` / `multi-robot task precedence constraints coalition` / `multi-robot exploration active perception information gathering` / `human multi-robot team task allocation`（末 2 组因 Crossref 429 限流未完成，其余 25 组完成）。
- **IEEE Xplore 一手页面**：`https://ieeexplore.ieee.org/document/11219201/`（Calvo & Capitán 2025，卷期页/日期/DOI/摘要）；`https://ieeexplore.ieee.org/xpl/mostRecentIssue.jsp?punumber=8860&isnumber=4359257`（**T-RO 2026 Early Access 目录**，含 DynaHMRC、Distributed Secure Learning Control 等）；`https://ieeexplore.ieee.org/xpl/RecentIssue.jsp?punumber=8860` 与 `tocresult.jsp?isnumber=10778592&punumber=8860` 仅返回 Aims & Scope，未能列出逐期目录。
- **WebSearch 检索式（实际发出）**：`site:ieeexplore.ieee.org "IEEE Transactions on Robotics" multi-robot task planning 2025`；`"IEEE Transactions on Robotics" 2025 vol.41 multi-robot task allocation pages DOI`；`... 2024 vol.40 temporal logic multi-robot planning LTL pages`；`... 2025 vol.41 multi-robot reinforcement learning task planning pages`；`... 2023 vol.39 multi-robot task planning coordination pages`；`... 2025 "task and motion planning" multi-robot volume 41 pages`；`site:dblp.org "IEEE Trans. Robotics" 2024 "multi-robot" volume 40 pages`；`"IEEE Transactions on Robotics" 2026 "Early Access" multi-robot task planning`；`... 2022 OR 2021 multi-robot task allocation market auction volume 38 37 pages`；`... 2025 volume 41 "temporal logic" OR "signal temporal logic" multi-robot planning pages DOI`；`... 2024 distributed multi-robot task planning communication limited connectivity volume 40 pages`；以及 3 条辨析条目精确标题检索。
- 交叉核验来源：ACM DL 的 IEEE T-RO 镜像页（`dl.acm.org/doi/10.1109/TRO.*`）、NSF PAR、重庆大学/河北体育学院图书馆 EI 题录、Mendeley/Scopus、西北工业大学机构库、Zavlanos 与 Existential Robotics 课题组论文页、arXiv 一手页面。

### 3. T-RO 近五年多机器人规划论文的数量级估计
- 上述 27 组主题关键词在 Crossref + OpenAlex 按 DOI 去重后共命中 **441 条** T-RO 2021–2026 论文（**关键词命中并集，非全刊**）：按卷年 2021:43 / 2022:65 / 2023:84 / 2024:76 / 2025:101 / 2026:72。
- 用宽口径标题正则（含 multi-robot/multi-agent/swarm/task allocation/temporal logic/LTL/STL/behavior tree/POMDP/RL/coverage/exploration/formation/distributed/decentralized/coordination/auction/scheduling/transport/rearrangement 等）命中 **196 条**，其中含大量底层运动规划、SLAM、感知与控制论文，**不等于**本线「任务/行为规划机制类」。
- **严格口径估计**（显式 MRTA/拍卖/coalition、LTL/STL/BT 规约综合、分布式高层协同与通信约束、任务级鲁棒重规划、MARL/LLM/扩散的高层规划、多机器人 TAMP、含显式规划机制的覆盖/探索/编队/运输）：**约 60–90 篇**（2021–2026），其中 **2024–2026 约 35–50 篇**；每年约 8–18 篇，2025–2026 明显增多（LLM/扩散/分层 MARL 开始进入 T-RO）。
- T-RO 全刊年发文量约 200–260 篇，2021–2026 合计约 **1200–1500 篇**；本线严格主题约占全刊 **5–8%**。本清单收录 **32 篇 [TRO]**（其中 2024–2026 共 **23 篇**）作为机制类代表，另 6 条 [RAL]/[OTHER] 作口径辨析。

### 4. 已知局限（不掩盖）
- IEEE Xplore 的 `tocresult.jsp` / `RecentIssue.jsp` 未能返回逐期文章列表，2026 Vol 42 的正式卷条目主要靠 Crossref/OpenAlex 的卷期页元数据确认，未逐篇回看 IEEE 目录页。
- Early Access 列表只覆盖本次抓取时展示的一批；2025–2026 后续录用论文未穷尽，且**凡仅见 arXiv 预印本者一律未写成 T-RO**。
- 若干条目的「是否真机」依据题录摘要或课题组主页推断，凡无一手确认者标 `待核实`；辨析组 4 条为二手题录/待核实，卷期页与 DOI 未编造。
- 未纳入但值得第 1 条线/综述线跟进的 T-RO 机制条目（均为一手元数据，本次因 38 条上限未展开）：`Scalable and Robust Algorithms for Task-Based Coordination From High-Level Specifications (ScRATCHeS)` 38(4):2516-2535 (2022)、`Distributed Motion Coordination for Multirobot Systems Under LTL Specifications` 38(2):1047-1062 (2022)、`Distributed Multirobot Task Assignment via Consensus ADMM` 39(3):1781-1800 (2023)、`Resilient Consensus in Robot Swarms With Periodic Motion and Intermittent Communication` 38(1):110-125 (2022)、`Distributed Attack-Robust Submodular Maximization for Multirobot Planning` 38(5):3097-3112 (2022)、`Receding Horizon Re-Ordering of Multi-Agent Execution Schedules` 40:1356-1372 (2024)、`db-ECBS: Interaction-Aware Multirobot Kinodynamic Motion Planning` 42:244-260 (2026)、`From Ambiguous Language to Verifiable Plans` 42:3429-3448 (2026)、`Formal Specification and Control Synthesis of Autonomous Robots Using Rulebooks` 42:1330-1350 (2026)、`Line Coverage With Multiple Robots: Algorithms and Experiments` 40:1664-1683 (2024)、`Generalized Assignment for Multirobot Systems via Distributed Branch-and-Price` 38(3):1990-2001 (2022)。
