/* =========================================================
   Job Desk - dashboard page logic
   1. Ask the server for the numbers  (GET /api/stats)
   2. Fill in the headline numbers
   3. Draw two simple bar charts using plain HTML boxes
   4. List applications that need a follow-up
   No chart library needed: each bar is just a <div> whose
   width or height is set as a percentage.
   ========================================================= */

const STATUSES = ["Saved", "Applied", "Interview", "Offer", "Rejected"];
const tooltip = document.getElementById("tooltip");


// ---------- Tooltip (the little box that appears on hover) ----------

// Make an element show `text` in the tooltip on mouse hover or keyboard focus
function attachTooltip(element, text) {
  element.tabIndex = 0;                 // reachable with the Tab key
  element.setAttribute("aria-label", text); // read out by screen readers

  function show() {
    tooltip.textContent = text;
    tooltip.hidden = false;
    const box = element.getBoundingClientRect();
    // Position above the element, centered
    tooltip.style.left = (box.left + box.width / 2 + window.scrollX) + "px";
    tooltip.style.top = (box.top + window.scrollY - 8) + "px";
  }
  function hide() {
    tooltip.hidden = true;
  }

  element.addEventListener("mouseenter", show);
  element.addEventListener("focus", show);
  element.addEventListener("mouseleave", hide);
  element.addEventListener("blur", hide);
}


// ---------- Headline numbers ----------

function renderHeadlines(stats) {
  document.getElementById("stat-total").textContent = stats.total;
  document.getElementById("stat-sent").textContent = stats.sent;
  document.getElementById("stat-offers").textContent = stats.offers;
  // interviewRate is null when nothing has been sent yet
  document.getElementById("stat-rate").textContent =
    stats.interviewRate === null ? "–" : stats.interviewRate + "%";
}


// ---------- Chart 1: jobs by status (horizontal bars) ----------

function renderStatusChart(byStatus) {
  const chart = document.getElementById("status-chart");
  chart.innerHTML = "";

  // The longest bar fills the track; the rest are scaled to it
  const biggest = Math.max(1, ...STATUSES.map(function (s) { return byStatus[s]; }));

  STATUSES.forEach(function (status) {
    const count = byStatus[status];

    const row = document.createElement("div");
    row.className = "hbar-row";

    // Label: the same colored badge as the tracker table
    const label = document.createElement("span");
    label.className = "badge badge-" + status;
    label.textContent = status;

    // Track (the full-width gray lane) holding the bar
    const track = document.createElement("div");
    track.className = "hbar-track";
    const bar = document.createElement("div");
    bar.className = "hbar";
    bar.style.width = (count / biggest) * 100 + "%";
    track.appendChild(bar);
    attachTooltip(track, status + ": " + count + (count === 1 ? " job" : " jobs"));

    const value = document.createElement("span");
    value.className = "hbar-value";
    value.textContent = count;

    row.appendChild(label);
    row.appendChild(track);
    row.appendChild(value);
    chart.appendChild(row);
  });
}


// ---------- Chart 2: applications per week (vertical bars) ----------

