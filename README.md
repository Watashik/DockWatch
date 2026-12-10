# DockWatch

**A live map of your laptop's and dock's ports** — which connectors are in use, what is plugged in, how much power and
bandwidth it takes. ThinkPad style, Linux and Windows, українська · русский · English.

[![release](https://img.shields.io/github/v/release/Watashik/DockWatch)](https://github.com/Watashik/DockWatch/releases/latest)
[![check](https://github.com/Watashik/DockWatch/actions/workflows/check.yml/badge.svg)](https://github.com/Watashik/DockWatch/actions/workflows/check.yml)

![DockWatch](docs/screenshot.png)

| 3D view | Top view | Desktop PC |
|---|---|---|
| ![3D](docs/view-3d.png) | ![Top](docs/top-view.png) | ![Desktop](docs/desktop.png) |

## What it does

- **Every port at a glance** — the dock's rear panel and the laptop's sides as they really are; busy ports glow, each shows
  the device, USB speed, power draw, disk / network speed.
- **3D and top view** — your laptop modelled with its real keyboard, lid, ports and the dock; mouse, keyboard and headphones
  around it.
- **Battery and power cuts** — charge history with outages marked, time left, alerts when the power goes and comes back,
  optional power saver and sleep on battery.
- **Peripherals** — battery of mice, keyboards, headphones and gamepads; **settings of SinoWealth mice** (HATOR, Redragon:
  DPI stages, colours, polling rate) written straight into the mouse.
- **Alerts that matter** — slow USB, weak charger, overheating, a device that keeps dropping out, a forgotten flash drive.
- **Works with any laptop** — 30 models and 7 docks in the database, an automatic layout for the rest, no calibration on
  most machines.

All features, explained: **[docs/FEATURES.md](docs/FEATURES.md)** · What's new: **[CHANGELOG](CHANGELOG.md)**

## Download

Get the file for your system from the **[latest release](https://github.com/Watashik/DockWatch/releases/latest)**:

| System | File | Install |
|---|---|---|
| Debian 13+, Ubuntu 25.04+ | `.deb` | `sudo apt install ./dockwatch_*_all.deb` |
| Ubuntu 24.04, Mint 22, Pop!_OS 24.04 (no PySide6 in their repos) | `.AppImage` | see *Any other Linux* below |
| Fedora, Nobara | `.fc*.noarch.rpm` | `sudo dnf install ./dockwatch-*.rpm` |
| openSUSE | `.opensuse.noarch.rpm` | `sudo zypper install ./dockwatch-*.opensuse.noarch.rpm` |
| Arch, CachyOS, EndeavourOS, Manjaro, Artix | `.pkg.tar.zst` | `sudo pacman -U dockwatch-*.pkg.tar.zst` |
| NixOS / Nix | — | `nix run github:Watashik/DockWatch` |
| Void, Gentoo | — | template / ebuild in [`packaging/`](packaging) |
| Any other Linux | `.AppImage` | `chmod +x DockWatch-x86_64.AppImage && ./DockWatch-x86_64.AppImage` |
| Windows 10 / 11 | `.zip` | unzip, run `DockWatch.exe` |

Or run it from source (Python 3 + PySide6):

```sh
git clone https://github.com/Watashik/DockWatch && cd DockWatch
./install.sh --autostart      # command, menu entry, start in the tray at login — no root
```

A setup wizard on the first start asks for the language, theme, laptop and dock.

## Supported hardware

30 laptops (ThinkPad, IdeaPad, Legion, LOQ, Dell XPS / Latitude, HP EliteBook / Pavilion / Victus / OMEN, ASUS ROG / TUF /
Zenbook / Vivobook, Acer Nitro / Aspire, MSI, Framework), desktop PCs, and docks — ThinkPad Ultra / Pro / Basic, USB-C Dock
Gen 2, Thunderbolt 3 Dock, Dell WD19. Full list, gallery and how to add yours: **[docs/HARDWARE.md](docs/HARDWARE.md)**.

## More

- [Commands, platform notes, plugins, config](docs/ADVANCED.md)
- Questions and new laptop profiles: [issues](https://github.com/Watashik/DockWatch/issues)

MIT license. ThinkPad, Lenovo and IBM logos are trademarks of their owners and are not shipped with the project.
