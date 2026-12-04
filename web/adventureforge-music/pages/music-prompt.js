// @ts-check

import {
    BASE_EXCLUDE,
    ENERGY_TEMPO,
    MAX_STYLE_PHRASES,
    MOTIF_BANKS,
    TYPE_ALIASES,
    TYPE_BANKS,
} from './music-prompt-banks.js';
import { dedupePhrases } from './music-prompt-dedupe.js';

export { dedupePhrases, normalizePhraseKey } from './music-prompt-dedupe.js';
export { MAX_STYLE_PHRASES } from './music-prompt-banks.js';

/** Keep in sync with suno-music-prompt-v*.md filename + banner. */
export const SUNO_MUSIC_PROMPT_VERSION = '1.1.1';

/**
 * Fixed Style assembly order (concise contract).
 * instrumentation / character expand to a few short phrases each.
 */
export const STYLE_SLOT_ORDER = [
    'genre',
    'scene',
    'mood',
    'tempo',
    'instrumentation',
    'character',
    'direction',
    'instrumental',
];

/**
 * @typedef {import('./music-prompt-banks.js').EnergyLevel} EnergyLevel
 * @typedef {import('./music-prompt-banks.js').DimensionPhrases} DimensionPhrases
 */

/**
 * @typedef {object} MusicSceneKnobs
 * @prop {string} musicType
 * @prop {string} setting
 * @prop {string} action
 * @prop {string[]} tone
 * @prop {string} [antiTone]
 * @prop {EnergyLevel} energy
 * @prop {string[]} [motifs]
 */

/**
 * @typedef {object} MusicalInterpretation
 * @prop {string} genre
 * @prop {string} scene
 * @prop {string} mood
 * @prop {string} tempo
 * @prop {string[]} instrumentation
 * @prop {string[]} character
 * @prop {string} direction
 * @prop {string} instrumental
 * @prop {string[]} exclude
 * @prop {string} directionNote
 * @prop {string} musicType
 * @prop {EnergyLevel} energy
 * @prop {string} action
 */

/**
 * @typedef {object} MusicPromptResult
 * @prop {string} style
 * @prop {string} exclude
 * @prop {string} direction
 * @prop {string} mood
 * @prop {string} musicType
 * @prop {EnergyLevel} energy
 * @prop {string} scene
 * @prop {string[]} instrumentation
 * @prop {true} instrumental
 * @prop {MusicalInterpretation} interpretation
 */

/**
 * Golden regression inputs (Trollskull Manor basement fight).
 *
 * @type {MusicSceneKnobs}
 */
export const TROLLSKULL_SEED = {
    musicType: 'combat',
    setting  : 'cramped cellar fight',
    action   : 'negotiations collapse into close-quarters combat',
    tone     : [ 'tense', 'dangerous' ],
    antiTone : 'heroic',
    energy   : 'High',
    motifs   : [ 'wererat' ],
};

/**
 * @returns {string}
 */
export function sunoMusicPromptFilename() {
    return 'suno-music-prompt-v' + SUNO_MUSIC_PROMPT_VERSION + '.md';
}

/**
 * @param {string} musicType
 *
 * @returns {DimensionPhrases}
 */
export function resolveTypeBank(musicType) {
    let key = String(musicType || '').trim().toLowerCase();
    let aliased = TYPE_ALIASES[key] || key;
    return TYPE_BANKS[aliased] || TYPE_BANKS.exploration;
}

/**
 * @param {string[]} motifs
 *
 * @returns {DimensionPhrases[]}
 */
export function resolveMotifBanks(motifs) {
    if (!Array.isArray(motifs)) {
        return [];
    }

    /** @type {DimensionPhrases[]} */
    let out = [];

    for (let raw of motifs) {
        let key = String(raw || '').trim().toLowerCase();
        if (!key) {
            continue;
        }
        if (MOTIF_BANKS[key]) {
            out.push(MOTIF_BANKS[key]);
            continue;
        }
        let hit = Object.keys(MOTIF_BANKS).find((k) => key.includes(k));
        if (hit) {
            out.push(MOTIF_BANKS[hit]);
        }
    }

    return out;
}

/**
 * @param {string[]} list
 * @param {string[] | undefined} extra
 */
function pushAll(list, extra) {
    if (!extra) {
        return;
    }
    for (let item of extra) {
        if (item) {
            list.push(item);
        }
    }
}

/**
 * @param {string[]} parts
 *
 * @returns {string}
 */
function joinMood(parts) {
    if (!parts.length) {
        return '';
    }
    if (parts.length === 1) {
        return parts[0];
    }
    return parts[0] + ' and ' + parts[1];
}

/**
 * Keep type-bank core (incl. percussion); swap in one motif accent when present.
 *
 * @param {string[]} typeInstruments
 * @param {string[]} motifInstruments
 * @param {number} max
 *
 * @returns {string[]}
 */
function mergeInstruments(typeInstruments, motifInstruments, max) {
    let out = typeInstruments.slice(0, max);
    let motif = motifInstruments[0];
    if (!motif) {
        return dedupePhrases(out).slice(0, max);
    }

    if (out.length < max) {
        out.unshift(motif);
    } else {
        let percIdx = out.findIndex((p) => /drum|percussion|timpani/i.test(p));
        let replaceAt = out.findIndex((_, i) => i !== percIdx);
        if (replaceAt < 0) {
            replaceAt = 0;
        }
        out[replaceAt] = motif;
    }

    return dedupePhrases(out).slice(0, max);
}

/**
 * @param {MusicSceneKnobs} knobs
 *
 * @returns {MusicalInterpretation}
 */
