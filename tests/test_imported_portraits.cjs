const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');

const source = readFileSync(require.resolve('../web/js/app.js'), 'utf8');
const context = {state: {identity: 'player'}};
vm.runInNewContext(
  source.slice(source.indexOf('  const esc ='), source.indexOf('  // Chat timestamp')) +
  source.slice(source.indexOf('  const importTooltip ='), source.indexOf('  const screens =')) +
  '\nthis.portraits = {avatar, partyPortrait};', context);
const {avatar, partyPortrait} = context.portraits;

const player = {id: 'player', character: 'Kestrel'};
const imported = {imported: true, sharingEnabled: false, exportedAt: '2026-12-15T12:00:00Z'};

test('only imported portraits get a badge and the sharing flag selects the finish', () => {
  assert.equal(avatar(player, 'avatar', 'K', true), '<div class="avatar">K</div>');
  assert.equal(avatar({...player, characterImport: imported}, 'party-avatar'), '<div class="party-avatar">K</div>');
  for (const surface of ['avatar', 'party-avatar']) {
    const silver = avatar({...player, characterImport: imported}, surface, 'K', true);
    assert.match(silver, new RegExp('class="' + surface + ' imported-portrait">K'));
    assert.match(silver, /class="sheet-badge" role="img" aria-label="[^"]*AI-DM sharing disabled/);
    assert.match(silver, /title="Character Sheet Imported\nExported .+\nAI-DM sharing disabled"/);
    assert.match(silver, /<svg .*aria-hidden="true"/);
    const gold = avatar({...player, characterImport: {...imported, sharingEnabled: true}}, surface, 'K', true);
    assert.match(gold, /imported-portrait shared-sheet/);
    assert.match(gold, /AI-DM sharing enabled/);
  }
});

test('approved multiclass details and missing dates work with a custom portrait and its edit button', () => {
  const markup = partyPortrait({...player, portraitUrl: '/portrait?v=2&crop=square',
    characterImport: {imported: true, sharingEnabled: true, species: 'Tortle',
      classes: [{name: 'Rogue', level: 9}, {name: 'Fighter', level: 3}]},
  });
  assert.match(markup, /<button class="portrait-button"[^>]+aria-label="Edit Kestrel name and portrait"/);
  assert.match(markup, /aria-description="Character Sheet Imported\. Level 12 Tortle Rogue 9 \/ Fighter 3\. Export date unavailable\. AI-DM sharing enabled"/);
  assert.match(markup, /<img src="\/portrait\?v=2&amp;crop=square" alt="">/);
});
