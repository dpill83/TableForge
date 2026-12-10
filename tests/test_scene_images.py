"""Image requests stay independent of narration, readiness, and cartridge secrets."""
import base64
import io
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from unittest.mock import patch

import ai
import metering
import scene_images
import server
from test_flow import FlowTest as _FlowTest


JPEG = b'\xff\xd8\xff\xe0test-image\xff\xd9'


class SceneImageFlowTest(unittest.TestCase):
    setUp = _FlowTest.setUp
    tearDown = _FlowTest.tearDown
    api = _FlowTest.api
    api_error = _FlowTest.api_error
    ready_save = _FlowTest.ready_save

    def prepare(self):
        save_id = self.ready_save('# The secret dragon is behind the wall.')
        state = self.api(f'/api/saves/{save_id}/advance', {})
        self.save_id = save_id
        self.player = state['players'][0]['id']
        self.image_path = f'/api/saves/{save_id}/images'
        self.payload = {'requestId': str(uuid.uuid4()), 'playerId': self.player, 'pilot': True,
                        'sourceMessageId': state['messages'][-1]['id'], 'direction': 'Warm torchlight.'}
        self.key = patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': 'test-key'})
        self.key.start()
        self.addCleanup(self.key.stop)
        narration = patch.object(ai, 'current_provider', return_value=ai.MockProvider())
        narration.start()
        self.addCleanup(narration.stop)
        return state

    def generate(self):
        with patch.object(scene_images, 'generate', return_value=scene_images.GeneratedImage(
                JPEG, scene_images.DEFAULT_MODEL, {'input_tokens': 100, 'output_tokens': 200})) as provider:
            result = self.api(self.image_path, self.payload)
        return result['images'][-1], provider

    def test_generate_share_reload_and_context_isolation(self):
        before = self.prepare()
        image, provider = self.generate()
        prompt = provider.call_args.args[0]
        self.assertIn(before['messages'][-1]['body'], prompt)
        self.assertIn('Warm torchlight', prompt)
        self.assertNotIn('secret dragon', prompt)
        pending = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(pending['messages'], before['messages'])
        self.assertEqual(pending['images'], [])
        self.assertEqual(pending['save']['beat'], before['save']['beat'])
        self.assertEqual(pending['players'], before['players'])
        self.assertEqual(pending['imageUsage']['save']['generated'], 1)
        self.assertAlmostEqual(pending['imageUsage']['save']['estimatedCostUsd'], .0065)
        self.assertEqual(pending['usage'], before['usage'])
        self.assertEqual(self.api(self.image_path+'?playerId='+self.player)['images'][0]['status'], 'draft')
        self.api_error(self.image_path+'/'+image['id'])  # Drafts are not on the public media route.
        with urllib.request.urlopen(self.base+self.image_path+'/'+image['id']+'?playerId='+self.player) as response:
            self.assertEqual(response.read(), JPEG)
        share = self.image_path+'/'+image['id']+'/share'
        self.api(share, self.payload)
        self.api(share, self.payload)  # Retrying a lost acknowledgement does not duplicate history.
        restored = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(len(restored['messages']), len(before['messages'])+1)
        self.assertEqual(restored['messages'][-1]['kind'], 'image')
        self.assertEqual(restored['images'][0]['source_message_id'], self.payload['sourceMessageId'])
        self.assertEqual(restored['players'], before['players'])
        self.assertEqual(restored['save']['beat'], before['save']['beat'])
        with urllib.request.urlopen(self.base+self.image_path+'/'+image['id']) as response:
            self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
            self.assertEqual(response.read(), JPEG)
        context = ai.build_context(restored, self.path)
        self.assertFalse(any(m['kind']=='image' for m in context['messages']))
        self.assertNotIn('Scene illustration', json.dumps(ai.chat_messages(context)))
        self.assertFalse(any(m['kind']=='image' for m in ai.summary_range(restored['messages'])))
        self.assertEqual(self.api('/api/usage')['imageUsage']['generated'], 1)

    def test_discard_retains_usage_but_never_posts(self):
        before = self.prepare()
        image, _ = self.generate()
        self.api(self.image_path+'/'+image['id']+'/discard', self.payload)
        self.api(self.image_path+'/'+image['id']+'/discard', self.payload)
        state = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(state['messages'], before['messages'])
        self.assertEqual(state['imageUsage']['save']['generated'], 1)
        self.assertEqual(self.api(self.image_path+'?playerId='+self.player)['images'], [])
        self.api_error(self.image_path+'/'+image['id']+'/share', self.payload)
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.base+self.image_path+'/'+image['id']+'?playerId='+self.player)

    def test_duplicate_generation_request_is_not_billed_again(self):
        self.prepare()
        with patch.object(scene_images, 'generate', return_value=scene_images.GeneratedImage(JPEG, scene_images.DEFAULT_MODEL, {})) as provider:
            self.api(self.image_path, self.payload)
            self.api(self.image_path, self.payload)
            self.assertEqual(provider.call_count, 1)

    def test_failure_keeps_state_and_requires_explicit_new_request(self):
        before = self.prepare()
        with patch.object(scene_images, 'generate', side_effect=ValueError('Image rate limit')) as provider:
            error = self.api_error(self.image_path, self.payload)
            self.assertIn('rate limit', error['error'])
            self.assertEqual(self.api(self.image_path, self.payload)['images'][0]['status'], 'failed')
            self.assertEqual(provider.call_count, 1)
        state = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(state['players'], before['players'])
        self.assertEqual(state['messages'], before['messages'])
        self.assertEqual(state['save']['beat'], before['save']['beat'])
        self.assertIsNone(state['imageUsage']['save']['estimatedCostUsd'])
        self.payload['requestId'] = str(uuid.uuid4())
        image, _ = self.generate()
        self.assertEqual(image['status'], 'draft')
        state = self.api(f'/api/saves/{self.save_id}')
        for usage in (state['imageUsage']['save'], state['imageUsage']['session'],
                      self.api('/api/usage')['imageUsage']):
            self.assertAlmostEqual(usage['knownEstimatedCostUsd'], .0065)
            self.assertIsNone(usage['estimatedCostUsd'])
            self.assertEqual(usage['unpricedRequests'], 1)

    def test_in_flight_request_does_not_block_play_and_keeps_source(self):
        before = self.prepare()
        started, release = threading.Event(), threading.Event()
        results = []
        def slow(prompt, model):
            started.set()
            if not release.wait(5):
                raise ValueError('test gate timed out')
            return scene_images.GeneratedImage(JPEG, model, {})
        with patch.object(scene_images, 'generate', side_effect=slow):
            thread = threading.Thread(target=lambda: results.append(self.api(self.image_path, self.payload)))
            thread.start()
            try:
                self.assertTrue(started.wait(3))
                duplicate = dict(self.payload, requestId=str(uuid.uuid4()))
                self.assertIn('already generating', self.api_error(self.image_path, duplicate)['error'])
                self.api(f'/api/saves/{self.save_id}/messages', {'playerId': self.player, 'text': 'I step inside.'})
                moved = self.api(f'/api/saves/{self.save_id}/advance', {'override': True, 'playerId': self.player})
                self.assertEqual(moved['save']['beat'], before['save']['beat']+1)
                self.assertEqual(moved['activity']['aiDm'], None)
            finally:
                release.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        image = results[0]['images'][0]
        self.assertEqual(image['source_message_id'], self.payload['sourceMessageId'])
        self.api(self.image_path+'/'+image['id']+'/share', self.payload)
        state = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(state['save']['beat'], moved['save']['beat'])
        self.assertEqual(state['players'], moved['players'])

    def test_validates_pilot_source_player_and_key_before_provider(self):
        self.prepare()
        with patch.object(scene_images, 'generate') as provider:
            for changes in ({'pilot': False}, {'sourceMessageId': -1}, {'playerId': 'missing'},
                            {'requestId': '../bad'}, {'direction': 'x'*2001}):
                self.api_error(self.image_path, dict(self.payload, **changes))
            with patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': ''}):
                self.assertIn('API_KEY', self.api_error(self.image_path, self.payload)['error'])
            provider.assert_not_called()

    def test_portrait_selection_and_default_viewpoint(self):
        before = self.prepare()
        image, provider = self.generate()
        self.assertIn('First-person point of view', provider.call_args.args[0])
        self.assertNotIn('George', provider.call_args.args[0])
        self.assertEqual(len(provider.call_args.args), 2)
        self.payload['requestId'] = str(uuid.uuid4())
        self.payload['characterIds'] = [self.player]
        with patch.object(scene_images, 'generate') as unused:
            self.assertIn('portrait', self.api_error(self.image_path, self.payload)['error'])
            unused.assert_not_called()
        with server.db() as conn:
            conn.execute("INSERT INTO player_portraits VALUES (?,?,'image/jpeg',?,'today')",
                         (self.player, self.save_id, JPEG))
        image, provider = self.generate()
        prompt, model, references = provider.call_args.args
        self.assertIn('Show only these player characters: ["George"]', prompt)
        self.assertEqual(references, [{'label': 'George', 'mime': 'image/jpeg', 'data': JPEG}])
        self.assertNotIn('secret dragon', prompt)
        with server.db() as conn:
            saved = conn.execute('SELECT prompt FROM scene_images WHERE id=?', (image['id'],)).fetchone()['prompt']
        self.assertEqual(saved, prompt)
        restored = self.api(f'/api/saves/{self.save_id}')
        self.assertEqual(restored['messages'], before['messages'])
        self.assertEqual(restored['save']['beat'], before['save']['beat'])

    def test_npc_artwork_is_pilot_only_and_explicitly_selected(self):
        self.prepare()
        path = f'/api/saves/{self.save_id}/image-references'
        query = '?playerId=' + self.player
        files = {'npc/guide.jpg': JPEG, 'npc/secret-villain.jpg': JPEG[:-2]+b'secret'+JPEG[-2:],
                 'module.md': b'Secret story', 'invalid.png': b'not an image'}
        with patch.object(server, 'stored_cartridge_files', return_value=files):
            self.assertIn('Pilot', self.api_error(path+query)['error'])
            assets = self.api(path+query+'&pilot=true')['assets']
            self.assertEqual(len(assets), 2)
            asset = next(asset for asset in assets if asset['path'] == 'npc/guide.jpg')
            self.assertEqual(asset['name'], 'Guide')
            with urllib.request.urlopen(self.base+asset['url']) as response:
                self.assertEqual(response.read(), JPEG)
            self.assertIn('Pilot', self.api_error(asset['url'].replace('&pilot=true', ''))['error'])
            self.payload['npcReferences'] = [{'assetId': asset['id'], 'name': 'Our guide'}]
            image, provider = self.generate()
            prompt, model, references = provider.call_args.args
            self.assertEqual(references, [{'label': 'Our guide', 'mime': 'image/jpeg', 'data': JPEG}])
            self.assertNotIn('secret-villain', prompt)
            self.assertNotIn('Secret story', prompt)
            self.assertIn('First-person point of view', prompt)
            # Choosing an illustration reference does not reveal cartridge assets/maps.
            with server.db() as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM revealed_assets').fetchone()[0], 0)

    def test_authored_scene_for_the_current_area_is_the_base(self):
        self.prepare()
        scenes = {'scenes': [{'roomNumber': 1,
                              'reveal1': {'prompt': 'Brick vault, locked oak grate north, two silvered figures.', 'safe': True},
                              'reveal2': {'prompt': 'The figures draw swords.', 'trigger': 'Someone tries the grate.'}},
                             {'roomNumber': 2, 'reveal1': {'prompt': 'Another room entirely.'}}]}
        with server.db() as conn:
            bindings = json.loads(conn.execute('SELECT c.resources FROM saves s JOIN cartridges c ON c.id=s.cartridge_id '
                                               'WHERE s.id=?', (self.save_id,)).fetchone()[0])
            conn.execute('UPDATE saves SET location=1, resource_bindings=? WHERE id=?',
                         (json.dumps({**bindings, 'scenes.json': 'scenes.json'}), self.save_id))
        files = {'scenes.json': json.dumps(scenes).encode()}
        path = f'/api/saves/{self.save_id}/image-references?playerId={self.player}&pilot=true'
        with patch.object(server, 'stored_cartridge_files', return_value=files):
            bases = self.api(path)['sceneBases']
            self.assertEqual([base['id'] for base in bases], ['reveal1', 'reveal2'])
            self.assertIn('arrival view', bases[0]['label'])
            self.assertIn('Someone tries the grate.', bases[1]['label'])
            self.assertNotIn('prompt', bases[0])  # Authored prompt text stays on the server.
            self.payload['sceneBase'] = 'reveal1'
            image, provider = self.generate()
            prompt = provider.call_args.args[0]
            self.assertIn('AUTHORED SCENE FOR THE CURRENT ROOM', prompt)
            self.assertIn('Brick vault, locked oak grate north', prompt)
            self.assertNotIn('draw swords', prompt)
            self.assertNotIn('Another room entirely', prompt)
            self.assertNotIn('Earlier public table conversation', prompt)
            self.payload.update(requestId=str(uuid.uuid4()), sceneBase='reveal9')
            with patch.object(scene_images, 'generate') as unused:
                self.assertIn('not available', self.api_error(self.image_path, self.payload)['error'])
                unused.assert_not_called()
        with server.db() as conn:
            conn.execute('UPDATE saves SET location=NULL WHERE id=?', (self.save_id,))
        with patch.object(server, 'stored_cartridge_files', return_value=files):
            self.assertEqual(self.api(path)['sceneBases'], [])

    def test_npc_artwork_names_come_from_the_bound_cast(self):
        self.prepare()
        path = f'/api/saves/{self.save_id}/image-references?playerId={self.player}&pilot=true'
        cast = {'cast': [{'name': 'Sybil Peti'}, {'name': 'Old Brann'}]}
        files = {'art/sybil-peti-portrait.jpg': JPEG, 'npc_brann.jpg': JPEG, 'image-03.jpg': JPEG,
                 'cast.json': json.dumps(cast).encode()}
        resources = dict(self.api(f'/api/saves/{self.save_id}')['cartridge']['resources'], **{'cast.json': 'cast.json'})
        with server.db() as conn:
            conn.execute('UPDATE saves SET resource_bindings=? WHERE id=?', (json.dumps(resources), self.save_id))
        with patch.object(server, 'stored_cartridge_files', return_value=files):
            names = {asset['path']: asset['name'] for asset in self.api(path)['assets']}
        self.assertEqual(names, {'art/sybil-peti-portrait.jpg': 'Sybil Peti', 'npc_brann.jpg': 'Old Brann',
                                 'image-03.jpg': 'Image 03'})

    def test_invalid_references_are_rejected_before_paid_request(self):
        self.prepare()
        with patch.object(scene_images, 'generate') as provider:
            for changes in ({'characterIds': 'bad'}, {'characterIds': [None]},
                            {'characterIds': ['missing']}, {'characterIds': [self.player]*9},
                            {'npcReferences': 'bad'}, {'npcReferences': [None]},
                            {'npcReferences': [{'assetId': 'missing', 'name': 'NPC'}]},
                            {'npcReferences': [{'assetId': 'missing', 'name': ''}]}):
                self.api_error(self.image_path, dict(self.payload, **changes))
            provider.assert_not_called()

    def test_restart_recovers_pending_and_preserves_completed_drafts(self):
        self.prepare()
        image, _ = self.generate()
        with server.db() as conn:
            conn.execute("UPDATE scene_images SET status='generating' WHERE id=?", (image['id'],))
        server.initialize()
        rows = self.api(self.image_path+'?playerId='+self.player)['images']
        self.assertEqual(rows[0]['status'], 'failed')
        self.assertIn('restarted', rows[0]['error'])
        self.payload['requestId'] = str(uuid.uuid4())
        draft, _ = self.generate()
        server.initialize()
        self.assertEqual(self.api(self.image_path+'?playerId='+self.player)['images'][-1]['status'], 'draft')
        self.api(self.image_path+'/'+draft['id']+'/share', self.payload)


