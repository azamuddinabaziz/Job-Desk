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

import mimetypes
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone

from flask import Flask, Response, jsonify, redirect, request, send_from_directory

import ats
import db
import jobad
import mailer
import matching
import pdf
import skills
import sources
import tailor

# static_url_path="" means static/style.css is served at /style.css
app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024  # biggest upload allowed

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
    # The dashboard is now the home page.
    return redirect("/")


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


@app.route("/cover-letter/view/<int:letter_id>")
def cover_letter_view_page(letter_id):
    return send_from_directory(app.static_folder, "cover-view.html")


@app.route("/apply")
def apply_page():
    return send_from_directory(app.static_folder, "apply.html")


@app.route("/batch")
def batch_page():
    return send_from_directory(app.static_folder, "batch.html")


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
        "recruiterEmail": str(data.get("recruiterEmail", "")).strip(),
    }
    # The job description is optional. If the browser didn't send one
    # (e.g. an older page), we leave the saved one alone.
    if "description" in data:
        job["description"] = str(data.get("description") or "").strip()

    if not job["company"] or not job["role"]:
        return None, "Company and role are required."
    if job["status"] not in STATUSES:
        return None, "Status must be one of: " + ", ".join(STATUSES) + "."
    if job["link"] and not job["link"].startswith(("http://", "https://")):
        return None, "Job link must start with http:// or https://"
    if job["recruiterEmail"] and not mailer.valid_email(job["recruiterEmail"]):
        return None, "Recruiter email doesn't look right (e.g. hr@company.com)."
    if len(job.get("description", "")) > 30000:
        return None, "Job description is too long (30,000 characters max)."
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
    saved = db.create_job(job)
    # Pasted the job ad? Make its tailored resume straight away.
    resume, _ = make_auto_resume(saved)
    saved["resumeId"] = resume["id"] if resume else None
    return jsonify(saved), 201  # 201 = "Created"


@app.put("/api/jobs/<int:job_id>")
def edit_job(job_id):
    job, problem = clean_job(request.get_json(silent=True))
    if problem:
        return error(problem)
    updated = db.update_job(job_id, job)
    if updated is None:
        return error("Job not found.", 404)
    return jsonify(updated)


@app.post("/api/parse-job-ad")
def parse_job_ad():
    """Guess company, role, etc. from a pasted job ad (nothing is saved)."""
    data = request.get_json(silent=True) or {}
    guesses = jobad.parse_job_ad(str(data.get("text", "")))
    guesses["maxYears"] = get_preferences().get("maxYears", matching.DEFAULT_MAX_YEARS)
    return jsonify(guesses)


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
    return {**matching.DEFAULT_PREFERENCES, "maxYears": matching.DEFAULT_MAX_YEARS, **saved}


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

    try:
        cleaned["maxYears"] = int(data.get("maxYears", matching.DEFAULT_MAX_YEARS))
    except (TypeError, ValueError):
        return error("Max years must be a number.")
    if not 0 <= cleaned["maxYears"] <= 30:
        return error("Max years must be between 0 and 30.")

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
        "notes": "Found on %s. Location: %s. Match score: %d."
                 % (found["via"] or found["company"] + " careers site",
                    found["location"] or "not given", found["score"]),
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
    build = tailor.build_cover_prompt if data.get("kind") == "cover" else tailor.build_prompt
    return jsonify({"prompt": build(profile, job["company"], job["role"], job["description"])})


@app.post("/api/tailor/check")
def tailor_check():
    data = request.get_json(silent=True) or {}
    job, problem = job_for_tailoring(data)
    if problem:
        return error(problem)
    try:
        if data.get("kind") == "cover":
            result = tailor.check_cover_reply(get_profile(), job["description"], data.get("reply", ""),
                                              job["company"], job["role"])
        else:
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
    job = db.get_job(int(job_id)) if job_id else None
    job_text = (job["role"] + "\n" + job["description"]) if job else str(data.get("description", ""))
    if len(job_text) >= 50:  # the ATS check needs the job ad
        checks["ats"] = ats.ats_report(content, job_text, attachment_name("Resume"))
    return jsonify(db.create_resume(job_id, title, content, checks)), 201


