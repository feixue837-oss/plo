const CATEGORIES = ["全部", "国际地缘", "宏观选举", "体育电竞", "科技人物", "加密货币", "其他"];
const INITIAL_MARKET_LIMIT = 10;
const SHARP_MOVE = 0.08;
const MIN_DEPTH_USD = 20000;

const state = {
  index: null,
  snap: null,
  category: "全部",
  signal: "trades",
  showNearCertain: false,
  expanded: false,
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function money(n) {
  const x = Number(n);
  if (!Number.isFinite(x)) return "—";
  const abs = Math.abs(x);
  if (abs >= 100000000) return (x / 100000000).toFixed(1) + " 亿美元";
  if (abs >= 10000) return (x / 10000).toFixed(1) + " 万美元";
  return Math.round(x).toLocaleString("zh-CN") + " 美元";
}

function pct(p) {
  const x = Number(p);
  if (!Number.isFinite(x)) return "—";
  return (x * 100).toFixed(1) + "%";
}

function cents(p) {
  const x = Number(p);
  if (!Number.isFinite(x)) return "—";
  return Math.round(x * 100) + "¢";
}

function changeClass(chg) {
  const x = Number(chg);
  if (!Number.isFinite(x) || x === 0) return "flat";
  return x > 0 ? "up" : "down";
}

function changeText(chg) {
  const x = Number(chg);
  if (!Number.isFinite(x)) return "—";
  const pts = (x * 100).toFixed(1);
  return (x > 0 ? "+" : "") + pts + " 个百分点";
}

function friendlyTime(scannedAt) {
  const m = String(scannedAt || "").match(/(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})(?::\d{2})?\s*(PST|PDT)?/);
  if (!m) return scannedAt || "";
  const zone = m[6] || "PT";
  return Number(m[2]) + "月" + Number(m[3]) + "日 " + m[4] + ":" + m[5] + " " + zone;
}

function outcomeLabel(outcome) {
  const name = String(outcome || "").trim();
  if (!name || name === "Yes") return "";
  return name;
}

function catClass(cat) {
  return "cat-" + (cat || "其他");
}

function isNearCertain(row) {
  const p = Number(row && row.p);
  return Number.isFinite(p) && (p < 0.03 || p > 0.97);
}

function isSharp(row) {
  return Math.abs(Number(row && row.chg) || 0) >= SHARP_MOVE;
}

function eventKey(row) {
  return row.url || row.q || "";
}

function filtered(rows) {
  if (state.category === "全部") return rows || [];
  return (rows || []).filter((row) => row.cat === state.category);
}

function leadingMarket(rows) {
  const open = rows.filter((row) => !isNearCertain(row));
  const pool = open.length ? open : rows;
  return pool.slice().sort((a, b) => {
    const pd = (Number(b.p) || 0) - (Number(a.p) || 0);
    if (Math.abs(pd) > 0.0001) return pd;
    return (Number(b.vol) || 0) - (Number(a.vol) || 0);
  })[0];
}

function overviewMarkets() {
  const source = filtered(state.snap.markets);
  const groups = new Map();
  source.forEach((row) => {
    const key = eventKey(row);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  });

  const picked = [];
  const seen = new Set();
  groups.forEach((rows) => {
    const lead = leadingMarket(rows);
    if (!lead) return;
    const keepLead = state.showNearCertain || !isNearCertain(lead) || isSharp(lead);
    if (keepLead) {
      picked.push(lead);
      seen.add(lead.q + "|" + eventKey(lead));
    }
    rows.forEach((row) => {
      const id = row.q + "|" + eventKey(row);
      if (seen.has(id)) return;
      if (isSharp(row)) {
        picked.push(row);
        seen.add(id);
      }
    });
  });

  return picked.sort((a, b) => {
    const aNear = isNearCertain(a) ? 1 : 0;
    const bNear = isNearCertain(b) ? 1 : 0;
    if (aNear !== bNear) return aNear - bNear;
    return (Number(b.vol) || 0) - (Number(a.vol) || 0);
  });
}

