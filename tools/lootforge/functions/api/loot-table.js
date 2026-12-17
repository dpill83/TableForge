/**
 * GET/PATCH/PUT /api/loot-table — global loot table in R2 (loot-table.json).
 *
 * PUT is unauthenticated by design for now (two trusted users). It is protected
 * against accidents instead: If-Match is required, existing IDs must survive
 * with their names, and IDs are never reused.
 *
 * GET serves the full catalog. GET ?view=rewards serves only the versions and
 * eligibleItems. Versions and the eligible list are computed when the catalog
 * is saved, and recomputed on read only for catalogs stored by older code.
 */

import {
  DERIVATION_VERSION,
  SCHEMA_VERSION,
  catalogContinuityErrors,
  deriveCatalog,
  nextItemId,
  readStoredCatalog,
  rewardsView,
  validateAndNormalizeLootTable,
} from '../../site/assets/js/loot-catalog.mjs';
import { patchCompactSnapshot, readCompactSnapshot, rewardsPrefix, snapshotMetadata } from './_loot-table-snapshot.js';

const R2_KEY = 'loot-table.json';
const STORAGE_ETAG_HEADER = 'LootForge-ETag';
const READ_CACHE = 'public, max-age=60, stale-while-revalidate=300';

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, PATCH, PUT, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, If-Match, If-None-Match',
  'Access-Control-Expose-Headers': 'ETag, ' + STORAGE_ETAG_HEADER,
};

function withCors(headers = {}) {
  return { ...CORS, ...headers };
}

function json(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: withCors({ 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...headers }),
  });
}

