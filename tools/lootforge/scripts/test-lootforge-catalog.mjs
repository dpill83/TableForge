import assert from 'node:assert/strict';
import { test } from 'node:test';
import { onRequestGet, onRequestOptions, onRequestPatch, onRequestPut } from '../functions/api/loot-table.js';
import importer from '../site/assets/js/loot-gsb-import.js';
import {
  catalogContinuityErrors, catalogVersions, deriveCatalog, exportRevision, isEligibleReward, nextItemId,
  normalizeLootItem, readStoredCatalog, splitAttunementRequirements, validateAndNormalizeLootTable,
} from '../site/assets/js/loot-catalog.mjs';
import { seedStarterPool } from './seed-lootforge-starter.mjs';

const scroll = {
  id: 1873, name: 'Scroll of Mapping (Uncommon)', rarity: 'Uncommon', category: 'Scroll',
  rewardType: 'permanent', concreteBaseForm: 'Parchment scroll',
  rulesText: 'Read as an action to create a permanent map of the surrounding mile.',
  attunement: { required: false }, value: 0,
};
const legacy = { id: 5, name: 'Old Item', rarity: 'Common', category: 'Wondrous Item', value: 35 };
const clone = (value) => JSON.parse(JSON.stringify(value));

/** In-memory R2 bucket with conditional writes and custom metadata. */
function memoryBucket(initial) {
  const objects = new Map();
  let version = 0;
  const store = (key, text, customMetadata = {}) => {
    version++;
    objects.set(key, { text, customMetadata, httpEtag: '"' + key + '-' + version + '"' });
    return { httpEtag: objects.get(key).httpEtag, customMetadata };
  };
  if (initial !== undefined) store('loot-table.json', JSON.stringify(initial));
  const view = (record, range) => record && {
    httpEtag: record.httpEtag,
    customMetadata: record.customMetadata,
    size: Buffer.byteLength(record.text),
    text: async () => record.text,
    get body() {
      if (!range) return record.text;
      return new Response(Buffer.from(record.text).subarray(-range.suffix)).body;
    },
  };
  return {
    objects,
    store,
    head: async (key) => view(objects.get(key)),
    get: async (key, { onlyIf, range } = {}) => {
      const record = objects.get(key);
      const match = onlyIf?.get('If-Match');
      if (record && match && match !== '*' && match !== record.httpEtag) {
        return { httpEtag: record.httpEtag, customMetadata: record.customMetadata };
      }
      return view(record, range);
    },
    put: async (key, text, { onlyIf, customMetadata } = {}) => {
      if (text instanceof Blob) text = await text.text();
      const match = onlyIf?.get('If-Match');
      if (match && match !== objects.get(key)?.httpEtag) return null;
      if (onlyIf?.get('If-None-Match') === '*' && objects.has(key)) return null;
      return store(key, text, customMetadata);
    },
  };
}

function api(bucket) {
  const env = { LOOT_TABLE_BUCKET: bucket };
  const get = (query = '', headers = {}) => onRequestGet({
    env, request: new Request('https://example.com/api/loot-table' + query, { headers }),
  });
  const write = (handler, method, data, match) => handler({
    env,
    request: new Request('https://example.com/api/loot-table', {
      method, headers: match === undefined ? {} : { 'If-Match': match }, body: JSON.stringify(data),
    }),
  });
  const read = async (query) => {
    const response = await get(query);
    return { response, body: await response.json(), tag: response.headers.get('LootForge-ETag') };
  };
  const put = (data, match) => write(onRequestPut, 'PUT', data, match);
  const patch = (data, match) => write(onRequestPatch, 'PATCH', data, match);
  return { get, put, patch, read };
}

const baseCatalog = () => ({ items: [clone(legacy), clone(scroll), { ...clone(scroll), id: 201, name: 'Sealed Map', archived: true }] });

test('catalog cards include distinct rules and show copied legacy text only once', () => {
  const rulesText = 'You can breathe underwater while wearing this ring.';
  assert.equal(importer.itemBodyText({ description: 'A silver ring.', rulesText, properties: ['Silver'] }),
    'A silver ring.\n\nRules text\n' + rulesText + '\n\nSilver');
  assert.equal(importer.itemBodyText({ rulesText }), 'Rules text\n' + rulesText);
  assert.equal(importer.itemBodyText({ description: rulesText, rulesText }), rulesText);
  assert.equal(importer.itemBodyText({ description: 'A silver ring.', properties: ['Silver'] }),
    'A silver ring.\n\nSilver');
});

