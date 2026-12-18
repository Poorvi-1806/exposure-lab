"""Build the ID-card dataset list (no images are copied, to save disk space).

Positives: MIDV-2020 mock identity documents (download from the official page
https://l3i-share.univ-lr.fr/MIDV2020/midv2020.html - check the size there first; you only need
the "photo" and/or "scan_upright" parts). Cite: Bulatov et al., "MIDV-2020: A Comprehensive
Benchmark Dataset for Identity Document Analysis", Computer Optics 46(2), 2022.

Negatives: everyday photos with no ID card (people, rooms, streets, screenshots). Any folder works,
e.g. your own photos or a public photo set; use roughly as many as positives.

    cd backend
    python -m ml.prepare_idcard_data --midv "D:/MIDV2020" --negatives "D:/everyday_photos"

Writes data/idcard/manifest.csv with: path, label (1 = id_card, 0 = other), group.
group = the document (doc type + number), so a photo and a scan of the same mock document always
land in the same split (no leakage between train and test).
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}


def midv_rows(midv: Path) -> list[tuple[str, int, str]]:
    rows = []
    for part in ("photo", "scan_upright", "scan_rotated"):
        base = midv / part / "images"
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if f.suffix.lower() in EXT:
                doc_type = f.parent.name                      # e.g. alb_id
                rows.append((str(f), 1, f"midv/{doc_type}/{f.stem}"))
    return rows


def negative_rows(folder: Path, limit: int) -> list[tuple[str, int, str]]:
    files = sorted(f for f in folder.rglob("*") if f.suffix.lower() in EXT)
    random.Random(42).shuffle(files)
    return [(str(f), 0, f"neg/{f.relative_to(folder).with_suffix('')}") for f in files[:limit]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--midv", type=Path, required=True, help="folder with MIDV-2020 photo/ and/or scan_upright/")
    ap.add_argument("--negatives", type=Path, required=True, help="folder of everyday photos without ID cards")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "idcard" / "manifest.csv")
    a = ap.parse_args()
    pos = midv_rows(a.midv)
    if not pos:
        raise SystemExit("No MIDV-2020 images found. Expected <midv>/photo/images/<doc_type>/<nn>.jpg")
    neg = negative_rows(a.negatives, limit=len(pos))
    if len(neg) < 0.5 * len(pos):
        print(f"Warning: only {len(neg)} negatives for {len(pos)} positives. Add more everyday photos.")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["path", "label", "group"])
        w.writerows(pos + neg)
    print(f"{len(pos)} ID-card images ({len({g for *_, g in pos})} documents), {len(neg)} other images -> {a.out}")


if __name__ == "__main__":
    main()
