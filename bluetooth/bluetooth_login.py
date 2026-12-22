# pip install bleak
"""
Hands-Free Recipe Coach - Bluetooth account setup + login

1. The laptop lists Bluetooth devices that are PAIRED with Windows
   (stable MAC address + real name). Optional BLE scan is added if bleak is installed.
2. The user picks THEIR phone from the list.
3. Bluetooth address already registered -> LOGIN
   Bluetooth address is new            -> CREATE ACCOUNT (UserID = device name)
4. The user must confirm (a nearby/paired phone is not proof of identity).

One-time setup: pair the phone with the laptop in Windows Settings > Bluetooth & devices.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

try:
    from bleak import BleakScanner
except ImportError:          # BLE scanning is optional
    BleakScanner = None

USERS_FILE = Path("users.json")      # simple local "database"
CLASSIC_SECONDS = 8
BLE_SECONDS = 5.0
MAX_ATTEMPTS = 3


# ---------- tiny user store (key = Bluetooth address) ----------
def load_users() -> dict:
    if USERS_FILE.exists():
        return json.loads(USERS_FILE.read_text())
    return {}


def save_users(users: dict) -> None:
    USERS_FILE.write_text(json.dumps(users, indent=2))


# ---------- Bluetooth discovery ----------
def scan_classic(seconds: int = CLASSIC_SECONDS) -> list[dict]:
    """Windows paired Bluetooth devices: stable MAC address + real name."""
    ps = (
        "Get-PnpDevice -Class Bluetooth | "
        "Where-Object { $_.InstanceId -like 'BTH*DEV_*' } | "
        "ForEach-Object { $_.InstanceId + '|' + $_.FriendlyName + '|' + $_.Status }"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=20,
        )
    except Exception as e:
        print(f"  (could not read paired devices: {e})")
        return []

    devices, seen = [], set()
    for line in result.stdout.splitlines():
        m = re.search(r"DEV_([0-9A-Fa-f]{12})\\[^|]*\|([^|]*)\|(.*)", line)
        if not m:
            continue
        raw = m.group(1).upper()
        name = m.group(2).strip() or "Unknown"
        status = m.group(3).strip()
        address = ":".join(raw[i:i + 2] for i in range(0, 12, 2))
        if address not in seen:
            seen.add(address)
            devices.append({"address": address, "name": name,
                            "kind": "paired", "status": status})
    return devices


async def scan_ble(seconds: float = BLE_SECONDS) -> list[dict]:
    """Bleak: BLE devices that broadcast a name (phones usually don't)."""
    if BleakScanner is None:
        return []
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    devices = []
    for address, (device, adv) in found.items():
        name = adv.local_name or device.name
        if name:
            devices.append({"address": address, "name": name, "kind": "ble"})
    return devices


async def discover_devices() -> list[dict]:
    """Run both scans, never let one failing break the other."""
    results = await asyncio.gather(
        asyncio.to_thread(scan_classic), scan_ble(), return_exceptions=True
    )
    devices, seen = [], set()
    for r in results:
        if isinstance(r, Exception):
            print(f"  (one Bluetooth scan failed: {r})")
            continue
        for d in r:
            if d["address"] not in seen:
                seen.add(d["address"])
                devices.append(d)
    if not devices and all(isinstance(r, Exception) for r in results):
        raise RuntimeError("Bluetooth is unavailable")
    return sorted(devices, key=lambda d: d["name"].lower())


# ---------- user interaction (replace input() with your gestures) ----------
def choose_device(devices: list[dict]) -> dict | None:
    """Let the user pick their phone. Returns None to rescan."""
    print("\nNearby / paired devices:")
    for i, d in enumerate(devices, 1):
        status = f"  ({d['status']})" if d.get("status") else ""
        print(f"  {i}. {d['name']}   [{d['address']}]{status}")
    answer = input("Select YOUR phone by number (0 = scan again): ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(devices):
        return devices[int(answer) - 1]
    return None


def confirm(message: str) -> bool:
    return input(f"{message} (y/n): ").strip().lower() == "y"


# ---------- main flow ----------
async def bluetooth_login() -> dict | None:
    """Returns the logged-in user dict, or None if it failed / was cancelled."""
    users = load_users()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\n[{attempt}/{MAX_ATTEMPTS}] Looking for Bluetooth devices...")
        try:
            devices = await discover_devices()
        except Exception as e:
            print(f"Bluetooth unavailable: {e}")
            print("Turn Bluetooth on, or use QR-code login instead.")
            return None

        if not devices:
            print("No devices found. Pair your phone with this laptop in Windows "
                  "Settings > Bluetooth & devices, then we will try again.")
            continue

        phone = choose_device(devices)
        if phone is None:
            continue                                   # rescan

        address, name = phone["address"], phone["name"]
        now = datetime.now().isoformat(timespec="seconds")

        if address in users:                           # ---- LOGIN
            user = users[address]
            if not confirm(f"Log in as '{user['user_id']}'?"):
                print("Cancelled. Not logged in.")
                return None
        else:                                          # ---- CREATE ACCOUNT
            if not confirm(f"Create a new account for '{name}'?"):
                print("Cancelled. No account created.")
                return None
            user = {"user_id": name, "created": now}
            users[address] = user
            print(f"Account created for '{name}'.")

        user["last_login"] = now
        save_users(users)
        print(f"Login successful. Welcome, {user['user_id']}!")
        return {"address": address, **user}

    print("Login failed. Please try again or use QR-code login.")
    return None


if __name__ == "__main__":
    asyncio.run(bluetooth_login())