test('legacy and classified imports preserve IDs and contract fields across export', async () => {
  const doc = { items: [{ ...legacy, id: 7, name: 'Other Item' }] };
  const archived = {
    ...scroll, id: 301, name: 'Sealed Map Scroll', archived: true,
    attunement: { required: true, prerequisite: 'Spellcaster' }, value: 123.5,
    specialRevealConditions: 'Identify does not reveal the curse.',
  };
  const merge = (payload) => importer.mergeImportIntoDoc(doc, payload, normalizeLootItem);
  const input = [legacy, scroll, archived, { ...legacy, id: undefined, name: 'New Item' }];
  assert.deepEqual(
    (({ ok, added, updated, unchanged, skipped }) => ({ ok, added, updated, unchanged, skipped }))(merge({ items: input })),
    { ok: true, added: 4, updated: 0, unchanged: 0, skipped: 0 },
  );
  assert.deepEqual(doc.items.map((item) => item.id), [7, 5, 1873, 301, 1874]);
  assert.equal(doc.items[1].rewardType, 'unclassified');
  const { data } = validateAndNormalizeLootTable(doc);
  const versions = await catalogVersions(data.items);
  assert.deepEqual(await catalogVersions([...data.items].reverse()), versions);
  const exported = JSON.parse(JSON.stringify({ ...versions, items: data.items }));
  const reimport = { items: [] };
  assert.equal(importer.mergeImportIntoDoc(reimport, exported, normalizeLootItem).added, 5);
  assert.deepEqual(reimport.items.find((item) => item.id === 301), { ...archived, tier: 2 });
  assert.deepEqual(await catalogVersions(reimport.items), versions);
  assert.equal(merge({ items: [{ ...legacy, name: 'Conflicting Item' }] }).ok, false);
  assert.equal(doc.items.length, 5);
});

test('catalog validation rejects invalid fields and incomplete classified items', () => {
  for (const fields of [
    { rewardType: ['permanent'] }, { rewardType: 'maybe' }, { value: -5 }, { value: '' },
    { name: 'Weapon +2', concreteBaseForm: 'Weapon +2' }, { concreteBaseForm: null },
    { rulesText: 'TBD' }, { rulesText: 'See DMG p. 201.' }, { attunement: null },
    { attunement: { required: 'no' } }, { attunement: { required: false, prerequisite: 'Wizard' } },
    { attunement: { required: true }, requirements: 'Requires Attunement by a Spellcaster' },
    { id: null }, { specialRevealConditions: true }, { attunement: 'yes' },
  ]) {
    assert.equal(validateAndNormalizeLootTable({ items: [{ ...scroll, ...fields }] }).ok, false,
      JSON.stringify(fields));
  }
});

test('eligibility refuses generic names, placeholder text and conflicting attunement', () => {
  const rejected = [
    { name: 'Shield, +2' }, { name: '+2 Shield' }, { name: 'Shield +1' }, { name: 'Armor +1' },
    { name: 'Spell Scroll (1st Level)' }, { name: 'Spell Scroll (3rd-level)' }, { name: 'Spell Scroll (Level 1)' },
    { name: 'Armor of Resistance (Any)' }, { name: 'Any Weapon' },
    { rulesText: 'x' }, { rulesText: '...' }, { rulesText: 'Placeholder' }, { rulesText: 'lorem ipsum' },
    { rulesText: 'See DMG.\nmore' }, { rulesText: 'Refer to the source book for the full rules text.' },
    { rulesText: 'Grants a bonus, exact wording TBD by the reviewer.' }, { rulesText: 'Too short to use.' },
    { concreteBaseForm: 'x' }, { concreteBaseForm: 'Asdf' }, { concreteBaseForm: 'Shield' }, { concreteBaseForm: 'Wand' },
    { concreteBaseForm: 'Armor (any medium)' },
    { requirements: '(Requires Attunement)', attunement: { required: false } },
    { requirements: 'Wondrous item, rare (requires attunement by a wizard)', attunement: { required: true } },
  ];
  for (const fields of rejected) {
    assert.ok(normalizeLootItem({ ...scroll, ...fields }).errors, JSON.stringify(fields));
  }
  const accepted = [
    { name: 'Spell Scroll of Fireball' }, { name: 'Weapon of Warning' },
    { rulesText: 'See Invisibility is cast from the scroll as an action by its reader.' },
    { requirements: 'Does not require attunement' },
    { requirements: '(requires attunement by a wizard)', attunement: { required: true, prerequisite: 'Wizard' } },
  ];
  for (const fields of accepted) {
    const result = normalizeLootItem({ ...scroll, ...fields });
    assert.ok(result.item && isEligibleReward(result.item), JSON.stringify(fields) + ' ' + result.errors);
  }
  // Live rows 1388, 3204 and 3664 cannot be classified under their generic names.
  for (const name of ['Shield, +1', 'Shield, +2', 'Shield, +3']) {
    assert.ok(normalizeLootItem({ ...scroll, name, concreteBaseForm: 'Steel heater shield' }).errors, name);
  }
});

