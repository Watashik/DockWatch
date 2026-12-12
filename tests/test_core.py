"""Проверки логики DockWatch без железа и без Qt: python -m unittest discover tests"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dockwatch as dw  # noqa: E402


class Profiles(unittest.TestCase):
    def test_all_profiles_load(self):
        for kind in ("laptops", "docks"):
            ps = dw.load_profiles(kind)
            self.assertTrue(ps, kind)
            for p in ps:
                self.assertIn("id", p)
                ids = [x["id"] for x in p.get("ports", [])]
                self.assertEqual(len(ids), len(set(ids)), f"duplicate port ids in {p['id']}")

    def test_top_spec_defaults(self):
        t = dw.top_spec({"name": "Some 15.6 laptop", "brand": "Acer"})
        self.assertEqual(t["keyboard"]["layout"], "numpad")
        t = dw.top_spec({"name": "ThinkPad L14", "brand": "ThinkPad"})
        self.assertTrue(t["trackpoint"])


class Logic(unittest.TestCase):
    def test_sensors_pick(self):
        sn = {"temps": {"CPU": 60.0, "dGPU": 70.0, "SSD": 40.0}, "fans": [1000, 2000]}
        r = dw.sensors_pick(sn, {"temps": ["dGPU"], "fans": [1]})
        self.assertEqual(r, {"temps": {"GPU": 70.0}, "fans": [2000]})
        self.assertIs(dw.sensors_pick(sn, None), sn)

    def test_usb_slow(self):
        self.assertTrue(dw.usb_slow({"version": "3.10", "speed": "480", "cls": "00"}))
        self.assertFalse(dw.usb_slow({"version": "3.10", "speed": "5000", "cls": "00"}))
        self.assertFalse(dw.usb_slow({"version": "3.00", "speed": "480", "cls": "09"}))  # хаб

    def test_dock_compat(self):
        def load(*path):
            with open(os.path.join(dw.PROFILES, *path), encoding="utf-8") as f:
                return json.load(f)
        l14 = load("laptops", "lenovo-thinkpad-l14-gen1.json")
        nitro = load("laptops", "acer-nitro-v15-anv15-51.json")
        aj = load("docks", "lenovo-thinkpad-ultra-dock-40aj.json")
        self.assertEqual(dw.dock_compat(aj, l14, False), "")
        self.assertNotEqual(dw.dock_compat(aj, nitro, False), "")
        self.assertEqual(dw.dock_compat(aj, nitro, True), "")  # уже в доке

    def test_alerts_once(self):
        cfg = {"alerts": True, "alert_temp": 90}
        base = {"ts": 0, "sensors": {"temps": {"CPU": 95.0}, "fans": []}, "power": {"ac": True, "status": "Charging", "pct": "80"},
                "slow_usb": [], "dock_nopower": False}
        st = {}
        a = dw.alerts(base, base, st, cfg)
        self.assertEqual([c for c, _ in a], ["temp"])
        self.assertEqual(dw.alerts(dict(base, ts=1), base, st, cfg), [])  # не повторяется

    def test_unstable_connection(self):
        cfg = {"alerts": True, "alert_temp": 90}
        on = {"ts": 0, "sensors": {"temps": {}}, "power": {"ac": True, "status": "Full", "pct": "100"},
              "slow_usb": [], "dock_nopower": False, "devs": {"046d:c52b:": "Unifying Receiver"}}
        off = dict(on, devs={})
        st, got = {}, []
        for i in range(4):  # отвалился и вернулся 3 раза за минуту
            got += dw.alerts(dict(off, ts=i * 20 + 10), dict(on, ts=i * 20), st, cfg)
            got += dw.alerts(dict(on, ts=i * 20 + 15), dict(off, ts=i * 20 + 10), st, cfg)
        cats = [c for c, _ in got]
        self.assertEqual(cats.count("unstable"), 1)  # одно предупреждение, без повторов
        self.assertIn("Unifying Receiver", next(t for c, t in got if c == "unstable"))
        st2 = {}
        self.assertEqual(dw.alerts(dict(off, ts=500), dict(on, ts=0), st2, cfg), [])  # одно отключение — не повод

    def test_auto_usb_typec_and_elimination(self):
        lap = {"id": "t", "groups": [{"id": "left"}, {"id": "right"}],
               "ports": [{"id": "c", "kind": "usbc", "g": "left", "typec": "port1"},
                         {"id": "a1", "kind": "usb", "g": "left"}, {"id": "a2", "kind": "usb", "g": "right"}]}
        orig = dw.root_ports
        dw.root_ports = lambda: [{"keys": {"lap:1-1", "lap:2-1"}, "typec": "port1", "panel": "left"},
                                 {"keys": {"lap:1-2", "lap:2-2"}, "typec": "", "panel": "left"},
                                 {"keys": {"lap:3-1", "lap:4-1"}, "typec": "", "panel": "right"}]
        try:
            dw._AUTO["key"] = None
            m = dw.auto_usb(lap, {})
        finally:
            dw.root_ports = orig
        self.assertEqual(m["lap:1-1"], "c")
        self.assertEqual(m["lap:1-2"], "a1")
        self.assertEqual(m["lap:3-1"], "a2")

    @unittest.skipIf(sys.platform == "win32", "на Windows режимы мониторов не читаются")
    def test_mode_text_fallback(self):
        dw._DM.update(t=1e18, modes={"HDMI-A-1": (2560, 1440, 143.9, 1.25)})
        self.assertEqual(dw.mode_text("HDMI-A-1", "x"), "2560×1440 · 144 Hz · ×1.25")
        self.assertEqual(dw.mode_text("DP-9", "1920x1080"), "1920x1080")


if __name__ == "__main__":
    unittest.main()


class Config(unittest.TestCase):
    """Настройки: кэш видит изменения файла, битый файл не теряется, копии независимы."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.saved = (dw.CONFIG, dw.OLD_CONFIG, dw.CONFIG_DIR)
        dw.CONFIG_DIR = self.dir
        dw.CONFIG = os.path.join(self.dir, "config.json")
        dw.OLD_CONFIG = os.path.join(self.dir, "old.json")
        dw._CFG_CACHE["key"] = None

    def tearDown(self):
        import shutil
        dw.CONFIG, dw.OLD_CONFIG, dw.CONFIG_DIR = self.saved
        dw._CFG_CACHE["key"] = None
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_roundtrip_and_isolation(self):
        c = dw.load_config()
        c["labels"]["usb1"] = "Мышь"
        dw.save_config(c)
        a = dw.load_config()
        self.assertEqual(a["labels"]["usb1"], "Мышь")
        a["labels"]["usb1"] = "changed, not saved"
        self.assertEqual(dw.load_config()["labels"]["usb1"], "Мышь")  # кэш не портится чужими правками

    def test_external_change_seen(self):
        dw.save_config(dict(dw.load_config(), theme="ibm"))
        self.assertEqual(dw.load_config()["theme"], "ibm")
        with open(dw.CONFIG) as f:
            raw = json.load(f)
        raw["theme"] = "thinkpad"
        with open(dw.CONFIG, "w") as f:
            json.dump(raw, f, indent=4)  # другой размер файла
        self.assertEqual(dw.load_config()["theme"], "thinkpad")

    def test_broken_config_backed_up(self):
        with open(dw.CONFIG, "w") as f:
            f.write('{"usb": {"lap:1-1": "usb1"')  # обрезан
        c = dw.load_config()
        self.assertEqual(c["usb"], {})
        backups = [x for x in os.listdir(self.dir) if x.startswith("config.json.broken-")]
        self.assertEqual(len(backups), 1)


