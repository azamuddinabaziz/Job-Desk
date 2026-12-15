/* =========================================================
   Job Desk - printable resume preview
   Reads the resume id from the address (/resume/view/7),
   draws a clean one-column resume, and lets you print it
   or "Save as PDF" (in the print window) for free.
   ========================================================= */

const paper = document.getElementById("paper");

function add(parent, tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  parent.appendChild(element);
  return element;
}

// One heading + content area, e.g. "PROFESSIONAL EXPERIENCE"
function section(title) {
  const box = add(paper, "section", "paper-section");
  add(box, "h2", "", title);
  return box;
}

// Bold left text + plain right text on one line (e.g. company | dates)
function lineWithRight(parent, left, right, className) {
  const row = add(parent, "div", "paper-row " + (className || ""));
  add(row, "span", "", left);
  add(row, "span", "", right);
  return row;
}

function bullets(parent, items) {
  if (!items.length) return;
  const list = add(parent, "ul");
  items.forEach(function (text) { add(list, "li", "", text); });
}

function render(resume) {
  const c = resume.content;
  document.title = resume.title + " · Job Desk";
  paper.innerHTML = "";

  add(paper, "h1", "", c.header.name);
  const contact = [c.header.location, c.header.phone, c.header.email, c.header.linkedin]
    .filter(Boolean).join("  |  ");
  add(paper, "p", "paper-contact", contact);

  if (c.summary) {
    add(section("Professional Summary"), "p", "", c.summary);
  }

  const roles = c.roles.filter(function (r) { return r.bullets.length; });
  if (roles.length) {
    const box = section("Professional Experience");
    let lastCompany = null;
    roles.forEach(function (role) {
      // Several roles at the same company share one company line
      if (role.company !== lastCompany) {
        lineWithRight(box, role.company, role.location, "paper-company");
        lastCompany = role.company;
      }
      lineWithRight(box, role.title, role.dates, "paper-title");
      bullets(box, role.bullets);
    });
  }

  if (c.education.length) {
    const box = section("Education");
    c.education.forEach(function (edu) {
      lineWithRight(box, edu.qualification, edu.dates, "paper-title");
      add(box, "p", "paper-small", [edu.school].concat(edu.details).join("  |  "));
    });
  }

  if (c.projects.length) {
    const box = section("Projects");
    c.projects.forEach(function (project) {
      add(box, "p", "paper-title", project.name);
      bullets(box, project.bullets);
    });
  }

  if (c.skills.length) {
    const box = section("Skills");
    c.skills.forEach(function (group) {
      const p = add(box, "p", "paper-small");
      add(p, "strong", "", group.category + ": ");
      p.appendChild(document.createTextNode(group.items.join(", ")));
    });
  }

  fitToOnePage();            // measure first, so the notes know the page count
  renderNotes(resume.checks);
}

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
  try {
    render(await api("GET", "/api/resumes/" + id));
  } catch (error) {
    paper.textContent = error.message;
  }
}

start();
