# MRBTP 算法解读：论文 ↔ 本仓库代码对照

> **用途**：一次性读懂论文算法 + 本仓库实现，并作为以后检索的索引。
>
> | | |
> |---|---|
> | 论文 | *MRBTP: Efficient Multi-Robot Behavior Tree Planning and Collaboration*, AAAI 2025 Oral, arXiv:2502.18072 |
> | 论文文件 | `docs/cys/MRBTP.pdf`（18 页：正文 8 页 + 参考文献 + 附录 A 证明 / B 局限 / C 实验） |
> | 代码库 | 本仓库（论文科研代码库的精简可跑版，只保留 MiniGrid 链路） |
> | 整理日期 | 2026-11-05 |
> | 阅读范围 | `docs/cys/MRBTP.pdf` 全文；`core/btp/`、`core/behavior_tree/base_nodes/`、`core/envs/`、`app/`、`examples/paper_reproduction/` |
>
> **路径约定**：本文所有路径均相对**仓库根目录**（`mrbtp-demo/`），而非本文所在的 `docs/cys/`；所有命令行也一律在仓库根目录执行。同目录的论文 PDF 即 `MRBTP.pdf`。
>
> **一句话**：给 N 个机器人一个符号化目标 → 用**从目标出发的回链搜索**，把目标"倒着推"成 N 棵**行为树**（每机器人一棵）→ 运行时逐 tick 执行，靠**共享信念**协调。正确性靠跨树扩展，效率靠意图共享与子树预规划。

---

## 0. 检索速查（先查这里）

### 0.1 术语 → 代码位置

| 概念 | 论文 | 代码位置 |
|---|---|---|
| 跨树扩展（核心） | Alg.1 line 13-14 / 附录 Alg.3 | `core/btp/base/planning_agent.py:126` `outside_expand()` |
| 树内扩展 | Alg.1 line 11-12 | `core/btp/base/planning_agent.py:122` `inside_expand()` |
| 一步展开（选前提动作 + 算 $c_a$） | Alg.1 line 4-9 | `core/btp/base/planning_agent.py:72-105` `one_step_expand()`；筛选谓词 `:107 is_consequence()` |
| 主搜索循环 | Alg.2 / 附录 Alg.4 | `core/btp/multi_robot_basic.py:47`（FIFO）、`core/btp/multi_robot_optimal.py:105`（最小堆） |
| 剪枝 `HasSubSet(c, CE)` | Alg.2 line 7 | `core/btp/base/planning_agent.py:115` `has_no_subset()` |
| 终止 `c ⊆ s0` | Alg.2 line 10 | `core/btp/multi_robot_optimal.py:188` `start >= condition` |
| 回链图节点 | $c_a$ / $C_{new}$ | `core/btp/base/planning_condition.py:17` `PlanningCondition` |
| 图 → BT | `Sequence(ca,a)` / `Fallback(...)` | `core/btp/base/planning_agent.py:226` `create_anytree()` |
| 动作模型 $M(a)=\langle pre,add,del\rangle$ | Eq.(1)/(9) | `core/envs/gridenv/minigrid/planning_action.py:5` `PlanningAction`；各动作类 `get_planning_action_list()`（如 `behavior_lib/Action/Toggle.py:19`） |
| 算法门面 | MRBTP | `core/btp/multi_robot.py:42` `MRBTP`（历史别名 `DMR = MRBTP`，`:204`） |
| 意图队列 $I$ | Eq.(4)(5) 前 | `core/envs/base/env.py:67-73` `blackboard["task_agents_queue"]` |
| 信念空间 $BS/BF$ | Eq.(4)(5) | `core/envs/gridenv/minigrid/agent.py:68-130`；字段 `agent.predict_condition` |
| Condition 节点查信念 | Intention Sharing 段 | `core/behavior_tree/base_nodes/Condition.py:11`；实例 `behavior_lib/Condition/IsOpen.py:25` |
| Action 阻塞（blocking） | "Parallelism and Blocking" 段 | `core/envs/gridenv/minigrid/behavior_lib/base/Action.py:8` `check_if_pre_in_predict_condition()` |
| 信念开关 / 消融 | — | `app/executor.py:226` `_disable_belief_sharing()`；CLI `--no-share-belief` |
| 子树折叠 Eq.(6)-(8) | Optional Plugin 段 | `core/utils/composite_action_tools.py:44` `plan_sub_bt_from_filtered_actions()` |
| 固定序列反向规划 | "Subtree Pre-planning" | `core/btp/composite_action.py:22` `CABTP` |
| 子树控制节点（论文名） | `EnterSubtree` / `RunningSubtree` / `ExitSubtree` | **本仓库无同名节点**；等价实现见 `core/btp/base/planning_agent.py:274-322` 的 `IsSelfTask` / `SelfAcceptTask` / `FinishTask` |
| 论文口径的忠实复现 | Alg.2 全文 | `examples/paper_reproduction/repro/btp_adapter.py:141` `_paper_search()`、`repro/core.py:148` `_tick()` / `:199 simulate()` |

### 0.2 关键文件清单（按阅读优先级）

