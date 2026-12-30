# Recruiter alert (Apps Script)

A Google Apps Script that checks Alex's job-search Gmail every minute for direct recruiter email. It's separate from the
Python scraper: it runs in Alex's own Google account, not in GitHub Actions.

Each run reads the inbox mail that arrived since the last run, decides whether each message looks like a direct
recruiter email and writes one line per message to the script's execution log. A direct recruiter email gets the
"Recruiters" and Important labels and a template reply draft in its thread. Direct and maybe mail is posted to a Discord
channel. The script never sends, archives, trashes or deletes mail. The manifest asks for three scopes:

- `gmail.modify`: read mail, add labels and save drafts. See [Why gmail.modify](#why-gmailmodify).
- `script.scriptapp`: lets `installTrigger()` add its own trigger.
- `script.external_request`: lets the script post to the Discord webhook.

### Why gmail.modify

Adding a label to a thread needs `gmail.modify` (or full mail access); no narrower scope allows it. `gmail.labels` can
only make labels, and `gmail.compose` can only make drafts and send. `gmail.modify` also covers drafts, so it's the one
Gmail scope the script asks for.

The trade-off: Google lets that scope read whole messages, send mail, archive it and move it to the trash, even though
this code does none of that. The script still asks Gmail only for headers. `test/main.test.js` fails if the code ever
calls a send, trash, delete or label-removal method, so a later change can't add one quietly. Step 1's `gmail.metadata`
scope was dropped rather than kept beside it, because Gmail applies that scope's limits whenever it's in the grant.

## What it logs

One line per new inbox message (sent mail, drafts, spam and trash are left out):

```
[direct] jane@acme-staffing.com | Frontend role at a fintech | person's address, no bulk headers | CATEGORY_UPDATES | id 18c…
[maybe] no-reply@us.greenhouse-mail.io | Thanks for applying | applicant tracking system (greenhouse-mail.io) | … | id …
[skip] messages-noreply@linkedin.com | New message from … | job board (linkedin.com) | CATEGORY_SOCIAL | id …
```

That's the verdict, sender address, subject (cut at 80 characters), the rule that decided it, the Gmail category and the
message ID. A run with no new mail logs nothing and posts nothing. A run with new mail also logs how long it took.

The rules are in `classify.js`, checked in this order:

| Verdict | When |
|---|---|
| skip | no sender address |
| skip | a job-board domain, including LinkedIn (its message notifications come from `messages-noreply@linkedin.com`) |
| maybe | an applicant tracking system (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, iCIMS, Jobvite, Workable, BambooHR, Recruitee); the log notes a non-ATS Reply-To |
| skip | a no-reply or notification address (`noreply@`, `do-not-reply@`, `notifications@`, …) |
| skip | `Precedence: bulk`, `list` or `junk` |
| skip | an `Auto-Submitted` header other than `no` |
| skip | a `List-Id` header |
| direct | everything else; an unsubscribe header alone doesn't rule mail out, but the log mentions it |

Gmail's tabs aren't used as a filter, because in this inbox recruiter mail, LinkedIn and alerts all land outside Primary.

## Labels and drafts

Only **direct** mail is labeled and drafted. Maybe mail (applicant tracking systems such as Greenhouse) is mostly
application receipts and status updates, so labeling it would fill the Recruiters label with noise and mark receipts
Important. It still gets the Discord ping, and the hourly Claude watch still reviews it.

For a direct email, the script reads the thread's labels and then:

| The thread already… | Labels | Draft |
|---|---|---|
| has the Recruiters label (the hourly watch or an earlier run handled it) | left as they are | none |
| has a draft | adds Recruiters and Important | none, so no thread gets two drafts |
| has a message Alex sent | adds Recruiters and Important | none, since a template would read oddly mid-conversation |
| none of these | adds Recruiters and Important | the template reply |

The thread stays in the inbox. The label is made if it doesn't exist yet, and it's the same "Recruiters" label the hourly
Claude watch uses. The draft is labeled after it's saved, so if a run stops halfway, the next one sees the draft and
doesn't make another. A Gmail error on one email is logged and the run goes on.

The draft is a reply in the same thread, addressed only to the sender's address, with "Re: " plus their subject, plain
text, no Cc, Bcc or attachments. It's only saved: Alex reads it, edits it and sends it himself.

**To change the wording, edit `template.js`.** `{firstName}` becomes the first name from the sender's From header, or
"there" when there's no usable name (a bare address, or a team name like "Acme Recruiting"). The text now reads:

```
Hi Jane,

Thanks for reaching out. I'd like to hear more about the role. Could you share the pay range, whether it's remote or
in office, and the main tech stack? I'm also open to a quick call to talk through next steps.

Alex
```

A template can't tell whether a role fits, so it stays neutral and asks for the facts that decide it.

## What it posts to Discord

When a run finds direct or maybe mail, it sends one post to the webhook in the `DISCORD_WEBHOOK_URL` script property:

```
**Recruiter email**
From: jane@acme-staffing.com
Subject: Frontend role at a fintech
```

Maybe mail is headed "Maybe a recruiter email". When a draft was saved, the block ends with "Draft reply saved in
Gmail". A post holds only the sender address and subject, never the message body. Skipped mail isn't posted. If a run finds more than fit in one Discord message (2,000 characters, about a dozen
emails), the rest are counted in a last line and listed in the execution log.

