// Design preview only (not shipped): lets index.html open in a normal browser with sample data.
window.NerdPreviewApi = () => {
  const cfg = { setup_done: true, hotkey: 'Ctrl+Alt+N', wake_word: true, wake: 'nerd wake up', awake_seconds: 15, speech_model: 'vosk-model-en-us-0.22-lgraph', sharp_model: 'auto', mic: null, voice: '', voice_rate: 1,
    say_yes: true, speak_typed: true, confirm_keys: true, ai: { provider: 'claude_code', model: 'claude-haiku-5-5', base_url: '' }, has_key: { openai: true } };
  const providers = {
    none: { name: 'No AI', group: 'none', blurb: 'Wake word, your commands and instant commands only.' },
    ollama: { name: 'Ollama', group: 'local', base: 'http://localhost:11434/v1', blurb: 'Free, runs on this PC. ollama.com', site: 'https://ollama.com/download' },
    lmstudio: { name: 'LM Studio', group: 'local', base: 'http://localhost:1234/v1', blurb: 'Free, runs on this PC. Start its local server first.' },
    custom: { name: 'Other local server', group: 'local', base: 'http://localhost:8080/v1', blurb: 'Any OpenAI-compatible server: llama.cpp, Jan, LocalAI, vLLM.' },
    claude_code: { name: 'Claude', group: 'account', blurb: 'Uses your Claude Pro or Max plan through Claude Code. No API key.' },
    openai: { name: 'OpenAI', group: 'key', site: 'x' }, anthropic: { name: 'Anthropic', group: 'key', site: 'x' },
    gemini: { name: 'Google Gemini', group: 'key', site: 'x' }, groq: { name: 'Groq', group: 'key', site: 'x' }, openrouter: { name: 'OpenRouter', group: 'key', site: 'x' } };
  const models = [
    { id: 'vosk-model-small-en-us-0.15', kind: 'vosk', name: 'English, small', mb: 40, note: 'Enough when Whisper is on. Light and quick.', installed: false },
    { id: 'vosk-model-small-en-in-0.4', kind: 'vosk', name: 'English (India), small', mb: 36, note: 'Tuned for Indian English accents.', installed: false },
    { id: 'vosk-model-en-us-0.22-lgraph', kind: 'vosk', name: 'English, standard', mb: 128, note: 'Better live words. Uses about 300 MB of memory.', installed: true },
    { id: 'sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8', kind: 'sharp', name: 'Parakeet', mb: 482, note: 'Recommended. Most accurate, about half a second per request. Needs about 700 MB of memory.', installed: true },
    { id: 'sherpa-onnx-moonshine-base-en-int8', kind: 'sharp', name: 'Moonshine', mb: 251, note: 'Lighter and fastest, about a third of a second. Mishears more than Parakeet.', installed: false, download: { state: 'downloading', done: 92e6, total: 251e6 } }];
  const states = ['asleep', 'asleep', 'listening', 'thinking', 'talking', 'asleep'];
  let t = 0;
  const activity = [{ who: 'you', text: 'open work', t: '09:41' }, { who: 'nerd', text: 'Done.', t: '09:41' },
    { who: 'you', text: "what's on my screen", t: '09:43' }, { who: 'nerd', text: 'A pull request with two failing checks, both lint errors in app.css.', t: '09:43' }];
  const q = new URLSearchParams(location.search);
  return {
    status: async () => { t++; const s = q.get('state') || states[Math.floor(t / 40) % states.length];
      return { state: s, note: 'Press Ctrl+Alt+N or say "nerd wake up".', hotkey: 'Ctrl+Alt+N', wake: 'nerd wake up', wake_word: true, level: Math.abs(Math.sin(t / 7)) * (s === 'listening' ? 0.5 : 0.05) * Math.random(), partial: s === 'listening' ? 'open youtube and play some lo' : '', last: { you: 'what is 15 percent of 2400', nerd: s === 'talking' || s === 'asleep' ? '15 percent of 2400 is 360.' : '' }, activity, provider: 'Claude' }; },
    overlay_status: async function () { const x = await this.status(); x.visible = true; x.problem = q.get('state') === 'problem'; if (x.problem) x.note = 'Open Nerd and download a speech model in Settings.'; delete x.activity; return x; },
    set_hotkey: async () => '',
    settings: async () => ({ cfg: { ...cfg, setup_done: !q.has('setup') }, providers, voices: ['Microsoft David Desktop - English (United States)', 'Microsoft Zira Desktop - English (United States)'],
      mics: [{ id: 1, name: 'Microphone Array (Realtek(R) Audio)', default: true }], models, login: true, version: '1.1.0', hotkeys: ['Ctrl+Alt+N', 'Ctrl+Alt+Space', 'Ctrl+Shift+Space', 'Ctrl+Alt+J', 'Win+Alt+N'], hotkey_error: '', data_dir: 'C:\\Users\\you\\AppData\\Roaming\\Nerd', claude_found: true }),
    commands: async () => ({ commands: [{ phrase: 'open work', actions: [{ do: 'open_app', name: 'Brave' }, { do: 'open_url', url: 'https://web.whatsapp.com' }, { do: 'open_app', name: 'Claude' }], steps: ['Open an app: Brave', 'Open a website: https://web.whatsapp.com', 'Open an app: Claude'] },
      { phrase: 'focus mode', actions: [{ do: 'close_app', name: 'Slack' }, { do: 'media', key: 'play_pause' }], steps: ['Close an app: Slack', 'Media key: play_pause'] }],
      types: { open_app: { label: 'Open an app', field: 'name', hint: 'Spotify' }, open_url: { label: 'Open a website', field: 'url', hint: 'web.whatsapp.com' }, media: { label: 'Media key', field: 'key', hint: '' }, close_app: { label: 'Close an app', field: 'name', hint: 'Slack' } },
      built_in: [['open <app or site>', 'Opens it.'], ['volume up / down, mute, pause, next song', 'Media keys.']] }),
    models: async () => models, memory: async () => '- My name is Sam.', ai_detect: async () => ({ ollama: ['llama3.2:3b', 'qwen2.5:7b'] }),
    run_text: async () => '', pause: async () => {}, resume: async () => {}, save: async () => true, set_ai: async () => true, ai_models: async () => ({ ok: true, models: ['a', 'b'] }),
    ai_test: async () => ({ ok: true, message: 'Connected. It said: "Ready."' }), save_command: async () => ({ ok: true }), delete_command: async () => {}, try_command: async () => {},
    import_commands: async () => ({ ok: false, error: '' }), export_commands: async () => '', save_memory: async () => {}, preview_voice: async () => {}, set_login: async (v) => v,
    open_link: async () => {}, open_data_folder: async () => {}, finish_setup: async () => {}, download_model: async () => {}, remove_model: async () => models, claude_install: async () => {}, claude_signin: async () => true, quit: async () => {} };
};
