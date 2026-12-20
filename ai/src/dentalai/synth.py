"""Synthetic intraoral-like images for tests and the offline demo.

Nothing here is meant to look like a real mouth. It only produces images, FDI tooth masks and
caries labels with known geometry, so that every stage can be tested without real data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

#: Teeth drawn per view, left to right in the image, upper row then lower row.
VIEW_LAYOUT: dict[str, tuple[list[int], list[int]]] = {
    "front": ([13, 12, 11, 21, 22, 23], [43, 42, 41, 31, 32, 33]),
    "right": ([17, 16, 15, 14, 13], [47, 46, 45, 44, 43]),
    "left": ([23, 24, 25, 26, 27], [33, 34, 35, 36, 37]),
    "upper": ([17, 16, 15, 14, 13, 12, 11, 21, 22, 23, 24, 25, 26, 27], []),
    "lower": ([47, 46, 45, 44, 43, 42, 41, 31, 32, 33, 34, 35, 36, 37], []),
}


@dataclass
class SynthImage:
    """One synthetic photo with ground truth."""

    image: np.ndarray  # BGR uint8
    toothmap: np.ndarray  # uint8, pixel = FDI number, 0 = background
    caries: list[dict] = field(default_factory=list)  # {"fdi", "bbox": [x1,y1,x2,y2], "polygon": [[x,y],...]}


def make_view(view: str, rng: np.random.Generator, size: tuple[int, int] = (960, 720),
              caries_teeth: set[int] | None = None, blur: float = 0.0, brightness: float = 1.0) -> SynthImage:
    """Draw teeth as white ellipses on a pink background and dark spots on ``caries_teeth``."""
    w, h = size
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (120, 110, 200)  # pinkish gum colour in BGR
    img = cv2.add(img, rng.integers(0, 20, img.shape, dtype=np.uint8))
    tmap = np.zeros((h, w), np.uint8)
    upper, lower = VIEW_LAYOUT[view]
    caries_teeth = caries_teeth or set()
    rows = [(upper, 0.33 if lower else 0.5), (lower, 0.67)] if lower else [(upper, 0.5)]
    out_caries: list[dict] = []
    for teeth, yrel in rows:
        if not teeth:
            continue
        n = len(teeth)
        margin = 0.06 * w
        step = (w - 2 * margin) / n
        for i, fdi in enumerate(teeth):
            cx = int(margin + step * (i + 0.5))
            # an arch for the occlusal views
            cy = int(h * yrel + (0.18 * h * ((i - (n - 1) / 2) / (n / 2)) ** 2 if not lower else 0))
            ax = int(step * 0.42)
            ay = int(h * (0.13 if lower else 0.2))
            shade = int(rng.integers(215, 245))
            cv2.ellipse(img, (cx, cy), (ax, ay), 0, 0, 360, (shade, shade, shade - 10), -1)
            cv2.ellipse(tmap, (cx, cy), (ax, ay), 0, 0, 360, int(fdi), -1)
            if fdi in caries_teeth:
                r = max(6, int(min(ax, ay) * rng.uniform(0.25, 0.45)))
                ox = int(rng.integers(-ax // 3, ax // 3 + 1))
                oy = int(rng.integers(-ay // 3, ay // 3 + 1))
                ccx, ccy = cx + ox, cy + oy
                cv2.circle(img, (ccx, ccy), r, (30, 50, 80), -1)  # dark brown spot
                poly = cv2.ellipse2Poly((ccx, ccy), (r, r), 0, 0, 360, 30).tolist()
                out_caries.append({"fdi": int(fdi), "bbox": [ccx - r, ccy - r, ccx + r, ccy + r],
                                   "polygon": poly})
    if brightness != 1.0:
        img = np.clip(img.astype(np.float32) * brightness, 0, 255).astype(np.uint8)
    if blur > 0:
        k = int(blur) * 2 + 1
        img = cv2.GaussianBlur(img, (k, k), 0)
    return SynthImage(img, tmap, out_caries)


def make_session(rng: np.random.Generator, caries_teeth: set[int] | None = None,
                 size: tuple[int, int] = (960, 720)) -> dict[str, SynthImage]:
    """Make all five views for one synthetic patient sharing the same caries teeth."""
    return {v: make_view(v, rng, size, caries_teeth) for v in VIEW_LAYOUT}


def write_demo_session(out_dir, session_id: str = "S0001", patient_id: str = "P0001", seed: int = 0,
                       caries_teeth: set[int] | None = None, size: tuple[int, int] = (1280, 960)) -> dict:
    """Write a complete synthetic session usable with the mock backends.

    Per view it writes <view>.jpg, <view>.toothmap.png (mock tooth map) and <view>.caries.json
    (mock detector output: the true caries with high scores, one false positive on gum and one
    weak detection below t_low). Returns the ground truth {fdi: "caries" | "no_caries"} for the
    teeth that appear in at least one view.
    """
    import json
    from pathlib import Path

    rng = np.random.default_rng(seed)
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    caries_teeth = caries_teeth if caries_teeth is not None else {16, 21, 36}
    images = []
    visible: set[int] = set()
    for view in VIEW_LAYOUT:
        s = make_view(view, rng, size, caries_teeth)
        cv2.imwrite(str(d / f"{view}.jpg"), s.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cv2.imwrite(str(d / f"{view}.toothmap.png"), s.toothmap)
        visible |= {int(v) for v in np.unique(s.toothmap) if v}
        findings = [{"cls": "caries", "score": round(float(rng.uniform(0.55, 0.95)), 3), "bbox": c["bbox"]}
                    for c in s.caries]
        w, h = size
        findings.append({"cls": "caries", "score": 0.31, "bbox": [5, h - 40, 40, h - 5]})  # on gum: unassigned
        findings.append({"cls": "caries", "score": 0.08, "bbox": [w // 2, h // 2, w // 2 + 20, h // 2 + 20]})
        (d / f"{view}.caries.json").write_text(json.dumps({"findings": findings}))
        images.append({"view": view, "path": f"{view}.jpg"})
    session = {"session_id": session_id, "patient_id": patient_id, "captured_at": "2026-12-01T10:00:00",
               "device": "synthetic", "images": images}
    (d / "session.json").write_text(json.dumps(session, indent=2))
    return {fdi: ("caries" if fdi in caries_teeth else "no_caries") for fdi in sorted(visible)}
