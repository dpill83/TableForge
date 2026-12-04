// @ts-check

import { ENERGY_LEVELS } from './music-prompt-banks.js';

/**
 * @typedef {import('./music-prompt.js').MusicSceneKnobs} MusicSceneKnobs
 * @typedef {import('./music-prompt-banks.js').EnergyLevel} EnergyLevel
 */

/**
 * @typedef {object} MusicCue
 * @prop {number} id
 * @prop {string} label
 * @prop {number} [roomNumber]
 * @prop {string} musicType
 * @prop {string} setting
 * @prop {string} action
 * @prop {string[]} tone
 * @prop {string} [antiTone]
 * @prop {EnergyLevel} energy
 * @prop {string[]} motifs
 */

/**
 * @typedef {object} MusicCuesData
 * @prop {string} [adventureName]
 * @prop {MusicCue[]} cues
 */

/**
 * @param {unknown} raw
 *
 * @returns {MusicCue}
 */
export function normalizeMusicCue(raw) {
    let cue = /** @type {Record<string, unknown>} */ (raw || {});
    let id = Number(cue.id ?? cue.cueId ?? 0);
    let label = pickString(cue.label, cue.name, cue.title) || ('Cue ' + (id || ''));
    let roomNumber = Number(cue.roomNumber ?? cue.room);
    let musicType = pickString(cue.musicType, cue.type) || 'exploration';
    let setting = pickString(cue.setting, cue.place, cue.location) || '';
    let action = pickString(cue.action, cue.beat, cue.sceneAction) || '';
    let tone = normalizeStringList(cue.tone, cue.mood).slice(0, 3);
    let antiTone = pickString(cue.antiTone, cue.ratherThan) || '';
    let energy = normalizeEnergy(cue.energy);
    let motifs = normalizeStringList(cue.motifs, cue.motif);

    return {
        id: Number.isFinite(id) ? id : 0,
        label,
        ...(Number.isFinite(roomNumber) && roomNumber > 0 ? { roomNumber } : {}),
        musicType,
        setting,
        action,
        tone,
        ...(antiTone ? { antiTone } : {}),
        energy,
        motifs,
    };
}

/**
 * @param {MusicCue} cue
 *
 * @returns {MusicSceneKnobs}
 */
export function cueToKnobs(cue) {
    return {
        musicType: cue.musicType,
        setting  : cue.setting,
        action   : cue.action,
        tone     : cue.tone,
        antiTone : cue.antiTone || '',
        energy   : cue.energy,
        motifs   : cue.motifs,
    };
}

/**
 * @param {string} text
 *
 * @returns {MusicCuesData | null}
 */
export function parseMusicCuesFile(text) {
    let parsed;

    try {
        parsed = JSON.parse(text);
    } catch {
        return null;
    }

    let list = parsed?.cues ?? parsed?.music ?? parsed?.tracks;

    if (!Array.isArray(list)) {
        return null;
    }

    return {
        adventureName: typeof parsed.adventureName === 'string'
            ? parsed.adventureName
            : (typeof parsed.name === 'string' ? parsed.name : undefined),
        cues: list.map(normalizeMusicCue),
    };
}

/**
 * @param {unknown} value
 *
 * @returns {EnergyLevel}
 */
function normalizeEnergy(value) {
    let text = typeof value === 'string' ? value.trim() : '';
    let hit = ENERGY_LEVELS.find((level) => level.toLowerCase() === text.toLowerCase());
    return hit || 'Moderate';
}

/**
 * @param {...unknown} values
 *
 * @returns {string[]}
 */
function normalizeStringList(...values) {
    /** @type {string[]} */
    let out = [];

    for (let value of values) {
        if (Array.isArray(value)) {
            for (let item of value) {
                let s = pickString(item);
                if (s) {
                    out.push(s);
                }
            }
        } else if (typeof value === 'string') {
            for (let part of value.split(',')) {
                let s = part.trim();
                if (s) {
                    out.push(s);
                }
            }
        }
    }

    return out;
}

/**
 * @param {...unknown} values
 *
 * @returns {string}
 */
function pickString(...values) {
    for (let value of values) {
        if (typeof value === 'string' && value.trim()) {
            return value.trim();
        }
    }
    return '';
}
