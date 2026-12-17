
"use strict";

const PREDICTIONS_API = "/api/predictions";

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
    date_from: "",
    date_to: "",
    risk_tier: "",
    transaction_id: "",
    account: "",
    source: "",
    review_status: "",
    page: 1,
    pageSize: DEFAULT_PAGE_SIZE
};

let currentTotalPages = 1;
let activeRequest = null;

function readStateFromURL() {
    const params = new URLSearchParams(window.location.search);

    const page = Number.parseInt(params.get("page"), 10);
    const pageSize = Number.parseInt(params.get("page_size"), 10);

    currentState = {
        date_from: params.get("date_from") || "",
        date_to: params.get("date_to") || "",
        risk_tier: params.get("risk_tier") || "",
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
    elements.from.value = currentState.date_from;
    elements.to.value = currentState.date_to;
    elements.tier.value = currentState.risk_tier;
    elements.transaction.value = currentState.transaction_id;
    elements.account.value = currentState.account;
    elements.source.value = currentState.source;
    elements.reviewStatus.value = currentState.review_status;
    elements.pageSize.value = String(currentState.pageSize);
}

function updateURL() {
    const params = new URLSearchParams();

    const filterKeys = [
        "date_from",
        "date_to",
        "risk_tier",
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

    window.history.replaceState(
        {},
        "",
        `${window.location.pathname}?${params.toString()}`
    );
}

function getFiltersFromForm() {
    return {
        date_from: elements.from.value,
        date_to: elements.to.value,
        risk_tier: elements.tier.value,
        transaction_id: elements.transaction.value.trim(),
        account: elements.account.value.trim(),
        source: elements.source.value,
        review_status: elements.reviewStatus.value
    };
}

function validateFilters(filters) {
    if (
        filters.date_from &&
        filters.date_to &&
        filters.date_from > filters.date_to
    ) {
        throw new Error("Date from cannot be later than date to.");
    }
}

function toUtcDateTime(date, endOfDay = false) {
    if (!date) return "";

    return endOfDay
        ? `${date}T23:59:59.999999+00:00`
        : `${date}T00:00:00+00:00`;
}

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

    cell.colSpan = 8;
    cell.className = "prediction-empty";
    cell.textContent = message;

    row.appendChild(cell);
    elements.tableBody.appendChild(row);
}

async function fetchPredictions() {
    const params = new URLSearchParams();

    if (currentState.date_from) {
        params.set(
            "date_from",
            toUtcDateTime(currentState.date_from)
        );
    }

    if (currentState.date_to) {
        params.set(
            "date_to",
            toUtcDateTime(currentState.date_to, true)
        );
    }

    const filterKeys = [
        "risk_tier",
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

    const response = await fetch(
        `${PREDICTIONS_API}?${params.toString()}`,
        {
            method: "GET",
            headers: {
                Accept: "application/json"
            },
            credentials: "same-origin",
            signal: activeRequest.signal
        }
    );

    if (!response.ok) {
        if (response.status === 401) {
            throw new Error("Please log in to view predictions.");
        }

        if (response.status === 403) {
            throw new Error(
                "You do not have permission to view predictions."
            );
        }

        if (response.status === 422) {
            const body = await response.json().catch(() => ({}));
            throw new Error(
                body.detail || "One or more filters are invalid."
            );
        }

        throw new Error(
            `Unable to load predictions (HTTP ${response.status}).`
        );
    }

    return response.json();
}

function formatDate(value) {
    if (!value) return "—";

    const date = new Date(value);

    return Number.isNaN(date.getTime())
        ? String(value)
        : date.toLocaleString();
}

function formatAmount(value) {
    const amount = Number(value);

    if (!Number.isFinite(amount)) return "—";

    return amount.toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

function formatProbability(value) {
    const probability = Number(value);

    if (!Number.isFinite(probability)) return "—";

    return `${(probability * 100).toFixed(2)}%`;
}

function createTierBadge(value) {
    const tier = String(value || "").toUpperCase();
    const badge = document.createElement("span");

    badge.className = "prediction-tier";

    const labels = {
        APPROVE: "Approve",
        REVIEW: "Review",
        HIGH_RISK: "High Risk"
    };

    const classes = {
        APPROVE: "tier-low",
        REVIEW: "tier-medium",
        HIGH_RISK: "tier-high"
    };

    badge.classList.add(classes[tier] || "tier-unknown");
    badge.textContent = labels[tier] || "Unknown";

    return badge;
}

function createReviewBadge(value) {
    const status = String(value || "PENDING").toUpperCase();
    const badge = document.createElement("span");

    badge.className = "prediction-review";

    const labels = {
        PENDING: "Pending",
        CONFIRMED_FRAUD: "Confirmed Fraud",
        FALSE_POSITIVE: "False Positive"
    };

    badge.textContent = labels[status] || status.replaceAll("_", " ");

    return badge;
}

function renderPredictions(records) {
    elements.tableBody.replaceChildren();

    if (!records.length) {
        showTableMessage("No predictions found for these filters.");
        return;
    }

    records.forEach(record => {
        const row = document.createElement("tr");

        const transactionCell = document.createElement("td");
        transactionCell.textContent = record.transaction_id || "—";

        const typeCell = document.createElement("td");
        typeCell.textContent = record.type || "—";

        const amountCell = document.createElement("td");
        amountCell.textContent = formatAmount(record.amount);

        const dateCell = document.createElement("td");
        dateCell.textContent = formatDate(record.decision_written_at);

        const sourceCell = document.createElement("td");
        sourceCell.textContent = record.source || "—";

        const tierCell = document.createElement("td");
        tierCell.appendChild(createTierBadge(record.risk_tier));

        const probabilityCell = document.createElement("td");
        probabilityCell.className = "prediction-score";
        probabilityCell.textContent = formatProbability(
            record.fraud_probability
        );

        const reviewCell = document.createElement("td");
        reviewCell.appendChild(
            createReviewBadge(record.review_status)
        );

        row.append(
            transactionCell,
            typeCell,
            amountCell,
            dateCell,
            sourceCell,
            tierCell,
            probabilityCell,
            reviewCell
        );

        elements.tableBody.appendChild(row);
    });
}

function updatePagination(data) {
    const total = Number(data.total ?? 0);
    const page = Number(data.page ?? currentState.page);

    currentTotalPages = Math.max(1, Number(data.pages ?? 1));
    currentState.page = page;

    elements.paginationInfo.textContent =
        `Page ${page} of ${currentTotalPages}`;

    elements.resultCount.textContent =
        `${total.toLocaleString()} prediction record(s) found`;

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

async function loadPredictions() {
    if (activeRequest) {
        activeRequest.abort();
    }

    activeRequest = new AbortController();

    const request = activeRequest;

    showLoading();
    clearError();

    elements.resultCount.textContent = "Loading records...";
    showTableMessage("Loading prediction records...");

    updateURL();

    try {
        const data = await fetchPredictions();

        if (request.signal.aborted) return;

        const records = Array.isArray(data.items)
            ? data.items
            : [];

        const pages = Number(data.pages ?? 1);

        if (currentState.page > pages) {
            currentState.page = pages;
            await loadPredictions();
            return;
        }

        renderPredictions(records);
        updatePagination(data);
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
        if (activeRequest === request) {
            hideLoading();
        }
    }
}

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

elements.clearFilters.addEventListener("click", () => {
    elements.form.reset();

    currentState = {
        date_from: "",
        date_to: "",
        risk_tier: "",
        transaction_id: "",
        account: "",
        source: "",
        review_status: "",
        page: 1,
        pageSize: Number(elements.pageSize.value) || DEFAULT_PAGE_SIZE
    };

    populateFiltersFromState();
    clearError();
    loadPredictions();
});

elements.first.addEventListener("click", () => goToPage(1));
elements.previous.addEventListener("click", () =>
    goToPage(currentState.page - 1)
);
elements.next.addEventListener("click", () =>
    goToPage(currentState.page + 1)
);
elements.last.addEventListener("click", () =>
    goToPage(currentTotalPages)
);

elements.pageSize.addEventListener("change", () => {
    const size = Number(elements.pageSize.value);

    if (!ALLOWED_PAGE_SIZES.includes(size)) return;

    currentState.pageSize = size;
    currentState.page = 1;
    loadPredictions();
});

window.addEventListener("popstate", () => {
    readStateFromURL();
    populateFiltersFromState();
    loadPredictions();
});

readStateFromURL();
populateFiltersFromState();
loadPredictions();
