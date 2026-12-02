"""Nerd's brain: whichever AI the user picked. Every provider gets the same instructions and answers with JSON
that picks from Nerd's actions (see actions.py), so they're interchangeable.

  On this PC:     Ollama, LM Studio, or any OpenAI-compatible server (llama.cpp, Jan, vLLM, LocalAI...)
  Your account:   Claude, through Claude Code signed in to a Claude plan (no API key)
  An API key:     OpenAI, Anthropic, Google Gemini, Groq, OpenRouter
  No AI:          wake word, custom and instant commands still work
"""
import base64
import glob
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from . import store

log = logging.getLogger('nerd')
NO_WINDOW = 0x08000000

PROVIDERS = {
    'none':        {'name': 'No AI', 'group': 'none', 'blurb': 'Wake word, your commands and instant commands only.'},
    'ollama':      {'name': 'Ollama', 'group': 'local', 'base': 'http://localhost:11434/v1', 'blurb': 'Free, runs on this PC. ollama.com', 'site': 'https://ollama.com/download'},
    'lmstudio':    {'name': 'LM Studio', 'group': 'local', 'base': 'http://localhost:1234/v1', 'blurb': 'Free, runs on this PC. Start its local server first.', 'site': 'https://lmstudio.ai'},
    'custom':      {'name': 'Other local server', 'group': 'local', 'base': 'http://localhost:8080/v1', 'blurb': 'Any OpenAI-compatible server: llama.cpp, Jan, LocalAI, vLLM.'},
    'claude_code': {'name': 'Claude', 'group': 'account', 'blurb': 'Uses your Claude Pro or Max plan through Claude Code. No API key.', 'site': 'https://claude.com/claude-code'},
    'openai':      {'name': 'OpenAI', 'group': 'key', 'base': 'https://api.openai.com/v1', 'site': 'https://platform.openai.com/api-keys'},
    'anthropic':   {'name': 'Anthropic', 'group': 'key', 'base': 'https://api.anthropic.com/v1', 'site': 'https://console.anthropic.com/settings/keys'},
    'gemini':      {'name': 'Google Gemini', 'group': 'key', 'base': 'https://generativelanguage.googleapis.com/v1beta/openai', 'site': 'https://aistudio.google.com/apikey'},
    'groq':        {'name': 'Groq', 'group': 'key', 'base': 'https://api.groq.com/openai/v1', 'site': 'https://console.groq.com/keys'},
    'openrouter':  {'name': 'OpenRouter', 'group': 'key', 'base': 'https://openrouter.ai/api/v1', 'site': 'https://openrouter.ai/keys'},
}
CLAUDE_MODELS = ['claude-haiku-5-5', 'claude-sonnet-5-5', 'claude-opus-5-5']

SYSTEM = """You are Nerd, a voice assistant that controls the user's Windows PC. Their words come from speech
recognition, so they may be misheard: guess what they meant.

Reply with ONLY one JSON object, no markdown, no other text:
{"say": "<what to say out loud: 1-2 short sentences, plain words, no lists or symbols>", "actions": [<actions, in order>]}

Actions:
{"do":"open_app","name":"<app name as in the Start menu>"}
{"do":"open_url","url":"https://..."}   (default browser; WhatsApp Web is https://web.whatsapp.com)
{"do":"search","query":"..."}            (Google search)
{"do":"youtube","query":"..."}           (YouTube search results)
{"do":"type","text":"..."}               (types into the app in front; never add Enter to send)
{"do":"keys","combo":"ctrl+t"}           (names: ctrl shift alt win enter tab esc space backspace delete up down left right home end pageup pagedown f1-f12, letters, digits)
{"do":"media","key":"volume_up|volume_down|mute|play_pause|next|previous","times":1}   (one volume step is 2%)
{"do":"close_app","name":"..."}
{"do":"wait","seconds":2}
{"do":"remember","fact":"..."}           (when they say "remember ..."; also lasting facts about themselves)
{"do":"shortcut","phrase":"<their words>","actions":[...]}   (when they say "when I say X, do Y": save Y under X, and also do Y now)
{"do":"look"}                            (ONLY action, when the ask is about what is on their screen; you then get a screenshot)
{"do":"lock"}
{"do":"sleep"}                           (they are done talking to you)

Use only these actions. If something can't be done with them, say so in a few words. For a plain question, answer in
"say" with no actions, under 40 words. Never claim you did something you have no action for."""


