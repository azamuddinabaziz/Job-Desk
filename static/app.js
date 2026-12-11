/* =========================================================
   Job Desk - tracker page logic
   Same loop as version 1, but the data now lives in the
   database on the server instead of in the browser:
     1. LOAD jobs from the server   (GET /api/jobs)
     2. SHOW them on the page
     3. CHANGE them                 (POST / PUT / DELETE)
     4. LOAD again and SHOW again
   The api() helper comes from api.js.
   ========================================================= */


// ---------- 1. Grab the HTML elements we need ----------
const form = document.getElementById("job-form");
const formTitle = document.getElementById("form-title");
const submitButton = document.getElementById("submit-button");
const cancelButton = document.getElementById("cancel-button");

const companyInput = document.getElementById("company");
const roleInput = document.getElementById("role");
const linkInput = document.getElementById("link");
const dateInput = document.getElementById("date-applied");
const statusInput = document.getElementById("status");
const notesInput = document.getElementById("notes");
const recruiterInput = document.getElementById("recruiter-email");

const filterButtons = document.querySelectorAll("#filter button");
const formCard = document.getElementById("job-form-card");
const heroSummary = document.getElementById("hero-summary");
const jobList = document.getElementById("job-list");
const jobCount = document.getElementById("job-count");
const emptyMessage = document.getElementById("empty-message");


// ---------- 2. The page's data ("state") ----------
let jobs = [];               // filled from the server by loadJobs()
let editingId = null;        // id of the job being edited, or null when adding
let selectedStatus = "All";  // which filter pill is selected


// ---------- 3. Loading from the server ----------

async function loadJobs() {
  try {
    jobs = await api("GET", "/api/jobs"); // the server already sorts newest first
    renderJobs();
  } catch (error) {
    emptyMessage.textContent = error.message;
    emptyMessage.hidden = false;
  }
}


// ---------- 4. Showing jobs on the page ----------

// Jobs ticked for batch applying (by id)
const selectedIds = new Set();
const BATCH_MAX = 5;

function renderSelectBar() {
  // Forget ticks on jobs that were deleted
  selectedIds.forEach(function (id) {
    if (!jobs.some(function (j) { return j.id === id; })) selectedIds.delete(id);
  });
  document.getElementById("select-bar").hidden = selectedIds.size === 0;
  document.getElementById("select-count").textContent =
    selectedIds.size + " selected" + (selectedIds.size > BATCH_MAX ? " (max " + BATCH_MAX + ")" : "");
  document.getElementById("batch-button").disabled = selectedIds.size > BATCH_MAX;
}

document.getElementById("select-clear").addEventListener("click", function () {
  selectedIds.clear();
  renderJobs();
});

document.getElementById("batch-button").addEventListener("click", function () {
  location.href = "/batch?jobs=" + Array.from(selectedIds).join(",");
});

