"""Task 0.2: audit an unknown dental dataset before anyone trains on it.

The script detects the label format (YOLO box/polygon, COCO, Pascal VOC, mask images), loads every
annotation into one table, runs sanity checks and writes a report that answers the Phase 0 gate
questions: is it intraoral RGB or X-ray, boxes or polygons, how many classes and instances, and can
we recover patient IDs for a leak-free split.

Usage:
    python -m dentalai.audit.audit_dataset --dataset /path/to/data --output outputs/audit \
        --config configs/audit.yaml
"""

from __future__ import annotations

import argparse
import random
import re
import xml.etree.ElementTree as ET
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from PIL import Image

from dentalai.common import (
    df_to_markdown,
    exif_orientation,
    list_images,
    load_config,
    read_image,
    write_image,
    write_json,
)

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class Ann:
    """One annotation instance in pixel coordinates of the displayed (EXIF-corrected) image."""

    image: str
    cls: str
    kind: str  # box | polygon | mask
    bbox: tuple[float, float, float, float]  # x1, y1, x2, y2
    polygon: list[tuple[float, float]] | None = None
    source: str = ""


@dataclass
class AuditState:
    """Everything collected while scanning a dataset."""

    root: Path
    images: dict[str, dict[str, Any]] = field(default_factory=dict)
    anns: list[Ann] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)
    formats: list[str] = field(default_factory=list)
    labelled: set[str] = field(default_factory=set)  # images that have a label entry (maybe empty)
    orphan_labels: list[str] = field(default_factory=list)

    def issue(self, kind: str, path: str, detail: str) -> None:
        """Record one problem found during the audit."""
        self.issues.append({"type": kind, "path": path, "detail": detail})


# ---------------------------------------------------------------------------
# Image inventory
# ---------------------------------------------------------------------------


def _image_size(path: Path, apply_exif: bool) -> tuple[int, int, int]:
    """Return (width, height, exif_orientation) without decoding the full image."""
    with Image.open(path) as im:
        w, h = im.size
    orient = exif_orientation(path)
    if apply_exif and orient in (5, 6, 7, 8):  # 90 degree rotations swap width and height
        w, h = h, w
    return w, h, orient


def inventory_images(state: AuditState, apply_exif: bool) -> None:
    """Fill ``state.images`` with size, EXIF and colour info for every image file."""
    for p in list_images(state.root):
        rel = p.relative_to(state.root).as_posix()
        if _looks_like_mask_file(p):
            continue
        try:
            w, h, orient = _image_size(p, apply_exif)
        except Exception as exc:  # unreadable or truncated file
            state.issue("unreadable_image", rel, str(exc))
            continue
        state.images[rel] = {"path": p, "width": w, "height": h, "exif": orient, "ext": p.suffix}


def _looks_like_mask_file(p: Path) -> bool:
    """Mask images live in folders named like masks/ and must not be counted as photos."""
    parts = [s.lower() for s in p.parts[:-1]]
    return any(s in ("masks", "mask", "segmentationclass", "annotations_masks") for s in parts)


def grayscale_score(path: Path, max_side: int = 256) -> float:
    """Mean absolute difference between colour channels. Near 0 means a grayscale image (X-ray)."""
    img = read_image(path, apply_exif=False)
    s = max_side / max(img.shape[:2])
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    img = img.astype(np.int16)
    b, g, r = img[..., 0], img[..., 1], img[..., 2]
    return float((np.abs(b - g).mean() + np.abs(g - r).mean() + np.abs(b - r).mean()) / 3.0)


# ---------------------------------------------------------------------------
# Format detection
# ---------------------------------------------------------------------------


def _is_coco(p: Path) -> bool:
    try:
        import json

        with open(p, encoding="utf-8") as f:
            head = f.read(4096)
        if '"images"' not in head and '"annotations"' not in head:
            # keys can appear late in big files; fall back to a full parse for small files
            if p.stat().st_size > 50_000_000:
                return False
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return isinstance(d, dict) and "images" in d and "annotations" in d
    except Exception:
        return False


