'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createBrowser, deferred, flush, makeResponse } = require('./browser_harness.cjs');

const invoice = { name: 'unpaid-invoice.txt', type: 'text/plain', size: 42 };
const statement = 'My name is Asha Rao.';

async function ready(options) {
  const browser = createBrowser(options);
  await flush();
  return browser;
}

async function share(browser, text = statement) {
  browser.el('turn').value = text;
  await browser.el('share').click();
}

async function beginRecording(browser) {
  await browser.consent(true);
  await browser.el('join').click();
  assert.equal(browser.el('record').disabled, false);
  await browser.el('record').click();
  return browser.recorders.at(-1);
}

test('a missing invitation disables upload and does not call the API', async () => {
  const b = await ready({ hash: '' });
  assert.equal(b.el('upload').button.disabled, true);
  assert.equal(b.el('share').disabled, true);
  assert.match(b.status(), /consultation link/);
  await b.upload(invoice);
  assert.equal(b.requests.length, 0);
});

for (const hash of ['#room=abc', '#key=abc', '#room=&key=abc', '#room=abc&key=']) {
  test(`incomplete link is not usable: ${hash}`, async () => {
    const b = await ready({ hash });
    assert.equal(b.requests.length, 0);
    assert.equal(b.el('upload').button.disabled, true);
  });
}

test('a complete invitation authenticates the initial room poll', async () => {
  const b = await ready();
  const request = b.requests[0];
  assert.equal(request.url, '/api/intake/client/demo-room');
  assert.equal(request.method, 'GET');
  assert.equal(request.headers.Authorization, 'Bearer demo-token');
  assert.equal(request.cache, 'no-store');
  assert.equal(b.mediaRequests, 0);
});

test('room identifier is URL encoded rather than interpolated raw', async () => {
  const b = await ready({ hash: '#room=room%2Fother%3Fx%3D1&key=private-token' });
  assert.equal(b.requests[0].url, '/api/intake/client/room%2Fother%3Fx%3D1');
  assert.equal(b.requests[0].headers.Authorization, 'Bearer private-token');
  assert.ok(!b.requests[0].url.includes('private-token'));
});

test('an expired invitation displays the returned error', async () => {
  const b = await ready();
  b.rejectNext(r => r.method === 'GET', 'Intake room expired', 404);
  await b.poll();
  assert.match(b.status(), /expired/);
  assert.equal(b.actions('upload').length, 0);
});

test('consent is initially unchecked and statement sharing disabled', async () => {
  const b = await ready();
  assert.equal(b.el('consent').checked, false);
  assert.equal(b.el('share').disabled, true);
  await share(b);
  assert.equal(b.actions('turn').length, 0);
});

test('consent enables typed sharing without starting camera or microphone', async () => {
  const b = await ready();
  await b.consent(true);
  assert.equal(b.el('share').disabled, false);
  assert.equal(b.el('record').disabled, true);
  assert.equal(b.mediaRequests, 0);
  await b.consent(false);
  assert.equal(b.el('share').disabled, true);
});

test('revoking consent before submitting prevents the request', async () => {
  const b = await ready();
  await b.consent(true);
  b.el('turn').value = statement;
  await b.consent(false);
  await b.el('share').click();
  assert.equal(b.actions('turn').length, 0);
  assert.equal(b.el('turn').value, statement);
});

for (const text of ['', '  ', '\n\t']) {
  test(`blank statement is rejected locally: ${JSON.stringify(text)}`, async () => {
    const b = await ready();
    await b.consent(true);
    await share(b, text);
    assert.equal(b.actions('turn').length, 0);
    assert.match(b.status(), /Enter the words/);
  });
}

test('shared statements carry explicit consent, an id and trimmed text', async () => {
  const b = await ready();
  await b.consent(true);
  await share(b, `  ${statement}  `);
  const [request] = b.actions('turn');
  assert.equal(request.body.text, statement);
  assert.equal(request.body.consent, true);
  assert.match(request.body.id, /^[a-f0-9-]{36}$/);
  assert.equal(request.headers['Content-Type'], 'application/json');
  assert.equal(b.el('turn').value, '');
  assert.match(b.status(), /Statement shared/);
});

test('a failed statement submission preserves the words and retry id', async () => {
  const b = await ready();
  await b.consent(true);
  b.rejectNext(r => r.action === 'turn', 'Temporary failure', 503);
  await share(b);
  assert.equal(b.el('turn').value, statement);
  assert.equal(b.el('share').disabled, false);
  assert.match(b.status(), /Temporary failure/);
  await b.el('share').click();
  const [first, second] = b.actions('turn');
  assert.equal(first.body.id, second.body.id);
  assert.equal(b.el('turn').value, '');
});

