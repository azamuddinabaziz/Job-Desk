"""
app.py - the Job Desk back end (the "server").

What it does:
  1. Serves the web pages in the static/ folder.
  2. Offers a small "API": web addresses the pages call to read and change
     jobs, e.g. GET /api/jobs returns every job as JSON.

How to run it (from the Job Desk folder, in the terminal):
    .venv/bin/python app.py
Then open http://localhost:8000 in your browser.
"""

import os
from datetime import date, datetime, timedelta, timezone

from flask import Flask, Response, jsonify, request, send_from_directory

import db
import matching
import skills
import sources
import tailor

# static_url_path="" means static/style.css is served at /style.css
app = Flask(__name__, static_folder="static", static_url_path="")

STATUSES = ["Saved", "Applied", "Interview", "Offer", "Rejected"]
FOLLOW_UP_AFTER_DAYS = 14  # "Applied" this long ago with no news -> follow up


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.route("/")
def tracker_page():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/dashboard")
def dashboard_page():
    return send_from_directory(app.static_folder, "dashboard.html")


@app.route("/search")
def search_page():
    return send_from_directory(app.static_folder, "search.html")


@app.route("/resume")
def resume_page():
    return send_from_directory(app.static_folder, "resume.html")


@app.route("/profile")
def profile_page():
    return send_from_directory(app.static_folder, "profile.html")


@app.route("/resume/view/<int:resume_id>")
def resume_view_page(resume_id):
    # resume-view.js reads the id from the address bar
    return send_from_directory(app.static_folder, "resume-view.html")


# ---------------------------------------------------------------------------
# Checking incoming data
# ---------------------------------------------------------------------------

def clean_job(data):
    """Check and tidy job data sent by the browser.

    Returns (job, None) if it's valid, or (None, "error message") if not.
    The browser form also checks some of this, but a server must never
    trust what it receives, so we check again here.
    """
    if not isinstance(data, dict):
        return None, "Expected a job object."

    job = {
        "company": str(data.get("company", "")).strip(),
        "role": str(data.get("role", "")).strip(),
        "link": str(data.get("link", "")).strip(),
        "dateApplied": str(data.get("dateApplied", "")).strip(),
        "status": str(data.get("status", "Saved")).strip(),
        "notes": str(data.get("notes", "")).strip(),
    }

    if not job["company"] or not job["role"]:
        return None, "Company and role are required."
    if job["status"] not in STATUSES:
        return None, "Status must be one of: " + ", ".join(STATUSES) + "."
    if job["link"] and not job["link"].startswith(("http://", "https://")):
        return None, "Job link must start with http:// or https://"
    if job["dateApplied"]:
        try:
            date.fromisoformat(job["dateApplied"])  # expects YYYY-MM-DD
        except ValueError:
            return None, "Date applied must look like 2026-12-10."

    return job, None


def error(message, status_code=400):
    """Send an error back to the browser as JSON."""
    return jsonify({"error": message}), status_code


# ---------------------------------------------------------------------------
# Jobs API
# ---------------------------------------------------------------------------

@app.get("/api/jobs")
def get_jobs():
    return jsonify(db.list_jobs())


@app.post("/api/jobs")
def add_job():
    job, problem = clean_job(request.get_json(silent=True))
    if problem:
        return error(problem)
    return jsonify(db.create_job(job)), 201  # 201 = "Created"


@app.put("/api/jobs/<int:job_id>")
def edit_job(job_id):
    job, problem = clean_job(request.get_json(silent=True))
    if problem:
        return error(problem)
    updated = db.update_job(job_id, job)
    if updated is None:
        return error("Job not found.", 404)
    return jsonify(updated)


@app.put("/api/jobs/<int:job_id>/description")
def edit_job_description(job_id):
    data = request.get_json(silent=True) or {}
    updated = db.update_job_description(job_id, str(data.get("description", "")).strip())
    if updated is None:
        return error("Job not found.", 404)
    return jsonify(updated)


@app.delete("/api/jobs/<int:job_id>")
def remove_job(job_id):
    if not db.delete_job(job_id):
        return error("Job not found.", 404)
    return jsonify({"deleted": job_id})


