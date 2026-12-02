# Builds dist\Nerd\Nerd.exe (PyInstaller) and dist\NerdSetup-<version>.exe (Inno Setup).
# Needs: .venv with requirements.txt installed, and Inno Setup 6 (winget install JRSoftware.InnoSetup).
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$version = (Select-String -Path nerd\__init__.py -Pattern "__version__ = '(.+)'").Matches[0].Groups[1].Value

& $py assets\make_icon.py
Remove-Item build, dist, .stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force .stage\ui, .stage\assets | Out-Null
Copy-Item ui\* .stage\ui -Exclude dev-preview.js          # the design-preview stand-in never ships
Copy-Item assets\nerd.ico, assets\nerd.png, assets\silero_vad.onnx .stage\assets   # silero: end-of-speech detector (0.6 MB)

& $py -m PyInstaller main.py --name Nerd --windowed --noconfirm --clean --log-level WARN `
  --icon assets\nerd.ico --add-data ".stage\ui;ui" --add-data ".stage\assets;assets" `
  --collect-all vosk --collect-all sherpa_onnx --hidden-import pystray._win32
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
Remove-Item .stage -Recurse -Force

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 not found: winget install JRSoftware.InnoSetup' }
& $iscc /Q "/DAppVersion=$version" installer.iss
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
Get-ChildItem dist\NerdSetup-*.exe | ForEach-Object { '{0}  {1:N1} MB' -f $_.FullName, ($_.Length / 1MB) }
