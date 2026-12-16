
/*
 * FraudGuard AI - Analyst Transaction Notes
 * Frontend CRUD functionality
 *
 * Expected API contract:
 * GET    /analyst/notes
 * POST   /analyst/notes
 * PATCH  /analyst/notes/{note_id}
 * DELETE /analyst/notes/{note_id}
 *
 * The backend must enforce ownership and role permissions.
 */

const API_BASE = "http://localhost:8080";
const NOTES_ENDPOINT = "/analyst/notes";

const MAX_NOTE_LENGTH = 2000;
const PAGE_SIZE = 10;

// Change these values when the authenticated Flask page is served.
// Live Server demo defaults to fraud_analyst.
const currentRole =
    document.body.dataset.role || "fraud_analyst";

const currentUserEmail =
    document.body.dataset.userEmail || "";

let currentPage = 1;
let totalPages = 1;
let editingNoteId = null;
let requestInProgress = false;

const elements = {
    message: document.getElementById("notesMessage"),
    createForm: document.getElementById("createNoteForm"),
    transactionId: document.getElementById("transactionId"),
    noteText: document.getElementById("noteText"),
    characterCount: document.getElementById("characterCount"),
    tableBody: document.getElementById("notesTableBody"),

    search: document.getElementById("searchNotes"),
    transactionFilter: document.getElementById("filterTransaction"),
    authorFilter: document.getElementById("filterAuthor"),

    applyFilters: document.getElementById("applyFilters"),
    clearFilters: document.getElementById("clearFilters"),

    previousPage: document.getElementById("previousPage"),
    nextPage: document.getElementById("nextPage"),
    paginationInfo: document.getElementById("paginationInfo"),

    editModal: document.getElementById("editModal"),
    editForm: document.getElementById("editNoteForm"),
    editText: document.getElementById("editNoteText"),
    editCount: document.getElementById("editCharacterCount"),
    cancelEdit: document.getElementById("cancelEdit")
};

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

    if (options.body) {
        headers["Content-Type"] = "application/json";
    }

    if (csrfToken) {
        headers["X-CSRFToken"] = csrfToken;
    }

    const response = await fetch(
        `${API_BASE}${path}`,
        {
            ...options,
            headers,
            credentials: "include"
        }
    );

    if (response.status === 204) {
        return null;
    }

    const contentType = response.headers.get("content-type") || "";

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
        403: "You are not allowed to perform this action.",
        404: "The requested note or transaction was not found.",
        409: "This operation conflicts with existing data.",
        422: "Please check the information you entered."
    };

    return messages[status] || "Something went wrong. Please try again.";
}

// --------------------------------------------------
// Inline feedback
// --------------------------------------------------

function showMessage(message, type = "success") {
    elements.message.textContent = message;
    elements.message.className = `notes-message ${type}`;

    elements.message.scrollIntoView({
        behavior: "smooth",
        block: "nearest"
    });
}

function clearMessage() {
    elements.message.textContent = "";
    elements.message.className = "notes-message";
}

// --------------------------------------------------
// Role-based frontend presentation
// Server-side authorization remains mandatory.
// --------------------------------------------------

function configureRoleView() {
    const isAdmin = currentRole === "admin";

    elements.authorFilter.hidden = !isAdmin;

    document.querySelectorAll(".author-column").forEach(column => {
        column.hidden = !isAdmin;
    });

    if (isAdmin) {
        document.getElementById("notesFilters")
            .classList.add("admin-filter");
    }
}

// --------------------------------------------------
// Character counters and validation
// --------------------------------------------------

elements.noteText.addEventListener("input", () => {
    elements.characterCount.textContent =
        elements.noteText.value.length;
});

elements.editText.addEventListener("input", () => {
    elements.editCount.textContent =
        elements.editText.value.length;
});

function validateNoteText(text) {
    const value = text.trim();

    if (!value) {
        throw new Error("Note text is required.");
    }

    if (value.length > MAX_NOTE_LENGTH) {
        throw new Error(
            `Note cannot exceed ${MAX_NOTE_LENGTH} characters.`
        );
    }

    return value;
}

function validateTransactionId(transactionId) {
    const value = transactionId.trim();

    if (!value) {
        throw new Error("Transaction ID is required.");
    }

    if (value.length > 100) {
        throw new Error("Transaction ID is too long.");
    }

    return value;
}

// --------------------------------------------------
// Create note
// --------------------------------------------------

