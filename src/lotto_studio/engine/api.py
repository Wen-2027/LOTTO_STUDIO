"""Entry point: validate, degrade on missing data, prove or search, relax, verify."""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field, replace
from math import comb
from typing import Any, Iterator, Mapping

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from ..domain.models import (PassCounts, RelaxationEntry, Request, RequestError, Response,
                             Status, Suspension, Ticket, history_hash, parse_request)
from .combos import from_mask
from .context import Context, build_context, data_gaps, gap_message
from .proofs import capacity, proof_counting, proof_sum
from .relax import relax_sequence, relaxation_steps
from .sampler import (Candidate, CandidateBuilder, LimitHit, Search, check_deadline,
                      iter_filtered, size)
from .verify import verify_tickets

RNG_VERSION = f"numpy-{np.__version__}/PCG64/engine-3"
_PARSE_ERRORS = (RequestError, ValueError, TypeError, OverflowError, RecursionError)
_SECOND_STREAM = 2  # second zone uses its own stream: independent of the first-zone search
# One generation at a time per process keeps memory bounded (690 MB cloud floor).
_MEMORY_LOCK = threading.Lock()
# Counting keeps no candidates (tens of MB), so it must not block generation;
# its own lock still allows only one count at a time.
_COUNT_LOCK = threading.Lock()


def _parse_reason(exc: Exception) -> str:
    return str(exc) if isinstance(exc, RequestError) else f"malformed: {type(exc).__name__}"


def _degrade(request: Request, ignore: tuple[str, ...] = ()
             ) -> tuple[list[str], dict[str, Condition], list[Suspension]]:
    """Missing data (D-025 Q10): (locked gaps, conditions to use, suspensions)."""
    gaps = {cid: why for cid, why in data_gaps(request).items() if cid not in ignore}
    blocked = [gap_message(cid, why) for cid, why in gaps.items() if request.conditions[cid].locked]
    conditions = dict(request.conditions)
    suspended: list[Suspension] = []
    if not blocked:
        for cid, why in gaps.items():
            conditions[cid] = replace(conditions[cid], enabled=False)
            suspended.append(Suspension(cid, why))
    return blocked, conditions, suspended


def generate(payload: Mapping[str, Any]) -> Response:
    """Produce tickets for a request. Never raises on bad input."""
    try:
        request = parse_request(payload)
    except _PARSE_ERRORS as exc:
        response = Response(Status.INVALID_REQUEST, rng_version=RNG_VERSION)
        response.diagnostics.messages.append(_parse_reason(exc))
        return response

    response = Response(
        Status.UNKNOWN,
        applied_conditions=dict(request.conditions),
        previous_source=request.previous_source,
        seed=request.seed if request.seed is not None else secrets.randbits(32),
        rng_version=RNG_VERSION,
        history_hash=history_hash(request.history),
        requested=request.m,
    )
    blocked, conditions, response.suspended = _degrade(request)
    if blocked:  # a locked condition without data stops the request
        response.status = Status.DATA_UNAVAILABLE
        response.diagnostics.messages += blocked
        return response
    response.applied_conditions = dict(conditions)

    # one deadline for the whole request, including the wait for the lock
    deadline = time.monotonic() + request.time_limit_ms / 1000
    if not _MEMORY_LOCK.acquire(timeout=request.time_limit_ms / 1000):
        response.diagnostics.limit_hit = "time_limit_ms"
        response.diagnostics.messages.append("engine busy with another request")
        return response
    try:
        _Solver(request, response, conditions, deadline).run()
    except MemoryError:
        response.status, response.tickets = Status.UNKNOWN, []
        response.shortfall_reason = None
        response.diagnostics.messages.append("out of memory")
    finally:
        _MEMORY_LOCK.release()
    return response


