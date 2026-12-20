"""Authored loot and the party's separately recorded discoveries."""
import json
import math
import re
from decimal import ROUND_FLOOR, Decimal

RESOURCE = 'treasureItems'
EVENT = 'loot_reveal'
# Pilot-only audit of reveal metadata the runtime refused. Kept out of public snapshots.
REJECTION_EVENT = 'loot_rejections'
# Pilot-only audit of accepted attunements and gated reveals, with the message each one cited.
AUDIT_EVENT = 'loot_audit'
# A Pilot's correction of where a numbered item is. Shared, like reveals, and never sent as narration.
CORRECTION_EVENT = 'loot_correction'
PILOT_EVENTS = (REJECTION_EVENT, AUDIT_EVENT)
# Review Context lists at most this many refused records, newest first.
REVIEW_LIMIT = 100


class DisclosureRejected(ValueError):
    """Narration disclosed an unpublished item detail; the beat must be retried."""

    def __init__(self, item_id, refused=()):
        super().__init__('The AI-DM included an unpublished item detail. Retry the beat.')
        self.item_id = item_id
        self.refused = list(refused)
# Waterdeep house rules, confirmed by the owner. They deliberately differ from the 2024 book.
# Permanent items are priced by rarity. Consumables cost half of these amounts, and the party
# resells any item for half of its value. Artifacts have no standard value.
VALUES = {'common': 80, 'uncommon': 400, 'rare': 2000, 'very rare': 8000, 'legendary': 30000}
UNPRICED_RARITIES = ('artifact',)
REWARD_TYPES = ('permanent', 'consumable')
IDENTIFY_METHODS = ('identify', 'shortRest')
SECRET_METHODS = (*IDENTIFY_METHODS, 'attunement', 'event')
ID = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
MAGIC_BONUS = re.compile(r'\+\s*\d+\b')
GATED_LABELS = r'cursed?|sentience|personality|secrets?|hidden propert(?:y|ies)'
LABEL_END = r'[ \t]*(?:[.:;]|[—–]|-(?=\s))[ \t]*'
# Any gated label may start a line: "Curse:", "*Curse.*", "**Sentience —**". Only a curse label may
# also start a sentence inside a line ("... no sound. Curse. You cannot ..."), as book entries write it.
LINE_LABEL = re.compile(rf'^[ \t]*(?P<label>{GATED_LABELS}){LABEL_END}', re.IGNORECASE)
INLINE_CURSE_LABEL = re.compile(rf'(?<=[.!?])[ \t]*(?P<label>cursed?){LABEL_END}', re.IGNORECASE)
SENTIENT = re.compile(r'\bsentien(?:t|ce)\b', re.IGNORECASE)
GATED_WORD = re.compile(rf'\b(?:{GATED_LABELS}|sentient)\b', re.IGNORECASE)
# Spell names: Remove Curse (also "Remove-Curse") and Bestow Curse are ordinary rules, not a curse.
CURSE_SPELL = re.compile(r'\b(?:remove|bestow)[\s-]+curse\b', re.IGNORECASE)
_OTHER_SUBJECT = (r'(?:creature|target|foe|enem|all(?:y|ies)|being|person|people|undead|monster|victim|ground|land|'
                  r'soil|forest|place|area|object|crypt|tomb|grave|spirit|soul|word)')
# An unlabelled sentence gates only when it says the item itself is cursed: "This ring is cursed",
# "a cursed fishing pole", "the curse remains", "attuning to it extends the curse to you". The bare
# word used for other subjects ("cursed creatures", "dispel curses", "Curses!") does not count.
SELF_CURSED = re.compile(
    rf"\b(?:this|that|these|those|the|its)\s+(?!(?:[\w'’-]+\s+){{0,2}}{_OTHER_SUBJECT}\w*\s)"
    r"(?:[\w'’-]+\s+){0,3}?(?:is|are|was|were|becomes?|became|remains?|stays?)\s+"
    r'(?:also\s+|itself\s+|permanently\s+)?(?:cursed|accursed)\b'
    rf'|\b(?:a|an|the|this|that|these|its)\s+(?:cursed|accursed)\s+(?!{_OTHER_SUBJECT}\w*\b)\w'
    r'|\b(?:you|the\s+(?:wearer|wielder|bearer|user|owner|holder))\s+(?:are|is|become|becomes|remain|remains|stay|stays)'
    r'\s+cursed\b'
    r'|\bcurses\s+(?:you|its\s+\w+|the\s+(?:wearer|wielder|bearer|user|owner|holder))\b'
    r'|\b(?:extends?|passes?|transfers?)\s+(?:the|its|that|this)\s+curse\b'
    r"|\bthe\s+curse\s+(?:remains|persists|lingers|lasts|returns|activates|triggers|takes|cannot|can['’]t)\b"
    r'|\bthe\s+curse\s+of\s+(?:this|the|its)\b'
    r"|\b(?:its|this\s+\w+['’]s)\s+curse\b",
    re.IGNORECASE)
# Ordinary rules can mention curses without the item being cursed: "end one curse affecting a creature",
# "extra damage to cursed creatures", "Advantage on saves against curses", "the curse of undeath".
BENIGN_CURSE = re.compile(
    r'\b(?:against|from|resist\w*\s+to|immun\w*\s+to)\s+(?:being\s+)?curs\w*'
    r'|\b(?:end|ends|ending|remove|removes|removing|break|breaks|breaking|lift|lifts|lifting|suppress\w*|dispel\w*'
    r'|cure\w*)\s+(?:(?:a|an|one|any|all|each|every)\s+curses?|the\s+curse\s+of\s+\w+)'
    r'(?:\s+(?:affecting|on|upon)\s+(?:a|an|one|any|each|another|the)\s+(?:creature|target|ally|person)\w*)?'
    r'|\bcursed\s+(?:creature|target|foe|enem|ally|allie|being|person|people|undead|monster)\w*'
    r'|\bcurses?\s+(?:affecting|on|upon)\s+(?:a|an|one|any|each|another|the)\s+(?:creature|target|ally|person)\w*'
    r'|\bthe\s+curse\s+of\s+(?!the\b|this\b|its\b)\w+',
    re.IGNORECASE)
SENTENCE = re.compile(r'(?<=[.!?;])\s+|\n+')
METHOD_NAMES = {'identify': re.compile(r'\bidentify\b', re.I), 'shortRest': re.compile(r'\bshort rests?\b', re.I)}
NEGATION = re.compile(r"\b(?:not|never|no|nothing|neither|nor|fails?|cannot|can't|doesn't|don't|won't|without)\b",
                      re.IGNORECASE)
REVEALS = re.compile(r'\b(?:reveals?|discloses?|exposes?|learns?|shows?)\b', re.IGNORECASE)
# A sentence with any of these words states a condition. It opens a gated section only when TableForge
# can check that condition from recorded state; attunement is the only such condition.
_RECIPIENT = r'(?:a|an|any|the)\s+(?:creature|character|person|wearer|bearer|wielder|user|owner|holder)'
CONDITIONAL = re.compile(r"\b(?:only|if|when|whenever|while|whilst|after|before|once|unless|until|till|provided|"
                         r"providing|but|except|upon|requires?|required|requiring|requisite|attun\w*|which|that|who|"
                         rf"whom|whose|as\s+long\s+as|so\s+long\s+as|as\s+soon\s+as|to\s+{_RECIPIENT})\b",
                         re.IGNORECASE)
ATTUNE_CONDITION = re.compile(
    r'\b(?:only\s+)?(?:after|once|while|whilst|when|whenever|if)\s+'
    r'(?:(?:the|its|a)\s+(?:wearer|bearer|wielder|user|owner|holder|creature|character)\s+|you\s+|someone\s+|they\s+|it\s+)?'
    r'(?:(?:is|are|has|have|been|becomes?|became)\s+)*(?:attune[sd]?|attuning|attunement)\b'
    r'(?:\s+(?:to|with)\s+(?:it|them|this\s+\w+|the\s+\w+))?', re.IGNORECASE)
# The attunement conditions TableForge can verify, removed before looking for any other condition.
ATTUNE_PHRASE = re.compile(
    ATTUNE_CONDITION.pattern
    + r'|\b(?:which|that)\s+(?:also\s+)?requires?\s+(?:\w+\s+){0,2}?attun\w*(?:\s+(?:to|with)\s+\w+)?'
    + r'|\b(?:requires?|required|requiring|requisite)\s+(?:\w+\s+){0,2}?attun\w*(?:\s+(?:to|with)\s+\w+)?'
    + r'|\battun\w*\s+(?:is\s+)?(?:required|requisite)\b'
    + rf'|\bto\s+{_RECIPIENT}\s+(?:(?:who|that)\s+(?:is|has|are)\s+)?(?:been\s+)?attuned'
    + r'(?:\s+(?:to|with)\s+(?:it|them|this\s+\w+|the\s+\w+))?'
    + r'|\battun\w*', re.IGNORECASE)
# Conditions are read one sentence at a time. A semicolon splits a sentence only when no part of it
# carries a conditional word.
CONDITION_SENTENCE = re.compile(r'(?<=[.!?])\s+|\n+')
# Only a clause saying identification itself fails removes a method from ordinary identification.
IDENTIFY_FAILS = re.compile(r'\b(?:fails?|identification|identifying)\b|\b(?:reveals?|learns?|shows?|discloses?)\s+'
                            r'nothing\b', re.IGNORECASE)
ATTUNEMENT_WORD = re.compile(r'\battun', re.IGNORECASE)
# An attunement report must cite a message that attunes, bonds with, or tunes the character to the item,
# names the item (or calls it "it"), and does not refuse or merely ask.
ATTUNE_ACTION = re.compile(
    r'\b(?:attun(?:e|es|ed|ing|ement)|bond(?:s|ed|ing)?\s+(?:myself\s+|himself\s+|herself\s+|themselves\s+)?'
    r'(?:with|to)|tun(?:e|es|ed|ing)\s+(?:myself|himself|herself|themselves|ourselves)\s+to)\b', re.IGNORECASE)
ATTUNE_REFUSAL = re.compile(r"\b(?:no|not|never|nope|don'?t|didn'?t|won'?t|can'?t|cannot|refus\w*|"
                            r"without|instead)\b", re.IGNORECASE)
ITEM_PRONOUN = re.compile(r'\bit\b', re.IGNORECASE)
# Words that foreshadow a hidden curse or other gated drawback. While an item's gated section is
# unpublished, narration about that item must not use them (see foreshadows), and observations of it
# are held back. Apostrophes are optional ("wont", "cant"); curly ones are normalized first (see
# normalize_quotes). Synonyms outside this list cannot be caught; see docs/CARTRIDGE-SPEC.md.
_REFUSAL = (r"(?:will\s+not|won'?t|would\s+not|wouldn'?t|does\s+not|doesn'?t|do\s+not|don'?t|"
            r"did\s+not|didn'?t|refuse[sd]?\s+to|cannot|can'?t|can\s+not|could\s+not|couldn'?t|unable\s+to|"
            r"fail(?:s|ed)?\s+to)")
