"use strict";

const pageMessage = document.getElementById("pageMessage");

function showMessage(message, kind = "error") {
  if (!pageMessage) return;
  pageMessage.textContent = message;
  pageMessage.dataset.kind = kind;
}

function apiErrorMessage(data, statusCode) {
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) {
    return data.detail.map(item => item.msg || "Invalid input").join(", ");
  }
  const messages = {
    401: "Your session has expired. Please sign in again.",
    403: "You do not have permission to perform this action.",
    404: "The requested record was not found.",
    413: "The uploaded file is too large.",
    422: "Please check the submitted information.",
    503: "A required service is temporarily unavailable."
  };
  return messages[statusCode] || "The request failed. Please try again.";
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, {
    ...options,
    headers,
    credentials: "same-origin"
  });
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : await response.text();
  if (!response.ok) {
    const message = apiErrorMessage(data, response.status);
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return data;
}

function appendCell(row, value, className = "") {
  const cell = document.createElement("td");
  cell.textContent = value == null ? "" : String(value);
  if (className) cell.className = className;
  row.appendChild(cell);
  return cell;
}

function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

function formParams(form, dateTimeNames = []) {
  const params = new URLSearchParams();
  for (const [key, rawValue] of new FormData(form).entries()) {
    if (typeof rawValue !== "string" || !rawValue.trim()) continue;
    let value = rawValue.trim();
    if (dateTimeNames.includes(key)) {
      const date = new Date(value);
      if (!Number.isNaN(date.getTime())) value = date.toISOString();
    }
    params.set(key, value);
  }
  return params;
}

function readFormQuery(form, dateTimeNames = []) {
  const params = new URLSearchParams(window.location.search);
  for (const [key, value] of params.entries()) {
    const field = form.elements.namedItem(key);
    if (!field) continue;
    field.value = dateTimeNames.includes(key)
      ? (() => {
          const date = new Date(value);
          return Number.isNaN(date.getTime())
            ? ""
            : new Date(date.getTime() - date.getTimezoneOffset() * 60000)
                .toISOString()
                .slice(0, 16);
        })()
      : value;
  }
  return params;
}

function navigateToRoleHome(role) {
  const target = {
    admin: "/admin",
    fraud_analyst: "/analyst",
    customer: "/customer"
  }[role];
  window.location.assign(target || "/login");
}

function initializeAuthForms() {
  document.querySelectorAll("[data-auth-form]").forEach(form => {
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const message = form.querySelector("#formMessage");
      const action = form.dataset.authForm;
      const email = form.elements.namedItem("email").value.trim();
      const password = form.elements.namedItem("password").value;
      message.textContent = "";
      try {
        const result = await api(`/auth/${action}`, {
          method: "POST",
          body: JSON.stringify({ email, password })
        });
        if (action === "login") {
          navigateToRoleHome(result.user.role);
          return;
        }
        message.textContent = "Account created. You can now sign in.";
        form.reset();
      } catch (error) {
        message.textContent = error.message;
      }
    });
  });
}

function initializeNavigation() {
  const button = document.querySelector(".nav-toggle");
  const nav = document.getElementById("siteNav");
  if (!button || !nav) return;
  button.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    button.setAttribute("aria-expanded", String(open));
  });
}

function initializeLogout() {
  const logoutForm = document.getElementById("dashboardLogoutForm");

  if (!logoutForm) return;

  logoutForm.addEventListener("submit", async event => {
    event.preventDefault();

    const button = logoutForm.querySelector('button[type="submit"]');
    button.disabled = true;

    try {
      const response = await fetch(logoutForm.action, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          Accept: "application/json"
        }
      });

      if (!response.ok) {
        throw new Error("Unable to log out. Please try again.");
      }

      window.location.replace("/login");
    } catch (error) {
      button.disabled = false;
      alert(error.message);
    }
  });
}

function createMetric(label, value) {
  const item = document.createElement("div");
  item.className = "metric";
  const title = document.createElement("span");
  title.textContent = label;
  const metric = document.createElement("strong");
  metric.textContent = String(value);
  item.append(title, metric);
  return item;
}

