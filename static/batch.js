/* =========================================================
   Job Desk - batch apply
   1. The jobs you ticked on the Tracker (/batch?jobs=3,7,9)
   2. ONE prompt for all of them -> copy into Claude
   3. Paste ONE reply -> every line fact-checked, then a resume
      and cover letter saved for each job (only lines that passed)
   4. Review each application, tick "Approve", then send or save
      drafts. Nothing goes out until you click.
   ========================================================= */

const jobIds = (new URLSearchParams(location.search).get("jobs") || "")
  .split(",").map(Number).filter(Boolean);

let jobs = [];        // tracker jobs in this batch
let prepared = [];    // one application per job, after step 3
let documents = [];   // uploaded certificates etc.
let gmail = { connected: false };

function $(id) {
  return document.getElementById(id);
}

function makeEl(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}


// ---------- Step 1: the jobs ----------

async function loadJobs() {
  const all = await api("GET", "/api/jobs");
  jobs = jobIds.map(function (id) {
    return all.find(function (j) { return j.id === id; });
  }).filter(Boolean);

  const list = $("batch-jobs");
  list.innerHTML = "";
  if (jobs.length === 0) {
    list.appendChild(makeEl("li", "", "No jobs chosen. Tick some under Applications on the Dashboard first."));
    $("make-prompt").disabled = true;
    return;
  }
  jobs.forEach(function (job, i) {
    const item = makeEl("li");
    item.appendChild(makeEl("span", "", "J" + (i + 1) + " · " + job.company + " · " + job.role));
    const problems = [];
    if ((job.description || "").length < 50) problems.push("no description");
    if (!job.recruiterEmail) problems.push("no recruiter email");
    item.appendChild(makeEl("span", problems.length ? "wait" : "item-detail",
      problems.length ? problems.join(" · ") : "Ready"));
    list.appendChild(item);
  });
}

$("make-prompt").addEventListener("click", async function () {
  try {
    const result = await api("POST", "/api/batch/prompt", { jobIds: jobIds });
    $("prompt").value = result.prompt;
    $("step-prompt").hidden = false;
    $("step-reply").hidden = false;
    $("step-review").hidden = true;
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
    $("prompt").select();
    document.execCommand("copy");
  }
  $("copied-note").hidden = false;
  setTimeout(function () { $("copied-note").hidden = true; }, 2000);
});


// ---------- Step 3: prepare ----------

$("prepare").addEventListener("click", async function () {
  const button = this;
  button.disabled = true;
  $("preparing").hidden = false;
  try {
    const result = await api("POST", "/api/batch/prepare", {
      jobIds: jobIds,
      reply: $("reply").value,
    });
    prepared = result.jobs;
    renderReview();
    $("step-review").hidden = false;
    $("step-review").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
    $("preparing").hidden = true;
  }
});


// ---------- Step 4: review ----------

function countsText(counts) {
  const parts = [counts.ok + " used"];
  if (counts.warning) parts.push(counts.warning + " left out (need your check)");
  if (counts.error) parts.push(counts.error + " blocked");
  return parts.join(" · ");
}

function renderReview() {
  $("gmail-warning").hidden = gmail.connected;
  const container = $("review-list");
  container.innerHTML = "";

  prepared.forEach(function (app) {
    const card = makeEl("div", "batch-card");
    app.card = card;

    const head = makeEl("div", "batch-head");
    const title = makeEl("div");
    title.appendChild(makeEl("div", "cell-company", app.job.company));
    title.appendChild(makeEl("div", "cell-role", app.job.role));
    head.appendChild(title);
    card.appendChild(head);

    if (app.error) {
      card.appendChild(makeEl("p", "review-issue", app.error));
      card.appendChild(linkTo("Tailor this one on its own ›", "/resume?job=" + app.job.id));
      container.appendChild(card);
      return;
    }

    // Approve tick
    const approve = makeEl("label", "approve");
    app.approveBox = document.createElement("input");
    app.approveBox.type = "checkbox";
    approve.appendChild(app.approveBox);
    approve.appendChild(document.createTextNode(" Approve"));
    head.appendChild(approve);

    // Resume + cover letter
    const docs = makeEl("ul", "plain-list batch-docs");
    const resumeItem = makeEl("li");
    resumeItem.appendChild(linkTo("Resume ›", "/resume/view/" + app.resume.id, true));
    resumeItem.appendChild(makeEl("span", "item-detail", " " + countsText(app.resume.counts)));
    docs.appendChild(resumeItem);
    const letterItem = makeEl("li");
    if (app.coverLetter) {
      letterItem.appendChild(linkTo("Cover letter ›", "/cover-letter/view/" + app.coverLetter.id, true));
      letterItem.appendChild(makeEl("span", "item-detail", " " + countsText(app.coverLetter.counts)));
    } else {
      letterItem.appendChild(makeEl("span", "wait", "No cover letter: no sentence passed the fact-check."));
    }
    docs.appendChild(letterItem);
    if (app.gaps && app.gaps.length) {
      docs.appendChild(makeEl("li", "item-detail", "Gaps: " + app.gaps.join("; ")));
    }
    card.appendChild(docs);

    // Email
    const grid = makeEl("div", "form-grid");
    app.toInput = field(grid, "To", "input", app.job.recruiterEmail || "", "full-width");
    app.toInput.type = "email";
    app.toInput.placeholder = "Recruiter's email";
    app.subjectInput = field(grid, "Subject", "input", app.subject, "full-width");
    app.bodyInput = field(grid, "Message", "textarea", app.body, "full-width");
    app.bodyInput.rows = 8;
    const emailBox = makeEl("details", "batch-email");
    emailBox.appendChild(makeEl("summary", "", "Email"));
    emailBox.appendChild(grid);
    emailBox.open = !app.job.recruiterEmail; // open if the address is missing
    card.appendChild(emailBox);

    // Documents
    if (documents.length) {
      const docBox = makeEl("div", "batch-docs-pick");
      app.docBoxes = documents.map(function (doc) {
        const label = makeEl("label", "doc-choice");
        const box = document.createElement("input");
        box.type = "checkbox";
        box.value = doc.id;
        label.appendChild(box);
        label.appendChild(makeEl("span", "", doc.name));
        docBox.appendChild(label);
        return box;
      });
      card.appendChild(docBox);
    } else {
      app.docBoxes = [];
    }

    app.statusLine = makeEl("p", "item-detail batch-status");
    card.appendChild(app.statusLine);
    container.appendChild(card);
  });
}

