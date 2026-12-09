# DockWatch

Live port map of your **docking station and laptop — or desktop PC**, in ThinkPad style. It shows which connectors are in use,
what is plugged into each one, how much power and bandwidth it takes, and pops up a notification on plug/unplug.
Runs on **Linux and Windows**. What's new: [CHANGELOG](CHANGELOG.md).

![screenshot](docs/screenshot.png)

| IBM theme | Light theme |
|---|---|
| ![IBM](docs/theme-ibm.png) | ![Light](docs/theme-light.png) |

Other laptops (profiles made from photos):

| HP EliteBook Folio 1040 G3 | Acer Nitro V 15 | Lenovo IdeaPad Gaming 3 15ACH6 |
|---|---|---|
| ![HP](docs/theme-hp.png) | ![Nitro](docs/theme-nitro.png) | ![IdeaPad](docs/laptop-ideapad.png) |

Top view (button next to ⚙): the laptop from above with its real keyboard, ports on their sides and the dock behind it;
keys light up as you press them, connected devices and events open in their own windows.

![Top view](docs/top-view.png)

3D view (cube button or `3`): the laptop with its real keyboard and ports, the dock it sits in, and the peripherals around it —
keyboard, mouse (with battery and DPI for SinoWealth mice like HATOR) and headphones modelled after the real devices.

![3D view](docs/view-3d.png)

**Desktop PCs**: the motherboard's rear panel laid out like the real I/O shield (stacked ports), the case front panel and the
graphics card outputs — and a 3D tower case with the same ports on the back.

| Rear and front panel (ECS H61H2-M2) | 3D tower |
|---|---|
| ![Desktop](docs/desktop.png) | ![Desktop 3D](docs/desktop-3d.png) |

Screenshots in other languages: [українська](docs/screenshot-uk.png) · [русский](docs/screenshot-ru.png)

**Languages:** українська · русский · English (auto from `$LANG`; switch in the menu or with `--lang`).

## Features
- Real port layout of the dock (rear panel) and the laptop sides; connectors glow red when in use.
- Per port: device name, USB speed, declared current, **disk read/write and network speed** with a one-minute sparkline,
  USB-C **Power Delivery** role and current, LAN speed and traffic.
- Phones: detects the USB mode (MTP file transfer, PTP, ADB, tethering, MIDI).
- SD card slot, 3.5 mm jack (headphones / headset), HDMI/DP/VGA monitors (name from EDID, resolution, refresh rate
  and scale from KDE / Hyprland / wlroots / X11).
- **Slow USB warning**: a USB 3 device that only got USB 2 speed (USB 2 port, bad cable or adapter) is marked ⚠.
- **Alerts** (Settings → *Notifications*: turn all notifications off — also from the tray menu — or choose which ones you get, incl. plug/unplug): running hot (threshold in Settings), charger connected but the battery is
  draining (weak adapter or cable), battery low, slow USB, laptop docked but the dock has no power, a device that keeps
  dropping out (3+ times in 2 minutes: bad cable, loose port, not enough power), an unpowered USB hub asking for more current
  than the port gives (500 mA USB 2 / 900 mA USB 3).
- **Desktop PCs**: detected by the chassis type — the window shows the motherboard's rear panel, the case front panel and
  the graphics card's outputs (known cards by PCI ID, otherwise DVI + HDMI + DP); monitors on the motherboard and on the card
  are told apart. On Linux the USB ports are placed on the rear/front panel and bound using the firmware's port locations
  (ACPI), no calibration. Profile example: `profiles/laptops/ecs-h61h2-m2.json` (`"desktop": true`).
- **Light on resources**: hardware is polled in a background thread; PipeWire/PulseAudio state is cached until `pactl subscribe`
  reports a change, slow sensors are read every 2 s. While the window is hidden in the tray the full poll runs every 3 s
  (Settings → *Background polling*) and a ~1 ms watcher wakes it immediately when something is plugged in. The 3D view stops
  its idle rotation when the window is minimized or not focused.