async function initializeDashboard(root) {
  const status = document.getElementById("socketStatus");
  const state = document.getElementById("dashboardState");
  const metrics = document.getElementById("dashboardMetrics");
  const rows = document.getElementById("livePredictions");
  const sinceOpen = { total: 0 };
  const mockMode = new URLSearchParams(window.location.search).get("mock") === "1";
  const mockCounts = { APPROVE: 0, REVIEW: 0, HIGH_RISK: 0 };
  let reconnectDelay = 1000;
  let socket;

  function showMetrics(summary) {
    const cards = [
      createMetric(
        mockMode ? "Mock predictions" : "Predictions",
        summary.total_predictions || 0
      ),
      createMetric(
        mockMode ? "Mock flagged share" : "Flagged share",
        `${((summary.flagged_share || 0) * 100).toFixed(2)}%`
      )
    ];
    if (!mockMode) cards.push(createMetric("New since opened", sinceOpen.total));
    cards.push(
      ...["APPROVE", "REVIEW", "HIGH_RISK"].map(tier =>
        createMetric(tier, summary.tier_counts?.[tier] || 0)
      )
    );
    metrics.replaceChildren(...cards);
  }

  function addPrediction(message, highlight = false, isMock = false) {
    const empty = rows.querySelector(".empty");
    if (empty) empty.closest("tr").remove();
    const row = document.createElement("tr");
    appendCell(row, message.transaction_id);
    appendCell(row, message.source);
    appendCell(row, message.risk_tier, `status status-${message.risk_tier.toLowerCase().replace("_", "-")}`);
    appendCell(row, Number(message.fraud_probability).toFixed(4));
    appendCell(row, message.model_version);
    appendCell(row, formatTime(message.decision_written_at));
    const actionCell = document.createElement("td");
    if (message.risk_tier === "HIGH_RISK" && !isMock) {
      const link = document.createElement("a");
      link.href = `/analyst/review/${encodeURIComponent(message.id)}`;
      link.textContent = "Review";
      actionCell.appendChild(link);
    }
    row.appendChild(actionCell);
    if (highlight) row.classList.add("new-prediction");
    rows.prepend(row);
    while (rows.children.length > 50) rows.lastElementChild.remove();
  }

  function validPrediction(message) {
    return message &&
      message.type === "prediction" &&
      Number.isInteger(message.id) &&
      typeof message.transaction_id === "string" &&
      ["APPROVE", "REVIEW", "HIGH_RISK"].includes(message.risk_tier) &&
      Number.isFinite(message.fraud_probability) &&
      typeof message.model_version === "string" &&
      typeof message.source === "string" &&
      typeof message.decision_written_at === "string";
  }

  function handlePrediction(message, isMock = false) {
    if (!validPrediction(message)) return;
    addPrediction(message, true, isMock);
    sinceOpen.total += 1;
    if (isMock) {
      mockCounts[message.risk_tier] += 1;
      const flagged = mockCounts.REVIEW + mockCounts.HIGH_RISK;
      showMetrics({
        total_predictions: sinceOpen.total,
        flagged_share: flagged / sinceOpen.total,
        tier_counts: mockCounts
      });
      return;
    }
    api("/api/dashboard/summary").then(showMetrics).catch(error => {
      state.textContent = error.message;
    });
  }

  if (mockMode) {
    if (!document.querySelector('script[src="/static/js/dev_feed.js"]')) {
      status.textContent = "Mock feed unavailable: its script was not loaded.";
      state.textContent = "Reload this dashboard with ?mock=1 to enable the development feed.";
      return;
    }
    document.getElementById("dashboardFeedDescription").textContent =
      "Development mock mode: simulated events are not persisted and are not live model decisions.";
    status.textContent = "Mock feed active — synthetic events only.";
    state.textContent = "Waiting for simulated predictions; no records will be written.";
    showMetrics({
      total_predictions: 0,
      flagged_share: 0,
      tier_counts: mockCounts
    });
    window.addEventListener("fraud-monitor:prediction", event => {
      handlePrediction(event.detail, true);
    });
    return;
  }

  async function loadInitial() {
    try {
      const [summary, predictions] = await Promise.all([
        api("/api/dashboard/summary"),
        api("/api/predictions?page=1&page_size=50")
      ]);
      showMetrics(summary);
      rows.replaceChildren();
      predictions.items.forEach(item => addPrediction({
        id: item.id,
        transaction_id: item.transaction_id,
        source: item.source,
        risk_tier: item.risk_tier,
        fraud_probability: item.fraud_probability,
        model_version: item.model_version,
        decision_written_at: item.decision_written_at
      }));
      state.textContent = `${predictions.total} predictions available.`;
    } catch (error) {
      state.textContent = error.message;
    }
  }

  function connect() {
    const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(`${scheme}//${window.location.host}/ws/predictions`);
    status.textContent = "Connecting to live feed…";
    socket.addEventListener("open", () => {
      reconnectDelay = 1000;
      status.textContent = "Live feed connected.";
    });
    socket.addEventListener("message", event => {
      try {
        const message = JSON.parse(event.data);
        handlePrediction(message);
      } catch {
        status.textContent = "A live-feed message could not be read.";
      }
    });
    socket.addEventListener("close", event => {
      if (event.code === 1008) {
        status.textContent = "Live feed access denied. Sign in with an analyst or admin account.";
        return;
      }
      status.textContent = "Live feed disconnected; reconnecting…";
      window.setTimeout(connect, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 2, 30000);
    });
    socket.addEventListener("error", () => {
      status.textContent = "Live feed connection error; reconnecting…";
    });
  }

  await loadInitial();
  connect();
}

function initializePredictions() {
  const form = document.getElementById("predictionFilters");
  const body = document.getElementById("predictionRows");
  const state = document.getElementById("predictionState");
  const info = document.getElementById("predictionPageInfo");
  const pageSize = document.getElementById("predictionPageSize");
  let page = 1;
  let pages = 1;
  const filters = readFormQuery(form, ["date_from", "date_to"]);
  page = Number(filters.get("page") || 1);
  pageSize.value = filters.get("page_size") || "20";

  async function load() {
    const params = formParams(form, ["date_from", "date_to"]);
    params.set("page", String(page));
    params.set("page_size", pageSize.value);
    const url = `/api/predictions?${params}`;
    history.replaceState(null, "", `/analyst/predictions?${params}`);
    state.textContent = "Loading predictions…";
    try {
      const result = await api(url);
      body.replaceChildren();
      for (const item of result.items) {
        const row = document.createElement("tr");
        const linkCell = appendCell(row, "");
        const link = document.createElement("a");
        link.href = `/analyst/review/${encodeURIComponent(item.id)}`;
        link.textContent = item.transaction_id;
        linkCell.appendChild(link);
        appendCell(row, item.type);
        appendCell(row, Number(item.amount).toFixed(2));
        appendCell(row, item.risk_tier, `status status-${item.risk_tier.toLowerCase().replace("_", "-")}`);
        appendCell(row, `Model score ${Number(item.fraud_probability).toFixed(4)}`);
        appendCell(row, item.source);
        appendCell(row, item.review_status);
        appendCell(row, formatTime(item.decision_written_at));
        body.appendChild(row);
      }
      if (!result.items.length) {
        const row = document.createElement("tr");
        appendCell(row, "No predictions match these filters.", "empty").colSpan = 8;
        body.appendChild(row);
      }
      pages = Math.max(1, result.pages || Math.ceil(result.total / result.page_size));
      info.textContent = `Page ${result.page} of ${pages} · ${result.total} results`;
      document.getElementById("predictionFirst").disabled = page <= 1;
      document.getElementById("predictionPrevious").disabled = page <= 1;
      document.getElementById("predictionNext").disabled = page >= pages;
      document.getElementById("predictionLast").disabled = page >= pages;
      state.textContent = "";
    } catch (error) {
      state.textContent = error.message;
      if (error.status === 401) window.location.assign("/login");
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    page = 1;
    load();
  });
  document.getElementById("predictionFirst").addEventListener("click", () => {
    page = 1;
    load();
  });
  pageSize.addEventListener("change", () => { page = 1; load(); });
  document.getElementById("predictionPrevious").addEventListener("click", () => {
    page = Math.max(1, page - 1);
    load();
  });
  document.getElementById("predictionNext").addEventListener("click", () => {
    page += 1;
    load();
  });
  document.getElementById("predictionLast").addEventListener("click", () => {
    page = pages;
    load();
  });
  load();
}

