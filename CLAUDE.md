# Job Desk

A personal job tracker: Flask + SQLite + vanilla JS, run locally on http://localhost:8000.
The owner is a beginner coder: explain changes in plain words.

## Run

- Start: `./"Start Job Desk.command"`. Stop: `./"Stop Job Desk.command"`.
- Restart after Python changes: stop, then
  `(JOBDESK_DEBUG=0 nohup .venv/bin/python app.py > data/server.log 2>&1 &)`.
- Test against a copy of `data/jobdesk.db` on another port (e.g. 8001), never the real database.

## Rules that always apply

- Never invent anything in a resume or cover letter. Gaps stay gaps; every generated line must trace to the master profile.
- The user reviews everything before it is sent. Never auto-submit applications.
- Keep it free: ask before adding anything that costs money (e.g. a paid API).
- Never commit `data/`, the database, the profile, resumes, PDFs, passwords, emails or phone numbers. The repo may be public.
- Respect robots.txt. No scraping of LinkedIn, JobStreet or Indeed, and no getting around anti-bot protections.

## Skills (installed in ~/.claude/skills)

| Skill | Use it for |
| --- | --- |
| `resume-ats-optimizer` | Resume ATS rules. Turned into code in `ats.py` (`ats_report`). |
| `cover-letter-generator` | Cover letter structure and checklist. Merged into the prompt in `tailor.py` and `ats.cover_report`. |
| `agent-browser` | Testing Job Desk's own pages in a real browser (click, type, check the result). Use a named session, and close it when done. Only on `localhost` or sites the rules above allow. |
| `grilling` / `grill-me` | Before building a big new feature, when the user says "grill me": agree on the plan first, then build. |
| `find-skills` | When the user asks whether a skill exists. `npx` isn't available (no Node), so search https://skills.sh/ and install a skill by downloading its files from GitHub after reading them. |

The `agent-browser` program is in `~/.local/bin` (added to PATH in `~/.zshrc`). Its guides are in `~/.agent-browser/skill-data`: read them with `agent-browser skills get core`.
