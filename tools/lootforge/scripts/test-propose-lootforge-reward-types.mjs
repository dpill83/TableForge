import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import {
  proposeFromItems, proposeRewardType, proposalsToCsv, sampleHighConfidence,
} from './lootforge-reward-rules.mjs';

const LONG = 'This description is long enough to explain what the item does when a creature uses it.';

function item(overrides) {
  return {
    id: 1,
    name: 'Sample Item',
    rarity: 'Rare',
    category: 'Wondrous Item',
    rewardType: 'unclassified',
    description: LONG,
    ...overrides,
  };
}

function proposal(overrides) {
  return proposeRewardType(item(overrides));
}

test('potion, scroll, oil, dust, philter, elixir and ammunition are consumable', () => {
  const cases = [
    [item({ name: 'Java Potion', category: 'Potion' }), 'consumable: category is Potion'],
    [item({ name: 'Spell Scroll of Fireball' }), 'consumable: name is a scroll'],
    [item({ name: 'Oil of Taggit', category: 'Adventuring Gear', rarity: 'Uncommon' }), 'consumable: name is an oil'],
    [item({ name: 'Dust of Disappearance' }), 'consumable: name is a dust'],
    [item({ name: 'Philter of Love', category: 'Wondrous Item' }), 'consumable: name is a philter'],
    [item({ name: 'Elixir of Health', category: 'Wondrous Item' }), 'consumable: name is an elixir'],
    [item({ name: 'Arrow of Anchoring', category: 'Weapon', rarity: 'Uncommon' }), 'consumable: name is ammunition'],
    [item({ name: 'Blowgun Needles, +1', category: 'Weapon' }), 'consumable: name is ammunition'],
    [item({ name: '1d20 Ammunition +2', category: 'Weapon' }), 'consumable: name is ammunition'],
  ];
  for (const [row, reason] of cases) {
    const result = proposeRewardType(row);
    assert.equal(result['proposed rewardType'], 'consumable', row.name);
    assert.equal(result.confidence, 'high', row.name);
    assert.equal(result.reason, reason, row.name);
    assert.equal(result.flag, '', row.name);
  }
});

test('consumption and destruction wording needs review when the subject is uncertain', () => {
  for (const description of [
    'This vial is single use and the effect happens immediately.',
    'The bead is consumed when it dissolves on your tongue and feeds you.',
    'Drink it as a bonus action and the dose is spent at once.',
    'Once used, the item is destroyed in a flash of light and ash.',
    'The flask pours water all day and the contents are not consumed.',
    'You may cast the spell without it being consumed by the spell.',
    'The bowl produces a potion that is consumed to gain its benefit.',
    'The bead explodes on impact and is destroyed after use.',
    'The candle is destroyed after burning for four hours.',
  ]) {
    const result = proposal({ description });
    assert.equal(result['proposed rewardType'], 'needs review', description);
    assert.match(result.flag, /consumption-or-destruction/);
  }
});

test('legacy properties can prevent a confident permanent proposal', () => {
  const result = proposal({ name: 'Countdown Cutlass', properties: ['The cutlass is consumed and cannot be remade.'] });
  assert.equal(result['proposed rewardType'], 'needs review');
  assert.match(result.flag, /consumption-or-destruction/);
});

test('ring, rod, staff, wand, armor, magic weapon and plain wondrous item are permanent', () => {
  const cases = [
    [item({ name: 'Ring of Protection', category: 'Ring' }), 'permanent: category is ring'],
    [item({ name: 'Immovable Rod' }), 'permanent: category is rod'],
    [item({ name: 'Staff of the Woodlands' }), 'permanent: category is staff'],
    [item({ name: 'Quarterstaff of the Elk', category: 'Weapon' }), 'permanent: category is staff'],
    [item({ name: 'Wand of Dowsing' }), 'permanent: category is wand'],
    [item({ name: 'Armor of Invulnerability', category: 'Armor' }), 'permanent: category is armor'],
    [item({ name: 'Ring Mail', category: 'Armor' }), 'permanent: category is armor'],
    [item({ name: 'Mace, +1', category: 'Weapon', rarity: 'Uncommon' }), 'permanent: weapon with a magical bonus'],
    [item({ name: 'Alchemy Jug' }), 'permanent: wondrous item with no consumption wording'],
  ];
  for (const [row, reason] of cases) {
    const result = proposeRewardType(row);
    assert.equal(result['proposed rewardType'], 'permanent', row.name);
    assert.equal(result.confidence, 'high', row.name);
    assert.equal(result.reason, reason, row.name);
  }
});

