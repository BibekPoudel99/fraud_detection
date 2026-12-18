
/*
 * FraudGuard AI - Account Watchlist CRUD
 *
 * Expected API:
 * GET    /watchlist
 * POST   /watchlist
 * PATCH  /watchlist/{entry_id}
 * DELETE /watchlist/{entry_id}
 *
 * List query parameters:
 * q, status, from, to, page, page_size
 *
 * Expected list response:
 * {
 *   "items": [],
 *   "total": 0,
 *   "total_pages": 1
 * }
 *
 * Backend must enforce role permissions and validation.
 */

const API_BASE = "";
const WATCHLIST_ENDPOINT = "api/watchlist";
const PAGE_SIZE = 10;

const STATUS_FALLBACK = [
    { value: "ACTIVE", label: "Active" },
    { value: "UNDER_REVIEW", label: "Under review" },
    { value: "CLEARED", label: "Cleared" }
];

// Flask may inject the canonical constants into the page.
// Live Server uses the exact fallback values above.
const WATCHLIST_STATUSES =
    window.WATCHLIST_STATUSES || STATUS_FALLBACK;

const currentRole =
    document.body.dataset.role || "fraud_analyst";

let currentPage = 1;
let totalPages = 1;
let editingEntryId = null;
let requestInProgress = false;
let watchlistEntries = new Map();

const el = {
    message: document.getElementById("wlMessage"),

    createForm: document.getElementById("createWatchlistForm"),
    account: document.getElementById("wlAccount"),
    status: document.getElementById("wlStatus"),
    reason: document.getElementById("wlReason"),
    saveButton: document.getElementById("wlSaveButton"),

    search: document.getElementById("wlSearch"),
    statusFilter: document.getElementById("wlStatusFilter"),
    from: document.getElementById("wlFrom"),
    to: document.getElementById("wlTo"),
    apply: document.getElementById("wlApply"),
    clear: document.getElementById("wlClear"),

    tableBody: document.getElementById("wlTableBody"),
    paginationInfo: document.getElementById("wlPaginationInfo"),
    previous: document.getElementById("wlPrevious"),
    next: document.getElementById("wlNext"),

    modal: document.getElementById("wlEditModal"),
    editForm: document.getElementById("wlEditForm"),
    editAccount: document.getElementById("wlEditAccount"),
    editStatus: document.getElementById("wlEditStatus"),
    editReason: document.getElementById("wlEditReason"),
    editMetadata: document.getElementById("wlEditMetadata"),
    updateButton: document.getElementById("wlUpdateButton"),
    cancelEdit: document.getElementById("wlCancelEdit")
};

const params = new URLSearchParams(window.location.search);

const accountPrefill = params.get("account");
const reasonPrefill = params.get("reason");

if (accountPrefill) {
    el.account.value = accountPrefill;
}

if (reasonPrefill) {
    el.reason.value = reasonPrefill;
}

// --------------------------------------------------
// Status options
// --------------------------------------------------

function populateStatusOptions() {
    const validStatuses = WATCHLIST_STATUSES.map(item => {
        if (typeof item === "string") {
            return { value: item, label: statusLabel(item) };
        }

        return {
            value: item.value,
            label: item.label || statusLabel(item.value)
        };
    });

    // Create form options
    el.status.replaceChildren();

    validStatuses.forEach(status => {
        const option = document.createElement("option");
        option.value = status.value;
        option.textContent = status.label;
        el.status.appendChild(option);
    });

    // Filter options
    el.statusFilter.replaceChildren();

    const allOption = document.createElement("option");
    allOption.value = "";
    allOption.textContent = "All statuses";
    el.statusFilter.appendChild(allOption);

    validStatuses.forEach(status => {
        const option = document.createElement("option");
        option.value = status.value;
        option.textContent = status.label;
        el.statusFilter.appendChild(option);
    });

    // Edit form options
    el.editStatus.replaceChildren();

    validStatuses.forEach(status => {
        const option = document.createElement("option");
        option.value = status.value;
        option.textContent = status.label;
        el.editStatus.appendChild(option);
    });
}

function statusLabel(status) {
    const labels = {
        ACTIVE: "Active",
        UNDER_REVIEW: "Under review",
        CLEARED: "Cleared"
    };

    return labels[status] || status;
}