function imbalancePhrase(bid, ask) {
  if (bid <= 0 && ask <= 0) return "盘口深度不足";
  if (bid <= 0) return "几乎只有卖盘";
  if (ask <= 0) return "几乎只有买盘";
  if (ask >= bid) {
    const n = ask / bid;
    return n >= 1.15 ? "卖盘是买盘的 " + (n >= 10 ? n.toFixed(0) : n.toFixed(1)) + " 倍" : "买卖盘大致相当";
  }
  const n = bid / ask;
  return n >= 1.15 ? "买盘是卖盘的 " + (n >= 10 ? n.toFixed(0) : n.toFixed(1)) + " 倍" : "买卖盘大致相当";
}

function depthTotal(row) {
  return (Number(row.bid_usd) || 0) + (Number(row.ask_usd) || 0);
}

function thumbHtml(row) {
  const cat = row.cat || "其他";
  if (row.img) {
    return `<img class="thumb" src="${escapeHtml(row.img)}" alt="" loading="lazy" onerror="this.outerHTML='<span class=&quot;fallback ${catClass(cat)}&quot;>${escapeHtml((cat || "市").slice(0, 1))}</span>'">`;
  }
  return `<span class="fallback ${catClass(cat)}">${escapeHtml((cat || "市").slice(0, 1))}</span>`;
}

function linkAttrs(url) {
  return url
    ? `href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"`
    : `href="#" aria-disabled="true"`;
}

async function loadJson(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error("无法读取 " + path);
  return res.json();
}

function highlightItems() {
  const movers = (state.snap.movers || []).slice().sort((a, b) => Math.abs(b.chg || 0) - Math.abs(a.chg || 0));
  const trades = (state.snap.trades || []).slice().sort((a, b) => (b.usd || 0) - (a.usd || 0));
  const books = (state.snap.books || [])
    .filter((row) => !isNearCertain(row) && depthTotal(row) >= MIN_DEPTH_USD)
    .slice()
    .sort((a, b) => Math.abs(b.imb || 0) - Math.abs(a.imb || 0));
  const items = [];
  if (movers[0]) {
    items.push({
      kind: "move",
      kicker: "最大变动",
      title: movers[0].q,
      figure: changeText(movers[0].chg),
      sub: pct(movers[0].p) + " · " + money(movers[0].vol),
      url: movers[0].url,
    });
  }
  if (trades[0]) {
    const side = trades[0].side === "BUY" ? "买入" : "卖出";
    items.push({
      kind: "trade",
      kicker: "最大成交",
      title: trades[0].q,
      figure: money(trades[0].usd),
      sub: side + " " + (trades[0].o || "") + " · " + cents(trades[0].px),
      url: trades[0].url,
    });
  }
  if (books[0]) {
    items.push({
      kind: "imbalance",
      kicker: "盘口最偏",
      title: books[0].q,
      figure: imbalancePhrase(Number(books[0].bid_usd) || 0, Number(books[0].ask_usd) || 0),
      sub: pct(books[0].p) + " · 买 " + money(books[0].bid_usd) + " / 卖 " + money(books[0].ask_usd),
      url: books[0].url,
    });
  }
  return items;
}

function renderHighlights() {
  const box = document.getElementById("highlights");
  const items = highlightItems();
  box.innerHTML = items.map((item) => `<a class="hl ${item.kind}" ${linkAttrs(item.url)}>
    <div class="hl-kicker">${escapeHtml(item.kicker)}</div>
    <h3 class="hl-title">${escapeHtml(item.title)}</h3>
    <div>
      <div class="hl-figure">${escapeHtml(item.figure)}</div>
      <div class="hl-sub">${escapeHtml(item.sub)}</div>
    </div>
  </a>`).join("");
}

