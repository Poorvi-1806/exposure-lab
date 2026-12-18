"""ID-card detector: MobileNetV3-Small fine-tuned with `python -m ml.train_idcard`, served from ONNX.

Optional. Until it is trained, `available()` is False and Photo check relies on the OCR number
rules alone. The metrics file records the measured test results for the model in use."""
from __future__ import annotations

import json
import threading

import cv2
import numpy as np

from . import config

ONNX = config.BASE_DIR / "ml" / "artifacts" / "idcard_mobilenetv3.onnx"
METRICS = config.BASE_DIR / "ml" / "artifacts" / "idcard_metrics.json"
_sess = None
_lock = threading.Lock()
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_STD = np.array([0.229, 0.224, 0.225], np.float32)


def available() -> bool:
    return ONNX.exists()


def preprocess(img_bgr: np.ndarray) -> np.ndarray:
    """Same steps as training: RGB, resize shorter side to 256, centre-crop 224, ImageNet normalise."""
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    s = 256 / min(h, w)
    rgb = cv2.resize(rgb, (max(224, round(w * s)), max(224, round(h * s))), interpolation=cv2.INTER_AREA)
    h, w = rgb.shape[:2]
    y, x = (h - 224) // 2, (w - 224) // 2
    x_ = (rgb[y:y + 224, x:x + 224].astype(np.float32) / 255 - _MEAN) / _STD
    return x_.transpose(2, 0, 1)[None]


def predict(img_bgr: np.ndarray) -> dict | None:
    global _sess
    if not available():
        return None
    import onnxruntime as ort
    with _lock:
        if _sess is None:
            _sess = ort.InferenceSession(str(ONNX), providers=["CPUExecutionProvider"])
        logits = _sess.run(None, {_sess.get_inputs()[0].name: preprocess(img_bgr)})[0][0]
    e = np.exp(logits - logits.max())
    p = e / e.sum()
    return {"probability": float(p[1])}        # class 1 = id_card


def metrics() -> dict | None:
    return json.loads(METRICS.read_text()) if METRICS.exists() else None
