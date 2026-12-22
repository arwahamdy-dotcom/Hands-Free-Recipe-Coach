"""
yolo_tracker.py - YOLO11 as the source of the two $1 paths (Lab 8 used YOLO v7 and YOLO11 with ultralytics).

    YoloObjectTracker   yolo11n.pt        tracked kitchen objects (spoon, knife, fork, bowl, cup, bottle):
                                          the path of each object's box centre is one "object" stroke
    YoloPoseTracker     yolo11n-pose.pt   17 body keypoints; the wrist path is one "skeleton" stroke
                                          (YOLO pose has NO finger points - the pinch / point gestures stay on MediaPipe)

Optional: needs   pip install ultralytics   (it brings PyTorch; the first run downloads the weights from GitHub).
Everything else in the project works without it; when it is missing the worker prints one line and the object
channel stays off.  Coordinates returned are 0..1 of the frame (x, y of the centre), like MediaPipe's.
"""
from __future__ import annotations

from typing import NamedTuple
from pathlib import Path

OBJECT_CLASSES = ("spoon", "knife", "fork", "bowl", "cup", "bottle")
LEFT_WRIST, RIGHT_WRIST = 9, 10                         # COCO keypoint order used by YOLO pose


class YoloUnavailable(RuntimeError):
    pass


class Tracked(NamedTuple):
    track_id: int
    name: str
    conf: float
    cx: float
    cy: float
    box: tuple          # x1, y1, x2, y2 in 0..1


def _load(weights):
    try:
        from ultralytics import YOLO
    except ImportError as e:
        raise YoloUnavailable("ultralytics is not installed (pip install ultralytics)") from e
    try:
        return YOLO(str(Path(__file__).resolve().parents[1] / weights))
    except Exception as e:                              # noqa: BLE001 - download / file problems
        raise YoloUnavailable(f"could not load {weights}: {e}") from e


class YoloObjectTracker:
    def __init__(self, weights="yolo11n.pt", classes=OBJECT_CLASSES, conf=0.35, imgsz=416):
        self.model = _load(weights)
        names = self.model.names
        self.class_ids = [i for i, n in names.items() if n in classes]
        self.conf, self.imgsz = conf, imgsz

    def track(self, frame_bgr) -> list[Tracked]:
        r = self.model.track(frame_bgr, persist=True, classes=self.class_ids, conf=self.conf, imgsz=self.imgsz,
                             verbose=False, tracker="bytetrack.yaml")[0]
        boxes = r.boxes
        if boxes is None or boxes.id is None:           # nothing tracked yet
            return []
        out = []
        for tid, cls, cf, xyxyn in zip(boxes.id.tolist(), boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxyn.tolist()):
            x1, y1, x2, y2 = xyxyn
            out.append(Tracked(int(tid), self.model.names[int(cls)], float(cf), (x1 + x2) / 2, (y1 + y2) / 2, (x1, y1, x2, y2)))
        return out


class YoloPoseTracker:
    def __init__(self, weights="yolo11n-pose.pt", conf=0.5, imgsz=416):
        self.model = _load(weights)
        self.conf, self.imgsz = conf, imgsz
        self.side = RIGHT_WRIST

    def wrist(self, frame_bgr):
        """(x, y) of the tracked wrist of the most prominent person, or None. Sticks to one wrist so the path
        does not jump between hands; switches only when that wrist is lost but the other one is visible."""
        r = self.model.predict(frame_bgr, imgsz=self.imgsz, verbose=False, conf=0.3)[0]
        kp = r.keypoints
        if kp is None or kp.xyn is None or len(kp.xyn) == 0:
            return None
        i = 0                                           # first person = highest confidence
        xy, cf = kp.xyn[i].tolist(), (kp.conf[i].tolist() if kp.conf is not None else [1.0] * 17)
        other = LEFT_WRIST if self.side == RIGHT_WRIST else RIGHT_WRIST
        if cf[self.side] < self.conf and cf[other] >= self.conf:
            self.side = other
        if cf[self.side] < self.conf:
            return None
        return float(xy[self.side][0]), float(xy[self.side][1])