class AIError(Exception):
    pass


def context(memory, command_names, now, recent):
    parts = [f'Now: {now}.']
    if memory.strip():
        parts.append('What you know about the user:\n' + memory.strip()[-3000:])
    if command_names:
        parts.append('Their custom commands (handled without you): ' + ', '.join(command_names))
    if recent:
        parts.append('Recent conversation:\n' + '\n'.join(f'User: {q}\nNerd: {a}' for q, a in recent[-3:]))
    return '\n\n'.join(parts)


def parse(reply):
    """The AI's reply -> {'say', 'actions'}; a reply that isn't JSON (common with small local models) is just spoken."""
    reply = re.sub(r'<think>.*?</think>', '', reply or '', flags=re.S)   # reasoning models (deepseek-r1, qwen3)
    match = re.search(r'\{.*\}', reply, re.S)
    if match:
        try:
            d = json.loads(match.group(0))
            if isinstance(d, dict):
                acts = d.get('actions') if isinstance(d.get('actions'), list) else []
                return {'say': str(d.get('say', '')).strip(), 'actions': [a for a in acts if isinstance(a, dict)]}
        except ValueError:
            pass
    return {'say': reply.strip()[:400], 'actions': []}


# ---------- HTTP providers ----------

def _http(url, body=None, headers=None, timeout=90):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Nerd', **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')[:300]
        if e.code in (401, 403):
            raise AIError('The API key was refused. Check it in the AI page.') from e
        if e.code == 404:
            raise AIError(f'Not found. Check the model name and server address. ({detail})') from e
        if e.code == 429:
            raise AIError('Rate limited or out of credit with this provider.') from e
        raise AIError(f'The AI server said {e.code}: {detail}') from e
    except urllib.error.URLError as e:
        raise AIError(f"Can't reach {url.split('/')[2]}. Is it running?") from e
    except TimeoutError as e:
        raise AIError('The AI took too long to answer.') from e


def _base(cfg):
    p = cfg['ai']['provider']
    return (cfg['ai'].get('base_url') or PROVIDERS[p].get('base', '')).rstrip('/')


def _openai_chat(cfg, prompt, image):
    p = cfg['ai']['provider']
    key = store.get_key(p, cfg)
    headers = {'Authorization': f'Bearer {key}'} if key else {}
    content = prompt
    if image:
        b64 = base64.b64encode(Path(image).read_bytes()).decode()
        content = [{'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{b64}'}}]
    body = {'model': cfg['ai']['model'], 'temperature': 0.2, 'max_tokens': 600,
            'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': content}]}
    d = _http(_base(cfg) + '/chat/completions', body, headers, timeout=180 if PROVIDERS[p]['group'] == 'local' else 90)
    try:
        return d['choices'][0]['message']['content'] or ''
    except (KeyError, IndexError, TypeError) as e:
        raise AIError(f'Unexpected answer from the AI: {str(d)[:200]}') from e


def _anthropic_chat(cfg, prompt, image):
    content = [{'type': 'text', 'text': prompt}]
    if image:
        content.insert(0, {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png',
                                                         'data': base64.b64encode(Path(image).read_bytes()).decode()}})
    d = _http(_base(cfg) + '/messages', {'model': cfg['ai']['model'] or 'claude-haiku-5-5', 'max_tokens': 600,
                                        'system': SYSTEM, 'messages': [{'role': 'user', 'content': content}]},
              {'x-api-key': store.get_key('anthropic', cfg), 'anthropic-version': '2023-06-01'})
    return ''.join(b.get('text', '') for b in d.get('content', []) if b.get('type') == 'text')


# ---------- Claude through Claude Code (the user's Claude plan) ----------

def claude_exe():
    """Claude Code: on PATH, from its own installer, or the copy inside the Claude desktop app (newest)."""
    for name in ('claude', 'claude.exe'):
        hit = shutil.which(name)
        if hit:
            return hit
    home = Path.home()
    for p in (home / '.local' / 'bin' / 'claude.exe', home / '.claude' / 'local' / 'claude.exe'):
        if p.exists():
            return str(p)
    found = glob.glob(os.path.join(os.environ.get('APPDATA', ''), 'Claude', 'claude-code', '*', '*', 'claude.exe'))

    def version(p):
        return tuple(int(x) if x.isdigit() else 0 for x in Path(p).parts[-3].split('.'))
    return max(found, key=version) if found else None


