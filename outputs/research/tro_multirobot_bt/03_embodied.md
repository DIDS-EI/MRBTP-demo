# 第 4 册 · 应用域专项：与 MRBTP 直接竞争 / 最该引用的 T-RO 论文、真机落地清单、逐篇三档判定

> 调研日期：2026-11-10｜主题：IEEE Transactions on Robotics (T-RO) 上的多机器人行为树 / 多机器人行为规划
> 用户论文：*MRBTP: Efficient Multi-Robot Behavior Tree Planning and Collaboration*（AAAI 2025 Oral, arXiv:2502.18072），拟扩刊投 T-RO
> 本册是最详细的一册：直接竞品辨析、逐篇维度速查表、真机清单、三档判定、数值走读、related work 可用结论。

---

## 0. 口径、核实方法与本册三条最重要发现

### 0.1 口径（严格遵守，逐条打标签）

| 标签 | 含义 | 本册条目数 |
|---|---|---|
| **[TRO]** | 正式发表在 **IEEE Transactions on Robotics** 正刊（有卷(期):页码） | 14 |
| **[TRO-EA]** | IEEE T-RO **Early Access**（尚未编入正式卷期，单独注明） | 2 |
| **[RAL]** | **IEEE Robotics and Automation Letters**，**不是 T-RO** | 4 |
| **[OTHER]** | ICRA / IROS / IJCAI / AAAI / CASE / TASE / Autonomous Robots / Robotics and Autonomous Systems / IEEE Trans. Cybernetics / arXiv 等 | 12 |

**常见误标（本册已逐条纠正，见 §8）**：把 RA-L、ICRA、IROS、TASE、IEEE Trans. Cybernetics 说成 T-RO。特别提醒三条极易被误当成 T-RO 的论文：
- *Communicating Intent as Behaviour Trees for Decentralised Multi-Robot Coordination* → **ICRA 2024 [OTHER]**（UTS OPUS 与 IEEE Xplore 一手题录均写明 ICRA，pp. 7215-7221）。它与 MRBTP 的「意图共享 + BT + 多机器人」最像，但**不是 T-RO**。
- *LLM-as-BT-Planner* → **ICRA 2025 [OTHER]**（pp. 1233-1239），不是 RA-L 也不是 T-RO。
- *IKT-BT* → **IEEE Transactions on Cybernetics 55(6), 2025 [OTHER]**，不是 T-RO（是 KT-BT 的后续）。

### 0.2 核实方法

- 卷期页一律回源到出版社 / 机构仓储 / 权威书目库：ACM Digital Library、IEEE Xplore、dblp、KTH DiVA、TU Delft Pure、UQ eSpace、NSF PAR、VTechWorks、重庆大学图书馆 EI/SCOPUS 题录、A\*STAR OAR、arXiv 作者自存档 HTML/PDF。
- 用户点名要求「卷期页必须一手核实，不能照抄给定数字」，结果见 §0.3。
- 核实状态三级：**一手核实**（上述权威题录或一手 PDF/HTML 全文）／**二手题录**（聚合站、Google Scholar、SciRate、机构列表页）／**待核实**（只见预印本、卷期页缺失、或仅见摘要）。
- 除 §5 明确标注的两份 arXiv HTML 全文表格外，**本册所有条目均为「仅核到题录 + 摘要，未读全文 PDF」**，相关不足在 §8 逐条列出。
- 2025–2026 预印本统一标「待核实」并注明版本漂移；精确数字凡无法从一手表格确认者，一律写「二手解析 / 估算 / 待核实」。

### 0.3 四条必核条目的卷期页一手核实结果（与用户给定数字对照）

| 用户给定 | 一手核实结果 | 一手证据 | 与给定是否一致 |
|---|---|---|---|
| Colledanchise & Ögren 2017 T-RO 33(2) | **33(2):372-389**, Apr. 2017, DOI 10.1109/TRO.2016.2633567, M. Colledanchise & P. Ögren | ACM DL、KTH DiVA（`diva-202922`）、Mendeley、dblp | 一致（用户未给页码；**页码为 372-389，注意不是 372-383**） |
| Handling Concurrency in BT (T-RO 38(4):2557-2576, 2022) | **38(4):2557-2576**, 2022, DOI 10.1109/TRO.2021.3125863, M. Colledanchise & L. Natale | dblp（`journals/trob/ColledanchiseN22`）、dblp1.uni-trier、ACM/IEEE 引用列表 | **完全一致** |
| KT-BT (T-RO 39(5):4114-4130, 2023) | **39(5):4114-4130**, Oct. 2023, DOI 10.1109/TRO.2023.3290449, S. S. O. Venkata & R. Parasuraman & R. Pidaparti | ACM DL（Published 01 October 2023）、IEEE Xplore（doc 10183654）、HeRoLab 论文页、KTBT-Release GitHub 引用 | **完全一致** |
| Pezzato et al. T-RO 39(2):1050-1069 (2023) | **39(2):1050-1069**, Apr. 2023, DOI 10.1109/TRO.2022.3226144, C. Pezzato & C. H. Corbato & S. Bonhof & M. Wisse | TU Delft Pure（Pages 1050-1069, Vol 39, No 2）、ACM DL、IEEE Xplore、TBU 图书馆题录 | **完全一致** |

**已纠正的一处错标**：HeRoLab 作者主页给出的 KT-BT BibTeX 把卷号写成 `volume = {30}`（`herolab.org/?p=1289`），与 ACM DL / IEEE Xplore / dblp / GitHub 引用中的 **39(5)** 冲突。以出版社一手题录为准，判定为作者主页 BibTeX 笔误，本册采用 39(5):4114-4130。

### 0.4 本册三条最重要发现（详见 §1–§4）

1. **到 2026-11，T-RO 上不存在「多机器人 BT 规划 + 形式化完备性 + 物理多机闭环 + 受控统计」四者同时成立的论文**（证据矩阵见 §4.3）；T-RO 上的多机 BT 论文（KT-BT）是纯仿真且作者明写因 ROS/BT 工具链限制把真机列为 future work，而 MRBTP 自身虽占「BT 规划 + sound/complete + 受控统计」三项，真机仍是 future work 且发表于 AAAI 而非 T-RO。
2. **与 MRBTP「意图共享」最直接对位的 T-RO 论文是 KT-BT（T-RO 39(5), 2023）**，但两者机制不同：KT-BT 传「知识子树（stringBT）」并研究知识同质性，MRBTP 传「当前动作及其效果」以避免冗余执行；而题名最像的 *Communicating Intent as Behaviour Trees* 其实是 **ICRA 2024**，不是 T-RO。
3. **T-RO 上真正有物理多机闭环的论文几乎都不用 BT**：PushingBots（T-RO 42, 2025/26）、R-FAC（T-RO 41, 2025）、Cooperative Geometry-Aware（T-RO Early Access 2026）等用组合优化 / MARL / 分布式优化，且「形式化完备性」与「BT」不能同时满足；BT 类 T-RO 论文的真机实验（Handling Concurrency、Pezzato）都是**单机**平台。

---

## 1. 直接竞品 / 最该引用清单（逐篇重叠点与差异点）

比较维度统一为：**① 跨树规划 ② 异质动作空间 ③ 共享意图 ④ 容错接管 ⑤ 完备性证明 ⑥ 仿真 vs 真机**。
「重叠等级」按与 MRBTP 核心（跨树扩展 + 意图共享 + LLM 子树 + sound/complete + 多机仿真）的接近程度给高／中／低。

### 1.1 四条必核条目（经典 T-RO BT 谱系）

**L01 — Colledanchise & Ögren 2017（T-RO 33(2):372-389）[TRO]｜重叠：低（理论地基）**
- 贡献：用混合动力系统（HDS）状态空间形式化 BT，证明 BT 组合保持模块化与关键系统性质，并把 BT 统一为顺序行为组合、包容式体系结构与决策树的推广。
- ① 跨树规划：无（讨论「把两棵 BT 组合成一棵更大 BT」，是**结构组合**，非多机器人跨树 precondition 扩展）。② 异质动作空间：无（单机抽象）。③ 共享意图：无。④ 容错接管：仅以 fallback 语义隐含。⑤ 完备性：有「组合保持性质」的分析，但**不是规划算法的 sound/complete**。⑥ 纯理论 + 若干机器人控制示例，无真机、无统计。
- 与 MRBTP 关系：**MRBTP 的状态空间形式化（BT 三元组 T=⟨f, Δt, r⟩、有限时间成功 FTS）直接承自这一支**（MRBTP arXiv 正文与 BT Expansion 均引用此文）。投稿 related work 必须引，但要点明它只覆盖单机，MRBTP 把它扩到「Multi-BT System」。

**L02 — Handling Concurrency in Behavior Trees（T-RO 38(4):2557-2576, 2022）[TRO]｜重叠：中（并发/同步，但单机）**
- 贡献：提出 Concurrent Behavior Trees（CBT），新增两类 decorator——ProgressSynchronization（δP，绝对/相对 barrier）与 ResourceSynchronization（δR，动态优先级互斥），解决 Parallel 节点的竞争、死锁、资源冲突；定义 progress synchronization distance π 与 predictability distance P。
- ① 无跨树规划。② 无（单机器人上多个并发行为分支）。③ 有「分支间进度/资源信息共享」，但**是同一机器人进程间同步，不是机器人间意图广播**。④ 有（互斥 + aging 优先级避免饥饿，可视为动作级容错）。⑤ 有 barrier/互斥的正确性证明与 O(N) tick 开销分析，**非规划完备性**。⑥ **真机 + 统计**：数值实验每个配置跑 10000 次并给 boxplot；iCub 人形机器人与 Panda 机械臂真机实验（展示适用性，未见受控统计）。
- **关键辨析（不要凭题名推断）**：arXiv 全文（2110.11813）与二手解析均表明这是「单机上多行为并发」，作者把「扩展到网络分布式资源下的多机器人协调」列为 **future work**。因此它**不能**算作多机器人协同、也不能支撑「T-RO 已有多机 BT 真机闭环」。与 MRBTP 的「并行执行 + 避免冗余」有概念呼应，但层级完全不同。

**L03 — KT-BT（T-RO 39(5):4114-4130, 2023）[TRO]｜重叠：高（最该引用、最直接对位）**
- 贡献：query-response-update 机制 + `stringBT` 语法，agent 广播对未知条件的查询、以 condition-action-control 子流回传知识，实现在线 BT 的知识/行为子树共享；理论上研究「全群高知识同质性」，并在 Unity 3D 多机器人 search-and-rescue 仿真中验证。
- ① 跨树规划：**无**（传的是已学得的知识子树，不是从团队目标反向扩展各机器人 BT 的 precondition）。② 异质动作空间：**有**（机器人按知识库分为 I/M/R/G/Y/B 六类，正是异构能力）。③ 共享意图：**有且是核心**（广播查询/响应；通信范围与查询丢失被显式建模，见 §5）。④ 容错接管：部分（知识缺失时求助），但无动作级 backup 结构。⑤ 形式化：有知识同质性的定理与证明（Theorem 2 等），**但不是规划问题的 sound/complete**。⑥ **纯仿真 + 强统计**（40 台、20 trials、50000 iterations、多组对照 BL1/BL2/KT-BT）。
- **一手证据（决定性）**：作者 arXiv HTML（2209.02886）在 §V-F 明确写「本文选择仿真验证，因为多数真实机器人用 ROS，而现有 BT 工具（Groot / BehaviorTree.CPP）只支持预编译 BT 结构，无法在 BT 运行控制机器人时动态更新/重编译」，并把「在 swarm robotics test bed 上实现」列为 future work。这是「T-RO 上的多机 BT 工作缺少物理闭环」最直接的一手证据。
- 与 MRBTP 差异：KT-BT 共享**知识/子树**、目标是知识同质化与群体性能；MRBTP 共享**当前动作及其预期效果**、目标是避免同构机器人冗余执行与实现跨树协作，并提供 sound/complete。两者应在 related work 里并列且明确区分「共享什么、为什么共享」。

**L04 — Pezzato et al. Active Inference + BT（T-RO 39(2):1050-1069, 2023）[TRO]｜重叠：中（反应式执行 + 收敛性，但单机）**
- 贡献：把任务表述为自由能最小化，BT 叶子节点改为「期望达到的状态」而非「要执行的动作」，由主动推理在线选动作；给出**收敛性证明与鲁棒性分析**，在仿真与真实零售环境的两类移动操作臂上验证，节点数显著少于手写 BT。
- ① 无跨树。② 无（两类不同移动操作臂「performing similar tasks」，是**在两台不同单机平台上分别验证同一方法**，不是多机协同；不要因「two different mobile manipulators」误判为多机器人）。③ 无。④ 有（在线重决策、对意外 contingencies 鲁棒、respecting safety constraints）。⑤ **有收敛性证明**（BT 类 T-RO 论文中最接近「形式化保证」的一条，但对象是单机自由能收敛，不是多机规划完备性）。⑥ 真机（零售环境）+ 仿真，但公开摘要只给「a fraction of the hand-coded nodes」，**无精确统计数字（待核实）**。
- 与 MRBTP 差异：都是「离线规划 BT + 在线反应式执行」，但 MRBTP 是符号 STRIPS 规划 + 多机协作，Pezzato 是概率生成模型 + 单机在线决策；可作为「反应式/容错执行层」的对照锚点。

### 1.2 T-RO 2024–2026 上最相关的多机器人任务规划 / 协同执行 / 失败恢复论文

