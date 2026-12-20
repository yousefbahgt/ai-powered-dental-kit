"""Shared helpers used by every stage: config loading, seeds, image IO, FDI tables, contract IO."""

from __future__ import annotations

import json
import random
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml
from PIL import Image, ImageOps

# ---------------------------------------------------------------------------
# Constants shared by all stages (the data contracts depend on these names)
# ---------------------------------------------------------------------------

VIEWS: tuple[str, ...] = ("front", "right", "left", "upper", "lower")
"""View names, identical to the ones SegmentAnyTooth expects."""

STATUS_SUSPICIOUS = "suspicious"
STATUS_NO_FINDING = "no_finding"
STATUS_NOT_VISIBLE = "not_visible"

DISCLAIMER_EN = "Screening only - not a diagnosis"

IMAGE_EXTS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")

#: All 32 permanent teeth in FDI notation.
FDI_ALL: tuple[int, ...] = tuple(q * 10 + t for q in (1, 2, 3, 4) for t in range(1, 9))

#: Quadrants that are expected to be visible in each view (used for sanity checks).
EXPECTED_QUADRANTS: dict[str, set[int]] = {
    "front": {1, 2, 3, 4},
    "right": {1, 4},
    "left": {2, 3},
    "upper": {1, 2},
    "lower": {3, 4},
}


def df_to_markdown(df: Any) -> str:
    """Render a pandas DataFrame as a GitHub markdown table without extra dependencies."""
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join("" if v is None else str(v) for v in row) + " |")
    return "\n".join(lines)


def tooth_type(fdi: int) -> str:
    """Return incisor / canine / premolar / molar for an FDI number."""
    pos = fdi % 10
    if pos in (1, 2):
        return "incisor"
    if pos == 3:
        return "canine"
    if pos in (4, 5):
        return "premolar"
    return "molar"


def mirror_fdi(fdi: int) -> int:
    """Swap left and right for an FDI number (11<->21, 36<->46). Used when flipping images."""
    q, pos = divmod(fdi, 10)
    return {1: 2, 2: 1, 3: 4, 4: 3}[q] * 10 + pos


# ---------------------------------------------------------------------------
# Config and reproducibility
# ---------------------------------------------------------------------------


def load_config(path: str | Path) -> dict[str, Any]:
    """Load a YAML config file into a dict. An empty file gives an empty dict."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_yaml(data: dict[str, Any], path: str | Path) -> None:
    """Write a dict as YAML, keeping key order and unicode."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)


def set_seed(seed: int) -> None:
    """Seed python, numpy and (if installed) torch."""
    random.seed(seed)
    np.random.seed(seed)
    try:  # torch is optional for most stages
        import torch

        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


# ---------------------------------------------------------------------------
# Image IO
# ---------------------------------------------------------------------------


def exif_orientation(path: str | Path) -> int:
    """Return the EXIF orientation tag (1 = normal). Returns 1 when the tag is missing."""
    try:
        with Image.open(path) as im:
            return int(im.getexif().get(0x0112, 1))
    except Exception:
        return 1


def read_image(path: str | Path, apply_exif: bool = True) -> np.ndarray:
    """Read an image as BGR uint8.

    cv2.imread ignores the EXIF orientation tag, so phone photos can come out rotated relative
    to how an annotation tool displayed them. With ``apply_exif=True`` the image is rotated the
    same way a viewer would show it.
    """
    with Image.open(path) as im:
        if apply_exif:
            im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        rgb = np.asarray(im)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def write_image(path: str | Path, image: np.ndarray) -> None:
    """Write an image, creating parent folders. Works with non-ASCII paths."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(path.suffix or ".png", image)
    if not ok:
        raise OSError(f"could not encode image for {path}")
    buf.tofile(str(path))


def list_images(root: str | Path) -> list[Path]:
    """Recursively list image files under ``root`` (extension check is case-insensitive)."""
    root = Path(root)
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)


# ---------------------------------------------------------------------------
# JSON / contracts
# ---------------------------------------------------------------------------


def write_json(data: Any, path: str | Path) -> None:
    """Write JSON with UTF-8 and indentation, converting numpy types."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, Path):
            return str(o)
        raise TypeError(f"not JSON serializable: {type(o)}")

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, default=_default)


def read_json(path: str | Path) -> Any:
    """Read a JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Masks
# ---------------------------------------------------------------------------


def mask_to_rle(mask: np.ndarray) -> dict[str, Any]:
    """Encode a binary mask as COCO RLE (counts as a str so it is JSON friendly)."""
    from pycocotools import mask as mask_utils

    rle = mask_utils.encode(np.asfortranarray(mask.astype(np.uint8)))
    rle["counts"] = rle["counts"].decode("ascii")
    return rle


def rle_to_mask(rle: dict[str, Any]) -> np.ndarray:
    """Decode COCO RLE (counts as str or bytes) to a bool mask."""
    from pycocotools import mask as mask_utils

    r = dict(rle)
    if isinstance(r["counts"], str):
        r["counts"] = r["counts"].encode("ascii")
    return mask_utils.decode(r).astype(bool)


def bbox_to_mask(bbox: list[float], shape: tuple[int, int]) -> np.ndarray:
    """Rasterize an [x1, y1, x2, y2] pixel box into a bool mask of ``shape`` (h, w)."""
    h, w = shape
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    x1, x2 = max(0, min(x1, w)), max(0, min(x2, w))
    y1, y2 = max(0, min(y1, h)), max(0, min(y2, h))
    m = np.zeros((h, w), dtype=bool)
    m[y1:y2, x1:x2] = True
    return m


# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------


@contextmanager
def timer(store: dict[str, float], key: str) -> Iterator[None]:
    """Context manager that writes elapsed milliseconds into ``store[key]``."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        store[key] = round((time.perf_counter() - t0) * 1000.0, 2)
