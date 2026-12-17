
/*
 * FraudGuard AI - Prediction Log
 * GET /api/predictions
 *
 * Expected API response:
 * {
 *   "items": [
 *     {
 *       "id": 1,
 *       "transaction_id": "TXN1001",
 *       "account": "ACC1001",
 *       "created_at": "2026-12-16T10:30:00",
 *       "source": "PAYSim",
 *       "tier": "HIGH",
 *       "model_score": 0.94,
 *       "review_status": "PENDING"
 *     }
 *   ],
 *   "total": 100,
 *   "page": 1,
 *   "page_size": 10,
 *   "total_pages": 10
 * }
 */

"use strict";

// Use true until the backend B1 endpoint is ready.
// Change to false after the real API is available.
const USE_MOCK_DATA = true;

const PREDICTIONS_API = "/api/predictions";
const MOCK_PREDICTIONS_URL = "/static/mock/predictions.json";

const DEFAULT_PAGE_SIZE = 10;
const ALLOWED_PAGE_SIZES = [10, 20, 50];

const elements = {
    form: document.getElementById("predictionFilterForm"),

    from: document.getElementById("filterFrom"),
    to: document.getElementById("filterTo"),
    tier: document.getElementById("filterTier"),
    transaction: document.getElementById("filterTransaction"),
    account: document.getElementById("filterAccount"),
    source: document.getElementById("filterSource"),
    reviewStatus: document.getElementById("filterReviewStatus"),

    clearFilters: document.getElementById("clearFilters"),

    loading: document.getElementById("predictionLoading"),
    error: document.getElementById("predictionError"),
    tableBody: document.getElementById("predictionTableBody"),
    resultCount: document.getElementById("predictionResultCount"),

    pageSize: document.getElementById("pageSize"),
    paginationInfo: document.getElementById("paginationInfo"),

    first: document.getElementById("firstPage"),
    previous: document.getElementById("previousPage"),
    next: document.getElementById("nextPage"),
    last: document.getElementById("lastPage")
};

let currentState = {
    page: 1,
    pageSize: DEFAULT_PAGE_SIZE
};

let currentTotalPages = 1;
let currentTotal = 0;
let activeRequest = null;

// --------------------------------------------------
// URL query-string state
// --------------------------------------------------

function readStateFromURL() {
    const params = new URLSearchParams(window.location.search);

    const page = Number.parseInt(params.get("page"), 10);
    const pageSize = Number.parseInt(params.get("page_size"), 10);

    currentState = {
        from: params.get("from") || "",
        to: params.get("to") || "",
        tier: params.get("tier") || "",
        transaction_id: params.get("transaction_id") || "",
        account: params.get("account") || "",
        source: params.get("source") || "",
        review_status: params.get("review_status") || "",
        page: Number.isInteger(page) && page > 0 ? page : 1,
        pageSize: ALLOWED_PAGE_SIZES.includes(pageSize)
            ? pageSize
            : DEFAULT_PAGE_SIZE
    };
}

function populateFiltersFromState() {
    elements.from.value = currentState.from || "";
    elements.to.value = currentState.to || "";
    elements.tier.value = currentState.tier || "";
    elements.transaction.value = currentState.transaction_id || "";
    elements.account.value = currentState.account || "";
    elements.source.value = currentState.source || "";
    elements.reviewStatus.value = currentState.review_status || "";
    elements.pageSize.value = String(currentState.pageSize);
}

function updateURL() {
    const params = new URLSearchParams();

    const filterKeys = [
        "from",
        "to",
        "tier",
        "transaction_id",
        "account",
        "source",
        "review_status"
    ];

    filterKeys.forEach(key => {
        if (currentState[key]) {
            params.set(key, currentState[key]);
        }
    });

    params.set("page", String(currentState.page));
    params.set("page_size", String(currentState.pageSize));

    const newURL =
        `${window.location.pathname}?${params.toString()}`;

    window.history.replaceState({}, "", newURL);
}

// --------------------------------------------------
// Read filter form
// --------------------------------------------------

function getFiltersFromForm() {
    return {
        from: elements.from.value,
        to: elements.to.value,
        tier: elements.tier.value,
        transaction_id: elements.transaction.value.trim(),
        account: elements.account.value.trim(),
        source: elements.source.value,
        review_status: elements.reviewStatus.value
    };
}

function validateFilters(filters) {
    if (filters.from && filters.to && filters.from > filters.to) {
        throw new Error(
            "Date from cannot be later than date to."
        );
    }
}

// --------------------------------------------------
// Loading, empty and error states
// --------------------------------------------------

function showLoading() {
    elements.loading.hidden = false;
    elements.error.hidden = true;
    elements.error.textContent = "";
}

function hideLoading() {
    elements.loading.hidden = true;
}

function showError(message) {
    elements.error.textContent = message;
    elements.error.hidden = false;
}

function clearError() {
    elements.error.textContent = "";
    elements.error.hidden = true;
}

function showTableMessage(message) {
    elements.tableBody.replaceChildren();

    const row = document.createElement("tr");
    const cell = document.createElement("td");

    cell.colSpan = 7;
    cell.className = "prediction-empty";
    cell.textContent = message;

    row.appendChild(cell);
    elements.tableBody.appendChild(row);
}

