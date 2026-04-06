// ── State ─────────────────────────────────────────────────────────────────────
let selectedSymbol = null;
let activeDays = 90;
let priceChart = null;
let compareChart = null;
let allCompanies = [];
let showPrediction = false;
let predictionCache = {};   // symbol → prediction data

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", async () => {
  await loadCompanies();
});

async function loadCompanies() {
  try {
    const res = await fetch("/companies");
    allCompanies = await res.json();
    renderSidebar(allCompanies);
    renderMovers(allCompanies);
    populateCompareSelect(allCompanies);
    if (allCompanies.length > 0) {
      loadSymbol(allCompanies[0].symbol);
    }
  } catch (e) {
    console.error("Failed to load companies:", e);
  }
}

// ── Sidebar ───────────────────────────────────────────────────────────────────
function renderSidebar(companies) {
  const list = document.getElementById("company-list");
  list.innerHTML = companies
    .map(
      (c) => `
      <li id="li-${c.symbol}" onclick="loadSymbol('${c.symbol}')">
        <div class="company-symbol">${c.display_symbol}</div>
        <div class="company-name">${c.name || ""}</div>
        <div class="company-price">₹${fmt(c.current_price)}</div>
      </li>`
    )
    .join("");
}

function filterCompanies(query) {
  const q = query.toLowerCase();
  const filtered = allCompanies.filter(
    (c) =>
      c.display_symbol.toLowerCase().includes(q) ||
      (c.name || "").toLowerCase().includes(q)
  );
  renderSidebar(filtered);
  if (selectedSymbol) {
    const el = document.getElementById(`li-${selectedSymbol}`);
    if (el) el.classList.add("active");
  }
}

// ── Load symbol ───────────────────────────────────────────────────────────────
async function loadSymbol(symbol) {
  selectedSymbol = symbol;

  // Sidebar highlight
  document.querySelectorAll(".company-list li").forEach((li) => li.classList.remove("active"));
  const li = document.getElementById(`li-${symbol}`);
  if (li) li.classList.add("active");

  document.getElementById("btn-compare").disabled = false;

  // Load summary + chart data in parallel
  const [summary, stockData] = await Promise.all([
    fetch(`/summary/${encodeURIComponent(symbol)}`).then((r) => r.json()),
    fetch(`/data/${encodeURIComponent(symbol)}?days=${activeDays}`).then((r) => r.json()),
  ]);

  updateKPIs(summary);

  let predData = null;
  if (showPrediction) {
    predData = await fetchPrediction(symbol);
  }
  renderPriceChart(stockData, summary.name || symbol, predData);

  // Update compare select (exclude current)
  updateCompareSelect(symbol);
}

// ── KPI Cards ─────────────────────────────────────────────────────────────────
function updateKPIs(s) {
  setText("kpi-price", s.current_price != null ? `₹${fmt(s.current_price)}` : "—");

  const ret = s.daily_return;
  const badge = document.getElementById("kpi-return");
  if (ret != null) {
    const sign = ret >= 0 ? "+" : "";
    badge.textContent = `${sign}${ret.toFixed(2)}%`;
    badge.className = `kpi-badge ${ret >= 0 ? "badge-pos" : "badge-neg"}`;
  } else {
    badge.textContent = "—";
    badge.className = "kpi-badge badge-neu";
  }

  setText("kpi-52h", s.week52_high != null ? `₹${fmt(s.week52_high)}` : "—");
  setText("kpi-52l", s.week52_low != null ? `₹${fmt(s.week52_low)}` : "—");
  setText(
    "kpi-vs-high",
    s.price_vs_52w_high_pct != null ? `${s.price_vs_52w_high_pct.toFixed(1)}% from high` : ""
  );
  setText(
    "kpi-vs-low",
    s.price_vs_52w_low_pct != null ? `+${s.price_vs_52w_low_pct.toFixed(1)}% from low` : ""
  );
  setText("kpi-ma7", s.ma_7 != null ? `₹${fmt(s.ma_7)}` : "—");

  const vol = s.volatility_score;
  setText("kpi-vol", vol != null ? vol.toFixed(1) : "—");
  const bar = document.getElementById("vol-bar");
  bar.style.width = vol != null ? `${vol}%` : "0%";

  setText(
    "kpi-avgvol",
    s.avg_volume != null ? fmtVolume(s.avg_volume) : "—"
  );
}

