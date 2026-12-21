"""Message channel with bounded delay and loss, one inbox per robot.

The distributed admission protocol assumes only that every message is either
delivered within ``delay`` ticks or lost, and that a sender may retransmit.
This module provides exactly that, and nothing more: it has no notion of
shared state, so a robot can only learn about the world by reading its own
inbox.

Contrast with ``executor.py``: there, ``delay`` and ``loss`` model delayed or
refused admission *on top of a shared, exact execution state*, and the module
docstring says so explicitly ("This is a centralized abstraction; it does not
model robots holding different views of the running set").  Here each robot
holds its own view, and all of its knowledge arrives through this channel.

Loss model
----------
A message is dropped independently with probability ``loss`` at send time.
Senders retransmit by re-sending, so a lost message delays knowledge rather
than removing it; the experiments measure that delay as a liveness cost.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Iterable

__all__ = ["Message", "Channel"]


@dataclass(frozen=True)
class Message:
    """One message in flight."""

    kind: str
    sender: int
    sent_at: int
    deliver_at: int
    payload: Any
    seq: int = 0

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Message({self.kind}, from={self.sender}, at={self.deliver_at})"


@dataclass
class Channel:
    """Per-robot inboxes with bounded delivery delay and random loss."""

    robots: int
    delay: int = 0
    loss: float = 0.0
    rng: random.Random = field(default_factory=random.Random)
    _queue: list[Message] = field(default_factory=list, repr=False)
    _seq: int = 0
    sent: int = 0
    delivered: int = 0
    lost: int = 0

    def __post_init__(self) -> None:
        if self.delay < 0:
            raise ValueError("delay must be non-negative")
        if not 0.0 <= self.loss <= 1.0:
            raise ValueError("loss must be in [0, 1]")

    # -- sending ---------------------------------------------------------- #
    def send(self, t: int, sender: int, kind: str, payload: Any,
             recipients: Iterable[int] | None = None) -> None:
        """Queue one copy per recipient, each subject to independent loss."""
        if recipients is None:
            recipients = (r for r in range(self.robots) if r != sender)
        for r in recipients:
            self.sent += 1
            if self.loss and self.rng.random() < self.loss:
                self.lost += 1
                continue
            self._seq += 1
            self._queue.append(
                Message(kind, sender, t, t + self.delay, payload, self._seq)
            )

    def broadcast(self, t: int, sender: int, kind: str, payload: Any) -> None:
        """Send to every other robot."""
        self.send(t, sender, kind, payload)

    # -- receiving -------------------------------------------------------- #
    def poll(self, t: int) -> dict[int, list[Message]]:
        """Deliver every message due at or before ``t``, per recipient inbox."""
        due = [m for m in self._queue if m.deliver_at <= t]
        if not due:
            return {}
        self._queue = [m for m in self._queue if m.deliver_at > t]
        boxes: dict[int, list[Message]] = {}
        # A message carries no explicit recipient list, so it is delivered to
        # every robot except its sender; that matches the broadcast traffic the
        # protocol actually uses.
        for m in sorted(due, key=lambda m: (m.deliver_at, m.seq)):
            for r in range(self.robots):
                if r == m.sender:
                    continue
                boxes.setdefault(r, []).append(m)
                self.delivered += 1
        return boxes

    # -- introspection ---------------------------------------------------- #
    def in_flight(self) -> int:
        return len(self._queue)

    def stats(self) -> dict[str, int]:
        return dict(sent=self.sent, delivered=self.delivered, lost=self.lost,
                    in_flight=self.in_flight())
