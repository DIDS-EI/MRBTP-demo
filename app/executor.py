"""Part 2 — Execute the planned behavior trees.

This is the *execution* half of MRBTP.  Every simulation step, each agent
ticks its own behavior tree, decides a primitive MiniGrid action, and the
environment applies it.

The headline feature is the ``share_belief`` switch, which controls the
**multi-agent communication / belief space**:

    * ``share_belief=True``  (default, the paper's behaviour)
        Agents coordinate through ``env.blackboard["predict_condition"]``.
        When one agent accepts a macro task, its sub-goals are broadcast so
        the others *assume those literals will become true* and therefore
        (a) don't redundantly redo the same job and (b) wait on preconditions
        a teammate is about to satisfy (e.g. "door will be opened").

    * ``share_belief=False``
        Each agent's belief space is kept empty, so every agent reasons
        purely from the *real* environment state with no knowledge of what
        the others intend.  This is the useful ablation: you can watch the
        team lose coordination (duplicated work / deadlocks) when the shared
        channel is switched off.

How the toggle works under the hood
-----------------------------------
The coordination is implemented in ``Agent.finish_current_task`` /
``Agent.update_current_task`` (they write predicted literals into the
blackboard and copy them onto every agent's ``predict_condition``).  The
behavior-tree nodes then read ``agent.predict_condition`` in
``check_if_in_predict_condition`` (conditions) and
``check_if_pre_in_predict_condition`` (actions).

To disable sharing *without editing the library*, we replace those two
methods on each agent instance with no-broadcast versions and keep every
``predict_condition`` empty.  Conditions/actions then always fall through
to the real-state checks.
"""

from __future__ import annotations

import copy
import types
from dataclasses import dataclass, field
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

from core.behavior_tree.behavior_tree import BehaviorTree
from core.behavior_tree.base_nodes.CompositeAction import CompositeAction
from core.behavior_tree.utils import Status
from core.btp.scheduler import Branch, PrioritizedSwitchingScheduler
from core.utils import parse_predicate_logic
from core.utils.tools import print_colored

from app.planner import PlanResult


@dataclass
class TickRecord:
    """The behavior-tree tick outcome for one agent in one simulation step."""

    agent_id: int
    action_name: str          # the MiniGrid primitive chosen this step
    bt_status: str            # SUCCESS / RUNNING / FAILURE of the BT root
    tick_output: str          # per-node status lines from the StatusVisitor


@dataclass
class StepRecord:
    """All agents' tick outcomes for a single simulation step."""

    step: int
    ticks: List[TickRecord] = field(default_factory=list)
    done: bool = False


@dataclass
class SigmaDispatchRecord:
    """A sigma_rho dispatch event (created when a new branch is selected)."""

    step: int
    branch: Branch
    state_before: FrozenSet[str]


@dataclass
class ExecutionResult:
    """Summary of a full execution run."""

    success: bool
    steps: int
    share_belief: bool
    execution_mode: str = "free_running"
    termination: str = "max_steps"
    dispatches: List[SigmaDispatchRecord] = field(default_factory=list)
    history: List[StepRecord] = field(default_factory=list)


# A hook called after every simulation step (used by the visualizer to
# render + print the tick result live).
StepCallback = Callable[[StepRecord, "object"], None]


