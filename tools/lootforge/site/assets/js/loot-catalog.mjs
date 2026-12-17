export const SCHEMA_VERSION = 1;
// Bump when eligibility rules or derived fields change. Stored derived data from
// an older derivation is recomputed on read instead of being served as stored.
export const DERIVATION_VERSION = 3;
export const RARITY_TO_TIER = Object.freeze({
  Unknown: 0,
  Mundane: 0,
  Common: 1,
  Uncommon: 2,
  Rare: 3,
  'Very Rare': 4,
  Legendary: 5,
});
export const RARITIES = Object.keys(RARITY_TO_TIER);
export const REWARD_TYPES = Object.freeze({
  unclassified: 'Unclassified',
  permanent: 'Permanent magic item',
  consumable: 'Consumable magic item',
  nonmagical: 'Non-magical',
});
/** Reward types that put an item in the reward pool. The others never do. */
const MAGIC_REWARD_TYPES = new Set(['permanent', 'consumable']);

const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const trim = (value) => typeof value === 'string' ? value.trim() : '';
const PLACEHOLDER = /^(?:unknown|unspecified|none|n\/a|tbd|todo|fixme|placeholder|lorem ipsum\b.*|asdf|x+|[-–—_?.…]+)[.!]?$/i;
const PLACEHOLDER_ANYWHERE = /\blorem ipsum\b|\bplaceholder\b|\b(?:tbd|todo|fixme)\b|\?\?\?/i;
const isSpecified = (value) => Boolean(trim(value)) && !PLACEHOLDER.test(trim(value));
const wordCount = (value) => (trim(value).match(/[\p{L}\p{N}]+/gu) || []).length;
const letterCount = (value) => (trim(value).match(/\p{L}/gu) || []).length;

const GENERIC_BASE = '(?:magic\\s+)?(?:weapon|armou?r|shield|ammunition|item|wondrous item|wand|ring|scroll|potion|staff|rod)s?';
const GENERIC_FORM = new RegExp('^(?:\\+\\d+\\s*)?' + GENERIC_BASE + '(?:\\s*,?\\s*\\+\\d+)?(?:\\s*\\(any\\b[^)]*\\))?$', 'i');
const GENERIC_SPELL_SCROLL = /^spell scroll(?:\s*\((?:cantrip|level\s*\d+|\d+(?:st|nd|rd|th)[\s-]*level)\))?$/i;
const isGenericForm = (value) => GENERIC_FORM.test(value) || /^any\b/i.test(value) || /\(\s*any\b[^)]*\)/i.test(value);
// "See Invisibility" is a spell name, not a cross-reference.
const RULES_CROSS_REFERENCE = /^(?:see|refer to)\b(?!\s+invisibility\b)/i;
const ATTUNEMENT_TEXT = /(?<!\bnot\s)(?<!\bno\s)\brequires?\s+attunement\b(?:\s+by\s+(?:an?\s+)?([^)\r\n;]+))?/i;
const LEADING_ATTUNEMENT = /^\(?\s*(?:(requires?\s+attunement)(?:\s+by\s+(?:an?\s+)?([^);\r\n]+?))?|(does not require attunement|no attunement required))\s*\)?[.!]?(?:\s*(?:;|\r?\n)\s*([\s\S]*))?$/i;

export function splitAttunementRequirements(value) {
  const text = trim(value);
  const match = text.match(LEADING_ATTUNEMENT);
  if (!match) return { attunement: null, other: text };
  const [, required, prerequisite, , other = ''] = match;
  const attunement = { required: Boolean(required) };
  if (prerequisite) attunement.prerequisite = prerequisite.trim();
  return { attunement, other };
}

export function parseItemId(value) {
  return typeof value === 'string' && /^\d+$/.test(value.trim()) ? Number(value) : value;
}

/** Name comparison used for ID continuity and import matching. */
export function nameKey(name) {
  return String(name ?? '').normalize('NFKC').replace(/[’‘]/g, "'").replace(/\s+/g, ' ').trim().toLowerCase();
}

