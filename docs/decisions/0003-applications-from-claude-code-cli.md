# 0003: Draft resumes and fill out applications from job-huntinator

- **Status:** Proposed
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

## Decision

Move resume drafting into this repo and build an on-demand `/fill-applications` command for a Claude Code CLI
session in it, in small PRs:

- **Queue:** `python -m jobscraper tracker queue` lists Applications rows with Status `Resume drafted – not submitted`,
  with company, role, posting link and resume link. It only reads.
- **`build_resume.py` moves into this repo.** Before it moves, its personal parts move out: the resume rules that
  name past schools and employers, and any Doc or folder IDs. They go in the private Doc described under Drafting, so
  the CLI and the cloud routine read the same rules, with a gitignored local copy for the CLI to use offline. Contact
  details are already passed in through the spec, not stored in the script.
- **Creating Docs:** a new `python -m jobscraper google-auth` does a one-time Google sign-in as Alex on his Mac with
  the `drive.file` scope and saves the token in a gitignored folder, the way `gmail-auth` works today. The Docs are
  then Alex's own. A setup command makes a Drive folder for resumes and cover letters through that sign-in, and
  `build_resume.py` uploads each new Doc into it. Alex moves the files from his hand-made Resumes folder into it once,
  then removes the empty old folder.
- **Drafting:** a `/draft-resume` CLI command follows the scheduled task's drafting steps with the repo's
  `build_resume.py`, from his master experiences Doc, and adds the Applications row as today. The private steps
  (sheet details, phone rule, gap questions, resume rules) stay out of the public repo, in one private Doc that the
  service account can read.
- **Schedule:** the twice-daily lead screening becomes a Claude Code routine on this repo, replacing the scheduled
  task. Its credentials (the service account JSON and the Google token) are stored as secrets in the routine's cloud
  environment. The old scheduled task's schedule is paused, not deleted, so Alex can switch back if the
  routine's first week goes badly.
- **PDFs:** `python -m jobscraper export-resume` exports each resume Doc to PDF through the Drive API with the
  scraper's service account, which gets Viewer on the resumes folder, the master experiences Doc and the private steps Doc only. It also
  reads Docs Alex moved in by hand, which `drive.file` can't see. Each PDF keeps its Doc's title, which
  `build_resume.py` already sets to a clean name such as `Alex_Le_Resume_<Company>_<Role>`. Files go to a folder on
  the Mac outside the repo, such as one in Documents, with its path in the gitignored `.env`.
- **Browser:** Claude in Chrome through the CLI's `/chrome`, in Alex's own Chrome, one application at a time, in a tab
  the session opens from the tracker's posting link. Playwright with a dedicated profile is the fallback for a site
  where Claude in Chrome can't fill or upload.
- **Upload:** Claude in Chrome's upload tool with the local PDF path, if a first test shows it can read files on the
  Mac. If it can't, Playwright's file upload, and then `open -R <pdf>` so Alex drags the file in.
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
- **A sign-in as Alex creates the Docs.** A service account has no Drive storage on a personal account, so the Docs
  have to be made as Alex. A token on his Mac works for the CLI and, as a secret, for the routine.
- **`drive.file` over full Drive access.** Google describes `drive.file` as reaching only files the app creates or
  that the user opens or shares with it through a picker. Google's own Java sample for making a folder and uploading
  into it uses `drive.file`, so the script can make its own folder and fill it. Google's docs don't say it can add
  files to a folder made by hand, which is why the script makes the folder and Alex moves his files over once. Full
  Drive access would avoid that move, but a leaked token could then read and change his whole Drive.
- **The service account stays for reading.** It already holds Sheets access, and as Viewer on the folder and two Docs it
  can export any Doc in the folder, including the ones Alex moved in by hand.
- **A routine for the schedule.** It runs in the cloud on this repo, so it needs no Mac awake, and Claude Code reads the
  repo's `CLAUDE.md` and commands there too. Pausing the old task instead of deleting it covers a bad first
  week.
- **The Doc's title as the PDF name.** Alex chose it. The title already names the company and role, which also lets
  the session check it attached the right file.
- **PDFs outside the repo.** The repo is public, so a gitignored folder inside it is one `.gitignore` slip away from
  pushing his resumes. A folder elsewhere on the Mac can't be committed by accident.
