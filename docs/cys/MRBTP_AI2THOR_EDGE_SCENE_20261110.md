# MRBTP × AI2-THOR 语义场景：四类关系边建模（2026-11-10）

> 用途：把上一轮「逐边覆盖」的抽象验证，落到一个 **AI2-THOR 语义的具体厨房场景**，
> 显式建模禁止 / 联动 / 消费 / 类型兼容四类边，用 MRBTP 规划＋真实 py_trees 执行验证能解。
> 状态：**首轮完成**；这是符号（离散）场景，不接 Unity 渲染、不含连续量。

---

## 0. 口径

- 对象与状态命名忠实于 AI2-THOR 的「能力—状态」分离：`openable/isOpen`、
  `toggleable/isToggled`、`sliceable/isSliced`、`breakable/isBroken`、
  `canFillWithLiquid/isFilledWithLiquid`、`receptacle/IsIn`、`Compatible`。
- 动作用 `pre/add/del` 表达；`core.btp.MABTP` 规划 → 真实 `py_trees` tick
  （语义与 `backends/virtualhome` 的 `SymbolicAction` 一致）。
- 这是**符号场景**，与真实 AI2-THOR Unity 后端不同：不接渲染、不做物理、不含连续量
  （openness/温度/位姿均不建模）。若后续要接真实仿真器，可另做 `backends/ai2thor`。

## 1. 场景：做一顿早餐

对象：`microwave`、`toaster`、`coffee_machine`、`stove_knob`＋`stove_burner`、`bread`、`mug`。

目标（复合）：
- `IsOpen(microwave)` —— 微波炉加热中（`IsToggled`），要先断电再开
- `IsCooked(bread)` —— 切片 → 放入烤面包机 → 烤
- `IsFilledWithLiquid(mug)` —— 冲咖啡
- `IsToggled(stove_burner)` —— 开灶

## 2. 四类边的建模

| 边 | 建模 | 场景中的关键路径 |
|---|---|---|
| 禁止 | `Open` 前提含 `IsSwitchedOff`（通电禁开）；`ToggleOn` 前提含 `IsIntact`（损坏禁启） | `ToggleOff(microwave)` → `Open(microwave)` |
| 联动 | `TurnKnobOn` 一个动作同时 add `IsToggled(knob)`＋`IsToggled(burner)`、del 两者的互补 | `TurnKnobOn(stove_knob,stove_burner)` |
| 消费 | `BrewCoffee` del `Available(coffee_beans)`（无补充动作，不可逆） | `ToggleOn(coffee_machine)` → `BrewCoffee` |
| 类型兼容 | `PutObject` 前提含 `IsSliced(bread)`＋`Compatible(bread,toaster)`；`BrewCoffee` 前提含 `Compatible(mug,coffee_machine)` | `SliceObject(bread)` → `PutObject`；`BrewCoffee` |

## 3. 结果

`PYTHONHASHSEED=0`，Python 3.11.9 / py_trees 2.2.3，未装新依赖。

- **主场景 `ai2thor_breakfast`：`solved`，9 拍**。动作序列：

  1. `ToggleOn(coffee_machine)` → `BrewCoffee(coffee_machine,mug)`（消费＋兼容）
  2. `SliceObject(bread)` → `PutObject(bread,toaster)` → `ToggleOn(toaster)` → `CookObject(bread)`（类型兼容）
  3. `TurnKnobOn(stove_knob,stove_burner)`（联动）
  4. `ToggleOff(microwave)` → `Open(microwave)`（禁止）

  四类边 `prohibition / coupling / consumption / compatibility` 全部出现在关键路径，`edge_coverage` 覆盖齐全。

- **负例 `ai2thor_broken_microwave`：`unsolved`**。微波炉已损坏（`IsBroken`）、无 `IsIntact` 且无恢复动作，
  `ToggleOn` 前提永不可满足，MRBTP 正确判定无解。

## 4. 过程中发现的一点（值得记录）

首版主场景跑出 `unsolved`，定位发现是**初始状态漏写了 `IsIntact(toaster)` 和
`IsIntact(coffee_machine)`**。于是 `ToggleOn` 的禁止前提（需 `IsIntact`）把本应允许的动作
「正确拒绝」了。这反过来印证了禁止边确实在生效——不是事后补一个「不允许」的规则，
而是前提缺失就直接阻断。补上初始状态后 `solved`。

这也提示：用互补正谓词表达禁止时，**互补状态必须完整初始化**，否则会静默地把合法
路径剪掉（与 `MRBTP_ACTION_RELATION_MODELING_20261109.md` 中「互补谓词可能同时缺失」的
风险一致）。

## 5. 边界与未做

- 只验证「能否表示并解决」，不验证并发安全、最优性、可扩展性或方法贡献。
- 是符号场景，不是真实 AI2-THOR 环境；对象/动作名借用了 AI2-THOR 语义，但动作表是人工约定的
  最小集合，不是 AI2-THOR 完整技能集。
- 未修复 `make_conflict_fn` 的跨 agent `IsNear` 限制；本模块 `env=None`，不涉及。
- 未接真实 Unity 后端、未改 `core/app/backends`、未提交 Git、未改 HTML。

## 6. 复现与产物

```bash
PYTHONHASHSEED=0 .venv/bin/python -m unittest examples.ai2thor_edge_scene.test_ai2thor_scene -v
PYTHONHASHSEED=0 .venv/bin/python -m examples.ai2thor_edge_scene.run --out outputs/ai2thor_edge_scene/new_run.json
```

- 代码：`examples/ai2thor_edge_scene/{model,run,test_ai2thor_scene}.py`，复用 `examples/edge_coverage/solve.py` 的规划与执行。
- 测试：7 项通过（连同 `edge_coverage` 10 项共 17 项）。
- 正式结果：`outputs/ai2thor_edge_scene/ai2thor_scene_seed0.json`（含源码 SHA-256 与 `edge_coverage`）。
