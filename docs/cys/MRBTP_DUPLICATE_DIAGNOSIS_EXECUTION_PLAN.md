# MRBTP 重复扩展诊断：分层执行计划与交接要求

> 日期：2026-11-08；状态更新：2026-11-09。
> 目的（历史）：把“先验证重复扩展是否值得研究”变成可逐项执行、可验收、可停止的任务。
> 读者：接手项目的开发者或模型；不要求记住此前对话。
> 路径：除特别注明外均相对仓库根目录 `mrbtp-demo/`。当前绝对路径为 `/Users/yishuaicai/mywork/mrbtp-demo`。
> 状态：**已归档的执行计划，不再作为待执行任务。** D0—D6 的诊断与判别已完成，结果以 `docs/cys/MRBTP_DUPLICATE_DIAGNOSIS_RESULTS.md` 为准；本文保留原始阶段设计、接口约定与验收口径供追溯。
> 归档依据：exact 回归缓存无净加速（memo/off 中位比 0.9924）、普通条件节点索引净负、R1 结构共享约 1.2× 且属实现层工程优化；重复扩展方向不存在值得研究的效率课题。
> 交付状态：**研究判别已收尾，交付未全部完成**——结果文档 §1、§6 记载 D3 完整边界清单与 D6 打包交付未独立交付，不得据此把 D0—D6 全部勾选为完成。
> 后续方向：见 `docs/cys/TRO_EXTENSION_NEXT_STEP_ASSESSMENT_20261109.md` 与 `docs/cys/DOCUMENT_CHANGE_LOG.md`。联合动作属独立候选，不以 R1 成功为前提；在线按需补树暂留备选。

---

## 0. 给执行者的首要指令（已归档）

> **2026-11-09 状态更新**：以下 1—8 条是 2026-11-08 制定时的执行约束，仅作历史追溯，**不再生效**。诊断与判别已经完成，不得再按本清单从头实施埋点、缓存、测试或实验，也不得据此把后续研究方向一次性实现。
>
> **当前唯一有效指令**：
>
> 1. 研究判别以 `MRBTP_DUPLICATE_DIAGNOSIS_RESULTS.md` 为准；缓存、索引、R1 不再作为扩刊贡献候选，不继续投入效率方向。
> 2. 仅补齐结果文档 §6 列出的 D3 完整边界清单与 D6 打包交付，然后冻结；不重跑诊断、不新增效率实验。
> 3. 联合动作候选另立最小实验（见第 13 节 R2 与 `TRO_EXTENSION_NEXT_STEP_ASSESSMENT_20261109.md`）；不以 R1 成功为前提，不与在线按需扩展同时铺开。
> 4. 仍禁止覆盖旧结果、修改历史问答正文、删除 `.codebuddy/`、自动提交 Git；未获确认不实施新研究算法。

### 历史约束（2026-11-08，不再执行）

1. 本轮只完成 **D0—D6：重复扩展诊断 + 不改变语义的 exact memo 基线 + 结论**。
2. 暂不实现角色化共享搜索、联合动作、LLM、通信、新启发式或最优规划。
3. 先验证基础接口和现有行为，再加观测，最后加缓存；不能同时改搜索算法。
4. 本计划中的新文件、新参数、新命令均为**待实现接口约定**，不是已经存在的功能。实现并通过 `--help` 后才能使用相应命令。
5. 每阶段按“前置条件 → 修改范围 → TODO → 验收 → 失败处理”执行；上一阶段验收不通过，不进入下一阶段。
6. 不擅自改 `docs/cys/` 中历史问答和算法笔记，不覆盖已有论文复现数据，不删除 `.codebuddy/`，不执行文档中其他无关脚本，不自动提交 Git。
7. 缓存无加速、重复率低、实验无法支持原假设，都是有效结果。禁止为了得到正结果修改任务、隐藏失败或更换指标口径。
8. 完成 D6 后停止，实现后续研究算法须另行确认。本计划不等于授权把后续所有研究方向一次性实现。

### 0.1 本轮唯一的研究问题

> 多机器人回归规划中的重复，主要来自可通过普通缓存消除的集合运算，还是存在值得进一步研究的搜索/结构冗余？

需要回答四件事：

- 重复计算到底有多少，集中在哪一层？
- 这些计算实际占用多少时间，而不只是次数多？
- exact memo 能减少多少计算，扣除查表和存储成本后是否加速？
- 剩余开销是否与能力模式、机器人身份绑定或输出 BT 规模相关？

### 0.2 不允许提前得出的结论

- “相同能力 ⇒ 具体 BT 完全相同”。
- “节点数随机器人数量线性增长 ⇒ 存在新的算法贡献”。每个机器人输出一棵树本来就有必要成本。
- “缓存没加速 ⇒ 必须设计角色化算法”。可能只是查表比集合运算更慢，或瓶颈在别处。
- “只在当前几个实例结果相同 ⇒ 证明 soundness/completeness”。本轮仅证明实现等价的测试证据，不是一般性定理。
- “论文口径适配器 ⇒ 已逐行等价于论文伪代码”。适配器也有实现约定，本轮冻结当前行为，不顺手纠正它。

---

## 1. 对上一轮口头方案的必要修正

| 原来容易误执行的表述 | 本计划的明确规则 |
|---|---|
| 把所有 `agent-i` 替换成 `<r>` | **禁止这样做。** 会把两个不同机器人压成同一个，丢失参与者互异、持有关系和跨树依赖。只有保留身份相等/不等关系的重命名才能用于描述性统计，且不能用于 exact cache。 |
| 用 `n_scan / n_unique_pair` 衡量重复率 | 两者事件范围不同，禁止相除。扫描、相关候选、回归请求、接受前提分别计数，并各自使用匹配的分子分母。 |
| 用现有 `expanded_num` 代表所有展开次数 | 适配器中 EC 是部分出队条件计数，不是动作扫描数，也不是机器人展开调用数。 |
| 直接扫描 `alpha={0,.33,.67,1}` | 先分清分配概率 `p`、实际每动作拥有者数 `k`、显示同质性 `h`。本计划主要按整数 `k` 生成，避免名称与取整混淆。 |
| 埋点版本的时间就是加速结果 | 审计、细粒度性能定位、正式墙钟基准分开跑。逐事件日志、规范化、集合去重均不得混入正式计时。 |
| memo 后 frontier/BT 大小应减少 | **exact memo 不得改变这些量。** 如发生变化，先判定缓存错误。结构增长是不同 `n` 的基线间比较，不是 memo 应取得的效果。 |
| 缓存只处理回归而收益小，就否定所有简单优化 | 只能否定该缓存层。若相关性检查、子集扫描、挂树是瓶颈，应补相应普通优化对照或标注证据不足。 |
| 三个旧符号域可代表一般机器人身份约束 | `repro` 的 flat/warehouse/pipeline 状态字面量都不含机器人身份，必须补身份敏感的最小控制例，不能直接外推到一般领域。 |

