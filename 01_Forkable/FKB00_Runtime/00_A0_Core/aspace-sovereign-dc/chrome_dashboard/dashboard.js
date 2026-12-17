const RELAY_API = "http://127.0.0.1:54300/api/dashboard";
const ROTATE_API = "http://127.0.0.1:54300/api/dashboard/rotate-token";

let currentData = null;

if (window.innerWidth > 620) {
  document.body.classList.add("fullpage");
}

function showToast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 1800);
}

async function copyText(text, label) {
  await navigator.clipboard.writeText(text);
  showToast(label || "Copié !");
}

function badgeClass(state) {
  const s = String(state || "").toUpperCase();
  if (["ONLINE", "UP", "SUCCEEDED", "ALLOW"].includes(s)) return "green";
  if (["DEGRADED", "NOT_CONFIRMED", "PENDING"].includes(s)) return "amber";
  return "red";
}

function render(d) {
  currentData = d;
  document.getElementById("error-banner").style.display = "none";

  const dev = d.device || {};
  const online = dev.state === "ONLINE";
  document.getElementById("dev-name").textContent = dev.name || "Amd-PC";
  document.getElementById("dev-dot").className = "dot " + (online ? "online" : "offline");
  const badge = document.getElementById("dev-badge");
  badge.textContent = dev.state || "OFFLINE";
  badge.className = "badge " + badgeClass(dev.state);
  document.getElementById("sup-meta").textContent = `SUP PID ${dev.supervisor_pid || "—"} · GEN ${dev.generation || "—"}`;
  document.getElementById("gw-url").textContent = dev.gateway_url || "—";
  document.getElementById("allowed-root").textContent = dev.allowed_root || "—";

  const u = d.usage || {};
  document.getElementById("stat-month").textContent = `${u.month_calls ?? 0} / ∞`;
  document.getElementById("stat-rate").textContent = `${u.success_rate ?? 100}%`;
  document.getElementById("stat-replays").textContent = `${u.replays ?? 0} replays idempotents`;
  document.getElementById("stat-worker").textContent = dev.browser_worker || "—";
  document.getElementById("usage-total").textContent = `${u.total_calls ?? 0} total`;

  // Services
  const svcList = document.getElementById("service-list");
  svcList.innerHTML = "";
  const ports = dev.ports || {};
  const pids = dev.pids || {};
  const svcs = d.services || {};
  const items = [
    { key: "m0", label: "M0 Filesystem", port: ports.filesystem, pid: pids.m0, state: svcs.filesystem?.aggregate || (pids.m0 ? "ONLINE" : "OFFLINE") },
    { key: "process", label: "Process Broker", port: ports.process, pid: pids.process, state: svcs.process?.aggregate || (pids.process ? "ONLINE" : "OFFLINE") },
    { key: "session", label: "M1 Session", port: ports.session, pid: pids.session, state: svcs.browser?.aggregate || (pids.session ? "ONLINE" : "OFFLINE") },
    { key: "worker", label: "M1 Worker", port: ports.worker, pid: pids.worker, state: dev.browser_worker || (pids.worker ? "UP" : "OFFLINE") },
    { key: "gateway", label: "AMF Gateway", port: ports.gateway, pid: pids.gateway, state: online ? "ONLINE" : "OFFLINE" },
    { key: "relay", label: "Auth Relay", port: 54300, pid: "FIXED", state: "ONLINE" },
  ];
  for (const it of items) {
    const el = document.createElement("div");
    el.className = "svc";
    el.innerHTML = `<div><strong>${it.label}</strong><small>:${it.port || "—"} · PID ${it.pid || "—"}</small></div><span class="badge ${badgeClass(it.state)}">${it.state}</span>`;
    svcList.appendChild(el);
  }

  // Remote connectors
  const rem = d.remote || {};
  const ep = rem.public_url || rem.relay_url || "http://127.0.0.1:54300/mcp";
  document.getElementById("mcp-endpoint").textContent = ep;
  const tb = document.getElementById("tunnel-badge");
  if (rem.public_url) {
    tb.textContent = `HTTPS Actif (${rem.tunnel_mode || "funnel"})`;
    tb.className = "badge green";
  } else {
    tb.textContent = "Loopback (activer Tailscale Funnel)";
    tb.className = "badge amber";
  }
  const tok = rem.token || "";
  document.getElementById("mcp-token").textContent = tok ? `${tok.slice(0, 10)}••••••••${tok.slice(-4)}` : "—";

  // Usage table
  const utb = document.getElementById("usage-tbody");
  utb.innerHTML = "";
  for (const row of (u.recent || [])) {
    const tr = document.createElement("tr");
    const label = row.capability ? `${row.capability} (${row.action || ""})` : row.tool;
    tr.innerHTML = `<td>${label}</td><td><span class="badge ${badgeClass(row.state)}">${row.state}</span></td><td>${row.latency_ms}</td><td>${row.is_replay ? "YES" : "—"}</td>`;
    utb.appendChild(tr);
  }

  // Receipts table
  const rtb = document.getElementById("receipts-tbody");
  rtb.innerHTML = "";
  for (const r of (d.receipts || [])) {
    const tr = document.createElement("tr");
    const shortId = (r.operation_id || "").slice(0, 22);
    const dec = (r.policy && r.policy.decision) || r.policy_decision || "—";
    tr.innerHTML = `<td title="${r.operation_id}">${shortId}</td><td>${r.action}</td><td><span class="badge ${badgeClass(r.state)}">${r.state}</span></td><td>${dec}</td>`;
    rtb.appendChild(tr);
  }
}

async function load() {
  try {
    const res = await fetch(RELAY_API, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    render(data);
  } catch (e) {
    document.getElementById("error-banner").style.display = "block";
    document.getElementById("dev-badge").textContent = "OFFLINE";
    document.getElementById("dev-badge").className = "badge red";
  }
}

// Tabs
document.querySelectorAll("nav.tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("nav.tabs button").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
  });
});

document.getElementById("btn-refresh").addEventListener("click", load);
document.getElementById("btn-popout").addEventListener("click", () => {
  chrome.tabs.create({ url: chrome.runtime.getURL("dashboard.html") });
});

document.getElementById("btn-copy-url").addEventListener("click", () => {
  const ep = document.getElementById("mcp-endpoint").textContent;
  copyText(ep, "URL MCP copiée !");
});

document.getElementById("btn-copy-token").addEventListener("click", () => {
  const tok = currentData?.remote?.token;
  if (tok) copyText(tok, "Bearer Token copié !");
});

document.getElementById("btn-rotate-token").addEventListener("click", async () => {
  const res = await fetch(ROTATE_API, { method: "POST" });
  if (res.ok) {
    showToast("Nouveau token généré !");
    await load();
  }
});

document.querySelectorAll(".copy-client-url").forEach((btn) => {
  btn.addEventListener("click", () => {
    const rem = currentData?.remote || {};
    const ep = rem.public_url || rem.relay_url || "http://127.0.0.1:54300/mcp";
    const tok = rem.token || "<TOKEN>";
    const snippet = `URL: ${ep}\nAuthorization: Bearer ${tok}`;
    copyText(snippet, `Config ${btn.dataset.client} copiée !`);
  });
});

load();
setInterval(load, 10000);
