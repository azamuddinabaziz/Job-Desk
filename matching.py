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
        "manager", "senior", "lead", "principal", "specialist",
    ],
    # Clearly too senior or not for you: big penalty (TITLE)
    "excludeKeywords": [
        "senior manager", "head", "director", "vice president", "avp",
        "svp", "evp", "chief", "intern", "chargeman", "chargemen",
        # different fields from yours
        "legal", "telemarketing", "cybersecurity", "software engineer",
    ],
}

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


def score_job(job, preferences):
    """Return (score, reasons) for one job.

    job: {"title", "location", "description", ...}
    preferences: lists like DEFAULT_PREFERENCES
    """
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

    # 5. Too senior / not suitable
    excluded = [k for k in preferences["excludeKeywords"] if contains(title, k)]
    if excluded:
        score -= 40
        reasons.append("-40 probably not suitable: %s" % ", ".join(excluded))
    else:
        stretch = [k for k in preferences["stretchKeywords"] if contains(title, k)]
        if stretch:
            score -= 15
            reasons.append("-15 may need more experience: %s" % ", ".join(stretch))

    return max(0, min(100, score)), reasons
