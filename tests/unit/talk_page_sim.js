// Runs the script of the practice bot's page with made-up browser objects. Called by test_talk_page.py.
// In (JSON): { html, task, ... }. Out (JSON): see `tasks` at the end. No microphone, no sound, no network.
'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');

const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const script = input.html.match(/<script>(.*?)<\/script>/s)[1];

class Target {
  constructor() { this.listeners = {}; }

  addEventListener(name, run, options = {}) { (this.listeners[name] ||= []).push({ run, once: options.once }); }

  fire(name, event = {}) {
    const all = this.listeners[name] || [];
    this.listeners[name] = all.filter((one) => !one.once);
    all.forEach((one) => one.run({ preventDefault() {}, ...event }));
  }
}

class Node extends Target {
  constructor(page, id = '', hidden = false) {
    super();
    Object.assign(this, { page, id, hidden, disabled: false, value: '', className: '', attributes: {}, style: {} });
    this.children = [];
    this.parent = null;
    this.own = '';
  }

  get textContent() { return this.own + this.children.map((node) => node.textContent).join(''); }

  set textContent(text) { this.own = String(text); this.children = []; }

  get lastElementChild() { return this.children.at(-1); }

  setAttribute(name, value) { this.attributes[name] = value; }

  append(...nodes) {
    for (const node of nodes) {
      if (node instanceof Node) { node.parent = this; this.children.push(node); } else this.own += node;
    }
  }

  remove() { this.parent.children = this.parent.children.filter((node) => node !== this); }

  // as in a browser: what is hidden or disabled cannot get the keyboard, and loses it
  focus() { if (!this.hidden && !this.disabled) this.page.focused = this; }

  scrollIntoView() {}

  requestSubmit() { this.fire('submit'); }

  click() { if (!this.hidden && !this.disabled) this.fire('click'); }
}

function later() {
  const out = {};
  out.promise = new Promise((done, fail) => { Object.assign(out, { done, fail }); });
  return out;
}

const settle = async () => { for (let i = 0; i < 6; i += 1) await new Promise(setImmediate); };
const INDIA = { lang: 'en-IN', localService: true, name: 'own' };