def make_auto_resume(job):
    """Build and save the free automatic resume for one job.
    Returns (resume, None) or (None, "why not")."""
    profile = get_profile()
    if not profile["roles"]:
        return None, "Fill in your master profile first (at least one role)."
    if len(job.get("description", "")) < 50:
        return None, "This job has no description yet. Paste the job description first."
    content, checks = tailor.auto_resume(profile, job["company"], job["role"], job["description"])
    # The ATS check from the resume-ats-optimizer skill (see ats.py)
    checks["ats"] = ats.ats_report(content, job["role"] + "\n" + job["description"],
                                   attachment_name("Resume"))
    title = " · ".join(p for p in (tailor.tidy_company(job["company"]), job["role"]) if p) or "Tailored resume"
    return db.create_resume(job.get("id"), title, content, checks), None


@app.post("/api/resumes/auto")
def add_auto_resume():
    """One click: a resume tailored to the job, from your profile's own wording."""
    data = request.get_json(silent=True) or {}
    job, problem = job_for_tailoring(data)
    if problem:
        return error(problem)
    resume, problem = make_auto_resume(job)
    if problem:
        return error(problem)
    return jsonify(resume), 201


@app.get("/api/resumes/<int:resume_id>")
def get_resume(resume_id):
    resume = db.get_resume(resume_id)
    if resume is None:
        return error("Resume not found.", 404)
    return jsonify(resume)


def clean_resume_content(data):
    """Your edited resume, kept to the same shape (plain text only)."""
    def text(value, limit=2000):
        return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]

    def lines(values, limit=40):
        return [t for t in (text(v) for v in (values if isinstance(values, list) else [])) if t][:limit]

    def items(key):
        value = data.get(key)
        return [v for v in value if isinstance(v, dict)][:30] if isinstance(value, list) else []

    header = data.get("header") if isinstance(data.get("header"), dict) else {}
    content = {
        "header": {k: text(header.get(k), 300)
                   for k in ("name", "location", "phone", "email", "linkedin", "contactLine")},
        "summary": text(data.get("summary"), 3000),
        "roles": [{"title": text(r.get("title"), 300), "company": text(r.get("company"), 300),
                   "location": text(r.get("location"), 300), "dates": text(r.get("dates"), 100),
                   "bullets": lines(r.get("bullets"))} for r in items("roles")],
        "education": [{"qualification": text(e.get("qualification"), 300),
                       "school": text(e.get("school"), 300), "dates": text(e.get("dates"), 100),
                       "details": lines(e.get("details"))} for e in items("education")],
        "projects": [{"name": text(p.get("name"), 300), "bullets": lines(p.get("bullets"))}
                     for p in items("projects")],
        "skills": [{"category": text(s.get("category"), 200), "items": lines(s.get("items"), 60)}
                   for s in items("skills")],
    }
    if not content["header"]["contactLine"]:
        del content["header"]["contactLine"]
    return content


@app.put("/api/resumes/<int:resume_id>")
def edit_resume(resume_id):
    """Save your direct edits, then run the ATS check again on the new text."""
    resume = db.get_resume(resume_id)
    if resume is None:
        return error("Resume not found.", 404)
    data = request.get_json(silent=True) or {}
    checks = resume["checks"]
    if data.get("restore"):
        if "original" not in checks:
            return error("This resume hasn't been edited.")
        content = checks.pop("original")
        checks.pop("edited", None)
    else:
        if not isinstance(data.get("content"), dict):
            return error("Nothing to save.")
        content = clean_resume_content(data["content"])
        checks.setdefault("original", resume["content"])  # so you can undo all edits
        checks["edited"] = True
    job = db.get_job(resume["jobId"]) if resume["jobId"] else None
    if job and len(job.get("description") or "") >= 50:
        checks["ats"] = ats.ats_report(content, job["role"] + "\n" + job["description"],
                                       attachment_name("Resume"))
    return jsonify(db.update_resume(resume_id, content, checks))


