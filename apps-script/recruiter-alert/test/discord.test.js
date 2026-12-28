// Run: node --test apps-script/recruiter-alert/test/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const { isWebhookUrl, escapeDiscord, formatAlert, buildDiscordContent } = require('../discord.js');

test('only Discord webhook URLs are accepted', () => {
  assert.ok(isWebhookUrl('https://discord.com/api/webhooks/123/abc_DEF-9'));
  assert.ok(isWebhookUrl('https://discordapp.com/api/webhooks/123/abc'));
  assert.ok(isWebhookUrl('  https://ptb.discord.com/api/webhooks/123/abc  '));
  assert.ok(!isWebhookUrl('http://discord.com/api/webhooks/123/abc'));
  assert.ok(!isWebhookUrl('https://discord.com.evil.example/api/webhooks/123/abc'));
  assert.ok(!isWebhookUrl('https://example.com/api/webhooks/123/abc'));
  assert.ok(!isWebhookUrl('https://discord.com/api/webhooks/123/abc?x=1'));
  assert.ok(!isWebhookUrl(''));
  assert.ok(!isWebhookUrl(null));
});

test('formatting characters in a subject are escaped', () => {
  assert.equal(escapeDiscord('**Hi** _there_ `x` [link](u) > q | ~s~'), '\\*\\*Hi\\*\\* \\_there\\_ \\`x\\` \\[link\\](u) \\> q \\| \\~s\\~');
});

test('a direct and a maybe alert are worded differently', () => {
  assert.equal(
    formatAlert({ verdict: 'direct', from: 'jane@acme.com', subject: 'Frontend role' }),
    '**Recruiter email**\nFrom: jane@acme.com\nSubject: Frontend role',
  );
  assert.match(formatAlert({ verdict: 'maybe', from: 'x@lever.co', subject: '' }), /^\*\*Maybe a recruiter email\*\*.*\(no subject\)$/s);
});

test('skipped mail is left out, and nothing at all gives an empty post', () => {
  assert.equal(buildDiscordContent([{ verdict: 'skip', from: 'a@linkedin.com', subject: 's' }]), '');
  assert.equal(buildDiscordContent([]), '');
  const content = buildDiscordContent([
    { verdict: 'skip', from: 'a@linkedin.com', subject: 's' },
    { verdict: 'direct', from: 'jane@acme.com', subject: 'Hi' },
  ]);
  assert.equal(content, '**Recruiter email**\nFrom: jane@acme.com\nSubject: Hi');
});

test('a long batch stays under Discord limit and counts what did not fit', () => {
  const alerts = Array.from({ length: 50 }, (_, i) => ({
    verdict: 'direct',
    from: `person${i}@acme-recruiting-partners.com`,
    subject: 'S'.repeat(80),
  }));
  const content = buildDiscordContent(alerts);
  assert.ok(content.length <= 2000, String(content.length));
  const shown = (content.match(/\*\*Recruiter email\*\*/g) || []).length;
  assert.ok(shown > 5 && shown < 50);
  assert.match(content, new RegExp(`…and ${50 - shown} more\\. See the script's execution log\\.$`));
});
