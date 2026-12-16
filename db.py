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
from datetime import date, datetime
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


def add_column_if_missing(conn, table, column, definition):
    """Add a column to an existing table, unless it's already there.

    This is a tiny "migration": a way to upgrade a database that was
    created by an older version of the app without losing its data.
    """
    existing = [row["name"] for row in conn.execute("PRAGMA table_info(%s)" % table)]
    if column not in existing:
        conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition))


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
        # Added later: our own copy of the job description.
        # Older databases don't have this column yet, so we add it if missing.
        add_column_if_missing(conn, "jobs", "description", "TEXT NOT NULL DEFAULT ''")
        # Added later: where to email your application
        add_column_if_missing(conn, "jobs", "recruiter_email", "TEXT NOT NULL DEFAULT ''")

        # Interviews for a job (deleted automatically with the job)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS interviews (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id           INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                starts_at        TEXT NOT NULL,          -- e.g. 2026-12-15T10:00
                duration_minutes INTEGER NOT NULL DEFAULT 60,
                kind             TEXT NOT NULL DEFAULT '',  -- e.g. Phone screen
                location         TEXT NOT NULL DEFAULT '',  -- address or video link
                interviewer      TEXT NOT NULL DEFAULT '',
                notes            TEXT NOT NULL DEFAULT '',
                created_at       TEXT NOT NULL
            )
            """
        )

        # Tailored resumes you created (kept so you know what you sent where)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS resumes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id     INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
                title      TEXT NOT NULL,
                content    TEXT NOT NULL,   -- JSON: the final resume
                checks     TEXT NOT NULL,   -- JSON: fact-check results
                created_at TEXT NOT NULL
            )
            """
        )

        # Tailored cover letters (same idea as resumes)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cover_letters (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id     INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
                title      TEXT NOT NULL,
                content    TEXT NOT NULL,   -- JSON: the final letter
                checks     TEXT NOT NULL,   -- JSON: fact-check results
                created_at TEXT NOT NULL
            )
            """
        )

        # Your certificates, transcripts etc. The files themselves live in
        # data/documents/ (private: never uploaded to GitHub).
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,   -- e.g. "Degree transcript"
                filename      TEXT NOT NULL,   -- stored name in data/documents
                original_name TEXT NOT NULL,   -- name of the file you uploaded
                size          INTEGER NOT NULL,
                created_at    TEXT NOT NULL
            )
            """
        )

        # Every application email you sent or saved as a draft
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS emails (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id      INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
                to_addr     TEXT NOT NULL,
                subject     TEXT NOT NULL,
                mode        TEXT NOT NULL,   -- "draft" or "sent"
                attachments TEXT NOT NULL,   -- JSON list of file names
                created_at  TEXT NOT NULL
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
        # Added later: the employer, for job sites listing many companies
        add_column_if_missing(conn, "found_jobs", "employer", "TEXT NOT NULL DEFAULT ''")
        # Added later: minimum years of experience, when the site says
        add_column_if_missing(conn, "found_jobs", "min_years", "INTEGER")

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
    ("Hiredly · Banking & Financial Services (KL)", "hiredly",
     "https://my.hiredly.com/jobs-in-financial-services-banking/in-kuala-lumpur"),
    ("Hiredly · Banking & Financial Services (Selangor)", "hiredly",
     "https://my.hiredly.com/jobs-in-financial-services-banking/in-selangor"),
    ("Hiredly · Corporate Finance & Investment (KL)", "hiredly",
     "https://my.hiredly.com/jobs-in-accounting-finance/corporate-finance-investment/in-kuala-lumpur"),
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
        "description": row["description"],
        "recruiterEmail": row["recruiter_email"],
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
                              description, recruiter_email, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job["company"], job["role"], job["link"], job["dateApplied"],
                job["status"], job["notes"], job.get("description", ""),
                job.get("recruiterEmail", ""), timestamp, timestamp,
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
                   status = ?, notes = ?, recruiter_email = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                job["company"], job["role"], job["link"], job["dateApplied"],
                job["status"], job["notes"], job.get("recruiterEmail", ""), now(), job_id,
            ),
        )
        if cursor.rowcount == 0:  # no row had that id
            return None
        if "description" in job:  # only when the form sent one
            conn.execute("UPDATE jobs SET description = ? WHERE id = ?",
                         (job["description"], job_id))
    return get_job(job_id)


def update_job_description(job_id, description):
    """Change only the saved job description."""
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE jobs SET description = ?, updated_at = ? WHERE id = ?",
            (description, now(), job_id),
        )
        if cursor.rowcount == 0:
            return None
    return get_job(job_id)


