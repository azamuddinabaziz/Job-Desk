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

  renderNotes(resume.checks);
}

// Below the paper: the gaps for this job (for you, never printed)
function renderNotes(checks) {
  const notes = document.getElementById("notes");
  notes.innerHTML = "";
  const gaps = checks.gaps || [];
  add(notes, "h3", "", "What this job asks for that your profile doesn't show");
  const list = add(notes, "ul");
  (gaps.length ? gaps : ["None listed."]).forEach(function (g) { add(list, "li", "", g); });
  add(notes, "p", "manual-note",
    "These were left out on purpose. If one is actually true, add it to your " +
    "master profile and tailor again.");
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
  try {
    render(await api("GET", "/api/resumes/" + id));
  } catch (error) {
    paper.textContent = error.message;
  }
}

start();
