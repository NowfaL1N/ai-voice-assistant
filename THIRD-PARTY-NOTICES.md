# Third-party notices

Nerd is licensed under the GNU General Public License v3.0 (see `LICENSE`). It is built on these open-source
projects, each under its own license.

## Shipped inside the installer

| Component | License | Source |
|---|---|---|
| Vosk (speech recognition library) | Apache-2.0 | https://github.com/alphacep/vosk-api |
| sherpa-onnx (runs Parakeet, Moonshine and Silero VAD) | Apache-2.0 | https://github.com/k2-fsa/sherpa-onnx |
| ONNX Runtime (bundled by sherpa-onnx) | MIT | https://github.com/microsoft/onnxruntime |
| Silero VAD model (`assets/silero_vad.onnx`) | MIT, Copyright (c) 2020-present Silero Team | https://github.com/snakers4/silero-vad |
| pywebview | BSD-3-Clause | https://github.com/r0x0r/pywebview |
| pystray | LGPL-3.0 | https://github.com/moses-palmer/pystray |
| Pillow | MIT-CMU (HPND) | https://github.com/python-pillow/Pillow |
| NumPy | BSD-3-Clause | https://github.com/numpy/numpy |
| python-sounddevice | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio (bundled by sounddevice) | MIT | https://www.portaudio.com |
| comtypes | MIT | https://github.com/enthought/comtypes |
| Python | PSF License | https://www.python.org |
| PyInstaller bootloader | GPL-2.0 with the bootloader exception | https://github.com/pyinstaller/pyinstaller |

## Downloaded on demand from inside the app (not in the installer)

| Model | License | Source |
|---|---|---|
| Vosk English models | Apache-2.0 | https://alphacephei.com/vosk/models |
| NVIDIA Parakeet TDT 0.6B v2 (ONNX int8 export by sherpa-onnx) | CC-BY-4.0, by NVIDIA | https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2 |
| Moonshine base (ONNX int8 export by sherpa-onnx) | MIT, by Useful Sensors | https://github.com/usefulsensors/moonshine |

Windows' own speech (SAPI) provides Nerd's voice; WebView2 draws its windows. Both are part of Windows.