---

## 2. 当前代码事实：先核对这些，不必重新读全仓库

下面事实来自 2026-11-08 的静态检查；接手时按符号定位确认。如接口变化，先记录差异再调整计划，不机械使用旧行号。

### 2.1 必读文件与符号

| 文件 | 符号 | 用途 / 注意点 |
|---|---|---|
| `core/btp/base/planning_agent.py` | `PlanningAgent.__init__`、`one_step_expand`、`is_consequence`、`has_no_subset`、`inside_expand`、`outside_expand` | 真正执行动作扫描、回归、agent 内剪枝、创建规划图节点的位置。 |
| `examples/paper_reproduction/repro/btp_adapter.py` | `_SnapshotMixin`、`_PaperPlanningAgent`、`_expand_agent`、`_paper_search`、`plan` | 本轮实验唯一默认搜索入口。 |
| `examples/paper_reproduction/repro/core.py` | `Action`、`Cond`、`Act`、`Seq`、`Fall`、`PlanResult` | 输入模型、结果字段、有序符号树。 |
| `examples/paper_reproduction/repro/domains.py` | `assign_actions`、`build_warehouse`、`normalized_alpha` | 已有领域与动作分配器。 |
| `examples/paper_reproduction/repro/exp_robust_structures.py` | `build_flat`、`build_pipeline` | 复用生成器，不调用整套旧鲁棒性实验。 |
| `examples/paper_reproduction/repro/selftest.py` | 文件末尾直接执行入口 | 既有自检；包括部分执行期验证，不代表新的诊断已通过。 |
| `core/btp/multi_robot_optimal.py` | `CostAwarePlanningAgent`、`MAOBTP` | 仅用于辨认另一条调用链，本轮不修改该文件。 |

### 2.2 本轮调用链

`repro.btp_adapter.plan(cost_aware=False)`

→ `PaperMABTP.planning`

→ `_paper_search`

→ `_expand_agent` 为当前 agent 设置 expanded-condition 快照

→ `_PaperPlanningAgent.one_step_expand`（继承核心 `PlanningAgent`）

→ 创建规划图与纯符号 BT

→ `create_btml()`

关键限制：

- `_PaperPlanningAgent` 当前没有覆盖 `one_step_expand`。
- `repro` 的 FIFO 与代价堆都使用 `_PaperPlanningAgent`，不是核心 `CostAwarePlanningAgent`。仅在后者加埋点会漏掉本轮实验。
- `_SnapshotMixin.has_no_subset` 对快照使用包含相等的 `<=`；全局 CE 剪枝使用严格 `<`。不得统一成同一种规则。
- 当前发现新前提满足初始状态后，标记 solved，但完成本轮所有 agent 处理后才退出。不得改成内层立即退出。
- `pushed` 已有按条件去重，不能预设 frontier 一定随机器人数量膨胀。
- `plan_baseline()` 当前将 `solved` 写为 True，不可把它当作正确性 oracle。

### 2.3 当前计时与数据结构

- `expanded_num`：通过全局剪枝且未直接命中初始状态的出队条件数。
- 正常完整展开轮次下，应满足 `agent_expand_calls = n_robots × expanded_num`。
- `planning_time` 包含初始化、搜索、规划图更新和纯符号树挂载；不包含之后的 BTML 转换。
- 新增 `wall_plan_s` 单独包围整个 `plan()` 调用，保留原 `planning_time` 不重定义。
- `Action.signature` 只有 `(add, del_set)`，缺少 `pre`，**不能作回归缓存 key**。
- `Seq` / `Fall` 的 `.children` 有顺序语义；只可排序集合序列化，不可排序树的孩子或实际动作列表。
- `_find_cond` 的现有遍历优先级也影响挂载位置，不可顺手重写。

---

## 3. 总 TODO 与阶段依赖（2026-11-09 归档状态）

> 制定时各项均为未完成；下表按 `MRBTP_DUPLICATE_DIAGNOSIS_RESULTS.md` 回填实际状态，**不再作为待执行清单**。
> 口径：研究判别与实验主体已完成，但 **D3 完整边界清单、D6 打包交付未独立交付**，因此 D0—D6 **不能标注为全部完成**。

| 阶段 | 状态 | 依据 / 遗留 |
|---|---|---|
| D0 冻结基线与固定输入 | 已完成 | 输入快照、reference、环境记录已落盘 |
| D1 可关闭的诊断观测 | 已完成 | main 227 例 / 908 audit 行，观测与正式计时分离 |
| D2 exact memo 对照 | 已完成 | 物理回归计算减少 74.92%，语义等价门禁通过 |
| D3 语义不变性与计数验收 | **部分完成** | 1362 检查全通过、36 项测试全绿、3,894,081 对 trace 零差异；**完整边界清单未独立交付** |
| D4 小规模试验与主实验 | 已完成 | pilot/main 已跑，定稿报告 `d4_final_report_v2/` |
| D5 图表与证据分级结论 | 已完成 | 图表与 go/no-go 结论已生成并完成口径修复 |
| D6 交付可复现实验与下一步建议 | **部分完成** | 结论已给出且已停止研究投入；**打包交付未独立交付** |

依赖顺序（历史）：`D0 → D1 → D2 → D3 → D4 → D5 → D6`。

> **剩余唯一交付动作**：补齐 D3 完整边界清单与 D6 打包交付后冻结；不得重跑诊断，也不得借交付补做效率实验。

预期第一轮工作量（历史估算，已不适用）：熟悉代码且环境正常时约 2–3 个工作日；不是承诺。环境、基线正确性或等价验收阻塞时，优先报告，不赶时间跳过。

---

## 4. 文件与接口约定

### 4.1 允许修改的既有文件

1. `core/btp/base/planning_agent.py`
   - 增加默认关闭的观测入口和可选回归缓存引用。
   - 保持现有无配置路径、操作顺序和返回类型。
2. `examples/paper_reproduction/repro/btp_adapter.py`
   - 透传本次 plan 使用的观测器/缓存。
   - 增加出队、入队、全局剪枝、BTML 转换的观测位置。

其余核心规划器、执行器、目标接口、动作模型、既有复现实验默认不修改。若确实需要额外修改，先说明理由与影响范围；不要开展无关重构。

### 4.2 待新建文件

统一放在 `examples/paper_reproduction/repro/`：

