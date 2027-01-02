# CLAUDE.md

Context for Claude Code sessions working in this repo. Read `README.md` for user-facing docs, and
`docs/tasks/` for the queued follow-up tasks. Each task file is self-contained.

## What this is

Alex Le's job-posting scraper. It polls public job-board APIs twice a day and appends fresh, relevant US frontend roles to the
"Scraper" tab of the "Job Applications Tracker" Google Sheet. A separate Claude scheduled task screens that tab
and promotes the top rows to "Leads". The pipeline: fetch → first-seen state → filters → tracker dedupe → output.

## Hard rules

- **Public repo.** Never commit secrets, credentials, the sheet ID, Alex's email, or phone number. `.env`, `state/`,
  `data/` and key files are gitignored; keep it that way.
- **CI logs are public.** The workflow runs `--quiet`, which logs counts only. Never print job titles or links, and never
  print tracker contents in CI. Don't add artifact uploads (they're downloadable by any GitHub user).
- Write the user's name as **"Alex"** or **"Alex Le"**, never "Alexander".
- **Application documents stay local.** `job-hunt-docs/` holds Alex's resumes, cover letters and other documents made
  for applications (decision 0003).
  It and every `.pdf`/`.doc`/`.docx` are gitignored, and the `no-resume-files` pre-commit hook and
  `tests/test_repo_hygiene.py` refuse them. Never force-add, move or copy such a file into a tracked path.
- **Drive (`gdrive.py`, decision 0003).** The job-search account's sign-in uses `drive.file` only; the service
  account uses `drive.readonly`. Create files only in the tool's own resumes folder; never delete, trash or move a
  file. `drive export` writes PDFs only to `job-hunt-docs/` or a folder outside the repo.
- **Resume rules (`resume.py`, `resume_rules.py`).** Only generic rules go in the code. Personal rules (names,
  schools, employers, phone rules) live in the private rules Doc or `state/resume-rules.txt`, never in the repo,
  tests or fixtures; tests use made-up specs and rules. Keep the job-search address, the service account's address, folder IDs and Doc titles or links out of the
  repo and logs; the token stays in gitignored `state/google/`, and `drive` commands refuse to run in CI.
- **Public ATS/feed APIs only.** No LinkedIn/Indeed scraping and no HTML scraping. LinkedIn/Indeed coverage comes only from alert
  emails in Alex's own Gmail (read-only).
- Sheets: read Applications / Archive / Leads. `tracker queue` (`tracker.py`) also reads Applications for
  `/fill-applications`, with the read-only Sheets scope, and never runs in CI because it prints tracker contents. Append to Scraper, and move Scraper rows older than 14 days to
  Scraper archive (`sheets.trim_scraper`, one all-or-nothing batchUpdate; Alex asked for this in Dec 2026). Never
  edit or delete anything else, and never delete a Scraper row without copying it to Scraper archive first.
- Commit or push only when Alex asks; end commit messages with the attribution lines the harness provides.
- Workflows: pass `inputs.*` / event data to `run:` steps through `env:`, never `${{ }}` inside the script. Pin actions
  to commit SHAs (Dependabot bumps them). `zizmor .` must stay clean.
- Logs must never contain job titles or job URLs, including in error/warning paths: log job IDs and HTTP status instead.

## Commands

```bash
source .venv/bin/activate            # or: python3 -m venv .venv && pip install -e ".[dev]"
pytest -q                            # offline, fixtures only; keep it green
ruff check . && ruff format --check .   # CI enforces both; `ruff format .` to fix
uv lock                              # after any dependency change in pyproject.toml; commit uv.lock
python -m jobscraper run --dry-run --explain              # live APIs, writes nothing
python -m jobscraper run --dry-run --explain --hours 336 --company vercel   # judge filters on 2 weeks of data
python -m jobscraper validate-companies [--fix] [--only NAME]   # full run ~6–10 min, rewrites config/companies.report.md
```

A full live dry-run polls ~270 boards and feeds in ~3 minutes.

Worktrees (each worktree gets its own `.venv`; prefer these over the raw commands above, since they print far less output):

```bash
scripts/setup-worktree.sh            # once per fresh worktree: .venv + dev extras, copies main's .env (~10 s)
scripts/check.sh                     # lint + format + tests, one line each; full logs in .logs/<step>.log
scripts/new-worktree.sh <branch>     # new branch + worktree from origin/main, already set up
scripts/cleanup-merged.sh [--apply]  # remove worktrees/branches whose PRs merged (dry run by default)
```

## Layout

- `config/companies.yaml`: boards (`company, ats, token, tier`, plus `host`/`site` for workday, `disabled`, `no_autodetect`, `notes`)
- `config/filters.yaml`: every filter knob. `config/sources.yaml`: aggregator feeds.
- `src/jobscraper/sources/`: one module per ATS/feed. Company sources expose `fetch(client, company)`, `normalize(raw, company)`,
  and optionally `enrich(client, job, company)`, which is called only for jobs that pass the cheap title/location filters.
  Register ATS sources in `sources/base.py` and feeds in `sources/aggregators.py`.
- `filters.py` (title / location / red flags), `state.py` (first-seen and flood guard), `dedupe.py`, `sheets.py`, `run.py`
  (pipeline + cross-source merge), `discovery.py` (suggested boards → GitHub job summary), `tracker.py` (read-only
  Applications queue for decision 0003), `gdrive.py` (Drive sign-in, resumes folder, Doc copy for decision 0003),
  `resume.py` + `resume_rules.py` (resume builder moved from Drive, personal rules from a private Doc),
  `cli.py`.
- `scripts/`: the local launchd Workday-only pass (`workday-local.sh`, plist template, installer). CI runs
  `--skip-ats workday` because Cloudflare 429s Workday from GitHub runners; the Mac runs `--ats workday` with
  `state/workday/seen.json`. Also the worktree helpers listed under Commands.
- `apps-script/recruiter-alert/`: a separate Google Apps Script that checks Alex's job-search Gmail every minute for
  direct recruiter email. It logs verdicts, labels direct threads "Recruiters" + Important with a template reply draft
  (`template.js`, `reply.js`), and posts direct/maybe sender + subject to a Discord webhook (URL in Script Properties).
  Scope is `gmail.modify`, so the code is the guard: it must never send, archive, trash, delete or remove labels
  (a test in `test/main.test.js` enforces it). Rules in `classify.js`, ping in `discord.js`, tests via
  `node --test apps-script/recruiter-alert/test/*.test.js`. Never commit `.clasp.json` (script ID), the webhook URL or
  real email addresses.
- `docs/decisions/`: decision records. Claude writes the Why and Consequences from what was said with Alex (his call,
  Dec 2026); say only what those conversations support.
- `tests/fixtures/`: trimmed **real** API responses. When adding a source, save a trimmed real response, and strip personal
  data (recruiter names, personal emails, HN usernames) before committing.

## Conventions

- Every filter change gets a regression case in `tests/test_filters.py` (table-driven).
- `PoliteClient` (`http.py`) is the only HTTP path. It handles the UA, timeouts, retries with backoff, and per-host spacing.
  Use one client per host so hosts run in parallel and each stays polite.
- One failing board or feed must never fail the run. Catch the error, log it, and move on. Exit 1 only if more than 50% of boards fail.
- Job IDs are `<source>:<token>:<native id>` (or `<feed>:<id>`). State keys depend on them, so don't change ID formats casually:
  every existing job would look new.
