"""
Hands-Free Recipe Coach - one command starts the whole system.

    python run.py                    webcam + Bluetooth login + website   (normal use)
    python run.py --demo             scripted fake hand instead of a webcam (no hardware needed)
    python run.py --fake-bt rahma    pretend phone "rahma" is nearby (no Bluetooth needed)
    python run.py --no-bluetooth     skip the Bluetooth service
    python run.py --camera 1         use another camera
    python run.py --no-browser       do not open the browser
    python run.py signup             open the team's account window (bluetooth/login_gui.py)
    python run.py test               run all offline tests (gestures, bluetooth, integration)

Parts and how they talk (sockets only):
    camera_worker.py --UDP--> hub.py <--UDP-- bluetooth_service.py
                              hub.py <--WebSocket/HTTP--> browser (web/index.html)
"""
import argparse
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INT = ROOT / "integration"


def run_tests():
    jobs = [("packaged models", ["test_models.py"], INT),
            ("circle runtime settings", ["test_circle_live.py"], INT),
            ("ingredient tracking", ["test_tracking.py"], INT), ("quadrant gaze", ["test_quadrant.py"], INT), ("gaze detail", ["test_gaze_detail.py"], INT), ("gesture engine", ["test_engine.py"], ROOT / "gestures"),
            ("gesture app (fake camera)", ["run_smoke_bounded.py"], ROOT / "gestures"),
            ("gesture evaluation", ["test_eval.py"], ROOT / "gestures"),
            ("bluetooth login (fake devices)", ["test_bluetooth_login.py"], ROOT / "bluetooth"),
            ("database, face ID, $1 actions", [str(INT / "test_features.py")], INT),
            ("integration (hub + worker + bluetooth + page)", [str(INT / "test_integration.py")], INT)]
    import shutil
    if shutil.which("node"):                          # Eye Gaze logic checks (no browser needed)
        jobs.append(("eye gaze logic", ["node", str(ROOT / "eyegaze" / "test_gaze_core.js")], ROOT))
        jobs.append(("profile sync page script (stub page)", ["node", str(INT / "test_profile_sync.js")], ROOT))
    bad = 0
    for name, cmd, cwd in jobs:
        print(f"\n=== {name} ===", flush=True)
        r = subprocess.run(cmd if cmd[0] == "node" else [sys.executable, *cmd], cwd=cwd)
        bad += r.returncode != 0
    print("\nALL TEST GROUPS PASSED" if not bad else f"\n{bad} TEST GROUP(S) FAILED")
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", nargs="?", choices=["signup", "test"], help="optional special mode")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--no-bluetooth", action="store_true")
    ap.add_argument("--fake-bt", metavar="USER")
    ap.add_argument("--paired-is-enough", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--yolo", action="store_true", help="enable YOLO object tracking")
    ap.add_argument("--pose", action="store_true", help="enable YOLO pose tracking")
    ap.add_argument("--no-actions-yolo", action="store_true", help="skip utensil and pose networks on slower machines")
    a = ap.parse_args()
    if not a.demo and not a.no_actions_yolo:
        a.yolo = a.pose = True

    if a.mode == "test":
        sys.exit(run_tests())
    if a.mode == "signup":
        sys.exit(subprocess.call([sys.executable, "login_gui.py"], cwd=ROOT / "bluetooth"))

    # Detect a second launch before it opens another camera worker.
    import socket
    sys.path.insert(0, str(INT))
    import config as C
    for port,kind in [(C.HTTP_PORT,socket.SOCK_STREAM),(C.WS_PORT,socket.SOCK_STREAM),
                      (C.UDP_CONTROL_PORT,socket.SOCK_DGRAM),(C.UDP_EVENTS_PORT,socket.SOCK_DGRAM),
                      (C.UDP_FRAMES_PORT,socket.SOCK_DGRAM)]:
        with socket.socket(socket.AF_INET,kind) as sock:
            if kind == socket.SOCK_STREAM and sys.platform != 'win32':
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            try:
                sock.bind((C.HOST,port))
            except OSError:
                sys.exit(f"Port {port} is busy. Close the other Recipe Coach session and retry.")
    procs = []
    try:
        cam = (
            [sys.executable, "camera_worker.py", "--camera", str(a.camera)]
            + (["--demo"] if a.demo else [])
            + (["--yolo"] if a.yolo else [])
            + (["--pose"] if a.pose else [])
        )
        procs.append(("camera", subprocess.Popen(cam, cwd=INT)))
        if not a.no_bluetooth:
            bt = [sys.executable, "bluetooth_service.py"]
            if a.fake_bt:
                bt += ["--fake", a.fake_bt]
            if a.paired_is_enough:
                bt += ["--paired-is-enough"]
            procs.append(("bluetooth", subprocess.Popen(bt, cwd=INT)))
        if not a.no_browser:
            import threading
            threading.Timer(2.0, lambda: webbrowser.open(f"http://{C.HOST}:{C.HTTP_PORT}")).start()
        sys.path.insert(0, str(INT))
        import os
        os.chdir(INT)
        import hub
        hub.main()                                   # blocks until Ctrl+C
    except KeyboardInterrupt:
        pass
    finally:
        for name, p in procs:
            p.terminate()
        time.sleep(0.3)
        print("stopped")


if __name__ == "__main__":
    main()