@app.post("/api/jobs/import")
def import_jobs():
    """Bring in jobs saved by version 1 (which stored them in the browser)."""
    data = request.get_json(silent=True)
    if not isinstance(data, list):
        return error("Expected a list of jobs.")

    imported, skipped = 0, 0
    for item in data:
        job, problem = clean_job(item)
        if problem:
            skipped += 1
        else:
            db.create_job(job)
            imported += 1
    return jsonify({"imported": imported, "skipped": skipped})


# ---------------------------------------------------------------------------
# Dashboard numbers
# ---------------------------------------------------------------------------

def start_of_week(day):
    """The Monday of the week that `day` falls in."""
    return day - timedelta(days=day.weekday())


@app.get("/api/stats")
def get_stats():
    jobs = db.list_jobs()
    today = date.today()

    # How many jobs are in each status
    by_status = {status: 0 for status in STATUSES}
    for job in jobs:
        by_status[job["status"]] = by_status.get(job["status"], 0) + 1

    # "Sent" = everything except jobs only saved for later
    sent = len(jobs) - by_status["Saved"]
    reached_interview = by_status["Interview"] + by_status["Offer"]
    interview_rate = round(100 * reached_interview / sent) if sent else None

    # Applications per week for the last 8 weeks (oldest week first)
    this_monday = start_of_week(today)
    weeks = [
        {"weekStart": (this_monday - timedelta(weeks=i)).isoformat(), "count": 0}
        for i in range(7, -1, -1)
    ]
    week_index = {w["weekStart"]: w for w in weeks}

    follow_up = []
    for job in jobs:
        if job["status"] == "Saved" or not job["dateApplied"]:
            continue
        applied_on = date.fromisoformat(job["dateApplied"])

        week = week_index.get(start_of_week(applied_on).isoformat())
        if week:
            week["count"] += 1

        days_waiting = (today - applied_on).days
        if job["status"] == "Applied" and days_waiting >= FOLLOW_UP_AFTER_DAYS:
            follow_up.append({**job, "daysWaiting": days_waiting})

    follow_up.sort(key=lambda j: j["daysWaiting"], reverse=True)  # longest wait first

    return jsonify({
        "total": len(jobs),
        "sent": sent,
        "offers": by_status["Offer"],
        "interviewRate": interview_rate,
        "byStatus": by_status,
        "weeks": weeks,
        "followUp": follow_up,
        "followUpAfterDays": FOLLOW_UP_AFTER_DAYS,
    })


# ---------------------------------------------------------------------------
# Job search: search preferences
# ---------------------------------------------------------------------------

PREFERENCE_KEYS = list(matching.DEFAULT_PREFERENCES.keys())


def get_preferences():
    # Start from the defaults, then apply anything you've saved. This way
    # a new keyword list added in a later version still has a value.
    saved = db.get_setting("preferences", {})
    return {**matching.DEFAULT_PREFERENCES, **saved}


def score(job):
    """Score one job using your current preferences."""
    return matching.score_job(job, get_preferences())


@app.get("/api/preferences")
def read_preferences():
    return jsonify(get_preferences())


@app.put("/api/preferences")
def write_preferences():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("Expected preferences.")

    cleaned = {}
    for key in PREFERENCE_KEYS:
        words = data.get(key, [])
        if not isinstance(words, list):
            return error("%s must be a list of words." % key)
        # lower-case, trimmed, no blanks, no duplicates
        cleaned[key] = list(dict.fromkeys(str(w).strip().lower() for w in words if str(w).strip()))

    db.set_setting("preferences", cleaned)
    db.rescore_found_jobs(score)  # update every score with the new keywords
    return jsonify(cleaned)


# ---------------------------------------------------------------------------
# Job search: companies
# ---------------------------------------------------------------------------

@app.get("/api/companies")
def get_companies():
    return jsonify(db.list_companies())


@app.post("/api/companies")
def add_company():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    url = str(data.get("careersUrl", "")).strip()
    source = str(data.get("source", "auto")).strip()

    if not name or not url:
        return error("Company name and careers URL are required.")
    if not url.startswith(("http://", "https://")):
        return error("Careers URL must start with http:// or https://")
    if source == "auto":
        source = sources.detect_source(url)  # may take a few seconds
    elif source not in sources.SOURCE_TYPES:
        return error("Unknown hiring system.")

    return jsonify(db.create_company(name, source, url)), 201


