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
  add(paper, "p", "", c.opening);
  c.paragraphs.forEach(function (text) { add(paper, "p", "", text); });
  add(paper, "p", "", c.closing);
  add(paper, "p", "letter-signoff", c.signoff + "\n\n" + c.header.name);

  // Below the paper: gaps (for you, never printed)
  const notes = document.getElementById("notes");
  notes.innerHTML = "";
  add(notes, "h3", "", "Gaps");
  const list = add(notes, "ul");
  const gaps = (letter.checks && letter.checks.gaps) || [];
  (gaps.length ? gaps : ["None listed."]).forEach(function (g) { add(list, "li", "", g); });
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
