# 0001: Recruiter alert as a 1-minute Apps Script poll

- **Status:** Proposed
- **Date:** 2026-12-27

## Context

Alex wants an alert within about a minute when a recruiter emails his job-search Gmail, and later a ready reply draft.
His hourly Claude routine "Recruiter email watch" already labels recruiter mail and saves drafts, but an hour is too slow.

## Options considered

1. Apps Script, time-driven trigger every minute, reading Gmail history since the last run.
2. Option 1, with Claude writing drafts through a Claude Code routine's API trigger.
3. Gmail push (Pub/Sub) to a receiver such as the Oracle VM bot, with a polling backup.

## Decision

Option 1 first, built in small PRs starting with a log-only script (`apps-script/recruiter-alert/`).

## Why

- **About a minute is fast enough.** A 1-minute trigger meets the goal, costs nothing on a free Google account and takes
  about an hour to set up.
- **Push isn't worth it yet.** It could reuse Alex's existing Google Cloud project, but it still needs a Pub/Sub topic,
  publish rights for Gmail, a receiver and a watch renewed every week, and billing on that project is unconfirmed.
  Google also says a push alert can arrive late or not at all, so a polling backup would be needed anyway.
- **Template drafts, not Gemini.** On Gemini's free tier, Google uses prompts to improve its products and people may
  review them. Recruiter emails are full of personal details.
- **Claude drafting stays a later option.** A routine's API trigger works with just the message ID, but it's a preview
  feature and every draft uses Alex's Claude usage.

## Consequences

- Alerts can lag by up to a minute. If that turns out too slow, push can be added later, because the rules
  (`classify.js`), labels, draft and Discord ping are the same code either way.
- The script has to stay inside the free account's 90 minutes of trigger runtime a day, so a quiet run must exit after
  one Gmail call, and a later step limits it to 8 AM to 9 PM.
- The hourly Claude watch stays as the backup. Once the script labels mail, the watch skips those threads, so no thread
  gets two drafts.
- Step 1 only logs, under a scope that can read headers and labels. Labels and drafts will need a wider Gmail scope
  and a new authorization.
