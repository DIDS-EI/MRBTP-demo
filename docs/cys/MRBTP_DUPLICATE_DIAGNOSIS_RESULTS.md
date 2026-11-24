# MRBTP 重复扩展诊断：结果复核、口径修复与 R1 判别结论

> 日期：2026-11-09。
> 前置：`MRBTP_DUPLICATE_DIAGNOSIS_EXECUTION_PLAN.md`（D0—D6 执行计划）。
> 本文是**结果记录与判别结论**，不是新的执行计划。覆盖：诊断代码与实验口径的修复、未分类耗时补清、以及 R1 结构共享的判别实验与最小原型。
> 路径相对仓库根目录 `mrbtp-demo/`；绝对路径 `/Users/yishuaicai/mywork/mrbtp-demo`。

---

## 0. 一句话结论

> 在本实现与当前输入下，**exact 回归缓存无净加速（中位比 0.9924）、普通条件节点索引为净负、R1 结构共享收益约 1.2×**。重复扩展方向在当前瓶颈构成下**收益上限有限**，不足以作为效率主线；`symbolic_tree_attach` 与每机器人独立的具体输出构造才是主要成本，且后者是必要成本。
>
> **定位**：三个候选（缓存、索引、结构共享）均已证伪或证实无研究价值——R1 属**实现层面的工程优化**（图级去重/结构共享，无新原理、无形式化难题、收益有限），**不是研究课题**。因此 MRBTP 重复扩展方向**不存在值得研究的效率课题，应收尾归档**，不继续往里找课题。

---

## 1. 结果复核：哪些可信、哪些已修正

主实验产物真实存在（`examples/paper_reproduction/results/duplicate_diagnosis/`）：main 227 例 / 2270 计时行 / 908 audit 行 / 1362 检查全通过；独立逐事件比对 3,894,081 对 trace（仅去 cache_state）零差异。

| 结论 | 状态 |
|---|---|
| exact memo 无稳定净加速（中位 memo/off = 0.9924，快 52 / 慢 48） | **可信**，保留 |
| 物理回归计算减少 74.92%（337,261 → 84,586） | **可信**，保留 |
| "瓶颈已定位、应终止整个重复扩展方向" | **修正**：口径错误 + 结论越界，见 §2、§4 |
| 主实验全部 solved / 无超时 / 无成功子集筛选 | **可信**，保留 |
| D0—D6 全部完成 | **不成立**：D3 完整边界清单、D6 打包未独立交付（报告自认） |

> 定稿报告已用新 profile 重新生成：`results/duplicate_diagnosis/d4_final_report_v2/`（旧 `d4_final_report/` 里的 65.78%、9.53%、Amdahl 1.1054×、NO_NET_SPEEDUP 等旧数字不再引用）。

## 2. 修复的代码与口径问题

- **profile 分母**（`report_duplicate_diagnosis.py`）：原实现丢弃 `__total__` 后把所选函数重归一化到 100%，导致"符号树挂载占 65.78%"失真。改为按真实总耗时归一化，并显式保留 `unclassified` 与覆盖率。
- **schema 规范化**（`duplicate_diagnostics.py`）：原实现先排序再文本重命名、重命名后不重排集合，且机器人 token 正则误匹配 `obj-agent-1` 这类带连字符的对象名。改为结构化重命名后重排集合字段、正则边界加入 `-`。
- **报告硬编码结论**（`report_duplicate_diagnosis.py`）：改为数据驱动；无有效 pair 时不再 `StatisticsError`，改输出失败报告。
- **审计门禁**（`exp_duplicate_diagnosis.py`）：counting_identities 违规与 trace 截断原先不计入 `failed`（可退出 0）；现计入，并新增有序 trace 等价 + `btml_signature` 结构等价检查。
- **配对门禁 / 失败漏计**：`paired_speedups` 增加最少重复次数、树签名/EC/input_hash 门禁；失败 case 计入 excluded。
- **capability 标签**（`duplicate_cases.py`）：`owners_per_action` 由 `n` 改为 `n/K`、`homogeneity_h=(k-1)/(n-1)`。
- **D3 反例测试**：把名不副实的 `test_memo_key_distinguishes_different_pre` 换成真实反例，新增身份敏感缓存、快照接受/剪枝、BTML 等价、schema 边界测试（26 → 36 测试全绿）。

另有**一个原有规划器缺陷**（非本轮引入）已修复：回归公式 `(pre | condition) - add` 在 `pre∩add` 非空时会漏前提，改为标准 STRIPS 回归 `pre | (condition - add)`。修复覆盖 `core/btp/base/planning_agent.py`（off 与 memo 两条路径）、`core/btp/multi_robot_optimal.py`、`core/btp/composite_action.py` 共 4 处；新增 `test_regression_keeps_overlapping_precondition` 固化。扫描全部冻结输入后确认本轮主实验 0 例触发，故不影响本轮 memo/索引/R1 的判别结论。