def count_passes(payload: Mapping[str, Any]) -> PassCounts:
    """Exact pass counts for a generate() payload. Never raises on bad input.

    Exhaustive (no sampling) and deterministic. Counts use the conditions as
    given: m, mode, seed, H4 / H6 and relaxation play no part. Conditions without
    data are suspended (or stop the count when locked) as in generate(). S01 only
    re-weights, so it is ignored here.
    """
    try:
        request = parse_request(payload)
    except _PARSE_ERRORS as exc:
        return PassCounts(Status.INVALID_REQUEST, messages=[_parse_reason(exc)])
    blocked, conditions, suspended = _degrade(request, ignore=("S01",))
    if blocked:
        return PassCounts(Status.DATA_UNAVAILABLE, messages=blocked)

    deadline = time.monotonic() + request.time_limit_ms / 1000
    if not _COUNT_LOCK.acquire(timeout=request.time_limit_ms / 1000):
        return PassCounts(Status.UNKNOWN, messages=["another count is running"])
    try:
        ctx = build_context(request, conditions)
        counts: dict[str, int] = {}
        joint = sum(int(np.count_nonzero(keep)) for _, keep in
                    iter_filtered(conditions, ctx, deadline, counts))
    except LimitHit as hit:
        return PassCounts(Status.UNKNOWN, messages=[f"stopped by {hit.limit}"])
    except MemoryError:
        return PassCounts(Status.UNKNOWN, messages=["out of memory"])
    finally:
        _COUNT_LOCK.release()
    return PassCounts(None, comb(request.game.n, PICK), counts, joint, suspended=suspended)


@dataclass
class _State:
    """One stage of relaxation: the conditions and how many log entries led to them."""
    conditions: dict[str, Condition]
    steps: int = 0
    feasible_count: int | None = None
    counts: dict[str, int] = field(default_factory=dict)


