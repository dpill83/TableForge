"""Passive discovery through a real save and the public narration boundary."""
import json
import unittest
from unittest.mock import patch

import ai
import passive_discovery
import public_questions
import server
import test_flow


CUE = 'A copper thread runs under the door.'
TRAP_NOTICE = 'You notice a thin seam in the floor.'
TRAP_MECHANISM = 'Spring-loaded bone spikes'
FENCE = '\x60' * 3


class PassiveDiscoveryTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip

    def setup_save(self):
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                         'title': 'Passive discovery test', 'resources': {}}),
            'module.md': (
                '# Test\n\n### Area 1: Hall\n\nAn arch leads south.\n\n### Area 2: Passage\n\n'
                'The stone shines.\n\n**Trap:** ' + TRAP_MECHANISM + '.\n\n**Clue:** ' + CUE
            ),
            'run-data.json': json.dumps({
                'party': [{'name': 'Caravaggio', 'passivePerception': 20}, {'name': 'Shar', 'passivePerception': 13}],
                'rooms': [
                    {'roomNumber': 1, 'connectsTo': [2]},
                    {'roomNumber': 2, 'connectsTo': [1], 'boxedText': 'The stone shines.',
                     'trap': {'description': TRAP_MECHANISM, 'detection':
                              'DC 15 Wisdom (Perception) to notice a thin seam in the floor'},
                     'clues': [{'says': CUE, 'means': 'The door is rigged.', 'discovery': 'Passive Perception DC 20',
                                'deduction': 'The steward sabotaged the door.'}]},
                ],
            }),
            'scenes.json': json.dumps({'scenes': [{'roomNumber': 2, 'reveal1': {'prompt': 'A stone passage.'},
                                                  'reveal2': {'prompt': 'A secret trap close up.'}}]}),
        })
        state = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [
            {'name': 'Dan', 'character': 'Caravaggio'}, {'name': 'Shar player', 'character': 'Shar'}]})
        save_id = state['save']['id']
        with server.db() as conn:
            conn.execute("UPDATE saves SET opening_stage='exploration',location=1 WHERE id=?", (save_id,))
        return f'/api/saves/{save_id}', [player['id'] for player in state['players']]

    def advance(self, path, text, *entrants):
        reply = (text + '\n\nWhat do you do?\n\n[[tableforge-room-observers: '
                 + json.dumps(entrants) + ']]\n[Location: Area 2]')
        fake = test_flow.FakeProvider(reply)
        before = self.api(path)
        for player in before['players']:
            self.api(path + '/ready', {'playerId': player['id'], 'ready': True})
        with patch.object(ai, 'current_provider', return_value=fake):
            state = self.api(path + '/advance', {'beat': before['save']['beat']})
        return state, fake.context

    def test_shared_score_applies_to_participating_character(self):
        path, (cara, shar) = self.setup_save()
        route = path + '/players/' + shar + '/ddb'
        raw = {'data': {'id': 7, 'name': 'Different sheet name', 'race': {'fullName': 'Human'},
                        'classes': [{'level': 4, 'definition': {'name': 'Rogue'}}], 'inventory': []},
               'sheetSnapshot': {'passivePerception': 21}}
        saved = self.api(route, dict(playerId=shar, op='save', export=raw))
        self.api(route, dict(playerId=shar, op='share', sharedStats=True, revision=saved['revision']))
        self.api(path + '/messages', {'playerId': shar, 'text': 'I walk south through the arch.'})
        state, context = self.advance(path, 'Shar enters the stone passage.', shar, cara)
        self.assertEqual(context['passiveEntry']['roster'], {shar: {'character': 'Shar', 'score': 21}})
        self.assertIn(TRAP_NOTICE, state['messages'][-1]['body'])

    def test_only_an_eligible_entrant_releases_notices_and_records_the_comparison(self):
        path, (cara, shar) = self.setup_save()
        self.api(path + '/messages', {'playerId': shar, 'text': 'I walk south through the arch.'})
        state, context = self.advance(path, 'Shar enters the stone passage.', shar, cara)
        system = ai.chat_messages(context)[0]['content']
        self.assertIn('The stone shines.', system)
        for hidden in (CUE, TRAP_MECHANISM, 'A secret trap close up.', 'a thin seam in the floor'):
            self.assertNotIn(hidden, system)
        self.assertNotIn(cara, context['passiveEntry']['roster'])
        self.assertNotIn(TRAP_NOTICE, state['messages'][-1]['body'])
        self.assertFalse(passive_discovery.published(state['events']))

        self.api(path + '/messages', {'playerId': cara, 'text': 'I follow Shar through the arch.'})
        state, _ = self.advance(path, 'Caravaggio joins Shar in the stone passage.', cara)
        message = state['messages'][-1]
        self.assertLess(message['body'].index(TRAP_NOTICE), message['body'].index('What do you do?'))
        self.assertIn(CUE, message['body'])
        self.assertNotIn('DC 15', message['body'])
        self.assertNotIn('tableforge-room-observers', message['body'])

        saved = self.api(path)
        discovered = passive_discovery.published(saved['events'])
        self.assertEqual(discovered['2:trap']['score'], 20)
        self.assertEqual(discovered['2:trap']['dc'], 15)
        self.assertEqual(discovered['2:trap']['messageId'], message['id'])
        self.assertEqual(discovered['2:clue:0']['dc'], 20)
        ooc = public_questions.context(saved, 'Why did Caravaggio spot the seam?', character='Shar')
        ooc_prompt = ai.public_question_messages(ooc)[0]['content']
        self.assertIn('"score": 20', ooc_prompt)
        self.assertIn('"dc": 15', ooc_prompt)
        self.assertNotIn(TRAP_MECHANISM, ooc_prompt)
        self.assertNotIn('The steward sabotaged the door.', ooc_prompt)

        self.api(path + '/messages', {'playerId': cara, 'text': 'I step back to the arch, then return.'})
        state, _ = self.advance(path, 'Caravaggio returns to the passage.', cara)
        self.assertNotIn(TRAP_NOTICE, state['messages'][-1]['body'])
        self.assertEqual(sum(e['kind'] == passive_discovery.EVENT for e in state['events']), 1)

    def test_verbatim_hidden_choice_is_rejected_before_publication(self):
        path, (_, shar) = self.setup_save()
        self.api(path + '/messages', {'playerId': shar, 'text': 'I enter the passage.'})
        choices = {'groups': [{'playerId': None, 'options': [CUE]}]}
        reply = f'Shar enters.\n\n{FENCE}tableforge-choices\n{json.dumps(choices)}\n{FENCE}\n[Location: Area 2]'
        with patch.object(ai, 'current_provider', return_value=test_flow.FakeProvider(reply)):
            failure = self.api_error(path + '/advance', {'override': True, 'playerId': shar})
        self.assertIn('hidden observation', failure['error'])
        state = self.api(path)
        self.assertEqual(state['save']['location'], 1)
        self.assertFalse(any(message['kind'] == 'ai' for message in state['messages']))
        self.assertFalse(passive_discovery.published(state['events']))

    def test_conditional_detection_stays_with_ordinary_adjudication(self):
        for detection in ('DC 15 Intelligence (Investigation) to notice the seam',
                          'DC 15 Wisdom (Perception) to notice the seam only in daylight',
                          'DC 15 Wisdom (Perception) or DC 14 Investigation',
                          'DC 15 Wisdom (Perception); an NPC may warn the party'):
            with self.subTest(detection=detection):
                self.assertFalse(passive_discovery.read({1: {'trap': {'detection': detection}}}))
