"""
skills.py - which skills do the jobs you're looking at ask for?

We count how many job descriptions mention each skill below, then check
whether your master profile mentions it too. Skills that jobs ask for
often but your profile doesn't show are your "gaps": things to learn,
get certified in, or (if you already have them!) add to your profile.

Each skill has a display name and the different ways job ads write it.
Add your own: just follow the same pattern.
"""

import re

SKILLS = [
    # (name shown, [ways it's written in job ads])
    ("Financial modelling", ["financial model", "financial modelling", "financial modeling"]),
    ("Valuation", ["valuation", "dcf", "discounted cash flow"]),
    ("Fundamental analysis", ["fundamental analysis", "fundamental & technical", "fundamental and technical"]),
    ("Technical analysis", ["technical analysis"]),
    ("Financial statement analysis", ["financial statement", "financial analysis", "ratio analysis"]),
    ("Equity research", ["equity research", "stock research", "company research", "equity and ipo research",
                         "equity analysis"]),
    ("Credit analysis", ["credit analysis", "credit assessment", "credit evaluation", "credit risk"]),
    ("Risk management", ["risk management", "risk assessment", "risk framework"]),
    ("Due diligence", ["due diligence"]),
    ("IPO / capital markets", ["ipo", "initial public offering", "capital market"]),
    ("Portfolio / fund management", ["portfolio management", "fund management", "asset allocation"]),
    ("Fixed income / sukuk", ["fixed income", "bond", "sukuk"]),
    ("Derivatives", ["derivative", "options", "futures"]),
    ("Islamic finance / Shariah", ["islamic", "shariah", "syariah"]),
    ("Treasury", ["treasury"]),
    ("Wealth management", ["wealth management", "private wealth", "wealth"]),
    ("AML / KYC / compliance", ["aml", "anti-money laundering", "kyc", "know your customer", "compliance"]),
    ("Regulatory knowledge", ["regulatory", "regulation", "bnm", "bank negara", "securities commission"]),
    ("ESG / sustainability", ["esg", "sustainab"]),
    ("Data verification / accuracy", ["data verification", "data accuracy", "data integrity", "data quality"]),
    ("Data analysis", ["data analysis", "data analytics", "analytical skills", "analytics"]),
    ("Excel", ["excel", "spreadsheet"]),
    ("Advanced Excel / VBA", ["advanced excel", "vba", "macro", "pivot"]),
    ("Power BI / Tableau", ["power bi", "tableau", "dashboard"]),
    ("Python / SQL", ["python", "sql"]),
    ("Bloomberg / Refinitiv", ["bloomberg", "refinitiv", "eikon", "capital iq"]),
    ("AI / automation", ["automation", "artificial intelligence", " ai ", "machine learning"]),
    ("Report writing", ["report writing", "reports", "reporting"]),
    ("Research", ["research"]),
    ("Accounting", ["accounting", "bookkeeping"]),
    ("Reconciliation", ["reconciliation", "reconcile"]),
    ("Budgeting / forecasting", ["budgeting", "budget", "forecasting", "forecast"]),
    ("Financial reporting (MFRS / IFRS)", ["financial reporting", "mfrs", "ifrs", "management reporting"]),
    ("Audit", ["audit"]),
    ("SAP / ERP", [" sap ", " erp "]),
    ("Microsoft Office", ["microsoft office", "ms office", "powerpoint"]),
    ("Attention to detail", ["attention to detail", "detail-oriented", "detail oriented", "meticulous"]),
    ("Problem solving", ["problem solving", "problem-solving"]),
    ("Presentation skills", ["presentation"]),
    ("Communication", ["communication"]),
    ("Stakeholder management", ["stakeholder", "cross-functional", "cross functional"]),
    ("Client service", ["client", "customer service", "customer"]),
    ("Sales / business development", ["sales", "business development"]),
    ("Project management", ["project management", "project manage"]),
    ("Bahasa Malaysia", ["bahasa malaysia", "malay"]),
    ("English", ["english"]),
    ("Mandarin / Chinese", ["mandarin", "chinese"]),
    ("SC licence (CMSRL)", ["cmsrl", "capital markets services representative", "sc licen",
                            "licensing exam", "licensing examination"]),
    ("CFA", ["cfa"]),
    ("ACCA / CA", ["acca", "chartered accountant", "cima", "cpa"]),
    ("FRM", ["frm", "financial risk manager"]),
    ("Degree in finance / business", ["degree in finance", "degree in business", "finance degree",
                                     "bachelor", "degree"]),
]


def mentions(text, phrases):
    """True if any phrase appears in the text (as whole words)."""
    padded = " " + text + " "
    for phrase in phrases:
        if phrase.startswith(" ") or phrase.endswith(" "):
            if phrase in padded:
                return True
        elif re.search(r"\b" + re.escape(phrase), text):
            return True
    return False


def skills_report(job_texts, profile_text):
    """Count skill mentions across job texts.

    job_texts: list of strings (title + description of each job)
    profile_text: everything in your master profile, as one string
    """
    texts = [re.sub(r"\s+", " ", t.lower()) for t in job_texts if t and t.strip()]
    profile = re.sub(r"\s+", " ", (profile_text or "").lower())

    rows = []
    for name, phrases in SKILLS:
        count = sum(1 for t in texts if mentions(t, phrases))
        if count == 0:
            continue
        rows.append({
            "skill": name,
            "jobs": count,
            "share": round(100 * count / len(texts)),
            "youHaveIt": mentions(profile, phrases),
        })

    rows.sort(key=lambda r: r["jobs"], reverse=True)
    return {"jobsAnalysed": len(texts), "skills": rows}
