# MRBTP 死锁/不收敛分析（2026-11-09）

> 问题来源：用户提出「现在的 MRBTP 会存在死锁问题吗？能解决吗？」，并给出
> MAPF 的 PIBT（Priority Inheritance with Backtracking）作为参考，要求先在原 MRBTP 上
> 建立确定性「执行不收敛」最小反例，再对比解法并尝试解决。

## 2026-11-09 后续纠正（优先于下文历史判断）

下文从少数成功实例推出「原子意图共享无死锁」「无失败时均收敛」的普遍结论，证据不足，现撤回。唯一提供者永久失效的实例在失效后已经无解，不满足「仍有解但执行不收敛」的判别要求；停止空转不等于恢复目标完成。优先级调度在该例的结论属于机制推理，不是完整配对实验。`recoverable_via_replan` 只报告规划状态，没有执行恢复计划至完成，不能当作恢复成功验证。搜索受限失败还必须区分超时与无解。

PIBT 的有条件可达性不能直接转移到一般 STRIPS/BT；意图撤销也不能等同于已实现 PIBT 回溯。新的任务是核查截图中的并发失效和保守拒绝，见 `MRBTP_CONCURRENCY_DISCRIMINATION_20261109.md`。以下历史正文保留追溯，不再作为一般无死锁证明或任务完成报告。

## 0. 一句话结论（历史，已受上述纠正限制）

**在原子意图共享（`use_atom_subtask_chain=True`，即论文的 Atomic Intention Sharing）下，原 MRBTP 没有经典的「循环等待死锁」；真正确定性的「执行不收敛」是「提供者动作失败 → 任务无解 → 系统空转」，其根源是失败机器人被永久跳过且缺少无解检测，而不是「有解却卡住」的资源/预测循环等待。**

PIBT 不能直接搬到 MRBTP：它解决的是 MAPF 的**几何顶点占用循环阻塞**（依赖图的双连通性保证存在绕行环），而 MRBTP 的不收敛是**符号意图依赖失效后的无解空转**。但 PIBT 的「回溯」思想有对应物——MRBTP 失败后「撤销失效意图 + 接替者重新选择」已经实现了回溯的一部分；缺的是「无解检测 + 停止」以及「失败机器人可重试/可恢复」的语义。

## 1. 验证环境与入口

- 执行链路：`examples/paper_reproduction/repro/legacy_runtime/`（真实 `py_trees` tick 的符号执行移植，对应老版本 `MiniCompEnv.step()` 逐机器人 tick）。
- 规划链路：`repro/btp_adapter.plan()` → `build_runtime()`。
- 失败注入：`SymbolicAction.update()`（`repro/legacy_runtime/nodes.py:66-71`），动作完成时以 `action_fail_p` 概率置 `agent.is_fail=True` 并返回 FAILURE；`env.step()`（`env.py:79-81`）对 `is_fail` 机器人**永久跳过**。
- 意图共享：`agent.step()`（`agent.py:99-114`）仅在 `use_atom_subtask_chain=True` 时调用 `finish_current_task()/update_current_task()` 维护 `task_agents_queue` 与 `predict_condition`。
- 探测脚本：`repro/exp_deadlock_probe.py`、`repro/exp_deadlock_fix.py`。

literal 必须使用 `谓词(参数)` 格式（如 `IsClose(r1)`、`L(o)`）；无参数的 `at`/`HasP` 会被 `parse_predicate_logic` 格式化为 `at()`，与状态字面量不匹配——这是本分析早期一次纯格式误判，已修正，与死锁无关。

## 2. 确定性不收敛反例

### 2.1 反例定义（`scene_failure_deadlock`）

- 2 个机器人，动作：
  - `agent-0`：`Provide(agent-0)`：`pre={}`，`add={L(o)}`，`duration=2`；
  - `agent-1`：`Consume(agent-1)`：`pre={L(o)}`，`add={G(o)}`，`duration=1`。
- 初始 `start={}`，目标 `goal={G(o)}`。
- **标称可解**：`Provide(agent-0) → Consume(agent-1)`（`plan` 返回 `solved=True`；`fp=0` 时 `rt.run()` 实测 `success=True, ts=3`）。
- 注入 `action_fail_p=1.0`（仅第一次失败，`FailOnlyFirst`），使 `agent-0` 的 `Provide` 在完成瞬间失败。

### 2.2 观测轨迹（真实 py_trees tick）

| tick | state | queue | agent-0 | agent-1 |
|---|---|---|---|---|
| 0 | `[]` | `[0]` | `Provide` RUNNING，广播 `L(o)` | `Consume` RUNNING（blocking 等 `L(o)` 真实成立） |
| 1 | `[]` | `[]` | `Provide` FAILURE，`is_fail=True` | 条件 `L(o)` 变 FAILURE，`Consume` INVALID，BT FAILURE |
| 2..∞ | `[]` | `[]` | 永久跳过（`is_fail`） | 永久 FAILURE 空转 |

### 2.3 机制

1. `agent-0` 失败 → `is_fail=True` → `env.step()` 永久跳过，不再提供 `L(o)`；
2. 失败当次 tick 内 `finish_current_task()` **正确撤销**了 `L(o)` 的意图（`queue` 清空、`predict_condition['success']` 清空）；
3. `agent-1` 的条件节点 `L(o)` 由 belief-SUCCESS 回落为真实-FAILURE，`Consume` 分支失效；
4. 因为只有 `agent-0` 能提供 `L(o)`，任务在失败后**无解**，系统每步重 tick 均 FAILURE，**无限空转**。

对照检查：这不是「跑满步数」的假象，而是 `state` 永久停留在 `[]`、`goal` 永远不可达、且失败后不存在任何可成功动作序列（见 §3.2 重规划验证）。

