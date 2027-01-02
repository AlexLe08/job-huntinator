# 0003: Draft resumes and fill out applications from job-huntinator

- **Status:** Accepted (2026-12-31)
- **Date:** 2026-12-31

## Context

Today the pipeline stops at a drafted resume. The scraper fills the Scraper tab, Alex's scheduled Claude task promotes
the best rows to Leads, and on his request it drafts a tailored resume (from his master experiences Doc, with
`build_resume.py`) and uploads it as a Google Doc. It then adds an Applications row with Status
`Resume drafted – not submitted` and the Doc link in **Tailored Resume**. Everything after that is by hand: saving the
resume as a PDF, opening the posting, filling the form, attaching the file, submitting, and updating the tracker.

Alex asked whether Claude could do the whole flow: get new applications, build the resumes in Google Docs, save them to
his Mac, and fill out the applications, uploading the resumes too. He said connectors, plugins, scripts and API calls
are all fine to use. On Dec 31 he prefilled a Workday application in Chrome through Claude in Chrome, but attached the
resume himself, because the extension works only in tabs Claude opened and he wanted the file to keep its real name.
He then chose to plan around the Claude Code CLI he runs in VS Code in this repo, with other Claude Code entry points
(the Claude desktop app, or a session started from his Claude Duet channel) as backups.

Later on Dec 31 two more facts shaped the plan. A service account on a personal Google account can't create Docs: Google
gives it no Drive storage, and the usual fixes (a shared drive, or acting for the user) need a paid Workspace account.
And Alex wants the scheduled resume task moved into job-huntinator too, so most of his job hunting lives in one place.

Last, Alex chose to keep every job-hunt Google file under his job-search Google account (the one that already gets
his job alerts and recruiter mail), not his personal account, where the resumes, the master experiences Doc and the
Job Applications Tracker live today. He's fine with moving existing files or starting new ones there, and with
editing existing tasks and routines so they all use that account.

## Options considered

1. **Where it runs:** the Claude Code CLI on his Mac; the Claude desktop app's Claude Code; a session started remotely
   through Remote Control; or a cloud Claude session with no access to his Mac.
2. **Which waiting rows to work:** Applications rows with Status `Resume drafted – not submitted`, read through a new
   read-only command in this repo, or through a Google Sheets connector inside the session.
3. **Building resumes:** keep the scheduled task as the drafter, or move drafting into this repo, as a CLI command
   with a Claude Code routine on the repo for the schedule.
4. **Getting a local PDF:** export the Google Doc through the Drive API with the scraper's existing service account
   (Viewer on one resumes folder); export it with a new OAuth desktop client that can read all of Drive
   (`drive.readonly`); convert the `.docx` that `build_resume.py` writes with LibreOffice; or download it in Chrome.
5. **Driving the browser:** Claude in Chrome from the CLI (`/chrome`); the Playwright plugin with its own browser
   profile; Playwright attached to Chrome over the debugging port; or no browser, with Claude preparing the answers
   for Alex to paste.
6. **Attaching the PDF:** Claude in Chrome's upload tool, Playwright's file upload, or revealing the file in Finder for
   Alex to drag in.
7. **Updating the tracker:** a narrow write command in this repo that changes one Applications row, matched by its
   posting link; or a Sheets connector edit from the session.
8. **Creating the resume Docs:** a one-time Google sign-in as Alex with `drive.file`, which reaches only files and
   folders the script made; the same sign-in with full Drive access, which can write into his hand-made Resumes
   folder but can also read and change everything else in his Drive; or keep the Claude Drive connector upload in the
   scheduled task. A service account can't do it (see Context).
9. **Which Google account owns the files:** his personal account, as today, or his job-search account. For existing
   resumes on a move: transfer ownership of each file, copy them, or start fresh and leave the old ones where they
   are.

## Decision

Move resume drafting into this repo and build an on-demand `/fill-applications` command for a Claude Code CLI
session in it, in small PRs:

- **Queue:** `python -m jobscraper tracker queue` lists Applications rows with Status `Resume drafted – not submitted`,
  with company, role, posting link and resume link. It only reads.
- **`build_resume.py` moves into this repo.** Before it moves, its personal parts move out: the resume rules that
  name past schools and employers, and any Doc or folder IDs. They go in the private Doc described under Drafting, so
  the CLI and the cloud routine read the same rules, with a gitignored local copy for the CLI to use offline. Contact
  details are already passed in through the spec, not stored in the script.