- **Keyboard**: `1` `2` `3` — normal / top / 3D view, `X` — x-ray, `Esc` — back, `Ctrl+,` settings, `Ctrl+D` connected devices, `Ctrl+B` battery, `Ctrl+M` mouse, `Ctrl+K` command palette (every menu item with search),
  `Ctrl+E` events, `Ctrl+S` save a picture, `F5` refresh now (any keyboard layout).
- Header: camera and microphones state (in use by which app, muted), F1/F4 mute LEDs, sound volume,
  battery level, wear and cycles, power profile, Wi‑Fi network, connected Bluetooth devices with battery.
- Temperatures (CPU/GPU/SSD, NVIDIA via `nvidia-smi`) and fan RPM under the vent grille, which glows as the laptop heats up;
  with two grilles each one can show its own chip (e.g. CPU on the left, GPU on the right).
- Status LEDs on the case (power, charging — with the real colours, e.g. red below 90 %, white when full).
- Right-click a port with a drive: **open** it or **safely remove** it.
- "Don't forget your flash drive" reminder when you undock or close the lid with a drive still mounted.
- Connection log (`~/.local/share/dockwatch/history.log`), start at login, power profile switching.
- ThinkPad extra: blink the red dot on the lid when something is plugged in (needs a small udev rule).
- A USB-C that is also the dock connector is shown as USB-C when undocked and as the dock when docked.
- **Settings window**: language, theme, scale, sound, animations, options; rename ports; give your own names to devices
  (recognised by serial number — right-click a port → *Rename device*).
- **Themes**: ThinkPad (black, red), IBM (red/green/blue accents and the striped IBM logo), Light (white ports and keys),
  plus brand themes picked automatically: Lenovo, Legion, ASUS / ROG, Dell / Alienware, HP / OMEN, Acer / Nitro, MSI,
  Razer, Samsung, Huawei, Xiaomi, Gigabyte, Framework, Apple.
- **Any laptop**: without a profile DockWatch builds a layout itself from `/sys` (USB / USB-C, HDMI, LAN, jack,
  card reader, camera) and picks the brand theme; `dockwatch make-profile` saves it as JSON to refine.
- **No calibration on most laptops**: USB-C ports are matched through the kernel's Type-C links, the rest by elimination
  and by the firmware's side info when it agrees with the layout; ports of a known model come from its profile. When a device
  lands in a port DockWatch does not know yet, the possible ports glow and it asks "Where did you plug it in?" — one click,
  remembered for good (Settings → Notifications to turn the question off). Classic calibration stays in the menu.
- **Port builder** (menu → *Port builder*): pick a side, add connectors with buttons left to right as you see them, move,
  rename, delete — the main window updates live. *Share to the database* opens a ready GitHub issue with your layout and
  port bindings; menu → *Update laptop & dock database* downloads new profiles without updating the app.
- **Layout editor** (menu → *Edit layout*): drag ports along a side or to another side, right-click to change the type,
  rename, add or delete; saved to `~/.config/dockwatch/profiles`.
- Settings button (⚙) in the bottom-right corner of the window, and next to it the **top view** button: the whole laptop
  from above with its keyboard (keys light up when pressed, layout-independent), ports on their real sides and the dock
  behind it; in this view the connected devices and the events open in separate windows (buttons with counters).
- **X-ray in 3D** (X): internals with live data — CPU temperature/load, RAM modules (from udev, no root) and usage, SSD usage,
  battery charge, the real cooling layout with a spinning fan. Put a top-view photo of your laptop's internals (rear at the top)
  at `~/.config/dockwatch/internals/<profile-id>.jpg` and the x-ray shows the photo with the live data on top.
  Profiles can also point to a public teardown photo (`"top": {"xray": {"url", "crop", "mirror", "cpu", "ram", "ssd",
  "battery", "fans"}}`) — it is downloaded on first use into `~/.config/dockwatch/internals/cache/` (never committed to the
  repository); IdeaPad Gaming 3 15ACH6 and Acer Nitro V 15 use LaptopMedia photos, EliteBook 1040 G3 a Notebookcheck one.
