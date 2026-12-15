"""
ats.py - an ATS (Applicant Tracking System) check for a tailored resume.

It follows the rules of the "resume-ats-optimizer" skill installed in
Claude Code (~/.claude/skills/resume-ats-optimizer/SKILL.md), turned into
plain code so it runs for free, every time, with no AI:

  1. Format checklist: single column, standard headings, contact details
     in the body, ATS-safe font and sizes, consistent dates, file name...
  2. Keyword match: which skills the job ad asks for appear in the resume
     (exact phrase, or a different wording of the same skill), where they
     appear, and how often.
       Match score = keywords matched / keywords the job asks for x 100
  3. The skill's HONESTY RULE: missing keywords are listed as gaps and are
     NEVER added to the resume. "Worded differently" suggestions say to
     use the job's phrase ONLY if it truly describes what you did.

A lower honest score is better than a higher invented one.
"""

import re

import skills as skills_module

STANDARD_HEADINGS = ["Professional Summary", "Professional Experience", "Education",
                     "Projects", "Skills"]
FONT = "Calibri / Arial"          # set in style.css (.paper)
BODY_PT, NAME_PT = 10.5, 16       # body 10-12pt, name 14-16pt
DATE_PATTERN = re.compile(
    r"^((Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{4}|\d{2}/\d{4}|\d{4}|Present|Current|Now)$",
    re.I)


def resume_sections(content):
    """The resume's text, split by where it appears (summary/experience/skills/...)."""
    roles = content.get("roles", [])
    return {
        "summary": content.get("summary", ""),
        "experience": "\n".join(
            [r.get("title", "") for r in roles] + [b for r in roles for b in r.get("bullets", [])]),
        "education": "\n".join(
            e.get("qualification", "") + " " + " ".join(e.get("details", []))
            for e in content.get("education", [])),
        "projects": "\n".join(
            p.get("name", "") + " " + " ".join(p.get("bullets", []))
            for p in content.get("projects", [])),
        "skills": "\n".join(", ".join(g.get("items", [])) for g in content.get("skills", [])),
    }


def normal(text):
    return " " + re.sub(r"\s+", " ", (text or "").lower()) + " "


def count_phrase(text, phrase):
    """How many times a phrase appears (whole words at the start)."""
    if phrase.startswith(" ") or phrase.endswith(" "):
        return text.count(phrase)
    return len(re.findall(r"\b" + re.escape(phrase), text))


def keyword_report(content, job_text):
    """Every skill the job ad mentions, and how the resume covers it."""
    job = normal(job_text)
    sections = {name: normal(text) for name, text in resume_sections(content).items()}
    whole = " ".join(sections.values())

    rows = []
    for name, phrases in skills_module.SKILLS:
        job_phrases = [p for p in phrases if count_phrase(job, p)]
        if not job_phrases:
            continue
        job_count = sum(count_phrase(job, p) for p in job_phrases)
        exact = sum(count_phrase(whole, p) for p in job_phrases)
        other = [p.strip() for p in phrases if p not in job_phrases and count_phrase(whole, p)]
        found_in = [s for s, text in sections.items()
                    if any(count_phrase(text, p) for p in phrases)]
        if exact:
            status = "found"
        elif other:
            status = "worded"   # you have it, but in different words
        else:
            status = "gap"
        rows.append({
            "skill": name,
            "jobSays": job_phrases[0].strip(),
            "jobCount": job_count,
            "critical": job_count >= 2,  # mentioned 2+ times = must have
            "status": status,
            "resumeCount": sum(count_phrase(whole, p) for p in phrases),
            "youSay": other[0] if other else "",
            "foundIn": found_in,
        })
    rows.sort(key=lambda r: (not r["critical"], r["status"] == "found", -r["jobCount"]))
    return rows


