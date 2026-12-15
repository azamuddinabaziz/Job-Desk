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
# Cover letters
# ===========================================================================
# Two ways, both free:
#   1. Instant draft (no AI): built from your profile's own sentences, in
#      the structure below. Plain, but nothing can be invented.
#   2. Write with Claude: your master cover letter prompt (merged with the
#      cover-letter-generator skill, ~/.claude/skills/cover-letter-generator)
#      goes into Claude chat. Claude writes the whole letter, opening to
#      closing, and tags every sentence with the facts it's based on, so
#      Job Desk can fact-check each one before you save it.
# Job Desk adds the greeting, sign-off and your name itself. The ATS and
# quality summary (your prompt's "Output 2") is calculated in ats.py.

COVER_PROMPT_TEMPLATE = """# ATS-OPTIMISED, JOB-SPECIFIC COVER LETTER

## ROLE AND EXPERTISE
Act as a senior career strategist, professional cover letter writer, executive recruiter and Applicant Tracking System (ATS) optimisation specialist.

Write a highly personalised, persuasive and professionally written cover letter from two sources:
1. MY PROFILE (below): the authoritative source of my actual background: employment, education, achievements, skills and qualifications. Every fact has an ID such as [R1.2].
2. THE JOB (below): the authoritative source of the position's responsibilities, qualifications, competencies and expectations.

Do not simply summarise my profile or rewrite the job description. Build a compelling professional argument for why I am a credible and relevant choice for this specific position, based on evidence from my actual background. The letter must work for ATS screening (clear structure, natural keyword alignment, machine-readable text) and for human recruiters (strong narrative, relevant evidence, credibility, a convincing value proposition). It must read as individually written for me and this vacancy, not as a generic AI-generated application.

## PHASE 1: ANALYSE (silently)
A. My profile: current or most recent position, career progression, relevant industry and functional experience, achievements and quantifiable results, technical and digital competencies, transferable skills, education. Separate responsibilities (what I was expected to do), achievements (what I accomplished) and capabilities (what I have shown I can do), and prefer achievements and capabilities.
B. The job: core responsibilities, essential qualifications, technical competencies, professional competencies, business expectations and preferred qualifications. Prioritise what defines success in the position; not every sentence of the ad matters equally.
C. Alignment: choose the 3 to 5 strongest matches between my background and the job, plus valuable transferable skills, and note any important gaps. Do not try to use every profile fact.

## PHASE 2: VALUE PROPOSITION (silently)
Why me? Why this position? Why this organisation (only from what the job description says)? What can I contribute? Build the letter around the link between my demonstrated capabilities and the employer's actual requirements. Never manufacture an impressive-sounding value proposition the facts cannot support.

## PHASE 3: ATS KEYWORDS
Extract critical, supporting and contextual keywords from the job description: job title, technical skills, industry terms, software and tools, methods, qualifications. Use the job's exact terminology only where it accurately describes my experience, inside meaningful sentences, with full terms and common abbreviations where natural. No keyword lists, stuffing or artificial repetition. Never insert a skill, tool, qualification or competency my profile does not show.

## PHASE 4: WRITE THE LETTER
Length: 250-350 words in total, 3 to 5 concise paragraphs, one page.
1. OPENING (purpose "opening"): name the exact position and the company and establish my relevance with one compelling, true strength. Open with a hook, for example the job's main challenge and how my experience meets it, or my most relevant real achievement. Do not start the letter with "I". Never use "I am writing to express my interest in...", "I am writing to apply...", "I am very excited to apply for...", "I believe I am the perfect candidate..." or "I saw your advertisement...". Professional credibility matters more than sounding creative.
2. CORE ARGUMENT (purpose "experience"): my most relevant experience mapped to the job's key requirements: their need + my exact experience + a specific result. Include at least one real figure from my facts if a relevant one exists. Do not just reproduce my employment history.
3. VALUE PROPOSITION (purpose "value"): what my combined experience could contribute, linked to the employer's priorities. Employer-oriented, not about what I hope to gain. If the job asks for something I lack, do not apologise and do not claim it; lean on relevant transferable experience instead.
4. MOTIVATION (purpose "motivation", optional; may be merged into "value"): a genuine reason for pursuing this role, based only on the job description. Never invent the organisation's mission, culture, reputation, products, strategy or recent news, and no generic praise ("your prestigious organisation").
5. CLOSING (purpose "closing"): reaffirm interest and relevance, invite a conversation about my suitability and thank them. Confident and courteous. Avoid "I look forward to hearing from you", "Please find my resume attached", "I am available for an interview at your convenience", and anything desperate or apologetic.
Do NOT write the greeting ("Dear ..."), the sign-off ("Yours sincerely") or my name: they are added automatically.

## PHASE 5: STANDARDS
Tone: professional, articulate, confident without arrogance, persuasive without exaggeration, direct and specific, suited to the seniority of the role. For finance, banking and investment roles, use a more formal tone, lead with credentials and emphasise analytical rigour and results.
Avoid generic AI phrases, empty corporate jargon, cliches and buzzwords (e.g. "passionate", "dynamic", "team player", "hard-working", "results-driven", "synergy", "proven track record"), stacked adjectives, long complicated sentences (keep each under about 30 words), unsupported claims of exceptional performance, repeating my profile as paragraphs, and rewriting the job description as if I already do every duty.
Evidence: every statement about my experience, qualifications, skills and achievements must be traceable to my facts. Never invent numbers, exaggerate responsibilities (no turning "assisted" into "led"), upgrade a job title, invent management or leadership experience, claim a tool without evidence, present familiarity as mastery, or claim a qualification I do not hold. Copy every number exactly as written in my facts.
Language: British English. Do not start most sentences with "I"; balance "I" with employer-oriented statements.

## PHASE 6: QUALITY CONTROL (silently, then revise)
Relevance: the exact position, its most important requirements, every paragraph earns its place. Evidence: every claim is supported by my facts. ATS: natural keywords, consistent terminology, no stuffing. Persuasiveness: why me, what I can contribute, not generic. Non-redundancy: adds interpretation and context rather than repeating my profile; cut any sentence that does not strengthen the case. Writing: clear and polished, a compelling opening, a confident close, the right length, sounds like a credible human professional.

## HOW TO TAG SENTENCES (so every sentence can be fact-checked)
Every sentence lists what it is based on in "sources":
- fact IDs from MY PROFILE (e.g. "R1.2", "S1", "D1.1") for anything about me;
- "JOB" for what the job or company needs, taken from the job description (a sentence may combine "JOB" with fact IDs);
- "LETTER" only for a courtesy sentence that claims nothing about me (e.g. thanking them).
If the job asks for something my profile does not show, list it in "gaps" and never claim it in the letter.

MY PROFILE (facts with IDs):
{facts}

THE JOB:
Company: {company}
Role: {role}
Description:
{description}

## REPLY
Reply with ONLY this JSON and no other text (no analysis and no ATS summary; Job Desk calculates that itself):
{{
  "hiringManager": "the hiring manager's name ONLY if the job description gives it, otherwise empty",
  "paragraphs": [
    {{"purpose": "opening", "sentences": [{{"text": "...", "sources": ["JOB", "R1.1"]}}]}},
    {{"purpose": "experience", "sentences": [{{"text": "...", "sources": ["R1.2"]}}]}},
    {{"purpose": "value", "sentences": [{{"text": "...", "sources": ["R1.5", "K2"]}}]}},
    {{"purpose": "closing", "sentences": [{{"text": "...", "sources": ["LETTER"]}}]}}
  ],
  "alternativeOpenings": [
    {{"style": "Achievement-led", "text": "...", "sources": ["R1.4"]}},
    {{"style": "Problem-solver", "text": "...", "sources": ["JOB", "R1.1"]}}
  ],
  "talkingPoints": ["a point from the letter to expand on at interview, and the fact ID it rests on"],
  "gaps": ["a job requirement my profile does not show"]
}}
"""