- **3D view** (cube button): the laptop in 3D with its real keyboard, ports on their real sides (busy ones glow), an opening lid
  with a live mini dashboard on the screen and the dock behind it. Drag to rotate (with inertia), wheel to zoom, Shift+wheel
  for the lid, double-click to reset, hover a port for its devices; keys light up as you press them. Pure QPainter — no OpenGL.
- Light/dark theme can follow the system (KDE, GNOME, Qt colour scheme).
- Plug animation on connect (experimental, off by default): the metal goes into the connector, the plug body stays
  outside and fades; also in the top view.
- Smooth glow when a port lights up, a short chime on plug/unplug (can be turned off).
- **Plasma 6 panel widget**: dock icon with the number of busy ports, click for the list (installed by `install.sh`;
  right-click the panel → Add Widgets → DockWatch).
- `dockwatch json` — machine-readable state for scripts and widgets.
- **Waybar / Quickshell / other bars** (Hyprland, Sway, …): `dockwatch waybar` prints one JSON line on every change
  (`text`, `tooltip` with the list of devices and peripheral charge, `class` docked/busy/periph-low, `percentage`). Waybar config: `data/waybar-dockwatch.jsonc`;
  in Quickshell run it with a `Process` and parse each line.
- **Unknown laptop**: DockWatch offers to download the laptop database once; if the model is not there, it suggests the Port
  builder, and menu → *Send this laptop's layout to the database* uploads the (automatic or your) layout as a GitHub issue.
- Right-click a drive: **Test speed** (real write/read MB/s, bypassing the cache). Menu → **Safely remove everything** before
  undocking. Right-click a monitor port: **brightness** over DDC/CI (needs `ddcutil` and access to `/dev/i2c-*`).
- **Wireless SinoWealth mice** (HATOR, Redragon and other `258a:002f` receivers): battery, charging, current DPI and polling rate
  next to the receiver and in the 3D label, low-battery alert. **Mouse settings** (menu → *Mouse…* or click the mouse under
  *Peripherals*): DPI stages (add/remove, 100–25600), the indicator colour of each stage, the current stage and the polling rate
  are written into the mouse itself, the way the vendor app does it (read the settings block, change only those bytes, write it
  back, read again and compare). The original settings are saved before the first change — *Restore original* puts them back.
  Needs access to the receiver's hidraw node once:
  `printf '%s\n' 'KERNEL=="hidraw*", ATTRS{idVendor}=="258a", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-dockwatch-sinowealth.rules`
  then `sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw`. On Windows nothing is needed (hid.dll).
  `dockwatch mouse` prints the raw state; `dockwatch mouse --dpi 800,1600,3200 --stage 2 --poll 1000` (also `--colors`,
  `--restore`) changes it from the terminal.
- Top view shows connected **Bluetooth devices** (headphones, mouse, keyboard, gamepad, phone) with their battery.
- **Peripherals** in the normal view: mouse, keyboard, headphones and gamepads with battery bars — SinoWealth mice, Bluetooth
  devices and anything whose battery the kernel reports (Logitech via hid-logitech-hidpp, DualSense / Xbox pads, Wacom).
- **Battery window** (menu → *Battery…* or click the battery line): charge over the last day / week, time off AC (power cuts)
  shaded red with how long and how much charge they took, time left estimate, wear and cycles. The charge is logged once a
  minute (`~/.local/share/dockwatch/battery.csv`, 14 days). Alerts when the laptop goes on battery (with the time left) and
  when AC comes back (after how long, how much was spent).
- **Device history**: the Connected window (`Ctrl+D`) also lists devices seen before — when last and how many times
  (`~/.local/share/dockwatch/devices.json`); search works on both.
- **Internet status**: "no internet" in the header when the network is up but the internet is not (router without power),
  notifications when it drops and comes back (with how long it was gone).
- **Settings in one file** (menu → Tools): save everything — bindings, names, your profiles, mouse backup, battery and
  device history — to a zip and restore it on a new install.
- **Header keys work**: click F1 / F4 to mute sound / microphone, the backlight key to cycle keyboard backlight levels.
- **Power saver on battery** (Settings, optional): when AC is lost the power profile switches to power-saver and goes back
  when AC returns.
