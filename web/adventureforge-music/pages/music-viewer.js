// @ts-check

import { copyToClipboard, flashCopied } from '../../adventureforge-reader/utility/clipboard.js';
import { escapeHTML } from '../../adventureforge-reader/utility/escape.js';
import { wireJsonFileLoader } from '../../adventureforge-reader/pages/json-file-loader.js';
import {
    ENERGY_LEVELS,
    MUSIC_TYPES,
} from './music-prompt-banks.js';
import {
    TROLLSKULL_SEED,
    buildMusicPrompt,
    formatExcludeForSuno,
    formatSunoSongDescription,
    sunoMusicPromptFilename,
    SUNO_MUSIC_PROMPT_VERSION,
} from './music-prompt.js';
import {
    cueToKnobs,
    parseMusicCuesFile,
} from './music-cues.js';

/** @typedef {import('./music-cues.js').MusicCue} MusicCue */
/** @typedef {import('./music-cues.js').MusicCuesData} MusicCuesData */
/** @typedef {import('./music-prompt.js').MusicPromptResult} MusicPromptResult */

const $ = (id) => /** @type {HTMLElement} */ (document.getElementById(id));

const dom = {
    loader   : /** @type {HTMLElement} */ ($('loader')),
    cuesHost : /** @type {HTMLElement} */ ($('cues')),
    title    : /** @type {HTMLElement} */ ($('advTitle')),
    lede     : /** @type {HTMLElement} */ ($('advLede')),
    foot     : $('foot'),
    specLink : /** @type {HTMLAnchorElement} */ ($('specLink')),
    musicType: /** @type {HTMLSelectElement} */ ($('musicType')),
    energy   : /** @type {HTMLSelectElement} */ ($('energy')),
    setting  : /** @type {HTMLInputElement} */ ($('setting')),
    action   : /** @type {HTMLTextAreaElement} */ ($('action')),
    tone     : /** @type {HTMLInputElement} */ ($('tone')),
    antiTone : /** @type {HTMLInputElement} */ ($('antiTone')),
    motif    : /** @type {HTMLInputElement} */ ($('motif')),
    buildBtn : /** @type {HTMLButtonElement} */ ($('buildBtn')),
    seedBtn  : /** @type {HTMLButtonElement} */ ($('seedBtn')),
    customResult: /** @type {HTMLElement} */ ($('customResult')),
};

/** @type {MusicCuesData | null} */
let data = null;

/** @type {Record<number, boolean>} */
const unlocked = {};

wireJsonFileLoader({
    loader   : dom.loader,
    pickBtn  : /** @type {HTMLElement} */ ($('pickBtn')),
    pasteBtn : /** @type {HTMLElement} */ ($('pasteBtn')),
    fileInput: /** @type {HTMLInputElement} */ ($('fileInput')),
    pasteArea: /** @type {HTMLTextAreaElement} */ ($('pasteArea')),
}, loadCues);

dom.specLink.href = './' + sunoMusicPromptFilename();
dom.specLink.setAttribute('download', sunoMusicPromptFilename());
dom.specLink.textContent = sunoMusicPromptFilename();
dom.foot.textContent = 'Suno music prompt v' + SUNO_MUSIC_PROMPT_VERSION +
    ' · Load Stage 2 music cues · Instrumental ON';

fillSelects();
writeKnobs(TROLLSKULL_SEED);

dom.buildBtn.addEventListener('click', renderCustom);
dom.seedBtn.addEventListener('click', () => {
    writeKnobs(TROLLSKULL_SEED);
    renderCustom();
});

async function loadCartridgeCues() {
    const params = new URLSearchParams(window.location.search);
    const saveId = params.get('saveId');
    const playerId = params.get('playerId');
    if (!saveId || !playerId) return;

    const status = $('cartridgeStatus');
    status.hidden = false;
    status.textContent = 'Checking this adventure’s cartridge for music cues…';
    const query = new URLSearchParams({playerId, pilot: 'true', role: 'music-cues.json'});
    try {
        const response = await fetch(`/api/saves/${encodeURIComponent(saveId)}/artifacts?${query}`);
        if (!response.ok) throw new Error('Cartridge cues request failed');
        const result = await response.json();
        if (data) return; // A manual import may have completed first.
        const text = result.artifacts?.['music-cues.json']?.text;
        if (text == null) {
            status.textContent = 'This cartridge has no bound music-cues.json.';
        } else if (!loadCues(text, false)) {
            status.textContent = 'The cartridge’s music-cues.json could not be read as music cues.';
        }
    } catch {
        if (!data) status.textContent = 'Could not load music cues from this cartridge.';
    }
}

loadCartridgeCues();

