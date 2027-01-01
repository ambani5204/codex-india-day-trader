/* The screens. Display only: they read what the page has already loaded (_data, allDays, TradeReport) and never fetch,
   send an order or change a record. */
const LightUI = (() => {
  'use strict';
  const VERSION = '2027.1.1.195', FRESH = 90;                 // seconds: the engine sends a price every 15 s and the app reads once a minute
  const T = TradeReport, E = T.escape, $ = id => document.getElementById(id);
  const state = { tab: 'home', index: 'All', strategy: '', reason: '', day: '', sort: 'net', shown: 40, month: '', dialog: null };
  let root, dialog, body, from = null, painted = {}, _openPos = [];

  // ---------- words and numbers ----------
  const signed = (n, dp = 2) => T.number(n) === null ? 'Not available' : (n < 0 ? '−' : n > 0 ? '+' : '') + rupee(Math.abs(n), dp);
  const rupee = (n, dp = 2) => T.number(n) === null ? 'Not available' : '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  const tone = n => n > 0 ? 'gain' : n < 0 ? 'loss' : '';
  const num = v => v === '' || v == null || !Number.isFinite(Number(v)) ? null : Number(v);
  const NAMES = { S1: 'ORB', S2: 'Supertrend', S3: 'UT Bot', S4: 'Buffer', S5: 'SMA + RSI', S6: 'RSI scanner', S7: 'Reversal', S8: 'EMA 9/15', S9: 'Three candle', S10: 'ST1', S11: 'NIFTY reversal', S12: 'ST1 V2' };
  const code = s => (T.family(s).match(/^S\d+/) || ['Unassigned'])[0];
  const title = s => { const c = code(s); return NAMES[c] ? c + ' ' + NAMES[c] : c === 'Unassigned' ? 'Unassigned' : c; };
  const REASONS = { SL: 'Stop', STOP: 'Stop', TP: 'Target', TARGET: 'Target', TRAIL: 'Trailing stop', EOD: 'Day end', MANDATORY_EOD_EXIT: 'Day end', TIME_EXIT: 'Time', REVERSE: 'Opposite signal', SIGNAL_TURNED: 'Opposite signal', INDEX_STOP: 'Index stop', INDEX_TARGET: 'Index target', INDEX_BREAKEVEN: 'Index stop at entry', INDEX_TRAIL: 'Index trailing stop', MANUAL: 'Manual' };
  const why = r => REASONS[String(r || '').toUpperCase()] || (r ? String(r).replace(/_/g, ' ').toLowerCase().replace(/^./, c => c.toUpperCase()) : 'Not recorded');
  const contract = s => { const u = optUnder(s), m = String(s || '').match(/_(\d{3,6})_.*?(CE|PE)$/i); return m ? `${u} ${Number(m[1]).toLocaleString('en-IN')} ${m[2].toUpperCase()}` : trimSym(s) || 'Unknown contract'; };
  const when = t => { const d = new Date(t || ''); return Number.isNaN(d.getTime()) ? (/^\d\d:\d\d/.test(String(t || '')) ? String(t).slice(0, 5) : '') : d.toLocaleTimeString('en-IN', { timeZone: IST, hour: '2-digit', minute: '2-digit', hour12: false }); };
  const clock = t => { const d = new Date(t || ''); return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('en-IN', { timeZone: IST, hour12: false }); };
  const ago = s => s < 0 ? 'just now' : s < 90 ? Math.round(s) + ' s ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : s < 172800 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' days ago';
  const age = t => { const ms = Date.parse(t || ''); return Number.isFinite(ms) ? (Date.now() - ms) / 1000 : null; };
  const icon = { home: 'M3 10 12 3l9 7v10h-6v-6H9v6H3z', trades: 'M6 3h12a2 2 0 0 1 2 2v16l-4-2-4 2-4-2-4 2V5a2 2 0 0 1 2-2zM8 8h8M8 12h6', strategies: 'm2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5', insights: 'M4 20v-8M10 20V4M16 20V9M22 20H2', menu: 'M4 7h16M4 12h16M4 17h16', back: 'm15 5-7 7 7 7', down: 'm5 9 7 7 7-7' };
  const svg = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${icon[n]}"/></svg>`;
  const kv = rows => `<div class="l-card l-list">${rows.filter(Boolean).map(([k, v, c]) => `<div class="kv"><span class="soft">${E(k)}</span><span class="${c || ''}">${v}</span></div>`).join('')}</div>`;

  // ---------- the same records every screen uses ----------
  function rows(days) {
    return days.flatMap(d => T.project(d).records.filter(r => r.status === 'CLOSED').map(r => ({ ...r, date: d.date, under: optUnder(r.symbol) })))
      .sort((a, b) => b.date.localeCompare(a.date) || (Date.parse(b.exit_at) || 0) - (Date.parse(a.exit_at) || 0) || String(b.exit_at).localeCompare(String(a.exit_at)) || String(a.trade_id).localeCompare(String(b.trade_id)));
  }
  const inRange = () => rows(daysInRange()).filter(r => state.index === 'All' || r.under === state.index);
  const total = R => Math.round(R.reduce((n, r) => n + (T.number(r.net_pnl) ?? 0), 0) * 100) / 100;
  const unknown = R => R.filter(r => T.number(r.net_pnl) === null).length;
  const winRate = R => { const k = R.filter(r => T.number(r.net_pnl) !== null); return k.length ? (100 * k.filter(r => r.net_pnl > 0).length / k.length).toFixed(1) + '%' : 'No trades'; };
  const sumOf = (R, f) => R.every(r => T.number(r[f]) !== null) ? R.reduce((n, r) => n + r[f], 0) : null;
  const group = (R, f) => { const m = new Map(); for (const r of R) { const k = f(r); m.has(k) ? m.get(k).push(r) : m.set(k, [r]); } return [...m]; };
  const NEW_RULES = '2027-01-04', CHANGED = ['S1', 'S2', 'S3', 'S4', 'S5', 'S7', 'S8', 'S9', 'S10', 'S12'];

  // ---------- a price is fresh, late, or missing; never zero and never the entry price ----------
  function quote(p) {
    const ltp = num(p.ltp), a = age(p.quote_at);
    if (ltp === null || a === null) return { kind: 'none' };
    return { kind: a > FRESH ? 'late' : 'fresh', ltp, bid: num(p.bid), net: num(p.unrealized_pnl), age: a, at: p.quote_at };
  }
  function session() {
    if (waiting() && !_connected) return { text: 'Loading', css: '' };
    const d = _data, [label, kind] = d ? sessionPresentation(d) : ['NO DATA', 'off'];
    const words = { 'RUNNING': 'Running', 'WARMING UP': 'Starting', 'ENDED': 'Session ended', 'NOT STARTED': 'Not started', 'OFFLINE': 'Offline', 'STALE DATA': 'Engine delayed', 'RECOVERY REQUIRED': 'Needs a check', 'UNCONFIRMED': 'Not confirmed', 'NO DATA': 'No data' };
    return { text: words[label] || label, css: kind === 'live' ? 'live' : label === 'RECOVERY REQUIRED' ? 'bad' : kind === 'stale' || label === 'OFFLINE' ? 'late' : '', live: kind === 'live', check: label === 'RECOVERY REQUIRED', ended: label === 'ENDED' };
  }

  // ---------- first start: grey shapes in the size of the real thing, never a blank or a wrong "no trades" ----------
  const waiting = () => _loading && _n === 1 && !(_hist && _hist.days);
  const bar = (w, h) => `<i class="l-sk" style="width:${w};height:${h}px"></i>`;
  const skRows = n => `<div class="l-card l-list">${`<div><span>${bar('128px', 17)}${bar('92px', 13)}</span><span>${bar('76px', 17)}</span></div>`.repeat(n)}</div>`;
  const loading = html => `<div aria-busy="true"><p class="l-sr" role="status">Loading your trades</p><div aria-hidden="true">${html}</div></div>`;
  const nothing = (text, button = '') => `<div class="l-card l-empty">${text}${button}</div>`;
  const offline = () => nothing('<b>Could not reach the cloud.</b><br>Check your internet, then try again.', '<button class="l-btn" data-go="again">Try again</button>');
  const noData = () => !_connected && !allDays().length;
  const noTrades = () => nothing('No trades in these dates.', _range === 'all' && state.index === 'All' ? '' : '<button class="l-btn quiet" data-go="everything">Show all trades</button>');

  // ---------- screens ----------
  function home() {
    const s = session(), today = todayReport(), open = today ? today.unresolved_positions : [], q = open.map(quote);
    const days = allDays().filter(d => T.project(d).trades > 0 || T.project(d).records.length), last = days[days.length - 1], shown = today && (today.records.length || s.live) ? today : last, old = shown && shown.date !== todayIST();
    _openPos = open;
    if (waiting() && !(today && (today.records.length || s.live))) return loading(`<p class="l-sub">${bar('96px', 18)}</p><section class="l-sum l-sksum"></section><div class="l-sec"><h2>Open positions</h2></div><div class="l-card l-empty">${bar('60%', 19)}${bar('70%', 19)}</div><div class="l-sec"><h2>Last exits</h2></div>${skRows(4)}`);
    if (noData()) return offline();
    const closed = shown ? rows([shown]) : [], done = total(closed), lost = unknown(closed), valued = q.filter(x => x.net !== undefined && x.net !== null && x.kind !== 'none'), late = q.some(x => x.kind === 'late'), missing = open.length - valued.length;
    let h = `<p class="l-sub">${shown ? E(fmtDay(shown.date)) + (old ? ', last recorded session' : '') : 'No recorded session yet'}${s.live || open.length ? '' : '. No live prices while no trade is open.'}</p>`;
    if (shown) {
      const openNet = valued.reduce((n, x) => n + x.net, 0), all = open.length ? (missing ? null : done + openNet) : done;
      const label = lost ? 'Known net only, some results are missing' : open.length ? (missing ? 'Realised net. Open trades have no price yet' : late ? 'Last estimated net P&L' : 'Estimated net P&L') : 'Net P&L after charges';
      const value = all === null ? done : all, gross = sumOf(closed, 'gross_pnl'), fee = sumOf(closed, 'charges');
      h += `<section class="l-sum" aria-label="Result"><div class="lab">${label}</div><div class="big">${signed(value)}</div><dl>`
        + (open.length ? `<div><dt>Realised</dt><dd>${signed(done)}</dd></div><div><dt>Open trades</dt><dd>${missing ? 'Waiting' : signed(openNet)}</dd></div><div><dt>Closed trades</dt><dd>${closed.length}</dd></div>`
          : `<div><dt>Gross</dt><dd>${signed(gross)}</dd></div><div><dt>Charges</dt><dd>${rupee(fee)}</dd></div><div><dt>Wins</dt><dd>${closed.filter(r => r.net_pnl > 0).length} of ${closed.length}</dd></div>`) + '</dl>'
        + (open.length && late ? '<p>Some prices are old, so this is an old estimate.</p>' : '') + '</section>';
    }
    if (s.check) h += `<div class="l-card l-empty loss" role="alert">A trade is still open after its session. It has no recorded exit. This needs a check.</div>`;
    h += `<div class="l-sec"><h2>Open positions</h2><span class="soft">${open.length}</span></div>`;
    h += open.length ? `<div class="l-grid">${open.map((p, i) => card(p, q[i], i)).join('')}</div>` : nothing(s.live ? 'No open trade right now.<br>A new trade shows here by itself.' : 'All positions are closed.<br>Trading starts next market day, 9:15.');
    if (closed.length) h += `<div class="l-sec"><h2>Last exits</h2><button class="l-link" data-go="session" data-v="${shown.date}">See all ${closed.length}</button></div><div class="l-card l-list">${closed.slice(0, 4).map(r => row(r)).join('')}</div>`;
    return h;
  }
  function levels(p) {
    const x = T.indexExit(p); if (x) return { index: true, stop: x.stop, target: x.target };
    return { index: false, sl: num(p.sl), tp: num(p.tp) };
  }
  function ageText(q) { return q.kind === 'late' ? `Old price, ${ago(q.age)}` : `${clock(q.at)} IST, ${ago(q.age)}`; }
  function card(p, q, i) {
    const l = levels(p), bad = p.status !== 'OPEN', moved = (p.stop_updates || []).filter(u => !_stopRejected(u)).length;
    const px = q.kind === 'none' ? `<span class="ltp none"><small>Option price</small><b>Waiting for price</b></span>` : `<span class="ltp ${q.kind === 'late' ? 'old' : ''}" data-q="${E(q.at)}"><small>${q.kind === 'late' ? 'Last known price' : 'Option price'}</small><b>${rupee(q.ltp)}</b></span>`;
    let bar = '', hit = '';
    if (!l.index && q.kind !== 'none' && l.sl !== null && l.tp !== null && l.tp > l.sl) {
      bar = `<div class="l-bar ${q.kind === 'late' ? 'old' : ''}" aria-hidden="true"><i style="left:${Math.max(0, Math.min(100, 100 * (q.ltp - l.sl) / (l.tp - l.sl))).toFixed(1)}%"></i></div>`;
      if (q.ltp <= l.sl) hit = 'Price is at or below the stop. No exit is recorded yet.'; else if (q.ltp >= l.tp) hit = 'Price is at or above the target. No exit is recorded yet.';
    }
    return `<button class="l-card l-pos" data-open="position" data-v="${i}"><div class="l-two"><div><div class="l-name">${E(contract(p.symbol))}</div><div class="l-meta">${E(title(p.strategy))}<br>${E(optExpiry(p.symbol))} expiry, ${E(p.qty ?? '?')} qty</div></div><div>${bad ? '<div class="l-amt loss">Needs a check</div>' : q.net == null ? '<div class="l-meta">P&L waiting<br>for price</div>' : `<div class="l-amt ${q.kind === 'late' ? 'late' : tone(q.net)}">${signed(q.net)}</div><div class="l-meta">${q.kind === 'late' ? 'old estimate' : 'if sold now'}</div>`}</div></div>`
      + `<div class="l-px">${px}<span><small>Entry</small><b>${rupee(num(p.entry))}</b></span>` + (l.index ? '' : `<span><small>Stop${moved ? ', moved' : ''}</small><b>${rupee(l.sl)}</b></span><span><small>Target</small><b>${rupee(l.tp)}</b></span>`) + '</div>' + bar
      + (l.index ? `<p class="l-note">Exit is on the index. Stop: ${E(l.stop)}. Target: ${E(l.target)}.</p>` : '') + (hit ? `<p class="l-note late">${hit}</p>` : '')
      + `<p class="l-note ${q.kind === 'late' ? 'late' : ''}" ${q.at ? `data-age="${E(q.at)}"` : ''}>${q.kind === 'none' ? 'No price has arrived for this contract.' : ageText(q)}</p></button>`;
  }
  const row = (r, date) => `<button data-open="trade" data-v="${E(r.date + '|' + (r.trade_id || r._observation_key || r.exit_at))}"><span><span class="l-name">${E(contract(r.symbol))}</span><br><span class="l-meta">${date ? E(fmtDayShort(r.date)) + ', ' : ''}${E(when(r.exit_at) || 'no time')}, ${E(code(r.strategy))}, ${E(why(r.exit_reason))}</span></span><span class="l-amt ${tone(r.net_pnl)}">${signed(r.net_pnl)}</span></button>`;

  const RANGES = { today: 'Today', yday: 'Yesterday', week: 'This week', month: 'This month', lastmonth: 'Last month', fy: 'This financial year', all: 'All dates', custom: 'Custom dates' };
  function controls(extra = '') {
    const chip = (o, t, hot) => `<button class="l-chip ${hot ? 'on' : ''}" data-open="${o}" aria-haspopup="dialog">${E(t)}${svg('down')}</button>`;
    return `<div class="l-ctl">${chip('range', _range === 'custom' ? rangeText() : RANGES[_range], _range !== 'all')}${chip('index', state.index === 'All' ? 'All indices' : state.index, state.index !== 'All')}${extra}</div>`;
  }
  function trades() {
    if (waiting()) return controls() + loading(`<div class="l-sec" style="margin-top:4px"><h2>Trades</h2></div><div class="l-day">${bar('84px', 18)}</div>${skRows(8)}`);
    if (noData()) return offline();
    let R = inRange(); const f = state.strategy || state.reason || state.day;
    R = R.filter(r => (!state.strategy || code(r.strategy) === state.strategy) && (!state.reason || why(r.exit_reason) === state.reason) && (!state.day || r.date === state.day));
    const noExit = daysInRange().flatMap(d => d.date === todayIST() && !session().check ? [] : T.project(d).records.filter(r => r.status !== 'CLOSED').map(r => ({ ...r, date: d.date }))).filter(r => state.index === 'All' || optUnder(r.symbol) === state.index);
    let h = controls(`<button class="l-chip ${f ? 'on' : ''}" data-open="filter" aria-haspopup="dialog">${f ? E([state.day && fmtDayShort(state.day), state.strategy, state.reason].filter(Boolean).join(', ')) : 'Filter'}${svg('down')}</button>${f ? '<button class="l-chip" data-go="clear">Clear</button>' : ''}`);
    h += `<div class="l-sec" style="margin-top:4px"><h2>${R.length} trade${R.length === 1 ? '' : 's'}</h2><span class="l-amt ${tone(total(R))}">${R.length ? signed(total(R)) : ''}</span></div>`;
    if (unknown(R)) h += `<p class="l-note late">${unknown(R)} of these have no recorded result and are not in the total.</p>`;
    if (!f && noExit.length) h += `<details><summary class="late">${noExit.length} more without a confirmed exit, not in the total</summary><div class="l-card l-list">${noExit.map(r => `<div><span><span class="l-name">${E(contract(r.symbol))}</span><br><span class="l-meta">${E(fmtDayShort(r.date))}, ${E(code(r.strategy))}</span></span><span class="late">${r.conflicting_records?.length ? 'Records differ' : 'No exit'}</span></div>`).join('')}</div></details>`;
    if (!R.length) return h + (f ? nothing('No trades match this filter.', '<button class="l-btn quiet" data-go="clear">Clear filter</button>') : noTrades());
    const byDay = group(R, r => r.date), part = group(R.slice(0, state.shown), r => r.date);
    for (const [d, list] of part) h += `<div class="l-day"><span>${E(fmtDay(d))}</span><span>${signed(total(byDay.find(x => x[0] === d)[1]))}</span></div><div class="l-card l-list">${list.map(r => row(r)).join('')}</div>`;
    return h + (R.length > state.shown ? `<button class="l-btn quiet" data-go="more">Show ${Math.min(40, R.length - state.shown)} more of ${R.length - state.shown}</button>` : '');
  }
  const SORTS = { net: 'By net', trades: 'By trades', win: 'By win rate', name: 'By number' };
  function strategies() {
    if (waiting()) return controls() + loading(skRows(8));
    if (noData()) return offline();
    const G = group(inRange(), r => code(r.strategy)).map(([id, R]) => ({ id, R, net: total(R), win: parseFloat(winRate(R)) || 0, n: +id.slice(1) || 99 }));
    G.sort((a, b) => state.sort === 'trades' ? b.R.length - a.R.length : state.sort === 'win' ? b.win - a.win : state.sort === 'name' ? a.n - b.n : b.net - a.net);
    let h = controls(`<button class="l-chip" data-go="sort" aria-label="Change order, now ${SORTS[state.sort].toLowerCase()}">${SORTS[state.sort]}</button>`);
    if (!G.length) return h + noTrades();
    h += `<div class="l-card l-list">${G.map(g => `<button data-open="strategy" data-v="${E(g.id)}"><span><span class="l-name">${E(title(g.R[0].strategy))}</span><br><span class="l-meta">${g.R.length} trades, ${winRate(g.R)} won</span></span><span class="l-amt ${tone(g.net)}">${signed(g.net)}</span></button>`).join('')}</div>`;
    return h + '<p class="l-note">Recorded paper results only. Ten strategies use new rules from 4 January 2027, so older results are from the old rules. Tests and past-data results are not in this app.</p>';
  }
  function insights() {
    if (waiting()) return controls() + loading(`<div class="l-card l-chart">${bar('60%', 40)}${bar('100%', 158)}</div><div class="l-sec"><h2>Trades in numbers</h2></div>${skRows(3)}`);
    if (noData()) return offline();
    const R = inRange(), D = group(R, r => r.date).map(([d, L]) => ({ d, n: L.length, net: total(L) })).sort((a, b) => a.d.localeCompare(b.d)); let h = controls();
    if (!D.length) return h + noTrades();
    let run = 0, top = 0, fall = 0; const pts = [0]; for (const x of D) { run += x.net; pts.push(run); top = Math.max(top, run); fall = Math.max(fall, top - run); }
    const net = total(R), best = [...D].sort((a, b) => b.net - a.net), W = 340, H = 120, lo = Math.min(...pts), hi = Math.max(...pts), X = i => 4 + i * (W - 8) / (pts.length - 1), Y = v => 6 + (H - 12) * (hi - v) / (hi - lo || 1), line = pts.map((v, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(v).toFixed(1)).join('');
    h += `<section class="l-card l-chart"><div class="l-two"><div><div class="l-meta">Net P&L</div><div class="l-amt ${tone(net)}" style="font-size:1.75rem;white-space:normal">${signed(net)}</div></div><div class="l-meta">${R.length} trades<br>${winRate(R)} won<br>${D.length} day${D.length === 1 ? '' : 's'}</div></div>`
      + (D.length > 1 ? `<svg class="c" viewBox="0 0 ${W} ${H}" role="img" aria-label="Running total from zero to ${E(signed(net))} over ${D.length} days"><path d="M4 ${Y(0).toFixed(1)}H${W - 4}" stroke="#abb8d4"/><path d="${line}L${X(pts.length - 1)} ${H}L4 ${H}Z" fill="#2455e9" opacity=".1"/><path d="${line}" fill="none" stroke="#2455e9" stroke-width="2.5" stroke-linejoin="round"/></svg><div class="l-two l-meta"><span>${E(fmtDayShort(D[0].d))}</span><span>${E(fmtDayShort(D[D.length - 1].d))}</span></div>` : '<p class="l-note">A chart needs at least two days.</p>') + '</section>';
    const W1 = R.filter(r => r.net_pnl > 0), L1 = R.filter(r => r.net_pnl < 0), gp = total(W1), gl = -total(L1), all = unknown(R) ? null : 1, m = T.metrics(daysInRange());
    h += '<div class="l-sec"><h2>Trades in numbers</h2></div>' + kv([['Average win', all && W1.length ? signed(gp / W1.length) : 'Not available', all && W1.length ? 'gain' : 'soft'], ['Average loss', all && L1.length ? signed(-gl / L1.length) : 'Not available', all && L1.length ? 'loss' : 'soft'], ['Won for each ₹1 lost', all && gl > 0 ? rupee(gp / gl) : 'Not available']]);
    if (m.partial) h += '<p class="l-note late">Some days in these dates have missing or different records. Read Data coverage below.</p>';
    const few = 'Too few days'; h += '<div class="l-sec"><h2>How steady is it?</h2></div>' + kv([['Biggest fall, day close', rupee(fall)], ['Best day, ' + fmtDayShort(best[0].d), signed(best[0].net), tone(best[0].net)], ['Without the best day', D.length > 1 ? signed(net - best[0].net) : few, D.length > 1 ? tone(net - best[0].net) : 'soft'], ['Without the best two days', D.length > 2 ? signed(net - best[0].net - best[1].net) : few, D.length > 2 ? tone(net - best[0].net - best[1].net) : 'soft'], ['Worst day, ' + fmtDayShort(best[best.length - 1].d), signed(best[best.length - 1].net), tone(best[best.length - 1].net)]]);
    h += calendar(D) + `<div class="l-sec"><h2>Each day</h2><span class="soft">${D.filter(x => x.net > 0).length} of ${D.length} made money</span></div><div class="l-card l-list">${[...D].reverse().map(x => `<button data-go="day" data-v="${x.d}"><span><span class="l-name">${E(fmtDay(x.d))}</span><br><span class="l-meta">${x.n} trades</span></span><span class="l-amt ${tone(x.net)}">${signed(x.net)}</span></button>`).join('')}</div>`;
    const c = T.notice(daysInRange()); return h + `<details><summary>Running total as a table</summary><div class="l-card" style="padding:4px 12px"><table><thead><tr><th>Day</th><th>Net</th><th>Running total</th></tr></thead><tbody>${D.map((x, i) => `<tr><td>${E(fmtDayShort(x.d))}</td><td>${signed(x.net)}</td><td>${signed(pts[i + 1])}</td></tr>`).join('')}</tbody></table></div></details><details><summary>Data coverage</summary><p class="l-note">${E(c)}</p></details>`;
  }
  function calendar(D) {
    const days = new Map(D.map(x => [x.d, x])), first = D[0].d.slice(0, 7), last = D[D.length - 1].d.slice(0, 7), m = state.month >= first && state.month <= last ? state.month : last;
    const [y, mo] = m.split('-').map(Number), lead = (new Date(Date.UTC(y, mo - 1, 1)).getUTCDay() + 6) % 7, n = new Date(Date.UTC(y, mo, 0)).getUTCDate(), name = new Date(Date.UTC(y, mo - 1, 1)).toLocaleDateString('en-IN', { month: 'long', year: 'numeric', timeZone: 'UTC' });
    const step = k => { const d = new Date(Date.UTC(y, mo - 1 + k, 1)).toISOString().slice(0, 7); return d < first || d > last ? '' : d; }, nav = (k, t, c) => `<button class="l-menu ${c}" data-go="month" data-v="${step(k)}" aria-label="${t}" ${step(k) ? '' : 'disabled'}>${svg('back')}</button>`;
    let c = ''; for (let i = 1; i <= n; i++) { const d = `${m}-${String(i).padStart(2, '0')}`, x = days.get(d); c += x ? `<button class="${tone(x.net)}" data-go="day" data-v="${d}" aria-label="${E(fmtDay(d))}, ${signed(x.net)}, ${x.n} trades"${i === 1 ? ` style="grid-column-start:${lead + 1}"` : ''}><span>${i}</span><b>${fmtShort(x.net).replace('₹', '')}</b></button>` : `<div${i === 1 ? ` style="grid-column-start:${lead + 1}"` : ''}><span>${i}</span></div>`; }
    return `<div class="l-sec"><h2>Calendar</h2></div><div class="l-card l-cal"><div class="l-two">${nav(-1, 'Earlier month', '')}<span class="l-name">${E(name)}</span>${nav(1, 'Later month', 'next')}</div><div class="g" aria-hidden="true">${['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map(x => `<small>${x}</small>`).join('')}</div><div class="g">${c}</div></div>`;
  }
  const VIEWS = { home: ['AlgoBani', home], trades: ['Trades', trades], strategies: ['Strategies', strategies], insights: ['Insights', insights] };

  // ---------- full-screen details ----------
  const timeline = r => { const n = [...(r.stop_updates || [])].filter(u => !_stopRejected(u)); return n.length ? `<div class="l-sec"><h2>Stop moves</h2><span class="soft">${n.length}</span></div>` + kv(n.map(u => [clock(u.at || u.timestamp || u.ts), `${rupee(num(u.old_sl))} to ${rupee(num(u.new_sl))}`])) : ''; };
  const STEPS = { OPEN: 'Bought', ENTRY: 'Bought', CLOSE: 'Sold', EXIT: 'Sold', SL_UPDATE: 'Stop moved', TRAIL: 'Stop moved', TRAIL_SL: 'Stop moved' };
  const events = r => { const V = (r.event_timeline || []).map(e => [String(e.action || e.event || e.type || 'Event').toUpperCase(), e]), t = e => e.at || e.timestamp || e.ts, no = (r.stop_updates || []).filter(_stopRejected);
    return (V.length ? '<div class="l-sec"><h2>What happened</h2></div>' + kv(V.map(([a, e]) => [clock(t(e)) || 'No time', E(STEPS[a] || why(a)) + (num(e.price ?? e.entry_price ?? e.exit_price) === null ? '' : ' at ' + rupee(num(e.price ?? e.entry_price ?? e.exit_price)))])) : '')
      + (no.length ? `<p class="l-note late">${no.length} stop move${no.length > 1 ? 's were' : ' was'} recorded but not used: ${E([...new Set(no.map(u => _stopWhy(u) || 'no reason recorded'))].join(', ').replace(/_/g, ' ').toLowerCase())}.</p>` : ''); };
  const original = r => { const u = (r.stop_updates || []).filter(x => !_stopRejected(x))[0]; return u ? num(u.old_sl) : null; };
  const pages = {
    position(i) {
      const p = _openPos[+i]; if (!p) return ['Position', '<div class="l-card l-empty">This trade is no longer open. See it under Trades.</div>'];
      const q = quote(p), l = levels(p), e = num(p.entry), n = num(p.qty), gross = q.bid != null && e !== null && n !== null ? (q.bid - e) * n : null, o = original(p), d = _data || {}, a = age(d.heartbeat_at);
      return [contract(p.symbol), kv([['Price status', q.kind === 'none' ? 'Waiting for price' : q.kind === 'late' ? 'Old price' : 'Fresh', q.kind === 'fresh' ? 'gain' : 'late'], q.at && ['Price time', `${clock(q.at)} IST, <span data-age-only="${E(q.at)}">${ago(q.age)}</span>`], ['Option price, last traded', rupee(q.ltp ?? null)], ['Price if sold now (bid)', rupee(q.bid ?? null)]])
        + '<div class="l-sec"><h2>Trade</h2></div>' + kv([['Strategy', E(title(p.strategy))], ['Rules', CHANGED.includes(code(p.strategy)) ? 'New, from 4 January 2027' : 'Not changed'], ['Entry', `${rupee(e)} at ${E(when(p.time) || '?')}`], ['Quantity', E(p.qty ?? 'Not recorded')], ['Expiry', E(optExpiry(p.symbol))], ['Stop', l.index ? E(l.stop) : rupee(l.sl)], !l.index && o !== null && ['First stop', rupee(o)], ['Target', l.index ? E(l.target) : rupee(l.tp)]])
        + '<div class="l-sec"><h2>Estimated result if sold now</h2></div>' + kv([['Before charges', signed(gross), tone(gross)], ['Charges, estimated', gross !== null && q.net != null ? rupee(gross - q.net) : 'Not available'], ['Net', signed(q.net ?? null), q.kind === 'late' ? 'late' : tone(q.net)]])
        + `<p class="l-note">${l.index ? 'This trade leaves when the index reaches its level, so there is no stop price on the option. ' : ''}An exit counts only when it is recorded. Engine last seen ${a === null ? 'at an unknown time' : ago(a)}.</p>` + timeline(p) + events(p)];
    },
    trade(v) {
      const [d, id] = [v.slice(0, 10), v.slice(11)], r = rows(allDays().filter(x => x.date === d)).find(x => String(x.trade_id || x._observation_key || x.exit_at) === id); if (!r) return ['Trade', '<div class="l-card l-empty">This trade is not in the loaded records.</div>'];
      const part = num(r.quantity), x = T.indexExit({ ...r, entry: r.entry_price, tp: r.target });
      return [contract(r.symbol), kv([['Net P&L', signed(r.net_pnl), tone(r.net_pnl)], ['Before charges', signed(r.gross_pnl), tone(r.gross_pnl)], ['Charges', rupee(r.charges)]]) + '<div class="l-sec"><h2>Trade</h2></div>'
        + kv([['Date', E(fmtDay(r.date))], ['Strategy', E(title(r.strategy))], ['Entry', `${rupee(r.entry_price)} at ${E(when(r.entry_at) || '?')}`], ['Exit', `${rupee(r.exit_price)} at ${E(when(r.exit_at) || '?')}`], ['Exit reason', E(why(r.exit_reason))], ['Recorded as', E(r.exit_reason || 'Not recorded')], x && ['Exit rule', E(`Stop: ${x.stop}. Target: ${x.target}`)], ['Quantity', E(part ?? 'Not recorded')], ['Expiry', E(optExpiry(r.symbol))], ['Original rule name', E(r.strategy)], ['Source', r.provenance?.inferred ? 'Recovered record' : r.legacy ? 'Older record' : 'Main engine'], ['Trade ID', E(r.trade_id || 'Not recorded')]]) + timeline(r) + events(r)];
    },
    strategy(id) {
      const R = inRange().filter(r => code(r.strategy) === id); if (!R.length) return [id, '<div class="l-card l-empty">No trades in these dates.</div>'];
      const line = (n, L) => [`${n}, ${L.length} trades`, signed(total(L)), tone(total(L))], old = R.filter(r => r.date < NEW_RULES), fresh = R.filter(r => r.date >= NEW_RULES), net = total(R);
      return [title(R[0].strategy), `<p class="l-sub">${E(rangeText())}${state.index === 'All' ? '' : ', ' + state.index}</p>` + kv([['Net P&L', signed(net), tone(net)], ['Trades', R.length], ['Won', winRate(R)], ['Net per trade', signed(Math.round(100 * net / R.length) / 100), tone(net)], ['Before charges', signed(sumOf(R, 'gross_pnl'))], ['Charges', rupee(sumOf(R, 'charges'))]])
        + (CHANGED.includes(id) ? '<div class="l-sec"><h2>Old and new rules</h2></div>' + kv([line('Before 4 January 2027', old), line('New rules', fresh)]) : '')
        + '<div class="l-sec"><h2>Recorded rule names</h2></div>' + kv(group(R, r => r.strategy).map(([n, L]) => line(n, L))) + '<p class="l-note">Reasons for trades that were not taken are not sent to the app.</p>' + `<button class="l-btn" data-go="strategy" data-v="${E(id)}">Show these trades</button>`];
    },
    range() { return ['Choose dates', `<div class="l-card l-list">${Object.entries(RANGES).filter(([k]) => k !== 'custom').map(([k, t]) => `<button data-go="range" data-v="${k}"><span>${t}</span><span class="gain">${_range === k ? 'Selected' : ''}</span></button>`).join('')}</div><div class="l-sec"><h2>Or pick your own dates</h2></div><label>From<input type="date" id="lFrom" max="${todayIST()}" value="${rangeDates()[0]}"></label><label>To<input type="date" id="lTo" max="${todayIST()}" value="${rangeDates()[1]}"></label><p class="l-note" id="lErr" role="alert"></p><button class="l-btn" data-go="custom">Show these dates</button>`]; },
    index() { const U = [...new Set(['NIFTY', 'SENSEX', ...rows(allDays()).map(r => r.under)])]; return ['Choose index', `<div class="l-card l-list">${['All', ...U].map(u => `<button data-go="index" data-v="${E(u)}"><span>${u === 'All' ? 'All indices' : E(u)}</span><span class="gain">${state.index === u ? 'Selected' : ''}</span></button>`).join('')}</div>`]; },
    filter() {
      const R = inRange(), list = (k, V) => `<div class="l-ctl">${V.map(v => `<button class="l-chip ${state[k] === v ? 'on' : ''}" aria-pressed="${state[k] === v}" data-go="pick" data-k="${k}" data-v="${E(v)}">${E(k === 'strategy' && NAMES[v] ? v + ' ' + NAMES[v] : v)}</button>`).join('')}</div>`;
      return ['Filter trades', '<div class="l-sec"><h2>Strategy</h2></div>' + list('strategy', [...new Set(R.map(r => code(r.strategy)))].sort((a, b) => (+a.slice(1) || 99) - (+b.slice(1) || 99))) + '<div class="l-sec"><h2>Exit reason</h2></div>' + list('reason', [...new Set(R.map(r => why(r.exit_reason)))].sort()) + '<button class="l-btn" data-go="close">Show trades</button><button class="l-btn quiet" data-go="clear">Clear filter</button>'];
    },
    health() {
      const d = _data || {}, open = _openPos.length, q = _openPos.map(quote), newest = q.filter(x => x.at).sort((a, b) => a.age - b.age)[0], hb = age(d.heartbeat_at), gen = age(d.generated_at), c = d.last_candle_at || {}, k = m => c[m] ? `${clock(c[m])} IST` : 'Not received';
      return ['Feed health', kv([['Session', E(session().text), session().css === 'live' ? 'gain' : ''], ['Newest option price', newest ? ago(newest.age) : open ? 'None received' : 'No open trade'], ['Engine last seen', hb === null ? 'Not received' : ago(hb)], ['Cloud report made', gen === null ? 'Not received' : ago(gen)], ['Connection', _connected ? 'Cloud answered' : 'Showing the saved copy', _connected ? '' : 'late'], ['NIFTY candle', k('NIFTY')], ['SENSEX candle', k('SENSEX')], ['Report date', E(d.session_date || 'None')], ['App version', VERSION]])
        + '<p class="l-note">NIFTY and SENSEX prices are not sent to the app yet, so they are not shown. A new cloud report does not mean a new price.</p>'];
    },
    menu() {
      return ['Menu', `<div class="l-card l-list">${[['refresh', 'Refresh now', 'Read the newest report'], ['health', 'Feed health', 'Price, engine and cloud, each on its own'], ['excel', 'Download Excel', rangeText()]].map(([k, t, n]) => `<button data-go="${k}"><span><span class="l-name">${t}</span><br><span class="l-meta">${E(n)}</span></span></button>`).join('')}</div><p class="l-note" id="lSaved" role="status"></p><p class="l-note">Paper trading only. This app shows no real orders.</p>`];
    },
  };

  // ---------- drawing: a part is replaced only when its text changed, so scroll and focus stay ----------
  // Keeps the keyboard position too.
  function put(el, key, html) { if (painted[key] === html) return; painted[key] = html; const f = el.contains(document.activeElement) ? [...el.querySelectorAll('button,summary')].indexOf(document.activeElement) : -1, opened = [...el.querySelectorAll('details')].map(d => d.open); el.innerHTML = html; el.querySelectorAll('details').forEach((d, i) => { if (opened[i]) d.open = true; }); if (f >= 0) el.querySelectorAll('button,summary')[f]?.focus({ preventScroll: true }); }
  function render() {
    if (!root) return;
    const s = session(); put($('lState'), 'state', `<span class="l-state ${s.css}">${E(s.text)}</span>`);
    const [t, draw] = VIEWS[state.tab]; put($('lTitle'), 'title', E(t) + '<span class="l-paper">PAPER</span>');
    let html; try { html = draw(); } catch (e) { html = '<div class="l-card l-empty" role="alert">This screen could not be drawn. Try Refresh now in the menu.</div>'; }
    for (const k of Object.keys(VIEWS)) $('l-' + k).hidden = k !== state.tab;
    put($('l-' + state.tab), state.tab, html);
    root.querySelectorAll('.l-nav button').forEach(b => b.dataset.tab === state.tab ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
    if (dialog.open && ['position', 'health'].includes(state.dialog?.[0])) page();
  }
  function page() { const [n, v] = state.dialog, [t, h] = pages[n](v); put($('lDTitle'), 'dt', E(t)); put(body, 'db', h); }
  // The phone's clock ages prices even when no new answer arrives.
  function tick() {
    if (document.hidden) return;
    root.querySelectorAll('[data-age-only]').forEach(e => { e.textContent = ago(age(e.dataset.ageOnly)); });
    let turned = false; root.querySelectorAll('[data-age]').forEach(e => { const a = age(e.dataset.age), late = a > FRESH; if (late !== e.classList.contains('late')) turned = true; else e.textContent = ageText({ kind: late ? 'late' : 'fresh', age: a, at: e.dataset.age }); });
    if (turned) render();
  }

  // ---------- actions ----------
  function show(name, v) {
    const first = !dialog.open; if (first) from = document.activeElement; state.dialog = [name, v]; painted.db = painted.dt = null; page(); body.scrollTop = 0;
    if (first) { dialog.showModal(); history.pushState({ light: 1 }, ''); } $('lBack').focus({ preventScroll: true });
  }
  function close(viaHistory) { if (!dialog.open) return; dialog.close(); state.dialog = null; if (!viaHistory && history.state?.light) history.back(); from?.isConnected && from.focus({ preventScroll: true }); render(); }
  function tab(t) { state.tab = t; state.shown = 40; render(); $('lMain').scrollTop = 0; }
  const clear = () => { state.strategy = state.reason = state.day = ''; state.shown = 40; };
  const GO = {
    session(v) { clear(); state.index = 'All'; _range = 'custom'; _custom = { from: v, to: v }; tab('trades'); },
    day(v) { clear(); state.day = v; tab('trades'); }, strategy(v) { close(); clear(); state.strategy = v; tab('trades'); },
    more() { state.shown += 40; render(); }, sort() { const k = Object.keys(SORTS); state.sort = k[(k.indexOf(state.sort) + 1) % k.length]; render(); },
    clear() { clear(); close(); render(); }, close() { close(); },
    pick(v, el) { const k = el.dataset.k; state[k] = state[k] === v ? '' : v; state.day = ''; painted.db = null; page(); },
    month(v) { if (v) { state.month = v; render(); } },
    range(v) { _range = v; _custom = { from: null, to: null }; clear(); close(); render(); $('lMain').scrollTop = 0; },
    custom() { const a = $('lFrom').value, b = $('lTo').value; if (!a || !b || a > b || b > todayIST()) { $('lErr').textContent = 'Choose a start date that is not after the end date, and no future date.'; return; } _range = 'custom'; _custom = { from: a, to: b }; clear(); close(); render(); $('lMain').scrollTop = 0; },
    index(v) { state.index = v; clear(); close(); render(); },
    again() { _connected = false; _hist = null; refreshNow(); render(); },
    everything() { _range = 'all'; _custom = { from: null, to: null }; state.index = 'All'; clear(); render(); },
    refresh() { $('lSaved').textContent = 'Reading the newest report.'; refreshNow(); const t = setInterval(() => { if (_loading) return; clearInterval(t); if ($('lSaved')) $('lSaved').textContent = _connected ? 'Up to date.' : 'The cloud did not answer. Showing the saved copy.'; }, 300); },
    health() { show('health'); },
    async excel() { const o = $('lSaved'); o.textContent = 'Preparing the file.'; await exportExcel(); o.textContent = $('xlsStatus').textContent || 'Done.'; },
  };
  function start() {
    root = document.createElement('div'); root.id = 'light';
    root.innerHTML = `<div class="l-head" role="banner"><h1 id="lTitle"></h1><span id="lState" role="status"></span><button class="l-menu" data-open="menu" aria-label="Menu" aria-haspopup="dialog">${svg('menu')}</button></div><div class="l-main" id="lMain" role="main">${Object.keys(VIEWS).map(k => `<section class="l-view" id="l-${k}" hidden></section>`).join('')}</div><div class="l-nav" role="navigation" aria-label="Main">${[['home', 'Overview'], ['trades', 'Trades'], ['strategies', 'Strategies'], ['insights', 'Insights']].map(([k, t]) => `<button data-tab="${k}">${svg(k)}<span>${t}</span></button>`).join('')}</div><dialog aria-labelledby="lDTitle"><div class="l-dhead"><button class="l-menu" id="lBack" data-go="close" aria-label="Back">${svg('back')}</button><h1 id="lDTitle"></h1></div><div class="l-dbody" id="lDBody"></div></dialog>`;
    document.body.appendChild(root); dialog = root.querySelector('dialog'); body = $('lDBody');
    root.addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; const { tab: t, open: o, go, v } = b.dataset; if (t) { clear(); tab(t); } else if (o) show(o, v); else if (go) GO[go](v, b); });
    dialog.addEventListener('cancel', e => { e.preventDefault(); close(); }); window.addEventListener('popstate', () => close(true));
    document.addEventListener('visibilitychange', () => { if (!document.hidden) { tick(); loadData(); } });
    setInterval(tick, 5000); _range = 'all'; loadData(); render();
  }
  return { render, start };
})();
LightUI.start();