- **Sleep at low battery** (Settings → *Notifications*, off by default): on battery at the chosen charge — a warning, then
  sleep a minute later.
- **Command on plug-in** (Settings → *Devices*, third column): a shell command run every time that device appears — e.g.
  `dockwatch mouse --dpi 800,1600` for a mouse, a backup script for a drive.
- **Quiet hours** (Settings → *Notifications*): no pop-ups and no plug sound in a chosen time range; events are still logged.

## Views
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
| `dockwatch mouse` | SinoWealth mouse state; with `--dpi`, `--stage`, `--poll`, `--colors`, `--restore` — change its settings |

Mouse settings, battery history and the connected devices with history:

<p><img src="docs/win-mouse.png" width="32%"> <img src="docs/win-battery.png" width="40%"> <img src="docs/win-devices.png" width="26%"></p>

## Install
```sh
git clone https://github.com/Watashik/DockWatch && cd DockWatch
./install.sh               # `dockwatch` command, menu entry and icon (per user, no root)
./install.sh --autostart   # same + start in the tray at login
sudo ./install-root.sh     # optional: allow blinking the ThinkPad lid dot
```
Arch/CachyOS: an AUR `PKGBUILD` is in `packaging/aur/` (or take the ready `.pkg.tar.zst` from the release).

**Windows 10/11 (preview):** download `DockWatch.exe` from the latest release (one file, no Python needed) or run
`pip install pyside6` and `python dockwatch.py`. Build it yourself with `powershell -File packaging/windows/build-exe.ps1`.
On Windows the data come from WMI, WinAPI and the registry without admin rights: USB devices with their port location
(bound with one click, “Where did you plug it in?”), battery and charge, monitors (HDMI/DP/VGA, name), Ethernet, Wi‑Fi,
which apps use the camera/microphone, CPU/RAM/disk for the x-ray, NVIDIA temperature, light/dark theme, wallpaper,
autostart. Not yet on Windows: fan/CPU temperatures without admin rights, keyboard backlight and status LEDs, safe removal,
dock detection by hubs, USB speeds.

**Packages** — every release on GitHub has:

| Distribution | File | Install |
|---|---|---|
| Debian 13+, Ubuntu 24.04+, Mint 22+, Pop!_OS | `dockwatch_*_all.deb` | `sudo apt install ./dockwatch_*_all.deb` |
| Fedora 40+, Nobara, Bazzite (layered) | `dockwatch-*.fc*.noarch.rpm` | `sudo dnf install ./dockwatch-*.rpm` |
| openSUSE Tumbleweed / Slowroll | `dockwatch-*.opensuse.noarch.rpm` | `sudo zypper install ./dockwatch-*.opensuse.noarch.rpm` |
| Arch, CachyOS, EndeavourOS, Manjaro | `dockwatch-*-any.pkg.tar.zst` | `sudo pacman -U dockwatch-*.pkg.tar.zst` |
| Any other x86_64 distro (Gentoo, Void, Alpine-glibc, NixOS with `appimage-run`, Slackware…) | `DockWatch-x86_64.AppImage` | `chmod +x DockWatch-x86_64.AppImage && ./DockWatch-x86_64.AppImage` |
| Windows 10/11 | `DockWatch-windows.zip` | unzip, run `DockWatch.exe` |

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

