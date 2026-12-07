"""Collects CoinGecko onchain data, Solana mint/wallet data and router quotes, then runs the model."""
import csv
from datetime import datetime, timezone

from . import model
from .fetch import FetchError, Fetcher

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
# Tokens a seller can actually exit into. Pools paired with anything else are listed but not counted,
# because their reserve is often a thinly traded token marked at its own price.
EXIT_ASSETS = {
    WSOL: "SOL", USDC: "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
    "2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo": "PYUSD",
    "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB": "USD1",
    "J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn": "JitoSOL",
    "mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So": "mSOL",
    "jupSoLaHXQiZZTSfEWMTRRgpnyFm8f6sZdosWBjx93v": "JupSOL",
    "bSo13r4TkiE4KumL71LsHTPpL2euBYLFx6h9HP3piy1": "bSOL",
}
TOKEN_PROGRAMS = ["TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBaVxLwrWfHk"]


def read_positions(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(line for line in f if not line.startswith("#")):
            rows.append({"mint": r["mint"].strip(), "amount": float(r["amount"]), "label": (r.get("label") or "").strip()})
    return rows


def _attr(x):
    return x.get("attributes", {})


def wallet_positions(fx, owner):
    held = {}
    bal, e0 = fx.get("solana-rpc", "rpc", body={"jsonrpc": "2.0", "id": 1, "method": "getBalance", "params": [owner]})
    lamports = bal.get("result", {}).get("value", 0)
    if lamports:
        held[WSOL] = lamports / 1e9
    for prog in TOKEN_PROGRAMS:
        res, _ = fx.get("solana-rpc", "rpc", body={"jsonrpc": "2.0", "id": 1, "method": "getTokenAccountsByOwner",
                                                   "params": [owner, {"programId": prog}, {"encoding": "jsonParsed"}]})
        for acc in res.get("result", {}).get("value", []):
            info = acc["account"]["data"]["parsed"]["info"]
            amt = float(info["tokenAmount"].get("uiAmountString") or 0)
            if amt > 0:
                held[info["mint"]] = held.get(info["mint"], 0) + amt
    return [{"mint": m, "amount": a, "label": ""} for m, a in held.items()]


def mint_facts(fx, mints):
    res, eid = fx.get("solana-rpc", "rpc", body={"jsonrpc": "2.0", "id": 1, "method": "getMultipleAccounts",
                                                 "params": [mints, {"encoding": "jsonParsed"}]})
    out = {}
    for mint, acc in zip(mints, res.get("result", {}).get("value", [])):
        if not acc or acc.get("data", {}).get("parsed", {}).get("type") != "mint":
            out[mint] = {"evidence": eid, "found": mint == WSOL}
            continue
        info = acc["data"]["parsed"]["info"]
        out[mint] = {
            "found": True,
            "program": acc["owner"],
            "decimals": info["decimals"],
            "supply": int(info["supply"]) / 10 ** info["decimals"],
            "mint_authority": info.get("mintAuthority"),
            "freeze_authority": info.get("freezeAuthority"),
            "evidence": eid,
        }
    return out


def _age_days(created, now):
    if not created:
        return None
    t = datetime.fromisoformat(created.replace("Z", "+00:00"))
    return (now - t).total_seconds() / 86400


def build_report(settings, positions, fixtures_dir=None, record=False, router=True, cfg=None, wallet=None):
    fx = Fetcher(settings, record=record, **({"fixtures_dir": fixtures_dir} if fixtures_dir else {}))
    now = datetime.now(timezone.utc)
    c = dict(model.DEFAULTS, **(cfg or {}))
    if wallet:
        positions = wallet_positions(fx, wallet)
    mints = list(dict.fromkeys(p["mint"] for p in positions))
    tokens = {}
    for i in range(0, len(mints), 30):
        chunk = mints[i:i + 30]
        data, eid = fx.get("coingecko", "/networks/solana/tokens/multi/" + ",".join(chunk))
        for t in data.get("data", []):
            a = _attr(t)
            tokens[a["address"]] = {"symbol": a.get("symbol"), "name": a.get("name"), "decimals": a.get("decimals"),
                                    "price_usd": float(a["price_usd"]) if a.get("price_usd") else None, "evidence": eid}
    agg = {}
    for i in range(0, len(mints), 30):
        try:
            data, eid = fx.get("coingecko-core", "/simple/token_price/solana",
                               params={"contract_addresses": ",".join(mints[i:i + 30]), "vs_currencies": "usd"})
            for k, v in data.items():
                if isinstance(v, dict) and v.get("usd"):
                    agg[k] = (float(v["usd"]), eid)
        except FetchError:
            pass
    facts = mint_facts(fx, mints) if mints else {}
    rows = []
    for p in positions:
        m = p["mint"]
        t = tokens.get(m, {})
        row = {"mint": m, "label": p.get("label") or t.get("symbol") or m[:6], "symbol": t.get("symbol"),
               "name": t.get("name"), "amount": p["amount"], "price_usd": t.get("price_usd"),
               "solana": facts.get(m, {}), "evidence": [t.get("evidence")] if t else []}
        row["onchain_price_usd"] = t.get("price_usd")
        if m in agg:
            row["aggregated_price_usd"] = agg[m][0]
            row["price_usd"] = agg[m][0]
            row["mark_source"] = "CoinGecko aggregated price"
            row["evidence"].append(agg[m][1])
            if t.get("price_usd"):
                row["onchain_vs_aggregated"] = t["price_usd"] / agg[m][0] - 1
        else:
            row["mark_source"] = "CoinGecko onchain price"
        dec = facts.get(m, {}).get("decimals", t.get("decimals"))
        if m == WSOL:
            dec = 9
        row["decimals"] = dec
        if row["price_usd"] is None:
            row["error"] = "CoinGecko has no USD price for this mint."
            row["value_usd"] = 0.0
            rows.append(row)
            continue
        value = p["amount"] * row["price_usd"]
        row["value_usd"] = value
        if m == USDC:
            row.update(model.analyze(value, [{"depth_usd": 1e12, "fee_pct": 0.0, "volume_24h_usd": 1e12}], [1, 1, 1, 1, 1, 1, 1], cfg=c))
            row["flags"] = []
            row["pools"] = []
            row["note"] = "USDC is the exit currency; no exit cost applied."
            rows.append(row)
            continue
        pools, excluded, err = [], [], None
        for page in (1, 2, 3):
            try:
                data, eid = fx.get("coingecko", f"/networks/solana/tokens/{m}/pools", params={"page": page})
            except FetchError as e:
                err = str(e)
                break
            row["evidence"].append(eid)
            for pl in data.get("data", []):
                a = _attr(pl)
                rel = pl.get("relationships", {})
                base = rel.get("base_token", {}).get("data", {}).get("id", "").replace("solana_", "")
                quote = rel.get("quote_token", {}).get("data", {}).get("id", "").replace("solana_", "")
                if m not in (base, quote):
                    continue
                other = quote if m == base else base
                item = {"address": a["address"], "name": a.get("name"), "dex": rel.get("dex", {}).get("data", {}).get("id"),
                        "reserve_usd": float(a.get("reserve_in_usd") or 0), "depth_usd": model.depth_usd(a.get("reserve_in_usd")),
                        "volume_24h_usd": float((a.get("volume_usd") or {}).get("h24") or 0),
                        "created_at": a.get("pool_created_at"), "side": "base" if m == base else "quote",
                        "pair": EXIT_ASSETS.get(other), "fee_pct": c["fee_fallback_pct"], "fee_source": "assumed"}
                (pools if other in EXIT_ASSETS and other != m else excluded).append(item)
            if len(pools) >= 3 or len(data.get("data", [])) < 20:
                break
        if err and not pools:
            row["error"] = err
            rows.append(row)
            continue
        row["excluded_pools"] = len(excluded)
        row["excluded_reserve_usd"] = sum(x["reserve_usd"] for x in excluded)
        row["excluded_top"] = sorted(excluded, key=lambda x: -x["reserve_usd"])[:3]
        pools = [x for x in pools if x["reserve_usd"] >= c["min_reserve_usd"]]
        pools.sort(key=lambda x: -x["depth_usd"])
        closes, candles = [], []
        if pools:
            deep = pools[0]
            try:
                od, eid3 = fx.get("coingecko", f"/networks/solana/pools/{deep['address']}/ohlcv/day",
                                  params={"limit": 31, "currency": "usd", "token": m})
                lst = sorted(od["data"]["attributes"]["ohlcv_list"], key=lambda r: r[0])
                candles = [[r[0], r[4]] for r in lst]
                closes = [r[4] for r in lst]
                row["evidence"].append(eid3)
            except FetchError:
                pass
        router_info = None
        if router and dec is not None and value > 0:
            raw = int(round(p["amount"] * 10 ** dec))
            try:
                q, eid4 = fx.get("jupiter", "/swap/v1/quote", params={"inputMint": m, "outputMint": USDC, "amount": str(raw), "slippageBps": 50})
                out_usd = int(q["outAmount"]) / 1e6
                router_info = {"in_amount_raw": raw, "out_usdc": out_usd, "loss": 1 - out_usd / value,
                               "price_impact_pct": float(q.get("priceImpactPct") or 0) * 100,
                               "route": [s.get("swapInfo", {}).get("label") for s in q.get("routePlan", [])], "evidence": eid4}
                row["evidence"].append(eid4)
            except (FetchError, KeyError, ValueError) as e:
                router_info = {"error": str(e)}
        row["router"] = router_info
        row["pools"] = pools
        row["candles"] = candles
        ref = now
        if settings.mode == "mock" and fx.ledger:
            ref = datetime.fromisoformat(fx.ledger[-1]["fetched_at"].split(" ")[0].replace("Z", "+00:00"))
        age = _age_days(pools[0]["created_at"], ref) if pools else None
        row["deepest_pool_age_days"] = age
        ok = router_info and "loss" in router_info
        row.update(model.analyze(value, pools, closes, router_info["loss"] if ok else None, age, cfg=c,
                                 router_impact=router_info["price_impact_pct"] / 100 if ok else None))
        rows.append(row)
    rows.sort(key=lambda r: -r["value_usd"])
    good = [r for r in rows if "error" not in r]
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if settings.mode == "mock" and fx.ledger:
        stamp = min(e["fetched_at"].split(" ")[0] for e in fx.ledger)
    return {
        "tool": "Unwind 0.1",
        "generated_at": stamp,
        "mode": settings.mode,
        "wallet": wallet,
        "assumptions": c,
        "positions": rows,
        "portfolio": model.portfolio(good),
        "evidence": fx.ledger,
    }