test('mundane rarity, missing rarity and plain gear are nonmagical', () => {
  const mundane = proposal({
    name: 'Blanket', rarity: 'Mundane', category: 'Adventuring Gear',
    description: 'A wool blanket sized for one person, with no pockets or special construction.',
  });
  assert.equal(mundane['proposed rewardType'], 'nonmagical');
  assert.equal(mundane.confidence, 'high');
  assert.equal(mundane.reason, 'nonmagical: rarity is mundane');

  const none = proposal({
    name: 'Loose Coin', rarity: 'none', category: 'Treasure',
    description: 'A single worn coin with a faded portrait and a clipped edge.',
  });
  assert.equal(none.reason, 'nonmagical: rarity is none');

  const gear = proposal({
    name: 'Crowbar', rarity: 'Common', category: 'Adventuring Gear',
    description: 'Using a crowbar gives advantage on strength checks where leverage can be applied.',
  });
  assert.equal(gear['proposed rewardType'], 'nonmagical');
  assert.equal(gear.reason, 'nonmagical: plain gear with no magical effect described');
});

test('a curse forces needs review even when a permanent rule matches', () => {
  const result = proposal({
    name: 'Ring of Bad Luck',
    category: 'Ring',
    description: 'This magical ring is cursed. Once attuned, it cannot be removed until someone casts Remove Curse. The effect stays for a full day.',
  });
  assert.equal(result['proposed rewardType'], 'needs review');
  assert.equal(result.confidence, 'medium');
  assert.match(result.flag, /\bcurse\b/);
  assert.match(result.reason, /curse/);
  assert.match(result.reason, /permanent: category is ring/);
});

test('a charged wand is needs review rather than permanent', () => {
  const result = proposal({
    name: 'Wand of Magic Missiles',
    description: 'The wand holds 7 charges. Spend 1 charge to cast a dart. It regains charges at dawn and might crumble.',
  });
  assert.equal(result['proposed rewardType'], 'needs review');
  assert.equal(result.confidence, 'medium');
  assert.match(result.flag, /\bcharges\b/);
  assert.match(result.reason, /permanent: category is wand/);
});

test('sentient, artifact, legendary, short text and unparsed attunement are flagged', () => {
  const sentient = proposal({
    name: 'Talking Sword', category: 'Weapon',
    description: 'This sword is sentient and speaks its mind whenever it is drawn in a fight.',
  });
  assert.equal(sentient['proposed rewardType'], 'needs review');
  assert.match(sentient.flag, /\bsentient\b/);

  const artifact = proposal({ name: 'Eye of Vecna', description: LONG + ' It is an artifact of terrible power and unique fate.' });
  assert.match(artifact.flag, /artifact-or-legendary/);

  const legendary = proposal({ name: 'Armor +3', rarity: 'Legendary', category: 'Armor' });
  assert.equal(legendary['proposed rewardType'], 'needs review');
  assert.match(legendary.flag, /artifact-or-legendary/);

  const short = proposal({ name: 'Healing Draught', category: 'Potion', description: 'Heals you.' });
  assert.match(short.flag, /short-text/);
  assert.equal(short.confidence, 'medium');

  const attunement = proposal({
    name: 'Puzzle Ring', category: 'Ring', requirements: 'Requires attunement by ???',
  });
  assert.match(attunement.flag, /attunement-prerequisite/);
  assert.equal(attunement['proposed rewardType'], 'needs review');

  const parsed = proposal({
    name: 'Staff of Healing', requirements: 'Requires attunement by a spellcaster',
  });
  assert.equal(parsed.flag, '');
  assert.equal(parsed['proposed rewardType'], 'permanent');
});

