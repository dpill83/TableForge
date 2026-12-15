"""Private, save-local casting for exact spans of published Read Aloud prose."""
from collections import Counter
import hashlib
import json
import re

from read_aloud import VOICES

QUOTE = re.compile(r'“([^“”"]+)”|"([^“”"]+)"')


def initialize(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS character_voices (
        save_id TEXT NOT NULL REFERENCES saves(id), name TEXT NOT NULL,
        voice TEXT NOT NULL, alternate TEXT NOT NULL, changed_by TEXT, PRIMARY KEY(save_id,name))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS speech_scripts (
        save_id TEXT NOT NULL REFERENCES saves(id),
        message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        digest TEXT NOT NULL, spans TEXT NOT NULL)''')


def quotes(text):
    found = list(QUOTE.finditer(text))
    if len(found) * 2 != sum(text.count(c) for c in '“”"'):
        return []
    return found


def public_name(label, prose, players):
    if not isinstance(label, str) or not 1 <= len(label) <= 80 or not label.isprintable():
        return None
    name = ' '.join(label.casefold().split())
    if not name or not any(c.isalpha() for c in name) or name in players or name in ('narrator', 'unknown', 'ai-dm'):
        return None
    # Even a previously heard voice can spoil the identity of a masked speaker.
    if re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', prose):
        return name
    return None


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


def save(conn, save_id, message_id, text, original, labels, players, cast):
    if not text or not labels:
        return
    lines = quotes(text)
    if len(lines) != len(labels) or [q[0] for q in lines] != [q[0] for q in quotes(original)]:
        return
    known = assignments(conn, save_id)
    prose = QUOTE.sub(' ', text).casefold()
    pcs = {p['character'].casefold() for p in players}
    pcs.update(n.split()[0] for n in list(pcs) if n.strip())
    spans = []
    for line, label in zip(lines, labels):
        name = public_name(label, prose, pcs)
        if not name or not any(c.isalnum() for c in line[0]):
            continue
        name = stable_name(name, cast, known)
        if name not in known:
            known[name] = choose(name, cast, known)
            conn.execute('INSERT INTO character_voices (save_id,name,voice,alternate) VALUES (?,?,?,?)',
                         (save_id, name, *known[name]))
        spans.append((line.start(), line.end(), name))
    if spans:
        conn.execute('INSERT INTO speech_scripts VALUES (?,?,?,?)',
                     (save_id, message_id, hashlib.sha256(text.encode()).hexdigest(), json.dumps(spans)))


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


def script(conn, save_id, message_id, text):
    row = conn.execute('SELECT digest,spans FROM speech_scripts WHERE save_id=? AND message_id=?',
                       (save_id, message_id)).fetchone()
    if not row or row[0] != hashlib.sha256(text.encode()).hexdigest():
        return []
    known = assignments(conn, save_id)
    return [[start, end, *known[name]] for start, end, name in json.loads(row[1])
            if name in known and all(v in VOICES for v in known[name])]