PURPOSES = {"opening": "Opening", "experience": "Experience", "value": "Value",
            "motivation": "Motivation", "closing": "Closing"}

# Polite words a courtesy sentence ("LETTER") may use without a source fact
COURTESY_WORDS = set("""
thank thanks consider considering consideration application apply applying
opportunity discuss discussing discussion welcome contribute contributing
position interview conversation further suitability sincerely background
glad happy appreciate time interest interested explore meet speak talk learn
bring fit organisation organization company look forward chance kind regards
hiring manager value valued grateful reviewing review
""".split())

# Phrases the prompt and the skill both ban
GENERIC_PHRASES = [
    "i am writing to", "i am very excited to apply", "i am excited to apply",
    "perfect candidate", "saw your advertisement", "saw your job", "saw your posting",
    "to whom it may concern", "look forward to hearing from you", "please find my resume",
    "please find attached", "at your convenience",
]
CLICHES = [
    "passionate", "dynamic", "team player", "hard-working", "hardworking",
    "results-driven", "go-getter", "synergy", "think outside the box", "prestigious",
    "renowned", "self-starter", "proven track record", "perfect fit", "dream job",
    "leverage my",
]


def build_cover_prompt(profile, company, role, description):
    facts = profile_facts(profile)
    return COVER_PROMPT_TEMPLATE.format(
        facts="\n".join("[%s] %s" % (fid, text) for fid, text in facts),
        company=company or "(not given)",
        role=role or "(not given)",
        description=(description or "(not given)").strip(),
    )


