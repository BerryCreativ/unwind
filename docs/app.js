(() => {
  const M = window.UnwindModel;
  const GT = 'https://api.geckoterminal.com/api/v2';
  const JUP = 'https://lite-api.jup.ag/swap/v1/quote';
  const RPC = 'https://api.mainnet-beta.solana.com';
  const USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v';
  const WSOL = 'So11111111111111111111111111111111111111112';
  const EXIT = {
    [WSOL]: 'SOL', [USDC]: 'USDC', Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB: 'USDT',
    '2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo': 'PYUSD', USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB: 'USD1',
    J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn: 'JitoSOL', mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So: 'mSOL',
    jupSoLaHXQiZZTSfEWMTRRgpnyFm8f6sZdosWBjx93v: 'JupSOL', bSo13r4TkiE4KumL71LsHTPpL2euBYLFx6h9HP3piy1: 'bSOL',
  };
  let rows = [], selected = null, modeText = '';
  const $ = (s) => document.querySelector(s);
  const usd = (x) => x == null ? 'n/a' : Math.abs(x) >= 1e6 ? '$' + (x / 1e6).toFixed(2) + 'M' : '$' + x.toLocaleString(undefined, { maximumFractionDigits: Math.abs(x) >= 100 ? 0 : 2 });
  const pct = (x, d = 2) => x == null ? 'n/a' : (x * 100).toFixed(d) + '%';
  const cls = (x, a, b) => x == null ? '' : x > b ? 'hi' : x > a ? 'mid' : '';
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function recompute(r) {
    if (r.error) return;
    r.value_usd = r.amount * r.price_usd;
    if (r.mint === USDC) { Object.assign(r, M.analyze(r.value_usd, [{ depth_usd: 1e12, fee_pct: 0, volume_24h_usd: 1e12 }], [1, 1, 1, 1, 1, 1, 1])); r.flags = []; return; }
    const rq = r.router && r.router.loss != null && r.router.amount === r.amount ? r.router : null;
    Object.assign(r, M.analyze(r.value_usd, r.pools || [], (r.candles || []).map((c) => c[1]), rq ? rq.loss : null, r.deepest_pool_age_days ?? null, {}, rq ? rq.price_impact_pct / 100 : null));
  }

  function render() {
    $('#mode').textContent = modeText;
    const ok = rows.filter((r) => !r.error);
    const pf = M.portfolio(ok);
    $('#cards').innerHTML = [
      ['Marked value', usd(pf.value_usd), `${ok.length} positions`],
      ['Cost to exit everything now', usd(pf.exit_cost_usd), pct(pf.exit_cost_share) + ' of value (router quotes where we have them, pool model otherwise)'],
      ['Liquidity-adjusted value', usd(pf.liquidity_adjusted_usd), 'what selling today would return'],
      ['1-day VaR 95%, summed', usd(pf.var95_1d_usd_sum), 'no diversification credit'],
    ].map(([k, v, s]) => `<div class="card"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join('');
    $('#tbl tbody').innerHTML = rows.map((r, i) => {
      if (r.error) return `<tr data-i="${i}"><td><b>${esc(r.label)}</b></td><td colspan="10" class="muted">${esc(r.error)}</td></tr>`;
      const rq = r.router && r.router.loss != null && r.router.amount === r.amount;
      const router = r.mint === USDC ? '–' : rq ? `<span class="${cls(r.router.loss, .01, .03)}">${pct(r.router.loss)}</span>` : `<button class="small" data-q="${i}">quote</button>`;
      const flags = (r.flags || []).map((f) => `<span class="flag ${['thin', 'no_pools', 'router_gap'].includes(f.code) ? 'bad' : ''}" title="${esc(f.text)}">${f.code.replace('_', ' ')}</span>`).join('') || '<span class="muted">–</span>';
      return `<tr data-i="${i}" class="${selected === i ? 'sel' : ''}"><td><b>${esc(r.label)}</b><br><span class="muted small">${esc(r.name || '')}</span></td>
        <td><input data-a="${i}" value="${r.amount}"></td><td>${usd(r.value_usd)}</td>
        <td class="${cls(r.deepest_loss, .01, .03)}">${pct(r.deepest_loss)}</td><td class="${cls(r.split_loss, .01, .03)}">${pct(r.split_loss)}</td>
        <td>${router}</td><td>${r.mint === USDC ? '–' : usd(r.max_size_usd ? r.max_size_usd['1%'] : null)}</td><td>${pct(r.daily_vol, 1)}</td><td>${usd(r.var95_1d_usd)}</td>
        <td>${r.days_to_unwind == null ? 'n/a' : r.days_to_unwind < 0.01 ? '<0.01' : r.days_to_unwind.toFixed(2)}</td><td style="text-align:left">${flags}</td></tr>`;
    }).join('');
    if (selected != null && rows[selected]) detail(rows[selected]);
  }

  function curve(r) {
    if (!r.pools || !r.pools.length || r.mint === USDC) return '';
    const [sd, sf] = M.splitDepthAndFee(r.pools, 5), deep = [...r.pools].sort((a, b) => b.depth_usd - a.depth_usd)[0];
    const W = 460, H = 190, P = 34, maxV = Math.max(r.value_usd * 2, 1), pts = 40;
    const maxL = Math.max(M.exitLoss(maxV, deep.depth_usd, deep.fee_pct), r.router && r.router.loss ? r.router.loss : 0, 0.005);
    const x = (v) => P + (W - P - 8) * v / maxV, y = (l) => H - P + 4 - (H - P - 6) * Math.min(l, maxL) / maxL;
    const line = (d, f) => Array.from({ length: pts + 1 }, (_, i) => { const v = maxV * i / pts; return `${i ? 'L' : 'M'}${x(v).toFixed(1)},${y(M.exitLoss(v, d, f)).toFixed(1)}`; }).join('');
    const rp = r.router && r.router.loss != null ? `<circle cx="${x(r.router.amount * r.price_usd)}" cy="${y(Math.max(r.router.loss, 0))}" r="5" fill="#b3261e"/><text x="${x(r.router.amount * r.price_usd) + 8}" y="${y(Math.max(r.router.loss, 0)) - 6}">router quote</text>` : '';
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" style="max-width:${W}px">
      <line x1="${P}" y1="${H - P + 4}" x2="${W - 8}" y2="${H - P + 4}" stroke="#ccd"/><line x1="${P}" y1="4" x2="${P}" y2="${H - P + 4}" stroke="#ccd"/>
      <path d="${line(deep.depth_usd, deep.fee_pct)}" fill="none" stroke="#b5520c" stroke-width="2"/><path d="${line(sd, sf)}" fill="none" stroke="#0f6b4f" stroke-width="2"/>
      <line x1="${x(r.value_usd)}" y1="4" x2="${x(r.value_usd)}" y2="${H - P + 4}" stroke="#889" stroke-dasharray="3 3"/>
      <text x="${x(r.value_usd) + 4}" y="14">your size</text>${rp}
      <text x="${P}" y="${H - 8}">$0</text><text x="${W - 70}" y="${H - 8}">${usd(maxV)} sold</text><text x="2" y="12">${pct(maxL, 1)}</text>
      <text x="${P + 8}" y="${H - P - 4}" style="fill:#0f6b4f">split</text><text x="${P + 50}" y="${H - P - 4}" style="fill:#b5520c">deepest pool</text></svg>`;
  }

  function detail(r) {
    const el = $('#detail'); el.style.display = 'block';
    const s = r.solana || {};
    const pools = (r.pools || []).slice(0, 8).map((p) => `<tr><td>${esc(p.name)} <code>${p.address.slice(0, 6)}…</code></td><td>${esc(p.dex)}</td><td>${usd(p.reserve_usd)}</td><td>${usd(p.depth_usd)}</td><td>${p.fee_pct}% <span class="muted">${p.fee_source}</span></td><td>${usd(p.volume_24h_usd)}</td><td>${(p.created_at || '').slice(0, 10)}</td></tr>`).join('');
    const ex = r.excluded_pools ? `<p class="small"><b>${r.excluded_pools}</b> more pools list <b>${usd(r.excluded_reserve_usd)}</b> of reserve but pair this token with something you can't easily exit into, so they're left out. Largest: ${(r.excluded_top || []).map((p) => esc(p.name) + ' (' + usd(p.reserve_usd) + ')').join(', ')}.</p>` : '';
    const ms = r.max_size_usd || {};
    el.innerHTML = `<h3>${esc(r.label)} <span class="muted small">${esc(r.name || '')} · <code>${esc(r.mint)}</code></span></h3>
      <div class="grid2"><div>${curve(r)}<p class="small muted">Exit cost against sale size from the pool model, with the live router quote as a check point.</p></div>
      <div><ul class="small">
        <li>Mark ${r.price_usd} USD (${esc(r.mark_source || 'CoinGecko onchain price')})${r.onchain_vs_aggregated != null ? `; the onchain price differs by ${pct(r.onchain_vs_aggregated)}` : ''}</li>
        <li>Exit cost used in the totals: <b>${pct(r.exit_loss)}</b> (${esc(r.exit_source || '')})</li>
        <li>Largest sale at 1% / 2% / 5% impact: ${usd(ms['1%'])} / ${usd(ms['2%'])} / ${usd(ms['5%'])}</li>
        <li>Deepest exit pool holds ${pct(r.deepest_share, 0)} of usable depth; 24h exit-pool volume ${usd(r.volume_24h_usd)}</li>
        <li>Worst day in window ${pct(r.worst_day, 1)}; max drawdown ${pct(r.max_drawdown, 1)} over ${r.return_days ?? 0} daily returns</li>
        ${r.router && r.router.loss != null ? `<li>Router quote for ${r.router.amount} → ${usd(r.router.out_usdc)} USDC via ${esc((r.router.route || []).join(' → '))}; Jupiter price impact ${r.router.price_impact_pct.toFixed(3)}%</li>` : ''}
        ${s.found && s.decimals != null ? `<li>Solana mint account: decimals ${s.decimals}, supply ${Math.round(s.supply).toLocaleString()}, mint authority ${s.mint_authority ? '<code>' + esc(s.mint_authority.slice(0, 8)) + '…</code>' : 'none'}, freeze authority ${s.freeze_authority ? '<code>' + esc(s.freeze_authority.slice(0, 8)) + '…</code>' : 'none'}</li>` : ''}
      </ul>${(r.flags || []).map((f) => `<p class="small"><span class="flag">${f.code}</span> ${esc(f.text)}</p>`).join('')}</div></div>
      ${pools ? `<h3>Exit pools</h3><div class="tablewrap"><table><thead><tr><th>Pool</th><th>DEX</th><th>Reserve</th><th>Token-side depth</th><th>Fee</th><th>24h volume</th><th>Created</th></tr></thead><tbody>${pools}</tbody></table></div>` : ''}${ex}`;
  }

  // ---------- live data (keyless CoinGecko onchain API via GeckoTerminal, Jupiter quote, Solana RPC)
  let lastGT = 0;
  async function gt(path) {
    // The keyless API allows about 30 calls a minute; a blocked call can surface as a network error.
    for (let i = 0; i < 5; i++) {
      const wait = 2600 - (Date.now() - lastGT); if (wait > 0) await sleep(wait); lastGT = Date.now();
      let r;
      try { r = await fetch(GT + path, { headers: { accept: 'application/json' } }); } catch (e) { r = null; }
      if (!r || r.status === 429) { $('#progress').textContent = 'rate limited by the public API, waiting…'; await sleep(15000 + i * 5000); continue; }
      if (!r.ok) throw new Error('CoinGecko onchain HTTP ' + r.status);
      return r.json();
    }
    throw new Error('public API rate limit, try again in a minute');
  }
  async function mintFacts(mints) {
    try {
      const r = await fetch(RPC, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'getMultipleAccounts', params: [mints, { encoding: 'jsonParsed' }] }) });
      const j = await r.json(); const out = {};
      (j.result?.value || []).forEach((a, i) => {
        const info = a?.data?.parsed?.info; if (!info || a.data.parsed.type !== 'mint') return;
        out[mints[i]] = { found: true, program: a.owner, decimals: info.decimals, supply: Number(info.supply) / 10 ** info.decimals, mint_authority: info.mintAuthority, freeze_authority: info.freezeAuthority };
      });
      return out;
    } catch (e) { return {}; }
  }
  async function quote(r) {
    if (r.mint === USDC || r.decimals == null) return;
    const raw = BigInt(Math.round(r.amount * 10 ** Math.min(r.decimals, 9))) * 10n ** BigInt(Math.max(r.decimals - 9, 0));
    try {
      const q = await (await fetch(`${JUP}?inputMint=${r.mint}&outputMint=${USDC}&amount=${raw}&slippageBps=50`)).json();
      if (!q.outAmount) throw new Error(q.error || 'no route');
      const out = Number(q.outAmount) / 1e6, value = r.amount * r.price_usd;
      r.router = { amount: r.amount, out_usdc: out, loss: 1 - out / value, price_impact_pct: Number(q.priceImpactPct || 0) * 100, route: (q.routePlan || []).map((s) => s.swapInfo?.label) };
    } catch (e) { r.router = { amount: r.amount, error: String(e.message || e) }; }
  }
  async function livePosition(mint, amount, label, token, facts) {
    const r = { mint, amount, label: label || token?.symbol || mint.slice(0, 6), name: token?.name, symbol: token?.symbol, solana: facts[mint] || {} };
    if (!token || !token.price_usd) { r.error = 'CoinGecko has no onchain price for this mint.'; r.value_usd = 0; return r; }
    r.price_usd = Number(token.price_usd); r.mark_source = 'CoinGecko onchain price (live)';
    r.decimals = mint === WSOL ? 9 : (facts[mint]?.decimals ?? token.decimals);
    if (mint === USDC) { r.pools = []; return r; }
    const pools = [], excluded = [];
    for (const page of [1, 2, 3]) {
      $('#progress').textContent = `pools for ${r.label}…`;
      const d = await gt(`/networks/solana/tokens/${mint}/pools?page=${page}`);
      for (const p of d.data || []) {
        const a = p.attributes, rel = p.relationships;
        const base = rel.base_token.data.id.replace('solana_', ''), quote = rel.quote_token.data.id.replace('solana_', '');
        if (mint !== base && mint !== quote) continue;
        const other = mint === base ? quote : base;
        const item = { address: a.address, name: a.name, dex: rel.dex.data.id, reserve_usd: Number(a.reserve_in_usd || 0), depth_usd: M.depthUsd(a.reserve_in_usd), volume_24h_usd: Number(a.volume_usd?.h24 || 0), created_at: a.pool_created_at, pair: EXIT[other], fee_pct: 0.25, fee_source: 'assumed' };
        (EXIT[other] && other !== mint ? pools : excluded).push(item);
      }
      if (pools.length >= 3 || (d.data || []).length < 20) break;
    }
    r.pools = pools.filter((p) => p.reserve_usd >= 100).sort((a, b) => b.depth_usd - a.depth_usd);
    r.excluded_pools = excluded.length; r.excluded_reserve_usd = excluded.reduce((s, p) => s + p.reserve_usd, 0);
    r.excluded_top = [...excluded].sort((a, b) => b.reserve_usd - a.reserve_usd).slice(0, 3);
    if (r.pools.length) {
      $('#progress').textContent = `price history for ${r.label}…`;
      try {
        const o = await gt(`/networks/solana/pools/${r.pools[0].address}/ohlcv/day?limit=31&currency=usd&token=${mint}`);
        r.candles = o.data.attributes.ohlcv_list.sort((a, b) => a[0] - b[0]).map((c) => [c[0], c[4]]);
      } catch (e) { r.candles = []; }
      r.deepest_pool_age_days = r.pools[0].created_at ? (Date.now() - Date.parse(r.pools[0].created_at)) / 864e5 : null;
    }
    $('#progress').textContent = `router quote for ${r.label}…`;
    await quote(r);
    return r;
  }
  async function liveTokens(mints) {
    const d = await gt(`/networks/solana/tokens/multi/${mints.join(',')}`);
    const t = {}; for (const x of d.data || []) t[x.attributes.address] = x.attributes; return t;
  }
  async function refreshLive() {
    $('#live').disabled = true;
    try {
      const mints = rows.map((r) => r.mint);
      const [tokens, facts] = await Promise.all([liveTokens(mints), mintFacts(mints)]);
      const out = []; let fresh = 0;
      for (const r of rows) {
        try { out.push(await livePosition(r.mint, r.amount, r.label, tokens[r.mint], facts)); fresh++; } catch (e) { out.push({ ...r, live_error: String(e.message || e) }); }
      }
      rows = out; rows.forEach(recompute); rows.sort((a, b) => b.value_usd - a.value_usd);
      modeText = `Live data, ${new Date().toLocaleString()}` + (fresh < rows.length ? ` (${fresh} of ${rows.length} refreshed; the rest kept from the previous data)` : ''); $('#progress').textContent = '';
      render();
    } finally { $('#live').disabled = false; }
  }

  document.addEventListener('input', (e) => {
    const i = e.target.dataset.a; if (i == null) return;
    const v = Number(e.target.value); if (!(v >= 0)) return;
    rows[i].amount = v; recompute(rows[i]);
    const pos = e.target.selectionStart; render();
    const el = document.querySelector(`input[data-a="${i}"]`); if (el) { el.focus(); el.setSelectionRange(pos, pos); }
  });
  document.addEventListener('click', async (e) => {
    const q = e.target.dataset.q;
    if (q != null) { e.stopPropagation(); e.target.disabled = true; await quote(rows[q]); recompute(rows[q]); render(); return; }
    if (e.target.tagName === 'INPUT') return;
    const tr = e.target.closest('#tbl tbody tr'); if (tr) { selected = Number(tr.dataset.i); render(); }
  });
  $('#live').addEventListener('click', refreshLive);
  $('#add').addEventListener('submit', async (e) => {
    e.preventDefault();
    const mint = $('#addMint').value.trim(), amount = Number($('#addAmt').value);
    if (!(amount > 0)) return;
    const btn = e.target.querySelector('button'); btn.disabled = true;
    try {
      const [tokens, facts] = await Promise.all([liveTokens([mint]), mintFacts([mint])]);
      const r = await livePosition(mint, amount, null, tokens[mint], facts); recompute(r);
      rows.push(r); selected = rows.length - 1; $('#progress').textContent = ''; render();
    } catch (err) { $('#progress').textContent = 'Could not load that mint: ' + (err.message || err); }
    finally { btn.disabled = false; }
  });

  fetch('data/snapshot.json').then((r) => r.json()).then((snap) => {
    rows = snap.positions.map((r) => ({ ...r, router: r.router && r.router.loss != null ? { ...r.router, amount: r.amount } : r.router }));
    rows.forEach(recompute);
    modeText = `Recorded snapshot, ${snap.generated_at.replace('T', ' ').replace('Z', ' UTC')} (CoinGecko API, Solana mainnet, Jupiter)`;
    const q = new URLSearchParams(location.search); selected = q.has('t') ? rows.findIndex((r) => r.label === q.get('t')) : 0;
    if (selected < 0) selected = 0;
    render();
  });
})();