**L11 — Simultaneous Task Allocation and Planning for Multirobots under Hierarchical Temporal Logic Specifications（T-RO 41:5040-5059, 2025）[TRO]｜重叠：高（形式化完备性 + 多机符号规划）**
- Luo & Liu（CMU）。提出 H-LTL_f（层次化有限迹 LTL），证明比 flat LTL_f 更强表达力，做 user study；搜索式方法同时完成任务分配与规划，把搜索空间近似成松耦合子空间，用自动机分解切换，多个 heuristic 加速；**理论分析（mild assumptions 下）覆盖 completeness 与 optimality**；在多个仿真器的 service tasks 上对比现有方法，改善规划时间且解质量相当。
- ① 无 BT/跨树（用自动机与子空间）。② 有（多机器人能力不同、任务可跨机分配）。③ 无意图广播。④ 无显式失败接管。⑤ **有 completeness + optimality**（本册 T-RO 里最硬的形式化规划保证之一）。⑥ **纯仿真**（办公网格 / AI2THOR，示例命令 `--num_robots=6`），有定量对照。
- 与 MRBTP 关系：这是「多机符号任务规划 + 形式化保证」在 T-RO 上的**主要竞争参照**，但不用 BT、不共享意图、无跨树、无真机。扩刊时最该用来论证「T-RO 已有 formu-guaranteed 多机规划，但 BT 化 + 意图共享 + 跨树协作仍是空白」。

**L13 — Heterogeneous Multirobot Task Allocation for Long-Endurance Missions（T-RO 41:6494-6513, 2025）[TRO]｜重叠：中（异质 + 在线重规划 + 失败恢复）**
- Calvo & Capitán。MILP 最优建模 + 启发式求解（VNS/ILS/SA 类），支持充电、任务切分/接力、 coalition 同步执行；证明 NP-hard；集成到能对意外事件在线修复/重算计划的 mission planning & execution 架构；与精确最优解（小规模）及多种变体做对照。
- ① 无 BT。② **有**（异质 UAV/地面机器人能力）。③ 无广播意图。④ **有**（replanning / plan repair 应对 delay 与 failure，本册「失败恢复」最典型的 T-RO 论文）。⑤ MILP 最优性 + NP-hard 证明（**是优化最优性，不是 BT 规划 sound/complete**）。⑥ 一手摘要写「realistic use case for inspection with aerial robots」，arXiv HTML（2411.02062v2）以数值算例为主，**未见明确物理真机实验（真机：待核实）**。
- 与 MRBTP：都处理异质动作与协同执行，但机制是集中式优化 + 在线重规划，而非 BT 反应式执行与意图共享；可作为「reactive replanning vs BT fallback」的对照。

**L12 — R-FAC（T-RO 41:3385-3401, 2025）[TRO]｜重叠：中（韧性 / 个体失效 + 真机）**
- Guo, Kang, Yau, Chew, Rus。R-MuRES 问题下把个体失效概率纳入训练；R-FAC 构造中心价值函数并满足 IGM，V2DN 用 log-sum-exp 支持可变机器人数量；在两个 MuRES 测试环境与 SOTA / vanilla VDN 对比，**真机多机器人系统（自建室内环境）作为 proof of concept**。
- ① 无 BT。② 有（团队构成可变）。③ 无。④ **有（核心：个体 malfunction/withdrawal 下的韧性）**。⑤ 有理论分析（最小均方 TD 误差、IGM 一致性），非规划完备性。⑥ 仿真有 Table I–V 对照；**真机为 proof of concept，未见受控统计（判定为半落地）**。

**L14 — PushingBots（T-RO 42:579-599, 2025/2026）[TRO]｜重叠：中（完备性 + 物理多机闭环，但非 BT）**
- Tang, Zhang, Guo（北京大学）。组合混合优化：子任务分解/排序/滚动分配、keyframe 引导的混合搜索、混合控制；diffusion 加速器预测关键帧；**"The framework is complete under mild assumptions"**；在仿真与 **hardware experiments** 下按不同机器人台数、异质机器人、平面装配、6D 推挤验证。
- ① 无 BT（但「子任务分配给机器人子群」与 MRBTP 跨树 precondition 分配有概念呼应）。② 有（异质机器人泛化）。③ 无。④ 部分（在线任务协调、不确定性下的代价/时长）。⑤ **有完备性（mild assumptions）**。⑥ **真机 + 仿真**；对照统计细节仅核到摘要（"validated extensively ... benchmark comparisons" 系同类另一篇措辞），**具体数值待核实**。
- **注意跨年编卷**：IEEE Xplore staging 给 Vol 42, pp. 579-599, Date of Publication 24 Dec 2025, DOI 10.1109/TRO.2025.3647767；OpenAIRE 把正式文章归到 2026、预印本 arXiv:2511.15995（待核实）。卷 42 对应 2026 卷，属 Early Access 后编卷，引用时建议注明「T-RO vol.42, 2026（2025-12 在线）」。

**L15 — Cooperative Geometry-Aware Collision Avoidance for Heterogeneous Robots（T-RO Early Access, pp.1-20, 09 Oct 2026）[TRO-EA]｜重叠：低（分布式协同 + 收敛保证，非高层符号）**
- Wu, Fu, Hao, Liu。几何感知碰撞约束 + ADMM 分布式规划，收敛解满足原全局问题的 KKT 条件；仿真、hardware experiments、benchmark comparisons。有收敛/最优性保证与真机，但属**运动规划层**，不是高层符号任务规划，不用 BT。台数与对照统计数值待核实。

**L16 — Lazy-DaSH（T-RO 2026）[TRO]｜重叠：中（大规模多机 TAMP，卷期页待核实）**
- Lee, Motes, Ngui, Morales, Amato。层次化：高层任务规划识别所需规划空间、运动可行性惰性校验；相对 DaSH「scales to more than twice as many robots and objects、超过一个数量级的规划加速」（**二手题录数字，待核实**）。Google Scholar 给 2026/7/17、IEEE T-RO，但**卷(期):页码未一手核实**，标待核实。非 BT、无意图共享。

**L05 — Energy-aware, collision-free information gathering for heterogeneous robot teams（T-RO 39(4):2585-2602, 2023）[TRO]｜重叠：低（真机多机 + 有保证，但信息收集层）**
- Cai, Schlotfeldt, Khosoussi, Atanasov, Pappas, How。次模最大化 + CBF 安全，分布式局部搜索带 worst-case 性能保证；**extensive simulations, hardware-in-the-loop tests, and hardware experiments**（一手摘要），优于 coordinate-descent 类算法。真机多机 + 受控对照，但非 BT/符号任务规划。

**L06 — Long-Horizon Multi-Robot Rearrangement Planning for Construction Assembly（T-RO 39(1), 2023）[TRO]｜重叠：低（多机 TAMP + 真机演示）**
- Orthey, Driess, Toussaint, Oguz, Hartmann。大型异质团队长视距 TAMP，迭代求解子问题并行化；「demonstrate the execution of the computed plans on **two robot arms** to showcase the feasibility in the real world」。真机但**是可行性演示、无受控统计**；卷 39(1) 一手核实，**页码待核实**。

**L07 — Layered control for cooperative locomotion of two quadrupedal robots（T-RO, 2023, Early Access / issue 99）[TRO]｜重叠：低（控制层，仅作真机对照）**
- Kim, Fawcett, Kamidi, Ames, Akbari Hamed。集中式与分布式 MPC，两台 A1 四足机器人真机、可变地形/扰动/不同载荷；分布式 MPC 性能接近集中式而计算时间显著减少（有对照但**仅核到摘要**）。**不是高层任务规划**，列出仅为说明「T-RO 真机多机论文多在控制层」。

**L08 — Neurosymbolic Motion and Task Planning for LTL Tasks（T-RO 40:2749-2768, 2024）[TRO]｜重叠：低（单机 + 强正确性保证）**
- Sun & Shoukry。formal NN training 让 NN planner 继承符号模型的可解释性与正确性保证，对未见任务泛化；仿真 + **actual robotic vehicle**。单机、非 BT、非多机；可作「形式化正确性保证」的旁证。

**L09 — Task and Motion Planning for Execution in the Real / TAMPER（T-RO 40:3356-3371, 2024）[TRO]｜重叠：低（真机 + 40 次试验，但单机）**
- Pan, Shome, Kavraki。允许规划期无法完全 ground 的动作，执行期用闭环行为补齐，失败反馈为约束重规划；**Forty real-robot trials** 并与 SOTA 对照（一手摘要，NSF PAR 给卷 40:3356-3371；Kavraki Lab 页面写 pp.1-16 是 Early Access 版）。获 2024 T-RO King-Sun Fu 最佳论文奖荣誉提名。**单机 TAMP**，是「T-RO 真机 + 受控统计」的标杆，但不是多机、不用 BT。

**L10 — Exploiting Information Theory for Intuitive Robot Programming（T-RO 41:1245-1262, 2025）[TRO]｜重叠：低（BT 生成 + 真人演示）**
- Merlo, Lagomarsino, Lamon, Ajoudani。从单段 RGB 人手演示视频用信息论分割任务、生成 BT；发布 HANDSOME 数据集。**有真人演示，不是真机多机**（§3.3 辨析）。BT 生成方向、单机/双臂。

### 1.3 非 T-RO 但必须放进 related work 的对位论文

- **L20 Communicating Intent as Behaviour Trees（ICRA 2024）[OTHER]｜重叠：高（意图共享）**：把每台机器人的 intent 表达成条件于「争用点」的自适应策略，用代数逻辑化简压成 BT 作为 intent message，嵌入 Dec-MCTS，多机器人 orienteering 上改善收敛与协调、降低通信。**与 MRBTP 意图共享最像，但机制（Dec-MCTS + 争用点协商）与载体（ICRA）都不同**；且是仿真、无 sound/complete。
- **L21 Behavior Tree Capabilities for Dynamic MRTA（ICRA 2024）[OTHER]｜重叠：中（异质 + BT + 任务分配）**：ros_bt_py + 运行时拍卖，按 capability 把 BT 任务动态分配给「最有能力」的机器人；3 台异构机器人（Husky/Spot）仿真 find-and-decontaminate，指标为利用率与总体任务时间。异质动作空间处理与 MRBTP 呼应，但无规划完备性、无真机。
- **L22 LLM-as-BT-Planner（ICRA 2025）[OTHER]｜重叠：中（LLM 生成 BT）**：四种 in-context learning + 微调小模型生成装配 BT，仿真与 real-world 装配提升成功率。**单机装配**，与 MRBTP「LLM 子树预规划」是同类思路但无形式化保证。
- **L17 MRBTP 自身（AAAI 2025）[OTHER]**：本册的参照原点；sound/complete、跨树扩展、意图共享、LLM 子树；MiniGrid 4–8 robots 与 VirtualHome 2–4 robots，**纯仿真，真机列为 future work**（一手 arXiv HTML Conclusion 确认）。
- **L18 BT Expansion（AAAI 2021）[OTHER]**：单机 BT 规划的 sound/complete 奠基，MRBTP 的基线（用户 Table 1 里把 BT-Expansion 直接适配到多机做 baseline）。
- **L19 OBTEA / Integrating Intent Understanding（IJCAI 2024）[OTHER]**：LLM 理解意图 → 一阶逻辑 WFF → 最优 BT 扩展（OBTEA），MRBTP 同组前作，是「LLM + BT 规划」的近亲。

---

## 2. 逐篇维度速查表（本册核心）

> 列：论文简称｜年份｜venue/[TRO]标签｜是否用 BT｜机器人台数｜是否异质｜形式化保证｜通信模型｜执行层｜有无受控统计｜重叠等级｜证据 URL
> 「台数」中「单机」「2 平台(分别验证)」表示该论文不是多机协同；「待核实」表示仅核到摘要未见台数。
> 形式化保证栏区分：sound/complete（规划完备性）／收敛·正确性／最优性·KKT／知识同质性／无。