- The script only posts to a `https://discord.com/api/webhooks/...` address, so a typo in the property can't send mail
  details anywhere else.
- Mentions are turned off and formatting characters in a subject are escaped, so a subject can't ping anyone or change
  how the post looks. Link previews are off.
- With no property set, a run logs that it skipped the ping and goes on.
- A failed post (Discord down or rate-limited) is logged with its HTTP status and not retried. The saved position moves
  on before the post, so the next run never sends the same mail twice. The log never shows the webhook URL.
- `logRecent()` never posts, labels or drafts.

## How it stays fast

A free Google account gets 90 minutes of trigger runtime a day. The script saves Gmail's history ID in Script Properties
(`lastHistoryId`) and asks Gmail only for messages added after it, so a quiet minute is one API call. If Gmail says the
saved ID is too old (it keeps them about a week, sometimes only hours), the script starts again from now and logs a
warning. A run checks at most 50 messages, and a second run skips while the first is still going.

In this step the trigger runs around the clock. The 8 AM to 9 PM window comes in a later step.

## Setup (Alex's steps)

Do these while signed in to Google as the job-search Gmail account, because the script reads the mailbox of the account
that owns it.

### Option A: paste into the editor (no tools needed)

1. Open [script.google.com](https://script.google.com/) and choose **New project**. Rename it "Recruiter alert".
2. Open **Project Settings** (the gear) and tick **Show "appsscript.json" manifest file in editor**.
3. Back in the **Editor**, replace the contents of `appsscript.json` with this folder's `appsscript.json`. This also turns
   on the Gmail API service, which shows up under **Services**.
4. Replace `Code.gs` with the contents of `main.js`, then add script files named `classify`, `discord`, `reply` and
   `template` (**+** → **Script**) and paste in the matching `.js` files.
5. Pick `logRecent` in the function menu and press **Run**. Google asks you to authorize the script. Because it's your
   own unpublished script, Google shows a "Google hasn't verified this app" screen first; continue past it with
   **Advanced** if you're happy with the permissions it lists: Gmail (worded broadly, because `gmail.modify` covers
   reading, changing and sending mail), managing the script's triggers, and connecting to an external service. The log at the bottom shows how the 20 newest
   inbox messages would be classified. `logRecent` changes nothing.
6. Run `installTrigger` once. From then on `checkInbox` runs every minute. Its output is under **Executions** (the list
   icon), one entry per run.

### Option B: push with clasp