// A page with the call open and the bot's first words there, unless `started` is false.
async function open({ voices = [INDIA], started = true, ...browser } = {}) {
  const page = { focused: null, tracks: [], recorders: [], sent: [], spoken: [], cancelled: 0, now: 1e12, timers: [] };
  const ids = {};
  for (const [tag, id] of input.html.matchAll(/<\w+[^>]*\sid="([^"]+)"[^>]*>/g)) {
    ids[id] = new Node(page, id, /\shidden[\s>]/.test(tag));
    ids[id].checked = /\schecked[\s>]/.test(tag);
  }
  ids.level.append(...Array.from({ length: 5 }, () => new Node(page)));
  page.ids = ids;
  page.samples = 2 * 48000; // the length of a recording, at 48 kHz
  page.microphone = async () => ({});
  page.hear = async () => ({ status: 200, body: { text: 'I can pay fifty thousand rupees.' } });
  page.turn = async () => ({ status: 200, body: { agent_utterance: 'Thank you.', tool_calls: [], end_call: false } });

  const timer = (run, wait, again) => {
    const entry = { run, at: page.now + wait, wait, again };
    page.timers.push(entry);
    return entry;
  };
  const clear = (entry) => { page.timers = page.timers.filter((one) => one !== entry); };
  page.pass = (ms) => { // lets time go by
    const end = page.now + ms;
    for (;;) {
      const next = page.timers.filter((one) => one.at <= end).sort((a, b) => a.at - b.at)[0];
      if (!next) break;
      page.now = next.at;
      if (next.again) next.at += next.wait; else clear(next);
      next.run();
    }
    page.now = end;
  };

  class Recorder extends Target {
    constructor(stream) {
      super();
      if (page.recorderFails) throw new Error('NotSupportedError');
      this.stream = stream;
      this.state = 'inactive';
      page.recorders.push(this);
    }

    start() { this.state = 'recording'; }

    stop() {
      assert.equal(this.state, 'recording');
      this.state = 'inactive';
      setImmediate(() => { this.fire('dataavailable', { data: 'sound' }); this.fire('stop'); });
    }
  }

  class Offline {
    constructor(channels, length, rate) {
      assert.ok(channels === 1 && length > 0 && rate === 16000);
      this.length = length;
    }

    async decodeAudioData() {
      await page.decoding;
      if (page.unreadable) throw new Error('EncodingError');
      return { length: page.samples, sampleRate: 48000 };
    }

    createBufferSource() { return { connect() {}, start() {} }; }

    async startRendering() { return { getChannelData: () => new Float32Array(this.length).fill(0.25) }; }
  }

  class Meter {
    constructor() { page.meters = (page.meters || 0) + 1; }

    createAnalyser() { return { fftSize: 8, getFloatTimeDomainData: (wave) => wave.fill(0.1) }; }

    createMediaStreamSource() { return { connect() {} }; }

    async close() { page.meters -= 1; }
  }

  const document = {
    body: { dataset: { model: 'fake:1b', customer: 'Arjun Mehta', limit: '90' } },
    getElementById: (id) => ids[id] || null,
    createElement: () => new Node(page),
  };
  const mediaDevices = {
    async getUserMedia(wanted) {
      assert.equal(JSON.stringify(wanted), '{"audio":true}');
      await page.microphone();
      const track = { stopped: false, stop() { this.stopped = true; } };
      page.tracks.push(track);
      return { getTracks: () => [track] };
    },
  };
  const speechSynthesis = Object.assign(new Target(), {
    speaking: false,
    pending: false,
    getVoices: () => voices,
    speak(words) { this.speaking = true; page.spoken.push(words); },
    cancel() { this.speaking = false; page.cancelled += 1; },
  });
  page.voice = speechSynthesis;
  const context = Object.assign(new Target(), {
    document,
    navigator: { mediaDevices },
    isSecureContext: true,
    MediaRecorder: Recorder,
    OfflineAudioContext: Offline,
    AudioContext: Meter,
    speechSynthesis,
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    matchMedia: () => ({ matches: page.calm === true }),
    Blob: class { constructor(parts) { this.parts = parts; } async arrayBuffer() { return this.parts; } },
    Date: class extends Date { static now() { return page.now; } },
    setTimeout: (run, wait) => timer(run, wait, false),
    setInterval: (run, wait) => timer(run, wait, true),
    clearTimeout: clear,
    clearInterval: clear,
    crypto: globalThis.crypto,
    AbortController,
    TextEncoder,
    async fetch(path, options) {
      page.sent.push({ path, ...options });
      const gone = new Promise((_, fail) => {
        if (options.signal) options.signal.addEventListener('abort', () => fail(new Error('AbortError')));
      });
      gone.catch(() => {});
      const answer = path === 'hear' ? page.hear() : path === 'turn' ? page.turn() : { status: 200, body: {} };
      const { status, body } = await Promise.race([answer, gone]);
      return { status, ok: status === 200, json: async () => body };
    },
  }, browser);
  context.window = context;
  page.look = (code) => vm.runInContext(code, context);
  page.leave = () => context.fire('pagehide');
  vm.createContext(context);
  vm.runInContext(script, context);
  page.posts = (path) => page.sent.filter((one) => one.path === path);
  page.type = async (text) => {
    ids.message.value = text;
    ids.form.fire('submit');
    await settle();
  };
  page.tap = async () => { ids.speak.click(); await settle(); };
  page.label = () => ids['speak-label'].textContent;
  if (started) {
    ids.start.click();
    await settle();
  }
  return page;
}

// ---------- ways into each state ----------

const REACH = {
  async asking(page) {
    page.held = later();
    page.microphone = () => page.held.promise;
    await page.tap();
    assert.equal(page.label(), 'Asking for the microphone...');
  },
  async listening(page) {
    await page.tap();
    page.pass(1500);
    assert.equal(page.label(), 'Listening, tap to stop');
  },
  async decoding(page) {
    page.held = later();
    page.decoding = page.held.promise;
    await REACH.listening(page);
    await page.tap();
    assert.equal(page.label(), 'Writing down what you said...');
  },
  async writing(page) {
    page.held = later();
    page.hear = () => page.held.promise;
    await REACH.listening(page);
    await page.tap();
    assert.equal(page.label(), 'Writing down what you said...');
    assert.equal(page.posts('hear').length, 1);
  },
  async heard(page) {
    await REACH.listening(page);
    await page.tap();
    assert.ok(page.ids.speak.hidden && page.ids.form.hidden && !page.ids.heard.hidden);
  },
  async problem(page) {
    page.hear = async () => ({ status: 503, body: {} });
    await REACH.listening(page);
    await page.tap();
    assert.match(page.ids.problem.textContent, /^The speech program is not running\./);
  },
};

