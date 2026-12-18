
const customerTable = document.getElementById("customerTable");
const searchInput = document.getElementById("searchInput");
const statusFilter = document.getElementById("statusFilter");

let customerTransactions = [];
let customerCurrentPage = 1;
const customerPageSize = 10;
let customerTotalTransactions = 0;

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

async function loadCustomerProfile() {
    try {
        const response = await fetch("/whoami", {
            method: "GET",
            credentials: "same-origin",
            headers: {
                "Accept": "application/json"
            }
        });

        if (response.status === 401) {
            window.location.href = "/login";
            return;
        }

        if (!response.ok) {
            throw new Error(`Request failed: ${response.status}`);
        }

        const user = await response.json();

        if (user.role !== "customer") {
            throw new Error("Authenticated account is not a customer.");
        }

        const email = user.email || "";
        const initial = email.charAt(0).toUpperCase() || "C";

        document.getElementById("customerWelcomeName").textContent = "Customer";
        document.getElementById("customerSidebarName").textContent = "Customer";
        document.getElementById("customerSidebarEmail").textContent = email;
        document.getElementById("customerHeaderAvatar").textContent = initial;

    } catch (error) {
        console.error("Failed to load customer profile:", error);

        document.getElementById("profileName").textContent = "Unavailable";
        document.getElementById("profileCustomerId").textContent = "—";
        document.getElementById("profileEmail").textContent = "Unable to load";
        document.getElementById("profileStatus").textContent = "Unavailable";
    }
}

function updateCustomerStatistics(transactions) {
    const total = transactions.length;

    const scored = transactions.filter(
        item => item.scoring_status === "SCORED"
    );

    const unscored = transactions.filter(
        item => item.scoring_status === "NOT_SCORED"
    );

    const flagged = scored.filter(item =>
        ["REVIEW", "HIGH_RISK"].includes(
            item.prediction?.risk_tier
        )
    );

    document.getElementById("totalTransactions").textContent = total;
    document.getElementById("scoredTransactions").textContent = scored.length;
    document.getElementById("flaggedTransactions").textContent = flagged.length;
    document.getElementById("unscoredTransactions").textContent = unscored.length;
}


function displayCustomerTransactions(data) {
    if (!data.length) {
        customerTable.innerHTML = `
            <tr>
                <td colspan="6" style="text-align:center;padding:25px;">
                    No transactions found.
                </td>
            </tr>
        `;
        return;
    }

    customerTable.innerHTML = data.map(item => {
        const date = item.created_at
            ? new Date(item.created_at).toLocaleString()
            : "—";

        const prediction = item.prediction;
        const status = item.scoring_status;

        const statusClass = status === "SCORED"
            ? "success"
            : "pending";

        const riskScore = prediction
            ? `${(Number(prediction.fraud_probability) * 100).toFixed(2)}%`
            : "—";

        const riskTier = prediction
            ? escapeHTML(prediction.risk_tier)
            : "—";

        return `
            <tr>
                <td>${escapeHTML(item.transaction_id)}</td>
                <td>${escapeHTML(date)}</td>
                <td>NPR ${Number(item.amount).toLocaleString("en-IN")}</td>
                <td>${escapeHTML(item.type)}</td>
                <td>
                    <span class="status-badge ${statusClass}">
                        ${escapeHTML(status)}
                    </span>
                </td>
                <td>
                    ${riskScore}
                    <br>
                    <small>${riskTier}</small>
                </td>
            </tr>
        `;
    }).join("");
}


function filterCustomerTransactions() {
    const search = searchInput.value.trim().toLowerCase();
    const status = statusFilter.value;

    const filtered = customerTransactions.filter(item => {
        const matchesSearch = item.transaction_id
            .toLowerCase()
            .includes(search);

        const matchesStatus =
            status === "all" || item.scoring_status === status;

        return matchesSearch && matchesStatus;
    });

    displayCustomerTransactions(filtered);
}