// --------------------------------------------------
// API request
// --------------------------------------------------

async function fetchPredictions() {
    if (USE_MOCK_DATA) {
        return fetchMockPredictions();
    }

    const params = new URLSearchParams();

    if (currentState.from) {
        params.set("from", currentState.from);
    }

    if (currentState.to) {
        params.set("to", currentState.to);
    }

    if (currentState.tier) {
        params.set("tier", currentState.tier);
    }

    if (currentState.transaction_id) {
        params.set("transaction_id", currentState.transaction_id);
    }

    if (currentState.account) {
        params.set("account", currentState.account);
    }

    if (currentState.source) {
        params.set("source", currentState.source);
    }

    if (currentState.review_status) {
        params.set("review_status", currentState.review_status);
    }

    params.set("page", String(currentState.page));
    params.set("page_size", String(currentState.pageSize));

    const response = await fetch(
        `${PREDICTIONS_API}?${params.toString()}`,
        {
            method: "GET",
            headers: {
                Accept: "application/json"
            },
            credentials: "same-origin",
            signal: activeRequest?.signal
        }
    );

    if (!response.ok) {
        throw new Error(
            response.status === 401
                ? "Please log in to view predictions."
                : response.status === 403
                    ? "You do not have permission to view predictions."
                    : `Unable to load predictions (HTTP ${response.status}).`
        );
    }

    return response.json();
}

// --------------------------------------------------
// Temporary mock data
// The mock file is filtered and paginated in the browser.
// The real API must do this on the server.
// --------------------------------------------------

async function fetchMockPredictions() {
    const response = await fetch(MOCK_PREDICTIONS_URL, {
        headers: { Accept: "application/json" },
        signal: activeRequest?.signal
    });

    if (!response.ok) {
        throw new Error(
            "Unable to load mock prediction data. Check the mock JSON file."
        );
    }

    const data = await response.json();

    let records = Array.isArray(data)
        ? data
        : (data.items || []);

    const filters = currentState;

    records = records.filter(record => {
        const recordDate = String(
            record.created_at || record.date || ""
        ).slice(0, 10);

        if (filters.from && recordDate < filters.from) return false;
        if (filters.to && recordDate > filters.to) return false;

        if (
            filters.tier &&
            String(record.tier || "").toUpperCase() !== filters.tier
        ) return false;

        if (
            filters.transaction_id &&
            !String(record.transaction_id || "")
                .toLowerCase()
                .includes(filters.transaction_id.toLowerCase())
        ) return false;

        if (
            filters.account &&
            !String(record.account || "")
                .toLowerCase()
                .includes(filters.account.toLowerCase())
        ) return false;

        if (
            filters.source &&
            String(record.source || "").toUpperCase() !==
                filters.source.toUpperCase()
        ) return false;

        if (
            filters.review_status &&
            String(record.review_status || "").toUpperCase() !==
                filters.review_status
        ) return false;

        return true;
    });

    const total = records.length;
    const totalPages = Math.max(
        1,
        Math.ceil(total / currentState.pageSize)
    );

    // Keep requested page within valid bounds.
    currentState.page = Math.min(currentState.page, totalPages);

    const start = (currentState.page - 1) * currentState.pageSize;
    const items = records.slice(start, start + currentState.pageSize);

    return {
        items,
        total,
        page: currentState.page,
        page_size: currentState.pageSize,
        total_pages: totalPages
    };
}

// --------------------------------------------------
// Safe value formatting
// --------------------------------------------------

function formatDate(value) {
    if (!value) return "—";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return String(value);
    }

    return date.toLocaleString();
}

function formatModelScore(value) {
    const score = Number(value);

    if (!Number.isFinite(score)) return "—";

    // API model_score is expected as a decimal from 0 to 1.
    // If backend sends 94, it will be displayed as 94%.
    const percentage = score <= 1 ? score * 100 : score;

    return `${percentage.toFixed(1)}%`;
}

function normalizeTier(value) {
    const tier = String(value || "").toUpperCase();

    if (tier === "LOW" || tier === "MEDIUM" || tier === "HIGH") {
        return tier;
    }

    return "UNKNOWN";
}

function createTierBadge(value) {
    const tier = normalizeTier(value);
    const badge = document.createElement("span");

    badge.className = "prediction-tier";

    if (tier === "LOW") {
        badge.classList.add("tier-low");
    } else if (tier === "MEDIUM") {
        badge.classList.add("tier-medium");
    } else if (tier === "HIGH") {
        badge.classList.add("tier-high");
    }

    // Text is always shown; colour is supplementary.
    badge.textContent =
        tier === "UNKNOWN"
            ? "Unknown"
            : tier.charAt(0) + tier.slice(1).toLowerCase();

    return badge;
}

function createReviewBadge(value) {
    const badge = document.createElement("span");

    badge.className = "prediction-review";
    badge.textContent = String(value || "Unknown")
        .replaceAll("_", " ");

    return badge;
}

// --------------------------------------------------
// Render prediction table safely
// --------------------------------------------------

