"""Walk-forward back-test: no look-ahead, reproducible, matches chance. Abstract input only."""
from __future__ import annotations

import json
import random
import unittest
from math import comb
from types import SimpleNamespace
from unittest import mock

import numpy as np

from test_engine_support import abstract_random_history, only

from lotto_studio.backtest import (EngineStrategy, binomial_two_sided, cell_pmf, compare,
                                   period_seed, random_strategy, report, simulate,
                                   tier_probabilities, union_hit_moments, walk_forward)
from lotto_studio.domain import Draw, Status, Ticket, parse_request
from lotto_studio.domain.prizes import TABLES, prize_table
from lotto_studio.engine import api

# tier tables borrowed for abstract periods, so that no real-looking period is needed
LATEST = {game: [t for t in TABLES if t.game == game][-1] for game in ("L", "P")}


def use_latest(game: str, period: str):
    return LATEST[game]


def segment(game: str, count: int, seed: int = 1) -> tuple[Draw, ...]:
    """Seeded pseudo-random abstract draws with an extra number; never draw records."""
    n = {"L": 49, "P": 38}[game]
    rng = random.Random(seed + 100)
    rows = abstract_random_history(count, n, seed)
    for row in rows:
        row["extra"] = (rng.choice([x for x in range(1, 50) if x not in row["main"]])
                        if game == "L" else rng.randint(1, 8))
    return parse_request({"game": game, "m": 1, "history": rows}).history


def engine_settings(**extra: dict) -> dict:
    # conditions that read the past, so that a leak would show
    return {"game": "P", "m": 3, "seed": 11, "node_limit": 20_000, "time_limit_ms": 120_000,
            "conditions": only(S01={}, S07={"theta": 3, "range": [0, 3]},
                               S14={"range": [0, 1]}), **extra}


def tickets_by_period(result) -> list:
    return [(p.period, p.tickets) for p in result.periods]


class LeakageTest(unittest.TestCase):
    def test_strategy_sees_only_earlier_draws(self) -> None:
        history = segment("L", 30)
        seen = []

        def spy(past, period):
            seen.append((past, period))
            return [Ticket((1, 2, 3, 4, 5, 6), None)]

        walk_forward("L", history, spy, warmup=10)
        for t, (past, period) in enumerate(seen, 10):
            self.assertEqual((past, period), (history[:t], history[t].period))

    def test_removing_later_draws_changes_nothing_earlier(self) -> None:
        history = segment("P", 66)
        full = walk_forward("P", history, EngineStrategy(engine_settings()), warmup=60)
        cut = walk_forward("P", history[:63], EngineStrategy(engine_settings()), warmup=60)
        self.assertEqual(tickets_by_period(full)[:3], tickets_by_period(cut))
        self.assertGreater(len({p.tickets for p in full.periods}), 1)

    def test_the_judged_draw_does_not_change_its_own_tickets(self) -> None:
        history = segment("P", 62)
        other = segment("P", 62, seed=2)[61]
        changed = history[:61] + (Draw(history[61].period, history[61].date, other.main, 1),)
        a, b = (walk_forward("P", h, EngineStrategy(engine_settings()), warmup=61)
                for h in (history, changed))
        self.assertEqual(tickets_by_period(a), tickets_by_period(b))