export function interpretScene(knobs) {
    let musicType = String(knobs.musicType || 'exploration').trim() || 'exploration';
    let setting = String(knobs.setting || '').trim();
    let action = String(knobs.action || '').trim();
    let energy = /** @type {EnergyLevel} */ (knobs.energy || 'Moderate');
    let tones = Array.isArray(knobs.tone)
        ? knobs.tone.map((t) => String(t || '').trim()).filter(Boolean).slice(0, 2)
        : [];
    let antiTone = knobs.antiTone ? String(knobs.antiTone).trim() : '';
    let motifs = Array.isArray(knobs.motifs) ? knobs.motifs : [];

    let typeBank = resolveTypeBank(musicType);
    let motifBanks = resolveMotifBanks(motifs);

    /** @type {string[]} */
    let typeInstruments = [];
    /** @type {string[]} */
    let motifInstruments = [];
    /** @type {string[]} */
    let character = [];
    /** @type {string[]} */
    let exclude = BASE_EXCLUDE.slice();

    pushAll(typeInstruments, typeBank.instrumentation);
    pushAll(character, typeBank.character);
    pushAll(exclude, typeBank.exclude);

    for (let bank of motifBanks) {
        pushAll(motifInstruments, bank.instrumentation);
        pushAll(character, bank.character);
        pushAll(exclude, bank.exclude);
    }

    if (antiTone) {
        exclude.push(antiTone);
        let anti = antiTone.toLowerCase();
        if (anti.includes('heroic')) {
            exclude.push('heroic fanfare', 'uplifting');
        }
    }

    let instrumentation = mergeInstruments(typeInstruments, motifInstruments, 3);
    let characterPhrases = dedupePhrases(character).slice(0, 2);
    let mood = joinMood(tones) || musicType;
    let scene = setting || musicType;
    let genre = typeBank.genre || (musicType + ' fantasy');
    let directionFeel = typeBank.direction || '';

    return {
        genre,
        scene,
        mood,
        tempo         : ENERGY_TEMPO[energy] || ENERGY_TEMPO.Moderate,
        instrumentation,
        character     : characterPhrases,
        direction     : directionFeel,
        instrumental  : 'instrumental',
        exclude       : dedupePhrases(exclude),
        directionNote : buildDirectionNote({
            musicType,
            energy,
            scene,
            tones,
            antiTone,
            instrumentation,
        }),
        musicType,
        energy,
        action,
    };
}

/**
 * @param {object} args
 * @param {string} args.musicType
 * @param {EnergyLevel} args.energy
 * @param {string} args.scene
 * @param {string[]} args.tones
 * @param {string} args.antiTone
 * @param {string[]} args.instrumentation
 *
 * @returns {string}
 */
function buildDirectionNote(args) {
    let energyWord = {
        Low     : 'slow',
        Moderate: 'measured',
        High    : 'fast',
        Extreme : 'frantic',
    }[args.energy] || 'measured';

    let instruments = args.instrumentation.slice(0, 2).join(' and ')
        || 'focused acoustic color';
    let toneBit = args.tones.length
        ? ', ' + args.tones.slice(0, 2).join(' and ')
        : '';
    let antiBit = args.antiTone ? ' rather than ' + args.antiTone : '';

    return (
        'A ' + energyWord + ' ' + args.musicType + ' cue' +
        (args.scene ? ' for ' + args.scene : '') +
        ', built around ' + instruments + toneBit + antiBit + '.'
    );
}

/**
 * @param {MusicalInterpretation} interpretation
 *
 * @returns {string[]}
 */
export function flattenStyleSlots(interpretation) {
    /** @type {string[]} */
    let phrases = [];

    for (let slot of STYLE_SLOT_ORDER) {
        let value = /** @type {unknown} */ (
            /** @type {Record<string, unknown>} */ (interpretation)[slot]
        );

        if (Array.isArray(value)) {
            pushAll(phrases, value.map(String));
        } else if (typeof value === 'string' && value.trim()) {
            phrases.push(value.trim());
        }
    }

    return dedupePhrases(phrases).slice(0, MAX_STYLE_PHRASES);
}

/**
 * @param {MusicalInterpretation} interpretation
 *
 * @returns {string}
 */
export function assembleStyle(interpretation) {
    return flattenStyleSlots(interpretation).join(', ');
}

/**
 * @param {MusicSceneKnobs} knobs
 *
 * @returns {MusicPromptResult}
 */
export function buildMusicPrompt(knobs) {
    let interpretation = interpretScene(knobs);

    return {
        style          : assembleStyle(interpretation),
        exclude        : interpretation.exclude.join(', '),
        direction      : interpretation.directionNote,
        mood           : interpretation.mood,
        musicType      : interpretation.musicType,
        energy         : interpretation.energy,
        scene          : interpretation.scene,
        instrumentation: interpretation.instrumentation,
        instrumental   : true,
        interpretation,
    };
}

/**
 * Suno Simple has no Exclude field — paste as `exclude:…` in Song Description.
 *
 * @param {string} exclude
 *
 * @returns {string}
 */
export function formatExcludeForSuno(exclude) {
    let text = String(exclude || '').trim();
    if (!text) {
        return '';
    }
    return /^exclude\s*:/i.test(text) ? text.replace(/^exclude\s*:/i, 'exclude:') : ('exclude:' + text);
}

/**
 * Style + exclude line for a single paste into Suno Song Description.
 *
 * @param {string} style
 * @param {string} exclude
 *
 * @returns {string}
 */
export function formatSunoSongDescription(style, exclude) {
    let styleText = String(style || '').trim();
    let excludeLine = formatExcludeForSuno(exclude);
    if (!styleText) {
        return excludeLine;
    }
    if (!excludeLine) {
        return styleText;
    }
    return styleText + '\n\n' + excludeLine;
}
