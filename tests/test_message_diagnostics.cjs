const assert = require('node:assert/strict');
const {test} = require('node:test');
const {render, report} = require('../web/js/message-diagnostics.js');
const {render: renderRequest} = require('../web/js/request-log.js');

const trace = {
  messageId: 42, createdAt: '2026-12-06T17:12:00Z', body: 'George pockets the key.\n\nChoir key. A small steel key.',
  request: {purpose: 'advance', status: 'complete', model: 'model-x', provider: 'openai',
    finishedAt: '2026-12-06T17:12:00Z', responseText: 'George pockets the key.\n```tableforge-item-reveals\n{}\n```'},
  failedAttempts: [{purpose: 'advance', status: 'failed', error: 'AI response received; saving failed',
    responseText: 'Broken <reply>'}],
  addedLines: ['Choir key. A small steel key. Carried by the party.'],
  itemRecords: [{itemId: 'choir-key', key: 'taken', text: 'Choir key. Carried by the party.', by: 'p1'}],
  refusedRecords: [{itemId: 'choir-key', stage: 'identified', reason: 'ordinary gear needs no identification'}],
  observations: [], otherEvents: [], voiceDecisions: [
    {quote: 1, text: 'Come <in>.', mode: 'temporary', publicLabel: 'The guard', speakerId: 's1',
      voice: 'george', alternate: 'daniel', reason: 'public_attribution'},
    {quote: 2, text: 'Stop.', mode: 'narrator', reason: 'unverified_speaker'}
  ]
};

test('the trace shows raw reply, added lines, records, refusals and failed attempts', () => {
  const html = render(trace, {character: id => id === 'p1' ? 'George' : id});
  assert.match(html, /tableforge-item-reveals/);
  assert.match(html, /Choir key\. A small steel key\. Carried by the party\./);
  assert.match(html, /\(George\)/);
  assert.match(html, /ordinary gear needs no identification/);
  assert.match(html, /Failed attempts before this message/);
  assert.match(html, /Broken &lt;reply&gt;/);
  assert.doesNotMatch(html, /<reply>/);
  assert.match(html, /Read Aloud voice decisions/);
  assert.match(html, /Come &lt;in&gt;.*Temporary voice · The guard · s1 · george \(daniel alternate\)/);
  assert.match(html, /Narrator · Public attribution could not be verified/);
});

test('older messages without a recorded reply say so', () => {
  const html = render({...trace, request: null, failedAttempts: [], addedLines: [], itemRecords: [], refusedRecords: []});
  assert.match(html, /No request is linked/);
  assert.match(html, /Raw reply not recorded/);
  assert.doesNotMatch(html, /Failed attempts/);
});

test('the copied report is plain text with everything needed for a bug report', () => {
  const text = report(trace, id => id === 'p1' ? 'George' : id);
  assert.match(text, /message 42/);
  assert.match(text, /choir-key taken: Choir key\. Carried by the party\. \(George\)/);
  assert.match(text, /Raw AI-DM reply:\nGeorge pockets the key\./);
  assert.match(text, /Broken <reply>/);
  assert.match(text, /Come <in>.*The guard · s1/);
});

test('the request log shows a saved raw reply', () => {
  const html = renderRequest({id: 'r', purpose: 'advance', provider: 'openai', status: 'complete',
    responseText: 'Raw <text>', messageId: 7});
  assert.match(html, /Raw provider reply \(message 7\)/);
  assert.match(html, /Raw &lt;text&gt;/);
});
