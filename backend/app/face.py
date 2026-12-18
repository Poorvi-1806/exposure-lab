"""Face Lock: deep-learning face verification with a head-turn liveness challenge.

Pipeline (all on the server, so the browser can't fake a match):
  1. decode the camera frame (JPEG from the laptop webcam)
  2. YuNet CNN: face box + 5 landmarks (eyes, nose tip, mouth corners)
  3. quality gate: exactly one face, enough light, not blurred
  4. alignment: SFace's alignCrop warps the face to 112x112 using the 5 landmarks
  5. SFace CNN (MobileFaceNet): 128 numbers per face, L2-normalised
  6. cosine similarity against the stored code, pass mark config.FACE_THRESHOLD

Liveness: the browser sends 3 frames taken when the user looks straight, then turns left and
right (random order). The nose must move clearly to opposite sides of the eyes between the two
turn frames, and all frames must be the same person. This stops a printed photo or a still
image on a screen. It does NOT stop a replayed video or a mask (documented limit).
"""
from __future__ import annotations

import base64
import ctypes
import gc
import threading
from contextlib import contextmanager

import cv2
import numpy as np

from . import config

YUNET = config.FACE_MODEL_DIR / "face_detection_yunet_2023mar.onnx"
SFACE = config.FACE_MODEL_DIR / "face_recognition_sface_2021dec.onnx"

CENTER_MAX_YAW = 0.12      # |nose offset| / eye distance when looking straight
TURN_MIN_YAW = 0.16        # ... when turned
MIN_BRIGHTNESS = 55        # mean grey level of the face (0-255)
MIN_SHARPNESS = 25.0       # variance of the Laplacian on the 112x112 aligned face
SAME_PERSON_MIN = 0.25     # frames of one attempt must match each other at least this much

_lock = threading.Lock()
_det = None
_rec = None


class FaceError(ValueError):
    """User-fixable problem with a frame. `code` is machine-readable, str() is plain English."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def available() -> bool:
    """Face Lock (needs both models and the setting on)."""
    return config.FACE_LOCK_ENABLED and YUNET.exists() and SFACE.exists()


def detector_available() -> bool:
    """Face detection only (used by Photo check, ~0.2 MB)."""
    return YUNET.exists()


def _detector():
    global _det
    if _det is None:                   # YuNet is tiny (0.2 MB): kept loaded
        _det = cv2.FaceDetectorYN.create(str(YUNET), "", (320, 320), 0.8, 0.3, 5000)
    return _det


def _free_memory() -> None:
    gc.collect()
    try:                               # hand freed memory back to the OS (Linux/glibc)
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


@contextmanager
def recognizer():
    """SFace (~100 MB in memory) is loaded only while a Face Lock check runs, then released,
    so the server stays inside Render's 512 MB free plan. Costs about half a second per check."""
    global _rec
    with _lock:
        _rec = cv2.FaceRecognizerSF.create(str(SFACE), "")
    try:
        yield
    finally:
        with _lock:
            _rec = None
        _free_memory()


def decode_image(data: str | bytes) -> np.ndarray:
    """Accepts raw bytes, base64, or a data: URL. Returns a BGR image."""
    if isinstance(data, str):
        if data.startswith("data:"):
            data = data.split(",", 1)[-1]
        try:
            data = base64.b64decode(data, validate=False)
        except Exception:
            raise FaceError("bad_image", "That picture couldn't be read.")
    if len(data) > config.MAX_IMAGE_BYTES:
        raise FaceError("too_big", "That picture is too large (max 4 MB).")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FaceError("bad_image", "That picture couldn't be read.")
    h, w = img.shape[:2]
    scale = 960 / max(h, w)
    if scale < 1:                      # keep detection fast on big photos
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def detect(img: np.ndarray) -> np.ndarray:
    """N x 15 array: x, y, w, h, 5 landmark (x, y) pairs, score. Largest face first."""
    det = _detector()
    with _lock:                        # OpenCV detectors are not thread-safe
        det.setInputSize((img.shape[1], img.shape[0]))
        _, faces = det.detect(img)
    if faces is None:
        return np.zeros((0, 15), np.float32)
    return faces[np.argsort(-(faces[:, 2] * faces[:, 3]))]


def yaw(face: np.ndarray) -> float:
    """Signed horizontal nose offset relative to the eyes (0 = looking straight)."""
    ex1, ex2, nx = face[4], face[6], face[8]
    dist = abs(ex2 - ex1)
    return 0.0 if dist < 1 else float((nx - (ex1 + ex2) / 2) / dist)


def embed(img: np.ndarray, face: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Call inside `with recognizer():`."""
    with _lock:
        if _rec is None:
            raise RuntimeError("embed() needs `with face.recognizer():`")
        aligned = _rec.alignCrop(img, face)
        feat = _rec.feature(aligned).flatten().astype(np.float32)
    return feat / (np.linalg.norm(feat) + 1e-9), aligned


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) + 1e-9))


def one_face(img: np.ndarray) -> np.ndarray:
    faces = detect(img)
    if len(faces) == 0:
        raise FaceError("no_face", "No face found. Look at the camera with your whole face in the oval.")
    if len(faces) > 1 and faces[1][2] * faces[1][3] > 0.35 * faces[0][2] * faces[0][3]:
        raise FaceError("many_faces", "More than one face is in view. Make sure only you are in the picture.")
    return faces[0]


def quality(img: np.ndarray, face: np.ndarray, aligned: np.ndarray) -> None:
    x, y, w, h = (max(int(v), 0) for v in face[:4])
    crop = cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
    if crop.size == 0 or crop.mean() < MIN_BRIGHTNESS:
        raise FaceError("too_dark", "Too dark to check safely. Face a window or turn on a light.")
    sharp = cv2.Laplacian(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    if sharp < MIN_SHARPNESS:
        raise FaceError("blurry", "The picture is blurred. Hold still for a moment.")


def check_attempt(frames: list[str], seq: list[str]) -> np.ndarray:
    """Runs the full pipeline on one attempt. Returns the frontal embedding or raises FaceError."""
    if not available():
        raise FaceError("unavailable", "Face Lock isn't installed on this server.")
    if len(frames) != len(seq):
        raise FaceError("bad_request", "Please try again from the start.")
    shots = {}
    with recognizer():
        for pose, data in zip(seq, frames):
            img = decode_image(data)
            f = one_face(img)
            emb, aligned = embed(img, f)
            quality(img, f, aligned)
            shots[pose] = (emb, yaw(f))
    c_emb, c_yaw = shots["center"]
    l_yaw, r_yaw = shots["left"][1], shots["right"][1]
    if abs(c_yaw) > CENTER_MAX_YAW:
        raise FaceError("not_straight", "For the first picture, look straight at the camera.")
    if min(abs(l_yaw), abs(r_yaw)) < TURN_MIN_YAW or l_yaw * r_yaw >= 0:
        raise FaceError("no_turn", "We couldn't see your head turn. Turn a little further each way when asked.")
    for pose in ("left", "right"):
        if cosine(c_emb, shots[pose][0]) < SAME_PERSON_MIN:
            raise FaceError("switch", "The pictures don't look like the same person. Please try again.")
    return c_emb


def pack(emb: np.ndarray) -> bytes:
    return emb.astype(np.float32).tobytes()


def unpack(raw: bytes) -> np.ndarray:
    return np.frombuffer(raw, np.float32)
