// Runs main.js against fake Gmail, Properties, Lock and Script services, the way Apps Script would.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.join(__dirname, '..');
const source = ['classify.js', 'main.js'].map((f) => fs.readFileSync(path.join(root, f), 'utf8')).join('\n');

function notFound() {
  return new Error('API call to gmail.users.history.list failed with error: Requested entity was not found.');
}

function load({ props = {}, history = {}, messages = {}, historyThrows = false } = {}) {
  const store = { ...props };
  const calls = [];
  const logs = [];
  const triggers = [];
  const Gmail = {
    Users: {
      getProfile: () => ({ historyId: '900' }),
      History: {
        list: (user, opts) => {
          calls.push(['history', opts.startHistoryId, opts.pageToken]);
          if (historyThrows) throw notFound();
          return history[opts.pageToken || ''] || { historyId: opts.startHistoryId };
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
  return { context, store, calls, logs, triggers };
}

const msg = (from, labelIds = ['INBOX', 'CATEGORY_UPDATES']) => ({
  labelIds,
  payload: { headers: [{ name: 'From', value: from }, { name: 'Subject', value: 'Hello' }] },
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
