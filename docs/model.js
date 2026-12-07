// Same math as unwind/model.py. Tests run both on shared vectors and require equal results.
(function (root) {
  const DEFAULTS = {
    fee_fallback_pct: 0.25, split_pools: 5, impact_levels: [0.01, 0.02, 0.05], participation: 0.10,
    var_z: 1.645, min_reserve_usd: 100.0, thin_loss: 0.02, concentrated_share: 0.75, young_pool_days: 7,
    volatile_daily: 0.08, slow_unwind_days: 1.0, router_gap: 0.01, mark_gap: 0.01,
  };
  const depthUsd = (r) => Math.max(0, Number(r || 0)) / 2;
  function exitLoss(value, depth, feePct) {
    if (value <= 0) return 0;
    if (depth <= 0) return 1;
    const v = value * (1 - feePct / 100);
    return 1 - (v * depth / (depth + v)) / value;
  }
  const maxSizeForImpact = (depth, p) => (depth <= 0 || p <= 0) ? 0 : p * depth / (1 - p);
  function splitDepthAndFee(pools, n) {
    const top = [...pools].sort((a, b) => b.depth_usd - a.depth_usd).slice(0, n);
    const total = top.reduce((s, p) => s + p.depth_usd, 0);
    if (total <= 0) return [0, 0];
    return [total, top.reduce((s, p) => s + p.depth_usd * p.fee_pct, 0) / total];
  }
  function logReturns(c) { const o = []; for (let i = 1; i < c.length; i++) if (c[i - 1] > 0 && c[i] > 0) o.push(Math.log(c[i] / c[i - 1])); return o; }
  function stdev(xs) {
    if (xs.length < 2) return null;
    const m = xs.reduce((a, b) => a + b, 0) / xs.length;
    return Math.sqrt(xs.reduce((s, x) => s + (x - m) ** 2, 0) / (xs.length - 1));
  }
  function maxDrawdown(c) { let peak = null, mdd = 0; for (const x of c) { if (x <= 0) continue; peak = (peak === null || x > peak) ? x : peak; mdd = Math.max(mdd, 1 - x / peak); } return mdd; }
  function worstDay(c) { const r = []; for (let i = 1; i < c.length; i++) if (c[i - 1] > 0) r.push(c[i] / c[i - 1] - 1); return r.length ? Math.min(...r) : null; }
  const f1 = (x) => (x * 100).toFixed(1), f2 = (x) => (x * 100).toFixed(2), f0 = (x) => (x * 100).toFixed(0);
  function analyze(value, poolsIn, closes, routerLoss = null, ageDays = null, cfg = {}, routerImpact = null) {
    const c = Object.assign({}, DEFAULTS, cfg);
    let pools = poolsIn.filter((p) => p.depth_usd * 2 >= c.min_reserve_usd);
    const out = { value_usd: value, pool_count: pools.length }; const flags = [];
    if (!pools.length) { Object.assign(out, { deepest_loss: 1, split_loss: 1, exit_loss: 1, exit_source: 'no pools', exit_cost_usd: value, liquidity_adjusted_usd: 0 }); flags.push({ code: 'no_pools', text: 'No pool with usable liquidity was found.' }); out.flags = flags; return out; }
    pools = [...pools].sort((a, b) => b.depth_usd - a.depth_usd);
    const deep = pools[0], total = pools.reduce((s, p) => s + p.depth_usd, 0);
    const [sd, sfee] = splitDepthAndFee(pools, c.split_pools);
    out.deepest_depth_usd = deep.depth_usd; out.deepest_fee_pct = deep.fee_pct; out.deepest_share = deep.depth_usd / total;
    out.deepest_loss = exitLoss(value, deep.depth_usd, deep.fee_pct);
    out.split_depth_usd = sd; out.split_fee_pct = sfee; out.split_loss = exitLoss(value, sd, sfee);
    out.split_cost_usd = out.split_loss * value;
    out.max_size_usd = {}; for (const i of c.impact_levels) out.max_size_usd[`${Math.round(i * 100)}%`] = maxSizeForImpact(sd, i);
    const vol = pools.reduce((s, p) => s + (p.volume_24h_usd || 0), 0);
    out.volume_24h_usd = vol; out.days_to_unwind = vol > 0 ? value / (c.participation * vol) : null;
    const rets = logReturns(closes); const sig = rets.length >= 5 ? stdev(rets) : null;
    out.daily_vol = sig; out.return_days = rets.length;
    out.var95_1d_usd = sig !== null ? c.var_z * sig * value : null;
    out.max_drawdown = closes.length ? maxDrawdown(closes) : null; out.worst_day = worstDay(closes);
    out.router_loss = routerLoss; out.router_impact = routerImpact;
    out.exit_loss = routerLoss !== null ? Math.max(routerLoss, 0) : out.split_loss;
    out.exit_source = routerLoss !== null ? 'router quote' : 'pool model';
    out.exit_cost_usd = out.exit_loss * value; out.liquidity_adjusted_usd = value - out.exit_cost_usd;
    out.mark_gap = (routerLoss !== null && routerImpact !== null) ? routerLoss - routerImpact : null;
    if (out.deepest_loss > c.thin_loss) flags.push({ code: 'thin', text: `Selling the whole position into the deepest pool costs about ${f1(out.deepest_loss)}% (over ${f0(c.thin_loss)}%).` });
    if (out.deepest_share > c.concentrated_share) flags.push({ code: 'concentrated', text: `${f0(out.deepest_share)}% of usable liquidity sits in one pool.` });
    if (ageDays !== null && ageDays < c.young_pool_days) flags.push({ code: 'young_pool', text: `The deepest pool is ${ageDays.toFixed(1)} days old.` });
    if (sig !== null && sig > c.volatile_daily) flags.push({ code: 'volatile', text: `Daily volatility is ${f1(sig)}% (over ${f0(c.volatile_daily)}%).` });
    if (out.days_to_unwind !== null && out.days_to_unwind > c.slow_unwind_days) flags.push({ code: 'slow_unwind', text: `At ${f0(c.participation)}% of daily volume, selling takes ${out.days_to_unwind.toFixed(1)} days.` });
    if (routerLoss !== null && Math.abs(routerLoss - out.split_loss) > c.router_gap) flags.push({ code: 'router_gap', text: `The router quote loses ${f2(routerLoss)}% against the pool model's ${f2(out.split_loss)}%. The quote reflects live routes right now; the model shows how cost grows with size.` });
    if (out.mark_gap !== null && Math.abs(out.mark_gap) > c.mark_gap) flags.push({ code: 'mark_gap', text: `Before price impact, the router pays ${f2(Math.abs(out.mark_gap))}% ${out.mark_gap > 0 ? 'less' : 'more'} than the CoinGecko mark.` });
    out.flags = flags; return out;
  }
  function portfolio(rows) {
    const total = rows.reduce((s, r) => s + r.value_usd, 0);
    const cost = rows.reduce((s, r) => s + (r.exit_cost_usd ?? r.value_usd), 0);
    const v = rows.reduce((s, r) => s + (r.var95_1d_usd || 0), 0);
    const largest = rows.reduce((m, r) => Math.max(m, r.value_usd), 0);
    return { value_usd: total, exit_cost_usd: cost, exit_cost_share: total ? cost / total : 0, liquidity_adjusted_usd: total - cost, var95_1d_usd_sum: v, largest_share: total ? largest / total : 0 };
  }
  const api = { DEFAULTS, depthUsd, exitLoss, maxSizeForImpact, splitDepthAndFee, logReturns, stdev, maxDrawdown, worstDay, analyze, portfolio };
  if (typeof module !== 'undefined') module.exports = api; else root.UnwindModel = api;
})(this);