function renderJobs() {
  jobList.innerHTML = ""; // clear old rows
  renderSelectBar();

  renderSummary();

  // Apply the filter: keep only jobs whose status matches (or all of them)
  const visibleJobs = jobs.filter(function (job) {
    return selectedStatus === "All" || job.status === selectedStatus;
  });

  visibleJobs.forEach(function (job) {
    const row = document.createElement("tr");

    // Tick box for batch applying
    const selectCell = document.createElement("td");
    selectCell.className = "select-col";
    const tick = document.createElement("input");
    tick.type = "checkbox";
    tick.checked = selectedIds.has(job.id);
    tick.title = "Select for batch applying";
    tick.addEventListener("change", function () {
      if (tick.checked) selectedIds.add(job.id); else selectedIds.delete(job.id);
      renderSelectBar();
    });
    selectCell.appendChild(tick);
    row.appendChild(selectCell);

    // Company name (clickable if a job link was given), role underneath
    const companyCell = document.createElement("td");
    const companyName = document.createElement(isSafeLink(job.link) ? "a" : "div");
    companyName.className = "cell-company";
    companyName.textContent = job.company;
    if (isSafeLink(job.link)) {
      companyName.href = job.link;
      companyName.target = "_blank";
      companyName.rel = "noopener noreferrer";
    }
    const roleLine = document.createElement("div");
    roleLine.className = "cell-role";
    roleLine.textContent = job.role;
    companyCell.appendChild(companyName);
    companyCell.appendChild(roleLine);
    row.appendChild(companyCell);

    row.appendChild(makeCell(job.dateApplied || "—"));

    // Status as a colored badge
    const statusCell = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = "badge badge-" + job.status;
    badge.textContent = job.status;
    statusCell.appendChild(badge);
    row.appendChild(statusCell);

    const notesCell = makeCell(job.notes || "");
    notesCell.className = "notes";
    row.appendChild(notesCell);

    // Details + Edit + Delete buttons
    const actionsCell = document.createElement("td");
    actionsCell.className = "actions";

    // Details opens the panel from job-details.js
    const detailsButton = document.createElement("button");
    detailsButton.textContent = "Details";
    detailsButton.className = "btn btn-small";
    detailsButton.addEventListener("click", function () {
      openJobDetails(job.id);
    });
    actionsCell.appendChild(detailsButton);

    const editButton = document.createElement("button");
    editButton.textContent = "Edit";
    editButton.className = "btn btn-small";
    editButton.addEventListener("click", function () {
      startEditing(job.id);
    });

    const deleteButton = document.createElement("button");
    deleteButton.textContent = "Delete";
    deleteButton.className = "btn btn-small btn-danger";
    deleteButton.addEventListener("click", function () {
      deleteJob(job.id);
    });

    actionsCell.appendChild(editButton);
    actionsCell.appendChild(deleteButton);
    row.appendChild(actionsCell);

    jobList.appendChild(row);
  });

  // Count next to "My Jobs", e.g. "(3 of 5)"
  if (selectedStatus === "All") {
    jobCount.textContent = "(" + jobs.length + ")";
  } else {
    jobCount.textContent = "(" + visibleJobs.length + " of " + jobs.length + ")";
  }

  // Empty message
  if (jobs.length === 0) {
    emptyMessage.textContent = "No jobs yet.";
    emptyMessage.hidden = false;
  } else if (visibleJobs.length === 0) {
    emptyMessage.textContent = "No jobs with status \"" + selectedStatus + "\".";
    emptyMessage.hidden = false;
  } else {
    emptyMessage.hidden = true;
  }
}

// The line under the big headline, e.g. "5 jobs · 3 applied · 1 interview"
function renderSummary() {
  if (jobs.length === 0) {
    heroSummary.textContent = "No applications yet.";
    return;
  }
  function count(status) {
    return jobs.filter(function (j) { return j.status === status; }).length;
  }
  function plural(n, word) {
    return n + " " + word + (n === 1 ? "" : "s");
  }
  const parts = [plural(jobs.length, "job")];
  const sent = jobs.length - count("Saved");
  if (sent) parts.push(sent + " applied");
  if (count("Interview")) parts.push(plural(count("Interview"), "interview"));
  if (count("Offer")) parts.push(plural(count("Offer"), "offer"));
  heroSummary.textContent = parts.join(" · ");
  showNextInterview(); // adds "Next interview: …" (from job-details.js)
}

// Helper: a table cell with plain text. textContent (not innerHTML)
// means anything the user typed is shown as text, never run as code.
function makeCell(text) {
  const cell = document.createElement("td");
  cell.textContent = text;
  return cell;
}

// Helper: only normal web links become clickable.
function isSafeLink(link) {
  return typeof link === "string" &&
    (link.startsWith("http://") || link.startsWith("https://"));
}


// ---------- 5. Adding and editing ----------