## Supported hardware
| Type | Model | Profile |
|---|---|---|
| Dock | Lenovo ThinkPad Ultra Docking Station (40AJ) | `profiles/docks/lenovo-thinkpad-ultra-dock-40aj.json` |
| Dock (draft) | Lenovo ThinkPad Pro Dock (40AH) | `profiles/docks/lenovo-thinkpad-pro-dock-40ah.json` |
| Dock (draft) | Lenovo ThinkPad Basic Dock (40AG) | `profiles/docks/lenovo-thinkpad-basic-dock-40ag.json` |
| Dock | Lenovo ThinkPad USB-C Dock Gen 2 (40AS) | `profiles/docks/lenovo-thinkpad-usb-c-dock-gen2-40as.json` |
| Dock | Lenovo ThinkPad Thunderbolt 3 Dock (40AC) | `profiles/docks/lenovo-thinkpad-thunderbolt-3-dock-40ac.json` |
| Dock | Dell WD19 (WD19S / DC / TB) | `profiles/docks/dell-wd19.json` |
| Dock | HP UltraSlim Docking Station (2013) | `profiles/docks/hp-ultraslim-dock-2013.json` |
| Laptop | Lenovo ThinkPad L14 Gen 1 | `profiles/laptops/lenovo-thinkpad-l14-gen1.json` |
| Laptop | Lenovo ThinkPad L14 Gen 2 (same sides as Gen 1) | `profiles/laptops/lenovo-thinkpad-l14-gen2.json` |
| Laptop | Lenovo IdeaPad Gaming 3 15ACH6 | `profiles/laptops/lenovo-ideapad-gaming-3-15ach6.json` |
| Laptop | HP EliteBook Folio 1040 G3 | `profiles/laptops/hp-elitebook-folio-1040-g3.json` |
| Laptop | Acer Nitro V 15 (ANV15-51) | `profiles/laptops/acer-nitro-v15-anv15-51.json` |
| Laptop | Lenovo ThinkPad X1 Carbon Gen 12 | `profiles/laptops/lenovo-thinkpad-x1-carbon-gen12.json` |
| Laptop | Lenovo ThinkPad T14 Gen 5 | `profiles/laptops/lenovo-thinkpad-t14-gen5.json` |
| Laptop | Lenovo ThinkPad E14 Gen 6 | `profiles/laptops/lenovo-thinkpad-e14-gen6.json` |
| Laptop | Lenovo Legion 5 16IRX9 | `profiles/laptops/lenovo-legion-5-16irx9.json` |
| Laptop | Dell XPS 13 9340 | `profiles/laptops/dell-xps-13-9340.json` |
| Laptop | ASUS ROG Zephyrus G14 (2024, GA403) | `profiles/laptops/asus-rog-zephyrus-g14-ga403.json` |
| Laptop | ASUS TUF Gaming A15 (FA507) | `profiles/laptops/asus-tuf-gaming-a15-fa507.json` |
| Laptop | HP EliteBook 840 G11 | `profiles/laptops/hp-elitebook-840-g11.json` |
| Laptop | Framework Laptop 13 | `profiles/laptops/framework-laptop-13.json` |
| Laptop | ASUS Vivobook 15 (X1504) | `profiles/laptops/asus-vivobook-15-x1504.json` |
| Laptop | Acer Aspire 5 (A515-58) | `profiles/laptops/acer-aspire-5-a515-58.json` |
| Laptop | Lenovo IdeaPad Slim 3 15 (2023) | `profiles/laptops/lenovo-ideapad-slim-3-15-2023.json` |
| Laptop | Lenovo LOQ 15IRH8 | `profiles/laptops/lenovo-loq-15irh8.json` |
| Laptop | HP Victus 15 (15-fb0) | `profiles/laptops/hp-victus-15-fb0.json` |
| Laptop | MSI Katana 15 (B13V) | `profiles/laptops/msi-katana-15-b13v.json` |
| Laptop | Acer Nitro 5 (AN515-58) | `profiles/laptops/acer-nitro-5-an515-58.json` |
| Laptop | ASUS Zenbook 14 OLED (UX3405) | `profiles/laptops/asus-zenbook-14-oled-ux3405.json` |
| Laptop | Dell Latitude 5440 | `profiles/laptops/dell-latitude-5440.json` |
| Laptop | HP OMEN 16 (2024, 16-wf1) | `profiles/laptops/hp-omen-16-wf1.json` |
| Laptop | HP Pavilion 15 (15-eg / 15-eh) | `profiles/laptops/hp-pavilion-15-eg-eh.json` |
| Laptop | Lenovo ThinkPad T480 (side dock: Ultra / Pro / Basic Dock) | `profiles/laptops/lenovo-thinkpad-t480.json` |
| Laptop | Lenovo ThinkPad T490 (side dock: Ultra / Pro / Basic Dock) | `profiles/laptops/lenovo-thinkpad-t490.json` |
| Laptop | Lenovo ThinkPad T14 Gen 1 / Gen 2 (side dock: Ultra / Pro / Basic Dock) | `profiles/laptops/lenovo-thinkpad-t14-gen1-gen2.json` |
| Laptop | Lenovo ThinkPad X280 (side dock: Ultra / Pro / Basic Dock) | `profiles/laptops/lenovo-thinkpad-x280.json` |
| Laptop | Lenovo IdeaPad Slim 5 14 Gen 9 | `profiles/laptops/lenovo-ideapad-slim-5-14-gen9.json` |
| Desktop | ECS H61H2-M2 (motherboard) | `profiles/laptops/ecs-h61h2-m2.json` |
| Laptop | anything else | auto layout (see *Any laptop* above) |
| Desktop | anything else | auto desktop layout (see *Desktop PCs* above) |

