#!/usr/bin/env python3
"""dockwatch — live port map of a docking station and laptop, ThinkPad style.

  dockwatch            app: window + tray icon; closing the window keeps it in the tray (default)
  dockwatch tray       start hidden in the tray (for autostart)
  dockwatch gui        window only, no tray
  dockwatch tui        the same in a terminal (curses); q — quit, c — calibrate
  dockwatch dump       current state as text
  dockwatch calibrate  bind system USB ports to physical connectors (plug a flash drive into each)
  --lang uk|ru|en      interface language (default: from config, then $LANG)

Docks and laptops are described by JSON profiles in profiles/ — add your model there.
Only /sys is read, no root needed. PySide6 is required for tray/gui.
User config: ~/.config/dockwatch/config.json
"""
import argparse
import copy
import glob
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
# чем перезапускать себя: launch.py (через import — меньше памяти, см. его описание), иначе сам файл
ENTRY = os.path.join(HERE, "launch.py") if os.path.exists(os.path.join(HERE, "launch.py")) else os.path.realpath(__file__)
VERSION = "0.8.2"
REPO = "Watashik/DockWatch"
IS_WIN = sys.platform == "win32"
WIN_FAST = {"on": False}  # Windows: первый снимок без медленных запросов (окно открывается сразу)
if IS_WIN:  # Windows по умолчанию читает/пишет текст в cp1252 — у нас везде UTF-8 (профили, конфиг, вывод)
    import builtins as _bi
    _open0 = _bi.open

    def _open_utf8(file, mode="r", *a, **kw):
        if "b" not in mode and "encoding" not in kw and not (len(a) >= 2 and a[1]):
            kw["encoding"] = "utf-8"
        return _open0(file, mode, *a, **kw)
    _bi.open = _open_utf8
    for _st in (sys.stdout, sys.stderr):
        try:
            _st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def user_tag():
    """Уникальный суффикс пользователя для сокетов/временных файлов (os.getuid есть только в Unix)."""
    if hasattr(os, "getuid"):
        return str(os.getuid())
    import getpass
    return re.sub(r"\W", "_", getpass.getuser())


def open_path(target):
    """Открыть файл/папку/ссылку системной программой."""
    try:
        if IS_WIN:
            os.startfile(target)  # noqa: S606 — штатный способ Windows
        else:
            open_path(target)
    except OSError:
        pass
PROFILES = os.path.join(HERE, "profiles")
CONFIG_DIR = os.path.expanduser("~/.config/dockwatch")
CONFIG = os.path.join(CONFIG_DIR, "config.json")
OLD_CONFIG = os.path.join(CONFIG_DIR, "ports.json")
LANGS = ("uk", "ru", "en")

# ---------------------------------------------------------------- translations
TR = {
    "docked": {"uk": "у доці", "ru": "в доке", "en": "docked"},
    "undocked": {"uk": "не в доці", "ru": "не в доке", "en": "not docked"},
    "busy": {"uk": "зайнято {n} з {m}", "ru": "занято {n} из {m}", "en": "{n} of {m} in use"},
    "connected": {"uk": "Підключено", "ru": "Подключено", "en": "Connected"},
    "events": {"uk": "Події", "ru": "События", "en": "Events"},
    "nothing": {"uk": "нічого не підключено", "ru": "ничего не подключено", "en": "nothing connected"},
    "quiet": {"uk": "поки тихо", "ru": "пока тихо", "en": "all quiet"},
    "free": {"uk": "вільно", "ru": "свободно", "en": "free"},
    "audio": {"uk": "Аудіо", "ru": "Аудио", "en": "Audio"},
    "power": {"uk": "Живлення", "ru": "Питание", "en": "Power"},
    "card": {"uk": "Картка", "ru": "Карта", "en": "Card"},
    "dock": {"uk": "Док", "ru": "Док", "en": "Dock"},
    "laptop": {"uk": "Ноутбук", "ru": "Ноутбук", "en": "Laptop"},
    "on_dock": {"uk": "док", "ru": "док", "en": "dock"},
    "on_laptop": {"uk": "ноутбук", "ru": "ноутбук", "en": "laptop"},
    "on_pc": {"uk": "ПК", "ru": "ПК", "en": "PC"},
    "monitor": {"uk": "монітор", "ru": "монитор", "en": "monitor"},
    "no_edid": {"uk": "без EDID", "ru": "без EDID", "en": "no EDID"},
    "in_dock": {"uk": "🔗 ноутбук стоїть у доці", "ru": "🔗 ноутбук стоит в доке", "en": "🔗 laptop is docked"},
    "eth_item": {"uk": "🌐 {s} Мбіт/с · ↓{rx} ↑{tx}", "ru": "🌐 {s} Мбит/с · ↓{rx} ↑{tx}", "en": "🌐 {s} Mbit/s · ↓{rx} ↑{tx}"},
    "ac_only": {"uk": "живлення від мережі (без батареї)", "ru": "питание от сети (без батареи)", "en": "mains power (no battery)"},
    "bat_item": {"uk": "⚡ батарея {p}% · {st} · {w} Вт", "ru": "⚡ батарея {p}% · {st} · {w} Вт", "en": "⚡ battery {p}% · {st} · {w} W"},
    "bat_head": {"uk": "🔋 {p}% · {st}", "ru": "🔋 {p}% · {st}", "en": "🔋 {p}% · {st}"},
    "W": {"uk": "Вт", "ru": "Вт", "en": "W"},
    "Charging": {"uk": "заряджається", "ru": "заряжается", "en": "charging"},
    "Discharging": {"uk": "розряджається", "ru": "разряжается", "en": "discharging"},
    "Full": {"uk": "повна", "ru": "полная", "en": "full"},
    "Not charging": {"uk": "не заряджається", "ru": "не заряжается", "en": "not charging"},
    "ev_docked": {"uk": "🔗 Ноутбук у доці", "ru": "🔗 Ноутбук в доке", "en": "🔗 Laptop docked"},
    "ev_undocked": {"uk": "⛓️‍💥 Ноутбук знято з дока", "ru": "⛓️‍💥 Ноутбук снят с дока", "en": "⛓️‍💥 Laptop undocked"},
    "ev_on": {"uk": "підключено", "ru": "подключено", "en": "connected"},
    "ev_off": {"uk": "відключено", "ru": "отключено", "en": "disconnected"},
    "loose_hint": {"uk": "Не прив'язано до роз'єму (dockwatch calibrate):", "ru": "Не привязано к разъёму (dockwatch calibrate):",
                   "en": "Not bound to a connector (dockwatch calibrate):"},
    "m_show": {"uk": "Схема", "ru": "Схема", "en": "Port map"},
    "m_tui": {"uk": "Відкрити в терміналі", "ru": "Открыть в терминале", "en": "Open in terminal"},
    "m_lang": {"uk": "Мова", "ru": "Язык", "en": "Language"},
    "m_quit": {"uk": "Вийти", "ru": "Выход", "en": "Quit"},
    "tui_foot": {"uk": "q — вихід · c — калібрування", "ru": "q — выход · c — калибровка", "en": "q — quit · c — calibrate"},
    "need_qt": {"uk": "Потрібен PySide6: sudo pacman -S pyside6   (або: dockwatch tui)",
                "ru": "Нужен PySide6: sudo pacman -S pyside6   (или: dockwatch tui)",
                "en": "PySide6 is required: pip install PySide6   (or: dockwatch tui)"},
    "cal_intro": {
        "uk": "Калібрування роз'ємів. Потрібна флешка (краще USB 3).\nДля кожного роз'єму: вийми флешку → Enter → встав у названий роз'єм → зачекай пару секунд.\n"
              "s — пропустити, q — закінчити. Порти дока калібруються, лише коли ноутбук у доці й док живиться.\n",
        "ru": "Калибровка разъёмов. Нужна флешка (лучше USB 3).\nДля каждого разъёма: вытащи флешку → Enter → воткни в названный разъём → подожди пару секунд.\n"
              "s — пропустить, q — закончить. Порты дока калибруются, только когда ноутбук в доке и у дока есть питание.\n",
        "en": "Connector calibration. You need a flash drive (USB 3 preferred).\nFor each connector: unplug the drive → Enter → plug it into the named connector → wait a couple of seconds.\n"
              "s — skip, q — finish. Dock ports can be calibrated only while docked and the dock is powered.\n"},
    "cal_ask": {"uk": "[{g} → {p}] флешку вийняв? Enter / s / q: ", "ru": "[{g} → {p}] флешку вытащил? Enter / s / q: ",
                "en": "[{g} → {p}] drive unplugged? Enter / s / q: "},
    "cal_plug": {"uk": "  тепер встав… ", "ru": "  теперь воткни… ", "en": "  now plug it in… "},
    "cal_none": {"uk": "нічого не з'явилось, пропускаю", "ru": "ничего не появилось, пропускаю", "en": "nothing appeared, skipping"},
    "cal_video": {"uk": "\nВідеовиходи: підключи монітор у роз'єм і напиши його id ({ids}). Enter — закінчити.",
                  "ru": "\nВидеовыходы: подключи монитор в разъём и напиши его id ({ids}). Enter — закончить.",
                  "en": "\nVideo outputs: connect a monitor and type the connector id ({ids}). Enter — finish."},
    "cal_vask": {"uk": "  зараз підключено: {c}. Який це роз'єм? ", "ru": "  сейчас подключено: {c}. Какой это разъём? ",
                 "en": "  currently connected: {c}. Which connector is it? "},
    "cal_saved": {"uk": "\nЗбережено: {f}", "ru": "\nСохранено: {f}", "en": "\nSaved: {f}"},
    "nothing_short": {"uk": "нічого", "ru": "ничего", "en": "nothing"},
    "m_stats": {"uk": "Показувати споживання й навантаження", "ru": "Показывать потребление и нагрузку", "en": "Show power & load"},
    "m_hidedock": {"uk": "Ховати док, коли він неактивний", "ru": "Скрывать док, когда он неактивен", "en": "Hide the dock when inactive"},
    "m_laptop": {"uk": "Ноутбук", "ru": "Ноутбук", "en": "Laptop"},
    "m_dock": {"uk": "Док-станція", "ru": "Док-станция", "en": "Docking station"},
    "auto": {"uk": "Авто ({x})", "ru": "Авто ({x})", "en": "Auto ({x})"},
    "not_found": {"uk": "не визначено", "ru": "не определено", "en": "not detected"},
    "no_dock": {"uk": "Без дока", "ru": "Без дока", "en": "No dock"},
    "per_s": {"uk": "/с", "ru": "/с", "en": "/s"},
    "mode_mtp": {"uk": "передача файлів (MTP)", "ru": "передача файлов (MTP)", "en": "file transfer (MTP)"},
    "mode_ptp": {"uk": "передача фото (PTP)", "ru": "передача фото (PTP)", "en": "photo transfer (PTP)"},
    "mode_adb": {"uk": "налагодження (ADB)", "ru": "отладка (ADB)", "en": "debugging (ADB)"},
    "mode_tether": {"uk": "USB-модем", "ru": "USB-модем", "en": "USB tethering"},
    "mode_midi": {"uk": "MIDI", "ru": "MIDI", "en": "MIDI"},
    "pd_source": {"uk": "🔌 віддає живлення · {mode} · до {a} A", "ru": "🔌 отдаёт питание · {mode} · до {a} A",
                  "en": "🔌 supplying power · {mode} · up to {a} A"},
    "pd_sink": {"uk": "🔌 заряджається · {mode} · {w}", "ru": "🔌 заряжается · {mode} · {w}", "en": "🔌 charging · {mode} · {w}"},
    "rpm": {"uk": "об/хв", "ru": "об/мин", "en": "RPM"},
    "fan_off": {"uk": "вентилятор стоїть", "ru": "вентилятор стоит", "en": "fan stopped"},
    "mic": {"uk": "Мікрофон", "ru": "Микрофон", "en": "Microphone"},
    "cam": {"uk": "Камера", "ru": "Камера", "en": "Camera"},
    "spk": {"uk": "Звук", "ru": "Звук", "en": "Sound"},
    "muted": {"uk": "вимкнено", "ru": "выключен", "en": "muted"},
    "on": {"uk": "увімкнено", "ru": "включён", "en": "on"},
    "recording": {"uk": "пише: {x}", "ru": "пишет: {x}", "en": "recording: {x}"},
    "cam_free": {"uk": "не використовується", "ru": "не используется", "en": "not in use"},
    "cam_busy": {"uk": "увімкнена: {x}", "ru": "включена: {x}", "en": "in use: {x}"},
    "cam_none": {"uk": "немає", "ru": "нет", "en": "none"},
    "shutter": {"uk": "шторка ThinkShutter системою не визначається", "ru": "шторка ThinkShutter системой не определяется",
                "en": "the ThinkShutter cover is not visible to the OS"},
    "bezel": {"uk": "рамка екрана", "ru": "рамка экрана", "en": "display bezel"},
    "headphones": {"uk": "🎧 навушники", "ru": "🎧 наушники", "en": "🎧 headphones"},
    "headset": {"uk": "🎧 гарнітура (з мікрофоном)", "ru": "🎧 гарнитура (с микрофоном)", "en": "🎧 headset (with mic)"},
    "sd_card": {"uk": "💾 картка {size}", "ru": "💾 карта {size}", "en": "💾 card {size}"},
    "off": {"uk": "вимкнено", "ru": "выключен", "en": "off"},
    "eject": {"uk": "⏏ Безпечно вийняти", "ru": "⏏ Безопасно извлечь", "en": "⏏ Safely remove"},
    "open_files": {"uk": "📂 Відкрити у файловому менеджері", "ru": "📂 Открыть в файловом менеджере", "en": "📂 Open in file manager"},
    "ejected": {"uk": "⏏ {x}: можна виймати", "ru": "⏏ {x}: можно вынимать", "en": "⏏ {x}: safe to remove"},
    "eject_fail": {"uk": "Не вдалося вийняти {x}: {e}", "ru": "Не удалось извлечь {x}: {e}", "en": "Could not remove {x}: {e}"},
    "forgot": {"uk": "⚠️ Не забудь: ще підключено {x}", "ru": "⚠️ Не забудь: ещё подключено {x}", "en": "⚠️ Don't forget: {x} is still mounted"},
    "m_autostart": {"uk": "Запускати при вході в систему", "ru": "Запускать при входе в систему", "en": "Start at login"},
    "m_history": {"uk": "Журнал підключень", "ru": "Журнал подключений", "en": "Connection log"},
    "m_lid": {"uk": "Блимати точкою на кришці при подіях", "ru": "Мигать точкой на крышке при событиях", "en": "Blink the lid dot on events"},
    "m_lid_on": {"uk": "Точка на кришці горить постійно", "ru": "Точка на крышке горит постоянно", "en": "Keep the lid dot lit"},
    "m_lid_na": {"uk": "Точка на кришці: потрібне правило udev (install-root.sh)", "ru": "Точка на крышке: нужно правило udev (install-root.sh)",
                 "en": "Lid dot: needs the udev rule (install-root.sh)"},
    "m_profile": {"uk": "Профіль живлення", "ru": "Профиль питания", "en": "Power profile"},
    "power-saver": {"uk": "Енергозбереження", "ru": "Энергосбережение", "en": "Power saver"},
    "balanced": {"uk": "Збалансований", "ru": "Сбалансированный", "en": "Balanced"},
    "performance": {"uk": "Продуктивність", "ru": "Производительность", "en": "Performance"},
    "bat_health": {"uk": "знос {w}% · {c} циклів", "ru": "износ {w}% · {c} циклов", "en": "wear {w}% · {c} cycles"},
    "bt_bat": {"uk": "{n} {b}%", "ru": "{n} {b}%", "en": "{n} {b}%"},
    "m_settings": {"uk": "Налаштування…", "ru": "Настройки…", "en": "Settings…"},
    "rename_dev": {"uk": "✏️ Перейменувати пристрій…", "ru": "✏️ Переименовать устройство…", "en": "✏️ Rename device…"},
    "rename_port": {"uk": "✏️ Перейменувати порт…", "ru": "✏️ Переименовать порт…", "en": "✏️ Rename port…"},
    "new_name": {"uk": "Нова назва (порожньо — як було):", "ru": "Новое название (пусто — как было):", "en": "New name (empty — default):"},
    "s_general": {"uk": "Загальні", "ru": "Общие", "en": "General"},
    "s_ports": {"uk": "Порти", "ru": "Порты", "en": "Ports"},
    "s_devices": {"uk": "Пристрої", "ru": "Устройства", "en": "Devices"},
    "s_theme": {"uk": "Тема", "ru": "Тема", "en": "Theme"},
    "s_scale": {"uk": "Масштаб", "ru": "Масштаб", "en": "Scale"},
    "s_sound": {"uk": "Звук при підключенні", "ru": "Звук при подключении", "en": "Sound on plug/unplug"},
    "s_anim": {"uk": "Анімації", "ru": "Анимации", "en": "Animations"},
    "s_periph3d": {"uk": "Периферія в 3D (клавіатура, миша, навушники)", "ru": "Периферия в 3D (клавиатура, мышь, наушники)",
                   "en": "Peripherals in 3D (keyboard, mouse, headphones)"},
    "s_idle_poll": {"uk": "Опитування у фоні", "ru": "Опрос в фоне", "en": "Background polling"},
    "s_idle_poll_hint": {"uk": "коли вікно сховане в трей; підключення помітні одразу в будь-якому разі",
                         "ru": "когда окно спрятано в трей; подключения заметны сразу в любом случае",
                         "en": "while the window is hidden in the tray; plugging in is noticed instantly anyway"},
    "s_every_s": {"uk": "кожні {n} с", "ru": "каждые {n} с", "en": "every {n} s"},
    "s_port": {"uk": "Порт", "ru": "Порт", "en": "Port"},
    "s_name": {"uk": "Назва", "ru": "Название", "en": "Name"},
    "s_device": {"uk": "Пристрій", "ru": "Устройство", "en": "Device"},
    "s_my_name": {"uk": "Моя назва", "ru": "Моё название", "en": "My name"},
    "s_hint_dev": {"uk": "Пристрої впізнаються за серійним номером. Порожня назва — заводська.",
                   "ru": "Устройства узнаются по серийному номеру. Пустое название — заводское.",
                   "en": "Devices are recognised by serial number. Empty name — factory name."},
    "theme_thinkpad": {"uk": "ThinkPad (чорна)", "ru": "ThinkPad (чёрная)", "en": "ThinkPad (black)"},
    "theme_ibm": {"uk": "IBM (червоний, синій, зелений)", "ru": "IBM (красный, синий, зелёный)", "en": "IBM (red, blue, green)"},
    "theme_nitro": {"uk": "Acer Nitro (чорна, блакитно-фіолетова)", "ru": "Acer Nitro (чёрная, сине-фиолетовая)", "en": "Acer Nitro (black, blue-violet)"},
    **{f"theme_{k}": {"uk": v, "ru": v, "en": v} for k, v in (
        ("legion", "Lenovo Legion"), ("lenovo", "Lenovo"), ("rog", "ASUS ROG"), ("asus", "ASUS"), ("alienware", "Alienware"),
        ("omen", "HP OMEN"), ("acer", "Acer"), ("msi", "MSI"), ("razer", "Razer"), ("gigabyte", "Gigabyte / AORUS"),
        ("generic", "Universal"), ("dell", "Dell"), ("framework", "Framework"), ("samsung", "Samsung"), ("huawei", "Huawei"),
        ("xiaomi", "Xiaomi"), ("apple", "Apple"))},
    "theme_hp": {"uk": "HP (алюміній, блакитний)", "ru": "HP (алюминий, голубой)", "en": "HP (aluminium, blue)"},
    "theme_auto": {"uk": "Авто (за ноутбуком)", "ru": "Авто (по ноутбуку)", "en": "Auto (by laptop)"},
    "theme_light": {"uk": "Світла", "ru": "Светлая", "en": "Light"},
    "close": {"uk": "Закрити", "ru": "Закрыть", "en": "Close"},
    "kbd": {"uk": "Підсвітка клавіатури", "ru": "Подсветка клавиатуры", "en": "Keyboard backlight"},
    "kbd_off": {"uk": "вимкнена", "ru": "выключена", "en": "off"},
    "dock_audio_out": {"uk": "🎧 звук іде через док", "ru": "🎧 звук идёт через док", "en": "🎧 sound goes through the dock"},
    "playing": {"uk": "грає", "ru": "играет", "en": "playing"},
    "m_edit": {"uk": "✏️ Редагувати схему", "ru": "✏️ Редактировать схему", "en": "✏️ Edit layout"},
    "m_edit_done": {"uk": "✔ Готово (зберегти схему)", "ru": "✔ Готово (сохранить схему)", "en": "✔ Done (save layout)"},
    "m_edit_reset": {"uk": "↺ Скинути мої зміни схеми", "ru": "↺ Сбросить мои изменения схемы", "en": "↺ Reset my layout changes"},
    "edit_hint": {"uk": "Режим редагування: тягніть порти мишею (і між боками) · ПКМ по порту — тип, назва, видалити · ПКМ по корпусу — додати порт",
                  "ru": "Режим редактирования: тяните порты мышью (и между боками) · ПКМ по порту — тип, название, удалить · ПКМ по корпусу — добавить порт",
                  "en": "Edit mode: drag ports (also between sides) · right-click a port — type, name, delete · right-click a side — add a port"},
    "e_kind": {"uk": "Тип роз'єму", "ru": "Тип разъёма", "en": "Connector type"},
    "e_add": {"uk": "➕ Додати порт", "ru": "➕ Добавить порт", "en": "➕ Add port"},
    "e_del": {"uk": "🗑 Видалити порт", "ru": "🗑 Удалить порт", "en": "🗑 Delete port"},
    "e_label": {"uk": "Назва порту:", "ru": "Название порта:", "en": "Port name:"},
    "dock_hidden": {"uk": "док прихований (неактивний)", "ru": "док скрыт (неактивен)", "en": "dock hidden (inactive)"},
    "compat_draft": {"uk": "⚠ чернетка: за описом або фото, не перевірено на справжньому залізі",
                     "ru": "⚠ черновик: по описанию или фото, не проверено на настоящем железе",
                     "en": "⚠ draft: from specs or photos, not verified on real hardware"},
    "compat_photo": {"uk": "⚠ схема за фото — порти можуть не збігатися, пройдіть калібрування",
                     "ru": "⚠ схема по фото — порты могут не совпадать, пройдите калибровку",
                     "en": "⚠ laid out from photos — ports may not match, run calibration"},
    "compat_auto": {"uk": "⚠ автоматична схема — розташування приблизне, можна виправити в редакторі",
                    "ru": "⚠ автоматическая схема — расположение примерное, можно поправить в редакторе",
                    "en": "⚠ automatic layout — positions are approximate, fix them in the editor"},
    "compat_dock_no": {"uk": "⚠ не підходить до цього ноутбука: у нього немає потрібного роз'єму дока",
                       "ru": "⚠ не подходит к этому ноутбуку: у него нет подходящего разъёма дока",
                       "en": "⚠ does not fit this laptop: it has no matching dock connector"},
    "compat_dock_maybe": {"uk": "⚠ може не підходити до цього ноутбука — підходять: {x}",
                          "ru": "⚠ может не подходить к этому ноутбуку — подходят: {x}",
                          "en": "⚠ may not fit this laptop — works with: {x}"},
    "compat_nousbc": {"uk": "⚠ док під'єднується по USB-C, а в цього ноутбука USB-C немає",
                      "ru": "⚠ док подключается по USB-C, а у этого ноутбука нет USB-C",
                      "en": "⚠ this dock connects over USB-C, but this laptop has no USB-C"},
    "m_wizard": {"uk": "🧭 Майстер налаштування", "ru": "🧭 Мастер настройки", "en": "🧭 Setup wizard"},
    "wz_title": {"uk": "DockWatch — перший запуск", "ru": "DockWatch — первый запуск", "en": "DockWatch — first run"},
    "wz_hello": {"uk": "Вітаю! Кілька кроків — і схема портів буде як на вашому ноутбуці.",
                 "ru": "Привет! Несколько шагов — и схема портов будет как на вашем ноутбуке.",
                 "en": "Hi! A few steps and the port map will match your laptop."},
    "wz_look": {"uk": "Вигляд", "ru": "Внешний вид", "en": "Look"},
    "wz_hw": {"uk": "Ваше залізо", "ru": "Ваше железо", "en": "Your hardware"},
    "wz_hw_sub": {"uk": "Знайдено автоматично. Якщо неправильно — виберіть зі списку.",
                  "ru": "Найдено автоматически. Если неверно — выберите из списка.",
                  "en": "Detected automatically. If it is wrong, pick from the list."},
    "wz_done": {"uk": "Готово", "ru": "Готово", "en": "Done"},
    "wz_cal": {"uk": "Одразу відкалібрувати USB-порти (вставляти будь-що по черзі)",
               "ru": "Сразу откалибровать USB-порты (вставлять что угодно по очереди)",
               "en": "Calibrate USB ports now (plug anything in, one by one)"},
    "wz_buttons": {"uk": "Далі|Назад|Готово|Скасувати", "ru": "Далее|Назад|Готово|Отмена", "en": "Next|Back|Finish|Cancel"},
    "wz_auto": {"uk": "Авто: {x}", "ru": "Авто: {x}", "en": "Auto: {x}"},
    "wz_nodock": {"uk": "Без дока", "ru": "Без дока", "en": "No dock"},
    "s_notif": {"uk": "Сповіщення", "ru": "Уведомления", "en": "Notifications"},
    "s_notif_all": {"uk": "Показувати сповіщення", "ru": "Показывать уведомления", "en": "Show notifications"},
    "n_plug": {"uk": "Під'єднання й від'єднання пристроїв", "ru": "Подключение и отключение устройств", "en": "Devices plugged in / out"},
    "n_temp": {"uk": "Перегрів", "ru": "Перегрев", "en": "Running hot"},
    "n_charge": {"uk": "Зарядка під'єднана, а батарея сідає", "ru": "Зарядка подключена, а батарея садится",
                 "en": "Charger connected but battery draining"},
    "n_battery": {"uk": "Низький заряд батареї", "ru": "Низкий заряд батареи", "en": "Low battery"},
    "n_slow_usb": {"uk": "Повільний USB (USB 3 як USB 2)", "ru": "Медленный USB (USB 3 как USB 2)", "en": "Slow USB (USB 3 at USB 2 speed)"},
    "n_unstable": {"uk": "Нестабільне підключення (пристрій відпадає)", "ru": "Нестабильное подключение (устройство отваливается)",
                   "en": "Unstable connection (device keeps dropping)"},
    "al_unstable": {"uk": "⚠ {x} відпадає: {n}× за 2 хв — схоже на поганий кабель, розхитаний порт або брак живлення",
                    "ru": "⚠ {x} отваливается: {n}× за 2 мин — похоже на плохой кабель, разболтанный порт или нехватку питания",
                    "en": "⚠ {x} keeps dropping: {n}× in 2 min — likely a bad cable, a loose port or not enough power"},
    "al_mouse_bat": {"uk": "🪫 {x}: заряд {p}% — час поставити на зарядку", "ru": "🪫 {x}: заряд {p}% — пора поставить на зарядку",
                     "en": "🪫 {x}: battery {p}% — time to charge it"},
    "hz": {"uk": "Гц", "ru": "Гц", "en": "Hz"},
    "s_hs_color": {"uk": "Колір навушників {x}", "ru": "Цвет наушников {x}", "en": "Colour of {x}"},
    "m_mouse": {"uk": "Миша…", "ru": "Мышь…", "en": "Mouse…"},
    "mouse_none": {"uk": "Мишу не знайдено", "ru": "Мышь не найдена", "en": "No mouse found"},
    "mouse_off": {"uk": "Миша вимкнена або спить — поворушіть нею", "ru": "Мышь выключена или спит — пошевелите ею",
                  "en": "The mouse is off or asleep — move it"},
    "mouse_perm": {"uk": "Немає доступу до приймача. Один раз виконайте (README → Wireless SinoWealth mice):\n"
                         "printf '%s\\n' 'KERNEL==\"hidraw*\", ATTRS{idVendor}==\"258a\", TAG+=\"uaccess\"' | sudo tee /etc/udev/rules.d/70-dockwatch-sinowealth.rules",
                   "ru": "Нет доступа к приёмнику. Один раз выполните (README → Wireless SinoWealth mice):\n"
                         "printf '%s\\n' 'KERNEL==\"hidraw*\", ATTRS{idVendor}==\"258a\", TAG+=\"uaccess\"' | sudo tee /etc/udev/rules.d/70-dockwatch-sinowealth.rules",
                   "en": "No access to the receiver. Run once (README → Wireless SinoWealth mice):\n"
                         "printf '%s\\n' 'KERNEL==\"hidraw*\", ATTRS{idVendor}==\"258a\", TAG+=\"uaccess\"' | sudo tee /etc/udev/rules.d/70-dockwatch-sinowealth.rules"},
    "mouse_bat": {"uk": "Заряд", "ru": "Заряд", "en": "Battery"},
    "mouse_fw": {"uk": "Прошивка", "ru": "Прошивка", "en": "Firmware"},
    "mouse_poll": {"uk": "Частота опитування", "ru": "Частота опроса", "en": "Polling rate"},
    "hk_spk": {"uk": "Звук: увімкнути/вимкнути", "ru": "Звук: включить/выключить", "en": "Sound on/off"},
    "hk_mic": {"uk": "Мікрофон: увімкнути/вимкнути", "ru": "Микрофон: включить/выключить", "en": "Microphone on/off"},
    "hk_kbd": {"uk": "Підсвітка клавіатури: наступний рівень", "ru": "Подсветка клавиатуры: следующий уровень", "en": "Keyboard backlight: next level"},
    "dev_past": {"uk": "Раніше підключались", "ru": "Раньше подключались", "en": "Seen before"},
    "ago_m": {"uk": "{n} хв тому", "ru": "{n} мин назад", "en": "{n} min ago"},
    "ago_h": {"uk": "{n} год тому", "ru": "{n} ч назад", "en": "{n} h ago"},
    "ago_d": {"uk": "{n} дн. тому", "ru": "{n} дн. назад", "en": "{n} d ago"},
    "keys_help": {"uk": "1 / 2 / 3 — звичайний вигляд, згори, 3D\nX — рентген (3D) · Esc — назад\nCtrl+K — усі дії з пошуком\n"
                        "Ctrl+, — налаштування · Ctrl+D — пристрої · Ctrl+E — події\nCtrl+B — батарея · Ctrl+M — миша\n"
                        "Ctrl+S — зберегти картинку · F5 — оновити зараз\n3D: тягніть — обертати, колесо — масштаб, Shift+колесо — кришка",
                  "ru": "1 / 2 / 3 — обычный вид, сверху, 3D\nX — рентген (3D) · Esc — назад\nCtrl+K — все действия с поиском\n"
                        "Ctrl+, — настройки · Ctrl+D — устройства · Ctrl+E — события\nCtrl+B — батарея · Ctrl+M — мышь\n"
                        "Ctrl+S — сохранить картинку · F5 — обновить сейчас\n3D: тяните — вращать, колесо — масштаб, Shift+колесо — крышка",
                  "en": "1 / 2 / 3 — normal, top, 3D view\nX — x-ray (3D) · Esc — back\nCtrl+K — every action, searchable\n"
                        "Ctrl+, — settings · Ctrl+D — devices · Ctrl+E — events\nCtrl+B — battery · Ctrl+M — mouse\n"
                        "Ctrl+S — save picture · F5 — refresh now\n3D: drag — rotate, wheel — zoom, Shift+wheel — lid"},
    "m_export": {"uk": "Зберегти налаштування у файл…", "ru": "Сохранить настройки в файл…", "en": "Save settings to a file…"},
    "m_import": {"uk": "Відновити налаштування з файлу…", "ru": "Восстановить настройки из файла…", "en": "Restore settings from a file…"},
    "exported": {"uk": "Налаштування збережено: {x}", "ru": "Настройки сохранены: {x}", "en": "Settings saved: {x}"},
    "import_ask": {"uk": "Замінити поточні налаштування тими, що у файлі? DockWatch перезапуститься.",
                   "ru": "Заменить текущие настройки теми, что в файле? DockWatch перезапустится.",
                   "en": "Replace the current settings with the ones in the file? DockWatch will restart."},
    "pk_search": {"uk": "Пошук за назвою або моделлю…", "ru": "Поиск по названию или модели…", "en": "Search by name or model…"},
    "pk_all_brands": {"uk": "Усі бренди", "ru": "Все бренды", "en": "All brands"},
    "pk_all": {"uk": "Усі", "ru": "Все", "en": "All"},
    "pk_f_dock": {"uk": "З боковим доком", "ru": "С боковым доком", "en": "With a side dock"},
    "pk_f_gaming": {"uk": "Ігрові", "ru": "Игровые", "en": "Gaming"},
    "pk_f_thin": {"uk": "Тонкі", "ru": "Тонкие", "en": "Thin"},
    "pk_f_verified": {"uk": "Перевірені", "ru": "Проверенные", "en": "Verified"},
    "pk_f_mine": {"uk": "Мої", "ru": "Мои", "en": "Mine"},
    "pk_f_pc": {"uk": "ПК", "ru": "ПК", "en": "Desktop PCs"},
    "pk_f_fits": {"uk": "Підходять до мого ноутбука", "ru": "Подходят к моему ноутбуку", "en": "Fit my laptop"},
    "pk_f_side": {"uk": "Бокові (ThinkPad)", "ru": "Боковые (ThinkPad)", "en": "Side docks (ThinkPad)"},
    "pk_f_usbc": {"uk": "USB-C / Thunderbolt", "ru": "USB-C / Thunderbolt", "en": "USB-C / Thunderbolt"},
    "pk_s_name": {"uk": "За назвою", "ru": "По названию", "en": "By name"},
    "pk_s_brand": {"uk": "За брендом", "ru": "По бренду", "en": "By brand"},
    "pk_s_size": {"uk": "За розміром", "ru": "По размеру", "en": "By size"},
    "pk_s_ports": {"uk": "За кількістю портів", "ru": "По числу портов", "en": "By number of ports"},
    "cancel": {"uk": "Скасувати", "ru": "Отмена", "en": "Cancel"},
    "pk_choose": {"uk": "Вибрати", "ru": "Выбрать", "en": "Choose"},
    "pk_front": {"uk": "спереду", "ru": "спереди", "en": "front"},
    "pk_rear": {"uk": "ззаду", "ru": "сзади", "en": "rear"},
    "pk_ports": {"uk": "роз'ємів", "ru": "разъёмов", "en": "ports"},
    "pk_t_verified": {"uk": "перевірено", "ru": "проверено", "en": "verified"},
    "pk_t_mine": {"uk": "свій", "ru": "свой", "en": "mine"},
    "pk_t_dock": {"uk": "боковий док", "ru": "боковой док", "en": "side dock"},
    "pk_t_pc": {"uk": "ПК", "ru": "ПК", "en": "PC"},
    "pk_t_fits": {"uk": "підходить", "ru": "подходит", "en": "fits"},
    "pk_t_detected": {"uk": "визначено", "ru": "определён", "en": "detected"},
    "pk_shown": {"uk": "Показано {n} з {m}", "ru": "Показано {n} из {m}", "en": "{n} of {m} shown"},
    "m_whatsnew": {"uk": "Що нового…", "ru": "Что нового…", "en": "What's new…"},
    "wn_none": {"uk": "Список змін не знайдено.", "ru": "Список изменений не найден.", "en": "No changelog found."},
    "palette_hint": {"uk": "Що зробити? (усі пункти меню)", "ru": "Что сделать? (все пункты меню)", "en": "What to do? (every menu item)"},
    "find": {"uk": "Пошук…", "ru": "Поиск…", "en": "Search…"},
    "s_saver": {"uk": "Без мережі — енергозбереження (повернути, коли мережа з'явиться)",
                "ru": "Без сети — энергосбережение (вернуть, когда сеть появится)", "en": "On battery — power saver (restore when AC is back)"},
    "saver_on": {"uk": "⚡ Немає мережі — увімкнено енергозбереження", "ru": "⚡ Нет сети — включено энергосбережение", "en": "⚡ On battery — power saver on"},
    "saver_off": {"uk": "🔌 Мережа є — профіль живлення повернуто", "ru": "🔌 Сеть есть — профиль питания возвращён", "en": "🔌 AC back — power profile restored"},
    "col_white": {"uk": "біла", "ru": "белая", "en": "white"}, "col_black": {"uk": "чорна", "ru": "чёрная", "en": "black"},
    "col_pink": {"uk": "рожева", "ru": "розовая", "en": "pink"}, "col_yellow": {"uk": "жовта", "ru": "жёлтая", "en": "yellow"},
    "col_grey": {"uk": "сіра", "ru": "серая", "en": "grey"}, "col_silver": {"uk": "срібна", "ru": "серебристая", "en": "silver"},
    "s_sleep": {"uk": "Приспати ноутбук на", "ru": "Усыпить ноутбук на", "en": "Suspend the laptop at"},
    "s_sleep_hint": {"uk": "Без мережі на цьому заряді — сповіщення, а за хвилину сон (щоб не вимкнувся посеред роботи)",
                     "ru": "Без сети на этом заряде — уведомление, а через минуту сон (чтобы не выключился посреди работы)",
                     "en": "On battery at this charge: a notification, then sleep a minute later (so it does not die mid-work)"},
    "al_sleep": {"uk": "🔋 {p}% без мережі — за хвилину ноутбук засне", "ru": "🔋 {p}% без сети — через минуту ноутбук уснёт",
                 "en": "🔋 {p}% on battery — the laptop will sleep in a minute"},
    "s_on_plug": {"uk": "Команда при підключенні", "ru": "Команда при подключении", "en": "Command on plug-in"},
    "s_on_plug_hint": {"uk": "Виконується щоразу, коли пристрій з'являється (наприклад: dockwatch mouse --dpi 800,1600 або notify-send …)",
                       "ru": "Выполняется каждый раз, когда устройство появляется (например: dockwatch mouse --dpi 800,1600 или notify-send …)",
                       "en": "Runs every time the device appears (e.g. dockwatch mouse --dpi 800,1600 or notify-send …)"},
    "n_net": {"uk": "Інтернет пропав / з'явився", "ru": "Интернет пропал / появился", "en": "Internet lost / back"},
    "al_inet_lost": {"uk": "🌐 Інтернет пропав", "ru": "🌐 Интернет пропал", "en": "🌐 Internet is down"},
    "al_inet_back": {"uk": "🌐 Інтернет є (не було {t})", "ru": "🌐 Интернет есть (не было {t})", "en": "🌐 Internet is back (down for {t})"},
    "min": {"uk": "хв", "ru": "мин", "en": "min"},
    "no_inet": {"uk": "без інтернету", "ru": "без интернета", "en": "no internet"},
    "inet_portal": {"uk": "потрібен вхід у мережу", "ru": "нужен вход в сеть", "en": "network login needed"},
    "audio_out": {"uk": "Вивід звуку", "ru": "Вывод звука", "en": "Sound output"},
    "menu_btn": {"uk": "Меню (усі дії — також Ctrl+K)", "ru": "Меню (все действия — также Ctrl+K)", "en": "Menu (every action — also Ctrl+K)"},
    "where_port": {"uk": "Показати, де цей роз'єм", "ru": "Показать, где этот разъём", "en": "Show where this port is"},
    "s_g_look": {"uk": "Вигляд", "ru": "Вид", "en": "Look"},
    "s_g_behave": {"uk": "Поведінка", "ru": "Поведение", "en": "Behaviour"},
    "s_quiet": {"uk": "Тихі години", "ru": "Тихие часы", "en": "Quiet hours"},
    "periph": {"uk": "Периферія", "ru": "Периферия", "en": "Peripherals"},
    "m_tools": {"uk": "Інструменти", "ru": "Инструменты", "en": "Tools"},
    "m_look": {"uk": "Вигляд", "ru": "Вид", "en": "View"},
    "m_battery": {"uk": "Батарея…", "ru": "Батарея…", "en": "Battery…"},
    "bw_title": {"uk": "Батарея", "ru": "Батарея", "en": "Battery"},
    "bw_24h": {"uk": "Доба", "ru": "Сутки", "en": "24 h"},
    "bw_7d": {"uk": "Тиждень", "ru": "Неделя", "en": "Week"},
    "bw_now_bat": {"uk": "Від батареї · {w} Вт", "ru": "От батареи · {w} Вт", "en": "On battery · {w} W"},
    "bw_now_ac": {"uk": "Від мережі · {w} Вт", "ru": "От сети · {w} Вт", "en": "On AC · {w} W"},
    "bw_left": {"uk": "вистачить ≈ {t}", "ru": "хватит ≈ {t}", "en": "≈ {t} left"},
    "bw_offline": {"uk": "Без мережі за {p}: {n} раз, разом {t}", "ru": "Без сети за {p}: {n} раз, всего {t}", "en": "Off AC in {p}: {n} times, {t} in total"},
    "bw_longest": {"uk": "найдовше {t} ({a}% → {b}%)", "ru": "дольше всего {t} ({a}% → {b}%)", "en": "longest {t} ({a}% → {b}%)"},
    "bw_empty": {"uk": "Історія збирається — DockWatch записує заряд раз на хвилину.",
                 "ru": "История собирается — DockWatch записывает заряд раз в минуту.",
                 "en": "Collecting history — DockWatch records the charge once a minute."},
    "bw_legend": {"uk": "червоним — без мережі (світло вимкнули або від'єднали зарядку)",
                  "ru": "красным — без сети (выключили свет или отключили зарядку)",
                  "en": "red — off AC (power cut or charger unplugged)"},
    "bw_hatch": {"uk": "штрихом — відключення за графіком", "ru": "штрихом — отключения по графику", "en": "hatched — scheduled cuts"},
    "bw_limit": {"uk": "заряджається до {p}%", "ru": "заряжается до {p}%", "en": "charges to {p}%"},
    "bw_health": {"uk": "Знос {w}% · {c} циклів", "ru": "Износ {w}% · {c} циклов", "en": "Wear {w}% · {c} cycles"},
    "h_m": {"uk": "{h} год {m} хв", "ru": "{h} ч {m} мин", "en": "{h} h {m} min"},
    "mouse_days": {"uk": "≈ {n} дн.", "ru": "≈ {n} дн.", "en": "≈ {n} d"},
    "mouse_stages": {"uk": "Ступені DPI", "ru": "Ступени DPI", "en": "DPI stages"},
    "mouse_stage_tip": {"uk": "Кнопка DPI на миші перемикає ці ступені по колу. Кружечок — поточна ступінь, квадрат — колір індикатора.",
                        "ru": "Кнопка DPI на мыши переключает эти ступени по кругу. Кружок — текущая ступень, квадрат — цвет индикатора.",
                        "en": "The mouse's DPI button cycles through these stages. The dot marks the current stage, the square is its indicator colour."},
    "mouse_add": {"uk": "+ ступінь", "ru": "+ ступень", "en": "+ stage"},
    "mouse_light": {"uk": "Підсвітка", "ru": "Подсветка", "en": "Lighting"},
    "mouse_bright": {"uk": "Яскравість", "ru": "Яркость", "en": "Brightness"},
    "mouse_speed": {"uk": "Швидкість", "ru": "Скорость", "en": "Speed"},
    "mouse_lcolors": {"uk": "Кольори", "ru": "Цвета", "en": "Colours"},
    "lfx_off": {"uk": "Вимкнено", "ru": "Выключена", "en": "Off"},
    "lfx_steady": {"uk": "Один колір", "ru": "Один цвет", "en": "Steady"},
    "lfx_breath1": {"uk": "Дихання одним кольором", "ru": "Дыхание одним цветом", "en": "Breathing, one colour"},
    "lfx_breath7": {"uk": "Дихання своїми кольорами", "ru": "Дыхание своими цветами", "en": "Breathing, own colours"},
    "lfx_breath_rgb": {"uk": "Дихання веселкою", "ru": "Дыхание радугой", "en": "Breathing, rainbow"},
    "lfx_spectrum": {"uk": "Веселка", "ru": "Радуга", "en": "Spectrum"},
    "lfx_wave": {"uk": "Хвиля", "ru": "Волна", "en": "Wave"},
    "lfx_tail": {"uk": "Хвіст", "ru": "Хвост", "en": "Tail"},
    "lfx_rave": {"uk": "Рейв (два кольори)", "ru": "Рейв (два цвета)", "en": "Rave (two colours)"},
    "lfx_random": {"uk": "Випадкові кольори", "ru": "Случайные цвета", "en": "Random"},
    "lfx_constant": {"uk": "Різнокольорова статика", "ru": "Разноцветная статика", "en": "Per-zone colours"},
    "mouse_apply": {"uk": "Записати в мишу", "ru": "Записать в мышь", "en": "Write to mouse"},
    "mouse_restore": {"uk": "Повернути як було", "ru": "Вернуть как было", "en": "Restore original"},
    "mouse_restore_tip": {"uk": "Налаштування, які були в миші до першої зміни з DockWatch", "ru": "Настройки, которые были в мыши до первого изменения из DockWatch",
                          "en": "The settings the mouse had before DockWatch first changed them"},
    "mouse_saved": {"uk": "Збережено в миші ✓ (працює й без DockWatch, на будь-якому комп'ютері)",
                    "ru": "Сохранено в мыши ✓ (работает и без DockWatch, на любом компьютере)",
                    "en": "Saved in the mouse ✓ (works without DockWatch, on any computer)"},
    "mouse_err": {"uk": "Не вдалося записати: {e}", "ru": "Не удалось записать: {e}", "en": "Could not write: {e}"},
    "mouse_err_off": {"uk": "миша спить — поворушіть нею і спробуйте ще раз", "ru": "мышь спит — пошевелите ею и попробуйте снова",
                      "en": "the mouse is asleep — move it and try again"},
    "mouse_err_verify": {"uk": "миша прийняла не все — перевірте значення", "ru": "мышь приняла не всё — проверьте значения",
                         "en": "the mouse did not take everything — check the values"},
    "n_power_cut": {"uk": "Немає мережі / мережа повернулась", "ru": "Нет сети / сеть вернулась", "en": "AC lost / AC back"},
    "al_full": {"uk": "🔋 Батарея заряджена ({p}%)", "ru": "🔋 Батарея заряжена ({p}%)", "en": "🔋 Battery charged ({p}%)"},
    "al_outage": {"uk": "⚡ О {t} за графіком вимкнуть світло (до {e})", "ru": "⚡ В {t} по графику выключат свет (до {e})",
                  "en": "⚡ Scheduled power cut at {t} (until {e})"},
    "og_plan": {"uk": "за графіком", "ru": "по графику", "en": "scheduled"},
    "og_now": {"uk": "за графіком без світла до {e}", "ru": "по графику без света до {e}", "en": "scheduled cut until {e}"},
    "og_next": {"uk": "відключення {a}–{b}", "ru": "отключение {a}–{b}", "en": "power cut {a}–{b}"},
    "s_off": {"uk": "вимкнено", "ru": "выключено", "en": "off"},
    "al_cut": {"uk": "⚡ Ноутбук перейшов на батарею ({p}%)", "ru": "⚡ Ноутбук перешёл на батарею ({p}%)", "en": "⚡ Running on battery ({p}%)"},
    "al_back": {"uk": "🔌 Мережа повернулась через {t} · батарея {p}% (−{d}%)", "ru": "🔌 Сеть вернулась через {t} · батарея {p}% (−{d}%)",
                "en": "🔌 AC is back after {t} · battery {p}% (−{d}%)"},
    "n_usb_power": {"uk": "USB-хаб без живлення перевантажений", "ru": "USB-хаб без питания перегружен", "en": "Unpowered USB hub overloaded"},
    "al_hub": {"uk": "🔋 {x}: пристрої просять {n} мА, а порт дає лише {c} мА — можуть відпадати; потрібен хаб із блоком живлення",
               "ru": "🔋 {x}: устройства просят {n} мА, а порт даёт только {c} мА — могут отваливаться; нужен хаб с блоком питания",
               "en": "🔋 {x}: devices ask for {n} mA but the port gives only {c} mA — they may drop out; use a powered hub"},
    "n_dock": {"uk": "Док без живлення", "ru": "Док без питания", "en": "Dock without power"},
    "n_forgot": {"uk": "«Не забудьте флешку»", "ru": "«Не забудьте флешку»", "en": "“Don't forget your drive”"},
    "n_calibration": {"uk": "Калібрування завершено", "ru": "Калибровка завершена", "en": "Calibration finished"},
    "s_styled": {"uk": "Вікна й меню в кольорах теми", "ru": "Окна и меню в цветах темы", "en": "Windows and menus in the theme colours"},
    "s_follow": {"uk": "Світла/темна тема разом із системою", "ru": "Светлая/тёмная тема вместе с системой",
                 "en": "Light/dark theme follows the system"},
    "s_plug": {"uk": "Анімація штекера при під'єднанні (тест)", "ru": "Анимация штекера при подключении (тест)",
               "en": "Plug animation on connect (test)"},
    "m_update": {"uk": "⬆ Перевірити оновлення", "ru": "⬆ Проверить обновления", "en": "⬆ Check for updates"},
    "up_none": {"uk": "Встановлено найновішу версію ({v}).", "ru": "Установлена последняя версия ({v}).",
                "en": "You have the latest version ({v})."},
    "up_git": {"uk": "Є оновлення: {n} змін. Оновити й перезапустити?", "ru": "Есть обновление: {n} изменений. Обновить и перезапустить?",
               "en": "Update available: {n} changes. Update and restart?"},
    "up_rel": {"uk": "Вийшла версія {v} (у вас {c}). Відкрити сторінку завантаження?",
               "ru": "Вышла версия {v} (у вас {c}). Открыть страницу загрузки?",
               "en": "Version {v} is out (you have {c}). Open the download page?"},
    "up_fail": {"uk": "Не вдалося перевірити оновлення: {e}", "ru": "Не удалось проверить обновления: {e}",
                "en": "Could not check for updates: {e}"},
    "top_view": {"uk": "Вигляд згори", "ru": "Вид сверху", "en": "Top view"},
    "top_title": {"uk": "Вигляд згори · порти по боках, док ззаду", "ru": "Вид сверху · порты по бокам, док сзади",
                  "en": "Top view · ports on the sides, dock at the back"},
    "usb_slow": {"uk": "⚠ USB 3 працює як USB 2 (порт або кабель)", "ru": "⚠ USB 3 работает как USB 2 (порт или кабель)",
                 "en": "⚠ USB 3 device running at USB 2 speed (port or cable)"},
    "al_baddock": {"uk": "⚠ {x} у доці: {why} Перепідключіть у порт ноутбука.",
                   "ru": "⚠ {x} в доке: {why} Переподключите в порт ноутбука.",
                   "en": "⚠ {x} is plugged into the dock: {why} Move it to a laptop port."},
    "al_slow": {"uk": "{x}: працює на швидкості USB 2 — спробуйте інший порт або кабель",
                "ru": "{x}: работает на скорости USB 2 — попробуйте другой порт или кабель",
                "en": "{x}: running at USB 2 speed — try another port or cable"},
    "al_temp": {"uk": "🌡 Гаряче: {x} {t:.0f}°C", "ru": "🌡 Горячо: {x} {t:.0f}°C", "en": "🌡 Running hot: {x} {t:.0f}°C"},
    "al_charge": {"uk": "🔌 Зарядка під'єднана, але батарея розряджається — слабкий блок живлення або кабель",
                  "ru": "🔌 Зарядка подключена, но батарея разряжается — слабый блок питания или кабель",
                  "en": "🔌 Charger connected but the battery is draining — weak power adapter or cable"},
    "al_bat": {"uk": "🪫 Батарея {p}% — під'єднайте зарядку", "ru": "🪫 Батарея {p}% — подключите зарядку",
               "en": "🪫 Battery at {p}% — plug in the charger"},
    "al_dock": {"uk": "⚠ Ноутбук у доці, але док без живлення — перевірте блок живлення дока",
                "ru": "⚠ Ноутбук в доке, но док без питания — проверьте блок питания дока",
                "en": "⚠ Laptop is docked but the dock has no power — check the dock's power adapter"},
    "dock_nopower": {"uk": "док без живлення", "ru": "док без питания", "en": "dock has no power"},
    "s_alerts": {"uk": "Попередження (температура, зарядка, батарея, повільний USB, док)",
                 "ru": "Предупреждения (температура, зарядка, батарея, медленный USB, док)",
                 "en": "Alerts (temperature, charging, battery, slow USB, dock)"},
    "s_alert_temp": {"uk": "Поріг температури, °C", "ru": "Порог температуры, °C", "en": "Temperature alert, °C"},
    "m_cal": {"uk": "🎯 Калібрувати порти", "ru": "🎯 Откалибровать порты", "en": "🎯 Calibrate ports"},
    "cal_banner": {"uk": "Калібрування {i}/{n}: вставте будь-який USB-пристрій у підсвічений порт «{p}» · клік — пропустити · Esc — вийти",
                   "ru": "Калибровка {i}/{n}: вставьте любое USB-устройство в подсвеченный порт «{p}» · клик — пропустить · Esc — выйти",
                   "en": "Calibration {i}/{n}: plug any USB device into the highlighted port “{p}” · click — skip · Esc — quit"},
    "cal_hint": {"uk": "Калібруються лише USB і USB-C. Живлення, LAN, HDMI і навушники визначаються самі.",
                 "ru": "Калибруются только USB и USB-C. Питание, LAN, HDMI и наушники определяются сами.",
                 "en": "Only USB and USB-C need calibration. Power, LAN, HDMI and the jack are detected by themselves."},
    "cal_hint_wait": {"uk": "Нічого не видно? Потрібен пристрій із даними (флешка, миша, телефон) і кабель з даними — кабель від зарядки часто лише живить.",
                      "ru": "Ничего не видно? Нужно устройство с данными (флешка, мышь, телефон) и кабель с данными — кабель от зарядки часто только питает.",
                      "en": "Nothing detected? Use a device with data (drive, mouse, phone) and a data cable — charger cables often carry power only."},
    "cal_auto": {"uk": "🎯 {p} — прив'язано автоматично (останній вільний порт)", "ru": "🎯 {p} — привязан автоматически (последний свободный порт)",
                 "en": "🎯 {p} — bound automatically (the last free port)"},
    "ask_banner": {"uk": "Куди ви вставили «{x}»? Натисніть на порт, що світиться · Esc — не зараз",
                   "ru": "Куда вы вставили «{x}»? Нажмите на светящийся порт · Esc — не сейчас",
                   "en": "Where did you plug in “{x}”? Click the glowing port · Esc — not now"},
    "ask_hint": {"uk": "Один раз — і програма запам'ятає цей порт назавжди.", "ru": "Один раз — и программа запомнит этот порт навсегда.",
                 "en": "Just once — the port is remembered for good."},
    "ask_notify": {"uk": "Новий порт: куди ви вставили «{x}»? Натисніть, щоб показати", "ru": "Новый порт: куда вы вставили «{x}»? Нажмите, чтобы показать",
                   "en": "New port: where did you plug in “{x}”? Click to show"},
    "ask_bound": {"uk": "🎯 {p} — запам'ятовано", "ru": "🎯 {p} — запомнен", "en": "🎯 {p} — remembered"},
    "n_ask": {"uk": "Питати, куди вставили, якщо порт ще невідомий", "ru": "Спрашивать, куда вставили, если порт ещё неизвестен",
              "en": "Ask where a device was plugged in if the port is not known yet"},
    "m_builder": {"uk": "🧩 Конструктор портів", "ru": "🧩 Конструктор портов", "en": "🧩 Port builder"},
    "b_hint": {"uk": "Додавайте роз'єми так, як бачите їх, дивлячись прямо на бік ноутбука (або на задню панель дока): зліва направо. "
                     "Головне вікно одразу показує зміни.",
               "ru": "Добавляйте разъёмы так, как видите их, глядя прямо на бок ноутбука (или на заднюю панель дока): слева направо. "
                     "Главное окно сразу показывает изменения.",
               "en": "Add connectors as you see them looking straight at the side of the laptop (or the dock's rear panel): left to right. "
                     "The main window shows the changes right away."},
    "b_device": {"uk": "Що описуємо", "ru": "Что описываем", "en": "Describing"},
    "b_side": {"uk": "Сторона", "ru": "Сторона", "en": "Side"},
    "b_add": {"uk": "Додати роз'єм (стане після вибраного в списку, або в кінець):",
              "ru": "Добавить разъём (встанет после выбранного в списке, или в конец):",
              "en": "Add a connector (goes after the one selected in the list, or at the end):"},
    "b_up": {"uk": "◀ Лівіше", "ru": "◀ Левее", "en": "◀ Left"},
    "b_down": {"uk": "Правіше ▶", "ru": "Правее ▶", "en": "Right ▶"},
    "b_rename": {"uk": "✎ Назва", "ru": "✎ Название", "en": "✎ Name"},
    "b_del": {"uk": "✕ Видалити", "ru": "✕ Удалить", "en": "✕ Delete"},
    "b_newside": {"uk": "➕ Додати сторону: {x}", "ru": "➕ Добавить сторону: {x}", "en": "➕ Add side: {x}"},
    "b_left": {"uk": "лівий бік", "ru": "левый бок", "en": "left side"},
    "b_right": {"uk": "правий бік", "ru": "правый бок", "en": "right side"},
    "b_back": {"uk": "задня сторона", "ru": "задняя сторона", "en": "back"},
    "desktop": {"uk": "стаціонарний ПК", "ru": "стационарный ПК", "en": "desktop PC"},
    "b_rear": {"uk": "задня панель", "ru": "задняя панель", "en": "rear panel"},
    "b_gpu": {"uk": "відеокарта", "ru": "видеокарта", "en": "graphics card"},
    "b_fpanel": {"uk": "передня панель", "ru": "передняя панель", "en": "front panel"},
    "b_front": {"uk": "передня сторона", "ru": "передняя сторона", "en": "front"},
    "b_share": {"uk": "📤 Поділитися в базі", "ru": "📤 Поделиться в базу", "en": "📤 Share to the database"},
    "b_share_info": {"uk": "Відкриється сторінка GitHub із готовим описом вашого ноутбука — лишиться натиснути «Submit». "
                           "Після перевірки схема з'явиться в базі, і власникам такого ж ноутбука нічого налаштовувати не доведеться.",
                     "ru": "Откроется страница GitHub с готовым описанием вашего ноутбука — останется нажать «Submit». "
                           "После проверки схема появится в базе, и владельцам такого же ноутбука ничего настраивать не придётся.",
                     "en": "A GitHub page opens with your laptop's description filled in — just press “Submit”. "
                           "Once reviewed it joins the database and owners of the same laptop need no setup."},
    "b_clip": {"uk": "Опис задовгий для посилання — його скопійовано в буфер, вставте на сторінці.",
               "ru": "Описание слишком длинное для ссылки — оно скопировано в буфер, вставьте на странице.",
               "en": "The description is too long for a link — it was copied to the clipboard, paste it on the page."},
    "b_done": {"uk": "Готово", "ru": "Готово", "en": "Done"},
    "m_community": {"uk": "⬇ Оновити базу ноутбуків і доків", "ru": "⬇ Обновить базу ноутбуков и доков", "en": "⬇ Update laptop & dock database"},
    "comm_done": {"uk": "База оновлена: {n} нових, {u} оновлено.", "ru": "База обновлена: {n} новых, {u} обновлено.",
                  "en": "Database updated: {n} new, {u} updated."},
    "kn_usb": {"uk": "USB-A", "ru": "USB-A", "en": "USB-A"}, "kn_usbc": {"uk": "USB-C", "ru": "USB-C", "en": "USB-C"},
    "kn_hdmi": {"uk": "HDMI", "ru": "HDMI", "en": "HDMI"}, "kn_dp": {"uk": "DisplayPort", "ru": "DisplayPort", "en": "DisplayPort"},
    "kn_minidp": {"uk": "mini DP", "ru": "mini DP", "en": "mini DP"}, "kn_microhdmi": {"uk": "micro HDMI", "ru": "micro HDMI", "en": "micro HDMI"},
    "kn_vga": {"uk": "VGA", "ru": "VGA", "en": "VGA"}, "kn_rj45": {"uk": "LAN", "ru": "LAN", "en": "LAN"},
    "kn_audio": {"uk": "Навушники", "ru": "Наушники", "en": "Headphones"},
    "kn_barrel": {"uk": "Живлення кругле", "ru": "Питание круглое", "en": "Power (round)"},
    "kn_dc": {"uk": "Живлення прямокутне", "ru": "Питание прямоугольное", "en": "Power (rectangular)"},
    "kn_card": {"uk": "SD-карта", "ru": "SD-карта", "en": "SD card"}, "kn_sdslot": {"uk": "microSD", "ru": "microSD", "en": "microSD"},
    "kn_sim": {"uk": "SIM", "ru": "SIM", "en": "SIM"}, "kn_smartcard": {"uk": "Смарт-карта", "ru": "Смарт-карта", "en": "Smart card"},
    "kn_dockport": {"uk": "Роз'єм дока", "ru": "Разъём дока", "en": "Dock connector"},
    "kn_sidedock": {"uk": "Боковий док", "ru": "Боковой док", "en": "Side dock"},
    "kn_led": {"uk": "Світлодіод", "ru": "Светодиод", "en": "LED"}, "kn_lock": {"uk": "Замок", "ru": "Замок", "en": "Lock slot"},
    "m_share_auto": {"uk": "📤 Надіслати шаблон цього ноутбука в базу", "ru": "📤 Отправить шаблон этого ноутбука в базу",
                     "en": "📤 Send this laptop's layout to the database"},
    "base_ask": {"uk": "Цей ноутбук DockWatch ще не знає — схему побудовано автоматично.\n\nЗавантажити базу ноутбуків з GitHub? Можливо, хтось уже описав таку модель.",
                 "ru": "Этот ноутбук DockWatch ещё не знает — схема построена автоматически.\n\nЗагрузить базу ноутбуков с GitHub? Возможно, кто-то уже описал такую модель.",
                 "en": "DockWatch does not know this laptop yet — the layout was built automatically.\n\nDownload the laptop database from GitHub? Someone may have described this model already."},
    "base_none": {"uk": "У базі такого ноутбука поки немає. Опишіть порти в «Конструкторі портів» і надішліть у базу — це допоможе іншим власникам цієї моделі.",
                  "ru": "В базе такого ноутбука пока нет. Опишите порты в «Конструкторе портов» и отправьте в базу — это поможет другим владельцам этой модели.",
                  "en": "This laptop is not in the database yet. Describe its ports in the Port builder and share it — it helps other owners of this model."},
    "base_found": {"uk": "Знайдено в базі: {x}", "ru": "Найдено в базе: {x}", "en": "Found in the database: {x}"},
    "m_eject_all": {"uk": "⏏ Безпечно вилучити все", "ru": "⏏ Безопасно извлечь всё", "en": "⏏ Safely remove everything"},
    "eject_all_done": {"uk": "Вилучено: {x}. Можна знімати з дока.", "ru": "Извлечено: {x}. Можно снимать с дока.",
                       "en": "Removed: {x}. Safe to undock."},
    "m_speed": {"uk": "⏱ Перевірити швидкість", "ru": "⏱ Проверить скорость", "en": "⏱ Test speed"},
    "speed_run": {"uk": "⏱ {x}: перевіряю швидкість…", "ru": "⏱ {x}: проверяю скорость…", "en": "⏱ {x}: testing speed…"},
    "speed_res": {"uk": "⏱ {x}: запис {w} МБ/с · читання {r} МБ/с", "ru": "⏱ {x}: запись {w} МБ/с · чтение {r} МБ/с",
                  "en": "⏱ {x}: write {w} MB/s · read {r} MB/s"},
    "speed_fail": {"uk": "⏱ {x}: не вдалося перевірити ({e})", "ru": "⏱ {x}: не удалось проверить ({e})", "en": "⏱ {x}: test failed ({e})"},
    "m_bright": {"uk": "☀ Яскравість монітора", "ru": "☀ Яркость монитора", "en": "☀ Monitor brightness"},
    "bright_na": {"uk": "☀ Яскравість: монітор не підтримує DDC/CI або немає ddcutil", "ru": "☀ Яркость: монитор не поддерживает DDC/CI или нет ddcutil",
                  "en": "☀ Brightness: no DDC/CI support or ddcutil missing"},
    "v3d_title": {"uk": "3D · крутіть мишею", "ru": "3D · крутите мышкой", "en": "3D · drag to rotate"},
    "v3d_hint_pc": {"uk": "Тягніть — обертати · колесо — масштаб · подвійний клік — скинути · наведіть на порт — що в ньому",
                    "ru": "Тяните — вращать · колесо — масштаб · двойной клик — сброс · наведите на порт — что в нём",
                    "en": "Drag to rotate · wheel to zoom · double-click to reset · hover a port to see what is in it"},
    "v3d_hint": {"uk": "Тягніть — обертати · колесо — масштаб · Shift+колесо — кришка · X — рентген · подвійний клік — скинути",
                 "ru": "Тяните — вращать · колесо — масштаб · Shift+колесо — крышка · X — рентген · двойной клик — сброс",
                 "en": "Drag — rotate · wheel — zoom · Shift+wheel — lid · X — x-ray · double-click — reset"},
    "xray": {"uk": "Рентген (X)", "ru": "Рентген (X)", "en": "X-ray (X)"},
    "x_cpu": {"uk": "Процесор", "ru": "Процессор", "en": "CPU"}, "x_ram": {"uk": "Пам'ять", "ru": "Память", "en": "RAM"},
    "x_ssd": {"uk": "SSD", "ru": "SSD", "en": "SSD"}, "x_bat": {"uk": "Батарея", "ru": "Батарея", "en": "Battery"},
    "showcase": {"uk": "Вітрина", "ru": "Витрина", "en": "Showcase"},
    "show_hint": {"uk": "Вітрина · S — зберегти картинку · Esc — вийти", "ru": "Витрина · S — сохранить картинку · Esc — выйти",
                  "en": "Showcase · S — save picture · Esc — exit"},
    "saved_pic": {"uk": "Картинку збережено (і скопійовано): {x}", "ru": "Картинка сохранена (и скопирована): {x}", "en": "Picture saved (and copied): {x}"},
    "v3_help": {"uk": "Тягніть мишею — обертати|Колесо — наблизити|Shift + колесо — кришка|X — рентген · 1/2/3 — вигляди",
                "ru": "Тяните мышкой — вращать|Колесо — приблизить|Shift + колесо — крышка|X — рентген · 1/2/3 — виды",
                "en": "Drag — rotate|Wheel — zoom|Shift + wheel — lid|X — x-ray · 1/2/3 — views"},
    "x_photo": {"uk": "Фото", "ru": "Фото", "en": "Photo"},
    "x_fan": {"uk": "Вентилятор", "ru": "Вентилятор", "en": "Fan"},
    "v3d": {"uk": "3D-вигляд", "ru": "3D-вид", "en": "3D view"},
    "cal_bound": {"uk": "🎯 {p} — прив'язано", "ru": "🎯 {p} — привязан", "en": "🎯 {p} — bound"},
    "cal_finished": {"uk": "🎯 Калібрування завершено: прив'язано {n}", "ru": "🎯 Калибровка завершена: привязано {n}",
                     "en": "🎯 Calibration finished: {n} bound"},
    "m_report": {"uk": "📦 Зібрати дані для профілю", "ru": "📦 Собрать данные для профиля", "en": "📦 Collect data for a profile"},
    "report_saved": {"uk": "Збережено: {x}\nНадішліть цей файл разом із фото боків ноутбука.",
                     "ru": "Сохранено: {x}\nПришлите этот файл вместе с фото боков ноутбука.",
                     "en": "Saved: {x}\nSend this file together with photos of the laptop's sides."},
}
LANG = "en"


def dock_word(s):
    """Подпись в шапке: в доке / не в доке; у стационарного ПК дока нет вообще."""
    if s.get("desktop") and not s.get("docked"):
        return tr("desktop")
    return tr("docked") if s.get("docked") else tr("undocked")


def tr(key, **kw):
    v = TR.get(key, {})
    s = v.get(LANG) or v.get("en") or key
    return s.format(**kw) if kw else s


def pick(d):
    """Profile string: {"uk":…, "ru":…, "en":…} or plain text; "@key" — from TR."""
    if isinstance(d, dict):
        return d.get(LANG) or d.get("en") or next(iter(d.values()), "")
    if isinstance(d, str) and d.startswith("@"):
        return tr(d[1:])
    return d


def detect_lang(cfg, arg=None):
    for v in (arg, os.environ.get("DOCKWATCH_LANG"), cfg.get("lang")):
        if v in LANGS:
            return v
    loc = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").lower()
    return "uk" if loc.startswith("uk") else "ru" if loc.startswith(("ru", "be")) else "en"


# ---------------------------------------------------------------- /sys
def rd(path, default=""):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace").strip()
    except OSError:
        return default


_CFG_CACHE = {"key": None, "cfg": None}
_CFG_LOCK = threading.Lock()


def _cfg_key():
    try:
        st = os.stat(CONFIG)
        return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return None


def load_config():
    """Настройки. Файл читается только когда изменился (раньше — по нескольку раз за кадр отрисовки)."""
    import copy
    key = _cfg_key()
    with _CFG_LOCK:
        if key is not None and _CFG_CACHE["key"] == key:
            return copy.deepcopy(_CFG_CACHE["cfg"])
    cfg = _read_config()
    with _CFG_LOCK:
        if key is not None and key == _cfg_key():
            _CFG_CACHE.update(key=key, cfg=copy.deepcopy(cfg))
    return cfg


_CFG_FAST = {"t": 0.0}


def cfg_get(key, default=None):
    """Одна настройка без копии всего конфига — для отрисовки кадра (load_config делает глубокую копию).
    Файл проверяется не чаще 4 раз в секунду. Возвращённое не менять."""
    now = time.monotonic()
    if now - _CFG_FAST["t"] > 0.25 or _CFG_CACHE["cfg"] is None:
        _CFG_FAST["t"] = now
        if _CFG_CACHE["cfg"] is None or _cfg_key() != _CFG_CACHE["key"]:
            load_config()
    c = _CFG_CACHE["cfg"]
    return c.get(key, default) if c is not None else default


def _read_config():
    cfg = {}
    for f in (CONFIG, OLD_CONFIG):
        try:
            with open(f) as fh:
                cfg = json.load(fh)
            if not isinstance(cfg, dict):
                raise ValueError("config is not an object")
            break
        except OSError:
            continue
        except ValueError:
            # битый файл (пропало питание при записи и т.п.) — сохраняем копию, чтобы не затереть калибровку
            try:
                bak = f"{f}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
                if not glob.glob(f + ".broken-*") or os.path.getmtime(f) > max(os.path.getmtime(b) for b in glob.glob(f + ".broken-*")):
                    import shutil
                    shutil.copy2(f, bak)
                    print(f"dockwatch: {f} is damaged, saved a copy to {bak}", file=sys.stderr)
            except OSError:
                pass
            cfg = {}
            continue
    cfg.setdefault("usb", {})      # port key ("dock3.2", "lap:4-2") -> connector id
    cfg.setdefault("video", {})    # DRM connector ("DP-3") -> connector id
    cfg.setdefault("labels", {})   # custom connector names
    cfg.setdefault("eth", "")
    cfg.setdefault("lang", "")
    cfg.setdefault("dock", "")             # last detected dock profile id
    cfg.setdefault("dock_choice", "auto")  # auto | <profile id> | none
    cfg.setdefault("laptop_choice", cfg.pop("laptop", "") or "auto")  # auto | <profile id>
    cfg.setdefault("show_stats", True)
    cfg.setdefault("hide_dock", False)
    cfg.setdefault("lid_blink", False)
    cfg.setdefault("lid_on", False)
    cfg.setdefault("names", {})       # "vid:pid:serial" -> своё имя устройства
    cfg.setdefault("seen", {})        # "vid:pid:serial" -> имя от производителя (для окна настроек)
    cfg.setdefault("sound", True)
    cfg.setdefault("alerts", True)
    cfg.setdefault("follow_system", False)
    cfg.setdefault("styled_windows", True)
    cfg.setdefault("notifications", True)
    cfg.setdefault("notify", {})
    cfg.setdefault("plug_anim", False)
    cfg.setdefault("alert_temp", 90)
    cfg.setdefault("theme", "auto")
    cfg.setdefault("ui_scale", 1.0)
    cfg.setdefault("animations", True)
    return cfg


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w") as f:  # атомарно: читатель в другом потоке не увидит полупустой файл
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())  # при отключении питания не останется пустого/обрезанного файла
    os.replace(tmp, CONFIG)
    with _CFG_LOCK:
        _CFG_CACHE["key"] = None  # следующий load_config перечитает свежий файл


CONFIG_LOCK = threading.RLock()


USER_PROFILES = os.path.join(CONFIG_DIR, "profiles")
COMMUNITY_PROFILES = os.path.join(CONFIG_DIR, "community")  # база профилей с GitHub (обновляется из меню)


_PROF_CACHE = {}


def _prof_sig(dirs):
    """Подпись набора профилей: имена, размеры и mtime файлов (stat вместо разбора 70+ JSON на каждый опрос)."""
    sig = []
    for d in dirs:
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.endswith(".json"):
                        st = e.stat()
                        sig.append((e.path, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    return tuple(sorted(sig))


def load_profiles(kind, shared=False):
    """Встроенные профили + свои из ~/.config/dockwatch/profiles (правки схемы); свой с тем же id важнее.
    Разобранные профили кешируются, пока файлы не менялись; наружу — копия (вызывающие могут менять словари).
    shared=True — без копии, только для чтения (горячий путь опроса: поиск по match/id)."""
    dirs = (os.path.join(PROFILES, kind), os.path.join(COMMUNITY_PROFILES, kind), os.path.join(USER_PROFILES, kind))
    sig = _prof_sig(dirs)
    hit = _PROF_CACHE.get(kind)
    if hit and hit[0] == sig:
        return hit[1] if shared else copy.deepcopy(hit[1])
    byid = {}
    for d in dirs:
        for f in sorted(glob.glob(os.path.join(d, "*.json"))):
            try:
                with open(f) as fh:
                    p = json.load(fh)
                if d.startswith(USER_PROFILES):
                    p["user"] = True
                elif d.startswith(COMMUNITY_PROFILES) and p.get("id") in byid and \
                        p.get("rev", 0) <= byid[p["id"]].get("rev", 0):
                    continue  # во встроенных уже такой же или новее
                byid[p.get("id", f)] = p
            except (OSError, ValueError) as e:
                print(f"profile {f}: {e}", file=sys.stderr)
    out = list(byid.values())
    _PROF_CACHE[kind] = (sig, out)
    return out if shared else copy.deepcopy(out)


def save_user_profile(kind, prof):
    """Сохранить профиль как свой. Автосхема становится постоянным профилем этого ноутбука (по DMI)."""
    p = {k: v for k, v in prof.items() if k not in ("user", "auto")}
    if prof.get("auto") or p.get("id") == "auto":
        p["id"] = "user-" + (re.sub(r"[^a-z0-9]+", "-", p.get("name", "laptop").lower()).strip("-") or "laptop")
    os.makedirs(os.path.join(USER_PROFILES, kind), exist_ok=True)
    with open(os.path.join(USER_PROFILES, kind, p["id"] + ".json"), "w") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
    return p["id"]


_USB_CACHE = {}


def usb_devices():
    """USB-устройства из sysfs. Неизменные атрибуты читаются один раз на подключение (ключ — busnum/devnum:
    при переподключении devnum новый), иначе каждый опрос читал ~350 файлов."""
    devs, alive = {}, set()
    try:
        names = os.listdir("/sys/bus/usb/devices")
    except OSError:
        return devs
    for name in names:
        if ":" in name:
            continue
        p = "/sys/bus/usb/devices/" + name
        devnum = rd(f"{p}/devnum")
        if not devnum:
            continue
        key = (name, rd(f"{p}/busnum"), devnum)
        alive.add(key)
        d = _USB_CACHE.get(key)
        if d is None:
            d = _USB_CACHE[key] = _usb_read(p, name)
        if d is not None:
            devs[name] = dict(d, ifaces=list(d["ifaces"]))
    for k in [k for k in _USB_CACHE if k not in alive]:
        del _USB_CACHE[k]
    return devs


def _usb_read(p, name):
    vid = rd(f"{p}/idVendor")
    if not vid:
        return None
    try:
        subs = sorted(x for x in os.listdir(p) if x.startswith(name + ":"))
    except OSError:
        subs = []
    ifaces = [(rd(f"{p}/{i}/bInterfaceClass"), rd(f"{p}/{i}/bInterfaceSubClass"), rd(f"{p}/{i}/bInterfaceProtocol"), rd(f"{p}/{i}/interface"))
              for i in subs]
    return {
        "name": name, "vid": vid, "pid": rd(f"{p}/idProduct"),
        "product": rd(f"{p}/product"), "maker": rd(f"{p}/manufacturer"),
        "speed": rd(f"{p}/speed"), "cls": rd(f"{p}/bDeviceClass"),
        "ifcls": rd(f"{p}/{name}:1.0/bInterfaceClass"), "removable": rd(f"{p}/removable"), "ifaces": ifaces,
        "serial": rd(f"{p}/serial"), "version": rd(f"{p}/version").strip(),
        "ma": int(re.sub(r"\D", "", rd(f"{p}/bMaxPower")) or 0),            # заявленный максимум тока, мА
        "selfpow": bool(int(rd(f"{p}/bmAttributes", "0") or "0", 16) & 0x40),  # своё питание (хаб с блоком)
    }


# Устройства, которые роняют хаб дока (проверено на живом железе). Профиль дока может добавить свои: "bad_devices"
# [{"usb": ["vid:pid", …], "name": "…", "why": {"uk", "ru", "en"}}].
BAD_ON_DOCK = [
    {"usb": ["3537:105d", "3537:1022"], "name": "GameSir G7 Pro",
     "why": {"uk": "по дроту він 5 с не відповідає хабу, і хаб VIA VL820 у доці падає разом з усім підключеним.",
             "ru": "по проводу он 5 с не отвечает хабу, и хаб VIA VL820 в доке падает вместе со всем подключённым.",
             "en": "wired, it stalls the hub for 5 s and the dock's VIA VL820 hub crashes with everything on it."}},
]


def bad_on_dock(devs, dock):
    """Подключённые к доку устройства, которые его роняют: [(ключ, имя, причина)]. «К доку» — где-то выше по
    цепочке USB есть хаб этого дока (по match.usb_hubs)."""
    if not dock:
        return []
    hubs = {f"{v}:{p}" for v, p in dock.get("match", {}).get("usb_hubs", [])}
    rules = BAD_ON_DOCK + list(dock.get("bad_devices", []))
    out = []
    for name, d in devs.items():
        vp = f"{d['vid']}:{d['pid']}"
        rule = next((r for r in rules if vp in r.get("usb", [])), None)
        if not rule:
            continue
        up = name
        while "." in up:   # 1-2.3.1 → 1-2.3 → 1-2
            up = up.rsplit(".", 1)[0]
            pd = devs.get(up)
            if pd and f"{pd['vid']}:{pd['pid']}" in hubs:
                out.append((dev_key(d), rule["name"], pick(rule["why"])))
                break
    return out


def hub_overload(devs):
    """Пассивные хабы (без своего питания), на которые навешано больше, чем отдаёт порт: [(имя, мА, предел)]."""
    out = []
    for name, d in devs.items():
        if d.get("cls") != "09" or d.get("selfpow") or "-" not in name or name.endswith("-0"):
            continue
        kids = [c for n_, c in devs.items() if n_.startswith(name + ".") and "." not in n_[len(name) + 1:]]
        if not kids:
            continue
        cap = 900 if d.get("speed") in ("5000", "10000", "20000") else 500
        load = sum(c.get("ma", 0) for c in kids)
        if load > cap:
            out.append((d.get("product") or "USB hub", load, cap))
    return out


def usb_slow(d):
    """USB 3 устройство, которое договорилось только на скорость USB 2 (плохой кабель, порт USB 2, переходник)."""
    try:
        ver = float(d.get("version") or 0)
    except ValueError:
        return False
    return ver >= 3 and d.get("speed") in ("1.5", "12", "480") and d.get("cls") != "09"


def detect_profiles(cfg, devs):
    """Автоопределение: док — по VID:PID его хабов, ноутбук — по DMI. Возвращает (док, ноутбук) или None."""
    ids = {f"{d['vid']}:{d['pid']}" for d in devs.values()}
    dock = next((p for p in load_profiles("docks", shared=True)
                 if any(f"{v}:{pid}" in ids for v, pid in p.get("match", {}).get("usb_hubs", []))), None)
    if dock and cfg.get("dock") != dock["id"]:
        cfg["dock"] = dock["id"]  # запоминаем: без питания док не виден, но схема должна остаться
        try:
            save_config(cfg)
        except OSError:
            pass
    _d = dmi()
    dmi_ = " ".join(_d.get(k, "") for k in ("product_version", "product_name", "product_family")).lower() + " " + \
        dmi(("board_name",)).get("board_name", "").lower()
    laptop = next((p for p in load_profiles("laptops", shared=True)
                   if any(m.lower() in dmi_ for m in p.get("match", {}).get("dmi", []))), None)
    return dock, laptop


# Бренды: ключевое слово в DMI (производитель / линейка / модель) → надпись в шапке и тема.
BRANDS = [
    ("ThinkPad", "ThinkPad", "thinkpad"), ("Legion", "LEGION", "legion"), ("IdeaPad", "IdeaPad", "lenovo"),
    ("Yoga", "YOGA", "lenovo"), ("ThinkBook", "ThinkBook", "lenovo"), ("LENOVO", "Lenovo", "lenovo"),
    ("ROG", "ROG", "rog"), ("TUF", "TUF Gaming", "rog"), ("Zenbook", "ZenBook", "asus"), ("ZenBook", "ZenBook", "asus"),
    ("Vivobook", "VivoBook", "asus"), ("VivoBook", "VivoBook", "asus"), ("ASUS", "ASUS", "asus"),
    ("Alienware", "ALIENWARE", "alienware"), ("XPS", "XPS", "dell"), ("Latitude", "Latitude", "dell"),
    ("Precision", "Precision", "dell"), ("Inspiron", "Inspiron", "dell"), ("Vostro", "Vostro", "dell"), ("Dell", "DELL", "dell"),
    ("EliteBook", "EliteBook", "hp"), ("ProBook", "ProBook", "hp"), ("ZBook", "ZBook", "hp"), ("OMEN", "OMEN", "omen"),
    ("Victus", "VICTUS", "omen"), ("Pavilion", "Pavilion", "hp"), ("Spectre", "SPECTRE", "hp"), ("HP", "HP", "hp"),
    ("Nitro", "NITRO", "nitro"), ("Predator", "PREDATOR", "nitro"), ("Swift", "Swift", "acer"), ("Aspire", "Aspire", "acer"),
    ("Acer", "acer", "acer"), ("Micro-Star", "MSI", "msi"), ("MSI", "MSI", "msi"), ("Framework", "Framework", "framework"),
    ("Razer", "RAZER", "razer"), ("Galaxy Book", "Galaxy Book", "samsung"), ("SAMSUNG", "Galaxy Book", "samsung"),
    ("MateBook", "MateBook", "huawei"), ("HUAWEI", "HUAWEI", "huawei"), ("HONOR", "HONOR", "huawei"),
    ("Redmi", "RedmiBook", "xiaomi"), ("TIMI", "Xiaomi", "xiaomi"), ("Xiaomi", "Xiaomi", "xiaomi"),
    ("AORUS", "AORUS", "gigabyte"), ("GIGABYTE", "GIGABYTE", "gigabyte"), ("Apple", "MacBook", "apple"),
    ("TongFang", "Laptop", "generic"), ("CLEVO", "Laptop", "generic"),
]


def dmi_read(keys=("sys_vendor", "product_family", "product_version", "product_name", "board_vendor")):
    return {k: rd(f"/sys/class/dmi/id/{k}") for k in keys}


def dmi(keys=None):
    return dmi_read(keys) if keys else dmi_read()


DESKTOP_CHASSIS = {"3", "4", "5", "6", "7", "13", "15", "16", "17", "23", "24", "35", "36"}  # desktop/tower/mini/AIO/server…


def is_desktop(prof=None):
    """ПК или ноутбук. У готового профиля решает сам профиль ("desktop": true); тип корпуса из DMI — только когда
    профиля нет (раньше выбранный вручную профиль ноутбука на машине с корпусом «Desktop» рисовался как ПК)."""
    if prof is not None:
        return bool(prof.get("desktop"))
    return (dmi(("chassis_type",)).get("chassis_type") or "").strip() in DESKTOP_CHASSIS


def gpu_cards():
    """Дискретные видеокарты: [{"id": "vvvv:dddd:ssss:ssss", "name": ...}] (по PCI)."""
    out = []
    for d in sorted(glob.glob("/sys/bus/pci/devices/*")):
        if not rd(f"{d}/class").startswith("0x0300"):
            continue
        v = rd(f"{d}/vendor")[2:]
        if v == "8086" or rd(f"{d}/boot_vga") == "1" and v != "10de":
            continue
        name = {"10de": "NVIDIA", "1002": "AMD"}.get(v, "GPU")
        try:  # модель из базы pci.ids (если есть lspci): «GeForce GTX 1650», «Radeon RX 6600»…
            txt = subprocess.run(["lspci", "-s", os.path.basename(d)], capture_output=True, text=True, timeout=2).stdout
            m = re.search(r"\[([^\]]*(?:GeForce|Radeon|Arc|Quadro|RTX)[^\]]*)\]", txt)
            if m:
                name = f"{name} {m.group(1).split('/')[0].strip()}"
        except (OSError, subprocess.SubprocessError):
            pass
        out.append({"id": ":".join(rd(f"{d}/{k}")[2:] for k in ("vendor", "device", "subsystem_vendor", "subsystem_device")),
                    "name": name})
    return out


# известные видеокарты (PCI vendor:device:subvendor:subdevice) → название и выходы слева направо
GPU_DB = {
    "10de:1f0a:1043:879d": ("ASUS Phoenix GTX 1650 OC", ["dvi", "hdmi", "dp"]),
}


def gpu_outputs_guess(name):
    """Типовые выходы по названию карты, если модели нет в GPU_DB: современные — HDMI + 3×DP, старые — с DVI."""
    n = name.upper()
    if re.search(r"RTX\s*[2-9]0\d\d|RX\s*[6-9]\d{3}|ARC\s*[AB]\d{3}|RTX\s*A\d{3,4}", n):
        return ["hdmi", "dp", "dp", "dp"]
    if re.search(r"GTX\s*16\d\d|RX\s*5[5-7]00", n):
        return ["dvi", "hdmi", "dp"]
    if re.search(r"GTX\s*10\d\d|GT\s*10\d\d|RX\s*[45][5-9]0|GTX\s*9\d\d|GT\s*7\d\d", n):
        return ["dvi", "hdmi", "dp"]
    return ["dvi", "hdmi", "dp"]


def gpu_group(cards=None):
    """Блок «видеокарта» для ПК: выходы известной карты или типовой набор DVI + HDMI + DP."""
    cards = gpu_cards() if cards is None else cards
    if not cards:
        return None, []
    c = cards[0]
    name, kinds = GPU_DB.get(c["id"].lower(), (c.get("name") or "GPU", gpu_outputs_guess(c.get("name") or "")))
    lab = {"dvi": "DVI", "hdmi": "HDMI", "dp": "DP", "vga": "VGA"}
    conn = {"dvi": ("DVI", "DVI-D", "DVI-I"), "hdmi": ("HDMI-A",), "dp": ("DP",), "vga": ("VGA",)}  # имена Windows и Linux
    cnt, ports = {}, []
    for i, k in enumerate(kinds):
        cnt[k] = cnt.get(k, 0) + 1
        ports.append({"id": f"gpu_{k}{cnt[k]}", "kind": k, "label": lab[k] if kinds.count(k) == 1 else f"{lab[k]} {cnt[k]}",
                      "mark": lab[k], "video": True, "drm": [f"{c_}-{cnt[k]}" for c_ in conn[k]], "g": "gpu",
                      "x": round((i + 0.5) / len(kinds), 3)})
    return {"id": "gpu", "row": 1, "w": 0.32, "height": 62,
            "title": {lg: f"{name} · {TR['b_gpu'][lg]}" for lg in LANGS}}, ports


def phys_usb_ports():
    """Физические USB-разъёмы (Linux): USB 2 и USB 3 одного разъёма склеены через peer; panel — где он на корпусе
    по данным прошивки (ACPI _PLD: left/right/front/back/top…, часто пусто)."""
    phys, seen = [], set()
    for hub in sorted(glob.glob("/sys/bus/usb/devices/usb[0-9]*")):
        bus = os.path.basename(hub)[3:]
        for pdir in sorted(glob.glob(f"{hub}/{bus}-0:1.0/usb{bus}-port*"), key=lambda x: int(re.sub(r"\D", "", x.rsplit("port", 1)[1]) or 0)):
            num = pdir.rsplit("port", 1)[1]
            name = f"{bus}-{num}"
            if name in seen or rd(f"{pdir}/connect_type") != "hotplug":
                continue
            peer = peer_of(name)
            seen.update({name, peer} - {None})
            if peer:
                pb, pn = peer.split("-")
                if rd(f"/sys/bus/usb/devices/usb{pb}/{pb}-0:1.0/usb{pb}-port{pn}/connect_type") in ("hardwired", "not used"):
                    continue  # напарник — внутреннее подключение, это не разъём на корпусе
            panel = rd(f"{pdir}/physical_location/panel")
            typec = os.path.exists(f"{pdir}/connector") or (peer and os.path.exists(
                f"/sys/bus/usb/devices/usb{peer.split('-')[0]}/{peer.split('-')[0]}-0:1.0/usb{peer.split('-')[0]}-port{peer.split('-')[1]}/connector"))
            phys.append({"keys": [name] + ([peer] if peer else []), "panel": panel, "typec": bool(typec)})
    return phys


def generic_desktop():
    """Автосхема ПК без профиля: задняя панель материнки (USB, LAN, аудио) и передняя панель."""
    d = dmi(("sys_vendor", "product_name", "board_vendor", "board_name"))
    board = d.get("board_name") or d.get("product_name") or "PC"
    vendor = (d.get("board_vendor") or d.get("sys_vendor") or "").split()[0] if (d.get("board_vendor") or d.get("sys_vendor")) else ""
    rear = [{"id": "eth", "kind": "rj45", "mark": "⊞", "label": "LAN", "role": "eth"}]
    usb_map, front_usb = {}, None
    phys = phys_usb_ports() if not IS_WIN else []
    if any(p_["panel"] in ("front", "top", "back") for p_ in phys):
        # прошивка говорит, где какой разъём — раскладываем и сразу привязываем, без калибровки
        front_usb = []
        n_r = n_f = 0
        for p_ in phys:
            fr = p_["panel"] in ("front", "top")
            if fr:
                n_f += 1
                pid = f"f_usb{n_f}"
                front_usb.append({"id": pid, "kind": "usbc" if p_["typec"] else "usb", "mark": "⇆" if p_["typec"] else "SS",
                                  "label": ("USB-C F" if p_["typec"] else "USB F") + str(n_f)})
            else:
                n_r += 1
                pid = f"usb{n_r}"
                rear.append({"id": pid, "kind": "usbc" if p_["typec"] else "usb", "mark": "⇆" if p_["typec"] else "SS",
                             "label": ("USB-C " if p_["typec"] else "USB ") + str(n_r)})
            for k in p_["keys"]:
                usb_map[f"lap:{k}"] = pid
    else:
        rear += [{"id": f"usb{i}", "kind": "usb", "mark": "SS", "label": f"USB {i}"} for i in range(1, 5)]
    rear += [{"id": "a_in", "kind": "audio", "label": "Line In", "mark": "🎧", "color": "#4a90e2"},
             {"id": "a_out", "kind": "audio", "label": "Line Out", "mark": "🎧", "role": "jack", "color": "#5cb85c"},
             {"id": "a_mic", "kind": "audio", "label": "Mic", "mark": "🎤", "color": "#e87fb0"}]
    if front_usb is None:
        front_usb = [{"id": "f_usb1", "kind": "usb", "mark": "SS", "label": "USB F1"}, {"id": "f_usb2", "kind": "usb", "mark": "SS", "label": "USB F2"}]
    front = front_usb + [{"id": "f_audio", "kind": "audio", "label": "🎧", "mark": "🎧"}, {"id": "f_mic", "kind": "audio", "label": "🎤", "mark": "🎤"}]
    for g, lst in (("rear", rear), ("front", front)):
        for i, p_ in enumerate(lst):
            p_.update(g=g, x=round((i + 0.5) / len(lst), 3))
    return {"id": "auto", "name": f"{vendor} {board}".strip(), "auto": True, "desktop": True, "theme": "generic",
            "brand": vendor.upper() if len(vendor) <= 4 else vendor.title(), "footer": f"{vendor} {board}".strip(),
            "match": {"dmi": [board]}, "note": "Auto-generated desktop: check against the motherboard manual.",
            "groups": [{"id": "rear", "row": 1, "w": 0.68, "height": 62,
                        "title": {lg: f"{board} · {TR['b_rear'][lg]}" for lg in LANGS}},
                       {"id": "front", "row": 2, "w": 0.5, "height": 62, "title": TR["b_fpanel"]}],
            "ports": rear + front, "usb": usb_map}


def brand_of(d=None):
    d = d or dmi()
    text = " ".join(d.values())
    for kw, brand, theme in BRANDS:
        if kw.lower() in text.lower():
            return brand, theme
    return (d.get("sys_vendor") or "Laptop").split()[0].title(), "generic"


def generic_profile():
    """Автосхема для ноутбука без профиля: порты из того, что видит система (USB/USB-C с привязкой,
    HDMI, LAN, аудио, кард-ридер, камера), разложенные по бокам. Основа для своего профиля (make-profile)."""
    d = dmi()
    brand, theme = brand_of(d)
    model = d["product_version"] if d["product_version"] and d["product_version"].lower() not in ("none", "default string") else d["product_name"]
    phys = phys_usb_ports()
    hdmi = [os.path.basename(c).split("-", 1)[1] for c in glob.glob("/sys/class/drm/card*-HDMI-A-*")]
    lan = any("/usb" not in os.path.realpath(f"{n}/device") for n in glob.glob("/sys/class/net/en*") if os.path.exists(f"{n}/device"))
    sd = bool(glob.glob("/sys/bus/pci/drivers/rtsx_pci/0000:*") or glob.glob("/sys/bus/pci/drivers/sdhci-pci/0000:*")
              or glob.glob("/sys/bus/platform/drivers/rtsx_pci_sdmmc/*") or glob.glob("/sys/bus/usb/drivers/rtsx_usb/*"))
    jack = any("USB" not in rd(f"{c}/id") for c in glob.glob("/proc/asound/card[0-9]*") if os.path.exists(f"{c}/id"))
    cam = bool(glob.glob("/dev/video*"))
    left, right = [], []
    left.append({"id": "power", "kind": "barrel_dot", "mark": "⎓", "label": "@power", "role": "power"})
    if lan:
        left.append({"id": "eth", "kind": "rj45", "mark": "⊞", "label": "LAN", "role": "eth"})
    for i, h in enumerate(hdmi):
        left.append({"id": f"hdmi{i + 1}", "kind": "hdmi", "mark": "HDMI", "label": "HDMI", "video": True, "drm": [h]})
    usb_map, n_usb, n_c = {}, 0, 0
    # стороны: по ACPI (_PLD), если оно есть и не «unknown»; иначе поочерёдно (больше портов — слева)
    known = [p for p in phys if p["panel"] in ("left", "right")]
    for i, ph in enumerate(phys):
        side = ph["panel"] if len(known) == len(phys) and ph["panel"] in ("left", "right") else ("left" if i % 2 == 0 else "right")
        if ph["typec"]:
            n_c += 1
            pid, port = f"usbc{n_c}", {"kind": "usbc", "mark": "⇆", "label": "USB-C" if n_c == 1 else f"USB-C {n_c}"}
        else:
            n_usb += 1
            pid, port = f"usb{n_usb}", {"kind": "usb", "mark": "SS", "label": "USB" if n_usb == 1 else f"USB {n_usb}"}
        (left if side == "left" else right).append(dict(port, id=pid))
        for k in ph["keys"]:
            usb_map[f"lap:{k}"] = pid
    if jack:
        right.insert(0, {"id": "audio", "kind": "audio", "mark": "🎧", "label": "@audio", "role": "jack"})
    if sd:
        right.insert(1 if jack else 0, {"id": "sd", "kind": "sdslot", "mark": "SD", "label": "@card", "role": "card"})
    for kind, base in (("usb", "USB"), ("usbc", "USB-C"), ("hdmi", "HDMI")):  # нумерация слева направо, если их несколько
        same = [p_ for p_ in left + right if p_["kind"] == kind]
        for i, p_ in enumerate(same):
            p_["label"] = base if len(same) == 1 else f"{base} {i + 1}"
    vents = len(right) <= 3
    ports = []
    for g, lst, span in (("left", left, 1.0), ("right", right, 0.42 if vents else 1.0)):
        for i, p_ in enumerate(lst):
            p_.update(g=g, x=round((i + 0.5) / len(lst) * span, 3))
            ports.append(p_)
    nl, nr = max(1, len(left)), max(1, len(right) + (3 if vents else 0))
    groups = []
    if cam:
        groups.append({"id": "bezel", "row": -1, "w": 1.0, "height": 56, "bezel": True, "title": "bezel"})
    groups += [{"id": "left", "row": 1, "w": round(nl / (nl + nr), 2), "height": 62,
                "title": {"uk": f"{brand} · лівий бік", "ru": f"{brand} · левый бок", "en": f"{brand} · left side"}},
               {"id": "right", "row": 1, "w": round(nr / (nl + nr), 2), "height": 62,
                "title": {"uk": "правий бік", "ru": "правый бок", "en": "right side"}, **({"vents": [0.46, 0.96]} if vents else {})}]
    return {"id": "auto", "name": f"{d['sys_vendor']} {model}".strip(), "auto": True, "theme": theme, "brand": brand,
            "footer": f"{d['sys_vendor'].split()[0] if d['sys_vendor'] else ''} {model}".strip(),
            "match": {"dmi": [model]}, "note": "Auto-generated: check the order of ports against a photo.",
            "groups": groups, "ports": ports, "usb": usb_map}


def select_profiles(cfg, devs):
    det_dock, det_laptop = detect_profiles(cfg, devs)
    docks = {p["id"]: p for p in load_profiles("docks", shared=True)}
    laptops = {p["id"]: p for p in load_profiles("laptops", shared=True)}
    dc = cfg.get("dock_choice", "auto")
    dock = None if dc == "none" else docks.get(dc) if dc != "auto" else (det_dock or docks.get(cfg.get("dock")))
    lc = cfg.get("laptop_choice", "auto")
    laptop = laptops.get(lc) if lc != "auto" else det_laptop
    if laptop is None and lc in ("auto", "generic"):
        laptop = generic_desktop() if is_desktop() else generic_profile()  # профиля нет — схема по тому, что видит система
    # копии только двух выбранных профилей (кеш общий — менять его нельзя)
    return (copy.deepcopy(dock) if dock and not dock.get("auto") else dock), \
        (copy.deepcopy(laptop) if laptop and not laptop.get("auto") else laptop)


def peer_of(name):
    """Companion port (USB 3 <-> USB 2 of the same connector) via /sys/.../portN/peer."""
    if "-" not in name:
        return None
    if "." in name:
        parent, _, num = name.rpartition(".")
        port_dir = f"/sys/bus/usb/devices/{parent}/{parent}:1.0/{parent}-port{num}"
    else:
        bus, num = name.split("-")
        port_dir = f"/sys/bus/usb/devices/usb{bus}/{bus}-0:1.0/usb{bus}-port{num}"
    link = os.path.join(port_dir, "peer")
    if not os.path.exists(link):
        return None
    m = re.search(r"/(usb(\d+)|([\d.-]+)):1\.0/(?:usb\d+|[\d.-]+)-port(\d+)$", os.path.realpath(link))
    if not m:
        return None
    if m.group(2):
        return f"{m.group(2)}-{m.group(4)}"
    if m.group(3).endswith("-0"):
        return f"{m.group(3)[:-2]}-{m.group(4)}"
    return f"{m.group(3)}.{m.group(4)}"


USB_CLASS = {"01": "🔊", "02": "📡", "03": "⌨️", "06": "📷", "07": "🖨", "08": "💾", "09": "🔀", "0e": "🎥", "e0": "📶", "ff": "🔧"}
VENDOR_ICON = {"045e": "🎮", "057e": "🎮", "054c": "🎮", "28de": "🎮"}


def phone_modes(d):
    """Режимы телефона по интерфейсам: MTP/PTP/ADB/модем/MIDI."""
    modes = []
    for cls, sub, proto, name in d.get("ifaces", []):
        n = name.upper()
        if "MTP" in n:
            modes.append("mode_mtp")
        elif cls == "06" or "PTP" in n:
            modes.append("mode_ptp")
        elif (cls, sub, proto) == ("ff", "42", "01"):
            modes.append("mode_adb")
        elif (cls, sub, proto) in (("e0", "01", "03"), ("ef", "04", "01")) or (cls == "02" and sub in ("02", "0d", "06")):
            modes.append("mode_tether")
        elif cls == "01" and sub == "03":
            modes.append("mode_midi")
    return list(dict.fromkeys(modes))


def dev_key(d):
    return f"{d['vid']}:{d['pid']}:{d.get('serial') or '-'}"


def usb_icon(d):
    if {"mode_mtp", "mode_adb", "mode_tether"} & set(phone_modes(d)):
        return "📱"
    if (d["vid"], d["pid"]) == ("258a", "002f"):
        return "🖱"  # приёмник мыши SinoWealth (у VID 258a в целом — клавиатуры)
    if d["vid"] in VENDOR_ICON:
        return VENDOR_ICON[d["vid"]]
    protos = {(i[0], i[2]) for i in d.get("ifaces", [])}
    if ("03", "02") in protos and ("03", "01") not in protos:
        return "🖱"  # HID-мышь
    cls = d["cls"] if d["cls"] not in ("00", "ef") else d["ifcls"]
    return USB_CLASS.get(cls, "🔌")


def speed_text(s):
    return {"1.5": "USB 1", "12": "USB 1", "480": "USB 2", "5000": "USB 3 · 5G", "10000": "USB 3 · 10G",
            "20000": "USB 3 · 20G"}.get(s, "")


def dock_roots(devs, dock):
    hub_ids = set((dock or {}).get("usb_hubs", {}))
    hubs = [n for n, d in devs.items() if f"{d['vid']}:{d['pid']}" in hub_ids]
    return [n for n in hubs if not any(n.startswith(o + ".") for o in hubs if o != n)], hub_ids


def port_key(name, devs, roots, dock):
    """Ключ порта: путь через встроенные хабы дока до порта, в который воткнуто устройство
    (внутри дока бывают вложенные хабы: 1-1 → 1-1.2 → 1-1.2.3). Чужой разветвитель — по его порту."""
    hub_ids = set((dock or {}).get("usb_hubs", {}))
    for r in roots:
        if name.startswith(r + "."):
            d = devs[r]
            tag = "dock3" if (dock or {}).get("usb_hubs", {}).get(f"{d['vid']}:{d['pid']}") == "usb3" else "dock2"
            segs = name[len(r) + 1:].split(".")
            depth = 1
            for i in range(1, len(segs)):  # спускаемся, пока предок — хаб самого дока
                anc = r + "." + ".".join(segs[:i])
                if anc in devs and f"{devs[anc]['vid']}:{devs[anc]['pid']}" in hub_ids:
                    depth = i + 1
                else:
                    break
            return tag + "." + ".".join(segs[:depth]), True
    return "lap:" + name.split(".")[0], False


def scan_usb(dock, devs=None):
    devs = devs or usb_devices()
    roots, hub_ids = dock_roots(devs, dock)
    out = []
    for n, d in devs.items():
        if n.startswith("usb") or f"{d['vid']}:{d['pid']}" in hub_ids:
            continue
        if "11" in (d["cls"], d["ifcls"]) or f"{d['vid']}:{d['pid']}" in set((dock or {}).get("internal_usb", [])):
            continue  # служебные устройства: Billboard (USB-C), встроенная звуковая карта дока
        key, on_dock = port_key(n, devs, roots, dock)
        top = n.split(".")[0]
        if not on_dock and devs.get(top, {}).get("removable") == "fixed":
            continue  # built-in: camera, Bluetooth, fingerprint reader
        out.append(dict(d, key=key, dock=on_dock))
    return out, bool(roots), devs, roots


def edid_name(raw):
    if len(raw) < 128:
        return ""
    for i in range(54, 126, 18):
        blk = raw[i:i + 18]
        if blk[:3] == b"\0\0\0" and blk[3] == 0xFC:
            return blk[5:18].split(b"\n")[0].decode("ascii", "replace").strip()
    m = (raw[8] << 8) | raw[9]
    return "".join(chr(((m >> s) & 31) + 64) for s in (10, 5, 0))


def drm_mst_path(card, connector_id):
    """Свойство PATH коннектора DRM (напр. «mst:3-1» — порт 1 MST-хаба дока). Имена DP-3/DP-4… у MST
    меняются при каждом подключении, а PATH привязан к физическому разъёму. Нужен доступ к /dev/dri (сеанс)."""
    import ctypes
    import fcntl

    def iowr(nr, size):
        return (3 << 30) | (size << 16) | (ord("d") << 8) | nr

    class ObjProps(ctypes.Structure):
        _fields_ = [("props", ctypes.c_uint64), ("vals", ctypes.c_uint64), ("count", ctypes.c_uint32),
                    ("obj_id", ctypes.c_uint32), ("obj_type", ctypes.c_uint32), ("pad", ctypes.c_uint32)]

    class GetProp(ctypes.Structure):
        _fields_ = [("values", ctypes.c_uint64), ("enums", ctypes.c_uint64), ("prop_id", ctypes.c_uint32),
                    ("flags", ctypes.c_uint32), ("name", ctypes.c_char * 32), ("cv", ctypes.c_uint32), ("ce", ctypes.c_uint32)]

    class Blob(ctypes.Structure):
        _fields_ = [("blob_id", ctypes.c_uint32), ("length", ctypes.c_uint32), ("data", ctypes.c_uint64)]
    try:
        fd = os.open(f"/dev/dri/{card}", os.O_RDONLY)
    except OSError:
        return ""
    try:
        op = ObjProps(0, 0, 0, connector_id, 0xC0C0C0C0, 0)
        fcntl.ioctl(fd, iowr(0xB9, ctypes.sizeof(ObjProps)), op)
        ids, vals = (ctypes.c_uint32 * op.count)(), (ctypes.c_uint64 * op.count)()
        op.props, op.vals = ctypes.addressof(ids), ctypes.addressof(vals)
        fcntl.ioctl(fd, iowr(0xB9, ctypes.sizeof(ObjProps)), op)
        for pid, v in zip(ids, vals):
            gp = GetProp(); gp.prop_id = pid
            fcntl.ioctl(fd, iowr(0xAA, ctypes.sizeof(GetProp)), gp)
            if gp.name == b"PATH" and v:
                b = Blob(v, 0, 0)
                fcntl.ioctl(fd, iowr(0xAC, ctypes.sizeof(Blob)), b)
                buf = ctypes.create_string_buffer(b.length); b.data = ctypes.addressof(buf)
                fcntl.ioctl(fd, iowr(0xAC, ctypes.sizeof(Blob)), b)
                return buf.raw.rstrip(b"\0").decode()
    except OSError:
        return ""
    finally:
        os.close(fd)
    return ""


PERF = bool(os.environ.get("DOCKWATCH_PERF"))  # замер: время кадра и опроса → /tmp/dockwatch-perf.log
_PERF_LAST = {}


def perf_log(what, t0):
    now = time.perf_counter()
    gap = now - _PERF_LAST.get(what, now)
    _PERF_LAST[what] = now
    with open("/tmp/dockwatch-perf.log", "a") as f:
        f.write(f"{time.time():.3f} {what} {1000 * (now - t0):.1f}ms gap={1000 * gap:.0f}ms\n")


_CPU = {"prev": None}
_MEMSLOTS = {}


def mem_slots():
    """Слоты памяти из базы udev (без root): [размер в байтах или 0 для пустого слота]."""
    if "v" not in _MEMSLOTS:
        out = []
        try:
            # свойства памяти висят на устройстве DMI — спрашиваем только его (4 мс вместо ~300 мс на всю базу)
            txt = subprocess.run(["udevadm", "info", "-q", "property", "-p", "/devices/virtual/dmi/id"],
                                 capture_output=True, text=True, timeout=5).stdout
            if "MEMORY_DEVICE_" not in txt:
                txt = subprocess.run(["udevadm", "info", "-e"], capture_output=True, text=True, timeout=5).stdout
            n = re.search(r"MEMORY_ARRAY_NUM_DEVICES=(\d+)", txt)
            sizes = {int(i): int(v) for i, v in re.findall(r"MEMORY_DEVICE_(\d+)_SIZE=(\d+)", txt)}
            out = [sizes.get(i, 0) for i in range(int(n.group(1)) if n else (max(sizes) + 1 if sizes else 0))]
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        _MEMSLOTS["v"] = out
    return _MEMSLOTS["v"]


def sys_stats():
    """Для «рентгена» в 3D: загрузка CPU, память, диск — без root."""
    import shutil
    out = {}
    try:
        f = open("/proc/stat").readline().split()[1:]
        v = list(map(int, f))
        idle, total = v[3] + (v[4] if len(v) > 4 else 0), sum(v)
        if _CPU["prev"]:
            di, dt_ = idle - _CPU["prev"][0], total - _CPU["prev"][1]
            out["cpu"] = round(100 * (1 - di / dt_)) if dt_ > 0 else 0
        _CPU["prev"] = (idle, total)
        mi = dict((l.split(":")[0], int(l.split()[1])) for l in open("/proc/meminfo") if l.split()[1].isdigit())
        out["mem_total"], out["mem_used"] = mi["MemTotal"] * 1024, (mi["MemTotal"] - mi.get("MemAvailable", 0)) * 1024
        out["mem_slots"] = mem_slots()
        du = shutil.disk_usage("/")
        out["disk_total"], out["disk_used"] = du.total, du.used
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return out


_MIR = {"t": -99.0, "busy": False}
import tempfile  # noqa: E402
MIRROR = os.path.join(tempfile.gettempdir(), f"dockwatch-screen-{user_tag()}.png")


def mirror_screen():
    """Снимок рабочего стола для экрана 3D-модели (без root): spectacle (KDE), grim (wlroots/Hyprland), gnome-screenshot."""
    import shutil
    if _MIR["busy"] or time.monotonic() - _MIR["t"] < 8:
        return
    _MIR["busy"] = True
    try:
        tmp = MIRROR + ".tmp.png"
        if shutil.which("spectacle") and "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
            cmd = ["spectacle", "-b", "-n", "-f", "-o", tmp]
        elif shutil.which("grim") and os.environ.get("WAYLAND_DISPLAY"):
            cmd = ["grim", "-s", "0.5", tmp]
        elif shutil.which("gnome-screenshot"):
            cmd = ["gnome-screenshot", "-f", tmp]
        else:
            return
        subprocess.run(cmd, capture_output=True, timeout=10)
        if os.path.exists(tmp):
            os.replace(tmp, MIRROR)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        _MIR["t"] = time.monotonic(); _MIR["busy"] = False


_IPH = {"busy": set(), "failed": {}}


def internals_photo(lap):
    """Фото внутренностей для рентгена: ~/.config/dockwatch/internals/<id>.jpg (своё), иначе скачанное по ссылке из профиля
    ("top" → "xray" → "url", с обрезкой "crop" и зеркалом "mirror": снимок снизу → вид сверху). В репозиторий фото не кладём."""
    lid = (lap or {}).get("id", "")
    for ext in ("jpg", "jpeg", "png", "webp"):
        f = os.path.join(CONFIG_DIR, "internals", f"{lid}.{ext}")
        if os.path.isfile(f):
            return f
    xr = ((lap or {}).get("top") or {}).get("xray") or {}
    if not xr.get("url"):
        return ""
    cache = os.path.join(CONFIG_DIR, "internals", "cache", f"{lid}.jpg")
    if os.path.isfile(cache):
        return cache
    if lid not in _IPH["busy"] and time.monotonic() - _IPH["failed"].get(lid, -1e9) > 300:  # после ошибки — повтор через 5 мин
        _IPH["busy"].add(lid)
        import threading

        def fetch():
            import urllib.request
            try:
                req = urllib.request.Request(xr["url"], headers={"User-Agent": "Mozilla/5.0 dockwatch"})
                data = b""
                for _ in range(3):  # медленная сеть — несколько попыток
                    try:
                        data = urllib.request.urlopen(req, timeout=45).read()
                        break
                    except OSError:
                        time.sleep(2)
                from PySide6.QtGui import QImage
                img = QImage.fromData(data)
                if img.isNull():
                    raise ValueError("bad image")
                if xr.get("crop"):
                    l_, t_, r_, b_ = xr["crop"]
                    img = img.copy(l_, t_, r_ - l_, b_ - t_)
                if xr.get("mirror"):
                    img = img.mirrored(True, False)
                os.makedirs(os.path.dirname(cache), exist_ok=True)
                img.save(cache + ".tmp.jpg", "JPG", 90)
                os.replace(cache + ".tmp.jpg", cache)
            except Exception:
                _IPH["failed"][lid] = time.monotonic()
            finally:
                _IPH["busy"].discard(lid)
        threading.Thread(target=fetch, daemon=True).start()
    return ""


XRAY_L14 = {"cpu": [0.375, 0.235], "ram": [[0.42, 0.325, 0.64, 0.45], [0.13, 0.325, 0.36, 0.45]], "ssd": [0.64, 0.64, 0.92, 0.80],
            "battery": [0.08, 0.48, 0.60, 0.95], "fans": [[0.805, 0.35, 0.108]],
            "wifi": [0.13, 0.12, 0.20, 0.25]}


_WP = {"t": -99.0, "path": ""}


def wallpaper_path():
    """Обои рабочего стола: KDE Plasma, Hyprland (hyprpaper / swww), GNOME. '' — не нашли."""
    if time.monotonic() - _WP["t"] < 30:
        return _WP["path"]
    _WP["t"] = time.monotonic()
    path = ""
    try:
        f = os.path.expanduser("~/.config/plasma-org.kde.plasma.desktop-appletsrc")
        if os.path.exists(f):  # обои рабочего стола экрана 0 (а не панели/другой «комнаты»)
            cont, cur = {}, None
            for line in open(f, errors="replace"):
                line = line.strip()
                m = re.match(r"^\[Containments\]\[(\d+)\](.*)$", line)
                if m:
                    cur = (m.group(1), m.group(2))
                    cont.setdefault(m.group(1), {})
                    continue
                if cur and "=" in line:
                    k_, v_ = line.split("=", 1)
                    c_ = cont[cur[0]]
                    if cur[1] == "" and k_ in ("plugin", "lastScreen"):
                        c_[k_] = v_
                    elif cur[1].startswith("[Wallpaper]") and k_ == "Image":
                        c_["image"] = v_.replace("file://", "")
            desk = [c_ for c_ in cont.values() if c_.get("image") and c_.get("plugin") in ("org.kde.plasma.folder", "org.kde.desktopcontainment")]
            desk.sort(key=lambda c_: c_.get("lastScreen") != "0")
            path = (desk or [c_ for c_ in cont.values() if c_.get("image")] or [{}])[0].get("image", "")
        if not path:
            f = os.path.expanduser("~/.config/hypr/hyprpaper.conf")
            if os.path.exists(f):
                m = re.findall(r"^\s*wallpaper\s*=\s*[^,]*,\s*(.+)$", open(f).read(), re.M)
                path = m[-1].strip() if m else ""
        if not path:
            r = subprocess.run(["swww", "query"], capture_output=True, text=True, timeout=2).stdout
            m = re.search(r"image: (.+)$", r, re.M)
            path = m.group(1).strip() if m else ""
    except (OSError, subprocess.SubprocessError):
        pass
    if not path:
        try:
            r = subprocess.run(["gsettings", "get", "org.gnome.desktop.background", "picture-uri"], capture_output=True, text=True,
                               timeout=2).stdout.strip().strip("'")
            path = r.replace("file://", "")
        except (OSError, subprocess.SubprocessError):
            pass
    path = os.path.expanduser(path)
    if os.path.isdir(path):  # пакет обоев KDE: contents/images/<размер>.jpg — берём самый большой
        imgs = sorted(glob.glob(os.path.join(path, "contents", "images", "*")), key=os.path.getsize)
        path = imgs[-1] if imgs else ""
    _WP["path"] = path if path and os.path.isfile(path) else ""
    return _WP["path"]


_DM = {"t": -99.0, "modes": {}}


def display_modes():
    """Текущий режим мониторов (разрешение, частота, масштаб) от композитора: KDE, Hyprland, wlroots, X11.
    {коннектор: (w, h, hz, scale)}; обновляется раз в 5 с (в трее — раз в 30 с)."""
    import shutil
    if time.monotonic() - _DM["t"] < (5 if _UI["visible"] else 30):   # в трее — реже (это запуск kscreen-doctor/hyprctl)
        return _DM["modes"]
    _DM["t"] = time.monotonic()
    out = {}

    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
    try:
        if shutil.which("kscreen-doctor") and os.environ.get("XDG_CURRENT_DESKTOP", "").upper().find("KDE") >= 0:
            for o in json.loads(run("kscreen-doctor", "-j") or "{}").get("outputs", []):
                m = next((m for m in o.get("modes", []) if m.get("id") == o.get("currentModeId")), None)
                if o.get("enabled") and m:
                    out[o["name"]] = (m["size"]["width"], m["size"]["height"], m["refreshRate"], o.get("scale", 1))
        elif shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            for o in json.loads(run("hyprctl", "monitors", "-j") or "[]"):
                out[o["name"]] = (o["width"], o["height"], o["refreshRate"], o.get("scale", 1))
        elif shutil.which("wlr-randr") and os.environ.get("WAYLAND_DISPLAY"):
            for o in json.loads(run("wlr-randr", "--json") or "[]"):
                m = next((m for m in o.get("modes", []) if m.get("current")), None)
                if o.get("enabled") and m:
                    out[o["name"]] = (m["width"], m["height"], m["refresh"], o.get("scale", 1))
        elif shutil.which("xrandr") and os.environ.get("DISPLAY"):
            name = None
            for line in run("xrandr", "--query").splitlines():
                if " connected" in line:
                    name = line.split()[0]
                elif name and "*" in line:
                    res, *rates = line.split()
                    hz = next((r for r in rates if "*" in r), "0").strip("*+")
                    w, h = res.split("x")[:2]
                    out[name] = (int(w), int(h.split("i")[0]), float(hz or 0), 1)
                    name = None
    except (ValueError, KeyError, TypeError):
        pass
    _DM["modes"] = out
    return out


def mode_text(conn, fallback):
    m = display_modes().get(conn) or display_modes().get(conn.replace("-A-", "-"))  # xrandr: HDMI-1, DRM: HDMI-A-1
    if not m:
        return fallback
    w, h, hz, sc = m
    return f"{w}×{h} · {hz:.0f} Hz" + (f" · ×{sc:g}" if sc and abs(sc - 1) > 0.01 else "")


def _igpu_cards():
    """Номера DRM-карт встроенной графики (Intel), если в системе есть ещё и дискретная: их разъёмы — на материнке."""
    def key():
        cards = {}
        for c in glob.glob("/sys/class/drm/card[0-9]"):
            v = rd(f"{c}/device/vendor")
            if v:
                cards[os.path.basename(c)] = v
        return {c for c, v in cards.items() if v == "0x8086"} if any(v != "0x8086" for v in cards.values()) else set()
    return ttl_cache("igpu_cards", 300, key)


def video_outputs():
    out = {}
    igpu = _igpu_cards()
    for p in sorted(glob.glob("/sys/class/drm/card*-*")):
        card, conn = os.path.basename(p).split("-", 1)
        if conn.startswith(("eDP", "LVDS", "Writeback", "DSI")):
            continue
        if card in igpu:
            conn = "MB-" + conn  # монитор в разъёме материнки (встроенная графика), а не видеокарты
        try:
            with open(f"{p}/edid", "rb") as f:
                raw = f.read()
        except OSError:
            raw = b""
        modes = rd(f"{p}/modes").splitlines()
        connected = rd(f"{p}/status") == "connected"
        path = ""
        if connected and rd(f"{p}/connector_id").isdigit():
            path = drm_mst_path(os.path.basename(p).split("-")[0], int(rd(f"{p}/connector_id")))
        out[conn] = {"conn": conn, "connected": connected, "monitor": edid_name(raw),
                     "mode": modes[0] if modes else "", "edid": len(raw),
                     "mst": ("mst:" + path.rsplit("-", 1)[-1]) if path.startswith("mst:") else ""}
    return out


def ethernet(cfg):
    names = [cfg["eth"]] if cfg.get("eth") else sorted(os.path.basename(p) for p in glob.glob("/sys/class/net/en*"))
    for n in names:
        p = f"/sys/class/net/{n}"
        if os.path.exists(p):
            up = rd(f"{p}/carrier") == "1"
            return {"up": up, "speed": rd(f"{p}/speed") if up else "",
                    "rx": int(rd(f"{p}/statistics/rx_bytes", "0") or 0), "tx": int(rd(f"{p}/statistics/tx_bytes", "0") or 0)}
    return {"up": False, "speed": "", "rx": 0, "tx": 0}


def power():
    ac = any(rd(f"{p}/online") == "1" for p in glob.glob("/sys/class/power_supply/*") if rd(f"{p}/type") == "Mains")
    bat = next(iter(glob.glob("/sys/class/power_supply/BAT*")), None)
    w = 0.0
    if bat:
        if rd(f"{bat}/power_now"):
            w = int(rd(f"{bat}/power_now")) / 1e6
        elif rd(f"{bat}/current_now") and rd(f"{bat}/voltage_now"):
            w = int(rd(f"{bat}/current_now")) * int(rd(f"{bat}/voltage_now")) / 1e12
    wh = rd(f"{bat}/energy_now") if bat else ""
    return {"ac": ac, "status": rd(f"{bat}/status") if bat else "", "watts": round(w, 1), "pct": rd(f"{bat}/capacity") if bat else "",
            "wh": round(int(wh) / 1e6, 2) if wh.isdigit() else None}


def docked_flag():
    for p in glob.glob("/sys/devices/platform/dock.*/docked"):
        return rd(p) == "1"
    return None


_PREV = {}


def rate(key, value):
    """Скорость изменения счётчика (в секунду) между вызовами."""
    t = time.monotonic()
    old = _PREV.get(key)
    _PREV[key] = (t, value)
    if not old or t <= old[0] or value < old[1]:
        return 0.0
    return (value - old[1]) / (t - old[0])


def in_usb_path(path, name):
    return f"/{name}/" in path or path.endswith(f"/{name}")


def usb_disks(name):
    """Блочные устройства (sdX) этого USB-устройства."""
    return [os.path.basename(b) for b in glob.glob("/sys/block/sd*") if in_usb_path(os.path.realpath(b), name)]


def usb_stats(name):
    """Что можно узнать о нагрузке USB-устройства без root: заявленный ток, диск (чтение/запись), сеть.
    Возвращает (текст, суммарная скорость байт/с)."""
    p = f"/sys/bus/usb/devices/{name}"
    out = []
    total = 0.0
    mp = rd(f"{p}/bMaxPower")
    if mp and mp not in ("0mA", "0"):
        out.append("⚡ " + mp.replace("mA", " mA"))
    rx = tx = 0.0
    disk = False
    for b in glob.glob("/sys/block/sd*"):
        if in_usb_path(os.path.realpath(b), name):
            f = rd(f"{b}/stat").split()
            if len(f) > 6:
                disk = True
                rx += rate(f"blk-r-{b}", int(f[2]) * 512)
                tx += rate(f"blk-w-{b}", int(f[6]) * 512)
    if disk:
        out.append(f"💾 ↓{human(rx)}{tr('per_s')} ↑{human(tx)}{tr('per_s')}")
        total += rx + tx
    for n in glob.glob("/sys/class/net/*"):
        dev = os.path.join(n, "device")
        if os.path.exists(dev) and in_usb_path(os.path.realpath(dev), name):
            r = rate(f"net-r-{n}", int(rd(f"{n}/statistics/rx_bytes", "0") or 0))
            w = rate(f"net-w-{n}", int(rd(f"{n}/statistics/tx_bytes", "0") or 0))
            out.append(f"🌐 ↓{human(r)}{tr('per_s')} ↑{human(w)}{tr('per_s')}")
            total += r + w
    return " · ".join(out), total


def disk_parts(disk):
    """Разделы диска: [(dev, mountpoint, label)] через lsblk (без root)."""
    try:
        j = json.loads(subprocess.run(["lsblk", "-J", "-o", "NAME,MOUNTPOINT,LABEL,TYPE", f"/dev/{disk}"],
                                      capture_output=True, text=True, timeout=3).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    out = []

    def walk(n):
        if n.get("type") in ("part", "disk") and (n.get("type") == "part" or not n.get("children")):
            out.append(("/dev/" + n["name"], n.get("mountpoint") or "", n.get("label") or ""))
        for c in n.get("children", []) or []:
            walk(c)
    for n in j.get("blockdevices", []):
        walk(n)
    return out


def mounted(disk):
    return [m for _, m, _ in disk_parts(disk) if m]


def eject_disk(disk):
    """Размонтировать все разделы и обесточить (udisks, через polkit — без root). Возвращает текст ошибки или ''."""
    for dev, mnt, _ in disk_parts(disk):
        if mnt:
            r = subprocess.run(["udisksctl", "unmount", "-b", dev], capture_output=True, text=True)
            if r.returncode:
                return (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout) else "unmount"
    if not disk.startswith("mmcblk"):  # кард-ридер обесточивать не нужно — он встроенный
        subprocess.run(["udisksctl", "power-off", "-b", f"/dev/{disk}"], capture_output=True, text=True)
    return ""


def open_disk(disk):
    parts = disk_parts(disk)
    mnt = next((m for _, m, _ in parts if m), "")
    if not mnt and parts:
        r = subprocess.run(["udisksctl", "mount", "-b", parts[0][0]], capture_output=True, text=True)
        m = re.search(r" at (.+?)\.?$", r.stdout.strip())
        mnt = m.group(1) if m else ""
    if mnt:
        open_path(mnt)


def battery_info():
    return ttl_cache("battery_info", 30, _battery_info)


def _battery_info():
    bat = next(iter(glob.glob("/sys/class/power_supply/BAT*")), None)
    if not bat:
        return {}
    full = rd(f"{bat}/energy_full") or rd(f"{bat}/charge_full")
    design = rd(f"{bat}/energy_full_design") or rd(f"{bat}/charge_full_design")
    wear = round(100 - int(full) * 100 / int(design)) if full and design and int(design) else None
    end = rd(f"{bat}/charge_control_end_threshold")
    return {"wear": wear, "cycles": rd(f"{bat}/cycle_count"), "limit": int(end) if end.isdigit() and int(end) < 100 else None}


_TRIM = {"t": 0.0}


def trim_memory():
    """Окно спрятано: собрать мусор и вернуть системе освобождённую память кучи (glibc malloc_trim)."""
    import gc
    gc.collect()
    if not IS_WIN:
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass


_UI = {"visible": True}   # окно на экране (ставит GUI-поток); в трее медленные команды реже


def net_info():
    return ttl_cache("net_info", 10 if _UI["visible"] else 30, _net_info)


def _net_info():
    """Wi-Fi (NetworkManager) и Bluetooth-устройства с зарядом — без root."""
    out = {"wifi": None, "bt": [], "inet": None}
    try:  # есть ли интернет (NetworkManager сам проверяет): без света роутер часто тоже молчит
        out["inet"] = subprocess.run(["nmcli", "networking", "connectivity"], capture_output=True, text=True, timeout=2).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        r = subprocess.run(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi"], capture_output=True, text=True, timeout=2).stdout
        for line in r.splitlines():
            a = line.split(":")
            if a[0] == "yes" and len(a) >= 3:
                out["wifi"] = (":".join(a[1:-1]), a[-1])
                break
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        r = subprocess.run(["bluetoothctl", "devices", "Connected"], capture_output=True, text=True, timeout=2).stdout
        for line in r.splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device":
                info = subprocess.run(["bluetoothctl", "info", parts[1]], capture_output=True, text=True, timeout=2).stdout
                m = re.search(r"Battery Percentage:.*\((\d+)\)", info)
                ic = re.search(r"Icon: (\S+)", info)
                out["bt"].append((parts[2], int(m.group(1)) if m else None, ic.group(1) if ic else ""))
    except (OSError, subprocess.SubprocessError):
        pass
    return out


_PP_MAP = {"performance": "performance", "balanced": "balanced", "low-power": "power-saver", "quiet": "power-saver"}


def power_profile(set_to=None):
    try:
        if set_to:
            subprocess.run(["powerprofilesctl", "set", set_to], capture_output=True, timeout=3)
        pp = rd("/sys/firmware/acpi/platform_profile")   # то же, что выставил power-profiles-daemon, без запуска процесса
        if pp in _PP_MAP:
            return _PP_MAP[pp]
        return subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


LID_DOT = "/sys/class/leds/tpacpi::lid_logo_dot/brightness"


def lid_dot_writable():
    return os.access(LID_DOT, os.W_OK)


def lid_dot(on):
    try:
        with open(LID_DOT, "w") as f:
            f.write("1" if on else "0")
    except OSError:
        pass


def lid_closed():
    return any("closed" in rd(p) for p in glob.glob("/proc/acpi/button/lid/*/state"))


SOUND_DIR = os.path.expanduser("~/.cache/dockwatch")


def chime(kind="in"):
    """Короткий сигнал: «вверх» при подключении, «вниз» при отключении. pw-play/paplay, без зависимостей."""
    import math
    import struct
    import wave
    f = os.path.join(SOUND_DIR, f"{kind}.wav")
    if not os.path.exists(f):
        os.makedirs(SOUND_DIR, exist_ok=True)
        rate, tones = 44100, ((880, 1320) if kind == "in" else (1320, 880))
        frames = bytearray()
        for hz in tones:
            n = int(rate * 0.07)
            for t in range(n):
                env = min(1, t / 300) * min(1, (n - t) / 900)
                frames += struct.pack("<h", int(9000 * env * math.sin(2 * math.pi * hz * t / rate)))
        with wave.open(f, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(frames))
    for player in (["pw-play", f], ["paplay", f], ["aplay", "-q", f]):
        try:
            subprocess.Popen(player, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue


def run_in_terminal(*args):
    """Открыть команду в терминале: Konsole, GNOME Terminal/Console, Ptyxis (Fedora), xterm…"""
    import shutil
    cmd = [sys.executable, ENTRY, *args]
    for term, pre in (("konsole", ["-e"]), ("ptyxis", ["--"]), ("gnome-terminal", ["--"]), ("kgx", ["--"]),
                      ("xfce4-terminal", ["-x"]), ("alacritty", ["-e"]), ("kitty", []), ("foot", []), ("xterm", ["-e"])):
        if shutil.which(term):
            subprocess.Popen([term, *pre, *cmd])
            return


HISTORY = os.path.expanduser("~/.local/share/dockwatch/history.log")


def log_event(text):
    try:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        with open(HISTORY, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + text + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- запланированные отключения питания (от плагина)
# Плагин может положить сюда свой график: dw._OUTAGE["spans"] = [(начало, конец, "off"|"maybe")] (секунды эпохи).
# Тогда ближайшее отключение видно в шапке и трее, за 15 минут приходит уведомление, в окне «Батарея» — штриховка.
_OUTAGE = {"spans": []}


def outage_next(now=None):
    """Текущее или ближайшее отключение по графіку: (начало, конец, вид) или None."""
    now = now or time.time()
    return next(((a, b, k) for a, b, k in _OUTAGE["spans"] if b > now), None)


DEV_SEEN = os.path.expanduser("~/.local/share/dockwatch/devices.json")
_DEVSEEN = {"keys": None, "data": None}


def dev_seen_update(devmap):
    """Когда что подключали: {ключ устройства: {"name", "first", "last", "count"}}. Пишется только при изменении набора
    подключённого (не на каждом опросе); окно «Пристрої» показывает «Раніше підключались»."""
    keys = frozenset(devmap)
    if keys == _DEVSEEN["keys"]:
        return
    if _DEVSEEN["data"] is None:
        try:
            with open(DEV_SEEN) as f:
                _DEVSEEN["data"] = json.load(f)
        except (OSError, ValueError):
            _DEVSEEN["data"] = {}
    data, now, old = _DEVSEEN["data"], int(time.time()), _DEVSEEN["keys"] or frozenset()
    for k in keys:
        e = data.setdefault(k, {"name": devmap[k], "first": now, "last": now, "count": 0})
        e["name"], e["last"] = devmap[k], now
        if k not in old:
            e["count"] = e.get("count", 0) + 1
    for k in old - keys:  # отключили — запомнить время
        if k in data:
            data[k]["last"] = now
    _DEVSEEN["keys"] = keys
    try:
        os.makedirs(os.path.dirname(DEV_SEEN), exist_ok=True)
        with open(DEV_SEEN + ".tmp", "w") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(DEV_SEEN + ".tmp", DEV_SEEN)
    except OSError:
        pass


def dev_seen_list(current=()):
    """[(имя, последний раз, сколько раз)] устройств, которых сейчас нет, новые сверху."""
    data = _DEVSEEN["data"]
    if data is None:
        try:
            with open(DEV_SEEN) as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
    for _ in range(3):  # словарь дописывает фоновый опрос — копия может не получиться с первого раза
        try:
            items = list(data.items())
            break
        except RuntimeError:
            items = []
    return sorted(((v.get("name", k), v.get("last", 0), v.get("count", 1)) for k, v in items if k not in current),
                  key=lambda x: -x[1])


def ago(ts):
    d = max(0, int(time.time() - ts))
    if d < 3600:
        return tr("ago_m", n=max(1, d // 60))
    if d < 86400:
        return tr("ago_h", n=d // 3600)
    return tr("ago_d", n=d // 86400)


BAT_LOG = os.path.expanduser("~/.local/share/dockwatch/battery.csv")
_BATLOG = {"t": 0.0, "key": None, "trimmed": 0.0}


def bat_log(pw):
    """История заряда для окна «Батарея»: раз в минуту (и сразу при смене сеть/батарея) строка «время,%,сеть,Вт».
    Хранится 14 дней — видно, когда выключали свет и сколько ноутбук продержался."""
    pct = str(pw.get("pct") or "")
    if not pct.isdigit():
        return
    now = time.time()
    key = (bool(pw.get("ac")), pw.get("status"))
    if now - _BATLOG["t"] < 60 and key == _BATLOG["key"]:
        return
    _BATLOG["t"], _BATLOG["key"] = now, key
    try:
        os.makedirs(os.path.dirname(BAT_LOG), exist_ok=True)
        if now - _BATLOG["trimmed"] > 86400:  # раз в сутки — выбросить старше 14 дней
            _BATLOG["trimmed"] = now
            if os.path.exists(BAT_LOG) and os.path.getsize(BAT_LOG) > 50000:
                with open(BAT_LOG) as f:
                    keep = [ln for ln in f if ln.split(",", 1)[0].isdigit() and int(ln.split(",", 1)[0]) > now - 14 * 86400]
                with open(BAT_LOG + ".tmp", "w") as f:
                    f.writelines(keep)
                os.replace(BAT_LOG + ".tmp", BAT_LOG)
        with open(BAT_LOG, "a") as f:
            f.write(f"{int(now)},{pct},{int(bool(pw.get('ac')))},{pw.get('watts') or 0}\n")
    except OSError:
        pass


def bat_history(hours=24):
    """[(время, %, сеть, Вт)] за последние часы."""
    since, out = time.time() - hours * 3600, []
    try:
        with open(BAT_LOG) as f:
            for ln in f:
                a = ln.strip().split(",")
                if len(a) >= 4 and a[0].isdigit() and int(a[0]) >= since:
                    try:
                        out.append((int(a[0]), int(a[1]), a[2] == "1", float(a[3])))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def bat_spans(hist, gap=600):
    """Периоды без сети (от батареи) по истории: [(начало, конец, % в начале, % в конце)]. Дыра в записях > gap — разрыв
    (ноутбук спал или был выключен)."""
    spans, cur = [], None
    for i, (t, pct, ac, _w) in enumerate(hist):
        if cur and (t - hist[i - 1][0] > gap):
            spans.append(tuple(cur)); cur = None
        if not ac:
            if cur is None:
                cur = [t, t, pct, pct]
            cur[1], cur[3] = t, pct
        elif cur:
            spans.append(tuple(cur)); cur = None
    if cur:
        spans.append(tuple(cur))
    return [s_ for s_ in spans if s_[1] - s_[0] >= 120]


def bat_estimate(hist, pw):
    """Сколько ещё продержится (часы) — по средней скорости разряда за последние 20 минут, иначе по ваттам и энергии."""
    if pw.get("ac") or not hist:
        return None
    tail = [h for h in hist if h[0] >= hist[-1][0] - 1200 and not h[2]]
    if len(tail) >= 2 and tail[-1][1] < tail[0][1]:
        rate_ = (tail[0][1] - tail[-1][1]) / ((tail[-1][0] - tail[0][0]) / 3600)  # % в час
        if rate_ > 0:
            return tail[-1][1] / rate_
    if pw.get("wh") and pw.get("watts"):
        return pw["wh"] / pw["watts"]
    return None


AUTOSTART = os.path.expanduser("~/.config/autostart/dockwatch.desktop")


def autostart(enable=None):
    if enable is True:
        os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
        with open(AUTOSTART, "w") as f:
            # полный путь: генератор автозапуска systemd не видит ~/.local/bin в PATH и молча пропускает запись
            import shutil
            exe = shutil.which("dockwatch") or ENTRY
            f.write(f"[Desktop Entry]\nType=Application\nName=DockWatch\nExec=\"{exe}\" tray\nIcon=dockwatch\n"
                    "X-GNOME-Autostart-enabled=true\nNoDisplay=false\n")
    elif enable is False and os.path.exists(AUTOSTART):
        os.remove(AUTOSTART)
    return os.path.exists(AUTOSTART)


def typec_power():
    """USB-C Power Delivery (ucsi): какие порты сейчас дают питание и сколько ватт."""
    out = []
    for p in sorted(glob.glob("/sys/class/power_supply/ucsi-*")):
        if rd(f"{p}/online") != "1":
            continue
        # voltage_now у многих ThinkPad (UCSI) «застывает» на 5 В — честнее показать согласованный максимум блока
        vm, am = rd(f"{p}/voltage_max"), rd(f"{p}/current_max")
        if vm and am and int(vm) and int(am):
            out.append(f"USB-C PD ≤ {int(vm) * int(am) / 1e12:.0f} W ({int(vm) / 1e6:.0f} V × {int(am) / 1e6:.2f} A)")
    return out


def typec_info(port):
    """Состояние USB-C порта (typec + ucsi): кто кому даёт питание и сколько. port — "port1"."""
    base = f"/sys/class/typec/{port}"
    if not os.path.exists(f"{base}-partner"):
        return ""
    role = re.search(r"\[(\w+)\]", rd(f"{base}/power_role"))
    mode = rd(f"{base}/power_operation_mode").replace("usb_power_delivery", "USB PD").replace("_", " ")
    n = int(re.sub(r"\D", "", port) or 0) + 1
    psy = next(iter(glob.glob(f"/sys/class/power_supply/ucsi-*USBC000:{n:03d}")), "")
    cur = int(rd(f"{psy}/current_now", "0") or 0) if psy else 0
    volt = int(rd(f"{psy}/voltage_now", "0") or 0) if psy else 0
    if role and role.group(1) == "source":
        return tr("pd_source", mode=mode or "USB-C", a=f"{cur / 1e6:.1f}" if cur else "?")
    vmax = int(rd(f"{psy}/voltage_max", "0") or 0) if psy else 0
    cmax = int(rd(f"{psy}/current_max", "0") or 0) if psy else 0
    w = f"≤ {vmax * cmax / 1e12:.0f} W" if vmax and cmax else (f"{volt * cur / 1e12:.0f} W" if volt > 5_000_000 and cur else "")
    return tr("pd_sink", mode=mode or "USB-C", w=w).rstrip(" ·")


_TTL = {}
_TTL_LOCK = threading.Lock()


def ttl_cache(key, seconds, fn):
    """Результат fn() не старше seconds секунд (медленные команды и датчики не дёргаем каждую секунду)."""
    now = time.monotonic()
    with _TTL_LOCK:
        hit = _TTL.get(key)
        if hit and now - hit[0] < seconds:
            return hit[1]
    v = fn()
    with _TTL_LOCK:
        _TTL[key] = (time.monotonic(), v)
    return v


# PipeWire/PulseAudio: результаты pactl держим в кэше, пока `pactl subscribe` не сообщит об изменении
_PA = {"ver": 0, "ok": False, "started": False, "cache": {}}
_PA_LOCK = threading.Lock()


def _die_with_parent():
    """Для дочерних процессов-наблюдателей: умереть вместе с DockWatch. Иначе `pactl subscribe` переживал выход/убийство
    программы, копился (видели 58 штук) и звуковой сервер начинал отказывать всем: «too many client connections»."""
    try:
        import ctypes
        import signal
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except Exception:  # noqa: BLE001 — не Linux/glibc: просто без этого
        pass


def _pa_watch():
    while True:
        try:
            p_ = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  preexec_fn=_die_with_parent)
        except OSError:
            return  # pactl нет — работаем по короткому таймауту
        _PA["ok"] = True
        for line in p_.stdout:
            if " on client " in line:
                continue  # каждый вызов pactl сам — «клиент»; иначе наши же запросы сбрасывали бы кэш
            with _PA_LOCK:
                _PA["ver"] += 1
        _PA["ok"] = False
        with _PA_LOCK:
            _PA["ver"] += 1
        p_.wait()
        time.sleep(5)  # звуковой сервер перезапустился — подпишемся заново


def _pactl(args, parse_json):
    if not _PA["started"]:
        _PA["started"] = True
        threading.Thread(target=_pa_watch, daemon=True, name="dockwatch-pactl").start()
    key = (parse_json, args)
    with _PA_LOCK:
        ver, hit = _PA["ver"], _PA["cache"].get(key)
    now = time.monotonic()
    if hit and hit[0] == ver and now - hit[1] < (30 if _PA["ok"] else 2):
        return hit[2]
    try:
        out = subprocess.run(["pactl", *(("-f", "json") if parse_json else ()), *args],
                             capture_output=True, text=True, timeout=2).stdout
        v = (json.loads(out) if out.strip() else None) if parse_json else out.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        v = None
    with _PA_LOCK:
        _PA["cache"][key] = (ver, now, v)  # версия на момент запроса: событие во время запроса сбросит кэш
    return v


def _pactl_json(*args):
    return _pactl(args, True)


def audio_outputs():
    """[(имя, описание, по умолчанию?)] выходов звука — для быстрого переключения из «Периферии»."""
    cur = _pactl(("get-default-sink",), False)
    return [(x.get("name", ""), x.get("description") or x.get("name", ""), x.get("name") == cur) for x in (_pactl_json("list", "sinks") or [])]


def set_audio_output(name):
    try:
        subprocess.run(["pactl", "set-default-sink", name], timeout=3, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def media_state():
    """Микрофон и звук (PipeWire/PulseAudio, светодиоды F1/F4 ThinkPad) и камера (кто открыл /dev/video*)."""
    led = lambda n: rd(f"/sys/class/leds/{n}/brightness") == "1" if os.path.exists(f"/sys/class/leds/{n}") else None  # noqa: E731
    m = {"mic_muted": led("platform::micmute"), "spk_muted": led("platform::mute"),
         "mic_vol": None, "spk_vol": None, "mic_users": [], "cam_present": False, "cam_users": [], "cam_name": ""}
    for kind, key in (("source", "mic"), ("sink", "spk")):
        # mute и громкость — из общего списка устройств (он же нужен audio_jack/usb_audio_state): меньше вызовов pactl
        dname = _pactl((f"get-default-{kind}",), False)
        dev = next((x for x in (_pactl_json("list", kind + "s") or []) if x.get("name") == dname), None)
        if not dev:
            continue
        if "mute" in dev:
            m[f"{key}_muted"] = bool(dev["mute"])
        try:
            ch = next(iter(dev["volume"].values()))
            m[f"{key}_vol"] = int(str(ch["value_percent"]).rstrip("%"))
        except (TypeError, KeyError, StopIteration, ValueError, AttributeError):
            pass
    srcs = {x["index"]: x["name"] for x in (_pactl_json("list", "sources") or [])}
    for o in _pactl_json("list", "source-outputs") or []:
        name = srcs.get(o.get("source"), "")
        if name.endswith(".monitor") or o.get("corked"):
            continue  # слушают выход (визуализаторы), а не микрофон, или стоят на паузе
        pr = o.get("properties", {})
        binary = pr.get("application.process.binary", "")
        if binary in ("plasmashell", "pavucontrol", "pavucontrol-qt", "gnome-shell", "kmix") or \
                "peak" in pr.get("media.name", "").lower() or pr.get("stream.monitor") == "true":
            continue  # индикаторы уровня громкости в панели — не «запись»
        m["mic_users"].append(pr.get("application.name") or binary or pr.get("media.name") or "?")
    kb = next(iter(glob.glob("/sys/class/leds/*kbd_backlight")), None)
    # яркость подсветки читается через контроллер ноутбука (~15 мс) — раз в 2 с хватает
    m["kbd"] = ttl_cache("kbd", 2 if _UI["visible"] else 30, lambda: int(rd(f"{kb}/brightness", "0") or 0)) if kb else None
    m["kbd_max"] = ttl_cache("kbd_max", 600, lambda: int(rd(f"{kb}/max_brightness", "0") or 0)) if kb else 0
    cams = sorted(glob.glob("/dev/video*"))
    m["cam_present"] = bool(cams)
    m["cam_name"] = ttl_cache("cam_name", 60, lambda: rd("/sys/class/video4linux/video0/name").split(":")[0])
    m["cam_users"] = cam_stable(ttl_cache("cam_users", 2, lambda: camera_users(cams)) if cams else [])
    return m


_CAM_SEEN = {}
CAM_HOLD = 6.0  # секунд: Discord, браузеры и т. п. каждые ~30–60 с открывают камеру на 2–4 с, чтобы проверить список устройств


def cam_stable(users, now=None):
    """Камера «включена» программой, только если та держит её открытой дольше CAM_HOLD — короткие проверки списка
    устройств (Discord раз в минуту) не дают событий «включена / не используется» и не зажигают значок."""
    now = time.monotonic() if now is None else now
    for u in list(_CAM_SEEN):
        if u not in users:
            del _CAM_SEEN[u]
    for u in users:
        _CAM_SEEN.setdefault(u, now)
    return [u for u in users if now - _CAM_SEEN[u] >= CAM_HOLD]


_CAMW = {"users": [], "t": 0.0}


def cam_streaming(cams):
    """Снимает ли камера сейчас (то же, что её светодиод): у USB-камер (UVC) интерфейс видеопотока переключается
    с альтернативной настройки 0 на рабочую. True/False; None — не USB-камера или не понять."""
    seen = False
    for c in cams:
        dev = os.path.realpath(f"/sys/class/video4linux/{os.path.basename(c)}/device")
        usb = os.path.dirname(dev)
        if not os.path.exists(os.path.join(usb, "idVendor")):
            return None
        try:
            names = os.listdir(usb)
        except OSError:
            return None
        for n in names:
            if ":" in n and rd(f"{usb}/{n}/bInterfaceClass") == "0e" and rd(f"{usb}/{n}/bInterfaceSubClass") == "02":
                seen = True
                if rd(f"{usb}/{n}/bAlternateSetting", "0").strip() not in ("0", ""):
                    return True
    return False if seen else None


def camera_users(cams):
    """Кто держит камеру. Перебор /proc/*/fd дорогой (десятки тысяч readlink), а фоновые службы открывают камеру
    каждые пару секунд. Поэтому: камера не снимает → никого (без перебора; раз в минуту — для надёжности: камеры
    с bulk-потоком не переключают настройку); снимает или не понять → перебор."""
    st = cam_streaming(cams)
    now = time.monotonic()
    if st is False and now - _CAMW["t"] < 60:
        return []
    _CAMW["users"], _CAMW["t"] = _camera_scan(cams)[0], now
    if st is False:
        return []
    return list(_CAMW["users"])


def _camera_scan(cams):
    """Перебор /proc/*/fd через scandir (в разы быстрее glob по тысячам ссылок) → (имена процессов, число открытий)."""
    cams, users, n = set(cams), set(), 0
    try:
        pids = [e.name for e in os.scandir("/proc") if e.name.isdigit()]
    except OSError:
        return [], 0
    for pid in pids:
        try:
            with os.scandir(f"/proc/{pid}/fd") as it:
                for e in it:
                    try:
                        if os.readlink(e.path) in cams:
                            users.add(rd(f"/proc/{pid}/comm"))
                            n += 1
                    except OSError:
                        pass
        except OSError:
            continue  # чужой процесс или уже завершился
    return sorted(users), n


def media_lines(m):
    mic = f"🎙 {tr('mic')}: " + (tr("muted") + " (F4)" if m["mic_muted"] else tr("on") + (f" · {m['mic_vol']}%" if m["mic_vol"] is not None else ""))
    if m["mic_users"]:
        mic += " · " + tr("recording", x=", ".join(dict.fromkeys(m["mic_users"])))
    cam = f"📷 {tr('cam')}: " + (tr("cam_none") if not m["cam_present"] else
                                 tr("cam_busy", x=", ".join(m["cam_users"])) if m["cam_users"] else tr("cam_free"))
    spk = f"🔊 {tr('spk')}: " + (tr("muted") + " (F1)" if m["spk_muted"] else tr("on") + (f" · {m['spk_vol']}%" if m["spk_vol"] is not None else ""))
    return mic, cam, spk


def audio_jack():
    """Что воткнуто в 3.5-мм гнездо: по доступности портов звуковой карты (наушники / микрофон гарнитуры)."""
    hp = mic = False
    for kind in ("sinks", "sources"):
        for x in _pactl_json("list", kind) or []:
            bus = (x.get("properties") or {}).get("device.bus", "")
            if x.get("name", "").startswith("bluez") or bus in ("bluetooth", "usb") or x.get("name", "").endswith(".monitor"):
                continue  # Bluetooth- и USB-наушники — не гнездо 3.5 мм
            for pt in x.get("ports", []):
                if pt.get("availability") == "available":
                    if "headphone" in pt["name"] or "headset" in pt["name"]:
                        hp = True
                    if pt["name"].endswith("-mic") or "headset-mic" in pt["name"]:
                        mic = True
    return "headset" if hp and mic else "headphones" if hp else ""


def usb_audio_state(substr):
    """Состояние USB-звуковой карты (напр. дока): None — не выбрана выводом по умолчанию, иначе RUNNING/IDLE/SUSPENDED."""
    try:
        default = _pactl(("get-default-sink",), False) or ""
    except (OSError, subprocess.SubprocessError):
        return None
    if substr.lower() not in default.lower():
        return None
    for x in _pactl_json("list", "sinks") or []:
        if x.get("name") == default:
            return x.get("state", "IDLE")
    return "IDLE"


def sd_cards():
    """Карты памяти в кард-ридере: размер, метка, где смонтирована, скорость чтения/записи."""
    out = []
    for b in sorted(glob.glob("/sys/block/mmcblk[0-9]")):
        if rd(f"{b}/device/type") not in ("SD", "SDIO"):
            continue  # встроенная eMMC — не карта памяти
        size = int(rd(f"{b}/size", "0") or 0) * 512
        if not size:
            continue
        dev = "/dev/" + os.path.basename(b)
        label = mnt = ""
        try:
            r = subprocess.run(["lsblk", "-nro", "LABEL,MOUNTPOINT", dev], capture_output=True, text=True, timeout=2).stdout
            for line in r.splitlines():
                parts = line.split(" ", 1)
                label = label or parts[0].replace("\\x20", " ")
                mnt = mnt or (parts[1].replace("\\x20", " ") if len(parts) > 1 else "")
        except (OSError, subprocess.SubprocessError):
            pass
        f = rd(f"{b}/stat").split()
        r_ = rate(f"blk-r-{b}", int(f[2]) * 512) if len(f) > 6 else 0
        w_ = rate(f"blk-w-{b}", int(f[6]) * 512) if len(f) > 6 else 0
        item = tr("sd_card", size=human(size)) + (f" · «{label}»" if label else "") + (f" · {mnt}" if mnt else "")
        out.append((item, f"↓{human(r_)}{tr('per_s')} ↑{human(w_)}{tr('per_s')}", r_ + w_, os.path.basename(b)))
    return out


def os_info():
    """Система: название и логотип из /etc/os-release, ядро, окружение рабочего стола."""
    rel = {}
    for line in rd("/etc/os-release").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            rel[k] = v.strip().strip('"')
    logo = rel.get("LOGO") or rel.get("ID", "")
    path = next((f for f in (f"/usr/share/icons/{logo}.svg", f"/usr/share/icons/{logo}.png",
                             f"/usr/share/pixmaps/{logo}.svg", f"/usr/share/pixmaps/{logo}.png") if os.path.exists(f)), "")
    de = os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")[0]
    if de.upper() == "KDE":
        de = "KDE Plasma" + (f" {os.environ['KDE_SESSION_VERSION']}" if os.environ.get("KDE_SESSION_VERSION") else "")
    return {"name": rel.get("NAME") or rel.get("PRETTY_NAME") or "Linux", "version": rel.get("VERSION_ID", ""),
            "logo": logo, "logo_path": path, "kernel": os.uname().release, "desktop": de}


_NV = {"t": 0, "temp": None}


def nvidia_temp():
    import shutil
    if not shutil.which("nvidia-smi"):
        return None
    if time.monotonic() - _NV["t"] > 5:
        _NV["t"] = time.monotonic()
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
            _NV["temp"] = float(out[0]) if out and out[0].replace(".", "").isdigit() else None
        except (OSError, subprocess.SubprocessError, ValueError):
            _NV["temp"] = None
    return _NV["temp"]


def sensors():
    # в трее температуры нужны только для подсказки/предупреждений — раз в 10 с (датчик SSD будит диск, ~8 мс)
    return ttl_cache("sensors", 2 if _UI["visible"] else 10, _sensors)


def _sensors():
    """Температуры (CPU, GPU, SSD) и обороты вентиляторов из hwmon — без root."""
    temps, fans = {}, []
    want = {"k10temp": ("CPU", "Tctl"), "coretemp": ("CPU", "Package id 0"), "zenpower": ("CPU", "Tdie"),
            "amdgpu": ("GPU", "edge"), "nouveau": ("GPU", ""), "nvme": ("SSD", "Composite")}
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        name = rd(f"{h}/name")
        if name in want:
            key, label = want[name]
            for t in sorted(glob.glob(f"{h}/temp*_input")):
                if not label or rd(t.replace("_input", "_label")) == label:
                    v = rd(t)
                    if v.lstrip("-").isdigit() and key not in temps:
                        temps[key] = int(v) / 1000
                    break
        if name == "thinkpad" and "CPU" not in temps:
            v = rd(f"{h}/temp1_input")
            if v.isdigit() and int(v) > 0:
                temps["CPU"] = int(v) / 1000
        for f in sorted(glob.glob(f"{h}/fan*_input")):
            v = rd(f)
            if v.isdigit():
                fans.append(int(v))
    nv = nvidia_temp()
    if nv is not None:
        temps["GPU" if "GPU" not in temps else "dGPU"] = nv
    return {"temps": temps, "fans": fans}


def sensors_pick(sn, spec):
    """Датчики для одной решётки: spec из группы профиля {"temps": ["CPU"], "fans": [0]}
    (или просто список температур). Нет spec — все датчики. dGPU показывается как GPU."""
    if spec is None:
        return sn
    if isinstance(spec, list):
        spec = {"temps": spec}
    temps = {("GPU" if k == "dGPU" else k): v for k, v in sn["temps"].items() if k in spec.get("temps", [])}
    fans = [f for i, f in enumerate(sn["fans"]) if i in spec.get("fans", [])]
    return {"temps": temps, "fans": fans}


def sensors_lines(sn):
    order = sorted(sn["temps"].items(), key=lambda kv: ("CPU", "GPU", "SSD").index(kv[0]) if kv[0] in ("CPU", "GPU", "SSD") else 9)
    temps = ("🌡 " + " · ".join(f"{k} {v:.0f}°C" for k, v in order)) if order else ""
    fans = " · ".join((f"🌀 {f} {tr('rpm')}" if f else f"🌀 {tr('fan_off')}") for f in sn["fans"])
    return [x for x in (temps, fans) if x]


def sensors_text(sn):
    return "   ".join(sensors_lines(sn))


def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"


_OSI = {}


def os_info_cached():
    if not _OSI:
        _OSI.update(os_info())
    return _OSI


_GPU = {}


def _cached_gpu():
    if "v" not in _GPU:
        v = gpu_group()
        if v[0] is None and WIN_FAST["on"]:
            return v  # быстрый старт: список карт ещё не прочитан — не запоминаем пустой
        _GPU["v"] = v
    return _GPU["v"]


# ---------------------------------------------------------------- мыши на SinoWealth (HATOR, Redragon, …)
# Протокол (разобран для Redragon M690 PRO, OpenMouse-Project/mouse-protocol): команда — feature-отчёт 5 `05 <cmd> 00…`,
# короткий ответ — тот же отчёт 5, блок настроек — отчёт 8 (519 байт). Запись — тот же блок целиком: прочитать, поменять
# нужные байты, отправить обратно (байт [3] = длина − 8), прочитать снова и сверить. Проверено на HATOR Pulsar 2 Pro.
SW_IDS = {("258a", "002f"): "receiver", ("258a", "002e"): "cable"}
SW_CMD_IDENT, SW_CMD_LINK, SW_CMD_BATTERY, SW_CMD_BANK = 0x01, 0x80, 0x90, 0x21


def _ioc_rw(nr, size):
    return (3 << 30) | (size << 16) | (ord("H") << 8) | nr  # _IOC(_IOC_READ|_IOC_WRITE, 'H', nr, size)


def sw_hidraw():
    """hidraw-узел vendor-интерфейса мыши SinoWealth: (путь, "receiver"|"cable") или None."""
    for h in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        m = re.search(r"0003:([0-9A-F]{4}):([0-9A-F]{4})", os.path.realpath(f"{h}/device"))
        kind = SW_IDS.get((m.group(1).lower(), m.group(2).lower())) if m else None
        if not kind:
            continue
        try:
            with open(f"{h}/device/report_descriptor", "rb") as f:
                desc = f.read()
        except OSError:
            continue
        if b"\x85\x05" in desc and b"\x85\x08" in desc and b"\x06\x00\xff" in desc:  # отчёты 5 и 8 на vendor-странице
            return "/dev/" + os.path.basename(h), kind
    return None


def _sw_query(fd, cmd, reply_id=5, length=8):
    import fcntl
    req = bytearray([5, cmd] + [0] * 6)
    fcntl.ioctl(fd, _ioc_rw(0x06, len(req)), req)          # HIDIOCSFEATURE: выбрать, что читать
    time.sleep(0.06)                                        # прошивке нужно время (как у родной программы)
    out = bytearray(length)
    out[0] = reply_id
    fcntl.ioctl(fd, _ioc_rw(0x07, length), out)             # HIDIOCGFEATURE: ответ
    return bytes(out)


def sw_mouse_status(raw=False):
    """Состояние мыши SinoWealth: прошивка, связь, заряд (и сырой блок настроек при raw). Только чтение."""
    dev = sw_hidraw()
    if not dev:
        return None
    path, kind = dev
    st = {"path": path, "kind": kind, "firmware": "", "linked": None, "battery": None, "charging": None, "error": ""}
    try:
        fd = os.open(path, os.O_RDWR)
    except PermissionError:
        st["error"] = "permission"  # нужно правило udev (uaccess) — см. README
        return st
    except OSError as e:
        st["error"] = str(e)
        return st
    try:
        r = _sw_query(fd, SW_CMD_IDENT)
        if r[1] == SW_CMD_IDENT:
            st["firmware"] = bytes(b for b in r[2:6] if 32 <= b < 127).decode()
        if kind == "receiver":
            r = _sw_query(fd, SW_CMD_LINK)
            st["linked"] = r[1] == SW_CMD_LINK and r[2] == 1
        if st["linked"] is not False:
            r = _sw_query(fd, SW_CMD_BATTERY)
            if r[1] == SW_CMD_BATTERY:
                if r[2] == 0x11:                   # от батареи: второй байт — процент
                    st["battery"] = r[3] if r[3] <= 100 else None
                    st["charging"] = False
                elif r[2] == 0x10:                 # по кабелю: 1 — заряжается, 2 — заряжена
                    st["charging"] = r[3] == 1
                    st["battery"] = 100 if r[3] == 2 else None
        if st["linked"] is not False:
            blk = _sw_query(fd, sw_bank_cmd(kind), 8, 520)
            st.update(sw_decode(blk))
            if raw:
                st["bank"] = blk.hex(" ")
    except OSError as e:
        st["error"] = str(e)
    finally:
        os.close(fd)
    return st


_SW_NAME = {}
SW_MODELS = {"2610": "HATOR Pulsar 2 Pro", "2945": "Redragon M690 PRO"}  # ответ identify → модель (вместо «2.4G Wireless Receiver»)
SW_CFG_LEN = 154            # значимая часть блока настроек (отчёт 8): заканчивается маркером a5 00
SW_POLL = {1: 125, 2: 250, 3: 500, 4: 1000}
SW_MAX_STAGES = 7
SW_DPI_MAX = 25600          # один байт ступени: (байт+1)×100


# Подсветка — тот же блок настроек. Разметка libratbag (driver-sinowealth.c, MIT) со сдвигом +16: у этих мышей 32 байта под
# ступени DPI. Сверено с блоком HATOR Pulsar 2 Pro (все цвета и режимы на своих местах) и Redragon M690 PRO (OpenMouse).
# Байт режима эффекта: старшая половина — яркость 0…4, младшая — скорость 1…3. 0xFF в байте эффекта — у мыши нет подсветки.
SW_LIGHT_EFFECT = 0x45
SW_EFFECTS = {  # код: (ключ перевода, байт режима, (смещение цветов, сколько) | None, есть скорость) — в порядке меню
    0: ("lfx_off", None, None, False),
    2: ("lfx_steady", 0x48, (0x49, 1), False),
    10: ("lfx_breath1", 0x8D, (0x8E, 1), True),
    3: ("lfx_breath7", 0x4C, (0x4E, 7), True),
    5: ("lfx_breath_rgb", 0x64, None, True),
    1: ("lfx_spectrum", 0x46, None, True),
    9: ("lfx_wave", 0x8C, None, True),
    4: ("lfx_tail", 0x63, None, True),
    7: ("lfx_rave", 0x84, (0x85, 2), True),
    8: ("lfx_random", 0x8B, None, True),
    6: ("lfx_constant", 0x65, (0x66, 6), False),
}
SW_FX_BY_NAME = {"off": 0, "steady": 2, "breath1": 10, "breath7": 3, "breath-rgb": 5, "spectrum": 1, "wave": 9, "tail": 4,
                 "rave": 7, "random": 8, "constant": 6}


def _rgb_at(b, o):
    return "#%02x%02x%02x" % tuple(b[o:o + 3])


def sw_light(b):
    """Подсветка из блока: {"effect": код, "modes": {код: {"brightness", "speed", "colors"}}} — параметры всех эффектов,
    чтобы при переключении эффекта показать то, что в мыши уже сохранено. None — подсветки нет."""
    if len(b) < SW_CFG_LEN or b[SW_LIGHT_EFFECT] == 0xFF:
        return None
    modes = {}
    for code, (_k, mo, co, _sp) in SW_EFFECTS.items():
        m = {}
        if mo:
            m["brightness"], m["speed"] = b[mo] >> 4, b[mo] & 0x0F
        if co:
            n = co[1] if code != 3 else max(1, min(7, b[0x4D] or 7))
            m["colors"] = [_rgb_at(b, co[0] + 3 * i) for i in range(n)]
        modes[code] = m
    return {"effect": b[SW_LIGHT_EFFECT], "modes": modes}


def _sw_put_light(nb, light):
    e = light.get("effect")
    if nb[SW_LIGHT_EFFECT] == 0xFF:
        raise ValueError("no lighting")
    if e not in SW_EFFECTS:
        raise ValueError(f"effect {e}")
    _k, mo, co, has_speed = SW_EFFECTS[e]
    nb[SW_LIGHT_EFFECT] = e
    if mo:
        br, sp = nb[mo] >> 4, nb[mo] & 0x0F
        if light.get("brightness") is not None:
            br = int(light["brightness"])
            if not 0 <= br <= 4:
                raise ValueError(f"brightness {br}")
        if light.get("speed") is not None and has_speed:
            sp = int(light["speed"])
            if not 1 <= sp <= 3:
                raise ValueError(f"speed {sp}")
        nb[mo] = (br << 4) | sp
    cols = light.get("colors")
    if cols is not None and co:
        if not 1 <= len(cols) <= co[1]:
            raise ValueError("colors count")
        raw = []
        for c in cols:
            m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(c))
            if not m:
                raise ValueError(f"color {c}")
            raw.append(bytes.fromhex(m.group(1)))
        for i, r_ in enumerate(raw):
            nb[co[0] + 3 * i:co[0] + 3 * i + 3] = r_
        if e == 3:
            nb[0x4D] = len(raw)
        if e == 2 and (nb[0x48] & 0x0F) < 6:  # у части прошивок (M690) «один цвет» берёт цвет из ячейки, номер которой в байте режима
            o = 0x66 + 3 * (nb[0x48] & 0x0F)
            nb[o:o + 3] = raw[0]


def sw_bank_cmd(kind):
    return 0x11 if kind == "cable" else SW_CMD_BANK  # у кабеля и приёмника — свои банки настроек


def sw_decode(b):
    """Блок настроек (отчёт 8): частота опроса, ступени DPI, активная ступень, цвета ступеней. Проверено на HATOR Pulsar 2 Pro
    (ступени 500…16000 = (байт+1)×100) и совпадает с разметкой Redragon M690 PRO."""
    if len(b) < 0x30 or b[0] != 8 or b[1] not in (0x11, SW_CMD_BANK):
        return {}
    n, act = b[0x0B] & 0x0F, (b[0x0B] >> 4) - 1
    if not 1 <= n <= 8:
        return {}
    stages = [(int.from_bytes(b[0x0D + 2 * i:0x0F + 2 * i], "little") + 1) * 100 for i in range(n)]
    out = {"dpi_stages": stages, "polling": SW_POLL.get(b[0x0A] & 0x0F), "active": act,
           "colors": ["#%02x%02x%02x" % tuple(b[0x2D + 3 * i:0x30 + 3 * i]) for i in range(n)] if len(b) >= 0x2D + 3 * n else []}
    if 0 <= act < n:
        out["dpi"] = stages[act]
    if len(b) >= SW_CFG_LEN and b[SW_CFG_LEN - 2] == 0xA5:
        lt = sw_light(b)
        if lt:
            out["light"] = lt
    return out


def sw_encode(b, polling=None, stages=None, active=None, colors=None, light=None):
    """Новый блок настроек из прочитанного: меняются только названные поля, остальные байты — как были.
    Неподходящие значения — ValueError (ничего не пишем)."""
    if len(b) < SW_CFG_LEN or b[0] != 8 or b[SW_CFG_LEN - 2] != 0xA5:
        raise ValueError("unknown settings block")
    nb = bytearray(b[:SW_CFG_LEN])
    if polling is not None:
        code = {v: k for k, v in SW_POLL.items()}.get(int(polling))
        if code is None:
            raise ValueError(f"polling {polling}")
        nb[0x0A] = (nb[0x0A] & 0xF0) | code
    n = nb[0x0B] & 0x0F
    if stages is not None:
        if not 1 <= len(stages) <= SW_MAX_STAGES:
            raise ValueError("stages count")
        for i, v in enumerate(stages):
            v = int(v)
            if not 100 <= v <= SW_DPI_MAX or v % 100:
                raise ValueError(f"dpi {v}")
            nb[0x0D + 2 * i] = v // 100 - 1           # второй байт ступени не трогаем
        n = len(stages)
        nb[0x0B] = (nb[0x0B] & 0xF0) | n
        if (nb[0x0B] >> 4) > n:                        # активная ступень за пределами — первая
            nb[0x0B] = 0x10 | n
    if active is not None:
        if not 0 <= int(active) < n:
            raise ValueError(f"active {active}")
        nb[0x0B] = ((int(active) + 1) << 4) | n
    if colors is not None:
        for i, c in enumerate(colors[:n]):
            m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(c))
            if not m:
                raise ValueError(f"color {c}")
            nb[0x2D + 3 * i:0x30 + 3 * i] = bytes.fromhex(m.group(1))
    if light is not None:
        _sw_put_light(nb, light)
    return nb


def sw_listen(on_change):
    """Мышь сама сообщает о смене ступени DPI (входной отчёт 7) — сразу обновить состояние, не дожидаясь минутного опроса.
    Только чтение; если узла нет или нет доступа — тихо ждём и пробуем снова."""
    import select
    while True:
        dev = sw_hidraw()
        if not dev:
            time.sleep(10); continue
        try:
            fd = os.open(dev[0], os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            time.sleep(30); continue
        try:
            while True:
                r, _, _ = select.select([fd], [], [], 5)
                if not r:
                    if not os.path.exists(dev[0]):
                        break
                    continue
                data = os.read(fd, 64)
                if not data:
                    break
                if data[0] == 7:  # смена DPI кнопкой на мыши
                    with _TTL_LOCK:
                        _TTL.pop("sw_mouse", None)
                    on_change()
        except OSError:
            pass
        finally:
            os.close(fd)
        time.sleep(2)


def sw_frame(blk):
    """520-байтная запись отчёта 8, как у родной программы: блок, байт [3] = длина − 8, нули."""
    fr = bytearray(520)
    fr[:SW_CFG_LEN] = blk[:SW_CFG_LEN]
    fr[3] = SW_CFG_LEN - 8
    return fr


class _SwLinux:
    def __init__(self, path, kind):
        self.fd, self.kind = os.open(path, os.O_RDWR), kind

    def cmd(self, c):
        return _sw_query(self.fd, c)

    def bank(self):
        return _sw_query(self.fd, sw_bank_cmd(self.kind), 8, 520)

    def write_bank(self, blk):
        import fcntl
        fcntl.ioctl(self.fd, _ioc_rw(0x06, 520), sw_frame(blk))  # HIDIOCSFEATURE
        time.sleep(0.3)                                          # прошивка сохраняет во флеш

    def close(self):
        os.close(self.fd)


def sw_open():
    dev = sw_hidraw()
    return _SwLinux(*dev) if dev else None


SW_BACKUP = os.path.join(CONFIG_DIR, "mouse-backup.bin")
_SW_LOCK = threading.Lock()


def sw_apply(restore=False, **changes):
    """Записать настройки мыши. Перед первой записью сохраняется исходный блок (mouse-backup.bin) — «Вернуть как было».
    → (новое состояние | None, ошибка: "" | "none" | "off" | "permission" | "format" | "verify" | текст)."""
    with _SW_LOCK:
        try:
            s = sw_open()
        except PermissionError:
            return None, "permission"
        except OSError as e:
            return None, str(e)
        if not s:
            return None, "none"
        try:
            if s.kind == "receiver":
                r = s.cmd(SW_CMD_LINK)
                if r[1] != SW_CMD_LINK or r[2] != 1:
                    return None, "off"   # запись в спящую мышь приёмник потом откатывает
            b0 = s.bank()
            if b0[1] != sw_bank_cmd(s.kind) or b0[SW_CFG_LEN - 2] != 0xA5:
                return None, "format"
            if not os.path.exists(SW_BACKUP):
                os.makedirs(CONFIG_DIR, exist_ok=True)
                with open(SW_BACKUP, "wb") as f:
                    f.write(bytes(b0[:SW_CFG_LEN]))
            if restore:
                with open(SW_BACKUP, "rb") as f:
                    nb = bytearray(f.read()[:SW_CFG_LEN])
                if len(nb) != SW_CFG_LEN or nb[SW_CFG_LEN - 2] != 0xA5:
                    return None, "format"
                nb[1] = b0[1]
            else:
                try:
                    nb = sw_encode(b0, **changes)
                except ValueError as e:
                    return None, str(e)
            if bytes(nb) != bytes(b0[:SW_CFG_LEN]):
                s.write_bank(nb)
                b0 = s.bank()
                if bytes(b0[:SW_CFG_LEN]) != bytes(nb):
                    return sw_decode(b0), "verify"
            with _TTL_LOCK:
                _TTL.pop("sw_mouse", None)
            return sw_decode(b0), ""
        except PermissionError:
            return None, "permission"
        except OSError as e:
            return None, str(e)
        finally:
            s.close()


def sw_mouse_text(st):
    """«🔋 32% · 1500 DPI · 1000 Гц» для списка устройств и подписи в 3D."""
    if not st or st.get("error") or st.get("linked") is False:
        return ""
    parts = []
    if st.get("battery") is not None:
        parts.append(("🔌 " if st.get("charging") else "🔋 ") + f"{st['battery']}%")
    elif st.get("charging"):
        parts.append("🔌")
    if st.get("dpi"):
        parts.append(f"{st['dpi']} DPI")
    if st.get("polling"):
        parts.append(f"{st['polling']} {tr('hz')}")
    return " · ".join(parts)


def device_batteries():
    """Заряд беспроводной периферии, которую ядро уже знает (Logitech через hid-logitech-hidpp, геймпады DualSense/Xbox,
    планшеты Wacom…): /sys/class/power_supply/* с scope=Device. → {имя USB-устройства ("1-1.3"): {"pct", "charging", "model"}}."""
    out = {}
    for ps in glob.glob("/sys/class/power_supply/*"):
        if rd(f"{ps}/scope").lower() != "device":
            continue
        cap = rd(f"{ps}/capacity")
        lvl = rd(f"{ps}/capacity_level").lower()
        pct = int(cap) if cap.isdigit() else {"full": 100, "high": 80, "normal": 55, "low": 15, "critical": 5}.get(lvl)
        usb = next((c for c in reversed(os.path.realpath(f"{ps}/device").split("/")) if re.fullmatch(r"\d+-[\d.]+", c)), None)
        if usb and pct is not None:
            out[usb] = {"pct": pct, "charging": rd(f"{ps}/status").lower() == "charging", "model": rd(f"{ps}/model_name")}
    return out


def device_batteries_cached():
    return ttl_cache("dev_bat", 20, device_batteries) if not IS_WIN else {}


MOUSE_LOG = os.path.expanduser("~/.local/share/dockwatch/mouse.csv")
_MLOG = {"last": None}


def mouse_log(st):
    """Заряд мыши — строка «время,%,заряжается» при каждом изменении (для оценки, на сколько дней хватит)."""
    if not st or st.get("battery") is None:
        return
    key = (st["battery"], bool(st.get("charging")))
    if key == _MLOG["last"]:
        return
    _MLOG["last"] = key
    try:
        os.makedirs(os.path.dirname(MOUSE_LOG), exist_ok=True)
        with open(MOUSE_LOG, "a") as f:
            f.write(f"{int(time.time())},{key[0]},{int(key[1])}\n")
    except OSError:
        pass


def mouse_estimate(rows=None, now=None):
    """Дней до разряда мыши по снижению заряда с последней зарядки (нужно ≥ 6 ч и ≥ 3 %), иначе None."""
    if rows is None:
        rows = []
        try:
            with open(MOUSE_LOG) as f:
                for ln in f:
                    a = ln.strip().split(",")
                    if len(a) == 3 and a[0].isdigit():
                        rows.append((int(a[0]), int(a[1]), a[2] == "1"))
        except OSError:
            return None
    seg = []
    for t, p, ch in rows:  # хвост без зарядки и без роста заряда
        if ch or (seg and p > seg[-1][1]):
            seg = []
        if not ch:
            seg.append((t, p))
    if len(seg) < 2:
        return None
    (t0, p0), (t1, p1) = seg[0], seg[-1]
    if t1 - t0 < 6 * 3600 or p0 - p1 < 3:
        return None
    per_day = (p0 - p1) / ((t1 - t0) / 86400)
    return p1 / per_day if per_day > 0 else None


_FAST_START = {"on": False}


def sw_mouse_cached():
    """Заряд мыши не чаще раза в минуту — опрос будит радиоканал и тратит её батарею.
    Первый кадр при запуске мышь не ждёт (~0.13 с на запросы) — её данные придут со следующим опросом."""
    if IS_WIN:
        return None
    if _FAST_START["on"]:
        with _TTL_LOCK:
            hit = _TTL.get("sw_mouse")
        return hit[1] if hit else None
    return ttl_cache("sw_mouse", 60, sw_mouse_status)


# расцветки наушников по названию (BT-имя) и выбранной в настройках расцветке
HEADSETS = [  # (рег. выражение по BT-имени, {расцветка: (корпус, купол, амбушюры, оголовье, акцент)})
    (r"nothing headphone \(a\)", {"white": ("#f2f2ef", "#f7f7f5", "#d9d9d6", "#f4f4f2", "#d71921"),
                                  "black": ("#26262a", "#1c1c1f", "#2e2e33", "#222226", None),
                                  "pink": ("#f2f2ef", "#f4a7c7", "#e4e4e1", "#f4f4f2", None),
                                  "yellow": ("#f2f2ef", "#f6cf1a", "#d9d9d6", "#f4f4f2", None)}),
    (r"nothing headphone", {"grey": ("#c7cacf", "#e9eaec", "#2b2b2f", "#2b2b2f", "#d71921"),
                            "black": ("#2a2a2e", "#3a3a40", "#1f1f22", "#1f1f22", "#d71921")}),
    (r"airpods max", {"silver": ("#d9dadc", "#e6e7e9", "#cfd2d6", "#e9eaec", None)}),
    (r"wh-1000|sony", {"black": ("#2a2a2c", "#323235", "#202022", "#262628", None)}),
]


_HWSIG = {"t": 0.0, "usb": None, "files": None}


def hw_signature():
    """Дешёвая (~1 мс) подпись подключённого: USB-устройства, мониторы, сеть, питание. Меняется — нужен опрос."""
    parts = []
    try:
        parts.append(",".join(sorted(os.listdir("/sys/bus/usb/devices"))))
    except OSError:
        pass
    # список файлов (glob — самое дорогое) пересобираем раз в 15 с или когда поменялся состав USB
    now = time.monotonic()
    if _HWSIG["files"] is None or now - _HWSIG["t"] > 15 or _HWSIG["usb"] != parts[:1]:
        _HWSIG.update(t=now, usb=parts[:1], files=sorted(glob.glob("/sys/class/drm/card*-*/status")) +
                      sorted(glob.glob("/sys/class/power_supply/*/online")) + sorted(glob.glob("/sys/class/net/*/carrier")) +
                      sorted(glob.glob("/sys/devices/platform/dock.*/docked")))
    for f in _HWSIG["files"]:
        parts.append(rd(f))
    return "|".join(parts)


def snapshot(cfg=None):
    cfg = cfg or load_config()
    devs = usb_devices()
    dock, laptop = select_profiles(cfg, devs)
    usb, hubs, _, _ = scan_usb(dock, devs)
    flag = docked_flag()
    docked = flag if flag is not None else hubs
    eth, pw = ethernet(cfg), power()
    bat_log(pw)
    groups, ports = [], {}
    desktop = bool(laptop) and is_desktop(laptop)
    if desktop and not any(g["id"] == "gpu" for g in laptop.get("groups", [])):
        gg, gp = _cached_gpu()
        if gg:
            laptop = dict(laptop, groups=list(laptop["groups"]) + [gg], ports=list(laptop["ports"]) + gp)
    dock_hidden = bool(dock and cfg.get("hide_dock") and not docked)
    for prof, where in ((dock, "dock"), (laptop, "laptop")):
        if not prof or (where == "dock" and dock_hidden):
            continue
        warn = (dock_compat(dock, laptop, docked) if where == "dock" else "") or compat_note(prof, cfg)
        for g in prof.get("groups", []):
            title = pick(g.get("title", g["id"]))
            if where == "dock" and prof.get("name"):  # у дока в заголовке — полное название с моделью
                side = title.split(" · ", 1)[1] if " · " in title else title
                title = re.sub(r"\s+—\s+draft$", "", prof["name"]) + " · " + side
            groups.append(dict(g, owner=where, title=title))
            if warn and not g.get("bezel"):  # предупреждение о совместимости — у первого корпуса профиля
                groups[-1]["compat"], warn = warn, ""
        for p in prof.get("ports", []):
            lab = p.get("label_docked") if docked and p.get("label_docked") else p.get("label", p["id"])
            ports[p["id"]] = dict(p, owner=where, label=cfg["labels"].get(p["id"]) or pick(lab), label_default=pick(lab),
                                  busy=False, items=[], stats=[], disks=[], rate=0.0)
    loose, loose_stats = [], []
    show = cfg.get("show_stats", True)

    def put(pid, item, stat=""):
        ports[pid]["busy"] = True
        ports[pid]["items"].append(item)
        ports[pid]["stats"].append(stat if show else "")

    def by_role(role, owner):
        return next((pid for pid, p in ports.items() if p.get("role") == role and p["owner"] == owner), None)

    # привязка портов: встроенная в профиль (у одной модели топология одинаковая) + своя калибровка поверх
    usb_map = {**(laptop or {}).get("usb", {}), **(dock or {}).get("usb", {}), **cfg["usb"]}
    lap_ids = {p["id"] for p in (laptop or {}).get("ports", [])}
    known = {k: v for k, v in usb_map.items() if k.startswith("lap:") and v in lap_ids}
    auto_map = auto_usb(laptop, known)  # без калибровки: USB-C по ядру, остальное методом исключения
    seen_dirty = False
    slow = []
    unmapped = []
    periph = []
    devmap = {}  # все USB-устройства {ключ: имя} — для правила «нестабильное подключение»
    for d in usb:
        nm = d["product"] or d["maker"] or d["vid"] + ":" + d["pid"]
        chip_ = d["maker"].lower().replace(" ", "") in ("sinowealth", "holtek", "compx", "telink", "beken", "jieli", "evision")
        if d["maker"] and d["product"] and d["maker"].split()[0].lower() not in d["product"].lower() and len(d["maker"]) < 16 \
                and not (chip_ and len(d["product"]) > 6 and "receiver" not in d["product"].lower()):  # «SINO WEALTH HATOR Starfall» → «HATOR Starfall»
            nm = f"{d['maker']} {d['product']}"
        k = dev_key(d)
        if cfg["seen"].get(k) != nm:
            cfg["seen"][k] = nm
            seen_dirty = True
        if (d["vid"], d["pid"]) in SW_IDS and not cfg["names"].get(k):  # приёмник мыши — название самой мыши, если знаем
            fw_ = (sw_mouse_cached() or {}).get("firmware")
            if fw_ in SW_MODELS:
                _SW_NAME[k] = SW_MODELS[fw_]  # запомнить: спящая мышь не отвечает, а имя не должно прыгать (иначе «переподключения»)
                if cfg.setdefault("sw_model", {}).get(k) != SW_MODELS[fw_]:  # и в конфиг — чтобы при запуске имя было сразу
                    cfg["sw_model"][k] = SW_MODELS[fw_]; seen_dirty = True
            nm = _SW_NAME.get(k) or cfg.get("sw_model", {}).get(k) or nm
        nm = cfg["names"].get(k) or nm
        devmap[k] = nm
        item = f"{usb_icon(d)} {nm}"
        modes = phone_modes(d)
        if modes:
            item += " · " + " + ".join(tr(m) for m in modes)
        if speed_text(d["speed"]):
            item += f" · {speed_text(d['speed'])}"
        dbat = None
        if (d["vid"], d["pid"]) in SW_IDS:  # мышь SinoWealth (HATOR…): заряд, DPI, частота опроса
            swm = sw_mouse_cached()
            mouse_log(swm)
            if sw_mouse_text(swm):
                item += " · " + sw_mouse_text(swm)
        else:  # другая беспроводная периферия с зарядом от ядра (Logitech, геймпады…)
            dbat = device_batteries_cached().get(d["name"])
            if dbat:
                item += f" · {'🔌' if dbat['charging'] else '🔋'} {dbat['pct']}%"
        if usb_slow(d):
            item += " · " + tr("usb_slow")
            slow.append((k, nm))
        protos = {(i[0], i[2]) for i in d.get("ifaces", [])}
        low = nm.lower()
        if ("03", "02") in protos or "mouse" in low or (d["vid"], d["pid"]) in SW_IDS:  # HID-мышь (в т.ч. приёмник)
            swm = sw_mouse_cached() if (d["vid"], d["pid"]) in SW_IDS else None
            periph.append({"kind": "mouse", "name": nm + (f" · {swm['dpi']} DPI" if swm and swm.get("dpi") else ""),
                           "bat": swm.get("battery") if swm and not swm.get("error") else (dbat or {}).get("pct")})
        elif ("03", "01") in protos or "keyboard" in low:
            periph.append({"kind": "keyboard", "name": nm, "bat": (dbat or {}).get("pct")})
        elif dbat:  # геймпад и прочее с батареей
            periph.append({"kind": "gamepad", "name": nm, "bat": dbat["pct"]})
        elif any(i[0] == "01" for i in d.get("ifaces", [])) and not d["dock"]:
            periph.append({"kind": "headset", "name": nm, "bat": None})
        stat, spd = usb_stats(d["name"])
        stat = stat if show else ""
        pid = cfg["usb"].get(d["key"])
        if pid not in ports:  # своя калибровка от другого профиля — берём встроенную привязку
            pid = {**(laptop or {}).get("usb", {}), **(dock or {}).get("usb", {})}.get(d["key"])
        if pid not in ports:
            pid = auto_map.get(d["key"])
        if pid in ports:
            put(pid, item, stat)
            ports[pid]["disks"] += usb_disks(d["name"])
            ports[pid].setdefault("devkeys", []).append(dev_key(d))
            ports[pid]["rate"] += spd
        else:
            loose.append(f"{item}  [{tr('on_dock') if d['dock'] else tr('on_pc') if desktop else tr('on_laptop')} · {d['key']}]")
            if not d["dock"] and d["key"].startswith("lap:"):
                unmapped.append({"name": d["name"], "key": d["key"], "label": nm})
            loose_stats.append(stat)
    drm_default = {c: pid for pid, p in ports.items() for c in p.get("drm", [])}
    for v in video_outputs().values():
        if not v["connected"]:
            continue
        item = f"🖥 {v['monitor'] or tr('monitor')} · {mode_text(v['conn'], v['mode'])}" + ("" if v["edid"] else f" · {tr('no_edid')}")
        vmap = {**(laptop or {}).get("video", {}), **(dock or {}).get("video", {}), **cfg["video"]}
        # MST (видео через хаб дока): по номеру порта хаба — он не меняется, в отличие от DP-3/DP-4…
        pid = (vmap.get(v["mst"]) if v["mst"] else None) or \
            (None if v["mst"] else cfg["video"].get(v["conn"])) or drm_default.get(v["conn"]) or vmap.get(v["conn"])
        if pid in ports:
            put(pid, item)
            ports[pid].setdefault("conns", []).append(v["conn"])
        else:
            loose.append(f"{item}  [{v['conn']}]")
            loose_stats.append("")
    owner = "dock" if docked and dock else "laptop"
    if eth["up"]:
        pid = by_role("eth", owner) or by_role("eth", "laptop")
        item = tr("eth_item", s=eth["speed"], rx=human(eth["rx"]), tx=human(eth["tx"]))
        r, w = rate("eth-r", eth["rx"]), rate("eth-w", eth["tx"])
        stat = f"↓{human(r)}{tr('per_s')} ↑{human(w)}{tr('per_s')}"
        if pid:
            put(pid, item, stat)
            ports[pid]["rate"] += r + w
        else:
            loose.append(item); loose_stats.append(stat if show else "")
    if pw["ac"] and not (desktop and not by_role("power", "laptop")):
        pid = by_role("power", owner) or by_role("power", "laptop")
        item = (tr("bat_item", p=pw["pct"], st=tr(pw["status"]) if pw["status"] else "", w=pw["watts"]) if pw["pct"]
                else "⚡ " + tr("ac_only") + (f" · {pw['watts']} {tr('W')}" if pw["watts"] else ""))
        stat = " · ".join([f"{pw['watts']} {tr('W')}"] + typec_power())
        if pid:
            put(pid, item, stat)
        else:
            loose.append(item); loose_stats.append(stat if show else "")
    dev_seen_update(devmap)
    if seen_dirty:
        try:
            with CONFIG_LOCK:  # опрос идёт в фоне — дописываем только «seen», не затирая свежие настройки
                fresh = load_config()
                fresh["seen"].update(cfg["seen"])
                if cfg.get("sw_model"):
                    fresh.setdefault("sw_model", {}).update(cfg["sw_model"])
                save_config(fresh)
        except OSError:
            pass
    card = by_role("card", "laptop")
    for item, stat, spd, disk in sd_cards():
        if card:
            put(card, item, stat)
            ports[card]["disks"].append(disk)
            ports[card]["rate"] += spd
        else:
            loose.append(item); loose_stats.append(stat if show else "")
    for pid, p in ports.items():  # звуковая карта дока (USB): гнездо без датчика — показываем выбранный вывод
        if p.get("role") == "usb_audio" and p["owner"] == "dock" and docked:
            ua = usb_audio_state(p.get("match_sink", "Dock"))
            if ua:
                put(pid, tr("dock_audio_out"), tr("playing") if ua == "RUNNING" else "")
    jack = audio_jack()
    if jack:
        pid = by_role("jack", owner) or by_role("jack", "laptop")
        if pid:
            put(pid, tr(jack))
        else:
            loose.append(tr(jack)); loose_stats.append("")
    for pid, p in ports.items():  # USB-C: питание по Power Delivery
        if p.get("typec"):
            info = typec_info(p["typec"])
            if info and show:
                if p["items"]:
                    p["stats"][0] = " · ".join(x for x in (p["stats"][0], info) if x)
                else:
                    put(pid, info.split(" · ")[0], info)
    if docked and by_role("dock", "laptop"):
        put(by_role("dock", "laptop"), tr("in_dock"))
    for p in ports.values():
        if p["kind"] == "led":
            p["busy"] = {"power": True, "charge": bool(pw["ac"])}.get(p.get("led"), False)
            lc = p.get("led_colors")  # {"low": "#ff3b30", "full": "#ffffff", "full_at": 90} — цвет как у настоящей лампы
            if lc and p["busy"]:
                pct = int(pw["pct"]) if str(pw["pct"]).isdigit() else 0
                p["led_color"] = lc.get("full", "#ffffff") if pct >= lc.get("full_at", 90) else lc.get("low", "#ff3b30")
    busy = sum(p["busy"] for p in ports.values() if p["kind"] != "led")
    return {"docked": docked, "groups": groups, "ports": ports, "loose": loose, "loose_stats": loose_stats,
            "outage": outage_next(), "bat_left": ttl_cache("bat_left", 60, lambda: bat_estimate(bat_history(1), pw)) if not pw.get("ac") else None,
            "busy": busy, "total": sum(1 for p in ports.values() if p["kind"] != "led"), "power": pw, "dock": dock, "laptop": laptop, "dock_hidden": dock_hidden, "slow_usb": slow, "devs": devmap, "hub_overload": hub_overload(devs), "bad_dock": bad_on_dock(devs, dock), "sw_mouse": any((d_["vid"], d_["pid"]) in SW_IDS for d_ in (devs.values() if isinstance(devs, dict) else devs)),
            "unmapped": unmapped, "usb_known": {**known, **auto_map}, "periph": periph, "sys": sys_stats(), "desktop": desktop,
            "dock_nopower": bool(docked and not pw["ac"]),
            "show_stats": show, "sensors": sensors(), "media": media_state(),
            "battery": battery_info(), "net": net_info(), "lid_closed": lid_closed(), "os": os_info_cached(), "ts": time.time()}


def header_key(which, media):
    """Клавиши в шапке работают: звук и микрофон — вкл/выкл (PipeWire/PulseAudio), подсветка клавиатуры — следующий
    уровень по кругу (через UPower, без root)."""
    try:
        if IS_WIN:  # Windows: клавиша «без звука» (как на клавиатуре); микрофон и подсветку отсюда не переключить
            if which == "spk":
                import ctypes
                for flags in (0, 2):  # нажать и отпустить VK_VOLUME_MUTE
                    ctypes.windll.user32.keybd_event(0xAD, 0, flags, 0)
            return
        if which == "spk":
            subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"], timeout=2, capture_output=True)
        elif which == "mic":
            subprocess.run(["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle"], timeout=2, capture_output=True)
        elif which == "kbd":
            mx = int(media.get("kbd_max") or 0)
            if mx:
                nxt = (int(media.get("kbd") or 0) + 1) % (mx + 1)
                subprocess.run(["busctl", "call", "org.freedesktop.UPower", "/org/freedesktop/UPower/KbdBacklight",
                                "org.freedesktop.UPower.KbdBacklight", "SetBrightness", "i", str(nxt)], timeout=2, capture_output=True)
        with _TTL_LOCK:
            for k in list(_TTL):
                if k.startswith(("media", "pactl", "kbd")):
                    _TTL.pop(k, None)
    except (OSError, subprocess.SubprocessError):
        pass


def in_quiet_hours(cfg, now=None):
    """Тихие часы уведомлений: cfg["quiet"] = [с, до] в минутах от полуночи (через полночь тоже), выключено — None."""
    q = cfg.get("quiet")
    if not q or len(q) != 2:
        return False
    t = time.localtime(now) if now else time.localtime()
    m, a, b = t.tm_hour * 60 + t.tm_min, int(q[0]), int(q[1])
    return a <= m < b if a <= b else (m >= a or m < b)


def alerts(s, prev, st, cfg):
    """Предупреждения по правилам: [(категория, текст)]; st — память между тиками (чтобы не повторять одно и то же)."""
    if not cfg.get("alerts", True) or prev is None:
        return []
    out, now = [], s["ts"]
    limit = float(cfg.get("alert_temp", 90))
    temps = (s.get("sensors") or {}).get("temps", {})
    hot = max(temps.items(), key=lambda kv: kv[1], default=None)
    if hot and hot[1] >= limit and not st.get("hot"):
        st["hot"] = True
        out.append(("temp", tr("al_temp", x="GPU" if hot[0] == "dGPU" else hot[0], t=hot[1])))
    elif not hot or hot[1] < limit - 5:
        st["hot"] = False
    pw = s.get("power") or {}
    if pw.get("ac") and pw.get("status") == "Discharging":
        st.setdefault("drain_since", now)
        if now - st["drain_since"] > 60 and not st.get("drain_told"):
            st["drain_told"] = True
            out.append(("charge", tr("al_charge")))
    else:
        st.pop("drain_since", None); st["drain_told"] = False
    pct = int(pw["pct"]) if str(pw.get("pct", "")).isdigit() else 100
    prev_ac = (prev.get("power") or {}).get("ac")
    if str(pw.get("pct", "")).isdigit() and prev_ac is not None:  # отключили свет / сеть вернулась
        if prev_ac and not pw.get("ac"):
            st["cut_at"], st["cut_pct"] = now, pct
            est = pw["wh"] / pw["watts"] if pw.get("wh") and pw.get("watts") else None
            out.append(("power_cut", tr("al_cut", p=pct) + (" · " + tr("bw_left", t=tr("h_m", h=int(est), m=int(est * 60) % 60)) if est else "")))
        elif not prev_ac and pw.get("ac") and st.get("cut_at"):
            dur = int(now - st.pop("cut_at"))
            if dur >= 120:
                out.append(("power_cut", tr("al_back", t=tr("h_m", h=dur // 3600, m=dur % 3600 // 60), p=pct,
                                            d=max(0, st.get("cut_pct", pct) - pct))))
    pst = (prev.get("power") or {}).get("status")
    if pst == "Charging" and pw.get("status") in ("Full", "Not charging") and pw.get("ac") and pct >= 79:  # дозарядилась (до порога)
        out.append(("battery", tr("al_full", p=pct)))
    inet, pinet = (s.get("net") or {}).get("inet"), (prev.get("net") or {}).get("inet")
    if pinet == "full" and inet in ("none", "limited"):  # интернет пропал (роутер без света, провайдер)
        st["inet_lost"] = now
        out.append(("net", tr("al_inet_lost")))
    elif inet == "full" and pinet in ("none", "limited") and st.get("inet_lost"):
        dur = int(now - st.pop("inet_lost"))
        out.append(("net", tr("al_inet_back", t=tr("h_m", h=dur // 3600, m=dur % 3600 // 60))))
    og = s.get("outage")
    if og and og[2] == "off" and 0 < og[0] - now <= 15 * 60 and st.get("og_warned") != og[0]:  # скоро выключат по графіку
        st["og_warned"] = og[0]
        txt = tr("al_outage", t=time.strftime("%H:%M", time.localtime(og[0])), e=time.strftime("%H:%M", time.localtime(og[1])))
        if str(pw.get("pct", "")).isdigit():
            txt += " · " + tr("bat_head", p=pw["pct"], st="").rstrip(" ·")
        out.append(("power_cut", txt))
    if not pw.get("ac") and pct <= 15:
        if not st.get("low_told"):
            st["low_told"] = True
            out.append(("battery", tr("al_bat", p=pct)))
    else:
        st["low_told"] = False
    told = st.setdefault("slow", set())
    for k, nm in s.get("slow_usb", []):
        if k not in told:
            told.add(k)
            out.append(("slow_usb", tr("al_slow", x=nm)))
    for p_ in s.get("periph", []):  # беспроводная мышь садится
        b_ = p_.get("bat")
        key_ = "mlow:" + p_.get("name", "").split(" · ")[0]
        if b_ is not None and b_ <= 15:
            if not st.get(key_):
                st[key_] = True
                out.append(("battery", tr("al_mouse_bat", x=p_["name"].split(" · ")[0], p=b_)))
        elif b_ is not None and b_ >= 25:
            st[key_] = False
    over_told = st.setdefault("over_told", set())
    for nm, load, cap in s.get("hub_overload", []):
        if nm not in over_told:
            over_told.add(nm)
            out.append(("usb_power", tr("al_hub", x=nm, n=load, c=cap)))
    bad_told = st.setdefault("bad_told", set())
    now_bad = {k for k, _, _ in s.get("bad_dock", [])}
    for k, nm, why in s.get("bad_dock", []):
        if k not in bad_told:
            bad_told.add(k)
            out.append(("dock", tr("al_baddock", x=nm, why=why)))
    bad_told &= now_bad   # вынули — при следующем подключении предупредить снова
    # одно и то же устройство то пропадает, то появляется: разболтанный порт, плохой кабель, не хватает питания
    flap, flap_told = st.setdefault("flap", {}), st.setdefault("flap_told", {})
    for k in set(prev.get("devs") or {}) - set(s.get("devs") or {}):
        q = [t for t in flap.get(k, []) if now - t < 120] + [now]
        flap[k] = q
        if len(q) >= 3 and now - flap_told.get(k, -1e9) > 600:
            flap_told[k] = now
            out.append(("unstable", tr("al_unstable", x=prev["devs"][k], n=len(q))))
    if s.get("dock_nopower"):
        st.setdefault("nopower_since", now)
        if now - st["nopower_since"] > 15 and not st.get("nopower_told"):  # не сразу: зарядка включается не мгновенно
            st["nopower_told"] = True
            out.append(("dock", tr("al_dock")))
    else:
        st.pop("nopower_since", None); st["nopower_told"] = False
    return out


def compat_note(prof, cfg):
    """Предупреждение о совместимости: профиль не проверен на настоящем железе."""
    if prof.get("verified"):
        return ""
    if prof.get("draft"):
        return tr("compat_draft")
    if prof.get("auto") or str(prof.get("id", "")).startswith("user-generic"):
        return tr("compat_auto")
    if prof.get("id") in cfg.get("calibrated", []):
        return ""  # уже откалибровано на этой машине
    return tr("compat_photo")


MAKERS = [("thinkpad", "Lenovo"), ("ideapad", "Lenovo"), ("legion", "Lenovo"), ("yoga", "Lenovo"), ("lenovo", "Lenovo"),
          ("elitebook", "HP"), ("probook", "HP"), ("zbook", "HP"), ("omen", "HP"), ("victus", "HP"), ("pavilion", "HP"),
          ("hp", "HP"), ("hewlett", "HP"), ("nitro", "acer"), ("predator", "acer"), ("aspire", "acer"), ("acer", "acer"),
          ("asus", "ASUS"), ("rog", "ASUS"), ("zenbook", "ASUS"), ("vivobook", "ASUS"), ("dell", "DELL"), ("latitude", "DELL"),
          ("xps", "DELL"), ("alienware", "DELL"), ("msi", "MSI"), ("micro-star", "MSI"), ("razer", "RAZER"),
          ("samsung", "SAMSUNG"), ("huawei", "HUAWEI"), ("honor", "HONOR"), ("xiaomi", "Xiaomi"), ("redmi", "Xiaomi"),
          ("gigabyte", "GIGABYTE"), ("aorus", "GIGABYTE"), ("framework", "Framework"), ("apple", "Apple"), ("pixus", "Pixus")]


def maker_of(laptop):
    """Фирма ноутбука: поле maker в профиле, иначе по названию модели."""
    if not laptop:
        return ""
    if laptop.get("maker"):
        return laptop["maker"]
    words = re.findall(r"[a-z\-]+", (laptop.get("name", "") + " " + dmi().get("sys_vendor", "") if laptop.get("auto")
                                      else laptop.get("name", "")).lower())
    return next((m for k, m in MAKERS if k in words), "")


NOTIFY_CATS = ("plug", "ask", "temp", "charge", "power_cut", "net", "battery", "slow_usb", "unstable", "usb_power", "dock", "forgot", "calibration")


def system_dark():
    """Тёмная ли тема в системе: Qt (6.5+), KDE kdeglobals, GNOME gsettings. None — неизвестно."""
    try:
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtCore import Qt as _Qt
        app = QGuiApplication.instance()
        if app is not None and hasattr(app.styleHints(), "colorScheme"):
            cs = app.styleHints().colorScheme()
            if cs == _Qt.ColorScheme.Dark:
                return True
            if cs == _Qt.ColorScheme.Light:
                return False
    except (ImportError, AttributeError):
        pass
    kg = os.path.expanduser("~/.config/kdeglobals")
    if os.path.exists(kg):
        m = re.search(r"^ColorScheme=(.*)$", open(kg, errors="replace").read(), re.M)
        if m:
            return "dark" in m.group(1).lower()
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                             capture_output=True, text=True, timeout=2).stdout
        if out.strip():
            return "dark" in out
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def check_update():
    """('git', n_commits) для git-копии, ('release', tag) если вышел релиз новее, ('none', VERSION). Исключение — ошибка."""
    if os.path.isdir(os.path.join(HERE, ".git")):
        subprocess.run(["git", "-C", HERE, "fetch", "-q", "origin"], check=True, timeout=30, capture_output=True)
        n = subprocess.run(["git", "-C", HERE, "rev-list", "--count", "HEAD..@{u}"], check=True, timeout=10,
                           capture_output=True, text=True).stdout.strip()
        return ("git", int(n)) if n.isdigit() and int(n) > 0 else ("none", VERSION)
    import urllib.request
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers={"User-Agent": "dockwatch"})
    with urllib.request.urlopen(req, timeout=10) as r:
        tag = json.load(r).get("tag_name", "").lstrip("v")
    newer = tuple(int(x) for x in re.findall(r"\d+", tag)) > tuple(int(x) for x in re.findall(r"\d+", VERSION))
    return ("release", tag) if tag and newer else ("none", VERSION)


def top_spec(laptop):
    """Как выглядит ноутбук сверху: раздел "top" профиля поверх шаблона.
    Шаблон: 14" — без цифрового блока, 15–17" (или "numpad") — с ним; у ThinkPad — трекпойнт и три кнопки."""
    t = dict(laptop.get("top") or {})
    tp = (laptop.get("brand") or brand_of()[0] if laptop.get("auto") else laptop.get("brand", "")) == "ThinkPad"
    big = bool(re.search(r"15|16|17", laptop.get("name", ""))) and not tp
    base = {"size": [359, 250] if big else [325, 225], "hinges": [0.15, 0.85],
            "keyboard": {"x": 0.03 if big else 0.06, "y": 0.08, "w": 0.94 if big else 0.88, "h": 0.42,
                         "layout": "numpad" if big else "standard", "fn_left": tp, "power_key": not tp},
            "touchpad": {"w": 0.3 if big else 0.34}, "trackpoint": tp, "buttons": tp, "power": [0.955, 0.085] if tp else None,
            "fingerprint": None, "logo": {"text": laptop.get("brand", ""), "x": 0.84, "y": 0.88, "angle": -37 if tp else 0}}
    for k, v in t.items():
        base[k] = {**base[k], **v} if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def dock_compat(dock, laptop, docked):
    """Подходит ли док к ноутбуку: механические доки — по разъёму и списку моделей, USB-C — по наличию USB-C."""
    if not dock or not laptop or docked:
        return ""  # уже стоит в доке — значит подходит
    conn = dock.get("connector")
    if not conn:
        return ""
    if conn == "usb-c":
        return "" if any(p.get("kind") == "usbc" for p in laptop.get("ports", [])) else tr("compat_nousbc")
    if laptop.get("dock_connector") == conn:
        return ""
    names = " ".join([laptop.get("name", "")] + list(laptop.get("match", {}).get("dmi", []))).lower()
    if any(re.search(r"(^|[^a-z0-9])" + re.escape(m.lower()) + r"($|[^a-z0-9])", names) for m in dock.get("laptops", [])):
        return ""
    if not laptop.get("auto"):  # известный ноутбук без такого разъёма
        return tr("compat_dock_no")
    models = dock.get("laptops", [])
    return tr("compat_dock_maybe", x=", ".join(models[:6]) + ("…" if len(models) > 6 else "")) if models else ""


def mark_calibrated(cfg, s, owner):
    prof = s.get(owner) or {}
    if prof.get("id") and prof["id"] not in cfg.setdefault("calibrated", []):
        cfg["calibrated"].append(prof["id"])


_VOLATILE = re.compile(r"^(🔋|🔌)|^\d+ DPI$|^\d+ (Гц|Hz)$")


def diff(old, new):
    ev = []
    if old is None:
        return ev
    if old["docked"] != new["docked"]:
        ev.append(tr("ev_docked") if new["docked"] else tr("ev_undocked"))
    def norm(x):  # меняющееся само по себе — ватты, трафик, заряд/DPI мыши — не повод писать «отключено/подключено»
        if x.startswith(("⚡", "🌐", "🔗")):
            return x[:1]
        return " · ".join(seg for seg in x.split(" · ") if not _VOLATILE.search(seg))
    for pid, p in new["ports"].items():
        o = old["ports"].get(pid, {"items": []})
        a, b = {norm(x): x for x in o["items"]}, {norm(x): x for x in p["items"]}
        for k in sorted(set(b) - set(a)):
            ev.append(f"🔴 {p['label']}: " + (tr("ev_on") if len(k) == 1 else b[k]))
        for k in sorted(set(a) - set(b)):
            ev.append(f"⚫ {p['label']}: {tr('ev_off')}" + ("" if len(k) == 1 else f" {a[k]}"))
    om, nm = old.get("media", {}), new.get("media", {})
    if om and nm:
        if om.get("mic_muted") != nm.get("mic_muted"):
            ev.append(f"🎙 {tr('mic')}: {tr('muted') if nm['mic_muted'] else tr('on')}")
        if om.get("cam_users") != nm.get("cam_users"):
            ev.append(f"📷 {tr('cam')}: " + (tr("cam_busy", x=", ".join(nm["cam_users"])) if nm["cam_users"] else tr("cam_free")))
        if om.get("kbd") != nm.get("kbd") and nm.get("kbd") is not None:
            ev.append(f"⌨ {tr('kbd')}: " + (f"{nm['kbd']}/{nm['kbd_max']}" if nm["kbd"] else tr("kbd_off")))
        if bool(om.get("mic_users")) != bool(nm.get("mic_users")):
            ev.append(f"🎙 {tr('mic')}: " + (tr("recording", x=", ".join(nm["mic_users"])) if nm["mic_users"] else tr("cam_free")))
    strip = lambda s: norm(s.rsplit("  [", 1)[0])  # noqa: E731
    for x in sorted(set(map(strip, new["loose"])) - set(map(strip, old["loose"]))):
        ev.append(f"🔴 {x}")
    for x in sorted(set(map(strip, old["loose"])) - set(map(strip, new["loose"]))):
        ev.append(f"⚫ {tr('ev_off')} {x}")
    return ev


def state_json(s, events=None):
    """Состояние для виджета и телефона: схема (группы и порты с координатами) + всё, что видно в окне."""
    cfg = load_config()
    return {"docked": s["docked"], "busy": s["busy"], "total": s["total"], "lang": LANG,
            "theme": cfg.get("theme", "thinkpad"), "show_stats": s["show_stats"],
            "dock": (s["dock"] or {}).get("name"), "laptop": (s["laptop"] or {}).get("name"),
            "groups": [{k: g.get(k) for k in ("id", "title", "row", "w", "tower", "vents", "bezel")} for g in s["groups"]],
            "ports": [{"id": p["id"], "label": p["label"], "group": p["g"], "kind": p["kind"], "x": p["x"],
                       "mark": p.get("mark", ""), "busy": p["busy"], "items": p["items"], "stats": p["stats"]}
                      for p in s["ports"].values()],
            "loose": s["loose"], "loose_stats": s["loose_stats"], "media": s["media"], "sensors": s["sensors"],
            "power": s["power"], "battery": s.get("battery"), "net": s.get("net"), "os": s["os"],
            "events": events or [], "dock_hidden": s.get("dock_hidden"), "periph": s.get("periph", []),
            "tr": {k: tr(k) for k in ("docked", "undocked", "connected", "events", "nothing", "quiet", "free", "mic", "cam", "spk",
                                      "muted", "on", "cam_free", "cam_none", "kbd", "kbd_off", "rpm", "dock_hidden")}}


def make_profile():
    """dockwatch make-profile — заготовка профиля этого ноутбука (JSON) для правки по фото и PR."""
    p = generic_profile()
    p.pop("auto", None)
    slug = re.sub(r"[^a-z0-9]+", "-", p["name"].lower()).strip("-") or "my-laptop"
    p["id"] = slug
    out = os.path.join(os.getcwd(), f"{slug}.json")
    with open(out, "w") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
    print(f"{out}\n→ поправь порядок портов (x) и виды разъёмов по фото, положи в profiles/laptops/ и пришли PR.")


def make_report(quiet=False):
    """dockwatch report — архив с данными о ноутбуке для нового профиля (без серийных номеров, имени пользователя и хоста)."""
    import io
    import tarfile
    files = {}

    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
    dmi_all = dmi_read(("sys_vendor", "product_name", "product_version", "product_family",
                              "board_vendor", "board_name", "bios_version", "chassis_type"))
    osr = dict(re.findall(r'^(\w+)="?([^"\n]*)"?', open("/etc/os-release").read(), re.M)) if os.path.exists("/etc/os-release") else {}
    files["info.json"] = json.dumps({"dockwatch": VERSION if "VERSION" in globals() else "", "dmi": dmi_all,
                                     "os": osr.get("PRETTY_NAME", ""), "kernel": os.uname().release,
                                     "desktop": os.environ.get("XDG_CURRENT_DESKTOP", ""),
                                     "session": os.environ.get("XDG_SESSION_TYPE", "")}, ensure_ascii=False, indent=2)
    prof = generic_profile(); prof.pop("auto", None)
    files["auto-profile.json"] = json.dumps(prof, ensure_ascii=False, indent=2)
    devs = usb_devices()
    for d in devs.values():
        d.pop("serial", None)
    files["usb-devices.json"] = json.dumps(devs, ensure_ascii=False, indent=2)
    files["usb-ports.txt"] = "\n".join(f"{os.path.basename(p)}  peer={os.path.basename(os.path.realpath(p + '/peer')) if os.path.exists(p + '/peer') else ''}"
                                       f"  type={rd(p + '/connect_type')}"
                                       for p in sorted(glob.glob("/sys/bus/usb/devices/*/*-port*")))
    files["lsusb.txt"] = run("lsusb") + "\n" + run("lsusb", "-t")
    files["video.json"] = json.dumps(video_outputs(), ensure_ascii=False, indent=2) + "\n" + json.dumps(display_modes(), indent=2)
    files["sysfs.txt"] = "\n".join([
        "typec: " + " ".join(sorted(os.path.basename(p) for p in glob.glob("/sys/class/typec/*"))),
        "power_supply: " + " ".join(f"{os.path.basename(p)}({rd(p + '/type')})" for p in sorted(glob.glob("/sys/class/power_supply/*"))),
        "hwmon: " + " ".join(sorted(rd(p + "/name") for p in glob.glob("/sys/class/hwmon/hwmon*"))),
        "leds: " + " ".join(sorted(os.path.basename(p) for p in glob.glob("/sys/class/leds/*"))),
        "net: " + " ".join(sorted(os.path.basename(p) for p in glob.glob("/sys/class/net/*") if not p.endswith("/lo"))),
        "drm: " + " ".join(sorted(f"{os.path.basename(p)}={rd(p + '/status')}" for p in glob.glob("/sys/class/drm/card*-*"))),
        "sound: " + run("cat", "/proc/asound/cards"),
        "sensors: " + json.dumps(sensors()),
    ])
    files["dump.txt"] = run(sys.executable, os.path.abspath(__file__), "dump")
    cfg_ = load_config()  # привязки портов этой машины — чтобы добавить их в профиль модели (без серийных номеров)
    files["mappings.json"] = json.dumps({"laptop_choice": cfg_.get("laptop_choice"), "dock_choice": cfg_.get("dock_choice"),
                                         "usb": cfg_.get("usb", {}), "video": cfg_.get("video", {}),
                                         "root_ports": [dict(r, keys=sorted(r["keys"])) for r in root_ports()]},
                                        ensure_ascii=False, indent=2)
    slug = re.sub(r"[^a-z0-9]+", "-", (dmi_all["product_version"] or dmi_all["product_name"] or "laptop").lower()).strip("-")
    out = os.path.join(os.path.expanduser("~"), f"dockwatch-report-{slug}.tar.gz")
    with tarfile.open(out, "w:gz") as tf:
        for name, text in files.items():
            data = text.encode()
            ti = tarfile.TarInfo(f"dockwatch-report-{slug}/{name}"); ti.size = len(data); ti.mtime = int(time.time())
            tf.addfile(ti, io.BytesIO(data))
    if not quiet:
        print(tr("report_saved", x=out))
    return out


def dump_json():
    print(json.dumps(state_json(snapshot()), ensure_ascii=False))


# ---------------------------------------------------------------- плагины
PLUGIN_DIRS = [os.path.expanduser("~/.local/share/dockwatch/plugins"), os.path.join(HERE, "plugins")]
PLUGINS = []


def load_plugins():
    """Дополнительные модули: *.py из ~/.local/share/dockwatch/plugins (и plugins/ рядом с программой).
    Плагин может определить: TR (переводы), CLI {"режим": функция}, on_start(ctx), on_tick(s, events, ctx),
    menu(add, ctx) — пункты меню. Модуль получает ссылку на DockWatch в атрибуте dw."""
    import importlib.util
    if PLUGINS:
        return PLUGINS
    me = sys.modules[__name__]
    for d in PLUGIN_DIRS:
        for f in sorted(glob.glob(os.path.join(d, "*.py"))):
            try:
                spec = importlib.util.spec_from_file_location(f"dockwatch_plugin_{os.path.basename(f)[:-3]}", f)
                mod = importlib.util.module_from_spec(spec)
                mod.dw = me
                spec.loader.exec_module(mod)
                TR.update(getattr(mod, "TR", {}))
                PLUGINS.append(mod)
            except Exception as e:  # noqa: BLE001 — сломанный плагин не должен ронять программу
                print(f"plugin {f}: {e}", file=sys.stderr)
    return PLUGINS


def plugin_call(name, *a):
    for m in PLUGINS:
        fn = getattr(m, name, None)
        if fn:
            try:
                fn(*a)
            except Exception as e:  # noqa: BLE001
                print(f"plugin {getattr(m, '__name__', m)}.{name}: {e}", file=sys.stderr)


def dump():
    s = snapshot()
    names = " + ".join(p["name"] for p in (s["dock"], s["laptop"]) if p)
    print(f"{names} · {dock_word(s)} · {tr('busy', n=s['busy'], m=s['total'])}")
    for g in s["groups"]:
        if g.get("bezel"):
            continue
        print(g["title"] + ":" + (f"  {g['compat']}" if g.get("compat") else ""))
        for p in s["ports"].values():
            if p["g"] == g["id"]:
                det = "; ".join(i + (f"  [{st}]" if st else "") for i, st in zip(p["items"], p["stats"]))
                print(f"  {'●' if p['busy'] else '○'} {p['label']:<9} {det}")
    o = s["os"]
    print(f"{'🪟' if IS_WIN else '🐧'} {o['name']} {o['version']}".rstrip() + f" · {o['kernel']}" + (f" · {o['desktop']}" if o["desktop"] else ""))
    print("   ".join(media_lines(s["media"])))
    if sensors_text(s["sensors"]):
        print(sensors_text(s["sensors"]))
    if s["loose"]:
        print(tr("loose_hint"))
        for x in s["loose"]:
            print("  •", x)


# ---------------------------------------------------------------- calibration
def cal_keys(new, dock):
    """Ключи портов для только что вставленных устройств (+ парный порт USB 2/USB 3 того же разъёма)."""
    _, _, devs, roots = scan_usb(dock)
    keys = set()
    for d in new:
        keys.add(d["key"])
        n = d["name"]
        r = next((r for r in roots if n.startswith(r + ".")), None)
        top = r + "." + n[len(r) + 1:].split(".")[0] if r else n.split(".")[0]
        peer = peer_of(top)
        if peer:
            keys.add(port_key(peer, devs, roots, dock)[0])
    return keys


_AUTO = {"t": -99.0, "key": None, "map": {}}


def root_ports():
    """Системные USB-порты ноутбука с разъёмом наружу: [{keys, typec, panel}] (пара USB 2/USB 3 — один разъём)."""
    def key(path):
        n = os.path.basename(path)  # usb3-port2 → lap:3-2
        return f"lap:{n[3:n.index('-')]}-{n.rsplit('port', 1)[1]}"
    out, seen = [], set()
    for p in sorted(glob.glob("/sys/bus/usb/devices/usb*/*-0:1.0/usb*-port*")):
        if rd(p + "/connect_type") != "hotplug":
            continue
        k = key(p)
        if k in seen:
            continue
        g = {k}
        peer = os.path.realpath(p + "/peer") if os.path.exists(p + "/peer") else ""
        if peer:
            g.add(key(peer))
        conn = ""
        for q_ in (p, peer):
            c = os.path.realpath(q_ + "/connector") if q_ and os.path.exists(q_ + "/connector") else ""
            if c and "/typec/" in c:
                conn = os.path.basename(c)
        seen |= g
        out.append({"keys": g, "typec": conn, "panel": rd(p + "/physical_location/panel")})
    return out


def auto_usb(laptop, known):
    """Привязка портов без калибровки: USB-C — по связи с разъёмом Type-C в ядре; остальные — методом
    исключения и по стороне из прошивки (только если она согласуется со схемой). known — уже привязанные ключи."""
    if not laptop:
        return {}
    ck = (laptop.get("id"), tuple(sorted(known.items())))
    if _AUTO["key"] == ck and time.monotonic() - _AUTO["t"] < 10:
        return _AUTO["map"]
    ports = [p for p in laptop.get("ports", []) if p.get("kind") in ("usb", "usbc") and p.get("role") != "dock"]
    side = {g["id"]: g["id"].lower() for g in laptop.get("groups", [])}
    taken = set(known.values())
    out = {}
    rps = [r for r in root_ports() if not (r["keys"] & set(known))]
    # 1) USB-C: разъём Type-C с номером — к порту схемы с тем же "typec", остальные по порядку
    tc = sorted([r for r in rps if r["typec"]], key=lambda r: r["typec"])
    c_ports = [p for p in ports if p["kind"] == "usbc" and p["id"] not in taken]
    for r in list(tc):
        pid = next((p["id"] for p in c_ports if p.get("typec") == r["typec"]), None) or \
            next((p["id"] for p in c_ports if not p.get("typec")), None)
        if pid:
            for k in r["keys"]:
                out[k] = pid
            c_ports = [p for p in c_ports if p["id"] != pid]
            taken.add(pid); rps.remove(r)
    # 2) остальные: один свободный разъём и один свободный порт — это он
    free = [p for p in ports if p["id"] not in taken]
    if len(free) == 1 and len(rps) == 1:
        for k in rps[0]["keys"]:
            out[k] = free[0]["id"]
    elif free and len(free) == len(rps):
        # 3) сторона из прошивки — только если число портов на каждой стороне совпадает со схемой
        def sd(name):
            return "left" if "left" in name else "right" if "right" in name else "back" if ("rear" in name or "back" in name) else \
                "front" if "front" in name else "?"
        by_fw, by_prof = {}, {}
        for r in rps:
            by_fw.setdefault(r["panel"] or "?", []).append(r)
        for p in free:
            by_prof.setdefault(sd(side.get(p["g"], "")), []).append(p)
        if "?" not in by_fw and {k: len(v) for k, v in by_fw.items()} == {k: len(v) for k, v in by_prof.items()}:
            for k_, rs in by_fw.items():
                if len(rs) == 1:
                    for k in rs[0]["keys"]:
                        out[k] = by_prof[k_][0]["id"]
    _AUTO.update(t=time.monotonic(), key=ck, map=out)
    return out


_DDC = {"t": -999.0, "map": {}}


def ddc_buses():
    """{DRM-коннектор: I2C-шина} мониторов с DDC/CI (ddcutil detect); кэш на 60 с — команда медленная."""
    import shutil
    if not shutil.which("ddcutil"):
        return {}
    if time.monotonic() - _DDC["t"] < 60:
        return _DDC["map"]
    out, bus = {}, None
    try:
        txt = subprocess.run(["ddcutil", "detect", "--terse"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        txt = ""
    for line in txt.splitlines():
        m = re.search(r"I2C bus:\s*/dev/i2c-(\d+)", line)
        if m:
            bus = m.group(1)
        m = re.search(r"DRM[_ ]connector:\s*card\d+-(\S+)", line)
        if m and bus:
            out[m.group(1)] = bus
    _DDC.update(t=time.monotonic(), map=out)
    return out


def ddc_brightness(bus, value=None):
    """Прочитать (value=None) или выставить яркость монитора (VCP 0x10). Возвращает текущее значение 0–100 или None."""
    try:
        if value is not None:
            subprocess.run(["ddcutil", "--bus", bus, "setvcp", "10", str(int(value))], capture_output=True, timeout=10)
            return int(value)
        out = subprocess.run(["ddcutil", "--bus", bus, "getvcp", "10", "--terse"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"VCP 10 C (\d+) (\d+)", out)
        return round(int(m.group(1)) * 100 / max(1, int(m.group(2)))) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def speed_test(disk, size_mb=128):
    """Реальная скорость накопителя: пишем и читаем временный файл мимо кэша (O_DIRECT). Возвращает (запись, чтение) МБ/с."""
    import mmap
    import shutil
    mnt = next((m for m in mounted(disk) if os.access(m, os.W_OK)), None)
    if not mnt:
        raise RuntimeError("not mounted / read-only")
    size_mb = max(16, min(size_mb, shutil.disk_usage(mnt).free // (4 << 20)))
    path = os.path.join(mnt, ".dockwatch-speedtest.tmp")
    chunk = 4 << 20
    buf = mmap.mmap(-1, chunk)
    buf.write(os.urandom(chunk))
    flags = getattr(os, "O_DIRECT", 0)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | flags, 0o600)
        t = time.monotonic()
        for _ in range(size_mb // 4):
            os.write(fd, buf)
        os.fsync(fd); os.close(fd)
        w = size_mb / max(1e-6, time.monotonic() - t)
        fd = os.open(path, os.O_RDONLY | flags)
        t = time.monotonic()
        while os.readv(fd, [buf]) > 0:
            pass
        os.close(fd)
        r = size_mb / max(1e-6, time.monotonic() - t)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return round(w), round(r)


def waybar():
    """dockwatch waybar — модуль для Waybar/Quickshell: строка JSON при каждом изменении (return-type: json)."""
    last = None
    while True:
        try:
            s = snapshot()
            lines = [f"{p['label']}: {it}" for p in s["ports"].values() for it in p["items"]] + list(s["loose"])
            per = [p_ for p_ in s.get("periph", []) if p_.get("bat") is not None]
            lines += [f"{p_['name'].split(' · ')[0]}: {p_['bat']}%" for p_ in per]
            out = {"text": f"⊟ {s['busy']}", "alt": "docked" if s["docked"] else "undocked",
                   "class": ["docked" if s["docked"] else "undocked"] + (["busy"] if s["busy"] else [])
                   + (["periph-low"] if any(p_["bat"] <= 15 for p_ in per) else []),  # мышь/клавиатура садится — можно подсветить в CSS
                   "tooltip": f"DockWatch · {dock_word(s)} · {tr('busy', n=s['busy'], m=s['total'])}"
                              + ("\n" + "\n".join(lines) if lines else ""),
                   "percentage": round(100 * s["busy"] / max(1, s["total"]))}
            js = json.dumps(out, ensure_ascii=False)
            if js != last:
                print(js, flush=True)
                last = js
        except Exception as e:  # модуль панели не должен падать
            print(json.dumps({"text": "⊟ ?", "tooltip": str(e)}), flush=True)
        time.sleep(2)


def update_community():
    """Скачать базу профилей с GitHub в ~/.config/dockwatch/community. Возвращает (новых, обновлено)."""
    import urllib.request
    new = upd = 0
    for kind in ("laptops", "docks"):
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/contents/profiles/{kind}", headers={"User-Agent": "dockwatch"})
        with urllib.request.urlopen(req, timeout=15) as r:
            items = json.load(r)
        os.makedirs(os.path.join(COMMUNITY_PROFILES, kind), exist_ok=True)
        for it in items:
            if not it.get("name", "").endswith(".json") or not it.get("download_url"):
                continue
            with urllib.request.urlopen(urllib.request.Request(it["download_url"], headers={"User-Agent": "dockwatch"}), timeout=15) as r:
                data = r.read()
            json.loads(data)  # битый файл не сохраняем
            dst = os.path.join(COMMUNITY_PROFILES, kind, it["name"])
            old = open(dst, "rb").read() if os.path.exists(dst) else None
            if old != data:
                with open(dst, "wb") as f:
                    f.write(data)
                new, upd = (new + 1, upd) if old is None else (new, upd + 1)
    return new, upd


def share_text(prof, kind, cfg):
    """Текст для GitHub issue: профиль + привязки портов этой машины (без серийных номеров и имён)."""
    p = {k: v for k, v in prof.items() if k not in ("user", "auto", "community")}
    ids = {x["id"] for x in p.get("ports", [])}
    usb = {k: v for k, v in cfg.get("usb", {}).items() if v in ids}
    if usb:
        p["usb"] = {**p.get("usb", {}), **usb}
    _dd = dmi()
    model_dmi = _dd.get("product_version") or _dd.get("product_name")
    title = f"Profile: {p.get('name', model_dmi)} ({'dock' if kind == 'docks' else 'laptop'})"
    body = (f"Made with the DockWatch port builder (v{VERSION}).\n\nModel (DMI): `{model_dmi}`\n\n```json\n"
            + json.dumps(p, ensure_ascii=False, indent=1) + "\n```\n")
    return title, body


def cal_autofill(cfg, s):
    """Если остался ровно один непривязанный USB-разъём ноутбука и ровно один свободный системный порт
    (с парой USB 2/USB 3) — это он: привязываем без устройства (например, USB-C, когда нет кабеля с данными)."""
    if s.get("docked"):
        return None
    lap = [pid for pid, p in s["ports"].items() if p["owner"] == "laptop" and p["kind"] in ("usb", "usbc")]
    free = [pid for pid in lap if pid not in set(cfg["usb"].values())]
    groups, seen = [], set()
    for p in sorted(glob.glob("/sys/bus/usb/devices/usb*/*-0:1.0/usb*-port*")):
        if rd(p + "/connect_type") != "hotplug":
            continue
        def key(path):
            n = os.path.basename(path)  # usb3-port2 → lap:3-2
            return f"lap:{n[3:n.index('-')]}-{n.rsplit('port', 1)[1]}"
        k = key(p)
        if k in seen:
            continue
        g = {k}
        if os.path.exists(p + "/peer"):
            g.add(key(os.path.realpath(p + "/peer")))
        seen |= g
        groups.append(g)
    free_g = [g for g in groups if not (g & set(cfg["usb"]))]
    if len(free) == 1 and len(free_g) == 1:
        for k in free_g[0]:
            cfg["usb"][k] = free[0]
        return free[0]
    return None


def calibrate():
    cfg = load_config()
    print(tr("cal_intro"))
    s = snapshot(cfg)
    titles = {g["id"]: g["title"] for g in s["groups"]}
    for p in s["ports"].values():
        if p["kind"] not in ("usb", "usbc"):
            continue
        ans = input(tr("cal_ask", g=titles.get(p["g"], p["g"]), p=p["label"])).strip().lower()
        if ans == "q":
            break
        if ans == "s":
            continue
        before = {d["name"] for d in scan_usb(s["dock"])[0]}
        print(tr("cal_plug"), end="", flush=True)
        new = []
        for _ in range(40):
            time.sleep(0.5)
            if any(d["name"] not in before for d in scan_usb(s["dock"])[0]):
                time.sleep(1.5)
                new = [d for d in scan_usb(s["dock"])[0] if d["name"] not in before]
                break
        if not new:
            print(tr("cal_none"))
            continue
        keys = cal_keys(new, s["dock"])
        for k in keys:
            cfg["usb"][k] = p["id"]
        mark_calibrated(cfg, s, p["owner"])
        print("✔", ", ".join(sorted(keys)))
    vids = [pid for pid, p in s["ports"].items() if p.get("video")]
    print(tr("cal_video", ids=" / ".join(vids)))
    while True:
        conn = [v["conn"] for v in video_outputs().values() if v["connected"]]
        ans = input(tr("cal_vask", c=", ".join(conn) or "—")).strip().lower()
        if not ans or not conn:
            break
        if ans in vids:
            outs = video_outputs()
            for c in conn:
                cfg["video"][outs[c]["mst"] or c] = ans
            print("  ✔", ", ".join(conn), "→", ans)
    auto = cal_autofill(cfg, s)
    if auto:
        print("✔", tr("cal_auto", p=s["ports"][auto]["label"]))
    save_config(cfg)
    print(tr("cal_saved", f=CONFIG))


# ---------------------------------------------------------------- TUI
def rows_of(groups):
    rows = {}
    for g in groups:
        rows.setdefault(g.get("row", 0), []).append(g)
    return [rows[k] for k in sorted(rows)]


def tui():
    import curses

    def main(w):
        curses.curs_set(0)
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_RED, -1)
        curses.init_pair(2, 8 if curses.COLORS > 8 else curses.COLOR_WHITE, -1)
        curses.init_pair(3, curses.COLOR_WHITE, -1)
        red, dim, wht = curses.color_pair(1), curses.color_pair(2), curses.color_pair(3)
        w.timeout(1000)
        prev, log = None, []
        glyph = {"usb": "▭", "usbc": "⊂⊃", "vga": "▽", "dvi": "▭", "ps2": "◍", "firewire": "⊏", "dp": "◺", "hdmi": "⬡", "dc": "▣", "rj45": "⊞",
                 "audio": "◉", "card": "▬", "dockport": "⊂▭⊃", "barrel": "◎", "sidedock": "▮", "smartcard": "▬",
                 "sim": "|", "lock": "🔒", "sdslot": "▬", "barrel_led": "◎|", "barrel_dot": "·◎", "led": "•", "minidp": "◺", "microhdmi": "⬡"}
        while True:
            s = snapshot()
            for e in diff(prev, s):
                log.insert(0, time.strftime("%H:%M:%S ") + e)
            prev, log = s, log[:6]
            w.erase()
            H, W = w.getmaxyx()

            def put(y, x, t, a=0):
                if 0 <= y < H and 0 <= x < W - 1:
                    try:
                        w.addstr(y, x, t[:W - 1 - x], a)
                    except curses.error:
                        pass
            put(0, 1, "ThinkPad", wht | curses.A_BOLD | curses.A_ITALIC)
            put(0, 3, "•", red | curses.A_BOLD)
            put(0, 11, f"· {dock_word(s)} · {tr('busy', n=s['busy'], m=s['total'])}", dim)
            y = 2
            for row in rows_of([g for g in s["groups"] if not g.get("bezel")]):
                x0 = 1
                for g in row:
                    gw = int((W - 3) * g.get("w", 1.0)) - 1
                    put(y, x0, g["title"] + (f"  {g['compat']}" if g.get("compat") else ""), wht | curses.A_BOLD)
                    put(y + 1, x0, "┏" + "━" * (gw - 2) + "┓", dim)
                    for k in (2, 3):
                        put(y + k, x0, "┃", dim); put(y + k, x0 + gw - 1, "┃", dim)
                    put(y + 4, x0, "┗" + "━" * (gw - 2) + "┛", dim)
                    for p in s["ports"].values():
                        if p["g"] != g["id"]:
                            continue
                        x = x0 + 2 + int(p["x"] * (gw - 4))
                        gl = glyph.get(p["kind"], "□")
                        put(y + 2, x - len(gl) // 2, gl, (red | curses.A_BOLD) if p["busy"] else dim)
                        lab = p["label"][:7]
                        put(y + 3, x - len(lab) // 2, lab, red if p["busy"] else dim)
                    x0 += gw + 1
                y += 6
            if sensors_text(s["sensors"]):
                put(y - 1, 3, sensors_text(s["sensors"]), dim)
                y += 1
            put(y, 1, tr("connected"), wht | curses.A_BOLD)
            y += 1
            rows = [(p["label"], it, red) for p in s["ports"].values() for it in p["items"]]
            rows += [("?", it, wht) for it in s["loose"]]
            for lab, it, a in rows[:max(0, H - y - 9)]:
                put(y, 3, f"{lab:<9}", a); put(y, 13, it, wht); y += 1
            if not rows:
                put(y, 3, tr("nothing_short"), dim); y += 1
            per = [p_ for p_ in s.get("periph", []) if p_.get("bat") is not None]
            pw_ = s.get("power") or {}
            if per or str(pw_.get("pct") or "").isdigit():  # заряд: ноутбук и беспроводная периферия
                bits = ([("🔌 " if pw_.get("ac") else "🔋 ") + f"{pw_['pct']}%"] if str(pw_.get("pct") or "").isdigit() else []) + \
                       [f"{p_['name'].split(' · ')[0]} {p_['bat']}%" for p_ in per]
                y += 1; put(y, 3, "   ".join(bits), dim); y += 1
            y += 1
            put(y, 1, tr("events"), wht | curses.A_BOLD)
            for i, e in enumerate(log):
                put(y + 1 + i, 3, e, dim)
            put(H - 1, 1, tr("tui_foot"), dim)
            w.refresh()
            k = w.getch()
            if k in (ord("q"), ord("Q"), 27):
                return None
            if k in (ord("c"), ord("C")):
                return "calibrate"

    if curses.wrapper(main) == "calibrate":
        calibrate()


# ---------------------------------------------------------------- GUI + tray (PySide6), ThinkPad style
def qt_app(mode):
    tray_mode = mode in ("app", "tray")
    try:
        from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
        from PySide6.QtNetwork import QLocalServer, QLocalSocket
        from PySide6.QtGui import (QActionGroup, QBrush, QColor, QFont, QFontMetricsF, QIcon, QLinearGradient,
                                   QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient, QTransform, QImage)
        from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                                       QFormLayout, QHeaderView, QInputDialog, QLabel, QMenu, QMessageBox, QSpinBox, QSystemTrayIcon,
                                       QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)
    except ImportError:
        sys.exit(tr("need_qt"))

    THEMES = {
        "thinkpad": dict(red="#E2231A", body="#1b1b1c", edge="#2c2c2e", hole="#070707", metal="#8e9196", ink="#6d6f73",
                         txt="#e9e9ea", dim="#7c7e82", bg="#111112", body_hi="#222224", body_lo="#151516", stat="#b5565a", line="#a1121a"),
        "ibm": dict(red="#E2231A", body="#1c1e22", edge="#2d3036", hole="#070708", metal="#8e9196", ink="#6d7078",
                    txt="#e8eaee", dim="#7d818a", bg="#101215", body_hi="#24272c", body_lo="#16181c", stat="#6f9fe0", line="#1F70C1",
                    blue="#1F70C1", green="#2EA44F"),
        **{name: dict(red=acc, body="#1a1b1f", edge="#2a2c32", hole="#060607", metal="#80848c", ink="#62666e", txt="#ebedf0",
                      dim="#80858d", bg="#0e0f12", body_hi="#222429", body_lo="#131418", stat=acc, line=line or acc, **extra)
           for name, acc, line, extra in (
               ("legion", "#3bb2ff", "#3bb2ff", {}), ("lenovo", "#e2231a", None, {}), ("rog", "#ff1f3a", None, {"grad": "#ff1f3a,#ff7a00"}),
               ("asus", "#1e9fff", None, {}), ("alienware", "#00e0ff", "#9b5cff", {"grad": "#00e0ff,#9b5cff"}),
               ("omen", "#e41e26", None, {}), ("acer", "#83b81a", None, {}), ("msi", "#e60012", None, {}),
               ("razer", "#44d62c", None, {}), ("gigabyte", "#ff7a00", None, {}), ("generic", "#3fb6a8", None, {}))},
        **{name: dict(red=acc, body="#c3c6cb", edge="#9a9da2", hole="#141518", metal="#6c6f73", ink="#5c5f63", txt="#eef1f4",
                      dim="#8d939b", bg="#16191d", body_hi="#dadcdf", body_lo="#a3a6aa", stat=acc, line=acc, port_edge="#5a5d61",
                      pin="#2c2e31", key="#1d2025", key_edge="#33373d", led_on="#ffffff", lens="#0d0e10")
           for name, acc in (("dell", "#0076ce"), ("framework", "#f26722"), ("samsung", "#1f5bd6"), ("huawei", "#cf0a2c"),
                             ("xiaomi", "#ff6900"), ("apple", "#8e8e93"))},
        "nitro": dict(red="#2FA8FF", body="#17191f", edge="#272b33", hole="#06070a", metal="#7d828c", ink="#5d636e",
                      txt="#e9ecf2", dim="#7f8590", bg="#0c0d11", body_hi="#1f2229", body_lo="#121419", stat="#8f8cff", line="#7a5cff",
                      grad="#2FA8FF,#9B5CFF"),
        "hp": dict(red="#0096D6", body="#b9bcc0", edge="#8e9196", hole="#141518", metal="#6c6f73", ink="#5c5f63",
                   txt="#eef1f4", dim="#8d939b", bg="#16191d", body_hi="#d6d8db", body_lo="#9a9da1", stat="#5fb7e6", line="#0096D6",
                   port_edge="#5a5d61", pin="#2c2e31", key="#1d2025", key_edge="#33373d", led_on="#ffffff", lens="#0d0e10"),
        "light": dict(red="#E2231A", body="#f2f2f3", edge="#c9c9cc", hole="#f7f7f8", metal="#b4b4b8", ink="#8a8a8e",
                      txt="#1d1d1f", dim="#6e6e73", bg="#fafafa", body_hi="#ffffff", body_lo="#e4e4e7", stat="#c0392b", line="#E2231A",
                      port_edge="#b9b9be", pin="#d4d4d8", key="#ffffff", key_edge="#cfcfd3", led_off="#d8d8dc", lens="#e9e9ec",
                      led_on="#f5a623"),
    }
    RED = BODY = EDGE = HOLE = METAL = INK = TXT = DIM = BGC = BODY_HI = BODY_LO = STATC = LINEC = None
    PORT_EDGE = PIN = KEYC = KEY_EDGE = LED_OFF = LENS = LED_ON = None
    ACCENT = {}  # вид разъёма -> цвет подсветки (в теме IBM — три цвета, иначе везде красный)
    THEME = {"name": "thinkpad"}

    def accent(kind):
        return ACCENT.get(kind, RED)

    def apply_theme(name):
        nonlocal RED, BODY, EDGE, HOLE, METAL, INK, TXT, DIM, BGC, BODY_HI, BODY_LO, STATC, LINEC
        nonlocal PORT_EDGE, PIN, KEYC, KEY_EDGE, LED_OFF, LENS, LED_ON
        base = dict(port_edge="#3a3a3d", pin="#2a2a2c", key="#0f0f10", key_edge="#2e2e30", led_off="#333333", lens="#0b0b0c",
                    led_on="#f4f4f4")
        t = {k: QColor(v) for k, v in {**base, **THEMES.get(name, THEMES["thinkpad"])}.items() if k != "grad"}
        THEME["grad"] = THEMES.get(name, {}).get("grad", "")
        PORT_EDGE, PIN, KEYC, KEY_EDGE, LED_OFF, LENS = t["port_edge"], t["pin"], t["key"], t["key_edge"], t["led_off"], t["lens"]
        LED_ON = t["led_on"]
        RED, BODY, EDGE, HOLE, METAL, INK = t["red"], t["body"], t["edge"], t["hole"], t["metal"], t["ink"]
        TXT, DIM, BGC, BODY_HI, BODY_LO, STATC, LINEC = t["txt"], t["dim"], t["bg"], t["body_hi"], t["body_lo"], t["stat"], t["line"]
        THEME["name"] = name if name in THEMES else "thinkpad"
        ACCENT.clear()
        if "blue" in t:
            b, g = t["blue"], t["green"]
            ACCENT.update(usb=b, usbc=b, card=b, hdmi=b, dp=b, vga=b, dockport=b, rj45=g, audio=g, dc=RED)

    def resolve_theme(cfg=None):
        cfg = cfg or load_config()
        t = cfg.get("theme", "auto")
        if cfg.get("follow_system"):  # светлая система — светлая тема; тёмная — тема фирмы (или выбранная тёмная)
            dark = system_dark()
            if dark is False:
                return "light"
            if dark and t == "light":
                t = "auto"
        if t in THEMES:
            return t
        vs_ = getattr(globals().get("_VIEW"), "s", None)
        d, l = ((vs_.get("dock"), vs_.get("laptop")) if vs_ else detect_profiles(cfg, usb_devices()))  # «авто»: тема по ноутбуку
        chosen = {p["id"]: p for p in load_profiles("laptops")}.get(cfg.get("laptop_choice"))
        l = l or (generic_profile() if not chosen else None)
        return next((p.get("theme") for p in (chosen or l, d) if p and p.get("theme") in THEMES), brand_of()[1] if brand_of()[1] in THEMES else "generic")

    apply_theme(resolve_theme())
    _QSS = {"key": None}

    def style_windows():
        """Окна (настройки, мышь, мастер), меню и подсказки — в цветах темы: тёмные со скруглениями и акцентом фирмы.
        Только для обычных виджетов Qt; само окно DockWatch рисуется отдельно. Выключается в настройках («Окна в цвет темы»)."""
        app_ = QApplication.instance()
        if not app_:
            return
        on = load_config().get("styled_windows", True)
        key = (THEME["name"], on)
        if _QSS["key"] == key:
            return
        _QSS["key"] = key
        if not on:
            app_.setStyleSheet(""); return
        light = BGC.lightness() > 128
        bg, panel = BGC.name(), (BODY_HI if not light else QColor("#ffffff")).name()
        field = (QColor(BGC).lighter(140) if not light else QColor("#ffffff")).name()
        line = (QColor(BGC).lighter(320) if not light else QColor("#d0d0d5")).name()
        txt, dim, acc = TXT.name(), DIM.name(), RED.name()
        icons = os.path.join(os.path.expanduser("~/.cache/dockwatch"), "qss")  # стрелки и галочка — маленькие SVG
        os.makedirs(icons, exist_ok=True)
        svgs = {"down": f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6"><path d="M1 1l4 4 4-4" fill="none" stroke="{dim}" stroke-width="1.6"/></svg>',
                "up": f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6"><path d="M1 5l4-4 4 4" fill="none" stroke="{dim}" stroke-width="1.6"/></svg>',
                "check": '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"><path d="M2 6.5l2.6 2.6L10 3.5" fill="none" stroke="white" stroke-width="2"/></svg>'}
        ic = {}
        for k_, v_ in svgs.items():
            ic[k_] = os.path.join(icons, f"{k_}-{dim[1:]}.svg").replace("\\", "/")
            if not os.path.exists(ic[k_]):
                with open(ic[k_], "w") as f_:
                    f_.write(v_)
        hov = (QColor(BGC).lighter(175) if not light else QColor("#ececf0")).name()
        app_.setStyleSheet(f"""
QDialog, QMessageBox, QInputDialog {{ background:{bg}; color:{txt}; }}
QDialog QLabel, QMessageBox QLabel {{ color:{txt}; background:transparent; }}
QDialog QWidget {{ color:{txt}; }}
QTabWidget::pane {{ border:1px solid {line}; border-radius:8px; top:-1px; background:{panel}; }}
QTabBar::tab {{ background:transparent; color:{dim}; padding:6px 14px; border:none; border-bottom:2px solid transparent; }}
QTabBar::tab:selected {{ color:{txt}; border-bottom:2px solid {acc}; }}
QTabBar::tab:hover {{ color:{txt}; }}
QPushButton {{ background:{field}; color:{txt}; border:1px solid {line}; border-radius:6px; padding:5px 14px; }}
QPushButton:hover {{ background:{hov}; border-color:{acc}; }}
QPushButton:pressed, QPushButton:checked {{ background:{acc}; color:white; border-color:{acc}; }}
QPushButton:default {{ border-color:{acc}; }}
QPushButton:disabled {{ color:{dim}; border-color:{line}; }}
QPushButton:flat {{ background:transparent; border:none; color:{acc}; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit, QTextEdit {{
    background:{field}; color:{txt}; border:1px solid {line}; border-radius:6px; padding:4px 8px; selection-background-color:{acc}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color:{acc}; }}
QComboBox::drop-down {{ border:none; width:22px; }}
QComboBox::down-arrow {{ image:url({ic["down"]}); width:10px; height:6px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image:url({ic["up"]}); width:9px; height:5px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image:url({ic["down"]}); width:9px; height:5px; }}
QComboBox QAbstractItemView {{ background:{panel}; color:{txt}; border:1px solid {line}; selection-background-color:{acc}; outline:0; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ border:none; width:16px; }}
QCheckBox, QRadioButton {{ color:{txt}; spacing:8px; background:transparent; }}
QCheckBox::indicator {{ width:16px; height:16px; border:1px solid {line}; border-radius:4px; background:{field}; }}
QCheckBox::indicator:checked {{ background:{acc}; border-color:{acc}; image:url({ic["check"]}); }}
QRadioButton::indicator {{ width:14px; height:14px; border:1px solid {line}; border-radius:7px; background:{field}; }}
QRadioButton::indicator:checked {{ background:{acc}; border:1px solid {acc}; }}
QTableWidget, QTreeWidget, QListWidget {{ background:{field}; color:{txt}; border:1px solid {line}; border-radius:6px;
    gridline-color:{line}; selection-background-color:{acc}; alternate-background-color:{panel}; }}
QHeaderView::section {{ background:{panel}; color:{dim}; border:none; border-bottom:1px solid {line}; padding:4px 6px; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:2px; }}
QScrollBar::handle:vertical {{ background:{line}; border-radius:4px; min-height:24px; }}
QScrollBar::handle:vertical:hover {{ background:{acc}; }}
QScrollBar:horizontal {{ background:transparent; height:10px; margin:2px; }}
QScrollBar::handle:horizontal {{ background:{line}; border-radius:4px; min-width:24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
QMenu {{ background:{panel}; color:{txt}; border:1px solid {line}; border-radius:8px; padding:5px; }}
QMenu::item {{ padding:6px 22px 6px 14px; border-radius:5px; background:transparent; }}
QMenu::item:selected {{ background:{acc}; color:white; }}
QMenu::item:disabled {{ color:{dim}; }}
QMenu::separator {{ height:1px; background:{line}; margin:5px 8px; }}
QMenu::indicator {{ width:14px; height:14px; }}
QToolTip {{ background:{panel}; color:{txt}; border:1px solid {line}; border-radius:6px; padding:5px 8px; }}
QDialog QFrame[frameShape="4"] {{ background:{line}; border:none; max-height:1px; min-height:1px; }}
QDialog QFrame[frameShape="5"] {{ background:{line}; border:none; max-width:1px; min-width:1px; }}
QGroupBox {{ border:1px solid {line}; border-radius:8px; margin-top:14px; padding-top:8px; color:{txt}; }}
QGroupBox::title {{ subcontrol-origin:margin; left:10px; padding:0 4px; color:{dim}; }}
QSlider::groove:horizontal {{ height:4px; background:{line}; border-radius:2px; }}
QSlider::handle:horizontal {{ background:{acc}; width:14px; margin:-6px 0; border-radius:7px; }}
QSlider::sub-page:horizontal {{ background:{acc}; border-radius:2px; }}
QProgressBar {{ background:{field}; border:1px solid {line}; border-radius:5px; text-align:center; color:{txt}; }}
QProgressBar::chunk {{ background:{acc}; border-radius:4px; }}
""")
    UI_FONT = "Liberation Sans"
    BASE_W = 1100.0  # logical width: bigger windows scale everything up

    def asset(name):
        if os.environ.get("DOCKWATCH_NO_ASSETS"):
            return None
        pm = QPixmap(os.path.join(HERE, "assets", name))
        return None if pm.isNull() else pm

    _TILES = {}

    def texture(w, h, base, seed=7):
        """Зернистый фон: плитка 192×192 с шумом считается один раз на цвет и раскладывается (раньше — шум на весь
        размер окна точками из Python: ~0.5 с при запуске и при каждом изменении размера)."""
        key = (base.rgba(), seed)
        tile = _TILES.get(key)
        if tile is None:
            T = 192
            tile = QPixmap(T, T); tile.fill(base)
            q = QPainter(tile)
            rnd = random.Random(seed)
            pts = {}
            for _ in range(T * T // 6):
                pts.setdefault(rnd.randint(-7, 7), []).append(QPointF(rnd.randrange(T) + 0.5, rnd.randrange(T) + 0.5))
            for c, ps in pts.items():  # точки одного оттенка — одним вызовом
                q.setPen(QColor(*(min(255, max(0, v + c)) for v in (base.red(), base.green(), base.blue()))))
                q.drawPoints(QPolygonF(ps))
            q.end()
            _TILES[key] = tile
        pm = QPixmap(max(1, w), max(1, h))
        q = QPainter(pm); q.drawTiledPixmap(0, 0, pm.width(), pm.height(), tile); q.end()
        return pm

    def font(px, bold=False, italic=False):
        f = QFont(UI_FONT)
        f.setPixelSize(int(px))
        f.setBold(bold)
        f.setItalic(italic)
        return f

    class DockView(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("dockwatch")
            self.setMinimumSize(900, 560)
            self.resize(1100, 640)
            _FAST_START["on"] = True
            try:
                self.s = snapshot()
            finally:
                _FAST_START["on"] = False
            self.log = []
            self.log_seen = 0     # сколько событий было, когда окно событий открывали в последний раз
            self.evwin = None
            self.rects = {}
            self.bg = None
            self.blink = 0
            self.scale = 1.0
            self.logos = {n: asset(f"{n}.png") for n in ("thinkpad", "ibm", "lenovo")}
            self.hist = {}
            self.editing = False
            self.topview = False  # вид сверху (по кнопке); восстанавливается из настроек ниже
            self.view3d = False   # 3D-вид (по кнопке)
            self.v3 = {"yaw": -28.0, "yaw0": -28.0, "pitch": 24.0, "zoom": 1.0, "lid": 112.0, "lid_t": 112.0, "vel": 0.0,
                       "drag": None, "input": 0.0, "t": time.monotonic(), "intro": None}
            self.port3d = []
            self.anim_on = True
            self.v3_hover = False
            self.xray = False
            self.fan_a = 0.0
            self.showcase = False
            self.showbtn = None
            self.help_t = None
            c0_ = load_config()
            self.view3d = c0_.get("view") == "3d"
            self.topview = c0_.get("view") == "top"
            for k_ in ("yaw", "pitch", "zoom", "lid_t"):
                if isinstance(c0_.get("v3", {}).get(k_), (int, float)):
                    self.v3[k_] = float(c0_["v3"][k_])
            self.v3["yaw"] = (self.v3["yaw"] + 180) % 360 - 180  # в старых настройках мог накопиться угол в тысячи градусов
            self.v3["lid"] = self.v3["lid_t"]; self.v3["yaw0"] = self.v3["yaw"]
            self.kb_down, self.kb_up, self.kb_keys = set(), {}, {}  # нажатые клавиши (коды evdev) для вида сверху
            self.flash = (None, 0.0)  # какая кнопка окна только что нажата (для отклика)
            self.plug_anim = False
            self.top_hover = False
            self.ev_hover = False
            self.dev_hover = False
            self.devwin = None
            self.ask = None      # «куда вставили?»: {"dev":…, "label":…, "cands":[pid…]}
            self.cal = None      # калибровка в окне: {"queue": [pid…], "i": n, "before": {usb names}, "bound": n}
            self.gear_hover = False
            self.drag = None
            self.grects = {}
            self.lit = {}        # pid -> когда порт загорелся (для плавного зажигания)
            self.fan_angle = 0.0
            self.anim_t = time.monotonic()
            self.profile = ""  # powerprofilesctl — ~0.15 с; узнаём в фоне (фоновый опрос всё равно обновит)
            threading.Thread(target=lambda: setattr(self, "profile", power_profile()), daemon=True).start()
            self.setMouseTracking(True)
            self.setFocusPolicy(Qt.StrongFocus)

        def update_state(self, s, events):
            if self.editing:
                return
            dpi_ = next((re.search(r"(\d+) DPI", p_["name"]).group(1) for p_ in s.get("periph", [])
                         if p_["kind"] == "mouse" and re.search(r"(\d+) DPI", p_["name"])), None)
            if dpi_ and getattr(self, "last_dpi", None) not in (None, dpi_):  # нажали кнопку DPI на мыши — показать крупно
                self.osd = (f"🖱 {dpi_} DPI", time.monotonic())
            self.last_dpi = dpi_ or getattr(self, "last_dpi", None)
            self.s = s
            cfg_ = load_config()
            self.plug_anim = bool(cfg_.get("plug_anim"))
            self.anim_on = bool(cfg_.get("animations", True))
            from collections import deque
            for pid, pt in s["ports"].items():
                if pt["busy"]:
                    self.hist.setdefault(pid, deque(maxlen=60)).append(pt.get("rate", 0.0))
                    self.lit.setdefault(pid, time.monotonic())
                else:
                    self.hist.pop(pid, None)
                    self.lit.pop(pid, None)
            for e in events:
                self.log.insert(0, time.strftime("%H:%M:%S  ") + e)
            self.log = self.log[:300]
            self.refresh_events()
            self.refresh_devices()
            self.blink ^= 1
            self.update()

        def dark(self):
            return BGC.lightness() < 100  # логотипы с обоев белые — на светлых темах рисуем надпись

        def interacting(self):
            """Пользователь сейчас крутит 3D (или идёт инерция/въезд камеры) — нужна высокая частота кадров."""
            return self.view3d and (bool(self.v3["drag"]) or abs(self.v3["vel"]) > 1 or self.v3["intro"] is not None)

        def changeEvent(self, e):
            if e.type() == QEvent.ActivationChange and not self.isActiveWindow():
                self.__dict__["focus_lost"] = time.monotonic()
            super().changeEvent(e)

        def drop_caches(self):
            """Окно спрятано в трей: отпустить картинки, которые нужны только для рисования (текстуры 3D до 64 МБ,
            обои и фон в размер окна) — при показе всё пересчитается за доли секунды."""
            self.bg = None
            self.__dict__.pop("wp_img", None)
            self.__dict__.pop("wp_key", None)
            self.__dict__.pop("texcache", None)
            self.__dict__["texbytes"] = 0
            _TILES.clear()

        def animating(self):
            if not cfg_get("animations", True) or self.isMinimized():
                return False
            now = time.monotonic()
            # автовращение 3D — только пока окно активно (и 8 с после ухода фокуса): в фоне не жжём процессор
            idle_ok = self.isActiveWindow() or now - self.__dict__.get("focus_lost", now) < 8
            v3busy = self.view3d and ((self.anim_on and idle_ok) or self.v3["drag"] or abs(self.v3["vel"]) > 1 or self.v3["intro"] is not None
                                      or abs(self.v3["lid"] - self.v3["lid_t"]) > 0.5)
            return bool(self.cal) or bool(self.ask) or v3busy or self.showcase or bool(self.help_t) or any(now - t < 1.3 for t in self.lit.values()) or \
                any(now - t < 0.2 for t in self.kb_up.values()) or now - self.flash[1] < 0.2

        def connector(self, q, kind, c, busy, k=1.0, pid=None):
            fade = 1.0
            if busy and pid in self.lit and cfg_get("animations", True):
                fade = min(1.0, (time.monotonic() - self.lit[pid]) / 0.6)
            q.save()
            q.translate(c)
            q.scale(k, k)
            path, inner = QPainterPath(), QPainterPath()
            if kind == "usb":
                path.addRoundedRect(QRectF(-17, -8, 34, 16), 1.5, 1.5); inner.addRect(QRectF(-13, -5, 26, 4.5))
            elif kind == "usbc":
                path.addRoundedRect(QRectF(-13, -5, 26, 10), 5, 5); inner.addRoundedRect(QRectF(-8, -1.4, 16, 2.8), 1.4, 1.4)
            elif kind == "dockport":
                path.addRoundedRect(QRectF(-34, -10, 68, 20), 10, 10)
                inner.addRoundedRect(QRectF(-24, -4, 22, 8), 4, 4); inner.addRect(QRectF(4, -5, 22, 10))
            elif kind == "vga":
                path.moveTo(-26, -10); path.lineTo(26, -10); path.lineTo(21, 10); path.lineTo(-21, 10); path.closeSubpath()
                for row in (-5, 0, 5):
                    for i in range(5):
                        inner.addEllipse(QPointF(-12 + i * 6, row), 1.1, 1.1)
            elif kind == "dvi":
                path.moveTo(-30, -10); path.lineTo(30, -10); path.lineTo(30, 6); path.lineTo(26, 10); path.lineTo(-26, 10)
                path.lineTo(-30, 6); path.closeSubpath()
                for row in (-5, 0, 5):
                    for i in range(8):
                        inner.addRect(QRectF(-24 + i * 4.4, row - 1, 2.2, 2))
                inner.addRect(QRectF(16, -1, 9, 2))
            elif kind == "firewire":  # IEEE 1394 (6-pin): прямоугольник со скруглённой стороной
                path.moveTo(-14, -7); path.lineTo(10, -7); path.quadTo(16, 0, 10, 7); path.lineTo(-14, 7); path.closeSubpath()
                inner.addRect(QRectF(-10, -2, 18, 4))
            elif kind == "ps2":
                path.addEllipse(QPointF(0, 0), 10, 10)
                for a in range(6):
                    ang = math.radians(200 + a * 28)
                    inner.addEllipse(QPointF(6 * math.cos(ang), 6 * math.sin(ang)), 1.1, 1.1)
                inner.addRect(QRectF(-1.8, -9, 3.6, 4))
            elif kind == "dp":
                path.moveTo(-21, -9); path.lineTo(21, -9); path.lineTo(21, 9); path.lineTo(-15, 9); path.lineTo(-21, 3); path.closeSubpath()
                inner.addRect(QRectF(-15, -4, 30, 4))
            elif kind == "hdmi":
                path.moveTo(-21, -8); path.lineTo(21, -8); path.lineTo(21, 2); path.lineTo(15, 8); path.lineTo(-15, 8)
                path.lineTo(-21, 2); path.closeSubpath(); inner.addRect(QRectF(-15, -3, 30, 3.5))
            elif kind == "dc":
                path.addRect(QRectF(-16, -9, 32, 18)); inner.addRect(QRectF(-9, -3, 18, 6))
            elif kind == "rj45":
                path.moveTo(-18, -16); path.lineTo(18, -16); path.lineTo(18, 8); path.lineTo(7, 8); path.lineTo(7, 14)
                path.lineTo(-7, 14); path.lineTo(-7, 8); path.lineTo(-18, 8); path.closeSubpath()
                for i in range(8):
                    inner.addRect(QRectF(-12 + i * 3.2, -13, 1.6, 6))
            elif kind == "audio":
                path.addEllipse(QPointF(0, 0), 7.5, 7.5); inner.addEllipse(QPointF(0, 0), 3.2, 3.2)
            elif kind == "card":
                # сверху — лоток SIM с отверстием для скрепки, снизу — тонкий слот microSD (светится только он)
                tray = QPainterPath(); tray.addRoundedRect(QRectF(-22, -11, 44, 10), 3, 3)
                q.setPen(QPen(PORT_EDGE, 1.6)); q.setBrush(BODY_LO); q.drawPath(tray)
                q.setPen(Qt.NoPen); q.setBrush(HOLE); q.drawEllipse(QPointF(-15, -6), 1.6, 1.6)
                path.addRoundedRect(QRectF(-22, 3, 44, 5), 2, 2)
                inner.addRect(QRectF(-18, 4.6, 36, 1.8))
            elif kind in ("barrel", "barrel_led", "barrel_dot"):  # круглый разъём питания (с лампочкой сбоку/точкой)
                path.addEllipse(QPointF(0, 0), 8, 8); inner.addEllipse(QPointF(0, 0), 2.6, 2.6)
            elif kind == "led":  # индикатор на корпусе (питание / зарядка)
                lcol = self.s["ports"].get(pid, {}).get("led_color") if pid else None
                if busy:
                    g3 = QRadialGradient(QPointF(0, 0), 13); c3 = QColor(lcol or RED); c3.setAlpha(170); g3.setColorAt(0, c3)
                    c3.setAlpha(0); g3.setColorAt(1, c3); q.setPen(Qt.NoPen); q.setBrush(QBrush(g3)); q.drawEllipse(QPointF(0, 0), 13, 13)
                q.setPen(QPen(PORT_EDGE, 1)); q.setBrush(QColor(lcol or "#e8f4ff") if busy else LED_OFF); q.drawEllipse(QPointF(0, 0), 2.6, 2.6)
                q.restore()
                return
            elif kind == "minidp":
                path.moveTo(-12, -6); path.lineTo(12, -6); path.lineTo(12, 6); path.lineTo(-8, 6); path.lineTo(-12, 2); path.closeSubpath()
                inner.addRect(QRectF(-8, -2.5, 16, 2.5))
            elif kind == "microhdmi":
                path.moveTo(-9, -4); path.lineTo(9, -4); path.lineTo(9, 1.5); path.lineTo(6, 4); path.lineTo(-6, 4); path.lineTo(-9, 1.5)
                path.closeSubpath(); inner.addRect(QRectF(-6, -1.5, 12, 2))
            elif kind == "sdslot":  # тонкий слот карты памяти
                path.addRoundedRect(QRectF(-16, -2.5, 32, 5), 2, 2); inner.addRect(QRectF(-12, -0.8, 24, 1.6))
            elif kind == "sidedock":  # длинный боковой разъём дока (HP) — вытянут вдоль боковины
                path.addRoundedRect(QRectF(-34, -6, 68, 12), 3, 3); inner.addRect(QRectF(-30, -1.6, 60, 3.2))
            elif kind == "smartcard":
                path.addRoundedRect(QRectF(-75, -2.8, 150, 5.6), 2, 2); inner.addRect(QRectF(-71, -0.8, 142, 1.6))
            elif kind == "sim":
                path.addRoundedRect(QRectF(-2.5, -11, 5, 22), 2, 2); inner.addEllipse(QPointF(0, 7), 1, 1)
            elif kind == "lock":  # замок Kensington
                path.addRoundedRect(QRectF(-7, -4, 14, 8), 2, 2); inner.addRect(QRectF(-4, -1, 8, 2))
            else:
                path.addRoundedRect(QRectF(-12, -8, 24, 16), 3, 3)
            if busy:
                if kind == "card":
                    q.translate(0, 5.5)  # свечение — вокруг слота карты, а не лотка SIM
                g = QRadialGradient(QPointF(0, 0), 46)
                cg = QColor(accent(kind)); cg.setAlpha(int(95 * fade)); g.setColorAt(0, cg)
                cg = QColor(accent(kind)); cg.setAlpha(0); g.setColorAt(1, cg)
                q.setPen(Qt.NoPen); q.setBrush(QBrush(g)); q.drawEllipse(QPointF(0, 0), 46, 30)
                if kind == "card":
                    q.translate(0, -5.5)
            ring = (self.s["ports"].get(pid, {}).get("color") if pid and kind in ("audio", "ps2") else None)
            q.setPen(QPen(QColor(ring) if ring else PORT_EDGE, 2.4 if ring else 1.6)); q.setBrush(HOLE); q.drawPath(path)
            q.setPen(Qt.NoPen); q.setBrush(accent(kind) if busy else PIN); q.drawPath(inner)
            if kind == "vga":
                for sx in (-34, 34):
                    q.setBrush(METAL); q.setPen(QPen(QColor("#555"), 1)); q.drawEllipse(QPointF(sx, 0), 5, 5)
                    q.setBrush(HOLE); q.drawEllipse(QPointF(sx, 0), 2, 2)
            if kind == "barrel_dot":  # точка-индикатор зарядки рядом с разъёмом
                q.setPen(Qt.NoPen); q.setBrush(QColor("#f6f6f6") if busy else LED_OFF); q.drawEllipse(QPointF(-15, 0), 2, 2)
            if kind == "barrel_led":  # вертикальная лампочка справа от разъёма: горит, когда док под питанием
                led = QRectF(14, -9, 3.5, 18)
                if busy:
                    g2 = QRadialGradient(led.center(), 14); c2 = QColor("#ffffff"); c2.setAlpha(150); g2.setColorAt(0, c2)
                    c2.setAlpha(0); g2.setColorAt(1, c2); q.setPen(Qt.NoPen); q.setBrush(QBrush(g2)); q.drawEllipse(led.center(), 14, 14)
                q.setPen(Qt.NoPen); q.setBrush(QColor("#f6f6f6") if busy else LED_OFF); q.drawRoundedRect(led, 1.5, 1.5)
            if kind == "rj45":
                for lx, on, col in ((-13, busy, QColor("#3ddc84")), (13, busy and self.blink, QColor("#ffb020"))):
                    q.setPen(Qt.NoPen); q.setBrush(col if on else LED_OFF); q.drawRect(QRectF(lx - 3, -19, 6, 3))
            q.restore()

        def set_view(self, v):
            """normal | top | 3d — с запоминанием в настройках."""
            was3d = self.view3d
            self.topview, self.view3d = v == "top", v == "3d"
            if was3d and not self.view3d:
                self.release_caches()
            self.kb_down.clear()
            if self.editing and v != "normal":
                toggle_edit(False)
            if self.view3d and not was3d:
                st = self.v3; now = time.monotonic()
                # угол — в пределах одного оборота от точки въезда (-150°): автовращение накручивает тысячи градусов,
                # и въезд камеры прокручивал их все за 1.6 с («модель крутится как бешеная»)
                y0 = st["yaw"] if abs(st["yaw"] + 28) > 1 else -28.0
                y0 = (y0 + 180) % 360 - 180
                st.update(t=now, vel=0.0, intro=now if self.anim_on else None, yaw0=y0, yaw=y0)
                if not self.anim_on:
                    st["intro"] = None
                c_ = load_config()
                if not c_.get("v3_hinted"):
                    self.help_t = now + (1.6 if self.anim_on else 0)
                    c_["v3_hinted"] = True; save_config(c_)
            self.save_view()
            self.update()

        def save_view(self):
            c_ = load_config()
            c_["view"] = "3d" if self.view3d else "top" if self.topview else "normal"
            c_["v3"] = {k_: round(self.v3[k_], 1) for k_ in ("yaw", "pitch", "zoom", "lid_t")}
            save_config(c_)

        def release_caches(self):
            """Отдать память картинок 3D (текстуры до 64 МБ, обои): окно спрятано или ушли из 3D — нарисуются заново."""
            self.__dict__["texcache"] = None
            self.__dict__["texbytes"] = 0
            self.__dict__["wp_key"] = self.__dict__["wp_img"] = None

        def hideEvent(self, e):
            self.release_caches()
            self.save_view()
            super().hideEvent(e)

        def save_picture(self):
            d_ = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True).stdout.strip() or os.path.expanduser("~")
            f_ = os.path.join(d_, time.strftime("dockwatch-%Y%m%d-%H%M%S.png"))
            pm_ = self.grab(); pm_.save(f_)
            try:
                QApplication.clipboard().setPixmap(pm_)  # и в буфер обмена — сразу вставить в чат
            except Exception:  # noqa: BLE001 — без буфера (нет сессии) картинка всё равно сохранена
                pass
            self.log.insert(0, time.strftime("%H:%M:%S  ") + tr("saved_pic", x=f_)); self.refresh_events()
            notify(tr("saved_pic", x=f_))

        def show_events(self):
            """Отдельное окно со всеми событиями сессии (новые сверху)."""
            if self.evwin is None:  # события: время отдельно, поиск, полный журнал (history.log) одной кнопкой
                from PySide6.QtWidgets import QTextBrowser, QLineEdit, QHBoxLayout, QPushButton
                w = QDialog(self); w.setWindowTitle("DockWatch · " + tr("events")); w.resize(760, 560)
                lay = QVBoxLayout(w); top_ = QHBoxLayout()
                self.evfind = QLineEdit(); self.evfind.setPlaceholderText(tr("find")); self.evfind.setClearButtonEnabled(True)
                top_.addWidget(self.evfind, 1)
                hb = QPushButton(tr("m_history").rstrip("…")); top_.addWidget(hb)
                hb.clicked.connect(lambda: (os.makedirs(os.path.dirname(HISTORY), exist_ok=True), open(HISTORY, "a").close(), open_path(HISTORY)))
                lay.addLayout(top_)
                t = QTextBrowser()
                t.setStyleSheet(f"QTextBrowser {{ background:{BGC.name()}; color:{TXT.name()}; border:1px solid {EDGE.name()};"
                                f" border-radius:8px; padding:6px; font-size:14px; }}")
                lay.addWidget(t)
                self.evwin, self.evtext, self.evhtml = w, t, ""
                self.evfind.textChanged.connect(lambda _: self.refresh_events())
            self.evwin.show(); self.evwin.raise_(); self.evwin.activateWindow()
            self.log_seen = len(self.log)
            self.refresh_events()
            self.update()

        def show_devices(self):
            if self.devwin is None:  # список подключённого: карточки по портам и поиск
                from PySide6.QtWidgets import QTextBrowser, QLineEdit
                w = QDialog(self); w.setWindowTitle("DockWatch · " + tr("connected")); w.resize(760, 600)
                lay = QVBoxLayout(w)
                self.devfind = QLineEdit(); self.devfind.setPlaceholderText(tr("find")); self.devfind.setClearButtonEnabled(True)
                lay.addWidget(self.devfind)
                t = QTextBrowser(); t.setOpenLinks(False)
                t.setStyleSheet(f"QTextBrowser {{ background:{BGC.name()}; color:{TXT.name()}; border:1px solid {EDGE.name()};"
                                f" border-radius:8px; padding:6px; font-size:14px; }}")
                lay.addWidget(t)
                self.devwin, self.devtext, self.devhtml = w, t, ""
                self.devfind.textChanged.connect(lambda _: self.refresh_devices())
            self.devwin.show(); self.devwin.raise_(); self.devwin.activateWindow()
            self.refresh_devices()  # после show: обновляется только видимое окно

        def refresh_devices(self):
            if self.devwin is None or not self.devwin.isVisible():
                return
            import html as html_
            needle = self.devfind.text().strip().lower() if getattr(self, "devfind", None) else ""
            rows = [(pt["label"], it, st, accent(pt["kind"]).name()) for pt in self.s["ports"].values()
                    for it, st in zip(pt["items"], pt["stats"])]
            rows += [("?", it, st, "#c9a227") for it, st in zip(self.s["loose"], self.s["loose_stats"])]
            if needle:
                rows = [r_ for r_ in rows if needle in (r_[0] + " " + r_[1] + " " + r_[2]).lower()]
            e = html_.escape
            parts = []
            for lab, it, st, col in rows:
                parts.append(f"<table width='100%' cellspacing='0' cellpadding='6' style='margin-bottom:6px;"
                             f"background:{BODY_HI.name()};border-radius:8px'><tr>"
                             f"<td width='110' style='color:{col};font-weight:600'>● {e(lab)}</td>"
                             f"<td><span style='color:{TXT.name()}'>{e(it)}</span>"
                             + (f"<br><span style='color:{STATC.name()};font-size:12px'>{e(st)}</span>" if st else "") + "</td></tr></table>")
            doc = "".join(parts) or f"<p style='color:{DIM.name()}'>{e(tr('nothing'))}</p>"
            past = [x for x in dev_seen_list(set((self.s.get("devs") or {}).keys())) if not needle or needle in x[0].lower()][:40]
            if past:  # раньше подключались: что это была за флешка и когда
                doc += f"<p style='color:{DIM.name()};margin-top:14px'><b>{e(tr('dev_past'))}</b></p><table width='100%' cellpadding='3'>"
                doc += "".join(f"<tr><td style='color:{TXT.name()}'>{e(nm)}</td><td width='140' style='color:{DIM.name()}'>{e(ago(ts))}</td>"
                               f"<td width='70' style='color:{DIM.name()}'>×{n}</td></tr>" for nm, ts, n in past) + "</table>"
            if doc != self.devhtml:
                self.devhtml = doc
                sb = self.devtext.verticalScrollBar().value()
                self.devtext.setHtml(doc); self.devtext.verticalScrollBar().setValue(sb)

        def refresh_events(self):
            if self.evwin is not None and self.evwin.isVisible():
                import html as html_
                needle = self.evfind.text().strip().lower() if getattr(self, "evfind", None) else ""
                rows = [ln for ln in self.log if needle in ln.lower()]
                e = html_.escape
                out = []
                for ln in rows:
                    tm, _, txt = ln.partition("  ")
                    out.append(f"<tr><td width='70' style='color:{DIM.name()};font-family:monospace'>{e(tm)}</td>"
                               f"<td style='color:{TXT.name()}'>{e(txt)}</td></tr>")
                doc = (f"<table cellspacing='0' cellpadding='4' width='100%'>{''.join(out)}</table>" if out
                       else f"<p style='color:{DIM.name()}'>{e(tr('quiet'))}</p>")
                if doc != self.evhtml:
                    self.evhtml = doc; self.evtext.setHtml(doc)
                self.log_seen = len(self.log)

        def plug(self, q, c, kz, dt, kind, angle=0.0, edge=None):
            """Штекер въезжает в разъём: металл уходит внутрь (прячется за краем разъёма), корпус остаётся снаружи
            и плавно растворяется. angle — откуда идёт штекер (0 — снизу, 90 — слева, -90 — справа, 180 — сверху)."""
            T_IN, T_HOLD, T_OUT = 0.5, 0.35, 0.45
            if dt > T_IN + T_HOLD + T_OUT:
                return
            t = min(1.0, dt / T_IN)
            e = 1 - (1 - t) ** 3  # ease-out
            alpha = 1.0 if dt < T_IN + T_HOLD else max(0.0, 1 - (dt - T_IN - T_HOLD) / T_OUT)
            w = {"usbc": 15, "hdmi": 24, "dp": 22, "vga": 30, "rj45": 20, "audio": 7, "dc": 11, "minidp": 15,
                 "microhdmi": 14}.get(kind, 18) * kz
            if edge is None:  # нижний край разъёма в виде сбоку
                edge = {"usbc": 4, "audio": 5, "hdmi": 6, "dp": 7, "vga": 9, "rj45": 11, "dc": 7}.get(kind, 7) * kz
            th = 12 * kz                      # металлический язычок
            bw, bh = w + 10 * kz, 22 * kz     # пластиковый корпус
            body_top = edge + (1 - e) * 46 * kz
            q.save(); q.translate(c); q.rotate(angle); q.setOpacity(alpha); q.setRenderHint(QPainter.Antialiasing)
            # минималистично, в цветах темы: плоский корпус, прямой кабель, металл — одним цветом
            body_bot = body_top + bh
            q.setPen(QPen(EDGE, 3 * kz, Qt.SolidLine, Qt.RoundCap))
            q.drawLine(QPointF(0, body_bot), QPointF(0, body_bot + 60 * kz))
            q.save(); q.setClipRect(QRectF(-200, edge, 400, 400))  # металл виден только снаружи разъёма
            q.setPen(Qt.NoPen); q.setBrush(METAL)
            tip = QRectF(-w / 2, body_top - th, w, th + 1)
            rr = th / 2 if kind == "usbc" else (w / 2 if kind in ("audio", "dc") else 1.5)
            q.drawRoundedRect(tip, rr, rr)
            q.restore()
            q.setPen(QPen(EDGE, 1.2)); q.setBrush(BODY)
            q.drawRoundedRect(QRectF(-bw / 2, body_top, bw, bh), 4 * kz, 4 * kz)
            q.setPen(QPen(accent(kind), 1.6 * kz))  # тонкая полоска цвета порта
            q.drawLine(QPointF(-bw / 2 + 4 * kz, body_top + 4 * kz), QPointF(bw / 2 - 4 * kz, body_top + 4 * kz))
            q.restore()
            if dt > T_IN * 0.85:  # волна в момент контакта
                r_ = (dt - T_IN * 0.85) / 0.6
                if r_ < 1:
                    col = QColor(accent(kind)); col.setAlphaF(max(0.0, 0.6 * (1 - r_)))
                    q.save(); q.setPen(QPen(col, 1.2 * kz)); q.setBrush(Qt.NoBrush)
                    q.drawEllipse(c, (10 + 26 * r_) * kz, (8 + 18 * r_) * kz); q.restore()

        def draw_deck(self, q, x0, y0, lw, lh, kz, top, body=True):
            """Верх корпуса: клавиатура (с подсветкой нажатых), тачпад, трекпойнт, питание, сканер, надпись.
            Используется видом сверху и как текстура верхней грани в 3D (body=False — без самого корпуса и петель)."""
            if body:
                body = QRectF(x0, y0, lw, lh)
                grad = QLinearGradient(body.topLeft(), body.bottomLeft())
                grad.setColorAt(0, BODY_HI); grad.setColorAt(0.08, BODY); grad.setColorAt(1, BODY_LO)
                q.setPen(QPen(EDGE, 1.5)); q.setBrush(QBrush(grad)); q.drawRoundedRect(body, 14, 14)
                q.setPen(QPen(EDGE, 1)); q.setBrush(QColor(150, 150, 155))
                for hx in top["hinges"]:
                    q.drawRoundedRect(QRectF(x0 + lw * hx - 8 * kz, y0 - 3 * kz, 16 * kz, 7 * kz), 2, 2)
            lap = self.s.get("laptop") or {}
            k_ = top["keyboard"]
            kb = QRectF(x0 + lw * k_["x"], y0 + lh * k_["y"], lw * k_["w"], lh * k_["h"])
            numpad = k_.get("layout") == "numpad"
            units = 19.0 if numpad else 15.0
            u = kb.width() / units
            rh = kb.height() / 5.6           # обычный ряд; ряд F-клавиш — 0.6
            gap = 1.6 * kz
            self.kb_keys = {}
            now = time.monotonic()
            m_ = self.s.get("media") or {}
            glow = (m_.get("kbd") or 0) / max(1, m_.get("kbd_max") or 1)

            def key(xu, yy, wu, hh, lab="", code=None):
                r = QRectF(kb.left() + xu * u + gap / 2, yy + gap / 2, wu * u - gap, hh - gap)
                down = code is not None and (code in self.kb_down or now - self.kb_up.get(code, -9) < 0.18)
                if down:  # нажата: подсветка цветом темы и «утоплена» на пиксель
                    g_ = QRadialGradient(r.center(), r.width()); c_ = QColor(RED); c_.setAlpha(120); g_.setColorAt(0, c_)
                    c_.setAlpha(0); g_.setColorAt(1, c_); q.setPen(Qt.NoPen); q.setBrush(QBrush(g_))
                    q.drawRoundedRect(r.adjusted(-5, -5, 5, 5), 6, 6)
                    r = r.translated(0, 1)
                if glow > 0 and not down:  # подсветка клавиатуры: свет из-под клавиш (цвет модели: белый, красный, RGB…)
                    kl = top.get("kbd_light")
                    if kl == "rgb":  # RGB по зонам слева направо
                        hue = int(360 * min(0.999, max(0.0, (r.center().x() - x0) / max(1.0, lw))))
                        lc = QColor.fromHsv(hue, 200, 255)
                    else:
                        lc = QColor(kl) if kl else QColor(235, 240, 255)
                    lc.setAlpha(int(55 * glow)); q.setPen(Qt.NoPen); q.setBrush(lc); q.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), 3, 3)
                q.setPen(QPen(RED if down else KEY_EDGE, 1)); q.setBrush(RED.darker(160) if down else KEYC)
                q.drawRoundedRect(r, 2.5, 2.5)
                if lab and r.width() > 9:
                    q.setFont(font(max(6, int(7 * kz))))
                    q.setPen(TXT if down else QColor(240, 244, 255, int(130 + 125 * glow)) if glow > 0 else DIM)
                    q.drawText(r.adjusted(2, 0, -1, 0), Qt.AlignLeft | Qt.AlignVCenter if len(lab) > 2 else Qt.AlignCenter, lab)
                if code is not None:
                    self.kb_keys[code] = r
            yy = kb.top()
            frow = [("Esc", 1)] + [(f"F{i}", c) for i, c in zip(range(1, 13), (59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 87, 88))] + \
                [("Hm", 102), ("End", 107), ("Ins", 110), ("Del", 111)]
            if k_.get("power_key"):  # кнопка питания — последней клавишей ряда F
                frow.append(("⏻", None))
            for i, (lab, code) in enumerate(frow):
                key(i * units / len(frow), yy, units / len(frow), rh * 0.6, lab, code)
            yy += rh * 0.6
            rows_k = [
                [("`", 41, 1)] + [(str((i + 1) % 10), 2 + i, 1) for i in range(10)] + [("-", 12, 1), ("=", 13, 1), ("⌫", 14, 2)],
                [("Tab", 15, 1.5)] + [(ch, 16 + i, 1) for i, ch in enumerate("QWERTYUIOP")] + [("[", 26, 1), ("]", 27, 1), ("\\", 43, 1.5)],
                [("Caps", 58, 1.75)] + [(ch, 30 + i, 1) for i, ch in enumerate("ASDFGHJKL")] + [(";", 39, 1), ("'", 40, 1), ("Enter", 28, 2.25)],
                [("Shift", 42, 2.25)] + [(ch, c, 1) for ch, c in zip("ZXCVBNM,./", (44, 45, 46, 47, 48, 49, 50, 51, 52, 53))] + [("Shift", 54, 2.75)],
            ]
            row_y = []
            for row_ in rows_k:
                row_y.append(yy)
                xu = 0
                for lab, code, wu in row_:
                    key(xu, yy, wu, rh, lab, code); xu += wu
                yy += rh
            row_y.append(yy)
            xu = 0
            bottom = (("Fn", None, 1), ("Ctrl", 29, 1), ("⊞", 125, 1), ("Alt", 56, 1), ("", 57, 5), ("Alt", 100, 1),
                      ("Prt", 99, 1), ("Ctrl", 97, 1)) if k_.get("fn_left", True) else \
                (("Ctrl", 29, 1), ("Fn", None, 1), ("⊞", 125, 1), ("Alt", 56, 1), ("", 57, 5), ("Alt", 100, 1),
                 ("Ctrl", 97, 1), ("☰", 127, 1))
            for lab, code, wu in bottom:
                key(xu, yy, wu, rh, lab, code); xu += wu
            for j, (top_k, bot_k) in enumerate(((("PU", 104), ("←", 105)), (("↑", 103), ("↓", 108)), (("PD", 109), ("→", 106)))):
                key(xu + j, yy, 1, rh / 2, *top_k); key(xu + j, yy + rh / 2, 1, rh / 2, *bot_k)
            if numpad:  # цифровой блок справа (15–17")
                pad = [[("Num", 69), ("/", 98), ("*", 55), ("-", 74)], [("7", 71), ("8", 72), ("9", 73), ("+", 78)],
                       [("4", 75), ("5", 76), ("6", 77), ("+", None)], [("1", 79), ("2", 80), ("3", 81), ("⏎", 96)],
                       [("0", 82), ("0", None), (".", 83), ("⏎", None)]]
                for i, row_ in enumerate(pad):
                    for j, (lab, code) in enumerate(row_):
                        key(15.2 + j * 0.95, row_y[i] if i < len(row_y) else yy, 0.95, rh, lab, code)
            kb_bottom = yy + rh
            if top.get("trackpoint"):  # трекпойнт между G, H и B
                q.setPen(Qt.NoPen); q.setBrush(RED)
                q.drawEllipse(QPointF(kb.left() + 6.75 * u, row_y[3]), 4.2 * kz, 4.2 * kz)
            if top.get("power"):  # отдельная круглая кнопка питания
                pxy = QPointF(x0 + lw * top["power"][0], y0 + lh * top["power"][1])
                q.setPen(QPen(EDGE, 1)); q.setBrush(KEYC); q.drawEllipse(pxy, 7 * kz, 7 * kz)
                q.setPen(QPen(LED_ON, 1)); q.drawEllipse(pxy, 2 * kz, 2 * kz)
            # тачпад; у ThinkPad над ним три кнопки с красными полосками
            t_ = top["touchpad"]
            cx_ = kb.left() + t_.get("under_u", 6.6) * u if "x" not in t_ else x0 + lw * t_["x"]
            tw_, top_ = lw * t_["w"], kb_bottom + lh * 0.03
            if top.get("buttons"):
                bh_ = lh * 0.055
                q.setPen(QPen(KEY_EDGE, 1)); q.setBrush(KEYC)
                for k2, (a_, b_) in enumerate(((0, 0.4), (0.4, 0.6), (0.6, 1.0))):
                    br = QRectF(cx_ - tw_ / 2 + tw_ * a_ + 1, top_, tw_ * (b_ - a_) - 2, bh_)
                    q.drawRoundedRect(br, 2, 2)
                    if k2 != 1 and top.get("trackpoint"):
                        q.setPen(Qt.NoPen); q.setBrush(RED)
                        q.drawRect(QRectF(br.left() + 3, br.top() + bh_ * 0.35, br.width() - 6, 1.6 * kz))
                        q.setPen(QPen(KEY_EDGE, 1)); q.setBrush(KEYC)
                top_ += bh_ + 3 * kz
            tp = QRectF(cx_ - tw_ / 2, top_, tw_, y0 + lh * t_.get("bottom", 0.93) - top_)
            q.setPen(QPen(KEY_EDGE, 1)); q.setBrush(BODY_HI); q.drawRoundedRect(tp, 6, 6)
            if top.get("fingerprint"):
                fx, fy_ = top["fingerprint"]
                q.setPen(QPen(EDGE, 1)); q.setBrush(KEYC)
                q.drawRoundedRect(QRectF(x0 + lw * fx - 8 * kz, y0 + lh * fy_ - 6 * kz, 16 * kz, 12 * kz), 3, 3)
            lg = top.get("logo")
            if lg:  # надпись бренда на корпусе
                q.save(); q.translate(x0 + lw * lg.get("x", 0.86), y0 + lh * lg.get("y", 0.86)); q.rotate(lg.get("angle", 0))
                q.setFont(font(int(13 * kz), True, True)); q.setPen(DIM)
                q.drawText(QRectF(-80 * kz, -12 * kz, 160 * kz, 24 * kz), Qt.AlignCenter, lg.get("text") or lap.get("brand", ""))
                q.restore()

        def top_view(self, q, y, W, kz):
            """Вид сверху: ноутбук с клавиатурой, порты по бокам (по своим местам), док — полосой сзади.
            Раскладка корпуса — из раздела "top" профиля (как схема портов), иначе — шаблон по размеру/бренду."""
            top = top_spec(self.s.get("laptop") or {})
            mw, mh = top["size"]
            lw = 420 * kz * min(1.12, mw / 331)
            lh = lw * mh / mw
            dock = self.s.get("dock") if not self.s.get("dock_hidden") else None
            x0 = (W - lw) / 2
            y0 = y + (112 if dock else 46) * kz
            q.setFont(font(13, italic=True)); q.setPen(DIM)
            q.drawText(QPointF(28, y + 12), tr("top_title"))

            def mark(px, py, vertical, pt, label_side, lift=0):
                busy = pt["busy"]
                w, h = (8 * kz, 22 * kz) if vertical else (22 * kz, 8 * kz)
                r = QRectF(px - w / 2, py - h / 2, w, h)
                if busy:
                    g = QRadialGradient(QPointF(px, py), 18 * kz); c = QColor(accent(pt["kind"])); c.setAlpha(150)
                    g.setColorAt(0, c); c.setAlpha(0); g.setColorAt(1, c)
                    q.setPen(Qt.NoPen); q.setBrush(QBrush(g)); q.drawEllipse(QPointF(px, py), 18 * kz, 18 * kz)
                q.setPen(QPen(PORT_EDGE, 1)); q.setBrush(accent(pt["kind"]) if busy else HOLE); q.drawRoundedRect(r, 2, 2)
                q.setFont(font(10, bold=busy)); q.setPen(accent(pt["kind"]) if busy else DIM)
                lab = pt["label"]
                if label_side == "left":
                    q.drawText(QRectF(px - 170 * kz, py - 8, 158 * kz, 16), Qt.AlignRight | Qt.AlignVCenter, lab)
                elif label_side == "right":
                    q.drawText(QRectF(px + 12 * kz, py - 8, 158 * kz, 16), Qt.AlignLeft | Qt.AlignVCenter, lab)
                elif label_side == "up":
                    if lift:
                        q.setPen(QPen(LINEC, 1)); q.drawLine(QPointF(px, py - 7 * kz), QPointF(px, py - 26 * kz))
                        q.setPen(accent(pt["kind"]) if busy else DIM)
                    q.drawText(QRectF(px - 40, py - (26 + lift) * kz, 80, 14), Qt.AlignCenter, lab)
                else:
                    q.drawText(QRectF(px - 40, py + 10 * kz, 80, 14), Qt.AlignCenter, lab)
                self.rects[pt["id"]] = r.adjusted(-8, -8, 8, 8)
                if busy and self.plug_anim and pt["id"] in self.lit:  # штекер приходит снаружи корпуса
                    ang = {"left": 90, "right": -90, "up": 180, "down": 0}[label_side]
                    self.plug(q, QPointF(px, py), kz * 0.7, time.monotonic() - self.lit[pt["id"]], pt["kind"], ang, 0)

            # док сзади: задняя панель смотрит назад, поэтому сверху её порядок зеркальный
            if dock:
                dr = QRectF(x0 - 90 * kz, y0 - 50 * kz, lw + 180 * kz, 30 * kz)
                q.setPen(QPen(EDGE, 1.2)); q.setBrush(BODY_LO); q.drawRoundedRect(dr, 6, 6)
                dps = sorted((pt for pt in self.s["ports"].values() if pt["owner"] == "dock"), key=lambda p_: -p_["x"])
                for i, pt in enumerate(dps):  # подписи вплотную стоящих разъёмов — в два яруса
                    mark(dr.left() + dr.width() * (1 - pt["x"]), dr.top(), False, pt, "up", 16 if i % 2 else 0)
            self.draw_deck(q, x0, y0, lw, lh, kz, top)
            # порты ноутбука по бокам: левый бок — сзади наперёд сверху вниз, правый — наоборот (как смотреть с боку)
            side_of = {}
            for g in self.s["groups"]:
                gid = g["id"].lower()
                side_of[g["id"]] = ("left" if "left" in gid else "right" if "right" in gid else
                                    "rear" if ("rear" in gid or "back" in gid) else "front" if "front" in gid else None)
            for pt in self.s["ports"].values():
                if pt["owner"] != "laptop" or pt["kind"] == "led":  # светодиоды сверху не видны
                    continue
                sd = side_of.get(pt["g"])
                if sd == "left":
                    mark(x0, y0 + lh * (0.03 + 0.94 * pt["x"]), True, pt, "left")
                elif sd == "right":
                    mark(x0 + lw, y0 + lh * (0.03 + 0.94 * (1 - pt["x"])), True, pt, "right")
                elif sd == "rear":
                    mark(x0 + lw * (1 - pt["x"]), y0, False, pt, "up")
                elif sd == "front":
                    mark(x0 + lw * pt["x"], y0 + lh, False, pt, "down")
            # Bluetooth-устройства рядом с ноутбуком: значок по типу и заряд
            bts = (self.s.get("net") or {}).get("bt", [])
            if bts:
                icon = {"audio": "🎧", "mouse": "🖱", "keyboard": "⌨", "gaming": "🎮", "phone": "📱"}
                q.setFont(font(11))
                fm_ = QFontMetricsF(font(11))
                chips = []
                for name, bat, *rest in bts:
                    ic = next((v for k, v in icon.items() if k in (rest[0] if rest else "")), "ᛒ")
                    chips.append(f"{ic} {name}" + (f" · {bat}%" if bat is not None else ""))
                widths = [fm_.horizontalAdvance(c) + 24 for c in chips]
                cx = x0 + lw / 2 - (sum(widths) + 10 * (len(chips) - 1)) / 2
                cy = y0 + lh + 14 * kz
                for c, w_ in zip(chips, widths):
                    r = QRectF(cx, cy, w_, 24)
                    q.setPen(QPen(QColor(LED_ON.red(), LED_ON.green(), LED_ON.blue(), 90), 1)); q.setBrush(KEYC)
                    q.drawRoundedRect(r, 12, 12)
                    q.setPen(TXT); q.drawText(r, Qt.AlignCenter, c)
                    cx += w_ + 10
                return y0 + lh + 50 * kz
            return y0 + lh + 40 * kz

        # ---------- 3D-вид: свой маленький движок на QPainter (без OpenGL — работает и на слабых ноутах)
        def view_3d(self, q, y, W, H):
            """Модель всегда в «родных» цветах ноутбука (ThinkPad — чёрный), даже в светлой теме интерфейса."""
            ui = THEME["name"]
            lap_ = self.s.get("laptop") or {}
            mt = lap_.get("theme") if lap_.get("theme") in THEMES and lap_.get("theme") != "light" else "thinkpad"
            if mt != ui:
                apply_theme(mt)
            try:
                return self._view_3d(q, y, W, H, ui)
            finally:
                if mt != ui:
                    apply_theme(ui)

        def _view_3d(self, q, y, W, H, ui_theme):
            """Ноутбук в 3D: крутить мышкой, колесо — масштаб, Shift+колесо — крышка, двойной клик — сброс.
            Грани с текстурами (клавиатура, порты по бокам, экран, логотип) рисуются через проективное отображение."""
            st = self.v3
            now = time.monotonic()
            dt = min(0.1, now - st["t"]); st["t"] = now
            anim = self.anim_on
            if st.get("intro") is not None:  # въезд камеры и открытие крышки при входе в 3D
                k = min(1.0, (now - st["intro"]) / 1.6)
                e = 1 - (1 - k) ** 3
                st["yaw"] = st["yaw0"] - 122 * (1 - e)  # всегда одинаковый плавный доворот к последнему ракурсу
                st["pitch"] = 6 + (24 - 6) * e
                st["lid"] = 112 * min(1.0, max(0.0, (k - 0.15) / 0.85)) ** 0.8
                if k >= 1:
                    st["intro"] = None; st["input"] = now
            elif not st["drag"]:
                if abs(st["vel"]) > 1:
                    st["yaw"] += st["vel"] * dt; st["vel"] *= 0.9 ** (dt * 60)
                elif self.showcase or (anim and now - st["input"] > 5):
                    st["yaw"] += (14 if self.showcase else 7) * dt  # плавное вращение, когда не трогают
                if abs(st["yaw"]) > 720:
                    st["yaw"] = (st["yaw"] + 180) % 360 - 180  # не копим обороты
                st["lid"] += (st["lid_t"] - st["lid"]) * min(1.0, dt * 6)
            lap = self.s.get("laptop") or {}
            top = top_spec(lap)
            Wm, Dm = top["size"]
            pc = bool(self.s.get("desktop"))
            if pc:
                self.xray = False                 # рентген — только у ноутбуков
                Wm, Dm = 190.0, 420.0             # корпус Midi-Tower: ширина × глубина, мм
            Hb = 24.0 if Wm > 345 else 21.0  # без описания в профиле — чуть толще настоящего, чтобы порты на боках было видно
            bspec = top.get("body") or {}  # форма корпуса модели: толщина сзади/спереди (клин), толщина крышки, радиус углов
            if bspec.get("h") and not pc:
                Hb = float(bspec["h"][0])
            Hf = float((bspec.get("h") or [Hb, Hb])[-1]) if not pc else Hb  # высота у переднего края (клин)
            Ht = float(bspec.get("lid", 6.0))                             # толщина крышки
            Rc = float(bspec.get("r", 0.0))                               # скругление углов в плане, мм
            rear = bspec.get("rear") if not pc else None  # выступ сзади за петлями с портами (Legion, LOQ): {"d": мм, "w": доля ширины, "h": мм}
            Zb = -Dm / 2 + (float(rear["d"]) if rear else 0.0)            # задний край основной части и крышки
            dock = self.s.get("dock") if (self.s.get("docked") and not self.s.get("dock_hidden")) else None  # в 3D док — только когда ноут в нём
            top_y, bot_y = 70.0, H - 40.0           # 3D на всё окно (интерфейс поверх); центр чуть ниже шапки
            avail_h = max(160.0, bot_y - top_y)
            FIT = {"sc": 1.0, "cx": 0.0, "cy": 0.0, "mx": 0.0, "my": 0.0, "mz": 0.0}
            yaw, pitch = math.radians(st["yaw"]), math.radians(st["pitch"])
            cyw, syw, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
            F = 1100.0
            yoff = 0.0  # центрирование делает FIT

            def rot(v):
                x_, y_, z_ = v
                x1 = x_ * cyw + z_ * syw
                z1 = -x_ * syw + z_ * cyw
                return (x1, y_ * cp - z1 * sp, y_ * sp + z1 * cp)

            def proj(v):  # горячая функция (тысячи вызовов за кадр): поворот встроен, без лишних вызовов
                x_ = v[0] - FIT["mx"]; y_ = v[1] - yoff - FIT["my"]; z_ = v[2] - FIT["mz"]
                z1 = -x_ * syw + z_ * cyw
                z2 = y_ * sp + z1 * cp
                k = F / max(60.0, F - z2) * FIT["sc"]
                return QPointF(FIT["cx"] + (x_ * cyw + z_ * syw) * k, FIT["cy"] - (y_ * cp - z1 * sp) * k), z2

            light = (-0.35, 0.85, 0.45)
            ln = math.sqrt(sum(c * c for c in light)); light = tuple(c / ln for c in light)
            faces = []

            def box(x0_, x1_, y0_, y1_, z0_, z1_, color, tex=None, xf=None, layer=1, shell=False, group="laptop"):
                """Грани коробки; tex: {"top"/"front"/...: (ширина, высота, рисовалка)}; xf — доп. поворот (крышка)."""
                P = {
                    "top": ([(x0_, y1_, z0_), (x1_, y1_, z0_), (x1_, y1_, z1_), (x0_, y1_, z1_)], (0, 1, 0)),
                    "bottom": ([(x0_, y0_, z1_), (x1_, y0_, z1_), (x1_, y0_, z0_), (x0_, y0_, z0_)], (0, -1, 0)),
                    "front": ([(x0_, y1_, z1_), (x1_, y1_, z1_), (x1_, y0_, z1_), (x0_, y0_, z1_)], (0, 0, 1)),
                    "back": ([(x1_, y1_, z0_), (x0_, y1_, z0_), (x0_, y0_, z0_), (x1_, y0_, z0_)], (0, 0, -1)),
                    "left": ([(x0_, y1_, z0_), (x0_, y1_, z1_), (x0_, y0_, z1_), (x0_, y0_, z0_)], (-1, 0, 0)),
                    "right": ([(x1_, y1_, z1_), (x1_, y1_, z0_), (x1_, y0_, z0_), (x1_, y0_, z1_)], (1, 0, 0)),
                }
                for name, (pts, n) in P.items():
                    if xf:
                        pts = [xf(p_) for p_ in pts]; n = xf(n, normal=True)
                    faces.append((pts, n, color, (tex or {}).get(name), layer, shell, group))

            def rbody(x0_, x1_, y0_, y1_, z0_, z1_, r_, color, tex=None, xf=None, shell=False, group="laptop", y1f=None):
                """Призма со скруглёнными углами в плане (r_), верх может опускаться к переднему краю (y1f — клин).
                Текстуры верха/низа натягиваются на описанный прямоугольник и обрезаются по скруглённому контуру;
                боковые текстуры — на прямые участки сторон."""
                tex = tex or {}
                y1f = y1_ if y1f is None else y1f
                r_ = max(0.0, min(r_, (x1_ - x0_) / 2 - 1, (z1_ - z0_) / 2 - 1))

                def ytop(z_):
                    return y1_ + (y1f - y1_) * (z_ - z0_) / (z1_ - z0_)
                ring = []  # контур по часовой (вид сверху: x вправо, z к зрителю), от заднего левого угла
                segs = 4 if r_ > 0 else 0
                for cx_, cz_, a0 in ((x1_ - r_, z0_ + r_, -90), (x1_ - r_, z1_ - r_, 0), (x0_ + r_, z1_ - r_, 90), (x0_ + r_, z0_ + r_, 180)):
                    for k in range(segs + 1):
                        a_ = math.radians(a0 + 90 * k / max(1, segs))
                        ring.append((cx_ + r_ * math.cos(a_), cz_ + r_ * math.sin(a_)))
                if not segs:
                    ring = [(x1_, z0_), (x1_, z1_), (x0_, z1_), (x0_, z0_)]
                X = (lambda p_: xf(p_)) if xf else (lambda p_: p_)
                XN = (lambda n_: xf(n_, normal=True)) if xf else (lambda n_: n_)
                # верх (с наклоном клина) и низ
                tn = (0.0, 1.0, (y1_ - y1f) / (z1_ - z0_)); ln_ = math.sqrt(1 + tn[2] ** 2); tn = (0.0, 1 / ln_, tn[2] / ln_)
                top_pts = [X((x_, ytop(z_), z_)) for x_, z_ in ring]
                quad_t = [X(v) for v in ((x0_, y1_, z0_), (x1_, y1_, z0_), (x1_, y1f, z1_), (x0_, y1f, z1_))]
                t_ = tex.get("top")
                faces.append((top_pts, XN(tn), color, (t_ + (quad_t,)) if t_ and segs else t_, 1, shell, group))
                bot_pts = [X((x_, y0_, z_)) for x_, z_ in reversed(ring)]
                quad_b = [X(v) for v in ((x0_, y0_, z1_), (x1_, y0_, z1_), (x1_, y0_, z0_), (x0_, y0_, z0_))]
                b_ = tex.get("bottom")
                faces.append((bot_pts, XN((0, -1, 0)), color, (b_ + (quad_b,)) if b_ and segs else b_, 1, shell, group))
                # боковые прямые участки — с текстурами (порты), скругления — гладкие
                sides = {"back": ((x1_ - r_, z0_), (x0_ + r_, z0_), (0, 0, -1)), "right": ((x1_, z1_ - r_), (x1_, z0_ + r_), (1, 0, 0)),
                         "front": ((x0_ + r_, z1_), (x1_ - r_, z1_), (0, 0, 1)), "left": ((x0_, z0_ + r_), (x0_, z1_ - r_), (-1, 0, 0))}
                for name, ((ax, az), (bx, bz), n_) in sides.items():
                    if abs(ax - bx) + abs(az - bz) < 0.5:
                        continue
                    pts = [X((ax, ytop(az), az)), X((bx, ytop(bz), bz)), X((bx, y0_, bz)), X((ax, y0_, az))]
                    faces.append((pts, XN(n_), color, tex.get(name), 1, shell, group))
                if segs:
                    n_r = len(ring)
                    for i in range(n_r):
                        if i % (segs + 1) == segs:
                            continue  # переход к следующему углу — это прямой участок, он уже есть
                        (ax, az), (bx, bz) = ring[i], ring[i + 1]
                        mx_, mz_ = (ax + bx) / 2, (az + bz) / 2
                        cx_ = x1_ - r_ if mx_ > (x0_ + x1_) / 2 else x0_ + r_; cz_ = z1_ - r_ if mz_ > (z0_ + z1_) / 2 else z0_ + r_
                        nl = math.hypot(mx_ - cx_, mz_ - cz_) or 1
                        faces.append(([X((ax, ytop(az), az)), X((bx, ytop(bz), bz)), X((bx, y0_, bz)), X((ax, y0_, az))],
                                      XN(((mx_ - cx_) / nl, 0, (mz_ - cz_) / nl)), color, None, 1, shell, group))

            # крышка вращается вокруг оси петель (вдоль X, у заднего верхнего края)
            a = math.radians(st["lid"])
            ca, sa = math.cos(a), math.sin(a)
            pz, py_ = Zb + 5, Hb

            def lid_xf(v, normal=False):
                x_, y_, z_ = v
                if normal:
                    return (x_, y_ * ca + z_ * sa, -y_ * sa + z_ * ca)
                dy, dz = y_ - py_, z_ - pz
                return (x_, py_ + dy * ca + dz * sa, pz - dy * sa + dz * ca)

            ports = self.s["ports"]
            side_of = {}
            for g in self.s["groups"]:
                gid = g["id"].lower()
                side_of[g["id"]] = ("left" if "left" in gid else "right" if "right" in gid else
                                    "back" if ("rear" in gid or "back" in gid) else "front" if "front" in gid else None)
            self.port3d = []

            def side_tex(owner, side, w_, h_, span=1.0):  # span — доля ширины стороны, которую занимает грань (выступ сзади)
                sel_ = [pt for pt in ports.values() if pt["owner"] == owner and pt["kind"] != "led"
                        and (owner != "laptop" or side_of.get(pt["g"]) == side)]

                p3 = top.get("ports3d", {}) if owner == "laptop" else {}
                v3 = top.get("vents3d", {}) if owner == "laptop" else {}
                vents = [v3.get(side, g_["vents"]) for g_ in self.s["groups"] if g_.get("vents") and g_.get("owner") == owner
                         and side_of.get(g_["id"]) == side] if owner == "laptop" else []

                o_ = (1 - span) / 2
                vents = [((a_ - o_) / span, (b_ - o_) / span) for a_, b_ in vents]

                def X3(pt):  # место разъёма на боку в 3D (по фото корпуса), иначе — как в схеме
                    return (p3.get(pt["id"], pt["x"]) - o_) / span

                def draw(qq, w2, h2):
                    for a_, b_ in vents:  # решётка как у настоящего L14: ~10 вертикальных прорезей, как в виде сбоку
                        n_ = max(4, round((b_ - a_) * 20))
                        step = w2 * (b_ - a_) / n_
                        qq.setPen(QPen(QColor(0, 0, 0, 160), 1)); qq.setBrush(QColor(6, 6, 7))
                        for k in range(n_):
                            qq.drawRoundedRect(QRectF(w2 * a_ + k * step + step * 0.28, h2 * 0.3, step * 0.44, h2 * 0.42), 2.5, 2.5)
                    for pt in sel_:
                        self.connector(qq, pt["kind"], QPointF(w2 * X3(pt), h2 / 2 + 1), pt["busy"],
                                       0.78 if owner == "laptop" else 0.85, pt["id"])
                sig = (owner, side, THEME["name"], tuple(map(tuple, vents)), tuple((pt["id"], pt["busy"], X3(pt), pt["kind"]) for pt in sel_))
                return (w_, h_, draw, sig, [(QPointF(w_ * X3(pt), h_ / 2 + 1), pt["id"]) for pt in sel_])

            def deck(qq, w_, h_):
                self.draw_deck(qq, 0, 0, w_, h_, w_ / 420, top, body=False)

            def screen(qq, w_, h_):
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(8, 8, 9)); qq.drawRect(QRectF(0, 0, w_, h_))
                sr = QRectF(w_ * 0.035, h_ * 0.05, w_ * 0.93, h_ * 0.86)
                g_ = QLinearGradient(sr.topLeft(), sr.bottomRight())
                g_.setColorAt(0, QColor(18, 22, 34)); g_.setColorAt(1, QColor(6, 7, 10))
                qq.setBrush(QBrush(g_)); qq.drawRect(sr)
                wp = self.wallpaper(int(sr.width()), int(sr.height()), MIRROR if (cfg_get("mirror", False)
                                    and os.path.exists(MIRROR) and time.time() - os.path.getmtime(MIRROR) < 60) else None)
                if wp is not None:  # обои рабочего стола, под ними — полупрозрачная панель с DockWatch
                    qq.drawImage(sr.topLeft(), wp)
                    qq.setBrush(QColor(0, 0, 0, 150)); qq.drawRoundedRect(QRectF(sr.left() + 10, sr.top() + 8, sr.width() * 0.62, 200), 10, 10)
                qq.setPen(QColor(236, 236, 240)); qq.setFont(font(26, bold=True))
                qq.drawText(QRectF(sr.left() + 20, sr.top() + 14, sr.width() - 40, 36), Qt.AlignLeft, "DockWatch")
                qq.setFont(font(15)); qq.setPen(QColor(150, 150, 160))
                qq.drawText(QRectF(sr.left() + 20, sr.top() + 52, sr.width() - 40, 22), Qt.AlignLeft,
                            f"{dock_word(self.s)} · {tr('busy', n=self.s['busy'], m=self.s['total'])}")
                yy_ = sr.top() + 92
                for pt in ports.values():
                    for it in pt["items"][:1]:
                        if yy_ > sr.bottom() - 30:
                            break
                        qq.setPen(accent(pt["kind"])); qq.drawText(QPointF(sr.left() + 20, yy_), "● " + pt["label"])
                        qq.setPen(QColor(236, 236, 240)); qq.drawText(QPointF(sr.left() + 150, yy_),
                                                    QFontMetricsF(font(15)).elidedText(it, Qt.ElideRight, sr.width() - 180))
                        yy_ += 26
                qq.setFont(font(40, bold=True)); qq.setPen(QColor(255, 255, 255, 30))
                qq.drawText(sr.adjusted(0, 0, -20, -10), Qt.AlignRight | Qt.AlignBottom, time.strftime("%H:%M"))
                hl = QLinearGradient(sr.topLeft(), QPointF(sr.center().x(), sr.bottom()))  # блик на стекле
                hl.setColorAt(0, QColor(255, 255, 255, 22)); hl.setColorAt(0.5, QColor(255, 255, 255, 0))
                qq.setBrush(QBrush(hl)); qq.setPen(Qt.NoPen); qq.drawRect(sr)
                qq.setBrush(QColor(30, 30, 32)); qq.drawEllipse(QPointF(w_ / 2, h_ * 0.025), 3, 3)  # камера

            lid_spec = top.get("lid") or {}

            def lid_logo(qq, w_, h_):  # текстура верха крышки лежит «вверх ногами» относительно взгляда сзади — разворачиваем,
                qq.save(); qq.translate(w_, h_); qq.rotate(180)  # чтобы координаты профиля были как на фото крышки сзади
                self.draw_lid(qq, w_, h_, lap, lid_spec); qq.restore()

            body_c = QColor(BODY).lighter(165) if BGC.lightness() < 100 else QColor(BODY)  # тёмный корпус на тёмном фоне — чуть светлее
            if top.get("color"):  # цвет корпуса модели из профиля (серебристый алюминий, белый, синий…)
                body_c = QColor(top["color"])
            now_ = time.monotonic()
            mk_ = self.s.get("media") or {}
            deck_sig = ("deck", THEME["name"], lap.get("id"), mk_.get("kbd"), frozenset(self.kb_down),
                        frozenset(k for k, t in self.kb_up.items() if now_ - t < 0.18))
            scr_sig = ("scr", wallpaper_path(), os.path.getmtime(MIRROR) if os.path.exists(MIRROR) else 0, time.strftime("%H:%M"), self.s["busy"], self.s["total"], self.s["docked"],
                       tuple(pt["items"][0] for pt in ports.values() if pt["items"]))
            def bottom_tex(qq, w_, h_):  # дно: резиновые ножки, решётка забора воздуха под вентилятором, наклейка
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(14, 14, 15))
                for fx_, fy2 in ((0.06, 0.08), (0.94, 0.08), (0.06, 0.92), (0.94, 0.92)):
                    qq.drawRoundedRect(QRectF(w_ * fx_ - 22, h_ * fy2 - 8, 44, 16), 8, 8)
                cx_, cy2, r_ = w_ * 0.83, h_ * 0.67, w_ * 0.11
                qq.setBrush(QColor(6, 6, 7))
                for k in range(-5, 6):  # прорези над вентилятором
                    hl = math.sqrt(max(0.0, 1 - (k / 5.5) ** 2)) * r_
                    qq.drawRoundedRect(QRectF(cx_ - hl, cy2 + k * r_ / 5.5 - 3, 2 * hl, 6), 3, 3)
                qq.setBrush(QColor(200, 200, 205, 40)); qq.drawRoundedRect(QRectF(w_ * 0.3, h_ * 0.62, w_ * 0.22, h_ * 0.16), 6, 6)
            if pc:
                self.pc_tower(box, faces, ports, side_of, Wm, Dm)
            else:
                bev = 3.0 if not bspec else 2.0  # скос к дну
                Hs = (Hb + Hf) / 2  # высота боковой текстуры (порты) — средняя по клину
                rbody(-Wm / 2 + bev, Wm / 2 - bev, 0, bev, -Dm / 2 + bev, Dm / 2 - bev, max(0.0, Rc - bev), body_c.darker(130),
                      {"bottom": (Wm * 3, Dm * 3, bottom_tex, ("bottom", THEME["name"]), [])}, shell=True)  # скос и дно
                if rear:  # выступ сзади: блок уже корпуса, порты задней стороны — на нём
                    rw, rh = Wm * float(rear.get("w", 0.8)), float(rear.get("h", Hb - 2))
                    rbody(-rw / 2, rw / 2, bev, rh, -Dm / 2, Zb + Rc + 2, min(Rc, 4.0), body_c.darker(108),
                          {"back": side_tex("laptop", "back", rw * 3, rh * 3, span=rw / Wm)}, shell=True, group="rear")
                rbody(-Wm / 2, Wm / 2, bev, Hb, Zb, Dm / 2, Rc, body_c, {
                    "top": (840, 840 * Dm / Wm, deck, deck_sig, []),
                    "left": side_tex("laptop", "left", Dm * 3, Hs * 3), "right": side_tex("laptop", "right", Dm * 3, Hs * 3),
                    "back": None if rear else side_tex("laptop", "back", Wm * 3, Hb * 3),
                    "front": side_tex("laptop", "front", Wm * 3, Hf * 3)}, shell=True, y1f=Hf)
                rbody(-Wm / 2, Wm / 2, Hb, Hb + Ht, Zb, Dm / 2, Rc, body_c, {
                    "bottom": (900, 900 * Dm / Wm, screen, scr_sig, []),
                    "top": (900, 900 * Dm / Wm, lid_logo, ("logo", THEME["name"], lap.get("brand"), json.dumps(lid_spec, sort_keys=True)), [])},
                      xf=lid_xf, shell=True, group="lid")
            tilt_a = 0.0  # в доке ноутбук лежит с наклоном: зад поднят толстой частью дока, перёд — на тонкой плите

            def tl(v, normal=False):
                if not tilt_a:
                    return v
                x_, y_, z_ = v
                ca_, sa_ = math.cos(tilt_a), math.sin(tilt_a)
                if normal:
                    return (x_, y_ * ca_ - z_ * sa_, y_ * sa_ + z_ * ca_)
                dz = z_ - (-Dm / 2)
                return (x_, y_ * ca_ - dz * sa_, -Dm / 2 + dz * ca_ + y_ * sa_)
            if dock:  # док как на фото ThinkPad Ultra Dock 40AJ: толстая задняя часть, тонкая плита спереди, башня слева сзади
                dc = QColor(48, 48, 54)
                # размеры — по 3D-скану настоящего 40AJ (мм): плита 310×130, высота 17 сзади → 8 спереди;
                # башня 72×122, верх 57 → 43 мм над столом, начинается на 15 мм позади плиты
                xp0 = -Wm / 2 + 1; xp1 = xp0 + max(310.0, Wm - 2)  # плита — на всю ширину ноутбука
                zpb = -Dm / 2 - 10; zpf = zpb + 130
                hpb, hpf = 17.0, 8.0
                hb = hpb - (hpb - hpf) * 10 / 130                 # подъём задней кромки ноутбука
                tilt_a = math.atan2(hb, Dm)                       # перёд ноутбука лежит на столе
                tw = 72.0
                xt0, xt1 = xp0 - tw - 2, xp0 - 2   # зазор, чтобы башня и ноутбук не пересекались
                zb = zpb - 15; zt = zb + 122
                z1, z2 = zb + 122 * 0.56, zb + 122 * 0.86          # блок питания | слайдер | передняя ступенька

                def th_(z_):  # высота верха башни над столом — одинаковая по всей башне (вместе со слайдером)
                    return 50.0
                ht = -hb + th_((zb + z1) / 2)
                docked = self.s.get("docked")

                def dock_logo(qq, w_, h_):
                    qq.save(); qq.translate(w_ * 0.86, h_ * 0.72); qq.rotate(-37)
                    qq.setFont(font(30, True, True)); qq.setPen(QColor(200, 160, 60, 220))
                    qq.drawText(QRectF(-150, -26, 300, 52), Qt.AlignCenter, "ThinkPad"); qq.restore()

                def glow_icon(qq, c_, col, on):
                    if on:
                        g2 = QRadialGradient(c_, 24); cc_ = QColor(col); cc_.setAlpha(170); g2.setColorAt(0, cc_); cc_.setAlpha(0)
                        g2.setColorAt(1, cc_); qq.setPen(Qt.NoPen); qq.setBrush(QBrush(g2)); qq.drawEllipse(c_, 24, 24)
                    return QPen(col if on else QColor(60, 60, 64), 2.2)

                def power_top(qq, w_, h_):  # по фото: кнопка питания по центру, у внешнего края — замок (оранж.) и «в доке» (белый)
                    c_ = QPointF(w_ * 0.52, h_ * 0.62)
                    qq.setPen(QPen(QColor(70, 70, 76), 3)); qq.setBrush(QColor(14, 14, 16)); qq.drawEllipse(c_, w_ * 0.15, w_ * 0.15)
                    qq.setPen(QPen(QColor(40, 40, 44), 2)); qq.drawEllipse(c_, w_ * 0.12, w_ * 0.12)
                    qq.setPen(Qt.NoPen); qq.setBrush(QColor(200, 200, 205)); qq.drawEllipse(c_, 5, 5)
                    lc = QPointF(w_ * 0.10, h_ * 0.40)                                   # замок
                    qq.setPen(glow_icon(qq, lc, QColor(255, 120, 30), docked)); qq.setBrush(Qt.NoBrush)
                    qq.drawRect(QRectF(lc.x() - 7, lc.y() - 2, 14, 11)); qq.drawArc(QRectF(lc.x() - 5, lc.y() - 10, 10, 14), 0, 180 * 16)
                    dc_ = QPointF(w_ * 0.09, h_ * 0.90)                                  # «ноутбук в доке»
                    qq.setPen(glow_icon(qq, dc_, QColor(235, 238, 255), docked)); qq.setBrush(Qt.NoBrush)
                    qq.drawRect(QRectF(dc_.x() - 8, dc_.y() - 7, 16, 12)); qq.drawLine(QPointF(dc_.x() - 10, dc_.y() + 7), QPointF(dc_.x() + 10, dc_.y() + 7))

                def slider_top(qq, w_, h_):  # слайдер извлечения: плоская пластина с полукруглой выемкой под палец
                    qq.setPen(QPen(QColor(25, 25, 28), 2)); qq.setBrush(QColor(44, 44, 50)); qq.drawRect(QRectF(0, 0, w_, h_))
                    g4 = QRadialGradient(QPointF(w_ * 0.66, h_ * 0.55), h_ * 0.55)
                    g4.setColorAt(0, QColor(30, 30, 34)); g4.setColorAt(1, QColor(46, 46, 52))
                    qq.setPen(Qt.NoPen); qq.setBrush(QBrush(g4))
                    path_ = QPainterPath(); path_.moveTo(w_ * 0.95, h_ * 0.12)
                    path_.lineTo(w_ * 0.66, h_ * 0.12); path_.arcTo(QRectF(w_ * 0.40, h_ * 0.12, w_ * 0.52, h_ * 0.80), 90, 180)
                    path_.lineTo(w_ * 0.95, h_ * 0.92); path_.closeSubpath(); qq.drawPath(path_)

                def channel_top(qq, w_, h_):  # стрелка «◀▮» у внешнего края канала
                    qq.setPen(Qt.NoPen); qq.setBrush(QColor(90, 90, 96))
                    cy_ = h_ * 0.45
                    qq.drawPolygon(QPolygonF([QPointF(w_ * 0.06, cy_), QPointF(w_ * 0.12, cy_ - 8), QPointF(w_ * 0.12, cy_ + 8)]))
                    qq.drawRect(QRectF(w_ * 0.135, cy_ - 8, 4, 16))

                def lock_side(qq, w_, h_):  # замок с ключом на внешней стороне башни
                    c_ = QPointF(w_ * 0.45, h_ * 0.58)
                    qq.setPen(QPen(QColor(80, 80, 86), 4)); qq.setBrush(QColor(12, 12, 14)); qq.drawEllipse(c_, h_ * 0.22, h_ * 0.22)
                    qq.setPen(QPen(QColor(170, 170, 176), 5)); qq.drawLine(QPointF(c_.x(), c_.y() - h_ * 0.12), QPointF(c_.x(), c_.y() + h_ * 0.12))

                # плита-клин (по фото дока): сзади высокая, к середине ноутбука сходит на нет; ноутбук лежит на её скате
                def plate_top(qq, w_, h_):
                    qq.setPen(QPen(QColor(0, 0, 0, 170), 3)); qq.setBrush(QColor(0, 0, 0, 80))
                    qq.drawRoundedRect(QRectF(w_ * 0.18, h_ * 0.18, w_ * 0.62, h_ * 0.30), h_ * 0.12, h_ * 0.12)   # желоб
                    qq.drawEllipse(QRectF(w_ * 0.70, h_ * 0.22, w_ * 0.07, h_ * 0.20))
                    qq.setBrush(QColor(20, 20, 22)); qq.setPen(QPen(QColor(70, 70, 76), 2))
                    for px_, py_ in ((0.45, 0.62), (0.80, 0.66), (0.83, 0.55)):                              # штыри разъёма
                        qq.drawRect(QRectF(w_ * px_, h_ * py_, w_ * 0.025, h_ * 0.08))
                    qq.save(); qq.translate(w_ * 0.88, h_ * 0.82); qq.rotate(-30)
                    qq.setFont(font(28, True, True)); qq.setPen(QColor(215, 215, 220, 220))
                    qq.drawText(QRectF(-140, -24, 280, 48), Qt.AlignCenter, "ThinkPad"); qq.restore()
                yb = -hb
                ytb, ytf = -hb + hpb, -hb + hpf
                pl = []
                sl = math.atan2(hpb - hpf, zpf - zpb)
                pl.append(([(xp0, ytb, zpb), (xp1, ytb, zpb), (xp1, ytf, zpf), (xp0, ytf, zpf)], (0, math.cos(sl), math.sin(sl)),
                           ((xp1 - xp0) * 3, (zpf - zpb) * 3, plate_top, ("ptop3", THEME["name"]), [])))                       # скат
                self.__dict__["dock_back"] = (xp0, xp1, (ytb + yb) / 2, zpb)
                pl.append(([(xp1, ytb, zpb), (xp0, ytb, zpb), (xp0, yb, zpb), (xp1, yb, zpb)], (0, 0, -1),
                           side_tex("dock", None, (xp1 - xp0) * 3, hpb * 3)))                                                  # зад с портами
                pl.append(([(xp0, ytf, zpf), (xp1, ytf, zpf), (xp1, yb, zpf), (xp0, yb, zpf)], (0, 0, 1), None))               # перёд
                pl.append(([(xp1, ytb, zpb), (xp1, yb, zpb), (xp1, yb, zpf), (xp1, ytf, zpf)], (1, 0, 0), None))               # правый бок
                pl.append(([(xp0, ytf, zpf), (xp0, yb, zpf), (xp0, yb, zpb), (xp0, ytb, zpb)], (-1, 0, 0), None))              # левый бок
                pl.append(([(xp0, yb, zpf), (xp1, yb, zpf), (xp1, yb, zpb), (xp0, yb, zpb)], (0, -1, 0), None))                # низ
                for pts_, n_, tex_ in pl:
                    faces.append((pts_, n_, dc, tex_, 1, False, "dock"))
                box(xt0, xt1, -hb, ht, zb, z1, dc, {"top": (tw * 4, (z1 - zb) * 4, power_top, ("ptop2", docked), []),
                                                   "left": ((z1 - zb) * 4, (ht + hb) * 4, lock_side, ("lock",), [])}, group="tower")
                hc = -hb + th_((z1 + z2) / 2)
                box(xt0, xt1, -hb, hc - 0.8, z1, z2, dc.darker(125),
                    {"top": (tw * 4, (z2 - z1) * 4, channel_top, ("chan",), [])}, group="tower2")              # канал слайдера
                box(xt0 + 7, xt1 - 3, hc - 0.8, hc, z1 + 2, z2 - 2, QColor(44, 44, 50),
                    {"top": ((tw - 10) * 4, (z2 - z1 - 4) * 4, slider_top, ("slider",), [])}, group="slider")  # слайдер
                box(xt0, xt1, -hb, -hb + th_(z2), z2, zt, dc, group="tower3")                                 # передняя ступенька
            if not dock:
                self.__dict__["dock_back"] = None
            n_core = len(faces)  # периферию в расчёт масштаба не берём
            labels = []          # (мировая точка, текст, цвет)
            sysd = self.s.get("sys") or {}
            sens = self.s.get("sensors") or {"temps": {}, "fans": []}
            rpm = max(sens.get("fans") or [0])
            tcpu = sens["temps"].get("CPU") or max(sens["temps"].values(), default=0)

            def W_(u):
                return -Wm / 2 + u * Wm

            def Z_(v):
                return -Dm / 2 + v * Dm

            def heat(t):
                return QColor(80, 160, 255) if t < 50 else QColor(255, 170, 60) if t < 70 else QColor(255, 70, 50)
            XR = {**XRAY_L14, **(top.get("xray") or {})}
            fans_c = [(W_(f_[0]), Z_(f_[1]), Wm * f_[2]) for f_ in XR["fans"]]
            if self.xray:
                # внутренности — одна плоская «рентген-карта» внутри корпуса (без мерцания пересекающихся коробок);
                # раскладка с фото L14 Gen 1 снизу (отражено): плата сзади, батарея спереди слева, SSD спереди справа
                pw_ = self.s.get("power") or {}
                pct = int(pw_["pct"]) if str(pw_.get("pct", "")).isdigit() else 0
                bc = QColor(80, 210, 110) if pct > 40 else QColor(240, 190, 60) if pct > 15 else QColor(240, 70, 60)
                cc = heat(tcpu)
                mfr = sysd["mem_used"] / sysd["mem_total"] if sysd.get("mem_total") else 0
                dfr = sysd["disk_used"] / sysd["disk_total"] if sysd.get("disk_total") else 0
                slots = list(sysd.get("mem_slots") or ([sysd["mem_total"]] if sysd.get("mem_total") else []))
                if len(slots) == 1:
                    slots.append(0)
                slots.sort(key=lambda v_: v_ == 0)  # занятые — ближе к вентилятору, как на фото

                photo = internals_photo(lap) if cfg_get("xray_photo", True) else ""
                self.has_photo = bool(internals_photo(lap))

                def xray_map(qq, w_, h_):
                    def R_(u0, v0, u1, v1):
                        return QRectF(w_ * u0, h_ * v0, w_ * (u1 - u0), h_ * (v1 - v0))
                    if photo:  # настоящее фото внутренностей (притемнённое) + живые данные поверх
                        img_ = QImage(photo)
                        if not img_.isNull():
                            qq.drawImage(QRectF(0, 0, w_, h_), img_)
                        qq.setPen(Qt.NoPen); qq.setBrush(QColor(0, 0, 0, 105)); qq.drawRect(QRectF(0, 0, w_, h_))
                        for k_, rr_ in enumerate(XR["ram"]):                                    # заполнение памяти по слотам
                            if k_ < len(slots) and slots[k_]:
                                qq.setBrush(QColor(90, 235, 140, 95))
                                qq.drawRect(R_(rr_[0], rr_[1], rr_[0] + (rr_[2] - rr_[0]) * mfr, rr_[3]))
                        sd_ = XR["ssd"]; qq.setBrush(QColor(90, 160, 255, 95))
                        qq.drawRect(R_(sd_[0], sd_[1], sd_[0] + (sd_[2] - sd_[0]) * dfr, sd_[3]))
                        bt_ = XR["battery"]; fb = QColor(bc); fb.setAlpha(80); qq.setBrush(fb)
                        qq.drawRect(R_(bt_[0], bt_[1], bt_[0] + (bt_[2] - bt_[0]) * pct / 100, bt_[3]))
                        cu_, cv_ = XR["cpu"]
                        g3 = QRadialGradient(QPointF(w_ * cu_, h_ * cv_), w_ * 0.12)
                        c3 = QColor(cc); c3.setAlpha(150); g3.setColorAt(0, c3); c3.setAlpha(0); g3.setColorAt(1, c3)
                        qq.setBrush(QBrush(g3)); qq.drawEllipse(QPointF(w_ * cu_, h_ * cv_), w_ * 0.12, w_ * 0.12)  # тепло над CPU
                        return
                    # ---- рисованная карта (если фото нет) — по раскладке "xray" из профиля этого ноутбука
                    qq.setPen(QPen(QColor(70, 150, 100, 160), 2)); qq.setBrush(QColor(25, 70, 45, 130))
                    qq.drawRoundedRect(R_(0.02, 0.02, 0.98, XR["battery"][1] + 0.01), 14, 14)                 # плата
                    bt_ = XR["battery"]
                    qq.setPen(QPen(QColor(70, 70, 76), 2)); qq.setBrush(QColor(20, 20, 23, 235))
                    qq.drawRoundedRect(R_(*bt_), 10, 10)                                                         # батарея
                    qq.setBrush(QColor(235, 235, 240, 200)); qq.setPen(Qt.NoPen)
                    lu = bt_[0] + (bt_[2] - bt_[0]) * 0.62
                    qq.drawRect(R_(lu, bt_[1] + 0.03, lu + (bt_[2] - bt_[0]) * 0.22, bt_[1] + 0.08))
                    fill = QColor(bc); fill.setAlpha(170); qq.setBrush(fill)
                    qq.drawRoundedRect(R_(bt_[0] + 0.015, bt_[3] - 0.07, bt_[0] + 0.015 + (bt_[2] - bt_[0] - 0.03) * pct / 100, bt_[3] - 0.025), 6, 6)
                    for k_, rr_ in enumerate(XR["ram"]):                                                         # память
                        u0, v0, u1, v1 = rr_
                        qq.setPen(QPen(QColor(70, 70, 76), 2)); qq.setBrush(QColor(22, 22, 26)); qq.drawRoundedRect(R_(*rr_), 6, 6)
                        if k_ < len(slots) and slots[k_] or (k_ == 0 and not slots):
                            qq.setPen(QPen(QColor(60, 160, 90), 2)); qq.setBrush(QColor(34, 120, 64))
                            qq.drawRect(R_(u0 + 0.005, v0 + 0.008, u1 - 0.005, v1 - 0.008))
                            qq.setPen(Qt.NoPen); qq.setBrush(QColor(15, 15, 17, 235))
                            horiz = (u1 - u0) * w_ >= (v1 - v0) * h_
                            for c_ in range(4):
                                if horiz:
                                    cu = u0 + 0.02 + c_ * (u1 - u0 - 0.04) / 4
                                    qq.drawRect(R_(cu, v0 + (v1 - v0) * 0.25, cu + (u1 - u0) / 8, v1 - (v1 - v0) * 0.3))
                                else:
                                    cv = v0 + 0.02 + c_ * (v1 - v0 - 0.04) / 4
                                    qq.drawRect(R_(u0 + (u1 - u0) * 0.25, cv, u1 - (u1 - u0) * 0.3, cv + (v1 - v0) / 8))
                            qq.setBrush(QColor(90, 235, 140, 110))
                            if horiz:
                                qq.drawRect(R_(u0 + 0.005, v0 + 0.008, u0 + 0.005 + (u1 - u0 - 0.01) * mfr, v1 - 0.008))
                            else:
                                qq.drawRect(R_(u0 + 0.005, v1 - 0.008 - (v1 - v0 - 0.016) * mfr, u1 - 0.005, v1 - 0.008))
                    sd_ = XR["ssd"]                                                                              # SSD
                    qq.setPen(QPen(QColor(40, 110, 60), 2)); qq.setBrush(QColor(30, 100, 55)); qq.drawRect(R_(*sd_))
                    qq.setBrush(QColor(230, 230, 235)); qq.setPen(Qt.NoPen)
                    qq.drawRect(R_(sd_[0] + (sd_[2] - sd_[0]) * 0.12, sd_[1] + (sd_[3] - sd_[1]) * 0.18,
                                   sd_[2] - (sd_[2] - sd_[0]) * 0.12, sd_[3] - (sd_[3] - sd_[1]) * 0.18))
                    qq.setBrush(QColor(90, 160, 255, 170))
                    if (sd_[2] - sd_[0]) * w_ >= (sd_[3] - sd_[1]) * h_:
                        qq.drawRect(R_(sd_[0] + (sd_[2] - sd_[0]) * 0.12, sd_[1] + (sd_[3] - sd_[1]) * 0.18,
                                       sd_[0] + (sd_[2] - sd_[0]) * (0.12 + 0.76 * dfr), sd_[3] - (sd_[3] - sd_[1]) * 0.18))
                    else:
                        qq.drawRect(R_(sd_[0] + (sd_[2] - sd_[0]) * 0.12, sd_[3] - (sd_[3] - sd_[1]) * (0.18 + 0.64 * dfr),
                                       sd_[2] - (sd_[2] - sd_[0]) * 0.12, sd_[3] - (sd_[3] - sd_[1]) * 0.18))
                    if XR.get("wifi"):
                        qq.setPen(QPen(QColor(80, 80, 90), 2)); qq.setBrush(QColor(210, 210, 215)); qq.drawRect(R_(*XR["wifi"]))
                    cu_, cv_ = XR["cpu"]
                    cpt = QPointF(w_ * cu_, h_ * cv_)
                    for fu, fv, fr in XR["fans"]:                                                                # кулеры и трубки
                        fc = QPointF(w_ * fu, h_ * fv); frp = w_ * fr * 1.25
                        outx = 1 if fu > 0.5 else -1
                        hous = QPainterPath(); hous.addEllipse(fc, frp, frp)
                        edge = w_ * (0.985 if outx > 0 else 0.015)
                        hous.addRect(QRectF(min(fc.x(), edge), fc.y() - frp, abs(edge - fc.x()), frp * 2))
                        qq.setPen(QPen(QColor(50, 50, 55), 2)); qq.setBrush(QColor(14, 14, 16, 245)); qq.drawPath(hous.simplified())
                        rx = edge - (w_ * 0.03 if outx > 0 else 0)                                                  # радиатор у решётки
                        rad = QRectF(rx, fc.y() - frp, w_ * 0.03, frp * 2)
                        qq.setBrush(QColor(30, 30, 33)); qq.setPen(QPen(QColor(60, 60, 65), 1)); qq.drawRect(rad)
                        for k_ in range(16):
                            yy_ = rad.top() + (k_ + 0.5) * rad.height() / 16
                            qq.setPen(QPen(QColor(80, 80, 88), 1)); qq.drawLine(QPointF(rad.left(), yy_), QPointF(rad.right(), yy_))
                        pipe = QPainterPath(QPointF(rx + w_ * 0.015, fc.y() - frp * 0.8))
                        pipe.cubicTo(QPointF(fc.x(), fc.y() - frp * 1.15), QPointF((fc.x() + cpt.x()) / 2, cpt.y() - h_ * 0.06), cpt)
                        qq.setBrush(Qt.NoBrush)
                        qq.setPen(QPen(QColor(10, 10, 12), h_ * 0.045, Qt.SolidLine, Qt.FlatCap)); qq.drawPath(pipe)
                        qq.setPen(QPen(QColor(150, 95, 50), h_ * 0.03, Qt.SolidLine, Qt.FlatCap)); qq.drawPath(pipe)
                    plate = QRectF(cpt.x() - w_ * 0.07, cpt.y() - h_ * 0.06, w_ * 0.14, h_ * 0.12)                 # пластина CPU
                    qq.setPen(QPen(QColor(110, 110, 118), 2)); qq.setBrush(QColor(50, 50, 56)); qq.drawRoundedRect(plate, 6, 6)
                    g3 = QRadialGradient(cpt, w_ * 0.08)
                    c3 = QColor(cc); c3.setAlpha(200); g3.setColorAt(0, c3); c3.setAlpha(0); g3.setColorAt(1, c3)
                    qq.setPen(Qt.NoPen); qq.setBrush(QBrush(g3)); qq.drawEllipse(cpt, w_ * 0.08, w_ * 0.08)
                    qq.setBrush(QColor(150, 150, 156))
                    for sx, sy in ((plate.left(), plate.top()), (plate.right(), plate.top()), (plate.left(), plate.bottom()), (plate.right(), plate.bottom())):
                        qq.drawEllipse(QPointF(sx, sy), h_ * 0.012, h_ * 0.012)

                def xray_map_below(qq, w_, h_):  # та же карта, если смотреть снизу
                    qq.translate(0, h_); qq.scale(1, -1); xray_map(qq, w_, h_)
                xsig = ("xray", lap.get("id"), photo, pct, round(mfr, 2), round(dfr, 2), tuple(slots), round(tcpu), bc.name())
                yp = 5.0
                TW, TH = 900, 900 * Dm / Wm
                faces.append(([(W_(0), yp, Z_(0)), (W_(1), yp, Z_(0)), (W_(1), yp, Z_(1)), (W_(0), yp, Z_(1))], (0, 1, 0), QColor(0, 0, 0, 0),
                              (TW, TH, xray_map, xsig, []), 0, False, "laptop"))
                faces.append(([(W_(0), yp, Z_(1)), (W_(1), yp, Z_(1)), (W_(1), yp, Z_(0)), (W_(0), yp, Z_(0))], (0, -1, 0), QColor(0, 0, 0, 0),
                              (TW, TH, xray_map_below, xsig + ("below",), []), 0, False, "laptop"))
                labels.append(((W_(XR["cpu"][0]), yp, Z_(XR["cpu"][1])), f"{tr('x_cpu')} {tcpu:.0f}°C · {sysd.get('cpu', 0)}%", cc))
                if sysd.get("mem_total"):
                    r0_ = XR["ram"][0]
                    labels.append(((W_((r0_[0] + r0_[2]) / 2), yp, Z_((r0_[1] + r0_[3]) / 2)), f"{tr('x_ram')} {sysd['mem_used'] / 2**30:.1f} / {sysd['mem_total'] / 2**30:.1f} ГБ",
                                   QColor(120, 230, 150)))
                if sysd.get("disk_total"):
                    labels.append(((W_((XR["ssd"][0] + XR["ssd"][2]) / 2), yp, Z_((XR["ssd"][1] + XR["ssd"][3]) / 2)), f"{tr('x_ssd')} {sysd['disk_used'] / 2**30:.0f} / {sysd['disk_total'] / 2**30:.0f} ГБ",
                                   QColor(130, 180, 255)))
                labels.append(((W_((XR["battery"][0] + XR["battery"][2]) / 2), yp, Z_((XR["battery"][1] + XR["battery"][3]) / 2)), f"{tr('x_bat')} {pct}%" + (" ⚡" if pw_.get("ac") else ""), bc))
                fl_ = (self.s.get("sensors") or {}).get("fans") or []
                for i_, fc_ in enumerate(fans_c):
                    rp_ = fl_[i_] if i_ < len(fl_) else rpm
                    labels.append(((fc_[0], yp + 2, fc_[1]), f"{tr('x_fan')} {rp_} {tr('rpm')}", QColor(200, 200, 210)))
                self.fan_a = (self.fan_a + (rpm / 600.0) * 360 * dt) % 360  # видимая скорость, без стробоскопа

            def extra_draw(pj):
                """Вентилятор в рентгене: диск с лопастями, крутится со скоростью кулера."""
                if not self.xray:
                    return []
                pj0 = pj

                def pj(v):  # noqa: F811 — вентилятор наклоняется вместе с ноутбуком
                    return pj0(tl(v))

                def paint_fan(qq, fx, fz, fr_):  # крыльчатка «улитки»: много изогнутых лопастей и ступица с наклейкой
                    ring = [pj((fx + fr_ * math.cos(a_), 6, fz + fr_ * math.sin(a_)))[0] for a_ in [i * math.pi / 16 for i in range(32)]]
                    qq.setPen(QPen(QColor(90, 90, 98, 220), 1.2)); qq.setBrush(QColor(12, 12, 14, 150)); qq.drawPolygon(QPolygonF(ring))
                    qq.setPen(QPen(QColor(170, 170, 180, 220), 1.6))
                    for i in range(27):
                        a_ = math.radians(self.fan_a + i * 360 / 27)
                        p0_ = pj((fx + fr_ * 0.42 * math.cos(a_), 6, fz + fr_ * 0.42 * math.sin(a_)))[0]
                        mid = pj((fx + fr_ * 0.72 * math.cos(a_ + 0.22), 6, fz + fr_ * 0.72 * math.sin(a_ + 0.22)))[0]
                        tip = pj((fx + fr_ * 0.95 * math.cos(a_ + 0.42), 6, fz + fr_ * 0.95 * math.sin(a_ + 0.42)))[0]
                        path_ = QPainterPath(p0_); path_.quadTo(mid, tip); qq.drawPath(path_)
                    hub = [pj((fx + fr_ * 0.4 * math.cos(a_), 6.5, fz + fr_ * 0.4 * math.sin(a_)))[0] for a_ in [i * math.pi / 10 for i in range(20)]]
                    qq.setPen(QPen(QColor(60, 60, 66), 1)); qq.setBrush(QColor(28, 28, 32)); qq.drawPolygon(QPolygonF(hub))
                    lab = [pj((fx + fr_ * 0.22 * math.cos(a_), 6.6, fz + fr_ * 0.22 * math.sin(a_)))[0] for a_ in [i * math.pi / 8 for i in range(16)]]
                    qq.setPen(Qt.NoPen); qq.setBrush(QColor(55, 55, 62)); qq.drawPolygon(QPolygonF(lab))
                return [("laptop", 0.5, pj((fx, 6, fz))[1], (lambda qq, a=fx, b=fz, c=fr_: paint_fan(qq, a, b, c)), None, 1, None, False)
                        for fx, fz, fr_ in fans_c]
            def prism_z(outline, z0_, z1_, col, grp, cap0=True, cap1=True):
                """Призма: контур в плоскости XY (против часовой), вытянут вдоль Z от z0_ до z1_ (z0_ < z1_)."""
                n_ = len(outline)
                for i in range(n_):
                    (ax, ay), (bx, by) = outline[i], outline[(i + 1) % n_]
                    nx_, ny_ = by - ay, ax - bx
                    ln_ = math.hypot(nx_, ny_) or 1
                    faces.append(([(ax, ay, z1_), (bx, by, z1_), (bx, by, z0_), (ax, ay, z0_)], (nx_ / ln_, ny_ / ln_, 0), col, None, 1, False, grp))
                if cap1:
                    faces.append(([(x_, y_, z1_) for x_, y_ in outline], (0, 0, 1), col, None, 1, False, grp))
                if cap0:
                    faces.append(([(x_, y_, z0_) for x_, y_ in reversed(outline)], (0, 0, -1), col, None, 1, False, grp))

            def rrect(cx_, cy_, w_, h_, r_, n_=4):
                """Скруглённый прямоугольник (против часовой) — контур для prism_z."""
                pts_ = []
                for qx, qy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
                    ox, oy = cx_ + qx * (w_ / 2 - r_), cy_ + qy * (h_ / 2 - r_)
                    for k in range(n_ + 1):
                        a_ = math.radians(a0 + 90 * k / n_)
                        pts_.append((ox + r_ * math.cos(a_), oy + r_ * math.sin(a_)))
                return pts_

            def oval(cx_, cy_, rx, ry, n_=16):
                return [(cx_ + rx * math.cos(2 * math.pi * i / n_), cy_ + ry * math.sin(2 * math.pi * i / n_)) for i in range(n_)]


            def headset_model(nm, hx, hz):
                """Наушники стоят как надетые: чашки (скруглённый прямоугольник) амбушюрами друг к другу, дуга сверху."""
                cfg_ = {"periph_color": cfg_get("periph_color") or {}}
                body, dome, cush, band, accent = "#2c2c31", "#3a3a40", "#1f1f22", "#26262a", None
                for rx_, ways in HEADSETS:
                    if re.search(rx_, nm.lower()):
                        want = (cfg_.get("periph_color") or {}).get(nm, "")
                        body, dome, cush, band, accent = ways.get(want) or next(iter(ways.values()))
                        break
                def C(hex_):  # alpha 254 — гладкая поверхность без тёмных рёбер между гранями
                    c_ = QColor(hex_); c_.setAlpha(254); return c_
                # пропорции по референсу Nothing Headphone (1)/(a): скруглённо-квадратная чашка, толстая овальная амбушюра,
                # большая «таблетка» снаружи, ножка-шарнир сверху, широкое оголовье с мягкими «рукавами» по бокам
                cw, ch_, base = 58.0, 70.0, 3.0          # чашка: ширина × высота, над столом
                gap, shell, cus = 112.0, 20.0, 15.0      # между амбушюрами, толщина корпуса и амбушюры
                cyc = base + ch_ / 2
                dark = C("#1d1d20")
                for side in (-1, 1):
                    zin = hz + side * gap / 2            # внутренняя плоскость амбушюры
                    zc0, zc1 = sorted((zin, zin + side * cus))
                    prism_z(rrect(hx, cyc, cw - 10, ch_ - 6, (cw - 10) / 2 - 0.5), zc0, zc1, C(cush), f"hsc{side}")  # овальная амбушюра
                    zs0, zs1 = sorted((zin + side * cus, zin + side * (cus + shell)))
                    prism_z(rrect(hx, cyc, cw, ch_, cw * 0.3), zs0, zs1, C(body), f"hss{side}")                    # корпус чашки
                    zo = zin + side * (cus + shell)
                    zd0, zd1 = sorted((zo, zo + side * 2.5))
                    prism_z(rrect(hx, cyc + 2, cw * 0.62, ch_ * 0.74, cw * 0.31 - 0.5), zd0, zd1, C(dome), f"hsd{side}")  # «таблетка»
                    if accent and side == 1:                                                                         # красная метка
                        za0, za1 = sorted((zo + side * 2.5, zo + side * 3.2))
                        prism_z(rrect(hx - cw * 0.12, cyc + ch_ * 0.08, 5, 5, 0.8, 1), za0, za1, C(accent), "hsacc")
                    zm = zin + side * (cus + shell / 2)
                    box(hx - 1.6, hx + 1.6, base + ch_ - 1, base + ch_ + 12, zm - 1.6, zm + 1.6, dark, group=f"hsa{side}")  # ножка-шарнир
                # оголовье: широкая плоская дуга, у концов толще («рукава»), посередине тоньше
                R_, yc_, bw = gap / 2 + cus + shell / 2, base + ch_ + 12, 24.0
                N_ = 14
                for i in range(N_):
                    a0, a1 = math.pi * i / N_, math.pi * (i + 1) / N_
                    am = (a0 + a1) / 2
                    sleeve = am < math.radians(58) or am > math.radians(122)
                    th = 8.0 if sleeve else 4.5
                    col_ = C(band) if sleeve else C(band).darker(112)

                    def pt(a_, r_, x_):
                        return (x_, yc_ + r_ * math.sin(a_), hz + r_ * math.cos(a_))
                    nrm = (0, math.sin(am), math.cos(am))
                    ro, ri = R_ + th / 2, R_ - th / 2
                    xl_, xr_ = hx - bw / 2, hx + bw / 2
                    faces.append(([pt(a0, ro, xl_), pt(a0, ro, xr_), pt(a1, ro, xr_), pt(a1, ro, xl_)], nrm, col_, None, 1, False, "hsband"))
                    faces.append(([pt(a1, ri, xl_), pt(a1, ri, xr_), pt(a0, ri, xr_), pt(a0, ri, xl_)], tuple(-v for v in nrm), col_.darker(115), None, 1, False, "hsband"))
                    faces.append(([pt(a0, ri, xr_), pt(a1, ri, xr_), pt(a1, ro, xr_), pt(a0, ro, xr_)], (1, 0, 0), col_.darker(106), None, 1, False, "hsband"))
                    faces.append(([pt(a0, ro, xl_), pt(a1, ro, xl_), pt(a1, ri, xl_), pt(a0, ri, xl_)], (-1, 0, 0), col_.darker(106), None, 1, False, "hsband"))

            def ext_keyboard(qq, w_, h_, rgb):
                """Полноразмерная ANSI 104 (по фото HATOR Starfall): чёрные «парящие» клавиши на тёмной металлической
                пластине, подсветка по рядам (светятся надписи и низ клавиш), логотип над цифровым блоком."""
                U = w_ / 23.2
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(40, 41, 45)); qq.drawRect(QRectF(U * 0.2, U * 0.2, w_ - U * 0.4, h_ - U * 0.4))  # пластина
                ROWC = ["#ff3b47", "#4fb3ff", "#38d6c4", "#b36bff", "#ff4fa3", "#ffa53b"] if rgb else ["#d8d8de"] * 6
                rows = [
                    [("Esc", 1), (None, 1)] + [(f"F{i}", 1) for i in range(1, 5)] + [(None, .5)] + [(f"F{i}", 1) for i in range(5, 9)] +
                    [(None, .5)] + [(f"F{i}", 1) for i in range(9, 13)],
                    [(c_, 1) for c_ in "`1234567890-="] + [("⌫", 2)],
                    [("Tab", 1.5)] + [(c_, 1) for c_ in "QWERTYUIOP[]"] + [("\\", 1.5)],
                    [("Caps", 1.75)] + [(c_, 1) for c_ in "ASDFGHJKL;'"] + [("Enter", 2.25)],
                    [("Shift", 2.25)] + [(c_, 1) for c_ in "ZXCVBNM,./"] + [("Shift", 2.75)],
                    [("Ctrl", 1.25), ("⊞", 1.25), ("Alt", 1.25), ("", 6.25), ("Alt", 1.25), ("Fn", 1.25), ("☰", 1.25), ("Ctrl", 1.25)],
                ]
                nav = [["Prt", "Scr", "Pse"], ["Ins", "Hm", "PU"], ["Del", "End", "PD"], [], [None, "↑", None], ["←", "↓", "→"]]
                num = [[], ["Num", "/", "*", "-"], ["7", "8", "9", "+"], ["4", "5", "6", None], ["1", "2", "3", "↵"], ["0", None, ".", None]]
                f_ = font(max(6, int(U * 0.26)))
                qq.setFont(f_)

                def cap(x_, y_, wu, hu, txt, rc):
                    r_ = QRectF(x_ + U * 0.05, y_ + U * 0.05, wu * U - U * 0.1, hu * U - U * 0.1)
                    if rgb:  # свечение светодиода из-под клавиши на пластине («скелет» — его видно)
                        gl = QColor(rc); gl.setAlpha(70)
                        qq.setPen(Qt.NoPen); qq.setBrush(gl); qq.drawRoundedRect(r_.adjusted(-U * 0.04, U * 0.3, U * 0.04, U * 0.06), U * 0.12, U * 0.12)
                    qq.setPen(QPen(QColor(6, 6, 8), 1.5)); qq.setBrush(QColor(18, 18, 21)); qq.drawRoundedRect(r_, U * 0.12, U * 0.12)
                    qq.setPen(Qt.NoPen); qq.setBrush(QColor(30, 30, 34))      # верх клавиши светлее — объём
                    qq.drawRoundedRect(r_.adjusted(U * 0.1, U * 0.06, -U * 0.1, -U * 0.16), U * 0.1, U * 0.1)
                    if txt:
                        qq.setPen(rc); qq.drawText(r_.adjusted(U * 0.14, U * 0.08, 0, 0), Qt.AlignLeft | Qt.AlignTop, txt)
                y0 = U * 0.35
                for ri, row in enumerate(rows):
                    y_ = y0 + (ri + (0.4 if ri else 0)) * U
                    rc = QColor(ROWC[ri])
                    x_ = U * 0.35
                    for txt, wu in row:
                        if txt is not None:
                            cap(x_, y_, wu, 1, txt, rc)
                        x_ += wu * U
                    xn = U * 0.35 + 15.4 * U
                    for k, t_ in enumerate(nav[ri]):
                        if t_ is not None:
                            cap(xn + k * U, y_, 1, 1, t_, rc)
                    xp = xn + 3.4 * U
                    for k, t_ in enumerate(num[ri]):
                        if t_ is None:
                            continue
                        tall = t_ in ("+", "↵")
                        cap(xp + k * U, y_, 2 if t_ == "0" else 1, 2 if tall else 1, t_, rc)
                # логотип и три индикатора над цифровым блоком (там нет клавиш)
                xl = U * 0.35 + 18.8 * U
                qq.setFont(font(max(7, int(U * 0.42)), True)); qq.setPen(QColor(205, 205, 212))
                qq.drawText(QRectF(xl, y0, 4 * U, U * 0.7), Qt.AlignCenter, "HATOR")
                for k in range(3):
                    qq.setPen(Qt.NoPen); qq.setBrush(QColor(60, 140, 255) if rgb and k == 0 else QColor(55, 55, 60))
                    qq.drawEllipse(QPointF(xl + (1.2 + k * 0.8) * U, y0 + U * 0.85), U * 0.06, U * 0.06)


            # ---- периферия рядом с ноутбуком: мышь справа, клавиатура спереди, наушники слева
            n_lab = len(labels)  # подписи до периферии — их наклоняем вместе с ноутбуком в доке
            per, seen_k = [], set()
            for name_, bat_, *rest_ in (self.s.get("net") or {}).get("bt", []):
                ic = rest_[0] if rest_ else ""
                kd = "headset" if "audio" in ic else "mouse" if "mouse" in ic else "keyboard" if "keyboard" in ic else None
                if kd:
                    per.append((kd, name_, bat_))
            for p_ in self.s.get("periph", []):
                per.append((p_["kind"], p_["name"], p_.get("bat")))
            jack = next((pt for pt in ports.values() if pt.get("role") == "jack" and pt["items"]), None)
            if jack:
                per.append(("headset", tr("headphones").split(" ", 1)[-1], None))
            if not cfg_get("periph3d", True):  # настройка: модель без периферии вокруг
                per = []
            for kd, name_, bat_ in per:
                if kd in seen_k:
                    continue
                seen_k.add(kd)
                tag = name_ + (f" · {bat_}%" if bat_ is not None else "")
                if kd == "mouse":  # мышь в настоящем размере (~124×64×40 мм, как HATOR со скана): горб ближе к хвосту
                    ytab = -hb if dock else 0.0
                    hator = any(k in name_.upper() for k in ("HATOR", "SINOWEALTH", "SINO WEALTH"))
                    m_body = QColor(232, 232, 236, 254) if hator else QColor(38, 38, 44, 254)  # alpha 254 = гладкая поверхность без рёбер
                    m_top = QColor(246, 246, 249, 254) if hator else QColor(52, 52, 60, 254)
                    mx_, mz_ = Wm / 2 + 85, Dm * 0.30
                    NA, NR = 32, 7                       # гладкий купол: 32 сектора × 7 колец (было 48×10 — 600 граней из 700 в кадре)
                    n_ = NA
                    L2, W2, HS, HM = 62.0, 32.0, 9.0, 38.0  # полудлина, полуширина, высота борта, высота горба

                    def foot(a_):                        # подошва; z− — перёд мыши (кнопки, к экрану), он чуть уже
                        ca_, sa_ = math.cos(a_), math.sin(a_)
                        waist = 1 - 0.09 * math.exp(-((sa_ + 0.05) / 0.32) ** 2)  # «талия» под пальцы по бокам
                        return W2 * (0.88 if sa_ < 0 else 1.0) * waist * ca_, L2 * sa_

                    def hgt(r_, a_):                     # купол, горб сдвинут к хвосту (z+)
                        u, v = r_ * math.cos(a_), r_ * math.sin(a_)
                        d = math.sqrt(u * u + ((v - 0.18) / (0.82 if v > 0.18 else 1.18)) ** 2)
                        return HS + (HM - HS) * max(0.0, 1 - min(1.0, d) ** 2.2) ** 0.5

                    def P(r_, a_, y_=None):
                        fx, fz = foot(a_)
                        return (mx_ + fx * r_, ytab + (hgt(r_, a_) if y_ is None else y_), mz_ + fz * r_)
                    angs = [2 * math.pi * i / NA for i in range(NA)]
                    rings = [[P(1.0, a_, 0.0) for a_ in angs], [P(1.0, a_, 2.6) for a_ in angs], [P(1.0, a_, HS) for a_ in angs]] + \
                        [[P(1 - k / NR, a_) for a_ in angs] for k in range(1, NR)]
                    tip = (mx_, ytab + hgt(0.0, 0.0), mz_)
                    m_grip = QColor(200, 201, 205, 254) if hator else QColor(26, 26, 30, 254)   # рифлёные боковые накладки
                    m_rgb = QColor(255, 80, 160, 254)                                              # RGB-полоска на хвосте
                    for ri_, (r0, r1) in enumerate(zip(rings, rings[1:])):
                        for i in range(n_):
                            sa_ = math.sin(angs[i] + math.pi / NA)
                            col_m = m_body
                            if ri_ == 0 and sa_ > 0.72:
                                col_m = m_rgb if hator else m_body          # дуга подсветки внизу хвоста (как на фото Pulsar 2 Pro)
                            elif ri_ <= 2 and abs(sa_) < 0.5:
                                col_m = m_grip                              # накладки под пальцы по бокам
                            a, b, c, d = r1[i], r1[(i + 1) % n_], r0[(i + 1) % n_], r0[i]
                            u_ = (b[0] - a[0], b[1] - a[1], b[2] - a[2]); v_ = (d[0] - a[0], d[1] - a[1], d[2] - a[2])
                            nn = (u_[1] * v_[2] - u_[2] * v_[1], u_[2] * v_[0] - u_[0] * v_[2], u_[0] * v_[1] - u_[1] * v_[0])
                            cxm, czm = (a[0] + c[0]) / 2 - mx_, (a[2] + c[2]) / 2 - mz_
                            if nn[0] * cxm + nn[2] * czm < 0:  # нормаль — наружу
                                nn = (-nn[0], -nn[1], -nn[2])
                            ln_ = math.sqrt(sum(x * x for x in nn)) or 1
                            faces.append(([a, b, c, d], tuple(x / ln_ for x in nn), col_m, None, 1, False, "mouse"))
                    for i in range(NA):  # макушка — веер к вершине
                        faces.append(([rings[-1][i], rings[-1][(i + 1) % NA], tip], (0, 1, 0), m_top, None, 1, False, "mouse"))
                    faces.append((list(reversed(rings[0])), (0, -1, 0), QColor(22, 22, 25), None, 1, False, "mouse"))  # дно мыши
                    hw = hgt(0.45, -math.pi / 2)
                    box(mx_ - 3, mx_ + 3, ytab + hw - 3, ytab + hw + 3, mz_ - 36, mz_ - 20,
                        QColor(215, 215, 220) if hator else QColor(40, 40, 46), group="mouse")  # колёсико
                    hd_ = hgt(0.25, -math.pi / 2)
                    box(mx_ - 2.5, mx_ + 2.5, ytab + hd_ - 1, ytab + hd_ + 1.2, mz_ - 17, mz_ - 10,
                        QColor(225, 225, 230) if hator else QColor(30, 30, 34), group="mouse")  # кнопка DPI за колесом
                    hs_ = hgt(0.8, -math.pi / 2)
                    box(mx_ - 0.6, mx_ + 0.6, ytab + hs_ - 0.8, ytab + hs_ + 0.6, mz_ - 58, mz_ - 38,
                        QColor(175, 175, 182) if hator else QColor(20, 20, 22), group="mouse")                               # шов кнопок
                    if hator:  # логотип HATOR на спинке
                        hl_ = hgt(0.52, math.pi / 2)
                        box(mx_ - 7, mx_ + 7, ytab + hl_, ytab + hl_ + 0.4, mz_ + 31, mz_ + 33, QColor(255, 90, 165), group="mouse")  # надпись HATOR у хвоста
                    labels.append(((mx_, ytab + 48, mz_), "🖱 " + tag, QColor(200, 200, 210)))
                elif kd == "keyboard":
                    # полноразмерная клавиатура (HATOR Starfall: 104 клавиши, «скелет» на металлической пластине, RGB)
                    kw_, kd_ = 432.0, 132.0  # HATOR Starfall HTK-608: 432×132×39 мм
                    kx0, kx1 = -kw_ / 2, kw_ / 2
                    kz0 = Dm / 2 + 40; kz1 = kz0 + kd_
                    rgb_ = any(k in name_.upper() for k in ("HATOR", "SINO", "RGB", "GAMING"))
                    box(kx0, kx1, 0, 18, kz0, kz1, QColor(30, 30, 34), {"top": (1090, 325, lambda qq, w_, h_: ext_keyboard(qq, w_, h_, rgb_),
                                                                         ("extkb2", THEME["name"], rgb_), [])}, group="kb")
                    labels.append(((kx0 + 30, 24, kz1), "⌨ " + tag, QColor(200, 200, 210)))
                elif kd == "headset":
                    headset_model(name_, -Wm / 2 - 130, 0.0)
                    labels.append(((-Wm / 2 - 130, 168, 0.0), "🎧 " + tag, QColor(200, 200, 210)))  # верх оголовья
            self.__dict__["band3d"] = None  # оголовье теперь — часть модели наушников
            # масштаб по описанной сфере модели — не «дышит» при вращении и не залезает на интерфейс
            if tilt_a:  # наклон ноутбука в доке
                faces[:] = [(([tl(p_) for p_ in f_[0]], tl(f_[1], True), f_[2],
                              (f_[3][:5] + ([tl(p_) for p_ in f_[3][5]],)) if f_[3] and len(f_[3]) > 5 else f_[3]) + tuple(f_[4:]))
                            if f_[6] in ("laptop", "lid", "rear") else f_ for f_ in faces]
                labels[:n_lab] = [(tl(p3), t_, c_) for p3, t_, c_ in labels[:n_lab]]
            allp = [p_ for f_ in faces if f_[4] != 0.5 for p_ in f_[0]]  # вместе с периферией — чтобы она влезала в окно
            # центр — середина габаритов самого ноутбука (с крышкой); раньше среднее всех вершин уводило модель вбок
            # туда, где геометрия гуще (порты, детали дока)
            lapp = [p_ for f_ in faces[:n_core] if f_[6] in ("laptop", "lid", "rear") and f_[4] != 0.5 for p_ in f_[0]] or allp
            mx = (min(p_[0] for p_ in lapp) + max(p_[0] for p_ in lapp)) / 2
            my = (min(p_[1] for p_ in allp) + max(p_[1] for p_ in allp)) / 2 - yoff
            mz = (min(p_[2] for p_ in allp) + max(p_[2] for p_ in allp)) / 2  # по глубине — вся сцена (клавиатура спереди)
            R = max(math.sqrt((p_[0] - mx) ** 2 + (p_[1] - yoff - my) ** 2 + (p_[2] - mz) ** 2) for p_ in allp)
            FIT.update(mx=mx, my=my, mz=mz, sc=min((W - 60) / (1.75 * R), avail_h / (1.75 * R)) * st["zoom"] * (0.82 if pc else 1.0),
                       cx=W / 2, cy=top_y + avail_h / 2)
            q.save()
            # тень на «полу» (только когда смотрим сверху)
            fy_ = -16.5 if dock else -0.5
            if not (0 < self.v3["pitch"] < 180):
                fy_ = None
            if fy_ is not None:
                sh = [proj((x_, fy_, z_))[0] for x_, z_ in ((-Wm * 0.62, -Dm * 0.72), (Wm * 0.62, -Dm * 0.72), (Wm * 0.62, Dm * 0.68), (-Wm * 0.62, Dm * 0.68))]
                path = QPainterPath(); path.addPolygon(QPolygonF(sh)); path.closeSubpath()
                c0 = path.boundingRect().center()
                g_ = QRadialGradient(c0, max(path.boundingRect().width(), path.boundingRect().height()) / 2)
                g_.setColorAt(0, QColor(0, 0, 0, 120)); g_.setColorAt(1, QColor(0, 0, 0, 0))
                q.setPen(Qt.NoPen); q.setBrush(QBrush(g_)); q.drawPath(path)
            # видимые грани — от дальних к ближним
            draw = []
            # порядок объектов: если их габариты разделены по оси X/Y/Z — сначала тот, что дальше от камеры
            # (надёжнее сравнения центров, из-за которого док «просвечивал» при наклоне)
            import functools
            bb = {}
            for f_ in faces:  # габариты объектов: min/max по осям сразу для всей грани (раньше — по вершине и оси)
                xs_, ys_, zs_ = zip(*f_[0])
                lo_, hi_ = (min(xs_), min(ys_), min(zs_)), (max(xs_), max(ys_), max(zs_))
                b_ = bb.get(f_[6])
                if b_ is None:
                    bb[f_[6]] = [list(lo_), list(hi_)]
                else:
                    b0_, b1_ = b_
                    for k in range(3):
                        if lo_[k] < b0_[k]:
                            b0_[k] = lo_[k]
                        if hi_[k] > b1_[k]:
                            b1_[k] = hi_[k]
            # глубина центра габаритов каждого объекта (раньше — среднее по всем вершинам, лишний проход)
            gz = {k: rot(((b_[0][0] + b_[1][0]) / 2 - FIT["mx"], (b_[0][1] + b_[1][1]) / 2 - FIT["my"],
                          (b_[0][2] + b_[1][2]) / 2 - FIT["mz"]))[2] for k, b_ in bb.items()}
            x2, y2, z2 = 0.0, 0.0, F  # камера в мировых координатах
            yy_ = y2 * cp + z2 * sp; z1_ = -y2 * sp + z2 * cp
            cam = (x2 * cyw - z1_ * syw + FIT["mx"], yy_ + FIT["my"] + yoff, x2 * syw + z1_ * cyw + FIT["mz"])

            def gcmp(a_, b_):
                pair = {a_, b_}
                if pair == {"lid", "laptop"} or pair == {"lid", "rear"}:  # крышка: смотрим на экран — сначала крышка, сзади — сначала корпус
                    hn = tl(lid_xf((0, 1, 0), normal=True), True)
                    hp = tl((0, py_, pz))
                    behind = sum((cam[k] - hp[k]) * hn[k] for k in range(3)) > 0
                    other = "laptop" if "laptop" in pair else "rear"
                    if other == "rear":  # выступ за петлями — с обратной стороны крышки
                        behind = not behind
                    first = other if behind else "lid"
                    return -1 if a_ == first else 1
                if pair == {"rear", "laptop"}:  # выступ сзади: виден из-за корпуса только сзади
                    first = "rear" if cam[2] > tl((0, 0, Zb))[2] else "laptop"
                    return -1 if a_ == first else 1
                if "lid" in pair and "dock" in pair:
                    return -1 if a_ == "dock" else 1
                if pair == {"dock", "laptop"}:  # плита под ноутбуком
                    first = "dock" if 0 < self.v3["pitch"] < 180 else "laptop"
                    return -1 if a_ == first else 1
                A, B = bb[a_], bb[b_]
                for k in range(3):
                    if A[1][k] <= B[0][k] + 0.5:      # A ниже/левее B по оси k
                        return -1 if cam[k] > B[0][k] else 1
                    if B[1][k] <= A[0][k] + 0.5:
                        return 1 if cam[k] > A[0][k] else -1
                return -1 if gz[a_] < gz[b_] else 1
            order = sorted(bb, key=functools.cmp_to_key(gcmp))
            gz = {g_: i for i, g_ in enumerate(order)}
            lx_, ly_, lz_ = light
            for pts, n, color, tex, layer, shell, group in faces:
                np_ = len(pts)
                nr = rot(n)
                xs_, ys_, zs_ = zip(*pts)
                cr = rot((sum(xs_) / np_ - FIT["mx"], sum(ys_) / np_ - yoff - FIT["my"], sum(zs_) / np_ - FIT["mz"]))
                if -nr[0] * cr[0] - nr[1] * cr[1] + nr[2] * (F - cr[2]) <= 0:
                    continue  # грань смотрит от нас — отсекаем до проекции (раньше проецировали все)
                pr = [proj(p_) for p_ in pts]
                shade = 0.62 + 0.55 * max(0.0, n[0] * lx_ + n[1] * ly_ + n[2] * lz_)
                if tex and len(tex) > 5:  # скруглённая грань: текстура — на описанный прямоугольник
                    tex = tex[:5] + (QPolygonF([proj(p_)[0] for p_ in tex[5]]),)
                draw.append(((gz.get(group, 0), layer, sum(z for _, z in pr) / np_), QPolygonF([p_ for p_, _ in pr]), color, shade, tex, shell))
            for g_, sub_, dz_, fn_, c_, sh_, t_, s_ in extra_draw(proj):  # вентилятор — внутри ноутбука
                draw.append(((gz.get(g_, 0), sub_, dz_), fn_, c_, sh_, t_, s_))
            draw.sort(key=lambda d: d[0])
            self.rects = {}
            pen_edge, pen_glass = QPen(EDGE, 1), QPen(QColor(150, 170, 190, 150), 1.2)
            shades = {}  # цвет грани с учётом освещения — сотни граней одного цвета, не создаём QColor/QPen заново
            def cables(away):  # кабели из занятых портов: выходят наружу и уходят по столу
                if not cfg_get("cables3d", True):
                    return
                p3 = top.get("ports3d", {})
                ytab = -hb if dock else 0.0
                for pt in ports.values():
                    if not pt["busy"] or pt["kind"] in ("led", "card", "sdslot", "sim", "smartcard", "lock", "dockport", "sidedock"):
                        continue
                    if pt.get("role") == "power" and pt["owner"] == "laptop" and dock:
                        continue
                    f_ = p3.get(pt["id"], pt["x"])
                    if pc:  # корпус ПК: разъём на передней или задней стенке, кабель уходит к столу
                        hit_ = (self.__dict__.get("pc_port3d") or {}).get(pt["id"])
                        if not hit_:
                            continue
                        o3, dv = hit_
                    elif pt["owner"] == "laptop":
                        sd = side_of.get(pt["g"])
                        if sd == "left":
                            o3, dv = (-Wm / 2, Hb / 2, -Dm / 2 + f_ * Dm), (-1, 0, 0)
                        elif sd == "right":
                            o3, dv = (Wm / 2, Hb / 2, Dm / 2 - f_ * Dm), (1, 0, 0)
                        elif sd == "back":
                            o3, dv = (Wm / 2 - f_ * Wm, Hb / 2, -Dm / 2), (0, 0, -1)
                        elif sd == "front":
                            o3, dv = (-Wm / 2 + f_ * Wm, Hb / 2, Dm / 2), (0, 0, 1)
                        else:
                            continue
                        o3 = tl(o3)
                    else:
                        db_ = self.__dict__.get("dock_back")
                        if not db_:
                            continue
                        o3, dv = (db_[1] - f_ * (db_[1] - db_[0]), db_[2], db_[3]), (0, 0, -1)
                    if (rot(dv)[2] < 0) != away:
                        continue  # провод с дальней стороны рисуется до корпуса (корпус его закрывает), с ближней — поверх
                    short = pt["kind"] in ("usb",) and any(k in " ".join(pt["items"]).lower() for k in ("receiver", "dongle", "ресивер"))
                    ln_ = 22 if short else 160
                    pts_ = []
                    for k in range(17):
                        t_ = k / 16
                        d_ = 8 + t_ * ln_
                        drop = (o3[1] - ytab - 3) * min(1.0, (t_ * 2.2) ** 2) if not short else 0
                        sway = math.sin(t_ * 3 + hash(pt["id"]) % 7) * 10 * t_
                        pts_.append(proj((o3[0] + dv[0] * d_ + (sway if dv[0] == 0 else 0), o3[1] - drop,
                                          o3[2] + dv[2] * d_ + (sway if dv[2] == 0 else 0)))[0])
                    wdt = (4.5 if pt.get("role") == "power" or pt["kind"] in ("dc", "barrel") else 3.2 if pt["kind"] in ("hdmi", "dp", "vga", "rj45")
                           else 2.4) * FIT["sc"] / 1.4
                    if short:
                        q.setPen(QPen(QColor(25, 25, 28), 1)); q.setBrush(QColor(40, 40, 44))
                        q.drawPolygon(QPolygonF([pts_[0], pts_[-1], pts_[-1] + QPointF(0, -4 * FIT["sc"] / 1.4), pts_[0] + QPointF(0, -4 * FIT["sc"] / 1.4)]))
                        continue
                    path_ = QPainterPath(pts_[0])
                    for k in range(1, len(pts_) - 1, 2):
                        path_.quadTo(pts_[k], pts_[k + 1])
                    q.setBrush(Qt.NoBrush)
                    q.setPen(QPen(QColor(14, 14, 16), wdt + 1.5, Qt.SolidLine, Qt.RoundCap)); q.drawPath(path_)
                    cc_ = QColor(accent(pt["kind"])); cc_.setAlpha(110)
                    q.setPen(QPen(cc_, max(1.0, wdt * 0.35), Qt.SolidLine, Qt.RoundCap)); q.drawPath(path_)
            cables(True)
            for _, poly, color, shade, tex, shell in draw:
                if callable(poly):  # особый объект (вентилятор)
                    poly(q)
                    continue
                glass = shell and self.xray  # «стекло»: только контуры корпуса
                key_ = (color.rgba(), int(shade * 64), glass)
                hit_ = shades.get(key_)
                if hit_ is None:
                    col = QColor(min(255, int(color.red() * shade)), min(255, int(color.green() * shade)), min(255, int(color.blue() * shade)),
                                 color.alpha())
                    if glass:
                        col.setAlpha(0)
                    pen_ = QPen(col, 1) if color.alpha() == 254 else (pen_glass if glass else pen_edge)
                    shades[key_] = hit_ = (col, pen_)
                col, pen_ = hit_
                q.setPen(pen_)
                if col.alpha() > 0 or shell:  # рентген-карта — только текстура, без рамки
                    q.setBrush(col); q.drawPolygon(poly)
                if tex and not (shell and self.xray):
                    w_, h_, fn, sig, centers = tex[:5]
                    quad_ = tex[5] if len(tex) > 5 else poly
                    t_ = QTransform()
                    if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(w_, 0), QPointF(w_, h_), QPointF(0, h_)]),
                                             quad_, t_):
                        span = max(math.hypot(quad_.at(1).x() - quad_.at(0).x(), quad_.at(1).y() - quad_.at(0).y()),
                                   math.hypot(quad_.at(3).x() - quad_.at(0).x(), quad_.at(3).y() - quad_.at(0).y())) * self.scale
                        kq = next((k_ for k_ in (0.35, 0.5, 0.7, 1.0) if span <= max(w_, h_) * k_ * 1.15), 1.4)  # текстура под размер на экране

                        def fnk(qq, w2, h2, fn=fn, kq=kq):
                            qq.scale(kq, kq); fn(qq, w2 / kq, h2 / kq)
                        img = self.tex_image(sig + (kq,), w_ * kq, h_ * kq, fnk)  # рисуется один раз и кэшируется
                        q.save()
                        if quad_ is not poly:  # обрезать по скруглённому контуру
                            cp_ = QPainterPath(); cp_.addPolygon(poly); cp_.closeSubpath(); q.setClipPath(cp_, Qt.IntersectClip)
                        q.setTransform(t_, True); q.scale(1 / kq, 1 / kq)
                        if shell and self.xray:
                            q.setOpacity(0.08)  # клавиатура/экран еле видны — не мешают деталям
                        q.setRenderHint(QPainter.SmoothPixmapTransform)
                        q.drawImage(QPointF(0, 0), img)
                        q.restore()
                        self.port3d += [(t_.map(c), pid) for c, pid in centers]
            cables(False)
            band = self.__dict__.get("band3d")
            if band:  # оголовье наушников — дуга
                hx, hz = band
                pts_ = [proj((hx, 16 + 34 * math.sin(math.pi * i / 16), hz - 38 + 76 * i / 16))[0] for i in range(17)]
                q.setPen(QPen(QColor(55, 55, 62), 6, Qt.SolidLine, Qt.RoundCap)); q.setBrush(Qt.NoBrush); q.drawPolyline(QPolygonF(pts_))
            # ---- воздух из решётки: частицы летят наружу, быстрее и «горячее» вместе с кулером
            for g_ in self.s["groups"]:
                sd = side_of.get(g_["id"])
                if not g_.get("vents") or g_.get("owner") != "laptop" or sd not in ("left", "right", "back", "front"):
                    continue
                a_, b_ = top.get("vents3d", {}).get(sd, g_["vents"])
                nrm = {"left": (-1, 0, 0), "right": (1, 0, 0), "back": (0, 0, -1), "front": (0, 0, 1)}[sd]
                nr_ = rot(nrm)
                if nr_[2] < -0.2:
                    continue  # решётка на невидимой стороне
                def at(lx):
                    return {"left": (-Wm / 2, Z_(lx)), "right": (Wm / 2, Z_(1 - lx)), "back": (W_(1 - lx), -Dm / 2),
                            "front": (W_(lx), Dm / 2)}[sd]
                spd = 0.35 + min(1.5, rpm / 3000) if rpm else (0.25 if tcpu > 45 else 0)
                if spd <= 0:
                    continue
                col = heat(tcpu)
                n_ = max(4, round((b_ - a_) * 20))  # по струе из каждой прорези решётки
                for i in range(n_):  # струи тёплого воздуха: плавные линии с бегущими штрихами
                    lx = a_ + (b_ - a_) * (i + 0.5) / n_
                    bx_, bz_ = at(lx)
                    pts_ = []
                    for k in range(14):
                        t_ = k / 13
                        d_ = 4 + t_ * 85
                        sway = math.sin(now * 2.2 * spd + i * 1.3 + t_ * 5) * 7 * t_
                        rise = t_ * t_ * 30
                        x3 = bx_ + nrm[0] * d_ + (sway if nrm[0] == 0 else 0)
                        z3 = bz_ + nrm[2] * d_ + (sway if nrm[2] == 0 else 0)
                        pts_.append(proj(tl((x3, Hb / 2 + rise, z3)))[0])
                    g2 = QLinearGradient(pts_[0], pts_[-1])
                    c0_ = QColor(col); c0_.setAlpha(170); g2.setColorAt(0, c0_)
                    c1_ = QColor(col); c1_.setAlpha(0); g2.setColorAt(1, c1_)
                    pen = QPen(QBrush(g2), max(1.5, 2.6 * FIT["sc"] / 1.6), Qt.CustomDashLine, Qt.RoundCap)
                    pen.setDashPattern([3, 4]); pen.setDashOffset(-now * 14 * spd - i * 2)
                    q.setPen(pen); q.setBrush(Qt.NoBrush)
                    path_ = QPainterPath(pts_[0])
                    for k in range(1, len(pts_) - 1, 2):
                        path_.quadTo(pts_[k], pts_[k + 1])
                    q.drawPath(path_)
                bx_, bz_ = at((a_ + b_) / 2)
                labels.append((tl((bx_ + nrm[0] * 95, Hb + 18, bz_ + nrm[2] * 95)),
                               f"🌡 {tcpu:.0f}°C · 🌀 {rpm} {tr('rpm')}" if rpm else f"🌡 {tcpu:.0f}°C", col))
            # ---- подписи (рентген, периферия, воздух)
            # выноски: подписи в две колонки по бокам модели, без наложений, с линией к детали
            fm_ = QFontMetricsF(font(11))
            ext = 0.95 * FIT["sc"] * R
            cols_ = {"l": [], "r": []}
            self.label3d = []  # подписи, по которым можно кликнуть (мышь → её настройки)
            for p3, txt, col in labels:
                sp_ = proj(p3)[0]
                cols_["l" if sp_.x() < FIT["cx"] else "r"].append((sp_, txt, col))
            for side_, items_ in cols_.items():
                items_.sort(key=lambda it: it[0].y())
                ys, last = [], -1e9
                for sp_, _, _ in items_:
                    yy_ = max(sp_.y(), last + 28)
                    ys.append(yy_); last = yy_
                over = (ys[-1] + 14 - (H - 132)) if ys else 0
                if over > 0:
                    ys = [y_ - over for y_ in ys]
                for (sp_, txt, col), yy_ in zip(items_, ys):
                    tw_ = fm_.horizontalAdvance(txt) + 18
                    x_ = max(16.0, FIT["cx"] - ext - tw_) if side_ == "l" else min(W - tw_ - 16, FIT["cx"] + ext)
                    r_ = QRectF(x_, yy_ - 11, tw_, 22)
                    anchor = QPointF(r_.right() if side_ == "l" else r_.left(), yy_)
                    q.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 200), 1.2)); q.setBrush(Qt.NoBrush)
                    q.drawPolyline(QPolygonF([sp_, QPointF(anchor.x() + (14 if side_ == "l" else -14), yy_), anchor]))
                    q.setPen(Qt.NoPen); q.setBrush(col); q.drawEllipse(sp_, 3, 3)
                    q.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 170), 1)); q.setBrush(QColor(10, 10, 12, 215))
                    q.drawRoundedRect(r_, 11, 11)
                    q.setFont(font(11)); q.setPen(QColor(238, 238, 242)); q.drawText(r_, Qt.AlignCenter, txt)
                    if txt.startswith("🖱 ") and self.s.get("sw_mouse"):
                        self.label3d.append((r_, "mouse"))
            q.restore()
            for c, pid in self.port3d:  # для «куда вставили?» и подсказок
                self.rects[pid] = QRectF(c.x() - 12, c.y() - 12, 24, 24)
            return bot_y

        def draw_lid(self, qq, w_, h_, lap, spec):
            """Внешняя сторона крышки по описанию профиля ("top": {"lid": {...}}): фактура, декор, логотип, светодиоды.
            Без описания — как раньше: название бренда в углу (у ThinkPad — наискосок, с красной точкой)."""
            brand = lap.get("brand") or "ThinkPad"
            if not spec:
                spec = {"logo": brand, "pos": [0.17, 0.15] if brand == "ThinkPad" else [0.82, 0.86], "angle": -37 if brand == "ThinkPad" else 0}
                if brand == "ThinkPad":
                    spec["dot"] = True
            # фактура поверхности
            tex = spec.get("texture")
            if tex == "brushed":  # шлифованный алюминий: тонкие светлые штрихи
                qq.setPen(QPen(QColor(255, 255, 255, 14), 1))
                for i in range(0, int(h_), 3):
                    qq.drawLine(QPointF(0, i), QPointF(w_, i + (i * 7 % 5) - 2))
            elif tex == "carbon":  # карбоновое плетение (X1 Carbon)
                qq.setPen(Qt.NoPen)
                for yy in range(0, int(h_), 12):
                    for xx in range(0, int(w_), 12):
                        qq.setBrush(QColor(255, 255, 255, 9 if (xx // 12 + yy // 12) % 2 else 3)); qq.drawRect(QRectF(xx, yy, 12, 12))
            # декор
            for d in spec.get("decor", []):
                t, col = d.get("type"), QColor(d.get("color", "#d71921"))
                if t == "line":  # тонкая цветная линия (акцент)
                    a_, b_ = d["from"], d["to"]
                    qq.setPen(QPen(col, d.get("width", 4), Qt.SolidLine, Qt.RoundCap))
                    qq.drawLine(QPointF(w_ * a_[0], h_ * a_[1]), QPointF(w_ * b_[0], h_ * b_[1]))
                elif t == "stripes":  # диагональные полосы по всей крышке
                    qq.setPen(QPen(col, d.get("width", 2)))
                    step = d.get("step", 26)
                    for k in range(-int(h_), int(w_), step):
                        qq.drawLine(QPointF(k, h_), QPointF(k + h_ * d.get("slope", 0.6), 0))
                elif t == "slash":  # световая полоса из сегментов (ROG Zephyrus G14 2024)
                    a_, b_ = d["from"], d["to"]
                    n_ = d.get("segments", 7)
                    for k in range(n_):
                        f0, f1 = k / n_, (k + 0.62) / n_
                        p0 = QPointF(w_ * (a_[0] + (b_[0] - a_[0]) * f0), h_ * (a_[1] + (b_[1] - a_[1]) * f0))
                        p1 = QPointF(w_ * (a_[0] + (b_[0] - a_[0]) * f1), h_ * (a_[1] + (b_[1] - a_[1]) * f1))
                        g_ = QColor(col); g_.setAlpha(70)
                        qq.setPen(QPen(g_, d.get("width", 10) * 2.6, Qt.SolidLine, Qt.RoundCap)); qq.drawLine(p0, p1)
                        qq.setPen(QPen(col, d.get("width", 10), Qt.SolidLine, Qt.RoundCap)); qq.drawLine(p0, p1)
                elif t == "corners":  # «технические» уголки и винты (TUF)
                    qq.setPen(QPen(col, d.get("width", 5)))
                    m_, L_ = 26, 90
                    for cx_, cy_, sx, sy in ((m_, m_, 1, 1), (w_ - m_, m_, -1, 1), (m_, h_ - m_, 1, -1), (w_ - m_, h_ - m_, -1, -1)):
                        qq.drawLine(QPointF(cx_, cy_), QPointF(cx_ + sx * L_, cy_)); qq.drawLine(QPointF(cx_, cy_), QPointF(cx_, cy_ + sy * L_))
                        qq.setBrush(QColor(0, 0, 0, 90)); qq.drawEllipse(QPointF(cx_ + sx * 18, cy_ + sy * 18), 6, 6)
                elif t == "chevron":  # большая «V» (HP Victus)
                    c_ = QPointF(w_ * d.get("x", 0.5), h_ * d.get("y", 0.5)); sz = d.get("size", 120)
                    qq.setPen(QPen(col, d.get("width", 10), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); qq.setBrush(Qt.NoBrush)
                    qq.drawPolyline(QPolygonF([c_ + QPointF(-sz * 0.55, -sz * 0.45), c_ + QPointF(0, sz * 0.45), c_ + QPointF(sz * 0.55, -sz * 0.45)]))
            # логотип
            logo = spec.get("logo", brand)
            shape = spec.get("shape")
            c_ = QPointF(w_ * spec.get("pos", [0.5, 0.5])[0], h_ * spec.get("pos", [0.5, 0.5])[1])
            lcol = QColor(spec.get("color", "#aaaaaf")); lcol.setAlpha(spec.get("alpha", 210))
            qq.save(); qq.translate(c_); qq.rotate(spec.get("angle", 0))
            sz = spec.get("size", 34)
            if spec.get("glow"):  # подсвеченный логотип
                g_ = QRadialGradient(QPointF(0, 0), sz * 3); gc = QColor(spec["glow"]); gc.setAlpha(110); g_.setColorAt(0, gc)
                gc.setAlpha(0); g_.setColorAt(1, gc); qq.setPen(Qt.NoPen); qq.setBrush(QBrush(g_)); qq.drawEllipse(QPointF(0, 0), sz * 3, sz * 3)
            if shape == "circle":  # круглая эмблема (Dell, HP)
                qq.setPen(QPen(lcol, max(3, sz * 0.09))); qq.setBrush(Qt.NoBrush); qq.drawEllipse(QPointF(0, 0), sz * 1.25, sz * 1.25)
            elif shape == "gear":  # шестерёнка (Framework)
                qq.setPen(QPen(lcol, max(3, sz * 0.12))); qq.setBrush(Qt.NoBrush)
                qq.drawEllipse(QPointF(0, 0), sz * 0.55, sz * 0.55)
                for k in range(8):
                    a_ = math.radians(k * 45)
                    qq.drawLine(QPointF(math.cos(a_) * sz * 0.8, math.sin(a_) * sz * 0.8), QPointF(math.cos(a_) * sz * 1.05, math.sin(a_) * sz * 1.05))
                logo = ""
            elif shape == "shield":  # щит с драконом (MSI)
                path_ = QPainterPath(); path_.moveTo(0, -sz * 1.2); path_.lineTo(sz * 1.0, -sz * 0.7); path_.lineTo(sz * 0.8, sz * 0.5)
                path_.lineTo(0, sz * 1.2); path_.lineTo(-sz * 0.8, sz * 0.5); path_.lineTo(-sz * 1.0, -sz * 0.7); path_.closeSubpath()
                qq.setPen(QPen(lcol, max(3, sz * 0.08))); qq.setBrush(Qt.NoBrush); qq.drawPath(path_)
            if logo:
                f_ = font(int(sz), spec.get("bold", True), spec.get("italic", brand == "ThinkPad"))
                if spec.get("spacing"):
                    f_.setLetterSpacing(QFont.AbsoluteSpacing, spec["spacing"])
                qq.setFont(f_); qq.setPen(lcol)
                qq.drawText(QRectF(-sz * 8, -sz, sz * 16, sz * 2), Qt.AlignCenter, logo)
            if spec.get("dot"):  # красная точка над «i» — у ThinkPad это светодиод, горит, пока ноутбук включён
                dp = QPointF(*spec.get("dot_at", [14, -20])) if isinstance(spec.get("dot"), bool) else QPointF(*spec["dot"])
                g_ = QRadialGradient(dp, 16); gc = QColor(RED); gc.setAlpha(150); g_.setColorAt(0, gc); gc.setAlpha(0); g_.setColorAt(1, gc)
                qq.setPen(Qt.NoPen); qq.setBrush(QBrush(g_)); qq.drawEllipse(dp, 16, 16)
                qq.setBrush(QColor(255, 60, 50)); qq.drawEllipse(dp, 4.5, 4.5)
            qq.restore()
            for sub in spec.get("extra", []):  # дополнительные надписи (X1, IdeaPad…)
                qq.save(); qq.translate(w_ * sub["pos"][0], h_ * sub["pos"][1]); qq.rotate(sub.get("angle", 0))
                sc_ = QColor(sub.get("color", "#9a9aa0")); sc_.setAlpha(sub.get("alpha", 200))
                qq.setFont(font(int(sub.get("size", 22)), sub.get("bold", True), sub.get("italic", False))); qq.setPen(sc_)
                qq.drawText(QRectF(-400, -40, 800, 80), Qt.AlignCenter, sub["text"]); qq.restore()

        def pc_tower(self, box, faces, ports, side_of, Wm, Dm):
            """Корпус Midi-Tower (по фото ПК владельца): спереди заглушка 5,25", полоска портов, кнопки; сзади БП сверху,
            вертикальная панель портов материнки (как стоит в корпусе), вытяжной вентилятор, планки слотов с видеокартой."""
            Hc = 400.0
            body = QColor(26, 26, 29)
            front = [pt for pt in ports.values() if side_of.get(pt["g"]) == "front"]
            rear = [pt for pt in ports.values() if side_of.get(pt["g"]) == "back"]
            gpu = [pt for pt in ports.values() if pt["g"] == "gpu"]
            rows_ = max([g.get("rows", 1) for g in self.s["groups"] if side_of.get(g["id"]) == "back"] or [1])
            busy_sig = tuple((pt["id"], pt["busy"]) for pt in front + rear + gpu)

            # координаты на текстурах (доли ширины/высоты грани) — для подсветки и наведения на порты
            def front_pos(pt):
                return 0.16 + 0.68 * pt["x"], 0.31
            io_x0, io_x1, io_y0, io_y1 = 0.12, 0.36, 0.30, 0.64   # панель портов материнки: сзади слева (со стороны платы)

            def rear_pos(pt):  # в корпусе панель стоит вертикально: «лево→право» платы — сверху вниз, ряды — поперёк
                return io_x1 - (io_x1 - io_x0) * (pt.get("y", 0) + 0.5) / rows_, io_y0 + (io_y1 - io_y0) * (0.04 + 0.92 * pt["x"])

            def gpu_pos(pt):
                return 0.16 + 0.42 * pt["x"], 0.69

            def front_tex(qq, w_, h_):
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(20, 20, 23)); qq.drawRect(QRectF(0, 0, w_, h_))
                qq.setBrush(QColor(32, 32, 36)); qq.setPen(QPen(QColor(12, 12, 14), 3))
                qq.drawRoundedRect(QRectF(w_ * 0.08, h_ * 0.05, w_ * 0.84, h_ * 0.16), 6, 6)        # заглушка отсека 5,25"
                qq.setBrush(QColor(14, 14, 16)); qq.setPen(QPen(QColor(50, 50, 56), 2))
                qq.drawRoundedRect(QRectF(w_ * 0.1, h_ * 0.27, w_ * 0.8, h_ * 0.08), h_ * 0.04, h_ * 0.04)  # полоска портов
                for pt in front:
                    fx, fy = front_pos(pt)
                    self.connector(qq, pt["kind"], QPointF(w_ * fx, h_ * fy), pt["busy"], 1.6, pt["id"])
                c_ = QPointF(w_ * 0.62, h_ * 0.52)                                                     # кнопка питания
                qq.setPen(QPen(QColor(120, 120, 128), 4)); qq.setBrush(QColor(60, 60, 66)); qq.drawEllipse(c_, w_ * 0.11, w_ * 0.11)
                qq.setPen(QPen(QColor(170, 170, 176), 3)); qq.setBrush(Qt.NoBrush)
                qq.drawArc(QRectF(c_.x() - 16, c_.y() - 16, 32, 32), 120 * 16, 300 * 16); qq.drawLine(c_ + QPointF(0, -20), c_ + QPointF(0, -4))
                qq.setPen(QPen(QColor(120, 120, 128), 3)); qq.setBrush(QColor(60, 60, 66)); qq.drawEllipse(QPointF(w_ * 0.62, h_ * 0.64), w_ * 0.05, w_ * 0.05)  # сброс
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(60, 220, 120)); qq.drawEllipse(QPointF(w_ * 0.62, h_ * 0.71), 5, 5)  # питание
                qq.setBrush(QColor(255, 70, 50) if self.s.get("busy") else QColor(70, 30, 28)); qq.drawEllipse(QPointF(w_ * 0.62, h_ * 0.745), 5, 5)  # диск
                qq.setBrush(QColor(36, 36, 40)); qq.drawRoundedRect(QRectF(w_ * 0.08, h_ * 0.82, w_ * 0.84, h_ * 0.13), 8, 8)  # решётка внизу
                qq.setPen(QPen(QColor(16, 16, 18), 3))
                for k in range(9):
                    yy = h_ * (0.835 + k * 0.012); qq.drawLine(QPointF(w_ * 0.12, yy), QPointF(w_ * 0.88, yy))

            def fan(qq, c_, r_):
                qq.setPen(QPen(QColor(70, 70, 76), 3)); qq.setBrush(QColor(10, 10, 12)); qq.drawEllipse(c_, r_, r_)
                qq.setPen(QPen(QColor(48, 48, 54), 2.5))
                for k in range(1, 5):
                    qq.drawEllipse(c_, r_ * k / 5, r_ * k / 5)
                qq.drawLine(c_ - QPointF(r_, 0), c_ + QPointF(r_, 0)); qq.drawLine(c_ - QPointF(0, r_), c_ + QPointF(0, r_))

            def rear_tex(qq, w_, h_):
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(30, 30, 34)); qq.drawRect(QRectF(0, 0, w_, h_))
                # блок питания сверху: вентилятор, разъём C14, выключатель
                qq.setBrush(QColor(44, 44, 48)); qq.setPen(QPen(QColor(16, 16, 18), 3)); qq.drawRect(QRectF(w_ * 0.04, h_ * 0.02, w_ * 0.92, h_ * 0.22))
                fan(qq, QPointF(w_ * 0.36, h_ * 0.13), h_ * 0.085)
                qq.setBrush(QColor(12, 12, 14)); qq.setPen(QPen(QColor(80, 80, 86), 2))
                qq.drawRoundedRect(QRectF(w_ * 0.70, h_ * 0.07, w_ * 0.14, h_ * 0.07), 4, 4)
                qq.setBrush(QColor(20, 20, 22)); qq.drawRect(QRectF(w_ * 0.72, h_ * 0.16, w_ * 0.09, h_ * 0.045))
                # панель портов материнки (I/O shield) — вертикально
                qq.setBrush(QColor(52, 54, 58)); qq.setPen(QPen(QColor(18, 18, 20), 3))
                qq.drawRect(QRectF(w_ * (io_x0 - 0.02), h_ * (io_y0 - 0.015), w_ * (io_x1 - io_x0 + 0.04), h_ * (io_y1 - io_y0 + 0.03)))
                for pt in rear:
                    fx, fy = rear_pos(pt)
                    qq.save(); qq.translate(w_ * fx, h_ * fy); qq.rotate(-90)
                    self.connector(qq, pt["kind"], QPointF(0, 0), pt["busy"], 1.15, pt["id"])
                    qq.restore()
                fan(qq, QPointF(w_ * 0.68, h_ * 0.45), h_ * 0.09)                                       # вытяжной вентилятор
                # планки слотов расширения; в первой — выходы видеокарты
                for k in range(4):
                    yy = h_ * (0.69 + k * 0.045)
                    qq.setBrush(QColor(60, 62, 66) if k else QColor(70, 72, 78)); qq.setPen(QPen(QColor(16, 16, 18), 2))
                    qq.drawRect(QRectF(w_ * 0.08, yy - h_ * 0.017, w_ * 0.62, h_ * 0.034))
                for pt in gpu:
                    fx, fy = gpu_pos(pt)
                    self.connector(qq, pt["kind"], QPointF(w_ * fx, h_ * fy), pt["busy"], 1.0, pt["id"])

            def side_tex_(qq, w_, h_):  # боковая крышка с решёткой напротив процессора
                qq.setPen(Qt.NoPen); qq.setBrush(QColor(24, 24, 27)); qq.drawRect(QRectF(0, 0, w_, h_))
                qq.setBrush(QColor(12, 12, 14))
                for i in range(7):
                    for j in range(7):
                        qq.drawEllipse(QPointF(w_ * (0.30 + i * 0.05), h_ * (0.30 + j * 0.035)), 5, 5)

            # мировые координаты разъёмов и направление выхода кабеля (для проводов в 3D)
            p3 = {}
            for pt in front:
                fx, fy = front_pos(pt)
                p3[pt["id"]] = ((-Wm / 2 + fx * Wm, Hc - fy * Hc, Dm / 2), (0, 0, 1))
            for pt in rear:
                fx, fy = rear_pos(pt)
                p3[pt["id"]] = ((Wm / 2 - fx * Wm, Hc - fy * Hc, -Dm / 2), (0, 0, -1))  # задняя грань: лево текстуры = +x
            for pt in gpu:
                fx, fy = gpu_pos(pt)
                p3[pt["id"]] = ((Wm / 2 - fx * Wm, Hc - fy * Hc, -Dm / 2), (0, 0, -1))
            self.__dict__["pc_port3d"] = p3
            fw, fh = 600, 600 * Hc / Wm
            rw, rh = 600, 600 * Hc / Wm
            front_centers = [(QPointF(fw * front_pos(pt)[0], fh * front_pos(pt)[1]), pt["id"]) for pt in front]
            rear_centers = [(QPointF(rw * rear_pos(pt)[0], rh * rear_pos(pt)[1]), pt["id"]) for pt in rear] + \
                [(QPointF(rw * gpu_pos(pt)[0], rh * gpu_pos(pt)[1]), pt["id"]) for pt in gpu]
            box(-Wm / 2, Wm / 2, 0, Hc, -Dm / 2, Dm / 2, body, {
                "front": (fw, fh, front_tex, ("pcf", busy_sig, self.s.get("busy")), front_centers),
                "back": (rw, rh, rear_tex, ("pcr", busy_sig, rows_), rear_centers),
                "left": (900, 900 * Hc / Dm, side_tex_, ("pcs",), []),
                "right": (900, 900 * Hc / Dm, side_tex_, ("pcs",), [])}, group="laptop")
            for fx_ in (-1, 1):                                                                  # ножки
                for fz_ in (-1, 1):
                    box(fx_ * (Wm / 2 - 22) - 12, fx_ * (Wm / 2 - 22) + 12, -8, 0, fz_ * (Dm / 2 - 30) - 14, fz_ * (Dm / 2 - 30) + 14,
                        QColor(14, 14, 16), group="laptop")

        def wallpaper(self, w_, h_, path=None):
            path = path or wallpaper_path()
            key = (path, w_, h_)
            if not path:
                return None
            if self.__dict__.get("wp_key") != key:
                img = QImage(path)
                if img.isNull():
                    self.__dict__["wp_key"], self.__dict__["wp_img"] = key, None
                    return None
                img = img.scaled(w_, h_, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                img = img.copy((img.width() - w_) // 2, (img.height() - h_) // 2, w_, h_)
                self.__dict__["wp_key"], self.__dict__["wp_img"] = key, img
            return self.__dict__["wp_img"]

        TEX_BUDGET = 64 << 20  # кэш текстур 3D: не больше 64 МБ (раньше — до 90 картинок по ~4 МБ)

        def tex_image(self, sig, w_, h_, fn):
            from collections import OrderedDict
            cache = self.__dict__.get("texcache")
            if cache is None:
                cache = self.__dict__["texcache"] = OrderedDict()
                self.__dict__["texbytes"] = 0
            hit = cache.get(sig)
            if hit is not None:
                cache.move_to_end(sig)  # недавно нужная — в конец очереди на выброс
                return hit
            img = QImage(max(1, int(w_)), max(1, int(h_)), QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            p2 = QPainter(img); p2.setRenderHint(QPainter.Antialiasing)
            try:
                fn(p2, w_, h_)
            finally:
                p2.end()
            cache[sig] = img
            self.__dict__["texbytes"] += img.sizeInBytes()
            while self.__dict__["texbytes"] > self.TEX_BUDGET and len(cache) > 1:
                _, old = cache.popitem(last=False)  # давно не использованные (нажатые клавиши, прошлые минуты)
                self.__dict__["texbytes"] -= old.sizeInBytes()
            return img

        def tower(self, q, r):
            q.setPen(QPen(EDGE, 1.5)); q.setBrush(BODY_LO); q.drawRoundedRect(r, 6, 6)
            c = QPointF(r.center().x(), r.top() + r.height() * 0.32)
            if self.s["docked"]:
                g = QRadialGradient(c, 22); cg = QColor(RED); cg.setAlpha(120); g.setColorAt(0, cg)
                cg.setAlpha(0); g.setColorAt(1, cg); q.setPen(Qt.NoPen); q.setBrush(QBrush(g)); q.drawEllipse(c, 22, 22)
            q.setPen(QPen(PORT_EDGE, 2)); q.setBrush(HOLE); q.drawEllipse(c, 10, 10)
            q.setPen(QPen(RED if self.s["docked"] else QColor("#444"), 2))
            q.drawArc(QRectF(c.x() - 5, c.y() - 5, 10, 10), 120 * 16, 300 * 16)
            q.drawLine(QPointF(c.x(), c.y() - 7), QPointF(c.x(), c.y() - 1))
            k = QPointF(r.center().x(), r.top() + r.height() * 0.74)
            q.setPen(QPen(KEY_EDGE, 3)); q.setBrush(KEYC); q.drawEllipse(k, 11, 11)
            q.setPen(QPen(METAL, 2.5)); q.drawLine(QPointF(k.x() - 6, k.y()), QPointF(k.x() + 6, k.y()))

        def ibm_logo(self, q, x, y, h, colors=("#E2231A", "#2EA44F", "#1F70C1")):
            """Полосатый логотип IBM (8 полос), буквы — красная, зелёная, синяя. y — нижняя линия, h — высота букв."""
            f = QFont("Liberation Sans"); f.setPixelSize(int(h * 1.38)); f.setBold(True); f.setStretch(125)
            fm = QFontMetricsF(f)
            stripes = QPainterPath()
            bar = h / 15.0  # 8 полос и 7 зазоров: полоса чуть толще зазора
            top = y - h
            for i in range(8):
                stripes.addRect(QRectF(x - 2, top + i * bar * 2 - bar * 0.15, fm.horizontalAdvance("IBM") + 8, bar * 1.3))
            cx = x
            for ch, col in zip("IBM", colors):
                path = QPainterPath(); path.addText(QPointF(cx, y), f, ch)
                q.setPen(Qt.NoPen); q.setBrush(QColor(col)); q.drawPath(path.intersected(stripes))
                cx += fm.horizontalAdvance(ch) + h * 0.08
            return cx

        def brand_logo(self, q, x, y, size, text):
            if THEME.get("grad"):
                c1, c2 = (QColor(c) for c in THEME["grad"].split(","))
                f = QFont("Liberation Sans"); f.setPixelSize(int(size * 1.05)); f.setBold(True); f.setItalic(True)
                f.setLetterSpacing(QFont.AbsoluteSpacing, size * 0.12); f.setStretch(120)
                w = QFontMetricsF(f).horizontalAdvance(text)
                path = QPainterPath(); path.addText(QPointF(x, y - 4), f, text)
                g = QLinearGradient(QPointF(x, 0), QPointF(x + w, 0)); g.setColorAt(0, c1); g.setColorAt(1, c2)
                q.setPen(Qt.NoPen); q.setBrush(QBrush(g)); q.drawPath(path)
                return x + w
            """Надпись бренда для не-ThinkPad (напр. EliteBook): тонкий шрифт с разрядкой и акцентная черта."""
            f = QFont("Liberation Sans"); f.setPixelSize(int(size * 0.95)); f.setLetterSpacing(QFont.AbsoluteSpacing, size * 0.06)
            f.setWeight(QFont.Light)
            while QFontMetricsF(f).horizontalAdvance(text) > 165 and f.pixelSize() > 14:  # длинное название — мельче
                f.setPixelSize(f.pixelSize() - 1); f.setLetterSpacing(QFont.AbsoluteSpacing, f.pixelSize() * 0.04)
            q.setFont(f); q.setPen(TXT); q.drawText(QPointF(x, y - 4), text)
            w = QFontMetricsF(f).horizontalAdvance(text)
            q.setPen(Qt.NoPen); q.setBrush(RED); q.drawRect(QRectF(x, y + 2, w * 0.28, 2.5))
            return x + w

        def logo(self, q, x, y, size):
            brand = (self.s.get("laptop") or {}).get("brand")
            if brand and THEME["name"] not in ("ibm",) and brand != "ThinkPad":
                return self.brand_logo(q, x, y, size, brand)
            if THEME["name"] == "ibm":  # тема IBM: вместо ThinkPad — полосатый IBM в трёх цветах
                return self.ibm_logo(q, x, y - 4, size * 1.05)
            pm = self.logos.get("thinkpad") if self.dark() and THEME["name"] != "ibm" else None
            if pm:
                h = size * 1.55
                q.drawPixmap(QRectF(x, y - h * 0.86, pm.width() * h / pm.height(), h), pm, QRectF(pm.rect()))
                return x + pm.width() * h / pm.height()
            f = font(size, True, True); q.setFont(f); q.setPen(TXT)
            q.drawText(QPointF(x, y), "ThinkPad")
            fm = QFontMetricsF(f)
            xi = x + fm.horizontalAdvance("Th") + fm.horizontalAdvance("i") * 0.62 + size * 0.05
            if THEME["name"] == "ibm":  # как на ThinkPad времён IBM: красный, зелёный, синий квадратики
                sq = size * 0.11
                for i, col in enumerate(("#E2231A", "#2EA44F", "#1F70C1")):
                    q.setPen(Qt.NoPen); q.setBrush(QColor(col))
                    q.drawRect(QRectF(xi - sq * 1.6 + i * sq * 1.1, y - fm.ascent() * 0.86 - sq / 2, sq, sq))
            else:
                q.setPen(Qt.NoPen); q.setBrush(RED); q.drawEllipse(QPointF(xi, y - fm.ascent() * 0.80), size * 0.095, size * 0.095)
            return x + fm.horizontalAdvance("ThinkPad")

        def body(self, q, r, g):
            grad = QLinearGradient(r.topLeft(), r.bottomLeft())
            grad.setColorAt(0, BODY_HI); grad.setColorAt(0.12, BODY); grad.setColorAt(1, BODY_LO)
            q.setPen(QPen(EDGE, 1.5)); q.setBrush(QBrush(grad)); q.drawRoundedRect(r, 7, 7)
            q.setPen(QPen(QColor(255, 255, 255, 14), 1)); q.drawLine(r.left() + 8, r.top() + 1.5, r.right() - 8, r.top() + 1.5)
            if g.get("vents"):
                a, b = g["vents"]
                sn = self.s.get("sensors", {"temps": {}, "fans": []})
                if self.sensor_split:  # у каждой решётки свои датчики (что под ней стоит)
                    sn = sensors_pick(sn, g.get("sensors", {}))
                hot = max(sn["temps"].values(), default=0)
                k = min(1.0, max(0.0, (hot - 45) / 45))  # 45°C — тёмная, 90°C — раскалённая
                h0 = HOLE if BGC.lightness() > 150 else QColor(7, 7, 7)  # на светлой теме решётка светлая
                fill = QColor(int(h0.red() + (150 - h0.red()) * k), int(h0.green() + (18 - h0.green()) * k), int(h0.blue() + (14 - h0.blue()) * k))
                if BGC.lightness() > 150:
                    q.setPen(QPen(PORT_EDGE, 1))
                else:
                    q.setPen(Qt.NoPen)
                q.setBrush(fill)
                x0, x1 = r.left() + r.width() * a, r.left() + r.width() * b
                x = x0
                while x < x1 - 10:
                    q.drawRoundedRect(QRectF(x, r.center().y() - 12, 10, 24), 2, 2); x += 19
                lines = sensors_lines(sn) if (self.sensor_split or g["id"] == self.sensor_group) else []
                if lines:  # подпись под решёткой (своя у каждой или одна общая), сама решётка остаётся открытой
                    f = font(11)
                    fm = QFontMetricsF(f)
                    q.setFont(f)
                    for i, t in enumerate(lines):
                        q.setPen((QColor("#e0a0a3") if k > 0.5 else TXT) if i == 0 else DIM)
                        q.drawText(QRectF(x0, r.bottom() + 3 + i * 16, x1 - x0, 16), Qt.AlignCenter,
                                   fm.elidedText(t, Qt.ElideRight, x1 - x0))

        def key(self, q, k, top, bottom, led):
            q.setPen(QPen(KEY_EDGE, 1)); q.setBrush(KEYC); q.drawRoundedRect(k, 4, 4)
            q.setFont(font(10)); q.setPen(TXT); q.drawText(QRectF(k.left() + 6, k.top() + 3, k.width() - 6, 14), Qt.AlignLeft, top)
            q.setFont(font(9)); q.setPen(DIM); q.drawText(QRectF(k.left() + 6, k.bottom() - 15, k.width() - 6, 13), Qt.AlignLeft, bottom)
            c = QPointF(k.right() - 8, k.top() + 8)
            if led:
                g = QRadialGradient(c, 10); cg = QColor(LED_ON); cg.setAlpha(150)
                g.setColorAt(0, cg); cg.setAlpha(0); g.setColorAt(1, cg); q.setPen(Qt.NoPen); q.setBrush(QBrush(g)); q.drawEllipse(c, 10, 10)
            if led is not None:  # None — у клавиши свой индикатор (рисуется отдельно)
                q.setPen(Qt.NoPen); q.setBrush(LED_ON if led is True else LED_OFF)
                q.drawEllipse(c, 2.3, 2.3)

        def header_media(self, q, kx, cx, cy, maxw):
            """F1/F4 со светодиодами после логотипа; микрофоны и камера — по центру шапки, строка состояния под ними."""
            m = self.s.get("media") or {}
            keys = {"spk": "F1", "mic": "F4", "kbd": "Fn+Space", **((self.s.get("laptop") or {}).get("keys") or {})}
            self.key(q, QRectF(kx, cy - 17, 54, 34), "🔇", "" if keys["spk"] == "🔇" else keys["spk"], bool(m.get("spk_muted")))
            self.key(q, QRectF(kx + 62, cy - 17, 54, 34), "🎙", "" if keys["mic"] == "🎙" else keys["mic"], bool(m.get("mic_muted")))
            self.hkeys = {"spk": QRectF(kx, cy - 17, 54, 34), "mic": QRectF(kx + 62, cy - 17, 54, 34)}  # клик — как нажать клавишу
            if m.get("kbd") is not None:  # подсветка клавиатуры (Fn+Space): уровни полосками
                k = QRectF(kx + 124, cy - 17, 70, 34)
                self.hkeys["kbd"] = k
                self.key(q, k, "⌨", "" if keys["kbd"] == "⌨" else keys["kbd"], None)
                lvl, mx_ = m["kbd"], max(1, m["kbd_max"])
                for i in range(mx_):
                    on = i < lvl
                    q.setPen(Qt.NoPen); q.setBrush(LED_ON if on else LED_OFF)
                    q.drawRoundedRect(QRectF(k.right() - 10, k.top() + 5 + (mx_ - 1 - i) * 7, 5, 5), 1, 1)
            live = bool(m.get("mic_users")) and not m.get("mic_muted")
            for x in (cx - 56, cx + 56):
                if live:
                    g = QRadialGradient(QPointF(x, cy), 13); cg = QColor(RED); cg.setAlpha(150); g.setColorAt(0, cg)
                    cg.setAlpha(0); g.setColorAt(1, cg); q.setPen(Qt.NoPen); q.setBrush(QBrush(g)); q.drawEllipse(QPointF(x, cy), 13, 13)
                q.setPen(QPen(PORT_EDGE, 1)); q.setBrush(HOLE if BGC.lightness() < 150 else PIN); q.drawEllipse(QPointF(x, cy), 3, 3)
                if m.get("mic_muted"):
                    q.setPen(QPen(QColor("#8a8a8d"), 1.3)); q.drawLine(QPointF(x - 6, cy + 6), QPointF(x + 6, cy - 6))
            cam_on = bool(m.get("cam_users"))
            q.setPen(QPen(PORT_EDGE, 2)); q.setBrush(LENS); q.drawEllipse(QPointF(cx, cy), 13, 13)
            q.setBrush(BODY_LO); q.drawEllipse(QPointF(cx, cy), 8, 8)
            q.setPen(Qt.NoPen); q.setBrush(RED if m.get("cam_present") else QColor("#333")); q.drawEllipse(QPointF(cx, cy), 2.6, 2.6)
            lx = cx + 26
            if cam_on:
                g = QRadialGradient(QPointF(lx, cy), 12); cg = QColor("#ffffff"); cg.setAlpha(170); g.setColorAt(0, cg)
                cg.setAlpha(0); g.setColorAt(1, cg); q.setBrush(QBrush(g)); q.drawEllipse(QPointF(lx, cy), 12, 12)
            q.setBrush(QColor("#fafafa") if cam_on else LED_OFF); q.drawEllipse(QPointF(lx, cy), 2.4, 2.4)
            if not m:
                return
            mic = tr("muted") if m["mic_muted"] else (tr("recording", x=", ".join(dict.fromkeys(m["mic_users"]))) if m["mic_users"]
                                                      else f"{m['mic_vol']}%" if m["mic_vol"] is not None else tr("on"))
            cam = tr("cam_none") if not m["cam_present"] else (", ".join(m["cam_users"]) if m["cam_users"] else tr("cam_free"))
            spk = tr("muted") if m["spk_muted"] else (f"{m['spk_vol']}%" if m["spk_vol"] is not None else tr("on"))
            line = f"🎙 {mic}     📷 {cam}     🔊 {spk}"
            f = font(11, bold=live or cam_on)
            q.setFont(f); q.setPen(RED if live or cam_on else DIM)
            q.drawText(QRectF(cx - maxw / 2, cy + 20, maxw, 16), Qt.AlignCenter,
                       QFontMetricsF(f).elidedText(line, Qt.ElideRight, maxw))

        def paintEvent(self, ev):
            t0 = time.perf_counter()
            try:
                self._paint(ev)
            except Exception as e:  # ошибка в одном кадре не должна ломать окно навсегда
                import traceback
                msg = traceback.format_exc()
                if msg != self.__dict__.get("paint_err"):  # одну и ту же ошибку не печатаем каждый кадр
                    self.__dict__["paint_err"] = msg
                    print("dockwatch: paint error\n" + msg, file=sys.stderr)
                tb = e.__traceback__.tb_next  # кадр _paint: незавершённый QPainter мешает следующим кадрам
                for v_ in (tb.tb_frame.f_locals.values() if tb else ()):
                    if isinstance(v_, QPainter) and v_.isActive():
                        v_.end()
                del e, tb
            osd = getattr(self, "osd", None)
            if osd and time.monotonic() - osd[1] < 1.6:  # всплывашка поверх всего (смена DPI мыши)
                a_ = min(1.0, (1.6 - (time.monotonic() - osd[1])) / 0.4)
                q = QPainter(self); q.setRenderHint(QPainter.Antialiasing)
                f_ = font(20, bold=True); q.setFont(f_)
                tw_ = QFontMetricsF(f_).horizontalAdvance(osd[0]) + 40
                r_ = QRectF((self.width() - tw_) / 2, self.height() * 0.42, tw_, 48)
                q.setPen(Qt.NoPen); q.setBrush(QColor(10, 10, 12, int(220 * a_))); q.drawRoundedRect(r_, 14, 14)
                c_ = QColor(TXT); c_.setAlpha(int(255 * a_)); q.setPen(c_); q.drawText(r_, Qt.AlignCenter, osd[0]); q.end()
                QTimer.singleShot(40, self.update)
            if PERF:
                perf_log("paint", t0)

        def _paint(self, ev):
            q = QPainter(self)
            q.setRenderHint(QPainter.Antialiasing)
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            if self.bg is None or self.bg.size() != self.size():
                self.bg = texture(self.width(), self.height(), BGC)
            q.drawPixmap(0, 0, self.bg)
            # мягкое масштабирование: на большом экране чуть крупнее, но не во всю ширину (1920 px → ×1.3)
            ui = float(cfg_get("ui_scale", 1.0) or 1.0)
            self.scale = s = min(1.3, max(1.0, 1 + (self.width() / BASE_W - 1) * 0.4)) * ui
            q.scale(s, s)
            W, H = self.width() / s, self.height() / s
            if self.view3d:  # 3D — на всё окно, интерфейс рисуется поверх
                if cfg_get("mirror", False):
                    import threading
                    threading.Thread(target=mirror_screen, daemon=True).start()
                self.view_3d(q, 0, W, H)
                if not self.showcase:  # полупрозрачная подложка под шапкой и подвалом — текст читается поверх модели
                    for y0_, y1_ in ((0, 150), (H, H - 110)):
                        g_ = QLinearGradient(0, y0_, 0, y1_)
                        c0 = QColor(BGC); c0.setAlpha(205); c1 = QColor(BGC); c1.setAlpha(0)
                        g_.setColorAt(0, c0); g_.setColorAt(0.45, QColor(BGC.red(), BGC.green(), BGC.blue(), 120)); g_.setColorAt(1, c1)
                        q.fillRect(QRectF(0, min(y0_, y1_), W, abs(y1_ - y0_)), QBrush(g_))
                if self.showcase:  # витрина: только модель, без интерфейса
                    q.setFont(font(11)); q.setPen(QColor(DIM.red(), DIM.green(), DIM.blue(), 120))
                    q.drawText(QRectF(0, H - 26, W, 18), Qt.AlignCenter, tr("show_hint"))
                    q.end()
                    return
                if self.help_t and time.monotonic() > self.help_t:  # подсказка при первом входе в 3D
                    age = time.monotonic() - self.help_t
                    if age > 7:
                        self.help_t = None
                    else:
                        al = min(1.0, age * 2, (7 - age) / 1.0)
                        lines = tr("v3_help").split("|")
                        r_ = QRectF(W / 2 - 220, H / 2 - 20 - 18 * len(lines), 440, 40 + 36 * len(lines))
                        q.setOpacity(al); q.setPen(QPen(LED_ON, 1)); q.setBrush(QColor(10, 10, 12, 225)); q.drawRoundedRect(r_, 14, 14)
                        q.setFont(font(15)); q.setPen(TXT)
                        for i, t_ in enumerate(lines):
                            q.drawText(QRectF(r_.left(), r_.top() + 20 + i * 36, r_.width(), 30), Qt.AlignCenter, t_)
                        q.setOpacity(1.0)
            # header
            x_after = self.logo(q, 24, 52, 32)
            q.setFont(font(12, italic=True)); q.setPen(DIM)
            q.drawText(QPointF(26, 76), f"{dock_word(self.s)}  ·  "
                                        f"{tr('busy', n=self.s['busy'], m=self.s['total'])}"
                                        + (f"  ·  ⚠ {tr('dock_nopower')}" if self.s.get("dock_nopower") else ""))
            is_tp = (self.s.get("laptop") or {}).get("brand", "ThinkPad") == "ThinkPad" if self.s.get("laptop") else True
            lp = self.logos.get("lenovo") if self.dark() and THEME["name"] != "ibm" and is_tp else None
            if lp:
                q.drawPixmap(QRectF(W - 24 - 100, 22, 100, 100 * lp.height() / lp.width()), lp, QRectF(lp.rect()))
            else:  # название фирмы над батареей
                mk = maker_of(self.s.get("laptop"))
                if mk:
                    q.setFont(font(20, bold=True)); q.setPen(TXT)
                    q.drawText(QRectF(W - 284, 14, 260, 28), Qt.AlignRight | Qt.AlignVCenter, mk)
                    q.setPen(DIM)
            p = self.s["power"]
            if p["pct"]:
                txt = tr("bat_head", p=p["pct"], st=tr(p["status"]) if p["status"] else "")
                if p["watts"]:
                    txt += f" · {p['watts']} {tr('W')}"
                if self.s.get("bat_left"):  # от батареи: на сколько хватит
                    bl_ = int(self.s["bat_left"] * 60)
                    txt += " · ≈ " + (f"{bl_ // 60}:{bl_ % 60:02d}" if bl_ >= 60 else f"{bl_} {tr('min')}")
                q.setFont(font(12, italic=True))
                q.drawText(QRectF(W - 284, 46, 260, 20), Qt.AlignRight, txt)
                tw_ = QFontMetricsF(font(12, italic=True)).horizontalAdvance(txt)
                self.batbtn = QRectF(W - 24 - tw_ - 4, 44, tw_ + 8, 24)  # клик — окно «Батарея»
            b, n = self.s.get("battery") or {}, self.s.get("net") or {}
            extra = []
            if b.get("wear") is not None:
                extra.append(tr("bat_health", w=b["wear"], c=b.get("cycles") or "?"))
            if self.profile:
                extra.append(tr(self.profile))
            og, og_txt = self.s.get("outage"), ""
            if og:  # графік відключень: ближайшее или текущее — отдельной строкой цветом акцента
                now_ = time.time(); hm_ = lambda t: time.strftime("%H:%M", time.localtime(t))  # noqa: E731
                if og[0] <= now_:
                    og_txt = "⚡ " + tr("og_now", e=hm_(og[1]))
                elif og[0] - now_ < 20 * 3600:
                    og_txt = "⚡ " + tr("og_next", a=hm_(og[0]), b=hm_(og[1])) + (" ?" if og[2] == "maybe" else "")
            line2 = []
            if n.get("inet") in ("none", "limited", "portal"):  # сеть есть, а интернета нет
                line2.append("🌐 " + tr("no_inet" if n["inet"] != "portal" else "inet_portal"))
            if n.get("wifi"):
                line2.append(f"📶 {n['wifi'][0]} {n['wifi'][1]}%")
            for name, bat, *_ in n.get("bt", []):
                line2.append(f"ᛒ {name}" + (f" {bat}%" if bat is not None else ""))
            q.setFont(font(10)); q.setPen(DIM)
            if extra:
                q.drawText(QRectF(W - 324, 64, 300, 16), Qt.AlignRight, " · ".join(extra))
            if line2:
                q.drawText(QRectF(W - 324, 79, 300, 16), Qt.AlignRight,
                           QFontMetricsF(font(10)).elidedText("   ".join(line2), Qt.ElideRight, 300))
            if og_txt:  # слева от строки износа, чтобы не налезать на док под шапкой
                ew_ = QFontMetricsF(font(10)).horizontalAdvance(" · ".join(extra)) if extra else 0
                q.setFont(font(10, bold=True)); q.setPen(RED)
                q.drawText(QRectF(W - 24 - ew_ - 14 - 300, 64, 300, 16), Qt.AlignRight, og_txt)
            if any(g.get("bezel") for g in self.s["groups"]):
                left = max(x_after + 28, 190)
                self.header_media(q, left, W / 2, 38, min(W - 2 * (left + 130), 2 * (W - 300 - W / 2)))
            # bodies, row by row
            if not self.view3d:  # в 3D места портов уже посчитаны при отрисовке модели
                self.rects = {}
            self.grects = {}
            vg = [g["id"] for g in self.s["groups"] if g.get("vents")]
            self.sensor_group = vg[-1] if vg else None
            self.sensor_split = any(g.get("sensors") for g in self.s["groups"] if g.get("vents"))
            y = 98
            # корпуса во всю ширину, но тонкие (по высоте — впритык к разъёмам); на широком окне разъёмы крупнее
            CW, off = W, 0.0
            kz = min(1.45, max(1.0, W / BASE_W))
            if self.view3d:  # модель уже нарисована фоном — здесь только подписи поверх
                q.setFont(font(13, italic=True)); q.setPen(DIM)
                q.drawText(QPointF(28, y + 12), tr("v3d_title"))
                self.photobtn = None
                if self.xray and getattr(self, "has_photo", False):  # фото внутренностей вкл/выкл
                    self.photobtn = QRectF(186, y + 24, 120, 26)
                    on_ = cfg_get("xray_photo", True)
                    q.setPen(QPen(LED_ON if on_ else EDGE, 1.2)); q.setBrush(KEYC); q.drawRoundedRect(self.photobtn, 13, 13)
                    q.setFont(font(11, bold=on_)); q.setPen(TXT if on_ else DIM)
                    q.drawText(self.photobtn, Qt.AlignCenter, "🖼 " + tr("x_photo"))
                pc_ = bool(self.s.get("desktop"))
                self.showbtn = QRectF(26 + (0 if pc_ else 290 if self.photobtn else 160), y + 24, 130, 26)  # «витрина»
                q.setPen(QPen(EDGE, 1.2)); q.setBrush(KEYC); q.drawRoundedRect(self.showbtn, 13, 13)
                q.setFont(font(11)); q.setPen(DIM); q.drawText(self.showbtn, Qt.AlignCenter, "▶ " + tr("showcase"))
                self.xraybtn = None if pc_ else QRectF(26, y + 24, 150, 26)  # переключатель «рентгена» (у ПК его нет)
                if self.xraybtn is not None:
                    q.setPen(QPen(LED_ON if self.xray else EDGE, 1.2)); q.setBrush(KEYC)
                    q.drawRoundedRect(self.xraybtn, 13, 13)
                    q.setFont(font(11, bold=self.xray)); q.setPen(TXT if self.xray else DIM)
                    q.drawText(self.xraybtn, Qt.AlignCenter, "◎ " + tr("xray"))
                q.setFont(font(11))
                q.drawText(QRectF(24, H - 104, W - 280, 18), Qt.AlignLeft, tr("v3d_hint_pc" if pc_ else "v3d_hint"))
                y = H - 80
            elif self.topview:
                # вид сверху ужимается по высоте, чтобы под ним поместились списки и не залезть на подвал
                y = self.top_view(q, y, W, max(0.6, min(1.5, (H - y - 96) / 470)))
            for row in ([] if (self.topview or self.view3d) else rows_of([g for g in self.s["groups"] if not g.get("bezel")])):
                row_h1 = 22 + 30 * kz  # высота одного ряда разъёмов в многорядной группе (задняя панель материнки)
                h = max([26 + 32 * kz] + [row_h1 * g["rows"] + 8 for g in row if g.get("rows", 1) > 1])
                tower_w = 84 * (1 + (kz - 1) * 0.5) if any(g.get("tower") for g in row) else 0
                gap = 14
                avail = CW - 48 - tower_w - gap * (len(row) - 1)
                x = off + 24.0
                wsum = sum(g.get("w", 1.0) for g in row)
                for g in row:
                    gw = avail * g.get("w", 1.0) / max(1.0, wsum)  # несколько профилей в одном ряду — делим ширину
                    q.setFont(font(13, italic=True)); q.setPen(DIM); q.drawText(QPointF(x + 4, y + 12), g["title"])
                    if g.get("compat"):  # «не проверено» рядом с заголовком
                        tw = QFontMetricsF(font(13, italic=True)).horizontalAdvance(g["title"])
                        f = font(11); q.setFont(f); q.setPen(QColor("#e0a040"))
                        q.drawText(QRectF(x + tw + 16, y, gw - tw - 20, 16), Qt.AlignLeft | Qt.AlignVCenter,
                                   QFontMetricsF(f).elidedText(g["compat"], Qt.ElideRight, gw - tw - 20))
                    r = QRectF(x, y + 20, gw, h)
                    self.grects[g["id"]] = (r, g.get("owner"))
                    self.body(q, r, g)
                    multi = g.get("rows", 1) > 1
                    for pt in self.s["ports"].values():
                        if pt["g"] != g["id"]:
                            continue
                        cx, cy = r.left() + r.width() * pt["x"], r.center().y() + 3
                        if multi:  # стопки разъёмов, как на настоящей задней панели: y — номер ряда (может быть дробным)
                            cy = r.top() + 4 + row_h1 * (pt.get("y", 0) + 0.5) - 5 * kz
                        busy = pt["busy"]
                        self.connector(q, pt["kind"], QPointF(cx, cy), busy, kz * (0.82 if multi else 1), pt["id"])
                        if multi:
                            if busy and self.plug_anim and pt["id"] in self.lit:
                                self.plug(q, QPointF(cx, cy), kz, time.monotonic() - self.lit[pt["id"]], pt["kind"])
                            q.setFont(font(9, bold=busy)); q.setPen(accent(pt["kind"]) if busy else DIM)
                            q.drawText(QRectF(cx - 46, cy + 11 * kz, 92, 13), Qt.AlignCenter, pt["label"])
                            self.rects[pt["id"]] = QRectF(cx - 32 * kz, cy - row_h1 / 2, 64 * kz, row_h1)
                            continue
                        if busy and self.plug_anim and pt["id"] in self.lit:
                            self.plug(q, QPointF(cx, cy), kz, time.monotonic() - self.lit[pt["id"]], pt["kind"])
                        q.setFont(font(10)); q.setPen(INK)
                        q.drawText(QRectF(cx - 40, r.top() + 3, 80, 14), Qt.AlignCenter, pt.get("mark", ""))
                        q.setFont(font(11, bold=busy)); q.setPen(accent(pt["kind"]) if busy else DIM)
                        q.drawText(QRectF(cx - 50, r.bottom() + 3, 100, 16), Qt.AlignCenter, pt["label"])
                        st = next((x for x in pt["stats"] if x), "")
                        if st and self.s["show_stats"]:
                            short = st.split(" · ")[-1] if len(st) > 18 else st
                            fm_ = QFontMetricsF(font(9))
                            if fm_.horizontalAdvance(short) > 116:  # «USB-C PD ≤ 65 W (20 V × 3.25 A)» — без подробностей в скобках
                                short = fm_.elidedText(re.sub(r"\s*\(.*?\)", "", short), Qt.ElideRight, 116)
                            q.setFont(font(9)); q.setPen(STATC)
                            q.drawText(QRectF(cx - 60, r.bottom() + 18, 120, 14), Qt.AlignCenter, short)
                        self.rects[pt["id"]] = QRectF(cx - 36 * kz, r.top(), 72 * kz, r.height() + 20)
                        if pt["id"] == getattr(self, "hover_port", None) and not self.editing:  # порт под курсором
                            hc = QColor(accent(pt["kind"]) if busy else DIM); hc.setAlpha(70)
                            q.setPen(QPen(hc, 1.2)); q.setBrush(Qt.NoBrush)
                            q.drawRoundedRect(self.rects[pt["id"]].adjusted(2, 2, -2, 18), 8, 8)
                    if g.get("tower"):
                        self.tower(q, QRectF(off + CW - 24 - tower_w + 8, y + 2, tower_w - 8, h + 18))
                    x += gw + gap
                y += h + (34 if all(g.get("bezel") for g in row) else
                          64 if self.s["show_stats"] or any(g.get("vents") for g in row) else 52)
            if self.editing:  # подсказка и пунктир вокруг корпусов
                q.setPen(QPen(RED, 1.2, Qt.DashLine)); q.setBrush(Qt.NoBrush)
                for r, _ in self.grects.values():
                    q.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 9, 9)
                q.setFont(font(12, italic=True)); q.setPen(RED)
                q.drawText(QRectF(24, y - 30, W - 48, 18), Qt.AlignLeft, tr("edit_hint"))
            if self.ask and not self.cal:  # «куда вставили?» — светятся все возможные порты
                a_ = 0.5 + 0.5 * math.sin(time.monotonic() * 5)
                c_ = QColor(LED_ON); c_.setAlphaF(0.3 + 0.5 * a_)
                for pid in self.ask["cands"]:
                    rr = self.rects.get(pid)
                    if rr is not None:
                        q.setPen(QPen(c_, 3)); q.setBrush(Qt.NoBrush)
                        q.drawRoundedRect(rr if (self.topview or self.view3d) else rr.adjusted(-3, -3, 3, -14), 8, 8)
                q.setFont(font(12, bold=True)); q.setPen(LED_ON)
                q.drawText(QRectF(24, H - 66, W - 200, 18), Qt.AlignLeft, tr("ask_banner", x=self.ask["label"]))
                q.setFont(font(11)); q.setPen(DIM)
                q.drawText(QRectF(24, H - 86, W - 200, 18), Qt.AlignLeft, tr("ask_hint"))
            if self.cal and self.cal["i"] < len(self.cal["queue"]):  # калибровка: подсветить порт и подсказка
                pid = self.cal["queue"][self.cal["i"]]
                rr = self.rects.get(pid)
                if rr is not None:
                    a = 0.5 + 0.5 * math.sin(time.monotonic() * 5)
                    c = QColor(LED_ON); c.setAlphaF(0.35 + 0.5 * a)
                    q.setPen(QPen(c, 3)); q.setBrush(Qt.NoBrush); q.drawRoundedRect(rr.adjusted(-3, -3, 3, -14), 8, 8)
                q.setFont(font(12, bold=True)); q.setPen(LED_ON)
                lab = self.s["ports"].get(pid, {}).get("label", pid)
                q.drawText(QRectF(24, H - 66, W - 110, 18), Qt.AlignLeft,
                           tr("cal_banner", i=self.cal["i"] + 1, n=len(self.cal["queue"]), p=lab))
                q.setFont(font(11)); q.setPen(DIM)
                hint = tr("cal_hint_wait") if time.monotonic() - self.cal.get("t0", time.monotonic()) > 12 else tr("cal_hint")
                q.drawText(QRectF(24, H - 86, W - 110, 18), Qt.AlignLeft, hint)
            # connected / events — в той же центральной колонке, что и схема
            if not (self.topview or self.view3d):  # в виде сверху и 3D списки — во всплывающих окнах
                q.save(); q.translate(off, 0); W_full, W = W, CW
                q.setFont(font(14, bold=True)); q.setPen(TXT); q.drawText(QPointF(28, y + 6), tr("connected"))
                q.setFont(font(13))
                yy = y + 28
                rows = [(pt["label"], it, st, accent(pt["kind"])) for pt in self.s["ports"].values() for it, st in zip(pt["items"], pt["stats"])]
                pid_of = {(pt["label"], pt["items"][0]): pt["id"] for pt in self.s["ports"].values() if pt["items"]}
                rows += [("?", it, st, QColor("#c9a227")) for it, st in zip(self.s["loose"], self.s["loose_stats"])]
                if self.s.get("dock_hidden"):
                    rows.append(("—", tr("dock_hidden"), "", DIM))
                if not rows:
                    q.setPen(DIM); q.drawText(QPointF(40, yy), tr("nothing")); yy += 20
                ex = W * 0.60
                colw = ex - 150 - 20  # текст списка не должен залезать на колонку «События»
                self.row_rects = []  # клик по строке — порт на схеме мигнёт
                for lab, it, st, col in rows:
                    if pid_of.get((lab, it)):
                        self.row_rects.append((QRectF(off + 28, yy - 15, colw + 120, 20), pid_of[(lab, it)]))
                    if yy > H - 100 - (16 if st else 0):  # не заезжать на подвал и кнопки
                        break
                    q.setPen(Qt.NoPen); q.setBrush(col); q.drawEllipse(QPointF(36, yy - 4), 3.5, 3.5)
                    q.setFont(font(13)); q.setPen(col); q.drawText(QPointF(48, yy), lab)
                    fm = QFontMetricsF(font(13))
                    q.setPen(TXT); q.drawText(QPointF(140, yy), fm.elidedText(it, Qt.ElideRight, colw))
                    if st:  # потребление/нагрузка — отдельной строкой под устройством
                        yy += 16
                        q.setFont(font(11)); q.setPen(STATC)
                        fm11 = QFontMetricsF(font(11))
                        st_e = fm11.elidedText(st, Qt.ElideRight, colw - 90)
                        q.drawText(QPointF(150, yy), st_e)
                        hist = self.hist.get(pid_of.get((lab, it)))
                        if hist and max(hist) > 0:  # мини-график скорости за последнюю минуту
                            gx, gw_, gh = 158 + fm11.horizontalAdvance(st_e), 70, 12
                            mx_ = max(hist)
                            path = QPainterPath()
                            for i, v in enumerate(hist):
                                px_, py_ = gx + gw_ * i / max(1, len(hist) - 1), yy - gh * v / mx_
                                path.lineTo(px_, py_) if i else path.moveTo(px_, py_)
                            q.setPen(QPen(QColor("#d0464c"), 1.2)); q.setBrush(Qt.NoBrush); q.drawPath(path)
                    yy += 21
                q.setFont(font(14, bold=True)); q.setPen(TXT); q.drawText(QPointF(ex, y + 6), tr("events"))
                q.setFont(font(12)); q.setPen(DIM)
                efm = QFontMetricsF(font(12))
                per_ = self.periph_list()
                n_ev = 12 if not per_ else max(3, 12 - len(per_) - 3)
                ey_ = y + 28
                for i, e in enumerate(self.log[:n_ev] or [tr("quiet")]):
                    if y + 28 + i * 19 > H - 100:
                        break
                    q.drawText(QPointF(ex + 8, y + 28 + i * 19), efm.elidedText(e, Qt.ElideRight, W - ex - 32))
                    ey_ = y + 28 + i * 19
                self.periph_rects = []
                if per_ and ey_ + 70 < H - 100:  # периферия: мышь, клавиатура, наушники — с зарядом; клик по мыши — её настройки
                    py2 = ey_ + 34
                    q.setFont(font(14, bold=True)); q.setPen(TXT); q.drawText(QPointF(ex, py2), tr("periph"))
                    py2 += 22
                    for kind_, name_, bat_, act_ in per_:
                        if py2 > H - 100:
                            break
                        icon_ = {"mouse": "🖱", "keyboard": "⌨", "headset": "🎧", "gamepad": "🎮"}.get(kind_, "•")
                        q.setFont(font(12)); q.setPen(TXT)
                        bw_ = 64 if bat_ is not None else 0
                        q.drawText(QPointF(ex + 8, py2), efm.elidedText(f"{icon_}  {name_}", Qt.ElideRight, W - ex - 40 - bw_ - 34))
                        if bat_ is not None:
                            bx_ = W - 28 - bw_ - 30
                            colb = QColor("#3fb950") if bat_ > 40 else QColor("#d29922") if bat_ > 15 else QColor("#f85149")
                            q.setPen(Qt.NoPen); q.setBrush(QColor(DIM.red(), DIM.green(), DIM.blue(), 60))
                            q.drawRoundedRect(QRectF(bx_, py2 - 8, bw_, 6), 3, 3)
                            q.setBrush(colb); q.drawRoundedRect(QRectF(bx_, py2 - 8, max(4, bw_ * bat_ / 100), 6), 3, 3)
                            q.setFont(font(11)); q.setPen(DIM); q.drawText(QRectF(bx_ + bw_ + 4, py2 - 12, 34, 14), Qt.AlignLeft, f"{bat_}%")
                        if act_:
                            self.periph_rects.append((QRectF(ex + off, py2 - 15, W - ex - 24, 20), act_))
                        py2 += 20
                self.log_seen = len(self.log)  # в обычном виде события и так на экране
                q.restore(); W = W_full
            # footer like the wallpaper: IBM — red line — Technologies and Design
            fy = H - 24
            is_tp = (self.s.get("laptop") or {}).get("brand", "ThinkPad") == "ThinkPad" if self.s.get("laptop") else True
            ib = self.logos.get("ibm") if self.dark() and THEME["name"] != "ibm" and is_tp else None
            if THEME["name"] == "ibm":
                self.ibm_logo(q, 26, fy + 8, 16, (LINEC.name(),) * 3)
                ib = True
            elif ib:
                q.drawPixmap(QRectF(26, fy - 11, ib.width() * 22 / ib.height(), 22), ib, QRectF(ib.rect()))
            q.setPen(QPen(LINEC, 1))
            q.drawLine(QPointF(78 if ib else 26, fy), QPointF(W - 230, fy)); q.drawLine(QPointF(W - 230, fy), QPointF(W - 230, fy - 14))
            q.setFont(font(12, italic=True)); q.setPen(TXT)
            q.drawText(QRectF(W - 222, fy - 16, 210, 18), Qt.AlignLeft,
                       (self.s.get("laptop") or {}).get("footer") or "Technologies and Design")
            # кнопка настроек справа снизу
            self.gear = QRectF(W - 58, fy - 60, 34, 34)
            fl = self.flash[0] if time.monotonic() - self.flash[1] < 0.2 else None
            q.setPen(QPen(RED if fl == "gear" else EDGE, 1.2)); q.setBrush(KEYC.darker(140) if fl == "gear" else KEYC)
            q.drawRoundedRect(self.gear.translated(0, 1) if fl == "gear" else self.gear, 7, 7)
            f_ = font(19); q.setFont(f_); q.setPen(TXT if self.gear_hover else DIM)
            q.drawText(self.gear, Qt.AlignCenter, "⚙")
            # кнопка «вид сверху»: значок — ноутбук сверху
            pc_off = -10000 if self.s.get("desktop") else 0  # у ПК нет вида сверху (3D есть — корпус)
            if pc_off and self.topview:
                self.topview = False
            self.topbtn = QRectF(W - 100 + pc_off, fy - 60, 34, 34)
            q.setPen(QPen(RED if fl == "top" else LED_ON if self.topview else EDGE, 1.2))
            q.setBrush(KEYC.darker(140) if fl == "top" else KEYC)
            q.drawRoundedRect(self.topbtn.translated(0, 1) if fl == "top" else self.topbtn, 7, 7)
            ic = self.topbtn.adjusted(9, 9, -9, -9)
            q.setPen(QPen(TXT if (self.top_hover or self.topview) else DIM, 1.4)); q.setBrush(Qt.NoBrush)
            q.drawRoundedRect(ic, 2, 2)
            q.drawRect(QRectF(ic.left() + 3, ic.top() + 3, ic.width() - 6, ic.height() * 0.4))
            q.drawRect(QRectF(ic.center().x() - 3, ic.bottom() - 6, 6, 4))
            # кнопка «События»: значок — список, красная метка с числом новых
            # кнопка «3D»: значок — куб
            sh_ = 42 if pc_off else 0  # у ПК нет кнопки «сверху» — остальные сдвигаются на её место
            self.v3btn = QRectF(W - 142 + sh_, fy - 60, 34, 34)
            q.setPen(QPen(RED if fl == "3d" else LED_ON if self.view3d else EDGE, 1.2))
            q.setBrush(KEYC.darker(140) if fl == "3d" else KEYC)
            q.drawRoundedRect(self.v3btn.translated(0, 1) if fl == "3d" else self.v3btn, 7, 7)
            q.setPen(QPen(TXT if (self.v3_hover or self.view3d) else DIM, 1.3)); q.setBrush(Qt.NoBrush)
            cc = self.v3btn.center()
            q.drawPolygon(QPolygonF([QPointF(cc.x(), cc.y() - 9), QPointF(cc.x() + 8, cc.y() - 4.5), QPointF(cc.x() + 8, cc.y() + 4.5),
                                     QPointF(cc.x(), cc.y() + 9), QPointF(cc.x() - 8, cc.y() + 4.5), QPointF(cc.x() - 8, cc.y() - 4.5)]))
            q.drawLine(QPointF(cc.x() - 8, cc.y() - 4.5), cc); q.drawLine(QPointF(cc.x() + 8, cc.y() - 4.5), cc); q.drawLine(cc, QPointF(cc.x(), cc.y() + 9))
            compact = self.topview or self.view3d
            self.evbtn = QRectF(W - 184 + sh_, fy - 60, 34, 34) if compact else None
            self.devbtn = QRectF(W - 226 + sh_, fy - 60, 34, 34) if compact else None
            # кнопка меню (то же, что правый клик / трей): всё, что умеет программа
            self.menubtn = QRectF(((W - 268) if compact else (W - 184)) + sh_, fy - 60, 34, 34)
            mh_ = getattr(self, "menu_hover", False)
            q.setPen(QPen(RED if fl == "menu" else EDGE, 1.2)); q.setBrush(KEYC.darker(140) if fl == "menu" else KEYC)
            q.drawRoundedRect(self.menubtn.translated(0, 1) if fl == "menu" else self.menubtn, 7, 7)
            q.setPen(Qt.NoPen); q.setBrush(TXT if mh_ else DIM)  # «⋮» — три точки, чтобы не путать со списком событий
            for i in range(3):
                q.drawEllipse(QPointF(self.menubtn.center().x(), self.menubtn.top() + 10 + i * 7), 1.9, 1.9)
            if compact:  # в виде сверху и 3D: кнопки «Подключено» и «События»
                q.setPen(QPen(RED if fl == "ev" else EDGE, 1.2)); q.setBrush(KEYC.darker(140) if fl == "ev" else KEYC)
                q.drawRoundedRect(self.evbtn.translated(0, 1) if fl == "ev" else self.evbtn, 7, 7)
                q.setPen(QPen(TXT if self.ev_hover else DIM, 1.6, Qt.SolidLine, Qt.RoundCap))
                for i in range(3):
                    yl = self.evbtn.top() + 11 + i * 6
                    q.drawPoint(QPointF(self.evbtn.left() + 10, yl)); q.drawLine(QPointF(self.evbtn.left() + 14, yl), QPointF(self.evbtn.right() - 9, yl))
                new_ = len(self.log) - self.log_seen
                if new_ > 0:
                    q.setPen(Qt.NoPen); q.setBrush(RED); q.drawEllipse(QPointF(self.evbtn.right() - 3, self.evbtn.top() + 3), 8, 8)
                    q.setFont(font(9, bold=True)); q.setPen(QColor("white"))
                    q.drawText(QRectF(self.evbtn.right() - 11, self.evbtn.top() - 5, 16, 16), Qt.AlignCenter, str(min(new_, 99)))
                # «Подключено»: значок — штекер, число занятых портов
                q.setPen(QPen(RED if fl == "dev" else EDGE, 1.2)); q.setBrush(KEYC.darker(140) if fl == "dev" else KEYC)
                q.drawRoundedRect(self.devbtn.translated(0, 1) if fl == "dev" else self.devbtn, 7, 7)
                q.setPen(QPen(TXT if self.dev_hover else DIM, 1.5, Qt.SolidLine, Qt.RoundCap)); q.setBrush(Qt.NoBrush)
                b_ = self.devbtn
                q.drawRoundedRect(QRectF(b_.center().x() - 5, b_.top() + 12, 10, 9), 2, 2)
                q.drawLine(QPointF(b_.center().x() - 2.5, b_.top() + 8), QPointF(b_.center().x() - 2.5, b_.top() + 12))
                q.drawLine(QPointF(b_.center().x() + 2.5, b_.top() + 8), QPointF(b_.center().x() + 2.5, b_.top() + 12))
                q.drawLine(QPointF(b_.center().x(), b_.top() + 21), QPointF(b_.center().x(), b_.bottom() - 7))
                if self.s["busy"]:
                    q.setPen(Qt.NoPen); q.setBrush(LED_ON.darker(130)); q.drawEllipse(QPointF(b_.right() - 3, b_.top() + 3), 8, 8)
                    q.setFont(font(9, bold=True)); q.setPen(BGC)
                    q.drawText(QRectF(b_.right() - 11, b_.top() - 5, 16, 16), Qt.AlignCenter, str(self.s["busy"]))
            o = self.s.get("os") or {}
            if o:  # система: логотип дистрибутива + название, ядро, рабочий стол
                if not hasattr(self, "os_icon"):
                    ic = QIcon.fromTheme(o["logo"]) if o["logo"] else QIcon()
                    if ic.isNull() and o["logo_path"]:
                        ic = QIcon(o["logo_path"])
                    if ic.isNull():
                        ic = QIcon.fromTheme("distributor-logo")
                    self.os_icon = None if ic.isNull() else ic.pixmap(64, 64)
                txt = f"{o['name']} {o['version']}".rstrip() + f"  ·  {o['kernel']}" + (f"  ·  {o['desktop']}" if o["desktop"] else "")
                q.setFont(font(11)); fm = QFontMetricsF(font(11))
                tw = fm.horizontalAdvance(txt)
                x0 = (W - tw) / 2 + 12
                if self.os_icon is not None:
                    q.drawPixmap(QRectF(x0 - 24, fy - 23, 18, 18), self.os_icon, QRectF(self.os_icon.rect()))
                q.setPen(DIM); q.drawText(QPointF(x0, fy - 9), txt)
            q.end()

        def contextMenuEvent(self, e):
            m = QMenu(self)
            pos = e.pos() / self.scale
            hit = next((k for k, r in self.rects.items() if r.contains(pos)), None)
            if self.editing:
                if hit:
                    pt = self.s["ports"][hit]
                    m.addSection(pt["label"] or hit)
                    sub = m.addMenu(tr("e_kind"))
                    for k in self.KINDS_EDIT:
                        a = sub.addAction(k); a.setCheckable(True); a.setChecked(k == pt["kind"])
                        a.triggered.connect(lambda _=False, k_=k: self.edit_port(hit, kind=k_))

                    def ren():
                        t, ok = QInputDialog.getText(self, "dockwatch", tr("e_label"), text=pt["label"])
                        if ok:
                            self.edit_port(hit, label=t.strip() or pt["label"])
                    m.addAction(tr("rename_port"), ren)

                    def delete():
                        prof = self.edit_prof(pt["owner"])
                        prof["ports"] = [p_ for p_ in prof.get("ports", []) if p_["id"] != hit]
                        self.edit_save(pt["owner"]); self.s["ports"].pop(hit, None); self.rects.pop(hit, None); self.update()
                    m.addAction(tr("e_del"), delete)
                else:
                    gid = self.group_at(pos)
                    if gid:
                        r, owner = self.grects[gid]
                        x = round(min(0.98, max(0.02, (pos.x() - r.left()) / r.width())), 3)
                        sub = m.addMenu(tr("e_add"))
                        for k in self.KINDS_EDIT:
                            def add(_=False, k_=k):
                                prof = self.edit_prof(owner)
                                ids = {p_["id"] for p_ in prof.get("ports", [])}
                                n = 1
                                while f"{k_}_{n}" in ids:
                                    n += 1
                                prof.setdefault("ports", []).append({"id": f"{k_}_{n}", "kind": k_, "g": gid, "x": x, "mark": "",
                                                                      "label": k_.upper() if len(k_) <= 4 else k_})
                                self.edit_save(owner); self.s = snapshot(); self.update()
                            sub.addAction(k, add)
                m.addSeparator()
                m.addAction(tr("m_edit_done"), lambda: toggle_edit(False))
                m.exec(e.globalPos())
                return
            disks = list(dict.fromkeys(self.s["ports"][hit]["disks"])) if hit else []
            if hit:
                pt = self.s["ports"][hit]
                m.addSection(pt["label"])
                if disks:
                    m.addAction(tr("open_files"), lambda: [open_disk(d) for d in disks])
                    m.addAction(tr("eject"), lambda: do_eject(pt["label"], disks))
                    m.addAction(tr("m_speed"), lambda: run_speed_test(pt["label"], disks[0]))
                if pt.get("conns"):  # монитор: яркость по DDC/CI
                    bus = next((ddc_buses().get(c) for c in pt["conns"] if ddc_buses().get(c)), None)
                    if bus:
                        sub = m.addMenu(tr("m_bright"))
                        cur = ddc_brightness(bus)
                        for v in (0, 25, 50, 75, 100):
                            a = sub.addAction(f"{v}%" + ("  ◀" if cur is not None and abs(cur - v) < 13 else ""))
                            a.triggered.connect(lambda _=False, b=bus, v_=v: ddc_brightness(b, v_))
                    else:
                        a = m.addAction(tr("bright_na")); a.setEnabled(False)
                if any(":".join(dk.split(":")[:2]) in ("258a:002f", "258a:002e") for dk in pt.get("devkeys", [])):
                    m.addAction(tr("m_mouse"), mouse_window)  # мышь SinoWealth: заряд, DPI, частота
                for dk in dict.fromkeys(pt.get("devkeys", [])):
                    m.addAction(tr("rename_dev") + f"  ({load_config()['seen'].get(dk, dk)})", lambda d=dk: rename("names", d))
                m.addAction(tr("rename_port"), lambda p_=hit: rename("labels", p_))
                m.addSeparator()
            populate(m, in_window=True)
            m.exec(e.globalPos())

        # ---------- редактор схемы
        KINDS_EDIT = ["usb", "usbc", "hdmi", "dp", "minidp", "microhdmi", "vga", "dvi", "ps2", "firewire", "rj45", "audio", "barrel", "dc",
                      "sdslot", "card", "smartcard", "sim", "dockport", "sidedock", "led"]

        def edit_prof(self, owner):
            return self.s["laptop"] if owner == "laptop" else self.s["dock"]

        def edit_save(self, owner):
            kind = "laptops" if owner == "laptop" else "docks"
            prof = self.edit_prof(owner)
            if not prof:
                return
            was_auto = bool(prof.get("auto"))
            new_id = save_user_profile(kind, prof)
            c = load_config()
            key = "laptop_choice" if owner == "laptop" else "dock_choice"
            if was_auto or c.get(key) not in ("auto", None, ""):  # автосхема стала своим профилем — выбираем его
                c[key] = new_id
                save_config(c)
            prof["id"] = new_id
            prof.pop("auto", None)
            prof["user"] = True

        def group_at(self, pos):
            return next((gid for gid, (r, _) in self.grects.items() if r.adjusted(-6, -24, 6, 24).contains(pos)), None)

        def focusOutEvent(self, e):
            self.kb_down.clear(); self.update()
            super().focusOutEvent(e)

        def kb_code(self, e):
            sc = e.nativeScanCode()
            if IS_WIN:  # на Windows — скан-коды набора 1, для основных клавиш совпадают с evdev
                return (sc & 0xFF) or None
            return sc - 8 if sc > 8 else None  # xkb-код = evdev + 8

        def keyReleaseEvent(self, e):
            if (self.topview or self.view3d) and not e.isAutoRepeat():
                c = self.kb_code(e)
                if c is not None:
                    self.kb_down.discard(c); self.kb_up[c] = time.monotonic(); self.update()
            super().keyReleaseEvent(e)

        def keyPressEvent(self, e):
            if self.ask and e.key() == Qt.Key_Escape:
                ask_dismiss()
                return
            kc = self.kb_code(e)
            # горячие клавиши (физические коды — работают и на кириллице): Ctrl+, настройки, Ctrl+D устройства,
            # Ctrl+E события, Ctrl+S картинка, Ctrl+B батарея, Ctrl+M мышь, F5 — обновить сейчас
            if not self.cal and not e.isAutoRepeat():
                ctrl = bool(e.modifiers() & Qt.ControlModifier)
                act = {51: settings, 32: self.show_devices, 18: self.show_events, 31: self.save_picture,
                       48: battery_window, 50: mouse_window, 37: command_palette}.get(kc) if ctrl else None  # Ctrl+B батарея, Ctrl+M мышь, Ctrl+K всё
                if e.key() == Qt.Key_F5:
                    act = tick
                if e.key() in (Qt.Key_F1, Qt.Key_Question):  # шпаргалка по клавишам
                    act = lambda: QMessageBox.information(self, "DockWatch", tr("keys_help"))
                if act:
                    act()
                    return
            if self.showcase:  # витрина: S — картинка, Esc — выход
                if kc == 31:
                    self.save_picture()
                elif e.key() == Qt.Key_Escape:
                    self.showcase = False; self.update()
                return
            if not self.cal and not e.isAutoRepeat() and kc in (2, 3, 4):  # 1/2/3 — обычный вид, сверху, 3D (любая раскладка)
                self.set_view({2: "normal", 3: "top", 4: "3d"}[kc])
            if e.key() == Qt.Key_Escape and (self.view3d or self.topview) and not self.cal:
                self.set_view("normal")
                return
            if self.view3d and self.kb_code(e) == 45 and not e.isAutoRepeat():  # X на любой раскладке
                self.xray = not self.xray; self.update()
            if (self.topview or self.view3d) and not self.cal:
                c = self.kb_code(e)
                if c is not None and not e.isAutoRepeat():
                    self.kb_down.add(c); self.update()
                return
            if self.cal and e.key() == Qt.Key_Escape:
                cal_stop()
                return
            if self.cal and e.key() in (Qt.Key_Space, Qt.Key_Right, Qt.Key_S):
                cal_next()
                return
            super().keyPressEvent(e)

        def periph_list(self):
            """[(вид, имя, заряд|None, действие|None)]: USB-периферия и Bluetooth-устройства с зарядом, без повторов."""
            out, seen_ = [], set()
            for p_ in self.s.get("periph", []):
                nm = p_["name"]
                act_ = "mouse" if p_["kind"] == "mouse" and self.s.get("sw_mouse") else None
                if act_ == "mouse" and p_.get("bat") is not None:
                    est_ = ttl_cache("mouse_est", 300, mouse_estimate)  # «≈ 8 дн.» — на сколько хватит заряда
                    if est_:
                        nm += " · " + tr("mouse_days", n=max(1, round(est_)))
                if (p_["kind"], nm) not in seen_:
                    seen_.add((p_["kind"], nm)); out.append((p_["kind"], nm, p_.get("bat"), act_))
            for name_, bat_, ic in (self.s.get("net") or {}).get("bt", []):
                kd = "headset" if "audio" in ic or "headset" in ic or "headphone" in ic else "mouse" if "mouse" in ic else \
                     "keyboard" if "keyboard" in ic else "gamepad" if "joystick" in ic or "gaming" in ic else "bt"
                out.append((kd, name_, bat_, "audio" if kd == "headset" and not IS_WIN else None))
            return out[:6]

        def mousePressEvent(self, e):
            pos = e.position() / self.scale
            if e.button() == Qt.LeftButton and not (self.view3d or self.topview or self.editing):
                rp_ = next((p_ for r_, p_ in getattr(self, "row_rects", []) if r_.contains(pos)), None)
                if rp_:  # где этот разъём? — подсветить его на схеме
                    self.lit[rp_] = time.monotonic(); self.update()
                    return
                hit_ = next((a_ for r_, a_ in getattr(self, "periph_rects", []) if r_.contains(pos)), None)
                if hit_ == "mouse":
                    mouse_window()
                    return
                if hit_ == "audio":  # наушники: куда выводить звук
                    m_ = QMenu(self); m_.addSection(tr("audio_out"))
                    for nm_, desc_, cur_ in audio_outputs():
                        a_ = m_.addAction(desc_); a_.setCheckable(True); a_.setChecked(cur_)
                        a_.triggered.connect(lambda _=False, n_=nm_: (set_audio_output(n_), refresh_ev.set()))
                    m_.exec(e.globalPosition().toPoint())
                    return
            if self.cal and e.button() == Qt.LeftButton:
                cal_next()
                return
            if self.ask and e.button() == Qt.LeftButton:
                hit = next((pid for pid in self.ask["cands"] if self.rects.get(pid) is not None and self.rects[pid].contains(pos)), None)
                if hit:
                    ask_answer(hit)
                    return
            if e.button() == Qt.LeftButton and getattr(self, "menubtn", None) is not None and self.menubtn.contains(pos):
                self.flash = ("menu", time.monotonic()); self.repaint()
                m_ = QMenu(self); populate(m_, in_window=True); m_.exec(e.globalPosition().toPoint())
                return
            if e.button() == Qt.LeftButton and getattr(self, "gear", None) is not None and self.gear.contains(pos):
                self.flash = ("gear", time.monotonic()); self.repaint()
                settings()
                return
            hk_ = next((k_ for k_, r_ in (getattr(self, "hkeys", None) or {}).items() if r_.contains(pos)), None)
            if e.button() == Qt.LeftButton and hk_ and (not IS_WIN or hk_ == "spk"):
                header_key(hk_, self.s.get("media") or {})
                self.flash = ("hk", time.monotonic()); refresh_ev.set()
                return
            if (e.button() == Qt.LeftButton and not self.view3d and getattr(self, "batbtn", None) is not None
                    and self.batbtn.contains(pos)):
                battery_window()
                return
            if e.button() == Qt.LeftButton and getattr(self, "devbtn", None) is not None and self.devbtn.contains(pos):
                self.flash = ("dev", time.monotonic())
                self.show_devices()
                return
            if e.button() == Qt.LeftButton and getattr(self, "evbtn", None) is not None and self.evbtn.contains(pos):
                self.flash = ("ev", time.monotonic())
                self.show_events()
                return
            if self.topview and e.button() == Qt.LeftButton:  # клик по клавише нарисованной клавиатуры
                hit = next((c for c, r in self.kb_keys.items() if r.contains(pos)), None)
                if hit is not None:
                    self.kb_up[hit] = time.monotonic(); self.update()
                    return
            if e.button() == Qt.LeftButton and getattr(self, "v3btn", None) is not None and self.v3btn.contains(pos):
                self.flash = ("3d", time.monotonic())
                self.set_view("normal" if self.view3d else "3d")
                return
            if self.view3d and e.button() == Qt.LeftButton and self.showbtn is not None and self.showbtn.contains(pos) and not self.showcase:
                self.showcase = True; self.v3["input"] = 0.0; self.update()
                return
            if self.view3d and e.button() == Qt.LeftButton and getattr(self, "photobtn", None) is not None and self.photobtn.contains(pos):
                c_ = load_config(); c_["xray_photo"] = not c_.get("xray_photo", True); save_config(c_); self.update()
                return
            if self.view3d and e.button() == Qt.LeftButton and getattr(self, "xraybtn", None) is not None and self.xraybtn.contains(pos):
                self.xray = not self.xray; self.update()
                return
            if self.view3d and e.button() == Qt.LeftButton and any(r_.contains(pos) for r_, _a in getattr(self, "label3d", [])):
                mouse_window()  # клик по подписи мыши в 3D
                return
            if self.view3d and e.button() == Qt.LeftButton:  # 3D: начинаем вращение
                self.v3["drag"] = (pos, self.v3["yaw"], self.v3["pitch"], time.monotonic())
                self.v3["intro"] = None; self.v3["input"] = time.monotonic(); self.v3["vel"] = 0.0
                self.setCursor(Qt.ClosedHandCursor)
                return
            if e.button() == Qt.LeftButton and getattr(self, "topbtn", None) is not None and self.topbtn.contains(pos):
                self.flash = ("top", time.monotonic())
                self.set_view("normal" if self.topview else "top")
                return
            if not self.editing or e.button() != Qt.LeftButton:
                return
            self.drag = next((k for k, r in self.rects.items() if r.contains(pos)), None)

        def mouseReleaseEvent(self, e):
            if self.view3d and self.v3["drag"]:
                self.v3["drag"] = None
                if time.monotonic() - self.v3.get("mt", 0) > 0.08:
                    self.v3["vel"] = 0.0  # отпустили без рывка — без инерции
                self.v3["vel"] = max(-400.0, min(400.0, self.v3["vel"]))
                self.setCursor(Qt.OpenHandCursor)
                return
            if self.editing and getattr(self, "drag", None):
                owner = self.s["ports"][self.drag]["owner"]
                self.drag = None
                self.edit_save(owner)

        def edit_port(self, pid, **kw):
            pt = self.s["ports"][pid]
            prof = self.edit_prof(pt["owner"])
            for p_ in prof.get("ports", []):
                if p_["id"] == pid:
                    p_.update(kw)
            pt.update({k: v for k, v in kw.items()})
            self.edit_save(pt["owner"])
            self.update()

        def mouseDoubleClickEvent(self, e):
            if self.view3d:
                self.v3.update(yaw=-28.0, pitch=24.0, zoom=1.0, lid_t=112.0, vel=0.0, input=time.monotonic())
                self.update()
                return
            super().mouseDoubleClickEvent(e)

        def wheelEvent(self, e):
            if self.view3d:
                d = e.angleDelta().y() / 120.0
                if e.modifiers() & Qt.ShiftModifier or e.modifiers() & Qt.ControlModifier:
                    self.v3["lid_t"] = max(0.0, min(135.0, self.v3["lid_t"] + d * 10))
                else:
                    self.v3["zoom"] = max(0.5, min(2.4, self.v3["zoom"] * (1.1 ** d)))
                self.v3["input"] = time.monotonic(); self.v3["intro"] = None
                self.update()
                return
            super().wheelEvent(e)

        def mouseMoveEvent(self, e):
            pos = e.position() / self.scale
            if self.view3d and self.v3["drag"]:
                p0, y0_, p0_, t0 = self.v3["drag"]
                ny = y0_ + (pos.x() - p0.x()) * 0.45
                self.v3["vel"] = (ny - self.v3["yaw"]) / max(0.016, time.monotonic() - self.v3.get("mt", t0))
                self.v3["mt"] = time.monotonic()
                self.v3["yaw"] = ny
                self.v3["pitch"] = (p0_ + (pos.y() - p0.y()) * 0.35 + 180) % 360 - 180  # крутится во все стороны
                self.v3["input"] = time.monotonic()
                self.update()
                return
            if self.view3d:  # подсказка по порту под курсором
                near = min(((abs(c.x() - pos.x()) + abs(c.y() - pos.y()), pid) for c, pid in self.port3d), default=(99, None))
                if near[0] < 18:
                    pt = self.s["ports"][near[1]]
                    self.setToolTip(pt["label"] + ("\n" + "\n".join(pt["items"]) if pt["items"] else ""))
                else:
                    self.setToolTip("")
            hov = getattr(self, "gear", None) is not None and self.gear.contains(pos)
            thov = getattr(self, "topbtn", None) is not None and self.topbtn.contains(pos)
            ehov = getattr(self, "evbtn", None) is not None and self.evbtn.contains(pos)
            dhov = getattr(self, "devbtn", None) is not None and self.devbtn.contains(pos)
            vhov = getattr(self, "v3btn", None) is not None and self.v3btn.contains(pos)
            if (hov, thov, ehov, dhov, vhov) != (self.gear_hover, self.top_hover, self.ev_hover, self.dev_hover, self.v3_hover):
                self.gear_hover, self.top_hover, self.ev_hover, self.dev_hover, self.v3_hover = hov, thov, ehov, dhov, vhov
                self.setCursor(Qt.PointingHandCursor if (hov or thov or ehov or dhov or vhov) else
                               Qt.OpenHandCursor if self.view3d else Qt.ArrowCursor)
                self.update()
            mnh_ = getattr(self, "menubtn", None) is not None and self.menubtn.contains(pos)
            if mnh_ != getattr(self, "menu_hover", False):
                self.menu_hover = mnh_; self.update()
                if not mnh_:
                    self.setCursor(Qt.OpenHandCursor if self.view3d else Qt.ArrowCursor); self.setToolTip("")
            if mnh_:
                self.setCursor(Qt.PointingHandCursor); self.setToolTip(tr("menu_btn")); return
            hkhov = any(r_.contains(pos) for k_, r_ in (getattr(self, "hkeys", None) or {}).items() if not IS_WIN or k_ == "spk")
            bhov = hkhov or not self.view3d and ((getattr(self, "batbtn", None) is not None and self.batbtn.contains(pos)) or
                                        (not self.topview and any(r_.contains(pos) for r_, _a in getattr(self, "periph_rects", [])
                                                                  + getattr(self, "row_rects", []))))
            if bhov != getattr(self, "bat_hover", False):
                self.bat_hover = bhov
                self.setCursor(Qt.PointingHandCursor if bhov else Qt.OpenHandCursor if self.view3d else Qt.ArrowCursor)
            if bhov:
                hk_ = next((k_ for k_, r_ in (getattr(self, "hkeys", None) or {}).items() if r_.contains(pos)), None)
                rowh_ = any(r_.contains(pos) for r_, _p in getattr(self, "row_rects", []))
                self.setToolTip(tr("hk_" + hk_) if hk_ else tr("m_battery").rstrip("…") if self.batbtn and self.batbtn.contains(pos)
                                else tr("where_port") if rowh_ else tr("m_mouse").rstrip("…"))
                return
            if hov or thov or ehov or dhov or vhov:
                self.setToolTip(tr("m_settings").rstrip("…") if hov else tr("top_view") if thov else
                                tr("events") if ehov else tr("v3d") if vhov else tr("connected"))
                return
            if not (self.view3d or self.topview or self.editing):  # подсказка по порту: что подключено и потребление
                hp_ = next((pid for pid, r_ in self.rects.items() if r_.contains(pos)), None)
                if hp_ != getattr(self, "hover_port", None):
                    self.hover_port = hp_
                    pt = self.s["ports"].get(hp_) if hp_ else None
                    tip = ""
                    if pt:
                        from html import escape as esc_
                        tip = f"<b>{esc_(pt['label'])}</b>" + "".join(
                            f"<br>{esc_(it)}" + (f"<br><span style='color:#999'>{esc_(st)}</span>" if st else "")
                            for it, st in zip(pt["items"], pt["stats"]))
                        if not pt["items"]:
                            tip += f"<br><span style='color:#999'>{tr('free')}</span>"
                    self.setToolTip(tip); self.update()
            if self.editing and getattr(self, "drag", None):
                pt = self.s["ports"][self.drag]
                gid = self.group_at(pos) or pt["g"]
                r, owner = self.grects.get(gid, (None, None))
                if r is not None and owner == pt["owner"]:
                    x = round(min(0.98, max(0.02, (pos.x() - r.left()) / r.width())), 3)
                    for p_ in self.edit_prof(owner).get("ports", []):
                        if p_["id"] == self.drag:
                            p_.update(g=gid, x=x)
                    pt.update(g=gid, x=x)
                    self.update()
                return
            hit = next((k for k, r in self.rects.items() if r.contains(pos)), None)
            if hit:
                pt = self.s["ports"][hit]
                lines = [i + (f" <span style='color:#d06a6e'>{st}</span>" if st else "") for i, st in zip(pt["items"], pt["stats"])]
                self.setToolTip(f"<b>{pt['label']}</b><br>" + ("<br>".join(lines) or tr("free")))
            else:
                self.setToolTip("")

    def tray_icon(n, docked, on_bat=False):
        pm = QPixmap(64, 64); pm.fill(Qt.transparent)
        q = QPainter(pm); q.setRenderHint(QPainter.Antialiasing)
        q.setPen(QPen(QColor("#9a9a9a"), 2.5)); q.setBrush(QColor("#1b1b1c"))
        q.drawRoundedRect(QRectF(4, 20, 56, 26), 4, 4)
        for i in range(4):
            q.setPen(Qt.NoPen); q.setBrush(RED if i < min(n, 4) else QColor("#3a3a3c"))
            q.drawRect(QRectF(11 + i * 11, 30, 7, 5))
        q.setBrush(RED if docked else QColor("#555"))
        q.drawEllipse(QPointF(52, 12), 7, 7)
        if on_bat:  # нет сети — жёлтая молния в углу (видно, что света нет, не открывая окно)
            q.setBrush(QColor("#f5c518")); q.setPen(Qt.NoPen)
            q.setPen(QPen(QColor("#1b1b1c"), 2))
            q.drawPolygon(QPolygonF([QPointF(20, 36), QPointF(4, 56), QPointF(14, 56), QPointF(9, 64), QPointF(28, 44),
                                     QPointF(18, 44), QPointF(24, 36)]))
        q.end()
        return QIcon(pm)

    app = QApplication.instance() or QApplication(sys.argv)
    style_windows()
    app.setQuitOnLastWindowClosed(not tray_mode)
    app.setApplicationName("dockwatch")
    app.setDesktopFileName("dockwatch")
    icon = QIcon.fromTheme("dockwatch")
    if icon.isNull():
        icon = QIcon(os.path.join(HERE, "data", "dockwatch.svg"))
    app.setWindowIcon(icon)
    # одна копия: повторный запуск (иконка, команда в терминале) просто показывает окно уже запущенной
    sock_name = os.environ.get("DOCKWATCH_SOCKET") or f"dockwatch-{user_tag()}"  # своё имя — для тестов рядом с рабочим экземпляром
    if tray_mode and not (os.environ.get("DOCKWATCH_SCREENSHOT") or os.environ.get("DOCKWATCH_BENCH")):
        probe = QLocalSocket()
        probe.connectToServer(sock_name)
        if probe.waitForConnected(300):
            probe.write(b"show" if mode == "app" else b"noop")
            probe.waitForBytesWritten(300)
            probe.disconnectFromServer()
            return
        QLocalServer.removeServer(sock_name)
    WIN_FAST["on"] = IS_WIN
    view = DockView()
    WIN_FAST["on"] = False
    globals()["_VIEW"] = view  # для resolve_theme: профиль берём из последнего снимка, без опроса железа
    state = {"prev": view.s}
    tray = None
    ctx = {}  # передаётся плагинам; заполняется ниже, когда всё создано

    def notify(text, cat=None):
        """Всплывающее уведомление, если оно включено (общий выключатель + по категориям)."""
        cfg_ = load_config()
        if cat and (not cfg_.get("notifications", True) or not cfg_.get("notify", {}).get(cat, True)):
            return
        if cat and in_quiet_hours(cfg_):  # тихие часы: только в журнал событий
            return
        if tray:
            tray.showMessage("dockwatch", text, QSystemTrayIcon.Information, 5000)
        else:
            if not IS_WIN:
                subprocess.Popen(["notify-send", "-a", "dockwatch", "dockwatch", text], stderr=subprocess.DEVNULL)

    def blink(n=3):
        if not (load_config().get("lid_blink") and lid_dot_writable()):
            return
        was = rd(LID_DOT) == "1" or bool(load_config().get("lid_on"))
        state["blinking_until"] = time.time() + n * 2 * 0.22 + 0.5
        for i in range(n * 2):
            QTimer.singleShot(i * 220, lambda on=(i % 2 == 0) != was: lid_dot(on))
        QTimer.singleShot(n * 2 * 220, lambda: lid_dot(was))

    def rename(section, key):
        cfg = load_config()
        cur = cfg[section].get(key, "")
        default = cfg["seen"].get(key, key) if section == "names" else next(
            (pick(p.get("label", p["id"])) for prof in (view.s["dock"], view.s["laptop"]) if prof
             for p in prof.get("ports", []) if p["id"] == key), key)
        text, ok = QInputDialog.getText(view, "dockwatch", f"{default}\n{tr('new_name')}", text=cur)
        if ok:
            cfg = load_config()
            if text.strip():
                cfg[section][key] = text.strip()
            else:
                cfg[section].pop(key, None)
            save_config(cfg)
            state["prev"] = None
            tick()

    def settings():
        cfg = load_config()
        dlg = QDialog(view)
        dlg.setWindowTitle("dockwatch — " + tr("m_settings").rstrip("…"))
        dlg.resize(620, 480)
        tabs = QTabWidget(dlg)
        # общие
        gen = QWidget(); form = QFormLayout(gen)
        lang = QComboBox(); [lang.addItem(n, c) for c, n in (("uk", "Українська"), ("ru", "Русский"), ("en", "English"))]
        lang.setCurrentIndex(LANGS.index(LANG))
        theme = QComboBox(); [theme.addItem(tr(f"theme_{t}"), t) for t in ("auto", *THEMES)]
        theme.setCurrentIndex(max(0, ["auto", *THEMES].index(cfg.get("theme", "auto")) if cfg.get("theme") in ("auto", *THEMES) else 0))
        scale = QDoubleSpinBox(); scale.setRange(0.8, 1.6); scale.setSingleStep(0.05); scale.setValue(float(cfg.get("ui_scale", 1.0)))
        form.addRow(tr("m_lang"), lang); form.addRow(tr("s_theme"), theme); form.addRow(tr("s_scale"), scale)
        idle = QComboBox(); [idle.addItem(tr("s_every_s", n=n_), n_) for n_ in (1, 3, 5, 10)]
        idle.setCurrentIndex(max(0, [1, 3, 5, 10].index(cfg.get("idle_poll", 3)) if cfg.get("idle_poll", 3) in (1, 3, 5, 10) else 1))
        idle.setToolTip(tr("s_idle_poll_hint")); form.addRow(tr("s_idle_poll"), idle)
        checks = {}
        cfg.setdefault("periph3d", True)
        opts = [("show_stats", "m_stats"), ("hide_dock", "m_hidedock"), ("sound", "s_sound"), ("animations", "s_anim"), ("periph3d", "s_periph3d"),
                ("follow_system", "s_follow"), ("styled_windows", "s_styled"), ("plug_anim", "s_plug")]
        if power_profile():
            opts.insert(4, ("saver_on_battery", "s_saver"))
        if lid_dot_writable():
            opts += [("lid_blink", "m_lid"), ("lid_on", "m_lid_on")]
        from PySide6.QtWidgets import QGroupBox, QGridLayout
        look_opts = {"show_stats", "hide_dock", "animations", "periph3d", "follow_system", "styled_windows", "plug_anim"}
        g_look, g_beh = QGroupBox(tr("s_g_look")), QGroupBox(tr("s_g_behave"))  # галочки двумя группами в две колонки
        gl_look, gl_beh = QGridLayout(g_look), QGridLayout(g_beh)
        for opt, key in opts:
            c = QCheckBox(tr(key)); c.setChecked(bool(cfg.get(opt))); checks[opt] = c
            gl_ = gl_look if opt in look_opts else gl_beh
            n_ = gl_.count(); gl_.addWidget(c, n_ // 2, n_ % 2)
        auto = QCheckBox(tr("m_autostart")); auto.setChecked(autostart())
        n_ = gl_beh.count(); gl_beh.addWidget(auto, n_ // 2, n_ % 2)
        form.addRow(g_look); form.addRow(g_beh)
        hs_combos = {}  # расцветка наушников для 3D-модели — для подключённых моделей с несколькими расцветками
        for nm_, *_ in (view.s.get("net") or {}).get("bt", []):
            ways = next((w for rx_, w in HEADSETS if re.search(rx_, nm_.lower())), None)
            if ways and len(ways) > 1 and nm_ not in hs_combos:
                cb = QComboBox(); [cb.addItem(tr("col_" + k_) if "col_" + k_ in TR else k_, k_) for k_ in ways]
                cur = (cfg.get("periph_color") or {}).get(nm_)
                if cur in ways:
                    cb.setCurrentIndex(list(ways).index(cur))
                form.addRow(tr("s_hs_color", x=nm_), cb); hs_combos[nm_] = cb
        tabs.addTab(gen, tr("s_general"))
        # уведомления: общий выключатель и что именно присылать
        ntab = QWidget(); nform = QFormLayout(ntab)
        nall = QCheckBox(tr("s_notif_all")); nall.setChecked(bool(cfg.get("notifications", True))); nform.addRow(nall)
        ncats = {}
        for cat in NOTIFY_CATS:
            c = QCheckBox(tr(f"n_{cat}")); c.setChecked(bool(cfg.get("notify", {}).get(cat, True))); nform.addRow(c); ncats[cat] = c
            c.setEnabled(nall.isChecked()); nall.toggled.connect(c.setEnabled)
        atemp = QSpinBox(); atemp.setRange(60, 105); atemp.setValue(int(cfg.get("alert_temp", 90))); nform.addRow(tr("s_alert_temp"), atemp)
        from PySide6.QtWidgets import QTimeEdit, QHBoxLayout
        from PySide6.QtCore import QTime
        qrow = QWidget(); ql = QHBoxLayout(qrow); ql.setContentsMargins(0, 0, 0, 0)
        q_on = QCheckBox(tr("s_quiet")); qv = cfg.get("quiet") or [23 * 60, 8 * 60]
        q_a, q_b = QTimeEdit(QTime(qv[0] // 60, qv[0] % 60)), QTimeEdit(QTime(qv[1] // 60, qv[1] % 60))
        for w_ in (q_a, q_b):
            w_.setDisplayFormat("HH:mm"); w_.setEnabled(bool(cfg.get("quiet")))
            q_on.toggled.connect(w_.setEnabled)
        q_on.setChecked(bool(cfg.get("quiet")))
        ql.addWidget(q_on); ql.addWidget(q_a); ql.addWidget(QLabel("—")); ql.addWidget(q_b); ql.addStretch(1)
        nform.addRow(qrow)
        sleep_sp = QSpinBox(); sleep_sp.setRange(0, 30); sleep_sp.setSuffix(" %"); sleep_sp.setSpecialValueText(tr("s_off"))
        sleep_sp.setValue(int(cfg.get("sleep_at") or 0)); sleep_sp.setToolTip(tr("s_sleep_hint")); nform.addRow(tr("s_sleep"), sleep_sp)
        tabs.addTab(ntab, tr("s_notif"))
        # порты
        ports = [(pid, p) for pid, p in view.s["ports"].items()]
        pt = QTableWidget(len(ports), 2); pt.setHorizontalHeaderLabels([tr("s_port"), tr("s_name")])
        pt.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i, (pid, p) in enumerate(ports):
            gt = next((g["title"] for g in view.s["groups"] if g["id"] == p["g"]), p["g"])
            it = QTableWidgetItem(f"{p.get('label_default', pid)}  ·  {gt}"); it.setFlags(Qt.ItemIsEnabled); pt.setItem(i, 0, it)
            pt.setItem(i, 1, QTableWidgetItem(cfg["labels"].get(pid, "")))
        tabs.addTab(pt, tr("s_ports"))
        # устройства
        seen = sorted(cfg["seen"].items(), key=lambda kv: kv[1].lower())
        dw = QWidget(); dl = QVBoxLayout(dw); dl.addWidget(QLabel(tr("s_hint_dev")))
        dt = QTableWidget(len(seen), 3); dt.setHorizontalHeaderLabels([tr("s_device"), tr("s_my_name"), tr("s_on_plug")])
        dt.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        dt.horizontalHeaderItem(2).setToolTip(tr("s_on_plug_hint"))
        for i, (k, nm) in enumerate(seen):
            it = QTableWidgetItem(nm); it.setToolTip(k); it.setFlags(Qt.ItemIsEnabled); dt.setItem(i, 0, it)
            dt.setItem(i, 1, QTableWidgetItem(cfg["names"].get(k, "")))
            dt.setItem(i, 2, QTableWidgetItem((cfg.get("on_plug") or {}).get(k, "")))
        dl.addWidget(dt)
        if view.s.get("sw_mouse"):  # настройки мыши — и отсюда
            from PySide6.QtWidgets import QPushButton
            mb_ = QPushButton("🖱 " + tr("m_mouse")); mb_.clicked.connect(mouse_window); dl.addWidget(mb_, 0, Qt.AlignLeft)
        tabs.addTab(dw, tr("s_devices"))
        lay = QVBoxLayout(dlg); lay.addWidget(tabs)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); lay.addWidget(bb)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        if dlg.exec() != QDialog.Accepted:
            return
        cfg = load_config()
        for opt, c in checks.items():
            cfg[opt] = c.isChecked()
        cfg["alert_temp"] = atemp.value()
        cfg["sleep_at"] = sleep_sp.value()
        cfg["quiet"] = [q_a.time().hour() * 60 + q_a.time().minute(), q_b.time().hour() * 60 + q_b.time().minute()] if q_on.isChecked() else None
        cfg["notifications"] = nall.isChecked()
        cfg["notify"] = {cat: c.isChecked() for cat, c in ncats.items()}
        cfg["alerts"] = True  # правила считаются всегда (события в журнале), отключаются только уведомления
        cfg["theme"] = theme.currentData(); cfg["ui_scale"] = round(scale.value(), 2)
        cfg["idle_poll"] = idle.currentData()
        for nm_, cb in hs_combos.items():
            cfg.setdefault("periph_color", {})[nm_] = cb.currentData()
        for i, (pid, _) in enumerate(ports):
            v = (pt.item(i, 1).text() if pt.item(i, 1) else "").strip()
            cfg["labels"].pop(pid, None) if not v else cfg["labels"].__setitem__(pid, v)
        for i, (k, _) in enumerate(seen):
            v = (dt.item(i, 1).text() if dt.item(i, 1) else "").strip()
            cfg["names"].pop(k, None) if not v else cfg["names"].__setitem__(k, v)
            c_ = (dt.item(i, 2).text() if dt.item(i, 2) else "").strip()
            op_ = cfg.setdefault("on_plug", {})
            op_.pop(k, None) if not c_ else op_.__setitem__(k, c_)
        save_config(cfg)
        autostart(auto.isChecked())
        if cfg.get("lid_on") and lid_dot_writable():
            lid_dot(True)
        apply_theme(resolve_theme(cfg)); style_windows()
        view.bg = None
        apply(lang=lang.currentData())

    # ---- калибровка в окне: подсвечиваем порт, ждём новое USB-устройство, привязываем, идём дальше
    def cal_start():
        if view.editing:
            toggle_edit(False)
        q = [pid for pid, p in view.s["ports"].items() if p["kind"] in ("usb", "usbc")]
        if not q:
            return
        view.cal = {"queue": q, "i": 0, "bound": 0, "before": {d["name"] for d in scan_usb(view.s["dock"])[0]}, "seen": None,
                    "t0": time.monotonic()}
        view.show(); view.raise_(); view.activateWindow(); view.setFocus(); view.update()

    def cal_next():
        c = view.cal
        c["i"] += 1; c["seen"] = None; c["t0"] = time.monotonic()
        c["before"] = {d["name"] for d in scan_usb(view.s["dock"])[0]}
        if c["i"] >= len(c["queue"]):
            cal_stop()
        view.update()

    def cal_stop():
        c, view.cal = view.cal, None
        if c is not None:
            cfg = load_config()
            auto = cal_autofill(cfg, view.s)
            if auto:
                save_config(cfg); c["bound"] += 1
                view.log.insert(0, time.strftime("%H:%M:%S  ") + tr("cal_auto", p=view.s["ports"][auto]["label"]))
            notify(tr("cal_finished", n=c["bound"]), "calibration")
        state["prev"] = None
        tick()

    # ---- «куда вставили?»: вместо калибровки — один клик при первом подключении в неизвестный порт
    def ask_check(s):
        if view.ask and view.ask["dev"]["key"] not in {u["key"] for u in s.get("unmapped", [])}:
            view.ask = None  # вынули или порт уже узнан — вопрос снимаем
            view.update()
        cfg = load_config()
        if view.ask or view.cal or view.editing or not cfg.get("notify", {}).get("ask", True):
            return
        dismissed = state.setdefault("ask_dismissed", set())
        lap = s.get("laptop") or {}
        bound = set(s.get("usb_known", {}).values())
        cands = [p["id"] for p in lap.get("ports", []) if p.get("kind") in ("usb", "usbc") and p.get("role") != "dock"
                 and p["id"] not in bound]
        dev = next((u for u in s.get("unmapped", []) if u["key"] not in dismissed), None)
        if not dev or not cands:
            return
        view.ask = {"dev": dev, "label": dev["label"], "cands": cands}
        if view.isVisible():
            view.raise_(); view.update()
        elif cfg.get("notifications", True):
            notify(tr("ask_notify", x=dev["label"]), "ask")

    def ask_answer(pid):
        a, view.ask = view.ask, None
        cfg = load_config()
        for k in cal_keys([{"name": a["dev"]["name"], "key": a["dev"]["key"]}], view.s["dock"]) | {a["dev"]["key"]}:
            cfg["usb"][k] = pid
        mark_calibrated(cfg, view.s, "laptop")
        save_config(cfg)
        view.log.insert(0, time.strftime("%H:%M:%S  ") + tr("ask_bound", p=view.s["ports"][pid]["label"]))
        state["prev"] = None
        tick()

    def ask_dismiss():
        state.setdefault("ask_dismissed", set()).add(view.ask["dev"]["key"])
        view.ask = None
        view.update()

    def cal_step(s):
        c = view.cal
        now = scan_usb(s["dock"])[0]
        new = [d for d in now if d["name"] not in c["before"]]
        if not new:
            c["before"] &= {d["name"] for d in now}  # вынули прошлое устройство — забываем его
            return
        if c["seen"] is None:  # ждём ещё тик: у составных устройств (хабы, телефоны) части появляются не сразу
            c["seen"] = time.monotonic()
            return
        pid = c["queue"][c["i"]]
        cfg = load_config()
        for k in cal_keys(new, s["dock"]):
            cfg["usb"][k] = pid
        mark_calibrated(cfg, s, s["ports"][pid]["owner"])
        save_config(cfg)
        c["bound"] += 1
        view.log.insert(0, time.strftime("%H:%M:%S  ") + tr("cal_bound", p=s["ports"][pid]["label"]))
        cal_next()

    def wizard():
        """Мастер первого запуска: язык, тема, ноутбук и док, автозапуск, калибровка."""
        from PySide6.QtWidgets import QWizard, QWizardPage
        cfg = load_config()
        wz = QWizard(view); wz.setWindowTitle(tr("wz_title"))
        wz.setWizardStyle(QWizard.ClassicStyle if cfg.get("styled_windows", True) else QWizard.ModernStyle)  # у Modern белая шапка мимо темы
        for b, t in zip((QWizard.NextButton, QWizard.BackButton, QWizard.FinishButton, QWizard.CancelButton), tr("wz_buttons").split("|")):
            wz.setButtonText(b, t)
        # 1. язык
        p1 = QWizardPage(); p1.setTitle("DockWatch"); p1.setSubTitle(tr("wz_hello")); f1 = QFormLayout(p1)
        lang = QComboBox(); [lang.addItem(n, c) for c, n in (("uk", "Українська"), ("ru", "Русский"), ("en", "English"))]
        lang.setCurrentIndex(LANGS.index(LANG)); f1.addRow(tr("m_lang"), lang)
        # 2. вид
        p2 = QWizardPage(); p2.setTitle(tr("wz_look")); f2 = QFormLayout(p2)
        theme = QComboBox(); [theme.addItem(tr(f"theme_{t}"), t) for t in ("auto", *THEMES)]
        theme.setCurrentIndex(max(0, ["auto", *THEMES].index(cfg.get("theme", "auto")) if cfg.get("theme") in ("auto", *THEMES) else 0))
        f2.addRow(tr("s_theme"), theme)
        follow = QCheckBox(tr("s_follow")); follow.setChecked(bool(cfg.get("follow_system"))); f2.addRow(follow)
        # 3. железо
        p3 = QWizardPage(); p3.setTitle(tr("wz_hw")); p3.setSubTitle(tr("wz_hw_sub")); f3 = QFormLayout(p3)
        d_auto, l_auto = detect_profiles(cfg, usb_devices())
        lap = QComboBox(); lap.addItem(tr("wz_auto", x=(l_auto or generic_profile())["name"]), "auto")
        for pr in sorted(load_profiles("laptops"), key=lambda x: x["name"]):
            lap.addItem(pr["name"], pr["id"])
        lap.setCurrentIndex(max(0, lap.findData(cfg.get("laptop_choice", "auto"))))
        dk = QComboBox(); dk.addItem(tr("wz_auto", x=d_auto["name"] if d_auto else "—"), "auto"); dk.addItem(tr("wz_nodock"), "none")
        for pr in sorted(load_profiles("docks"), key=lambda x: x["name"]):
            dk.addItem(pr["name"], pr["id"])
        dk.setCurrentIndex(max(0, dk.findData(cfg.get("dock_choice", "auto"))))
        f3.addRow(tr("laptop"), lap); f3.addRow(tr("dock"), dk)
        # 4. готово
        p4 = QWizardPage(); p4.setTitle(tr("wz_done")); f4 = QFormLayout(p4)
        auto = QCheckBox(tr("m_autostart")); auto.setChecked(autostart() or not cfg.get("setup_done")); f4.addRow(auto)
        al = QCheckBox(tr("s_notif_all")); al.setChecked(bool(cfg.get("notifications", True))); f4.addRow(al)
        cal = QCheckBox(tr("wz_cal")); cal.setChecked(not cfg.get("calibrated")); f4.addRow(cal)
        has_bat = str(power().get("pct") or "").isdigit()
        saver = QCheckBox(tr("s_saver")); saver.setChecked(bool(cfg.get("saver_on_battery")))
        if has_bat and power_profile():  # ноутбук: беречь батарею, когда пропадает свет
            f4.addRow(saver)
        for pg in (p1, p2, p3, p4):
            wz.addPage(pg)
        ok = wz.exec() == QDialog.Accepted
        cfg = load_config()
        cfg["setup_done"] = True
        if ok:
            cfg.update(theme=theme.currentData(), follow_system=follow.isChecked(), laptop_choice=lap.currentData(),
                       dock_choice=dk.currentData(), notifications=al.isChecked())
            if has_bat and power_profile():
                cfg["saver_on_battery"] = saver.isChecked()
        save_config(cfg)
        if not ok:
            return
        autostart(auto.isChecked())
        apply_theme(resolve_theme(cfg)); style_windows(); view.bg = None
        apply(lang=lang.currentData())
        if cal.isChecked():
            QTimer.singleShot(300, cal_start)

    def check_updates_ui():
        try:
            kind, val = check_update()
        except Exception as e:  # сеть, git, GitHub API — показываем как есть
            QMessageBox.warning(view, "DockWatch", tr("up_fail", e=e))
            return
        if kind == "none":
            QMessageBox.information(view, "DockWatch", tr("up_none", v=VERSION))
        elif kind == "git":
            if QMessageBox.question(view, "DockWatch", tr("up_git", n=val)) == QMessageBox.Yes:
                r = subprocess.run(["git", "-C", HERE, "pull", "--ff-only", "-q"], capture_output=True, text=True)
                if r.returncode:
                    QMessageBox.warning(view, "DockWatch", tr("up_fail", e=r.stderr.strip()))
                    return
                os.execv(sys.executable, [sys.executable, ENTRY, *sys.argv[1:]])
        elif QMessageBox.question(view, "DockWatch", tr("up_rel", v=val, c=VERSION)) == QMessageBox.Yes:
            open_path(f"https://github.com/{REPO}/releases/latest")

    def community_ui():
        try:
            n, u = update_community()
        except Exception as e:  # сеть/GitHub — показываем как есть
            QMessageBox.warning(view, "DockWatch", tr("up_fail", e=e))
            return
        QMessageBox.information(view, "DockWatch", tr("comm_done", n=n, u=u))
        state["prev"] = None
        tick()

    def share_ui(owner):
        import urllib.parse
        prof = view.edit_prof(owner)
        if not prof:
            return
        title, body = share_text(prof, "laptops" if owner == "laptop" else "docks", load_config())
        url = f"https://github.com/{REPO}/issues/new?" + urllib.parse.urlencode({"title": title, "body": body, "labels": "profile"})
        if len(url) > 7000:
            QApplication.clipboard().setText(body)
            url = f"https://github.com/{REPO}/issues/new?" + urllib.parse.urlencode({"title": title, "body": tr("b_clip")})
            QMessageBox.information(view, "DockWatch", tr("b_clip"))
        else:
            QMessageBox.information(view, "DockWatch", tr("b_share_info"))
        open_path(url)

    def port_builder():
        """Понятный конструктор: выбрать сторону, добавлять разъёмы кнопками слева направо, двигать, переименовывать."""
        from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QListWidget, QPushButton
        if view.editing:
            toggle_edit(False)
        dlg = QDialog(view); dlg.setWindowTitle("DockWatch · " + tr("m_builder")); dlg.resize(760, 560)
        lay = QVBoxLayout(dlg)
        hint = QLabel(tr("b_hint")); hint.setWordWrap(True); lay.addWidget(hint)
        top = QHBoxLayout(); lay.addLayout(top)
        dev = QComboBox(); dev.addItem(tr("laptop"), "laptop")
        if view.s.get("dock") and not view.s.get("dock_hidden"):
            dev.addItem(tr("dock"), "dock")
        side = QComboBox()
        top.addWidget(QLabel(tr("b_device"))); top.addWidget(dev, 1); top.addWidget(QLabel(tr("b_side"))); top.addWidget(side, 2)
        mid = QHBoxLayout(); lay.addLayout(mid, 1)
        lst = QListWidget(); lst.setStyleSheet("font-size: 15px;"); mid.addWidget(lst, 1)
        col = QVBoxLayout(); mid.addLayout(col)
        btn = {k: QPushButton(tr(k)) for k in ("b_up", "b_down", "b_rename", "b_del")}
        for b in btn.values():
            col.addWidget(b)
        col.addStretch(1)
        lay.addWidget(QLabel(tr("b_add")))
        grid = QGridLayout(); lay.addLayout(grid)
        bottom = QHBoxLayout(); lay.addLayout(bottom)
        share = QPushButton(tr("b_share")); done = QPushButton(tr("b_done")); done.setDefault(True)
        bottom.addWidget(share); bottom.addStretch(1); bottom.addWidget(done)
        SIDES = [("left", "b_left"), ("right", "b_right"), ("back", "b_back"), ("front", "b_front")]

        def prof():
            return view.edit_prof(dev.currentData())

        def groups():
            return [g for g in (prof() or {}).get("groups", []) if not g.get("bezel")]

        def ports_of(gid):
            return sorted([p_ for p_ in prof().get("ports", []) if p_.get("g") == gid], key=lambda p_: p_.get("x", 0))

        def bounds(gid):
            g = next(g for g in prof()["groups"] if g["id"] == gid)
            a, b = 0.04, 0.96
            if g.get("vents"):  # не ставить разъёмы на решётку
                va, vb = g["vents"]
                a, b = (vb + 0.04, 0.97) if va < 0.5 else (0.03, va - 0.04)
            return a, b

        def relayout(gid, after=None):
            """Новый разъём (x > 1) встаёт после выбранного (или в конец) — в свободный промежуток;
            если места нет, раздвигаем всех поровну, сохраняя порядок (точные места зря не трогаем)."""
            a, b = bounds(gid)
            new = [p_ for p_ in ports_of(gid) if p_.get("x", 0) > 1]
            old = [p_ for p_ in ports_of(gid) if p_.get("x", 0) <= 1]
            for p_ in new:
                i = old.index(after) + 1 if after in old else len(old)
                lo = old[i - 1]["x"] if i > 0 else a - 0.06
                hi = old[i]["x"] if i < len(old) else b + 0.06
                if hi - lo >= 0.12:
                    p_["x"] = round(min(b, max(a, (lo + hi) / 2)), 3)
                else:
                    order = old[:i] + [p_] + old[i:]
                    for j, q_ in enumerate(order):
                        q_["x"] = round(a + (b - a) * (j + 0.5) / len(order), 3)
                old.insert(i, p_)

        def commit(gid=None, keep=None, layout=False, after=None):
            if gid and layout:
                relayout(gid, after)
            view.edit_save(dev.currentData())
            state["prev"] = None
            tick()
            fill_sides(keep_gid=gid)
            if keep is not None:
                lst.setCurrentRow(min(keep, lst.count() - 1))

        def fill_sides(keep_gid=None):
            cur = keep_gid or side.currentData()
            side.blockSignals(True); side.clear()
            have = set()
            for g in groups():
                side.addItem(pick(g.get("title", g["id"])) if not isinstance(g.get("title"), str) else g["title"], g["id"])
                have.add(g["id"])
            for sid, key in SIDES:
                if dev.currentData() == "laptop" and not any(sid in h for h in have):
                    side.addItem(tr("b_newside", x=tr(key)), "new:" + sid)
            i = side.findData(cur)
            side.setCurrentIndex(i if i >= 0 else 0)
            side.blockSignals(False)
            fill_list()

        def fill_list():
            lst.clear()
            gid = side.currentData()
            if not gid or gid.startswith("new:"):
                return
            for p_ in ports_of(gid):
                lst.addItem(f"{p_.get('mark') or '•'}   {pick(p_.get('label', p_['id']))}   ·   {tr('kn_' + p_['kind'])}")

        def side_changed():
            gid = side.currentData()
            if gid and gid.startswith("new:"):  # новая сторона
                sid = gid[4:]
                pr = prof()
                row = {"left": 1, "right": 1, "back": 0, "front": 2}[sid]
                pr.setdefault("groups", []).append({"id": sid, "row": row, "w": 0.5 if sid in ("left", "right") else 1.0, "height": 62,
                                                    "title": {L: TR[dict(SIDES)[sid]][L] for L in LANGS}})
                commit(sid)
                return
            fill_list()

        def sel():
            gid = side.currentData(); i = lst.currentRow()
            ps = ports_of(gid) if gid and not gid.startswith("new:") else []
            return gid, i, (ps[i] if 0 <= i < len(ps) else None), ps

        def move(d):
            gid, i, p_, ps = sel()
            j = i + d
            if p_ is None or not 0 <= j < len(ps):
                return
            ps[i]["x"], ps[j]["x"] = ps[j]["x"], ps[i]["x"]
            commit(gid, j)

        def rename():
            gid, i, p_, _ = sel()
            if p_ is None:
                return
            txt, ok = QInputDialog.getText(dlg, tr("m_builder"), tr("e_label"), text=pick(p_.get("label", "")))
            if ok and txt.strip():
                p_["label"] = txt.strip()
                commit(gid, i)

        def delete():
            gid, i, p_, _ = sel()
            if p_ is None:
                return
            prof()["ports"].remove(p_)
            commit(gid, i)

        def add(kind):
            gid = side.currentData()
            if not gid or gid.startswith("new:"):
                return
            pr = prof()
            ids = {p_["id"] for p_ in pr.get("ports", [])}
            n = 1
            while f"{gid}_{kind}_{n}" in ids:
                n += 1
            same = sum(1 for p_ in pr.get("ports", []) if p_["kind"] == kind)
            label = tr("kn_" + kind) + (f" {same + 1}" if kind in ("usb", "usbc") and same else "")
            role = {"rj45": "eth", "audio": "jack", "barrel": "power", "dc": "power", "card": "card", "sdslot": "card",
                    "dockport": "dock", "sidedock": "dock"}.get(kind)
            mark = {"usb": "SS", "usbc": "⇆", "hdmi": "HDMI", "dp": "D▸", "minidp": "D▸", "rj45": "⊞", "audio": "🎧",
                    "dc": "⎓", "barrel": "⎓"}.get(kind, "")
            np_ = {"id": f"{gid}_{kind}_{n}", "kind": kind, "g": gid, "x": 1.5, "mark": mark, "label": label}
            if role:
                np_["role"] = role
            if kind in ("hdmi", "dp", "minidp", "microhdmi", "vga", "dvi"):
                np_["video"] = True
            _, i_sel, after, _ = sel()
            pr.setdefault("ports", []).append(np_)
            commit(gid, (i_sel + 1) if after is not None else len(ports_of(gid)) - 1, layout=True, after=after)

        kinds = ["usb", "usbc", "hdmi", "dp", "minidp", "microhdmi", "vga", "dvi", "ps2", "firewire", "rj45", "audio", "barrel", "dc", "card", "sdslot",
                 "sim", "smartcard", "dockport", "sidedock", "led", "lock"]
        for i, k in enumerate(kinds):
            b = QPushButton(tr("kn_" + k)); b.clicked.connect(lambda _=False, k_=k: add(k_)); grid.addWidget(b, i // 6, i % 6)
        btn["b_up"].clicked.connect(lambda: move(-1)); btn["b_down"].clicked.connect(lambda: move(1))
        btn["b_rename"].clicked.connect(rename); btn["b_del"].clicked.connect(delete)
        side.currentIndexChanged.connect(side_changed); dev.currentIndexChanged.connect(lambda: fill_sides())
        share.clicked.connect(lambda: share_ui(dev.currentData())); done.clicked.connect(dlg.accept)
        fill_sides()
        dlg.exec()

    def make_report_ui():
        path = make_report(quiet=True)
        QMessageBox.information(view, "DockWatch", tr("report_saved", x=path))
        open_path(os.path.dirname(path))

    def toggle_edit(on):
        view.editing = on
        if on:
            view.show(); view.raise_()
        else:
            state["prev"] = None
            tick()
        view.update()

    def reset_edits():
        for owner, kind in (("laptop", "laptops"), ("dock", "docks")):
            p_ = view.s.get(owner)
            if p_ and p_.get("user"):
                f = os.path.join(USER_PROFILES, kind, p_["id"] + ".json")
                if os.path.exists(f):
                    os.remove(f)
                c = load_config()
                key = "laptop_choice" if owner == "laptop" else "dock_choice"
                if c.get(key) == p_["id"]:
                    c[key] = "auto"; save_config(c)
        state["prev"] = None
        tick()

    def run_speed_test(label, disk):
        import threading
        res = {}
        view.log.insert(0, time.strftime("%H:%M:%S  ") + tr("speed_run", x=label)); view.refresh_events(); view.update()

        def work():
            try:
                res["v"] = speed_test(disk)
            except Exception as e:
                res["e"] = str(e)
        th = threading.Thread(target=work, daemon=True); th.start()

        def poll():
            if th.is_alive():
                QTimer.singleShot(300, poll)
                return
            msg = tr("speed_res", x=label, w=res["v"][0], r=res["v"][1]) if "v" in res else tr("speed_fail", x=label, e=res.get("e"))
            view.log.insert(0, time.strftime("%H:%M:%S  ") + msg); view.refresh_events(); view.update()
            log_event(msg); notify(msg)
        QTimer.singleShot(300, poll)

    def eject_all():
        done, errs = [], []
        for pt in view.s["ports"].values():
            disks = list(dict.fromkeys(pt.get("disks", [])))
            if disks:
                err = next((e for e in (eject_disk(d) for d in disks) if e), "")
                (errs if err else done).append(pt["label"] + (f" ({err})" if err else ""))
        if errs:
            notify(tr("eject_fail", x=", ".join(errs), e=""))
        if done:
            notify(tr("eject_all_done", x=", ".join(done)))
        log_event("eject all: " + ", ".join(done + errs))
        state["prev"] = None
        tick()

    def suggest_base():
        """Незнакомый ноутбук: один раз предложить скачать базу; не нашлось — предложить описать и поделиться."""
        if QApplication.activeModalWidget():  # сначала пусть закончится мастер
            QTimer.singleShot(5000, suggest_base)
            return
        cfg = load_config()
        lap = view.s.get("laptop") or {}
        if not lap.get("auto") or cfg.get("base_offered"):
            return
        cfg["base_offered"] = True
        save_config(cfg)
        if QMessageBox.question(view, "DockWatch", tr("base_ask")) != QMessageBox.Yes:
            return
        try:
            update_community()
        except Exception as e:
            QMessageBox.warning(view, "DockWatch", tr("up_fail", e=e))
            return
        state["prev"] = None
        tick()
        lap = view.s.get("laptop") or {}
        if lap.get("auto"):
            if QMessageBox.question(view, "DockWatch", tr("base_none")) == QMessageBox.Yes:
                port_builder()
        else:
            QMessageBox.information(view, "DockWatch", tr("base_found", x=lap.get("name", "")))

    def settings_export():
        """Все настройки одним файлом: config.json, свои профили, копия настроек мыши, история заряда и устройств."""
        from PySide6.QtWidgets import QFileDialog
        import zipfile
        f_ = os.environ.get("DOCKWATCH_EXPORT_TO") or \
            QFileDialog.getSaveFileName(view, tr("m_export"), os.path.expanduser(time.strftime("~/dockwatch-settings-%Y%m%d.zip")), "ZIP (*.zip)")[0]
        if not f_:
            return
        with zipfile.ZipFile(f_, "w", zipfile.ZIP_DEFLATED) as z:  # noqa: SIM117
            for root_, base_ in ((CONFIG_DIR, "config"), (os.path.dirname(HISTORY), "data")):
                for dp, _dn, fn in os.walk(root_):
                    if "community" in dp.split(os.sep) or "__pycache__" in dp:
                        continue  # базу профилей можно скачать заново
                    for n_ in fn:
                        if not n_.endswith((".tmp", ".pyc")):
                            full = os.path.join(dp, n_)
                            z.write(full, os.path.join(base_, os.path.relpath(full, root_)))
        notify(tr("exported", x=f_))

    def settings_import():
        from PySide6.QtWidgets import QFileDialog
        import zipfile
        f_, _ = QFileDialog.getOpenFileName(view, tr("m_import"), os.path.expanduser("~"), "ZIP (*.zip)")
        if not f_ or QMessageBox.question(view, "DockWatch", tr("import_ask")) != QMessageBox.Yes:
            return
        with zipfile.ZipFile(f_) as z:
            for n_ in z.namelist():
                base_, _, rel = n_.partition("/")
                root_ = {"config": CONFIG_DIR, "data": os.path.dirname(HISTORY)}.get(base_)
                if not root_ or not rel or ".." in rel.split("/"):
                    continue  # только свои папки, без выхода наружу
                dst = os.path.join(root_, *rel.split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with z.open(n_) as src, open(dst, "wb") as out_:
                    out_.write(src.read())
        os.execv(sys.executable, [sys.executable, ENTRY, *sys.argv[1:]])  # перезапуск с новыми настройками

    def whats_new():
        """Что нового: раздел CHANGELOG.md (неопубликованное и текущая версия) — из меню и сам после обновления."""
        from PySide6.QtWidgets import QTextBrowser, QPushButton
        txt = ""
        for d_ in (HERE, getattr(sys, "_MEIPASS", "")):
            try:
                with open(os.path.join(d_, "CHANGELOG.md"), encoding="utf-8") as f_:
                    txt = f_.read()
                break
            except OSError:
                continue
        parts = re.split(r"(?m)^## ", txt)[1:3]  # «Unreleased» (если есть) и последняя версия
        md = "\n".join("## " + p_ for p_ in parts) or tr("wn_none")
        dlg = QDialog(view); dlg.setWindowTitle("DockWatch · " + tr("m_whatsnew").rstrip("…") + f" · {VERSION}"); dlg.resize(720, 560)
        lay = QVBoxLayout(dlg); tb = QTextBrowser(); tb.setOpenExternalLinks(True); tb.setMarkdown(md)
        tb.setStyleSheet(f"QTextBrowser {{ background:{BGC.name()}; color:{TXT.name()}; border:1px solid {EDGE.name()}; border-radius:8px; padding:10px; }}")
        lay.addWidget(tb); cb = QPushButton(tr("close")); cb.clicked.connect(dlg.accept); lay.addWidget(cb, 0, Qt.AlignRight)
        dlg.exec()

    PORT_TINT = {"usb": "#d9dde3", "usbc": "#9fd0ff", "dockport": "#9fd0ff", "hdmi": "#ffb24a", "dp": "#ffb24a", "minidp": "#ffb24a",
                 "vga": "#6fa8ff", "rj45": "#5fd38a", "audio": "#ff8fc4", "dc": "#ff5a4f", "barrel": "#ff5a4f", "sdslot": "#c9a227",
                 "card": "#c9a227", "smartcard": "#8a8f98", "sim": "#8a8f98", "lock": "#6b7079", "sidedock": "#9fd0ff"}

    def profile_thumb(prof, kind, W=176, H=112):
        """Картинка-превью профиля для выбора: корпус в цвет модели в масштабе, клавиатура, разъёмы по бокам цветом типа;
        ПК — корпус с панелями, док — плита с разъёмами сзади."""
        pm = QPixmap(W * 2, H * 2); pm.setDevicePixelRatio(2); pm.fill(Qt.transparent)
        q = QPainter(pm); q.setRenderHint(QPainter.Antialiasing)
        ports = prof.get("ports", [])
        sides = {g.get("id"): g for g in prof.get("groups", [])}

        def side_of(pt):
            gid = str(pt.get("g", "")).lower()
            return "left" if "left" in gid else "right" if "right" in gid else "back" if ("back" in gid or "rear" in gid) else "front"
        if kind == "docks":
            r = QRectF(14, H * 0.32, W - 28, H * 0.42)
            q.setPen(QPen(QColor("#4a4d55"), 1.2)); q.setBrush(QColor("#25272c")); q.drawRoundedRect(r, 8, 8)
            rear = [pt for pt in ports if side_of(pt) != "front"] or ports
            for pt in rear:
                x = r.left() + 8 + (r.width() - 16) * float(pt.get("x", 0.5))
                q.setPen(Qt.NoPen); q.setBrush(QColor(PORT_TINT.get(pt.get("kind"), "#aaaaaa")))
                q.drawRoundedRect(QRectF(x - 4, r.top() + r.height() * 0.38, 8, 6), 1.5, 1.5)
            q.setPen(QColor("#8a8f98")); q.setFont(font(10)); q.drawText(QRectF(0, r.bottom() + 4, W, 16), Qt.AlignCenter,
                                                                          f"{len(rear)} " + tr("pk_ports"))
        elif prof.get("desktop"):
            r = QRectF(W * 0.36, 8, W * 0.28, H - 16)
            q.setPen(QPen(QColor("#4a4d55"), 1.2)); q.setBrush(QColor("#1d1f23")); q.drawRoundedRect(r, 4, 4)
            for i, pt in enumerate(ports[:16]):
                q.setPen(Qt.NoPen); q.setBrush(QColor(PORT_TINT.get(pt.get("kind"), "#aaaaaa")))
                q.drawRect(QRectF(r.left() + 6 + (i % 3) * 8, r.top() + 10 + (i // 3) * 9, 5, 4))
        else:
            top = prof.get("top") or {}
            mw, md = (top.get("size") or [330, 225])[:2]
            sc = min((W - 36) / 380.0, (H - 16) / 270.0)
            bw, bd = mw * sc, md * sc
            r = QRectF((W - bw) / 2, (H - bd) / 2, bw, bd)
            col = QColor(top.get("color") or "#2a2c31")
            rad = float((top.get("body") or {}).get("r", 3)) * sc * 1.6 + 2
            q.setPen(QPen(col.lighter(130), 1)); q.setBrush(col); q.drawRoundedRect(r, rad, rad)
            light = col.lightness() > 140
            kb = QRectF(r.left() + bw * 0.07, r.top() + bd * 0.1, bw * 0.86, bd * 0.42)
            q.setPen(Qt.NoPen); q.setBrush(QColor(0, 0, 0, 120 if not light else 60)); q.drawRoundedRect(kb, 2, 2)
            kl = top.get("kbd_light")
            if kl:  # подсветка клавиатуры модели
                g_ = QLinearGradient(kb.topLeft(), kb.topRight())
                if kl == "rgb":
                    for i, c_ in enumerate(("#ff3b47", "#ffb03b", "#3bff8a", "#3bb2ff", "#b36bff")):
                        cc = QColor(c_); cc.setAlpha(90); g_.setColorAt(i / 4, cc)
                else:
                    cc = QColor(kl); cc.setAlpha(80); g_.setColorAt(0, cc); g_.setColorAt(1, cc)
                q.setBrush(QBrush(g_)); q.drawRoundedRect(kb.adjusted(2, 2, -2, -2), 2, 2)
            tp = QRectF(r.center().x() - bw * 0.16, kb.bottom() + bd * 0.08, bw * 0.32, bd * 0.26)
            q.setBrush(QColor(0, 0, 0, 70 if not light else 35)); q.drawRoundedRect(tp, 2, 2)
            if top.get("trackpoint"):
                q.setBrush(QColor("#e2231a")); q.drawEllipse(QPointF(r.center().x(), kb.top() + kb.height() * 0.62), 1.8, 1.8)
            for pt in ports:  # разъёмы по краям: слева / справа / сзади
                sd, f = side_of(pt), float(pt.get("x", 0.5))
                q.setBrush(QColor(PORT_TINT.get(pt.get("kind"), "#aaaaaa"))); q.setPen(Qt.NoPen)
                if sd == "left":
                    q.drawRoundedRect(QRectF(r.left() - 5, r.top() + bd * f - 3, 5, 6), 1, 1)
                elif sd == "right":
                    q.drawRoundedRect(QRectF(r.right(), r.bottom() - bd * f - 3, 5, 6), 1, 1)
                elif sd == "back":
                    q.drawRoundedRect(QRectF(r.right() - bw * f - 3, r.top() - 5, 6, 5), 1, 1)
        q.end()
        return pm

    _THUMBS = {}

    def render_thumb(prof, kind, front=False, W=200, H=136):
        """Настоящее превью из 3D (ноутбук: сзади — крышка, при наведении — спереди целиком) или панелей дока
        (сзади / спереди) — тем же рисованием, что и главное окно. Кэш по профилю и стороне."""
        key = (kind, prof.get("id"), front, THEME["name"])
        if key in _THUMBS:
            return _THUMBS[key]
        img = QImage(W * 2, H * 2, QImage.Format_ARGB32_Premultiplied); img.setDevicePixelRatio(2); img.fill(Qt.transparent)
        q = QPainter(img); q.setRenderHint(QPainter.Antialiasing)
        if kind == "docks":  # плита дока с её разъёмами (как в главном окне), сзади или спереди
            gs = [g for g in prof.get("groups", []) if ("front" in g.get("id", "").lower()) == front] or prof.get("groups", [])
            ids = {g["id"] for g in gs}
            pts = [pt for pt in prof.get("ports", []) if pt.get("g") in ids]
            r = QRectF(4, H * 0.22, W - 8, H * 0.52)
            q.setPen(QPen(EDGE, 1.2)); q.setBrush(BODY); q.drawRoundedRect(r, 10, 10)
            pts.sort(key=lambda pt: float(pt.get("x", 0.5)))  # в превью — по порядку и поровну, чтобы не налезали
            step = (r.width() - 12) / max(1, len(pts))
            k_ = max(0.3, min(0.85, step / 40))
            for i_, pt in enumerate(pts):
                x = r.left() + 6 + step * (i_ + 0.5)
                view.connector(q, pt.get("kind", "usb"), QPointF(x, r.center().y()), False, k_)
            q.setPen(DIM); q.setFont(font(10))
            q.drawText(QRectF(0, r.bottom() + 6, W, 16), Qt.AlignCenter, tr("pk_front" if front else "pk_rear") + f" · {len(pts)} " + tr("pk_ports"))
        else:
            fake = dict(view.s)
            groups, ports = [], {}
            for g in prof.get("groups", []):
                groups.append(dict(g, owner="laptop", title=pick(g.get("title", g["id"]))))
            for pt in prof.get("ports", []):
                ports[pt["id"]] = dict(pt, owner="laptop", label=pick(pt.get("label", pt["id"])), label_default="",
                                       busy=False, items=[], stats=[], disks=[], rate=0.0)
            fake.update(laptop=prof, dock=None, docked=False, dock_hidden=True, groups=groups, ports=ports, periph=[],
                        desktop=bool(prof.get("desktop")), net={"bt": [], "wifi": None}, sensors={"temps": {}, "fans": []}, sw_mouse=False)
            saved = (view.s, dict(view.v3), view.xray, view.showcase, view.view3d)
            try:
                view.s = fake; view.xray = False; view.showcase = True; view.view3d = True
                view.v3.update(yaw=180.0 if not front else -32.0, pitch=8.0 if not front else 26.0, zoom=1.5 if not front else 1.45,  # сзади — крышка анфас
                               lid=104.0 if not front else 112.0, lid_t=112.0,
                               intro=None, drag=None, vel=0.0)
                big = QImage(840, 680, QImage.Format_ARGB32_Premultiplied); big.setDevicePixelRatio(2); big.fill(Qt.transparent)
                qb = QPainter(big); qb.setRenderHint(QPainter.Antialiasing)
                view.view_3d(qb, 0, 420, 340)  # 3D рассчитано на окно (сверху место под шапку) — рисуем крупно и вырезаем модель
                qb.end()
                q.drawImage(QRectF(0, 0, W, H), big, QRectF(20, 130, 800, 545))
            except Exception as e:  # noqa: BLE001 — превью не должно ронять окно выбора
                print("thumb:", e, file=sys.stderr)
            finally:
                view.s, v3_, view.xray, view.showcase, view.view3d = saved
                view.v3.clear(); view.v3.update(v3_)
        q.end()
        pm = QPixmap.fromImage(img)
        _THUMBS[key] = pm
        return pm

    def profile_picker(kind):
        """Выбор ноутбука / дока: карточки с превью, поиск, фильтр по бренду и свойствам, сортировка."""
        from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QHBoxLayout, QPushButton, QListView
        from PySide6.QtCore import QSize
        cfg = load_config()
        key = "laptop_choice" if kind == "laptops" else "dock_choice"
        cur = cfg.get(key, "auto")
        profs = load_profiles(kind)
        det_dock, det_laptop = detect_profiles(cfg, usb_devices())
        det = det_laptop if kind == "laptops" else det_dock
        lap = view.s.get("laptop") or {}
        dlg = QDialog(view); dlg.setWindowTitle("DockWatch · " + tr("m_laptop" if kind == "laptops" else "m_dock")); dlg.resize(940, 640)
        lay = QVBoxLayout(dlg)
        top_ = QHBoxLayout()
        ed = QLineEdit(); ed.setPlaceholderText(tr("pk_search")); ed.setClearButtonEnabled(True); top_.addWidget(ed, 3)
        brand = QComboBox(); brand.addItem(tr("pk_all_brands"), "")
        for b_ in sorted({(p.get("brand") or "").strip() for p in profs if p.get("brand")}, key=str.lower):
            brand.addItem(b_, b_)
        top_.addWidget(brand, 1)
        flt = QComboBox()
        if kind == "laptops":
            for k_, t_ in (("", "pk_all"), ("dock", "pk_f_dock"), ("gaming", "pk_f_gaming"), ("thin", "pk_f_thin"),
                           ("verified", "pk_f_verified"), ("mine", "pk_f_mine"), ("pc", "pk_f_pc")):
                flt.addItem(tr(t_), k_)
        else:
            for k_, t_ in (("", "pk_all"), ("fits", "pk_f_fits"), ("side", "pk_f_side"), ("usbc", "pk_f_usbc")):
                flt.addItem(tr(t_), k_)
        top_.addWidget(flt, 1)
        srt = QComboBox()
        for k_, t_ in (("name", "pk_s_name"), ("brand", "pk_s_brand"), ("size", "pk_s_size"), ("ports", "pk_s_ports")):
            srt.addItem(tr(t_), k_)
        top_.addWidget(srt, 1)
        lay.addLayout(top_)
        lst = QListWidget(); lst.setViewMode(QListView.IconMode); lst.setResizeMode(QListView.Adjust); lst.setMovement(QListView.Static)
        lst.setIconSize(QSize(176, 112)); lst.setGridSize(QSize(206, 188)); lst.setSpacing(6); lst.setWordWrap(True)
        lst.setUniformItemSizes(True)
        lay.addWidget(lst, 1)
        info = QLabel(" "); info.setWordWrap(True); info.setStyleSheet("color:#888;"); lay.addWidget(info)
        bot = QHBoxLayout(); bot.addStretch(1)
        cancel = QPushButton(tr("cancel")); ok = QPushButton(tr("pk_choose")); ok.setDefault(True)
        bot.addWidget(cancel); bot.addWidget(ok); lay.addLayout(bot)

        def gaming(p):
            return bool((p.get("top") or {}).get("kbd_light") == "rgb" or re.search(r"nitro|legion|loq|rog|tuf|omen|victus|katana|gaming", p.get("name", ""), re.I))

        def thin(p):
            return float(((p.get("top") or {}).get("body") or {}).get("h", [99])[0]) <= 13

        def tags(p):
            t = []
            if p.get("verified"):
                t.append("✓ " + tr("pk_t_verified"))
            if p.get("user"):
                t.append(tr("pk_t_mine"))
            if kind == "laptops" and p.get("dock_connector"):
                t.append(tr("pk_t_dock"))
            if p.get("desktop"):
                t.append(tr("pk_t_pc"))
            if kind == "docks" and lap and not dock_compat(p, lap, False):
                t.append("✓ " + tr("pk_t_fits"))
            if det and p.get("id") == det.get("id"):
                t.append("🔍 " + tr("pk_t_detected"))
            return t
        entries = [{"id": "auto", "name": tr("auto", x=(det or {}).get("name") or tr("not_found")), "auto": True}]
        if kind == "docks":
            entries.append({"id": "none", "name": tr("no_dock"), "none": True})
        entries += profs
        items = []
        for p in entries:
            it = QListWidgetItem()
            if p.get("auto") or p.get("none"):
                pm = QPixmap(176 * 2, 112 * 2); pm.setDevicePixelRatio(2); pm.fill(Qt.transparent)
                qq = QPainter(pm); qq.setRenderHint(QPainter.Antialiasing); qq.setPen(QPen(QColor("#6b7079"), 1.5, Qt.DashLine))
                qq.setBrush(Qt.NoBrush); qq.drawRoundedRect(QRectF(30, 22, 116, 68), 10, 10)
                qq.setFont(font(26)); qq.setPen(QColor("#9aa0a8")); qq.drawText(QRectF(30, 22, 116, 68), Qt.AlignCenter, "🔍" if p.get("auto") else "∅")
                qq.end(); it.setIcon(QIcon(pm))
            else:
                it.setIcon(QIcon(profile_thumb(p, kind)))  # быстрый эскиз, настоящее превью подгрузится
            t_ = tags(p) if not (p.get("auto") or p.get("none")) else []
            nm_ = re.sub(r"\s+—\s+draft$", "", p["name"])
            it.setText(("🔍 " if "🔍" in " ".join(t_) else "✓ " if any(x.startswith("✓") for x in t_) else "") + nm_)  # метки — в подсказке
            it.setData(Qt.UserRole, p["id"])
            it.setToolTip(nm_ + ("\n" + " · ".join(t_) if t_ else "") + ("\n" + p.get("note", "") if p.get("note") else ""))
            if p["id"] == cur:
                it.setSelected(True)
                f_ = it.font(); f_.setBold(True); it.setFont(f_)
            items.append((it, p)); lst.addItem(it)

        def score(p, how):
            if p.get("auto"):
                return (0, "")
            if p.get("none"):
                return (1, "")
            top = p.get("top") or {}
            return (2, {"name": p.get("name", "").lower(), "brand": ((p.get("brand") or "zz").lower(), p.get("name", "").lower()),
                        "size": (-float((top.get("size") or [0])[0]), p.get("name", "")),
                        "ports": (-len(p.get("ports", [])), p.get("name", ""))}[how])

        def refresh(*_):
            words = ed.text().lower().split()
            b_, f_, how = brand.currentData(), flt.currentData(), srt.currentData()
            for it, p in items:
                lst.takeItem(lst.row(it))
            shown = 0
            for it, p in sorted(items, key=lambda ip: score(ip[1], how)):
                special = p.get("auto") or p.get("none")
                hay = " ".join([p.get("name", ""), p.get("brand", "") or "", " ".join((p.get("match") or {}).get("dmi", []))]).lower()
                okk = special or (all(w in hay for w in words) and (not b_ or p.get("brand") == b_) and (
                    not f_ or (f_ == "dock" and p.get("dock_connector")) or (f_ == "gaming" and gaming(p)) or (f_ == "thin" and thin(p)) or
                    (f_ == "verified" and p.get("verified")) or (f_ == "mine" and p.get("user")) or (f_ == "pc" and p.get("desktop")) or
                    (f_ == "fits" and lap and not dock_compat(p, lap, False)) or (f_ == "side" and p.get("connector") not in (None, "usb-c")) or
                    (f_ == "usbc" and p.get("connector") == "usb-c")))
                if okk and (special and (words or b_ or f_)):
                    okk = False  # при поиске/фильтре «Авто» и «Без дока» не мешают
                if okk:
                    lst.addItem(it); shown += 0 if special else 1
                    if p["id"] == cur:
                        it.setSelected(True)
            info.setText(tr("pk_shown", n=shown, m=len(profs)))
        for w_ in (brand, flt, srt):
            w_.currentIndexChanged.connect(refresh)
        ed.textChanged.connect(refresh)

        def choose(item=None):
            item = item or lst.currentItem() or (lst.selectedItems() or [None])[0]
            if item is None:
                return
            dlg.accept(); apply(**{key: item.data(Qt.UserRole)})
        lst.itemDoubleClicked.connect(choose); ok.clicked.connect(lambda: choose()); cancel.clicked.connect(dlg.reject)
        lst.currentItemChanged.connect(lambda it, _p: info.setText(it.toolTip().replace("\n", " — ")) if it else None)
        lst.setIconSize(QSize(200, 136)); lst.setGridSize(QSize(224, 246))
        queue_ = [(it, p) for it, p in items if not (p.get("auto") or p.get("none"))]

        def load_next():  # настоящие превью по одному, чтобы окно открылось сразу
            if not queue_ or not dlg.isVisible():
                return
            it, p = queue_.pop(0)
            it.setIcon(QIcon(render_thumb(p, kind)))
            QTimer.singleShot(1, load_next)
        QTimer.singleShot(60, load_next)
        hovered = {"it": None, "p": None, "t": 0.0, "dir": 0, "a": {}}  # a: item → текущая доля «спереди» 0..1
        anim_ = QTimer(dlg); anim_.setInterval(16)

        def blend(p, a):
            back, front = render_thumb(p, kind), render_thumb(p, kind, front=True)
            if a <= 0:
                return back
            if a >= 1:
                return front
            out = QPixmap(back.size()); out.setDevicePixelRatio(back.devicePixelRatio()); out.fill(Qt.transparent)
            qq = QPainter(out); qq.setOpacity(1 - a); qq.drawPixmap(0, 0, back); qq.setOpacity(a); qq.drawPixmap(0, 0, front); qq.end()
            return out

        def tick_():  # плавный переход: через полсекунды наведения — к виду спереди, ушли — обратно
            now = time.monotonic(); busy = False
            for it, p in items:
                if p.get("auto") or p.get("none"):
                    continue
                a = hovered["a"].get(id(it), 0.0)
                want = 1.0 if (it is hovered["it"] and now - hovered["t"] >= 0.5) else 0.0
                if it is hovered["it"] and want == 0.0:
                    busy = True  # ждём полсекунды
                if a != want:
                    a = min(want, a + 0.06) if want > a else max(want, a - 0.08)
                    hovered["a"][id(it)] = a
                    it.setIcon(QIcon(blend(p, a)))
                    busy = True
            if not busy:
                anim_.stop()
        anim_.timeout.connect(tick_)

        def on_hover(it):  # наведение (или уход мыши — it=None): запускаем переход
            if it is not hovered["it"]:
                hovered.update(it=it, t=time.monotonic())
                anim_.start()
        from PySide6.QtCore import QObject

        class HoverWatch(QObject):
            def eventFilter(self, o, ev):
                if ev.type() == QEvent.MouseMove:
                    on_hover(lst.itemAt(ev.position().toPoint()))
                elif ev.type() == QEvent.Leave:
                    on_hover(None)
                return False
        lst.setMouseTracking(True); lst.viewport().setMouseTracking(True)
        watch_ = HoverWatch(dlg); lst.viewport().installEventFilter(watch_)
        refresh(); ed.setFocus()
        dlg.exec()

    def command_palette():
        """Ctrl+K: все пункты меню (и подменю) в одном списке с поиском — набрал пару букв, Enter."""
        from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem
        tmp = QMenu(view); populate(tmp, in_window=True)
        acts = []

        def walk(m_, path):
            for a_ in m_.actions():
                if a_.isSeparator() or not a_.isEnabled():
                    continue
                if a_.menu():
                    walk(a_.menu(), path + [a_.text()])
                elif a_.text():
                    acts.append((" › ".join(path + [a_.text()]), a_))
        walk(tmp, [])
        dlg = QDialog(view); dlg.setWindowTitle("DockWatch"); dlg.resize(520, 420)
        lay = QVBoxLayout(dlg)
        ed = QLineEdit(); ed.setPlaceholderText(tr("palette_hint")); lay.addWidget(ed)
        lst = QListWidget(); lay.addWidget(lst)

        def fill(txt=""):
            lst.clear()
            words = txt.lower().split()
            for title, a_ in acts:
                if all(w in title.lower() for w in words):
                    it = QListWidgetItem(("✓ " if a_.isCheckable() and a_.isChecked() else "   ") + title)
                    it.setData(Qt.UserRole + 1, acts.index((title, a_))); lst.addItem(it)
            if lst.count():
                lst.setCurrentRow(0)

        def run(item=None):
            item = item or lst.currentItem()
            if item is None:
                return
            a_ = acts[item.data(Qt.UserRole + 1)][1]
            dlg.accept()
            a_.trigger()
        ed.textChanged.connect(fill); ed.returnPressed.connect(run); lst.itemActivated.connect(run)

        def key_(e, orig=ed.keyPressEvent):  # стрелки вверх/вниз из поля поиска двигают выбор в списке
            if e.key() in (Qt.Key_Down, Qt.Key_Up) and lst.count():
                lst.setCurrentRow(max(0, min(lst.count() - 1, lst.currentRow() + (1 if e.key() == Qt.Key_Down else -1))))
            else:
                orig(e)
        ed.keyPressEvent = key_
        fill(); ed.setFocus(); dlg.exec()

    def battery_window():
        """Батарея: график заряда за сутки/неделю, периоды без сети (отключения света) красным, сколько ещё продержится."""
        from PySide6.QtWidgets import QHBoxLayout, QPushButton, QButtonGroup
        dlg = QDialog(view); dlg.setWindowTitle("dockwatch — " + tr("bw_title")); dlg.resize(720, 430)
        lay = QVBoxLayout(dlg)
        head = QLabel(); head.setTextFormat(Qt.RichText); head.setStyleSheet("font-size:15px;"); lay.addWidget(head)
        sub = QLabel(); sub.setStyleSheet("color:#888;"); sub.setWordWrap(True); lay.addWidget(sub)
        state = {"hours": 24}

        def hm(sec):
            sec = int(sec); return tr("h_m", h=sec // 3600, m=sec % 3600 // 60)

        class Chart(QWidget):
            def paintEvent(self, ev):
                q = QPainter(self); q.setRenderHint(QPainter.Antialiasing)
                W_, H_ = self.width(), self.height()
                L, R, T, B = 36, 10, 8, 22
                cw, ch = W_ - L - R, H_ - T - B
                now = time.time(); t0 = now - state["hours"] * 3600
                hist = bat_history(state["hours"])
                plan = [sp_ for sp_ in _OUTAGE["spans"] if sp_[1] > now and sp_[0] < now + 12 * 3600] if state["hours"] <= 24 else []
                t1 = now + (6 * 3600 if plan else 0)  # с графіком — ещё 6 часов вперёд
                X = lambda t: L + (t - t0) / (t1 - t0) * cw
                Y = lambda p: T + ch * (1 - p / 100)
                q.setPen(QPen(QColor(DIM.red(), DIM.green(), DIM.blue(), 50), 1))
                q.setFont(font(9))
                for p_ in (0, 25, 50, 75, 100):  # сетка
                    q.drawLine(QPointF(L, Y(p_)), QPointF(L + cw, Y(p_)))
                    q.setPen(DIM); q.drawText(QRectF(0, Y(p_) - 7, L - 6, 14), Qt.AlignRight | Qt.AlignVCenter, f"{p_}%")
                    q.setPen(QPen(QColor(DIM.red(), DIM.green(), DIM.blue(), 50), 1))
                step = 3 * 3600 if state["hours"] <= 24 else 86400
                tt = (int(t0) // step + 1) * step
                while tt < t1:  # подписи времени
                    lt = time.localtime(tt)
                    x_ = X(tt); q.drawLine(QPointF(x_, T), QPointF(x_, T + ch))
                    q.setPen(DIM)
                    q.drawText(QRectF(x_ - 30, T + ch + 4, 60, 14), Qt.AlignCenter,
                               time.strftime("%H:%M" if state["hours"] <= 24 else "%d.%m", lt))
                    q.setPen(QPen(QColor(DIM.red(), DIM.green(), DIM.blue(), 50), 1))
                    tt += step
                if state.get("limit"):  # порог заряда (заряжается только до N%)
                    q.setPen(QPen(QColor("#3fb950"), 1, Qt.DashLine)); q.drawLine(QPointF(L, Y(state["limit"])), QPointF(L + cw, Y(state["limit"])))
                if plan:  # впереди по графіку — штриховка; линия «сейчас»
                    for a_, b_, k_ in plan:
                        xa, xb = X(max(a_, now)), X(min(b_, t1))
                        if xb > xa:
                            q.fillRect(QRectF(xa, T, xb - xa, ch), QBrush(QColor(RED.red(), RED.green(), RED.blue(), 110 if k_ == "off" else 55),
                                                                          Qt.BDiagPattern))
                    q.setPen(QPen(DIM, 1, Qt.DashLine)); q.drawLine(QPointF(X(now), T), QPointF(X(now), T + ch))
                for a_, b_, _pa, _pb in bat_spans(hist):  # без сети — красная подложка
                    q.fillRect(QRectF(X(a_), T, max(1.5, X(b_) - X(a_)), ch), QColor(RED.red(), RED.green(), RED.blue(), 45))
                if len(hist) >= 2:
                    segs, cur = [], [hist[0]]
                    for h_ in hist[1:]:
                        if h_[0] - cur[-1][0] > 600:  # сон/выключение — разрыв линии
                            segs.append(cur); cur = []
                        cur.append(h_)
                    segs.append(cur)
                    acc_ = QColor(RED) if not hist[-1][2] else QColor("#3fb950")
                    for sg in segs:
                        if len(sg) < 2:
                            continue
                        path = QPainterPath(QPointF(X(sg[0][0]), Y(sg[0][1])))
                        for h_ in sg[1:]:
                            path.lineTo(X(h_[0]), Y(h_[1]))
                        fill = QPainterPath(path); fill.lineTo(X(sg[-1][0]), Y(0)); fill.lineTo(X(sg[0][0]), Y(0)); fill.closeSubpath()
                        g_ = QLinearGradient(0, T, 0, T + ch)
                        c1 = QColor(acc_); c1.setAlpha(90); c2 = QColor(acc_); c2.setAlpha(5)
                        g_.setColorAt(0, c1); g_.setColorAt(1, c2)
                        q.fillPath(fill, QBrush(g_))
                        q.setPen(QPen(QColor("#3fb950"), 2)); q.drawPath(path)
                        q.setPen(QPen(RED, 2.4))  # разряд без сети — красным поверх
                        for h1, h2 in zip(sg, sg[1:]):
                            if not h2[2]:
                                q.drawLine(QPointF(X(h1[0]), Y(h1[1])), QPointF(X(h2[0]), Y(h2[1])))
                    q.setBrush(acc_); q.setPen(Qt.NoPen); q.drawEllipse(QPointF(X(hist[-1][0]), Y(hist[-1][1])), 4, 4)
                else:
                    q.setPen(DIM); q.drawText(QRectF(L, T, cw, ch), Qt.AlignCenter | Qt.TextWordWrap, tr("bw_empty"))
                q.end()
        chart = Chart(); chart.setMinimumHeight(240); lay.addWidget(chart, 1)
        leg = QLabel(tr("bw_legend") + ("; " + tr("bw_hatch") if _OUTAGE["spans"] else ""))
        leg.setStyleSheet("color:#888;font-size:11px;"); lay.addWidget(leg)
        cuts = QLabel(); cuts.setTextFormat(Qt.RichText); lay.addWidget(cuts)  # последние периоды без сети списком
        row = QHBoxLayout(); grp = QButtonGroup(dlg)
        for hrs, key in ((24, "bw_24h"), (24 * 7, "bw_7d")):
            b_ = QPushButton(tr(key)); b_.setCheckable(True); b_.setChecked(hrs == 24); grp.addButton(b_); row.addWidget(b_)
            b_.clicked.connect(lambda _=False, h=hrs: (state.update(hours=h), refresh()))
        row.addStretch(1)
        cl = QPushButton(tr("close")); cl.clicked.connect(dlg.reject); row.addWidget(cl); lay.addLayout(row)

        def refresh():
            pw = power(); hist = bat_history(state["hours"])
            pct = pw.get("pct") or "?"
            col = "#3fb950" if pw.get("ac") else RED.name()
            txt = f"<b style='font-size:22px;color:{col}'>{pct}%</b>&nbsp;&nbsp;" + (
                tr("bw_now_ac", w=pw.get("watts") or 0) if pw.get("ac") else tr("bw_now_bat", w=pw.get("watts") or 0))
            est = bat_estimate(bat_history(1), pw)
            if est:
                txt += " · " + tr("bw_left", t=hm(est * 3600))
            head.setText(txt)
            spans = bat_spans(hist)
            lines = []
            bi = battery_info()
            if bi.get("wear") is not None:
                lines.append(tr("bw_health", w=bi["wear"], c=bi.get("cycles") or "?")
                             + (" · " + tr("bw_limit", p=bi["limit"]) if bi.get("limit") else ""))
            state["limit"] = bi.get("limit")
            if spans:
                tot = sum(b_ - a_ for a_, b_, _x, _y in spans)
                lg = max(spans, key=lambda s_: s_[1] - s_[0])
                lines.append(tr("bw_offline", p=tr("bw_24h" if state["hours"] <= 24 else "bw_7d").lower(), n=len(spans), t=hm(tot))
                             + ", " + tr("bw_longest", t=hm(lg[1] - lg[0]), a=lg[2], b=lg[3]))
            sub.setText("\n".join(lines)); chart.update()
            rows_ = []
            if state["hours"] > 24 and spans:  # неделя: сколько часов без сети по дням
                per_day = {}
                for a_, b_, _pa, _pb in spans:
                    d_ = time.strftime("%d.%m", time.localtime(a_))
                    per_day[d_] = per_day.get(d_, 0) + (b_ - a_)
                rows_.append("<tr><td></td><td colspan='3' style='color:#888'>" + " · ".join(
                    f"{d_}: <b>{hm(v_)}</b>" for d_, v_ in per_day.items()) + "</td></tr>")
            for a_, b_, pa, pb in reversed(spans[-6:]):
                same = time.strftime("%d.%m", time.localtime(a_)) == time.strftime("%d.%m")
                t0_ = time.strftime("%H:%M" if same else "%d.%m %H:%M", time.localtime(a_))
                rows_.append(f"<tr><td style='color:{RED.name()}'>⚡</td><td>{t0_}–{time.strftime('%H:%M', time.localtime(b_))}</td>"
                             f"<td style='padding-left:14px'>{hm(b_ - a_)}</td><td style='padding-left:14px;color:#888'>{pa}% → {pb}%</td></tr>")
            plan_ = [(a_, b_, k_) for a_, b_, k_ in _OUTAGE["spans"] if b_ > time.time()]
            if plan_:  # по графіку впереди (сегодня/завтра)
                rows_.insert(0, f"<tr><td></td><td colspan='3' style='color:#888;padding-top:4px'>{tr('og_plan')}: " + ", ".join(
                    time.strftime("%H:%M", time.localtime(a_)) + "–" + time.strftime("%H:%M", time.localtime(b_)) + ("?" if k_ == "maybe" else "")
                    for a_, b_, k_ in plan_[:5]) + "</td></tr>")
            cuts.setText(f"<table cellspacing='0' cellpadding='2'>{''.join(rows_)}</table>" if rows_ else "")
        refresh()
        tm = QTimer(dlg); tm.timeout.connect(refresh); tm.start(30000)
        if not _OUTAGE["spans"] and PLUGINS:
            QTimer.singleShot(3000, refresh)  # графік мог ещё не скачаться
        dlg.exec()

    def mouse_window():
        """Окно мыши SinoWealth: заряд и прошивка; частота опроса, ступени DPI с цветами индикатора и текущая ступень —
        меняются и записываются прямо в мышь (сохраняются в ней самой). «Вернуть как было» — исходные настройки."""
        from PySide6.QtWidgets import QHBoxLayout, QPushButton, QRadioButton, QButtonGroup, QColorDialog, QFrame
        st = sw_mouse_status()
        dlg = QDialog(view); dlg.setWindowTitle("dockwatch — " + tr("m_mouse").rstrip("…")); dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg); lay.setSpacing(10)
        editor = bool(st) and st.get("error") != "permission" and st.get("linked") is not False
        if not st:
            lay.addWidget(QLabel(tr("mouse_none")))
        elif st.get("error") == "permission":
            lab = QLabel(tr("mouse_perm")); lab.setWordWrap(True); lab.setTextInteractionFlags(Qt.TextSelectableByMouse); lay.addWidget(lab)
        elif st.get("linked") is False:
            lay.addWidget(QLabel(tr("mouse_off")))
        else:
            acc = RED.name() if RED is not None else "#d71921"
            head = QHBoxLayout()
            title = QLabel("🖱 " + (SW_MODELS.get(st.get("firmware")) or "SinoWealth") + (f"  <span style='color:#888'>fw {st['firmware']}</span>" if st.get("firmware") else ""))
            title.setTextFormat(Qt.RichText); title.setStyleSheet("font-size:15px;font-weight:600;"); head.addWidget(title); head.addStretch(1)
            if st.get("battery") is not None or st.get("charging"):
                b = st.get("battery")
                col = "#3fb950" if (b or 100) > 40 else "#d29922" if (b or 100) > 15 else "#f85149"
                est_ = mouse_estimate() if not st.get("charging") else None
                bl = QLabel(("🔌 " if st.get("charging") else "🔋 ") + (f"{b}%" if b is not None else tr("Charging"))
                            + (" · " + tr("mouse_days", n=max(1, round(est_))) if est_ else ""))
                bl.setStyleSheet(f"color:{col};font-weight:600;"); head.addWidget(bl)
            lay.addLayout(head)

            def sep():
                f_ = QFrame(); f_.setFrameShape(QFrame.HLine); f_.setStyleSheet("color:#3333"); return f_
            lay.addWidget(sep())
            # частота опроса — сегменты
            prow = QHBoxLayout(); prow.addWidget(QLabel(tr("mouse_poll"))); prow.addStretch(1)
            pgroup = QButtonGroup(dlg); pgroup.setExclusive(True)
            seg_css = ("QPushButton{padding:5px 12px;border:1px solid #555;border-radius:0;}"
                       f"QPushButton:checked{{background:{acc};color:white;border-color:{acc};font-weight:600;}}")
            for i, hz in enumerate((125, 250, 500, 1000)):
                b_ = QPushButton(f"{hz}"); b_.setCheckable(True); b_.setChecked(hz == st.get("polling"))
                b_.setStyleSheet(seg_css + ("QPushButton{border-top-left-radius:6px;border-bottom-left-radius:6px;}" if i == 0 else
                                             "QPushButton{border-top-right-radius:6px;border-bottom-right-radius:6px;}" if i == 3 else ""))
                b_.setProperty("hz", hz); pgroup.addButton(b_); prow.addWidget(b_)
            prow.addWidget(QLabel(tr("hz"))); lay.addLayout(prow)
            lay.addWidget(sep())
            # ступени DPI
            lay.addWidget(QLabel(f"<b>{tr('mouse_stages')}</b>"))
            tip = QLabel(tr("mouse_stage_tip")); tip.setWordWrap(True); tip.setStyleSheet("color:#888;font-size:11px;"); lay.addWidget(tip)
            grid = QVBoxLayout(); grid.setSpacing(4); lay.addLayout(grid)
            agroup = QButtonGroup(dlg); agroup.setExclusive(True)
            rows = []

            def add_row(dpi, color, active=False):
                if len(rows) >= SW_MAX_STAGES:
                    return
                w_ = QWidget(); h_ = QHBoxLayout(w_); h_.setContentsMargins(0, 0, 0, 0)
                rb = QRadioButton(); rb.setChecked(active); agroup.addButton(rb); h_.addWidget(rb)
                num = QLabel(f"{len(rows) + 1}"); num.setMinimumWidth(14); num.setStyleSheet("color:#888;"); h_.addWidget(num)
                sp = QSpinBox(); sp.setRange(100, SW_DPI_MAX); sp.setSingleStep(100); sp.setValue(dpi); sp.setSuffix(" DPI")
                sp.setMinimumWidth(130); sp.setKeyboardTracking(False); h_.addWidget(sp)
                cb = QPushButton(); cb.setFixedSize(28, 22); cb.setProperty("c", color)

                def paint(c_=None, cb=cb):
                    cb.setStyleSheet(f"background:{cb.property('c')};border:1px solid #777;border-radius:5px;")
                paint()

                def pick_color(_=False, cb=cb):
                    c_ = QColorDialog.getColor(QColor(cb.property("c")), dlg)
                    if c_.isValid():
                        cb.setProperty("c", c_.name()); paint(cb=cb)
                cb.clicked.connect(pick_color); h_.addWidget(cb)
                bar = QLabel(); bar.setFixedHeight(6); h_.addWidget(bar, 1)

                def upd_bar(v=None, bar=bar, sp=sp):
                    frac = min(1.0, sp.value() / 26000)
                    bar.setStyleSheet(f"background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {acc},stop:{frac:.3f} {acc},"
                                      f"stop:{min(1.0, frac + 0.001):.3f} rgba(128,128,136,90),stop:1 rgba(128,128,136,90));border-radius:3px;")
                sp.valueChanged.connect(upd_bar); upd_bar()
                rm = QPushButton("✕"); rm.setFixedSize(26, 24); rm.setFlat(True); rm.setStyleSheet("padding:0;color:#888;")
                h_.addWidget(rm)
                row = {"w": w_, "rb": rb, "sp": sp, "cb": cb, "num": num}

                def remove(_=False, row=row):
                    if len(rows) <= 1:
                        return
                    rows.remove(row); agroup.removeButton(row["rb"]); row["w"].deleteLater()
                    for i_, r_ in enumerate(rows):
                        r_["num"].setText(str(i_ + 1))
                    if not any(r_["rb"].isChecked() for r_ in rows):
                        rows[0]["rb"].setChecked(True)
                    add_b.setEnabled(True)
                rm.clicked.connect(remove)
                rows.append(row); grid.addWidget(w_)
            cols = st.get("colors") or []
            for i, v in enumerate(st.get("dpi_stages") or []):
                add_row(v, cols[i] if i < len(cols) else "#ffffff", i == st.get("active"))
            add_b = QPushButton(tr("mouse_add")); add_b.setFlat(True)

            def add_clicked():
                last = rows[-1]["sp"].value() if rows else 800
                add_row(min(SW_DPI_MAX, last * 2 // 100 * 100), "#ffffff")
                add_b.setEnabled(len(rows) < SW_MAX_STAGES)
            add_b.clicked.connect(add_clicked); add_b.setEnabled(len(rows) < SW_MAX_STAGES)
            lay.addWidget(add_b, 0, Qt.AlignLeft)
            lt0 = st.get("light")
            light_ui = {"dirty": False}
            if lt0:
                from PySide6.QtWidgets import QComboBox, QSlider
                lay.addWidget(sep())
                lay.addWidget(QLabel(f"<b>{tr('mouse_light')}</b>"))
                modes = {k: dict(v, colors=list(v.get("colors") or [])) for k, v in lt0["modes"].items()}
                fx = QComboBox()
                for code, (key, *_r) in SW_EFFECTS.items():
                    fx.addItem(tr(key), code)
                if lt0["effect"] not in SW_EFFECTS:
                    fx.addItem(f"#{lt0['effect']}", lt0["effect"])
                fx.setCurrentIndex(max(0, fx.findData(lt0["effect"])))
                lay.addWidget(fx)
                lform = QFormLayout(); lform.setHorizontalSpacing(14); lay.addLayout(lform)
                bright = QSlider(Qt.Horizontal); bright.setRange(1, 4); bright.setPageStep(1); bright.setTickPosition(QSlider.TicksBelow)
                speed = QSlider(Qt.Horizontal); speed.setRange(1, 3); speed.setPageStep(1); speed.setTickPosition(QSlider.TicksBelow)
                crow_w = QWidget(); crow = QHBoxLayout(crow_w); crow.setContentsMargins(0, 0, 0, 0); crow.setSpacing(4)
                lform.addRow(tr("mouse_bright"), bright); lform.addRow(tr("mouse_speed"), speed); lform.addRow(tr("mouse_lcolors"), crow_w)
                light_ui["cbs"] = []

                def cur_fx():
                    return fx.currentData()

                def load_fx(_=None):
                    code = cur_fx(); m = modes.get(code, {}); spec = SW_EFFECTS.get(code, ("", None, None, False))
                    light_ui["loading"] = True
                    bright.setValue(min(4, max(1, m.get("brightness") or 4))); speed.setValue(min(3, max(1, m.get("speed") or 2)))
                    for w_ in (bright, lform.labelForField(bright)):
                        w_.setVisible(bool(spec[1]))
                    for w_ in (speed, lform.labelForField(speed)):
                        w_.setVisible(bool(spec[3]))
                    while light_ui["cbs"]:
                        light_ui["cbs"].pop().deleteLater()
                    for i_, c_ in enumerate(m.get("colors") or []):
                        cb_ = QPushButton(); cb_.setFixedSize(28, 22); cb_.setProperty("c", c_)
                        cb_.setStyleSheet(f"background:{c_};border:1px solid #777;border-radius:5px;")

                        def pick(_=False, cb_=cb_, i_=i_, code=code):
                            c2 = QColorDialog.getColor(QColor(cb_.property("c")), dlg)
                            if c2.isValid():
                                cb_.setProperty("c", c2.name()); modes[code]["colors"][i_] = c2.name(); light_ui["dirty"] = True
                                cb_.setStyleSheet(f"background:{c2.name()};border:1px solid #777;border-radius:5px;")
                        cb_.clicked.connect(pick); crow.addWidget(cb_); light_ui["cbs"].append(cb_)
                    if code == 3 and len(m.get("colors") or []) < 7:  # своё дыхание — до 7 цветов
                        add_c = QPushButton("+"); add_c.setFixedSize(28, 22)

                        def more(_=False, code=code):
                            modes[code]["colors"].append("#ffffff"); light_ui["dirty"] = True; load_fx()
                        add_c.clicked.connect(more); crow.addWidget(add_c); light_ui["cbs"].append(add_c)
                    if code == 3 and len(m.get("colors") or []) > 1:
                        rm_c = QPushButton("−"); rm_c.setFixedSize(28, 22)

                        def less(_=False, code=code):
                            modes[code]["colors"].pop(); light_ui["dirty"] = True; load_fx()
                        rm_c.clicked.connect(less); crow.addWidget(rm_c); light_ui["cbs"].append(rm_c)
                    crow_w.setVisible(bool(m.get("colors")))
                    lform.labelForField(crow_w).setVisible(bool(m.get("colors")))
                    light_ui["loading"] = False

                def touched(_=None):
                    if not light_ui.get("loading"):
                        light_ui["dirty"] = True
                        m = modes.setdefault(cur_fx(), {})
                        m["brightness"], m["speed"] = bright.value(), speed.value()
                fx.currentIndexChanged.connect(lambda _i: (load_fx(), touched()))
                bright.valueChanged.connect(touched); speed.valueChanged.connect(touched)
                load_fx()

                def light_value():
                    code = cur_fx(); m = modes.get(code, {}); spec = SW_EFFECTS.get(code)
                    if not spec:
                        return None
                    return {"effect": code, "brightness": bright.value() if spec[1] else None,
                            "speed": speed.value() if spec[3] else None, "colors": m.get("colors") if spec[2] else None}
                light_ui["value"] = light_value
            lay.addWidget(sep())
            status = QLabel(" "); status.setWordWrap(True); lay.addWidget(status)
            brow = QHBoxLayout()
            restore_b = QPushButton(tr("mouse_restore")); restore_b.setToolTip(tr("mouse_restore_tip"))
            restore_b.setEnabled(os.path.exists(SW_BACKUP)); brow.addWidget(restore_b); brow.addStretch(1)
            close_b = QPushButton(tr("close")); close_b.clicked.connect(dlg.reject); brow.addWidget(close_b)
            apply_b = QPushButton(tr("mouse_apply")); apply_b.setDefault(True)
            apply_b.setStyleSheet(f"QPushButton{{background:{acc};color:white;padding:6px 16px;border-radius:6px;font-weight:600;}}")
            brow.addWidget(apply_b); lay.addLayout(brow)

            def show_result(newst, err):
                if err:
                    e_ = {"off": tr("mouse_err_off"), "verify": tr("mouse_err_verify"), "permission": tr("mouse_perm"),
                          "none": tr("mouse_none")}.get(err, err)
                    status.setStyleSheet("color:#f85149;"); status.setText(tr("mouse_err", e=e_))
                else:
                    status.setStyleSheet("color:#3fb950;"); status.setText(tr("mouse_saved"))
                    log_event("mouse settings written")
                restore_b.setEnabled(os.path.exists(SW_BACKUP))
                if newst and newst.get("dpi_stages"):
                    while rows:
                        r_ = rows.pop(); agroup.removeButton(r_["rb"]); r_["w"].deleteLater()
                    for i, v in enumerate(newst["dpi_stages"]):
                        add_row(v, (newst.get("colors") or ["#ffffff"] * 8)[i], i == newst.get("active"))
                    for b_ in pgroup.buttons():
                        b_.setChecked(b_.property("hz") == newst.get("polling"))
                    add_b.setEnabled(len(rows) < SW_MAX_STAGES)
                refresh_ev.set()

            def apply():
                hz = next((b_.property("hz") for b_ in pgroup.buttons() if b_.isChecked()), None)
                act = next((i for i, r_ in enumerate(rows) if r_["rb"].isChecked()), 0)
                status.setStyleSheet("color:#888;"); status.setText("…"); QApplication.processEvents()
                extra_ = {}
                if light_ui.get("dirty") and light_ui.get("value"):
                    lv = light_ui["value"]()
                    if lv:
                        extra_["light"] = lv
                show_result(*sw_apply(polling=hz, stages=[r_["sp"].value() for r_ in rows], active=act,
                                      colors=[r_["cb"].property("c") for r_ in rows], **extra_))
                light_ui["dirty"] = False

            def restore():
                status.setStyleSheet("color:#888;"); status.setText("…"); QApplication.processEvents()
                show_result(*sw_apply(restore=True))
            apply_b.clicked.connect(apply); restore_b.clicked.connect(restore)
        if not editor:
            bb = QDialogButtonBox(QDialogButtonBox.Close); bb.rejected.connect(dlg.reject); bb.accepted.connect(dlg.accept); lay.addWidget(bb)
        dlg.exec()

    def do_eject(label, disks):
        err = next((e for e in (eject_disk(d) for d in disks) if e), "")
        notify(tr("eject_fail", x=label, e=err) if err else tr("ejected", x=label))
        log_event(("eject failed " if err else "ejected ") + label)

    def tick():
        """Обновить окно: свежий снимок готовит фоновый поток (опрос железа может быть медленным, особенно на Windows)."""
        refresh_ev.set()

    def _tick(s=None):
        s = s or snapshot()
        prev = state["prev"]
        ev = diff(prev, s)
        state["prev"] = s
        view.update_state(s, ev)
        plugin_call("on_tick", s, ev, ctx)
        for cat, a in alerts(s, prev, state.setdefault("alerts", {}), load_config()):
            log_event(a)
            view.log.insert(0, time.strftime("%H:%M:%S  ") + a)
            view.refresh_events()
            notify(a, cat)
        if prev and load_config().get("saver_on_battery") and str((s.get("power") or {}).get("pct") or "").isdigit():
            was_ac, ac_ = (prev.get("power") or {}).get("ac"), (s.get("power") or {}).get("ac")
            if was_ac and not ac_:  # пропала сеть — энергосбережение, запомнить прежний профиль
                cur_ = power_profile()
                if cur_ and cur_ != "power-saver":
                    state["saver_prev"] = cur_
                    power_profile("power-saver"); view.profile = "power-saver"
                    view.log.insert(0, time.strftime("%H:%M:%S  ") + tr("saver_on"))
            elif not was_ac and ac_ and state.get("saver_prev"):  # вернулась — прежний профиль
                power_profile(state.pop("saver_prev")); view.profile = power_profile()
                view.log.insert(0, time.strftime("%H:%M:%S  ") + tr("saver_off"))
        acts_ = load_config().get("on_plug") or {}
        if prev and acts_:  # своя команда при подключении устройства (Настройки → Устройства)
            for k_ in set((s.get("devs") or {})) - set((prev.get("devs") or {})):
                if acts_.get(k_):
                    log_event(f"on_plug {k_}: {acts_[k_]}")
                    try:
                        subprocess.Popen(acts_[k_], shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not IS_WIN)
                    except OSError:
                        pass
        thr_ = int(load_config().get("sleep_at") or 0)
        pw2_ = s.get("power") or {}
        if thr_ and not pw2_.get("ac") and str(pw2_.get("pct") or "").isdigit() and int(pw2_["pct"]) <= thr_:
            if not state.get("sleep_warned"):  # предупредить и через минуту усыпить, если сеть так и не появилась
                state["sleep_warned"] = time.time()
                notify(tr("al_sleep", p=pw2_["pct"]), "battery")
            elif time.time() - state["sleep_warned"] > 60 and not state.get("slept"):
                state["slept"] = True
                log_event(f"suspend at {pw2_['pct']}% on battery")
                if IS_WIN:
                    subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], stderr=subprocess.DEVNULL)
                else:  # systemd, elogind (Artix, Gentoo OpenRC), runit на Void (zzz)
                    import shutil
                    for cmd_ in (["systemctl", "suspend"], ["loginctl", "suspend"], ["zzz"]):
                        if shutil.which(cmd_[0]) and subprocess.run(cmd_, capture_output=True, timeout=10).returncode == 0:
                            break
        elif pw2_.get("ac"):
            state.pop("sleep_warned", None); state.pop("slept", None)
        if view.cal:
            cal_step(s)
        else:
            ask_check(s)
        for e in ev:
            log_event(e)
        if ev:
            blink()
            if load_config().get("sound", True) and not in_quiet_hours(load_config()):
                chime("in" if any(e.startswith("🔴") for e in ev) else "out")
        elif load_config().get("lid_on") and lid_dot_writable() and rd(LID_DOT) != "1" and not state.get("blinking_until", 0) > s["ts"]:
            lid_dot(True)  # держим точку включённой (после сна система её гасит)
        # «не забудь флешку»: сняли с дока или закрыли крышку, а носитель всё ещё смонтирован
        if prev and ((prev["docked"] and not s["docked"]) or (not prev.get("lid_closed") and s.get("lid_closed"))):
            left = [pt["label"] for pt in prev["ports"].values() if any(mounted(d) for d in pt.get("disks", []))]
            if left:
                notify(tr("forgot", x=", ".join(left)), "forgot")
        if tray:
            pwt_ = s.get("power") or {}
            # значок и подсказку — только при изменении: каждый setIcon трея KDE (StatusNotifierItem) копит картинки в
            # памяти Qt (+~0.3 МБ/мин при опросе раз в 3 с) и шлёт сигнал по D-Bus панели
            ikey_ = (s["busy"], s["docked"], str(pwt_.get("pct") or "").isdigit() and not pwt_.get("ac"))
            if state.get("tray_icon") != ikey_:
                state["tray_icon"] = ikey_
                tray.setIcon(tray_icon(*ikey_))
            tip_ = [f"dockwatch · {dock_word(s)} · {tr('busy', n=s['busy'], m=s['total'])}"]
            pw_ = s.get("power") or {}
            if str(pw_.get("pct") or "").isdigit():
                tip_.append(("🔌 " if pw_.get("ac") else "🔋 ") + f"{pw_['pct']}%" + (f" · {pw_['watts']} {tr('W')}" if pw_.get("watts") else ""))
            tip_ += [f"{ {'mouse': '🖱', 'keyboard': '⌨', 'gamepad': '🎮'}.get(p_['kind'], '•') } {p_['name'].split(' · ')[0]} · {p_['bat']}%"
                     for p_ in s.get("periph", []) if p_.get("bat") is not None]  # заряд периферии — видно, не открывая окно
            og_ = s.get("outage")
            if og_ and og_[0] - time.time() < 20 * 3600:
                tip_.append("⚡ " + (tr("og_now", e=time.strftime("%H:%M", time.localtime(og_[1]))) if og_[0] <= time.time() else
                                    tr("og_next", a=time.strftime("%H:%M", time.localtime(og_[0])), b=time.strftime("%H:%M", time.localtime(og_[1])))))
            if state.get("tray_tip") != tip_:
                state["tray_tip"] = tip_
                tray.setToolTip("\n".join(tip_))
            ncfg = load_config()
            if ncfg.get("notifications", True) and ncfg.get("notify", {}).get("plug", True):
                for e in ev[:3]:
                    tray.showMessage("dockwatch", e, QSystemTrayIcon.Information, 4000)
        if s["ts"] - state.get("theme_ts", 0) > 10:
            state["theme_ts"] = s["ts"]
            theme_sync()
        if s.get("power_profile") is not None:  # профиль питания читает фоновый поток (powerprofilesctl ~0.2 с)
            view.profile = s["power_profile"]

    def apply(**kw):
        global LANG
        cfg = load_config()
        cfg.update(kw)
        save_config(cfg)
        if "lang" in kw:
            LANG = kw["lang"]  # журнал событий не трогаем — он уже записан на прежнем языке
        state["prev"] = None  # смена языка/профиля — не событие подключения
        tick()

    def populate(menu, in_window=False):
        menu.clear()
        cfg = load_config()
        if not in_window:
            menu.addAction(tr("m_show"), lambda: (view.show(), view.raise_(), view.activateWindow()))
        menu.addAction(tr("m_settings"), settings)
        if str((view.s.get("power") or {}).get("pct") or "").isdigit():
            menu.addAction(tr("m_battery"), battery_window)
        if view.s.get("sw_mouse"):
            menu.addAction(tr("m_mouse"), mouse_window)
        na = menu.addAction(tr("s_notif_all"))  # быстрый выключатель уведомлений
        na.setCheckable(True); na.setChecked(bool(cfg.get("notifications", True)))
        na.toggled.connect(lambda on: apply(notifications=on))
        if any(p_.get("disks") for p_ in view.s["ports"].values()):
            menu.addAction(tr("m_eject_all"), eject_all)
        menu.addAction(tr("m_history"), lambda: (os.makedirs(os.path.dirname(HISTORY), exist_ok=True),
                                                  open(HISTORY, "a").close(),
                                                  open_path(HISTORY)))
        plugin_call("menu", lambda title, fn: menu.addAction(title, fn), ctx)
        menu.addSeparator()
        tools = menu.addMenu(tr("m_tools"))  # схема и база: правка, конструктор, калибровка, мастер, отчёт
        tools.addAction(tr("m_edit_done") if view.editing else tr("m_edit"), lambda: toggle_edit(not view.editing))
        if any(p_ and p_.get("user") for p_ in (view.s.get("laptop"), view.s.get("dock"))):
            tools.addAction(tr("m_edit_reset"), reset_edits)
        tools.addAction(tr("m_builder"), port_builder)
        tools.addAction(tr("m_cal"), cal_start)
        tools.addAction(tr("m_wizard"), wizard)
        tools.addSeparator()
        tools.addAction(tr("m_community"), community_ui)
        if (view.s.get("laptop") or {}).get("auto") or (view.s.get("laptop") or {}).get("user"):
            tools.addAction(tr("m_share_auto"), lambda: share_ui("laptop"))
        tools.addAction(tr("m_report"), make_report_ui)
        tools.addAction(tr("m_tui"), lambda: run_in_terminal("tui"))
        tools.addAction(tr("m_update"), check_updates_ui)
        tools.addAction(tr("m_whatsnew"), whats_new)
        tools.addSeparator()
        tools.addAction(tr("m_export"), settings_export)
        tools.addAction(tr("m_import"), settings_import)
        look = menu.addMenu(tr("m_look"))  # что показывать: потребление, док, точка на крышке
        for key, opt in (("m_stats", "show_stats"), ("m_hidedock", "hide_dock")):
            a = look.addAction(tr(key))
            a.setCheckable(True)
            a.setChecked(bool(cfg.get(opt)))
            a.toggled.connect(lambda v, o=opt: apply(**{o: v}))
        if lid_dot_writable():
            a = look.addAction(tr("m_lid"))
            a.setCheckable(True)
            a.setChecked(bool(cfg.get("lid_blink")))
            a.toggled.connect(lambda v: (apply(lid_blink=v), v and blink(2)))
            a = look.addAction(tr("m_lid_on"))
            a.setCheckable(True)
            a.setChecked(bool(cfg.get("lid_on")))
            a.toggled.connect(lambda v: (apply(lid_on=v), lid_dot(v)))
        elif os.path.exists(LID_DOT):
            a = look.addAction(tr("m_lid_na"))
            a.setEnabled(False)
        a = menu.addAction(tr("m_autostart"))
        a.setCheckable(True)
        a.setChecked(autostart())
        a.toggled.connect(lambda v: autostart(v))
        cur = power_profile()
        if cur:
            sub = menu.addMenu(tr("m_profile"))
            grp = QActionGroup(sub)
            for prof in ("power-saver", "balanced", "performance"):
                a = sub.addAction(tr(prof))
                a.setCheckable(True)
                a.setChecked(prof == cur)
                grp.addAction(a)
                a.triggered.connect(lambda _=False, pr=prof: (power_profile(pr), setattr(view, "profile", power_profile()), view.update()))
        det_dock, det_laptop = detect_profiles(cfg, usb_devices())
        for title, kind, choice_key, det, extra in (
                ("m_laptop", "laptops", "laptop_choice", det_laptop, []),
                ("m_dock", "docks", "dock_choice", det_dock or {"name": cfg.get("dock") and next(
                    (p["name"] for p in load_profiles("docks") if p["id"] == cfg.get("dock")), None) or tr("not_found")},
                 [("none", tr("no_dock"))])):
            cur = cfg.get(choice_key, "auto")  # выбор — окном с превью, поиском и фильтрами (раньше — подменю на 30+ пунктов)
            cur_name = (det or {}).get("name") if cur == "auto" else dict(extra).get(cur) or next(
                (p["name"] for p in load_profiles(kind) if p["id"] == cur), cur)
            menu.addAction(f"{tr(title)}: {cur_name or tr('not_found')}…", lambda k=kind: profile_picker(k))
        sub = menu.addMenu(tr("m_lang"))
        grp = QActionGroup(sub)
        for code, name in (("uk", "Українська"), ("ru", "Русский"), ("en", "English")):
            a = sub.addAction(name)
            a.setCheckable(True)
            a.setChecked(code == LANG)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, c=code: apply(lang=c))
        menu.addSeparator()
        menu.addAction(tr("m_quit"), app.quit)

    def make_tray():
        nonlocal tray
        if tray is not None:
            return True
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        tray = QSystemTrayIcon(tray_icon(view.s["busy"], view.s["docked"]))
        menu = QMenu(view)
        populate(menu)
        menu.aboutToShow.connect(lambda: populate(menu))
        tray.setContextMenu(menu)
        tray.messageClicked.connect(lambda: (view.show(), view.raise_(), view.activateWindow()))
        tray.activated.connect(lambda r: (view.setVisible(not view.isVisible()), view.raise_())
                               if r == QSystemTrayIcon.Trigger else None)
        tray.show()
        app.setQuitOnLastWindowClosed(False)  # есть трей — закрытие окна прячет его туда
        return True

    if tray_mode and make_tray():
        pass
    elif tray_mode:
        # трея пока нет: при входе в систему автозапуск часто опережает панель — ждём её до минуты.
        # Пока трея нет, закрытие окна завершает программу (иначе она осталась бы работать невидимой).
        app.setQuitOnLastWindowClosed(True)
        if mode != "tray":
            view.show()
        t_start = time.monotonic()

        def retry_tray():
            if make_tray() or time.monotonic() - t_start > 60:
                tray_retry.stop()
            if tray is None and mode == "tray" and time.monotonic() - t_start > 10 and not view.isVisible():
                view.show()  # трей так и не появился — показываем окно, чтобы программа не висела невидимой
        tray_retry = QTimer(view)
        tray_retry.timeout.connect(retry_tray)
        tray_retry.start(2000)
    else:
        view.show()
    if tray_mode:
        def show_view():
            view.show(); view.raise_(); view.activateWindow()

        server = QLocalServer(app)
        server.listen(sock_name)

        def on_conn():
            c = server.nextPendingConnection()
            c.waitForReadyRead(300)
            if bytes(c.readAll()) == b"show":
                show_view()
            c.deleteLater()
        server.newConnection.connect(on_conn)
        if mode == "app":
            show_view()

    def theme_sync(*_):
        if load_config().get("follow_system"):
            t = resolve_theme()
            if t != THEME["name"]:
                apply_theme(t); style_windows(); view.bg = None; view.update()
    theme_sync()
    try:
        app.styleHints().colorSchemeChanged.connect(theme_sync)
    except AttributeError:  # Qt < 6.5 — только опрос в tick
        pass
    if not (os.environ.get("DOCKWATCH_SCREENSHOT") or os.environ.get("DOCKWATCH_BENCH")):
        cfg0 = load_config()
        if not cfg0.get("setup_done"):
            if cfg0.get("usb") or cfg0.get("seen"):  # уже пользуются — мастер не навязываем
                cfg0["setup_done"] = True; save_config(cfg0)
            else:
                QTimer.singleShot(600, wizard)
        QTimer.singleShot(4000, suggest_base)
        cfg0 = load_config()
        if cfg0.get("last_version") != VERSION:  # обновились — один раз показать, что нового (при первой установке — нет)
            if cfg0.get("last_version") and not tray_mode:
                QTimer.singleShot(1500, whats_new)
            cfg0["last_version"] = VERSION; save_config(cfg0)

    def anim_tick():
        if view.isVisible() and view.animating():
            view.update()
            now_ = time.monotonic()
            other = bool(view.cal or view.ask or view.help_t or view.showcase) or any(now_ - t < 1.3 for t in view.lit.values()) or \
                any(now_ - t < 0.2 for t in view.kb_up.values()) or now_ - view.flash[1] < 0.2 or view.kb_down
            # крутят мышкой — сколько успеваем; медленное автовращение 3D — 10 кадров/с (0.7° за кадр, глазу хватает,
            # а процессора вдвое меньше); остальные анимации — 20 кадров/с
            want = 16 if view.interacting() else 100 if (view.view3d and not other) else 50
        else:
            view.anim_t = time.monotonic()
            # окно спрятано в трей — будить GUI-поток 2 раза в секунду, а не 20 (показ окна — событие, тут же 50 мс)
            want = 50 if view.isVisible() else 500
        if anim.interval() != want:
            anim.setInterval(want)
        if view.isVisible():
            _TRIM["shown"] = time.monotonic()
        elif time.monotonic() - _TRIM["t"] > 60 and time.monotonic() - _TRIM.get("shown", 0) > 30:
            _TRIM["t"] = time.monotonic()
            view.drop_caches()
            trim_memory()
        poll_want = 100 if view.isVisible() else 500   # новые снимки в трее приходят раз в 3 с
        if timer.interval() != poll_want:
            timer.setInterval(poll_want)

    ctx.update({"view": view, "tray": lambda: tray, "calibrate": cal_start, "report": make_report, "wizard": wizard, "settings": settings, "builder": port_builder, "app": app, "notify": notify,
                "QtWidgets": __import__("PySide6.QtWidgets", fromlist=["x"]), "QtGui": __import__("PySide6.QtGui", fromlist=["x"]), "Qt": Qt})
    plugin_call("on_start", ctx)
    anim = QTimer()
    anim.timeout.connect(anim_tick)
    anim.start(50)
    # опрос железа (sysfs, pactl, bluetoothctl…) занимает ~0.3 с — в фоновом потоке, чтобы окно и 3D не подлагивали
    import queue
    snapq = queue.Queue(maxsize=1)
    refresh_ev = threading.Event()

    def snap_worker():
        prof_t, prof = -99.0, None
        while True:
            refresh_ev.clear()
            t0 = time.monotonic()
            try:
                s_ = snapshot()
                if t0 - prof_t > 10:
                    prof_t, prof = t0, power_profile()
                s_["power_profile"] = prof
                try:
                    snapq.get_nowait()  # старый снимок, если GUI не успел забрать, выбрасываем
                except queue.Empty:
                    pass
                snapq.put_nowait(s_)
            except Exception as e:  # опрос не должен ронять программу
                print("snapshot:", e, file=sys.stderr)
            # окно открыто — раз в секунду; спрятано в трей — раз в 3 с (подключения ловит hw_watch сразу)
            period = 1.0 if state.get("visible", True) else float(load_config().get("idle_poll", 3))
            refresh_ev.wait(max(0.2, period - (time.monotonic() - t0)))
    threading.Thread(target=snap_worker, daemon=True, name="dockwatch-snapshot").start()
    if not IS_WIN:
        threading.Thread(target=sw_listen, args=(refresh_ev.set,), daemon=True, name="dockwatch-mouse").start()


    def hw_watch():
        """Сторож подключений: раз в 0.5 с сравнивает дешёвую подпись железа и будит опрос при изменении."""
        last = None
        while True:
            try:
                sig = hw_signature()
                if last is not None and sig != last:
                    refresh_ev.set()
                last = sig
            except Exception as e:
                print("hw_watch:", e, file=sys.stderr)
            time.sleep(0.5)
    threading.Thread(target=hw_watch, daemon=True, name="dockwatch-hwwatch").start()

    def poll_snap():
        state["visible"] = view.isVisible() and not view.isMinimized()  # для фонового опроса (Qt — только из GUI-потока)
        _UI["visible"] = state["visible"]
        try:
            s_ = snapq.get_nowait()
        except queue.Empty:
            return
        if PERF:
            t0 = time.perf_counter(); _tick(s_); perf_log("tick", t0)
        else:
            _tick(s_)
    timer = QTimer()
    timer.timeout.connect(poll_snap)
    timer.start(100)
    if os.environ.get("DOCKWATCH_BENCH"):
        def bench():
            """DOCKWATCH_BENCH=1: время кадра в каждом виде (для поиска тормозов и проверки в CI)."""
            from PySide6.QtGui import QImage
            img = QImage(view.size(), QImage.Format_ARGB32_Premultiplied)
            prof = None
            if os.environ.get("DOCKWATCH_BENCH_PROFILE"):
                import cProfile
                prof = cProfile.Profile()
            if os.environ.get("DOCKWATCH_BENCH_FAULT"):  # проверка: упавший кадр не ломает следующие
                real_, n_ = view._view_3d, [0]

                def faulty(*a_, **k_):
                    n_[0] += 1
                    if n_[0] == 1:
                        raise RuntimeError("bench fault injection")
                    return real_(*a_, **k_)
                view._view_3d = faulty
            for v in ("normal", "top", "3d"):
                view.set_view(v)
                if prof and v == "3d":
                    prof.enable()
                view.v3["intro"] = None
                ts = []
                for i in range(int(os.environ.get("DOCKWATCH_BENCH_FRAMES", "30"))):
                    view.v3["yaw"] = -28.0 + i * 7  # 3D: каждый кадр новый ракурс (без кэша картинки)
                    t0 = time.perf_counter()
                    view.render(img)
                    ts.append((time.perf_counter() - t0) * 1000)
                if os.environ.get("DOCKWATCH_BENCH_SAVE"):  # последний кадр каждого вида — для сравнения картинок
                    view.v3["yaw"] = -28.0
                    view.render(img)
                    img.save(os.path.join(os.environ["DOCKWATCH_BENCH_SAVE"], f"bench-{v}.png"))
                if prof and v == "3d":
                    prof.disable()
                    import pstats
                    st = pstats.Stats(prof)
                    st.sort_stats("tottime").print_stats(22)
                    st.print_callers("readlink|_io.open|scandir")
                ts.sort()
                print(f"bench {v:6s}: median {ts[len(ts) // 2]:6.1f} ms  p90 {ts[int(len(ts) * 0.9)]:6.1f} ms  max {ts[-1]:6.1f} ms", flush=True)
            view.set_view("normal")
            app.quit()
        sz = os.environ.get("DOCKWATCH_SIZE", "1100x640").split("x")
        view.resize(int(sz[0]), int(sz[1]))
        QTimer.singleShot(1500, bench)
    elif os.environ.get("DOCKWATCH_SCREENSHOT") and os.environ.get("DOCKWATCH_DIALOG"):
        def shot_dialog():  # снимок окна-диалога (для README и проверки вёрстки): DOCKWATCH_DIALOG=mouse|settings|wizard
            w_ = QApplication.activeModalWidget() or (view.devwin if os.environ["DOCKWATCH_DIALOG"] == "devices" else None)
            if w_:
                w_.grab().save(os.environ["DOCKWATCH_SCREENSHOT"])
                (w_.accept if os.environ.get("DOCKWATCH_DIALOG_ACCEPT") else w_.reject)()  # ACCEPT=1 — проверка сохранения (CI)
            app.quit()
        if os.environ.get("DOCKWATCH_DEMO_MOUSE"):  # картинка для README без настоящей мыши
            globals()["sw_mouse_status"] = lambda raw=False: {"kind": "receiver", "firmware": "2610", "linked": True, "battery": 64,
                                                              "charging": False, "error": "", "dpi_stages": [800, 1600, 3200, 6400],
                                                              "active": 1, "dpi": 1600, "polling": 1000,
                                                              "colors": ["#00ff00", "#0000ff", "#ff0000", "#ffff00"],
                                                              "light": {"effect": 3, "modes": {k_: ({"brightness": 4, "speed": 2} if v_[1] else {}) |
                                                                        ({"colors": ["#ff0000", "#00ff00", "#0000ff"][:v_[2][1]]} if v_[2] else {})
                                                                        for k_, v_ in SW_EFFECTS.items()}}}
        QTimer.singleShot(int(os.environ.get("DOCKWATCH_DIALOG_DELAY", "1500")), shot_dialog)
        QTimer.singleShot(200, {"mouse": mouse_window, "settings": settings, "wizard": wizard, "battery": battery_window, "devices": view.show_devices, "palette": command_palette, "whatsnew": whats_new,
                                     "laptops": lambda: profile_picker("laptops"), "docks": lambda: profile_picker("docks"),
                                     "export": lambda: (settings_export(), app.quit())}.get(os.environ["DOCKWATCH_DIALOG"], app.quit))
    elif os.environ.get("DOCKWATCH_SCREENSHOT"):
        sz = os.environ.get("DOCKWATCH_SIZE", "1100x640").split("x")
        view.resize(int(sz[0]), int(sz[1]))
        QTimer.singleShot(int(os.environ.get("DOCKWATCH_SHOT_DELAY", "400")), lambda: (view.grab().save(os.environ["DOCKWATCH_SCREENSHOT"]), app.quit()))
        view.show()
    sys.exit(app.exec())


# ---------------------------------------------------------------- Windows
# На Windows нет /sys, pactl, nmcli… — те же функции, но данные из WMI/реестра/WinAPI (без прав администратора).
# Определения ниже заменяют Linux-версии при запуске на Windows; остальная программа (окно, трей, 3D) общая.
if IS_WIN:
    import ctypes
    import winreg

    _NOWIN = 0x08000000  # CREATE_NO_WINDOW: не мигать консолью PowerShell

    import threading as _th
    _PSL = _th.Lock()
    _PSP = {"p": None}

    def _ps_reader(p_, q_):
        """Читает stdout PowerShell в очередь — так у _ps настоящий таймаут (readline сам по себе висит вечно)."""
        try:
            for line in p_.stdout:
                q_.put(line)
        except (OSError, ValueError):
            pass
        q_.put(None)

    def _ps(script, timeout=15):
        """PowerShell → JSON. Один постоянный процесс powershell (запуск нового стоит ~1 с CPU и тормозил всё)."""
        import base64
        import queue as _q
        with _PSL:
            p_ = _PSP["p"]
            if p_ is None or p_.poll() is not None:
                try:
                    p_ = subprocess.Popen(["powershell", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "-"],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          creationflags=_NOWIN, text=True, encoding="utf-8", errors="replace", bufsize=1)
                    p_.stdin.write("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'\n")
                    _PSP["p"], _PSP["q"] = p_, _q.Queue()
                    _th.Thread(target=_ps_reader, args=(p_, _PSP["q"]), daemon=True, name="dockwatch-ps").start()
                except OSError:
                    return None
            q_ = _PSP["q"]
            tag = f"@@DW{time.monotonic_ns()}@@"
            enc = base64.b64encode(script.encode("utf-16-le")).decode()
            # скрипт приходит в base64 — не ломается от кавычек и переводов строк; ошибки не валят процесс
            cmd = (f"try {{ $__s=[Text.Encoding]::Unicode.GetString([Convert]::FromBase64String('{enc}')); "
                   f"Invoke-Expression $__s | Out-String -Width 100000 | Write-Output }} catch {{ }}; Write-Output '{tag}'\n")
            try:
                p_.stdin.write(cmd); p_.stdin.flush()
                out, t_end = [], time.monotonic() + timeout
                while True:
                    left = t_end - time.monotonic()
                    if left <= 0:
                        break
                    try:
                        line = q_.get(timeout=left)
                    except _q.Empty:
                        break
                    if line is None:
                        _PSP["p"] = None
                        return None
                    if line.strip() == tag:
                        txt = "".join(out).strip()
                        try:
                            return json.loads(txt) if txt else None
                        except ValueError:
                            return None
                    out.append(line)
            except (OSError, ValueError):
                pass
            try:
                p_.kill()  # завис — убиваем, следующий вызов запустит новый
            except OSError:
                pass
            _PSP["p"] = None
            return None

    _CL = _th.Lock()
    _CBUSY = set()

    def _cached(key, ttl, fn):
        """Кэш медленных запросов. Пока один поток обновляет значение, остальные сразу получают старое, а не ждут."""
        c = _PREV.setdefault("_win_" + key, {"t": -1e9, "v": None})
        if WIN_FAST["on"] and c["v"] is None:
            return None  # быстрый старт: окно показываем сразу, данные дочитает фоновый поток
        with _CL:
            if time.monotonic() - c["t"] <= ttl or key in _CBUSY:
                return c["v"]
            _CBUSY.add(key)
        try:
            v = fn()
        finally:
            with _CL:
                _CBUSY.discard(key)
        if v is not None or c["t"] < 0:  # таймаут/сбой — оставляем прошлое значение, а не «всё отключилось»
            c["v"] = v
        c["t"] = time.monotonic()
        return c["v"]

    _WMI_DMI = {}
    _DMIL = _th.Lock()

    def dmi_read(keys=("sys_vendor", "product_family", "product_version", "product_name", "board_vendor")):  # noqa: F811
        with _DMIL:
            _dmi_fill()
        return {k: _WMI_DMI.get(k, "") for k in keys}

    def _dmi_fill():
        if not _WMI_DMI:
            r = _ps("$c=Get-CimInstance Win32_ComputerSystem; $p=Get-CimInstance Win32_ComputerSystemProduct; "
                    "$b=Get-CimInstance Win32_BaseBoard; $s=Get-CimInstance Win32_BIOS; "
                    "@{sys_vendor=$c.Manufacturer; product_name=$c.Model; product_version=$p.Version; product_family=$c.SystemFamily; "
                    "board_vendor=$b.Manufacturer; board_name=$b.Product; bios_version=$s.SMBIOSBIOSVersion; "
                    "chassis_type=[string](Get-CimInstance Win32_SystemEnclosure).ChassisTypes[0]} | ConvertTo-Json") or {}
            _WMI_DMI.update({k: str(v or "").strip() for k, v in r.items()} or {"sys_vendor": ""})

    _PNP_CLASS = {"HIDClass": "03", "Keyboard": "03", "Mouse": "03", "Image": "0e", "Camera": "0e", "MEDIA": "01",
                  "AudioEndpoint": "01", "WPD": "06", "DiskDrive": "08", "USBSTOR": "08", "Bluetooth": "e0", "Net": "02",
                  "Ports": "02", "Printer": "07", "SmartCardReader": "0b", "SCSIAdapter": "08"}

    def _win_usb():
        r = _ps(r"""$d=@(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -match '^USB\\VID_[0-9A-F]{4}&PID_[0-9A-F]{4}\\' })
            $g=@{}
            if ($d.Count) { foreach ($x in (Get-PnpDeviceProperty -InstanceId $d.InstanceId -ErrorAction SilentlyContinue -KeyName DEVPKEY_Device_LocationInfo,DEVPKEY_Device_Manufacturer,DEVPKEY_Device_BusReportedDeviceDesc)) {
              if (-not $g.ContainsKey($x.InstanceId)) { $g[$x.InstanceId]=@{} }; $g[$x.InstanceId][$x.KeyName]=$x.Data } }
            $out=foreach ($x in $d) { $q=$g[$x.InstanceId]; if (-not $q) { $q=@{} }
              @{id=$x.InstanceId; name=$x.FriendlyName; cls=$x.Class; loc=$q['DEVPKEY_Device_LocationInfo']; mfg=$q['DEVPKEY_Device_Manufacturer']; bus=$q['DEVPKEY_Device_BusReportedDeviceDesc']} }
            ConvertTo-Json -InputObject @($out) -Depth 3""", timeout=20)
        devs = {}
        for d in (r or []) if isinstance(r, list) else [r] if r else []:
            m = re.match(r"USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\(.+)", d.get("id") or "", re.I)
            if not m or (d.get("cls") or "") == "USB" and "hub" in (d.get("name") or "").lower():
                continue
            loc = re.match(r"Port_#(\d+)\.Hub_#(\d+)", d.get("loc") or "")
            name = f"w{int(loc.group(2))}-{int(loc.group(1))}" if loc else "w-" + m.group(3)
            cls = _PNP_CLASS.get(d.get("cls") or "", "")
            devs[name] = {"name": name, "vid": m.group(1).lower(), "pid": m.group(2).lower(),
                          "product": (d.get("bus") or d.get("name") or "").strip(), "maker": (d.get("mfg") or "").replace("(Standard USB Host Controller)", "").strip(),
                          "speed": "", "cls": cls, "ifcls": cls, "removable": "removable", "ifaces": [],
                          "serial": "" if "&" in m.group(3) else m.group(3), "version": ""}
        return devs

    def _usb_ids():
        """Список подключённых USB-устройств через cfgmgr32 — мгновенно, без PowerShell (для обнаружения изменений)."""
        try:
            cm = ctypes.windll.cfgmgr32
            flags = 0x1 | 0x100  # CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
            n = ctypes.c_ulong()
            if cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(n), "USB", flags) != 0:
                return None
            buf = ctypes.create_unicode_buffer(n.value + 2)
            if cm.CM_Get_Device_ID_ListW("USB", buf, n.value + 2, flags) != 0:
                return None
            return frozenset(x for x in buf[:n.value].split("\0") if x)
        except (OSError, AttributeError, ValueError):
            return None

    def usb_devices():  # noqa: F811
        """Свойства устройств (PowerShell) пересчитываем только когда список изменился или раз в минуту."""
        ids = _usb_ids()
        c = _PREV.setdefault("_win_usbids", {"ids": None, "t": -1e9})
        if ids is None or ids != c["ids"] or time.monotonic() - c["t"] > 60:
            c.update(ids=ids, t=time.monotonic())
            _PREV.setdefault("_win_usb", {"t": -1e9, "v": None})["t"] = -1e9  # сбросить кэш
        return dict(_cached("usb", 3600, _win_usb) or {})

    def scan_usb(dock, devs=None):  # noqa: F811
        devs = devs if devs is not None else usb_devices()
        out = []
        for n, d in devs.items():
            if "11" in (d["cls"], d["ifcls"]) or f"{d['vid']}:{d['pid']}" in set((dock or {}).get("internal_usb", [])):
                continue
            if d["cls"] in ("0e", "e0") and n.startswith("w"):  # встроенные камера и Bluetooth
                continue
            out.append(dict(d, key="lap:" + n[1:] if re.match(r"w\d+-\d+$", n) else "lap:?" + n, dock=False))
        return out, False, devs, []

    def peer_of(name):  # noqa: F811
        return None

    def root_ports():  # noqa: F811
        return []

    def usb_stats(name):  # noqa: F811
        return "", 0.0

    def usb_disks(name):  # noqa: F811
        return []

    class _SPS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                    ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    def _win_batt():
        r = _ps("$s=Get-CimInstance -Namespace root\\wmi -ClassName BatteryStatus -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "$f=Get-CimInstance -Namespace root\\wmi -ClassName BatteryFullChargedCapacity -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "$d=Get-CimInstance -Namespace root\\wmi -ClassName BatteryStaticData -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "$c=Get-CimInstance -Namespace root\\wmi -ClassName BatteryCycleCount -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "@{charge=$s.ChargeRate; discharge=$s.DischargeRate; full=$f.FullChargedCapacity; design=$d.DesignedCapacity; cycles=$c.CycleCount}"
                " | ConvertTo-Json")
        return r or {}

    def power():  # noqa: F811
        st = _SPS()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st))
        ac = st.ACLineStatus == 1
        has_bat = st.BatteryFlag != 128 and st.BatteryLifePercent != 255
        b = _cached("batt", 20, _win_batt) or {}
        mw = (b.get("charge") or 0) if ac else (b.get("discharge") or 0)
        status = "" if not has_bat else ("Full" if ac and st.BatteryLifePercent >= 99 else "Charging" if ac and (st.BatteryFlag & 8)
                                         else "Not charging" if ac else "Discharging")
        return {"ac": ac, "status": status, "watts": round((mw or 0) / 1000, 1), "pct": str(st.BatteryLifePercent) if has_bat else ""}

    def battery_info():  # noqa: F811
        b = _cached("batt", 10, _win_batt) or {}
        full, design = b.get("full"), b.get("design")
        wear = round(100 - full * 100 / design) if full and design else None
        return {"wear": wear, "cycles": str(b.get("cycles") or "")}

    def docked_flag():  # noqa: F811
        return None

    # ---- мышь SinoWealth на Windows: тот же протокол через hid.dll (HidD_SetFeature / HidD_GetFeature), без прав админа
    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    class _SPDID(ctypes.Structure):  # SP_DEVICE_INTERFACE_DATA
        _fields_ = [("cbSize", ctypes.c_ulong), ("InterfaceClassGuid", _GUID), ("Flags", ctypes.c_ulong), ("Reserved", ctypes.c_void_p)]

    class _HIDP_CAPS(ctypes.Structure):
        _fields_ = [("Usage", ctypes.c_ushort), ("UsagePage", ctypes.c_ushort), ("InputReportByteLength", ctypes.c_ushort),
                    ("OutputReportByteLength", ctypes.c_ushort), ("FeatureReportByteLength", ctypes.c_ushort),
                    ("Reserved", ctypes.c_ushort * 17), ("rest", ctypes.c_ushort * 10)]

    def _win_hid_paths(vidpid):
        """Пути HID-интерфейсов с данным "vid_xxxx&pid_xxxx" (SetupAPI)."""
        from ctypes import wintypes
        hid, sapi = ctypes.windll.hid, ctypes.windll.setupapi
        g = _GUID(); hid.HidD_GetHidGuid(ctypes.byref(g))
        sapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
        info = sapi.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x12)  # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
        out, i = [], 0
        try:
            while True:
                d = _SPDID(); d.cbSize = ctypes.sizeof(_SPDID)
                if not sapi.SetupDiEnumDeviceInterfaces(ctypes.c_void_p(info), None, ctypes.byref(g), i, ctypes.byref(d)):
                    break
                i += 1
                need = wintypes.DWORD()
                sapi.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(info), ctypes.byref(d), None, 0, ctypes.byref(need), None)
                buf = ctypes.create_string_buffer(need.value)
                ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6  # cbSize
                if sapi.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(info), ctypes.byref(d), buf, need, None, None):
                    path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                    if vidpid in path.lower():
                        out.append(path)
        finally:
            sapi.SetupDiDestroyDeviceInfoList(ctypes.c_void_p(info))
        return out

    def _win_sw_open():
        """Vendor-коллекции приёмника: команды (feature-отчёт 5, 8 байт) и блок настроек (отчёт 8, 520 байт) —
        Windows раскладывает их по разным коллекциям (COLxx). (h_cmd, h_blk, kind) или None."""
        k32, hid = ctypes.windll.kernel32, ctypes.windll.hid
        k32.CreateFileW.restype = ctypes.c_void_p
        for vp, kind in (("vid_258a&pid_002f", "receiver"), ("vid_258a&pid_002e", "cable")):
            h_cmd = h_blk = None
            for path in _win_hid_paths(vp):
                h = k32.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)  # чтение/запись, общий доступ, OPEN_EXISTING
                if not h or h == ctypes.c_void_p(-1).value:
                    continue
                pp, keep = ctypes.c_void_p(), False
                if hid.HidD_GetPreparsedData(ctypes.c_void_p(h), ctypes.byref(pp)):
                    caps = _HIDP_CAPS()
                    hid.HidP_GetCaps(pp, ctypes.byref(caps))
                    hid.HidD_FreePreparsedData(pp)
                    if caps.UsagePage == 0xFF00 and caps.FeatureReportByteLength == 8 and h_cmd is None:
                        h_cmd, keep = h, True
                    elif caps.UsagePage == 0xFF00 and caps.FeatureReportByteLength >= 520 and h_blk is None:
                        h_blk, keep = h, True
                if not keep:
                    k32.CloseHandle(ctypes.c_void_p(h))
            if h_cmd:
                return h_cmd, h_blk, kind
            if h_blk:
                k32.CloseHandle(ctypes.c_void_p(h_blk))
        return None

    def sw_mouse_status(raw=False):  # noqa: F811
        hid, k32 = ctypes.windll.hid, ctypes.windll.kernel32
        try:
            dev = _win_sw_open()
        except (OSError, AttributeError):
            return None
        if not dev:
            return None
        h_cmd, h_blk, kind = dev
        st = {"path": "hid", "kind": kind, "firmware": "", "linked": None, "battery": None, "charging": None, "error": ""}

        def q(cmd, rid=5):
            req = (ctypes.c_ubyte * 8)(5, cmd)
            if not hid.HidD_SetFeature(ctypes.c_void_p(h_cmd), req, 8):
                raise OSError("SetFeature failed")
            time.sleep(0.06)
            h, n = (h_cmd, 8) if rid == 5 else (h_blk, 520)
            if not h:
                raise OSError("no settings collection")
            out = (ctypes.c_ubyte * n)(rid)
            if not hid.HidD_GetFeature(ctypes.c_void_p(h), out, n):
                raise OSError("GetFeature failed")
            return bytes(out)
        try:
            r = q(SW_CMD_IDENT)
            if r[1] == SW_CMD_IDENT:
                st["firmware"] = bytes(b for b in r[2:6] if 32 <= b < 127).decode()
            if kind == "receiver":
                r = q(SW_CMD_LINK)
                st["linked"] = r[1] == SW_CMD_LINK and r[2] == 1
            if st["linked"] is not False:
                r = q(SW_CMD_BATTERY)
                if r[1] == SW_CMD_BATTERY:
                    if r[2] == 0x11:
                        st["battery"], st["charging"] = (r[3] if 0 < r[3] <= 100 else None), False
                    elif r[2] == 0x10:
                        st["charging"], st["battery"] = r[3] == 1, (100 if r[3] == 2 else None)
            if st["linked"] is not False and h_blk:
                blk = q(sw_bank_cmd(kind), 8)
                st.update(sw_decode(blk))
                if raw:
                    st["bank"] = blk.hex(" ")
        except OSError as e:
            st["error"] = str(e)
        finally:
            for h in (h_cmd, h_blk):
                if h:
                    k32.CloseHandle(ctypes.c_void_p(h))
        return st

    def sw_mouse_cached():  # noqa: F811
        return ttl_cache("sw_mouse", 60, sw_mouse_status)

    class _SwWin:
        def __init__(self, dev):
            self.h_cmd, self.h_blk, self.kind = dev

        def _get(self, h, rid, n):
            out = (ctypes.c_ubyte * n)(rid)
            if not ctypes.windll.hid.HidD_GetFeature(ctypes.c_void_p(h), out, n):
                raise OSError("GetFeature failed")
            return bytes(out)

        def cmd(self, c, rid=5):
            req = (ctypes.c_ubyte * 8)(5, c)
            if not ctypes.windll.hid.HidD_SetFeature(ctypes.c_void_p(self.h_cmd), req, 8):
                raise OSError("SetFeature failed")
            time.sleep(0.06)
            return self._get(self.h_cmd, 5, 8)

        def bank(self):
            if not self.h_blk:
                raise OSError("no settings collection")
            req = (ctypes.c_ubyte * 8)(5, sw_bank_cmd(self.kind))
            if not ctypes.windll.hid.HidD_SetFeature(ctypes.c_void_p(self.h_cmd), req, 8):
                raise OSError("SetFeature failed")
            time.sleep(0.06)
            return self._get(self.h_blk, 8, 520)

        def write_bank(self, blk):
            fr = (ctypes.c_ubyte * 520)(*sw_frame(blk))
            if not ctypes.windll.hid.HidD_SetFeature(ctypes.c_void_p(self.h_blk), fr, 520):
                raise OSError("SetFeature (settings) failed")
            time.sleep(0.3)

        def close(self):
            for h in (self.h_cmd, self.h_blk):
                if h:
                    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))

    def sw_open():  # noqa: F811
        try:
            dev = _win_sw_open()
        except (OSError, AttributeError):
            return None
        return _SwWin(dev) if dev else None

    def hw_signature():  # noqa: F811
        """Windows: список USB (cfgmgr32, мгновенно) + питание от сети — для сторожа подключений."""
        ids = _usb_ids()
        st = _SPS()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st))
        return ",".join(sorted(ids or ())) + f"|{st.ACLineStatus}"

    def _win_video():
        r = _ps("$id=Get-CimInstance -Namespace root\\wmi -ClassName WmiMonitorID -ErrorAction SilentlyContinue; "
                "$cp=Get-CimInstance -Namespace root\\wmi -ClassName WmiMonitorConnectionParams -ErrorAction SilentlyContinue; "
                "$out=@(); foreach($c in $cp){ $m=$id | Where-Object { $_.InstanceName -eq $c.InstanceName } | Select-Object -First 1; "
                "$n=if($m){ -join ($m.UserFriendlyName | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }) } else { '' }; "
                "$iid=$c.InstanceName -replace '_\\d+$',''; "
                "$par=(Get-PnpDeviceProperty -InstanceId $iid -KeyName DEVPKEY_Device_Parent -ErrorAction SilentlyContinue).Data; "
                "$out += @{tech=$c.VideoOutputTechnology; name=$n; gpu=[string]$par} }; ConvertTo-Json -InputObject $out")
        out, cnt = {}, {}
        tech = {0: "VGA", 4: "DVI", 5: "HDMI-A", 10: "DP", 11: "DP", 15: "USB-C"}
        for v in (r if isinstance(r, list) else [r] if r else []):
            t = v.get("tech")
            if t is None or t < 0 or t in (0x80000000, -2147483648, 6, 13, 16):  # встроенный экран
                continue
            base = tech.get(t, "DP")
            if "VEN_8086" in (v.get("gpu") or "").upper() and _win_dgpu():
                base = "MB-" + base  # монитор на встроенной графике (разъём материнки), а не на видеокарте
            cnt[base] = cnt.get(base, 0) + 1
            conn = f"{base}-{cnt[base]}"
            out[conn] = {"conn": conn, "connected": True, "monitor": (v.get("name") or "").strip(), "mode": "", "edid": 128, "mst": ""}
        return out

    def video_outputs():  # noqa: F811
        return dict(_cached("video", 15, _win_video) or {})

    def _win_gpus():
        r = _ps("Get-CimInstance Win32_VideoController | Select-Object Name,PNPDeviceID | ConvertTo-Json") or []
        out = []
        for g in (r if isinstance(r, list) else [r]):
            m = re.match(r"PCI\\VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})&SUBSYS_([0-9A-F]{4})([0-9A-F]{4})", g.get("PNPDeviceID") or "", re.I)
            if m and m.group(1).upper() != "8086":
                out.append({"id": f"{m.group(1)}:{m.group(2)}:{m.group(4)}:{m.group(3)}".lower(), "name": (g.get("Name") or "GPU").strip()})
        return out

    def gpu_cards():  # noqa: F811
        return _cached("gpus", 3600, _win_gpus) or []

    def _win_dgpu():
        return bool(gpu_cards())

    def display_modes():  # noqa: F811
        return {}

    def _win_eth():
        r = _ps("Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.MediaType -eq '802.3' } | "
                "Select-Object Name,Status,LinkSpeed | ConvertTo-Json")
        for a in (r if isinstance(r, list) else [r] if r else []):
            if a.get("Status") == "Up":
                sp = re.sub(r"\s*bps", "", str(a.get("LinkSpeed") or "")).replace(" G", "000").replace(" M", "")
                return {"up": True, "speed": sp.split(".")[0], "rx": 0, "tx": 0}
        return {"up": False, "speed": "", "rx": 0, "tx": 0}

    def ethernet(cfg):  # noqa: F811
        return _cached("eth", 15, _win_eth) or {"up": False, "speed": "", "rx": 0, "tx": 0}

    def net_info():  # noqa: F811
        def wifi():
            try:
                out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=4,
                                     creationflags=_NOWIN, encoding="utf-8", errors="replace").stdout
            except (OSError, subprocess.SubprocessError):
                return None
            ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
            sig = re.search(r"^\s*(?:Signal|Сигнал|Уровень сигнала)\s*:\s*(\d+)%", out, re.M)
            return (ssid.group(1).strip(), sig.group(1) if sig else "?") if ssid else None
        return {"wifi": _cached("wifi", 20, wifi), "bt": []}

    def _consent(kind):
        """Кто сейчас использует камеру/микрофон: реестр «Конфиденциальность» Windows (LastUsedTimeStop == 0)."""
        users = []
        base = rf"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{kind}"
        for sub in ("", "NonPackaged"):
            try:
                k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + ("\\" + sub if sub else ""))
            except OSError:
                continue
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(k, i); i += 1
                except OSError:
                    break
                if name == "NonPackaged":
                    continue
                try:
                    stop, _ = winreg.QueryValueEx(winreg.OpenKey(k, name), "LastUsedTimeStop")
                    if stop == 0:
                        users.append(os.path.splitext(name.replace("#", "\\").rsplit("\\", 1)[-1])[0] or name)
                except OSError:
                    pass
        return users

    def media_state():  # noqa: F811
        return {"mic_muted": None, "spk_muted": None, "mic_vol": None, "spk_vol": None, "mic_users": _consent("microphone"),
                "cam_present": True, "cam_users": _consent("webcam"), "cam_name": "", "kbd": None, "kbd_max": 0}

    def audio_jack():  # noqa: F811
        return ""

    def usb_audio_state(substr):  # noqa: F811
        return None

    def sensors():  # noqa: F811
        temps = {}
        nv = nvidia_temp()
        if nv is not None:
            temps["GPU"] = nv
        return {"temps": temps, "fans": []}

    def sys_stats():  # noqa: F811
        import shutil

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        ms = MS(); ms.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        ft = [ctypes.c_ulonglong() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(x) for x in ft])
        idle, kern, user = (x.value for x in ft)
        out = {"mem_total": ms.ullTotalPhys, "mem_used": ms.ullTotalPhys - ms.ullAvailPhys, "mem_slots": []}
        prev = _CPU.get("prev")
        if prev:
            di, dt_ = idle - prev[0], (kern + user) - prev[1]
            out["cpu"] = round(100 * (1 - di / dt_)) if dt_ > 0 else 0
        _CPU["prev"] = (idle, kern + user)
        du = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        out["disk_total"], out["disk_used"] = du.total, du.used
        return out

    def os_info():  # noqa: F811
        import platform
        rel, ver = platform.release(), platform.version()
        build = int(ver.split(".")[-1]) if ver.split(".")[-1].isdigit() else 0
        name = "Windows 11" if rel == "10" and build >= 22000 else f"Windows {rel}"
        return {"name": name, "version": "", "logo": "", "logo_path": "", "kernel": ver, "desktop": ""}

    def power_profile(set_to=None):  # noqa: F811
        return ""

    def lid_dot_writable():  # noqa: F811
        return False

    def system_dark():  # noqa: F811
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        except OSError:
            return None

    def wallpaper_path():  # noqa: F811
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop")
            p_ = winreg.QueryValueEx(k, "WallPaper")[0]
            return p_ if p_ and os.path.isfile(p_) else ""
        except OSError:
            return ""

    _th.Thread(target=dmi_read, daemon=True, name="dockwatch-dmi").start()  # модель ноутбука — пока грузится Qt

    _RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"

    def autostart(enable=None):  # noqa: F811
        """Автозапуск через реестр HKCU\\…\\Run (без прав администратора)."""
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
        if enable is True:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}" tray'
            else:
                pyw = sys.executable.replace("python.exe", "pythonw.exe")
                cmd = f'"{pyw}" "{os.path.realpath(__file__)}" tray'
            winreg.SetValueEx(k, "DockWatch", 0, winreg.REG_SZ, cmd)
        elif enable is False:
            try:
                winreg.DeleteValue(k, "DockWatch")
            except OSError:
                pass
        try:
            winreg.QueryValueEx(k, "DockWatch")
            return True
        except OSError:
            return False

    def generic_profile():  # noqa: F811
        """Автосхема для ноутбука без профиля: на Windows разъёмы не видны системе — типовой набор по бокам."""
        d = dmi()
        brand, theme = brand_of(d)
        model = d["product_version"] if d["product_version"] and d["product_version"].lower() not in ("none", "default string") else d["product_name"]
        left = [{"id": "l_power", "kind": "dc", "label": "@power", "role": "power", "mark": "⎓"},
                {"id": "l_usbc", "kind": "usbc", "label": "USB-C", "mark": "⇆"},
                {"id": "l_usb1", "kind": "usb", "label": "USB 1", "mark": "SS"},
                {"id": "l_hdmi", "kind": "hdmi", "label": "HDMI", "mark": "HDMI", "video": True, "drm": ["HDMI-A-1"]}]
        right = [{"id": "r_audio", "kind": "audio", "label": "@audio", "role": "jack", "mark": "🎧"},
                 {"id": "r_usb2", "kind": "usb", "label": "USB 2", "mark": "SS"}]
        for side, ports_ in (("left", left), ("right", right)):
            for i, p_ in enumerate(ports_):
                p_.update(g=side, x=round(0.1 + 0.8 * (i + 0.5) / len(ports_), 3))
        return {"id": "auto", "name": f"{d['sys_vendor']} {model}".strip(), "auto": True, "theme": theme, "brand": brand,
                "groups": [{"id": "left", "row": 1, "w": 0.6, "height": 62, "title": TR["b_left"]},
                           {"id": "right", "row": 1, "w": 0.4, "height": 62, "title": TR["b_right"]}],
                "ports": left + right, "usb": {}}



def main():
    global LANG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    load_plugins()
    extra = {k: v for m in PLUGINS for k, v in getattr(m, "CLI", {}).items()}
    ap.add_argument("mode", nargs="?", default="app", choices=["app", "tray", "gui", "tui", "calibrate", "dump", "json", "make-profile", "report", "waybar", "mouse", *extra])
    ap.add_argument("--lang", choices=LANGS)
    mg = ap.add_argument_group("mouse (SinoWealth): change settings, e.g. dockwatch mouse --dpi 800,1600,3200 --stage 2 --poll 1000")
    mg.add_argument("--dpi", help="DPI stages, comma-separated (100–25600, step 100)")
    mg.add_argument("--stage", type=int, help="current stage, 1-based")
    mg.add_argument("--poll", type=int, choices=[125, 250, 500, 1000], help="polling rate, Hz")
    mg.add_argument("--colors", help="stage indicator colours, comma-separated #rrggbb")
    mg.add_argument("--light", choices=list(SW_FX_BY_NAME), help="lighting effect")
    mg.add_argument("--brightness", type=int, choices=range(0, 5), metavar="0-4", help="lighting brightness")
    mg.add_argument("--speed", type=int, choices=range(1, 4), metavar="1-3", help="lighting speed")
    mg.add_argument("--light-colors", help="effect colours, comma-separated #rrggbb (steady 1, breath1 1, breath7 up to 7, rave 2, constant 6)")
    mg.add_argument("--restore", action="store_true", help="put back the settings the mouse had before DockWatch changed them")
    a = ap.parse_args()
    LANG = detect_lang(load_config(), a.lang)
    {"tui": tui, "calibrate": calibrate, "dump": dump, "json": dump_json, "make-profile": make_profile, "report": make_report, "waybar": waybar,
     "mouse": lambda: mouse_cli(a), **extra}.get(a.mode, lambda: qt_app(a.mode))()


def mouse_cli(a):
    """dockwatch mouse — состояние; с --dpi/--stage/--poll/--colors/--restore — записать в мышь."""
    ch = {}
    if a.dpi:
        ch["stages"] = [int(x) for x in a.dpi.split(",") if x.strip()]
    if a.stage:
        ch["active"] = a.stage - 1
    if a.poll:
        ch["polling"] = a.poll
    if a.colors:
        ch["colors"] = [c.strip() for c in a.colors.split(",")]
    if a.light or a.brightness is not None or a.speed or a.light_colors:
        cur = (sw_mouse_status() or {}).get("light") or {}
        ch["light"] = {"effect": SW_FX_BY_NAME[a.light] if a.light else cur.get("effect"), "brightness": a.brightness,
                       "speed": a.speed, "colors": [c.strip() for c in a.light_colors.split(",")] if a.light_colors else None}
    if not ch and not a.restore:
        print(json.dumps(sw_mouse_status(raw=True), ensure_ascii=False, indent=2))
        return
    st, err = sw_apply(restore=a.restore, **ch)
    print(json.dumps({"ok": not err, "error": err, "state": st}, ensure_ascii=False, indent=2))
    sys.exit(1 if err else 0)


if __name__ == "__main__":
    main()

