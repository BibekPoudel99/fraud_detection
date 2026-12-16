
// Sample transaction data
const transactions = [
    {
        id: "TXN1001",
        customer: "Ram Sharma",
        amount: "Rs. 25,000",
        location: "Kathmandu",
        risk: 12,
        status: "Legitimate"
    },
    {
        id: "TXN1002",
        customer: "Hari Thapa",
        amount: "Rs. 85,000",
        location: "Pokhara",
        risk: 92,
        status: "Fraud"
    },
    {
        id: "TXN1003",
        customer: "Sita Karki",
        amount: "Rs. 12,500",
        location: "Lalitpur",
        risk: 25,
        status: "Legitimate"
    },
    {
        id: "TXN1004",
        customer: "Amit Gupta",
        amount: "Rs. 1,50,000",
        location: "Biratnagar",
        risk: 75,
        status: "Pending"
    },
    {
        id: "TXN1005",
        customer: "Rita Joshi",
        amount: "Rs. 45,000",
        location: "Dhangadhi",
        risk: 88,
        status: "Fraud"
    }
];

// Display transactions
const table = document.getElementById("transactionTable");

table.innerHTML = transactions.map(txn => {

    let statusClass = "safe";

    if (txn.status === "Fraud") {
        statusClass = "danger";
    } else if (txn.status === "Pending") {
        statusClass = "pending";
    }

    return `
        <tr>
            <td>${txn.id}</td>
            <td>${txn.customer}</td>
            <td>${txn.amount}</td>
            <td>${txn.location}</td>
            <td>${txn.risk}%</td>
            <td>
                <span class="status ${statusClass}">
                    ${txn.status}
                </span>
            </td>
        </tr>
    `;
}).join("");

// Transaction analytics chart
new Chart(document.getElementById("transactionChart"), {
    type: "line",

    data: {
        labels: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],

        datasets: [
            {
                label: "Legitimate",
                data: [120, 150, 180, 140, 200, 190, 230],
                borderColor: "#10b981",
                tension: 0.4
            },
            {
                label: "Suspicious",
                data: [10, 15, 12, 25, 18, 30, 22],
                borderColor: "#ef4444",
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
                    color: "#e5edf8"
                }
            }
        },
        scales: {
            x: {
                ticks: { color: "#8b9bb4" },
                grid: { color: "#25334a" }
            },
            y: {
                ticks: { color: "#8b9bb4" },
                grid: { color: "#25334a" }
            }
        }
    }
});

// Fraud distribution chart
new Chart(document.getElementById("fraudChart"), {
    type: "doughnut",

    data: {
        labels: ["Legitimate", "Fraud", "Pending"],

        datasets: [{
            data: [11982, 128, 340],
            backgroundColor: [
                "#10b981",
                "#ef4444",
                "#f59e0b"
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
                    color: "#e5edf8",
                    padding: 20
                }
            }
        }
    }
});