/**
 * @param {string} text
 * @param {boolean} [showError]
 */
function loadCues(text, showError = true) {
    let parsed = parseMusicCuesFile(text.trim());

    if (!parsed) {
        if (showError) alert('That doesn\'t look like a music cues JSON. Expect a "cues" array from Stage 2.');
        return false;
    }

    data = parsed;

    for (let key of Object.keys(unlocked)) {
        delete unlocked[+key];
    }

    render();
    return true;
}

function render() {
    if (!data) {
        return;
    }

    let title = data.adventureName || 'Untitled adventure';
    let cues = sortedCues(data.cues);

    dom.title.textContent = title;
    dom.lede.textContent = cues.length
        ? 'Soundtrack cues below. Seal stays closed until the beat — then copy Style/Exclude into Suno (Instrumental ON).'
        : 'This file has no cues yet.';
    dom.loader.style.display = 'none';
    dom.cuesHost.replaceChildren();

    for (let cue of cues) {
        dom.cuesHost.appendChild(buildCueCard(cue));
    }

    dom.foot.textContent = title + ' · ' + cues.length + ' cue' + (cues.length === 1 ? '' : 's') +
        ' · Instrumental ON';
}

/**
 * @param {MusicCue[]} cues
 *
 * @returns {MusicCue[]}
 */
function sortedCues(cues) {
    return cues.slice().sort((a, b) => {
        let ar = a.roomNumber || a.id || 0;
        let br = b.roomNumber || b.id || 0;
        if (ar !== br) {
            return ar - br;
        }
        return (a.id || 0) - (b.id || 0);
    });
}

/**
 * @param {MusicCue} cue
 *
 * @returns {HTMLElement}
 */
function buildCueCard(cue) {
    let card = document.createElement('div');
    let key = cueKey(cue);
    let open = !!unlocked[key];

    card.className = 'cue' + (open ? ' unlocked' : '');

    if (!open) {
        card.appendChild(buildSeal(cue, card));
    } else {
        card.appendChild(buildBody(cue, card));
    }

    return card;
}

/**
 * @param {MusicCue} cue
 *
 * @returns {number}
 */
function cueKey(cue) {
    return cue.id || cue.roomNumber || 0;
}

/**
 * @param {MusicCue} cue
 * @param {HTMLElement} card
 *
 * @returns {HTMLElement}
 */
function buildSeal(cue, card) {
    let seal = document.createElement('div');
    seal.className = 'seal';
    seal.innerHTML =
        '<span class="lock-ico">♩</span>' +
        '<span class="txt"><b>Sealed soundtrack cue.</b> ' +
        escapeHTML(cue.label) +
        '<span class="hint">Tap to reveal Style / Exclude for Suno</span></span>';

    seal.addEventListener('click', () => {
        unlocked[cueKey(cue)] = true;
        card.replaceWith(buildCueCard(cue));
    });

    return seal;
}

/**
 * @param {MusicCue} cue
 * @param {HTMLElement} card
 *
 * @returns {HTMLElement}
 */
function buildBody(cue, card) {
    let result = buildMusicPrompt(cueToKnobs(cue));
    let body = document.createElement('div');
    body.className = 'body';

    let head = document.createElement('div');
    head.className = 'body-head';
    head.innerHTML = '<h2 class="cue-label">' + escapeHTML(cue.label) + '</h2>';

    let relock = document.createElement('button');
    relock.className = 're-lock';
    relock.type = 'button';
    relock.textContent = 'Seal again';
    relock.addEventListener('click', () => {
        unlocked[cueKey(cue)] = false;
        card.replaceWith(buildCueCard(cue));
    });
    head.appendChild(relock);
    body.appendChild(head);

    body.appendChild(buildMeta(result));
    body.appendChild(buildDirection(result.direction));
    body.appendChild(buildSunoCopySection(result));

    let instrumental = document.createElement('div');
    instrumental.className = 'instrumental';
    instrumental.innerHTML = '<span>Instrumental</span><span class="pill">ON</span>';
    body.appendChild(instrumental);

    return body;
}

/**
 * @param {MusicPromptResult} result
 *
 * @returns {HTMLElement}
 */
function buildMeta(result) {
    let wrap = document.createElement('div');
    wrap.className = 'meta';
    wrap.innerHTML =
        metaCard('Current scene', result.scene) +
        metaCard('Music type', result.musicType) +
        metaCard('Mood', result.mood) +
        metaCard('Energy', result.energy) +
        metaCard('Instrumentation', (result.instrumentation || []).join(', '));
    return wrap;
}

/**
 * @param {string} lab
 * @param {string} val
 *
 * @returns {string}
 */