function rewardFieldErrors(item) {
  const errors = {};
  if (!isSpecified(item.name) || isGenericForm(item.name) || GENERIC_SPELL_SCROLL.test(item.name)) {
    errors.name = 'Give this specific item a name, such as Armor of Acid Resistance, Breastplate.';
  }
  if (!isSpecified(item.concreteBaseForm) || isGenericForm(item.concreteBaseForm)
    || PLACEHOLDER_ANYWHERE.test(item.concreteBaseForm) || letterCount(item.concreteBaseForm) < 3) {
    errors.concreteBaseForm = 'Enter the specific type, such as Breastplate or Chain Mail.';
  }
  if (!RARITY_TO_TIER[item.rarity]) errors.rarity = 'Choose a magic item rarity, from Common to Legendary.';
  if (!isSpecified(item.category)) errors.category = 'Choose a category.';
  if (!isSpecified(item.rulesText) || PLACEHOLDER_ANYWHERE.test(item.rulesText)
    || RULES_CROSS_REFERENCE.test(trim(item.rulesText)) || wordCount(item.rulesText) < 6) {
    errors.rulesText = 'Enter a full rule that explains what the item does and when it applies.';
  }
  const legacyAttunement = trim(item.requirements ?? item.requirement).match(ATTUNEMENT_TEXT);
  if (legacyAttunement && !item.attunement?.required) {
    errors.attunement = 'This item’s recorded requirements call for attunement.';
  } else if (typeof item.attunement?.required !== 'boolean') {
    errors.attunement = 'Choose Required or Not required.';
  } else if (legacyAttunement?.[1] && !item.attunement.prerequisite) {
    errors.attunementPrerequisite = 'Enter who can attune to this item.';
  }
  return errors;
}

export function isEligibleReward(item) {
  return isObject(item) && !item.archived && MAGIC_REWARD_TYPES.has(item.rewardType)
    && Object.keys(rewardFieldErrors(item)).length === 0;
}

export function normalizeLootItem(raw, { allowMissingId = false } = {}) {
  if (!isObject(raw)) return { errors: ['must be an object'] };
  const errors = [];
  const id = parseItemId(raw.id);
  const name = trim(raw.name);
  const rarity = trim(raw.rarity);
  const category = trim(raw.category);
  const value = trim(raw.value) ? Number(raw.value) : raw.value;
  const rewardType = raw.rewardType === undefined ? 'unclassified' : raw.rewardType;

  if (!(allowMissingId && id === undefined) && (!Number.isSafeInteger(id) || id < 0)) {
    errors.push('id must be a non-negative safe integer');
  }
  if (!name) errors.push('name is required');
  if (!RARITIES.includes(rarity)) errors.push('invalid rarity');
  if (!category) errors.push('category is required');
  if (!Number.isFinite(value) || value < 0) errors.push('value must be a non-negative number');
  if (typeof rewardType !== 'string' || !Object.hasOwn(REWARD_TYPES, rewardType)) errors.push('invalid reward type');

  const item = {
    ...raw, name, rarity, category, value, rewardType, tier: RARITY_TO_TIER[rarity],
    concreteBaseForm: trim(raw.concreteBaseForm) || null,
    rulesText: trim(raw.rulesText) || null,
    attunement: null,
  };
  if (id !== undefined) item.id = id;
  for (const field of ['concreteBaseForm', 'rulesText', 'specialRevealConditions']) {
    if (raw[field] != null && typeof raw[field] !== 'string') errors.push(field + ' must be text');
  }
  if (trim(raw.specialRevealConditions)) item.specialRevealConditions = raw.specialRevealConditions.trim();
  else delete item.specialRevealConditions;

  if (raw.attunement != null) {
    const { required, prerequisite } = raw.attunement;
    if (!isObject(raw.attunement) || typeof required !== 'boolean') {
      errors.push('attunement.required must be true or false');
    } else if (prerequisite !== undefined && (!required || !isSpecified(prerequisite))) {
      errors.push('an attunement prerequisite must be meaningful text and requires attunement');
    } else {
      item.attunement = { required };
      if (prerequisite !== undefined) item.attunement.prerequisite = prerequisite.trim();
    }
  }
  if (raw.archived !== undefined && typeof raw.archived !== 'boolean') errors.push('archived must be true or false');
  if (raw.archived === true) item.archived = true;
  else delete item.archived;

  // Only magic rewards must be complete; unclassified and non-magical items need not be.
  if (errors.length) return { errors };
  if (MAGIC_REWARD_TYPES.has(rewardType)) {
    const fieldErrors = rewardFieldErrors(item);
    const messages = Object.values(fieldErrors);
    if (messages.length) return { errors: messages, fieldErrors };
  }
  return { item };
}

