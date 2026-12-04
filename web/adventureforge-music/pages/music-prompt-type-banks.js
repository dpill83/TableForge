// @ts-check

/**
 * Compact phrase banks — strongest signals only (short Style prompts).
 */

/**
 * @typedef {object} DimensionPhrases
 * @prop {string} [genre]
 * @prop {string[]} [instrumentation]
 * @prop {string[]} [character]
 * @prop {string} [direction]
 * @prop {string[]} [exclude]
 */

/**
 * @type {Record<string, DimensionPhrases>}
 */
export const TYPE_BANKS = {
    combat: {
        genre          : 'dark fantasy combat',
        instrumentation: [ 'low strings', 'staccato violin', 'heavy frame drums' ],
        character      : [ 'dissonant harmony' ],
        direction      : 'frantic close-quarters energy',
        exclude        : [ 'heroic fanfare', 'choir', 'peaceful' ],
    },
    'boss battle': {
        genre          : 'dark fantasy boss battle',
        instrumentation: [ 'low brass', 'orchestral strings', 'deep timpani' ],
        character      : [ 'ominous power' ],
        direction      : 'imposing climactic weight',
        exclude        : [ 'playful folk', 'peaceful' ],
    },
    exploration: {
        genre          : 'medieval fantasy exploration',
        instrumentation: [ 'bowed strings', 'wooden flute', 'soft harp' ],
        character      : [ 'open minor color' ],
        direction      : 'curious wandering mood',
        exclude        : [ 'aggressive drums', 'combat' ],
    },
    travel: {
        genre          : 'medieval fantasy travel',
        instrumentation: [ 'fiddle', 'lute', 'light hand drums' ],
        character      : [ 'modal folk color' ],
        direction      : 'road-going journey feel',
        exclude        : [ 'horror', 'chaotic percussion' ],
    },
    mystery: {
        genre          : 'mysterious fantasy underscore',
        instrumentation: [ 'tremolo strings', 'soft harp', 'distant bells' ],
        character      : [ 'unresolved harmony' ],
        direction      : 'quiet unanswered questions',
        exclude        : [ 'heroic fanfare', 'war drums' ],
    },
    investigation: {
        genre          : 'tense fantasy investigation',
        instrumentation: [ 'pizzicato strings', 'soft cello' ],
        character      : [ 'uneasy minor color' ],
        direction      : 'searching focused tension',
        exclude        : [ 'choir', 'heroic fanfare' ],
    },
    suspense: {
        genre          : 'suspenseful dark fantasy',
        instrumentation: [ 'tremolo strings', 'low drones' ],
        character      : [ 'held tension' ],
        direction      : 'waiting for the break',
        exclude        : [ 'uplifting', 'playful folk' ],
    },
    stealth: {
        genre          : 'stealthy dark fantasy',
        instrumentation: [ 'pizzicato strings', 'muted low strings' ],
        character      : [ 'hushed tension' ],
        direction      : 'quiet careful movement',
        exclude        : [ 'war drums', 'loud brass', 'choir' ],
    },
    horror: {
        genre          : 'dark fantasy horror',
        instrumentation: [ 'dissonant strings', 'low drones', 'distant bells' ],
        character      : [ 'harsh dissonance' ],
        direction      : 'cold dread',
        exclude        : [ 'heroic fanfare', 'cheerful folk' ],
    },
    chase: {
        genre          : 'urgent fantasy chase',
        instrumentation: [ 'staccato strings', 'rapid hand drums' ],
        character      : [ 'forward drive' ],
        direction      : 'relentless pursuit energy',
        exclude        : [ 'slow ambient', 'peaceful folk' ],
    },
    social: {
        genre          : 'intimate fantasy social',
        instrumentation: [ 'lute', 'soft strings', 'wooden flute' ],
        character      : [ 'warm modal color' ],
        direction      : 'conversational ease',
        exclude        : [ 'war drums', 'horror drones' ],
    },
    tavern: {
        genre          : 'lively medieval tavern',
        instrumentation: [ 'fiddle', 'lute', 'hand drums' ],
        character      : [ 'rustic folk groove' ],
        direction      : 'communal tavern warmth',
        exclude        : [ 'horror', 'war horns' ],
    },
    tragedy: {
        genre          : 'mournful fantasy tragedy',
        instrumentation: [ 'solo cello', 'soft violins' ],
        character      : [ 'descending minor line' ],
        direction      : 'quiet grief',
        exclude        : [ 'heroic fanfare', 'dance rhythms' ],
    },
    victory: {
        genre          : 'triumphant fantasy victory',
        instrumentation: [ 'bright brass', 'full strings', 'timpani' ],
        character      : [ 'resolving major color' ],
        direction      : 'clear triumphant lift',
        exclude        : [ 'horror dissonance', 'stealth' ],
    },
    aftermath: {
        genre          : 'cinematic medieval fantasy epilogue',
        instrumentation: [ 'flowing strings', 'warm cello and French horn', 'soft lute and fiddle' ],
        character      : [ 'hopeful major-key melody' ],
        direction      : 'satisfying end credits',
        exclude        : [ 'combat', 'aggressive drums', 'frantic', 'ominous', 'dissonant' ],
    },
    rest: {
        genre          : 'peaceful fantasy rest',
        instrumentation: [ 'soft harp', 'wooden flute', 'warm low strings' ],
        character      : [ 'calm modal color' ],
        direction      : 'restorative quiet',
        exclude        : [ 'dissonance', 'war drums', 'horror' ],
    },
};
