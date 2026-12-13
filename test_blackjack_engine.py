import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from blackjack_engine import (  # noqa: E402
    ALL_ROWS, UPCARDS, Rules, SimConfig, basic_strategy_table,
    default_count_tags, hand_total, pair_code, row_for_hand,
    run_simulation, true_count_bucket,
)


class BlackjackEngineTests(unittest.TestCase):
    def test_soft_hand_uses_remaining_ace_as_eleven(self):
        self.assertEqual(hand_total(["A", "A"]), (12, True))
        self.assertEqual(hand_total(["A", "9", "5"]), (15, False))
        self.assertEqual(hand_total(["A", "6"]), (17, True))

    def test_ten_value_pairs_share_pair_row(self):
        self.assertEqual(pair_code("K"), "10")
        self.assertEqual(row_for_hand(["J", "Q"], can_split=True), "P10")
        self.assertEqual(row_for_hand(["8", "8"], can_split=True), "P8")

    def test_true_count_bucket_truncates_toward_zero_and_clamps(self):
        self.assertEqual(true_count_bucket(2.9), 2)
        self.assertEqual(true_count_bucket(-2.9), -2)
        self.assertEqual(true_count_bucket(18.0), 10)
        self.assertEqual(true_count_bucket(-18.0), -10)

    def test_hi_lo_default(self):
        tags = default_count_tags()
        self.assertEqual(tags["2"], 1)
        self.assertEqual(tags["6"], 1)
        self.assertEqual(tags["7"], 0)
        self.assertEqual(tags["9"], 0)
        self.assertEqual(tags["10"], -1)
        self.assertEqual(tags["A"], -1)
        self.assertEqual(sum(tags[r] for r in ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")), 0)

    def test_strategy_chart_is_complete(self):
        chart = basic_strategy_table()
        self.assertEqual(set(chart), set(ALL_ROWS))
        for row in ALL_ROWS:
            self.assertEqual(set(chart[row]), set(UPCARDS))

    def test_simulation_reproducible_and_accounting_consistent(self):
        rules = Rules(rounds_per_hour=100)
        chart = basic_strategy_table(rules.h17, rules.das, rules.double_rule, rules.surrender, rules.decks)
        charts = {tc: {r: dict(v) for r, v in chart.items()} for tc in range(-10, 11)}
        cfg = SimConfig(
            rounds=1500,
            unit_bet=10,
            bet_spread={tc: 1.0 for tc in range(-10, 11)},
            count_tags=default_count_tags(),
            strategy=charts,
            seed=2468,
        )
        first = run_simulation(rules, cfg)
        second = run_simulation(rules, cfg)
        self.assertEqual(first["total_profit"], second["total_profit"])
        self.assertEqual(first["rounds"], 1500)
        self.assertEqual(sum(first["rounds_by_tc"].values()), 1500)
        self.assertAlmostEqual(first["ev_per_hour"], first["ev_per_round"] * 100)
        self.assertGreater(first["total_wagered"], 0)


if __name__ == "__main__":
    unittest.main()