| 优先级 | 文件 | 看什么 |
|---|---|---|
| ★★★ | `core/btp/base/planning_agent.py:72-130` | 一步扩展 + 两种挂载，约 60 行，算法内核 |
| ★★★ | `core/btp/multi_robot_optimal.py:105-194` | 主搜索循环（真实使用的是这个） |
| ★★★ | `core/btp/base/planning_agent.py:226-331` | 回链图 → AnyTree → BTML 的结构变换 |
| ★★ | `examples/paper_reproduction/repro/btp_adapter.py:1-37, 141-230` | **明确列出 demo 与论文口径的三处差异**，读论文时必须对照 |
| ★★ | `core/envs/gridenv/minigrid/agent.py:50-130` | 意图队列与 $BS/BF$ 累积 |
| ★★ | `app/planner.py:46-163` | 编排层：动作模型 → 宏 → 搜索 → BT |
| ★ | `core/btp/multi_robot_basic.py:47-78` | FIFO 基线，最短的搜索循环 |
| ★ | `core/btp/multi_robot.py:102-188` | 门面 + BT 合成 |
| ★ | `app/executor.py:86-190, 226-250` | 逐 tick 执行 + 信念消融 |
| 参考 | `README_STUDY_GUIDE.md`、`core/btp/README.md` | 仓库自带的阅读路线与命名对照 |

### 0.3 常用运行入口

```bash
# 主线 demo（app/run.py:60 的参数定义）
python -m app.run --smoke --renderer none          # 8x8 快速自检
python -m app.run --scenario warehouse --renderer pygame
python -m app.run --planner basic                  # 切 FIFO 基线 MABTP
python -m app.run --no-composite                  # 关掉宏子树
python -m app.run --single-expand                 # 规划期分工（牺牲完备性）
python -m app.run --no-share-belief               # 信念共享消融
python -m app.verify                              # 带重试的回归入口（执行有随机性）

# 论文图表复现
.venv/bin/python examples/paper_reproduction/repro/run_all.py       # 忠实复现（Table1-4 / Fig4）
.venv/bin/python examples/paper_reproduction/exp_table1.py --seeds 10  # 缩小规模近似复现
```

> 注意：执行非确定性，单次约 70% 成功率，`app/verify.py` 用最多 5 次重试兜底；原因见 `README_STUDY_GUIDE.md:177-193`。

---

## 1. 论文概览

### 1.1 要解决什么

给定 N 个能力不同的机器人和一个符号化目标，自动为**每个机器人**生成一棵行为树，使这 N 棵树组成的系统能从初始状态**有限时间内到达目标（FTS）**。

| | 挑战 | 论文对策 |
|---|---|---|
| **异质动作** | A 的动作前提只有 B 能满足 | 跨树扩展（cross-tree expansion） |
| **同质动作** | 多机器人能做同一动作 → 需要容错备份，但会重复执行 | 保留备份结构 + 意图共享（intention sharing） |

对比已有方法：BT-Expansion（Cai et al. 2021）只做单机规划；演化计算/RL/LLM 直接生成 BT 缺乏可靠性保证；拍卖式多机方法依赖"通信可靠"假设。MRBTP 的定位是**首个具备 soundness + completeness 保证**的多机 BT 规划算法，且通信只提效、不是正确性前提。

### 1.2 形式化

