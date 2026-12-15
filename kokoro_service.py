"""Optional CPU speech service. Run in a separate venv on the TableForge host."""
import argparse
from array import array
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import threading
import time

from read_aloud import MAX_AUDIO, MAX_TEXT, STALL_TIMEOUT, VOICES, send_audio

MAX_CACHED_CLIPS = 8
MAX_CACHED_AUDIO = 3 * 1024 * 1024
MAX_ACTIVE_CLIPS = 6
FIRST_AUDIO_WAIT = 12  # Answer well within TableForge's connection timeout.
CLIP_DEADLINE = 180
# Segment size limits: a short first segment starts playback sooner, and later
# segments grow while the browser plays what it already has.
SEGMENT_LIMITS = (120, 160, 240)
VOICE_NAMES = {speaker: name for name, (speaker, _) in VOICES.items()}
SENTENCE_BREAK = re.compile(r'(?<=[.!?…])\s+|(?<=[.!?…]["”’])\s+|\n+')
CLAUSE_BREAK = re.compile(r'(?<=[,;:—–])\s+|(?<=[—–])(?=\S)')


def sentence_units(sentence, limit):
    """Kokoro reads each segment as a finished utterance, so a sentence is split only
    when it is too long for one segment, and then at clause punctuation first."""
    if len(sentence) <= limit:
        return [sentence]
    units = []
    for clause in CLAUSE_BREAK.split(sentence):
        units.extend(textwrap.wrap(clause, width=limit, break_on_hyphens=False))
    return units


def segments(text):
    """Start with the first sentence alone, then group whole sentences into larger segments."""
    limits = iter(SEGMENT_LIMITS)
    limit = next(limits)
    current = ''
    first = True
    for sentence in SENTENCE_BREAK.split(text):
        if not any(character.isalnum() for character in sentence):
            continue
        for unit in sentence_units(sentence, limit):
            if current and len(current) + len(unit) + 1 > limit:
                yield current
                current = ''
                first = False
                limit = next(limits, limit)
            current = f'{current} {unit}'.strip()
        if first and current:
            yield current
            current = ''
            first = False
            limit = next(limits, limit)
    if current:
        yield current


def voiced_parts(text, script, narrator):
    """Key clips by the actual performance. Derive every word from the public prose."""
    if not isinstance(script, list) or len(script) > 64:
        raise ValueError('Invalid script')
    parts, cursor = [], 0
    for span in script:
        if not isinstance(span, list) or len(span) != 4:
            raise ValueError('Invalid span')
        start, end, primary, alternate = span
        if (type(start) is not int or type(end) is not int or not cursor <= start < end <= len(text)
                or primary not in VOICES or alternate not in VOICES or primary == alternate
                or text[start] + text[end-1] not in ('“”', '""') or end-start < 3):
            raise ValueError('Invalid dialogue')
        speaker = VOICES[primary][0]
        if speaker == narrator:
            speaker = VOICES[alternate][0]
        if start > cursor:
            parts.append((narrator, text[cursor:start]))
        parts.append((speaker, text[start+1:end-1]))
        cursor = end
    if cursor < len(text):
        parts.append((narrator, text[cursor:]))
    return tuple(parts)


def log(message):
    """One line in the service's journal (journalctl -u tableforge-kokoro.service)."""
    print(f'Read Aloud {message}', flush=True)


def voice_name(speaker):
    return VOICE_NAMES.get(speaker, f'speaker {speaker}')


def encoder_command(sample_rate):
    return ['ffmpeg', '-hide_banner', '-loglevel', 'error',
            # By default FFmpeg reads 5 MB of input to analyze it before encoding anything.
            '-probesize', '32', '-analyzeduration', '0',
            '-f', 'f32le', '-ar', str(sample_rate), '-ac', '1', '-i', 'pipe:0',
            '-codec:a', 'libmp3lame', '-b:a', '128k', '-write_xing', '0', '-id3v2_version', '0',
            '-flush_packets', '1', '-f', 'mp3', 'pipe:1']