def check_cover_reply(profile, job_description, reply_text, company="", role=""):
    """Fact-check a cover letter reply, sentence by sentence."""
    return check_cover_data(profile, job_description, parse_reply(reply_text), company, role)


def greeting_for(name, job_description):
    """'Dear <name>,' only if the job ad really names that person."""
    name = re.sub(r"\s+", " ", str(name or "")).strip(" ,.")
    surname = re.sub(r"[^\w'-]", "", name.split(" ")[-1]) if name else ""
    if len(surname) >= 2 and re.search(r"\b%s\b" % re.escape(surname), job_description or "", re.I):
        return "Dear %s," % name
    return "Dear Hiring Manager,"


def check_cover_sentence(text, sources, facts, profile_stems, job_stems, profile_lower):
    """One sentence of a letter. Returns (status, issues)."""
    sources = [str(s).strip() for s in (sources or []) if str(s).strip()]
    lower = re.sub(r"\s+", " ", text.lower())
    about_job_only = bool(sources) and set(sources) <= {"JOB", "LETTER"} and "JOB" in sources
    about_me = bool(re.search(r"\b(i|my|me|i'm|i've)\b", lower))

    if about_job_only:
        # Describing the job: the ad's own words are fine
        status, issues = check_line(text, sources, facts, profile_stems | job_stems, set())
        if about_me and status == "ok":
            status, issues = "warning", []
        if about_me:
            issues.append("Says something about you but cites only the job ad. "
                          "Keep it only if it's true.")
    else:
        status, issues = check_line(text, sources, facts, profile_stems, job_stems)

    # A named skill your profile doesn't show
    for name, phrases in skills_module.SKILLS:
        if skills_module.mentions(lower, phrases) and not skills_module.mentions(profile_lower, phrases):
            if about_job_only and not about_me:
                continue
            if "JOB" in sources:
                issues.append("Mentions %s, which your profile doesn't show. Fine only if it "
                              "describes the job, not you." % name)
                status = "warning" if status == "ok" else status
            else:
                issues.append("Claims %s, which isn't in your profile." % name)
                status = "error"

    for phrase in GENERIC_PHRASES + CLICHES:
        if phrase in lower:
            issues.append("Generic phrase “%s”: your prompt asks to avoid it." % phrase)
            status = "warning" if status == "ok" else status
    return status, issues


