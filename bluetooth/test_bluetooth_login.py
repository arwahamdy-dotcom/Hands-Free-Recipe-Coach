# Runs the login logic with FAKE Bluetooth scans (no phone needed).
# Put this file next to bluetooth_login.py, then run:  py -3.11 test_bluetooth_login.py
import asyncio, builtins, tempfile
from pathlib import Path
import bluetooth_login as b

b.USERS_FILE = Path(tempfile.mkdtemp()) / "users.json"   # don't touch your real users.json

devices = [
    {"address": "AA:11", "name": "realme C53", "kind": "classic"},
    {"address": "BB:22", "name": "60\" Crystal UHD", "kind": "ble"},
]
b.scan_classic = lambda *a, **k: [d for d in devices if d["kind"] == "classic"]
async def fake_ble(*a, **k):
    return [d for d in devices if d["kind"] == "ble"]
b.scan_ble = fake_ble

def run(title, answers):
    print(f"\n===== {title} =====")
    it = iter(answers)
    def fake_input(prompt):
        a = next(it); print(prompt + a); return a
    builtins.input = fake_input
    return asyncio.run(b.bluetooth_login())

# list is sorted by name: 1 = 60" Crystal UHD, 2 = realme C53
r1 = run("1. New user picks their phone", ["2", "y"])
assert r1 and r1["user_id"] == "realme C53"
r2 = run("2. Same phone logs in again", ["2", "y"])
assert r2 and r2["user_id"] == "realme C53" and r2["created"] == r1["created"]
r3 = run("3. User declines", ["2", "n"]);          assert r3 is None
r4 = run("4. Rescan (0), then picks phone", ["0", "2", "y"]); assert r4
devices.clear()
r5 = run("5. No devices nearby", []);              assert r5 is None
print("\nALL TESTS PASSED")
