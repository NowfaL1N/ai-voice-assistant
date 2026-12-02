# Nerd

A free voice assistant for Windows. Press **Ctrl+Alt+N** in any app, or say **"nerd wake up"**. A small card opens in
the top-right corner, Nerd listens, does what you asked, shows the answer and gets out of the way.

It opens apps and websites, runs your own commands, controls music and volume, types for you, answers questions and
reads your screen. **Speech recognition runs entirely on your PC, offline.** Your voice is never uploaded.

## Install

1. **[Download the latest installer](https://github.com/NowfaL1N/ai-voice-assistant/releases/latest)**
   (`NerdSetup-<version>.exe`, under Assets) and run it. It installs for your Windows account only, so no admin
   password is needed.
2. The installer isn't code-signed yet, so Windows may say "Windows protected your PC". Click **More info**, then
   **Run anyway**. Each release lists the installer's SHA-256 checksum if you want to check your download with
   `Get-FileHash`.
3. The first time Nerd opens, a setup window walks you through three steps:
   1. **Speech models.** Download a listening model (36–128 MB) and, recommended, **Parakeet** (482 MB), which makes
      Nerd far more accurate. Each is downloaded once.
   2. **Microphone.** Pick one and check that the bar moves when you talk.
   3. **AI.** Pick one you already have, or none (see below).

**You need:** 64-bit Windows 10 (version 1809 or later) or Windows 11, a microphone, about 1 GB of free disk space for
the speech models, and about 1.5 GB of free memory while Nerd runs with Parakeet.

To uninstall, use Windows Settings → Apps. It asks whether to delete your commands and downloaded models too.

## Using it

- **Ctrl+Alt+N**, then talk. Press it again to cancel. The shortcut can be changed in Settings.
- **"nerd wake up"** works hands-free. You can turn the wake phrase off in Settings, so the microphone stays off
  until you press the shortcut.
- The main window opens from the Start menu or the tray icon. That's where your commands and settings are.
- The card never takes keyboard focus, so "type …" goes into the app you're using.

**Built in, no AI needed:** open or close an app or website, search for …, play … on YouTube, volume up or down,
mute, pause, next song, type …, remember …, what time is it, lock the computer, go to sleep.

**Your own commands:** Commands → New command. Give it a phrase and steps (open an app or site, search, type, press
keys, media keys, close an app, wait, say something), and it runs instantly. You can also teach one by voice: "when I
say focus mode, close Slack and open Notion". Import and Export share commands as files.

## How it hears you

| Part | Job | Runs |
|---|---|---|
| Vosk | hears the wake phrase and shows your words live as you talk | offline |
| Silero VAD | notices the moment you stop talking (about 0.8 s) | offline |
| NVIDIA Parakeet | re-reads the whole request; that's the text Nerd acts on | offline |

On a 4-core laptop CPU (i5-8350U) with background noise, Parakeet got 98% of words right, in about 0.6 seconds per
request. **Moonshine** is a lighter option in Settings: faster, but it mishears more. Requests that sound close to one
of your own commands snap to that command.

## AI choices

The AI is only used for questions and requests that aren't commands. Commands work without it.

| Option | What you need | Online? |
|---|---|---|
| Ollama, LM Studio, or any OpenAI-compatible local server | The app running on your PC. Nerd finds running ones. | No, fully offline |
| Claude, with your account | A Claude Pro or Max plan. Buttons install Claude Code and sign you in. No API key. | Yes |
| OpenAI, Anthropic, Gemini, Groq, OpenRouter | An API key, stored encrypted for your Windows account only | Yes |
| No AI | Nothing | No |

For "what's on my screen", pick a model that can read images.

## Safety and privacy

- The AI never gets a shell. It can only choose from Nerd's fixed actions (`nerd/actions.py`), which can't delete
  files, install software or change settings.
- Nerd asks before pressing Enter, Delete, Backspace or Alt+F4, so it never sends a message or deletes on its own.
- Speech is turned into text on your PC. Only the text of a request is sent to the AI you picked, and only when it
  isn't a command.
- Settings, commands and memory are in `%APPDATA%\Nerd`; models are in `%LOCALAPPDATA%\Nerd\models`.

## Build it yourself

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
winget install JRSoftware.InnoSetup
.\build.ps1
```

This builds `dist\Nerd\Nerd.exe` and the installer `dist\NerdSetup-<version>.exe`. Run from source with
`.venv\Scripts\python.exe main.py`. `dist\Nerd\Nerd.exe --selftest` checks that a build loads every part and writes
`selftest.json` to the data folder. The `NERD_DATA` and `NERD_MODELS` environment variables move the data and model
folders, which keeps tests away from your own settings.

| Path | What |
|---|---|
| `nerd/engine.py` | wake word, listening, instant commands, snapping to your commands, running requests |
| `nerd/speech.py` | speech models and their downloads, microphone capture, end-of-speech detection, Windows voice |
| `nerd/ai.py` | every AI provider; all answer with the same JSON actions |
| `nerd/actions.py` | everything Nerd can do on the PC |
| `nerd/store.py` | settings, encrypted keys, commands, memory |
| `nerd/app.py` | main window, mini window, tray, start at sign-in, the bridge the window calls |
| `nerd/hotkey.py` | the system-wide shortcut (Win32 `RegisterHotKey`) |
| `ui/` | `index.html` is the main window and `overlay.html` the mini window. `dev-preview.js` opens them in a browser with sample data; it isn't shipped. |
| `installer.iss` | the Inno Setup installer |

## License

Nerd is free software: you can use, study, share and change it under the terms of the
[GNU General Public License v3.0](LICENSE). Copyright (C) 2026 NowfaL1N.

It's built on Vosk, sherpa-onnx, NVIDIA Parakeet, Moonshine, Silero VAD, pywebview and other open-source projects.
See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) for their licenses.