test('the armor variant accepts a plain item form and reports the fields that need work', () => {
  const armor = {
    ...legacy, name: 'Armor of Acid Resistance, Breastplate', category: 'Armor', rarity: 'Rare',
    rewardType: 'permanent', attunement: { required: true },
  };
  const rejected = normalizeLootItem({ ...armor, concreteBaseForm: '', rulesText: 'Asdf' });
  assert.deepEqual(Object.keys(rejected.fieldErrors), ['concreteBaseForm', 'rulesText']);
  assert.match(rejected.fieldErrors.concreteBaseForm, /Breastplate/);
  const accepted = normalizeLootItem({
    ...armor, concreteBaseForm: 'Breastplate',
    rulesText: 'While wearing this armor, you have resistance to acid damage.',
  });
  assert.ok(isEligibleReward(accepted.item));
});

test('the editor can turn legacy attunement requirements into one structured answer', () => {
  assert.deepEqual(splitAttunementRequirements('requires attunement'), {
    attunement: { required: true }, other: '',
  });
  assert.deepEqual(splitAttunementRequirements('(Requires Attunement by a Spellcaster); Knows Dwarven'), {
    attunement: { required: true, prerequisite: 'Spellcaster' }, other: 'Knows Dwarven',
  });
  assert.deepEqual(splitAttunementRequirements('Does not require attunement.'), {
    attunement: { required: false }, other: '',
  });
  assert.deepEqual(splitAttunementRequirements('Language: Common'), {
    attunement: null, other: 'Language: Common',
  });
});

test('eligibleRevision tracks only eligible items, and filtered exports get exportRevision', async () => {
  const items = baseCatalog().items.map((raw) => normalizeLootItem(raw).item);
  const before = await catalogVersions(items);
  const edit = async (change) => catalogVersions(items.map((item) => change(clone(item))));

  const unclassified = await edit((item) => (item.id === 5 ? { ...item, description: 'Edited' } : item));
  assert.equal(unclassified.eligibleRevision, before.eligibleRevision);
  assert.notEqual(unclassified.contentRevision, before.contentRevision);
  const archivedEdit = await edit((item) => (item.id === 201 ? { ...item, value: 99 } : item));
  assert.equal(archivedEdit.eligibleRevision, before.eligibleRevision);

  for (const change of [
    (item) => ({ ...item, rulesText: item.rulesText + ' It glows faintly.' }),
    (item) => ({ ...item, archived: true }),
    (item) => ({ ...item, rewardType: 'unclassified' }),
    (item) => ({ ...item, rewardType: 'consumable' }),
  ]) {
    const after = await edit((item) => (item.id === 1873 ? change(item) : item));
    assert.notEqual(after.eligibleRevision, before.eligibleRevision);
  }
  const reordered = await catalogVersions(items.map((item) => Object.fromEntries(Object.entries(item).reverse())).reverse());
  assert.deepEqual(reordered, before);
  assert.notEqual(await exportRevision(items.slice(0, 2)), before.contentRevision);
});

