/* =========================================================
   Job Desk - printable resume preview
   Reads the resume id from the address (/resume/view/7),
   draws a clean one-column resume, and lets you print it
   or "Save as PDF" (in the print window) for free.
   ========================================================= */

const paper = document.getElementById("paper");
let current = null; // the resume as last saved

function add(parent, tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  parent.appendChild(element);
  return element;
}

// Mark a piece of the page as editable, and remember where it goes in
// the resume when saving: e.g. "summary", "roles.0.title", "roles.0.bullets"
function editable(element, kind, path) {
  element.contentEditable = "true";
  element.spellcheck = true;
  element.dataset.kind = kind;   // text / list / school / skill / contact
  element.dataset.path = path;
  return element;
}

// One heading + content area, e.g. "PROFESSIONAL EXPERIENCE"
function section(title) {
  const box = add(paper, "section", "paper-section");
  add(box, "h2", "", title);
  return box;
}

// Bold left text + plain right text on one line (e.g. company | dates)
function lineWithRight(parent, left, right, className, leftPath, rightPath) {
  const row = add(parent, "div", "paper-row " + (className || ""));
  editable(add(row, "span", "", left), "text", leftPath);
  editable(add(row, "span", "", right), "text", rightPath);
  return row;
}

function bullets(parent, items, path) {
  const list = add(parent, "ul");
  (items.length ? items : [""]).forEach(function (text) { add(list, "li", "", text); });
  editable(list, "list", path); // Enter = new bullet, like a document
}

function contactLine(header) {
  return header.contactLine || [header.location, header.phone, header.email, header.linkedin]
    .filter(Boolean).join("  |  ");
}

function render(resume) {
  current = resume;
  const c = resume.content;
  document.title = resume.title + " · Job Desk";
  paper.innerHTML = "";

  editable(add(paper, "h1", "", c.header.name), "text", "header.name");
  editable(add(paper, "p", "paper-contact", contactLine(c.header)), "contact", "header.contactLine");

  if (c.summary) {
    editable(add(section("Professional Summary"), "p", "", c.summary), "text", "summary");
  }

  if (c.roles.some(function (r) { return r.bullets.length; })) {
    const box = section("Professional Experience");
    let lastCompany = null;
    c.roles.forEach(function (role, i) {
      if (!role.bullets.length) return; // roles with no bullets aren't shown
      // Several roles at the same company share one company line
      if (role.company !== lastCompany) {
        lineWithRight(box, role.company, role.location, "paper-company",
          "roles." + i + ".company", "roles." + i + ".location");
        lastCompany = role.company;
      }
      lineWithRight(box, role.title, role.dates, "paper-title",
        "roles." + i + ".title", "roles." + i + ".dates");
      bullets(box, role.bullets, "roles." + i + ".bullets");
    });
  }

  if (c.education.length) {
    const box = section("Education");
    c.education.forEach(function (edu, i) {
      lineWithRight(box, edu.qualification, edu.dates, "paper-title",
        "education." + i + ".qualification", "education." + i + ".dates");
      editable(add(box, "p", "paper-small", [edu.school].concat(edu.details).join("  |  ")),
        "school", "education." + i);
    });
  }

  if (c.projects.length) {
    const box = section("Projects");
    c.projects.forEach(function (project, i) {
      editable(add(box, "p", "paper-title", project.name), "text", "projects." + i + ".name");
      bullets(box, project.bullets, "projects." + i + ".bullets");
    });
  }

  if (c.skills.length) {
    const box = section("Skills");
    c.skills.forEach(function (group, i) {
      const p = add(box, "p", "paper-small");
      add(p, "strong", "", group.category + ": ");
      p.appendChild(document.createTextNode(group.items.join(", ")));
      editable(p, "skill", "skills." + i);
    });
  }

  fitToOnePage();            // measure first, so the notes know the page count
  renderNotes(resume.checks);
}

// ---------- Editing, like a document ----------

function oneLine(text) {
  return (text || "").replace(/\s+/g, " ").trim();
}

// Set a value at a path like "roles.0.bullets" inside an object
function setPath(object, path, value) {
  const keys = path.split(".");
  let target = object;
  keys.slice(0, -1).forEach(function (k) { target = target[k]; });
  target[keys[keys.length - 1]] = value;
}