## 3. 对比基线

| 方案 | 对 `failure_deadlock` 的效果 | 证据 |
|---|---|---|
| **普通意图清理** | 无法解决 | MRBTP 已正确撤销 `L(o)` 意图（`queue=[]`、`predict_condition=[]`）；问题不是意图悬挂，而是失败后**无解**，清理意图不产生新提供者 |
| **明确优先级调度** | 无法解决 | 失败机器人已永久跳过，提升优先级不能恢复一个不可用的提供者 |
| **团队计划重规划** | **能检测无解并停止** | `plan(goal, state_after_failure, [acts[1]])` 返回 `solved=False`（仅剩 `agent-1` 无解）；据此可终止空转 |
| **失败后重规划 + 接替（原子意图共享）** | 有接替者时已能恢复 | `scene_no_recovery`（3 机器人，`agent-2` 也能 `Provide`）：`agent-0` 失败后意图撤销，`agent-2` 自行接替 `Provide`，实测 `GOAL REACHED` |

**关键对照**：`scene_no_recovery` 证明原子意图共享的失败恢复是**正确**的——失败者意图撤销后，接替者（`agent-2`）的条件节点回落为 FAILURE，走自己的 `Provide` 分支接替。因此 MRBTP 不收敛的边界是「失败后无解」，而非「失败后接替失效」。

## 4. 关闭意图共享是否死锁？

对论文 Fig.4(b) 提到「关闭意图共享常因重复劳动/死锁而步数暴涨或失败」的说法，本分析在**无失败**条件下做了最小核对：

- `scene_shared_pre`、`scene_two_package_mirror`、`scene_cross_wait`（`atom_is=False`）：均收敛；
- `build_warehouse(4, α)` 的 α∈{0, 0.5, 1.0}（`atom_is=False`，无失败）：均收敛。

**结论**：仅关闭意图共享、且**无动作失败**时，本分析未复现死锁。README 所述死锁/失败更可能出现在「无意图共享 **+** 动作失败」的组合（失败后各自为战、无接替协调），或 composite/LLM 子树意图共享场景。这两类尚未在本轮逐帧验证，列为待核实边界，不据此宣称已排除。

## 5. PIBT 适用性分析

PIBT（[Okumura et al.](https://arxiv.org/abs/1904.10030)，用户提供 PDF）核心：

- 每个 timestep 给每个 agent 唯一优先级；高优先级 agent 前进，低优先级让路；
- **优先级继承**：高优先级请求被低优先级占用时，低优先级临时提升；
- **回溯**：agent 无法前进时回溯排除被否决节点，沿优先级链传递；
- **可达性保证**：当环境图满足「所有相邻节点对都属于长度 ≥3 的简单环」（如双连通图）时，无论 agent 数量，所有 agent 有限时间到达目标。

**与 MRBTP 的本质差异**：

| | PIBT | MRBTP 不收敛 |
|---|---|---|
| 阻塞对象 | 几何顶点（agent 占格子） | 符号字面量（意图预测） |
| 死锁形态 | 顶点占用环、交叉移动冲突 | 依赖提供者失效后的无解空转 |
| 保证前提 | 图的双连通性（存在绕行环） | 无对应图结构；STRIPS 转移不可逆、无「绕行环」概念 |
| 解除手段 | 让路/绕行 | 重规划或停止（失败后常无替代路径） |

因此 **PIBT 的机制不能直接搬用**：MRBTP 没有「顶点绕行」可言，失败后往往就是无解，优先级继承也无法制造出一个不存在的提供者。

**可借鉴的只有「回溯」这一层**，且 MRBTP 已部分实现：失败后撤销失效意图、让接替者重新选择，就是符号版的回溯。缺的是：

1. **无解检测**：回溯后确认无解即停，而不是无限空转；
2. **失败语义分级**：区分「永久损坏」（`is_fail`，需重规划/停止）与「暂时失败」（可重试同一机器人），后者当前不存在。

## 6. 最小解决机制（已实现并验证）

`repro/exp_deadlock_fix.py` 实现「失败后从当前状态 + 剩余可用机器人重规划」：

- `scene_failure_deadlock` → `status=detected_unsolvable`（`tick=1` 即判定无解、停止，避免无限空转）；
- `scene_no_recovery` → `status=recoverable_via_replan`（`tick=1` 确认有接替方案，`remaining_agents=[1,2]`）。

这印证：**MRBTP 的「死锁」可解，解法不是 PIBT 式的优先级继承，而是失败后的无解检测与重规划/停止**；而接替本身（有解时）原子意图共享已经具备。

## 7. 结论与下一步

1. **修正直觉**：原子意图共享下 MRBTP 无经典循环等待死锁；「存在死锁」这一说法需要精确化——真实问题是「失败后无解的空转」。
2. **确定性反例已建立**：`scene_failure_deadlock`（标称可解、用 MRBTP 生成的 BT、稳定永久空转、非步数假象、排除普通格式/意图悬挂缺陷）。
3. **解决方向已确认**：失败后重规划 + 无解检测（含「永久 vs 暂时失败」语义）即可消除空转；无需引入 PIBT 的优先级继承。
4. **尚未核实的边界**：① 无意图共享 + 动作失败的死锁；② composite/LLM 子树意图共享（`use_comp_subtask_chain`）的意图悬挂。这两类若需作为扩刊问题，需先逐帧复现，再判断是否为普通重规划/清理可解决。

**对扩刊的意义**：纯符号、确定、无失败的 MRBTP 执行在当前语义下是收敛的；「失败后可恢复性」若要成为研究主线，需证明存在「失败后仍可解但简单重规划/意图清理不足以稳定接替」的场景——目前 `scene_no_recovery` 表明原子层面简单重规划已够，暂不支持把它拔高为新算法贡献。