| 简称 | 年份 | venue / 标签 | BT | 台数 | 异质 | 形式化保证 | 通信模型 | 执行层 | 受控统计 | 重叠 | 证据 URL |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Colledanchise&Ögren 2017 | 2017 | T-RO 33(2):372-389 **[TRO]** | 是 | 单机 | 否 | 组合保持性质（非完备性） | 无 | 纯符号/示例 | 无 | 低 | https://dl.acm.org/doi/abs/10.1109/TRO.2016.2633567 |
| Handling Concurrency (CBT) | 2022 | T-RO 38(4):2557-2576 **[TRO]** | 是 | 单机(多并发分支) | 否 | barrier/互斥正确性、O(N)开销 | 进程内进度/资源同步 | 数值10000次 + iCub/Panda 真机 | **有(数值)** | 中 | https://dblp.org/rec/journals/trob/ColledanchiseN22 |
| KT-BT | 2023 | T-RO 39(5):4114-4130 **[TRO]** | 是 | 40(仿真) | **是** | 知识同质性定理 | **广播 query/response、通信范围有代价** | **纯仿真**(Unity SAR) | **有(20 trials×多组)** | **高** | https://dl.acm.org/doi/10.1109/TRO.2023.3290449 |
| Pezzato Active Inference+BT | 2023 | T-RO 39(2):1050-1069 **[TRO]** | 是 | 2 平台(分别验证) | 否 | **收敛性证明 + 鲁棒性分析** | 无(单机在线推理) | 仿真 + 真实零售环境真机 | 待核实 | 中 | https://research.tudelft.nl/en/publications/active-inference-and-behavior-trees-for-reactive-action-planning-/ |
| Energy-aware Info Gathering | 2023 | T-RO 39(4):2585-2602 **[TRO]** | 否 | 多机(台数待核实) | **是** | worst-case 性能 + CBF 安全 | 分布式局部搜索 | 仿真 + HIL + **真机** | **有** | 低 | https://espace.library.uq.edu.au/view/UQ:8c19c84 |
| Long-Horizon Rearrangement | 2023 | T-RO 39(1) **[TRO]** | 否 | 大规模异质团队(仿真) + 2 臂真机 | **是** | 无(规划可行性) | 集中式时空规划 | 仿真 + **2 机械臂真机演示** | 无 | 低 | https://spacefrontiers.org/r/10.48550/arxiv.2106.02489 |
| Layered Control 2 Quadrupeds | 2023 | T-RO Early Access(issue 99) **[TRO-EA]** | 否 | 2 台 A1 | 否(不同载荷) | 分布式 MPC 一致性 | 一步通信延迟 + agreement | **真机**(Variable terrain) | **有**(仅摘要) | 低 | https://vtechworks.lib.vt.edu/items/ea0aede6-828e-4566-8857-897cf7b03356/full |
| Neurosymbolic LTL Planning | 2024 | T-RO 40:2749-2768 **[TRO]** | 否 | 单机 | 否 | **正确性保证(formal NN training)** | 无 | 仿真 + 实际机器人车辆 | 待核实 | 低 | https://dl.acm.org/doi/10.1109/TRO.2024.3392079 |
| TAMPER | 2024 | T-RO 40:3356-3371 **[TRO]** | 否 | 单机 | 否 | 无(闭环反馈重规划) | 无 | **40 次真机试验** | **有** | 低 | https://par.nsf.gov/biblio/10587461 |
| Exploiting Info Theory (HANDSOME) | 2025 | T-RO 41:1245-1262 **[TRO]** | 是 | 单机/双臂 | 否 | 无 | 无 | 真人 RGB 演示 → BT(无多机真机) | 待核实 | 低 | https://doi.org/10.1109/TRO.2025.3530267 |
| Simultaneous TAP (H-LTL_f) | 2025 | T-RO 41:5040-5059 **[TRO]** | 否 | 多机(示例 6) | **是** | **completeness + optimality(mild assum.)** | 无(集中式子空间搜索) | 纯仿真(办公网格/AI2THOR) | **有** | **高** | https://lib.cqu.edu.cn/articlesearch/web_searchingDetail?id=2031608270315 |
| R-FAC / V2DN | 2025 | T-RO 41:3385-3401 **[TRO]** | 否 | 可变 N（台数待核实） | **是** | IGM 一致性、最小均方 TD 误差 | CTDE、局部观测 | 仿真 Table I–V + **真机 PoC** | **有(仿真)** | 中 | https://oar.a-star.edu.sg/storage/o/ozwd2yo250/guoh-r-fac-preprint.pdf |
| Heterogeneous MRTA Long-Endurance | 2025 | T-RO 41:6494-6513 **[TRO]** | 否 | 异质机队(台数待核实) | **是** | MILP 最优性、NP-hard | 集中式 + 在线重规划 | 数值算例/仿真(真机待核实) | **有** | 中 | https://ieeexplore.ieee.org/document/11219201/keywords |
| PushingBots | 2025/26 | T-RO 42:579-599 **[TRO]** | 否 | 不同台数(待核实) | **是** | **complete under mild assumptions** | 滚动任务分配 | 仿真 + **hardware experiments** | 待核实 | 中 | https://xplorestaging.ieee.org/document/11314780/references |
| Coop. Geometry-Aware CA | 2026 | T-RO **Early Access** pp.1-20 **[TRO-EA]** | 否 | 异质(台数待核实) | **是** | **KKT / 收敛到全局问题驻点** | ADMM 分布式、局部 | 仿真 + **hardware experiments** + benchmark | **有**(仅摘要) | 低 | https://xplorestaging.ieee.org/document/11731809/keywords |
| Lazy-DaSH | 2026 | T-RO（卷期页待核实）**[TRO]** | 否 | >2× DaSH 台数(二手,待核实) | 待核实 | 无(惰性可行性校验) | 集中式超图 | 仿真为主(真机待核实) | **有**(二手题录) | 中 | https://scholar.google.sk/citations?view_op=view_citation&citation_for_view=O_Zne90AAAAJ:0EnyYjriUFMC |
| MRBTP | 2025 | AAAI-25, pp.14548-14557 **[OTHER]** | **是** | 4–8(MiniGrid)/2–4(VirtualHome) | **是** | **soundness + completeness (+FTS)** | **广播意图 + 意图队列，通信量计入指标** | **纯仿真**(真机 future work) | **有(500 trials)** | 原点 | https://arxiv.org/html/2502.18072v1 |
| BT Expansion | 2021 | AAAI-21 **[OTHER]** | 是 | 单机 | 否 | **sound + complete** | 无 | 仿真机械臂 + 1000 例/组 | **有** | 中(基线) | https://cdn.aaai.org/ojs/16755/16755-13-20249-1-2-20210518.pdf |
| OBTEA (Intent Understanding) | 2024 | IJCAI-24, pp.6832-6840 **[OTHER]** | 是 | 单机(café) | 否 | 最优 BT(最小代价) | 无 | 仿真 + café 场景 | **有**(仅核到摘要) | 中 | https://ijcai.org/proceedings/2024/755 |
| Communicating Intent as BT | 2024 | **ICRA 2024**, pp.7215-7221 **[OTHER]** | 是 | 多机(台数待核实) | 否 | 无 | **BT 编码 intent + 争用点协商，通信有代价** | 纯仿真(orienteering) | **有**(仅核到摘要) | **高** | http://opus.lib.uts.edu.au/handle/10453/181321 |
| BT Capabilities for Dynamic MRTA | 2024 | **ICRA 2024** **[OTHER]** | 是 | 3(仿真,Husky/Spot) | **是** | 无(效用/前置条件) | 运行时拍卖、去中心化 | 纯仿真(find-and-decontaminate) | **有**(利用率/时间) | 中 | https://arxivlens.com/paperview/details/behavior-tree-capabilities-for-dynamic-multi-robot-task-allocation-with-heterogeneous-robot-teams-5181-1358944 |
| LLM-as-BT-Planner | 2025 | **ICRA 2025**, pp.1233-1239 **[OTHER]** | 是 | 单机装配 | 否 | 无 | 无 | 仿真 + real-world 装配 | **有**(成功率,仅摘要) | 中 | https://ieeexplore.ieee.org/document/11128454/keywords |
| Multimodal Long-Horizon (PDDL+BT) | 2025 | **IROS 2025** **[OTHER]** | 是 | 单机 | 否 | 无 | 无 | 真实长视距操作，平均 SR >80%(摘要) | 待核实 | 低 | https://research.polyu.edu.hk/en/publications/multimodal-autonomous-robotic-long-horizon-task-planning-via-embo/ |
| IKT-BT (Eavesdropping) | 2025 | IEEE Trans. Cybernetics 55(6) **[OTHER]** | 是 | 多机(台数待核实) | 待核实 | 待核实 | **通信窃听(间接知识转移)** | 待核实 | 待核实 | 中 | https://xplorestaging.ieee.org/author/37294019300 |
| Continuous Execution (LTL^ψ) | 2024 | arXiv:2406.18019（**under review T-RO**）**[OTHER]** | 否 | 异质多机(台数待核实) | **是** | **correct-by-construction** | 同步策略 | **physical multi-robot system**(演示) | 待核实 | 中 | https://www.arxiv.org/abs/2406.18019 |
| Dispersive Tree Agreements (WarpWeaver) | 2026 | arXiv:2610.31540（**submitted to T-RO**）**[OTHER]** | **否(是搜索树,非 BT)** | 6(真机 onboard) | 否 | near-optimality certified at quiescence | 分散式 column generation 协商 | 仿真 + **6 机器人硬件** | **有**(7 tables,预印本) | 低 | https://export.arxiv.org/abs/2610.31540 |
| On the Implementation of BT | 2021 | RA-L 6(3):5929-5936 **[RAL]** | 是 | 单机 | 否 | 无 | 无 | 工程实现 | 无 | 低 | https://dblp.org/pid/139/3426.html |
| Learning Linear Temporal Properties | 2023 | RA-L 8(5):2930-2937 **[RAL]** | 是 | 单机 | 否 | LTL 性质学习 | 无 | 机器人系统 | 待核实 | 低 | https://dblp.org/pid/139/3426.html |
| NL2HLTL2Plan | 2025 | RA-L **[RAL]**（卷期页待核实） | 否 | 多机 | **是** | H-LTL 语义 | 无 | 仿真(LLM→规划) | **有**(二手题录) | 中 | http://icontrol.ri.cmu.edu/research/hierarchical_specifications.html |
| Decomposition-based Hierarchical TAP | 2024 | RA-L **[RAL]**（卷期页待核实） | 否 | 多机 | **是** | 完备性/最优性(待核实) | 无 | 仿真 | **有**(二手题录) | 中 | https://xushengluo92.github.io |
| Iovino BT Survey | 2022 | Robotics and Autonomous Systems 154:104096 **[OTHER]** | 是(综述) | — | — | — | — | 综述 | 无 | 低(背景) | https://dblp.org/rec/journals/ras/IovinoSSOS22 |
| Synthesis of Correct-by-Construction BT | 2017 | IROS 2017, pp.6039-6046 **[OTHER]** | 是 | 单机(对抗环境) | 否 | **LTL 保证、多项式时间综合** | 无 | 三个示例(无真机) | 无 | 中(理论) | http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:40301 |

---

## 3. 真机清单：T-RO 上有物理机器人实验的多机器人高层规划论文

### 3.1 主表（有物理机器人实验的 T-RO 论文，按「是否多机器人高层规划」分层）

| # | 论文 | 标签 | 机器人平台 | 台数 | 场景 | 是否有对照统计 | 层级 |
|---|---|---|---|---|---|---|---|
| 1 | Energy-aware, collision-free information gathering (2023) | **[TRO]** 39(4):2585-2602 | 异质传感器机器人团队（具体型号待核实） | 多机（台数待核实） | 信息收集/主动感知，权衡信息增益与能耗 | **有**（与 coordinate-descent 类对照；数值待核实） | 多机高层协调（信息收集层） |
| 2 | Long-Horizon Multi-Robot Rearrangement (2023) | **[TRO]** 39(1) | **two robot arms** | 2（真机）/ 大规模异质团队（仿真） | 建筑装配长视距重排 | **无**（"showcase the feasibility" 演示） | 多机 TAMP |
| 3 | Layered control for cooperative locomotion (2023) | **[TRO-EA]** | **两台 Unitree A1 四足** | 2 | 不同载荷、可变地形、扰动下协同运动 | **有**（集中式 vs 分布式 MPC，仅核到摘要） | **控制层（非高层规划，仅对照）** |
| 4 | R-FAC / V2DN (2025) | **[TRO]** 41:3385-3401 | real multi-robot system（型号待核实） | 可变（台数待核实） | 自建室内环境、移动目标搜索、个体退出 | 真机为 **proof of concept，无受控统计**；仿真有 Table I–V | 多机韧性搜索（MARL） |
| 5 | PushingBots (2025/26) | **[TRO]** 42:579-599 | 移动机器人机队（型号/台数待核实） | 按不同台数验证 | 协作推挤任意形状物体到目标位置 | 待核实（"validated extensively in simulations and hardware experiments"） | 多机组合混合优化 |
| 6 | Cooperative Geometry-Aware Collision Avoidance (2026) | **[TRO-EA]** | 异质机器人（型号/台数待核实） | 待核实 | 狭小共享空间协同避碰 | **有** benchmark comparisons（数值待核实） | 分布式运动规划（非高层符号） |
| 7 | Heterogeneous MRTA Long-Endurance (2025) | **[TRO]** 41:6494-6513 | 多 UAV 巡检用例（**真机待核实**） | 待核实 | 长航时巡检、充电/任务接力/在线修复 | **有**（启发式 vs 精确最优解） | 多机任务分配（**仿真/数值为主**） |
| 8 | Continuous Execution of High-Level Collaborative Tasks | **[OTHER]** arXiv:2406.18019，标 "Under review in IEEE T-RO" | physical multi-robot system（型号/台数待核实） | 待核实 | 异质团队协同任务、动作时长可变 | 待核实 | **多机 correct-by-construction（但未证实正式发表在 T-RO）** |

### 3.2 「真机但单机」的对照条目（**不得算作物理多机闭环**）

| 论文 | 标签 | 真机内容 | 为何不算多机 |
|---|---|---|---|
| Handling Concurrency in BT (2022) | **[TRO]** 38(4):2557-2576 | iCub 人形 + Panda 机械臂 | 两台**不同单机平台分别**验证单机并发 BT；作者把多机器人协调列为 future work |
| Pezzato Active Inference+BT (2023) | **[TRO]** 39(2):1050-1069 | 两类移动操作臂、仿真 + 真实零售环境 | 摘要为 "two different mobile manipulators performing similar tasks"，是跨平台复现，不是协同 |
| TAMPER (2024) | **[TRO]** 40:3356-3371 | **Forty real-robot trials** | 单机 TAMP；是「真机 + 受控统计」的标杆，但与多机无关 |
| Neurosymbolic LTL Planning (2024) | **[TRO]** 40:2749-2768 | an actual robotic vehicle | 单机 |
| Multimodal Long-Horizon (IROS 2025) | **[OTHER]** | 真实长视距操作 | 单机；有真人指令 |
| LLM-as-BT-Planner (ICRA 2025) | **[OTHER]** | real-world 装配 | 单机 |
| Exploiting Information Theory (2025) | **[TRO]** 41:1245-1262 | 无机器人真机闭环 | 只有**真人** RGB 演示视频 |
| Dispersive Tree Agreements (2026 预印本) | **[OTHER]** 待核实 | 6 机器人 onboard 硬件 | 预印本（submitted to T-RO），且用「搜索树」非 BT；真机数据标待核实 |