function renderFilters() {
  const box = document.getElementById("category-filters");
  box.innerHTML = CATEGORIES.map((name) => {
    const active = state.category === name ? " active" : "";
    return `<button type="button" class="${active}" data-cat="${escapeHtml(name)}">${escapeHtml(name)}</button>`;
  }).join("");
  box.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.category = btn.getAttribute("data-cat");
      state.expanded = false;
      renderAll();
    });
  });

  const signal = document.getElementById("signal-filters");
  signal.innerHTML = [
    ["trades", "大额成交"],
    ["spreads", "宽价差"],
  ].map(([id, label]) => {
    const active = state.signal === id ? " active" : "";
    return `<button type="button" class="${active}" data-signal="${id}">${label}</button>`;
  }).join("");
  signal.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.signal = btn.getAttribute("data-signal");
      renderSignals();
      renderFilters();
    });
  });
}

function renderMarkets() {
  const allRows = overviewMarkets();
  const rows = state.expanded ? allRows : allRows.slice(0, INITIAL_MARKET_LIMIT);
  const list = document.getElementById("market-list");
  const expand = document.getElementById("expand-markets");
  if (!rows.length) {
    list.innerHTML = `<p class="empty">这个分类里暂时没有可展示的市场。</p>`;
    expand.hidden = true;
    return;
  }
  list.innerHTML = rows.map((m) => {
    const named = outcomeLabel(m.o);
    const width = Math.max(2, Math.min(100, (Number(m.p) || 0) * 100));
    return `<a class="mrow" ${linkAttrs(m.url)}>
      <div class="ident">
        ${thumbHtml(m)}
        <div>
          <div class="mtitle">${escapeHtml(m.q)}</div>
          <span class="tag ${catClass(m.cat)}">${escapeHtml(m.cat || "其他")}</span>
          ${named ? `<span class="outcome">${escapeHtml(named)}</span>` : ""}
        </div>
      </div>
      <div class="mprob">
        <div class="prob">${escapeHtml(pct(m.p))}</div>
        <span class="inline-bar"><span class="bar-${escapeHtml(m.cat || "其他")}" style="width:${width}%"></span></span>
      </div>
      <div class="chg ${changeClass(m.chg)}">${escapeHtml(changeText(m.chg))}</div>
      <div class="mvol">${escapeHtml(money(m.vol))}</div>
    </a>`;
  }).join("");
  expand.hidden = allRows.length <= INITIAL_MARKET_LIMIT;
  expand.textContent = state.expanded ? "收起" : "展开更多";
}

function renderDepth() {
  const rows = filtered(state.snap.books)
    .filter((row) => depthTotal(row) >= MIN_DEPTH_USD)
    .filter((row) => state.showNearCertain || !isNearCertain(row))
    .slice()
    .sort((a, b) => Math.abs(b.imb || 0) - Math.abs(a.imb || 0))
    .slice(0, 6);
  const box = document.getElementById("depth-list");
  if (!rows.length) {
    box.innerHTML = `<p class="empty">这个分类里暂时没有足够深的盘口。</p>`;
    return;
  }
  box.innerHTML = rows.map((b) => {
    const bid = Number(b.bid_usd) || 0;
    const ask = Number(b.ask_usd) || 0;
    const total = bid + ask;
    const bidPct = total > 0 ? (bid / total) * 100 : 50;
    const named = outcomeLabel(b.o);
    return `<a class="depth" ${linkAttrs(b.url)}>
      <div>
        <div class="ident">
          ${thumbHtml(b)}
          <div>
            <div class="mtitle">${escapeHtml(b.q)}</div>
            <div class="depth-note">${escapeHtml(imbalancePhrase(bid, ask))}${named ? " · " + escapeHtml(named) : ""}</div>
          </div>
        </div>
        <div class="stack"><div class="bid" style="width:${bidPct}%"></div><div class="ask" style="width:${100 - bidPct}%"></div></div>
        <div class="depth-legend"><span class="bid-text">买 ${escapeHtml(money(bid))}</span><span class="ask-text">卖 ${escapeHtml(money(ask))}</span></div>
      </div>
      <div class="mprob"><div class="prob">${escapeHtml(pct(b.p))}</div></div>
    </a>`;
  }).join("");
}

