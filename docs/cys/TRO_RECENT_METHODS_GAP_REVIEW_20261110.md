# TRO 扩刊：最近方法与真实缺口复核，以及当前情况记录

> 日期：2026-11-10。  
> 用户指令：「先做这次最近方法与真实缺口的复核。对当前的情况做好 md 记录」。  
> 依据：[选题决策](TRO_RECOVERABILITY_PRESERVATION_DECISION_20261110.md)、[研究计划](TRO_RECOVERABILITY_PRESERVATION_RESEARCH_PLAN_20261110.md)、[阶段接口摘要最终审计](TRO_STAGE_INTERFACE_SUMMARY_FINAL_AUDIT_20261110.md)。  
> 性质：有限范围的文献与真实缺口复核 + 当前项目状态存档。**不是穷尽性综述、不是新颖性认证、不是审稿结论。**  
> 本轮只读核查与文档写入；未运行实验、未修改算法或论文、未改数据或 Git。

---

## 0. 结论：降级改锚定，不以「首次提出」立论

**当前决定：把「恢复能力保持」从「新研究问题／TRO 核心新贡献」降级为「已知原则在特定机器人设定下的实例化」，后续只以可证的比较结果或保证定理作为锚点。**

具体含义：

- **不再声称**：「故障前的可控选择会耗尽未来恢复能力」是首次提出的问题；或「利用 MRBTP 回归结构构造统一故障策略」是空白方向。
- **仍可保留**：问题本身有机器人学意义；原 MRBTP 已有 `soundness/completeness`、备用分支和意图共享；已有数学推导与反例作为内部参考仍有效。
- **下一步只回答一个二值问题**（见第7节）：能否写出一条「多机器人永久退出 + 符号 STRIPS + BT 实际执行」下、均不被已核对方法覆盖、且可证明的保证定理。
  - 能 → 改锚到这条定理；
  - 不能 → 转为可证的比较框架，不更换整体问题，也不声称新问题。

**不采用的两个措辞**：

| 措辞 | 为何不准确 |
|---|---|
| 「暂停该方向」 | 隐含条件满足即可恢复；但实际证据是方向已拥挤且核心直觉已被形式化，等待只会更拥挤 |
| 「重新选题」 | 过强；原作 `soundness/completeness` 与备用分支仍可支撑一篇比较型扩刊，无需整体换题 |

独立复核明确指出：从「口号／摘要相似」直接推出「新问题不成立」是层级跳跃（slogan → theorem），本文不采用该推断。

---

## 1. 当前情况全记录

### 1.1 选题决定与判断演变

| 时间 | 事件 | 状态 |
|---|---|---|
| 2026-11-10 早 | 用户问「扩刊 TRO 的新贡献是什么，选择什么好，上面的思路是否正确」；助手推荐「有界故障下任务可恢复性的保持」，并修正纯执行层证书方案 | 生成 `research-reports/tro-contribution-selection-review-20261110-0302.html` |
| 同日 | 用户要求用例子直白解释；助手给出「唯一原材料／快方法 vs 稳方法」，并认可该方向 | 语义例子存档 |
| 同日 | 用户明确「这个选题很好，可以作为冲击 TRO 的新贡献」，要求详细记录 | 建档 `TRO_RECOVERABILITY_PRESERVATION_DECISION_20261110.md`；同步明确「方向已定，贡献未成立」 |
| 同日 | 用户要求详细计划；生成分阶段提纲 | `TRO_RECOVERABILITY_PRESERVATION_RESEARCH_PLAN_20261110.md` |
| 同日 | 执行第12.2节：最小模型、动作表、故障轨迹、精确参考、源码静态核查 | `TRO_RECOVERABILITY_PRESERVATION_A0_A1_ANALYSIS_20261110.md`。发现当前 `core MABTP` 已有分支配合合适调度即可解决主例 |
| 同日 | 用户要求补非平凡区别；推导统一策略分离例、一次故障精确分解、回归与成本审计 | `TRO_RECOVERABILITY_PRESERVATION_STRUCTURE_AUDIT_20261110.md`。显式图与完整增广博弈同阶，无独立加速 |
| 同日 | 用户要求「固定一个子类、一个强基线、一个成本指标」做最终审计 | `TRO_STAGE_INTERFACE_SUMMARY_FINAL_AUDIT_20261110.md`。阶段接口摘要正确，但强基线可逐对象复现；**停止当前摘要构造作为 TRO 核心，B—E 不启动** |
| 同日 | 用户问「接下来怎么办」；助手建议停止算法细节循环，改做最近方法与真实缺口复核 | 本文执行该复核 |
| 本轮 | 用户「先做这次最近方法与真实缺口的复核。对当前的情况做好 md 记录」 | 本文 |

