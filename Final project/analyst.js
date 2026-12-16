
// ========================================
// FRAUDGUARD AI - ANALYST DASHBOARD
// ========================================

// Sample demonstration data
// Replace with Flask API data when backend is ready.

const transactions = [
    {
        id: "TXN1005",
        customer: "Ram Sharma",
        amount: 85000,
        location: "Kathmandu",
        score: 96,
        risk: "High",
        status: "Pending"
    },
    {
        id: "TXN1006",
        customer: "Sita Thapa",
        amount: 12000,
        location: "Pokhara",
        score: 35,
        risk: "Low",
        status: "Resolved"
    },
    {
        id: "TXN1007",
        customer: "Hari Karki",
        amount: 45000,
        location: "Lalitpur",
        score: 78,
        risk: "High",
        status: "Investigating"
    },
    {
        id: "TXN1008",
        customer: "Anita Rai",
        amount: 25000,
        location: "Biratnagar",
        score: 55,
        risk: "Medium",
        status: "Pending"
    },
    {
        id: "TXN1012",
        customer: "Bikash Joshi",
        amount: 45000,
        location: "Pokhara",
        score: 92,
        risk: "High",
        status: "Pending"
    },
    {
        id: "TXN1015",
        customer: "Mina KC",
        amount: 8000,
        location: "Dhangadhi",
        score: 15,
        risk: "Low",
        status: "Resolved"
    }
];

// ========================================
// DISPLAY TRANSACTIONS
// ========================================

const table = document.getElementById("analystTable");

function displayTransactions(data) {

    if (!data.length) {
        table.innerHTML = `
            <tr>
                <td colspan="8" style="text-align:center;padding:25px;">
                    No transactions found.
                </td>
            </tr>
        `;
        return;
    }

    table.innerHTML = data.map(transaction => {

        const riskClass =
            transaction.risk === "High" ? "risk-high" :
            transaction.risk === "Medium" ? "risk-medium" :
            "risk-low";

        return `
            <tr>
                <td>${transaction.id}</td>
                <td>${transaction.customer}</td>
                <td>NPR ${transaction.amount.toLocaleString("en-IN")}</td>
                <td>${transaction.location}</td>
                <td>${transaction.score}%</td>
                <td>
                    <span class="risk ${riskClass}">
                        ${transaction.risk}
                    </span>
                </td>
                <td>
                    <span class="status">${transaction.status}</span>
                </td>
                <td>
                    <button class="action-btn"
                        onclick="viewCase('${transaction.id}')">
                        View
                    </button>
                </td>
            </tr>
        `;

    }).join("");
}

// Initial table
displayTransactions(transactions);


// ========================================
// SEARCH AND FILTER
// ========================================

const searchInput = document.getElementById("searchInput");
const riskFilter = document.getElementById("riskFilter");
const statusFilter = document.getElementById("statusFilter");

function filterTransactions() {

    const search = searchInput.value.toLowerCase();
    const risk = riskFilter.value;
    const status = statusFilter.value;

    const filtered = transactions.filter(transaction => {

        const matchesSearch =
            transaction.id.toLowerCase().includes(search) ||
            transaction.customer.toLowerCase().includes(search);

        const matchesRisk =
            risk === "all" || transaction.risk === risk;

        const matchesStatus =
            status === "all" || transaction.status === status;

        return matchesSearch && matchesRisk && matchesStatus;

    });

    displayTransactions(filtered);
}

searchInput.addEventListener("input", filterTransactions);
riskFilter.addEventListener("change", filterTransactions);
statusFilter.addEventListener("change", filterTransactions);


// ========================================
// INVESTIGATE TRANSACTION
// ========================================

function viewCase(id) {

    const transaction = transactions.find(item => item.id === id);

    if (!transaction) return;

    const action = prompt(
        `Transaction: ${transaction.id}\n` +
        `Customer: ${transaction.customer}\n` +
        `Amount: NPR ${transaction.amount.toLocaleString("en-IN")}\n` +
        `Risk Score: ${transaction.score}%\n` +
        `Risk Level: ${transaction.risk}\n` +
        `Current Status: ${transaction.status}\n\n` +
        `Enter status:\n` +
        `Pending / Investigating / Resolved`
    );

    if (!action) return;

    const validStatuses = [
        "Pending",
        "Investigating",
        "Resolved"
    ];

    const newStatus = validStatuses.find(
        status => status.toLowerCase() === action.trim().toLowerCase()
    );

    if (!newStatus) {
        alert("Invalid status. Please try again.");
        return;
    }

    transaction.status = newStatus;

    displayTransactions(
        transactions.filter(transaction => {
            const search = searchInput.value.toLowerCase();

            return (
                (transaction.id.toLowerCase().includes(search) ||
                 transaction.customer.toLowerCase().includes(search)) &&
                (riskFilter.value === "all" ||
                 transaction.risk === riskFilter.value) &&
                (statusFilter.value === "all" ||
                 transaction.status === statusFilter.value)
            );
        })
    );

    alert(`Transaction ${id} updated to ${newStatus}.`);

}


// ========================================
// INVESTIGATION ANALYTICS CHART
// ========================================

const investigationCanvas =
    document.getElementById("investigationChart");

new Chart(investigationCanvas, {

    type: "line",

    data: {
        labels: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],

        datasets: [
            {
                label: "Investigated Cases",

                data: [12, 19, 15, 25, 20, 30, 28],

                borderColor: "#3b82f6",

                backgroundColor: "rgba(59,130,246,0.15)",

                fill: true,

                tension: 0.4
            },
            {
                label: "Resolved Cases",

                data: [8, 14, 12, 18, 16, 24, 22],

                borderColor: "#10b981",

                backgroundColor: "rgba(16,185,129,0.1)",

                fill: true,

                tension: 0.4
            }
        ]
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
// RISK DISTRIBUTION CHART
// ========================================

const riskCanvas = document.getElementById("riskChart");

new Chart(riskCanvas, {

    type: "doughnut",

    data: {
        labels: ["High Risk", "Medium Risk", "Low Risk"],

        datasets: [{
            data: [38, 82, 125],

            backgroundColor: [
                "#ef4444",
                "#f59e0b",
                "#10b981"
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
// LOGOUT
// ========================================

document.getElementById("logoutBtn").addEventListener("click", function(event) {

    event.preventDefault();

    if (confirm("Are you sure you want to logout?")) {
        // Frontend preview only.
        // Replace with POST /auth/logout when Flask authentication is connected.
        window.location.href = "login.html";
    }

});
