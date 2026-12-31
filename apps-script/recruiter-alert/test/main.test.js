// Runs main.js against fake Gmail, Properties, Lock, Script, UrlFetch and Utilities services, the way Apps Script would.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.join(__dirname, '..');
const source = ['classify.js', 'discord.js', 'template.js', 'reply.js', 'main.js'].map((f) => fs.readFileSync(path.join(root, f), 'utf8')).join('\n');

function notFound() {
  return new Error('API call to gmail.users.history.list failed with error: Requested entity was not found.');
}

const WEBHOOK = 'https://discord.com/api/webhooks/123456/abc-DEF_789';

function load({
  props = {},
  history = {},
  messages = {},
  historyThrows = false,
  fetchReply = 204,
  threads = {},
  labels = [{ id: 'Label_9', name: 'Recruiters' }],
  draftThrows = false,
} = {}) {
  const store = { ...props };
  const calls = [];
  const logs = [];
  const triggers = [];
  const posts = [];
  const drafts = [];
  const modified = [];
  const madeLabels = [];
  const Gmail = {
    Users: {
      getProfile: () => ({ historyId: '900' }),
      History: {
        list: (user, opts) => {
          calls.push(['history', opts.startHistoryId, opts.pageToken]);
          if (historyThrows) throw notFound();
          const page = history[opts.pageToken || ''];
          // Like Gmail, nothing comes back once the saved position has caught up.
          if (!page || Number(opts.startHistoryId) >= Number(page.historyId)) return { historyId: opts.startHistoryId };
          return page;
        },
      },
      Threads: {
        get: (user, id, opts) => {
          calls.push(['thread', id, opts.format]);
          return threads[id] || { messages: [{ labelIds: ['INBOX'] }] };
        },
        modify: (resource, user, id) => {
          modified.push({ id, resource });
          return {};
        },
      },
      Labels: {
        list: () => ({ labels: labels.slice() }),
        create: (resource) => {
          const label = { id: 'Label_new', name: resource.name };
          madeLabels.push(resource);
          labels.push(label);
          return label;
        },
      },
      Drafts: {
        create: (resource, user) => {
          if (draftThrows) throw new Error('Rate limit exceeded');
          drafts.push({ resource, user });
          return { id: 'r1' };
        },
      },
      Messages: {
        get: (user, id, opts) => {
          calls.push(['get', id, opts.format]);
          if (!messages[id]) throw new Error('Requested entity was not found.');
          return messages[id];
        },
        list: () => ({ messages: Object.keys(messages).map((id) => ({ id })) }),
      },
    },
  };
  const context = {
    console: { log: (m) => logs.push(m), warn: (m) => logs.push('WARN ' + m) },
    Gmail,
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty: (k) => (k in store ? store[k] : null),
        setProperty: (k, v) => {
          store[k] = v;
        },
        deleteProperty: (k) => {
          delete store[k];
        },
      }),
    },
    UrlFetchApp: {
      fetch: (url, opts) => {
        posts.push({ url, opts, body: JSON.parse(opts.payload), markerAtPost: store.lastHistoryId });
        if (fetchReply instanceof Error) throw fetchReply;
        return { getResponseCode: () => fetchReply };
      },
    },
    Utilities: {
      Charset: { UTF_8: 'utf8' },
      base64Encode: (text) => Buffer.from(text, 'utf8').toString('base64'),
      base64EncodeWebSafe: (text) => Buffer.from(text, 'utf8').toString('base64url'),
    },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    ScriptApp: {
      getProjectTriggers: () => triggers.slice(),
      deleteTrigger: (t) => triggers.splice(triggers.indexOf(t), 1),
      newTrigger: (fn) => ({
        timeBased: () => ({
          everyMinutes: (n) => ({ create: () => triggers.push({ fn, n, getHandlerFunction: () => fn }) }),
        }),
      }),
    },
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  return { context, store, calls, logs, triggers, posts, drafts, modified, madeLabels };
}

const msg = (from, labelIds = ['INBOX', 'CATEGORY_UPDATES'], threadId = 't-' + from.length) => ({
  labelIds,
  threadId,
  payload: {
    headers: [
      { name: 'From', value: from },
      { name: 'Subject', value: 'Hello' },
      { name: 'Message-ID', value: '<m1@acme.com>' },
    ],
  },
});

test('first run saves the current position and reads no mail', () => {
  const { context, store, calls } = load();
  context.checkInbox();
  assert.equal(store.lastHistoryId, '900');
  assert.deepEqual(calls, []);
});

