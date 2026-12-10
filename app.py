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

from datetime import date, timedelta

from flask import Flask, jsonify, request, send_from_directory

import db
import matching
import sources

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

    tracker_job = db.create_job({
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
# Start the server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    db.init_db()
    # host="127.0.0.1" keeps the app private to your own computer.
    # debug=True restarts the server automatically when you save a .py file.
    app.run(host="127.0.0.1", port=8000, debug=True)
