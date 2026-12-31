# 0002: Recruiter alert labels and template reply drafts

- **Status:** Proposed
- **Date:** 2026-12-30

## Context

The recruiter alert script (decision 0001) logs each new inbox message's verdict and pings Discord for direct and
maybe mail. The next step in the plan was to label recruiter mail and save a ready reply draft, as the hourly Claude
routine "Recruiter email watch" does, but within a minute. That routine labels real recruiter threads "Recruiters"
plus Important and keeps them in the inbox.

## Options considered

1. **Scope:** `gmail.modify` alone, or full mail access (`https://mail.google.com/`). `gmail.labels` and
   `gmail.compose` can't add a label to a thread.
2. **Which mail:** label and draft direct mail only, or also label maybe mail.
3. **Draft text:** a fixed template, Gemini, or Claude through a routine's API trigger.

## Decision

Ask for `gmail.modify` only. Label direct mail "Recruiters" and Important, and save a fixed template reply in the same
thread, unless the thread already has the label, a draft, or a message Alex sent. Maybe mail gets the Discord ping
only.

## Why

- **`gmail.modify` is the narrowest scope that can add a label.** It also covers drafts, so one Gmail scope does both.
  Full mail access would add permanent deletion, which the script never needs.
- **The code, not the scope, keeps the script from sending.** `gmail.modify` allows sending, archiving and trashing,
  so a test fails if any of those calls appear, and the script still reads headers only.
- **Same label as the hourly watch.** Both tools agree on what a recruiter thread looks like in Gmail.
- **Direct only.** Most maybe mail is application receipts from Greenhouse, Lever and similar tools. Labeling it would
  bury real recruiter threads under the Recruiters label and mark receipts Important.
- **One draft per thread.** Skipping threads that already have the label or a draft keeps the script from adding a
  second draft on top of the hourly watch's or its own. Skipping threads Alex already wrote in avoids a "thanks for
  reaching out" reply in the middle of a conversation.
- **A template, for the same reasons as 0001.** The Gemini free tier lets Google use the text, and Claude drafting is a
  preview feature that costs usage. A template can't judge fit, so it stays neutral and asks for pay, location, stack
  and next steps, in the voice the hourly watch uses.

## Threat model

- **Assets:** Alex's job-search mailbox, now including its labels and drafts; the script's OAuth grant, now
  `gmail.modify`; the template text in `template.js`.
- **Actors and trust boundaries:** anyone who emails that address controls the From name, address, subject,
  Message-ID and References headers that go into a draft, so all of them are untrusted input. Gmail is trusted. A
  draft is never sent by the script, so Alex is the last check before anything leaves his account.
- **Standard pieces:** Gmail API threads, labels and drafts through the Apps Script advanced service; RFC 2822 reply
  headers (`In-Reply-To`, `References`) and RFC 2047 encoding for a non-ASCII subject.
- **Custom pieces:** the skip checks in `handleDirect_` (label, draft, sent), the first-name parser and header builder
  in `reply.js`, and the banned-call test in `test/main.test.js`.

| Threat | Mitigation | Residual risk |
| ------ | ---------- | ------------- |
| The script sending, archiving or trashing mail under the wider scope | No send, trash, delete or label-removal call exists, and a test fails if one is added | Anyone who can edit the Apps Script project can change the code; the grant lasts until Alex revokes it in his Google account |
| A crafted header adding recipients or headers to a draft | Line breaks are stripped from every header value; To is only the parsed sender address; the draft has no Cc or Bcc | A sender can put misleading text in the subject; Alex reads the draft before sending |
| A crafted From name in the greeting | Only a first word made of letters, dots, apostrophes and hyphens is used, and team words fall back to "there" | An odd but valid name still appears in "Hi …,", which Alex sees in the draft |
| A spoofed or wrongly classified sender getting a draft | The draft is only saved, never sent | A stray draft and label on a non-recruiter thread, which Alex deletes |
| Two drafts on one thread | The script skips threads with the label or a draft, and labels only after its draft is saved | The hourly watch tracks threads in its own memory, not by the label, so it can still draft on a thread the script drafted until its prompt checks for the label or a draft |
| A Gmail error stopping the run | Each email's label and draft step is caught and logged, and the run goes on | That email keeps no label or draft from the script; the hourly watch is the backup |

## Consequences

- Alex authorizes a broader Gmail permission once. Until he does, runs fail with an authorization error.
- Recruiter threads get the label, Important and a ready draft within about a minute. The Discord ping says when a
  draft was saved.
- Maybe mail is left for Alex and the hourly watch to judge.
- The hourly watch's prompt should start checking the Recruiters label or an existing draft, so the two tools never
  both draft on one thread.
- Revisit when: a draft would be sent automatically; the script needs the message body (for example, Claude drafting);
  maybe mail turns out to hold many real recruiters; or the template's fixed questions start to fit badly.
