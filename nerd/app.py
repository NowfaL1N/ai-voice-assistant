"""The Nerd app: the window (ui/index.html in WebView2), the tray icon, and the bridge between the window and the
engine. Closing the window keeps Nerd listening in the tray; Quit in the tray menu stops it."""
import ctypes
import json
import logging
import os
import subprocess
import sys
import threading
import time
import winreg

from . import __version__, actions, ai, engine, hotkey, speech, store

logging.basicConfig(filename=store.LOG, level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s', encoding='utf-8')
log = logging.getLogger('nerd')
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
MUTEX, SHOW_EVENT = 'Local\\NerdVoiceAssistantApp', 'Local\\NerdShowWindow'
kernel32 = ctypes.windll.kernel32


def launch_command():
    if store.FROZEN:
        return f'"{sys.executable}" --background'
    pythonw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    return f'"{pythonw}" "{store.APP_DIR / "main.py"}" --background'


def starts_at_login():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, 'Nerd')[0])
    except OSError:
        return False


def set_starts_at_login(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, 'Nerd', 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, 'Nerd')
            except OSError:
                pass


class Api:
    """Everything the window can call (window.pywebview.api.<name>). Returns plain JSON-able values."""

    def __init__(self, nerd, app):
        self._nerd, self._app = nerd, app

    # status and requests
    def status(self):
        return self._nerd.status()

    def run_text(self, text):
        return self._nerd.handle(text) if str(text).strip() else ''

    def pause(self):
        self._nerd.pause()

    def resume(self):
        self._nerd.start()

    # settings
    def settings(self):
        cfg = store.load()
        cfg['has_key'] = {p: bool(cfg['keys'].get(p)) for p in ai.PROVIDERS}
        cfg.pop('keys')
        try:
            mics = speech.microphones()
        except Exception:
            mics = []
        return {'cfg': cfg, 'providers': ai.PROVIDERS, 'voices': self._nerd.voices(), 'mics': mics,
                'models': speech.status(), 'login': starts_at_login(), 'version': __version__,
                'data_dir': str(store.DATA), 'claude_found': bool(ai.claude_exe()),
                'hotkeys': list(hotkey.CHOICES), 'hotkey_error': self._app.hotkey_error if self._app else ''}

    def set_hotkey(self, name):
        if name not in hotkey.CHOICES:
            return 'Pick one of the listed shortcuts.'
        store.update(hotkey=name)
        self._app.hotkey_error = self._app.hotkey.set(name)
        return self._app.hotkey_error

    def overlay_status(self):
        s = self._nerd.status()
        s.pop('activity')
        s['visible'] = self._app.overlay.visible
        s['problem'] = time.time() < self._nerd.flash_until and s['state'] not in engine.AWAKE
        return s

    def save(self, changes):
        before = store.load()
        allowed = {k: v for k, v in changes.items() if k in store.DEFAULTS and k not in ('keys', 'ai')}
        cfg = store.update(**allowed)
        if any(before.get(k) != cfg.get(k) for k in ('speech_model', 'sharp_model', 'mic', 'wake', 'wake_word')) and self._nerd.state != 'paused':
            self._nerd.start()
        if before['voice'] != cfg['voice'] or before['voice_rate'] != cfg['voice_rate']:
            self._nerd.set_voice(cfg['voice'], cfg['voice_rate'])
        return True

    def set_login(self, on):
        set_starts_at_login(bool(on))
        return starts_at_login()

    def preview_voice(self, voice, rate):
        self._nerd.set_voice(voice, rate)
        self._nerd.say("Hi, I'm Nerd. Say nerd wake up when you need me.", wait=False)

    # speech models
    def models(self):
        return speech.status()

    def download_model(self, model_id):
        def done(mid):
            cfg = store.load()
            if speech.CATALOG[mid]['kind'] == 'sharp':
                if cfg['sharp_model'] in ('auto', 'off') or cfg['sharp_model'] not in speech.installed('sharp'):
                    store.update(sharp_model=mid)   # just downloaded: they want it on
            elif not cfg['speech_model'] or self._nerd.state == 'nomodel':
                store.update(speech_model=mid)
            if self._nerd.state != 'paused':
                self._nerd.start()
        speech.download(model_id, done)

    def remove_model(self, model_id):
        speech.remove(model_id)
        cfg = store.load()
        if cfg['speech_model'] == model_id:
            store.update(speech_model=next(iter(speech.installed()), ''))
        if cfg['sharp_model'] == model_id:
            store.update(sharp_model='auto')
        if model_id in (cfg['speech_model'], cfg['sharp_model']) and self._nerd.state != 'paused':
            self._nerd.start()
        return speech.status()

    def mic_level(self):
        return self._nerd.ears.level if self._nerd.ears else 0

    # AI
    def set_ai(self, provider, model='', base_url='', key=None):
        if provider not in ai.PROVIDERS:
            return False
        cfg = store.load()
        cfg['ai'] = {'provider': provider, 'model': model or '', 'base_url': base_url or ''}
        store.save(cfg)
        if key is not None:
            store.set_key(provider, key.strip())
        return True

    def ai_models(self):
        try:
            return {'ok': True, 'models': ai.models(store.load())}
        except ai.AIError as e:
            return {'ok': False, 'error': str(e)}

    def ai_test(self):
        ok, msg = ai.test(store.load())
        return {'ok': ok, 'message': msg}

    def ai_detect(self):
        return ai.detect_local()

    def claude_install(self):
        # Anthropic's official installer, in a window the user can watch
        subprocess.Popen(['powershell', '-NoExit', '-Command',
                          "Write-Host 'Installing Claude Code...'; irm https://claude.ai/install.ps1 | iex; "
                          "Write-Host ''; Write-Host 'Done. Close this window and click Sign in in Nerd.'"],
                         creationflags=subprocess.CREATE_NEW_CONSOLE)

    def claude_signin(self):
        exe = ai.claude_exe()
        if not exe:
            return False
        subprocess.Popen(['cmd', '/k', f'echo Sign in to Claude in the browser that opens, then close this window. && "{exe}" auth login'],
                         creationflags=subprocess.CREATE_NEW_CONSOLE, cwd=str(store.DATA))
        return True

    def open_link(self, url):
        if str(url).startswith('https://'):
            os.startfile(url)

    # commands and memory
    def commands(self):
        cmds = store.commands()
        return {'commands': [{'phrase': p, 'actions': a, 'steps': [actions.describe(x) for x in a]} for p, a in sorted(cmds.items())],
                'types': {k: {'label': v[0], 'field': v[1], 'hint': v[2]} for k, v in actions.TYPES.items()},
                'built_in': engine.BUILT_IN}

    def save_command(self, phrase, acts, old_phrase=None):
        if not store.phrase_key(phrase):
            return {'ok': False, 'error': 'Give the command a phrase to say.'}
        clean = []
        for a in acts:
            t = actions.TYPES.get(a.get('do'))
            if t and str(a.get(t[1], '')).strip():
                clean.append({'do': a['do'], t[1]: str(a[t[1]]).strip()})
        if not clean:
            return {'ok': False, 'error': 'Add at least one step.'}
        store.set_command(phrase, clean, old_phrase)
        return {'ok': True}

    def delete_command(self, phrase):
        store.delete_command(phrase)

    def try_command(self, phrase):
        threading.Thread(target=self._nerd.handle, args=(phrase,), daemon=True).start()

    def export_commands(self):
        import webview
        path = self._app.window.create_file_dialog(webview.SAVE_DIALOG, save_filename='nerd-commands.json',
                                                   file_types=('JSON files (*.json)',))
        if path:
            path = path if isinstance(path, str) else path[0]
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(store.commands(), f, indent=1)
            return path
        return ''

    def import_commands(self):
        import webview
        paths = self._app.window.create_file_dialog(webview.OPEN_DIALOG, file_types=('JSON files (*.json)',))
        if not paths:
            return {'ok': False, 'error': ''}
        try:
            with open(paths[0], encoding='utf-8') as f:
                incoming = json.load(f)
            cmds = store.commands()
            added = 0
            for phrase, acts in (incoming.items() if isinstance(incoming, dict) else []):
                good = [a for a in acts if isinstance(a, dict) and a.get('do') in actions.TYPES] if isinstance(acts, list) else []
                if store.phrase_key(phrase) and good:
                    cmds[store.phrase_key(phrase)] = good
                    added += 1
            store.save_commands(cmds)
            return {'ok': True, 'added': added}
        except (OSError, ValueError) as e:
            return {'ok': False, 'error': f"That file isn't a Nerd commands file: {e}"}

    def memory(self):
        return store.memory()

    def save_memory(self, text):
        store.set_memory(text)

    def open_data_folder(self):
        os.startfile(store.DATA)

    def finish_setup(self):
        store.update(setup_done=True)

    def quit(self):
        self._app.quit()