// "2026-12-07" -> "7 Dec"
function shortDate(isoDate) {
  const d = new Date(isoDate + "T00:00:00");
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function renderWeekChart(weeks) {
  const chart = document.getElementById("week-chart");
  const table = document.getElementById("week-table");
  chart.innerHTML = "";
  table.innerHTML = "";

  const biggest = Math.max(1, ...weeks.map(function (w) { return w.count; }));

  weeks.forEach(function (week, index) {
    // A column = the hover area (full height) + the bar + the date label
    const column = document.createElement("div");
    column.className = "vbar-column";

    const area = document.createElement("div");
    area.className = "vbar-area";
    const bar = document.createElement("div");
    bar.className = "vbar";
    bar.style.height = (week.count / biggest) * 100 + "%";
    area.appendChild(bar);

    const isThisWeek = index === weeks.length - 1;
    const weekName = isThisWeek ? "This week" : "Week of " + shortDate(week.weekStart);
    attachTooltip(area, weekName + ": " + week.count +
      (week.count === 1 ? " application" : " applications"));

    const label = document.createElement("div");
    label.className = "vbar-label";
    label.textContent = isThisWeek ? "This wk" : shortDate(week.weekStart);

    column.appendChild(area);
    column.appendChild(label);
    chart.appendChild(column);

    // Same data as a table row
    const tr = document.createElement("tr");
    const c1 = document.createElement("td");
    c1.textContent = shortDate(week.weekStart);
    const c2 = document.createElement("td");
    c2.textContent = week.count;
    tr.appendChild(c1);
    tr.appendChild(c2);
    table.appendChild(tr);
  });
}


// ---------- Follow-up list ----------

function renderFollowUp(stats) {
  const list = document.getElementById("follow-up-list");
  const note = document.getElementById("follow-up-note");
  list.innerHTML = "";

  if (stats.followUp.length === 0) {
    note.textContent = "Nothing yet. Applications still at \"Applied\" after " +
      stats.followUpAfterDays + " days will show up here.";
    return;
  }

  note.textContent = "Still at \"Applied\" after " + stats.followUpAfterDays +
    "+ days. Consider a polite follow-up email.";

  stats.followUp.forEach(function (job) {
    const item = document.createElement("li");
    const name = document.createElement("strong");
    name.textContent = job.company;
    const detail = document.createElement("span");
    detail.textContent = " · " + job.role + " · applied " + job.dateApplied;
    const wait = document.createElement("span");
    wait.className = "wait";
    wait.textContent = job.daysWaiting + " days";
    item.appendChild(name);
    item.appendChild(detail);
    item.appendChild(wait);
    list.appendChild(item);
  });
}


// ---------- Upcoming interviews ----------

function renderInterviews(interviews) {
  const list = document.getElementById("interview-list");
  const note = document.getElementById("interview-note");
  list.innerHTML = "";

  if (interviews.length === 0) {
    note.textContent = "None scheduled. Add interviews from a job's Details on the Tracker.";
    return;
  }
  note.textContent = "";

  interviews.forEach(function (interview) {
    const when = new Date(interview.startsAt);
    const item = document.createElement("li");

    const name = document.createElement("strong");
    name.textContent = interview.company;
    const detail = document.createElement("span");
    detail.textContent = " · " + interview.role +
      (interview.kind ? " · " + interview.kind : "");

    // "in 3 days" / "today" / "tomorrow"
    const days = Math.round((new Date(when.toDateString()) - new Date(new Date().toDateString())) / 864e5);
    const relative = days === 0 ? "Today" : days === 1 ? "Tomorrow" : "In " + days + " days";
    const time = document.createElement("span");
    time.className = "wait";
    time.textContent = relative + ", " + when.toLocaleDateString("en-GB", {
      weekday: "short", day: "numeric", month: "short",
    }) + " " + when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

    const calendar = document.createElement("a");
    calendar.className = "btn btn-small";
    calendar.textContent = "Add to calendar";
    calendar.href = "/api/interviews/" + interview.id + ".ics";

    item.appendChild(name);
    item.appendChild(detail);
    item.appendChild(time);
    item.appendChild(calendar);
    list.appendChild(item);
  });
}


// ---------- Skills in demand ----------

function renderSkills(report) {
  const chart = document.getElementById("skills-chart");
  const note = document.getElementById("skills-note");
  chart.innerHTML = "";

  if (report.jobsAnalysed === 0 || report.skills.length === 0) {
    note.textContent = "Not enough data yet. Save some jobs from Job Search (their full " +
      "descriptions are used) and this fills in.";
    return;
  }

  const gaps = report.skills.filter(function (s) { return !s.youHaveIt; }).slice(0, 3)
    .map(function (s) { return s.skill; });
  note.textContent = "Based on " + report.jobsAnalysed + " job descriptions relevant to you." +
    (gaps.length ? " Most-requested skills not in your profile: " + gaps.join(", ") + "." : "") +
    (report.profileFilled ? "" : " Fill in your master profile so Job Desk knows what you have.");

  const top = report.skills.slice(0, 15);
  const biggest = Math.max(1, ...top.map(function (s) { return s.jobs; }));

  top.forEach(function (skill) {
    const row = document.createElement("div");
    row.className = "skill-row";

    const name = document.createElement("span");
    name.className = "skill-name";
    name.textContent = skill.skill;

    const track = document.createElement("div");
    track.className = "hbar-track";
    const bar = document.createElement("div");
    bar.className = "hbar";
    bar.style.width = (skill.jobs / biggest) * 100 + "%";
    track.appendChild(bar);
    attachTooltip(track, skill.skill + ": in " + skill.jobs + " of " +
      report.jobsAnalysed + " jobs (" + skill.share + "%)");

    const count = document.createElement("span");
    count.className = "hbar-value";
    count.textContent = skill.jobs;

    // Text, not just color, says whether you have it
    const have = document.createElement("span");
    have.className = skill.youHaveIt ? "skill-have" : "skill-gap";
    have.textContent = skill.youHaveIt ? "✓ You have it" : "Gap";

    row.appendChild(name);
    row.appendChild(track);
    row.appendChild(count);
    row.appendChild(have);
    chart.appendChild(row);
  });
}


// ---------- Start ----------

async function start() {
  try {
    const stats = await api("GET", "/api/stats");
    renderHeadlines(stats);
    renderStatusChart(stats.byStatus);
    renderWeekChart(stats.weeks);
    renderFollowUp(stats);
    renderInterviews(await api("GET", "/api/interviews?upcoming=1"));
    renderSkills(await api("GET", "/api/skills-report"));
  } catch (error) {
    const banner = document.getElementById("error-message");
    banner.textContent = error.message;
    banner.hidden = false;
  }
}

start();
