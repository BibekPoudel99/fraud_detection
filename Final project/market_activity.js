
/* ==========================================
   FRAUDGUARD AI - NEPSE MARKET ACTIVITY
   S2-C7 | Member C
========================================== */

/*
  TESTING:
  true  = Use sample data with VS Code Live Server
  false = Fetch data from Flask backend

  When the source decision changes, update only
  DATA_ORIGIN_LABEL and NOTICE_TEXT below.
*/

const USE_MOCK_DATA = true;

const API_URL = "/api/nepse/activity";

const DATA_ORIGIN_LABEL = "Synthetic demonstration data";

const NOTICE_TEXT =
    "Synthetic demonstration data (or the confirmed source, once chosen). " +
    "Statistical anomaly flags, not confirmed market manipulation or fraud.";

const PAGE_SIZE = 10;

let currentPage = 1;
let allActivities = [];
let filteredActivities = [];
let selectedActivity = null;
let serverTotal = null;
let serverSummary = null;
let serverTrend = null;

const elements = {
    total: document.getElementById("totalActivities"),
    flagged: document.getElementById("anomalyActivities"),
    normal: document.getElementById("normalActivities"),
    latest: document.getElementById("latestUpdate"),

    symbol: document.getElementById("symbolFilter"),
    type: document.getElementById("activityTypeFilter"),
    status: document.getElementById("statusFilter"),
    start: document.getElementById("startDate"),
    end: document.getElementById("endDate"),

    form: document.getElementById("filterForm"),
    reset: document.getElementById("resetFilters"),

    table: document.getElementById("activityTableBody"),
    chart: document.getElementById("activityChart"),
    trendTable: document.getElementById("trendTableBody"),

    count: document.getElementById("recordCount"),
    paginationInfo: document.getElementById("paginationInfo"),
    pageNumber: document.getElementById("pageNumber"),
    previous: document.getElementById("prevPage"),
    next: document.getElementById("nextPage"),

    modal: document.getElementById("detailsModal"),
    modalBody: document.getElementById("modalBody"),
    closeModal: document.getElementById("closeModal"),

    noticeTitle: document.getElementById("noticeTitle"),
    noticeText: document.getElementById("noticeText")
};

/* ==========================================
   SAMPLE DATA
========================================== */

const MOCK_ACTIVITIES = [
    {
        id: "NEP-001",
        symbol: "NABIL",
        timestamp: "2026-12-17T10:45:00+05:45",
        ltp: 520.50,
        volume: 25000,
        change_percent: 4.25,
        activity_type: "VOLUME_SPIKE",
        anomaly_status: "FLAGGED",
        description: "Unusually high trading volume detected."
    },
    {
        id: "NEP-002",
        symbol: "NICA",
        timestamp: "2026-12-17T10:35:00+05:45",
        ltp: 710.00,
        volume: 8500,
        change_percent: 0.85,
        activity_type: "TRADING_ACTIVITY",
        anomaly_status: "NORMAL",
        description: "Trading activity within the observed range."
    },
    {
        id: "NEP-003",
        symbol: "SHIVM",
        timestamp: "2026-12-17T10:25:00+05:45",
        ltp: 620.75,
        volume: 40000,
        change_percent: 7.15,
        activity_type: "PRICE_MOVEMENT",
        anomaly_status: "FLAGGED",
        description: "Unusual price movement detected."
    },
    {
        id: "NEP-004",
        symbol: "NABIL",
        timestamp: "2026-12-17T10:15:00+05:45",
        ltp: 516.00,
        volume: 12000,
        change_percent: 0.50,
        activity_type: "TRADING_ACTIVITY",
        anomaly_status: "NORMAL",
        description: "Activity within the observed range."
    },
    {
        id: "NEP-005",
        symbol: "HDL",
        timestamp: "2026-12-17T10:05:00+05:45",
        ltp: 1150.00,
        volume: 32000,
        change_percent: -5.20,
        activity_type: "PRICE_MOVEMENT",
        anomaly_status: "FLAGGED",
        description: "Unusual price movement detected."
    },
    {
        id: "NEP-006",
        symbol: "NICA",
        timestamp: "2026-12-17T09:55:00+05:45",
        ltp: 705.00,
        volume: 6000,
        change_percent: 0.25,
        activity_type: "TRADING_ACTIVITY",
        anomaly_status: "NORMAL",
        description: "Regular trading activity."
    },
    {
        id: "NEP-007",
        symbol: "UPPER",
        timestamp: "2026-12-17T09:45:00+05:45",
        ltp: 210.50,
        volume: 52000,
        change_percent: 6.80,
        activity_type: "VOLUME_SPIKE",
        anomaly_status: "FLAGGED",
        description: "Trading volume exceeded the statistical threshold."
    },
    {
        id: "NEP-008",
        symbol: "CHCL",
        timestamp: "2026-12-17T09:35:00+05:45",
        ltp: 580.00,
        volume: 4500,
        change_percent: -0.30,
        activity_type: "TRADING_ACTIVITY",
        anomaly_status: "NORMAL",
        description: "Activity within the observed range."
    },
    {
        id: "NEP-009",
        symbol: "SHIVM",
        timestamp: "2026-12-17T09:25:00+05:45",
        ltp: 615.00,
        volume: 18000,
        change_percent: 1.20,
        activity_type: "TRADING_ACTIVITY",
        anomaly_status: "NORMAL",
        description: "Regular trading activity."
    },
    {
        id: "NEP-010",
        symbol: "HDL",
        timestamp: "2026-12-17T09:15:00+05:45",
        ltp: 1160.00,
        volume: 27000,
        change_percent: 3.50,
        activity_type: "VOLUME_SPIKE",
        anomaly_status: "FLAGGED",
        description: "Unusually high activity volume detected."
    },
    {
        id: "NEP-011",
        symbol: "NABIL",
        timestamp: "2026-12-16T14:30:00+05:45",
        ltp: 514.00,
        volume: 9000,
        change_percent: 0.40,
        activity_type: "TRADING_ACTIVITY",
        anomaly_status: "NORMAL",
        description: "Activity within the observed range."
    },
    {
        id: "NEP-012",
        symbol: "UPPER",
        timestamp: "2026-12-16T14:15:00+05:45",
        ltp: 208.00,
        volume: 35000,
        change_percent: 4.80,
        activity_type: "PRICE_MOVEMENT",
        anomaly_status: "FLAGGED",
        description: "Unusual price movement detected."
    }
];