- **One Google account for the job hunt:** his job-search account owns the resumes folder, every new Doc, the private
  steps Doc, the master experiences Doc and the Job Applications Tracker. The master Doc and the tracker move over by
  ownership transfer, which keeps their links and IDs, so the scraper's sheet ID and every tracker link still work.
  Both are then shared back to his personal account as Editor, so tools still signed in to that account keep working
  while they're moved over. Existing resumes and cover letters stay in his personal account's Resumes folder as an
  archive, shared with the job-search account as Viewer so the tracker's old resume links still open there. Only the
  Docs for applications not yet submitted are copied into the new folder.
- **Creating Docs:** a new `python -m jobscraper google-auth` does a one-time Google sign-in as his job-search account
  on his Mac with the `drive.file` scope and saves the token in a gitignored folder, the way `gmail-auth` works
  today. The Docs are then owned by that account. A setup command makes a Drive folder for resumes and cover letters through that sign-in, and
  `build_resume.py` uploads each new Doc into it.
- **Drafting:** a `/draft-resume` CLI command follows the scheduled task's drafting steps with the repo's
  `build_resume.py`, from his master experiences Doc, and adds the Applications row as today. The private steps
  (sheet details, phone rule, gap questions, resume rules) stay out of the public repo, in one private Doc that the
  service account can read.
- **Schedule:** the twice-daily lead screening becomes a Claude Code routine on this repo, replacing the scheduled
  task. Its credentials (the service account JSON and the Google token) are stored as secrets in the routine's cloud
  environment. The old scheduled task's schedule is paused, not deleted, so Alex can switch back if the
  routine's first week goes badly.
- **PDFs:** `python -m jobscraper drive export` (planned as `export-resume`) exports each resume Doc to PDF through the Drive API with the
  scraper's service account, which gets Viewer on the resumes folder, the master experiences Doc and the private steps Doc only. It also
  reads Docs Alex moved in by hand, which `drive.file` can't see. Each PDF keeps its Doc's title, which
  `build_resume.py` already sets to a clean name such as `Alex_Le_Resume_<Company>_<Role>`. Files go to
  `job-hunt-docs/` inside this repo, Alex's folder for resumes, cover letters and other documents made for an
  application. It is gitignored and guarded (see the Why and the upload test in the build plan).
- **Browser:** Claude in Chrome through the CLI's `/chrome`, in Alex's own Chrome, one application at a time, in a tab
  the session opens from the tracker's posting link. Playwright with a dedicated profile is the fallback for a site
  where Claude in Chrome can't fill or upload.
- **Upload:** Claude in Chrome's upload tool with the local PDF path. The Dec 31 test confirmed it works from the CLI
  and keeps the real file name. Playwright's file upload, and then `open -R <pdf>` so Alex drags the file in, stay
  as fallbacks for a site where it fails.
- **Tracker:** after Alex says he submitted and the page shows a confirmation,
  `python -m jobscraper tracker mark-applied <posting link>` sets that row's Status to `Applied`, Last Updated to today
  and Follow-up By to 7 days later. It refuses to write if the link matches no row or more than one row.
- **Backups:** the same command and scripts from the desktop app's Claude Code in this folder; a Remote Control session
  for prep work when Alex is away from the Mac; a Claude Duet thread for prep that doesn't need the Mac.

### What stays Alex's

The command stops and hands the step to Alex for each of these, and never does them itself, even if he says to:

- Signing in, typing a password, entering a sign-in code, and creating an account on a job site.
- Ticking or accepting terms, privacy, consent or "I agree" boxes.
- Self-ID and demographic questions (gender, race, veteran, disability) and work authorization or sponsorship answers.
- Any declaration that the information is true, any signature or typed-name attestation.
- Pressing **Submit**.
- Any question his answers file doesn't cover, such as pay expectations or a free-text "why us". The session can draft
  an answer for him to read, but he decides what goes in.

The session fills only what his local answers file and the resume cover: contact details, links, work history, school.
At each stop it says which step is his and in which tab, then waits until he types that he's done.

## Why

- **The CLI on his Mac reaches everything the flow needs.** It runs the repo's Python, writes to his disk, and connects
  to his own Chrome. A cloud session can't save a file to the Mac or pick it in an upload field, which is the step that
  broke on Dec 31.
- **Alex already works there.** He runs Claude Code in VS Code in this repo, and the scraper's `.env` already holds the
  Sheets credentials the queue and tracker commands need.
- **On demand, not scheduled.** Every application needs him for sign-ins and Submit, so a run only helps when he's at
  the Mac. A scheduled run would also need the Mac awake.
