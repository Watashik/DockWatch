# DockWatch — all features

[← back to README](../README.md)

[Ports and devices](#ports-and-devices) · [Views: normal, top, 3D, x-ray](#views-normal-top-3d-x-ray) · [Power, battery and network](#power-battery-and-network) · [Mouse and other peripherals](#mouse-and-other-peripherals) · [Alerts](#alerts) · [Any laptop, any dock — layouts and calibration](#any-laptop-any-dock--layouts-and-calibration) · [Look and settings](#look-and-settings) · [Integrations](#integrations) · [Performance](#performance)

## Ports and devices

- Real port layout of the dock (rear panel) and the laptop sides; connectors glow red when in use.
- Per port: device name, USB speed, declared current, **disk read/write and network speed** with a one-minute sparkline,
  USB-C **Power Delivery** role and current, LAN speed and traffic.
- Phones: detects the USB mode (MTP file transfer, PTP, ADB, tethering, MIDI).
- SD card slot, 3.5 mm jack (headphones / headset), HDMI/DP/VGA monitors (name from EDID, resolution, refresh rate
  and scale from KDE / Hyprland / wlroots / X11).
- **Slow USB warning**: a USB 3 device that only got USB 2 speed (USB 2 port, bad cable or adapter) is marked ⚠.
- A USB-C that is also the dock connector is shown as USB-C when undocked and as the dock when docked.
- Right-click a port with a drive: **open** it or **safely remove** it.
- Right-click a drive: **Test speed** (real write/read MB/s, bypassing the cache). Menu → **Safely remove everything** before
  undocking. Right-click a monitor port: **brightness** over DDC/CI (needs `ddcutil` and access to `/dev/i2c-*`).
- "Don't forget your flash drive" reminder when you undock or close the lid with a drive still mounted.
- **Device history**: the Connected window (`Ctrl+D`) also lists devices seen before — when last and how many times
  (`~/.local/share/dockwatch/devices.json`); search works on both.
- **Command on plug-in** (Settings → *Devices*, third column): a shell command run every time that device appears — e.g.
  `dockwatch mouse --dpi 800,1600` for a mouse, a backup script for a drive.

## Views: normal, top, 3D, x-ray

- Settings button (⚙) in the bottom-right corner of the window, and next to it the **top view** button: the whole laptop
  from above with its keyboard (keys light up when pressed, layout-independent), ports on their real sides and the dock
  behind it; in this view the connected devices and the events open in separate windows (buttons with counters).
- **3D view** (cube button): the laptop in 3D with its real keyboard, ports on their real sides (busy ones glow), an opening lid
  with a live mini dashboard on the screen and the dock behind it. Drag to rotate (with inertia), wheel to zoom, Shift+wheel
  for the lid, double-click to reset, hover a port for its devices; keys light up as you press them. Pure QPainter — no OpenGL.
- **X-ray in 3D** (X): internals with live data — CPU temperature/load, RAM modules (from udev, no root) and usage, SSD usage,
  battery charge, the real cooling layout with a spinning fan. Put a top-view photo of your laptop's internals (rear at the top)
  at `~/.config/dockwatch/internals/<profile-id>.jpg` and the x-ray shows the photo with the live data on top.
  Profiles can also point to a public teardown photo (`"top": {"xray": {"url", "crop", "mirror", "cpu", "ram", "ssd",
  "battery", "fans"}}`) — it is downloaded on first use into `~/.config/dockwatch/internals/cache/` (never committed to the
  repository); IdeaPad Gaming 3 15ACH6 and Acer Nitro V 15 use LaptopMedia photos, EliteBook 1040 G3 a Notebookcheck one.
- Header: camera and microphones state (in use by which app, muted), F1/F4 mute LEDs, sound volume,
  battery level, wear and cycles, power profile, Wi‑Fi network, connected Bluetooth devices with battery.
- Temperatures (CPU/GPU/SSD, NVIDIA via `nvidia-smi`) and fan RPM under the vent grille, which glows as the laptop heats up;
  with two grilles each one can show its own chip (e.g. CPU on the left, GPU on the right).
- Status LEDs on the case (power, charging — with the real colours, e.g. red below 90 %, white when full).
- ThinkPad extra: blink the red dot on the lid when something is plugged in (needs a small udev rule).
- Plug animation on connect (experimental, off by default): the metal goes into the connector, the plug body stays
  outside and fades; also in the top view.
- Smooth glow when a port lights up, a short chime on plug/unplug (can be turned off).

## Power, battery and network

- **Battery window** (menu → *Battery…* or click the battery line): charge over the last day / week, time off AC (power cuts)
  shaded red with how long and how much charge they took, time left estimate, wear and cycles. The charge is logged once a
  minute (`~/.local/share/dockwatch/battery.csv`, 14 days). Alerts when the laptop goes on battery (with the time left) and
  when AC comes back (after how long, how much was spent).
- **Power saver on battery** (Settings, optional): when AC is lost the power profile switches to power-saver and goes back
  when AC returns.
- **Sleep at low battery** (Settings → *Notifications*, off by default): on battery at the chosen charge — a warning, then
  sleep a minute later.
- **Internet status**: "no internet" in the header when the network is up but the internet is not (router without power),
  notifications when it drops and comes back (with how long it was gone).
- Connection log (`~/.local/share/dockwatch/history.log`), start at login, power profile switching.

## Mouse and other peripherals

- **Wireless SinoWealth mice** (HATOR, Redragon and other `258a:002f` receivers): battery, charging, current DPI and polling rate
  next to the receiver and in the 3D label, low-battery alert. **Mouse settings** (menu → *Mouse…* or click the mouse under
  *Peripherals*): DPI stages (add/remove, 100–25600), the indicator colour of each stage, the current stage, the polling rate
  and the lighting (effect, brightness, speed, colours) are written into the mouse itself, the way the vendor app does it (read the settings block, change only those bytes, write it
  back, read again and compare). The original settings are saved before the first change — *Restore original* puts them back.
  Needs access to the receiver's hidraw node once:
  `printf '%s\n' 'KERNEL=="hidraw*", ATTRS{idVendor}=="258a", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-dockwatch-sinowealth.rules`
  then `sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw`. On Windows nothing is needed (hid.dll).
  `dockwatch mouse` prints the raw state; `dockwatch mouse --dpi 800,1600,3200 --stage 2 --poll 1000` (also `--colors`,
  `--restore`) changes it from the terminal.
- **Peripherals** in the normal view: mouse, keyboard, headphones and gamepads with battery bars — SinoWealth mice, Bluetooth
  devices and anything whose battery the kernel reports (Logitech via hid-logitech-hidpp, DualSense / Xbox pads, Wacom).
- Top view shows connected **Bluetooth devices** (headphones, mouse, keyboard, gamepad, phone) with their battery.
- **Header keys work**: click F1 / F4 to mute sound / microphone, the backlight key to cycle keyboard backlight levels.

## Alerts

- **Alerts** (Settings → *Notifications*: turn all notifications off — also from the tray menu — or choose which ones you get, incl. plug/unplug): running hot (threshold in Settings), charger connected but the battery is
  draining (weak adapter or cable), battery low, slow USB, laptop docked but the dock has no power, a device that keeps
  dropping out (3+ times in 2 minutes: bad cable, loose port, not enough power), an unpowered USB hub asking for more current
  than the port gives (500 mA USB 2 / 900 mA USB 3).
- **Quiet hours** (Settings → *Notifications*): no pop-ups and no plug sound in a chosen time range; events are still logged.

## Any laptop, any dock — layouts and calibration

- **Any laptop**: without a profile DockWatch builds a layout itself from `/sys` (USB / USB-C, HDMI, LAN, jack,
  card reader, camera) and picks the brand theme; `dockwatch make-profile` saves it as JSON to refine.
- **No calibration on most laptops**: USB-C ports are matched through the kernel's Type-C links, the rest by elimination
  and by the firmware's side info when it agrees with the layout; ports of a known model come from its profile. When a device
  lands in a port DockWatch does not know yet, the possible ports glow and it asks "Where did you plug it in?" — one click,
  remembered for good (Settings → Notifications to turn the question off). Classic calibration stays in the menu.
- **Unknown laptop**: DockWatch offers to download the laptop database once; if the model is not there, it suggests the Port
  builder, and menu → *Send this laptop's layout to the database* uploads the (automatic or your) layout as a GitHub issue.
- **Port builder** (menu → *Port builder*): pick a side, add connectors with buttons left to right as you see them, move,
  rename, delete — the main window updates live. *Share to the database* opens a ready GitHub issue with your layout and
  port bindings; menu → *Update laptop & dock database* downloads new profiles without updating the app.
- **Layout editor** (menu → *Edit layout*): drag ports along a side or to another side, right-click to change the type,
  rename, add or delete; saved to `~/.config/dockwatch/profiles`.
- **Desktop PCs**: detected by the chassis type — the window shows the motherboard's rear panel, the case front panel and
  the graphics card's outputs (known cards by PCI ID, otherwise DVI + HDMI + DP); monitors on the motherboard and on the card
  are told apart. On Linux the USB ports are placed on the rear/front panel and bound using the firmware's port locations
  (ACPI), no calibration. Profile example: `profiles/laptops/ecs-h61h2-m2.json` (`"desktop": true`).

## Look and settings

Screenshots in other languages: [українська](screenshot-uk.png) · [русский](screenshot-ru.png)


- **Themes**: ThinkPad (black, red), IBM (red/green/blue accents and the striped IBM logo), Light (white ports and keys),
  plus brand themes picked automatically: Lenovo, Legion, ASUS / ROG, Dell / Alienware, HP / OMEN, Acer / Nitro, MSI,
  Razer, Samsung, Huawei, Xiaomi, Gigabyte, Framework, Apple.
- Light/dark theme can follow the system (KDE, GNOME, Qt colour scheme).
- **Settings window**: language, theme, scale, sound, animations, options; rename ports; give your own names to devices
  (recognised by serial number — right-click a port → *Rename device*).
- **Settings in one file** (menu → Tools): save everything — bindings, names, your profiles, mouse backup, battery and
  device history — to a zip and restore it on a new install.
- **Keyboard**: `1` `2` `3` — normal / top / 3D view, `X` — x-ray, `Esc` — back, `Ctrl+,` settings, `Ctrl+D` connected devices, `Ctrl+B` battery, `Ctrl+M` mouse, `Ctrl+K` command palette (every menu item with search),
  `Ctrl+E` events, `Ctrl+S` save a picture, `F5` refresh now (any keyboard layout).

## Integrations

- **Plasma 6 panel widget**: dock icon with the number of busy ports, click for the list (installed by `install.sh`;
  right-click the panel → Add Widgets → DockWatch).
- **Waybar / Quickshell / other bars** (Hyprland, Sway, …): `dockwatch waybar` prints one JSON line on every change
  (`text`, `tooltip` with the list of devices and peripheral charge, `class` docked/busy/periph-low, `percentage`). Waybar config: `data/waybar-dockwatch.jsonc`;
  in Quickshell run it with a `Process` and parse each line.
- `dockwatch json` — machine-readable state for scripts and widgets.

## Performance

- **Light on resources**: hardware is polled in a background thread; PipeWire/PulseAudio state is cached until `pactl subscribe`
  reports a change, slow sensors are read every 2 s. While the window is hidden in the tray the full poll runs every 3 s
  (Settings → *Background polling*) and a ~1 ms watcher wakes it immediately when something is plugged in. The 3D view stops
  its idle rotation when the window is minimized or not focused.

## The windows

Mouse settings, battery history and connected devices with history:

<p><img src="win-mouse.png" width="32%"> <img src="win-battery.png" width="40%"> <img src="win-devices.png" width="26%"></p>
