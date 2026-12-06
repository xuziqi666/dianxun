<div align="center">

# 点巡 (Dianxun)

**Desktop Automation Workbench for Multi-Profile Clicking, Variable-Driven Routing, and Mixed Actions**

<br>
<img src="docs/verification-current/workbench-desktop.png" width="86%" alt="Dianxun v2.1.0 Apple HIG Workbench" />
<br><br>

<div>
    <img alt="version" src="https://img.shields.io/badge/version-v2.1.0-0066cc">
    <img alt="platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-blueviolet">
    <img alt="python" src="https://img.shields.io/badge/python-%3E%3D%203.10-green">
    <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
</div>

<br>

[简体中文](README.md) | [English](README_en-US.md) | [Changelog](Changelog.md) | [Verification](docs/WORKBENCH_VERIFICATION.md)

</div>

---

## Highlights in v2.1.0

* **Apple HIG Desktop Instrument UI Redesign**: Unified top toolbar with a centered live telemetry capsule (dual shape + semantic color encoding), single trailing cobalt primary action (`#0066CC`), native 6-menu `QMenuBar`, resizable/collapsible 3-pane `QSplitter` (`Ctrl+Alt+S` / `Ctrl+Alt+I`), grouped rounded inspector cards, and full WCAG AA/AAA text contrast with tabular monospace coordinates and timings.
* **Native macOS-Style Pop-Up Menus & Liquid Glass Floating HUD**: Translucent frameless shadowed dropdown menus and context menus with zero Windows black corners, rounded cobalt selection pills, leading checkmarks, `⌃⌄` pop-up indicators, and a frosted dark obsidian floating control capsule.
* **Multi-Profile Workbench & Atomic Storage**: Create, duplicate, rename, import/export, drag-reorder, batch-edit, and undo (`Ctrl+Z`) automation profiles. Saved atomically to `profiles.json5` with automatic `.bak` backup recovery and seamless legacy `config.ini` migration.
* **5 Action Types**: Mix **Mouse Click** (with random pixel jitter and hold duration), **Keyboard Combo** (click-to-capture with guaranteed modifier release), **Mouse Wheel**, **Clipboard-Free Unicode Text Input** (via Win32 `SendInput`), and **Recorded Script Execution** inside the same profile.
* **Window-Relative & Proportional Coordinates**: Bind a target window with one click; points automatically track window movement/resizing and pause safely when the target window is minimized or closed.
* **Variables & Live Auto-Switching Rules**: Define scene variables with preset values, sidebar/floating dropdowns, and live cycle hotkeys. Route automatically between profiles using **Variable**, **Foreground Window Title**, **Process Name**, **Time Range** (including overnight ranges), and **Screen Pixel Color** (with live color picker & swatch preview).
* **Floating Control Bar & Isolated Script Manager**: Switch profiles and scene variables right from the compact always-on-top bar, highlight the active executing row in real time, and manage recorded JSON5/TXT scripts cleanly in both source and packaged builds.
* **Non-Blocking Update Checker**: Silently checks GitHub Releases on startup (offline-safe) or on demand from Settings, showing a subtle header badge and release notes dialog when a newer version is available.

---

## Installation & Packaging

### Prebuilt Windows Binary
Download `dianxun-v2.1.0-windows-x64.exe` (or `点巡-v2.1.0-windows-x64.exe`) from [Releases](https://github.com/xuziqi666/dianxun/releases). Packaged builds store user data under `%LOCALAPPDATA%\点巡`.

### Run or Build from Source (Python 3.10+)

```bash
# Install dependencies
# Windows
pip install -r requirements-windows.txt
# Linux / macOS
pip3 install -r requirements-universal.txt

# Launch workbench
python 点巡.py

# Build single-file executable (optional)
pip install pyinstaller
pyinstaller --clean --noconfirm 点巡.spec
```

---

## Default Global Hotkeys

| Hotkey | Action |
| :--- | :--- |
| `F4` | Stream pick screen coordinates (`Esc` to stop) |
| `F7` | Start / Pause / Resume multi-action task |
| `F8` | Stop multi-action task immediately |
| `F10` | Start / Pause / Resume script recording |
| `F6` | Run / Pause / Resume selected script |
| `F9` | Stop script execution or finish recording |
| `Ctrl+Alt+S` / `Ctrl+Alt+I` | Toggle sidebar / inspector visibility |
| Custom (e.g. `Ctrl+1`) | Switch active profile while idle |
| Custom (e.g. `Ctrl+Alt+1`) | Cycle variable presets live (idle or running) |

---

## CLI Script Playback & Testing

```bash
# Run a recorded JSON5/TXT script from CLI (press F9 to stop)
./点巡.exe scripts/example.json5 --runtimes 3

# Run automated unit tests (46 tests, isolated temp directory)
python -m unittest discover -s tests -v
```

See [README.md](README.md) for detailed Chinese documentation and [docs/WORKBENCH_VERIFICATION.md](docs/WORKBENCH_VERIFICATION.md) for verification evidence.
