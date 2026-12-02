"""Where Nerd keeps things: settings, API keys (encrypted for this Windows user), custom commands and memory.

%APPDATA%\\Nerd        settings, commands, memory, log (small, roams with the user)
%LOCALAPPDATA%\\Nerd   speech models (large, stays on this PC)
"""
import base64
import ctypes
import json
import os
import sys
import threading
from ctypes import wintypes
from pathlib import Path

FROZEN = getattr(sys, 'frozen', False)
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
BUNDLE = Path(getattr(sys, '_MEIPASS', APP_DIR))
UI_DIR = BUNDLE / 'ui'
DATA = Path(os.environ.get('NERD_DATA') or Path(os.environ['APPDATA']) / 'Nerd')
MODELS = Path(os.environ.get('NERD_MODELS') or Path(os.environ['LOCALAPPDATA']) / 'Nerd' / 'models')
CONFIG = DATA / 'config.json'
COMMANDS = DATA / 'commands.json'
MEMORY = DATA / 'memory.md'
LOG = DATA / 'nerd.log'
DATA.mkdir(parents=True, exist_ok=True)
MODELS.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    'setup_done': False,
    'hotkey': 'Ctrl+Alt+N',    # press anywhere: the mini window opens and Nerd listens
    'wake_word': True,         # also listen for the wake phrase (keeps the mic open while asleep)
    'wake': 'nerd wake up',
    'awake_seconds': 8,        # after an answer, keep listening this long for a follow-up
    'speech_model': '',        # Vosk model (wake phrase, live words): folder name under MODELS
    'whisper_model': 'auto',   # Whisper model that re-reads each request: a folder name, 'auto' (first installed) or 'off'
    'mic': None,               # sounddevice input index; None = Windows default
    'voice': '',               # SAPI voice name; '' = Windows default
    'voice_rate': 1,
    'say_yes': True,
    'speak_typed': True,       # speak replies to typed requests too
    'confirm_keys': True,      # ask before Enter / Delete / Backspace / Alt+F4
    'ai': {'provider': 'none', 'model': '', 'base_url': ''},
    'keys': {},                # provider -> DPAPI-encrypted API key
}
_lock = threading.Lock()


def _write(path, text):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)   # a crash mid-write can't leave a half-written file


def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        saved = json.loads(CONFIG.read_text(encoding='utf-8'))
        if isinstance(saved, dict):
            ai = {**cfg['ai'], **(saved.get('ai') or {})}
            cfg.update(saved)
            cfg['ai'] = ai
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg):
    with _lock:
        _write(CONFIG, json.dumps(cfg, indent=1))


def update(**changes):
    cfg = load()
    cfg.update(changes)
    save(cfg)
    return cfg


# ---------- API keys: encrypted with Windows DPAPI, readable only by this Windows user on this PC ----------

class _BLOB(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _BLOB()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):   # 0x1: no UI
        raise OSError('DPAPI failed')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def set_key(provider, key):
    cfg = load()
    if key:
        cfg['keys'][provider] = base64.b64encode(_dpapi(key.encode('utf-8'), True)).decode()
    else:
        cfg['keys'].pop(provider, None)
    save(cfg)


def get_key(provider, cfg=None):
    blob = (cfg or load())['keys'].get(provider)
    if not blob:
        return ''
    try:
        return _dpapi(base64.b64decode(blob), False).decode('utf-8')
    except (OSError, ValueError):
        return ''


# ---------- custom commands: "phrase" -> list of actions ----------

def commands():
    try:
        saved = json.loads(COMMANDS.read_text(encoding='utf-8'))
        return {k: v for k, v in saved.items() if isinstance(v, list)} if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def phrase_key(phrase):
    return ' '.join(str(phrase).lower().replace(',', ' ').split()).strip(' .!?')


def save_commands(cmds):
    with _lock:
        _write(COMMANDS, json.dumps(cmds, indent=1))


def set_command(phrase, actions, old_phrase=None):
    cmds = commands()
    if old_phrase is not None:
        cmds.pop(phrase_key(old_phrase), None)
    cmds[phrase_key(phrase)] = actions
    save_commands(cmds)


def delete_command(phrase):
    cmds = commands()
    cmds.pop(phrase_key(phrase), None)
    save_commands(cmds)


# ---------- memory: facts Nerd tells the AI on every ask ----------

def memory():
    try:
        return MEMORY.read_text(encoding='utf-8')
    except OSError:
        return ''


def set_memory(text):
    with _lock:
        _write(MEMORY, text.strip() + '\n' if text.strip() else '')


def remember(fact):
    fact = ' '.join(str(fact).split())
    if fact:
        with _lock, open(MEMORY, 'a', encoding='utf-8') as f:
            f.write(f'- {fact}\n')
