"""Promised rewards: a save-side record of what was offered, earned and paid (issue #130)."""
import json
import unittest
from unittest.mock import patch

import adventure_end
import ai
import narration_stream
import rewards
import server
import test_flow

OFFER = '[Reward: offer | Celesta | 100 gp per character | scout the drains and return a usable route]'


class RewardMarkersTest(unittest.TestCase):
    def test_only_whole_marker_lines_count_and_every_marker_line_is_stripped(self):
        text, changes = rewards.take_markers(
            'Celesta nods.\n' + OFFER + '\n[ reward : R2 Not Earned | Helga was lost ]\n'
            '[Reward: 3 paid]\n[Reward: nonsense]\nA sign reads "[Reward: 4 paid]".')
        self.assertEqual(text, 'Celesta nods.\nA sign reads "[Reward: 4 paid]".')
        self.assertEqual(changes, [
            {'offer': {'giver': 'Celesta', 'reward': '100 gp per character',
                       'condition': 'scout the drains and return a usable route'}},
            {'id': 2, 'status': 'not_earned', 'note': 'Helga was lost'},
            {'id': 3, 'status': 'paid', 'note': ''},
        ])

    def test_an_offer_needs_a_giver_and_a_reward(self):
        self.assertEqual(rewards.take_markers('[Reward: offer | Celesta]')[1], [])
        self.assertEqual(rewards.take_markers('[Reward: offer | | 10 gp]')[1], [])

    def test_streaming_holds_back_reward_markers(self):
        self.assertEqual(narration_stream.preview_text('Coins clink.\n[Reward: 1 pa'), 'Coins clink.')
        self.assertEqual(narration_stream.preview_text('Coins clink.\n[Rewa'), 'Coins clink.')
        self.assertTrue(narration_stream.contains_control('Done.\n[Reward: 1 paid]'))

    def test_the_opening_gets_reward_rules_but_no_goal_or_ending(self):
        text = adventure_end.instructions({'events': [], 'rewards': []}, 'hook')
        self.assertIn('[Reward: offer |', text)
        self.assertIn('Rewards recorded by TableForge: none yet.', text)
        self.assertNotIn('[Adventure:', text)


class RewardFlowTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    ready_save = test_flow.FlowTest.ready_save
    override = test_flow.FlowTest.override

    def advance(self, save_id, text):
        fake = test_flow.FakeProvider(text)
        with patch.object(server, 'schedule_summary'), patch.object(ai, 'current_provider', return_value=fake):
            state = self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        return state, fake

    def changes(self, save_id):
        with server.LOCK, server.db() as conn:
            return [dict(row) for row in conn.execute(
                'SELECT action,status,source,source_ref,player_id FROM reward_changes WHERE save_id=? ORDER BY id',
                (save_id,))]

    def setup_save(self):
        save_id = self.ready_save()
        return save_id, self.api(f'/api/saves/{save_id}')['players'][0]['id']

    def test_the_ai_dm_records_an_offer_and_pays_it_once(self):
        save_id, _ = self.setup_save()
        state, fake = self.advance(save_id, 'Celesta slides a map across the counter.\n' + OFFER)
        self.assertIn('[Reward: offer |', ai.chat_messages(fake.context)[0]['content'])
        self.assertEqual(state['messages'][-1]['body'], 'Celesta slides a map across the counter.')
        [entry] = state['rewards']
        self.assertEqual((entry['giver'], entry['reward'], entry['status'], entry['source'], entry['source_ref']),
                         ('Celesta', '100 gp per character', 'offered', 'ai-dm', state['messages'][-1]['id']))
        rid = entry['id']
        # The same offer again is not a second reward.
        state, fake = self.advance(save_id, 'She repeats the terms.\n' + OFFER)
        self.assertEqual(len(state['rewards']), 1)
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn(f'[R{rid}] Celesta: 100 gp per character (condition: scout the drains and return a usable '
                      f'route) -- offered', content)
        self.assertEqual(fake.context['report']['rewards']['offered'], 1)
        # Failing the main goal does not matter: the route earns the fee.
        state, _ = self.advance(save_id, 'You hand over the route; Helga is still missing.\n'
                                         f'[Reward: {rid} earned]')
        self.assertEqual(state['rewards'][0]['status'], 'earned')
        state, fake = self.advance(save_id, f'Celesta counts out the coins.\n[Reward: {rid} paid]')
        self.assertIn('-- earned, not yet paid', ai.chat_messages(fake.context)[0]['content'])
        self.assertEqual(state['rewards'][0]['status'], 'paid')
        revision = state['rewards'][0]['revision']
        # A second payment, or moving a paid reward backwards, is ignored.
        state, fake = self.advance(save_id, f'She pays again?\n[Reward: {rid} paid]\n[Reward: {rid} earned]')
        self.assertIn('-- paid', ai.chat_messages(fake.context)[0]['content'])
        self.assertEqual((state['rewards'][0]['status'], state['rewards'][0]['revision']), ('paid', revision))
        self.assertEqual([c['status'] for c in self.changes(save_id)], ['offered', 'earned', 'paid'])
        # The record does not depend on chat history: it survives a fresh read of the save.
        self.assertEqual(self.api(f'/api/saves/{save_id}')['rewards'][0]['status'], 'paid')

    def test_a_pilot_corrects_the_record(self):
        save_id, player = self.setup_save()
        self.advance(save_id, 'You reach the basin.')
        path = f'/api/saves/{save_id}/rewards'

        def change(**body):
            return self.api(path, {'playerId': player, 'pilot': True, 'mutationId': server.uuid.uuid4().hex, **body})

        self.assertIn('Pilot Mode', self.api_error(path, {'playerId': player, 'action': 'add', 'mutationId': 'x',
                                                          'giver': 'Celesta', 'reward': '100 gp'})['error'])
        self.assertIn('who owes', self.api_error(path, {'playerId': player, 'pilot': True, 'mutationId': 'y',
                                                        'action': 'add', 'giver': 'Celesta'})['error'])
        state = self.api(path, {'playerId': player, 'pilot': True, 'mutationId': 'add-1', 'action': 'add',
                                'giver': 'Celesta', 'reward': '100 gp per character', 'condition': 'a usable route'})
        retried = self.api(path, {'playerId': player, 'pilot': True, 'mutationId': 'add-1', 'action': 'add',
                                  'giver': 'Celesta', 'reward': '100 gp per character'})
        self.assertEqual(len(retried['rewards']), 1)
        entry = state['rewards'][0]
        self.assertEqual((entry['source'], entry['created_by'], entry['status']), ('pilot', player, 'offered'))
        state = change(action='status', id=entry['id'], revision=entry['revision'], status='paid',
                       note='Paid at the Silver Spoon')
        paid = state['rewards'][0]
        self.assertIn('already marked paid', self.api_error(path, {
            'playerId': player, 'pilot': True, 'mutationId': 'p2', 'action': 'status', 'id': paid['id'],
            'revision': paid['revision'], 'status': 'paid'})['error'])
        stale = self.api_error(path, {'playerId': player, 'pilot': True, 'mutationId': 'p3', 'action': 'edit',
                                      'id': paid['id'], 'revision': entry['revision'], 'giver': 'C', 'reward': 'R'})
        self.assertEqual(stale['code'], 'reward_conflict')
        # A Pilot can undo a payment the AI-DM recorded by mistake.
        state = change(action='status', id=paid['id'], revision=paid['revision'], status='earned')
        self.assertEqual(state['rewards'][0]['status'], 'earned')
        entry = state['rewards'][0]
        state = change(action='edit', id=entry['id'], revision=entry['revision'], giver='Celesta Rook',
                       reward='100 gp each', condition='scout and report')
        self.assertEqual(state['rewards'][0]['giver'], 'Celesta Rook')
        entry = state['rewards'][0]
        state = change(action='remove', id=entry['id'], revision=entry['revision'])
        self.assertEqual(state['rewards'], [])
        self.assertEqual([c['action'] for c in self.changes(save_id)], ['add', 'status', 'status', 'edit', 'remove'])
        self.assertTrue(all(c['player_id'] == player for c in self.changes(save_id)))

    def test_a_retried_add_stays_applied_after_the_reward_changes(self):
        save_id, player = self.setup_save()
        self.advance(save_id, 'You reach the basin.')
        add = {'playerId': player, 'pilot': True, 'mutationId': 'add-a', 'action': 'add',
               'giver': 'Celesta', 'reward': '100 gp per character'}
        rid = self.api(f'/api/saves/{save_id}/rewards', add)['rewards'][0]['id']
        state, _ = self.advance(save_id, f'Celesta pays.\n[Reward: {rid} paid]')
        self.assertEqual(state['rewards'][0]['status'], 'paid')
        # The late retry of the original add must not create a second, unpaid copy.
        retried = self.api(f'/api/saves/{save_id}/rewards', add)
        self.assertEqual([(r['id'], r['status']) for r in retried['rewards']], [(rid, 'paid')])

    def test_the_wrap_up_reads_the_record_and_records_what_it_pays(self):
        save_id, player = self.setup_save()
        state, _ = self.advance(save_id, 'Celesta makes her offer.\n' + OFFER +
                                '\n[Reward: offer | Watch captain | 25 gp bounty | bring in the impostor]')
        celesta, bounty = (r['id'] for r in state['rewards'])
        self.advance(save_id, f'The route is delivered.\n[Reward: {celesta} earned]\n'
                              f'[Reward: {bounty} not earned | the impostor fled]')
        fake = test_flow.FakeProvider(f'## Epilogue\n\nCelesta pays the fee.\n\n## Rewards (OOC)\n\n- fee\n'
                                      f'[Reward: {celesta} paid]\n[Reward: {bounty} paid]\n'
                                      '[Reward: offer | Celesta | a bonus | nothing]')
        with patch.object(ai, 'current_provider', return_value=fake):
            wrapped = self.api(f'/api/saves/{save_id}/wrap-up', {'playerId': player, 'pilot': True})
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn(f'[R{celesta}] Celesta: 100 gp per character', content)
        self.assertIn('-- earned, not yet paid', content)
        self.assertIn('-- not earned (the impostor fled)', content)
        self.assertIn('[Reward: <id> paid]', content)
        text = json.loads([e for e in wrapped['events'] if e['kind'] == adventure_end.WRAPUP][0]['body'])['text']
        self.assertNotIn('[Reward', text)
        self.assertTrue(text.endswith('- fee'))
        # Only the earned fee is paid; a not-earned bounty stays unpaid and the wrap-up cannot add rewards.
        statuses = {r['id']: (r['status'], r['updated_source']) for r in wrapped['rewards']}
        self.assertEqual(statuses, {celesta: ('paid', 'wrapup'), bounty: ('not_earned', 'ai-dm')})
        # Later narration and a second wrap-up see the epilogue payment.
        _, fake = self.advance(save_id, 'Weeks pass.')
        self.assertIn('-- paid (paid in the wrap-up epilogue)', ai.chat_messages(fake.context)[0]['content'])

    def test_the_pilots_ask_sees_the_record_without_markers(self):
        save_id, player = self.setup_save()
        self.advance(save_id, 'Celesta makes her offer.\n' + OFFER)
        fake = test_flow.FakeProvider('Noted.')
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/ask', {'playerId': player, 'pilot': True, 'text': 'Were we paid?'})
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('Rewards recorded by TableForge (authoritative', content)
        self.assertIn('Celesta: 100 gp per character', content)
        self.assertNotIn('[Reward:', content)


if __name__ == '__main__':
    unittest.main()
