/**
 * Recruiter alert: log, label, draft and ping.
 *
 * Every minute, reads the inbox mail that arrived since the last run, classifies each message with
 * classifyHeaders() (classify.js) and writes one line per message to the execution log. A direct
 * recruiter email gets the "Recruiters" and Important labels on its thread and, unless the thread is
 * already handled, a template reply draft (template.js, reply.js). Direct and maybe mail is posted to
 * Discord (discord.js).
 *
 * The gmail.modify scope this needs could also send, archive or trash mail; this code never does. It
 * only reads, adds labels and saves drafts, and test/main.test.js fails if a send, trash or label
 * removal call appears.
 *
 * Functions to run from the Apps Script editor:
 *   installTrigger()  start the 1-minute check (replaces an existing one)
 *   removeTrigger()   stop it
 *   logRecent()       classify the 20 newest inbox messages, to judge the rules on mail already there
 *   resetMarker()     forget the saved position; the next run starts from "now" again
 *   testDiscord()     post a test message to the Discord webhook in Script Properties
 */

const MARKER_PROPERTY = 'lastHistoryId'; // Script Properties key: Gmail history id the next run reads after
const MAX_HISTORY_PAGES = 5; // 100 history records a page; a normal minute has 0-2 messages
const MAX_MESSAGES_PER_RUN = 50; // keeps one run well under its time budget after a backlog
const RECENT_COUNT = 20; // messages logRecent() reads
const SKIP_LABELS = ['SENT', 'DRAFT', 'SPAM', 'TRASH', 'CHAT'];
const HEADERS = [
  'From',
  'Reply-To',
  'Subject',
  'Precedence',
  'Auto-Submitted',
  'List-Id',
  'List-Unsubscribe',
  'Message-ID',
  'References',
];
const RECRUITERS_LABEL = 'Recruiters'; // the same label the hourly Claude watch uses
const SUBJECT_MAX = 80;

/** Trigger entry point. Exits after one Gmail call when nothing is new. */
function checkInbox() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(0)) return; // the previous run is still going; this minute's run isn't needed
  try {
    checkInbox_();
  } finally {
    lock.releaseLock();
  }
}

function checkInbox_() {
  const props = PropertiesService.getScriptProperties();
  const start = props.getProperty(MARKER_PROPERTY);
  if (!start) {
    setMarkerToNow_(props);
    console.log('First run: starting from now. Run logRecent() to see how mail already in the inbox would be classified.');
    return;
  }

  const startedAt = Date.now();
  const ids = [];
  let newest = start;
  let pageToken;
  let pages = 0;
  try {
    do {
      const res = Gmail.Users.History.list('me', {
        startHistoryId: start,
        historyTypes: ['messageAdded'],
        labelId: 'INBOX',
        maxResults: 100,
        pageToken: pageToken,
      });
      newest = res.historyId || newest;
      for (const record of res.history || []) {
        for (const added of record.messagesAdded || []) {
          const id = added.message && added.message.id;
          if (id && ids.indexOf(id) === -1) ids.push(id);
        }
      }
      pageToken = res.nextPageToken;
      pages += 1;
    } while (pageToken && pages < MAX_HISTORY_PAGES);
  } catch (err) {
    if (!isNotFound_(err)) throw err;
    // Gmail keeps history ids for about a week, sometimes only hours. Start over from now.
    setMarkerToNow_(props);
    console.warn('The saved position was too old for Gmail, so the check restarted from now. Mail since the last run was not checked; run logRecent() to see it.');
    return;
  }

  const alerts = [];
  if (ids.length) {
    const checked = ids.slice(0, MAX_MESSAGES_PER_RUN);
    for (const id of checked) {
      const result = logMessage_(id);
      if (!result) continue;
      if (result.verdict === 'direct') handleDirect_(result);
      alerts.push(result);
    }
    if (ids.length > checked.length || pageToken) {
      const total = pageToken ? `more than ${ids.length}` : String(ids.length);
      console.warn(`Backlog: ${total} new messages arrived, and only the first ${checked.length} were checked.`);
    }
    console.log(`Checked ${checked.length} new message(s) in ${Date.now() - startedAt} ms.`);
  }
  // Saved before the Discord post, so a slow or failed post never makes the next run send the same mail again.
  if (newest !== start) props.setProperty(MARKER_PROPERTY, String(newest));
  const content = buildDiscordContent(alerts);
  if (content) postToDiscord_(props, content);
}

