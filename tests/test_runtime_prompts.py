"""Exercise pinned Stage 3 instructions and explicit save upgrades without paid AI calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ai
import module_context
import narration_pacing
import runtime_prompts
import server
import test_flow
from test_module_context import MODULE, ROOMS


def cartridge_prompt():
    return runtime_prompts.cartridge_snapshot({test_flow.STAGE3_NAME: test_flow.STAGE3_TEXT.encode()},
                                              {runtime_prompts.RESOURCE: test_flow.STAGE3_NAME})


class PromptAssetsTest(unittest.TestCase):
    def test_cartridge_source_is_complete_and_adapter_has_precedence(self):
        prompt = cartridge_prompt()
        source = test_flow.STAGE3_TEXT
        self.assertTrue(prompt['instructions'].endswith(source))
        self.assertEqual(prompt['sourceSha256'], runtime_prompts.digest(source))
        self.assertLess(prompt['instructions'].index('These integration instructions take precedence'),
                        prompt['instructions'].index('# Stage 3'))
        self.assertEqual(runtime_prompts.decode(json.dumps(prompt)), prompt)

    def test_missing_empty_changed_and_invalid_utf8_assets_fail_clearly(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(runtime_prompts, 'PROMPT_DIR', Path(directory)):
            path = Path(directory) / f'tableforge-integration-v{runtime_prompts.INTEGRATION_VERSION}.md'
            for data in (None, b'', b'changed', b'\xff'):
                if data is not None:
                    path.write_bytes(data)
                with self.subTest(data=data), self.assertRaisesRegex(ValueError, 'Required AI-DM prompt'):
                    cartridge_prompt()

    def test_structured_data_keeps_opening_and_retrieved_numbers_with_room_focus(self):
        data = {'promptVersion': '1.1.5', 'party': [{'name': 'George', 'ac': 18}],
                'hook': {'playerBriefing': 'Find the ledger.'}, 'rooms': ROOMS,
                'statBlocks': [{'name': 'Muxus, the Spared', 'ac': 17}, {'name': 'Star Beast', 'ac': 22}]}
        adventure = module_context.Adventure(MODULE, data)
        _, focus = adventure.assemble(5, [('action', 'I read the prompt book.')])
        supplied = adventure.structured_context(focus)
        self.assertEqual(supplied['party'], data['party'])
        self.assertEqual(supplied['hook'], data['hook'])
        self.assertIn(8, [r['roomNumber'] for r in supplied['rooms']])
        self.assertNotIn(9, [r['roomNumber'] for r in supplied['rooms']])
        self.assertEqual(supplied['statBlocks'], [{'name': 'Muxus, the Spared', 'ac': 17}])


class PromptFlowTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    ready_save = test_flow.FlowTest.ready_save
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    override = test_flow.FlowTest.override

    def new_save(self):
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1, 'title': 'Test', 'resources': {}}),
            'module.md': '# Adventure\nThe hook begins in the market.',
            'run-data.json': json.dumps({'promptVersion': '1.1.5', 'party': [{'name': 'George', 'ac': 18}],
                                         'hook': {'playerBriefing': 'Find the ledger.'}})})
        return self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [{'name': 'Dan', 'character': 'George'}]})

    def make_legacy(self, save_id):
        with server.db() as conn:
            prompt = runtime_prompts.legacy_snapshot()
            conn.execute('UPDATE saves SET narration_prompt_id=? WHERE id=?', (runtime_prompts.store(conn, prompt), save_id))
        return prompt

    def test_action_lead_in_retells_this_beats_actions_until_the_table_turns_it_off(self):
        state = self.new_save()
        save_id, player = state['save']['id'], state['players'][0]['id']
        lead_in = narration_pacing.ACTION_LEAD_IN_INSTRUCTIONS
        self.assertEqual(state['save']['action_lead_in'], 1)
        self.assertNotIn(lead_in, self.api(f'/api/saves/{save_id}/context')['messages'][0]['content'])
        fake = test_flow.FakeProvider('Two silent figures guard the grate.')
        self.api(f'/api/saves/{save_id}/ready', {'playerId': player, 'ready': True})
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        # Ready alone declares nothing, so there is nothing to retell.
        self.assertNotIn(lead_in, self.api(f'/api/saves/{save_id}/context')['messages'][0]['content'])
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'I wave at the figures.'})
        self.assertIn(lead_in, self.api(f'/api/saves/{save_id}/context')['messages'][0]['content'])
        self.assertIn('on or off', self.api_error(f'/api/saves/{save_id}/action-lead-in', {'playerId': player, 'enabled': 'no'})['error'])
        state = self.api(f'/api/saves/{save_id}/action-lead-in', {'playerId': player, 'enabled': False})
        self.assertEqual(state['save']['action_lead_in'], 0)
        toggled = [e for e in state['events'] if e['kind'] == 'action_lead_in']
        self.assertEqual((toggled[-1]['player_id'], json.loads(toggled[-1]['body'])), (player, {'enabled': False}))
        self.assertNotIn(lead_in, self.api(f'/api/saves/{save_id}/context')['messages'][0]['content'])

    def test_first_narration_then_advance_and_resume_keep_the_saved_instructions(self):
        state = self.new_save()
        save_id, player = state['save']['id'], state['players'][0]['id']
        preview = self.api(f'/api/saves/{save_id}/context')
        prompt = cartridge_prompt()
        self.assertTrue(preview['messages'][0]['content'].startswith(prompt['instructions']))
        self.assertIn('Find the ledger.', preview['messages'][0]['content'])
        self.assertIn('"ac": 18', preview['messages'][0]['content'])
        self.assertIn('first AI-DM narration', preview['messages'][-1]['content'])
        opening = preview['messages'][-1]['content']
        self.assertIn('already running in TableForge; do not ask whether TableForge is being used', opening)
        self.assertIn('Use the saved character assignments and skip relay setup and party-sheet confirmation', opening)
        self.assertIn('Present only the first playable opening beat', opening)
        self.assertIn('The hook, acceptance, travel, and arrival happen across later beats', opening)
        self.assertIn(narration_pacing.INSTRUCTIONS, preview['messages'][0]['content'])
        self.assertIn(narration_pacing.PUBLIC_CHECK_INSTRUCTIONS, preview['messages'][0]['content'])
        self.assertEqual(preview['report']['narrationPrompt']['version'], '2.1.1')
        self.assertIsNone(preview['promptUpdate'])
        fake = test_flow.FakeProvider('Where is George this morning?')
        self.api(f'/api/saves/{save_id}/ready', {'playerId': player, 'ready': True})
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertEqual(preview['messages'], ai.chat_messages(fake.context))
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'At the market.', 'autoReady': True})
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 2})
        self.assertFalse(fake.context['opening'])
        self.assertNotIn('This session is already running in TableForge', ai.chat_messages(fake.context)[-1]['content'])
        self.assertEqual(fake.context['narrationPrompt'], prompt)
        self.api(f'/api/saves/{save_id}/end-session', {'playerId': player, 'note': 'At the market.'})
        self.api(f'/api/saves/{save_id}/start-session', {'playerId': player})
        with patch.object(runtime_prompts, 'PROMPT_DIR', self.path / 'absent'):
            server.initialize()
            resumed = self.api(f'/api/saves/{save_id}/context')
        self.assertTrue(resumed['messages'][0]['content'].startswith(prompt['instructions']))
        self.assertIn('Do not restart the session opening', resumed['messages'][0]['content'])
        self.assertNotIn('first AI-DM narration', resumed['messages'][-1]['content'])
        self.assertIn('could not be loaded', resumed['promptUpdateError'])

    def test_first_request_honors_existing_player_contributions(self):
        save_id = self.ready_save()
        context = ai.build_context(self.api(f'/api/saves/{save_id}'), self.path)
        self.assertTrue(context['opening'])
        messages = ai.chat_messages(context)
        self.assertIn('George: I look ahead.', [m['content'] for m in messages])
        self.assertIn('first AI-DM narration', messages[-1]['content'])

    def test_character_knowledge_questions_have_public_roll_guidance(self):
        save_id = self.ready_save()
        state = self.api(f'/api/saves/{save_id}')
        player = state['players'][0]['id']
        question = 'What is this yellow dust? Is it toxic?'
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': question})
        context = self.api(f'/api/saves/{save_id}/context')
        prompt = context['messages'][0]['content']
        self.assertIn(f'George: {question}', [item['content'] for item in context['messages']])
        self.assertIn('An NPC saying "I don\'t know" does not settle', prompt)
        self.assertIn('proactively ask THAT player', prompt)
        self.assertIn('SHARED table narration', prompt)
        self.assertIn('do not roll for the player', prompt)
        self.assertIn('Other players\' independent actions', prompt)
        self.assertGreater(prompt.index('TableForge public discovery and ability-check contract'),
                           prompt.index('TableForge organic roleplay contract'))
        private = ai.chat_messages(ai.build_context(self.api(f'/api/saves/{save_id}'),
                                                    self.path, purpose='ask'))
        self.assertNotIn('TableForge public discovery and ability-check contract',
                         private[0]['content'])

    def test_newer_cartridge_prompt_is_used_without_a_tableforge_release(self):
        source = test_flow.STAGE3_TEXT.replace('2.1.1', '9.4.0') + '\nNew adventure-specific runtime guidance.\n'
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1, 'title': 'Future',
                                        'resources': {'stage3Prompt': 'instructions/run.md'}}),
            'module.md': '# Future adventure', 'run-data.json': '{}', 'instructions/run.md': source,
        }, include_prompt=False)
        self.assertEqual(cartridge['missing'], [])
        state = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [{'name': 'Dan', 'character': 'George'}]})
        preview = self.api(f'/api/saves/{state["save"]["id"]}/context')
        self.assertEqual(preview['report']['narrationPrompt']['version'], '9.4.0')
        self.assertIn('New adventure-specific runtime guidance.', preview['messages'][0]['content'])
        self.assertEqual(state['cartridge']['resources'][runtime_prompts.RESOURCE], 'instructions/run.md')

    def test_missing_invalid_and_ambiguous_cartridge_prompts_block_new_saves(self):
        base = {'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                            'title': 'Test', 'resources': {}}),
                'module.md': '# Test', 'run-data.json': '{}'}
        for extra in ({}, {runtime_prompts.RESOURCE: b'\xff'}, {runtime_prompts.RESOURCE: ''},
                      {runtime_prompts.RESOURCE: '# Prompt moved\nUse the latest file.'},
                      {'stage3-run-prompt-v2.1.1.md': test_flow.STAGE3_TEXT,
                       'stage3-run-prompt-v9.4.0.md': test_flow.STAGE3_TEXT.replace('2.1.1', '9.4.0')}):
            with self.subTest(extra=list(extra)):
                cartridge = self.cartridge_zip({**base, **extra}, include_prompt=False)
                self.assertTrue(runtime_prompts.RESOURCE in cartridge['missing'] or
                                runtime_prompts.RESOURCE in cartridge['invalid'])
                self.assertIn('error', self.api_error('/api/saves', {'cartridgeId': cartridge['id'],
                    'players': [{'name': 'Dan', 'character': 'George'}]}))
        self.assertEqual(self.api('/api/saves')['saves'], [])

    def test_manifest_and_manual_binding_disambiguate_prompt_versions(self):
        cartridge = self.cartridge_zip({
            'folder/manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                'title': 'Test', 'resources': {'stage3Prompt': 'stage3-run-prompt-v2.1.1.md'}}),
            'module.md': '# Test', 'run-data.json': '{}',
            'folder/stage3-run-prompt-v2.1.1.md': test_flow.STAGE3_TEXT,
            'folder/stage3-run-prompt-v9.4.0.md': test_flow.STAGE3_TEXT.replace('2.1.1', '9.4.0'),
        }, include_prompt=False)
        self.assertEqual(cartridge['resources'][runtime_prompts.RESOURCE], 'folder/stage3-run-prompt-v2.1.1.md')
        bindings = {**cartridge['resources'], runtime_prompts.RESOURCE: 'folder/stage3-run-prompt-v9.4.0.md'}
        checked = self.api(f'/api/cartridges/{cartridge["id"]}/validate', {'resources': bindings})
        self.assertEqual(checked['invalid'], {})
        state = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'resources': bindings,
            'players': [{'name': 'Dan', 'character': 'George'}]})
        self.assertEqual(self.api(f'/api/saves/{state["save"]["id"]}/context')['report']['narrationPrompt']['version'], '9.4.0')

    def test_old_cartridge_without_prompt_can_resume_its_saved_instructions(self):
        save_id = self.ready_save()
        self.make_legacy(save_id)
        old = self.cartridge_zip({'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                  'title': 'Old', 'resources': {}}), 'module.md': '# Old', 'run-data.json': '{}'},
                                 include_prompt=False)
        with server.db() as conn:
            conn.execute('UPDATE saves SET cartridge_id=?,resource_bindings=? WHERE id=?',
                         (old['id'], json.dumps({k: v for k, v in old['resources'].items() if k != runtime_prompts.RESOURCE}), save_id))
        server.initialize()
        preview = self.api(f'/api/saves/{save_id}/context')
        self.assertEqual(preview['report']['narrationPrompt']['version'], 'legacy-1')
        self.assertIn('Re-export', preview['promptUpdateError'])
        self.assertIsNone(preview['promptUpdate'])
        self.assertEqual(self.api(f'/api/saves/{save_id}/advance', {'beat': 1})['save']['beat'], 2)
        self.assertNotIn(runtime_prompts.RESOURCE, self.api(f'/api/saves/{save_id}')['cartridge']['resources'])

    def test_missing_bundle_prevents_new_save_without_partial_writes(self):
        state = self.new_save()
        with patch.object(runtime_prompts, 'PROMPT_DIR', self.path / 'absent'):
            error = self.api_error('/api/saves', {'cartridgeId': state['cartridge']['id'],
                'players': [{'name': 'Dan', 'character': 'George'}]})
        self.assertIn('Required AI-DM prompt', error['error'])
        self.assertEqual(len(self.api('/api/saves')['saves']), 1)

    def test_saved_prompt_survives_changed_cartridge_candidate_and_backup_restore(self):
        save_id = self.ready_save()
        original = self.api(f'/api/saves/{save_id}/context')['messages']
        changed = runtime_prompts.make_snapshot('stage3', 'future', '2', 'Future instructions')
        backup = self.api('/api/backups', {})
        with patch.object(runtime_prompts, 'cartridge_snapshot', return_value=changed):
            server.initialize()
            preview = self.api(f'/api/saves/{save_id}/context')
            self.assertEqual(preview['messages'], original)
            self.assertEqual(preview['promptUpdate'], changed)
            self.api(f'/api/backups/{backup["name"]}/restore', {})
            self.assertEqual(self.api(f'/api/saves/{save_id}/context')['messages'], original)

    def test_damaged_saved_prompt_blocks_generation_without_ready_or_history_changes(self):
        save_id = self.ready_save()
        before = self.api(f'/api/saves/{save_id}')
        with server.db() as conn:
            prompt = runtime_prompts.for_save(conn, save_id)
            prompt['instructions'] = 'damaged'
            conn.execute('UPDATE narration_prompts SET snapshot=? WHERE sha256=?', (json.dumps(prompt), prompt['sha256']))
        with patch.object(ai, 'current_provider') as provider:
            error = self.api_error(f'/api/saves/{save_id}/advance', {'beat': 1})
            provider.assert_not_called()
        self.assertIn('missing or damaged', error['error'])
        after = self.api(f'/api/saves/{save_id}')
        self.assertEqual(after['save'], before['save'])
        self.assertEqual(after['players'], before['players'])
        self.assertEqual(after['messages'], before['messages'])
        self.assertEqual(server.GENERATING, {})

    def test_legacy_upgrade_is_explicit_guarded_attributed_and_preserves_play(self):
        save_id = self.ready_save()
        legacy = self.make_legacy(save_id)
        self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        before = self.api(f'/api/saves/{save_id}')
        player = before['players'][0]['id']
        preview = self.api(f'/api/saves/{save_id}/context')
        self.assertTrue(preview['messages'][0]['content'].startswith(legacy['instructions']))
        self.assertNotIn('# Stage 3', preview['messages'][0]['content'])
        target = preview['promptUpdate']
        payload = {'playerId': player, 'pilot': True, 'confirm': True,
                   'fromSha256': legacy['sha256'], 'toSha256': target['sha256']}
        route = f'/api/saves/{save_id}/narration-prompt'
        for change in ({'pilot': False}, {'confirm': False}, {'playerId': 'absent'},
                       {'fromSha256': 'stale'}, {'toSha256': 'stale'}):
            self.assertIn('error', self.api_error(route, {**payload, **change}))
        server.GENERATING[save_id] = 'advance'
        self.assertIn('already responding', self.api_error(route, payload)['error'])
        server.GENERATING.clear()
        with patch.object(runtime_prompts, 'PROMPT_DIR', self.path / 'absent'):
            self.assertIn('Required AI-DM prompt', self.api_error(route, payload)['error'])
        after = self.api(route, payload)
        self.assertEqual(after['messages'], before['messages'])
        self.assertEqual(after['players'], before['players'])
        self.assertEqual(after['save']['beat'], before['save']['beat'])
        [event] = [e for e in after['events'] if e['kind'] == 'prompt_upgrade']
        self.assertEqual(event['player_id'], player)
        self.assertEqual(json.loads(event['body'])['from']['sha256'], legacy['sha256'])
        with server.db() as conn:
            self.assertEqual(runtime_prompts.for_save(conn, save_id), target)
            self.assertEqual(runtime_prompts.decode(conn.execute('SELECT snapshot FROM narration_prompts WHERE sha256=?',
                             (legacy['sha256'],)).fetchone()[0]), legacy)
        upgraded = self.api(f'/api/saves/{save_id}/context')
        self.assertIsNone(upgraded['promptUpdate'])
        self.assertIn('Do not restart the session opening', upgraded['messages'][0]['content'])
        self.assertIn('changed', self.api_error(route, payload)['error'])

    def test_pilot_and_summary_do_not_receive_narration_contract(self):
        save_id = self.ready_save()
        state = self.api(f'/api/saves/{save_id}')
        fake = test_flow.FakeProvider('Use the encounter tactics.')
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': state['players'][0]['id'], 'text': 'What are its tactics?'})
        operational = ai.chat_messages(fake.context)
        self.assertTrue(operational[0]['content'].startswith(ai.ASK_PROMPT))
        self.assertNotIn('narrationPrompt', fake.context)
        self.assertNotIn('# Stage 3', json.dumps(operational))
        for i in range(4):
            state['messages'].append({'id': i + 100, 'kind': 'ai', 'name': 'AI-DM', 'body': 'A' * 15000})
        summary = ai.chat_messages(ai.build_summary_context(state))
        self.assertTrue(summary[0]['content'].startswith(ai.SUMMARY_PROMPT))
        self.assertNotIn('# Stage 3', json.dumps(summary))


if __name__ == '__main__':
    unittest.main()