function metaCard(lab, val) {
    return '<div class="meta-card"><p class="lab">' + escapeHTML(lab) +
        '</p><p class="val">' + escapeHTML(val) + '</p></div>';
}

/**
 * @param {string} text
 *
 * @returns {HTMLElement}
 */
function buildDirection(text) {
    let wrap = document.createElement('div');
    wrap.className = 'direction';
    wrap.innerHTML = '<p class="lab">Musical direction</p><p></p>';
    /** @type {HTMLElement} */ (wrap.querySelector('p:last-child')).textContent = text;
    return wrap;
}

/**
 * @param {MusicPromptResult} result
 *
 * @returns {HTMLElement}
 */
function buildSunoCopySection(result) {
    let wrap = document.createElement('div');
    let excludeLine = formatExcludeForSuno(result.exclude);
    let both = formatSunoSongDescription(result.style, result.exclude);

    wrap.appendChild(buildPromptBlock('Suno style prompt', result.style, [
        { label: 'Copy style', text: result.style },
    ]));

    wrap.appendChild(buildPromptBlock(
        'Suno exclude (paste under Style as exclude:… — Simple has no Exclude field)',
        excludeLine,
        [
            { label: 'Copy exclude', text: excludeLine },
            { label: 'Copy both', text: both },
        ],
    ));

    return wrap;
}

/**
 * @param {string} label
 * @param {string} promptText
 * @param {{ label: string, text: string }[]} buttons
 *
 * @returns {HTMLElement}
 */
function buildPromptBlock(label, promptText, buttons) {
    let wrap = document.createElement('div');
    wrap.className = 'prompt-block';

    let lab = document.createElement('p');
    lab.className = 'lab';
    lab.textContent = label;
    wrap.appendChild(lab);

    let prompt = document.createElement('div');
    prompt.className = 'prompt';
    prompt.textContent = promptText;
    wrap.appendChild(prompt);

    let actions = document.createElement('div');
    actions.className = 'prompt-actions';

    for (let spec of buttons) {
        let btn = document.createElement('button');
        btn.className = 'copy-btn';
        btn.type = 'button';
        btn.textContent = spec.label;
        btn.addEventListener('click', () => {
            let text = spec.text;
            if (!text) {
                return;
            }
            copyToClipboard(text)
                .then(() => flashCopied(btn, true))
                .catch(() => flashCopied(btn, false));
        });
        actions.appendChild(btn);
    }

    wrap.appendChild(actions);

    return wrap;
}

function fillSelects() {
    for (let type of MUSIC_TYPES) {
        let opt = document.createElement('option');
        opt.value = type;
        opt.textContent = type;
        dom.musicType.appendChild(opt);
    }

    for (let level of ENERGY_LEVELS) {
        let opt = document.createElement('option');
        opt.value = level;
        opt.textContent = level;
        dom.energy.appendChild(opt);
    }
}

/**
 * @param {string} raw
 *
 * @returns {string[]}
 */
function parseToneList(raw) {
    return String(raw || '')
        .split(',')
        .map((part) => part.trim())
        .filter(Boolean)
        .slice(0, 3);
}

/**
 * @returns {import('./music-prompt.js').MusicSceneKnobs}
 */
function readKnobs() {
    let motif = dom.motif.value.trim();

    return {
        musicType: dom.musicType.value,
        setting  : dom.setting.value.trim(),
        action   : dom.action.value.trim(),
        tone     : parseToneList(dom.tone.value),
        antiTone : dom.antiTone.value.trim(),
        energy   : /** @type {import('./music-prompt-banks.js').EnergyLevel} */ (dom.energy.value),
        motifs   : motif ? [ motif ] : [],
    };
}

/**
 * @param {import('./music-prompt.js').MusicSceneKnobs} knobs
 */
function writeKnobs(knobs) {
    dom.musicType.value = knobs.musicType;
    dom.energy.value = knobs.energy;
    dom.setting.value = knobs.setting;
    dom.action.value = knobs.action;
    dom.tone.value = (knobs.tone || []).join(', ');
    dom.antiTone.value = knobs.antiTone || '';
    dom.motif.value = (knobs.motifs && knobs.motifs[0]) || '';
}

function renderCustom() {
    let result = buildMusicPrompt(readKnobs());
    let host = dom.customResult;
    host.hidden = false;
    host.replaceChildren();
    host.appendChild(buildMeta(result));
    host.appendChild(buildDirection(result.direction));
    host.appendChild(buildSunoCopySection(result));

    let instrumental = document.createElement('div');
    instrumental.className = 'instrumental';
    instrumental.innerHTML = '<span>Instrumental</span><span class="pill">ON</span>';
    host.appendChild(instrumental);
}
