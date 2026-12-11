"""
tailor.py - the free resume tailor.

How it works (no paid AI needed):
  1. Your MASTER PROFILE is the only source of truth. Every line in it
     becomes a numbered "fact" (R1.2 = role 1, bullet 2).
  2. build_prompt() writes a prompt with strict "don't invent anything"
     rules, your facts, and the job description. You paste it into your
     normal Claude chat.
  3. Claude replies with JSON. check_reply() then checks EVERY line with
     plain code, so the safety doesn't depend on trusting the AI:
       - it must name the facts it used, and those facts must exist
       - every number must appear in those facts (no made-up 40%)
       - words taken from the job ad that appear nowhere in your profile
         are flagged (the classic way resumes get "padded")
       - every skill listed must be in your profile
  4. Lines that fail can't be used. Lines that look suspicious start
     unticked, so they're only included if you decide they're true.
     You review everything before saving.
"""

import json
import re

# ---------------------------------------------------------------------------
# The profile -> numbered facts
# ---------------------------------------------------------------------------

EMPTY_PROFILE = {
    "name": "", "location": "", "phone": "", "email": "", "linkedin": "",
    "summary": "",
    "roles": [],      # {"title","company","location","start","end","bullets":[...]}
    "education": [],  # {"qualification","school","start","end","details":[...]}
    "projects": [],   # {"name","bullets":[...]}
    "skills": [],     # {"category","items": "comma, separated"}
    "extras": [],     # other true facts: certifications, awards, ...
}


def date_range(item):
    parts = [p for p in (item.get("start", ""), item.get("end", "")) if p]
    return " – ".join(parts)


def profile_facts(profile):
    """Every fact in the profile as an ordered list of (id, text)."""
    facts = []
    if profile.get("summary"):
        facts.append(("S1", "Summary: " + profile["summary"]))

    for r, role in enumerate(profile.get("roles", []), start=1):
        facts.append(("R%d" % r, "Role: %s at %s (%s)" % (
            role.get("title", ""), role.get("company", ""), date_range(role))))
        for b, bullet in enumerate(role.get("bullets", []), start=1):
            facts.append(("R%d.%d" % (r, b), bullet))

    for d, edu in enumerate(profile.get("education", []), start=1):
        facts.append(("D%d" % d, "Education: %s, %s (%s)" % (
            edu.get("qualification", ""), edu.get("school", ""), date_range(edu))))
        for i, detail in enumerate(edu.get("details", []), start=1):
            facts.append(("D%d.%d" % (d, i), detail))

    for p, project in enumerate(profile.get("projects", []), start=1):
        facts.append(("P%d" % p, "Project: " + project.get("name", "")))
        for b, bullet in enumerate(project.get("bullets", []), start=1):
            facts.append(("P%d.%d" % (p, b), bullet))

    for k, group in enumerate(profile.get("skills", []), start=1):
        facts.append(("K%d" % k, "Skills – %s: %s" % (group.get("category", ""),
                                                      group.get("items", ""))))

    for x, extra in enumerate(profile.get("extras", []), start=1):
        facts.append(("X%d" % x, extra))

    return facts


# ---------------------------------------------------------------------------
# Step 2: the prompt
# ---------------------------------------------------------------------------

