"""Promised rewards: who owes the party what, for what, and whether it has been paid.

Payment status used to be inferred from narrative history, which summaries can lose.
This record keeps it in the save. The AI-DM adds and updates entries with whole-line
markers in its narration, which TableForge strips before publishing:

    [Reward: offer | Celesta | 100 gp per character | scout the drains and return a usable route]
    [Reward: 3 earned]
    [Reward: 3 paid]
    [Reward: 3 not earned | the route was never delivered]

The wrap-up may mark the rewards its epilogue hands over as paid the same way.
The AI-DM only moves a reward forward (offered, then earned, then paid, or declined or
not earned); a second payment is ignored. Pilots can add, edit, re-status or remove any
entry from the Journal. Every change is kept in reward_changes. A reward's condition is
its own: the main goal can fail and a reward still be earned.
"""
import re

STATUSES = {
    'offered': 'Offered',
    'earned': 'Earned, not yet paid',
    'paid': 'Paid',
    'declined': 'Declined',
    'not_earned': 'Not earned',
}
# The AI-DM may only move a reward forward. Paid, declined and not earned are final for it.
AI_TRANSITIONS = {
    'offered': {'earned', 'paid', 'declined', 'not_earned'},
    'earned': {'paid', 'declined'},
}
GIVER_LIMIT = 120
REWARD_LIMIT = 200
CONDITION_LIMIT = 400
NOTE_LIMIT = 300
MARKER_LIMIT = 20

MARKER = re.compile(r'^[ \t]*\[\s*Reward\s*:(?P<body>[^\]\n]*)\][ \t]*(?:\r?\n|\r?\Z)', re.I | re.M)
STATUS_MARK = re.compile(r'^\s*R?(?P<id>\d{1,9})\s+(?P<status>earned|paid|declined|not[ _]earned)\s*$', re.I)

INSTRUCTIONS = (
    '\n\nReward markers: TableForge keeps the rewards list above. When an NPC offers or confirms a reward that '
    'is not in the list, add a line [Reward: offer | who pays | what | the condition, in a few words]. When a '
    "listed reward's own condition is met but it has not been handed over yet, add [Reward: <id> earned]. When "
    'your narration hands a listed reward over, add [Reward: <id> paid]. When the party turns one down, add '
    '[Reward: <id> declined]. When its condition can no longer be met, add [Reward: <id> not earned | why]. Put '
    'each marker on its own line after the narration and never mention markers in the narration itself. Never '
    'pay or mark paid a reward the list shows as paid.'
)


