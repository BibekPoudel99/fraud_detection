
// FraudGuard AI - Analyst Review Interface
// Frontend prototype: replace mock data with API data when backend is ready.

const USE_MOCK_DATA = true;
const PAGE_SIZE = 5;

const mockReviews = [
    {
        id: "REV-1001",
        transaction_id: "TXN-1001",
        account: "ACC-1001",
        amount: 85000,
        source: "Mobile Banking",
        location: "Kathmandu",
        date: "2026-12-16",
        score: 0.95,
        tier: "HIGH_RISK",
        status: "HIGH_RISK",
        model_version: "FraudGuard-v1.0",
        review_threshold: 0.50,
        high_risk_threshold: 0.80,
        history: [
            { action: "Prediction generated", detail: "Model classified transaction as HIGH_RISK.", date: "2026-12-16 10:15" }
        ],
        notes: []
    },
    {
        id: "REV-1002",
        transaction_id: "TXN-1002",
        account: "ACC-1002",
        amount: 25000,
        source: "Web Banking",
        location: "Pokhara",
        date: "2026-12-15",
        score: 0.72,
        tier: "REVIEW",
        status: "REVIEW",
        model_version: "FraudGuard-v1.0",
        review_threshold: 0.50,
        high_risk_threshold: 0.80,
        history: [
            { action: "Prediction generated", detail: "Transaction requires human review.", date: "2026-12-15 14:30" }
        ],
        notes: []
    },
    {
        id: "REV-1003",
        transaction_id: "TXN-1003",
        account: "ACC-1003",
        amount: 120000,
        source: "ATM",
        location: "Biratnagar",
        date: "2026-12-14",
        score: 0.91,
        tier: "HIGH_RISK",
        status: "HIGH_RISK",
        model_version: "FraudGuard-v1.0",
        review_threshold: 0.50,
        high_risk_threshold: 0.80,
        history: [
            { action: "Prediction generated", detail: "High-risk assessment generated.", date: "2026-12-14 09:10" }
        ],
        notes: []
    },
    {
        id: "REV-1004",
        transaction_id: "TXN-1004",
        account: "ACC-1004",
        amount: 18000,
        source: "QR Payment",
        location: "Dhangadhi",
        date: "2026-12-13",
        score: 0.65,
        tier: "REVIEW",
        status: "REVIEW",
        model_version: "FraudGuard-v1.0",
        review_threshold: 0.50,
        high_risk_threshold: 0.80,
        history: [
            { action: "Prediction generated", detail: "Transaction flagged for review.", date: "2026-12-13 12:00" }
        ],
        notes: []
    },
    {
        id: "REV-1005",
        transaction_id: "TXN-1005",
        account: "ACC-1005",
        amount: 95000,
        source: "Mobile Banking",
        location: "Mahendranagar",
        date: "2026-12-12",
        score: 0.88,
        tier: "HIGH_RISK",
        status: "HIGH_RISK",
        model_version: "FraudGuard-v1.0",
        review_threshold: 0.50,
        high_risk_threshold: 0.80,
        history: [
            { action: "Prediction generated", detail: "High-risk assessment generated.", date: "2026-12-12 16:20" }
        ],
        notes: []
    },
    {
        id: "REV-1006",
        transaction_id: "TXN-1006",
        account: "ACC-1006",
        amount: 12000,
        source: "Web Banking",
        location: "Lalitpur",
        date: "2026-12-11",
        score: 0.61,
        tier: "REVIEW",
        status: "REVIEW",
        model_version: "FraudGuard-v1.0",
        review_threshold: 0.50,
        high_risk_threshold: 0.80,
        history: [
            { action: "Prediction generated", detail: "Transaction flagged for review.", date: "2026-12-11 11:00" }
        ],
        notes: []
    }
];

let reviews = [];
let currentReview = null;
let currentPage = 1;
let pendingDecision = null;
let currentUser = "Analyst";

