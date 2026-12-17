
const fileInput = document.getElementById("csvFile");
const dropZone = document.getElementById("dropZone");
const browseBtn = document.getElementById("browseBtn");
const removeBtn = document.getElementById("removeBtn");

const selectedFile = document.getElementById("selectedFile");
const validateBtn = document.getElementById("validateBtn");
const processBtn = document.getElementById("processBtn");

let currentFile = null;
let headers = [];
let records = [];
let isValidated = false;

const MAX_SIZE = 20 * 1024 * 1024;
const PREVIEW_LIMIT = 10;


/* CSV PARSER */

function parseCSV(text) {
    const rows = [];
    let row = [];
    let cell = "";
    let insideQuotes = false;

    for (let i = 0; i < text.length; i++) {
        const char = text[i];
        const next = text[i + 1];

        if (char === '"' && insideQuotes && next === '"') {
            cell += '"';
            i++;
        } else if (char === '"') {
            insideQuotes = !insideQuotes;
        } else if (char === "," && !insideQuotes) {
            row.push(cell);
            cell = "";
        } else if ((char === "\n" || char === "\r") && !insideQuotes) {
            if (char === "\r" && next === "\n") i++;

            row.push(cell);

            if (row.some(value => value.trim() !== "")) {
                rows.push(row);
            }

            row = [];
            cell = "";
        } else {
            cell += char;
        }
    }

    if (insideQuotes) {
        throw new Error("CSV has an unclosed quotation mark.");
    }

    if (cell.length > 0 || row.length > 0) {
        row.push(cell);

        if (row.some(value => value.trim() !== "")) {
            rows.push(row);
        }
    }

    return rows;
}


/* MESSAGE */

function showMessage(text, type) {
    const message = document.getElementById("message");
    message.textContent = text;
    message.className = "message " + type;
    message.hidden = false;
}

function clearMessage() {
    document.getElementById("message").hidden = true;
}


/* FILE SIZE */

function formatSize(size) {
    if (size < 1024) return size + " Bytes";
    if (size < 1024 * 1024) return (size / 1024).toFixed(2) + " KB";

    return (size / (1024 * 1024)).toFixed(2) + " MB";
}


/* FILE SELECTION */

browseBtn.addEventListener("click", () => fileInput.click());

dropZone.addEventListener("click", event => {
    if (!event.target.closest("button")) {
        fileInput.click();
    }
});

fileInput.addEventListener("change", event => {
    const file = event.target.files[0];
    if (file) handleFile(file);
});


/* DRAG AND DROP */

["dragenter", "dragover"].forEach(eventName => {
    dropZone.addEventListener(eventName, event => {
        event.preventDefault();
        dropZone.classList.add("drag-over");
    });
});

["dragleave", "drop"].forEach(eventName => {
    dropZone.addEventListener(eventName, event => {
        event.preventDefault();
        dropZone.classList.remove("drag-over");
    });
});

dropZone.addEventListener("drop", event => {
    const file = event.dataTransfer.files[0];
    if (file) handleFile(file);
});


/* HANDLE FILE */

async function handleFile(file) {
    clearMessage();

    if (!file.name.toLowerCase().endsWith(".csv")) {
        showMessage("Please upload a CSV file only.", "error");
        return;
    }

    if (file.size === 0) {
        showMessage("The selected file is empty.", "error");
        return;
    }

    if (file.size > MAX_SIZE) {
        showMessage("File size exceeds the 20 MB limit.", "error");
        return;
    }

    try {
        const text = await file.text();
        const parsed = parseCSV(text);

        if (parsed.length < 2) {
            throw new Error("CSV must contain headers and at least one record.");
        }

        headers = parsed[0].map((value, index) => {
            const clean = value.trim().replace(/^\uFEFF/, "");
            return clean || `Column ${index + 1}`;
        });

        records = parsed.slice(1);
        currentFile = file;
        isValidated = false;

        document.getElementById("fileName").textContent = file.name;
        document.getElementById("fileSize").textContent = formatSize(file.size);

        selectedFile.hidden = false;

        document.getElementById("fileCount").textContent = "1";
        document.getElementById("recordCount").textContent = records.length;
        document.getElementById("columnCount").textContent = headers.length;
        document.getElementById("validationStatus").textContent = "Pending";

        validateBtn.disabled = false;
        processBtn.disabled = true;

        document.getElementById("validationCard").hidden = true;

        renderPreview();

        showMessage(
            "CSV file selected successfully. Review the preview and validate the dataset.",
            "success"
        );

    } catch (error) {
        showMessage(error.message || "Unable to read CSV file.", "error");
    }
}


/* DATA PREVIEW */