### 1.2 已经停止投入的候选

- 重复扩展／exact 回归缓存／条件索引／R1 结构共享：已有诊断判定为有限收益工程优化，归档。
- 更大并发批次／局部串行秩证书：严格完工收益为 0，归档。
- 联合动作参考：首轮普通规划＋偏序 BT＋预约同步已解决，未导入 core，归档。
- 纯执行层故障闭包证书：问题方向保留，构造修正为规划机制。
- 顺序阶段接口摘要／后缀组合：**本轮前已明确停止**作为 TRO 核心构造；理由不是「用了经典工具」，而是允许同样结构的强基线逐对象复现，无独立结构收益。
- MRBTP 重复扩展方向与 CABTO（有限交互下的技能契约）互不引用负证据。

### 1.3 已经取得、仍在保留的结果

- A0 最小模型：串行原子动作、完全观察、至多一次永久机器人失效、故障发生在非目标决策边界；统一策略量词 \(\exists\pi\ \forall\omega\ \exists N<\infty\)。
- A1 主例：普通可行路线（专用半成品）在故障后完整动作域无解；公共路线四／五类故障时序全覆盖；12 合法配置中 10 个在精确赢域内。
- 更强分离例：每种「立即故障」各有普通解、正常也有解，但任意第一步之后存在致命后续故障 → 不存在统一策略。说明「各情形计划存在」不等于「统一策略存在」。
- 一次故障精确分解：\(W_1=\operatorname{ReachGoalWithin}(K)\)，\(K=\cap_i F_i^{-1}(R_i)\)，含必要性／充分性／有限进展论证；部分域给出保守认证。
- 阶段接口摘要：在明确结构限制下的可靠性、有限进展、构造规模上界与强基线同构对照。
- 统一契约 21 项回归测试 ＋ 原有 39 项，共 60 项通过；144 格双种子矩阵、`σρ` 落地与 Controlled Comparison 等已有实验补强，均保留。

### 1.4 仍未成立的内容

- MRBTP 专属的新回归机制、新接口发现、新表示变换。
- 抽象策略到实际 py_trees BT 的执行映射与运行时验证。
- 相对强基线的保证覆盖增益或保证—计算代价优势。
- 任何可写入 TRO 的「新贡献」条目。

### 1.5 本轮修正的两个过度判断

1. **修正一（更早）**：此前把「恢复能力保持是有意义的问题」较快推成「值得冲击 TRO 的主线」，证据不足。现在改锚为「已知原则的实例化 + 可证比较／保证定理」。
2. **修正二（本轮）**：不能因为多篇论文口号接近，就断言「新问题不成立」。RAYA、LOGIV、Distinguish-or-Homogenize、Kalluraya 等的对象确不相同；正确表述是**立论空间被挤压，且现有核对为摘要级，不足以认证完全等价或不成立**。

---

## 2. 本轮查清的重要事实：原 MRBTP 的真实任务与工件

此前多轮论证使用的是**我方构造的纸面「唯一原材料」例**。本轮只读核查确认，它与原论文真实任务并不一致。这一点必须写清，否则会误判缺口。

### 2.1 真实任务域（原论文文本与复现适配器）

