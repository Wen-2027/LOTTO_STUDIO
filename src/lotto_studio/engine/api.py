"""Entry point: validate, prove or search, relax, verify (SPEC 5)."""
from __future__ import annotations

import secrets
import threading
import time
from math import comb
from typing import Any, Mapping, Sequence

import numpy as np

from ..domain.conditions import Condition
from ..domain.games import PICK
from ..domain.models import (PassCounts, RelaxationEntry, Request, RequestError, Response,
                             Status, Ticket, history_hash, parse_request)
from .combos import from_mask
from .context import Context, build_context, data_gaps
from .proofs import proof_capacity, proof_counting, proof_sum
from .relax import DEFAULT_RELAX_SEQUENCE, RelaxRule, relaxation_steps
from .sampler import LimitHit, Search, build_candidates, check_deadline, iter_filtered, size
from .verify import verify_tickets

RNG_VERSION = f"numpy-{np.__version__}/PCG64/engine-2"
_PARSE_ERRORS = (RequestError, ValueError, TypeError, OverflowError, RecursionError)
# One generation at a time per process keeps memory bounded (690 MB cloud floor).
_MEMORY_LOCK = threading.Lock()
# Counting keeps no candidates (tens of MB), so it must not block generation;
# its own lock still allows only one count at a time.
_COUNT_LOCK = threading.Lock()


def _parse_reason(exc: Exception) -> str:
    return str(exc) if isinstance(exc, RequestError) else f"malformed: {type(exc).__name__}"


def generate(payload: Mapping[str, Any],
             relax_sequence: Sequence[RelaxRule] = DEFAULT_RELAX_SEQUENCE) -> Response:
    """Produce tickets for a SPEC 5.1 request. Never raises on bad input."""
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
    )
    if reason := proof_capacity(request):  # proof 2: never relaxed
        response.status = Status.INFEASIBLE
        response.diagnostics.proof = 2
        response.diagnostics.messages.append(reason)
        return response
    if gaps := data_gaps(request):
        response.status = Status.DATA_UNAVAILABLE
        response.diagnostics.messages += gaps
        return response

    # one deadline for the whole request, including the wait for the lock
    deadline = time.monotonic() + request.time_limit_ms / 1000
    if not _MEMORY_LOCK.acquire(timeout=request.time_limit_ms / 1000):
        response.diagnostics.limit_hit = "time_limit_ms"
        response.diagnostics.messages.append("engine busy with another request")
        return response
    try:
        _solve_with_relaxation(request, response, relax_sequence, deadline)
    except MemoryError:
        response.status, response.tickets = Status.UNKNOWN, []
        response.diagnostics.messages.append("out of memory")
    finally:
        _MEMORY_LOCK.release()
    return response


def count_passes(payload: Mapping[str, Any]) -> PassCounts:
    """Exact pass counts for a generate() payload. Never raises on bad input.

    Exhaustive (no sampling) and deterministic. Counts use the conditions as
    given: m, mode, seed, H4 / H6 and relaxation play no part. S01 only
    re-weights, so it is not counted and needs no previous draw here.
    """
    try:
        request = parse_request(payload)
    except _PARSE_ERRORS as exc:
        return PassCounts(Status.INVALID_REQUEST, messages=[_parse_reason(exc)])
    if gaps := [g for g in data_gaps(request) if not g.startswith("S01:")]:
        return PassCounts(Status.DATA_UNAVAILABLE, messages=gaps)

    deadline = time.monotonic() + request.time_limit_ms / 1000
    if not _COUNT_LOCK.acquire(timeout=request.time_limit_ms / 1000):
        return PassCounts(Status.UNKNOWN, messages=["another count is running"])
    try:
        ctx = build_context(request)
        counts: dict[str, int] = {}
        joint = sum(int(np.count_nonzero(keep)) for _, keep in
                    iter_filtered(request.conditions, ctx, deadline, counts))
    except LimitHit as hit:
        return PassCounts(Status.UNKNOWN, messages=[f"stopped by {hit.limit}"])
    except MemoryError:
        return PassCounts(Status.UNKNOWN, messages=["out of memory"])
    finally:
        _COUNT_LOCK.release()
    return PassCounts(None, comb(request.game.n, PICK), counts, joint)