function initializeReviewQueue() {
  const form = document.getElementById("reviewFilters");
  const body = document.getElementById("reviewQueueRows");
  const state = document.getElementById("reviewQueueState");
  const info = document.getElementById("reviewQueuePageInfo");
  let page = 1;

  async function load() {
    const params = formParams(form, ["date_from", "date_to"]);
    params.set("page", String(page));
    params.set("page_size", "25");
    state.textContent = "Loading review queue…";
    try {
      const result = await api(`/api/reviews?${params}`);
      body.replaceChildren();
      for (const item of result.items) {
        const row = document.createElement("tr");
        appendCell(row, item.transaction_id);
        appendCell(row, Number(item.amount).toFixed(2));
        appendCell(row, item.risk_tier);
        appendCell(row, Number(item.fraud_probability).toFixed(4));
        appendCell(row, item.review_status);
        appendCell(row, formatTime(item.decision_written_at));
        const action = appendCell(row, "");
        const link = document.createElement("a");
        link.href = `/analyst/review/${encodeURIComponent(item.prediction_id)}`;
        link.textContent = "Review";
        action.appendChild(link);
        body.appendChild(row);
      }
      if (!result.items.length) {
        const row = document.createElement("tr");
        appendCell(row, "No predictions need review for these filters.", "empty").colSpan = 7;
        body.appendChild(row);
      }
      const pages = Math.max(1, Math.ceil(result.total / result.page_size));
      info.textContent = `Page ${page} of ${pages} · ${result.total} results`;
      document.getElementById("reviewPrevious").disabled = page <= 1;
      document.getElementById("reviewNext").disabled = page >= pages;
      state.textContent = "";
    } catch (error) {
      state.textContent = error.message;
      if (error.status === 401) window.location.assign("/login");
    }
  }
  form.addEventListener("submit", event => { event.preventDefault(); page = 1; load(); });
  document.getElementById("reviewPrevious").addEventListener("click", () => {
    page = Math.max(1, page - 1);
    load();
  });
  document.getElementById("reviewNext").addEventListener("click", () => { page += 1; load(); });
  load();
}

