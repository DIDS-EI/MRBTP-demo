# MRBTP 并发判别参考

本目录为独立小模型实验，不修改 `core`，不依赖 `examples/paper_reproduction`，不是已经完成的新协调算法。

## 运行

在仓库根目录，使用已有 Python 环境（本轮 Python 3.11.9、`py_trees==2.2.3`）：

```bash
PYTHONHASHSEED=0 .venv/bin/python -m unittest examples.concurrency_discrimination.test_reference -v
PYTHONHASHSEED=0 .venv/bin/python -m examples.concurrency_discrimination.run --out outputs/concurrency_discrimination/my_run.json
PYTHONHASHSEED=0 .venv/bin/python -m examples.concurrency_discrimination.run --structure-sharing off --out outputs/concurrency_discrimination/my_default_run.json
```

输出须为新文件；存在则退出2。非法状态预算退出2，穷举超过 `--max-states`（默认4096）退出3并报告未知，不生成成功报告。最多支持6机器人，排列枚举是小域参考，不适合扩展规模。`PYTHONHASHSEED` 必须固定为整数。

## 模块

- `model.py`：同条件、包含、部分相交、安全独立动作、同动作不同节点5类实例和独立动作见证；截图无完整动作表，属于符号重建，不是原始域逐字复现。
- `bt.py`：直接调用当前 `core.btp.multi_robot_basic.MABTP`，经BTML生成实际 `py_trees`；条件读真实状态，动作只记录选中节点并返回RUNNING，不提交效果；每次构建无记忆树查询，全部绑定均来自规划器。
- `coordination.py`：7条协调规则、完整原子状态图、固定优先级串行策略成功域与步数秩、全域审计。
- `validation.py`：独立事件回放，验证选择、前提、参与者、一次提交、真实目标及重复边界。
- `run.py`：保存输入、树文本、状态图、证书、分支、拒绝原因、事件与源码指纹；性能数据包括探针和日志成本，不能直接排名。
- `test_reference.py`：30项测试，包含格式/预算/非法批次、错误并发、成功域和回放负例。

## 七条规则

| 标识 | 内容 |
|---|---|
| `snapshot` | 同一快照选择所有动作，校验初始前提与写冲突，但不保护策略 |
| `serial` | 选择最低编号、当前真实BT有动作的机器人，只执行一个动作 |
| `same_node` | 按编号预测前序效果，后序须仍选同一节点位置及同一动作；另验动作顺序安全 |
| `same_action` | 同上，但只要求同一 grounded 动作，不要求同一节点位置 |
| `read_write` | 普通动作前提/效果的两两读写保护，不读取BT分支上下文 |
| `bt_read_guard` | 再保护真实tick过程中全部条件读值，包括失败条件；较保守，不是最大并发集 |
| `rank_shield` | 在完整状态图上认证固定串行政策的有限完成步数V，只放行所有顺序合法、结果一致且V严格下降的批次 |

`rank_shield` 保留被认证的串行成功域，因为单动作串行回退始终使V减1；不是全部有解状态完备，也不保证其允许批次包含 `same_action` 的全部允许批次。状态图和子集/排列枚举可能指数或阶乘增长，未解决可扩展证书问题。

## 实测结论

- 三类冲突均可由MRBTP生成BT复现：动作读写不冲突仍可能破坏后续可完成性，普通动作锁不足。
- 两类安全例中，同动作检查和精确证书均从4轮减至3轮；精确证书未比同动作基线额外放行。增加并行不是新颖性证据。
- 五例合计36个可达状态，33个属于固定串行政策成功域。30项测试通过；四种子、结构共享开/关八配置的状态/批次轨迹一致。
- 全部为可靠、无扰动、单位时长、同步批次提交。意图队列明确为空。不能外推原意图共享执行器、异步实机、中途取消、故障或联合技能。

完整定义、条件性证明及实际结果：`docs/cys/MRBTP_CONCURRENCY_DISCRIMINATION_20261109.md`。输出按仓库规则被Git忽略。
