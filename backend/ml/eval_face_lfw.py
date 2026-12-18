"""Measure Face Lock's face matching on LFW (Labeled Faces in the Wild), the standard public benchmark.

    cd backend
    python -m ml.eval_face_lfw            # downloads ~180 MB once into data/lfw/, then ~5 min on a laptop CPU

Exactly the app's pipeline (app/face.py): YuNet detection -> 5-point alignment -> SFace 128-d code ->
cosine similarity. Uses LFW's official "View 2" protocol: 6,000 pairs (3,000 same person, 3,000
different people) in 10 folds of 600.

Reported, all measured here:
  * 10-fold accuracy: the threshold is chosen on 9 folds and tested on the 10th, 10 times
  * FAR / FRR at the threshold the app actually uses (config.FACE_THRESHOLD, fixed before this test,
    so it is not tuned on LFW)
  * ROC AUC and the equal error rate
  * how many images the detector could not find a face in (those pairs are counted as errors in
    the "strict" accuracy, and left out of the others)

Honesty notes written into the results file:
  * SFace was trained by its authors on a large celebrity face set; LFW is also celebrities, so some
    people may overlap and LFW results can be optimistic for real users.
  * LFW photos are not webcam selfies; real-world error rates depend on light and camera.
"""
from __future__ import annotations

import hashlib
import json
import tarfile
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from app import config, face

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "lfw"
ART = ROOT / "ml" / "artifacts"
FILES = {  # same official copies and checksums that scikit-learn uses
    "lfw.tgz": ("https://ndownloader.figshare.com/files/5976018",
                "055f7d9c632d7370e6fb4afc7468d40f970c34a80d4c6f50ffec63f5a8d536c0"),
    "pairs.txt": ("https://ndownloader.figshare.com/files/5976006",
                  "ea42330c62c92989f9d7c03237ed5d591365e89b3e649747777b70e692dc1592"),
}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in FILES.items():
        dest = DATA / name
        if dest.exists() and sha256(dest) == digest:
            continue
        print(f"Downloading {name} ...")
        req = urllib.request.Request(url, headers={"User-Agent": "ExposureLab-eval"})
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        if sha256(dest) != digest:
            dest.unlink()
            raise SystemExit(f"{name}: checksum mismatch, download again.")
    if not (DATA / "lfw").exists():
        print("Extracting lfw.tgz ...")
        with tarfile.open(DATA / "lfw.tgz") as t:
            t.extractall(DATA, filter="data")


def read_pairs() -> list[tuple[str, str, int, int]]:
    """Returns (path_a, path_b, same(1/0), fold)."""
    lines = (DATA / "pairs.txt").read_text().strip().splitlines()
    n_folds, n = map(int, lines[0].split())
    out, i = [], 1
    img = lambda name, k: str(DATA / "lfw" / name / f"{name}_{int(k):04d}.jpg")
    for fold in range(n_folds):
        for _ in range(n):
            name, a, b = lines[i].split("\t"); i += 1
            out.append((img(name, a), img(name, b), 1, fold))
        for _ in range(n):
            n1, a, n2, b = lines[i].split("\t"); i += 1
            out.append((img(n1, a), img(n2, b), 0, fold))
    return out


def central_face(faces: np.ndarray, w: int, h: int):
    """LFW's rule: the subject is the face containing the image centre."""
    cx, cy = w / 2, h / 2
    for f in faces:
        if f[0] <= cx <= f[0] + f[2] and f[1] <= cy <= f[1] + f[3]:
            return f
    if len(faces):
        return min(faces, key=lambda f: (f[0] + f[2] / 2 - cx) ** 2 + (f[1] + f[3] / 2 - cy) ** 2)
    return None


def embed_all(paths: list[str]) -> dict[str, np.ndarray | None]:
    out = {}
    t0 = time.time()
    with face.recognizer():
        return _embed_loop(paths, out, t0)


def _embed_loop(paths, out, t0):
    for k, p in enumerate(sorted(set(paths)), 1):
        img = cv2.imread(p)
        f = central_face(face.detect(img), img.shape[1], img.shape[0]) if img is not None else None
        out[p] = face.embed(img, f)[0] if f is not None else None
        if k % 1000 == 0:
            print(f"  {k} images, {time.time() - t0:.0f}s")
    return out


def rates(scores, labels, thr):
    pred = scores >= thr
    same, diff = labels == 1, labels == 0
    far = float((pred & diff).sum() / max(diff.sum(), 1))      # different people accepted
    frr = float((~pred & same).sum() / max(same.sum(), 1))     # same person rejected
    return {"far": far, "frr": frr, "accuracy": float((pred == same).mean()),
            "confusion": {"true_accept": int((pred & same).sum()), "false_reject": int((~pred & same).sum()),
                          "false_accept": int((pred & diff).sum()), "true_reject": int((~pred & diff).sum())}}


