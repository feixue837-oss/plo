const CATEGORIES = ["全部", "国际地缘", "宏观选举", "体育电竞", "科技人物", "加密货币", "其他"];
const INITIAL_MARKET_LIMIT = 8;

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

function volumeLabel(n) {
  return "24h 成交量 " + money(n);
}

function isNearCertain(row) {
  const p = Number(row && row.p);
  return Number.isFinite(p) && (p < 0.03 || p > 0.97);
}

function eventKey(row) {
  return row.url || row.q || "";
}

function onePerEvent(rows) {
  const best = new Map();
  (rows || []).forEach((row) => {
    const key = eventKey(row);
    const prev = best.get(key);
    if (!prev || (Number(row.vol) || 0) > (Number(prev.vol) || 0)) best.set(key, row);
  });
  return Array.from(best.values()).sort((a, b) => (Number(b.vol) || 0) - (Number(a.vol) || 0));
}

function pct(p) {
  const x = Number(p);
  if (!Number.isFinite(x)) return "—";
  return (x * 100).toFixed(1) + "%";
}

function signedPct(p) {
  const x = Number(p);
  if (!Number.isFinite(x)) return "—";
  const v = (x * 100).toFixed(1) + "%";
  return x > 0 ? "+" + v : v;
}

function zoneLabel(scannedAt) {
  const text = String(scannedAt || "");
  if (text.includes("PDT")) return "PDT（America/Los_Angeles）";
  if (text.includes("PST")) return "PST（America/Los_Angeles）";
  return "America/Los_Angeles";
}

function outcomeText(outcome, prob) {
  const name = outcome || "该结果";
  return "结果「" + name + "」当前概率 " + pct(prob);
}

function filtered(rows) {
  if (state.category === "全部") return rows || [];
  return (rows || []).filter((row) => row.cat === state.category);
}

function overviewMarkets() {
  let rows = filtered(state.snap.markets);
  if (!state.showNearCertain) rows = rows.filter((row) => !isNearCertain(row));
  return onePerEvent(rows);
}

async function loadJson(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error("无法读取 " + path);
  return res.json();
}

function renderFilters() {
  const box = document.getElementById("category-filters");
  const visible = overviewMarketsForCounts();
  box.innerHTML = CATEGORIES.map((name) => {
    const count = name === "全部"
      ? visible.length
      : visible.filter((m) => m.cat === name).length;
    const active = state.category === name ? " active" : "";
    return `<button type="button" class="${active}" data-cat="${escapeHtml(name)}">${escapeHtml(name)} ${count}</button>`;
  }).join("");
  box.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.category = btn.getAttribute("data-cat");
      state.expanded = false;
      renderAll();
    });
  });

  const signal = document.getElementById("signal-filters");
  const trades = (state.snap.trades || []).length;
  const spreads = (state.snap.books || []).length;
  signal.innerHTML = [
    ["trades", "大额成交 ($5k+)", trades],
    ["spreads", "宽价差盘口", spreads],
  ].map(([id, label, count]) => {
    const active = state.signal === id ? " active" : "";
    return `<button type="button" class="${active}" data-signal="${id}">${label} ${count}</button>`;
  }).join("");
  signal.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.signal = btn.getAttribute("data-signal");
      renderAll();
    });
  });
}

function overviewMarketsForCounts() {
  const previous = state.category;
  state.category = "全部";
  const rows = overviewMarkets();
  state.category = previous;
  return rows;
}

