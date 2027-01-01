"""The parts of the page for speaking to the bot: tap, speak, tap, correct what was heard, send; answers are read aloud.

page.py puts them in when the server has a helper that writes down speech. The browser makes the recording into a WAV
file and sends it to `POST /hear` of this server, nowhere else. Only voices of the computer itself read aloud: the
online voices of a browser would send the text away.
"""

from __future__ import annotations

PRIVACY = "Your voice stays on this computer."

STYLE = """
#speak{display:flex;align-items:center;justify-content:center;gap:6px;width:100%;min-height:52px;
padding:9px 8px;margin:0 0 12px}
button[aria-disabled=true],button[aria-disabled=true]:hover{background:var(--surface-2);color:var(--text);
border-color:var(--border-strong);cursor:default}
#level{display:flex;align-items:center;gap:2px;height:20px}
#level i{width:3px;height:20px;border-radius:2px;background:currentColor;transform:scaleY(.2)}
#seconds{font-variant-numeric:tabular-nums;white-space:nowrap}
#heard button{flex:1 1 auto;margin:0}
textarea{flex:1 0 100%;min-width:0;padding:9px 12px;border:1px solid var(--border-strong);border-radius:8px;
background:var(--surface-2);color:var(--text);font:inherit;resize:vertical}
.fixed{font-size:14px;color:var(--muted);text-align:right;margin:-8px 0 14px}
.switch{display:flex;align-items:center;gap:10px;min-height:44px;margin-top:8px}
.switch input{flex:none;width:20px;height:20px;min-height:0;margin:0;accent-color:var(--accent)}
#voice{font-size:14px;color:var(--muted)}
"""

_BUTTON = """<p id="problem" class="note" hidden></p>
<button type="button" id="speak" hidden><span id="level" aria-hidden="true" hidden><i></i><i></i><i></i><i></i>\
<i></i></span><span id="speak-label">Tap to speak</span><span id="seconds" aria-hidden="true" hidden></span></button>
<form id="heard" autocomplete="off" hidden>
<label for="heard-text">I heard (you can correct it)</label>
<textarea id="heard-text" rows="3" maxlength="2000" enterkeyhint="send"></textarea>
<button type="button" id="again" class="plain">Say it again</button>
<button type="submit">Send</button>
</form>
"""
_SWITCH = """<label class="switch"><input type="checkbox" id="aloud" role="switch" autocomplete="off" checked>\
Read answers aloud</label>
<p id="voice" role="status"></p>
"""
PAGE_PARTS = (_BUTTON, "or type a message", _SWITCH)
"""The button and the field for what was heard; the label of the typed message; the switch for reading aloud."""

