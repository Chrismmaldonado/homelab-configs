const $ = (id) => document.getElementById(id);

function money(n) {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function pct(n) {
  if (n == null || Number.isNaN(n)) return "—";
  const v = (n * 100).toFixed(2) + "%";
  return n >= 0 ? "+" + v : v;
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = path + " " + res.status;
    try {
      const body = await res.json();
      if (body.detail) msg = body.detail;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

let chart;

function stamp(ts) {
  if (!ts || ts === "Live") return "Live";
  const s = String(ts).replace("T", " ");
  if (s.length >= 10 && s[4] === "-") return s.slice(0, 10);
  return s.slice(11, 19) || s;
}

function buildChart(equity, spy) {
  const eq = equity && equity.length ? equity : [];
  const spyMap = new Map((spy || []).map((p) => [stamp(p.ts), p.value]));
  const labels = eq.map((p) => stamp(p.ts));
  const values = eq.map((p) => p.value);
  const spyVals = labels.map((lb) => spyMap.get(lb) ?? null);
  const last = values.length - 1;
  const data = {
    labels,
    datasets: [
      {
        label: "Equity",
        data: values,
        borderColor: "#6ea8fe",
        backgroundColor: "rgba(110,168,254,0.10)",
        fill: true,
        tension: 0.15,
        borderWidth: 2,
        pointRadius: values.map((_, i) => (i === last ? 3 : 0)),
        pointHoverRadius: 4,
        pointBackgroundColor: "#6ea8fe",
      },
      {
        label: "SPY",
        data: spyVals,
        borderColor: "#5b6577",
        backgroundColor: "transparent",
        tension: 0.15,
        borderWidth: 1.5,
        pointRadius: 0,
        spanGaps: true,
      },
    ],
  };
  if (chart) {
    chart.data = data;
    chart.update("none");
    return;
  }
  chart = new Chart($("equity-chart"), {
    type: "line",
    data,
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#8d97a8", maxTicksLimit: 8, maxRotation: 0 }, grid: { color: "#222833" } },
        y: { ticks: { color: "#8d97a8" }, grid: { color: "#222833" } },
      },
    },
  });
}

function pushLive(ts, value) {
  if (!chart) {
    buildChart([{ ts: "Live", value }, { ts: "Live", value }], []);
    return;
  }
  const labels = chart.data.labels;
  const eq = chart.data.datasets[0].data;
  const spy = chart.data.datasets[1].data;
  if (labels.length && labels[labels.length - 1] === "Live") {
    eq[eq.length - 1] = value;
  } else {
    labels.push("Live");
    eq.push(value);
    spy.push(spy.at(-1) ?? null);
  }
  chart.data.datasets[0].pointRadius = eq.map((_, i) => (i === eq.length - 1 ? 3 : 0));
  chart.update("none");
}

async function loadChart() {
  const data = await api("/api/chart");
  buildChart(data.equity || [], data.spy || []);
}

async function loadStatic() {
  const [hold, blot] = await Promise.all([api("/api/holdings"), api("/api/blotter")]);
  $("holdings-body").innerHTML =
    (hold.holdings || [])
      .map(
        (h) => `<tr>
        <td>${h.symbol}</td>
        <td>${h.qty.toFixed(4)}</td>
        <td>${money(h.price)}</td>
        <td>${money(h.market_value)}</td>
        <td class="${h.pnl >= 0 ? "up" : "down"}">${money(h.pnl)}</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="5" class="muted">—</td></tr>`;
  $("cash-line").textContent = "Cash " + money(hold.cash);
  $("blotter-body").innerHTML =
    (blot.fills || [])
      .map(
        (f) => `<tr>
        <td>${(f.ts || "").replace("T", " ").slice(5, 19)}</td>
        <td>${f.side}</td>
        <td>${f.symbol}</td>
        <td>${Number(f.qty).toFixed(4)}</td>
        <td>${money(f.price)}</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="5" class="muted">—</td></tr>`;
}

async function tick() {
  const live = await api("/api/live");
  $("equity-value").textContent = money(live.equity);
  $("equity-pnl").textContent = `${money(live.pnl)}  (${pct(live.pnl_pct)})`;
  $("equity-pnl").className = "pnl " + (live.pnl >= 0 ? "up" : "down");
  $("phase").textContent = live.phase || "—";
  $("btn-pause").dataset.on = live.paused ? "1" : "0";
  pushLive(live.ts, live.equity);
}

async function post(path, body) {
  await api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  await loadStatic();
  await loadChart();
  await tick();
}

$("btn-pause").onclick = () => post("/api/control", { paused: $("btn-pause").dataset.on !== "1" });
$("btn-add").onclick = () => post("/api/cash", { action: "add", amount: Number($("cash-amt").value || 500) });
$("btn-deposit").onclick = () => post("/api/cash", { action: "deposit", amount: Number($("cash-amt").value || 500) });
$("btn-set").onclick = () => post("/api/cash", { action: "set", amount: Number($("cash-set").value) });
$("btn-to-pos").onclick = () => post("/api/transfer", { src: "day", dst: "position", amount: Number($("mv-amt").value) });
$("btn-to-day").onclick = () => post("/api/transfer", { src: "position", dst: "day", amount: Number($("mv-amt").value) });
$("btn-rebalance").onclick = () => post("/api/run/position", {});
$("btn-order").onclick = () => {
  const body = {
    symbol: $("ord-sym").value,
    side: $("ord-side").value,
  };
  if ($("ord-qty").value) body.qty = Number($("ord-qty").value);
  if ($("ord-amt").value) body.amount = Number($("ord-amt").value);
  return post("/api/order", body);
};

Promise.all([loadChart(), loadStatic()])
  .then(tick)
  .catch((err) => {
    $("equity-pnl").textContent = String(err);
  });
setInterval(() => tick().catch(() => {}), 1000);
setInterval(() => loadStatic().catch(() => {}), 15000);
setInterval(() => loadChart().catch(() => {}), 60000);