test('ID continuity refuses removal, renames and reuse; archive is allowed', () => {
  const items = baseCatalog().items;
  const without = (id) => items.filter((item) => item.id !== id);
  assert.deepEqual(catalogContinuityErrors(items, items), []);
  assert.deepEqual(catalogContinuityErrors(items, items.map((item) => ({ ...item, archived: true }))), []);
  assert.deepEqual(catalogContinuityErrors(items, items.map((item) => ({ ...item, name: ' ' + item.name.toUpperCase() }))), []);
  assert.match(catalogContinuityErrors(items, without(5))[0], /ID 5 .* removed/);
  assert.match(catalogContinuityErrors(items, items.map((item) => (item.id === 5 ? { ...item, name: 'New Name' } : item)))[0],
    /ID 5 was renamed/);
  // 1873 is the top ID: deleting it and adding a new item must not reuse it.
  const mark = nextItemId(items);
  assert.equal(mark, 1874);
  assert.match(catalogContinuityErrors(without(1873), [...without(1873), { ...legacy, id: 1873, name: 'Reuse' }], mark)[0],
    /ID 1873 was used before/);
  assert.match(catalogContinuityErrors(items, [...items, { ...legacy, id: 6, name: 'Gap' }], mark)[0], /ID 6 was used before/);
  assert.deepEqual(catalogContinuityErrors(items, [...items, { ...legacy, id: 1874, name: 'Fresh' }], mark), []);
  assert.equal(nextItemId(without(1873), { nextId: mark }), 1874);
});

test('import updates existing IDs, reports skips, and never reuses a deleted ID', () => {
  const doc = { items: baseCatalog().items.map((raw) => normalizeLootItem(raw).item), meta: { nextId: 5000 } };
  const merge = (items) => importer.mergeImportIntoDoc(doc, { items }, normalizeLootItem);

  const changed = { ...clone(scroll), rulesText: scroll.rulesText + ' Updated wording here.' };
  const result = merge([changed, clone(legacy), { ...legacy, id: undefined }, { ...legacy, id: undefined, name: 'Brand New' }]);
  assert.equal(result.ok, true);
  assert.deepEqual([result.added, result.updated, result.unchanged, result.skipped], [1, 1, 1, 1]);
  assert.deepEqual(result.updatedIds, [1873]);
  assert.deepEqual(result.skippedNames, ['Old Item']);
  assert.equal(doc.items.find((item) => item.id === 1873).rulesText, changed.rulesText);
  assert.equal(doc.items.find((item) => item.name === 'Brand New').id, 5000, 'new IDs start at meta.nextId');
  assert.equal(doc.meta.nextId, 5001);

  assert.match(merge([{ ...legacy, id: 42, name: 'Ghost' }]).error, /ID 42 was used before/);
  assert.match(merge([clone(legacy), clone(legacy)]).error, /more than once/);
  assert.match(merge([{ ...legacy, name: 'Renamed' }]).error, /belongs to "Old Item"/);
  assert.match(merge([{ ...legacy, attunement: 'yes' }]).errors[0], /attunement\.required/);
  assert.match(merge([{ ...legacy, rewardType: 'mythic' }]).errors[0], /invalid reward type/);
});

test('one invalid stored row does not break reads', async () => {
  const catalog = baseCatalog();
  catalog.items.push({ id: 400, name: 'Broken', rarity: 'Common', category: 'Potion', value: -1 }, 'not an object');
  const stored = readStoredCatalog(catalog);
  assert.equal(stored.warnings.length, 2);
  assert.equal(stored.items.length, 5);

  const { read } = api(memoryBucket(catalog));
  for (const query of ['', '?view=rewards']) {
    const { response, body } = await read(query);
    assert.equal(response.status, 200, query);
    assert.deepEqual(body.eligibleItems.map((item) => item.id), [1873], query);
    assert.deepEqual(body.warnings.map((warning) => warning.id), [400, null], query);
  }
  const full = (await read('')).body;
  assert.equal(full.items.length, 5, 'invalid rows stay in items unchanged');
  assert.deepEqual(full.items[3], catalog.items[3]);
});