del _FlowTest


class ImageProviderTest(unittest.TestCase):
    def test_reference_request_uses_edits_with_ordered_image_bytes(self):
        from email.parser import BytesParser
        from email.policy import default
        references = [{'label': 'George', 'mime': 'image/jpeg', 'data': JPEG},
                      {'label': 'Guide', 'mime': 'image/png', 'data': b'\x89PNG\r\n\x1a\nreference'}]
        raw = {'data': [{'b64_json': base64.b64encode(JPEG).decode()}]}
        with patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': 'test-key'}), patch.object(
                scene_images.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(raw).encode())) as call:
            scene_images.generate('Scene prompt', scene_images.DEFAULT_MODEL, references)
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.openai.com/v1/images/edits')
        message = BytesParser(policy=default).parsebytes(
            ('Content-Type: '+request.get_header('Content-type')+'\r\n\r\n').encode()+request.data)
        parts = list(message.iter_parts())
        images = [part for part in parts if part.get_param('name', header='content-disposition') == 'image[]']
        self.assertEqual([part.get_payload(decode=True) for part in images], [ref['data'] for ref in references])
        self.assertEqual([part.get_content_type() for part in images], ['image/jpeg', 'image/png'])
        fields = {part.get_param('name', header='content-disposition'): part.get_payload(decode=True).decode()
                  for part in parts if not part.get_filename()}
        self.assertEqual(fields['prompt'], 'Scene prompt')
        self.assertEqual((fields['n'], fields['quality'], fields['output_format']), ('1', 'low', 'jpeg'))

    def test_payload_decoding_and_usage(self):
        raw = {'data': [{'b64_json': base64.b64encode(JPEG).decode()}],
               'usage': {'input_tokens': 100, 'output_tokens': 200}}
        with patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': 'test-key'}), patch.object(
                scene_images.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(raw).encode())) as call:
            result = scene_images.generate('An empty courtyard.', scene_images.DEFAULT_MODEL)
        payload = json.loads(call.call_args.args[0].data)
        self.assertEqual((payload['quality'], payload['output_format'], payload['size'], payload['n']),
                         ('low', 'jpeg', '1536x1024', 1))
        self.assertEqual(result.data, JPEG)
        self.assertEqual(result.usage, raw['usage'])

    def test_errors_do_not_echo_api_keys_or_retry(self):
        error = urllib.error.HTTPError('https://api.openai.com', 401, 'Unauthorized', {}, io.BytesIO(b'test-key'))
        with patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': 'test-key'}), patch.object(
                scene_images.urllib.request, 'urlopen', side_effect=error) as call:
            with self.assertRaisesRegex(ValueError, 'key was rejected'):
                scene_images.generate('test', scene_images.DEFAULT_MODEL)
            self.assertEqual(call.call_count, 1)

    def test_invalid_image_and_unknown_cost(self):
        with patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': 'test-key'}), patch.object(
                scene_images.urllib.request, 'urlopen', return_value=io.BytesIO(b'{"data":[{"b64_json":"bm90LWpwZWc="}]}')):
            with self.assertRaisesRegex(ValueError, 'JPEG'):
                scene_images.generate('test', scene_images.DEFAULT_MODEL)
        self.assertIsNone(metering.image_cost('unlisted-model', {'input_tokens': 100, 'output_tokens': 200}))
        self.assertIsNone(metering.image_cost(scene_images.DEFAULT_MODEL, {}))