PROMPT_TEMPLATE = """You are helping me tailor my resume for one specific job.

STRICT RULES (follow every one):
1. Use ONLY the facts in MY PROFILE below. Do not add any skill, tool, qualification, employer, job title, date, number, responsibility or achievement that is not stated there.
2. You may choose which facts to use, reorder them, shorten them, combine closely related facts, and reword them so they speak to this job, but the meaning must stay true to the facts.
3. Copy every number exactly as written in my facts (e.g. "100+", "30%", "3.81"). Never estimate, round or add numbers.
4. Every line you write must list the IDs of the facts it is based on, in "sources".
5. Never borrow the job ad's wording for skills or experience I don't have. If the job asks for something my profile does not show, list it in "gaps" instead. Never put it in the resume.
6. Job titles, company names, dates and education are added automatically from my profile. Don't write them.
7. Reply with ONLY the JSON described at the end. No other text.

MY PROFILE (facts with IDs):
{facts}

THE JOB:
Company: {company}
Role: {role}
Description:
{description}

REPLY FORMAT (JSON only):
{{
  "summary": {{"text": "2-3 sentences aimed at this job", "sources": ["S1", "R1.2"]}},
  "roles": [
    {{"role": "R1", "bullets": [{{"text": "...", "sources": ["R1.1"]}}]}}
  ],
  "projects": [
    {{"project": "P1", "bullets": [{{"text": "...", "sources": ["P1.1"]}}]}}
  ],
  "skills": [
    {{"category": "...", "items": ["...", "..."], "sources": ["K1"]}}
  ],
  "matches": ["a job requirement, and which fact ID shows I meet it"],
  "gaps": ["a job requirement my profile does not show"]
}}

Include every role ({role_ids}) with 2-6 bullets each, most relevant to this job first. Include a project only if it is relevant. In "skills", list only skills that appear in my profile, most relevant first.
"""


def build_prompt(profile, company, role, description):
    facts = profile_facts(profile)
    role_ids = ", ".join("R%d" % i for i in range(1, len(profile.get("roles", [])) + 1))
    return PROMPT_TEMPLATE.format(
        facts="\n".join("[%s] %s" % (fid, text) for fid, text in facts),
        company=company or "(not given)",
        role=role or "(not given)",
        description=(description or "(not given)").strip(),
        role_ids=role_ids or "none",
    )


# ---------------------------------------------------------------------------
# Step 3: checking the reply
# ---------------------------------------------------------------------------

# Very common words we never flag
STOPWORDS = set("""
a about above across after again against all also am an and any are as at be
because been before being below between both but by can could did do does
doing down during each few for from further had has have having he her here
hers him his how i if in into is it its itself just me more most my no nor
not now of off on once only or other our ours out over own same she should so
some such than that the their them then there these they this those through
to too under until up very was we were what when where which while who whom
why will with within would you your yours across using used use per via
including include includes based strong ability able well within across
""".split())


# Ordinary resume wording that rephrases facts without claiming anything
# new. These never trigger the "new words" warning.
REWORDING_WORDS = set("""
achieved assisted carried collaborated combined completed conducted contributed
coordinated created delivered demonstrated developed drove enabled enhanced
ensured executed facilitated handled helped helping identified improved
improving involved leveraged leveraging maintained monitored performed
prepared produced provided resulting results shortened streamlined
strengthened supported supporting utilised utilized worked working
various key relevant multiple several range wide daily regular regularly
team teams work experience role roles responsibilities tasks including
effectively efficiently accurately consistently proven solid hands
""".split())


def words(text):
    return re.findall(r"[a-z][a-z\-&]+", (text or "").lower())


def stem(word):
    """Crude word root, so 'analysed', 'analysis', 'analyst' look alike."""
    word = word.strip("-&")
    return word[:5] if len(word) > 5 else word


def numbers(text):
    """Numbers in a piece of text, normalised: '12,000+' -> '12000'."""
    found = re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")
    return {n.replace(",", "").rstrip(".") for n in found}


