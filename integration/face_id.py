"""
face_id.py - "Capture user ID using Face Identification".

Lab 6 only DETECTED faces (Haar cascade) and described them (DeepFace.analyze). Telling WHO it is needs
a face embedding (a list of 128 numbers that is similar for the same person) plus a matcher. This file
does that with the two small models that ship with OpenCV's model zoo:

    YuNet  (face detector)    face_detection_yunet_2023mar.onnx
    SFace  (face embedding)   face_recognition_sface_2021dec.onnx

No TensorFlow is needed (DeepFace pulls it in), only opencv-python (>= 4.8) which the project already uses.
Download the two files once:   python download_models.py   (they go to integration/models/)

Flow
    register:  the page sends {"face_enroll": "Name"} -> 8 good samples of ONE face -> stored in the database
    identify:  only on the login screens, every 0.5 s -> best cosine match among registered users
               -> the same user must win several frames in a row -> {"user": {...}} goes to the page,
               which opens that user's dashboard exactly where they left it (profile_sync.js)
    unknown face / no model / no camera -> the page keeps offering Guest and Bluetooth, nothing breaks.

Only embeddings are stored (numbers, no photos). This is a convenience login, NOT a security check:
a photo of a person can fool it. Say so in the report.

    python face_id.py check      load the models and print what they report (run this on your laptop first)
"""
from __future__ import annotations

import sys
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple

import numpy as np

from db import clean_name

MODEL_DIR = Path(__file__).resolve().parent / "models"
DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_FILE = "face_recognition_sface_2021dec.onnx"
MODEL_NAME = "sface-2021dec"

# OpenCV documents 0.363 as the cosine threshold for "same person" with SFace. Treat it as a starting point:
# measure on your own 5 users and adjust (the report should show the numbers).
COSINE_THRESHOLD = 0.363
MARGIN = 0.05             # the best user must beat the runner-up by this much (two look-alikes -> no login)
DETECT_SCORE = 0.85       # YuNet confidence for a usable face
MIN_FACE_PX = 70          # faces narrower than this (pixels in the frame) are ignored

IDENTIFY_EVERY = 0.5      # seconds between identification attempts
VOTE_WINDOW, VOTE_NEEDED = 8, 5
FIRST_ARM_DELAY, REARM_DELAY = 0.0, 5.0     # after "Switch profile" give the person time to choose
ENROLL_TARGET, ENROLL_GAP, ENROLL_TIMEOUT = 8, 0.5, 60.0


class FaceModelsMissing(RuntimeError):
    pass


class Face(NamedTuple):
    box: tuple          # x, y, w, h in pixels
    score: float
    embedding: np.ndarray


def unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


# ---------------------------------------------------------------------------------------------------
# The real embedder (OpenCV YuNet + SFace). Needs the two .onnx files.
# ---------------------------------------------------------------------------------------------------
class SFaceEmbedder:
    def __init__(self, model_dir: Path = MODEL_DIR):
        import cv2
        det, rec = Path(model_dir) / DETECTOR_FILE, Path(model_dir) / RECOGNIZER_FILE
        missing = [p.name for p in (det, rec) if not p.is_file() or p.stat().st_size < 10_000]
        if missing:
            raise FaceModelsMissing(f"missing {', '.join(missing)} in {model_dir} - run: python download_models.py")
        if not (hasattr(cv2, "FaceDetectorYN") and hasattr(cv2, "FaceRecognizerSF")):
            raise FaceModelsMissing("this OpenCV is too old for YuNet/SFace - pip install -U opencv-python")
        self.cv2 = cv2
        self.detector = cv2.FaceDetectorYN.create(str(det), "", (320, 320), DETECT_SCORE, 0.3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(rec), "")

    def faces(self, frame_bgr) -> list[Face]:
        h, w = frame_bgr.shape[:2]
        self.detector.setInputSize((w, h))
        _, found = self.detector.detect(frame_bgr)
        out = []
        for row in (found if found is not None else []):
            x, y, fw, fh = (float(v) for v in row[:4])
            if fw < MIN_FACE_PX:
                continue
            aligned = self.recognizer.alignCrop(frame_bgr, row)
            emb = unit(self.recognizer.feature(aligned))
            out.append(Face((int(x), int(y), int(fw), int(fh)), float(row[-1]), emb))
        out.sort(key=lambda f: f.box[2] * f.box[3], reverse=True)       # biggest (closest) face first
        return out


