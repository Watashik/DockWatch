# Changelog

## Unreleased

**Lighter in the tray**
- About **5× less CPU** in the tray (≈5 % → ≈1 % including helper processes on a ThinkPad L14): USB device details
  are read once per connection instead of ~350 sysfs files every poll, profiles are parsed only when a file changes,
  the camera is checked only while it is actually streaming (no scan of every process's open files), the power profile
  comes from sysfs, and `nmcli`/`bluetoothctl`/display-mode queries, the keyboard backlight and the SSD temperature are
  polled less often while the window is hidden. GUI timers wake 2×/s instead of 20×/s in the tray.
- About **half the memory**: `dockwatch` now starts through a small `launch.py` that imports the program (byte code from
  `__pycache__`) instead of running the 9600-line file directly, which left ~35 MB behind after parsing
  (tray 165 → 124 MB RSS, private memory 79 → 38 MB). Re-run `./install.sh` to switch an existing install.
- Hidden window: 3D textures, wallpaper and background images are released and the heap trimmed after a minute.
- Fixed slow memory growth in the tray (~0.3 MB a minute, ~20 MB over a long session): the tray icon and tooltip were
  set again on every poll, and the Plasma tray kept every copy; now they are set only when they change.

**New**
- **Devices that crash the dock**: plugging one into the dock gives an immediate warning to move it to a laptop port.
  Built in: the GameSir G7 Pro gamepad (wired, it stalls USB for 5 s and the dock's VIA VL820 hub goes down with
  everything on it). Dock profiles can list more with `"bad_devices"`.
- **Mouse lighting**: effect (steady, breathing in one or your own colours, rainbow, wave, tail, rave, random,
  per-zone colours or off), brightness, speed and colours, written into the mouse — in the mouse window and with
  `dockwatch mouse --light … --brightness … --speed … --light-colors …`.

## 0.8.2

**Fixed**
- The Arch package asked for `python-pyside6`; Arch calls it `pyside6`, so `pacman -U` refused to install it.
- Packages tested by installing them in Ubuntu, Debian, Fedora, openSUSE, Arch and Void containers: the `.deb` needs
  Debian 13+ / Ubuntu 25.04+ (Ubuntu 24.04, Mint 22 and Pop!_OS 24.04 have no PySide6 — use the AppImage).

**New**
- **Choosing a laptop or dock** is a window with real previews — the lid from behind, the whole laptop after half a second
  of hover (smooth cross-fade), docks with their real connectors — plus search by name or model, brand and property filters (side dock, gaming, thin, verified, fits my laptop…) and sorting.

## 0.8.1

**Packages for more distributions**
- Every release now also has an **openSUSE** rpm, an **Arch** package (`.pkg.tar.zst`, also for CachyOS, EndeavourOS,
  Manjaro, Artix) and a universal **AppImage** for any other x86_64 distribution.
- **NixOS**: `nix run github:Watashik/DockWatch` / `nix profile install github:Watashik/DockWatch` (flake in the repository).
- **Void**: an xbps-src template in `packaging/void/`; **Gentoo**: an ebuild for a local overlay in `packaging/gentoo/`.
- "Sleep at low battery" works without systemd too (elogind `loginctl suspend`, Void `zzz`).

## 0.8.0

**New**
- **Each laptop looks like itself in 3D**: the lid has the model's own logo and finish — the ThinkPad red dot that lights up,
  the X1 Carbon weave, the ROG Zephyrus G14 Slash LED strip, TUF corners and shield, Nitro red lines with a glowing logo,
  the MSI shield, the Victus "V", the Framework gear, Dell and HP round logos on brushed metal.
- **Keyboard backlight colour per model**: red on MSI Katana and Acer Nitro V, blue on IdeaPad Gaming 3, RGB zones on TUF,
  Legion and Nitro 5, white elsewhere. Profiles describe it with `top.lid` and `top.kbd_light`.
- **Real shapes**: each laptop has its own thickness (base and lid, from the official dimensions), a wedge that is thinner
  at the front and rounded corners — ultrabooks are thin and soft, gaming laptops thick and squarer (`top.body`).
  Legion 5 and LOQ have the rear port bump behind the hinges, with the back ports on it (`top.body.rear`).
- **Mouse settings for SinoWealth mice** (HATOR, Redragon…): DPI stages, indicator colours, current stage and polling rate
  are written into the mouse (Linux and Windows); the original settings are kept for *Restore original*.
- **Battery window**: charge history for a day / week with power cuts marked, time left, wear; alerts when the laptop goes on
  battery and when AC comes back.
- **Peripherals** section with battery bars (SinoWealth mice, Bluetooth, Logitech / gamepads / Wacom from the kernel).
- Click the F1 / F4 / backlight keys in the header to mute sound / microphone or change the keyboard backlight.
- Quiet hours for notifications.
- Save / restore all settings as one zip (Tools menu).
- "No internet" in the header and notifications when the internet drops / comes back.
- Optional: switch to the power-saver profile on battery and back on AC.
- Command on plug-in per device (Settings → Devices).
- Click the headphones under Peripherals to choose the sound output.
- Optional: put the laptop to sleep at a chosen charge on battery (warning first, sleep a minute later).
- **Command palette** (`Ctrl+K`): every menu item, submenus included, in one searchable list.
- **10 more laptops** (L14 Gen 2 and X280 too): ASUS Zenbook 14 OLED (UX3405), Dell Latitude 5440, HP OMEN 16 (2024), HP Pavilion 15, IdeaPad Slim 5 14 Gen 9, ThinkPad T480,
  T490 and T14 Gen 1 / Gen 2 (all three work with the ThinkPad Ultra / Pro / Basic side docks) — with their shape, lid and backlight.
- **Docks detected automatically**: ThinkPad USB-C Dock Gen 2 (40AS), Dell WD19 and the new ThinkPad Thunderbolt 3 Dock (40AC) —
  by their USB IDs from public hardware probes and Linux bug reports.
- Device history: the Connected window lists devices seen before, when last and how many times.
- Shortcuts `Ctrl+B` (battery) and `Ctrl+M` (mouse); `dockwatch mouse --dpi/--stage/--poll/--colors/--restore`.
- Tray tooltip and the Waybar module show peripheral charge; click the mouse label in 3D for its settings.
- Normal view: the port under the cursor is outlined, its tooltip lists what is plugged in.
- Windows, menus and tooltips follow the theme (dark, rounded, the brand accent); can be turned off in Settings.
- The menu is grouped (*Tools*, *View*); the Connected and Events windows have cards / a time column and search.

**Faster**
- 3D frame a little lighter: settings are read without copying the whole config several times a frame, object bounds are
  computed per face.

**Fixed**
- `pactl subscribe` outlived DockWatch when it was killed or crashed; dozens piled up and the sound server started refusing
  every program ("too many client connections"). It now exits together with DockWatch.
- Discord (and browsers) open the camera for 2–4 seconds every minute to list devices — that no longer shows up as
  "camera on / off" events: the camera counts as in use only when held open for more than 6 seconds.
- Long labels under ports (e.g. USB-C PD details) no longer run into the neighbouring port.

## 0.7.0

**New**
- **Windows version**: the same window, tray, 3D view and notifications, with data from WMI/WinAPI (no admin rights).
  Builds as `DockWatch-windows.zip` (onedir, starts in about 2 s).
- **Desktop PCs**: detected by the chassis type. The motherboard's rear panel is drawn like the real I/O shield (stacked
  ports), plus the case front panel and the graphics card outputs (known cards by PCI ID). Monitors on the motherboard and on
  the card are told apart. On Linux, USB ports are placed on the rear/front panel from the firmware's port locations.