FORESHADOW = re.compile(
    r'(?P<curse>\b(?:curs(?:e|es|ed|ing)|accursed|hex(?:es|ed)?|jinx(?:es|ed)?|maledict\w*|bewitch\w*)\b)'
    rf'|\b{_REFUSAL}\s+(?:be\s+)?(?:willingly\s+)?(?:remove[ds]?|unfasten\w*|unclasp\w*|let\s+go|budge[sd]?)\b'
    rf'|\b{_REFUSAL}\s+(?:be\s+)?(?:\w+\s+)?(?:come|comes|take|taken|pull|pulled|slip|slipped|get|prise|pry|shrug)'
    r'(?:\s+(?!eyes\b|gaze\b)\w+){0,2}?\s+off\b'
    r'|\b(?:stuck|clings?|clinging|clung|seiz(?:e|es|ed|ing)|holds?\s+fast|held\s+fast|'
    r'bound\s+to\s+(?:him|her|them|you|me|us|his|their|its))\b',
    re.IGNORECASE)
PRONOUN = re.compile(r'\b(?:it|he|she|they|him|her|them)\b', re.IGNORECASE)
# Gated words that describe the curse's action, not the item, so they do not make a sentence about it.
NOT_REFERENCES = ('curse', 'cursed', 'remove', 'removed', 'unfasten', 'unclasp', 'hex', 'jinx', 'attune', 'attuned',
                  'attunement', 'attuning', 'wearer', 'bearer', 'wielder', 'user', 'owner', 'holder', 'willingly')
MAX_CONDITIONS = 3000
START = re.compile(r'^[ \t]*(?P<fence>```|~~~)tableforge-item-reveals[ \t]*(?:\r?\n|$)',
                   re.MULTILINE | re.IGNORECASE)
LOOT_CONTROL = re.compile(r'^[ \t]*(?:```|~~~)[ \t]*tableforge-item(?:-[a-z]*)?', re.I | re.M)
# Leak check vocabulary. Stop words carry no meaning; common narration words are too ordinary to
# identify a hidden property on their own.
STOP_WORDS = frozenset('''a an the and or of to in on at by for with from as is are was were be been being it its
this that these those you your yours their they them he she his her we our us can cannot could not no into onto
than then when while until after before each any all one two three has have had does did do will would should
may might must also only if so but nor such there here which who whom what how'''.split())
COMMON_WORDS = frozenset('''dark light end ends ended leave leaves left mark marks marked try tries tried trying
example broken break breaks hand hands time times turn turns take takes taken make makes made see sees seen look
looks feel feels felt item items creature creatures within feet foot round rounds action actions bonus minute
minutes hour hours point points roll rolls check checks once still again away back down over under more less
like just even well long short first last next same other another something nothing someone anyone use uses
used using'''.split())
# A sentence leaks gated text when it shares this many distinctive words with one gated sentence,
# or this share of that sentence's content words (and at least MIN_SHARED of them).
DISTINCTIVE_SHARED = 3
STRICT_DISTINCTIVE_SHARED = 1
OVERLAP_RATIO = 0.6
MIN_SHARED = 3
# Unpublished ordinary property sentences of at least this many words may not be quoted in prose.
PROPERTY_SENTENCE_WORDS = 4
# A short sentence ("The clasp locks.") leaks when every one of its content words is distinctive to one
# hidden sentence, or when a hidden sentence this short appears verbatim.
SHORT_SENTENCE_WORDS = 4
INSTRUCTIONS = '''The authored treasure records are private reference. An item in a nearby area or treasure list
is not proof that it is visible, found, handled, or held. Keep found items separate from items a character takes.
Use the visible name in prose until a fuller identity is established. Do not invent value, powers, or additional loot.

Report new stages in order in a single fenced tableforge-item-reveals block before the final Location marker.
Use {"reveals":[{"itemId":"item-id","stage":"seen"}]}. The runtime publishes accepted details, so keep private
names, properties, prices, secrets, and bonus numbers out of prose and suggested replies until published. Sight gives
concrete physical features only. Handling lets the character feel magic without a check. Use seen and handled only
for what actually happens. Do not identify another instance because it matches one the party knows. A matching item
may look familiar, but describe it only as resembling the identified one until it is identified itself. Use the
recorded item numbers to distinguish otherwise identical items. Never use a consumed item again.

Resolve actual declared actions from the current IC contributions. For handling include sourceMessageId for the
acting character and accessible:true. Use taken:true on a handled record (or stage "taken" for an item already
handled) only when the character takes the tracked item with them. Examining it or taking only some of a
container's contents does not take the container. If the pickup happens in an area the party passes through
during the beat, include roomNumber for where the character reached and picked up the item.
For these intermediate-room pickups, both "taken" and "handled" with taken:true REQUIRE pickupIntent.
Example: {"itemId":"sweets","stage":"taken","accessible":true,"sourceMessageId":42,"roomNumber":2,
"pickupIntent":{"scope":"wholeItem","quote":"pick up the bag of gummies"}}.
Copy the exact pickup clause from that IC message, including the verb and its whole target (container name
or item number, not just the contents). Never paraphrase or omit negation. Cite an actual whole-item pickup
that leaves the item carried at the end of the beat. If it was put back and picked up again, cite the later
pickup. A conditional or declined pickup does not establish possession. Taking some contents is
scope "contentsOnly": never report taken for it. If handling actually occurs in an occupied area, report
"handled" without taken and with pickupIntent {"scope":"contentsOnly","quote":"take two gummies"}.
If a whole pickup is unclear, leave possession unchanged. Keep the final
Location marker at the party's ending area. The party can use a taken item
anywhere; any other item can be used only in the area where it was found. When the party sets a carried item down and
leaves it, send stage "dropped" with roomNumber for the area; it can then be used only there until taken again. When
it leaves the party for good (given away, sold, destroyed, lost), send stage "parted". A "corrected" fact is a
Pilot's correction of where the item is; it overrides earlier taken or dropped facts. An accessible item in the shared
bag can be taken out and touched. A sighting, question, or hypothetical action is not access or a declaration.
Clarify an ambiguous actor or item before spending time or consuming anything.

For identification use stage "identified", sourceMessageId, accessible:true, and method "identify" or "shortRest".
For a completed Short Rest include attempt:{"startMinute":0,"elapsedMinutes":60,"interrupted":false,
"contactThroughout":true,"duringLongRest":false}. Count one item per participant during a completed 60-minute Short
Rest. Participants can work in parallel. When a character declares separate Short Rests and completes them in
the same beat, report each with its own non-overlapping time window, even if they cite the same contribution.
For Identify include attempt:{"startMinute":0,"elapsedMinutes":1,
"interrupted":false,"contactThroughout":true,"casting":"spell","eligible":true}. Use casting:"ritual" and exactly
11 minutes for a ritual. Confirm the caster's access to the spell and its components and either a spell slot or ritual
eligibility. Use one item per casting with contact throughout. Count startMinute from the same beat timeline to
avoid overlapping castings and rests for one character. Separate Short Rest identification from Long Rest time.
Reveal nothing from an interrupted or unfinished attempt. A declared action can resolve when the fiction allows the
full time to elapse. Describe that elapsed time or interruption in the fiction. Identification does not attune or equip.
Use the visible name in prose for items being identified in this response. The runtime publishes their identity
and authored properties after validating the reveal.

Attuning takes its own Short Rest focused on that one item, never the rest used to identify something. Report it as
stage "attuned" with sourceMessageId, accessible:true, method "shortRest", and the same Short Rest attempt fields.
Cite the attuning character's own message that explicitly attunes or bonds with that item by name (or "it"). A
message that only looks at, holds, asks about, or refuses attunement does not count; ask the player instead.

Players may experiment using the item's actual activation and attunement requirements. Ask for any needed player
roll or decision. Use stage "observed" with an observation string to record established, observable effects. When a
character uses up a consumable, use stage "consumed" and include the observed effect, if any, in observation. When
the effect is plain in the fiction (wounds close, the drinker floats), add effectObserved:true; TableForge then
publishes the item's identity with the consume record. Leave it out when the effect is hidden, delayed, or unclear;
the item then stays unnamed. A deliberate taste of an ordinary
potion can reveal its properties with method "taste" on stage "identified". Tasting does not consume the dose. Use
sourceMessageId and accessible:true for observed, consumed, and taste. In combat aftermath use source:"combatOutcome"
and accessible:true for handling, observation or consumption established by the accepted human report.

Follow the authored specialRevealConditions. Gated sections such as a curse, sentience, or other secret stay
private. Ordinary identification never publishes them. Until the gated text is published, do not report observed
records for that item (the runtime holds them back), and do not foreshadow it: no "cursed", "hexed", "stuck",
"clings", "will not come off", "cannot remove", "does not budge" or similar words about that item, or about "it",
anywhere in a paragraph that mentions the item. Set magicSensed:false on a handled reveal only if the item
conceals magic on touch. When the authored trigger occurs, report stage "exception" with sourceMessageId,
accessible:true, triggerMet:true, and method "attunement" or "event". Cite the IC message of the character who
triggers it. The runtime checks the recorded state first: that character must have handled the item in an earlier
response and be with it now, and an item that requires attunement needs that character's attunement recorded in an
earlier response. An event trigger is your judgment; the runtime cannot verify the fiction, so every gated reveal is
recorded with its cited message for the Pilot to audit. It then publishes the authored gated text. For legacy
structured secrets use stage "secret" with secretId, method, triggerMet:true, sourceMessageId and accessible:true.

If a definition is missing, the Pilot's Review Context lists the source gap. Describe only established facts and
never invent a mechanical result or price.'''