def _is_voc(p: Path) -> bool:
    try:
        r = ET.parse(p).getroot()
        return r.tag == "annotation"
    except Exception:
        return False


def _is_yolo_txt(p: Path) -> bool:
    if p.name.lower() in ("classes.txt", "readme.txt", "license.txt", "labels.txt"):
        return False
    if p.parent.name.lower() in ("splits",) or p.stem.lower() in ("train", "val", "valid", "test"):
        return False
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                toks = line.split()
                float(toks[0])
                [float(t) for t in toks[1:]]
                return True
        return True  # empty file = YOLO negative
    except Exception:
        return False


def detect_formats(root: Path, image_stems: set[str]) -> dict[str, list[Path]]:
    """Return {format: [files]} for every label format found under ``root``."""
    found: dict[str, list[Path]] = defaultdict(list)
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf == ".json" and _is_coco(p):
            found["coco"].append(p)
        elif suf == ".xml" and _is_voc(p):
            found["voc"].append(p)
        elif suf == ".txt" and _is_yolo_txt(p):
            found["yolo"].append(p)
        elif suf in (".png", ".bmp", ".tif", ".tiff") and _looks_like_mask_file(p):
            found["mask"].append(p)
    return dict(found)


# ---------------------------------------------------------------------------
# Class names
# ---------------------------------------------------------------------------


def find_class_names(root: Path, cfg_names: dict[Any, str]) -> dict[int, str]:
    """Read class names from data.yaml / classes.txt, falling back to the config."""
    names: dict[int, str] = {int(k): str(v) for k, v in (cfg_names or {}).items()}
    for y in list(root.rglob("data.yaml")) + list(root.rglob("dataset.yaml")):
        try:
            d = yaml.safe_load(open(y, encoding="utf-8")) or {}
            n = d.get("names")
            if isinstance(n, list):
                names.update({i: str(v) for i, v in enumerate(n)})
            elif isinstance(n, dict):
                names.update({int(k): str(v) for k, v in n.items()})
            break
        except Exception:
            continue
    if not names:
        for c in root.rglob("classes.txt"):
            lines = [ln.strip() for ln in open(c, encoding="utf-8") if ln.strip()]
            names = {i: v for i, v in enumerate(lines)}
            break
    return names


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------


def _match_label_to_image(label: Path, root: Path, by_stem: dict[str, list[str]]) -> str | None:
    """Find the image for a YOLO/VOC label: same path with images<->labels swap, else same stem."""
    rel = label.relative_to(root).as_posix()
    cands = by_stem.get(label.stem, [])
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    swapped = re.sub(r"(^|/)labels(/|$)", r"\1images\2", rel)
    swapped_stem = swapped.rsplit(".", 1)[0]
    for c in cands:
        if c.rsplit(".", 1)[0] == swapped_stem:
            return c
    same_dir = label.parent.relative_to(root).as_posix()
    for c in cands:
        if c.rsplit("/", 1)[0] == same_dir:
            return c
    return cands[0]


