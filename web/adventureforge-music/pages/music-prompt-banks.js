// @ts-check

/**
 * Compositional phrase-bank index for Suno music prompts.
 */

export { TYPE_BANKS } from './music-prompt-type-banks.js';
export { MOTIF_BANKS } from './music-prompt-motif-banks.js';

/** @typedef {import('./music-prompt-type-banks.js').DimensionPhrases} DimensionPhrases */
/** @typedef {'Low' | 'Moderate' | 'High' | 'Extreme'} EnergyLevel */

/** @type {string[]} */
export const MUSIC_TYPES = [
    'exploration',
    'travel',
    'mystery',
    'investigation',
    'conversation',
    'negotiation',
    'intrigue',
    'suspense',
    'stealth',
    'horror',
    'combat',
    'boss battle',
    'chase',
    'discovery',
    'revelation',
    'tragedy',
    'victory',
    'aftermath',
    'rest',
    'tavern',
];

/** @type {EnergyLevel[]} */
export const ENERGY_LEVELS = [ 'Low', 'Moderate', 'High', 'Extreme' ];

/** Short tempo language for Style. */
/** @type {Record<EnergyLevel, string>} */
export const ENERGY_TEMPO = {
    Low     : 'relaxed tempo',
    Moderate: 'moderate tempo',
    High    : 'fast tempo',
    Extreme : 'frantic tempo',
};

/** Lean default exclusions. */
export const BASE_EXCLUDE = [
    'vocals',
    'electronic',
];

/**
 * @type {Record<string, string>}
 */
export const TYPE_ALIASES = {
    conversation: 'social',
    negotiation : 'social',
    intrigue    : 'social',
    discovery   : 'mystery',
    revelation  : 'mystery',
};

/** Soft cap for Style phrase count. */
export const MAX_STYLE_PHRASES = 15;
