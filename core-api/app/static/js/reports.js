
/* FraudGuard AI - Admin Reports (live API data only) */
"use strict";

const SUMMARY_API = "/api/reports/summary";
const CSV_EXPORT_API = "/api/exports/predictions.csv";
const EXCEL_EXPORT_API = "/api/exports/predictions.xlsx";

const COLORS = {
  APPROVE: "#10B981",
  REVIEW: "#F59E0B",
  HIGH_RISK: "#EF4444",
  PENDING: "#3B82F6",
  CONFIRMED_FRAUD: "#10B981",
  FALSE_POSITIVE: "#F59E0B"
};

const $ = id => document.getElementById(id);

const numberFormat = value =>
  Number(value || 0).toLocaleString("en-US");

const safeNumber = value => {
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : 0;
};

const percentage = (value, total) =>
  total ? `${((value / total) * 100).toFixed(1)}%` : "0.0%";


function setText(id, value) {
  const element = $(id);
  if (element) element.textContent = value;
}

function showError(message) {
  setText("errorMessage", message);
  $("errorMessage").hidden = false;
}

function clearError() {
  setText("errorMessage", "");
  $("errorMessage").hidden = true;
}

function getDateFilters() {
  const start = $("startDate").value;
  const end = $("endDate").value;

  if (!start || !end || start > end) {
    throw new Error("Please provide a valid date range.");
  }

  return {
    date_from: `${start}T00:00:00.000Z`,
    date_to: `${end}T23:59:59.999Z`
  };
}

function dateParams() {
  return new URLSearchParams(getDateFilters());
}