test('a quiet minute makes one Gmail call and logs nothing', () => {
  const { context, store, calls, logs } = load({ props: { lastHistoryId: '100' } });
  context.checkInbox();
  assert.deepEqual(calls, [['history', '100', undefined]]);
  assert.deepEqual(logs, []);
  assert.equal(store.lastHistoryId, '100');
});

test('new mail is classified, logged and the position moves on', () => {
  const { context, store, calls, logs } = load({
    props: { lastHistoryId: '100' },
    history: {
      '': {
        historyId: '120',
        nextPageToken: 'p2',
        history: [{ messagesAdded: [{ message: { id: 'a' } }, { message: { id: 'b' } }] }],
      },
      p2: { historyId: '125', history: [{ messagesAdded: [{ message: { id: 'a' } }, { message: { id: 'c' } }] }] },
    },
    messages: {
      a: msg('Jane <jane@acme.com>'),
      b: msg('LinkedIn <messages-noreply@linkedin.com>', ['INBOX', 'CATEGORY_SOCIAL']),
      c: msg('me@example.com', ['INBOX', 'SENT']),
    },
  });
  context.checkInbox();
  assert.equal(store.lastHistoryId, '125');
  assert.deepEqual(
    calls.filter((c) => c[0] === 'get').map((c) => c[1]),
    ['a', 'b', 'c'],
  );
  assert.ok(calls.filter((c) => c[0] === 'get').every((c) => c[2] === 'metadata'));
  const lines = logs.filter((l) => l.startsWith('['));
  assert.equal(lines.length, 2); // the SENT message is not logged
  assert.match(lines[0], /^\[direct\] jane@acme\.com \| Hello \| .* \| CATEGORY_UPDATES \| id a$/);
  assert.match(lines[1], /^\[skip\] messages-noreply@linkedin\.com /);
});

test('an expired position restarts from now instead of failing', () => {
  const { context, store, logs } = load({ props: { lastHistoryId: '1' }, historyThrows: true });
  context.checkInbox();
  assert.equal(store.lastHistoryId, '900');
  assert.ok(logs.some((l) => l.startsWith('WARN') && /too old/.test(l)));
});

test('a message deleted before it was read is skipped', () => {
  const { context, store, logs } = load({
    props: { lastHistoryId: '100' },
    history: { '': { historyId: '101', history: [{ messagesAdded: [{ message: { id: 'gone' } }] }] } },
  });
  context.checkInbox();
  assert.equal(store.lastHistoryId, '101');
  assert.equal(logs.filter((l) => l.startsWith('[')).length, 0);
});

test('logRecent logs without moving the position', () => {
  const { context, store, logs } = load({ props: { lastHistoryId: '100' }, messages: { a: msg('jane@acme.com') } });
  context.logRecent();
  assert.equal(store.lastHistoryId, '100');
  assert.match(logs[0], /^\[direct\] jane@acme\.com/);
});

test('installTrigger keeps exactly one 1-minute trigger', () => {
  const { context, triggers } = load();
  context.installTrigger();
  context.installTrigger();
  assert.equal(triggers.length, 1);
  assert.equal(triggers[0].fn, 'checkInbox');
  assert.equal(triggers[0].n, 1);
  context.removeTrigger();
  assert.equal(triggers.length, 0);
});

const newMail = (extra = {}) => ({
  props: { lastHistoryId: '100', DISCORD_WEBHOOK_URL: WEBHOOK, ...(extra.props || {}) },
  history: {
    '': {
      historyId: '110',
      history: [{ messagesAdded: ['a', 'b', 'c'].map((id) => ({ message: { id } })) }],
    },
  },
  messages: {
    a: msg('Jane <jane@acme.com>'),
    b: msg('Acme <no-reply@us.greenhouse-mail.io>'),
    c: msg('LinkedIn <messages-noreply@linkedin.com>', ['INBOX', 'CATEGORY_SOCIAL']),
  },
  fetchReply: extra.fetchReply,
});

