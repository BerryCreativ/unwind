import argparse
import json
import os
import sys

from .config import load_settings
from .pipeline import build_report, read_positions
from .report import pct, to_markdown, usd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(HERE, "sample_positions.csv")


def _summary(rep):
    pf = rep["portfolio"]
    print(f"Unwind | mode {rep['mode']} | {rep['generated_at']}")
    print(f"{'token':<10}{'value':>12}{'exit(deep)':>12}{'exit(split)':>12}{'router':>10}{'1d VaR95':>12}  flags")
    for r in rep["positions"]:
        if "error" in r:
            print(f"{r['label']:<10}{'':>12}  error: {r['error']}")
            continue
        rl = r.get("router") or {}
        print(f"{r['label']:<10}{usd(r['value_usd']):>12}{pct(r.get('deepest_loss')):>12}{pct(r.get('split_loss')):>12}"
              f"{pct(rl.get('loss')) if 'loss' in rl else 'n/a':>10}{usd(r.get('var95_1d_usd')):>12}  "
              f"{', '.join(f['code'] for f in r.get('flags', [])) or '-'}")
    print(f"Total {usd(pf['value_usd'])} | exit cost {usd(pf['exit_cost_usd'])} ({pct(pf['exit_cost_share'])}) | "
          f"liquidity-adjusted {usd(pf['liquidity_adjusted_usd'])} | VaR sum {usd(pf['var95_1d_usd_sum'])}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="unwind", description="Exit cost and risk sizing for Solana token positions.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ck = sub.add_parser("check", help="analyze positions or a wallet")
    ck.add_argument("--positions", help="CSV with mint,amount,label (default: sample_positions.csv)")
    ck.add_argument("--wallet", help="Solana address to read holdings from (read-only)")
    ck.add_argument("--mode", choices=["mock", "live", "public"])
    ck.add_argument("--no-router", action="store_true", help="skip Jupiter quotes")
    ck.add_argument("--record", action="store_true", help="save responses to fixtures/ (live/public only)")
    ck.add_argument("--out", default=os.path.join(HERE, "reports"))
    ck.add_argument("--name", default="report")
    sn = sub.add_parser("snapshot", help="write docs/data/snapshot.json for the web demo")
    sn.add_argument("--mode", choices=["mock", "live", "public"])
    sn.add_argument("--record", action="store_true")
    a = ap.parse_args(argv)
    s = load_settings(a.mode)
    if a.cmd == "check":
        positions = [] if a.wallet else read_positions(a.positions or SAMPLE)
        rep = build_report(s, positions, record=a.record, router=not a.no_router, wallet=a.wallet)
        os.makedirs(a.out, exist_ok=True)
        base = os.path.join(a.out, a.name)
        json.dump(rep, open(base + ".json", "w"), indent=1)
        open(base + ".md", "w").write(to_markdown(rep))
        _summary(rep)
        print(f"wrote {base}.md and {base}.json")
    else:
        rep = build_report(s, read_positions(SAMPLE), record=a.record)
        path = os.path.join(HERE, "docs", "data", "snapshot.json")
        json.dump(rep, open(path, "w"), indent=1)
        _summary(rep)
        print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
