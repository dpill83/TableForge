"""Ending an adventure: the AI-DM's ending marker and the Pilot's wrap-up tally."""
import json
import unittest
from unittest.mock import patch

import adventure_end
import ai
import campaign_handoff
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

    def test_handoff_requires_pilot_and_wrapup(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        path = f'/api/saves/{save_id}/campaign-handoff'
        payload = {'playerId': player, 'pilot': True}
        self.assertIn('Pilot Mode', self.api_error(path, {'playerId': player})['error'])
        self.assertIn('Wrap up', self.api_error(path, payload)['error'])
        self.advance(save_id, 'The party returns.')
        wrapped = self.wrap_up(save_id, player)
        answer = {'log': {'summary': 'The party returned. Rewards: 100 XP each.', 'endedAt': '', 'whoDidWhat': ''},
                  'changes': [{'op': 'add', 'section': 'openThreads', 'entry': {'summary': 'Mock thread.', 'stakes': ''}}]}
        invalid = test_flow.FakeProvider('not JSON')
        with patch.object(ai, 'current_provider', return_value=invalid):
            self.assertIn('try again', self.api_error(path, payload)['error'])
        fake = test_flow.FakeProvider(json.dumps(answer))
        with patch.object(ai, 'current_provider', return_value=fake):
            draft = self.api(path, payload)
        self.assertEqual(draft['campaignStatePatch'], 1)
        self.assertEqual(draft['adventure'], wrapped['cartridge']['title'])
        self.assertEqual(answer['log']['summary'], draft['log']['summary'])
        self.assertEqual(fake.context['purpose'], campaign_handoff.PURPOSE)
        self.assertEqual(draft['changes'][1], answer['changes'][0])
        self.assertEqual(wrapped['events'], self.api(f'/api/saves/{save_id}')['events'])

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

    def test_only_a_whole_goal_line_counts(self):
        self.assertEqual(adventure_end.take_goal_marker('She said "[Adventure: goal met]".'),
                         ('She said "[Adventure: goal met]".', False))
        self.assertEqual(adventure_end.take_goal_marker('Helga steps into the street.\n[ adventure : GOAL  MET ]\n'),
                         ('Helga steps into the street.', True))

    def test_the_ai_dm_records_the_win_and_narration_moves_to_wrap_up(self):
        save_id = self.ready_save()
        state, fake = self.advance(save_id, 'Helga walks out into the harbor lane, alive.\n[Adventure: goal met]')
        # Before the win: told how to call it, and that the open thread belongs to the next adventure.
        before = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('[Adventure: goal met]', before)
        self.assertIn('NEXT adventure', before)
        self.assertIn('the main goal has not been recorded as met', before)
        self.assertNotIn('has achieved', before)
        # Rewards follow their own conditions, and uncertain payment is asked about, not assumed.
        self.assertIn('need not be the main goal', before)
        self.assertIn('ask the players in one short out-of-character line', before)
        # The marker never reaches the table; the win is a saved event that changes nothing else.
        self.assertEqual(state['messages'][-1]['body'], 'Helga walks out into the harbor lane, alive.')
        met = self.events(state, adventure_end.GOAL_MET)
        self.assertEqual(len(met), 1)
        self.assertEqual(json.loads(met[0]['body']), {'messageId': state['messages'][-1]['id'], 'source': 'ai-dm'})
        self.assertIsNone(adventure_end.pending(state))
        # After the win: wrap-up rules, no second goal call, still a way to end; a repeat marker is not re-recorded.
        state, fake = self.advance(save_id, 'You head back below.\n[Adventure: goal met]')
        after = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('Adventure status: the party has achieved', after)
        self.assertIn('the trail goes no further for now', after)
        self.assertIn('NEXT adventure', after)
        self.assertNotIn('[Adventure: goal met]', after)
        self.assertIn('[Adventure: complete]', after)
        self.assertEqual(fake.context['report']['adventureGoal'], {'met': True, 'wrappedUp': False})
        self.assertEqual(state['messages'][-1]['body'], 'You head back below.')
        self.assertEqual(len(self.events(state, adventure_end.GOAL_MET)), 1)

    def test_a_fight_starting_is_not_a_win(self):
        save_id = self.ready_save()
        state, _ = self.advance(save_id, 'Leopold lashes out!\n[Adventure: goal met]\n' + combat.MARKER)
        self.assertEqual(self.events(state, adventure_end.GOAL_MET), [])

    def test_a_pilot_marks_and_clears_the_goal(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.advance(save_id, 'You reach the basin.')
        path = f'/api/saves/{save_id}/adventure-goal'
        self.assertIn('Pilot Mode', self.api_error(path, {'playerId': player, 'met': True})['error'])
        self.assertIn('main goal', self.api_error(path, {'playerId': player, 'pilot': True, 'met': 'yes'})['error'])
        state = self.api(path, {'playerId': player, 'pilot': True, 'met': True})
        self.assertTrue(adventure_end.goal_met(state))
        self.assertEqual(self.events(state, adventure_end.GOAL_MET)[0]['player_id'], player)
        # Marking it again is a no-op, not a second record; no beat, Ready or message change.
        again = self.api(path, {'playerId': player, 'pilot': True, 'met': True})
        self.assertEqual(len(self.events(again, adventure_end.GOAL_MET)), 1)
        self.assertEqual((again['save']['beat'], len(again['messages'])), (state['save']['beat'], len(state['messages'])))
        _, fake = self.advance(save_id, 'Celesta counts out the coins.')
        self.assertIn('Adventure status: the party has achieved', ai.chat_messages(fake.context)[0]['content'])
        cleared = self.api(path, {'playerId': player, 'pilot': True, 'met': False})
        self.assertFalse(adventure_end.goal_met(cleared))
        self.assertEqual(self.events(cleared, adventure_end.GOAL_CLEARED)[0]['player_id'], player)
        _, fake = self.advance(save_id, 'Leopold waits.')
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('[Adventure: goal met]', content)
        self.assertNotIn('has achieved', content)

    def test_the_wrap_up_judges_each_reward_and_knows_the_goal(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.advance(save_id, 'You mark the route for the watch, but Helga is still below.')
        fake = test_flow.FakeProvider('## Epilogue\n\nCelesta pays for the route.')
        self.wrap_up(save_id, player, provider=fake)
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('Main goal status (recorded by TableForge): not recorded as met.', content)
        self.assertIn('can miss its main goal and still earn partial or full payment', content)
        self.assertIn('payment unconfirmed', content)
        self.assertIn('The epilogue and the tally must agree', content)
        self.api(f'/api/saves/{save_id}/adventure-goal', {'playerId': player, 'pilot': True, 'met': True})
        fake = test_flow.FakeProvider('## Epilogue\n\nDone.')
        self.wrap_up(save_id, player, provider=fake)
        self.assertIn('Main goal status (recorded by TableForge): met.', ai.chat_messages(fake.context)[0]['content'])

    def test_the_pilots_private_ask_gets_the_same_status(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.advance(save_id, 'Helga steps into the lane.')

        def ask():
            fake = test_flow.FakeProvider('Noted.')
            with patch.object(ai, 'current_provider', return_value=fake):
                self.api(f'/api/saves/{save_id}/ask', {'playerId': player, 'pilot': True, 'text': 'Is this adventure over?'})
            return ai.chat_messages(fake.context)[0]['content']

        content = ask()
        self.assertIn('NEXT adventure', content)
        self.assertIn('the main goal has not been recorded as met', content)
        self.api(f'/api/saves/{save_id}/adventure-goal', {'playerId': player, 'pilot': True, 'met': True})
        content = ask()
        self.assertIn('Adventure status: the party has achieved', content)
        self.assertIn('need not be the main goal', content)
        # Ask cannot publish narration, so it is never told to emit markers.
        self.assertNotIn('[Adventure:', content)

    def test_after_the_win_the_completion_terms_stay_in_focus(self):
        module = ('# Rescue\n## Running notes\nAdventure shape: bring Helga back to the street alive.\n'
                  '## Areas\n### Area 1: The Drain\nDRAIN NOTES\n### Area 2: The Basin\n'
                  'BASIN NOTES. Return and report: pay 100 gp each.\n')
        rooms = [{'roomNumber': 1, 'beat': 'entrance', 'connectsTo': [3]}, {'roomNumber': 2, 'beat': 'boss', 'connectsTo': [3]},
                 {'roomNumber': 3, 'connectsTo': [1, 2]}]
        module += '### Area 3: The Junction\nJUNCTION NOTES\n'
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1, 'title': 'Rescue',
                                         'resources': {}}),
            'module.md': module, 'run-data.json': json.dumps({'title': 'Rescue', 'rooms': rooms})})
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'name': 'Rescue',
                                       'players': [{'name': 'Dan', 'character': 'George'}]})
        save_id, player = save['save']['id'], save['players'][0]['id']
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'I look around.'})
        _, fake = self.advance(save_id, 'Water drips.')
        self.assertNotIn('pay 100 gp each', ai.chat_messages(fake.context)[0]['content'])
        self.api(f'/api/saves/{save_id}/adventure-goal', {'playerId': player, 'pilot': True, 'met': True})
        _, fake = self.advance(save_id, 'The lane is quiet.')
        self.assertIn('pay 100 gp each', ai.chat_messages(fake.context)[0]['content'])
        reasons = {item['title']: item['reason'] for item in fake.context['report']['module']['included']}
        self.assertEqual(reasons['Area 2: The Basin'], 'completion terms (main goal met)')


if __name__ == '__main__':
    unittest.main()