test('archived items and already classified items are skipped', () => {
  const rows = proposeFromItems([
    item({ id: 10, archived: true, name: 'Old Potion', category: 'Potion' }),
    item({ id: 11, rewardType: 'permanent', name: 'Ring of Protection', category: 'Ring' }),
    item({ id: 12, rewardType: 'consumable', name: 'Potion of Healing', category: 'Potion' }),
    item({ id: 13, rewardType: 'nonmagical', name: 'Rope', category: 'Adventuring Gear', rarity: 'Mundane' }),
    item({ id: 14, name: 'Crowbar', category: 'Adventuring Gear', rarity: 'Common', description: 'A steel crowbar for leverage on stuck doors and crates.' }),
  ]);
  assert.deepEqual(rows.map((row) => row.id), [14]);
  assert.equal(rows[0]['current rewardType'], 'unclassified');
  assert.equal(proposeRewardType(item({ archived: true, rewardType: 'permanent' })), null);
});

test('needs review and flagged rows sort before confident proposals', () => {
  const rows = proposeFromItems([
    item({ id: 5, name: 'Alchemy Jug' }),
    item({ id: 2, name: 'Cursed Ring', category: 'Ring', description: LONG + ' This ring is cursed and bound to you.' }),
    item({ id: 9, name: 'Named Sword', category: 'Weapon', description: LONG }),
  ]);
  assert.equal(rows[0].id, 2);
  assert.equal(rows[0].flag.includes('curse'), true);
  assert.equal(rows[1]['proposed rewardType'], 'needs review');
  assert.equal(rows[1].id, 9);
  assert.equal(rows[2]['proposed rewardType'], 'permanent');
});

test('csv escapes quotes and commas, and a second pass matches the first', () => {
  const source = [
    item({ id: 3, name: 'Bob "the" sword, plus', category: 'Weapon', description: 'Just a named blade.' }),
    item({ id: 4, name: 'Potion of Flying', category: 'Potion' }),
  ];
  const first = proposalsToCsv(proposeFromItems(source));
  const second = proposalsToCsv(proposeFromItems(source));
  assert.equal(first, second);
  assert.match(first, /"Bob ""the"" sword, plus"/);
  assert.equal(sampleHighConfidence(proposeFromItems(source)).map((row) => row.id).join(),
    sampleHighConfidence(proposeFromItems(source)).map((row) => row.id).join());
});

test('the same items always produce the same sample', () => {
  const rows = proposeFromItems([
    item({ id: 1, name: 'Abacus', category: 'Adventuring Gear', rarity: 'Common', description: 'A wooden counting frame used by merchants.' }),
    item({ id: 2, name: 'Alchemy Jug' }),
    item({ id: 3, name: 'Potion of Healing', category: 'Potion' }),
    item({ id: 4, name: 'Amber', category: 'Treasure', rarity: 'Common', description: 'A polished amber stone with a leaf inside it.' }),
  ]);
  assert.deepEqual(sampleHighConfidence(rows, 3, 20261205), sampleHighConfidence(rows, 3, 20261205));
  assert.equal(new Set(sampleHighConfidence(rows, 3, 20261205).map((row) => row.confidence)).size, 1);
});

test('catalog review regressions are never confident permanent or consumable proposals', () => {
  const doc = JSON.parse(readFileSync(new URL('../site/loot-table.json', import.meta.url), 'utf8'));
  const items = Array.isArray(doc) ? doc : doc.items;
  for (const id of [1013, 1346, 874, 792, 863]) {
    const source = items.find((row) => row.id === id);
    assert.ok(source, 'catalog fixture ' + id);
    assert.equal(proposeRewardType(source)['proposed rewardType'], 'needs review', source.name);
  }
});
