/**
 * Griffon's Saddlebag → Loot Forge import mapping + merge helpers.
 * Browser: window.LootGsbImport. Node: module.exports.
 */
(function (root) {
  'use strict';

  var ALLOWED_RARITIES = [
    'Unknown',
    'Mundane',
    'Common',
    'Uncommon',
    'Rare',
    'Very Rare',
    'Legendary',
  ];

  var RARITY_TO_TIER = {
    Unknown: 0,
    Mundane: 0,
    Common: 1,
    Uncommon: 2,
    Rare: 3,
    'Very Rare': 4,
    Legendary: 5,
  };

  /** Non-zero medians from the existing Loot Forge table. */
  var GP_BY_RARITY = {
    Common: 20,
    Uncommon: 180,
    Rare: 1000,
    'Very Rare': 5000,
    Legendary: 5000,
  };

  var RARITY_MAP = {
    Artifact: 'Legendary',
    Varies: 'Rare',
  };

  var PLAIN_TYPES_NO_PROPERTY = {
    'wondrous item': true,
    'wonderous item': true,
    ring: true,
    potion: true,
  };

  function normalizeName(name) {
    // Matches nameKey in loot-catalog.mjs, which the API uses for ID continuity.
    return String(name || '')
      .normalize('NFKC')
      .replace(/[’‘]/g, "'")
      .replace(/\s+/g, ' ')
      .trim()
      .toLowerCase();
  }

  function mapRarity(rawRarity) {
    var r = String(rawRarity || '').trim();
    if (RARITY_MAP[r]) {
      return { rarity: RARITY_MAP[r], originalRarity: r };
    }
    return { rarity: r, originalRarity: null };
  }

  function normalizeCategory(rawType) {
    var t = String(rawType || '').trim();
    var lower = t.toLowerCase();
    if (lower.indexOf('weapon') === 0) return 'Weapon';
    if (lower.indexOf('armor') === 0) return 'Armor';
    if (lower === 'potion') return 'Potion';
    if (lower === 'ring') return 'Ring';
    if (
      lower === 'wondrous item' ||
      lower === 'wonderous item' ||
      lower === 'rod' ||
      lower === 'staff' ||
      lower === 'wand' ||
      lower === 'scroll'
    ) {
      return 'Wondrous Item';
    }
    return 'Wondrous Item';
  }

  function shouldStoreTypeProperty(rawType) {
    var t = String(rawType || '').trim();
    if (!t) return false;
    var lower = t.toLowerCase();
    if (PLAIN_TYPES_NO_PROPERTY[lower]) return false;
    return true;
  }

  function buildProperties(rawType, originalRarity) {
    var props = [];
    if (shouldStoreTypeProperty(rawType)) {
      props.push(String(rawType).trim());
    }
    if (originalRarity) {
      props.push('Original rarity: ' + originalRarity);
    }
    return props.length ? props : undefined;
  }

  function valueForRarity(rarity) {
    var v = GP_BY_RARITY[rarity];
    return typeof v === 'number' ? v : 0;
  }

  /**
   * Map one GSB record to a Loot Forge item without assigning id.
   * @returns {{ ok: true, item: object } | { ok: false, error: string }}
   */
  function mapGriffonsItem(raw) {
    if (!raw || typeof raw !== 'object') {
      return { ok: false, error: 'item must be an object' };
    }
    var name = typeof raw.name === 'string' ? raw.name.trim() : '';
    if (!name) return { ok: false, error: 'missing name' };

    var mapped = mapRarity(raw.rarity);
    if (ALLOWED_RARITIES.indexOf(mapped.rarity) === -1) {
      return { ok: false, error: 'invalid rarity "' + raw.rarity + '"' };
    }

    var category = normalizeCategory(raw.type);
    if (!category) return { ok: false, error: 'missing category' };

    var value = valueForRarity(mapped.rarity);
    var item = {
      name: name,
      rarity: mapped.rarity,
      category: category,
      value: value,
      tier: RARITY_TO_TIER[mapped.rarity],
      description: typeof raw.description === 'string' ? raw.description : '',
      author:
        typeof raw.author === 'string' && raw.author.trim()
          ? raw.author.trim()
          : "The Griffon's Saddlebag",
    };

    if (value > 0) item.value_raw = value + ' gp';

    var props = buildProperties(raw.type, mapped.originalRarity);
    if (props) item.properties = props;

    if (raw.requirement != null && String(raw.requirement).trim()) {
      item.requirements = String(raw.requirement).trim();
    }

    return { ok: true, item: item };
  }

  function isGriffonsPayload(json) {
    if (!json || typeof json !== 'object') return false;
    var meta = json.metadata;
    if (meta && typeof meta === 'object') {
      var src = String(meta.source || '');
      if (/griffon/i.test(src)) return true;
    }
    var items = json.items;
    if (!Array.isArray(items) || !items.length) return false;
    var sample = items[0];
    if (!sample || typeof sample !== 'object') return false;
    if (typeof sample.type === 'string' && sample.icon && typeof sample.icon === 'object') {
      return true;
    }
    if (typeof sample.id === 'string' && String(sample.id).indexOf('gsb-') === 0) {
      return true;
    }
    return false;
  }

  function isLootPayload(json) {
    if (!json || typeof json !== 'object') return false;
    if (!Array.isArray(json.items) || !json.items.length) return false;
    var sample = json.items[0];
    if (!sample || typeof sample !== 'object') return false;
    return (
      typeof sample.category === 'string' &&
      typeof sample.rarity === 'string' &&
      sample.name != null
    );
  }

  function maxItemId(items) {
    var max = -1;
    for (var i = 0; i < items.length; i++) {
      var id = Number(items[i] && items[i].id);
      if (Number.isInteger(id) && id > max) max = id;
    }
    return max;
  }

  /**
   * Rebuild meta from the final items array (deterministic).
   * Preserves unrelated meta keys; refreshes total / rarities / tiers.
   */
  function rebuildMeta(doc) {
    var items = Array.isArray(doc.items) ? doc.items : [];
    var rarityOrder = ALLOWED_RARITIES;
    var seenR = {};
    var seenT = {};
    var rarities = [];
    var tiers = [];

    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      if (!it) continue;
      var r = it.rarity;
      if (r && !seenR[r]) {
        seenR[r] = true;
      }
      var t = it.tier;
      if (typeof t === 'number' && !seenT[t]) {
        seenT[t] = true;
      }
    }

    for (var j = 0; j < rarityOrder.length; j++) {
      if (seenR[rarityOrder[j]]) rarities.push(rarityOrder[j]);
    }
    Object.keys(seenR).forEach(function (k) {
      if (rarities.indexOf(k) === -1) rarities.push(k);
    });

    for (var tier = 0; tier <= 5; tier++) {
      if (seenT[tier]) tiers.push(tier);
    }
    Object.keys(seenT)
      .map(Number)
      .sort(function (a, b) {
        return a - b;
      })
      .forEach(function (k) {
        if (tiers.indexOf(k) === -1) tiers.push(k);
      });

    var prev = doc.meta && typeof doc.meta === 'object' && !Array.isArray(doc.meta) ? doc.meta : {};
    doc.meta = Object.assign({}, prev, {
      total: items.length,
      rarities: rarities,
      tiers: tiers,
    });
    return doc;
  }

  /**
   * Preserve catalog IDs. A row whose ID is in the catalog under the same name
   * replaces that item (an update). New IDs come from the catalog's high-water
   * mark, so a deleted ID is never handed out again. Rows without an ID whose
   * name already exists are skipped and listed in the result.
   */
  function mergeImportIntoDoc(doc, payload, normalizeLootItem) {
    var itemsIn = Array.isArray(payload) ? payload : payload && payload.items;
    if (!Array.isArray(itemsIn) || !itemsIn.length) {
      return { ok: false, error: 'Expected a non-empty array of loot items' };
    }
    var useGriffons = isGriffonsPayload(payload) ||
      (Array.isArray(payload) && itemsIn[0] && typeof itemsIn[0].type === 'string' && !itemsIn[0].category);
    var errors = [];
    var mapped = [];
    for (var i = 0; i < itemsIn.length && errors.length < 50; i++) {
      var raw = itemsIn[i];
      if (useGriffons) {
        var source = mapGriffonsItem(raw);
        if (!source.ok) {
          errors.push('items[' + i + ']: ' + source.error);
          continue;
        }
        raw = source.item;
      } else if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
        raw = Object.assign({}, raw);
        if (raw.requirement != null && raw.requirements == null) {
          raw.requirements = raw.requirement;
          delete raw.requirement;
        }
        if (raw.value == null || (typeof raw.value === 'string' && !raw.value.trim())) raw.value = 0;
      }
      var result = normalizeLootItem(raw, { allowMissingId: true });
      if (result.errors) errors.push('items[' + i + ']: ' + result.errors.join(', '));
      else mapped.push(result.item);
    }
    if (errors.length) return { ok: false, error: 'Validation failed', errors: errors };

    var byId = new Map(doc.items.map(function (item) { return [Number(item.id), item]; }));
    var names = new Set(doc.items.map(function (item) { return normalizeName(item.name); }));
    var floorId = storedNextId(doc);
    var toAdd = [];
    var updates = [];
    var unchanged = 0;
    var skippedNames = [];
    var seenInFile = new Set();
    for (var item of mapped) {
      if (item.id === undefined) continue;
      if (seenInFile.has(item.id)) {
        return { ok: false, error: 'ID ' + item.id + ' appears more than once in the file' };
      }
      seenInFile.add(item.id);
      var existing = byId.get(item.id);
      if (existing) {
        if (normalizeName(existing.name) !== normalizeName(item.name)) {
          return { ok: false, error: 'ID ' + item.id + ' belongs to "' + existing.name + '"' };
        }
        if (canonicalJson(existing) === canonicalJson(item)) unchanged++;
        else updates.push(item);
      } else if (floorId !== null && item.id < floorId) {
        return {
          ok: false,
          error: 'ID ' + item.id + ' was used before and is not in the catalog. Remove its id to add it as a new item.',
        };
      } else {
        byId.set(item.id, item);
        names.add(normalizeName(item.name));
        toAdd.push(item);
      }
    }

    var nextId = Math.max(maxItemId(doc.items), maxItemId(toAdd)) + 1;
    if (floorId !== null && floorId > nextId) nextId = floorId;
    for (var newItem of mapped) {
      if (newItem.id !== undefined) continue;
      var key = normalizeName(newItem.name);
      if (names.has(key)) {
        skippedNames.push(newItem.name);
        continue;
      }
      if (!Number.isSafeInteger(nextId)) return { ok: false, error: 'No usable item IDs remain' };
      newItem.id = nextId++;
      names.add(key);
      toAdd.push(newItem);
    }

    var updatedIds = new Map(updates.map(function (item) { return [item.id, item]; }));
    doc.items = doc.items.map(function (item) {
      return updatedIds.get(Number(item.id)) || item;
    }).concat(toAdd);
    rebuildMeta(doc);
    var mark = Math.max(storedNextId(doc) || 0, maxItemId(doc.items) + 1);
    doc.meta.nextId = mark;
    return {
      ok: true,
      added: toAdd.length,
      updated: updates.length,
      updatedIds: updates.map(function (item) { return item.id; }),
      unchanged: unchanged,
      skipped: skippedNames.length,
      skippedNames: skippedNames,
    };
  }

  /** The catalog's ID high-water mark, or null when the document has none. */
  function storedNextId(doc) {
    var mark = doc && doc.meta && doc.meta.nextId;
    return Number.isSafeInteger(mark) && mark >= 0 ? mark : null;
  }

  /** JSON with sorted object keys, for comparing an imported row with the catalog row. */
  function canonicalJson(value) {
    return JSON.stringify(value, function (_key, inner) {
      if (!inner || typeof inner !== 'object' || Array.isArray(inner)) return inner;
      var out = {};
      Object.keys(inner).sort().forEach(function (k) { out[k] = inner[k]; });
      return out;
    });
  }

  function formatPropertiesForEditor(properties) {
    if (Array.isArray(properties)) return properties.join('\n');
    if (properties == null) return '';
    return String(properties);
  }

  /** Trimmed description string for display; empty when missing. */
  function itemDescriptionText(item) {
    if (!item || item.description == null) return '';
    return String(item.description).trim();
  }

  /** Show identical legacy text once, even when line endings differ. */
  function itemRulesText(item) {
    var rules = typeof item?.rulesText === 'string' ? item.rulesText.trim() : '';
    var description = itemDescriptionText(item);
    return rules.replace(/\r\n?/g, '\n') === description.replace(/\r\n?/g, '\n') ? '' : rules;
  }

  /** Properties as display text (arrays joined with newlines); empty when missing. */
  function itemPropertiesText(item) {
    if (!item) return '';
    return String(formatPropertiesForEditor(item.properties) || '').trim();
  }

  /** Catalog card and clipboard text, with any distinct rules in their own block. */
  function itemBodyText(item) {
    var desc = itemDescriptionText(item);
    var rules = itemRulesText(item);
    var props = itemPropertiesText(item);
    return [desc, rules && 'Rules text\n' + rules, props].filter(Boolean).join('\n\n');
  }

  var api = {
    ALLOWED_RARITIES: ALLOWED_RARITIES,
    RARITY_TO_TIER: RARITY_TO_TIER,
    GP_BY_RARITY: GP_BY_RARITY,
    normalizeName: normalizeName,
    mapGriffonsItem: mapGriffonsItem,
    isGriffonsPayload: isGriffonsPayload,
    isLootPayload: isLootPayload,
    maxItemId: maxItemId,
    rebuildMeta: rebuildMeta,
    mergeImportIntoDoc: mergeImportIntoDoc,
    itemDescriptionText: itemDescriptionText,
    itemRulesText: itemRulesText,
    itemPropertiesText: itemPropertiesText,
    itemBodyText: itemBodyText,
    formatPropertiesForEditor: formatPropertiesForEditor,
  };

  root.LootGsbImport = api;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
})(typeof window !== 'undefined' ? window : typeof globalThis !== 'undefined' ? globalThis : this);