| 新文件 | 职责 |
|---|---|
| `duplicate_diagnostics.py` | 观测器、指标归并、只读结构序列化、描述性重命名统计；无启动即运行实验的副作用。 |
| `duplicate_cases.py` | 固定测试例、受控分配、输入 JSON 序列化与读回、preset 配置。 |
| `exp_duplicate_diagnosis.py` | CLI、生成输入、调用原搜索、配对实验、超时/异常记录、落盘。 |
| `test_duplicate_diagnosis.py` | 标准库 `unittest` 自检；非零退出表示失败。 |
| `report_duplicate_diagnosis.py` | 读取结果离线计算指标与绘图，禁止为了画图重新运行规划。 |

如果已有同名文件，先阅读并保留现有内容，不盲目覆盖。

### 4.3 输出目录

每次实验使用一个全新目录，例如：

`examples/paper_reproduction/results/duplicate_diagnosis/20261108_pilot_01/`

目录至少包含：

- `metadata.json`：解释器、依赖、平台、Git commit/dirty、配置和指标版本。
- `inputs.jsonl`：每个完整、有序、可直接重建的输入。
- `reference.jsonl`：改动前默认规划结果，只用于 `reference` 阶段。
- `audit.csv`：观测计数、结构统计、终止状态。
- `bench.csv`：无详细观测的配对时间数据。
- `checks.jsonl`：等价验收结果及差异定位。
- `figures/`：离线图表。
- `summary.md`：本次实验的事实、限制与下一步决定。

实施者可在执行本计划时创建上述结果总结。不得覆盖父目录的 `SUMMARY.md` 或旧论文图表。输出目录已存在时默认拒绝；第一版不实现自动续跑或覆盖，用新 run 名重跑即可。

### 4.4 最小 API 约定

为 `plan()` 增加两个关键字参数，默认关闭：

- `diagnostics=None`：由调用者创建、保存一次调用的观测结果。
- `memo_mode="off"`：第一版只接受 `off` / `regression_exact`。

向适配器和 agent 透传，不在 `core/` 中反向 import `repro`。

建议核心 `PlanningAgent` 初始化两个私有属性 `_expansion_observer=None` 与 `_regression_cache=None`；适配器为本次调用配置它们。缓存可直接是映射，只存不可变值。观测器采用小接口，定义写在诊断文件中，核心只按约定调用，不依赖诊断模块的具体类。

观测器最小事件：

- 动作扫描：当前条件、动作、acting agent。
- 相关性拒绝。
- 回归结果：缓存 off/hit/miss、前提值。
- subset 拒绝 / conflict 拒绝 / 接受并创建节点。
- adapter 出队、全局剪枝、入队请求、重复拒绝、成功入队、终止原因。

模式区分：

- `audit`：事件计数与可校验 trace，不做逐操作计时。
- `profile`：小例子上的独立细粒度耗时定位；不能作为速度提升证据。
- `diagnostics=None`：正式性能基准，禁止创建事件对象、规范化、写日志或做全局去重统计。

保持现有 `PlanResult` 默认结构。不要为了传计数让所有调用方改返回值。

---

## 5. D0：冻结基线与输入

### 前置条件

只有本文存在；没有新的诊断算法。此阶段可以创建驱动的 `reference` 子集与固定输入工具，但尚不修改核心展开实现。

### TODO

- [ ] D0.1 检查工作树状态，记录已有用户修改，不回滚、不清理。
- [ ] D0.2 核对第 2 节调用链、实际函数签名和新文件是否已存在。
- [ ] D0.3 检查本地 `.venv/bin/python` 可运行及依赖能导入；当前配置记录为 Python 3.11.9，但未代替运行验证。
- [ ] D0.4 运行已有 `repro/selftest.py`，保存退出码、输出和耗时。基线失败则标记 BLOCKED，先定位既有问题，不能降低断言让它通过。
- [ ] D0.5 实现输入快照：保留每个 agent 的动作列表原顺序；动作的集合字段排序后写入 JSON；包括 `name/pre/add/del_set/cost/duration/kind`、`start/goal`、域参数和分配映射。
- [ ] D0.6 从同一输入 JSON 读回两次，验证动作顺序及集合语义不变。先禁止非原子 `seq`，遇到宏输入明确拒绝，不默默丢字段。
- [ ] D0.7 在修改核心前跑 `reference`：保存 `solved/timed_out/EC`、有序纯符号 BT 签名、总节点数；时间仅作为环境参考。
- [ ] D0.8 记录动作顺序规则、随机种子、同质性映射、搜索限制与输出路径。

### 现有可用验证命令

下列为已有入口，执行者需在获准实施后运行，不是本文已经运行的结果：

- `git -C /Users/yishuaicai/mywork/mrbtp-demo status --short`
- `/Users/yishuaicai/mywork/mrbtp-demo/.venv/bin/python --version`
- `/Users/yishuaicai/mywork/mrbtp-demo/.venv/bin/python /Users/yishuaicai/mywork/mrbtp-demo/examples/paper_reproduction/repro/selftest.py`

无需首先安装 pytest。新测试使用标准库 `unittest`。绘图采用现有 Matplotlib，运行前单独验证导入；未安装时先完成 CSV，可用兼容当前解释器的版本补依赖，但不得静默升级整个环境。Matplotlib 尚未由主 `requirements.txt` 保证，不要声称新环境天然具备。

### 验收

存在完整 `inputs.jsonl`、改动前 `reference.jsonl`、环境记录和自检结论。不得只保存随机种子而不保存实际动作分配与顺序。

---

## 6. D1：只观测，不改变搜索

### TODO

- [ ] D1.1 在核心展开中保留原有顺序：相关性检查 → 回归 → agent 快照剪枝 → conflict 检查 → 新节点 → 写字典 → 挂载。
- [ ] D1.2 增加第 6.1 节逻辑计数；observer 关闭时不计算这些统计。
- [ ] D1.3 在 adapter 记录 frontier 与 EC；不把队列重复拒绝变成新的剪枝。
- [ ] D1.4 对完成后的符号 BT 做只读遍历，保留孩子顺序。
- [ ] D1.5 保存小例子的完整有序事件序列用于 D3；大例子可按 unique key 聚合，但不能冒充有完整 trace。
- [ ] D1.6 增加显式测量容量上限；触及上限时标记 `measurement_limit` 并停止该审计，不悄悄截断后报告精确重复率。
- [ ] D1.7 完成后与 D0 reference 比较，先确认 observer 关闭的默认路径未改变结果，再比较 audit 路径。

### 6.1 逻辑计数的精确定义

所有计数均为单次 `plan`、跨全部 agent 聚合；需要时附 per-agent 分类。

