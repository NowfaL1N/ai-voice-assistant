# Nerd

A voice assistant for Windows. Press **Ctrl+Alt+N** in any app (or say **"nerd wake up"**): a small card opens in
the top-right corner, Nerd listens, does it, shows the answer and gets out of the way. It opens apps and sites, runs
your own commands, controls music and volume, types for you, answers questions and reads your screen.

The card never takes keyboard focus, so "type ..." goes into the app you're in. The main window only opens when you
open Nerd from the Start menu or the tray icon: that's where your commands and settings are. The shortcut, and
whether the wake phrase is on too, are in Settings.

## Install

**[Download the latest installer](https://github.com/NowfaL1N/ai-voice-assistant/releases/latest)** (`NerdSetup-<version>.exe`
under Assets) and run it. It installs for your Windows account only (no admin needed), adds Nerd to the Start menu
and, if you leave the box ticked, starts it quietly in the tray when you sign in. Needs 64-bit Windows 10 (1809) or
later; Windows 11 recommended.

The installer isn't code-signed yet, so Windows may say "Windows protected your PC". Click **More info**, then
**Run anyway**. Each release lists the installer's SHA-256 checksum, so you can check your download with
`Get-FileHash`.

The first time it opens, a setup window walks you through:
1. **Speech model**: click Download (40–128 MB, once). Your voice is turned into text on your PC.
2. **Microphone**: pick one and check the bar moves.
3. **AI**: pick what you already have (or none).

Uninstall from Windows Settings > Apps. It asks whether to delete your commands and models too.

## AI choices

| Option | What you need |
|---|---|
| Ollama, LM Studio, or any OpenAI-compatible local server | The app running on your PC. Free and private. Nerd detects running ones. |
| Claude (your account) | A Claude Pro or Max plan. Buttons install Claude Code and sign you in. No API key. |
| OpenAI, Anthropic, Gemini, Groq, OpenRouter | An API key (stored encrypted for your Windows account only) |
| No AI | Nothing. Your commands and built-in commands still work. |

For "what's on my screen", pick a model that reads images.

## Your commands

Commands page > New command: a phrase plus steps (open an app or site, search, type, press keys, media keys,
close an app, wait, say something). They run instantly with no AI. Or teach one by voice:
"when I say focus mode, close Slack and open Notion". Import and Export share them as JSON files.

## Built in, no AI

open / close an app or site, search for …, play … on youtube, volume up/down, mute, pause, next song, type …,
remember …, what time is it, lock the computer, go to sleep.

## Safety

The AI never gets a shell: it can only choose from Nerd's actions (nerd/actions.py), which can't delete files,
install software or change settings. Nerd asks before pressing Enter, Delete, Backspace or Alt+F4.

## Build it yourself

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
winget install JRSoftware.InnoSetup
.\build.ps1
```

Run from source: `.venv\Scripts\python.exe main.py`. Check a build: `dist\Nerd\Nerd.exe --selftest` writes
`selftest.json` to the data folder. `NERD_DATA` and `NERD_MODELS` move the data and model folders (handy for tests).

| Path | What |
|---|---|
| `nerd/engine.py` | wake word, listening, instant commands, running requests |
| `nerd/ai.py` | every AI provider; all answer with the same JSON actions |
| `nerd/actions.py` | what Nerd can do on the PC |
| `nerd/speech.py` | speech models (download), microphone, Windows voice |
| `nerd/store.py` | settings, encrypted keys, commands, memory (`%APPDATA%\Nerd`) |
| `nerd/app.py` | main window, mini window (top-right, no focus), tray, start at sign-in, the bridge the UI calls |
| `nerd/hotkey.py` | the system-wide shortcut (Win32 RegisterHotKey) |
| `ui/` | `index.html` main window, `overlay.html` mini window. `dev-preview.js` lets them open in a browser with sample data; not shipped. |
| `installer.iss` | the Inno Setup installer |
