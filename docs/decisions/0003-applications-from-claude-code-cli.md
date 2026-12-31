# 0003: Fill out waiting applications from a Claude Code CLI session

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

## Options considered

1. **Where it runs:** the Claude Code CLI on his Mac; the Claude desktop app's Claude Code; a session started remotely
   through Remote Control; or a cloud Claude session with no access to his Mac.
2. **Which waiting rows to work:** Applications rows with Status `Resume drafted – not submitted`, read through a new
   read-only command in this repo, or through a Google Sheets connector inside the session.
3. **Building resumes:** keep the scheduled task as the drafter, or move drafting into the CLI.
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

## Decision

Build an on-demand `/fill-applications` command for a Claude Code CLI session in this repo, in small PRs:

- **Queue:** `python -m jobscraper tracker queue` lists Applications rows with Status `Resume drafted – not submitted`,
  with company, role, posting link and resume link. It only reads.
- **Resumes:** the scheduled task keeps drafting them for now, and saves each new resume and cover letter Doc in
  Alex's Drive folder **Resumes** (made Dec 31, with the existing ones moved in). Its upload step sets that folder as
  the parent, since `build_resume.py` only writes local files.
- **`build_resume.py` moves into this repo,** so the CLI and the scheduled task run the same copy. Before it moves, its
  personal parts go into a gitignored local config: the resume rules that name past schools and employers, and any
  Doc or folder IDs. Contact details are already passed in through the spec, not stored in the script. The scheduled
  task's prompt then points at the repo copy instead of the Drive one. Drafting from the CLI stays a later, optional
  step.
- **PDFs:** `python -m jobscraper export-resume` exports each resume Doc to PDF through the Drive API with the
  scraper's service account, which gets Viewer on the Resumes folder only. Each PDF keeps its Doc's title, which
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
- **Keep drafting in the scheduled task for now.** It works today and holds the private drafting steps, which can't go
  in this public repo. The CLI starts where that flow stops, so the first PRs change nothing that works.
- **Service account on one folder, for the PDFs.** It reuses credentials Alex already set up and can only see what he
  shares with it. An OAuth `drive.readonly` token would read all of his Drive, which is much wider than the job needs.
  Before Dec 31 his resumes had no folder of their own, so he made Resumes for this.
- **The scheduled task keeps uploading.** A service account has no Drive storage of its own, so it can't create the
  Docs in Alex's folder; the scheduled task uploads them as Alex. Read-only access is all the CLI needs.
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

- **Assets:** Alex's signed-in sessions on job sites, in Chrome; the service account key in `.env`, which will also
  read the resumes folder; the Job Applications Tracker; the resume PDFs and the local answers file, which hold his
  contact details; the Playwright profile's cookies, if that fallback is used.
- **Actors and trust boundaries:** job posting and application pages are written by employers and ATS vendors, and any
  text on them is untrusted. Google, the tracker and Alex's own Chrome are trusted. Alex is the last check before
  anything is sent.
- **Standard pieces:** Sheets and Drive APIs through `gspread` and the Google client, Claude in Chrome, Playwright.
- **Custom pieces:** the queue, export and mark-applied commands; the `/fill-applications` instructions and their stop
  list.

| Threat | Mitigation | Residual risk |
| ------ | ---------- | ------------- |
| A posting page tells the session to go elsewhere, email someone or upload a file | The command opens only the tracker's posting link, follows the site's own apply button, uploads only that row's PDF, and treats page text as data | A site that redirects to a look-alike domain; Alex sees the tab before he signs in |
| The wrong resume attached to an application | PDFs are named by company and role; the session checks the name against the row before uploading | Two rows for the same company and role; the session asks which |
| The session submits, or accepts terms, for Alex | The stop list above; the command never presses Submit or ticks agreement boxes | A site whose "Next" also submits; the command reads each button's label before pressing it and stops when unsure |
| A tracker write to the wrong row | Match by posting link; refuse zero or several matches; change only Status, Last Updated, Follow-up By | A posting link pasted wrong in the tracker |
| Personal data in the public repo or CI logs | PDFs, answers file, resume rules config and Playwright profile live outside the repo or are gitignored; the new commands never run in CI; tests use made-up fixtures | A file copied into the repo by hand; `.gitignore` and the gitleaks hook catch some cases |
| The service account reading more of Drive | It sees only what Alex shares with it | Sharing a parent folder by mistake |

## Build plan

1. **This record** (docs only).
2. **Upload test:** in the CLI with `/chrome`, attach a local PDF to a test file field, such as a form Alex makes in
   Google Forms. No real application. Record the result here, since it decides step 6's upload path.
3. **`tracker queue`:** read-only, with fixture tests, plus an update to `CLAUDE.md`'s Sheets rule for the new reads.
4. **`export-resume`:** Drive export with the service account, README setup (enable the Drive API in the existing
   Cloud project, share the resumes folder as Viewer, set the PDF folder in `.env`), and tests.
5. **Move `build_resume.py` in:** the script with its personal rules read from a gitignored config, tests on a
   made-up spec, and the change to the scheduled task's prompt (to the repo copy and the Resumes folder), which Alex
   makes in the Claude app.
6. **`/fill-applications`:** the command's instructions, the stop list, a template for the local answers file, and the
   upload path step 2 picked.
7. **`tracker mark-applied`:** the narrow write, with tests and the matching `CLAUDE.md` rule change, wired into step 6.
8. **Optional:** a Playwright fallback with a dedicated profile; drafting resumes from the CLI; a section in the README
   for the backup entry points.

## Consequences

- Alex runs `/fill-applications` when he has time to apply. The session does the reading, exporting, filling and
  uploading, and he signs in, answers the personal questions and submits.
- The scraper's service account gains read access to the Resumes folder, and Alex enables the Drive API once. Any
  resume Doc saved outside that folder can't be exported until it's moved in.
- The scheduled task's prompt changes twice: it saves new Docs in Resumes, and later it runs the repo's
  `build_resume.py`.
- The repo gains a resume builder, with its personal rules kept in a local config that each machine needs a copy of.
- `CLAUDE.md`'s Sheets rule widens to the queue read and one narrow Applications write, with tests.
- Claude in Chrome's file upload decides how much the first version does alone. If it fails, every upload costs Alex a
  drag, or a site moves to Playwright.
- The backups share the CLI's commands and Claude plan, so they cover being away from the desk, not usage limits.
- Revisit when: Claude in Chrome or Claude Code gains or loses file upload; the scheduled task stops drafting resumes
  or stops using the Resumes folder;
  a site breaks the fill often; or Alex wants Claude to handle a step on the stop list.
