import json
import os
import unittest

from unwind import model
from unwind.config import Settings
from unwind.pipeline import EXIT_ASSETS, build_report, read_positions
from unwind.report import to_markdown

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PipelineReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = build_report(Settings(mode="mock"), read_positions(os.path.join(HERE, "sample_positions.csv")))

    def test_every_position_priced_and_ordered(self):
        rows = self.rep["positions"]
        self.assertEqual(len(rows), 8)
        for r in rows:
            self.assertNotIn("error", r, r["label"])
            self.assertAlmostEqual(r["value_usd"], r["amount"] * r["price_usd"])
        self.assertEqual([r["value_usd"] for r in rows], sorted((r["value_usd"] for r in rows), reverse=True))

    def test_only_exit_pools_counted(self):
        for r in self.rep["positions"]:
            for p in r.get("pools", []):
                self.assertIn(p["pair"], EXIT_ASSETS.values())
        sol = next(r for r in self.rep["positions"] if r["label"] == "SOL")
        # SOL has pools paired with thin tokens whose listed reserve dwarfs real depth; they must be excluded.
        self.assertGreater(sol["excluded_reserve_usd"], 100 * sol["split_depth_usd"])

    def test_numbers_recompute_from_inputs(self):
        for r in self.rep["positions"]:
            if not r.get("pools"):
                continue
            closes = [c[1] for c in r["candles"]]
            again = model.analyze(r["value_usd"], r["pools"], closes, r["router_loss"], r["deepest_pool_age_days"],
                                  router_impact=r["router_impact"])
            for k in ("deepest_loss", "split_loss", "daily_vol", "var95_1d_usd", "days_to_unwind"):
                self.assertEqual(again[k], r[k], (r["label"], k))

    def test_router_quote_is_full_size(self):
        for r in self.rep["positions"]:
            q = r.get("router")
            if q and "loss" in q:
                self.assertEqual(q["in_amount_raw"], int(round(r["amount"] * 10 ** r["decimals"])))
                self.assertAlmostEqual(q["loss"], 1 - q["out_usdc"] / r["value_usd"])

    def test_solana_mint_facts_present(self):
        for r in self.rep["positions"]:
            self.assertTrue(r["solana"].get("found"), r["label"])
            self.assertIn("decimals", r["solana"])

    def test_portfolio_totals(self):
        pf = self.rep["portfolio"]
        rows = self.rep["positions"]
        self.assertAlmostEqual(pf["value_usd"], sum(r["value_usd"] for r in rows))
        self.assertAlmostEqual(pf["exit_cost_usd"], sum(r["exit_cost_usd"] for r in rows))
        for r in rows:
            if r.get("router_loss") is not None:
                self.assertEqual(r["exit_source"], "router quote")
                self.assertAlmostEqual(r["exit_loss"], max(r["router_loss"], 0))

    def test_markdown_and_evidence(self):
        md = to_markdown(self.rep)
        self.assertIn("Data provided by CoinGecko", md)
        self.assertTrue(all(e["status"] == 200 for e in self.rep["evidence"]))
        blob = json.dumps(self.rep) + md
        for bad in ("api-key=", "x-cg-pro-api-key", "x-cg-demo-api-key"):
            self.assertNotIn(bad, blob)

    def test_fixtures_hold_no_keys(self):
        fx = os.path.join(HERE, "fixtures")
        for name in os.listdir(fx):
            with open(os.path.join(fx, name), encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("api-key=", text)
            self.assertNotIn("x-cg-", text)


if __name__ == "__main__":
    unittest.main()