## 3. 未分类耗时补清

重新 profile（`d4_profile_v2`，全部函数落盘）后，占真实总耗时（case 等权）的分布：

| 层 | 占比 |
|---|---:|
| symbolic_tree_attach | 35.7% |
| unclassified（合计） | 36.0% |
| literal_parsing | 8.9% |
| expand_loop_and_regression | 7.9% |
| relevance_check | 3.2% |
| subset_prune | 2.5% |
| btml_conversion | 2.0% |

未分类 36% 的构成：搜索循环生成器表达式 9.5%、`isinstance`/`any` 类型分派 ~9.8%、前沿 `append/pop` 6.5%、树节点构造 3.6%、字面量解析正则 ~3.6%。→ 残余时间主要在**搜索展开与树构造**，不在纯回归。

## 4. 区分实验：原实现 vs 普通条件节点索引

固定 K=2，n ∈ {2,4,8,12,16}（`exp_r1_discriminate.py`）：

- **搜索规模恒定**：EC 恒为 61（任务本体固定），但总耗时随 n 线性增长。
- **普通索引是净负收益**：按条件大小分组的索引把子集比较次数减少约 23%，但墙钟时间反而变慢（n=16：30.0ms → 40.8ms）。原因是 frozenset 子集扫描本身已是 C 级快操作，而索引每次展开都要重建、Python 层开销大于节省。
- **`other` 桶是混合项，不能整体归为结构冗余**：`other` 约占 58% 且随 n 线性增长，但里面含字面量解析 `parse_predicate_logic`（~9.5%）、`isinstance`/`any` 类型分派（~9.8%）、前沿队列 `append/pop`（~6.5%）、对象构造（~3.6%）等实现层常量开销，这些是 R1 结构共享消不掉的。`construction` 约 8%；`output` 仅约 3.6%（192.5 节点/机器人，必要线性成本）。

判别（**限定范围**）：本实验只比较 baseline vs index，**没有结构共享组**，只能证明「这个按大小分组的索引实现净负」；**不能**从「索引不行」推出「结构共享可行」。可确认的是 (a) 查找不是瓶颈、且 (c) 具体输出是必要线性成本。结构共享的证据来自 §5 的原型实测加速与等价门禁，而非本实验。

## 5. R1 最小原型结果

`btp_adapter.py` 新增 `plan_shared` / `_paper_search_shared` / `PaperMABTPShared`：按动作集指纹分组机器人，同组共享 `expanded_condition_dict` + `goal_condition`，展开计算每条件每组只做一次；纯符号行为树与 BTML 仍逐机器人独立构造。

- **正确性**：`plan_shared` 与 `plan` 的 bt_list 树签名、BTML 结构、EC、solved、timed_out、节点数逐位等价。本仓库 37 项测试全绿；另有独立复核 46 组跨 case（smoke + identity + capability × off/memo）0 不一致。
- **性能**：K=2、n 增长，交替顺序计时（不带 cProfile）下中位加速约 **1.1–1.3×**（n≥4 稳定，n=2 因噪声约 0.9×）。结果落盘 `results/r1_shared_bench/`。

收益来源是「一次展开、复用前提」与「每机器人独立具体输出」的解耦：共享展开只消除了回归/子集/冲突判定与 PlanningCondition 图构造的重复，而 `symbolic_tree_attach`（挂树 + `_find_cond` 线性遍历 + 符号节点构造，约 36%）与 `create_btml` 仍是每机器人独立、且本应独立的必要输出。因此纯「结构共享」的收益上限约 1.2–1.3×。

**限制**：`plan_shared` 目前只支持 FIFO（`cost_aware=False`）；代价堆路径（`PaperMAOBTP`）尚未接共享搜索，调用 `cost_aware=True` 会抛 `NotImplementedError`。索引实验（带 cProfile，n=16 约 30ms）与本基准（不带 cProfile，n=16 约 11–14ms）计时口径不同，两组数字不可混在同一表比较。

## 6. 结论与收尾

1. **重复扩展方向无研究课题，归档收尾**：缓存（≈0）、索引（净负）、结构共享（~1.2×）三个候选均已试过，都不构成研究贡献。其中 R1 虽有一点点正向收益，但属实现层工程优化（图级去重/结构共享），无新原理、无形式化难题，不是研究课题。
2. **收敛诊断闭环**：补齐 D3 完整边界清单与 D6 打包交付后冻结（§2 的回归公式缺陷已修复并加测试，不再混入 memo 收益）。
3. **不继续投入**：`symbolic_tree_attach`（约 36%）与每机器人独立输出是必要成本，普通索引已验证为净负，没有理由在效率方向上再做工程优化。

> 注：本文所述 MRBTP 重复扩展诊断与 CABTO（技能契约）研究是两个独立方向，结论互不引用、互不影响。