class SuggestNameTest(unittest.TestCase):
    names = ['Sybil', 'Sybil Peti', 'Old Brann', 'Brann Ironfoot', 'The Gray Lady']

    def test_full_cast_name_in_filename_wins_with_the_longest_match(self):
        self.assertEqual(scene_images.suggest_name('npcs/Sybil_Peti.png', self.names), 'Sybil Peti')
        self.assertEqual(scene_images.suggest_name('gray-lady-the.webp', self.names), 'The Gray Lady')

    def test_part_of_a_name_matches_only_when_it_points_at_one_person(self):
        self.assertEqual(scene_images.suggest_name('npc-ironfoot.png', self.names), 'Brann Ironfoot')
        # "brann" belongs to two cast names, so the filename is used instead of guessing.
        self.assertEqual(scene_images.suggest_name('brann.png', self.names), 'Brann')
        # "miller" belongs to nobody, so "old" alone does not make this Old Brann.
        self.assertEqual(scene_images.suggest_name('old_miller.png', self.names), 'Old Miller')

    def test_unknown_files_fall_back_to_a_tidied_filename(self):
        self.assertEqual(scene_images.suggest_name('art/npc-old_miller-portrait-2.png', self.names), 'Old Miller')
        self.assertEqual(scene_images.suggest_name('portrait.png', []), 'Portrait')
        self.assertEqual(scene_images.suggest_name('.png', []), 'Png')

    def test_cast_names_accepts_known_shapes_and_skips_junk(self):
        self.assertEqual(scene_images.cast_names({'characters': [{'characterName': ' Ana '}, {'name': ''}, 'x', {'name': 'Ana'}]}), ['Ana'])
        self.assertEqual(scene_images.cast_names(None), [])
        self.assertEqual(scene_images.cast_names({'cast': 'bad'}), [])