class Cache(unittest.TestCase):
    def test_ttl_cache(self):
        n = []
        f = lambda: n.append(1) or len(n)  # noqa: E731
        self.assertEqual(dw.ttl_cache("t-test", 60, f), 1)
        self.assertEqual(dw.ttl_cache("t-test", 60, f), 1)
        self.assertEqual(dw.ttl_cache("t-test", 0, f), 2)


class Desktop(unittest.TestCase):
    def test_profile_decides_not_chassis(self):
        saved = dw.dmi
        try:
            dw.dmi = lambda keys=None: {"chassis_type": "3"}  # корпус «Desktop» (как у виртуалки CI)
            self.assertFalse(dw.is_desktop({"id": "lenovo-thinkpad-l14-gen1"}))  # выбран профиль ноутбука
            self.assertTrue(dw.is_desktop({"id": "ecs-h61h2-m2", "desktop": True}))
            self.assertTrue(dw.is_desktop())  # профиля нет — по корпусу
        finally:
            dw.dmi = saved

    def test_desktop_layout_from_firmware_panels(self):
        saved = (dw.phys_usb_ports, dw.dmi, dw.IS_WIN)
        try:
            dw.IS_WIN = False
            dw.dmi = lambda keys=None: {"sys_vendor": "ASUS", "product_name": "", "board_vendor": "ASUSTeK", "board_name": "PRIME B450M-A"}
            dw.phys_usb_ports = lambda: [
                {"keys": ["1-1", "2-1"], "panel": "back", "typec": False},
                {"keys": ["1-2"], "panel": "back", "typec": True},
                {"keys": ["1-5", "2-5"], "panel": "front", "typec": False},
            ]
            p = dw.generic_desktop()
            ids = {x["id"]: x for x in p["ports"]}
            self.assertTrue(p["desktop"])
            self.assertEqual(ids["usb2"]["kind"], "usbc")
            self.assertEqual(ids["f_usb1"]["g"], "front")
            self.assertEqual(p["usb"]["lap:2-5"], "f_usb1")
            self.assertEqual(p["usb"]["lap:2-1"], "usb1")
            dw.phys_usb_ports = lambda: [{"keys": ["1-1"], "panel": "", "typec": False}]  # прошивка молчит
            p = dw.generic_desktop()
            self.assertEqual(p["usb"], {})
            self.assertEqual(sum(1 for x in p["ports"] if x["kind"] == "usb"), 6)  # типовые 4 сзади + 2 спереди
        finally:
            dw.phys_usb_ports, dw.dmi, dw.IS_WIN = saved


