"""Re-download the two pretrained face models from OpenCV Zoo and check their SHA-256 hashes.
They are already in ml/artifacts/face/; use this only if they are missing or damaged.

    cd backend
    python -m ml.download_face_models
"""
import hashlib
import urllib.request
from pathlib import Path

DEST = Path(__file__).resolve().parent / "artifacts" / "face"
BASE = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
MODELS = {
    "face_detection_yunet_2023mar.onnx": (
        "face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    "face_recognition_sface_2021dec.onnx": (
        "face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"),
}


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    for name, (path, digest) in MODELS.items():
        f = DEST / name
        if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == digest:
            print(f"{name}: OK")
            continue
        print(f"{name}: downloading ...")
        urllib.request.urlretrieve(BASE + path, f)
        got = hashlib.sha256(f.read_bytes()).hexdigest()
        if got != digest:
            f.unlink()
            raise SystemExit(f"{name}: checksum mismatch ({got}).")
        print(f"{name}: OK")


if __name__ == "__main__":
    main()
