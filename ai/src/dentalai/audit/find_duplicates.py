"""Task 0.3: find near-duplicate images with perceptual hashing and check split leakage.

Roboflow and Kaggle exports often contain augmented copies saved as separate images. If copies of
one photo land in both train and test, the test score is inflated. This script groups images whose
pHash Hamming distance is within a threshold and reports groups that cross splits.

Usage:
    python -m dentalai.audit.find_duplicates --dataset /path/to/data --output outputs/dups \
        --config configs/duplicates.yaml
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import cv2
import imagehash
import numpy as np
import pandas as pd
from PIL import Image, ImageOps

from dentalai.common import list_images, load_config, read_image, write_image, write_json


def compute_hashes(paths: list[Path], hash_size: int, apply_exif: bool) -> np.ndarray:
    """Return one pHash per image as an array of python ints (hash_size**2 bits each)."""
    out = []
    for p in paths:
        with Image.open(p) as im:
            if apply_exif:
                im = ImageOps.exif_transpose(im)
            h = imagehash.phash(im.convert("L"), hash_size=hash_size)
        out.append(int(str(h), 16))
    return np.array(out, dtype=object)


def _popcount(x: np.ndarray) -> np.ndarray:
    """Popcount for uint64 arrays (numpy>=2 has bitwise_count)."""
    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(x)
    b = x.view(np.uint8).reshape(-1, 8)
    return np.unpackbits(b, axis=1).sum(axis=1)


def group_near_duplicates(hashes: np.ndarray, threshold: int) -> list[int]:
    """Union-find over all pairs with Hamming distance <= threshold. Returns a group id per image."""
    n = len(hashes)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    if n == 0:
        return []
    if all(int(h) < 2**64 for h in hashes):
        arr = np.array([int(h) for h in hashes], dtype=np.uint64)
        for i in range(n - 1):
            d = _popcount(np.bitwise_xor(arr[i + 1:], arr[i]))
            for j in np.nonzero(d <= threshold)[0]:
                a, b = find(i), find(i + 1 + int(j))
                if a != b:
                    parent[b] = a
    else:  # hash_size > 8 gives more than 64 bits; slower pure python path
        ints = [int(h) for h in hashes]
        for i in range(n - 1):
            for j in range(i + 1, n):
                if bin(ints[i] ^ ints[j]).count("1") <= threshold:
                    a, b = find(i), find(j)
                    if a != b:
                        parent[b] = a
    roots = [find(i) for i in range(n)]
    remap: dict[int, int] = {}
    return [remap.setdefault(r, len(remap)) for r in roots]


def load_splits(splits_dir: Path) -> dict[str, str]:
    """Map image file name -> split name from train/val/test txt files (one path per line)."""
    m: dict[str, str] = {}
    if not splits_dir or not splits_dir.exists():
        return m
    for name in ("train", "val", "valid", "test"):
        f = splits_dir / f"{name}.txt"
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    m[Path(line.strip()).name] = "val" if name == "valid" else name
    return m


def preview(groups_df: pd.DataFrame, root: Path, out: Path, n_groups: int, cell: int = 160) -> None:
    """Save a contact sheet: one row per duplicate group, images side by side."""
    multi = groups_df[groups_df.group_size > 1]
    gids = list(multi.sort_values("group_size", ascending=False).group_id.unique()[:n_groups])
    if not gids:
        return
    max_cols = min(8, int(multi.group_size.max()))
    canvas = np.full((len(gids) * cell, max_cols * cell, 3), 30, np.uint8)
    for r, g in enumerate(gids):
        rows = multi[multi.group_id == g].head(max_cols)
        for c, (_, row) in enumerate(rows.iterrows()):
            img = read_image(root / row.image)
            h, w = img.shape[:2]
            s = cell / max(h, w)
            small = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))))
            canvas[r * cell:r * cell + small.shape[0], c * cell:c * cell + small.shape[1]] = small
            label = f"{row.split or ''} {Path(row.image).name[:16]}"
            cv2.putText(canvas, label, (c * cell + 3, r * cell + cell - 5), cv2.FONT_HERSHEY_SIMPLEX,
                        0.33, (255, 255, 255), 1, cv2.LINE_AA)
    write_image(out, canvas)


def run(dataset: str | Path, output: str | Path, cfg: dict[str, Any]) -> dict[str, Any]:
    """Hash, group, check leakage and write outputs. Returns the summary dict."""
    root = Path(dataset).resolve()
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    paths = [p for p in list_images(root) if "mask" not in p.parent.name.lower()]
    hashes = compute_hashes(paths, int(cfg.get("hash_size", 8)), bool(cfg.get("apply_exif", True)))
    gids = group_near_duplicates(hashes, int(cfg.get("hamming_threshold", 6)))
    rels = [p.relative_to(root).as_posix() for p in paths]
    split_map = load_splits(Path(cfg["splits_dir"])) if cfg.get("splits_dir") else {}
    df = pd.DataFrame({"image": rels, "group_id": gids, "phash": [format(int(h), "x") for h in hashes]})
    df["split"] = [split_map.get(Path(r).name) for r in rels]
    df["group_size"] = df.groupby("group_id").image.transform("size")
    df.to_csv(out / "phash_groups.csv", index=False)

    multi = df[df.group_size > 1]
    cross: list[dict[str, Any]] = []
    if split_map:
        for g, sub in multi.groupby("group_id"):
            splits = sorted(s for s in sub.split.dropna().unique())
            if len(splits) > 1:
                cross.append({"group_id": int(g), "splits": "+".join(splits), "images": len(sub)})
    pd.DataFrame(cross, columns=["group_id", "splits", "images"]).to_csv(out / "cross_split_groups.csv", index=False)
    preview(df, root, out / "duplicate_groups.png", int(cfg.get("preview_groups", 20)))

    summary = {
        "images": len(df),
        "groups": int(df.group_id.nunique()),
        "duplicate_groups": int(multi.group_id.nunique()),
        "images_in_duplicate_groups": int(len(multi)),
        "duplicate_fraction": round(len(multi) / max(len(df), 1), 4),
        "splits_loaded": bool(split_map),
        "cross_split_groups": len(cross),
        "cross_split_images": int(sum(c["images"] for c in cross)),
        "train_test_leaks": sum(1 for c in cross if "train" in c["splits"] and "test" in c["splits"]),
        "threshold": int(cfg.get("hamming_threshold", 6)),
    }
    write_json(summary, out / "duplicates_summary.json")
    return summary


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Near-duplicate and leakage check (Task 0.3).")
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--config", default="configs/duplicates.yaml")
    ap.add_argument("--splits-dir", default=None, help="overrides splits_dir in the config")
    args = ap.parse_args()
    cfg = load_config(args.config)
    if args.splits_dir:
        cfg["splits_dir"] = args.splits_dir
    s = run(args.dataset, args.output, cfg)
    print(f"{s['images']} images, {s['duplicate_groups']} duplicate groups "
          f"({s['images_in_duplicate_groups']} images). Cross-split groups: {s['cross_split_groups']}, "
          f"train/test leaks: {s['train_test_leaks']}.")


if __name__ == "__main__":
    main()