function renderSignals() {
  const panel = document.getElementById("signal-panel");
  if (state.signal === "trades") {
    const rows = filtered(state.snap.trades).slice(0, 10);
    if (!rows.length) {
      panel.innerHTML = `<p class="empty">这个分类里暂时没有大额成交。</p>`;
      return;
    }
    panel.innerHTML = `<div class="list-head trade-head" aria-hidden="true"><span>市场</span><span>金额</span><span>价格</span><span>时间</span></div>
      <div class="trade-list">${rows.map((t) => {
        const side = t.side === "BUY" ? "买入" : t.side === "SELL" ? "卖出" : t.side;
        const sideClass = t.side === "BUY" ? "side-buy" : "side-sell";
        return `<a class="trow" ${linkAttrs(t.url)}>
          <div class="ident">
            ${thumbHtml(t)}
            <div>
              <div class="mtitle">${escapeHtml(t.q)}</div>
              <span class="mcat ${sideClass}">${escapeHtml(side + " " + (t.o || ""))}</span>
            </div>
          </div>
          <div class="amt">${escapeHtml(money(t.usd))}</div>
          <div class="hide-sm meta">${escapeHtml(cents(t.px))}</div>
          <div class="hide-sm meta">${escapeHtml(((t.t || "").split(" ")[1] || "").slice(0, 5))}</div>
        </a>`;
      }).join("")}</div>`;
    return;
  }
  const rows = filtered(state.snap.books).slice().sort((a, b) => (b.spr || 0) - (a.spr || 0)).slice(0, 10);
  if (!rows.length) {
    panel.innerHTML = `<p class="empty">这个分类里暂时没有价差数据。</p>`;
    return;
  }
  panel.innerHTML = `<div class="list-head spread-head" aria-hidden="true"><span>市场</span><span>概率</span><span>价差</span><span>成交量</span></div>
    <div class="spread-list">${rows.map((s) => {
      const named = outcomeLabel(s.o);
      return `<a class="srow" ${linkAttrs(s.url)}>
        <div class="ident">
          ${thumbHtml(s)}
          <div>
            <div class="mtitle">${escapeHtml(s.q)}</div>
            <span class="mcat">${escapeHtml((s.bid ?? "—") + " / " + (s.ask ?? "—"))}${named ? " · " + escapeHtml(named) : ""}</span>
          </div>
        </div>
        <div class="mprob"><div class="prob">${escapeHtml(pct(s.p))}</div></div>
        <div class="amt">${escapeHtml((s.spr_c ?? "—") + "¢")}</div>
        <div class="hide-sm meta">${escapeHtml(money(s.vol))}</div>
      </a>`;
    }).join("")}</div>`;
}

function renderAll() {
  document.getElementById("deck").textContent = friendlyTime(state.snap.scanned_at);
  renderHighlights();
  renderFilters();
  renderMarkets();
  renderDepth();
  renderSignals();
}

async function loadSnapshot(entry) {
  state.snap = await loadJson("data/history/" + entry.file);
  state.expanded = false;
  renderAll();
}

async function boot() {
  try {
    state.index = await loadJson("data/index.json");
    const select = document.getElementById("snapshot-select");
    const snaps = state.index.snapshots || [];
    if (!snaps.length) throw new Error("还没有可用快照");
    select.innerHTML = snaps.map((s, i) => {
      const label = friendlyTime(s.scanned_at || s.id) + (i === 0 ? " · 最新" : "");
      return `<option value="${escapeHtml(s.file)}">${escapeHtml(label)}</option>`;
    }).join("");
    select.addEventListener("change", () => {
      const entry = snaps.find((s) => s.file === select.value);
      if (entry) loadSnapshot(entry);
    });
    document.getElementById("show-near-certain").addEventListener("change", (ev) => {
      state.showNearCertain = ev.target.checked;
      state.expanded = false;
      renderAll();
    });
    document.getElementById("expand-markets").addEventListener("click", () => {
      state.expanded = !state.expanded;
      renderMarkets();
    });
    await loadSnapshot(snaps[0]);
  } catch (err) {
    document.getElementById("deck").textContent = "页面没能读到快照：" + err.message;
  }
}

boot();