/** Strict validation used for writes: any invalid row rejects the catalog. */
export function validateAndNormalizeLootTable(body) {
  if (!isObject(body) || !Array.isArray(body.items) || !body.items.length || body.items.length > 50000) {
    return { ok: false, errors: ['Expected a catalog with 1 to 50000 items'] };
  }
  if (body.schemaVersion !== undefined && body.schemaVersion !== SCHEMA_VERSION) {
    return { ok: false, errors: ['Unsupported catalog schemaVersion'] };
  }
  const errors = [];
  const items = [];
  const seenIds = new Set();
  for (const [index, raw] of body.items.entries()) {
    const result = normalizeLootItem(raw);
    if (result.errors) {
      errors.push('items[' + index + ']: ' + result.errors.join(', '));
    } else if (seenIds.has(result.item.id)) {
      errors.push('items[' + index + ']: duplicate id ' + result.item.id);
    } else {
      seenIds.add(result.item.id);
      items.push(result.item);
    }
    if (errors.length >= 50) break;
  }
  if (errors.length) return { ok: false, errors };

  const data = { items };
  if (isObject(body.meta)) data.meta = body.meta;
  if (isObject(body.by_tier)) data.by_tier = body.by_tier;
  return { ok: true, data };
}

/**
 * Tolerant validation used for reads. Invalid or duplicate rows stay in `items`
 * unchanged so nothing is lost, are reported in `warnings`, and are left out of
 * `validItems` (the only rows that can become eligible).
 */
export function readStoredCatalog(body) {
  if (!isObject(body) || !Array.isArray(body.items)) {
    return { ok: false, errors: ['Stored catalog has no items array'] };
  }
  const items = [];
  const validItems = [];
  const warnings = [];
  const seenIds = new Set();
  for (const [index, raw] of body.items.entries()) {
    const result = normalizeLootItem(raw);
    if (result.errors) {
      const id = isObject(raw) ? parseItemId(raw.id) : undefined;
      warnings.push({ id: Number.isSafeInteger(id) ? id : null, index, reasons: result.errors });
      items.push(raw);
    } else if (seenIds.has(result.item.id)) {
      warnings.push({ id: result.item.id, index, reasons: ['duplicate id'] });
      items.push(result.item);
    } else {
      seenIds.add(result.item.id);
      items.push(result.item);
      validItems.push(result.item);
    }
  }
  return {
    ok: true,
    items,
    validItems,
    warnings,
    meta: isObject(body.meta) ? body.meta : undefined,
    by_tier: isObject(body.by_tier) ? body.by_tier : undefined,
  };
}

/** JSON with object keys sorted at every level. */
export function canonicalJson(value) {
  return JSON.stringify(value, (_key, inner) => {
    if (!isObject(inner)) return inner;
    return Object.fromEntries(Object.keys(inner).sort().map((key) => [key, inner[key]]));
  });
}

const idOrder = (item) => (Number.isSafeInteger(item?.id) ? item.id : Number.MAX_SAFE_INTEGER);

async function revisionOf(items) {
  // Catalog order and JSON property order do not affect the revision.
  const ordered = [...items].sort((a, b) => idOrder(a) - idOrder(b));
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(canonicalJson(ordered)));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

/**
 * `contentRevision` covers every item. `eligibleRevision` covers only the
 * eligible rewards, so edits to unclassified or archived items leave it alone.
 */