def execute(
    env,
    plan: PlanResult,
    *,
    share_belief: bool = True,
    execution_mode: str = "free_running",
    max_steps: int = 500,
    on_step: Optional[StepCallback] = None,
    should_stop: Optional[Callable[[StepRecord, "object"], bool]] = None,
    print_ticks: bool = False,
) -> ExecutionResult:
    """Run the planned behavior trees until the goal is met or steps run out.

    Args:
        env: the built environment whose ``agents`` will run the plan.
        plan: the :class:`PlanResult` returned by ``plan_behavior_trees``.
        share_belief: enable/disable the shared communication belief space.
        execution_mode: ``"free_running"`` (legacy default: tick all BTs each
            step) or ``"sigma_rho"`` (serialized prioritized switching).
        max_steps: hard cap on simulation steps (safety against deadlocks).
        on_step: optional callback invoked with each :class:`StepRecord`
            (and the env) right after the step is applied — the visualizer
            uses this to render and print.
        should_stop: optional predicate ``(record, env) -> bool`` checked
            after each step; returning ``True`` aborts the run early (still
            reported as ``success=False``). Useful to bail out of a detected
            deadlock instead of spinning all the way to ``max_steps``.
        print_ticks: if ``True``, print a compact tick summary each step.

    Returns:
        An :class:`ExecutionResult` with the full per-step history.
    """
    # Bind each behavior tree to its agent.
    for agent, bt in zip(env.agents, plan.bt_list):
        agent.bind_bt(bt)

    if execution_mode not in {"free_running", "sigma_rho"}:
        raise ValueError(
            f"Unsupported execution_mode={execution_mode!r}; "
            "expected 'free_running' or 'sigma_rho'."
        )

    # sigma_rho must evaluate branch guards against REAL state, so we always
    # disable the shared belief channel in this mode.
    effective_share_belief = share_belief
    if execution_mode == "sigma_rho":
        if share_belief:
            print_colored(
                "execution_mode='sigma_rho' forces real-state guard checks; "
                "disabling shared belief space.",
                "yellow",
            )
        effective_share_belief = False

    # Configure the belief space according to the effective toggle.
    if not effective_share_belief:
        _disable_belief_sharing(env)

    # The env prints its own verbose tick block when this is on; we keep it
    # off and produce our own compact summary instead.
    env.print_ticks = False

    sigma_runtime: Optional[_SigmaRhoRuntime] = None
    if execution_mode == "sigma_rho":
        sigma_runtime = _SigmaRhoRuntime(
            env=env, plan=plan, scheduler=_resolve_scheduler(plan)
        )

    history: List[StepRecord] = []
    done = False
    stuck = False
    aborted = False
    termination = "max_steps"
    step = 0

    while step < max_steps:
        advanced = True
        if execution_mode == "free_running":
            # Drive every agent one tick and apply their actions to the world.
            done = _step_all_agents(env)
            stuck = False
        else:
            done, stuck, advanced = sigma_runtime.step(step)
            if not advanced:
                if done:
                    termination = "goal"
                elif stuck:
                    termination = _classify_sigma_stuck(plan, sigma_runtime, step)
                break

        record = _collect_step_record(env, step, done)
        history.append(record)

        if print_ticks:
            _print_step(record)
        if on_step is not None:
            on_step(record, env)

        step += 1

        if not done and should_stop is not None and should_stop(record, env):
            aborted = True
            termination = "aborted"
            break

        if done:
            termination = "goal"
            break

        if stuck:
            if execution_mode == "sigma_rho" and sigma_runtime is not None:
                termination = _classify_sigma_stuck(plan, sigma_runtime, step)
            else:
                termination = "stuck"
            break

    if not aborted and not done and not stuck and step >= max_steps:
        termination = "max_steps"
    if done and termination != "goal":
        termination = "goal"
    if stuck and termination not in {"stuck", "aborted", "not_in_roa", "plan_failed"}:
        termination = "stuck"

    if aborted:
        print_colored(f"\nAborted early at step {step} (deadlock detected, "
                      f"share_belief={effective_share_belief}, "
                      f"mode={execution_mode}).", "red")
    elif done:
        print_colored(f"\nTask finished in {step} steps "
                      f"(share_belief={effective_share_belief}, "
                      f"mode={execution_mode}).", "green")
    elif stuck:
        if termination == "not_in_roa":
            print_colored(
                f"\nNo valid branch at step {step}: start state is outside R_Phi "
                f"(planner_termination={getattr(plan, 'planner_termination', 'unknown')}).",
                "red",
            )
        elif termination == "plan_failed":
            print_colored(
                f"\nPlanner did not prove reachability from start "
                f"(planner_termination={getattr(plan, 'planner_termination', 'unknown')}); "
                f"sigma_rho cannot dispatch at step {step}.",
                "red",
            )
        else:
            print_colored(
                f"\nStuck at step {step}: no valid sigma_rho branch while goal "
                f"is still false (mode={execution_mode}).",
                "red",
            )
    else:
        print_colored(f"\nReached max_steps={max_steps} without finishing "
                      f"(share_belief={effective_share_belief}, "
                      f"mode={execution_mode}).", "red")

    return ExecutionResult(
        success=done,
        steps=step,
        share_belief=effective_share_belief,
        execution_mode=execution_mode,
        termination=termination,
        dispatches=[] if sigma_runtime is None else list(sigma_runtime.dispatches),
        history=history,
    )