function renderMarkets() {
  const allRows = overviewMarkets();
  const rows = state.expanded ? allRows : allRows.slice(0, INITIAL_MARKET_LIMIT);
  const bars = document.getElementById("market-bars");
  const table = document.getElementById("market-table");
  const note = document.getElementById("overview-note");
  const expand = document.getElementById("expand-markets");
  const hiddenNear = filtered(state.snap.markets).filter(isNearCertain).length;
  note.textContent = state.showNearCertain
    ? "当前显示接近确定的市场。同一事件只保留成交量最高的一条。"
    : "默认隐藏概率低于 3% 或高于 97% 的市场" +
      (hiddenNear ? "（本次藏起 " + hiddenNear + " 条）" : "") +
      "。同一事件只保留成交量最高的一条。";
  if (!rows.length) {
    bars.innerHTML = `<p class="empty">这个分类在本次快照里没有可展示的市场。</p>`;
    table.innerHTML = "";
    expand.hidden = true;
    return;
  }
  bars.innerHTML = rows.map((m) => {
    const width = Math.max(2, Math.min(100, (Number(m.p) || 0) * 100));
    return `<div class="bar-row">
      <div class="bar-meta">
        <span>${escapeHtml(m.q)}</span>
        <span>${escapeHtml(outcomeText(m.o, m.p))} · ${escapeHtml(volumeLabel(m.vol))}</span>
      </div>
      <div class="track"><div class="fill" style="width:${width}%"></div></div>
    </div>`;
  }).join("");
  table.innerHTML = rows.map((m) => `<tr>
    <td>${escapeHtml(m.q)}</td>
    <td>${escapeHtml(m.cat)}</td>
    <td>${escapeHtml(outcomeText(m.o, m.p))}</td>
    <td>${escapeHtml(volumeLabel(m.vol))}</td>
    <td>${escapeHtml(signedPct(m.chg))}</td>
    <td>${m.url ? `<a href="${escapeHtml(m.url)}" target="_blank" rel="noopener noreferrer">打开</a>` : "—"}</td>
  </tr>`).join("");
  if (allRows.length > INITIAL_MARKET_LIMIT) {
    expand.hidden = false;
    expand.textContent = state.expanded ? "收起市场列表" : "展开更多市场（还有 " + (allRows.length - INITIAL_MARKET_LIMIT) + " 条）";
  } else {
    expand.hidden = true;
  }
}

function renderImbalances() {
  const rows = filtered(state.snap.books)
    .slice()
    .sort((a, b) => Math.abs(b.imb || 0) - Math.abs(a.imb || 0))
    .slice(0, 8);
  const box = document.getElementById("imbalance-list");
  if (!rows.length) {
    box.innerHTML = `<p class="empty">这个分类在本次快照里没有订单簿。</p>`;
    return;
  }
  box.innerHTML = rows.map((b) => {
    const bid = Number(b.bid_usd) || 0;
    const ask = Number(b.ask_usd) || 0;
    const total = bid + ask;
    const bidPct = total > 0 ? (bid / total) * 100 : 50;
    return `<article class="imb-card">
      <div class="imb-title">${escapeHtml(b.q)}</div>
      <div class="imb-prob">${escapeHtml(outcomeText(b.o, b.p))} · 买一 ${escapeHtml(b.bid ?? "—")} / 卖一 ${escapeHtml(b.ask ?? "—")}</div>
      <div class="stack" title="买盘与卖盘深度">
        <div class="bid" style="width:${bidPct}%"></div>
        <div class="ask" style="width:${100 - bidPct}%"></div>
      </div>
      <div class="imb-legend">
        <span><i class="dot bid"></i>买盘 ${escapeHtml(money(bid))}</span>
        <span><i class="dot ask"></i>卖盘 ${escapeHtml(money(ask))}</span>
        <span>失衡分数 ${escapeHtml(b.imb ?? "—")}（接近 +1 表示近盘深度更多在买侧）</span>
      </div>
    </article>`;
  }).join("");
}

