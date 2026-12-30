/**
 * Recruiter alert: Discord ping for direct and maybe mail.
 *
 * The webhook URL lives in Script Properties (DISCORD_WEBHOOK_URL), never in the repo. A ping holds only the
 * verdict, sender address and subject. One run sends at most one post, and a failed post is logged, not retried,
 * so a Discord outage can't stall the 1-minute check or send old mail twice.
 */

const WEBHOOK_PROPERTY = 'DISCORD_WEBHOOK_URL';
const DISCORD_CONTENT_LIMIT = 2000; // Discord's limit for a message's content
const DISCORD_SUPPRESS_EMBEDS = 4; // message flag: no link previews
const WEBHOOK_URL_PATTERN = /^https:\/\/(?:(?:canary|ptb)\.)?discord(?:app)?\.com\/api\/webhooks\/\d+\/[\w-]+$/;
const ALERT_VERDICTS = ['direct', 'maybe'];

/** True for a Discord webhook URL, so a typo can't send mail details somewhere else. */
function isWebhookUrl(url) {
  return WEBHOOK_URL_PATTERN.test(String(url || '').trim());
}

/** Backslash-escape the characters Discord reads as formatting, so a subject can't change how the ping looks. */
function escapeDiscord(text) {
  return String(text || '').replace(/([\\*_~`|>[\]])/g, '\\$1');
}

/** One ping block for one message: {verdict, from, subject, drafted}. */
function formatAlert(alert) {
  const heading = alert.verdict === 'direct' ? 'Recruiter email' : 'Maybe a recruiter email';
  const draft = alert.drafted ? '\nDraft reply saved in Gmail' : '';
  return `**${heading}**\nFrom: ${escapeDiscord(alert.from || '(no sender)')}\nSubject: ${escapeDiscord(alert.subject || '(no subject)')}${draft}`;
}

/**
 * The content of the one post for this run, or '' when nothing should be posted.
 * Alerts that don't fit under Discord's limit are counted in a last line instead.
 */
function buildDiscordContent(alerts) {
  const blocks = (alerts || []).filter((a) => ALERT_VERDICTS.indexOf(a.verdict) !== -1).map(formatAlert);
  if (!blocks.length) return '';
  const room = DISCORD_CONTENT_LIMIT - 60; // keeps space for the "more" line
  let content = '';
  let used = 0;
  for (const block of blocks) {
    const next = content ? `${content}\n\n${block}` : block;
    if (next.length > room) break;
    content = next;
    used += 1;
  }
  if (used < blocks.length) content += `\n\n…and ${blocks.length - used} more. See the script's execution log.`;
  return content;
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { isWebhookUrl, escapeDiscord, formatAlert, buildDiscordContent, DISCORD_SUPPRESS_EMBEDS };
}
