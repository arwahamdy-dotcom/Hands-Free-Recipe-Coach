"""
download_models.py - fetch the two small face models (about 40 MB in total) into integration/models/.

    python download_models.py

YuNet (face detector) and SFace (face embedding) from the OpenCV model zoo. Needs internet once; afterwards
face login works offline. Optional YOLO weights are downloaded by ultralytics itself the first time --yolo is used.
"""
import sys
import urllib.request
from pathlib import Path

BASE = "https://github.com/opencv/opencv_zoo/raw/main/models/"
FILES = {
    "face_detection_yunet_2023mar.onnx": BASE + "face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": BASE + "face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
DEST = Path(__file__).resolve().parent / "models"


def main():
    DEST.mkdir(exist_ok=True)
    bad = 0
    for name, url in FILES.items():
        target = DEST / name
        if target.is_file() and target.stat().st_size > 10_000:
            print("already there:", name)
            continue
        print("downloading", name, "...", flush=True)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data = r.read()
            if len(data) < 10_000:
                raise OSError("file too small (probably an error page)")
            target.write_bytes(data)
            print(f"  ok, {len(data) / 1e6:.1f} MB")
        except Exception as e:                                  # noqa: BLE001
            bad += 1
            print("  FAILED:", e, "\n  download it by hand from", url, "and put it in", DEST)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