def text_field(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit and not any(
        ord(char) < 32 for char in value if char not in '\r\n\t')


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def valid_price(value):
    if type(value) not in (int, float):
        return False
    amount = Decimal(str(value))
    return amount.is_finite() and 0 <= amount <= 90_071_992_547_409 and amount.as_tuple().exponent >= -2


def unmarked(text):
    """Drop Markdown emphasis so "*Curse.*" and "**Curse:**" read as labels."""
    return re.sub(r'[*_]+', '', text)


def label_name(label):
    label = ' '.join(label.lower().split())
    return {'cursed': 'curse', 'secrets': 'secret', 'hidden properties': 'hidden property'}.get(label, label)


def mentions_curse(text):
    """Does text say this item itself is cursed (see SELF_CURSED)? Curses on other subjects, the Remove
    Curse and Bestow Curse spells, and similar ordinary rules do not count. Labels are found separately."""
    if not isinstance(text, str):
        return False
    return bool(SELF_CURSED.search(BENIGN_CURSE.sub(' ', CURSE_SPELL.sub(' ', unmarked(text)))))


def gated_label(line, sentient):
    """The gated label that starts a section in this line, if any."""
    match = LINE_LABEL.search(line) or INLINE_CURSE_LABEL.search(line)
    # A Personality section belongs to a sentient item; elsewhere the word is flavor.
    if match and label_name(match['label']) == 'personality' and not sentient:
        match = INLINE_CURSE_LABEL.search(line)
    return match


def split_gated(properties):
    """Split authored rules into ordinary text and gated sections.

    Returns the ordinary text, the (label, text) sections, and whether a label had nothing to gate.
    A label with text after it ("Curse: You cannot remove it.") gates the rest of its paragraph. A label
    standing alone ("**Curse.**" on its own line, or "Curse:" before a list) gates everything after it
    up to the next label. An unlabelled sentence that calls the item cursed gates the rest of its
    paragraph. When in doubt, more text stays private.
    """
    text = unmarked(properties)
    sentient = bool(SENTIENT.search(text))
    ordinary, sections = [], []
    current = None
    for line in text.splitlines():
        if not line.strip():
            if current and not current['heading']:
                current = None
            continue
        match = gated_label(line, sentient)
        if match:
            before, after = line[:match.start()].strip(), line[match.end():].strip()
            if before:
                (current['texts'] if current else ordinary).append(before)
            current = {'label': label_name(match['label']), 'texts': [after] if after else [], 'heading': not after}
            sections.append(current)
            continue
        if current:
            current['texts'].append(line.strip())
            continue
        parts = re.split(r'(?<=[.!?])\s+', line)
        cursed = next((index for index, part in enumerate(parts) if mentions_curse(part)), None)
        if cursed is None:
            ordinary.append(line)
            continue
        if cursed:
            ordinary.append(' '.join(parts[:cursed]))
        current = {'label': 'curse', 'texts': [' '.join(parts[cursed:]).strip()], 'heading': False}
        sections.append(current)
    incomplete = any(not section['texts'] for section in sections)
    gated = [(section['label'], ' '.join(section['texts'])) for section in sections if section['texts']]
    return '\n'.join(part for part in ordinary if part.strip()).strip(), gated, incomplete


def condition_methods(conditions):
    """Read which identification methods an authored condition allows or excludes.

    Returns four sets of methods: those that open the gated sections unconditionally, those that open
    them only once the item's attunement is recorded, those whose stated condition TableForge cannot
    verify (they stay hidden), and those excluded from ordinary identification.

    A clause that names a method, says it reveals, and names a gated section (a curse, sentience, a
    secret) opens that section. Any conditional word (only, if, when, while, after, until, but,
    requires, attuned, which, that, to a creature, ...) makes the clause conditional; a semicolon does
    not split a sentence that carries one. Attunement is the only condition TableForge checks, and a
    condition text that mentions attunement anywhere opens a method only after attunement. A clause
    that names a method, a negation and identification failing ("Short Rest identification fails")
    excludes ordinary identification by that method. Anything else changes nothing, so gated text
    stays private unless the author explicitly and unconditionally opens it.
    """
    allows, after_attunement, unverifiable, excludes = set(), set(), set(), set()
    if not isinstance(conditions, str):
        return allows, after_attunement, unverifiable, excludes
    conditions = conditions[:MAX_CONDITIONS]
    for sentence in CONDITION_SENTENCE.split(conditions):
        clauses = [sentence] if CONDITIONAL.search(sentence) else sentence.split(';')
        for clause in clauses:
            methods = {name for name, pattern in METHOD_NAMES.items() if pattern.search(clause)}
            if not methods:
                continue
            gated = GATED_WORD.search(CURSE_SPELL.sub('', clause))
            negated = NEGATION.search(clause)
            if gated and REVEALS.search(clause) and not negated:
                if not CONDITIONAL.search(clause):
                    allows |= methods
                elif ATTUNEMENT_WORD.search(clause) and not CONDITIONAL.search(ATTUNE_PHRASE.sub(' ', clause)):
                    after_attunement |= methods
                else:
                    unverifiable |= methods
            elif not gated and negated and IDENTIFY_FAILS.search(clause):
                excludes |= methods
    if ATTUNEMENT_WORD.search(conditions):
        # "Identify reveals the curse." beside any mention of attunement waits for attunement.
        after_attunement |= allows
        allows = set()
    return allows, after_attunement - unverifiable, unverifiable, excludes


def stem(word):
    """Fold inflections together: curse/cursed/curses, remove/removed/removing, property/properties."""
    if word.endswith('ies') and len(word) > 4:
        return word[:-3] + 'y'
    for suffix in ('ing', 'ed', 'es', 'er', 's'):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith('ss'):
            word = word[:-len(suffix)]
            if len(word) > 3 and word[-1] == word[-2] and word[-1] not in 'lsz':
                word = word[:-1]
            break
    return word[:-1] if word.endswith('e') and len(word) > 3 else word


COMMON_STEMS = frozenset(stem(word) for word in COMMON_WORDS)


def content_words(text):
    words = set()
    for word in re.findall(r'[a-z0-9]+', text.casefold()):
        if len(word) < 3 or word in STOP_WORDS or word in COMMON_WORDS:
            continue
        word = stem(word)
        if word not in COMMON_STEMS:
            words.add(word)
    return words


def sentences(text):
    return [part for part in SENTENCE.split(text or '') if part.strip()]


def name_hidden(name, public, gated):
    """Keep a true name private when it names a gated property, e.g. "Armor of Vulnerability"."""
    private = content_words(' '.join(gated))
    return bool((content_words(name) - content_words(public)) & private)


def catalog_item(record, room_number, index):
    base = record.get('concreteBaseForm')
    form = ' '.join(MAGIC_BONUS.sub('', base).split()) if text_field(base, 1000) else ''
    # Some catalog forms name the contents, e.g. "Vial of fire-resistance potion".
    form = re.sub(r'\b(vial|bottle|flask) of .+\bpotion$', r'\1 of liquid', form, flags=re.I)
    rarity = record.get('rarity')
    rarity = ' '.join(rarity.split()).lower() if isinstance(rarity, str) else ''
    category, reward = record.get('category'), record.get('rewardType')
    attunement = record.get('attunement')
    required = attunement.get('required') if isinstance(attunement, dict) else None
    prerequisite = attunement.get('prerequisite') if isinstance(attunement, dict) else None
    prerequisite = None if blank(prerequisite) else prerequisite
    conditions = record.get('specialRevealConditions')
    conditions = None if blank(conditions) else conditions
    properties = record.get('rulesText')
    ordinary, sections, incomplete = split_gated(properties) if isinstance(properties, str) else ('', [], False)
    synthesized = False
    reason = None
    if isinstance(conditions, str) and len(conditions) > MAX_CONDITIONS:
        reason = f'specialRevealConditions is longer than {MAX_CONDITIONS} characters'
    elif incomplete:
        reason = 'rulesText has a gated label with no text after it'
    elif conditions is None and sections:
        synthesized = True
        conditions = ('Ordinary identification does not reveal the gated sections. Disclose them only when their '
                      'effects become evident in play.')
    elif conditions is None and mentions_curse(record.get('description')):
        reason = 'its description mentions a curse that rulesText does not label'
    elif conditions is not None and not sections and isinstance(properties, str):
        reason = 'specialRevealConditions is present but rulesText labels no gated section'
    allows, after_attunement, unverifiable, excludes = condition_methods(conditions if reason is None else None)
    missing = reason is not None or not (
        form and text_field(category, 160) and text_field(properties, 12000)
        and (rarity in VALUES or rarity in UNPRICED_RARITIES) and reward in REWARD_TYPES and type(required) is bool
        and (prerequisite is None or (required and text_field(prerequisite, 300)))
        and (conditions is None or text_field(conditions, 3000)))
    gated = [text for _, text in sections]
    return {
        'id': f'loot-{room_number}-{index}', 'catalogId': record['id'],
        'roomNumber': room_number, 'treasureIndex': index, 'visibleName': form or 'An item',
        'visibleDescription': '', 'magical': True, 'rarity': rarity,
        'unpriced': rarity in UNPRICED_RARITIES,
        'consumable': reward == 'consumable', 'potion': isinstance(category, str) and category.strip().lower() == 'potion',
        'identifiedName': record['name'], 'properties': properties, 'ordinaryProperties': ordinary,
        'gated': gated, 'gatedLabels': sorted({label for label, _ in sections}),
        'gatedRevealMethods': sorted(allows), 'gatedRevealAfterAttunement': sorted(after_attunement),
        'gatedRevealUnverifiable': sorted(unverifiable), 'excludedMethods': sorted(excludes),
        'triggerNeedsAttunement': bool(required) and bool(gated) and (
            synthesized or bool(ATTUNEMENT_WORD.search(conditions or ''))),
        'nameHidden': bool(gated) and name_hidden(record['name'], f'{form} {ordinary}', gated),
        'requiresAttunement': required, 'attunementPrerequisite': prerequisite,
        'specialRevealConditions': conditions, 'definitionMissing': missing,
        **({'missingReason': reason} if reason else {}),
    }


def is_catalog_item(item):
    return 'concreteBaseForm' in item or type(item.get('id')) is int or 'rewardType' in item


def read_report(run_data):
    """Validate an optional run-data extension.

    Returns the items indexed by local item ID, Pilot warnings, and the room slots of ignored
    records. Only permanent and consumable LootForge records are magic rewards.
    """
    records = run_data.get(RESOURCE)
    # An absent or null list means the cartridge has treasure names only.
    if records is None:
        return {}, [], set()
    if not isinstance(records, list):
        raise ValueError('treasureItems must be a list')
    rooms = {room['roomNumber']: room for room in run_data.get('rooms') or []
             if isinstance(room, dict) and type(room.get('roomNumber')) is int}
    expected = {}
    for room_number, room in rooms.items():
        names = room.get('treasure', [])
        if not isinstance(names, list) or any(not text_field(name, 160) for name in names):
            raise ValueError(f'Area {room_number} treasure must list item names')
        expected.update({(room_number, index): name for index, name in enumerate(names)})
    items, slots, warnings, ignored = {}, set(), [], set()
    reserved = {(item.get('roomNumber'), item.get('treasureIndex')) for item in records if isinstance(item, dict)
                and type(item.get('roomNumber')) is int and type(item.get('treasureIndex')) is int}
    legacy = False

    def bind(item, name):
        room_number, index = item.get('roomNumber'), item.get('treasureIndex')
        if 'roomNumber' in item and 'treasureIndex' in item:
            return room_number, index
        matches = [(number, pos) for (number, pos), label in expected.items()
                   if (number, pos) not in slots | reserved and label.casefold() == name.casefold()
                   and ('roomNumber' not in item or number == room_number)
                   and ('treasureIndex' not in item or pos == index)]
        if not matches or len({number for number, _ in matches}) > 1:
            return None
        return matches[0]

    for item in records:
        if not isinstance(item, dict):
            raise ValueError('Each treasure item must be an object')
        item_id, room_number, index = (item.get(k) for k in ('id', 'roomNumber', 'treasureIndex'))
        if is_catalog_item(item):
            name = item.get('name')
            label = name.strip() if isinstance(name, str) and name.strip() else f'LootForge item {item_id}'
            reward = item.get('rewardType')
            if reward not in REWARD_TYPES:
                slot = bind(item, name) if isinstance(name, str) else None
                if slot in expected and slot not in slots:
                    slots.add(slot)
                    ignored.add(slot)
                shown = 'missing' if reward is None else repr(reward)[:40]
                warnings.append(f'{label[:160]}: rewardType {shown} is not a magic reward, so TableForge ignores '
                                'this LootForge record.')
                continue
            if type(item_id) is not int or item_id < 0 or not text_field(name, 160):
                raise ValueError('A LootForge item needs its catalog ID and name')
            slot = bind(item, name)
            if slot is None:
                raise ValueError(f'{name} needs an unambiguous room treasure binding')
            room_number, index = slot
            item = catalog_item(item, room_number, index)
            item_id = item['id']
        else:
            legacy = True
        if not isinstance(item_id, str) or not ID.fullmatch(item_id) or item_id in items:
            raise ValueError('Treasure item IDs must be unique and use letters, digits, hyphens or underscores')
        slot = (room_number, index)
        if type(room_number) is not int or type(index) is not int or slot not in expected or slot in slots:
            raise ValueError(f'Treasure item {item_id} must match one unique room treasure entry')
        label = f'Area {room_number}, {rooms[room_number]["treasure"][index]}'
        if 'catalogId' in item:
            items[item_id] = item
            slots.add(slot)
            continue
        if not all(text_field(item.get(key), limit) for key, limit in (
            ('visibleName', 160), ('visibleDescription', 1000), ('source', 240)
        )) or type(item.get('magical')) is not bool:
            raise ValueError(f'{label} needs a visible name, description, source and magical status')
        magic_on_sight = item.get('magicOnSight', False)
        if type(magic_on_sight) is not bool or (magic_on_sight and not item['magical']):
            raise ValueError(f'{label} has an invalid magicOnSight flag')
        price = item.get('valueGp')
        unpriced = item.get('unpriced', False)
        if type(unpriced) is not bool or (price is not None and (not valid_price(price) or unpriced)):
            raise ValueError(f'{label} has an invalid price')
        if item['magical']:
            rarity = item.get('rarity')
            if not text_field(rarity, 160) or not isinstance(item.get('consumable'), bool) or (
                price is not None or unpriced == (rarity in VALUES)
            ):
                raise ValueError(f'{label} needs a supported rarity and consumable flag, or an explicit unpriced rarity')
            if not text_field(item.get('identifiedName'), 160) or not text_field(item.get('properties'), 3000) or (
                type(item.get('requiresAttunement')) is not bool
            ):
                raise ValueError(f'{label} needs its identified name, properties and attunement requirement')
        elif price is None and not unpriced:
            raise ValueError(f'{label} needs a mundane valueGp or an explicit unpriced flag')
        secrets = item.get('secrets', [])
        if not isinstance(secrets, list) or any(not isinstance(secret, dict) or not all(
            text_field(secret.get(key), limit) for key, limit in (('id', 80), ('trigger', 800), ('description', 1800))
        ) or not ID.fullmatch(secret['id']) or not isinstance(secret.get('revealOn'), list)
            or not secret['revealOn'] or any(method not in SECRET_METHODS for method in secret['revealOn'])
            for secret in secrets):
            raise ValueError(f'{label} has invalid secret descriptions or reveal triggers')
        if len({secret['id'] for secret in secrets}) != len(secrets):
            raise ValueError(f'{label} repeats a secret ID')
        items[item_id] = item
        slots.add(slot)
    # Legacy item lists must describe every named treasure. LootForge lists may cover some or none.
    if expected.keys() - slots and legacy:
        room_number, index = min(expected.keys() - slots)
        raise ValueError(f'Area {room_number} is missing details for {rooms[room_number]["treasure"][index]}')
    return items, warnings, ignored


def read_items(run_data):
    """Validate an optional run-data extension and index it by local item ID."""
    return read_report(run_data)[0]


def missing_definitions(rooms, items, ignored=()):
    defined = {(item['roomNumber'], item['treasureIndex']) for item in items.values()
               if not item.get('definitionMissing')}
    reasons = {(item['roomNumber'], item['treasureIndex']): item['missingReason'] for item in items.values()
               if item.get('missingReason')}
    return [f'Area {room["roomNumber"]}: {", ".join(missing)}' for room in rooms
            if isinstance(room.get('treasure'), list)
            and (missing := [str(name) + (f' ({reasons[(room["roomNumber"], index)]})'
                                          if (room['roomNumber'], index) in reasons else '')
                            for index, name in enumerate(room['treasure'])
                            if (room['roomNumber'], index) not in defined
                            and (room['roomNumber'], index) not in ignored])]


def history(events):
    """Every published item record in order, with the message it cites.

    A Pilot location correction reads as one more record, keyed "corrected" ("corrected-2" and so on),
    citing the chat message the Pilot chose. It changes only where the item is.
    """
    for event in events:
        if event['kind'] == EVENT:
            payload = json.loads(event['body'])
            for reveal in payload['reveals']:
                yield reveal, payload.get('messageId')
        elif event['kind'] == CORRECTION_EVENT:
            payload = json.loads(event['body'])
            yield payload, payload.get('sourceMessageId')


def published(events):
    facts = {}
    for reveal, _ in history(events):
        facts.setdefault(reveal['itemId'], {})[reveal['key']] = reveal['text']
    return facts


def stage_name(key):
    """The stage a published key records: "taken-2" is a later pickup, "observed-3" a later observation."""
    return key.split('-', 1)[0]


HANDLING_STAGES = ('handled', 'taken', 'identified', 'attuned', 'consumed', 'dropped')


def recorded(events):
    """The small amount of state reveals depend on, per item.

    Returns who is attuned, the Short Rest claims, who has touched the item (a handled, taken,
    identified, attuned, consumed or dropped stage citing them; an observation alone does not count),
    and where it is: "carried", "parted", or the room it was dropped in. Leaving an item behind or
    parting with it ends its attunement.
    """
    attuned, rests, handlers, places = {}, set(), {}, {}
    for reveal, _ in history(events):
        item_id = reveal['itemId']
        stage = stage_name(reveal['key'])
        if reveal.get('attunedBy'):
            attuned[item_id] = reveal['attunedBy']
        if rest := reveal.get('rest'):
            rests.add((rest.get('playerId'), rest.get('messageId')))
        if reveal.get('by') and stage in HANDLING_STAGES:
            handlers.setdefault(item_id, set()).add(reveal['by'])
        if stage == 'taken':
            places[item_id] = 'carried'
        elif stage == 'dropped':
            places[item_id] = reveal.get('room')
            attuned.pop(item_id, None)
        elif stage == 'parted':
            places[item_id] = 'parted'
            attuned.pop(item_id, None)
        elif stage == 'corrected':
            # A correction only moves the item; it is not handling and leaves attunement as it was.
            places[item_id] = reveal['place']
    return attuned, rests, handlers, places


STATUSES = {'handled': 'Handled', 'identified': 'Identified', 'attuned': 'Attuned', 'consumed': 'Consumed',
            'dropped': 'Left behind', 'parted': 'Gone'}


def journal(events):
    # held is the status an item had while the party held it, so moving it back by correction restores it.
    rows, handled, held = {}, set(), {}
    for reveal, message_id in history(events):
        item_id, stage = reveal['itemId'], stage_name(reveal['key'])
        row = rows.setdefault(item_id, {
            'id': item_id, 'number': reveal.get('number'), 'details': [], 'status': 'Seen',
        })
        row['details'].append({'text': reveal['text'], 'messageId': message_id})
        if name := (reveal.get('identification') or {}).get('name'):
            row['identifiedName'] = name
        status = STATUSES.get(stage)
        if stage == 'taken' and row['status'] == 'Left behind':
            status = 'Handled'
        if stage == 'corrected':
            row['details'][-1]['correction'] = {key: reveal.get(key) for key in
                                                ('place', 'playerId', 'playerName', 'character', 'beat', 'createdAt')}
            status = correction_status(reveal['place'], row['status'], held.get(item_id),
                                       item_id in handled)
        if stage == 'handled':
            handled.add(item_id)
        if stage in ('dropped', 'parted'):
            # Leaving the item or parting with it really ends attunement, so it cannot come back.
            held[item_id] = 'Identified' if row.get('identifiedName') else None
        row['revision'] = len(row['details'])
        if status:
            row['status'] = status
        if row['status'] in ('Handled', 'Identified', 'Attuned'):
            held[item_id] = row['status']
    return list(rows.values())


def correction_status(place, status, held, handled):
    """The Journal status after a location correction; identified or attuned items keep theirs.

    Moving an item back to the party restores the status it had while held, so a correction that
    undoes a mistaken one also undoes its effect on the Journal."""
    if type(place) is int:
        return 'Left behind'
    if status in ('Left behind', 'Gone'):
        return held or ('Handled' if handled else 'Carried')
    return 'Carried' if status == 'Seen' else None


class CorrectionConflict(ValueError):
    pass


def correct_place(events, item_id, place, rooms, revision):
    """Validate a Pilot's correction of where a discovered item is and return its record.

    place is "carried" or an area number from the cartridge (rooms). The correction is appended; earlier
    records stay as they are, so a mistaken correction is undone by another one. It cannot touch an item
    that was used up, and it does not mark anything handled, identified or attuned.
    """
    row = next((entry for entry in journal(events) if entry['id'] == item_id), None)
    known = published(events).get(item_id, {})
    if row is None or 'seen' not in known:
        raise ValueError('Only an item the party has discovered can be corrected')
    if type(revision) is not int or revision != row['revision']:
        raise CorrectionConflict('This item changed since you opened it. Review its latest record.')
    if 'consumed' in known:
        raise ValueError('This item was used up; a location correction cannot bring it back')
    if place != 'carried' and (type(place) is not int or place not in rooms):
        raise ValueError('Choose Carried by the party or an area from the adventure')
    if recorded(events)[3].get(item_id) == place:
        raise ValueError('The item is already recorded there')
    name = next((reveal.get('name') for reveal, _ in history(events)
                 if reveal['itemId'] == item_id and reveal['key'] == 'seen'), None) or 'Item'
    count = sum(stage_name(key) == 'corrected' for key in known)
    where = 'carried by the party' if place == 'carried' else f'left in Area {place}'
    return {'itemId': item_id, 'key': 'corrected' if not count else f'corrected-{count + 1}', 'name': name,
            'text': f'{name}. Location corrected by a Pilot: {where}.', 'place': place}


def public_context(events):
    return [{'number': row['number'], 'status': row['status'],
             'facts': [entry['text'] for entry in row['details']]} for row in journal(events)]


def has_private_details(items, learned):
    for item in items:
        known = learned.get(item['id'], {})
        stage = 'identified' if item['magical'] else 'handled'
        conditions_pending = item.get('specialRevealConditions') and not (item.get('gated') and 'gated' in known)
        if stage not in known or conditions_pending or any(
            'secret-' + secret['id'] not in known for secret in item.get('secrets', [])
        ):
            return True
    return False


def extract(text):
    start = START.search(text)
    if not start:
        if LOOT_CONTROL.search(text):
            raise ValueError('The AI-DM returned unfinished loot reveal metadata. Retry the beat.')
        return text, []
    end = re.compile(r'^[ \t]*' + start['fence'] + r'[ \t]*\r?$', re.MULTILINE).search(text, start.end())
    if not end:
        raise ValueError('The AI-DM returned unfinished loot reveal metadata. Retry the beat.')
    rest = text[end.end():]
    if LOOT_CONTROL.search(rest) or LOOT_CONTROL.search(text[:start.start()]):
        raise ValueError('The AI-DM returned more than one loot reveal block. Retry the beat.')
    try:
        records = json.loads(text[start.end():end.start()])['reveals']
        if isinstance(records, list) and len(records) <= 100:
            return text[:start.start()].rstrip() + '\n' + rest.lstrip(), records
    except (KeyError, ValueError, TypeError):
        pass
    raise ValueError('The AI-DM returned invalid loot reveal metadata. Retry the beat.')


def table_value(item):
    if item.get('unpriced') or item.get('rarity') in UNPRICED_RARITIES:
        return None
    if item['magical']:
        return Decimal(VALUES[item['rarity']]) / (2 if item['consumable'] else 1)
    return Decimal(str(item['valueGp']))


def resale_value(amount):
    """Half the value, rounded down to a whole copper piece."""
    return (amount / 2).quantize(Decimal('0.01'), rounding=ROUND_FLOOR)


def price_text(item):
    amount = table_value(item)
    if amount is None:
        return 'No standard value is listed.'
    return f'Table value {amount.normalize():,f} gp. Sale value {resale_value(amount).normalize():,f} gp.'


def attempt_window(record, method=None):
    attempt = record.get('attempt')
    method = method or record.get('method')
    if not isinstance(attempt, dict) or attempt.get('interrupted') is not False or (
        attempt.get('contactThroughout') is not True
    ):
        return None, 'the attempt was interrupted, unfinished, or lacked contact throughout'
    start, elapsed = attempt.get('startMinute'), attempt.get('elapsedMinutes')
    if type(start) is not int or type(elapsed) is not int or start < 0:
        return None, 'the attempt needs whole-minute startMinute and elapsedMinutes'
    if method == 'shortRest':
        if elapsed < 60:
            return None, 'a Short Rest needs at least 60 minutes'
        if attempt.get('duringLongRest') is not False:
            return None, 'a Short Rest needs duringLongRest:false'
    else:
        required = {'spell': 1, 'ritual': 11}.get(str(attempt.get('casting')))
        if required is None:
            return None, 'Identify needs casting "spell" or "ritual"'
        if elapsed != required:
            return None, f'Identify cast as a {attempt.get("casting")} takes exactly {required} minute' + (
                's' if required > 1 else '')
        if attempt.get('eligible') is not True:
            return None, 'the caster was not confirmed eligible to cast Identify'
    return (start, start + elapsed), None


def words(text):
    return ' ' + ' '.join(re.findall(r'\w+', text.casefold())) + ' '


def gated_text(item, known):
    """Authored hidden text for an item that the party has not yet learned."""
    texts = [secret['description'] for secret in item.get('secrets', [])
             if 'secret-' + secret['id'] not in known]
    # Gated text stays protected even when the definition is incomplete and publishes nothing.
    if 'gated' not in known:
        texts += item.get('gated', [])
    return texts


def public_properties(item):
    """Authored properties ordinary identification may publish: catalog rules without gated sections."""
    if 'catalogId' in item:
        return item.get('ordinaryProperties') or ''
    return item.get('properties') or ''


def reference_words(item):
    """Words that make a passage about this item: its names, and the distinctive physical words of its
    hidden sections ("clasp"), but not the words that describe the curse acting ("remove", "wearer")."""
    names = content_words(' '.join(filter(None, [item.get('visibleName'), item.get('identifiedName')])))
    public = content_words(' '.join(filter(None, [item.get('visibleName'), item.get('visibleDescription'),
                                                  public_properties(item)])))
    excluded = {stem(word) for word in NOT_REFERENCES}
    return names | (content_words(' '.join(item.get('gated', []))) - public - excluded)


def refers_to(text, item, number, references):
    if number is not None and re.search(rf'\bitem\s+{number}\b', text, re.IGNORECASE):
        return True
    return bool(references & content_words(text))


CONTAINER_NAME = (r'(?:bag|sack|pouch|box|chest|bottle|vial|jar|flask|basket|case|packet|crate|barrel|'
                  r'cask|tin|container|quiver|jug|bundle|pack)')
CONTAINER_CONTENTS = re.compile(rf'\b({CONTAINER_NAME})\s+of\s+(.+)', re.IGNORECASE)
# Accept the same pickup verbs in ordinary present, past, and progressive forms.
PICKUP_UP = r'(?:pick|scoop)(?:s|ed|ing)?'
PICKUP_VERB = (rf'(?:{PICKUP_UP}\s+up|tak(?:e|es|en|ing)|took|grab(?:s|bed|bing)?|collect(?:s|ed|ing)?|'
               r'retriev(?:e|es|ed|ing)|pocket(?:s|ed|ing)?|stow(?:s|ed|ing)?|bring(?:s|ing)?|brought|'
               r'carr(?:y|ies|ied|ying)|get(?:s|ting)?|got(?:ten)?)')
PLACEMENT_VERB = r'(?:put(?:s|ting)?|set(?:s|ting)?|plac(?:e|es|ed|ing))'
PLACEMENT_PARTICLE = r'(?:back(?:\s+down)?|down(?:\s+back)?)'
PARTY_STORAGE = (r"(?:my|our|the shared|the party(?:['’]s)?)\s+(?:[\w-]+\s+){0,2}"
                 rf'(?:{CONTAINER_NAME}|backpack|inventory|pocket|satchel|saddlebag|rucksack|knapsack|'
                 r'haversack|purse|wallet|holster|sheath|bandolier)s?\b')
CONTAINMENT = r'(?:in|into|inside(?:\s+of)?|within)'
ON_PERSON = (r'(?:on|onto|over|around|across|under|in|into|against)\s+(?:my|our)\s+(?:[\w-]+\s+){0,2}'
             r'(?:shoulders?|back|hands?|arms?|wrists?|neck|chest|waist|hips?|belt|fingers?|head|body|person|'
             r'feet|foot|ankles?|legs?)\b')
CARRIED_DESTINATION = rf'(?:{CONTAINMENT}\s+{PARTY_STORAGE}|{ON_PERSON})'
STORAGE_DESTINATION = re.compile(rf'\s*\b{CARRIED_DESTINATION}', re.IGNORECASE)
PICKUP_TARGET = re.compile(
    rf'\b{PICKUP_VERB}\s+'
    r'(?P<direct>.+?)(?=[.!?;,\n]|\b(?:and|or|nor|but|without|then|before|after|from|to|in|into|inside|within|out of|if|unless|provided)\b|$)'
    rf'|\b{PICKUP_UP}\s+(?P<split>[^.!?;,\n]+?)\s+up\b'
    rf'|\b{PLACEMENT_VERB}\s+(?:{PLACEMENT_PARTICLE}\s+)?'
    r'(?P<stored>(?:(?!\b(?:and|or|nor|but|then|before|after|without|if|unless)\b)[^.!?;,\n])+?)'
    rf'\s+(?:{PLACEMENT_PARTICLE}\s+)?{CARRIED_DESTINATION}', re.IGNORECASE)
COORDINATED_TARGET = re.compile(r'\s*(?:,\s*(?:and\s+)?|and\s+)'
                                r'(.+?)(?=[.!?;,\n]|\b(?:and|or|nor|but|without|then|before|after|from|to|with|on|onto|in|into|inside|within|out of|if|unless|provided)\b|$)', re.IGNORECASE)
NEGATED_PICKUP = re.compile(
    r"\b(?:not|never|without|cannot|neither|nor|[a-z]+n['’]t|dont|cant|wont|instead\s+of|rather\s+than)"
    # "Not only" and "not just" affirm the action rather than declining it.
    r'(?:\s+(?:ever|even|yet|really|(?!only\b)\w+ly))*'
    r'(?:\s+(?:(?:want|intend|plan|mean|choose|decide|try|attempt|need|going|about)\s+)?to'
    r'(?:\s+(?:ever|even|yet|really|(?!only\b)\w+ly))*)?\s+$', re.IGNORECASE)
ACTION_COORDINATION = re.compile(
    r'(?:(?!\b(?:but|then|before|after|instead|rather|however|although|though|yet|nevertheless|otherwise)\b)[^.!?;\n])*'
    r'\b(?:and|or|nor)\s+(?:(?:ever|even|also|\w+ly)\s+)*$', re.IGNORECASE)
SPECULATIVE_VERB = (r'(?:might|may|could|would|maybe|perhaps|possibly|consider(?:s|ed|ing)?|'
                    r'think(?:s|ing)?\s+(?:about|of)|thought\s+(?:about|of))')
SPECULATIVE_PICKUP = re.compile(rf'\b{SPECULATIVE_VERB}\s+(?:(?:I|we|you|he|she|they)\s+)?'
                                r'(?:(?:ever|even|\w+ly)\s+)*$', re.IGNORECASE)
CONDITIONAL_PICKUP = re.compile(
    r'\b(?:if|unless|suppose|whether|what happens when)\b[^,;.!?\n]*$'
    r'|(?:^|[;.!?\n]|\b(?:and|then)\b)\s*(?:if|unless|provided(?:\s+that)?)\b[^;.!?\n]*$',
    re.IGNORECASE)
TRAILING_CONDITION = re.compile(r'\s*,?\s*(?:if|unless|provided(?:\s+that)?)\b', re.IGNORECASE)
DROP_VERB = r'drop(?:s|ped|ping)?'
PUT_DOWN = rf'(?:{PLACEMENT_VERB}|{DROP_VERB}|leav(?:e|es|ing)|left)'
RELEASE_VERB = re.compile(rf'\b{PUT_DOWN}\b', re.IGNORECASE)
RELEASE_PARTICLE = rf'(?:{PLACEMENT_PARTICLE}|behind)'
CLAUSE_START = (r'\s*(?:(?:I|we|you|he|she|they|it)\s+)?(?:(?:also|just|then|\w+ly)\s+)*'
                rf'(?:{PICKUP_VERB}|{PUT_DOWN}|{SPECULATIVE_VERB}|drop|keep|return|ignore|examine|inspect|'
                r'hand|give|look|check|open|close|hide|use|do|don[’\']?t|not|'
                r'then|before|after|if|unless|provided|without|but|or|nor|instead|rather)\b')
NEW_CLAUSE = re.compile(CLAUSE_START, re.IGNORECASE)
RELEASE_BOUNDARY = (r'\b(?:then|or|nor|but|before|after|if|unless|provided|without|instead|rather)\b'
                    rf'|(?:\band\s+|,\s*(?:and\s+)?){CLAUSE_START}')
RELEASE_LOCATION = r'(?:on|onto|over|around|across|against|in|into|at|to|under|beside|by|near|inside|outside|within|where)'
RELEASE_OBJECT = rf'(?:(?!{RELEASE_BOUNDARY})[^.!?;\n])+?'
RELEASE_TARGET = re.compile(
    rf'\b{PUT_DOWN}\s+{RELEASE_PARTICLE}\s+(?P<split>.+?)(?=[.!?;,\n]|\b(?:and|or|nor|then|before|after|on|in|into|inside|within|to)\b|$)'
    rf'|\b{PUT_DOWN}\s+(?P<direct>{RELEASE_OBJECT})\s+{RELEASE_PARTICLE}\b'
    rf'|\b{PUT_DOWN}\s+(?P<placed>{RELEASE_OBJECT})(?=\s+\b{RELEASE_LOCATION}\b)'
    rf'|\b{DROP_VERB}\s+(?P<dropped>{RELEASE_OBJECT})(?=[.!?;,\n]|\b(?:and|or|nor|then|before|after|but|if|unless)\b|$)',
    re.IGNORECASE)
RELEASE_DESTINATION = re.compile(
    rf'\s*\b{RELEASE_LOCATION}\b'
    rf'(?:(?!{RELEASE_BOUNDARY})[^.!?;,\n])+', re.IGNORECASE)


def confirms_pickup(intent, said, item, number):
    """Verify affirmative evidence in the original IC text, not just the model's excerpt."""
    if not isinstance(intent, dict) or intent.get('scope') != 'wholeItem':
        return False
    quote = intent.get('quote')
    if not isinstance(quote, str) or not quote.strip() or quote not in said:
        return False

    visible = item['visibleName']
    container = CONTAINER_CONTENTS.search(visible)
    names = {words(visible)}
    if container:
        names.update((words(container[1]), words(container[0]), words(visible[:container.end(1)])))
    if number is not None:
        names.add(words(f'item {number}'))

    def target_name(target):
        name = re.sub(r'^(?:the|a|an|this|that|my|our)\s+', '', target.strip(), flags=re.IGNORECASE)
        name = re.sub(r'^(?:whole|entire)\s+', '', name, flags=re.IGNORECASE)
        return re.sub(r'(?:\s+(?:back|again|along|away|with me|with us))+$', '', name, flags=re.IGNORECASE)

    def whole_target(target):
        name = target_name(target)
        # A published number disambiguates otherwise identical containers.
        label = re.search(r'\s*\(item\s+(\d+)\)$', name, re.IGNORECASE)
        if label:
            if label[1] != str(number):
                return False
            name = name[:label.start()]
        if words(name) in names:
            return True
        # Allow omitted descriptors ("bag of gummies" for "bag of fish-shaped gummies"),
        # but require the container itself and keep the remaining words in order.
        target = words(name).split()
        authored = words(visible).split()
        if not target or not authored or target[-1] != authored[-1]:
            return False
        if container and container[1].casefold() not in target:
            return False
        remaining = iter(authored)
        return all(word in remaining for word in target)

    pickup_matches = list(PICKUP_TARGET.finditer(said))
    release_matches = [release for verb in RELEASE_VERB.finditer(said)
                       if (release := RELEASE_TARGET.match(said, verb.start()))]
    # Coordinated verbs can share a preceding negation or speculative modal.
    # A single placement can match both patterns, so retain its longest match.
    actions = {action.start(): action for action in sorted(pickup_matches + release_matches, key=lambda m: m.end())}
    unconfirmed = set()
    previous = None
    for action in sorted(actions.values(), key=lambda m: m.start()):
        if (NEGATED_PICKUP.search(said, 0, action.start())
                or SPECULATIVE_PICKUP.search(said, 0, action.start())
                or previous and previous.start() in unconfirmed
                and ACTION_COORDINATION.fullmatch(said[previous.end():action.start()])):
            unconfirmed.add(action.start())
        previous = action

    def affirmative(action):
        return not (action.start() in unconfirmed
                    or CONDITIONAL_PICKUP.search(said, 0, action.start())
                    or TRAILING_CONDITION.match(said, action.end())
                    or re.match(r'[^.!?;\n]*\?', said[action.end():]))

    def coordinated_targets(target, end):
        targets = [(target, end)]
        coordinated = COORDINATED_TARGET.match(said, end)
        while coordinated and not NEW_CLAUSE.match(coordinated[1]):
            targets.append((coordinated[1], coordinated.end()))
            coordinated = COORDINATED_TARGET.match(said, coordinated.end())
        return targets

    pickups, references = [], []
    for pickup in pickup_matches:
        # Only direct pickup targets can share the verb across a following list.
        targets = (coordinated_targets(pickup['direct'], pickup.end()) if pickup['direct']
                   else [(pickup['split'] or pickup['stored'], pickup.end())])
        references.extend((end, pickup.start(), target, False) for target, end in targets)
        if affirmative(pickup) and not TRAILING_CONDITION.match(said, targets[-1][1]):
            pickups.extend((pickup.start(), end, target) for target, end in targets)

    for release in release_matches:
        if release['split'] or release['dropped']:
            targets = coordinated_targets(release['split'] or release['dropped'], release.end())
        else:
            target = release['direct'] or release['placed'] or release['dropped']
            objects = [target] if whole_target(target) else re.split(
                r'\s*(?:,\s*(?:and\s+)?|\band\b)\s*', target, flags=re.IGNORECASE)
            targets = [(entry, release.end()) for entry in objects]
        end = targets[-1][1]
        destination = RELEASE_DESTINATION.match(said, end)
        condition_end = destination.end() if destination else end
        # Putting an item back into the party's own pack still leaves it carried.
        relinquished = (affirmative(release) and not TRAILING_CONDITION.match(said, condition_end)
                        and not STORAGE_DESTINATION.match(said, end))
        references.extend((target_end, release.start(), target, relinquished) for target, target_end in targets)
    references.sort(key=lambda reference: reference[0])

    def relinquished_after(start, end):
        group_start = start
        group_targets = {words(target_name(target)).strip() for position, action, target, _ in references
                         if action == start and position <= end}
        group_includes_item, group_is_plural = True, False
        previous_group_includes_item, previous_group_is_plural = False, False
        refers_to_item = True
        for position, action, target, relinquished in references:
            if position <= end:
                continue
            if action != group_start:
                previous_group_includes_item = group_includes_item
                previous_group_is_plural = group_is_plural or len(group_targets) > 1
                group_start, group_targets = action, set()
                group_includes_item, group_is_plural = False, False
            name = words(target_name(target)).strip()
            if re.fullmatch(r'(?:them|both(?: of them)?|all(?: of them)?)', name):
                refers_to_item = previous_group_is_plural and previous_group_includes_item
                group_is_plural = previous_group_is_plural
            elif name != 'it':
                refers_to_item = whole_target(target)
            group_targets.add(name)
            group_includes_item |= refers_to_item
            if relinquished and refers_to_item:
                return True
        return False

    # Match in the full message so a quote cannot trim "don't" or a target's suffix.
    for start, end, target in pickups:
        if whole_target(target) and said[start:end].rstrip() in quote and not relinquished_after(start, end):
            return True
    return False


def describes_other(text, match, references):
    """Is a curse word an adjective for something else, as in "the cursed crypt"?"""
    following = re.match(r"\s+([a-z][\w'’-]*)", text[match.end():], re.IGNORECASE)
    if not following:
        return False
    word = following.group(1).casefold()
    return word not in STOP_WORDS and not (content_words(word) & references)


def pronoun_led(text, match):
    """Does a pronoun start the clause that holds the match ("It will not come off.", "He cannot get it off.")?"""
    start = max(text.rfind(mark, 0, match.start()) for mark in '.!?;:\n')
    return bool(PRONOUN.search(text[start + 1:match.start()]))


def foreshadows(text, item, number=None, observation=False, in_hand=False):
    """Does text call this item cursed, hexed, stuck, impossible to remove, and the like?

    A paragraph counts when it refers to the item anywhere (see reference_words), so "The cloak. It will
    not come off." is caught. While the item is in hand (attuned, or reported in this response), a
    clause led by a pronoun counts anywhere ("He cannot get it off."). A paragraph about something else
    ("The cursed crypt lies beyond the quay.") is allowed. An observation is about the item by definition.
    """
    text = CURSE_SPELL.sub(' ', normalize_quotes(unmarked(text)))
    if observation:
        return bool(FORESHADOW.search(text))
    references = reference_words(item)
    for paragraph in re.split(r'\n[ \t]*\n', text):
        referenced = refers_to(paragraph, item, number, references)
        for match in FORESHADOW.finditer(paragraph):
            if match['curse'] and describes_other(paragraph, match, references):
                continue
            if referenced or (in_hand and pronoun_led(paragraph, match)):
                return True
    return False


def normalize_quotes(text):
    return text.replace('’', "'").replace('‘', "'")


def declares_attunement(said, item, number=None):
    """Does a cited message attune to this item: an attuning action, a reference to the item, no refusal?"""
    said = normalize_quotes(said or '')
    if ATTUNE_REFUSAL.search(said):
        return False
    references = content_words(' '.join(filter(None, [item.get('visibleName'), item.get('identifiedName')])))
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', said):
        if not ATTUNE_ACTION.search(sentence) or sentence.rstrip().endswith('?'):
            continue
        if refers_to(sentence, item, number, references) or refers_to(said, item, number, references) \
                or ITEM_PRONOUN.search(sentence):
            return True
    return False


def overlaps(text, passages, public, limit):
    """Does a sentence of text restate a sentence of the passages, even reworded?

    A sentence matches when it shares `limit` distinctive words with one passage sentence (words that
    are not common narration words and not in `public`), at least OVERLAP_RATIO of that sentence's
    content words (and MIN_SHARED of them), or, for a short sentence, when all of its own words are
    distinctive words of one passage sentence. A short passage sentence quoted verbatim also matches.
    """
    profiles, short = [], []
    for passage in passages:
        for sentence in sentences(unmarked(passage)):
            content = content_words(sentence)
            if content:
                profiles.append((content, content - public))
            if 0 < len(words(sentence).split()) <= SHORT_SENTENCE_WORDS:
                short.append(words(sentence))
    said = words(unmarked(text))
    if any(phrase in said for phrase in short):
        return True
    for sentence in sentences(unmarked(text)):
        found = content_words(sentence)
        own = found - public
        for content, distinctive in profiles:
            shared = found & content
            if len(found & distinctive) >= limit or (
                len(shared) >= MIN_SHARED and len(shared) >= math.ceil(OVERLAP_RATIO * len(content))
            ) or (len(own) >= 2 and len(found) <= SHORT_SENTENCE_WORDS and own <= distinctive):
                return True
    return False


def leaks(text, item, known, strict=False, number=None, in_hand=False):
    """Does text restate or foreshadow a hidden section of this item?

    Prose is compared sentence by sentence with each unpublished gated sentence (see overlaps), and may
    not foreshadow the item's hidden drawback (see FORESHADOW). A strict check, for an observation about
    this very item, needs only STRICT_DISTINCTIVE_SHARED distinctive word; a refused observation is
    simply left out. Pure synonyms that share no words cannot be caught this way.
    """
    hidden = gated_text(item, known)
    if not hidden or not isinstance(text, str):
        return False
    if foreshadows(text, item, number, observation=strict, in_hand=in_hand):
        return True
    public = content_words(' '.join([item.get('visibleName', ''), item.get('visibleDescription', ''),
                                     public_properties(item),
                                     'requires attunement attuned attune' if item.get('requiresAttunement') else '']))
    return overlaps(text, hidden, public, STRICT_DISTINCTIVE_SHARED if strict else DISTINCTIVE_SHARED)


def property_leak(text, item, known):
    """Does an observation restate ordinary properties that identification has not published?"""
    properties = public_properties(item)
    if not properties or 'identified' in known or not isinstance(text, str):
        return False
    said = words(unmarked(text))
    if any(words(sentence) in said for sentence in sentences(unmarked(properties))
           if len(words(sentence).split()) >= PROPERTY_SENTENCE_WORDS):
        return True
    public = content_words(' '.join([item.get('visibleName', ''), item.get('visibleDescription', ''),
                                     *known.values()]))
    return overlaps(text, [properties], public, DISTINCTIVE_SHARED)


def item_numbers(events, pending=()):
    numbers = {row['id']: row['number'] for row in journal(events) if row['number'] is not None}
    numbers.update({reveal['itemId']: reveal['number'] for reveal in pending if reveal.get('number') is not None})
    return numbers


def premature_disclosure(text, items, events, pending=()):
    """Which item, if any, does public prose disclose beyond what is published, even in this response?"""
    known = published(events)
    for reveal in pending:
        known.setdefault(reveal['itemId'], {})[reveal['key']] = reveal['text']
    numbers = item_numbers(events, pending)
    revealed = [words(detail) for stages in known.values() for detail in stages.values()]
    public = words(text)
    # An item is in hand while someone is attuned to it or this response reports it.
    in_hand = set(recorded(events)[0]) | {reveal['itemId'] for reveal in pending}
    for item in items:
        mine = known.get(item['id'], {})
        if leaks(text, item, mine, number=numbers.get(item['id']), in_hand=item['id'] in in_hand):
            return item['id']
        private = []
        name = item.get('identifiedName')
        if name and words(name) != words(item['visibleName']):
            private.append(name)
        properties = public_properties(item)
        if properties and not item.get('definitionMissing') and 'identified' not in mine:
            # Each authored sentence is private on its own, so one quoted power cannot slip through.
            # Very short sentences ("Drink it.") are too ordinary to count.
            private.append(properties)
            private += [sentence for sentence in sentences(unmarked(properties))
                        if len(words(sentence).split()) >= PROPERTY_SENTENCE_WORDS]
        if any((phrase := words(candidate)).strip() and phrase in public
               and not any(phrase in fact for fact in revealed) for candidate in private):
            return item['id']
    return None


def identifies_on_use(item, known):
    """Can using up this item name it? Only an ordinary magic consumable not yet identified: one with reveal
    conditions, a gated section or secrets keeps its identity until those are met."""
    return (item['magical'] and 'identified' not in known and not item.get('definitionMissing')
            and not item.get('specialRevealConditions') and not item.get('gated') and not item.get('secrets'))


def transcript_entries(reveals):
    """Reveal lines for the narration, one per item, as {itemId, name, text}.

    A seen record that is only the item's name adds nothing there. When one response
    reports several stages of the same item (seen, handled and taken in a single
    pickup), they read as one line instead of repeating the item's name each time.
    The save still records every stage separately."""
    entries, groups = [], {}
    for reveal in reveals:
        if reveal.get('nameOnly'):
            continue
        text, name = reveal['text'], reveal.get('name')
        group = groups.get(reveal['itemId'])
        if group is None or not name or group['name'] != name:
            groups[reveal['itemId']] = {'name': name, 'index': len(entries)}
            entries.append({'itemId': reveal['itemId'], 'name': name, 'text': text})
            continue
        prefix = f'{name}. '
        entries[group['index']]['text'] += ' ' + (text[len(prefix):] if text.startswith(prefix) else text)
    return entries


def transcript_details(reveals):
    return [entry['text'] for entry in transcript_entries(reveals)]


def transcript_note(entry):
    """A reveal line as a quoted item note, so it does not read as the narrator speaking."""
    name, text = entry['name'], entry['text']
    if name and text.startswith(f'{name}. '):
        label = re.sub(r'([\\`*_\[\]~])', r'\\\1', name)
        text = f'**{label}.** {text[len(name) + 2:]}'
    return '\n'.join(f'> {line}' if line.strip() else '>' for line in text.splitlines())


# A paragraph is about an item when it shares at least this many content words with the item's public
# name, appearance and published line.
PLACEMENT_WORDS = 2


def place_notes(prose, entries, items):
    """Put each item note directly under the paragraph of prose that describes that item.

    Returns the prose with those notes in place and the notes no paragraph clearly describes, which go
    where reveal lines always went. Only public text picks the paragraph: the visible name and
    description and the line being published."""
    paragraphs = [part.strip() for part in re.split(r'\n[ \t]*\n', prose) if part.strip()]
    words = [content_words(part) for part in paragraphs]
    under, unplaced = {}, []
    for entry in entries:
        item = items.get(entry['itemId'], {})
        public = content_words(' '.join(filter(None, [item.get('visibleName'), item.get('visibleDescription'),
                                                      entry['text']])))
        scores = [len(public & found) for found in words]
        best = max(scores, default=0)
        if best < PLACEMENT_WORDS:
            unplaced.append(transcript_note(entry))
            continue
        under.setdefault(scores.index(best), []).append(transcript_note(entry))
    if not under:
        return prose, unplaced
    placed = []
    for index, part in enumerate(paragraphs):
        placed += [part, *under.get(index, [])]
    return '\n\n'.join(placed), unplaced


def identification(item, name, properties, method):
    prerequisite = item.get('attunementPrerequisite')
    required = item['requiresAttunement']
    attunement = {'required': required, **({'prerequisite': prerequisite} if prerequisite else {})}
    requirement = f'Requires attunement ({prerequisite}).' if prerequisite else 'Requires attunement.'
    identity = None if item.get('nameHidden') else item['identifiedName']
    description = name if identity is None else f'{name} is {identity}'
    value = table_value(item)
    body = f' {properties}' if properties else ''
    text = f'{description}.{body} {requirement if required else "No attunement required."} {price_text(item)}'
    return text, {'name': identity, 'properties': properties, 'attunement': attunement, 'method': method,
                  'tableValueGp': float(value) if value is not None else None,
                  'resaleValueGp': float(resale_value(value)) if value is not None else None}


def resolve(records, items, events, locations, contributions, combat_outcome=False, rejected=None, audits=None,
            texts=None):
    """Validate the AI-DM's reveal metadata against recorded state and return accepted reveals.

    contributions maps each current IC message ID to its author; texts maps it to the message text.
    Each refused record is appended to rejected, when given, with a short reason for the Pilot. Each
    accepted attunement and gated reveal is appended to audits, when given, for the Pilot to check.
    """
    known = published(events)
    before = {item_id: set(stages) for item_id, stages in known.items()}
    # handlers is who touched each item before this response; a trigger needs earlier handling.
    attuned, rests, handlers, places = recorded(events)
    numbers = item_numbers(events)
    next_number = max(numbers.values(), default=0) + 1
    reveals = []
    identified, windows, attuned_now = set(), [], set()
    rejected = rejected if rejected is not None else []
    audits = audits if audits is not None else []
    texts = texts or {}

    def refuse(record, reason):
        entry = {'reason': reason}
        if isinstance(record, dict):
            for key in ('itemId', 'stage', 'method', 'sourceMessageId'):
                value = record.get(key)
                if isinstance(value, (str, int)) and not isinstance(value, bool):
                    entry[key] = value if isinstance(value, int) else value[:80]
            if entry.get('itemId') in numbers:
                entry['number'] = numbers[entry['itemId']]
        rejected.append(entry)

    def rest_claim(record, actor, method):
        window, problem = attempt_window(record, method)
        if problem:
            return None, problem
        if method == 'shortRest' and (actor, record.get('sourceMessageId')) in rests:
            return None, 'this declaration already backed a recorded Short Rest'
        start, end = window
        if any(start < other_end and other_start < end and actor == other_actor
               for other_actor, other_start, other_end in windows):
            return None, 'it overlaps another attempt by the same character'
        return window, None

    def next_key(stage, previous):
        """A stage that can happen again (a later pickup or drop) gets its own key."""
        count = sum(stage_name(key) == stage for key in previous)
        return stage if not count else f'{stage}-{count + 1}'

    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get('itemId'), str):
            refuse(record, 'the record is not an object with an itemId')
            continue
        item_id = record['itemId']
        item = items.get(item_id)
        previous = known.get(item_id, {})
        stage = record.get('stage')
        if not item:
            refuse(record, 'no item with this ID is in the current focus')
            continue
        if 'consumed' in previous:
            refuse(record, 'the item was already consumed')
            continue
        place = places.get(item_id)
        if place == 'parted':
            refuse(record, 'the item has left the party')
            continue
        carried = place == 'carried'
        room = place if type(place) is int else item['roomNumber']
        present = room in locations
        if not previous and not present:
            refuse(record, 'the item is not in an area the party occupies')
            continue
        message_id = record.get('sourceMessageId')
        actor = contributions.get(message_id) if type(message_id) is int else None
        human_outcome = (combat_outcome and record.get('source') == 'combatOutcome'
                         and stage in ('handled', 'taken', 'observed', 'consumed'))
        if stage != 'seen':
            if 'seen' not in previous:
                refuse(record, 'the item has not been seen')
                continue
            if record.get('accessible') is not True:
                refuse(record, 'the record does not confirm access')
                continue
            if not (actor or human_outcome):
                refuse(record, 'it cites no current IC contribution or accepted combat report')
                continue
            pickup = stage == 'taken' or (stage == 'handled' and record.get('taken') is True)
            remote = not (present or carried)
            if remote and not (actor and pickup and type(record.get('roomNumber')) is int
                               and record['roomNumber'] == room):
                refuse(record, 'the item was left in another area and the party has not taken it')
                continue
            # Local and combat records may omit intent. A supplied intent must never
            # contradict a transfer, even when the party is already in the room.
            if pickup and (remote or 'pickupIntent' in record):
                if not actor or not confirms_pickup(record.get('pickupIntent'), texts.get(message_id, ''),
                                                    item, numbers.get(item_id)):
                    refuse(record, 'pickup requires wholeItem pickupIntent with a quoted IC pickup of this item')
                    continue
        number = numbers.get(item_id)
        if stage == 'seen' and 'seen' not in previous and 'catalogId' in item and number is None:
            number = numbers[item_id] = next_number
            next_number += 1
        name = item['visibleName'] + (f' (item {number})' if number is not None else '')
        method = record.get('method')
        observation = record.get('observation')
        detail = None
        properties = None
        use_identity = None
        extra = {'by': actor} if actor and stage != 'seen' else {}
        key = None
        if stage == 'handled' and 'handled' in previous and record.get('taken') is True:
            # A pickup reported on an already handled item still records possession.
            stage = 'taken'
        take = stage == 'handled' and record.get('taken') is True and not carried
        if stage == 'seen':
            description = item['visibleDescription']
            detail = f'{name}. {description}' if description else f'{name}.'
        elif stage == 'handled':
            if item.get('specialRevealConditions') and record.get('magicSensed') is False:
                detail = f'{name}. Examined by touch.'
            elif item.get('definitionMissing') or item.get('specialRevealConditions'):
                detail = f'{name}. It feels magical.'
            elif item['magical']:
                detail = f'{name}. It feels magical. Cast Identify or focus on it while touching it for a Short Rest to learn its properties.'
            else:
                value = f' {price_text(item)}' if table_value(item) is not None else ''
                detail = f'{name}. It feels like ordinary gear.{value}'
        elif stage == 'taken':
            if 'handled' not in previous:
                refuse(record, 'report handled with taken:true for an item not yet handled')
                continue
            if carried:
                continue
            detail, key = f'{name}. Carried by the party.', next_key('taken', previous)
        elif stage == 'dropped':
            if not carried:
                refuse(record, 'only an item the party carries can be left behind')
                continue
            area = record.get('roomNumber')
            rooms = [number for number in locations if type(number) is int]
            if type(area) is not int or area not in locations:
                area = rooms[0] if len(rooms) == 1 else None
            if area is None:
                refuse(record, 'name the occupied area (roomNumber) where the item is left')
                continue
            detail, key = f'{name}. Left behind.', next_key('dropped', previous)
            extra['room'] = area
        elif stage == 'parted':
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            detail = f'{name}. No longer with the party.'
        elif stage == 'identified':
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            if not item['magical']:
                refuse(record, 'ordinary gear needs no identification')
                continue
            if item.get('definitionMissing'):
                refuse(record, 'the item definition is missing or incomplete')
                continue
            if method == 'taste':
                potion = item.get('potion', item.get('identifiedName', '').lower().startswith('potion of '))
                if not potion or not item['consumable']:
                    refuse(record, 'only a potion can be identified by taste')
                    continue
            elif method in IDENTIFY_METHODS:
                if (item_id, method, message_id) in identified:
                    continue
                if method in item.get('excludedMethods', ()):
                    refuse(record, f'the authored condition excludes {method} identification')
                    continue
                window, problem = rest_claim(record, actor, method)
                if problem:
                    refuse(record, problem)
                    continue
                windows.append((actor, *window))
                if method == 'shortRest':
                    extra['rest'] = {'playerId': actor, 'messageId': message_id}
            else:
                refuse(record, 'identification needs method identify, shortRest, or taste')
                continue
            # Authored text only: gated sections never pass through ordinary identification.
            detail, properties = identification(item, name, public_properties(item), method)
            identified.add((item_id, method, message_id))
        elif stage == 'attuned':
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            if item.get('requiresAttunement') is not True:
                refuse(record, 'the item does not require attunement')
                continue
            if item_id in attuned or item_id in attuned_now:
                refuse(record, 'attunement to this item is already recorded')
                continue
            if not actor:
                refuse(record, 'attunement needs a current IC contribution')
                continue
            if not declares_attunement(texts.get(message_id, ''), item, number):
                refuse(record, "the cited message does not declare attuning to this item (an attuning action that "
                               "names it, not negated or asked)")
                continue
            window, problem = rest_claim(record, actor, 'shortRest')
            if problem:
                refuse(record, problem)
                continue
            windows.append((actor, *window))
            extra.update(rest={'playerId': actor, 'messageId': message_id}, attunedBy=actor)
            attuned_now.add(item_id)
            detail, key = f'{name}. Attuned.', next_key('attuned', previous)
        elif stage == 'secret':
            if record.get('triggerMet') is not True:
                refuse(record, 'the record does not confirm the trigger')
                continue
            secret = next((s for s in item.get('secrets', []) if s['id'] == record.get('secretId')), None)
            if not secret or method not in secret['revealOn'] or (
                method in IDENTIFY_METHODS and (item_id, method, message_id) not in identified
            ):
                refuse(record, 'the authored secret does not allow this trigger')
                continue
            stage = 'secret-' + secret['id']
            detail = f'{name}. {secret["description"]}'
        elif stage == 'exception':
            if not item.get('gated') or item.get('definitionMissing'):
                refuse(record, 'the item has no authored gated section')
                continue
            if record.get('triggerMet') is not True or not actor:
                refuse(record, 'the trigger needs triggerMet:true and a current IC contribution')
                continue
            if 'handled' not in before.get(item_id, ()):
                refuse(record, 'the item was not handled in an earlier response')
                continue
            if method in IDENTIFY_METHODS:
                opens = (*item.get('gatedRevealMethods', ()), *item.get('gatedRevealAfterAttunement', ()),
                         *item.get('gatedRevealUnverifiable', ()))
                if method not in opens or (item_id, method, message_id) not in identified:
                    refuse(record, f'the authored condition does not let {method} reveal the gated section')
                    continue
                if method in item.get('gatedRevealUnverifiable', ()):
                    refuse(record, f'the authored condition opens it to {method} only under a condition TableForge '
                                   'cannot verify, so it stays hidden')
                    continue
                if method not in item.get('gatedRevealMethods', ()) and item_id not in attuned:
                    refuse(record, f'the authored condition opens it to {method} only after attunement recorded in '
                                   'an earlier response')
                    continue
            elif method in ('attunement', 'event'):
                if actor not in handlers.get(item_id, ()):
                    refuse(record, 'the cited message is not from a character who handled this item in an earlier '
                                   'response')
                    continue
                if (method == 'attunement' or item.get('requiresAttunement') or item.get('triggerNeedsAttunement')) \
                        and attuned.get(item_id) != actor:
                    refuse(record, "the trigger needs this character's attunement recorded in an earlier response")
                    continue
            else:
                refuse(record, 'a gated trigger needs method attunement or event')
                continue
            stage = 'gated'
            detail = f'{name}. {" ".join(item["gated"])}'
        elif stage in ('observed', 'consumed'):
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            if item.get('definitionMissing'):
                refuse(record, 'the item definition is missing or incomplete')
                continue
            if stage == 'consumed' and not item.get('consumable'):
                refuse(record, 'only a consumable can be used up')
                continue
            if stage == 'consumed' and record.get('effectObserved') is True and identifies_on_use(item, previous):
                # The effect showed what it is: publish its identity with the consume record, as Identify would.
                use_identity = identification(item, name, public_properties(item), 'consumed')
            if text_field(observation, 1800):
                if item.get('gated') and 'gated' not in previous:
                    refuse(record, 'observations of an item with an unrevealed gated section are held back until '
                                   'it is revealed; it was left out')
                    if stage == 'observed':
                        continue
                elif leaks(observation, item, previous, strict=True, number=number):
                    refuse(record, 'the observation describes a hidden property; it was left out')
                    if stage == 'observed':
                        continue
                elif not use_identity and property_leak(observation, item, previous):
                    refuse(record, 'the observation restates properties identification has not published; it was '
                                   'left out')
                    if stage == 'observed':
                        continue
                else:
                    detail = f'{name}. {observation.strip()}'
            if stage == 'consumed':
                detail = f'{detail or name + "."} Consumed.'
        else:
            refuse(record, 'unknown stage')
            continue
        if stage == 'observed' and detail:
            if detail in previous.values():
                continue
            stage = 'observed-' + str(1 + sum(key.startswith('observed-') for key in previous))
        stage = key or stage
        if not detail or stage in previous:
            # A repeated stage is already true, so it is not refused.
            continue
        if use_identity:
            previous = {**previous, 'identified': use_identity[0]}
            reveals.append({'itemId': item_id, 'key': 'identified', 'text': use_identity[0],
                            'identification': use_identity[1], **extra})
        known[item_id] = {**previous, stage: detail}
        reveal = {'itemId': item_id, 'key': stage, 'text': detail, 'name': name, **extra}
        if stage == 'seen' and number is not None:
            reveal['number'] = number
        if stage == 'seen' and detail == f'{name}.':
            reveal['nameOnly'] = True
        if properties:
            reveal['identification'] = properties
        reveals.append(reveal)
        if stage_name(stage) in ('gated', 'attuned'):
            audits.append({'kind': stage_name(stage), 'itemId': item_id, 'number': number, 'method': method,
                           'sourceMessageId': message_id, 'playerId': actor, 'text': detail})
        stage = stage_name(stage)
        if stage == 'taken':
            places[item_id] = 'carried'
        elif stage == 'dropped':
            places[item_id] = extra['room']
        elif stage == 'parted':
            places[item_id] = 'parted'
        if take:
            pickup = next_key('taken', known[item_id])
            known[item_id][pickup] = f'{name}. Carried by the party.'
            reveals.append({'itemId': item_id, 'key': pickup, 'text': known[item_id][pickup], 'name': name, **extra})
            places[item_id] = 'carried'
    return reveals