test('PUT requires a current If-Match and refuses ID changes', async () => {
  const bucket = memoryBucket(baseCatalog());
  const { put, read } = api(bucket);
  const { body: initial, tag } = await read('');

  assert.equal((await put(initial)).status, 428);
  assert.equal((await put(initial, '*')).status, 412);
  assert.equal((await put(initial, '"stale"')).status, 412);

  const dropped = { ...initial, items: initial.items.filter((item) => item.id !== 201) };
  const drop = await put(dropped, tag);
  assert.equal(drop.status, 409);
  assert.match((await drop.json()).errors[0], /ID 201 .* removed/);

  const renamed = clone(initial);
  renamed.items[0].name = 'Totally Different';
  assert.equal((await put(renamed, tag)).status, 409);

  const reused = clone(initial);
  reused.items.push({ ...legacy, id: 6, name: 'Gap Filler' });
  assert.equal((await put(reused, tag)).status, 409);
  assert.equal(bucket.objects.get('loot-table.json').httpEtag, tag, 'refused saves wrote nothing');

  const archived = clone(initial);
  archived.items[1].archived = true;
  const ok = await put(archived, tag);
  assert.equal(ok.status, 200);
  const receipt = await ok.json();
  assert.equal(receipt.nextId, 1874);
  assert.equal(receipt.eligibleRevision, (await catalogVersions([], [])).eligibleRevision);
  assert.equal((await put(initial, tag)).status, 412, 'the old tag is now stale');
});

test('a stale PUT fails before parsing the proposed catalog', async () => {
  const bucket = memoryBucket(baseCatalog());
  const request = new Request('https://example.com/api/loot-table', {
    method: 'PUT', headers: { 'If-Match': '"stale"' }, body: 'not JSON',
  });
  const response = await onRequestPut({ env: { LOOT_TABLE_BUCKET: bucket }, request });
  assert.equal(response.status, 412);
  assert.equal(request.bodyUsed, false);
  assert.equal(bucket.objects.size, 1, 'no catalog or rewards write');
});

test('deleting the top ID through the API still never reuses it', async () => {
  const bucket = memoryBucket(baseCatalog());
  const { put, read } = api(bucket);
  let { body, tag } = await read('');
  body.items.push({ ...legacy, id: 1874, name: 'Top Item' });
  assert.equal((await put(body, tag)).status, 200);
  ({ body, tag } = await read(''));
  assert.equal(body.meta.nextId, 1875);

  // Hard-deleting the top ID is refused; archiving is the only way out.
  const deleted = { ...body, items: body.items.filter((item) => item.id !== 1874) };
  assert.equal((await put(deleted, tag)).status, 409);

  // A catalog hard-deleted by older code keeps its mark: the freed ID cannot be taken again.
  bucket.store('loot-table.json', JSON.stringify(deleted));
  ({ body, tag } = await read(''));
  assert.equal(body.meta.nextId, 1875, 'mark survives the missing top item');
  body.items.push({ ...legacy, id: 1874, name: 'Reused Top' });
  const reuse = await put(body, tag);
  assert.equal(reuse.status, 409);
  assert.match((await reuse.json()).errors[0], /ID 1874 was used before/);
  body.items[body.items.length - 1].id = 1875;
  assert.equal((await put(body, tag)).status, 200);
  assert.equal((await read('')).body.meta.nextId, 1876);
});

