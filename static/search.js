/* =========================================================
   Job Desk - job search page logic
   1. Show the companies you watch, and check the ones that
      haven't been checked recently (one at a time).
   2. Show the jobs found, best matches first.
   3. Save a job to your tracker, or dismiss it.
   4. Edit the words used to calculate match scores.
   The api() helper comes from api.js.
   ========================================================= */

const CHECK_EVERY_HOURS = 12;

const SYSTEM_NAMES = {
  oracle: "Oracle",
  successfactors: "SuccessFactors",
  greenhouse: "Greenhouse",
  lever: "Lever",
  hiredly: "Hiredly",
  manual: "Manual",
};

const PREF_KEYS = ["roleKeywords", "levelKeywords", "skillKeywords", "seniorTitles",
                   "locations", "stretchKeywords", "excludeKeywords"];

let companies = [];
let foundJobs = [];
let checking = false; // true while a check is running, to avoid doubles


// ---------- Small helpers ----------

function el(tag, className, text) {
  // Create an element in one line. Text goes in via textContent (safe).
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function button(label, className, onClick) {
  const b = el("button", "btn btn-small " + (className || ""), label);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function isSafeLink(link) {
  return typeof link === "string" &&
    (link.startsWith("http://") || link.startsWith("https://"));
}

// "2026-12-10T14:30:00" -> "10 Dec, 14:30"
function friendlyTime(isoText) {
  if (!isoText) return "Never";
  const d = new Date(isoText);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) +
    ", " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

function hoursSince(isoText) {
  if (!isoText) return Infinity;
  return (Date.now() - new Date(isoText).getTime()) / 36e5; // 36e5 ms = 1 hour
}


// ---------- 1. Companies ----------

async function loadCompanies() {
  companies = await api("GET", "/api/companies");
  renderCompanies();
}

function renderCompanies() {
  const list = document.getElementById("company-list");
  list.innerHTML = "";

  companies.forEach(function (company) {
    const row = el("tr");

    const nameCell = el("td");
    nameCell.appendChild(el("strong", "", company.name));
    if (company.lastError) {
      nameCell.appendChild(el("div", "row-error", company.lastError));
    }
    row.appendChild(nameCell);

    const systemCell = el("td");
    systemCell.appendChild(el("span", "badge badge-system", SYSTEM_NAMES[company.source] || company.source));
    row.appendChild(systemCell);

    row.appendChild(el("td", "", company.source === "manual" ? "—" : friendlyTime(company.lastChecked)));

    const counts = company.source === "manual" ? "—"
      : company.openJobs + (company.newJobs ? " (" + company.newJobs + " new)" : "");
    row.appendChild(el("td", "", counts));

    const actions = el("td", "actions");
    if (company.source !== "manual") {
      actions.appendChild(button("Check now", "", function () {
        checkCompanies([company]);
      }));
    }
    if (isSafeLink(company.careersUrl)) {
      const link = el("a", "btn btn-small", "Open site");
      link.href = company.careersUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      actions.appendChild(link);
    }
    actions.appendChild(button("Remove", "btn-danger", function () {
      removeCompany(company);
    }));
    row.appendChild(actions);

    list.appendChild(row);
  });
}

// Check companies one after another, showing progress as we go
async function checkCompanies(toCheck) {
  if (checking || toCheck.length === 0) return;
  checking = true;
  const progress = document.getElementById("check-progress");
  const checkAll = document.getElementById("check-all");
  checkAll.disabled = true;
  progress.hidden = false;

  let totalNew = 0;
  for (let i = 0; i < toCheck.length; i++) {
    const company = toCheck[i];
    progress.textContent = "Checking " + company.name + " (" + (i + 1) + " of " +
      toCheck.length + ")…";
    try {
      const result = await api("POST", "/api/companies/" + company.id + "/check");
      totalNew += result.new || 0;
    } catch (error) {
      console.error(company.name, error);
    }
  }

  progress.textContent = "Done. " + totalNew + " new job" + (totalNew === 1 ? "" : "s") + " found.";
  checking = false;
  checkAll.disabled = false;
  await loadCompanies();
  await loadFoundJobs();
}

// Companies that are automatic and haven't been checked in CHECK_EVERY_HOURS
function companiesDueForCheck() {
  return companies.filter(function (c) {
    return c.source !== "manual" && hoursSince(c.lastChecked) >= CHECK_EVERY_HOURS;
  });
}

async function removeCompany(company) {
  if (!confirm("Stop watching " + company.name + "? Its found jobs will be removed too " +
               "(jobs already in your tracker stay).")) return;
  try {
    await api("DELETE", "/api/companies/" + company.id);
    await loadCompanies();
    await loadFoundJobs();
  } catch (error) {
    alert(error.message);
  }
}

document.getElementById("check-all").addEventListener("click", function () {
  checkCompanies(companies.filter(function (c) { return c.source !== "manual"; }));
});

document.getElementById("company-form").addEventListener("submit", async function (event) {
  event.preventDefault();
  const submit = document.getElementById("company-submit");
  const sourceValue = document.getElementById("company-source").value;
  submit.disabled = true;
  submit.textContent = sourceValue === "auto" ? "Detecting…" : "Adding…";
  try {
    const company = await api("POST", "/api/companies", {
      name: document.getElementById("company-name").value.trim(),
      careersUrl: document.getElementById("company-url").value.trim(),
      source: sourceValue,
    });
    event.target.reset();
    await loadCompanies();
    if (company.source === "manual") {
      alert(company.name + " was added as Manual: Job Desk couldn't find a job list it " +
            "can read automatically at that address.");
    } else {
      checkCompanies([company]);
    }
  } catch (error) {
    alert(error.message);
  } finally {
    submit.disabled = false;
    submit.textContent = "Add company";
  }
});


// ---------- 2. Found jobs ----------

async function loadFoundJobs() {
  const state = document.getElementById("found-state").value;
  foundJobs = await api("GET", "/api/found-jobs?state=" + state);
  renderFoundJobs();
}

function scoreClass(score) {
  if (score >= 50) return "score score-high";
  if (score >= 30) return "score score-mid";
  return "score score-low";
}

function renderFoundJobs() {
  const list = document.getElementById("found-list");
  const empty = document.getElementById("found-empty");
  const state = document.getElementById("found-state").value;
  const minScore = Number(document.getElementById("found-min-score").value);
  const searchText = document.getElementById("found-search").value.trim().toLowerCase();
  list.innerHTML = "";

  const visible = foundJobs.filter(function (job) {
    return job.score >= minScore &&
      (searchText === "" || (job.title + " " + job.company).toLowerCase().includes(searchText));
  });

  visible.forEach(function (job) {
    const item = el("li", "found-item");

    item.appendChild(el("div", scoreClass(job.score), String(job.score)));

    const body = el("div", "found-body");
    const title = el("a", "found-title", job.title);
    if (isSafeLink(job.url)) {
      title.href = job.url;
      title.target = "_blank";
      title.rel = "noopener noreferrer";
    }
    body.appendChild(title);

    const meta = [job.company, job.location || "Location not given"];
    if (job.postedDate) meta.push("posted " + job.postedDate);
    if (job.via) meta.push("via " + job.via.split(" · ")[0]); // e.g. "via Hiredly"
    body.appendChild(el("div", "found-meta", meta.join(" · ")));

    // "Why this score?" - expandable list of reasons
    const why = el("details", "found-why");
    why.appendChild(el("summary", "", "Why this score?"));
    const reasons = el("ul");
    job.reasons.forEach(function (reason) {
      reasons.appendChild(el("li", "", reason));
    });
    why.appendChild(reasons);
    if (job.description) {
      why.appendChild(el("p", "found-description", job.description));
    }
    body.appendChild(why);
    item.appendChild(body);

    const actions = el("div", "found-actions");
    if (state === "new") {
      actions.appendChild(button("Save to tracker", "btn-save", function () {
        foundJobAction(job, "save");
      }));
      actions.appendChild(button("Dismiss", "", function () {
        foundJobAction(job, "dismiss");
      }));
    } else if (state === "dismissed") {
      actions.appendChild(button("Restore", "", function () {
        foundJobAction(job, "restore");
      }));
    } else {
      actions.appendChild(el("span", "stat-note", "In your tracker"));
    }
    item.appendChild(actions);

    list.appendChild(item);
  });

  document.getElementById("found-count").textContent =
    "(" + visible.length + (visible.length !== foundJobs.length ? " of " + foundJobs.length : "") + ")";

  if (visible.length === 0) {
    empty.textContent = foundJobs.length === 0
      ? "Nothing here yet."
      : "No jobs match these filters. Try \"Everything\".";
    empty.hidden = false;
  } else {
    empty.hidden = true;
  }
}

async function foundJobAction(job, action) {
  try {
    await api("POST", "/api/found-jobs/" + job.id + "/" + action);
    // Remove it from the current list without reloading everything
    foundJobs = foundJobs.filter(function (j) { return j.id !== job.id; });
    renderFoundJobs();
    loadCompanies(); // update the "new" counts
  } catch (error) {
    alert(error.message);
  }
}

document.getElementById("found-state").addEventListener("change", loadFoundJobs);
document.getElementById("found-min-score").addEventListener("change", renderFoundJobs);
document.getElementById("found-search").addEventListener("input", renderFoundJobs);


// ---------- 3. Match score settings ----------

async function loadPreferences() {
  const prefs = await api("GET", "/api/preferences");
  PREF_KEYS.forEach(function (key) {
    document.getElementById("pref-" + key).value = (prefs[key] || []).join(", ");
  });
  document.getElementById("pref-maxYears").value = prefs.maxYears;
}

document.getElementById("prefs-form").addEventListener("submit", async function (event) {
  event.preventDefault();
  const prefs = {};
  PREF_KEYS.forEach(function (key) {
    prefs[key] = document.getElementById("pref-" + key).value.split(",");
  });
  prefs.maxYears = document.getElementById("pref-maxYears").value;
  try {
    await api("PUT", "/api/preferences", prefs);
    await loadPreferences();
    await loadFoundJobs();
    alert("Saved. All scores were recalculated.");
  } catch (error) {
    alert(error.message);
  }
});


// ---------- Start ----------

async function start() {
  try {
    await loadCompanies();
    await loadFoundJobs();
    await loadPreferences();
    await checkCompanies(companiesDueForCheck());
  } catch (error) {
    const empty = document.getElementById("found-empty");
    empty.textContent = error.message;
    empty.hidden = false;
  }
}

start();