class ReproducibilityTest(unittest.TestCase):
    def test_same_inputs_same_results(self) -> None:
        history = segment("P", 63)
        runs = []
        for _ in range(2):
            strategy = EngineStrategy(engine_settings())
            result = walk_forward("P", history, strategy, warmup=60, resolve=use_latest)
            sim = simulate(result, seed=5)
            runs.append(report(result, sim, compare(result, sim), strategy.settings))
            self.assertEqual(strategy.statuses, {"FEASIBLE": 3})
            self.assertEqual(strategy.time_limited, [])
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[0]["judged_periods"], 3)
        json.dumps(runs[0])
        self.assertNotEqual(period_seed(11, "ABSTRACT-1"), period_seed(11, "ABSTRACT-2"))

    def test_bitmaps_kept_between_periods_change_no_ticket(self) -> None:
        history = segment("P", 64)
        settings = engine_settings(conditions=only(
            S01={}, S02={}, S03={"range": [110, 120]}, S08={}, S14={"range": [0, 1]}))
        kept = EngineStrategy(settings)
        result = walk_forward("P", history, kept, warmup=60)
        fresh = walk_forward("P", history, lambda past, period:
                             EngineStrategy(settings)(past, period), warmup=60)
        self.assertEqual(tickets_by_period(result), tickets_by_period(fresh))
        self.assertLessEqual({"S02", "S03", "S08"}, {key[1] for key in kept._bitmaps})
        self.assertNotIn("S14", {key[1] for key in kept._bitmaps})

    def test_report_lists_the_time_limited_periods_of_that_run_only(self) -> None:
        history = segment("P", 6)
        strategy = EngineStrategy(engine_settings())

        def run(chosen, warmup: int, limits: dict[int, str], unchecked: tuple = ()) -> dict:
            # stand-in engine: the wall clock cannot be made to stop chosen periods
            responses = [SimpleNamespace(
                status=Status.PARTIAL, tickets=[Ticket((1, 2, 3, 4, 5, 6), 1)],
                diagnostics=SimpleNamespace(
                    limit_hit=limits.get(t),
                    messages=[api.EARLIER_STAGE_UNCHECKED] if t in unchecked else []))
                for t in range(warmup, len(history))]
            with mock.patch("lotto_studio.backtest.walk.generate", side_effect=responses):
                result = walk_forward("P", history, chosen, warmup=warmup)
            sim = simulate(result)
            out = report(result, sim, compare(result, sim), {})
            return {key: value for key, value in out.items() if "_limited_" in key}

        def listed(*at: int, refine: tuple = ()) -> dict:
            return {"time_limited_periods": len(at),
                    "time_limited_period_ids": [history[t].period for t in at],
                    "refine_limited_periods": len(refine),
                    "refine_limited_period_ids": [history[t].period for t in refine]}

        limits = {2: "time_limit_ms", 3: "node_limit", 4: "time_limit_ms"}
        self.assertEqual(run(strategy, 1, limits), listed(2, 4))
        self.assertEqual(run(strategy, 3, {5: "time_limit_ms"}), listed(5))    # same object again
        self.assertEqual(run(strategy, 1, {}), listed())
        self.assertEqual(run(random_strategy("P", 1, 1), 1, {}), listed())
        # an unconfirmed stage counts as the refinement cap only when no request limit was hit
        self.assertEqual(run(strategy, 1, limits, unchecked=(1, 2, 3, 5)),
                         listed(2, 4, refine=(1, 5)))
        self.assertEqual(run(strategy, 1, {}), listed())

    def test_the_engine_refinement_cap_lists_the_period(self) -> None:
        # at most 3 disjoint tickets fit S05, so every period relaxes and then refines
        conditions = only(S05={"big": [6]}, S11={"range": [29, 32]}, S02={"range": [0, 6]},
                          S03={"range": [21, 213]})
        conditions["S05"]["locked"] = True
        settings = {"game": "P", "m": 6, "seed": 1, "conditions": conditions,
                    "time_limit_ms": 120_000}
        history = segment("P", 3)

        def listed() -> tuple[list[str], list[str]]:
            result = walk_forward("P", history, EngineStrategy(settings), warmup=1)
            return result.refine_limited_periods, result.time_limited_periods

        with mock.patch.object(api, "REFINE_TIME_LIMIT_S", 0.0):
            self.assertEqual(listed(), ([d.period for d in history[1:]], []))
        self.assertEqual(listed(), ([], []))

    def test_settings_that_would_leak_or_drift_are_refused(self) -> None:
        for settings in ({"game": "P", "m": 1}, engine_settings(history=[]),
                         engine_settings(previous_draw={"main": [1, 2, 3, 4, 5, 6]})):
            with self.assertRaises(ValueError):
                EngineStrategy(settings)
        with self.assertRaises(ValueError):
            walk_forward("P", segment("P", 3), EngineStrategy(engine_settings(m=0)), warmup=1)


