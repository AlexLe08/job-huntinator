// Run: node --test apps-script/recruiter-alert/test/*.test.js
// Names and addresses are made up.
const test = require('node:test');
const assert = require('node:assert/strict');
const { firstNameFrom, replySubject, draftBody, buildReplyRaw } = require('../reply.js');
const { DRAFT_TEMPLATE } = require('../template.js');

const b64 = (s) => Buffer.from(s, 'utf8').toString('base64');

test('first names come from the From display name', () => {
  assert.equal(firstNameFrom('"Jane Doe" <jane@acme.com>'), 'Jane');
  assert.equal(firstNameFrom('Jane Doe <jane@acme.com>'), 'Jane');
  assert.equal(firstNameFrom('"Doe, Jane" <jane@acme.com>'), 'Jane');
  assert.equal(firstNameFrom('JANE DOE <jane@acme.com>'), 'Jane');
  assert.equal(firstNameFrom('José Álvarez <jose@acme.com>'), 'José');
  assert.equal(firstNameFrom("Mary-Kate O'Neil <mk@acme.com>"), 'Mary-Kate');
});

test('no usable name gives "there"', () => {
  assert.equal(firstNameFrom('jane@acme.com'), 'there');
  assert.equal(firstNameFrom('<jane@acme.com>'), 'there');
  assert.equal(firstNameFrom('Acme Recruiting <jobs@acme.com>'), 'there');
  assert.equal(firstNameFrom('J. Smith <js@acme.com>'), 'there');
  assert.equal(firstNameFrom('Recruiting Team <jobs@acme.com>'), 'there');
  assert.equal(firstNameFrom('The Talent Team <jobs@acme.com>'), 'there');
  assert.equal(firstNameFrom('J <j@acme.com>'), 'there');
  assert.equal(firstNameFrom('123 Corp <x@acme.com>'), 'there');
  assert.equal(firstNameFrom(''), 'there');
});

test('reply subjects', () => {
  assert.equal(replySubject('Frontend role'), 'Re: Frontend role');
  assert.equal(replySubject('RE: Frontend role'), 'RE: Frontend role');
  assert.equal(replySubject(''), 'Re: your message');
});

test('the template follows Alex\'s draft voice', () => {
  const body = draftBody(DRAFT_TEMPLATE, 'Jane Doe <jane@acme.com>');
  const lines = body.split('\n');
  assert.equal(lines[0], 'Hi Jane,');
  assert.equal(lines[lines.length - 1], 'Alex');
  const middle = lines.slice(1, -1).join(' ');
  const sentences = middle.split(/[.?!](\s|$)/).filter((x) => x && x.trim()).length;
  assert.ok(sentences >= 2 && sentences <= 5, String(sentences));
  assert.doesNotMatch(body, /[—–]| - /);
  assert.ok((body.match(/!/g) || []).length <= 1);
  assert.doesNotMatch(body, /happy to|I hope this finds you well|just wanted to/i);
  assert.doesNotMatch(body, /\{firstName\}/);
});

test('the raw reply threads on the original and has only To and Subject', () => {
  const raw = buildReplyRaw(
    { to: 'jane@acme.com', subject: 'Frontend role', messageId: '<m2@acme.com>', references: '<m1@acme.com>', body: 'Hi\nAlex' },
    b64,
  );
  assert.equal(
    raw,
    [
      'To: jane@acme.com',
      'Subject: Re: Frontend role',
      'In-Reply-To: <m2@acme.com>',
      'References: <m1@acme.com> <m2@acme.com>',
      'MIME-Version: 1.0',
      'Content-Type: text/plain; charset=UTF-8',
      'Content-Transfer-Encoding: 8bit',
      '',
      'Hi',
      'Alex',
      '',
    ].join('\r\n'),
  );
});

test('a non-ASCII subject is encoded, and line breaks in headers are flattened', () => {
  const raw = buildReplyRaw(
    { to: 'jane@acme.com\r\nBcc: evil@example.com', subject: 'Rôle\r\nBcc: x@example.com', messageId: '', references: '', body: 'x' },
    b64,
  );
  const headers = raw.split('\r\n\r\n')[0].split('\r\n');
  assert.ok(headers.every((h) => !/^Bcc:/i.test(h)), headers.join(' | '));
  const subject = headers.find((h) => h.startsWith('Subject: '));
  assert.match(subject, /^Subject: =\?UTF-8\?B\?.+\?=$/);
  assert.equal(Buffer.from(subject.slice(19, -2), 'base64').toString('utf8'), 'Re: Rôle Bcc: x@example.com');
  assert.ok(!headers.some((h) => h.startsWith('In-Reply-To')));
});