# ---------------------------------------------------------------------------------------------------
# Matching, voting, enrolling - plain numpy, fully testable without a camera
# ---------------------------------------------------------------------------------------------------
class FaceMatcher:
    """templates: {name: array (n x d) of unit vectors}."""

    def __init__(self, templates: dict, threshold=COSINE_THRESHOLD, margin=MARGIN, top_k=3):
        self.threshold, self.margin, self.top_k = threshold, margin, top_k
        self.templates = {k: np.asarray(v, dtype=np.float32) for k, v in templates.items() if len(v)}

    def scores(self, emb) -> dict:
        """Per user: mean of the best `top_k` cosine similarities (one odd sample cannot decide alone)."""
        e = unit(emb)
        out = {}
        for name, t in self.templates.items():
            sims = np.sort(t @ e)[::-1][: self.top_k]
            out[name] = float(sims.mean())
        return out

    def match(self, emb):
        """(name or None, best score, runner-up score). None = nobody registered matches well enough."""
        s = self.scores(emb)
        if not s:
            return None, 0.0, 0.0
        ranked = sorted(s.items(), key=lambda kv: kv[1], reverse=True)
        best_name, best = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else -1.0
        if best >= self.threshold and (len(ranked) == 1 or best - second >= self.margin):
            return best_name, best, second
        return None, best, second


class IdentityVoter:
    """A login needs the same answer in several recent frames, so one lucky frame cannot log anyone in."""

    def __init__(self, window=VOTE_WINDOW, needed=VOTE_NEEDED):
        self.needed, self.votes = needed, deque(maxlen=window)

    def reset(self):
        self.votes.clear()

    def push(self, name):
        """name = matched user, or None for a face nobody matches. Returns ('match', name) | ('unknown', None) | None."""
        self.votes.append(name)
        for candidate in set(self.votes):
            if list(self.votes).count(candidate) >= self.needed:
                return ("unknown", None) if candidate is None else ("match", candidate)
        return None


class Enroller:
    def __init__(self, name, now, target=ENROLL_TARGET, gap=ENROLL_GAP, timeout=ENROLL_TIMEOUT):
        self.name, self.target, self.gap, self.deadline = name, target, gap, now + timeout
        self.samples: list[np.ndarray] = []
        self.last = -1e9

    @property
    def done(self):
        return len(self.samples) >= self.target

    def timed_out(self, now):
        return now > self.deadline

    def add(self, emb, now) -> bool:
        if now - self.last < self.gap:
            return False
        if self.samples:                       # a sample must look like the earlier ones (same person, not a passer-by)
            mean = unit(np.mean(self.samples, axis=0))
            if float(unit(emb) @ mean) < 0.5:
                return False
        self.samples.append(unit(emb))
        self.last = now
        return True


