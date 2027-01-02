"""Entry point: validate, degrade on missing data, prove or search, relax, verify."""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field, replace
from math import comb
from typing import Any, Iterator, Mapping

import numpy as np

from .. import release_free_memory
from ..domain.conditions import Condition
from ..domain.games import PICK
from ..domain.models import (PassCounts, RelaxationEntry, Request, RequestError, Response,
                             Status, Suspension, Ticket, history_hash, parse_request)
from .combos import from_mask, to_masks
from .context import Context, build_context, data_gaps, gap_message
from .proofs import capacity, proof_counting, proof_included, proof_sum
from .relax import relax_sequence, relaxation_steps
from .sampler import (PROCESS_BITMAPS, Candidate, CandidateBuilder, LimitHit, Search,
                      SharedBitmaps, check_deadline, iter_filtered, size)
from .verify import verify_tickets

RNG_VERSION = f"numpy-{np.__version__}/PCG64/engine-4"
# a request with included or excluded numbers; without them engine-4 draws are unchanged
RNG_VERSION_MANUAL = f"numpy-{np.__version__}/PCG64/engine-5"
_PARSE_ERRORS = (RequestError, ValueError, TypeError, OverflowError, RecursionError)
_SECOND_STREAM = 2  # second zone uses its own stream: independent of the first-zone search
# added to shortfall_reason when the least relaxed stage could not be confirmed
EARLIER_STAGE_UNCHECKED = "fewer relaxation steps may also give this many tickets"
# nodes one stage may use per round while looking for the least relaxed stage
STAGE_NODE_SLICE, STAGE_SLICE_GROWTH = 4096, 8
# That search only polishes a result already in hand and holds the process lock meanwhile.
# It is bounded by nodes, so that its answer does not depend on the machine's speed: a
# stage still undecided with this share is given up.
STAGE_MAX_SLICE = STAGE_NODE_SLICE * STAGE_SLICE_GROWTH
# Wall-clock guard: bounds that hold on a slow machine. There the walk can stop earlier
# than the node shares would, but it never cuts the first probe (no relaxation at all).
REFINE_TIME_LIMIT_S = 8.0
# A search still running this long after its request got the lock, over a small
# enough F, goes on without the lock so that waiting requests are served. Its
# budget, random stream and search order do not change.
STEP_ASIDE_AFTER_S = 3.0
# Covers every request made of default or stricter conditions: 大樂透 defaults without
# history pass 6,674,396 of C(49,6) (those needing history only take rows away) and
# C(38,6) is 2,760,681. At most two candidate sets are alive at once: the holder's and
# the one search beside it, here 56 MB of rows plus the smaller sets that search draws
# from them. A wider set keeps the lock.
STEP_ASIDE_MAX_ROWS = 7_000_000
# While another request holds a lock, the search beside it runs this long, then
# naps: Python threads share one interpreter, and without the naps a waiting
# request was served many times slower than alone.
ASIDE_RUN_S, ASIDE_NAP_S = 0.001, 0.004
# One candidate build at a time per process keeps memory bounded (690 MB cloud floor).
_MEMORY_LOCK = threading.Lock()
# At most one search runs beside the holder of _MEMORY_LOCK.
_ASIDE_SLOT = threading.Lock()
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