@app.delete("/api/companies/<int:company_id>")
def remove_company(company_id):
    if not db.delete_company(company_id):
        return error("Company not found.", 404)
    return jsonify({"deleted": company_id})


@app.post("/api/companies/<int:company_id>/check")
def check_company(company_id):
    """Visit one company's careers site now and store what's listed."""
    company = db.get_company(company_id)
    if company is None:
        return error("Company not found.", 404)

    try:
        jobs = sources.fetch_jobs(company["source"], company["careersUrl"])
    except sources.SourceError as problem:
        db.mark_company_checked(company_id, str(problem))
        return jsonify({"company": db.get_company(company_id), "error": str(problem)})

    new_count = db.save_found_jobs(company_id, jobs, score)
    db.mark_company_checked(company_id)
    return jsonify({
        "company": db.get_company(company_id),
        "found": len(jobs),
        "new": new_count,
    })


# ---------------------------------------------------------------------------
# Job search: found jobs
# ---------------------------------------------------------------------------

@app.get("/api/found-jobs")
def get_found_jobs():
    state = request.args.get("state", "new")
    if state not in ("new", "saved", "dismissed", "all"):
        return error("Unknown state.")
    return jsonify(db.list_found_jobs(state))


@app.post("/api/found-jobs/<int:found_id>/save")
def save_found_job(found_id):
    """Copy a found job into your tracker as "Saved"."""
    found = db.get_found_job(found_id)
    if found is None:
        return error("Job not found.", 404)
    if found["state"] == "saved":
        return error("Already in your tracker.")

    # Keep our own copy of the full description, in case the company
    # removes the posting later. If that fails, use the short summary.
    origin = db.get_found_job_origin(found_id)
    try:
        description = sources.fetch_description(
            origin["source"], origin["careers_url"], origin["url"], origin["external_id"])
    except sources.SourceError:
        description = ""
    description = description or found["description"]

    tracker_job = db.create_job({
        "description": description,
        "company": found["company"],
        "role": found["title"],
        "link": found["url"] if found["url"].startswith(("http://", "https://")) else "",
        "dateApplied": "",
        "status": "Saved",
        "notes": "Found on %s careers site. Location: %s. Match score: %d."
                 % (found["company"], found["location"] or "not given", found["score"]),
    })
    db.set_found_job_state(found_id, "saved", tracker_job["id"])
    return jsonify({"trackerJob": tracker_job})


@app.post("/api/found-jobs/<int:found_id>/<action>")
def change_found_job(found_id, action):
    states = {"dismiss": "dismissed", "restore": "new"}
    if action not in states:
        return error("Unknown action.", 404)
    if db.get_found_job(found_id) is None:
        return error("Job not found.", 404)
    db.set_found_job_state(found_id, states[action])
    return jsonify(db.get_found_job(found_id))


# ---------------------------------------------------------------------------
# Interviews
# ---------------------------------------------------------------------------

def clean_interview(data):
    """Check interview data from the browser. Returns (interview, error)."""
    if not isinstance(data, dict):
        return None, "Expected an interview."
    try:
        job_id = int(data.get("jobId"))
    except (TypeError, ValueError):
        return None, "Missing job."
    if db.get_job(job_id) is None:
        return None, "Job not found."

    starts_at = str(data.get("startsAt", "")).strip()[:16]  # YYYY-MM-DDTHH:MM
    try:
        datetime.strptime(starts_at, "%Y-%m-%dT%H:%M")
    except ValueError:
        return None, "Please choose the interview date and time."

    try:
        duration = int(data.get("durationMinutes") or 60)
    except ValueError:
        duration = 60

    return {
        "jobId": job_id,
        "startsAt": starts_at,
        "durationMinutes": max(5, min(duration, 600)),
        "kind": str(data.get("kind", "")).strip(),
        "location": str(data.get("location", "")).strip(),
        "interviewer": str(data.get("interviewer", "")).strip(),
        "notes": str(data.get("notes", "")).strip(),
    }, None


