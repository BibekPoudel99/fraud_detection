
// ========================================
// FRAUDGUARD AI - CUSTOMER DASHBOARD
// ========================================

// Sample data for frontend demonstration only.

const customerTransactions = [
    {
        id: "TXN1001",
        date: "2026-12-12",
        amount: 15000,
        type: "Online Payment",
        status: "Successful",
        risk: 8
    },
    {
        id: "TXN1002",
        date: "2026-12-11",
        amount: 25000,
        type: "Bank Transfer",
        status: "Successful",
        risk: 12
    },
    {
        id: "TXN1005",
        date: "2026-12-10",
        amount: 85000,
        type: "Online Transfer",
        status: "Flagged",
        risk: 96
    },
    {
        id: "TXN1008",
        date: "2026-12-09",
        amount: 5000,
        type: "Mobile Payment",
        status: "Pending",
        risk: 45
    },
    {
        id: "TXN1010",
        date: "2026-12-08",
        amount: 12000,
        type: "Bank Transfer",
        status: "Successful",
        risk: 10
    },
    {
        id: "TXN1012",
        date: "2026-12-07",
        amount: 45000,
        type: "Online Transfer",
        status: "Pending",
        risk: 78
    }
];

// ========================================
// DISPLAY TRANSACTIONS
// ========================================

const customerTable = document.getElementById("customerTable");

function displayCustomerTransactions(data) {

    if (data.length === 0) {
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

        let badge = "success";

        if (item.status === "Pending") badge = "pending";
        if (item.status === "Flagged") badge = "alert";

        return `
            <tr>
                <td>${item.id}</td>
                <td>${item.date}</td>
                <td>NPR ${item.amount.toLocaleString("en-IN")}</td>
                <td>${item.type}</td>
                <td>
                    <span class="status-badge ${badge}">
                        ${item.status}
                    </span>
                </td>
                <td>${item.risk}%</td>
            </tr>
        `;

    }).join("");
}

displayCustomerTransactions(customerTransactions);


// ========================================
// SEARCH AND FILTER
// ========================================

const searchInput = document.getElementById("searchInput");
const statusFilter = document.getElementById("statusFilter");

function filterCustomerTransactions() {

    const search = searchInput.value.toLowerCase();
    const status = statusFilter.value;

    const filtered = customerTransactions.filter(item => {

        const matchesSearch =
            item.id.toLowerCase().includes(search);

        const matchesStatus =
            status === "all" || item.status === status;

        return matchesSearch && matchesStatus;
    });

    displayCustomerTransactions(filtered);
}

searchInput.addEventListener("input", filterCustomerTransactions);
statusFilter.addEventListener("change", filterCustomerTransactions);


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

document.getElementById("logoutBtn").addEventListener("click", function(event) {

    event.preventDefault();

    if (confirm("Are you sure you want to logout?")) {

        // Replace with POST /auth/logout when Flask is connected.
        window.location.href = "login.html";

    }

});