@app.delete("/api/resumes/<int:resume_id>")
def remove_resume(resume_id):
    if not db.delete_resume(resume_id):
        return error("Resume not found.", 404)
    return jsonify({"deleted": resume_id})


@app.get("/api/resumes/<int:resume_id>.pdf")
def resume_pdf(resume_id):
    resume = db.get_resume(resume_id)
    if resume is None:
        return error("Resume not found.", 404)
    return pdf_download(resume_pdf_bytes(resume_id),
                        attachment_name("Resume", resume["jobId"]))


# ---------------------------------------------------------------------------
# Cover letters
# ---------------------------------------------------------------------------

@app.get("/api/cover-letters")
def get_cover_letters():
    return jsonify(db.list_cover_letters(request.args.get("jobId", type=int)))


@app.post("/api/cover-letters")
def add_cover_letter():
    data = request.get_json(silent=True) or {}
    lines = data.get("lines")
    if not isinstance(lines, list) or not lines:
        return error("Nothing to save. Check a reply first.")
    job, problem = job_for_tailoring(data)
    if problem:
        return error(problem)
    title = str(data.get("title", "")).strip() or "Cover letter"
    # The greeting names a person only if the job ad does (checked again here)
    greeting = tailor.greeting_for(str(data.get("greeting", "")).replace("Dear", "", 1).strip(" ,"),
                                   job["description"])
    content = tailor.build_cover_letter(get_profile(), lines, job["company"], job["role"],
                                        date.today().strftime("%-d %B %Y"), greeting)
    checks = {"lines": lines, "gaps": data.get("gaps", []),
              "alternativeOpenings": data.get("alternativeOpenings") or [],
              "talkingPoints": data.get("talkingPoints") or []}
    add_cover_ats(checks, content, job)
    return jsonify(db.create_cover_letter(job["id"], title, content, checks)), 201


def add_cover_ats(checks, content, job):
    """Your prompt's 'ATS and relevance summary', calculated (see ats.py)."""
    if len(job.get("description") or "") >= 50:
        checks["ats"] = ats.cover_report(content, job["role"] + "\n" + job["description"],
                                         profile_as_text(get_profile()))


@app.post("/api/cover-letters/auto")
def add_auto_cover_letter():
    """One click: a free, honest draft built from your profile's own sentences."""
    data = request.get_json(silent=True) or {}
    job, problem = job_for_tailoring(data)
    if problem:
        return error(problem)
    profile = get_profile()
    if not profile["roles"]:
        return error("Fill in your master profile first (at least one role).")
    if len(job["description"]) < 50:
        return error("This job has no description yet. Paste the job description first.")
    content, checks = tailor.auto_cover_letter(profile, job["company"], job["role"],
                                               job["description"], date.today().strftime("%-d %B %Y"))
    add_cover_ats(checks, content, job)
    title = " · ".join(p for p in (tailor.tidy_company(job["company"]), "Cover letter (draft)") if p)
    return jsonify(db.create_cover_letter(job["id"], title, content, checks)), 201


@app.get("/api/cover-letters/<int:letter_id>")
def get_cover_letter(letter_id):
    letter = db.get_cover_letter(letter_id)
    if letter is None:
        return error("Cover letter not found.", 404)
    return jsonify(letter)


@app.delete("/api/cover-letters/<int:letter_id>")
def remove_cover_letter(letter_id):
    if not db.delete_cover_letter(letter_id):
        return error("Cover letter not found.", 404)
    return jsonify({"deleted": letter_id})


@app.get("/api/cover-letters/<int:letter_id>.pdf")
def cover_letter_pdf(letter_id):
    letter = db.get_cover_letter(letter_id)
    if letter is None:
        return error("Cover letter not found.", 404)
    return pdf_download(cover_letter_pdf_bytes(letter_id),
                        attachment_name("Cover_Letter", letter["jobId"]))


