"""
db.py - everything that talks to the database.

We use SQLite: a whole database stored in ONE file (data/jobdesk.db).
Python has SQLite built in, so there is nothing extra to install.

Keeping all the database code in this one file means app.py never has
to know about SQL. It just calls functions like list_jobs() or create_job().
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# The database file lives in a "data" folder next to this file.
# (That folder is in .gitignore, so your job data never goes to GitHub.)
DB_PATH = Path(__file__).parent / "data" / "jobdesk.db"


@contextmanager
def connect():
    """Open the database, let the caller use it, then save and close it.

    Use it like this:
        with connect() as conn:
            conn.execute(...)
    """
    DB_PATH.parent.mkdir(exist_ok=True)  # create the data folder if missing
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # lets us read columns by name: row["company"]
    conn.execute("PRAGMA foreign_keys = ON")  # makes ON DELETE CASCADE work
    try:
        yield conn
        conn.commit()  # save changes
    finally:
        conn.close()  # always close, even if something went wrong


def init_db():
    """Create the jobs table the first time the app runs.

    A table is like a spreadsheet: each column is a field, each row is a job.
    "IF NOT EXISTS" means running this again does nothing harmful.
    """
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                company      TEXT NOT NULL,
                role         TEXT NOT NULL,
                link         TEXT NOT NULL DEFAULT '',
                date_applied TEXT NOT NULL DEFAULT '',
                status       TEXT NOT NULL DEFAULT 'Saved',
                notes        TEXT NOT NULL DEFAULT '',
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL
            )
            """
        )

        # Companies whose careers sites you want to watch
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS companies (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                name         TEXT NOT NULL,
                source       TEXT NOT NULL,     -- hiring system, see sources.py
                careers_url  TEXT NOT NULL,
                last_checked TEXT NOT NULL DEFAULT '',
                last_error   TEXT NOT NULL DEFAULT '',
                created_at   TEXT NOT NULL
            )
            """
        )

        # Jobs found on those careers sites (not yet in your tracker)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS found_jobs (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id     INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                external_id    TEXT NOT NULL,   -- the job's id on the company's site
                title          TEXT NOT NULL,
                location       TEXT NOT NULL DEFAULT '',
                posted_date    TEXT NOT NULL DEFAULT '',
                url            TEXT NOT NULL DEFAULT '',
                description    TEXT NOT NULL DEFAULT '',
                score          INTEGER NOT NULL DEFAULT 0,
                reasons        TEXT NOT NULL DEFAULT '[]',  -- JSON list of text
                state          TEXT NOT NULL DEFAULT 'new', -- new / saved / dismissed
                still_listed   INTEGER NOT NULL DEFAULT 1,  -- 0 once the company removes it
                tracker_job_id INTEGER,                     -- set when saved to tracker
                first_seen     TEXT NOT NULL,
                last_seen      TEXT NOT NULL,
                UNIQUE (company_id, external_id)            -- never store a job twice
            )
            """
        )

        # Small key -> value store for settings (e.g. your search preferences)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )

        # First run only: add a starter list of companies
        if conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 0:
            for name, source, url in STARTER_COMPANIES:
                conn.execute(
                    "INSERT INTO companies (name, source, careers_url, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (name, source, url, now()),
                )


# Checked on 2026-12-10. "manual" ones either block automatic checks or
# have no job feed we can find; you open those pages yourself.
STARTER_COMPANIES = [
    ("CIMB", "oracle",
     "https://ejox.fa.ap1.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs"),
    ("Bank Islam", "successfactors", "https://careers.bankislam.com.my"),
    ("Khazanah Nasional", "successfactors", "https://career.khazanah.com.my"),
    ("Public Bank", "manual", "https://www.publicbank.com.my/careers"),
    ("RHB", "manual", "https://www.rhbgroup.com/careers/index.html"),
    ("Hong Leong Bank", "manual", "https://www.hlb.com.my/en/personal-banking/careers.html"),
    ("Securities Commission Malaysia", "manual", "https://www.sc.com.my/careers"),
    ("Bursa Malaysia", "manual", "https://www.bursamalaysia.com/about_bursa/careers"),
    ("KWSP (EPF)", "manual", "https://www.kwsp.gov.my/en/about-epf/career"),
    ("Kenanga", "manual", "https://www.kenanga.com.my/careers/"),
]