class UsbPower(unittest.TestCase):
    def test_hub_overload(self):
        devs = {
            "3-1": {"cls": "09", "selfpow": False, "speed": "480", "product": "Cheap hub", "ma": 100},
            "3-1.1": {"cls": "00", "ma": 500}, "3-1.2": {"cls": "00", "ma": 200},
            "3-1.2.1": {"cls": "00", "ma": 500},  # внук — не прямой потомок, не считаем
            "3-2": {"cls": "09", "selfpow": True, "speed": "480", "product": "Powered hub", "ma": 0},
            "3-2.1": {"cls": "00", "ma": 900},
        }
        self.assertEqual(dw.hub_overload(devs), [("Cheap hub", 700, 500)])
        devs["3-1"]["speed"] = "5000"  # USB 3: 900 мА — хватает
        self.assertEqual(dw.hub_overload(devs), [])


class SinoWealthMouse(unittest.TestCase):
    def test_decode_pulsar2pro_block(self):
        # начало реального блока HATOR Pulsar 2 Pro Wireless (отчёт 8, банк 0x21)
        head = bytes.fromhex("08 21 00 00 00 00 00 00 64 11 04 37 00 04 00 09 00 0e 00 17 00 27 00 4f 00 9f 00")
        b = head + bytes(520 - len(head))
        d = dw.sw_decode(b)
        self.assertEqual(d["dpi_stages"], [500, 1000, 1500, 2400, 4000, 8000, 16000])
        self.assertEqual(d["dpi"], 1500)
        self.assertEqual(d["polling"], 1000)
        self.assertEqual(dw.sw_decode(b"\x05\x21" + bytes(60)), {})  # не тот отчёт

    def block(self):
        head = bytes.fromhex("08 21 00 00 00 00 00 00 64 11 04 37 00 04 00 09 00 0e 00 17 00 27 00 4f 00 9f 00")
        b = bytearray(head + bytes(dw.SW_CFG_LEN - len(head)))
        b[0x2D:0x30] = bytes.fromhex("00ff00")
        b[dw.SW_CFG_LEN - 2] = 0xA5
        return bytes(b) + bytes(520 - dw.SW_CFG_LEN)

    def test_encode_changes_only_named_bytes(self):
        b = self.block()
        nb = dw.sw_encode(b, polling=500)
        self.assertEqual([i for i in range(dw.SW_CFG_LEN) if nb[i] != b[i]], [0x0A])
        d = dw.sw_decode(bytes(dw.sw_encode(b, stages=[400, 800, 3200], active=2, colors=["#ff0000", "00ff00", "#0000FF"])))
        self.assertEqual(d["dpi_stages"], [400, 800, 3200])
        self.assertEqual(d["dpi"], 3200)
        self.assertEqual(d["colors"], ["#ff0000", "#00ff00", "#0000ff"])
        self.assertEqual(dw.sw_encode(b), bytearray(b[:dw.SW_CFG_LEN]))  # без изменений — тот же блок

    def test_encode_rejects_bad_values(self):
        b = self.block()
        for kw in ({"polling": 333}, {"stages": [150]}, {"stages": [30000]}, {"stages": []}, {"stages": [800] * 9},
                   {"active": 7}, {"colors": ["red"]}):
            with self.assertRaises(ValueError, msg=kw):
                dw.sw_encode(b, **kw)
        with self.assertRaises(ValueError):
            dw.sw_encode(bytes(520))  # не блок настроек — не пишем

    def test_shrinking_stages_keeps_active_valid(self):
        d = dw.sw_decode(bytes(dw.sw_encode(self.block(), stages=[800, 1600])))  # была активна 3-я из 7
        self.assertEqual(d["dpi"], 800)

    FULL = ("08210000000000006411043700040009000e00170027004f009f0000000000000000000000000000000000000000ff000000"
            "ffff0000ffff0000ffffff00ffffffff00000006420040ff00ff4207ff000000ff000000ff00ffffffff00fa00faffffff02"
            "42400000ffff00ffffff00ffff00ff66d20000000000000000000000000000004200ff00ff00ff424202ff000000000000ff"
            "0000a500")

    def full(self):
        b = bytes.fromhex(self.FULL.replace(" ", ""))
        self.assertEqual(len(b), dw.SW_CFG_LEN)
        return b + bytes(520 - len(b))

    def test_light_decode_real_block(self):
        lt = dw.sw_decode(self.full())["light"]  # HATOR Pulsar 2 Pro: разноцветная статика, яркость 4
        self.assertEqual(lt["effect"], 6)
        m = lt["modes"]
        self.assertEqual(m[2], {"brightness": 4, "speed": 0, "colors": ["#ff00ff"]})
        self.assertEqual(m[3]["colors"], ["#ff0000", "#00ff00", "#0000ff", "#00ffff", "#ffff00", "#fa00fa", "#ffffff"])
        self.assertEqual(m[7]["colors"], ["#00ff00", "#ff00ff"])
        self.assertEqual(m[10], {"brightness": 0, "speed": 2, "colors": ["#ff0000"]})
        self.assertEqual(m[1], {"brightness": 4, "speed": 2})

    def test_light_encode(self):
        b = self.full()
        nb = dw.sw_encode(b, light={"effect": 1, "brightness": 2, "speed": 3})
        self.assertEqual([i for i in range(dw.SW_CFG_LEN) if nb[i] != b[i]], [0x45, 0x46])
        self.assertEqual((nb[0x45], nb[0x46]), (1, 0x23))
        nb = dw.sw_encode(b, light={"effect": 3, "colors": ["#112233", "#445566"]})
        lt = dw.sw_light(nb)
        self.assertEqual(lt["modes"][3]["colors"], ["#112233", "#445566"])
        self.assertEqual(dw.sw_light(dw.sw_encode(b, light={"effect": 2, "colors": ["#abcdef"]}))["modes"][2]["colors"], ["#abcdef"])
        self.assertEqual(dw.sw_encode(b, light={"effect": 0})[0x45], 0)
        for bad in ({"effect": 42}, {"effect": 1, "brightness": 5}, {"effect": 1, "speed": 0}, {"effect": 7, "colors": ["#fff000"] * 3},
                    {"effect": 2, "colors": ["red"]}):
            with self.assertRaises(ValueError, msg=bad):
                dw.sw_encode(b, light=bad)
        nolight = bytearray(b); nolight[0x45] = 0xFF
        self.assertNotIn("light", dw.sw_decode(bytes(nolight)))
        with self.assertRaises(ValueError):
            dw.sw_encode(bytes(nolight), light={"effect": 2})

    def test_frame(self):
        fr = dw.sw_frame(self.block())
        self.assertEqual(len(fr), 520)
        self.assertEqual(fr[3], dw.SW_CFG_LEN - 8)
        self.assertEqual(fr[dw.SW_CFG_LEN - 2], 0xA5)

    def test_text(self):
        self.assertIn("32%", dw.sw_mouse_text({"battery": 32, "charging": False, "dpi": 1500, "polling": 1000, "linked": True}))
        self.assertEqual(dw.sw_mouse_text({"error": "permission"}), "")


