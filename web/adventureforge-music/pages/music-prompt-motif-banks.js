// @ts-check

/** @typedef {import('./music-prompt-type-banks.js').DimensionPhrases} DimensionPhrases */

/**
 * Motif → at most a strong instrument / character hint.
 *
 * @type {Record<string, DimensionPhrases>}
 */
export const MOTIF_BANKS = {
    wererat: {
        instrumentation: [ 'nervous plucked strings' ],
        character      : [ 'furtive tension' ],
    },
    dragon: {
        instrumentation: [ 'massive low brass' ],
        character      : [ 'imposing scale' ],
    },
    'ancient dragon': {
        instrumentation: [ 'massive low brass' ],
        character      : [ 'imposing scale' ],
    },
    'fey forest': {
        instrumentation: [ 'delicate harp', 'wooden flute' ],
        character      : [ 'floating mystery' ],
    },
    'necromancer crypt': {
        instrumentation: [ 'low drones', 'dissonant strings' ],
        character      : [ 'cold dread' ],
    },
    tavern: {
        instrumentation: [ 'fiddle', 'lute' ],
        character      : [ 'rustic folk color' ],
    },
    'busy tavern': {
        instrumentation: [ 'fiddle', 'lute' ],
        character      : [ 'rustic folk color' ],
    },
};