def format_checks(content, file_name):
    """The skill's ATS compatibility checklist. Each item: ok / warn."""
    header = content.get("header", {})
    checks = []

    def add(ok, text, fix=""):
        checks.append({"ok": bool(ok), "text": text, "fix": "" if ok else fix})

    add(True, "Single column, no tables, text boxes, images or charts")
    add(True, "Text-based PDF (an ATS can read every word), A4 size")
    add(header.get("name") and header.get("email") and header.get("phone"),
        "Name, email and phone in the body (not a header/footer)",
        "Add your name, email and phone to your Master profile.")
    add(not re.search(r"[^A-Za-z0-9@._+\-]", header.get("email", "")),
        "Email has no special characters", "Use a plain email address.")
    add(len(re.findall(r"\d{3}[\s-]?\d{3,4}[\s-]?\d{3,4}", header.get("phone", ""))) <= 1,
        "One phone number", "Keep just one phone number.")

    headings = ["Professional Summary"] if content.get("summary") else []
    headings += ["Professional Experience", "Education"]
    headings += ["Projects"] if content.get("projects") else []
    headings += ["Skills"] if content.get("skills") else []
    add(content.get("summary"), "Standard headings: " + ", ".join(headings),
        "Add a summary to your Master profile: ATS and recruiters read it first.")
    add(True, "ATS-safe font (%s), body %.1fpt, name %dpt" % (FONT, BODY_PT, NAME_PT))
    add(True, "Standard bullet points (•)")

    dates = []
    for item in content.get("roles", []) + content.get("education", []):
        dates += [d.strip() for d in re.split(r"\s[–-]\s", item.get("dates", "")) if d.strip()]
    styles = {("month" if re.match(r"^[A-Za-z]", d) else "number") for d in dates
              if d.lower() not in ("present", "current", "now")}
    add(all(DATE_PATTERN.match(d) for d in dates) and len(styles) <= 1,
        "Dates in one consistent format",
        "Write every date the same way in your Master profile, e.g. 'August 2024'.")

    add(re.match(r"^[A-Za-z]+(_[A-Za-z]+)*_Resume\.pdf$", file_name or ""),
        "File name: " + (file_name or "?"), "Name the file FirstName_LastName_Resume.pdf.")
    return checks


def bullets_without_numbers(content):
    """Bullets with no figure. The skill says: ask for the REAL number, never guess."""
    return [b for r in content.get("roles", []) for b in r.get("bullets", [])
            if not re.search(r"\d", b)]


def ats_report(content, job_text, file_name):
    """The full report, shaped like the skill's 'ATS COMPATIBILITY REPORT'."""
    keywords = keyword_report(content, job_text)
    total = len(keywords)
    found = sum(1 for k in keywords if k["status"] == "found")
    worded = sum(1 for k in keywords if k["status"] == "worded")
    match = round(100 * (found + worded) / total) if total else None
    exact_match = round(100 * found / total) if total else None

    checks = format_checks(content, file_name)
    format_score = round(100 * sum(c["ok"] for c in checks) / len(checks))
    overall = format_score if match is None else round(0.7 * match + 0.3 * format_score)

    # Repeated far more than the skill's "2-4 times" guide looks stuffed
    stuffed = [k["skill"] for k in keywords if k["resumeCount"] > 6]
    # Must-have keywords you have, but only mention once
    only_once = [k["skill"] for k in keywords
                 if k["critical"] and k["status"] == "found" and k["resumeCount"] == 1]
    return {
        "overall": overall,
        "matchScore": match,            # counts "worded differently" as matched
        "exactMatchScore": exact_match,  # only the job's exact phrases
        "formatScore": format_score,
        "keywords": keywords,
        "formatChecks": checks,
        "stuffed": stuffed,
        "onlyOnce": only_once,
        "noNumbers": bullets_without_numbers(content),
        "keywordsTotal": total,
    }


# ===========================================================================
# Cover letters: the "ATS and relevance summary"
# ===========================================================================
# Your master cover letter prompt's quality control (Phase 6) and the
# cover-letter-generator skill's checklist, turned into checks that can be
# measured. Keyword score here = of the job's keywords YOU HAVE, how many
# the letter uses. Real gaps don't count against you: they must never be
# claimed in a letter.

GENERIC_OPENINGS = ["i am writing to", "i am very excited to apply", "i am excited to apply",
                    "perfect candidate", "saw your advertisement", "saw your job",
                    "saw your posting", "to whom it may concern"]
PASSIVE_CLOSINGS = ["look forward to hearing from you", "please find my resume",
                    "please find attached", "at your convenience"]
CLICHES = ["passionate", "dynamic", "team player", "hard-working", "hardworking",
           "results-driven", "go-getter", "synergy", "think outside the box", "prestigious",
           "renowned", "self-starter", "proven track record", "perfect fit", "dream job",
           "leverage my"]
WORDS_MIN, WORDS_MAX = 250, 350
LONG_SENTENCE = 35


def letter_paragraphs(content):
    return [p for p in [content.get("opening", "")] + list(content.get("paragraphs", []))
            + [content.get("closing", "")] if p and p.strip()]


def split_sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'“])", text.strip()) if s]


