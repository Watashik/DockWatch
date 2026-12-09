# Supported hardware

[← back to README](../README.md)

| ThinkPad (IBM theme) | Light theme | Acer Nitro V 15 | HP EliteBook Folio 1040 G3 |
|---|---|---|---|
| ![IBM](theme-ibm.png) | ![Light](theme-light.png) | ![Nitro](theme-nitro.png) | ![HP](theme-hp.png) |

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
| Laptop | anything else | auto layout (see [Any laptop](FEATURES.md#any-laptop-any-dock--layouts-and-calibration)) |
| Desktop | anything else | auto desktop layout (see [Desktop PCs](FEATURES.md#any-laptop-any-dock--layouts-and-calibration)) |

The newer models are laid out from the manufacturers' spec sheets and reviews (sources are listed inside each profile).
Only the ThinkPad L14 + 40AJ pair is verified on real hardware (`"verified": true`); for every other profile the window shows a compatibility warning next to its title until you calibrate it; the other laptops are laid out from photos and need
`dockwatch calibrate` once. Docks also warn when they do not fit the chosen laptop: side docks list their `connector` and compatible `laptops` (laptop profiles declare `dock_connector`), USB-C docks need a laptop with USB-C. *Draft* profiles are made from spec sheets and not verified on real hardware; they are only selectable manually in the menu until someone confirms them.

Docks are detected by the VID:PID of their internal USB hubs, laptops by DMI; both can be chosen manually in the menu.

All 30 laptops in the database, as the 3D view draws them (body colour, keyboard, ports on their sides):

![Laptops in the database](laptops.png)

From behind, each model has its own lid — logo, finish and LEDs (ThinkPad red dot, ROG Slash strip, Nitro glow, TUF corners…):

![Laptop lids](lids.jpg)


## Adding your dock or laptop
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

