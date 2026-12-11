/* =========================================================
   Job Desk - apply by email
   1. Pick a job
   2. Check the email Job Desk wrote (edit anything)
   3. Choose attachments: tailored resume, cover letter,
      certificates/transcripts you uploaded
   4. "Save to Gmail Drafts" (you send it from Gmail) or "Send now"
   Nothing is ever sent without you clicking a button.
   ========================================================= */

let jobs = [];
let application = null; // this job's resumes, letters, email history
let documents = [];
let gmail = { connected: false, address: "" };

function $(id) {
  return document.getElementById(id);
}

function makeEl(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function sizeText(bytes) {
  return bytes >= 1024 * 1024 ? (bytes / 1024 / 1024).toFixed(1) + " MB"
    : Math.max(1, Math.round(bytes / 1024)) + " KB";
}


// ---------- Gmail connection ----------

async function loadGmail() {
  gmail = await api("GET", "/api/gmail");
  $("gmail-card").hidden = gmail.connected;
  const status = $("gmail-status");
  status.innerHTML = "";
  if (gmail.connected) {
    status.appendChild(document.createTextNode("From " + gmail.address + " · "));
    const disconnect = makeEl("button", "btn-link", "Disconnect");
    disconnect.type = "button";
    disconnect.addEventListener("click", async function () {
      if (!confirm("Disconnect Gmail? Job Desk will forget the App Password.")) return;
      await api("DELETE", "/api/gmail");
      loadGmail();
    });
    status.appendChild(disconnect);
  } else {
    status.textContent = "Gmail not connected";
  }
}

$("gmail-connect").addEventListener("click", async function () {
  const button = this;
  button.disabled = true;
  button.textContent = "Checking…";
  try {
    await api("PUT", "/api/gmail", {
      address: $("gmail-address").value,
      appPassword: $("gmail-password").value,
    });
    $("gmail-password").value = "";
    await loadGmail();
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Connect";
  }
});


// ---------- Job ----------

async function loadJobs() {
  jobs = await api("GET", "/api/jobs");
  const select = $("job-select");
  select.innerHTML = "";
  $("no-jobs").hidden = jobs.length > 0;
  select.hidden = jobs.length === 0;
  if (jobs.length === 0) return;

  jobs.forEach(function (job) {
    const option = makeEl("option", "", job.company + " · " + job.role + " (" + job.status + ")");
    option.value = job.id;
    select.appendChild(option);
  });
  // Coming from a job's Details panel: /apply?job=12
  const wanted = new URLSearchParams(location.search).get("job");
  if (wanted && jobs.some(function (j) { return String(j.id) === wanted; })) {
    select.value = wanted;
  }
  await loadApplication();
}

$("job-select").addEventListener("change", loadApplication);

async function loadApplication() {
  const jobId = $("job-select").value;
  application = await api("GET", "/api/jobs/" + jobId + "/application");
  const job = application.job;

  $("email-to").value = job.recruiterEmail || "";
  $("email-subject").value = application.subject;
  $("email-body").value = application.body;
  fillChoice($("resume-select"), application.resumes, "No resume");
  fillChoice($("letter-select"), application.coverLetters, "No cover letter");

  // Links to make what's missing
  const links = $("make-links");
  links.innerHTML = "";
  if (!application.resumes.length) {
    addLink(links, "Tailor a resume ›", "/resume?job=" + job.id);
  }
  if (!application.coverLetters.length) {
    addLink(links, "Write a cover letter ›", "/resume?kind=cover&job=" + job.id);
  }

  $("result").hidden = true;
  renderHistory(application.emails);
  $("compose").hidden = false;
}

function fillChoice(select, items, noneText) {
  select.innerHTML = "";
  items.forEach(function (item) {
    const option = makeEl("option", "", item.title);
    option.value = item.id;
    select.appendChild(option);
  });
  const none = makeEl("option", "", noneText);
  none.value = "";
  select.appendChild(none);
  select.value = items.length ? String(items[0].id) : ""; // newest first
}

function addLink(parent, text, href) {
  const link = makeEl("a", "btn-link", text);
  link.href = href;
  parent.appendChild(link);
}


// ---------- Documents ----------

async function loadDocuments() {
  const ticked = tickedDocuments();
  documents = await api("GET", "/api/documents");
  const list = $("doc-list");
  list.innerHTML = "";
  if (documents.length === 0) {
    list.appendChild(makeEl("li", "muted-item", "None uploaded yet."));
    return;
  }
  documents.forEach(function (doc) {
    const item = makeEl("li");
    const label = makeEl("label", "doc-choice");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = doc.id;
    box.checked = ticked.includes(doc.id);
    label.appendChild(box);
    label.appendChild(makeEl("span", "", doc.name));
    item.appendChild(label);

    const detail = makeEl("span", "item-detail", doc.originalName + " · " + sizeText(doc.size));
    item.appendChild(detail);

    const view = makeEl("a", "btn-link", "View");
    view.href = "/api/documents/" + doc.id + "/file";
    view.target = "_blank";
    item.appendChild(view);

    const remove = makeEl("button", "btn btn-small btn-danger", "Delete");
    remove.type = "button";
    remove.addEventListener("click", async function () {
      if (!confirm("Delete \"" + doc.name + "\" from Job Desk?")) return;
      await api("DELETE", "/api/documents/" + doc.id);
      loadDocuments();
    });
    item.appendChild(remove);
    list.appendChild(item);
  });
}

function tickedDocuments() {
  return Array.from(document.querySelectorAll("#doc-list input:checked"))
    .map(function (box) { return Number(box.value); });
}

$("upload-form").addEventListener("submit", async function (event) {
  event.preventDefault();
  const form = new FormData();
  form.append("file", $("doc-file").files[0]);
  form.append("name", $("doc-name").value);
  try {
    await api("POST", "/api/documents", form);
    event.target.reset();
    event.target.closest("details").open = false;
    loadDocuments();
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Save draft / send ----------

async function submit(mode) {
  if (!gmail.connected) {
    alert("Connect your Gmail first (top of this page).");
    $("gmail-card").scrollIntoView({ behavior: "smooth" });
    return;
  }
  const payload = {
    mode: mode,
    to: $("email-to").value.trim(),
    subject: $("email-subject").value,
    body: $("email-body").value,
    resumeId: $("resume-select").value || null,
    coverLetterId: $("letter-select").value || null,
    documentIds: tickedDocuments(),
  };
  if (mode === "send") {
    const count = (payload.resumeId ? 1 : 0) + (payload.coverLetterId ? 1 : 0) +
      payload.documentIds.length;
    if (!confirm("Send this email to " + payload.to + " now, with " + count +
      " attachment(s)? This can't be undone.")) return;
  }

  const buttons = [$("save-draft"), $("send-now")];
  buttons.forEach(function (b) { b.disabled = true; });
  $("working").hidden = false;
  try {
    const result = await api("POST", "/api/jobs/" + application.job.id + "/application", payload);
    showResult(mode, result);
    renderHistory(result.emails);
  } catch (error) {
    alert(error.message);
  } finally {
    buttons.forEach(function (b) { b.disabled = false; });
    $("working").hidden = true;
  }
}

$("save-draft").addEventListener("click", function () { submit("draft"); });
$("send-now").addEventListener("click", function () { submit("send"); });

function showResult(mode, result) {
  const box = $("result");
  box.innerHTML = "";
  box.hidden = false;
  box.appendChild(makeEl("p", "result-title",
    mode === "draft" ? "✓ Saved in your Gmail Drafts" : "✓ Sent"));
  box.appendChild(makeEl("p", "item-detail",
    result.attachments.length ? "Attached: " + result.attachments.join(", ") : "No attachments."));

  if (mode === "draft") {
    const actions = makeEl("div", "form-buttons");
    const open = makeEl("a", "btn btn-small btn-primary", "Open Gmail Drafts");
    open.href = "https://mail.google.com/mail/u/0/#drafts";
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    actions.appendChild(open);

    if (result.job.status === "Saved") {
      const mark = makeEl("button", "btn btn-small", "Mark as Applied");
      mark.type = "button";
      mark.addEventListener("click", async function () {
        await api("POST", "/api/jobs/" + result.job.id + "/mark-applied");
        mark.replaceWith(makeEl("span", "saved-note", "Marked as Applied"));
      });
      actions.appendChild(mark);
    }
    box.appendChild(actions);
  } else {
    box.appendChild(makeEl("p", "item-detail", "Job moved to " + result.job.status + "."));
  }
}

function renderHistory(emails) {
  const list = $("history");
  list.innerHTML = "";
  if (emails.length === 0) {
    list.appendChild(makeEl("li", "", "Nothing sent for this job yet."));
    return;
  }
  emails.forEach(function (email) {
    const item = makeEl("li");
    item.appendChild(makeEl("span", "", (email.mode === "sent" ? "Sent to " : "Draft for ") +
      email.to));
    item.appendChild(makeEl("span", "item-detail", email.createdAt.slice(0, 16).replace("T", " ")));
    list.appendChild(item);
  });
}


// ---------- Start ----------

async function start() {
  try {
    await loadGmail();
    await loadDocuments();
    await loadJobs();
  } catch (error) {
    alert(error.message);
  }
}

start();