from ctypes import wintypes

user32 = ctypes.WinDLL('user32')   # its own handle, so these argtypes don't leak into other modules
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
# HWND_TOPMOST is (HWND)-1: without these types, 64-bit Windows gets a garbage handle and the call silently fails
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
HWND_TOPMOST = wintypes.HWND(-1)
OVERLAY_TITLE = 'Nerd listening'


class _RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long), ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class Overlay:
    """The mini window in the top-right corner. It never takes keyboard focus (so "type ..." goes to your app),
    and stays out of the taskbar and Alt+Tab. Shown and placed with Win32 calls, in real screen pixels."""
    WIDTH, HEIGHT = 372, 120   # includes a margin for the card's shadow

    def __init__(self, webview, api):
        self.visible = False   # the card fades in or out when this changes; the window follows
        self.window = webview.create_window(OVERLAY_TITLE, url=str(store.UI_DIR / 'overlay.html'), js_api=api,
                                            width=self.WIDTH, height=self.HEIGHT, frameless=True, on_top=True,
                                            resizable=False, hidden=True, focus=False, transparent=True,
                                            easy_drag=False, shadow=False)
        self._hwnd = None

    def hwnd(self):
        if not self._hwnd:
            self._hwnd = user32.FindWindowW(None, OVERLAY_TITLE)
            if self._hwnd:
                ex = user32.GetWindowLongW(self._hwnd, -20)
                ex = (ex | 0x80 | 0x08000000 | 0x8) & ~0x40000   # tool window, no-activate, topmost; not an app window
                user32.SetWindowLongW(self._hwnd, -20, ex)
        return self._hwnd

    def show(self):
        h = self.hwnd()
        if not h:
            return
        area, box = _RECT(), _RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)   # the work area: the screen minus the taskbar
        user32.GetWindowRect(h, ctypes.byref(box))
        x, y = area.right - (box.right - box.left) - 6, area.top + 6
        if not user32.SetWindowPos(h, HWND_TOPMOST, x, y, 0, 0, 0x1 | 0x10 | 0x40):   # keep size; don't activate; show
            log.warning('overlay: SetWindowPos failed (%s)', ctypes.GetLastError())
        self.visible = True

    def hide(self, fade=True):
        self.visible = False
        if fade:
            time.sleep(0.2)   # let the card fade out
        if not self.visible and self.hwnd():
            user32.ShowWindow(self.hwnd(), 0)

    def keep_hidden(self):
        """pywebview re-shows see-through windows after they load: a clear window would still catch clicks."""
        h = self.hwnd()
        if h and not self.visible and user32.IsWindowVisible(h):
            user32.ShowWindow(h, 0)


