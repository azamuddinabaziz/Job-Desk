"""
sources.py - collect job listings from company career websites.

Companies use different "hiring systems" (called ATS: Applicant Tracking
System) to run their careers pages. Each system shows jobs in its own
format, so we have one small "fetcher" function per system. Every fetcher
returns jobs in the SAME simple shape, so the rest of the app doesn't care
where a job came from:

    {"externalId": "38279", "title": "...", "location": "...",
     "postedDate": "2026-12-10", "url": "https://...", "description": "..."}

Supported systems:
    oracle          Oracle Recruiting Cloud     (e.g. CIMB)
    successfactors  SAP SuccessFactors          (e.g. Bank Islam, Khazanah)
    greenhouse      Greenhouse (official public API)
    lever           Lever      (official public API)
    manual          No automatic checking; you open the page yourself

Good manners we follow:
  * We read each site's robots.txt (its rules for automated visitors) and
    skip anything it disallows.
  * We wait a moment between page requests and cap the number of pages,
    so we never put load on anyone's website.
  * We only read public job listings. We never log in or apply.
"""

import json
import re
import socket
import time
from datetime import datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

USER_AGENT = "Mozilla/5.0 (compatible; JobDesk/1.0; personal job tracker)"
ROBOTS_AGENT = "JobDesk"  # the name we match against robots.txt rules
TIMEOUT_SECONDS = 25
PAGE_DELAY_SECONDS = 1.0  # pause between pages, to be polite
MAX_PAGES = 20            # safety cap per company per check

SOURCE_TYPES = ["oracle", "successfactors", "greenhouse", "lever", "hiredly", "manual"]


class SourceError(Exception):
    """A friendly error message we can show on the page."""


# ---------------------------------------------------------------------------
# Downloading pages, politely
# ---------------------------------------------------------------------------

_robots_cache = {}  # remembers each site's robots.txt during one run


def allowed_by_robots(url):
    """True if the site's robots.txt lets automated tools read this URL."""
    parts = urlparse(url)
    root = parts.scheme + "://" + parts.netloc

    if root not in _robots_cache:
        rules = RobotFileParser()
        try:
            rules.parse(_download(root + "/robots.txt").splitlines())
        except HTTPError as e:
            if e.code in (401, 403):
                rules.disallow_all = True  # site blocks robots entirely
            else:
                rules.allow_all = True     # no robots.txt = no rules
        except (URLError, socket.timeout, TimeoutError):
            rules.allow_all = True         # can't read it; the real request will tell
        _robots_cache[root] = rules

    return _robots_cache[root].can_fetch(ROBOTS_AGENT, url)


