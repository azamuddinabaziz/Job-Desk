/* =========================================================
   Job Desk logic
   The app follows one simple loop:
     1. LOAD jobs from localStorage
     2. SHOW them on the page
     3. CHANGE them (add / edit / delete)
     4. SAVE them back to localStorage
     5. SHOW them again
   ========================================================= */


// ---------- 1. Grab the HTML elements we need ----------
// document.getElementById finds an element by its id="..." in index.html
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

const filterSelect = document.getElementById("filter");
const jobList = document.getElementById("job-list");
const jobCount = document.getElementById("job-count");
const emptyMessage = document.getElementById("empty-message");


// ---------- 2. The app's data ("state") ----------
// The name we use as the key in localStorage
const STORAGE_KEY = "jobDeskJobs";

// The list (array) of all jobs. Loaded from storage when the page opens.
let jobs = loadJobs();

// When editing, this holds the id of the job being edited.
// When adding a new job, it's null (meaning "nothing").
let editingId = null;


// ---------- 3. Saving and loading ----------

// Read jobs from localStorage.
// localStorage can only store text, so we saved the list as JSON text
// and now turn it back into a real JavaScript array with JSON.parse.
function loadJobs() {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved === null) {
    return []; // nothing saved yet -> start with an empty list
  }
  try {
    return JSON.parse(saved);
  } catch (error) {
    // If the saved text is somehow broken, don't crash; start fresh.
    console.error("Could not read saved jobs:", error);
    return [];
  }
}

// Write the jobs array into localStorage as JSON text.
function saveJobs() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
}


// ---------- 4. Showing jobs on the page ----------

function renderJobs() {
  // Clear out the old rows before drawing new ones
  jobList.innerHTML = "";

  // Apply the filter: keep only jobs whose status matches (or all of them)
  const selectedStatus = filterSelect.value;
  const visibleJobs = jobs.filter(function (job) {
    return selectedStatus === "All" || job.status === selectedStatus;
  });

  // Show newest applications first (sort by date, newest on top)
  visibleJobs.sort(function (a, b) {
    return (b.dateApplied || "").localeCompare(a.dateApplied || "");
  });

  // Create one table row per job
  visibleJobs.forEach(function (job) {
    const row = document.createElement("tr");

    // Company (becomes a clickable link if a job link was given)
    const companyCell = document.createElement("td");
    if (isSafeLink(job.link)) {
      const a = document.createElement("a");
      a.href = job.link;
      a.target = "_blank";          // open in a new tab
      a.rel = "noopener noreferrer"; // security best practice for new tabs
      a.textContent = job.company;
      companyCell.appendChild(a);
    } else {
      companyCell.textContent = job.company;
    }
    row.appendChild(companyCell);

    // Role
    row.appendChild(makeCell(job.role));

    // Date applied (show a dash if empty)
    row.appendChild(makeCell(job.dateApplied || "—"));

    // Status as a colored badge
    const statusCell = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = "badge badge-" + job.status;
    badge.textContent = job.status;
    statusCell.appendChild(badge);
    row.appendChild(statusCell);

    // Notes
    const notesCell = makeCell(job.notes || "");
    notesCell.className = "notes";
    row.appendChild(notesCell);

    // Edit + Delete buttons
    const actionsCell = document.createElement("td");
    actionsCell.className = "actions";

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

    // Finally, add the finished row to the table
    jobList.appendChild(row);
  });

  // Update the count next to "My Jobs", e.g. "(3 of 5)"
  if (selectedStatus === "All") {
    jobCount.textContent = "(" + jobs.length + ")";
  } else {
    jobCount.textContent = "(" + visibleJobs.length + " of " + jobs.length + ")";
  }

  // Show the "empty" message only when there's nothing to display
  if (jobs.length === 0) {
    emptyMessage.textContent = "No jobs yet. Add your first one above!";
    emptyMessage.hidden = false;
  } else if (visibleJobs.length === 0) {
    emptyMessage.textContent = "No jobs with status \"" + selectedStatus + "\".";
    emptyMessage.hidden = false;
  } else {
    emptyMessage.hidden = true;
  }
}

// Helper: make a table cell containing plain text.
// We use textContent (not innerHTML) so anything typed by the user is
// shown as text and never run as code. This is an important safety habit.
function makeCell(text) {
  const cell = document.createElement("td");
  cell.textContent = text;
  return cell;
}

// Helper: only allow normal web links (http/https) to become clickable.
function isSafeLink(link) {
  return typeof link === "string" &&
    (link.startsWith("http://") || link.startsWith("https://"));
}


// ---------- 5. Adding and editing ----------

// This runs when the form is submitted (the Add/Save button is clicked)
form.addEventListener("submit", function (event) {
  // Stop the browser's default behavior of reloading the page
  event.preventDefault();

  // Collect what the user typed. .trim() removes extra spaces at the ends.
  const jobData = {
    company: companyInput.value.trim(),
    role: roleInput.value.trim(),
    link: linkInput.value.trim(),
    dateApplied: dateInput.value,
    status: statusInput.value,
    notes: notesInput.value.trim(),
  };

  if (editingId === null) {
    // ADD: create a new job with a unique id (current time in milliseconds)
    jobData.id = Date.now();
    jobs.push(jobData);
  } else {
    // EDIT: find the job with the matching id and replace its details
    jobs = jobs.map(function (job) {
      if (job.id === editingId) {
        jobData.id = editingId; // keep the same id
        return jobData;
      }
      return job;
    });
  }

  saveJobs();
  resetForm();
  renderJobs();
});

// Fill the form with an existing job's details so the user can change them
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

  // Change the form's labels so it's clear we're editing
  formTitle.textContent = "Edit Job";
  submitButton.textContent = "Save Changes";
  cancelButton.hidden = false;

  // Scroll up to the form and put the cursor in the first box
  form.scrollIntoView({ behavior: "smooth" });
  companyInput.focus();
}

// Clear the form and go back to "Add" mode
function resetForm() {
  form.reset();
  editingId = null;
  formTitle.textContent = "Add a Job";
  submitButton.textContent = "Add Job";
  cancelButton.hidden = true;
  setTodayAsDefaultDate();
}

cancelButton.addEventListener("click", resetForm);


// ---------- 6. Deleting ----------

function deleteJob(id) {
  const job = jobs.find(function (j) {
    return j.id === id;
  });
  if (!job) return;

  // Ask first, so you don't delete something by accident
  const sure = confirm("Delete \"" + job.role + "\" at " + job.company + "?");
  if (!sure) return;

  // Keep every job EXCEPT the one with this id
  jobs = jobs.filter(function (j) {
    return j.id !== id;
  });

  // If you were editing the job you just deleted, clear the form
  if (editingId === id) {
    resetForm();
  }

  saveJobs();
  renderJobs();
}


// ---------- 7. Filtering ----------

// Whenever the filter dropdown changes, redraw the list
filterSelect.addEventListener("change", renderJobs);


// ---------- 8. Start the app ----------

// Pre-fill the date box with today's date (in YYYY-MM-DD format)
function setTodayAsDefaultDate() {
  const today = new Date();
  const year = today.getFullYear();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");
  dateInput.value = year + "-" + month + "-" + day;
}

setTodayAsDefaultDate();
renderJobs();