def check_cover_data(profile, job_description, data, company="", role=""):
    """The cover letter checks, on an already-read reply (a dict)."""
    if not isinstance(data, dict):
        data = {}
    facts = dict(profile_facts(profile))
    profile_lower = " " + re.sub(r"\s+", " ", " ".join(facts.values()).lower()) + " "
    facts["JOB"] = job_description or ""
    facts["LETTER"] = ""
    profile_stems = {stem(w) for w in words(profile_lower)}
    # The company and role names, and polite wording, are never "new"
    profile_stems |= {stem(w) for w in words((company or "") + " " + (role or ""))}
    profile_stems |= {stem(w) for w in COURTESY_WORDS}
    job_stems = {stem(w) for w in words(job_description)}

    lines = []
    job_only = 0
    for p, paragraph in enumerate(data.get("paragraphs") or [], start=1):
        if not isinstance(paragraph, dict):
            continue
        purpose = str(paragraph.get("purpose", "")).strip().lower()
        ref = "Paragraph %d" % p + (" · " + PURPOSES[purpose] if purpose in PURPOSES else "")
        for sentence in paragraph.get("sentences") or []:
            if not isinstance(sentence, dict):
                continue
            text = str(sentence.get("text", "")).strip()
            sources = [str(s).strip() for s in sentence.get("sources") or [] if str(s).strip()]
            status, issues = check_cover_sentence(text, sources, facts, profile_stems,
                                                  job_stems, profile_lower)
            if sources == ["JOB"]:
                job_only += 1
                if job_only > 2:
                    status = "error"
                    issues.insert(0, "Too many sentences only about the job (2 max). "
                                     "The letter should be about what you bring.")
            lines.append({
                "id": len(lines) + 1, "section": "letter", "ref": ref,
                "text": text, "sources": sources, "status": status, "issues": issues,
                "include": status == "ok",
            })

    openings = []
    for item in data.get("alternativeOpenings") or []:
        if isinstance(item, dict) and str(item.get("text", "")).strip():
            text = str(item["text"]).strip()
            status, issues = check_cover_sentence(text, item.get("sources"), facts,
                                                  profile_stems, job_stems, profile_lower)
            openings.append({"style": str(item.get("style", "")).strip() or "Alternative",
                             "text": text, "status": status, "issues": issues})

    return {
        "lines": lines,
        "matches": [],
        "gaps": [str(g) for g in data.get("gaps") or []],
        "greeting": greeting_for(data.get("hiringManager"), job_description),
        "alternativeOpenings": openings,
        "talkingPoints": [str(t).strip() for t in data.get("talkingPoints") or [] if str(t).strip()],
        "counts": {s: sum(1 for l in lines if l["status"] == s)
                   for s in ("ok", "warning", "error")},
    }


def letter_content(profile, company, role, today, greeting, paragraphs):
    return {
        "header": {k: profile.get(k, "") for k in ("name", "location", "phone", "email", "linkedin")},
        "date": today,
        "company": tidy_company(company) or "",
        "role": role,
        "greeting": greeting or "Dear Hiring Manager,",
        "opening": "",   # older letters had a fixed opening line here
        "paragraphs": [p for p in paragraphs if p.strip()],
        "closing": "",   # ...and a fixed closing line here
        "signoff": "Yours sincerely,",
    }


def build_cover_letter(profile, lines, company, role, today, greeting=None):
    """The final letter: your header + greeting + the sentences you kept
    (grouped into their paragraphs) + sign-off."""
    kept = [l for l in lines if l.get("include") and l.get("status") != "error"
            and l.get("section") == "letter"]
    paragraphs = []
    for line in kept:
        if paragraphs and paragraphs[-1]["ref"] == line["ref"]:
            paragraphs[-1]["sentences"].append(line["text"])
        else:
            paragraphs.append({"ref": line["ref"], "sentences": [line["text"]]})
    return letter_content(profile, company, role, today, greeting,
                          [" ".join(p["sentences"]) for p in paragraphs])