async function requestJson(url) {
  const response = await fetch(url, {
    method: "GET",
    credentials: "same-origin",
    headers: { Accept: "application/json" }
  });

  if (response.status === 401) {
    window.location.assign("/login");
    throw new Error("Your session has expired. Please sign in again.");
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status}).`;

    try {
      const body = await response.json();

      if (body.detail) {
        detail = typeof body.detail === "string"
          ? body.detail
          : JSON.stringify(body.detail);
      }
    } catch {
      // Keep the HTTP status message.
    }

    throw new Error(detail);
  }

  return response.json();
}

async function loadReport() {
  clearError();
  $("loading").hidden = false;

  try {
    const params = dateParams();
    const data = await requestJson(
      `${SUMMARY_API}?${params.toString()}`
    );

    renderReport(data);
  } catch (error) {
    showError(error.message || "Unable to load report data.");
  } finally {
    $("loading").hidden = true;
  }
}

function renderReport(data) {
  const tiers = data.tier_counts || {};
  const sources = data.source_counts || {};
  const reviews = data.review_status_counts || {};
  const model = data.model_snapshot || {};
  const latency = data.latency || {};


  const e2e = latency.end_to_end_latency_ms || {};
  const inference = latency.inference_ms || {};

  const total = safeNumber(data.total_predictions);
  const flaggedShare = safeNumber(data.flagged_share) * 100;

  setText("totalTransactions", numberFormat(total));
  setText("flaggedShare", `${flaggedShare.toFixed(1)}%`);
  setText("pendingReviews", numberFormat(reviews.PENDING));
  setText("medianLatency", `${safeNumber(e2e.median).toFixed(1)} ms`);
  setText("p95Summary", `P95: ${safeNumber(e2e.p95).toFixed(1)} ms`);

setText(
  "dataOrigin",
  data.data_origin_note ||
  "Model metrics use synthetic PaySim data and do not establish performance on real Nepalese transactions."
);
  setText("modelName", model.algorithm || "-");
  setText("modelVersion", model.version || "-");



    setText(
    "modelThreshold",
    model.threshold_review != null && model.threshold_high_risk != null
        ? `Review: ${model.threshold_review} / High risk: ${model.threshold_high_risk}`
        : "-"
    );

    setText(
    "modelUpdated",
    model.created_at ? new Date(model.created_at).toLocaleString() : "-"
    );

  setText("medianDetail", `${safeNumber(e2e.median).toFixed(1)} ms`);
  setText("p95Detail", `${safeNumber(e2e.p95).toFixed(1)} ms`);

  setText("latencyNote", latency.note || "Replay latency statistics.");

  renderDonut("riskChart", "riskLegend", "riskTable", [
    {
      name: "APPROVE",
      value: safeNumber(tiers.APPROVE),
      color: COLORS.APPROVE
    },
    {
      name: "REVIEW",
      value: safeNumber(tiers.REVIEW),
      color: COLORS.REVIEW
    },
    {
      name: "HIGH_RISK",
      value: safeNumber(tiers.HIGH_RISK),
      color: COLORS.HIGH_RISK
    }
  ]);

  renderBars("sourceChart", sources);
  renderTable("sourceTable", sources, total);

  renderDonut("reviewChart", "reviewLegend", "reviewTable", [
    {
      name: "PENDING",
      value: safeNumber(reviews.PENDING),
      color: COLORS.PENDING
    },
    {
      name: "CONFIRMED_FRAUD",
      value: safeNumber(reviews.CONFIRMED_FRAUD),
      color: COLORS.CONFIRMED_FRAUD
    },
    {
      name: "FALSE_POSITIVE",
      value: safeNumber(reviews.FALSE_POSITIVE),
      color: COLORS.FALSE_POSITIVE
    }
  ]);
}

function renderDonut(chartId, legendId, tableId, items) {
  const total = items.reduce(
    (sum, item) => sum + item.value,
    0
  );

  const radius = 72;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;

  let svg = `
    <svg viewBox="0 0 220 220"
         role="img"
         aria-label="${items.map(
           item => `${item.name}: ${item.value}`
         ).join(", ")}">
      <circle cx="110" cy="110" r="${radius}"
              fill="none"
              stroke="#26354B"
              stroke-width="24"/>
  `;

  if (total > 0) {
    for (const item of items) {
      const length = item.value / total * circumference;

      svg += `
        <circle cx="110" cy="110" r="${radius}"
                fill="none"
                stroke="${item.color}"
                stroke-width="24"
                stroke-dasharray="${length} ${circumference - length}"
                stroke-dashoffset="${-offset}"
                transform="rotate(-90 110 110)"/>
      `;

      offset += length;
    }
  }

  svg += `
      <text x="110" y="106"
            text-anchor="middle"
            fill="#F1F5F9"
            font-size="21"
            font-weight="700">
        ${numberFormat(total)}
      </text>
      <text x="110" y="128"
            text-anchor="middle"
            fill="#94A3B8"
            font-size="11">
        Total
      </text>
    </svg>
  `;

  $(chartId).innerHTML = svg;

  const legend = $(legendId);
  legend.replaceChildren();

  for (const item of items) {
    const row = document.createElement("div");
    row.className = "legend-item";

    const dot = document.createElement("span");
    dot.className = "legend-color";
    dot.style.backgroundColor = item.color;

    const name = document.createElement("span");
    name.textContent = item.name.replaceAll("_", " ");

    const value = document.createElement("strong");
    value.className = "legend-value";
    value.textContent = percentage(item.value, total);

    row.append(dot, name, value);
    legend.appendChild(row);
  }

  const table = $(tableId);
  table.replaceChildren();

  for (const item of items) {
    const row = document.createElement("tr");

    for (const value of [
      item.name.replaceAll("_", " "),
      numberFormat(item.value),
      percentage(item.value, total)
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    }

    table.appendChild(row);
  }

  if (!total) addEmptyRow(table, 3);
}

function renderBars(containerId, values) {
  const container = $(containerId);
  container.replaceChildren();

  const entries = Object.entries(values || {});

  const max = Math.max(
    0,
    ...entries.map(([, value]) => safeNumber(value))
  );

  const colors = [
    "#3B82F6",
    "#10B981",
    "#F59E0B",
    "#8B5CF6"
  ];

  if (!entries.length || max === 0) {
    const empty = document.createElement("p");
    empty.className = "empty-row";
    empty.textContent = "No source data available for this date range.";
    container.appendChild(empty);
    return;
  }

  entries.forEach(([name, raw], index) => {
    const value = safeNumber(raw);

    const item = document.createElement("div");
    item.className = "bar-item";

    const number = document.createElement("span");
    number.className = "bar-value";
    number.textContent = numberFormat(value);

    const bar = document.createElement("div");
    bar.className = "bar";
    bar.style.height = `${value / max * 145}px`;
    bar.style.backgroundColor = colors[index % colors.length];
    bar.title = `${name}: ${numberFormat(value)}`;

    const label = document.createElement("span");
    label.className = "bar-label";
    label.textContent = name;

    item.append(number, bar, label);
    container.appendChild(item);
  });
}

function renderTable(tableId, values, total) {
  const table = $(tableId);
  table.replaceChildren();

  for (const [name, raw] of Object.entries(values || {})) {
    const value = safeNumber(raw);
    const row = document.createElement("tr");

    for (const text of [
      name,
      numberFormat(value),
      percentage(value, total)
    ]) {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.appendChild(cell);
    }

    table.appendChild(row);
  }

  if (!Object.keys(values || {}).length) {
    addEmptyRow(table, 3);
  }
}

function addEmptyRow(table, columns) {
  const row = document.createElement("tr");
  const cell = document.createElement("td");

  cell.colSpan = columns;
  cell.className = "empty-row";
  cell.textContent =
    "No data available for the selected date range.";

  row.appendChild(cell);
  table.appendChild(row);
}

async function downloadExport(format) {
  clearError();

  const button = format === "csv"
    ? $("csvBtn")
    : $("excelBtn");

  const originalText = button.textContent;

  button.disabled = true;
  button.textContent = "Preparing...";

  try {
    const endpoint = format === "csv"
      ? CSV_EXPORT_API
      : EXCEL_EXPORT_API;

    const response = await fetch(
      `${endpoint}?${dateParams().toString()}`,
      {
        method: "GET",
        credentials: "same-origin"
      }
    );

    if (response.status === 401) {
      window.location.assign("/login");
      throw new Error("Your session has expired. Please sign in again.");
    }

    if (!response.ok) {
      let detail = `Export failed (${response.status}).`;

      try {
        const body = await response.json();
        if (body.detail) detail = body.detail;
      } catch {
        // No JSON error body.
      }

      throw new Error(detail);
    }

    const blob = await response.blob();
    const disposition =
      response.headers.get("Content-Disposition") || "";

    const match = disposition.match(/filename="?([^";]+)"?/i);

    const fallback = format === "csv"
      ? "predictions.csv"
      : "predictions.xlsx";

    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");
    link.href = url;
    link.download = match ? match[1] : fallback;

    document.body.appendChild(link);
    link.click();
    link.remove();

    URL.revokeObjectURL(url);
  } catch (error) {
    showError(error.message || "Unable to export predictions.");
  } finally {
    button.disabled = false;
    button.textContent = originalText;
  }
}

function setDefaultDates() {
  const today = new Date();

  const end = today.toISOString().slice(0, 10);

  const startDate = new Date(today);
  startDate.setUTCDate(startDate.getUTCDate() - 30);

  $("startDate").value = startDate.toISOString().slice(0, 10);
  $("endDate").value = end;
}

$("filterForm").addEventListener("submit", event => {
  event.preventDefault();
  loadReport();
});

$("resetBtn").addEventListener("click", () => {
  setDefaultDates();
  loadReport();
});

$("csvBtn").addEventListener("click", () => {
  downloadExport("csv");
});

$("excelBtn").addEventListener("click", () => {
  downloadExport("excel");
});

$("printBtn").addEventListener("click", () => {
  window.print();
});

setDefaultDates();
loadReport();
