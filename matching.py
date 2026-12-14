"""
matching.py - give each job a 0-100 match score, for free.

No AI here: just simple, explainable rules based on words in the job
title, description and location. Every point added or removed comes
with a reason, so you can always see WHY a job scored what it did.

You can change the keyword lists on the Job Search page.
"""

import re

# Starting preferences, based on your resume. Editable in the app.
DEFAULT_PREFERENCES = {
    # The KIND of work you want (checked in the job TITLE)
    "roleKeywords": [
        "research", "investment", "investments", "equity", "equities",
        "capital market", "capital markets", "securities", "fund", "funds",
        "portfolio", "asset management", "wealth", "treasury", "credit",
        "risk", "valuation", "ipo", "financial analyst", "investment analyst",
        "research analyst", "graduate", "trainee",
    ],
    # The LEVEL you fit, about 2 years' experience (checked in TITLE)
    "levelKeywords": [
        "executive", "officer", "analyst", "associate", "junior",
        "graduate", "trainee",
    ],
    # Your skills (checked in the TITLE and DESCRIPTION)
    "skillKeywords": [
        "fundamental analysis", "technical analysis", "financial statement",
        "financial analysis", "ratio analysis", "valuation", "due diligence",
        "excel", "data verification", "research", "ipo", "equity",
        "investment", "risk assessment", "automation", "report",
    ],
    # Places you'd work (checked in the LOCATION and TITLE)
    "locations": [
        "kuala lumpur", "putrajaya", "cyberjaya", "sepang", "nilai",
        "petaling jaya", "shah alam", "subang", "klang valley", "selangor",
    ],
    # Might need more experience than you have: small penalty (TITLE)
    "stretchKeywords": [
        "senior", "lead", "specialist",
    ],
    # Not for you at all: these jobs are HIDDEN (TITLE)
    "excludeKeywords": [
        "intern", "interns", "internship", "internships",
        "chargeman", "chargemen",
        # different fields from yours
        "legal", "telemarketing", "cybersecurity", "software engineer",
    ],
    # Senior titles. When a job doesn't say how many years it needs, these
    # titles usually mean 4+ years, so the job is HIDDEN. ("Assistant
    # Manager" is not counted as Manager.)
    "seniorTitles": [
        "manager", "senior manager", "head", "director", "vice president",
        "vp", "avp", "svp", "evp", "chief", "principal",
    ],
}

# Jobs asking for MORE than this many years of experience are hidden.
# You have about 2 years, so up to 3 is still worth a try.
DEFAULT_MAX_YEARS = 3

# Places that are clearly outside the Klang Valley
FAR_AWAY = [
    "penang", "pulau pinang", "johor", "melaka", "malacca", "perak", "ipoh",
    "kedah", "perlis", "kelantan", "terengganu", "pahang", "kuantan",
    "east coast", "sabah", "sarawak", "kota kinabalu", "kuching",
    "labuan", "singapore", "indonesia",
    "thailand", "philippines", "vietnam", "india", "china", "hong kong",
]


def contains(text, phrase):
    """True if `phrase` appears in `text` as whole words (case-insensitive).

    Whole words matter: "risk" should match "Risk Analyst" but the word
    "intern" should NOT match "internal audit".
    """
    return re.search(r"\b" + re.escape(phrase.lower()) + r"\b", text) is not None


# "minimum 5 years", "at least 4 years", "3+ years", "2-5 years",
# "5 years of experience", "five (5) years"
YEARS_PATTERN = re.compile(
    r"(?:(?:minimum|min\.?|at least|over|more than)\s+(?:of\s+)?)?"
    r"(?:[a-z]+\s*\()?(\d{1,2})\)?\s*(?:\+|plus)?\s*"
    r"(?:(?:-|–|to)\s*\d{1,2}\s*)?(?:years?|yrs?)\b",
    re.IGNORECASE)


