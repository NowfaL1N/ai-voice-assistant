"""Nerd's ears and voice.

Ears: Vosk speech recognition, fully offline. Your voice never leaves the PC. Models are downloaded on demand.
Voice: Windows' own speech (SAPI): every voice installed in Windows' settings works.
"""
import json
import queue
import shutil
import threading
import time
import urllib.request
import zipfile

from . import store

# id -> (name, size in MB, note). Downloaded from alphacephei.com, the Vosk project.
CATALOG = {
    'vosk-model-en-us-0.22-lgraph': ('English, standard', 128, 'Recommended. Good accuracy, about 300 MB of memory.'),
    'vosk-model-small-en-us-0.15': ('English, small', 40, 'For older PCs. Faster, but mishears more.'),
    'vosk-model-small-en-in-0.4': ('English (India), small', 36, 'Tuned for Indian English accents.'),
}
URL = 'https://alphacephei.com/vosk/models/{}.zip'
RATE = 16000
INTERRUPTED = '\x00interrupted'

_downloads = {}   # id -> {'done': bytes, 'total': bytes, 'state': 'downloading'|'unpacking'|'done'|'error', 'error': str}


def installed():
    return sorted(p.name for p in store.MODELS.iterdir()
                  if p.is_dir() and not p.name.startswith('.') and ((p / 'am').exists() or (p / 'conf').exists()))


def status():
    have = set(installed())
    return [{'id': i, 'name': n, 'mb': mb, 'note': note, 'installed': i in have, 'download': _downloads.get(i)}
            for i, (n, mb, note) in CATALOG.items()]


def download(model_id, on_done=None):
    """Starts downloading a model in the background. Progress is in status()."""
    if model_id not in CATALOG or (_downloads.get(model_id) or {}).get('state') in ('downloading', 'unpacking'):
        return
    _downloads[model_id] = {'done': 0, 'total': CATALOG[model_id][1] * 1_000_000, 'state': 'downloading', 'error': ''}
    threading.Thread(target=_download, args=(model_id, on_done), daemon=True).start()


def _download(model_id, on_done):
    st = _downloads[model_id]
    part = store.MODELS / f'{model_id}.zip.part'
    try:
        req = urllib.request.Request(URL.format(model_id), headers={'User-Agent': 'Nerd'})
        with urllib.request.urlopen(req, timeout=30) as r, open(part, 'wb') as f:
            st['total'] = int(r.headers.get('Content-Length') or st['total'])
            while chunk := r.read(256 * 1024):
                f.write(chunk)
                st['done'] += len(chunk)
        st['state'] = 'unpacking'
        tmp = store.MODELS / f'.{model_id}.unpack'
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(part) as z:
            z.extractall(tmp)
        inner = tmp / model_id if (tmp / model_id).is_dir() else tmp
        shutil.rmtree(store.MODELS / model_id, ignore_errors=True)
        inner.replace(store.MODELS / model_id)
        shutil.rmtree(tmp, ignore_errors=True)
        st['state'] = 'done'
        if on_done:
            on_done(model_id)
    except Exception as e:   # network drop, disk full, bad zip: say so and let them retry
        st['state'], st['error'] = 'error', f'Download failed: {e}'
    finally:
        part.unlink(missing_ok=True)


def remove(model_id):
    if model_id in CATALOG:
        shutil.rmtree(store.MODELS / model_id, ignore_errors=True)


def microphones():
    import sounddevice as sd
    try:
        default = sd.default.device[0]
        hostapi = sd.query_hostapis(sd.query_devices(default)['hostapi'])['name'] if default is not None and default >= 0 else None
    except Exception:
        default, hostapi = None, None
    mics = []
    for i, d in enumerate(sd.query_devices()):
        if d['max_input_channels'] > 0 and (hostapi is None or sd.query_hostapis(d['hostapi'])['name'] == hostapi):
            mics.append({'id': i, 'name': d['name'], 'default': i == default})
    return mics


class Ears:
    """The microphone, in 0.25 s chunks. Muted while Nerd talks or works, so it never hears itself."""

    def __init__(self, device=None):
        import numpy as np
        import sounddevice as sd
        self._np = np
        self.q = queue.Queue()
        self.muted = threading.Event()
        self.level = 0.0
        self.stream = sd.RawInputStream(samplerate=RATE, blocksize=4000, dtype='int16', channels=1, device=device,
                                        callback=self._heard)

    def _heard(self, data, frames, when, status):
        samples = self._np.frombuffer(data, dtype=self._np.int16)
        self.level = min(1.0, float(self._np.abs(samples).mean()) / 3000)
        if not self.muted.is_set():
            self.q.put(bytes(data))

    def flush(self):
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return

    def listen(self, rec, stop, timeout=None, interrupt=None, on_partial=None):
        """-> the next thing said; '' when nothing was said within timeout; None when stopped;
        INTERRUPTED when the interrupt event fires (the keyboard shortcut)."""
        rec.Reset()
        deadline = time.time() + timeout if timeout else None
        heard = False
        while not stop.is_set():
            if interrupt is not None and interrupt.is_set():
                interrupt.clear()
                return INTERRUPTED
            try:
                chunk = self.q.get(timeout=0.25)
            except queue.Empty:
                chunk = None
            if chunk:
                if rec.AcceptWaveform(chunk):
                    text = json.loads(rec.Result()).get('text', '').replace('[unk]', '').strip()
                    if text:
                        return text
                    heard = False
                elif (partial := json.loads(rec.PartialResult()).get('partial', '').replace('[unk]', '').strip()):
                    heard = True
                    if on_partial:
                        on_partial(partial)
                    if deadline:
                        deadline = max(deadline, time.time() + 4)   # still talking: don't cut them off
            if deadline and time.time() > deadline:
                return json.loads(rec.FinalResult()).get('text', '').replace('[unk]', '').strip() if heard else ''
        return None


class Mouth:
    """Windows speech. Create it on the thread that uses it (COM)."""

    def __init__(self, voice='', rate=1):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        self.sapi = comtypes.client.CreateObject('SAPI.SpVoice', dynamic=True)   # dynamic: no generated code, so it works when frozen
        self.configure(voice, rate)

    def voices(self):
        tokens = self.sapi.GetVoices()
        return [tokens.Item(i).GetDescription() for i in range(tokens.Count)]

    def configure(self, voice='', rate=1):
        self.sapi.Rate = max(-10, min(10, int(rate)))
        if voice:
            tokens = self.sapi.GetVoices()
            for i in range(tokens.Count):
                if tokens.Item(i).GetDescription() == voice:
                    self.sapi.Voice = tokens.Item(i)
                    break

    def say(self, text):
        if text:
            self.sapi.Speak(text, 0)
