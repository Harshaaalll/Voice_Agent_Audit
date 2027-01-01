"""The one web page of the practice bot, served at `GET /`: a small chat with the model, or a note from the stub.

Everything is in this file: no other files, fonts or addresses are loaded, and the content security policy only allows
the page's own style and scripts (by hash) and requests to its own server. All text is put in with `textContent`.
The version you can speak to has its extra parts in talk.py; the other version holds nothing of them.
"""

from __future__ import annotations

import base64
import hashlib
from html import escape

from vaa_reference_agent import talk
from vaa_reference_agent.prompt import CHECK_FIRST

RECOMMENDED_MODEL = "qwen3:1.7b"

_STYLE = """
:root{color-scheme:dark;--bg:#0f1418;--surface:#151c21;--surface-2:#1b242a;--border:rgba(255,255,255,.08);
--border-strong:#61707a;--text:#e6edf0;--muted:#9aa8b1;--accent:#7fd1b9;--accent-hover:#9fe0cc;--on-accent:#0f1418;
--bad:#ff8a80}
@media (prefers-color-scheme:light){:root{color-scheme:light;--bg:#f6f8f7;--surface:#fff;--surface-2:#eef2f1;
--border:rgba(15,20,24,.1);--border-strong:#7a8890;--text:#0f1418;--muted:#4a5a63;--accent:#0b6e58;
--accent-hover:#095c4a;--on-accent:#fff;--bad:#b42318}}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--text);
font:16px/1.5 Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:560px;margin:0 auto;padding:24px 16px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px}
h1{font-size:22px;line-height:1.3;margin:0}
p{margin:0;overflow-wrap:anywhere}
.sub{font-size:14px;color:var(--muted);margin:4px 0 20px}
.who{font-size:13px;color:var(--muted);margin:0 0 4px}
.said{width:fit-content;max-width:85%;padding:9px 12px;border-radius:12px;margin:0 0 14px;background:var(--surface-2);
white-space:pre-wrap}
.you{margin-left:auto;text-align:right}
.said.you{background:var(--accent);color:var(--on-accent);text-align:left}
.did{border-left:3px solid var(--accent);padding:2px 0 2px 10px;margin:0 0 14px;font-size:15px}
.did small{display:block;font-size:14px;color:var(--muted);overflow-wrap:anywhere}
.did.failed{border-color:var(--bad)}
.note{color:var(--muted);font-size:15px;margin:0 0 14px}
.error{border:1px solid var(--bad);border-radius:8px;padding:12px;margin:0 0 14px}
.error button{margin-top:10px}
form{display:flex;flex-wrap:wrap;gap:8px}
label{flex:1 0 100%;font-size:14px;color:var(--muted)}
input{flex:1 1 0;min-width:0;min-height:44px;padding:9px 12px;border:1px solid var(--border-strong);border-radius:8px;
background:var(--surface-2);color:var(--text);font:inherit}
button{min-height:44px;padding:9px 16px;border:1px solid var(--accent);border-radius:8px;background:var(--accent);
color:var(--on-accent);font:inherit;font-weight:600;cursor:pointer}
button:hover{background:var(--accent-hover)}
button:disabled{opacity:.55;cursor:default}
button.plain{background:none;color:var(--text);border-color:var(--border-strong);margin-top:12px}
button.plain:hover{background:var(--surface-2)}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
code{font:14px/1.5 ui-monospace,Consolas,monospace;background:var(--surface-2);padding:2px 5px;border-radius:4px;
overflow-wrap:anywhere}
pre{margin:8px 0 16px;white-space:pre-wrap}
pre code{display:block;padding:10px 12px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
"""