function statusClass(status) {
    const classes = {
        ACTIVE: "wl-status-active",
        UNDER_REVIEW: "wl-status-review",
        CLEARED: "wl-status-cleared"
    };

    return classes[status] || "";
}

// --------------------------------------------------
// Messages
// --------------------------------------------------

function showMessage(message, type = "success") {
    el.message.textContent = message;
    el.message.className = `wl-message ${type}`;

    el.message.scrollIntoView({
        behavior: "smooth",
        block: "nearest"
    });
}

function clearMessage() {
    el.message.textContent = "";
    el.message.className = "wl-message";
}

// --------------------------------------------------
// API helper
// --------------------------------------------------

async function apiRequest(path, options = {}) {
    const csrfToken = document.querySelector(
        'meta[name="csrf-token"]'
    )?.content;

    const headers = {
        Accept: "application/json",
        ...options.headers
    };

    if (options.body !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    if (csrfToken) {
        headers["X-CSRFToken"] = csrfToken;
    }

    const response = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers,
        credentials: "same-origin"
    });

    if (response.status === 204) {
        return null;
    }

    const contentType =
        response.headers.get("content-type") || "";

    let data = null;

    if (contentType.includes("application/json")) {
        data = await response.json();
    } else {
        data = await response.text();
    }

    if (!response.ok) {
        const error = new Error(
            getErrorMessage(data, response.status)
        );

        error.status = response.status;
        throw error;
    }

    return data;
}

function getErrorMessage(data, status) {
    if (typeof data === "string" && data.trim()) {
        return data;
    }

    if (data?.detail) {
        if (Array.isArray(data.detail)) {
            return data.detail
                .map(item => item.msg || "Invalid input")
                .join(", ");
        }

        if (typeof data.detail === "string") {
            return data.detail;
        }
    }

    if (data?.message) {
        return data.message;
    }

    const messages = {
        401: "Please log in again.",
        403: "You do not have permission to manage the watchlist.",
        404: "The watchlist entry was not found.",
        409: "This account conflicts with an existing entry.",
        422: "Please check the information you entered."
    };

    return messages[status] ||
        "Something went wrong. Please try again.";
}

// --------------------------------------------------
// Client-side validation
// --------------------------------------------------

function validateAccount(value) {
    const account = value.trim();

    if (!account) {
        throw new Error("Account is required.");
    }

    if (account.length < 1 || account.length > 64) {
        throw new Error(
            "Account must contain between 1 and 64 characters."
        );
    }

    return account;
}

function validateStatus(value) {
    const valid = WATCHLIST_STATUSES.some(item => {
        const status = typeof item === "string"
            ? item
            : item.value;

        return status === value;
    });

    if (!valid) {
        throw new Error("Please select a valid watchlist status.");
    }

    return value;
}

function validateReason(value) {
    const reason = value.trim();

    if (reason.length > 1000) {
        throw new Error("Reason cannot exceed 1,000 characters.");
    }

    return reason || null;
}

function validateDateRange() {
    const from = el.from.value;
    const to = el.to.value;

    if (from && to && from > to) {
        throw new Error(
            "The From date cannot be later than the To date."
        );
    }
}

// --------------------------------------------------
// Create watchlist entry
// --------------------------------------------------

el.createForm.addEventListener("submit", async event => {
    event.preventDefault();

    if (requestInProgress) return;

    clearMessage();

    try {
        const payload = {
            account: validateAccount(el.account.value),
            status: validateStatus(el.status.value),
            reason: validateReason(el.reason.value)
        };

        requestInProgress = true;
        el.saveButton.disabled = true;
        el.saveButton.textContent = "Adding...";

        await apiRequest(WATCHLIST_ENDPOINT, {
            method: "POST",
            body: JSON.stringify(payload)
        });

        el.createForm.reset();
        currentPage = 1;

        showMessage("Account added to the watchlist successfully.");

        await loadWatchlist();

    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        requestInProgress = false;
        el.saveButton.disabled = false;
        el.saveButton.textContent = "Add to Watchlist";
    }
});

// --------------------------------------------------
// Build server-side list query
// --------------------------------------------------

function buildListUrl() {
    const params = new URLSearchParams();

    params.set("page", currentPage);
    params.set("page_size", PAGE_SIZE);

    if (el.search.value.trim()) {
        params.set("account", el.search.value.trim());

    }

    if (el.statusFilter.value) {
        params.set("status", el.statusFilter.value);
    }

    if (el.from.value) {
        params.set("date_from", el.from.value);
    }

    if (el.to.value) {
        params.set("date_to", el.to.value);
    }

    return `${WATCHLIST_ENDPOINT}?${params.toString()}`;
}

