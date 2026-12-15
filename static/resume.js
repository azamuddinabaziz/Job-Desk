/* =========================================================
   Job Desk - resume tailor page
   Resume: choose a job -> "Make resume" -> done (free, instant, uses
   your profile's own wording, nothing invented).
   Cover letter (or a reworded resume, if you want):
   1. Choose a job (from your applications, or paste one)
   2. Server builds a strict prompt -> you copy it into Claude
   3. You paste Claude's reply -> server fact-checks every line
   4. You review, untick anything you don't want, and save
   ========================================================= */

const jobSelect = document.getElementById("job-select");
const PASTE = "paste"; // value of the "paste a description" option

let trackerJobs = [];
let lastCheck = null; // result of the last fact-check
// What we're making: "resume" or "cover" (cover letter). Same steps for both.
let kind = new URLSearchParams(location.search).get("kind") === "cover" ? "cover" : "resume";

const STATUS_LABELS = {
  ok: "✓ Passed",
  warning: "⚠ Check",
  error: "✕ Blocked",
};
const SECTION_NAMES = {
  summary: "Summary",
  role: "Experience",
  project: "Projects",
  skill: "Skills",
};

// ---------- Resume | Cover letter switch ----------

const kindButtons = document.querySelectorAll("#kind-switch button");

// Resume mode: "Make resume" is the main button; the copy-paste route
// only shows after "Prefer Claude to reword it?" is clicked.
let rewording = false;

function showKind() {
  kindButtons.forEach(function (b) { b.classList.toggle("on", b.dataset.kind === kind); });
  const autoResume = kind === "resume" && !rewording;
  $("make-resume").hidden = kind !== "resume";
  $("make-prompt").hidden = autoResume;
  $("make-prompt").className = kind === "resume" ? "btn" : "btn btn-primary";
  $("make-prompt").textContent = kind === "cover" ? "Write with Claude" : "Create prompt";
  $("make-cover").hidden = kind !== "cover";
  $("cover-note").hidden = kind !== "cover";
  $("auto-note").hidden = kind !== "resume" || rewording;
  $("matches-box").hidden = kind === "cover";
  $("save-resume").textContent = "Save and preview";
  // Switching starts over from step 1
  $("step-prompt").hidden = $("step-reply").hidden = $("step-review").hidden = true;
}

kindButtons.forEach(function (button) {
  button.addEventListener("click", function () {
    kind = button.dataset.kind;
    rewording = false;
    showKind();
  });
});

$("show-reword").addEventListener("click", function () {
  rewording = true;
  showKind();
});

// One click: make the resume and open it
document.getElementById("make-resume").addEventListener("click", async function () {
  const button = this;
  button.disabled = true;
  $("making-note").hidden = false;
  try {
    const resume = await api("POST", "/api/resumes/auto", jobPayload());
    location.href = "/resume/view/" + resume.id;
  } catch (error) {
    alert(error.message);
    button.disabled = false;
    $("making-note").hidden = true;
  }
});

// Cover letter: free instant draft, then open it
document.getElementById("make-cover").addEventListener("click", async function () {
  const button = this;
  button.disabled = true;
  $("making-note").hidden = false;
  try {
    const letter = await api("POST", "/api/cover-letters/auto", jobPayload());
    location.href = "/cover-letter/view/" + letter.id;
  } catch (error) {
    alert(error.message);
    button.disabled = false;
    $("making-note").hidden = true;
  }
});

function $(id) {
  return document.getElementById(id);
}

function makeEl(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}


// ---------- Step 1: choose the job ----------

async function loadJobsIntoSelect() {
  trackerJobs = await api("GET", "/api/jobs");
  jobSelect.innerHTML = "";

  trackerJobs.forEach(function (job) {
    const option = makeEl("option", "", job.company + " · " + job.role +
      (job.description ? "" : "  (no description saved)"));
    option.value = job.id;
    jobSelect.appendChild(option);
  });
  const pasteOption = makeEl("option", "", "Paste a job description instead…");
  pasteOption.value = PASTE;
  jobSelect.appendChild(pasteOption);

  // Coming from a job's Details panel: /resume?job=12
  const wanted = new URLSearchParams(location.search).get("job");
  if (wanted && trackerJobs.some(function (j) { return String(j.id) === wanted; })) {
    jobSelect.value = wanted;
  } else if (trackerJobs.length === 0) {
    jobSelect.value = PASTE;
  }
  onJobChange();
}

function selectedJob() {
  return trackerJobs.find(function (j) { return String(j.id) === jobSelect.value; });
}

function onJobChange() {
  const pasting = jobSelect.value === PASTE;
  $("paste-fields").hidden = !pasting;
  const job = selectedJob();
  const note = $("job-description-note");
  if (pasting) {
    note.textContent = "";
  } else if (job && job.description) {
    note.textContent = "Description saved ✓";
  } else {
    note.textContent = "No description saved. Add it in Dashboard › Applications › Details, or paste one.";
  }
  // Starting over for a different job
  $("step-prompt").hidden = $("step-reply").hidden = $("step-review").hidden = true;
}

jobSelect.addEventListener("change", onJobChange);

// The job details sent to the server for every step
function jobPayload() {
  if (jobSelect.value === PASTE) {
    return {
      kind: kind,
      company: $("paste-company").value,
      role: $("paste-role").value,
      description: $("paste-description").value,
    };
  }
  return { kind: kind, jobId: Number(jobSelect.value) };
}

