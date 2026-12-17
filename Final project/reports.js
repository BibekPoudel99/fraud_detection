
/* ==========================================
   FRAUDGUARD AI - ADMIN REPORTS
   ========================================== */

// Keep true while backend is not connected.
// Change to false after API integration.
const USE_MOCK_DATA = true;

const SUMMARY_API = "/api/reports/summary";
const CSV_EXPORT_API = "/api/exports/csv";
const EXCEL_EXPORT_API = "/api/exports/excel";

const COLORS = {
    LOW: "#10B981",
    REVIEW: "#F59E0B",
    HIGH_RISK: "#EF4444",
    PENDING: "#3B82F6",
    CONFIRMED_FRAUD: "#10B981",
    FALSE_POSITIVE: "#F59E0B"
};

const MOCK_DATA = {
    data_origin: "Synthetic PaySim demonstration dataset",
    total_transactions: 25430,
    flagged_share: 8.7,

    tiers: {
        LOW: 18373,
        REVIEW: 4849,
        HIGH_RISK: 2208
    },

    sources: {
        "Mobile Banking": 11240,
        "Web Banking": 7860,
        "ATM": 4320,
        "POS": 2010
    },

    review_status: {
        PENDING: 18,
        CONFIRMED_FRAUD: 72,
        FALSE_POSITIVE: 14
    },

    model: {
        name: "FraudGuard",
        version: "v1.0.0",
        threshold: 0.70,
        last_updated: "2026-12-16 14:30"
    },

    latency: {
        median_ms: 124,
        p95_ms: 278,
        note: "Latency measures the time taken to get a prediction result. P95 means 95% of measured predictions completed within this time."
    }
};


/* ------------------------------------------
   HELPERS
------------------------------------------ */

const $ = id => document.getElementById(id);

const numberFormat = value =>
    Number(value || 0).toLocaleString("en-US");

function percentage(value, total) {
    if (!total) return "0.0%";
    return ((value / total) * 100).toFixed(1) + "%";
}

function safeNumber(value) {
    const number = Number(value);
    return Number.isFinite(number) && number >= 0 ? number : 0;
}

function escapeXML(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&apos;");
}

function setText(id, value) {
    $(id).textContent = value;
}

function getFilters() {
    return {
        start_date: $("startDate").value,
        end_date: $("endDate").value
    };
}

function validateDates() {
    const { start_date, end_date } = getFilters();

    if (!start_date || !end_date) {
        showError("Please select both start date and end date.");
        return false;
    }

    if (start_date > end_date) {
        showError("Start date cannot be after end date.");
        return false;
    }

    return true;
}

function showError(message) {
    $("errorMessage").textContent = message;
    $("errorMessage").hidden = false;
}

function clearError() {
    $("errorMessage").textContent = "";
    $("errorMessage").hidden = true;
}


/* ------------------------------------------
   MOCK DATA DATE FILTER
------------------------------------------ */

function getMockDataForRange() {
    const { start_date, end_date } = getFilters();

    // Demonstrate the no-data state for a range
    // outside the sample data period.
    if (start_date > "2026-12-16" || end_date < "2026-12-01") {
        return {
            data_origin: MOCK_DATA.data_origin,
            total_transactions: 0,
            flagged_share: 0,
            tiers: { LOW: 0, REVIEW: 0, HIGH_RISK: 0 },
            sources: {
                "Mobile Banking": 0,
                "Web Banking": 0,
                "ATM": 0,
                "POS": 0
            },
            review_status: {
                PENDING: 0,
                CONFIRMED_FRAUD: 0,
                FALSE_POSITIVE: 0
            },
            model: MOCK_DATA.model,
            latency: {
                median_ms: 0,
                p95_ms: 0,
                note: MOCK_DATA.latency.note
            }
        };
    }

    return MOCK_DATA;
}


/* ------------------------------------------
   LOAD SUMMARY API
------------------------------------------ */