- **3D tower** for desktop PCs: front panel with its ports and buttons, PSU, the I/O shield standing vertically on the back,
  expansion slots with the graphics card, cables from busy ports.
- **Peripherals in 3D** modelled after real devices: a full-size keyboard with the real layout and per-row lighting
  (HATOR Starfall), a mouse (HATOR Pulsar 2 Pro) and headphones chosen by name with colourways (Nothing Headphone (a)/(1),
  AirPods Max, Sony). Can be turned off in Settings.
- **Wireless SinoWealth mice** (HATOR, Redragon…): battery, charging, current DPI and polling rate on Linux and Windows,
  a Mouse window and a low-battery alert.
- **New alerts**: a device that keeps dropping out (bad cable / loose port / not enough power) and an unpowered USB hub
  asked for more current than the port gives.
- **16 more laptops**: ThinkPad X1 Carbon Gen 12, T14 Gen 5, E14 Gen 6, Dell XPS 13 9340, ASUS ROG Zephyrus G14 (2024),
  ASUS TUF Gaming A15, Lenovo Legion 5 16IRX9, Lenovo LOQ 15, HP EliteBook 840 G11, HP Victus 15, MSI Katana 15,
  Acer Nitro 5, Framework Laptop 13, ASUS Vivobook 15, Acer Aspire 5, Lenovo IdeaPad Slim 3 15 — each with its body colour in 3D.
- **Keyboard shortcuts**: `Ctrl+,` settings, `Ctrl+D` devices, `Ctrl+E` events, `Ctrl+S` picture, `F5` refresh.
- Settings: background polling interval, headphone colourway, peripherals in 3D.

**Faster and lighter**
- Hardware polling about 5× cheaper (PipeWire state cached until `pactl subscribe` reports a change, slow sensors every 2 s),
  first poll 570 → 220 ms, 3D frame ~39 → ~33 ms.
- Hidden in the tray: full poll every 3 s, while a ~1 ms watcher still notices plugging in instantly.
- The 3D view stops idle rotation when the window is minimized or not focused, and rotates at 10 fps when idle.

**More reliable**
- A damaged `config.json` is kept as `config.json.broken-<date>` instead of silently starting over; config writes are
  synced to disk and no longer read from disk on every frame.
- An error while drawing one frame no longer freezes the window.
- 3D texture cache limited to 64 MB.
- Tray icon appears even when the panel starts after DockWatch at login; without a tray, closing the window quits.
- Windows: PowerShell queries have a real timeout (no more freezes), faster USB query.

**Fixed**
- Entering 3D no longer spins the model wildly for a couple of seconds.
- On Windows the `1` `2` `3` view keys, `X` and the drawn keyboard in the top view did nothing.
- A laptop profile chosen on a machine whose firmware reports a desktop chassis was drawn as a PC.