def years_required(text):
    """The minimum years of experience a job description asks for, or None.

    Only counts numbers followed closely by "experience", so "50 years of
    history" or "a 2-year contract" are ignored. If several are mentioned,
    the smallest is used, so a job is never hidden by mistake.
    """
    found = []
    for match in YEARS_PATTERN.finditer(text or ""):
        after = text[match.end():match.end() + 60].lower()
        before = text[max(0, match.start() - 40):match.start()].lower()
        if "experience" in after or "experience" in before:
            years = int(match.group(1))
            if 0 < years <= 20:
                found.append(years)
    return min(found) if found else None


def hide_reason(job, preferences):
    """Why a job should be hidden (or None). Hidden jobs score 0."""
    title = (job.get("title") or "").lower()

    excluded = [k for k in preferences["excludeKeywords"] if contains(title, k)]
    if excluded:
        return "Hidden: not for you (%s)" % ", ".join(excluded)

    max_years = preferences.get("maxYears", DEFAULT_MAX_YEARS)
    years = job.get("minYears")
    source = "the job site"
    if years is None:
        years = years_required(job.get("description") or "")
        source = "the description"
    if years is not None:
        if years > max_years:
            return "Hidden: asks for %d+ years of experience (from %s; your limit is %d)" % (
                years, source, max_years)
        return None  # years are known and fine: don't guess from the title

    # Years unknown: judge from the title. "Assistant Manager" and
    # "Assistant Vice President" don't count as their senior versions.
    plain_title = re.sub(r"\b(assistant|asst\.?)\s+manager\b", "", title)
    senior = [k for k in preferences.get("seniorTitles", []) if contains(plain_title, k)]
    if senior:
        return "Hidden: title suggests 4+ years of experience (%s)" % ", ".join(senior)
    return None


def score_job(job, preferences):
    """Return (score, reasons) for one job.

    job: {"title", "location", "description", "minYears", ...}
    preferences: lists like DEFAULT_PREFERENCES, plus "maxYears"
    """
    hidden = hide_reason(job, preferences)
    if hidden:
        return 0, [hidden]

    title = (job.get("title") or "").lower()
    location = (job.get("location") or "").lower()
    description = (job.get("description") or "").lower()
    place_text = location + " " + title

    score = 0
    reasons = []

    # 1. Kind of work, from the title (up to 45 points)
    role_hits = [k for k in preferences["roleKeywords"] if contains(title, k)]
    if role_hits:
        points = min(45, 30 + 8 * (len(role_hits) - 1))
        score += points
        reasons.append("+%d role fits: %s" % (points, ", ".join(role_hits)))
    else:
        reasons.append("+0 no role keywords in title")

    # 2. Level, from the title (10 points)
    level_hits = [k for k in preferences["levelKeywords"] if contains(title, k)]
    if level_hits:
        score += 10
        reasons.append("+10 level fits: %s" % ", ".join(level_hits))

    # 3. Skills in title or description (up to 20 points)
    skill_text = title + " " + description
    skill_hits = [k for k in preferences["skillKeywords"] if contains(skill_text, k)]
    if skill_hits:
        points = min(20, 5 * len(skill_hits))
        score += points
        reasons.append("+%d skills mentioned: %s" % (points, ", ".join(skill_hits)))

    # 4. Location (up to 25 points, or a penalty if far away)
    near = [p for p in preferences["locations"] if contains(place_text, p)]
    far = [p for p in FAR_AWAY if contains(place_text, p)]
    if near:
        score += 25
        reasons.append("+25 in your area: %s" % near[0].title())
    elif far:
        score -= 30
        reasons.append("-30 outside your area: %s" % far[0].title())
    else:
        score += 10
        reasons.append("+10 location not specific (%s), check it"
                       % (job.get("location") or "not given"))

    # 5. Might be a stretch
    stretch = [k for k in preferences["stretchKeywords"] if contains(title, k)]
    if stretch:
        score -= 15
        reasons.append("-15 may need more experience: %s" % ", ".join(stretch))

    # 6. Experience asked for, when known (and within your limit)
    years = job.get("minYears")
    if years is None:
        years = years_required(job.get("description") or "")
    if years == 0:
        reasons.append("+0 no minimum experience asked")
    elif years is not None:
        reasons.append("+0 asks for %d+ years of experience: fits" % years)

    # Never 0 for a visible job: 0 means hidden
    return max(1, min(100, score)), reasons