class Detect(unittest.TestCase):
    CASES = [  # (product_version, product_name) → профиль (или None — не должен совпасть ни с чем из новых)
        (("ThinkPad X1 Carbon Gen 12", "21KC0012US"), "lenovo-thinkpad-x1-carbon-gen12"),
        (("ThinkPad T14 Gen 5", "21ML005JGE"), "lenovo-thinkpad-t14-gen5"),
        (("ThinkPad T14s Gen 5", "21LS001QGE"), None),
        (("ThinkPad E14 Gen 6", "21M3002KGE"), "lenovo-thinkpad-e14-gen6"),
        (("Legion 5 16IRX9", "83DG"), "lenovo-legion-5-16irx9"),
        (("", "XPS 13 9340"), "dell-xps-13-9340"),
        (("1.0", "ROG Zephyrus G14 GA403UV_GA403UV"), "asus-rog-zephyrus-g14-ga403"),
        (("1.0", "ASUS TUF Gaming A15 FA507UV_FA507UV"), "asus-tuf-gaming-a15-fa507"),
        (("", "HP EliteBook 840 14 inch G11 Notebook PC"), "hp-elitebook-840-g11"),
        (("", "HP EliteBook 840 14 inch G10 Notebook PC"), None),
        (("A6", "Laptop 13 (AMD Ryzen 7040Series)"), "framework-laptop-13"),
        (("1.0", "ASUS Vivobook 15 X1504VA_X1504VA"), "asus-vivobook-15-x1504"),
        (("V1.11", "Aspire A515-58M"), "acer-aspire-5-a515-58"),
        (("1.0", "ASUS Zenbook 14 UX3405MA_UX3405MA"), "asus-zenbook-14-oled-ux3405"),
        (("", "Latitude 5440"), "dell-latitude-5440"),
        (("ThinkPad T480", "20L5000AUS"), "lenovo-thinkpad-t480"),
        (("ThinkPad T480s", "20L7001SUS"), None),
        (("ThinkPad T490", "20N2000KUS"), "lenovo-thinkpad-t490"),
        (("ThinkPad T490s", "20NX0009US"), None),
        (("IdeaPad Slim 5 14IMH9", "83DA"), "lenovo-ideapad-slim-5-14-gen9"),
        (("ThinkPad T14 Gen 1", "20S0000SUS"), "lenovo-thinkpad-t14-gen1-gen2"),
        (("ThinkPad T14 Gen 2i", "20W0000SUS"), "lenovo-thinkpad-t14-gen1-gen2"),
        (("ThinkPad L14 Gen 2", "20X1000SUS"), "lenovo-thinkpad-l14-gen2"),
        (("ThinkPad X280", "20KF001JUS"), "lenovo-thinkpad-x280"),
        (("", "OMEN by HP Gaming Laptop 16-wf1xxx"), "hp-omen-16-wf1"),
        (("", "HP Pavilion Laptop 15-eh3xxx"), "hp-pavilion-15-eg-eh"),
        (("", "HP Pavilion Laptop 15-eg3xxx"), "hp-pavilion-15-eg-eh"),
        (("IdeaPad Slim 3 15IAH8", "83ER"), "lenovo-ideapad-slim-3-15-2023"),
        (("IdeaPad Gaming 3 15ACH6", "82K2"), "lenovo-ideapad-gaming-3-15ach6"),
        (("LOQ 15IRH8", "82XV"), "lenovo-loq-15irh8"),
        (("", "Victus by HP Gaming Laptop 15-fb0xxx"), "hp-victus-15-fb0"),
        (("REV:1.0", "Katana 15 B13VFK"), "msi-katana-15-b13v"),
        (("V1.07", "Nitro AN515-58"), "acer-nitro-5-an515-58"),
        (("V1.04", "Nitro ANV15-51"), "acer-nitro-v15-anv15-51"),
    ]

    def test_dmi_matching(self):
        saved = dw.dmi
        try:
            for (ver, name), want in self.CASES:
                dw.dmi = lambda keys=None, v=ver, n=name: {"product_version": v, "product_name": n, "product_family": "",
                                                           "sys_vendor": "", "board_vendor": "", "board_name": ""}
                _, lap = dw.detect_profiles({"dock": ""}, {})
                got = lap["id"] if lap else None
                if want is None:
                    self.assertNotIn(got, [w for _, w in self.CASES if w], f"{name!r} matched {got}")
                else:
                    self.assertEqual(got, want, f"{ver!r} / {name!r}")
        finally:
            dw.dmi = saved