# --------------------------------------------------------------------------- #
# Stepping
# --------------------------------------------------------------------------- #

def _step_all_agents(env) -> bool:
    """Tick every agent once and apply its chosen action. Returns ``done``.

    This mirrors ``MiniGridMAGridEnv.step`` but is spelled out here so the
    demo's main loop is transparent (and so we never accidentally trigger the
    env's own pygame rendering — the visualizer owns rendering).

    Backends that own their own stepping (e.g. the pure-symbolic VirtualHome
    backend, which has no poses to focus / update) may expose ``tick_step()``;
    it takes over the whole step and keeps the MiniGrid-specific
    ``set_focus_agent / agent_step / get_focus_agent`` triple out of the
    backend contract.  The built-in MiniGrid path is unchanged.
    """
    if hasattr(env, "tick_step"):
        return bool(env.tick_step())

    env.step_count += 1
    done = True

    for i in range(env.num_agent):
        agent = env.agents[i]
        action = agent.step()                # ticks the agent's behavior tree

        env.set_focus_agent(agent)           # load this agent's pose
        env.agent_step(action)               # apply the primitive to the grid
        env.get_focus_agent(agent)           # store the updated pose back

        if not agent.bt_success:
            done = False

    return done


@dataclass
class _RunningBranch:
    branch: Branch
    action_node: object
    guard_drop_reselect: bool = True


class _SigmaRhoRuntime:
    """Serialized sigma_rho runtime on top of a concrete environment."""

    def __init__(
        self,
        *,
        env,
        plan: PlanResult,
        scheduler: PrioritizedSwitchingScheduler,
    ):
        self.env = env
        self.plan = plan
        self.scheduler = scheduler
        self.dispatches: List[SigmaDispatchRecord] = []
        self.running: Optional[_RunningBranch] = None
        self.stuck_reason: Optional[str] = None
        self.last_state: FrozenSet[str] = frozenset()
        self.symbolic_start_in_roa = scheduler.in_region_of_attraction(plan.start_state)

        literals = set(scheduler.goal)
        for branch in scheduler.branches:
            literals.update(branch.guard)
            literals.update(branch.target)
        self.literal_nodes = _build_condition_nodes(env, literals)

    def step(self, step_index: int) -> Tuple[bool, bool, bool]:
        """Advance one primitive step. Returns ``(done, stuck, advanced)``."""
        state_before = self._symbolic_state()
        self.last_state = state_before
        self.stuck_reason = None
        if self.scheduler.goal <= state_before:
            _set_all_idle_actions(self.env)
            return True, False, False

        # If the dispatched branch is no longer applicable (or already
        # achieved), release it and let sigma_rho re-select.
        if self.running is not None:
            if self.running.branch.target <= state_before:
                self.running = None
            elif (
                self.running.guard_drop_reselect
                and not (self.running.branch.guard <= state_before)
            ):
                self.running = None

        if self.running is None:
            branch = self.scheduler.select(state_before)
            if branch is None:
                _set_all_idle_actions(self.env)
                self.stuck_reason = "no_valid_branch"
                return False, True, False
            action_node = _instantiate_action_node(self.env, self.plan, branch)
            self.running = _RunningBranch(
                branch=branch,
                action_node=action_node,
                # Composite/macro actions intentionally evolve internal state
                # over many ticks; their dispatch guard may become false before
                # the macro target is reached, so we do not preempt on guard drop.
                guard_drop_reselect=not isinstance(action_node, CompositeAction),
            )
            self.dispatches.append(
                SigmaDispatchRecord(
                    step=step_index, branch=branch, state_before=state_before
                )
            )

        running = self.running
        action_status = running.action_node.update()
        _apply_serialized_actions(self.env, running.branch.agent_id)

        state_after = self._symbolic_state()
        done = self.scheduler.goal <= state_after
        if done:
            self.running = None
            return True, False, True

        # Release and re-select after target reached OR explicit action terminal.
        if running.branch.target <= state_after or action_status in {
            Status.SUCCESS,
            Status.FAILURE,
        }:
            self.running = None

        return False, False, True

    def _symbolic_state(self) -> FrozenSet[str]:
        true_literals = set()
        for literal, node in self.literal_nodes.items():
            if node.update() == Status.SUCCESS:
                true_literals.add(literal)
        return frozenset(true_literals)