// DOM helper functions
const $ = id => document.getElementById(id);

function createElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
}

function showMessage(element, message, isError = false) {
    element.textContent = message;
    element.style.color = isError ? "#fca5a5" : "#86efac";
}

function formatMoney(amount) {
    return "NPR " + Number(amount).toLocaleString("en-IN");
}

function formatScore(score) {
    return (Number(score) * 100).toFixed(1) + "%";
}

function badgeClass(tier) {
    if (tier === "HIGH_RISK") return "badge badge-high";
    if (tier === "REVIEW") return "badge badge-review";
    return "badge badge-done";
}

// Load sample data or the reviews API.
async function loadReviews() {
    if (USE_MOCK_DATA) {
        reviews = mockReviews;
        renderQueue();
        return;
    }

    try {
        const response = await fetch("/api/reviews");

        if (response.status === 401) {
            showAccessMessage("Your session has expired. Please log in again.");
            return;
        }

        if (response.status === 403) {
            showAccessMessage("You do not have permission to access analyst reviews.");
            return;
        }

        if (!response.ok) {
            throw new Error("Could not load review records.");
        }

        const data = await response.json();
        reviews = Array.isArray(data) ? data : (data.items || []);
        renderQueue();

    } catch (error) {
        showAccessMessage(error.message || "Unable to connect to the server.");
    }
}

function showAccessMessage(message) {
    $("reviewTable").replaceChildren();
    const row = document.createElement("tr");
    const cell = createElement("td", "empty", message);
    cell.colSpan = 7;
    row.appendChild(cell);
    $("reviewTable").appendChild(row);
}

function updateStats() {
    const openReviews = reviews.filter(item =>
        item.status === "REVIEW" || item.status === "HIGH_RISK"
    );

    $("pendingCount").textContent = openReviews.length;
    $("highRiskCount").textContent =
        openReviews.filter(item => item.tier === "HIGH_RISK").length;
    $("reviewCount").textContent =
        openReviews.filter(item => item.status === "REVIEW").length;
    $("decisionCount").textContent =
        reviews.filter(item =>
            item.status === "CONFIRMED_FRAUD" ||
            item.status === "FALSE_POSITIVE"
        ).length;
}

function getFilteredReviews() {
    const search = $("searchInput").value.trim().toLowerCase();
    const status = $("statusFilter").value;
    const tier = $("tierFilter").value;
    const date = $("dateFilter").value;

    return reviews.filter(item => {
        const matchesSearch =
            item.transaction_id.toLowerCase().includes(search) ||
            item.account.toLowerCase().includes(search);

        const matchesStatus = !status || item.status === status;
        const matchesTier = !tier || item.tier === tier;
        const matchesDate = !date || item.date === date;

        const isAwaitingReview =
            item.status === "REVIEW" || item.status === "HIGH_RISK";

        return matchesSearch && matchesStatus &&
            matchesTier && matchesDate && isAwaitingReview;
    });
}

function renderQueue() {
    updateStats();

    const filtered = getFilteredReviews();
    const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));

    if (currentPage > totalPages) currentPage = totalPages;

    const start = (currentPage - 1) * PAGE_SIZE;
    const pageItems = filtered.slice(start, start + PAGE_SIZE);

    const table = $("reviewTable");
    table.replaceChildren();

    if (pageItems.length === 0) {
        const row = document.createElement("tr");
        const cell = createElement("td", "empty", "No review records found.");
        cell.colSpan = 7;
        row.appendChild(cell);
        table.appendChild(row);
    }

    pageItems.forEach(item => {
        const row = document.createElement("tr");

        const values = [
            item.transaction_id,
            item.account,
            formatMoney(item.amount),
            formatScore(item.score)
        ];

        values.forEach(value => {
            row.appendChild(createElement("td", "", value));
        });

        const tierCell = document.createElement("td");
        tierCell.appendChild(createElement("span", badgeClass(item.tier), item.tier));
        row.appendChild(tierCell);

        const statusCell = document.createElement("td");
        statusCell.appendChild(createElement("span", badgeClass(item.status), item.status));
        row.appendChild(statusCell);

        const actionCell = document.createElement("td");
        const viewButton = createElement("button", "view-btn", "View Details");
        viewButton.type = "button";
        viewButton.addEventListener("click", () => openDetails(item.id));
        actionCell.appendChild(viewButton);
        row.appendChild(actionCell);

        table.appendChild(row);
    });

    $("resultCount").textContent = `${filtered.length} records`;
    $("pageInfo").textContent = `Page ${currentPage} of ${totalPages}`;
    $("prevPage").disabled = currentPage === 1;
    $("nextPage").disabled = currentPage === totalPages || filtered.length === 0;
}

