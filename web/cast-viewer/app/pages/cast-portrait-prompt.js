// @ts-check

/** @typedef {import('./cast-normalize.js').CastMember} CastMember */
/** @typedef {{ ratio: string, shot: string, adjectives: string[], direction: string }} PortraitSettings */

export const PORTRAIT_RATIOS = [
    { id: '1:1', width: 1, height: 1, use: 'VTT token or character portrait' },
    { id: '2:3', width: 2, height: 3, use: 'Vertical character artwork' },
    { id: '3:2', width: 3, height: 2, use: 'Horizontal character artwork' },
    { id: '9:16', width: 9, height: 16, use: 'Cinematic vertical artwork' },
    { id: '16:9', width: 16, height: 9, use: 'Cinematic landscape artwork' },
];

export const PORTRAIT_SHOTS = [
    { id: 'extreme-close-up', label: 'Extreme close-up', framing: 'Facial details', top: 9, height: 22, legacy: /extreme[\s-]+close[\s-]*up(?: shot| portrait)?/i },
    { id: 'close-up', label: 'Close-up', framing: 'Head and shoulders', top: 0, height: 49, legacy: /close[\s-]*up(?: shot| portrait)?|head[\s-]+(?:and|&)[\s-]+shoulders(?: shot| portrait)?|head[\s-]*shot|shoulders?[\s-]+up|bust(?: shot| portrait| crop|[- ]length)/i },
    { id: 'medium', label: 'Medium shot', framing: 'Waist up', top: -2, height: 72, legacy: /medium shot|(?:waist|mid[\s-]*torso)[\s-]+up|framed at the waist/i },
    { id: 'three-quarter', label: 'Three-quarter body', framing: 'Knees up', top: -4, height: 109, legacy: /(?:three[\s-]+quarter|3\/4)[\s-]+(?:body(?: shot| portrait)?|shot)|knees?[\s-]+up/i },
    { id: 'full-body', label: 'Full body', framing: 'Head to toe', top: -7, height: 150, legacy: /full[\s-]+(?:body|length)(?: (?:creature )?shot| portrait)?|head[\s-]+to[\s-]+toe|(?:entire|whole) (?:figure|body)/i },
    { id: 'wide', label: 'Wide shot', framing: 'Character and surroundings', top: -60, height: 250, legacy: /(?:ultra[\s-]+)?wide(?:[\s-]+angle)? shot|environmental portrait/i },
];

export const PORTRAIT_ADJECTIVES = [
    'Sexy', 'Heroic', 'Mysterious', 'Dramatic', 'Intimidating', 'Weathered',
    'Elegant', 'Sinister', 'Ethereal', 'Gritty', 'Majestic', 'Menacing',
];

const SHOT_PATTERN = new RegExp(`\\b(?:(?:no|avoid|tight|cinematic|from) )?(?:${PORTRAIT_SHOTS.map(({ legacy }) => legacy.source).join('|')})\\b`, 'gi');
const RATIO_PATTERN = /(?:\baspect ratio\s*[:=]?\s*|\bratio\s+(?:of\s+)?|\b)(?:\d{1,4}\s*[:×x]\s*\d{1,4}|\d{1,2}\s*\/\s*\d{1,2}(?=\s+(?:aspect|ratio|format|image|canvas)|\s*[),.;]|$))\b(?:\s+(?:aspect )?ratio|\s+(?:image )?format)?/gi;
const ORIENTATION_PATTERN = /\b(?:in (?:a )?)?square(?=\s*(?:$|[(,.;)]|\d|\b(?:canvas|portrait|image|artwork|aspect|format|composition|crop|frame|framing|bust|head|headshot|full|close|token|creature|character|shot|render|cinematic)\b))(?:\s+(?:canvas|crop|frame|framing|format|composition|aspect ratio))?|\b(?:landscape|portrait|horizontal|vertical|wide)[\s-]+(?:orientation|(?:image )?format|canvas|aspect(?: ratio)?)\b|\b(?:horizontal|vertical)\s+(?=portrait\b|artwork\b)|\b(?:portrait|landscape)[\s-]+oriented\b|\bsquare[- ]framed\b/gi;
const EMPTY_DIRECTIVE = /(^|(?<=[,;.!?\n]))\s*(?:(?:use|make|create|draw|compose|format|frame|to|as|in|from|with|an?|the|square|portrait|image|canvas|character artwork|creature shot|(?:vtt )?token(?: artwork| portrait| crop)?|shot|artwork|crop)\b\s*)+(?=[,;.!?\n]|$)/gi;
const OUTPUT_CONSTRAINTS = 'No lettering, numbers, borders, decorative frames, mattes, or interface elements.';

/** @param {CastMember} [member] @returns {PortraitSettings} */
export function originalPortraitSettings(member) {
    const shot = PORTRAIT_SHOTS.find(({ legacy }) => legacy.test(member?.portraitPrompt ?? ''));
    return {
        ratio: '1:1',
        shot: shot?.id ?? (member?.kind === 'monster' ? 'full-body' : 'close-up'),
        adjectives: [],
        direction: '',
    };
}