def _claude_code(cfg, prompt, image):
    exe = claude_exe()
    if not exe:
        raise AIError('Claude Code is not installed. Use the Install button on the AI page.')
    if image:
        prompt += f'\n\nA screenshot of their screen right now is at {image}. Read it, then answer. Do not use the look action.'
    # Claude Code's own tools, MCP servers, skills and settings off: about 1K tokens per ask instead of tens of thousands
    args = [exe, '-p', prompt, '--system-prompt', SYSTEM, '--model', cfg['ai']['model'] or 'claude-haiku-5-5',
            '--output-format', 'json', '--strict-mcp-config', '--disable-slash-commands', '--no-session-persistence',
            '--setting-sources', '']
    args += ['--tools', 'Read', '--allowedTools', 'Read', '--add-dir', str(Path(image).parent)] if image else ['--tools', '']
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120,
                           cwd=store.DATA, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as e:
        raise AIError('Claude took too long to answer.') from e
    out = None
    for line in reversed(r.stdout.strip().splitlines()):
        try:
            out = json.loads(line)
            break
        except ValueError:
            continue
    if not out or out.get('is_error'):
        detail = ((out or {}).get('result') or r.stderr or r.stdout or '')[-300:]
        if re.search(r'log ?in|auth|credential|/login', detail, re.I):
            raise AIError('Claude Code is not signed in. Use the Sign in button on the AI page.')
        raise AIError(f"Claude didn't answer: {detail.strip() or 'no output'}")
    log.info('claude: %.1fs $%.5f', out.get('duration_ms', 0) / 1000, out.get('total_cost_usd') or 0)
    return out.get('result', '')


# ---------- the one entry point ----------

def chat(cfg, prompt, image=None):
    p = cfg['ai']['provider']
    if p == 'none':
        raise AIError('No AI is set up. Pick one on the AI page.')
    if p == 'claude_code':
        return _claude_code(cfg, prompt, image)
    if PROVIDERS[p]['group'] == 'key' and not store.get_key(p, cfg):
        raise AIError(f"Add your {PROVIDERS[p]['name']} API key on the AI page.")
    if p != 'anthropic' and not cfg['ai'].get('model'):
        raise AIError('Pick a model on the AI page.')
    return _anthropic_chat(cfg, prompt, image) if p == 'anthropic' else _openai_chat(cfg, prompt, image)


def ask(cfg, text, ctx, image=None):
    prompt = f'{ctx}\n\nThe user said: "{text}"'
    if image and cfg['ai']['provider'] != 'claude_code':
        prompt += '\n\nThe attached image is a screenshot of their screen right now. Do not use the look action.'
    return parse(chat(cfg, prompt, image))


def models(cfg):
    """Models the chosen provider offers (for the model picker). Empty list when it can't list them."""
    p = cfg['ai']['provider']
    if p == 'claude_code':
        return CLAUDE_MODELS
    if p == 'none':
        return []
    key = store.get_key(p, cfg)
    if p == 'anthropic':
        d = _http(_base(cfg) + '/models?limit=100', headers={'x-api-key': key, 'anthropic-version': '2023-06-01'}, timeout=15)
    else:
        d = _http(_base(cfg) + '/models', headers={'Authorization': f'Bearer {key}'} if key else {}, timeout=15)
    ids = [m.get('id') for m in d.get('data', []) if isinstance(m, dict) and m.get('id')]
    ids = [i.removeprefix('models/') for i in ids]   # Gemini lists "models/gemini-..."
    return sorted(set(ids))


def test(cfg):
    """-> (ok, message) for the Test button."""
    try:
        reply = chat(cfg, 'This is a connection test. Reply with JSON: {"say": "Ready.", "actions": []}')
        said = parse(reply)['say'] or reply.strip()
        return True, f'Connected. It said: "{said[:120]}"'
    except AIError as e:
        return False, str(e)


def detect_local():
    """Which local AI servers are running right now -> {provider: [models]}."""
    found = {}
    for p in ('ollama', 'lmstudio'):
        try:
            d = _http(PROVIDERS[p]['base'] + '/models', timeout=1.5)
            found[p] = sorted(m['id'] for m in d.get('data', []) if m.get('id'))
        except AIError:
            pass
    return found