def parse_reply(reply_text):
    """Pull the JSON object out of whatever was pasted (it may be wrapped
    in ```json fences or have a sentence before it)."""
    text = (reply_text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("Couldn't find the JSON in what you pasted. Copy Claude's whole reply.")
    try:
        return json.loads(text[start:end + 1])
    except ValueError as e:
        raise ValueError("The pasted reply isn't valid JSON (%s). Ask Claude to "
                         "\"reply again with only valid JSON\"." % e)


def check_line(text, sources, facts, profile_stems, job_stems, expected_prefix=None):
    """Check one line. Returns (status, issues). status: ok / warning / error."""
    errors, warnings = [], []
    sources = [str(s).strip() for s in (sources or []) if str(s).strip()]

    if not text.strip():
        errors.append("Empty line.")
    if not sources:
        errors.append("No source facts listed, so it can't be checked.")

    unknown = [s for s in sources if s not in facts]
    if unknown:
        errors.append("Refers to facts that don't exist: %s." % ", ".join(unknown))

    if expected_prefix:
        foreign = [s for s in sources if s in facts and not s.startswith(expected_prefix + ".")
                   and s != expected_prefix and not s.startswith(("K", "X", "S"))]
        if foreign:
            warnings.append("Uses facts from a different role/project: %s." % ", ".join(foreign))

    # Every number must be in the cited facts
    source_text = " ".join(facts[s] for s in sources if s in facts)
    missing_numbers = sorted(numbers(text) - numbers(source_text))
    if missing_numbers:
        errors.append("Number(s) not found in the cited facts: %s." % ", ".join(missing_numbers))

    # Meaningful words that appear nowhere in your profile. Those copied
    # from the job ad are the classic sign of a padded resume.
    new_words = sorted({w for w in words(text)
                        if len(w) >= 3 and w not in STOPWORDS
                        and w not in REWORDING_WORDS and stem(w) not in profile_stems})
    from_job_ad = [w for w in new_words if stem(w) in job_stems]
    other_new = [w for w in new_words if stem(w) not in job_stems]
    if from_job_ad:
        warnings.append("Words from the job ad that aren't in your profile: %s. "
                        "Make sure this is still true." % ", ".join(from_job_ad))
    if other_new:
        warnings.append("New words not in your profile: %s. Check the meaning "
                        "hasn't changed." % ", ".join(other_new))

    status = "error" if errors else "warning" if warnings else "ok"
    return status, errors + warnings


def check_reply(profile, job_description, reply_text):
    """Check Claude's reply against your profile. Raises ValueError if the
    reply can't be read at all."""
    return check_resume_data(profile, job_description, parse_reply(reply_text))


def check_resume_data(profile, job_description, data):
    """The resume checks, on an already-read reply (a dict)."""
    if not isinstance(data, dict):
        data = {}
    facts = dict(profile_facts(profile))
    all_profile_text = " ".join(facts.values())
    profile_stems = {stem(w) for w in words(all_profile_text)}
    job_stems = {stem(w) for w in words(job_description)}

    lines = []

    def add(section, ref, text, sources, expected_prefix=None):
        status, issues = check_line(text, sources, facts, profile_stems, job_stems,
                                    expected_prefix)
        lines.append({
            "id": len(lines) + 1,
            "section": section,     # summary / role / project / skill
            "ref": ref,             # e.g. R1 or the skill category
            "text": text.strip(),
            "sources": [str(s) for s in (sources or [])],
            "status": status,
            "issues": issues,
            # Only clean lines start ticked. Warnings wait for you to
            # tick them; errors can never be included.
            "include": status == "ok",
        })

    summary = data.get("summary") or {}
    if isinstance(summary, dict) and summary.get("text"):
        add("summary", "S", str(summary["text"]), summary.get("sources"))

    role_count = len(profile.get("roles", []))
    for role in data.get("roles") or []:
        ref = str(role.get("role", ""))
        if ref not in ["R%d" % i for i in range(1, role_count + 1)]:
            continue  # unknown role: ignored (we never invent roles)
        for bullet in role.get("bullets") or []:
            add("role", ref, str(bullet.get("text", "")), bullet.get("sources"), ref)

    project_count = len(profile.get("projects", []))
    for project in data.get("projects") or []:
        ref = str(project.get("project", ""))
        if ref not in ["P%d" % i for i in range(1, project_count + 1)]:
            continue
        for bullet in project.get("bullets") or []:
            add("project", ref, str(bullet.get("text", "")), bullet.get("sources"), ref)

    # Skills: each item must literally appear in your profile
    profile_lower = all_profile_text.lower()
    for group in data.get("skills") or []:
        category = str(group.get("category", "Skills")).strip() or "Skills"
        for item in group.get("items") or []:
            item = str(item).strip()
            if not item:
                continue
            known = item.lower() in profile_lower or all(
                stem(w) in profile_stems for w in words(item) if w not in STOPWORDS)
            lines.append({
                "id": len(lines) + 1, "section": "skill", "ref": category,
                "text": item, "sources": [str(s) for s in group.get("sources") or []],
                "status": "ok" if known else "error",
                "issues": [] if known else ["This skill isn't in your profile."],
                "include": known,
            })

    summary_counts = {s: sum(1 for l in lines if l["status"] == s)
                      for s in ("ok", "warning", "error")}
    return {
        "lines": lines,
        "matches": [str(m) for m in data.get("matches") or []],
        "gaps": [str(g) for g in data.get("gaps") or []],
        "counts": summary_counts,
    }


# ---------------------------------------------------------------------------
# Step 4: assemble the final resume from the lines you kept
# ---------------------------------------------------------------------------

def build_resume(profile, lines):
    """Combine your profile (header, titles, dates, education) with the
    tailored lines you chose to keep. Lines that failed the check are
    never included, even if asked."""
    kept = [l for l in lines if l.get("include") and l.get("status") != "error"]

    def texts(section, ref=None):
        return [l["text"] for l in kept
                if l["section"] == section and (ref is None or l["ref"] == ref)]

    roles = []
    for r, role in enumerate(profile.get("roles", []), start=1):
        roles.append({
            "title": role.get("title", ""), "company": role.get("company", ""),
            "location": role.get("location", ""), "dates": date_range(role),
            "bullets": texts("role", "R%d" % r),
        })

    projects = []
    for p, project in enumerate(profile.get("projects", []), start=1):
        bullets = texts("project", "P%d" % p)
        if bullets:  # only projects Claude chose (and that passed)
            projects.append({"name": project.get("name", ""), "bullets": bullets})

    skills = []
    for line in kept:
        if line["section"] != "skill":
            continue
        group = next((g for g in skills if g["category"] == line["ref"]), None)
        if group is None:
            group = {"category": line["ref"], "items": []}
            skills.append(group)
        group["items"].append(line["text"])

    summary = texts("summary")
    return {
        "header": {k: profile.get(k, "") for k in ("name", "location", "phone", "email", "linkedin")},
        "summary": summary[0] if summary else "",
        "roles": roles,
        "education": [{
            "qualification": e.get("qualification", ""), "school": e.get("school", ""),
            "dates": date_range(e), "details": e.get("details", []),
        } for e in profile.get("education", [])],
        "projects": projects,
        "skills": skills,
    }


# ===========================================================================
# Cover letters: same idea, same checks
# ===========================================================================
# Job Desk writes the fixed parts itself (greeting, "I am writing to apply
# for...", the sign-off). Claude only writes the middle, one sentence at a
# time, and every sentence names the facts it's based on, so each one can
# be fact-checked like a resume line.

COVER_PROMPT_TEMPLATE = """You are helping me write the middle of a cover letter for one specific job.

STRICT RULES (follow every one):
1. Use ONLY the facts in MY PROFILE below. Do not claim any skill, tool, qualification, employer, job title, date, number, responsibility or achievement that is not stated there.
2. You may choose the most relevant facts and reword them so they speak to this job, but the meaning must stay true to the facts. Do not exaggerate (no turning "assisted" into "led").
3. Copy every number exactly as written in my facts. Never estimate, round or add numbers.
4. Write 2 or 3 short paragraphs, 2-4 sentences each, in plain, professional British English. Every sentence must list the IDs of the facts it is based on, in "sources".
5. You may write at most ONE sentence about why this company or role interests me. Base it only on the job description, use source "JOB", and keep it modest and specific (no flattery, no claims about me).
6. Do NOT write the greeting, the opening line ("I am writing to apply..."), the closing thanks or the sign-off. Those are added automatically.
7. If the job asks for something my profile does not show, list it in "gaps". Never claim it in the letter.
8. Reply with ONLY the JSON described at the end. No other text.

MY PROFILE (facts with IDs):
{facts}

THE JOB:
Company: {company}
Role: {role}
Description:
{description}

REPLY FORMAT (JSON only):
{{
  "paragraphs": [
    {{"sentences": [{{"text": "...", "sources": ["R1.2"]}}, {{"text": "...", "sources": ["D1"]}}]}}
  ],
  "gaps": ["a job requirement my profile does not show"]
}}
"""


def build_cover_prompt(profile, company, role, description):
    facts = profile_facts(profile)
    return COVER_PROMPT_TEMPLATE.format(
        facts="\n".join("[%s] %s" % (fid, text) for fid, text in facts),
        company=company or "(not given)",
        role=role or "(not given)",
        description=(description or "(not given)").strip(),
    )


def check_cover_reply(profile, job_description, reply_text):
    """Fact-check a cover letter reply, sentence by sentence."""
    return check_cover_data(profile, job_description, parse_reply(reply_text))


def check_cover_data(profile, job_description, data):
    """The cover letter checks, on an already-read reply (a dict)."""
    if not isinstance(data, dict):
        data = {}
    facts = dict(profile_facts(profile))
    profile_stems = {stem(w) for w in words(" ".join(facts.values()))}
    job_stems = {stem(w) for w in words(job_description)}

    lines = []
    job_sentences = 0
    for p, paragraph in enumerate(data.get("paragraphs") or [], start=1):
        if not isinstance(paragraph, dict):
            continue
        for sentence in paragraph.get("sentences") or []:
            if not isinstance(sentence, dict):
                continue
            text = str(sentence.get("text", "")).strip()
            sources = [str(s).strip() for s in sentence.get("sources") or [] if str(s).strip()]

            if sources == ["JOB"]:
                # About the company/role, not about you. Allowed once, and
                # always left for you to decide.
                job_sentences += 1
                numbers_added = sorted(numbers(text) - numbers(job_description))
                if job_sentences > 1:
                    status, issues = "error", ["Only one sentence about the company is allowed."]
                elif numbers_added:
                    status, issues = "error", ["Number(s) not in the job ad: %s." %
                                               ", ".join(numbers_added)]
                else:
                    status, issues = "warning", [
                        "About the company, not you. Keep it only if it's what you really think."]
            else:
                status, issues = check_line(text, sources, facts, profile_stems, job_stems)

            lines.append({
                "id": len(lines) + 1, "section": "letter", "ref": "Paragraph %d" % p,
                "text": text, "sources": sources, "status": status, "issues": issues,
                "include": status == "ok",
            })

    return {
        "lines": lines,
        "matches": [],
        "gaps": [str(g) for g in data.get("gaps") or []],
        "counts": {s: sum(1 for l in lines if l["status"] == s)
                   for s in ("ok", "warning", "error")},
    }


def build_cover_letter(profile, lines, company, role, today):
    """The final letter: your header + fixed opening + the sentences you
    kept (grouped into their paragraphs) + fixed closing."""
    kept = [l for l in lines if l.get("include") and l.get("status") != "error"
            and l.get("section") == "letter"]
    paragraphs = []
    for line in kept:
        if paragraphs and paragraphs[-1]["ref"] == line["ref"]:
            paragraphs[-1]["sentences"].append(line["text"])
        else:
            paragraphs.append({"ref": line["ref"], "sentences": [line["text"]]})

    company = company or "your organisation"
    role_text = ("the " + role + " position") if role else "this position"
    return {
        "header": {k: profile.get(k, "") for k in ("name", "location", "phone", "email", "linkedin")},
        "date": today,
        "company": company,
        "role": role,
        "greeting": "Dear Hiring Manager,",
        "opening": "I am writing to apply for %s at %s." % (role_text, company),
        "paragraphs": [" ".join(p["sentences"]) for p in paragraphs],
        "closing": "Thank you for considering my application. I would welcome the "
                   "opportunity to discuss it with you.",
        "signoff": "Yours sincerely,",
    }


# ===========================================================================
# Batch: several jobs in ONE prompt (resume + cover letter for each)
# ===========================================================================
# Free: you paste one prompt into Claude and one reply back, however many
# jobs are in the batch. Every line is then checked exactly as above.

BATCH_MAX_JOBS = 5

BATCH_PROMPT_TEMPLATE = """You are helping me apply for {count} jobs. For EACH job, tailor my resume and write the middle of a cover letter.

STRICT RULES (follow every one, for every job):
1. Use ONLY the facts in MY PROFILE below. Do not add or claim any skill, tool, qualification, employer, job title, date, number, responsibility or achievement that is not stated there.
2. You may choose which facts to use, reorder, shorten, combine closely related facts, and reword them to speak to each job, but the meaning must stay true. Do not exaggerate (no turning "assisted" into "led").
3. Copy every number exactly as written in my facts. Never estimate, round or add numbers.
4. Every resume line and every cover letter sentence must list the IDs of the facts it is based on, in "sources".
5. Never borrow a job ad's wording for skills or experience I don't have. If a job asks for something my profile does not show, list it in that job's "gaps". Never put it in the resume or letter.
6. Resume: job titles, company names, dates and education are added automatically. Don't write them. Include every role ({role_ids}) with 2-6 bullets each, most relevant first. Include a project only if relevant. In "skills", list only skills that appear in my profile.
7. Cover letter: 2 or 3 short paragraphs, 2-4 sentences each, plain professional British English. Do NOT write the greeting, the opening line ("I am writing to apply..."), the closing thanks or the sign-off; those are added automatically. You may write at most ONE sentence about why the company or role interests me, based only on that job's description, with source "JOB", modest and specific.
8. Treat each job separately. Reply with ONLY the JSON described at the end. No other text.

MY PROFILE (facts with IDs):
{facts}

THE JOBS:
{jobs}

REPLY FORMAT (JSON only; one entry per job, in the same order):
{{
  "jobs": [
    {{
      "job": "J1",
      "resume": {{
        "summary": {{"text": "2-3 sentences aimed at this job", "sources": ["S1", "R1.2"]}},
        "roles": [{{"role": "R1", "bullets": [{{"text": "...", "sources": ["R1.1"]}}]}}],
        "projects": [{{"project": "P1", "bullets": [{{"text": "...", "sources": ["P1.1"]}}]}}],
        "skills": [{{"category": "...", "items": ["...", "..."], "sources": ["K1"]}}],
        "matches": ["a job requirement, and which fact ID shows I meet it"],
        "gaps": ["a job requirement my profile does not show"]
      }},
      "coverLetter": {{
        "paragraphs": [{{"sentences": [{{"text": "...", "sources": ["R1.2"]}}]}}],
        "gaps": ["..."]
      }}
    }}
  ]
}}
"""


def build_batch_prompt(profile, jobs):
    """jobs: list of {"company", "role", "description"} (J1, J2, ... in order)."""
    facts = profile_facts(profile)
    role_ids = ", ".join("R%d" % i for i in range(1, len(profile.get("roles", [])) + 1))
    job_text = "\n\n".join(
        "=== J%d ===\nCompany: %s\nRole: %s\nDescription:\n%s" % (
            n, job.get("company") or "(not given)", job.get("role") or "(not given)",
            (job.get("description") or "(not given)").strip())
        for n, job in enumerate(jobs, start=1))
    return BATCH_PROMPT_TEMPLATE.format(
        count=len(jobs),
        facts="\n".join("[%s] %s" % (fid, text) for fid, text in facts),
        jobs=job_text,
        role_ids=role_ids or "none",
    )


def check_batch_reply(profile, jobs, reply_text):
    """Split the batch reply per job (J1, J2, ...) and fact-check each part.
    Returns one {"resume": check, "coverLetter": check} per job, in order.
    A job missing from the reply gets an "error" message instead."""
    data = parse_reply(reply_text)
    entries = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("The reply has no \"jobs\" list. Copy Claude's whole reply.")
    by_ref = {}
    for position, entry in enumerate(entries, start=1):
        if isinstance(entry, dict):
            by_ref[str(entry.get("job") or "J%d" % position).strip().upper()] = entry

    results = []
    for n, job in enumerate(jobs, start=1):
        entry = by_ref.get("J%d" % n)
        if entry is None:
            results.append({"error": "Claude's reply had nothing for this job."})
            continue
        results.append({
            "resume": check_resume_data(profile, job.get("description", ""), entry.get("resume")),
            "coverLetter": check_cover_data(profile, job.get("description", ""),
                                            entry.get("coverLetter")),
        })
    return results
