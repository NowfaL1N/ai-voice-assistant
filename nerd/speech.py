"""Nerd's ears and voice. Everything runs on this PC: your voice never leaves it.

Two kinds of speech model, both downloaded on demand and both fully offline:
  Vosk   always listening: hears the wake phrase instantly and shows your words live as you talk.
  Sharp  re-reads the whole request once you stop, and that text is what Nerd acts on. Parakeet (NVIDIA, the most
         accurate open English model) or Moonshine (lighter), run by sherpa-onnx. Their time grows with how long you
         talk, unlike Whisper, which always works on a 30-second window.
Silero VAD (shipped in assets) notices when you stop talking, so Nerd doesn't wait for Vosk's 1.75 s of silence.
Voice: Windows' own speech (SAPI): every voice installed in Windows' settings works.
"""
import collections
import json
import os
import queue
import shutil
import tarfile
import threading
import time
import urllib.request
import zipfile

from . import store

RATE = 16000
CHUNK = 2000   # samples per mic chunk: 0.125 s
INTERRUPTED = '\x00interrupted'
SHERPA = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{}.tar.bz2'

# id -> model info. Vosk models come from alphacephei.com (the Vosk project); sharp ones from the sherpa-onnx project.
CATALOG = {
    'vosk-model-small-en-us-0.15': {'kind': 'vosk', 'name': 'English, small', 'mb': 40,
                                    'note': 'Enough with a sharp model on. Light and quick.'},
    'vosk-model-small-en-in-0.4': {'kind': 'vosk', 'name': 'English (India), small', 'mb': 36,
                                   'note': 'Tuned for Indian English accents.'},
    'vosk-model-en-us-0.22-lgraph': {'kind': 'vosk', 'name': 'English, standard', 'mb': 128,
                                     'note': 'Better live words. Uses about 300 MB of memory.'},
    'sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8': {'kind': 'sharp', 'engine': 'parakeet', 'name': 'Parakeet', 'mb': 482,
                                                   'note': 'Recommended. Most accurate, about half a second per request. Needs about 700 MB of memory.'},
    'sherpa-onnx-moonshine-base-en-int8': {'kind': 'sharp', 'engine': 'moonshine', 'name': 'Moonshine', 'mb': 251,
                                           'note': 'Lighter and fastest, about a third of a second. Mishears more than Parakeet.'},
}
_downloads = {}   # id -> {'done': bytes, 'total': bytes, 'state': 'downloading'|'unpacking'|'done'|'error', 'error': str}


def _ready(model_id):
    p = store.MODELS / model_id
    if CATALOG.get(model_id, {}).get('kind') == 'sharp':
        return (p / 'tokens.txt').exists() and any(p.glob('*.onnx'))
    return p.is_dir() and ((p / 'am').exists() or (p / 'conf').exists())


def installed(kind='vosk'):
    found = [p.name for p in store.MODELS.iterdir() if p.is_dir() and not p.name.startswith('.')]
    have = [m for m in found if CATALOG.get(m, {'kind': 'vosk' if m.startswith('vosk') else '?'})['kind'] == kind and _ready(m)]
    return sorted(have, key=lambda m: list(CATALOG).index(m) if m in CATALOG else 99)   # catalog order: the recommended one first


def status():
    return [{'id': i, **m, 'installed': _ready(i), 'download': _downloads.get(i)} for i, m in CATALOG.items()]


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
        if m['kind'] == 'sharp':   # one .tar.bz2 from sherpa-onnx's releases
            _fetch(SHERPA.format(model_id), tmp / 'model.tar.bz2', st)
            st['state'] = 'unpacking'
            with tarfile.open(tmp / 'model.tar.bz2') as z:
                z.extractall(tmp / 'unzipped', filter='data')   # 'data': nothing in the archive can write outside the folder
        else:                      # one zip from the Vosk project
            _fetch(f'https://alphacephei.com/vosk/models/{model_id}.zip', tmp / 'model.zip', st)
            st['state'] = 'unpacking'
            with zipfile.ZipFile(tmp / 'model.zip') as z:
                z.extractall(tmp / 'unzipped')
        ready = tmp / 'unzipped' / model_id if (tmp / 'unzipped' / model_id).is_dir() else tmp / 'unzipped'
        shutil.rmtree(ready / 'test_wavs', ignore_errors=True)   # sample recordings the archive ships: not needed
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


def voice_detector():
    """Silero VAD: notices speech starting and stopping within a fraction of a second, even with a fan running.
    Vosk alone waits about 1.75 s of silence before it decides you've finished. None if it can't load."""
    path = store.BUNDLE / 'assets' / 'silero_vad.onnx'
    try:
        import sherpa_onnx as so
        c = so.VadModelConfig()
        c.silero_vad.model = str(path)
        c.silero_vad.threshold = 0.5
        c.silero_vad.min_silence_duration = 0.45   # a pause this long ends the request; pauses between words are shorter
        c.silero_vad.min_speech_duration = 0.2
        c.sample_rate = RATE
        return so.VoiceActivityDetector(c, buffer_size_in_seconds=60)
    except Exception:
        return None