1. Install [clasp](https://github.com/google/clasp) (`npm install -g @google/clasp`), turn on the Apps Script API at
   <https://script.google.com/home/usersettings>, and run `clasp login`.
2. Make an empty project as in Option A step 1, and copy its script ID from **Project Settings**.
3. In this folder: `cp .clasp.json.example .clasp.json`, paste the ID in, then `clasp push`. `.clasp.json` is
   gitignored. `.claspignore` limits the push to the manifest and the script files.
4. Do Option A steps 5 and 6 in the editor.

### Discord ping

If you set up the script before the Discord ping was added, start at step 3.

1. In your Discord server, open the channel's **Edit Channel** → **Integrations** → **Webhooks** → **New Webhook**, name
   it (for example "Recruiter alert") and choose **Copy Webhook URL**. Treat that URL like a password: anyone with it
   can post to the channel.
2. In the Apps Script editor, open **Project Settings** → **Script Properties** → **Add script property**. Name it
   `DISCORD_WEBHOOK_URL` and paste the URL as its value. Never put it in this repo.
3. Update the code: paste in the new `appsscript.json` and `main.js`, and add a script file named `discord` with the
   contents of `discord.js` (or run `clasp push`).
4. Run `testDiscord`. Because the script now asks to reach outside Google, Google asks you to authorize it again; the
   new permission is "Connect to an external service". A test message should then show up in the channel.
5. The 1-minute trigger keeps running and picks up the new code; you don't need to run `installTrigger` again.

### Labels and drafts

If the script is already running with the Discord ping:

1. Update the code: paste in the new `appsscript.json` and `main.js` and `discord.js`, and add script files named
   `reply` and `template` with the contents of `reply.js` and `template.js` (or run `clasp push`). Check that the
   editor's `appsscript.json` lists `gmail.modify` and no longer lists `gmail.metadata`.
2. Run `logRecent`. Google asks you to authorize the script again, now with the broader Gmail permission. The script
   uses only the reading, label and draft parts of it. Until you approve, each run fails with an
   authorization error, so do this soon after updating the code.
3. To test it end to end, email the job-search address from another account of yours. Within about a minute the
   thread should have the Recruiters and Important labels and a reply draft, and Discord should say the draft was
   saved. Delete that draft afterwards.
4. The 1-minute trigger keeps running; you don't need to run `installTrigger` again.

### Stopping or restarting

- `removeTrigger` stops the 1-minute check.
- `resetMarker` clears the saved position; the next run starts from now.
- To stop only the Discord pings, delete the `DISCORD_WEBHOOK_URL` script property.
- To stop labels and drafts, go back to step 1's `gmail.metadata` scope in `appsscript.json` and authorize again. The
  label and draft calls then fail and are logged, and the log and Discord ping carry on.

## Privacy

The log lines hold sender addresses and subjects. They stay in the Apps Script project in Alex's Google account and are
never copied into this repo or its CI. Drafts stay in his Gmail until he sends or deletes them. The Discord posts hold the same two fields for direct and maybe mail, and go only
to the webhook Alex sets. Tests use made-up addresses only.

## Tests

```bash
node --test apps-script/recruiter-alert/test/*.test.js
```

No packages are needed. `classify.test.js` covers the rules, `discord.test.js` the post's wording and limits,
`reply.test.js` the draft's name, subject, headers and voice, and `main.test.js` runs `main.js` against fake Gmail,
Properties, Lock, Script, UrlFetch and Utilities services. CI runs them all, and so does `scripts/check.sh`.

## Next steps

Each is a small PR of its own:

1. Tune the rules on what a few days of logs show.
2. The 8 AM to 9 PM window and a guard on the daily runtime.
3. Optional: Claude writes the draft through a Claude Code routine's API trigger, sent only the message ID.

`classifyHeaders()` only takes headers, so a Gmail push handler could reuse it later. Alex's hourly Claude routine
"Recruiter email watch" stays as the backup. It keeps its own record of the threads it handled rather than reading the
Recruiters label, so until its prompt checks the label or an existing draft, it may draft on a thread this script
already drafted.

The reasons for this approach are in the decision records:
[0001](../../docs/decisions/0001-recruiter-alert-apps-script.md) (the script) and
[0002](../../docs/decisions/0002-recruiter-labels-and-drafts.md) (labels and drafts).