// --------------------------------------------------
// Load watchlist
// --------------------------------------------------

async function loadWatchlist() {
    showTableMessage("Loading watchlist...");

    try {
        const data = await apiRequest(buildListUrl());

        const entries = Array.isArray(data)
            ? data
            : (
                data?.items ||
                data?.results ||
                data?.entries ||
                data?.watchlist ||
                []
            );
            watchlistEntries = new Map(
                entries.map(entry => [
                    String(entry.id ?? entry.entry_id),
                    entry
                ])
            );

        const total = Array.isArray(data)
            ? entries.length
            : Number(data?.total ?? data?.total_count ?? entries.length);

        totalPages = Array.isArray(data)
            ? 1
            : Number(
                data?.total_pages ??
                Math.max(1, Math.ceil(total / PAGE_SIZE))
            );

        if (!Number.isFinite(totalPages) || totalPages < 1) {
            totalPages = 1;
        }

        renderWatchlist(entries);
        updatePagination(total);

    } catch (error) {
        showTableMessage(error.message);
        showMessage(error.message, "error");
    }
}

function showTableMessage(message) {
    el.tableBody.replaceChildren();

    const row = document.createElement("tr");
    const cell = document.createElement("td");

    cell.colSpan = 7;
    cell.className = "wl-empty";
    cell.textContent = message;

    row.appendChild(cell);
    el.tableBody.appendChild(row);
}

// --------------------------------------------------
// Safe table rendering
// All untrusted values are assigned using textContent.
// --------------------------------------------------

function renderWatchlist(entries) {
    el.tableBody.replaceChildren();

    if (!entries.length) {
        showTableMessage("No watchlist accounts found.");
        return;
    }

    entries.forEach(entry => {
        const row = document.createElement("tr");

        const entryId = entry.id ?? entry.entry_id;
        const account = entry.account ?? "";
        const status = entry.status ?? "";
        const reason = entry.reason ?? "";
        const addedBy =
            entry.added_by_email ??
            entry.added_by?.email ??
            entry.added_by ??
            "—";

        const dateAdded =
            entry.created_at ??
            entry.date_added ??
            entry.added_at ??
            "";

        const updatedAt =
            entry.updated_at ??
            entry.last_updated ??
            "";

        const accountCell = document.createElement("td");
        accountCell.textContent = String(account);

        const statusCell = document.createElement("td");
        const statusBadge = document.createElement("span");

        statusBadge.className =
            `wl-status ${statusClass(status)}`;

        statusBadge.textContent = statusLabel(status);
        statusCell.appendChild(statusBadge);

        const reasonCell = document.createElement("td");
        reasonCell.className = "wl-reason";
        reasonCell.textContent = String(reason || "—");

        const addedByCell = document.createElement("td");
        addedByCell.textContent = String(addedBy);

        const dateCell = document.createElement("td");
        dateCell.textContent = formatDate(dateAdded);

        const updatedCell = document.createElement("td");
        updatedCell.textContent = formatDate(updatedAt);

        const actionsCell = document.createElement("td");
        const actions = document.createElement("div");

        actions.className = "wl-actions";

        if (entryId !== undefined && entryId !== null) {
            const editButton = document.createElement("button");

            editButton.type = "button";
            editButton.className = "wl-btn wl-edit";
            editButton.textContent = "Edit";
            editButton.dataset.action = "edit";
            editButton.dataset.id = String(entryId);

            const deleteButton = document.createElement("button");

            deleteButton.type = "button";
            deleteButton.className = "wl-btn wl-delete";
            deleteButton.textContent = "Delete";
            deleteButton.dataset.action = "delete";
            deleteButton.dataset.id = String(entryId);

            actions.append(editButton, deleteButton);
        }

        actionsCell.appendChild(actions);

        row.append(
            accountCell,
            statusCell,
            reasonCell,
            addedByCell,
            dateCell,
            updatedCell,
            actionsCell
        );

        el.tableBody.appendChild(row);
    });
}

function formatDate(value) {
    if (!value) return "—";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return String(value);
    }

    return date.toLocaleString();
}

// --------------------------------------------------
// Edit and delete event handling
// --------------------------------------------------