const bareTag = (tag) => String(tag || '').trim().replace(/^W\//, '');

function matchesNoneMatch(request, etag) {
  const header = request?.headers?.get('If-None-Match');
  if (!header) return false;
  return header.split(',').some((tag) => tag.trim() === '*' || bareTag(tag) === bareTag(etag));
}

// The representation tag changes when the stored object or the derivation changes.
const fullEtag = (storageEtag) => '"' + bareTag(storageEtag).replace(/"/g, '') + '-d' + DERIVATION_VERSION + '"';
const rewardsEtag = (view) => '"rw' + DERIVATION_VERSION + '-' + view.contentRevision.slice(0, 20)
  + view.eligibleRevision.slice(0, 20) + '"';

function readHeaders(etag, storageEtag) {
  return { ETag: etag, [STORAGE_ETAG_HEADER]: storageEtag, 'Cache-Control': READ_CACHE };
}

function notModified(etag, storageEtag) {
  return new Response(null, { status: 304, headers: withCors(readHeaders(etag, storageEtag)) });
}

function jsonBody(body, etag, storageEtag) {
  const headers = readHeaders(etag, storageEtag);
  return new Response(body, { headers: withCors({ 'Content-Type': 'application/json', ...headers }) });
}

function prependStream(prefix, body) {
  const reader = body.getReader();
  return new ReadableStream({
    start(controller) { controller.enqueue(new TextEncoder().encode(prefix)); },
    async pull(controller) {
      const { done, value } = await reader.read();
      if (done) controller.close();
      else controller.enqueue(value);
    },
    cancel(reason) { return reader.cancel(reason); },
  });
}

function isCurrent(object) {
  return object?.customMetadata?.derivation === String(DERIVATION_VERSION);
}

function readStoredDocument(text) {
  let data;
  try {
    data = JSON.parse(text);
  } catch {
    return { error: json({ error: 'Stored loot table is not valid JSON' }, 502) };
  }
  if (!Array.isArray(data?.items)) {
    return { error: json({ error: 'Stored loot table failed validation', errors: ['Stored catalog has no items array'] }, 502) };
  }
  return { data };
}

async function deriveFromStored(text) {
  const { data, error } = readStoredDocument(text);
  if (error) return { error };
  return { catalog: await deriveCatalog(readStoredCatalog(data)) };
}

async function readRewards(bucket, head, request) {
  const stored = head.customMetadata;
  const bytes = Number(stored?.rewardsBytes);
  if (isCurrent(head) && Number.isSafeInteger(bytes) && bytes > 0 && bytes <= head.size
      && /^[a-f0-9]{64}$/.test(stored.contentRevision) && /^[a-f0-9]{64}$/.test(stored.eligibleRevision)) {
    const etag = rewardsEtag(stored);
    if (matchesNoneMatch(request, etag)) return notModified(etag, head.httpEtag);
    const suffix = await bucket.get(R2_KEY, {
      range: { suffix: bytes }, onlyIf: new Headers({ 'If-Match': head.httpEtag }),
    });
    if (suffix?.body) return jsonBody(prependStream(rewardsPrefix(stored), suffix.body), etag, suffix.httpEtag);
  }

  const object = await bucket.get(R2_KEY);
  if (!object) return json({ error: 'loot-table.json not found in R2; seed the bucket' }, 404);
  const text = await object.text();
  const snapshot = isCurrent(object) && readCompactSnapshot(text);
  if (snapshot) {
    const etag = rewardsEtag(snapshot);
    if (matchesNoneMatch(request, etag)) return notModified(etag, object.httpEtag);
    return jsonBody(new Blob([rewardsPrefix(snapshot), text.slice(snapshot.rewardsStart)]), etag, object.httpEtag);
  }
  const { data, error } = readStoredDocument(text);
  if (error) return error;
  const catalog = isCurrent(object) ? data : await deriveCatalog(readStoredCatalog(data));
  const payload = rewardsView(catalog);
  const etag = rewardsEtag(payload);
  if (matchesNoneMatch(request, etag)) return notModified(etag, object.httpEtag);
  return json(payload, 200, readHeaders(etag, object.httpEtag));
}

export async function onRequestOptions() {
  return new Response(null, { status: 204, headers: withCors() });
}

export async function onRequestGet(context) {
  const bucket = context.env.LOOT_TABLE_BUCKET;
  if (!bucket) {
    return json({ error: 'R2 bucket LOOT_TABLE_BUCKET is not configured' }, 503);
  }
  const { request } = context;
  const view = request ? new URL(request.url).searchParams.get('view') : null;
  if (view !== null && view !== 'rewards') return json({ error: 'Unknown view. Use ?view=rewards or no view.' }, 400);

  try {
    const head = await bucket.head(R2_KEY);
    if (!head) {
      return json({ error: 'loot-table.json not found in R2; seed the bucket' }, 404);
    }

    if (view === 'rewards') return await readRewards(bucket, head, request);

    if (matchesNoneMatch(request, fullEtag(head.httpEtag))) return notModified(fullEtag(head.httpEtag), head.httpEtag);
    const obj = await bucket.get(R2_KEY);
    if (!obj) {
      return json({ error: 'loot-table.json not found in R2; seed the bucket' }, 404);
    }
    if (isCurrent(obj)) {
      return jsonBody(obj.body, fullEtag(obj.httpEtag), obj.httpEtag);
    }
    const { catalog, error } = await deriveFromStored(await obj.text());
    if (error) return error;
    return json(catalog, 200, readHeaders(fullEtag(obj.httpEtag), obj.httpEtag));
  } catch (e) {
    const msg = String(e?.message || e || 'read failed');
    return json({ error: 'Failed to read loot table from R2', details: msg }, 502);
  }
}

const stale = () => json({ error: 'The catalog changed since you loaded it. Reload before saving.' }, 412);

function saveReceipt(storageEtag, versions, meta) {
  return json({
    ok: true,
    itemCount: meta.total,
    schemaVersion: SCHEMA_VERSION,
    contentRevision: versions.contentRevision,
    eligibleRevision: versions.eligibleRevision,
    nextId: meta.nextId,
  }, 200, { ETag: fullEtag(storageEtag), [STORAGE_ETAG_HEADER]: storageEtag });
}

async function storeSnapshot(bucket, current, snapshot) {
  try {
    const stored = await bucket.put(R2_KEY, snapshot.body, {
      httpMetadata: { contentType: 'application/json' },
      customMetadata: snapshot.customMetadata,
      onlyIf: new Headers(current ? { 'If-Match': current.httpEtag } : { 'If-None-Match': '*' }),
    });
    return stored ? saveReceipt(stored.httpEtag, snapshot.versions, snapshot.meta) : stale();
  } catch (e) {
    return json({ error: 'Failed to write loot table to R2', details: String(e?.message || e) }, 502);
  }
}

function snapshotForCatalog(catalog) {
  const rewards = new Blob([JSON.stringify({ eligibleItems: catalog.eligibleItems, warnings: catalog.warnings }).slice(1)]);
  const { eligibleItems, warnings, ...document } = catalog;
  return {
    body: new Blob([JSON.stringify(document).slice(0, -1), ',', rewards]),
    customMetadata: snapshotMetadata(catalog, rewards.size),
    versions: catalog,
    meta: catalog.meta,
  };
}

async function save(context, patch) {
  const bucket = context.env.LOOT_TABLE_BUCKET;
  if (!bucket) {
    return json({ error: 'R2 bucket LOOT_TABLE_BUCKET is not configured' }, 503);
  }

  const match = context.request.headers.get('If-Match');
  if (!match) {
    return json({
      error: 'If-Match is required. Send the LootForge-ETag header from your last read of the catalog.',
    }, 428);
  }

  const expectedTag = bareTag(match);
  let current;
  try {
    // R2 returns metadata without the body when the condition fails.
    current = await bucket.get(R2_KEY, { onlyIf: new Headers({ 'If-Match': expectedTag }) });
  } catch (e) {
    return json({ error: 'Failed to read loot table from R2', details: String(e?.message || e) }, 502);
  }
  // An existing catalog needs its actual tag, even if R2 accepts "*".
  if (current ? expectedTag !== bareTag(current.httpEtag) : patch || expectedTag !== '*') return stale();

  let body;
  try {
    body = await context.request.json();
  } catch {
    return json({ error: 'Invalid JSON body' }, 400);
  }
  const result = validateAndNormalizeLootTable(body);
  if (!result.ok) {
    return json({ error: 'Validation failed', errors: result.errors }, 400);
  }

  let previousText;
  if (current) {
    try {
      previousText = await current.text();
    } catch (e) {
      return json({ error: 'Failed to read loot table from R2', details: String(e?.message || e) }, 502);
    }
  }
  if (patch && isCurrent(current) && result.data.items.length <= 500) {
    const updated = await patchCompactSnapshot(previousText, result.data.items);
    if (updated?.errors) return json({ error: 'The save would change existing item IDs', errors: updated.errors }, 409);
    if (updated?.tooManyItems) return json({ error: 'A catalog can contain at most 50000 items' }, 400);
    if (updated?.body) return storeSnapshot(bucket, current, updated);
    if (updated) return saveReceipt(current.httpEtag, updated.versions, updated.meta);
  }

  let floorNextId = 0;
  let previousByTier;
  let items = result.data.items;
  let meta = result.data.meta;
  if (current) {
    const { data: previous, error } = readStoredDocument(previousText);
    if (error) return error;
    const previousNextId = nextItemId(previous.items, previous.meta);
    if (patch) {
      const updates = new Map(items.map((item) => [item.id, item]));
      items = previous.items.map((item) => {
        const id = Number(item?.id);
        const replacement = updates.get(id);
        if (replacement) updates.delete(id);
        return replacement ?? item;
      });
      items.push(...updates.values());
      meta = previous.meta;
    }
    const continuity = catalogContinuityErrors(previous.items, items, previousNextId);
    if (continuity.length) {
      return json({ error: 'The save would change existing item IDs', errors: continuity }, 409);
    }
    floorNextId = previousNextId;
    previousByTier = previous.by_tier;
  }

  // by_tier is passed through, not rebuilt: the loot-box chests draw from it.
  if (items.length > 50000) return json({ error: 'A catalog can contain at most 50000 items' }, 400);
  const by_tier = patch ? previousByTier : result.data.by_tier ?? previousByTier;
  const catalog = await deriveCatalog({
    ...(patch ? readStoredCatalog({ items, meta, by_tier }) : { items, meta, by_tier }),
    floorNextId,
  });
  return storeSnapshot(bucket, current, snapshotForCatalog(catalog));
}

export function onRequestPut(context) {
  return save(context, false);
}

export function onRequestPatch(context) {
  return save(context, true);
}
