/* =========================================================
   Job Desk - the dashboard cards on the home page
   (the Applications list below them is app.js)

   refreshDashboard() asks the server for the numbers and
   redraws every card. app.js calls it whenever your jobs
   change, so the cards always match the list.
   ========================================================= */

const STATUSES = ["Saved", "Applied", "Interview", "Offer", "Rejected"];
const tooltip = document.getElementById("tooltip");

function $(id) {
  return document.getElementById(id);
}

function el(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// A status colour, read from style.css (--s-Applied etc.)
function statusColour(status) {
  return getComputedStyle(document.documentElement).getPropertyValue("--s-" + status).trim();
}

// "Bank Islam Malaysia" -> "BI"
function initials(name) {
  const words = (name || "?").replace(/[^A-Za-z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  return ((words[0] || "?").charAt(0) + (words[1] || "").charAt(0)).toUpperCase();
}


// ---------- Tooltip (hover or keyboard focus) ----------

function attachTooltip(element, text) {
  element.tabIndex = 0;
  element.setAttribute("aria-label", text);
  function show() {
    tooltip.textContent = text;
    tooltip.hidden = false;
    const box = element.getBoundingClientRect();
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


// ---------- Headline chips under the title ----------

function renderChips(stats, interviews) {
  const box = $("stat-chips");
  box.innerHTML = "";
  function chip(value, label) {
    const c = el("span", "chip");
    c.appendChild(el("strong", "", String(value)));
    c.appendChild(document.createTextNode(label));
    box.appendChild(c);
  }
  chip(stats.total, stats.total === 1 ? "job" : "jobs");
  chip(stats.sent, "applied");
  chip(stats.interviewRate === null ? "–" : stats.interviewRate + "%", "interview rate");
  chip(stats.offers, stats.offers === 1 ? "offer" : "offers");
  if (interviews.length) {
    chip(interviews[0].company, "next interview, " + friendlyDateTime(interviews[0].startsAt));
  }
}


// ---------- Donut: applications by status ----------

function renderDonut(byStatus, total) {
  const svg = $("donut");
  const radius = 76;
  const width = 22;
  const circumference = 2 * Math.PI * radius;
  const gap = total > 1 ? 3 : 0; // thin white gap between slices
  svg.innerHTML = "";
  $("donut-total").textContent = total;

  function ring(colour) {
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", 100);
    circle.setAttribute("cy", 100);
    circle.setAttribute("r", radius);
    circle.setAttribute("fill", "none");
    circle.setAttribute("stroke", colour);
    circle.setAttribute("stroke-width", width);
    return circle;
  }

  // Empty lane, so the ring shows even with no jobs
  svg.appendChild(ring("#eceef3"));

  let offset = 0;
  STATUSES.forEach(function (status) {
    const count = byStatus[status] || 0;
    if (!count) return;
    const length = (count / total) * circumference;
    const slice = ring(statusColour(status));
    slice.classList.add("donut-slice");
    slice.setAttribute("stroke-dasharray", Math.max(length - gap, 1) + " " + circumference);
    slice.setAttribute("stroke-dashoffset", -offset);
    slice.setAttribute("transform", "rotate(-90 100 100)"); // start at 12 o'clock
    attachTooltip(slice, status + ": " + count + " (" + Math.round(count / total * 100) + "%)");
    svg.appendChild(slice);
    offset += length;
  });

  // Legend: colour dot + word + number (never colour alone)
  const legend = $("donut-legend");
  legend.innerHTML = "";
  STATUSES.forEach(function (status) {
    const item = el("span");
    const dot = el("i");
    dot.style.background = statusColour(status);
    item.appendChild(dot);
    item.appendChild(document.createTextNode(status + ": "));
    item.appendChild(el("b", "", String(byStatus[status] || 0)));
    legend.appendChild(item);
  });
}


// ---------- Bars: applications per week ----------

function shortDate(isoDate) {
  return new Date(isoDate + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function renderWeeks(weeks) {
  const chart = $("wk-chart");
  const labels = $("wk-labels");
  const table = $("wk-table");
  chart.innerHTML = labels.innerHTML = table.innerHTML = "";

  const biggest = Math.max(1, ...weeks.map(function (w) { return w.count; }));
  const total = weeks.reduce(function (sum, w) { return sum + w.count; }, 0);
  const peak = weeks.reduce(function (best, w) { return w.count > best.count ? w : best; }, weeks[0]);
  $("wk-note").textContent = total === 0 ? "No applications sent in the last 8 weeks."
    : total + " sent in 8 weeks · busiest: " + peak.count + " in the week of " + shortDate(peak.weekStart);

  weeks.forEach(function (week, i) {
    const isLast = i === weeks.length - 1;
    const column = el("div", "wk-col");
    const bar = el("div", "wk-bar");
    bar.style.height = (week.count / biggest) * 100 + "%";
    column.appendChild(bar);
    attachTooltip(column, (isLast ? "This week" : "Week of " + shortDate(week.weekStart)) + ": " +
      week.count + (week.count === 1 ? " application" : " applications"));
    chart.appendChild(column);
    // Label every other week (and this week) so the dates don't crowd
    const label = isLast ? "Now" : (i % 2 === 1 ? "" : shortDate(week.weekStart));
    labels.appendChild(el("span", "", label));

    const row = el("tr");
    row.appendChild(el("td", "", shortDate(week.weekStart)));
    row.appendChild(el("td", "", String(week.count)));
    table.appendChild(row);
  });
}


// ---------- Progress bars: skills in demand ----------

function renderSkills(report) {
  const list = $("skills-list");
  const note = $("skills-note");
  list.innerHTML = "";

  if (report.jobsAnalysed === 0 || report.skills.length === 0) {
    note.textContent = "Save jobs from Job Search to see which skills employers ask for.";
    return;
  }
  note.textContent = "Share of " + report.jobsAnalysed + " relevant job ads mentioning each skill." +
    (report.profileFilled ? "" : " Fill in your profile so Job Desk knows what you have.");

  report.skills.slice(0, 6).forEach(function (skill) {
    const row = el("div", "sk-row");
    const top = el("div", "sk-top");
    top.appendChild(el("span", "", skill.skill));
    const numbers = el("span", "sk-numbers");
    numbers.appendChild(el("b", "", skill.jobs + " jobs"));
    numbers.appendChild(document.createTextNode("  |  " + skill.share + "%  ·  "));
    // Text, not colour, says whether you have it
    numbers.appendChild(el("span", skill.youHaveIt ? "tag-have" : "tag-gap",
      skill.youHaveIt ? "✓ You have it" : "Gap"));
    top.appendChild(numbers);
    row.appendChild(top);

    const track = el("div", "sk-track");
    const fill = el("div", "sk-fill");
    fill.style.width = skill.share + "%";
    track.appendChild(fill);
    attachTooltip(track, skill.skill + ": in " + skill.jobs + " of " + report.jobsAnalysed +
      " jobs (" + skill.share + "%)");
    row.appendChild(track);
    list.appendChild(row);
  });
}


// ---------- Interviews ----------

function renderInterviews(interviews) {
  const list = $("interview-list");
  list.innerHTML = "";
  if (interviews.length === 0) {
    list.appendChild(el("p", "quiet", "None scheduled. Add one from a job's Details."));
    return;
  }
  interviews.slice(0, 3).forEach(function (interview) {
    const card = el("div", "mini");
    const row = el("div", "mini-row");
    const body = el("div");
    body.appendChild(el("div", "mini-label", "Interview" + (interview.kind ? " · " + interview.kind : "")));
    body.appendChild(el("div", "mini-title", interview.company));
    body.appendChild(el("div", "mini-text", interview.role));
    body.appendChild(el("div", "mini-when", friendlyDateTime(interview.startsAt)));
    row.appendChild(body);
    const calendar = el("a", "icon-btn", "↗");
    calendar.href = "/api/interviews/" + interview.id + ".ics";
    calendar.title = "Add to calendar";
    row.appendChild(calendar);
    card.appendChild(row);
    list.appendChild(card);
  });
}


// ---------- Follow-ups ----------

function renderFollowUps(stats) {
  const list = $("follow-list");
  list.innerHTML = "";
  if (stats.followUp.length === 0) {
    list.appendChild(el("p", "quiet", "Nothing to follow up. Applications waiting " +
      stats.followUpAfterDays + "+ days show here."));
    return;
  }
  stats.followUp.slice(0, 3).forEach(function (job) {
    const card = el("div", "mini");
    const row = el("div", "mini-row");
    row.appendChild(el("div", "avatar", initials(job.company)));
    const body = el("div");
    body.appendChild(el("div", "mini-title", job.company));
    body.appendChild(el("div", "mini-text", "Applied " + job.daysWaiting + " days ago · " + job.role));
    const email = el("a", "btn btn-small", "Email ›");
    email.href = "/apply?job=" + job.id;
    body.appendChild(email);
    row.appendChild(body);
    card.appendChild(row);
    list.appendChild(card);
  });
}


// ---------- Top matches from Job Search ----------

async function renderMatches() {
  const list = $("match-list");
  const found = await api("GET", "/api/found-jobs?state=new");
  const seen = new Set();
  const top = found
    .filter(function (job) { return job.stillListed && job.score >= 50; })
    .sort(function (a, b) { return b.score - a.score; })
    .filter(function (job) {
      const key = (job.title + "|" + job.company).toLowerCase();
      if (seen.has(key)) return false; // same job listed twice
      seen.add(key);
      return true;
    })
    .slice(0, 4);

  list.innerHTML = "";
  if (top.length === 0) {
    list.appendChild(el("p", "quiet", "No new matches. Open Job Search to check for more."));
    return;
  }
  top.forEach(function (job, i) {
    const card = el("div", "match tone-" + (i % 4));
    const head = el("div", "match-top");
    head.appendChild(el("div", "logo-dot", initials(job.company)));
    const save = el("button", "check-btn", "✓");
    save.type = "button";
    save.title = "Save to your applications";
    save.setAttribute("aria-label", "Save " + job.title + " to your applications");
    save.addEventListener("click", async function () {
      save.disabled = true;
      try {
        await api("POST", "/api/found-jobs/" + job.id + "/save");
        await loadJobs();        // app.js: the list below gets the new job
        await renderMatches();   // show the next best match
      } catch (error) {
        alert(error.message);
        save.disabled = false;
      }
    });
    head.appendChild(save);
    card.appendChild(head);

    const title = el(job.url ? "a" : "div", "match-title", job.title);
    if (job.url) {
      title.href = job.url;
      title.target = "_blank";
      title.rel = "noopener noreferrer";
    }
    card.appendChild(title);
    card.appendChild(el("div", "match-meta", job.company +
      (job.location ? " · " + job.location : "")));
    card.appendChild(el("span", "score-chip", "Match " + job.score));
    list.appendChild(card);
  });
}


// ---------- Everything ----------

async function refreshDashboard() {
  try {
    const results = await Promise.all([
      api("GET", "/api/stats"),
      api("GET", "/api/interviews?upcoming=1"),
      api("GET", "/api/skills-report"),
    ]);
    const stats = results[0];
    renderChips(stats, results[1]);
    renderDonut(stats.byStatus, stats.total);
    renderWeeks(stats.weeks);
    renderInterviews(results[1]);
    renderFollowUps(stats);
    renderSkills(results[2]);
  } catch (error) {
    const banner = $("error-message");
    banner.textContent = error.message;
    banner.hidden = false;
  }
}

renderMatches().catch(function () { /* the cards still work without it */ });