function renderPredictions(records) {
    elements.tableBody.replaceChildren();

    if (!records.length) {
        showTableMessage("No predictions found for these filters.");
        return;
    }

    records.forEach(record => {
        const row = document.createElement("tr");

        const transactionCell = document.createElement("td");
        transactionCell.textContent =
            String(record.transaction_id ?? "—");

        const accountCell = document.createElement("td");
        accountCell.textContent =
            String(record.account ?? "—");

        const dateCell = document.createElement("td");
        dateCell.textContent =
            formatDate(record.created_at ?? record.date);

        const sourceCell = document.createElement("td");
        sourceCell.textContent =
            String(record.source ?? "—");

        const tierCell = document.createElement("td");
        tierCell.appendChild(createTierBadge(record.tier));

        const scoreCell = document.createElement("td");
        scoreCell.className = "prediction-score";
        scoreCell.textContent =
            formatModelScore(record.model_score);

        const reviewCell = document.createElement("td");
        reviewCell.appendChild(
            createReviewBadge(record.review_status)
        );

        row.append(
            transactionCell,
            accountCell,
            dateCell,
            sourceCell,
            tierCell,
            scoreCell,
            reviewCell
        );

        elements.tableBody.appendChild(row);
    });
}

// --------------------------------------------------
// Pagination
// --------------------------------------------------

function updatePagination(data) {
    currentTotal = Number(data.total ?? 0);

    currentTotalPages = Math.max(
        1,
        Number(data.total_pages ?? 1)
    );

    const page = Number(data.page ?? currentState.page);

    currentState.page = page;

    elements.paginationInfo.textContent =
        `Page ${page} of ${currentTotalPages}`;

    elements.resultCount.textContent =
        `${currentTotal} prediction record(s) found`;

    elements.first.disabled = page <= 1;
    elements.previous.disabled = page <= 1;

    elements.next.disabled = page >= currentTotalPages;
    elements.last.disabled = page >= currentTotalPages;
}

function goToPage(page) {
    const nextPage = Math.min(
        Math.max(1, page),
        currentTotalPages
    );

    if (nextPage === currentState.page) return;

    currentState.page = nextPage;
    loadPredictions();
}

elements.first.addEventListener("click", () => {
    goToPage(1);
});

elements.previous.addEventListener("click", () => {
    goToPage(currentState.page - 1);
});

elements.next.addEventListener("click", () => {
    goToPage(currentState.page + 1);
});

elements.last.addEventListener("click", () => {
    goToPage(currentTotalPages);
});

elements.pageSize.addEventListener("change", () => {
    const size = Number(elements.pageSize.value);

    if (!ALLOWED_PAGE_SIZES.includes(size)) return;

    currentState.pageSize = size;
    currentState.page = 1;

    loadPredictions();
});

// --------------------------------------------------
// Main load function
// --------------------------------------------------

async function loadPredictions() {
    if (activeRequest) {
        activeRequest.abort();
    }

    activeRequest = new AbortController();

    showLoading();
    clearError();

    elements.resultCount.textContent = "Loading records...";
    showTableMessage("Loading prediction records...");

    updateURL();

    try {
        const data = await fetchPredictions();

        if (activeRequest.signal.aborted) return;

        const records = Array.isArray(data)
            ? data
            : (data.items || data.results || []);

        renderPredictions(records);
        updatePagination(
            Array.isArray(data)
                ? {
                    total: records.length,
                    page: 1,
                    total_pages: 1
                }
                : data
        );

        // Ensure URL reflects the final valid page.
        updateURL();

    } catch (error) {
        if (error.name === "AbortError") return;

        showTableMessage("Could not load prediction records.");
        showError(error.message || "Something went wrong.");

        elements.resultCount.textContent =
            "Prediction records unavailable";

        elements.paginationInfo.textContent = "Page unavailable";

        elements.first.disabled = true;
        elements.previous.disabled = true;
        elements.next.disabled = true;
        elements.last.disabled = true;

    } finally {
        hideLoading();
    }
}

// --------------------------------------------------
// Apply filters
// --------------------------------------------------

elements.form.addEventListener("submit", event => {
    event.preventDefault();

    try {
        const filters = getFiltersFromForm();
        validateFilters(filters);

        currentState = {
            ...currentState,
            ...filters,
            page: 1
        };

        loadPredictions();

    } catch (error) {
        showError(error.message);
    }
});

// --------------------------------------------------
// Clear filters
// --------------------------------------------------

elements.clearFilters.addEventListener("click", () => {
    elements.form.reset();

    currentState = {
        page: 1,
        pageSize: Number(elements.pageSize.value) ||
            DEFAULT_PAGE_SIZE
    };

    populateFiltersFromState();
    clearError();

    loadPredictions();
});

// --------------------------------------------------
// Browser back and forward
// --------------------------------------------------

window.addEventListener("popstate", () => {
    readStateFromURL();
    populateFiltersFromState();
    loadPredictions();
});

// --------------------------------------------------
// Initial page load
// --------------------------------------------------

readStateFromURL();
populateFiltersFromState();
loadPredictions();
