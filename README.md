# Snipping Translate

A desktop utility for **Windows and Linux (X11)** that translates text anywhere on your screen.  
Press the hotkey, drag a selection rectangle, and a translated overlay appears over the original text.

---

## Features

- Global hotkey activation (default `Ctrl+Alt+X`)
- Left-click-drag area selection with live rubber-band rectangle
- Semi-transparent translated text overlay positioned over the original area
- System-tray icon with **Open Settings** and **Exit** menu items
- Configurable: target language, OCR language, translation backend, overlay font, hotkey, Tesseract path

---

## Prerequisites

### 1. Python 3.11+
Download from <https://www.python.org/downloads/> (Windows) or install via your package manager:
```bash
# Debian / Ubuntu
sudo apt install python3.11 python3.11-venv
# Arch
sudo pacman -S python
```

### 2. Tesseract OCR engine

**Windows** — installer from:  
<https://github.com/UB-Mannheim/tesseract/wiki>  
Default install path: `C:\Program Files\Tesseract-OCR\tesseract.exe`

**Linux**:
```bash
# Debian / Ubuntu
sudo apt install tesseract-ocr
# Arch
sudo pacman -S tesseract
# Fedora
sudo dnf install tesseract
```
Default path: `/usr/bin/tesseract`

#### Additional language packs

**Windows** — install them during Tesseract setup, or copy `.traineddata` files into the Tesseract `tessdata` folder.

**Linux**:
```bash
# Debian / Ubuntu — e.g. Chinese Simplified + Japanese
sudo apt install tesseract-ocr-chi-sim tesseract-ocr-jpn
# Arch (via AUR or manual tessdata)
sudo pacman -S tesseract-data-chi_sim tesseract-data-jpn
```

| Language | Tesseract code |
|---|---|
| Simplified Chinese | `chi_sim` |
| Traditional Chinese | `chi_tra` |
| Japanese | `jpn` |
| Korean | `kor` |
| French | `fra` |
| German | `deu` |
| Spanish | `spa` |

---

## Installation

```bash
# 1. Clone / download the project
cd snipping-translate

# 2. Create a virtual environment (optional but recommended)
python -m venv .venv
.venv\Scripts\activate

# 3. Install Python dependencies
pip install -r requirements.txt
```

---

## Running

```bash
python main.py
```

The application starts silently — look for the **T** icon in the system tray.

### Windows 11 Taskbar launcher (from source)

Create a small launcher script and pin it:

```powershell
@'
@echo off
cd /d C:\Users\305012666\Downloads\snipping-translate
call .venv\Scripts\activate.bat
python main.py
'@ | Set-Content -Encoding ASCII "C:\Users\305012666\Downloads\snipping-translate\launch_snipping_translate.cmd"
```

Then in File Explorer:

1. Right-click `C:\Users\305012666\Downloads\snipping-translate\launch_snipping_translate.cmd`.
2. Select **Show more options** → **Create shortcut**.
3. Right-click the shortcut → **Pin to taskbar**.

### Windows 11 Taskbar launcher (packaged .exe)

Build a single-file executable, then pin it:

```powershell
Set-Location "C:\Users\305012666\Downloads\snipping-translate"
pyinstaller --noconsole --onefile --name SnippingTranslate main.py
```

Then in File Explorer:

1. Open `C:\Users\305012666\Downloads\snipping-translate\dist`.
2. Right-click `SnippingTranslate.exe`.
3. Select **Show more options** → **Pin to taskbar**.

---

## Usage

1. Hold **Ctrl+Alt+X** (or your configured hotkey).
2. Left-click-drag to draw a rectangle over the text you want to translate.
3. Release the mouse button to start OCR + translation immediately.
4. The translated text appears over the selection.
5. Press **Esc** during capture to cancel.

---

## Settings

Right-click the tray icon → **Open Settings**:

| Setting | Description |
|---|---|
| Target Language | Language to translate **into** |
| OCR Language | Language of the on-screen text (must match installed Tesseract pack) |
| Translation Backend | `Argos` (local/offline) or `Google` (online) |
| Argos Mode | Toggle strict offline enforcement for Argos runtime |
| Diagnostics | Runs Argos runtime readiness checks for selected OCR/target pair |
| Overlay Font | Font used for translated text rendering |
| Hotkey | Key combination to activate the tool |
| Tesseract Path | Full path to `tesseract.exe` |

## Argos Offline Provisioning

If you use the Argos backend in strict offline mode, all required resources must
exist locally before runtime.

Required local resources:

- Argos translation model for your pair (example: `zh -> en`)
- Optional: local sentence-boundary model (MiniSBD `.onnx`) for better sentence segmentation quality

Typical Windows cache path:

- `%LOCALAPPDATA%\argos-translate\minisbd\`

One-time online bootstrap example (run on a machine with internet):

```bash
python - <<'PY'
import argostranslate.package
from minisbd import models as minisbd_models

# Argos package index + model download
argostranslate.package.update_package_index()
available = argostranslate.package.get_available_packages()
pkg = next(p for p in available if p.from_code == "zh" and p.to_code == "en")
argostranslate.package.install_from_path(pkg.download())

# MiniSBD model download for source language
minisbd_models.download_models(load_only=["zh-hans"])
print("Bootstrap complete")
PY
```

For air-gapped deployment, copy the resulting Argos data directory and MiniSBD
cache directory onto the target machine before running the app.

In strict offline mode, the app uses an internal rule-based sentence splitter
at runtime to avoid any Stanza/MiniSBD network bootstrap path.

Quick regression check:

```bash
python scripts/offline_argos_regression.py
```

Settings are stored in:
- **Windows**: `%APPDATA%\SnippingTranslate\settings.json`
- **Linux**: `~/.config/SnippingTranslate/settings.json`

Logs are written to the same directory as `app.log`.

### Linux note: Wayland
The app requires an **X11 session**.  If your desktop uses Wayland, log out and select an
**Xorg** login session, or launch with:
```bash
QT_QPA_PLATFORM=xcb python main.py
```
The app will show a warning dialog automatically if Wayland is detected.

---

## Packaging as a standalone executable

**Windows**:
```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --name SnippingTranslate main.py
```

**Linux**:
```bash
pip install pyinstaller
pyinstaller --onefile --name snipping-translate main.py
```

The executable will be in the `dist/` folder.  Copy `assets/icon.png` next to
the binary if you want a custom tray icon.

---

## Project structure

```
instant-translation/
├── main.py                             Entry point
├── requirements.txt
├── assets/
│   └── icon.png                        Optional 32×32 tray / settings icon
├── scripts/
│   └── offline_argos_regression.py     Offline mode regression checks
└── snipping_translate/                 Main package
    ├── app.py                          Application controller / lifecycle
    ├── core/                           Non-UI domain logic
    │   ├── hotkey_listener.py          Global hotkey via pynput
    │   ├── ocr_service.py              Screen capture (mss) + OCR (pytesseract)
    │   ├── settings_manager.py         Settings persistence
    │   ├── translation_service.py      Translation backends (Argos / Google)
    │   └── worker.py                   QThread worker for OCR + translation
    └── ui/                             Qt / pystray visual components
        ├── selection_overlay.py        Full-screen transparent selection window
        ├── settings_window.py          Settings dialog (PyQt6)
        ├── translation_overlay.py      Translucent translated-text overlay
        └── tray_icon.py               System-tray icon (pystray)
```