class GradingTest(unittest.TestCase):
    def test_hits_extra_and_tiers(self) -> None:
        history = segment("L", 2)
        target = history[1]
        outside = [x for x in range(1, 50) if x not in target.main and x != target.extra]
        five_plus_special = Ticket(tuple(sorted((*target.main[:5], target.extra))), None)
        two_plus_special = Ticket(tuple(sorted((*target.main[:2], target.extra, *outside[:3]))), None)
        three = Ticket(tuple(sorted((*target.main[:3], *outside[3:6]))), None)
        picks = [five_plus_special, two_plus_special, three]
        result = walk_forward("L", history, lambda *_: picks, warmup=1, resolve=use_latest)
        period = result.periods[0]
        self.assertEqual((period.hits, period.extra_hits), ((5, 2, 3), (True, True, False)))
        self.assertEqual(period.ranks, (2, 7, 8))
        self.assertEqual(result.hit_counts(), [0, 0, 1, 1, 0, 1, 0])
        counts = result.tier_counts()
        self.assertEqual([counts[LATEST["L"].first_period, name] for name in ("貳獎", "柒獎", "普獎")], [1, 1, 1])

    def test_unverified_rules_give_hit_counts_only(self) -> None:
        history = segment("P", 4)
        result = walk_forward("P", history, random_strategy("P", 2, 1), warmup=1)
        self.assertEqual(result.unverified_periods, [d.period for d in history[1:]])
        self.assertEqual(result.tier_counts(), {})
        self.assertTrue(all(p.ranks is None and p.extra_hits is not None for p in result.periods))
        self.assertIs(prize_table("P", history[1].period), None)

    def test_each_period_uses_its_own_table_and_every_tier_is_counted_as_a_test(self) -> None:
        # abstract draws under period ids that only select a rule table
        for game, ids in (("L", ("112000115", "112000116", "112000117", "113000001", "115000050")),
                          ("P", ("112000103", "112000104", "112000105", "113000001", "115000050"))):
            with self.subTest(game=game):
                history = tuple(Draw(period, d.date, d.main, d.extra)
                                for period, d in zip(ids, segment(game, 5)))
                result = walk_forward(game, history, random_strategy(game, 1, 1), warmup=1)
                self.assertEqual([p.table and p.table.first_period for p in result.periods],
                                 [prize_table(game, ids[1]).first_period, None,
                                  "113000001", "113000001"])
                self.assertEqual(result.unverified_periods, [ids[2]])
                old, new = prize_table(game, ids[1]), prize_table(game, ids[3])
                sim = simulate(result)
                checks = compare(result, sim)
                self.assertEqual(len(checks), 2 + len(old.tiers) + len(new.tiers))
                self.assertEqual(report(result, sim, checks, {})["tests_counted"], len(checks))
                expected = {c.name: c.expected for c in checks}
                for name, chance in tier_probabilities(game, new).items():
                    self.assertAlmostEqual(expected[f"{name} (table from 113000001)"], 2 * chance)

    def test_a_missing_extra_is_left_out(self) -> None:
        history = parse_request({"game": "L", "m": 1,
                                 "history": abstract_random_history(5, 49)}).history
        result = walk_forward("L", history, random_strategy("L", 2, 1), warmup=1, resolve=use_latest)
        self.assertEqual(len(result.missing_extra_periods), 4)
        self.assertEqual((result.tier_counts(), result.total_extra_hits), ({}, 0))
        self.assertEqual([c.name for c in compare(result, simulate(result))], ["first-zone hits"])

    def test_illegal_input_is_refused(self) -> None:
        history = segment("L", 3)
        ticket = Ticket((1, 2, 3, 4, 5, 6), None)
        for strategy in (lambda *_: [ticket, ticket], lambda *_: [Ticket((1, 2, 3, 4, 5, 60), None)],
                         lambda *_: [Ticket(ticket.main, 3)]):
            with self.assertRaises(ValueError):
                walk_forward("L", history, strategy, warmup=1)
        with self.assertRaises(ValueError):
            walk_forward("L", history[::-1], lambda *_: [ticket], warmup=1)
        with self.assertRaises(ValueError):
            walk_forward("L", history, lambda *_: [ticket], warmup=3)