class RecentSettingTest(unittest.TestCase):
    def message(self, id, kind, body, name='AI-DM', **extra):
        return {'id': id, 'kind': kind, 'name': name, 'body': body, **extra}

    def test_earlier_public_conversation_sets_the_scene_oldest_first(self):
        messages = [self.message(1, 'ai', 'You enter the Gilded Goose tavern; a fire crackles.'),
                    self.message(2, 'player', 'I ask Nadine about Helga.', 'Caravaggio'),
                    self.message(3, 'player', 'What does the outfall look like?', 'Sharghruuk', ooc={'status': 'answered'}),
                    self.message(4, 'image', 'Scene illustration'),
                    self.message(5, 'ai', 'Nadine answers Caravaggio first.'),
                    self.message(6, 'player', 'Later reply', 'Sharghruuk')]
        setting = scene_images.recent_setting(messages, 5)
        self.assertEqual(setting, 'AI-DM: You enter the Gilded Goose tavern; a fire crackles.\n\n'
                                  'Caravaggio: I ask Nadine about Helga.')
        self.assertEqual(scene_images.recent_setting(messages, 1), '')

    def test_setting_is_bounded_by_count_and_size(self):
        messages = [self.message(i, 'ai', f'Narration {i}') for i in range(1, 30)] + [self.message(30, 'ai', 'Now')]
        setting = scene_images.recent_setting(messages, 30)
        self.assertNotIn('Narration 17\n', setting + '\n')
        self.assertTrue(setting.startswith('AI-DM: Narration 18'))
        self.assertTrue(setting.endswith('Narration 29'))
        huge = [self.message(1, 'ai', 'x' * 20000), self.message(2, 'ai', 'Now')]
        self.assertLessEqual(len(scene_images.recent_setting(huge, 2)), scene_images.SETTING_CHARS)

    def test_prompt_names_location_and_keeps_the_setting(self):
        prompt = scene_images.prompt_for('Nadine sips her tea.', '', setting='AI-DM: The tavern is warm.',
                                         location='The Gilded Goose')
        self.assertIn('Tracked party location: The Gilded Goose', prompt)
        self.assertIn('AI-DM: The tavern is warm.', prompt)
        self.assertLess(prompt.index('The tavern is warm'), prompt.index('Nadine sips her tea.'))
        self.assertNotIn('Tracked party location', scene_images.prompt_for('Narration', ''))

    def test_point_of_view_prompt_never_names_the_party(self):
        party = ['Caravaggio', 'Sharghruuk']
        prompt = scene_images.prompt_for('Caravaggio and Sharghruuk, how do you approach the open culvert?', '',
                                         party=party, setting='Caravaggio: I follow Celesta.')
        self.assertNotIn('Caravaggio', prompt)
        self.assertNotIn('Sharghruuk', prompt)
        self.assertIn('You, how do you approach the open culvert?', prompt)
        self.assertIn('You: I follow Celesta.', prompt)
        self.assertIn('First-person point of view', prompt)
        shown = scene_images.prompt_for('Caravaggio steps forward.', '', characters=['Caravaggio'], party=party)
        self.assertIn('Caravaggio steps forward.', shown)
        self.assertIn('roster', shown)

    def test_without_party_collapses_name_lists_and_possessives(self):
        party = ['Ana', 'Bo', 'Cy']
        self.assertEqual(scene_images.without_party("Ana, Bo, and Cy wait. Celesta eyes Bo's pack.", party),
                         "You wait. Celesta eyes your pack.")
        self.assertEqual(scene_images.without_party('Banana bread for Anabel.', party), 'Banana bread for Anabel.')
        self.assertEqual(scene_images.without_party('Text', []), 'Text')

    def test_authored_scenes_lists_reveals_in_order_and_skips_junk(self):
        document = {'scenes': [{'roomNumber': 3, 'reveal10': {'prompt': 'ten'}, 'reveal2': {'prompt': 'two', 'trigger': 'x'},
                                'reveal1': {'prompt': 'one'}, 'reveal3': None, 'reveal4': {'prompt': ' '}, 'notes': {'prompt': 'n'}}]}
        self.assertEqual([v['id'] for v in scene_images.authored_scenes(document, 3)], ['reveal1', 'reveal2', 'reveal10'])
        self.assertEqual(scene_images.authored_scenes(document, 4), [])
        self.assertEqual(scene_images.authored_scenes(None, 3), [])
        self.assertEqual(scene_images.authored_scenes({'scenes': 'bad'}, 3), [])

    def test_selected_characters_join_the_authored_scene(self):
        prompt = scene_images.prompt_for('Caravaggio steps in.', '', characters=['Caravaggio'], party=['Caravaggio'],
                                         base='Brick vault.')
        self.assertIn('alongside the authored figures', prompt)
        self.assertIn('Brick vault.', prompt)
        pov = scene_images.prompt_for('Caravaggio steps in.', '', party=['Caravaggio'], base='Brick vault.')
        self.assertNotIn('Caravaggio', pov)
        self.assertIn('First-person point of view', pov)