- **One copy of `build_resume.py`.** Two copies, one in Drive and one here, would drift apart. Its personal rules move
  to local config first because the repo is public. Exporting the Google Doc, not the
  original `.docx`, keeps any edit he made in Docs and matches what he saw there.
- **Claude in Chrome first.** It uses his real Chrome with his saved sign-ins and password manager, and he can watch each
  tab. Its limit to Claude-opened tabs doesn't matter here, since the session opens the posting itself. Its file
  upload from the CLI is unconfirmed, so the first build step tests it.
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
| Personal data in the public repo or CI logs | PDFs, answers file, resume rules config and Playwright profile live outside the repo or are gitignored; the new commands never run in CI; tests use made-up fixtures | A file copied into the repo by hand; `.gitignore` and the gitleaks hook catch some cases |
| The service account reading more of Drive | It sees only what Alex shares with it | Sharing a parent folder by mistake |
| The Google token leaking from the Mac or the routine | `drive.file` reaches only the script's own folder and Docs; the token file is gitignored and never printed | Whoever holds it can read, change or delete the resumes the script made until Alex revokes it in his Google account |
| The routine printing personal data in its logs | It follows the repo's logging rules (counts and IDs only), and its private steps come from the private Doc | A routine session's own transcript holds what it read, as the scheduled task's does today |

## Build plan

1. **This record** (docs only).
2. **Upload test:** in the CLI with `/chrome`, attach a local PDF to a test file field, such as a form Alex makes in
   Google Forms. No real application. Record the result here, since it decides step 9's upload path.
3. **`tracker queue`:** read-only, with fixture tests, plus an update to `CLAUDE.md`'s Sheets rule for the new reads.
4. **`google-auth` and the folder:** the one-time `drive.file` sign-in, the setup command that makes the resumes
   folder, README steps (enable the Drive API in the existing Cloud project, share the folder and the master Doc with
   the service account as Viewer, move the old files over), and tests with a fake Drive client.
5. **`export-resume`:** Drive export with the service account, the PDF folder in `.env`, and tests.
6. **Move `build_resume.py` in:** the script, its rules loaded from the private Doc or the local copy, upload into
   the folder, and tests on a made-up spec.
7. **`/draft-resume`:** the drafting command, reading the private steps, adding the Applications row as today.
8. **Routine:** the lead-screening routine on this repo and its secrets. Alex pauses the old task in the Claude app,
   and deletes it after the routine's first clean week.
9. **`/fill-applications`:** the command's instructions, the stop list, a template for the local answers file, and the
   upload path step 2 picked.
10. **`tracker mark-applied`:** the narrow write, with tests and the matching `CLAUDE.md` rule change, wired into step 9.
11. **Optional:** a Playwright fallback with a dedicated profile; a README section for the backup entry points.

## Consequences

- Alex runs `/fill-applications` when he has time to apply. The session does the reading, exporting, filling and
  uploading, and he signs in, answers the personal questions and submits.
- The scraper's service account gains read access to the resumes folder, and Alex enables the Drive API once. Any
  resume Doc saved outside that folder can't be exported until it's moved in.
- Resume drafting and lead screening leave the Claude app's scheduled task for this repo: a `/draft-resume` command
  and a Claude Code routine. The old task is retired after the routine's first clean week.
- Alex does a one-time Google sign-in on his Mac and adds that token and the service account JSON as routine
  secrets. If the OAuth app stays in testing mode, the token expires after 7 days, as the README notes for Gmail.
- Alex moves his existing resumes and cover letters into the script's folder once. The service account reads the
  folder and the master experiences Doc, and the private steps and resume rules live in one private Doc.
- The repo gains a resume builder and Drive code, so `CLAUDE.md`'s rules grow a Drive section: create only in the
  script's folder, never delete.
- `CLAUDE.md`'s Sheets rule widens to the queue read and one narrow Applications write, with tests.
- Claude in Chrome's file upload decides how much the first version does alone. If it fails, every upload costs Alex a
  drag, or a site moves to Playwright.
- The backups share the CLI's commands and Claude plan, so they cover being away from the desk, not usage limits.
- Revisit when: Claude in Chrome or Claude Code gains or loses file upload; Google changes what `drive.file` can
  reach; the routine can't run unattended; a site breaks the fill often; or Alex wants Claude to handle a step on
  the stop list.