### 3.3 「有真人」≠「有真机」辨析

- **L10 Exploiting Information Theory（T-RO 2025）**：HANDSOME 数据集是**多真人受试者**的手部技能 RGB 演示，用于自动生成单机/双臂 BT；这里的「人」是演示者，不是被协调的机器人，绝不写入真机清单。
- **L23 Multimodal Long-Horizon（IROS 2025）**、**L22 LLM-as-BT-Planner**：出现「user instructions / human-in-the-loop」，属于人机交互中的真人指令，不等于多台物理机器人闭环。
- **L17 MRBTP** 的 VirtualHome 场景里有「humanoid robot / quadruped robot」，但均为**仿真智能体**；arXiv HTML Conclusion 明确写「the potential deployment of the algorithm on actual robotic systems will be explored」，是真机 future work。

### 3.4 真机清单结论

T-RO 上**有多机物理闭环**的论文集中在信息收集（L05）、TAMP 演示（L06）、韧性 MARL（L12）、组合推挤（L14）、分布式避碰（L15）与控制层（L07）；**没有一篇是「多机器人行为树规划」**。真机 BT 类 T-RO 论文（L02、L04）全部是单机。多数条目的**具体平台型号、台数、是否有受控统计仍待核实**（仅核到摘要），这是本册最大的证据缺口，投稿引用前建议逐篇回源 PDF 的实验章节。

---

## 4. 三档判定

判定标准（按用户定义）：
- **已做实** = 真机/物理闭环 **且** 受控统计；
- **半落地** = 仿真闭环 + 定量对照，**或** 真机但无统计；
- **仅概念/演示** = 无闭环 **或** 无定量。

### 4.1 已做实（真机/物理闭环 + 受控统计）

| 条目 | 判定依据 | 重要限定 |
|---|---|---|
| **L05 Energy-aware Info Gathering**（T-RO 2023） | hardware-in-the-loop + hardware experiments；extensive simulations 且与 coordinate-descent 类算法对照，有一手摘要的「better tradeoff」结论 | 多机、异质，**非 BT、非符号任务规划**；具体统计数值待核实 |
| **L09 TAMPER**（T-RO 2024） | Forty real-robot trials + 与 SOTA 对照（faster execution time / less actions / more success） | **单机** TAMP；作为「T-RO 真机统计」标杆，不计入多机 |
| **L07 Layered Control 2 Quadrupeds**（T-RO EA 2023） | 两台 A1 真机 + 数值仿真 + 集中式/分布式 MPC 对照 | **控制层**，非高层规划 |
| **L15 Cooperative Geometry-Aware CA**（T-RO EA 2026） | hardware experiments + benchmark comparisons，KKT 收敛保证 | 运动规划层、非 BT；Early Access 卷期页待核实 |
| **L14 PushingBots**（T-RO 42, 2025/26） | hardware experiments + 不同机器人台数/物体形状验证 + 「complete under mild assumptions」 | 非 BT；对照统计数值仅核到摘要，标待核实 |

> 说明：L14/L15 的「受控统计」仅由摘要措辞（"validated extensively" / "benchmark comparisons"）推断，未读全文表格，严格口径下应标 **「已做实（统计细节待核实）」**。R-FAC 的真机部分明确是 "as the proof of concept"，按用户定义归半落地。

### 4.2 半落地（仿真闭环 + 定量对照，或真机但无统计）

| 条目 | 判定依据 |
|---|---|
| **L03 KT-BT**（T-RO 2023） | 40 台仿真、20 trials、50000 iterations、BL1/BL2/KT-BT 三组对照；**作者一手明写真机因 ROS/BT 工具链限制列为 future work** |
| **L02 Handling Concurrency**（T-RO 2022） | 数值实验每配置 10000 次 + boxplot（有统计）；iCub/Panda 真机为「show applicability」无受控统计 |
| **L04 Pezzato**（T-RO 2023） | 真机 + 收敛性证明，但公开摘要只有「a fraction of the hand-coded nodes」，无精确统计数字 |
| **L11 Simultaneous TAP / H-LTL_f**（T-RO 2025） | 纯仿真 + 与现有方法的 planning time 定量对照 + completeness/optimality |
| **L13 Heterogeneous MRTA**（T-RO 2025） | 数值算例 + 启发式 vs 精确最优解对照（真机待核实） |
| **L12 R-FAC**（T-RO 2025） | 仿真 Table I–V 对照 + 真机 proof of concept（真机无统计） |
| **L08 Neurosymbolic LTL**（T-RO 2024） | 仿真 + 实际机器人车辆，正确性保证；未见受控统计数字 |
| **L16 Lazy-DaSH**（T-RO 2026） | 仿真 + 相对 DaSH 的定量加速（二手题录，待核实） |
| **L06 Long-Horizon Rearrangement**（T-RO 2023） | 两臂真机演示但无对照统计（用户定义「真机但无统计」→ 半落地） |
| **L17 MRBTP**（AAAI 2025，参照原点） | MiniGrid/VirtualHome 仿真闭环 + 500 trials 对照表；真机 future work |
| **L18 BT Expansion**（AAAI 2021） | 仿真机械臂 + 1000 例/组随机测试集对照 |
| **L20 Communicating Intent as BT**（ICRA 2024） | 仿真 orienteering + 与标准 Dec-MCTS 对照 |
| **L21 BT Capabilities**（ICRA 2024） | 3 台异构仿真 + 利用率/任务时间指标 |
| **L22 LLM-as-BT-Planner**（ICRA 2025） | 仿真 + 真机装配 + 成功率对照（仅核到摘要） |
| **L23 Multimodal Long-Horizon**（IROS 2025） | 真机长视距操作、平均 SR >80%（仅核到摘要） |
| **L19 OBTEA**（IJCAI 2024） | café 场景 + 相对 BT Expansion 的代价/条件节点 tick 对照（仅核到摘要） |
| **L26 Dispersive Tree Agreements**（arXiv 2610.31540） | 仿真 22%/37% 对照 + 6 机器人硬件；**2026 预印本，标待核实 + 版本漂移** |
| **L27/L28/L29/L30**（[RAL] 四条） | 工程/学习/LLM→规划，均为仿真或系统实现级定量 |

### 4.3 仅概念 / 演示（无闭环或无定量）

| 条目 | 判定依据 |
|---|---|
| **L01 Colledanchise & Ögren 2017**（T-RO） | 纯理论 + 若干示例，无仿真闭环、无定量对照（**理论奠基论文，此档仅按「无定量」机械归类，学术价值不应低估**） |
| **L10 Exploiting Information Theory**（T-RO 2025） | 从真人 RGB 演示生成 BT + 数据集；无多机物理闭环，定量指标待核实 |
| **L32 Synthesis of Correct-by-Construction BT**（IROS 2017） | LTL 综合 + 三个递增复杂度示例，无真机、无统计 |
| **L31 Iovino BT Survey**（RAS 2022） | 综述 |
| **L24 IKT-BT**（Trans. Cybernetics 2025） | 仅核到 IEEE Xplore 作者页摘要，实验/统计均待核实 |
| **L25 Continuous Execution of High-Level Collaborative Tasks**（arXiv 2406.18019） | 有 physical multi-robot system 演示，但**标 "Under review in IEEE T-RO"、无正式卷期页、统计待核实**；按预印本纪律降级 |
| **L27 On the Implementation of BT**（RA-L 2021） | 工程实现说明，无对照实验 |

### 4.4 特别回答：四者同时成立吗？

> **问题**：到 2026-11，T-RO 上是否存在「多机器人 BT 规划 + 形式化完备性 + 物理多机闭环 + 受控统计」四者同时成立的论文？

## **没有。**

**证据矩阵**（✓ 满足 / ✗ 不满足 / ？仅核到摘要待核实）：

| 候选（限 T-RO 正刊 / Early Access） | ① 多机 BT 规划 | ② 形式化完备性(sound/complete) | ③ 物理多机闭环 | ④ 受控统计 | 四者齐备 |
|---|---|---|---|---|---|
| L01 Colledanchise&Ögren 2017 [TRO] | ✗ 单机理论 | ✗（组合保持性质） | ✗ | ✗ | ✗ |
| L02 Handling Concurrency 2022 [TRO] | ✗ 单机并发 BT | ✗（barrier/互斥正确性） | ✗（单机真机） | ✓ 数值 | ✗ |
| L03 KT-BT 2023 [TRO] | ✓ 多机 BT（知识转移） | ✗（知识同质性定理，非规划完备性） | ✗ 纯仿真（一手明写 future work） | ✓ | ✗ |
| L04 Pezzato 2023 [TRO] | ✗ 单机 | ✗（单机收敛性） | ✗（单机平台） | ？ | ✗ |
| L11 Simultaneous TAP 2025 [TRO] | ✗ 无 BT | ✓ completeness+optimality | ✗ 纯仿真 | ✓ | ✗ |
| L13 Heterogeneous MRTA 2025 [TRO] | ✗ 无 BT | ✗（MILP 最优性/NP-hard） | ？待核实 | ✓ | ✗ |
| L12 R-FAC 2025 [TRO] | ✗ 无 BT | ✗（IGM/TD 误差） | ✓ 真机 PoC | ✓（仿真） | ✗ |
| L14 PushingBots 2025/26 [TRO] | ✗ 无 BT | ✓ complete under mild assumptions | ✓ hardware | ？ | ✗ |
| L15 Coop. Geometry-Aware 2026 [TRO-EA] | ✗ 无 BT | ✗（KKT 收敛） | ✓ hardware | ✓ | ✗ |
| L05 Energy-aware 2023 [TRO] | ✗ 无 BT | ✗（worst-case 性能界） | ✓ HIL+真机 | ✓ | ✗ |
| L06 Long-Horizon Rearrangement 2023 [TRO] | ✗ 无 BT | ✗ | ✓ 2 臂演示 | ✗ | ✗ |
| L16 Lazy-DaSH 2026 [TRO] | ✗ 无 BT | ✗ | ？ | ✓ | ✗ |

**结论段（可直接改写进投稿）**：
1. T-RO 上的 BT 类论文（L01–L04，以及 L10）要么单机、要么纯仿真；其中唯一的多机 BT 工作 KT-BT 的一手正文明确把真机部署列为 future work，并给出工具链层面的原因（ROS 下 Groot / BehaviorTree.CPP 只支持预编译 BT，无法运行时动态更新）。
2. T-RO 上同时具备「形式化完备性/最优性」与「物理多机闭环」的论文（L11 与 L14 的并集、L15）都不采用 BT：L11 是层次 LTL + 自动机搜索（仿真），L14 是组合混合优化（complete under mild assumptions + hardware），L15 是 ADMM/KKT 分布式优化。
3. 「受控统计」一项在多机真机论文中最弱：R-FAC 的真机仅为 proof of concept，L06 的两臂真机仅为可行性演示，L14/L15 的统计细节仅核到摘要；相比之下仿真类论文（KT-BT 20 trials、MRBTP 500 trials）反而统计最扎实。
4. 因此**四者交集为空**。MRBTP 本身的定位恰是填补这一空缺：它是「多机 BT 规划 + sound/complete + 受控统计」（arXiv HTML Table 1/2/3 一手证实），但**真机是 future work 且发表于 AAAI 而非 T-RO**——这既说明扩刊投 T-RO 的 novelty 空间真实存在，也说明**真机落地是投稿时最需要正视的短板**（审稿人极可能要求补物理多机实验，或至少给出向真机迁移的工具链方案）。
5. 一个必须警惕的反向证据：L25（Fang et al., arXiv:2406.18019）同时具备「correct-by-construction + 异质多机 + physical multi-robot system」，但截至 2026-11 检索仍为 **"Under review in IEEE Transactions on Robotics" 的 arXiv v1 预印本**，未见正式卷期页，**不能计入 T-RO 成果**；但它是最可能在投稿周期内出现的竞争者，建议持续跟踪其 T-RO 录用状态。

---

## 5. 数值走读素材

> 用户要求优先抄 **T-RO 正刊**对照表。本册给出两组一手表格（KT-BT 的 T-RO 论文表格 / MRBTP 的 AAAI 表格）与一组二手数值，每个数字标注来源等级。**凡未从一手表格确认者一律标「二手解析 / 待核实」**。

### 5.1 【一手 · T-RO 正刊】KT-BT（T-RO 39(5):4114-4130, 2023）仿真参数与对照表

来源：`https://arxiv.org/html/2209.02886`（作者公开的 T-RO 论文 HTML 全文，一手）；另 `https://www.researchgate.net/publication/363363659_...`（T-RO 排版 PDF 摘录）与 `https://scholar.googleusercontent.com/scholar?q=cache:...`（T-RO 排版版缓存）。

