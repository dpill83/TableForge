// @ts-check

import { copyToClipboard, flashCopied } from '../utility/clipboard.js';
import {
    buildPortraitPrompt,
    originalPortraitSettings,
    PORTRAIT_ADJECTIVES,
    PORTRAIT_RATIOS,
    PORTRAIT_SHOTS,
    readPortraitSettings,
} from './cast-portrait-prompt.js';

/** @typedef {import('./cast-normalize.js').CastMember} CastMember */
/** @typedef {import('./cast-portrait-prompt.js').PortraitSettings} PortraitSettings */
/** @typedef {{ adventureName?: string, style?: string, cast: CastMember[] }} PortraitAdventure */
/** @typedef {{ defaults: Partial<PortraitSettings>, overrides: Map<string, Partial<PortraitSettings>>, includeMotif: boolean }} PortraitPreferences */

const STORAGE_PREFIX = 'adventureForgePortraitSettings:';

/** @param {PortraitAdventure} adventure */
function adventureStorageKey(adventure) {
    const name = adventure.adventureName?.trim();
    const identity = name
        ? ['adventure', name]
        : ['roster', adventure.cast.map(({ kind, name }) => JSON.stringify([kind, name])).sort()];
    return STORAGE_PREFIX + JSON.stringify(identity);
}

/** @param {string} storageKey @returns {PortraitPreferences} */
function loadPreferences(storageKey) {
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey) || '{}');
        const overrides = Object.entries(saved?.overrides || {})
            .map(([key, value]) => /** @type {const} */ ([key, readPortraitSettings(value)]))
            .filter(([, settings]) => Object.keys(settings).length);
        return {
            defaults: readPortraitSettings(saved?.defaults),
            overrides: new Map(overrides),
            includeMotif: saved?.includeMotif !== false,
        };
    } catch {
        return { defaults: {}, overrides: new Map(), includeMotif: true };
    }
}

/** @param {{ width: number, height: number }} ratio @param {{ top: number, height: number }} shot */
function compositionBox(ratio, shot) {
    const width = shot.height * ratio.width / ratio.height;
    return [50 - width / 2, shot.top, width, shot.height].join(' ');
}