test('reads serve versions, the rewards view, caching headers, 304s and CORS', async () => {
  // A stale chest index: saves must pass it through, not rebuild it.
  const legacyByTier = { 0: [9], 2: [1873] };
  const bucket = memoryBucket({ ...baseCatalog(), by_tier: legacyByTier });
  const { get, put, read } = api(bucket);

  const legacyRead = await read('');
  assert.equal(legacyRead.response.status, 200);
  assert.equal(legacyRead.response.headers.get('Access-Control-Allow-Origin'), '*');
  assert.match(legacyRead.response.headers.get('Access-Control-Expose-Headers'), /LootForge-ETag/);
  assert.equal(legacyRead.response.headers.get('Cache-Control'), 'public, max-age=60, stale-while-revalidate=300');
  assert.equal(legacyRead.body.schemaVersion, 1);
  assert.match(legacyRead.body.contentRevision, /^[a-f\d]{64}$/);
  assert.match(legacyRead.body.eligibleRevision, /^[a-f\d]{64}$/);
  assert.deepEqual(legacyRead.body.eligibleItems.map((item) => item.id), [1873]);
  for (const key of ['items', 'meta', 'by_tier', 'schemaVersion', 'contentRevision', 'eligibleItems']) {
    assert.ok(key in legacyRead.body, 'full response keeps ' + key);
  }
  const preflight = await onRequestOptions();
  assert.equal(preflight.status, 204);
  assert.match(preflight.headers.get('Access-Control-Allow-Methods'), /GET/);

  // Save, then both views come from what PUT stored.
  const edited = clone(legacyRead.body);
  edited.items[0].value = 40;
  const save = await put(edited, legacyRead.tag);
  assert.equal(save.status, 200);
  const receipt = await save.json();
  assert.ok(Number(bucket.objects.get('loot-table.json').customMetadata.rewardsBytes) > 0);

  const full = await read('');
  assert.equal(full.body.contentRevision, receipt.contentRevision);
  assert.equal(full.body.eligibleRevision, legacyRead.body.eligibleRevision, 'unclassified edit keeps eligibleRevision');
  assert.notEqual(full.body.contentRevision, legacyRead.body.contentRevision);
  assert.equal(full.body.meta.total, 3);
  assert.deepEqual(full.body.by_tier, legacyByTier, 'by_tier is passed through unchanged');

  // A save without by_tier keeps the stored index.
  const { by_tier: _omitted, ...withoutByTier } = clone(full.body);
  const keep = await put(withoutByTier, full.tag);
  assert.equal(keep.status, 200);
  const kept = await read('');
  assert.deepEqual(kept.body.by_tier, legacyByTier, 'a save without by_tier keeps the stored one');

  const rewards = await read('?view=rewards');
  assert.equal(rewards.response.status, 200);
  assert.deepEqual(Object.keys(rewards.body).sort(),
    ['contentRevision', 'eligibleItems', 'eligibleRevision', 'schemaVersion', 'warnings']);
  assert.deepEqual(rewards.body.eligibleItems, full.body.eligibleItems);
  assert.equal(rewards.body.eligibleRevision, receipt.eligibleRevision);

  for (const query of ['', '?view=rewards']) {
    const first = await get(query);
    const etag = first.headers.get('ETag');
    const again = await get(query, { 'If-None-Match': 'W/' + etag });
    assert.equal(again.status, 304, query);
    assert.equal(again.headers.get('Access-Control-Allow-Origin'), '*');
  }
  assert.equal((await get('?view=everything')).status, 400);

  // An old stand-alone rewards cache does not affect the current snapshot.
  bucket.store('loot-rewards.json', JSON.stringify({ eligibleItems: [] }), { derivation: '2', sourceEtag: '"old"' });
  assert.deepEqual((await read('?view=rewards')).body.eligibleItems.map((item) => item.id), [1873]);
});

test('four-row PATCH updates the stored catalog and rewards atomically', async () => {
  const items = Array.from({ length: 4000 }, (_, id) => ({
    ...scroll, id, tier: 2, name: 'Map ' + id, description: 'An old chart with handwritten notes — ' + 'x'.repeat(600),
  }));
  // Exercise nested IDs and delimiter-like text in imported fields.
  items[3].source = { id: 203, text: 'Imported },{"name":"fragment' };
  const persisted = await deriveCatalog({ items, by_tier: { 2: [4] } });
  const bucket = memoryBucket();
  const original = bucket.store('loot-table.json', JSON.stringify(persisted), { derivation: String(persisted.derivation) });
  const { get, patch, read } = api(bucket);
  assert.deepEqual((await read('?view=rewards')).body.eligibleItems, items, 'reads a current snapshot without range metadata');
  assert.equal((await get('?view=rewards', { 'If-None-Match': (await get('?view=rewards')).headers.get('ETag') })).status, 304);

  const edits = [
    { ...items[0], archived: true },
    { ...items[203], rulesText: 'Read the map to see the nearest sheltered path.' },
    { ...items[204], archived: true },
    { ...items[3999], archived: true },
  ];
  const result = await patch({ items: edits }, original.httpEtag);
  assert.equal(result.status, 200);
  const receipt = await result.json();
  assert.equal(receipt.itemCount, items.length);
  assert.notEqual(receipt.eligibleRevision, persisted.eligibleRevision);
  const expected = items.map((item) => edits.find((edit) => edit.id === item.id) ?? item);
  const full = await read('');
  assert.deepEqual(full.body.items, expected);
  assert.deepEqual(full.body.by_tier, persisted.by_tier);
  const rewards = await read('?view=rewards');
  assert.equal(rewards.tag, full.tag);
  assert.deepEqual(rewards.body.eligibleItems, expected.filter(isEligibleReward));

  assert.equal((await patch({ items: edits }, original.httpEtag)).status, 412);
  assert.equal((await patch({ items: [{ ...edits[1], name: 'Different name' }] }, full.tag)).status, 409);
  assert.equal((await patch({ items: [edits[1], edits[1]] }, full.tag)).status, 400);
  assert.equal((await patch({ items: [{ ...edits[1], rulesText: 'TBD' }] }, full.tag)).status, 400);
  const noChange = await patch({ items: edits }, full.tag);
  assert.equal(noChange.headers.get('LootForge-ETag'), full.tag);
  const archivedEdit = await patch({ items: [{ ...edits[0], value: 80 }] }, full.tag);
  assert.equal((await archivedEdit.json()).eligibleRevision, receipt.eligibleRevision);
});