const MOCK_TREND = [
    { date: "Dec 08", volume: 12000 },
    { date: "Dec 09", volume: 18000 },
    { date: "Dec 10", volume: 15000 },
    { date: "Dec 11", volume: 25000 },
    { date: "Dec 12", volume: 19000 },
    { date: "Dec 13", volume: 30000 },
    { date: "Dec 14", volume: 22000 },
    { date: "Dec 15", volume: 27000 },
    { date: "Dec 16", volume: 21000 },
    { date: "Dec 17", volume: 35000 }
];

/* ==========================================
   HELPER FUNCTIONS
========================================== */

function createElement(tag, className, text) {
    const element = document.createElement(tag);

    if (className) {
        element.className = className;
    }

    if (text !== undefined && text !== null) {
        element.textContent = String(text);
    }

    return element;
}

function formatNumber(value) {
    const number = Number(value);

    if (!Number.isFinite(number)) {
        return "--";
    }

    return number.toLocaleString("en-IN");
}

function formatPrice(value) {
    const number = Number(value);

    if (!Number.isFinite(number)) {
        return "--";
    }

    return "Rs. " + number.toFixed(2);
}

function formatDate(value) {
    if (!value) return "--";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return "--";
    }

    return date.toLocaleString("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit"
    });
}

function formatTime(value) {
    if (!value) return "--";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return "--";
    }

    return date.toLocaleTimeString("en-GB", {
        hour: "2-digit",
        minute: "2-digit"
    });
}

function normalizeStatus(value) {
    const status = String(value || "").toUpperCase();

    if (["FLAGGED", "ANOMALY", "ANOMALY_FLAG"].includes(status)) {
        return "FLAGGED";
    }

    return "NORMAL";
}

function getActivityLabel(value) {
    const labels = {
        VOLUME_SPIKE: "Volume Spike",
        PRICE_MOVEMENT: "Price Movement",
        TRADING_ACTIVITY: "Trading Activity"
    };

    return labels[value] || String(value || "Other Activity")
        .replaceAll("_", " ");
}

/* ==========================================
   DATA ORIGIN NOTICE
========================================== */

function renderDataNotice() {
    elements.noticeTitle.textContent =
        "Data Origin: " + DATA_ORIGIN_LABEL;

    elements.noticeText.textContent = NOTICE_TEXT;
}

/* ==========================================
   LOAD DATA
========================================== */