test('direct and maybe mail go to Discord in one post, after the position is saved', () => {
  const { context, posts } = load(newMail());
  context.checkInbox();
  assert.equal(posts.length, 1);
  const { url, opts, body, markerAtPost } = posts[0];
  assert.equal(url, WEBHOOK);
  assert.equal(opts.method, 'post');
  assert.equal(opts.muteHttpExceptions, true);
  assert.equal(markerAtPost, '110');
  assert.deepEqual(body.allowed_mentions, { parse: [] });
  assert.match(body.content, /\*\*Recruiter email\*\*\nFrom: jane@acme\.com\nSubject: Hello/);
  assert.match(body.content, /Maybe a recruiter email/);
  assert.doesNotMatch(body.content, /linkedin/);
});

test('a quiet minute posts nothing', () => {
  const { context, posts } = load({ props: { lastHistoryId: '100', DISCORD_WEBHOOK_URL: WEBHOOK } });
  context.checkInbox();
  assert.equal(posts.length, 0);
});

test('only skipped mail posts nothing', () => {
  const setup = newMail();
  setup.history[''].history = [{ messagesAdded: [{ message: { id: 'c' } }] }];
  const { context, posts } = load(setup);
  context.checkInbox();
  assert.equal(posts.length, 0);
});

test('no webhook set: logs it, posts nothing, still moves on', () => {
  const setup = newMail();
  delete setup.props.DISCORD_WEBHOOK_URL;
  const { context, store, posts, logs } = load(setup);
  context.checkInbox();
  assert.equal(posts.length, 0);
  assert.equal(store.lastHistoryId, '110');
  assert.ok(logs.some((l) => /DISCORD_WEBHOOK_URL script property isn't set/.test(l)));
});

test('a URL that is not a Discord webhook is never called', () => {
  const { context, posts, logs } = load(newMail({ props: { DISCORD_WEBHOOK_URL: 'https://example.com/hook' } }));
  context.checkInbox();
  assert.equal(posts.length, 0);
  assert.ok(logs.some((l) => /isn't a Discord webhook URL/.test(l)));
});

test('a Discord error is logged without the URL and does not stop or repeat the run', () => {
  const { context, store, posts, logs } = load(newMail({ fetchReply: 429 }));
  context.checkInbox();
  assert.equal(posts.length, 1);
  assert.equal(store.lastHistoryId, '110');
  assert.ok(logs.some((l) => /HTTP 429/.test(l)));
  assert.ok(logs.every((l) => !l.includes(WEBHOOK)));
  context.checkInbox(); // next minute: Gmail has nothing new, so nothing is re-sent
  assert.equal(posts.length, 1);
});

test('a network failure is logged with the URL hidden', () => {
  const { context, store, logs } = load(newMail({ fetchReply: new Error(`Address unavailable: ${WEBHOOK}`) }));
  context.checkInbox();
  assert.equal(store.lastHistoryId, '110');
  assert.ok(logs.some((l) => /Discord ping failed: Address unavailable: <webhook>/.test(l)));
  assert.ok(logs.every((l) => !l.includes(WEBHOOK)));
});

test('logRecent never posts', () => {
  const { context, posts } = load({ props: { DISCORD_WEBHOOK_URL: WEBHOOK }, messages: { a: msg('jane@acme.com') } });
  context.logRecent();
  assert.equal(posts.length, 0);
});

test('testDiscord posts a test message', () => {
  const { context, posts, logs } = load({ props: { DISCORD_WEBHOOK_URL: WEBHOOK } });
  context.testDiscord();
  assert.equal(posts.length, 1);
  assert.match(posts[0].body.content, /test/i);
  assert.ok(logs.includes('Test message posted.'));
});

const decode = (raw) => Buffer.from(raw, 'base64url').toString('utf8');

const oneDirect = (extra = {}) => ({
  props: { lastHistoryId: '100' },
  history: { '': { historyId: '101', history: [{ messagesAdded: [{ message: { id: 'a' } }] }] } },
  messages: { a: msg('"Jane Doe" <jane@acme.com>', ['INBOX'], 'ta') },
  ...extra,
});

test('a direct email gets a draft reply in its thread, then the labels', () => {
  const { context, drafts, modified, logs, store } = load(oneDirect());
  context.checkInbox();
  assert.equal(drafts.length, 1);
  assert.equal(drafts[0].user, 'me');
  assert.equal(drafts[0].resource.message.threadId, 'ta');
  const raw = decode(drafts[0].resource.message.raw);
  assert.match(raw, /^To: jane@acme\.com\r\nSubject: Re: Hello\r\nIn-Reply-To: <m1@acme\.com>\r\nReferences: <m1@acme\.com>\r\n/);
  assert.match(raw, /\r\n\r\nHi Jane,\r\n\r\nThanks for reaching out\./);
  assert.match(raw, /\r\nAlex\r\n$/);
  assert.doesNotMatch(raw, /^(Cc|Bcc):/im);
  assert.deepEqual(JSON.parse(JSON.stringify(modified)), [{ id: 'ta', resource: { addLabelIds: ['Label_9', 'IMPORTANT'] } }]);
  assert.ok(logs.some((l) => /labeled Recruiters and Important; draft saved/.test(l)));
  assert.equal(store.lastHistoryId, '101');
});

test('the Discord ping says a draft was saved', () => {
  const setup = oneDirect();
  setup.props.DISCORD_WEBHOOK_URL = WEBHOOK;
  const { context, posts } = load(setup);
  context.checkInbox();
  assert.match(posts[0].body.content, /Subject: Hello\nDraft reply saved in Gmail/);
});

test('the Recruiters label is made when it is missing', () => {
  const { context, madeLabels, modified } = load(oneDirect({ labels: [] }));
  context.checkInbox();
  assert.equal(madeLabels.length, 1);
  assert.equal(madeLabels[0].name, 'Recruiters');
  assert.deepEqual([...modified[0].resource.addLabelIds], ['Label_new', 'IMPORTANT']);
});

test('a thread already labeled Recruiters gets no draft and no change', () => {
  const { context, drafts, modified } = load(
    oneDirect({ threads: { ta: { messages: [{ labelIds: ['INBOX', 'Label_9'] }] } } }),
  );
  context.checkInbox();
  assert.equal(drafts.length, 0);
  assert.equal(modified.length, 0);
});

test('a thread with a draft already is labeled but gets no second draft', () => {
  const { context, drafts, modified, logs } = load(
    oneDirect({ threads: { ta: { messages: [{ labelIds: ['INBOX'] }, { labelIds: ['DRAFT'] }] } } }),
  );
  context.checkInbox();
  assert.equal(drafts.length, 0);
  assert.equal(modified.length, 1);
  assert.ok(logs.some((l) => /already has a draft/.test(l)));
});

test('a thread Alex already wrote in is labeled but gets no template draft', () => {
  const { context, drafts, modified } = load(
    oneDirect({ threads: { ta: { messages: [{ labelIds: ['SENT'] }, { labelIds: ['INBOX'] }] } } }),
  );
  context.checkInbox();
  assert.equal(drafts.length, 0);
  assert.equal(modified.length, 1);
});

test('maybe and skipped mail get no label and no draft', () => {
  const { context, drafts, modified } = load({
    props: { lastHistoryId: '100' },
    history: { '': { historyId: '101', history: [{ messagesAdded: [{ message: { id: 'b' } }, { message: { id: 'c' } }] }] } },
    messages: {
      b: msg('Acme <no-reply@us.greenhouse-mail.io>'),
      c: msg('LinkedIn <messages-noreply@linkedin.com>'),
    },
  });
  context.checkInbox();
  assert.equal(drafts.length, 0);
  assert.equal(modified.length, 0);
});

test('a failed draft is logged, nothing is labeled, and the run goes on', () => {
  const setup = oneDirect({ draftThrows: true });
  setup.props.DISCORD_WEBHOOK_URL = WEBHOOK;
  const { context, modified, logs, store, posts } = load(setup);
  context.checkInbox();
  assert.equal(modified.length, 0);
  assert.ok(logs.some((l) => /couldn't label or draft: Rate limit exceeded/.test(l)));
  assert.equal(store.lastHistoryId, '101');
  assert.equal(posts.length, 1);
  assert.doesNotMatch(posts[0].body.content, /Draft reply saved/);
});

test('logRecent never labels or drafts', () => {
  const { context, drafts, modified } = load({ messages: { a: msg('jane@acme.com') } });
  context.logRecent();
  assert.equal(drafts.length, 0);
  assert.equal(modified.length, 0);
});

test('the script never sends, trashes, deletes or removes labels', () => {
  // gmail.modify would allow all of these, so the code itself is the guard.
  const banned = /\b(send|trash|untrash|delete|batchDelete|batchModify|removeLabelIds|spam|GmailApp|MailApp)\b/;
  for (const file of ['classify.js', 'discord.js', 'template.js', 'reply.js', 'main.js']) {
    const code = fs
      .readFileSync(path.join(root, file), 'utf8')
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/\/\/.*$/gm, '');
    assert.doesNotMatch(code, banned, file);
  }
});