async function loadReport() {
    clearError();

    if (!validateDates()) return;

    $("loading").hidden = false;

    try {
        let data;

        if (USE_MOCK_DATA) {
            data = getMockDataForRange();
        } else {
            const params = new URLSearchParams(getFilters());

            const response = await fetch(
                `${SUMMARY_API}?${params.toString()}`,
                {
                    method: "GET",
                    headers: { "Accept": "application/json" }
                }
            );

            if (!response.ok) {
                throw new Error(`Report request failed (${response.status}).`);
            }

            data = await response.json();
        }

        renderReport(data);

    } catch (error) {
        showError(error.message || "Unable to load report.");
    } finally {
        $("loading").hidden = true;
    }
}


/* ------------------------------------------
   RENDER ALL REPORT CONTENT
------------------------------------------ */

function renderReport(data) {
    const tiers = data.tiers || {};
    const sources = data.sources || {};
    const reviews = data.review_status || {};
    const model = data.model || {};
    const latency = data.latency || {};

    const total = safeNumber(data.total_transactions);

    const low = safeNumber(tiers.LOW);
    const review = safeNumber(tiers.REVIEW);
    const high = safeNumber(tiers.HIGH_RISK);

    const flaggedCount = review + high;

    setText("totalTransactions", numberFormat(total));

    // This is explicitly the model's flagged share.
    const flaggedShare = total
        ? (data.flagged_share !== undefined
            ? safeNumber(data.flagged_share)
            : (flaggedCount / total) * 100)
        : 0;

    setText("flaggedShare", flaggedShare.toFixed(1) + "%");

    setText("pendingReviews", numberFormat(reviews.PENDING));
    setText("medianLatency", safeNumber(latency.median_ms) + " ms");
    setText("p95Summary", "P95: " + safeNumber(latency.p95_ms) + " ms");

    setText("dataOrigin",
        "Data origin: " + (data.data_origin || "Not supplied by API.")
    );

    setText("modelName", model.name || "-");
    setText("modelVersion", model.version || "-");
    setText(
        "modelThreshold",
        model.threshold === undefined ? "-" : String(model.threshold)
    );
    setText("modelUpdated", model.last_updated || "-");

    setText("medianDetail", safeNumber(latency.median_ms) + " ms");
    setText("p95Detail", safeNumber(latency.p95_ms) + " ms");
    setText(
        "latencyNote",
        latency.note ||
        "Latency measures the time taken to generate a prediction. P95 means 95% of measured predictions completed within this time."
    );

    renderDonut(
        "riskChart",
        "riskLegend",
        "riskTable",
        [
            { name: "LOW", value: low, color: COLORS.LOW },
            { name: "REVIEW", value: review, color: COLORS.REVIEW },
            { name: "HIGH_RISK", value: high, color: COLORS.HIGH_RISK }
        ]
    );

    renderBars("sourceChart", sources, total);
    renderTable("sourceTable", sources, total);

    renderDonut(
        "reviewChart",
        "reviewLegend",
        "reviewTable",
        [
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
        ]
    );
}


/* ------------------------------------------
   DONUT CHART - SVG
------------------------------------------ */

