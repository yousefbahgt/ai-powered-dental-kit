"""Convert IOP-Compass (zip with Patient_N/IOP_<View>_N.png + .json) into a YOLO-seg dataset.

Reads straight from the zip, so the 44 GB archive never has to be extracted. Each photo is resized
(max side ``max_side``) and stored as JPEG, which shrinks the dataset to roughly 1-2 GB.

Pass 1 reads only the JSON files: collects the FDI numbers present (they become the classes), checks
polygons and reports which quadrants appear in each view, so the view names can be checked against
the data instead of assumed.
Pass 2 converts images and labels in parallel. Splits are patient-level (one patient, one split).

Every tooth polygon in the JSON is in pixel coordinates of the original image; labels are written
normalized, so resizing does not change them.

Usage (Colab, zip on Drive):
    python -m dentalai.toothmap.prepare_iop --zip /content/drive/MyDrive/iop/IOP-Compass-v4.zip \
        --out /content/iop_yolo --config configs/prepare_iop.yaml
"""

from __future__ import annotations

import argparse
import json
import re
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from dentalai.audit.convert import make_patient_splits, write_splits
from dentalai.common import load_config, save_yaml, write_json

#: IOP-Compass file token -> our view name. Checked against the data by the quadrant report.
VIEW_MAP = {"center": "front", "left": "left", "right": "right", "upper": "upper", "down": "lower"}
NAME_RE = re.compile(r"(?P<pid>Patient_\d+)/IOP_(?P<view>[A-Za-z]+)_(?P<num>\d+)\.(?P<ext>png|json)$", re.I)


def index_zip(zip_path: str | Path) -> dict[str, dict[str, Any]]:
    """Group zip members per image: {key: {"pid", "view", "png", "json"}}."""
    items: dict[str, dict[str, Any]] = {}
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            m = NAME_RE.search(n)
            if not m:
                continue
            key = f"{m['pid']}/IOP_{m['view']}_{m['num']}"
            it = items.setdefault(key, {"pid": m["pid"], "view": VIEW_MAP.get(m["view"].lower(), m["view"].lower())})
            it[m["ext"].lower()] = n
    return {k: v for k, v in items.items() if "png" in v and "json" in v}


def tooth_polygons(t: dict[str, Any]) -> list[list[list[float]]]:
    """All polygons of one tooth (``contours`` when present, else ``contour``)."""
    polys = t.get("contours") or ([t["contour"]] if t.get("contour") else [])
    return [p for p in polys if isinstance(p, list) and len(p) >= 3]


