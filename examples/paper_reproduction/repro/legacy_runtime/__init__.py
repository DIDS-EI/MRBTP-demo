"""legacy_runtime —— 老版本 MRBTP 的「BTML → py_trees → bind_bt → env.step()」
真实执行链路的移植（符号版，无 gym/Unity/MiniGrid 渲染）。

  nodes.py     WareHouseAction / WareHouseCondition / IsSelfTask / SelfAcceptTask / FinishTask
  agent.py     numerical_env.Agent + virtualhome.Agent（意图队列、subtask chain）
  env.py       MiniCompEnv / VHCompEnv（符号 state、失败注入、统计）
  runtime.py   core/btp 规划 → BTML → BehaviorTree → bind_bt → 老版本主循环
"""
from .runtime import (PyTreeRuntime, RuntimeResult, build_baseline_runtime,
                      build_runtime, run_trials)

__all__ = ["PyTreeRuntime", "RuntimeResult", "build_runtime",
           "build_baseline_runtime", "run_trials"]