class Mp3Stream:
    """One encoder per clip, so speech segments join without restarts or padding gaps."""

    def __init__(self, sample_rate, sink):
        self.process = subprocess.Popen(encoder_command(sample_rate), stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.error = None
        self.reader = threading.Thread(target=self.drain, args=(sink,), daemon=True)
        self.reader.start()

    def drain(self, sink):
        try:
            while chunk := self.process.stdout.read1(8192):
                sink(chunk)
        except (OSError, ValueError) as error:
            self.error = error
            self.process.kill()

    def write(self, pcm):
        try:
            self.process.stdin.write(pcm)
            self.process.stdin.flush()
        except OSError as error:
            raise ValueError('FFmpeg stopped accepting speech') from error

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired) as error:
            self.abort()
            raise ValueError('FFmpeg could not finish the speech') from error
        self.reader.join(timeout=10)
        if self.error or self.process.returncode:
            raise ValueError('FFmpeg could not encode the speech')

    def abort(self):
        self.process.kill()
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.process.wait()
        self.reader.join(timeout=10)


class KokoroWriter:
    """Speaks one clip's segments, in order, into its encoder."""

    def __init__(self, tts, speaker, sink):
        self.tts = tts
        self.speaker = speaker
        self.spoken = False
        self.sink = sink
        self.encoder = None

    def say(self, text, speaker):
        """Speak one segment and return how many seconds of audio it made."""
        audio = self.tts.generate(text, sid=speaker, speed=1.0)
        if not audio.samples:
            raise ValueError('Kokoro returned no speech.')
        samples = array('f', audio.samples)
        if sys.byteorder != 'little':
            samples.byteswap()
        if self.encoder is None:
            self.encoder = Mp3Stream(audio.sample_rate, self.sink)
        if self.speaker != speaker and self.spoken:
            self.encoder.write(bytes(int(audio.sample_rate * 0.20) * 4))
        self.speaker = speaker
        self.spoken = True
        self.encoder.write(samples.tobytes())
        return len(samples) / audio.sample_rate

    def close(self):
        if self.encoder:
            self.encoder.close()

    def abort(self):
        if self.encoder:
            self.encoder.abort()


class Kokoro:
    def __init__(self, model_dir, speaker, threads):
        import sherpa_onnx

        model = model_dir / 'model.onnx'
        if not model.is_file():
            model = model_dir / 'model.int8.onnx'
        config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(model), voices=str(model_dir / 'voices.bin'),
                tokens=str(model_dir / 'tokens.txt'), data_dir=str(model_dir / 'espeak-ng-data'),
                lexicon=str(model_dir / 'lexicon-us-en.txt')),
            num_threads=threads, provider='cpu'))
        if not config.validate():
            raise ValueError('Check the extracted Kokoro v1.0 model files.')
        self.tts = sherpa_onnx.OfflineTts(config)
        self.speaker = speaker
        if not 0 <= speaker < self.tts.num_speakers:
            raise ValueError('Kokoro speaker ID is out of range.')

    def open(self, speaker, sink):
        return KokoroWriter(self.tts, speaker, sink)


class SpeechUnavailable(Exception):
    pass