el.tableBody.addEventListener("click", event => {
    const button = event.target.closest("button[data-action]");

    if (!button) return;

    const id = button.dataset.id;

    if (button.dataset.action === "edit") {
        openEditModal(id);
    }

    if (button.dataset.action === "delete") {
        deleteEntry(id);
    }
});

// --------------------------------------------------
// Open edit modal
// --------------------------------------------------

async function openEditModal(id) {
    if (requestInProgress) return;

    clearMessage();

    const entry = watchlistEntries.get(String(id));

    if (!entry) {
        showMessage("Could not find the selected watchlist entry. Reload the list.", "error");
        return;
    }

    editingEntryId = String(id);

    el.editAccount.value = entry.account ?? "";
    el.editStatus.value = entry.status ?? "ACTIVE";
    el.editReason.value = entry.reason ?? "";

    const addedBy = entry.added_by_email ?? "—";
    const createdAt = entry.created_at ?? "—";
    const updatedAt = entry.updated_at ?? "—";

    el.editMetadata.textContent =
        `Added by: ${addedBy} | Added: ${createdAt} | Updated: ${updatedAt}`;

    el.modal.classList.add("open");
    el.modal.setAttribute("aria-hidden", "false");
}

function closeEditModal() {
    editingEntryId = null;

    el.editForm.reset();
    el.modal.classList.remove("open");
    el.modal.setAttribute("aria-hidden", "true");
}

el.cancelEdit.addEventListener("click", closeEditModal);

// --------------------------------------------------
// Update watchlist entry
// --------------------------------------------------

el.editForm.addEventListener("submit", async event => {
    event.preventDefault();

    if (requestInProgress || !editingEntryId) return;

    clearMessage();

    try {
        const payload = {
            account: validateAccount(el.editAccount.value),
            status: validateStatus(el.editStatus.value),
            reason: validateReason(el.editReason.value)
        };

        requestInProgress = true;
        el.updateButton.disabled = true;
        el.updateButton.textContent = "Updating...";

        await apiRequest(
            `${WATCHLIST_ENDPOINT}/${encodeURIComponent(editingEntryId)}`,
            {
                method: "PATCH",
                body: JSON.stringify(payload)
            }
        );

        closeEditModal();

        showMessage("Watchlist account updated successfully.");

        await loadWatchlist();

    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        requestInProgress = false;
        el.updateButton.disabled = false;
        el.updateButton.textContent = "Update Account";
    }
});

// --------------------------------------------------
// Delete watchlist entry
// --------------------------------------------------

async function deleteEntry(id) {
    if (requestInProgress) return;

    const confirmed = window.confirm(
        "Are you sure you want to delete this watchlist account?"
    );

    if (!confirmed) return;

    clearMessage();

    try {
        requestInProgress = true;

        await apiRequest(
            `${WATCHLIST_ENDPOINT}/${encodeURIComponent(id)}`,
            {
                method: "DELETE"
            }
        );

        showMessage("Watchlist account deleted successfully.");

        await loadWatchlist();

    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        requestInProgress = false;
    }
}

// --------------------------------------------------
// Search and filters
// --------------------------------------------------

function applyFilters() {
    try {
        validateDateRange();
        currentPage = 1;
        clearMessage();
        loadWatchlist();
    } catch (error) {
        showMessage(error.message, "error");
    }
}

el.apply.addEventListener("click", applyFilters);

el.search.addEventListener("keydown", event => {
    if (event.key === "Enter") applyFilters();
});

el.clear.addEventListener("click", () => {
    el.search.value = "";
    el.statusFilter.value = "";
    el.from.value = "";
    el.to.value = "";

    currentPage = 1;
    clearMessage();
    loadWatchlist();
});

// --------------------------------------------------
// Server-side pagination
// --------------------------------------------------

function updatePagination(total) {
    el.paginationInfo.textContent =
        `Page ${currentPage} of ${totalPages} | ${total} accounts`;

    el.previous.disabled = currentPage <= 1;
    el.next.disabled = currentPage >= totalPages;
}

el.previous.addEventListener("click", () => {
    if (currentPage > 1) {
        currentPage--;
        loadWatchlist();
    }
});

el.next.addEventListener("click", () => {
    if (currentPage < totalPages) {
        currentPage++;
        loadWatchlist();
    }
});

// --------------------------------------------------
// Initialize
// --------------------------------------------------

populateStatusOptions();
loadWatchlist();