// ── Prediction toggle ─────────────────────────────────────────────────────────
async function togglePrediction() {
  showPrediction = document.getElementById("predict-toggle").checked;
  if (!selectedSymbol) return;

  const toggle = document.getElementById("predict-toggle");
  toggle.disabled = true;

  try {
    const [stockData, summary] = await Promise.all([
      fetch(`/data/${encodeURIComponent(selectedSymbol)}?days=${activeDays}`).then((r) => r.json()),
      fetch(`/summary/${encodeURIComponent(selectedSymbol)}`).then((r) => r.json()),
    ]);

    let predData = null;
    if (showPrediction) {
      predData = await fetchPrediction(selectedSymbol);
    }
    renderPriceChart(stockData, summary.name || selectedSymbol, predData);
  } finally {
    toggle.disabled = false;
  }
}

async function fetchPrediction(symbol) {
  if (predictionCache[symbol]) return predictionCache[symbol];
  try {
    const res = await fetch(`/predict/${encodeURIComponent(symbol)}?forecast_days=30`);
    if (!res.ok) return null;
    const data = await res.json();
    predictionCache[symbol] = data;
    return data;
  } catch {
    return null;
  }
}

// ── Price Chart ───────────────────────────────────────────────────────────────
function renderPriceChart(stockData, title, predData = null) {
  document.getElementById("chart-title").textContent = title || stockData.symbol;

  // Show/hide accuracy badge
  updateAccuracyBadge(predData);

  if (priceChart) {
    priceChart.destroy();
    priceChart = null;
  }

  const labels = stockData.data.map((d) => d.date);
  const closes = stockData.data.map((d) => d.close);
  const ma7 = stockData.data.map((d) => d.ma_7);
  const returns = stockData.data.map((d) => d.daily_return);
  const lastHistDate = labels[labels.length - 1];
  const lastHistClose = closes[closes.length - 1];

  // Build prediction datasets if available
  const extraDatasets = [];
  if (predData && predData.forecast && predData.forecast.length > 0) {
    // Forecast line — starts from last historical close for visual continuity
    const fcastLabels = predData.forecast.map((p) => p.date);
    const fcastValues = predData.forecast.map((p) => p.predicted);
    const upperValues = predData.forecast.map((p) => p.upper);
    const lowerValues = predData.forecast.map((p) => p.lower);

    // Bridge: connect last real price to first forecast point
    const forecastLine = [
      { x: lastHistDate, y: lastHistClose },
      ...fcastLabels.map((d, i) => ({ x: d, y: fcastValues[i] })),
    ];

    const upperLine = [
      { x: lastHistDate, y: lastHistClose },
      ...fcastLabels.map((d, i) => ({ x: d, y: upperValues[i] })),
    ];

    const lowerLine = [
      { x: lastHistDate, y: lastHistClose },
      ...fcastLabels.map((d, i) => ({ x: d, y: lowerValues[i] })),
    ];

    extraDatasets.push(
      {
        label: "AI Forecast",
        data: forecastLine,
        borderColor: "#a855f7",
        borderWidth: 2.5,
        borderDash: [6, 3],
        pointRadius: 0,
        pointHoverRadius: 4,
        fill: false,
        tension: 0.3,
        yAxisID: "yPrice",
        order: 0,
      },
      {
        label: "Confidence Band",
        data: upperLine,
        borderColor: "rgba(168,85,247,0.3)",
        borderWidth: 1,
        pointRadius: 0,
        fill: "+1",
        backgroundColor: "rgba(168,85,247,0.12)",
        tension: 0.3,
        yAxisID: "yPrice",
        order: 1,
      },
      {
        label: "Confidence Lower",
        data: lowerLine,
        borderColor: "rgba(168,85,247,0.3)",
        borderWidth: 1,
        pointRadius: 0,
        fill: false,
        tension: 0.3,
        yAxisID: "yPrice",
        order: 1,
        hidden: false,
      }
    );
  }

  const ctx = document.getElementById("price-chart").getContext("2d");

  // Vertical line plugin — draws a dashed line where forecast begins
  const forecastDividerPlugin = {
    id: "forecastDivider",
    afterDraw(chart) {
      if (!predData || !predData.forecast || !predData.forecast.length) return;
      const xScale = chart.scales.x;
      const yScale = chart.scales.yPrice;
      if (!xScale || !yScale) return;
      const xPos = xScale.getPixelForValue(new Date(lastHistDate));
      if (xPos < xScale.left || xPos > xScale.right) return;
      const ctx = chart.ctx;
      ctx.save();
      ctx.beginPath();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = "rgba(168,85,247,0.5)";
      ctx.lineWidth = 1.5;
      ctx.moveTo(xPos, yScale.top);
      ctx.lineTo(xPos, yScale.bottom);
      ctx.stroke();
      // Label
      ctx.fillStyle = "rgba(168,85,247,0.8)";
      ctx.font = "11px -apple-system, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("Forecast →", xPos + 36, yScale.top + 14);
      ctx.restore();
    },
  };

  priceChart = new Chart(ctx, {
    type: "line",
    plugins: [forecastDividerPlugin],
    data: {
      labels: undefined,
      datasets: [
        {
          label: "Close Price",
          data: labels.map((d, i) => ({ x: d, y: closes[i] })),
          borderColor: "#4f6ef7",
          backgroundColor: "rgba(79,110,247,0.08)",
          borderWidth: 2,
          pointRadius: 0,
          fill: true,
          tension: 0.2,
          yAxisID: "yPrice",
          order: 2,
        },
        {
          label: "7-Day MA",
          data: labels.map((d, i) => ({ x: d, y: ma7[i] })),
          borderColor: "#f59e0b",
          borderWidth: 1.5,
          borderDash: [5, 3],
          pointRadius: 0,
          fill: false,
          tension: 0.2,
          yAxisID: "yPrice",
          order: 3,
        },
        {
          label: "Daily Return %",
          data: labels.map((d, i) => ({ x: d, y: returns[i] })),
          type: "bar",
          backgroundColor: returns.map((v) =>
            v == null ? "transparent" : v >= 0 ? "rgba(34,197,94,0.55)" : "rgba(239,68,68,0.55)"
          ),
          borderWidth: 0,
          yAxisID: "yReturn",
          order: 4,
        },
        ...extraDatasets,
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          labels: {
            color: "#8b90a8",
            font: { size: 12 },
            filter: (item) => item.text !== "Confidence Lower",
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const v = ctx.parsed.y;
              if (v == null) return null;
              if (ctx.dataset.label === "Confidence Lower") return null;
              if (ctx.dataset.label === "Daily Return %") return ` Return: ${v.toFixed(2)}%`;
              if (ctx.dataset.label === "Confidence Band") return ` Upper Band: ₹${fmt(v)}`;
              return ` ${ctx.dataset.label}: ₹${fmt(v)}`;
            },
          },
        },
      },
      scales: {
        x: {
          type: "time",
          time: { unit: "month", tooltipFormat: "dd MMM yyyy" },
          ticks: { color: "#5a5f78", maxTicksLimit: 10 },
          grid: { color: "rgba(46,50,80,0.6)" },
        },
        yPrice: {
          position: "left",
          ticks: { color: "#8b90a8", callback: (v) => `₹${fmt(v)}` },
          grid: { color: "rgba(46,50,80,0.6)" },
        },
        yReturn: {
          position: "right",
          ticks: { color: "#5a5f78", callback: (v) => `${v.toFixed(1)}%` },
          grid: { drawOnChartArea: false },
        },
      },
    },
  });
}