test('editing a failed statement creates a new submission id', async () => {
  const b = await ready();
  await b.consent(true);
  b.rejectNext(r => r.action === 'turn', 'Retry', 503);
  await share(b);
  await share(b, 'Corrected fictional statement.');
  const [first, second] = b.actions('turn');
  assert.notEqual(first.body.id, second.body.id);
  assert.equal(second.body.text, 'Corrected fictional statement.');
});

test('successful repeated statements are separate intentional submissions', async () => {
  const b = await ready();
  await b.consent(true);
  await share(b);
  await share(b);
  const [first, second] = b.actions('turn');
  assert.notEqual(first.body.id, second.body.id);
});

test('sharing is disabled while a request is pending', async () => {
  const b = await ready();
  await b.consent(true);
  const pending = deferred();
  b.replyNext(r => r.action === 'turn', () => pending.promise);
  const task = share(b);
  await flush();
  assert.equal(b.el('share').disabled, true);
  await b.el('share').click();
  assert.equal(b.actions('turn').length, 1);
  pending.resolve(makeResponse({ ok: true }));
  await task;
  assert.equal(b.el('share').disabled, false);
});

test('upload uses multipart form data and the invitation authorization', async () => {
  const b = await ready();
  const event = await b.upload(invoice);
  assert.equal(event.defaultPrevented, true);
  const [request] = b.actions('upload');
  assert.equal(request.method, 'POST');
  assert.equal(request.headers.Authorization, 'Bearer demo-token');
  assert.equal(request.body.get('file'), invoice);
  assert.equal(request.body.get('action'), 'upload');
  assert.equal(request.headers['Content-Type'], undefined);
  assert.equal(b.el('upload').resetCount, 1);
  assert.match(b.status(), /File added/);
});

test('successful upload refreshes the supporting-file list on the next poll', async () => {
  const b = await ready();
  await b.upload(invoice);
  await b.poll();
  assert.deepEqual(b.list('files'), [invoice.name]);
  await b.upload({ ...invoice, name: 'payment-reminder.txt' });
  await b.poll();
  assert.deepEqual(b.list('files'), [invoice.name, 'payment-reminder.txt']);
});

test('upload failure retains selection and enables retry', async () => {
  const b = await ready();
  b.rejectNext(r => r.action === 'upload', 'Unsupported file', 400);
  await b.upload(invoice);
  assert.match(b.status(), /Unsupported file/);
  assert.equal(b.el('upload').resetCount, 0);
  assert.equal(b.el('file').files[0], invoice);
  assert.equal(b.el('upload').button.disabled, false);
  await b.upload(invoice);
  assert.equal(b.el('upload').resetCount, 1);
});

test('upload control is disabled while the server is processing a file', async () => {
  const b = await ready();
  const pending = deferred();
  b.replyNext(r => r.action === 'upload', () => pending.promise);
  const task = b.upload(invoice);
  await flush();
  assert.equal(b.el('upload').button.disabled, true);
  await b.upload(invoice);
  assert.equal(b.actions('upload').length, 1);
  pending.resolve(makeResponse({ ok: true }));
  await task;
  assert.equal(b.el('upload').button.disabled, false);
});

test('file names are rendered as text rather than executable markup', async () => {
  const filename = '<img src=x onerror=alert(1)>.txt';
  const b = await ready({ state: { files: [filename] } });
  const [item] = b.el('files').children;
  assert.equal(item.textContent, filename);
  assert.equal(item.innerHTML, undefined);
});

test('a failed poll can recover on the next scheduled refresh', async () => {
  const b = await ready();
  b.rejectNext(r => r.method === 'GET', 'Network error', 503);
  await b.poll();
  assert.match(b.status(), /Network error/);
  b.state.files.push(invoice.name);
  await b.poll();
  assert.deepEqual(b.list('files'), [invoice.name]);
});

test('an ended room disables upload, sharing and recording', async () => {
  const b = await ready();
  await b.consent(true);
  b.state.ended = true;
  await b.poll();
  assert.equal(b.el('upload').button.disabled, true);
  assert.equal(b.el('share').disabled, true);
  assert.equal(b.el('record').disabled, true);
  assert.equal(b.el('end').disabled, true);
  assert.match(b.status(), /consultation has ended/);
  await b.upload(invoice);
  await share(b);
  assert.equal(b.actions('upload').length, 0);
  assert.equal(b.actions('turn').length, 0);
});

test('upload completing after room end leaves its button disabled', async () => {
  const b = await ready();
  const pending = deferred();
  b.replyNext(r => r.action === 'upload', () => pending.promise);
  const task = b.upload(invoice);
  await flush();
  b.state.ended = true;
  await b.poll();
  pending.resolve(makeResponse({ ok: true }));
  await task;
  assert.equal(b.el('upload').button.disabled, true);
});

test('recording requires consent and preserves unshared manual text', async () => {
  const b = await ready();
  await b.el('join').click();
  assert.equal(b.el('record').disabled, true);
  await b.consent(true);
  b.el('turn').value = 'Unshared text';
  await b.el('record').click();
  assert.equal(b.recorders.length, 0);
  assert.match(b.status(), /Share or clear/);
  assert.equal(b.el('turn').value, 'Unshared text');
});