# ---------------------------------------------------------------------------
# PDFs (made by Chrome from the same pages you see)
# ---------------------------------------------------------------------------

def page_pdf(path):
    try:
        return pdf.page_to_pdf(request.host_url.rstrip("/") + path)
    except pdf.PdfError as e:
        raise mailer.MailError(str(e))


def resume_pdf_bytes(resume_id):
    return page_pdf("/resume/view/%d" % resume_id)


def cover_letter_pdf_bytes(letter_id):
    return page_pdf("/cover-letter/view/%d" % letter_id)


def file_part(text):
    """'Bank Islam (M) Bhd' -> 'Bank_Islam_M_Bhd' (safe in a file name)."""
    return re.sub(r"[^A-Za-z0-9]+", "_", text or "").strip("_")


def short_name(full_name):
    """FirstName_LastName for file names, as the ATS skill recommends.
    Malaysian names: the part before bin / binti / a/l / a/p,
    e.g. 'Muhamad Azamuddin bin Ab Aziz' -> 'Muhamad Azamuddin'."""
    words = (full_name or "").split()
    for i, word in enumerate(words):
        if i > 0 and word.lower() in ("bin", "binti", "bt", "b.", "a/l", "a/p"):
            return " ".join(words[:i])
    return " ".join(words)


def attachment_name(kind, job_id=None):
    """e.g. Ahmad_Ali_Resume.pdf: the plain FirstName_LastName_Resume.pdf
    file name the ATS skill recommends (recruiters see the company already)."""
    parts = [file_part(short_name(get_profile().get("name"))), kind]
    return "_".join(p for p in parts if p) + ".pdf"


