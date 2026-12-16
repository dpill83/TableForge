"""Read Aloud HTTP access, incremental delivery, and cache behavior."""
from contextlib import contextmanager
import json
import os
import shutil
import threading
import time
from types import SimpleNamespace
import unittest
import urllib.request
from unittest.mock import patch

import ai
import server
import character_voices
from read_aloud import VOICES
from kokoro_service import SEGMENT_LIMITS, KokoroWriter, Mp3Stream, SpeechServer, segments
from narration_choices import prose_for_read_aloud, public_body
from read_aloud import PREVIEW_TEXT, RecentVoices, spoken_text
import test_flow


class TextEngine:
    """A stand-in for Kokoro whose audio for each segment is speak()'s bytes."""
    speaker = 3

    def __init__(self):
        self.calls = []

    def speak(self, speaker, text):
        self.calls.append(text)
        return text.encode()

    def open(self, speaker, sink):
        engine = self

        class Writer:
            def say(self, text, speaker):
                sink(engine.speak(speaker, text))
                return len(text) / 10  # Seconds of audio, as Kokoro's writer reports.

            def close(self):
                pass

            def abort(self):
                pass

        return Writer()


def wait_until(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)
    return True


class ReadAloudTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    ready_save = test_flow.FlowTest.ready_save
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error

    @contextmanager
    def speech(self, engine):
        with SpeechServer(0, engine) as origin:
            worker = threading.Thread(target=origin.serve_forever, daemon=True)
            worker.start()
            try:
                with patch.dict(os.environ, {'TABLEFORGE_KOKORO_PORT': str(origin.server_port)}):
                    yield origin
            finally:
                origin.shutdown()
                worker.join(timeout=3)

    def test_spoken_text_preserves_prose_and_discards_internal_metadata(self):
        body = ('## The mine\n> **Alicia** whispers.\n- Roll \x602d6\x60.\n'
                '[Map](https://example.com/map) [Location: Mine]\n'
                '\x60\x60\x60tableforge-choices\nsecret choices\n\x60\x60\x60\nThe torch goes out. '
                '[[TABLEFORGE_COMBAT:START]]')
        self.assertEqual(spoken_text(body), 'The mine\nAlicia whispers.\nRoll 2d6.\nMap \n\nThe torch goes out.')
        self.assertEqual(spoken_text('The door shuts. [[TABLEFORGE_CHO'), 'The door shuts.')

    def test_only_saved_ai_narration_can_stream_and_replay(self):
        line = 'The lantern sputters as the group reaches the last steps of the bridge.'
        prose = '**'+line+'**\n\n'+('A whisper floats out from beneath the walkway. '*4)+'What do you do?'
        save_id = self.ready_save()
        url = f'/api/saves/{save_id}'
        player = self.api(url)['players'][0]['id']
        groups = [{'playerId': None, 'options': ['Call to the guard.']},
                  {'playerId': player, 'options': ['Inspect the *loose* stone.']}]
        body = prose + '\n\n\x60\x60\x60tableforge-choices\n' + json.dumps({'groups': groups}) + '\n\x60\x60\x60'
        with patch.object(ai, 'current_provider', return_value=test_flow.FakeProvider(body)):
            saved = self.api(url+'/advance', {})
        self.assertIn('Call to the guard.', saved['messages'][-1]['body'])
        self.assertEqual(len(saved['messages'][-1]['choices']['groups']), 2)
        message = saved['messages'][-1]['id']
        audio_url = f'{url}/read-aloud/{message}?playerId={player}'
        with patch.dict(os.environ, {'TABLEFORGE_KOKORO_PORT': ''}):
            self.assertNotIn('readAloud', self.api(url)['activity'])
            self.assertIn('disabled', self.api_error(audio_url)['error'])

        started_second = threading.Event()
        release = threading.Event()

        class Engine(TextEngine):
            def speak(self, speaker, text):
                self.calls.append(text)
                if len(self.calls) == 2:
                    started_second.set()
                    if not release.wait(5):
                        raise ValueError('second speech segment timed out in test')
                return text.encode()

        engine = Engine()
        with self.speech(engine):
            self.assertTrue(self.api(url)['activity']['readAloud'])
            self.assertIn('Join this table', self.api_error(audio_url.replace(player, 'wrong'))['error'])
            self.assertIn('saved AI-DM', self.api_error(f'{url}/read-aloud/{saved["messages"][0]["id"]}'
                                                        f'?playerId={player}')['error'])
            self.assertIn('saved AI-DM', self.api_error(f'{url}/read-aloud/999999?playerId={player}')['error'])
            self.assertFalse(engine.calls)
            with urllib.request.urlopen(self.base+audio_url, timeout=5) as response:
                try:
                    self.assertTrue(response.chunked)
                    self.assertEqual(response.headers.get_content_type(), 'audio/mpeg')
                    self.assertEqual(response.headers['Cache-Control'], 'no-store')
                    first = response.read1(8192)
                    self.assertTrue(first.startswith(line.encode()))
                    self.assertTrue(started_second.wait(3))
                    self.assertEqual(self.api(url)['messages'], saved['messages'])
                finally:
                    release.set()
                content = first + response.read()
            with urllib.request.urlopen(self.base+audio_url, timeout=5) as replay:
                self.assertEqual(replay.read(), content)
                self.assertFalse(replay.chunked)
            self.assertEqual(content, ''.join(engine.calls).encode())
            self.assertGreaterEqual(len(engine.calls), 2)
            self.assertEqual(' '.join(engine.calls), ' '.join(spoken_text(prose).split()))

    def test_speech_segments_end_at_sentences_or_clauses(self):
        sentence = ('Caravaggio checks the eastern table for traps, then reads the folded sheet '
                    'and examines the silver grit.')
        text = (sentence + ' The dust smells faintly of iron. Somewhere below, water drips.\n\n'
                'A door creaks open behind you, and the lantern gutters as cold air spills across '
                'the flagstones toward the stair.')
        parts = list(segments(text))
        self.assertEqual(parts[0], sentence)
        self.assertEqual(' '.join(parts), ' '.join(text.split()))
        for part in parts:
            self.assertRegex(part, r'[.!?]$')
        self.assertEqual(list(segments('Yes.\n\nThe guard nods.')), ['Yes.', 'The guard nods.'])

        long_sentence = ('The long hall stretches before you, its walls lined with tapestries of forgotten '
                         'kings, each one faded to the color of old bone; at the far end a single brazier '
                         'burns, and beside it stands a figure in grey—motionless, patient, waiting.')
        parts = list(segments(long_sentence))
        self.assertGreater(len(parts), 1)
        self.assertLessEqual(len(parts[0]), SEGMENT_LIMITS[0])
        for part in parts[:-1]:
            self.assertRegex(part, r'[,;—]$')
        self.assertEqual(''.join(parts).replace(' ', ''), long_sentence.replace(' ', ''))

    def test_only_exact_structured_footer_is_removed(self):
        prose = 'The sign has two lines.\n\n- Keep left.\n- Stay dry.\n\nWhat now?'
        choices = {'groups': [{'playerId': 'p1', 'options': [{'letter': 'A', 'text': 'Cross [carefully].'}]}]}
        saved = public_body(prose, choices, [{'id': 'p1', 'character': 'Character at the time'}])
        self.assertEqual(prose_for_read_aloud(saved, choices), prose)
        self.assertEqual(prose_for_read_aloud(saved, None), saved)
        changed = saved + '\n\nA final ray of light falls across the door.'
        self.assertEqual(prose_for_read_aloud(changed, choices), changed)

    def test_voice_preview_uses_selected_or_default_voice_without_an_adventure(self):
        url = '/api/read-aloud/preview'
        calls = []

        class Engine(TextEngine):
            speaker = 25

            def speak(self, speaker, text):
                calls.append((speaker, text))
                return text.encode()

        with patch.dict(os.environ, {'TABLEFORGE_KOKORO_PORT': ''}):
            self.assertIn('disabled', self.api_error(url)['error'])
        with self.speech(Engine()):
            self.assertIn('available Read Aloud voice', self.api_error(url+'?voice=unknown')['error'])
            for suffix in ['', '?voice=george&text=ignored', '?voice=george', '?voice=emma']:
                with urllib.request.urlopen(self.base+url+suffix, timeout=5) as audio:
                    self.assertEqual(audio.headers.get_content_type(), 'audio/mpeg')
                    self.assertEqual(audio.read(), PREVIEW_TEXT.encode())
        self.assertEqual(calls, [(25, PREVIEW_TEXT), (26, PREVIEW_TEXT), (21, PREVIEW_TEXT)])

    def test_selected_voices_are_discoverable_and_cached_independently(self):
        save_id = self.ready_save()
        url = f'/api/saves/{save_id}'
        with patch.object(ai, 'current_provider', return_value=test_flow.FakeProvider('A fox stops.')):
            saved = self.api(url+'/advance', {})
        player = saved['players'][0]['id']
        message = saved['messages'][-1]['id']
        audio_url = f'{url}/read-aloud/{message}?playerId={player}'
        calls = []

        class Engine(TextEngine):
            speaker = 25

            def speak(self, speaker, text):
                calls.append(speaker)
                return f'{speaker}:{text}'.encode()

        with self.speech(Engine()):
            voices = self.api('/api/runtime')['readAloudVoices']
            self.assertEqual([voice['id'] for voice in voices], (
                'alloy aoede bella heart jessica kore nicole nova river sarah sky '
                'adam echo eric fenrir liam michael onyx puck santa '
                'alice emma isabella lily daniel fable george lewis').split())
            self.assertEqual([voice['group'] for voice in voices],
                             ['American English · Female'] * 11 + ['American English · Male'] * 9 +
                             ['British English · Female'] * 4 + ['British English · Male'] * 4)
            self.assertIn('available Read Aloud voice', self.api_error(audio_url+'&voice=unknown')['error'])
            for suffix, speaker in [('', 25), ('&voice=george', 26), ('&voice=daniel', 24),
                                    ('&voice=george', 26), ('&voice=fable', 25),
                                    ('&voice=heart', 3), ('&voice=alloy', 0), ('&voice=lewis', 27)]:
                with urllib.request.urlopen(self.base+audio_url+suffix, timeout=5) as audio:
                    self.assertEqual(audio.read(), f'{speaker}:A fox stops.'.encode())
            self.assertEqual(calls, [25, 26, 24, 3, 0, 27])

    def advance(self, save_id, text):
        url = f'/api/saves/{save_id}'
        for player in self.api(url)['players']:
            self.api(url+'/ready', {'playerId': player['id'], 'ready': True})
        with patch.object(ai, 'current_provider', return_value=test_flow.FakeProvider(text)):
            return self.api(url+'/advance', {})

    def test_character_voices_switch_without_changing_chat_or_the_listener_default(self):
        save_id = self.ready_save()
        prose = 'Flor sets down her ale. “No reports.” She glances away. “Quietly.” What do you do?'
        footer = '\n```tableforge-choices\n{"groups":[],"speakers":["Flor","Flor"]}\n```'
        cast = [{'name': 'Flor Parhe', 'gender': 'female'}]
        with patch('ai.cast_identity', return_value=cast):
            state = self.advance(save_id, prose + footer)
        message = state['messages'][-1]
        self.assertEqual(message['body'], prose)
        self.assertNotIn('speakers', message)
        self.assertIsNone(message['choices'])
        with server.db() as conn:
            primary, backup = character_voices.assignments(conn, save_id)['flor']
            self.assertNotEqual(primary, backup)
            for voice in (primary, backup):
                self.assertTrue(VOICES[voice][1].endswith('Female'))
            self.assertFalse(character_voices.script(conn, save_id, message['id'], 'Changed'))
        url = (f"{self.base}/api/saves/{save_id}/read-aloud/{message['id']}"
               f"?playerId={state['players'][0]['id']}")

        class Engine(TextEngine):
            def speak(self, speaker, text):
                return f'[{speaker}]{text}'.encode()

        with self.speech(Engine()):
            def play(params):
                with urllib.request.urlopen(url + params, timeout=5) as audio:
                    return audio.read().decode()
            for voice, flor in [('george', primary), (primary, backup), ('george', primary)]:
                n, f = VOICES[voice][0], VOICES[flor][0]
                self.assertEqual(play('&cast=1&voice=' + voice),
                                 f'[{n}]Flor sets down her ale.[{f}]No reports.[{n}]She glances away.'
                                 f'[{f}]Quietly.[{n}]What do you do?')
            self.assertNotIn(f'[{VOICES[primary][0]}]', play('&voice=george'))
            default_flor = backup if primary == 'heart' else primary
            self.assertIn(f'[{VOICES[default_flor][0]}]Quietly.', play('&cast=1'))
        self.advance(save_id, '“Yes.” Flor nods. “Of course.”' + footer)
        with server.db() as conn:
            self.assertEqual(character_voices.assignments(conn, save_id), {'flor': (primary, backup)})
            self.assertEqual(conn.execute('SELECT count(*) FROM speech_scripts WHERE save_id=?',
                                          (save_id,)).fetchone()[0], 2)

        path = f'/api/saves/{save_id}/character-voices'
        player = state['players'][0]['id']
        self.assertIn('Pilot', self.api_error(path + '?playerId=' + player)['error'])
        roster = self.api(path + '?playerId=' + player + '&pilot=true')
        self.assertEqual(roster, [{'name': 'flor', 'voice': primary, 'alternate': backup}])
        change = dict(playerId=player, name='flor', voice=backup, previous=primary)
        self.assertIn('Pilot', self.api_error(path, change)['error'])
        change['pilot'] = True
        self.assertEqual(self.api(path, change), [{'name': 'flor', 'voice': backup, 'alternate': primary}])
        self.assertIn('changed', self.api_error(path, change)['error'])
        with self.speech(Engine()):
            self.assertTrue(self.api('/api/runtime')['characterVoices'])
            self.assertIn(f'[{VOICES[backup][0]}]Quietly.', play('&cast=1&voice=george'))

    def test_single_label_for_interrupted_speech_and_read_only_replay(self):
        save_id = self.ready_save()
        prose = ('Lon laughs.\n\n“That’s me.” He smiles at the painting. '
                 '“Mother sang this twice: ‘When the wanderer eats with us.’”\n\nWhat do you say?')
        footer = '\n\n```tableforge-choices\n{"groups":[],"speakers":["Lon"]}\n```\n[Location: Area 2; Arrival: opening-23-11-1-1]'
        message = self.advance(save_id, prose + footer)['messages'][-1]
        self.assertEqual(message['body'], prose)
        with server.db() as conn:
            key = (save_id, message['id'])
            script = character_voices.script(conn, *key, prose)
            self.assertEqual([prose[a:b] for a, b, *_ in script],
                             ['“That’s me.”', '“Mother sang this twice: ‘When the wanderer eats with us.’”'])
            self.assertEqual(script[0][2:], script[1][2:])
            # Simulate a message published by the previous build.
            self.assertEqual(conn.execute('DELETE FROM speech_scripts WHERE save_id=? AND message_id=?', key).rowcount, 1)
            before = conn.total_changes
            self.assertEqual(character_voices.script(conn, *key, prose), script)
            self.assertFalse(character_voices.script(conn, *key, prose + ' Altered.'))
            self.assertEqual(conn.total_changes, before)
        for gap in ('George asks,', 'He smiles. Garnet says,', '\nShe pauses.', 'The sign reads'):
            text = f'Lon says “Yes.” {gap} “No.”'
            self.assertFalse(character_voices.repeated_turn(text, character_voices.quotes(text), ['Lon']))

    def test_character_voices_ignore_hidden_names_players_and_mismatched_labels(self):
        save_id = self.ready_save()
        for labels in (['Secret Name', 'George'], ['Flor'], [None, {}]):
            footer = '\n```tableforge-choices\n' + json.dumps({'groups': [], 'speakers': labels}) + '\n```'
            message = self.advance(save_id, 'Flor asks, "Who?" George replies, "Me."' + footer)['messages'][-1]
            self.assertNotIn('speakers', message['body'])
        with server.db() as conn:
            self.assertFalse(character_voices.assignments(conn, save_id))

    def test_script_keeps_cast_aliases_and_never_voices_a_hidden_identity_or_choices(self):
        save_id = self.ready_save()
        cast = [{'name': 'Flor Parhe', 'gender': 'female'}, {'name': 'Lon', 'gender': 'male'}]
        labels = {'speakers': ['Flor', 'Lon', None], 'groups': [
            {'playerId': None, 'options': ['I say "yes".', 'I leave.']}]}
        prose = 'Flor says "Stay." Lon says "Go." The sign reads "Office". What do you do?'
        def footer(data):
            return '\n```tableforge-choices\n' + json.dumps(data) + '\n```'
        with patch('ai.cast_identity', return_value=cast):
            first = self.advance(save_id, prose + footer(labels))['messages'][-1]
            self.advance(save_id, 'Flor Parhe says "Yes."' + footer({'speakers': ['Flor Parhe'], 'groups': []}))
            self.advance(save_id, 'A masked guest says "No."' + footer({'speakers': ['Flor'], 'groups': []}))
        self.assertTrue(first['choices'])
        with server.db() as conn:
            self.assertEqual(set(character_voices.assignments(conn, save_id)), {'flor', 'lon'})
            lines = character_voices.script(conn, save_id, first['id'], prose)
            self.assertEqual([prose[a:b] for a,b,*_ in lines], ['"Stay."', '"Go."'])
            self.assertEqual(conn.execute('SELECT count(*) FROM speech_scripts WHERE save_id=?',
                                          (save_id,)).fetchone()[0], 2)

    def test_listeners_share_one_clip_and_new_narration_is_prepared(self):
        first_text = 'The bell tolls once. Dust drifts from the rafters. Something shifts below.'
        second_text = 'The trapdoor creaks open. A cold draft rises. What do you do?'
        save_id = self.ready_save()
        url = f'/api/saves/{save_id}'
        player = self.api(url)['players'][0]['id']
        release = threading.Event()

        class Engine(TextEngine):
            def speak(self, speaker, text):
                self.calls.append(text)
                if not release.wait(5):
                    raise ValueError('speech was not released in test')
                return text.encode()

        engine = Engine()
        with self.speech(engine) as origin:
            # Nobody at this table has listened yet, so publishing prepares nothing.
            saved = self.advance(save_id, first_text)
            self.assertFalse(origin.active or engine.calls)
            audio_url = f'{url}/read-aloud/{saved["messages"][-1]["id"]}?playerId={player}'
            heard = []

            def listen():
                with urllib.request.urlopen(self.base+audio_url, timeout=10) as audio:
                    heard.append(audio.read())

            listeners = [threading.Thread(target=listen) for _ in range(2)]
            for listener in listeners:
                listener.start()
            # Both listeners wait on the same clip instead of the second being turned away.
            self.assertTrue(wait_until(lambda: [clip.listeners for clip in origin.active.values()] == [2]))
            release.set()
            for listener in listeners:
                listener.join(timeout=10)
            self.assertEqual(heard, [''.join(segments(first_text)).encode()] * 2)
            self.assertEqual(engine.calls, list(segments(first_text)))

            # Having listened, the table gets the next narration prepared before anyone clicks.
            saved = self.advance(save_id, second_text)
            message = saved['messages'][-1]['id']
            prepared = list(segments(second_text))
            self.assertTrue(wait_until(lambda: engine.calls[-len(prepared):] == prepared and not origin.active))
            calls = len(engine.calls)
            with urllib.request.urlopen(f'{self.base}{url}/read-aloud/{message}?playerId={player}',
                                        timeout=5) as audio:
                self.assertFalse(audio.chunked)
                self.assertEqual(audio.read(), ''.join(prepared).encode())
            self.assertEqual(len(engine.calls), calls)

    def test_journal_records_how_long_clips_and_requests_take(self):
        text = 'The bell tolls once. Dust drifts from the rafters and settles on the stair.'
        lines = []
        playing = threading.Event()

        class Engine(TextEngine):
            def speak(self, speaker, text):
                if self.calls and not playing.wait(5):  # Later segments follow the first audio.
                    raise ValueError('playback did not start in test')
                return super().speak(speaker, text)

        with patch('kokoro_service.log', lines.append), self.speech(Engine()) as origin:
            def post(action):
                request = urllib.request.Request(
                    f'http://127.0.0.1:{origin.server_port}/{action}/george',
                    data=json.dumps({'text': text}).encode(), headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(request, timeout=5) as response:
                    playing.set()
                    return response.read()

            post('speech')
            self.assertTrue(wait_until(lambda: any(line.startswith('request') for line in lines)))
            post('speech')
            post('prepare')
            self.assertTrue(wait_until(lambda: len(lines) == 4))
        clip, made, again, prepared = sorted(lines, key=lambda line: not line.startswith('clip'))
        audio = len(''.join(segments(text))) / 10
        self.assertRegex(clip, rf'^clip george: {len(text)} chars in 2 segments, {audio:.1f} s of audio made in '
                               r'[\d.]+ s.*waited [\d.]+ s for its turn, first audio after [\d.]+ s; heard by 1; '
                               r'segment seconds made/audio: [\d.]+/2\.0, [\d.]+/5\.4$')
        self.assertRegex(made, r'^request george \(new\): first audio after [\d.]+ s, streamed after [\d.]+ s$')
        self.assertRegex(again, r'^request george \(cached\): first audio after [\d.]+ s, sent whole after')
        self.assertEqual(prepared, 'prepare george: cached')

    def test_recent_voices_are_prepared_once_per_message(self):
        now = [0.0]
        voices = RecentVoices(clock=lambda: now[0])
        self.assertEqual(voices.claim('save', 1), [])
        voices.record('save', None)
        now[0] += 5
        voices.record('save', 'george')
        self.assertEqual(voices.claim('save', 2), ['george', None])
        self.assertEqual(voices.claim('save', 2), [])
        self.assertEqual(voices.claim('other', 2), [])
        now[0] += RecentVoices.WINDOW + 1
        self.assertEqual(voices.claim('save', 3), [])

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg is not installed')
    def test_voice_changes_use_one_encoder_with_pauses_only_between_speakers(self):
        calls, audio = [], bytearray()

        def generate(text, sid, speed):
            calls.append((text, sid))
            return SimpleNamespace(samples=[0.01] * 6000, sample_rate=24000)

        writer = KokoroWriter(SimpleNamespace(generate=generate), 3, audio.extend)
        writer.say('First line is dialogue.', 21)
        writer.say('Second sentence.', 21)
        writer.say('Narration.', 3)
        writer.say('Dialogue again.', 21)
        writer.close()
        self.assertEqual([sid for _, sid in calls], [21, 21, 3, 21])
        # One second of speech plus two 200 ms pauses at 128 kb/s, with MP3 padding.
        self.assertTrue(22200 <= len(audio) < 24200, len(audio))

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg is not installed')
    def test_one_encoder_streams_each_segment_as_it_arrives(self):
        received = bytearray()
        lock = threading.Lock()

        def sink(chunk):
            with lock:
                received.extend(chunk)

        second = b'\0' * (24000 * 4)  # One second of 24 kHz float silence.
        encoder = Mp3Stream(24000, sink)
        encoder.write(second)
        # FFmpeg must not wait for more input (or the end) before sending audio.
        self.assertTrue(wait_until(lambda: len(received) > 8000, timeout=5))
        encoder.write(second)
        encoder.close()
        # About two seconds at 128 kbps, with no extra headers between segments.
        self.assertTrue(30000 < len(received) < 36000, len(received))
        self.assertNotIn(b'ID3', bytes(received))

    def test_relay_waits_longer_than_the_speech_service_allows_between_chunks(self):
        import read_aloud
        from kokoro_service import FIRST_AUDIO_WAIT
        with patch('read_aloud.http.client.HTTPConnection') as connection:
            read_aloud.connect(1, 'A fox stops.')
        timeout = connection.call_args.kwargs['timeout']
        self.assertGreater(timeout, read_aloud.STALL_TIMEOUT)
        self.assertGreater(timeout, FIRST_AUDIO_WAIT)

    def test_table_speaker_claims_take_over_and_lapse_without_renewal(self):
        from table_speaker import HOLD_SECONDS, TableSpeakers
        now = [0.0]
        speakers = TableSpeakers(clock=lambda: now[0])
        self.assertIsNone(speakers.current('save'))
        speakers.change('save', 'dan', 'device-dan-1', 'claim')
        self.assertEqual(speakers.current('save'), {'playerId': 'dan', 'device': 'device-dan-1'})
        speakers.change('save', 'mia', 'device-mia-1', 'claim')  # Anyone may take over.
        speakers.change('save', 'dan', 'device-dan-1', 'renew')  # The old holder cannot win it back by renewing.
        speakers.change('save', 'dan', 'device-dan-1', 'release')
        self.assertEqual(speakers.current('save')['playerId'], 'mia')
        self.assertIsNone(speakers.current('other'))
        now[0] += HOLD_SECONDS - 1
        speakers.change('save', 'mia', 'device-mia-1', 'renew')
        now[0] += HOLD_SECONDS - 1
        self.assertEqual(speakers.current('save')['device'], 'device-mia-1')
        now[0] += 2
        self.assertIsNone(speakers.current('save'))  # A closed laptop stops renewing.
        speakers.change('save', 'mia', 'device-mia-1', 'renew')
        self.assertIsNone(speakers.current('save'))
        speakers.change('save', 'mia', 'device-mia-1', 'claim')
        speakers.change('save', 'mia', 'device-mia-1', 'release')
        self.assertIsNone(speakers.current('save'))
        for device, action in [('short', 'claim'), ('bad device!', 'claim'), (None, 'claim'), ('device-mia-1', 'steal')]:
            with self.assertRaises(ValueError):
                speakers.change('save', 'mia', device, action)

    def test_table_speaker_is_shared_with_the_table(self):
        save_id = self.ready_save()
        url = f'/api/saves/{save_id}'
        dan, mia = [player['id'] for player in self.api(url)['players']]
        claim = lambda player, device, action: self.api(url+'/table-speaker',
                                                        {'playerId': player, 'device': device, 'action': action})
        with patch.dict(os.environ, {'TABLEFORGE_KOKORO_PORT': ''}):
            self.assertIn('disabled', self.api_error(url+'/table-speaker',
                                                     {'playerId': dan, 'device': 'device-dan-1', 'action': 'claim'})['error'])
        with self.speech(TextEngine()):
            self.assertNotIn('tableSpeaker', self.api(url)['activity'])
            self.assertIn('player in this save', self.api_error(url+'/table-speaker',
                {'playerId': 'stranger', 'device': 'device-x-0001', 'action': 'claim'})['error'])
            self.assertEqual(claim(dan, 'device-dan-1', 'claim')['tableSpeaker'],
                             {'playerId': dan, 'device': 'device-dan-1'})
            self.assertEqual(self.api(url)['activity']['tableSpeaker']['playerId'], dan)
            self.assertEqual(claim(mia, 'device-mia-1', 'claim')['tableSpeaker']['playerId'], mia)
            self.assertEqual(claim(dan, 'device-dan-1', 'release')['tableSpeaker']['playerId'], mia)
            self.assertNotIn('tableSpeaker', claim(mia, 'device-mia-1', 'release'))