| 来源 | 内容 |
|---|---|
| AAAI 2025 camera-ready / TRO tex motivating example | "goal is to prepare a **Salad**"：人形 `Make(Fruit,Salad)` 需 `Has(Fruit)` 但不能 `Unload(Fruit,Package)`，四足通过跨树展开补前提；第二例 `In(Salad,Refrigerator)` 由两机 `Open/Get` |
| 论文附录 C / `examples/paper_reproduction/repro/domains.py:28-68` | Warehouse：`OpenRoom_i`（`IsClose→IsOpen`，时长2）、`MovePackage_i`（需源/目的房间皆 `IsOpen`，时长3）；VirtualHome 13 个动作与 `IsNear/IsOn/IsIn/IsOpen/IsSwitchedOn` 条件 |
| 论文实验段 | MiniGrid 4 rooms、4–8(→12) robots，「room inspection and package relocation…specialized capabilities or restricted access」；VirtualHome 2–4 robots 摆桌／备餐；参数含 α、FP（「probability that a robot fails to execute an action」）、Subtree/Atomic IS、LLM F/NF |

**关键事实：原文真实任务的耦合是房间准入与机器人优先级，没有共享的不可逆 token。**

### 2.2 真实故障语义

- 原论文／复现运行时：按 FP 在**动作完成时**令机器人 `is_fail = True`，状态不变，该机器人本 trial 永久退出；**不重规划**，靠备份接管，并有 `max_steps` 死锁兜底。
- 144 格统一矩阵（`examples/tro_unified_benchmark/cases.py:23-76`）：`product((2,4,6), (2,3), (1,2), (free,token), (1,3), (none,single,critical))`；故障为**边界 tick=1 永久禁用机器人**，`single` 禁 robot 0，`critical` 禁首阶段全部 holders。
- 矩阵中 `coupling="token"` 引入 `free` 原子与 `spent_*`，但同时定义了 `Release` 动作把 `free` 加回（`cases.py:51-54`）。**它不是严格不可逆资源**；且 `run.py:69-78` 明示这些是归一化基准适配器，不是认证提交运行时，矩阵不使用 `σρ`。

### 2.3 原稿声称与不声称

- 声称：soundness + completeness（TRO `:261-276`）、跨树扩展、同构动作备用分支保鲁棒、意图共享、LLM 子树预规划。
- 依赖：集中串行调度器、动作确定原子、无外生变化（TRO `:125-133`）；并发仅当可串行化（`:283`）。
- 明确不声称：任意并发安全／无死锁／一般加速／端到端认证；`:659` 自承「no resources, no geometry」，retries/checkpoints/replanning 需另评；`:667` 「not an unconditional guarantee under arbitrary concurrency or failures」。
- arXiv:2502.18072 摘要原句：*"For homogeneous actions, we retain backup structures among BTs to ensure robustness and prevent redundant execution through intention sharing."* → **备用分支容错是原论文已明确声称的内容，不能作为扩刊新贡献。**

### 2.4 纸面例与真实工件的落差（重要）

| 项目 | 纸面「唯一原材料」例 | 原 MRBTP 真实工件 |
|---|---|---|
| 不可逆资源 | 唯一 `q`，消耗后不可恢复 | 原文无；矩阵 token 有 `Release` 可释放 |
| 故障时机 | 任意非目标动作边界，含「取得资源之后」 | 原论文动作完成时；矩阵固定 tick=1 |
| 故障语义 | 永久删除 `Li` 并禁用该机器人动作 | 原论文 `is_fail` 永久退出；矩阵边界禁用＋在途取消 |
| 执行语义 | 串行原子动作 | 原论文有持续动作、`free_running`/`σρ`、意图共享信念 |

这构成一个**双向张力**：既削弱「我们能做 D-or-H／LOGIV 做不了的场景」这一辩护，也削弱「我们的模型与它们根本不同」这一辩护。此前的纸面例是有效的语义诊断工具，但不能冒充真实任务缺口。

### 2.5 工件与保证边界