class Events(unittest.TestCase):
    def test_mouse_battery_change_is_not_a_replug(self):
        def snap(bat):
            return {"docked": False, "loose": [], "media": {},
                    "ports": {"usb1": {"label": "USB 1", "items": [f"🖱 Receiver · USB 1 · 🔋 {bat}% · 1500 DPI · 1000 Гц"]}}}
        self.assertEqual(dw.diff(snap(27), snap(26)), [])
        gone = dict(snap(27), ports={"usb1": {"label": "USB 1", "items": []}})
        self.assertEqual(len(dw.diff(snap(27), gone)), 1)  # настоящее отключение — по-прежнему событие


class PowerCut(unittest.TestCase):
    def snap(self, ac, pct, ts):
        return {"ts": ts, "power": {"ac": ac, "pct": str(pct), "status": "Charging" if ac else "Discharging", "watts": 8.0, "wh": 40.0},
                "slow_usb": [], "periph": [], "sensors": {}}

    def test_cut_and_back(self):
        st, cfg = {}, {"alerts": True}
        out = dw.alerts(self.snap(False, 90, 100), self.snap(True, 90, 99), st, cfg)
        self.assertEqual([c for c, _ in out], ["power_cut"])
        self.assertIn("90%", out[0][1])
        self.assertIn("5", out[0][1])  # 40 Вт·ч / 8 Вт ≈ 5 ч
        out = dw.alerts(self.snap(True, 70, 100 + 3 * 3600), self.snap(False, 70, 100 + 3 * 3600 - 60), st, cfg)
        self.assertEqual([c for c, _ in out], ["power_cut"])
        self.assertIn("−20%", out[0][1])

    def test_no_battery_no_alert(self):
        s0 = self.snap(True, 0, 1); s0["power"]["pct"] = ""
        s1 = self.snap(False, 0, 2); s1["power"]["pct"] = ""
        self.assertEqual(dw.alerts(s1, s0, {}, {"alerts": True}), [])


