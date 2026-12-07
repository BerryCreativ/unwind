# Unwind

**What a Solana position is worth if you actually sell it.** Unwind takes a list of Solana token positions (or reads a wallet's holdings straight from Solana mainnet) and shows, for each one, the cost to exit at full size, the largest sale each pool can take at 1%, 2% and 5% price impact, how many days a slow unwind takes, and how much the position can move in a day. Every pool-model number sits next to a live, read-only router quote for the same size, so you can see where the model and the market agree and where they don't.

- Live demo: https://berrycreativ.github.io/unwind/
- Built for **Long Tail: a Coingecko API Hackathon on Solana**, Trading & Financial Markets track, Dec 2026. All code is new work from Dec 7, 2026.
- By Berry Creative LLC. MIT license.

> Unwind measures; it doesn't advise. It never signs or sends a transaction and never connects a wallet. Router quotes are read-only price requests.

![Portfolio view](docs/img/overview.png)

## Who it's for

Treasury managers, funds and traders who mark positions at the screen price and then find out what selling really costs. A DAO holding $25k of a mid-cap token, a trader sizing a long-tail entry, or anyone with a bag of tokenized stocks and memecoins who wants to know what they could get out today, before the market tells them.

## What it shows

| Number | How it's made |
|---|---|
| Mark value | Amount × CoinGecko's aggregated price (falls back to the onchain price for unlisted tokens). Both are shown when they differ. |
| Exit pools | Pools for the token from CoinGecko's onchain API, kept only if the other side is SOL, a SOL staking token or a dollar stablecoin. The rest are listed as excluded, with their total "reserve". For SOL itself this removes more than $12 billion of listed reserve sitting in spoof pools paired with thin tokens. |
| Exit cost, deepest pool | Constant-product model: token-side depth *D* = half the pool's USD reserve; selling *V* after fee *f* returns *V(1-f)·D / (D + V(1-f))*. |
| Exit cost, split | The same sale spread over the five deepest exit pools in proportion to depth (the cost-minimizing split for constant-product pools). |
| Router quote | A read-only Jupiter quote for the full amount into USDC, compared with the CoinGecko mark. Also split into Jupiter's own price impact and the gap between the router's price and the mark. |
| Max sale at 1/2/5% | The largest sale whose price impact stays under that level: *p·D / (1-p)*. |
| Daily vol, 1-day VaR 95% | Sample standard deviation of daily log returns from the deepest exit pool's daily OHLCV (up to 31 days); VaR = 1.645 × vol × value. The worst day and max drawdown in the window are shown too, because real tails are fatter. |
| Days to unwind | Value ÷ 10% of the token's 24-hour exit-pool volume. |
| Totals | Exit cost uses the router quote where there is one and the pool model otherwise. VaR is summed with no diversification credit. |

Flags fire when a stated threshold is crossed: `thin` (deepest-pool exit costs over 2%), `concentrated` (over 75% of depth in one pool), `young_pool` (deepest pool under 7 days old), `volatile` (daily vol over 8%), `slow_unwind` (over 1 day), `router_gap` (router and model differ by more than 1 point) and `mark_gap` (the router's price differs from the CoinGecko mark by more than 1% before impact). All thresholds are in `unwind/model.py`.

![Thin token detail](docs/img/detail-thin-token.png)

## Quick start (no keys needed)

Requires Python 3.10+ and nothing else (standard library only). Node is only used by one test.

```bash
git clone https://github.com/BerryCreativ/unwind.git && cd unwind
python3 -m unwind check                       # sample portfolio -> reports/report.md and reports/report.json
python3 -m unittest discover -s tests -v      # tests
python3 -m http.server 8000 --directory docs  # web demo at http://127.0.0.1:8000
```

With no key, Unwind runs in **mock mode**: it replays real CoinGecko, Solana RPC and Jupiter responses recorded on Dec 7, 2026 (`fixtures/`, each with its `recorded_at` time). Reports say "mode mock" and every evidence row says "recorded", so nothing recorded passes as live.

## Live mode

```bash
cp .env.example .env     # add your keys to .env, or point at chmod 600 files; never commit them
python3 -m unwind check --mode live --positions my_positions.csv
python3 -m unwind check --mode live --wallet <any Solana address>     # reads holdings, read-only
python3 -m unwind check --mode public --positions my_positions.csv    # keyless CoinGecko onchain API, lower rate limit
```

A positions file is a CSV with `mint,amount,label`; see `sample_positions.csv`. `--no-router` skips the Jupiter quotes. `--record` saves responses to `fixtures/`.

The web demo loads a recorded snapshot (`docs/data/snapshot.json`, made with `python3 -m unwind snapshot`). **Refresh with live data** and **Add (live)** fetch fresh data in the browser from the keyless CoinGecko onchain API, Jupiter and a public Solana RPC, so no key ever reaches the page.

![Resizing a position](docs/img/resize-position.png)

## How Coingecko API is used

CoinGecko data drives every number:

- `/onchain/networks/solana/tokens/multi/{mints}`: names, symbols, decimals and onchain prices.
- `/simple/token_price/solana`: CoinGecko's aggregated price, used as the mark (and compared with the onchain price).
- `/onchain/networks/solana/tokens/{mint}/pools` (up to 3 pages): every pool's reserve, 24-hour volume, DEX, creation time and pair. This is where the exit depth, the spoof-pool filter, days to unwind and the pool-age flag come from.
- `/onchain/networks/solana/pools/{pool}/ohlcv/day`: 31 daily candles for the deepest exit pool, priced in the held token, for volatility, VaR, worst day and drawdown.

Each response is logged in the report's evidence table with its endpoint, status, time and a hash. Attribution follows CoinGecko's attribution guide: the CoinGecko and GeckoTerminal marks with "Data provided by" and "On-chain data provided by" sit in the demo footer, and every report states the data source.

## How Solana is used

- `getMultipleAccounts` (jsonParsed) reads each mint account from Solana mainnet: token program (SPL Token or Token-2022), decimals, supply, mint authority and freeze authority. Decimals from the chain set the exact raw amount for router quotes.
- `getBalance` and `getTokenAccountsByOwner` (both token programs) read any wallet's holdings for `--wallet` mode.
- Jupiter quotes are priced against Solana's live liquidity across DEXes (Orca, Raydium, Meteora, Pump.fun AMM and others), which is the reality check on the pool model.
- Everything is read-only. Nothing is signed, nothing is sent.

![SOL detail with excluded pools](docs/img/detail-sol-excluded-pools.png)

## Limits worth knowing

- Concentrated-liquidity pools (Orca Whirlpools, Raydium CLMM, Meteora DLMM) don't follow the constant-product curve. Near the price they are often deeper; past their ranges, thinner. That's why the router quote is shown and used in the totals. For large sizes in tokens like JUP, the model is far more pessimistic than the router.
- CoinGecko doesn't return pool fees for most Solana pools, so the model uses 0.25% and marks it "assumed". Router quotes include real fees.
- A daily-vol VaR on 30 days of data is a rough guide, not a guarantee. The worst observed day is shown next to it for that reason.

## Tests

```
python3 -m unittest discover -s tests -v
```

- `tests/test_model.py`: the exit-cost formula, the max-size inverse, the split routing identity, volatility and drawdown, and every flag.
- `tests/test_pipeline.py`: a full replay of the sample portfolio. Values recompute from inputs, only exit pools count, router quotes use the exact on-chain decimals, and no key text appears in any report or fixture.
- `tests/test_js_parity.py`: the browser's `docs/model.js` and `unwind/model.py` produce the same numbers and flag text on every position at three sizes.

## Layout

```
unwind/            Python package (config, fetch + evidence ledger, pipeline, model, report, CLI)
docs/              GitHub Pages demo (index.html, app.js, model.js, data/snapshot.json, img/, brand/)
fixtures/          recorded API responses for mock mode
tests/             unit and replay tests
sample_positions.csv
```
