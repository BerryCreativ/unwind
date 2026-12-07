"""Pure math for exit cost and risk. Mirrored line for line in docs/model.js (tests check they agree).

Exit cost uses a constant-product (x*y=k) pool model. A pool's depth on the token side is half its
reserve in USD. Concentrated-liquidity pools (Orca Whirlpools, Raydium CLMM, Meteora DLMM) can be deeper
near the current price and thinner further out, so Unwind also asks a live router (Jupiter) for a
read-only quote at the full size and shows both numbers side by side.
"""
import math

DEFAULTS = {
    "fee_fallback_pct": 0.25,      # used when CoinGecko has no fee for a pool; marked "assumed"
    "split_pools": 5,              # pools used for the split-exit estimate
    "impact_levels": [0.01, 0.02, 0.05],
    "participation": 0.10,         # share of 24h volume you sell per day when unwinding slowly
    "var_z": 1.645,                # one-sided 95% normal quantile
    "min_reserve_usd": 100.0,
    "thin_loss": 0.02,
    "concentrated_share": 0.75,
    "young_pool_days": 7,
    "volatile_daily": 0.08,
    "slow_unwind_days": 1.0,
    "router_gap": 0.01,
    "mark_gap": 0.01,
}


def depth_usd(reserve_usd):
    return max(0.0, float(reserve_usd or 0)) / 2.0


def exit_loss(value_usd, depth, fee_pct):
    """Share of value lost selling value_usd into a CPMM pool with token-side depth (USD) and fee (%)."""
    if value_usd <= 0:
        return 0.0
    if depth <= 0:
        return 1.0
    v = value_usd * (1 - fee_pct / 100.0)
    received = v * depth / (depth + v)
    return 1 - received / value_usd


def max_size_for_impact(depth, impact):
    """Largest sale (USD, before fee) whose price impact stays at or under `impact` (0.01 = 1%)."""
    if depth <= 0 or impact <= 0:
        return 0.0
    return impact * depth / (1 - impact)


def split_depth_and_fee(pools, n):
    top = sorted(pools, key=lambda p: -p["depth_usd"])[:n]
    total = sum(p["depth_usd"] for p in top)
    if total <= 0:
        return 0.0, 0.0
    fee = sum(p["depth_usd"] * p["fee_pct"] for p in top) / total
    return total, fee


def log_returns(closes):
    out = []
    for a, b in zip(closes, closes[1:]):
        if a > 0 and b > 0:
            out.append(math.log(b / a))
    return out


def stdev(xs):
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def max_drawdown(closes):
    peak, mdd = None, 0.0
    for c in closes:
        if c <= 0:
            continue
        peak = c if peak is None or c > peak else peak
        mdd = max(mdd, 1 - c / peak)
    return mdd


def worst_day(closes):
    rets = [b / a - 1 for a, b in zip(closes, closes[1:]) if a > 0]
    return min(rets) if rets else None


