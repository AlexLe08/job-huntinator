// Run: node --test apps-script/recruiter-alert/test/*.test.js
// Addresses are made up; no real mail is stored in this repo.
const test = require('node:test');
const assert = require('node:assert/strict');
const { classifyHeaders, extractAddress } = require('../classify.js');

const h = (fields) => Object.entries(fields).map(([name, value]) => ({ name, value }));

const cases = [
  // [description, headers, verdict, reason fragment]
  ['person at a company', { From: 'Jane Doe <jane.doe@acme-staffing.com>' }, 'direct', "person's address"],
  ['bare address', { From: 'jane@acme.com' }, 'direct', "person's address"],
  [
    'unsubscribe header alone stays direct',
    { From: 'Sam <sam@talentco.com>', 'List-Unsubscribe': '<mailto:u@talentco.com>' },
    'direct',
    'unsubscribe header',
  ],
  ['LinkedIn InMail notification', { From: 'LinkedIn <messages-noreply@linkedin.com>' }, 'skip', 'linkedin.com'],
  ['LinkedIn job alert subdomain', { From: 'LinkedIn Job Alerts <jobalerts-noreply@e.linkedin.com>' }, 'skip', 'linkedin.com'],
  ['Indeed job match', { From: 'Indeed <donotreply@match.indeed.com>' }, 'skip', 'indeed.com'],
  ['look-alike domain is not a job board', { From: 'pat@notlinkedin.com' }, 'direct', "person's address"],
  ['Greenhouse no-reply is maybe', { From: 'Acme <no-reply@us.greenhouse-mail.io>' }, 'maybe', 'greenhouse-mail.io'],
  [
    'Lever with a recruiter Reply-To',
    { From: 'Acme Recruiting <no-reply@hire.lever.co>', 'Reply-To': 'Kim <kim@acme.com>' },
    'maybe',
    'replies go to acme.com',
  ],
  ['Ashby, even with bulk headers', { From: 'jobs@ashbyhq.com', Precedence: 'bulk' }, 'maybe', 'ashbyhq.com'],
  ['no-reply sender', { From: 'Acme <noreply@acme.com>' }, 'skip', 'no-reply'],
  ['do-not-reply sender', { From: 'do-not-reply@acme.com' }, 'skip', 'no-reply'],
  ['notifications sender', { From: 'notifications@github.com' }, 'skip', 'no-reply'],
  ['Precedence bulk', { From: 'hello@acme.com', Precedence: 'Bulk' }, 'skip', 'Precedence: bulk'],
  ['Precedence list', { From: 'hello@acme.com', Precedence: 'list' }, 'skip', 'Precedence: list'],
  ['Auto-Submitted auto-replied', { From: 'jane@acme.com', 'Auto-Submitted': 'auto-replied' }, 'skip', 'Auto-Submitted'],
  ['Auto-Submitted no is a person', { From: 'jane@acme.com', 'Auto-Submitted': 'no' }, 'direct', "person's address"],
  ['mailing list', { From: 'hello@acme.com', 'List-Id': '<news.acme.com>' }, 'skip', 'List-Id'],
  ['header names in any case', { from: 'hello@acme.com', 'list-id': '<x.acme.com>' }, 'skip', 'List-Id'],
  ['no From header', {}, 'skip', 'no sender'],
];

for (const [name, fields, verdict, reason] of cases) {
  test(name, () => {
    const result = classifyHeaders(h(fields));
    assert.equal(result.verdict, verdict, result.reason);
    assert.match(result.reason, new RegExp(reason.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  });
}

test('extractAddress handles display names and case', () => {
  assert.equal(extractAddress('"Doe, Jane" <Jane.Doe@Acme.com>'), 'jane.doe@acme.com');
  assert.equal(extractAddress('jane@acme.com'), 'jane@acme.com');
  assert.equal(extractAddress('Undisclosed recipients'), '');
});
