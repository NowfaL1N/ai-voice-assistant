"""Nerd's ears and voice. Everything runs on this PC: your voice never leaves it.

Two kinds of speech model, both downloaded on demand:
  Vosk     always listening: hears the wake phrase instantly and shows your words live as you talk.
  Whisper  optional and much more accurate: re-reads the whole request once you stop, and that text is what Nerd acts on.
Voice: Windows' own speech (SAPI): every voice installed in Windows' settings works.
"""
import collections
import json
import queue
import shutil
import threading
import time
import urllib.request
import zipfile

from . import store

RATE = 16000
INTERRUPTED = '\x00interrupted'
HF = 'https://huggingface.co/{}/resolve/main/{}'

# id -> model info. Vosk models come from alphacephei.com (the Vosk project), Whisper from Hugging Face (Systran).
CATALOG = {
    'vosk-model-small-en-us-0.15': {'kind': 'vosk', 'name': 'English, small', 'mb': 40,
                                    'note': 'Enough when Whisper is on. Light and quick.'},
    'vosk-model-small-en-in-0.4': {'kind': 'vosk', 'name': 'English (India), small', 'mb': 36,
                                   'note': 'Tuned for Indian English accents.'},
    'vosk-model-en-us-0.22-lgraph': {'kind': 'vosk', 'name': 'English, standard', 'mb': 128,
                                     'note': 'Better live words. Uses about 300 MB of memory.'},
    'whisper-base.en': {'kind': 'whisper', 'name': 'Whisper base', 'mb': 148, 'repo': 'Systran/faster-whisper-base.en',
                        'files': ['config.json', 'model.bin', 'tokenizer.json', 'vocabulary.txt'],
                        'note': 'Recommended. Much sharper than Vosk, about 1 second per request.'},
    'whisper-small.en': {'kind': 'whisper', 'name': 'Whisper small', 'mb': 486, 'repo': 'Systran/faster-whisper-small.en',
                         'files': ['config.json', 'model.bin', 'tokenizer.json', 'vocabulary.txt'],
                         'note': 'Most accurate. About 3 seconds per request on an average laptop.'},
}
_downloads = {}   # id -> {'done': bytes, 'total': bytes, 'state': 'downloading'|'unpacking'|'done'|'error', 'error': str}


def _ready(model_id):
    p = store.MODELS / model_id
    if CATALOG.get(model_id, {}).get('kind') == 'whisper':
        return (p / 'model.bin').exists() and (p / 'config.json').exists()
    return p.is_dir() and ((p / 'am').exists() or (p / 'conf').exists())


def installed(kind='vosk'):
    found = [p.name for p in store.MODELS.iterdir() if p.is_dir() and not p.name.startswith('.')]
    return sorted(m for m in found if CATALOG.get(m, {'kind': 'vosk'})['kind'] == kind and _ready(m))


def status():
    return [{'id': i, **{k: v for k, v in m.items() if k not in ('repo', 'files')}, 'installed': _ready(i),
             'download': _downloads.get(i)} for i, m in CATALOG.items()]


def download(model_id, on_done=None):
    """Starts downloading a model in the background. Progress is in status()."""
    if model_id not in CATALOG or (_downloads.get(model_id) or {}).get('state') in ('downloading', 'unpacking'):
        return
    _downloads[model_id] = {'done': 0, 'total': CATALOG[model_id]['mb'] * 1_000_000, 'state': 'downloading', 'error': ''}
    threading.Thread(target=_download, args=(model_id, on_done), daemon=True).start()


def _fetch(url, path, st):
    req = urllib.request.Request(url, headers={'User-Agent': 'Nerd'})
    with urllib.request.urlopen(req, timeout=30) as r, open(path, 'wb') as f:
        while chunk := r.read(256 * 1024):
            f.write(chunk)
            st['done'] += len(chunk)