elements.createForm.addEventListener("submit", async event => {
    event.preventDefault();

    if (requestInProgress) return;

    clearMessage();

    try {
        const transactionId = validateTransactionId(
            elements.transactionId.value
        );

        const text = validateNoteText(
            elements.noteText.value
        );

        requestInProgress = true;

        const button = document.getElementById("saveNoteButton");
        button.disabled = true;
        button.textContent = "Saving...";

        await apiRequest(NOTES_ENDPOINT, {
            method: "POST",
            body: JSON.stringify({
                transaction_id: transactionId,
                text: text
            })
        });

        elements.createForm.reset();
        elements.characterCount.textContent = "0";

        currentPage = 1;

        showMessage("Note created successfully.");

        await loadNotes();

    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        requestInProgress = false;

        const button = document.getElementById("saveNoteButton");
        button.disabled = false;
        button.innerHTML =
            '<i class="fa-solid fa-floppy-disk"></i> Save Note';
    }
});

// --------------------------------------------------
// Build list query
// --------------------------------------------------

function buildListUrl() {
    const params = new URLSearchParams();

    params.set("page", currentPage);
    params.set("page_size", PAGE_SIZE);

    const q = elements.search.value.trim();
    const transactionId =
        elements.transactionFilter.value.trim();

    if (q) {
        params.set("q", q);
    }

    if (transactionId) {
        params.set("transaction_id", transactionId);
    }

    if (currentRole === "admin") {
        const authorEmail = elements.authorFilter.value.trim();

        if (authorEmail) {
            params.set("author_email", authorEmail);
        }
    }

    return `${NOTES_ENDPOINT}?${params.toString()}`;
}

// --------------------------------------------------
// Load notes
// --------------------------------------------------

async function loadNotes() {
    elements.tableBody.replaceChildren();

    const loadingRow = document.createElement("tr");
    const loadingCell = document.createElement("td");

    loadingCell.colSpan = currentRole === "admin" ? 5 : 4;
    loadingCell.className = "notes-empty";
    loadingCell.textContent = "Loading notes...";

    loadingRow.appendChild(loadingCell);
    elements.tableBody.appendChild(loadingRow);

    try {
        const data = await apiRequest(buildListUrl());

        const notes = Array.isArray(data)
            ? data
            : (data?.items || data?.results || data?.notes || []);

        const total = Array.isArray(data)
            ? notes.length
            : Number(data?.total ?? data?.total_count ?? notes.length);

        totalPages = Array.isArray(data)
            ? 1
            : Number(
                data?.total_pages ??
                Math.max(1, Math.ceil(total / PAGE_SIZE))
            );

        renderNotes(notes);
        updatePagination(total);

    } catch (error) {
        elements.tableBody.replaceChildren();

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = currentRole === "admin" ? 5 : 4;
        cell.className = "notes-empty";
        cell.textContent = error.message;

        row.appendChild(cell);
        elements.tableBody.appendChild(row);

        showMessage(error.message, "error");
    }
}

// --------------------------------------------------
// Safe rendering - note content uses textContent.
// --------------------------------------------------

