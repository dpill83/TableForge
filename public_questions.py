"""Durable public questions, independent of narration and combat transitions."""
import json
import uuid

import facts
import treasure
import passive_discovery

TIMEOUT = 180


def initialize(conn, stamp):
    conn.execute('''CREATE TABLE IF NOT EXISTS public_questions (
        id TEXT PRIMARY KEY, save_id TEXT NOT NULL REFERENCES saves(id),
        player_id TEXT NOT NULL REFERENCES players(id),
        message_id INTEGER NOT NULL UNIQUE REFERENCES messages(id),
        session_id TEXT NOT NULL REFERENCES sessions(id), beat INTEGER NOT NULL,
        source_message_id INTEGER, context TEXT NOT NULL,
        status TEXT NOT NULL, answer TEXT, token TEXT, error TEXT,
        UNIQUE(save_id,id))''')
    # No provider workers survive a process restart. Retrying keeps the original context.
    conn.execute("UPDATE saves SET updated_at=? WHERE id IN (SELECT save_id FROM public_questions WHERE status='pending')", (stamp,))
    conn.execute("UPDATE public_questions SET status='failed',token=NULL,error='Question interrupted; retry.' WHERE status='pending'")
    conn.execute('CREATE INDEX IF NOT EXISTS public_questions_save ON public_questions(save_id)')


def visible(conn, save_id):
    return {row['message_id']: dict(row) for row in conn.execute(
        'SELECT id,message_id,player_id,beat,source_message_id,status,answer,error '
        'FROM public_questions WHERE save_id=?', (save_id,))}


def recent_rulings(messages):
    return [
        {'character': message['name'], 'beat': message['ooc']['beat'],
         'question': message['body'], 'answer': message['ooc']['answer']}
        for message in messages if message.get('ooc', {}).get('status') == 'complete'
    ][-20:]


def narration_exchanges(state):
    """Keep recent rulings and the table's current reports, even without an AI answer."""
    messages = state['messages']
    beat = state['save']['beat']
    handoff = state.get('combat')
    active_combat = handoff and handoff['phase'] != 'complete'

    def relevant(message):
        return (message['ooc']['beat'] >= beat - 1
                or (active_combat and message['created_at'] >= handoff['created_at']))

    completed = [message for message in messages if message.get('ooc', {}).get('status') == 'complete']
    recent_ids = {message['id'] for message in completed[-20:]}
    rulings = [
        {'character': message['name'], 'beat': message['ooc']['beat'],
         'question': message['body'], 'answer': message['ooc']['answer']}
        for message in completed if message['id'] in recent_ids or relevant(message)
    ]
    unanswered = [
        {'character': message['name'], 'beat': message['ooc']['beat'],
         'message': message['body'], 'status': message['ooc']['status']}
        for message in messages if message.get('ooc', {}).get('status') in ('pending', 'failed')
        and relevant(message)
    ]
    return rulings, unanswered


def context(state, question, images=None, *, character):
    # Deliberately never load a cartridge, summary, private thread, or pending IC actions. Open facts are
    # player-safe: they come from shared play and every player already reads them in the Journal.
    published = [m for m in state['messages'] if m['kind'] == 'ai'][-20:]
    result = {'purpose': 'ooc', 'title': state['cartridge']['title'],
              'beat': state['save']['beat'], 'character': character, 'question': question,
              'messages': [{'kind': 'ai', 'name': m['name'], 'body': m['body']} for m in published],
              'publicRulings': recent_rulings(state['messages']),
              'publicNotes': [{'title': n['title'], 'body': n['body']} for n in state.get('notes', [])],
              'publicOutcomes': [e['body'] for e in state.get('events', [])
                                 if e['kind'] in ('combat_outcome', 'combat_correction')],
              'publicFacts': facts.public_text(state.get('facts')),
              'characterRenames': [e['body'] for e in state.get('events', []) if e['kind'] == 'character_rename']}
    result['knownLoot'] = treasure.public_context(state.get('events', []))
    result['passiveDiscoveries'] = list(passive_discovery.published(state.get('events', [])).values())[-20:]
    if images:
        result['questionImages'] = [{'mime': image['mime'], 'data': image['data']} for image in images]
    return result


def claim(conn, request_id):
    token = str(uuid.uuid4())
    row = conn.execute('SELECT * FROM public_questions WHERE id=?', (request_id,)).fetchone()
    if row['status'] in ('complete', 'pending'):
        return None
    conn.execute("UPDATE public_questions SET status='pending',token=?,error=NULL WHERE id=?", (token, request_id))
    return token, json.loads(row['context']), row['session_id']


def finish(conn, request_id, token, answer=None):
    return conn.execute('''UPDATE public_questions SET status=?,answer=?,error=?,token=NULL
        WHERE id=? AND token=? AND status='pending' ''',
        ('complete' if answer else 'failed', answer,
         None if answer else 'The AI-DM could not answer. Retry this question.', request_id, token)).rowcount