async function loadActivities() {
    elements.table.replaceChildren(
        createElement("tr", "empty-message-row", "Loading activity records...")
    );

    try {
        if (USE_MOCK_DATA) {
            allActivities = [...MOCK_ACTIVITIES];
            serverTotal = null;
            serverSummary = null;
            serverTrend = MOCK_TREND;

            applyMockFilters();
            return;
        }

        await loadFromAPI();

    } catch (error) {
        console.error("Market activity loading error:", error);

        elements.table.replaceChildren();

        const row = createElement("tr");
        const cell = createElement(
            "td",
            "empty-message",
            "Unable to load market activity. Please check the API connection."
        );

        cell.colSpan = 8;
        row.appendChild(cell);
        elements.table.appendChild(row);

        elements.chart.replaceChildren(
            createElement("p", "empty-message", "Chart data unavailable.")
        );
    }
}

/* ==========================================
   API CONNECTION
========================================== */

/*
  Expected example response:

  {
    "items": [
      {
        "id": "NEP-001",
        "symbol": "NABIL",
        "timestamp": "2026-12-17T10:45:00+05:45",
        "ltp": 520.50,
        "volume": 25000,
        "change_percent": 4.25,
        "activity_type": "VOLUME_SPIKE",
        "anomaly_status": "FLAGGED",
        "description": "Unusual volume detected"
      }
    ],
    "total": 100,
    "page": 1,
    "limit": 10,
    "summary": {
      "total_activities": 100,
      "anomaly_flags": 18,
      "normal_activities": 82,
      "latest_update": "2026-12-17T10:45:00+05:45"
    },
    "trend": [
      { "date": "Dec 17", "volume": 25000 }
    ]
  }

  Confirm the real response fields and query parameters
  with the backend team before connecting.
*/

async function loadFromAPI() {
    const params = new URLSearchParams();

    params.set("page", String(currentPage));
    params.set("limit", String(PAGE_SIZE));

    if (elements.symbol.value.trim()) {
        params.set("symbol", elements.symbol.value.trim());
    }

    if (elements.type.value) {
        params.set("activity_type", elements.type.value);
    }

    if (elements.status.value) {
        params.set("anomaly_status", elements.status.value);
    }

    if (elements.start.value) {
        params.set("start_date", elements.start.value);
    }

    if (elements.end.value) {
        params.set("end_date", elements.end.value);
    }

    const response = await fetch(`${API_URL}?${params.toString()}`, {
        method: "GET",
        headers: {
            "Accept": "application/json"
        },
        credentials: "same-origin"
    });

    if (!response.ok) {
        throw new Error(`API request failed: ${response.status}`);
    }

    const data = await response.json();

    if (!Array.isArray(data.items)) {
        throw new Error("API response must contain an items array.");
    }

    allActivities = data.items;
    serverTotal = Number.isFinite(Number(data.total))
        ? Number(data.total)
        : data.items.length;

    serverSummary = data.summary || null;
    serverTrend = Array.isArray(data.trend) ? data.trend : [];

    renderAPIResults(data);
}

/* ==========================================
   FILTERING - MOCK DATA
========================================== */

function applyMockFilters() {
    const symbol = elements.symbol.value.trim().toUpperCase();
    const type = elements.type.value;
    const status = elements.status.value;
    const start = elements.start.value;
    const end = elements.end.value;

    filteredActivities = allActivities.filter(item => {
        const itemSymbol = String(item.symbol || "").toUpperCase();
        const itemStatus = normalizeStatus(item.anomaly_status);
        const itemDate = String(item.timestamp || "").slice(0, 10);

        if (symbol && !itemSymbol.includes(symbol)) return false;
        if (type && item.activity_type !== type) return false;
        if (status && itemStatus !== status) return false;
        if (start && itemDate < start) return false;
        if (end && itemDate > end) return false;

        return true;
    });

    const totalPages = Math.max(
        1,
        Math.ceil(filteredActivities.length / PAGE_SIZE)
    );

    currentPage = Math.min(currentPage, totalPages);

    renderSummary(filteredActivities);
    renderChart(serverTrend || []);
    renderTable();
}

/* ==========================================
   SUMMARY CARDS
========================================== */

function renderSummary(records, summary = null, total = null) {
    const flagged = records.filter(
        item => normalizeStatus(item.anomaly_status) === "FLAGGED"
    );

    const normal = records.filter(
        item => normalizeStatus(item.anomaly_status) === "NORMAL"
    );

    const latestRecord = [...records].sort((a, b) =>
        new Date(b.timestamp) - new Date(a.timestamp)
    )[0];

    elements.total.textContent =
        formatNumber(summary?.total_activities ?? total ?? records.length);

    elements.flagged.textContent =
        formatNumber(summary?.anomaly_flags ?? flagged.length);

    elements.normal.textContent =
        formatNumber(summary?.normal_activities ?? normal.length);

    const latestValue = summary?.latest_update || latestRecord?.timestamp;

    elements.latest.textContent = latestValue
        ? formatTime(latestValue)
        : "--";
}