def parse_yolo(state: AuditState, files: list[Path], names: dict[int, str]) -> None:
    """Load YOLO txt labels (box rows have 5 values, polygon rows have 1 + 2k values, k >= 3)."""
    by_stem: dict[str, list[str]] = defaultdict(list)
    for rel in state.images:
        by_stem[Path(rel).stem].append(rel)
    for lab in files:
        lrel = lab.relative_to(state.root).as_posix()
        img = _match_label_to_image(lab, state.root, by_stem)
        if img is None:
            state.orphan_labels.append(lrel)
            continue
        state.labelled.add(img)
        w, h = state.images[img]["width"], state.images[img]["height"]
        for ln_no, line in enumerate(open(lab, encoding="utf-8"), 1):
            toks = line.split()
            if not toks:
                continue
            where = f"{lrel}:{ln_no}"
            try:
                vals = [float(t) for t in toks]
            except ValueError:
                state.issue("malformed_line", where, line.strip()[:80])
                continue
            cid_f, coords = vals[0], vals[1:]
            if cid_f != int(cid_f) or cid_f < 0:
                state.issue("bad_class_id", where, f"class id {toks[0]}")
                continue
            cid = int(cid_f)
            if names and cid not in names:
                state.issue("class_id_out_of_range", where, f"class id {cid} not in names")
            cls = names.get(cid, str(cid))
            if len(coords) == 5:
                state.issue("extra_column", where, "6 values: looks like a prediction file with conf")
                coords = coords[:4]
            if any(c < -1e-3 or c > 1 + 1e-3 for c in coords):
                state.issue("coord_out_of_range", where, f"values outside [0,1]: {coords[:4]}")
            if len(coords) == 4:
                xc, yc, bw, bh = coords
                if bw <= 0 or bh <= 0:
                    state.issue("zero_area_box", where, f"w={bw} h={bh}")
                    continue
                box = ((xc - bw / 2) * w, (yc - bh / 2) * h, (xc + bw / 2) * w, (yc + bh / 2) * h)
                state.anns.append(Ann(img, cls, "box", box, source="yolo"))
            elif len(coords) >= 6 and len(coords) % 2 == 0:
                pts = [(coords[i] * w, coords[i + 1] * h) for i in range(0, len(coords), 2)]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                box = (min(xs), min(ys), max(xs), max(ys))
                if box[2] - box[0] <= 0 or box[3] - box[1] <= 0:
                    state.issue("zero_area_box", where, "degenerate polygon")
                    continue
                state.anns.append(Ann(img, cls, "polygon", box, polygon=pts, source="yolo"))
            else:
                state.issue("malformed_line", where, f"{len(coords)} coordinate values")


def parse_coco(state: AuditState, files: list[Path]) -> None:
    """Load COCO json files (bbox + polygon or RLE segmentation)."""
    import json

    by_name: dict[str, list[str]] = defaultdict(list)
    for rel in state.images:
        by_name[Path(rel).name].append(rel)
    for jf in files:
        d = json.load(open(jf, encoding="utf-8"))
        cats = {c["id"]: c.get("name", str(c["id"])) for c in d.get("categories", [])}
        id2img: dict[Any, str | None] = {}
        for im in d.get("images", []):
            fname = str(im.get("file_name", ""))
            cand = (jf.parent / fname)
            rel = None
            if cand.exists():
                try:
                    rel = cand.resolve().relative_to(state.root.resolve()).as_posix()
                except ValueError:
                    rel = None
            if rel is None or rel not in state.images:
                hits = by_name.get(Path(fname).name, [])
                rel = hits[0] if hits else None
            if rel is None:
                state.issue("coco_image_missing", jf.name, fname)
            else:
                state.labelled.add(rel)
                dw, dh = im.get("width"), im.get("height")
                aw, ah = state.images[rel]["width"], state.images[rel]["height"]
                if dw and dh and (dw, dh) != (aw, ah):
                    hint = " (swapped: EXIF rotation?)" if (dw, dh) == (ah, aw) else ""
                    state.issue("size_mismatch", rel, f"json {dw}x{dh} vs file {aw}x{ah}{hint}")
            id2img[im["id"]] = rel
        for a in d.get("annotations", []):
            rel = id2img.get(a.get("image_id"))
            if rel is None:
                continue
            cls = cats.get(a.get("category_id"), str(a.get("category_id")))
            if a.get("category_id") not in cats and cats:
                state.issue("class_id_out_of_range", rel, f"category {a.get('category_id')}")
            seg = a.get("segmentation")
            bb = a.get("bbox")
            poly = None
            kind = "box"
            if isinstance(seg, list) and seg and isinstance(seg[0], list) and len(seg[0]) >= 6:
                flat = seg[0]
                poly = [(flat[i], flat[i + 1]) for i in range(0, len(flat) - 1, 2)]
                kind = "polygon"
            elif isinstance(seg, dict):
                kind = "mask"
            if bb and len(bb) == 4:
                x, y, bw, bh = bb
                box = (x, y, x + bw, y + bh)
            elif poly:
                xs, ys = [p[0] for p in poly], [p[1] for p in poly]
                box = (min(xs), min(ys), max(xs), max(ys))
            else:
                state.issue("coco_no_geometry", rel, f"annotation {a.get('id')}")
                continue
            if box[2] - box[0] <= 0 or box[3] - box[1] <= 0:
                state.issue("zero_area_box", rel, f"annotation {a.get('id')}")
                continue
            W, H = state.images[rel]["width"], state.images[rel]["height"]
            if box[0] < -1 or box[1] < -1 or box[2] > W + 1 or box[3] > H + 1:
                state.issue("coord_out_of_range", rel, f"box {box} outside {W}x{H}")
            state.anns.append(Ann(rel, cls, kind, box, polygon=poly, source="coco"))