function ready(page) {
  const { speak, heard, form } = page.ids;
  assert.ok(!speak.hidden && heard.hidden && !form.hidden);
  assert.deepEqual([page.label(), speak.attributes['aria-disabled']], ['Tap to speak', 'false']);
  free(page);
}

// Every microphone was given back, nothing runs on and no sound is kept.
function free(page) {
  assert.ok(page.tracks.every((track) => track.stopped), 'microphone still open');
  assert.ok(page.recorders.every((recorder) => recorder.state === 'inactive'));
  assert.ok(!page.meters);
  assert.equal(page.look('take'), null);
  assert.equal(page.timers.filter((one) => one.again).length, 0);
}

async function failsWith(page, words) {
  assert.match(page.ids.problem.textContent, words);
  assert.equal(page.ids.problem.hidden, false);
  page.pass(60);
  assert.equal(page.ids.announce.textContent, page.ids.problem.textContent);
  ready(page);
  // the way on: speaking again clears the message
  Object.assign(page, { unreadable: false, recorderFails: false, samples: 96000, microphone: async () => ({}) });
  page.hear = async () => ({ status: 200, body: { text: 'Hello.' } });
  page.look('window.isSecureContext = true');
  await REACH.heard(page);
  assert.equal(page.ids.problem.hidden, true);
}

const refusal = (name) => async (words) => {
  const page = await open();
  page.microphone = async () => { throw Object.assign(new Error(name), { name }); };
  await page.tap();
  assert.equal(page.tracks.length, 0);
  await failsWith(page, words);
};

const badAnswer = (answer) => async (words) => {
  const page = await open();
  page.hear = answer;
  await REACH.listening(page);
  await page.tap();
  await failsWith(page, words);
};