class _Solver:
    """Solves one request within one shared node / time budget."""

    def __init__(self, request: Request, response: Response,
                 conditions: dict[str, Condition], deadline: float) -> None:
        self.request, self.response, self.deadline = request, response, deadline
        self.ctx: Context = build_context(request, conditions)
        self.builder = CandidateBuilder(self.ctx)
        self.over = capacity(request)            # proof 2: never relaxed
        self.target = self.over[0] if self.over else request.m
        self.nodes = 0
        self.chain: list[int] = []               # most tickets found so far (masks)
        self.state = _State(conditions)          # current (widest) conditions
        self.chain_state = self.state            # conditions self.chain was found under
        self.candidate: Candidate | None = None  # F of self.state, once built
        self.exhausted: list[np.ndarray] | None = None  # bits of the last F searched in vain
        self.log: list[RelaxationEntry] = []

    def _attempt(self, m: int) -> tuple[int, str] | None:
        """Look for m tickets under the current state.

        None = found. (proof number, reason) = proven impossible. LimitHit = unknown.
        """
        request, state = self.request, self.state
        conditions = state.conditions
        check_deadline(self.deadline)
        if reason := proof_counting(request, conditions, self.ctx, m):
            return 3, reason
        if reason := proof_sum(request, conditions, m):
            return 4, reason
        if self.candidate is None:
            self.candidate = self.builder.build(conditions, self.deadline)
            state.counts = self.candidate.counts
            state.feasible_count = size(self.candidate.buckets)
        candidate = self.candidate
        if not state.feasible_count:
            return 1, "no combination passes the enabled conditions"
        impossible = 5, "exhaustive search found no solution"
        if m == self.target and self.exhausted is not None and candidate.same_rows(self.exhausted):
            return impossible  # the step did not change F, which is already exhausted
        # fresh generator per attempt: a relaxed result equals a direct run of its conditions
        search = Search(
            m=m, disjoint=request.h4_disjoint, weights=candidate.weights,
            rng=np.random.Generator(np.random.PCG64(self.response.seed)),
            node_limit=request.node_limit, deadline=self.deadline, nodes=self.nodes)
        try:
            masks = search.run(candidate.buckets)
        finally:
            self.nodes = search.nodes
            if len(search.best) > len(self.chain):  # ties keep the less relaxed state
                self.chain, self.chain_state = search.best, state
        if masks is not None:
            return None
        if m == self.target:
            self.exhausted = candidate.bits  # not the rows: F may be large
        return impossible

    def _relax(self, steps: Iterator[tuple[str, Condition, Condition]],
               failure: tuple[int, str]) -> bool:
        """Apply the next step, if any."""
        step = next(steps, None)
        if step is None:
            return False
        cid, before, after = step
        action = "disabled" if not after.enabled else "widened"
        self.log.append(RelaxationEntry(
            cid, before.to_dict(), after.to_dict(),
            f"{action}: infeasible by proof {failure[0]} ({failure[1]})"))
        self.state = _State({**self.state.conditions, cid: after}, len(self.log))
        self.candidate = None
        return True

    def run(self) -> None:
        request = self.request
        if self.state.conditions["S07"].enabled and self.ctx.never_seen:
            self.response.diagnostics.messages.append(f"never_seen: {list(self.ctx.never_seen)}")
        steps: Iterator[tuple[str, Condition, Condition]] = iter(())
        if request.mode == "auto_relax" and not self.over:
            steps = relaxation_steps(request.game, self.state.conditions,
                                     relax_sequence(request.relax_order))
        failure: tuple[int, str] | None = None   # target proven impossible in self.state
        limit: str | None = None
        ruled_out = self.target + 1              # smallest count proven impossible
        try:
            while True:
                failure = None
                failure = self._attempt(self.target)
                if failure is None or not self._relax(steps, failure):
                    break
            if failure is not None:
                # widest conditions fall short of the target: find the largest smaller set
                ruled_out = self.target
                for m in range(self.target - 1, 0, -1):
                    if m <= len(self.chain) or self._attempt(m) is None:
                        break
                    ruled_out = m
        except LimitHit as hit:
            limit = hit.limit
        self._finish(failure, limit, ruled_out <= len(self.chain) + 1)

    def _finish(self, failure: tuple[int, str] | None, limit: str | None,
                proven_above: bool) -> None:
        """`failure`: why the target is impossible; `proven_above`: nothing longer exists."""
        request, response, over = self.request, self.response, self.over
        diag = response.diagnostics
        count = len(self.chain)
        state = self.chain_state if count else self.state
        response.applied_conditions = dict(state.conditions)
        response.relaxation_log = self.log[:state.steps]
        diag.feasible_count, diag.pass_count_by_condition = state.feasible_count, state.counts
        diag.nodes, diag.limit_hit = self.nodes, limit
        causes: list[str] = []
        if over:
            diag.proof = 2
            diag.messages.append(over[1])
            causes.append(over[1])
        if failure is not None and count < self.target:
            if not over:
                diag.proof = failure[0]
                causes.append(f"infeasible by proof {failure[0]} ({failure[1]})")
            diag.messages.append(failure[1])
        if limit:
            causes.append(f"stopped by {limit}")
            if diag.proof is None:
                diag.messages.append(f"stopped by {limit}; infeasibility not proven")
            elif count < self.target and not proven_above:
                diag.messages.append(f"stopped by {limit}; smaller ticket counts not fully searched")

        if not count:
            # INFEASIBLE = m proven impossible and not even one ticket in hand
            response.status = Status.UNKNOWN if diag.proof is None else Status.INFEASIBLE
            return
        tickets = _attach_second(request, [from_mask(x) for x in self.chain], response.seed)
        partial = count < request.m
        violations = verify_tickets(request, tickets, state.conditions,
                                    suspended=response.suspended, partial=partial)
        if violations:  # defensive: never release tickets that fail the independent check
            response.status = Status.UNKNOWN
            diag.messages += ["verification failed", *violations]
            return
        response.tickets = tickets
        if not partial:
            response.status = Status.FEASIBLE
            return
        response.status = Status.PARTIAL
        proven = bool(over and count == over[0]) or (failure is not None and proven_above)
        response.shortfall_reason = (
            f"{'; '.join(causes)}; returned {count} of {request.m} tickets; "
            f"{'proven maximum' if proven else 'not proven maximum'}")


def _attach_second(request: Request, mains: list[tuple[int, ...]], seed: int) -> list[Ticket]:
    pool = request.game.second_n
    if not pool:
        return [Ticket(a, None) for a in mains]
    rng = np.random.default_rng([seed, _SECOND_STREAM])
    if request.h6_second_disjoint:
        seconds = rng.permutation(pool)[:len(mains)] + 1
    else:
        seconds = rng.integers(1, pool + 1, size=len(mains))
    return [Ticket(a, int(b)) for a, b in zip(mains, seconds)]