# ---------------------------------------------------------------------------------------------------
# The service the camera worker calls once per frame. It never opens a camera or a socket itself.
# ---------------------------------------------------------------------------------------------------
class FaceService:
    def __init__(self, embedder, db, model_name=MODEL_NAME, threshold=COSINE_THRESHOLD, margin=MARGIN):
        self.embedder, self.db, self.model_name = embedder, db, model_name
        self.threshold, self.margin = threshold, margin
        self.matcher = FaceMatcher({}, threshold, margin)
        self.voter = IdentityVoter()
        self.enroller: Enroller | None = None
        self.armed = False
        self.arm_time = 0.0
        self.first_arm = True
        self.last_run = -1e9
        self.last_state = None
        self.last_state_time = 0.0
        self.boxes: list = []
        self.reload()

    def reload(self):
        self.matcher = FaceMatcher(self.db.face_templates(self.model_name), self.threshold, self.margin)

    @property
    def registered(self):
        return sorted(self.matcher.templates)

    # ---- control from the page ----
    def start_enroll(self, name, now) -> list[dict]:
        name = clean_name(name)
        if name is None:
            return [{"face": {"state": "error", "message": "Use 1 to 30 letters or digits for the name (not 'Guest')."}}]
        self.enroller = Enroller(name, now)
        self.voter.reset()
        return [self._state("enrolling", now, force=True, name=name, count=0, target=self.enroller.target)]

    def cancel_enroll(self, now) -> list[dict]:
        if self.enroller is None:
            return []
        self.enroller = None
        return [self._state("searching", now, force=True)]

    # ---- per frame ----
    def step(self, frame, now, want_identify: bool) -> list[dict]:
        """Messages to send to the page (possibly none). Call every frame; it throttles itself."""
        return [m for m in self._step(frame, now, want_identify) if m]

    def _step(self, frame, now, want_identify: bool) -> list[dict]:
        msgs: list[dict] = []
        if want_identify and not self.armed:                      # the login screen just opened
            self.armed, self.arm_time = True, now + (FIRST_ARM_DELAY if self.first_arm else REARM_DELAY)
            self.first_arm = False
            self.voter.reset()
        if not want_identify:
            self.armed = False
            if self.enroller is None:
                self.boxes = []
                return msgs

        if self.enroller is not None:
            return self._enroll_step(frame, now)
        if not self.armed or now < self.arm_time or now - self.last_run < IDENTIFY_EVERY:
            return msgs
        self.last_run = now

        if not self.matcher.templates:
            return [self._state("nobody_registered", now)]
        faces = self.embedder.faces(frame)
        self.boxes = [f.box for f in faces[:1]]
        if not faces:
            self.voter.reset()
            return [self._state("no_face", now)]
        name, score, second = self.matcher.match(faces[0].embedding)
        verdict = self.voter.push(name)
        if verdict is None:
            return [self._state("searching", now)]
        kind, who = verdict
        if kind == "unknown":
            return [self._state("unknown", now, score=round(score, 3))]
        self.armed = False                                        # logged in: stay quiet until the login screen returns
        self.voter.reset()
        real = self.db.user_name(who) or who
        return [self._state("matched", now, force=True, name=real, score=round(score, 3)),
                {"user": {"user_id": real.lower(), "name": real, "registered": True, "source": "face",
                          "address": "face:" + real.lower(), "score": round(score, 3)}}]

    def _enroll_step(self, frame, now) -> list[dict]:
        en = self.enroller
        if en.timed_out(now):
            self.enroller = None
            return [self._state("error", now, force=True, message="Registration timed out. Try again.")]
        if now - self.last_run < 0.15:
            return []
        self.last_run = now
        faces = self.embedder.faces(frame)
        self.boxes = [f.box for f in faces[:1]]
        if len(faces) != 1:
            hint = "No face in view." if not faces else "Only one person in front of the camera, please."
            return [self._state("enrolling", now, name=en.name, count=len(en.samples), target=en.target, hint=hint)]
        if en.add(faces[0].embedding, now):
            if not en.done:
                return [self._state("enrolling", now, force=True, name=en.name, count=len(en.samples), target=en.target)]
            self.db.replace_face_templates(en.name, np.vstack(en.samples), self.model_name)
            self.reload()
            self.enroller, self.armed = None, False
            self.voter.reset()
            real = self.db.user_name(en.name) or en.name
            return [self._state("enrolled", now, force=True, name=real),
                    {"profiles_changed": True},
                    {"user": {"user_id": real.lower(), "name": real, "registered": True, "source": "face",
                              "address": "face:" + real.lower(), "score": 1.0}}]
        return []

    def _state(self, state, now, force=False, **extra) -> dict:
        """Status line for the page; repeated states are only re-sent once a second."""
        key = (state, tuple(sorted(extra.items())))
        if not force and key == self.last_state and now - self.last_state_time < 1.0:
            return {}
        self.last_state, self.last_state_time = key, now
        return {"face": {"state": state, **extra}}


def make_service(db, model_dir: Path = MODEL_DIR):
    """FaceService with the real models, or (None, reason) when they are not installed."""
    try:
        return FaceService(SFaceEmbedder(model_dir), db), None
    except FaceModelsMissing as e:
        return None, str(e)
    except Exception as e:                                       # noqa: BLE001 - never stop the camera worker
        return None, f"face models could not be loaded: {e}"


def _check():
    import cv2
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print("OpenCV", cv2.__version__, "| YuNet:", hasattr(cv2, "FaceDetectorYN"), "| SFace:", hasattr(cv2, "FaceRecognizerSF"))
    try:
        emb = SFaceEmbedder()
    except FaceModelsMissing as e:
        print("NOT READY:", e)
        return 1
    print("models loaded")
    cap = cv2.VideoCapture(0)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        print("camera not available - the models load fine, so only the camera is missing")
        return 0
    t = time.time()
    faces = emb.faces(frame)
    print(f"{len(faces)} face(s) in one camera frame, {1000 * (time.time() - t):.0f} ms; embedding size",
          faces[0].embedding.shape if faces else "-")
    return 0


if __name__ == "__main__":
    sys.exit(_check() if sys.argv[1:] == ["check"] else print(__doc__))
