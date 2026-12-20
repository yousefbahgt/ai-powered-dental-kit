"""Shared fixtures: small synthetic datasets in every label format, with deliberate defects."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from dentalai.synth import VIEW_LAYOUT, make_view

VIEWS_FOR_DS = ["front", "right", "left"]


def _save_jpg(path: Path, bgr: np.ndarray, orientation: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        im.save(path, quality=92, exif=exif.tobytes())
    else:
        im.save(path, quality=92)


def _samples(n_patients: int = 4, size=(480, 360)):
    """Yield (patient_id, view, SynthImage) with caries on two teeth per patient."""
    rng = np.random.default_rng(0)
    for p in range(1, n_patients + 1):
        for v in VIEWS_FOR_DS:
            teeth = VIEW_LAYOUT[v][0] + VIEW_LAYOUT[v][1]
            caries = set(rng.choice(sorted(teeth), size=2, replace=False).tolist())  # always 2 visible
            yield f"P{p:03d}", v, make_view(v, rng, size, caries)


@pytest.fixture()
def yolo_box_ds(tmp_path: Path) -> Path:
    """YOLO boxes with: 1 negative, 1 unlabeled image, 1 orphan label, 1 bad line, 1 out-of-range."""
    root = tmp_path / "yolo_box"
    (root / "labels").mkdir(parents=True)
    (root / "data.yaml").write_text("names: [caries]\n")
    items = list(_samples())
    for k, (pid, v, s) in enumerate(items):
        ext = ".JPG" if k == 1 else ".jpg"  # upper-case extension must still be found
        name = f"{pid}_{v}"
        _save_jpg(root / "images" / f"{name}{ext}", s.image)
        h, w = s.image.shape[:2]
        if k == 2:
            continue  # image without a label file
        lines = []
        if k != 3:  # k == 3 stays as an empty file = negative
            for c in s.caries:
                x1, y1, x2, y2 = c["bbox"]
                lines.append(f"0 {(x1+x2)/2/w:.6f} {(y1+y2)/2/h:.6f} {(x2-x1)/w:.6f} {(y2-y1)/h:.6f}")
        if k == 4:
            lines.append("0 0.5 0.5")  # malformed
        if k == 5:
            lines.append("0 1.4 0.5 0.1 0.1")  # outside [0, 1]
        (root / "labels" / f"{name}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
    (root / "labels" / "ghost_image.txt").write_text("0 0.5 0.5 0.1 0.1\n")  # orphan
    return root


@pytest.fixture()
def yolo_poly_ds(tmp_path: Path) -> Path:
    """YOLO segmentation polygons."""
    root = tmp_path / "yolo_poly"
    for pid, v, s in _samples(2):
        name = f"{pid}_{v}"
        _save_jpg(root / "train" / "images" / f"{name}.jpg", s.image)
        h, w = s.image.shape[:2]
        lines = []
        for c in s.caries:
            flat = " ".join(f"{x/w:.5f} {y/h:.5f}" for x, y in c["polygon"])
            lines.append(f"0 {flat}")
        p = root / "train" / "labels" / f"{name}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(lines) + "\n")
    return root


@pytest.fixture()
def coco_ds(tmp_path: Path) -> Path:
    """COCO with polygons, one image declared with a swapped size and one EXIF-rotated file."""
    root = tmp_path / "coco"
    images, anns = [], []
    aid = 1
    for k, (pid, v, s) in enumerate(_samples(2)):
        name = f"{pid}/{v}.jpg"
        _save_jpg(root / "images" / name, s.image)
        h, w = s.image.shape[:2]
        dw, dh = (h, w) if k == 0 else (w, h)
        images.append({"id": k + 1, "file_name": name, "width": dw, "height": dh})
        for c in s.caries:
            x1, y1, x2, y2 = c["bbox"]
            flat = [float(t) for xy in c["polygon"] for t in xy]
            anns.append({"id": aid, "image_id": k + 1, "category_id": 1,
                         "bbox": [x1, y1, x2 - x1, y2 - y1], "segmentation": [flat],
                         "area": (x2 - x1) * (y2 - y1), "iscrowd": 0})
            aid += 1
    (root / "images").mkdir(parents=True, exist_ok=True)
    json.dump({"images": images, "annotations": anns, "categories": [{"id": 1, "name": "caries"}]},
              open(root / "images" / "_annotations.coco.json", "w"))
    return root


@pytest.fixture()
def voc_ds(tmp_path: Path) -> Path:
    """Pascal VOC xml files next to images."""
    root = tmp_path / "voc"
    for pid, v, s in _samples(2):
        name = f"{pid}_{v}"
        _save_jpg(root / "JPEGImages" / f"{name}.jpg", s.image)
        h, w = s.image.shape[:2]
        objs = "".join(
            f"<object><name>caries</name><bndbox><xmin>{c['bbox'][0]}</xmin><ymin>{c['bbox'][1]}</ymin>"
            f"<xmax>{c['bbox'][2]}</xmax><ymax>{c['bbox'][3]}</ymax></bndbox></object>" for c in s.caries)
        xml = (f"<annotation><filename>{name}.jpg</filename><size><width>{w}</width><height>{h}</height>"
               f"<depth>3</depth></size>{objs}</annotation>")
        p = root / "Annotations" / f"{name}.xml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(xml)
    return root


@pytest.fixture()
def mask_ds(tmp_path: Path) -> Path:
    """PNG masks (value 1 = caries) in a masks/ folder."""
    root = tmp_path / "masks_ds"
    for pid, v, s in _samples(2):
        name = f"{pid}_{v}"
        _save_jpg(root / "images" / f"{name}.jpg", s.image)
        m = np.zeros(s.image.shape[:2], np.uint8)
        for c in s.caries:
            cv2.fillPoly(m, [np.array(c["polygon"], np.int32)], 1)
        p = root / "masks" / f"{name}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), m)
    return root


@pytest.fixture()
def xray_ds(tmp_path: Path) -> Path:
    """Grayscale images, the audit must flag them as likely X-ray."""
    root = tmp_path / "xray"
    for pid, v, s in _samples(2):
        g = cv2.cvtColor(s.image, cv2.COLOR_BGR2GRAY)
        _save_jpg(root / f"{pid}_{v}.jpg", cv2.cvtColor(g, cv2.COLOR_GRAY2BGR))
    return root


@pytest.fixture()
def exif_ds(tmp_path: Path) -> Path:
    """One photo saved with EXIF orientation 6 (rotate 90)."""
    root = tmp_path / "exif"
    s = next(iter(_samples(1)))[2]
    _save_jpg(root / "images" / "P001_front.jpg", s.image, orientation=6)
    (root / "labels").mkdir(parents=True)
    (root / "labels" / "P001_front.txt").write_text("")
    return root