def best_threshold(scores, labels):
    cand = np.unique(np.round(scores, 4))
    accs = [((scores >= t) == (labels == 1)).mean() for t in cand]
    return float(cand[int(np.argmax(accs))])


def main() -> None:
    if not face.available():
        raise SystemExit("Face models missing. Run: python -m ml.download_face_models")
    download()
    pairs = read_pairs()
    print(f"{len(pairs)} pairs. Embedding faces with the app's pipeline ...")
    emb = embed_all([p for a, b, *_ in pairs for p in (a, b)])
    missing = sum(v is None for v in emb.values())

    ok = np.array([emb[a] is not None and emb[b] is not None for a, b, *_ in pairs])
    labels = np.array([s for *_, s, _ in pairs])
    folds = np.array([f for *_, f in pairs])
    scores = np.array([face.cosine(emb[a], emb[b]) if k else -1.0 for k, (a, b, *_) in zip(ok, pairs)])

    fold_acc, fold_thr = [], []
    for k in range(10):
        tr, te = (folds != k) & ok, (folds == k) & ok
        thr = best_threshold(scores[tr], labels[tr])
        fold_thr.append(thr)
        fold_acc.append(float(((scores[te] >= thr) == (labels[te] == 1)).mean()))
    correct = (scores >= config.FACE_THRESHOLD) == (labels == 1)
    strict = float((correct & ok).mean())          # a pair with a missed face always counts as an error

    s, y = scores[ok], labels[ok]
    order = np.argsort(-s)
    tpr = np.cumsum(y[order] == 1) / max((y == 1).sum(), 1)
    fpr = np.cumsum(y[order] == 0) / max((y == 0).sum(), 1)
    both = (y == 1).any() and (y == 0).any()
    auc = float(np.trapezoid(np.r_[0, tpr], np.r_[0, fpr])) if both else float("nan")
    eer_i = int(np.argmin(np.abs((1 - tpr) - fpr)))
    res = {
        "task": "Face verification (same person or not) for Face Lock",
        "dataset": {"name": "Labeled Faces in the Wild (LFW), View 2", "url": "http://vis-www.cs.umass.edu/lfw/",
                    "download": FILES["lfw.tgz"][0], "pairs": len(pairs), "same_person_pairs": int((labels == 1).sum()),
                    "images": len(emb), "image_size": "250x250 RGB JPEG"},
        "pipeline": "YuNet (OpenCV Zoo, MIT) -> 5-point alignment 112x112 -> SFace (OpenCV Zoo, Apache-2.0) "
                    "128-d L2-normalised -> cosine similarity",
        "images_without_detected_face": missing,
        "pairs_evaluated": int(ok.sum()),
        "accuracy_10fold_mean": float(np.mean(fold_acc)), "accuracy_10fold_std": float(np.std(fold_acc)),
        "thresholds_chosen_per_fold": fold_thr,
        "threshold_in_use": config.FACE_THRESHOLD,
        "at_threshold_in_use": rates(s, y, config.FACE_THRESHOLD),
        "strict_accuracy_all_6000_pairs_at_threshold_in_use": strict,
        "roc_auc": auc, "equal_error_rate": float(((1 - tpr[eer_i]) + fpr[eer_i]) / 2),
        "notes": ["The threshold in use (OpenCV's published 0.363) was fixed before this test, not tuned on LFW.",
                  "SFace was trained by its authors on celebrity faces; LFW people may overlap, so results can be optimistic.",
                  "LFW photos are not webcam selfies; real error rates depend on light and camera.",
                  "Liveness (head turn) is not measured here."],
        "measured_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "face_lfw_metrics.json").write_text(json.dumps(res, indent=2))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(4.5, 4.5))
        ax.plot(fpr, tpr, color="#172235")
        ax.plot([0, 1], [0, 1], ls="--", color="#9AA6B8")
        ax.set(xlabel="False accept rate", ylabel="True accept rate", title=f"Face Lock on LFW (AUC {auc:.4f})")
        fig.tight_layout()
        fig.savefig(ART / "face_lfw_roc.png", dpi=150)
    except ImportError:
        pass
    r = res["at_threshold_in_use"]
    print(f"\n10-fold accuracy: {res['accuracy_10fold_mean']:.4f} ± {res['accuracy_10fold_std']:.4f}")
    print(f"At the app's threshold {config.FACE_THRESHOLD}: FAR {r['far']:.4%}  FRR {r['frr']:.4%}  "
          f"(strict accuracy incl. {missing} missed images: {strict:.4f})")
    print(f"ROC AUC {auc:.4f}, EER {res['equal_error_rate']:.4f}. Saved ml/artifacts/face_lfw_metrics.json")


if __name__ == "__main__":
    main()