_CODE = r"""

// ---------- speaking ----------
const RATE = 16000; // what the server takes: 16 kHz, mono, 16 bit, 0.2 to 30 seconds
const SHORTEST = 0.2;
const LONGEST = 30;
const LABELS = {
  ready: 'Tap to speak',
  asking: 'Asking for the microphone...',
  listening: 'Listening, tap to stop',
  writing: 'Writing down what you said...',
  heard: '',
};
const PROBLEMS = {
  address: 'Speaking works only when this page is opened at localhost on this computer. You can type a message.',
  browser: 'This browser cannot record sound. Use a newer browser, or type a message.',
  refused: 'The microphone is not allowed. Allow it for this page in your browser, then tap to speak again.',
  missing: 'No microphone was found. Connect one and tap to speak again, or type a message.',
  broken: 'The microphone did not work. Close other programs that use it, then tap to speak again.',
  short: 'That was too short. Tap, say your message, then tap again.',
  unreadable: 'The recording could not be used. Tap to speak again, or type a message.',
  nothing: 'Nothing was understood. Tap to speak again, closer to the microphone.',
  helper: 'The speech program is not running. Tap to speak again to start it, or type a message.',
  slow: 'Writing it down took too long. Tap to speak again, or type a message.',
  gone: 'The practice bot is not running. Start it again, then tap to speak again.',
  other: 'Something went wrong. Tap to speak again, or type a message.',
};
let speaking = 'ready'; // one of LABELS
let take = null; // the open recording, until its text is there: { stream, recorder, parts, start, ... }
let heard = ''; // what was heard, before the person corrects it
let telling = 0; // the timer of an announcement
let reading = null; // the answer that is read aloud
const calm = window.matchMedia('(prefers-reduced-motion: reduce)');

// Samples after the change to 16,000 a second, at most 30 seconds of them.
function newLength(samples, rate) {
  return Math.min(Math.round(samples * RATE / rate), LONGEST * RATE);
}

function makeWav(samples) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const word = (at, text) => { for (let i = 0; i < 4; i += 1) view.setUint8(at + i, text.charCodeAt(i)); };
  word(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  word(8, 'WAVE');
  word(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, RATE, true);
  view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  word(36, 'data');
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((value, i) => {
    view.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, value)) * 32767), true);
  });
  return view.buffer;
}

// The smallest number of words to change, add or take out to get from one text to the other.
// Capital letters, punctuation before or after a word, the kind of apostrophe and a dash on its own do not count.
function correctedWords(before, after) {
  const marks = '[.,!?;:\'"()\u201c\u201d\u2026\u0964\u0965]+'; // also curly quotes, three dots, the Hindi full stop
  const ends = new RegExp('^' + marks + '|' + marks + '$', 'g');
  const words = (text) => text.toLowerCase().replace(/[\u2018\u2019]/g, "'").split(/\s+/)
    .map((word) => word.replace(ends, '')).filter((word) => !/^[-\u2013\u2014\u2212]*$/.test(word));
  const from = words(before);
  const to = words(after);
  let row = to.map((_, i) => i + 1);
  row.unshift(0);
  from.forEach((word, i) => {
    const next = [i + 1];
    to.forEach((other, j) => {
      next.push(Math.min(next[j] + 1, row[j + 1] + 1, row[j] + (word === other ? 0 : 1)));
    });
    row = next;
  });
  return row[to.length];
}

// An English voice of this computer, an Indian one first. Never an online voice: it would send the text away.
function pickVoice(voices) {
  const own = voices.filter((voice) => voice.localService === true && /^en([-_]|$)/i.test(voice.lang));
  return own.find((voice) => /^en[-_]IN$/i.test(voice.lang)) || own.find((voice) => voice.default) || own[0] || null;
}

function canSpeak() {
  return call !== null && !call.busy && !call.failed && !call.ended && speaking !== 'asking' && speaking !== 'writing';
}

function drawTalk() {
  const open = call !== null && !call.ended;
  $('speak').hidden = !open || speaking === 'heard';
  $('heard').hidden = !open || speaking !== 'heard';
  if (speaking === 'heard') $('form').hidden = true;
  $('speak').setAttribute('aria-disabled', String(!canSpeak())); // `disabled` would lose the keyboard's place
  $('speak-label').textContent = LABELS[speaking];
  $('level').hidden = speaking !== 'listening';
  $('seconds').hidden = speaking !== 'listening';
  $('problem').hidden = !open || $('problem').textContent === '';
}

function show(state, problem) {
  speaking = state;
  $('problem').textContent = problem ? PROBLEMS[problem] : '';
  draw();
  if (problem) announce(PROBLEMS[problem]);
  else if (state === 'listening' || state === 'writing') announce(LABELS[state]);
}

// Gives the microphone back.
function release(old) {
  clearInterval(old.ticking);
  clearTimeout(old.limit);
  if (old.stream) old.stream.getTracks().forEach((track) => track.stop());
  if (old.sound) old.sound.close().catch(() => {});
  old.stream = null;
  old.sound = null;
}

// Forgets the open recording, in any state.
function dropTake() {
  const old = take;
  clearTimeout(telling);
  take = null;
  heard = '';
  $('heard-text').value = '';
  if (old !== null) {
    old.stop.abort();
    if (old.recorder && old.recorder.state !== 'inactive') old.recorder.stop();
    release(old);
    old.parts = [];
  }
  show('ready');
}

function fail(problem) {
  dropTake();
  show('ready', problem);
}

async function listen() {
  quiet();
  dropTake();
  const able = navigator.mediaDevices && window.MediaRecorder && window.OfflineAudioContext;
  if (!window.isSecureContext || !able) {
    fail(window.isSecureContext ? 'browser' : 'address');
    return;
  }
  const mine = { stream: null, recorder: null, sound: null, parts: [], start: 0, stop: new AbortController() };
  take = mine;
  show('asking');
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    if (take !== mine) return;
    fail({ NotAllowedError: 'refused', SecurityError: 'refused', NotFoundError: 'missing' }[error.name] || 'broken');
    return;
  }
  mine.stream = stream;
  if (take !== mine) { // New call was pressed, or a message typed, meanwhile
    release(mine);
    return;
  }
  try {
    mine.recorder = new MediaRecorder(stream);
    mine.recorder.addEventListener('dataavailable', (event) => mine.parts.push(event.data));
    mine.recorder.addEventListener('stop', () => writeDown(mine)); // also when the microphone is pulled out
    mine.recorder.addEventListener('error', () => { if (take === mine) fail('broken'); });
    mine.recorder.start();
  } catch {
    fail('broken');
    return;
  }
  mine.start = Date.now();
  mine.limit = setTimeout(() => stopListening(mine), LONGEST * 1000);
  const level = calm.matches ? null : levelOf(mine);
  const tick = () => {
    $('seconds').textContent = Math.floor((Date.now() - mine.start) / 1000) + ' s';
    if (level) drawLevel(level());
  };
  mine.ticking = setInterval(tick, 100);
  tick();
  show('listening');
}

// A function that gives the loudness now, from 0 to 1; null when the browser cannot: it is only a picture.
function levelOf(mine) {
  try {
    mine.sound = new AudioContext();
    const meter = mine.sound.createAnalyser();
    mine.sound.createMediaStreamSource(mine.stream).connect(meter);
    const wave = new Float32Array(meter.fftSize);
    return () => {
      meter.getFloatTimeDomainData(wave);
      return Math.min(1, Math.sqrt(wave.reduce((sum, value) => sum + value * value, 0) / wave.length) * 6);
    };
  } catch {
    return null;
  }
}

function drawLevel(level) {
  const shape = [0.5, 0.8, 1, 0.7, 0.4];
  Array.from($('level').children).forEach((bar, i) => {
    bar.style.transform = 'scaleY(' + Math.max(0.2, level * shape[i]).toFixed(2) + ')';
  });
}

function stopListening(mine) {
  if (mine.recorder.state !== 'inactive') mine.recorder.stop(); // goes on in writeDown
  release(mine);
  show('writing');
}

async function samplesOf(sound) {
  const all = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await sound.arrayBuffer());
  const length = newLength(all.length, all.sampleRate);
  if (length < SHORTEST * RATE) return null;
  const mix = new OfflineAudioContext(1, length, RATE);
  const source = mix.createBufferSource();
  source.buffer = all;
  source.connect(mix.destination);
  source.start();
  return (await mix.startRendering()).getChannelData(0);
}

async function writeDown(mine) {
  release(mine);
  if (take !== mine) return;
  const long = Date.now() - mine.start >= 1000;
  if (speaking !== 'writing') show('writing');
  let samples = null;
  let broken = false;
  try {
    samples = await samplesOf(new Blob(mine.parts));
  } catch {
    broken = true;
  }
  mine.parts = [];
  if (take !== mine) return;
  if (samples === null) {
    fail(broken && long ? 'unreadable' : 'short');
    return;
  }
  let status = 0;
  let text = '';
  try {
    const response = await fetch('hear', {
      method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: makeWav(samples), signal: mine.stop.signal,
    });
    status = response.status;
    if (response.ok) text = (await response.json()).text;
  } catch {
    status = 0;
  }
  if (take !== mine) return;
  if (status !== 200) {
    fail({ 0: 'gone', 503: 'helper', 504: 'slow' }[status] || 'other');
  } else if (!text) {
    fail('nothing');
  } else {
    take = null;
    heard = text;
    $('heard-text').value = text;
    show('heard');
    $('heard-text').focus();
  }
}

// ---------- reading aloud ----------
function quiet() {
  reading = null;
  const voice = window.speechSynthesis;
  if (voice && (voice.speaking || voice.pending)) voice.cancel();
}

// Some browsers know their voices only a moment after the page is opened.
function loadVoices() {
  return new Promise((done) => {
    const voices = window.speechSynthesis ? window.speechSynthesis.getVoices() : [];
    if (voices.length > 0 || !window.speechSynthesis) {
      done(voices);
      return;
    }
    const now = () => done(window.speechSynthesis.getVoices());
    window.speechSynthesis.addEventListener('voiceschanged', now, { once: true });
    setTimeout(now, 2000);
  });
}

async function readAloud(text) {
  quiet();
  if (!$('aloud').checked) return;
  const mine = {};
  reading = mine;
  const voice = pickVoice(await loadVoices());
  if (reading !== mine) return;
  if (voice === null) {
    const note = 'This computer has no English voice for this browser, so answers are not read aloud.';
    if ($('voice').textContent === '') $('voice').textContent = note; // said once
    return;
  }
  mine.words = new SpeechSynthesisUtterance(text); // kept: some browsers stop in the middle without it
  mine.words.voice = voice;
  mine.words.lang = voice.lang;
  window.speechSynthesis.speak(mine.words);
  $('voice').textContent = '';
}

$('speak').addEventListener('click', () => {
  if (!canSpeak()) return;
  if (speaking === 'listening') stopListening(take);
  else listen();
});

$('again').addEventListener('click', () => {
  listen();
  $('speak').focus();
});

$('heard').addEventListener('submit', (event) => {
  event.preventDefault();
  const text = $('heard-text').value.trim();
  if (!text || !canSpeak()) return;
  const count = correctedWords(heard, text);
  dropTake();
  say('You', text);
  if (count > 0) add('p', 'fixed', 'You corrected ' + count + (count === 1 ? ' word' : ' words'));
  send(text);
  $('speak').focus();
});

$('heard-text').addEventListener('keydown', (event) => {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  $('heard').requestSubmit();
});

$('aloud').addEventListener('change', () => { if (!$('aloud').checked) quiet(); });

window.addEventListener('pagehide', () => {
  dropTake();
  quiet();
});

if (window.speechSynthesis) window.speechSynthesis.getVoices(); // some browsers start to load them only now"""

SCRIPT_PARTS = {
    "TALK_CODE": _CODE,
    "TALK_TIMER": "telling = ",
    "TALK_DRAW": "\n  drawTalk();",
    "TALK_REPLY": "\n    readAloud(reply.agent_utterance);",
    "TALK_TYPED": "\n  dropTake();",
    "TALK_NEW": "\n  dropTake();\n  quiet();",
}
"""What goes into the marked places of the script in page.py."""
