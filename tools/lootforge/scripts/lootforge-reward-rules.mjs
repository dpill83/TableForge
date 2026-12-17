/**
 * Rules for a first-pass LootForge reward-type proposal.
 * No network calls and no catalog writes. The CLI lives in propose-lootforge-reward-types.mjs.
 *
 * Unreviewed rows keep their source text in `description` and leave `rulesText`
 * null. The short-text flag judges the text that is actually present: description
 * when rules text is empty, rules text when description is empty, and either
 * field when both are present. Under six words matches the catalog's minimum
 * for a usable rule.
 */
import { splitAttunementRequirements } from '../site/assets/js/loot-catalog.mjs';

const SHORT_TEXT_WORDS = 6;
const SAMPLE_SIZE = 25;
const SAMPLE_SEED = 0x4c6f6f74;
const CLASSIFIED = new Set(['permanent', 'consumable', 'nonmagical']);
const MAGIC_RARITY = new Set(['Common', 'Uncommon', 'Rare', 'Very Rare', 'Legendary']);
const CONTAINER = /\b(cases?|tubes?|box(?:es)?|bags?|chambers?|wraps?|stands?|holders?|pouches?|belts?)\b/i;
const MAGIC_EFFECT = /\b(magical|magic|enchanted|enchantment|attunement|cursed|curse|charges?|spells?)\b/i;
// A reference to consumption is not proof that this object is expended.
// Reusable containers, negations, and destruction conditions need human review.
const DEPLETION = /\bsingle[- ]use\b|\bconsum(?:e[ds]?|ing|ption)\b|\bdose is spent\b|\bdestroy(?:ed|s)?\b|\bexplod(?:e[sd]?|ing)\b|\bused up\b|\bno longer magical\b/i;

function mechanicalText(item) {
  return [item.description, item.rulesText, item.properties].map(asText).join('\n');
}

const asText = (value) => {
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.filter((part) => typeof part === 'string').join('\n');
  return '';
};

const wordCount = (value) => (asText(value).match(/[\p{L}\p{N}]+/gu) || []).length;

function corpus(item) {
  return [item.name, item.description, item.rulesText, item.requirements, item.properties, item.concreteBaseForm, item.specialRevealConditions]
    .map(asText).join('\n');
}

function categoryIs(item, name) {
  return asText(item.category).trim().toLowerCase() === name;
}

function named(item, pattern) {
  const name = asText(item.name);
  return pattern.test(name) && !CONTAINER.test(name);
}

/** Description when that is the only copy, and the same for rules text. */
export function shortRulesText(item) {
  const rules = asText(item.rulesText).trim();
  const description = asText(item.description).trim();
  if (!rules && !description) return true;
  if (rules && description) return wordCount(rules) < SHORT_TEXT_WORDS || wordCount(description) < SHORT_TEXT_WORDS;
  return wordCount(rules || description) < SHORT_TEXT_WORDS;
}

function prerequisiteUsable(value) {
  const text = asText(value).trim();
  return /[\p{L}]{2,}/u.test(text) && !/^(?:\?+|tbd|todo|unknown|n\/a|none|unspecified)$/i.test(text);
}

function attunementUnparsed(item) {
  const requirements = asText(item.requirements);
  const field = asText(item.attunement?.prerequisite);
  const blob = [requirements, field, asText(item.description), asText(item.rulesText)].join('\n');
  const signaled = /\brequires?\s+attunement\s+by\b/i.test(blob)
    || /\battunement\s+prerequisite\b/i.test(blob)
    || /\bonly\s+(?:an?\s+)?[\p{L}][^.\n]{0,60}\bcan\s+attune\b/iu.test(blob)
    || field.trim().length > 0;
  if (!signaled) return false;
  const parsed = splitAttunementRequirements(requirements).attunement?.prerequisite;
  const described = blob.match(/\brequires?\s+attunement\s+by\s+(?:an?\s+)?([^)\r\n;.]{2,})/i)?.[1];
  return !prerequisiteUsable(field) && !prerequisiteUsable(parsed) && !prerequisiteUsable(described);
}

