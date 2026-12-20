"""Task 1.5: format converters, SAM pseudo masks and patient-level splits.

Subcommands:
    coco2yolo   COCO json -> YOLO txt (polygons when available, else boxes)
    yolo2coco   YOLO box txt -> COCO json
    sam-masks   YOLO boxes -> YOLO polygons using SAM with the box as prompt
    split       patient-level train/val/test lists (no patient in two splits)

Examples:
    python -m dentalai.audit.convert coco2yolo --coco ann.json --out data/processed/labels
    python -m dentalai.audit.convert split --images data/processed/images --groups-csv patients.csv
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pandas as pd
from PIL import Image

from dentalai.common import list_images, load_config, read_image, write_json

# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def mask_to_polygon(mask: np.ndarray, epsilon_frac: float = 0.002) -> list[tuple[float, float]] | None:
    """Largest external contour of a binary mask as a simplified polygon (pixel coords)."""
    cnts, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    eps = epsilon_frac * cv2.arcLength(c, True)
    c = cv2.approxPolyDP(c, eps, True)
    if len(c) < 3:
        return None
    return [(float(p[0][0]), float(p[0][1])) for p in c]


def _yolo_box_line(cid: int, box: tuple[float, float, float, float], w: int, h: int) -> str:
    x1, y1, x2, y2 = box
    return f"{cid} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}"


def _yolo_poly_line(cid: int, poly: list[tuple[float, float]], w: int, h: int) -> str:
    return f"{cid} " + " ".join(f"{min(max(x / w, 0), 1):.6f} {min(max(y / h, 0), 1):.6f}" for x, y in poly)


# ---------------------------------------------------------------------------
# COCO <-> YOLO
# ---------------------------------------------------------------------------


def coco_to_yolo(coco_json: str | Path, out_dir: str | Path, prefer_polygons: bool = True) -> dict[str, Any]:
    """Convert a COCO file to one YOLO txt per image. Class ids follow sorted COCO category ids.

    Images without annotations get an empty file, so they stay as negatives.
    Returns {"names": [...], "files": n, "instances": n}.
    """
    d = json.load(open(coco_json, encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cats = sorted(d.get("categories", []), key=lambda c: c["id"])
    cat2idx = {c["id"]: i for i, c in enumerate(cats)}
    by_img: dict[Any, list[dict]] = defaultdict(list)
    for a in d.get("annotations", []):
        by_img[a["image_id"]].append(a)
    n_inst = 0
    for im in d.get("images", []):
        w, h = int(im["width"]), int(im["height"])
        lines = []
        for a in by_img.get(im["id"], []):
            cid = cat2idx[a["category_id"]]
            seg = a.get("segmentation")
            if prefer_polygons and isinstance(seg, list) and seg and len(seg[0]) >= 6:
                flat = seg[0]
                lines.append(_yolo_poly_line(cid, [(flat[i], flat[i + 1]) for i in range(0, len(flat) - 1, 2)], w, h))
            elif prefer_polygons and isinstance(seg, dict):
                from dentalai.common import rle_to_mask

                rle = seg if not isinstance(seg.get("counts"), list) else _uncompressed_rle(seg, h, w)
                poly = mask_to_polygon(rle_to_mask(rle))
                if poly:
                    lines.append(_yolo_poly_line(cid, poly, w, h))
            else:
                x, y, bw, bh = a["bbox"]
                lines.append(_yolo_box_line(cid, (x, y, x + bw, y + bh), w, h))
            n_inst += 1
        (out / f"{Path(im['file_name']).stem}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
    names = [c.get("name", str(c["id"])) for c in cats]
    return {"names": names, "files": len(d.get("images", [])), "instances": n_inst}


def _uncompressed_rle(seg: dict, h: int, w: int) -> dict:
    from pycocotools import mask as mask_utils

    return mask_utils.frPyObjects(seg, h, w)


def yolo_to_coco(images_dir: str | Path, labels_dir: str | Path, names: list[str], out_json: str | Path) -> dict[str, Any]:
    """Convert YOLO box labels to a COCO file. Polygon rows are converted to their bounding box
    plus the polygon as segmentation."""
    images_dir, labels_dir = Path(images_dir), Path(labels_dir)
    imgs, anns = [], []
    aid = 1
    for k, p in enumerate(list_images(images_dir), 1):
        with Image.open(p) as im:
            w, h = im.size
        imgs.append({"id": k, "file_name": p.relative_to(images_dir).as_posix(), "width": w, "height": h})
        lf = labels_dir / f"{p.stem}.txt"
        if not lf.exists():
            continue
        for line in lf.read_text().splitlines():
            t = line.split()
            if not t:
                continue
            cid, v = int(float(t[0])), [float(x) for x in t[1:]]
            if len(v) == 4:
                xc, yc, bw, bh = v
                x1, y1 = (xc - bw / 2) * w, (yc - bh / 2) * h
                bbox, seg = [x1, y1, bw * w, bh * h], []
            else:
                pts = [(v[i] * w, v[i + 1] * h) for i in range(0, len(v), 2)]
                xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                bbox = [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]
                seg = [[c for q in pts for c in q]]
            anns.append({"id": aid, "image_id": k, "category_id": cid + 1, "bbox": [round(b, 3) for b in bbox],
                         "segmentation": seg, "area": bbox[2] * bbox[3], "iscrowd": 0})
            aid += 1
    coco = {"images": imgs, "annotations": anns,
            "categories": [{"id": i + 1, "name": n} for i, n in enumerate(names)]}
    write_json(coco, out_json)
    return {"images": len(imgs), "annotations": len(anns)}


# ---------------------------------------------------------------------------
# SAM pseudo masks
# ---------------------------------------------------------------------------

BoxPredictor = Callable[[np.ndarray, list[float]], np.ndarray]


def ultralytics_sam_predictor(model_name: str) -> BoxPredictor:
    """Build a predictor(image_bgr, [x1,y1,x2,y2]) -> bool mask using ultralytics SAM."""
    from ultralytics import SAM  # imported lazily: heavy dependency

    model = SAM(model_name)

    def predict(image: np.ndarray, box: list[float]) -> np.ndarray:
        res = model(image, bboxes=[box], verbose=False)
        if not res or res[0].masks is None:
            return np.zeros(image.shape[:2], bool)
        return res[0].masks.data[0].cpu().numpy().astype(bool)

    return predict


def sam_pseudo_masks(images_dir: str | Path, labels_dir: str | Path, out_labels_dir: str | Path,
                     cfg: dict[str, Any], predictor: BoxPredictor | None = None) -> pd.DataFrame:
    """Turn YOLO boxes into YOLO polygons with SAM. Writes a review CSV next to the labels.

    A mask is flagged for manual review when its area is outside [review_min_ratio, review_max_ratio]
    of the box area: too small usually means SAM grabbed a fragment, too large means it filled the box.
    """
    images_dir, labels_dir, out = Path(images_dir), Path(labels_dir), Path(out_labels_dir)
    out.mkdir(parents=True, exist_ok=True)
    predictor = predictor or ultralytics_sam_predictor(cfg.get("sam_model", "sam2_b.pt"))
    lo, hi = float(cfg.get("review_min_ratio", 0.3)), float(cfg.get("review_max_ratio", 0.95))
    rows = []
    for p in list_images(images_dir):
        lf = labels_dir / f"{p.stem}.txt"
        if not lf.exists():
            continue
        img = read_image(p)
        h, w = img.shape[:2]
        new_lines = []
        for k, line in enumerate(lf.read_text().splitlines()):
            t = line.split()
            if len(t) != 5:
                new_lines.append(line)  # already a polygon or malformed; keep as is
                continue
            cid, (xc, yc, bw, bh) = int(float(t[0])), map(float, t[1:])
            box = [(xc - bw / 2) * w, (yc - bh / 2) * h, (xc + bw / 2) * w, (yc + bh / 2) * h]
            m = predictor(img, box)
            m = m & _box_mask(box, m.shape)  # SAM can leak outside the prompt box
            ratio = float(m.sum()) / max((box[2] - box[0]) * (box[3] - box[1]), 1.0)
            poly = mask_to_polygon(m)
            review = poly is None or not (lo <= ratio <= hi)
            new_lines.append(_yolo_poly_line(cid, poly, w, h) if poly else line)
            rows.append({"image": p.name, "instance": k, "mask_box_ratio": round(ratio, 3),
                         "needs_review": review, "polygon_points": len(poly) if poly else 0})
        (out / lf.name).write_text("\n".join(new_lines) + ("\n" if new_lines else ""))
    df = pd.DataFrame(rows, columns=["image", "instance", "mask_box_ratio", "needs_review", "polygon_points"])
    df.to_csv(out / "sam_review.csv", index=False)
    return df


def _box_mask(box: list[float], shape: tuple[int, int]) -> np.ndarray:
    from dentalai.common import bbox_to_mask

    return bbox_to_mask(box, shape)


# ---------------------------------------------------------------------------
# Patient-level splits
# ---------------------------------------------------------------------------


def patient_ids_from_regex(images: list[str], pattern: str) -> list[str | None]:
    """Extract a patient id per image with a regex that has a named group ``pid``."""
    out = []
    for r in images:
        m = re.search(pattern, r, flags=re.I)
        out.append(m.group("pid") if m else None)
    return out


def make_patient_splits(images: list[str], groups: list[str], cfg: dict[str, Any]) -> dict[str, list[str]]:
    """Split images into train/val/test so that every group (patient) lands in exactly one split.

    Ratios are applied to groups, not images, so image ratios are only approximate.
    """
    from sklearn.model_selection import GroupShuffleSplit

    if any(g is None for g in groups):
        missing = [i for i, g in zip(images, groups, strict=False) if g is None][:5]
        raise ValueError(f"{sum(g is None for g in groups)} images have no patient id, e.g. {missing}")
    seed = int(cfg.get("seed", 42))
    test_frac, val_frac = float(cfg.get("test", 0.15)), float(cfg.get("val", 0.15))
    idx = np.arange(len(images))
    g = np.array(groups)
    gss = GroupShuffleSplit(n_splits=1, test_size=test_frac, random_state=seed)
    trval, test = next(gss.split(idx, groups=g))
    gss2 = GroupShuffleSplit(n_splits=1, test_size=val_frac / (1 - test_frac), random_state=seed)
    tr_rel, va_rel = next(gss2.split(trval, groups=g[trval]))
    train, val = trval[tr_rel], trval[va_rel]
    splits = {"train": [images[i] for i in train], "val": [images[i] for i in val], "test": [images[i] for i in test]}
    assert_no_patient_leak(splits, dict(zip(images, groups, strict=False)))
    return splits


def assert_no_patient_leak(splits: dict[str, list[str]], image2group: dict[str, str]) -> None:
    """Raise if any patient appears in more than one split."""
    seen: dict[str, str] = {}
    for name, imgs in splits.items():
        for im in imgs:
            gid = image2group[im]
            if gid in seen and seen[gid] != name:
                raise AssertionError(f"patient {gid} is in both {seen[gid]} and {name}")
            seen[gid] = name


def write_splits(splits: dict[str, list[str]], out_dir: str | Path) -> None:
    """Write train.txt / val.txt / test.txt, one image path per line."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for k, v in splits.items():
        (out / f"{k}.txt").write_text("\n".join(sorted(v)) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    """CLI with subcommands."""
    ap = argparse.ArgumentParser(description="Converters and splits (Task 1.5).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("coco2yolo")
    a.add_argument("--coco", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--boxes-only", action="store_true")

    b = sub.add_parser("yolo2coco")
    b.add_argument("--images", required=True)
    b.add_argument("--labels", required=True)
    b.add_argument("--names", required=True, nargs="+")
    b.add_argument("--out", required=True)

    c = sub.add_parser("sam-masks")
    c.add_argument("--images", required=True)
    c.add_argument("--labels", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--config", default="configs/convert.yaml")

    d = sub.add_parser("split")
    d.add_argument("--images", required=True, help="image folder; paths are written relative to it")
    g = d.add_mutually_exclusive_group(required=True)
    g.add_argument("--groups-csv", help="CSV with columns image,patient_id (image = relative path or file name)")
    g.add_argument("--regex", help="regex with a named group pid, applied to the relative path")
    g.add_argument("--phash-groups", help="phash_groups.csv from find_duplicates (fallback when no ids)")
    d.add_argument("--config", default="configs/splits.yaml")

    args = ap.parse_args()
    if args.cmd == "coco2yolo":
        r = coco_to_yolo(args.coco, args.out, prefer_polygons=not args.boxes_only)
        print(f"{r['files']} label files, {r['instances']} instances, names={r['names']}")
    elif args.cmd == "yolo2coco":
        r = yolo_to_coco(args.images, args.labels, args.names, args.out)
        print(f"{r['images']} images, {r['annotations']} annotations -> {args.out}")
    elif args.cmd == "sam-masks":
        df = sam_pseudo_masks(args.images, args.labels, args.out, load_config(args.config))
        print(f"{len(df)} instances, {int(df.needs_review.sum()) if len(df) else 0} flagged for review")
    elif args.cmd == "split":
        cfg = load_config(args.config)
        root = Path(args.images)
        images = [p.relative_to(root).as_posix() for p in list_images(root)]
        if args.regex:
            groups = patient_ids_from_regex(images, args.regex)
        else:
            df = pd.read_csv(args.groups_csv or args.phash_groups)
            col = "patient_id" if args.groups_csv else "group_id"
            m = {**{Path(i).name: str(gid) for i, gid in zip(df.image, df[col], strict=False)},
                 **{str(i): str(gid) for i, gid in zip(df.image, df[col], strict=False)}}
            groups = [m.get(i, m.get(Path(i).name)) for i in images]
        splits = make_patient_splits(images, groups, cfg)
        write_splits(splits, cfg.get("output_dir", "data/splits"))
        print({k: len(v) for k, v in splits.items()})


if __name__ == "__main__":
    main()