async function loadCustomerTransactions(page = 1) {
    customerCurrentPage = page;

    customerTable.innerHTML = `
        <tr>
            <td colspan="6" style="text-align:center;padding:25px;">
                Loading transactions...
            </td>
        </tr>
    `;

    try {
        const offset = (customerCurrentPage - 1) * customerPageSize;

        const response = await fetch(
            `/api/transactions/mine?limit=${customerPageSize}&offset=${offset}`,
            {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            }
        );

        if (response.status === 401) {
            window.location.href = "/login";
            return;
        }

        if (!response.ok) {
            throw new Error(`Request failed: ${response.status}`);
        }

        const result = await response.json();

        customerTransactions = result.items ?? [];
        customerTotalTransactions = result.total ?? 0;

        renderCustomerCharts(customerTransactions);
        updateCustomerStatistics(customerTransactions);
        filterCustomerTransactions();
        renderCustomerPagination();

    } catch (error) {
        console.error("Failed to load customer transactions:", error);

        customerTable.innerHTML = `
            <tr>
                <td colspan="6" style="text-align:center;padding:25px;">
                    Unable to load transactions. Please try again later.
                </td>
            </tr>
        `;
    }
}

searchInput.addEventListener("input", filterCustomerTransactions);
statusFilter.addEventListener("change", filterCustomerTransactions);

loadCustomerTransactions();


let customerActivityChart = null;
let customerSecurityChart = null;