async function initializeReviewDetail(root) {
  const id = root.dataset.predictionId;
  const details = document.getElementById("reviewDetails");
  const historyList = document.getElementById("reviewHistory");
  const notesList = document.getElementById("reviewNotes");
  const quickAdd = document.getElementById("watchlistQuickAdd");
  const confirmPanel = document.getElementById("decisionConfirm");
  let pendingDecision = "";

  function addDetail(label, value) {
    const term = document.createElement("dt");
    term.textContent = label;
    const description = document.createElement("dd");
    description.textContent = value == null ? "—" : String(value);
    details.append(term, description);
  }

  async function load() {
    try {
      const data = await api(`/api/reviews/${encodeURIComponent(id)}`);
      details.replaceChildren();
      const transaction = data.transaction;
      const prediction = data.prediction;
      const confirmFraudButton = root.querySelector(
        '[data-review-decision="CONFIRMED_FRAUD"]'
      );
      const falsePositiveButton = root.querySelector(
        '[data-review-decision="FALSE_POSITIVE"]'
      );

      const isApprove = prediction.risk_tier === "APPROVE";

      confirmFraudButton.hidden = false;
      falsePositiveButton.hidden = isApprove;
      addDetail("Transaction ID", transaction.transaction_id);
      addDetail("Type", transaction.type);
      addDetail("Amount", transaction.amount);
      addDetail("Origin account", transaction.name_orig);
      addDetail("Destination account", transaction.name_dest);
      addDetail("Risk tier", prediction.risk_tier);
      addDetail("Model score", Number(prediction.fraud_probability).toFixed(4));
      addDetail("Review threshold", prediction.threshold_review);
      addDetail("High-risk threshold", prediction.threshold_high_risk);
      addDetail("Model version", prediction.model_version);
      addDetail("Review status", data.review_status);
      const account = transaction.name_orig || transaction.name_dest || "";

      const reason =
        `Flagged transaction ${transaction.transaction_id} (${transaction.type}). ` +
        `Risk tier: ${prediction.risk_tier}. ` +
        `Model score: ${(Number(prediction.fraud_probability) * 100).toFixed(1)}%.`;

      const params = new URLSearchParams({
        account,
        reason
      });

      quickAdd.href = `/watchlist?${params.toString()}`;
      historyList.replaceChildren();
      for (const entry of data.audit_history) {
        const item = document.createElement("li");
        item.textContent = `${entry.review_status} by ${entry.actor_email} · ${formatTime(entry.created_at)}`;
        historyList.appendChild(item);
      }
      if (!data.audit_history.length) {
        const item = document.createElement("li");
        item.textContent = "No review decisions recorded.";
        historyList.appendChild(item);
      }
      const notes = await api(`/api/reviews/${encodeURIComponent(id)}/notes`);
      notesList.replaceChildren();
      for (const note of notes.items) {
        const item = document.createElement("li");
        item.textContent = `${note.body} · ${formatTime(note.created_at)}`;
        notesList.appendChild(item);
      }
      if (!notes.items.length) {
        const item = document.createElement("li");
        item.textContent = "No investigation notes yet.";
        notesList.appendChild(item);
      }
    } catch (error) {
      showMessage(error.message);
      if (error.status === 401) window.location.assign("/login");
    }
  }

  root.querySelectorAll("[data-review-decision]").forEach(button => {
    button.addEventListener("click", () => {
      pendingDecision = button.dataset.reviewDecision;
      document.getElementById("decisionPrompt").textContent =
        `Confirm recording ${pendingDecision.replace("_", " ")} for this prediction?`;
      confirmPanel.hidden = false;
      document.getElementById("confirmDecision").focus();
    });
  });
  document.getElementById("cancelDecision").addEventListener("click", () => {
    pendingDecision = "";
    confirmPanel.hidden = true;
  });
  document.getElementById("confirmDecision").addEventListener("click", async event => {
    event.currentTarget.disabled = true;
    try {
      await api(`/api/reviews/${encodeURIComponent(id)}/decision`, {
        method: "POST",
        body: JSON.stringify({ review_status: pendingDecision })
      });
      confirmPanel.hidden = true;
      showMessage("Decision recorded in the audit history.", "success");
      await load();
    } catch (error) {
      showMessage(error.message);
    } finally {
      event.currentTarget.disabled = false;
    }
  });
  document.getElementById("reviewNoteForm").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.currentTarget;
    const body = new FormData(form).get("body").trim();

    if (!body) return;

    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;

    try {
      const savedNote = await api(`/api/reviews/${encodeURIComponent(id)}/notes`, {
        method: "POST",
        body: JSON.stringify({ body })
      });

      // Remove the empty-state message, if present.
      const emptyMessage = notesList.querySelector(".empty-notes");
      if (emptyMessage) emptyMessage.remove();

      // Add the server-confirmed note to the page immediately.
      const item = document.createElement("li");
      item.textContent =
        `${savedNote.body} · ${formatTime(savedNote.created_at)}`;

      notesList.appendChild(item);
      form.reset();

      showMessage("Investigation note added.", "success");
    } catch (error) {
      showMessage(error.message);
    } finally {
      submitButton.disabled = false;
    }
  });
  await load();
}


async function initializeUpload() {
  const form = document.getElementById("batchUploadForm");
  const fileInput = document.getElementById("batchFile");
  const state = document.getElementById("uploadState");
  const summary = document.getElementById("uploadSummary");
  const rejected = document.getElementById("rejectedRows");
  const button = document.getElementById("batchUploadButton");

  if (!form || !fileInput || !state || !summary || !rejected || !button) {
    return;
  }

  const required = [
    "step", "type", "amount", "nameOrig",
    "oldbalanceOrg", "newbalanceOrig", "nameDest",
    "oldbalanceDest", "newbalanceDest"
  ];

  form.addEventListener("submit", async event => {
    event.preventDefault();

    summary.replaceChildren();
    rejected.replaceChildren();

    const file = fileInput.files[0];

    if (!file) {
      state.textContent = "Please select a CSV file.";
      return;
    }

    if (!file.name.toLowerCase().endsWith(".csv")) {
      state.textContent = "Only CSV files are accepted.";
      return;
    }

    if (file.size === 0) {
      state.textContent = "The selected file is empty.";
      return;
    }

    if (file.size > 25 * 1024 * 1024) {
      state.textContent = "The file exceeds the 25 MB limit.";
      return;
    }

    button.disabled = true;
    button.textContent = "Uploading and scoring…";

    try {
      const headerLine = (await file.slice(0, 8192).text())
        .split(/\r?\n/, 1)[0]
        .replace(/^\uFEFF/, "");

      const headers = headerLine.split(",").map(value =>
        value.trim().replace(/^"|"$/g, "")
      );

      const missing = required.filter(column => !headers.includes(column));
      const unexpected = headers.filter(column => !required.includes(column));

      if (
        headers.includes("isFraud") ||
        headers.includes("isFlaggedFraud")
      ) {
        throw new Error("Fraud label columns are not accepted.");
      }

      if (missing.length || unexpected.length || headers.length !== required.length) {
        throw new Error(
          `Invalid PaySim CSV headers. Missing: ${missing.join(", ") || "none"}. ` +
          `Unexpected: ${unexpected.join(", ") || "none"}.`
        );
      }

      state.textContent = "Uploading CSV and generating predictions…";

      const formData = new FormData();
      formData.append("file", file);

      const result = await api("/api/batch-uploads", {
        method: "POST",
        body: formData
      });


      const metrics = [
        ["Total transactions", result.total_rows],
        ["Scored", result.scored_rows],
        ["Skipped", result.skipped_rows],
        ["Rejected", result.rejected_rows],
        ["Model version", result.model_version],
        ["Feature schema", result.feature_schema_version]
      ];

      for (const [label, value] of metrics) {
        if (value === undefined || value === null) continue;

        const card = document.createElement("div");
        card.className = "metric";

        const title = document.createElement("span");
        title.textContent = label;

        const number = document.createElement("strong");
        number.textContent = String(value);

        card.append(title, number);
        summary.appendChild(card);
      }

      const tierCounts = result.risk_tier_counts || {};

      for (const tier of ["APPROVE", "REVIEW", "HIGH_RISK"]) {
        const card = document.createElement("div");
        card.className = "metric";

        const title = document.createElement("span");
        title.textContent = `${tier} predictions`;

        const number = document.createElement("strong");
        number.textContent = String(tierCounts[tier] ?? 0);

        card.append(title, number);
        summary.appendChild(card);
      }
      state.textContent =
        `Batch processing completed. ${result.scored_rows} transactions scored.`;
      showMessage("CSV batch upload completed successfully.", "success");

      if (result.rejected?.length) {
        for (const item of result.rejected) {
          const row = document.createElement("tr");
          appendCell(row, item.row);
          appendCell(row, item.error);
          rejected.appendChild(row);
        }
      } else {
        const row = document.createElement("tr");
        const cell = appendCell(row, "No rejected rows.");
        cell.colSpan = 2;
        cell.className = "empty";
        rejected.appendChild(row);
      }


      if (result.rejected?.length) {
        for (const item of result.rejected) {
          const row = document.createElement("tr");
          appendCell(row, item.row);
          appendCell(row, item.error);
          rejected.appendChild(row);
        }
      } else {
        const row = document.createElement("tr");
        const cell = appendCell(row, "No rejected rows.");
        cell.colSpan = 2;
        rejected.appendChild(row);
      }

      state.textContent =
        `Batch processing completed. ${result.scored_rows} transactions scored.`;
      showMessage("CSV batch upload completed successfully.", "success");

    } catch (error) {
      state.textContent = error.message || "CSV upload failed.";

      const row = document.createElement("tr");
      const cell = appendCell(row, "Upload failed. Check the error message above.");
      cell.colSpan = 2;
      rejected.appendChild(row);

    } finally {
      button.disabled = false;
      button.textContent = "Upload and score";
    }
  });
}


