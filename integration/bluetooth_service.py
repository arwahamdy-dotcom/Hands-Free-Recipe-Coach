"""
bluetooth_service.py - Bluetooth login for the website.

Uses the Bluetooth team's code UNCHANGED (bluetooth/bluetooth_login.py):
    scan_classic()      paired devices (Windows PowerShell): stable MAC + name
    scan_ble() / discover_devices()   optional BLE scan if `bleak` is installed
    load_users()        bluetooth/users.json   (key = phone's Bluetooth address)

Every few seconds it looks for a REGISTERED phone nearby and, when one appears,
sends  {"user": {"user_id","name","address","registered":true}}  over UDP :5005
to the hub, which forwards it to the page -> the page loads that user's profile
(saved recipes, history, suggestions by time of day). This is "login by Bluetooth".

Sign-up (name, e-mail, gender + pick the phone) is the team's own window:
    python run.py signup          (= bluetooth/login_gui.py, unchanged)

    python bluetooth_service.py                      # real Bluetooth
    python bluetooth_service.py --fake "rahma"       # pretend that phone is near (no Bluetooth needed)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import sys
import time

import config as C

sys.path.insert(0, str(C.BLUETOOTH_DIR))
os.chdir(C.BLUETOOTH_DIR)                      # their users.json path is relative
import bluetooth_login as bl                   # noqa: E402  (their file, unchanged)


def send(obj):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(json.dumps(obj).encode("utf-8"), (C.HOST, C.UDP_EVENTS_PORT))
    s.close()


def clean(text: str) -> str:
    return (text or "").strip("\u200e\u200f \t")


def user_payload(address: str, u: dict) -> dict:
    return {"user_id": u.get("user_id") or u.get("name"), "name": u.get("name") or u.get("user_id"),
            "address": address, "email": u.get("email"), "registered": True}


def find_registered(devices: list[dict], users: dict, paired_is_enough: bool) -> list[str]:
    """Addresses of registered phones that are around right now."""
    out = []
    for d in devices:
        if d["address"] not in users:
            continue
        status = (d.get("status") or "").strip().lower()
        if paired_is_enough or d.get("kind") == "ble" or status in ("ok", ""):
            out.append(d["address"])
    # most recent login first
    return sorted(out, key=lambda a: users[a].get("last_login", ""), reverse=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=1.5, help="seconds between scans")
    ap.add_argument("--paired-is-enough", action="store_true",
                    help="a registered phone that is only PAIRED (not connected) also logs in")
    ap.add_argument("--fake", metavar="USER_ID_OR_ADDRESS",
                    help="pretend this registered phone is nearby (demo without Bluetooth)")
    ap.add_argument("--seconds", type=float, default=0)
    args = ap.parse_args(argv)
    started = time.time()
    announced = None
    rounds = 0
    print("[bluetooth] service started" + (f" (FAKE: {args.fake})" if args.fake else ""), flush=True)
    while True:
        users = bl.load_users()                                       # their function
        if args.fake:
            key = args.fake.strip().lower()
            addr = next((a for a, u in users.items()
                         if a.upper() == args.fake.upper() or str(u.get("user_id", "")).lower() == key
                         or str(u.get("name", "")).lower() == key), None)
            present = [addr] if addr else []
            if not addr:
                print(f"[bluetooth] --fake {args.fake!r} is not in users.json", flush=True)
        else:
            # Fast path: the paired-devices list (their scan_classic) answers in ~1-2 s.
            # The slow BLE scan (+5 s) only runs when nobody was found, and only every 4th round.
            rounds += 1
            try:
                devices = bl.scan_classic()                           # their function
            except Exception as e:                                    # noqa: BLE001
                print(f"[bluetooth] unavailable: {e}", flush=True)
                devices = []
            present = find_registered(devices, users, True if args.paired_is_enough else False)
            if not present and rounds % 4 == 0:
                try:
                    devices = asyncio.run(bl.discover_devices())      # their function (classic + BLE)
                    present = find_registered(devices, users, args.paired_is_enough)
                except Exception as e:                                # noqa: BLE001
                    print(f"[bluetooth] unavailable: {e}", flush=True)
        top = present[0] if present else None
        if top:
            send({"user": user_payload(top, users[top])})            # repeated on purpose: UDP can be lost if
            if top != announced:                                      # the hub is not up yet; the hub ignores
                print(f"[bluetooth] login: {users[top].get('user_id')} [{top}]", flush=True)   # repeats
            announced = top
        else:
            announced = None
        if args.seconds and time.time() - started >= args.seconds:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
