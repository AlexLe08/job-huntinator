/**
 * Recruiter alert: decide whether a new email looks like a direct recruiter email.
 *
 * Pure functions only: no Gmail, no network, no logging. main.js feeds them the headers of each new
 * message, and a later Gmail push handler can reuse them unchanged. Node's test runner loads this file
 * too (test/classify.test.js), which is why it ends with a guarded module.exports.
 *
 * Verdicts:
 *   direct  a person's address with no bulk-mail headers (most likely a recruiter writing to Alex)
 *   maybe   sent through an applicant tracking system; recruiters write from these, but so do auto-replies
 *   skip    job boards, LinkedIn, no-reply senders and bulk or automated mail
 */

// Job boards and their alert or notification mail. LinkedIn InMail notifications also come from
// linkedin.com (messages-noreply@linkedin.com), so they are skipped here, not treated as direct email.
const JOB_BOARD_DOMAINS = [
  'linkedin.com',
  'indeed.com',
  'glassdoor.com',
  'ziprecruiter.com',
  'dice.com',
  'monster.com',
  'wellfound.com',
  'builtin.com',
  'hired.com',
  'simplyhired.com',
  'careerbuilder.com',
  'joinhandshake.com',
  'otta.com',
  'welcometothejungle.com',
  'themuse.com',
  'remotive.com',
  'weworkremotely.com',
  'himalayas.app',
  'remoteok.com',
  'adzuna.com',
];

// Applicant tracking systems. Recruiters sometimes write from these with their own Reply-To,
// but the same domains send application receipts and status updates.
const ATS_DOMAINS = [
  'greenhouse.io',
  'greenhouse-mail.io',
  'lever.co',
  'ashbyhq.com',
  'myworkday.com',
  'smartrecruiters.com',
  'icims.com',
  'jobvite.com',
  'workablemail.com',
  'workable.com',
  'bamboohr.com',
  'recruitee.com',
];

// Local parts (before the @) that a person doesn't write from.
const AUTOMATED_LOCAL_PART =
  /(^|[._+-])(no[._-]?reply|do[._-]?not[._-]?reply|notifications?|notify|alerts?|mailer[._-]?daemon|postmaster|bounces?|newsletters?|digest)([._+-]|$)/i;

/** First email address in a header value like `"Jane Doe" <jane@acme.com>`, lowercased, or ''. */
function extractAddress(value) {
  if (!value) return '';
  const angle = /<([^<>\s]+@[^<>\s]+)>/.exec(value);
  if (angle) return angle[1].toLowerCase();
  const bare = /([^\s<>"',;:]+@[^\s<>"',;:]+)/.exec(value);
  return bare ? bare[1].toLowerCase() : '';
}

/** Domain part of an address, without a trailing dot. */
function domainOf(address) {
  const at = address.lastIndexOf('@');
  return at === -1 ? '' : address.slice(at + 1).replace(/\.$/, '');
}

/** The entry of `domains` that `domain` equals or is a subdomain of, or ''. */
function matchDomain(domain, domains) {
  for (const d of domains) {
    if (domain === d || domain.endsWith('.' + d)) return d;
  }
  return '';
}

/**
 * Header lookup that ignores case. Gmail returns headers as [{name, value}], and names vary in case.
 * Returns the first value or ''.
 */
function headerValue(headers, name) {
  const want = name.toLowerCase();
  for (const h of headers || []) {
    if (h && h.name && h.name.toLowerCase() === want) return h.value || '';
  }
  return '';
}

/**
 * Classify one message from its headers.
 * @param {Array<{name: string, value: string}>} headers  the message's headers (payload.headers)
 * @return {{verdict: 'direct'|'maybe'|'skip', reason: string, from: string}}
 */
function classifyHeaders(headers) {
  const from = extractAddress(headerValue(headers, 'From'));
  if (!from) return { verdict: 'skip', reason: 'no sender address', from };

  const domain = domainOf(from);
  const board = matchDomain(domain, JOB_BOARD_DOMAINS);
  if (board) return { verdict: 'skip', reason: `job board (${board})`, from };

  // Checked before the no-reply rule: a recruiter writing from an ATS often shows up as no-reply@<ats>.
  const ats = matchDomain(domain, ATS_DOMAINS);
  if (ats) {
    const replyTo = extractAddress(headerValue(headers, 'Reply-To'));
    const via = replyTo && !matchDomain(domainOf(replyTo), ATS_DOMAINS) ? `, replies go to ${domainOf(replyTo)}` : '';
    return { verdict: 'maybe', reason: `applicant tracking system (${ats})${via}`, from };
  }

  const localPart = from.slice(0, from.lastIndexOf('@'));
  if (AUTOMATED_LOCAL_PART.test(localPart)) return { verdict: 'skip', reason: 'no-reply or notification sender', from };

  const precedence = headerValue(headers, 'Precedence').trim().toLowerCase();
  if (precedence === 'bulk' || precedence === 'list' || precedence === 'junk') {
    return { verdict: 'skip', reason: `Precedence: ${precedence}`, from };
  }

  const autoSubmitted = headerValue(headers, 'Auto-Submitted').trim().toLowerCase();
  if (autoSubmitted && autoSubmitted !== 'no') {
    return { verdict: 'skip', reason: `Auto-Submitted: ${autoSubmitted}`, from };
  }

  if (headerValue(headers, 'List-Id')) return { verdict: 'skip', reason: 'mailing list (List-Id)', from };

  // An unsubscribe header alone doesn't rule mail out: recruiting outreach tools add one too.
  const unsubscribe = headerValue(headers, 'List-Unsubscribe') ? ', has an unsubscribe header' : '';
  return { verdict: 'direct', reason: `person's address, no bulk headers${unsubscribe}`, from };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { classifyHeaders, extractAddress, domainOf, matchDomain, headerValue };
}