test('PATCH adds items without changing the chest index and respects the ID floor', async () => {
  const persisted = await deriveCatalog({ ...baseCatalog(), meta: { nextId: 2000 }, by_tier: { 2: [1873] } });
  const bucket = memoryBucket();
  const original = bucket.store('loot-table.json', JSON.stringify(persisted), { derivation: String(persisted.derivation) });
  const { patch, read } = api(bucket);
  const newReward = { ...scroll, id: 2000, name: 'Another Map', rarity: 'Rare' };
  assert.equal((await patch({ items: [{ ...newReward, id: 1999 }] }, original.httpEtag)).status, 409);
  assert.equal((await patch({ items: [newReward] }, original.httpEtag)).status, 200);
  const full = await read('');
  assert.equal(full.body.meta.nextId, 2001);
  assert.ok(full.body.meta.rarities.includes('Rare'));
  assert.deepEqual(full.body.by_tier, { 2: [1873] });
  assert.deepEqual((await read('?view=rewards')).body.eligibleItems.map(({ id }) => id), [1873, 2000]);
});

test('starter pool update changes only the reviewed wording and keeps IDs, names and values', async () => {
  const forms = { 3164: 'Vial of fire-resistance potion', 3227: 'Handheld wand', 3633: 'Finger ring', 3743: 'Handheld wand' };
  const rows = [
    [846, 'Boots of Elvenkind', 'Uncommon', 'permanent'], [1873, 'Scroll of Mapping (Uncommon)', 'Uncommon', 'permanent'],
    [3046, 'Cloak of Protection', 'Uncommon', 'permanent'], [3085, 'Goggles of Night', 'Uncommon', 'permanent'],
    [3227, 'Wand of Magic Missiles', 'Uncommon', 'permanent'], [797, 'Amulet of Health', 'Rare', 'permanent'],
    [856, 'Bracers of Defense', 'Rare', 'permanent'], [3377, 'Cape of the Mountebank', 'Rare', 'permanent'],
    [3633, 'Ring of Protection', 'Rare', 'permanent'], [3743, 'Wand of Paralysis', 'Rare', 'permanent'],
    [154, 'Potion of Healing', 'Common', 'consumable'], [2681, 'Bead of Nourishment', 'Common', 'consumable'],
    [2682, 'Bead of Refreshment', 'Common', 'consumable'], [2853, 'Potion of Climbing', 'Common', 'consumable'],
    [2854, 'Potion of Comprehension', 'Common', 'consumable'], [1465, 'Potion of Fire Breath', 'Uncommon', 'consumable'],
    [1466, 'Potion of Healing (Greater)', 'Uncommon', 'consumable'], [3164, 'Potion of Fire Resistance', 'Uncommon', 'consumable'],
    [3166, 'Potion of Growth', 'Uncommon', 'consumable'], [3175, 'Potion of Water Breathing', 'Uncommon', 'consumable'],
  ];
  // Unclassified rows: the first run classifies them.
  const fresh = rows.map(([id, name, rarity], index) => ({ id, name, rarity, category: 'Wondrous Item', value: index * 10 }));
  const seeded = seedStarterPool({ items: fresh });
  assert.equal(seeded.items.filter(isEligibleReward).length, 20);
  for (const item of seeded.items) {
    const before = fresh.find((row) => row.id === item.id);
    assert.deepEqual([item.id, item.name, item.value], [before.id, before.name, before.value]);
  }
  // Rows carrying the first review's form are moved to the new wording.
  const firstReview = seeded.items.map((item) => (forms[item.id] ? { ...item, concreteBaseForm: forms[item.id] } : item));
  const updated = seedStarterPool({ items: firstReview });
  assert.equal(updated.items.find((item) => item.id === 3164).concreteBaseForm, 'Stoppered glass vial of warm, ember-red liquid');
  assert.notEqual(updated.items.find((item) => item.id === 3227).concreteBaseForm,
    updated.items.find((item) => item.id === 3743).concreteBaseForm);
  assert.match(updated.items.find((item) => item.id === 3227).rulesText, /1d4 \+ 1 Force/);
  assert.match(updated.items.find((item) => item.id === 3377).rulesText, /500 feet.*willing creature/);
  // A later editor review is never overwritten.
  const later = seeded.items.map((item) => (item.id === 846 ? { ...item, concreteBaseForm: 'Pair of grey felt boots' } : item));
  assert.throws(() => seedStarterPool({ items: later }), /later review/);

  const derived = await deriveCatalog({ items: updated.items });
  assert.equal(derived.eligibleItems.length, 20);
});

