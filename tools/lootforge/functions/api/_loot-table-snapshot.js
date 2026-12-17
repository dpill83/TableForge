import {
  DERIVATION_VERSION, SCHEMA_VERSION, buildCatalogMeta, canonicalJson,
  catalogContinuityErrors, isEligibleReward,
} from '../../site/assets/js/loot-catalog.mjs';

// Fast path for compact JSON written by this API. Match whole objects in native
// regexp code so large strings (including embedded images) stay in the snapshot.
// Deeply nested or older snapshots can still use the normal JSON reader.
function objectMatcher() {
  const string = '"[^"\\\\]*(?:\\\\[\\s\\S][^"\\\\]*)*"';
  const scalar = `(?:${string}|[^"{}\\[\\]])`;
  let value = scalar;
  for (let depth = 0; depth < 4; depth++) {
    value = `(?:${scalar}|\\{${value}*\\}|\\[${value}*\\])`;
  }
  return new RegExp(`\\{${value}*\\}`, 'y');
}

const revisionsPattern = new RegExp(`^\\{"schemaVersion":${SCHEMA_VERSION},`
  + '"contentRevision":"([a-f0-9]{64})","eligibleRevision":"([a-f0-9]{64})",'
  + `"derivation":${DERIVATION_VERSION},"items":\\[`);

function scanRows(text, start, find, objects) {
  let end = start;
  const matches = new Map();
  let candidate;
  if (find) {
    find.lastIndex = start;
    candidate = find.exec(text);
  }
  if (text[end] !== ']') {
    for (;;) {
      objects.lastIndex = end;
      if (!objects.test(text)) return null;
      if (candidate && candidate.index < objects.lastIndex) {
        const item = JSON.parse(text.slice(end, objects.lastIndex));
        matches.set(item.id, { item, start: end, end: objects.lastIndex });
        do candidate = find.exec(text);
        while (candidate && candidate.index < objects.lastIndex);
      }
      end = objects.lastIndex;
      if (text[end] !== ',') break;
      end++;
    }
  }
  return text[end] === ']' ? { start, end, matches } : null;
}

export function readCompactSnapshot(text, find) {
  const prefix = revisionsPattern.exec(text);
  if (!prefix) return null;
  const objects = objectMatcher();
  const items = scanRows(text, prefix[0].length, find, objects);
  if (!items || !text.startsWith(',"meta":', items.end + 1)) return null;
  const metaStart = items.end + '],"meta":'.length;
  objects.lastIndex = metaStart;
  if (!objects.test(text)) return null;
  const metaEnd = objects.lastIndex;
  if (text.startsWith(',"by_tier":', metaEnd)) {
    objects.lastIndex += ',"by_tier":'.length;
    if (!objects.test(text)) return null;
  }
  const rewardsStart = objects.lastIndex + 1;
  const warningsStart = text.lastIndexOf(',"warnings":[');
  if (!text.startsWith(',"eligibleItems":[', rewardsStart - 1) || warningsStart < rewardsStart
      || text[warningsStart - 1] !== ']' || !text.endsWith(']}')) return null;
  return {
    items, metaStart, metaEnd, rewardsStart, warningsStart,
    contentRevision: prefix[1], eligibleRevision: prefix[2],
  };
}

export function rewardsPrefix({ contentRevision, eligibleRevision }) {
  return JSON.stringify({ schemaVersion: SCHEMA_VERSION, contentRevision, eligibleRevision }).slice(0, -1) + ',';
}

const encoder = new TextEncoder();

export function snapshotMetadata(versions, rewardsBytes) {
  return {
    derivation: String(DERIVATION_VERSION),
    contentRevision: versions.contentRevision,
    eligibleRevision: versions.eligibleRevision,
    rewardsBytes: String(rewardsBytes),
  };
}