/** @param {HTMLDetailsElement} drawer @param {HTMLElement} castHost @param {(index: number) => boolean} isRevealed */
export function wirePortraitDrawer(drawer, castHost, isRevealed) {
    const doc = drawer.ownerDocument;
    /** @type {PortraitAdventure} */
    let adventure = { cast: [] };
    /** @type {PortraitPreferences} */
    let preferences;
    /** @type {string[]} */
    let memberKeys = [];
    let storageKey = '';
    let selectedIndex = -1;

    const scope = /** @type {HTMLSelectElement} */ (drawer.querySelector('#portraitScope'));
    const motifToggle = /** @type {HTMLInputElement} */ (drawer.querySelector('#portraitMotifToggle'));
    const motifLabel = /** @type {HTMLElement} */ (drawer.querySelector('#portraitMotifLabel'));
    const direction = /** @type {HTMLTextAreaElement} */ (drawer.querySelector('#portraitDirection'));
    const preview = /** @type {SVGSVGElement} */ (drawer.querySelector('#portraitComposition'));
    const scenery = /** @type {SVGGElement} */ (preview.querySelector('.portrait-scenery'));
    const previewCaption = /** @type {HTMLElement} */ (drawer.querySelector('#portraitCompositionCaption'));
    const promptLabel = /** @type {HTMLElement} */ (drawer.querySelector('#portraitPromptLabel'));
    const prompt = /** @type {HTMLTextAreaElement} */ (drawer.querySelector('#portraitPrompt'));
    const status = /** @type {HTMLElement} */ (drawer.querySelector('#portraitScopeStatus'));
    const resetMember = /** @type {HTMLButtonElement} */ (drawer.querySelector('#portraitResetMember'));
    const resetAll = /** @type {HTMLButtonElement} */ (drawer.querySelector('#portraitResetAll'));
    const copy = /** @type {HTMLButtonElement} */ (drawer.querySelector('#portraitCopy'));
    const adjectiveForm = /** @type {HTMLFormElement} */ (drawer.querySelector('#portraitAdjectiveForm'));
    const adjectiveInput = /** @type {HTMLInputElement} */ (drawer.querySelector('#portraitAdjective'));
    const chips = /** @type {HTMLElement} */ (drawer.querySelector('#portraitChips'));
    const customChips = /** @type {HTMLElement} */ (drawer.querySelector('#portraitCustomChips'));

    drawer.querySelector('#portraitRatios').innerHTML = PORTRAIT_RATIOS.map(({ id, width, height, use }) => `
        <label class="portrait-choice" title="${use}">
          <input type="radio" name="portrait-ratio" value="${id}" aria-label="${id}" aria-description="${use}">
          <span class="portrait-choice-content">
            <span class="portrait-ratio-illustration" aria-hidden="true">
              <svg viewBox="0 0 ${width} ${height}" width="${32 * width / Math.max(width, height)}" height="${32 * height / Math.max(width, height)}"><rect width="100%" height="100%"/></svg>
            </span>
            <span>${id}</span>
          </span>
        </label>`).join('');
    drawer.querySelector('#portraitShots').innerHTML = PORTRAIT_SHOTS.map(shot => `
        <label class="portrait-choice" title="${shot.framing}">
          <input type="radio" name="portrait-shot" value="${shot.id}" aria-label="${shot.label}" aria-description="${shot.framing}">
          <span class="portrait-choice-content">
            <svg class="portrait-shot-illustration" aria-hidden="true" viewBox="${compositionBox(PORTRAIT_RATIOS[0], shot)}">
              ${shot.id === 'wide' ? '<use class="portrait-scenery" href="#portraitSurroundings"/>' : ''}
              <use href="#portraitSilhouette"/>
            </svg>
            <span>${shot.label}</span>
          </span>
        </label>`).join('');
    chips.innerHTML = PORTRAIT_ADJECTIVES.map(adjective =>
        `<button type="button" class="portrait-chip" aria-pressed="false">${adjective}</button>`).join('');

    const ratioOptions = /** @type {NodeListOf<HTMLInputElement>} */ (drawer.querySelectorAll('[name="portrait-ratio"]'));
    const shotOptions = /** @type {NodeListOf<HTMLInputElement>} */ (drawer.querySelectorAll('[name="portrait-shot"]'));
    const originalShotLabel = /** @type {HTMLElement} */ (drawer.querySelector('#portraitOriginalShotLabel'));

    /** @param {number} index */
    function mayPreview(index) {
        const member = adventure.cast[index];
        return Boolean(member && (member.kind === 'monster' || !member.isVillain || isRevealed(index)));
    }

    /** @param {number} index */
    function inheritedSettings(index) {
        return { ...originalPortraitSettings(adventure.cast[index]), ...preferences.defaults };
    }

    /** @param {number} index */
    function settingsFor(index) {
        return { ...inheritedSettings(index), ...preferences.overrides.get(memberKeys[index]) };
    }

    /** @param {number} index */
    function promptFor(index, settings = settingsFor(index)) {
        return buildPortraitPrompt(adventure.cast[index], settings, preferences.includeMotif ? adventure.style : '');
    }

    function save() {
        try {
            localStorage.setItem(storageKey, JSON.stringify({
                defaults: preferences.defaults,
                overrides: Object.fromEntries(preferences.overrides),
                includeMotif: preferences.includeMotif,
            }));
        } catch {
            // In-memory settings still apply when storage is unavailable.
        }
    }

    /** @param {keyof PortraitSettings} key @param {PortraitSettings[keyof PortraitSettings]} value */
    function updateSetting(key, value) {
        if (selectedIndex < 0) {
            preferences.defaults = { ...preferences.defaults, [key]: value };
        } else {
            const memberKey = memberKeys[selectedIndex];
            const overrides = { ...preferences.overrides.get(memberKey), [key]: value };
            if (JSON.stringify(value) === JSON.stringify(inheritedSettings(selectedIndex)[key])) {
                delete overrides[key];
            }
            if (Object.keys(overrides).length) preferences.overrides.set(memberKey, overrides);
            else preferences.overrides.delete(memberKey);
        }
        save();
        refresh();
    }

    function syncMembers() {
        if (selectedIndex >= 0 && !mayPreview(selectedIndex)) selectedIndex = -1;
        scope.replaceChildren(new Option('Adventure defaults', '-1'));
        adventure.cast.forEach(({ name, kind }, index) => {
            if (mayPreview(index)) scope.add(new Option(`${name}${kind === 'monster' ? ' (monster)' : ''}`, String(index)));
        });
        scope.value = String(selectedIndex);
        refresh();
    }

    /** @param {string[]} adjectives */
    function refreshChips(adjectives) {
        const selected = adjectives.map(adjective => adjective.toLowerCase());
        const presets = /** @type {NodeListOf<HTMLButtonElement>} */ (chips.querySelectorAll('button'));
        for (const button of presets) {
            button.setAttribute('aria-pressed', String(selected.includes(button.textContent.toLowerCase())));
        }
        const custom = adjectives.filter(adjective => !PORTRAIT_ADJECTIVES.some(preset => preset.toLowerCase() === adjective.toLowerCase()));
        if (custom.length === customChips.childElementCount &&
            custom.every((adjective, index) => customChips.children[index].getAttribute('data-adjective') === adjective)) return;
        const focused = customChips.contains(doc.activeElement);
        customChips.replaceChildren(...custom.map(adjective => {
            const button = doc.createElement('button');
            button.type = 'button';
            button.className = 'portrait-chip';
            button.dataset.adjective = adjective;
            button.setAttribute('aria-label', `Remove ${adjective}`);
            button.textContent = `${adjective} ×`;
            return button;
        }));
        if (focused) (customChips.querySelector('button') ?? adjectiveInput).focus();
    }

    function refresh() {
        const sample = selectedIndex < 0 ? adventure.cast.findIndex((_, index) => mayPreview(index)) : selectedIndex;
        const settings = selectedIndex < 0 ? inheritedSettings(sample) : settingsFor(selectedIndex);
        const ratio = PORTRAIT_RATIOS.find(({ id }) => id === settings.ratio);
        const shot = PORTRAIT_SHOTS.find(({ id }) => id === settings.shot);
        const hasOverride = preferences.overrides.has(memberKeys[selectedIndex]);
        for (const option of ratioOptions) option.checked = option.value === settings.ratio;
        const selectedShot = selectedIndex < 0 ? preferences.defaults.shot ?? 'original' : settings.shot;
        originalShotLabel.hidden = selectedIndex >= 0;
        for (const option of shotOptions) option.checked = option.value === selectedShot;
        if (direction.value !== settings.direction) direction.value = settings.direction;
        refreshChips(settings.adjectives);

        preview.setAttribute('viewBox', compositionBox(ratio, shot));
        preview.style.setProperty('--portrait-ratio', `${ratio.width} / ${ratio.height}`);
        preview.style.setProperty('--portrait-preview-width', `${Math.round(184 * ratio.width / Math.max(ratio.width, ratio.height))}px`);
        scenery.classList.toggle('show', shot.id === 'wide');
        previewCaption.textContent = `${ratio.id} · ${shot.label}`;
        promptLabel.textContent = sample < 0 ? 'Prompt preview' : `Prompt preview · ${adventure.cast[sample].name}`;
        prompt.value = promptFor(sample, settings);
        motifToggle.checked = preferences.includeMotif;
        resetMember.hidden = selectedIndex < 0;
        resetMember.disabled = !hasOverride;
        status.textContent = selectedIndex < 0
            ? preferences.defaults.shot
                ? 'Applies to cast members unless overridden.'
                : 'Cast members keep their original shot until you select an adventure-wide shot. Other settings apply unless overridden.'
            : hasOverride ? 'Individual override' : 'Using adventure defaults';
        for (const card of castHost.querySelectorAll('.portrait-card')) {
            refreshCard(/** @type {HTMLElement} */ (card));
        }
    }

    /** @param {HTMLElement} card */
    function refreshCard(card) {
        const index = Number(card.dataset.portraitIndex);
        card.querySelector('.prompt').textContent = promptFor(index);
        const override = /** @type {HTMLElement} */ (card.querySelector('.portrait-override'));
        override.hidden = !preferences.overrides.has(memberKeys[index]);
    }

    /** @param {HTMLButtonElement} button @param {() => string} getPrompt */
    function wireCopy(button, getPrompt) {
        button.addEventListener('click', () => {
            copyToClipboard(getPrompt())
                .then(() => flashCopied(button, true))
                .catch(() => flashCopied(button, false));
        });
    }

    for (const option of ratioOptions) option.addEventListener('change', () => updateSetting('ratio', option.value));
    for (const option of shotOptions) {
        option.addEventListener('change', () => {
            if (option.value === 'original') {
                delete preferences.defaults.shot;
                save();
                refresh();
            } else {
                updateSetting('shot', option.value);
            }
        });
    }
    direction.addEventListener('input', () => updateSetting('direction', direction.value));
    scope.addEventListener('change', () => {
        selectedIndex = Number(scope.value);
        adjectiveInput.value = '';
        refresh();
    });
    motifToggle.addEventListener('change', () => {
        preferences.includeMotif = motifToggle.checked;
        save();
        refresh();
    });
    chips.addEventListener('click', event => {
        const button = /** @type {HTMLElement} */ (event.target).closest('button');
        if (!button) return;
        const adjective = button.textContent;
        const { adjectives } = settingsFor(selectedIndex);
        const other = adjectives.filter(value => value.toLowerCase() !== adjective.toLowerCase());
        updateSetting('adjectives', other.length === adjectives.length ? [...adjectives, adjective] : other);
    });
    customChips.addEventListener('click', event => {
        const button = /** @type {HTMLElement} */ (event.target).closest('button');
        if (button) {
            updateSetting('adjectives', settingsFor(selectedIndex).adjectives.filter(value => value !== button.dataset.adjective));
        }
    });
    adjectiveForm.addEventListener('submit', event => {
        event.preventDefault();
        const value = adjectiveInput.value.trim();
        if (!value) return;
        const { adjectives } = settingsFor(selectedIndex);
        if (!adjectives.some(adjective => adjective.toLowerCase() === value.toLowerCase())) {
            updateSetting('adjectives', [...adjectives, value]);
        }
        adjectiveInput.value = '';
        adjectiveInput.focus();
    });
    resetMember.addEventListener('click', () => {
        preferences.overrides.delete(memberKeys[selectedIndex]);
        save();
        refresh();
        scope.focus();
    });
    resetAll.addEventListener('click', () => {
        preferences = { defaults: {}, overrides: new Map(), includeMotif: true };
        save();
        adjectiveInput.value = '';
        refresh();
    });
    wireCopy(copy, () => prompt.value);

    return {
        /** @param {PortraitAdventure} nextAdventure */
        load(nextAdventure) {
            adventure = nextAdventure;
            storageKey = adventureStorageKey(adventure);
            preferences = loadPreferences(storageKey);
            const occurrences = new Map();
            memberKeys = adventure.cast.map(({ kind, name }) => {
                const identity = JSON.stringify([kind, name]);
                const occurrence = occurrences.get(identity) ?? 0;
                occurrences.set(identity, occurrence + 1);
                return JSON.stringify([identity, occurrence]);
            });
            selectedIndex = -1;
            adjectiveInput.value = '';
            motifLabel.hidden = !adventure.style;
            drawer.querySelector('#portraitMotifText').textContent = adventure.style ?? '';
            drawer.hidden = false;
            syncMembers();
        },
        syncMembers,
        /** @param {number} index */
        buildCardPrompt(index) {
            const member = adventure.cast[index];
            const monster = member.kind === 'monster';
            const card = doc.createElement('div');
            card.className = 'portrait portrait-card';
            card.dataset.portraitIndex = String(index);
            card.innerHTML = `
                <div class="portrait-card-heading">
                  <p class="sec-lab portrait"><span class="dot"></span>${monster ? 'Token prompt' : 'Portrait prompt'}</p>
                  <span class="portrait-override" hidden>Individual override</span>
                </div>
                <div class="prompt"></div>
                <div class="prompt-actions">
                  <button class="copy-btn" type="button">${monster ? 'Copy token prompt' : 'Copy portrait prompt'}</button>
                  <button class="copy-btn secondary" type="button">Customize portrait</button>
                </div>`;
            const buttons = card.querySelectorAll('button');
            wireCopy(buttons[0], () => promptFor(index));
            buttons[1].addEventListener('click', () => {
                selectedIndex = index;
                scope.value = String(index);
                adjectiveInput.value = '';
                drawer.open = true;
                refresh();
                scope.focus({ preventScroll: true });
                drawer.scrollIntoView({ block: 'start' });
            });
            refreshCard(card);
            return card;
        },
    };
}
