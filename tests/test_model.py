import math
import unittest

from unwind import model


class ModelTests(unittest.TestCase):
    def test_exit_loss_zero_fee_matches_cpmm(self):
        # Selling $10k into $90k depth: receive 10k*90k/100k = $9k, so 10% lost.
        self.assertAlmostEqual(model.exit_loss(10_000, 90_000, 0), 0.10)

    def test_exit_loss_with_fee(self):
        v = 10_000 * (1 - 0.003)
        expected = 1 - (v * 90_000 / (90_000 + v)) / 10_000
        self.assertAlmostEqual(model.exit_loss(10_000, 90_000, 0.3), expected)
        self.assertGreater(model.exit_loss(10_000, 90_000, 0.3), 0.10)

    def test_exit_loss_edges(self):
        self.assertEqual(model.exit_loss(0, 1000, 0.3), 0.0)
        self.assertEqual(model.exit_loss(100, 0, 0.3), 1.0)

    def test_max_size_inverts_impact(self):
        for depth in (1e4, 5e5, 3e7):
            for p in (0.01, 0.02, 0.05):
                size = model.max_size_for_impact(depth, p)
                self.assertAlmostEqual(model.exit_loss(size, depth, 0), p, places=12)

    def test_split_equals_proportional_routing(self):
        pools = [{"depth_usd": 60_000, "fee_pct": 0.0}, {"depth_usd": 40_000, "fee_pct": 0.0}]
        depth, fee = model.split_depth_and_fee(pools, 5)
        v = 20_000
        received = sum((v * p["depth_usd"] / depth) * p["depth_usd"] / (p["depth_usd"] + v * p["depth_usd"] / depth) for p in pools)
        self.assertAlmostEqual(model.exit_loss(v, depth, fee), 1 - received / v)

    def test_vol_and_drawdown(self):
        closes = [100, 110, 99, 108.9, 98.01, 107.811]
        rets = model.log_returns(closes)
        self.assertEqual(len(rets), 5)
        m = sum(rets) / 5
        self.assertAlmostEqual(model.stdev(rets), math.sqrt(sum((r - m) ** 2 for r in rets) / 4))
        self.assertAlmostEqual(model.max_drawdown([100, 120, 90, 130, 65]), 0.5)
        self.assertAlmostEqual(model.worst_day([100, 50, 75]), -0.5)

    def test_analyze_flags(self):
        pools = [{"depth_usd": 50_000, "fee_pct": 0.25, "volume_24h_usd": 20_000},
                 {"depth_usd": 2_000, "fee_pct": 0.25, "volume_24h_usd": 100}]
        closes = [1, 1.2, 0.9, 1.15, 0.85, 1.1, 0.8]
        out = model.analyze(10_000, pools, closes, router_loss=0.30, deepest_age_days=2, router_impact=0.05)
        codes = {f["code"] for f in out["flags"]}
        self.assertEqual(codes, {"thin", "concentrated", "young_pool", "volatile", "slow_unwind", "router_gap", "mark_gap"})
        self.assertAlmostEqual(out["var95_1d_usd"], 1.645 * out["daily_vol"] * 10_000)
        self.assertAlmostEqual(out["days_to_unwind"], 10_000 / (0.1 * 20_100))

    def test_analyze_quiet_when_deep(self):
        pools = [{"depth_usd": 5e7, "fee_pct": 0.05, "volume_24h_usd": 1e8}, {"depth_usd": 4e7, "fee_pct": 0.05, "volume_24h_usd": 1e8}]
        out = model.analyze(10_000, pools, [100, 101, 100.5, 101.2, 100.8, 101.0], router_loss=0.0006, router_impact=0.0001)
        self.assertEqual(out["flags"], [])

    def test_min_reserve_filter_and_no_pools(self):
        out = model.analyze(1_000, [{"depth_usd": 10, "fee_pct": 0.25, "volume_24h_usd": 0}], [])
        self.assertEqual(out["flags"][0]["code"], "no_pools")
        self.assertEqual(out["liquidity_adjusted_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
