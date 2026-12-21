const assert = require('node:assert/strict');
const {test} = require('node:test');
const {render} = require('../web/js/request-log.js');

const entry = {
  id: 'test', purpose: 'advance', provider: 'openai', sessionNumber: 1, status: 'complete',
  configuredModel: 'default-model', requestedModel: 'requested-model', reportedModel: 'reported-snapshot',
  serviceTier: 'default', inputTokens: 100, cachedInputTokens: 0, cacheWriteTokens: 60,
  outputTokens: 20, totalTokens: 120,
  estimatedCostUsd: 0.00002,
  routing: {enabled: true, tier: 'cheap', model: 'router-model', reason: 'Confidence threshold cleared',
    routerContacted: true, routerInternalFallbackUsed: false, routerInternalFallbackReason: null,
    tableforgeRouterFallbackUsed: false, tableforgeRouterFallbackReason: null,
    scores: {cheap: 0.49, standard: 0.42, heavy: 0.09}, fallback: false, fallbackReason: null}
};

test('compact collapsed entries have tier, status, token and cost summaries', () => {
  for (const tier of ['cheap', 'standard', 'heavy']) {
    const html = render({...entry, routing: {...entry.routing, tier}});
    assert.match(html, new RegExp(`route-${tier}`));
    assert.match(html, /complete/);
    assert.match(html, /Input 100 \/ Output 20 \/ Total 120 tokens/);
    assert.match(html, /\$0\.00002 estimated/);
    assert.doesNotMatch(html, /<details[^>]*\sopen[\s>]/);
    assert.doesNotMatch(html.split('</summary>')[0], /route-fallback/);
  }
});

test('router, requested, reported and configured models are separately labeled', () => {
  const html = render(entry);
  for (const [label, value] of [
    ['Router-selected model', 'router-model'], ['Model requested from OpenAI', 'requested-model'],
    ['Model reported by OpenAI', 'reported-snapshot'], ['Configured default / fallback model', 'default-model'],
    ['Router enabled', 'true'], ['Router contacted', 'true'], ['Laya/router fallback', 'false'],
    ['TableForge router fallback', 'false'], ['OpenAI service tier', 'default'],
    ['Cache-read input tokens', '0'], ['Cache-write input tokens', '60']
  ]) assert.ok(html.includes(`<dt>${label}</dt><dd>${value}</dd>`));
  assert.match(html, /cheap: 0\.49 · standard: 0\.42 · heavy: 0\.09/);
});

test('TableForge router fallback is distinct from successful generation', () => {
  const html = render({...entry, routing: {...entry.routing, fallback: true, tier: null, model: null,
    routerContacted: false, routerInternalFallbackUsed: null,
    tableforgeRouterFallbackUsed: true, tableforgeRouterFallbackReason: 'Router timed out'}});
  assert.match(html, /route-fallback/);
  assert.match(html, /TableForge router fallback/);
  assert.match(html.split('</summary>')[0], /No router decision/);
  assert.doesNotMatch(html.split('</summary>')[0], /Routed/);
  assert.match(html, /Router contacted<\/dt><dd>false/);
  assert.match(html, /Laya\/router fallback<\/dt><dd>Unknown/);
  assert.match(html, /complete/);
  assert.match(html, /Router timed out/);
  assert.doesNotMatch(html, /role="alert"/);
});

test('table play policy shows its reason and selected effort without LAN router details', () => {
  const html = render({...entry, requestedModel: 'gpt-6.2-sol',
    routing: {policy: 'table-play', reason: 'Combat aftermath', requestedEffort: 'high',
      effortSource: 'TableForge policy', routerContacted: false}});
  const summary = html.split('</summary>')[0];
  assert.match(summary, /Table play/);
  assert.match(summary, /gpt-6.2-sol · high effort/);
  assert.match(html, /Request route<\/dt><dd>Combat aftermath/);
  assert.match(html, /Reasoning effort source<\/dt><dd>TableForge policy/);
  assert.doesNotMatch(html, /Router contacted|Laya\/router fallback/);
});

test('custom routing shows fixed models and keeps Laya and TableForge picks distinct', () => {
  const fixed = render({...entry, routing: {policy: 'custom', requestMode: 'fixed',
    requestRoute: 'Adventure opening', effortOverride: 'default', effortSource: 'request settings'}});
  assert.match(fixed, /Fixed model/);
  assert.match(fixed, /Request route<\/dt><dd>Adventure opening/);
  assert.match(fixed, /Provider default \(not sent\)/);
  assert.doesNotMatch(fixed, /Router contacted/);

  const routed = render({...entry, routing: {...entry.routing, policy: 'custom', requestMode: 'laya',
    requestRoute: 'Normal narration', modelOverride: 'requested-model', requestedEffort: 'high',
    effortSource: 'Laya tier settings'}});
  assert.match(routed, /Router-selected model<\/dt><dd>router-model/);
  assert.match(routed, /TableForge model override<\/dt><dd>requested-model/);
  assert.match(routed, /Reasoning effort source<\/dt><dd>Laya tier settings/);
});

test('Laya service can explicitly select the OpenAI model default effort', () => {
  const html = render({...entry, routing: {...entry.routing, routerEffortOverride: 'default',
    effortSource: 'Laya service settings'}});
  assert.match(html, /Router-selected reasoning effort<\/dt><dd>OpenAI model default/);
  assert.match(html, /Provider default \(not sent\)/);
});