form.addEventListener("submit", async function (event) {
  event.preventDefault(); // stop the page from reloading

  const jobData = {
    company: companyInput.value.trim(),
    role: roleInput.value.trim(),
    link: linkInput.value.trim(),
    dateApplied: dateInput.value,
    status: statusInput.value,
    notes: notesInput.value.trim(),
    recruiterEmail: recruiterInput.value.trim(),
  };

  submitButton.disabled = true; // prevent double-clicks while saving
  try {
    if (editingId === null) {
      await api("POST", "/api/jobs", jobData);             // ADD
    } else {
      await api("PUT", "/api/jobs/" + editingId, jobData); // EDIT
    }
    resetForm();
    await loadJobs();
  } catch (error) {
    alert(error.message);
  } finally {
    submitButton.disabled = false;
  }
});

function startEditing(id) {
  const job = jobs.find(function (j) {
    return j.id === id;
  });
  if (!job) return;

  editingId = id;
  companyInput.value = job.company;
  roleInput.value = job.role;
  linkInput.value = job.link || "";
  dateInput.value = job.dateApplied || "";
  statusInput.value = job.status;
  notesInput.value = job.notes || "";
  recruiterInput.value = job.recruiterEmail || "";

  formTitle.textContent = "Edit job";
  submitButton.textContent = "Save changes";
  openForm();
}

// The form stays hidden until you click "+ Add job" or "Edit".
function openForm() {
  formCard.hidden = false;
  formCard.scrollIntoView({ behavior: "smooth" });
  companyInput.focus();
}

function resetForm() {
  form.reset();
  editingId = null;
  formTitle.textContent = "Add a job";
  submitButton.textContent = "Add job";
  formCard.hidden = true;
  setTodayAsDefaultDate();
}

cancelButton.addEventListener("click", resetForm);
document.getElementById("add-job-button").addEventListener("click", function () {
  resetForm();
  openForm();
});


// ---------- 6. Deleting ----------

async function deleteJob(id) {
  const job = jobs.find(function (j) {
    return j.id === id;
  });
  if (!job) return;

  if (!confirm("Delete \"" + job.role + "\" at " + job.company + "?")) return;

  try {
    await api("DELETE", "/api/jobs/" + id);
    if (editingId === id) resetForm();
    await loadJobs();
  } catch (error) {
    alert(error.message);
  }
}


// ---------- 7. Filtering ----------

// Clicking a filter pill: remember its status, highlight it, redraw
filterButtons.forEach(function (button) {
  button.addEventListener("click", function () {
    selectedStatus = button.dataset.status; // reads data-status="..."
    filterButtons.forEach(function (b) {
      b.classList.toggle("on", b === button);
    });
    renderJobs();
  });
});


// ---------- 8. One-time move of version 1 data ----------
// Version 1 saved jobs inside the browser (localStorage). The first time
// this page runs, we send those jobs to the server, then remember that
// we did it so they're never imported twice. The old copy is left in
// the browser as a backup.

async function importOldBrowserJobs() {
  if (localStorage.getItem("jobDeskImported") === "yes") return;

  const saved = localStorage.getItem("jobDeskJobs");
  if (!saved) return;

  let oldJobs;
  try {
    oldJobs = JSON.parse(saved);
  } catch (error) {
    return; // unreadable, nothing to import
  }
  if (!Array.isArray(oldJobs) || oldJobs.length === 0) return;

  try {
    const result = await api("POST", "/api/jobs/import", oldJobs);
    localStorage.setItem("jobDeskImported", "yes");
    alert("Moved " + result.imported + " job(s) from version 1 into the new database.");
  } catch (error) {
    console.error("Import failed:", error);
  }
}


// ---------- 9. Start the page ----------

function setTodayAsDefaultDate() {
  const today = new Date();
  const year = today.getFullYear();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");
  dateInput.value = year + "-" + month + "-" + day;
}

async function start() {
  setTodayAsDefaultDate();
  await importOldBrowserJobs();
  await loadJobs();
}

start();
