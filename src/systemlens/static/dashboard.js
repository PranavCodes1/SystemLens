"use strict";

const byId = (id) => document.getElementById(id);
const chartCanvas = byId("history-chart");
const chartContext = chartCanvas.getContext("2d");
let latestHistory = [];

function formatBytes(value) {
  let amount = Number(value) || 0;
  for (const unit of ["B", "KiB", "MiB", "GiB", "TiB"]) {
    if (amount < 1024 || unit === "TiB") return `${amount.toFixed(1)} ${unit}`;
    amount /= 1024;
  }
  return `${amount.toFixed(1)} TiB`;
}

function formatDuration(seconds) {
  const totalMinutes = Math.floor(seconds / 60);
  const days = Math.floor(totalMinutes / 1440);
  const hours = Math.floor((totalMinutes % 1440) / 60);
  const minutes = totalMinutes % 60;
  return days ? `${days}d ${hours}h ${minutes}m` : `${hours}h ${minutes}m`;
}

async function getJson(path) {
  const response = await fetch(path, { cache: "no-store", headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`Local dashboard returned ${response.status}`);
  return response.json();
}

function updateMetric(valueId, barId, value, detailId, detail) {
  const percent = Math.max(0, Math.min(100, Number(value) || 0));
  byId(valueId).textContent = percent.toFixed(1);
  byId(barId).style.width = `${percent}%`;
  if (detailId) byId(detailId).textContent = detail;
}

function renderProcesses(processes) {
  const body = byId("process-list");
  body.replaceChildren();
  for (const process of processes || []) {
    const row = document.createElement("tr");
    for (const value of [process.name, `${Number(process.cpu_percent).toFixed(1)}%`, `${Number(process.memory_percent).toFixed(1)}%`]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    }
    body.appendChild(row);
  }
  if (!body.children.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 3;
    cell.className = "muted-cell";
    cell.textContent = "No process information available.";
    row.appendChild(cell);
    body.appendChild(row);
  }
}

function renderAlerts(alerts) {
  const panel = byId("alerts-panel");
  const list = byId("alert-list");
  list.replaceChildren();
  panel.hidden = !alerts || alerts.length === 0;
  byId("warning-count").textContent = String(alerts ? alerts.length : 0);
  for (const alert of alerts || []) {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    const detail = document.createElement("span");
    title.textContent = alert.title;
    detail.textContent = `${Number(alert.value_percent).toFixed(1)}% now · limit ${Number(alert.threshold_percent).toFixed(0)}% · sustained about ${Number(alert.duration_seconds).toFixed(0)}s`;
    item.append(title, detail);
    list.appendChild(item);
  }
}

function renderDiagnostics(report) {
  byId("diagnostic-summary").textContent = report.summary;
  const list = byId("diagnostic-findings");
  list.replaceChildren();
  for (const finding of report.findings || []) {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    const evidence = document.createElement("span");
    title.textContent = finding.title;
    evidence.textContent = finding.evidence;
    item.append(title, evidence);
    list.appendChild(item);
  }
}

function renderMarkers(markers) {
  const list = byId("marker-list");
  list.replaceChildren();
  if (!markers || markers.length === 0) {
    const item = document.createElement("li");
    item.className = "muted-cell";
    item.textContent = "No markers yet.";
    list.appendChild(item);
    return;
  }
  for (const marker of markers) {
    const item = document.createElement("li");
    const time = document.createElement("time");
    const note = document.createElement("span");
    time.dateTime = marker.created_at;
    time.textContent = new Date(marker.created_at).toLocaleString();
    note.textContent = marker.note;
    item.append(time, note);
    list.appendChild(item);
  }
}

function drawHistory(samples) {
  latestHistory = samples || [];
  const bounds = chartCanvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  chartCanvas.width = Math.max(1, Math.floor(bounds.width * ratio));
  chartCanvas.height = Math.max(1, Math.floor(bounds.height * ratio));
  chartContext.setTransform(ratio, 0, 0, ratio, 0, 0);
  const width = bounds.width;
  const height = bounds.height;
  chartContext.clearRect(0, 0, width, height);

  const styles = getComputedStyle(document.documentElement);
  const series = [
    ["cpu_percent", styles.getPropertyValue("--mint").trim()],
    ["memory_percent", styles.getPropertyValue("--blue").trim()],
    ["disk_percent", styles.getPropertyValue("--amber").trim()],
  ];
  chartContext.font = "10px system-ui, sans-serif";
  chartContext.textBaseline = "middle";
  for (let tick = 0; tick <= 4; tick += 1) {
    const y = 8 + (height - 20) * tick / 4;
    chartContext.beginPath();
    chartContext.strokeStyle = "rgba(129,145,154,.17)";
    chartContext.moveTo(37, y);
    chartContext.lineTo(width - 4, y);
    chartContext.stroke();
    chartContext.fillStyle = "#81919a";
    chartContext.fillText(`${100 - tick * 25}%`, 0, y);
  }

  if (!latestHistory.length) {
    byId("chart-empty").hidden = false;
    byId("sample-count").textContent = "No saved samples yet";
    return;
  }
  byId("chart-empty").hidden = true;
  for (const [key, color] of series) {
    chartContext.beginPath();
    chartContext.strokeStyle = color;
    chartContext.lineWidth = 2;
    latestHistory.forEach((sample, index) => {
      const x = 38 + (width - 43) * (latestHistory.length === 1 ? 1 : index / (latestHistory.length - 1));
      const value = Math.max(0, Math.min(100, Number(sample[key]) || 0));
      const y = 8 + (height - 20) * (1 - value / 100);
      if (index === 0) chartContext.moveTo(x, y);
      else chartContext.lineTo(x, y);
    });
    chartContext.stroke();
  }
  byId("sample-count").textContent = `${latestHistory.length} minute averages`;
}

async function refreshCurrent() {
  const current = await getJson("/api/current");
  byId("hostname").textContent = current.hostname;
  byId("operating-system").textContent = current.operating_system;
  byId("uptime").textContent = formatDuration(current.uptime_seconds);

  updateMetric("cpu-value", "cpu-bar", current.cpu.usage_percent, "cpu-detail", `${current.cpu.logical_cores} logical cores`);
  updateMetric("memory-value", "memory-bar", current.memory.usage_percent, "memory-detail", `${formatBytes(current.memory.used_bytes)} used · ${formatBytes(current.memory.available_bytes)} available`);
  updateMetric("disk-value", "disk-bar", current.disk.usage_percent, "disk-detail", `${formatBytes(current.disk.used_bytes)} used · ${formatBytes(current.disk.free_bytes)} free`);

  byId("network-down").textContent = `${formatBytes(current.network.received_bytes_per_second)}/s`;
  byId("network-up").textContent = `${formatBytes(current.network.sent_bytes_per_second)}/s`;
  byId("disk-read").textContent = `${formatBytes(current.disk.read_bytes_per_second)}/s`;
  byId("disk-write").textContent = `${formatBytes(current.disk.write_bytes_per_second)}/s`;
  renderProcesses(current.processes);
  renderAlerts(current.alerts);
  byId("status-message").textContent = "";
}

async function refreshHistory() {
  const hours = byId("history-window").value;
  const history = await getJson(`/api/history?hours=${encodeURIComponent(hours)}`);
  drawHistory(history.samples);
  renderMarkers(history.markers);
}

async function refreshDiagnostics() {
  const report = await getJson("/api/diagnostics");
  renderDiagnostics(report);
}

async function refreshDashboard() {
  try {
    await Promise.all([refreshCurrent(), refreshHistory(), refreshDiagnostics()]);
  } catch (error) {
    byId("status-message").textContent = `${error.message}. Retrying locally…`;
  }
}

byId("history-window").addEventListener("change", refreshHistory);
byId("marker-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = byId("marker-note");
  const status = byId("marker-status");
  const note = input.value.trim();
  if (!note) return;
  status.textContent = "Saving to local history…";
  try {
    const response = await fetch("/api/markers", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ note }),
      cache: "no-store",
    });
    if (!response.ok) throw new Error(`Could not save marker (${response.status})`);
    input.value = "";
    status.textContent = "Saved on this device for up to 7 days.";
    await refreshHistory();
  } catch (error) {
    status.textContent = `${error.message}. The note was not confirmed as saved.`;
  }
});
window.addEventListener("resize", () => drawHistory(latestHistory));
refreshDashboard();
window.setInterval(refreshCurrent, 2000);
window.setInterval(refreshHistory, 15000);
window.setInterval(refreshDiagnostics, 30000);
