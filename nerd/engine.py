"""Nerd's engine: listens for the wake phrase, then for a request; does it with no AI when it can, otherwise asks the
chosen AI; speaks the answer. The window only watches it (status()) and hands it typed requests (handle())."""
import collections
import difflib
import json
import logging
import queue
import re
import threading
import time
import winsound

from . import actions, ai, speech, store

log = logging.getLogger('nerd')

FILLER = re.compile(r'^(?:(?:hey |ok |okay )?nerd\b|please|can you|could you|would you|will you|i want you to)\s*', re.I)
AWAKE = ('listening', 'thinking', 'talking')
SLEEP = re.compile(r"^(?:go to sleep|sleep|that'?s all|thanks?|thank you|never mind|nevermind|stop listening|bye)\b", re.I)
MEDIA = [(r'(?:turn )?(?:the )?volume up|louder', 'volume_up', 5), (r'(?:turn )?(?:the )?volume down|quieter', 'volume_down', 5),
         (r'(?:un)?mute', 'mute', 1), (r'pause|play|resume|(?:pause|play) (?:the )?music', 'play_pause', 1),
         (r'next(?: song| track)?|skip(?: song| this)?', 'next', 1), (r'previous(?: song| track)?|go back a song', 'previous', 1)]

# Shown on the Commands page as what works out of the box, with no AI.
BUILT_IN = [
    ('open <app or site>', 'Opens it. Several at once: "open notepad and youtube".'),
    ('close <app>', 'Closes it like clicking X.'),
    ('search for <words>', 'Google search.'),
    ('play <song> on youtube', 'YouTube results.'),
    ('volume up / down, mute, pause, next song', 'Media keys.'),
    ('type <words>', 'Types into the app in front.'),
    ('remember <fact>', 'Saved to memory, which the AI sees.'),
    ("what time is it / what's the date", ''),
    ('lock the computer', ''),
    ('go to sleep / thanks', 'Nerd stops listening until the wake phrase.'),
]


def norm(text):
    text = ' '.join(str(text).lower().split())
    for _ in range(3):
        text = FILLER.sub('', text).strip()
    return re.sub(r'\s+please$', '', text).strip(' .,!?')


def snap(text, other=''):
    """A near miss of one of your own commands becomes that command: "open word" -> "open work".
    `other` is the second model's reading (Vosk's): if either reading is close to a command, it wins, since two
    different models rarely mishear the same way. Spoken requests only; what you type is taken as typed."""
    cmds = list(store.commands())
    if not text or text in cmds:
        return text
    for heard in (text, other):
        best = difflib.get_close_matches(heard, cmds, n=1, cutoff=0.82) if heard else []
        if best:
            log.info('snapped "%s" (other model: "%s") to your command "%s"', text, other, best[0])
            return best[0]
    return text


def _target(name):
    name = name.strip()
    if actions.find_app(name):
        return {'do': 'open_app', 'name': name}
    if name in actions.SITES:
        return {'do': 'open_url', 'url': actions.SITES[name]}
    if re.fullmatch(r'[\w-]+(\s?dot\s?[\w-]+)+', name):   # "github dot com"
        return {'do': 'open_url', 'url': re.sub(r'\s?dot\s?', '.', name)}
    return None