class ChanceTest(unittest.TestCase):
    def test_probabilities_match_the_combination_counts(self) -> None:
        for game in ("L", "P"):
            self.assertAlmostEqual(cell_pmf(game).sum(), 1.0)
        l, p = tier_probabilities("L", LATEST["L"]), tier_probabilities("P", LATEST["P"])
        self.assertAlmostEqual(l["柒獎"] * comb(49, 6), 172_200)
        self.assertAlmostEqual(l["普獎"] * comb(49, 6), 229_600)
        self.assertAlmostEqual(p["普獎"] * comb(38, 6) * 8, 1_208_256)

    def test_binomial_p_value(self) -> None:
        pmf = [comb(10, k) * 0.2 ** k * 0.8 ** (10 - k) for k in range(11)]
        for k in (0, 2, 6, 10):
            expected = min(1.0, sum(x for x in pmf if x <= pmf[k] * (1 + 1e-7)))
            self.assertAlmostEqual(binomial_two_sided(k, 10, 0.2), expected)

    def test_random_strategy_falls_inside_the_simulated_range(self) -> None:
        for game, m in (("L", 8), ("P", 6)):
            result = walk_forward(game, segment(game, 400), random_strategy(game, m, 3),
                                  warmup=1, resolve=use_latest)
            sim = simulate(result, seed=7)
            low, high = np.quantile(sim.total_hits, [0.0005, 0.9995])  # two-sided 99.9%
            self.assertTrue(low <= result.total_hits <= high, (result.total_hits, low, high))
            mean, variance = union_hit_moments(game, [6 * m] * len(result.periods))
            self.assertAlmostEqual(sim.total_hits.mean(), mean, delta=4 * (variance / 1000) ** 0.5)
            self.assertAlmostEqual(sim.total_hits.var() / variance, 1.0, delta=0.2)
            tickets = m * len(result.periods)
            for name, probability in tier_probabilities(game, LATEST[game]).items():
                samples = sim.tiers[LATEST[game].first_period, name]
                spread = max(samples.std(), 0.05)
                self.assertAlmostEqual(samples.mean(), tickets * probability,
                                       delta=5 * spread / 1000 ** 0.5 + 0.05, msg=name)
            expected_extra = len(result.periods) * m * (6 / 49 if game == "L" else 1 / 8)
            self.assertAlmostEqual(sim.extra_hits.mean(), expected_extra, delta=expected_extra * 0.02)
            self.assertFalse(any(c.significant for c in compare(result, sim)))

    def test_one_ticket_uses_the_binomial_test_and_more_tests_lower_the_level(self) -> None:
        history = segment("L", 60)
        winner = walk_forward("L", history, lambda past, period: [
            Ticket(next(d for d in history if d.period == period).main, None)],
            warmup=10, resolve=use_latest)          # a strategy that cheats must stand out
        sim = simulate(winner)
        checks = {c.name: c for c in compare(winner, sim)}
        top = checks[f"頭獎 (table from {LATEST['L'].first_period})"]
        self.assertEqual((top.method, top.observed, top.significant), ("binomial", 50, True))
        self.assertTrue(checks["first-zone hits"].significant)
        self.assertFalse(any(c.significant for c in compare(winner, sim, configurations=10**300)
                             if c.method == "simulation"))

    def test_tickets_without_h4(self) -> None:
        result = walk_forward("L", segment("L", 101), random_strategy("L", 20, 1, h4_disjoint=False),
                              warmup=1, resolve=use_latest)
        with self.assertRaises(ValueError):
            simulate(result)
        sim = simulate(result, h4_disjoint=False)
        self.assertAlmostEqual(sim.total_hits.mean(), 100 * 20 * 36 / 49, delta=10)
        with self.assertRaises(ValueError):
            simulate(result, runs=999, h4_disjoint=False)


    def test_repeated_second_numbers_need_h6_off(self) -> None:
        result = walk_forward("P", segment("P", 6), lambda past, period: [
            Ticket((1, 2, 3, 4, 5, 6), 3), Ticket((7, 8, 9, 10, 11, 12), 3)],
            warmup=1, resolve=use_latest)
        with self.assertRaises(ValueError):
            simulate(result)
        self.assertEqual(simulate(result, h6_second_disjoint=False).runs, 1000)


if __name__ == "__main__":
    unittest.main()
