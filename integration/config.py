"""Ports and paths shared by every part of the integrated Hands-Free Recipe Coach.

Parts (each can run in its own process and talks ONLY through sockets):

  camera_worker.py  --UDP 15205 (JSON events, pointer, detections)-->  hub.py
                    --UDP 15206 (JPEG video frames)---------------->  hub.py
                    <--UDP 15207 (screen context: allowed gestures)--  hub.py
  bluetooth_service.py --UDP 15205 ({"user": ...})------------------>  hub.py
  hub.py  --HTTP 18003 (interface + MJPEG /video)--> browser
          <-->WebSocket 18768 (the interface's own protocol)--> browser
"""
from pathlib import Path
from struct import Struct

ROOT = Path(__file__).resolve().parent.parent
GESTURES_DIR = ROOT / "gestures"
BLUETOOTH_DIR = ROOT / "bluetooth"
WEB_DIR = ROOT / "web"
INTEGRATION_DIR = ROOT / "integration"

HOST = "127.0.0.1"
HTTP_PORT = 18003          # the website
WS_PORT = 18768            # fixed: index.html connects to ws://127.0.0.1:18768
UDP_EVENTS_PORT = 15205    # worker / bluetooth -> hub (JSON)
UDP_FRAMES_PORT = 15206    # worker -> hub (JPEG)
UDP_CONTROL_PORT = 15207   # hub -> worker (JSON)

VIDEO_WIDTH = 640         # preview width sent to the browser
JPEG_QUALITY = 70
VIDEO_FPS = 20
CAMERA_TIMEOUT = 2.0      # seconds without a frame -> "camera off"

# Keep each JPEG packet within macOS’s default UDP datagram limit.
FRAME_CHUNK_BYTES = 8000
FRAME_HEADER = Struct("!4sQHH")  # magic, frame ID, chunk index, total chunks
FRAME_MAGIC = b"HFR1"
MAX_FRAME_CHUNKS = 16