// Read the page back into the resume's shape
function collect() {
  const c = JSON.parse(JSON.stringify(current.content));
  const companies = {}; // a shared company line applies to every role under it
  paper.querySelectorAll("[data-path]").forEach(function (el) {
    const path = el.dataset.path;
    const kind = el.dataset.kind;
    if (kind === "list") {
      const items = el.querySelectorAll("li").length
        ? Array.prototype.map.call(el.querySelectorAll("li"), function (li) { return oneLine(li.innerText); })
        : el.innerText.split("\n").map(oneLine);
      setPath(c, path, items.filter(Boolean));
    } else if (kind === "school") {
      const parts = el.innerText.split("|").map(oneLine).filter(Boolean);
      setPath(c, path + ".school", parts[0] || "");
      setPath(c, path + ".details", parts.slice(1));
    } else if (kind === "skill") {
      const text = oneLine(el.innerText);
      const colon = text.indexOf(":");
      setPath(c, path + ".category", colon > -1 ? text.slice(0, colon).trim() : "Skills");
      setPath(c, path + ".items", (colon > -1 ? text.slice(colon + 1) : text)
        .split(/,(?![^()]*\))/).map(oneLine).filter(Boolean));
    } else if (kind === "contact") {
      const text = oneLine(el.innerText);
      if (text !== oneLine(contactLine(current.content.header))) c.header.contactLine = text;
    } else {
      setPath(c, path, oneLine(el.innerText));
      if (/^roles\.\d+\.company$/.test(path)) companies[path.split(".")[1]] = oneLine(el.innerText);
    }
  });
  // Roles that shared a company line take its (edited) name
  let lastShown = null;
  current.content.roles.forEach(function (role, i) {
    if (i in companies) lastShown = companies[i];
    else if (lastShown !== null && role.company === current.content.roles[i - 1].company) c.roles[i].company = lastShown;
  });
  return c;
}

let saveTimer = null;
const editStatus = document.getElementById("edit-status");

function showStatus(text) {
  editStatus.textContent = text;
}

async function save() {
  clearTimeout(saveTimer);
  showStatus("Saving…");
  try {
    const saved = await api("PUT", "/api/resumes/" + current.id, { content: collect() });
    current = saved;
    fitToOnePage();
    renderNotes(saved.checks);
    showStatus("Saved ✓");
  } catch (error) {
    showStatus("Not saved: " + error.message);
  }
}

// Save a moment after you stop typing (and when you click away)
paper.addEventListener("input", function () {
  showStatus("Editing…");
  clearTimeout(saveTimer);
  saveTimer = setTimeout(save, 1200);
});
paper.addEventListener("focusout", function () {
  if (saveTimer) save();
});

// Paste as plain text, so no outside fonts or colours sneak in
paper.addEventListener("paste", function (event) {
  event.preventDefault();
  const text = (event.clipboardData || window.clipboardData).getData("text/plain");
  document.execCommand("insertText", false, text);
});

// Enter in a one-line field (name, titles, summary) just leaves the field
paper.addEventListener("keydown", function (event) {
  const el = event.target.closest && event.target.closest("[data-kind]");
  if (event.key === "Enter" && el && el.dataset.kind !== "list") {
    event.preventDefault();
    el.blur();
  }
});

document.getElementById("restore").addEventListener("click", async function () {
  if (!confirm("Undo all your edits and go back to the generated resume?")) return;
  try {
    render(await api("PUT", "/api/resumes/" + current.id, { restore: true }));
    showStatus("Restored");
  } catch (error) {
    alert(error.message);
  }
});

// If the resume is a little too long for one A4 page, shrink it just
// enough when printing / saving the PDF. Never below 96%, so the body
// text stays at 10pt or more (the ATS skill's minimum). If it still
// doesn't fit, it simply runs to a second page.
// It measures at the printed width: A4 (210mm) minus 2 x 13mm margins.
const MIN_ZOOM = 0.96;
let printedPages = 1;

function fitToOnePage() {
  const MM = 96 / 25.4;               // CSS pixels per millimetre
  const pageHeight = (297 - 22) * MM; // printable height
  const saved = paper.getAttribute("style") || "";
  paper.style.width = (210 - 26) + "mm";
  paper.style.padding = "0";
  let zoom = 1;
  let height = 0;
  for (let z = 1; z >= MIN_ZOOM - 0.001; z -= 0.01) {
    zoom = z;
    paper.style.zoom = z;
    height = paper.getBoundingClientRect().height;
    if (height <= pageHeight - 4) break;
  }
  printedPages = height <= pageHeight - 4 ? 1 : 2;
  paper.setAttribute("style", saved);
  document.documentElement.style.setProperty("--print-zoom", zoom.toFixed(2));
}

// Below the paper: the ATS check (for you, never printed).
// It follows the resume-ats-optimizer skill: see ats.py.
function renderNotes(checks) {
  const notes = document.getElementById("notes");
  notes.innerHTML = "";
  checks = checks || {};
  document.getElementById("restore").hidden = !checks.edited;
  if (checks.edited) {
    add(notes, "p", "ats-warn", "You've edited this resume yourself. Job Desk doesn't fact-check " +
      "your own edits, so keep every line true. The ATS check below is for the edited version.");
  }
  if (checks.ats) {
    renderAts(notes, checks.ats, checks.auto);
    return;
  }
  // Older resumes, made before the ATS check existed
  const gaps = checks.gaps || [];
  add(notes, "h3", "", "Gaps");
  const list = add(notes, "ul");
  (gaps.length ? gaps : ["None listed."]).forEach(function (g) { add(list, "li", "", g); });
  add(notes, "p", "manual-note", "Make this resume again to get an ATS check.");
}