function renderNotes(notes) {
    elements.tableBody.replaceChildren();

    if (!notes.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = currentRole === "admin" ? 5 : 4;
        cell.className = "notes-empty";
        cell.textContent = "No notes found.";

        row.appendChild(cell);
        elements.tableBody.appendChild(row);
        return;
    }

    notes.forEach(note => {
        const row = document.createElement("tr");

        const noteId = note.id ?? note.note_id;
        const transactionId =
            note.transaction_id ?? "Unknown";

        const noteText = note.text ?? note.note_text ?? "";
        const authorEmail =
            note.author_email ?? note.author?.email ?? "Unknown";

        const createdAt =
            note.created_at ?? note.created_on ?? "";

        const transactionCell = document.createElement("td");
        transactionCell.textContent = String(transactionId);

        const textCell = document.createElement("td");
        textCell.className = "note-text-cell";
        textCell.textContent = String(noteText);

        const authorCell = document.createElement("td");
        authorCell.className = "author-column";
        authorCell.textContent = String(authorEmail);
        authorCell.hidden = currentRole !== "admin";

        const dateCell = document.createElement("td");
        dateCell.textContent = formatDate(createdAt);

        const actionsCell = document.createElement("td");
        const actions = document.createElement("div");

        actions.className = "note-row-actions";

        // Analysts see only their own notes from the backend.
        // Admins can manage all notes.
        const canManage =
            currentRole === "admin" ||
            !currentUserEmail ||
            authorEmail.toLowerCase() ===
                currentUserEmail.toLowerCase();

        if (canManage && noteId !== undefined && noteId !== null) {
            const editButton = document.createElement("button");

            editButton.type = "button";
            editButton.className = "notes-edit";
            editButton.textContent = "Edit";
            editButton.dataset.action = "edit";
            editButton.dataset.id = String(noteId);
            editButton.dataset.text = String(noteText);

            const deleteButton = document.createElement("button");

            deleteButton.type = "button";
            deleteButton.className = "notes-delete";
            deleteButton.textContent = "Delete";
            deleteButton.dataset.action = "delete";
            deleteButton.dataset.id = String(noteId);

            actions.append(editButton, deleteButton);
        } else {
            actions.textContent = "View only";
        }

        actionsCell.appendChild(actions);

        row.append(
            transactionCell,
            textCell,
            authorCell,
            dateCell,
            actionsCell
        );

        elements.tableBody.appendChild(row);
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
// Edit and delete button handling
// --------------------------------------------------

elements.tableBody.addEventListener("click", event => {
    const button = event.target.closest("button[data-action]");

    if (!button) return;

    const noteId = button.dataset.id;

    if (button.dataset.action === "edit") {
        openEditModal(noteId, button.dataset.text);
    }

    if (button.dataset.action === "delete") {
        deleteNote(noteId);
    }
});

// --------------------------------------------------
// Open edit modal
// --------------------------------------------------

function openEditModal(noteId, noteText) {
    editingNoteId = noteId;

    elements.editText.value = noteText;
    elements.editCount.textContent = noteText.length;

    elements.editModal.classList.add("open");
    elements.editModal.setAttribute("aria-hidden", "false");
}

function closeEditModal() {
    editingNoteId = null;

    elements.editForm.reset();
    elements.editCount.textContent = "0";

    elements.editModal.classList.remove("open");
    elements.editModal.setAttribute("aria-hidden", "true");
}

elements.cancelEdit.addEventListener("click", closeEditModal);

// --------------------------------------------------
// Update note
// --------------------------------------------------

elements.editForm.addEventListener("submit", async event => {
    event.preventDefault();

    if (requestInProgress || !editingNoteId) return;

    clearMessage();

    try {
        const text = validateNoteText(
            elements.editText.value
        );

        requestInProgress = true;

        const button = document.getElementById("updateNoteButton");
        button.disabled = true;
        button.textContent = "Updating...";

        await apiRequest(
            `${NOTES_ENDPOINT}/${encodeURIComponent(editingNoteId)}`,
            {
                method: "PATCH",
                body: JSON.stringify({ text })
            }
        );

        closeEditModal();

        showMessage("Note updated successfully.");

        await loadNotes();

    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        requestInProgress = false;

        const button = document.getElementById("updateNoteButton");
        button.disabled = false;
        button.textContent = "Update Note";
    }
});

// --------------------------------------------------
// Delete note
// --------------------------------------------------

async function deleteNote(noteId) {
    if (requestInProgress) return;

    const confirmed = window.confirm(
        "Are you sure you want to permanently delete this note?"
    );

    if (!confirmed) return;

    clearMessage();

    try {
        requestInProgress = true;

        await apiRequest(
            `${NOTES_ENDPOINT}/${encodeURIComponent(noteId)}`,
            {
                method: "DELETE"
            }
        );

        showMessage("Note deleted successfully.");

        await loadNotes();

    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        requestInProgress = false;
    }
}

// --------------------------------------------------
// Search and filtering
// --------------------------------------------------

function applyFilters() {
    currentPage = 1;
    clearMessage();
    loadNotes();
}

elements.applyFilters.addEventListener("click", applyFilters);

elements.search.addEventListener("keydown", event => {
    if (event.key === "Enter") {
        applyFilters();
    }
});

elements.transactionFilter.addEventListener("keydown", event => {
    if (event.key === "Enter") {
        applyFilters();
    }
});

elements.authorFilter.addEventListener("keydown", event => {
    if (event.key === "Enter") {
        applyFilters();
    }
});

elements.clearFilters.addEventListener("click", () => {
    elements.search.value = "";
    elements.transactionFilter.value = "";
    elements.authorFilter.value = "";

    currentPage = 1;
    clearMessage();

    loadNotes();
});

// --------------------------------------------------
// Server-side pagination
// --------------------------------------------------

function updatePagination(total) {
    elements.paginationInfo.textContent =
        `Page ${currentPage} of ${totalPages} | ${total} notes`;

    elements.previousPage.disabled = currentPage <= 1;
    elements.nextPage.disabled = currentPage >= totalPages;
}

elements.previousPage.addEventListener("click", () => {
    if (currentPage > 1) {
        currentPage--;
        loadNotes();
    }
});

elements.nextPage.addEventListener("click", () => {
    if (currentPage < totalPages) {
        currentPage++;
        loadNotes();
    }
});

// --------------------------------------------------
// Start
// --------------------------------------------------

configureRoleView();
loadNotes();
