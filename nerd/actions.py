"""Nerd's hands: the only things Nerd can do on the PC.

No AI ever gets a shell. Every request, whether from the AI, a custom command or an instant command, becomes a
list of these actions, so nothing can delete files, install software or change system settings.
"""
import ctypes
import difflib
import json
import os
import re
import subprocess
import time
import urllib.parse
from ctypes import wintypes
from datetime import datetime

from . import store

NO_WINDOW = 0x08000000
APPS = store.DATA / 'apps.json'

# What the Commands page offers when building a custom command: action -> (label, field, placeholder)
TYPES = {
    'open_app': ('Open an app', 'name', 'Spotify'),
    'open_url': ('Open a website', 'url', 'web.whatsapp.com'),
    'search': ('Search Google for', 'query', 'weather today'),
    'youtube': ('Search YouTube for', 'query', 'lofi beats'),
    'type': ('Type text', 'text', 'Hello!'),
    'keys': ('Press keys', 'combo', 'ctrl+t'),
    'media': ('Media key', 'key', 'play_pause'),
    'close_app': ('Close an app', 'name', 'Slack'),
    'wait': ('Wait (seconds)', 'seconds', '2'),
    'say': ('Say something', 'text', 'Focus mode is on.'),
}

SITES = {
    'youtube': 'https://www.youtube.com', 'gmail': 'https://mail.google.com', 'google': 'https://www.google.com',
    'whatsapp web': 'https://web.whatsapp.com', 'github': 'https://github.com', 'chat gpt': 'https://chatgpt.com',
    'chatgpt': 'https://chatgpt.com', 'instagram': 'https://www.instagram.com', 'facebook': 'https://www.facebook.com',
    'twitter': 'https://x.com', 'linkedin': 'https://www.linkedin.com', 'netflix': 'https://www.netflix.com',
    'amazon': 'https://www.amazon.com', 'google drive': 'https://drive.google.com', 'drive': 'https://drive.google.com',
    'google docs': 'https://docs.google.com', 'maps': 'https://maps.google.com', 'google maps': 'https://maps.google.com',
    'reddit': 'https://www.reddit.com', 'wikipedia': 'https://www.wikipedia.org', 'claude website': 'https://claude.ai',
}


def _ps(command, timeout=30):
    return subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command], capture_output=True,
                          text=True, encoding='utf-8', errors='replace', timeout=timeout, creationflags=NO_WINDOW).stdout


# ---------- apps ----------

def apps(refresh=False):
    """Start-menu apps -> {name: AppID}, cached for a day (listing them takes about a second)."""
    if not refresh and APPS.exists() and time.time() - APPS.stat().st_mtime < 86400:
        try:
            return json.loads(APPS.read_text(encoding='utf-8'))
        except ValueError:
            pass
    out = _ps('[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress')
    try:
        items = json.loads(out) if out.strip() else []
    except ValueError:
        items = []
    if isinstance(items, dict):
        items = [items]
    found = {i['Name']: i['AppID'] for i in items if i.get('Name') and i.get('AppID')}
    if found:
        APPS.write_text(json.dumps(found, indent=1), encoding='utf-8')
    return found


def find_app(name):
    """Spoken app name -> (Start-menu name, AppID), or None. Exact, then 'power point' -> 'PowerPoint',
    then 'spotify' -> 'Spotify Music', then close spellings."""
    name = re.sub(r'\s+', ' ', str(name).lower().strip(' .'))
    if not name:
        return None
    for refresh in (False, True):
        listed = apps(refresh)
        low = {k.lower(): k for k in listed}
        squashed = {k.replace(' ', ''): v for k, v in low.items()}
        hit = low.get(name) or squashed.get(name.replace(' ', ''))
        if not hit:
            starts = sorted((k for k in low if k.startswith(name + ' ')), key=len)
            hit = low[starts[0]] if starts else None
        if not hit:
            close = difflib.get_close_matches(name, list(low), n=1, cutoff=0.82)
            hit = low[close[0]] if close else None
        if hit:
            return hit, listed[hit]
    return None


def open_app(name):
    found = find_app(name)
    if not found:
        return f"I couldn't find an app called {name}."
    subprocess.Popen(['explorer.exe', f'shell:AppsFolder\\{found[1]}'], creationflags=NO_WINDOW)


def open_url(url):
    url = str(url).strip()
    if not re.match(r'^https?://', url):
        url = 'https://' + url
    if not re.match(r'^https?://[\w.-]+(:\d+)?(/\S*)?$', url):
        return "That address doesn't look right."
    os.startfile(url)   # the default browser


def search(query):
    return open_url('https://www.google.com/search?q=' + urllib.parse.quote_plus(str(query)))


def youtube(query):
    return open_url('https://www.youtube.com/results?search_query=' + urllib.parse.quote_plus(str(query)))


def close_app(name):
    """Asks the app's windows to close, like clicking X: an app with unsaved work still asks to save."""
    safe = re.sub(r"[^\w .-]", '', str(name)).strip()
    if not safe:
        return 'Close which app?'
    out = _ps(f"$n='*{safe}*'; Get-Process | Where-Object {{ $_.MainWindowHandle -ne 0 -and $_.ProcessName -ne 'Nerd' -and "
              f"($_.ProcessName -like $n -or $_.MainWindowTitle -like $n) }} | ForEach-Object {{ [void]$_.CloseMainWindow(); $_.ProcessName }}")
    return None if out.strip() else f"{name} isn't open."


