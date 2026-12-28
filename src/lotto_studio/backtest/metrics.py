"""Descriptive figures of the exclusion rules (T-83; ARCHITECTURE 6.7).

Nothing here switches a rule on or changes a selection.

Hit chance. With k numbers left out and h of them drawn, U = n - k numbers are allowed and
6 - h drawn numbers are among them, so a ticket taken at random from the allowed ones has
    P(hits >= r | k, h) = sum_{x>=r} C(6-h, x) C(U-6+h, 6-x) / C(U, 6)
In a fair game the mean over h is sum_{x>=r} C(6,x) C(n-6,6-x) / C(n,6) for every k: swap
the two averages and it is one fixed ticket against a random draw. So the figure differs
from that baseline only as far as the left-out numbers really came up less or more often.

Detectable effect (6.5). If the odds ratio really is theta, the branch of that theta alone
must reach len(THETAS) * c. Its log is a sum of independent terms given the k of every
period, with mean and variance summed from q_theta(h | k) = P0(h | k) L(h); the normal
approximation says it reaches the line with probability >= 80% when
    sum mean - 0.8416 * sqrt(sum variance) >= log(3c).
It matches the exact table of ARCHITECTURE 6.3 within a few percent.

The same for a filter condition (6.6). L = phi^y / (1 - pi + phi pi) with y = 1 when the draw
passes, and if the odds really are phi then y is 1 with rho = phi pi / (1 - pi + phi pi). So
per period  mean = rho log(phi) - log(1 - pi + phi pi),  variance = rho (1-rho) log(phi)^2,
summed over the periods as above, with len(PHIS) * c as the line.

Cost: O(n * 6 * 6) for a table, O(T) per rule; relaxation is O(T * R^2 * n).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from math import comb
from typing import Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from .combine import combine
from .condition_ratio import PHIS
from .exclusion import REGISTERED_AT, THETAS, Rule, log_ratios

POWER_Z = 0.8416212335729143  # 80% of a standard normal lies above -z


@dataclass(frozen=True)
class Metrics:
    mistaken: float | None  # sum h / sum k;   fair game: 6/n
    hit: float | None       # mean chance above, over triggered periods that leave a ticket
    room: float | None      # share of triggered periods with room for m disjoint tickets


def _at_least(at_least: int) -> None:
    if type(at_least) is not int or not 0 <= at_least <= PICK:
        raise ValueError(f"at_least must be 0 to {PICK}")


def hit_baseline(game: str, at_least: int = 3) -> float:
    """One ticket, one draw, nothing excluded."""
    _at_least(at_least)
    n = GAMES[game].n
    return sum(comb(PICK, x) * comb(n - PICK, PICK - x)
               for x in range(at_least, PICK + 1)) / comb(n, PICK)


@lru_cache(maxsize=32)
def hit_table(game: str, at_least: int = 3) -> np.ndarray:
    """[k][h] -> the chance above; nan where it cannot happen or no ticket is left."""
    _at_least(at_least)
    n = GAMES[game].n
    table = np.full((n + 1, PICK + 1), np.nan)
    for k in range(n - PICK + 1):
        pool = n - k
        for h in range(min(k, PICK) + 1):
            drawn = PICK - h
            table[k, h] = sum(comb(drawn, x) * comb(pool - drawn, PICK - x)
                              for x in range(at_least, drawn + 1)) / comb(pool, PICK)
    table.setflags(write=False)
    return table


def measure(game: str, h: np.ndarray, k: np.ndarray, m: int = 1, at_least: int = 3) -> Metrics:
    """Figures of one rule from its (h, k) per period (exclusion.outcome)."""
    if type(m) is not int or m < 1:
        raise ValueError("m must be a positive whole number")
    n = GAMES[game].n
    h, k = np.asarray(h), np.asarray(k)
    if (h.shape != k.shape or h.ndim != 1
            or not all(np.issubdtype(a.dtype, np.integer) for a in (h, k))
            or ((h < 0) | (h > np.minimum(k, PICK)) | (k > n) | (PICK - h > n - k)).any()):
        raise ValueError("h and k must be the counts of each period")
    used = k > 0
    if not used.any():
        return Metrics(None, None, None)
    chances = hit_table(game, at_least)[k[used], h[used]]
    chances = chances[~np.isnan(chances)]
    return Metrics(float(h.sum()) / float(k.sum()),
                   math.fsum(chances.tolist()) / len(chances) if len(chances) else None,
                   float((n - k[used] >= PICK * m).mean()))


def detectable(game: str, k: np.ndarray, threshold: float = REGISTERED_AT) -> float | None:
    """The weakest of THETAS that these periods would show with 80% probability, or None."""
    n = GAMES[game].n
    k = np.asarray(k)
    if k.ndim != 1 or not np.issubdtype(k.dtype, np.integer) or ((k < 0) | (k > n)).any():
        raise ValueError("k must be the count of excluded numbers of each period")
    fair = np.array([[comb(x, h) * comb(n - x, PICK - h) / comb(n, PICK)
                      for h in range(PICK + 1)] for x in range(n + 1)])
    for theta in sorted(THETAS, reverse=True):
        ratios = log_ratios(game, theta)
        weight = fair * np.exp(ratios)
        mean = (weight * ratios).sum(axis=1)
        variance = (weight * ratios ** 2).sum(axis=1) - mean ** 2
        spread = math.sqrt(max(float(variance[k].sum()), 0.0))
        if float(mean[k].sum()) - POWER_Z * spread >= math.log(len(THETAS) * threshold):
            return theta
    return None


def detectable_ratio(shares: np.ndarray, threshold: float = REGISTERED_AT) -> float | None:
    """The smallest of PHIS that these periods would show with 80% probability, or None.
    `shares` is pi of each period; a period with 0, 1 or nan says nothing."""
    pi = np.asarray(shares, dtype=float)
    if pi.ndim != 1 or ((pi < 0) | (pi > 1)).any():
        raise ValueError("shares must be the pass probability of each period")
    pi = pi[(pi > 0) & (pi < 1)]
    for phi in sorted(PHIS):
        scale = 1 + (phi - 1) * pi
        rho = phi * pi / scale
        mean = rho * math.log(phi) - np.log(scale)
        variance = rho * (1 - rho) * math.log(phi) ** 2
        spread = math.sqrt(float(variance.sum()))
        if float(mean.sum()) - POWER_Z * spread >= math.log(len(PHIS) * threshold):
            return phi
    return None


def dropped_by_period(game: str, m: int, rules: Sequence[Rule], masks: np.ndarray) -> np.ndarray:
    """[rule, period] -> the rule left something out and had to give way when all applied.
    `masks` is [rule, period, number - 1]; each period is decided by itself."""
    out = np.zeros(masks.shape[:2], dtype=bool)
    for t in range(masks.shape[1]):
        sets = [(rule, (np.flatnonzero(masks[i, t]) + 1).tolist()) for i, rule in enumerate(rules)]
        relaxed = set(combine(game, m, sets).relaxed)
        out[:, t] = [bool(values) and rule in relaxed for rule, values in sets]
    return out


def relaxation_shares(rules: Sequence[Rule], masks: np.ndarray, dropped: np.ndarray
                      ) -> tuple[dict[Rule, float | None], float | None]:
    """Per rule the share of its triggered periods it gave way; and of all periods, any."""
    triggered = masks.any(axis=2).sum(axis=1)
    shares = {rule: float(dropped[i].sum() / triggered[i]) if triggered[i] else None
              for i, rule in enumerate(rules)}
    periods = masks.shape[1]
    return shares, float(dropped.any(axis=0).sum() / periods) if periods else None


def relaxation(game: str, m: int, masks: Sequence[tuple[Rule, np.ndarray]]
               ) -> tuple[dict[Rule, float | None], float | None]:
    """All rules applied together: per rule, the share of its triggered periods in which it
    had to be dropped; and the share of all periods in which any rule was."""
    if len({len(mask) for _, mask in masks}) > 1:
        raise ValueError("the masks must cover the same periods")
    if not masks:
        return {}, None
    rules = [rule for rule, _ in masks]
    stack = np.stack([mask for _, mask in masks])
    return relaxation_shares(rules, stack, dropped_by_period(game, m, rules, stack))
