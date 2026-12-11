/* =========================================================
   Job Desk - the job details panel on the Tracker page
   Shows one job's saved description, its interviews and the
   resumes you made for it.
   Uses `jobs` and `loadJobs()` from app.js, and api() from api.js.
   ========================================================= */

const jobDialog = document.getElementById("job-dialog");
let dialogJobId = null; // which job the panel is showing

// "2026-12-15T10:00" -> "Mon 15 Dec 2026, 10:00"
function friendlyDateTime(isoText) {
  const d = new Date(isoText);
  return d.toLocaleDateString("en-GB", {
    weekday: "short", day: "numeric", month: "short", year: "numeric",
  }) + ", " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

function makeEl(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}


// ---------- Open / close ----------

async function openJobDetails(jobId) {
  const job = jobs.find(function (j) { return j.id === jobId; });
  if (!job) return;
  dialogJobId = jobId;

  document.getElementById("dialog-company").textContent = job.company;
  document.getElementById("dialog-role").textContent = job.role;
  document.getElementById("dialog-description").value = job.description || "";
  document.getElementById("dialog-description-saved").hidden = true;
  document.getElementById("dialog-tailor-link").href = "/resume?job=" + job.id;
  document.getElementById("dialog-cover-link").href = "/resume?kind=cover&job=" + job.id;
  document.getElementById("dialog-apply-link").href = "/apply?job=" + job.id;
  document.getElementById("interview-form").reset();

  jobDialog.showModal(); // built-in: shows the dialog above the page
  await Promise.all([loadDialogInterviews(), loadDialogResumes()]);
}

document.getElementById("dialog-close").addEventListener("click", function () {
  jobDialog.close();
});

// When the panel closes, refresh the table (statuses may have changed)
jobDialog.addEventListener("close", function () {
  loadJobs();
});


// ---------- Description ----------

document.getElementById("dialog-save-description").addEventListener("click", async function () {
  try {
    await api("PUT", "/api/jobs/" + dialogJobId + "/description", {
      description: document.getElementById("dialog-description").value,
    });
    document.getElementById("dialog-description-saved").hidden = false;
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Interviews ----------

async function loadDialogInterviews() {
  const list = document.getElementById("dialog-interviews");
  list.innerHTML = "";
  const interviews = await api("GET", "/api/interviews?jobId=" + dialogJobId);

  if (interviews.length === 0) {
    list.appendChild(makeEl("li", "muted-item", "No interviews yet."));
    return;
  }

  interviews.forEach(function (interview) {
    const item = makeEl("li");
    const info = makeEl("div");
    info.appendChild(makeEl("strong", "", friendlyDateTime(interview.startsAt)));
    const details = [interview.kind, interview.interviewer, interview.location]
      .filter(Boolean).join(" · ");
    if (details) info.appendChild(makeEl("div", "item-detail", details));
    if (interview.notes) info.appendChild(makeEl("div", "item-detail", interview.notes));
    item.appendChild(info);

    const actions = makeEl("div", "item-actions");
    // The .ics file opens in Calendar and adds the event with reminders
    const calendar = makeEl("a", "btn btn-small", "Add to calendar");
    calendar.href = "/api/interviews/" + interview.id + ".ics";
    actions.appendChild(calendar);

    const remove = makeEl("button", "btn btn-small btn-danger", "Delete");
    remove.type = "button";
    remove.addEventListener("click", async function () {
      if (!confirm("Delete this interview?")) return;
      await api("DELETE", "/api/interviews/" + interview.id);
      loadDialogInterviews();
    });
    actions.appendChild(remove);
    item.appendChild(actions);
    list.appendChild(item);
  });
}

document.getElementById("interview-form").addEventListener("submit", async function (event) {
  event.preventDefault();
  try {
    await api("POST", "/api/interviews", {
      jobId: dialogJobId,
      startsAt: document.getElementById("interview-start").value,
      durationMinutes: document.getElementById("interview-duration").value,
      kind: document.getElementById("interview-kind").value,
      interviewer: document.getElementById("interview-interviewer").value,
      location: document.getElementById("interview-location").value,
      notes: document.getElementById("interview-notes").value,
    });
    event.target.reset();
    event.target.closest("details").open = false;
    loadDialogInterviews();
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Resumes ----------

async function loadDialogResumes() {
  const list = document.getElementById("dialog-resumes");
  list.innerHTML = "";
  const results = await Promise.all([
    api("GET", "/api/resumes?jobId=" + dialogJobId),
    api("GET", "/api/cover-letters?jobId=" + dialogJobId),
  ]);
  const items = results[0].map(function (r) { return { doc: r, url: "/resume/view/", label: "Resume" }; })
    .concat(results[1].map(function (c) { return { doc: c, url: "/cover-letter/view/", label: "Cover letter" }; }));

  if (items.length === 0) {
    list.appendChild(makeEl("li", "muted-item", "None yet."));
    return;
  }
  items.forEach(function (entry) {
    const item = makeEl("li");
    const link = makeEl("a", "", entry.doc.title);
    link.href = entry.url + entry.doc.id;
    item.appendChild(link);
    item.appendChild(makeEl("span", "item-detail",
      entry.label + " · " + entry.doc.createdAt.slice(0, 10)));
    list.appendChild(item);
  });
}


// ---------- "Next interview" under the headline ----------

async function showNextInterview() {
  try {
    const upcoming = await api("GET", "/api/interviews?upcoming=1");
    if (upcoming.length === 0) return;
    const next = upcoming[0];
    heroSummary.textContent += " · Next interview: " + next.company + ", " +
      friendlyDateTime(next.startsAt);
  } catch (error) {
    // not important enough to show an error
  }
}