def mark_job_applied(job_id, recruiter_email=None):
    """After sending an application: status Saved -> Applied, today's date
    if none yet, and remember the recruiter's email."""
    with connect() as conn:
        conn.execute(
            """
            UPDATE jobs
               SET status = CASE WHEN status = 'Saved' THEN 'Applied' ELSE status END,
                   date_applied = CASE WHEN date_applied = '' THEN ? ELSE date_applied END,
                   updated_at = ?
             WHERE id = ?
            """,
            (date.today().isoformat(), now(), job_id),
        )
    if recruiter_email is not None:
        set_recruiter_email(job_id, recruiter_email)
    return get_job(job_id)


def set_recruiter_email(job_id, recruiter_email):
    with connect() as conn:
        conn.execute("UPDATE jobs SET recruiter_email = ? WHERE id = ?",
                     (recruiter_email, job_id))


def delete_job(job_id):
    """Delete a job. Returns True if something was deleted."""
    with connect() as conn:
        cursor = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return cursor.rowcount > 0


# ===========================================================================
# Interviews
# ===========================================================================

def row_to_interview(row):
    return {
        "id": row["id"],
        "jobId": row["job_id"],
        "startsAt": row["starts_at"],
        "durationMinutes": row["duration_minutes"],
        "kind": row["kind"],
        "location": row["location"],
        "interviewer": row["interviewer"],
        "notes": row["notes"],
        # these two come from the jobs table (see INTERVIEW_QUERY)
        "company": row["company"],
        "role": row["role"],
    }


INTERVIEW_QUERY = """
    SELECT i.*, j.company, j.role
      FROM interviews i JOIN jobs j ON j.id = i.job_id
"""


def list_interviews(job_id=None, upcoming_only=False):
    """Interviews, soonest first. Filter by job and/or only future ones."""
    sql, params = INTERVIEW_QUERY + " WHERE 1 = 1", []
    if job_id is not None:
        sql += " AND i.job_id = ?"
        params.append(job_id)
    if upcoming_only:
        # starts_at is text like 2026-12-15T10:00, so text comparison works
        sql += " AND i.starts_at >= ?"
        params.append(datetime.now().strftime("%Y-%m-%dT%H:%M"))
    sql += " ORDER BY i.starts_at"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [row_to_interview(row) for row in rows]


def get_interview(interview_id):
    with connect() as conn:
        row = conn.execute(INTERVIEW_QUERY + " WHERE i.id = ?", (interview_id,)).fetchone()
    return row_to_interview(row) if row else None


def create_interview(interview):
    """Save an interview. Also moves the job to "Interview" status if it
    was still Saved or Applied, since you clearly got an interview!"""
    with connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO interviews (job_id, starts_at, duration_minutes, kind,
                                    location, interviewer, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (interview["jobId"], interview["startsAt"], interview["durationMinutes"],
             interview["kind"], interview["location"], interview["interviewer"],
             interview["notes"], now()),
        )
        new_id = cursor.lastrowid
        conn.execute(
            "UPDATE jobs SET status = 'Interview', updated_at = ? "
            "WHERE id = ? AND status IN ('Saved', 'Applied')",
            (now(), interview["jobId"]),
        )
    return get_interview(new_id)


def delete_interview(interview_id):
    with connect() as conn:
        return conn.execute("DELETE FROM interviews WHERE id = ?",
                            (interview_id,)).rowcount > 0


# ===========================================================================
# Tailored resumes
# ===========================================================================

def row_to_resume(row, full=True):
    resume = {
        "id": row["id"],
        "jobId": row["job_id"],
        "title": row["title"],
        "createdAt": row["created_at"],
    }
    if full:
        resume["content"] = json.loads(row["content"])
        resume["checks"] = json.loads(row["checks"])
    return resume


def list_resumes(job_id=None):
    sql, params = "SELECT * FROM resumes", ()
    if job_id is not None:
        sql, params = sql + " WHERE job_id = ?", (job_id,)
    with connect() as conn:
        rows = conn.execute(sql + " ORDER BY id DESC", params).fetchall()
    return [row_to_resume(row, full=False) for row in rows]