- 单机器人 BT：$T=\langle f,r,\Delta t\rangle$，$f:2^n\to2^n$ 为状态转移，$r:2^n\to\{S,R,F\}$ 把状态划成成功/运行/失败区，$\Delta t$ 为 tick 间隔。
- 动作模型（STRIPS 风格）：$M(a)=\langle pre(a),add(a),del(a)\rangle$，
  $s_{t'}=f_a(s_t)=s_t\cup add(a)\setminus del(a)$（Eq.1 = 附录 Eq.9）。
  附录额外假设 $add(a)\cap del(a)=\varnothing$、$add(a)\cap pre(a)=\varnothing$（Eq.10/11）。
- 条件 $c$ 是状态 $s$ 的子集，$c\subseteq s$ 称"$c$ 在 $s$ 中成立"。
- **多机 BT 系统**（Def.1 = 附录 Def.4）：$\Phi=\langle\{T_i\}_{i=1}^n,f_\Phi,r_\Phi,\Delta t_\Phi\rangle$。
  $s_{t+\Delta t_\Phi}=s_t\cup\bigcup_{i=1}^n(add(a_i)\setminus del(a_i))$（Eq.2 = Eq.12）；
  团队返回状态（Eq.3 = Eq.13）：任一树 RUNNING → 团队 R；无 R 且有 S → 团队 S；全 F → 团队 F。
- **FTS / ROA**（Def.2 = Def.5）：$\Phi$ 从吸引域 $R$ 对条件 $c$ 有限时间成功，若 $\forall s_0\in R$ 存在有限 $\tau$，使 $t<\tau$ 时 $r_\Phi(s_t)=R$、$t\ge\tau$ 时 $r_\Phi(s_t)=S$ 且 $c\subseteq s_t$。
- **Problem 1**（正文；附录叫 Problem 2）：$\langle S,L,\{A_i\}_{i=1}^n,M,s_0,g\rangle$，解是用各自 $A_i$ 构造的 $\Phi=\{T_i\}$，使 $\Phi$ 从 $R\ni s_0$ 对 $g$ FTS。

> **为什么 BT 特别**：BT 每 tick 从根重新求值，规划产物是**反应式策略**而非脆弱的动作脚本；执行失败/环境变化时自动重选 Fallback 分支。这是 "behavior tree planning" 与经典 PDDL 前向搜索 / MAPF 的根本区别。

### 1.3 三大贡献

1. **MRBTP（Alg.1 + Alg.2）**：跨树扩展 + soundness/completeness 证明，复杂度 $O(|\bigcup_i A_i|\cdot|S|\cdot|L|)$。
2. **Intention Sharing**：运行时共享意图，消除冗余执行、把串行 BT 结构变成并行执行，兼顾容错。
3. **Subtree Pre-planning（可选插件）**：LLM 推理长程动作序列 → 预规划子树 → 加入动作空间并优先使用，降低规划时间和通信开销。

---

## 2. 算法主体：跨树扩展

### 2.1 一步扩展（正文 Alg.1 = 附录 Alg.3）

```text
ExpandOneRobot(T, A, c):
    T_new ← c;  C_new ← ∅
    for a ∈ A:
        if  c ∩ (pre(a) ∪ add(a)\del(a)) ≠ ∅   且   c \ del(a) = c:      # ① 前提动作筛选
            ca  ← pre(a) ∪ c \ add(a)                                     # ② 回归出新前提
            T_new ← Fallback(T_new, Sequence(ca, a))                        # ③ 追加备选路径
            C_new ← C_new ∪ {ca}
    if C_new ≠ ∅:
        if c 在 T 中:  用 T_new 替换 c                                     # ④ in-tree expand
        else:           T ← Fallback(T, T_new)                             # ⑤ cross-tree expand ★
    return T, C_new
```

三条必须读懂的设计：

1. **$c_a=pre(a)\cup(c\setminus add(a))$ 是标准 STRIPS 回归**：想让 $c$ 成立，执行 $a$ 前先让"$a$ 的前提"与"$c$ 中不由 $a$ 提供的部分"成立。筛选条件 `c \ del(a) = c` 排除会删掉 $c$ 的动作；第一条交集条件排除与 $c$ 无关的动作。
2. **`Fallback(c, Sequence(ca,a), ...)`**：首孩子 $c$ 表示"已成立就什么都不做"，后续每个 `Sequence(ca,a)` 是一条可选达成路径。Fallback 把所有备选**累积**起来，这正是 ROA 单调扩张的来源，也是同质动作产生"备份结构"的地方。
3. **cross-tree expand 是全部精髓**：$c$ 不在本树中 ⟹ 它是**别的机器人回链出的中间条件**。挂到根 Fallback 尾部 = "我可以替队友把这件事做到"。论文 Fig.1：人形机器人做不了 `Unload(Fruit,Package)`，但把 `Has(Fruit)` 压入公共队列，四足机器人通过跨树扩展在自己树上展开它。

代码里 ① 是 `is_consequence()`，② 是 `(action.pre | condition) - action.add`，④ 是 `inside_expand()`，⑤ 是 `outside_expand()`：

```126:130:core/btp/base/planning_agent.py
    def outside_expand(self, condition, premise_condition_list):
        """Attach a new precondition node under the goal root."""
        planning_condition = PlanningCondition(condition)
        planning_condition.children += premise_condition_list
        self.goal_condition.children.append(planning_condition)
```

`goal_condition.children` 正是 `create_anytree()` 中根 Selector(Fallback) 的子节点（`:229-236`），所以"追加到根尾部"这条语义被精确保留。

### 2.2 主循环（正文 Alg.2 = 附录 Alg.4）

```text
CU ← {g};  CE ← ∅;  for i=1..n: T_i ← Fallback(g)
while CU ≠ ∅:
    c ← Pop(CU)
    if ∃c' ∈ CE, c' ⊆ c:  continue                      # 剪枝
    for i = 1..n:
        T_i, C_new ← ExpandOneRobot(T_i, A_i, c)          # ★ 所有机器人扩展同一个 c
        if ∃c' ∈ C_new, c' ⊆ s0:  return {T_i}            # 立即返回解
        CE ← CE ∪ C_new;  CU ← CU ∪ C_new
return Unsolvable
```

三个要点：

- **所有机器人共享一个待扩展队列 $C_U$**，这是跨树协作能发生的机制；每个 $c$ 被全体机器人各扩展一次，而非各自独立搜索（BT-Expansion 基线正是各自独立，故成功率随同质性下降）。
- **终止判据**是初始状态 $s_0$ 满足某个新生成前提，不是"搜到 $s_0$ 本身"。
- `Fallback(g)` 初始化为"从 $\{s\mid g\subseteq s\}$ 对 $g$ FTS"（附录 Prop.8 归纳基础）。

### 2.3 证明链（附录 A）

| 结论 | 内容 |
|---|---|
| Lemma 1 | `Sequence(ca,a)` 从 $S_a=\{s\mid ca\subseteq s\}$ 对 $c$ FTS；关键用到 `c\del(a)=c` |
| Lemma 2 | $T_{new}$（一层 Fallback）从 $\bigcup_{ca\in C_{new}}S_a$ 对 $c$ FTS |
| Prop 6/7（正文 Prop 1/2） | in-tree 扩展使 ROA 从 $R$ 扩到 $R\cup S_{new}$ 且仍对 $g$ FTS；cross-tree 扩展使**本树**从 $S_{new}$ 对子目标 $c$ FTS |
| Lemma 3 | 一步扩展后全体新子树 $\Phi_{new}$ 从 $\bigcup_i S_{i,new}$ 对 $c$ FTS；**此处引入"最高优先级串行执行"假设** |
| Prop 8（正文 Prop 3） | 强归纳：第 $k$ 轮后 $\Phi^k$ 从 $R^k=R^{k-1}\cup\bigcup_i S_i^k$ 对 $g$ FTS |
| Prop 9（正文 Prop 4，soundness） | 返回时 $\exists c\subseteq s_0$ ⟹ $s_0\in R^k$ ⟹ 是 Problem 1 的解 |
| Lemma 4 | 条件数有限、动作数有限 ⟹ 有限时间终止 |
| Prop 10（正文 Prop 5，completeness） | 若 $C_U=\varnothing$ 仍无解，用从 $s_m\supseteq g$ 倒推到 $s_0$ 的**反证 + 归纳**（附录 p.13 Eq.14–16，分 $c\cap(pre\cup add\setminus del)$ 是否为空两种情况）证明任何可行解的每个状态必命中某个被扩展的条件 |

**复杂度** $O(|\bigcup_i A_i|\cdot|S|\cdot|L|)$：最坏需探索所有状态 $s\in S$，每次检查全体机器人的动作，每动作检查 $O(|L|)$。

### 2.4 隐含假设与论文自述局限（附录 B）

Lemma 3 / Prop 8 要求：**任一时刻只有最高优先级且前提满足的机器人执行动作**。否则：

1. **死锁**：1 号把 $s_1\to s_2$，2 号又把 $s_2\to s_1$，无限循环。
2. **离开 ROA**（附录给了具体反例）：$s=\{1,2\}$；$pre(a_1)=pre(a_2)=\{1,2\}$，$add(a_1)=\{3\},del(a_1)=\{1\}$，$add(a_2)=\{4\},del(a_2)=\{2\}$。单独作用得 $\{2,3\}$ 或 $\{1,4\}$ 都在 ROA，**同时作用得 $\{3,4\}$ 跑出 ROA**。

论文的处置：运行时加死锁检测，只在异常时退化成串行；绝大多数情况可安全并行。附录 B 另列三项局限：**不考虑动作代价、不保证解的最优性**；并行化未经显式调度；子树生成依赖 LLM（LLM 不可用即失效）。

> **论文编辑瑕疵（检索时别被绕晕）**：正文 Alg.1/Alg.2 ↔ 附录 Alg.3/Alg.4（附录 Alg.4 标题写成 "MABTP"）；正文 Prop.1–5 ↔ 附录 Prop.6–10；正文 "Problem 1" ↔ 附录 "Problem 2"；Eq.(1)(2)(3) = Eq.(9)(12)(13)；正文 p.4 有 "MRBTP Algorithm 4 gives the pseudocode"、"Proposition 9 can be proven by Proposition 8" 等交叉引用残留，附录出现 "Algorithm ??" 未解析引用。

---

## 3. 执行侧：意图共享（Intention Sharing）

### 3.1 机制

- 每个机器人维护**意图队列** $I=(a_1,\dots,a_m)$（记录其他机器人正在做的动作）；通信良好时全局一致。$j$ 是自己的动作 $a_j$ 在队列中的位置，无动作时视作 $j=m+1$。
- 信念成功/失败空间（Eq.4/5）：
  $$BS_i=\bigcup_{k<j}\big(add(a_k)\setminus del(a_k)\big),\qquad BF_i=\bigcup_{k<j}\big(del(a_k)\setminus add(a_k)\big)$$
  即"排在我前面的队友将要造成 / 消除的字面量"。
- **Condition 节点**：$l\in BS$ → 直接 SUCCESS；$l\in BF$ → 直接 FAILURE，**不查真实环境**。
- **Blocking**：若 $l\in BS_i$、$l\notin s$ 且 $l\in pre(a)$，则该动作**返回 RUNNING 但空转**，等队友真把状态改过来。
- 机器人进入/退出动作即广播，队列增删引起连锁反应，从而保持 BT 的反应性。

### 3.2 效果（论文 Fig.2）

两棵树都是 `Open(Door) → Walk(Package) → Move(Package)`。1 号先 tick 并广播 `Open(Door)`；2 号的 `IsOpen(Door)∈BS` 使条件节点直接 SUCCESS，于是 2 号**提前并行**走向包裹；但执行 `Move` 时门尚未真开 → blocking 空转等待。这样：

- 消除同质动作的冗余执行（备份结构仍保留，1 号失败时 2 号可接管，容错不丢）；
- 把串行的 BT 结构变成并行执行；
- 广播只需动作级意图，规划阶段已生成完整 BT，**断通信仍能完成任务**，通信只是提效。

### 3.3 代码实体

- 意图队列 $I$ = `env.blackboard["task_agents_queue"]`（`core/envs/base/env.py:67-73` 定义 blackboard 结构）。
- $BS/BF$ = `agent.predict_condition["success"/"fail"]`，累积公式在 `core/envs/gridenv/minigrid/agent.py:88-110`：

```88:107:core/envs/gridenv/minigrid/agent.py
            for i, agent in enumerate(self.env.blackboard["task_agents_queue"]):
                if i == 0:
                    agent.predict_condition = {
                        "success": set(),
                        "fail": set(),
                    }
                else:
                    agent.predict_condition["success"] = (last_predict_condition[
                                                              "success"] | last_sub_goal) - last_sub_del
                    agent.predict_condition["fail"] = (last_predict_condition["fail"] | last_sub_del) - last_sub_goal
```

`sub_goal = condition ∩ action.add`、`sub_del = action.del_set`（`core/btp/multi_robot_optimal.py:66-67`），即"这个宏动作将让哪些目标字面成真/失效"；后加入的任务会抵消先前的（`- last_sub_del` / `- last_sub_goal`），逐字对应 Eq.(4)(5)。

- Condition 叶子：`core/behavior_tree/base_nodes/Condition.py:11` + 各具体类如 `behavior_lib/Condition/IsOpen.py:25-34`（先查 `check_if_in_predict_condition()`，再查真实状态）。
- Action 阻塞：`core/envs/gridenv/minigrid/behavior_lib/base/Action.py:8-16`，`pre(a) & BS` 非空即返回 RUNNING。
- 消融开关：`app/executor.py:226-250` `_disable_belief_sharing()` 用 monkeypatch 换掉 `finish_current_task` / `update_current_task` 并清空所有 `predict_condition`，使节点只按真实状态求值。

---

## 4. 可选插件：子树预规划（Subtree Pre-planning）

### 4.1 动机

- 规划期：相同树结构被反复生成（尤其动作空间重叠时）。
- 执行期：每个短原子动作都广播，通信开销大且对长期调度无益。

### 4.2 做法

1. LLM 按机器人能力推理出动作序列 $A=(a_1,\dots,a_m)$。折叠成一个长程"宏动作"（Eq.6–8）：
   $$pre(A)=\bigcup_j\Big(pre(a_j)\setminus\bigcup_{k\le j}add(a_k)\Big),\quad add(A)=\bigcup_j(add\setminus del)-pre(A),\quad del(A)=\bigcup_j(del\setminus add)$$
2. **单机器人 BT 规划按固定顺序反向展开**得到子树结构（subtree pre-planning）。
3. 中间态可能破坏 $pre(A)$（Fig.3：`Get(Key)` 后 `Empty(Hand)` 不再成立），故引入三个控制节点 `EnterSubtree` / `RunningSubtree` / `ExitSubtree`：满足 $pre(A)$ 且未在跑本子树时进入；`RunningSubtree` 持续返回 SUCCESS 直到 `ExitSubtree` 或环境变化导致切换动作；可用 $add(a_m)$ 作子树标识。这样子树**像原子动作一样不重查总前提**。
4. 子树加入"包含其全部动作"的所有机器人的动作空间；规划时**优先于原子动作**，执行时**只共享子树的意图**。

### 4.3 LLM 环节

Prompt（附录 p.16 有完整 JSON 示例）含：任务信息（初始状态 + 目标）、环境对象、各机器人动作空间、few-shot 示例、system prompt（约束输出为 `multi robot subtree ls`，每机器人 1–5 条序列，动作按"前一动作的 add 是后一动作的 pre"排序）。自动 checker 对三类问题给反思反馈，最多 3 轮：①语法/对象/谓词错误；②序列不连贯、无法预规划成子树（附录 p.17-18 给了 `Toggle(self,door-0)` 与 `PickUp(self,ball-0)` 不连贯的具体反馈）；③每机器人序列数量不足。

### 4.4 实验结论（速记）

| 表 | 结论 |
|---|---|
| Table 1 | BT-Expansion 基线 SR 随同质性升高从 100% 掉到 4.6%；MRBTP 全档 100%（跨树扩展）。即使全同构，MRBTP 的 TS/RS 也更优（意图共享） |
| Fig.4(a) | 同质性越高、机器人越多，容错备份越多 → 动作失败概率 0.5 时 8 机器人仍约 50% 成功率 |
| Fig.4(b) | 意图共享显著抑制同质性带来的冗余执行，TS 更低 |
| Table 2 | Subtree + Subtree IS 组合 TS/RS 最低，Comm 远小于 Atomic IS |
| Table 3 | 子树预规划把 EC 从 ~8000 降到 ~147–384、PT 从超时降到 1.4–3.7s；Feedback (F) 进一步改善（LLM 单次响应约 4.2s） |
| Table 4 | LLM 推理能力越强（3.5-turbo → 4o-mini → 4o）子树越合理，TS/RS 略降；各模型上 Feedback 均有效 |

指标口径：SR 成功率、TS 团队并行步数、RS 各机器人步数之和、Comm 广播次数、EC 扩展条件数、PT 规划时间。设置：同质性 $\alpha$（=1 完全异构，=0 完全同构；附录 p.15-16 给出动作分配：`k=int(m×α)` 个额外机器人冗余分配）、FP 动作失败概率、Subtree/Atomic IS、F/NF 反馈。

---

## 5. 代码如何落地

### 5.1 完整数据流

```text
Scenario(goal, composite_library)                         # app/scenario.py
  → env.create_action_model()                            # core/envs/base/env.py:91
       每个 agent 一份 grounding 后的 PlanningAction(pre/add/del/cost)
       同时把 act.pre 写进 blackboard["action_pre"]（供 blocking 用）
  → env.get_initial_state()                              # minigrid_env.py:470
       用 Condition 节点逐一求值动作模型里出现的所有字面 → 得到 s0
  → CompositeActionPlanner.get_composite_action()        # 可选，core/utils/composite_action_tools.py:153
       宏序列 → CABTP 反向展开 → 折叠成 cost=0 的 PlanningAction + sub_btml
  → MAOBTP.bfs_planning() / MABTP.planning()             # 回链，得 per-agent PlanningCondition 图
  → create_anytree() → BTML → BehaviorTree               # 每机器人一棵可 tick 的树
  → execute(): 每 tick 每个 agent 各 tick 自己的树 → env.agent_step()   # app/executor.py:169
```

主入口：`app/planner.py:46 plan_behavior_trees()`（三步：动作模型 → 宏 → 搜索），`app/executor.py:86 execute()`。

### 5.2 伪代码 ↔ 代码逐行对照

| 论文 | 代码 |
|---|---|
| $M(a)=\langle pre,add,del\rangle$ | `PlanningAction`（`core/envs/gridenv/minigrid/planning_action.py:5`）。例：`behavior_lib/Action/Toggle.py:19-33` 的 `pre={IsClose(d),IsNear(a,d)}`、`add={IsOpen(d)}`、`del={IsClose(d)}`、`cost=1` |
| Alg.1 line 5 筛选 | `PlanningAgent.is_consequence()`，`core/btp/base/planning_agent.py:107-113` |
| Alg.1 line 6 $c_a$ | `premise_condition = (action.pre \| condition) - action.add`，`:81` |
| Alg.1 line 7 `Sequence(ca,a)` | `create_anytree()` 的 `sequence_node` + `add_conditions()` + `action_node`，`:243-265`；多个字面条件用 `composite_condition`（一个 Sequence 包起来），`:394-416` |
| Alg.1 line 8 `Fallback(T_new,Ta)` | 多个 `PlanningCondition` 孩子挂到同一 `selector_node`，`:248-252` |
| Alg.1 line 11-12 in-tree | `inside_expand()`：`:122-124` |
| **Alg.1 line 13-14 cross-tree** | `outside_expand()`：`:126-130` |
| Alg.2 line 1-4 初始化 | `PlanningAgent.__init__` 的 `{goal: goal_condition}`（`:59`）+ `create_anytree` 的 `anytree_root = AnyTreeNode(NODE_TYPE.selector)`（`:229`） |
| Alg.2 line 5-6 队列 | `MABTP` 用 `list.pop(0)`（`multi_robot_basic.py:60`）；`MAOBTP` 用 `heapq.heappop`（`multi_robot_optimal.py:151`） |
| Alg.2 line 7 剪枝 | `has_no_subset()`，`planning_agent.py:115-120` |
| Alg.2 line 8-9 全体扩展 | `for agent in planning_agent_list: agent.one_step_expand(...)`（`multi_robot_basic.py:64`、`multi_robot_optimal.py:157-164`） |
| Alg.2 line 10-11 终止 | `if self.start is not None and self.start >= condition: break`（`multi_robot_optimal.py:188`）；`start` 为真实成立的字面集，`>=` 即 $condition\subseteq start$ |
| Alg.2 line 14 Unsolvable | 主线无显式返回，队列耗尽/超时即结束并照常产出树 |

`MRBTP` 类（`core/btp/multi_robot.py:42`）只是门面：按 `with_comp_action` 选 `MABTP`（FIFO，无宏）或 `MAOBTP`（代价堆，支持宏），再把 BTML 合成 `BehaviorTree` 并导出 `robot-i.bt/.svg`；`DMR` 是同一类对象的历史别名（`:204`）。

### 5.3 代价优先堆（demo 的算法扩展）

```105:142:core/btp/multi_robot_optimal.py
    def bfs_planning(self, goal, action_lists, single_expand: bool = False) -> None:
        ...
        frontier: List[CondCostPair] = []
        heapq.heappush(frontier, CondCostPair(goal, 0))
```

`CostAwarePlanningAgent.one_step_expand()` 里 `new_cost = cost + action.cost`（`multi_robot_optimal.py:79`），而宏动作的 `cost = 0`（`composite_action_tools.py:72`）。**0 代价使堆优先弹出由宏生成的条件**，等价于论文"子树优先于原子动作"的加速策略。

- 这是 demo 的扩展：论文 Alg.2 是 FIFO/BFS，附录 B 明确说不考虑代价、不保证最优。`MAOBTP` 名字里的 "Optimal" 容易误导。
- `single_expand=True`（`multi_robot_optimal.py:165-186`）是另一个工程旋钮：每个弹出的条件只由一个 agent（round-robin 认领、认不到就下一个）扩展，在规划期显式做任务分工，分支因子不随队伍规模爆炸；代价是丢掉"让别的机器人接这个子目标"的分支，**牺牲论文证明的完备性**。
- 附带细节：`CondCostPair.__eq__/__lt__` 只比较 `cost`（`:37-41`），同代价元素在堆里不二次比较条件。

### 5.4 子树控制结构的代码变体

论文 Fig.3 的 `EnterSubtree/ExitSubtree/RunningSubtree` 在本仓库**不存在同名节点**。等价功能由 `create_anytree()` 的 composite 分支（`core/btp/base/planning_agent.py:274-322`）用三个 Fix 节点实现：

```text
Fallback(                                            # sel_comp_parent
  Sequence( IsSelfTask(id,...), CompositeAction(宏), FinishTask ),   # 已认领 → 跑子树，完成后撤销意图
  Sequence( Fallback(子条件分支...), SelfAcceptTask(id,...) )        # 未认领 → 前提满足就抢占任务
)
```

- `SelfAcceptTask.update()` 写 `agent.current_task` 并返回 RUNNING（`core/envs/gridenv/minigrid/behavior_lib/FixAction/SelfAcceptTask.py:19`）。
- `Agent.step()` 检测 `current_task != last_accept_task` → `finish_current_task()` + `update_current_task()`（广播）→ **二次 tick**（`core/envs/gridenv/minigrid/agent.py:50-66`）。
- 第二次 tick 时 `IsSelfTask` 命中 `last_accept_task["task_id"]`，转入第一分支（`FixCondition/IsSelfTask.py:14`）。
- `CompositeAction.update()` 每 tick 驱动挂进来的子 BT（`core/behavior_tree/base_nodes/CompositeAction.py:20`）；子树由 `BehaviorTree.new_node_with_lib()` 从 `btml.sub_btml_dict` 实例化（`core/behavior_tree/behavior_tree.py:144-161`）。
- `FinishTask` 调 `finish_current_task()` 从队列移除、重算所有人的信念，并返回 FAILURE 触发重选任务（`FixAction/FinishTask.py:12`）。

这套机制同时实现了"进入后不重查总前提"和"只共享子树意图"两个论文要求。注意 `composition_action_flag = (action.cost == 0)`（`multi_robot_optimal.py:65`）——**只有宏动作才会生成认领/广播节点**，这直接决定了下一节的差异 6。

### 5.5 一个具体推演（smoke 场景）

`app/scenario.py:268-305`：`goal = {IsInRoom(ball-0,room-1)}`，2 个机器人，宏库 `GetKeyAndOpenDoor` 与 `Move0BetweenRooms`（各 4 步）。

1. 堆弹出 `goal`；两个 agent 分别找能 add `IsInRoom(ball-0,room-1)` 的动作（原子 `PutInRoom` 与 0-cost 宏 `Move0BetweenRooms`），各生成 $c_a$ 并挂成根 Fallback 的分支 → **备份结构**。
2. 0-cost 宏生成的 $c_a$ 优先出堆；继续回链出 `IsOpen(door-0)` 等条件。这个条件未必是 agent-1 自己生成的，agent-0 在自己树上遇到它时走 `outside_expand` → **跨树扩展**（挂到根尾部，表示"我能替队友开门"）。
3. 某轮的 $c_a\subseteq s_0$（初始已满足，如 `IsClose(door-0)`、`IsHandEmpty(agent-0)`）→ break，规划结束。
4. 执行时 agent-0 认领 `GetKeyAndOpenDoor` 并广播 `sub_goal`；agent-1 的 `IsOpen(door-0)∈BS`，条件节点直接 SUCCESS，可提前走向门口；但 `GoBtwRoom` 的 pre 含 `IsOpen(door-0)` 而门还关着 → 阻塞空转，等门真开。即论文 Fig.2 的"并行 + blocking"。

---

## 6. 论文 ↔ 主线代码 的口径差异（最易误读，务必先读）

`examples/paper_reproduction/repro/btp_adapter.py:1-37` 自己列了前三处差异，以下逐条核对并补充：

| # | 论文 | `app/` 主线实现 | 影响 |
|---|---|---|---|
| 1 | Alg.2 line 10：新生成的 $C_{new}$ 中一旦有 $c'\subseteq s_0$ **立即返回** | 只对**弹出**的条件判 `start >= condition`（`multi_robot_optimal.py:188`），等价于晚一轮 | 多扩展一轮；`repro/_paper_search` 用 `ca <= start` 修正（`btp_adapter.py:197-199`） |
| 2 | 全局 $C_E$、**严格子集** $c'\subset c$ 剪枝 + 队列去重 | 每 agent 各自 `expanded_condition_dict`，判 `expanded <= condition`（非严格），队列无 `pushed` 去重 | 剪枝力度与 EC 口径不同；`repro` 加 `pushed` 与 `c0 < cond`（`btp_adapter.py:184-186, 200-202`） |
| 3 | 一次展开用进入时的 $C_E$ **快照** | 边遍历边写 `expanded_condition_dict`（`planning_agent.py:91`），同批次新前提互相影响 | `repro` 用 `_SnapshotMixin` 覆盖 `has_no_subset`（`btp_adapter.py:75-79`） |
| 4 | 无时间上限，靠有限状态保证终止 + 完备 | `max_time_limit=20s` 硬截断（`:190`）、`single_expand` 分工模式 | **主线 demo 不保证 sound/complete**，是工程近似 |
| 5 | Alg.2 是 FIFO/BFS，附录 B 明说不保证最优 | `MAOBTP` 用累计代价最小堆（"Optimal" 是 demo 附加变体） | 论文 MRBTP ≠ 最优规划 |
| 6 | Intention Sharing 有 **Atomic IS** 与 **Subtree IS** 两档 | `predict_condition` 只由 `SelfAcceptTask/FinishTask`（仅 composite 分支产生）驱动，广播的是宏的 `sub_goal/sub_del` | 主线实质**只有 Subtree IS**；Table 2 的 Atomic IS 消融只在 `repro/core.py::simulate` 的纯符号执行器里实现 |
| 7 | Eq.(6)-(8) + `Enter/Exit/RunningSubtree` + LLM checker/feedback | 用**手写宏库** `scenario.composite_library` 代替 LLM；三节点换成任务认领三节点；无 prompt、无反馈、无 VirtualHome | 插件的"LLM 推理"部分被整体移除 |
| 8 | 纯符号状态集 $S$，靠 $add\cap del=\varnothing$ 等假设 | 额外加 `env.check_conflict()` 互斥字面量剪枝（`IsOpen`/`IsClose`、同实体在两房间等，`minigrid_env.py:543`；另有 `planning_agent.py:137` 的后备实现） | 工程性剪枝，论文形式化里不需要（$S$ 本身只含合法状态） |
| 9 | 团队转移 Eq.(2) 写作 $s\cup\bigcup(add\setminus del)$ | 附录 Lemma 1 与 `repro/core.py:281` 的符号执行器都用 $s\cup add\setminus del$ | 论文正文/附录记法略有不一致 |
| 10 | 运行时需死锁检测来满足串行假设 | `app/executor.py:169-190` 按 agent id 顺序逐个 tick、逐个 `agent_step()` | 恰好就是串行，天然满足 Lemma 3 的假设 |
| 11 | 筛选条件为 $c\cap(pre(a)\cup add(a)\setminus del(a))\ne\varnothing$ | `is_consequence()` 用 `c & ((pre\|add) - del) != ∅`，把 `pre` 也减掉了 `del` | 若某字面同时在 `pre` 与 `del` 中，二者判定会不同（细微差异） |

**两套复现的区别**（`examples/paper_reproduction/README.md:1-16`）：

- `repro/`：忠实复现。规划算法仍复用 `core/btp`，只覆盖上述差异 1–3；执行侧自建纯符号执行器（`repro/core.py:148-313`）实现 Eq.(4)(5)、blocking、冗余动作签名去重、FP 失败注入与 TS/RS/Comm/EC/PT 六项指标。**验证论文结论看这里**。
- `exp_*.py`：用网格 demo 做的缩小规模近似复现（α 靠重分配宏库、FP 靠 monkeypatch、Comm 靠计数注入），只追求趋势形状，不追求数值一致。**理解可跑 BT 系统看 `app/` 主线**。

---

## 7. 关键洞察 / 常见误读

1. **搜索对象不是状态，是"条件集合"**（$2^L$ 的子集）。终止不是"到达 $s_0$"，而是"某个回链出的前提被 $s_0$ 满足"；复杂度里出现 $|S|\cdot|L|$ 也是这个原因。
2. **Fallback 结构 = ROA 的累积器**。每次扩展只是往根 Fallback 尾部或某条件节点下追加一条 `Sequence(前提, 动作)` 备选路径，所以 ROA 逐轮单调不减，soundness/completeness 才成立。
3. **任务分配不是独立模块，是跨树扩展的副产品**（`README_STUDY_GUIDE.md:120` 亦点明）。谁的动作能覆盖某个被广播的子目标，那部分树就长在谁身上；全仓库没有独立的 task-planning 模块。
4. **完备性的代价是串行假设**。附录 B 的死锁/离开 ROA 反例说明并行执行在理论上不安全；意图共享既是提效手段，也是把"串行 BT"安全改造成"并行执行"的机制（用 $BS$ 提前放行，用 blocking 阻止在假前提上真执行）。
5. **"规划"与"执行"是解耦的两层**：规划器只吃符号动作模型（pre/add/del），完全不碰栅格几何（`README_STUDY_GUIDE.md:71-73`）；这也是 `repro/` 能用纯符号执行器替代 MiniGrid 的原因。
6. **本仓库没有 POMDP、没有双向搜索、没有真正的 LLM 推理**；`predict_condition` 名字里的 "belief" 是"对队友意图效果的预测"，不是概率信念状态。

---

## 8. 继续深入的路径

- **只精读三处**：`core/btp/base/planning_agent.py:72-130`（一步扩展 + 挂载）、`core/btp/base/planning_agent.py:226-331`（图→树）、`examples/paper_reproduction/repro/btp_adapter.py:141-230`（论文口径的搜索循环）。
- **想改搜索策略**：`planning_agent.py:72 one_step_expand()`；**想改任务分工**：`MAOBTP.bfs_planning(single_expand=...)`；**想改协调**：`app/executor.py:226` + `core/envs/gridenv/minigrid/agent.py:68-130`。
- **做效率对比的现成指标**：`PlanResult.expanded_num`（扩展条件数）与 `planning_time`；比纯计时稳定（`README_STUDY_GUIDE.md:208-209`）。
- **想核对理论**：直接翻 PDF 附录 A（p.11-14）的 Lemma 1–4 与 Prop 6–10，配合本文 §2.3 的对照表。
- **相关设计文档**：`docs/cys/ARCHITECTURE.html`、`docs/cys/PLUGGABLE_BACKEND_DESIGN.html`、`docs/cys/REFACTOR_GUIDE.html`、`docs/PLANNING_OPTIONS.html`（文件名标记的 `不需要参考-MRBTP_TPAMI_Extension_Plan.html` 为后期规划稿，非本论文内容）。