function addTableRows(target, entries, emptyMessage) {
  target.replaceChildren();
  if (!entries.length) {
    const row = document.createElement("tr");
    const cell = appendCell(row, emptyMessage, "empty");
    cell.colSpan = 2;
    target.appendChild(row);
    return;
  }
  for (const [name, value] of entries) {
    const row = document.createElement("tr");
    appendCell(row, name);
    appendCell(row, value);
    target.appendChild(row);
  }
}

function renderBars(target, counts) {
  target.replaceChildren();
  const entries = Object.entries(counts);
  if (!entries.length) return;
  const maximum = Math.max(1, ...entries.map(([, value]) => Number(value)));
  const rowHeight = 38;
  const width = 640;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "chart-svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${entries.length * rowHeight}`);
  for (const [index, [label, value]] of entries.entries()) {
    const y = index * rowHeight;
    const title = document.createElementNS("http://www.w3.org/2000/svg", "text");
    title.setAttribute("x", "0");
    title.setAttribute("y", String(y + 22));
    title.textContent = label;
    const bar = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    bar.setAttribute("x", "150");
    bar.setAttribute("y", String(y + 7));
    bar.setAttribute("width", String((Number(value) / maximum) * 420));
    bar.setAttribute("height", "22");
    bar.setAttribute("rx", "4");
    bar.setAttribute("fill", "#2764ae");
    const count = document.createElementNS("http://www.w3.org/2000/svg", "text");
    count.setAttribute("x", String(160 + (Number(value) / maximum) * 420));
    count.setAttribute("y", String(y + 22));
    count.textContent = String(value);
    svg.append(title, bar, count);
  }
  target.appendChild(svg);
}