class App:
    def __init__(self, background):
        import webview
        self.webview = webview
        self.quitting = False
        self.nerd = engine.Engine()
        self.api = Api(self.nerd, self)
        first_run = not store.load()['setup_done']
        self.window = webview.create_window('Nerd', url=str(store.UI_DIR / 'index.html'), js_api=self.api,
                                            width=900, height=700, min_size=(560, 520), hidden=background and not first_run,
                                            background_color='#F6F7FB')
        self.window.events.closing += self._closing
        self.overlay = Overlay(webview, self.api)
        self.nerd.ui_confirm = lambda q: bool(self.window.evaluate_js(f'window.confirm({json.dumps(q)})'))
        self.hotkey = hotkey.Hotkey(self.nerd.activate)
        self.hotkey_error = ''
        self.tray = None

    def _overlay_loop(self):
        """Shows the mini window while Nerd is awake (or can't listen), and hides it a few seconds after."""
        shown, idle_since = False, None
        while not self.quitting:
            try:
                active = self.nerd.state in engine.AWAKE or time.time() < self.nerd.flash_until
                if active:
                    idle_since = None
                    if not shown:
                        self.overlay.show()
                        shown = True
                elif shown:
                    idle_since = idle_since or time.time()
                    if time.time() - idle_since > 3:
                        self.overlay.hide()
                        shown = False
                else:
                    self.overlay.keep_hidden()
            except Exception:
                log.exception('overlay')
            time.sleep(0.1)

    def _closing(self):
        if self.quitting:
            return True
        self.window.hide()   # keep listening in the tray
        return False

    def show(self):
        self.window.show()
        self.window.restore()

    def quit(self):
        self.quitting = True
        self.hotkey.stop()
        self.nerd.stop()
        if self.tray:
            self.tray.stop()
        self.window.destroy()

    def _tray(self):
        import pystray
        from PIL import Image
        icon = Image.open(store.BUNDLE / 'assets' / 'nerd.ico')
        paused = lambda item: self.nerd.state == 'paused'
        toggle = lambda: self.nerd.start() if self.nerd.state == 'paused' else self.nerd.pause()
        self.tray = pystray.Icon('Nerd', icon, 'Nerd', menu=pystray.Menu(
            pystray.MenuItem('Open Nerd', lambda: self.show(), default=True),
            pystray.MenuItem(lambda item: f'Talk now ({store.load()["hotkey"]})', lambda: self.nerd.activate()),
            pystray.MenuItem('Pause listening', lambda: toggle(), checked=paused),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem('Quit Nerd', lambda: self.quit())))
        self.tray.run_detached()

    def _wait_for_show(self):
        """A second launch (Start menu, desktop icon) signals this event instead of starting another Nerd."""
        handle = kernel32.CreateEventW(None, False, False, SHOW_EVENT)
        while not self.quitting:
            if kernel32.WaitForSingleObject(handle, 500) == 0:
                self.show()

    def run(self):
        self._tray()
        threading.Thread(target=self._wait_for_show, daemon=True).start()
        threading.Thread(target=self._overlay_loop, daemon=True, name='overlay').start()
        self.hotkey_error = self.hotkey.set(store.load()['hotkey'])
        if self.hotkey_error:
            log.warning(self.hotkey_error)
        self.nerd.start()
        self.webview.start(private_mode=False, storage_path=str(store.DATA / 'webview'))


