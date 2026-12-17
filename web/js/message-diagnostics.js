/* Pilot-only trace of one AI-DM message: raw reply, what TableForge added or refused, failed attempts. */
const TableForgeMessageDiagnostics = (() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[char]));
  const icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"></circle><path d="m20 20-4.5-4.5"></path></svg>';
  const list = (items, empty) => items.length
    ? `<ul>${items.map(item => `<li>${item}</li>`).join('')}</ul>` : `<p class="muted">${esc(empty)}</p>`;
  const requestLine = (request, when) => [request.purpose, request.status, request.model || 'Model unavailable',
    request.provider, when(request.finishedAt || request.startedAt)].filter(Boolean).map(esc).join(' · ');
  const raw = (text, summary, open) => text == null
    ? '<p class="muted">Raw reply not recorded. Messages from before diagnostics were added have none.</p>'
    : `<details class="request-payload"${open ? ' open' : ''}><summary>${esc(summary)}</summary><pre>${esc(text)}</pre></details>`;
  const record = (entry, character) => `<strong>${esc(entry.key)}</strong> · ${esc(entry.text)}` +
    (entry.by ? ` <span class="muted">(${esc(character(entry.by))})</span>` : '');
  const refusal = entry => `${entry.itemId ? `<strong>${esc(entry.itemId)}</strong>` : 'Record'}` +
    `${entry.stage ? ` · ${esc(entry.stage)}` : ''} · ${esc(entry.reason || 'refused')}`;
  const voiceReasons = {
    public_attribution: 'Speaker verified in the public narration',
    continued_speaker: 'Same speaker as the preceding quote',
    narrator_requested: 'AI-DM marked the quote for the narrator',
    missing_entry: 'No speaker entry for this quote',
    invalid_metadata: 'Dialogue metadata could not be read',
    duplicate_quote: 'More than one speaker entry for this quote',
    quote_mismatch: 'The entry could not be matched to the published quote',
    invalid_speaker: 'Speaker ID or type was invalid',
    conflicting_speaker: 'Speaker ID was used with conflicting labels or types',
    unverified_speaker: 'Public attribution could not be verified',
    voice_unavailable: 'The assigned voice is unavailable',
    legacy_saved: 'Saved voice from the earlier speaker format',
    legacy_recovered: 'Voice recovered from the earlier speaker format or published prose',
    legacy_unverified: 'No verified speaker in the earlier speaker format'
  };
  const voiceLine = entry => {
    const speaker = entry.mode === 'narrator' ? 'Narrator' : [
      entry.mode === 'temporary' ? 'Temporary voice' : 'Character voice', entry.publicLabel, entry.speakerId
    ].filter(Boolean).join(' · ');
    const voices = entry.voice ? ` · ${entry.voice} (${entry.alternate} alternate)` : '';
    return `Quote ${entry.quote} “${entry.text}” · ${speaker}${voices} · ${voiceReasons[entry.reason] || 'Decision unavailable'}`;
  };

  const render = (trace, {when = value => value || '', character = id => id} = {}) => {
    const request = trace.request;
    return `<section class="diagnostics-section"><h4>AI request</h4>${request
      ? `<p>${requestLine(request, when)}</p>${request.error ? `<p class="binding-issue">${esc(request.error)}</p>` : ''}`
      : '<p class="muted">No request is linked to this message. It may be older than diagnostics, or written without the AI.</p>'}</section>
      <section class="diagnostics-section"><h4>Lines TableForge added</h4>${list(trace.addedLines.map(esc),
        'None. Every line came from the AI-DM reply.')}</section>
      <section class="diagnostics-section"><h4>Item records accepted</h4>${list(trace.itemRecords.map(entry => record(entry, character)),
        'None.')}</section>
      <section class="diagnostics-section"><h4>Item records refused</h4>${list(trace.refusedRecords.map(refusal), 'None.')}</section>
      <section class="diagnostics-section"><h4>Read Aloud voice decisions</h4>
        <p class="muted">With Character voices on, the alternate plays if the assigned voice matches your narrator.</p>
        ${list((trace.voiceDecisions ?? []).map(entry => esc(voiceLine(entry))), 'No quoted passages available for Read Aloud.')}</section>
      ${trace.observations.length ? `<section class="diagnostics-section"><h4>Room observations</h4>${list(
        trace.observations.map(entry => `<strong>${esc(entry.character)}</strong> · ${esc(entry.notice)}`), '')}</section>` : ''}
      ${trace.failedAttempts.length ? `<section class="diagnostics-section"><h4>Failed attempts before this message</h4>${
        trace.failedAttempts.map(attempt => `<div class="diagnostics-attempt"><p>${requestLine(attempt, when)}</p>${
          attempt.error ? `<p class="binding-issue">${esc(attempt.error)}</p>` : ''}${
          raw(attempt.responseText, 'Raw reply', false)}</div>`).join('')}</section>` : ''}
      <section class="diagnostics-section"><h4>Raw AI-DM reply</h4>
        <p class="muted">Exactly what the provider returned, before TableForge removed metadata and added lines. It may contain hidden cartridge details.</p>
        ${raw(request?.responseText, 'Raw reply', true)}</section>`;
  };

  // Plain text for pasting into a bug report.
  const report = (trace, character = id => id) => {
    const lines = [`TableForge message diagnostics: message ${trace.messageId} (${trace.createdAt})`];
    const request = trace.request;
    lines.push('', 'AI request:', request
      ? `  ${[request.purpose, request.status, request.model, request.provider, request.finishedAt].filter(Boolean).join(' | ')}`
      : '  none linked');
    if (request?.error) lines.push(`  error: ${request.error}`);
    lines.push('', 'Lines TableForge added:', ...(trace.addedLines.length ? trace.addedLines.map(line => `  - ${line}`) : ['  none']));
    lines.push('', 'Item records accepted:', ...(trace.itemRecords.length ? trace.itemRecords.map(entry =>
      `  - ${entry.itemId} ${entry.key}: ${entry.text}${entry.by ? ` (${character(entry.by)})` : ''}`) : ['  none']));
    lines.push('', 'Item records refused:', ...(trace.refusedRecords.length ? trace.refusedRecords.map(entry =>
      `  - ${entry.itemId || 'record'} ${entry.stage || ''}: ${entry.reason}`) : ['  none']));
    lines.push('', 'Read Aloud voice decisions:', ...((trace.voiceDecisions ?? []).length
      ? trace.voiceDecisions.map(entry => `  - ${voiceLine(entry)}`) : ['  none']));
    for (const entry of trace.observations) lines.push(`Observation: ${entry.character}: ${entry.notice}`);
    for (const attempt of trace.failedAttempts) {
      lines.push('', `Failed attempt (${attempt.status}): ${attempt.error || ''}`, attempt.responseText ?? '(raw reply not recorded)');
    }
    lines.push('', 'Published message:', trace.body, '', 'Raw AI-DM reply:', request?.responseText ?? '(not recorded)');
    return lines.join('\n');
  };

  return {icon, render, report};
})();

if (typeof module !== 'undefined') module.exports = TableForgeMessageDiagnostics;