test('router-internal fallback retains the tier badge and gets its own indicator', () => {
  const reason = 'Laya unavailable, using safe fallback';
  const html = render({...entry, routing: {...entry.routing, routerInternalFallbackUsed: true,
    routerInternalFallbackReason: reason, reason}});
  const summary = html.split('</summary>')[0];
  assert.match(summary, /route-cheap/);
  assert.match(summary, /route-fallback[^>]*>Laya\/router fallback/);
  assert.doesNotMatch(summary, /TableForge router fallback/);
  assert.match(html, /Laya\/router fallback<\/dt><dd>true/);
  assert.match(html, /Laya\/router fallback reason<\/dt><dd>Laya unavailable, using safe fallback/);
  assert.match(html, /TableForge router fallback<\/dt><dd>false/);
  assert.doesNotMatch(html, /<dt>Fallback used<\/dt>/);
  assert.doesNotMatch(html, /role="alert"/);
});

test('legacy generic fallback is labeled TableForge while router-internal state stays unknown', () => {
  for (const fallback of [true, false]) {
    const html = render({...entry, routing: {enabled: true, fallback,
      fallbackReason: fallback ? 'Router unavailable' : null,
      reason: 'Laya unavailable, using safe fallback'}});
    assert.match(html, /Router contacted<\/dt><dd>Unknown/);
    assert.match(html, /Laya\/router fallback<\/dt><dd>Unknown/);
    assert.ok(html.includes(`TableForge router fallback</dt><dd>${fallback}`));
    const summary = html.split('</summary>')[0];
    assert.equal(summary.includes('route-fallback'), fallback);
    assert.doesNotMatch(summary, /Laya\/router fallback/);
    assert.doesNotMatch(html, /<dt>Fallback used<\/dt>/);
  }
});

test('explicit layer fields override legacy aliases for the compact indicator', () => {
  const html = render({...entry, routing: {...entry.routing, fallback: true}});
  assert.doesNotMatch(html.split('</summary>')[0], /route-fallback/);
  assert.match(html, /TableForge router fallback<\/dt><dd>false/);
  const both = render({...entry, routing: {...entry.routing,
    routerInternalFallbackUsed: true, tableforgeRouterFallbackUsed: true}});
  assert.match(both.split('</summary>')[0], /Laya\/router fallback · TableForge router fallback/);
});

test('disabled routing, missing model response, and unknown cost remain readable', () => {
  const html = render({...entry, routing: {enabled: false, fallback: false}, reportedModel: null, estimatedCostUsd: null});
  assert.match(html, /Routing disabled/);
  assert.match(html, /Model reported by OpenAI<\/dt><dd>Unavailable/);
  assert.match(html, /Cost unavailable/);
  assert.match(html, /Total 120 tokens/);
  assert.match(render({...entry, estimatedCostUsd: 0}), /\$0\.00 estimated/);
});

test('legacy records do not fabricate routes or reported models', () => {
  const html = render({id: 'old', legacy: true, purpose: 'summary', model: 'legacy-model', totalTokens: 15});
  assert.match(html, /Campaign summary/);
  assert.match(html, /Routing unknown/);
  assert.match(html, /Router enabled<\/dt><dd>Unknown/);
  assert.match(html, /Metered model \(legacy\)<\/dt><dd>legacy-model/);
  assert.match(html, /Cache-write input tokens<\/dt><dd>Unavailable/);
  assert.match(html, /Model reported by OpenAI<\/dt><dd>Unavailable/);
  assert.match(html, /Full payload unavailable/);
});

test('campaign handoff is labeled independently of campaign summary', () => {
  const html = render({...entry, purpose: 'campaign-handoff'});
  assert.match(html, /<strong>Campaign handoff<\/strong>/);
});

test('untrusted routing, provider and payload strings are escaped', () => {
  const unsafe = '<img src=x onerror=alert(1)>';
  const html = render({...entry, id: unsafe, reportedModel: unsafe, error: unsafe, payload: unsafe,
    routing: {...entry.routing, tier: unsafe, reason: unsafe,
      routerInternalFallbackReason: unsafe, tableforgeRouterFallbackReason: unsafe}});
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&lt;img/);
  assert.match(html, /Temporary provider request payload/);
  assert.match(html, /role="alert"/);
});

test('effort is visible in the compact row and separately audited in details', () => {
  const html = render({...entry, routing: {...entry.routing, routerSelectedEffort: 'xhigh',
    configuredEffort: 'low', requestedEffort: 'xhigh', effortSource: 'router',
    effortReason: 'Careful reasoning', effortScores: {light: 0.1, normal: 0.1, hard: 0.8},
    effortFallbackUsed: false}});
  assert.match(html.split('</summary>')[0], /xhigh effort/);
  assert.match(html, /Router-selected reasoning effort<\/dt><dd>xhigh/);
  assert.match(html, /Reasoning effort requested from OpenAI<\/dt><dd>xhigh/);
  assert.match(html, /Configured default reasoning effort<\/dt><dd>low/);
  assert.match(html, /hard: 0.8/);
  assert.match(html, /Router effort fallback<\/dt><dd>false/);
});

test('legacy effort is unrecorded and provider default is not invented as medium', () => {
  assert.match(render(entry), /Reasoning effort source<\/dt><dd>Not recorded/);
  const html = render({...entry, routing: {...entry.routing, effortSource: 'provider default'}});
  assert.match(html, /Provider default \(not sent\)/);
  assert.doesNotMatch(html.split('</summary>')[0], /medium effort/);
  const unsafe = render({...entry, routing: {...entry.routing, requestedEffort: '<script>',
    effortReason: '<script>', effortScores: {'<script>': '<script>'}}});
  assert.doesNotMatch(unsafe, /<script>/);
});