function initializeReports() {
  const form = document.getElementById("reportFilters");
  const params = readFormQuery(form, ["date_from", "date_to"]);
  const state = document.getElementById("reportState");
  const csv = document.getElementById("csvDownload");
  const xlsx = document.getElementById("xlsxDownload");
  const print = document.getElementById("printReport");

  async function load() {
    const filters = formParams(form, ["date_from", "date_to"]);
    const query = filters.toString();
    const suffix = query ? `?${query}` : "";
    csv.href = `/api/exports/predictions.csv${suffix}`;
    xlsx.href = `/api/exports/predictions.xlsx${suffix}`;
    state.textContent = "Loading report…";
    try {
      const data = await api(`/api/reports/summary${suffix}`);
      const metrics = document.getElementById("reportMetrics");
      metrics.replaceChildren(
        createMetric("Predictions", data.total_predictions),
        createMetric("Model flagged share", `${(data.flagged_share * 100).toFixed(2)}%`)
      );
      addTableRows(
        document.getElementById("tierTable"),
        Object.entries(data.tier_counts || {}),
        "No predictions in this range."
      );
      renderBars(document.getElementById("tierChart"), data.tier_counts || {});
      const trend = data.trend || [];
      renderBars(
        document.getElementById("trendChart"),
        Object.fromEntries(
          trend.slice(-48).map(item => [formatTime(item.hour), item.total])
        )
      );
      const trendTable = document.getElementById("trendTable");
      trendTable.replaceChildren();
      if (!trend.length) {
        const row = document.createElement("tr");
        const cell = appendCell(row, "No trend data in this range.", "empty");
        cell.colSpan = 5;
        trendTable.appendChild(row);
      } else {
        for (const item of trend) {
          const row = document.createElement("tr");
          appendCell(row, formatTime(item.hour));
          appendCell(row, item.total);
          appendCell(row, item.APPROVE);
          appendCell(row, item.REVIEW);
          appendCell(row, item.HIGH_RISK);
          trendTable.appendChild(row);
        }
      }
      addTableRows(
        document.getElementById("sourceTable"),
        Object.entries(data.source_counts || {}),
        "No source records in this range."
      );
      addTableRows(
        document.getElementById("reviewStatusTable"),
        Object.entries(data.review_status_counts || {}),
        "No review records in this range."
      );
      const latency = data.latency || {};
      document.getElementById("latencySummary").textContent =
        `Replay rows: ${latency.count || 0}; end-to-end median / p95 / max (ms): ` +
        `${latency.end_to_end_latency_ms?.median ?? "—"} / ${latency.end_to_end_latency_ms?.p95 ?? "—"} / ${latency.end_to_end_latency_ms?.max ?? "—"}; ` +
        `inference median / p95 (ms): ${latency.inference_ms?.median ?? "—"} / ${latency.inference_ms?.p95 ?? "—"}.`;
      document.getElementById("latencyNote").textContent = latency.note || "";
      const model = data.model_snapshot;
      document.getElementById("modelSnapshot").textContent = model
        ? `${model.version} · ${model.algorithm} · thresholds ${model.threshold_review} / ${model.threshold_high_risk} · ${JSON.stringify(model.metrics || {})}`
        : "No model is registered.";
      state.textContent = data.data_origin_note || "";
    } catch (error) {
      state.textContent = error.message;
    }
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    load();
  });
  print.addEventListener("click", () => window.print());
  if (params.size) load();
  else load();
}

async function initializeModels() {
  const state = document.getElementById("modelsState");
  const body = document.getElementById("modelRows");
  const detail = document.getElementById("modelDetail");
  const metrics = document.getElementById("modelMetrics");
  const metadata = document.getElementById("modelMetadata");
  const counts = document.getElementById("modelCounts");
  try {
    const result = await api("/api/models");
    body.replaceChildren();
    for (const model of result.items) {
      const row = document.createElement("tr");
      const versionCell = appendCell(row, "");
      const link = document.createElement("button");
      link.type = "button";
      link.className = "link-button";
      link.textContent = model.version;
      link.addEventListener("click", async () => {
        try {
          const value = await api(`/api/models/${encodeURIComponent(model.version)}`);
          detail.textContent =
            `${value.version} · ${value.algorithm} · feature schema ${value.feature_schema_version} · ` +
            `thresholds ${value.threshold_review} / ${value.threshold_high_risk}`;
          addTableRows(metadata, [
            ["Hyperparameters", JSON.stringify(value.hyperparameters || {})],
            ["Library versions", JSON.stringify(value.library_versions || {})],
            ["Artifact path", value.artifact_path || "—"]
          ], "No model metadata.");
          metrics.replaceChildren();
          const validation = value.metrics?.validation || {};
          const test = value.metrics?.test || {};
          const metricNames = [...new Set([
            ...Object.keys(validation),
            ...Object.keys(test)
          ])].sort();
          for (const name of metricNames) {
            const row = document.createElement("tr");
            appendCell(row, name);
            appendCell(row, validation[name] == null ? "—" : JSON.stringify(validation[name]));
            appendCell(row, test[name] == null ? "—" : JSON.stringify(test[name]));
            metrics.appendChild(row);
          }
          addTableRows(
            counts,
            Object.entries(value.prediction_counts || {}),
            "No predictions recorded for this model."
          );
        } catch (error) {
          showMessage(error.message);
        }
      });
      versionCell.appendChild(link);
      appendCell(row, model.algorithm);
      appendCell(row, model.feature_schema_version);
      appendCell(row, model.threshold_review);
      appendCell(row, model.threshold_high_risk);
      appendCell(row, formatTime(model.created_at));
      body.appendChild(row);
    }
    state.textContent = result.items.length
      ? `${result.total} model version(s). Select a version to inspect metrics and metadata.`
      : "No models are registered.";
  } catch (error) {
    state.textContent = error.message;
  }
  try {
    const result = await api("/api/etl-runs?page=1&page_size=50");
    const etlRows = document.getElementById("etlRows");
    etlRows.replaceChildren();
    for (const item of result.items) {
      const row = document.createElement("tr");
      appendCell(row, item.kind);
      appendCell(row, item.status);
      appendCell(row, formatTime(item.started_at));
      appendCell(row, formatTime(item.finished_at));
      appendCell(row, JSON.stringify(item.details));
      etlRows.appendChild(row);
    }
    document.getElementById("etlState").textContent = result.items.length
      ? `${result.total} ETL run(s).`
      : "No ETL runs are recorded.";
  } catch (error) {
    document.getElementById("etlState").textContent = error.message;
  }
}