// ── Accuracy badge ───────────────────────────────────────────────────────────
function updateAccuracyBadge(predData) {
  let badge = document.getElementById("accuracy-badge");
  if (!predData || !predData.accuracy) {
    if (badge) badge.style.display = "none";
    return;
  }
  if (!badge) {
    badge = document.createElement("div");
    badge.id = "accuracy-badge";
    badge.className = "accuracy-badge";
    document.querySelector(".chart-header").appendChild(badge);
  }
  const a = predData.accuracy;
  badge.style.display = "flex";
  badge.innerHTML = `
    <span class="acc-chip">R² ${a.r2_score.toFixed(3)}</span>
    <span class="acc-chip">MAPE ${a.mape_pct.toFixed(1)}%</span>
    <span class="acc-chip">MAE ₹${fmt(a.mae)}</span>
  `;
}

// ── Day filter ─────────────────────────────────────────────────────────────────
async function setDays(days) {
  activeDays = days;
  document.querySelectorAll(".day-btn").forEach((b) => {
    b.classList.toggle("active", parseInt(b.dataset.days) === days);
  });
  if (!selectedSymbol) return;
  const [stockData, summary] = await Promise.all([
    fetch(`/data/${encodeURIComponent(selectedSymbol)}?days=${days}`).then((r) => r.json()),
    fetch(`/summary/${encodeURIComponent(selectedSymbol)}`).then((r) => r.json()),
  ]);
  let predData = null;
  if (showPrediction) predData = await fetchPrediction(selectedSymbol);
  renderPriceChart(stockData, summary.name || selectedSymbol, predData);

  // Re-render compare if open
  const compareSection = document.getElementById("compare-section");
  if (compareSection.style.display !== "none") {
    loadComparison();
  }
}

// ── Compare panel ─────────────────────────────────────────────────────────────
function toggleComparePanel() {
  const section = document.getElementById("compare-section");
  section.style.display = section.style.display === "none" ? "block" : "none";
  if (section.style.display === "block") loadComparison();
}

