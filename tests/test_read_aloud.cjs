const test = require('node:test');
const assert = require('node:assert/strict');
const {create, voicePreference, autoPreference, deviceId, autoPlays} = require('../web/js/read-aloud.js');

const setup = () => {
  const devices = [];
  const player = create(() => {
    const audio = {
      plays: 0, pauses: 0, resets: 0,
      play() { this.plays++; return Promise.resolve(); },
      pause() { this.pauses++; },
      removeAttribute(name) { delete this[name]; },
      load() { this.resets++; }
    };
    devices.push(audio);
    return audio;
  }, () => {});
  return {devices, player};
};

test('starts on demand and pauses and resumes the same audio', () => {
  const {devices, player} = setup();
  assert.equal(devices.length, 0);
  player.toggle('first');
  const [audio] = devices;
  assert.equal(player.status('first'), 'loading');
  audio.onplaying();
  player.toggle('first');
  assert.equal(player.status('first'), 'paused');
  assert.equal(audio.pauses, 1);
  player.toggle('first');
  assert.equal(devices.length, 1);
  assert.equal(audio.plays, 2);
  audio.onplaying();
  audio.onended();
  assert.equal(player.status('first'), 'idle');
  assert.equal(audio.src, undefined);
});

test('switching and stopping release the old audio, and playback errors permit retry', () => {
  const {devices, player} = setup();
  player.toggle('first');
  const lateFailure = devices[0].onerror;
  player.toggle('second');
  assert.equal(devices[0].src, undefined);
  lateFailure();
  assert.equal(player.status('second'), 'loading');
  devices[1].onerror();
  assert.equal(player.status('second'), 'error');
  player.toggle('second');
  assert.equal(devices.length, 3);
  player.stop();
  assert.equal(devices[2].resets, 1);
  assert.equal(player.status('second'), 'idle');
});

test('only audio that plays to its end reports finishing', () => {
  const devices = [];
  let finished = 0;
  const player = create(() => {
    const audio = {play: () => Promise.resolve(), pause() {}, removeAttribute(name) { delete this[name]; }, load() {}};
    devices.push(audio);
    return audio;
  }, () => {}, () => { finished++; });
  player.toggle('first');
  const firstEnded = devices[0].onended;
  player.toggle('second');
  firstEnded();
  player.stop();
  assert.equal(finished, 0);
  player.toggle('third');
  devices[2].onplaying();
  devices[2].onended();
  assert.equal(finished, 1);
  assert.equal(player.status('third'), 'idle');
});

test('voice choice persists for this browser and can return to the table default', () => {
  const saved = new Map();
  const storage = {getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value),
    removeItem: key => saved.delete(key)};
  const endpoint = '/api/saves/save/read-aloud/7?playerId=player';
  const preference = voicePreference(storage);
  assert.equal(preference.url(endpoint), endpoint);
  preference.set('george');
  const reopened = voicePreference(storage);
  assert.equal(reopened.get(), 'george');
  assert.equal(reopened.url(endpoint), endpoint + '&voice=george');
  reopened.set('');
  assert.equal(voicePreference(storage).url(endpoint), endpoint);
});

test('blocked autoplay is not an error and plays when pressed', async () => {
  const devices = [];
  let refuse = true;
  const player = create(() => {
    const audio = {
      play() {
        if (!refuse) return Promise.resolve();
        return Promise.reject(Object.assign(new Error('needs a click'), {name: 'NotAllowedError'}));
      },
      pause() {}, removeAttribute(name) { delete this[name]; }, load() {}
    };
    devices.push(audio);
    return audio;
  }, () => {});
  player.toggle('new');
  assert.equal(player.busy(), true);
  await Promise.resolve();
  assert.equal(player.status('new'), 'blocked');
  assert.equal(player.busy(), false);
  assert.equal(devices[0].src, undefined);
  refuse = false;
  player.toggle('new');
  assert.equal(devices.length, 2);
  devices[1].onplaying();
  assert.equal(player.status('new'), 'playing');
  assert.equal(player.busy(), true);
});

test('auto narration is off until this browser turns it on', () => {
  const saved = new Map();
  const storage = {getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value),
    removeItem: key => saved.delete(key)};
  assert.equal(autoPreference(storage).get(), false);
  autoPreference(storage).set(true);
  assert.equal(autoPreference(storage).get(), true);
  autoPreference(storage).set(false);
  assert.equal(saved.size, 0);
  const broken = {getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }};
  const preference = autoPreference(broken);
  preference.set(true);
  assert.equal(preference.get(), true);
});

test('a table speaker decides which device plays new narration', () => {
  const speaker = {playerId: 'dan', device: 'laptop-0001'};
  assert.equal(autoPlays(null, 'laptop-0001', 'dan', false), false);
  assert.equal(autoPlays(null, 'laptop-0001', 'dan', true), true);
  assert.equal(autoPlays(speaker, 'laptop-0001', 'dan', false), true);
  assert.equal(autoPlays(speaker, 'phone-0002', 'dan', true), false);
  assert.equal(autoPlays(speaker, 'laptop-0001', 'mia', true), false);
});

test('each browser keeps one device id', () => {
  const saved = new Map();
  const storage = {getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value)};
  let made = 0;
  const make = () => `device-${++made}-abcdef`;
  const first = deviceId(storage, make);
  assert.equal(deviceId(storage, make), first);
  assert.equal(made, 1);
  saved.set('tableforge-device-id', 'bad id!');
  assert.notEqual(deviceId(storage, make), 'bad id!');
  assert.equal(deviceId({getItem() { throw new Error('blocked'); }, setItem() {}}, make), 'device-3-abcdef');
});
