// Nerd's main window. Talks to Python through window.pywebview.api (nerd/app.py, class Api).
const $ = (id) => document.getElementById(id);
const WORDS = { starting: 'Starting', asleep: 'Ready', listening: 'Listening', thinking: 'Thinking', talking: 'Talking',
  paused: 'Paused', nomodel: 'Needs a speech model', error: 'Problem' };
const AWAKE = new Set(['listening', 'thinking', 'talking']);
const MEDIA_KEYS = ['play_pause', 'next', 'previous', 'volume_up', 'volume_down', 'mute', 'stop'];
let api, S, status = { state: 'starting', activity: [], level: 0 };

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && typeof v !== 'string') e[k] = v;
    else e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false && kid !== '') e.append(kid.nodeType ? kid : String(kid));
  return e;
}
const btn = (text, onclick, cls = 'btn') => el('button', { class: cls, type: 'button', onclick }, text);
function flash(id, text, cls = 'good') { const n = $(id); n.className = 'small ' + cls; n.textContent = text; clearTimeout(n._t); n._t = setTimeout(() => (n.textContent = ''), 5000); }

// ---------- tabs ----------
function show(page) {
  document.querySelectorAll('.page').forEach((p) => p.classList.toggle('shown', p.id === 'page-' + page));
  document.querySelectorAll('.tabs button').forEach((b) => (b.dataset.page === page ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current')));
  ({ commands: loadCommands, settings: renderSettings })[page]?.();
}
document.querySelectorAll('.tabs button').forEach((b) => b.addEventListener('click', () => show(b.dataset.page)));

// ---------- home and status ----------
let feedKey = '', keysKey = '';
function renderStatus() {
  const st = status.state;
  $('state-word').textContent = WORDS[st] || st;
  $('state').className = 'state ' + (AWAKE.has(st) ? 'awake' : st === 'asleep' ? 'ready' : ['error', 'nomodel'].includes(st) ? 'problem' : '');
  const hk = status.hotkey || 'Ctrl+Alt+N';
  if (hk !== keysKey) {
    keysKey = hk;
    $('keys').replaceChildren(...hk.split('+').flatMap((k, i) => (i ? [el('span', {}, '+'), el('kbd', {}, k)] : [el('kbd', {}, k)])));
  }
  $('wake-line').textContent = status.wake_word ? `Or say “${status.wake}”.` : '';
  $('home-problem').textContent = ['error', 'nomodel', 'paused'].includes(st) ? status.note : '';
  const key = status.activity.length + (status.activity.at(-1)?.text || '');
  if (key !== feedKey) {
    feedKey = key;
    $('feed').replaceChildren(...status.activity.slice(-8).reverse().map((a) =>
      el('li', { class: a.who }, el('span', { class: 'who' }, a.who === 'you' ? 'You' : 'Nerd'), el('span', {}, a.text), el('span', { class: 't' }, a.t))));
    $('feed-empty').hidden = status.activity.length > 0;
  }
  for (const id of ['mic-meter', 'setup-meter']) $(id).style.width = Math.round(Math.sqrt(status.level || 0) * 100) + '%';
}
async function poll() {
  try { status = await api.status(); renderStatus(); } catch { /* closing */ }
  setTimeout(poll, 150);
}
$('ask-form').onsubmit = async (e) => {
  e.preventDefault();
  const text = $('ask-input').value.trim();
  if (!text) return;
  $('ask-input').value = '';
  await api.run_text(text);
};

// ---------- commands ----------
let C = { commands: [], types: {}, built_in: [] }, draft = null;
async function loadCommands() {
  C = await api.commands();
  $('builtins').replaceChildren(...C.built_in.map(([say, what]) => el('tr', {}, el('td', {}, say), el('td', { class: 'muted' }, what))));
  $('cmd-empty').hidden = C.commands.length > 0;
  $('cmd-list').replaceChildren(...C.commands.map((c) => el('div', { class: 'cmd' },
    el('div', {}, el('h2', {}, `“${c.phrase}”`), el('ol', {}, c.steps.map((s) => el('li', {}, s)))),
    el('div', { class: 'row', style: 'align-self:start' }, btn('Try', () => api.try_command(c.phrase)), btn('Edit', () => edit(c)),
      btn('Delete', async () => { if (confirm(`Delete “${c.phrase}”?`)) { await api.delete_command(c.phrase); loadCommands(); } }, 'btn danger')))));
}
function edit(c) {
  draft = { old: c ? c.phrase : null, steps: c ? c.actions.map((a) => ({ ...a })) : [{ do: 'open_app' }] };
  $('ed-phrase').value = c ? c.phrase : '';
  $('ed-error').textContent = '';
  $('editor').hidden = false;
  renderSteps();
  $('ed-phrase').focus();
}
function renderSteps() {
  $('ed-steps').replaceChildren(...draft.steps.map((s, i) => {
    const t = C.types[s.do];
    if (s.do === 'media' && !s[t.field]) s[t.field] = MEDIA_KEYS[0];
    const pick = el('select', { 'aria-label': 'What to do', onchange: (e) => { s.do = e.target.value; renderSteps(); } },
      Object.entries(C.types).map(([k, v]) => el('option', { value: k, selected: k === s.do }, v.label)));
    const value = s.do === 'media'
      ? el('select', { 'aria-label': t.label, onchange: (e) => (s[t.field] = e.target.value) }, MEDIA_KEYS.map((k) => el('option', { value: k, selected: s[t.field] === k }, k.replace('_', ' '))))
      : el('input', { type: 'text', value: s[t.field] || '', placeholder: t.hint, 'aria-label': t.label, oninput: (e) => (s[t.field] = e.target.value) });
    return el('div', { class: 'step' }, el('span', { class: 'n' }, i + 1), pick, value, btn('Remove', () => { draft.steps.splice(i, 1); renderSteps(); }));
  }));
}
$('new-cmd').onclick = () => edit(null);
$('ed-add').onclick = () => { draft.steps.push({ do: 'open_app' }); renderSteps(); };
$('ed-cancel').onclick = () => ($('editor').hidden = true);
$('ed-save').onclick = async () => {
  const r = await api.save_command($('ed-phrase').value, draft.steps, draft.old);
  if (!r.ok) { $('ed-error').textContent = r.error; return; }
  $('editor').hidden = true;
  loadCommands();
};
$('import-cmd').onclick = async () => {
  const r = await api.import_commands();
  if (r.ok) { flash('cmd-msg', `Imported ${r.added} command${r.added === 1 ? '' : 's'}.`); loadCommands(); } else if (r.error) flash('cmd-msg', r.error, 'error');
};
$('export-cmd').onclick = async () => { const p = await api.export_commands(); if (p) flash('cmd-msg', 'Saved to ' + p); };

// ---------- settings ----------
let running = {};
async function renderSettings() {
  S = await api.settings();
  const c = S.cfg;
  $('hotkey').replaceChildren(...S.hotkeys.map((h) => el('option', { value: h, selected: h === c.hotkey }, h)));
  $('hotkey-msg').textContent = S.hotkey_error || '';
  $('wake-word').checked = c.wake_word; $('wake').value = c.wake; $('wake-row').hidden = !c.wake_word;
  renderProvider();
  $('memory').value = await api.memory();
  refreshModels();
  micOptions($('mic'));
  $('voice').replaceChildren(el('option', { value: '' }, 'Windows default'), ...S.voices.map((v) => el('option', { value: v, selected: v === c.voice }, v)));
  $('rate').value = c.voice_rate; $('say-yes').checked = c.say_yes; $('speak-typed').checked = c.speak_typed;
  $('login').checked = S.login; $('listening').checked = status.state !== 'paused'; $('confirm-keys').checked = c.confirm_keys;
  $('version').textContent = S.version; $('data-dir').textContent = S.data_dir;
  api.ai_detect().then((r) => { running = r; renderProvider(); });
}
$('hotkey').onchange = async () => { const err = await api.set_hotkey($('hotkey').value); $('hotkey-msg').textContent = err; };
$('wake-word').onchange = async () => { await api.save({ wake_word: $('wake-word').checked }); $('wake-row').hidden = !$('wake-word').checked; };
$('wake-save').onclick = async () => {
  const wake = $('wake').value.trim().toLowerCase().replace(/[^a-z' ]/g, '').replace(/\s+/g, ' ');
  if (wake.split(' ').length < 2) return flash('wake-msg', 'Use at least two words, so Nerd doesn’t wake by accident.', 'error');
  await api.save({ wake }); flash('wake-msg', 'Saved.');
};
$('mic').onchange = () => api.save({ mic: $('mic').value === '' ? null : +$('mic').value });
$('voice').onchange = $('rate').onchange = () => api.save({ voice: $('voice').value, voice_rate: +$('rate').value });
$('voice-preview').onclick = () => api.preview_voice($('voice').value, +$('rate').value);
$('say-yes').onchange = () => api.save({ say_yes: $('say-yes').checked });
$('speak-typed').onchange = () => api.save({ speak_typed: $('speak-typed').checked });
$('confirm-keys').onchange = () => api.save({ confirm_keys: $('confirm-keys').checked });
$('login').onchange = async () => ($('login').checked = await api.set_login($('login').checked));
$('listening').onchange = () => ($('listening').checked ? api.resume() : api.pause());
$('open-data').onclick = () => api.open_data_folder();
$('source-link').onclick = () => api.open_link('https://github.com/NowfaL1N/ai-voice-assistant');
$('rerun-setup').onclick = () => startSetup();
$('quit').onclick = () => api.quit();
$('memory-save').onclick = async () => { await api.save_memory($('memory').value); flash('memory-msg', 'Saved.'); };

// AI: one dropdown, then only the fields that provider needs
const GROUPS = [['local', 'On this PC'], ['account', 'With your account'], ['key', 'With an API key'], ['none', 'None']];
let pick = null;
function renderProvider() {
  pick = pick || S.cfg.ai.provider;
  $('provider').replaceChildren(...GROUPS.map(([g, title]) => el('optgroup', { label: title },
    Object.entries(S.providers).filter(([, p]) => p.group === g).map(([id, p]) =>
      el('option', { value: id, selected: id === pick }, p.name + (id in running ? ' (running)' : '') + (S.cfg.ai.provider === id && id !== 'none' ? ' (in use)' : ''))))));
  const p = S.providers[pick], cur = S.cfg.ai.provider === pick ? S.cfg.ai : { model: '', base_url: '' };
  const result = el('p', { class: 'small', style: 'margin:10px 0 0' });
  const list = el('datalist', { id: 'model-list' }, (running[pick] || []).map((m) => el('option', { value: m })));
  const model = el('input', { type: 'text', list: 'model-list', value: cur.model || (running[pick] || [])[0] || '', placeholder: 'Model', class: 'grow', 'aria-label': 'Model' });
  const base = el('input', { type: 'text', value: cur.base_url || p.base || '', class: 'grow', 'aria-label': 'Server address' });
  const key = el('input', { type: 'password', placeholder: S.cfg.has_key[pick] ? 'Key saved. Paste a new one to replace it.' : 'Paste your API key', class: 'grow', autocomplete: 'off', 'aria-label': 'API key' });
  const say = (cls, text) => { result.className = 'small ' + cls; result.textContent = text; };
  const save = () => api.set_ai(pick, model.value.trim(), p.group === 'local' ? base.value.trim() : '', p.group === 'key' && key.value ? key.value : null);
  const parts = [];
  if (p.group === 'none') {
    parts.push(el('p', { class: 'muted' }, 'Commands and built-in requests still work. Anything else gets “I don’t know that one.”'),
      btn('Use no AI', async () => { await api.set_ai('none'); S = await api.settings(); say('good', 'Saved.'); renderProvider(); }, 'btn primary'), result);
    return $('ai-detail').replaceChildren(...parts);
  }
  if (p.group === 'local') parts.push(el('p', { class: 'muted small' }, pick in running ? `${p.name} is running.` : `${p.name} isn’t running. Start it first.`,
    p.site ? [' ', el('button', { class: 'link', onclick: () => api.open_link(p.site) }, `Get ${p.name}`)] : ''), el('label', { class: 'field' }, 'Server address', base));
  if (p.group === 'account') parts.push(el('p', { class: 'muted small' }, S.claude_found ? 'Claude Code is installed. Sign in once with your Claude Pro or Max account.' : 'Nerd reaches Claude through Claude Code. Install it, then sign in.'),
    el('div', { class: 'row', style: 'margin-bottom:14px' }, btn('Install Claude Code', () => api.claude_install()),
      btn('Sign in', async () => { if (!(await api.claude_signin())) say('error', 'Install Claude Code first.'); })));
  if (p.group === 'key') parts.push(el('label', { class: 'field' }, 'API key', el('div', { class: 'row' }, key, btn('Get a key', () => api.open_link(p.site)))));
  parts.push(el('label', { class: 'field' }, 'Model', el('div', { class: 'row' }, model, list, btn('List models', async () => {
    await save(); say('muted', 'Loading…');
    const r = await api.ai_models();
    if (!r.ok) return say('error', r.error);
    list.replaceChildren(...r.models.map((m) => el('option', { value: m })));
    if (!model.value && r.models.length) model.value = r.models[0];
    say('good', `${r.models.length} models. Click the model box to choose.`);
  }))), btn('Save and test', async () => {
    await save(); key.value = ''; say('muted', 'Testing…');
    const r = await api.ai_test(); S = await api.settings();
    say(r.ok ? 'good' : 'error', r.message);
  }, 'btn primary'), result);
  $('ai-detail').replaceChildren(...parts);
}
$('provider').onchange = () => { pick = $('provider').value; renderProvider(); };

// speech models
function inUse(m, list) {   // which model of its kind Nerd is using right now
  const mine = list.filter((x) => x.kind === m.kind && x.installed);
  if (m.kind === 'sharp') {
    const w = S.cfg.sharp_model;
    return w !== 'off' && m.installed && (w === m.id || (!mine.some((x) => x.id === w) && m === mine[0]));
  }
  return m.installed && (S.cfg.speech_model === m.id || (!mine.some((x) => x.id === S.cfg.speech_model) && m === mine[0]));
}
function modelRows(list, compact) {
  return list.map((m) => {
    const d = m.download, using = inUse(m, S.models);
    const key = m.kind === 'sharp' ? 'sharp_model' : 'speech_model';
    let action;
    if (d && ['downloading', 'unpacking'].includes(d.state)) action = el('span', { class: 'muted small' }, d.state === 'unpacking' ? 'Unpacking…' : `${Math.round(d.done / 1e6)} of ${Math.round(d.total / 1e6)} MB`);
    else if (!m.installed) action = btn(`Download ${m.mb} MB`, async () => { await api.download_model(m.id); watchModels(); }, compact ? 'btn primary' : 'btn');
    else if (using) action = el('span', { class: 'tag' }, 'In use');
    else action = el('div', { class: 'row' }, btn('Use', async () => { await api.save({ [key]: m.id }); S = await api.settings(); refreshModels(); }),
      compact ? '' : btn('Remove', async () => { await api.remove_model(m.id); S = await api.settings(); refreshModels(); }, 'btn danger'));
    return el('div', { class: 'model' }, el('div', {}, el('b', {}, m.name), el('div', { class: 'muted small' }, m.note)), action,
      d && d.state === 'downloading' ? el('div', { class: 'bar' }, el('i', { style: `width:${(100 * d.done / d.total).toFixed(1)}%` })) : '',
      d && d.state === 'error' ? el('div', { class: 'error small', style: 'grid-column:1/-1' }, d.error) : '');
  });
}
const vosk = () => S.models.filter((m) => m.kind !== 'sharp');
const sharp = () => S.models.filter((m) => m.kind === 'sharp');
function refreshModels() {
  $('models').replaceChildren(...modelRows(vosk(), false));
  $('sharp-on').checked = S.cfg.sharp_model !== 'off';
  $('sharp-models').hidden = S.cfg.sharp_model === 'off';
  $('sharp-models').replaceChildren(...modelRows(sharp(), false));
  $('setup-models').replaceChildren(el('h3', { class: 'sub', style: 'margin-top:0' }, 'Listening (needed)'), ...modelRows(vosk(), true),
    el('h3', { class: 'sub' }, 'Sharper words (recommended)'), ...modelRows(sharp(), true));
  if (setupStep === 1) $('setup-next').disabled = !vosk().some((m) => m.installed);
}
$('sharp-on').onchange = async () => { await api.save({ sharp_model: $('sharp-on').checked ? 'auto' : 'off' }); S = await api.settings(); refreshModels(); };
let watching = false;
async function watchModels() {
  if (watching) return; watching = true;
  while (true) {
    S.models = await api.models();
    if (S.models.some((m) => m.installed) && !S.cfg.speech_model) S = await api.settings();
    refreshModels();
    if (!S.models.some((m) => m.download && ['downloading', 'unpacking'].includes(m.download.state))) break;
    await new Promise((r) => setTimeout(r, 400));
  }
  watching = false;
}
function micOptions(sel) {
  sel.replaceChildren(el('option', { value: '' }, 'Windows default'), ...S.mics.map((m) => el('option', { value: m.id, selected: S.cfg.mic === m.id }, m.name)));
}

// ---------- first-run setup ----------
let setupStep = 0, setupChoice = 'none', setupLocal = {};
function setupGo(n) {
  setupStep = n;
  [1, 2, 3].forEach((i) => ($('setup-' + i).hidden = i !== n));
  [...$('steps').children].forEach((bar, i) => bar.classList.toggle('done', i < n));
  $('setup-back').style.visibility = n === 1 ? 'hidden' : 'visible';
  $('setup-next').textContent = n === 3 ? 'Finish' : 'Next';
  $('setup-next').disabled = n === 1 && !vosk().some((m) => m.installed);
  if (n === 2) micOptions($('setup-mic'));
  if (n === 3) setupAI();
}
async function setupAI() {
  setupLocal = await api.ai_detect();
  const opts = [];
  for (const id of ['ollama', 'lmstudio']) if (setupLocal[id]?.length) opts.push([id, `${S.providers[id].name} on this PC`, `Found it running, with ${setupLocal[id][0]}.`]);
  opts.push(['claude_code', 'Claude, with my Claude account', S.claude_found ? 'You’ll sign in once in Settings.' : 'You’ll install Claude Code and sign in, in Settings.']);
  opts.push(['key', 'Another AI, with an API key', 'OpenAI, Anthropic, Gemini, Groq or OpenRouter.']);
  opts.push(['none', 'No AI for now', 'Commands, opening apps, search, music and volume still work.']);
  if (!opts.some(([id]) => id === setupChoice)) setupChoice = opts[0][0];
  $('setup-ai').replaceChildren(...opts.map(([id, name, note]) => el('label', { class: 'choice' + (id === setupChoice ? ' picked' : '') },
    el('input', { type: 'radio', name: 'setup-ai', checked: id === setupChoice, onchange: () => { setupChoice = id; setupAI(); } }),
    el('span', {}, el('b', {}, name), el('span', { class: 'muted small' }, note)))));
}
$('setup-mic').onchange = () => api.save({ mic: $('setup-mic').value === '' ? null : +$('setup-mic').value });
$('setup-back').onclick = () => setupGo(setupStep - 1);
$('setup-next').onclick = async () => {
  if (setupStep < 3) return setupGo(setupStep + 1);
  let next = 'home';
  if (setupChoice === 'ollama' || setupChoice === 'lmstudio') await api.set_ai(setupChoice, setupLocal[setupChoice][0], '', null);
  else if (setupChoice === 'claude_code') { await api.set_ai('claude_code', 'claude-haiku-5-5', '', null); pick = 'claude_code'; next = 'settings'; }
  else if (setupChoice === 'key') { pick = 'openai'; next = 'settings'; }
  else await api.set_ai('none');
  await api.finish_setup();
  $('setup').classList.remove('shown');
  show(next);
};
async function startSetup() {
  S = await api.settings();
  $('setup').classList.add('shown');
  setupGo(1);
  refreshModels();
  if (S.models.some((m) => m.download)) watchModels();
}

// ---------- start ----------
async function start() {
  S = await api.settings();
  if (!S.cfg.setup_done) startSetup();
  poll();
}
if (window.pywebview?.api) { api = window.pywebview.api; start(); }
else window.addEventListener('pywebviewready', () => { api = window.pywebview.api; start(); });
setTimeout(() => { if (!api && window.NerdPreviewApi) { api = window.NerdPreviewApi(); start(); } }, 800);   // design preview in a browser