def initialize(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS rewards (
            id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL REFERENCES saves(id),
            giver TEXT NOT NULL, reward TEXT NOT NULL, condition TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'offered', note TEXT, source TEXT NOT NULL,
            removed INTEGER NOT NULL DEFAULT 0,
            created_by TEXT, created_at TEXT NOT NULL, updated_by TEXT, updated_at TEXT NOT NULL,
            updated_source TEXT NOT NULL, source_ref INTEGER,
            revision INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS rewards_save ON rewards(save_id, removed);
        CREATE TABLE IF NOT EXISTS reward_changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL REFERENCES saves(id),
            reward_id INTEGER NOT NULL REFERENCES rewards(id), action TEXT NOT NULL,
            giver TEXT NOT NULL, reward TEXT NOT NULL, condition TEXT NOT NULL, status TEXT NOT NULL,
            note TEXT, source TEXT NOT NULL, source_ref INTEGER, player_id TEXT, created_at TEXT NOT NULL,
            mutation_id TEXT
        );
        CREATE INDEX IF NOT EXISTS reward_changes_mutation ON reward_changes(save_id, mutation_id);
    ''')


class RewardConflict(ValueError):
    pass


def clean(text, limit):
    text = ' '.join(str(text or '').split())
    return text[:limit].rstrip() if text else ''


def visible(conn, save_id):
    return [dict(row) for row in conn.execute(
        'SELECT id,giver,reward,condition,status,note,source,created_by,created_at,updated_by,updated_at,'
        'updated_source,source_ref,revision FROM rewards WHERE save_id=? AND removed=0 ORDER BY id', (save_id,))]


def row(conn, save_id, reward_id):
    if type(reward_id) is not int:
        return None
    found = conn.execute('SELECT * FROM rewards WHERE id=? AND save_id=?', (reward_id, save_id)).fetchone()
    return dict(found) if found else None


def log(conn, entry, action, source, source_ref, player_id, stamp, mutation=None):
    # Pilot mutation ids live in this append-only log, so later changes never forget a request already applied.
    conn.execute('INSERT INTO reward_changes (save_id,reward_id,action,giver,reward,condition,status,note,source,'
                 'source_ref,player_id,created_at,mutation_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                 (entry['save_id'], entry['id'], action, entry['giver'], entry['reward'], entry['condition'],
                  entry['status'], entry['note'], source, source_ref, player_id, stamp, mutation))


def insert(conn, save_id, giver, reward, condition, status, note, source, source_ref, player_id, stamp,
           mutation=None):
    reward_id = conn.execute(
        'INSERT INTO rewards (save_id,giver,reward,condition,status,note,source,created_by,created_at,updated_by,'
        'updated_at,updated_source,source_ref) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (save_id, giver, reward, condition, status, note or None, source, player_id, stamp, player_id, stamp,
         source, source_ref)).lastrowid
    log(conn, row(conn, save_id, reward_id), 'add', source, source_ref, player_id, stamp, mutation)
    return reward_id


def update(conn, entry, changes, source, source_ref, player_id, stamp, action, mutation=None):
    values = {**changes, 'updated_by': player_id, 'updated_at': stamp, 'updated_source': source,
              'source_ref': source_ref}
    columns = ','.join(f'{name}=?' for name in values)
    conn.execute(f'UPDATE rewards SET {columns},revision=revision+1 WHERE id=?', (*values.values(), entry['id']))
    log(conn, row(conn, entry['save_id'], entry['id']), action, source, source_ref, player_id, stamp, mutation)


def take_markers(text):
    """Strip every reward marker line. Returns (clean text, operations); malformed markers are dropped."""
    operations = []
    for match in MARKER.finditer(text):
        parts = [part.strip() for part in match.group('body').split('|')]
        head = parts[0].casefold()
        if head == 'offer' and len(parts) >= 3:
            giver, reward = clean(parts[1], GIVER_LIMIT), clean(parts[2], REWARD_LIMIT)
            condition = clean(' | '.join(parts[3:]), CONDITION_LIMIT)
            if giver and reward:
                operations.append({'offer': {'giver': giver, 'reward': reward, 'condition': condition}})
        elif status := STATUS_MARK.match(parts[0]):
            operations.append({'id': int(status.group('id')),
                               'status': status.group('status').casefold().replace(' ', '_'),
                               'note': clean(' | '.join(parts[1:]), NOTE_LIMIT)})
    return MARKER.sub('', text).rstrip(), operations[:MARKER_LIMIT]


def apply_ai(conn, save_id, operations, source, source_ref, stamp):
    """Apply the AI-DM's (or the wrap-up's) markers within the forward-only rules. Returns how many applied."""
    applied = 0
    current = {entry['id']: entry for entry in (dict(r) for r in conn.execute(
        'SELECT * FROM rewards WHERE save_id=? AND removed=0', (save_id,)))}
    known = {(e['giver'].casefold(), e['reward'].casefold(), e['condition'].casefold()) for e in current.values()}
    for operation in operations:
        if offer := operation.get('offer'):
            key = (offer['giver'].casefold(), offer['reward'].casefold(), offer['condition'].casefold())
            if key in known:
                continue
            reward_id = insert(conn, save_id, offer['giver'], offer['reward'], offer['condition'], 'offered', None,
                               source, source_ref, None, stamp)
            current[reward_id] = row(conn, save_id, reward_id)
            known.add(key)
            applied += 1
            continue
        entry = current.get(operation['id'])
        if not entry or operation['status'] not in AI_TRANSITIONS.get(entry['status'], ()):
            continue  # Unknown, removed, repeated, or backwards: never a second payment.
        changes = {'status': operation['status'], 'note': operation['note'] or None}
        update(conn, entry, changes, source, source_ref, None, stamp, 'status')
        current[entry['id']] = {**entry, **changes}
        applied += 1
    return applied


def pilot_change(conn, save_id, player_id, payload, stamp):
    """Pilot add/edit/status/remove. A Pilot can set any status, but not the one a reward already has."""
    action = payload.get('action')
    mutation = payload.get('mutationId')
    if not isinstance(mutation, str) or not 1 <= len(mutation) <= 100:
        raise ValueError('Reward changes require a mutationId for safe retries')
    if conn.execute('SELECT 1 FROM reward_changes WHERE save_id=? AND mutation_id=?', (save_id, mutation)).fetchone():
        return  # A retry of a change that already landed.
    if action in ('add', 'edit'):
        giver = clean(payload.get('giver'), GIVER_LIMIT)
        reward = clean(payload.get('reward'), REWARD_LIMIT)
        condition = clean(payload.get('condition'), CONDITION_LIMIT)
        if not giver or not reward:
            raise ValueError('Say who owes the reward and what it is')
    if action == 'add':
        status = payload.get('status', 'offered')
        if status not in STATUSES:
            raise ValueError('Choose a reward status')
        insert(conn, save_id, giver, reward, condition, status, None, 'pilot', None, player_id, stamp, mutation)
        return
    entry = row(conn, save_id, payload.get('id'))
    if not entry or entry['removed']:
        raise RewardConflict('This reward no longer exists')
    if type(payload.get('revision')) is not int or payload['revision'] != entry['revision']:
        raise RewardConflict('This reward changed since you opened it. Review the latest version.')
    if action == 'edit':
        changes = {'giver': giver, 'reward': reward, 'condition': condition}
    elif action == 'status':
        status = payload.get('status')
        if status not in STATUSES:
            raise ValueError('Choose a reward status')
        if status == entry['status']:
            raise ValueError(f'This reward is already marked {STATUSES[status].lower()}')
        changes = {'status': status, 'note': clean(payload.get('note'), NOTE_LIMIT) or None}
    elif action == 'remove':
        changes = {'removed': 1}
    else:
        raise ValueError('Unknown reward change')
    update(conn, entry, changes, 'pilot', None, player_id, stamp, action, mutation)


def line(entry):
    text = f"- [R{entry['id']}] {entry['giver']}: {entry['reward']}"
    if entry['condition']:
        text += f" (condition: {entry['condition']})"
    text += f" -- {STATUSES[entry['status']].lower()}"
    if entry.get('note'):
        text += f" ({entry['note']})"
    if entry['status'] == 'paid' and entry.get('updated_source') == 'wrapup':
        text += ' (paid in the wrap-up epilogue)'
    return text


def record_text(entries):
    """The rewards record for the AI-DM, the Pilot's Ask and the wrap-up."""
    if not entries:
        return '\n\nRewards recorded by TableForge: none yet.'
    return ('\n\nRewards recorded by TableForge (authoritative for the rewards listed):\n'
            + '\n'.join(line(entry) for entry in entries))