const SCENARIOS = {
  async 'the whole way'() {
    const page = await open();
    ready(page);
    await REACH.asking(page);
    assert.equal(page.ids.speak.attributes['aria-disabled'], 'true');
    await page.tap(); // a second tap does nothing
    page.held.done();
    await settle();
    assert.equal(page.label(), 'Listening, tap to stop');
    assert.equal(page.ids.speak.attributes['aria-disabled'], 'false');
    assert.equal(page.tracks.length, 1);
    page.pass(60);
    assert.equal(page.ids.announce.textContent, 'Listening, tap to stop');
    page.pass(2950);
    assert.equal(page.ids.seconds.textContent, '3 s');
    assert.equal(page.ids.announce.textContent, 'Listening, tap to stop'); // the seconds are not announced
    assert.match(page.ids.level.children[2].style.transform, /^scaleY\(0\.60\)$/);
    await page.tap();
    free(page);
    const [sent] = page.posts('hear');
    assert.equal(sent.headers['Content-Type'], 'audio/wav');
    assert.equal(sent.body.byteLength, 44 + 2 * 32000);
    assert.ok(page.ids.speak.hidden && page.ids.form.hidden && !page.ids.heard.hidden);
    assert.equal(page.focused.id, 'heard-text');
    assert.equal(page.ids['heard-text'].value, 'I can pay fifty thousand rupees.');
    page.ids['heard-text'].value = ' I can pay fifteen thousand rupees. ';
    const reply = later();
    page.turn = () => reply.promise;
    page.ids.heard.fire('submit');
    await settle();
    const turn = JSON.parse(page.posts('turn').at(-1).body);
    assert.equal(turn.user_utterance, 'I can pay fifteen thousand rupees.');
    const log = page.ids.log.children.map((node) => node.textContent);
    assert.deepEqual(log.slice(-3), ['You', 'I can pay fifteen thousand rupees.', 'You corrected 1 word']);
    assert.equal(page.focused.id, 'speak');
    assert.equal(page.ids.speak.attributes['aria-disabled'], 'true'); // the bot is answering
    await page.tap();
    assert.equal(page.tracks.length, 1);
    reply.done({ status: 200, body: { agent_utterance: 'So Rs 15,000?', tool_calls: [], end_call: false } });
    await settle();
    ready(page);
    assert.deepEqual(page.spoken.map((words) => words.text), ['Thank you.', 'So Rs 15,000?']);
    assert.ok(page.spoken.every((words) => words.voice === INDIA && words.lang === 'en-IN'));
  },
  async 'sent as it was heard'() {
    const page = await open();
    await REACH.heard(page);
    page.ids['heard-text'].fire('keydown', { key: 'Enter' });
    await settle();
    assert.equal(page.posts('turn').length, 2);
    assert.ok(!page.ids.log.children.some((node) => /corrected/.test(node.textContent)));
    ready(page);
  },
  async 'two words corrected'() {
    const page = await open();
    await REACH.heard(page);
    page.ids['heard-text'].value = 'I can pay five thousand dollars.';
    page.ids.heard.fire('submit');
    assert.ok(page.ids.log.children.some((node) => node.textContent === 'You corrected 2 words'));
  },
  async 'an empty field is not sent'() {
    const page = await open();
    await REACH.heard(page);
    page.ids['heard-text'].value = '  ';
    page.ids['heard-text'].fire('keydown', { key: 'Enter' });
    page.ids['heard-text'].fire('keydown', { key: 'Enter', shiftKey: true });
    page.ids['heard-text'].fire('keydown', { key: 'a' });
    await settle();
    assert.equal(page.posts('turn').length, 1);
    assert.equal(page.ids.heard.hidden, false);
  },
  async 'say it again'() {
    const page = await open();
    await REACH.heard(page);
    page.ids.again.click();
    assert.equal(page.focused.id, 'speak');
    await settle();
    assert.equal(page.label(), 'Listening, tap to stop');
    page.hear = async () => ({ status: 200, body: { text: 'Second try.' } });
    await page.tap();
    assert.equal(page.ids['heard-text'].value, 'Second try.');
    free(page);
  },
  async 'stops by itself after 30 seconds'() {
    const page = await open();
    await page.tap();
    page.samples = 48000 * 31; // a timer can be late
    page.pass(29900);
    assert.equal(page.label(), 'Listening, tap to stop');
    page.pass(200);
    assert.equal(page.label(), 'Writing down what you said...');
    free2(page);
    await settle();
    assert.equal(page.posts('hear')[0].body.byteLength, 44 + 960000);
    assert.equal(page.ids.heard.hidden, false);
  },
  async 'less movement'() {
    const page = await open();
    page.calm = true;
    page.look('calm.matches = true');
    await REACH.listening(page);
    assert.ok(!page.meters && page.ids.level.children.every((bar) => bar.style.transform === undefined));
  },
  async 'no level display'() {
    const page = await open({ AudioContext: undefined });
    await REACH.heard(page);
    free(page);
  },
  async 'the microphone is pulled out'() {
    const page = await open();
    await REACH.listening(page);
    page.recorders[0].stop(); // the browser does this
    await settle();
    assert.equal(page.ids.heard.hidden, false);
    free(page);
  },
  async 'the recorder reports an error'() {
    const page = await open();
    await REACH.listening(page);
    page.recorders[0].fire('error');
    await settle();
    await failsWith(page, /^The microphone did not work\./);
  },
  'no microphone': () => refusal('NotFoundError')(/^No microphone was found\./),
  'permission refused': () => refusal('NotAllowedError')(/^The microphone is not allowed\./),
  'microphone in use': () => refusal('NotReadableError')(/^The microphone did not work\./),
  async 'the recorder cannot start'() {
    const page = await open();
    page.recorderFails = true;
    await page.tap();
    assert.equal(page.tracks.length, 1);
    await failsWith(page, /^The microphone did not work\./);
  },
  async 'not at localhost'() {
    const page = await open({ isSecureContext: false });
    await page.tap();
    await failsWith(page, /localhost/);
  },
  async 'a browser without support'() {
    for (const missing of [{ navigator: {} }, { MediaRecorder: undefined }, { OfflineAudioContext: undefined }]) {
      const page = await open(missing);
      await page.tap();
      assert.match(page.ids.problem.textContent, /^This browser cannot record sound\./);
      ready(page);
      await page.type('hi');
      assert.equal(page.posts('turn').length, 2);
    }
  },
  async 'too short'() {
    const page = await open();
    page.samples = 9000;
    await page.tap();
    await page.tap();
    assert.equal(page.posts('hear').length, 0);
    await failsWith(page, /^That was too short\./);
  },
  async 'too short to be read at all'() {
    const page = await open();
    page.unreadable = true;
    await page.tap();
    await page.tap();
    await failsWith(page, /^That was too short\./);
  },
  async 'a recording that cannot be read'() {
    const page = await open();
    page.unreadable = true;
    await REACH.listening(page);
    await page.tap();
    await failsWith(page, /^The recording could not be used\./);
  },
  'nothing understood': () => badAnswer(async () => ({ status: 200, body: { text: '' } }))(/^Nothing was understood\./),
  'the helper does not run': () => badAnswer(async () => ({ status: 503, body: {} }))(/^The speech program is not run/),
  'the helper is too slow': () => badAnswer(async () => ({ status: 504, body: {} }))(/^Writing it down took too long/),
  'the server is gone': () => badAnswer(async () => { throw new Error(); })(/^The practice bot is not running\./),
  'the server refuses': () => badAnswer(async () => ({ status: 422, body: {} }))(/^Something went wrong\./),
  async 'no speaking while the bot answers, failed, or after the call'() {
    const page = await open({ started: false });
    assert.ok(page.ids.speak.hidden && page.ids.heard.hidden);
    const first = later();
    page.turn = () => first.promise;
    page.ids.start.click();
    await settle();
    await page.tap();
    assert.equal(page.ids.speak.attributes['aria-disabled'], 'true');
    first.done({ status: 503, body: {} });
    await settle();
    await page.tap();
    assert.equal(page.ids.speak.attributes['aria-disabled'], 'true'); // first: Try again
    page.turn = async () => ({ status: 200, body: { agent_utterance: 'Bye.', tool_calls: [], end_call: true } });
    page.ids.log.lastElementChild.children[1].click();
    await settle();
    assert.ok(page.ids.speak.hidden && page.ids.heard.hidden && page.ids.form.hidden);
    await page.look('speaking') && page.ids.speak.fire('click');
    await settle();
    assert.equal(page.tracks.length, 0);
  },
  async 'typing works as before'() {
    const page = await open();
    await page.type('I will pay.');
    assert.equal(JSON.parse(page.posts('turn')[1].body).user_utterance, 'I will pay.');
    assert.equal(page.focused.id, 'message');
    ready(page);
  },
  async 'the switch'() {
    const page = await open();
    assert.equal(page.spoken.length, 1);
    page.ids.aloud.checked = false;
    page.ids.aloud.fire('change');
    assert.equal(page.cancelled, 1);
    await page.type('hi');
    assert.equal(page.spoken.length, 1);
    page.ids.aloud.checked = true;
    page.ids.aloud.fire('change');
    await page.type('hi');
    assert.equal(page.spoken.length, 2);
  },
  async 'reading stops for the person, for New call and when the page is left'() {
    for (const act of [(page) => page.tap(), (page) => page.ids.new.click(), (page) => page.leave()]) {
      const page = await open();
      assert.equal(page.voice.speaking, true);
      await act(page);
      assert.equal(page.voice.speaking, false);
    }
  },
  async 'only online voices'() {
    const online = { lang: 'en-IN', localService: false, default: true };
    const page = await open({ voices: [online, { lang: 'hi-IN', localService: true }] });
    assert.match(page.ids.voice.textContent, /no English voice/);
    page.ids.voice.textContent = 'seen';
    await page.type('hi');
    assert.equal(page.ids.voice.textContent, 'seen'); // said once
    assert.equal(page.spoken.length, 0);
  },
  async 'no speech in the browser'() {
    const page = await open({ speechSynthesis: undefined });
    assert.match(page.ids.voice.textContent, /no English voice/);
    await REACH.heard(page);
  },
  async 'voices that come late'() {
    const voices = [];
    const page = await open({ voices });
    assert.equal(page.spoken.length, 0);
    voices.push(INDIA);
    page.voice.fire('voiceschanged');
    await settle();
    assert.equal(page.spoken.length, 1);
    assert.equal(page.ids.voice.textContent, '');
  },
  async 'voices that come very late'() {
    const voices = [];
    const page = await open({ voices });
    page.pass(2100);
    await settle();
    assert.match(page.ids.voice.textContent, /no English voice/);
    voices.push(INDIA);
    page.ids.aloud.checked = false;
    await page.type('hi');
    assert.match(page.ids.voice.textContent, /no English voice/); // nothing was read aloud
    page.ids.aloud.checked = true;
    await page.type('hi');
    assert.equal(page.spoken.length, 1);
    assert.equal(page.ids.voice.textContent, '');
  },
  async 'nothing old is announced'() {
    for (const act of [(page) => page.ids.new.click(), (page) => page.type('hi'), (page) => page.leave()]) {
      const page = await open();
      page.pass(60);
      page.turn = () => later().promise;
      await page.tap();
      page.pass(40); // `Listening, tap to stop` is about to be announced
      page.ids.announce.textContent = '';
      await act(page);
      page.pass(60);
      assert.equal(page.ids.announce.textContent, '');
    }
  },
  async 'voices that come after the person spoke'() {
    const voices = [];
    const page = await open({ voices });
    await page.tap();
    voices.push(INDIA);
    page.voice.fire('voiceschanged');
    await settle();
    assert.equal(page.spoken.length, 0);
  },
};