# ---------- keyboard ----------

user32 = ctypes.WinDLL('user32', use_last_error=True)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD), ('dwFlags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):   # only here so the union has its real size; SendInput checks it
    _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('mouseData', wintypes.DWORD),
                ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


class _UNION(ctypes.Union):
    _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [('type', wintypes.DWORD), ('u', _UNION)]


KEYUP, UNICODE, EXTENDED = 0x2, 0x4, 0x1
VK = {'ctrl': 0x11, 'control': 0x11, 'shift': 0x10, 'alt': 0x12, 'win': 0x5B, 'windows': 0x5B, 'enter': 0x0D,
      'return': 0x0D, 'tab': 0x09, 'esc': 0x1B, 'escape': 0x1B, 'space': 0x20, 'backspace': 0x08, 'delete': 0x2E,
      'del': 0x2E, 'up': 0x26, 'down': 0x28, 'left': 0x25, 'right': 0x27, 'home': 0x24, 'end': 0x23,
      'pageup': 0x21, 'pagedown': 0x22, 'volume_up': 0xAF, 'volume_down': 0xAE, 'mute': 0xAD, 'next': 0xB0,
      'previous': 0xB1, 'stop': 0xB2, 'play_pause': 0xB3}
VK.update({f'f{i}': 0x6F + i for i in range(1, 13)})
EXTENDED_VK = set(range(0x21, 0x29)) | {0x2D, 0x2E, 0x5B} | set(range(0xAD, 0xB4))
MEDIA = ('volume_up', 'volume_down', 'mute', 'play_pause', 'next', 'previous', 'stop')


def _key(vk=0, scan=0, flags=0):
    if vk in EXTENDED_VK:
        flags |= EXTENDED
    return INPUT(type=1, u=_UNION(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


def _send(*events):
    user32.SendInput(len(events), (INPUT * len(events))(*events), ctypes.sizeof(INPUT))


def _vk(name):
    name = name.strip().lower()
    if name in VK:
        return VK[name]
    return ord(name.upper()) if len(name) == 1 and name.isalnum() else None


def keys(combo, times=1):
    """'ctrl+t', 'alt+tab', 'volume_up' -> pressed together, then released in reverse."""
    vks = [_vk(p) for p in re.split(r'\s*\+\s*', str(combo)) if p.strip()]
    if not vks or None in vks:
        return f"I don't know the key {combo}."
    try:
        times = max(1, min(int(times or 1), 50))
    except (TypeError, ValueError):
        times = 1
    for _ in range(times):
        _send(*[_key(v) for v in vks], *[_key(v, flags=KEYUP) for v in reversed(vks)])
        time.sleep(0.03)


def type_text(text):
    """Types into whatever app is in front, character by character (any language, any symbol)."""
    for ch in str(text).replace('\r', '').replace('\n', ' '):
        raw = ch.encode('utf-16-le')
        for i in range(0, len(raw), 2):
            code = int.from_bytes(raw[i:i + 2], 'little')
            _send(_key(scan=code, flags=UNICODE), _key(scan=code, flags=UNICODE | KEYUP))
        time.sleep(0.004)


def media(key, times=1):
    return keys(key, times) if key in MEDIA else f"I don't know the media key {key}."


def wait(seconds):
    try:
        time.sleep(max(0.0, min(float(seconds), 30)))
    except (TypeError, ValueError):
        pass


def screenshot(path):
    from PIL import ImageGrab
    shot = ImageGrab.grab(all_screens=True)
    shot.thumbnail((1600, 1600))
    shot.save(path)
    return str(path)


def now():
    return datetime.now().strftime('%A %d %B %Y, %I:%M %p')


def save_command(a):
    acts = [x for x in a.get('actions', []) if isinstance(x, dict) and x.get('do') in TYPES]
    if not store.phrase_key(a.get('phrase', '')) or not acts:
        return "I couldn't work out that command."
    store.set_command(a['phrase'], acts)


# Each action -> the function that does it. 'say', 'look' and 'sleep' are handled by the engine.
RUNNERS = {
    'open_app': lambda a: open_app(a.get('name', '')),
    'open_url': lambda a: open_url(a.get('url', '')),
    'search': lambda a: search(a.get('query', '')),
    'youtube': lambda a: youtube(a.get('query', '')),
    'type': lambda a: type_text(a.get('text', '')),
    'keys': lambda a: keys(a.get('combo', ''), a.get('times', 1)),
    'media': lambda a: media(a.get('key', ''), a.get('times', 1)),
    'close_app': lambda a: close_app(a.get('name', '')),
    'wait': lambda a: wait(a.get('seconds', 1)),
    'remember': lambda a: store.remember(a.get('fact', '')),
    'lock': lambda a: user32.LockWorkStation() and None,
    'shortcut': save_command,
}


def risky(action):
    """Keys that could send a message or lose work: Nerd asks first."""
    if action.get('do') == 'keys':
        return bool(re.search(r'\b(enter|return|delete|del|backspace)\b|alt\s*\+\s*f4', str(action.get('combo', '')).lower()))
    return False


def describe(action):
    """An action as words, for the activity list."""
    do = action.get('do')
    if do in TYPES:
        label, field, _ = TYPES[do]
        return f'{label}: {action.get(field, "")}'
    return do or '?'