function linkTo(text, href, newTab) {
  const link = makeEl("a", "btn-link", text);
  link.href = href;
  if (newTab) link.target = "_blank";
  return link;
}

function field(parent, labelText, tag, value, className) {
  const label = makeEl("label", className || "", labelText);
  const input = document.createElement(tag);
  input.value = value;
  label.appendChild(input);
  parent.appendChild(label);
  return input;
}


// ---------- Send / save drafts ----------

async function sendApproved(mode) {
  if (!gmail.connected) {
    alert("Connect your Gmail first, on the Apply page.");
    return;
  }
  const approved = prepared.filter(function (app) {
    return app.approveBox && app.approveBox.checked && !app.done;
  });
  if (approved.length === 0) {
    alert("Tick \"Approve\" on the applications you're happy with.");
    return;
  }
  const missing = approved.filter(function (app) { return !app.toInput.value.trim(); });
  if (missing.length) {
    alert("Add the recruiter's email for: " +
      missing.map(function (a) { return a.job.company; }).join(", "));
    return;
  }
  const list = approved.map(function (a) {
    return "• " + a.job.company + " → " + a.toInput.value.trim();
  }).join("\n");
  const question = mode === "send"
    ? "Send these " + approved.length + " application(s) now? This can't be undone.\n\n" + list
    : "Save these " + approved.length + " application(s) as Gmail drafts?\n\n" + list;
  if (!confirm(question)) return;

  const buttons = [$("send-approved"), $("draft-approved")];
  buttons.forEach(function (b) { b.disabled = true; });
  const progress = $("sending");
  progress.hidden = false;

  for (let i = 0; i < approved.length; i++) {
    const app = approved[i];
    progress.textContent = (mode === "send" ? "Sending " : "Saving ") + (i + 1) +
      " of " + approved.length + "…";
    app.statusLine.textContent = "Preparing PDFs…";
    try {
      const result = await api("POST", "/api/jobs/" + app.job.id + "/application", {
        mode: mode,
        to: app.toInput.value.trim(),
        subject: app.subjectInput.value,
        body: app.bodyInput.value,
        resumeId: app.resume.id,
        coverLetterId: app.coverLetter ? app.coverLetter.id : null,
        documentIds: app.docBoxes.filter(function (b) { return b.checked; })
          .map(function (b) { return Number(b.value); }),
      });
      app.done = true;
      app.approveBox.disabled = true;
      app.card.classList.add("batch-done");
      app.statusLine.textContent = (mode === "send" ? "✓ Sent · job moved to " + result.job.status
        : "✓ Saved in Gmail Drafts") + " · " + result.attachments.length + " attachment(s)";
    } catch (error) {
      app.statusLine.textContent = "✕ " + error.message;
    }
  }
  progress.hidden = true;
  buttons.forEach(function (b) { b.disabled = false; });
}

$("send-approved").addEventListener("click", function () { sendApproved("send"); });
$("draft-approved").addEventListener("click", function () { sendApproved("draft"); });


// ---------- Start ----------

async function start() {
  try {
    gmail = await api("GET", "/api/gmail");
    documents = await api("GET", "/api/documents");
    await loadJobs();
  } catch (error) {
    alert(error.message);
  }
}

start();