def _collect_step_record(env, step: int, done: bool) -> StepRecord:
    """Read each agent's behavior-tree tick result into a StepRecord."""
    record = StepRecord(step=step, done=done)
    for i, agent in enumerate(env.agents):
        bt = agent.bt
        status = bt.root.status.value if bt.root.status is not None else "INVALID"
        record.ticks.append(
            TickRecord(
                agent_id=i,
                action_name=getattr(agent.action, "name", str(agent.action)),
                bt_status=status,
                tick_output=bt.visitor.output_str,
            )
        )
    return record


def _print_step(record: StepRecord) -> None:
    """Compact, colourised per-step summary."""
    print_colored(f"===== step {record.step} =====", "blue")
    for tick in record.ticks:
        colour = "green" if tick.bt_status == "SUCCESS" else "yellow"
        print_colored(
            f"  agent-{tick.agent_id}: action={tick.action_name:<8} "
            f"bt={tick.bt_status}",
            colour,
        )


# --------------------------------------------------------------------------- #
# Belief-space toggle
# --------------------------------------------------------------------------- #

def _disable_belief_sharing(env) -> None:
    """Turn every agent into an island: no shared predicted conditions.

    We swap the two coordination methods for no-broadcast stand-ins and
    clear the blackboard / per-agent prediction sets.  After this, the
    behavior-tree nodes always evaluate against the real environment state.
    """
    env.blackboard["predict_condition"] = {"success": set(), "fail": set()}
    env.blackboard["task_agents_queue"] = []

    for agent in env.agents:
        agent.predict_condition = {"success": set(), "fail": set()}

        def finish_current_task(self):
            # No teammate broadcast — only forget any finished task locally.
            return None

        def update_current_task(self):
            # Keep the step()-loop's re-tick bookkeeping intact, but never
            # write predicted literals into the (shared) belief space.
            self.last_accept_task = copy.deepcopy(self.current_task)
            self.predict_condition = {"success": set(), "fail": set()}

        agent.finish_current_task = types.MethodType(finish_current_task, agent)
        agent.update_current_task = types.MethodType(update_current_task, agent)


def _resolve_scheduler(plan: PlanResult) -> PrioritizedSwitchingScheduler:
    scheduler = getattr(plan, "scheduler", None)
    if scheduler is not None:
        return scheduler

    planner = getattr(plan, "planner", None)
    if planner is None:
        raise RuntimeError(
            "sigma_rho execution requires PlanResult.scheduler or "
            "PlanResult.planner."
        )
    return PrioritizedSwitchingScheduler.from_planner(planner)


