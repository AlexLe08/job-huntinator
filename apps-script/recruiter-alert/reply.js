/**
 * Recruiter alert: build the reply draft. Pure functions only, so Node's tests can load this file too.
 *
 * Gmail keeps a draft in the original thread when the draft names the thread, sets In-Reply-To and References to
 * the original Message-ID, and keeps the subject ("Re: " plus the original is fine).
 */

// Words that show a From name belongs to a team or a tool, not a person.
const NOT_A_FIRST_NAME = /^(the|team|recruiting|recruitment|recruiter|recruiters|careers?|talent|hiring|hr|jobs?|info|hello|support|no|noreply|admin|people)$/i;

/** Strip line breaks so a header value from someone else's mail can't add headers of its own. */
function oneLine(value) {
  return String(value || '')
    .replace(/[\r\n]+/g, ' ')
    .trim();
}

/**
 * The sender's first name from a From header, or 'there'.
 * `"Jane Doe" <jane@acme.com>` gives Jane, `Doe, Jane <…>` gives Jane, and a bare address or a team name such as
 * "Acme Recruiting" gives there.
 */
function firstNameFrom(fromHeader) {
  const value = oneLine(fromHeader);
  const lt = value.indexOf('<');
  let display = (lt === -1 ? '' : value.slice(0, lt)).replace(/["']/g, '').trim();
  if (display.indexOf(',') !== -1) display = display.split(',')[1].trim(); // "Doe, Jane"
  const words = display.split(/\s+/).filter(Boolean);
  const first = words[0] || '';
  if (!/^\p{L}[\p{L}.'-]*$/u.test(first) || first.length < 2) return 'there';
  if (words.some((w) => NOT_A_FIRST_NAME.test(w))) return 'there'; // "Acme Recruiting", "Talent Team"
  if (first.indexOf('.') !== -1) return 'there'; // initials or a domain-like name
  if (first === first.toUpperCase()) return first.charAt(0) + first.slice(1).toLowerCase(); // JANE -> Jane
  return first;
}

/** "Re: " plus the original subject, unless it already starts with Re:. */
function replySubject(subject) {
  const s = oneLine(subject);
  if (!s) return 'Re: your message';
  return /^re:/i.test(s) ? s : `Re: ${s}`;
}

/** The draft's body from the template in template.js. */
function draftBody(template, fromHeader) {
  return template.split('{firstName}').join(firstNameFrom(fromHeader));
}

/**
 * The reply as an RFC 2822 message, ready for base64url encoding.
 * @param {{to: string, subject: string, messageId: string, references: string, body: string}} reply
 * @param {function(string): string} base64  UTF-8 base64 encoder, used only for a subject that isn't plain ASCII
 */
function buildReplyRaw(reply, base64) {
  const subject = replySubject(reply.subject);
  const encodedSubject = /^[\x20-\x7e]*$/.test(subject) ? subject : `=?UTF-8?B?${base64(subject)}?=`;
  const messageId = oneLine(reply.messageId);
  const references = oneLine(reply.references);
  const lines = [`To: ${oneLine(reply.to)}`, `Subject: ${encodedSubject}`];
  if (messageId) {
    lines.push(`In-Reply-To: ${messageId}`);
    lines.push(`References: ${references ? `${references} ${messageId}` : messageId}`);
  }
  lines.push('MIME-Version: 1.0', 'Content-Type: text/plain; charset=UTF-8', 'Content-Transfer-Encoding: 8bit', '');
  return lines.join('\r\n') + '\r\n' + String(reply.body).replace(/\r?\n/g, '\r\n') + '\r\n';
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { firstNameFrom, replySubject, draftBody, buildReplyRaw, oneLine };
}