def selftest():
    """Nerd.exe --selftest: checks every part loads (for builds), writes the result to selftest.json in the data folder."""
    results = {}

    def check(name, fn):
        try:
            results[name] = fn() or 'ok'
        except Exception as e:
            results[name] = f'FAILED: {e!r}'
    check('vosk', lambda: __import__('vosk').KaldiRecognizer(__import__('vosk').Model(str(store.MODELS / speech.installed()[0])), 16000)
          and f'model {speech.installed()[0]}' if speech.installed() else 'ok (no model installed)')

    def sharp():
        import numpy as np
        have = speech.installed('sharp')
        check('voice detector', lambda: speech.voice_detector() is not None or 'FAILED: Silero VAD did not load')
        if not have:
            return 'ok (no sharp model installed)'
        m = speech.Sharp(have[0])
        m.transcribe((np.random.default_rng(0).normal(0, 300, 16000)).astype(np.int16).tobytes())
        return f'model {have[0]}' if m._rec else 'FAILED: did not load'
    check('sharp', sharp)
    check('voice', lambda: ', '.join(speech.Mouth().voices()))
    check('mics', lambda: f'{len(speech.microphones())} found')
    check('webview', lambda: __import__('webview') and __import__('clr') and 'ok')
    check('tray', lambda: __import__('pystray._win32') and 'ok')
    check('icon', lambda: (store.BUNDLE / 'assets' / 'nerd.ico').exists() or 'missing')
    check('ui', lambda: (store.UI_DIR / 'index.html').exists() and not (store.UI_DIR / 'dev-preview.js').exists() or 'bad')
    check('screenshot', lambda: __import__('PIL.ImageGrab') and 'ok')
    (store.DATA / 'selftest.json').write_text(json.dumps(results, indent=1), encoding='utf-8')


def main():
    if '--selftest' in sys.argv:
        return selftest()
    kernel32.CreateMutexW(None, False, MUTEX)
    if kernel32.GetLastError() == 183:   # already running: bring its window forward instead
        handle = kernel32.OpenEventW(0x0002, False, SHOW_EVENT)   # EVENT_MODIFY_STATE
        if handle:
            kernel32.SetEvent(handle)
        return
    log.info('Nerd %s starting (%s)', __version__, 'frozen' if store.FROZEN else 'source')
    App(background='--background' in sys.argv).run()