function renderSignals() {
  const panel = document.getElementById("signal-panel");
  if (state.signal === "trades") {
    const rows = filtered(state.snap.trades).slice(0, 12);
    if (!rows.length) {
      panel.innerHTML = `<p class="empty">这个分类在本次快照里没有大额成交。</p>`;
      return;
    }
    panel.innerHTML = `<p class="caption">每一行写明买入或卖出的是哪一个结果，以及成交价。页面不解释交易者为什么下单。</p>
      <div class="table-wrap"><table>
        <thead><tr><th>市场原文</th><th>方向与结果</th><th>成交金额</th><th>成交价</th><th>时间</th><th>原页面</th></tr></thead>
        <tbody>
          ${rows.map((t) => `<tr>
            <td>${escapeHtml(t.q)}</td>
            <td>${escapeHtml((t.side === "BUY" ? "买入" : t.side === "SELL" ? "卖出" : t.side) + " 「" + (t.o || "未知结果") + "」")}</td>
            <td>${escapeHtml(money(t.usd))}</td>
            <td>${escapeHtml(t.px ?? "—")}</td>
            <td>${escapeHtml(t.t || "—")}</td>
            <td>${t.url ? `<a href="${escapeHtml(t.url)}" target="_blank" rel="noopener noreferrer">打开</a>` : "—"}</td>
          </tr>`).join("")}
        </tbody>
      </table></div>`;
    return;
  }
  const rows = filtered(state.snap.books)
    .slice()
    .sort((a, b) => (b.spr || 0) - (a.spr || 0))
    .slice(0, 12);
  if (!rows.length) {
    panel.innerHTML = `<p class="empty">这个分类在本次快照里没有价差数据。</p>`;
    return;
  }
  panel.innerHTML = `<p class="caption">价差是卖一价减去买一价。表中的概率和买卖价都针对写明的那个结果。</p>
    <div class="table-wrap"><table>
      <thead><tr><th>市场原文</th><th>当前概率</th><th>买一 / 卖一</th><th>价差</th><th>24h 成交量</th><th>原页面</th></tr></thead>
      <tbody>
        ${rows.map((s) => `<tr>
          <td>${escapeHtml(s.q)}</td>
          <td>${escapeHtml(outcomeText(s.o, s.p))}</td>
          <td>${escapeHtml((s.bid ?? "—") + " / " + (s.ask ?? "—"))}</td>
          <td>${escapeHtml((s.spr_c ?? "—") + "¢")}</td>
          <td>${escapeHtml(volumeLabel(s.vol))}</td>
          <td>${s.url ? `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">打开</a>` : "—"}</td>
        </tr>`).join("")}
      </tbody>
    </table></div>`;
}

function renderLinks() {
  const picks = [];
  const seen = new Set();
  const pool = []
    .concat(overviewMarkets().slice(0, 4))
    .concat(filtered(state.snap.books).slice().sort((a, b) => Math.abs(b.imb || 0) - Math.abs(a.imb || 0)).slice(0, 3))
    .concat(filtered(state.snap.trades).slice(0, 3));
  pool.forEach((item) => {
    if (!item.url || seen.has(item.url)) return;
    seen.add(item.url);
    picks.push(item);
  });
  const box = document.getElementById("link-cards");
  box.innerHTML = picks.slice(0, 8).map((item) => `<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">
    <strong>${escapeHtml(item.q)}</strong><br>
    <small>Polymarket 原页面</small>
  </a>`).join("") || `<p class="empty">本次快照没有可打开的链接。</p>`;
}

function renderAll() {
  const snap = state.snap;
  document.getElementById("lede").textContent =
    "基于已保存的扫描快照，展示现实事件的报价、盘口深度和大额成交。当前快照时间：" +
    snap.scanned_at + "。";
  document.getElementById("clock").textContent =
    "显示时区：" + zoneLabel(snap.scanned_at) + "。可在上方切换更早的快照。";
  renderFilters();
  renderMarkets();
  renderImbalances();
  renderSignals();
  renderLinks();
}

async function loadSnapshot(entry) {
  state.snap = await loadJson("data/history/" + entry.file);
  renderAll();
}

async function boot() {
  try {
    state.index = await loadJson("data/index.json");
    const select = document.getElementById("snapshot-select");
    const snaps = state.index.snapshots || [];
    if (!snaps.length) throw new Error("还没有可用快照");
    select.innerHTML = snaps.map((s, i) => {
      const label = (s.scanned_at || s.id) + (i === 0 ? " · 最新" : "");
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
    document.getElementById("lede").textContent = "页面没能读到快照数据：" + err.message;
  }
}

boot();