**Table IV（No Transfer vs. KT-BT 研究，一手逐字）**
```
Parameter | Value
Sim Mode | NT / KT-BT
Robots Combination (I,M,R,G,Y,B) | (0,40,0,0,0,0) / (0,0,10,10,10,10) / (0,0,10,10,10,10)
Target Combination (nr,ng,ny,nb) | (25,25,25,25)
Obstacles | with and without
Communication Range | 200 units
Iterations | 50000
Trials | 20
```
**Table V（知识传播与机会数研究，一手逐字）**
```
Sim Mode | KT-BT
Robots Combination | (39,1,0,0,0,0)   [39 Ignorant + 1 Multi-target]
Target Combination | (0,0,10,10,10,10), (0,0,25,25,25,25), (0,0,50,50,50,50), (0,0,100,100,100,100)
Obstacles | without
Communication Range | 200 units
Iterations | 50000
Trials | 20
```
**Table VI（通信范围研究，arXiv HTML 版，一手逐字）**
```
Sim Mode | KT-BT
Robots Combination | (39,1,0,0,0,0)
Target Combination | (0,0,25,25,25,25)
Obstacles | without
Communication Range (units) | 100, 200, 500, 800, 1000
Iterations | 50000
Trials | 20
```
**其他一手数字**
- 「we kept the total number of robots at **40** across all our studies」（全研究固定 40 台，避免拥挤）。
- Fig. 12 图注（一手）：BL1 = `(0,40,0,0,0,0)` 无迁移、BL2 = `(0,0,10,10,10,10)` 无迁移、KT-BT = `(0,0,10,10,10,10)` 组，`Average percentage of targets collected over time over **20 trials**`。
- Fig. 13 图注（一手）：`Efficiency of collecting **99%** of targets averaged over **20 trials**`，含 with/without obstacles 两组。
- 定性结论（一手）：`the worst performer was the baseline 2 (BL2)`、`the best performers were the baseline 1 (BL1)`、`KT-BT groups lagged BL2 groups initially, as the query-response process ... introduced delays. But ... surpassed BL2`；通信范围从 100→1000 时目标回收率逐步逼近 BL1，低通信范围 query loss 更高。
- **版本漂移警示**：T-RO 正式排版版（页码 4127）的 **Table VI 标题为 "RESULTS OF THE SCALABILITY EXPERIMENTS"**，与 arXiv HTML 版 Table VI（通信范围）**编号不一致**。二手摘录（ima.qq.com 的 T-RO PDF 摘录）给出该可扩展性表的部分行：
  `1/-10-10-10-10 | 17620 Iter. | Knows1 5 (12.5%) | Knows2 24 (60%) | Knows3 9 (22.5%) | Knows4 2 (5%)`
  `1/-20-20-20-20 | 10480 Iter.s | 18 (22.5%) | 51 (63.75%) | 10 (12.5%) | 1 (1.25%)`
  `1/-30-30-30-30 | 9560 Iter. | 36 (30%) | 69 (57.5%) | 14 (11.6%) | 1 (0.8%)`
  `1/-40-40-40-40 | 8070 Iter. | 59 (36.87%) | 85 (53.12%) | 16 (10%) | 0`
  `1/-50-50-50-50 | 7500 Iter. | 90 (45%) | 102 (51%) | 8 (4%) | 0`
  这些行来自**二手 PDF 摘录（OCR 可能失真）**，列对应关系与 `Iter.` 数值标「**二手解析 / 待核实**」，引用前须回看 IEEE Xplore 正式 PDF Table VI。**这正说明预印本与正刊表格编号漂移，禁止照抄编号。**

**这些数字能支撑什么判断**
- 「多机 BT + 意图/知识共享」在 T-RO 上已能做到 **40 台规模、20 trials 平均、50000 iterations 的受控仿真统计**，即 MRBTP 投稿时不能声称「T-RO 上多机 BT 缺乏定量评估」——只能声称缺乏**物理闭环**与**规划完备性**。
- KT-BT 把「通信范围」当作核心自变量（100/200/500/800/1000），并统计 query loss → 说明**通信有代价的意图共享**在 T-RO 上已被认真研究；MRBTP 的 `Comm.` 指标（Table 2）应与之对位比较，而不是声称首次考虑通信开销。
- KT-BT 初期滞后于 BL2、后期反超的曲线，是「知识/意图共享有启动成本」的一手证据；MRBTP 的 LLM 子树预规划（把长视距子树提前规划以降低通信与规划时间）可据此论证动机。

### 5.2 【一手 · 但非 T-RO】MRBTP（AAAI 2025, arXiv:2502.18072v1）Table 1/2/3

来源：`https://arxiv.org/html/2502.18072v1`（WebFetch 逐字提取，一手）；用户给定数字在本表中得到一手证实。

**Table 1（仓库管理，4 robots，500 trials 平均；一手逐字）**
```
Method        α=1   α≈0.5   α=0    SR(%) TS RS SR(%) SR(%)
BT-Expansion  100   8.8     33.8   12.4   4.6
MRBTP         100   5.8     15.3   100    100
```
- **SR 列对应（一手 HTML 表格线性化后列头为 `SR(%) TS RS SR(%) SR(%)`，TS/RS 列对齐存在线性化歧义，标「一手 HTML 表格 / 列对齐需回看 PDF 复核」）**：BT-Expansion 在 α=1 / α≈0.5 / α=0 的 SR 为 **100 / 12.4 / 4.6**；MRBTP 三档均 **100 / 100 / 100**。
- **用户给定的「BT-Expansion 在 α=0 掉到 4.6%、MRBTP 各档 100%」得到一手证实**（此前从搜索片段读到的 `12.4` 实为 α≈0.5 档，非 α=0；此处已纠正）。
- α 定义（一手）：`The proportion of redundant actions assigned to robots, where α=1 denotes complete heterogeneity (no overlap in action spaces) and α=0 denotes complete homogeneity (identical action spaces).`
- 指标定义（一手）：SR = 考虑动作失败概率后成功完成任务的百分比；TS = 所有机器人并行完成任务的总步数；RS = 各机器人独立步数之和；Comm. = 意图共享导致的广播通信次数；EC = 规划过程中展开的条件节点数；PT = 含子树预规划的多机 BT 规划时间。
- 场景规模（一手）：仓库管理 4–8 robots / 4 rooms（另一处写 5 designated rooms，原文措辞不一致，标待复核）；家庭服务 VirtualHome 2–4 robots、dozens of objects、hundreds of potential actions；`dataset of 75 instances across three levels of homogeneity`；Figure 4 为 4 与 8 robots、每点 500 trials。

**Table 3（规划效率，列结构清晰，一手逐字）**
```
Homogeneity  Subtree  Feedback  EC      PT (s)
α=1          -        -         8033.3  Timeout
α=1          ✓        -         998.1   12.4
α=1          ✓        ✓         384.3   3.7
α≈0.5        -        -         7882.5  Timeout
α≈0.5        ✓        -         623.8   7.2
α≈0.5        ✓        ✓         267.9   2.6
α=0          -        -         2695.5  20.2
α=0          ✓        -         576.6   5.6
α=0          ✓        ✓         146.8   1.4
```
表注（一手）：`The average response time per LLM invocation is 4.2 seconds.`

**Table 2（执行效率，一手逐字，含 Comm. 通信量）**——节选可读行：
`TS NF 161 159.4 114.4 109.6 78.9 79.8 ...`、`RS NF 570.8 557.3 374 359.4 217.4 219.1 ...`、`Comm. NF 0.0 63.8 0.0 7.1 6.7 14.1 ...`、`Comm. F - - 0.0 4.8 6.6 12.2 ...`（18 个配置列，含 Subtree / Subtree IS / Atomic IS / Feedback(F) / No Feedback(NF) 组合；完整数值见 arXiv HTML，**列对齐需回看 PDF 复核**）。

**这些数字能支撑什么判断**
- 4.6% vs 100% 的巨大差距，量化了「把单机 sound/complete 的 BT-Expansion 直接搬到多机、缺少跨树扩展与意图共享」的失效；这是 MRBTP 核心 novelty 的最强单一数字（但**仅仿真、非 T-RO**）。
- Table 3 说明 LLM 子树预规划把 PT 从 `Timeout` 降到 **1.4–3.7 s**、EC 从 ~8000 降到 ~147–384（约一个数量级），可支撑「LLM 只做候选动作筛选、形式化规划器仍保证 soundness」的论点；同时 `4.2 s/次 LLM 调用` 提醒审稿人 LLM 本身有成本，净收益需按调用次数核算（表中未给调用次数，标待核实）。
- Table 2 的 `Comm. 0.0 → 63.8` 表明**意图共享是有通信代价的**，与 KT-BT 的通信范围研究正好对位；扩刊时建议补一张「MRBTP vs KT-BT 在同等通信预算下」的对照。

### 5.3 【二手解析 / 待核实】Handling Concurrency（T-RO 38(4), 2022）

来源：`https://lacuna.tiptreesystems.com/work/handling-concurrency-in-behavior-trees/...`（二手解析站），部分由 `https://arxiv-vanity.com/papers/2110.11813`（arXiv 全文，一手）交叉印证。
- iCub 上同步后「头部与手臂动作的平均 progress distance 从 **0.4176 降到 0.0964**」→ **二手解析，待核实**（arXiv 全文定义了 π 指标，但未核到该具体数值）。
- 数值实验「每个配置跑 **10000 次**、用 boxplot 展示 min/max/median/IQR」→ **一手（arXiv 全文 VI-A）**。
- 「32+ 并行分支仍稳定可预测」→ **二手解析，待核实**。
- Panda 插入任务中同步避免碰撞 → 二手解析，待核实。
- 能支撑的判断：BT 并发同步在 T-RO 上已有 10000 次量级的统计评估，但对象是单机多线程行为，不能外推到多机器人。

### 5.4 数字来源等级汇总

| 数字 | 等级 | 可否直接写进投稿 |
|---|---|---|
| KT-BT 40 台 / 20 trials / 50000 iterations / range 100–1000 / 99% 目标 | **一手（作者 T-RO 论文 HTML 全文）** | 可，注明「T-RO 39(5), 2023, Table IV–VI」 |
| KT-BT 可扩展性表 17620→7500 Iter.、各 Knows 百分比 | **二手 PDF 摘录（OCR 可能失真）** | 不可，须回看正式 PDF Table VI |
| MRBTP SR 100/12.4/4.6 vs 100/100/100、Table 3 PT/EC | **一手（arXiv HTML v1 表格）** | 可，注明「arXiv:2502.18072v1 Table 1/3」；TS/RS/Comm. 列对齐需复核 |
| Handling Concurrency 0.4176→0.0964、32+ 分支 | **二手解析** | 不可，标待核实 |
| Handling Concurrency 10000 次数值实验 | **一手（arXiv 全文）** | 可 |
| Multimodal 平均 SR >80% | **仅核到 IEEE Xplore 摘要** | 不可作精确值，写「摘要称超过 80%（未读全文）」 |
| Lazy-DaSH >2× 台数 / >10× 加速 | **二手题录（Google Scholar 引文摘要）** | 不可，待核实 |
| PushingBots / R-FAC / Calvo 的具体对照数值 | **未取到** | 全部待核实 |

---

## 6. 写 related work 的可用结论（可直接改写，每条挂 2–3 个文献锚点）

1. **行为树在 T-RO 上的形式化根基是单机的**：Colledanchise & Ögren（T-RO 33(2), 2017）用混合系统状态空间刻画 BT 的模块化与组合保序性，BT Expansion（AAAI 2021）首次给出单机 BT 规划的 soundness/completeness；MRBTP 的「Multi-BT System」是把这一单机状态空间形式化推广到多机器人团队的第一步。〔锚点：L01 / L18 / L17〕

2. **T-RO 上已有的多机 BT 工作以「知识/子树共享」为主，而非「从团队目标反向跨树规划」**：KT-BT（T-RO 39(5), 2023）用 stringBT + query-response-update 在 40 台仿真机器人上实现知识转移并研究知识同质性，Communicating Intent as BT（ICRA 2024）用 BT 编码 Dec-MCTS 的意图消息；二者都共享「意图」，但共享的是策略/知识而非「当前动作的效果」，且均不提供规划完备性。〔锚点：L03 / L20 / L17〕

3. **T-RO 上「形式化保证 + 多机符号规划」由时序逻辑一支承担，与 BT 一支长期分离**：Simultaneous TAP / H-LTL_f（T-RO 41, 2025）在 mild assumptions 下证明 completeness 与 optimality，Heterogeneous MRTA（T-RO 41, 2025）给 MILP 最优性与 NP-hard 证明、Continuous Execution（arXiv:2406.18019，尚未证实正式发表）给 correct-by-construction；这些工作都不产生反应式 BT，也不做跨树 precondition 扩展。〔锚点：L11 / L13 / L25〕

4. **T-RO 上「反应式执行 + 容错」已有单机成熟方案**：Pezzato 等（T-RO 39(2), 2023）用主动推理给出收敛性证明、在真实零售环境的移动操作臂上验证在线重决策；Handling Concurrency（T-RO 38(4), 2022）用同步 decorator 解决单机并发竞争并在 iCub/Panda 上验证。二者的形式化对象都是单机，且作者明确把多机器人协调留作 future work。〔锚点：L04 / L02 / L17〕

5. **T-RO 上有物理多机闭环的论文几乎都不采用 BT**：Energy-aware Info Gathering（T-RO 39(4), 2023）、R-FAC（T-RO 41, 2025）、Long-Horizon Rearrangement（T-RO 39(1), 2023）、PushingBots（T-RO 42, 2025/26）分别在信息收集、韧性 MARL、装配 TAMP、组合混合优化上给出真机实验，其中 PushingBots 甚至在 mild assumptions 下证明完备性；但它们都不涉及多机器人 BT 规划。〔锚点：L05 / L12 / L06 / L14〕

6. **「有真人」不等于「有真机多机闭环」**：Exploiting Information Theory（T-RO 41, 2025）从真人 RGB 演示生成 BT 并发布 HANDSOME 数据集，LLM-as-BT-Planner（ICRA 2025）与 Multimodal Long-Horizon（IROS 2025）依赖人类指令；这些是单机/双臂或人机交互，不构成多机器人物理协同证据。〔锚点：L10 / L22 / L23〕