# ===========================================================================
# Batch: several jobs in ONE prompt (resume + cover letter for each)
# ===========================================================================
# Free: you paste one prompt into Claude and one reply back, however many
# jobs are in the batch. Every line is then checked exactly as above.

BATCH_MAX_JOBS = 5

BATCH_PROMPT_TEMPLATE = """You are helping me apply for {count} jobs. For EACH job, tailor my resume and write a cover letter. Act as a senior career strategist, professional cover letter writer and ATS optimisation specialist.

STRICT RULES (follow every one, for every job):
1. Use ONLY the facts in MY PROFILE below. Do not add or claim any skill, tool, qualification, employer, job title, date, number, responsibility or achievement that is not stated there.
2. You may choose which facts to use, reorder, shorten, combine closely related facts, and reword them to speak to each job, but the meaning must stay true. Do not exaggerate (no turning "assisted" into "led").
3. Copy every number exactly as written in my facts. Never estimate, round or add numbers.
4. Every resume line and every cover letter sentence must list the IDs of the facts it is based on, in "sources".
5. Never borrow a job ad's wording for skills or experience I don't have. If a job asks for something my profile does not show, list it in that job's "gaps". Never put it in the resume or letter.
6. Resume: job titles, company names, dates and education are added automatically. Don't write them. Include every role ({role_ids}) with 2-6 bullets each, most relevant first. Include a project only if relevant. In "skills", list only skills that appear in my profile.
7. Cover letter: 250-350 words, 3 to 5 paragraphs, each with a "purpose": "opening" (name the exact role and company and one true, compelling strength; a hook, not "I am writing to apply..."; do not start with "I"), "experience" (their need + my exact experience + a specific result; include a real figure from my facts if relevant), "value" (what I could contribute to their priorities; never apologise for or claim a gap), optional "motivation" (only from that job's description; never invent company facts, no generic praise), "closing" (invite a conversation about my suitability and thank them; no "I look forward to hearing from you"). Do NOT write the greeting, sign-off or my name; they are added automatically. Formal British English for finance roles, sentences under about 30 words, no cliches ("passionate", "dynamic", "team player", "results-driven"), no keyword stuffing; use the job's exact terms only where they truly describe my experience. Tag every sentence's "sources": fact IDs for anything about me, "JOB" for what the job needs (may be combined with fact IDs), "LETTER" only for a courtesy sentence that claims nothing about me.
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
        "paragraphs": [{{"purpose": "opening", "sentences": [{{"text": "...", "sources": ["JOB", "R1.2"]}}]}}],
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
                                            entry.get("coverLetter"),
                                            job.get("company", ""), job.get("role", "")),
        })
    return results


# ===========================================================================
# Automatic resume (free, instant, no AI)
# ===========================================================================
# Uses your profile's own sentences, word for word, so nothing can be
# invented. "Tailoring" here means:
#   - the Professional Summary's "Seeking to..." line names this job
#   - inside each role, the bullets that match the job ad come first
#   - inside each skills group, the skills the job ad mentions come first
# Nothing is dropped, so no important section goes missing.

import skills as skills_module  # noqa: E402  (kept next to the code that uses it)

# Placeholders you can write in your profile summary, e.g. "... at [company]"
PLACEHOLDER = re.compile(r"\[company\]|\{company\}|<company>|…{2,}\.*|\.{4,}", re.I)
SMALL_WORDS_TO_TITLE = {"SDN", "BHD", "BANK", "LTD", "GROUP"}


def tidy_company(name):
    """'BIZADVISOR DIGITAL SDN. BHD.' -> 'Bizadvisor Digital Sdn. Bhd.'
    Names already in mixed case are left alone. Short all-caps words
    (CIMB, AIA, RHB) stay in capitals."""
    name = re.sub(r"\s+", " ", (name or "")).strip()
    if not name or name != name.upper():
        return name

    def fix(word):
        letters = re.sub(r"[^A-Za-z]", "", word)
        if len(letters) > 4 or letters in SMALL_WORDS_TO_TITLE:
            return word[:1] + word[1:].lower()
        return word
    return " ".join(fix(w) for w in name.split(" "))


def personalise_summary(summary, company, role):
    """Point the summary at this job, without adding any claim about you."""
    summary = (summary or "").strip()
    company = tidy_company(company)
    if not summary or not company:
        return summary
    if PLACEHOLDER.search(summary):  # you wrote a spot for the company name
        return PLACEHOLDER.sub(company, summary, count=1)

    target = ("the %s role at %s" % (role.strip(), company)) if role.strip() else company
    # "Seeking to apply X in investment ... roles." -> "Seeking to apply X as the Analyst role at Y."
    seeking = re.search(r"(Seeking to [^.]*?)\s+(?:in|within|across|for)\s+[^.]*\broles?\.?\s*$", summary)
    end = "" if target.endswith(".") else "."  # "Sdn. Bhd." already ends with one
    if seeking:
        return summary[:seeking.start()] + seeking.group(1) + " in " + target + end
    seeking = re.search(r"(Seeking to [^.]*?)\.?\s*$", summary)
    if seeking and " at " not in seeking.group(1):
        return summary[:seeking.start()] + seeking.group(1) + " at " + company + \
            ("" if company.endswith(".") else ".")
    return summary


def job_terms(description, role):
    """The meaningful word roots in the job ad (and its title)."""
    text = (role or "") + " " + (description or "")
    return {stem(w) for w in words(text)
            if w not in STOPWORDS and w not in REWORDING_WORDS and len(w) > 2}


def skills_mentioned(text):
    """Which named skills (from skills.py) a piece of text mentions."""
    clean = re.sub(r"\s+", " ", (text or "").lower())
    return {name for name, phrases in skills_module.SKILLS if skills_module.mentions(clean, phrases)}


def relevance(text, terms, job_skills):
    """How well one bullet or skill matches the job: shared words, plus a
    bigger bonus for each named skill both mention."""
    shared = {stem(w) for w in words(text) if w not in STOPWORDS} & terms
    return len(shared) + 3 * len(skills_mentioned(text) & job_skills)


def by_relevance(items, terms, job_skills):
    """Most relevant first. Ties keep your original order."""
    scored = [(relevance(t, terms, job_skills), i, t) for i, t in enumerate(items)]
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [t for _, _, t in scored]


def profile_text(profile):
    return "\n".join(text for _, text in profile_facts(profile))


def auto_resume(profile, company, role, description):
    """Return (content, checks) for a resume tailored to one job."""
    terms = job_terms(description, role)
    job_skills = skills_mentioned((role or "") + " " + (description or ""))

    roles = [{
        "title": r.get("title", ""), "company": r.get("company", ""),
        "location": r.get("location", ""), "dates": date_range(r),
        "bullets": by_relevance([b for b in r.get("bullets", []) if b.strip()], terms, job_skills),
    } for r in profile.get("roles", [])]

    projects = [{"name": p.get("name", ""), "bullets": [b for b in p.get("bullets", []) if b.strip()]}
                for p in profile.get("projects", []) if p.get("name")]

    skill_groups = []
    for group in profile.get("skills", []):
        items = [i.strip() for i in re.split(r",(?![^()]*\))", group.get("items", "")) if i.strip()]
        if items:
            skill_groups.append({"category": group.get("category", ""),
                                 "items": by_relevance(items, terms, job_skills)})

    content = {
        "header": {k: profile.get(k, "") for k in ("name", "location", "phone", "email", "linkedin")},
        "summary": personalise_summary(profile.get("summary", ""), company, role),
        "roles": roles,
        "education": [{
            "qualification": e.get("qualification", ""), "school": e.get("school", ""),
            "dates": date_range(e), "details": e.get("details", []),
        } for e in profile.get("education", [])],
        "projects": projects,
        "skills": skill_groups,
    }

    have = skills_mentioned(profile_text(profile))
    checks = {
        "auto": True,
        "lines": [],
        "matches": sorted(job_skills & have),
        "gaps": sorted(job_skills - have),
    }
    return content, checks


# ===========================================================================
# Instant cover letter draft (free, no AI)
# ===========================================================================
# Follows the cover letter structure (opening -> experience -> value ->
# closing) using your profile's own sentences, turned into first person
# ("Conducted research..." -> "I conducted research..."). Only skills that
# BOTH the job ad and your profile mention are named. Plain, but honest;
# use "Write with Claude" for a more persuasive letter.

# Named skills that read oddly in "the role calls for X, Y and Z"
TOO_GENERIC_TO_NAME = {"Research", "Degree in finance / business", "Bahasa Malaysia", "English",
                       "Mandarin / Chinese", "Client service"}

IRREGULAR_PAST = {"built", "led", "ran", "wrote", "made", "won", "taught", "drove", "grew",
                  "set", "kept", "began", "oversaw", "sold", "spent", "took", "gave", "brought"}


def as_first_person(bullet):
    """'Conducted research on...' -> 'conducted research on...' (to follow
    'I'), or None if the bullet doesn't start with a past-tense verb."""
    text = (bullet or "").strip().rstrip(".")
    first = text.split(" ", 1)[0]
    if re.match(r"^[A-Z][A-Za-z-]*ed$", first) or first.lower() in IRREGULAR_PAST:
        return first.lower() + text[len(first):]
    return None