function collectFlags(item) {
  const text = corpus(item);
  const flags = [];
  if (/\bcursed\b|\bcurses?\b|\bremove curse\b|\bcannot be removed\b|\bbound to you\b/i.test(text)) flags.push('curse');
  if (/\bsentient\b|\bintelligent\b/i.test(text)) flags.push('sentient');
  if (asText(item.rarity).trim() === 'Legendary' || /\bartifacts?\b/i.test(text)) flags.push('artifact-or-legendary');
  if (/\bcharges?\b|\bspell[- ]storing\b|\brecharg\w*/i.test(text)) flags.push('charges');
  if (shortRulesText(item)) flags.push('short-text');
  if (attunementUnparsed(item)) flags.push('attunement-prerequisite');
  return flags;
}

function matchConsumable(item) {
  const name = asText(item.name);
  if (categoryIs(item, 'potion')) return 'consumable: category is Potion';
  if (named(item, /\bpotions?\b/i) && !categoryIs(item, 'book') && !categoryIs(item, 'quest hook')) {
    return 'consumable: name is a potion';
  }
  if (named(item, /\bscrolls?\b/i) && ['scroll', 'wondrous item', 'potion'].some((category) => categoryIs(item, category))) {
    return 'consumable: name is a scroll';
  }
  if (named(item, /\boil of\b/i) || (named(item, /\boils?\b/i) && ['potion', 'wondrous item'].some((category) => categoryIs(item, category)))) {
    return 'consumable: name is an oil';
  }
  if (named(item, /\bdust of\b/i) || (named(item, /\bdusts?\b/i) && ['potion', 'wondrous item'].some((category) => categoryIs(item, category)))) {
    return 'consumable: name is a dust';
  }
  if (named(item, /\bphilt(?:er|re)s?\b/i)) return 'consumable: name is a philter';
  if (named(item, /\belixirs?\b/i)) return 'consumable: name is an elixir';
  if (categoryIs(item, 'weapon') && named(item, /\b(arrows?|bolts?|bullets?|blowgun needles?|ammunition)\b/i) && !/\b(shields?|magnets?|catching)\b/i.test(name)) {
    return 'consumable: name is ammunition';
  }
  return null;
}

function matchPermanent(item) {
  if (!MAGIC_RARITY.has(asText(item.rarity).trim())) return null;
  const name = asText(item.name);
  if (categoryIs(item, 'wand') || (named(item, /\bwands?\b/i) && ['wand', 'wondrous item', 'weapon'].some((category) => categoryIs(item, category)))) {
    return 'permanent: category is wand';
  }
  if (categoryIs(item, 'rod') || (named(item, /\brods?\b/i) && ['rod', 'wondrous item', 'weapon'].some((category) => categoryIs(item, category)))) {
    return 'permanent: category is rod';
  }
  if (categoryIs(item, 'staff') || (named(item, /\bstaff\b|\bstaves\b|\bquarterstaffs?\b/i) && ['staff', 'wondrous item', 'weapon'].some((category) => categoryIs(item, category)))) {
    return 'permanent: category is staff';
  }
  if (categoryIs(item, 'ring') || (categoryIs(item, 'wondrous item') && /\brings?\b/i.test(name) && !/\bring mail\b/i.test(name))) {
    return 'permanent: category is ring';
  }
  if (categoryIs(item, 'armor')) return 'permanent: category is armor';
  if (categoryIs(item, 'weapon') && /\+\s*[1-3]\b/.test(name)) return 'permanent: weapon with a magical bonus';
  if (categoryIs(item, 'wondrous item')) return 'permanent: wondrous item with no consumption wording';
  return null;
}

function textLooksMagical(item) {
  return MAGIC_EFFECT.test([item.name, item.description, item.rulesText, item.properties].map(asText).join('\n'));
}

function matchNonmagical(item) {
  const rarity = asText(item.rarity).trim();
  const magical = textLooksMagical(item);
  if (/^mundane$/i.test(rarity) && !magical) return 'nonmagical: rarity is mundane';
  if ((/^none$/i.test(rarity) || rarity === '') && !magical) return 'nonmagical: rarity is none';
  if ((categoryIs(item, 'adventuring gear') || categoryIs(item, 'treasure')) && !magical) {
    return 'nonmagical: plain gear with no magical effect described';
  }
  return null;
}

