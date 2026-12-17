"""Exercise cartridge → save → messages → Ready → AI → reload over HTTP."""
import base64
import io
import json
import os
import sqlite3
import struct
import tempfile
import threading
import unittest
import uuid
import urllib.error
import urllib.request
import zipfile
import zlib
from contextlib import closing, nullcontext
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import ai
import metering
import routing_settings
import server
import runtime_prompts

STAGE3_NAME = 'stage3-run-prompt-v2.1.1.md'
STAGE3_TEXT = (Path(__file__).parent / 'fixtures' / STAGE3_NAME).read_text(encoding='utf-8')


class FakeProvider:
    def __init__(self, text='Narrated from the well.'):
        self.context = None
        self.text = text

    def generate(self, context):
        self.context = context
        return self.text


class BoomProvider:
    def generate(self, context):
        raise ValueError('provider down')


class MeteredProvider:
    def generate(self, context):
        return ai.GeneratedText('Narrated from the well.', model='gpt-4o-mini-2024-07-18',
                                usage={'prompt_tokens': 1000, 'completion_tokens': 200,
                                       'total_tokens': 1200,
                                       'prompt_tokens_details': {'cached_tokens': 400}})


class GateProvider:
    def __init__(self, text='slow reply'):
        self.context = None
        self.text = text
        self.started = threading.Event()
        self.release = threading.Event()

    def generate(self, context):
        self.context = context
        self.started.set()
        if not self.release.wait(timeout=5):
            raise ValueError('timed out waiting to finish generation')
        return self.text


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.old_data = server.DATA
        server.DATA = self.path
        server.GENERATING.clear()
        server.AI_REQUEST_LOGS.clear()
        if not getattr(self, 'run_adventure_record_worker', False):
            # Workflow fakes below model foreground AI calls. Record worker tests opt in separately.
            worker = patch('server.schedule_adventure_records', return_value=None)
            worker.start()
            self.addCleanup(worker.stop)
        server.initialize()
        self.env = patch.dict(os.environ, {'TABLEFORGE_OPENAI_API_KEY': '', 'TABLEFORGE_AIDM_MODEL': '', 'TABLEFORGE_MODEL': '', 'TABLEFORGE_ROUTER_URL': ''})
        self.env.start()
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.http.server_port}'

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.env.stop()
        server.GENERATING.clear()
        server.AI_REQUEST_LOGS.clear()
        server.DATA = self.old_data
        self.temp.cleanup()

    def api(self, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request) as response:
            return json.load(response)

    def override(self, save_id, **extra):
        """A Pilot's Ready Override, made by the first player."""
        return {'override': True, 'playerId': self.api(f'/api/saves/{save_id}')['players'][0]['id'], **extra}

    def api_error(self, path, payload=None):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.api(path, payload)
        return json.loads(caught.exception.read().decode())

    def ready_save(self, module='# Test adventure'):
        with io.BytesIO() as file:
            with zipfile.ZipFile(file, 'w') as archive:
                archive.writestr('manifest.json', json.dumps({'format': 'tableforge-adventure',
                    'formatVersion': 1, 'title': 'Hollow Well', 'resources': {}}))
                archive.writestr('module.md', module)
                archive.writestr(STAGE3_NAME, STAGE3_TEXT)
                archive.writestr('run-data.json', '{"title":"Hollow Well"}')
            cartridge = self.api('/api/cartridges', {'kind':'zip','data':base64.b64encode(file.getvalue()).decode()})
        save = self.api('/api/saves', {'cartridgeId':cartridge['id'],'name':'Our game','players':[
            {'name':'Dan','character':'George'}, {'name':'Dani','character':'Ethereal'}]})
        save_id = save['save']['id']
        first, second = [p['id'] for p in save['players']]
        self.api(f'/api/saves/{save_id}/messages', {'playerId':first,'text':'I look ahead.'})
        self.api(f'/api/saves/{save_id}/ready', {'playerId':first,'ready':True})
        self.api(f'/api/saves/{save_id}/ready', {'playerId':second,'ready':True})
        return save_id

    def cartridge_zip(self, entries, include_prompt=True):
        if include_prompt:
            entries.setdefault(STAGE3_NAME, STAGE3_TEXT)
        with io.BytesIO() as file:
            with zipfile.ZipFile(file, 'w') as archive:
                for name, content in entries.items():
                    archive.writestr(name, content)
            return self.api('/api/cartridges', {'kind': 'zip', 'data': base64.b64encode(file.getvalue()).decode()})

    def test_module_artifacts_follow_saved_cartridge_bindings(self):
        resources = {'module':'content/story.md', 'runData':'content/runtime.json',
                     'cast':'content/people.json', 'scenes':'content/beats.json',
                     'stage3Prompt':STAGE3_NAME}
        cartridge = self.cartridge_zip({
            'manifest.json':json.dumps({'format':'tableforge-adventure','formatVersion':1,
                                        'title':'Bound adventure','resources':resources}),
            'content/story.md':'# Bound module',
            'content/runtime.json':'{"rooms":[]}',
            'content/people.json':'{"npcs":[]}',
            'content/beats.json':'{"scenes":[]}',
        })
        save = self.api('/api/saves', {'cartridgeId':cartridge['id'],'name':'Our game',
                                       'players':[{'name':'Dan','character':'George'}]})
        save_id = save['save']['id']
        player_id = save['players'][0]['id']
        path = f'/api/saves/{save_id}/artifacts?playerId={player_id}&pilot=true'
        artifacts = self.api(path)['artifacts']
        self.assertEqual(artifacts['module.md'], {'path':'content/story.md','text':'# Bound module'})
        self.assertEqual(artifacts['run-data.json'], {'path':'content/runtime.json','text':'{"rooms":[]}'})
        self.assertEqual(set(artifacts), {'module.md', 'run-data.json'})
        self.assertIn('Enable Pilot Mode', self.api_error(path.replace('&pilot=true',''))['error'])
        self.assertIn('Select a player', self.api_error(
            f'/api/saves/{save_id}/artifacts?pilot=true')['error'])

    def test_music_viewer_reads_only_the_bound_cues_for_the_active_save(self):
        cues = '{"adventureName":"Bound adventure","cues":[]}'
        for music_path in ('content/soundtrack.json', None):
            with self.subTest(music_path=music_path):
                resources = {'module': 'module.md', 'runData': 'run-data.json'}
                entries = {'module.md': '# Bound module', 'run-data.json': '{"rooms":[]}'}
                if music_path:
                    resources['musicCues'] = music_path
                    entries[music_path] = cues
                entries['manifest.json'] = json.dumps({
                    'format': 'tableforge-adventure', 'formatVersion': 1,
                    'title': 'Bound adventure', 'resources': resources,
                })
                cartridge = self.cartridge_zip(entries)
                save = self.api('/api/saves', {
                    'cartridgeId': cartridge['id'], 'name': 'Our game',
                    'players': [{'name': 'Dan', 'character': 'George'}],
                })
                save_id, player_id = save['save']['id'], save['players'][0]['id']
                path = f'/api/saves/{save_id}/artifacts?role=music-cues.json&playerId={player_id}'
                self.assertIn('Enable Pilot Mode', self.api_error(path)['error'])
                self.assertEqual(self.api(path + '&pilot=true'), {'artifacts': {
                    'music-cues.json': {'path': music_path, 'text': cues if music_path else None},
                }})

    def test_cast_viewer_reads_stat_blocks_from_bound_run_data(self):
        stat_block = {'name': 'The Black Knight', 'block': 'Medium fiend. AC 18. HP 178.'}
        cast = json.dumps({'cast': [{'name': 'The Black Knight', 'combat': {
            'statBlockRef': 'The Black Knight', 'fullStatBlock': 'See run-data.json',
        }}]})
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({
                'format': 'tableforge-adventure', 'formatVersion': 1, 'title': 'Bound adventure',
                'resources': {'module': 'module.md', 'runData': 'content/runtime.json', 'cast': 'content/people.json'},
            }),
            'module.md': '# Bound module',
            'content/runtime.json': json.dumps({'statBlocks': [stat_block], 'dmSecrets': 'Unrelated content'}),
            'content/people.json': cast,
            'run-data.json': json.dumps({'statBlocks': [{'name': 'Wrong creature', 'block': 'AC 1'}]}),
        })
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'name': 'Our game',
                                      'players': [{'name': 'Dan', 'character': 'George'}]})
        save_id, player_id = save['save']['id'], save['players'][0]['id']
        path = f'/api/saves/{save_id}/cast?playerId={player_id}'
        self.assertIn('Enable Pilot Mode', self.api_error(path)['error'])
        self.assertIn('Select a player', self.api_error(f'/api/saves/{save_id}/cast?pilot=true')['error'])
        self.assertEqual(self.api(path + '&pilot=true'), {
            'path': 'content/people.json', 'text': cast, 'statBlocks': [stat_block],
        })

    def test_pilot_lists_cartridge_monster_files(self):
        wort = json.dumps({'name': 'Wort', 'cr': '1/4', 'actions': []})
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                         'title': 'Monster adventure',
                                         'resources': {'module': 'module.md', 'runData': 'run-data.json'}}),
            'module.md': '# Monster module',
            'run-data.json': json.dumps({'statBlocks': []}),
            'statblocks/wort.monster': wort,
            'statblocks/unnamed ogre.monster': json.dumps({'name': '  '}),
            'statblocks/broken.monster': 'not json',
        })
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'name': 'Our game',
                                      'players': [{'name': 'Dan', 'character': 'George'}]})
        save_id, player_id = save['save']['id'], save['players'][0]['id']
        path = f'/api/saves/{save_id}/monsters?playerId={player_id}'
        self.assertIn('Enable Pilot Mode', self.api_error(path)['error'])
        self.assertIn('Select a player', self.api_error(f'/api/saves/{save_id}/monsters?pilot=true')['error'])
        self.assertEqual(self.api(path + '&pilot=true'), {'monsters': [
            {'name': 'unnamed ogre', 'path': 'statblocks/unnamed ogre.monster', 'text': json.dumps({'name': '  '})},
            {'name': 'Wort', 'path': 'statblocks/wort.monster', 'text': wort},
        ]})

    def test_statblock_editor_and_catalog_use_the_tableforge_origin(self):
        prefix = '/tools/statblockforge/'
        with urllib.request.urlopen(self.base + '/js/app.js') as response:
            self.assertIn(prefix + 'dnd-statblock.html', response.read().decode())
        with urllib.request.urlopen(self.base + prefix + 'dnd-statblock.html') as response:
            self.assertEqual(response.headers.get_content_type(), 'text/html')
            self.assertIn(b'src="js/statblock-handoff.js"', response.read())
        with urllib.request.urlopen(self.base + prefix + 'js/statblock-handoff.js') as response:
            self.assertIn(b'monsterText', response.read())
        catalogs = self.api(prefix + 'js/JSON/monster-catalogs/index.json')
        self.assertTrue(catalogs['files'])
        self.assertTrue(self.api(prefix + 'js/JSON/srd-5.2-spells.json'))
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(self.base + prefix + '%2e%2e/%2e%2e/publish_hub_tools.py')
        self.assertEqual(error.exception.code, 404)

    def test_playthrough_and_reload(self):
        with io.BytesIO() as file:
            with zipfile.ZipFile(file, 'w') as archive:
                archive.writestr('manifest.json', json.dumps({'format': 'tableforge-adventure',
                    'formatVersion': 1, 'title': 'Hollow Well', 'resources': {}}))
                archive.writestr('module.md', '# Test adventure')
                archive.writestr(STAGE3_NAME, STAGE3_TEXT)
                archive.writestr('run-data.json', '{"title":"Hollow Well"}')
            cartridge = self.api('/api/cartridges', {'kind':'zip','data':base64.b64encode(file.getvalue()).decode()})
        self.assertEqual(cartridge['missing'], [])
        self.assertEqual(cartridge['title'], 'Hollow Well')
        save = self.api('/api/saves', {'cartridgeId':cartridge['id'],'name':'Our game','players':[
            {'name':'Dan','character':'George'}, {'name':'Dani','character':'Ethereal'}]})
        save_id = save['save']['id']
        first,second = [p['id'] for p in save['players']]
        self.api(f'/api/saves/{save_id}/messages', {'playerId':first,'text':'I look ahead.'})
        self.api(f'/api/saves/{save_id}/ready', {'playerId':first,'ready':True})
        with self.assertRaises(urllib.error.HTTPError):
            self.api(f'/api/saves/{save_id}/advance', {})
        self.api(f'/api/saves/{save_id}/ready', {'playerId':second,'ready':True})
        self.api(f'/api/saves/{save_id}/advance', {})
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual([m['kind'] for m in restored['messages']], ['player','ai'])
        self.assertTrue(all(not p['ready'] for p in restored['players']))
        self.assertEqual(restored['save']['beat'],2)
        self.assertEqual(self.api('/api/saves')['saves'][0]['id'],save_id)
        self.assertTrue((self.path/'cartridges'/(cartridge['id']+'.zip')).exists())
        self.assertIn('Mock AI-DM, beat 1', restored['messages'][-1]['body'])

    def test_missing_required_file_blocks_save(self):
        cartridge=self.api('/api/cartridges', {'kind':'files','files':[
            {'name':'manifest.json','data':base64.b64encode(json.dumps({'format':'tableforge-adventure','formatVersion':1,'title':'A','resources':{}}).encode()).decode()},
            {'name':'module.md','data':base64.b64encode(b'# A').decode()}]})
        self.assertEqual(cartridge['missing'], ['run-data.json', runtime_prompts.RESOURCE])
        # Server must independently refuse an incomplete cartridge.
        with self.assertRaises(urllib.error.HTTPError):
            self.api('/api/saves', {'cartridgeId':cartridge['id'],'players':[{'name':'A','character':'B'}]})

    def test_file_payload_with_manifest(self):
        module = '# Dress Rehearsal at Hollow Well\n\nExample cartridge for testing the TableForge interface.'
        run = json.dumps({'title': 'Dress Rehearsal at Hollow Well', 'sample': True})
        cartridge = self.api('/api/cartridges', {'kind': 'files', 'files': [
            {'name': 'manifest.json', 'data': base64.b64encode(json.dumps({'format':'tableforge-adventure',
                'formatVersion':1,'title':'Dress Rehearsal at Hollow Well','resources':{}}).encode()).decode()},
            {'name': 'module.md', 'data': base64.b64encode(module.encode()).decode()},
            {'name': 'run-data.json', 'data': base64.b64encode(run.encode()).decode()},
            {'name': STAGE3_NAME, 'data': base64.b64encode(STAGE3_TEXT.encode()).decode()},
        ]})
        self.assertEqual(cartridge['missing'], [])
        self.assertEqual(cartridge['title'], 'Dress Rehearsal at Hollow Well')
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'name': 'Demo', 'players': [
            {'name': 'Dan', 'character': 'George'}]})
        self.api(f"/api/saves/{save['save']['id']}/ready", {'playerId': save['players'][0]['id'], 'ready': True})
        result = self.api(f"/api/saves/{save['save']['id']}/advance", {})
        self.assertEqual(result['messages'][-1]['kind'], 'ai')
        self.assertIn('# Dress Rehearsal at Hollow Well', ai.build_context(result, self.path)['module'])

    def test_missing_manifest_is_visible_and_blocks_new_save(self):
        cartridge = self.cartridge_zip({'module.md': '# Adventure',
            'run-data.json': '{"adventureName":"Dress Rehearsal at Hollow Well"}'})
        self.assertEqual(cartridge['missing'], ['manifest.json'])
        self.assertIsNone(cartridge['manifest'])
        self.assertEqual(cartridge['title'], 'Dress Rehearsal at Hollow Well')
        self.assertEqual(sorted(cartridge['files']), ['module.md', 'run-data.json', STAGE3_NAME])
        error = self.api_error('/api/saves', {'cartridgeId': cartridge['id'],
            'players': [{'name':'Dan', 'character':'George'}]})
        self.assertIn('manifest.json', error['error'])

    def test_runtime_reports_mock(self):
        runtime = self.api('/api/runtime')
        self.assertEqual({key: runtime[key] for key in ('provider', 'model')}, {'provider': 'mock', 'model': 'local mock runtime'})
        # Host sound files vary by machine; only their shape is fixed.
        self.assertIsInstance(runtime['notificationSounds'], list)
        self.assertIsInstance(runtime['notificationSoundRenames'], dict)

    def test_api_usage_persists_and_stays_with_its_session(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(ai, 'current_provider', return_value=MeteredProvider()):
            advanced = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        measured = advanced['usage']['session']
        self.assertEqual((measured['inputTokens'], measured['cachedInputTokens'],
                          measured['outputTokens'], measured['totalTokens']), (1000, 400, 200, 1200))
        self.assertEqual(measured['requests'], 1)
        self.assertAlmostEqual(measured['estimatedCostUsd'],
                               (600 * 0.15 + 400 * 0.075 + 200 * 0.60) / 1_000_000)
        self.assertEqual(self.api('/api/usage')['usage']['totalTokens'], 1200)
        self.api(f'/api/saves/{save_id}/end-session', {'playerId': first})
        next_session = self.api(f'/api/saves/{save_id}/start-session', {'playerId': first})
        self.assertEqual(next_session['usage']['session']['totalTokens'], 0)
        self.assertEqual(next_session['usage']['save']['totalTokens'], 1200)
        server.initialize()
        self.assertEqual(self.api(f'/api/saves/{save_id}')['usage']['save']['totalTokens'], 1200)
        self.assertEqual(self.api('/api/usage')['usage']['requests'], 1)

    def test_pilot_question_usage_is_counted_without_advancing(self):
        save_id = self.ready_save()
        before = self.api(f'/api/saves/{save_id}')
        with patch.object(ai, 'current_provider', return_value=MeteredProvider()):
            answered = self.api(f'/api/saves/{save_id}/ask',
                                {'pilot': True, 'playerId': before['players'][0]['id'], 'text': 'What does the ogre want?'})
        self.assertEqual(answered['save']['beat'], before['save']['beat'])
        self.assertEqual([p['ready'] for p in answered['players']], [p['ready'] for p in before['players']])
        self.assertEqual(answered['usage']['save']['requests'], 1)
        with server.db() as conn:
            self.assertEqual(conn.execute('SELECT purpose FROM ai_usage WHERE save_id=?',
                                          (save_id,)).fetchone()['purpose'], 'ask')

    def test_unknown_model_keeps_tokens_without_cost_guess(self):
        model, input_tokens, cached, writes, output, total, cost, tier = metering.record(
            'unlisted-model', {'prompt_tokens': 120, 'completion_tokens': 30, 'total_tokens': 150})
        self.assertEqual((model, input_tokens, output, total), ('unlisted-model', 120, 30, 150))
        self.assertIsNone(cost)

    def test_openai_provider_reads_response_usage(self):
        response = {'model': 'gpt-6-sol', 'choices': [{'message': {'content': 'The door opens.'}}],
                    'usage': {'prompt_tokens': 50, 'completion_tokens': 20, 'total_tokens': 70}}
        with patch.object(ai.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(response).encode())):
            result = ai.OpenAIProvider('test-key', 'gpt-6-sol').generate({
                'purpose': 'advance', 'title': 'Test', 'module': '# Test', 'messages': [], 'beat': 1,
                'narrationPrompt': runtime_prompts.legacy_snapshot()})
        self.assertEqual(result, 'The door opens.')
        self.assertEqual(result.usage['total_tokens'], 70)
        self.assertEqual(result.model, 'gpt-6-sol')

    def test_messages_while_ready_stay_in_current_beat(self):
        save_id = self.ready_save()
        state = self.api(f'/api/saves/{save_id}')
        first = state['players'][0]['id']
        posted = self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'I also check the door.'})
        self.assertTrue(posted['players'][0]['ready'])
        self.assertEqual([m['body'] for m in posted['messages']], ['I look ahead.', 'I also check the door.'])

        error = self.api_error(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': '   '})
        self.assertIn('Message must contain', error['error'])
        restored = self.api(f'/api/saves/{save_id}')
        self.assertTrue(restored['players'][0]['ready'])
        self.assertEqual(len(restored['messages']), 2)

        advanced = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertTrue(all(not player['ready'] for player in advanced['players']))
        self.assertEqual(advanced['save']['beat'], 2)
        self.assertEqual([m['kind'] for m in advanced['messages']], ['player', 'player', 'ai'])

    def test_sending_without_auto_ready_preserves_readiness(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.api(f'/api/saves/{save_id}/ready', {'playerId': first, 'ready': False})
        for flag in (None, False, 'true'):
            payload = {'playerId': first, 'text': 'Another thought.'}
            if flag is not None:
                payload['autoReady'] = flag
            sent = self.api(f'/api/saves/{save_id}/messages', payload)
            self.assertFalse(sent['players'][0]['ready'])
        payload = {'playerId': first, 'text': 'Done.', 'autoReady': True, 'requestId': str(uuid.uuid4())}
        sent = self.api(f'/api/saves/{save_id}/messages', payload)
        self.assertTrue(sent['players'][0]['ready'])
        self.api(f'/api/saves/{save_id}/ready', {'playerId': first, 'ready': False})
        retried = self.api(f'/api/saves/{save_id}/messages', payload)
        self.assertFalse(retried['players'][0]['ready'])
        self.api(f'/api/saves/{save_id}/ready', {'playerId': first, 'ready': True})
        sent = self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'One detail.', 'autoReady': False})
        self.assertTrue(sent['players'][0]['ready'])

    def test_sending_marks_player_ready_atomically(self):
        cartridge = self.cartridge_zip({'manifest.json': json.dumps({'format':'tableforge-adventure',
            'formatVersion':1,'title':'Test','resources':{}}),
            'module.md': '# Test', 'run-data.json': '{"title":"Test"}'})
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [
            {'name': 'A', 'character': 'Alice'}, {'name': 'B', 'character': 'Bob'}]})
        save_id = save['save']['id']
        first, second = [player['id'] for player in save['players']]
        rejected = self.api_error(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': '  '})
        self.assertIn('Message must contain', rejected['error'])
        self.assertFalse(self.api(f'/api/saves/{save_id}')['players'][0]['ready'])
        sent = self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'I open the door.', 'autoReady': True})
        self.assertEqual([bool(p['ready']) for p in sent['players']], [True, False])
        self.api(f'/api/saves/{save_id}/ready', {'playerId': first, 'ready': False})
        resent = self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'Carefully.', 'autoReady': True})
        self.assertTrue(resent['players'][0]['ready'])
        last = self.api(f'/api/saves/{save_id}/messages', {'playerId': second, 'text': 'I follow.', 'autoReady': True})
        self.assertTrue(all(p['ready'] for p in last['players']))
        self.assertEqual(last['save']['beat'], 1)

    def test_advance_uses_provider_context(self):
        fake = FakeProvider()
        save_id = self.ready_save('# Test adventure')
        with patch.object(ai, 'current_provider', return_value=fake):
            result = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertEqual(result['messages'][-1]['body'], 'Narrated from the well.')
        self.assertEqual(result['save']['beat'], 2)
        self.assertIn('# Test adventure', fake.context['module'])
        self.assertTrue(any(m['body'] == 'I look ahead.' for m in fake.context['messages']))

    def test_ready_without_new_text_requests_continuation_despite_old_player_history(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                save_id = self.ready_save()
                if legacy:
                    with server.db() as conn:
                        prompt_id = runtime_prompts.store(conn, runtime_prompts.legacy_snapshot())
                        conn.execute('UPDATE saves SET narration_prompt_id=? WHERE id=?', (prompt_id, save_id))
                fake = FakeProvider('Will you help the crew, discuss the blade, or keep watch?')
                with patch.object(ai, 'current_provider', return_value=fake):
                    before = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
                    for player in before['players']:
                        self.api(f'/api/saves/{save_id}/ready', {'playerId': player['id'], 'ready': True})
                    preview = self.api(f'/api/saves/{save_id}/context')
                    continued = self.api(f'/api/saves/{save_id}/advance', {'beat': 2})
                request = preview['messages'][-1]
                self.assertEqual(request['role'], 'user')
                self.assertIn('without adding any new player text', request['content'])
                self.assertIn('Do not repeat the previous narration', request['content'])
                self.assertIn('or treat any offered choice as selected', request['content'])
                self.assertEqual(ai.chat_messages(fake.context), preview['messages'])
                self.assertEqual(preview['report']['transcript']['currentBeat'], 0)
                # The continuation request is provider context, not an invented player contribution.
                self.assertEqual([m for m in continued['messages'] if m['kind'] == 'player'],
                                 [m for m in before['messages'] if m['kind'] == 'player'])

    def test_sent_choice_and_other_player_ready_reach_the_provider_as_a_new_action(self):
        save_id = self.ready_save()
        fake = FakeProvider('Will you help the crew, discuss the blade, or keep watch?')
        with patch.object(ai, 'current_provider', return_value=fake):
            before = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
            first, second = [p['id'] for p in before['players']]
            self.api(f'/api/saves/{save_id}/messages',
                     {'playerId': first, 'text': 'I keep watch.', 'autoReady': True, 'beat': 2, 'requestId': str(uuid.uuid4())})
            self.api(f'/api/saves/{save_id}/ready', {'playerId': second, 'ready': True})
            self.api(f'/api/saves/{save_id}/advance', {'beat': 2})
        messages = ai.chat_messages(fake.context)
        self.assertEqual(messages[-1], {'role': 'user', 'content': 'George: I keep watch.'})
        self.assertFalse(any('without adding any new player text' in m['content'] for m in messages))
        self.assertEqual(fake.context['report']['transcript']['currentBeat'], 1)

    def test_provider_error_leaves_beat_and_ready(self):
        save_id = self.ready_save()
        with patch.object(ai, 'current_provider', return_value=BoomProvider()):
            error = self.api_error(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertIn('provider down', error['error'])
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['save']['beat'], 1)
        self.assertTrue(all(p['ready'] for p in restored['players']))
        self.assertEqual([m['kind'] for m in restored['messages']], ['player'])
        self.assertEqual(server.GENERATING, {})

    def test_stale_beat_is_rejected(self):
        save_id = self.ready_save()
        error = self.api_error(f'/api/saves/{save_id}/advance', {'beat': 99})
        self.assertIn('already advanced', error['error'])
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['save']['beat'], 1)
        self.assertEqual([m['kind'] for m in restored['messages']], ['player'])
        self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        error = self.api_error(f'/api/saves/{save_id}/advance', self.override(save_id, beat=1))
        self.assertIn('already advanced', error['error'])
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['save']['beat'], 2)
        self.assertEqual([m['kind'] for m in restored['messages']].count('ai'), 1)

    def test_draft_from_previous_beat_is_held_for_review(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.api(f'/api/saves/{save_id}/advance', self.override(save_id, beat=1))
        request = urllib.request.Request(self.base + f'/api/saves/{save_id}/messages', headers={'Content-Type': 'application/json'},
                                         data=json.dumps({'playerId': first, 'text': 'I drafted this earlier.', 'beat': 1}).encode())
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 409)
        error = json.loads(caught.exception.read().decode())
        self.assertEqual((error['code'], error['beat']), ('stale_beat', 2))
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual([m['kind'] for m in restored['messages']], ['player', 'ai'])
        self.assertFalse(restored['players'][0]['ready'])
        kept = self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'I drafted this earlier.', 'beat': 2})
        self.assertEqual(kept['messages'][-1]['body'], 'I drafted this earlier.')

    def play_long_history(self, save_id, player, beats=4, size=15000):
        for beat in range(beats):
            self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': str(beat) * size})
            self.api(f'/api/saves/{save_id}/advance', self.override(save_id))

    def test_context_preview_is_the_exact_provider_payload(self):
        save_id = self.ready_save('# Intro\n' + 'x' * ai.MODULE_CAP + '\n# Finale\nSecret ending.\n## Epilogue\n')
        preview = self.api(f'/api/saves/{save_id}/context')
        module = preview['report']['module']
        self.assertTrue(module['truncated'])
        self.assertEqual(module['cutSection'], '# Intro')
        self.assertEqual(module['omittedSections'], ['# Finale', '## Epilogue'])
        self.assertNotIn('Secret ending', preview['messages'][0]['content'])
        self.assertEqual(preview['report']['transcript']['omitted'], 0)
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertEqual(preview['messages'], ai.chat_messages(fake.context))

    # Exercises the manual summary path and omission reporting at the old 40k budget.
    @patch.object(server, 'AUTO_SUMMARIES', False)
    @patch.object(ai, 'TRANSCRIPT_CEILING', 40_000)
    def test_current_beat_is_never_trimmed_and_omissions_are_reported(self):
        save_id = self.ready_save()
        first, second = [p['id'] for p in self.api(f'/api/saves/{save_id}')['players']]
        self.play_long_history(save_id, first)
        self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'a' * 20000})
        self.api(f'/api/saves/{save_id}/messages', {'playerId': second, 'text': 'b' * 20000})
        self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'I keep watch.'})
        report = self.api(f'/api/saves/{save_id}/context')['report']['transcript']
        self.assertEqual(report['currentBeat'], 3)
        self.assertTrue(report['currentBeatOverBudget'])
        self.assertEqual(report['history'], 0)
        self.assertEqual(report['omitted'], 9)
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        self.assertEqual([m['body'] for m in fake.context['messages']], ['a' * 20000, 'b' * 20000, 'I keep watch.'])

    # Exercises the manual summary path and omission reporting at the old 40k budget.
    @patch.object(server, 'AUTO_SUMMARIES', False)
    @patch.object(ai, 'TRANSCRIPT_CEILING', 40_000)
    def test_summary_is_drafted_reviewed_saved_and_used(self):
        save_id = self.ready_save()
        first, second = [p['id'] for p in self.api(f'/api/saves/{save_id}')['players']]
        self.assertIn('no older history', self.api_error(f'/api/saves/{save_id}/summary-draft', {'playerId': first})['error'])
        self.play_long_history(save_id, first)
        before = self.api(f'/api/saves/{save_id}/context')
        self.assertGreater(before['report']['transcript']['omitted'], 0)
        draft = self.api(f'/api/saves/{save_id}/summary-draft', {'playerId': first})
        self.assertIsNone(draft['basedOn'])
        self.assertIn('Mock summary', draft['draft'])
        self.assertIsNone(self.api(f'/api/saves/{save_id}')['summary'])
        with patch.object(ai, 'current_provider', return_value=MeteredProvider()):
            self.api(f'/api/saves/{save_id}/summary-draft', {'playerId': first})
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            self.assertEqual([row[0] for row in conn.execute('SELECT purpose FROM ai_usage')], ['summary'])

        current = self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'Open beat.'})
        open_id = current['messages'][-1]['id']
        error = self.api_error(f'/api/saves/{save_id}/summaries', {'playerId': first, 'text': 'x', 'basedOn': None,
                                                                   'throughMessageId': open_id})
        self.assertIn('completed beats', error['error'])
        saved = self.api(f'/api/saves/{save_id}/summaries', {'playerId': second, 'text': 'The party crossed the moor.',
                                                             'basedOn': None, 'throughMessageId': draft['throughMessageId']})
        self.assertEqual(saved['summary']['player_character'], 'Ethereal')
        self.assertEqual(saved['summary']['through_message_id'], draft['throughMessageId'])
        stale = self.api_error(f'/api/saves/{save_id}/summaries', {'playerId': first, 'text': 'Again.', 'basedOn': None,
                                                                   'throughMessageId': draft['throughMessageId']})
        self.assertIn('Another summary', stale['error'])

        after = self.api(f'/api/saves/{save_id}/context')
        self.assertIn('The party crossed the moor.', after['messages'][0]['content'])
        self.assertEqual(after['report']['transcript']['summarized'],
                         len([m for m in saved['messages'] if m['id'] <= draft['throughMessageId']]))
        self.assertEqual(after['report']['transcript']['omitted'], 0)
        self.assertEqual(after['messages'][-1]['content'], 'George: Open beat.')

    def summary_rows(self):
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            return conn.execute('SELECT player_id,through_message_id,body FROM summaries ORDER BY id').fetchall()

    def play_without_memory(self, save_id, player, beats):
        # An older save that outgrew the budget before automatic summaries existed.
        with patch.object(server, 'AUTO_SUMMARIES', False):
            self.play_long_history(save_id, player, beats=beats)

    def wait_for_summary(self, count=1):
        for _ in range(100):
            if len(self.summary_rows()) >= count and not server.AUTO_SUMMARY:
                return self.summary_rows()
            threading.Event().wait(0.05)
        self.fail('No automatic summary was saved')

    def test_background_summary_condenses_after_narration_at_soft_limit(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_long_history(save_id, first, beats=3)
        rows = self.wait_for_summary()
        self.assertIsNone(rows[0][0])
        self.assertIn('Mock summary', rows[0][2])
        state = self.api(f'/api/saves/{save_id}')
        self.assertIsNone(state['summary']['player_id'])
        report = self.api(f'/api/saves/{save_id}/context')['report']['transcript']
        self.assertEqual(report['omitted'], 0)
        self.assertGreater(report['summarized'], 0)
        self.assertEqual(report['level'], 'ok')
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            self.assertIn('summary', [row[0] for row in conn.execute('SELECT purpose FROM ai_requests')])

    def test_background_summary_waits_for_soft_limit(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_long_history(save_id, first, beats=2)
        self.assertIsNone(server.schedule_summary(save_id))
        self.assertEqual(self.summary_rows(), [])
        self.assertEqual(self.api(f'/api/saves/{save_id}/context')['report']['transcript']['level'], 'ok')

    def test_advance_at_cap_summarizes_first_then_narrates_once(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        # Reproduce a table that outgrew the cap with no summary, as at Bloodspear Hold.
        with patch.object(server, 'schedule_summary'):
            self.play_without_memory(save_id, first, beats=4)
            before = self.api(f'/api/saves/{save_id}')
            self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'We press on.'})
            self.assertEqual(self.api(f'/api/saves/{save_id}/context')['report']['transcript']['level'], 'cap')
            fake = FakeProvider()
            real = ai.current_provider
            # The summary uses the mock provider; the narration is captured.
            with patch.object(ai, 'current_provider',
                              side_effect=lambda *a: fake if server.GENERATING.get(save_id) == 'advance' else real()):
                after = self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        self.assertEqual(len([m for m in after['messages'] if m['kind'] == 'ai']),
                         len([m for m in before['messages'] if m['kind'] == 'ai']) + 1)
        self.assertIsNone(after['summary']['player_id'])
        self.assertIn('Mock summary', fake.context['summary']['body'])
        self.assertEqual(fake.context['messages'][-1]['body'], 'We press on.')
        self.assertNotIn(save_id, server.GENERATING)

    def test_failed_summary_never_drops_chat_below_ceiling(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'), \
                patch.object(server, 'generate_summary', side_effect=ValueError('provider down')):
            self.play_without_memory(save_id, first, beats=4)
            self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'We press on.'})
            fake = FakeProvider()
            with patch.object(ai, 'current_provider', return_value=fake):
                self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        self.assertEqual(self.summary_rows(), [])
        self.assertEqual(self.api(f'/api/saves/{save_id}/context')['report']['transcript']['omitted'], 0)
        self.assertEqual(fake.context['messages'][-1]['body'], 'We press on.')
        self.assertIn('0' * 15000, [m['body'] for m in fake.context['messages']])
        self.assertNotIn(save_id, server.GENERATING)

    def test_failed_summary_past_ceiling_waits_and_keeps_state(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'), \
                patch.object(server, 'generate_summary', side_effect=ValueError('provider down')), \
                patch.object(ai, 'TRANSCRIPT_CEILING', 60_000):
            self.play_without_memory(save_id, first, beats=4)
            before = self.api(f'/api/saves/{save_id}')
            error = self.api_error(f'/api/saves/{save_id}/advance', self.override(save_id))
        self.assertIn('Nothing was lost', error['error'])
        after = self.api(f'/api/saves/{save_id}')
        self.assertEqual(after['save']['beat'], before['save']['beat'])
        self.assertEqual(len(after['messages']), len(before['messages']))
        self.assertEqual([p['ready'] for p in after['players']], [p['ready'] for p in before['players']])
        self.assertNotIn(save_id, server.GENERATING)

    def test_large_backlog_takes_several_summaries_before_narration(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_without_memory(save_id, first, beats=6)
        # Each summary request is bounded, so this backlog needs more than one.
        with patch.object(ai, 'SUMMARY_INPUT_CAP', 16_000), patch.object(server, 'schedule_summary'):
            fake = FakeProvider()
            real = ai.current_provider
            with patch.object(ai, 'current_provider',
                              side_effect=lambda *a: fake if server.GENERATING.get(save_id) == 'advance' else real()):
                self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        self.assertGreaterEqual(len(self.summary_rows()), 2)
        self.assertEqual(self.api(f'/api/saves/{save_id}/context')['report']['transcript']['omitted'], 0)
        self.assertIsNotNone(fake.context)

    def test_partial_catch_up_never_narrates_with_chat_left_out(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_without_memory(save_id, first, beats=6)
        before = self.api(f'/api/saves/{save_id}')
        with patch.object(ai, 'SUMMARY_INPUT_CAP', 16_000), patch.object(server, 'AUTO_SUMMARY_ROUNDS', 1), \
                patch.object(ai, 'TRANSCRIPT_CEILING', 70_000), patch.object(server, 'schedule_summary'):
            error = self.api_error(f'/api/saves/{save_id}/advance', self.override(save_id))
        # The one summary that ran succeeded, but chat would still have been dropped.
        self.assertEqual(len(self.summary_rows()), 1)
        self.assertIn('Nothing was lost', error['error'])
        self.assertEqual(self.api(f'/api/saves/{save_id}')['save']['beat'], before['save']['beat'])
        self.assertNotIn(save_id, server.GENERATING)

    def test_advance_that_would_be_rejected_does_not_summarize(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'):
            self.play_without_memory(save_id, first, beats=4)
            beat = self.api(f'/api/saves/{save_id}')['save']['beat']
            error = self.api_error(f'/api/saves/{save_id}/advance', {'beat': beat})
        self.assertIn('Ready', error['error'])
        self.assertEqual(self.summary_rows(), [])

    def test_automatic_summary_never_overwrites_a_newer_pilot_summary(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'):
            self.play_long_history(save_id, first, beats=3)
        state = self.api(f'/api/saves/{save_id}')
        history, _ = ai.split_beat(state['messages'])

        def pilot_wins(*args):
            self.api(f'/api/saves/{save_id}/summaries', {'playerId': first, 'text': 'Pilot correction.',
                                                         'basedOn': None, 'throughMessageId': history[0]['id']})
            return 'Stale automatic summary.'
        with patch.object(server, 'generate_summary', side_effect=pilot_wins):
            self.assertFalse(server.summarize_now(save_id, ai.TRANSCRIPT_SOFT))
        self.assertEqual([row[2] for row in self.summary_rows()], ['Pilot correction.'])
        self.assertNotIn(save_id, server.AUTO_SUMMARY)

    def test_automatic_summary_records_facts_for_players_and_the_ai_dm(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_long_history(save_id, first, beats=3)
        self.wait_for_summary()
        state = self.api(f'/api/saves/{save_id}')
        self.assertEqual(len(state['facts']), 1)
        fact = state['facts'][0]
        self.assertEqual((fact['category'], fact['status'], fact['locked']), ('hook', 'open', 0))
        self.assertNotIn('tableforge-facts', state['summary']['body'])
        preview = self.api(f'/api/saves/{save_id}/context')
        self.assertIn('Established facts from play', preview['messages'][0]['content'])
        self.assertIn(fact['body'], preview['messages'][0]['content'])
        self.assertEqual(preview['report']['facts'], {'open': 1})

    def test_facts_route_is_pilot_only_locked_and_revision_checked(self):
        save_id = self.ready_save()
        first, second = [p['id'] for p in self.api(f'/api/saves/{save_id}')['players']]
        add = {'playerId': first, 'action': 'add', 'category': 'promise',
               'body': 'Viktor owes George safe passage.', 'mutationId': 'add-1'}
        self.assertIn('Pilot Mode', self.api_error(f'/api/saves/{save_id}/facts', add)['error'])
        state = self.api(f'/api/saves/{save_id}/facts', {**add, 'pilot': True})
        fact = state['facts'][0]
        self.assertEqual((fact['locked'], fact['created_by']), (1, first))
        edited = self.api(f'/api/saves/{save_id}/facts', {'playerId': second, 'pilot': True, 'action': 'edit',
                                                          'id': fact['id'], 'revision': fact['revision'],
                                                          'body': 'Viktor promised George safe passage.', 'mutationId': 'edit-1'})
        self.assertEqual(edited['facts'][0]['updated_by'], second)
        request = urllib.request.Request(self.base + f'/api/saves/{save_id}/facts', data=json.dumps({
            'playerId': first, 'pilot': True, 'action': 'resolve', 'id': fact['id'],
            'revision': fact['revision'], 'mutationId': 'resolve-1'}).encode(), headers={'Content-Type': 'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 409)
        self.assertEqual(json.loads(caught.exception.read())['code'], 'fact_conflict')

    def test_facts_from_a_summary_that_lost_its_race_are_discarded(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'):
            self.play_long_history(save_id, first, beats=3)
        history, _ = ai.split_beat(self.api(f'/api/saves/{save_id}')['messages'])

        def pilot_wins(*args):
            self.api(f'/api/saves/{save_id}/summaries', {'playerId': first, 'text': 'Pilot correction.',
                                                         'basedOn': None, 'throughMessageId': history[0]['id']})
            return 'Stale.\n```tableforge-facts\n{"add":[{"category":"hook","text":"Stale fact."}]}\n```'
        with patch.object(server, 'generate_summary', side_effect=pilot_wins):
            self.assertFalse(server.summarize_now(save_id, ai.TRANSCRIPT_SOFT))
        self.assertEqual(self.api(f'/api/saves/{save_id}')['facts'], [])

    def chapter_api(self, save_id, player, **payload):
        return self.api(f'/api/saves/{save_id}/chapters', {'playerId': player, 'pilot': True, **payload})

    def wait_for_recap(self, save_id, index=0):
        for _ in range(100):
            listed = self.api(f'/api/saves/{save_id}')['chapters']
            if listed[index]['recap'] and not server.AUTO_SUMMARY:
                return listed
            threading.Event().wait(0.05)
        self.fail('No chapter recap was saved')

    def test_pilot_ends_a_chapter_and_its_recap_replaces_its_chat(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'):
            self.play_long_history(save_id, first, beats=2, size=2000)
        self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'We head for the warrens.'})
        state = self.api(f'/api/saves/{save_id}')
        last_narration = [m['id'] for m in state['messages'] if m['kind'] == 'ai'][-1]
        self.assertEqual([(c['number'], c['title']) for c in state['chapters']], [(1, 'Chapter 1')])
        ended = self.chapter_api(save_id, first, action='end', number=1, title='The Warrens')
        self.assertEqual([(c['number'], c['title'], c['ended_through']) for c in ended['chapters']],
                         [(1, 'Chapter 1', last_narration), (2, 'The Warrens', None)])
        listed = self.wait_for_recap(save_id)
        self.assertIn('Mock recap of Chapter 1', listed[0]['recap'])
        self.assertIsNone(listed[0]['recap_by'])
        preview = self.api(f'/api/saves/{save_id}/context')
        system = preview['messages'][0]['content']
        self.assertIn('Story so far, by finished chapter', system)
        self.assertIn('Current chapter: Chapter 2: The Warrens', system)
        # Chapter 1's chat is covered by its recap; the open beat belongs to Chapter 2.
        self.assertEqual([m['content'] for m in preview['messages'][1:]], ['George: We head for the warrens.'])
        self.assertEqual(preview['report']['transcript']['summarized'],
                         len([m for m in state['messages'] if m['id'] <= last_narration]))
        self.assertEqual(preview['report']['chapters'], {'recapped': 1, 'pendingRecap': False})

    def test_ending_a_chapter_is_pilot_only_and_guarded(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.assertIn('no completed play', self.api_error(f'/api/saves/{save_id}/chapters', {
            'playerId': first, 'pilot': True, 'action': 'end', 'number': 1})['error'])
        with patch.object(server, 'schedule_summary'):
            self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
            self.assertIn('Pilot Mode', self.api_error(f'/api/saves/{save_id}/chapters', {
                'playerId': first, 'action': 'end', 'number': 1})['error'])
            self.chapter_api(save_id, first, action='end', number=1)
            # A second click for the same chapter must not end the next one too.
            self.assertIn('already ended', self.api_error(f'/api/saves/{save_id}/chapters', {
                'playerId': first, 'pilot': True, 'action': 'end', 'number': 1})['error'])
            self.api(f'/api/saves/{save_id}/mode', {'mode': 'combat', 'playerId': first})
            self.assertIn('Finish the fight', self.api_error(f'/api/saves/{save_id}/chapters', {
                'playerId': first, 'pilot': True, 'action': 'end', 'number': 2})['error'])

    def test_ai_dm_suggests_a_chapter_break_that_a_pilot_confirms_or_dismisses(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        fake = FakeProvider('The chief falls and the camp goes quiet.\n[Chapter: The Long Road Home]')
        with patch.object(server, 'schedule_summary'), patch.object(ai, 'current_provider', return_value=fake):
            state = self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        self.assertEqual(state['messages'][-1]['body'], 'The chief falls and the camp goes quiet.')
        self.assertEqual(state['chapterSuggestion']['title'], 'The Long Road Home')
        self.assertEqual(state['chapterSuggestion']['number'], 2)
        self.assertIn('[Chapter: Short title', ai.chat_messages(fake.context)[0]['content'])
        dismissed = self.chapter_api(save_id, first, action='dismiss')
        self.assertIsNone(dismissed['chapterSuggestion'])
        self.assertEqual(len(dismissed['chapters']), 1)
        with patch.object(server, 'schedule_summary'), patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
            accepted = self.chapter_api(save_id, first, action='end', number=1,
                                        title='The Long Road Home', source='suggestion')
        self.assertEqual(accepted['chapters'][-1]['title'], 'The Long Road Home')
        self.assertEqual(accepted['chapters'][0]['closed_source'], 'suggestion')
        self.assertIsNone(accepted['chapterSuggestion'])

    def test_pilot_recap_edit_wins_over_a_late_automatic_recap(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(server, 'schedule_summary'):
            self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
            self.chapter_api(save_id, first, action='end', number=1)
        closed = self.api(f'/api/saves/{save_id}')['chapters'][0]

        def pilot_first(*args):
            with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
                conn.execute("UPDATE chapters SET recap='Pilot recap.',recap_by=?,revision=revision+1 WHERE id=?",
                             (first, closed['id']))
                conn.commit()
            return 'Late automatic recap.'
        with patch.object(server, 'generate_summary', side_effect=pilot_first):
            self.assertFalse(server.summarize_now(save_id, ai.TRANSCRIPT_SOFT))
        listed = self.api(f'/api/saves/{save_id}')['chapters']
        self.assertEqual(listed[0]['recap'], 'Pilot recap.')
        edited = self.chapter_api(save_id, first, action='recap', chapterId=closed['id'],
                                  revision=listed[0]['revision'], recap='Pilot recap, corrected.')
        self.assertEqual(edited['chapters'][0]['recap'], 'Pilot recap, corrected.')
        self.assertIn('changed since', self.api_error(f'/api/saves/{save_id}/chapters', {
            'playerId': first, 'pilot': True, 'action': 'recap', 'chapterId': closed['id'],
            'revision': listed[0]['revision'], 'recap': 'Stale.'})['error'])

    @patch.object(server, 'AUTO_SUMMARIES', False)
    def test_combat_reports_stay_verbatim_until_a_summary_covers_them(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_long_history(save_id, first, beats=4, size=12000)
        state = self.api(f'/api/saves/{save_id}')
        narrations = [m for m in state['messages'] if m['kind'] == 'ai']
        early, late = narrations[1], narrations[-1]
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            session = conn.execute('SELECT id FROM sessions WHERE save_id=?', (save_id,)).fetchone()[0]
            # Seven fights: more than the old latest-five window.
            for number in range(7):
                stamp = early['created_at'] if number < 3 else late['created_at']
                conn.execute("INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) "
                             "VALUES (?,?,?,'combat_outcome',?,?)", (save_id, session, first, f'FIGHT-{number} ended.', stamp))
            conn.commit()
        before = self.api(f'/api/saves/{save_id}/context')
        self.assertEqual(before['report']['combatOutcomes'], {'total': 7, 'sent': 7, 'summarized': 0, 'omitted': 0})
        self.assertIn('FIGHT-0 ended.', before['messages'][0]['content'])

        fake = FakeProvider('Summary text.')
        with patch.object(ai, 'current_provider', return_value=fake):
            draft = self.api(f'/api/saves/{save_id}/summary-draft', {'playerId': first})
        # The summary request carries the fights in its stretch so it can fold them in.
        self.assertIn('FIGHT-0 ended.', ai.chat_messages(fake.context)[1]['content'])
        self.api(f'/api/saves/{save_id}/summaries', {
            'playerId': first, 'text': 'The first three fights went well.', 'basedOn': draft['basedOn'],
            'throughMessageId': draft['throughMessageId'], 'draftRequestId': draft['draftRequestId'],
        })
        after = self.api(f'/api/saves/{save_id}/context')
        self.assertEqual(after['report']['combatOutcomes'], {'total': 7, 'sent': 4, 'summarized': 3, 'omitted': 0})
        system = after['messages'][0]['content']
        self.assertNotIn('FIGHT-0 ended.', system)
        self.assertIn('FIGHT-6 ended.', system)

        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            conn.execute("INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) "
                         "VALUES (?,?,?,'combat_correction',?,?)",
                         (save_id, session, first, 'Correction: FIGHT-0 left the boss alive.', late['created_at']))
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (late['created_at'], save_id))
            conn.commit()
        # A correction to an already-summarized fight still reaches the AI-DM.
        corrected = self.api(f'/api/saves/{save_id}/context')['messages'][0]['content']
        self.assertIn('Correction: FIGHT-0 left the boss alive.', corrected)

    def test_legacy_summary_drops_no_reports_until_the_new_request_receives_them(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_long_history(save_id, first, beats=5, size=12000)
        state = self.api(f'/api/saves/{save_id}')
        early, cutoff, later, *_ = [m for m in state['messages'] if m['kind'] == 'ai']
        outcome = 'LEGACY FIGHT: the party drove off the ogre.'
        correction = 'LEGACY CORRECTION: the ogre took the key.'
        added_later = 'LATE CORRECTION: the key was a decoy.'
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            session = conn.execute('SELECT id FROM sessions WHERE save_id=?', (save_id,)).fetchone()[0]
            for kind, body, stamp in [('combat_outcome', outcome, early['created_at']),
                                      ('combat_correction', correction, later['created_at'])]:
                conn.execute('''INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at)
                                VALUES (?,?,?,?,?,?)''', (save_id, session, first, kind, body, stamp))
            conn.execute('''INSERT INTO summaries (save_id,through_message_id,body,created_at)
                            VALUES (?,?,?,?)''', (save_id, cutoff['id'], 'Legacy summary.', cutoff['created_at']))
            conn.commit()

        before = self.api(f'/api/saves/{save_id}/context')['messages'][0]['content']
        self.assertIn(outcome, before)
        self.assertIn(correction, before)
        fake = FakeProvider('The ogre escaped with the key.')
        with patch.object(ai, 'current_provider', return_value=fake):
            draft = self.api(f'/api/saves/{save_id}/summary-draft', {'playerId': first})
        prompt = ai.chat_messages(fake.context)[1]['content']
        self.assertIn(outcome, prompt)
        self.assertIn(correction, prompt)

        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            # Same timestamp as the correction sent to the provider. The ID must still differ.
            conn.execute('''INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at)
                            VALUES (?,?,?,'combat_correction',?,?)''',
                         (save_id, session, first, added_later, later['created_at']))
            conn.commit()
        self.api(f'/api/saves/{save_id}/summaries', {
            'playerId': first, 'text': draft['draft'], 'basedOn': draft['basedOn'],
            'throughMessageId': draft['throughMessageId'], 'draftRequestId': draft['draftRequestId'],
        })
        after = self.api(f'/api/saves/{save_id}/context')['messages'][0]['content']
        self.assertNotIn(outcome, after)
        self.assertNotIn(correction, after)
        self.assertIn(added_later, after)
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            reports = conn.execute("SELECT body FROM session_events WHERE kind IN ('combat_outcome','combat_correction') "
                                   "AND save_id=? ORDER BY id", (save_id,)).fetchall()
        self.assertEqual(reports, [(outcome,), (correction,), (added_later,)])

    FOCUSED_MODULE = """# Well Job
Always-known premise.

## Running notes
The bell clock rings.

## Hook

### Player Briefing (read aloud)
Sybil hires you.

### DM Secrets (never read aloud)
The robbers are hostages.

## Approach & arrival
The road to the graveyard.

## Areas

### Area 1: Gate  *(entrance)*
Gate text.

### Area 2: Hall  *(breather)*
Hall text.

### Area 3: Stage  *(boss)*
Stage text.

## Stat blocks

### Muxus (CR 15)
Muxus block.

### Flyman (CR 7)
Flyman block.
"""
    FOCUSED_RUN_DATA = {'title': 'Well Job', 'rooms': [
        {'roomNumber': 1, 'beat': 'entrance', 'connectsTo': [2], 'encounter': {'monsters': []}},
        {'roomNumber': 2, 'beat': 'breather', 'connectsTo': [1, 3], 'encounter': {'monsters': []}},
        {'roomNumber': 3, 'beat': 'boss', 'connectsTo': [2], 'encounter': {'monsters': ['Muxus', '2 Flyman']}}]}

    def focused_save(self, module=None, run_data=None):
        cartridge = self.cartridge_zip({'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                                                     'title': 'Well Job', 'resources': {}}),
                                        'module.md': module if module is not None else self.FOCUSED_MODULE,
                                        'run-data.json': json.dumps(run_data if run_data is not None else self.FOCUSED_RUN_DATA)})
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [{'name': 'A', 'character': 'Alice'}]})
        return save['save']['id'], save['players'][0]['id']

    def test_action_retrieval_matches_preview_and_expires_with_beat(self):
        from test_module_context import MODULE, ROOMS
        save_id, player = self.focused_save(MODULE, {'rooms': ROOMS})
        self.api(f'/api/saves/{save_id}/location', {'playerId': player, 'location': 5})
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'I read the prompt-book.', 'autoReady': True})
        preview = self.api(f'/api/saves/{save_id}/context')
        fake = FakeProvider('You study the book. [Location: Area 5]')
        with patch.object(ai, 'current_provider', return_value=fake):
            advanced = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertEqual(preview['messages'], ai.chat_messages(fake.context))
        self.assertIn('EXACT MUXUS LAIR ACTIONS', fake.context['module'])
        self.assertNotIn('OBSERVATORY SECRET', fake.context['module'])
        self.assertEqual(advanced['save']['location'], 5)
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'I wait quietly.'})
        next_context = ai.build_context(self.api(f'/api/saves/{save_id}'), self.path)
        self.assertNotIn('EXACT MUXUS LAIR ACTIONS', next_context['module'])
        self.assertIn('I read the prompt-book.', [m['body'] for m in next_context['messages']])

    def test_remote_pilot_question_retrieves_stat_block_without_table_changes(self):
        from test_module_context import MODULE, ROOMS
        save_id, player = self.focused_save(MODULE, {'rooms': ROOMS})
        before = self.api(f'/api/saves/{save_id}/location', {'playerId': player, 'location': 1})
        fake = FakeProvider('Those are the available lair actions.')
        with patch.object(ai, 'current_provider', return_value=fake):
            after = self.api(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': player, 'text': "What are Muxus's lair actions?"})
        self.assertIn('EXACT MUXUS LAIR ACTIONS', fake.context['module'])
        self.assertNotIn('OBSERVATORY SECRET', fake.context['module'])
        self.assertEqual(after['save']['location'], 1)
        self.assertEqual(after['save']['beat'], before['save']['beat'])
        self.assertEqual(after['messages'], before['messages'])
        self.assertEqual([p['ready'] for p in after['players']], [p['ready'] for p in before['players']])

    def test_followup_uses_immediate_narration_for_retrieval(self):
        from test_module_context import MODULE, ROOMS
        save_id, player = self.focused_save(MODULE, {'rooms': ROOMS})
        self.api(f'/api/saves/{save_id}/location', {'playerId': player, 'location': 5})
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'Look around.', 'autoReady': True})
        fake = FakeProvider('The prompt-book lies open on the chair. [Location: Area 5]')
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'I read it.'})
        context = ai.build_context(self.api(f'/api/saves/{save_id}'), self.path)
        self.assertIn('EXACT MUXUS LAIR ACTIONS', context['module'])
        self.assertTrue(any('preceding reply' in s['reason'] for s in context['report']['module']['included']))

    def test_focused_context_follows_ai_dm_location_marker(self):
        save_id, player = self.focused_save()
        preview = self.api(f'/api/saves/{save_id}/context')
        module = preview['report']['module']
        self.assertEqual((module['mode'], module['location']), ('focused', None))
        system = preview['messages'][0]['content']
        for text in ('Always-known premise', 'bell clock', 'hostages', 'Sybil hires you', 'road to the graveyard', 'Gate text'):
            self.assertIn(text, system)
        for text in ('Hall text', 'Stage text', 'Muxus block'):
            self.assertNotIn(text, system)
        self.assertIn('[Location: Area N]', system)
        self.assertEqual([item['label'] for item in preview['report']['locations']],
                         ['Approach (not yet at the site)', 'Area 1: Gate', 'Area 2: Hall', 'Area 3: Stage'])

        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'We go in.', 'autoReady': True})
        with patch.object(ai, 'current_provider', return_value=FakeProvider('You pass the gate into the hall.\n\n[Location: Area 2]')):
            advanced = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertEqual(advanced['messages'][-1]['body'], 'You pass the gate into the hall.')
        self.assertEqual(advanced['save']['location'], 2)
        event = [e for e in advanced['events'] if e['kind'] == 'location'][-1]
        self.assertEqual((event['player_id'], json.loads(event['body'])), (None, {'location': 2, 'source': 'ai-dm'}))

        system = self.api(f'/api/saves/{save_id}/context')['messages'][0]['content']
        for text in ('Gate text', 'Hall text', 'Stage text', 'Muxus block', 'Flyman block', 'bell clock'):
            self.assertIn(text, system)
        self.assertNotIn('Sybil hires you', system)

        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'Wait.', 'autoReady': True})
        with patch.object(ai, 'current_provider', return_value=FakeProvider('Nothing moves. [Location: Area 9]')):
            advanced = self.api(f'/api/saves/{save_id}/advance', {'beat': 2})
        self.assertEqual(advanced['messages'][-1]['body'], 'Nothing moves.')
        self.assertEqual(advanced['save']['location'], 2)

    def test_pilot_corrects_location(self):
        save_id, player = self.focused_save()
        moved = self.api(f'/api/saves/{save_id}/location', {'playerId': player, 'location': 3})
        self.assertEqual(moved['save']['location'], 3)
        event = [e for e in moved['events'] if e['kind'] == 'location'][-1]
        self.assertEqual((event['player_id'], json.loads(event['body'])['source']), (player, 'pilot'))
        for bad in (7, '3'):
            self.assertIn('Choose a location', self.api_error(f'/api/saves/{save_id}/location',
                                                              {'playerId': player, 'location': bad})['error'])
        preview = self.api(f'/api/saves/{save_id}/context')
        self.assertIn('Muxus block', preview['messages'][0]['content'])
        self.assertNotIn('Gate text', preview['messages'][0]['content'])
        back = self.api(f'/api/saves/{save_id}/location', {'playerId': player, 'location': None})
        self.assertIsNone(back['save']['location'])

    def test_module_count_never_exceeds_the_module(self):
        # A module small enough to send whole: the focus notes push the sent text past the module's length.
        save_id, _ = self.focused_save()
        module = self.api(f'/api/saves/{save_id}/context')['report']['module']
        self.assertGreater(module['sentChars'], module['fullChars'])
        self.assertEqual(module['moduleChars'], sum(part['chars'] for part in module['included']))
        self.assertLessEqual(module['moduleChars'], module['fullChars'])

    def test_mock_ai_dm_keeps_location_and_hides_marker(self):
        save_id, player = self.focused_save()
        self.api(f'/api/saves/{save_id}/location', {'playerId': player, 'location': 1})
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'Look around.', 'autoReady': True})
        advanced = self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertNotIn('[Location', advanced['messages'][-1]['body'])
        self.assertEqual(advanced['save']['location'], 1)

    def test_unstructured_run_data_sends_full_module(self):
        save_id = self.ready_save('# Test adventure\n\n## Areas\n\n### Area 1: Gate\nGate text.')
        preview = self.api(f'/api/saves/{save_id}/context')
        self.assertEqual(preview['report']['module']['mode'], 'full')
        self.assertIn('Gate text', preview['messages'][0]['content'])
        self.assertNotIn('[Location:', preview['messages'][0]['content'])

    def test_manifest_paths_and_saved_bindings(self):
        manifest = {'format': 'tableforge-adventure', 'formatVersion': 1,
                    'title': 'Manifest Adventure',
                    'resources': {'module': 'text/story.md', 'runData': 'data/adventure.json',
                                  'castMarkdown': 'notes/people.md'}}
        cartridge = self.cartridge_zip({
            'adventure/manifest.json': json.dumps(manifest),
            'adventure/text/story.md': '# Manifest story',
            'adventure/data/adventure.json': '{"title":"Ignored in favor of manifest"}',
            'adventure/notes/people.md': 'The cast',
        })
        self.assertEqual(cartridge['missing'], [])
        self.assertEqual(cartridge['invalid'], {})
        self.assertEqual(cartridge['resources']['module.md'], 'adventure/text/story.md')
        self.assertEqual(cartridge['resources']['cast.md'], 'adventure/notes/people.md')
        save = self.api('/api/saves', {'cartridgeId':cartridge['id'], 'resources':cartridge['resources'],
                                      'players':[{'name':'Dan','character':'George'}]})
        restored = self.api(f"/api/saves/{save['save']['id']}")
        self.assertEqual(restored['cartridge']['resources'], cartridge['resources'])
        self.assertEqual(restored['cartridge']['title'], 'Manifest Adventure')
        self.assertIn('# Manifest story', ai.build_context(restored, self.path)['module'])

    def test_cartridge_suggests_stage2_party_for_adventure_setup(self):
        manifest = {'format': 'tableforge-adventure', 'formatVersion': 1,
                    'title': 'Roster Adventure', 'resources': {}}
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps(manifest),
            'module.md': '# Roster adventure',
            'run-data.json': json.dumps({'adventureName': 'Roster Adventure', 'party': [
                {'name': 'Viktor', 'class': 'Paladin'}, {'name': 'Ethereal', 'class': 'Druid'}]}),
        })
        self.assertEqual(cartridge['setupPlayers'], [
            {'player': '', 'character': 'Viktor'}, {'player': '', 'character': 'Ethereal'}])

    def test_optional_stage2_resources_reach_ai_context(self):
        manifest = {'format': 'tableforge-adventure', 'formatVersion': 1,
                    'title': 'Companion Files', 'resources': {'cast': 'cast.json', 'scenes': 'scenes.json'}}
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps(manifest),
            'module.md': '# Companion Files',
            'run-data.json': json.dumps({'adventureName': 'Companion Files'}),
            'cast.json': json.dumps({'cast': [{'name': 'Sybil', 'role': 'patron'}]}),
            'scenes.json': json.dumps({'scenes': [{'roomNumber': 1, 'reveal1': 'The bell moves'}]}),
        })
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'],
            'players': [{'name': 'Dan', 'character': 'George'}]})
        preview = self.api(f"/api/saves/{save['save']['id']}/context")
        prompt = preview['messages'][0]['content']
        self.assertIn('cast.json (authored reference', prompt)
        self.assertIn('Sybil', prompt)
        self.assertIn('scenes.json (authored reference', prompt)
        self.assertIn('The bell moves', prompt)

    def test_room_heading_mismatch_warns_without_blocking_setup(self):
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                         'title': 'Mismatch', 'resources': {}}),
            'module.md': '# Mismatch\n\n## Somewhere Else\nText',
            'run-data.json': json.dumps({'adventureName': 'Mismatch',
                                         'rooms': [{'roomNumber': 3, 'connectsTo': []}]}),
        })
        self.assertEqual(cartridge['missing'], [])
        self.assertEqual(cartridge['invalid'], {})
        self.assertIn('room', cartridge['warnings']['module.md'].lower())

    def test_cartridge_asset_stays_hidden_until_pilot_reveals_it(self):
        manifest = {'format': 'tableforge-adventure', 'formatVersion': 1, 'title': 'Mapped Adventure',
                    'resources': {}, 'assets': [{'path': 'assets/map.png', 'mediaType': 'image/png'}]}
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps(manifest), 'module.md': '# Mapped Adventure',
            'run-data.json': json.dumps({'adventureName': 'Mapped Adventure'}),
            'assets/map.png': b'\x89PNG\r\n\x1a\nmap bytes',
        })
        self.assertEqual(cartridge['assets'][0]['path'], 'assets/map.png')
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'],
            'players': [{'name': 'Dan', 'character': 'George'}]})
        save_id, player = save['save']['id'], save['players'][0]['id']
        self.assertEqual(self.api(f'/api/saves/{save_id}/assets?playerId={player}')['assets'], [])
        pilot_assets = self.api(f'/api/saves/{save_id}/assets?playerId={player}&pilot=true')['assets']
        asset = pilot_assets[0]
        self.assertFalse(asset['revealed'])
        self.api(f"/api/saves/{save_id}/assets/{asset['id']}/reveal",
                 {'playerId': player, 'pilot': True})
        visible = self.api(f'/api/saves/{save_id}/assets?playerId={player}')['assets']
        self.assertTrue(visible[0]['revealed'])
        with urllib.request.urlopen(self.base + visible[0]['url']) as response:
            self.assertEqual(response.headers['Content-Type'], 'image/png')
            self.assertEqual(response.read(), b'\x89PNG\r\n\x1a\nmap bytes')

    def test_manual_correction_is_per_save_and_server_validated(self):
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format':'tableforge-adventure','formatVersion':1,
                'title':'Binding Adventure','resources':{}}),
            'module.md': '# Original module', 'run-data.json': '{"title":"Original"}',
            'alternate.md': '# Corrected module', 'alternate.json': '{"title":"Corrected"}',
        })
        bindings = dict(cartridge['resources'])
        bindings['module.md'] = 'alternate.md'
        bindings['run-data.json'] = 'alternate.json'
        preview = self.api(f"/api/cartridges/{cartridge['id']}/validate", {'resources':bindings})
        self.assertEqual(preview['title'], 'Binding Adventure')
        self.assertEqual(preview['invalid'], {})

        invalid = dict(bindings, **{'module.md': '../outside.md'})
        error = self.api_error('/api/saves', {'cartridgeId':cartridge['id'], 'resources':invalid,
                                              'players':[{'name':'A','character':'B'}]})
        self.assertIn('Invalid cartridge bindings', error['error'])
        self.assertEqual(self.api('/api/saves')['saves'], [])

        corrected = self.api('/api/saves', {'cartridgeId':cartridge['id'], 'resources':bindings,
                                            'players':[{'name':'A','character':'B'}]})
        original = self.api('/api/saves', {'cartridgeId':cartridge['id'], 'resources':cartridge['resources'],
                                           'players':[{'name':'C','character':'D'}]})
        corrected_state = self.api(f"/api/saves/{corrected['save']['id']}")
        original_state = self.api(f"/api/saves/{original['save']['id']}")
        self.assertEqual(corrected_state['cartridge']['title'], 'Binding Adventure')
        self.assertEqual(original_state['cartridge']['title'], 'Binding Adventure')
        self.assertIn('# Corrected module', ai.build_context(corrected_state, self.path)['module'])
        self.assertIn('# Original module', ai.build_context(original_state, self.path)['module'])

    def test_invalid_content_can_be_corrected_before_save(self):
        cartridge = self.api('/api/cartridges', {'kind':'files', 'files':[
            {'name':'Adventure/manifest.json', 'data':base64.b64encode(json.dumps({'format':'tableforge-adventure',
                'formatVersion':1,'title':'Good Adventure','resources':{}}).encode()).decode()},
            {'name':'Adventure/module.md', 'data':base64.b64encode(b'# Good module').decode()},
            {'name':'Adventure/run-data.json', 'data':base64.b64encode(b'{broken').decode()},
            {'name':'Adventure/good.json', 'data':base64.b64encode(b'{"title":"Good"}').decode()},
            {'name': STAGE3_NAME, 'data': base64.b64encode(STAGE3_TEXT.encode()).decode()},
        ]})
        self.assertIn('run-data.json', cartridge['invalid'])
        error = self.api_error('/api/saves', {'cartridgeId':cartridge['id'], 'resources':cartridge['resources'],
                                              'players':[{'name':'A','character':'B'}]})
        self.assertIn('run-data.json', error['error'])
        bindings = dict(cartridge['resources'], **{'run-data.json':'Adventure/good.json'})
        preview = self.api(f"/api/cartridges/{cartridge['id']}/validate", {'resources':bindings})
        self.assertEqual(preview['title'], 'Good Adventure')
        save = self.api('/api/saves', {'cartridgeId':cartridge['id'], 'resources':bindings,
                                      'players':[{'name':'A','character':'B'}]})
        self.assertEqual(save['cartridge']['resources']['run-data.json'], 'Adventure/good.json')

    def test_bad_manifest_and_unsafe_zip_are_rejected(self):
        for manifest in ('{broken', json.dumps({'format':'tableforge-adventure','formatVersion':2,'resources':{}})):
            with self.subTest(manifest=manifest):
                with self.assertRaises(urllib.error.HTTPError):
                    self.cartridge_zip({'manifest.json':manifest, 'module.md':'# A', 'run-data.json':'{}'})
        with self.assertRaises(urllib.error.HTTPError):
            self.cartridge_zip({'../outside.md':'# A'})

    def test_session_checkpoint_and_restart(self):
        save_id = self.ready_save()
        original = self.api(f'/api/saves/{save_id}')
        player_id = original['players'][0]['id']
        self.assertEqual(len(original['sessions']), 1)
        self.assertIsNone(original['sessions'][0]['ended_at'])
        server.initialize()  # Opening the database after a crash must keep the same session.
        self.assertEqual(len(self.api(f'/api/saves/{save_id}')['sessions']), 1)
        self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        ended = self.api(f'/api/saves/{save_id}/end-session', {'playerId': player_id, 'note': 'At the well.'})
        self.assertEqual(ended['checkpoint']['beat'], 2)
        self.assertEqual(ended['checkpoint']['note'], 'At the well.')
        self.assertEqual(ended['checkpoint']['last_message_id'], ended['messages'][-1]['id'])
        self.assertEqual(ended['sessions'][0]['ended_by'], player_id)
        self.assertTrue(ended['sessions'][0]['ended_at'])
        self.assertIn('Start the next session', self.api_error(f'/api/saves/{save_id}/messages',
            {'playerId': player_id, 'text': 'Hello'})['error'])
        self.assertTrue(self.api('/api/saves')['saves'][0]['session_ended_at'])
        server.initialize()
        self.assertEqual(len(self.api(f'/api/saves/{save_id}')['sessions']), 1)
        resumed = self.api(f'/api/saves/{save_id}/start-session', {'playerId': player_id})
        self.assertEqual([session['number'] for session in resumed['sessions']], [1, 2])
        self.assertIsNone(resumed['sessions'][-1]['ended_at'])
        self.assertFalse(any(p['ready'] for p in resumed['players']))
        self.api(f'/api/saves/{save_id}/start-session', {'playerId': player_id})
        self.assertEqual(len(self.api(f'/api/saves/{save_id}')['sessions']), 2)
        context = ai.build_context(self.api(f'/api/saves/{save_id}'), self.path)
        self.assertEqual(context['checkpoint']['note'], 'At the well.')
        self.assertIn('At the well.', ai.chat_messages(context)[0]['content'])

    def test_combat_outcome_is_append_only_and_used_by_ai(self):
        save_id = self.ready_save()
        player_id = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        combat = self.api(f'/api/saves/{save_id}/mode', {'mode': 'combat', 'playerId': player_id})
        self.assertEqual(combat['save']['mode'], 'combat')
        self.assertEqual(combat['events'][-1]['kind'], 'combat_started')
        self.assertIn('Record a combat outcome', self.api_error(f'/api/saves/{save_id}/mode',
            {'mode': 'normal'})['error'])
        combat = self.api(f'/api/saves/{save_id}/combat-report', {
            'playerId': player_id, 'handoffId': combat['combat']['id'], 'action': 'claim',
            'revision': 0, 'editorToken': 'integration-editor'})
        payload = {'playerId': player_id, 'handoffId': combat['combat']['id'],
                   'requestId': str(uuid.uuid4()), 'revision': combat['combat']['revision'],
                   'editorToken': 'integration-editor'}
        self.assertIn('Combat outcome', self.api_error(f'/api/saves/{save_id}/combat-outcome',
            {**payload, 'text': '  '})['error'])
        result = self.api(f'/api/saves/{save_id}/combat-outcome',
                          {**payload, 'text': 'The ogre fled; nobody died.'})
        self.assertEqual(result['save']['mode'], 'normal')
        self.assertEqual(result['events'][-1]['player_id'], player_id)
        self.assertEqual(result['events'][-1]['body'], 'The ogre fled; nobody died.')
        self.assertFalse(any(p['ready'] for p in result['players']))
        context = ai.build_context(result, self.path)
        self.assertIn('The ogre fled', ai.chat_messages(context)[0]['content'])
        self.assertEqual(self.api(f'/api/saves/{save_id}')['events'][-1]['body'], result['events'][-1]['body'])

    def test_missing_cartridge_recovery_requires_exact_content(self):
        contents = {'manifest.json': json.dumps({'format':'tableforge-adventure','formatVersion':1,
            'title':'Original','resources':{}}),
            'module.md': '# Original', 'run-data.json': '{"title":"Original"}'}
        cartridge = self.cartridge_zip(contents)
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players':
                                     [{'name': 'Dan', 'character': 'George'}]})
        save_id = save['save']['id']
        cartridge_path = self.path / 'cartridges' / (cartridge['id'] + '.zip')
        cartridge_path.unlink()
        self.assertFalse(self.api('/api/saves')['saves'][0]['cartridgeAvailable'])
        player_id = save['players'][0]['id']
        self.assertIn('Locate the cartridge', self.api_error(f'/api/saves/{save_id}/advance',
            self.override(save_id, beat=1))['error'])
        self.assertIn('Locate the cartridge', self.api_error(f'/api/saves/{save_id}/start-session',
            {'playerId': player_id})['error'])
        def payload(entries):
            return {'kind': 'files', 'files': [{'name': name, 'data': base64.b64encode(value.encode()).decode()}
                                             for name, value in entries.items()]}
        self.assertIn('does not match', self.api_error(f'/api/saves/{save_id}/locate-cartridge',
            payload(dict(contents, **{'module.md': '# Changed'})))['error'])
        self.assertFalse(cartridge_path.exists())
        recovered = self.api(f'/api/saves/{save_id}/locate-cartridge', payload(contents))
        self.assertTrue(recovered['cartridge']['available'])
        self.assertTrue(cartridge_path.is_file())
        self.assertEqual(len(recovered['sessions']), 1)
        self.assertIn('# Original', ai.build_context(recovered, self.path)['module'])

    def test_ask_does_not_change_table_or_ready(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        result = self.api(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': first, 'text': 'What would Shenka do?'})
        self.assertEqual(result['save']['beat'], 1)
        self.assertTrue(all(p['ready'] for p in result['players']))
        self.assertEqual([m['kind'] for m in result['messages']], ['player'])
        self.assertEqual([m['kind'] for m in result['pilot']], ['pilot', 'ai'])
        self.assertEqual(result['pilot'][0]['name'], 'Dan')
        self.assertIn('operational', result['pilot'][-1]['body'].lower())
        self.assertNotIn('Mock AI-DM, beat', result['pilot'][-1]['body'])

    def test_character_import(self):
        save = self.ready_save()
        url = f'/api/saves/{save}'
        before = self.api(url)
        pid = before['players'][0]['id']
        route = url + '/players/' + pid + '/ddb'
        def call(op, **extra):
            return self.api(route, dict(playerId=pid, op=op, **extra))
        raw = {'metadata': {'exportedAt': '2026-12-15T12:00:00Z'}, 'data': {
            'id': 1, 'name': 'Example', 'notes': 'secret marker', 'race': {'fullName': 'Human'},
            'classes': [{'definition': {'name': 'Rogue'}, 'level': 9, 'subclassDefinition': {'name': 'Thief'}},
                        {'definition': {'name': 'Fighter'}, 'level': 3}],
            'inventory': [{'id': 2, 'definition': {'id': 3, 'name': 'Hat'}, 'quantity': 1}],
            'spells': {'item': [{'componentId': 3, 'definition': {'name': 'Disguise Self'}}]}}}
        preview = call('preview', export=raw)
        self.assertIsNone(call('read')['profile'])
        self.assertEqual(preview['profile']['itemSpells'][0]['source'], 'Hat')
        saved = call('save', export=raw)
        self.assertEqual(saved, call('read'))
        self.assertNotIn('secret marker', json.dumps(saved))
        self.assertNotIn('Disguise Self', json.dumps(self.api(url)))
        silver = {'imported': True, 'sharingEnabled': False, 'exportedAt': raw['metadata']['exportedAt']}
        roster = lambda: self.api(url)['players']
        self.assertNotIn('characterImport', before['players'][0])
        self.assertEqual(roster(), [{**before['players'][0], 'characterImport': silver}, before['players'][1]])
        self.api_error(route, dict(playerId=pid, op='save', export=raw))
        self.api_error(route, dict(playerId='other', op='read'))
        self.api_error(route, dict(playerId=pid, op='save', revision=saved['revision'], export={'items': []}))
        self.assertEqual(saved, call('read'))

        stats_only = call('share', revision=saved['revision'], sharedStats=True)
        gold = {**silver, 'sharingEnabled': True}
        self.assertEqual(roster()[0]['characterImport'], {
            **gold, 'species': 'Human', 'classes': [{'name': 'Rogue', 'level': 9}, {'name': 'Fighter', 'level': 3}],
        })
        effects_only = call('share', revision=stats_only['revision'], sharedStats=False, effects='Private effect')
        self.assertEqual(roster()[0]['characterImport'], gold)
        self.assertNotIn('Private effect', json.dumps(self.api(url)))
        server.initialize()
        self.assertEqual(roster()[0]['characterImport'], gold)
        disabled = call('toggle', revision=effects_only['revision'], sharing=False)
        self.assertEqual(roster()[0]['characterImport'], silver)
        call('remove', revision=disabled['revision'])
        self.assertIsNone(call('read')['profile'])
        self.assertEqual(roster(), before['players'])

    def test_profile_saves_together_and_rolls_back_stale_import(self):
        url = '/api/saves/' + self.ready_save()
        before = self.api(url)
        pid = before['players'][0]['id']
        base = url + '/players/' + pid
        raw = {'data': {'id': 9, 'name': 'Example', 'inventory': [], 'race': {'fullName': 'Human'},
                        'classes': [{'level': 2, 'definition': {'name': 'Rogue'}}]},
               'sheetSnapshot': {'passivePerception': 19}}
        change = {'op': 'save', 'export': raw, 'revision': None, 'sharing': True}
        payload = {'playerId': pid, 'character': 'New Name', 'import': change}
        saved = self.api(base + '/profile', payload)
        self.assertEqual(saved['players'][0]['character'], 'New Name')
        self.assertEqual(saved['messages'], before['messages'])
        self.assertNotIn('passivePerception', str(saved['players']))
        read = lambda: self.api(base + '/ddb', {'playerId': pid, 'op': 'read'})
        self.assertTrue(read()['profile']['sharedStats'])
        payload['character'] = 'Stale Name'
        self.assertIn('changed', self.api_error(base + '/profile', payload)['error'])
        self.assertEqual(self.api(url)['players'][0]['character'], 'New Name')
        legacy = self.api(base + '/ddb', dict(playerId=pid, op='share', revision=read()['revision'],
                                                sharedStats=True, effects='Special effect'))
        off = {'op': 'toggle', 'sharing': False, 'revision': legacy['revision']}
        self.api(base + '/profile', {'playerId': pid, 'import': off})
        self.assertFalse(read()['profile']['sharedStats'])
        self.assertNotIn('Special effect', str(self.api(url + '/context')))
        self.api(base + '/profile', {'playerId': pid, 'import': dict(change, sharing=False, revision=read()['revision'])})
        self.assertFalse(read()['profile']['sharedStats'])
        self.api(base + '/profile', {'playerId': pid, 'import': dict(off, sharing=True, revision=read()['revision'])})
        self.assertEqual(read()['profile']['effects'], 'Special effect')
        self.api(base + '/profile', {'playerId': pid, 'import': dict(op='remove', revision=read()['revision'])})
        self.assertIsNone(read()['profile'])

    def test_player_portrait_upload_persists_without_changing_play(self):
        save_id = self.ready_save()
        before = self.api(f'/api/saves/{save_id}')
        first = before['players'][0]['id']
        def chunk(kind, data):
            return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
        png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
               + chunk(b'IDAT', zlib.compress(b'\x00\xff\x00\x00')) + chunk(b'IEND', b''))
        path = f'/api/saves/{save_id}/players/{first}/portrait'
        export = {'data': {'id': 3, 'name': 'George', 'inventory': [], 'race': {'fullName': 'Human'},
                           'classes': [{'definition': {'name': 'Rogue'}, 'level': 2}]}}
        self.api(f'/api/saves/{save_id}/players/{first}/ddb', {'playerId': first, 'op': 'save', 'export': export})
        indicator = {'imported': True, 'sharingEnabled': False, 'exportedAt': None}
        uploaded = self.api(path, {'mime': 'image/png', 'data': base64.b64encode(png).decode()})
        self.assertEqual(uploaded['players'][0]['characterImport'], indicator)
        self.assertTrue(uploaded['players'][0]['portraitUrl'].startswith(path))
        self.assertIsNone(uploaded['players'][1]['portraitUrl'])
        self.assertEqual(uploaded['save']['beat'], before['save']['beat'])
        self.assertEqual([p['ready'] for p in uploaded['players']], [p['ready'] for p in before['players']])
        self.assertEqual(uploaded['messages'], before['messages'])
        with urllib.request.urlopen(self.base + uploaded['players'][0]['portraitUrl']) as response:
            self.assertEqual(response.headers['Content-Type'], 'image/png')
            self.assertEqual(response.read(), png)
        source = {'mime': 'image/png', 'data': base64.b64encode(png).decode()}
        crop = {'x': 0.4, 'y': 0.6, 'zoom': 2}
        cropped = self.api(path, {**source, 'source': source, 'crop': crop})['players'][0]
        self.assertEqual(cropped['characterImport'], indicator)
        self.assertEqual(cropped['portraitCrop'], crop)
        with urllib.request.urlopen(self.base + cropped['portraitSourceUrl']) as response:
            self.assertEqual(response.read(), png)
        server.initialize()
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['players'][0], cropped)
        self.assertIn('invalid', self.api_error(path, {'mime': 'image/png', 'data': base64.b64encode(b'not an image').decode()})['error'])
        removed = self.api(path, {'remove': True})
        self.assertIsNone(removed['players'][0]['portraitUrl'])
        self.assertEqual(removed['players'][0]['characterImport'], indicator)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.base + path)
        self.assertEqual(caught.exception.code, 404)

    def test_player_renames_own_character_with_shared_line(self):
        save_id = self.ready_save()
        before = self.api(f'/api/saves/{save_id}')
        first, second = [p['id'] for p in before['players']]
        path = f'/api/saves/{save_id}/players/{first}/character'
        self.assertIn('own', self.api_error(path, {'playerId': second, 'character': 'Aldric'})['error'])
        self.assertIn('1 to 80', self.api_error(path, {'playerId': first, 'character': '   '})['error'])
        self.assertIn('1 to 80', self.api_error(path, {'playerId': first, 'character': 'x' * 81})['error'])
        renamed = self.api(path, {'playerId': first, 'character': '  Aldric   the Bold '})
        self.assertEqual(renamed['players'][0]['character'], 'Aldric the Bold')
        self.assertEqual(renamed['players'][1]['character'], 'Ethereal')
        # Sent history keeps the name it was spoken under; play state is untouched.
        self.assertEqual(renamed['messages'], before['messages'])
        self.assertEqual(renamed['save']['beat'], before['save']['beat'])
        self.assertEqual([p['ready'] for p in renamed['players']], [p['ready'] for p in before['players']])
        lines = [e for e in renamed['events'] if e['kind'] == 'character_rename']
        self.assertEqual([(e['player_id'], e['body']) for e in lines],
                         [(first, 'George is now known as Aldric the Bold.')])
        # Saving the same name again adds no second line.
        again = self.api(path, {'playerId': first, 'character': 'Aldric the Bold'})
        self.assertEqual(len([e for e in again['events'] if e['kind'] == 'character_rename']), 1)
        server.initialize()
        self.assertEqual(self.api(f'/api/saves/{save_id}')['players'][0]['character'], 'Aldric the Bold')
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': renamed['save']['beat']})
        self.assertEqual(fake.context['characterRenames'], ['George is now known as Aldric the Bold.'])
        system = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('George is now known as Aldric the Bold.', system)

    def test_ask_uses_provider_context(self):
        fake = FakeProvider('Shenka would likely flee north.')
        save_id = self.ready_save('# Test adventure')
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(ai, 'current_provider', return_value=fake):
            result = self.api(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': first, 'text': 'Would Shenka flee?'})
        self.assertEqual(result['pilot'][-1]['body'], 'Shenka would likely flee north.')
        self.assertEqual(result['save']['beat'], 1)
        self.assertEqual(fake.context['purpose'], 'ask')
        self.assertIn('# Test adventure', fake.context['module'])
        self.assertTrue(any(m['body'] == 'I look ahead.' for m in fake.context['messages']))
        self.assertTrue(any(m['body'] == 'Would Shenka flee?' for m in fake.context['pilot']))

    def test_pilot_request_log_is_live_with_temporary_payload_and_saved_metadata(self):
        save_id = self.ready_save()
        state = self.api(f'/api/saves/{save_id}')
        first = state['players'][0]['id']
        log_path = f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true'

        class SlowMockProvider(ai.MockProvider):
            def __init__(self):
                self.started = threading.Event()
                self.release = threading.Event()

            def generate(self, context, on_request=None):
                result = super().generate(context, on_request)
                self.started.set()
                if not self.release.wait(timeout=5):
                    raise ValueError('timed out waiting to finish generation')
                return result

        provider = SlowMockProvider()
        with patch.object(ai, 'current_provider', return_value=provider):
            outcomes = []
            worker = threading.Thread(target=lambda: outcomes.append(
                self.api(f'/api/saves/{save_id}/advance', {'beat': 1})))
            worker.start()
            self.assertTrue(provider.started.wait(2))
            live = self.api(log_path)['entries']
            self.assertEqual(live[0]['status'], 'sending')
            self.assertNotIn('requestLog', self.api(f'/api/saves/{save_id}')['activity'])
            provider.release.set()
            worker.join(5)
            advanced = outcomes[0]
            asked = self.api(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': first, 'text': 'What is nearby?'})

        entries = self.api(log_path)['entries']
        self.assertEqual([entry['purpose'] for entry in entries], ['advance', 'ask'])
        self.assertTrue(all(entry['status'] == 'complete' for entry in entries))
        advance_payload = json.loads(entries[0]['payload'])
        ask_payload = json.loads(entries[1]['payload'])
        self.assertEqual(advance_payload['model'], 'local mock runtime')
        self.assertTrue(any(m['role'] == 'user' for m in advance_payload['messages']))
        self.assertIn('What is nearby?', ask_payload['messages'][-1]['content'])
        self.assertNotIn('requestLog', advanced)
        self.assertNotIn('requestLog', asked['activity'])
        self.assertNotIn('requestLog', self.api(f'/api/saves/{save_id}'))
        self.assertIn('Pilot Mode', self.api_error(
            f'/api/saves/{save_id}/request-log?playerId={first}&pilot=false')['error'])

        self.api(f'/api/saves/{save_id}/end-session', {'playerId': first})
        ended = self.api(log_path)['entries']
        self.assertEqual(len(ended), 2)
        self.assertTrue(all(entry['payload'] is None for entry in ended))
        self.api(f'/api/saves/{save_id}/start-session', {'playerId': first})
        self.assertEqual(self.api(log_path)['entries'], ended)

    def test_openai_capture_matches_sent_json_body(self):
        response = io.BytesIO(json.dumps({'choices': [{'message': {'content': 'Done.'}}]}).encode())
        captured = []
        context = {'purpose': 'summary', 'title': 'Test', 'previousSummary': '',
                   'messages': [{'name': 'A', 'body': 'B'}]}
        provider = ai.OpenAIProvider('secret-key', 'test-model')
        with patch('ai.urllib.request.urlopen', return_value=response) as open_url:
            provider.generate(context, on_request=captured.append)
        sent = open_url.call_args.args[0].data.decode('utf-8')
        self.assertEqual(captured, [sent])
        self.assertEqual(json.loads(sent)['model'], 'test-model')
        self.assertNotIn('secret-key', sent)

    def test_routed_model_is_captured_and_persisted_for_metering(self):
        save_id = self.ready_save()
        real_urlopen = urllib.request.urlopen

        def routed_urlopen(request, *args, **kwargs):
            if isinstance(request, urllib.request.Request) and request.full_url == 'http://router/route':
                return io.BytesIO(json.dumps({'tier': 'heavy', 'model': 'gpt-6-astra',
                                              'reason': 'Complex task'}).encode())
            if isinstance(request, urllib.request.Request) and request.full_url == ai.OPENAI_URL:
                return io.BytesIO(json.dumps({'model': 'gpt-6-astra-snapshot',
                    'choices': [{'message': {'content': 'The door opens.'}}],
                    'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'total_tokens': 120}}).encode())
            return real_urlopen(request, *args, **kwargs)

        provider = ai.OpenAIProvider('secret-key', 'gpt-6-luna', 'http://router/route')
        with patch.object(ai, 'current_provider', return_value=provider), \
                patch('ai.urllib.request.urlopen', side_effect=routed_urlopen):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        entry = server.AI_REQUEST_LOGS[save_id][-1]
        self.assertEqual(entry['model'], 'gpt-6-astra')
        self.assertEqual(json.loads(entry['payload'])['model'], 'gpt-6-astra')
        self.assertNotIn('secret-key', entry['payload'])
        with server.db() as conn:
            row = conn.execute('SELECT * FROM ai_usage WHERE save_id=?', (save_id,)).fetchone()
        self.assertEqual(row['model'], 'gpt-6-astra-snapshot')
        self.assertEqual(row['total_tokens'], 120)
        self.assertIsNotNone(row['estimated_cost_usd'])

    def logged_openai(self, save_id, route, *, reported='gpt-6-luna-snapshot', purpose='advance',
                      failure=False, service_tier='default', publish_failure=False, use_host_settings=False):
        """Keep real localhost HTTP calls; stub only router and OpenAI boundaries."""
        real_urlopen = urllib.request.urlopen
        sent = []
        def opened(request, *args, **kwargs):
            url = request.full_url if isinstance(request, urllib.request.Request) else request
            if url == 'http://router/route':
                if isinstance(route, Exception):
                    raise route
                return io.BytesIO(route if isinstance(route, bytes) else json.dumps(route).encode())
            if url == ai.OPENAI_URL:
                sent.append(json.loads(request.data))
                if failure:
                    raise urllib.error.URLError('PRIVATE PROVIDER ERROR secret-key')
                completion = {'choices': [{'message': {'content': 'Narration.'}}],
                              'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'total_tokens': 120,
                                        'prompt_tokens_details': {'cached_tokens': 20, 'cache_write_tokens': 60}},
                              'service_tier': service_tier}
                if reported is not None:
                    completion['model'] = reported
                return io.BytesIO(json.dumps(completion).encode())
            return real_urlopen(request, *args, **kwargs)
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        provider = ai.OpenAIProvider('secret-key', 'gpt-6-luna',
                                     '' if route is None else 'http://router/route')
        path = {'advance': 'advance', 'ask': 'ask', 'summary': 'summary-draft'}[purpose]
        payload = {'playerId': first, 'pilot': True, 'override': True, 'text': 'What happens?'}
        factory = nullcontext() if use_host_settings else patch.object(ai, 'current_provider', return_value=provider)
        with factory, patch('ai.urllib.request.urlopen', side_effect=opened):
            result = (self.api_error if failure or publish_failure else self.api)(f'/api/saves/{save_id}/{path}', payload)
        entry = self.api(f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true')['entries'][-1]
        return entry, sent, result

    def test_request_log_routes_persist_all_models_scores_and_usage_after_restart(self):
        save_id = self.ready_save('# Private module')
        for tier, model in [('cheap', 'gpt-6-luna'), ('standard', 'gpt-6-sol'),
                            ('standard', 'gpt-6.1-sol'), ('standard', 'gpt-6.2-sol'), ('heavy', 'gpt-6-astra')]:
            with self.subTest(tier=tier, model=model):
                route = {'tier': tier, 'model': model, 'reason': 'Confidence threshold cleared',
                         'reasoning_effort': 'low', 'effort_reason': 'Routine task',
                         'effort_scores': {'light': 0.8, 'normal': 0.15, 'hard': 0.05},
                         'effort_fallback_used': False,
                         'router_internal_fallback_used': False,
                         'scores': {'cheap': 0.49, 'standard': 0.42, 'heavy': 0.09}}
                entry, sent, result = self.logged_openai(save_id, route, reported=model + '-snapshot')
                self.assertEqual(entry['configuredModel'], 'gpt-6-luna')
                self.assertEqual(entry['routing']['model'], model)
                self.assertEqual(entry['routing']['scores'], route['scores'])
                self.assertTrue(entry['routing']['routerContacted'])
                self.assertFalse(entry['routing']['routerInternalFallbackUsed'])
                self.assertFalse(entry['routing']['tableforgeRouterFallbackUsed'])
                self.assertEqual(entry['requestedModel'], sent[0]['model'])
                self.assertEqual(sent[0]['reasoning_effort'], 'low')
                self.assertEqual(entry['routing']['requestedEffort'], 'low')
                self.assertEqual(entry['routing']['routerSelectedEffort'], 'low')
                self.assertEqual(entry['routing']['effortScores'], route['effort_scores'])
                self.assertFalse(entry['routing']['effortFallbackUsed'])
                self.assertEqual(entry['reportedModel'], model + '-snapshot')
                self.assertEqual(entry['serviceTier'], 'default')
                self.assertEqual(entry['provider'], 'openai')
                self.assertEqual(entry['status'], 'complete')
                self.assertEqual((entry['inputTokens'], entry['outputTokens'], entry['totalTokens']), (100, 20, 120))
                self.assertEqual((entry['cachedInputTokens'], entry['cacheWriteTokens']), (20, 60))
                self.assertIsNotNone(entry['estimatedCostUsd'])
                if model in ('gpt-6.1-sol', 'gpt-6.2-sol'):
                    self.assertAlmostEqual(entry['estimatedCostUsd'], 0.000392)
                self.assertNotIn('requestLog', result)
                with server.db() as conn:
                    row = conn.execute('SELECT * FROM ai_requests WHERE id=?', (entry['id'],)).fetchone()
                    self.assertEqual(json.loads(row['routing']), entry['routing'])
                    self.assertNotIn('Private module', json.dumps(dict(row)))
                    self.assertNotIn('secret-key', json.dumps(dict(row)))
                server.AI_REQUEST_LOGS.clear()
                server.initialize()
                first = result['players'][0]['id']
                restored = self.api(f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true')['entries'][-1]
                self.assertIsNone(restored.pop('payload'))
                entry.pop('payload')
                self.assertEqual(restored, entry)

    def test_request_log_disabled_and_missing_reported_model_remain_distinct(self):
        save_id = self.ready_save()
        entry, sent, _ = self.logged_openai(save_id, None, reported=None)
        self.assertEqual(entry['requestedModel'], 'gpt-6-luna')
        self.assertIsNone(entry['reportedModel'])
        self.assertIsNone(entry['routing']['model'])
        self.assertFalse(entry['routing']['enabled'])
        self.assertFalse(entry['routing']['fallback'])
        self.assertIsNotNone(entry['estimatedCostUsd'])
        self.assertEqual(len(sent), 1)

    def test_table_play_policy_routes_real_opening_and_normal_advance(self):
        save_id = self.ready_save()
        with patch.dict(os.environ, {'TABLEFORGE_ROUTING_POLICY': 'table-play'}):
            for expected_effort, expected_reason in [('high', 'Adventure opening'), ('medium', 'Normal narration')]:
                with self.subTest(effort=expected_effort):
                    entry, sent, _ = self.logged_openai(save_id, {'tier': 'heavy', 'model': 'gpt-6-astra'},
                                                        reported='gpt-6.2-sol-snapshot')
                    self.assertEqual(len(sent), 1)
                    self.assertEqual((sent[0]['model'], sent[0]['reasoning_effort']), ('gpt-6.2-sol', expected_effort))
                    self.assertEqual(entry['routing']['policy'], 'table-play')
                    self.assertEqual(entry['routing']['reason'], expected_reason)
                    self.assertFalse(entry['routing']['routerContacted'])

    def test_live_host_routing_changes_apply_on_the_next_advance(self):
        save_id = self.ready_save()
        route = {'tier': 'standard', 'model': 'gpt-6.1-sol', 'reasoning_effort': 'low'}
        env = {'TABLEFORGE_OPENAI_API_KEY': 'test-key', 'TABLEFORGE_ROUTER_URL': 'http://router/route',
               'TABLEFORGE_AIDM_MODEL': 'gpt-6.1-sol', 'TABLEFORGE_ROUTING_POLICY': ''}
        with patch.dict(os.environ, env):
            routing_settings.save(server.DATA, {'tiers': {}, 'requests': {'opening': {
                'mode': 'fixed', 'model': 'gpt-6-astra', 'effort': 'high',
            }}})
            opening, sent, _ = self.logged_openai(save_id, route, use_host_settings=True,
                                                  reported='gpt-6-astra')
            self.assertEqual((sent[0]['model'], sent[0]['reasoning_effort']), ('gpt-6-astra', 'high'))
            self.assertEqual(opening['routing']['requestRoute'], 'Adventure opening')
            self.assertFalse(opening['routing']['routerContacted'])

            routing_settings.save(server.DATA, {'tiers': {
                'standard': {'model': 'gpt-6.2-sol', 'effort': 'medium'},
            }, 'requests': {}})
            narration, sent, _ = self.logged_openai(save_id, route, use_host_settings=True,
                                                    reported='gpt-6.2-sol-snapshot')
            self.assertEqual((sent[0]['model'], sent[0]['reasoning_effort']), ('gpt-6.2-sol', 'medium'))
            self.assertTrue(narration['routing']['routerContacted'])
            self.assertEqual(narration['routing']['model'], 'gpt-6.1-sol')
            self.assertEqual(narration['reportedModel'], 'gpt-6.2-sol-snapshot')

    def test_request_log_router_fallback_succeeds_and_retains_safe_reason(self):
        save_id = self.ready_save()
        for route in [TimeoutError('PRIVATE REQUEST'), urllib.error.URLError('PRIVATE REQUEST'),
                      b'not JSON', {'model': None}]:
            with self.subTest(route=route), self.assertLogs('ai', level='WARNING') as logs:
                entry, sent, _ = self.logged_openai(save_id, route)
                self.assertTrue(entry['routing']['enabled'])
                self.assertTrue(entry['routing']['fallback'])
                self.assertTrue(entry['routing']['tableforgeRouterFallbackUsed'])
                self.assertEqual(entry['routing']['routerContacted'], not isinstance(route, Exception))
                self.assertIsNone(entry['routing']['routerInternalFallbackUsed'])
                self.assertIsNone(entry['routing']['model'])
                self.assertTrue(entry['routing']['fallbackReason'])
                self.assertEqual(entry['requestedModel'], 'gpt-6-luna')
                self.assertEqual(entry['status'], 'complete')
                self.assertIsNone(entry['error'])
                self.assertNotIn('PRIVATE REQUEST', json.dumps(entry))
                self.assertNotIn('PRIVATE REQUEST', ''.join(logs.output))

    def test_request_log_provider_failure_preserves_route_without_usage(self):
        save_id = self.ready_save()
        entry, sent, _ = self.logged_openai(save_id, {'tier': 'heavy', 'model': 'gpt-6-astra'}, failure=True)
        self.assertEqual(entry['status'], 'failed')
        self.assertFalse(entry['routing']['fallback'])
        self.assertEqual(entry['requestedModel'], 'gpt-6-astra')
        self.assertIsNone(entry['reportedModel'])
        self.assertIsNone(entry['totalTokens'])
        self.assertIsNotNone(entry['finishedAt'])
        self.assertNotIn('PRIVATE PROVIDER ERROR', json.dumps(entry))
        server.AI_REQUEST_LOGS.clear()
        server.initialize()
        with server.db() as conn:
            self.assertEqual(conn.execute('SELECT status FROM ai_requests').fetchone()[0], 'failed')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_usage').fetchone()[0], 0)

    def test_request_log_persists_internal_fallback_across_restart(self):
        save_id = self.ready_save()
        reason = 'Laya unavailable, using safe fallback'
        for flags in ({}, {'router_internal_fallback_used': True}):
            entry, sent, result = self.logged_openai(save_id, {
                'tier': 'standard', 'model': 'gpt-6.1-sol', 'reason': reason, **flags})
            self.assertTrue(entry['routing']['routerContacted'])
            self.assertTrue(entry['routing']['routerInternalFallbackUsed'])
            self.assertEqual(entry['routing']['routerInternalFallbackReason'], reason)
            self.assertFalse(entry['routing']['tableforgeRouterFallbackUsed'])
            self.assertIsNone(entry['routing']['tableforgeRouterFallbackReason'])
            self.assertEqual(entry['requestedModel'], 'gpt-6.1-sol')
            self.assertEqual(entry['status'], 'complete')
            server.AI_REQUEST_LOGS.clear()
            server.initialize()
            first = result['players'][0]['id']
            restored = self.api(f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true')['entries'][-1]
            self.assertEqual(restored['routing'], entry['routing'])
            with server.db() as conn:
                self.assertEqual(json.loads(conn.execute('SELECT routing FROM ai_requests WHERE id=?',
                                                        (entry['id'],)).fetchone()[0]), entry['routing'])

    def test_request_log_legacy_fallback_does_not_reconstruct_internal_history(self):
        save_id = self.ready_save()
        for fallback in (False, True):
            entry, _, result = self.logged_openai(save_id, None)
            old = {'enabled': True, 'fallback': fallback, 'fallbackReason': 'Router unavailable' if fallback else None,
                   'reason': 'Laya unavailable, using safe fallback', 'model': 'gpt-6.1-sol'}
            with server.db() as conn:
                conn.execute('UPDATE ai_requests SET routing=? WHERE id=?', (json.dumps(old), entry['id']))
            server.AI_REQUEST_LOGS.clear()
            server.initialize()
            first = result['players'][0]['id']
            restored = self.api(f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true')['entries'][-1]
            self.assertIsNone(restored['routing']['routerContacted'])
            self.assertIsNone(restored['routing']['routerInternalFallbackUsed'])
            self.assertIs(restored['routing']['tableforgeRouterFallbackUsed'], fallback)
            with server.db() as conn:
                self.assertEqual(json.loads(conn.execute('SELECT routing FROM ai_requests WHERE id=?',
                                                        (entry['id'],)).fetchone()[0]), old)

    def test_request_log_ask_and_summary_include_metadata_without_summary_payload(self):
        save_id = self.ready_save()
        route = {'tier': 'standard', 'model': 'gpt-6-sol'}
        entry, _, _ = self.logged_openai(save_id, route, purpose='ask')
        self.assertEqual(entry['purpose'], 'ask')
        self.assertIsNotNone(entry['payload'])
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        self.play_long_history(save_id, first)
        entry, _, _ = self.logged_openai(save_id, route, purpose='summary')
        self.assertEqual(entry['purpose'], 'summary')
        self.assertIsNone(entry['payload'])
        self.assertEqual(entry['routing']['tier'], 'standard')
        self.assertEqual(entry['totalTokens'], 120)

    def test_request_log_retains_reported_model_and_usage_when_publishing_fails(self):
        save_id = self.ready_save()
        with patch.object(server, 'publish_advance', side_effect=ValueError('PRIVATE saving error')):
            entry, _, _ = self.logged_openai(save_id, {'model': 'gpt-6-sol'},
                                             reported='gpt-6-sol-snapshot', publish_failure=True)
        self.assertEqual(entry['status'], 'failed')
        self.assertEqual(entry['reportedModel'], 'gpt-6-sol-snapshot')
        self.assertEqual(entry['totalTokens'], 120)
        self.assertIsNotNone(entry['estimatedCostUsd'])
        self.assertEqual(entry['error'], 'AI response received; saving failed')
        self.assertEqual(self.api(f'/api/saves/{save_id}')['save']['beat'], 1)

    def test_request_log_unknown_pricing_and_service_tier_keep_usage(self):
        save_id = self.ready_save()
        for model, tier in [('unknown-model', 'default'), ('gpt-6-luna', 'priority')]:
            with self.subTest(model=model, tier=tier):
                entry, _, _ = self.logged_openai(save_id, {'model': model}, reported=model, service_tier=tier)
                self.assertEqual(entry['totalTokens'], 120)
                self.assertIsNone(entry['estimatedCostUsd'])
                self.assertEqual(entry['serviceTier'], tier)
                self.assertEqual(entry['status'], 'complete')

    def test_request_log_migration_keeps_legacy_usage_without_inventing_route(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with server.db() as conn:
            session = server.active_session(conn, save_id)
            conn.execute('DROP INDEX ai_usage_request')
            conn.execute('ALTER TABLE ai_usage DROP COLUMN request_id')
            conn.execute('DROP TABLE ai_requests')
            conn.execute('''INSERT INTO ai_usage
                (save_id,session_id,purpose,model,input_tokens,output_tokens,total_tokens,created_at)
                VALUES (?,?,?,?,?,?,?,?)''', (save_id, session['id'], 'advance', 'legacy-model', 12, 3, 15, server.utc()))
        server.initialize()
        server.initialize()
        entry = self.api(f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true')['entries'][0]
        self.assertTrue(entry['legacy'])
        self.assertEqual(entry['model'], 'legacy-model')
        self.assertEqual(entry['totalTokens'], 15)
        for key in ('routing', 'configuredModel', 'requestedModel', 'reportedModel', 'payload'):
            self.assertIsNone(entry[key])
        self.assertEqual(self.api('/api/usage')['usage']['requests'], 1)

    def test_request_log_restart_marks_pending_request_interrupted(self):
        save_id = self.ready_save()
        entry, _, _ = self.logged_openai(save_id, None)
        with server.db() as conn:
            conn.execute("UPDATE ai_requests SET status='sending',finished_at=NULL WHERE id=?", (entry['id'],))
        server.AI_REQUEST_LOGS.clear()
        server.initialize()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        entry = self.api(f'/api/saves/{save_id}/request-log?playerId={first}&pilot=true')['entries'][0]
        self.assertEqual(entry['status'], 'interrupted')
        self.assertIsNotNone(entry['finishedAt'])

    def test_ask_provider_error_keeps_question(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        with patch.object(ai, 'current_provider', return_value=BoomProvider()):
            error = self.api_error(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': first, 'text': 'Would Shenka flee?'})
        self.assertIn('provider down', error['error'])
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['save']['beat'], 1)
        self.assertTrue(all(p['ready'] for p in restored['players']))
        self.assertEqual([m['kind'] for m in restored['messages']], ['player'])
        restored['pilot'] = self.api(f'/api/saves/{save_id}/ask?playerId={first}&pilot=true')['pilot']
        self.assertEqual([m['kind'] for m in restored['pilot']], ['pilot'])
        self.assertEqual(restored['pilot'][0]['body'], 'Would Shenka flee?')
        self.assertEqual(server.GENERATING, {})

    def test_activity_shows_typing_and_ai_dm(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        stamp = self.api(f'/api/saves/{save_id}')['save']['updated_at']
        self.assertEqual(self.api(f'/api/saves/{save_id}/typing', {'playerId': first, 'typing': True})['typing'], [first])
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['activity'], {'aiDm': None, 'typing': [first]})
        self.assertEqual(restored['save']['updated_at'], stamp)
        self.api(f'/api/saves/{save_id}/messages', {'playerId': first, 'text': 'Done.'})
        self.assertEqual(self.api(f'/api/saves/{save_id}')['activity']['typing'], [])
        self.assertIn('error', self.api_error(f'/api/saves/{save_id}/typing', {'playerId': 'nobody', 'typing': True}))

        gate = GateProvider('Narrated slowly.')
        with patch.object(ai, 'current_provider', return_value=gate):
            results = []
            worker = threading.Thread(target=lambda: results.append(self.api(f'/api/saves/{save_id}/advance', {'beat': 1})))
            worker.start()
            self.assertTrue(gate.started.wait(2))
            self.assertEqual(self.api(f'/api/saves/{save_id}')['activity']['aiDm'], 'advance')
            self.api(f'/api/saves/{save_id}/typing', {'playerId': first, 'typing': True})
            gate.release.set()
            worker.join(5)
        self.assertIsNone(results[0]['activity']['aiDm'])

    def test_ask_and_advance_cannot_run_together(self):
        save_id = self.ready_save()
        first = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        gate = GateProvider('Narrated slowly.')
        with patch.object(ai, 'current_provider', return_value=gate):
            errors = []
            worker = threading.Thread(target=lambda: errors.append(self.api(f'/api/saves/{save_id}/advance', {'beat': 1})))
            worker.start()
            self.assertTrue(gate.started.wait(2))
            blocked = self.api_error(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': first, 'text': 'Would Shenka flee?'})
            self.assertIn('already responding', blocked['error'])
            gate.release.set()
            worker.join(5)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]['messages'][-1]['body'], 'Narrated slowly.')
        self.assertEqual(self.api(f'/api/saves/{save_id}')['pilot'], [])

        gate = GateProvider('Operational slowly.')
        with patch.object(ai, 'current_provider', return_value=gate):
            errors = []
            worker = threading.Thread(target=lambda: errors.append(self.api(f'/api/saves/{save_id}/ask', {'pilot': True, 'playerId': first, 'text': 'Would Shenka flee?'})))
            worker.start()
            self.assertTrue(gate.started.wait(2))
            blocked = self.api_error(f'/api/saves/{save_id}/advance', self.override(save_id, beat=2))
            self.assertIn('already responding', blocked['error'])
            gate.release.set()
            worker.join(5)
        self.assertEqual(len(errors), 1)
        restored = self.api(f'/api/saves/{save_id}')
        self.assertEqual(restored['save']['beat'], 2)
        restored['pilot'] = self.api(f'/api/saves/{save_id}/ask?playerId={first}&pilot=true')['pilot']
        self.assertEqual(restored['pilot'][-1]['body'], 'Operational slowly.')

    def test_retried_send_with_request_id_posts_once(self):
        save_id = self.ready_save()
        first, second = [p['id'] for p in self.api(f'/api/saves/{save_id}')['players']]
        request_id = '7b0f5e1c-2d4a-4c8e-9f11-0a1b2c3d4e5f'
        send = {'playerId': first, 'text': 'I check the rope.', 'beat': 1, 'requestId': request_id}
        self.api(f'/api/saves/{save_id}/messages', send)
        again = self.api(f'/api/saves/{save_id}/messages', send)
        self.assertEqual([m['body'] for m in again['messages']].count('I check the rope.'), 1)
        # The response was lost and the table moved on: the retry is still recognized, not held as stale.
        self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        late = self.api(f'/api/saves/{save_id}/messages', send)
        self.assertEqual([m['body'] for m in late['messages']].count('I check the rope.'), 1)
        self.assertEqual(late['save']['beat'], 2)
        self.assertIn('different message', self.api_error(f'/api/saves/{save_id}/messages', {**send, 'text': 'Edited.'})['error'])
        self.assertIn('different message', self.api_error(f'/api/saves/{save_id}/messages', {**send, 'playerId': second})['error'])
        self.assertIn('request ID', self.api_error(f'/api/saves/{save_id}/messages', {**send, 'requestId': 'nope'})['error'])
        # Other saves may reuse the same client ID without colliding.
        other = self.ready_save()
        other_player = self.api(f'/api/saves/{other}')['players'][0]['id']
        self.api(f'/api/saves/{other}/messages', {**send, 'playerId': other_player})

    def test_ready_override_records_initiator_and_ready_states(self):
        save_id = self.ready_save()
        first, second = [p['id'] for p in self.api(f'/api/saves/{save_id}')['players']]
        self.api(f'/api/saves/{save_id}/ready', {'playerId': first, 'ready': False})
        self.assertIn('Select a player', self.api_error(f'/api/saves/{save_id}/advance', {'beat': 1, 'override': True})['error'])
        with patch.object(ai, 'current_provider', return_value=BoomProvider()):
            self.api_error(f'/api/saves/{save_id}/advance', {'beat': 1, 'override': True, 'playerId': second})
        self.assertFalse([e for e in self.api(f'/api/saves/{save_id}')['events'] if e['kind'] == 'ready_override'])
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            result = self.api(f'/api/saves/{save_id}/advance', {'beat': 1, 'override': True, 'playerId': second})
        self.assertNotIn('override', fake.context)
        [event] = [e for e in result['events'] if e['kind'] == 'ready_override']
        self.assertEqual(event['player_id'], second)
        self.assertEqual(json.loads(event['body']), {'beat': 1, 'messageId': result['messages'][-1]['id'],
                                                     'ready': {first: False, second: True}, 'waitingOn': [first]})
        # A normal all-Ready advance leaves no override record.
        for player in (first, second):
            self.api(f'/api/saves/{save_id}/ready', {'playerId': player, 'ready': True})
        normal = self.api(f'/api/saves/{save_id}/advance', {'beat': 2})
        self.assertEqual(len([e for e in normal['events'] if e['kind'] == 'ready_override']), 1)

    def test_party_notes_are_player_authored_and_kept_out_of_ai_context(self):
        save_id = self.ready_save()
        first, second = [p['id'] for p in self.api(f'/api/saves/{save_id}')['players']]
        note = {'playerId': first, 'category': 'npc', 'title': 'Sybil Peti',
                'body': "Cheese-factor from Gillian's Hill.", 'clientKey': 'sybil', 'mutationId': 'create-sybil'}
        self.assertIn('Choose NPCs', self.api_error(f'/api/saves/{save_id}/notes', {**note, 'category': 'secret', 'clientKey': 'bad'})['error'])
        self.assertIn('title', self.api_error(f'/api/saves/{save_id}/notes', {**note, 'title': ' ', 'clientKey': 'blank'})['error'])
        created = self.api(f'/api/saves/{save_id}/notes', note)
        [saved] = created['notes']
        self.assertEqual((saved['title'], saved['created_by']), ('Sybil Peti', first))
        self.assertEqual(created['players'], self.api(f'/api/saves/{save_id}')['players'])
        edited = self.api(f'/api/saves/{save_id}/notes', {**note, 'id': saved['id'], 'playerId': second, 'revision': saved['revision'],
                                                           'mutationId': 'edit-sybil', 'body': 'Hired the party to stop impostors.'})
        self.assertEqual((edited['notes'][0]['body'], edited['notes'][0]['updated_by']), ('Hired the party to stop impostors.', second))
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(f'/api/saves/{save_id}/advance', {'beat': 1})
        self.assertNotIn('impostors', json.dumps(fake.context))
        removed = self.api(f'/api/saves/{save_id}/notes', {'playerId': first, 'id': saved['id'], 'revision': edited['notes'][0]['revision'],
                                                            'remove': True, 'mutationId': 'delete-sybil'})
        self.assertEqual(removed['notes'], [])
        self.assertEqual(self.api_error(f'/api/saves/{save_id}/notes', {**note, 'id': saved['id'], 'revision': 3, 'mutationId': 'late'})['code'], 'note_conflict')
        with closing(sqlite3.connect(self.path / 'tableforge.sqlite3')) as conn:
            self.assertEqual(conn.execute('SELECT removed_by FROM party_notes').fetchone()[0], first)

    def test_backup_restore_round_trip_keeps_cartridges_separate(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        backup = self.api('/api/backups', {})
        self.assertEqual(backup['integrity'], 'ok')
        self.assertEqual((backup['counts']['saves'], backup['counts']['messages']), (1, 1))
        self.assertEqual(backup['missingCartridges'], [])
        self.assertFalse(list((self.path / 'backups').glob('*.zip')))
        self.assertEqual([b['name'] for b in self.api('/api/backups')['backups']], [backup['name']])
        self.api(f'/api/saves/{save_id}/messages', {'playerId': player, 'text': 'After the backup.'})
        server.GENERATING[save_id] = 'advance'
        self.assertIn('Wait for the AI-DM', self.api_error(f'/api/backups/{backup["name"]}/restore', {})['error'])
        server.GENERATING.clear()
        restored = self.api(f'/api/backups/{backup["name"]}/restore', {})
        self.assertEqual(restored['live']['counts'], backup['counts'])
        self.assertEqual([m['body'] for m in self.api(f'/api/saves/{save_id}')['messages']], ['I look ahead.'])
        # The data replaced by the restore is itself kept and can be restored.
        safety = self.api(f'/api/backups/{restored["safetyBackup"]}/verify', {})
        self.assertEqual(safety['counts']['messages'], 2)
        # Cartridges are referenced, never bundled: a missing package is reported, not recreated.
        cartridge = self.api(f'/api/saves/{save_id}')['cartridge']['id']
        (self.path / 'cartridges' / (cartridge + '.zip')).unlink()
        self.assertEqual(self.api(f'/api/backups/{backup["name"]}/verify', {})['missingCartridges'], [cartridge])
        (self.path / 'backups' / 'broken.sqlite3').write_bytes(b'not a database' * 100)
        self.assertIn('not a TableForge database', self.api_error('/api/backups/broken.sqlite3/restore', {})['error'])
        self.assertIn('Choose a backup', self.api_error('/api/backups/..%2Ftableforge.sqlite3/verify', {})['error'])
        self.assertEqual(len(self.api(f'/api/saves/{save_id}')['messages']), 1)


class MigrationTest(unittest.TestCase):
    def test_existing_save_uses_original_bindings_after_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            old_data = server.DATA
            server.DATA = Path(directory)
            try:
                with closing(sqlite3.connect(server.DATA / 'tableforge.sqlite3')) as conn:
                    conn.executescript('''
                        CREATE TABLE cartridges (id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL,
                            resources TEXT NOT NULL, created_at TEXT NOT NULL);
                        CREATE TABLE saves (id TEXT PRIMARY KEY, name TEXT NOT NULL, cartridge_id TEXT NOT NULL,
                            mode TEXT NOT NULL DEFAULT 'normal', beat INTEGER NOT NULL DEFAULT 1,
                            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                    ''')
                    conn.execute('INSERT INTO cartridges VALUES (?,?,?,?,?)',
                                 ('old', 'Old Adventure', 'zip', json.dumps({'module.md':'module.md'}), '2026-01-01'))
                    conn.execute('INSERT INTO saves VALUES (?,?,?,?,?,?,?)',
                                 ('old-save', 'Old Save', 'old', 'normal', 1, '2026-01-01', '2026-01-01'))
                    conn.commit()
                server.initialize()
                with server.db() as conn:
                    state = server.snapshot(conn, 'old-save')
                self.assertEqual(state['cartridge']['title'], 'Old Adventure')
                self.assertEqual(state['cartridge']['resources'], {'module.md':'module.md'})
                self.assertEqual(len(state['sessions']), 1)
                self.assertIsNone(state['sessions'][0]['ended_at'])
                with server.db() as conn:
                    self.assertEqual(runtime_prompts.for_save(conn, 'old-save'), runtime_prompts.legacy_snapshot())
                server.initialize()
                with server.db() as conn:
                    self.assertEqual(len(server.snapshot(conn, 'old-save')['sessions']), 1)
                    self.assertEqual(runtime_prompts.for_save(conn, 'old-save'), runtime_prompts.legacy_snapshot())
            finally:
                server.DATA = old_data


if __name__ == '__main__':
    unittest.main()
