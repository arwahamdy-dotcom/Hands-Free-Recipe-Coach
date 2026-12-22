"""
vision_extras.py - the two new camera features, kept out of camera_worker.py so they can be tested without a camera.

    1. Face identification   (face_id.FaceService)     login screens only -> {"user": ...} messages for the page
    2. $1 action recognition (action_recognizer)       cooking screen only -> {"action": ...} messages for the page
         "skeleton"  path of the hand's wrist (MediaPipe landmark 0) or of the YOLO11-pose wrist
         "object"    path of the centre of a tracked kitchen object (YOLO11 + ByteTrack)

Every classified stroke (accepted or rejected) is written to the database (table action_events) as evidence.
Nothing here can stop the worker: a missing model or a failing tracker only switches that one channel off.
"""
from __future__ import annotations

import time

from action_recognizer import ActionRecognizer, build_dollar
from face_id import make_service

LOGIN_VIEWS = ("login", "profile")
ACTION_VIEWS = ("cook",)
SKELETON_QUIET_AFTER_GESTURE = 1.5     # seconds: a swipe or circle that the gesture engine fired is not also an "action"
MIN_SCORE, MIN_MARGIN, COOLDOWN = 0.85, 0.05, 1.2


class ExtraVision:
    def __init__(self, db, face=True, yolo=False, pose=False, log=print):
        self.db, self.log = db, log
        self.user: str | None = None
        self.view = ""
        try:
            extra = db.action_templates()                      # recorded templates (optional), shared by everyone
        except Exception:                                      # noqa: BLE001
            extra = []
        self.actions = ActionRecognizer(build_dollar(extra), min_score=MIN_SCORE, min_margin=MIN_MARGIN, cooldown=COOLDOWN)
        self.face, self.face_error = (make_service(db) if face else (None, "face ID is switched off (--no-face)"))
        self._unavail_sent = -1e9
        self.object_tracker = self.pose_tracker = None
        self._n = 0
        self._quiet_until = 0.0
        for flag, attr, cls_name in ((yolo, "object_tracker", "YoloObjectTracker"), (pose, "pose_tracker", "YoloPoseTracker")):
            if not flag:
                continue
            try:
                import yolo_tracker
                setattr(self, attr, getattr(yolo_tracker, cls_name)())
            except Exception as e:                             # noqa: BLE001 - YoloUnavailable, torch problems ...
                self.log(f"[actions] {cls_name} off: {e}")

    # ------------------------------------------------------------------ messages from the page
    def control(self, msg: dict, now: float) -> list[dict]:
        out: list[dict] = []
        if "who" in msg:
            self.user = msg["who"] if isinstance(msg["who"], str) and msg["who"] != "Guest" else None
        if "view" in msg:
            self.view = str(msg["view"])
        if self.face is None:
            if "face_enroll" in msg:
                out.append({"face": {"state": "unavailable", "message": self.face_error}})
            return out
        if "face_enroll" in msg:
            out += self.face.start_enroll(msg["face_enroll"], now)
        if msg.get("face_cancel"):
            out += self.face.cancel_enroll(now)
        if msg.get("face_reload"):
            self.face.reload()
        return out

    # ------------------------------------------------------------------ face
    def step_face(self, frame, now) -> list[dict]:
        want = self.view in LOGIN_VIEWS
        if self.face is None:
            if want and now - self._unavail_sent > 5.0:
                self._unavail_sent = now
                return [{"face": {"state": "unavailable", "message": self.face_error}}]
            return []
        try:
            return self.face.step(frame, now, want)
        except Exception as e:                                 # noqa: BLE001 - never stop the camera loop
            self.log(f"[face] error: {e}")
            return []

    @property
    def face_boxes(self):
        return self.face.boxes if self.face is not None else []

    # ------------------------------------------------------------------ $1 actions
    def note_gesture_fired(self, now):
        """The gesture engine fired something: forget the hand stroke in progress and stay quiet for a moment."""
        self._quiet_until = now + SKELETON_QUIET_AFTER_GESTURE
        for k in [k for k in self.actions._segs if k[0] == "skeleton"]:
            self.actions._segs[k].reset()

    def step_actions(self, frame, now, aspect, wrist, hand_ok) -> list[dict]:
        """wrist = (x, y) 0..1 of the MediaPipe wrist or None; hand_ok = False while the hand points / pinches."""
        if self.view not in ACTION_VIEWS:
            if self.actions._segs:
                self.actions._segs.clear()
                self.actions._seen.clear()
            return []
        self._n += 1
        results = []
        usable = wrist is not None and hand_ok and now >= self._quiet_until
        r = self.actions.feed("skeleton", "hand", now, wrist[0] * aspect if usable else None, wrist[1] if usable else None)
        if r:
            results.append(r)
        if self.pose_tracker is not None and self._n % 3 == 0:
            try:
                w = self.pose_tracker.wrist(frame)
            except Exception as e:                             # noqa: BLE001
                self.log(f"[actions] pose off: {e}")
                self.pose_tracker = None
                w = None
            r = self.actions.feed("skeleton", "pose", now, w[0] * aspect if w else None, w[1] if w else None)
            if r:
                results.append(r)
        if self.object_tracker is not None and self._n % 3 == 0:
            try:
                tracked = self.object_tracker.track(frame)
            except Exception as e:                             # noqa: BLE001
                self.log(f"[actions] object tracker off: {e}")
                self.object_tracker = None
                tracked = []
            seen = set()
            for t in tracked:
                seen.add(t.track_id)
                r = self.actions.feed("object", t.track_id, now, t.cx * aspect, t.cy)
                if r:
                    results.append(r)
            results += self.actions.feed_missing("object", seen, now)
            self.actions.prune(now)
        return self._publish(results)

    def _publish(self, results) -> list[dict]:
        msgs = []
        for r in results:
            try:
                self.db.log_action(self.user, r.source, r.shape, r.action, r.score, r.accepted)
            except Exception as e:                             # noqa: BLE001
                self.log(f"[actions] could not log: {e}")
            if r.accepted:
                msgs.append({"action": {"name": r.action, "source": r.source, "shape": r.shape, "score": r.score}})
        return msgs
