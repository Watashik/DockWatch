#!/usr/bin/env python3
"""USBPcap / Wireshark capture (.pcap, Windows USBPcap) → HID report log, one line per transfer:

    SET 05 21 00 ...      host → device  (SET_REPORT, report id first)
    GET 08 21 00 ...      device → host  (GET_REPORT answer)
    EVT 07 02 ...         interrupt IN

The same format OpenMouse uses for its captures, so a vendor app's traffic (HATOR, Redragon…) can be
read and compared: change one setting in the app, see which bytes move.

Usage: python3 tools/usbpcap_hid.py capture.pcap [--device N] [--all]
  --device N  only this USB device address (USBPcapCMD prints it; Wireshark shows it as 1.N.x)
  --all       print every control transfer, not just HID reports

Only the classic pcap format with USBPcap headers (link type 249) is supported — save as "pcap", not "pcapng".
"""
import argparse
import struct
import sys

LINKTYPE_USBPCAP = 249
STAGE_SETUP, STAGE_DATA, STAGE_STATUS, STAGE_COMPLETE = 0, 1, 2, 3
XFER_ISO, XFER_INTERRUPT, XFER_CONTROL, XFER_BULK = 0, 1, 2, 3


def packets(path):
    """(header dict, payload bytes) for each USBPcap record."""
    with open(path, "rb") as f:
        gh = f.read(24)
        if len(gh) < 24:
            raise ValueError("not a pcap file")
        magic = struct.unpack("<I", gh[:4])[0]
        if magic not in (0xA1B2C3D4, 0xA1B23C4D):
            raise ValueError("not a classic pcap (save the capture as .pcap, not .pcapng)")
        if struct.unpack("<I", gh[20:24])[0] != LINKTYPE_USBPCAP:
            raise ValueError("not a USBPcap capture (link type 249)")
        while True:
            rh = f.read(16)
            if len(rh) < 16:
                return
            _ts, _tu, incl, _orig = struct.unpack("<IIII", rh)
            rec = f.read(incl)
            if len(rec) < 27:
                continue
            hlen, irp, status, func, info, bus, dev, ep, xfer, dlen = struct.unpack("<HQIHBHHBBI", rec[:27])
            h = {"irp": irp, "status": status, "info": info, "bus": bus, "dev": dev, "ep": ep, "xfer": xfer,
                 "stage": rec[27] if xfer == XFER_CONTROL and hlen >= 28 else None}
            yield h, rec[hlen:hlen + dlen]


def hexs(b):
    return " ".join(f"{x:02x}" for x in b.rstrip(b"\0")) or "00"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pcap")
    ap.add_argument("--device", type=int)
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    pending = {}  # irp → (setup bytes, OUT data)
    for h, data in packets(a.pcap):
        if a.device is not None and h["dev"] != a.device:
            continue
        if h["xfer"] == XFER_INTERRUPT and h["ep"] & 0x80 and h["info"] & 1 and data:
            print("EVT", hexs(data))
            continue
        if h["xfer"] != XFER_CONTROL:
            continue
        if h["stage"] == STAGE_SETUP and len(data) >= 8:
            pending[h["irp"]] = [data[:8], data[8:]]
        elif h["stage"] == STAGE_DATA and h["irp"] in pending and not h["info"] & 1:
            pending[h["irp"]][1] += data
        elif h["stage"] == STAGE_COMPLETE and h["irp"] in pending:
            setup, out = pending.pop(h["irp"])
            rt, req, val, idx, ln = struct.unpack("<BBHHH", setup)
            if rt == 0x21 and req == 0x09:      # SET_REPORT (hid class, interface)
                print("SET", hexs(out))
            elif rt == 0xA1 and req == 0x01:    # GET_REPORT
                print("GET", hexs(data))
            elif a.all:
                print(f"CTL rt={rt:02x} req={req:02x} val={val:04x} idx={idx:04x} len={ln}", hexs(out or data))
    for irp, (setup, out) in pending.items():
        if a.all:
            print("UNFINISHED", hexs(setup), hexs(out))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as e:
        sys.exit(f"usbpcap_hid: {e}")
