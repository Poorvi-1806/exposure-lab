"""Photo privacy check and screenshot text reading.

For a photo the user wants to post, finds:
  * hidden metadata: GPS position, phone make/model, date taken (EXIF)
  * faces (YuNet CNN): the largest is treated as the user, others as bystanders
  * readable ID numbers (Tesseract OCR): Aadhaar-style numbers that pass the Verhoeff
    checksum, PAN numbers, Indian mobile numbers
  * an ID card in the picture (MobileNetV3 classifier, only if it has been trained)
and builds a clean copy: metadata removed, bystander faces and found numbers blurred.
The photo is processed in memory and never stored.
"""
from __future__ import annotations

import base64
import io
import os
import re
import shutil

import cv2
import numpy as np
from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from . import config, face, idcard

try:
    import pytesseract
    if os.getenv("TESSERACT_CMD"):           # Windows: path to tesseract.exe if it isn't on PATH
        pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")
except ImportError:          # OCR is optional on a laptop without Tesseract
    pytesseract = None

# ------------------------------------------------------------------ number rules
_VD = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
       [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
       [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
       [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_VP = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
       [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
       [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(number: str) -> bool:
    """Aadhaar numbers end in a Verhoeff check digit; a random 12-digit number passes 1 time in 10."""
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VD[c][_VP[i % 8][int(ch)]]
    return c == 0


AADHAAR = re.compile(r"(?<!\d)([2-9]\d{3})\s?(\d{4})\s?(\d{4})(?!\d)")
PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
MOBILE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?([6-9]\d{4})[\s\-]?(\d{5})(?!\d)")


def find_numbers(text: str) -> list[dict]:
    out = []
    for m in AADHAAR.finditer(text):
        n = "".join(m.groups())
        if verhoeff_ok(n):
            out.append({"kind": "aadhaar", "masked": f"XXXX XXXX {n[-4:]}", "parts": list(m.groups())})
    for m in PAN.finditer(text):
        out.append({"kind": "pan", "masked": f"XXXXX{m.group()[5:9]}X", "parts": [m.group()]})
    aad_digits = {"".join(x["parts"]) for x in out if x["kind"] == "aadhaar"}
    for m in MOBILE.finditer(text):
        n = "".join(m.groups())
        if not any(n in a for a in aad_digits):
            out.append({"kind": "phone", "masked": f"XXXXXX{n[-4:]}", "parts": list(m.groups())})
    return out


# ------------------------------------------------------------------ OCR
def ocr_available() -> bool:
    return pytesseract is not None and shutil.which(pytesseract.pytesseract.tesseract_cmd or "tesseract") is not None


def read_text(img_bgr: np.ndarray) -> tuple[str, list[dict]]:
    """Returns (text, words with boxes). Upscales small screenshots for better reading."""
    if not ocr_available():
        return "", []
    h, w = img_bgr.shape[:2]
    scale = 2.0 if max(h, w) < 800 else 1.0     # only tiny pictures need upscaling; big ones just cost time
    big = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1 else img_bgr
    gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
    try:
        d = pytesseract.image_to_data(gray, lang="eng", output_type=pytesseract.Output.DICT, timeout=40)
    except RuntimeError:          # tesseract timeout
        return "", []
    words, lines = [], {}
    for i, t in enumerate(d["text"]):
        t = t.strip()
        if not t or float(d["conf"][i]) < 30:
            continue
        box = [int(d[k][i] / scale) for k in ("left", "top", "width", "height")]
        words.append({"text": t, "box": box})
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        lines.setdefault(key, []).append(t)
    return "\n".join(" ".join(v) for v in lines.values()), words


# ------------------------------------------------------------------ EXIF
def _deg(v) -> float:
    d, m, s = (float(x) for x in v)
    return d + m / 60 + s / 3600


def metadata(pil: Image.Image) -> dict:
    exif = pil.getexif()
    out = {}
    make, model = exif.get(0x010F), exif.get(0x0110)
    if make or model:
        out["device"] = " ".join(str(x).strip("\x00 ") for x in (make, model) if x)
    taken = exif.get_ifd(ExifTags.IFD.Exif).get(0x9003) or exif.get(0x0132)
    if taken:
        out["taken"] = str(taken)
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    try:
        if gps.get(2) and gps.get(4):
            lat, lon = _deg(gps[2]), _deg(gps[4])
            if gps.get(1) == "S":
                lat = -lat
            if gps.get(3) == "W":
                lon = -lon
            out["gps"] = {"lat": round(lat, 5), "lon": round(lon, 5)}
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return out


# ------------------------------------------------------------------ main entry points
def _open(data: bytes) -> Image.Image:
    if len(data) > config.MAX_IMAGE_BYTES:
        raise face.FaceError("too_big", "That picture is too large (max 4 MB).")
    try:
        pil = Image.open(io.BytesIO(data))
        pil.load()
    except (UnidentifiedImageError, OSError):
        raise face.FaceError("bad_image", "That file isn't a picture we can read (use JPG, PNG or WEBP).")
    if pil.format not in ("JPEG", "PNG", "WEBP", "MPO"):
        raise face.FaceError("bad_image", "Use a JPG, PNG or WEBP picture.")
    return pil


def _blur(img: np.ndarray, box, pad: float = 0.25) -> None:
    x, y, w, h = box
    px, py = int(w * pad), int(h * pad)
    x0, y0 = max(x - px, 0), max(y - py, 0)
    x1, y1 = min(x + w + px, img.shape[1]), min(y + h + py, img.shape[0])
    if x1 > x0 and y1 > y0:
        roi = img[y0:y1, x0:x1]
        rh, rw = roi.shape[:2]
        # pixelate first (destroys detail), then blur the blocks so it looks smooth
        small = cv2.resize(roi, (max(1, rw // 14), max(1, rh // 14)), interpolation=cv2.INTER_AREA)
        mosaic = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_NEAREST)
        k = max(15, (max(rh, rw) // 4) | 1)
        img[y0:y1, x0:x1] = cv2.GaussianBlur(mosaic, (k, k), 0)


def analyse_photo(data: bytes) -> dict:
    pil = _open(data)
    meta = metadata(pil)
    pil = ImageOps.exif_transpose(pil).convert("RGB")
    img = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
    h, w = img.shape[:2]
    scale = min(1.0, 1600 / max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    findings, points = [], 0
    if "gps" in meta:
        g = meta["gps"]
        findings.append({"id": "gps", "level": "high", "title": "Hidden location in the photo",
                         "detail": f"GPS position {g['lat']}, {g['lon']} is stored inside the file. "
                                   "Anyone who downloads it can see where it was taken.", "fixed": True})
        points += 12
    if meta.get("device") or meta.get("taken"):
        bits = [x for x in (meta.get("device"), f"taken {meta['taken']}" if meta.get("taken") else None) if x]
        findings.append({"id": "device", "level": "low", "title": "Phone details in the photo",
                         "detail": "The file says: " + ", ".join(bits) + ".", "fixed": True})

    faces = face.detect(img) if face.detector_available() else np.zeros((0, 15))
    boxes = [[int(v) for v in f[:4]] for f in faces]
    bystanders = boxes[1:] if len(boxes) > 1 else []
    if bystanders:
        findings.append({"id": "faces", "level": "medium", "title": "Other people's faces",
                         "detail": f"{len(boxes)} faces found. {len(bystanders)} may be bystanders; they are "
                                   "blurred in the clean copy. Ask before posting other people.", "fixed": True})

    text, words = read_text(img)
    nums = find_numbers(text)
    blur_boxes = []
    for n in nums:
        targets = [p for part in n["parts"] for p in re.findall(r"\w+", part)]
        blur_boxes += [wd["box"] for wd in words if any(t and t in wd["text"] for t in targets)]
    labels = {"aadhaar": ("Aadhaar-style number readable", 22, "passes the Aadhaar checksum, so it is probably real"),
              "pan": ("PAN number readable", 22, "matches the PAN format"),
              "phone": ("Phone number readable", 9, "looks like an Indian mobile number")}
    for kind in ("aadhaar", "pan", "phone"):
        hits = [n for n in nums if n["kind"] == kind]
        if hits:
            title, pts, why = labels[kind]
            findings.append({"id": kind, "level": "high" if pts > 9 else "medium", "title": title,
                             "detail": f"Read from the picture: {', '.join(x['masked'] for x in hits)}. It {why}.",
                             "fixed": bool(blur_boxes)})
            points += pts

    # A screenshot of a message has no personal details, but it may be a scam. Say so instead of "all clear".
    from . import sms
    if len(re.findall(r"[A-Za-z]{2,}", text)) >= 5 and sms.available():
        r = sms.check(text[:2000])
        verdict = r["verdict"]
        # ID cards are full of long numbers, so that flag alone doesn't count; a real scam also rushes,
        # links, asks for an OTP/KYC or promises money.
        message_flags = [f for f in r["red_flags"] if not f.startswith("Has a long number")]
        if verdict != "looks normal" and message_flags:
            findings.append({"id": "scam", "level": "high", "title": "This looks like a scam message",
                             "detail": f"The text in this picture reads as {verdict}. Don't tap its link, call back "
                                       "or share an OTP. Use Scam check for the full reasons.", "fixed": False})

    card = idcard.predict(img)
    if card and card["probability"] >= 0.5:
        findings.append({"id": "idcard", "level": "high", "title": "ID card in the picture",
                         "detail": f"The ID-card detector (MobileNetV3) is {card['probability']:.0%} sure there's an "
                                   "ID card. Numbers it could read are blurred; crop the card out to be safe.",
                         "fixed": False})
        points += 0 if any(f["id"] in ("aadhaar", "pan") for f in findings) else 10

    clean = img.copy()
    for b in bystanders:
        _blur(clean, b)
    for b in blur_boxes:
        _blur(clean, b, pad=0.15)
    ok, buf = cv2.imencode(".jpg", clean, [cv2.IMWRITE_JPEG_QUALITY, 88])   # re-encoded: no metadata
    order = {"high": 0, "medium": 1, "low": 2}
    return {
        "findings": sorted(findings, key=lambda f: order[f["level"]]),
        "would_add_points": points,
        "faces": [{"box": b, "role": "you" if i == 0 else "bystander"} for i, b in enumerate(boxes)],
        "size": [clean.shape[1], clean.shape[0]],
        "clean_image": "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None,
        "has_text": bool(text.strip()),
        "checks": {"faces": face.detector_available(), "text": ocr_available(), "id_card_model": idcard.available()},
    }


def screenshot_text(data: bytes) -> str:
    pil = ImageOps.exif_transpose(_open(data)).convert("RGB")
    img = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
    text, _ = read_text(img)
    return re.sub(r"[ \t]+", " ", text).strip()