def generate(payload: Mapping[str, Any], *,
             shared_bitmaps: SharedBitmaps | None = None) -> Response:
    """Produce tickets for a request. Never raises on bad input.

    `shared_bitmaps` is internal, not part of the request contract: a dict kept between
    calls so history-independent filters are evaluated once. The back-test keeps its
    own; without one the process-wide PROCESS_BITMAPS is used. Within the time limits
    the response is the same with or without it.
    """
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
        rng_version=RNG_VERSION_MANUAL if request.manual else RNG_VERSION,
        history_hash=history_hash(request.history),
        requested=request.m,
    )
    blocked, conditions, response.suspended = _degrade(request)
    if blocked:  # a locked condition without data stops the request
        response.status = Status.DATA_UNAVAILABLE
        response.diagnostics.messages += blocked
        return response
    response.applied_conditions = dict(conditions)

    # one deadline for the whole request, including every wait for the lock
    deadline = time.monotonic() + request.time_limit_ms / 1000
    turn = _Turn()
    if not turn.lock(deadline):
        response.diagnostics.limit_hit = "time_limit_ms"
        response.diagnostics.messages.append("engine busy with another request")
        return response
    try:
        shared = PROCESS_BITMAPS if shared_bitmaps is None else shared_bitmaps
        _Solver(request, response, conditions, deadline, turn, shared).run()
    except MemoryError:
        response.status, response.tickets = Status.UNKNOWN, []
        response.shortfall_reason = None
        response.diagnostics.messages.append("out of memory")
    finally:
        turn.close()
        release_free_memory()   # the solver and its candidate arrays are gone by now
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
        banned = np.uint64(_mask(request.exclude))
        required = np.uint64(_mask(request.include) if request.include_scope == "each" else 0)
        joint = 0
        for chunk, keep in iter_filtered(conditions, ctx, deadline, counts):
            if banned or required:        # each filter alone ignores the chosen numbers
                masks = to_masks(chunk)
                keep &= ((masks & banned) == 0) & ((masks & required) == required)
            joint += int(np.count_nonzero(keep))
    except LimitHit as hit:
        return PassCounts(Status.UNKNOWN, messages=[f"stopped by {hit.limit}"])
    except MemoryError:
        return PassCounts(Status.UNKNOWN, messages=["out of memory"])
    finally:
        _COUNT_LOCK.release()
        release_free_memory()
    return PassCounts(None, comb(request.game.n, PICK), counts, joint, suspended=suspended)


def _mask(numbers: tuple[int, ...]) -> int:
    return sum(1 << (x - 1) for x in numbers)


