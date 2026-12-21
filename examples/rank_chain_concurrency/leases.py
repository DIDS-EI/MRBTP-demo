"""Static contention sets and exclusive leases for distributed admission.

This module implements the static part of the distributed admission protocol
(see ``research-reports/distributed-admission-protocol-design.md``, sections
1-2).  Everything here depends only on the action model, so it is computed once
at plan time and needs no communication.

Static sets
-----------
For a case with robots ``1..n`` and action model ``A_i`` per robot::

    F(a)      = pre(a) | add(a) | del(a)          footprint of an action
    F_i       = union of F(a) over a in A_i        footprint of robot i
    D_i       = union of del(a) over a in A_i      literals robot i may delete
    Cont_i    = F_i & (union of F_j over j != i)   contended literals of robot i
    Rel_i     = union of D_j over j != i           literals others may delete
    Stable_i  = L \\ Rel_i                           literals no other robot deletes
    F*(a)     = F(a) & Cont_{r(a)}                 contended footprint of a

``Cont_i`` and ``Rel_i`` play different roles and neither subsumes the other.
``Cont_i`` is what a robot must hold to keep its own action interference-free
(Lemmas L1/L2).  ``Rel_i`` is what it must hold to *rely on* a guard literal:
a guard may mention a literal outside robot ``i``'s footprint that another
robot deletes, and such a literal is neither in ``Stable_i`` nor leasable
through ``Cont_i``.  Leasing ``guard & Rel_i`` closes that gap.

Known literals
--------------
A robot may only rely on literals whose truth value it knows exactly::

    Known_i = Stable_i | Lease_i

``F_i \\ Cont_i`` is subsumed by ``Stable_i``: a literal in robot ``i``'s
footprint that no other robot touches cannot be deleted by another robot
either, because ``D_j <= F_j``.

Leases
------
A contended literal may be held by at most one robot at any real time.  That
exclusivity is what turns "I do not know what the others are doing" into "on
this footprint I know enough": Lemma L1 (non-interference) and Lemma L2
(footprint exclusivity) in the design document follow from it.

Scope note
----------
``LeaseTable`` is the ground-truth exclusive-lease service used by the
simulator to audit the protocol.  The *information* consequences of bounded
message delay are modelled separately in ``channel.py`` and
``distributed.py``; this module deliberately does not decide who gets a lease
based on message arrival, so that the novel part of the contribution (the
witness test on a sound under-approximation) is isolated from standard
lease-service engineering.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from examples.concurrency_discrimination.model import Action, Case, State

__all__ = ["footprint", "Contention", "LeaseTable", "LeaseViolation"]


def footprint(action: Action) -> State:
    """``F(a) = pre(a) | add(a) | del(a)``."""
    return action.pre | action.add | action.delete


class LeaseViolation(RuntimeError):
    """Raised when a lease request would break exclusivity."""


@dataclass(frozen=True)
class Contention:
    """Static per-robot contention data derived from the action model."""

    robots: int
    universe: State
    F: dict[int, State]
    D: dict[int, State]
    Cont: dict[int, State]
    Rel: dict[int, State]
    Stable: dict[int, State]
    fstar: dict[str, State]

    @classmethod
    def of(cls, case: Case) -> "Contention":
        robots = case.robots
        F: dict[int, set[str]] = {i: set() for i in range(robots)}
        D: dict[int, set[str]] = {i: set() for i in range(robots)}
        universe: set[str] = set(case.start) | set(case.goal)
        for a in case.actions:
            fp = footprint(a)
            F[a.robot] |= fp
            D[a.robot] |= a.delete
            universe |= fp
        Ff = {i: frozenset(v) for i, v in F.items()}
        Df = {i: frozenset(v) for i, v in D.items()}
        Cont = {
            i: Ff[i] & frozenset().union(*(Ff[j] for j in range(robots) if j != i))
            for i in range(robots)
        }
        # Rel_i: literals that some *other* robot may delete.  Robot i must be
        # able to lease these when it needs to rely on them, even when they are
        # outside its own footprint -- otherwise it could neither know their
        # value nor protect them.
        Rel = {
            i: frozenset().union(*(Df[j] for j in range(robots) if j != i))
            for i in range(robots)
        }
        Stable = {i: frozenset(universe) - Rel[i] for i in range(robots)}
        fstar = {a.name: footprint(a) & Cont[a.robot] for a in case.actions}
        return cls(robots, frozenset(universe), Ff, Df, Cont, Rel, Stable, fstar)

    def known(self, robot: int, leased: State) -> State:
        """``Known_i = Stable_i | Lease_i``.

        Literals in this set have a truth value that ``robot`` knows exactly,
        regardless of how stale its view of the rest of the world is.
        """
        return self.Stable[robot] | leased

    def contended(self, literals: State) -> State:
        """Part of ``literals`` that at least two robots touch."""
        touched = frozenset().union(*self.F.values()) if self.F else frozenset()
        return literals & touched


class LeaseTable:
    """Ground-truth exclusive leases on contended literals.

    All operations are all-or-nothing: ``acquire`` either takes every requested
    literal or takes none, so a robot never runs an action while holding only
    part of its contended footprint.

    ``exclusivity_violations`` counts any attempt to take a literal that is
    already held by a different robot.  It is the audit hook used by the
    experiments: a correct protocol must keep it at zero.
    """

    def __init__(self, contention: Contention) -> None:
        self._contention = contention
        self._owner: dict[str, int] = {}
        self.exclusivity_violations = 0
        self.acquisitions = 0
        self.releases = 0
        self.wait_ticks = 0

    # -- queries ---------------------------------------------------------- #
    def owner(self, literal: str) -> int | None:
        return self._owner.get(literal)

    def held(self, robot: int) -> State:
        return frozenset(l for l, r in self._owner.items() if r == robot)

    def free(self, literals: Iterable[str]) -> State:
        return frozenset(l for l in literals if l not in self._owner)

    # -- mutation --------------------------------------------------------- #
    def available(self, robot: int, literals: State) -> bool:
        """True if ``robot`` holds ``literals`` or they are free."""
        return all(self._owner.get(l) in (None, robot) for l in literals)

    def acquire(self, robot: int, literals: State) -> None:
        """Take ``literals`` for ``robot``; raises on an exclusivity break."""
        blocked = frozenset(
            l for l in literals if self._owner.get(l) not in (None, robot)
        )
        if blocked:
            self.exclusivity_violations += 1
            raise LeaseViolation(
                f"robot {robot} requested {sorted(blocked)} held by "
                f"{sorted({self._owner[l] for l in blocked})}"
            )
        for l in literals:
            self._owner[l] = robot
        if literals:
            self.acquisitions += 1

    def release(self, robot: int, literals: State) -> None:
        for l in literals:
            if self._owner.get(l) == robot:
                del self._owner[l]
        if literals:
            self.releases += 1

    def release_all(self, robot: int) -> None:
        self.release(robot, self.held(robot))

    def snapshot(self) -> dict[str, int]:
        return dict(self._owner)