def get_resume(resume_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM resumes WHERE id = ?", (resume_id,)).fetchone()
    return row_to_resume(row) if row else None


def create_resume(job_id, title, content, checks):
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO resumes (job_id, title, content, checks, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (job_id, title, json.dumps(content), json.dumps(checks), now()),
        )
        new_id = cursor.lastrowid
    return get_resume(new_id)


def update_resume(resume_id, content, checks):
    """Save your own edits to a resume (the page you edit like a document)."""
    with connect() as conn:
        changed = conn.execute("UPDATE resumes SET content = ?, checks = ? WHERE id = ?",
                               (json.dumps(content), json.dumps(checks), resume_id)).rowcount
    return get_resume(resume_id) if changed else None


def delete_resume(resume_id):
    with connect() as conn:
        return conn.execute("DELETE FROM resumes WHERE id = ?", (resume_id,)).rowcount > 0


# ===========================================================================
# Cover letters
# ===========================================================================

def row_to_cover_letter(row, full=True):
    letter = {"id": row["id"], "jobId": row["job_id"], "title": row["title"],
              "createdAt": row["created_at"]}
    if full:
        letter["content"] = json.loads(row["content"])
        letter["checks"] = json.loads(row["checks"])
    return letter


def list_cover_letters(job_id=None):
    sql, params = "SELECT * FROM cover_letters", ()
    if job_id is not None:
        sql, params = sql + " WHERE job_id = ?", (job_id,)
    with connect() as conn:
        rows = conn.execute(sql + " ORDER BY id DESC", params).fetchall()
    return [row_to_cover_letter(row, full=False) for row in rows]


def get_cover_letter(letter_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM cover_letters WHERE id = ?", (letter_id,)).fetchone()
    return row_to_cover_letter(row) if row else None


def create_cover_letter(job_id, title, content, checks):
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO cover_letters (job_id, title, content, checks, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (job_id, title, json.dumps(content), json.dumps(checks), now()),
        )
        new_id = cursor.lastrowid
    return get_cover_letter(new_id)


def delete_cover_letter(letter_id):
    with connect() as conn:
        return conn.execute("DELETE FROM cover_letters WHERE id = ?",
                            (letter_id,)).rowcount > 0


# ===========================================================================
# Documents (certificates, transcripts, ...)
# ===========================================================================

def documents_dir():
    """Folder for uploaded files, next to the database (inside data/)."""
    folder = DB_PATH.parent / "documents"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def row_to_document(row):
    return {"id": row["id"], "name": row["name"], "filename": row["filename"],
            "originalName": row["original_name"], "size": row["size"],
            "createdAt": row["created_at"]}


def list_documents():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM documents ORDER BY name COLLATE NOCASE").fetchall()
    return [row_to_document(row) for row in rows]


def get_document(document_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
    return row_to_document(row) if row else None


def create_document(name, filename, original_name, size):
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO documents (name, filename, original_name, size, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (name, filename, original_name, size, now()),
        )
        new_id = cursor.lastrowid
    return get_document(new_id)


def delete_document(document_id):
    """Delete the record and the file itself."""
    document = get_document(document_id)
    if document is None:
        return False
    with connect() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    path = documents_dir() / document["filename"]
    if path.exists():
        path.unlink()
    return True


# ===========================================================================
# Application emails (a log of what you sent)
# ===========================================================================

def log_email(job_id, to_addr, subject, mode, attachment_names):
    with connect() as conn:
        conn.execute(
            "INSERT INTO emails (job_id, to_addr, subject, mode, attachments, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, to_addr, subject, mode, json.dumps(attachment_names), now()),
        )


def list_emails(job_id):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM emails WHERE job_id = ? ORDER BY id DESC",
                            (job_id,)).fetchall()
    return [{"id": r["id"], "to": r["to_addr"], "subject": r["subject"], "mode": r["mode"],
             "attachments": json.loads(r["attachments"]), "createdAt": r["created_at"]}
            for r in rows]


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
        # Job sites (e.g. Hiredly) list many employers: show the employer,
        # and say which site it came from.
        "company": row["employer"] or row["company_name"],
        "via": row["company_name"] if row["employer"] else "",
        "minYears": row["min_years"],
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
                      job["description"], job.get("employer", ""), job.get("minYears"),
                      score, json.dumps(reasons), timestamp)
            cursor = conn.execute(
                """
                UPDATE found_jobs
                   SET title = ?, location = ?, posted_date = ?, url = ?, description = ?,
                       employer = ?, min_years = ?, score = ?, reasons = ?, last_seen = ?,
                       still_listed = 1
                 WHERE company_id = ? AND external_id = ?
                """,
                values + (company_id, job["externalId"]),
            )
            if cursor.rowcount == 0:  # not seen before -> insert
                conn.execute(
                    """
                    INSERT INTO found_jobs (title, location, posted_date, url, description,
                                            employer, min_years, score, reasons, last_seen,
                                            first_seen, company_id, external_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        rows = conn.execute("SELECT id, title, location, description, min_years "
                            "FROM found_jobs").fetchall()
        for row in rows:
            job = dict(row)
            job["minYears"] = job.pop("min_years")
            score, reasons = score_fn(job)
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


def get_found_job_origin(found_id):
    """Where a found job came from: what we need to fetch its description."""
    with connect() as conn:
        row = conn.execute(
            """
            SELECT c.source, c.careers_url, f.url, f.external_id
              FROM found_jobs f JOIN companies c ON c.id = f.company_id
             WHERE f.id = ?
            """,
            (found_id,),
        ).fetchone()
    return dict(row) if row else None