| 字段 | 何时 +1 |
|---|---|
| `n_popped` | 每次从 FIFO 实际取出条件。 |
| `n_global_pruned` | 取出的条件被全局 CE 严格子集剪枝。 |
| `ec` | 复用当前适配器原计数，不重新定义。 |
| `n_agent_expand` | 每次实际调用某 agent 的 `one_step_expand`。 |
| `n_scan` | 每次准备对一个动作执行 `is_consequence`；缓存后也按逻辑尝试数计。 |
| `n_irrelevant` | 相关性检查返回 False。 |
| `n_regress_request` | 相关性通过、准备获得回归值；包含将被 subset 剪掉的候选。 |
| `n_regress_compute` | 实际执行原集合回归表达式，不含 cache hit。 |
| `n_memo_hit` / `n_memo_miss` | 仅 memo 开启时查表命中 / 未命中。 |
| `n_subset_pruned` | 候选被 agent 当前快照的剪枝拒绝。 |
| `n_conflict_pruned` | 候选通过 subset 后被环境 conflict 拒绝。 |
| `n_accepted` | 创建新的 `PlanningCondition`；不因条件相等而去重。 |
| `n_enqueue_request` | adapter 处理一个新生成前提，准备检查 pushed。 |
| `n_enqueue_duplicate` | 因已经在 pushed 中而不再入队。 |
| `n_enqueued` | 新前提实际入队，不含初始 goal。 |
| `frontier_peak_live` | 尚未出队元素数的最大值；FIFO 是 `len(fifo)-cursor`，不是 `len(fifo)`。 |
| `frontier_storage_peak` | 容器实际长度峰值，单独报告，避免把保留的已出队项算作活跃搜索。 |
| `bt_nodes_total` | 所有输出符号 BT 的节点出现次数总和，包含根与条件节点。 |
| `bt_nodes_exact_unique` | 保序、保身份、保动作标签的精确子树签名数。 |
| `bt_nodes_schema_unique` | 可支持范围内的描述性身份重命名签名数；不是可安全合并节点数。 |

计数恒等式（无异常、未截断的完整调用）：

- `n_scan = n_irrelevant + n_regress_request`。
- `n_regress_request = n_subset_pruned + n_conflict_pruned + n_accepted`。
- memo 关闭：`n_regress_compute = n_regress_request`；hit/miss 均为 0。
- memo 开启：`n_regress_request = n_memo_hit + n_memo_miss`，`n_regress_compute = n_memo_miss`。
- `n_enqueue_request = n_enqueue_duplicate + n_enqueued`。
- 当前 adapter 完整展开轮次中：`n_agent_expand = n_robots × ec`。

不要在原循环外提前执行相关性/剪枝，只为“算统计”；额外执行会污染计时，若谓词有状态还可能改变行为。

### 6.2 正确的重复率

为所有回归请求定义精确 key：

`K_exact = (condition, action.pre, action.add, action.del_set)`。

四项均为实际 grounded `frozenset`。对于单次调用：

\[
D_{\mathrm{exact}}=1-\frac{U_{\mathrm{exact}}}{N_{\mathrm{regress}}}
\]

其中 \(U_{\mathrm{exact}}\) 为唯一精确 key 数，\(N_{\mathrm{regress}}\) 为 `n_regress_request`。

- 分母为 0 时填空值，不伪造为 0% 或 100%。
- 同一 key 产生不同前提，属于实现错误，立刻停止。
- 扫描重复率如需报告，应单独统计“所有扫描 key”的唯一数，不能混用回归候选的唯一数。
- 精确相同 premise 不代表不同动作可合并；因此不能只统计 premise 就声称动作冗余。
- 冷启动、无驱逐、单次 plan 共享缓存的 audit 中，应满足 `n_memo_miss = U_exact`。

### 6.3 描述性身份重命名：只统计，不做规划优化

第一版 exact 指标为必需；schema 指标遇到不支持的输入可以明确缺失，不能用错误归一化补齐。

定义 `D_schema = 1 - unique_regress_schema / schema_requests_supported`；分母仅包含完整支持的回归请求，为0时留空。schema 记录包含动作名、代价、acting agent 关系等比 `K_exact` 更多的字段，因此两种重复率回答不同问题，不能相减解释为“可额外消除的搜索量”。如需量化纯重命名效应，应对同一完整记录分别统计重命名前、后的唯一数，并使用相同支持集合。

规则：

1. 只识别明确的机器人 token，例如完整参数 `agent-3`；不得替换物体名、数字或任意字符串子串。
2. 把当前 acting agent 作为显式输入，即使它没有出现在字面量中；固定映射到 `r0`。
3. 其他不同机器人映射到不同占位符 `r1/r2/...`；对同一条记录的 condition、动作名、pre/add/del、premise 使用同一个映射。
4. 必须保留“同一机器人多次出现”和“两个不同机器人出现”的差别。
5. 小记录可枚举其他机器人到占位符的一一映射，选择完整序列化结果中字典序最小者；不能对无序集合的首次遍历顺序直接编号。
6. 第一版最多处理包含 4 个不同机器人的记录，超出填 `schema_supported=False`。报告覆盖率，不把未支持记录纳入重命名唯一数的分母。
7. 保留非机器人对象、谓词、参数位置、动作名称模式及代价信息。
8. 这只是语法层 alpha-renaming：未验证目标、初始状态、能力和其他上下文的不变性，所以**不代表任务对称性证明，也不能作为 memo key**。
9. 子树签名必须在整棵待比较子树范围内使用一致映射，不能每个叶子分别去身份后拼接。Seq/Fall 孩子顺序保持不变。过大子树可跳过 schema 统计，必须报告覆盖率。

必要反例：`Near(agent-0,x) & Holding(agent-0,y)` 与 `Near(agent-0,x) & Holding(agent-1,y)` 不能得到同一模式；以 `agent-0` 为 acting agent 时，自己持物和队友持物不能被混淆。

### 6.4 性能定位与内存

- `profile` 仅用于小例子定位：相关性、回归、subset 检查、conflict、图/符号树挂载、BTML 转换。
- 不要把整段 `one_step_expand` 耗时命名为“回归时间”。
- 各项耗时若存在嵌套，不能直接相加得到 100%；报告覆盖范围和未分类时间。
- 正式 speedup 只看关闭 detailed observer 的独立 `bench`。
- `tracemalloc`、逐事件计时、规范化也只在独立 audit/profile 进程中使用。内存指标注明是 Python 分配峰值还是进程 RSS，不能混称。
- 诊断容量默认最大 200,000 个 unique key。超过则报告限制，缩小 pilot；不要偷偷采样并按全量解释。

---

## 7. D2：exact memo 基线

### 缓存契约

**第一版只缓存：** `frozenset((action.pre | condition) - action.add)`。

- key：第 6.2 节的完整 grounded `K_exact`。
- value：不可变回归条件 `frozenset`。
- 生命周期：一次 `plan()` 内，全体 agent 共享；下一次调用新建空缓存。
- 无持久化，无跨任务复用，无跨进程共享，无 LRU 驱逐。
- key 不包含动作名、cost 或 owner ID，因为本缓存值仅由集合运算决定；但如果 ID 出现在 condition/pre/add/del 中，必须原样保留。
- 不使用 `Action.signature`，也不使用 schema key。