def analyze(value_usd, pools, closes, router_loss=None, deepest_age_days=None, cfg=None, router_impact=None):
    """pools: [{depth_usd, fee_pct, volume_24h_usd}], closes: daily closes oldest first."""
    c = dict(DEFAULTS, **(cfg or {}))
    pools = [p for p in pools if p["depth_usd"] * 2 >= c["min_reserve_usd"]]
    out = {"value_usd": value_usd, "pool_count": len(pools)}
    flags = []
    if not pools:
        out.update(deepest_loss=1.0, split_loss=1.0, exit_loss=1.0, exit_source="no pools", exit_cost_usd=value_usd, liquidity_adjusted_usd=0.0)
        flags.append({"code": "no_pools", "text": "No pool with usable liquidity was found."})
        out["flags"] = flags
        return out
    pools = sorted(pools, key=lambda p: -p["depth_usd"])
    deep = pools[0]
    total_depth = sum(p["depth_usd"] for p in pools)
    sd, sfee = split_depth_and_fee(pools, c["split_pools"])
    out["deepest_depth_usd"] = deep["depth_usd"]
    out["deepest_fee_pct"] = deep["fee_pct"]
    out["deepest_share"] = deep["depth_usd"] / total_depth
    out["deepest_loss"] = exit_loss(value_usd, deep["depth_usd"], deep["fee_pct"])
    out["split_depth_usd"] = sd
    out["split_fee_pct"] = sfee
    out["split_loss"] = exit_loss(value_usd, sd, sfee)
    out["split_cost_usd"] = out["split_loss"] * value_usd
    out["max_size_usd"] = {f"{int(i * 100)}%": max_size_for_impact(sd, i) for i in c["impact_levels"]}
    vol = sum(p.get("volume_24h_usd") or 0 for p in pools)
    out["volume_24h_usd"] = vol
    out["days_to_unwind"] = (value_usd / (c["participation"] * vol)) if vol > 0 else None
    rets = log_returns(closes)
    sig = stdev(rets) if len(rets) >= 5 else None
    out["daily_vol"] = sig
    out["return_days"] = len(rets)
    out["var95_1d_usd"] = c["var_z"] * sig * value_usd if sig is not None else None
    out["max_drawdown"] = max_drawdown(closes) if closes else None
    out["worst_day"] = worst_day(closes)
    out["router_loss"] = router_loss
    # Best estimate: the executable router quote at this size when there is one, else the pool model.
    out["exit_loss"] = max(router_loss, 0.0) if router_loss is not None else out["split_loss"]
    out["exit_source"] = "router quote" if router_loss is not None else "pool model"
    out["exit_cost_usd"] = out["exit_loss"] * value_usd
    out["liquidity_adjusted_usd"] = value_usd - out["exit_cost_usd"]
    out["router_impact"] = router_impact
    out["mark_gap"] = (router_loss - router_impact) if router_loss is not None and router_impact is not None else None
    if out["deepest_loss"] > c["thin_loss"]:
        flags.append({"code": "thin", "text": f"Selling the whole position into the deepest pool costs about {out['deepest_loss']*100:.1f}% (over {c['thin_loss']*100:.0f}%)."})
    if out["deepest_share"] > c["concentrated_share"] and len(pools) > 0:
        flags.append({"code": "concentrated", "text": f"{out['deepest_share']*100:.0f}% of usable liquidity sits in one pool."})
    if deepest_age_days is not None and deepest_age_days < c["young_pool_days"]:
        flags.append({"code": "young_pool", "text": f"The deepest pool is {deepest_age_days:.1f} days old."})
    if sig is not None and sig > c["volatile_daily"]:
        flags.append({"code": "volatile", "text": f"Daily volatility is {sig*100:.1f}% (over {c['volatile_daily']*100:.0f}%)."})
    if out["days_to_unwind"] is not None and out["days_to_unwind"] > c["slow_unwind_days"]:
        flags.append({"code": "slow_unwind", "text": f"At {c['participation']*100:.0f}% of daily volume, selling takes {out['days_to_unwind']:.1f} days."})
    if router_loss is not None and abs(router_loss - out["split_loss"]) > c["router_gap"]:
        flags.append({"code": "router_gap", "text": f"The router quote loses {router_loss*100:.2f}% against the pool model's {out['split_loss']*100:.2f}%. The quote reflects live routes right now; the model shows how cost grows with size."})
    if out["mark_gap"] is not None and abs(out["mark_gap"]) > c["mark_gap"]:
        flags.append({"code": "mark_gap", "text": f"Before price impact, the router pays {abs(out['mark_gap'])*100:.2f}% {'less' if out['mark_gap'] > 0 else 'more'} than the CoinGecko mark."})
    out["flags"] = flags
    return out


def portfolio(rows):
    total = sum(r["value_usd"] for r in rows)
    cost = sum(r.get("exit_cost_usd", r["value_usd"]) for r in rows)
    var = sum(r.get("var95_1d_usd") or 0 for r in rows)
    largest = max((r["value_usd"] for r in rows), default=0)
    return {
        "value_usd": total,
        "exit_cost_usd": cost,
        "exit_cost_share": cost / total if total else 0,
        "liquidity_adjusted_usd": total - cost,
        "var95_1d_usd_sum": var,
        "largest_share": largest / total if total else 0,
    }