def pdf_download(data, filename):
    return Response(data, mimetype="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="%s"' % filename})


@app.errorhandler(mailer.MailError)
def mail_error(e):
    return error(str(e))


# ---------------------------------------------------------------------------
# Documents (certificates, transcripts...). Stored only on this Mac.
# ---------------------------------------------------------------------------

ALLOWED_DOCUMENTS = {".pdf", ".png", ".jpg", ".jpeg", ".doc", ".docx"}


@app.get("/api/documents")
def get_documents():
    return jsonify(db.list_documents())


@app.post("/api/documents")
def upload_document():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return error("Choose a file to upload.")
    extension = os.path.splitext(upload.filename)[1].lower()
    if extension not in ALLOWED_DOCUMENTS:
        return error("Use a PDF, JPG, PNG or Word file.")
    data = upload.read()
    if not data:
        return error("That file is empty.")
    name = str(request.form.get("name", "")).strip() or os.path.splitext(upload.filename)[0]

    # Saved under a random name, so an odd file name can't cause trouble
    stored = uuid.uuid4().hex + extension
    (db.documents_dir() / stored).write_bytes(data)
    original = os.path.basename(upload.filename.replace("\\", "/"))
    return jsonify(db.create_document(name[:100], stored, original, len(data))), 201


@app.get("/api/documents/<int:document_id>/file")
def download_document(document_id):
    document = db.get_document(document_id)
    if document is None:
        return error("Document not found.", 404)
    return send_from_directory(db.documents_dir(), document["filename"],
                               download_name=document["originalName"])


@app.delete("/api/documents/<int:document_id>")
def remove_document(document_id):
    if not db.delete_document(document_id):
        return error("Document not found.", 404)
    return jsonify({"deleted": document_id})


# ---------------------------------------------------------------------------
# Gmail connection (App Password stored only on this Mac)
# ---------------------------------------------------------------------------

def gmail_settings():
    return db.get_setting("gmail", {}) or {}


@app.get("/api/gmail")
def read_gmail():
    settings = gmail_settings()
    # The password is never sent back to the browser
    return jsonify({"connected": bool(settings.get("appPassword")),
                    "address": settings.get("address", "")})


@app.put("/api/gmail")
def write_gmail():
    data = request.get_json(silent=True) or {}
    address = str(data.get("address", "")).strip()
    password = re.sub(r"\s+", "", str(data.get("appPassword", "")))
    if not mailer.valid_email(address):
        return error("Enter your Gmail address.")
    if len(password) != 16:
        return error("The App Password is 16 letters (spaces don't matter).")
    mailer.test_login(address, password)  # raises MailError if Gmail says no
    db.set_setting("gmail", {"address": address, "appPassword": password})
    return jsonify({"connected": True, "address": address})


@app.delete("/api/gmail")
def disconnect_gmail():
    db.set_setting("gmail", {})
    return jsonify({"connected": False, "address": ""})


# ---------------------------------------------------------------------------
# Applying by email
# ---------------------------------------------------------------------------

def default_email(job, profile):
    name = profile.get("name") or ""
    subject = "Application for %s%s" % (job["role"], (" – " + name) if name else "")
    signature = "\n".join(x for x in (name, profile.get("phone"), profile.get("email"),
                                       profile.get("linkedin")) if x)
    body = (
        "Dear Hiring Manager,\n\n"
        "I would like to apply for the %s position at %s. Please find attached my "
        "resume and cover letter for your consideration.\n\n"
        "Thank you for your time. I look forward to hearing from you.\n\n"
        "Best regards,\n%s" % (job["role"], job["company"], signature)
    )
    return subject, body


@app.get("/api/jobs/<int:job_id>/application")
def get_application(job_id):
    job = db.get_job(job_id)
    if job is None:
        return error("Job not found.", 404)
    subject, body = default_email(job, get_profile())
    return jsonify({
        "job": job,
        "resumes": db.list_resumes(job_id),
        "coverLetters": db.list_cover_letters(job_id),
        "emails": db.list_emails(job_id),
        "subject": subject,
        "body": body,
    })


@app.post("/api/jobs/<int:job_id>/application")
def send_application(job_id):
    """Build the email with attachments and save it as a Gmail draft
    (mode "draft") or send it (mode "send")."""
    job = db.get_job(job_id)
    if job is None:
        return error("Job not found.", 404)
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    to_addr = str(data.get("to", "")).strip()
    subject = " ".join(str(data.get("subject", "")).split())
    body = str(data.get("body", "")).strip()

    if mode not in ("draft", "send"):
        return error("Unknown action.")
    if not mailer.valid_email(to_addr):
        return error("Enter the recruiter's email address (e.g. hr@company.com).")
    if not subject or not body:
        return error("The email needs a subject and a message.")
    gmail = gmail_settings()
    if not gmail.get("appPassword"):
        return error("Connect your Gmail first.")

    attachments = []
    resume_id = data.get("resumeId")
    if resume_id:
        resume = db.get_resume(int(resume_id))
        if resume is None or resume["jobId"] != job_id:
            return error("That resume isn't for this job.")
        attachments.append((attachment_name("Resume", job_id),
                            resume_pdf_bytes(resume["id"]), "application/pdf"))
    letter_id = data.get("coverLetterId")
    if letter_id:
        letter = db.get_cover_letter(int(letter_id))
        if letter is None or letter["jobId"] != job_id:
            return error("That cover letter isn't for this job.")
        attachments.append((attachment_name("Cover_Letter", job_id),
                            cover_letter_pdf_bytes(letter["id"]), "application/pdf"))
    for document_id in data.get("documentIds") or []:
        document = db.get_document(int(document_id))
        if document is None:
            return error("A ticked document no longer exists. Refresh the page.")
        path = db.documents_dir() / document["filename"]
        mime_type = mimetypes.guess_type(document["originalName"])[0] or "application/octet-stream"
        attachments.append((document["originalName"], path.read_bytes(), mime_type))

    message = mailer.build_message(gmail["address"], get_profile().get("name"),
                                   to_addr, subject, body, attachments)
    if mode == "draft":
        mailer.save_draft(gmail["address"], gmail["appPassword"], message)
        db.set_recruiter_email(job_id, to_addr)
        updated = db.get_job(job_id)
    else:
        mailer.send(gmail["address"], gmail["appPassword"], message)
        updated = db.mark_job_applied(job_id, to_addr)

    names = [name for name, _, _ in attachments]
    db.log_email(job_id, to_addr, subject, "draft" if mode == "draft" else "sent", names)
    return jsonify({"job": updated, "attachments": names, "emails": db.list_emails(job_id)})


# ---------------------------------------------------------------------------
# Batch: prepare several applications from one Claude reply
# ---------------------------------------------------------------------------

def batch_jobs(data):
    """The tracker jobs for a batch, checked. Returns (jobs, problem)."""
    ids = data.get("jobIds")
    if not isinstance(ids, list) or not ids:
        return None, "Choose at least one job."
    if len(ids) > tailor.BATCH_MAX_JOBS:
        return None, "Up to %d jobs at a time." % tailor.BATCH_MAX_JOBS
    jobs = []
    for job_id in ids:
        try:
            job = db.get_job(int(job_id))
        except (TypeError, ValueError):
            job = None
        if job is None:
            return None, "One of the jobs no longer exists. Go back to the Tracker."
        if len(job["description"]) < 50:
            return None, ("%s · %s has no description saved. Add it in Details first."
                          % (job["company"], job["role"]))
        jobs.append(job)
    return jobs, None


@app.post("/api/batch/prompt")
def batch_prompt():
    jobs, problem = batch_jobs(request.get_json(silent=True) or {})
    if problem:
        return error(problem)
    profile = get_profile()
    if not profile["roles"]:
        return error("Fill in your master profile first (at least one role).")
    return jsonify({"prompt": tailor.build_batch_prompt(profile, jobs)})


@app.post("/api/batch/prepare")
def batch_prepare():
    """Fact-check the reply, then save a resume and cover letter for each
    job. Only lines that passed every check are used; anything flagged is
    left out (open it on the Resume page to review those lines)."""
    data = request.get_json(silent=True) or {}
    jobs, problem = batch_jobs(data)
    if problem:
        return error(problem)
    profile = get_profile()
    try:
        results = tailor.check_batch_reply(profile, jobs, data.get("reply", ""))
    except ValueError as e:
        return error(str(e))

    today = date.today()
    label = today.strftime("%-d %b %Y")
    prepared = []
    for job, result in zip(jobs, results):
        subject, body = default_email(job, profile)
        item = {"job": job, "subject": subject, "body": body, "error": result.get("error", "")}
        if not item["error"]:
            resume_check, letter_check = result["resume"], result["coverLetter"]
            if not any(l["include"] for l in resume_check["lines"]):
                item["error"] = "No resume lines passed the fact-check for this job."
            else:
                resume = db.create_resume(
                    job["id"], "%s · %s" % (job["company"], label),
                    tailor.build_resume(profile, resume_check["lines"]),
                    {"lines": resume_check["lines"], "gaps": resume_check["gaps"],
                     "matches": resume_check["matches"]})
                item["resume"] = {"id": resume["id"], "counts": resume_check["counts"]}
                item["gaps"] = resume_check["gaps"]
                if any(l["include"] for l in letter_check["lines"]):
                    letter_content = tailor.build_cover_letter(
                        profile, letter_check["lines"], job["company"], job["role"],
                        today.strftime("%-d %B %Y"), letter_check["greeting"])
                    letter_checks = {"lines": letter_check["lines"], "gaps": letter_check["gaps"]}
                    add_cover_ats(letter_checks, letter_content, job)
                    letter = db.create_cover_letter(
                        job["id"], "%s · Cover letter · %s" % (job["company"], label),
                        letter_content, letter_checks)
                    item["coverLetter"] = {"id": letter["id"], "counts": letter_check["counts"]}
                else:
                    item["coverLetter"] = None
        prepared.append(item)
    return jsonify({"jobs": prepared})


@app.post("/api/jobs/<int:job_id>/mark-applied")
def mark_applied(job_id):
    job = db.mark_job_applied(job_id)
    if job is None:
        return error("Job not found.", 404)
    return jsonify(job)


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