def scan_json(zip_path: str | Path, items: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Pass 1: FDI set, quadrant-per-view table and annotation problems."""
    fdi_counts: Counter = Counter()
    quad_by_view: dict[str, Counter] = defaultdict(Counter)
    problems: Counter = Counter()
    with zipfile.ZipFile(zip_path) as z:
        for it in items.values():
            d = json.loads(z.read(it["json"]))
            for t in d.get("teeth", []):
                try:
                    fdi = int(str(t.get("FDI_NUM")).strip())
                except ValueError:
                    problems["non_numeric_fdi"] += 1
                    continue
                if not tooth_polygons(t):
                    problems["no_polygon"] += 1
                    continue
                fdi_counts[fdi] += 1
                quad_by_view[it["view"]][fdi // 10] += 1
    return {"fdi_counts": dict(sorted(fdi_counts.items())),
            "quadrants_by_view": {v: dict(sorted(c.items())) for v, c in quad_by_view.items()},
            "problems": dict(problems)}


# ---------------------------------------------------------------------------
# Pass 2 (worker processes, one zip handle each)
# ---------------------------------------------------------------------------

_Z: zipfile.ZipFile | None = None


def _init(zip_path: str) -> None:
    global _Z
    _Z = zipfile.ZipFile(zip_path)


def _convert_one(args: tuple[str, dict[str, Any], str, dict[int, int], int, int, bool]) -> dict[str, Any]:
    key, it, out, fdi2cls, max_side, jpeg_q, write_gt = args
    assert _Z is not None
    out_p = Path(out)
    raw = np.frombuffer(_Z.read(it["png"]), np.uint8)
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None:
        return {"key": key, "error": "decode"}
    H, W = img.shape[:2]
    s = min(1.0, max_side / max(H, W))
    small = cv2.resize(img, (round(W * s), round(H * s)), interpolation=cv2.INTER_AREA) if s < 1 else img
    rel = f"{key}.jpg"
    (out_p / "images" / rel).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_p / "images" / rel), small, [cv2.IMWRITE_JPEG_QUALITY, jpeg_q])
    d = json.loads(_Z.read(it["json"]))
    lines, oob = [], 0
    gt = np.zeros(small.shape[:2], np.uint8) if write_gt else None
    teeth = sorted(d.get("teeth", []), key=lambda t: -float(t.get("pixel_area", 0)))  # big first, small drawn on top
    for t in teeth:
        try:
            fdi = int(str(t.get("FDI_NUM")).strip())
        except ValueError:
            continue
        if fdi not in fdi2cls:
            continue
        for poly in tooth_polygons(t):
            pts = np.asarray(poly, np.float64)
            if (pts[:, 0] < -2).any() or (pts[:, 0] > W + 2).any() or (pts[:, 1] < -2).any() or (pts[:, 1] > H + 2).any():
                oob += 1
            nx, ny = np.clip(pts[:, 0] / W, 0, 1), np.clip(pts[:, 1] / H, 0, 1)
            lines.append(f"{fdi2cls[fdi]} " + " ".join(f"{x:.5f} {y:.5f}" for x, y in zip(nx, ny, strict=False)))
            if gt is not None:
                cv2.fillPoly(gt, [np.round(pts * s).astype(np.int32)], int(fdi))
    lab = out_p / "labels" / f"{key}.txt"
    lab.parent.mkdir(parents=True, exist_ok=True)
    lab.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if gt is not None:
        gp = out_p / "gt_masks" / f"{key.split('/')[0]}_{it['view']}.png"
        gp.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(gp), gt)
    return {"key": key, "rel": rel, "pid": it["pid"], "view": it["view"], "w": W, "h": H, "instances": len(lines), "oob": oob}


def prepare(zip_path: str | Path, out: str | Path, cfg: dict[str, Any], splits_dir: str | Path | None = None,
            workers: int = 2) -> dict[str, Any]:
    """Run both passes, write splits, dataset config and a report. Returns the report."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    items = index_zip(zip_path)
    pids = sorted({it["pid"] for it in items.values()}, key=lambda p: int(p.split("_")[1]))
    if cfg.get("max_patients"):
        keep = set(pids[: int(cfg["max_patients"])])
        items = {k: v for k, v in items.items() if v["pid"] in keep}
    scan = scan_json(zip_path, items)
    fdis = [f for f in scan["fdi_counts"] if 11 <= f <= 48 or (cfg.get("keep_primary") and 51 <= f <= 85)]
    fdi2cls = {f: i for i, f in enumerate(sorted(fdis))}
    names = [str(f) for f in sorted(fdis)]

    # patient-level split first, so GT masks are written only for val/test
    keys = sorted(items)
    splits_keys = make_patient_splits(keys, [items[k]["pid"] for k in keys], cfg)
    split_of = {k: s for s, ks in splits_keys.items() for k in ks}
    jobs = [(k, items[k], str(out), fdi2cls, int(cfg.get("max_side", 1280)), int(cfg.get("jpeg_quality", 95)),
             split_of[k] in ("val", "test")) for k in keys]
    results = []
    if workers > 1:
        with ProcessPoolExecutor(workers, initializer=_init, initargs=(str(zip_path),)) as ex:
            for i, r in enumerate(ex.map(_convert_one, jobs, chunksize=8), 1):
                results.append(r)
                if i % 250 == 0:
                    print(f"  converted {i}/{len(jobs)}", flush=True)
    else:
        _init(str(zip_path))
        results = [_convert_one(j) for j in jobs]
    ok = [r for r in results if "error" not in r]
    done = {r["key"] for r in ok}
    splits = {s: [f"{k}.jpg" for k in ks if k in done] for s, ks in splits_keys.items()}
    sd = Path(splits_dir or cfg.get("splits_dir", "data/splits_iop"))
    write_splits(splits, sd)
    save_yaml({"path": str(out.resolve()), "names": {i: n for i, n in enumerate(names)}}, out / "dataset.yaml")

    report = {
        "images": len(ok), "errors": len(results) - len(ok), "patients": len({r["pid"] for r in ok}),
        "classes": names, "per_split_images": {s: len(v) for s, v in splits.items()},
        "instances": int(sum(r["instances"] for r in ok)),
        "polygons_out_of_bounds": int(sum(r["oob"] for r in ok)),
        "original_sizes": dict(Counter(f"{r['w']}x{r['h']}" for r in ok).most_common(5)),
        **scan,
        "dropped_fdi": [f for f in scan["fdi_counts"] if f not in fdi2cls],
    }
    write_json(report, out / "prepare_report.json")
    # training config for dentalai.findings.train (same trainer as caries, segmentation task)
    save_yaml({
        "seed": 42, "model": cfg.get("model", "yolo11s-seg.pt"), "task": "segment",
        "data_root": str(out.resolve()), "splits_dir": str(sd), "class_names": names,
        "imgsz": int(cfg.get("imgsz", 1024)), "epochs": int(cfg.get("epochs", 80)), "batch": int(cfg.get("batch", 8)),
        "patience": 25, "device": None, "project": "runs/toothmap", "name": "toothmap_v1", "mlflow": False,
        # fliplr MUST stay 0: a horizontal flip turns 11 into 21 without changing the label
        "augment": {"fliplr": 0.0, "flipud": 0.0, "mosaic": 1.0, "close_mosaic": 10, "degrees": 5.0,
                    "scale": 0.3, "hsv_h": 0.01, "hsv_s": 0.4, "hsv_v": 0.3},
    }, out / "toothmap_train.yaml")
    return report


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="IOP-Compass -> YOLO-seg with FDI classes.")
    ap.add_argument("--zip", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default="configs/prepare_iop.yaml")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--scan-only", action="store_true", help="only pass 1: print classes and quadrant table")
    args = ap.parse_args()
    cfg = load_config(args.config)
    if args.scan_only:
        items = index_zip(args.zip)
        s = scan_json(args.zip, items)
        print(f"{len(items)} image/json pairs")
        print(json.dumps(s, indent=1))
        return
    r = prepare(args.zip, args.out, cfg, workers=args.workers)
    print(json.dumps({k: v for k, v in r.items() if k not in ("fdi_counts",)}, indent=1))


if __name__ == "__main__":
    main()