function initializeNotes() {
  const createForm = document.getElementById("noteCreateForm");
  const filterForm = document.getElementById("noteFilters");
  const body = document.getElementById("noteRows");
  const state = document.getElementById("notesState");
  const dialog = document.getElementById("noteEditDialog");
  const editForm = document.getElementById("noteEditForm");
  let page = 1;
  let pages = 1;
  let editingId = null;
  const pageSize = 20;

  async function load() {
    const params = formParams(filterForm);
    params.set("page", String(page));
    params.set("page_size", String(pageSize));
    state.textContent = "Loading notes…";
    try {
      const result = await api(`/api/notes?${params}`);
      body.replaceChildren();
      for (const note of result.items) {
        const row = document.createElement("tr");
        appendCell(row, note.transaction_id);
        appendCell(row, note.body);
        if (document.body.dataset.role === "admin") appendCell(row, note.author_email);
        appendCell(row, formatTime(note.updated_at));
        const actions = appendCell(row, "");
        const edit = document.createElement("button");
        edit.type = "button";
        edit.textContent = "Edit";
        edit.addEventListener("click", () => {
          editingId = note.id;
          editForm.elements.namedItem("body").value = note.body;
          dialog.showModal();
        });
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "danger";
        remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          try {
            await api(`/api/notes/${encodeURIComponent(note.id)}`, { method: "DELETE" });
            await load();
          } catch (error) {
            showMessage(error.message);
          }
        });
        actions.append(edit, remove);
        body.appendChild(row);
      }
      if (!result.items.length) {
        const row = document.createElement("tr");
        const cell = appendCell(row, "No notes found.", "empty");
        cell.colSpan = document.body.dataset.role === "admin" ? 5 : 4;
        body.appendChild(row);
      }
      pages = result.pages;
      document.getElementById("notePageInfo").textContent = `Page ${page} of ${pages} · ${result.total} notes`;
      document.getElementById("notePrevious").disabled = page <= 1;
      document.getElementById("noteNext").disabled = page >= pages;
      state.textContent = "";
    } catch (error) {
      state.textContent = error.message;
    }
  }

  createForm.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(createForm));
    try {
      await api("/api/notes", { method: "POST", body: JSON.stringify(data) });
      createForm.reset();
      showMessage("Note saved.", "success");
      page = 1;
      await load();
    } catch (error) {
      showMessage(error.message);
    }
  });
  filterForm.addEventListener("submit", event => { event.preventDefault(); page = 1; load(); });
  document.getElementById("notePrevious").addEventListener("click", () => { page = Math.max(1, page - 1); load(); });
  document.getElementById("noteNext").addEventListener("click", () => { page = Math.min(pages, page + 1); load(); });
  document.getElementById("cancelNoteEdit").addEventListener("click", () => dialog.close());
  editForm.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      await api(`/api/notes/${encodeURIComponent(editingId)}`, {
        method: "PATCH",
        body: JSON.stringify({ body: editForm.elements.namedItem("body").value })
      });
      dialog.close();
      await load();
      showMessage("Note updated.", "success");
    } catch (error) {
      showMessage(error.message);
    }
  });
  load();
}

function initializeWatchlist() {
  const createForm = document.getElementById("watchlistCreateForm");
  const filterForm = document.getElementById("watchlistFilters");
  const body = document.getElementById("watchlistRows");
  const state = document.getElementById("watchlistState");
  const dialog = document.getElementById("watchlistEditDialog");
  const editForm = document.getElementById("watchlistEditForm");
  const accountPrefill = new URLSearchParams(window.location.search).get("account");
  if (accountPrefill) createForm.elements.namedItem("account").value = accountPrefill;
  let page = 1;
  let pages = 1;

  async function load() {
    const params = formParams(filterForm);
    params.set("page", String(page));
    params.set("page_size", "20");
    state.textContent = "Loading watchlist…";
    try {
      const result = await api(`/api/watchlist?${params}`);
      body.replaceChildren();
      for (const entry of result.items) {
        const row = document.createElement("tr");
        appendCell(row, entry.account);
        appendCell(row, entry.status);
        appendCell(row, entry.reason || "—");
        appendCell(row, entry.added_by_email);
        appendCell(row, formatTime(entry.created_at));
        const actions = appendCell(row, "");
        const edit = document.createElement("button");
        edit.type = "button";
        edit.textContent = "Edit";
        edit.addEventListener("click", () => {
          editForm.dataset.entryId = entry.id;
          editForm.elements.namedItem("account").value = entry.account;
          editForm.elements.namedItem("status").value = entry.status;
          editForm.elements.namedItem("reason").value = entry.reason || "";
          dialog.showModal();
        });
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "danger";
        remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          try {
            await api(`/api/watchlist/${encodeURIComponent(entry.id)}`, { method: "DELETE" });
            await load();
          } catch (error) {
            showMessage(error.message);
          }
        });
        actions.append(edit, remove);
        body.appendChild(row);
      }
      if (!result.items.length) {
        const row = document.createElement("tr");
        appendCell(row, "No watchlist entries match these filters.", "empty").colSpan = 6;
        body.appendChild(row);
      }
      pages = result.pages;
      document.getElementById("watchlistPageInfo").textContent = `Page ${page} of ${pages} · ${result.total} entries`;
      document.getElementById("watchlistPrevious").disabled = page <= 1;
      document.getElementById("watchlistNext").disabled = page >= pages;
      state.textContent = "";
    } catch (error) {
      state.textContent = error.message;
    }
  }

  createForm.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(createForm));
    try {
      await api("/api/watchlist", { method: "POST", body: JSON.stringify(data) });
      createForm.reset();
      showMessage("Account added to the watchlist.", "success");
      page = 1;
      await load();
    } catch (error) {
      showMessage(error.message);
    }
  });
  filterForm.addEventListener("submit", event => { event.preventDefault(); page = 1; load(); });
  document.getElementById("watchlistPrevious").addEventListener("click", () => { page = Math.max(1, page - 1); load(); });
  document.getElementById("watchlistNext").addEventListener("click", () => { page = Math.min(pages, page + 1); load(); });
  document.getElementById("cancelWatchlistEdit").addEventListener("click", () => dialog.close());
  editForm.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(editForm));
    try {
      await api(`/api/watchlist/${encodeURIComponent(editForm.dataset.entryId)}`, {
        method: "PATCH",
        body: JSON.stringify(data)
      });
      dialog.close();
      await load();
      showMessage("Watchlist entry updated.", "success");
    } catch (error) {
      showMessage(error.message);
    }
  });
  load();
}