def now():
    """Current date and time as text, e.g. '2026-12-10T14:30:00'."""
    return datetime.now().isoformat(timespec="seconds")


def row_to_job(row):
    """Turn a database row into a plain dictionary for the web page.

    The database uses snake_case names (date_applied); JavaScript
    traditionally uses camelCase (dateApplied), so we convert here.
    """
    return {
        "id": row["id"],
        "company": row["company"],
        "role": row["role"],
        "link": row["link"],
        "dateApplied": row["date_applied"],
        "status": row["status"],
        "notes": row["notes"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def list_jobs():
    """Return every job, newest application date first (no date goes last)."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY date_applied DESC, id DESC"
        ).fetchall()
    return [row_to_job(row) for row in rows]


def get_job(job_id):
    """Return one job, or None if that id doesn't exist."""
    with connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return row_to_job(row) if row else None


def create_job(job):
    """Save a new job and return it (now with its id).

    The ? marks are placeholders. SQLite fills them in safely, which
    protects against "SQL injection" (someone typing SQL code into a form).
    Never build SQL by gluing user text into the string yourself.
    """
    timestamp = now()
    with connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO jobs (company, role, link, date_applied, status, notes,
                              created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job["company"], job["role"], job["link"], job["dateApplied"],
                job["status"], job["notes"], timestamp, timestamp,
            ),
        )
        new_id = cursor.lastrowid
    return get_job(new_id)


def update_job(job_id, job):
    """Change an existing job. Returns the updated job, or None if not found."""
    with connect() as conn:
        cursor = conn.execute(
            """
            UPDATE jobs
               SET company = ?, role = ?, link = ?, date_applied = ?,
                   status = ?, notes = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                job["company"], job["role"], job["link"], job["dateApplied"],
                job["status"], job["notes"], now(), job_id,
            ),
        )
        if cursor.rowcount == 0:  # no row had that id
            return None
    return get_job(job_id)


def delete_job(job_id):
    """Delete a job. Returns True if something was deleted."""
    with connect() as conn:
        cursor = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return cursor.rowcount > 0


# ===========================================================================
# Companies (careers sites to watch)
# ===========================================================================

def row_to_company(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "source": row["source"],
        "careersUrl": row["careers_url"],
        "lastChecked": row["last_checked"],
        "lastError": row["last_error"],
        "newJobs": row["new_jobs"],
        "openJobs": row["open_jobs"],
    }


# Counts how many found jobs each company has, alongside the company itself
COMPANY_QUERY = """
    SELECT c.*,
           (SELECT COUNT(*) FROM found_jobs f
             WHERE f.company_id = c.id AND f.still_listed = 1) AS open_jobs,
           (SELECT COUNT(*) FROM found_jobs f
             WHERE f.company_id = c.id AND f.still_listed = 1 AND f.state = 'new') AS new_jobs
      FROM companies c
"""


def list_companies():
    with connect() as conn:
        rows = conn.execute(COMPANY_QUERY + " ORDER BY c.source = 'manual', c.name").fetchall()
    return [row_to_company(row) for row in rows]


def get_company(company_id):
    with connect() as conn:
        row = conn.execute(COMPANY_QUERY + " WHERE c.id = ?", (company_id,)).fetchone()
    return row_to_company(row) if row else None


def create_company(name, source, careers_url):
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO companies (name, source, careers_url, created_at) VALUES (?, ?, ?, ?)",
            (name, source, careers_url, now()),
        )
        new_id = cursor.lastrowid
    return get_company(new_id)


def delete_company(company_id):
    """Delete a company and (thanks to ON DELETE CASCADE) its found jobs."""
    with connect() as conn:
        return conn.execute("DELETE FROM companies WHERE id = ?", (company_id,)).rowcount > 0


def mark_company_checked(company_id, error=""):
    with connect() as conn:
        conn.execute(
            "UPDATE companies SET last_checked = ?, last_error = ? WHERE id = ?",
            (now(), error, company_id),
        )


# ===========================================================================
# Found jobs
# ===========================================================================

def row_to_found_job(row):
    return {
        "id": row["id"],
        "companyId": row["company_id"],
        "company": row["company_name"],
        "title": row["title"],
        "location": row["location"],
        "postedDate": row["posted_date"],
        "url": row["url"],
        "description": row["description"],
        "score": row["score"],
        "reasons": json.loads(row["reasons"]),
        "state": row["state"],
        "stillListed": bool(row["still_listed"]),
        "firstSeen": row["first_seen"],
    }


def save_found_jobs(company_id, jobs, score_fn):
    """Store the latest list of jobs from one company.

    - New jobs are added (and scored with score_fn).
    - Jobs we already know are refreshed, keeping your saved/dismissed choice.
    - Jobs that disappeared from the site are marked as no longer listed.
    Returns how many jobs were new.
    """
    timestamp = now()
    new_count = 0
    with connect() as conn:
        conn.execute("UPDATE found_jobs SET still_listed = 0 WHERE company_id = ?", (company_id,))
        for job in jobs:
            score, reasons = score_fn(job)
            values = (job["title"], job["location"], job["postedDate"], job["url"],
                      job["description"], score, json.dumps(reasons), timestamp)
            cursor = conn.execute(
                """
                UPDATE found_jobs
                   SET title = ?, location = ?, posted_date = ?, url = ?, description = ?,
                       score = ?, reasons = ?, last_seen = ?, still_listed = 1
                 WHERE company_id = ? AND external_id = ?
                """,
                values + (company_id, job["externalId"]),
            )
            if cursor.rowcount == 0:  # not seen before -> insert
                conn.execute(
                    """
                    INSERT INTO found_jobs (title, location, posted_date, url, description,
                                            score, reasons, last_seen, first_seen,
                                            company_id, external_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    values + (timestamp, company_id, job["externalId"]),
                )
                new_count += 1
    return new_count


FOUND_JOB_QUERY = """
    SELECT f.*, c.name AS company_name
      FROM found_jobs f JOIN companies c ON c.id = f.company_id
"""


def list_found_jobs(state):
    """Jobs still listed, best matches first. state: new / saved / dismissed / all."""
    sql = FOUND_JOB_QUERY + " WHERE f.still_listed = 1"
    params = ()
    if state != "all":
        sql += " AND f.state = ?"
        params = (state,)
    sql += " ORDER BY f.score DESC, f.posted_date DESC"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [row_to_found_job(row) for row in rows]


def get_found_job(found_id):
    with connect() as conn:
        row = conn.execute(FOUND_JOB_QUERY + " WHERE f.id = ?", (found_id,)).fetchone()
    return row_to_found_job(row) if row else None


def set_found_job_state(found_id, state, tracker_job_id=None):
    with connect() as conn:
        if tracker_job_id is None:
            conn.execute("UPDATE found_jobs SET state = ? WHERE id = ?", (state, found_id))
        else:
            conn.execute("UPDATE found_jobs SET state = ?, tracker_job_id = ? WHERE id = ?",
                         (state, tracker_job_id, found_id))


def rescore_found_jobs(score_fn):
    """Recalculate every score, e.g. after you change your keywords."""
    with connect() as conn:
        rows = conn.execute("SELECT id, title, location, description FROM found_jobs").fetchall()
        for row in rows:
            score, reasons = score_fn(dict(row))
            conn.execute("UPDATE found_jobs SET score = ?, reasons = ? WHERE id = ?",
                         (score, json.dumps(reasons), row["id"]))


# ===========================================================================
# Settings
# ===========================================================================

def get_setting(key, default=None):
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key, value):
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
