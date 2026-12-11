"""Players edit or delete their own messages until the AI-DM answers the beat."""
import base64
import json
import sqlite3
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from unittest.mock import patch

import ai
import chat_export
import server
from test_flow import FakeProvider, FlowTest as _FlowTest


JPEG = b'\xff\xd8\xff\xe0test-image\xff\xd9'


class PendingMessageTest(unittest.TestCase):
    setUp = _FlowTest.setUp
    tearDown = _FlowTest.tearDown
    api = _FlowTest.api
    api_error = _FlowTest.api_error
    ready_save = _FlowTest.ready_save

    def prepare(self):
        self.save_id = self.ready_save()
        state = self.api(f'/api/saves/{self.save_id}')
        self.first, self.second = [player['id'] for player in state['players']]
        self.message = next(m for m in state['messages'] if m['body'] == 'I look ahead.')
        return state

    def change(self, action, message_id=None, player=None, **extra):
        return self.api(f'/api/saves/{self.save_id}/messages/{message_id or self.message["id"]}/{action}',
                        {'playerId': player or self.first, **extra})

    def change_error(self, action, message_id=None, player=None, **extra):
        return self.api_error(f'/api/saves/{self.save_id}/messages/{message_id or self.message["id"]}/{action}',
                              {'playerId': player or self.first, **extra})

    def advance(self):
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{self.save_id}/advance', {'beat': 1})
        return fake.context

    def ready(self, player, ready=True):
        return self.api(f'/api/saves/{self.save_id}/ready', {'playerId': player, 'ready': ready})

    def test_edit_replaces_text_for_the_table_and_the_ai_dm(self):
        self.prepare()
        edited = self.change('edit', text='I roll a 13 on the save and a 16 on Investigation.')
        message = next(m for m in edited['messages'] if m['id'] == self.message['id'])
        self.assertEqual(message['body'], 'I roll a 13 on the save and a 16 on Investigation.')
        self.assertTrue(message['edited_at'])
        # A refresh or a reconnecting player sees the same corrected message.
        server.initialize()
        restored = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(next(m for m in restored['messages'] if m['id'] == self.message['id'])['body'],
                         message['body'])
        self.ready(self.first)
        context = self.advance()
        bodies = [m['body'] for m in context['messages']]
        self.assertIn('I roll a 13 on the save and a 16 on Investigation.', bodies)
        self.assertNotIn('I look ahead.', bodies)
        self.assertNotIn('I look ahead.', json.dumps(ai.chat_messages(context)))

    def test_change_resets_only_the_authors_ready(self):
        state = self.prepare()
        self.assertTrue(all(p['ready'] for p in state['players']))
        edited = self.change('edit', text='I look behind us.')
        ready = {p['id']: p['ready'] for p in edited['players']}
        self.assertEqual(ready, {self.first: 0, self.second: 1})
        self.ready(self.first)
        unchanged = self.change('edit', text='I look behind us.')
        self.assertEqual({p['id']: p['ready'] for p in unchanged['players']}, {self.first: 1, self.second: 1})
        deleted = self.change('delete')
        self.assertEqual({p['id']: p['ready'] for p in deleted['players']}, {self.first: 0, self.second: 1})

    def test_delete_hides_the_message_everywhere_but_keeps_it_in_the_save(self):
        self.prepare()
        self.api(f'/api/saves/{self.save_id}/messages', {
            'playerId': self.first, 'text': 'A sketch.',
            'image': {'mime': 'image/jpeg', 'data': base64.b64encode(JPEG).decode()}})
        state = self.api(f'/api/saves/{self.save_id}')
        sketch = state['messages'][-1]
        [attachment] = state['attachments']
        self.change('edit', text='I go left.')
        deleted = self.change('delete', sketch['id'])
        self.assertNotIn(sketch['id'], [m['id'] for m in deleted['messages']])
        self.assertEqual(deleted['attachments'], [])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f'{self.base}/api/saves/{self.save_id}/attachments/{attachment["id"]}')
        self.assertEqual(caught.exception.code, 404)
        self.ready(self.first)
        context = self.advance()
        self.assertNotIn('A sketch.', [m['body'] for m in context['messages']])
        with server.db() as conn:
            exported = chat_export.export_chat(conn, self.save_id)[1].decode('utf-8')
        self.assertNotIn('A sketch.', exported)
        self.assertIn('I go left.', exported)
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            kept = conn.execute('SELECT body,deleted_at FROM messages WHERE id=?', (sketch['id'],)).fetchone()
            revisions = conn.execute('SELECT action,body FROM message_revisions ORDER BY id').fetchall()
        self.assertEqual(kept[0], 'A sketch.')
        self.assertTrue(kept[1])
        self.assertEqual(revisions, [('edit', 'I look ahead.'), ('delete', 'A sketch.')])

    def test_only_the_author_may_change_a_message(self):
        self.prepare()
        self.assertEqual(self.change_error('edit', player=self.second, text='Hijacked.')['error'],
                         'You can change only your own messages')
        self.assertEqual(self.change_error('delete', player=self.second)['error'],
                         'You can change only your own messages')

    def test_answered_messages_are_history(self):
        self.prepare()
        self.advance()
        for action in ('edit', 'delete'):
            self.assertEqual(self.change_error(action, text='Too late.')['error'],
                             'The AI-DM has already answered that message')
        state = self.api(f'/api/saves/{self.save_id}')
        self.assertIn('I look ahead.', [m['body'] for m in state['messages']])

    def test_no_change_while_the_ai_dm_reads_the_beat(self):
        self.prepare()
        server.GENERATING[self.save_id] = 'advance'
        try:
            self.assertEqual(self.change_error('edit', text='Changed.')['error'], 'The AI-DM is already responding')
        finally:
            server.GENERATING.pop(self.save_id, None)

    def test_no_change_during_combat_or_to_other_kinds(self):
        self.prepare()
        self.assertEqual(self.change_error('edit', text='')['error'], 'Message must contain 1 to 20,000 characters')
        self.assertEqual(self.change_error('edit', 999999, text='x')['error'], 'That message can no longer be changed')
        self.api(f'/api/saves/{self.save_id}/mode', {'mode': 'combat', 'playerId': self.first})
        self.assertEqual(self.change_error('edit', text='In combat.')['error'], 'Messages cannot be changed during combat')

    def test_deleted_messages_cannot_be_edited_or_resent(self):
        self.prepare()
        self.change('delete')
        self.assertEqual(self.change_error('edit', text='Back again.')['error'], 'That message can no longer be changed')

    def test_a_save_with_revisions_can_still_be_deleted(self):
        self.prepare()
        self.change('edit', text='I look behind us.')
        self.api(f'/api/saves/{self.save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': 'Our game'})
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM message_revisions').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