test('nonmagical is a reviewed type that saves, imports and exports, and never enters the pool', async () => {
  // A plain mundane item needs no magic-reward fields.
  const rope = { id: 1874, name: 'Hempen Rope (50 feet)', rarity: 'Mundane', category: 'Adventuring Gear',
    value: 1, rewardType: 'nonmagical' };
  const normalized = normalizeLootItem(rope);
  assert.ok(normalized.item, String(normalized.errors));
  assert.equal(normalized.item.rewardType, 'nonmagical');
  assert.equal(isEligibleReward(normalized.item), false);
  // Even a complete record is excluded once marked non-magical.
  const complete = normalizeLootItem({ ...scroll, rewardType: 'nonmagical' }).item;
  assert.equal(isEligibleReward(complete), false);
  // Unknown values are still refused.
  for (const rewardType of ['Nonmagical', 'non-magical', 'mundane', '', null]) {
    assert.equal(validateAndNormalizeLootTable({ items: [{ ...rope, rewardType }] }).ok, false, String(rewardType));
  }

  // Save: reclassifying an unclassified item leaves the pool and eligibleRevision alone.
  const bucket = memoryBucket(baseCatalog());
  const { put, read } = api(bucket);
  const before = await read('');
  const edited = clone(before.body);
  edited.items.find((item) => item.id === 5).rewardType = 'nonmagical';
  edited.items.push(rope);
  const save = await put(edited, before.tag);
  assert.equal(save.status, 200, await save.clone().text());
  const receipt = await save.json();
  assert.equal(receipt.eligibleRevision, before.body.eligibleRevision);
  assert.notEqual(receipt.contentRevision, before.body.contentRevision);
  const after = await read('');
  assert.equal(after.body.items.find((item) => item.id === 5).rewardType, 'nonmagical');
  assert.deepEqual(after.body.eligibleItems.map((item) => item.id), [1873]);
  const rewards = await read('?view=rewards');
  assert.deepEqual(rewards.body.eligibleItems.map((item) => item.id), [1873]);
  assert.equal(rewards.body.eligibleRevision, before.body.eligibleRevision);
  // Save validation still rejects an unknown value.
  const bad = clone(after.body);
  bad.items[0].rewardType = 'magic';
  assert.equal((await put(bad, after.tag)).status, 400);

  // Export, then import: new rows are added, an existing ID is updated in place.
  const versions = await catalogVersions(after.body.items);
  assert.equal(versions.eligibleRevision, before.body.eligibleRevision);
  const exported = JSON.parse(JSON.stringify({ ...versions, items: after.body.items }));
  const fresh = { items: [] };
  assert.equal(importer.mergeImportIntoDoc(fresh, exported, normalizeLootItem).added, after.body.items.length);
  assert.deepEqual(await catalogVersions(fresh.items), versions);
  assert.equal(fresh.items.find((item) => item.id === 1874).rewardType, 'nonmagical');

  const existing = { items: baseCatalog().items.map((raw) => normalizeLootItem(raw).item) };
  const update = importer.mergeImportIntoDoc(existing, { items: [{ ...legacy, rewardType: 'nonmagical' }] }, normalizeLootItem);
  assert.equal(update.ok, true);
  assert.equal(update.updated, 1);
  assert.equal(existing.items.find((item) => item.id === 5).rewardType, 'nonmagical');
  assert.equal(importer.mergeImportIntoDoc(existing, { items: [{ ...legacy, rewardType: 'mundane' }] }, normalizeLootItem).ok, false);
});