7. **通信代价在 T-RO 多机 BT 里已被显式建模，不是空白**：KT-BT 把通信范围 100–1000 units 作为自变量并统计 query loss，MRBTP 把意图共享的广播次数（Comm.）列为评测指标；因此投稿时应把贡献定位为「在给定通信预算下兼顾跨树完备性与执行效率」，而非「首次考虑通信」。〔锚点：L03 / L17 / L20〕

8. **四者齐备的空白是真实且可辩护的**：截至 2026-11，T-RO 上不存在同时满足「多机 BT 规划 + 形式化完备性 + 物理多机闭环 + 受控统计」的工作；KT-BT 作者一手说明因 ROS/BT 工具链只支持预编译结构而把真机列为 future work，MRBTP 虽在仿真中给出 500 trials 的 sound/complete 对照，真机同样是 future work——这既是 novelty 空间，也是审稿人最可能追问的短板。〔锚点：L03 / L17 / L11 / L14〕

---

## 7. 文献字段清单（32 条）

> 字段格式：标题｜作者｜年月｜venue（卷(期):页码 / Early Access / arXiv:ID）｜TRO标签｜一句话贡献｜架构标签｜是否多机器人｜是否真机｜证据 URL｜核实状态
> 每条以「---」分隔。「仅核到摘要，未读全文」在核实状态栏逐条注明。