class Clip:
    """One performance, made once and read by any number of listeners."""

    def __init__(self, parts):
        self.chars = sum(len(text) for _, text in parts)
        self.segments = ((speaker, segment) for speaker, text in parts for segment in segments(text))
        self.data = bytearray()
        self.writer = None
        self.done = False
        self.failed = False
        self.listeners = 0
        self.requests = 0  # Players who asked to hear it while it was being made.
        self.created = time.monotonic()
        self.deadline = self.created + CLIP_DEADLINE
        self.started = None      # When its first segment began.
        self.first_audio = None  # When its first MP3 bytes arrived.
        self.made = []           # (seconds to make, seconds of audio) for each segment.
        self.changed = threading.Condition()

    def add(self, chunk):
        with self.changed:
            if len(self.data) + len(chunk) > MAX_AUDIO:
                raise ValueError('Kokoro audio exceeded the size limit')
            if self.first_audio is None:
                self.first_audio = time.monotonic()
            self.data.extend(chunk)
            self.changed.notify_all()

    def finish(self, failed=False):
        with self.changed:
            self.done = True
            self.failed = failed
            self.changed.notify_all()

    def complete(self):
        with self.changed:
            return self.done and not self.failed

    def read(self, offset, timeout):
        """Audio after offset, or b'' once the clip is complete."""
        with self.changed:
            if not self.changed.wait_for(lambda: len(self.data) > offset or self.done, timeout):
                raise SpeechUnavailable('Kokoro speech stalled')
            if len(self.data) > offset:
                return bytes(self.data[offset:])
            if self.failed:
                raise SpeechUnavailable('Kokoro speech ended early')
            return b''

    def summary(self):
        """How long the clip took to make, for the journal."""
        now = time.monotonic()
        making = sum(made for made, _ in self.made)
        audio = sum(seconds for _, seconds in self.made)
        speed = f' ({audio / making:.1f}x real time)' if making and audio else ''
        waited = 'never started' if self.started is None else f'waited {self.started - self.created:.1f} s for its turn'
        first = 'no audio' if self.first_audio is None else f'first audio after {self.first_audio - self.created:.1f} s'
        parts = ', '.join(f'{made:.1f}/{seconds:.1f}' for made, seconds in self.made)
        return (f'{self.chars} chars in {len(self.made)} segments, {audio:.1f} s of audio made in '
                f'{making:.1f} s{speed}, {now - self.created:.1f} s in all; {waited}, '
                f'{first}; heard by {self.requests}; segment seconds made/audio: {parts or "none"}')


class SpeechServer(ThreadingHTTPServer):
    def __init__(self, port, engine):
        super().__init__(('127.0.0.1', port), SpeechHandler)
        self.engine = engine
        self.clips = threading.Condition()
        self.active = OrderedDict()  # Clips being made, in turn order.
        self.cache = OrderedDict()   # Completed clips, least recently used first.
        self.closed = False
        # One synthesis at a time keeps Kokoro's two threads to itself.
        self.worker = threading.Thread(target=self.work, daemon=True)
        self.worker.start()

    def clip(self, speaker, parts, listen):
        """(clip, 'new', 'joined' or 'cached') for this text and voice, started if needed;
        (None, 'busy') when too many are being made."""
        key = (speaker, parts)
        with self.clips:
            clip, source = self.active.get(key), 'joined'
            if clip is None:
                clip, source = self.cache.get(key), 'cached'
                if clip is not None:
                    self.cache.move_to_end(key)
            if clip is None:
                if len(self.active) >= MAX_ACTIVE_CLIPS:
                    return None, 'busy'
                clip, source = Clip(parts), 'new'
                self.active[key] = clip
                self.clips.notify_all()
            if listen:
                clip.listeners += 1
                if source != 'cached':
                    clip.requests += 1
            return clip, source

    def release(self, clip):
        with self.clips:
            clip.listeners -= 1

    def next_turn(self):
        with self.clips:
            self.clips.wait_for(lambda: self.active or self.closed)
            if self.closed:
                return None
            # Clips someone is waiting to hear go first. Each turn makes one segment, so
            # a new request starts after at most one segment of other work.
            key = next((key for key, clip in self.active.items() if clip.listeners), next(iter(self.active)))
            self.active.move_to_end(key)
            clip = self.active[key]
            return key, clip, clip.listeners

    def retire(self, key, clip):
        with self.clips:
            self.active.pop(key, None)
            if clip.complete() and len(clip.data) <= MAX_CACHED_AUDIO:
                self.cache[key] = clip
                if len(self.cache) > MAX_CACHED_CLIPS:
                    self.cache.popitem(last=False)

    def work(self):
        while (turn := self.next_turn()) is not None:
            self.step(*turn)

    def step(self, key, clip, listeners):
        try:
            if not listeners and len(clip.data) > MAX_CACHED_AUDIO:
                raise ValueError('nobody is listening and the clip is too long to keep')
            if time.monotonic() >= clip.deadline:
                raise ValueError('Kokoro generation timed out')
            if clip.writer is None:
                clip.writer = self.engine.open(key[0], clip.add)
            segment = next(clip.segments, None)
            if segment is not None:
                began = time.monotonic()
                if clip.started is None:
                    clip.started = began
                speaker, words = segment
                seconds = clip.writer.say(words, speaker)
                clip.made.append((time.monotonic() - began, seconds or 0))
                return
            clip.writer.close()
            clip.finish()
            log(f'clip {voice_name(key[0])}: {clip.summary()}')
        except Exception as error:  # Keep the worker alive for the next clip.
            log(f'clip {voice_name(key[0])} stopped ({error}): {clip.summary()}')
            if clip.writer:
                clip.writer.abort()
            clip.finish(failed=True)
        self.retire(key, clip)

    def server_close(self):
        with self.clips:
            self.closed = True
            self.clips.notify_all()
        super().server_close()


