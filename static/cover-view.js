/* =========================================================
   Job Desk - printable cover letter
   Reads the id from the address (/cover-letter/view/3) and
   lays the letter out on white A4 paper.
   ========================================================= */

const paper = document.getElementById("paper");
const letterId = location.pathname.split("/").pop();

function add(parent, tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  parent.appendChild(element);
  return element;
}

function render(letter) {
  const c = letter.content;
  document.title = letter.title + " · Job Desk";
  paper.innerHTML = "";

  add(paper, "h1", "", c.header.name);
  add(paper, "p", "paper-contact", [c.header.location, c.header.phone, c.header.email,
    c.header.linkedin].filter(Boolean).join("  |  "));

  add(paper, "p", "letter-date", c.date);
  add(paper, "p", "letter-to", "Hiring Manager\n" + c.company);
  if (c.role) add(paper, "p", "letter-re", "Re: Application for " + c.role);

  add(paper, "p", "", c.greeting);
  // Older letters had a fixed opening and closing line; new ones don't
  if (c.opening) add(paper, "p", "letter-body", c.opening);
  c.paragraphs.forEach(function (text) { add(paper, "p", "letter-body", text); });
  if (c.closing) add(paper, "p", "letter-body", c.closing);
  add(paper, "p", "letter-signoff", c.signoff + "\n\n" + c.header.name);

  renderNotes(letter.checks || {});
}

// Below the paper, for you only (never printed): the "ATS and relevance
// summary" from your cover letter prompt, calculated by Job Desk (ats.py)
function renderNotes(checks) {
  const notes = document.getElementById("notes");
  notes.innerHTML = "";
  const ats = checks.ats;

  if (ats) {
    add(notes, "h3", "ats-title", "ATS & quality check");
    const tiles = add(notes, "div", "ats-tiles");
    tile(tiles, ats.overall + "/100", "Overall");
    tile(tiles, ats.matchScore === null ? "–" : ats.matchScore + "%", "Your matching keywords used",
      "Of the job's keywords you have");
    const passed = ats.qualityChecks.filter(function (c) { return c.ok; }).length;
    tile(tiles, passed + "/" + ats.qualityChecks.length, "Quality checks");
    tile(tiles, String(ats.wordCount), "Words", "Target 250–350");

    if (ats.keywords.length) {
      add(notes, "h4", "", "Keywords the job asks for");
      const list = add(notes, "ul", "ats-list");
      ats.keywords.forEach(function (k) {
        const status = { found: "found", could: "worded", gap: "gap" }[k.status];
        const item = add(list, "li", "ats-" + status);
        add(item, "span", "ats-icon", { found: "✓", could: "⚠", gap: "✕" }[k.status]);
        const body = add(item, "div");
        const head = add(body, "div", "ats-skill", k.skill);
        if (k.critical) add(head, "span", "ats-must", "Must have");
        add(body, "div", "ats-detail", {
          found: "In the letter " + k.letterCount + "×.",
          could: "In your profile but not the letter. Worth a mention if it's one of your strongest matches (job says “" + k.jobSays + "”).",
          gap: "Not in your profile, so never claimed. Lean on transferable experience instead.",
        }[k.status]);
      });
    }

    add(notes, "h4", "", "Quality checklist");
    const list = add(notes, "ul", "ats-list");
    ats.qualityChecks.forEach(function (c) {
      const item = add(list, "li", c.ok ? "ats-found" : "ats-gap");
      add(item, "span", "ats-icon", c.ok ? "✓" : "✕");
      const body = add(item, "div");
      add(body, "div", "ats-detail-strong", c.text);
      if (c.fix) add(body, "div", "ats-detail", c.fix);
    });
  }

  const openings = checks.alternativeOpenings || [];
  if (openings.length) {
    add(notes, "h4", "", "Alternative openings");
    const list = add(notes, "ul", "ats-list");
    openings.forEach(function (o) {
      const status = { ok: "found", warning: "worded", error: "gap" }[o.status] || "worded";
      const item = add(list, "li", "ats-" + status);
      add(item, "span", "ats-icon", { found: "✓", worded: "⚠", gap: "✕" }[status]);
      const body = add(item, "div");
      add(body, "div", "ats-detail-strong", o.style);
      add(body, "div", "", o.text);
      (o.issues || []).forEach(function (issue) { add(body, "div", "ats-detail", issue); });
    });
  }

  const points = checks.talkingPoints || [];
  if (points.length) {
    add(notes, "h4", "", "Talking points for the interview");
    const list = add(notes, "ul");
    points.forEach(function (p) { add(list, "li", "", p); });
  }

  add(notes, "h4", "", "Gaps");
  const gapList = add(notes, "ul");
  const gaps = checks.gaps || [];
  (gaps.length ? gaps : ["None listed."]).forEach(function (g) { add(gapList, "li", "", g); });

  add(notes, "p", "manual-note", checks.auto
    ? "Instant draft: your profile's own sentences, nothing added. For a more persuasive letter, use Write with Claude on the Resume page."
    : "Gaps stay gaps: an honest letter beats an invented one.");
}

function tile(parent, value, label, hint) {
  const t = add(parent, "div", "ats-tile");
  add(t, "strong", "", value);
  add(t, "span", "", label);
  if (hint) add(t, "small", "", hint);
}

document.getElementById("download-pdf").href = "/api/cover-letters/" + letterId + ".pdf";

document.getElementById("copy-text").addEventListener("click", async function () {
  await navigator.clipboard.writeText(paper.innerText);
  const note = document.getElementById("copied-note");
  note.hidden = false;
  setTimeout(function () { note.hidden = true; }, 2000);
});

async function start() {
  try {
    render(await api("GET", "/api/cover-letters/" + letterId));
  } catch (error) {
    paper.textContent = error.message;
  }
}

start();