def cover_report(content, job_text, profile_text):
    paragraphs = letter_paragraphs(content)
    body = " ".join(paragraphs)
    letter = normal(body)
    profile = normal(profile_text)
    word_count = len(re.findall(r"[A-Za-z0-9][^\s]*", body))
    sentences = [s for p in paragraphs for s in split_sentences(p)]

    # Keywords: the job's skills, and whether the letter / your profile has them
    job = normal(job_text)
    keywords = []
    for name, phrases in skills_module.SKILLS:
        job_phrases = [p for p in phrases if count_phrase(job, p)]
        if not job_phrases:
            continue
        in_letter = sum(count_phrase(letter, p) for p in phrases)
        if in_letter:
            status = "found"
        elif skills_module.mentions(profile, phrases):
            status = "could"   # you have it; the letter doesn't mention it
        else:
            status = "gap"     # not in your profile: never claim it
        keywords.append({
            "skill": name,
            "jobSays": job_phrases[0].strip(),
            "critical": sum(count_phrase(job, p) for p in job_phrases) >= 2,
            "status": status,
            "letterCount": in_letter,
        })
    keywords.sort(key=lambda k: (["found", "could", "gap"].index(k["status"]), not k["critical"]))
    yours = [k for k in keywords if k["status"] != "gap"]
    match = round(100 * sum(k["status"] == "found" for k in yours) / len(yours)) if yours else None

    checks = []

    def add(ok, text, fix=""):
        checks.append({"ok": bool(ok), "text": text, "fix": "" if ok else fix})

    first = paragraphs[0] if paragraphs else ""
    last = paragraphs[-1] if paragraphs else ""
    lower_first, lower_last = first.lower(), last.lower()
    role, company = (content.get("role") or "").lower(), (content.get("company") or "").lower()

    add(WORDS_MIN <= word_count <= WORDS_MAX, "Length %d words (target %d–%d)" % (
        word_count, WORDS_MIN, WORDS_MAX),
        "Too short: add one more piece of real evidence." if word_count < WORDS_MIN
        else "Too long: cut any sentence that doesn't strengthen your case.")
    add(3 <= len(paragraphs) <= 5, "%d paragraphs (target 3–5)" % len(paragraphs),
        "Aim for opening, experience, value and closing.")
    add((not role or role in lower_first) and (not company or company.split(" ")[0] in lower_first),
        "Opening names the exact role and company", "Name the role and company in the first paragraph.")
    add(not any(p in lower_first for p in GENERIC_OPENINGS),
        "No generic opening (“I am writing to apply…”)",
        "Open with a hook: the job's main need and your matching experience.")
    add(not re.match(r"^i\b", lower_first.strip()), "Doesn't start with “I”",
        "Start with them or a hook, as the skill suggests.")
    add(re.search(r"\d", body), "At least one real figure or result",
        "Add a real number from your profile (never a guess).")
    i_starts = sum(1 for s in sentences if re.match(r"^I\b", s))
    add(not sentences or i_starts <= 0.5 * len(sentences),
        "Balanced use of “I” (%d of %d sentences start with it)" % (i_starts, len(sentences)),
        "Turn some sentences toward the employer's needs.")
    long_ones = [s for s in sentences if len(s.split()) > LONG_SENTENCE]
    add(not long_ones, "Sentences under %d words" % LONG_SENTENCE,
        "%d long sentence(s): split them." % len(long_ones))
    cliches = [c for c in CLICHES if c in letter]
    add(not cliches, "No clichés or empty jargon", "Remove: " + ", ".join(cliches) + ".")
    stuffed = ["%s (%d×)" % (k["skill"], k["letterCount"]) for k in keywords
               if k["letterCount"] > 3 and k["skill"] != "Research"]  # too common to count
    add(not stuffed, "No keyword stuffing",
        "Used often: " + ", ".join(stuffed) + ". Vary the wording if you can.")
    add(re.search(r"\b(discuss|conversation|meet|interview|speak|talk)", lower_last)
        and not any(p in lower_last for p in PASSIVE_CLOSINGS),
        "Closing invites a conversation (not “I look forward to hearing from you”)",
        "End by inviting a discussion about how you could contribute, and thank them.")
    add(True, "Plain business-letter layout: single column, no tables, images or icons; A4 PDF")

    quality = round(100 * sum(c["ok"] for c in checks) / len(checks))
    overall = quality if match is None else round(0.4 * match + 0.6 * quality)
    return {
        "overall": overall,
        "matchScore": match,
        "qualityScore": quality,
        "wordCount": word_count,
        "keywords": keywords,
        "qualityChecks": checks,
    }
