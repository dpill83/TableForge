// @ts-check

/**
 * Normalize and dedupe Style/Exclude phrases.
 */

/**
 * @param {string} phrase
 *
 * @returns {string}
 */
export function normalizePhraseKey(phrase) {
    return String(phrase || '')
        .toLowerCase()
        .replace(/[^a-z0-9\s]/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
}

/**
 * Drop exact and near-duplicate phrases (substring containment after normalize).
 *
 * @param {string[]} phrases
 *
 * @returns {string[]}
 */
export function dedupePhrases(phrases) {
    /** @type {string[]} */
    let kept = [];
    /** @type {string[]} */
    let keys = [];

    for (let phrase of phrases) {
        let text = String(phrase || '').trim();
        if (!text) {
            continue;
        }

        let key = normalizePhraseKey(text);
        if (!key) {
            continue;
        }

        let subsumed = false;

        for (let i = 0; i < keys.length; i++) {
            let existing = keys[i];
            if (existing === key) {
                subsumed = true;
                break;
            }
            if (existing.includes(key)) {
                subsumed = true;
                break;
            }
            if (key.includes(existing)) {
                kept[i] = text;
                keys[i] = key;
                subsumed = true;
                break;
            }
        }

        if (!subsumed) {
            kept.push(text);
            keys.push(key);
        }
    }

    return kept;
}