function renderDonut(chartId, legendId, tableId, items) {
    const total = items.reduce((sum, item) => sum + item.value, 0);

    const radius = 72;
    const circumference = 2 * Math.PI * radius;

    let offset = 0;

    let circles = `
        <svg viewBox="0 0 220 220"
             role="img"
             aria-label="${escapeXML(items.map(item =>
                 `${item.name}: ${item.value}`
             ).join(", "))}">
            <circle cx="110" cy="110" r="${radius}"
                    fill="none" stroke="#26354B" stroke-width="24"/>
    `;

    if (total > 0) {
        items.forEach(item => {
            const length = (item.value / total) * circumference;

            circles += `
                <circle cx="110" cy="110" r="${radius}"
                    fill="none"
                    stroke="${item.color}"
                    stroke-width="24"
                    stroke-dasharray="${length} ${circumference - length}"
                    stroke-dashoffset="${-offset}"
                    transform="rotate(-90 110 110)"/>
            `;

            offset += length;
        });
    }

    const centerText = total > 0
        ? numberFormat(total)
        : "0";

    circles += `
        <text x="110" y="106" text-anchor="middle"
              fill="#F1F5F9" font-size="21" font-weight="700">
            ${centerText}
        </text>
        <text x="110" y="128" text-anchor="middle"
              fill="#94A3B8" font-size="11">
            Total
        </text>
        </svg>
    `;

    $(chartId).innerHTML = circles;

    const legend = $(legendId);
    legend.replaceChildren();

    items.forEach(item => {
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
    });

    const table = $(tableId);
    table.replaceChildren();

    items.forEach(item => {
        const tr = document.createElement("tr");

        [item.name.replaceAll("_", " "),
         numberFormat(item.value),
         percentage(item.value, total)]
            .forEach(value => {
                const td = document.createElement("td");
                td.textContent = value;
                tr.appendChild(td);
            });

        table.appendChild(tr);
    });

    if (total === 0) {
        addEmptyRow(table, 3);
    }
}


/* ------------------------------------------
   SOURCE BAR CHART - HTML/CSS
------------------------------------------ */

function renderBars(containerId, sources, total) {
    const container = $(containerId);
    container.replaceChildren();

    const entries = Object.entries(sources);
    const maxValue = Math.max(0, ...entries.map(([, value]) =>
        safeNumber(value)
    ));

    const colors = ["#3B82F6", "#10B981", "#F59E0B", "#8B5CF6"];

    if (!entries.length || maxValue === 0) {
        const empty = document.createElement("p");
        empty.className = "empty-row";
        empty.textContent = "No source data available for this date range.";
        container.appendChild(empty);
        return;
    }

    entries.forEach(([name, rawValue], index) => {
        const value = safeNumber(rawValue);

        const item = document.createElement("div");
        item.className = "bar-item";

        const number = document.createElement("span");
        number.className = "bar-value";
        number.textContent = numberFormat(value);

        const bar = document.createElement("div");
        bar.className = "bar";
        bar.style.height = `${(value / maxValue) * 145}px`;
        bar.style.backgroundColor = colors[index % colors.length];
        bar.title = `${name}: ${numberFormat(value)}`;

        const label = document.createElement("span");
        label.className = "bar-label";
        label.textContent = name;

        item.append(number, bar, label);
        container.appendChild(item);
    });
}


/* ------------------------------------------
   SOURCE TABLE
------------------------------------------ */

function renderTable(tableId, values, total) {
    const table = $(tableId);
    table.replaceChildren();

    Object.entries(values).forEach(([name, rawValue]) => {
        const value = safeNumber(rawValue);
        const tr = document.createElement("tr");

        [name, numberFormat(value), percentage(value, total)]
            .forEach(text => {
                const td = document.createElement("td");
                td.textContent = text;
                tr.appendChild(td);
            });

        table.appendChild(tr);
    });

    if (Object.keys(values).length === 0) {
        addEmptyRow(table, 3);
    }
}

function addEmptyRow(table, columns) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");

    td.colSpan = columns;
    td.className = "empty-row";
    td.textContent = "No data available for the selected date range.";

    tr.appendChild(td);
    table.appendChild(tr);
}


/* ------------------------------------------
   FILTER FORM
------------------------------------------ */

$("filterForm").addEventListener("submit", event => {
    event.preventDefault();
    loadReport();
});

$("resetBtn").addEventListener("click", () => {
    setDefaultDates();
    loadReport();
});

function setDefaultDates() {
    $("startDate").value = "2026-12-01";
    $("endDate").value = "2026-12-16";
}


/* ------------------------------------------
   EXPORT DOWNLOAD
------------------------------------------ */