test('local transcription is not automatically submitted as a statement', async () => {
  const b = await ready();
  const recorder = await beginRecording(b);
  assert.equal(recorder.state, 'recording');
  assert.equal(b.el('share').disabled, true);
  assert.equal(recorder.stream.getTracks().length, 1);
  await recorder.stop();
  assert.equal(b.el('turn').value, 'Fictional statement');
  assert.equal(b.actions('turn').length, 0);
  const request = b.requests.find(r => r.url.endsWith('/transcribe'));
  assert.equal(request.body.get('consent'), 'yes');
  assert.ok(request.body.get('audio') instanceof Blob);
  assert.match(b.status(), /Check the transcription/);
});

test('withdrawing consent during recording prevents transcription request', async () => {
  const b = await ready();
  const recorder = await beginRecording(b);
  await b.consent(false);
  await recorder.stop();
  assert.equal(b.requests.filter(r => r.url.endsWith('/transcribe')).length, 0);
  assert.equal(b.el('share').disabled, true);
});

test('failed transcription keeps manual sharing available', async () => {
  const b = await ready();
  const recorder = await beginRecording(b);
  b.rejectNext(r => r.url.endsWith('/transcribe'), 'Model unavailable', 503);
  await recorder.stop();
  assert.match(b.status(), /Model unavailable/);
  assert.equal(b.el('share').disabled, false);
  await share(b);
  assert.equal(b.actions('turn').length, 1);
});

test('transcription text is limited to the statement field capacity', async () => {
  const b = await ready();
  const recorder = await beginRecording(b);
  b.replyNext(r => r.url.endsWith('/transcribe'), () => makeResponse({ text: 'a'.repeat(1300) }));
  await recorder.stop();
  assert.equal(b.el('turn').value.length, 1200);
});

test('an unavailable recorder does not block manual consent and sharing', async () => {
  const b = await ready({ recorderAvailable: false });
  await b.el('join').click();
  await b.consent(true);
  assert.equal(b.el('record').disabled, true);
  await share(b);
  assert.equal(b.actions('turn').length, 1);
});

test('an HTML error response is presented to the client as text', async () => {
  const b = await ready();
  b.replyNext(r => r.action === 'upload', () =>
    makeResponse('Choose a nonempty file.', 400, 'text/html'));
  await b.upload(invoice);
  assert.equal(b.status(), 'Choose a nonempty file.');
  assert.equal(b.el('upload').resetCount, 0);
  assert.equal(b.el('upload').button.disabled, false);
});

test('a transport rejection does not clear the selected invoice', async () => {
  const b = await ready();
  b.replyNext(r => r.action === 'upload', async () => {
    throw new Error('Network disconnected');
  });
  await b.upload(invoice);
  assert.equal(b.el('file').files[0], invoice);
  assert.equal(b.el('upload').resetCount, 0);
  assert.equal(b.el('upload').button.disabled, false);
  assert.match(b.status(), /Network error while uploading/);
});

test('manual statement retry works after an interrupted connection', async () => {
  const b = await ready();
  await b.consent(true);
  b.replyNext(r => r.action === 'turn', async () => {
    throw new Error('Connection interrupted');
  });
  await share(b);
  assert.equal(b.el('turn').value, statement);
  assert.equal(b.el('share').disabled, false);
  await b.el('share').click();
  assert.equal(b.actions('turn')[0].body.id, b.actions('turn')[1].body.id);
  assert.equal(b.el('turn').value, '');
});

test('withdrawing consent while sharing keeps controls disabled after completion', async () => {
  const b = await ready();
  await b.consent(true);
  const pending = deferred();
  b.replyNext(r => r.action === 'turn', () => pending.promise);
  const submission = share(b);
  await flush();
  await b.consent(false);
  pending.resolve(makeResponse({ ok: true }));
  await submission;
  assert.equal(b.el('share').disabled, true);
  assert.equal(b.el('record').disabled, true);
});

test('empty transcription leaves the statement available for manual entry', async () => {
  const b = await ready();
  const recorder = await beginRecording(b);
  b.replyNext(r => r.url.endsWith('/transcribe'), () => makeResponse({ text: '' }));
  await recorder.stop();
  assert.equal(b.el('turn').value, '');
  assert.match(b.status(), /No speech detected/);
  assert.equal(b.actions('turn').length, 0);
  await share(b);
  assert.equal(b.actions('turn').length, 1);
});

test('ending a room during recording discards unsubmitted audio', async () => {
  const b = await ready();
  const recorder = await beginRecording(b);
  b.state.ended = true;
  await b.poll();
  assert.equal(recorder.state, 'inactive');
  assert.equal(b.requests.filter(r => r.url.endsWith('/transcribe')).length, 0);
  assert.equal(b.el('share').disabled, true);
});