function spliceRows(text, range, changes, append) {
  const parts = [];
  let position = range.start;
  for (const [id, { start, end }] of range.matches) {
    if (!changes.has(id)) continue;
    const replacement = changes.get(id);
    if (start > position) parts.push(text.slice(position, start - 1));
    if (replacement !== null) parts.push(JSON.stringify(replacement));
    position = end + (text[end] === ',' ? 1 : 0);
  }
  if (position < range.end) parts.push(text.slice(position, range.end));
  for (const item of append) parts.push(JSON.stringify(item));
  return parts.flatMap((part, index) => index ? [',', part] : [part]);
}

async function advanceRevision(previous, changes) {
  if (!changes.size) return previous;
  const entries = [...changes].sort(([a], [b]) => a - b);
  const digest = await crypto.subtle.digest('SHA-256', encoder.encode(previous + canonicalJson(entries)));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

export async function patchCompactSnapshot(text, edits) {
  // Match candidate IDs, then parse just those rows to confirm the top-level ID.
  const find = new RegExp(`"id":(?:${edits.map((item) => item.id).join('|')})(?=[,}])`, 'g');
  const snapshot = readCompactSnapshot(text, find);
  if (!snapshot || text.slice(snapshot.warningsStart) !== ',"warnings":[]}') return null;
  const { items } = snapshot;
  const meta = JSON.parse(text.slice(snapshot.metaStart, snapshot.metaEnd));
  const previous = [...items.matches.values()].map(({ item }) => item);
  const editsById = new Map(edits.map((item) => [item.id, item]));
  const errors = catalogContinuityErrors(previous.filter((item) => editsById.has(item.id)), edits, meta.nextId);
  if (errors.length) return { errors };

  const changes = new Map();
  const rewardChanges = new Map();
  const additions = [];
  const newRewards = [];
  const storedRewards = [];
  let rarityChanged = false;
  for (const item of edits) {
    const original = items.matches.get(item.id);
    const before = original?.item;
    if (before && canonicalJson(before) === canonicalJson(item)) continue;
    changes.set(item.id, item);
    if (!before) additions.push(item);
    if (before && before.rarity !== item.rarity) rarityChanged = true;
    const wasEligible = before && isEligibleReward(before);
    const eligible = isEligibleReward(item);
    if (wasEligible || eligible) rewardChanges.set(item.id, eligible ? item : null);
    if (!wasEligible && eligible) newRewards.push(item);
    if (wasEligible) {
      // The snapshot serializes each eligible row identically in both arrays.
      // If the same JSON also occurs inside another row, use the regular reader.
      const source = text.slice(original.start, original.end);
      const start = text.indexOf(source, snapshot.rewardsStart);
      if (start < 0 || text.indexOf(source, start + 1) !== -1) return null;
      storedRewards.push([item.id, { start, end: start + source.length }]);
    }
  }
  if (meta.total + additions.length > 50000) return { tooManyItems: true };
  const [contentRevision, eligibleRevision] = await Promise.all([
    advanceRevision(snapshot.contentRevision, changes),
    advanceRevision(snapshot.eligibleRevision, rewardChanges),
  ]);
  const versions = { contentRevision, eligibleRevision };
  if (!changes.size) return { versions, meta };

  const itemsParts = spliceRows(text, items, changes, additions);
  const nextMeta = rarityChanged || additions.length
    ? buildCatalogMeta(JSON.parse('[' + itemsParts.join('') + ']'), meta) : meta;
  let tail;
  if (rewardChanges.size) {
    const rewards = {
      start: snapshot.rewardsStart + '"eligibleItems":['.length,
      end: snapshot.warningsStart - 1,
      matches: new Map(storedRewards.sort(([, a], [, b]) => a.start - b.start)),
    };
    tail = new Blob(['"eligibleItems":[', ...spliceRows(text, rewards, rewardChanges, newRewards), text.slice(rewards.end)]);
  } else tail = new Blob([text.slice(snapshot.rewardsStart)]);
  const body = new Blob([
    rewardsPrefix(versions) + '"derivation":' + DERIVATION_VERSION + ',"items":[',
    ...itemsParts,
    '],"meta":' + JSON.stringify(nextMeta) + text.slice(snapshot.metaEnd, snapshot.rewardsStart),
    tail,
  ]);
  return { body, customMetadata: snapshotMetadata(versions, tail.size), versions, meta: nextMeta };
}
