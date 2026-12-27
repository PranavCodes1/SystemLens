"use strict";

const byId = (id) => document.getElementById(id);
const chartCanvas = byId("history-chart");
const chartContext = chartCanvas.getContext("2d");
let latestHistory = [];
let latestMarkers = [];
let latestWindowHours = 24;
let chartLayout = null;
let hoveredIndex = null;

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
    if (marker.id !== undefined) {
      const removeButton = document.createElement("button");
      removeButton.type = "button";
      removeButton.className = "marker-delete";
      removeButton.textContent = "Remove";
      removeButton.setAttribute("aria-label", `Remove marker: ${marker.note}`);
      removeButton.addEventListener("click", () => deleteMarker(marker.id));
      item.appendChild(removeButton);
    }
    list.appendChild(item);
  }
}

async function deleteMarker(markerId) {
  const status = byId("marker-status");
  try {
    const response = await fetch(`/api/markers/${encodeURIComponent(markerId)}`, {
      method: "DELETE",
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) throw new Error(`Could not remove marker (${response.status})`);
    status.textContent = "Marker removed from local history.";
    await refreshHistory();
  } catch (error) {
    status.textContent = `${error.message}.`;
  }
}

function formatAxisTime(timestampMs, windowHours) {
  const date = new Date(timestampMs);
  if (windowHours > 24) {
    return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

function parseTimestamp(value) {
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function getTimeRange(points, markers) {
  const timestamps = points.map((point) => point.timestamp);
  for (const marker of markers) {
    const stamp = parseTimestamp(marker.created_at);
    if (stamp !== null) timestamps.push(stamp);
  }
  if (!timestamps.length) return null;
  let minTime = Math.min(...timestamps);
  let maxTime = Math.max(...timestamps);
  if (minTime === maxTime) {
    minTime -= 60000;
    maxTime += 60000;
  }
  return { minTime, maxTime };
}

function renderTooltip(index, markers) {
  const tooltip = byId("chart-tooltip");
  if (!chartLayout || index === null || index < 0 || index >= chartLayout.points.length) {
    tooltip.hidden = true;
    return;
  }
  const point = chartLayout.points[index];
  const sample = point.sample;
  tooltip.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = new Date(point.timestamp).toLocaleString();
  tooltip.appendChild(title);

  for (const [label, key, color] of chartLayout.series) {
    if (sample[key] === undefined || sample[key] === null) continue;
    const row = document.createElement("div");
    row.className = "chart-tooltip-row";
    const name = document.createElement("span");
    name.textContent = label;
    name.style.color = color;
    const value = document.createElement("span");
    value.textContent = `${Number(sample[key]).toFixed(1)}%`;
    row.append(name, value);
    tooltip.appendChild(row);
  }

  const nearbyMarkers = (markers || []).filter((marker) => {
    const stamp = parseTimestamp(marker.created_at);
    if (stamp === null) return false;
    return Math.abs(stamp - point.timestamp) <= Math.max(90000, chartLayout.spanMs * 0.03);
  });
  for (const marker of nearbyMarkers.slice(0, 2)) {
    const note = document.createElement("div");
    note.className = "chart-tooltip-marker";
    note.textContent = `Marker: ${marker.note}`;
    tooltip.appendChild(note);
  }

  tooltip.hidden = false;
  const maxLeft = Math.max(8, chartLayout.width - tooltip.offsetWidth - 8);
  const preferredLeft = point.x + 12;
  tooltip.style.left = `${preferredLeft > maxLeft ? Math.max(8, point.x - tooltip.offsetWidth - 12) : preferredLeft}px`;
}

function drawHistory(samples, markers = latestMarkers, windowHours = latestWindowHours) {
  latestHistory = samples || [];
  latestMarkers = markers || [];
  latestWindowHours = Number(windowHours) || 24;
  const bounds = chartCanvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  chartCanvas.width = Math.max(1, Math.floor(bounds.width * ratio));
  chartCanvas.height = Math.max(1, Math.floor(bounds.height * ratio));
  chartContext.setTransform(ratio, 0, 0, ratio, 0, 0);
  const width = bounds.width;
  const height = bounds.height;
  chartContext.clearRect(0, 0, width, height);

  const leftPad = 38;
  const rightPad = 8;
  const topPad = 12;
  const bottomPad = 26;
  const plotWidth = Math.max(1, width - leftPad - rightPad);
  const plotHeight = Math.max(1, height - topPad - bottomPad);

  const styles = getComputedStyle(document.documentElement);
  const series = [
    ["CPU", "cpu_percent", styles.getPropertyValue("--mint").trim()],
    ["Memory", "memory_percent", styles.getPropertyValue("--blue").trim()],
    ["Swap", "swap_percent", styles.getPropertyValue("--violet").trim()],
    ["Disk", "disk_percent", styles.getPropertyValue("--amber").trim()],
  ];

  chartContext.font = "10px system-ui, sans-serif";
  chartContext.textBaseline = "middle";
  chartContext.textAlign = "left";
  for (let tick = 0; tick <= 4; tick += 1) {
    const y = topPad + (plotHeight * tick) / 4;
    chartContext.beginPath();
    chartContext.strokeStyle = "rgba(129,145,154,.17)";
    chartContext.lineWidth = 1;
    chartContext.moveTo(leftPad - 1, y);
    chartContext.lineTo(width - rightPad, y);
    chartContext.stroke();
    chartContext.fillStyle = "#81919a";
    chartContext.fillText(`${100 - tick * 25}%`, 0, y);
  }

  const validPoints = latestHistory
    .map((sample) => ({ timestamp: parseTimestamp(sample.captured_at), sample }))
    .filter((entry) => entry.timestamp !== null)
    .sort((a, b) => a.timestamp - b.timestamp);

  if (!validPoints.length) {
    chartLayout = null;
    byId("chart-empty").hidden = false;
    byId("chart-tooltip").hidden = true;
    byId("sample-count").textContent = "No saved samples yet";
    return;
  }

  byId("chart-empty").hidden = true;
  const range = getTimeRange(validPoints, latestMarkers);
  const spanMs = Math.max(1, range.maxTime - range.minTime);
  const toX = (timestamp) => leftPad + ((timestamp - range.minTime) / spanMs) * plotWidth;
  const toY = (value) => topPad + plotHeight * (1 - Math.max(0, Math.min(100, Number(value) || 0)) / 100);

  // X-axis ticks
  const tickCount = width < 480 ? 3 : 5;
  chartContext.fillStyle = "#81919a";
  chartContext.textBaseline = "top";
  for (let tick = 0; tick < tickCount; tick += 1) {
    const fraction = tickCount === 1 ? 0 : tick / (tickCount - 1);
    const stamp = range.minTime + spanMs * fraction;
    const x = leftPad + plotWidth * fraction;
    chartContext.textAlign = tick === 0 ? "left" : tick === tickCount - 1 ? "right" : "center";
    chartContext.fillText(formatAxisTime(stamp, latestWindowHours), x, height - 16);
  }
  chartContext.textAlign = "left";

  // Timeline marker pins
  const markerColor = "rgba(104,226,187,.55)";
  for (const marker of latestMarkers) {
    const stamp = parseTimestamp(marker.created_at);
    if (stamp === null || stamp < range.minTime || stamp > range.maxTime) continue;
    const x = toX(stamp);
    chartContext.save();
    chartContext.setLineDash([4, 4]);
    chartContext.strokeStyle = markerColor;
    chartContext.lineWidth = 1.25;
    chartContext.beginPath();
    chartContext.moveTo(x, topPad);
    chartContext.lineTo(x, topPad + plotHeight);
    chartContext.stroke();
    chartContext.restore();

    chartContext.beginPath();
    chartContext.fillStyle = styles.getPropertyValue("--mint").trim();
    chartContext.arc(x, topPad, 3, 0, Math.PI * 2);
    chartContext.fill();
  }

  // Leave visible gaps when consecutive minute-averaged samples are > 2.5 minutes apart
  const gapThresholdMs = 2.5 * 60 * 1000;
  for (const [, key, color] of series) {
    chartContext.beginPath();
    chartContext.strokeStyle = color;
    chartContext.lineWidth = key === "swap_percent" ? 1.5 : 2;
    let previousStamp = null;
    for (const point of validPoints) {
      if (point.sample[key] === undefined || point.sample[key] === null) {
        previousStamp = null;
        continue;
      }
      const x = toX(point.timestamp);
      const y = toY(point.sample[key]);
      if (previousStamp === null || point.timestamp - previousStamp > gapThresholdMs) {
        chartContext.moveTo(x, y);
      } else {
        chartContext.lineTo(x, y);
      }
      previousStamp = point.timestamp;
    }
    chartContext.stroke();

    // Draw isolated single points so single samples or islands stay visible
    chartContext.fillStyle = color;
    for (let i = 0; i < validPoints.length; i += 1) {
      const point = validPoints[i];
      if (point.sample[key] === undefined || point.sample[key] === null) continue;
      const prev = i > 0 ? validPoints[i - 1].timestamp : null;
      const next = i < validPoints.length - 1 ? validPoints[i + 1].timestamp : null;
      const isolatedLeft = prev === null || point.timestamp - prev > gapThresholdMs;
      const isolatedRight = next === null || next - point.timestamp > gapThresholdMs;
      if (isolatedLeft && isolatedRight) {
        chartContext.beginPath();
        chartContext.arc(toX(point.timestamp), toY(point.sample[key]), 2.5, 0, Math.PI * 2);
        chartContext.fill();
      }
    }
  }

  chartLayout = {
    width,
    spanMs,
    series,
    points: validPoints.map((point) => ({ ...point, x: toX(point.timestamp) })),
  };

  if (hoveredIndex !== null && hoveredIndex < chartLayout.points.length) {
    const active = chartLayout.points[hoveredIndex];
    chartContext.beginPath();
    chartContext.strokeStyle = "rgba(237,244,245,.28)";
    chartContext.lineWidth = 1;
    chartContext.moveTo(active.x, topPad);
    chartContext.lineTo(active.x, topPad + plotHeight);
    chartContext.stroke();
    renderTooltip(hoveredIndex, latestMarkers);
  } else {
    byId("chart-tooltip").hidden = true;
  }

  byId("sample-count").textContent = `${validPoints.length} minute averages`;
}

async function refreshCurrent() {
  const current = await getJson("/api/current");
  byId("hostname").textContent = current.hostname;
  byId("operating-system").textContent = current.operating_system;
  byId("uptime").textContent = formatDuration(current.uptime_seconds);

  const cpuDetail = current.cpu.frequency_mhz
    ? `${current.cpu.logical_cores} logical cores · ${Math.round(current.cpu.frequency_mhz)} MHz`
    : `${current.cpu.logical_cores} logical cores`;
  const memoryDetail = current.memory.swap_total_bytes > 0
    ? `${formatBytes(current.memory.used_bytes)} used · ${formatBytes(current.memory.available_bytes)} free · Swap ${Number(current.memory.swap_percent).toFixed(1)}%`
    : `${formatBytes(current.memory.used_bytes)} used · ${formatBytes(current.memory.available_bytes)} available`;
  updateMetric("cpu-value", "cpu-bar", current.cpu.usage_percent, "cpu-detail", cpuDetail);
  updateMetric("memory-value", "memory-bar", current.memory.usage_percent, "memory-detail", memoryDetail);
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
  drawHistory(history.samples, history.markers, hours);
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
chartCanvas.addEventListener("mousemove", (event) => {
  if (!chartLayout || !chartLayout.points.length) return;
  const rect = chartCanvas.getBoundingClientRect();
  const mouseX = event.clientX - rect.left;
  let nearest = 0;
  let bestDistance = Infinity;
  for (let i = 0; i < chartLayout.points.length; i += 1) {
    const distance = Math.abs(chartLayout.points[i].x - mouseX);
    if (distance < bestDistance) {
      bestDistance = distance;
      nearest = i;
    }
  }
  if (nearest !== hoveredIndex) {
    hoveredIndex = nearest;
    drawHistory(latestHistory, latestMarkers, latestWindowHours);
  }
});
chartCanvas.addEventListener("mouseleave", () => {
  if (hoveredIndex !== null) {
    hoveredIndex = null;
    drawHistory(latestHistory, latestMarkers, latestWindowHours);
  }
});
window.addEventListener("resize", () => drawHistory(latestHistory, latestMarkers, latestWindowHours));
refreshDashboard();
window.setInterval(refreshCurrent, 2000);
window.setInterval(refreshHistory, 15000);
window.setInterval(refreshDiagnostics, 30000);