/** Classify the newest inbox messages and log them. Posts nothing and leaves the saved position alone. */
function logRecent() {
  const res = Gmail.Users.Messages.list('me', { labelIds: ['INBOX'], maxResults: RECENT_COUNT });
  const messages = res.messages || [];
  for (const m of messages) logMessage_(m.id);
  console.log(`Logged the ${messages.length} newest inbox message(s).`);
}

/** Start the 1-minute check. Removes any earlier checkInbox trigger first, so there is only ever one. */
function installTrigger() {
  removeTrigger();
  ScriptApp.newTrigger('checkInbox').timeBased().everyMinutes(1).create();
  console.log('checkInbox now runs every minute.');
}

/** Stop the 1-minute check. */
function removeTrigger() {
  for (const t of ScriptApp.getProjectTriggers()) {
    if (t.getHandlerFunction() === 'checkInbox') ScriptApp.deleteTrigger(t);
  }
}

/** Forget the saved position. The next checkInbox run starts from now. */
function resetMarker() {
  PropertiesService.getScriptProperties().deleteProperty(MARKER_PROPERTY);
  console.log('Saved position cleared.');
}

/** Post a test message, to check the webhook after setting it. */
function testDiscord() {
  const props = PropertiesService.getScriptProperties();
  if (postToDiscord_(props, 'Recruiter alert test: Discord pings are working.')) console.log('Test message posted.');
}

/**
 * Fetch one message's headers and log its verdict. Returns {verdict, from, subject}, or null for a message
 * that was deleted since it arrived or is sent mail, a draft, spam or trash.
 */
function logMessage_(id) {
  let msg;
  try {
    msg = Gmail.Users.Messages.get('me', id, { format: 'metadata', metadataHeaders: HEADERS });
  } catch (err) {
    if (isNotFound_(err)) return null;
    throw err;
  }
  const labels = msg.labelIds || [];
  if (labels.some((l) => SKIP_LABELS.indexOf(l) !== -1)) return null;

  const headers = (msg.payload && msg.payload.headers) || [];
  const result = classifyHeaders(headers);
  const category = labels.filter((l) => l.indexOf('CATEGORY_') === 0).join(',') || 'no category';
  let subject = headerValue(headers, 'Subject').replace(/\s+/g, ' ').trim();
  if (subject.length > SUBJECT_MAX) subject = subject.slice(0, SUBJECT_MAX - 1) + '…';
  console.log(`[${result.verdict}] ${result.from || '(no sender)'} | ${subject} | ${result.reason} | ${category} | id ${id}`);
  return {
    id: id,
    threadId: msg.threadId,
    verdict: result.verdict,
    from: result.from,
    fromHeader: headerValue(headers, 'From'),
    subject: subject,
    fullSubject: headerValue(headers, 'Subject'),
    messageId: headerValue(headers, 'Message-ID'),
    references: headerValue(headers, 'References'),
    drafted: false,
  };
}

/**
 * Label a direct recruiter email's thread "Recruiters" + Important, and save a template reply draft unless the
 * thread already has one, already carries the label (the hourly watch or an earlier run handled it) or already
 * holds a message Alex sent. Keeps the thread in the inbox. A failure is logged and the run goes on.
 */