def _classify_sigma_stuck(plan: PlanResult, runtime: _SigmaRhoRuntime, step: int) -> str:
    planner_reason = getattr(plan, "planner_termination", None)
    if planner_reason is None:
        planner = getattr(plan, "planner", None)
        planner_reason = getattr(planner, "termination_reason", None)

    if runtime.stuck_reason == "no_valid_branch" and step == 0:
        if not runtime.symbolic_start_in_roa:
            # The planner did not produce a dispatchable branch from s0.
            if planner_reason and planner_reason != "start_reached":
                return "plan_failed"
            return "not_in_roa"
        if planner_reason and planner_reason != "start_reached":
            return "plan_failed"

    if planner_reason == "max_time_limit":
        return "plan_failed"
    return "stuck"


def _build_condition_nodes(
    env, literals: Iterable[str]
) -> Dict[str, object]:
    if not env.agents:
        raise RuntimeError("Environment has no agents; cannot evaluate guards.")

    behavior_lib = env.agents[0].behavior_lib
    condition_lib = behavior_lib["Condition"]
    anchor_agent = env.agents[0]
    nodes: Dict[str, object] = {}

    for literal in sorted(set(literals)):
        cls_name, args = parse_predicate_logic(literal)
        cls = condition_lib.get(cls_name)
        if cls is None:
            raise KeyError(
                f"Condition class '{cls_name}' is missing from behavior library; "
                f"cannot evaluate sigma_rho literal '{literal}'."
            )
        node = cls(*args)
        node.bind_agent(anchor_agent)
        nodes[literal] = node
    return nodes


def _instantiate_action_node(env, plan: PlanResult, branch: Branch):
    cls_name, args = parse_predicate_logic(branch.action)
    behavior_lib = env.agents[branch.agent_id].behavior_lib
    action_cls = behavior_lib["Action"].get(cls_name)

    if action_cls is not None:
        node = action_cls(*args)
    else:
        # Composite/macro action: materialize the sub-tree from this agent's
        # BTML bundle and wrap it as a CompositeAction node.
        sub_btml_dict = getattr(plan.btml_list[branch.agent_id], "sub_btml_dict", {})
        sub_btml = sub_btml_dict.get(cls_name)
        if sub_btml is None:
            raise KeyError(
                f"Action class '{cls_name}' is missing from behavior library and "
                f"no composite sub-tree was found for agent-{branch.agent_id}."
            )
        ins_btml = sub_btml.instantiate(args)
        composite_cls = type(cls_name, (CompositeAction,), {})
        node = composite_cls(*args)
        node.subtree = BehaviorTree(ins_btml, behavior_lib)

    node.bind_agent(env.agents[branch.agent_id])
    return node


def _idle_action(env):
    actions = getattr(env, "actions", None)
    return getattr(actions, "done", None) if actions is not None else None


def _set_all_idle_actions(env) -> None:
    idle = _idle_action(env)
    if idle is None:
        for agent in env.agents:
            if not hasattr(agent, "action"):
                continue
            agent.action = None
        return
    for agent in env.agents:
        agent.action = idle


def _apply_serialized_actions(env, active_agent_id: int) -> None:
    idle = _idle_action(env)

    if hasattr(env, "step_count"):
        env.step_count += 1

    # MiniGrid-style backend: explicitly apply one primitive per agent.
    if (
        hasattr(env, "set_focus_agent")
        and hasattr(env, "agent_step")
        and hasattr(env, "get_focus_agent")
    ):
        for i, agent in enumerate(env.agents):
            if i != active_agent_id:
                if idle is not None:
                    agent.action = idle
            else:
                if getattr(agent, "action", None) is None and idle is not None:
                    agent.action = idle

            action = getattr(agent, "action", None)
            if action is None:
                continue

            env.set_focus_agent(agent)
            env.agent_step(action)
            env.get_focus_agent(agent)
        return

    # Symbolic-style backend: action node already mutated env state.
    for i, agent in enumerate(env.agents):
        if i != active_agent_id and idle is not None:
            agent.action = idle
