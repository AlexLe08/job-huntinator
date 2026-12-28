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

## Threat model

Added from the weekly status report for Dec 21–28, 2026, drafted from the code in `apps-script/recruiter-alert/`
(#23) and the open #24; rows marked "with #24" apply once that PR merges.

- **Assets:** the headers (sender, subject, labels) of Alex's job-search mailbox; the script's OAuth grant on that
  account; the saved Gmail position (`lastHistoryId`) and, with #24, the Discord webhook URL, both in Script
  Properties; the execution log (`exceptionLogging: STACKDRIVER`), which holds the sender, subject and reason for
  every new message; the script ID in `.clasp.json`.
- **Actors and trust boundaries:** Alex's Google account and the Apps Script project are trusted. Anyone who emails
  that address controls the sender and subject the script reads, so both are untrusted input. With #24, Discord is a
  third party that receives and keeps the sender and subject of direct and maybe mail. The repository is public.
- **Standard pieces:** Google OAuth scopes and the Apps Script consent screen (`gmail.metadata`, which can't read
  bodies or attachments, plus `script.scriptapp` for the trigger and, with #24, `script.external_request`), Script
  Properties for state and the secret, TLS to Gmail (and to Discord, with #24), and with #24, Discord webhooks with
  `allowed_mentions` and the suppress-embeds flag.
- **Custom pieces:** the rules in `classify.js`, the one-run-at-a-time history read in `main.js` and, with #24, the
  webhook URL check, the formatting escape, the 2,000-character limit (extra alerts counted, not shown) and the one-post-per-run guard in `discord.js`.

| Threat | Mitigation | Residual risk |
| ------ | ---------- | ------------- |
| A crafted sender or subject changing how a ping looks or pinging people (with #24) | Discord formatting characters are backslash-escaped; `allowed_mentions: {parse: []}`; link previews suppressed | A subject can still carry a plain link or misleading text. `<` isn't escaped, so `<@id>`, `<@&id>`, `<#id>`, `<t:…>` and `<:emoji:id>` still render as user, role or channel pills, timestamps or emoji: `allowed_mentions` stops the ping, not the rendering (#24 could escape `<`). The ping is a prompt to look in Gmail, not a source of truth |
| A crafted sender or subject steering the verdict | `classify.js` only labels a message direct, maybe or skipped; step 1 changes nothing in Gmail | A sender can dress mail up as a recruiter's to get a ping, or a recruiter's mail can be skipped; the hourly Claude watch is the backup |
| The webhook URL leaking from the repo or logs (with #24) | Kept in the `DISCORD_WEBHOOK_URL` script property, never committed; a failed post logs its HTTP status, and a thrown error's message masks the URL | Anyone with editor access to the script can read Script Properties. The mask is `.replace(url, '<webhook>')`, which replaces only the first occurrence, so an error message naming the URL twice would log it once |
| A leaked webhook URL | — | Anyone holding it can post to that channel until Alex deletes the webhook in Discord and sets a new one |
| A mistyped or swapped property sending mail details elsewhere (with #24) | The URL must match `https://discord.com/api/webhooks/<id>/<token>` (or its canary, ptb and discordapp hosts) before anything is sent | A webhook into the wrong Discord channel still passes the check |
| Sender and subject leaving Google (with #24) | Only direct and maybe mail is posted, never bodies or attachments (the scope can't read them) | Discord keeps those posts under its own retention; anyone who can read the channel sees them |
| The grant reading more than it needs | `gmail.metadata` only: headers and labels, no bodies, no changes | Labels and drafts (later steps) need a wider scope and a new consent; the grant lasts until Alex revokes it in his Google account |
| The script ID or real addresses in the public repo | `.clasp.json` and `.clasprc.json` are gitignored; tests and docs use made-up addresses | A copy-paste of a real address into a test or fixture; review is the guard |
| A backlog or a Discord outage causing repeated or old pings (with #24) | At most 50 messages a run, one post a run, sent after the saved position moves on; a failed post isn't retried | A failed post's mail is never pinged. In a backlog, a run reads at most 5 history pages and checks only the first 50 ids, yet still saves the newest history id, so mail past the 50th message (or past 5 pages) is skipped for good: the run logs a "Backlog" warning, and only the hourly watch ever sees it |

## Consequences

- Alerts can lag by up to a minute. If that turns out too slow, push can be added later, because the rules
  (`classify.js`), labels, draft and Discord ping are the same code either way.
- The script has to stay inside the free account's 90 minutes of trigger runtime a day, so a quiet run must exit after
  one Gmail call, and a later step limits it to 8 AM to 9 PM.
- The hourly Claude watch stays as the backup. Once the script labels mail, the watch skips those threads, so no thread
  gets two drafts.
- Step 1 only logs, under a scope that can read headers and labels. Labels and drafts will need a wider Gmail scope
  and a new authorization.
- Its limits (proposed from the code, for Alex to confirm or cut): it watches one mailbox, from one script, with one saved position, so a second account means a second
  copy. A run reads at most 5 history pages and checks at most 50 new messages, then saves the newest position
  anyway, so in a backlog the rest are never checked by the script. If the script stops for longer than Gmail keeps history ids (about
  a week, sometimes hours), it restarts from now and the mail in between is never checked; only the hourly watch
  sees it.
- Revisit when (proposed, for Alex to confirm or cut): a step needs a wider Gmail scope (labels or drafts); alerts move to Gmail push (Pub/Sub); a ping
  would carry body text or attachments; the Discord channel is shared with anyone else; runs come near the 90-minute
  daily trigger quota; or Google changes what `gmail.metadata` grants.
