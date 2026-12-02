"""A system-wide keyboard shortcut (works in any app), using Windows' RegisterHotKey."""
import ctypes
import threading
from ctypes import wintypes

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012

# The shortcuts offered in Settings: name -> (modifiers, virtual key)
CHOICES = {
    'Ctrl+Alt+N': (MOD_CONTROL | MOD_ALT, ord('N')),
    'Ctrl+Alt+Space': (MOD_CONTROL | MOD_ALT, 0x20),
    'Ctrl+Shift+Space': (MOD_CONTROL | MOD_SHIFT, 0x20),
    'Ctrl+Alt+J': (MOD_CONTROL | MOD_ALT, ord('J')),
    'Win+Alt+N': (MOD_WIN | MOD_ALT, ord('N')),
}
DEFAULT = 'Ctrl+Alt+N'


class Hotkey:
    """Calls on_press each time the shortcut is pressed. set(name) swaps it; -> '' or a problem to show."""

    def __init__(self, on_press):
        self.on_press = on_press
        self._thread_id = None
        self._thread = None
        self.name = ''

    def set(self, name):
        self.stop()
        if name not in CHOICES:
            name = DEFAULT
        result = {}
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(name, result, ready), daemon=True, name='hotkey')
        self._thread.start()
        ready.wait(3)
        self.name = name if result.get('ok') else ''
        return '' if result.get('ok') else f'{name} is already used by another app. Pick another shortcut in Settings.'

    def _loop(self, name, result, ready):
        mods, vk = CHOICES[name]
        self._thread_id = kernel32.GetCurrentThreadId()
        result['ok'] = bool(user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk))   # must be registered on the thread that reads its messages
        ready.set()
        if not result['ok']:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                try:
                    self.on_press()
                except Exception:
                    pass
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self._thread and self._thread.is_alive() and self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(2)
        self._thread = None
