"""Train the ID-card detector for Photo check: MobileNetV3-Small (ImageNet-pretrained) fine-tuned
to answer "is there an identity document in this picture?". Optional: the app works without it.

    cd backend
    python -m pip install -r requirements-dl.txt
    python -m ml.prepare_idcard_data --midv "D:/MIDV2020" --negatives "D:/everyday_photos"
    python -m ml.train_idcard                       # CPU, roughly 10-20 minutes for ~4,000 images

Protocol (same discipline as the other models):
  * split by GROUP (one mock document = one group): 70% train / 15% validation / 15% test, seed 42;
    the script checks that no group is in two splits
  * train on train only; pick the epoch with the best validation accuracy (early stopping)
  * score the test set ONCE with that model; report accuracy, precision, recall, F1, confusion
    matrix, a 95% confidence interval and the majority-class baseline
  * export to ONNX and check it against PyTorch (max difference < 1e-4)
Writes ml/artifacts/idcard_mobilenetv3.onnx and ml/artifacts/idcard_metrics.json.
"""
from __future__ import annotations

import csv
import json
import math
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "ml" / "artifacts"
MANIFEST = ROOT / "data" / "idcard" / "manifest.csv"
SEED = 42


def group_split(groups: list[str], seed: int = SEED) -> dict[str, str]:
    """Assign each group to train/val/test (70/15/15 of groups)."""
    uniq = sorted(set(groups))
    rng = np.random.default_rng(seed)
    rng.shuffle(uniq)
    n = len(uniq)
    a, b = int(0.70 * n), int(0.85 * n)
    return {g: ("train" if i < a else "val" if i < b else "test") for i, g in enumerate(uniq)}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def main(epochs: int = 8, batch: int = 32) -> None:
    import torch
    from PIL import Image
    from torch import nn
    from torch.utils.data import DataLoader, Dataset
    from torchvision import models, transforms

    if not MANIFEST.exists():
        raise SystemExit("Run python -m ml.prepare_idcard_data first.")
    rows = list(csv.DictReader(open(MANIFEST)))
    split_of = group_split([r["group"] for r in rows])
    parts = {s: [r for r in rows if split_of[r["group"]] == s] for s in ("train", "val", "test")}
    groups = {s: {r["group"] for r in parts[s]} for s in parts}
    assert not (groups["train"] & groups["test"]) and not (groups["train"] & groups["val"]) \
        and not (groups["val"] & groups["test"]), "group leakage"

    norm = transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
    tf_train = transforms.Compose([transforms.RandomResizedCrop(224, scale=(0.5, 1.0)), transforms.RandomRotation(12),
                                   transforms.ColorJitter(0.3, 0.3, 0.2), transforms.ToTensor(), norm])
    tf_eval = transforms.Compose([transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(), norm])

    class DS(Dataset):
        def __init__(self, rs, tf):
            self.rs, self.tf = rs, tf

        def __len__(self):
            return len(self.rs)

        def __getitem__(self, i):
            r = self.rs[i]
            return self.tf(Image.open(r["path"]).convert("RGB")), int(r["label"])

    torch.manual_seed(SEED)
    dl = {s: DataLoader(DS(parts[s], tf_train if s == "train" else tf_eval), batch_size=batch,
                        shuffle=(s == "train"), num_workers=0) for s in parts}
    net = models.mobilenet_v3_small(weights=models.MobileNet_V3_Small_Weights.IMAGENET1K_V1)
    net.classifier[3] = nn.Linear(net.classifier[3].in_features, 2)
    loss_fn = nn.CrossEntropyLoss()

    def run_eval(loader):
        net.eval()
        ys, ps = [], []
        with torch.no_grad():
            for x, y in loader:
                ps += net(x).softmax(1)[:, 1].tolist()
                ys += y.tolist()
        return np.array(ys), np.array(ps)

    best, best_state, history = -1.0, None, []
    t0 = time.time()
    for ep in range(epochs):
        # first 2 epochs: train only the new head; then fine-tune everything with a lower LR
        for p in net.features.parameters():
            p.requires_grad = ep >= 2
        opt = torch.optim.AdamW([p for p in net.parameters() if p.requires_grad], lr=1e-3 if ep < 2 else 2e-4)
        net.train()
        for x, y in dl["train"]:
            opt.zero_grad()
            loss_fn(net(x), y).backward()
            opt.step()
        y, p = run_eval(dl["val"])
        acc = float(((p >= 0.5) == y).mean())
        history.append({"epoch": ep + 1, "val_accuracy": acc})
        print(f"epoch {ep + 1}: validation accuracy {acc:.4f} ({time.time() - t0:.0f}s)")
        if acc > best:
            best, best_state = acc, {k: v.clone() for k, v in net.state_dict().items()}
    net.load_state_dict(best_state)

    y, p = run_eval(dl["test"])                      # scored once
    pred = p >= 0.5
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    acc = (tp + tn) / max(len(y), 1)

    ART.mkdir(parents=True, exist_ok=True)
    net.eval()
    dummy = torch.randn(1, 3, 224, 224)
    onnx_path = ART / "idcard_mobilenetv3.onnx"
    torch.onnx.export(net, dummy, onnx_path, input_names=["input"], output_names=["logits"],
                      opset_version=17, dynamic_axes={"input": {0: "n"}, "logits": {0: "n"}})
    import onnxruntime as ort
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    diff = float(np.abs(sess.run(None, {"input": dummy.numpy()})[0] - net(dummy).detach().numpy()).max())
    assert diff < 1e-4, f"ONNX differs from PyTorch by {diff}"

    res = {
        "task": "Is there an identity document in the photo? (Photo check)",
        "dataset": {"name": "MIDV-2020 (mock ID documents) + everyday photos",
                    "positives": "MIDV-2020, Bulatov et al. 2022, https://l3i-share.univ-lr.fr/MIDV2020/midv2020.html",
                    "negatives": "user-supplied everyday photos without ID cards",
                    "images": {s: len(parts[s]) for s in parts},
                    "positives_per_split": {s: sum(int(r["label"]) for r in parts[s]) for s in parts},
                    "groups_per_split": {s: len(groups[s]) for s in groups}},
        "split": "by document group, 70/15/15, seed 42; no group in two splits (checked)",
        "model": "MobileNetV3-Small, ImageNet-pretrained, head then full fine-tuning, input 224x224",
        "selected_epoch": int(np.argmax([h["val_accuracy"] for h in history]) + 1),
        "validation_history": history,
        "test_metrics": {"accuracy": acc, "precision": prec, "recall": rec,
                         "f1": 2 * prec * rec / max(prec + rec, 1e-9),
                         "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}},
        "test_accuracy_95ci": wilson(tp + tn, len(y)),
        "baseline_majority_test": float(max(y.mean(), 1 - y.mean())) if len(y) else None,
        "onnx_max_abs_diff_vs_pytorch": diff,
        "notes": ["MIDV-2020 has no Indian documents (no Aadhaar/PAN); accuracy on Indian cards is not measured.",
                  "Test set scored once, after choosing the epoch on validation."],
        "trained_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    (ART / "idcard_metrics.json").write_text(json.dumps(res, indent=2))
    print(f"\nTest accuracy {acc:.4f} (95% CI {res['test_accuracy_95ci']}), precision {prec:.3f}, recall {rec:.3f}; "
          f"majority baseline {res['baseline_majority_test']:.3f}. Saved {onnx_path.name} + idcard_metrics.json")


if __name__ == "__main__":
    main()