def _download(model_id, on_done):
    st, m = _downloads[model_id], CATALOG[model_id]
    tmp = store.MODELS / f'.{model_id}.part'
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        if m['kind'] == 'whisper':   # a few loose files
            for name in m['files']:
                _fetch(HF.format(m['repo'], name), tmp / name, st)
            ready = tmp
        else:                        # one zip
            _fetch(f'https://alphacephei.com/vosk/models/{model_id}.zip', tmp / 'model.zip', st)
            st['state'] = 'unpacking'
            with zipfile.ZipFile(tmp / 'model.zip') as z:
                z.extractall(tmp / 'unzipped')
            ready = tmp / 'unzipped' / model_id if (tmp / 'unzipped' / model_id).is_dir() else tmp / 'unzipped'
        shutil.rmtree(store.MODELS / model_id, ignore_errors=True)
        ready.replace(store.MODELS / model_id)
        st['state'] = 'done'
        if on_done:
            on_done(model_id)
    except Exception as e:   # network drop, disk full, bad zip: say so and let them retry
        st['state'], st['error'] = 'error', f'Download failed: {e}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
    """The microphone, in 0.25 s chunks. Muted while Nerd talks or works, so it never hears itself.
    After each listen(), self.audio holds what was said (int16 bytes), starting a little before the first word."""
    PRE_ROLL = 6   # chunks (1.5 s) kept from before Vosk notices speech: it notices about a second late, and Whisper needs the first word

    def __init__(self, device=None):
        import numpy as np
        import sounddevice as sd
        self._np = np
        self.q = queue.Queue()
        self.muted = threading.Event()
        self.level = 0.0
        self.audio = b''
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
        before = collections.deque(maxlen=self.PRE_ROLL)   # the moments just before speech
        said = []                                          # the speech itself
        self.audio = b''
        while not stop.is_set():
            if interrupt is not None and interrupt.is_set():
                interrupt.clear()
                return INTERRUPTED
            try:
                chunk = self.q.get(timeout=0.25)
            except queue.Empty:
                chunk = None
            if chunk:
                (said if heard else before).append(chunk)
                if rec.AcceptWaveform(chunk):
                    text = json.loads(rec.Result()).get('text', '').replace('[unk]', '').strip()
                    if text:
                        self.audio = b''.join(list(before) + said)
                        return text
                    heard, said = False, []
                elif (partial := json.loads(rec.PartialResult()).get('partial', '').replace('[unk]', '').strip()):
                    if not heard:
                        heard = True
                        said = [before.pop()] if before else []   # the chunk where Vosk noticed; `before` keeps the 1.5 s ahead of it
                    if on_partial:
                        on_partial(partial)
                    if deadline:
                        deadline = max(deadline, time.time() + 4)   # still talking: don't cut them off
            if deadline and time.time() > deadline:
                if not heard:
                    return ''
                self.audio = b''.join(list(before) + said)
                return json.loads(rec.FinalResult()).get('text', '').replace('[unk]', '').strip()
        return None


# Whisper sometimes "hears" these in noise or silence (it learned them from video subtitles)
HALLUCINATIONS = {'you', 'thank you', 'thanks for watching', 'thank you for watching', 'bye', 'okay', 'so', 'the end'}


class Whisper:
    """Re-reads a finished request with Whisper. Loaded once, in the background, so the first request isn't slow."""

    def __init__(self, model_id):
        self.model_id = model_id
        self._model = None
        self._ready = threading.Event()
        threading.Thread(target=self._load, daemon=True, name='whisper-load').start()

    def _load(self):
        try:
            import os
            from faster_whisper import WhisperModel
            self._model = WhisperModel(str(store.MODELS / self.model_id), device='cpu', compute_type='int8',
                                       cpu_threads=max(2, (os.cpu_count() or 4) // 2))
        finally:
            self._ready.set()

    def transcribe(self, audio, hint=''):
        """int16 bytes -> text, or '' when it can't tell (the caller then keeps Vosk's text)."""
        np = __import__('numpy')
        if not self._ready.wait(30) or not self._model or len(audio) < RATE * 2 * 0.4:   # under 0.4 s: nothing useful
            return ''
        a = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768
        peak = float(np.abs(a).max())
        if 0.003 < peak < 0.5:
            a = a * (0.5 / peak)   # quiet microphone: bring it up to a healthy level
        segments, _ = self._model.transcribe(a, language='en', beam_size=3, condition_on_previous_text=False,
                                             without_timestamps=True, initial_prompt=hint or None)
        text = ' '.join(s.text for s in segments if s.no_speech_prob < 0.6).strip()
        return '' if text.lower().strip(' .!?,') in HALLUCINATIONS else text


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
