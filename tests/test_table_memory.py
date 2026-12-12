"""The AI-DM as the table's memory: clues survive condensing, and slipped memories get a reminder.

Regression case: Silver in the Drain. The party saw fresh black streaks in the east recess, then
later said they had found none anywhere, and nobody (the AI-DM included) reminded them.
"""
import sqlite3
import time
import unittest
import uuid
from unittest.mock import patch

import ai
import facts
import server
import test_flow

CLUE = 'Fresh black streaks on the brick in the east recess (Area 2), beside Helga\'s work slip.'


class ClueCategoryTest(unittest.TestCase):
    def test_the_summarizer_is_asked_for_clues_and_may_add_them(self):
        self.assertIn('clue (evidence the party found and exactly where', facts.INSTRUCTIONS)
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.execute('CREATE TABLE saves (id TEXT PRIMARY KEY)')
        conn.execute("INSERT INTO saves VALUES ('s')")
        facts.initialize(conn)
        applied = facts.apply_summary(conn, 's', {'add': [{'category': 'clue', 'text': CLUE}]}, 1, 't0')
        self.assertEqual(applied['add'], 1)
        listed = facts.visible(conn, 's')
        self.assertIn('Clues and where they were found:\n- ' + CLUE, facts.narration_text(listed))
        self.assertEqual(facts.public_text(listed), {'Clues and where they were found': [CLUE]})


class TableMemoryFlowTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    ready_save = test_flow.FlowTest.ready_save
    override = test_flow.FlowTest.override

    def save_with_clue(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.api(f'/api/saves/{save_id}/facts', {'playerId': player, 'pilot': True, 'mutationId': 'clue-1',
                                                 'action': 'add', 'category': 'clue', 'body': CLUE})
        state = self.api(f'/api/saves/{save_id}/facts', {
            'playerId': player, 'pilot': True, 'mutationId': 'old-1', 'action': 'add', 'category': 'clue',
            'body': 'A muddy boot print by the grate.'})
        old = next(f for f in state['facts'] if f['body'].startswith('A muddy'))
        self.api(f'/api/saves/{save_id}/facts', {'playerId': player, 'pilot': True, 'mutationId': 'old-2',
                                                 'action': 'resolve', 'id': old['id'], 'revision': old['revision']})
        return save_id, player

    def test_narration_is_told_to_remind_the_table_and_sees_the_clue(self):
        save_id, player = self.save_with_clue()
        self.api(f'/api/saves/{save_id}/messages',
                 {'playerId': player, 'text': "I haven't found any black streaks anywhere yet. Where did Faith get them?"})
        fake = test_flow.FakeProvider('Leopold shrugs.')
        with patch.object(server, 'schedule_summary'), patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn("you are the table's memory", content)
        self.assertIn('(Reminder:', content)
        self.assertIn('Do not correct an in-character lie told to an NPC', content)
        self.assertIn('Clues and where they were found:\n- ' + CLUE, content)

    def test_the_pilots_ask_is_not_given_the_reminder_rule(self):
        save_id, player = self.save_with_clue()
        fake = test_flow.FakeProvider('Noted.')
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/ask', {'playerId': player, 'pilot': True, 'text': 'What clues do we have?'})
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn(CLUE, content)
        self.assertNotIn("table's memory", content)

    def test_a_public_question_sees_open_facts_and_can_correct_a_slipped_memory(self):
        save_id, player = self.save_with_clue()
        fake = test_flow.FakeProvider('You saw them in the east recess.')
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/public-question',
                     {'playerId': player, 'text': 'Have we seen black streaks anywhere?', 'requestId': str(uuid.uuid4())})
            deadline = time.monotonic() + 5
            while fake.context is None and time.monotonic() < deadline:
                time.sleep(.02)
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('gently correct it', content)
        self.assertIn(CLUE, content)
        self.assertNotIn('muddy boot print', content)  # resolved facts stay out


if __name__ == '__main__':
    unittest.main()