function decide(item) {
  const flags = collectFlags(item);
  const consumable = matchConsumable(item);
  if (!consumable && DEPLETION.test(mechanicalText(item))) flags.push('consumption-or-destruction');
  const permanent = consumable ? null : matchPermanent(item);
  // A named oil, scroll or other consumable can be filed under gear. Rarity still conflicts.
  let nonmagical = matchNonmagical(item);
  if ((consumable || permanent) && nonmagical?.startsWith('nonmagical: plain gear')) nonmagical = null;
  const matched = [consumable, permanent, nonmagical].filter(Boolean).join('; ');
  const mundaneMagic = /^mundane$/i.test(asText(item.rarity).trim()) && textLooksMagical(item);
  let proposed;
  let confidence;
  let reason;
  if (flags.length) {
    proposed = 'needs review';
    confidence = matched ? 'medium' : 'low';
    reason = 'needs review: ' + flags.join('; ');
    if (matched) reason += '. Also matched ' + matched;
  } else if (mundaneMagic && !consumable) {
    proposed = 'needs review';
    confidence = 'medium';
    reason = 'needs review: rarity is mundane but the text describes a magical effect';
  } else if ((consumable || permanent) && nonmagical) {
    proposed = 'needs review';
    confidence = 'medium';
    reason = 'needs review: ' + [consumable || permanent, nonmagical].join(' conflicts with ');
  } else if (matched) {
    proposed = matched.startsWith('consumable') ? 'consumable'
      : matched.startsWith('permanent') ? 'permanent' : 'nonmagical';
    confidence = 'high';
    reason = matched;
  } else {
    proposed = 'needs review';
    confidence = 'low';
    reason = 'needs review: no type rule matched';
  }
  return {
    id: item.id,
    name: asText(item.name),
    rarity: asText(item.rarity),
    category: asText(item.category),
    'current rewardType': item.rewardType ?? 'unclassified',
    'proposed rewardType': proposed,
    confidence,
    reason,
    flag: flags.join('; '),
  };
}

/** @returns {null | object} null when the item is archived or already classified. */
export function proposeRewardType(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) return null;
  if (item.archived === true) return null;
  const current = item.rewardType ?? 'unclassified';
  if (CLASSIFIED.has(current)) return null;
  return decide(item);
}

export function proposeFromItems(items) {
  return items.map(proposeRewardType).filter(Boolean).sort(compareRows);
}

function compareRows(a, b) {
  const review = (row) => (row['proposed rewardType'] === 'needs review' ? 0 : 1);
  const flagged = (row) => (row.flag ? 0 : 1);
  const idRank = (row) => (Number.isFinite(Number(row.id)) ? Number(row.id) : Number.MAX_SAFE_INTEGER);
  return review(a) - review(b) || flagged(a) - flagged(b) || idRank(a) - idRank(b);
}

export function csvEscape(value) {
  const text = String(value ?? '').replace(/\r?\n/g, ' ');
  return '"' + text.replace(/"/g, '""') + '"';
}

const CSV_COLUMNS = [
  'id', 'name', 'rarity', 'category', 'current rewardType', 'proposed rewardType', 'confidence', 'reason', 'flag',
];

export function proposalsToCsv(rows) {
  const lines = [CSV_COLUMNS.map(csvEscape).join(',')];
  for (const row of rows) lines.push(CSV_COLUMNS.map((column) => csvEscape(row[column])).join(','));
  return '\uFEFF' + lines.join('\r\n') + '\r\n';
}

function mulberry32(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6D2B79F5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Stable sample: high-confidence rows are ordered by id, then shuffled with a fixed seed. */
export function sampleHighConfidence(rows, count = SAMPLE_SIZE, seed = SAMPLE_SEED) {
  const pool = rows.filter((row) => row.confidence === 'high').sort((a, b) => Number(a.id) - Number(b.id));
  const random = mulberry32(seed);
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool.slice(0, count);
}