def instant(text):
    """Asks done with no AI: (reply, actions) or None."""
    cmds = store.commands()
    if text in cmds:
        return '', cmds[text]
    if m := re.fullmatch(r'(?:open|launch|start) (.+)', text):
        parts = [p for p in re.split(r'\s*(?:,|\band\b|\bthen\b)\s*', m[1]) if p]
        acts = [_target(p) for p in parts]
        return ('Opening ' + ' and '.join(parts) + '.', acts) if acts and None not in acts else None
    if m := re.fullmatch(r'close (?:the )?(.+?)(?: app| window)?', text):
        return f'Closing {m[1]}.', [{'do': 'close_app', 'name': m[1]}]
    if m := re.fullmatch(r'(?:search(?: google)?(?: for)?|google|look up) (.+)', text):
        return f'Searching for {m[1]}.', [{'do': 'search', 'query': m[1]}]
    for rx, key, times in MEDIA:   # before YouTube, so "play music" is the play key
        if re.fullmatch(rx, text):
            return '', [{'do': 'media', 'key': key, 'times': times}]
    if m := re.fullmatch(r'(?:play|search youtube for|youtube) (.+?)(?: on youtube)?', text):
        if 'youtube' in text or text.startswith('play '):
            return f'Finding {m[1]} on YouTube.', [{'do': 'youtube', 'query': m[1]}]
    if m := re.fullmatch(r'type (.+)', text):
        return '', [{'do': 'type', 'text': m[1]}]
    if m := re.fullmatch(r'remember(?: that)? (.+)', text):
        return 'Got it, I will remember that.', [{'do': 'remember', 'fact': m[1]}]
    if re.fullmatch(r"what(?:'?s| is) the time|what time is it|time", text):
        return time.strftime('It is %I:%M %p.').replace(' 0', ' '), []
    if re.fullmatch(r"what(?:'?s| is) (?:the )?(?:date|day)(?: today)?|what day is it(?: today)?", text):
        return time.strftime('It is %A, %d %B.'), []
    if re.fullmatch(r'lock(?: the| my)? (?:computer|pc|screen|laptop)', text):
        return 'Locking.', [{'do': 'lock'}]
    return None


def chime(up=True):
    try:
        for f in ((660, 880) if up else (660, 440)):
            winsound.Beep(f, 70)
    except RuntimeError:
        pass


