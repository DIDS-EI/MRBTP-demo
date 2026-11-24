"""Key integration contracts for the restaurant fork; no fake execution."""
from dataclasses import dataclass
from typing import Protocol, Mapping, Sequence, Literal

Status = Literal['RUNNING', 'SUCCESS', 'FAILURE']


@dataclass(frozen=True)
class ActionRequest:
    robot: str
    name: str
    arguments: tuple[str, ...]
    token: str  # Full action identity; not merely the robot id.


class ObservationBridge(Protocol):
    def observe_predicates(self) -> set[str]:
        """Read At/On/Docked/Ready/TrayEmpty from actual contact and pose."""
        ...
    def support_height(self, station: str) -> float: ...
    def obstacle_geometry(self) -> Sequence[Mapping]: ...


class MotionBridge(Protocol):
    def check_route(self, robot: str, start: str, goal: str) -> Mapping:
        """Include swept body, carried payload and arm/rotor clearance."""
        ...
    def start_action(self, request: ActionRequest) -> Status: ...
    def tick_action(self, request: ActionRequest, dt: float) -> Status:
        """Set ctrl only. A single world step integrates all robots."""
        ...
    def cancel_action(self, token: str) -> None: ...


class TreeBridge(Protocol):
    def compile_per_robot(self, initial: set[str], goal: set[str], action_models: Sequence) -> Mapping:
        """Reuse copied core.btp.MRBTP; one independent tree per robot."""
        ...
    def tick_all(self, observations: set[str]) -> Sequence[ActionRequest]: ...


class SafetyGate(Protocol):
    def before_load(self, carrier: str) -> bool:
        """Carrier stationary and supported; drone additionally rotors off."""
        ...
    def after_action(self, request: ActionRequest, before: set[str], after: set[str]) -> bool:
        """Validate preserved preconditions + add, and absence of del."""
        ...
    def camera_visibility(self, robot: str, payload: str) -> Mapping: ...


class RestaurantRuntime:
    """Thin public entry; implementation stays in runtime.py for auditing."""
    def run(self, task_id: str):
        from runtime import run
        return run(task_id)

    @staticmethod
    def supported_tasks() -> tuple[str, ...]:
        from runtime import TASKS
        return TASKS
