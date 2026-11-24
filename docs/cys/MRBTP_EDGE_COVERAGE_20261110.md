# MRBTP 动作关系逐边覆盖测试（2026-11-10）

> 用途：逐个把之前「未完全考虑」的动作关系边加进最小离散实例，实际跑 MRBTP，
> 看它是否还能规划并执行到目标。这是对 `MRBTP_ACTION_RELATION_MODELING_20261109.md`
> 中「先丰富领域模型，再判断哪些需求需要扩展框架」的实测落地。
> 状态：**首轮实测完成**；只判「能否表示并解决」，不判「是否构成方法贡献」。

---

## 0. 口径

- 之前把动作关系分成九类：使能、字面量互斥、禁止、触发、联动、消费/不可逆、类型兼容、失败反馈、时间同步。
- 已考虑的「1 个半」＝使能（完整）＋字面量互斥（只做了有限互斥，故算半个）。
- 本轮逐条补测其余 **7 类**：禁止、触发、联动、消费/不可逆、类型兼容、失败反馈、时间同步。
- 「解决」的判定与主链路一致：`MABTP` 规划出真实 BTML，再用和 `backends/virtualhome` 的
  `SymbolicAction` 相同的语义（`pre` 满足 → 原子提交 `(state|add)-del`）逐拍 tick；
  有限拍内达到目标 = `solved`，无进展/无解 = `unsolved`。

## 1. 方法

新增隔离模块 `examples/edge_coverage/`，不修改 `core` / `app` / 真实 VH 后端：

- `model.py`：`Action(pre/add/delete)` 与 `Case(start/goal)`，每条边一个正例（应解）＋可选负例（应正确拒绝）。
- `solve.py`：`MABTP` 规划 → 真实 `py_trees` 执行（无记忆控制节点，动作返回 RUNNING，条件读共享状态）。
- 动作名 `Step(agent-0,label)`，字面量一律用带参形式 `Pred(arg,...)`，避免无参谓词在 BTML 中被写成 `Pred()` 造成执行期格式不一致。

## 2. 逐边结果

| 边 | 正例 | 负例 / 缺口 | 结论 |
|---|---|---|---|
| 禁止 | `solved`（通电且完好：先 `ToggleOff` 再 `OpenMicrowave`） | `unsolved`（已损坏、无恢复动作：`ToggleOff` 需要 `IsIntact` 永不可满足，正确拒绝） | 用互补正谓词作前提即可表达 |
| 触发 | `solved`（把自动变化显式写成 `Fill` 动作：`PutMug→OpenFaucet→FillMug`） | `unsolved`（无 `Fill` 动作、无触发机制：`IsFilled` 只能由环境自动产生，当前主链路无规则闭包） | 显式建模为动作可解；真正的「条件满足即自动发生」需条件效果/规则闭包 |
| 联动 | `solved`（`TurnKnob` 一个动作同时改旋钮＋灶眼） | — | 多效果动作直接表达 |
| 消费/不可逆 | `solved`（`UseUp` 删除 `Available` 产出 `Result`） | `unsolved`（两份目标争用同一份不可恢复资源，正确揭示资源不足） | `del` 可用性＋无恢复动作即可表达 |
| 类型兼容 | `solved`（先 `SliceBread` 再 `PutInToaster`） | `unsolved`（无切片动作，`IsSliced` 永不可满足，正确拒绝） | 前提谓词 / grounding 过滤表达 |
| 失败反馈 | — | `needs_executor` | 非确定执行失败＋失败观测＋反馈重规划，超出 `pre/add/del` 编码范畴 |
| 时间同步 | — | `needs_scheduler` | 持续动作、资源占用、同步屏障、按持续时间调度，超出当前一拍符号执行 |

实测汇总（`PYTHONHASHSEED=0`，Python 3.11.9 / py_trees 2.2.3，未装新依赖）：

- 10 个实例：6 个 `solved`、4 个 `unsolved`（均为「应正确拒绝/应揭示缺口」的负例）。
- 动作序列从初始状态独立回放，逐步满足 `pre`、逐步生效，`solved` 者最终 `goal ⊆ state`，`unsolved` 者不达目标。

## 3. 结论

**禁止、联动、消费/不可逆、类型兼容这 4 类，现有 `pre/add/del` 就能表示并解决**——
只需把领域模型写完整（互补谓词、多对象效果、删除可用性、兼容前提），不需要改回归内核。

**触发边要区分两种情况**：把自动变化显式写成一个动作，MRBTP 能解；但「条件满足后环境必须自动变化（无论触发顺序）」需要条件效果或规则闭包，当前主链路没有，表现为目标不可达。

**失败反馈、时间同步两条边，当前纯符号主链路不覆盖**，分别需要执行器扩展（非确定结果＋失败观测＋反馈重规划）和调度扩展（持续动作＋资源预约＋同步屏障）。代码证据见 `examples/edge_coverage/run.py` 的 `MECHANISM_GAPS`。

这验证了建模笔记里的判断：**「当前域没建模」不等于「MRBTP 框架不能表示」**。七类边里五类只是缺领域模型，两类（触发中的自动部分、失败反馈、时间同步）才真正需要机制扩展。

## 4. 边界与未做

- 只测「能否表示并解决」，不测并发安全、最优性、可扩展性或方法贡献；这些仍按 `MRBTP_CONCURRENCY_DISCRIMINATION_20261109.md` 与 `TRO_EXTENSION_REASSESSMENT_20261109.md` 的要求另做。
- 实例是人为约定的最小离散任务，不是真实 AI2-THOR 动作规则或实机复现。
- 失败反馈、时间同步两条边本轮只给结论＋代码证据，不硬造语义不符的实例跑出误导结果。
- 未修复 `make_conflict_fn` 中跨 agent 的 `IsNear` 全局限制；本模块未用它（`env=None`），不涉及该问题。

## 5. 复现与产物

```bash
PYTHONHASHSEED=0 .venv/bin/python -m unittest examples.edge_coverage.test_edge_coverage -v
PYTHONHASHSEED=0 .venv/bin/python -m examples.edge_coverage.run --out outputs/edge_coverage/new_run.json
```

- 测试：`examples/edge_coverage/test_edge_coverage.py`（10 项通过）。
- 正式结果：`outputs/edge_coverage/edge_coverage_seed0.json`（含源码 SHA-256 与机制缺口）。
- 运行摘要：`outputs/edge_coverage/edge_coverage_seed0.log`。
- 未修改 `core/app/backends`、未提交 Git、未改 HTML、未接 AI2-THOR。