def _download(url):
    """Fetch a URL and return its text. Raises urllib errors."""
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def fetch_text(url):
    """Fetch a URL after checking robots.txt; turn errors into SourceError."""
    if not allowed_by_robots(url):
        raise SourceError("This site's robots.txt asks automated tools not to read "
                          "its job pages, so Job Desk won't. Check it manually instead.")
    try:
        return _download(url)
    except HTTPError as e:
        if e.code in (401, 403):
            raise SourceError("The site blocked the automatic check (error %d). "
                              "Switch this company to manual." % e.code)
        raise SourceError("The site answered with error %d." % e.code)
    except (URLError, socket.timeout, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        raise SourceError("Couldn't connect to the site (%s)." % reason)


def fetch_json(url):
    text = fetch_text(url)
    try:
        return json.loads(text)
    except ValueError:
        raise SourceError("The site sent something that isn't job data. "
                          "The careers URL may be wrong.")


def clean_text(text):
    """Squash runs of spaces/newlines into single spaces."""
    return re.sub(r"\s+", " ", text or "").strip()


def to_iso_date(text, formats):
    """Turn a date like '3 Dec 2026' into '2026-12-03' ('' if unreadable)."""
    text = clean_text(text)
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


# ---------------------------------------------------------------------------
# Oracle Recruiting Cloud (e.g. CIMB)
# Careers URL looks like:
#   https://xxxx.fa.ap1.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs
# The careers page loads its jobs from a JSON address; we read the same data.
# ---------------------------------------------------------------------------

def parse_oracle_url(careers_url):
    parts = urlparse(careers_url)
    match = re.search(r"/sites/([^/]+)", parts.path)
    if "oraclecloud.com" not in parts.netloc or not match:
        raise SourceError("Oracle careers links look like "
                          "https://....oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs")
    return parts.netloc, match.group(1)


def fetch_oracle(careers_url):
    host, site = parse_oracle_url(careers_url)
    jobs, offset, page_size = [], 0, 25

    for page in range(MAX_PAGES):
        finder = "findReqs;siteNumber=%s,limit=%d,offset=%d,sortBy=POSTING_DATES_DESC" % (
            site, page_size, offset)
        url = ("https://%s/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
               "?onlyData=true&expand=requisitionList&finder=%s"
               % (host, quote(finder, safe=";,=")))
        data = fetch_json(url)

        items = data.get("items") or [{}]
        batch = items[0].get("requisitionList") or []
        total = items[0].get("TotalJobsCount") or 0

        for req in batch:
            jobs.append({
                "externalId": str(req.get("Id")),
                "title": clean_text(req.get("Title")),
                "location": clean_text(req.get("PrimaryLocation")),
                "postedDate": req.get("PostedDate") or "",
                "url": "https://%s/hcmUI/CandidateExperience/en/sites/%s/job/%s"
                       % (host, site, req.get("Id")),
                "description": (req.get("ShortDescriptionStr") or "").strip(),
            })

        offset += page_size
        if not batch or offset >= total:
            break
        time.sleep(PAGE_DELAY_SECONDS)

    return jobs


# ---------------------------------------------------------------------------
# SAP SuccessFactors career sites (e.g. Bank Islam, Khazanah)
# Careers URL is the site's home, e.g. https://careers.bankislam.com.my
# We read its public job search page (/search/), which is plain HTML.
# ---------------------------------------------------------------------------

class SuccessFactorsParser(HTMLParser):
    """Reads the job table on a SuccessFactors /search/ page.

    Each job is a <tr class="data-row">. Inside it we take the FIRST
    title link, location and date we meet (the page repeats them for
    phone layouts, so later copies are ignored).
    """

    FIELDS = {"jobTitle-link": "title", "jobLocation": "location", "jobDate": "date"}

    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None          # the job being read right now
        self.capturing = None    # which field we're collecting text for
        self.depth = 0           # nesting depth of the tag being captured
        self.buffer = []
        self.total = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()

        if tag == "tr" and "data-row" in classes:
            self.row = {}
            return
        if self.row is None:
            return

        if self.capturing:
            if tag == self.capture_tag:
                self.depth += 1
            return

        for css_class, field in self.FIELDS.items():
            if css_class in classes and field not in self.row:
                self.capturing, self.capture_tag, self.depth = field, tag, 1
                self.buffer = []
                if field == "title":
                    self.row["href"] = attrs.get("href", "")
                return

    def handle_endtag(self, tag):
        if self.capturing and tag == self.capture_tag:
            self.depth -= 1
            if self.depth == 0:
                self.row[self.capturing] = clean_text("".join(self.buffer))
                self.capturing = None
        elif tag == "tr" and self.row is not None:
            if self.row.get("href"):
                self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.capturing:
            self.buffer.append(data)


def fetch_successfactors(careers_url):
    parts = urlparse(careers_url)
    if not parts.scheme or not parts.netloc:
        raise SourceError("Please enter the careers site's address, e.g. https://careers.example.com")
    base = parts.scheme + "://" + parts.netloc

    jobs, seen, start_row = [], set(), 0
    for page in range(MAX_PAGES):
        html = fetch_text("%s/search/?q=&locale=en_US&startrow=%d" % (base, start_row))
        parser = SuccessFactorsParser()
        parser.feed(html)

        if page == 0 and not parser.rows and "jobTitle-link" not in html:
            raise SourceError("Couldn't find a SuccessFactors job list at this address.")

        new_rows = 0
        for row in parser.rows:
            url = urljoin(base, row["href"])
            # The number at the end of the link is the job's id
            match = re.search(r"/(\d+)/?$", row["href"])
            external_id = match.group(1) if match else url
            if external_id in seen:
                continue
            seen.add(external_id)
            new_rows += 1
            jobs.append({
                "externalId": external_id,
                "title": row.get("title", ""),
                "location": row.get("location", ""),
                "postedDate": to_iso_date(row.get("date", ""), ["%d %b %Y", "%b %d, %Y"]),
                "url": url,
                "description": "",
            })

        if new_rows == 0:
            break
        start_row += len(parser.rows)
        time.sleep(PAGE_DELAY_SECONDS)

    return jobs


# ---------------------------------------------------------------------------
# Greenhouse (official public job board API)
# Careers URL: https://boards.greenhouse.io/<company> or job-boards.greenhouse.io/<company>
# ---------------------------------------------------------------------------

def fetch_greenhouse(careers_url):
    parts = urlparse(careers_url)
    token = parts.path.strip("/").split("/")[0] if parts.path.strip("/") else ""
    if "greenhouse.io" not in parts.netloc or not token:
        raise SourceError("Greenhouse links look like https://boards.greenhouse.io/companyname")

    data = fetch_json("https://boards-api.greenhouse.io/v1/boards/%s/jobs" % token)
    jobs = []
    for job in data.get("jobs", []):
        jobs.append({
            "externalId": str(job.get("id")),
            "title": clean_text(job.get("title")),
            "location": clean_text((job.get("location") or {}).get("name")),
            "postedDate": (job.get("updated_at") or "")[:10],
            "url": job.get("absolute_url", ""),
            "description": "",
        })
    return jobs


# ---------------------------------------------------------------------------
# Lever (official public postings API)
# Careers URL: https://jobs.lever.co/<company>
# ---------------------------------------------------------------------------

def fetch_lever(careers_url):
    parts = urlparse(careers_url)
    slug = parts.path.strip("/").split("/")[0] if parts.path.strip("/") else ""
    if "lever.co" not in parts.netloc or not slug:
        raise SourceError("Lever links look like https://jobs.lever.co/companyname")

    data = fetch_json("https://api.lever.co/v0/postings/%s?mode=json" % slug)
    if not isinstance(data, list):
        raise SourceError("Lever didn't recognise that company name.")
    jobs = []
    for job in data:
        created_ms = job.get("createdAt")
        posted = (datetime.fromtimestamp(created_ms / 1000).date().isoformat()
                  if created_ms else "")
        jobs.append({
            "externalId": str(job.get("id")),
            "title": clean_text(job.get("text")),
            "location": clean_text((job.get("categories") or {}).get("location")),
            "postedDate": posted,
            "url": job.get("hostedUrl", ""),
            "description": clean_text(job.get("descriptionPlain"))[:1500],
        })
    return jobs


# ---------------------------------------------------------------------------
# Full job descriptions
# Companies delete postings (often right before your interview!), so when
# you save a job we keep our own copy of its description as plain text.
# ---------------------------------------------------------------------------

class TextExtractor(HTMLParser):
    """Turns HTML into readable plain text.

    If `only_class` is given, only the text inside the first element with
    that CSS class is kept (e.g. the job description box on a page).
    """

    BLOCK_TAGS = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6",
                  "tr", "ul", "ol", "section", "article"}

    def __init__(self, only_class=None):
        super().__init__()  # convert_charrefs=True turns &amp; into & for us
        self.only_class = only_class
        self.inside = only_class is None  # collecting text right now?
        self.done = False
        self.depth = 0
        self.skip = 0  # inside <script>/<style>
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
            return
        if not self.inside and not self.done:
            classes = (dict(attrs).get("class") or "").split()
            if self.only_class in classes:
                self.inside, self.depth = True, 1
            return
        if self.inside and self.only_class:
            self.depth += 1
        if self.inside:
            if tag == "li":
                self.parts.append("\n• ")
            elif tag in self.BLOCK_TAGS:
                self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if self.inside and tag in self.BLOCK_TAGS | {"li"}:
            self.parts.append("\n")
        if self.inside and self.only_class:
            self.depth -= 1
            if self.depth == 0:
                self.inside, self.done = False, True

    def handle_data(self, data):
        if self.inside and not self.skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts).replace("\xa0", " ")
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.split("\n")]
        text = "\n".join(lines)
        text = re.sub(r"\n• \n", "\n", text)   # empty bullets
        text = re.sub(r"\n{3,}", "\n\n", text)  # at most one blank line
        return text.strip()


