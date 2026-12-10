# Advanced: commands, platform notes, plugins, config

[← back to README](../README.md)

## Commands
| Command | What it does |
|---|---|
| `dockwatch` | window + tray icon; closing the window keeps it in the tray, a second launch just shows the window |
| `dockwatch tray` | start hidden in the tray (used for autostart) |
| `dockwatch gui` | window only |
| `dockwatch tui` | terminal version (curses) |
| `dockwatch dump` | plain-text state |
| `dockwatch calibrate` | bind system USB ports to physical connectors in the terminal (in the window: menu → *Calibrate ports* — the port to use glows, plug anything in, click to skip) |
| `dockwatch report` | collect everything needed for a new laptop profile into `~/dockwatch-report-<model>.tar.gz` (no serial numbers, user or host names) — also in the menu |
| `dockwatch make-profile` | print a profile of this laptop (auto layout) as JSON |
| `dockwatch json` | machine-readable state for scripts and widgets |
| `dockwatch mouse` | SinoWealth mouse state; with `--dpi`, `--stage`, `--poll`, `--colors`, `--light`, `--brightness`, `--speed`, `--light-colors`, `--restore` — change its settings |


## Platform notes
**Windows 10/11 (preview):** download `DockWatch.exe` from the latest release (one file, no Python needed) or run
`pip install pyside6` and `python dockwatch.py`. Build it yourself with `powershell -File packaging/windows/build-exe.ps1`.
On Windows the data come from WMI, WinAPI and the registry without admin rights: USB devices with their port location
(bound with one click, “Where did you plug it in?”), battery and charge, monitors (HDMI/DP/VGA, name), Ethernet, Wi‑Fi,
which apps use the camera/microphone, CPU/RAM/disk for the x-ray, NVIDIA temperature, light/dark theme, wallpaper,
autostart. Not yet on Windows: fan/CPU temperatures without admin rights, keyboard backlight and status LEDs, safe removal,
dock detection by hubs, USB speeds.

The AppImage carries its own Python and Qt; status tools (`pactl`, `nmcli`, `udisksctl`, `bluetoothctl`) still come from
the system. Flatpak/Snap are not offered: their sandbox hides `/sys`, `/proc` and the hardware DockWatch reads.
Build them yourself with `sh packaging/debian/build-deb.sh`, `sh packaging/fedora/build-rpm.sh` (also on openSUSE),
`sh packaging/arch/build-pkg.sh` or `sh packaging/appimage/build-appimage.sh`.

On the first start a **setup wizard** asks for language, theme, your laptop and dock, autostart and offers calibration
(menu → *Setup wizard* to run it again). Menu → *Check for updates*: a git checkout updates itself and restarts,
a package install opens the latest release.

Fedora:
```sh
sudo dnf install python3-pyside6 pulseaudio-utils udisks2 bluez
# KDE Plasma: the tray icon and the panel widget work out of the box.
# GNOME: install the "AppIndicator and KStatusNotifierItem Support" extension for the tray icon.
```
On Fedora regular users are not in the `users` group, so for the lid-dot blink also run `sudo usermod -aG users $USER`.

Requirements: Python 3, PySide6 (`sudo pacman -S pyside6`). Optional: udisks2, pactl (PipeWire/PulseAudio),
NetworkManager, bluez-utils, power-profiles-daemon. Only `/sys` and these user-level tools are used — no root.

## Plugins
Drop a `*.py` into `~/.local/share/dockwatch/plugins/`. A plugin may define `TR` (translations), `CLI` (extra commands),
`on_start(ctx)`, `on_tick(state, events, ctx)` and `menu(add, ctx)`; the DockWatch module is available as `dw`.
A plugin can also supply planned power cuts — `dw._OUTAGE["spans"] = [(start, end, "off" | "maybe"), …]` (epoch seconds):
DockWatch then shows the next one in the header and tray, warns 15 minutes before and hatches them in the Battery window.


## Config
`~/.config/dockwatch/config.json` — port bindings, custom labels, language, chosen profiles, options. It is written
atomically; if it ever gets damaged (e.g. power loss), DockWatch keeps a copy as `config.json.broken-<date>` instead of
silently starting over.

For developers: `DOCKWATCH_BENCH=1 dockwatch gui` prints the frame time of every view (`DOCKWATCH_BENCH_SAVE=<dir>` saves
the frames, `DOCKWATCH_BENCH_FAULT=1` checks that a broken frame does not break the window); `DOCKWATCH_PERF=1` logs paint
and poll times to `/tmp/dockwatch-perf.log`.


## Logos
`assets/` may contain `thinkpad.png`, `lenovo.png`, `ibm.png` for the header/footer. They are trademarks of their owners
and are **not** distributed with the project; without them a drawn wordmark is used (as on the screenshot).