---
**L01** How Behavior Trees Modularize Hybrid Control Systems and Generalize Sequential Behavior Compositions, the Subsumption Architecture, and Decision Trees｜Michele Colledanchise, Petter Ögren｜2017-04｜IEEE Transactions on Robotics 33(2):372-389, DOI 10.1109/TRO.2016.2633567｜**[TRO]**｜用 HDS 状态空间形式化 BT，证明组合保持模块化与关键性质并统一三种经典控制架构｜单机 BT 理论｜否｜否｜https://dl.acm.org/doi/abs/10.1109/TRO.2016.2633567 ; http://kth.diva-portal.org/smash/record.jsf?pid=diva2:1092244（KTH DiVA diva-202922）｜**一手核实**（ACM DL / KTH DiVA / Mendeley / dblp 四源一致；仅核到题录+摘要）
---
**L02** Handling Concurrency in Behavior Trees｜Michele Colledanchise, Lorenzo Natale｜2022-08｜IEEE Transactions on Robotics 38(4):2557-2576, DOI 10.1109/TRO.2021.3125863；预印本 arXiv:2110.11813（早期版本 arXiv:1809.04898, "Improving the Parallel Execution of Behavior Trees"）｜**[TRO]**｜提出 Concurrent BT 与 progress/resource 同步 decorator，解决单机 Parallel 节点竞争与死锁并给 π、P 两项度量｜单机并发 BT｜否（单机多分支；多机列为 future work）｜**是**（iCub + Panda，无受控统计）｜https://dblp.org/rec/journals/trob/ColledanchiseN22 ; https://arxiv-vanity.com/papers/2110.11813｜**一手核实**（dblp / ACM / ouci 引用列表一致；arXiv 全文核到 VI-A 实验设置，仅核到摘要+部分全文）
---
**L03** KT-BT: A Framework for Knowledge Transfer Through Behavior Trees in Multirobot Systems｜Sanjay Sarma Oruganti Venkata, Ramviyas Parasuraman, Ramana Pidaparti｜2023-10｜IEEE Transactions on Robotics 39(5):4114-4130, DOI 10.1109/TRO.2023.3290449；预印本 arXiv:2209.02886｜**[TRO]**｜query-response-update + stringBT 语法实现多机 BT 知识/子树共享，理论分析知识同质性并在 40 台 Unity SAR 仿真验证｜多机 BT 知识共享（广播、异构）｜**是（40 台仿真）**｜**否（一手明写列为 future work）**｜https://dl.acm.org/doi/10.1109/TRO.2023.3290449 ; https://arxiv.org/html/2209.02886 ; https://ieeexplore.ieee.org/abstract/document/10183654｜**一手核实**（ACM DL / IEEE Xplore / GitHub 引用 / arXiv HTML 全文表格；注意 HeRoLab 主页 BibTeX 卷号误写为 30，已纠正为 39）
---
**L04** Active Inference and Behavior Trees for Reactive Action Planning and Execution in Robotics｜Corrado Pezzato, Carlos Hernández Corbato, Stefan Bonhof, Martijn Wisse｜2023-04｜IEEE Transactions on Robotics 39(2):1050-1069, DOI 10.1109/TRO.2022.3226144｜**[TRO]**｜BT 叶子改为「期望状态」，主动推理在线选动作，给收敛性证明并在两类移动操作臂的仿真与真实零售环境验证｜单机反应式 BT + 主动推理｜否（2 平台分别验证）｜**是**（真实零售环境，单机）｜https://research.tudelft.nl/en/publications/active-inference-and-behavior-trees-for-reactive-action-planning-/ ; https://dlnext.acm.org/doi/abs/10.1109/TRO.2022.3226144｜**一手核实**（TU Delft Pure / ACM DL / IEEE Xplore / TBU 题录四源一致；仅核到摘要）
---
**L05** Energy-aware, collision-free information gathering for heterogeneous robot teams｜Xiaoyi Cai, Brent Schlotfeldt, Kasra Khosoussi, Nikolay Atanasov, George J. Pappas, Jonathan P. How｜2023｜IEEE Transactions on Robotics 39(4):2585-2602, DOI 10.1109/TRO.2023.3257512｜**[TRO]**｜次模目标 + CBF 安全的分层分布式规划，兼顾 worst-case 性能保证与碰撞安全｜多机信息收集 / 分布式优化｜**是（异质，台数待核实）**｜**是**（hardware-in-the-loop + hardware experiments）｜https://espace.library.uq.edu.au/view/UQ:8c19c84｜**一手核实**（UQ eSpace 机构仓储题录；仅核到摘要）
---
**L06** Long-Horizon Multi-Robot Rearrangement Planning for Construction Assembly｜Andreas Orthey, Danny Driess, Marc Toussaint, Ozgur S. Oguz, Valentin N. Hartmann｜2023-02｜IEEE Transactions on Robotics 39(1)，页码待核实，DOI 10.1109/TRO.2022.3198020；预印本 arXiv:2106.02489｜**[TRO]**｜大型异质团队长视距 TAMP，迭代分解子问题并行求解并在两条机械臂上真机执行｜多机 TAMP｜**是（仿真大规模异质团队）**｜**是（2 机械臂可行性演示）**｜https://spacefrontiers.org/r/10.48550/arxiv.2106.02489 ; https://arxivlens.com/paperview/details/long-horizon-multi-robot-rearrangement-planning-for-construction-assembly-7990-1877604｜**一手核实卷期**（39(1) 由 arXivLens / SpaceFrontiers 题录一致），**页码待核实**；仅核到摘要
---
**L07** Layered control for cooperative locomotion of two quadrupedal robots: Centralized and distributed approaches｜Jeeseop Kim, Randall T. Fawcett, Vinay R. Kamidi, Aaron D. Ames, Kaveh Akbari Hamed｜2023｜IEEE Transactions on Robotics（Early Access / issue 99），卷期页待核实，DOI 10.1109/TRO.2023.3319896｜**[TRO]**（Early Access 待编卷）｜集中式与分布式 MPC 的两台四足协同运动控制｜多机控制层（非高层规划）｜**是（2 台）**｜**是（两台 A1）**｜https://vtechworks.lib.vt.edu/items/ea0aede6-828e-4566-8857-897cf7b03356/full｜**一手核实**（VTechWorks 机构仓储，含 DOI/ISSN/issue 99）；**卷(期):页码待核实**；仅核到摘要
---
**L08** Neurosymbolic Motion and Task Planning for Linear Temporal Logic Tasks｜Xiaowu Sun, Yasser Shoukry｜2024-01｜IEEE Transactions on Robotics 40:2749-2768, DOI 10.1109/TRO.2024.3392079｜**[TRO]**｜formal NN training 让 NN planner 继承符号模型的正确性与可解释性并保证对未见任务泛化｜单机神经符号规划｜否｜**是（an actual robotic vehicle）**｜https://dl.acm.org/doi/10.1109/TRO.2024.3392079｜**一手核实**（ACM DL / 科研通题录一致）；仅核到摘要
---
**L09** Task and Motion Planning for Execution in the Real (TAMPER)｜Tianyang Pan, Rahul Shome, Lydia E. Kavraki｜2024-06｜IEEE Transactions on Robotics 40:3356-3371, DOI 10.1109/TRO.2024.3418550（Early Access 版标 pp.1-16）；预印本 arXiv:2406.03641｜**[TRO]**｜允许规划期不可完全 ground 的动作，执行期闭环行为补齐并把失败反馈为约束重规划｜单机 TAMP + 闭环执行｜否｜**是（Forty real-robot trials）**｜https://par.nsf.gov/biblio/10587461 ; https://www.kavrakilab.org/nsf-nri-1830549.html｜**一手核实**（NSF PAR 给卷 40:3356-3371 / Kavraki Lab 与 Rahul Shome 主页；2024 T-RO King-Sun Fu 最佳论文奖荣誉提名）；仅核到摘要
---
**L10** Exploiting Information Theory for Intuitive Robot Programming of Manual Activities｜Elena Merlo, Marta Lagomarsino, Edoardo Lamon, Arash Ajoudani｜2025-01｜IEEE Transactions on Robotics 41:1245-1262, DOI 10.1109/TRO.2025.3530267｜**[TRO]**｜用信息论从单段真人 RGB 演示分割任务并生成 BT，发布 HANDSOME 数据集｜单机/双臂 BT 生成（有真人，无真机多机）｜否｜否｜https://doi.org/10.1109/TRO.2025.3530267 ; https://sciprofiles.com/profile/author/bHBmYWhrK2EySlVoNXJucGFFNmttZz09｜**一手核实**（ACM DL / SciProfiles 机构页一致）；仅核到摘要
---
**L11** Simultaneous Task Allocation and Planning for Multirobots Under Hierarchical Temporal Logic Specifications｜Xusheng Luo, Changliu Liu｜2025-08｜IEEE Transactions on Robotics 41:5040-5059, DOI 10.1109/TRO.2025.3598139；预印本 arXiv:2401.04003（v1 2024-01-08，v4 2025-06-05）｜**[TRO]**｜提出 H-LTL_f 与松耦合子空间搜索，同时完成多机任务分配与规划并证明 completeness/optimality｜多机层次 LTL 符号规划｜**是（示例 6 台）**｜否（纯仿真）｜https://lib.cqu.edu.cn/articlesearch/web_searchingDetail?id=2031608270315 ; http://icontrol.ri.cmu.edu/publication ; https://github.com/XushengLuo92/Hierarchical-LTL-STAP｜**一手核实**（重庆大学图书馆 EI/SCOPUS/SCI 题录给卷 41:5040-5059 与 DOI；CMU iControl Lab 与作者主页确认为 T-RO 2025）；**注意 arXiv v1→v4 版本漂移**（v1 用 sc-LTL、v4 改 LTL_f / H-LTL_f），仅核到摘要+代码页
---
**L12** R-FAC: Resilient Value Function Factorization for Multirobot Efficient Search With Individual Failure Probabilities｜Hongliang Guo, Qi Kang, Wei-Yun Yau, Chee-Meng Chew, Daniela Rus｜2025-05｜IEEE Transactions on Robotics 41:3385-3401, DOI 10.1109/TRO.2025.3567478｜**[TRO]**｜把个体失效概率纳入价值函数分解，V2DN 用 log-sum-exp 支持可变机队规模并满足 IGM，真机作 proof of concept｜多机韧性 MARL 搜索｜**是（台数待核实）**｜**是（real multi-robot system，PoC 无统计）**｜https://oar.a-star.edu.sg/storage/o/ozwd2yo250/guoh-r-fac-preprint.pdf ; https://www.mendeley.com/catalogue/4402b7aa-153f-375f-94ed-157df3647c75 ; https://www.semanticscholar.org/paper/55596cccac2bf53e2faa9fc45693c9d716d6c798/figure/12｜**一手核实**（Mendeley / Scilit / A\*STAR OAR 预印本 PDF，卷期页三源一致；有 Table I–V 但**具体数值未取到，待核实**）；仅核到摘要+PDF 名词表
---
**L13** Heterogeneous Multirobot Task Allocation for Long-Endurance Missions in Dynamic Scenarios｜Álvaro Calvo, Jesús Capitán｜2025-10｜IEEE Transactions on Robotics 41:6494-6513, DOI 10.1109/TRO.2025.3626651；预印本 arXiv:2411.02062（v1 2024-11-04，v3 2025-11-26）｜**[TRO]**｜MILP 建模含充电/任务切分/接力/ coalition 的异质 MRTA，启发式求解 + 在线计划修复｜多机异质任务分配 + 在线重规划｜**是（台数待核实）**｜**待核实**（摘要写 realistic use case，未见明确真机）｜https://ieeexplore.ieee.org/document/11219201/keywords ; https://arxiv.org/html/2411.02062v2 ; https://scixplorer.org/link_gateway/2025ITRob..41.6494C/doi:10.48550/arXiv.2411.02062｜**一手核实**（IEEE Xplore 元数据 / Science Explorer 期刊参照 / 隆德大学题录；**v1→v3 版本漂移**）；仅核到摘要+引言
---
**L14** PushingBots: Collaborative Pushing via Neural Accelerated Combinatorial Hybrid Optimization｜Zili Tang, Ying Zhang, Meng Guo｜2025-12 在线 / 编入 2026 卷｜IEEE Transactions on Robotics 42:579-599, DOI 10.1109/TRO.2025.3647767；预印本 arXiv:2511.15995（待核实）｜**[TRO]**｜组合混合优化做机队协作推挤，diffusion 预测关键帧加速，mild assumptions 下完备｜多机组合混合优化｜**是（不同台数验证）**｜**是（hardware experiments）**｜https://xplorestaging.ieee.org/document/11314780/references ; https://beta.explore.openaire.eu/search/publication?pid=10.1109%2Ftro.2025.3647767｜**一手核实**（IEEE Xplore staging 元数据 + OpenAIRE 交叉印证），**跨年编卷待复核**：DOI 年份 2025、在线日期 2025-12-24、卷 42 对应 2026；检索线索：IEEE Xplore doc 11314780、OpenAIRE 记录；仅核到摘要
---
**L15** Cooperative Geometry-Aware Collision Avoidance for Heterogeneous Robots Via Negotiation on Separating Hyperplanes｜Zeming Wu, Chengcheng Fu, Yahui Hao, Lu Liu｜2026-10-09｜IEEE Transactions on Robotics **Early Access**, pp.1-20, DOI 10.1109/TRO.2026.3742236｜**[TRO-EA]**｜几何感知可分约束 + ADMM 分布式规划，收敛解满足原问题 KKT 条件｜多机分布式运动规划｜**是（台数待核实）**｜**是（hardware experiments）**｜https://xplorestaging.ieee.org/document/11731809/keywords｜**一手核实**（IEEE Xplore staging 元数据，明确标注 Early Access）；仅核到摘要；台数与对照数值待核实
---
**L16** Lazy-DaSH: A Lazy Approach for Hypergraph-Based Multi-Robot Task and Motion Planning｜Seongwon Lee, James D. Motes, Isaac Ngui, Marco Morales, Nancy M. Amato｜2026-07｜IEEE Transactions on Robotics（卷(期):页码**待核实**）｜**[TRO]**｜层次化惰性校验运动可行性，相对 DaSH 扩展到 2 倍以上机器人/物体并加速一个数量级以上｜多机超图 TAMP｜**是（台数待核实）**｜**待核实**｜https://scholar.google.sk/citations?view_op=view_citation&citation_for_view=O_Zne90AAAAJ:0EnyYjriUFMC ; https://www.xr-scholar.cn/citations?citation_for_view=AmaB9c4AAAAJ:xyvS_IvSCKsC｜**二手题录**（Google Scholar / XR-Scholar 引文页，仅给「IEEE Transactions on Robotics, 2026」）；**卷期页待核实**，检索线索：arXiv 上按题名查作者预印本、IEEE Xplore 按题名查 Early Access；性能倍数为二手题录，待核实；仅核到摘要
---
**L17** MRBTP: Efficient Multi-Robot Behavior Tree Planning and Collaboration｜Yishuai Cai, Xinglin Chen, Zhongxuan Cai, Yunxin Mao, Minglong Li, Wenjing Yang, Ji Wang｜2025-02（arXiv）/ 2025 AAAI-25｜Proceedings of the AAAI Conference on Artificial Intelligence 39(14):14548-14557, DOI 10.1609/aaai.v39i14.33594；arXiv:2502.18072｜**[OTHER]**（AAAI，**不是 T-RO**）｜首个 sound/complete 的多机 BT 规划：跨树扩展 + 意图共享 + 可选 LLM 子树预规划｜多机 BT 规划（参照原点）｜**是（MiniGrid 4–8 / VirtualHome 2–4）**｜**否（真机 future work，一手 Conclusion 确认）**｜https://arxiv.org/html/2502.18072v1 ; https://dl.acm.org/doi/10.1609/aaai.v39i14.33594 ; https://dblp.org/rec/conf/aaai/CaiCCML0025 ; https://github.com/DIDS-EI/MRBTP｜**一手核实**（dblp BibTeX 给全部作者与页码 14548-14557；ACM DL；arXiv HTML 全文 Table 1/2/3；仓库 README 的引用块写 "Anonymous Authors"，以 dblp 为准）；**注意 arXiv:2502.18072 存在 v1/v19 版本漂移**（Scholar Feed 显示 v19），本册数值一律取 v1
---
**L18** BT Expansion: a Sound and Complete Algorithm for Behavior Planning of Intelligent Robots with Behavior Trees｜Zhongxuan Cai, Minglong Li, Wenjing Huang, Wenjing Yang（按 AAAI PDF 参考文献署名；作者全名待核实）｜2021｜Proceedings of the AAAI Conference on Artificial Intelligence（pp.6058-6065，按 ACM DL 参考文献条目，**页码待核实**）｜**[OTHER]**（AAAI）｜用 STRIPS 式规划 + BT 状态空间形式化给出单机 BT 规划的 soundness/completeness｜单机 BT 规划（MRBTP 基线）｜否｜否（仿真机械臂 + 随机测试集）｜https://cdn.aaai.org/ojs/16755/16755-13-20249-1-2-20210518.pdf ; https://aaai.org/?p=53582 ; https://dl.acm.org/doi/10.1609/aaai.v39i14.33594（参考文献条目）｜**一手核实**（AAAI OJS PDF 全文 + AAAI 官方页面）；**作者署名与页码待核实**（MRBTP 参考文献写 "Cai, Z.; Li, M.; Huang, W.; Yang, W. 2021", pp.6058-6065）；核到全文实验章节
---
**L19** Integrating Intent Understanding and Optimal Behavior Planning for Behavior Tree Generation from Human Instructions｜Xinglin Chen, Yishuai Cai, Yunxin Mao, Minglong Li, Wenjing Yang, Weixia Xu, Ji Wang｜2024-08｜IJCAI 2024, pp.6832-6840；arXiv:2405.07474v2｜**[OTHER]**（IJCAI）｜LLM 把自然语言指令解释为一阶逻辑 WFF 目标，OBTEA 生成最小代价最优 BT｜单机 LLM→BT 规划｜否｜否（café 场景部署，未见真机统计）｜https://ijcai.org/proceedings/2024/755 ; https://arxiv.org/pdf/2405.07474v2 ; https://dblp.org/rec/conf/ijcai/ChenCML0X024｜**一手核实**（IJCAI proceedings / dblp BibTeX / arXiv PDF）；仅核到摘要+引言；**v1/v2 版本漂移**
---
**L20** Communicating Intent as Behaviour Trees for Decentralised Multi-Robot Coordination｜Rhett Hull, Diluka Moratuwage, Emily Scheide, Robert Fitch, Graeme Best｜2024-05｜**2024 IEEE International Conference on Robotics and Automation (ICRA)**, pp.7215-7221, DOI 10.1109/ICRA57147.2024.10610441｜**[OTHER]**（ICRA，**不是 T-RO**）｜把每台机器人 intent 表达为条件于争用点的自适应策略，用代数逻辑化简压成 BT 作 intent message，嵌入 Dec-MCTS｜多机去中心化协调 + BT 意图消息｜**是（台数待核实）**｜否（仿真 orienteering）｜http://opus.lib.uts.edu.au/handle/10453/181321 ; https://ieeexplore.ieee.org/document/10610441 ; https://opus.lib.uts.edu.au/bitstream/10453/181321/4/Communicating%20Intent%20as%20Behaviour%20Trees%20for%20Decentralised%20Multi-Robot%20Coordination.pdf｜**一手核实**（UTS OPUS 机构仓储题录 + IEEE Xplore 元数据 + 开放 PDF 首页，三源一致确认为 ICRA 2024）；核到 PDF 摘要与引言
---
**L21** Behavior Tree Capabilities for Dynamic Multi-Robot Task Allocation with Heterogeneous Robot Teams｜Georg Heppner, David Oberacker, Arne Roennau, Rüdiger Dillmann｜2024｜**2024 IEEE International Conference on Robotics and Automation (ICRA)**, DOI 10.1109/ICRA57147.2024.10610515；arXiv:2402.02833｜**[OTHER]**（ICRA）｜ros_bt_py 框架内静态建模机器人 capability，运行时拍卖把 BT 任务动态分配给最有能力的机器人｜多机异质 BT 任务分配｜**是（3 台异构，Husky/Spot）**｜否（仿真 find-and-decontaminate）｜https://arxivlens.com/paperview/details/behavior-tree-capabilities-for-dynamic-multi-robot-task-allocation-with-heterogeneous-robot-teams-5181-1358944 ; https://spacefrontiers.org/r/10.48550/arxiv.2402.02833 ; https://tomesphere.com/paper/2402.02833｜**一手核实**（arXiv comments 明写 "To be published in the Proceedings of IEEE ICRA 2024"；SpaceFrontiers 给 ICRA DOI）；**卷期页/页码待核实**；核到 PDF 摘要与引言
---
**L22** LLM-as-BT-Planner: Leveraging LLMs for Behavior Tree Generation in Robot Task Planning｜Jicong Ao, Fan Wu, Yansong Wu, Abdalla Swiki, Sami Haddadin｜2025-05｜**2025 IEEE International Conference on Robotics and Automation (ICRA)**, pp.1233-1239, DOI 10.1109/ICRA55743.2025.11128454｜**[OTHER]**（ICRA，**不是 RA-L、不是 T-RO**）｜四种 in-context learning + 微调小模型让 LLM 生成装配 BT，仿真与真实装配提升成功率｜单机 LLM 生成 BT｜否｜**是（real-world 装配，单机）**｜https://ieeexplore.ieee.org/document/11128454/keywords ; https://dx.nstl.gov.cn/paper_detail.html?id=bb0114dde999a39e585ebe439ab43ee3 ; https://ieeexplore.ieee.org/author/345230072067630｜**一手核实**（NSTL 国家科技图书文献中心题录 / IEEE Xplore 作者页 / Google Scholar 三源一致）；仅核到摘要
---
**L23** Multimodal Autonomous Robotic Long-Horizon Task Planning via Embodied Language Model and Behavior Trees｜Hongpeng Chen, Shimin Liu, Zhiyuan Li, David Navarro-Alarcon, Pai Zheng｜2025-10｜**2025 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)**, pp.20283-20290（Google Scholar 题录，**页码待复核**）, DOI 10.1109/IROS60139.2025.11246018｜**[OTHER]**（IROS，**不是 T-RO**）｜LLM+VLM 把指令改写为 PDDL 问题并用 BT 表示层次任务，真实长视距操作平均成功率超过 80%｜单机 LLM/VLM→PDDL→BT｜否｜**是（真实长视距操作，单机；有真人指令）**｜https://research.polyu.edu.hk/en/publications/multimodal-autonomous-robotic-long-horizon-task-planning-via-embo/ ; https://ieeexplore.ieee.org/document/11246018/authors ; http://studyai.com/xueshu/paper/detail/8102771671｜**一手核实 venue**（PolyU 机构页 / IEEE Xplore / Google Scholar 三源确认为 IROS 2025）；**页码与 >80% 数字仅核到摘要，待核实**；注意 IEEE Xplore doc 号与 DOI 尾号相同易与 T-RO 混淆
---
**L24** IKT-BT: Indirect Knowledge Transfer Behavior Tree Framework for Multirobot Systems Through Communication Eavesdropping｜Sanjay Sarma Oruganti Venkata, Ramviyas Parasuraman, Ramana Pidaparti｜2025｜**IEEE Transactions on Cybernetics 55(6)**（页码待核实）｜**[OTHER]**（**IEEE Trans. Cybernetics，不是 T-RO**）｜受自然界窃听启发，用间接观察 agent 交互实现去中心化知识传播，扩展 KT-BT｜多机 BT 间接知识转移｜**是（台数待核实）**｜**待核实**｜https://xplorestaging.ieee.org/author/37294019300｜**一手核实 venue**（IEEE Xplore 作者页列于 "IEEE Transactions on Cybernetics Year 2025 Vol 55 Issue 6"）；**页码、实验、统计全部待核实**；检索线索：IEEE Xplore 按题名检索 doc、作者 HeRoLab 主页
---
**L25** Continuous Execution of High-Level Collaborative Tasks for Heterogeneous Robot Teams｜Amy Fang, Tenny Yin, Jiawei Lin, Hadas Kress-Gazit｜2024-06（arXiv v1）｜arXiv:2406.18019；**comments 标 "Under review in IEEE Transactions on Robotics"，未见正式卷(期):页码**｜**[OTHER]**（预印本，**不能计为 T-RO**）｜用 LTL^ψ 的 bindings 表达任务-机器人绑定关系，综合 correct-by-construction 的团队分配与离散行为并加同步策略，在物理多机器人系统上演示｜多机 correct-by-construction 符号综合｜**是（异质，台数待核实）**｜**是（physical multi-robot system，演示）**｜https://www.arxiv.org/abs/2406.18019 ; https://adsabs.harvard.edu/abs/2024arXiv240618019F ; https://li469-138.members.linode.com/arxiv/2406.18019｜**待核实**：截至 2026-11 仅检索到 arXiv v1（2024-06-26）与 ADS/SciRate 镜像，comments 均为 "Under review in IEEE T-RO"，**未找到 T-RO 正式卷期页**；检索线索：IEEE Xplore Early Access 按题名、Kress-Gazit 课题组主页、arXiv 后续版本；**注意版本漂移**（若后续录用，标题/方法名可能变化）
---
**L26** Dispersive Tree Agreements for Multi-Robot Coordination (WarpWeaver)｜Shashank A. Deshpande, Blake T. Edwards, Jonathan P. How｜2026-10-22（arXiv v1）｜arXiv:2610.31540，**comments "Submitted to IEEE Transactions on Robotics"**，19 pages, 5 figures, 7 tables｜**[OTHER]**（2026 预印本，**待核实**）｜分散式 column generation 协商共享空间的 rents，anytime 逼近联合最优，quiescence 时给 near-optimality 认证｜多机分散式协商（**"dispersive trees" 是前向传播命令的搜索树，不是 Behavior Tree**）｜**是（6 机器人 onboard 硬件）**｜**是（硬件，但为预印本，待核实）**｜https://export.arxiv.org/abs/2610.31540 ; http://arxiver.lazybrains.com/author/2260051｜**待核实**：2026 预印本，仅 v1，未证实 T-RO 录用；仿真数字（旅行时间降 22% / 37%、成功率近翻倍）与 7 tables 数值**均未取到，待核实**；**版本漂移**风险高。特别提醒：题名含 "Tree" 但**不是行为树**，不得计入 BT 类
---
**L27** On the Implementation of Behavior Trees in Robotics｜Michele Colledanchise, Lorenzo Natale｜2021｜**IEEE Robotics and Automation Letters 6(3):5929-5936**, DOI 待核实｜**[RAL]**（**不是 T-RO**）｜讨论 BT 在机器人系统上的工程实现要点｜单机 BT 工程实现｜否｜否｜https://dblp.org/pid/139/3426.html ; https://dblp.org/pid/17/4667｜**一手核实**（dblp 两个作者页一致给 RA-L 6(3):5929-5936）；仅核到题录
---
**L28** Learning Linear Temporal Properties for Autonomous Robotic Systems｜Enrico Ghiorzi, Michele Colledanchise, Gianluca Piquet, Stefano Bernagozzi, Armando Tacchella, Lorenzo Natale｜2023｜**IEEE Robotics and Automation Letters 8(5):2930-2937**, DOI 待核实｜**[RAL]**（**不是 T-RO**）｜从数据学习机器人系统的 LTL 性质｜单机 LTL 学习｜否｜否｜https://dblp.org/pid/139/3426.html ; https://dblp1.uni-trier.de/pid/139/3426.html｜**一手核实**（dblp）；仅核到题录
---
**L29** NL2HLTL2Plan: Scaling Up Natural Language Understanding for Multi-Robots Through Hierarchical Temporal Logic Task Specifications｜Shaojun Xu, Xusheng Luo, Yutong Huang, Letian Leng, Ruixuan Liu, Changliu Liu｜2025｜**IEEE Robotics and Automation Letters**（卷(期):页码待核实）｜**[RAL]**（**不是 T-RO**）｜两阶段把自然语言指令转成层次任务树与 LTL 公式，支持多机任务分配与规划｜多机 LLM→层次 LTL 规划｜**是**｜否（仿真）｜http://icontrol.ri.cmu.edu/research/hierarchical_specifications.html ; https://xushengluo92.github.io｜**二手题录**（CMU iControl Lab 项目页与作者主页列 [J35] RA-L 2025）；**卷期页/DOI 待核实**；检索线索：IEEE Xplore RA-L 2025 按题名、arXiv；仅核到题录
---
**L30** Decomposition-based Hierarchical Task Allocation and Planning for Multi-Robots under Hierarchical Temporal Logic Specifications｜Xusheng Luo, Shaojun Xu, Ruixuan Liu, Changliu Liu｜2024｜**IEEE Robotics and Automation Letters**（卷(期):页码待核实；with presentation at ICRA 2025）｜**[RAL]**（**不是 T-RO**）｜把层次 LTL 任务分解为原子子任务与任务网络，做分解式多机任务分配与规划｜多机分解式层次 LTL 规划｜**是**｜否（仿真）｜http://icontrol.ri.cmu.edu/research/hierarchical_specifications.html ; https://xushengluo92.github.io ; https://lib.cqu.edu.cn/articlesearch/web_searchingDetail?id=2031608270315（作为 L11 参考文献 [2] 出现）｜**二手题录**（CMU 项目页 [J25]、作者主页、L11 参考文献条目）；**卷期页/DOI 待核实**；仅核到题录
---
**L31** A Survey of Behavior Trees in Robotics and AI｜Matteo Iovino, Edvards Scukins, Jonathan Styrud, Petter Ögren, Christian Smith｜2022-08｜Robotics and Autonomous Systems 154:104096, DOI 10.1016/j.robot.2022.104096；预印本 arXiv:2005.05842｜**[OTHER]**（Elsevier 期刊，**不是 T-RO**）｜BT 在机器人与 AI 领域的综述，覆盖模块化、合成、学习与分析｜综述（背景）｜—｜—｜https://dblp.org/rec/journals/ras/IovinoSSOS22 ; https://www.scilit.com/scholars/19601180 ; https://scholar.google.sg/citations?citation_for_view=dH2oc1QAAAAJ%3AzYLM7Y9cAGgC｜**一手核实**（dblp / ScienceDirect 题录 / Scilit 三源一致）；仅核到题录+摘要
---
**L32** Synthesis of Correct-by-Construction Behavior Trees｜Michele Colledanchise, Richard M. Murray, Petter Ögren｜2017-09｜**2017 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)**, pp.6039-6046, DOI 10.1109/IROS.2017.8206502｜**[OTHER]**（IROS，**不是 T-RO**）｜结合 BT 的模块化/反应性与 LTL 的形式化保证，多项式时间综合出对对抗环境正确执行的 BT｜单机 LTL→BT 综合｜否｜否（三个递增复杂度示例）｜http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:40301 ; https://dblp.org/pid/139/3426.html｜**一手核实**（KTH DiVA 机构仓储给 DOI / 页码 / 会议信息）；仅核到题录+摘要

