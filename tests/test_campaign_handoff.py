import json
import unittest

import adventure_end
import ai
import campaign_handoff


def silver():
    wrap = '## Epilogue\nCity side of the uphill drain.\n## Loose threads\n- Where does it lead?\n## The adventure in brief\nReturned.'
    return {
        'cartridge': {'title': 'Silver in the Drain'},
        'events': [
            {'kind': adventure_end.WRAPUP, 'body': '{"text":"obsolete"}', 'created_at': '2026-12-11'},
            {'kind': adventure_end.GOAL_MET, 'body': '{}', 'created_at': '2026-12-12'},
            {'kind': adventure_end.WRAPUP, 'body': json.dumps({'text': wrap}), 'created_at': '2026-12-13'},
        ],
        'pilot': [{'body': 'private'}],
        'facts': [{'category': 'clue', 'body': "Helga's field-sheet observation", 'status': 'open'},
                  {'category': 'promise', 'body': 'Return the sheet', 'status': 'resolved'}],
        'adventureRecords': {'entries': [
            {'category': 'npc', 'fields': {'title': 'Helga', 'details': 'Friendly'}},
            {'category': 'encounter', 'fields': {'title': 'Guard', 'outcome': 'Escaped'}},
            {'category': 'loot', 'fields': {'title': 'Jar of silver grit', 'status': 'received'}},
            {'category': 'loot', 'fields': {'title': 'Ring', 'status': 'declined'}}]},
        'lootJournal': [{'status': 'Gone', 'details': [{'text': 'Gave away the key'}]}],
        'rewards': [{'id': 1, 'giver': 'Clerk', 'reward': '20 gp', 'status': 'earned', 'condition': ''}],
    }


def example():
    return campaign_handoff.draft(silver(), {
        'openThread': {'summary': 'Uphill drain', 'seedForNext': 'Trace the channel'},
        'hook': {'dmSecrets': 'unplayed'}})


class CampaignHandoffTest(unittest.TestCase):
    def test_public_records_and_unresolved_leads(self):
        draft = example()
        encoded = json.dumps(draft)
        for absent in ('obsolete', 'private', 'unplayed'):
            self.assertNotIn(absent, encoded)
        for present in ('main goal: met', 'Escaped', 'Friendly', 'earned, not yet paid',
                        'Gave away the key', 'field-sheet', 'promise (resolved)'):
            self.assertIn(present, encoded)
        entries = [c['entry'] for c in draft['changes']]
        self.assertEqual([e['what'] for e in entries if 'what' in e], ['Jar of silver grit'])
        self.assertEqual([e['summary'] for e in entries if 'summary' in e],
                         ['Uphill drain', 'Where does it lead?'])
        self.assertNotIn('Where does it lead?', draft['log']['summary'])
        self.assertEqual(draft['log']['endedAt'], '')

    def test_unknown_outcomes_and_old_wrapups(self):
        state = silver()
        state['events'] = state['events'][:1]
        draft = campaign_handoff.draft(state, {})
        self.assertIn('main goal: unconfirmed', json.dumps(draft))
        self.assertEqual(draft['log']['summary'], 'obsolete')

    def test_consolidation_uses_public_evidence_and_preserves_metadata(self):
        context = campaign_handoff.consolidation_context(silver(), {
            'openThread': {'summary': 'Uphill drain', 'seedForNext': 'Trace the channel', 'secret': 'unplayed'}})
        messages = ai.chat_messages(context)
        self.assertEqual(ai.request_type(context), campaign_handoff.PURPOSE)
        self.assertIn('final outcomes', messages[0]['content'])
        self.assertIn('Trace the channel', messages[1]['content'])
        for absent in ('obsolete', 'private', 'unplayed'):
            self.assertNotIn(absent, messages[1]['content'])
        result = campaign_handoff.consolidate(json.dumps({
            'log': {'summary': 'The party returned with 20 gp still owed.', 'endedAt': 'City', 'whoDidWhat': ''},
            'changes': [{'op': 'add', 'section': 'recurringNPCs', 'entry': {'name': 'Helga', 'notes': 'Friendly'}}]
        }), context['source'])
        self.assertEqual(result['campaignStatePatch'], 1)
        self.assertEqual(result['adventure'], 'Silver in the Drain')
        self.assertEqual(result['log']['date'], '2026-12-13')
        self.assertEqual(result['log']['endedAt'], 'City')
        self.assertEqual(len(result['changes']), 2)
        self.assertIn('main goal: met', result['changes'][0]['entry']['fact'])

    def test_consolidation_rejects_invalid_patch(self):
        source = example()
        log = {'summary': 'Returned.', 'endedAt': '', 'whoDidWhat': ''}
        for output in ('not JSON', json.dumps({'log': log, 'changes': [{'op': 'delete', 'section': 'worldFacts',
                      'entry': {'fact': 'Remove history'}}]}), json.dumps({'log': log, 'changes': [None]})):
            with self.subTest(output=output), self.assertRaises(ValueError):
                campaign_handoff.consolidate(output, source)
