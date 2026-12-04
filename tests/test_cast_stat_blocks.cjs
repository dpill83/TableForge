const assert = require('node:assert/strict');
const { test } = require('node:test');

const castModule = import('../web/cast-viewer/app/pages/cast-normalize.js');
const statBlocks = [
    { name: 'Bone-Bound Thrall', block: 'Medium undead. AC 14.' },
    { name: 'Miran Hoffmann', block: 'Medium fiend. AC 18. HP 178.' },
];

test('cast placeholders and legacy references resolve to the authored stat block', async () => {
    const { normalizeCharacter } = await castModule;
    const villain = { name: 'Miran Hoffmann', tier: 'villain', combat: {
        statBlockRef: ' miran hoffmann ', fullStatBlock: 'See run-data.json',
    } };
    assert.equal(normalizeCharacter(villain, statBlocks).combat.fullStatBlock, statBlocks[1].block);
    assert.equal(normalizeCharacter({ name: villain.name }, statBlocks).combat.fullStatBlock, statBlocks[1].block);
    const legacy = { name: 'The Black Knight', statBlockRef: 'run-data statBlocks[1]' };
    assert.equal(normalizeCharacter(legacy, statBlocks).combat.fullStatBlock, statBlocks[1].block);
});

test('cast preserves authored inline blocks and drops unresolved placeholders', async () => {
    const { normalizeCharacter } = await castModule;
    const inline = { name: 'Miran Hoffmann', fullStatBlock: 'Medium fiend.\nAC 19.' };
    assert.equal(normalizeCharacter(inline, statBlocks).combat.fullStatBlock, inline.fullStatBlock);
    const unresolved = { name: 'Unknown', statBlockRef: 'statBlocks[2]', fullStatBlock: 'See run-data.json.' };
    assert.deepEqual(normalizeCharacter(unresolved, statBlocks).combat, { statBlockRef: 'statBlocks[2]' });
});