export async function catalogVersions(items, eligibleItems = items.filter(isEligibleReward)) {
  return {
    schemaVersion: SCHEMA_VERSION,
    contentRevision: await revisionOf(items),
    eligibleRevision: await revisionOf(eligibleItems),
  };
}

/** Revision of an arbitrary subset, for filtered exports. */
export async function exportRevision(items) {
  return revisionOf(items);
}

function maxItemId(items) {
  let max = -1;
  for (const item of items) {
    const id = parseItemId(item?.id);
    if (Number.isSafeInteger(id) && id > max) max = id;
  }
  return max;
}

/** The lowest ID a new item may take. It never decreases. */
export function nextItemId(items, meta) {
  const stored = Number.isSafeInteger(meta?.nextId) && meta.nextId >= 0 ? meta.nextId : 0;
  return Math.max(stored, maxItemId(items) + 1);
}

/**
 * Rebuilds the legacy `meta` index from the items. `by_tier` is not rebuilt:
 * the loot-box chests draw from it, so it is passed through as stored.
 */
export function buildCatalogMeta(items, previousMeta, floorNextId = 0) {
  const rarities = RARITIES.filter((rarity) => items.some((item) => item?.rarity === rarity));
  const tiers = [...new Set(items
    .map((item) => RARITY_TO_TIER[item?.rarity])
    .filter((tier) => tier !== undefined))].sort((a, b) => a - b);
  return {
    ...(isObject(previousMeta) ? previousMeta : {}),
    total: items.length,
    rarities,
    tiers,
    nextId: Math.max(floorNextId, nextItemId(items, previousMeta)),
  };
}

/**
 * Accident protection for catalog writes: every existing ID must survive with
 * the same name (archive instead of removing), and a new item may not take an
 * ID below the previous high-water mark.
 */
export function catalogContinuityErrors(previousItems, nextItems, previousNextId = nextItemId(previousItems)) {
  const errors = [];
  const nextById = new Map();
  for (const item of nextItems) {
    const id = parseItemId(item?.id);
    if (Number.isSafeInteger(id) && !nextById.has(id)) nextById.set(id, item);
  }
  const previousIds = new Set();
  for (const before of previousItems) {
    const id = parseItemId(before?.id);
    if (!Number.isSafeInteger(id) || previousIds.has(id)) continue;
    previousIds.add(id);
    const after = nextById.get(id);
    if (!after) {
      errors.push('ID ' + id + ' ("' + before.name + '") was removed. Archive it instead.');
    } else if (after.name !== before.name && nameKey(after.name) !== nameKey(before.name)) {
      errors.push('ID ' + id + ' was renamed from "' + before.name + '" to "' + after.name
        + '". Existing IDs keep their name: archive it and add a new item instead.');
    }
    if (errors.length >= 50) return errors;
  }
  for (const id of nextById.keys()) {
    if (!previousIds.has(id) && id < previousNextId) {
      errors.push('ID ' + id + ' was used before. New items need an ID of ' + previousNextId + ' or higher.');
      if (errors.length >= 50) break;
    }
  }
  return errors;
}

/** Builds the stored and served catalog document from items. */
export async function deriveCatalog({ items, validItems = items, meta, by_tier, warnings = [], floorNextId = 0 }) {
  const eligibleItems = validItems.filter(isEligibleReward);
  const versions = await catalogVersions(items, eligibleItems);
  const catalog = {
    ...versions,
    derivation: DERIVATION_VERSION,
    items,
    meta: buildCatalogMeta(items, meta, floorNextId),
  };
  if (isObject(by_tier)) catalog.by_tier = by_tier;
  catalog.eligibleItems = eligibleItems;
  catalog.warnings = warnings;
  return catalog;
}

/** The lean `?view=rewards` payload. */
export function rewardsView(catalog) {
  return {
    schemaVersion: catalog.schemaVersion,
    contentRevision: catalog.contentRevision,
    eligibleRevision: catalog.eligibleRevision,
    eligibleItems: catalog.eligibleItems,
    warnings: catalog.warnings ?? [],
  };
}