# WAIT_NOTE and ON_503 are filled in below: they differ between a local model and one at Google.
# The TALK_ places are empty, except on the page you can speak to.
_SCRIPT_TEMPLATE = r"""
'use strict';
const { model, customer, limit } = document.body.dataset;
const $ = (id) => document.getElementById(id);
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December'];
const ACTIONS = {
  lookup_account: ['Looked up the loan', 'Could not look up the loan.'],
  record_promise: ['Saved the promise', 'Could not save the promise.'],
  schedule_callback: ['Booked a callback', 'Could not book the callback.'],
  transfer_to_human: ['Asked for a person (practice only)', 'Could not ask for a person.'],
  end_call: ['Ended the call', 'Could not end the call.'],
};
let call = null; // the open call: { id, history, busy, ended, stop }TALK_CODE

function add(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = text;
  $('log').append(node);
  return node;
}

function say(who, text) {
  const side = who === 'You' ? ' you' : '';
  add('p', 'who' + side, who);
  add('p', 'said' + side, text);
}

// Screen readers hear this once. The seconds counter is not announced.
function announce(text) {
  $('announce').textContent = '';
  TALK_TIMERsetTimeout(() => { $('announce').textContent = text; }, 50);
}

const rupees = (n) => 'Rs ' + Number(n).toLocaleString('en-IN');
function day(iso) {
  const [year, month, date] = String(iso).split('-').map(Number);
  const text = date + ' ' + MONTHS[month - 1];
  return year === new Date().getFullYear() ? text : text + ' ' + year;
}

// What a tool did, from its result and never from the bot's words.
function detail(name, result) {
  if (name === 'lookup_account') {
    const whose = result.customer_name === customer ? '' : result.customer_name + ': ';
    return whose + rupees(result.amount_due) + ', due ' + day(result.due_date);
  }
  if (name === 'record_promise') return rupees(result.amount) + ' on ' + day(result.date);
  if (name === 'schedule_callback') return day(result.date) + ' at ' + result.time;
  return result.reason || result.outcome || '';
}

function showAction(tool) {
  const words = Object.hasOwn(ACTIONS, tool.name) ? ACTIONS[tool.name] : ['', 'Tried an unknown action.'];
  const ok = tool.result.ok === true;
  const done = tool.result.already_saved === true ? 'This promise was already saved' : words[0];
  const title = ok ? done : words[1] + ' Nothing was saved.';
  const more = ok ? detail(tool.name, tool.result) : tool.result.error;
  const node = add('div', ok ? 'did' : 'did failed', title);
  if (more) {
    const small = document.createElement('small');
    small.textContent = more;
    node.append(small);
  }
  return more ? title.replace(/\.$/, '') + ': ' + more : title;
}

function draw() {
  $('empty').hidden = call !== null;
  $('form').hidden = call === null || call.ended;
  $('ended').hidden = call === null || !call.ended;
  $('new').hidden = call === null;
  $('send').disabled = call !== null && (call.busy || call.failed);TALK_DRAW
}

function showError(status, message, retry) {
  const box = add('div', 'error', '');
  const text = document.createElement('p');
  if (status === 503) {
    ON_503
  } else if (status === 504) {
    text.textContent = 'No reply after ' + limit + ' s. Try again.';
  } else if (status === 502) {
    text.textContent = 'The AI gave no usable reply. Try again.';
  } else if (status === 0) {
    text.textContent = 'The practice bot is not running. Start it again, then press Try again.';
  } else {
    text.textContent = 'Something went wrong. Try again, or press New call.';
  }
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = 'Try again';
  button.addEventListener('click', () => { box.remove(); $('message').focus(); retry(); });
  box.append(text, button);
  announce(text.textContent);
}

function body(current, text) {
  // the server takes up to 200 turns and 64 kB
  let history = current.history.slice(-100);
  for (;;) {
    const data = JSON.stringify({
      schema_version: '1', conversation_id: current.id, history, user_utterance: text, scenario_context: {},
    });
    if (history.length === 0 || new TextEncoder().encode(data).length < 60000) return data;
    history = history.slice(1);
  }
}

async function send(text) {
  const current = call;
  current.busy = true;
  current.failed = false;
  draw();
  const start = Date.now();
  const tick = () => {
    const seconds = Math.floor((Date.now() - start) / 1000);
    $('wait').textContent = 'Writing a reply... ' + seconds + ' s.WAIT_NOTE';
  };
  tick();
  $('wait').hidden = false;
  const timer = setInterval(tick, 1000);
  let status = 0;
  let reply = null;
  let message = '';
  try {
    const response = await fetch('turn', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body(current, text),
      signal: current.stop.signal,
    });
    status = response.status;
    if (response.ok) reply = await response.json();
    else message = (await response.json().catch(() => ({}))).message;
  } catch {
    status = 0;
  }
  clearInterval(timer);
  if (call !== current) return; // New call was pressed meanwhile
  $('wait').hidden = true;
  current.busy = false;
  if (reply === null) {
    current.failed = true;
    draw();
    showError(status, message, () => send(text));
  } else {
    if (text) current.history.push({ role: 'user', text });
    current.history.push({ role: 'agent', text: reply.agent_utterance });
    const spoken = reply.tool_calls.map(showAction);
    say('Bot · Priya', reply.agent_utterance);TALK_REPLY
    current.ended = reply.end_call;
    draw();
    if (current.ended) {
      spoken.push('Bot: ' + reply.agent_utterance, $('ended').textContent);
      $('new').focus();
    } else {
      spoken.push('Bot: ' + reply.agent_utterance);
    }
    announce(spoken.join('\n'));
  }
  $('log').lastElementChild.scrollIntoView({ block: 'nearest' });
}

$('start').addEventListener('click', () => {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
  call = { id, history: [], busy: false, failed: false, ended: false, stop: new AbortController() };
  draw();
  $('message').focus();
  send('');
});

$('form').addEventListener('submit', (event) => {
  event.preventDefault();
  const text = $('message').value.trim();
  if (!text || call === null || call.busy || call.failed || call.ended) return;TALK_TYPED
  $('message').value = '';
  $('message').focus();
  say('You', text);
  send(text);
});

$('new').addEventListener('click', () => {
  const old = call;
  call = null;
  old.stop.abort();TALK_NEW
  fetch('reset', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ conversation_id: old.id }),
  }).catch(() => {}); // the next call has a new id, so nothing is lost
  $('log').textContent = '';
  $('announce').textContent = '';
  $('message').value = '';
  $('wait').hidden = true;
  draw();
  $('start').focus();
});

draw();
"""

