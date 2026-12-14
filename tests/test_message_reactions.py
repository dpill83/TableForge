"""Emoji reactions are saved and shared, and never affect play or reach the AI-DM (D-056)."""
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

import ai
import chat_export
import message_reactions
import server
from test_flow import FakeProvider, FlowTest as _FlowTest


class MessageReactionTest(unittest.TestCase):
    setUp = _FlowTest.setUp
    tearDown = _FlowTest.tearDown
    api = _FlowTest.api
    api_error = _FlowTest.api_error
    ready_save = _FlowTest.ready_save

    def prepare(self):
        self.save_id = self.ready_save()
        state = self.state()
        self.first, self.second = [player['id'] for player in state['players']]
        self.message = next(m for m in state['messages'] if m['body'] == 'I look ahead.')['id']
        return state

    def state(self):
        return self.api(f'/api/saves/{self.save_id}')

    def route(self, message_id=None):
        return f'/api/saves/{self.save_id}/messages/{message_id or self.message}/reaction'

    def react(self, emoji='👍', on=True, player=None, message_id=None):
        return self.api(self.route(message_id), {'playerId': player or self.first, 'emoji': emoji, 'on': on})['reactions']

    def test_reactions_are_shared_saved_and_removable(self):
        self.prepare()
        self.react()
        self.react('😂')
        self.react(player=self.second)
        # A retried request changes nothing.
        self.react(player=self.second)
        expected = [(self.first, '👍'), (self.first, '😂'), (self.second, '👍')]
        server.initialize()
        self.assertEqual([(r['playerId'], r['emoji']) for r in self.state()['reactions']], expected)
        self.react(on=False)
        self.react(on=False)
        self.assertEqual([(r['playerId'], r['emoji']) for r in self.state()['reactions']], expected[1:])

    def test_reacting_leaves_ready_messages_and_save_time_alone(self):
        self.prepare()
        self.api(f'/api/saves/{self.save_id}/ready', {'playerId': self.second, 'ready': True})
        before = self.state()
        self.react(player=self.second)
        after = self.state()
        for key in ('save', 'players', 'messages', 'events'):
            self.assertEqual(after[key], before[key])

    def test_reactions_work_in_combat_and_while_the_ai_dm_responds(self):
        self.prepare()
        with server.db() as conn:
            conn.execute("UPDATE saves SET mode='combat' WHERE id=?", (self.save_id,))
        server.GENERATING[self.save_id] = "advance"
        try:
            self.assertEqual(len(self.react()), 1)
        finally:
            server.GENERATING.pop(self.save_id, None)

    def test_invalid_reactions_are_refused(self):
        self.prepare()
        body = {'playerId': self.first, 'emoji': '👍', 'on': True}
        for change in ({'emoji': '✅'}, {'emoji': None}, {'emoji': ['👍']}, {'on': 'yes'}, {'playerId': 'nobody'}, {'playerId': None}):
            self.api_error(self.route(), {**body, **change})
        self.api_error(self.route(999999), body)
        self.api_error(self.route('abc'), body)
        self.assertEqual(self.state()['reactions'], [])

    def test_a_deleted_message_takes_its_reactions_out_of_view(self):
        self.prepare()
        self.react(player=self.second)
        self.api(f'/api/saves/{self.save_id}/messages/{self.message}/delete', {'playerId': self.first})
        self.assertEqual(self.state()['reactions'], [])
        self.api_error(self.route(), {'playerId': self.second, 'emoji': '👍', 'on': True})

    def test_the_ai_dm_and_the_export_never_see_reactions(self):
        self.prepare()
        self.react('🔥')
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{self.save_id}/advance', {'beat': 1})
        sent = json.dumps(fake.context, ensure_ascii=False, default=str)
        self.assertIn('I look ahead.', sent)
        self.assertNotIn('🔥', sent)
        self.assertNotIn('reactions', fake.context)
        with server.db() as conn:
            self.assertNotIn('🔥', chat_export.export_chat(conn, self.save_id)[1].decode())

    def test_deleting_a_playthrough_removes_its_reactions(self):
        self.prepare()
        self.react()
        name = self.state()['save']['name']
        self.api(f'/api/saves/{self.save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': name})
        with server.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM message_reactions').fetchone()[0], 0)

    def test_browser_and_server_offer_the_same_reactions(self):
        source = (Path(server.__file__).parent / 'web' / 'js' / 'reactions.js').read_text(encoding='utf-8')
        offered = re.findall(r"'([^']+)'", re.search(r'const EMOJI=\[(.*?)\]', source).group(1))
        self.assertEqual(tuple(offered), message_reactions.EMOJI)


if __name__ == '__main__':
    unittest.main()