@app.get("/api/interviews")
def get_interviews():
    job_id = request.args.get("jobId", type=int)
    upcoming = request.args.get("upcoming") == "1"
    return jsonify(db.list_interviews(job_id, upcoming))


@app.post("/api/interviews")
def add_interview():
    interview, problem = clean_interview(request.get_json(silent=True))
    if problem:
        return error(problem)
    return jsonify(db.create_interview(interview)), 201


@app.delete("/api/interviews/<int:interview_id>")
def remove_interview(interview_id):
    if not db.delete_interview(interview_id):
        return error("Interview not found.", 404)
    return jsonify({"deleted": interview_id})


def ics_text(value):
    """Escape text for a calendar file (commas, semicolons, new lines)."""
    return (value.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


@app.get("/api/interviews/<int:interview_id>.ics")
def interview_calendar_file(interview_id):
    """A calendar file (.ics). Opening it adds the interview to Apple
    Calendar, Google Calendar or Outlook, with reminders 1 day and
    1 hour before."""
    interview = db.get_interview(interview_id)
    if interview is None:
        return error("Interview not found.", 404)

    # The time you typed is your Mac's local time; calendars want UTC ("Z")
    start = datetime.strptime(interview["startsAt"], "%Y-%m-%dT%H:%M").astimezone(timezone.utc)
    end = start + timedelta(minutes=interview["durationMinutes"])
    stamp = "%Y%m%dT%H%M%SZ"

    details = []
    if interview["kind"]:
        details.append(interview["kind"])
    if interview["interviewer"]:
        details.append("Interviewer: " + interview["interviewer"])
    if interview["notes"]:
        details.append(interview["notes"])

    title = "Interview: %s at %s" % (interview["role"], interview["company"])
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Job Desk//EN", "BEGIN:VEVENT",
        "UID:jobdesk-interview-%d@localhost" % interview_id,
        "DTSTAMP:" + datetime.now(timezone.utc).strftime(stamp),
        "DTSTART:" + start.strftime(stamp),
        "DTEND:" + end.strftime(stamp),
        "SUMMARY:" + ics_text(title),
        "LOCATION:" + ics_text(interview["location"]),
        "DESCRIPTION:" + ics_text("\n".join(details)),
        "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + ics_text(title),
        "TRIGGER:-P1D", "END:VALARM",
        "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + ics_text(title),
        "TRIGGER:-PT1H", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return Response(
        "\r\n".join(lines) + "\r\n",  # calendar files use Windows-style line ends
        mimetype="text/calendar",
        headers={"Content-Disposition": "attachment; filename=interview-%d.ics" % interview_id},
    )


# ---------------------------------------------------------------------------
# Master profile (the single source of truth for your resume)
# ---------------------------------------------------------------------------

def get_profile():
    return {**tailor.EMPTY_PROFILE, **db.get_setting("profile", {})}


def lines_list(value):
    """Accept a list or newline-separated text; return clean non-empty lines."""
    if isinstance(value, str):
        value = value.split("\n")
    if not isinstance(value, list):
        return []
    return [str(v).strip().lstrip("•-* ").strip() for v in value if str(v).strip()]


@app.get("/api/profile")
def read_profile():
    return jsonify(get_profile())


@app.put("/api/profile")
def write_profile():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("Expected a profile.")

    def text(item, key):
        return str(item.get(key, "")).strip()

    profile = {key: text(data, key) for key in ("name", "location", "phone", "email",
                                                 "linkedin", "summary")}
    profile["roles"] = [
        {**{k: text(r, k) for k in ("title", "company", "location", "start", "end")},
         "bullets": lines_list(r.get("bullets"))}
        for r in data.get("roles") or [] if isinstance(r, dict) and text(r, "title")
    ]
    profile["education"] = [
        {**{k: text(e, k) for k in ("qualification", "school", "start", "end")},
         "details": lines_list(e.get("details"))}
        for e in data.get("education") or [] if isinstance(e, dict) and text(e, "qualification")
    ]
    profile["projects"] = [
        {"name": text(p, "name"), "bullets": lines_list(p.get("bullets"))}
        for p in data.get("projects") or [] if isinstance(p, dict) and text(p, "name")
    ]
    profile["skills"] = [
        {"category": text(s, "category"), "items": text(s, "items")}
        for s in data.get("skills") or [] if isinstance(s, dict) and text(s, "items")
    ]
    profile["extras"] = lines_list(data.get("extras"))

    db.set_setting("profile", profile)
    return jsonify(profile)


def profile_as_text(profile):
    return " ".join(text for _, text in tailor.profile_facts(profile))


# ---------------------------------------------------------------------------
# Resume tailor
# ---------------------------------------------------------------------------

def job_for_tailoring(data):
    """The job details to tailor for: from the tracker, or typed in."""
    job_id = data.get("jobId")
    if job_id:
        job = db.get_job(int(job_id))
        if job is None:
            return None, "Job not found."
        return job, None
    return {
        "id": None,
        "company": str(data.get("company", "")).strip(),
        "role": str(data.get("role", "")).strip(),
        "description": str(data.get("description", "")).strip(),
    }, None


@app.post("/api/tailor/prompt")
def tailor_prompt():
    data = request.get_json(silent=True) or {}
    job, problem = job_for_tailoring(data)
    if problem:
        return error(problem)
    profile = get_profile()
    if not profile["roles"]:
        return error("Fill in your master profile first (at least one role).")
    if len(job["description"]) < 50:
        return error("This job has no description yet. Paste the job description first.")
    return jsonify({"prompt": tailor.build_prompt(
        profile, job["company"], job["role"], job["description"])})


@app.post("/api/tailor/check")
def tailor_check():
    data = request.get_json(silent=True) or {}
    job, problem = job_for_tailoring(data)
    if problem:
        return error(problem)
    try:
        result = tailor.check_reply(get_profile(), job["description"], data.get("reply", ""))
    except ValueError as e:
        return error(str(e))
    return jsonify(result)


@app.get("/api/resumes")
def get_resumes():
    return jsonify(db.list_resumes(request.args.get("jobId", type=int)))


@app.post("/api/resumes")
def add_resume():
    """Save a tailored resume from the lines you chose to keep."""
    data = request.get_json(silent=True) or {}
    lines = data.get("lines")
    if not isinstance(lines, list) or not lines:
        return error("Nothing to save. Check a reply first.")

    job_id = data.get("jobId") or None
    if job_id is not None and db.get_job(int(job_id)) is None:
        return error("Job not found.")
    title = str(data.get("title", "")).strip() or "Tailored resume"

    content = tailor.build_resume(get_profile(), lines)
    checks = {"lines": lines, "gaps": data.get("gaps", []), "matches": data.get("matches", [])}
    return jsonify(db.create_resume(job_id, title, content, checks)), 201


@app.get("/api/resumes/<int:resume_id>")
def get_resume(resume_id):
    resume = db.get_resume(resume_id)
    if resume is None:
        return error("Resume not found.", 404)
    return jsonify(resume)


@app.delete("/api/resumes/<int:resume_id>")
def remove_resume(resume_id):
    if not db.delete_resume(resume_id):
        return error("Resume not found.", 404)
    return jsonify({"deleted": resume_id})


# ---------------------------------------------------------------------------
# Skills in demand
# ---------------------------------------------------------------------------

@app.get("/api/skills-report")
def get_skills_report():
    """Which skills the jobs you care about mention, and which you have.

    Uses: full descriptions of jobs in your tracker, plus the title and
    summary of found jobs scoring 30+ (the ones relevant to you).
    """
    texts = [job["role"] + " " + job["description"] for job in db.list_jobs()]
    texts += [job["title"] + " " + job["description"]
              for job in db.list_found_jobs("all") if job["score"] >= 30]
    report = skills.skills_report(texts, profile_as_text(get_profile()))
    report["profileFilled"] = bool(get_profile()["roles"])
    return jsonify(report)


# ---------------------------------------------------------------------------
# Start the server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    db.init_db()
    # host="127.0.0.1" keeps the app private to your own computer.
    # Debug mode restarts the server when you save a .py file. The one-click
    # start file turns it off (JOBDESK_DEBUG=0) because it runs in the background.
    app.run(host="127.0.0.1", port=8000, debug=os.environ.get("JOBDESK_DEBUG", "1") == "1")