def role_phrase(title):
    """'Media Executive: Research, Content' -> 'as a Media Executive (Research, Content)'."""
    head, _, tail = (title or "").partition(":")
    head, tail = head.strip(), tail.strip()
    if head.lower().startswith("intern"):
        return "during my internship" + (" in " + tail if tail else "")
    article = "an" if head[:1].lower() in "aeiou" else "a"
    return "as %s %s" % (article, head) + (" (%s)" % tail if tail else "")


def job_phrase(phrases, description):
    """A skill as the job ad writes it ('IPO', 'risk management')."""
    description = description or ""
    for phrase in phrases:
        found = re.search(r"\b" + re.escape(phrase.strip()), description, re.I)
        if found:
            end = found.end()
            while end < len(description) and description[end].isalnum():
                end += 1  # finish the word: 'analys' -> 'analysis'
            # 'financial statement' + ' analysis' reads as the full skill
            after = re.match(r" (analysis|research|management|modelling|modeling|reporting|"
                             r"assessment|verification|accuracy)\b", description[end:], re.I)
            if after:
                end += after.end()
            text = description[found.start():end].strip()
            # 'Equity research' at the start of a line is just 'equity research';
            # 'Excel' and 'IPO' keep their capitals
            if text.lower() != text and re.search(r"\b%s\b" % re.escape(text.lower()), description):
                return text.lower()
            return text.lower() if len(text) > 5 and text.isupper() else text
    return None


