/* =========================================================
   Job Desk - resume tailor page
   1. Choose a job (from the tracker, or paste one)
   2. Server builds a strict prompt -> you copy it into Claude
   3. You paste Claude's reply -> server fact-checks every line
   4. You review, untick anything you don't want, and save
   ========================================================= */

const jobSelect = document.getElementById("job-select");
const PASTE = "paste"; // value of the "paste a description" option

let trackerJobs = [];
let lastCheck = null; // result of the last fact-check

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
    note.textContent = "Uses the description saved with this job (" +
      job.description.length.toLocaleString() + " characters).";
  } else {
    note.textContent = "This job has no description saved. Open it on the Tracker, " +
      "click Details, paste the description, and save it. Or choose \"Paste a job description\".";
  }
  // Starting over for a different job
  $("step-prompt").hidden = $("step-reply").hidden = $("step-review").hidden = true;
}

jobSelect.addEventListener("change", onJobChange);

// The job details sent to the server for every step
function jobPayload() {
  if (jobSelect.value === PASTE) {
    return {
      company: $("paste-company").value,
      role: $("paste-role").value,
      description: $("paste-description").value,
    };
  }
  return { jobId: Number(jobSelect.value) };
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
    if (line.section !== currentSection) {
      currentSection = line.section;
      container.appendChild(makeEl("h3", "review-section", SECTION_NAMES[line.section]));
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
  $("resume-title").value = (company || "Tailored resume") + " · " +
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
  const list = $("saved-resumes");
  list.innerHTML = "";
  const resumes = await api("GET", "/api/resumes");
  if (resumes.length === 0) {
    list.appendChild(makeEl("li", "", "None yet."));
    return;
  }
  resumes.forEach(function (resume) {
    const item = makeEl("li");
    const link = makeEl("a", "", resume.title);
    link.href = "/resume/view/" + resume.id;
    item.appendChild(link);
    item.appendChild(makeEl("span", "wait", resume.createdAt.slice(0, 10)));
    const remove = makeEl("button", "btn btn-small btn-danger", "Delete");
    remove.type = "button";
    remove.addEventListener("click", async function () {
      if (!confirm("Delete \"" + resume.title + "\"?")) return;
      await api("DELETE", "/api/resumes/" + resume.id);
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
    await loadSavedResumes();
  } catch (error) {
    alert(error.message);
  }
}

start();