function renderCustomerCharts(transactions) {
    const activityCanvas = document.getElementById("customerChart");
    const securityCanvas = document.getElementById("securityChart");

    if (!activityCanvas || !securityCanvas || typeof Chart === "undefined") {
        return;
    }

    // Activity: transaction amounts grouped by date over the last 7 days.
    const dailyTotals = new Map();

    for (let i = 6; i >= 0; i--) {
        const date = new Date();
        date.setHours(0, 0, 0, 0);
        date.setDate(date.getDate() - i);

        const key = date.toLocaleDateString("en-CA");
        dailyTotals.set(key, 0);
    }

    transactions.forEach(item => {
        if (!item.created_at) return;

        const date = new Date(item.created_at);
        if (Number.isNaN(date.getTime())) return;

        date.setHours(0, 0, 0, 0);
        const key = date.toLocaleDateString("en-CA");

        if (dailyTotals.has(key)) {
            dailyTotals.set(
                key,
                dailyTotals.get(key) + Number(item.amount || 0)
            );
        }
    });

    if (customerActivityChart) {
        customerActivityChart.destroy();
    }

    customerActivityChart = new Chart(activityCanvas, {
        type: "line",
        data: {
            labels: Array.from(dailyTotals.keys()).map(date =>
                new Date(`${date}T00:00:00`).toLocaleDateString(
                    undefined,
                    { weekday: "short" }
                )
            ),
            datasets: [{
                label: "Transaction Amount (NPR)",
                data: Array.from(dailyTotals.values()),
                borderColor: "#3b82f6",
                backgroundColor: "rgba(59,130,246,0.15)",
                fill: true,
                tension: 0.3
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: { beginAtZero: true }
            }
        }
    });

    // Security: group actual prediction tiers.
    const counts = {
        APPROVE: 0,
        REVIEW: 0,
        HIGH_RISK: 0,
        NOT_SCORED: 0
    };

    transactions.forEach(item => {
        if (item.scoring_status !== "SCORED" || !item.prediction) {
            counts.NOT_SCORED++;
            return;
        }

        const tier = item.prediction.risk_tier;

        if (Object.hasOwn(counts, tier)) {
            counts[tier]++;
        }
    });

    if (customerSecurityChart) {
        customerSecurityChart.destroy();
    }

    customerSecurityChart = new Chart(securityCanvas, {
        type: "doughnut",
        data: {
            labels: [
                "APPROVE",
                "REVIEW",
                "HIGH_RISK",
                "NOT SCORED"
            ],
            datasets: [{
                data: [
                    counts.APPROVE,
                    counts.REVIEW,
                    counts.HIGH_RISK,
                    counts.NOT_SCORED
                ],
                backgroundColor: [
                    "#10b981",
                    "#f59e0b",
                    "#ef4444",
                    "#64748b"
                ],
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: "bottom"
                }
            }
        }
    });
}


// ========================================
// LOGOUT
// ========================================

const logoutBtn = document.getElementById("logoutBtn");

logoutBtn.addEventListener("click", async (event) => {
    event.preventDefault();

    if (!confirm("Are you sure you want to logout?")) {
        return;
    }

    logoutBtn.disabled = true;

    try {
        const response = await fetch("/auth/logout", {
            method: "POST",
            credentials: "same-origin"
        });

        if (!response.ok) {
            throw new Error(`Logout failed: ${response.status}`);
        }

        window.location.href = "/login";

    } catch (error) {
        console.error("Logout failed:", error);
        alert("Unable to log out. Please try again.");
        logoutBtn.disabled = false;
    }
});
// ========================================
// CUSTOMER TRANSACTION SUBMISSION
// ========================================


const transactionForm = document.getElementById("transactionForm");
const transactionMessage = document.getElementById("transactionMessage");

transactionForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const submitButton = transactionForm.querySelector(
        'button[type="submit"]'
    );

    const payload = {
        type: document.getElementById("transactionType").value,
        amount: Number(
            document.getElementById("transactionAmount").value
        ),
        name_dest: document.getElementById(
            "transactionDestination"
        ).value.trim(),

        oldbalance_org: Number(
            document.getElementById("oldbalanceOrg").value
        ),
        newbalance_orig: Number(
            document.getElementById("newbalanceOrig").value
        ),
        oldbalance_dest: Number(
            document.getElementById("oldbalanceDest").value
        ),
        newbalance_dest: Number(
            document.getElementById("newbalanceDest").value
        )
    };

    transactionMessage.textContent = "Assessing transaction...";
    transactionMessage.style.color = "#94a3b8";
    submitButton.disabled = true;

    try {
        const response = await fetch("/api/transactions", {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json"
            },
            body: JSON.stringify(payload)
        });

        const result = await response.json();

        if (response.status === 401) {
            window.location.href = "/login";
            return;
        }

        if (!response.ok) {
            const detail = Array.isArray(result.detail)
                ? result.detail.map(error => error.msg).join(", ")
                : result.detail;

            throw new Error(
                detail || `Request failed: ${response.status}`
            );
        }

        if (result.prediction) {
            const probability = (
                Number(result.prediction.fraud_probability) * 100
            ).toFixed(2);

            transactionMessage.textContent =
                `Transaction scored successfully. ` +
                `Risk: ${result.prediction.risk_tier}. ` +
                `Fraud score: ${probability}%. ` +
                `Model: ${result.prediction.model_version}.`;

        } else {
            transactionMessage.textContent =
                "Transaction submitted but no prediction was returned.";
        }

        transactionMessage.style.color = "#34d399";

        transactionForm.reset();

        await loadCustomerTransactions();
        

    } catch (error) {
        console.error("Transaction submission failed:", error);

        transactionMessage.textContent =
            error.message || "Unable to submit transaction.";

        transactionMessage.style.color = "#ef4444";

    } finally {
        submitButton.disabled = false;
    }
});

function renderCustomerPagination() {
    const totalPages = Math.max(
        1,
        Math.ceil(customerTotalTransactions / customerPageSize)
    );

    const previousButton = document.getElementById("previousPage");
    const nextButton = document.getElementById("nextPage");
    const pageInfo = document.getElementById("pageInfo");

    previousButton.disabled = customerCurrentPage <= 1;
    nextButton.disabled = customerCurrentPage >= totalPages;

    pageInfo.textContent =
        `Page ${customerCurrentPage} of ${totalPages} (${customerTotalTransactions} transactions)`;

    previousButton.onclick = () => {
        if (customerCurrentPage > 1) {
            loadCustomerTransactions(customerCurrentPage - 1);
        }
    };

    nextButton.onclick = () => {
        if (customerCurrentPage < totalPages) {
            loadCustomerTransactions(customerCurrentPage + 1);
        }
    };
}


loadCustomerProfile();