class Ears:
    """The microphone, in 0.125 s chunks (small, so the end of speech is noticed quickly). Muted while Nerd talks or works, so it never hears itself.
    After each listen(), self.audio holds what was said (int16 bytes), starting a little before the first word."""
    PRE_ROLL = 12  # chunks (1.5 s) kept from before speech is noticed, so the first word is never clipped

    def __init__(self, device=None):
        import numpy as np
        import sounddevice as sd
        self._np = np
        self.q = queue.Queue()
        self.muted = threading.Event()
        self.level = 0.0
        self.audio = b''
        self.vad = voice_detector()
        self.stream = sd.RawInputStream(samplerate=RATE, blocksize=CHUNK, dtype='int16', channels=1, device=device,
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
        vad = self.vad
        if vad:
            vad.reset()
        deadline = time.time() + timeout if timeout else None
        heard = False
        before = collections.deque(maxlen=self.PRE_ROLL)   # the moments just before speech
        said = []                                          # the speech itself
        self.audio = b''

        def started():
            nonlocal heard, said
            if not heard:
                heard = True
                said = [before.pop()] if before else []   # the chunk where speech was noticed; `before` keeps the 1.5 s ahead of it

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
                ended = False
                if vad:
                    vad.accept_waveform(self._np.frombuffer(chunk, dtype=self._np.int16).astype(self._np.float32) / 32768)
                    if vad.is_speech_detected():
                        started()
                    if not vad.empty():   # a stretch of speech just ended with a pause
                        while not vad.empty():
                            vad.pop()
                        ended = heard
                if rec.AcceptWaveform(chunk) or ended:
                    text = json.loads(rec.Result() if not ended else rec.FinalResult()).get('text', '').replace('[unk]', '').strip()
                    if ended:
                        rec.Reset()
                    if text:
                        self.audio = b''.join(list(before) + said)
                        return text
                    heard, said = False, []   # a cough or a door: keep listening
                elif (partial := json.loads(rec.PartialResult()).get('partial', '').replace('[unk]', '').strip()):
                    started()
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


# What a model may "hear" in a cough or a click; Vosk's text is kept instead
NOISE_WORDS = {'', 'you', 'uh', 'um', 'hmm', 'mm', 'the', 'a', 'oh', 'ah'}


class Sharp:
    """Re-reads a finished request with Parakeet or Moonshine, fully offline. Loaded once, in the background,
    so the first request isn't slow (Parakeet takes about 3 seconds to load)."""

    def __init__(self, model_id):
        self.model_id = model_id
        self._rec = None
        self._ready = threading.Event()
        threading.Thread(target=self._load, daemon=True, name='sharp-load').start()

    def _load(self):
        try:
            import sherpa_onnx as so
            d = store.MODELS / self.model_id
            f = lambda pattern: str(next(d.glob(pattern)))
            threads = max(2, (os.cpu_count() or 4) // 2)
            if CATALOG[self.model_id]['engine'] == 'parakeet':
                self._rec = so.OfflineRecognizer.from_transducer(
                    encoder=f('encoder*.onnx'), decoder=f('decoder*.onnx'), joiner=f('joiner*.onnx'), tokens=f('tokens.txt'),
                    model_type='nemo_transducer', num_threads=threads)
            else:
                self._rec = so.OfflineRecognizer.from_moonshine(
                    preprocessor=f('preprocess*.onnx'), encoder=f('encode*.onnx'), uncached_decoder=f('uncached_decode*.onnx'),
                    cached_decoder=f('cached_decode*.onnx'), tokens=f('tokens.txt'), num_threads=threads)
        finally:
            self._ready.set()

    def transcribe(self, audio):
        """int16 bytes -> text, or '' when it can't tell (the caller then keeps Vosk's text)."""
        np = __import__('numpy')
        if not self._ready.wait(30) or not self._rec or len(audio) < RATE * 2 * 0.4:   # under 0.4 s: nothing useful
            return ''
        a = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768
        peak = float(np.abs(a).max())
        if 0.003 < peak < 0.5:
            a = a * (0.5 / peak)   # quiet microphone: bring it up to a healthy level
        a = np.concatenate([a, np.zeros(RATE // 4, np.float32)])   # a short tail of quiet, so the last word is finished
        s = self._rec.create_stream()
        s.accept_waveform(RATE, a)
        self._rec.decode_stream(s)
        text = s.result.text.strip()
        return '' if text.lower().strip(' .!?,') in NOISE_WORDS else text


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