async function downloadExport(format) {
    if (!validateDates()) return;

    const button = format === "csv" ? $("csvBtn") : $("excelBtn");
    const originalText = button.innerHTML;

    button.disabled = true;
    button.textContent = "Preparing...";

    try {
        if (USE_MOCK_DATA) {
            downloadMockExport(format);
            return;
        }

        const endpoint = format === "csv"
            ? CSV_EXPORT_API
            : EXCEL_EXPORT_API;

        const params = new URLSearchParams(getFilters());

        const response = await fetch(
            `${endpoint}?${params.toString()}`,
            {
                method: "GET",
                credentials: "same-origin"
            }
        );

        if (!response.ok) {
            throw new Error(`Export failed (${response.status}).`);
        }

        const blob = await response.blob();

        const contentDisposition =
            response.headers.get("Content-Disposition") || "";

        const match = contentDisposition.match(/filename="?([^"]+)"?/i);

        const fallbackName = format === "csv"
            ? "fraudguard-report.csv"
            : "fraudguard-report.xlsx";

        saveBlob(blob, match ? match[1] : fallbackName);

    } catch (error) {
        showError(error.message || "Unable to export report.");
    } finally {
        button.disabled = false;
        button.innerHTML = originalText;
    }
}

function saveBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = filename;

    document.body.appendChild(link);
    link.click();
    link.remove();

    URL.revokeObjectURL(url);
}


/* ------------------------------------------
   MOCK EXPORT
------------------------------------------ */

function downloadMockExport(format) {
    const data = getMockDataForRange();

    const rows = [
        ["Metric", "Value"],
        ["Total Transactions", data.total_transactions],
        ["Model Flagged Share (%)", data.flagged_share],
        ["LOW", data.tiers.LOW],
        ["REVIEW", data.tiers.REVIEW],
        ["HIGH_RISK", data.tiers.HIGH_RISK],
        ["Median Latency (ms)", data.latency.median_ms],
        ["P95 Latency (ms)", data.latency.p95_ms],
        ["Data Origin", data.data_origin]
    ];

    Object.entries(data.sources).forEach(([name, count]) => {
        rows.push([`Source: ${name}`, count]);
    });

    Object.entries(data.review_status).forEach(([name, count]) => {
        rows.push([`Review: ${name}`, count]);
    });

    const csv = rows.map(row =>
        row.map(value => {
            let text = String(value ?? "");

            // Mitigate spreadsheet formula injection in text fields.
            if (/^[\s]*[=+\-@]/.test(text)) {
                text = "'" + text;
            }

            return `"${text.replaceAll('"', '""')}"`;
        }).join(",")
    ).join("\r\n");

    if (format === "csv") {
        const blob = new Blob(["\uFEFF" + csv], {
            type: "text/csv;charset=utf-8"
        });

        saveBlob(blob, "fraudguard-report-demo.csv");
        return;
    }

    // Spreadsheet-compatible XML workbook for the Live Server demo.
    const xmlRows = rows.map(row =>
        `<Row>${row.map(value =>
            `<Cell><Data ss:Type="String">${escapeXML(value)}</Data></Cell>`
        ).join("")}</Row>`
    ).join("");

    const workbook = `<?xml version="1.0"?>
        <?mso-application progid="Excel.Sheet"?>
        <Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
         xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
         <Worksheet ss:Name="FraudGuard Report">
          <Table>${xmlRows}</Table>
         </Worksheet>
        </Workbook>`;

    const blob = new Blob([workbook], {
        type: "application/vnd.ms-excel"
    });

    saveBlob(blob, "fraudguard-report-demo.xls");
}

$("csvBtn").addEventListener("click", () => downloadExport("csv"));
$("excelBtn").addEventListener("click", () => downloadExport("excel"));


/* ------------------------------------------
   PRINT
------------------------------------------ */

$("printBtn").addEventListener("click", () => {
    window.print();
});


/* ------------------------------------------
   INITIALIZE
------------------------------------------ */

setDefaultDates();
loadReport();