// Switch between queue, detail and watchlist screens.
function showView(view) {
    $("queueView").classList.toggle("hidden", view !== "queue");
    $("detailView").classList.toggle("hidden", view !== "detail");
    $("watchlistView").classList.toggle("hidden", view !== "watchlist");
}

function openDetails(id) {
    currentReview = reviews.find(item => item.id === id);
    if (!currentReview) return;

    showView("detail");
    renderDetails();
}

function renderDetails() {
    const item = currentReview;

    $("detailId").textContent = item.transaction_id;
    $("detailAccount").textContent = item.account;
    $("detailAmount").textContent = formatMoney(item.amount);
    $("detailSource").textContent = item.source;
    $("detailLocation").textContent = item.location;
    $("detailDate").textContent = item.date;

    $("detailScore").textContent = formatScore(item.score);
    $("detailRisk").textContent = item.tier;
    $("detailVersion").textContent = item.model_version;
    $("detailThreshold1").textContent = item.review_threshold;
    $("detailThreshold2").textContent = item.high_risk_threshold;

    $("detailTier").textContent = item.tier;
    $("detailTier").className = badgeClass(item.tier);

    renderHistory();
    renderNotes();

    $("decisionMessage").textContent = "";
    $("decisionConfirm").classList.add("hidden");
}

function renderHistory() {
    const list = $("historyList");
    list.replaceChildren();

    currentReview.history.forEach(entry => {
        const item = createElement("div", "history-item");
        item.appendChild(createElement("strong", "", entry.action));
        item.appendChild(createElement("p", "", entry.detail));
        item.appendChild(createElement("p", "", entry.date));
        list.appendChild(item);
    });
}

function renderNotes() {
    const list = $("notesList");
    list.replaceChildren();

    if (currentReview.notes.length === 0) {
        list.appendChild(createElement("p", "muted", "No analyst notes added yet."));
        return;
    }

    currentReview.notes.forEach(note => {
        const item = createElement("div", "note-item");
        item.appendChild(createElement("strong", "", note.author + " · " + note.date));
        item.appendChild(createElement("p", "", note.text));

        if (note.author === currentUser) {
            const edit = createElement("button", "btn btn-secondary", "Edit");
            const remove = createElement("button", "btn btn-secondary", "Delete");

            edit.type = "button";
            remove.type = "button";

            edit.addEventListener("click", () => {
                const updated = prompt("Edit your note:", note.text);
                if (updated === null) return;

                if (!updated.trim()) {
                    showMessage($("decisionMessage"), "Note cannot be empty.", true);
                    return;
                }

                note.text = updated.trim();
                renderNotes();
            });

            remove.addEventListener("click", () => {
                currentReview.notes =
                    currentReview.notes.filter(existing => existing.id !== note.id);
                renderNotes();
            });

            const actions = createElement("div");
            actions.className = "decision-buttons";
            actions.append(edit, remove);
            item.appendChild(actions);
        }

        list.appendChild(item);
    });
}