- `PlanningCondition` 是反向链图节点（`condition_set`、action、children、composite）；符号树为 selector/sequence/condition/action；`BTML` 是 anytree 根的参数化模板，`instantiate` 后经 `output_bt` 装配为 py_trees。
- 已有 `σρ` 调度器落地与 smoke 测试，但只有固定轨迹的并发机理，**无矩阵／端到端实验**；TRO `:602` 明确 144 格不使用 `σρ`。
- 联合动作参考只是独立首阶段原型，未导入 core，TRO 正文无此贡献。

---

## 3. 复核范围与证据等级

### 3.1 三类直接相关方法

按上一轮承诺核对：①故障感知／鲁棒规划；②有保证的 BT 综合与执行；③计划／策略修复与复用。另加原论文自身与分解规划背景。

### 3.2 本轮实际检索

- `fault tolerant multi-robot task planning irreversible resource failure recoverability guarantee`
- `behavior tree synthesis formal correctness guarantees fault tolerant execution 2024 2025 robotics`
- `plan repair policy reuse replanning formal guarantees robot failure recovery`
- `multi robot behavior tree planning AAAI 2025 MRBTP efficient collaboration`
- `recoverability planning irreversible resource robot failure guarantee`
- `Kalluraya Pappas Kantaros resilient temporal logic planning robot failures arxiv local replanning`
- `Huang Yin Li "Failure-robust multi-robot tasks planning" linear temporal logic product automaton failures 2022`
- `Zapf Roveri Martin Manzanares Constructing Behavior Trees from Temporal Plans PDDL 2.1 reactive 2024 arxiv`
- `AgentChord anticipatory recovery branches task graph before execution Xu 2605.11951`
- `factored planning causal graph dynamic programming bounded width Brafman Domshlak 2006`
- `compositional controller synthesis reachability interface abstraction fault tolerant planning`

### 3.3 工具与证据限制（必须保留）

1. **`deep-research-agent` skill 本轮被 PreToolUse hook 以 10000ms 超时拒绝执行**。未重试、未绕过、未读取该 skill 的模板或脚本手工复现其流程；因此**没有生成本 skill 规定的深色 HTML 调研报告**，也没有做多源并行调研的完整流程。用户要求的 md 为主交付。
2. 两份上海交大 PDF（`22ASCC.pdf`、`23CASE.pdf`）返回未解码的二进制流，**正文未读到**；只使用搜索摘要与 IEEE Xplore 片段，标注为低等级证据。
3. `BT2Automata` 的 ACM 页面返回 403，正文未读。
4. 2026 年多篇为 arXiv 预印本，未核验正式发表／同行评审状态；LOGIV 页面标示 `arXiv:2610.40016v3, 02 Nov 2026`。
5. 未做引文网络穷尽检索、未核验所有定理适用边界。**不认证「首次性」或「完全等价」**。

### 3.4 证据等级

| 等级 | 内容 |
|---|---|
| 高（本地实证／文本） | 原 MRBTP 摘要与 TRO 正文、`domains.py`、`cases.py`、`run.py`、144 格矩阵、σρ 边界、此前四份内部推导 |
| 中（可读的在线正文／摘要） | Kalluraya 2023 arXiv HTML 全文（含命题与 Remark）、LOGIV arXiv HTML 全文、RAYA／D-or-H／AgentChord／Ingrand／Zapf 的 arXiv 摘要页、2022 winning-set BT 摘要、IJCAI 2007／2016 正文页、IEEE RAS 作者要求 |
| 低（搜索摘要／二手） | Huang/Yin/Li 2022 ASCC 与 2023 CASE 的片段、Lacuna 的 TL;DR、BT2Automata 搜索摘要、中文科技媒体报道 |

---

## 4. 最近方法逐项对照