function closeCompare() {
  document.getElementById("compare-section").style.display = "none";
  if (compareChart) { compareChart.destroy(); compareChart = null; }
}

function populateCompareSelect(companies) {
  const sel = document.getElementById("compare-select");
  sel.innerHTML =
    '<option value="">— Select —</option>' +
    companies.map((c) => `<option value="${c.symbol}">${c.display_symbol}</option>`).join("");
}

function updateCompareSelect(currentSymbol) {
  const sel = document.getElementById("compare-select");
  Array.from(sel.options).forEach((opt) => {
    opt.disabled = opt.value === currentSymbol;
  });
  if (sel.value === currentSymbol) sel.value = "";
}

async function loadComparison() {
  const sel = document.getElementById("compare-select");
  const sym2 = sel.value;
  if (!sym2 || !selectedSymbol) return;

  const res = await fetch(
    `/compare?symbol1=${encodeURIComponent(selectedSymbol)}&symbol2=${encodeURIComponent(sym2)}&days=${activeDays}`
  );
  if (!res.ok) return;
  const data = await res.json();

  if (compareChart) { compareChart.destroy(); compareChart = null; }

  const symbols = Object.keys(data.series);
  const colors = ["#4f6ef7", "#22c55e"];
  const ctx = document.getElementById("compare-chart").getContext("2d");

  compareChart = new Chart(ctx, {
    type: "line",
    data: {
      datasets: symbols.map((sym, i) => ({
        label: sym.replace(".NS", ""),
        data: data.series[sym].map((p) => ({ x: p.date, y: p.value })),
        borderColor: colors[i],
        backgroundColor: "transparent",
        borderWidth: 2,
        pointRadius: 0,
        tension: 0.2,
      })),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { color: "#8b90a8" } },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.dataset.label}: ${ctx.parsed.y.toFixed(2)}`,
          },
        },
      },
      scales: {
        x: {
          type: "time",
          time: { unit: "month", tooltipFormat: "dd MMM yyyy" },
          ticks: { color: "#5a5f78", maxTicksLimit: 8 },
          grid: { color: "rgba(46,50,80,0.6)" },
        },
        y: {
          ticks: { color: "#8b90a8", callback: (v) => v.toFixed(0) },
          grid: { color: "rgba(46,50,80,0.6)" },
        },
      },
    },
  });
}

// ── Gainers / Losers ──────────────────────────────────────────────────────────
function renderMovers(companies) {
  const withReturn = companies.filter((c) => c.daily_return != null);
  const sorted = [...withReturn].sort((a, b) => b.daily_return - a.daily_return);
  const gainers = sorted.slice(0, 3);
  const losers = sorted.slice(-3).reverse();

  document.getElementById("gainers-list").innerHTML = gainers.map(moverCard).join("");
  document.getElementById("losers-list").innerHTML = losers.map(moverCard).join("");
}

function moverCard(c) {
  const r = c.daily_return;
  const sign = r >= 0 ? "+" : "";
  const cls = r >= 0 ? "pos" : "neg";
  return `
    <div class="mover-card" onclick="loadSymbol('${c.symbol}')">
      <div class="mover-left">
        <div class="mover-symbol">${c.display_symbol}</div>
        <div class="mover-name">${(c.name || "").slice(0, 28)}</div>
      </div>
      <div class="mover-right">
        <div class="mover-price">₹${fmt(c.current_price)}</div>
        <div class="mover-return ${cls}">${sign}${r.toFixed(2)}%</div>
      </div>
    </div>`;
}

// ── Refresh ───────────────────────────────────────────────────────────────────
async function refreshData() {
  const btn = document.getElementById("btn-refresh");
  btn.disabled = true;
  btn.textContent = "Refreshing...";
  try {
    const res = await fetch("/refresh", { method: "POST" });
    const data = await res.json();
    document.getElementById("last-updated").textContent =
      `Updated ${data.symbols_updated} stocks`;
    await loadCompanies();
    if (selectedSymbol) loadSymbol(selectedSymbol);
  } catch (e) {
    console.error("Refresh failed:", e);
  } finally {
    btn.disabled = false;
    btn.textContent = "↻ Refresh Data";
  }
}

// ── Utils ─────────────────────────────────────────────────────────────────────
function fmt(n) {
  if (n == null) return "—";
  return Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
}

function fmtVolume(n) {
  if (n == null) return "—";
  if (n >= 1e7) return (n / 1e7).toFixed(1) + " Cr";
  if (n >= 1e5) return (n / 1e5).toFixed(1) + " L";
  return Number(n).toLocaleString("en-IN");
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val ?? "—";
}
