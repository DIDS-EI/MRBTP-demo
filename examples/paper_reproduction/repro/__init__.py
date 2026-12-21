"""examples/paper_reproduction/repro —— MRBTP 论文行为树扩展实验的忠实复现。

模块：
  core           Action(继承 PlanningAction)、纯符号对照执行器；规划 API 薄代理
  btp_adapter    复用 core/btp 的 MABTP/MAOBTP/PlanningAgent/CompositeActionPlanner，
                 只覆盖论文 Alg.2 终止条件、去重与快照剪枝；产出 BTML
  legacy_runtime 老版本真实 py_trees tick 链路：BTML → BehaviorTree → bind_bt
                 → env.step() → bt.tick()（nodes/agent/env/runtime）
  domains        Warehouse / VirtualHome 两套 STRIPS 域（移植自老版本 MRBTP）
  data_sources   任务数据集、LLM 子树推理结果、归档原始结果、论文原值
  vh_common      VirtualHome 单次实验装配
  report         CSV / Markdown / PNG 输出
  summary        SUMMARY.md（论文原值 vs 复现值）
  run_all        一键跑全部
  selftest       语义自检
运行：
  .venv/bin/python examples/paper_reproduction/repro/run_all.py
"""
