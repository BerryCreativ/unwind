"""Markdown rendering of a report."""


def usd(x):
    if x is None:
        return "n/a"
    if abs(x) >= 1e6:
        return f"${x/1e6:,.2f}M"
    return f"${x:,.0f}" if abs(x) >= 100 else f"${x:,.2f}"


def pct(x, d=2):
    return "n/a" if x is None else f"{x*100:.{d}f}%"


def to_markdown(rep):
    pf = rep["portfolio"]
    L = [f"# Unwind report", "",
         f"Generated {rep['generated_at']} | mode **{rep['mode']}**" + (f" | wallet `{rep['wallet']}`" if rep.get("wallet") else ""), "",
         "Data provided by CoinGecko (https://www.coingecko.com/en/api). On-chain data provided by GeckoTerminal. "
         "Mint data read from Solana mainnet. Router quotes from Jupiter (read-only quotes; nothing is signed or sent).", "",
         "## Portfolio", "",
         f"- Marked value: **{usd(pf['value_usd'])}**",
         f"- Estimated cost to exit everything now (router quote at full size where available, pool model otherwise): **{usd(pf['exit_cost_usd'])}** ({pct(pf['exit_cost_share'])})",
         f"- Liquidity-adjusted value: **{usd(pf['liquidity_adjusted_usd'])}**",
         f"- 1-day 95% VaR, summed per position (no diversification credit): **{usd(pf['var95_1d_usd_sum'])}**",
         f"- Largest position share: {pct(pf['largest_share'], 1)}", "",
         "## Positions", "",
         "| Token | Value | Exit cost (deepest pool) | Exit cost (split) | Router quote loss | Max sale at 1% impact | Daily vol | 1d VaR 95% | Days to unwind | Flags |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["positions"]:
        if "error" in r:
            L.append(f"| {r['label']} | {usd(r.get('value_usd'))} | error: {r['error']} | | | | | | | |")
            continue
        rl = r.get("router") or {}
        rq = pct(rl.get("loss")) if "loss" in rl else ("n/a" if not rl else "unavailable")
        ms = (r.get("max_size_usd") or {}).get("1%")
        d = r.get("days_to_unwind")
        L.append(f"| {r['label']} | {usd(r['value_usd'])} | {pct(r.get('deepest_loss'))} | {pct(r.get('split_loss'))} | {rq} | "
                 f"{usd(ms)} | {pct(r.get('daily_vol'),1)} | {usd(r.get('var95_1d_usd'))} | {'n/a' if d is None else f'{d:.2f}'} | "
                 f"{', '.join(f['code'] for f in r.get('flags', [])) or '-'} |")
    L += ["", "## Details", ""]
    for r in rep["positions"]:
        L.append(f"### {r['label']} ({r.get('name') or ''})")
        L.append(f"- Mint `{r['mint']}`; amount {r['amount']:,} at {usd(r.get('price_usd')) if r.get('price_usd') and r['price_usd']>=100 else r.get('price_usd')} USD")
        s = r.get("solana") or {}
        if s.get("found") and "decimals" in s:
            L.append(f"- Solana mint account: program `{s['program']}`, decimals {s['decimals']}, supply {s['supply']:,.0f}, "
                     f"mint authority {s['mint_authority'] or 'none'}, freeze authority {s['freeze_authority'] or 'none'} [{s['evidence']}]")
        if r.get("note"):
            L.append(f"- {r['note']}")
        for f in r.get("flags", []):
            L.append(f"- Flag `{f['code']}`: {f['text']}")
        if r.get("pools"):
            L.append("")
            L.append("| Pool | DEX | Reserve | Token-side depth | Fee | 24h volume | Created |")
            L.append("|---|---|---|---|---|---|---|")
            for p in r["pools"][:5]:
                L.append(f"| {p['name']} `{p['address'][:6]}…` | {p['dex']} | {usd(p['reserve_usd'])} | {usd(p['depth_usd'])} | "
                         f"{p['fee_pct']}% ({p['fee_source']}) | {usd(p['volume_24h_usd'])} | {(p['created_at'] or '')[:10]} |")
        L.append(f"- Sources: {', '.join(e for e in r.get('evidence', []) if e)}")
        L.append("")
    a = rep["assumptions"]
    L += ["## Assumptions", "",
          "- Exit cost uses a constant-product pool model: token-side depth = half the pool's USD reserve; "
          "selling V USD after fee f returns V(1-f)·D/(D+V(1-f)). The split estimate spreads the sale across the "
          f"{a['split_pools']} deepest pools in proportion to depth.",
          "- Concentrated-liquidity pools can differ from this model, which is why the Jupiter quote at full size is shown next to it.",
          f"- Fee falls back to {a['fee_fallback_pct']}% when CoinGecko has no fee for a pool (marked 'assumed').",
          f"- Volatility: sample standard deviation of daily log returns from the deepest pool's daily OHLCV (up to 31 candles). "
          f"VaR = {a['var_z']} × daily vol × value (normal model; real tails are fatter, so the worst observed day is shown too).",
          f"- Days to unwind assume selling {a['participation']*100:.0f}% of the token's 24h pool volume per day.",
          "- This is a measurement tool, not advice. It never signs or sends a transaction.", "",
          "## Evidence", "", "| ID | Source | Endpoint | Status | Fetched |", "|---|---|---|---|---|"]
    for e in rep["evidence"]:
        L.append(f"| {e['id']} | {e['source']} | `{e['endpoint'][:110]}` | {e['status']} | {e['fetched_at']} |")
    return "\n".join(L) + "\n"