### TODO

- [ ] D2.1 在相关性通过后查 cache；未命中执行原表达式并存不可变值。
- [ ] D2.2 每次仍执行当前快照的 subset 检查、conflict 检查及后续所有原操作。
- [ ] D2.3 每次接受都创建新的 `PlanningCondition`，不复用树或节点对象。
- [ ] D2.4 不缓存整个 `one_step_expand`、接受列表、剪枝结果、triples 或 BTML。
- [ ] D2.5 不改变每 agent 的动作列表次序、覆盖字典键的行为、挂载顺序和返回列表。
- [ ] D2.6 不为缓存命中跳过 agent，不开启 `single_expand`，不改 CE/pushed/终止规则。
- [ ] D2.7 将查表、key 构造、缓存释放带来的真实成本计入 bench，不扣除它们。
- [ ] D2.8 核对默认 `memo_mode="off"` 路径与 D0 reference 一致。

### 最重要的验收

缓存只能降低 `n_regress_compute`；不得改变逻辑 `n_scan/n_regress_request/n_accepted/ec`、frontier、符号树或具体动作身份。

**若缓存版 BT 更小、EC 更少、分支少了，第一反应应是实现错误，而不是性能喜报。**

### 解释边界

如果该缓存无加速，只能说“缓存集合回归在这些实例上无收益”。若 `n_irrelevant` 占主导，要记录“相关性扫描未优化”，不能断言所有普通优化已用尽。后续可单独设计 exact relevance cache 或动作索引，但不与第一版混做；需新增语义等价测试及单独消融。

---

## 8. D3：等价与反例验收

使用标准库 `unittest`，新增测试直接脚本执行。测试通过前不要启动正式实验。

### 8.1 四组结果

对同一份反序列化输入比较：

1. D0 改动前 reference。
2. 改动后 `diagnostics=None, memo_mode="off"`。
3. 改动后 `audit, memo_mode="off"`。
4. 改动后 `audit, memo_mode="regression_exact"`。

比较：`solved/timed_out/ec`、完整有序符号 BT 签名、节点数。组 3 与 4 还必须比较有序逻辑事件 trace；比较时排除 wall time 与 cache hit/miss 等预期不同字段。组 2 与组 4 的 BTML 结构也应相符，比较语义结构，不用随机生成的节点 UUID 当依据。

### 8.2 最小测试清单

- [ ] 初始状态已满足目标：EC=0、无需回归，零分母指标为缺失值。
- [ ] 有限动作集合但目标不可达：四组均正确终止；不能把 timeout 当不可达证明。
- [ ] 一步可达目标，4 个机器人有完全相同集合效果：冷缓存有首个 miss 和后续 hit。
- [ ] 三步单链：确认不是只在一步例子通过。
- [ ] 相同 add/del、不同 pre：不能因使用 `Action.signature` 误命中。
- [ ] 机器人身份不同且前提不同：不能因去身份误复用结果。
- [ ] 两个不同动作得到同一个 premise：保留原返回顺序及两个动作节点。
- [ ] 同一纯回归值在不同 agent 快照下，一次被接受、一次被剪枝：cache 不得复用接受结果。
- [ ] 两次 plan 使用不同目标或不同动作模型：缓存不会跨调用污染。
- [ ] 具有两个机器人字面量的规范化反例：自己与队友的身份关系被保留。
- [ ] 两个孩子顺序不同的 Fallback/Sequence：结构签名不同。
- [ ] 非规范机器人 token、schema 超范围输入：明确拒绝/标缺失，不错误合并。
- [ ] 小型 warehouse：`num_rooms=2, target_room_ls=[1,0], n=4, p=1`；校验完整树构造路径。
- [ ] 所有完整 audit 满足第 6.1 节计数恒等式。
- [ ] 改动后重新运行既有 `repro/selftest.py`，与改动前结论对照。

### 8.3 超时与失败处理

- 等价测试使用远离超时边界的小输入，给足时间；observer 变慢触及 time limit，不构成语义不等价的证据。
- 再用固定小 `max_expansions` 验证相同展开边界上的结果与截断状态一致。
- 发生差异时输出第一个事件差异或第一处树路径差异，不只写“hash 不同”。
- 发现旧版本问题，单独记录，不修改预期答案掩盖，不将修 bug 的加速归功于 memo。
- 任意核心等价测试失败，停止 D4；不要忽略失败测试。

---

## 9. D4：实验设计与执行

### 9.1 固定条件

- 只调用 `repro.btp_adapter.plan`，`cost_aware=False`，保留默认 subset 规则。
- 无宏动作、无 LLM、无联合动作、无动作失败注入、无执行器 tick、无渲染。
- 不调用顶层 `run_all.py`，不顺带跑旧 Table 1–4。
- 标准动作代价统一为 1；特殊反例可以有不同代价，但不进入“最优性”结论。
- 配对算法使用同一 input snapshot、同一动作顺序和限制。
- 第一版单 worker；并行跑多个计时任务会争抢 CPU，禁止用于正式 speedup。
- 设置进程启动前的 `PYTHONHASHSEED=0`，输入列表显式保序；不能在程序中修改该环境变量后声称哈希种子已固定。

### 9.2 同质性：主扫描用整数拥有者数量

`assign_actions` 实际使用 `k=max(1,ceil(p*n))`。本计划统一记录：

- `n_robots=n`。
- `owners_per_action=k`。
- `p=k/n`，仅用于调用已有分配器。
- `homogeneity_h=(k-1)/(n-1)`，取值 0 表示每动作一个拥有者，1 表示所有机器人都有该动作。

对每个 n 取候选 k：`1, ceil(n/3), ceil(2*n/3), n`，去重排序。**不要声称它总是精确的四个固定 h 档。**

生成后核对每类动作实际拥有者数，若浮点 ceil 导致不符就显式报错或用可验证方式调整 p，不悄悄接受不同配置。实际分配是输入快照的一部分。

`capability_type_count` 定义：在原子无身份符号域中，按每个 agent 所拥有的完整动作模式集合划分能力类型；只用于统计类型，不改变其原动作列表顺序。它与 `k` 不等价，不可用“异构度”一个字段代替二者。

### 9.3 分三层数据，避免只在过于理想的域得到结论

**A. 旧符号域：完全相同 grounded 运算的重复。**

- `flat`：复用 `repro.exp_robust_structures.build_flat`。
- `pipeline`：复用同文件 `build_pipeline`。
- `room_package`：复用 `repro.domains.build_warehouse`。
- 不导入旧 `exp_robustness_v1_all.py` 的同名实现；语义、入口不同。
- 三域机器人身份只在动作名/归属中，状态字面量没有身份。必须在图和报告里注明。