_LOCAL_503 = """const command = document.createElement('code');
    command.textContent = 'ollama pull ' + model;
    text.append('The AI model is not running. Start Ollama, run ', command, ', then press Try again.');"""
_GOOGLE_503 = "text.textContent = message || 'The AI model cannot be used now. Try again later.';"


def _script(wait_note: str, on_503: str, speak: bool = False) -> str:
    script = _SCRIPT_TEMPLATE.replace("WAIT_NOTE", wait_note).replace("ON_503", on_503)
    for place, code in talk.SCRIPT_PARTS.items():
        script = script.replace(place, code if speak else "")
    return script


_SLOW = " Slow is normal on a laptop."
_SCRIPT, _GOOGLE_SCRIPT = _script(_SLOW, _LOCAL_503), _script("", _GOOGLE_503)
_TALK_SCRIPT, _GOOGLE_TALK_SCRIPT = _script(_SLOW, _LOCAL_503, True), _script("", _GOOGLE_503, True)
_TALK_STYLE = _STYLE + talk.STYLE


def _hash(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"


def _policy(style: str, *scripts: str) -> str:
    return (
        f"default-src 'none'; style-src {_hash(style)}; script-src {' '.join(map(_hash, scripts))}; "
        "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


CONTENT_SECURITY_POLICY = _policy(_STYLE, _SCRIPT, _GOOGLE_SCRIPT)
TALK_SECURITY_POLICY = _policy(_TALK_STYLE, _TALK_SCRIPT, _GOOGLE_TALK_SCRIPT)


def _head(style: str = _STYLE) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Practice bot</title>
<link rel="icon" href="data:,">
<style>{style}</style>
</head>
"""


_CHECK_FIRST = " This version is told to check the amount and the date with you before it saves a promise."


def chat_page(
    model: str,
    customer: str,
    turn_timeout: float,
    check_first: bool = CHECK_FIRST,
    speak: bool = False,
    other_host: str | None = None,
) -> str:
    """The page for a model through Ollama. `speak`: with the button to speak. `other_host`: the other computer that the
    model runs on."""
    about = f"Real AI on {f'another computer ({other_host})' if other_host else 'this laptop'}: {model}."
    about += " Fictional customer and loan."
    about += f" {talk.PRIVACY}" if speak else ""
    if other_host:
        about += f" {'The text you send goes' if speak else 'What you type is sent'} to that computer."
    about += _CHECK_FIRST if check_first else ""
    return _chat_page(about, _TALK_SCRIPT if speak else _SCRIPT, model, customer, turn_timeout, speak)


def google_chat_page(
    model: str, customer: str, turn_timeout: float, check_first: bool = CHECK_FIRST, speak: bool = False
) -> str:
    about = f"Real AI from Google: {model}. Fictional customer and loan. "
    about += f"{talk.PRIVACY} The text you send goes to Google." if speak else "What you type is sent to Google."
    about += _CHECK_FIRST if check_first else ""
    return _chat_page(about, _GOOGLE_TALK_SCRIPT if speak else _GOOGLE_SCRIPT, model, customer, turn_timeout, speak)


def _chat_page(about: str, script: str, model: str, customer: str, turn_timeout: float, speak: bool) -> str:
    model, customer = escape(model), escape(customer)
    button, label, switch = talk.PAGE_PARTS if speak else ("", "Your message", "")
    head = _head(_TALK_STYLE if speak else _STYLE)
    return f"""{head}<body data-model="{model}" data-customer="{customer}" data-limit="{turn_timeout:g}">
<main>
<div class="card">
<h1>Practice bot</h1>
<p class="sub">{escape(about)}</p>
<div id="empty">
<p class="note">You are {customer}. Say hello.</p>
<button type="button" id="start">Start call</button>
</div>
<div id="log"></div>
<p id="wait" class="note" hidden></p>
{button}<form id="form" autocomplete="off" hidden>
<label for="message">{label}</label>
<input id="message" type="text" maxlength="2000" enterkeyhint="send">
<button type="submit" id="send">Send</button>
</form>
<p id="ended" class="note" hidden>Call ended. Press New call.</p>
<button type="button" id="new" class="plain" hidden>New call</button>
{switch}<p id="announce" class="sr" role="status"></p>
</div>
</main>
<script>{script}</script>
</body>
</html>
"""


def stub_page() -> str:
    return f"""{_head()}<body>
<main>
<div class="card">
<h1>Practice bot</h1>
<p class="sub">This is the scripted bot. It follows fixed rules and uses no AI.</p>
<p>To talk to the real one, install Ollama, stop this bot, and run:</p>
<pre><code>ollama pull {RECOMMENDED_MODEL}
uv run python -m vaa_reference_agent --model {RECOMMENDED_MODEL}</code></pre>
<p>Then open this page again.</p>
</div>
</main>
</body>
</html>
"""