- **Repo commands for the tracker, not a connector edit.** A command is the same in every entry point, can be tested on
  fixtures, and can refuse an ambiguous write. Matching by posting link matters because other sessions move rows from
  Applications to Archive, so row numbers shift.
- **Drafting moves here.** Alex asked for it, so leads, resumes, alerts and applications live in one repo. The CLI
  command and the routine share one `build_resume.py`, so the two can't drift apart. The private drafting steps stay
  in one private Doc because the repo is public.
- **Service account on one folder, for the PDFs.** It reuses credentials Alex already set up and can only see what he
  shares with it. An OAuth `drive.readonly` token would read all of his Drive, which is much wider than the job needs.
  His resumes had no folder of their own, so on Dec 31 he made Resumes; the script's own folder takes its place.
- **A sign-in as Alex's job-search account creates the Docs.** A service account has no Drive storage on a personal
  account, so the Docs have to be made by one of his own accounts. A token on his Mac works for the CLI and, as a secret, for the routine.
- **`drive.file` over full Drive access.** Google describes `drive.file` as reaching only files the app creates or
  that the user opens or shares with it through a picker. Google's own Java sample for making a folder and uploading
  into it uses `drive.file`, so the script can make its own folder and fill it. Google's docs don't say it can add
  files to a folder made by hand, which is why the script makes the folder itself. Full Drive access could use a
  hand-made folder, but a leaked token could then read and change that whole Drive.
- **The job-search account owns it all.** Alex asked for it. It keeps job-hunt files and the tokens this public repo's
  scripts use apart from his personal Drive, so a leaked token reaches job-hunt files only. That account already
  receives the alerts and recruiter mail the tools read.
- **Transfer the tracker and master Doc, not copy them.** A transfer keeps the file's ID and link, so the scraper,
  routines and old links need no new ID. Google lets personal accounts transfer ownership, and the new owner accepts
  it once per file. Copies would get new IDs and leave two trackers to drift.
- **Leave old resumes as an archive.** Most are for applications already sent and are only kept for the record. A
  transfer needs an accept per file, and copies made by hand still wouldn't be visible to `drive.file`. Copying just
  the unsent ones gives `/fill-applications` what it needs with the least clicking.
- **The service account stays for reading.** It already holds Sheets access, and as Viewer on the folder and two Docs it
  can export any Doc in the folder, including the ones Alex moved in by hand.
- **A routine for the schedule.** It runs in the cloud on this repo, so it needs no Mac awake, and Claude Code reads the
  repo's `CLAUDE.md` and commands there too. Pausing the old task instead of deleting it covers a bad first
  week.
- **The Doc's title as the PDF name.** Alex chose it. The title already names the company and role, which also lets
  the session check it attached the right file.
- **Application documents in a gitignored `job-hunt-docs/` folder inside the repo.** In the upload test, Claude Code asked for permission to
  work in Downloads but works in the repo without asking, so Alex chose a folder in the repo and accepted the risk
  that the repo is public. Several guards cover a slip: the folder and every `.pdf`/`.doc`/`.docx` are gitignored, a
  pre-commit hook refuses to commit them, Claude Code's settings deny force-adding ignored files, and a test fails if
  any such file is tracked. A folder outside the repo would still be safer, and stays an easy switch.
- **One copy of `build_resume.py`.** Two copies, one in Drive and one here, would drift apart. Its personal rules move
  to local config first because the repo is public. Exporting the Google Doc, not the
  original `.docx`, keeps any edit he made in Docs and matches what he saw there.
- **Claude in Chrome first.** It uses his real Chrome with his saved sign-ins and password manager, and he can watch each
  tab. Its limit to Claude-opened tabs doesn't matter here, since the session opens the posting itself. Its file
  upload from the CLI passed the Dec 31 test.
- **Playwright as the fallback.** Its file upload takes a real path and keeps the file name, but its browser starts
  signed out of every site and some job sites block automated browsers. Attaching to his Chrome over the debugging port
  doesn't avoid that, because recent Chrome versions don't allow it on the main profile.
- **Finder as the last resort.** Revealing the file costs Alex one drag and always keeps the real file name.
- **Those steps stay his.** Each one is him agreeing to something, stating something about himself, or sending the
  application in his name, so he does them himself.

## Threat model

- **Assets:** Alex's signed-in sessions on job sites, in Chrome; the service account key in `.env` and in the
  routine's secrets, which will also read the resumes folder, the master experiences Doc and the private steps Doc; the Google `drive.file`
  token, on the Mac and in the routine's secrets; the Job Applications Tracker; the resume PDFs and the local answers file, which hold his
  contact details; the Playwright profile's cookies, if that fallback is used.
