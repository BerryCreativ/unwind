import json
import os
import shutil
import subprocess
import unittest

from unwind import model
from unwind.config import Settings
from unwind.pipeline import build_report, read_positions

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class JsParityTests(unittest.TestCase):
    def test_browser_model_matches_python(self):
        rep = build_report(Settings(mode="mock"), read_positions(os.path.join(HERE, "sample_positions.csv")))
        cases = []
        for r in rep["positions"]:
            for scale in (0.1, 1, 10):
                cases.append([r["value_usd"] * scale, r.get("pools") or [], [c[1] for c in r.get("candles", [])],
                              r.get("router_loss"), r.get("deepest_pool_age_days"), r.get("router_impact")])
        js = ("const m=require(%r);const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "console.log(JSON.stringify(cases.map(c=>m.analyze(c[0],c[1],c[2],c[3],c[4],{},c[5]))));") % os.path.join(HERE, "docs", "model.js")
        res = subprocess.run(["node", "-e", js], input=json.dumps(cases), capture_output=True, text=True, check=True)
        got = json.loads(res.stdout)
        for c, g in zip(cases, got):
            exp = model.analyze(c[0], c[1], c[2], c[3], c[4], router_impact=c[5])
            for k in ("deepest_loss", "split_loss", "daily_vol", "var95_1d_usd", "days_to_unwind", "mark_gap", "exit_loss", "liquidity_adjusted_usd"):
                if exp.get(k) is None:
                    self.assertIsNone(g.get(k), k)
                else:
                    self.assertAlmostEqual(exp[k], g[k], places=9, msg=k)
            self.assertEqual([f["text"] for f in exp["flags"]], [f["text"] for f in g["flags"]])


if __name__ == "__main__":
    unittest.main()
