"""Fake webcam + fake MediaPipe so the camera programs can be run and tested
without any hardware. Only for tests (used by test_app_smoke.py)."""
import sys, types, time as _time
from unittest.mock import MagicMock
import numpy as np
from simhand import norm

class FakeWorld:
    def __init__(self):
        self.t0 = 1000.0
        self.now = self.t0
        self.script = lambda t: None       # t (seconds since start) -> isotropic landmarks or None
        self.keys = {}                     # frame index -> key code
        self.end = 5.0
        self.frame_no = 0
        self.shown = []                    # window titles shown
        self.fps = 30

    def install(self):
        world = self
        _time.time = lambda: world.now
        cv2 = MagicMock()
        cv2.flip.side_effect = lambda f, *_: f
        cv2.cvtColor.side_effect = lambda f, *_: f
        def waitKey(_):
            world.frame_no += 1
            if world.now - world.t0 >= world.end:
                return ord("q")
            return world.keys.pop(world.frame_no, -1)
        cv2.waitKey.side_effect = waitKey
        cv2.getTextSize.return_value = ((300, 20), 5)
        cv2.imshow.side_effect = lambda title, f: world.shown.append(title)
        class Cap:
            def isOpened(self): return True
            def set(self, *a): pass
            def read(self):
                world.now += 1 / world.fps
                return True, np.zeros((540, 960, 3), np.uint8)
            def release(self): pass
        cv2.VideoCapture.side_effect = lambda *_: Cap()
        sys.modules["cv2"] = cv2

        class LM:
            def __init__(self, x, y): self.x, self.y = x, y
        class HandLM:
            def __init__(self, pts): self.landmark = [LM(*p) for p in pts]
        class Hands:
            def __init__(self, **k): pass
            def process(self, _):
                pts = world.script(world.now - world.t0)
                r = types.SimpleNamespace()
                r.multi_hand_landmarks = [HandLM(norm(pts))] if pts else None
                return r
            def close(self): pass
        mp = types.ModuleType("mediapipe")
        mp.solutions = types.SimpleNamespace(
            hands=types.SimpleNamespace(Hands=Hands, HAND_CONNECTIONS=None),
            drawing_utils=types.SimpleNamespace(draw_landmarks=lambda *a, **k: None))
        sys.modules["mediapipe"] = mp
        return cv2