**B. 身份敏感控制：exact 与 schema 的差别。**

在 `duplicate_cases.py` 创建很小的 `positioned_delivery`：

- 每机器人有 `At(agent-i,left/right)`、`Empty(agent-i)`、`Holding(agent-i,item-j)`。
- 包裹有 `At(item-j,left/right)`；目标为包裹到 right。
- 只用正字面量 STRIPS：移动、拾取、放置，明确每个动作 pre/add/del。
- 先用 1–2 个包裹、2/4 台机器人、所有机器人同能力；分别设置相同初始位置与部分机器人已在右侧。
- 必须手写可执行见证序列验证可解；另设不可解反例用于 D3，不混入正常速度均值。
- 它只用于验证身份敏感性和限制，不宣称真实物理搬运能力。

**C. 固定能力类型数：隔离 n 与能力模式数量。**

- 在 pipeline 小任务上预定义 K 组能力；例如 K=1 为全能力，K=2 为偶数/奇数阶段动作，K=4 为阶段编号模 4 分类。
- 使用至少覆盖全部类型的配置，n 取 4/8/12；每种类型至少一台机器人。
- 固定任务与各类型动作模板，仅复制同类型机器人，不随 n 增加目标或物体。
- 此切片用于判断增长更接近机器人数量还是独特能力模式；仍不能据此宣称理论复杂度界。

### 9.4 预设矩阵

| preset | 输入设置 | 用途 |
|---|---|---|
| `smoke` | D3 最小例子；n=2/4；一个种子 | 验收，不拿来证明规模趋势。 |
| `pilot` | 三旧域：flat 3目标、pipeline 2链×3阶段、warehouse 2房间；n=2/4/8；k 分别取 1 和 n（不是 1/n）；seeds=0,1,2；再加身份控制 | 估计可运行规模和测量开销。 |
| `main` | 三旧域：flat 5目标、pipeline 3链×5阶段、warehouse 4房间；n=2/4/8/12；按第9.2节 k；seeds=0..4；再加 B、C 切片 | 正式探索性诊断，不是论文最终统计规模。 |

不同 n 的同域任务规模保持固定；一个 seed 的任务本体保持相同，只变化分配。任务生成 RNG 与动作分配 RNG 分开，不能把 n 混入任务本体随机种子后还声称任务相同。

主矩阵在 pilot 后冻结配置与版本。若 main 大量超时，可以另开缩小配置的新 run，但保留原结果，并清楚说明改动；不可只留下成功配置。

### 9.5 audit 与 bench 的分离执行

**audit：**

- 每个输入分别跑 observer-only 和 memo+observer。
- 记录全量计数和结构；归一化在搜索结束后离线做，或标为观测开销。
- 可以与 D3 相同机制生成语义签名；比较逻辑事件/结构等价。
- 若详细记录触及容量上限，标记测量不完整，不进入精确重复率图。

**bench：**

- 仅比较 `diagnostics=None` 下 memo off / regression_exact。
- 每个输入、每个重复使用独立进程，单进程内只计 `plan()`，输入读回和 import 不计入 `wall_plan_s`。
- 两种方法交替执行顺序，避免一方总在机器更冷或缓存更热时运行。
- 每个输入先各一次预热不纳入正式统计，之后各 5 次；每次 plan 仍创建冷 memo，不能让预热留下跨调用缓存。
- 禁止 `tracemalloc`、profile、逐事件日志、规范化或绘图与计时同进程并发工作。
- 输入太小到毫秒以下时，计时波动可能占主导：报告波动并选更大任务，不扣除负 overhead 或声称百分之几的显著提升。
- `wall_plan_s` 与原 `planning_time` 都记录；如额外记录 `btml_s`，它只包围现有转换位置，不重定义旧字段。

**运行限制：**

- 默认 `max_time=60s`、`max_expansions=200000`，通过 CLI 传入并保存。
- 现有 max_time 只在循环中检查，不是硬墙钟上限。父进程另设每 job 180s 的 watchdog，超限只终止自己启动的该子进程并记录 `watchdog_timeout`。
- 区分 `solved`、`exhausted_unsolved`、`time_limit`、`expansion_limit`、`watchdog_timeout`、`error`、`measurement_limit`；保留原 timed_out 字段作对照。
- 达到限制不等于不可解。报错不等于规划失败率，分类统计。
- 单算法成功而另一算法超时，可报告覆盖差异，但不能编造完整计数一致或把超时当精确 60s 参与平均 speedup。

---

## 10. CLI 与结果格式：供实现者直接照着做

### 10.1 CLI 参数契约

`exp_duplicate_diagnosis.py` 至少支持：

| 参数 | 约定 |
|---|---|
| `--stage` | `reference` / `audit` / `profile` / `bench`。reference 不传任何新参数给旧 plan。 |
| `--preset` | `smoke` / `pilot` / `main`；生成输入时使用。 |
| `--input-file` | 可选；给出则完全读快照，不重新生成任务或动作分配。 |
| `--out` | 必填；新目录，默认禁止覆盖。 |
| `--seed` | smoke 的单种子选项；pilot/main 的 seeds 按配置记录，避免隐式覆盖。 |
| `--repeats` | bench 每方法正式重复次数，默认5。 |
| `--max-time` | 原搜索时间限制，默认60。 |
| `--max-expansions` | 默认200000。 |
| `--job-timeout` | 父进程 watchdog，默认180秒。 |
| `--max-unique-keys` | audit 默认200000；达到后显式标measurement_limit。 |

- `--stage audit/bench` 自动对同一输入跑 off 与 regression_exact；不要让调用者意外只运行其中一组。
- 新脚本应像既有 `selftest.py` 一样处理导入路径，支持从仓库根目录直接运行。
- 参数错误、等价失败、子进程异常应清楚报错。计划内超时可落盘并继续，但最终摘要必须有失败计数；不要把所有行状态吞成成功退出提示。

### 10.2 示例命令（实现这些接口后才可运行）

以下命令假设 shell 已位于仓库根目录，目录名每次更换，勿覆盖已有目录：