def html_to_text(html, only_class=None):
    parser = TextExtractor(only_class)
    parser.feed(html or "")
    return parser.text()


def describe_oracle(careers_url, job_url, external_id):
    host, site = parse_oracle_url(careers_url)
    finder = 'ById;Id="%s",siteNumber=%s' % (external_id, site)
    url = ("https://%s/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
           "?expand=all&onlyData=true&finder=%s" % (host, quote(finder, safe=";,=")))
    items = fetch_json(url).get("items") or [{}]
    job = items[0]
    sections = []
    for key, heading in [("ExternalDescriptionStr", ""),
                         ("ExternalResponsibilitiesStr", "Responsibilities"),
                         ("ExternalQualificationsStr", "Qualifications")]:
        text = html_to_text(job.get(key))
        if text:
            sections.append((heading + "\n" if heading else "") + text)
    return "\n\n".join(sections)


def describe_successfactors(careers_url, job_url, external_id):
    return html_to_text(fetch_text(job_url), only_class="jobdescription")


def describe_greenhouse(careers_url, job_url, external_id):
    token = urlparse(careers_url).path.strip("/").split("/")[0]
    data = fetch_json("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s"
                      % (token, external_id))
    import html as html_module  # Greenhouse sends HTML with &lt; escapes
    return html_to_text(html_module.unescape(data.get("content", "")))