function handleDirect_(info) {
  try {
    const thread = Gmail.Users.Threads.get('me', info.threadId, { format: 'minimal' });
    const threadLabels = [];
    for (const m of thread.messages || []) for (const l of m.labelIds || []) threadLabels.push(l);
    const labelId = recruitersLabelId_();
    if (threadLabels.indexOf(labelId) !== -1) {
      console.log(`  id ${info.id}: thread already labeled ${RECRUITERS_LABEL}; no draft`);
      return;
    }
    let note;
    if (threadLabels.indexOf('DRAFT') !== -1) {
      note = 'thread already has a draft, so no new one';
    } else if (threadLabels.indexOf('SENT') !== -1) {
      note = 'you already wrote in this thread, so no draft';
    } else {
      createReplyDraft_(info);
      info.drafted = true;
      note = 'draft saved';
    }
    // Labeled after the draft, so a run that stops halfway is caught by the DRAFT check next time.
    Gmail.Users.Threads.modify({ addLabelIds: [labelId, 'IMPORTANT'] }, 'me', info.threadId);
    console.log(`  id ${info.id}: labeled ${RECRUITERS_LABEL} and Important; ${note}`);
  } catch (err) {
    console.warn(`  id ${info.id}: couldn't label or draft: ${String((err && err.message) || err).slice(0, 200)}`);
  }
}

/** The id of the "Recruiters" label, made if it doesn't exist yet. */
function recruitersLabelId_() {
  const res = Gmail.Users.Labels.list('me');
  for (const label of res.labels || []) {
    if (label.name === RECRUITERS_LABEL) return label.id;
  }
  const made = Gmail.Users.Labels.create(
    { name: RECRUITERS_LABEL, labelListVisibility: 'labelShow', messageListVisibility: 'show' },
    'me',
  );
  console.log(`Made the ${RECRUITERS_LABEL} label.`);
  return made.id;
}

/** Save the template reply as a draft in the same thread, to the sender's address only. Never sends it. */
function createReplyDraft_(info) {
  const raw = buildReplyRaw(
    {
      to: info.from,
      subject: info.fullSubject,
      messageId: info.messageId,
      references: info.references,
      body: draftBody(DRAFT_TEMPLATE, info.fromHeader),
    },
    (text) => Utilities.base64Encode(text, Utilities.Charset.UTF_8),
  );
  Gmail.Users.Drafts.create(
    { message: { raw: Utilities.base64EncodeWebSafe(raw, Utilities.Charset.UTF_8), threadId: info.threadId } },
    'me',
  );
}

/**
 * Post one message to the Discord webhook. Never throws and never retries: a failure is logged (HTTP status
 * only, never the URL, which works like a password) and the run goes on. Returns true when Discord accepted it.
 */
function postToDiscord_(props, content) {
  const url = (props.getProperty(WEBHOOK_PROPERTY) || '').trim();
  if (!url) {
    console.log(`No Discord ping: the ${WEBHOOK_PROPERTY} script property isn't set.`);
    return false;
  }
  if (!isWebhookUrl(url)) {
    console.warn(`No Discord ping: ${WEBHOOK_PROPERTY} isn't a Discord webhook URL.`);
    return false;
  }
  try {
    const res = UrlFetchApp.fetch(url, {
      method: 'post',
      contentType: 'application/json',
      payload: JSON.stringify({ content: content, allowed_mentions: { parse: [] }, flags: DISCORD_SUPPRESS_EMBEDS }),
      muteHttpExceptions: true,
    });
    const code = res.getResponseCode();
    if (code >= 200 && code < 300) return true;
    console.warn(`Discord ping failed with HTTP ${code}. It won't be retried; the mail is in the log above.`);
  } catch (err) {
    console.warn(`Discord ping failed: ${String((err && err.message) || err).replace(url, '<webhook>')}`);
  }
  return false;
}

function setMarkerToNow_(props) {
  props.setProperty(MARKER_PROPERTY, String(Gmail.Users.getProfile('me').historyId));
}

function isNotFound_(err) {
  return /not found|notFound|\b404\b/i.test(String((err && err.message) || err));
}