class _Turn:
    """One request's hold on the two process locks."""

    def __init__(self) -> None:
        self.locked = self.aside = False
        self.since = self.woke = 0.0

    def lock(self, deadline: float) -> bool:
        """Take (or take back) _MEMORY_LOCK; needed before candidates are built."""
        if not self.locked:
            self.locked = _MEMORY_LOCK.acquire(timeout=max(0.0, deadline - time.monotonic()))
            self.since = self.since or time.monotonic()
        return self.locked

    def between_nodes(self, rows: int) -> None:
        """Step aside once a search over `rows` candidates runs long; then give way."""
        if not self.locked:
            if ((_MEMORY_LOCK.locked() or _COUNT_LOCK.locked())
                    and time.monotonic() >= self.woke + ASIDE_RUN_S):
                time.sleep(ASIDE_NAP_S)
                self.woke = time.monotonic()
            return
        if rows > STEP_ASIDE_MAX_ROWS or time.monotonic() < self.since + STEP_ASIDE_AFTER_S:
            return
        self.aside = self.aside or _ASIDE_SLOT.acquire(blocking=False)
        if self.aside:
            _MEMORY_LOCK.release()
            self.locked = False

    def close(self) -> None:
        if self.locked:
            _MEMORY_LOCK.release()
        if self.aside:
            _ASIDE_SLOT.release()
        self.locked = self.aside = False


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
                 conditions: dict[str, Condition], deadline: float, turn: _Turn,
                 shared_bitmaps: SharedBitmaps | None = None) -> None:
        self.request, self.response, self.deadline = request, response, deadline
        self.turn = turn
        self.ctx: Context = build_context(request, conditions)
        each = request.include_scope == "each"
        self.builder = CandidateBuilder(self.ctx, shared_bitmaps, _mask(request.exclude),
                                        _mask(request.include) if each else 0)
        self.cover = 0 if each else _mask(request.include)
        self.over = capacity(request)            # proof 2: never relaxed
        self.target = self.over[0] if self.over else request.m
        self.nodes = 0
        self.chain: list[int] = []               # most tickets found so far (masks)
        self.state = _State(conditions)          # current (widest) conditions
        self.chain_state = self.state            # conditions self.chain was found under
        self.states = [self.state]               # states[i]: after i relaxation steps
        self.found: list[int] = []               # tickets of the last successful search
        self.candidate: Candidate | None = None  # F of self.state, once built
        self.exhausted: list[np.ndarray] | None = None  # bits of the last F searched in vain
        self.log: list[RelaxationEntry] = []

    def _attempt(self, m: int, node_limit: int | None = None) -> tuple[int, str] | None:
        """Look for m tickets under the current state.

        None = found. (proof number, reason) = proven impossible. LimitHit = unknown.
        """
        request, state = self.request, self.state
        conditions = state.conditions
        check_deadline(self.deadline)
        if reason := proof_included(request, m):
            return 2, reason
        if reason := proof_counting(request, conditions, self.ctx, m):
            return 3, reason
        if reason := proof_sum(request, conditions, m):
            return 4, reason
        if self.candidate is None:
            if not self.turn.lock(self.deadline):
                raise LimitHit("time_limit_ms")
            self.candidate = self.builder.build(conditions, self.deadline)
            state.counts = self.candidate.counts
            state.feasible_count = size(self.candidate.buckets)
        candidate = self.candidate
        if not state.feasible_count:
            return 1, "no combination passes the enabled conditions"
        if self.cover:
            held = 0
            for rows in candidate.buckets:
                held |= int(np.bitwise_or.reduce(rows)) if len(rows) else 0
            if absent := from_mask(self.cover & ~held):
                return 1, f"no combination that passes holds included number {absent[0]}"
        if self.cover:  # m tickets hold at most m times the best row's share of them
            wanted = np.uint64(self.cover)
            most = max(int(np.bitwise_count(rows & wanted).max())
                       for rows in candidate.buckets if len(rows))
            if self.cover.bit_count() > m * most:
                return 3, (f"one ticket holds at most {most} of the included numbers, "
                           f"{m} tickets hold {m * most}")
        impossible = 5, "exhaustive search found no solution"
        if m == self.target and self.exhausted is not None and candidate.same_rows(self.exhausted):
            return impossible  # the step did not change F, which is already exhausted
        # fresh generator per attempt: a relaxed result equals a direct run of its conditions
        rows = state.feasible_count
        search = Search(
            on_node=lambda: self.turn.between_nodes(rows),
            m=m, disjoint=request.h4_disjoint, weights=candidate.weights,
            rng=np.random.Generator(np.random.PCG64(self.response.seed)),
            node_limit=node_limit or request.node_limit, deadline=self.deadline, nodes=self.nodes,
            cover=self.cover,
            at_least=0 if request.include_scope == "each" else len(request.include_second))
        try:
            masks = search.run(candidate.buckets)
        finally:
            self.nodes = search.nodes
            if len(search.best) > len(self.chain):  # ties keep the less relaxed state
                self.chain, self.chain_state = search.best, state
        if masks is not None:
            self.found = masks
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
        self.states.append(_State({**self.state.conditions, cid: after}, len(self.log)))
        self._enter(len(self.log))
        return True

    def _enter(self, stage: int) -> None:
        self.state = self.states[stage]
        self.candidate = None

    def _probe(self, stage: int, count: int, share: int) -> bool | None:
        """Can `stage` hold `count` tickets? None = undecided within `share` nodes."""
        budget = self.request.node_limit
        self._enter(stage)
        cap = min(budget, self.nodes + share)
        try:
            if self._attempt(count, cap) is not None:
                return False
        except LimitHit as hit:
            if hit.limit != "node_limit" or cap >= budget:
                raise                        # the request's own limit, not just the share
            return None
        self.chain, self.chain_state = self.found, self.state
        return True

    def _least_relaxed_stage(self) -> bool:
        """Move the result to the first stage that still holds len(self.chain) tickets.

        Each step only adds rows to F, so "holds that many tickets" is monotone in the
        stage. Stage 0 is tried first: locked conditions often cap the count, and then
        no relaxation was any use. Otherwise the search walks down from the stage
        known to hold them (1, 2, 4 ... steps at a time, bisecting after a miss):
        finding tickets is usually far cheaper than disproving a stage. Every stage
        first gets a small share of the nodes; undecided stages are retried with a
        larger one, up to STAGE_MAX_SLICE. Returns False when some stage stays
        undecided at that share. Raises LimitHit when time or nodes end before this
        is settled.

        Only the first probe of stage 0 (the smallest share) runs under the request's own
        limits alone; every later probe, retries of stage 0 included, also
        under REFINE_TIME_LIMIT_S. A slow machine can therefore still return relaxation
        that stage 0 could have done without, when its retry is cut by that guard.
        """
        count, high = len(self.chain), self.chain_state.steps  # `high` can hold them
        share = STAGE_NODE_SLICE
        guard = time.monotonic() + REFINE_TIME_LIMIT_S
        first = self._probe(0, count, share)
        if first:
            return True
        self.deadline = min(self.deadline, guard)
        ruled_out = 1 if first is False else 0       # stages below this cannot
        while ruled_out < high:
            low, step = ruled_out, 1
            while low < high:
                stage = max(low, high - step)
                answer = self._probe(stage, count, share)
                if answer:
                    high, step = stage, step * 2
                    continue
                low = stage + 1                      # undecided: look higher for now
                if answer is False:
                    ruled_out = low
                step = max(1, (high - low + 1) // 2)
            share *= STAGE_SLICE_GROWTH
            if ruled_out < high and share > STAGE_MAX_SLICE:
                return False
        return True

    def _refine(self) -> tuple[bool, str | None]:
        """_least_relaxed_stage under its own node shares and time guard.

        Returns (settled, request limit that was hit). Giving up on its own budget is
        not a request limit: diagnostics.limit_hit stays empty.
        """
        outer = self.deadline
        try:
            return self._least_relaxed_stage(), None
        except LimitHit as hit:
            own_cap = hit.limit == "time_limit_ms" and time.monotonic() <= outer
            return False, None if own_cap else hit.limit
        finally:
            self.deadline = outer

    def run(self) -> None:
        request = self.request
        if self.state.conditions["S07"].enabled and self.ctx.never_seen:
            self.response.diagnostics.messages.append(f"never_seen: {list(self.ctx.never_seen)}")
        # the hard constraints alone allow no ticket at all: nothing to search or relax
        if reason := (self.over[1] if not self.target else proof_included(request, self.target)):
            diag = self.response.diagnostics
            diag.proof, diag.messages = 2, [*diag.messages, reason]
            self.response.status = Status.INFEASIBLE
            return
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
        proven_above = ruled_out <= len(self.chain) + 1
        least_relaxed = True
        if 0 < len(self.chain) < self.target and self.chain_state.steps:
            least_relaxed = False
            if limit is None:
                least_relaxed, limit = self._refine()
        self._finish(failure, limit, proven_above, least_relaxed)

    def _finish(self, failure: tuple[int, str] | None, limit: str | None,
                proven_above: bool, least_relaxed: bool) -> None:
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
        if not least_relaxed:
            causes.append(EARLIER_STAGE_UNCHECKED)
            diag.messages.append(EARLIER_STAGE_UNCHECKED)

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
    wanted = np.array(request.include_second, dtype=np.int64)
    if request.include_second or request.exclude_second:
        seconds = _chosen_seconds(request, len(mains), rng, wanted)
    elif request.h6_second_disjoint:
        seconds = rng.permutation(pool)[:len(mains)] + 1
    else:
        seconds = rng.integers(1, pool + 1, size=len(mains))
    return [Ticket(a, int(b)) for a, b in zip(mains, seconds)]


def _chosen_seconds(request: Request, count: int, rng: np.random.Generator,
                    wanted: np.ndarray) -> np.ndarray:
    """Second-zone numbers honouring include_second / exclude_second (capacity checked)."""
    if request.include_scope == "each" and len(wanted):
        return np.repeat(wanted[:1], count)
    allowed = np.setdiff1d(np.arange(1, request.game.second_n + 1), request.exclude_second)
    if request.h6_second_disjoint:
        others = rng.permutation(np.setdiff1d(allowed, wanted))[:count - len(wanted)]
    else:
        others = rng.choice(allowed, size=count - len(wanted))
    return rng.permutation(np.concatenate([wanted, others]))