The newer models are laid out from the manufacturers' spec sheets and reviews (sources are listed inside each profile).
Only the ThinkPad L14 + 40AJ pair is verified on real hardware (`"verified": true`); for every other profile the window shows a compatibility warning next to its title until you calibrate it; the other laptops are laid out from photos and need
`dockwatch calibrate` once. Docks also warn when they do not fit the chosen laptop: side docks list their `connector` and compatible `laptops` (laptop profiles declare `dock_connector`), USB-C docks need a laptop with USB-C. *Draft* profiles are made from spec sheets and not verified on real hardware; they are only selectable manually in the menu until someone confirms them.

Docks are detected by the VID:PID of their internal USB hubs, laptops by DMI; both can be chosen manually in the menu.

All 30 laptops in the database, as the 3D view draws them (body colour, keyboard, ports on their sides):

![Laptops in the database](docs/laptops.png)

From behind, each model has its own lid — logo, finish and LEDs (ThinkPad red dot, ROG Slash strip, Nitro glow, TUF corners…):

![Laptop lids](docs/lids.jpg)

### Adding your dock or laptop
Profiles are plain JSON — copy an existing one:
- `match` — detection: `usb_hubs` (VID:PID of the dock's hubs, see `lsusb`) or `dmi` (substring of `/sys/class/dmi/id/product_version`).
- `groups` — physical sides; `row` + `w` put several on one line; `vents` draws a grille with sensors (`"sensors": {"temps": ["CPU"], "fans": [0]}` gives each grille its own — e.g. CPU on the left, `dGPU`/SSD on the right); `bezel` enables the camera/mic header.
- `ports` — connectors left→right: `kind` (`usb`, `usbc`, `hdmi`, `dp`, `minidp`, `microhdmi`, `vga`, `rj45`, `audio`,
  `dc`, `barrel`, `barrel_led`, `barrel_dot`, `card`, `sdslot`, `sim`, `smartcard`, `dockport`, `sidedock`, `lock`, `led`),
  `x` — centre as a fraction of the side width, `label`, optional `role` (`power`, `eth`, `dock`, `card`, `jack`, `usb_audio`),
  `label_docked`, `typec` (e.g. `port0`) and `drm` (e.g. `["HDMI-A-1"]`).
  LEDs: `"led": "power"` or `"charge"`, optional `"led_colors": {"low": "#ff3b30", "full": "#ffffff", "full_at": 90}`.
- `theme`, `brand` (header wordmark), `footer` — looks.
- `top` — how the laptop looks from above (top view), like the port layout: `size` in mm, `hinges`, `keyboard`
  (`x`/`y`/`w`/`h` as fractions, `layout`: `standard` or `numpad`, `fn_left`, `power_key`), `touchpad` (`w`, `under_u` or `x`),
  `trackpoint`, `buttons`, `power` and `fingerprint` positions, `logo`. Without it a template by size and brand is used.

Check it with `python tools/check_profiles.py` (also run by GitHub Actions on every push), then run `dockwatch calibrate` once. New profiles are welcome — open an issue with the **New dock / laptop profile** form
(photos of the sides + the archive from `dockwatch report`).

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

## License
MIT