def join_and(items):
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def summary_as_sentence(summary):
    """First sentence of your summary, as 'I am an Investment Management graduate...'."""
    first = re.split(r"(?<=[.!?])\s+(?=[A-Z])", (summary or "").strip())[0].strip()
    if not first:
        return ""
    if re.match(r"^(I|My)\b", first):
        return first
    if re.match(r"^(A|An)\s", first):
        return "I am " + first[0].lower() + first[1:]
    article = "an" if first[:1].lower() in "aeiou" else "a"
    return "I am %s %s" % (article, first)


def auto_cover_letter(profile, company, role, description, today):
    """Return (content, checks) for an instant, honest cover letter draft."""
    company_name = tidy_company(company) or "your organisation"
    role = (role or "").strip()
    terms = job_terms(description, role)
    job_skills = skills_mentioned(role + " " + (description or ""))
    have_text = " " + re.sub(r"\s+", " ", profile_text(profile).lower()) + " "
    matched = []  # skills both mention, written the way the job ad writes them
    for name, phrases in skills_module.SKILLS:
        if name in TOO_GENERIC_TO_NAME:
            continue
        if name in job_skills and skills_module.mentions(have_text, phrases):
            phrase = job_phrase(phrases, (role + "\n" + (description or "")))
            if phrase and phrase.lower() not in [m.lower() for m in matched]:
                matched.append(phrase)

    # Opening: the role, what it asks for that you have, and who you are
    position = ("the %s role at %s" % (role, company_name)) if role else "this role at " + company_name
    if matched:
        opening = ["%s%s calls for %s, all areas covered by my experience and studies." % (
            position[0].upper(), position[1:], join_and(matched[:3]))]
    else:
        opening = ["I am applying for %s." % position]
    opening.append(summary_as_sentence(profile.get("summary", "")).rstrip(".") + ".")

    # Experience: the role whose bullets best match the job, top two bullets
    def scored(bullets):
        return by_relevance([b for b in bullets if as_first_person(b)], terms, job_skills)

    roles = [r for r in profile.get("roles", []) if scored(r.get("bullets", []))]
    roles.sort(key=lambda r: -sum(relevance(b, terms, job_skills)
                                  for b in scored(r.get("bullets", []))[:2]))
    experience, used = [], set()
    if roles:
        best = roles[0]
        bullets = scored(best.get("bullets", []))[:2]
        # The skill: include at least one real figure if there is one
        if bullets and not any(re.search(r"\d", b) for b in bullets):
            with_number = [b for b in scored(best.get("bullets", [])) if re.search(r"\d", b)]
            if with_number:
                bullets[-1] = with_number[0]
        used.update(bullets)
        experience.append("At %s, %s, I %s." % (best.get("company", ""), role_phrase(best.get("title", "")),
                                               as_first_person(bullets[0])))
        if len(bullets) > 1:
            experience.append("In the same role, I also %s." % as_first_person(bullets[1]))

    # Value: one more piece of evidence (another role or a project), your
    # qualification, and the remaining matching skills
    value = []
    if roles:  # the best remaining bullet with a figure, from the same role
        figures = [b for b in scored(roles[0].get("bullets", []))
                   if b not in used and re.search(r"\d", b)]
        if figures:
            used.add(figures[0])
            value.append("In addition, I %s." % as_first_person(figures[0]))
    others = [b for r in roles[1:] for b in scored(r.get("bullets", []))[:1]]
    others += [b for p in profile.get("projects", []) for b in p.get("bullets", []) if as_first_person(b)]
    others = by_relevance([b for b in others if b not in used], terms, job_skills)
    if others:
        value.append("Alongside this, I %s." % as_first_person(others[0]))
    education = profile.get("education", [])
    if education and education[0].get("qualification"):
        edu = education[0]
        value.append("My qualifications include a %s from %s." % (edu["qualification"], edu["school"])
                     if edu.get("school") else "My qualifications include a %s." % edu["qualification"])
    if len(matched) > 3:
        value.append("To %s, I would also bring %s." % (company_name, join_and(matched[3:6])))

    closing = ["I would welcome the opportunity to discuss how my background could support %s "
               "in %s." % (company_name, ("this " + role + " role") if role else "this role"),
               "Thank you for considering my application."]

    paragraphs = [" ".join(p) for p in (opening, experience, value, closing) if p]
    content = letter_content(profile, company, role, today, "Dear Hiring Manager,", paragraphs)
    have = skills_mentioned(profile_text(profile))
    checks = {"auto": True, "lines": [], "gaps": sorted(job_skills - have)}
    return content, checks