class BatteryHistory(unittest.TestCase):
    def test_spans(self):
        h = [(t * 60, 100, True, 0) for t in range(10)] + [(t * 60, 100 - t, False, 6) for t in range(10, 40)] + \
            [(t * 60, 70, True, 0) for t in range(40, 50)]
        sp = dw.bat_spans(h)
        self.assertEqual(len(sp), 1)
        self.assertEqual((sp[0][2], sp[0][3]), (90, 61))
        gap = [(0, 90, False, 5), (60, 89, False, 5), (5000, 80, False, 5), (5060, 79, False, 5)]
        self.assertEqual(len(dw.bat_spans(gap, gap=600)), 0)  # куски короче двух минут после разрыва (сон) не считаются

    def test_estimate(self):
        h = [(t * 60, 80 - t // 3, False, 7) for t in range(21)]  # −1% за 3 минуты → 20%/ч
        self.assertAlmostEqual(dw.bat_estimate(h, {"ac": False}), 73 / 20, delta=0.5)
        self.assertIsNone(dw.bat_estimate(h, {"ac": True}))


class QuietHours(unittest.TestCase):
    def at(self, h, m):
        import time as t_
        lt = list(t_.localtime()); lt[3], lt[4] = h, m
        return t_.mktime(tuple(lt))

    def test_overnight(self):
        cfg = {"quiet": [23 * 60, 8 * 60]}
        self.assertTrue(dw.in_quiet_hours(cfg, self.at(2, 0)))
        self.assertTrue(dw.in_quiet_hours(cfg, self.at(23, 30)))
        self.assertFalse(dw.in_quiet_hours(cfg, self.at(12, 0)))
        self.assertFalse(dw.in_quiet_hours({"quiet": None}, self.at(2, 0)))
        self.assertTrue(dw.in_quiet_hours({"quiet": [9 * 60, 17 * 60]}, self.at(10, 0)))


class DeviceHistory(unittest.TestCase):
    def test_seen_before(self):
        import tempfile
        old = dw.DEV_SEEN
        with tempfile.TemporaryDirectory() as d:
            dw.DEV_SEEN = os.path.join(d, "devices.json")
            dw._DEVSEEN.update(keys=None, data=None)
            try:
                dw.dev_seen_update({"a:1:-": "Flash", "b:2:-": "Mouse"})
                dw.dev_seen_update({"b:2:-": "Mouse"})            # флешку вынули
                past = dw.dev_seen_list({"b:2:-"})
                self.assertEqual([p[0] for p in past], ["Flash"])
                dw.dev_seen_update({"a:1:-": "Flash", "b:2:-": "Mouse"})  # вставили снова
                dw._DEVSEEN.update(keys=None, data=None)           # перечитать с диска
                self.assertEqual(dict((p[0], p[2]) for p in dw.dev_seen_list())["Flash"], 2)
            finally:
                dw.DEV_SEEN = old
                dw._DEVSEEN.update(keys=None, data=None)


class BatteryFull(unittest.TestCase):
    def test_full_once(self):
        mk = lambda st, pct, ts: {"ts": ts, "power": {"ac": True, "pct": str(pct), "status": st, "watts": 0, "wh": 50.0},
                                  "slow_usb": [], "periph": [], "sensors": {}}
        out = dw.alerts(mk("Full", 100, 2), mk("Charging", 99, 1), {}, {"alerts": True})
        self.assertEqual([c for c, _ in out], ["battery"])
        self.assertEqual(dw.alerts(mk("Full", 100, 3), mk("Full", 100, 2), {}, {"alerts": True}), [])


class OutageSchedule(unittest.TestCase):
    def test_next(self):
        dw._OUTAGE["spans"] = [(100, 200, "off"), (300, 400, "off")]
        try:
            self.assertEqual(dw.outage_next(150)[0], 100)
            self.assertEqual(dw.outage_next(250)[0], 300)
            self.assertIsNone(dw.outage_next(500))
        finally:
            dw._OUTAGE["spans"] = []


class MouseEstimate(unittest.TestCase):
    def test_days(self):
        d = 86400
        rows = [(0, 100, True), (100, 100, False), (100 + d, 90, False), (100 + 2 * d, 80, False)]  # −10 %/сутки
        self.assertAlmostEqual(dw.mouse_estimate(rows), 8.0, delta=0.1)
        self.assertIsNone(dw.mouse_estimate(rows[:2]))
        self.assertIsNone(dw.mouse_estimate([(0, 50, False), (3600, 49, False)]))  # мало данных
        self.assertIsNone(dw.mouse_estimate(rows + [(200 + 2 * d, 81, True)]))     # поставили заряжаться


class InternetAlerts(unittest.TestCase):
    def test_lost_and_back(self):
        mk = lambda inet, ts: {"ts": ts, "power": {}, "slow_usb": [], "periph": [], "sensors": {}, "net": {"inet": inet}}
        st = {}
        self.assertEqual([c for c, _ in dw.alerts(mk("none", 10), mk("full", 0), st, {"alerts": True})], ["net"])
        out = dw.alerts(mk("full", 10 + 3600), mk("none", 3000), st, {"alerts": True})
        self.assertEqual([c for c, _ in out], ["net"])
        self.assertEqual(dw.alerts(mk("full", 5), mk(None, 0), {}, {"alerts": True}), [])  # первое значение — без тревоги


class MouseApply(unittest.TestCase):
    """sw_apply с поддельной мышью: бэкап перед первой записью, проверка чтением, «вернуть как было», спящая мышь."""
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (dw.SW_BACKUP, dw.sw_open)
        dw.SW_BACKUP = os.path.join(self.tmp.name, "mouse-backup.bin")
        head = bytes.fromhex("08 21 00 00 00 00 00 00 64 11 04 37 00 04 00 09 00 0e 00 17 00 27 00 4f 00 9f 00")
        blk = bytearray(head + bytes(dw.SW_CFG_LEN - len(head))); blk[dw.SW_CFG_LEN - 2] = 0xA5
        test = self

        class Fake:
            kind = "receiver"
            linked = True
            mem = bytes(blk) + bytes(520 - dw.SW_CFG_LEN)
            drop = False

            def cmd(self, c):
                return bytes([5, c, 1 if Fake.linked else 0]) + bytes(5)

            def bank(self):
                return Fake.mem

            def write_bank(self, b):
                test.writes += 1
                if not Fake.drop:  # «мышь» приняла запись
                    Fake.mem = bytes(b[:dw.SW_CFG_LEN]) + bytes(520 - dw.SW_CFG_LEN)

            def close(self):
                pass
        self.Fake, self.writes = Fake, 0
        dw.sw_open = lambda: Fake()

    def tearDown(self):
        dw.SW_BACKUP, dw.sw_open = self.old
        self.tmp.cleanup()

    def test_write_backup_restore(self):
        st, err = dw.sw_apply(polling=500, stages=[800, 1600])
        self.assertEqual(err, "")
        self.assertEqual((st["polling"], st["dpi_stages"]), (500, [800, 1600]))
        self.assertTrue(os.path.exists(dw.SW_BACKUP))
        st, err = dw.sw_apply(restore=True)
        self.assertEqual((err, st["polling"], len(st["dpi_stages"])), ("", 1000, 7))

    def test_no_write_when_unchanged(self):
        dw.sw_apply(polling=1000)
        self.assertEqual(self.writes, 0)

    def test_sleeping_and_verify(self):
        self.Fake.linked = False
        self.assertEqual(dw.sw_apply(polling=500), (None, "off"))
        self.Fake.linked, self.Fake.drop = True, True
        self.assertEqual(dw.sw_apply(polling=500)[1], "verify")
        self.assertEqual(dw.sw_apply(polling=333)[1], "polling 333")


class CameraProbe(unittest.TestCase):
    def test_short_open_ignored(self):
        dw._CAM_SEEN.clear()
        self.assertEqual(dw.cam_stable(["Discord"], 100), [])     # открыл
        self.assertEqual(dw.cam_stable(["Discord"], 103), [])     # 3 с — проверка устройств
        self.assertEqual(dw.cam_stable([], 104), [])              # закрыл — событий нет
        self.assertEqual(dw.cam_stable(["Discord"], 200), [])
        self.assertEqual(dw.cam_stable(["Discord"], 207), ["Discord"])  # держит дольше 6 с — настоящий звонок
        dw._CAM_SEEN.clear()


class DockDetect(unittest.TestCase):
    CASES = [("17ef:a396", "lenovo-thinkpad-usb-c-dock-gen2-40as"), ("413c:b06e", "dell-wd19"),
             ("17ef:3082", "lenovo-thinkpad-thunderbolt-3-dock-40ac"), ("17ef:3070", "lenovo-thinkpad-ultra-dock-40aj")]

    def test_docks_by_usb_ids(self):
        for vp, want in self.CASES:
            v, p = vp.split(":")
            dock, _lap = dw.detect_profiles({"dock": want}, {"x": {"vid": v, "pid": p}})
            self.assertEqual((dock or {}).get("id"), want, vp)
        self.assertIsNone(dw.detect_profiles({}, {"x": {"vid": "0bda", "pid": "5487"}})[0])  # общий хаб Realtek — не док


class DockTroublemakers(unittest.TestCase):
    DOCK = {"match": {"usb_hubs": [["17ef", "3070"], ["17ef", "3071"]]}}

    @staticmethod
    def dev(vid, pid):
        return {"vid": vid, "pid": pid, "serial": ""}

    def test_gamepad_behind_dock_hub(self):
        devs = {"1-2": self.dev("17ef", "3071"), "1-2.1": self.dev("0bda", "5411"), "1-2.1.3": self.dev("3537", "105d")}
        bad = dw.bad_on_dock(devs, self.DOCK)
        self.assertEqual([b[1] for b in bad], ["GameSir G7 Pro"])

    def test_gamepad_in_laptop_port_is_fine(self):
        devs = {"1-2": self.dev("17ef", "3071"), "3-1": self.dev("3537", "1022")}
        self.assertEqual(dw.bad_on_dock(devs, self.DOCK), [])
        self.assertEqual(dw.bad_on_dock(devs, None), [])

    def test_profile_can_add_devices(self):
        dock = dict(self.DOCK, bad_devices=[{"usb": ["1234:abcd"], "name": "Thing", "why": {"en": "x", "uk": "x", "ru": "x"}}])
        devs = {"1-2": self.dev("17ef", "3070"), "1-2.4": self.dev("1234", "abcd")}
        self.assertEqual([b[1] for b in dw.bad_on_dock(devs, dock)], ["Thing"])


class Caches(unittest.TestCase):
    def test_profiles_cached_copy_is_independent(self):
        a = dw.load_profiles("docks")
        a[0]["name"] = "changed"
        self.assertNotEqual(dw.load_profiles("docks")[0]["name"], "changed")
