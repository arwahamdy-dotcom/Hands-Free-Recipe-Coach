"""
test_receiver.py - a tiny listener so your socket teammates (or you) can see
the messages coming from the gesture program.

    terminal 1:  python test_receiver.py
    terminal 2:  python gesture_app.py --send 127.0.0.1:5005
"""
import json
import socket
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5005
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("127.0.0.1", PORT))
print(f"listening on UDP 127.0.0.1:{PORT} (Ctrl+C to stop)")
while True:
    data, _ = sock.recvfrom(4096)
    print("received:", json.loads(data.decode("utf-8")))