// Add a note to the selected transaction.
$("addNoteButton").addEventListener("click", () => {
    if (!currentReview) return;

    const input = $("noteInput");
    const text = input.value.trim();

    if (!text) {
        showMessage($("decisionMessage"), "Please enter a note first.", true);
        return;
    }

    currentReview.notes.push({
        id: "NOTE-" + Date.now(),
        author: currentUser,
        text,
        date: new Date().toLocaleString()
    });

    input.value = "";
    renderNotes();
    showMessage($("decisionMessage"), "Note added in this prototype.");
});

// Show an in-page confirmation before recording a decision.
function requestDecision(decision) {
    pendingDecision = decision;

    $("confirmText").textContent =
        `Are you sure you want to record ${decision} for ${currentReview.transaction_id}?`;

    $("decisionConfirm").classList.remove("hidden");
}

$("fraudButton").addEventListener("click", () => {
    if (currentReview) requestDecision("CONFIRMED_FRAUD");
});

$("falsePositiveButton").addEventListener("click", () => {
    if (currentReview) requestDecision("FALSE_POSITIVE");
});

$("cancelDecision").addEventListener("click", () => {
    pendingDecision = null;
    $("decisionConfirm").classList.add("hidden");
});

$("confirmDecision").addEventListener("click", async () => {
    if (!currentReview || !pendingDecision) return;

    const decision = pendingDecision;

    if (!USE_MOCK_DATA) {
        showMessage($("decisionMessage"),
            "Connect this button to your backend decision endpoint before using live records.", true);
        return;
    }

    currentReview.status = decision;
    currentReview.history.push({
        action: decision,
        detail: "Decision recorded by " + currentUser + ".",
        date: new Date().toLocaleString()
    });

    currentReview = reviews.find(item => item.id === currentReview.id);
    pendingDecision = null;

    $("decisionConfirm").classList.add("hidden");
    renderDetails();
    updateStats();

    showMessage($("decisionMessage"), "Decision recorded in the mock interface.");
});

// Watchlist form.
$("watchlistButton").addEventListener("click", () => {
    if (!currentReview) return;

    $("watchAccount").value = currentReview.account;
    $("watchReason").value = "";
    $("watchMessage").textContent = "";
    showView("watchlist");
});

$("watchlistNav").addEventListener("click", event => {
    event.preventDefault();

    if (currentReview) {
        $("watchAccount").value = currentReview.account;
        $("watchReason").value = "";
        showView("watchlist");
    } else {
        alert("Open a transaction first to pre-fill its account.");
    }
});

$("saveWatchlist").addEventListener("click", () => {
    const account = $("watchAccount").value;
    const reason = $("watchReason").value.trim();

    if (!reason) {
        showMessage($("watchMessage"), "Please enter a watchlist reason.", true);
        return;
    }

    // Mock only: this does not save to a real backend.
    showMessage($("watchMessage"),
        `${account} added to the mock watchlist. Connect the S1-16 API to persist it.`);
});

// Queue navigation and filters.
$("backButton").addEventListener("click", () => {
    showView("queue");
    renderQueue();
});

$("watchlistBack").addEventListener("click", () => {
    if (currentReview) {
        showView("detail");
    } else {
        showView("queue");
    }
});

["searchInput", "statusFilter", "tierFilter", "dateFilter"].forEach(id => {
    $(id).addEventListener("input", () => {
        currentPage = 1;
        renderQueue();
    });
});

$("clearFilters").addEventListener("click", () => {
    $("searchInput").value = "";
    $("statusFilter").value = "";
    $("tierFilter").value = "";
    $("dateFilter").value = "";
    currentPage = 1;
    renderQueue();
});

$("prevPage").addEventListener("click", () => {
    if (currentPage > 1) {
        currentPage--;
        renderQueue();
    }
});

$("nextPage").addEventListener("click", () => {
    currentPage++;
    renderQueue();
});

// Start application.
loadReviews();