---

## 8. 引用可靠性 / 待核实清单

### 8.1 已纠正的错标与易混淆点

| 项 | 错误说法 | 一手反证 | 本册处理 |
|---|---|---|---|
| KT-BT 卷号 | HeRoLab 作者主页 BibTeX `volume = {30}` | ACM DL、IEEE Xplore、dblp、KTBT-Release GitHub 引用均为 **39(5):4114-4130** | 采用 39(5)，标作者主页笔误 |
| Colledanchise&Ögren 2017 页码 | 常见误写 372-383 | KTH DiVA / ACM DL / Mendeley 均为 **372-389** | 采用 372-389 |
| Communicating Intent as BT | 易被当作 T-RO | UTS OPUS 与 IEEE Xplore 均为 **ICRA 2024, pp.7215-7221** | 标 [OTHER] |
| LLM-as-BT-Planner | 易被当作 RA-L 或 T-RO | NSTL / IEEE Xplore 均为 **ICRA 2025, pp.1233-1239** | 标 [OTHER] |
| IKT-BT | 易被当作 KT-BT 的 T-RO 续作 | IEEE Xplore 作者页为 **IEEE Transactions on Cybernetics 55(6), 2025** | 标 [OTHER] |
| Multimodal Long-Horizon | IEEE Xplore doc 11246018 易被当作 T-RO | PolyU / IEEE Xplore / Google Scholar 均为 **IROS 2025** | 标 [OTHER] |
| Continuous Execution (L25) | 易据 "Under review in IEEE T-RO" 计入 T-RO | 截至 2026-11 仅 arXiv v1 + 镜像，comments 全是 "Under review"，无卷期页 | 标 [OTHER] 预印本 + 待核实 |
| Dispersive Tree Agreements (L26) | 题名含 "Tree" 易被当作 BT 论文 | arXiv 摘要为「dispersive trees of forward-propagated commands」搜索树 | 明确标注「不是 Behavior Tree」 |
| Handling Concurrency / Pezzato | 易据「多行为 / 两台平台」算作多机器人 | L02 作者把多机协调列为 future work；L04 摘要为 "two different mobile manipulators performing similar tasks" | 均判为单机，不计入真机清单主表 |
| PushingBots 年份 | DOI 年份 2025 vs 卷 42 | IEEE Xplore 给 Vol 42 / 2025-12-24 在线，OpenAIRE 把正式文章归 2026 | 注明「跨年编卷，待复核」 |

### 8.2 待核实条目汇总（附检索线索）

| 条目 | 待核实内容 | 检索线索 |
|---|---|---|
| L06 | T-RO 39(1) 的**页码** | IEEE Xplore doc 按 DOI 10.1109/TRO.2022.3198020 查；TU Delft / KTH 机构仓储 |
| L07 | 正式**卷(期):页码**（现为 issue 99 / Early Access） | IEEE Xplore 按 DOI 10.1109/TRO.2023.3319896 查正式编卷 |
| L14 | 卷 42 的年份归属、机器人台数、对照统计数值 | IEEE Xplore doc 11314780 正式 PDF 实验章；arXiv:2511.15995 |
| L15 | 机器人平台/台数、benchmark 数值 | IEEE Xplore Early Access doc 11731809 全文 PDF |
| L16 | **卷(期):页码**、DOI、是否真机、>2×/>10× 具体数字 | IEEE Xplore 按题名查 Early Access；arXiv 按作者 Amato/Motes 查预印本 |
| L18 | 完整作者署名与 AAAI 2021 页码 | AAAI OJS PDF 首页、AAAI 官方 proceedings 目录 |
| L21 | ICRA 2024 页码 | IEEE Xplore doc 按 DOI 10.1109/ICRA57147.2024.10610515 |
| L23 | IROS 2025 页码、>80% 精确成功率 | IEEE Xplore doc 11246018 全文、PolyU 机构仓储 PDF |
| L24 | 页码、是否真机、统计 | IEEE Xplore 按题名查 T-Cybernetics 55(6) |
| L25 | **是否已正式被 T-RO 录用**、卷期页、机器人台数、对照统计 | IEEE Xplore Early Access、Kress-Gazit 课题组主页、arXiv 新版本 |
| L26 | T-RO 录用状态、7 张表全部数值、v1→v2 漂移 | arXiv:2610.31540 新版本、IEEE Xplore、Jonathan How 组主页 |
| L29/L30 | RA-L 卷(期):页码、DOI、定量数值 | IEEE Xplore RA-L 2024/2025 按题名、arXiv、CMU iControl Lab  Publications 页 |
| L12 | Table I–V 的具体 resiliency score / 台数 | A\*STAR OAR 预印本 PDF 实验章、IEEE Xplore 正式 PDF |
| L13 | 是否有物理真机、机器人台数、gap 数值 | arXiv:2411.02062v3 实验章、IEEE Xplore 正式 PDF |
| L02 | 0.4176→0.0964、32+ 分支的一手位置 | T-RO 正式 PDF（DOI 10.1109/TRO.2021.3125863）实验章；github.com/miccol/tro2021-code |
| L04 | 「fraction of the hand-coded nodes」精确数字 | T-RO 正式 PDF 实验章、TU Delft Pure 的 Final published version PDF（2.47 MB） |
| L10 | HANDSOME 的定量指标 | T-RO 正式 PDF、IIT 机构仓储 |
| KT-BT 可扩展性表 | T-RO 正式版 Table VI 的 Iter. 与百分比（现为二手 OCR 摘录） | IEEE Xplore doc 10183654 正式 PDF 第 4127 页 |

### 8.3 仅核到摘要、未读全文的声明

除以下三条外，**本册全部条目均仅核到题录 + 摘要，未读全文 PDF**：
- **L03 KT-BT**：已读作者公开的 T-RO 论文 HTML 全文（`arxiv.org/html/2209.02886`）中 Table IV/V/VI、Fig. 12/13 图注与 §V-F 关于真机限制的一手表述。
- **L17 MRBTP**：已读 `arxiv.org/html/2502.18072v1` 的 Table 1/2/3、Evaluation Metrics、Settings 与 Conclusion。
- **L02 Handling Concurrency**：已读 `arxiv-vanity.com/papers/2110.11813` 的部分全文（§V 度量定义、§VI-A 10000 次数值实验设置）。

因此：所有「机器人台数」「是否有对照统计」「具体百分比」在表中标「待核实」者，均**不得**在投稿正文中当作确定事实引用；应先按 §8.2 线索回源正式 PDF 实验章。

### 8.4 2025–2026 预印本的版本漂移记录

- **L11**：arXiv:2401.04003 v1（2024-01）用 sc-LTL 表述，v4（2025-06）改为 LTL_f / H-LTL_f；正式版题名为 "Multirobots"（连写），与 arXiv 题名 "Multi-Robots" 有细微差别。
- **L13**：arXiv:2411.02062 v1（2024-11）→ v3（2025-11-26，正式见刊后更新）；致谢项目号在 v1/v2/期刊版不同（TED2021 → PID2024）。
- **L17**：arXiv:2502.18072 存在 v1（2025-02-25）至 v19 的多版本（Scholar Feed 显示 v19）；本册所有数值取自 **v1**，投稿引用须注明版本。
- **L19**：arXiv:2405.07474 v2；IJCAI 正式版作者列表含 Weixia Xu。
- **L25/L26**：2024/2026 预印本，仅 v1，标 "Under review / Submitted to IEEE T-RO"，**版本漂移风险最高**，录用后方法名与标题可能变化。

### 8.5 本册仍未覆盖、建议后续补检的方向

1. T-RO 2024–2026 中题名含 "behavior tree" 但未被本轮检索命中的正刊论文（建议用 IEEE Xplore 高级检索 `("Behavior Trees") AND journal=IEEE Transactions on Robotics AND 2024-2026`，并逐条核卷期页）。
2. T-RO Early Access 中 2026 年的多机器人高层符号规划新条目（卷 42 尚未完全编卷，检索存在滞后）。
3. TASE（IEEE Transactions on Automation Science and Engineering）上常被误标为 T-RO 的多机 BT 论文——本轮未命中具体条目，但按用户口径必须单列辨析，建议单独补检。
4. L25（Fang et al.）的 T-RO 录用状态——它是最可能在投稿周期内补齐「correct-by-construction + 物理多机」的竞争者。
