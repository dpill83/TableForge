"""Private, save-local casting for exact spans of published Read Aloud prose."""
from collections import Counter
import hashlib
import json
import re

import narration_choices
from read_aloud import VOICES, spoken_text

QUOTE = re.compile(r'“([^“”"]+)”|"([^“”"]+)"')
ELDER = r'(?:the elder|an elder|one elder|another elder|one of the elders)'


def initialize(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS character_voices (
        save_id TEXT NOT NULL REFERENCES saves(id), name TEXT NOT NULL,
        voice TEXT NOT NULL, alternate TEXT NOT NULL, changed_by TEXT, PRIMARY KEY(save_id,name))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS speech_scripts (
        save_id TEXT NOT NULL REFERENCES saves(id),
        message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        digest TEXT NOT NULL, spans TEXT NOT NULL)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS speech_decisions (
        message_id INTEGER PRIMARY KEY REFERENCES speech_scripts(message_id) ON DELETE CASCADE,
        decisions TEXT NOT NULL)''')


def quotes(text):
    found = list(QUOTE.finditer(text))
    if len(found) * 2 != sum(text.count(c) for c in '“”"'):
        return []
    return found


def normalized_label(label):
    if not isinstance(label, str) or not 1 <= len(label) <= 80 or not label.isprintable():
        return ''
    return ' '.join(label.casefold().split())


def speaker_name(label, players):
    name = normalized_label(label)
    if not name or not any(c.isalpha() for c in name) or name in players:
        return None
    if name == 'elder' or re.fullmatch(ELDER, name) or name.split()[0] in ('narrator', 'unknown', 'ai-dm'):
        return None
    return name


def public_name(name, prose):
    # Even a previously heard voice can spoil the identity of a masked speaker.
    return name if name and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', prose) else None


def stable_name(name, cast, known):
    """Keep a public first name and its unambiguous full form on one voice."""
    if name in known:
        return name
    first = name.split()[0]
    matches = [m['name'].casefold() for m in cast if m['name'].casefold().split()[0] == first]
    if len(matches) == 1 and name in (first, matches[0]):
        for candidate in (first, matches[0]):
            if candidate in known:
                return candidate
    return name


def choose(name, cast, known):
    # Use only a unique name match for gender. Never resolve a disguise or
    # return a cartridge name. Prefer unused voices before reusing any.
    matches = [m for m in cast if m['name'].casefold() == name]
    if not matches:
        matches = [m for m in cast if m['name'].casefold().split()[0] == name]
    gender = matches[0].get('gender', '').casefold() if len(matches) == 1 else ''
    pool = [v for v, (_, group) in VOICES.items()
            if gender not in ('female', 'male') or group.split()[-1].casefold() == gender]
    used = Counter(pair[0] for pair in known.values())
    backups = Counter(pair[1] for pair in known.values())
    pool.sort(key=lambda v: (used[v], backups[v], hashlib.sha256((name + ':' + v).encode()).digest()))
    return pool[0], pool[1]


# A single speaker label sometimes covers an interrupted turn. Accept only
# a short, same-paragraph action between quotes, never another speech tag.
ACTION = re.compile(
    r'(?:smiles?|grins?|nods?|sighs?|pauses?|laughs?|glances?|looks?|shrugs?|frowns?|turns?)'
    r'(?: (?:at|towards?|down|up|away|back(?: to| towards?)?|to|into|over|through|around|for)'
    r'(?: (?:the|his|her|their|a|an))?(?: [a-z’\'-]+){0,2})?[.,]')

SPEECH_TAG = r'(?:says|asks|replies|answers|adds|whispers|murmurs|calls|shouts)'
SOLO_ACTION = (r'(?:smiles|grins|nods|sighs|pauses|laughs|shrugs|frowns|'
               r'(?:glances|looks) (?:up|down|away|back|around|over the (?:space|room|hall|chamber)))\.')
ELDER_LEAD = re.compile(r'(?:\A|(?<=[.!?])[ \t]+)' + ELDER + r'[ \t]+' + SPEECH_TAG + r'[,:]?[ \t]*\Z', re.I)
ELDER_TAIL = re.compile(r'[ \t]+' + ELDER + r'[ \t]+' + SPEECH_TAG + r'\.', re.I)
PARAGRAPH_BREAK = re.compile(r'[ \t]*\n(?:[ \t]*\n)+[ \t]*')
WORD = r"[\w’'-]+"
GIVES_LOOK = rf'gives {WORD}(?: {WORD}){{0,2}} (?:a|an) (?:{WORD} )?look\.'
CONCEALED = re.compile(r'\b(?:masked|hooded|cloaked|veiled|disguised|unseen|unidentified|unknown|hidden)\b', re.I)
SPEAKER_ID = re.compile(r's[1-9][0-9]?')
SPEAKER_GESTURE = re.compile(rf'(?:she|he|they)(?: {WORD}){{1,10}}\.', re.I)
SPEAKER_CHANGE = re.compile(
    rf'\b(?:{SPEECH_TAG}|speaks?|continues?|and|as|when|while|who|then|another|someone|stranger|figure|'
    r'mask|hood|veil|cloak|disguise)\b', re.I)


def quote_lead(line):
    text = line.string
    return text[text.rfind('\n', 0, line.start()) + 1:line.start()]


def turn_action(left, right, label):
    gap = right.string[left.end():right.start()].strip(' \t').casefold()
    subject, _, action = gap.partition(' ')
    return subject in ('he', 'she', 'they', label) and ACTION.fullmatch(action)


def described_subject(line, label, tail):
    """Match a tag inside the public subject immediately attributing a quote."""
    subject = rf'((?:the|an|a) (?:{WORD} ){{0,4}}{re.escape(label)})'
    action = rf'|{SOLO_ACTION}|{GIVES_LOOK}' if line[0][-2] == '.' else ''
    lead = re.search(rf'(?:\A|(?<=[.!?])[ \t]+){subject} (?:{SPEECH_TAG}[,:]?{action})[ \t]*\Z',
                     quote_lead(line), re.I)
    if not lead and line[0][-2] in ',?!':
        lead = re.match(rf'[ \t]+{subject} {SPEECH_TAG}\.', tail, re.I)
    return lead[1] if lead else None


def anonymous_quotes(lines, labels=(), players=()):
    """Use public attribution, keeping each temporary voice within the message."""
    speakers = {}
    descriptions = set()
    tagged_lines = []
    previous = None
    previous_label = None
    for index, line in enumerate(lines):
        text = line.string
        start = line.start()
        tail = text[line.end():]
        label = normalized_label(labels[index]) if index < len(labels) else ''
        tagged_lines.append((start, label))
        title = described_subject(line, label, tail) if label and label not in players else None
        if title:
            descriptions.add(label)
            speakers[start] = None if CONCEALED.search(title) else start
        elif ELDER_LEAD.search(quote_lead(line)) or (line[0][-2] in ',?!' and ELDER_TAIL.match(tail)):
            speakers[start] = start
            if label != 'elder' and not label.endswith(' elder'):
                label = ''
        elif previous is not None and label and label == previous_label and previous.start() in speakers:
            gap = text[previous.end():start]
            ends_line = re.match(r'[ \t]*(?:\n|\Z)', tail)
            if ((line[0][-2] == '.' or ends_line) and turn_action(previous, line, label)
                    or (ends_line and PARAGRAPH_BREAK.fullmatch(gap))):
                speakers[start] = speakers[previous.start()]
        previous, previous_label = line, label
    for start, label in tagged_lines:
        if label in descriptions:
            speakers.setdefault(start, None)
    return speakers


def public_first_name(name, line, players):
    """Drop the hidden suffix only when the public first name introduces this quote."""
    first, separator, _ = (name or '').partition(' ')
    if not separator or first in players:
        return None
    text = line.string
    tag = re.search(r'(?:\A|(?<=[.!?])[ \t]+)' + re.escape(first) + r'[ \t]+([^.!?"“”]+\.?)\Z',
                    quote_lead(line).rstrip(), re.IGNORECASE)
    if tag and re.fullmatch(SPEECH_TAG + r'[,:]?', tag[1], re.IGNORECASE):
        return first
    # A self-contained gesture can introduce a quote at the end of a line.
    # Avoid action cues with another possible speaker or a trailing attribution.
    if tag and re.fullmatch(SOLO_ACTION, tag[1], re.IGNORECASE) and re.match(r'[ \t]*(?:\n|\Z)', text[line.end():]):
        return first
    if line[0][-2] in ',?!' and re.match(r'[ \t]+' + re.escape(first) + r'[ \t]+' + SPEECH_TAG + r'\.',
                                       text[line.end():], re.IGNORECASE):
        return first
    return None


def public_alias(name, line, players, known):
    first = public_first_name(name, line, players)
    if not first or first in known:
        return first
    # The roster already contains publicly recognized names. Resolve through
    # those names without letting the tag's hidden suffix select a voice.
    matches = [name for name in known if name.startswith(first + ' ')]
    if len(matches) > 1:
        return None
    return matches[0] if matches else first


def repeated_turn(lines, labels):
    if len(labels) != 1 or not 2 <= len(lines) <= 64 or not isinstance(labels[0], str):
        return False
    return all(turn_action(left, right, labels[0].casefold()) for left, right in zip(lines, lines[1:]))


def player_names(players):
    pcs = {p['character'].casefold() for p in players}
    return pcs | {n.split()[0] for n in pcs if n.strip()}


def dialogue_anchor(line, label):
    """Verify the public label is the subject beside this quote."""
    subject = re.escape(label)
    speech = rf'{SPEECH_TAG}[,:]?'
    action = rf'|{SOLO_ACTION}|{GIVES_LOOK}' if line[0][-2] == '.' else ''
    lead = re.search(rf'(?:\A|(?<=[.!?”"])[ \t]+){subject} (?:{speech}{action})[ \t]*\Z',
                     quote_lead(line), re.I)
    if lead and not CONCEALED.search(lead[0]):
        return True
    return line[0][-2] in ',?!' and re.match(rf'[ \t]+{subject} {SPEECH_TAG}\b', line.string[line.end():], re.I)


def dialogue_public_label(line, raw_label, label, kind, pcs):
    if dialogue_anchor(line, label):
        return raw_label
    if kind == 'temporary':
        subject = described_subject(line, label, line.string[line.end():])
        return subject if subject and not CONCEALED.search(subject) else None
    first, separator, _ = label.partition(' ')
    if separator and first not in pcs and dialogue_anchor(line, first):
        return raw_label.split()[0]
    return None


def dialogue_continues(previous, line, label):
    gap = line.string[previous.end():line.start()]
    tail = line.string[line.end():]
    if line[0][-2] in ',?!' and not re.match(r'[ \t]*(?:\n|\Z)', tail):
        return False
    if not gap.strip():
        return True
    action = gap.strip(' \t')
    if CONCEALED.search(action) or SPEAKER_CHANGE.search(action):
        return False
    return bool(turn_action(previous, line, label) or SPEAKER_GESTURE.fullmatch(action))


def dialogue_named_voice(label, known):
    if label in known:
        return label
    first = label.split()[0]
    matches = [candidate for candidate in known if candidate.startswith(first + ' ')]
    if label != first:
        return first if first in known and not matches else label
    return (matches[0] if matches else label) if len(matches) <= 1 else None


def save_dialogue(conn, save_id, message_id, text, original, entries, players, cast):
    lines = quotes(text)
    source = quotes(original)
    known = assignments(conn, save_id)
    pcs = player_names(players)
    indexed = {}
    definitions = {}
    duplicates, conflicts = set(), set()
    valid = isinstance(entries, list) and len(entries) <= 64
    for entry in entries if valid else ():
        if not isinstance(entry, dict):
            continue
        index = entry.get('quote')
        if type(index) is not int or not 1 <= index <= len(lines):
            continue
        if index in indexed:
            duplicates.add(index)
        indexed[index] = entry
        speaker_id = entry.get('speakerId')
        if isinstance(speaker_id, str) and SPEAKER_ID.fullmatch(speaker_id):
            kind = entry.get('kind')
            definition = (kind if isinstance(kind, str) else None, normalized_label(entry.get('label')))
            if definitions.setdefault(speaker_id, definition) != definition:
                conflicts.add(speaker_id)

    spans, decisions = [], []
    groups = {}
    previous = None
    for index, line in enumerate(lines, 1):
        entry = indexed.get(index, {})
        speaker_id, kind = entry.get('speakerId'), entry.get('kind')
        label = normalized_label(entry.get('label'))
        reason, speaker = 'missing_entry', None
        public_label = None
        continues = False
        if not valid:
            reason = 'invalid_metadata'
        elif index in duplicates:
            reason = 'duplicate_quote'
        elif not entry:
            pass
        elif (index > len(source) or source[index - 1][0][1:-1] != entry.get('text')
              or line[0][1:-1] != spoken_text(source[index - 1][0])[1:-1]):
            reason = 'quote_mismatch'
        elif 'speakerId' in entry and speaker_id is None:
            reason = 'narrator_requested'
        elif not isinstance(speaker_id, str) or not SPEAKER_ID.fullmatch(speaker_id) or kind not in ('named', 'temporary'):
            reason = 'invalid_speaker'
        elif speaker_id in conflicts:
            reason = 'conflicting_speaker'
        elif not label or label in pcs or CONCEALED.search(label) or not any(c.isalnum() for c in line[0]):
            reason = 'unverified_speaker'
        else:
            continues = previous is not None and speaker_id == previous[0] and dialogue_continues(previous[1], line, label)
            if continues:
                speaker, public_label = previous[2:]
            else:
                public_label = dialogue_public_label(line, ' '.join(entry['label'].split()), label, kind, pcs)
            if not continues and public_label:
                if kind == 'temporary':
                    speaker = groups.setdefault(speaker_id, line.start())
                elif speaker_name(public_label, pcs) and not re.match(r'(?:the|an|a|one of) ', public_label, re.I):
                    speaker = dialogue_named_voice(normalized_label(public_label), known)
                    if speaker is not None:
                        assign(conn, save_id, speaker, cast, known)
            reason = 'unverified_speaker' if speaker is None else ('continued_speaker' if continues else 'public_attribution')
        decision = {'reason': reason, 'mode': 'narrator'}
        if speaker is not None:
            spans.append((line.start(), line.end(), speaker))
            decision.update(mode=kind, speakerId=speaker_id, publicLabel=public_label)
        decisions.append(decision)
        previous = (speaker_id, line, speaker, public_label) if speaker is not None else None
    persist(conn, save_id, message_id, text, spans, decisions)


def persist(conn, save_id, message_id, text, spans, decisions=None):
    conn.execute('INSERT INTO speech_scripts VALUES (?,?,?,?)',
                 (save_id, message_id, hashlib.sha256(text.encode()).hexdigest(), json.dumps(spans)))
    if decisions is not None:
        conn.execute('INSERT INTO speech_decisions VALUES (?,?)', (message_id, json.dumps(decisions)))


def assign(conn, save_id, name, cast, known):
    if name not in known:
        known[name] = choose(name, cast, known)
        conn.execute('INSERT INTO character_voices (save_id,name,voice,alternate) VALUES (?,?,?,?)',
                     (save_id, name, *known[name]))


def save(conn, save_id, message_id, text, original, labels, players, cast, *, dialogue=None):
    if text and dialogue:
        save_dialogue(conn, save_id, message_id, text, original, dialogue['entries'], players, cast)
        return
    if not text or not labels:
        return
    lines = quotes(text)
    if repeated_turn(lines, labels):
        labels = labels * len(lines)
    if len(lines) != len(labels) or [q[0] for q in lines] != [q[0] for q in quotes(original)]:
        return
    known = assignments(conn, save_id)
    prose = QUOTE.sub(' ', text).casefold()
    pcs = player_names(players)
    anonymous = anonymous_quotes(lines, labels, pcs)
    spans = []
    for line, label in zip(lines, labels):
        if not any(c.isalnum() for c in line[0]):
            continue
        if line.start() in anonymous:
            group = anonymous[line.start()]
            if group is not None:
                spans.append((line.start(), line.end(), group))
            continue
        tagged = speaker_name(label, pcs)
        name = public_name(tagged, prose)
        name = stable_name(name, cast, known) if name else public_alias(tagged, line, pcs, known)
        if not name:
            continue
        assign(conn, save_id, name, cast, known)
        spans.append((line.start(), line.end(), name))
    if spans:
        persist(conn, save_id, message_id, text, spans)


def assignments(conn, save_id):
    return {name: (voice, alternate) for name, voice, alternate in conn.execute(
        'SELECT name,voice,alternate FROM character_voices WHERE save_id=?', (save_id,))}


def roster(conn, save_id):
    return [{'name': name, 'voice': pair[0], 'alternate': pair[1]}
            for name, pair in sorted(assignments(conn, save_id).items())]


def change(conn, save_id, payload, player_id):
    name, voice = payload.get('name'), payload.get('voice')
    if not isinstance(name, str) or not isinstance(voice, str) or voice not in VOICES:
        raise ValueError('Choose a character and voice')
    pair = assignments(conn, save_id).get(name)
    if not pair or pair[0] != payload.get('previous'):
        raise ValueError('Voice assignment changed. Reopen Options to refresh.')
    alternate = pair[0] if voice == pair[1] else pair[1]
    conn.execute('UPDATE character_voices SET voice=?,alternate=?,changed_by=? WHERE save_id=? AND name=?',
                 (voice, alternate, player_id, save_id, name))


def recover_spans(conn, save_id, message_id, text, lines, known, saved):
    """Replay an omitted script without rewriting the message or assigning new voices."""
    request = conn.execute(
        "SELECT response_text FROM ai_requests WHERE save_id=? AND message_id=? "
        "AND purpose='advance' AND status='complete'", (save_id, message_id)).fetchone()
    if not request or not request[0]:
        return []
    labels = []
    raw, _ = narration_choices.extract(request[0], [], 0, speakers=labels)
    if spoken_text(raw) != text or [q[0] for q in lines] != [q[0] for q in quotes(raw)]:
        return []
    players = conn.execute('SELECT character FROM players WHERE save_id=?', (save_id,))
    pcs = player_names(players)
    if repeated_turn(lines, labels):
        name = public_name(speaker_name(labels[0], pcs), QUOTE.sub(' ', text).casefold())
        names = [name] * len(lines)
        labels = labels * len(lines)
    elif len(labels) == len(lines):
        names = [public_alias(speaker_name(label, pcs), line, pcs, known) for line, label in zip(lines, labels)]
    else:
        return []
    anonymous = anonymous_quotes(lines, labels, pcs)
    spans = []
    for line, name in zip(lines, names):
        if line.start() in saved or not any(c.isalnum() for c in line[0]):
            continue
        speaker = anonymous.get(line.start(), name)
        if type(speaker) is int or speaker in known:
            spans.append([line.start(), line.end(), speaker])
    return spans


def playback(conn, save_id, message_id, text, *, explain=False):
    row = conn.execute('SELECT digest,spans,decisions FROM speech_scripts LEFT JOIN speech_decisions USING (message_id) '
                       'WHERE save_id=? AND message_id=?', (save_id, message_id)).fetchone()
    lines = quotes(text)
    if row and row[0] != hashlib.sha256(text.encode()).hexdigest():
        return [{'quote': index, 'text': line[0][1:-1], 'mode': 'narrator', 'reason': 'quote_mismatch'}
                for index, line in enumerate(lines, 1)] if explain else []
    known = assignments(conn, save_id)
    spans = json.loads(row[1]) if row else []
    decisions = json.loads(row[2]) if row and row[2] is not None else None
    saved = {start for start, _, _ in spans}
    if decisions is None and len(spans) < len(lines):
        spans.extend(recover_spans(conn, save_id, message_id, text, lines, known, {start for start, _, _ in spans}))
        found = {start for start, _, _ in spans}
        # Explicit public attribution is enough for a line even if the reply omitted speaker tags.
        elders = anonymous_quotes(lines)
        public_elders = [[line.start(), line.end(), elders[line.start()]] for line in lines
                         if type(elders.get(line.start())) is int and line.start() not in found
                         and any(c.isalnum() for c in line[0])]
        spans.extend(public_elders[:64 - len(spans)])
    voices = {name: known[name] for _, _, name in spans if name in known}
    if any(name is None for _, _, name in spans):
        # Earlier elder spans used a null marker for one generic voice.
        voices[None] = choose(f'elder:{save_id}:{message_id}', [], voices)
    for group in sorted({speaker for _, _, speaker in spans if type(speaker) is int}):
        voices[group] = choose(f'public-description:{save_id}:{message_id}:{group}', [], voices)
    accepted = {start: (end, name, voices[name]) for start, end, name in spans
                if name in voices and all(v in VOICES for v in voices[name])}
    if not explain:
        return [[start, end, *pair] for start, (end, _, pair) in sorted(accepted.items())]

    result = []
    for index, line in enumerate(lines, 1):
        voice = accepted.get(line.start())
        decision = {'quote': index, 'text': line[0][1:-1]}
        if decisions is not None:
            decision.update(decisions[index - 1])
            if not voice and decision['mode'] != 'narrator':
                decision.update(mode='narrator', reason='voice_unavailable')
        elif voice:
            name = voice[1]
            decision.update(mode='named' if isinstance(name, str) else 'temporary',
                            reason='legacy_saved' if line.start() in saved else 'legacy_recovered')
        else:
            decision.update(mode='narrator', reason='legacy_unverified')
        if voice:
            decision.update(voice=voice[2][0], alternate=voice[2][1])
        result.append(decision)
    return result


def script(conn, save_id, message_id, text):
    return playback(conn, save_id, message_id, text)


def diagnostics(conn, save_id, message_id, text):
    return playback(conn, save_id, message_id, text, explain=True) if text else []