/* ==========================================
   API RESULTS
========================================== */

function renderAPIResults(data) {
    const totalPages = Math.max(
        1,
        Math.ceil((serverTotal || 0) / PAGE_SIZE)
    );

    renderSummary(allActivities, serverSummary, serverTotal);
    renderChart(serverTrend || []);
    renderTable();
    updatePagination(
        serverTotal || allActivities.length,
        totalPages,
        allActivities.length
    );
}

/* ==========================================
   MARKET ACTIVITY CHART
========================================== */

function renderChart(trend) {
    elements.chart.replaceChildren();
    elements.trendTable.replaceChildren();

    if (!Array.isArray(trend) || trend.length === 0) {
        elements.chart.appendChild(
            createElement("p", "empty-message", "No trend data available.")
        );
        return;
    }

    const validTrend = trend.filter(item =>
        Number.isFinite(Number(item.volume)) && Number(item.volume) >= 0
    );

    if (validTrend.length === 0) {
        elements.chart.appendChild(
            createElement("p", "empty-message", "No valid trend data available.")
        );
        return;
    }

    const maximum = Math.max(...validTrend.map(item => Number(item.volume)), 1);

    validTrend.forEach(item => {
        const volume = Number(item.volume);
        const percentage = Math.max(3, (volume / maximum) * 100);

        const wrapper = createElement("div", "chart-bar-wrapper");
        const bar = createElement("div", "chart-bar");

        bar.style.height = `${percentage}%`;
        bar.title = `${item.date}: ${formatNumber(volume)}`;

        const value = createElement(
            "span",
            "chart-bar-value",
            formatNumber(volume)
        );

        bar.appendChild(value);
        wrapper.appendChild(bar);

        const chartColumn = createElement("div");
        chartColumn.style.flex = "1";
        chartColumn.style.minWidth = "0";

        const date = createElement(
            "div",
            "chart-date",
            item.date || "--"
        );

        chartColumn.appendChild(wrapper);
        chartColumn.appendChild(date);

        elements.chart.appendChild(chartColumn);

        const row = createElement("tr");
        row.appendChild(createElement("td", "", item.date || "--"));
        row.appendChild(createElement("td", "", formatNumber(volume)));

        elements.trendTable.appendChild(row);
    });
}

/* ==========================================
   ACTIVITY TABLE
========================================== */

function renderTable() {
    elements.table.replaceChildren();

    let records;
    let total;

    if (USE_MOCK_DATA) {
        total = filteredActivities.length;

        const startIndex = (currentPage - 1) * PAGE_SIZE;

        records = filteredActivities.slice(
            startIndex,
            startIndex + PAGE_SIZE
        );
    } else {
        records = allActivities;
        total = serverTotal || records.length;
    }

    elements.count.textContent = `${formatNumber(total)} records`;

    if (records.length === 0) {
        const row = createElement("tr");
        const cell = createElement(
            "td",
            "empty-message",
            "No market activity records found."
        );

        cell.colSpan = 8;
        row.appendChild(cell);
        elements.table.appendChild(row);
    } else {
        records.forEach(item => {
            elements.table.appendChild(createActivityRow(item));
        });
    }

    const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

    updatePagination(total, totalPages, records.length);
}

function createActivityRow(item) {
    const row = createElement("tr");

    const symbolCell = createElement(
        "td",
        "symbol-cell",
        item.symbol || "--"
    );

    const dateCell = createElement(
        "td",
        "",
        formatDate(item.timestamp)
    );

    const ltpCell = createElement("td", "", formatPrice(item.ltp));

    const volumeCell = createElement(
        "td",
        "",
        formatNumber(item.volume)
    );

    const change = Number(item.change_percent);
    const changeText = Number.isFinite(change)
        ? `${change > 0 ? "+" : ""}${change.toFixed(2)}%`
        : "--";

    const changeCell = createElement(
        "td",
        Number.isFinite(change)
            ? (change >= 0 ? "positive-change" : "negative-change")
            : "",
        changeText
    );

    const typeCell = createElement(
        "td",
        "",
        getActivityLabel(item.activity_type)
    );

    const status = normalizeStatus(item.anomaly_status);

    const statusCell = createElement("td");
    const statusBadge = createElement(
        "span",
        status === "FLAGGED"
            ? "status-badge status-flagged"
            : "status-badge status-normal",
        status === "FLAGGED" ? "Anomaly Flag" : "Normal"
    );

    statusCell.appendChild(statusBadge);

    const detailsCell = createElement("td");
    const detailsButton = createElement(
        "button",
        "details-btn",
        "View Details"
    );

    detailsButton.type = "button";
    detailsButton.addEventListener("click", () => {
        openDetails(item);
    });

    detailsCell.appendChild(detailsButton);

    [
        symbolCell,
        dateCell,
        ltpCell,
        volumeCell,
        changeCell,
        typeCell,
        statusCell,
        detailsCell
    ].forEach(cell => row.appendChild(cell));

    return row;
}