function free2(page) { // the sound is still being written down
  assert.ok(page.tracks.every((track) => track.stopped) && !page.meters);
}

// What was waited for comes too late: nothing may happen any more.
async function comesLate(page) {
  const seen = () => JSON.stringify([page.ids.log, page.ids.problem].map((node) => node.textContent)
    .concat(page.look('speaking'), page.sent.length));
  const before = seen();
  assert.equal(page.ids.problem.textContent, '');
  if (page.held) page.held.done({ status: 200, body: { text: 'Too late.' } });
  await settle();
  page.pass(40000);
  await settle();
  free(page);
  assert.equal(seen(), before);
  assert.equal(page.ids['heard-text'].value, '');
}

for (const state of Object.keys(REACH)) {
  SCENARIOS[`New call while ${state}`] = async () => {
    const page = await open();
    await REACH[state](page);
    page.ids.new.click();
    await settle();
    assert.equal(page.ids.empty.hidden, false);
    assert.ok(page.ids.speak.hidden && page.ids.heard.hidden && page.ids.problem.hidden && page.ids.form.hidden);
    assert.equal(page.focused.id, 'start');
    assert.equal(page.posts('reset').length, 1);
    if (state === 'writing') assert.equal(page.posts('hear')[0].signal.aborted, true);
    await comesLate(page);
    page.ids.start.click();
    await settle();
    ready(page);
  };
  SCENARIOS[`leaving the page while ${state}`] = async () => {
    const page = await open();
    await REACH[state](page);
    page.leave();
    await settle();
    await comesLate(page);
  };
  if (state !== 'heard') { // there the typed box is hidden
    SCENARIOS[`typing a message while ${state}`] = async () => {
      const page = await open();
      await REACH[state](page);
      await page.type('typed instead');
      assert.equal(JSON.parse(page.posts('turn')[1].body).user_utterance, 'typed instead');
      ready(page);
      await comesLate(page);
    };
  }
}

const tasks = {
  async scenarios() {
    const out = {};
    for (const [name, run] of Object.entries(SCENARIOS)) {
      try {
        await run();
        out[name] = 'ok';
      } catch (error) {
        out[name] = error.stack;
      }
    }
    return out;
  },
  async pure() {
    const page = await open({ started: false });
    const use = (name) => page.look(name);
    const bytes = (samples) => Buffer.from(use('makeWav')(Float32Array.from(samples))).toString('hex');
    return {
      corrected: input.pairs.map(([before, after]) => use('correctedWords')(before, after)),
      lengths: input.lengths.map(([samples, rate]) => use('newLength')(samples, rate)),
      wavs: input.sounds.map(bytes),
      voices: input.voices.map((voices) => voices.indexOf(use('pickVoice')(voices))),
      limits: ['RATE', 'SHORTEST', 'LONGEST'].map(use),
    };
  },
};

tasks[input.task]().then((out) => process.stdout.write(JSON.stringify(out)));