def describe_lever(careers_url, job_url, external_id):
    slug = urlparse(careers_url).path.strip("/").split("/")[0]
    data = fetch_json("https://api.lever.co/v0/postings/%s/%s" % (slug, external_id))
    parts = [data.get("descriptionPlain", "")]
    for section in data.get("lists", []):
        parts.append(section.get("text", "") + "\n" + html_to_text(section.get("content", "")))
    parts.append(data.get("additionalPlain", ""))
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


# ---------------------------------------------------------------------------
# Hiredly (Malaysian job site). Its robots.txt allows reading job lists,
# and each page carries the jobs as data (Next.js "__NEXT_DATA__").
# Careers URL: any Hiredly job list, e.g.
#   https://my.hiredly.com/jobs-in-financial-services-banking/in-kuala-lumpur
# Unlike a company's own site, every job here can be from a different
# employer, so each job also carries "employer".
# ---------------------------------------------------------------------------

HIREDLY_MAX_PAGES = 5  # 30 jobs a page; newest first, so 150 is plenty


def hiredly_page_data(url):
    html = fetch_text(url)
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise SourceError("Couldn't read this Hiredly page. Use a Hiredly job list link.")
    try:
        return json.loads(match.group(1))["props"]["pageProps"]
    except (ValueError, KeyError):
        raise SourceError("Couldn't read this Hiredly page. Use a Hiredly job list link.")


def fetch_hiredly(careers_url):
    parts = urlparse(careers_url)
    if not parts.netloc.endswith("hiredly.com"):
        raise SourceError("Hiredly links look like https://my.hiredly.com/jobs-in-...")
    base = "%s://%s%s" % (parts.scheme or "https", parts.netloc, parts.path)

    jobs, seen = [], set()
    for page in range(1, HIREDLY_MAX_PAGES + 1):
        if page > 1:
            time.sleep(PAGE_DELAY_SECONDS)
        data = hiredly_page_data(base + ("?page=%d" % page if page > 1 else ""))
        listed = data.get("jobs") or []
        fresh = [j for j in listed if j.get("id") and j["id"] not in seen]
        if not fresh:
            break
        for job in fresh:
            seen.add(job["id"])
            skills = ", ".join(s.get("name", "") for s in job.get("skills") or [] if s.get("name"))
            summary = clean_text((job.get("gptSummary") or "").replace("•", " "))
            jobs.append({
                "externalId": job["id"],
                "title": clean_text(job.get("title")),
                "employer": clean_text((job.get("company") or {}).get("name")),
                "location": clean_text(job.get("stateRegion") or job.get("location")),
                "postedDate": (job.get("activeAt") or "")[:10],
                "url": "https://my.hiredly.com/jobs/" + job.get("slug", ""),
                "description": (summary + (" Skills: " + skills if skills else "")).strip(),
                # Hiredly says how many years of experience each job needs
                "minYears": job.get("minYearsExperience")
                            if isinstance(job.get("minYearsExperience"), int) else None,
            })
    return jobs


def describe_hiredly(careers_url, job_url, external_id):
    job = (hiredly_page_data(job_url).get("job") or {})
    parts = [html_to_text(job.get(key) or "") for key in ("description", "requirements")
             if isinstance(job.get(key), str)]
    return "\n\n".join(p for p in parts if p)


DESCRIBERS = {
    "oracle": describe_oracle,
    "successfactors": describe_successfactors,
    "greenhouse": describe_greenhouse,
    "lever": describe_lever,
    "hiredly": describe_hiredly,
}


def fetch_description(source, careers_url, job_url, external_id):
    """Full description of one job as plain text ('' if not available)."""
    if source not in DESCRIBERS:
        return ""
    return DESCRIBERS[source](careers_url, job_url, external_id)


# ---------------------------------------------------------------------------
# One entry point for the rest of the app
# ---------------------------------------------------------------------------

FETCHERS = {
    "oracle": fetch_oracle,
    "successfactors": fetch_successfactors,
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "hiredly": fetch_hiredly,
}


def fetch_jobs(source, careers_url):
    """Get the current job list for one company."""
    if source == "manual":
        raise SourceError("This company is checked manually.")
    if source not in FETCHERS:
        raise SourceError("Unknown hiring system: %s" % source)
    return FETCHERS[source](careers_url)


def detect_source(careers_url):
    """Guess the hiring system from a careers URL.

    Easy cases are recognised from the address itself. Otherwise we try
    the SuccessFactors job page, and fall back to "manual".
    """
    host = urlparse(careers_url).netloc.lower()
    if "oraclecloud.com" in host:
        return "oracle"
    if "greenhouse.io" in host:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if host.endswith("hiredly.com"):
        return "hiredly"
    try:
        fetch_successfactors(careers_url)
        return "successfactors"
    except SourceError:
        return "manual"
