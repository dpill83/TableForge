"""Ending an adventure: the AI-DM's ending marker and the Pilot's wrap-up tally."""
import json
import unittest
from unittest.mock import patch

import adventure_end
import ai
import chat_export
import combat
import server
import test_flow


class AdventureEndTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    ready_save = test_flow.FlowTest.ready_save
    override = test_flow.FlowTest.override
    cartridge_zip = test_flow.FlowTest.cartridge_zip

    def advance(self, save_id, text):
        fake = test_flow.FakeProvider(text)
        with patch.object(server, 'schedule_summary'), patch.object(ai, 'current_provider', return_value=fake):
            state = self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        return state, fake

    def wrap_up(self, save_id, player, pilot=True, provider=None):
        with patch.object(ai, 'current_provider', return_value=provider or ai.MockProvider()):
            return self.api(f'/api/saves/{save_id}/wrap-up', {'playerId': player, 'pilot': pilot})

    def events(self, state, kind):
        return [e for e in state['events'] if e['kind'] == kind]

    def test_the_ai_dm_calls_the_ending_and_a_pilot_wraps_up(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        state, fake = self.advance(save_id, 'The saint falls silent and the bells ring out over the valley.\n'
                                            '[Adventure: complete]')
        # The narration was told how to call the ending; the marker never reaches the table.
        self.assertIn('[Adventure: complete]', ai.chat_messages(fake.context)[0]['content'])
        self.assertEqual(state['messages'][-1]['body'], 'The saint falls silent and the bells ring out over the valley.')
        self.assertEqual(adventure_end.pending(state), {'messageId': state['messages'][-1]['id']})
        before = (len(state['messages']), state['save']['beat'], [p['ready'] for p in state['players']])

        self.assertIn('Pilot Mode', self.api_error(f'/api/saves/{save_id}/wrap-up', {'playerId': player})['error'])
        wrapped = self.wrap_up(save_id, player)
        written = self.events(wrapped, adventure_end.WRAPUP)
        self.assertEqual(len(written), 1)
        self.assertIn('## Rewards (OOC)', json.loads(written[0]['body'])['text'])
        self.assertEqual(written[0]['player_id'], player)
        # A table event: no new message, beat or Ready change, and the offer is answered.
        self.assertEqual((len(wrapped['messages']), wrapped['save']['beat'], [p['ready'] for p in wrapped['players']]),
                         before)
        self.assertIsNone(adventure_end.pending(wrapped))
        self.assertIsNone(wrapped['activity']['aiDm'])
        with server.LOCK, server.db() as conn:
            exported = chat_export.export_chat(conn, save_id)[1].decode()
        self.assertIn('### Adventure complete', exported)
        self.assertIn('## Rewards (OOC)', exported)
        log = self.api(f'/api/saves/{save_id}/request-log?playerId={player}&pilot=true')['entries']
        self.assertEqual(log[-1]['purpose'], 'wrapup')
        # Play can continue; the AI-DM is no longer asked to call the ending, and never sees the wrap-up.
        _, fake = self.advance(save_id, 'Weeks later, a letter arrives.')
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertNotIn('[Adventure: complete]', content)
        self.assertNotIn('Mock epilogue', json.dumps(fake.context))

    def test_the_wrap_up_sees_records_and_fights_but_not_unfound_loot(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.advance(save_id, 'You reach the chapel.')
        with server.LOCK, server.db() as conn:
            session = server.active_session(conn, save_id)
            conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                         (save_id, session['id'], player, 'combat_outcome', 'Three ghouls destroyed.', server.utc()))
            # A tracked item found long ago: only its published facts reach the wrap-up.
            conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                         (save_id, session['id'], 'loot_reveal', json.dumps({'messageId': None, 'reveals': [
                             {'itemId': 'gem', 'number': 1, 'key': 'handled', 'text': 'A star-shaped sapphire.'},
                             {'itemId': 'gem', 'number': 1, 'key': 'parted', 'text': 'Given to the abbess.'}]}),
                          server.utc()))
        fake = test_flow.FakeProvider('## Epilogue\n\nDone.')
        self.wrap_up(save_id, player, provider=fake)
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertEqual(fake.context['purpose'], 'wrapup')
        self.assertIn('## Rewards (OOC)', content)
        self.assertIn('Three ghouls destroyed.', content)
        self.assertIn('Party:', content)
        self.assertIn('A star-shaped sapphire.', content)
        self.assertIn('"status": "Gone"', content)
        self.assertNotIn('Private authored item reference', content)

    def test_no_wrap_up_mid_fight_and_a_fight_drops_the_ending_marker(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        state, _ = self.advance(save_id, 'The doors burst open!\n[Adventure: complete]\n' + combat.MARKER)
        self.assertEqual(self.events(state, adventure_end.SUGGESTED), [])
        self.assertIn('Finish the fight', self.api_error(f'/api/saves/{save_id}/wrap-up',
                                                         {'playerId': player, 'pilot': True})['error'])

    def test_only_a_whole_marker_line_counts(self):
        self.assertEqual(adventure_end.take_marker('A sign: "[Adventure: complete]".'),
                         ('A sign: "[Adventure: complete]".', False))
        self.assertEqual(adventure_end.take_marker('The end.\n[ adventure : COMPLETE ]\n'), ('The end.', True))


if __name__ == '__main__':
    unittest.main()
