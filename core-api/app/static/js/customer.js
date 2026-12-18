
const customerTable = document.getElementById("customerTable");
const searchInput = document.getElementById("searchInput");
const statusFilter = document.getElementById("statusFilter");

let customerTransactions = [];

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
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

async function loadCustomerTransactions() {
    customerTable.innerHTML = `
        <tr>
            <td colspan="6" style="text-align:center;padding:25px;">
                Loading transactions...
            </td>
        </tr>
    `;

    try {
        const response = await fetch(
            "/api/transactions/mine?limit=100&offset=0",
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

        filterCustomerTransactions();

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

// ========================================
// TRANSACTION ACTIVITY CHART
// ========================================

new Chart(document.getElementById("customerChart"), {

    type: "line",

    data: {
        labels: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],

        datasets: [{
            label: "Transaction Amount (NPR)",

            data: [12000, 18000, 9000, 25000, 15000, 30000, 22000],

            borderColor: "#3b82f6",

            backgroundColor: "rgba(59,130,246,0.15)",

            fill: true,

            tension: 0.4
        }]
    },

    options: {
        responsive: true,
        maintainAspectRatio: false,

        plugins: {
            legend: {
                labels: {
                    color: "#cbd5e1"
                }
            }
        },

        scales: {
            x: {
                ticks: { color: "#94a3b8" },
                grid: { color: "#25344c" }
            },

            y: {
                beginAtZero: true,
                ticks: { color: "#94a3b8" },
                grid: { color: "#25344c" }
            }
        }
    }
});


// ========================================
// TRANSACTION SECURITY CHART
// ========================================

new Chart(document.getElementById("securityChart"), {

    type: "doughnut",

    data: {
        labels: ["Safe", "Pending", "Flagged"],

        datasets: [{
            data: [148, 6, 2],

            backgroundColor: [
                "#10b981",
                "#f59e0b",
                "#ef4444"
            ],

            borderWidth: 0
        }]
    },

    options: {
        responsive: true,
        maintainAspectRatio: false,

        plugins: {
            legend: {
                position: "bottom",

                labels: {
                    color: "#cbd5e1",
                    padding: 20
                }
            }
        }
    }
});


// ========================================
// REPORT SUSPICIOUS ACTIVITY
// ========================================

document.getElementById("reportForm").addEventListener("submit", function(event) {

    event.preventDefault();

    const transactionId =
        document.getElementById("reportTransaction").value.trim();

    const issue =
        document.getElementById("issueType").value;

    const description =
        document.getElementById("reportDescription").value.trim();

    const message =
        document.getElementById("reportMessage");

    if (!transactionId || !issue || !description) {
        message.textContent = "Please complete all fields.";
        message.style.color = "#f87171";
        return;
    }

    // Frontend demo only. This does not send or save a real report.
    console.log("Demo report submitted:", {
        transactionId,
        issue
    });

    message.textContent =
        "Demo report submitted. Connect the backend to save and review it.";

    message.style.color = "#34d399";

    this.reset();
});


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