def parse_voc(state: AuditState, files: list[Path]) -> None:
    """Load Pascal VOC xml files."""
    by_stem: dict[str, list[str]] = defaultdict(list)
    for rel in state.images:
        by_stem[Path(rel).stem].append(rel)
    for xf in files:
        r = ET.parse(xf).getroot()
        fname = (r.findtext("filename") or xf.stem).strip()
        cands = by_stem.get(Path(fname).stem) or by_stem.get(xf.stem) or []
        xrel = xf.relative_to(state.root).as_posix()
        if not cands:
            state.orphan_labels.append(xrel)
            continue
        rel = cands[0]
        state.labelled.add(rel)
        size = r.find("size")
        if size is not None:
            dw = int(float(size.findtext("width") or 0))
            dh = int(float(size.findtext("height") or 0))
            aw, ah = state.images[rel]["width"], state.images[rel]["height"]
            if dw and dh and (dw, dh) != (aw, ah):
                hint = " (swapped: EXIF rotation?)" if (dw, dh) == (ah, aw) else ""
                state.issue("size_mismatch", rel, f"xml {dw}x{dh} vs file {aw}x{ah}{hint}")
        for obj in r.findall("object"):
            cls = (obj.findtext("name") or "?").strip()
            bb = obj.find("bndbox")
            if bb is None:
                state.issue("voc_no_box", xrel, cls)
                continue
            box = tuple(float(bb.findtext(k) or 0) for k in ("xmin", "ymin", "xmax", "ymax"))
            if box[2] - box[0] <= 0 or box[3] - box[1] <= 0:
                state.issue("zero_area_box", xrel, f"{cls} {box}")
                continue
            state.anns.append(Ann(rel, cls, "box", box, source="voc"))  # type: ignore[arg-type]


