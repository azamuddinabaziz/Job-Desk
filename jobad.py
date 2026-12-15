"""
jobad.py - read a job ad you copied from any site (JobStreet, LinkedIn,
Indeed, a company page...) and guess the company, role, location,
recruiter email, link and years of experience.

It only reads the text YOU paste. It never visits those sites, so it
stays within their rules. These are guesses: the form shows them for you
to check before anything is saved.
"""

import re

from matching import years_required

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LINK_PATTERN = re.compile(r"https?://[^\s<>\"')]+")

# "Job title: Credit Analyst", "Company Name - Maybank", ...
ROLE_LABEL = re.compile(r"^(?:job\s*title|position|role|title|vacancy)\s*[:\-–]\s*(.+)$", re.I)
COMPANY_LABEL = re.compile(r"^(?:company(?:\s*name)?|employer|organi[sz]ation|hiring\s*company)\s*[:\-–]\s*(.+)$", re.I)
LOCATION_LABEL = re.compile(r"^(?:location|work\s*location|job\s*location)\s*[:\-–]\s*(.+)$", re.I)

# Words that usually mean "this line is a company name"
COMPANY_WORDS = re.compile(
    r"\b(sdn\.?\s*bhd\.?|berhad|bhd\.?|plc|ltd\.?|limited|inc\.?|group|bank|banking|"
    r"capital|securities|holdings|insurance|takaful|asset management|investments?|"
    r"nasional|corporation|corp\.?)\b", re.I)

# Places in and around the Klang Valley (plus a few common ones)
PLACES = [
    "Kuala Lumpur", "Petaling Jaya", "Shah Alam", "Subang Jaya", "Cyberjaya",
    "Putrajaya", "Puchong", "Klang", "Sepang", "Bangsar", "Mont Kiara",
    "Damansara", "Cheras", "Ampang", "Kajang", "Bangi", "Seri Kembangan",
    "Sunway", "Bukit Jalil", "KL Sentral", "TRX", "Selangor", "Penang",
    "Johor", "Melaka", "Malaysia", "Remote", "Hybrid",
]
PLACE_PATTERN = re.compile(r"\b(" + "|".join(re.escape(p) for p in PLACES) + r")\b", re.I)

# Lines that are buttons, headings or job-site clutter, never the role
SKIP_LINES = re.compile(
    r"^(job description|about the job|about the role|about us|about the company|"
    r"job details|job summary|overview|responsibilities|requirements|qualifications|"
    r"apply|apply now|quick apply|easy apply|save|saved|share|report|show more|see more|"
    r"full[\s-]?time|part[\s-]?time|contract|permanent|temporary|internship|"
    r"featured|new|actively hiring|promoted|be an early applicant|"
    r"job type.*|work type.*|salary.*|posted.*|.*\bago|rm\s?[\d,].*|myr.*|"
    r"\d+\s+applicants?.*|.*(?:classification|industry):.*)$", re.I)


def clean(text):
    """Tidy one line: strip spaces, bullets and trailing separators."""
    return re.sub(r"\s+", " ", text).strip(" \t•·|-–—:")


def looks_like_place(line):
    """True if the line is mostly a location, e.g. 'Kuala Lumpur, Malaysia'."""
    if not PLACE_PATTERN.search(line):
        return False
    rest = PLACE_PATTERN.sub("", line)
    return len(re.sub(r"[\W\d]+", "", rest)) <= 12  # little else on the line


def could_be_role(line):
    """A short, title-like line: not a sentence, link, email or clutter."""
    words = line.split()
    return (3 <= len(line) <= 100 and 1 <= len(words) <= 12
            and not line.endswith(".") and "@" not in line and "http" not in line
            and re.search(r"[A-Za-z]", line) is not None
            and not SKIP_LINES.match(line) and not looks_like_place(line))


def parse_job_ad(text):
    """Return a dict of guesses. A missing guess is an empty string / None."""
    text = (text or "")[:30000]
    lines = [clean(line) for line in text.splitlines()]
    lines = [line for line in lines if line]

    result = {"company": "", "role": "", "location": "", "recruiterEmail": "",
              "link": "", "minYears": years_required(text)}

    # 1. Easy ones: an email address and a web link anywhere in the ad
    emails = [e for e in EMAIL_PATTERN.findall(text)
              if not re.match(r"(no-?reply|donotreply)", e, re.I)]
    if emails:
        result["recruiterEmail"] = emails[0].rstrip(".")
    links = LINK_PATTERN.findall(text)
    if links:
        result["link"] = links[0].rstrip(".,;")

    # 2. Labelled lines, e.g. "Company: Maybank"
    for line in lines:
        for pattern, key in ((ROLE_LABEL, "role"), (COMPANY_LABEL, "company"),
                             (LOCATION_LABEL, "location")):
            found = pattern.match(line)
            if found and not result[key]:
                result[key] = clean(found.group(1))[:120]

    # 3. LinkedIn style: "Maybank · Kuala Lumpur, Malaysia · 2 days ago"
    #    (only near the top, where the job header is)
    top = lines[:12]
    for line in top:
        raw_parts = [clean(p) for p in re.split(r"\s+[·|•]\s+", line)]
        parts = [p for p in raw_parts if p]
        if len(parts) >= 2:
            if not result["company"] and could_be_role(parts[0]) and not SKIP_LINES.match(parts[0]):
                result["company"] = parts[0]
            for part in parts[1:]:
                if not result["location"] and PLACE_PATTERN.search(part):
                    result["location"] = part
            break

    # 4. The header: the role is usually the first title-like line, the
    #    company is the line with "Bhd", "Bank", ... or the line after the role
    role_index = None
    if not result["role"]:
        for i, line in enumerate(top):
            if could_be_role(line) and line != result["company"] \
                    and not (COMPANY_WORDS.search(line) and i > 0):
                result["role"] = line
                role_index = i
                break
    if not result["company"]:
        for line in top:
            if line != result["role"] and COMPANY_WORDS.search(line) and len(line) <= 80 \
                    and not line.endswith("."):
                result["company"] = line
                break
    if not result["company"] and role_index is not None and role_index + 1 < len(top):
        nxt = top[role_index + 1]
        if could_be_role(nxt):
            result["company"] = nxt

    # 5. Location: the first line near the top that is mostly a place
    if not result["location"]:
        for line in top:
            if looks_like_place(line) and len(line) <= 80:
                result["location"] = line
                break
    if not result["location"]:
        place = PLACE_PATTERN.search(text)
        if place:
            result["location"] = place.group(1)

    return result