- **Actors and trust boundaries:** job posting and application pages are written by employers and ATS vendors, and any
  text on them is untrusted. Google, the tracker and Alex's own Chrome are trusted. Alex is the last check before
  anything is sent.
- **Standard pieces:** Sheets and Drive APIs through `gspread` and the Google client, Claude in Chrome, Playwright.
- **Custom pieces:** the queue, export, `google-auth` and mark-applied commands; `build_resume.py`'s upload; the
  `/draft-resume` and `/fill-applications` instructions and the stop list; the routine's prompt.

| Threat | Mitigation | Residual risk |
| ------ | ---------- | ------------- |
| A posting page tells the session to go elsewhere, email someone or upload a file | The command opens only the tracker's posting link, follows the site's own apply button, uploads only that row's PDF, and treats page text as data | A site that redirects to a look-alike domain; Alex sees the tab before he signs in |
| The wrong resume attached to an application | PDFs are named by company and role; the session checks the name against the row before uploading | Two rows for the same company and role; the session asks which |
| The session submits, or accepts terms, for Alex | The stop list above; the command never presses Submit or ticks agreement boxes | A site whose "Next" also submits; the command reads each button's label before pressing it and stops when unsure |
| A tracker write to the wrong row | Match by posting link; refuse zero or several matches; change only Status, Last Updated, Follow-up By | A posting link pasted wrong in the tracker |
| Personal data in the public repo or CI logs | `job-hunt-docs/`, `*.pdf`, `*.doc`, `*.docx` gitignored; a pre-commit hook refuses those paths; Claude Code may not force-add ignored files; a test fails if one is tracked; answers file, resume rules config and Playwright profile stay outside the repo or gitignored; the new commands never run in CI | A commit made without the pre-commit hook installed; the test catches it only in CI, after the push |
| The service account reading more of Drive | It sees only what Alex shares with it | Sharing a parent folder by mistake |
| The Google token leaking from the Mac or the routine | `drive.file` reaches only the script's own folder and Docs, in the job-search account; the token file is gitignored and never printed | Whoever holds it can read, change or delete the resumes the script made until Alex revokes it in that account |
| The routine printing personal data in its logs | It follows the repo's logging rules (counts and IDs only), and its private steps come from the private Doc | A routine session's own transcript holds what it read, as the scheduled task's does today |

## Build plan

1. **This record** (docs only).
2. **Upload test:** in the CLI with `/chrome`, attach a local PDF to a test file field, such as a form Alex makes in
   Google Forms. No real application. **Done Dec 31:** Alex ran it and the upload box showed the file's real name.
   Claude Code asked for permission to use Downloads, so he put the file in a folder inside the repo instead, which
   led to `job-hunt-docs/` and its guards.
3. **`tracker queue`:** read-only, with fixture tests, plus an update to `CLAUDE.md`'s Sheets rule for the new reads.
   **Built Dec 31:** `python -m jobscraper tracker queue [--json]`, read-only Sheets scope, Applications tab only,
   refuses to run in CI. Status matching ignores the kind of dash, case and spacing.
4. **Move to the job-search account** (mostly Alex's clicks, with a README checklist). **Done Jan 1**, apart from
   the shares that need the new folder: the tracker and master Doc are owned by the job-search account, and the old
   Resumes folder is shared with it and the service account. The OAuth app was already in production, so no test
   user was needed. The last items were done Jan 1 after step 5: the new folder is shared with the service
   account, and Alex connected the job-search account's Drive in Claude Duet.
   - transfer the Job Applications Tracker and the master experiences Doc to the job-search account, and share both
     back to his personal account as Editor;
   - share the personal account's old Resumes folder with the job-search account and the service account as Viewer;
   - add the job-search account as a test user on the Cloud project's OAuth consent screen, if it isn't one yet;
   - connect the job-search account's Google Drive in Claude Duet, or share the new resumes folder back to his
     personal account, so Claude there still sees the new Docs;
   - share the new folder, the master Doc and the private steps Doc with the scraper's service account as Viewer.
     Shares made before an ownership transfer stay in place.
5. **`google-auth` and the folder:** the one-time `drive.file` sign-in as the job-search account, the setup command
   that makes the resumes folder, a copy step for the unsent applications' Docs (the service account
   exports each old Doc as `.docx` from the archive, and the sign-in uploads it into the new folder as a new Doc, which
   `drive.file` can then reach), README steps (enable the Drive API in
   the existing Cloud project, share with the service account as Viewer), and tests with a fake Drive client.
   **Built Jan 1:** the sign-in is `python -m jobscraper drive auth` (named under one `drive` command with
   `setup-folder` and `copy`, rather than `google-auth`), with an optional `.env` guard on which account signs in.
   `setup-folder --share-with-service-account` makes the share itself. Setup steps are in the README under
   "Application documents in Drive". Alex ran the setup on his Mac on Jan 1 with the Gmail OAuth client file.