function initializeCustomer() {
  const form = document.getElementById("customerTransactionForm");
  const rows = document.getElementById("customerRows");
  const state = document.getElementById("customerState");
  const more = document.getElementById("customerMore");
  let offset = 0;
  const limit = 50;

  async function load(append = false) {
    state.textContent = "Loading your transactions…";
    try {
      const data = await api(`/api/transactions/mine?limit=${limit}&offset=${offset}`);
      if (!append) rows.replaceChildren();
      for (const item of data.items) {
        const row = document.createElement("tr");
        appendCell(row, item.transaction_id);
        appendCell(row, item.type);
        appendCell(row, Number(item.amount).toFixed(2));
        appendCell(row, item.name_dest);
        appendCell(row, formatTime(item.created_at));
        appendCell(row, item.scoring_status);
        rows.appendChild(row);
      }
      more.hidden = data.items.length < limit;
      state.textContent = data.items.length ? "" : "No submitted transactions yet.";
    } catch (error) {
      state.textContent = error.message;
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    values.amount = Number(values.amount);
    try {
      await api("/api/transactions", { method: "POST", body: JSON.stringify(values) });
      form.reset();
      offset = 0;
      await load();
      showMessage("Transaction saved as NOT_SCORED.", "success");
    } catch (error) {
      showMessage(error.message);
    }
  });
  more.addEventListener("click", async () => {
    offset += limit;
    await load(true);
  });
  load();
}

function initializeUsers() {
  const createForm = document.getElementById("userCreateForm");
  const filterForm = document.getElementById("userFilters");
  const body = document.getElementById("userRows");
  const state = document.getElementById("usersState");
  const dialog = document.getElementById("userEditDialog");
  const editForm = document.getElementById("userEditForm");
  let page = 1;
  let pages = 1;

  async function load() {
    const params = formParams(filterForm);
    params.set("page", String(page));
    params.set("page_size", "20");
    state.textContent = "Loading users…";
    try {
      const result = await api(`/admin/users?${params}`);
      body.replaceChildren();
      for (const user of result.items) {
        const row = document.createElement("tr");
        appendCell(row, user.email);
        appendCell(row, user.role);
        appendCell(row, user.deleted_at ? "Deleted" : user.is_active ? "Active" : "Inactive");
        appendCell(row, formatTime(user.created_at));
        const actions = appendCell(row, "");
        const edit = document.createElement("button");
        edit.type = "button";
        edit.textContent = "Edit";
        edit.addEventListener("click", () => {
          editForm.dataset.userId = user.id;
          editForm.elements.namedItem("role").value = user.role;
          editForm.elements.namedItem("is_active").value = String(user.is_active);
          editForm.elements.namedItem("password").value = "";
          dialog.showModal();
        });
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "danger";
        remove.textContent = "Delete / deactivate";
        remove.addEventListener("click", async () => {
          try {
            const result = await api(`/admin/users/${encodeURIComponent(user.id)}`, { method: "DELETE" });
            showMessage(result.message, "success");
            await load();
          } catch (error) {
            showMessage(error.message);
          }
        });
        actions.append(edit, remove);
        body.appendChild(row);
      }
      pages = result.pages;
      document.getElementById("userPageInfo").textContent = `Page ${page} of ${pages} · ${result.total} users`;
      document.getElementById("userPrevious").disabled = page <= 1;
      document.getElementById("userNext").disabled = page >= pages;
      state.textContent = result.items.length ? "" : "No users found.";
    } catch (error) {
      state.textContent = error.message;
    }
  }

  createForm.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      await api("/admin/users", {
        method: "POST",
        body: JSON.stringify(Object.fromEntries(new FormData(createForm)))
      });
      createForm.reset();
      await load();
      showMessage("User created.", "success");
    } catch (error) {
      showMessage(error.message);
    }
  });
  filterForm.addEventListener("submit", event => { event.preventDefault(); page = 1; load(); });
  document.getElementById("userPrevious").addEventListener("click", () => { page = Math.max(1, page - 1); load(); });
  document.getElementById("userNext").addEventListener("click", () => { page = Math.min(pages, page + 1); load(); });
  document.getElementById("cancelUserEdit").addEventListener("click", () => dialog.close());
  editForm.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(editForm));
    data.is_active = data.is_active === "true";
    if (!data.password) delete data.password;
    try {
      await api(`/admin/users/${encodeURIComponent(editForm.dataset.userId)}`, {
        method: "PATCH",
        body: JSON.stringify(data)
      });
      dialog.close();
      await load();
      showMessage("User updated.", "success");
    } catch (error) {
      showMessage(error.message);
    }
  });
  load();
}

function initializePage() {
  initializeNavigation();
  initializeAuthForms();
  initializeLogout();
  const root = document.querySelector("[data-page]");
  if (!root) return;
  const page = root.dataset.page;
  if (page === "dashboard") initializeDashboard(root);
  if (page === "predictions") initializePredictions();
  if (page === "review-queue") initializeReviewQueue();
  if (page === "review-detail") initializeReviewDetail(root);
  if (page === "upload") initializeUpload();
  if (page === "reports") initializeReports();
  if (page === "models") initializeModels();
  if (page === "notes") initializeNotes();
  if (page === "watchlist") initializeWatchlist();
  if (page === "customer") initializeCustomer();
  if (page === "users") initializeUsers();
}

initializePage();