/** @param {unknown} value @returns {Partial<PortraitSettings>} */
export function readPortraitSettings(value) {
    const input = /** @type {Partial<PortraitSettings> | null | undefined} */ (value);
    const settings = {};
    if (input?.ratio && PORTRAIT_RATIOS.some(({ id }) => id === input.ratio)) settings.ratio = input.ratio;
    if (input?.shot && PORTRAIT_SHOTS.some(({ id }) => id === input.shot)) settings.shot = input.shot;
    if (Array.isArray(input?.adjectives)) {
        settings.adjectives = [...new Map(input.adjectives
            .filter(value => typeof value === 'string' && value.trim())
            .map(value => [value.trim().toLowerCase(), value.trim()])).values()];
    }
    if (typeof input?.direction === 'string') settings.direction = input.direction;
    return settings;
}

/**
 * Remove authored framing directives while retaining subject details and art direction.
 * @param {string} text
 * @param {boolean} omitSimpleComposition
 */
function withoutInheritedFraming(text, omitSimpleComposition) {
    let cleaned = text.replace(ORIENTATION_PATTERN, '').replace(RATIO_PATTERN, '').replace(SHOT_PATTERN, '');
    if (omitSimpleComposition) {
        cleaned = cleaned.replace(/\b(?:on |against |with )?(?:a )?(?:plain|simple|neutral|solid(?:[- ]colou?red)?) (?:background|backdrop)\b|\b(?:(?:centered|centred)(?: subject| composition)?|cent(?:er|re) the subject)\b/gi, '');
    }
    return cleaned
        .replace(/\(\s*\)|\[\s*\]/g, '')
        .replace(EMPTY_DIRECTIVE, '')
        .replace(/(^|(?<=[,;.!?\n]))\s*(?:an?\s+)?(?:portrait\s+|image\s+|shot\s+)?of\s+(?=\S)/gi, '$1 ')
        .replace(/(^|(?<=[,;.!?\n]))\s*(?:compose as|frame as|create|draw|make)\s+(?:an?\s+)?(?:portrait|image|shot)\s+(?:of|with)\s+/gi, '$1 ')
        .replace(/^[\s,;:.!?–—-]+|[\s,;:–—-]+$/g, '')
        .replace(/([,;.!?])(?:\s*[,;.!?])+/g, '$1')
        .replace(/\s+([,;.!?])/g, '$1')
        .replace(/[ \t]{2,}/g, ' ')
        .trim();
}

/**
 * @param {CastMember | undefined} member
 * @param {PortraitSettings} settings
 * @param {string} [motif]
 */
export function buildPortraitPrompt(member, settings, motif = '') {
    const shot = PORTRAIT_SHOTS.find(({ id }) => id === settings.shot) ?? PORTRAIT_SHOTS[1];
    const direction = withoutInheritedFraming(settings.direction, false);
    const omitSimpleComposition = Boolean(direction) || shot.id === 'wide';
    const artDirection = withoutInheritedFraming(motif, omitSimpleComposition);
    const look = withoutInheritedFraming(member?.look ?? '', omitSimpleComposition);
    const authored = withoutInheritedFraming(member?.portraitPrompt ?? '', omitSimpleComposition);
    const gender = member?.gender?.trim();
    const presentation = member?.visualPresentation?.trim();
    const unspecified = /^(?:unspecified|not applicable|n\/?a|unknown)$/i;
    const identity = [
        gender && !unspecified.test(gender) && (gender.toLowerCase() === 'mixed'
            ? 'Portray a group of mixed genders.'
            : `Portray the subject as ${gender}.`),
        presentation && !unspecified.test(presentation) && (presentation.toLowerCase() === 'mixed'
            ? 'Show a range of visual presentations within the group.'
            : `The subject’s appearance is ${presentation}.`),
        ((gender && unspecified.test(gender)) || (presentation && unspecified.test(presentation)))
            && 'Leave any unspecified gender or presentation open and follow the authored physical description.',
    ].filter(Boolean).join(' ');
    const subject = member
        ? [member.name, withoutInheritedFraming(member.role ?? '', false), look].filter(Boolean).join(' · ')
        : 'Insert the character or creature’s name and physical appearance.';
    const composition = shot.id === 'wide'
        ? 'Show the subject in their surroundings.'
        : !omitSimpleComposition && !/\b(?:background|backdrop)\b/i.test(authored)
            ? 'Center the subject against a simple background.'
            : '';

    return [
        artDirection && `Adventure visual motif: ${artDirection}`,
        `Subject: ${subject}`,
        identity,
        authored && authored !== look && `Art notes: ${authored}`,
        `Composition: ${settings.ratio} aspect ratio. ${shot.label} (${shot.framing.toLowerCase()}). ${composition}`.trimEnd(),
        settings.adjectives.length && `Style: ${settings.adjectives.join(', ')}.`,
        direction && `Additional direction: ${direction}`,
        identity && 'Preserve the subject’s established identity and presentation when applying the art notes and styling.',
        OUTPUT_CONSTRAINTS,
    ].filter(Boolean).join('\n\n');
}
