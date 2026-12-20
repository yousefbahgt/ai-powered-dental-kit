"""Turn an audited YOLO dataset into data/processed + patient-level splits, ready for training.

What it does, in order:
    1. pairs every image with its label file (same relative path, .txt)
    2. drops the WHOLE image when any label line is broken or outside [0, 1]
       (dropping only the bad box would teach the model that a lesion is healthy tissue)
    3. remaps class ids with ``class_map`` (ids not in the map are removed) and renames classes
    4. extracts a patient id with the first matching regex in ``patient_id_patterns``
    5. images with no patient id, or in a folder listed in ``train_only_dirs``, go to train only,
       so they can never leak into val or test
    6. splits patients 70/15/15 (no patient in two splits) and writes data/splits/*.txt
    7. writes metadata.csv (image, subset, view, patient_id, boxes, split) and prepare_report.json

Usage:
    python -m dentalai.audit.prepare_yolo --images /content/ds_yolo/images --labels /content/ds_yolo/labels \
        --config configs/prepare_6313.yaml
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path
from typing import Any

import pandas as pd

from dentalai.audit.convert import assert_no_patient_leak, make_patient_splits, write_splits
from dentalai.common import list_images, load_config, save_yaml, write_json

VIEW_ALIASES = {
    "front": ("front", "frontal"),
    "right": ("right",),
    "left": ("left",),
    "upper": ("upper", "maxillary", "maxilla"),
    "lower": ("lower", "mandibular", "mandible"),
}


def view_from_path(rel: str) -> str | None:
    """Guess the view from folder or file name (Frontal, Right_Lateral, Maxillary_Occlusal, Mandibular...)."""
    low = rel.lower()
    for view, keys in VIEW_ALIASES.items():
        if any(k in low for k in keys):
            return view
    return None


def clean_label(lines: list[str], class_map: dict[int, int], tol: float = 1e-3) -> tuple[list[str] | None, str]:
    """Return (remapped lines, "") or (None, reason) when the image must be dropped."""
    out = []
    for ln in lines:
        t = ln.split()
        if not t:
            continue
        try:
            vals = [float(x) for x in t]
        except ValueError:
            return None, "malformed_line"
        cid, coords = vals[0], vals[1:]
        if cid != int(cid):
            return None, "bad_class_id"
        if len(coords) != 4 and (len(coords) < 6 or len(coords) % 2):
            return None, "malformed_line"
        if any(c < -tol or c > 1 + tol for c in coords):
            return None, "coord_out_of_range"
        if len(coords) == 4 and (coords[2] <= 0 or coords[3] <= 0):
            return None, "zero_area_box"
        if int(cid) not in class_map:
            continue  # class not used (for example "missing tooth")
        coords = [min(max(c, 0.0), 1.0) for c in coords]
        out.append(" ".join([str(class_map[int(cid)])] + [f"{c:.6f}" for c in coords]))
    return out, ""


def patient_id(rel: str, patterns: list[str]) -> str | None:
    """First regex with a named group ``pid`` that matches the relative path."""
    for pat in patterns:
        m = re.search(pat, rel)
        if m:
            return re.sub(r"[_-]", "-", m.group("pid"))
    return None


def prepare(images: str | Path, labels: str | Path, cfg: dict[str, Any], out_root: str | Path | None = None,
            splits_dir: str | Path | None = None) -> dict[str, Any]:
    """Run the preparation. Returns the report dict."""
    images, labels = Path(images), Path(labels)
    out = Path(out_root or cfg.get("output_root", "data/processed"))
    splits_dir = Path(splits_dir or cfg.get("splits_dir", "data/splits"))
    if out.exists() and cfg.get("overwrite", True):
        shutil.rmtree(out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "labels").mkdir(parents=True, exist_ok=True)
    class_map = {int(k): int(v) for k, v in cfg["class_map"].items()}
    patterns = cfg.get("patient_id_patterns", [])
    train_only_dirs = [d.lower() for d in cfg.get("train_only_dirs", [])]
    missing_policy = cfg.get("missing_label", "drop")  # drop | negative

    rows, dropped = [], []
    for p in list_images(images):
        rel = p.relative_to(images).as_posix()
        lf = labels / Path(rel).with_suffix(".txt")
        if lf.exists():
            new, reason = clean_label(lf.read_text(encoding="utf-8").splitlines(), class_map)
        elif missing_policy == "negative":
            new, reason = [], ""
        else:
            new, reason = None, "missing_label"
        if new is None:
            dropped.append({"image": rel, "reason": reason})
            continue
        dst_img = out / "images" / rel
        dst_img.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst_img)
        dst_lab = out / "labels" / Path(rel).with_suffix(".txt")
        dst_lab.parent.mkdir(parents=True, exist_ok=True)
        dst_lab.write_text("\n".join(new) + ("\n" if new else ""), encoding="utf-8")
        pid = patient_id(rel, patterns)
        top = rel.split("/")[0].lower()
        train_only = pid is None or top in train_only_dirs
        rows.append({"image": rel, "subset": rel.split("/")[0], "view": view_from_path(rel),
                     "patient_id": pid if pid else f"noid::{rel}", "train_only": train_only, "boxes": len(new)})
    meta = pd.DataFrame(rows)
    if meta.empty:
        raise ValueError("no usable images")

    # --- splits -------------------------------------------------------------
    pool = meta[~meta.train_only]
    if len(pool):
        splits = make_patient_splits(pool.image.tolist(), pool.patient_id.tolist(), cfg)
    else:
        splits = {"train": [], "val": [], "test": []}
    splits["train"] += meta[meta.train_only].image.tolist()
    assert_no_patient_leak(splits, dict(zip(meta.image, meta.patient_id, strict=False)))
    write_splits(splits, splits_dir)
    which = {im: s for s, ims in splits.items() for im in ims}
    meta["split"] = meta.image.map(which)
    meta.to_csv(out / "metadata.csv", index=False)
    pd.DataFrame(dropped, columns=["image", "reason"]).to_csv(out / "dropped.csv", index=False)
    names = cfg.get("class_names", ["caries"])
    save_yaml({"path": str(out.resolve()), "names": {i: n for i, n in enumerate(names)}}, out / "dataset.yaml")

    per_split = (meta.groupby("split").agg(images=("image", "size"), patients=("patient_id", "nunique"),
                                           boxes=("boxes", "sum"), images_with_caries=("boxes", lambda b: int((b > 0).sum())))
                 .reset_index())
    report = {
        "images_in": len(meta) + len(dropped),
        "images_kept": int(len(meta)),
        "dropped": pd.Series([d["reason"] for d in dropped], dtype=object).value_counts().to_dict(),
        "train_only_images": int(meta.train_only.sum()),
        "patients_split": int(pool.patient_id.nunique()) if len(pool) else 0,
        "per_split": per_split.to_dict(orient="records"),
        "views": meta.view.fillna("unknown").value_counts().to_dict(),
        "negatives_kept": int((meta.boxes == 0).sum()),
        "class_map": class_map,
        "class_names": names,
    }
    write_json(report, out / "prepare_report.json")
    return report


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Clean, remap and split a YOLO dataset by patient.")
    ap.add_argument("--images", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--config", default="configs/prepare_6313.yaml")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    r = prepare(args.images, args.labels, load_config(args.config), args.out)
    print(f"kept {r['images_kept']} of {r['images_in']} images; dropped {r['dropped']}")
    print(f"train-only (no patient id): {r['train_only_images']}; patients split: {r['patients_split']}")
    print(pd.DataFrame(r["per_split"]).to_string(index=False))


if __name__ == "__main__":
    main()