6. **`export-resume`:** Drive export with the service account, the PDF folder in `.env`, and tests.
   **Built Jan 2:** `python -m jobscraper drive export --waiting | --doc ...`, under the same `drive` command. The
   service account exports first and the job-search sign-in is the fallback for Docs only the tool can see. PDFs keep
   the Doc title, go to `job-hunt-docs/` (or `JOB_HUNT_DOCS_DIR`), and replace an older PDF of the same name; a folder
   inside the repo other than `job-hunt-docs/` is refused.
7. **Move `build_resume.py` in:** the script, its rules loaded from the private Doc or the local copy, upload into
   the folder, and tests on a made-up spec.
   **Built Jan 2:** `src/jobscraper/resume.py` is the Drive script's layout and generic rules, unchanged: for the
   same spec and rules it writes a `.docx` with the same contents. `python -m jobscraper resume build` adds `--upload` into the
   resumes folder. The personal rules moved to a private Doc made by `resume init-rules` inside the resumes folder, so
   the service account reads it through the folder's share and no extra share is needed; they use a one-line
   `ban:`/`warn:` format instead of JSON because Google Docs turns typed quotes curly. Until step 9 replaces the
   scheduled task, the task still runs its Drive copy of `build_resume.py`, so a change to one copy must be made in
   the other too.
8. **`/draft-resume`:** the drafting command, reading the private steps, adding the Applications row as today.
9. **Routine:** the lead-screening routine on this repo and its secrets. Alex pauses the old task in the Claude app,
   and deletes it after the routine's first clean week. The old task's Drive connector signs in to his personal
   account, so its drafting part is retired once `/draft-resume` exists, not pointed at the new account.
10. **`/fill-applications`:** the command's instructions, the stop list, a template for the local answers file, and the
   upload path step 2 picked.
11. **`tracker mark-applied`:** the narrow write, with tests and the matching `CLAUDE.md` rule change, wired into step 10.
12. **Optional:** a Playwright fallback with a dedicated profile; a README section for the backup entry points.

## Consequences

- Alex runs `/fill-applications` when he has time to apply. The session does the reading, exporting, filling and
  uploading, and he signs in, answers the personal questions and submits.
- The scraper's service account gains read access to the resumes folder, and Alex enables the Drive API once. Any
  resume Doc saved outside that folder can't be exported until it's moved in.
- Resume drafting and lead screening leave the Claude app's scheduled task for this repo: a `/draft-resume` command
  and a Claude Code routine. The old task is retired after the routine's first clean week.
- Alex does a one-time Google sign-in on his Mac and adds that token and the service account JSON as routine
  secrets. If the OAuth app stays in testing mode, the token expires after 7 days, as the README notes for Gmail.
- All job-hunt Google files live under his job-search account. The tracker and master Doc keep their links, old
  resumes stay in his personal Drive as a shared archive, and only unsent applications' Docs are copied. The service
  account reads the new folder, the master Doc and the private steps Doc, which holds the private steps and resume
  rules.
- Tools that still sign in to his personal Google account (Claude Duet's Drive and Sheets connectors, the weekly
  tracker review, the networking events scan, the application-update channel) keep working through the Editor share
  back. They see the new resumes only once the job-search Drive is connected or the folder is shared back.
- The repo gains a resume builder and Drive code, so `CLAUDE.md`'s rules grow a Drive section: create only in the
  script's folder, never delete.
- `CLAUDE.md`'s Sheets rule widens to the queue read and one narrow Applications write, with tests.
- Claude in Chrome's file upload works from the CLI, so the first version can attach files itself. A site where it
  fails costs Alex a drag, or moves to Playwright.
- Resume and cover letter files sit inside the public repo's folder. The guards make an accidental commit unlikely,
  but a file pushed by mistake is public at once and must be treated as leaked (remove it and rewrite history only
  with Alex's say).
- The backups share the CLI's commands and Claude plan, so they cover being away from the desk, not usage limits.
- Revisit when: Claude in Chrome or Claude Code gains or loses file upload; Google changes what `drive.file` can
  reach; the routine can't run unattended; a site breaks the fill often; or Alex wants Claude to handle a step on
  the stop list.