class SpeechHandler(BaseHTTPRequestHandler):
    def local_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        if self.path != '/voices' or not self.local_host():
            return self.send_error(404)
        body = json.dumps(list(VOICES)).encode()
        self.send_response(200)
        self.send_header('X-TableForge-Character-Voices', '1')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        """('speech' or 'prepare', speaker) for /speech, /prepare and their /<voice> forms."""
        action, _, voice = self.path.lstrip('/').partition('/')
        if action not in ('speech', 'prepare'):
            return None
        if self.path == '/' + action:
            return action, self.server.engine.speaker
        if voice in VOICES:
            return action, VOICES[voice][0]
        return None

    def do_POST(self):
        route = self.route() if self.local_host() else None
        if route is None:
            return self.send_error(404)
        action, speaker = route
        if self.headers.get_content_type() != 'application/json':
            return self.send_error(415)
        self.connection.settimeout(5)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_TEXT * 12 + 4096:
                raise ValueError
            payload = json.loads(self.rfile.read(size))
            text = payload['text']
            if not isinstance(text, str) or len(text) > MAX_TEXT or not any(c.isalnum() for c in text):
                raise ValueError
            parts = voiced_parts(text, payload.get('script', []), speaker)
        except (KeyError, OSError, TypeError, ValueError, RecursionError):
            return self.send_error(400)
        clip, source = self.server.clip(speaker, parts, listen=action == 'speech')
        if action == 'prepare':
            log(f'prepare {voice_name(speaker)}: {source}')
        if clip is None:
            if action == 'speech':
                log(f'request {voice_name(speaker)}: busy, {MAX_ACTIVE_CLIPS} clips already being made')
            return self.send_error(503)
        if action == 'prepare':
            self.send_response(202)
            self.send_header('Content-Length', '0')
            return self.end_headers()
        began = time.monotonic()
        try:
            outcome, first = self.play(clip)
        finally:
            self.server.release(clip)
        first = f'first audio after {first - began:.2f} s, ' if first else ''
        log(f'request {voice_name(speaker)} ({source}): {first}{outcome} after {time.monotonic() - began:.1f} s')

    def play(self, clip):
        """Send the clip; returns (how it ended, when its first audio was sent)."""
        try:
            first = clip.read(0, FIRST_AUDIO_WAIT)
        except SpeechUnavailable:
            self.log_error('Kokoro could not start speech synthesis')
            self.send_error(503)
            return 'no audio, gave up', None
        if not first:
            self.send_error(503)
            return 'no audio', None
        sent = time.monotonic()
        if clip.complete() and len(clip.data) == len(first):
            try:
                send_audio(self, (first,), length=len(first))
            except OSError:
                return 'released by the browser', sent
            return 'sent whole', sent

        def stream():
            offset, chunk = 0, first
            while chunk:
                offset += len(chunk)
                yield chunk
                chunk = clip.read(offset, STALL_TIMEOUT)

        try:
            send_audio(self, stream())
        except SpeechUnavailable:
            self.log_error('Kokoro speech stream ended early')
            return 'stream ended early', sent
        except OSError:
            # Browser released playback; the clip keeps going for the next listener.
            return 'released by the browser', sent
        return 'streamed', sent


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8770)
    parser.add_argument('--speaker', type=int, default=3, help='Kokoro v1.0 speaker ID (default af_heart)')
    parser.add_argument('--threads', type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    with SpeechServer(args.port, Kokoro(args.model_dir, args.speaker, args.threads)) as server:
        print(f'Kokoro speech listening on 127.0.0.1:{server.server_port}', flush=True)
        server.serve_forever()