class Engine:
    def __init__(self):
        self.state, self.note = 'starting', ''
        self.activity = collections.deque(maxlen=60)
        self.recent = []
        self.ears = None
        self.ui_confirm = None             # set by the app: asks in the window for typed requests
        self._stop = threading.Event()
        self._listener = None
        self._busy = threading.Lock()      # one request at a time, spoken or typed
        self._voice_q = queue.Queue()
        self._voices = []
        self._sleepy = False
        self._wake_now = threading.Event()   # the shortcut, pressed while asleep: listen now
        self._cancel = threading.Event()     # the shortcut, pressed while awake: stop
        self.partial = ''                    # words heard so far, live (for the mini window)
        self._vosk_heard = ''                # Vosk's reading of the current request, for snapping to your commands
        self.last = {'you': '', 'nerd': ''}
        self.flash_until = 0                 # show the mini window with self.note until this time (problems)
        threading.Thread(target=self._voice_loop, daemon=True, name='voice').start()

    # ---------- what the windows see ----------

    def status(self):
        cfg = store.load()
        return {'state': self.state, 'note': self.note, 'wake': cfg['wake'], 'wake_word': cfg['wake_word'],
                'hotkey': cfg['hotkey'], 'level': self.ears.level if self.ears else 0, 'partial': self.partial,
                'last': self.last, 'activity': list(self.activity),
                'provider': ai.PROVIDERS.get(cfg['ai']['provider'], {}).get('name', 'No AI')}

    def _log(self, who, text):
        if text:
            self.activity.append({'who': who, 'text': text, 't': time.strftime('%H:%M')})
            self.last[who] = text
            log.info('%s: %s', who, text)

    def activate(self):
        """The keyboard shortcut: start listening now, or stop if already listening."""
        if self.state == 'asleep':
            self._wake_now.set()
        elif self.state in ('listening', 'talking'):
            self._cancel.set()
        elif self.state in ('paused', 'nomodel', 'error', 'starting'):
            self.flash_until = time.time() + 4   # the mini window shows why it can't listen

    def _set(self, state, note=''):
        if state != self.state:
            log.info('state: %s %s', state, note)
        self.state, self.note = state, note

    # ---------- voice (its own thread: Windows speech is COM, which wants one thread) ----------

    def _voice_loop(self):
        cfg = store.load()
        try:
            mouth = speech.Mouth(cfg['voice'], cfg['voice_rate'])
            self._voices = mouth.voices()
        except Exception:
            log.exception('no voice')
            mouth = None
        while True:
            job, arg, done = self._voice_q.get()
            try:
                if job == 'config' and mouth:
                    mouth.configure(*arg)
                elif job == 'say' and mouth:
                    muted = self.ears.muted.is_set() if self.ears else True
                    if self.ears:
                        self.ears.muted.set()
                    before, self.state = self.state, 'talking'
                    mouth.say(arg)
                    if self.state == 'talking':
                        self.state = before
                    time.sleep(0.15)
                    if self.ears:
                        self.ears.flush()
                        if not muted:
                            self.ears.muted.clear()
            except Exception:
                log.exception('voice failed')
            finally:
                done.set()

    def say(self, text, wait=True):
        if not text:
            return
        self._log('nerd', text)
        done = threading.Event()
        self._voice_q.put(('say', text, done))
        if wait:
            done.wait(60)

    def voices(self):
        return self._voices

    def set_voice(self, voice, rate):
        self._voice_q.put(('config', (voice, rate), threading.Event()))

    # ---------- listening ----------

    def start(self):
        self.stop()
        self._stop = threading.Event()
        self._listener = threading.Thread(target=self._listen_loop, args=(self._stop,), daemon=True, name='ears')
        self._listener.start()

    def stop(self):
        self._stop.set()
        if self._listener and self._listener.is_alive():
            self._listener.join(5)

    def pause(self):
        self.stop()
        self._set('paused', 'Paused. Turn listening back on from Nerd or its tray icon.')

    def _listen_loop(self, stop):
        cfg = store.load()
        model_id = cfg['speech_model'] if cfg['speech_model'] in speech.installed() else next(iter(speech.installed()), '')
        if not model_id:
            self._set('nomodel', 'Open Nerd and download a speech model in Settings.')
            return
        self._set('starting', 'Loading the speech model...')
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
            SetLogLevel(-1)
            model = Model(str(store.MODELS / model_id))
            wake = ' '.join(str(cfg['wake']).lower().split()) or 'nerd wake up'   # not norm(): that strips "nerd"
            wake_rec = KaldiRecognizer(model, speech.RATE, json.dumps([wake] + wake.split() + ['[unk]']))   # asleep: hears only this
            talk_rec = KaldiRecognizer(model, speech.RATE)
            yes_rec = KaldiRecognizer(model, speech.RATE, json.dumps(['yes', 'yeah', 'yep', 'sure', 'do it', 'no', 'nope', 'cancel', '[unk]']))
            self.ears = speech.Ears(cfg['mic'])
        except Exception as e:
            log.exception('ears failed')
            self._set('error', f"Can't start listening: {e}")
            return
        self._yes_rec = yes_rec
        sharp_id = self._sharp_id(cfg)
        sharp = speech.Sharp(sharp_id) if sharp_id else None
        log.info('speech: vosk %s, sharp %s, end-of-speech %s', model_id, sharp_id or 'off',
                 'silero vad' if self.ears.vad else 'vosk (slower)')
        hint = f'Press {cfg["hotkey"]}' + (f' or say "{wake}".' if cfg['wake_word'] else '.')
        try:
            with self.ears.stream:
                while not stop.is_set():
                    self._set('asleep', hint)
                    self._wake_now.clear()
                    self._cancel.clear()
                    self.partial = ''
                    if cfg['wake_word']:
                        said = self.ears.listen(wake_rec, stop, interrupt=self._wake_now)
                    else:   # shortcut only: hear nothing until it's pressed
                        self.ears.muted.set()
                        while not (stop.is_set() or self._wake_now.wait(0.25)):
                            pass
                        self._wake_now.clear()
                        said = None if stop.is_set() else speech.INTERRUPTED
                        self.ears.flush()
                        self.ears.muted.clear()
                    if said is None:
                        break
                    if said not in (wake, speech.INTERRUPTED):
                        continue
                    chime()
                    self.last = {'you': '', 'nerd': ''}   # the mini window starts empty
                    self._set('listening', 'Listening...')
                    if cfg['say_yes'] and said == wake:   # the shortcut gets just the chime: faster
                        self.say('Yes?')
                    self._sleepy = False
                    while not (self._sleepy or stop.is_set()):
                        self._set('listening', 'Listening...')
                        self.partial = ''
                        said = self.ears.listen(talk_rec, stop, cfg['awake_seconds'], interrupt=self._cancel,
                                                on_partial=lambda p: setattr(self, 'partial', p))
                        if said == speech.INTERRUPTED:   # shortcut pressed again: stop
                            break
                        self._vosk_heard = said or ''
                        if said and sharp:   # re-read the whole request with the sharp model: that text is the one acted on
                            self.ears.muted.set()
                            try:
                                t = time.time()
                                sharper = sharp.transcribe(self.ears.audio)
                                log.info('vosk heard "%s"; %s: "%s" (%.2fs)', said, speech.CATALOG[sharp_id]['name'], sharper, time.time() - t)
                                said = sharper or said
                            except Exception:
                                log.exception('sharp model failed')
                            finally:
                                self.ears.muted.clear()
                        text = norm(said or '')
                        if not text:
                            break
                        if SLEEP.match(text):
                            self._log('you', said)
                            self.say('Okay.')
                            break
                        self.ears.muted.set()   # don't pile up audio while working
                        try:
                            self.handle(said, spoken=True)
                        finally:
                            self.ears.flush()
                            self.ears.muted.clear()
                    if not stop.is_set():
                        chime(up=False)
        except Exception as e:
            log.exception('listening failed')
            self._set('error', f'The microphone stopped: {e}')
        finally:
            self.ears = None

    @staticmethod
    def _sharp_id(cfg):
        have = speech.installed('sharp')
        choice = cfg.get('sharp_model', 'auto')
        if choice == 'off' or not have:
            return ''
        return choice if choice in have else have[0]

    # ---------- doing ----------

    def _confirm(self, question, spoken):
        if spoken and self.ears:
            self.say(question + ' Say yes or no.')
            self.ears.muted.clear()
            answer = self.ears.listen(self._yes_rec, self._stop, 6) or ''
            self.ears.muted.set()
            return answer.split()[:1] in (['yes'], ['yeah'], ['yep'], ['sure'], ['do'])
        return bool(self.ui_confirm and self.ui_confirm(question))

    def act(self, acts, spoken):
        """Runs actions in order -> (things to say, problems)."""
        cfg = store.load()
        speak, problems = [], []
        for i, a in enumerate(acts):
            do = a.get('do')
            if do == 'say':
                speak.append(str(a.get('text', '')))
                continue
            if do == 'sleep':
                self._sleepy = True
                continue
            if do == 'look':
                continue
            if cfg['confirm_keys'] and actions.risky(a) and not self._confirm(f"Press {a.get('combo')}?", spoken):
                problems.append('Skipped that key press.')
                continue
            runner = actions.RUNNERS.get(do)
            if not runner:
                problems.append(f"I can't do {do}.")
                continue
            try:
                problem = runner(a)
            except Exception as e:   # one failed step should not stop the rest
                log.exception('action failed')
                problem = f'{do} failed: {e}'
            if problem:
                problems.append(problem)
            if do == 'open_app' and i < len(acts) - 1:
                time.sleep(1.2)   # a just-opened app needs a moment before the next step
        return speak, problems

    def handle(self, said, spoken=False):
        """One request, spoken or typed -> the reply (also spoken)."""
        with self._busy:
            before = self.state
            self._log('you', said)
            text = norm(said)
            if spoken:
                text = snap(text, norm(self._vosk_heard))
            reply = ''
            try:
                fast = instant(text) if text else ('', [])
                if fast:
                    reply, acts = fast
                    speak, problems = self.act(acts, spoken)
                    reply = ' '.join(problems) or ' '.join(speak) or reply or ('Done.' if acts else '')
                else:
                    cfg = store.load()
                    if cfg['ai']['provider'] == 'none':
                        reply = "I don't know that one. Add it on the Commands page, or set up an AI."
                    else:
                        self._set('thinking', f"Asking {ai.PROVIDERS[cfg['ai']['provider']]['name']}...")
                        if spoken:
                            self.say('On it.', wait=False)
                        ctx = ai.context(store.memory(), list(store.commands()), actions.now(), self.recent)
                        d = ai.ask(cfg, said, ctx)
                        if any(a.get('do') == 'look' for a in d['actions']):
                            self._set('thinking', 'Looking at your screen...')
                            d = ai.ask(cfg, said, ctx, image=actions.screenshot(store.DATA / 'screen.png'))
                        speak, problems = self.act(d['actions'], spoken)
                        reply = ' '.join([d['say']] + speak + problems).strip()
            except ai.AIError as e:
                reply = str(e)
            except Exception as e:
                log.exception('handle failed')
                reply = f'Something went wrong: {e}'
            self.recent = (self.recent + [(said, reply)])[-3:]
            if self.state in ('thinking', 'talking'):
                self.state = before if before not in ('thinking', 'talking') else 'listening'
            if spoken or store.load()['speak_typed']:
                self.say(reply)
            else:
                self._log('nerd', reply)
            return reply