1. 改核心前 reference：`PYTHONHASHSEED=0 .venv/bin/python examples/paper_reproduction/repro/exp_duplicate_diagnosis.py --stage reference --preset smoke --out examples/paper_reproduction/results/duplicate_diagnosis/reference_01`
2. 新单元测试：`PYTHONHASHSEED=0 .venv/bin/python examples/paper_reproduction/repro/test_duplicate_diagnosis.py`
3. pilot audit：`PYTHONHASHSEED=0 .venv/bin/python examples/paper_reproduction/repro/exp_duplicate_diagnosis.py --stage audit --preset pilot --out examples/paper_reproduction/results/duplicate_diagnosis/pilot_audit_01`
4. 同输入 pilot bench：`PYTHONHASHSEED=0 .venv/bin/python examples/paper_reproduction/repro/exp_duplicate_diagnosis.py --stage bench --input-file examples/paper_reproduction/results/duplicate_diagnosis/pilot_audit_01/inputs.jsonl --repeats 5 --out examples/paper_reproduction/results/duplicate_diagnosis/pilot_bench_01`
5. 汇总：`PYTHONHASHSEED=0 .venv/bin/python examples/paper_reproduction/repro/report_duplicate_diagnosis.py --audit-dir examples/paper_reproduction/results/duplicate_diagnosis/pilot_audit_01 --bench-dir examples/paper_reproduction/results/duplicate_diagnosis/pilot_bench_01 --out examples/paper_reproduction/results/duplicate_diagnosis/pilot_report_01`

report 参数按上述示例实现；先检查 audit/bench 的输入内容 hash、schema_version 和配置一致，不匹配时拒绝合并。

### 10.3 CSV 至少包含的字段

**公共字段：**

`schema_version, run_id, case_id, input_hash, domain, suite, n_robots, capability_type_count, owners_per_action, homogeneity_h, seed, method, status, solved, timed_out, error_message, max_time, max_expansions`。

**audit 增量字段：**

第 6.1 节全部计数；`unique_regress_exact, unique_regress_schema, schema_requests_supported, schema_requests_total, duplicate_rate_exact, duplicate_rate_schema, equivalence_passed, graph_condition_nodes, btml_nodes`。

graph 节点计数可在 adapter 转换前遍历各 agent 的规划图，BTML 节点按其实际结构只读计数。若第一版暂未实现，留空并明确注明，禁止拿 `bt_nodes_total` 复制冒充这两个指标。

**bench 增量字段：**

`repeat_id, pair_order, planning_time_s, wall_plan_s, btml_s, ec, bt_nodes_total, tree_signature`。

在 bench 中树签名/节点统计必须在 wall_plan 计时结束后进行；不要打开 detailed observer 只为取这些字段。

缺失值留空，不用0表示“未测”。输出按稳定字段顺序；集合写稳定排序，避免 CSV 里嵌入任意 set 字符串。

---

## 11. D5：图表、统计与 go/no-go

### TODO

- [ ] D5.1 先统计各方法成功、无解、限制、异常、等价失败数量，之后才画速度图。
- [ ] D5.2 对同输入同方法先聚合 5 次计时重复，再对独立输入比较；不能把同一实例的5次计时当5个独立任务样本。
- [ ] D5.3 计算每输入配对 speedup：baseline wall time / memo wall time；报告中位数与分布。
- [ ] D5.4 如给区间，以独立实例/seed 为重采样单位，明确是探索性95%区间；样本过少时直接展示所有点，不宣称显著性。
- [ ] D5.5 绘制下述最小4类图，不仅画对新方法有利的配置。
- [ ] D5.6 写结论时把观察、推测、未验证假设分开。

### 最小图表

1. **精确重复率 vs n**：按域、k/h 或固定能力类型切片，不能把不同任务规模混画成 n 效应。
2. **配对规划时间/加速比**：关闭详细观测的 baseline 与 memo，展示慢于基线的点。
3. **搜索与输出结构**：EC、frontier_peak_live、总 BT 节点与唯一精确/模式子树；报告 schema 覆盖率。
4. **开销定位**：独立 profile 的回归/相关性/subset/挂载/转换分布，注明不用于正式 speedup。

绘图使用 Matplotlib `Agg`，保存 PNG 或 SVG；不打开窗口，不引入渲染器。

### 决策规则

以下是科研投入规则，不是声称普遍成立的定理，也不是 T-RO 录用标准。

| 证据 | 结论与下一步 |
|---|---|
| 精确重复高，memo 有稳定实际收益，其他开销已小 | 先接受普通优化；不能把 memo 包装成主要论文贡献。进一步研究需要新的问题证据。 |
| 精确重复高，memo 无收益，profile 显示回归计算本来很便宜 | 否定“缓存回归是瓶颈解法”，转查相关性/subset/挂树，不直接推出结构共享有价值。 |
| memo 之后，主要残余来自重复结构计算；多个域与身份控制均提供支持 | 允许提出共享回归原型，但先区分共享计算与必要每机器人输出成本。 |
| BT 大小线性随 n 增长，但单位输出成本稳定且规模很小 | 证据不足；线性输出量本身不是新算法动机。 |
| 只有无身份符号域显著，身份控制不成立 | 结论限于该域，先处理身份绑定，不向一般异构机器人外推。 |
| 主要增长来自动作实例化、subset 扫描或 FIFO 存储 | 先补普通索引/数据结构对照；不要改称“共享搜索贡献”。 |
| 重复结构收益不足，但联合动作带来真实组合爆炸 | 可以建议另立最小联合动作实验；不需要共享回归闸门通过才能研究联合动作。 |
| 语义不一致、容量截断、绝大部分超时、输入不配对 | BLOCKED，不能作算法有效性判断。 |

报告至少回答：

1. 哪些输入上 exact 重复最多，重复发生在哪些事件？
2. 真正的时间瓶颈是什么？
3. memo 减少了哪些物理计算，逻辑搜索和树是否保持不变？
4. 速度/内存代价是否值得？
5. 规范化统计只说明了什么，没有证明什么？
6. 哪个最小下一步实验能区分尚存的两个解释？

可用 Amdahl 思路做合理性检查：若候选可共享工作只占基线耗时比例 f，即使全部免除，理想加速上限也只是 \(1/(1-f)\)，且这里尚未计入共享管理开销。f 必须来自可解释的定位结果，不能把嵌套计时重复相加。

---

## 12. D6：最终交付与停止条件

### 交付清单

- [ ] 所有修改/新增文件列表，解释每个修改为什么必要。
- [ ] 改动前 reference 与改动后默认路径的对照。
- [ ] 新单元测试及既有 selftest 的实际命令、退出码、结果。
- [ ] pilot/main 的原始输入、audit、bench 和可追溯配置。
- [ ] 图表与总结，包含失败、超时、无加速配置。
- [ ] 明确指出哪些阶段实际完成、哪些只定义未执行。
- [ ] 给出下一步唯一推荐动作及其依据，不同时列一堆待实现系统模块。
- [ ] 确认没有覆盖旧结果、没有修改历史问答、没有提交 Git、没有引入 LLM/联网请求。

### 每阶段向用户汇报的固定格式

- 阶段编号与状态：PASS / FAIL / BLOCKED。
- 本次修改文件。
- 实际执行命令和输出路径。
- 关键结果：只报实测值，不填预期值。
- 是否满足本阶段验收。
- 已知限制与下一步。