def _solve_with_relaxation(request: Request, response: Response,
                           relax_sequence: Sequence[RelaxRule], deadline: float) -> None:
    ctx = build_context(request)
    if request.conditions["S07"].enabled and ctx.never_seen:
        response.diagnostics.messages.append(f"never_seen: {list(ctx.never_seen)}")
    notes = list(response.diagnostics.messages)
    steps = (relaxation_steps(request.game, request.conditions, relax_sequence)
             if request.mode == "auto_relax" else iter(()))
    conditions = dict(request.conditions)
    while True:
        response.applied_conditions = dict(conditions)
        _solve(request, conditions, ctx, deadline, response, notes)
        if response.status is not Status.INFEASIBLE:
            return
        step = next(steps, None)
        if step is None:
            return
        cid, before, after = step
        conditions[cid] = after
        action = "disabled" if not after.enabled else "widened"
        response.relaxation_log.append(RelaxationEntry(
            cid, before.to_dict(), after.to_dict(),
            f"{action}: infeasible by proof {response.diagnostics.proof} "
            f"({response.diagnostics.messages[-1]})"))


def _solve(request: Request, conditions: Mapping[str, Condition], ctx: Context,
           deadline: float, response: Response, notes: list[str]) -> None:
    """One attempt with fixed conditions; fills status, tickets and diagnostics."""
    diag = response.diagnostics
    diag.feasible_count, diag.pass_count_by_condition = None, {}
    diag.proof, diag.limit_hit, diag.nodes, diag.messages = None, None, 0, list(notes)

    def infeasible(proof: int, message: str) -> None:
        response.status, diag.proof = Status.INFEASIBLE, proof
        diag.messages.append(message)

    search: Search | None = None
    try:
        check_deadline(deadline)
        if reason := proof_counting(request, conditions, ctx):
            return infeasible(3, reason)
        if reason := proof_sum(request, conditions):
            return infeasible(4, reason)
        full, diag.pass_count_by_condition = build_candidates(conditions, ctx, deadline)
        diag.feasible_count = size(full)
        if not diag.feasible_count:
            return infeasible(1, "no combination passes the enabled conditions")
        s01 = conditions["S01"]
        # fresh generator per attempt: a relaxed result equals a direct run of its conditions
        rng = np.random.Generator(np.random.PCG64(response.seed))
        search = Search(
            m=request.m, disjoint=request.h4_disjoint,
            factor=1.0 + float(s01.params["beta"]) if s01.enabled else 1.0,
            rng=rng, node_limit=request.node_limit, deadline=deadline)
        masks = search.run(full)
        diag.nodes = search.nodes
        if masks is None:
            return infeasible(5, "exhaustive search found no solution")
    except LimitHit as hit:
        response.status, diag.limit_hit = Status.UNKNOWN, hit.limit
        diag.nodes = search.nodes if search else 0
        diag.messages.append(f"stopped by {hit.limit}; infeasibility not proven")
        return

    tickets = _attach_second(request, [from_mask(x) for x in masks], rng)
    violations = verify_tickets(request, tickets, conditions)
    if violations:  # defensive: never release tickets that fail the independent check
        response.status = Status.UNKNOWN
        diag.messages += ["verification failed", *violations]
        return
    response.status, response.tickets = Status.FEASIBLE, tickets


def _attach_second(request: Request, mains: list[tuple[int, ...]],
                   rng: np.random.Generator) -> list[Ticket]:
    pool = request.game.second_n
    if not pool:
        return [Ticket(a, None) for a in mains]
    if request.h6_second_disjoint:
        seconds = rng.permutation(pool)[:len(mains)] + 1
    else:
        seconds = rng.integers(1, pool + 1, size=len(mains))
    return [Ticket(a, int(b)) for a, b in zip(mains, seconds)]