$("make-prompt").addEventListener("click", async function () {
  try {
    const result = await api("POST", "/api/tailor/prompt", jobPayload());
    $("prompt").value = result.prompt;
    $("step-prompt").hidden = false;
    $("step-reply").hidden = false;
    $("step-review").hidden = true;
    $("reply").value = "";
    $("step-prompt").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Step 2: copy ----------

$("copy-prompt").addEventListener("click", async function () {
  try {
    await navigator.clipboard.writeText($("prompt").value);
  } catch (error) {
    // Older fallback: select the text so you can press Cmd+C
    $("prompt").select();
    document.execCommand("copy");
  }
  $("copied-note").hidden = false;
  setTimeout(function () { $("copied-note").hidden = true; }, 2000);
});


// ---------- Step 3: fact-check ----------

$("check-reply").addEventListener("click", async function () {
  const payload = jobPayload();
  payload.reply = $("reply").value;
  try {
    lastCheck = await api("POST", "/api/tailor/check", payload);
    renderReview();
    $("step-review").hidden = false;
    $("step-review").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Step 4: review ----------

function renderReview() {
  const counts = lastCheck.counts;
  $("check-summary").textContent =
    counts.ok + " passed · " + counts.warning + " need your review · " +
    counts.error + " blocked";

  const container = $("review-lines");
  container.innerHTML = "";
  let currentSection = null;

  lastCheck.lines.forEach(function (line) {
    // Cover letters are grouped by paragraph, resumes by section
    const heading = line.section === "letter" ? line.ref : SECTION_NAMES[line.section];
    if (heading !== currentSection) {
      currentSection = heading;
      container.appendChild(makeEl("h3", "review-section", heading));
    }

    const row = makeEl("label", "review-line review-" + line.status);

    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = line.include;
    box.disabled = line.status === "error"; // blocked lines can't be ticked
    box.addEventListener("change", function () {
      line.include = box.checked;
    });
    row.appendChild(box);

    const body = makeEl("div", "review-body");
    body.appendChild(makeEl("div", "review-text",
      (line.section === "skill" ? line.ref + ": " : "") + line.text));
    const meta = makeEl("div", "review-meta");
    meta.appendChild(makeEl("span", "review-status", STATUS_LABELS[line.status]));
    if (line.sources.length) {
      meta.appendChild(makeEl("span", "", " · from " + line.sources.join(", ")));
    }
    body.appendChild(meta);
    line.issues.forEach(function (issue) {
      body.appendChild(makeEl("div", "review-issue", issue));
    });
    row.appendChild(body);
    container.appendChild(row);
  });

  fillList($("gaps"), lastCheck.gaps, "None listed.");
  fillList($("matches"), lastCheck.matches, "None listed.");

  const job = selectedJob();
  const company = job ? job.company : $("paste-company").value;
  $("resume-title").value = (company || (kind === "cover" ? "Cover letter" : "Tailored resume")) +
    (kind === "cover" ? " · Cover letter · " : " · ") +
    new Date().toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function fillList(list, items, emptyText) {
  list.innerHTML = "";
  (items.length ? items : [emptyText]).forEach(function (text) {
    list.appendChild(makeEl("li", "", text));
  });
}

$("save-resume").addEventListener("click", async function () {
  if (!lastCheck) return;
  const job = selectedJob();
  try {
    if (kind === "cover") {
      const payload = jobPayload();
      payload.title = $("resume-title").value;
      payload.lines = lastCheck.lines;
      payload.gaps = lastCheck.gaps;
      payload.greeting = lastCheck.greeting;
      payload.alternativeOpenings = lastCheck.alternativeOpenings;
      payload.talkingPoints = lastCheck.talkingPoints;
      const saved = await api("POST", "/api/cover-letters", payload);
      location.href = "/cover-letter/view/" + saved.id;
      return;
    }
    const saved = await api("POST", "/api/resumes", {
      jobId: job ? job.id : null,
      title: $("resume-title").value,
      lines: lastCheck.lines,
      gaps: lastCheck.gaps,
      matches: lastCheck.matches,
    });
    location.href = "/resume/view/" + saved.id; // open the preview
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Saved resumes ----------

async function loadSavedResumes() {
  await fillSaved($("saved-resumes"), "/api/resumes", "/resume/view/");
  await fillSaved($("saved-letters"), "/api/cover-letters", "/cover-letter/view/");
}

// One saved list (resumes or cover letters) with view links and Delete
async function fillSaved(list, apiUrl, viewUrl) {
  list.innerHTML = "";
  const items = await api("GET", apiUrl);
  if (items.length === 0) {
    list.appendChild(makeEl("li", "", "None yet."));
    return;
  }
  items.forEach(function (saved) {
    const item = makeEl("li");
    const link = makeEl("a", "", saved.title);
    link.href = viewUrl + saved.id;
    item.appendChild(link);
    item.appendChild(makeEl("span", "item-detail", saved.createdAt.slice(0, 10)));
    const remove = makeEl("button", "btn btn-small btn-danger", "Delete");
    remove.type = "button";
    remove.addEventListener("click", async function () {
      if (!confirm("Delete \"" + saved.title + "\"?")) return;
      await api("DELETE", apiUrl + "/" + saved.id);
      loadSavedResumes();
    });
    item.appendChild(remove);
    list.appendChild(item);
  });
}


// ---------- Start ----------

async function start() {
  try {
    const profile = await api("GET", "/api/profile");
    $("profile-warning").hidden = profile.roles.length > 0;
    await loadJobsIntoSelect();
    showKind();
    await loadSavedResumes();
  } catch (error) {
    alert(error.message);
  }
}

start();