function scoreTile(parent, value, label, hint) {
  const tile = add(parent, "div", "ats-tile");
  add(tile, "strong", "", value);
  add(tile, "span", "", label);
  if (hint) add(tile, "small", "", hint);
}

function renderAts(notes, ats, auto) {
  add(notes, "h3", "ats-title", "ATS check");

  const tiles = add(notes, "div", "ats-tiles");
  scoreTile(tiles, ats.overall + "/100", "Overall");
  scoreTile(tiles, ats.matchScore === null ? "–" : ats.matchScore + "%", "Keyword match",
    ats.matchScore === null ? "No known keywords in the ad" : "Target 80%+, honestly");
  const passed = ats.formatChecks.filter(function (c) { return c.ok; }).length;
  scoreTile(tiles, passed + "/" + ats.formatChecks.length, "Format checks");

  // Keywords: must-haves first
  if (ats.keywords.length) {
    add(notes, "h4", "", "Keywords the job asks for");
    const list = add(notes, "ul", "ats-list");
    ats.keywords.forEach(function (k) {
      const item = add(list, "li", "ats-" + k.status);
      const icon = { found: "✓", worded: "⚠", gap: "✕" }[k.status];
      add(item, "span", "ats-icon", icon);
      const body = add(item, "div");
      const head = add(body, "div", "ats-skill", k.skill);
      if (k.critical) add(head, "span", "ats-must", "Must have");
      let detail;
      if (k.status === "found") {
        detail = "Found " + k.resumeCount + "× · in " + k.foundIn.join(", ");
      } else if (k.status === "worded") {
        detail = "Job says \u201c" + k.jobSays + "\u201d, your resume says \u201c" + k.youSay +
          "\u201d. Use the job's phrase in your profile only if it truly describes what you did.";
      } else {
        detail = "Not in your profile, so not added. If you really have it, add it to your Master profile.";
      }
      add(body, "div", "ats-detail", detail);
    });
  }

  // The skill's formatting checklist
  add(notes, "h4", "", "Format");
  const format = add(notes, "ul", "ats-list");
  ats.formatChecks.forEach(function (c) {
    const item = add(format, "li", c.ok ? "ats-found" : "ats-gap");
    add(item, "span", "ats-icon", c.ok ? "✓" : "✕");
    const body = add(item, "div");
    add(body, "div", "ats-detail-strong", c.text);
    if (c.fix) add(body, "div", "ats-detail", c.fix);
  });
  if (printedPages > 1) {
    add(notes, "p", "ats-warn", "⚠ This resume runs to 2 pages. Shorten your profile's longest bullets for a 1-page resume.");
  }

  // Tips: things only you can fix, honestly
  const tips = [];
  ats.onlyOnce.forEach(function (s) {
    tips.push("\u201c" + s + "\u201d is a must-have but appears once. If true, mention it in a bullet too.");
  });
  ats.stuffed.forEach(function (s) {
    tips.push("\u201c" + s + "\u201d appears very often. Vary the wording so it doesn't look stuffed.");
  });
  if (ats.noNumbers.length) {
    tips.push(ats.noNumbers.length + " bullet(s) have no figure. If you know a real number (how many, how often, how much), add it to your profile. Never guess.");
  }
  if (tips.length) {
    add(notes, "h4", "", "Tips");
    const list = add(notes, "ul");
    tips.forEach(function (t) { add(list, "li", "", t); });
  }

  add(notes, "p", "manual-note",
    (auto ? "Your own wording, nothing added; what this job wants is listed first. " : "") +
    "Gaps stay gaps: an honest lower score beats an invented higher one.");
}

document.getElementById("print").addEventListener("click", function () {
  window.print(); // the print window has a "Save as PDF" option
});

document.getElementById("copy-text").addEventListener("click", async function () {
  await navigator.clipboard.writeText(paper.innerText);
  const note = document.getElementById("copied-note");
  note.hidden = false;
  setTimeout(function () { note.hidden = true; }, 2000);
});

async function start() {
  const id = location.pathname.split("/").pop(); // "/resume/view/7" -> "7"
  document.getElementById("download-pdf").href = "/api/resumes/" + id + ".pdf";
  document.getElementById("download-pdf").addEventListener("click", async function (event) {
    if (!saveTimer) return;
    event.preventDefault();      // save your last change first
    await save();
    location.href = this.href;
  });
  try {
    render(await api("GET", "/api/resumes/" + id));
  } catch (error) {
    paper.textContent = error.message;
  }
}

start();
