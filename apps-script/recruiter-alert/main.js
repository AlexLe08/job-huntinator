/**
 * Recruiter alert: log and ping.
 *
 * Every minute, reads the inbox mail that arrived since the last run, classifies each message with
 * classifyHeaders() (classify.js), writes one line per message to the execution log, and posts the
 * direct and maybe ones to Discord (discord.js). It changes nothing in Gmail: the manifest asks only
 * for the gmail.metadata scope, which can read headers and labels but can't read bodies, add labels,
 * make drafts or send mail.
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
const HEADERS = ['From', 'Reply-To', 'Subject', 'Precedence', 'Auto-Submitted', 'List-Id', 'List-Unsubscribe'];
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
      if (result) alerts.push(result);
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
  return { verdict: result.verdict, from: result.from, subject: subject };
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