| 方法（年份、来源、等级） | 输入／假设 | 输出与保证 | 与当前候选的关系 |
|---|---|---|---|
| **MRBTP**（AAAI 2025, [arXiv:2502.18072](https://arxiv.org/abs/2502.18072)，高） | 确定原子动作、集中串行、已知能力 | `soundness+completeness`；跨树扩展；**同构动作备用分支已明确声称保鲁棒**；意图共享；LLM 子树 | 自身基线；「故障后换备用」不是新增 |
| **Kalluraya, Pappas, Kantaros**, *Resilient Temporal Logic Planning in the Presence of Robot Failures*, CDC 2023, [arXiv:2305.05485v2](https://arxiv.org/html/2305.05485v2)（中，全文） | 异构能力、LTL、健康监测、全连接通信、失败时刻未知但状态已知；故障含「complete removal of the robot」 | 离线计划 + 故障后**局部任务重分配**（约束 BFS，Prop. III.5/6 完备与最少重分配数）+ 在线路径修补；Prop. III.7 重规划 sound/complete | 明确是**故障后反应式修复**，不是故障前统一鲁棒策略；但 Remark III.8 自承重分配约束不足以保证物理可行 |
| 同上，*Minimum-Violation … under Robot Skill Failures*, [arXiv:2410.17188](https://arxiv.org/abs/2410.17188)（中，摘要） | 技能失效导致任务不可完成 | 按用户优先级最小化任务违规，给出理论条件 | 覆盖「无法完全恢复」时的降级语义 |
| **Huang, Yin, Li**, *Failure-Robust Multi-Robot Tasks Planning under LTL Specifications*, ASCC 2022；*Synthesis of Failure-Robust Plans…*, CASE 2023（低，仅搜索片段/IEEE） | 工作空间与移动性完全已知且确定；「a failed robot can no longer contribute to the completion」 | 目标为 **synthesize a reactive plan**；搜索片段提到构造确定性团队转移系统；Kalluraya 2023 引言对 [22] 的描述为「builds a product automaton modeling … as well as possible robot failures … control strategies that are reactive to failures can be extracted」 | **最直接的先例**：多机永久退出 + 事前合成应对故障的反应式策略。尽管其规格是 LTL/乘积自动机而非 STRIPS/BT，仍显著挤压「统一策略」的新颖性空间。**正文未读，须标注待核** |
| **RAYA**, [arXiv:2609.21690](https://arxiv.org/abs/2609.21690), 2026-09-18（中，摘要） | 单四旋翼／自动驾驶、连续控制、学习的可恢复性裕度 | 原句：*"Recoverability must inform actions while they are chosen rather than veto them afterward"*；把 learned finite-horizon recoverability margin 放进带硬约束的最优控制器 + 有界调度器；7,200 仿真 episodes；35g Crazyflie 40 次硬件飞行 | **与本选题核心口号几乎同句**。但对象是连续控制裕度，不是符号可完成性／多机永久失效；且是学习组件，无 sound/complete 符号保证 |
| **LOGIV**, [arXiv:2610.40016v3](https://arxiv.org/html/2610.40016v3), 2026-11-02（中，全文） | PDDL 高层计划 + VLA/WAM 执行、视觉观测、预定义扰动 | 口号「keeping the physical conditions needed for future steps valid」；任务图含 condition-support 与 resource-ordering 边；**保留未完成动作**、反向 `Backstep` 求 `g_rep`、VAL 符号验证完整 continuation；含 VLM-RP-BT 基线；RoboTwin V2 / BiCoord 20 任务、3 backbone、真机 12/30→17/30 | 高度相关但属**事后验证＋局部修复**，恰是 RAYA 反对的「veto afterward」；自述 "without guarantees of minimality or completeness"、"validation … without guaranteeing perception accuracy or physical success"；扰动是外部条件失效（支撑被移开），不是机器人永久失效 |
| **Distinguish or Homogenize / LCPI**, [arXiv:2609.36741](https://arxiv.org/abs/2609.36741), 2026-09-29（中，摘要） | **不可逆资源耗尽**、latent fault models、单 agent／微服务与 MiniGrid | 原句「correctness is evaluated at the state the agent reaches rather than at the initial state」；Last Identifiable Margin、Exact-LIM recursion、RBCP 带硬 worst-case failure constraint；sham control 验证收益来源 | 与「故障前资源决策」同构，是**不利**证据；但故障是潜在模型辨识而非多机永久退出 |
| **AgentChord**, [arXiv:2605.11951](https://arxiv.org/abs/2605.11951), RSS 2026（中，摘要） | 双臂操作、agentic task graph | **执行前**在图中预置 anticipatory recovery branches，低延迟监视器触发**已编译的恢复**且无需重规划 | 「执行前预置恢复分支」已有；但是静态分支预置，不是「选择动作时保持恢复能力」 |
| **Ingrand**, *A formal implementation of Behavior Trees to act in robotics*, [arXiv:2502.11904v3](https://arxiv.org/abs/2502.11904), 2025（中，摘要） | BT 形式语义 | BT→Fiacre/TTS，Tina 离线 LTL/CTL 验证、Hippo 运行时验证；在线执行形式模型替代常规 BT 引擎 | BT 的形式验证与运行时验证已有；使「把策略编译成 BT」更接近工程层而非新原理 |
| **Zapf, Roveri, Martin, Manzanares**, *Constructing Behavior Trees from Temporal Plans*, [arXiv:2406.17379](https://arxiv.org/abs/2406.17379), 2024（中，摘要） | PDDL 2.1 时间计划、事件/时间约束 | plan→STN→BT，deordered/partial-order；「ensures the correct execution of plans, including those with required concurrency」；PlanSys2 真机 | 规划到 BT 的系统化执行映射已有；未处理机器人故障 |
| **Tadewos, Newaz, Karimoddini**, winning-set BT, 2022, [DOI](https://doi.org/10.1016/j.eswa.2022.117022)（中，摘要） | F-LTL 分解、子公式 | 分解→子 BT→安全/可达区域→winning set→组合协调器，「execution guarantees the satisfaction」，正确性已证明 | 「分解＋赢域＋BT＋保证」不能单独构成区别 |
| **Kelareva et al.**, *Factored Planning Using Decomposition Trees*, [IJCAI 2007](https://www.ijcai.org/proceedings/2007/313)；**Wehrle et al.**, *Graph-Based Factorization*, [IJCAI 2016](https://ijcai.org/proceedings/2016/465)（中，正文页） | 经典确定规划、cutset/共享变量、因子化 | dtree 抽象动作/holes 细化与回溯（complete、长度最优）；2016 定理1/推论1 保持状态对应与最优代价，§5 展示因子化可改善 treewidth/local width 参数界 | 说明**表示变换本身可以成为实质贡献**，因此不能因「基线能采用同一表示」就一票否决；但本课题没有给出新的因子化／接口发现 |
| **BT2Automata**, HSCC 2025, [DOI](https://doi.org/10.1145/3716863.3718042)（低，ACM 403） | BT→自动机 | 面向时序逻辑的形式控制综合 | 仅线索，正文未核 |

### 4.1 时间维度（独立复核强调，必须保留）

MRBTP 为 2025-02（AAAI 2025）；RAYA(2609)、LOGIV(2610)、AgentChord(2605)、D-or-H(2609) 均**晚于**原论文。因此「方向拥挤」描述的是截至 2026-11 的状态，**不能回溯否定原作当时的定位**；也不能用这些后发工作直接论证「原论文当时应做出什么」。

---

## 5. 真实缺口判断

### 5.1 已被挤压的部分

1. 「正常动作会提前耗尽恢复所需能力」这一核心直觉，已被 RAYA 以几乎相同语句形式化。
2. 「已完成动作提供的条件可能后来失效、需保持未来所需条件有效」已被 LOGIV 用显式任务图与 Graph Gate 实现并验证。
3. 「不可逆资源耗尽下，正确性应在到达的状态而非初态评估」已被 LCPI/RBCP 形式化。
4. 「执行前预置恢复分支」已有 AgentChord；「故障后局部重分配 + 有保证的重规划」已有 Kalluraya CD C 2023（含命题级保证）；「乘积自动机建模故障并提取反应式控制策略」有 Huang/Yin/Li 2022–2023 的直接先例（待全文核）。
5. 「分解＋赢域＋BT＋保证」「BT 形式语义与运行时验证」「时间计划→反应式 BT」均已有工作。
6. 本课题自身已证明：阶段接口摘要与允许同样结构的强基线逐对象同构；显式分解与完整增广博弈同阶。

### 5.2 不能据此一票否决的部分（独立复核）

这些方法**不是同一问题**，把「任意前瞻」都算作「恢复能力保持」是概念拉伸：

| 方法 | 实际对象 | 与当前模型的关键差别 |
|---|---|---|
| RAYA | 连续可达裕度、学习组件、单机 | 非符号可完成性、非多机永久退出、无声称 sound/complete |
| LOGIV | 外部扰动使条件失效、事后修复 | 非机器人永久失效；无 minimality/completeness；不保物理成功 |
| Kalluraya | 能力/技能失效后重分配 | 故障后反应式，非故障前统一策略；Remark III.8 自认不保物理可行 |
| D-or-H | latent fault model 辨识 | 不可逆资源 + 风险预算，但单 agent、非机器人退出 |
| AgentChord | 静态预置恢复分支 | 非「选择时保持」；无形式化保证 |
| Ingrand/Zapf | BT 验证与计划→BT 映射 | 不构造容错策略 |

**「直觉已被覆盖」与「带保证的符号多机结果仍缺」可以同时成立。**本轮不做「已完全被覆盖」的认证。

### 5.3 仍可能可辩护的窄空间

同时满足以下四项者，在已核对来源中未见直接对应：

1. **多机器人永久退出**（不是能力退化、外部条件失效、latent model）；
2. **符号 STRIPS**／已知确定动作；
3. **事前硬约束**，且给出 `soundness + completeness` 级别的形式保证；
4. **BT 实际执行**＋运行时验证的策略映射。

但这只是「组合差异」。要成为贡献，必须产出新保证定理、不可能性结果或下界（例如「homogeneous backup 是永久退出下保持可完成性的充要条件／最小冗余下界」），或统一的比较格并证明边界。**仅称为「把已有要素连起来」不足以支撑 TRO。**

### 5.4 使窄空间进一步收窄的直接先例

- Kalluraya 2023 引言对 [22] 的转述：乘积自动机同时建模多机状态、规格与**可能的机器人故障**，从中提取**对故障反应式的控制策略**。
- 2023 CASE 搜索摘要原句：「a failed robot can no longer contribute to the completion」＋目标为 synthesize a reactive plan。
- 两者合起来意味着「统一策略应对机器人永久退出」在 LTL/乘积自动机路线已有先例；我们的差别主要落在 STRIPS 表示与 BT 执行。**必须读这两篇全文后才能断言差别是否实质**，本轮正文未解析，标注为待核。

### 5.5 只是设定差异、不足以构成贡献的部分

连续/符号、单机/多机、故障类型、事前/事后、BT vs 乘积自动机/Fiacre、MiniGrid/VirtualHome/144 格 vs 纸面耗材例——除非各配可迁移定理，或证明某设定下已有保证失效，否则都只是模型选择。

### 5.6 内部张力（诚实记录）

原 MRBTP 真实任务无严格不可逆资源（矩阵 token 有 `Release`），纸面耗材例不对应真实工件。这同时：

- 削弱「我们能做 D-or-H/LOGIV 做不了的场景」；
- 削弱「我们与它们问题不同」的辩护。

若要继续这条线，必须先回答：**在真实 Warehouse/VirtualHome 或 144 格任务上，哪个具体配置会因正常动作永久失去恢复能力？** 本轮未找到已记录的该类实例。

---

## 6. 结论与停止边界

### 6.1 结论

**降级改锚定**：不以「首次提出恢复能力保持」立论，改为「已知原则在 MRBTP 设定下的实例化 + 可证比较／保证定理」。这不否定问题价值，也不宣称已被完全覆盖。

### 6.2 仍可接受的三种贡献形态

1. **可证的保证定理／不可能性结果／下界**，在上述窄空间内给出已核对方法未覆盖的结果。
2. **可证的比较框架**：在原 MRBTP 真实任务族上，把 backup structures、局部重分配、乘积自动机式反应策略、运行时验证统一到同一比较格，给出边界与代价结论；不宣称新原理。
3. **规划—执行的可靠连接**：若确有未解决的技术困难（BT 调度限制、RUNNING 阻塞、意图共享信念与真实态不一致），给出可验证的映射与保证；不能只是包装已有策略。

### 6.3 不再做的事

- 不再扫更多文献来「找空白」；摘要级证据不足以支撑新颖性断言。
- 不再用新的纸面小例自证必要性；不再设计新摘要、新剪枝、新证书来延续同一循环。
- 不靠加入异步、多次故障、LLM、VLA、实机或扩大任务矩阵来挽救缺口。
- 不以「别人也能采用我的表示」作为否定创新的理由（IJCAI 2016 表明表示变换可以是实质贡献）；也不以「别人没用 BT」作为创新证明。
- 不改写历史文档；已停止的候选保持停止状态。

---

## 7. 下一步：只回答一个二值问题

### 7.1 唯一任务

> **能否写出一条在「多机器人永久退出 + 符号 STRIPS + BT 实际执行」设定下、均不被第4节来源覆盖、且可证明的保证定理（或不可能性／下界结果）？**

只允许一个聚焦交付，不再扩大范围。

### 7.2 必须先填的对照表（不再新增文献）

对每条已核对来源填：故障类型｜事前/事后｜保证及其**自我限定条款**｜状态表征｜机器人数量｜执行与验证映射｜是否覆盖目标定理。

重点核对三条边界：

1. Kalluraya 2023 **Remark III.8**（重分配约束不足以保证物理可行）；
2. LOGIV 的 *"without guarantees of minimality or completeness"* 与验证不保物理成功；
3. LCPI 的 Exact-LIM 适用故障类，及 Huang/Yin/Li 2022–2023 两篇全文（本轮 PDF 未解析，须补读）。

### 7.3 分支决定

| 结果 | 动作 |
|---|---|
| 能写出且可证 | 改锚到该定理；据此重新定义方法、保证与最小验证，不更换整体问题 |
| 不能 | 转为第6.2节第2种「比较框架」，以已有 144 格矩阵与 Controlled Comparison 为基础组织扩刊；不声称新问题，也不继续算法细节循环 |

### 7.4 交付与验收

只交一份技术论证：目标定理的精确陈述、证据边界、与最相近方法的逐项区别、证明草稿或明确的反例。若结果仍是「组合已有要素」，按「不能」分支处理。本轮不启动实现、不跑新矩阵、不改论文正文。

---

## 8. 写入边界与索引

本轮完成：

- 新建本文；
- 在 `TRO_RECOVERABILITY_PRESERVATION_DECISION_20261110.md` 与 `TRO_RECOVERABILITY_PRESERVATION_RESEARCH_PLAN_20261110.md` 顶部追加最新状态入口；
- 在 `DOCUMENT_CHANGE_LOG.md` 追加本轮记录。

本轮**未**做：修改算法、执行器、TRO 正文、实验数据、预算、依赖或 Git；未运行任何规划器／测试／实验；未提交 Git；未修改 memory。其他任务已有的 dirty 内容保持不变。

相关文档：

- [选题决策与逐轮讨论](TRO_RECOVERABILITY_PRESERVATION_DECISION_20261110.md)
- [研究计划](TRO_RECOVERABILITY_PRESERVATION_RESEARCH_PLAN_20261110.md)
- [A0／A1 核查](TRO_RECOVERABILITY_PRESERVATION_A0_A1_ANALYSIS_20261110.md)
- [统一策略分离与结构优势审计](TRO_RECOVERABILITY_PRESERVATION_STRUCTURE_AUDIT_20261110.md)
- [阶段接口摘要最终审计](TRO_STAGE_INTERFACE_SUMMARY_FINAL_AUDIT_20261110.md)
- [选题复核 HTML 报告](../research-reports/tro-contribution-selection-review-20261110-0302.html)
- [故障闭包候选 HTML 报告](../research-reports/mrbtp-fault-closed-contribution-20261110-0226.html)
- [文档变更日志](DOCUMENT_CHANGE_LOG.md)