def parse_masks(state: AuditState, files: list[Path], names: dict[int, str]) -> None:
    """Load mask images: each non-zero value is a class, each connected component an instance."""
    by_stem: dict[str, list[str]] = defaultdict(list)
    for rel in state.images:
        by_stem[Path(rel).stem].append(rel)
    for mf in files:
        stem = re.sub(r"(_mask|_label|_seg|_gt)$", "", mf.stem, flags=re.I)
        cands = by_stem.get(stem, [])
        mrel = mf.relative_to(state.root).as_posix()
        if not cands:
            state.orphan_labels.append(mrel)
            continue
        rel = cands[0]
        state.labelled.add(rel)
        m = cv2.imdecode(np.fromfile(str(mf), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if m is None:
            state.issue("unreadable_mask", mrel, "")
            continue
        if m.ndim == 3:
            state.issue("color_mask", mrel, "mask has 3 channels; using channel max as class id")
            m = m.max(axis=2)
        if (m.shape[1], m.shape[0]) != (state.images[rel]["width"], state.images[rel]["height"]):
            state.issue("size_mismatch", rel, f"mask {m.shape[1]}x{m.shape[0]}")
        vals = [int(v) for v in np.unique(m) if v != 0]
        if len(vals) > 50:
            state.issue("mask_many_values", mrel, f"{len(vals)} values: maybe JPEG artefacts or soft mask")
            continue
        for v in vals:
            n, lab, stats, _ = cv2.connectedComponentsWithStats((m == v).astype(np.uint8), 8)
            for i in range(1, n):
                x, y, w, h, area = stats[i]
                if area < 10:
                    continue
                cls = names.get(v, f"value_{v}")
                state.anns.append(Ann(rel, cls, "mask", (x, y, x + w, y + h), source="mask"))


# ---------------------------------------------------------------------------
# Patient IDs
# ---------------------------------------------------------------------------


def patient_id_candidates(rels: list[str], patterns: list[str], min_ids: int = 10) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Try each regex on every relative path. Returns (per-image table, per-pattern summary)."""
    rows = []
    for rel in rels:
        row: dict[str, Any] = {"image": rel}
        for i, pat in enumerate(patterns):
            m = re.search(pat, rel, flags=re.I)
            row[f"pattern_{i}"] = m.group("pid") if m and "pid" in m.groupdict() else None
        rows.append(row)
    df = pd.DataFrame(rows)
    summ = []
    n = max(len(rels), 1)
    for i, pat in enumerate(patterns):
        col = df[f"pattern_{i}"] if len(df) else pd.Series(dtype=object)
        matched = int(col.notna().sum())
        uniq = int(col.dropna().nunique())
        per = matched / uniq if uniq else 0.0
        # A useful patient ID matches most images and groups them (more than one image per id,
        # but far fewer ids than images).
        plausible = matched / n >= 0.9 and uniq >= min_ids and uniq < 0.9 * matched
        summ.append(
            {
                "pattern": pat,
                "coverage": round(matched / n, 3),
                "unique_ids": uniq,
                "images_per_id": round(per, 2),
                "plausible": plausible,
            }
        )
    return df, pd.DataFrame(summ)


# ---------------------------------------------------------------------------
# Grid
# ---------------------------------------------------------------------------


def _color(cls: str) -> tuple[int, int, int]:
    rng = random.Random(zlib.crc32(cls.encode("utf-8")))
    return (rng.randint(60, 255), rng.randint(60, 255), rng.randint(60, 255))


def draw_grid(state: AuditState, out: Path, n: int, cols: int, cell: int, seed: int, apply_exif: bool) -> int:
    """Draw ``n`` random labelled images with their annotations into one PNG. Returns the count."""
    labelled = sorted({a.image for a in state.anns})
    if not labelled:
        labelled = sorted(state.images)
    rng = random.Random(seed)
    pick = rng.sample(labelled, min(n, len(labelled)))
    if not pick:
        return 0
    by_img: dict[str, list[Ann]] = defaultdict(list)
    for a in state.anns:
        by_img[a.image].append(a)
    rows = (len(pick) + cols - 1) // cols
    canvas = np.full((rows * cell, cols * cell, 3), 30, np.uint8)
    for k, rel in enumerate(pick):
        img = read_image(state.images[rel]["path"], apply_exif=apply_exif)
        h, w = img.shape[:2]
        s = cell / max(h, w)
        small = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        thick = 1 if cell < 300 else 2
        for a in by_img.get(rel, []):
            c = _color(a.cls)
            if a.polygon:
                pts = np.array([[x * s, y * s] for x, y in a.polygon], np.int32)
                cv2.polylines(small, [pts], True, c, thick)
            else:
                x1, y1, x2, y2 = (int(v * s) for v in a.bbox)
                cv2.rectangle(small, (x1, y1), (x2, y2), c, thick)
            cv2.putText(small, a.cls[:10], (int(a.bbox[0] * s), max(10, int(a.bbox[1] * s) - 2)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, c, 1, cv2.LINE_AA)
        r, cc = divmod(k, cols)
        canvas[r * cell:r * cell + small.shape[0], cc * cell:cc * cell + small.shape[1]] = small
        cv2.putText(canvas, Path(rel).name[:28], (cc * cell + 3, r * cell + cell - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.35, (255, 255, 255), 1, cv2.LINE_AA)
    write_image(out, canvas)
    return len(pick)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _hist(values: list[float], path: Path, title: str, xlabel: str, log: bool = False) -> None:
    fig, ax = plt.subplots(figsize=(6, 3.5))
    if values:
        ax.hist(values, bins=50, color="#4C78A8")
    if log:
        ax.set_xscale("log")
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("count")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def gate_hints(stats: dict[str, Any]) -> list[str]:
    """Translate the stats into the Phase 0 gate questions (plain sentences)."""
    hints = []
    gs = stats["modality"]["grayscale_fraction"]
    if gs >= 0.8:
        hints.append(f"{gs:.0%} of sampled images are grayscale. This looks like X-ray data, which does not match the intraoral camera.")
    elif gs > 0.2:
        hints.append(f"{gs:.0%} of sampled images are grayscale. The dataset mixes modalities; separate them before use.")
    else:
        hints.append("Images are colour, consistent with intraoral RGB photos. Confirm by looking at the grid.")
    kinds = stats["annotations"]["by_kind"]
    if kinds.get("polygon", 0) or kinds.get("mask", 0):
        hints.append("Polygon or mask labels exist, so segmentation training is possible.")
    elif kinds.get("box", 0):
        hints.append("Labels are boxes only. Plan detection, or SAM pseudo-masks if segmentation is needed.")
    else:
        hints.append("No annotations were parsed. Check the format detection section.")
    pid = stats["patient_ids"]
    if pid["best_pattern"] is None:
        hints.append("No regex produced plausible patient IDs. Use pHash groups (Task 0.3) and do not trust a random split.")
    else:
        hints.append(f"Patient IDs look recoverable with `{pid['best_pattern']}` ({pid['best_unique_ids']} ids). Check a sample by hand.")
    if stats["exif"]["rotated_images"]:
        hints.append(f"{stats['exif']['rotated_images']} images carry an EXIF rotation. Check that labels line up in the grid.")
    if stats["issues"]["total"]:
        hints.append(f"{stats['issues']['total']} label problems were found. See issues.csv before training.")
    return hints


def write_report(stats: dict[str, Any], out: Path, class_df: pd.DataFrame, pid_summary: pd.DataFrame) -> None:
    """Write audit_report.md."""
    s = stats
    L = []
    L.append("# Dataset audit report\n")
    L.append(f"Dataset: `{s['dataset']}`\n")
    L.append("## Gate hints\n")
    L += [f"- {h}" for h in s["gate_hints"]]
    L.append("\n## Formats detected\n")
    for k, v in s["formats"].items():
        L.append(f"- {k}: {v} files" + (" (parsed)" if k in s["formats_parsed"] else " (not parsed)"))
    if not s["formats"]:
        L.append("- none")
    L.append("\n## Images and labels\n")
    im = s["images"]
    L.append("| Metric | Value |\n| --- | --- |")
    for k in ("total", "with_annotations", "labelled_but_empty", "without_label_entry", "orphan_labels", "unreadable"):
        L.append(f"| {k} | {im[k]} |")
    L.append("\n`labelled_but_empty` are negatives (a label file with no objects). "
             "`without_label_entry` have no label at all and may be unannotated.\n")
    L.append("## Classes\n")
    if len(class_df):
        L.append(df_to_markdown(class_df))
    else:
        L.append("No annotations.")
    L.append("\n## Annotation geometry\n")
    an = s["annotations"]
    L.append(f"- Instances: {an['total']}")
    L.append(f"- By kind: {an['by_kind']}")
    L.append(f"- Box area / image area: median {an['area_ratio_median']}, p5 {an['area_ratio_p5']}, p95 {an['area_ratio_p95']}")
    L.append(f"- Tiny boxes (< {an['tiny_threshold']} of image): {an['tiny_boxes']}")
    L.append("\n![box areas](box_area_hist.png)\n")
    L.append("## Image sizes\n")
    L.append(f"- Most common sizes: {s['image_sizes']['top']}")
    L.append(f"- Extensions: {s['image_sizes']['extensions']}")
    L.append("\n![image sizes](image_size_hist.png)\n")
    L.append("## Modality\n")
    L.append(f"- Sampled {s['modality']['sampled']} images, grayscale fraction {s['modality']['grayscale_fraction']}")
    L.append("\n## EXIF\n")
    L.append(f"- Orientation counts: {s['exif']['orientation_counts']}")
    L.append("\n## Patient ID candidates\n")
    L.append(df_to_markdown(pid_summary) if len(pid_summary) else "No patterns configured.")
    L.append("\n## Issues\n")
    L.append(f"Total: {s['issues']['total']}\n")
    for k, v in s["issues"]["by_type"].items():
        L.append(f"- {k}: {v}")
    L.append("\n## Label preview\n")
    L.append(f"![grid](label_grid_{s['grid_images']}.png)\n")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------


def run_audit(dataset: str | Path, output: str | Path, cfg: dict[str, Any]) -> dict[str, Any]:
    """Run the full audit and write every output file. Returns the stats dict."""
    root = Path(dataset).resolve()
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    apply_exif = bool(cfg.get("apply_exif", True))
    seed = int(cfg.get("seed", 42))
    state = AuditState(root=root)

    inventory_images(state, apply_exif)
    names = find_class_names(root, cfg.get("class_names") or {})
    formats = detect_formats(root, {Path(r).stem for r in state.images})
    state.formats = list(formats)
    # Several formats often describe the same boxes (YOLO + COCO + VOC exports). Counting all of
    # them inflates every number, so only one is parsed: the config choice, else the first found
    # in this order. The others are still listed in the report.
    order = [f for f in (cfg.get("formats") or ["yolo", "coco", "voc", "mask"]) if f in formats]
    used = order[:1] if cfg.get("single_format", True) else order
    state.formats = used
    for fmt in used:
        if fmt == "coco":
            parse_coco(state, formats["coco"])
        elif fmt == "yolo":
            parse_yolo(state, formats["yolo"], names)
        elif fmt == "voc":
            parse_voc(state, formats["voc"])
        elif fmt == "mask":
            parse_masks(state, formats["mask"], names)

    # --- tables -----------------------------------------------------------
    ann_df = pd.DataFrame([{
        "image": a.image, "cls": a.cls, "kind": a.kind, "source": a.source,
        "x1": a.bbox[0], "y1": a.bbox[1], "x2": a.bbox[2], "y2": a.bbox[3],
    } for a in state.anns])
    img_df = pd.DataFrame([{"image": k, "width": v["width"], "height": v["height"],
                            "exif": v["exif"], "ext": v["ext"].lower()} for k, v in state.images.items()])
    if len(ann_df):
        sizes = img_df.set_index("image")[["width", "height"]]
        ann_df = ann_df.join(sizes, on="image")
        ann_df["area_ratio"] = ((ann_df.x2 - ann_df.x1) * (ann_df.y2 - ann_df.y1)) / (ann_df.width * ann_df.height)
    ann_df.to_csv(out / "annotations.csv", index=False)
    img_df.to_csv(out / "image_dimensions.csv", index=False)
    pd.DataFrame(state.issues, columns=["type", "path", "detail"]).to_csv(out / "issues.csv", index=False)

    with_ann = set(ann_df["image"]) if len(ann_df) else set()
    empty = state.labelled - with_ann
    no_label = set(state.images) - state.labelled

    if len(ann_df):
        class_df = (ann_df.groupby("cls").agg(instances=("image", "size"), images=("image", "nunique"))
                    .reset_index().sort_values("instances", ascending=False))
        ann_df[["image", "cls", "area_ratio"]].to_csv(out / "box_area_ratios.csv", index=False)
        ratios = ann_df["area_ratio"].clip(lower=1e-6).tolist()
    else:
        class_df = pd.DataFrame(columns=["cls", "instances", "images"])
        pd.DataFrame(columns=["image", "cls", "area_ratio"]).to_csv(out / "box_area_ratios.csv", index=False)
        ratios = []
    _hist(ratios, out / "box_area_hist.png", "Box area / image area", "ratio (log)", log=True)
    _hist((img_df.width * img_df.height / 1e6).tolist() if len(img_df) else [],
          out / "image_size_hist.png", "Image size", "megapixels")

    # --- modality ---------------------------------------------------------
    rng = random.Random(seed)
    sample = rng.sample(sorted(state.images), min(200, len(state.images)))
    gscores = [grayscale_score(state.images[r]["path"]) for r in sample]
    gray_frac = float(np.mean([g < 2.0 for g in gscores])) if gscores else 0.0

    # --- patient ids ------------------------------------------------------
    pid_df, pid_summary = patient_id_candidates(sorted(state.images), cfg.get("patient_id_patterns", []),
                                                 int(cfg.get("min_patient_ids", 10)))
    pid_df.to_csv(out / "patient_id_candidates.csv", index=False)
    pid_summary.to_csv(out / "patient_id_summary.csv", index=False)
    best = pid_summary[pid_summary["plausible"]].sort_values("coverage", ascending=False) if len(pid_summary) else pid_summary
    best_pat = best.iloc[0]["pattern"] if len(best) else None
    best_uniq = int(best.iloc[0]["unique_ids"]) if len(best) else 0

    # --- grid -------------------------------------------------------------
    n_grid = int(cfg.get("grid_size", 50))
    drawn = draw_grid(state, out / f"label_grid_{n_grid}.png", n_grid, int(cfg.get("grid_cols", 10)),
                      int(cfg.get("grid_cell_px", 256)), seed, apply_exif)

    tiny_thr = float(cfg.get("tiny_box_ratio", 0.0005))
    stats: dict[str, Any] = {
        "dataset": str(root),
        "formats": {k: len(v) for k, v in formats.items()},
        "formats_parsed": state.formats,
        "class_names_found": names,
        "images": {
            "total": len(state.images),
            "with_annotations": len(with_ann),
            "labelled_but_empty": len(empty),
            "without_label_entry": len(no_label),
            "orphan_labels": len(state.orphan_labels),
            "unreadable": sum(1 for i in state.issues if i["type"] == "unreadable_image"),
        },
        "classes": class_df.to_dict(orient="records"),
        "annotations": {
            "total": int(len(ann_df)),
            "by_kind": dict(Counter(ann_df["kind"])) if len(ann_df) else {},
            "area_ratio_median": round(float(np.median(ratios)), 5) if ratios else None,
            "area_ratio_p5": round(float(np.percentile(ratios, 5)), 5) if ratios else None,
            "area_ratio_p95": round(float(np.percentile(ratios, 95)), 5) if ratios else None,
            "tiny_threshold": tiny_thr,
            "tiny_boxes": int(sum(r < tiny_thr for r in ratios)),
        },
        "image_sizes": {
            "top": dict(Counter(f"{w}x{h}" for w, h in zip(img_df.width, img_df.height, strict=False)).most_common(5)) if len(img_df) else {},
            "extensions": dict(Counter(img_df.ext)) if len(img_df) else {},
        },
        "modality": {"sampled": len(gscores), "grayscale_fraction": round(gray_frac, 3)},
        "exif": {
            "orientation_counts": dict(Counter(int(v["exif"]) for v in state.images.values())),
            "rotated_images": sum(1 for v in state.images.values() if v["exif"] not in (0, 1)),
        },
        "patient_ids": {"best_pattern": best_pat, "best_unique_ids": best_uniq},
        "issues": {"total": len(state.issues), "by_type": dict(Counter(i["type"] for i in state.issues))},
        "orphan_label_files": state.orphan_labels[:50],
        "grid_images": n_grid,
        "grid_drawn": drawn,
    }
    stats["gate_hints"] = gate_hints(stats)
    write_json(stats, out / "audit_stats.json")
    write_report(stats, out / "audit_report.md", class_df, pid_summary)
    return stats


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Audit a dental image dataset (Task 0.2).")
    ap.add_argument("--dataset", required=True, help="dataset root folder")
    ap.add_argument("--output", required=True, help="output folder for the report")
    ap.add_argument("--config", default="configs/audit.yaml")
    args = ap.parse_args()
    stats = run_audit(args.dataset, args.output, load_config(args.config))
    print(f"Audit complete: {stats['images']['total']} images, {stats['annotations']['total']} annotations.")
    for h in stats["gate_hints"]:
        print(" -", h)
    print(f"Report: {Path(args.output) / 'audit_report.md'}")


if __name__ == "__main__":
    main()