function renderPreview() {
    const tableHead = document.getElementById("tableHead");
    const tableBody = document.getElementById("tableBody");

    tableHead.replaceChildren();
    tableBody.replaceChildren();

    const headRow = document.createElement("tr");

    headers.forEach(header => {
        const th = document.createElement("th");
        th.textContent = header;
        headRow.appendChild(th);
    });

    tableHead.appendChild(headRow);

    records.slice(0, PREVIEW_LIMIT).forEach(record => {
        const tr = document.createElement("tr");

        headers.forEach((header, index) => {
            const td = document.createElement("td");
            td.textContent = record[index] ?? "";
            td.title = record[index] ?? "";
            tr.appendChild(td);
        });

        tableBody.appendChild(tr);
    });

    document.getElementById("emptyState").hidden = true;
    document.getElementById("tableContainer").hidden = false;

    document.getElementById("previewCount").textContent =
        `Showing ${Math.min(records.length, PREVIEW_LIMIT)} of ${records.length} records`;
}


/* VALIDATION */

validateBtn.addEventListener("click", validateCSV);

function validateCSV() {
    if (!currentFile) return;

    const normalizedHeaders = headers.map(header =>
        header.trim().toLowerCase()
    );

    const duplicateHeaderList = normalizedHeaders.filter(
        (header, index) =>
            normalizedHeaders.indexOf(header) !== index
    );

    const emptyHeaderCount = headers.filter(
        header => !header.trim()
    ).length;

    let emptyCount = 0;
    let invalidCount = 0;

    records.forEach(record => {
        if (record.every(value => value.trim() === "")) {
            emptyCount++;
        }

        if (record.length !== headers.length) {
            invalidCount++;
        }
    });

    const issues = [];

    if (duplicateHeaderList.length > 0) {
        issues.push("Duplicate column headers found.");
    }

    if (emptyHeaderCount > 0) {
        issues.push("Empty column headers found.");
    }

    if (emptyCount > 0) {
        issues.push(`${emptyCount} empty records found.`);
    }

    if (invalidCount > 0) {
        issues.push(`${invalidCount} records have inconsistent column counts.`);
    }

    const passed = issues.length === 0;

    document.getElementById("validRecords").textContent =
        records.length - emptyCount;

    document.getElementById("emptyRecords").textContent = emptyCount;
    document.getElementById("invalidRecords").textContent = invalidCount;
    document.getElementById("duplicateHeaders").textContent =
        duplicateHeaderList.length;

    const badge = document.getElementById("validationBadge");
    badge.textContent = passed ? "Validation Passed" : "Issues Found";
    badge.className = passed
        ? "validation-badge passed"
        : "validation-badge failed";

    const details = document.getElementById("validationDetails");
    details.replaceChildren();

    if (passed) {
        const p = document.createElement("p");
        p.className = "ok";
        p.textContent = "✓ Basic CSV structure validation passed.";
        details.appendChild(p);

        const note = document.createElement("p");
        note.textContent =
            "Note: Model-specific columns, data types and feature compatibility still need backend validation.";
        details.appendChild(note);

        isValidated = true;
        processBtn.disabled = false;

        document.getElementById("validationStatus").textContent = "Passed";

        showMessage(
            "CSV structure is valid and ready for the next step.",
            "success"
        );

    } else {
        issues.forEach(issue => {
            const p = document.createElement("p");
            p.className = "issue";
            p.textContent = "✕ " + issue;
            details.appendChild(p);
        });

        isValidated = false;
        processBtn.disabled = true;

        document.getElementById("validationStatus").textContent = "Failed";

        showMessage(
            "Validation failed. Please correct the CSV file.",
            "error"
        );
    }

    document.getElementById("validationCard").hidden = false;
}


/* PREPARE FOR ANALYSIS */

processBtn.addEventListener("click", () => {
    if (!currentFile || !isValidated) return;

    showMessage(
        "CSV validation completed. Backend API is not connected yet, so fraud predictions have not been generated.",
        "warning"
    );

    document.getElementById("validationStatus").textContent = "Ready";
});


/* REMOVE FILE */

removeBtn.addEventListener("click", resetPage);

function resetPage() {
    currentFile = null;
    headers = [];
    records = [];
    isValidated = false;

    fileInput.value = "";

    selectedFile.hidden = true;
    validateBtn.disabled = true;
    processBtn.disabled = true;

    document.getElementById("fileCount").textContent = "0";
    document.getElementById("recordCount").textContent = "0";
    document.getElementById("columnCount").textContent = "0";
    document.getElementById("validationStatus").textContent = "Waiting";

    document.getElementById("validationCard").hidden = true;
    document.getElementById("tableContainer").hidden = true;
    document.getElementById("emptyState").hidden = false;

    document.getElementById("tableHead").replaceChildren();
    document.getElementById("tableBody").replaceChildren();

    document.getElementById("previewCount").textContent = "No data";

    clearMessage();
}


/* INITIALIZE */

resetPage();