若上下文不足需要换模型（历史交接语，已失效）：原要求为「先读本文及当前 run 的 `metadata.json/checks.jsonl/summary.md`，从第一个未通过阶段继续；不得凭聊天记忆重复覆盖实验」。2026-11-09 更新：诊断已归档，接手动作见第 14 节与 `MRBTP_DUPLICATE_DIAGNOSIS_RESULTS.md`，不再从任何未通过阶段继续诊断。

---

## 13. 后续研究层级：只定义触发条件，本轮不实施

> **2026-11-09 状态更新**：本节触发条件为 2026-11-08 的前瞻约定，现按诊断结果回填状态。
>
> | 层级 | 状态 | 说明 |
> |---|---|---|
> | R1 结构共享 | **已验证并结案，属工程优化，非研究课题** | `plan_shared` 中位加速约 1.1–1.3×；无新原理、无形式化难题、收益有限；不再作为扩刊贡献候选 |
> | R2 最小联合动作 | **独立候选，当前优先考察** | 不以 R1 成功为必要条件；先做非联合动作执行基线核对，再验证联合动作的规划—BT 执行一致性 |
> | R3 启发式、模板、语言与系统实验 | **暂缓** | 仅在候选问题被证实且简单基线不足后再评估；不得用组合模块堆叠替代核心贡献 |
>
> 触发条件一律改写为：需先出现「问题真实存在、简单基线不足、存在可分析机制」三项证据。详见 `TRO_EXTENSION_NEXT_STEP_ASSESSMENT_20261109.md`。

### R1：结构共享原型（已验证、已结案）

**已验证结果：** 收益约 1.2×，主要成本为 `symbolic_tree_attach`（约 36%）与每机器人独立的具体输出构造，后者是必要成本。结论为**实现层工程优化，不构成研究课题**，不继续投入。

**原触发（历史，未采用）：** D5 有证据表明重复结构处理是重要残余，普通缓存未解释收益空间。

以下为制定时的设计要点（仅作追溯，不再实施）：

- 定义回归结构、机器人绑定和运行时实例的边界。
- 一份不可变结构，多份独立运行状态。
- 保留备选动作与跨树支持，不能退化成 `single_expand=True`。
- 首先比较原搜索、exact memo、结构共享；验证每份具体输出可恢复。
- 未证明安全归约前，不直接使用 D1 的 schema key 去重搜索。

### R2：最小联合动作（独立候选，当前优先考察）

**当前状态：** 不以 R1 成功为必要条件，且 R1 已结案为工程优化。建议先做非联合动作执行基线核对，再构造最小联合动作原型，检验「包含联合动作的规划结果如何编译为独立运行、允许反应式切换的多棵 BT」；不能仅凭增加联合动作宣称新颖性，也不能从搜索的 soundness/completeness 直接推出分布式 BT 执行正确性。

**原触发（历史）：** 单独确认要研究联合技能；不以 R1 成功为必要条件。

- 先支持两个不同机器人参与一个有限、确定、原子化的联合动作。
- 对比提前枚举合法参与组合与角色参数化/延迟绑定。
- 分开验证符号规划可行性与每机器人 BT 的就绪、共同启动、完成协调。
- 首版假设可靠通信与可信低层技能，不同时解决网络故障和连续力控。
- 相关工作基线应支持同样的联合语义，不能用不支持联合动作的算法作唯一对照。

### R3：启发式、模板、语言与扩刊系统实验

**触发：** R1/R2 至少有一条得到清晰机制与正确性证据。

顺序建议：搜索排序/代价定义 → 可验证模板及其消融 → 公平 PDDL 基线 → 语言入口 → 高保真/实机验证。

每增加一层都保留无该层的对照。不能把语言错误、规划失败、协调失败和低层控制失败混为同一类失败后只报总 SR。

---

## 14. 给下一位执行模型的简短启动说明（2026-11-09 已更新）

> **请勿执行本文件的 D0—D6。** 诊断已完成并归档，结果见 `MRBTP_DUPLICATE_DIAGNOSIS_RESULTS.md`；本文件只用于追溯阶段设计、接口约定与验收口径。
>
> **当前接手动作（按序，且仅此三项）**：
>
> 1. 核对现有实验产物，补齐 D3 完整边界清单与 D6 打包交付，然后冻结；不重跑诊断、不新增效率实验、不修改结果口径。
> 2. 阅读 `TRO_EXTENSION_NEXT_STEP_ASSESSMENT_20261109.md`，先用三个最小非联合动作例子核对执行基线（独立任务、前提依赖失效、共享资源）；发现的普通缺陷按基线修复处理，不计作研究贡献。
> 3. 若基线核对完成且获用户确认，再另立最小联合动作实验（第 13 节 R2）；在线按需补树暂留备选，不与联合动作同时铺开。
>
> **禁止**：把缓存/索引/结构共享重新包装为扩刊贡献；从「搜索 sound and complete」直接推出分布式 BT 执行正确性；用不支持相同联合语义的基线作唯一对照；未经确认实施新研究算法。
>
> **以下为 2026-11-08 原始启动说明（已失效，仅作追溯）**：
>
> > 请执行本文件的 D0—D6，不实施第13节的研究算法。先检查当前调用链和环境，在修改核心前保存固定输入与原默认结果。只在核心 `PlanningAgent` 和 `repro/btp_adapter.py` 添加默认关闭的观测及纯回归 exact memo。缓存不能去机器人身份，不能缓存剪枝/节点/整个展开；所有原搜索顺序与树结构必须保持。通过等价测试后分开运行 audit 与无观测 bench，先 pilot 后决定 main。每阶段按验收标准汇报；任何语义差异先停止定位。最终提交数据、图表、复现命令与 go/no-go 结论，绝不预设新方法一定更快。

### 相关背景

- `docs/cys/MRBTP_ALGORITHM_NOTES.md`：论文与实现解读，包含历史判断，遇到冲突以当前代码和本文明确限定为准。
- `docs/cys/TRO_EXTENSION_IDEA_ASSESSMENT.md`：角色共享、联合动作与扩刊主线讨论；开头已追加 2026-11-09 后续评估更新。
- `docs/cys/TRO_EXTENSION_IDEAS.md`：更早的扩刊候选方向。
- `docs/cys/TRO_EXTENSION_NEXT_STEP_ASSESSMENT_20261109.md`：当前选题建议逐字存档。
- `docs/cys/MRBTP_DUPLICATE_DIAGNOSIS_RESULTS.md`：诊断最终结论与收尾要求。
- `docs/cys/DOCUMENT_CHANGE_LOG.md`：文档变更日志。

**当时的完成标准（历史）：不是“做出一个更快的新算法”，而是可靠地判断下一步是否值得做，以及到底该优化哪一层。** 该判断现已作出：效率方向归档，联合动作待最小验证。