/* ==========================================
   PAGINATION
========================================== */

function updatePagination(total, totalPages, displayedCount) {
    const start = total === 0
        ? 0
        : (currentPage - 1) * PAGE_SIZE + 1;

    const end = start + displayedCount - 1;

    elements.paginationInfo.textContent =
        `Showing ${start}-${Math.max(start, end)} of ${formatNumber(total)} records`;

    elements.pageNumber.textContent =
        `${currentPage} / ${totalPages}`;

    elements.previous.disabled = currentPage <= 1;
    elements.next.disabled = currentPage >= totalPages;
}

/* ==========================================
   DETAILS MODAL
========================================== */

function addModalRow(label, value) {
    const row = createElement("div", "modal-detail-row");

    row.appendChild(createElement("span", "", label));
    row.appendChild(createElement("span", "", value ?? "--"));

    elements.modalBody.appendChild(row);
}

function openDetails(item) {
    selectedActivity = item;
    elements.modalBody.replaceChildren();

    addModalRow("Record ID", item.id);
    addModalRow("Company Symbol", item.symbol);
    addModalRow("Date / Time", formatDate(item.timestamp));
    addModalRow("Last Traded Price", formatPrice(item.ltp));
    addModalRow("Trading Volume", formatNumber(item.volume));

    const change = Number(item.change_percent);
    addModalRow(
        "Change %",
        Number.isFinite(change) ? `${change.toFixed(2)}%` : "--"
    );

    addModalRow("Activity Type", getActivityLabel(item.activity_type));

    addModalRow(
        "Statistical Status",
        normalizeStatus(item.anomaly_status) === "FLAGGED"
            ? "Anomaly Flag"
            : "Normal"
    );

    addModalRow("Description", item.description || "No additional details.");

    elements.modal.hidden = false;
}

function closeDetails() {
    elements.modal.hidden = true;
    selectedActivity = null;
}

/* ==========================================
   FILTER EVENTS
========================================== */

elements.form.addEventListener("submit", event => {
    event.preventDefault();

    currentPage = 1;

    if (USE_MOCK_DATA) {
        applyMockFilters();
    } else {
        loadActivities();
    }
});

elements.reset.addEventListener("click", () => {
    elements.form.reset();
    currentPage = 1;

    if (USE_MOCK_DATA) {
        applyMockFilters();
    } else {
        loadActivities();
    }
});

/* ==========================================
   PAGINATION EVENTS
========================================== */

elements.previous.addEventListener("click", () => {
    if (currentPage <= 1) return;

    currentPage--;

    if (USE_MOCK_DATA) {
        renderTable();
    } else {
        loadActivities();
    }
});

elements.next.addEventListener("click", () => {
    const total = USE_MOCK_DATA
        ? filteredActivities.length
        : serverTotal || allActivities.length;

    const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

    if (currentPage >= totalPages) return;

    currentPage++;

    if (USE_MOCK_DATA) {
        renderTable();
    } else {
        loadActivities();
    }
});

/* ==========================================
   MODAL EVENTS
========================================== */

elements.closeModal.addEventListener("click", closeDetails);

elements.modal.addEventListener("click", event => {
    if (event.target === elements.modal) {
        closeDetails();
    }
});

document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !elements.modal.hidden) {
        closeDetails();
    }
});

/* ==========================================
   MOBILE SIDEBAR
========================================== */

const menuToggle = document.getElementById("menuToggle");
const sidebar = document.getElementById("sidebar");

menuToggle.addEventListener("click", () => {
    sidebar.classList.toggle("open");
});

document.addEventListener("click", event => {
    if (
        window.innerWidth <= 800 &&
        sidebar.classList.contains("open") &&
        !sidebar.contains(event.target) &&
        !menuToggle.contains(event.target)
    ) {
        sidebar.classList.remove("open");
    }
});

/* ==========================================
   INITIALIZE PAGE
========================================== */

renderDataNotice();
loadActivities();
